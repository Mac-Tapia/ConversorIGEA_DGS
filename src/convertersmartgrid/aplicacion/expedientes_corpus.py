"""Los expedientes del corpus regulatorio como ejemplos para aprender a hacer un PIT, un VAD, un PIDE y un VNR
(116:RF-31 a RF-42).

Usuario, 2026-12-17: «el fin de la descarga regulatoria es crear el dataset para que se entrenen los MADRL y todas las
familias, para que aprendan a hacer un PIT, VAD, PIDE, VNR; si no, qué sentido tiene descargarlo», y «el lector debe
leer archivo por archivo sin omitir ninguno, porque esos mismos archivos va a tener que hacer el MADRL y las familias, y
el RAG, para el siguiente PIT, PIDE, VAD, VNR». El corpus tenía 306 comprimidos (85,7 GB) y 3 731 ficheros en disco, y el
dataset solo leía los 53 informes de la supervisión del PIT.

Esta capa no abre ficheros: recibe las lecturas que deja ``adaptadores/lector_corpus`` (una por fichero del corpus, con
un registro por cada fichero que contiene) y arma con ellas, para el dataset regulatorio:

- una fila por obra o elemento, enlazada entre las etapas del expediente por empresa, entregable, periodo y código,
  con tipos y unidades normalizados y validada contra su esquema (RF-32, RF-39);
- cada fichero leído como documento del RAG, su texto por página u hoja (RF-40);
- la estructura de cada expediente, qué trae y en qué orden (RF-41);
- la cobertura: cada fichero con su registro, contado sobre el total; uno sin registro detiene la construcción (RF-38);
- el informe de calidad: cobertura por empresa, entregable, periodo y etapa, y los nulos por campo (RF-39).

Todo sale con la empresa por seudónimo y su partición (116:RF-19, RF-34): las mismas funciones que
``dataset_regulatorio``. Ningún nombre de empresa en el código: llegan con las lecturas.
"""
from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from pathlib import PurePosixPath
from typing import Any

from .dataset_regulatorio import particion_de, seudonimo, texto_sin_nombres
from ..dominio.supervision_pit import clave_empresa

#: Los cuatro entregables, y ``general`` para lo común de un proceso o lo que no se reconoce (un plano, un manual).
ENTREGABLES = ('pit', 'vad', 'pide', 'vnr')
GENERAL = 'general'
#: 116:RF-39: las etapas de un expediente ante el regulador, en su orden: la última manda en la fila de la obra.
ETAPAS = ('propuesta', 'observaciones', 'absolucion', 'prepublicacion', 'aprobacion', 'modificacion', 'liquidacion',
          'supervision', 'sin_etapa')
#: 116:RF-38: los estados del registro de cada fichero.
ESTADOS = ('leido', 'referencia', 'no_leido')
#: Las tablas de obras por entregable (RF-34) y las de los documentos y las estructuras (RF-40, RF-41).
TABLA_DE = {'pit': 'obras_pit', 'vad': 'obras_vad', 'pide': 'obras_pide', 'vnr': 'elementos_vnr'}
TABLAS = (*TABLA_DE.values(), 'documentos', 'estructuras')
CAMPOS_OBRA = frozenset({'empresa', 'periodo', 'obra', 'tipo', 'modulo', 'nivel_tension_kv', 'metrado', 'unidad',
                         'costo', 'moneda', 'costo_primera_etapa', 'anio_entrada', 'estado_regulador', 'etapa',
                         'etapas', 'documento'})
CAMPOS = {**{t: CAMPOS_OBRA for t in TABLA_DE.values()},
          'documentos': frozenset({'empresa', 'entregable', 'periodo', 'etapa', 'tipo_documento', 'documento', 'parte',
                                   'texto'}),
          'estructuras': frozenset({'empresa', 'entregable', 'periodo', 'etapa', 'expediente', 'orden',
                                    'tipo_documento', 'formato', 'nombre', 'extension', 'partes', 'estado'})}
#: 116:RF-39: las unidades del metrado (la longitud en km; lo demás por unidad).
UNIDADES = ('km', 'u')
MONEDAS = ('USD', 'PEN')
ESTADOS_REGULADOR = ('propuesto', 'observado', 'aprobado', 'rechazado', 'retirado')


class ExpedientesError(ValueError):
    """El dataset de los expedientes no se puede construir; el texto dice por qué."""


def _plano(texto: Any) -> str:
    t = unicodedata.normalize('NFKD', str(texto or '')).encode('ascii', 'ignore').decode().upper()
    return re.sub(r'\s+', ' ', t).strip()


# ------------------------------------------------------------------------------- clasificación (RF-31, RF-38, RF-41)
_ENTREGABLE_EN_RUTA = (('pide', re.compile(r'(?<![A-Z])PIDE(?![A-Z])')), ('vnr', re.compile(r'(?<![A-Z])VNR|GIS(?![A-Z])')),
                       ('vad', re.compile(r'(?<![A-Z])VAD(?![A-Z])')), ('pit', re.compile(r'(?<![A-Z])PIT(?![A-Z])|SUPERVISION_PIT')))


def entregable_de(clase: str = '', proceso: str = '', ruta: str = '') -> str:
    """116:RF-31: el entregable de un fichero por la clase y el proceso del índice; sin ellos (un fichero suelto), por su
    ruta («empresas/X/PIDE_2021/…» es del PIDE). Lo que no se reconoce es ``general``, nunca se adivina."""
    clase = str(clase or '')
    if clase.startswith('pit_'):
        return 'pit'
    if clase in ('vad', 'vnr'):
        return clase
    for texto in (proceso, ruta):
        t = _plano(texto).replace('-', '_')
        for entregable, patron in _ENTREGABLE_EN_RUTA:
            if patron.search(t):
                return entregable
    return GENERAL


_ETAPA_EN_TEXTO = (('supervision', r'SUPERVISION'), ('liquidacion', r'LIQUIDACION|ALTAS[ _]?(Y[ _]?)?BAJAS'),
                   ('absolucion', r'ABSOLUCION|LEVANTAMIENTO|SUBSANACION|RESPUESTA'),
                   ('observaciones', r'OBSERVACION'), ('prepublicacion', r'PREPUBLICA|PRE[ _-]PUBLICA|PROYECTO DE RES'),
                   ('modificacion', r'MODIFICA'), ('aprobacion', r'APROBA|APRUEBA|OS[ _-]CD|RESOLUCION|PUBLICACION'),
                   ('propuesta', r'PROPUESTA|SOLICITUD|ESTUDIO'))


def etapa_de(proceso: str = '', ruta: str = '') -> str:
    """116:RF-39: la etapa por la ruta del fichero (el nombre del miembro manda: un levantamiento de observaciones dentro
    de la carpeta de la modificación es la absolución) y, sin ella, por el proceso; ``sin_etapa`` si nada lo dice."""
    for texto in (ruta, proceso):
        t = _plano(texto).replace('_', ' ')
        for etapa, patron in _ETAPA_EN_TEXTO:
            if re.search(patron, t):
                return etapa
    return 'sin_etapa'


_PERIODO = re.compile(r'(?<!\d)(20\d\d|19\d\d)(?:[ _-](20\d\d))?(?!\d)')


def periodo_de(ruta: str) -> str:
    """El periodo de un fichero suelto por su ruta («PIDE_2021» → 2021, «2025_2029» → 2025-2029); ``''`` sin él."""
    m = _PERIODO.search(str(ruta))
    if not m:
        return ''
    return f'{m.group(1)}-{m.group(2)}' if m.group(2) else m.group(1)


_FORMATO_PIT = re.compile(r'(?<![A-Z0-9])F[ -]?([1-9]\d{2})(?!\d)')
_FORMATO_PIDE = re.compile(r'(?<![A-Z0-9])(?:FORMATO|F)[ -]*(?:N[^A-Z0-9]?\s*)?0?(1[0-5]|[1-9])(?!\d)')
_FORMATO_VNR = re.compile(r'(?<![A-Z0-9])([A-E][1-9])(?![A-Z0-9])')


def formato_de(nombre: str, entregable: str) -> str:
    """116:RF-41: el formato oficial de un fichero por su nombre: «F-305» del PIT, «F10» del PIDE (F01 a F15), «C1» del
    VNR; ``''`` si su nombre no lo dice."""
    t = _plano(PurePosixPath(str(nombre).replace('\\', '/')).name)
    m = _FORMATO_PIT.search(t)
    if m:
        return f'F-{m.group(1)}'
    if entregable == 'pide':
        m = _FORMATO_PIDE.search(t)
        if m:
            return f'F{int(m.group(1)):02d}'
    if entregable in ('vnr', 'vad'):
        m = _FORMATO_VNR.search(t)
        if m:
            return m.group(1)
    return ''


_TIPOS_DOCUMENTO = (('cronograma', ('.mpp',)), ('modelo', ('.pfd', '.dgs', '.pfs')),
                    ('plano', ('.dwg', '.dxf', '.shp', '.shx', '.dbf', '.prj', '.cpg', '.sbn', '.sbx', '.kmz', '.kml',
                               '.gpkg', '.qgz', '.qgs')),
                    ('base_de_datos', ('.bak', '.mdb', '.accdb', '.sqlite', '.db')),
                    ('presentacion', ('.pptx', '.ppt')), ('imagen', ('.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp')))


def tipo_documento(nombre: str, entregable: str = '') -> str:
    """116:RF-40, RF-41: qué es un fichero dentro de su expediente: formato, anexo, informe, resolución, cálculo,
    modelo, plano, cronograma, base de datos, presentación, imagen u otro documento."""
    ruta = str(nombre).replace('\\', '/')
    ext = PurePosixPath(ruta).suffix.lower()
    for tipo, extensiones in _TIPOS_DOCUMENTO:
        if ext in extensiones:
            return tipo
    t = _plano(PurePosixPath(ruta).name)
    if formato_de(ruta, entregable):
        return 'formato'
    for tipo, patron in (('anexo', r'ANEXO'), ('resolucion', r'RESOLUCION|OS[ _-]CD'), ('informe', r'INFORME'),
                         ('calculo', r'CALCULO|MODELO|BD(?![A-Z])|BASE DE DATOS'), ('observaciones', r'OBSERVACION'),
                         ('carta', r'CARTA|OFICIO')):
        if re.search(patron, t):
            return tipo
    return 'documento'


def empresa_en_nombre(nombre: str, siglas: Iterable[str]) -> str:
    """La empresa de un fichero del proceso común («general») por la sigla en su nombre («CálculosXYZ.zip»): solo la
    sigla entera en mayúsculas, no un trozo de palabra. ``''`` si ninguna."""
    texto = unicodedata.normalize('NFKD', str(nombre)).encode('ascii', 'ignore').decode()
    for s in sorted({str(s).strip() for s in siglas if len(str(s).strip()) >= 3}, key=len, reverse=True):
        if re.search(rf'(?<![A-Z]){re.escape(s.upper())}(?![A-Z])', texto):
            return s
    return ''


# ------------------------------------------------------------------------------------- normalización (RF-39)
def _numero(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    t = str(v).strip().replace(' ', '')
    m = re.search(r'-?\d[\d.,]*', t)
    if not m:
        return None
    n = m.group(0)
    if ',' in n and '.' in n:
        n = n.replace(',', '') if n.rfind('.') > n.rfind(',') else n.replace('.', '').replace(',', '.')
    elif ',' in n:
        n = n.replace(',', '.') if len(n.rsplit(',', 1)[1]) != 3 else n.replace(',', '')
    try:
        x = float(n)
    except ValueError:
        return None
    return x if math.isfinite(x) else None


def anio(v: Any) -> int | None:
    """Año entero entre 1990 y 2100 («2027», 2027.0, «27» → 2027); ``None`` si no lo es."""
    x = _numero(v)
    if x is None or not float(x).is_integer():
        return None
    x = int(x)
    if 0 <= x < 100:
        x += 2000
    return x if 1990 <= x <= 2100 else None


def tension_kv(v: Any) -> float | None:
    """Tensión en kV: «60 kV» → 60; 22 900 (en V) → 22,9; ``None`` si no es una tensión."""
    texto = str(v or '')
    x = _numero(v)
    if x is None or x <= 0:
        return None
    if x > 1000 or re.search(r'(?<![kK])\bV\b', texto):
        x /= 1000
    return round(x, 3) if 0 < x <= 1000 else None


def moneda_de(v: Any, por_defecto: str | None = None) -> str | None:
    t = _plano(v)
    if re.search(r'US\$|USD|DOLAR', t):
        return 'USD'
    if re.search(r'S/|PEN|SOLES', t):
        return 'PEN'
    return por_defecto


def estado_regulador(v: Any) -> str | None:
    """El estado de la obra ante el regulador, normalizado; ``None`` si el expediente no lo dice."""
    t = _plano(v)
    for estado, patron in (('rechazado', r'NO APROB|RECHAZ|DESESTIM|IMPROCEDENTE|INFUNDAD'), ('retirado', r'RETIR|BAJA'),
                           ('observado', r'OBSERV'), ('aprobado', r'APROB|FUNDAD'), ('propuesto', r'PROPUEST|SOLICIT')):
        if re.search(patron, t):
            return estado
    return None


_TIPOS_OBRA = (('linea', r'LINEA|TERNA|CONDUCTOR|CABLE|^LT\b|^L\.T'), ('transformador', r'TRANSFORM|^TP\b|TRAFO'),
               ('compensacion', r'BANCO|CAPACIT|COMPENS|^BC\b|REACTOR'), ('celda', r'CELDA|BAHIA|INTERRUPTOR'),
               ('subestacion', r'SUBESTACION|^SET\b|^SE\b'), ('sed', r'^SED\b|SUBESTACION DE DISTRIBUCION'),
               ('red_mt', r'RED MT|MEDIA TENSION|^MT\b|ALIMENTADOR'), ('red_bt', r'RED BT|BAJA TENSION|^BT\b'),
               ('alumbrado', r'ALUMBRADO|LUMINARIA'), ('suministro', r'SUMINISTRO|ACOMETIDA|MEDIDOR'),
               ('estructura', r'POSTE|ESTRUCTURA'))


def tipo_obra(*textos: Any) -> str:
    """El tipo de una obra o elemento por su rótulo (el elemento del F-305, la familia de la cartera); ``otro`` si
    ninguno lo dice."""
    for t in map(_plano, textos):
        for tipo, patron in _TIPOS_OBRA:
            if t and re.search(patron, t):
                return tipo
    return 'otro'


def normalizar_obra(r: Mapping[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """116:RF-39: la obra con tipos y unidades normalizados y validada contra su esquema, o ``(None, motivo)``.

    Obligatorios: empresa, entregable de :data:`ENTREGABLES`, periodo y código. El año entre 1990 y 2100, la tensión
    entre 0 y 1 000 kV, el costo y el metrado no negativos, la unidad de :data:`UNIDADES` (los metros pasan a km) y la
    moneda de :data:`MONEDAS`. Lo que falta queda ``None``; lo que no cumple descarta la fila con su motivo."""
    empresa, entregable = str(r.get('empresa') or '').strip(), str(r.get('entregable') or '')
    periodo, codigo = str(r.get('periodo') or '').strip(), str(r.get('codigo') or '').strip()
    if codigo.endswith('.0') and codigo[:-2].isdigit():
        codigo = codigo[:-2]
    if not empresa or entregable not in ENTREGABLES or not periodo or not codigo:
        return None, 'sin empresa, entregable, periodo o código'
    costo, metrado = _numero(r.get('costo')), _numero(r.get('metrado'))
    if costo is not None and costo < 0:
        return None, f'costo negativo ({costo})'
    if metrado is not None and metrado < 0:
        return None, f'metrado negativo ({metrado})'
    unidad = str(r.get('unidad') or '').strip().lower() or None
    if unidad == 'm' and metrado is not None:
        metrado, unidad = metrado / 1000, 'km'
    if unidad in ('und', 'unid', 'unidad', 'un', 'pza', 'cjto', 'global', 'glb'):
        unidad = 'u'
    if unidad is not None and unidad not in UNIDADES:
        return None, f'unidad del metrado no reconocida ({unidad})'
    a = anio(r.get('anio')) if r.get('anio') not in (None, '') else None
    if r.get('anio') not in (None, '') and a is None:
        return None, f'año fuera de rango o ilegible ({r.get("anio")!r})'
    kv = tension_kv(r.get('kv')) if r.get('kv') not in (None, '') else None
    moneda = moneda_de(r.get('moneda')) if r.get('moneda') else None
    if costo is not None and moneda is None:
        return None, 'costo sin moneda'
    etapa = str(r.get('etapa') or 'sin_etapa')
    return {'empresa': empresa, 'entregable': entregable, 'periodo': periodo, 'codigo': codigo,
            'tipo': tipo_obra(r.get('tipo'), r.get('nombre')), 'modulo': str(r.get('modulo') or '').strip() or None,
            'nivel_tension_kv': kv, 'metrado': metrado, 'unidad': unidad, 'costo': costo, 'moneda': moneda,
            'anio_entrada': a, 'estado_regulador': estado_regulador(r.get('estado')),
            'etapa': etapa if etapa in ETAPAS else 'sin_etapa', 'documento': str(r.get('documento') or '')}, ''


def enlazar(obras: Iterable[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """116:RF-39: una fila por empresa, entregable, periodo y código. La misma obra en la propuesta, las observaciones y
    la modificación es una sola: manda la última etapa, lo que ella no trae se toma de la anterior, ``etapas`` dice las
    vistas y ``costo_primera_etapa`` el de la primera con costo (el ajuste del regulador). Devuelve (filas, repetidas)."""
    grupos: dict[tuple, list[Mapping[str, Any]]] = defaultdict(list)
    n = 0
    for o in obras:
        n += 1
        grupos[(o['empresa'], o['entregable'], o['periodo'], o['codigo'])].append(o)
    filas = []
    for clave, lista in grupos.items():
        lista = sorted(lista, key=lambda o: (ETAPAS.index(o['etapa']), o['documento']))
        fila: dict[str, Any] = {}
        for o in lista:
            fila.update({k: v for k, v in o.items() if v is not None or k not in fila})
        fila['etapas'] = sorted({o['etapa'] for o in lista}, key=ETAPAS.index)
        fila['etapa'] = lista[-1]['etapa']
        fila['costo_primera_etapa'] = next((o['costo'] for o in lista if o['costo'] is not None), None)
        filas.append(fila)
    return filas, n - len(filas)


# ----------------------------------------------------------------------------------------- cobertura (RF-38)
def cobertura(lecturas: Sequence[Mapping[str, Any]], esperados: Iterable[str] | None = None) -> dict[str, Any]:
    """116:RF-38: cada fichero del corpus y cada miembro de cada comprimido con su registro, contado sobre el total.

    ``esperados``: las rutas del inventario del corpus. Un fichero del inventario sin lectura, o un miembro listado en su
    lectura sin registro, detiene la construcción con :class:`ExpedientesError` diciendo cuáles."""
    leidas = {str(l['fuente']['ruta']) for l in lecturas}
    sin_lectura = sorted(set(esperados or ()) - leidas)
    sin_registro = []
    estados: Counter = Counter()
    causas: Counter = Counter()
    total = 0
    for l in lecturas:
        registros = {str(r['ruta']): r for r in l.get('registros') or ()}
        for m in l.get('miembros') or [l['fuente']['ruta']]:
            total += 1
            r = registros.get(str(m))
            if r is None:
                sin_registro.append(str(m))
                continue
            estado = r.get('estado')
            if estado not in ESTADOS:
                sin_registro.append(f'{m} (estado {estado!r})')
                continue
            estados[estado] += 1
            if estado == 'no_leido':
                causas[str(r.get('causa') or 'sin causa')] += 1
    total += len(sin_lectura)
    if sin_lectura or sin_registro:
        raise ExpedientesError('ficheros del corpus sin registro: ' + ', '.join([*sin_lectura, *sin_registro][:20])
                               + (' …' if len(sin_lectura) + len(sin_registro) > 20 else ''))
    registrados = sum(estados.values())
    return {'ficheros': total, 'registrados': registrados,
            'porcentaje': round(100.0 * registrados / total, 2) if total else 100.0,
            'por_estado': {e: estados.get(e, 0) for e in ESTADOS}, 'no_leidos_por_causa': dict(causas.most_common())}


# ---------------------------------------------------------------------------------------- tablas (RF-32 a RF-42)
def _seud(prefijo: str, sal: bytes, *partes: str) -> str:
    return prefijo + hashlib.sha256(sal + '|'.join(partes).encode('utf-8')).hexdigest()[:10]


def _expediente_de(fuente: Mapping[str, Any]) -> str:
    """El expediente de un fichero: el comprimido mismo, o la carpeta de su proceso (``empresas/X/descargas/<PROCESO>``)
    o la de primer nivel de su empresa (``empresas/X/<carpeta>``) para los sueltos."""
    partes = PurePosixPath(str(fuente['ruta'])).parts
    if str(fuente['ruta']).lower().endswith(('.zip', '.rar', '.7z')):
        return str(fuente['ruta'])
    if len(partes) >= 4 and partes[0] == 'empresas' and partes[2] == 'descargas':
        return '/'.join(partes[:4])
    return '/'.join(partes[:3]) if len(partes) >= 3 else str(fuente['ruta'])


def tablas_de_expedientes(lecturas: Sequence[Mapping[str, Any]], *, sal: bytes, canon: Mapping[str, str] | None = None,
                          prueba: Iterable[str] = (), periodos_prueba: Iterable[str] = ()) -> dict[str, Any]:
    """116:RF-32, RF-34, RF-39 a RF-41: las tablas de los expedientes con seudónimos y partición, lo descartado con su
    motivo y el informe de calidad.

    ``lecturas``: las de ``lector_corpus`` (fuente, registros y obras). ``canon`` une las escrituras de una empresa
    (116:RF-28) y ``prueba`` son las que solo examinan (RF-19). El texto de los documentos y los nombres de los ficheros
    pasan por la misma limpieza que el frenaje (113:RF-136): la empresa nombrada por su seudónimo y cada instalación por
    uno suyo."""
    canon = {clave_empresa(k): clave_empresa(v) for k, v in (canon or {}).items()}
    prueba = {canon.get(clave_empresa(p), clave_empresa(p)) for p in prueba}

    def empresa_de(nombre: Any) -> str:
        e = clave_empresa(str(nombre or ''))
        return canon.get(e, e)

    empresas = {empresa_de(l['fuente'].get('empresa')) for l in lecturas} - {''}
    claves = {c: seudonimo(canon.get(c, c), sal) for c in empresas | set(canon)}

    # La sigla pegada a otra palabra en el nombre de un fichero («CalculosXYZ.zip») no tiene borde de palabra: se busca
    # entera y en mayúsculas, como en :func:`empresa_en_nombre`.
    pegadas = [(re.compile(rf'(?<![A-Z]){re.escape(c)}(?![A-Z])'), claves[c])
               for c in sorted(claves, key=len, reverse=True) if len(c) >= 3 and c.isupper()]

    def limpio(texto: str) -> str:
        if not texto:
            return ''
        texto = texto_sin_nombres(texto, claves, sal)
        for patron, seud in pegadas:
            texto = patron.sub(seud, texto)
        return texto

    obras, descartadas, documentos, estructuras = [], [], [], []
    vistos: set[bytes] = set()
    repetidos_doc = 0
    # 116:RF-41, RF-43: el orden cuenta dentro del expediente, no de la lectura: los ficheros sueltos de una misma carpeta
    # son lecturas distintas del mismo expediente, y con el orden de cada una chocaban en la clave de la base.
    orden_de: dict[str, int] = {}
    for l in lecturas:
        f = l['fuente']
        empresa = empresa_de(f.get('empresa'))
        if not empresa:
            descartadas.append({'tabla': 'fuente', 'ruta': f.get('ruta'), 'motivo': 'sin empresa'})
            continue
        emp = seudonimo(empresa, sal)
        part = particion_de(empresa, prueba=prueba, sal=sal, periodo=str(f.get('periodo') or ''),   # 116:RF-60
                            periodos_prueba=periodos_prueba)
        expediente = _seud('EXP_', sal, empresa, _expediente_de(f))
        for r in l.get('registros') or ():
            orden = orden_de[expediente] = orden_de.get(expediente, 0) + 1
            entregable = r.get('entregable') or f.get('entregable') or GENERAL
            etapa = r.get('etapa') or f.get('etapa') or 'sin_etapa'
            periodo = str(f.get('periodo') or '')
            documento = _seud('DOC_', sal, empresa, str(r['ruta']))
            nombre = PurePosixPath(str(r['ruta']).split('::')[-1].replace('\\', '/')).name
            partes = r.get('partes') or []
            estructuras.append({'empresa': emp, 'entregable': entregable, 'periodo': periodo, 'etapa': etapa,
                                'expediente': expediente, 'orden': orden,
                                'tipo_documento': r.get('tipo_documento') or tipo_documento(nombre, entregable),
                                'formato': formato_de(nombre, entregable) or None, 'nombre': limpio(nombre),
                                'extension': PurePosixPath(nombre).suffix.lower() or None,
                                'partes': len(partes) or None, 'estado': r.get('estado'), 'particion': part})
            for k, p in enumerate(partes, 1):
                texto = limpio(compacto(str(p.get('texto') or '')))
                # 116:RF-39: la misma página en dos ficheros (una reedición, el mismo anexo en dos comprimidos) es un
                # solo documento de la empresa: dos copias pesarían doble en el RAG.
                huella = hashlib.sha256(f'{emp}|{texto}'.encode('utf-8')).digest()
                if texto and huella in vistos:
                    repetidos_doc += 1
                    continue
                vistos.add(huella)
                if texto:
                    documentos.append({'empresa': emp, 'entregable': entregable, 'periodo': periodo, 'etapa': etapa,
                                       'tipo_documento': r.get('tipo_documento') or tipo_documento(nombre, entregable),
                                       'documento': documento, 'parte': k, 'texto': texto, 'particion': part})
        for o in l.get('obras') or ():
            fila, motivo = normalizar_obra({'empresa': empresa, 'periodo': f.get('periodo'),
                                            'entregable': o.get('entregable') or f.get('entregable'),
                                            'etapa': o.get('etapa') or f.get('etapa'), **{k: v for k, v in o.items()
                                                                                          if k not in ('empresa',)}})
            if fila is None:
                descartadas.append({'tabla': 'obras', 'ruta': o.get('documento') or f.get('ruta'), 'motivo': motivo,
                                    'registro': dict(o)})
                continue
            obras.append(fila)
    enlazadas, repetidas = enlazar(obras)
    tablas: dict[str, list[dict]] = {t: [] for t in TABLAS}
    for o in enlazadas:
        empresa = o['empresa']
        tablas[TABLA_DE[o['entregable']]].append({
            'empresa': seudonimo(empresa, sal), 'periodo': o['periodo'],
            'obra': _seud('OBR_', sal, empresa, o['entregable'], o['periodo'], o['codigo']),
            'tipo': o['tipo'], 'modulo': o['modulo'], 'nivel_tension_kv': o['nivel_tension_kv'],
            'metrado': o['metrado'], 'unidad': o['unidad'], 'costo': o['costo'], 'moneda': o['moneda'],
            'costo_primera_etapa': o['costo_primera_etapa'], 'anio_entrada': o['anio_entrada'],
            'estado_regulador': o['estado_regulador'], 'etapa': o['etapa'], 'etapas': o['etapas'],
            'documento': _seud('DOC_', sal, empresa, o['documento']) if o['documento'] else None,
            'particion': particion_de(empresa, prueba=prueba, sal=sal, periodo=o['periodo'],
                                      periodos_prueba=periodos_prueba)})
    tablas['documentos'] = documentos
    tablas['estructuras'] = estructuras
    for t, filas in tablas.items():
        filas.sort(key=lambda r: tuple(str(r.get(k) or '') for k in ('empresa', 'periodo', 'obra', 'expediente',
                                                                      'documento', 'orden', 'parte')))
        if t in ('documentos', 'estructuras'):
            filas.sort(key=lambda r: (r['empresa'], r['periodo'], r.get('expediente') or r.get('documento') or '',
                                      r.get('orden') or 0, r.get('parte') or 0))
    informe = calidad(tablas, lecturas, sal=sal, empresa_de=empresa_de)
    informe['documentos_repetidos'] = repetidos_doc
    return {'tablas': tablas, 'descartadas': descartadas, 'repetidas': repetidas, 'calidad': informe}


def compacto(texto: str) -> str:
    """El texto con los espacios de cada línea juntos y sin líneas vacías: la línea separa la fila de una hoja o el
    renglón de una página, y el RAG la necesita."""
    lineas = (re.sub(r'[ \t\r\f\v]+', ' ', l).strip() for l in str(texto).split('\n'))
    return '\n'.join(l for l in lineas if l)


def calidad(tablas: Mapping[str, Sequence[Mapping[str, Any]]], lecturas: Sequence[Mapping[str, Any]], *, sal: bytes,
            empresa_de=clave_empresa) -> dict[str, Any]:
    """116:RF-39: la cobertura por empresa (seudónimo), entregable, periodo y etapa (obras, documentos y ficheros), y los
    nulos de cada campo por tabla."""
    cob: dict[str, Counter] = {'obras': Counter(), 'documentos': Counter(), 'ficheros': Counter()}
    for t, ent in ((v, k) for k, v in TABLA_DE.items()):
        for r in tablas.get(t) or ():
            cob['obras'][(r['empresa'], ent, r['periodo'], r['etapa'])] += 1
    for r in tablas.get('documentos') or ():
        cob['documentos'][(r['empresa'], r['entregable'], r['periodo'], r['etapa'])] += 1
    for l in lecturas:
        f = l['fuente']
        e = empresa_de(f.get('empresa'))
        for r in l.get('registros') or ():
            cob['ficheros'][(seudonimo(e, sal), r.get('entregable') or f.get('entregable') or GENERAL,
                             str(f.get('periodo') or ''), r.get('etapa') or f.get('etapa') or 'sin_etapa')] += 1
    nulos = {t: {c: sum(1 for r in filas if r.get(c) in (None, '', [])) for c in sorted(CAMPOS[t])}
             for t, filas in tablas.items() if t in CAMPOS}
    return {'cobertura': {k: [{'empresa': e, 'entregable': g, 'periodo': p, 'etapa': s, 'n': n}
                              for (e, g, p, s), n in sorted(c.items())] for k, c in cob.items()},
            'filas': {t: len(v) for t, v in tablas.items()}, 'nulos_por_campo': nulos}

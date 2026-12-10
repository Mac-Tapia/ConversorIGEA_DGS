"""Catálogo de lo publicado por el regulador, recorriendo su sitio (116:RF-18, T7b).

El corpus de la T7 (``aplicacion/corpus_regulatorio.py``) baja lo que dice un catálogo ``{"publicados": [{url, empresa,
periodo, clase, nombre}]}``; aquí se arma ese catálogo desde las páginas públicas del regulador, sin escribir en el código
el nombre de ninguna empresa (el conversor es universal: las empresas salen de lo que publica el sitio):

- los procesos del VAD y del PIT, desde sus páginas índice (cada proceso es una página hija); de la página índice del PIT
  solo entran los planes de inversión y sus modificaciones (``pit_proceso``) y las liquidaciones anuales
  (``pit_liquidacion``): los peajes y la asignación de pago entre generadores no son del corpus;
- la aprobación anual de las altas y bajas, enlazada desde esas páginas índice (``pit_liquidacion``);
- los ciclos del VNR, con el descubrimiento oficial de la 080 (``paginas_de_ciclos`` y ``parse_official_publications``);
- el informe mensual de supervisión del PIT que enlaza su página, y las semillas: ficheros conocidos que ninguna página
  enlaza ya (los informes de meses anteriores, las resoluciones de multas), que entran solo si el sitio los confirma.

La empresa de un fichero sale de la carpeta numerada de su ruta («5.1 <empresa>/Carta.zip»), de su nombre numerado
(«2.11 <empresa>.zip»), del rótulo de su recurso («Recurso de reconsideración de <empresa>») o de un rótulo igual al
nombre del fichero; lo común del proceso (resoluciones, informes, cronogramas) va con la empresa ``general``. El
periodo es el del proceso (los años de su página) o el mes del informe.

Solo se pide a los hosts oficiales (los de ``official.DEFAULT_ALLOWED_HOSTS``) y por https, con la salida
``corpus_regulatorio`` encendida (086:RF-22); cada redirección se mira antes de seguirla. Lo bajado es dato no confiable: aquí
solo se leen sus enlaces como texto.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from html import unescape
from html.parser import HTMLParser
from pathlib import PurePosixPath
from typing import Any
from unicodedata import combining, normalize
from urllib.parse import unquote, urljoin, urlparse

from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import (
    PORTAL_VNR,
    is_allowed_official_url,
    paginas_de_ciclos,
    parse_official_publications,
)
from convertersmartgrid.dominio.salidas_red import (
    RedireccionRechazada,
    get_sin_redireccion_ajena,
    motivo_apagada,
    salida_permitida,
)

#: Empresa de lo común de un proceso: estable y no vacía, para que el resumen lo cuente como una empresa más.
GENERAL = 'general'
_PR = 'https://www.osinergmin.gob.pe/seccion/institucional/regulacion-tarifaria/procesos-regulatorios'
#: Las páginas de partida, por lo que dan: índice de procesos del VAD, índice del PIT (SST y SCT), portal del VNR y la
#: página de la supervisión del PIT con su informe mensual vigente.
INICIOS: dict[str, str] = {
    'vad': _PR + '/electricidad/vad',
    'pit': _PR + '/electricidad/fijacion-SST-SCT',
    'vnr': PORTAL_VNR,
    'pit_supervision': 'https://www.osinergmin.gob.pe/empresas/electricidad/transmision/plan-inversiones',
}
_CLASES = ('pit_proceso', 'pit_supervision', 'pit_liquidacion', 'vad', 'vnr', 'sancion')
_AGENTE = 'ConverterSmartGrid-corpus/1.0'
_EXTENSIONES = frozenset({'.pdf', '.zip', '.rar', '.7z', '.xls', '.xlsx', '.xlsm', '.xlsb', '.doc', '.docx', '.ppt',
                          '.pptx', '.csv', '.mdb', '.accdb', '.kmz', '.kml', '.dbf', '.gpkg', '.sqlite', '.db',
                          '.geojson'})
_PIT_PROCESO = re.compile(r'plan-?inv|pinv|planinv|plan-transmision', re.IGNORECASE)
_PIT_LIQUIDACION = re.compile(r'(^|-)liq', re.IGNORECASE)
_ALTAS_BAJAS = re.compile(r'/actividades-relacionadas/[^/]*altas[^/]*bajas[^/]*$', re.IGNORECASE)
#: «2.11 Empresa», «5.1 Empresa», y también unido por guiones («14-Empresa», «2-1-9-Empresa»: así numera el PIT 2021-2025
#: la propuesta inicial de cada empresa). Una fecha de seis cifras («190906-OFI-…») no es un número de orden.
_NUMERADO = re.compile(r'^\s*\d{1,3}(?:[._-]\d{1,3})*(?:\.?\s+|[.-](?=[^\d\s]))(\S.*)$')
_RECURSO = re.compile(r'reconsideraci.n\s+(?:de|interpuesto\s+por|presentado\s+por)\s+(?:la\s+empresa\s+)?(.+)$', re.IGNORECASE)
_MESES = {'ene': 1, 'feb': 2, 'mar': 3, 'abr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'ago': 8, 'set': 9, 'sep': 9,
          'oct': 10, 'nov': 11, 'dic': 12}
#: Primeras palabras de los rótulos de documentos del regulador: un nombre numerado que empieza así es un documento del
#: proceso («2.16 Resolución…», «1.4 Oficio…», «2.6 Video Audiencia»), no una empresa.
_DOCUMENTALES = frozenset({
    'absolucion', 'acta', 'actas', 'adjunto', 'adjuntos', 'agenda', 'analisis', 'anexo', 'anexos', 'apertura',
    'aplicativo', 'archivo', 'archivos', 'area', 'areas', 'audiencia', 'audiencias', 'aviso', 'avisos', 'base',
    'bases', 'bbdd', 'calculo', 'calculos', 'calificacion', 'cargo', 'cargos', 'carta', 'cartas', 'comentario',
    'comentarios', 'consolidado', 'convocatoria', 'costos', 'criterios', 'cronograma', 'cuadro', 'cuadros',
    'datos', 'decreto', 'directiva', 'documento', 'documentos', 'estudio', 'estudios', 'evaluacion', 'exposicion',
    'exposiciones', 'fe', 'ficha', 'fichas', 'fijacion', 'formato', 'formatos', 'glosario', 'guia', 'hoja',
    'hojas', 'impacto', 'indice', 'informacion', 'informe', 'informes', 'instructivo', 'invitacion',
    'levantamiento', 'ley', 'liquidacion', 'lista', 'listado', 'manual', 'mapa', 'mapas', 'matriz', 'memoria',
    'metodologia', 'modelo', 'modelos', 'modificacion', 'norma', 'normas', 'nota', 'notas', 'observaciones',
    'oficio', 'oficios', 'opinion', 'opiniones', 'otros', 'plano', 'planos', 'plantilla', 'pliego', 'pliegos',
    'precios', 'presentacion', 'presentaciones', 'presupuesto', 'procedimiento', 'programa', 'propuesta',
    'propuestas', 'proyecto', 'publicacion', 'publicaciones', 'recurso', 'recursos', 'registro', 'reglamento',
    'relacion', 'reporte', 'reportes', 'resolucion', 'resoluciones', 'respuesta', 'respuestas', 'resumen',
    'revision', 'separata', 'solicitud', 'solicitudes', 'supervision', 'sustento', 'sustentos', 'tabla', 'tablas',
    'terminos', 'tomo', 'varios', 'verificacion', 'version', 'video', 'volumen',
})

Leer = Callable[[str], str]
Medir = Callable[[str], 'int | None']


class CatalogoError(RuntimeError):
    pass


class _Enlaces(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._href: str | None = None
        self._texto: list[str] = []
        self.enlaces: list[tuple[str, str]] = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == 'a':
            self._href, self._texto = dict(attrs).get('href'), []

    def handle_data(self, data):
        if self._href is not None:
            self._texto.append(data)

    def handle_endtag(self, tag):
        if tag.lower() == 'a' and self._href is not None:
            self.enlaces.append((self._href, _limpio(' '.join(self._texto))))
            self._href = None


def _limpio(texto: str) -> str:
    return re.sub(r'\s+', ' ', texto.replace('\u200b', ' ')).strip()


def _plano(texto: str) -> str:
    """Sin tildes ni mayúsculas, solo letras y cifras: la clave con la que se comparan dos nombres de empresa."""
    sin = ''.join(c for c in normalize('NFKD', texto) if not combining(c))
    return re.sub(r'[^a-z0-9]', '', sin.casefold())


def _enlaces(pagina: str, html: str) -> list[tuple[str, str]]:
    """Los enlaces de la página, absolutos y sin ancla; el portal guarda algunas tablas como HTML escapado (080:RF-2)."""
    p = _Enlaces()
    p.feed(unescape(html))
    return [(urljoin(pagina, h.strip()).split('#', 1)[0], t) for h, t in p.enlaces if h and h.strip()]


def _es_documento(url: str) -> bool:
    return is_allowed_official_url(url) and PurePosixPath(urlparse(url).path).suffix.lower() in _EXTENSIONES


def _periodo_de(texto: str) -> str:
    """Los años del proceso: «…-2026-2030-y-2027-2031» → «2026-2030_2027-2031»; «…-2025» → «2025»."""
    anios = re.findall(r'(?<!\d)((?:19|20)\d{2})(?!\d)', texto)
    if len(anios) == 4:
        return f'{anios[0]}-{anios[1]}_{anios[2]}-{anios[3]}'
    return '-'.join(anios[:2]) if anios else ''


def _periodo_de_informe(nombre: str) -> str:
    """El mes de un informe por su nombre: «…-2026-10.pdf», «…-02-2023.pdf», «…-dic2020.pdf» o «…-enero2023.pdf»."""
    base = PurePosixPath(nombre).stem.lower()
    m = re.search(r'([a-z]{3,10})[-_ ]?((?:19|20)\d{2})$', base)
    if m and m.group(1)[:3] in _MESES:
        return f'{m.group(2)}-{_MESES[m.group(1)[:3]]:02d}'
    m = re.search(r'(?<!\d)(\d{1,2})-((?:19|20)\d{2})$', base)
    if m and 1 <= int(m.group(1)) <= 12:
        return f'{m.group(2)}-{int(m.group(1)):02d}'
    m = re.search(r'((?:19|20)\d{2})-(\d{2})$', base)
    if m and 1 <= int(m.group(2)) <= 12:
        return f'{m.group(1)}-{m.group(2)}'
    anios = re.findall(r'(?<!\d)((?:19|20)\d{2})(?!\d)', base)
    return anios[-1] if anios else ''


def _nombre_de_empresa(texto: str) -> str:
    """El nombre limpio («ST4 <empresa> (AD8) S.A.» → «<empresa>»), o vacío si es el rótulo de un documento."""
    t = _limpio(texto.replace('_', ' '))
    t = re.sub(r'^sector\s+t.pico\s+\S+\s*-\s*', '', t, flags=re.IGNORECASE)
    t = re.sub(r'^(?:ST\s*\d+|STE|SER|ST)\s+', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\s+-\s+S\.?\s?E\.?\s?R?\.?\s.*$', '', t, flags=re.IGNORECASE)
    t = re.sub(r'\((?:AD|A\.D\.)[^)]*\)', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'\b(?:complementaria|AD\s*\d+(?:\s*(?:y|,|-)\s*\d+)*)\b', ' ', t, flags=re.IGNORECASE)
    t = re.sub(r'[\s,]+S\.?\s?A\.?(?:\s?A\.?|\s?C\.?)?$', '', _limpio(t), flags=re.IGNORECASE)
    t = _limpio(t).strip(' -.,')
    # La primera palabra hasta el primer signo: «Informe-Tecnico-054-2020-GRT» es un informe, no una empresa (09-12).
    # También la primera palabra pegada a la siguiente: «02-HojaInformativa-…» es una hoja informativa (09-12).
    palabra = re.split(r'[^\wÁÉÍÓÚÑáéíóúñ]+', t, maxsplit=1)[0] if t else ''
    pegada = re.match(r'[A-ZÁÉÍÓÚÑ]?[a-záéíóúñ]+', palabra)
    primeras = {_plano(palabra), _plano(pegada.group(0)) if pegada else ''}
    if len(_plano(t)) < 3 or not re.search(r'[A-Za-zÁÉÍÓÚÑáéíóúñ]', t) or primeras & _DOCUMENTALES:
        return ''
    return t


def _empresa(url: str, rotulo: str) -> str:
    """De quién es el fichero: su carpeta numerada, su nombre numerado, el rótulo de su recurso o un rótulo igual al
    nombre del fichero; si nada lo dice, es de todas (``general``)."""
    partes = [p for p in unquote(urlparse(url).path).split('/') if p]
    for carpeta in partes[:-1]:
        m = _NUMERADO.match(carpeta)
        if m and (nombre := _nombre_de_empresa(m.group(1))):
            return nombre
    raiz = PurePosixPath(partes[-1]).stem if partes else ''
    for texto in (raiz, rotulo):
        m = _NUMERADO.match(texto)
        if m and (nombre := _nombre_de_empresa(m.group(1))):
            return nombre
    m = _RECURSO.search(rotulo)
    if m and (nombre := _nombre_de_empresa(m.group(1))):
        return nombre
    if (rotulo and not _NUMERADO.match(raiz) and _plano(rotulo) == _plano(raiz)
            and (nombre := _nombre_de_empresa(raiz))):
        return nombre
    return GENERAL


def _hijas(hub: str, html: str) -> list[str]:
    """Las páginas de cada proceso: las que cuelgan de la ruta de la página índice."""
    base = urlparse(hub).path.rstrip('/').lower() + '/'
    vistas: dict[str, None] = {}
    for url, _ in _enlaces(hub, html):
        ruta = urlparse(url).path
        if (is_allowed_official_url(url) and ruta.lower().startswith(base) and ruta.rstrip('/').lower() + '/' != base
                and not PurePosixPath(ruta).suffix):
            vistas.setdefault(url.rstrip('/'), None)
    return list(vistas)


def _altas_y_bajas(pagina: str, html: str) -> list[str]:
    return [u for u, _ in _enlaces(pagina, html) if is_allowed_official_url(u) and _ALTAS_BAJAS.search(urlparse(u).path)]


def _clase_pit(pagina: str) -> str | None:
    slug = urlparse(pagina).path.rstrip('/').rsplit('/', 1)[-1]
    if _PIT_PROCESO.search(slug):
        return 'pit_proceso'
    if _PIT_LIQUIDACION.search(slug):
        return 'pit_liquidacion'
    return None


def descubrir(leer: Leer, *, inicios: Mapping[str, str] | None = None, medir: Medir | None = None,
              semillas: Iterable[Mapping[str, Any]] = (), esperar: Callable[[], None] | None = None,
              procesos: Iterable[str] = ()) -> dict[str, Any]:
    """116:RF-18: recorre el sitio desde ``inicios`` y devuelve el catálogo (``publicados``, cada uno con url, clase,
    empresa, periodo, nombre, tamaño y página), las páginas leídas, las que no son del corpus y los errores (una página
    que falla no oculta las demás). ``medir(url)`` da el tamaño por cabeceras, o None si el fichero no responde."""
    inicios = dict(INICIOS if inicios is None else inicios)
    out: dict[str, Any] = {'publicados': [], 'paginas': [], 'omitidas': [], 'errores': []}
    vistos: set[str] = set()
    nombres: dict[str, str] = {}   # clave plana → primera forma vista: la misma empresa se escribe de varias maneras

    def pagina(url: str) -> str | None:
        try:
            html = leer(url)
        except Exception as exc:  # noqa: BLE001 - se anota con su motivo y se sigue (como official, 080:RF-17)
            out['errores'].append({'url': url, 'motivo': str(exc) or type(exc).__name__})
            return None
        finally:
            if esperar is not None:
                esperar()
        out['paginas'].append(url)
        return html

    def anotar(url: str, clase: str, empresa: str, periodo: str, origen: str, tamano: int | None = None,
               medido: bool = False) -> None:
        if url in vistos:
            return
        if not periodo:
            out['errores'].append({'url': url, 'motivo': 'sin periodo en la página ni en el nombre'})
            return
        if medir is not None and not medido:
            tamano = medir(url)
            if esperar is not None:
                esperar()
        vistos.add(url)
        empresa = nombres.setdefault(_plano(empresa), empresa) if empresa != GENERAL else GENERAL
        entrada = {'url': url, 'clase': clase, 'empresa': empresa, 'periodo': periodo,
                   'nombre': PurePosixPath(unquote(urlparse(url).path)).name, 'tamano': tamano, 'pagina': origen}
        out['publicados'].append({**entrada, 'proceso': proceso_de(entrada)})

    def documentos(url: str, html: str, clase: str) -> None:
        periodo = _periodo_de(urlparse(url).path.rstrip('/').rsplit('/', 1)[-1])
        for doc, rotulo in _enlaces(url, html):
            if _es_documento(doc):
                anotar(doc, clase, _empresa(doc, rotulo), periodo or _periodo_de(doc), url)

    altas: dict[str, None] = {}
    # Las páginas de proceso pedidas una a una (usuario, 09-12: el PIT 2021-2025 primero, sin esperar el recorrido entero).
    for hija in procesos:
        clase = 'vad' if '/vad/' in urlparse(hija).path.lower() else _clase_pit(hija)
        if clase is None:
            out['omitidas'].append(hija)
        elif (sub := pagina(hija)) is not None:
            documentos(hija, sub, clase)
    for tipo in ('vad', 'pit'):
        if tipo not in inicios or (html := pagina(inicios[tipo])) is None:
            continue
        altas.update(dict.fromkeys(_altas_y_bajas(inicios[tipo], html)))
        for hija in _hijas(inicios[tipo], html):
            clase = 'vad' if tipo == 'vad' else _clase_pit(hija)
            if clase is None:
                out['omitidas'].append(hija)
                continue
            if (sub := pagina(hija)) is not None:
                altas.update(dict.fromkeys(_altas_y_bajas(hija, sub)))
                documentos(hija, sub, clase)
    for url in altas:
        if (html := pagina(url)) is not None:
            documentos(url, html, 'pit_liquidacion')
    if 'vnr' in inicios and (portal := pagina(inicios['vnr'])) is not None:
        for ciclo in paginas_de_ciclos(portal, hub=inicios['vnr']):
            if (html := pagina(ciclo)) is None:
                continue
            for p in parse_official_publications(ciclo, html):
                if _es_documento(p.download_url):
                    anotar(p.download_url, 'vnr', p.company or GENERAL,
                           p.period_label or _periodo_de(p.download_url), ciclo)
    if 'pit_supervision' in inicios and (html := pagina(inicios['pit_supervision'])) is not None:
        for doc, _ in _enlaces(inicios['pit_supervision'], html):
            if _es_documento(doc) and re.search(r'(^|[-_])pit([-_]|$)', PurePosixPath(urlparse(doc).path).stem, re.IGNORECASE):
                anotar(doc, 'pit_supervision', GENERAL, _periodo_de_informe(doc), inicios['pit_supervision'])
    for s in semillas:
        url, clase = str(s.get('url') or ''), str(s.get('clase') or '')
        if url in vistos:
            continue
        if clase not in _CLASES:
            out['errores'].append({'url': url, 'motivo': f'clase desconocida {clase!r}'})
            continue
        if not is_allowed_official_url(url):
            out['errores'].append({'url': url, 'motivo': 'host no oficial o sin https: no se pide'})
            continue
        tamano = medir(url) if medir is not None else None
        if esperar is not None and medir is not None:
            esperar()
        if medir is not None and tamano is None:
            out['errores'].append({'url': url, 'motivo': 'el sitio no responde: la semilla no entra'})
            continue
        periodo = str(s.get('periodo') or '') or (_periodo_de_informe(url) if clase == 'pit_supervision'
                                                    else _periodo_de(PurePosixPath(urlparse(url).path).stem))
        anotar(url, clase, str(s.get('empresa') or GENERAL), periodo, 'semilla', tamano, medido=True)
    return out


def proceso_de(entrada: Mapping[str, Any]) -> str:
    """El proceso del regulador de un fichero, con la forma de las carpetas del corpus que ya hay
    («PIT_2025_2029», «PIT_2025_2029_MODIFICACION», «VAD_2026_2030_2027_2031»): un periodo del PIT y su modificación son
    procesos distintos aunque compartan años (usuario, 2026-12-09: cada periodo en su carpeta propia)."""
    clase, periodo = entrada['clase'], str(entrada.get('periodo') or '')
    slug = urlparse(str(entrada.get('pagina') or '')).path.rstrip('/').rsplit('/', 1)[-1]
    anios = periodo.replace('-', '_')
    if clase == 'pit_supervision':
        return 'SUPERVISION_PIT'
    if clase == 'sancion':
        return 'SANCION'
    if clase == 'pit_proceso':
        return f'PIT_{anios}' + ('_MODIFICACION' if re.search(r'mod', slug, re.IGNORECASE) else '')
    if clase == 'pit_liquidacion':
        return ('ALTAS_BAJAS_' if re.search(r'altas', slug, re.IGNORECASE) else 'LIQUIDACION_SST_SCT_') + anios
    return f'{clase.upper()}_{anios}'


def leer_siglas(datos: Any) -> list[tuple[list[str], str]]:
    """Las siglas de carpeta de cada empresa (``{"siglas": [{"alias": "nombre|otro nombre|SIGLA", "sigla": "X"}]}``),
    de la configuración local del corpus, fuera de git: el código no nombra ninguna empresa."""
    filas = datos.get('siglas') if isinstance(datos, Mapping) else None
    if not isinstance(filas, list):
        raise CatalogoError('las siglas no traen la lista «siglas»')
    out = []
    for i, f in enumerate(filas):
        alias = [a.strip() for a in re.split(r'[|,]', str(f.get('alias') or '')) if a.strip()]
        if not alias or not str(f.get('sigla') or '').strip():
            raise CatalogoError(f'siglas[{i}]: faltan alias o sigla')
        out.append((alias, str(f['sigla']).strip()))
    return out


def _sigla(empresa: str, siglas: Iterable[tuple[list[str], str]]) -> str:
    """La sigla de la empresa: un alias de seis letras o más dentro del nombre, o uno corto como palabra entera; si
    ninguno coincide, el nombre mismo en mayúsculas y sin signos."""
    if empresa == GENERAL:
        return GENERAL
    plano, palabras = _plano(empresa), set(re.split(r'[^a-z0-9]+', _plano_espaciado(empresa)))
    for alias, sigla in siglas:
        for a in alias:
            c = _plano(a)
            if (len(c) >= 6 and c in plano) or (len(c) < 6 and c in palabras):
                return sigla
    return re.sub(r'[^A-Z0-9]+', '_', _plano_espaciado(empresa).upper()).strip('_') or GENERAL


def _plano_espaciado(texto: str) -> str:
    return ''.join(c for c in normalize('NFKD', texto) if not combining(c)).casefold()


def ruta_por_empresa(p, siglas: Iterable[tuple[list[str], str]]) -> str:
    """La ruta del corpus en carpetas por empresa, la de las descargas que ya hay: ``empresas/<SIGLA>/descargas/
    <PROCESO>/<host>/<ruta del servidor>``, y los informes de supervisión del PIT en ``supervision_pit/<nombre>``.
    ``p`` es un ``Publicado`` del corpus (con su proceso). Los caracteres que Windows no admite se cambian por «_»."""
    def seguro(s: str) -> str:
        return re.sub(r'[<>:"|?*\x00-\x1f]', '_', s).rstrip(' .') or '_'

    url = urlparse(p.url)
    if p.clase == 'pit_supervision':
        return 'supervision_pit/' + seguro(PurePosixPath(unquote(url.path)).name)
    proceso = p.proceso or proceso_de({'clase': p.clase, 'periodo': p.periodo})
    partes = [seguro(s) for s in unquote(url.path).split('/') if s]
    return '/'.join(['empresas', seguro(_sigla(p.empresa, siglas)), 'descargas', seguro(proceso), url.hostname or '_',
                     *partes])


def priorizar(publicados: Iterable[Mapping[str, Any]], tope: int,
              excluir: Callable[[Mapping[str, Any]], bool] | None = None) -> tuple[list[dict], list[dict]]:
    """116:RF-18: bajo un tope de bytes, primero el fichero más pequeño de cada clase, empresa y periodo (así el resumen
    los nombra todos), después el resto de menor a mayor mientras quepa. Devuelve (los que entran, los que no)."""
    lista = [dict(p) for p in publicados]
    orden = {id(p): i for i, p in enumerate(lista)}
    fuera = [p for p in lista if excluir is not None and excluir(p)]
    resto = [p for p in lista if not (excluir is not None and excluir(p))]

    def peso(p: Mapping[str, Any]) -> float:
        return p['tamano'] if isinstance(p.get('tamano'), int) else float('inf')

    primeros: dict[tuple, dict] = {}
    for p in sorted(resto, key=peso):
        primeros.setdefault((p['clase'], p['empresa'], p['periodo']), p)
    elegidos, total, ya = [], 0, {id(p) for p in primeros.values()}
    for fase in (sorted(primeros.values(), key=peso), sorted((p for p in resto if id(p) not in ya), key=peso)):
        for p in fase:
            t = p['tamano'] if isinstance(p.get('tamano'), int) else 0
            if total + t <= tope:
                elegidos.append(p)
                total += t
            else:
                fuera.append(p)
    return elegidos, sorted(fuera, key=lambda p: orden[id(p)])


_SESION: list[Any] = []


def _http(http):
    """Una sesión reutilizada: con una conexión nueva por pedido, el sitio tardaba unos 6 s en aceptar cada una
    (2026-12-09, primer recorrido: cinco pedidos cada 30 s); con la conexión abierta, un pedido sigue al otro."""
    if http is not None:
        return http
    if not _SESION:
        try:
            import requests
        except ImportError as exc:  # pragma: no cover - requests va en los requisitos
            raise CatalogoError('leer el sitio del regulador requiere «requests»') from exc
        _SESION.append(requests.Session())
    return _SESION[0]


def _pedir(url: str, http, **kw):
    """Un pedido a un host oficial, con la salida encendida y cada redirección mirada antes de seguirla."""
    if not is_allowed_official_url(url):
        raise CatalogoError(f'{url}: host no oficial o sin https')
    if not salida_permitida('corpus_regulatorio'):                                    # 086:RF-22
        raise CatalogoError(motivo_apagada('corpus_regulatorio'))
    try:
        return get_sin_redireccion_ajena(http, url, admitir=is_allowed_official_url,
                                         headers={'User-Agent': _AGENTE, **kw.pop('headers', {})}, **kw)
    except RedireccionRechazada as exc:
        raise CatalogoError(str(exc)) from exc


def leer_pagina_oficial(url: str, *, http=None) -> str:
    """El HTML de una página oficial; UTF-8 o, si no lo es, Windows-1252 (las páginas de resoluciones)."""
    r = _pedir(url, _http(http), timeout=(20, 90))
    r.raise_for_status()
    contenido = r.content
    try:
        return contenido.decode('utf-8')
    except UnicodeDecodeError:
        return contenido.decode('cp1252', errors='replace')


def medir_oficial(url: str, *, http=None) -> int | None:
    """El tamaño del fichero por sus cabeceras (0 si el sitio no lo dice), o None si no responde.

    Se pide el primer byte (``Range: bytes=0-0``) y se lee el total de ``Content-Range``: el servidor de los procesos
    respondía al HEAD con «Content-Length: 20» para cualquier fichero (2026-12-09, todo el PIT 2021-2025 medía 20 bytes).
    Si el servidor no admite rangos, vale el ``Content-Length`` de la respuesta entera, que no se lee."""
    try:
        r = _pedir(url, _http(http), stream=True, timeout=(20, 60), headers={'Range': 'bytes=0-0'})
        r.raise_for_status()
    except CatalogoError:
        raise
    except OSError:                          # los de ``requests`` (conexión, plazo, 4xx/5xx) heredan de OSError
        return None                          # un fichero que no responde no entra; el motivo lo anota quien llama
    try:
        cabeceras = getattr(r, 'headers', None) or {}
        total = re.search(r'/(\d+)\s*$', str(cabeceras.get('Content-Range') or ''))
        valor = total.group(1) if total else str(cabeceras.get('Content-Length') or '0')
        return int(valor) if valor.isdigit() else 0
    finally:
        r.close()


def obtener_oficial(url: str, desde: int, *, http=None):
    """El transporte de la descarga del corpus: ``(código, trozos)``, con ``Range`` al reanudar."""
    r = _pedir(url, _http(http), stream=True, timeout=(20, 300),
               headers={'Range': f'bytes={desde}-'} if desde else {})

    def trozos():
        try:
            yield from r.iter_content(1 << 20)
        finally:
            r.close()

    return r.status_code, trozos()

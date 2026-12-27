"""El F-100 del periodo nuevo en el espacio de la web: sus fuentes, su huella y su construcción (spec 107, RF-210 a
RF-230).

El operador sube las fuentes por la web (las mismas «fuentes de la empresa» que usan todos los módulos) y el libro se
reconstruye solo: cada subida relanza la construcción, que no se repite si la huella de las fuentes no cambió (sin
trabajo doble). Lo que se reconstruye y lo que queda como hueco se guarda en ``derivados/pit_f100/estado.json``.

- Fuentes: el F-100 vigente (plantilla, clase «f100»), la medición, las exógenas, las ventas, la proyección elegida,
  las cargas nuevas y la red. Una fuente ya cargada para otro módulo (los libros de demanda de la calibración, la
  proyección de la 031, el bloque de cargas) se toma de allí, con su origen a la vista.
- Productores: una clase puede tener un productor del conversor que arma sus tablas (``f100_productores``); sin
  productor, el libro de la fuente se lee como tablas y se casa por rótulos.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ...aplicacion import fuentes_empresa as fe
from ...dominio.pit import PitError
from ...dominio.util import sha256_file, write_json_atomic
from . import f100_barras
from . import formatos_plantilla as fp

CARPETA = Path('derivados') / 'pit_f100'
ESTADO = 'estado.json'
AJUSTES = 'ajustes.json'
CONFIG = Path(__file__).resolve().parents[4] / 'config' / 'pit_f100_fuentes.json'
#: La versión del método: al cambiar lo que se escribe con las mismas fuentes, sube, y el libro se rehace solo.
METODO = '107:RF-330..347'
#: El nombre del libro que se construye: el de la plantilla con el sufijo del periodo nuevo.
SUFIJO = '_periodo_{anio}'


def cargar_config(ruta: Path | str | None = None) -> dict[str, Any]:
    datos = json.loads(Path(ruta or CONFIG).read_text(encoding='utf-8'))
    if datos.get('esquema') != 'pit_f100_fuentes_v1':
        raise PitError(f'{Path(ruta or CONFIG).name}: esquema {datos.get("esquema")!r} desconocido')
    return datos


def clases_f100(config: Mapping[str, Any] | None = None) -> set[str]:
    """Las clases de fuente que alimentan el F-100 (las que relanzan la construcción al subirse)."""
    config = config or cargar_config()
    return {f['clase'] for f in config['fuentes']} | {c for f in config['fuentes'] for c in f.get('tambien', ())}


def _carpeta(raiz: Path | str) -> Path:
    return Path(raiz) / CARPETA


def leer_ajustes(raiz: Path | str) -> dict[str, Any]:
    ruta = _carpeta(raiz) / AJUSTES
    return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}


_SIN_CAMBIO = object()
_LETRA = re.compile(r'^[A-Z]{1,3}$')


def guardar_ajustes(raiz: Path | str, *, anio_base: Any = _SIN_CAMBIO, registros: Any = _SIN_CAMBIO,
                    f107_muestra: Any = _SIN_CAMBIO, sein_maxima: Any = _SIN_CAMBIO,
                    barras: Any = _SIN_CAMBIO) -> dict[str, Any]:
    """Los ajustes del operador: el año base del periodo nuevo (sin él, el de la medición), en «Registros» qué
    medidores van a cada columna cuando el formato no lo dice (107:RF-232: dos barras de la misma tensión en una SET),
    la muestra de los modelos del F-107 (107:RF-236, ``{'desde': año, 'hasta': año}``; sin ella, toda la historia) y el
    instante de la máxima demanda del SEIN del año base (107:RF-229: la coincidente del F-113; sin él, hueco).
    Lo que no se pasa se conserva."""
    datos = leer_ajustes(raiz)
    if sein_maxima is not _SIN_CAMBIO:
        if sein_maxima in (None, ''):
            datos.pop('sein_maxima', None)
        else:
            try:
                instante = datetime.fromisoformat(str(sein_maxima).strip())
            except ValueError as exc:
                raise PitError(f'máxima del SEIN «{sein_maxima}»: se escribe «AAAA-MM-DD HH:MM»') from exc
            if not fp.ANIO_MIN <= instante.year <= fp.ANIO_MAX:
                raise PitError(f'máxima del SEIN: el año {instante.year} está fuera de {fp.ANIO_MIN}–{fp.ANIO_MAX}')
            datos['sein_maxima'] = instante.isoformat(sep=' ', timespec='minutes')
    if barras is not _SIN_CAMBIO:
        # 107:RF-341: alimentador → código de barra del F-100, para las SET que la estructura no permite ubicar.
        datos['barras'] = {str(a).strip().upper(): str(b).strip() for a, b in dict(barras or {}).items()
                           if str(a).strip() and str(b or '').strip()}
    if f107_muestra is not _SIN_CAMBIO:
        muestra = {}
        for k, v in dict(f107_muestra or {}).items():
            if k not in ('desde', 'hasta'):
                raise PitError(f'la muestra del F-107 lleva «desde» y «hasta», no «{k}»')
            if v is not None:
                if not fp.ANIO_MIN <= int(v) <= fp.ANIO_MAX:
                    raise PitError(f'muestra del F-107: {v} fuera de {fp.ANIO_MIN}–{fp.ANIO_MAX}')
                muestra[k] = int(v)
        if 'desde' in muestra and 'hasta' in muestra and muestra['desde'] >= muestra['hasta']:
            raise PitError(f'muestra del F-107: {muestra["desde"]} no es anterior a {muestra["hasta"]}')
        datos['f107_muestra'] = muestra
    if anio_base is not _SIN_CAMBIO:
        if anio_base is not None and not fp.ANIO_MIN <= int(anio_base) <= fp.ANIO_MAX:
            raise PitError(f'año base {anio_base}: fuera de {fp.ANIO_MIN}–{fp.ANIO_MAX}')
        datos['anio_base'] = None if anio_base is None else int(anio_base)
    if registros is not _SIN_CAMBIO:
        limpio: dict[str, list[str]] = {}
        for letra, medidores in dict(registros or {}).items():
            c = str(letra).strip().upper()
            if not _LETRA.match(c):
                raise PitError(f'«{letra}» no es la letra de una columna de «Registros»')
            ms = [' '.join(str(m).split()) for m in (medidores or ()) if str(m).strip()]
            if ms:
                limpio[c] = ms
        datos['registros'] = limpio
    write_json_atomic(_carpeta(raiz) / AJUSTES, datos)
    return datos


def leer_estado(raiz: Path | str) -> dict[str, Any] | None:
    ruta = _carpeta(raiz) / ESTADO
    return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else None


def fuentes_del_espacio(raiz: Path | str, config: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Una fila por fuente del F-100: cargada (con su fichero, huella, fecha y la clase de donde sale) o falta."""
    config = config or cargar_config()
    filas = []
    for f in config['fuentes']:
        hallada = None
        for clase in [f['clase'], *f.get('tambien', ())]:
            hallada = fe.vigente(raiz, clase)
            if hallada is not None:
                break
        fila = {'clase': f['clase'], 'rotulo': f['rotulo'], 'plantilla': bool(f.get('plantilla')),
                'cargada': hallada is not None}
        if hallada is not None:
            fila.update(nombre=hallada.nombre, huella=hallada.huella, fecha=hallada.registrada, id=hallada.id,
                        origen=hallada.clase)
        filas.append(fila)
    return filas


def huella_de_entradas(raiz: Path | str, config: Mapping[str, Any] | None = None,
                       contexto: Mapping[str, Any] | None = None) -> str:
    """La huella de lo que entra en la construcción: las fuentes vigentes, los ajustes del operador, las reglas y el
    contexto de la empresa (estructura y libro de medidores, 107:RF-231). Si no cambia, el libro no se reconstruye."""
    config = config or cargar_config()
    partes = [f'{f["clase"]}={f.get("origen", "")}:{f.get("huella", "")}' for f in fuentes_del_espacio(raiz, config)]
    ajustes = leer_ajustes(raiz)
    partes.append(f'anio_base={ajustes.get("anio_base")}')
    if ajustes.get('registros'):
        partes.append('registros=' + json.dumps(ajustes['registros'], sort_keys=True))
    if ajustes.get('f107_muestra'):
        partes.append('f107_muestra=' + json.dumps(ajustes['f107_muestra'], sort_keys=True))
    if ajustes.get('barras'):
        partes.append('barras=' + json.dumps(ajustes['barras'], sort_keys=True))
    if ajustes.get('sein_maxima'):
        partes.append(f'sein_maxima={ajustes["sein_maxima"]}')
    if contexto and contexto.get('huella'):
        partes.append(f'contexto={contexto["huella"]}')
    partes.append(f'metodo={METODO}')
    partes.append(json.dumps({'reglas': config['reglas'], 'calcular': config.get('calcular'),
                             'productores': config.get('productores')}, sort_keys=True))
    return hashlib.sha256('\n'.join(partes).encode('utf-8')).hexdigest()


def huella_de_contexto(medidores: Path | str | None, estructura: Any,
                       libro_red: Mapping[str, Any] | None = None, suministros: Path | str | None = None) -> str:
    """La huella del contexto de la empresa que usa la construcción: el libro de medidores, la estructura (SET con su
    nombre y siglas, y la SET de cada alimentador), las columnas declaradas del libro de la red del área y el libro de
    suministros (el alimentador de cada cliente del F-113)."""
    partes = [f'medidores={sha256_file(Path(medidores)) if medidores and Path(medidores).is_file() else ""}',
              f'libro_red={json.dumps(libro_red or {}, sort_keys=True, default=str)}']
    if suministros and Path(suministros).is_file():
        partes.append(f'suministros={sha256_file(Path(suministros))}')
    if estructura is not None:
        partes.append(json.dumps({'sets': sorted([s.codigo, s.nombre, list(s.siglas)]
                                                 for s in estructura.sets.values()),
                                  'alimentadores': sorted([a.codigo, a.set_codigo]
                                                          for a in estructura.alimentadores.values())},
                                 sort_keys=True))
    return hashlib.sha256('\n'.join(partes).encode('utf-8')).hexdigest()


def al_dia(raiz: Path | str, config: Mapping[str, Any] | None = None,
           contexto: Mapping[str, Any] | None = None) -> bool:
    """Si el libro construido corresponde a las fuentes de ahora (y sigue en disco)."""
    estado = leer_estado(raiz)
    if not estado or not estado.get('libro'):
        return False
    return (estado.get('huella') == huella_de_entradas(raiz, config, contexto)
            and (_carpeta(raiz) / estado['libro']).is_file())


def hojas_de_entrada(raiz: Path | str, config: Mapping[str, Any] | None = None,
                     contexto: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Para la web: las fuentes, las hojas de entrada de la última construcción con su estado y la fecha y huella de
    esa construcción. Sin construcción, las hojas salen de la clasificación de la plantilla, sin estado aún."""
    config = config or cargar_config()
    estado = leer_estado(raiz) or {}
    ajustes = leer_ajustes(raiz)
    return {'fuentes': fuentes_del_espacio(raiz, config), 'hojas': estado.get('hojas') or [],
            'construido': estado.get('fecha'), 'huella': estado.get('huella'), 'libro': estado.get('libro'),
            'anio_base': estado.get('anio_base') or ajustes.get('anio_base'),
            'anio_base_plantilla': estado.get('anio_base_plantilla'), 'al_dia': al_dia(raiz, config, contexto),
            'cierre': estado.get('cierre'), 'motivo': estado.get('motivo', ''),
            'registros': estado.get('registros') or [], 'declaradas': ajustes.get('registros') or {},
            'f107_muestra': ajustes.get('f107_muestra') or {}, 'sein_maxima': ajustes.get('sein_maxima'),
            'barras': ajustes.get('barras') or {}}


def _anio_de_la_medicion(clasificacion: fp.Clasificacion, tablas: Any) -> int | None:
    """El año base que trae la medición: la moda de los años de sus fechas (como en ``clasificar_libro``)."""
    from collections import Counter
    anios: Counter = Counter()
    for t in tablas or ():
        for fila in t.filas:
            for v in fila:
                if isinstance(v, datetime):
                    anios[v.year] += 1
    return anios.most_common(1)[0][0] if anios else None


def construir_en_espacio(raiz: Path | str, *, progreso: Callable[[str], None] | None = None,
                         config: Mapping[str, Any] | None = None, forzar: bool = False,
                         productores: Mapping[str, Callable[..., Any]] | None = None,
                         contexto: Mapping[str, Any] | None = None, conservar: bool = True) -> dict[str, Any]:
    """Construye el F-100 del periodo nuevo en ``derivados/pit_f100`` y deja su estado.

    ``conservar`` (107:RF-330): lo que ninguna fuente trae mantiene lo que la plantilla publica para ese mismo año (la
    historia de ventas, PBI y clientes; y todo el libro si el año base es el suyo). Sin él, queda como hueco.

    ``contexto`` es lo de la empresa que no es una fuente del módulo: la estructura (SET de cada alimentador y
    medidor), el libro «medidor por alimentador» de la calibración y su ``huella`` (``huella_de_contexto``).

    Sin cambios en la huella (y sin ``forzar``), devuelve el estado anterior marcado ``repetido``. Una fuente que falta
    deja sus hojas «sin fuente» con su motivo y las demás se actualizan igual; sin plantilla no hay libro."""
    raiz = Path(raiz)
    config = config or cargar_config()
    avisar = progreso or (lambda _m: None)
    huella = huella_de_entradas(raiz, config, contexto)
    previo = leer_estado(raiz)
    if not forzar and al_dia(raiz, config, contexto):
        return {**(previo or {}), 'repetido': True}
    filas = {f['clase']: f for f in fuentes_del_espacio(raiz, config)}
    plantilla_fila = next((f for f in filas.values() if f['plantilla']), None)
    ahora = datetime.now(timezone.utc).isoformat(timespec='seconds')
    if plantilla_fila is None or not plantilla_fila['cargada']:
        estado = {'huella': huella, 'fecha': ahora, 'libro': None, 'hojas': [],
                  'motivo': 'falta el F-100 vigente: súbalo como plantilla'}
        write_json_atomic(_carpeta(raiz) / ESTADO, estado)
        return estado
    plantilla = fe.ruta(raiz, plantilla_fila['id'])
    avisar('Clasificando la plantilla')
    clas = fp.clasificar_libro(plantilla)
    from . import f100_productores as prod
    productores = dict(prod.PRODUCTORES if productores is None else productores)
    fuentes: dict[str, Any] = {}
    motivos: dict[str, str] = {}
    for clase, f in filas.items():
        if f['plantilla']:
            continue
        if not f['cargada']:
            motivos[clase] = f'falta la fuente «{f["rotulo"]}» en el espacio'
            fuentes[clase] = None
            continue
        ruta = fe.ruta(raiz, f['id'])
        productor = productores.get(clase)
        if productor is None:
            fuentes[clase] = ruta
            continue
        try:
            fuentes[clase] = productor(raiz=raiz, ruta=ruta, clasificacion=clas, progreso=avisar) or None
        except PitError as exc:
            fuentes[clase], motivos[clase] = None, str(exc)
        if fuentes[clase] is None and clase not in motivos:
            motivos[clase] = f'la fuente «{f["rotulo"]}» no dio datos para el libro'
    anio = leer_ajustes(raiz).get('anio_base') or _anio_de_la_medicion(clas, fuentes.get('medicion')
                                                                         if isinstance(fuentes.get('medicion'), list)
                                                                         else None)
    if anio is None and filas.get('medicion', {}).get('cargada') and not isinstance(fuentes.get('medicion'), list):
        anio = _anio_de_la_medicion(clas, fp.tablas_de_fuente(fuentes['medicion']))
    if anio is None:
        estado = {'huella': huella, 'fecha': ahora, 'libro': None, 'hojas': [],
                  'motivo': 'falta el año base del periodo nuevo: declárelo o cargue la medición del año base'}
        write_json_atomic(_carpeta(raiz) / ESTADO, estado)
        return estado
    nombre = re.sub(r'[^\w.\- ]+', '_', Path(plantilla_fila['nombre']).stem) + SUFIJO.format(anio=anio) + \
        Path(plantilla).suffix
    calcular = [h.nombre for h in clas.hojas if any(re.search(p, h.nombre) for p in config.get('calcular') or ())]

    def recalcular(wb: Any, _clas: fp.Clasificacion) -> dict[str, Any]:
        from .recalculo import calcular as calc
        # 107:RF-345: las barras que el F-113 halló nuevas entran al final, con todas las hojas ya escritas en su sitio.
        base, nuevas = entorno.get('barras_nuevas') or (None, [])
        corridas = f100_barras.insertar(wb, base, nuevas) if base and nuevas else {}
        avisar(f'Calculando {", ".join(calcular)}')
        calculadas = calc(wb, calcular, nombre=nombre) if calcular else {}
        if base and (f113 := entorno['informes'].get('f113')):
            f113['avisos'] += f100_barras.cargas_que_no_llegan(base, calculadas.get('hojas') or {}, f113['incorporadas'], nuevas)
        return {**calculadas, 'formulas_corridas': corridas}
    # Los productores de hoja (Registros, F-106) leen del entorno lo que no está en las tablas de las fuentes; dejan en
    # ``informes`` lo que comprobaron (la barra y su medidor, el balance contra sus alimentadores), que queda al lado
    # del libro para que el operador vea de dónde sale cada columna.
    entorno: dict[str, Any] = {'fuentes': {c: (fe.ruta(raiz, f['id']) if f['cargada'] and not f['plantilla'] else None)
                                           for c, f in filas.items()},
                               'contexto': dict(contexto or {}), 'ajustes': leer_ajustes(raiz),
                               'motivos': motivos, 'progreso': avisar, 'informes': {}, 'conservar': conservar}
    resultado = fp.construir_libro(plantilla, _carpeta(raiz) / nombre, anio_base=int(anio), fuentes=fuentes,
                                   reglas=config['reglas'], motivos=motivos, clasificacion=clas, progreso=avisar,
                                   tras_escribir=recalcular,
                                   productores_hoja=prod.productores_de_hoja(config, entorno), conservar=conservar)
    calculado = resultado.pop('calculado') or {}
    write_json_atomic(_carpeta(raiz) / 'calculado.json', calculado)
    for clave, informe in entorno['informes'].items():
        write_json_atomic(_carpeta(raiz) / f'{clave}.json', informe)
    # «Sin cambios»: la hoja se reescribió desde las mismas fuentes que la vez anterior (mismo resultado).
    huellas = {c: f'{f.get("origen")}:{f.get("huella")}' for c, f in filas.items()}
    antes = {h['hoja']: h for h in (previo or {}).get('hojas') or ()}
    for h in resultado['hojas']:
        h['huella_fuentes'] = hashlib.sha256('|'.join(huellas.get(c, '') for c in h['clases']).encode()).hexdigest()
        if h['estado'] == 'actualizada' and antes.get(h['hoja'], {}).get('huella_fuentes') == h['huella_fuentes'] \
                and antes[h['hoja']].get('escritas') == h['escritas'] and previo.get('anio_base') == int(anio):
            h['estado'] = 'sin_cambios'
    huecos = [{'hoja': h['hoja'], **x} for h in resultado['hojas'] for x in h['huecos']]
    errores = {k: v for k, v in (calculado.get('errores') or {}).items() if v}
    cierre = {'huecos': len(huecos), 'celdas_sin_fuente': sum(x['celdas'] for x in huecos),
              'celdas_publicadas': sum(h['conservadas'] for h in resultado['hojas']),
              'calculadas': sorted((calculado.get('hojas') or {})), 'errores_de_calculo': errores,
              'completo': not huecos and not errores and bool(calculado.get('hojas'))}
    estado = {**resultado, 'huella': huella, 'fecha': ahora, 'cierre': cierre, 'motivo': '',
              'registros': [{k: c.get(k) for k in ('letra', 'cabecera', 'barra', 'set_codigo', 'medidores',
                                                   'alimentadores', 'origen', 'motivo', 'escritas', 'balance')}
                            for c in (entorno['informes'].get('registros') or {}).get('columnas') or ()]}
    write_json_atomic(_carpeta(raiz) / ESTADO, estado)
    return estado


def ruta_del_libro(raiz: Path | str) -> Path | None:
    estado = leer_estado(raiz)
    if not estado or not estado.get('libro'):
        return None
    ruta = _carpeta(raiz) / estado['libro']
    return ruta if ruta.is_file() else None

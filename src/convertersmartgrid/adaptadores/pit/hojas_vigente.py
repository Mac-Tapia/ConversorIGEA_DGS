"""Las hojas de trabajo que trae el expediente del PIT vigente de un área y que no son formatos (107:RF-190 a RF-201).

Por qué. La matriz de entregables (``config/pit_entregables.json``, 107:RF-175) comparó hoja a hoja el expediente
vigente de un área con lo que emitía el conversor: los formatos salían, pero 17 hojas de los mismos libros quedaban
como «parcial» o «no» (la orden del usuario del 2026-12-09: «entregar lo mismo que trae el PIT vigente»). Son las hojas
de sustento del titular: los registros de la medida, las tasas de crecimiento, las variantes por SET de F-110, F-116 y
F-120, las factibilidades de suministro por titular, el detalle de pérdidas de cada alternativa y su evaluación de
mínimo costo, el cuadro de COyM, la tabla de Módulos Estándar con sus hojas de cálculo y la plantilla de carga de
datos de la reserva compartida. El conversor ya calculaba casi todo eso; aquí cada hoja sale de lo calculado, con el
mismo nombre de hoja que el expediente vigente, en un libro por grupo junto a los libros oficiales:

- ``F-100.xlsx``: «Registros», «Tasas», «F-110 (SET)», «F-116 (SET)», «F-120 (SET)» y una «Factib. <titular>» por
  titular;
- ``F-200.xlsx``: «F-120(SET)» y «F-120 (SET)SER» (las SET del Sistema Eléctrico a Remunerar);
- ``F-205.xlsx``: una hoja «AltN» por alternativa con sus pérdidas, factores, precios y costo de pérdidas;
- ``F-300.xlsx``: «Eval. de Minimo Costo», «COYM», «RESUMEN MODULOS <año>» y las hojas de la fuente de módulos que la
  acompañan («INDIRECTOS SE», «Parametros OC» y las de cálculo de un módulo, copiadas con la huella de su libro);
- ``Plantilla de Carga de Datos.xlsx``: «TRANSFORMADORES», la plantilla de la reserva compartida.

Nada se inventa: una hoja sin sus datos no se escribe y su causa va a ``pendientes``. Los nombres de las hojas los da el
expediente vigente; ningún valor de un área está escrito aquí.
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError

__all__ = ['CARPETA', 'LIBROS', 'Hoja', 'escribir_hojas', 'hoja_coym', 'hoja_eval_minimo_costo', 'hoja_por_set',
           'hoja_registros', 'hoja_resumen_modulos', 'hoja_tasas', 'hoja_transformadores', 'hojas_alternativas',
           'hojas_de_la_fuente', 'hojas_del_expediente', 'hojas_factibilidad', 'sets_del_ser']

#: La carpeta del expediente con los libros de las hojas de trabajo.
CARPETA = 'hojas_vigente'
#: Libro de cada hoja (por el principio de su nombre), como los agrupa el expediente vigente.
LIBROS = ('F-100', 'F-200', 'F-205', 'F-300', 'Plantilla de Carga de Datos')
_PROHIBIDOS = re.compile(r'[\[\]:*?/\\]')
#: Una hoja de cálculo de un módulo estándar se llama por su código («TP-060MTMT-040COE_R»).
_HOJA_DE_MODULO = re.compile(r'^[A-Z]{2}-\d{3}[A-Z0-9-]*(_[A-Z0-9]+)?$')
#: Las hojas que acompañan a la tabla de módulos en la fuente de costos y que el expediente vigente reemite.
_HOJAS_DE_LA_FUENTE = (re.compile(r'^INDIRECTOS\b', re.I), re.compile(r'^PARAMETROS OC$', re.I))


@dataclass
class Hoja:
    """Una hoja de trabajo: su nombre (el del expediente vigente), sus filas y su libro."""
    nombre: str
    libro: str
    filas: list[list[Any]]
    fuente: str = ''
    huecos: list[str] = field(default_factory=list)


def _nombre(texto: str) -> str:
    """Un nombre de hoja válido en Excel: sin ``[]:*?/\\`` y de 31 caracteres como mucho."""
    return _PROHIBIDOS.sub(' ', str(texto)).strip()[:31] or 'Hoja'


def _anios(filas: Iterable[Mapping[str, Any]], clave: str) -> int:
    return max((len(f.get(clave) or ()) for f in filas), default=0)


# ------------------------------------------------------------------------------------------------ F-100 (RF-190 a RF-193)
def hoja_registros(registros: Mapping[str, Any] | None) -> Hoja | None:
    """107:RF-190: «Registros», la medida del Año Representativo instante a instante (P en kW y Q en kVAR por devanado,
    con su sistema y su SET encima), de ``demanda_regulatoria.tabla_de_registros``."""
    if not registros or not registros.get('columnas'):
        return None
    cols = registros['columnas']
    filas = [['Sistema', *(c['sistema'] for c in cols for _ in (0, 1))],
             ['SET', *(c['set'] for c in cols for _ in (0, 1))],
             ['Devanado', *(c['devanado'] for c in cols for _ in (0, 1))],
             ['Fecha y hora', *(u for _ in cols for u in ('kW', 'kVAR'))]]
    filas += [list(f) for f in registros.get('filas') or ()]
    return Hoja('Registros', 'F-100', filas, 'medida de cabecera del Año Representativo',
                list(registros.get('huecos') or ()))


def hoja_tasas(cadena: Mapping[str, Any] | None, anio_0: int) -> Hoja | None:
    """107:RF-191: «Tasas», con los tres cuadros del expediente vigente: la tasa de crecimiento de las ventas de cada
    sistema y nivel (venta del año entre la del anterior), las pérdidas equivalentes (1 + %p del num. 8.1.3) de cada
    nivel y las ventas en MWh, todo de la cadena regulatoria (F-108)."""
    f108 = (cadena or {}).get('f108') or {}
    if not f108:
        return None
    n = max(len(v) for v in f108.values())
    anios = [anio_0 + i for i in range(n)]
    niveles = (('at', 'AT'), ('mt', 'MT'), ('bt', 'BT'))
    filas: list[list[Any]] = [['TASAS DE CRECIMIENTO'], ['SISTEMA', 'NT', *anios]]
    for sis, serie in sorted(f108.items()):
        for k, nt in niveles:
            vals = [s.get(f'{k}_mwh') for s in serie]
            filas.append([sis, nt, *(None if i == 0 or not vals[i - 1] or vals[i] is None else vals[i] / vals[i - 1]
                                     for i in range(len(vals)))])
    p = ((cadena or {}).get('perdidas') or {}).get('p') or {}
    filas += [[], ['PÉRDIDAS EQUIVALENTES (1 + %p, num. 8.1.3)'], ['NT', 'factor']]
    filas += [[nt, 1 + float(p[k])] for k, nt in niveles if isinstance(p.get(k), (int, float))]
    filas += [[], ['VENTAS (MWh)'], ['SISTEMA', 'NT', *anios]]
    for sis, serie in sorted(f108.items()):
        for k, nt in (*niveles, ('total', 'TOTAL')):
            filas.append([sis, nt, *(s.get(f'{k}_mwh') for s in serie)])
    huecos = [] if p else ['sin los porcentajes de pérdidas de la cadena: el cuadro de pérdidas equivalentes sale vacío']
    return Hoja('Tasas', 'F-100', filas, 'cadena regulatoria (F-108)', huecos)


def hoja_por_set(nombre: str, libro: str, filas: Sequence[Mapping[str, Any]], anio_0: int, *, clave: str = 'potencia_mw',
                 con_usuario: bool = False, sets: Iterable[str] | None = None) -> Hoja | None:
    """107:RF-192: la variante por SET de un formato por barra (F-110, F-116, F-120): sistema, SET, barra y tensión con
    la potencia de cada año, sumando los devanados (o, con ``con_usuario``, una fila por usuario como el F-116 del
    expediente vigente). ``sets`` deja solo esas SET (el «F-120 (SET)SER» del libro F-200)."""
    elegidas = None if sets is None else set(sets)
    grupos: dict[tuple, list[float | None]] = {}
    for f in filas:
        if elegidas is not None and f.get('set') not in elegidas:
            continue
        k = (f.get('sistema'), f.get('set'), f.get('barra'), f.get('tension_kv'),
             *((f.get('nombre'),) if con_usuario else ()))
        serie = list(f.get(clave) or ())
        acum = grupos.setdefault(k, [0.0] * len(serie))
        if len(acum) < len(serie):
            acum.extend([0.0] * (len(serie) - len(acum)))
        for i, v in enumerate(serie):
            acum[i] = None if v is None or acum[i] is None else acum[i] + float(v)
    if not grupos:
        return None
    n = max(len(v) for v in grupos.values())
    cab = ['SISTEMA', 'SUBESTACIÓN', 'BARRA', 'TENSIÓN (kV)', *(['USUARIO'] if con_usuario else []),
           *(anio_0 + i for i in range(n))]
    orden = sorted(grupos, key=lambda k: tuple('' if x is None else str(x) for x in k))
    return Hoja(nombre, libro, [cab, *([*k, *grupos[k]] for k in orden)], f'{nombre.split()[0].split("(")[0]} por barra')


def hojas_factibilidad(aceptadas: Sequence[Mapping[str, Any]], titular_del_area: str | None) -> list[Hoja]:
    """107:RF-193: una «Factib. <titular>» por titular con las demandas nuevas que entraron al estudio por su
    factibilidad de suministro o el documento de su institución (num. 8.1.2.c, ``validar_demandas_nuevas``): el
    documento con su huella, lo que declara el libro de cargas nuevas (fecha, remitente, cliente, ubicación, tipo de
    carga, nueva o ampliación) y la tasa comparada con la del sistema."""
    por_titular: dict[str, list[Mapping[str, Any]]] = {}
    for d in aceptadas:
        if d.get('origen') not in ('factibilidad', 'institucion'):
            continue
        titular = str(d.get('titular') or titular_del_area or '').strip()
        por_titular.setdefault(titular or 'sin titular', []).append(d)
    cab = ['Ítem', 'Documento', 'sha256', 'Fecha de carta', 'Remitente', 'Cliente', 'Ubicación', 'Tipo de carga',
           'Carga nueva o ampliación', 'Sistema', 'Sustento', 'Tasa (%)', 'Tasa de referencia (%)', 'Diferencia (pp)']
    out = []
    for titular, filas in sorted(por_titular.items()):
        tabla: list[list[Any]] = [[f'Factibilidad de suministro: {titular}'], cab]
        for i, d in enumerate(filas, 1):
            doc, sim = d.get('documento') or {}, d.get('similitud') or {}
            tabla.append([i, doc.get('nombre') or doc.get('ruta'), doc.get('huella') or doc.get('sha256'),
                          d.get('fecha'), d.get('remitente'), d.get('cliente') or d.get('nombre'), d.get('ubicacion'),
                          d.get('tipo_carga'), d.get('tipo') or ('Ampliación' if d.get('ampliacion') else 'Nueva'),
                          d.get('sistema'), d.get('origen'), sim.get('tasa_pct'), sim.get('referencia_pct'),
                          sim.get('diferencia_pp')])
        out.append(Hoja(_nombre(f'Factib. {titular}'), 'F-100', tabla, 'demandas nuevas con su sustento (8.1.2.c)'))
    return out


# --------------------------------------------------------------------------------------- F-200 y F-205 (RF-192, RF-194)
def set_de_cada_barra(red: Any, filas: Iterable[Mapping[str, Any]] = ()) -> dict[str, str]:
    """Barra de la red → su SET, con el nombre que le da la demanda. La red de un ``.pfd`` nombra «SET + barra» la de cada
    barra de carga, y le añade su carga si la barra tiene varias; con el F-120 (``filas``) se vuelve a la SET (107:RF-328)."""
    nombres = {f'{f.get("set")} {f.get("barra")} '.upper(): str(f.get('set')) for f in filas}

    def de_la_demanda(nombre: str) -> str:
        return next((s for n, s in nombres.items() if f'{nombre} '.upper().startswith(n)), nombre)
    return {str(b.get('id')): de_la_demanda(str(b['set'])) for b in ((getattr(red, 'elementos', {}) or {}).get('barra') or ()) if b.get('set')}


def sets_del_ser(red: Any, cambios: Iterable[Mapping[str, Any]], set_de_barra: Mapping[str, str] | None = None) -> list[str]:
    """Las SET del Sistema Eléctrico a Remunerar: las de los elementos de la alternativa elegida, por la SET de sus barras
    en la red del área o por su ``set``."""
    set_de_barra = set_de_cada_barra(red) if set_de_barra is None else set_de_barra
    sets: set[str] = set()
    for c in cambios:
        e = c.get('elemento') or {}
        if not isinstance(e, Mapping):                         # una baja nombra el elemento por su id
            continue
        de_barra = {set_de_barra.get(str(e.get(k))) for k in ('hv', 'lv', 'mv', 'desde', 'hasta', 'barra', 'bus')} - {None}
        sets |= de_barra or ({str(e['set'])} if e.get('set') else set())
    return sorted(sets)


def hojas_alternativas(comparacion: Mapping[str, Any], precios: Mapping[str, Any] | None) -> list[Hoja]:
    """107:RF-194: una hoja «AltN» por alternativa evaluada, con el detalle que el F-205 resume: pérdidas de potencia
    (MW) y de energía (MWh) de cada año, el factor de carga, los precios de la Barra de Referencia y el costo de las
    pérdidas, de ``alternativas.evaluar``."""
    out = []
    for n, a in enumerate(comparacion.get('alternativas') or (), 1):
        anios = sorted({int(x) for x in (a.get('perdidas_mw') or {})})
        if not anios:
            continue
        pm, pe = a.get('perdidas_mw') or {}, a.get('perdidas_mwh') or {}
        fc, pv = a.get('factor_carga') or {}, a.get('perdidas_valor') or {}

        def fila(rotulo: str, serie: Mapping[Any, Any]) -> list[Any]:
            return [rotulo, *(serie.get(x, serie.get(str(x))) for x in anios)]

        filas: list[list[Any]] = [[f'Pérdidas {a.get("nombre")}'], ['Concepto', *anios],
                                  fila('Pérdidas de potencia (MW)', pm), fila('Pérdidas de energía (MWh)', pe),
                                  fila('Factor de carga', fc), fila('Costo de las pérdidas', pv), [],
                                  ['Precio de potencia', (precios or {}).get('potencia_kw_mes'), 'por kW-mes'],
                                  ['Precio de energía', (precios or {}).get('energia_kwh'), 'por kWh'],
                                  ['Moneda', (precios or {}).get('moneda')]]
        huecos = [] if precios else ['sin los precios de la Barra de Referencia: las pérdidas no se valoran']
        out.append(Hoja(f'Alt{n}', 'F-205', filas, f'alternativas.evaluar ({a.get("nombre")})', huecos))
    return out


# ---------------------------------------------------------------------------------------------- F-300 (RF-195 a RF-198)
def _inversion_por_anio(alternativa: Mapping[str, Any], cambios: Iterable[Mapping[str, Any]]
                        ) -> dict[int | None, float]:
    anio_de = {str(c['elemento'].get('id')): c.get('anio') for c in cambios if isinstance(c.get('elemento'), Mapping)}
    detalle = alternativa.get('inversion_detalle') or {}
    out: dict[int | None, float] = {}
    for x in [*((detalle.get('oficial') or {}).get('valorados') or ()), *(detalle.get('empresa') or ())]:
        a = anio_de.get(str(x.get('elemento')))
        clave = int(a) if a is not None else None
        out[clave] = out.get(clave, 0.0) + float(x.get('costo') or 0.0)
    return out


def hoja_eval_minimo_costo(comparacion: Mapping[str, Any], alternativas: Sequence[Mapping[str, Any]],
                           precios: Mapping[str, Any] | None, area: str) -> Hoja | None:
    """107:RF-195: «Eval. de Minimo Costo», un bloque por alternativa como en el libro F-300 vigente: parámetros (tasa
    de actualización, precios de compra), inversión por año de ejecución, flujo de costos por año (inversión, COyM y
    pérdidas) y su valor presente, de ``alternativas.evaluar`` (art. 3.14 y num. 11.3)."""
    reglas = comparacion.get('reglas') or {}
    tasa = (reglas.get('pit.tasa_actualizacion') or {}).get('valor')
    cambios_de = {str(a.get('nombre')): a.get('cambios') or () for a in alternativas}
    filas: list[list[Any]] = []
    for a in comparacion.get('alternativas') or ():
        nombre = str(a.get('nombre'))
        inv = _inversion_por_anio(a, cambios_de.get(nombre, ()))
        coym = {int(k): sum((v or {}).values()) for k, v in (a.get('coym_por_anio') or {}).items()}
        perd = {int(k): v for k, v in (a.get('perdidas_valor') or {}).items()}
        anios = sorted({*(k for k in inv if k is not None), *coym, *perd})
        filas += [[f'EVALUACIÓN ECONÓMICA DE LA {nombre.upper()}'], ['PARÁMETROS DE EVALUACIÓN'],
                  ['ÁREA', area], ['Tasa de actualización', tasa],
                  ['Precio de potencia', (precios or {}).get('potencia_kw_mes'), 'por kW-mes'],
                  ['Precio de energía', (precios or {}).get('energia_kwh'), 'por kWh'],
                  ['Moneda', (precios or {}).get('moneda') or ', '.join(sorted(a.get('inversion') or {}))],
                  ['FLUJOS DE COSTOS'], ['Año', 'Inversión', 'COyM', 'Pérdidas', 'Total']]
        for x in anios:
            fila = [inv.get(x, 0.0), coym.get(x, 0.0), perd.get(x, 0.0)]
            filas.append([x, *fila, sum(fila)])
        if inv.get(None):
            filas.append(['sin año de ejecución', inv[None], None, None, inv[None]])
        for moneda, d in sorted((a.get('valor_presente_desglose') or {}).items()):
            filas.append([f'VALOR PRESENTE ({moneda})', d.get('inversion'), d.get('coym'), d.get('perdidas'),
                          d.get('total')])
        if not a.get('valor_presente_desglose'):
            filas.append(['VALOR PRESENTE', 'incompleta: ' + '; '.join(map(str, a.get('motivos') or ()))])
        filas.append([])
    orden = comparacion.get('orden') or []
    if not filas:
        return None
    filas.append(['Alternativa de mínimo costo', orden[0] if orden else 'ninguna completa'])
    return Hoja('Eval. de Minimo Costo', 'F-300', filas, 'alternativas.evaluar')


def hoja_coym(regla: Mapping[str, Any] | None) -> Hoja | None:
    """107:RF-196: «COYM», el cuadro de porcentajes del COyM por ubicación y nivel de tensión de la regla
    ``pit.coym_pct`` vigente (art. 17.3), con su código y su norma, como el del libro F-300 vigente."""
    if not regla:
        return None
    valor = regla.get('valor')
    filas: list[list[Any]] = [['Código COyM', 'Ubicadas en', 'Nivel de tensión', '% Inversión', 'Norma']]
    if isinstance(valor, Mapping):
        codigos = valor.get('codigos') or {}
        for zona, por_nivel in sorted((valor.get('porcentajes') or {}).items()):
            for nivel, pct in sorted(por_nivel.items()):
                filas.append([(codigos.get(zona) or {}).get(nivel), zona, nivel, float(pct) / 100, regla.get('norma')])
    else:
        filas.append([None, 'todas', 'todos', float(valor) / 100, regla.get('norma')])
    return Hoja('COYM', 'F-300', filas, f'regla pit.coym_pct ({regla.get("norma")})')


def hoja_resumen_modulos(tabla: Any) -> Hoja | None:
    """107:RF-197: «RESUMEN MODULOS <año>», la tabla de Módulos Estándar con que se valoró el plan (la fuente de costos
    de transmisión vigente, ``costos_fuentes.TablaCostos``): ítem, descripción, código, zona, unidad y costo total."""
    filas_t = getattr(tabla, 'filas', None)
    if not filas_t:
        return None
    fuente = tabla.fuente
    filas: list[list[Any]] = [[f'RESUMEN DE MÓDULOS ({fuente.resolucion}, {fuente.moneda})'],
                              ['ÍTEM', 'DESCRIPCIÓN', 'CÓDIGO', 'ZONA', 'UNIDAD', 'TOTAL COSTO MÓDULO']]
    for i, c in enumerate(sorted(filas_t.values(), key=lambda c: (c.codigo, c.sector)), 1):
        filas.append([i, c.nombre, c.codigo, c.sector or None, c.unidad or None, (c.componentes or {}).get('total')])
    return Hoja(f'RESUMEN MODULOS {fuente.anio}', 'F-300', filas, f'{fuente.nombre} sha256 {fuente.huella}')


def hojas_de_la_fuente(ruta: Path | str, *, ya: Iterable[str] = ()) -> list[Hoja]:
    """107:RF-198: las hojas que acompañan a la tabla de módulos en su libro y que el F-300 vigente reemite: los costos
    indirectos («INDIRECTOS …»), los parámetros de obras civiles («Parametros OC») y la hoja de cálculo de cada módulo
    (por su código), copiadas valor a valor con la huella del libro. ``ya``: las que ya se emiten con otro cálculo."""
    from ...aplicacion.demanda_medida import abrir_libro

    ruta = Path(ruta)
    huella = hashlib.sha256(ruta.read_bytes()).hexdigest()
    libro = abrir_libro(ruta)
    vistas = {str(x).upper() for x in ya}
    out = []
    for h in libro.sheet_names:
        nombre = str(h).strip()
        if nombre.upper() in vistas or not (_HOJA_DE_MODULO.match(nombre.upper())
                                            or any(p.match(nombre) for p in _HOJAS_DE_LA_FUENTE)):
            continue
        filas = [list(f) for f in libro.get_sheet_by_name(h).to_python(skip_empty_area=False)]
        out.append(Hoja(_nombre(nombre), 'F-300', filas, f'{ruta.name} sha256 {huella}'))
    return out


# --------------------------------------------------------------------------------------------------- reserva (RF-199)
def hoja_transformadores(red: Any, f120_set: Hoja | None, *, area: str, fc_por_set: Mapping[str, float] | None = None,
                         titular: str | None = None, anios: int = 10, set_de_barra: Mapping[str, str] | None = None
                         ) -> Hoja | None:
    """107:RF-199: «TRANSFORMADORES», la Plantilla de Carga de Datos de la reserva compartida: un transformador de
    potencia por fila con su área, empresa, SET, año de operación, tipo de sistema, código de Módulo Estándar y factor
    de carga, y la demanda de su SET en los años 1 a ``anios`` (del F-120 por SET, año 0 fuera). Lo que la red no
    declara queda vacío y se nombra."""
    trafos = [*((getattr(red, 'elementos', {}) or {}).get('trafo2') or ()),
              *((getattr(red, 'elementos', {}) or {}).get('trafo3') or ())]
    if not trafos:
        return None
    demanda: dict[str, list[float]] = {}
    if f120_set is not None:
        for f in f120_set.filas[1:]:
            serie = demanda.setdefault(str(f[1]), [0.0] * (len(f) - 4))
            for i, v in enumerate(f[4:]):
                serie[i] = serie[i] + float(v or 0.0)
    filas: list[list[Any]] = [['Área de Demanda', 'Subgrupo', 'Empresa de Distribución', 'Nombre Subestación',
                               'Año Operación', 'Tipo sistema', 'Código de Módulo Estándar', 'Factor de Carga Promedio',
                               *(f'Año{i}' for i in range(1, anios + 1))]]
    # 107:RF-329: una causa, un aviso, con los transformadores que alcanza.
    faltan: dict[str, list[str]] = {}
    de_barra = set_de_barra or {}
    set_de = lambda t: str(t.get('set') or next((de_barra[b] for k in ('lv', 'mv', 'hv') if (b := str(t.get(k))) in de_barra), ''))
    for t in sorted(trafos, key=lambda t: (set_de(t), str(t.get('id')))):
        s = set_de(t)
        serie = demanda.get(s)
        if serie is None:
            faltan.setdefault('sin demanda por año, porque su SET no está en el F-120 por SET', []).append(
                f'{t.get("id")} ({s or "sin SET"})')
        for campo, rotulo in (('modulo', 'código de Módulo Estándar'), ('tipo_sistema', 'tipo de sistema')):
            if not t.get(campo):
                faltan.setdefault(f'la red no declara su {rotulo}', []).append(str(t.get('id')))
        filas.append([area, t.get('subgrupo'), t.get('titular') or titular, s, t.get('anio_operacion'),
                      t.get('tipo_sistema'), t.get('modulo'), (fc_por_set or {}).get(s),
                      *((serie or [])[1:anios + 1] + [None] * max(0, anios - len((serie or [])[1:])))])
    return Hoja('TRANSFORMADORES', 'Plantilla de Carga de Datos', filas, 'red del área y F-120 por SET',
                [f'{causa} ({len(ids)}): {"; ".join(ids)}' for causa, ids in faltan.items()])


# ------------------------------------------------------------------------------------------------- emisión (RF-200, 201)
def escribir_hojas(carpeta: Path | str, hojas: Sequence[Hoja]) -> dict[str, Path]:
    """107:RF-200: un libro por grupo en ``<carpeta>/hojas_vigente/`` con sus hojas en el orden dado, de forma atómica
    (se escribe un temporal y se reemplaza). Devuelve libro → ruta."""
    from openpyxl import Workbook
    from openpyxl.styles import Font

    destino = Path(carpeta) / CARPETA
    destino.mkdir(parents=True, exist_ok=True)
    por_libro: dict[str, list[Hoja]] = {}
    for h in hojas:
        if h.libro not in LIBROS:
            raise PitError(f'{h.nombre}: libro {h.libro!r} fuera de {LIBROS}')
        por_libro.setdefault(h.libro, []).append(h)
    salidas = {}
    for libro, lista in por_libro.items():
        wb = Workbook(write_only=False)
        wb.remove(wb.active)
        usados: set[str] = set()
        for h in lista:
            nombre, k = h.nombre, 2
            while nombre.upper() in usados:
                nombre, k = _nombre(f'{h.nombre} ({k})'), k + 1
            usados.add(nombre.upper())
            ws = wb.create_sheet(nombre)
            for fila in h.filas:
                ws.append([v if isinstance(v, (int, float, str, type(None))) or hasattr(v, 'isoformat') else str(v)
                           for v in fila])
            if ws.max_row:
                for celda in ws[1]:
                    celda.font = Font(bold=True)
        ruta = destino / f'{libro}.xlsx'
        temporal = ruta.with_name(ruta.name + '.tmp')
        wb.save(temporal)
        temporal.replace(ruta)
        salidas[libro] = ruta
    return salidas


def hojas_del_expediente(carpeta: Path | str, *, area: str, anio_0: int, red: Any, fuentes: Mapping[str, Any],
                         registros: Mapping[str, Any] | None, resumen: Mapping[str, Any] | None,
                         demandas_nuevas: Mapping[str, Any] | None, comparacion: Mapping[str, Any] | None,
                         alternativas: Sequence[Mapping[str, Any]] = (), elegida: Mapping[str, Any] | None = None,
                         precios: Mapping[str, Any] | None = None, coym: Mapping[str, Any] | None = None,
                         tabla_modulos: Any = None, fuente_modulos: Path | None = None,
                         publicado: Mapping[str, Any] | None = None, titular: str | None = None) -> dict[str, Any]:
    """107:RF-201: todas las hojas de trabajo del expediente vigente que el armado puede sacar de lo calculado, escritas
    en sus libros, con el sustento de cada libro y los pendientes (la hoja que no sale y por qué). ``publicado``
    (107:RF-328): el libro de demanda que ya las trae; la que está en él no se repite ni se da por falta."""
    hojas: list[Hoja] = []
    pendientes: list[str] = []
    en_el_libro = {h.upper() for h in (publicado or {}).get('hojas') or ()}

    def poner(h: Hoja | None, pieza: str, causa: str) -> None:
        if pieza.upper() in en_el_libro:
            return
        if h is None:
            pendientes.append(f'{pieza}: {causa}')
            return
        hojas.append(h)
        pendientes.extend(f'{h.nombre}: {x}' for x in h.huecos)

    poner(hoja_registros(registros), 'Registros', 'sin la medida de cabecera del Año Representativo')
    cadena = (fuentes.get('cadena') or {}).get('cadena')
    poner(hoja_tasas(cadena, anio_0), 'Tasas', 'sin la cadena regulatoria (F-108)')
    poner(hoja_por_set('F-110 (SET)', 'F-100', ((cadena or {}).get('filas') or {}).get('F-110') or (), anio_0),
          'F-110 (SET)', 'sin la cadena regulatoria (F-110 por barra)')
    usuarios = ((fuentes.get('usuarios') or {}).get('proyeccion') or {}).get('filas') or {}
    poner(hoja_por_set('F-116 (SET)', 'F-100', usuarios.get('F-116') or (), anio_0, con_usuario=True),
          'F-116 (SET)', 'sin usuarios libres ni cargas incorporadas (F-116)')
    f120 = ((resumen or {}).get('filas') or {}).get('F-120') or ()
    set_de_barra = set_de_cada_barra(red, f120)
    f120_set = hoja_por_set('F-120 (SET)', 'F-100', f120, anio_0)
    poner(f120_set, 'F-120 (SET)', 'sin el resumen de la demanda (F-120)')
    poner(hoja_por_set('F-120(SET)', 'F-200', f120, anio_0), 'F-120(SET)', 'sin el resumen de la demanda (F-120)')
    if elegida is not None:
        sets = sets_del_ser(red, elegida.get('cambios') or (), set_de_barra)
        poner(hoja_por_set('F-120 (SET)SER', 'F-200', f120, anio_0, sets=sets) if sets else None, 'F-120 (SET)SER',
              'sin F-120 en las SET del Sistema Eléctrico a Remunerar' if sets else 'la elegida no toca ninguna SET')
    else:
        pendientes.append('F-120 (SET)SER: sin alternativa elegida no hay Sistema Eléctrico a Remunerar')
    factib = hojas_factibilidad((demandas_nuevas or {}).get('aceptadas') or (), titular)
    hojas += factib
    if not factib and not any(h.startswith('FACTIB') for h in en_el_libro):
        pendientes.append('Factib.: ninguna demanda nueva entró con su factibilidad de suministro (8.1.2.c)')
    if comparacion is not None:
        alts = hojas_alternativas(comparacion, precios)
        hojas += alts
        pendientes += [f'{h.nombre}: {x}' for h in alts for x in h.huecos]
        poner(hoja_eval_minimo_costo(comparacion, alternativas, precios, area), 'Eval. de Minimo Costo',
              'ninguna alternativa evaluada')
    else:
        pendientes.append('AltN y Eval. de Minimo Costo: sin alternativas evaluadas')
    poner(hoja_coym(coym), 'COYM', 'sin la regla pit.coym_pct vigente en el registro normativo')
    resumen_mod = hoja_resumen_modulos(tabla_modulos)
    poner(resumen_mod, 'RESUMEN MODULOS', 'sin la fuente de costos de transmisión vigente (pit.costos.transmision)')
    if fuente_modulos is not None:
        try:
            de_la_fuente = hojas_de_la_fuente(fuente_modulos, ya=[h.nombre for h in hojas])
        except (OSError, ValueError, PitError) as exc:
            de_la_fuente = []
            pendientes.append(f'hojas de la fuente de módulos: {exc}')
        hojas += de_la_fuente
        nombres = {h.nombre.upper() for h in de_la_fuente}
        if not any(n.startswith('INDIRECTOS') for n in nombres):
            pendientes.append(f'INDIRECTOS SE: la fuente de módulos {Path(fuente_modulos).name} no trae su hoja')
        if 'PARAMETROS OC' not in nombres:
            pendientes.append(f'Parametros OC: la fuente de módulos {Path(fuente_modulos).name} no trae su hoja')
    else:
        pendientes.append('INDIRECTOS SE, Parametros OC y hojas de módulo: sin la fuente de costos de transmisión')
    fc = {f.get('nombre'): f.get('fc') for f in ((fuentes.get('demanda_3b') or {}).get('salida') or {}).get(
        'f101', {}).get('filas') or () if f.get('nivel') == 'set'}
    poner(hoja_transformadores(red, f120_set, area=area, fc_por_set=fc, titular=titular, set_de_barra=set_de_barra),
          'TRANSFORMADORES',
          'la red del área no tiene transformadores')
    libros = escribir_hojas(carpeta, hojas) if hojas else {}
    # Un rearmado sin alternativas no deja el F-300 de la vuelta anterior: el expediente no lleva un libro que ya no
    # sale de lo calculado (test_sin_alternativas_es_de_diagnostico_y_nunca_completo lo pilló sin descripción).
    for libro in LIBROS:
        viejo = Path(carpeta) / CARPETA / f'{libro}.xlsx'
        if libro not in libros and viejo.is_file():
            viejo.unlink()
    sustento = {f'{CARPETA}/{p.name}': {
        'descripcion': f'Hojas de trabajo del libro {libro}: '
                       + ', '.join(h.nombre for h in hojas if h.libro == libro),
        'uso': 'las hojas de sustento que trae el expediente vigente junto a sus formatos (107:RF-175)'}
        for libro, p in libros.items()}
    return {'hojas': [{'libro': h.libro, 'hoja': h.nombre, 'fuente': h.fuente} for h in hojas],
            'salidas': {f'hojas_{k}': v for k, v in libros.items()}, 'sustento': sustento, 'pendientes': pendientes}

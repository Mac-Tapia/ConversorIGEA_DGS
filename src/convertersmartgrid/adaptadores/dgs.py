"""Escritor DGS: tablas, FID, cubículos, maniobras y capa gráfica del diagrama.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Mapping
import math

from ..dominio.model import FeederModel, Line, Sed, decode_phase, split_by_phase
from ..dominio.naming import siglas_canonicas, nombre_canonico, nombre_con_tension, sufijo_tension
from .schema import DgsSchema, load_schema
from .geography import GeographyManifest, GeoPoint
from ..dominio.coordenadas import geo_to_meters


@dataclass(frozen=True)
class DiagramSheet:
    """Bounding box of the DIgSILENT IntGrf sheet (diagram units)."""

    scale: float
    xmin: float
    ymin: float
    xmax: float
    ymax: float
    formato: str = ''
    """Formato normalizado (``A0``…) cuando la red se encaja en una hoja; '' si no."""
    orientacion: str = ''

    @property
    def width(self) -> float:
        return self.xmax - self.xmin

    @property
    def height(self) -> float:
        return self.ymax - self.ymin

    @property
    def span(self) -> float:
        return max(self.width, self.height)


@dataclass(frozen=True)
class DgsManifest:
    network_fid: str
    type_fids: dict[str, str]
    node_fids: dict[str, str]
    line_fids: dict[str, str]
    load_fids: dict[tuple[str, str], str]
    source_fid: str
    source_cubic_fid: str
    line_cubic_fids: dict[tuple[str, int], str]
    switch_fids: dict[tuple[str, str, str], str]
    shunt_fids: dict[tuple[str, str], str] = field(default_factory=dict)
    capacitor_banks: tuple[dict, ...] = ()
    capacitor_issues: tuple[dict, ...] = ()
    source_fids: dict[str, str] = field(default_factory=dict)
    diagram_fid: str = ''
    graphic_fids: dict[str, str] = field(default_factory=dict)
    sed_fids: dict[tuple[str, str], str] = field(default_factory=dict)
    visible_pointterm_nodes: tuple[str, ...] = ()
    diagram_sheet: DiagramSheet | None = None
    diagram_grid_mm: float = 0.0
    """Paso de cuadrícula elegido para la hoja (0 en la escala NA295)."""


class FidRegistry:
    def __init__(self, start: int = 1):
        self._next = start

    def new(self) -> str:
        value = str(self._next)
        self._next += 1
        return value


def _fmt(value) -> str:
    if value is None:
        return ''
    if isinstance(value, float):
        if not math.isfinite(value):
            return ''
        return format(value, '.12g')
    return str(value).replace(';', ',').replace('\r', ' ').replace('\n', ' ').strip()


#: Codificación del DGS: la que usa DIgSILENT al importarlo (022:RF-9).
DGS_ENCODING = 'cp1252'


#: 115:RF-6: la entrada «Source» de la tabla General pone ``dat_src`` a todo lo que crea la importación
#: (DGS_Documentation p. 7, hasta tres caracteres): así se distingue en DIgSILENT lo que trajo el conversor de lo que
#: añadió el operador (Pisco, 2026-12-03: bancos y cables en paralelo puestos a mano en «Sin proyecto»).
MARCA_DEL_CONVERSOR = 'CSG'
#: Caracteres de ``chr_name`` (DGS_Documentation p. 52: el identificador de una base externa, como el ID del GIS).
CHR_NAME_MAX = 20


def _chr_name(codigo: object) -> str:
    """115:RF-6: el código de la fuente de un objeto, para ``chr_name``. Uno que no cabe entero no se escribe: cortado
    señalaría a otro elemento (los nodos de VNR-GIS, ``NODE_2010_328535_SE30366``, pasan de 20)."""
    texto = _fmt(codigo or '')
    return texto if len(texto) <= CHR_NAME_MAX else ''


#: Siglas canónicas del perfil durante la escritura de un DGS (``write_dgs`` las fija una vez).
_CANONICAS: dict[str, str] = {}


def _loc_name(value: str) -> str:
    # 027:T23: «NODE_…_CN191» sale como «NODE_…_CHN191», como su alimentador (022:RF-90).
    texto = _fmt(value)
    return (nombre_canonico(texto, _CANONICAS) if _CANONICAS else texto)[:40]


def nombre_en_pf(value: str) -> str:
    """111:RF-2 — el ``loc_name`` que el DGS da a un código de la fuente (el mismo cálculo que ``_loc_name``).

    Es la única vía pública para cruzar un código con su nombre en DIgSILENT: el plano no copia la regla. El DGS no
    pasa por aquí, así que ningún DGS cambia.
    """
    return _loc_name(value)


def _material(code: str) -> str:
    upper = code.upper()
    if upper.startswith('AA'):
        return 'Al'
    if upper.startswith(('CU', 'N', 'EC')):
        return 'Cu'
    return ''


def _type_name(key: str, code: str, kv: float | None = None) -> str:
    """Nombre del TypLne. En una red unida lleva la tensión, y no es cosmético.

    ``TypLne`` guarda la tensión nominal en ``uline``, así que el mismo conductor a
    10 kV y a 22,9 kV son dos tipos distintos en PowerFactory. Sin el sufijo, los dos
    saldrían con el mismo ``loc_name`` y quedarían indistinguibles en el proyecto.
    """
    base = code if code != 'DEFAULT' else (
        'DEFAULT_OH' if key.startswith('LINE:') else 'DEFAULT_UG')
    if kv is None:
        return base
    return nombre_con_tension(base, kv)


#: Clase del equipo en el export → ``aUsage`` de PowerFactory (spec 011, RF-128). La
#: transferencia de carga cuenta como puntos de maniobra solo los seccionadores (RF-118),
#: y la confiabilidad de la spec 012 toma como candidatos a reconectador solo los
#: interruptores (RF-35): con todos escritos como ``cbk``, un seccionador del export
#: pasaba por interruptor en los dos. ``dct`` es seccionador («disconnector»); el
#: seccionalizador abre sin carga en el tiempo muerto de un reenganche, ni seccionador
#: ni interruptor de falla, y va como ``swt``. Una clase desconocida conserva el valor de
#: antes en cada elemento.
USO_POR_CLASE = {'SWITCH': 'dct', 'SECTIONALIZER': 'swt'}


def _fila_regulador(rows, schema: DgsSchema, reg, acoplador, node_fids, tipos: dict[str, str],
                    carpeta: str) -> None:
    """080:RF-38, RF-41: ``ElmVoltreg`` con la toma neutra y su ``TypVoltreg``.

    Corriente y tensión, de la leyenda de VNR-GIS. Rango, pasos y conexión no están en ella: se
    toman los del catálogo de reguladores del proyecto. Con la toma neutra y sin control, el
    «Caso base» no depende de ellos; la calibración decide si la toma se mueve.
    """
    from ..aplicacion.catalogo_reguladores import CONFIG_ESTRELLA, PASOS, RANGO_PCT, TIPO_B

    datos = acoplador.regulador
    kv = float(datos.nominal_kv or 0.0)
    corriente = float(datos.corriente_a or 0.0)
    nombre_tipo = f'BR_{sufijo_tension(kv)}_{corriente:g}A_x{datos.unidades}'
    if nombre_tipo not in tipos:
        tipos[nombre_tipo] = reg.new()
        rows['TypVoltreg'].append(_make_row(
            schema, 'TypVoltreg', FID=tipos[nombre_tipo], OP='C', loc_name=_loc_name(nombre_tipo),
            # 080:RF-52: a 60 Hz como la red; el catálogo Eaton del que salen los pasos es de 50.
            type=TIPO_B, config=CONFIG_ESTRELLA, frnom=60, Un=kv / math.sqrt(3),
            In=corriente, pcReg=RANGO_PCT, nntap0=0, ntapmin=-PASOS, ntapmax=PASOS,
        ))
    fid = reg.new()
    rows['ElmVoltreg'].append(_make_row(
        schema, 'ElmVoltreg', FID=fid, OP='C', loc_name=_loc_name(acoplador.name), fold_id=carpeta,
        typ_id=tipos[nombre_tipo], outserv=0 if acoplador.on_off else 1, nntap1=0, nntap2=0, nntap3=0,
        ntrcn=0, i_cont=0, usetp=1.0,
    ))
    for lado, nodo in ((0, acoplador.node_a), (1, acoplador.node_b)):
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub{lado + 1}_{acoplador.name}'),
            fold_id=node_fids[nodo], obj_bus=lado, obj_id=fid, it2p1=0, it2p2=1, it2p3=2,
        ))


def _make_row(schema: DgsSchema, table: str, **values) -> str:
    fields = schema.fields(table)
    return '  ' + ';'.join(_fmt(values.get(field, '')) for field in fields)


#: ``ElmTerm.phtech`` de PowerFactory 2024 por número de fases (054:RF-3): ABC, 2PH y 1PH. Leído
#: en un proyecto importado de VNR-GIS (2026-11-01): «ABC:ABC-N:BI:BI-N:2PH:2PH-N:1PH:1PH-N:N».
PHTECH_POR_FASES = {3: 0, 2: 4, 1: 6}


def letras_de_fase(fase) -> str:
    """Las fases que ocupa un elemento, en orden A, B, C; «ABC» si la fuente no lo dice
    (054:RF-5)."""
    return decode_phase(fase) or 'ABC'


def fases_de_union(a: str, b: str) -> str:
    """Las fases de un elemento que une dos barras: las comunes, y si no hay, las de la barra con menos.

    Un acoplador trifásico en una barra monofásica deja a DIgSILENT sin flujo («The no. of phases (3) of the element must
    be less than or equal to the no. of phases (1)»): pasó en un sistema de 22 alimentadores, con un puente fundido entre
    una barra trifásica y una monofásica, y por uno solo no se calcula ninguno.
    """
    comunes = ''.join(x for x in a if x in b)
    return comunes or min(a, b, key=len)


def it2p_de(elemento: str, barra: str) -> dict[str, int]:
    """Qué fase de la barra toma cada fase del elemento (``StaCubic.it2p1..3``, 054:RF-3).

    Una línea monofásica de la fase B en una barra trifásica toma su índice 1; en una barra
    1PH, el 0. Las posiciones que el elemento no usa quedan como siempre (0, 1, 2).
    """
    out = {'it2p1': 0, 'it2p2': 1, 'it2p3': 2}
    for k, letra in enumerate(elemento[:3], start=1):
        out[f'it2p{k}'] = barra.index(letra) if letra in barra else k - 1
    return out


def red_con_monofasicos(app) -> bool:
    """Si la red activa de DIgSILENT tiene líneas o trafos de menos de 3 fases (054:RF-7).

    Con ellos hace falta el flujo desequilibrado: con el equilibrado una SED monofásica
    desaparece del cálculo (su barra de baja a 0 pu y su carga sin servir; medido en una copia
    de un proyecto real, 2026-11-01). Se mira el tipo de cada elemento, y para en el primero.
    """
    for clase, atributo in (('ElmLne', 'nlnph'), ('ElmTr2', 'nt2ph')):
        try:
            elementos = app.GetCalcRelevantObjects(f'*.{clase}') or []
        except Exception:  # noqa: BLE001 - sin la lista de esa clase, como hasta ahora: trifásica
            continue
        for elemento in elementos:
            tipo = getattr(elemento, 'typ_id', None)
            try:
                if tipo is not None and int(getattr(tipo, atributo, 3) or 3) < 3:
                    return True
            except (TypeError, ValueError):
                continue
    return False


def _capacitor_technology(phases: str) -> tuple[int, int]:
    """ElmShnt.ctech/ilcph from source phase occupancy (DGS enum)."""
    letters = decode_phase(phases)
    if letters == 'ABC':
        return 1, 0  # 3PH-'Y'
    if len(letters) == 2:
        return 3, {'A': 0, 'B': 1, 'C': 2}.get(letters[0], 0)  # 2PH-'Y'
    return 6, {'A': 0, 'B': 1, 'C': 2}.get(letters[:1], 0)  # 1PH PH-N


# node_id → [(neighbor_id, Line), ...]. Built once per model and threaded through
# the diagram helpers below. Rebuilding it per lookup turns every diagram pass
# into O(lines²) — see tests/test_performance_budget.py.
LineNeighborIndex = dict[str, list[tuple[str, Line]]]


def line_neighbors(model: FeederModel) -> LineNeighborIndex:
    """Build the node adjacency index.

    Callers must build this **once** per model and pass it down via the
    ``neighbors`` keyword. Never call this inside a loop over lines.
    """
    neighbors: LineNeighborIndex = defaultdict(list)
    for line in model.lines:
        neighbors[line.from_node].append((line.to_node, line))
        neighbors[line.to_node].append((line.from_node, line))
    return neighbors


def _umbral_tramo_oculto(model: FeederModel, max_stub_m: float | None) -> float:
    """Longitud hasta la que un tramo punta no se dibuja; la decide el modelo.

    Vale 1 m por defecto (``FeederModel.diagram_max_stub_m``). Un modelo que debe
    dibujar todos sus tramos —sin omitir ningún elemento— lo pone a 0. Vive en el
    modelo para que el escritor y el validador no puedan discrepar.
    """
    if max_stub_m is not None:
        return max_stub_m
    return float(getattr(model, 'diagram_max_stub_m', 1.0))


def diagram_anchor_node(
    model: FeederModel,
    node_id: str,
    *,
    max_stub_m: float | None = None,
    neighbors: LineNeighborIndex | None = None,
) -> str:
    """Snap micro service-stub tips to the upstream network bus for graphics.

    CYMDIST often models a ~0.3 m section from a primary SED node to a tip
    terminal where the load hangs. Electrically the load stays on the tip;
    graphically anchoring at the primary keeps SED/load symbols on the feeder.

    Pass ``neighbors`` when calling repeatedly; omitting it rebuilds the whole
    adjacency index for a single lookup.
    """
    max_stub_m = _umbral_tramo_oculto(model, max_stub_m)
    index = line_neighbors(model) if neighbors is None else neighbors
    adjacent = index.get(node_id, ())
    if len(adjacent) != 1:
        return node_id
    other_id, line = adjacent[0]
    if line.length_m <= max_stub_m:
        return other_id
    return node_id


def is_micro_service_stub_line(
    model: FeederModel,
    line: Line,
    *,
    max_stub_m: float | None = None,
    neighbors: LineNeighborIndex | None = None,
) -> bool:
    """True for ≤1 m tip sections that only hang a load/SED off the primary bus.

    These stay in ElmLne/StaCubic (electrical) but must not get IntGrf d_lin:
    at NA295 scale (~2 u/m) they render as dust and look like loose fragments.
    NA295 itself almost never draws such micro stubs (median span ~50 m).
    """
    max_stub_m = _umbral_tramo_oculto(model, max_stub_m)
    if line.length_m > max_stub_m:
        return False
    index = line_neighbors(model) if neighbors is None else neighbors
    if diagram_anchor_node(model, line.from_node, max_stub_m=max_stub_m, neighbors=index) == line.to_node:
        return True
    if diagram_anchor_node(model, line.to_node, max_stub_m=max_stub_m, neighbors=index) == line.from_node:
        return True
    return False


def diagram_line_sections(
    model: FeederModel,
    *,
    max_stub_m: float | None = None,
    neighbors: LineNeighborIndex | None = None,
) -> set[str]:
    """SectionIDs that receive IntGrf d_lin (excludes micro service stubs)."""
    index = line_neighbors(model) if neighbors is None else neighbors
    return {
        line.section_id
        for line in model.lines
        if not is_micro_service_stub_line(model, line, max_stub_m=max_stub_m, neighbors=index)
    }


def diagram_line_rail_counts(
    model: FeederModel,
    *,
    max_stub_m: float | None = None,
    neighbors: LineNeighborIndex | None = None,
    drawn: set[str] | None = None,
) -> tuple[int, int, int]:
    """Return ``(overhead_drawn, underground_drawn, d_lin_graphics)``.

    One IntGrf ``d_lin`` per drawn ElmLne (NA295 pattern). Underground look in
    DIgSILENT comes from ``ElmLne.inAir=0``, not duplicate graphics.
    """
    if drawn is None:
        drawn = diagram_line_sections(model, max_stub_m=max_stub_m, neighbors=neighbors)
    oh = ug = 0
    for line in model.lines:
        if line.section_id not in drawn:
            continue
        if line.overhead:
            oh += 1
        else:
            ug += 1
    return oh, ug, oh + ug


def parallel_circuit_graphic_offsets(
    model: FeederModel,
    *,
    offset_du: float = 4.0,
) -> dict[str, float]:
    """Signed diagram offset for true parallel circuits (same From↔To).

    CYMDIST encodes doble circuito as two SECTION rows sharing endpoints.
    Both ElmLne are kept electrically; graphics are offset so DIgSILENT shows
    two distinct ternaries instead of overlapping ghosts.
    """
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for line in model.lines:
        key = tuple(sorted((line.from_node, line.to_node)))
        groups[key].append(line.section_id)
    offsets: dict[str, float] = {}
    for sids in groups.values():
        if len(sids) < 2:
            continue
        ordered = sorted(sids)
        n = len(ordered)
        for i, sid in enumerate(ordered):
            offsets[sid] = (i - (n - 1) / 2.0) * offset_du
    return offsets


def visible_pointterm_nodes(
    model: FeederModel,
    *,
    neighbors: LineNeighborIndex | None = None,
    drawn: set[str] | None = None,
) -> set[str]:
    """Black PointTerm symbols so drawn lines are not floating fragments.

    Rules (aligned with NA295 density — most line ends sit on a PointTerm):
    - every endpoint of a *drawn* ElmLne (``diagram_line_sections``)
    - feeder head / source node
    - graphic anchors of loads/SEDs (upstream bus when tip is a ≤1 m stub)
    Hidden (still in ElmTerm electrical model):
    - micro service-stub tips (≤1 m) whose ``d_lin`` is omitted — never added,
      because anchors resolve to the primary bus
    """
    index = line_neighbors(model) if neighbors is None else neighbors
    if drawn is None:
        drawn = diagram_line_sections(model, neighbors=index)
    visible: set[str] = {model.source_node}
    for line in model.lines:
        if line.section_id in drawn:
            visible.add(line.from_node)
            visible.add(line.to_node)
    for load in model.loads:
        visible.add(diagram_anchor_node(model, load.node_id, neighbors=index))
    for sed in model.seds:
        visible.add(diagram_anchor_node(model, sed.node_id, neighbors=index))
    # Red unida: la cabecera de CADA alimentador lleva su fuente dibujada.
    combinado = getattr(model, 'combined', None)
    for ref in (getattr(combinado, 'feeders', None) or ()):
        visible.add(ref.source_node)
    # Interruptores sin tramo: sin sus dos PointTerm el símbolo quedaría conectado a
    # la nada en el diagrama.
    for acoplador in getattr(model, 'couplers', ()):
        visible.add(acoplador.node_a)
        visible.add(acoplador.node_b)
    for enlace in (getattr(combinado, 'ties', None) or ()):
        visible.add(enlace.node_a)
        visible.add(enlace.node_b)
    return visible


@dataclass(frozen=True)
class DiagramSymbolLayout:
    """Radios, desplazamientos y tamaños de símbolo en unidades de diagrama.

    En la escala NA295 son los de la referencia. En una hoja normalizada salen de la
    cuadrícula (ver :func:`_diagram_symbol_layout`).
    """

    load_radius: float
    sed_radius: float
    source_offset: float
    sed_size: float
    median_segment: float
    parallel_offset: float = 4.0
    grid: float = 0.0
    """Paso de la cuadrícula de la hoja (mm); 0 en la escala NA295."""
    symbol_mm: float = 0.0
    """Tamaño objetivo de un símbolo sobre la hoja (mm); 0 en la escala NA295."""
    sizes: tuple[tuple[str, float], ...] = ()

    def tam(self, simbolo: str) -> float:
        """``rSizeX``/``rSizeY`` del símbolo: multiplicador de su tamaño propio en PF."""
        return dict(self.sizes).get(
            simbolo, REF_SED_SIZE if simbolo == 'SecSubProd' else REF_SYMBOL_SIZE)


# Reference IntGrf conventions (Ica / Nazca geographic export NA295):
# PointTerm / d_lin / d_load / d_net → rSizeX=rSizeY=1
# SecSubProd (SED triangle) → rSizeX=rSizeY=5
REF_SYMBOL_SIZE = 1.0
REF_SED_SIZE = 5.0
# Offsets in diagram units at NA295 geographic scale (~2.08 u/m).
REF_LOAD_RADIUS = 40.0
REF_SED_RADIUS = 20.0
REF_SOURCE_OFFSET = 40.0
# Inside ElmSubstat (double-click triangle): LV bus like NA295 SE_*_2.
REF_SED_LV_KV = 0.22
# DIgSILENT feeder colour (NA295 uses 10/11); one ElmFeeder per converted network.
REF_FEEDER_ICOLOR = 11
# Offset between true parallel circuits sharing the same From↔To endpoints.
PARALLEL_CIRCUIT_OFFSET_DU = 4.0


#: Formatos de hoja de PowerFactory 2024 (Sys\Lib, ``SetFormat``), en mm, apaisados.
FORMATOS_HOJA: dict[str, tuple[float, float]] = {
    'A0': (1188.0, 840.0), 'A1': (840.0, 594.0), 'A2': (594.0, 420.0),
    'A3': (420.0, 297.0), 'A4': (297.0, 210.0),
}

#: Tamaño propio de cada símbolo en la biblioteca de PowerFactory 2024: el mayor lado
#: de ``IntSym.rBoundSzX/Y``, leído de Sys\Lib\Grf. ``rSizeX`` lo multiplica.
TAMANO_PROPIO_SIMBOLO: dict[str, float] = {
    'PointTerm': 1.3125, 'd_couple': 4.375, 'd_load': 6.5625, 'd_net': 6.5625,
    'SecSubProd': 8.0, 'd_lin': 8.75,
}

#: Pasos de cuadrícula normalizados (mm), de menor a mayor.
CUADRICULAS_MM = (0.05, 0.1, 0.2, 0.25, 0.5, 1.0, 2.0, 5.0)

#: Tamaño relativo de cada símbolo respecto al símbolo tipo de la hoja.
PROPORCION_SIMBOLO = {
    'PointTerm': 0.5, 'd_couple': 1.0, 'd_load': 1.0, 'd_net': 1.5,
    'SecSubProd': 1.2, 'd_lin': 0.6,
}


def formato_hoja(nombre: str) -> tuple[float, float]:
    clave = (nombre or '').strip().upper()
    if clave not in FORMATOS_HOJA:
        raise ValueError(f'Formato de hoja desconocido: {nombre!r}. '
                         f'Use uno de {", ".join(FORMATOS_HOJA)}.')
    return FORMATOS_HOJA[clave]


def _cuadricula_y_simbolo(segmentos_mm: list[float], lado_menor_mm: float) -> tuple[float, float]:
    """Paso de cuadrícula y tamaño del símbolo tipo, ambos en mm de la hoja.

    El símbolo se mide contra la red dibujada: la mitad del tramo mediano, para que
    dos símbolos seguidos no se toquen. Se acota entre 0,4 mm (legible al imprimir) y
    el 0,8 % del lado menor de la hoja (no tapar la red). La cuadrícula es el mayor paso
    normalizado que cabe cuatro veces en el símbolo, y el símbolo se redondea a un
    múltiplo de ella: así todo encaja en la rejilla de PowerFactory.
    """
    validos = sorted(x for x in segmentos_mm if x > 0)
    mediana = validos[len(validos) // 2] if validos else 5.0
    simbolo = min(max(0.5 * mediana, 0.4), 0.008 * lado_menor_mm)
    grid = CUADRICULAS_MM[0]
    for paso in CUADRICULAS_MM:
        if paso <= simbolo / 4.0:
            grid = paso
    simbolo = max(2 * grid, round(simbolo / grid) * grid)
    return grid, simbolo


def _diagram_symbol_layout(
    geography: GeographyManifest,
    model: FeederModel,
    map_point,
    *,
    min_segment_m: float = 1.0,
    sheet: 'DiagramSheet | None' = None,
) -> DiagramSymbolLayout:
    """Return NA295 symbol sizes/offsets (not density-adaptive).

    Geographic placement still follows GPS via ``map_point``; only the graphic
    footprint of loads/SEDs/source matches the reference DGS so DIgSILENT
    schematic and map views keep the same element scale as NA295.
    """
    if sheet is not None and sheet.formato:
        # Hoja normalizada: los símbolos se miden en la cuadrícula de la hoja.
        segmentos = [ln.length_m * sheet.scale for ln in model.lines if ln.length_m > 0]
        grid, simbolo = _cuadricula_y_simbolo(segmentos, min(sheet.width, sheet.height))
        tamanos = tuple(
            (nombre, round(PROPORCION_SIMBOLO[nombre] * simbolo / propio, 6))
            for nombre, propio in sorted(TAMANO_PROPIO_SIMBOLO.items())
        )
        return DiagramSymbolLayout(
            load_radius=1.5 * simbolo,
            sed_radius=1.0 * simbolo,
            source_offset=2.0 * simbolo,
            sed_size=dict(tamanos)['SecSubProd'],
            median_segment=simbolo,
            parallel_offset=0.5 * simbolo,
            grid=grid,
            symbol_mm=simbolo,
            sizes=tamanos,
        )
    _ = (geography, model, map_point, min_segment_m)
    return DiagramSymbolLayout(
        load_radius=REF_LOAD_RADIUS,
        sed_radius=REF_SED_RADIUS,
        source_offset=REF_SOURCE_OFFSET,
        sed_size=REF_SED_SIZE,
        median_segment=REF_LOAD_RADIUS,
    )


# Calibrated from referencia NA295 (Ica / Nazca GPS ≈ -14.9°, -75.0°):
# IntGrf extent ≈ 54623 over ≈ 26283 m GPS span → ~2.08 diagram units per meter.
# Same scale keeps schematic + DIgSILENT Geographic Diagram element sizes aligned
# with NA295; GPSlat/GPSlon on ElmTerm/ElmSubstat place points on the PF map.
REF_DIAGRAM_UNITS_PER_METER = 2.08
# Escala geográfica calibrada con NA295; el lienzo se dimensiona con la red y nunca
# reduce esta escala por el tamaño total del dibujo.
# Margin so edge symbols (loads/SED/source) and parallel-circuit offsets stay on-sheet.
DIAGRAM_SHEET_MARGIN_DU = max(
    REF_LOAD_RADIUS,
    REF_SED_RADIUS,
    REF_SOURCE_OFFSET,
) + PARALLEL_CIRCUIT_OFFSET_DU + REF_SYMBOL_SIZE


def _adaptive_scale(
    meter_xy: dict[str, tuple[float, float]],
    visible_ids: set[str],
    *,
    extra_points: list[tuple[float, float]] | None = None,
    units_per_meter: float = REF_DIAGRAM_UNITS_PER_METER,
) -> float:
    """Mantiene la escala real de referencia; el tamaño de hoja no interviene."""
    _ = (meter_xy, visible_ids, extra_points)
    return units_per_meter


def _geography_meter_frame(
    geography: GeographyManifest,
) -> tuple[float, float, dict[str, tuple[float, float]], list[tuple[float, float]]]:
    """Local equirectangular meters from WGS84 — same aspect as TXT projected coords."""
    lats = [p.lat for p in geography.nodes.values()]
    lons = [p.lon for p in geography.nodes.values()]
    origin_lat = sum(lats) / len(lats)
    origin_lon = sum(lons) / len(lons)
    meter_xy = {
        node_id: geo_to_meters(point, origin_lat, origin_lon)
        for node_id, point in geography.nodes.items()
    }
    extras: list[tuple[float, float]] = []
    for gline in geography.lines.values():
        for point in gline.path:
            extras.append(geo_to_meters(point, origin_lat, origin_lon))
    return origin_lat, origin_lon, meter_xy, extras


def _diagram_mapper_hoja(geography: GeographyManifest, formato: str):
    """Red entera dentro de una hoja normalizada, con escala isótropa y centrada.

    Las coordenadas son milímetros de la hoja, con el origen en su esquina inferior
    izquierda: PowerFactory dimensiona la hoja importada con el recuadro de los
    gráficos, así que si todo cae en [0, ancho]×[0, alto] la hoja es la pedida y no una
    a medida de metros de ancho. La orientación se elige por la forma de la red.
    """
    ancho, alto = formato_hoja(formato)
    origin_lat, origin_lon, meter_xy, extras = _geography_meter_frame(geography)
    puntos = list(meter_xy.values()) + extras
    xmin = min(p[0] for p in puntos)
    xmax = max(p[0] for p in puntos)
    ymin = min(p[1] for p in puntos)
    ymax = max(p[1] for p in puntos)
    span_x = max(xmax - xmin, 1.0)
    span_y = max(ymax - ymin, 1.0)
    orientacion = 'horizontal'
    if span_y > span_x:
        ancho, alto = alto, ancho
        orientacion = 'vertical'
    # Margen: 4 % del lado menor, holgura para los símbolos de borde (fuente, cargas).
    margen = max(0.04 * min(ancho, alto), 5.0)
    escala = min((ancho - 2 * margen) / span_x, (alto - 2 * margen) / span_y)
    ox = (ancho - span_x * escala) / 2.0 - xmin * escala
    oy = (alto - span_y * escala) / 2.0 - ymin * escala

    def map_point(point: GeoPoint) -> tuple[float, float]:
        x_m, y_m = geo_to_meters(point, origin_lat, origin_lon)
        return x_m * escala + ox, y_m * escala + oy

    sheet = DiagramSheet(scale=escala, xmin=0.0, ymin=0.0, xmax=ancho, ymax=alto,
                         formato=formato.strip().upper(), orientacion=orientacion)
    return map_point, sheet


def _diagram_mapper(
    geography: GeographyManifest,
    visible_ids: set[str],
    *,
    margin_du: float = DIAGRAM_SHEET_MARGIN_DU,
    formato: str | None = None,
    units_per_meter: float | None = None,
):
    """Return (map_point, DiagramSheet) with scale covering the full network map."""
    if formato:
        return _diagram_mapper_hoja(geography, formato)
    origin_lat, origin_lon, meter_xy, extras = _geography_meter_frame(geography)
    scale = _adaptive_scale(
        meter_xy,
        visible_ids,
        extra_points=extras,
        units_per_meter=units_per_meter or REF_DIAGRAM_UNITS_PER_METER,
    )

    def map_point(point: GeoPoint) -> tuple[float, float]:
        x_m, y_m = geo_to_meters(point, origin_lat, origin_lon)
        return x_m * scale, y_m * scale

    sheet_points = [map_point(p) for p in geography.nodes.values()]
    for gline in geography.lines.values():
        sheet_points.extend(map_point(p) for p in gline.path)
    if not sheet_points:
        sheet = DiagramSheet(scale=scale, xmin=0.0, ymin=0.0, xmax=0.0, ymax=0.0)
        return map_point, sheet

    xs = [p[0] for p in sheet_points]
    ys = [p[1] for p in sheet_points]
    sheet = DiagramSheet(
        scale=scale,
        xmin=min(xs) - margin_du,
        ymin=min(ys) - margin_du,
        xmax=max(xs) + margin_du,
        ymax=max(ys) + margin_du,
    )
    return map_point, sheet


def _line_irot(path: list[tuple[float, float]]) -> int:
    if len(path) < 2:
        return 0
    # Prefer mid-segment direction when polyline has bends.
    if len(path) >= 3:
        mid = len(path) // 2
        x0, y0 = path[mid - 1]
        x1, y1 = path[mid]
    else:
        x0, y0 = path[0]
        x1, y1 = path[-1]
    angle = math.degrees(math.atan2(y1 - y0, x1 - x0))
    return int(round(angle)) % 360


def _offset_polyline(
    points: list[tuple[float, float]],
    distance: float,
) -> list[tuple[float, float]]:
    """Offset a polyline by ``distance`` along the left-hand normal."""
    if len(points) < 2 or distance == 0.0:
        return list(points)
    out: list[tuple[float, float]] = []
    last = len(points) - 1
    for i, (x, y) in enumerate(points):
        if i == 0:
            dx = points[1][0] - x
            dy = points[1][1] - y
        elif i == last:
            dx = x - points[i - 1][0]
            dy = y - points[i - 1][1]
        else:
            dx = points[i + 1][0] - points[i - 1][0]
            dy = points[i + 1][1] - points[i - 1][1]
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length, dx / length
        out.append((x + nx * distance, y + ny * distance))
    return out


def ug_parallel_rail_paths(
    center: list[tuple[float, float]],
    *,
    offset: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Two parallel paths offset from ``center``, tapered to the same endpoints."""
    if len(center) < 2:
        return list(center), list(center)
    start, end = center[0], center[-1]
    left = _offset_polyline(center, offset)
    right = _offset_polyline(center, -offset)
    left[0] = start
    left[-1] = end
    right[0] = start
    right[-1] = end
    return left, right


#: Puntos de un ``IntGrfcon`` que PowerFactory admite: guarda ``rX``/``rY`` en un vector
#: de 20 y con más rechaza el DGS entero (``ComImport`` devuelve -10, IN191 + TA295,
#: 2026-10-14).
PUNTOS_POR_CONECTOR_PF = 20


def _puntos_que_dan_la_forma(points: list[tuple[float, float]], maximo: int) -> list[tuple[float, float]]:
    """Los ``maximo`` puntos que mejor conservan la curva, con sus dos extremos.

    Se añade cada vez el punto más alejado de la polilínea ya elegida (Douglas-Peucker
    por número de puntos): un trazado de 74 puntos queda a pocos metros del GPS en vez
    de cortar las curvas, que es lo que hacía tomar puntos a intervalos fijos.
    """
    if len(points) <= maximo:
        return list(points)
    elegidos = {0, len(points) - 1}

    def distancia(p, a, b) -> float:
        dx, dy = b[0] - a[0], b[1] - a[1]
        largo = dx * dx + dy * dy
        t = 0.0 if largo == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo))
        return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)

    while len(elegidos) < maximo:
        orden = sorted(elegidos)
        mejor, mejor_d = None, -1.0
        for i, j in zip(orden, orden[1:]):
            for k in range(i + 1, j):
                d = distancia(points[k], points[i], points[j])
                if d > mejor_d:
                    mejor, mejor_d = k, d
        if mejor is None:
            break
        elegidos.add(mejor)
    return [points[i] for i in sorted(elegidos)]


def _connector_values(points: list[tuple[float, float]]) -> dict[str, object]:
    # La curva de la grid es la del trazado GPS que dibuja el mapa, hasta donde
    # PowerFactory admite puntos por conector.
    points = _puntos_que_dan_la_forma(points, PUNTOS_POR_CONECTOR_PF)
    values: dict[str, object] = {'rX:SIZEROW': len(points), 'rY:SIZEROW': len(points)}
    for i, (x, y) in enumerate(points):
        values[f'rX:{i}'] = x
        values[f'rY:{i}'] = y
    return values


def _al_origen_de_cada_diagrama(graficos: list[dict[str, object]],
                                conectores: list[dict[str, object]],
                                hoja: DiagramSheet, diagrama_principal: str,
                                margen: float = DIAGRAM_SHEET_MARGIN_DU) -> DiagramSheet:
    """Lleva cada diagrama a su origen: su gráfico más bajo y el más a la izquierda, al margen.

    DIgSILENT dimensiona la hoja de un diagrama importado desde (0, 0) hasta el mayor de sus
    gráficos: lo que cae en negativo queda fuera. Las coordenadas salen del centro del mapa
    de toda la red, y Pisco tenía un cuarto del dibujo fuera de su hoja; en Nasca por SET
    (2026-10-24) cada diagrama seguía en el marco del zonal, la SET 91 se quedó en A4 y la
    55 con una hoja de alto negativo (022:RF-65). Desplazar no cambia la escala ni el
    recorrido de las líneas, y el GPS de barras y líneas no se toca. Devuelve la hoja del
    diagrama principal.
    """
    diagrama_de = {g['FID']: g['fold_id'] for g in graficos}
    xs: dict[object, list[float]] = defaultdict(list)
    ys: dict[object, list[float]] = defaultdict(list)
    for g in graficos:
        xs[g['fold_id']].append(float(g['rCenterX']))
        ys[g['fold_id']].append(float(g['rCenterY']))
    for c in conectores:
        d = diagrama_de[c['fold_id']]
        for i in range(int(c['rX:SIZEROW'])):
            xs[d].append(float(c[f'rX:{i}']))
            ys[d].append(float(c[f'rY:{i}']))
    paso = {d: (margen - min(xs[d]), margen - min(ys[d])) for d in xs}
    for g in graficos:
        dx, dy = paso[g['fold_id']]
        g['rCenterX'] = float(g['rCenterX']) + dx
        g['rCenterY'] = float(g['rCenterY']) + dy
    for c in conectores:
        dx, dy = paso[diagrama_de[c['fold_id']]]
        for i in range(int(c['rX:SIZEROW'])):
            c[f'rX:{i}'] = float(c[f'rX:{i}']) + dx
            c[f'rY:{i}'] = float(c[f'rY:{i}']) + dy
    if diagrama_principal not in paso:
        return hoja
    dx, dy = paso[diagrama_principal]
    return replace(hoja, xmin=0.0, ymin=0.0, xmax=max(xs[diagrama_principal]) + dx + margen,
                   ymax=max(ys[diagrama_principal]) + dy + margen)


def _radial_offsets(count: int, radius: float) -> list[tuple[float, float]]:
    if count <= 0:
        return []
    if count == 1:
        return [(radius, 0.0)]
    return [
        (radius * math.cos(2.0 * math.pi * i / count - math.pi / 2.0),
         radius * math.sin(2.0 * math.pi * i / count - math.pi / 2.0))
        for i in range(count)
    ]


def _sed_stype(sed: Sed) -> str:
    if sed.design_kva > 0:
        return f'{format(sed.design_kva, ".12g")} kVA'
    return ''


def tr2_strn_mva(design_kva: float) -> float:
    """Transformer rated power in MVA (NA295 TypTr2.strn)."""
    return max(float(design_kva), 1.0) / 1000.0


#: Tensión de cortocircuito que se escribe en TypTr2 mientras no haya ficha.
REF_TR2_UK_PCT = 4.0


def tr2_losses_kw(design_kva: float, *, uk_pct: float = REF_TR2_UK_PCT) -> tuple[float, float]:
    """Pérdidas ``(cobre, hierro)`` en kW, coherentes con la potencia y con ``uk``.

    Hay una restricción física que PowerFactory comprueba y que es fácil violar por
    accidente: la parte resistiva de la impedancia no puede superar la impedancia
    total. En porcentaje, ``uR% = Pcu / Sn · 100`` debe ser menor que ``uk%``.

    La versión anterior calculaba ``Pcu = max(Sn·10, 0.1) kW`` con un suelo fijo de
    0,1 kW. Ese suelo, combinado con el suelo de 1 kVA de :func:`tr2_strn_mva`, daba
    para una SED de potencia declarada 0 un ``uR%`` del 10 % frente a un ``uk%`` del
    4 %: impedancia imposible. **Y PowerFactory no la descarta sola: rechaza el cálculo
    entero.** Una SED así entre 7.282 dejaba sin flujo de potencia a toda la red, con
    el mensaje «Real part of the positive-sequence impedance too high».

    Ahora las pérdidas salen de los máximos del Reglamento (UE) 548/2014 interpolados
    por potencia —los mismos que usa el catálogo de :mod:`convertersmartgrid.dominio.catalog_data`—, y
    fuera del rango tabulado se recurre al 1 % de la potencia nominal. En ambos casos
    se recorta al 40 % de ``uk%``, que deja el margen que el propio PowerFactory exige
    sin inventar un valor con pinta de medido.

    Sigue sin ser la ficha del transformador instalado, y el catálogo lo dice: estas
    cifras son un tope reglamentario, no un protocolo de ensayo.
    """
    from ..dominio.catalog_data import TRAFO_PERDIDAS_UE, trafo_interpola

    kva = max(float(design_kva), 1.0)
    pcu = trafo_interpola(kva, TRAFO_PERDIDAS_UE, 2)   # Pk nivel 2, en W
    pfe = trafo_interpola(kva, TRAFO_PERDIDAS_UE, 3)   # Po nivel 2, en W
    pcu_kw = (pcu / 1000.0) if pcu is not None else kva * 0.01
    pfe_kw = (pfe / 1000.0) if pfe is not None else kva * 0.0015

    # uR% = Pcu[kW] / Sn[kVA] · 100  <  uk%. Se deja al 40 % del límite.
    tope_kw = uk_pct * 0.40 * kva / 100.0
    return min(pcu_kw, tope_kw), min(pfe_kw, tope_kw)


def tr2_curmg_pct(design_kva: float, pfe_kw: float) -> float:
    """Corriente de vacío en %, nunca por debajo de la que exigen las pérdidas.

    PowerFactory comprueba que la corriente de vacío no sea menor que su componente
    activa: ``i0% >= Pfe / Sn · 100``. Escribir ``curmg = 0`` con ``pfe > 0`` provoca
    un aviso por transformador —«No Load Current is smaller than No Load Losses»— y
    PowerFactory la recalcula por su cuenta. Se toma el valor típico de norma y se
    garantiza el mínimo físico.
    """
    from ..dominio.catalog_data import TRAFO_IO_TIPICO, trafo_interpola

    kva = max(float(design_kva), 1.0)
    tipico = trafo_interpola(kva, TRAFO_IO_TIPICO)
    minimo = pfe_kw / kva * 100.0
    return max(tipico if tipico is not None else 2.0, minimo * 1.05)


def seds_con_barra_propia(model) -> dict[tuple[str, str], str]:
    """SED cuya barra del alimentador pasa a ser su barra de MT: ``{clave: nodo}``.

    Como en el NA295 que exporta PowerFactory (131 SED, sus líneas entran en la barra
    interior). Con una barra fuera y un ElmCoup «SW_SE…» dentro, el triángulo no tenía
    conexión dibujada con su barra: al mover SE50195 a mano en NA293 + NA295, el cable y
    el fusible EQ_1080_875778 quedaban sueltos (021:RF-12). La barra conserva su nombre.
    Varias SED en una barra, o la barra de una fuente, siguen con su barra aparte y su
    acoplador: una barra no cabe en dos ElmSubstat.
    """
    combinado = getattr(model, 'combined', None)
    fuentes = {model.source_node} | {
        ref.source_node for ref in (getattr(combinado, 'feeders', None) or ())}
    por_nodo = Counter(sed.node_id for sed in model.seds)
    return {
        (sed.section_id, sed.device_number): sed.node_id for sed in model.seds
        if por_nodo[sed.node_id] == 1 and sed.node_id in model.nodes
        and sed.node_id not in fuentes
    }


#: Lo que dice la cabecera del DGS según la fuente (056:RF-3). Los TXT no los exporta CYMDIST (aclaración de 056:RF-8,
#: orden del usuario del 2026-11-22): su cabecera dice «TXT». Los DGS escritos antes con «CYMDIST» se siguen leyendo
#: como TXT (``tools/powerfactory_acceptance.py``) y la línea base de la 001 iguala esa línea al compararlos.
_ORIGEN_DGS = {'txt': 'TXT', 'mdb': 'Access (.mdb)', 'vnr': 'VNR-GIS'}


def write_dgs(
    model: FeederModel,
    path: Path | str,
    *,
    schema_profile: str = 'pf21_dgs_1_8_4',
    geography: GeographyManifest | None = None,
    trafos: Mapping[float, Mapping[str, float]] | None = None,
) -> DgsManifest:
    """Escribe el DGS del modelo.

    ``trafos`` son los datos de catálogo de los transformadores de SED por potencia
    en kVA —``uk_pct``, ``Pk_W``, ``Po_W`` y opcionalmente ``io_pct``— (ver
    :func:`convertersmartgrid.aplicacion.catalog.leer_trafos`). Una potencia que el catálogo trae completa
    usa esos valores; las demás, los máximos del Reglamento (:func:`tr2_losses_kw`).
    """
    global _CANONICAS
    _CANONICAS = siglas_canonicas()                                   # 027:T23, una vez por DGS
    schema = load_schema(schema_profile)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    reg = FidRegistry()

    # En una red unida conviven 10 kV y 22,9 kV, así que la tensión es del nodo, no del
    # modelo. `combined` solo está relleno cuando se han unido varios alimentadores
    # (ver convertersmartgrid.aplicacion.combine); con uno solo, todo esto devuelve model.nominal_kv y el
    # resultado es idéntico al de siempre.
    combinado = getattr(model, 'combined', None)
    node_kv: dict[str, float] = getattr(combinado, 'node_kv', {}) if combinado else {}
    type_kv: dict[str, float] = getattr(combinado, 'type_kv', {}) if combinado else {}

    def kv_de(node_id: str) -> float:
        return node_kv.get(node_id, model.nominal_kv)

    # Nodos sin camino a ninguna fuente. Se escriben fuera de servicio para que el
    # flujo converja, pero siguen en el modelo y se siguen dibujando (ver
    # convertersmartgrid.aplicacion.combine.CombinedInfo.de_energised).
    sin_alimentar: set[str] = getattr(combinado, 'de_energised', set()) if combinado else set()

    def fuera(node_id: str) -> int:
        return 1 if node_id in sin_alimentar else 0

    general_fid = reg.new()
    network_fid = reg.new()
    diagram_fid = reg.new() if geography is not None else ''
    # Spec 022: con la estructura de la empresa, una red (y su diagrama) por zonal, más una
    # «Sin SET» si hay alimentadores fuera de ella (RF-8, RF-19); sin ella, una sola (RF-6).
    barras_set = list(getattr(combinado, 'barras_set', None) or []) if combinado else []
    sin_set = set(getattr(combinado, 'sin_set', None) or []) if combinado else set()
    net_fids = {'': network_fid}
    diag_fids = {'': diagram_fid}
    zonal_de_nodo: dict[str, str] = {}
    if barras_set:
        from ..aplicacion.combine import red_de_nodos, redes_en_orden

        # 022:RF-64: en un zonal dividido, una red y un diagrama por SET.
        orden = redes_en_orden(model)
        net_fids = {z: (network_fid if i == 0 else reg.new()) for i, z in enumerate(orden)}
        diag_fids = {z: (diagram_fid if i == 0 or geography is None else reg.new())
                     for i, z in enumerate(orden)}
        zonal_de_nodo = red_de_nodos(model)
    primera = next(iter(net_fids))
    posicion = {z: i for i, z in enumerate(net_fids)}

    def red_de(node_id: str) -> str:
        return zonal_de_nodo.get(node_id, primera)

    def net_of(node_id: str) -> str:
        return net_fids.get(red_de(node_id), network_fid)

    def diag_of(node_id: str) -> str:
        return diag_fids.get(red_de(node_id), diagram_fid)

    def red_del_par(a: str, b: str) -> str:
        # 022:RF-68: un enlace entre dos redes, en la que va antes (la SET de menor código),
        # sea cual sea el lado que la unión dejó como node_a.
        return min(red_de(a), red_de(b), key=lambda z: posicion.get(z, len(posicion)))

    type_fids = {key: reg.new() for key in sorted(model.line_types)}
    node_fids = {node_id: reg.new() for node_id in sorted(model.nodes)}
    line_fids = {line.section_id: reg.new() for line in sorted(model.lines, key=lambda x: x.section_id)}
    load_keys = sorted((load.section_id, load.device_number) for load in model.loads)
    load_fids = {key: reg.new() for key in load_keys}
    from ..dominio.model import capacitor_resolution_issue, resolve_capacitor_capacity
    from ..dominio.perfil_empresa import bancos_del_perfil_activo

    # 086:RF-174: el tamaño de banco con que se completa uno sin capacidad es del perfil, no del código.
    bancos = bancos_del_perfil_activo() if model.capacitors else None
    capacitor_values = {}
    for bank in model.capacitors:
        capacitor_values[(bank.network_id, bank.capacitor_id)] = (
            resolve_capacitor_capacity(bank, kv_de(bank.node_id), bancos)
        )
    complete_capacitors = sorted(
        (
            bank for bank in model.capacitors
            if capacitor_values[(bank.network_id, bank.capacitor_id)].kvar_per_step is not None
            and capacitor_values[(bank.network_id, bank.capacitor_id)].total_kvar is not None
            and bank.node_id in node_fids
        ),
        key=lambda bank: (bank.network_id, bank.capacitor_id, bank.node_id),
    )
    shunt_fids = {
        (bank.network_id, bank.capacitor_id): reg.new() for bank in complete_capacitors
    }
    capacitor_issues: list[dict] = []
    for bank in model.capacitors:
        effective = capacitor_values[(bank.network_id, bank.capacitor_id)]
        issue = capacitor_resolution_issue(
            bank, effective, node_exists=bank.node_id in node_fids, sin_tamanos=bancos is None,
        )
        if issue:
            capacitor_issues.append(issue)
    sed_keys = sorted((sed.section_id, sed.device_number) for sed in model.seds)
    sed_fids = {key: reg.new() for key in sed_keys}
    barra_propia = seds_con_barra_propia(model)
    sed_de_barra = {nodo: key for key, nodo in barra_propia.items()}
    # NA295 triangle interior: MT bus + BT bus + Tr2 (+ coupler to feeder node).
    sed_mt_fids = {key: node_fids[barra_propia[key]] if key in barra_propia else reg.new()
                   for key in sed_keys}
    sed_bt_fids = {key: reg.new() for key in sed_keys}
    sed_tr_fids = {key: reg.new() for key in sed_keys}
    sed_coup_fids = {key: reg.new() for key in sed_keys if key not in barra_propia}
    # 054: las fases de cada tramo, de cada SED (las de su carga) y de cada barra (las de lo que
    # llega a ella). Con todo ABC no cambia nada del DGS (054:RF-6).
    cargas_por_clave = {(x.section_id, x.device_number): x for x in model.loads}
    fases_linea = {ln.section_id: letras_de_fase(ln.phase) for ln in model.lines}
    fases_sed = {(s.section_id, s.device_number): letras_de_fase(
        getattr(cargas_por_clave.get(s.load_key), 'phase', 'ABC')) for s in model.seds}
    fases_en_nodo: dict[str, set[str]] = {}
    for ln in model.lines:
        for n in (ln.from_node, ln.to_node):
            fases_en_nodo.setdefault(n, set()).update(fases_linea[ln.section_id])
    for s in model.seds:
        fases_en_nodo.setdefault(s.node_id, set()).update(fases_sed[(s.section_id, s.device_number)])
    hay_fases = (any(len(f) < 3 for f in fases_linea.values())
                 or any(len(f) < 3 for f in fases_sed.values()))

    def letras_nodo(node_id: str) -> str:
        f = fases_en_nodo.get(node_id)
        return ''.join(x for x in 'ABC' if x in f) if f else 'ABC'

    if hay_fases:
        schema = schema.con_fases()

    def clave_tr2(sed) -> tuple:
        # One TypTr2 per distinct (strn, utrn_h, utrn_l); 054:RF-4: y sus fases si no es trifásica.
        clave = (round(tr2_strn_mva(sed.design_kva), 9), round(kv_de(sed.node_id), 9), REF_SED_LV_KV)
        n = len(fases_sed[(sed.section_id, sed.device_number)])
        return clave if n == 3 else clave + (n,)

    tr2_type_keys: dict[tuple, str] = {}
    for sed in model.seds:
        # La tensión de alta es la del nodo al que cuelga la SED. En una red unida hay
        # SED a 10 kV y a 22,9 kV, y darles todas la tensión del modelo pondría un
        # transformador de 22,9/0,22 kV colgando de una barra de 10 kV.
        key = clave_tr2(sed)
        if key not in tr2_type_keys:
            tr2_type_keys[key] = reg.new()
    source_fid = reg.new()

    rows: dict[str, list[str]] = {name: [] for name in schema.tables}
    rows['General'].append(_make_row(schema, 'General', FID=general_fid, Descr='Version', Val=schema.general_version))
    for zonal, net_fid in net_fids.items():
        nombre_red = zonal or model.name
        rows['ElmNet'].append(_make_row(
            schema, 'ElmNet', FID=net_fid, OP='C', loc_name=_loc_name(nombre_red),
            fold_id='', frnom=60, pDiagram=diag_fids[zonal]
        ))
        if geography is not None:
            rows['IntGrfnet'].append(_make_row(
                schema, 'IntGrfnet', FID=diag_fids[zonal], OP='C', loc_name=_loc_name(nombre_red),
                snap_on=0, grid_on=1, ortho_on=0, pDataFolder=net_fid,
            ))
    # Spec 022: cada SET como subestación con sus barras de media dentro (RF-9, RF-10).
    set_fids: dict[str, str] = {}
    barra_en_set: dict[str, str] = {}
    for b in barras_set:
        if b.set_codigo not in set_fids:
            set_fids[b.set_codigo] = reg.new()
            gp = geography.nodes.get(b.node_id) if geography is not None else None
            rows['ElmSubstat'].append(_make_row(
                schema, 'ElmSubstat', FID=set_fids[b.set_codigo], OP='C',
                loc_name=_loc_name(b.rotulo), fold_id=net_of(b.node_id), sShort='SET', sType='',
                GPSlat=gp.lat if gp is not None else '', GPSlon=gp.lon if gp is not None else '',
            ))
        barra_en_set[b.node_id] = set_fids[b.set_codigo]
    # Spec 022: una zona de DIgSILENT por sistema eléctrico, con su sector típico y su norma
    # (RF-15, RF-16), en la red del zonal de su primer alimentador; cada barra de un
    # alimentador apunta a la de su sistema. Las barras de SET son de varios: sin zona.
    zona_fids: dict[str, str] = {}
    zona_de_nodo: dict[str, str] = {}
    if barras_set:
        sistemas = getattr(combinado, 'sistemas', None) or {}
        por_sistema: dict[str, list[str]] = {}
        for alim, sist in sorted(combinado.sistema_de.items()):
            if sist:
                por_sistema.setdefault(sist, []).append(alim)
        for sist, alims in sorted(por_sistema.items()):
            zona_fids[sist] = reg.new()
            dato = sistemas.get(sist)
            nombre = f'{sist} {dato.nombre}'.strip() if dato is not None else sist
            desc = (f'sector típico {dato.sector}; {dato.norma}' if dato is not None else '')
            red_zona = net_fids.get(combinado.red_de.get(alims[0], ''), network_fid)
            rows['ElmZone'].append(_make_row(
                schema, 'ElmZone', FID=zona_fids[sist], OP='C', loc_name=_loc_name(nombre),
                fold_id=red_zona, icolor=len(zona_fids) % 16 + 1, desc=desc,
            ))
        if zona_fids:
            schema = schema.con_zonas()
        barras_de_set = {b.node_id for b in barras_set}
        for nodo, alims in combinado.feeder_of_node.items():
            if alims and nodo not in barras_de_set:
                sist = combinado.sistema_de.get(alims[0], '')
                if sist in zona_fids:
                    zona_de_nodo[nodo] = zona_fids[sist]

    seds_by_key = {(sed.section_id, sed.device_number): sed for sed in model.seds}
    for key in sed_keys:
        sed = seds_by_key[key]
        gp = geography.nodes.get(sed.node_id) if geography is not None else None
        rows['ElmSubstat'].append(_make_row(
            schema, 'ElmSubstat', FID=sed_fids[key], OP='C',
            loc_name=_loc_name(sed.loc_name), fold_id=net_of(sed.node_id),
            sShort='T', sType=_sed_stype(sed), chr_name=_chr_name(sed.code),
            GPSlat=gp.lat if gp is not None else '',
            GPSlon=gp.lon if gp is not None else '',
        ))

    lv_phase = REF_SED_LV_KV / math.sqrt(3.0)
    for node_id in sorted(model.nodes):
        gp = geography.nodes[node_id] if geography is not None else None
        kv = kv_de(node_id)
        # La barra propia de una SED va dentro de su ElmSubstat (021:RF-12).
        dentro = sed_fids[sed_de_barra[node_id]] if node_id in sed_de_barra else None
        dentro = dentro or barra_en_set.get(node_id)            # 022:RF-10
        rows['ElmTerm'].append(_make_row(
            schema, 'ElmTerm', FID=node_fids[node_id], OP='C', loc_name=_loc_name(node_id),
            fold_id=dentro or net_of(node_id), typ_id='', systype=0, iUsage=0 if dentro else 1,
            uknom=kv, unknom=kv / math.sqrt(3.0), iminus=0, outserv=fuera(node_id),
            GPSlat=gp.lat if gp is not None else '', GPSlon=gp.lon if gp is not None else '', vtarget=1,
            cpZone=zona_de_nodo.get(node_id, ''), phtech=PHTECH_POR_FASES[len(letras_nodo(node_id))],
            chr_name=_chr_name(node_id),
        ))

    # Internal SED buses (folder children of ElmSubstat) — required for PF double-click SLD.
    for key in sed_keys:
        sed = seds_by_key[key]
        gp = geography.nodes.get(sed.node_id) if geography is not None else None
        sub_fid = sed_fids[key]
        if key not in barra_propia:
            rows['ElmTerm'].append(_make_row(
                schema, 'ElmTerm', FID=sed_mt_fids[key], OP='C',
                loc_name=_loc_name(sed.loc_name), fold_id=sub_fid, typ_id='',
                # La barra MT de la SED está a la tensión de su nodo del alimentador, que
                # en una red unida no tiene por qué ser la del modelo.
                systype=0, iUsage=0, uknom=kv_de(sed.node_id),
                unknom=kv_de(sed.node_id) / math.sqrt(3.0),
                iminus=0, outserv=fuera(sed.node_id),
                GPSlat=gp.lat if gp is not None else '',
                GPSlon=gp.lon if gp is not None else '',
                vtarget=1, phtech=PHTECH_POR_FASES[len(fases_sed[key])],
            ))
        rows['ElmTerm'].append(_make_row(
            schema, 'ElmTerm', FID=sed_bt_fids[key], OP='C',
            loc_name=_loc_name(f'{sed.loc_name}_BT'), fold_id=sub_fid, typ_id='',
            systype=0, iUsage=0, uknom=REF_SED_LV_KV, unknom=lv_phase,
            iminus=0, outserv=fuera(sed.node_id),
            GPSlat=gp.lat if gp is not None else '',
            GPSlon=gp.lon if gp is not None else '',
            vtarget=1, phtech=PHTECH_POR_FASES[len(fases_sed[key])],   # 054:RF-4: BT 1PH
        ))

    # 054:RF-2: un tipo más por cada conductor que también se usa con 1 o 2 fases.
    variantes_lne = {(ln.type_key, len(fases_linea[ln.section_id])) for ln in model.lines
                     if len(fases_linea[ln.section_id]) < 3}
    variante_fid = {v: reg.new() for v in sorted(variantes_lne)}
    for key, nfases in [(k, 3) for k in sorted(model.line_types)] + sorted(variantes_lne):
        typ = model.line_types[key]
        rated_ka = typ.ampacity_a / 1000.0 if typ.ampacity_a else 0.0
        nombre_tipo = _type_name(key, typ.code, type_kv.get(key))
        rows['TypLne'].append(_make_row(
            schema, 'TypLne', FID=type_fids[key] if nfases == 3 else variante_fid[(key, nfases)], OP='C',
            loc_name=_loc_name(nombre_tipo if nfases == 3 else f'{nombre_tipo}_{nfases}F'),
            uline=type_kv.get(key, model.nominal_kv),
            sline=rated_ka, InomAir=rated_ka, cohl_=1 if typ.source_table == 'LINE' else 0,
            rline=typ.r1_ohm_km, xline=typ.x1_ohm_km,
            rline0=typ.r0_ohm_km, xline0=typ.x0_ohm_km,
            Ithr=0, tmax=80, rtemp=75, systp=0, nlnph=nfases, nneutral=0,
            frnom=60, mlei=_material(typ.code),
            # El catálogo CYMDIST trae la susceptancia en µS/km, que es la unidad de
            # TypLne.bline. Escribirla como cero descartaba un dato correcto y dejaba
            # sin corriente capacitiva a los cables, donde vale ~95 µS/km frente a los
            # ~3,7 µS/km de una línea aérea.
            bline=typ.b1_source, bline0=typ.b0_source,
        ))

    for clave_tipo, fid in sorted(tr2_type_keys.items()):
        strn, utrn_h, utrn_l = clave_tipo[:3]
        nfases = clave_tipo[3] if len(clave_tipo) > 3 else 3
        # Pérdidas del Reglamento (UE) 548/2014 y recortadas para que uR% < uk%.
        # El suelo fijo anterior violaba esa condición en una SED de 0 kVA y
        # PowerFactory rechazaba el cálculo de TODA la red (ver tr2_losses_kw).
        kva = strn * 1000.0
        uk = REF_TR2_UK_PCT
        ficha = (trafos or {}).get(round(kva, 3))
        if ficha and all(ficha.get(k) for k in ('uk_pct', 'Pk_W', 'Po_W')):
            # Datos del catálogo. Se respetan salvo que violen uR% < uk%, que
            # PowerFactory rechaza para la red ENTERA; entonces se recorta y se sabe.
            uk = float(ficha['uk_pct'])
            pcutr = min(float(ficha['Pk_W']) / 1000.0, uk * 0.95 * kva / 100.0)
            pfe_kw = float(ficha['Po_W']) / 1000.0
            io = float(ficha.get('io_pct') or 0.0)
            curmg = max(io, pfe_kw / kva * 100.0 * 1.05) if io else tr2_curmg_pct(kva, pfe_kw)
        else:
            pcutr, pfe_kw = tr2_losses_kw(kva, uk_pct=uk)
            # Corriente de vacío coherente con las pérdidas en hierro: si curmg queda
            # en cero pero pfe no, PowerFactory avisa por cada transformador —909
            # avisos en trece alimentadores— y la recalcula sola.
            curmg = tr2_curmg_pct(kva, pfe_kw)
        rows['TypTr2'].append(_make_row(
            schema, 'TypTr2', FID=fid, OP='C',
            loc_name=_loc_name(f'TR_{format(strn * 1000.0, ".12g")}kVA'
                               + (f'_{nfases}F' if nfases < 3 else '')),
            # 054:RF-4: monofásica de retorno por tierra, alta en D a la tensión entre líneas
            # (medido en DIgSILENT en un proyecto real: en YN la BT salía muy por encima de 1 pu).
            nt2ph=nfases, strn=strn, frnom=60, utrn_h=utrn_h, utrn_l=utrn_l,
            uktr=uk, pcutr=pcutr, uk0tr=uk, ur0tr=0,
            tr2cn_h='D', tr2cn_l='YN' if nfases == 3 else 'D', nt2ag=5 if nfases == 3 else 0, curmg=curmg, pfe=pfe_kw,
            zx0hl_n=100, itapch=0, tap_side=0, dutap=0, phitr=0,
            nntap0=0, ntpmn=0, ntpmx=0, manuf='',
        ))

    for line in sorted(model.lines, key=lambda x: x.section_id):
        # Trazado GPS de la línea (spec 010): sin él, la vista geográfica de PowerFactory
        # dibujaba cada línea como una recta entre sus barras. Va en la tabla normalizada
        # «Matrix» de DGS 7.0, una fila por punto y coordenada (columna 0 latitud,
        # 1 longitud), comprobado al importar AL196 en PowerFactory 2024. El FID se deriva
        # del de la línea: pedirlo al registro renumeraría todo lo que viene después.
        gline = geography.lines.get(line.section_id) if geography is not None else None
        gps_fid = ''
        if gline is not None and gline.path:
            gps_fid = f'GPS_{line_fids[line.section_id]}'
            for fila, punto in enumerate(gline.path):
                rows['Matrix'].append(_make_row(
                    schema, 'Matrix', FID=gps_fid, MatColumn=0, MatRow=fila, Val=punto.lat))
                rows['Matrix'].append(_make_row(
                    schema, 'Matrix', FID=gps_fid, MatColumn=1, MatRow=fila, Val=punto.lon))
        rows['ElmLne'].append(_make_row(
            schema, 'ElmLne', FID=line_fids[line.section_id], OP='C',
            loc_name=_loc_name(line.section_id), fold_id=net_of(line.from_node),
            typ_id=(type_fids[line.type_key] if len(fases_linea[line.section_id]) == 3
                    else variante_fid[(line.type_key, len(fases_linea[line.section_id]))]),
            dline=line.length_km, fline=1,
            GPScoords=gps_fid, nlnum=1, inAir=1 if line.overhead else 0, chr_name=_chr_name(line.section_id),
        ))

    for key in sed_keys:
        sed = seds_by_key[key]
        typ_key = clave_tr2(sed)
        rows['ElmTr2'].append(_make_row(
            schema, 'ElmTr2', FID=sed_tr_fids[key], OP='C',
            loc_name=_loc_name(f'TR_{sed.loc_name}'), fold_id=sed_fids[key],
            typ_id=tr2_type_keys[typ_key], ntnum=1, outserv=fuera(sed.node_id), nntap=0,
            i_auto=0, ntrcn=0, usetp=1, usp_low=0.99, usp_up=1.01, t2ldc=0, chr_name=_chr_name(sed.code),
        ))
        if key in sed_coup_fids:
            rows['ElmCoup'].append(_make_row(
                schema, 'ElmCoup', FID=sed_coup_fids[key], OP='C',
                loc_name=_loc_name(f'SW_{sed.loc_name}'), fold_id=sed_fids[key],
                typ_id='', on_off=1, aUsage='cbk', nphase=len(fases_sed[key]), nneutral=0,
            ))

    loads_by_key = {(x.section_id, x.device_number): x for x in model.loads}
    # NA295 pattern: SED loads live *inside* ElmSubstat (module in the triangle),
    # not as sibling network objects with their own d_load symbol.
    nested_load_keys = {sed.load_key for sed in model.seds}
    for key in load_keys:
        load = loads_by_key[key]
        apparent = math.hypot(load.p_mw, load.q_mvar)
        name = load.display_name or load.customer_number or load.device_number or load.section_id
        fold = sed_fids[key] if key in nested_load_keys else net_of(load.node_id)   # 022:RF-8
        # Fases reales de la carga. Escribir una monofásica como trifásica equilibrada
        # reparte su corriente entre tres conductores en lugar de uno: subestima la
        # caída de tensión de ese ramal y borra el desequilibrio, que el TdR del VAD
        # manda evaluar. i_sym=0 le dice a PowerFactory que use plinir/plinis/plinit.
        letras = decode_phase(load.phase) or 'ABC'
        pr, ps, pt = split_by_phase(load.p_mw, load.phase)
        qr, qs, qt = split_by_phase(load.q_mvar, load.phase)
        rows['ElmLod'].append(_make_row(
            schema, 'ElmLod', FID=load_fids[key], OP='C', loc_name=_loc_name(name),
            fold_id=fold, typ_id='', mode_inp='PC', slini=apparent,
            plini=load.p_mw, qlini=load.q_mvar, coslini=load.pf,
            pf_recap=0, scale0=1, i_scale=1, outserv=fuera(load.node_id),
            classif=_loc_name(load.customer_type)[:20],
            # Denominador de SAIFI y SAIDI: los índices de la NTCSE se ponderan por
            # cliente. Sin esto el análisis de fiabilidad calcula otra cosa.
            #
            # Se escribe SOLO si hay dato. PowerFactory exige NrCust > 0 y rechaza el
            # cero con «Condition for Variable NrCust violated»: mandar cero producía
            # 545 errores de importación en un solo alimentador y, peor, PowerFactory
            # se quedaba con su valor por defecto de 1 sin que el recuento lo dijera.
            # En blanco se aplica ese mismo defecto, pero sin ensuciar el registro.
            NrCust=load.customers if load.customers > 0 else '',
            # 054:RF-4: la de una SED no trifásica, equilibrada: en su barra 1PH DIgSILENT la
            # hace «1PH PH-E» y consume su plini (medido en un proyecto real, 2026-11-01).
            i_sym=1 if letras == 'ABC' or (key in nested_load_keys and len(letras) < 3) else 0,
            plinir=pr, plinis=ps, plinit=pt,
            qlinir=qr, qlinis=qs, qlinit=qt,
            chr_name=_chr_name(load.device_number or load.section_id),
        ))

    capacitor_banks: list[dict] = []
    for bank in complete_capacitors:
        fid = shunt_fids[(bank.network_id, bank.capacitor_id)]
        effective = capacitor_values[(bank.network_id, bank.capacitor_id)]
        ctech, ilcph = _capacitor_technology(bank.phases)
        nominal_kv = effective.nominal_kv
        per_step = effective.kvar_per_step
        total_kvar = effective.total_kvar
        values = {
            'loc_name': _loc_name(bank.capacitor_id),
            'terminal': _loc_name(bank.node_id),
            'feeder': bank.feeder,
            'network_id': bank.network_id,
            'grid': model.name,
            'ctech': ctech,
            'shtype': 2,
            'qcapn': per_step / 1000.0,
            'ncapx': bank.steps,
            'ncapa': bank.steps,
            'ushnm': nominal_kv,
            'outserv': 0 if bank.in_service and not fuera(bank.node_id) else 1,
            'total_source_mvar': (
                bank.total_kvar / 1000.0 if bank.total_kvar is not None else None
            ),
            'total_effective_mvar': total_kvar / 1000.0,
            'phases': bank.phases,
            'capacity_origin': effective.origin,
            'correction': effective.correction,
        }
        capacitor_banks.append(values)
        rows['ElmShnt'].append(_make_row(
            schema, 'ElmShnt', FID=fid, OP='C', loc_name=values['loc_name'],
            fold_id=net_of(bank.node_id), systp=0, ctech=ctech, shtype=2,
            ushnm=nominal_kv, mode_inp='DEF', qcapn=values['qcapn'],
            ncapx=bank.steps, ncapa=bank.steps, outserv=values['outserv'],
            qrean=0, qtotn=values['total_effective_mvar'], tandc=0, fres=0,
            greaf0=0, grea=0, bcap=0, xrea=0, rrea=0, gparac=0,
            iswitch=0, imldc='V', iQorient=0, ilcph=ilcph, chr_name=_chr_name(bank.capacitor_id),
        ))

    # Una red unida tiene una fuente por alimentador: cada uno viene de su propia barra
    # de subestación. Un modelo de un alimentador tiene una sola, y el bucle recorre esa.
    fuentes = [(model.name, model.source_node, source_fid)]
    if barras_set:
        # 022:RF-11, RF-19: una por barra de SET; los «Sin SET», con la suya.
        fuentes = [(f'{b.set_codigo} {sufijo_tension(b.nominal_kv)}', b.node_id,
                    source_fid if i == 0 else reg.new()) for i, b in enumerate(barras_set)]
        fuentes += [(ref.name, ref.source_node, reg.new())
                    for ref in combinado.feeders if ref.name in sin_set]
    elif combinado is not None and getattr(combinado, 'feeders', None):
        fuentes = [
            (ref.name, ref.source_node, source_fid if i == 0 else reg.new())
            for i, ref in enumerate(combinado.feeders)
        ]
    source_fids = {nombre: fid for nombre, _node, fid in fuentes}
    for nombre_fuente, _nodo_fuente, fid_fuente in fuentes:
        rows['ElmXnet'].append(_make_row(
            schema, 'ElmXnet', FID=fid_fuente, OP='C',
            loc_name=_loc_name(f'External Grid {nombre_fuente}'),
            fold_id=net_of(_nodo_fuente), snss='', rntxn='', z2tz1='', snssmin='', rntxnmin='', z2tz1min='',
            chr_name='', bustp='SL', pgini=0, qgini=0, phiini=0, usetp=1,
            outserv=0, Kpf=0, K=0,
        ))

    line_cubic_fids: dict[tuple[str, int], str] = {}
    for line in sorted(model.lines, key=lambda x: x.section_id):
        line_fid = line_fids[line.section_id]
        for side, node_id, suffix in ((0, line.from_node, '1'), (1, line.to_node, '2')):
            cubic_fid = reg.new()
            line_cubic_fids[(line.section_id, side)] = cubic_fid
            rows['StaCubic'].append(_make_row(
                schema, 'StaCubic', FID=cubic_fid, OP='C',
                loc_name=_loc_name(f'Cub{suffix}_{line.section_id}'),
                fold_id=node_fids[node_id], obj_bus=side, obj_id=line_fid,
                **it2p_de(fases_linea[line.section_id], letras_nodo(node_id)),
            ))

    load_cubic_fids: dict[tuple[str, str], str] = {}
    for key in load_keys:
        load = loads_by_key[key]
        cubic_fid = reg.new()
        load_cubic_fids[key] = cubic_fid
        # Nested SED load hangs on internal BT bus (NA295 SE_*_2), not feeder node.
        fold_term = sed_bt_fids[key] if key in nested_load_keys else node_fids[load.node_id]
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=cubic_fid, OP='C',
            loc_name=_loc_name(f'Cub_{load.device_number}'), fold_id=fold_term,
            obj_bus=0, obj_id=load_fids[key],
            **(it2p_de(letras_de_fase(load.phase), letras_de_fase(load.phase)) if key in nested_load_keys
               else it2p_de(letras_de_fase(load.phase), letras_nodo(load.node_id))),
        ))

    for bank in complete_capacitors:
        fid = shunt_fids[(bank.network_id, bank.capacitor_id)]
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub_{bank.capacitor_id}'), fold_id=node_fids[bank.node_id],
            obj_bus=0, obj_id=fid, **it2p_de(letras_de_fase(bank.phases), letras_nodo(bank.node_id)),
        ))

    for key in sed_keys:
        # Transformer HV=MT (bus0), LV=BT (bus1)
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub1_TR_{seds_by_key[key].loc_name}'),
            fold_id=sed_mt_fids[key], obj_bus=0, obj_id=sed_tr_fids[key],
            **it2p_de(fases_sed[key], letras_nodo(seds_by_key[key].node_id) if key in barra_propia
                      else fases_sed[key]),
        ))
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub2_TR_{seds_by_key[key].loc_name}'),
            fold_id=sed_bt_fids[key], obj_bus=1, obj_id=sed_tr_fids[key],
            **it2p_de(fases_sed[key], fases_sed[key]),
        ))
        # Coupler: feeder TXT node ↔ internal MT bus (solo sin barra propia, 021:RF-12)
        sed = seds_by_key[key]
        if key not in sed_coup_fids:
            continue
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub1_SW_{sed.loc_name}'),
            fold_id=node_fids[sed.node_id], obj_bus=0, obj_id=sed_coup_fids[key],
            **it2p_de(fases_sed[key], letras_nodo(sed.node_id)),
        ))
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=reg.new(), OP='C',
            loc_name=_loc_name(f'Cub2_SW_{sed.loc_name}'),
            fold_id=sed_mt_fids[key], obj_bus=1, obj_id=sed_coup_fids[key],
            **it2p_de(fases_sed[key], fases_sed[key]),
        ))

    # Enlaces entre alimentadores: un ElmCoup NORMALMENTE ABIERTO por cada uno, con su
    # cubículo a cada lado. Abierto (on_off=0) es como opera la red de verdad —los
    # alimentadores son radiales y el enlace solo se cierra para transferir carga— y es
    # lo que necesita ComTieopt (manual §41.6) para tener algo que optimizar.
    tie_rows: list[tuple[object, str]] = []
    for enlace in (getattr(combinado, 'ties', ()) if combinado else ()):
        if enlace.node_a not in node_fids or enlace.node_b not in node_fids:
            continue
        coup_fid = reg.new()
        tie_rows.append((enlace, coup_fid))
        fases_enlace = fases_de_union(letras_nodo(enlace.node_a), letras_nodo(enlace.node_b))
        rows['ElmCoup'].append(_make_row(
            schema, 'ElmCoup', FID=coup_fid, OP='C',
            loc_name=_loc_name(enlace.name),
            fold_id=net_fids.get(red_del_par(enlace.node_a, enlace.node_b), network_fid), typ_id='',
            on_off=0, aUsage='swt', nphase=len(fases_enlace), nneutral=0,
        ))
        for lado, nodo in ((0, enlace.node_a), (1, enlace.node_b)):
            rows['StaCubic'].append(_make_row(
                schema, 'StaCubic', FID=reg.new(), OP='C',
                loc_name=_loc_name(f'Cub{lado + 1}_{enlace.name}'),
                fold_id=node_fids[nodo], obj_bus=lado, obj_id=coup_fid,
                **it2p_de(fases_enlace, letras_nodo(nodo)),
            ))

    # Interruptores sin tramo: los seccionadores de los tramos puente fundidos (ver
    # convertersmartgrid.dominio.puentes). Uno por dispositivo de la base, con su estado normal, entre
    # las dos barras que unía el puente. Van en la red, no en una SED.
    coupler_rows: list[tuple[object, str]] = []
    tipos_regulador: dict[str, str] = {}
    coupler_cubic_fids: dict[tuple[str, int], str] = {}
    for acoplador in sorted(getattr(model, 'couplers', ()),
                            key=lambda c: (c.section_id, c.node_a, c.name)):
        if acoplador.node_a not in node_fids or acoplador.node_b not in node_fids:
            continue
        if acoplador.regulador is not None:
            _fila_regulador(rows, schema, reg, acoplador, node_fids, tipos_regulador,
                            net_fids.get(red_del_par(acoplador.node_a, acoplador.node_b), network_fid))
            continue
        coup_fid = reg.new()
        coupler_rows.append((acoplador, coup_fid))
        fases_acoplador = fases_de_union(letras_nodo(acoplador.node_a), letras_nodo(acoplador.node_b))
        rows['ElmCoup'].append(_make_row(
            schema, 'ElmCoup', FID=coup_fid, OP='C',
            loc_name=_loc_name(acoplador.name),
            fold_id=net_fids.get(red_del_par(acoplador.node_a, acoplador.node_b), network_fid),
            typ_id='', on_off=int(acoplador.on_off), aUsage=USO_POR_CLASE.get(acoplador.kind, 'swt'),
            nphase=len(fases_acoplador), nneutral=0,
        ))
        for lado, nodo in ((0, acoplador.node_a), (1, acoplador.node_b)):
            coupler_cubic_fids[(acoplador.name, lado)] = cub_fid = reg.new()
            rows['StaCubic'].append(_make_row(
                schema, 'StaCubic', FID=cub_fid, OP='C',
                loc_name=_loc_name(f'Cub{lado + 1}_{acoplador.name}'),
                fold_id=node_fids[nodo], obj_bus=lado, obj_id=coup_fid,
                **it2p_de(fases_acoplador, letras_nodo(nodo)),
            ))

    # Un ElmFeeder por alimentador: es lo que da a PowerFactory la herramienta de
    # coloreado y de recorrido por alimentador. En una red unida son 96, y es
    # precisamente lo que permite seguir distinguiéndolos dentro de la misma grid.
    lineas_ordenadas = sorted(model.lines, key=lambda x: x.section_id)
    for nombre_fuente, nodo_fuente, fid_fuente in fuentes:
        if nodo_fuente not in node_fids:
            continue
        source_cubic_fid = reg.new()
        rows['StaCubic'].append(_make_row(
            schema, 'StaCubic', FID=source_cubic_fid, OP='C',
            loc_name=_loc_name(f'Cub_Source_{nombre_fuente}'),
            fold_id=node_fids[nodo_fuente], obj_bus=0, obj_id=fid_fuente,
            it2p1=0, it2p2=1, it2p3=2,
        ))
        if barras_set and nombre_fuente not in sin_set:
            continue        # la barra de SET: sus ElmFeeder van en sus cabeceras, abajo
        # DIgSILENT ElmFeeder (NA295): colour/feeder tool anchored on a root StaCubic.
        # Prefer the first outgoing line cubicle at the SOURCE bus; else ElmXnet cubic.
        feeder_cubic_fid = source_cubic_fid
        for line in lineas_ordenadas:
            if line.from_node == nodo_fuente:
                feeder_cubic_fid = line_cubic_fids[(line.section_id, 0)]
                break
            if line.to_node == nodo_fuente:
                feeder_cubic_fid = line_cubic_fids[(line.section_id, 1)]
                break
        rows['ElmFeeder'].append(_make_row(
            schema, 'ElmFeeder', FID=reg.new(), OP='C',
            loc_name=_loc_name(nombre_fuente),
            obj_id=feeder_cubic_fid,
            iorient=0, i_scale=0, Sset=0, icolor=REF_FEEDER_ICOLOR, outserv=0,
        ))

    # 022:RF-14: con la estructura, el ElmFeeder de cada alimentador en el cubículo de su
    # interruptor de cabecera del lado de la barra de SET, hacia el alimentador: la barra
    # es de todos, y medir en su red externa sumaría todos sus alimentadores.
    for cab in sorted(getattr(combinado, 'cabeceras', None) or [], key=lambda c: c.feeder) if barras_set else []:
        cub = coupler_cubic_fids.get((cab.coupler, 0))
        if cub is None:
            continue
        rows['ElmFeeder'].append(_make_row(
            schema, 'ElmFeeder', FID=reg.new(), OP='C', loc_name=_loc_name(cab.feeder),
            obj_id=cub, iorient=0, i_scale=0, Sset=0, icolor=REF_FEEDER_ICOLOR, outserv=0,
        ))

    switch_fids: dict[tuple[str, str, str], str] = {}
    for device in sorted(model.devices, key=lambda d: (d.section_id, d.terminal_side, d.kind, d.eq_number, d.eq_id)):
        fid = reg.new()
        key = (device.section_id, device.kind, device.eq_number)
        switch_fids[key] = fid
        rows['StaSwitch'].append(_make_row(
            schema, 'StaSwitch', FID=fid, OP='C', loc_name=_loc_name(device.eq_number or device.eq_id or device.kind),
            fold_id=line_cubic_fids[(device.section_id, device.terminal_side)],
            on_off=device.on_off, typ_id='', aUsage=USO_POR_CLASE.get(device.kind, 'cbk'),
            chr_name=_chr_name(device.eq_number or device.eq_id),
        ))

    graphic_fids: dict[str, str] = {}
    visible_nodes: set[str] = set()
    diagram_sheet: DiagramSheet | None = None
    # Valores de cada IntGrf e IntGrfcon, en el orden en que se escriben: se llevan al origen
    # de su diagrama al final (022:RF-65).
    graficos: list[dict[str, object]] = []
    conectores: list[dict[str, object]] = []
    if geography is not None:
        # Build the adjacency index and the drawn-section set once for the whole
        # graphic layer; every helper below reuses them.
        neighbors = line_neighbors(model)
        drawn_line_sections = diagram_line_sections(model, neighbors=neighbors)
        visible_nodes = visible_pointterm_nodes(model, neighbors=neighbors, drawn=drawn_line_sections)
        formato = getattr(model, 'diagram_sheet', None)
        map_point, diagram_sheet = _diagram_mapper(
            geography, visible_nodes, formato=formato,
            units_per_meter=getattr(model, 'diagram_units_per_meter', None))
        node_xy = {node_id: map_point(point) for node_id, point in geography.nodes.items()}
        # Cada mitad de una línea lleva, como mucho, su trazado entero y el centro.
        schema = schema.con_puntos_por_conector(min(
            PUNTOS_POR_CONECTOR_PF,
            max((len(g.path) + 2 for g in geography.lines.values()), default=4)))
        layout = _diagram_symbol_layout(geography, model, map_point, sheet=diagram_sheet)

        # Visible PointTerm only (electrical ElmTerm always exist).
        for node_id in sorted(visible_nodes):
            # La barra propia de una SED es el triángulo: sin punto aparte (021:RF-12).
            if node_id not in node_xy or node_id in sed_de_barra:
                continue
            fid = reg.new(); graphic_fids[f'node:{node_id}'] = fid
            x, y = node_xy[node_id]
            graficos.append(dict(
                FID=fid, OP='C', loc_name=_loc_name(f'G_{node_id}'),
                fold_id=diag_of(node_id), iCol=1, iVis=1, iLevel=1,
                rCenterX=x, rCenterY=y, sSymNam='PointTerm', pDataObj=node_fids[node_id],
                iRot=0, rSizeX=layout.tam('PointTerm'), rSizeY=layout.tam('PointTerm'),
            ))

        # Skip micro service-stub d_lin (≤1 m tip→primary). Electrical ElmLne remains;
        # SED/load symbols already snap to the primary via diagram_anchor_node.
        # One d_lin per ElmLne (NA295). Underground style = inAir=0 in DIgSILENT.
        # True doble circuito (2 SECTION same From↔To) → slight perpendicular offset.
        # drawn_line_sections was already computed above with the shared index.
        circuit_offsets = parallel_circuit_graphic_offsets(
            model, offset_du=layout.parallel_offset,
        )

        for line in sorted(model.lines, key=lambda x: x.section_id):
            if line.section_id not in drawn_line_sections:
                continue
            gline = geography.lines[line.section_id]
            xy_path = [map_point(point) for point in gline.path]
            if line.from_node in node_xy:
                xy_path[0] = node_xy[line.from_node]
            if line.to_node in node_xy:
                xy_path[-1] = node_xy[line.to_node]
            rail_offset = circuit_offsets.get(line.section_id, 0.0)
            if rail_offset:
                left, right = ug_parallel_rail_paths(xy_path, offset=abs(rail_offset))
                xy_path = left if rail_offset > 0 else right
                # Keep terminals on the shared buses so both circuits meet at PointTerms.
                xy_path[0] = node_xy[line.from_node]
                xy_path[-1] = node_xy[line.to_node]
            if len(xy_path) < 2:
                continue
            if len(xy_path) == 2:
                center = ((xy_path[0][0] + xy_path[1][0]) / 2, (xy_path[0][1] + xy_path[1][1]) / 2)
                augmented = [xy_path[0], center, xy_path[1]]
            else:
                augmented = list(xy_path)
                mid = len(augmented) // 2
                center = augmented[mid]
            fid = reg.new()
            graphic_fids[f'line:{line.section_id}'] = fid
            irot = _line_irot(augmented)
            graficos.append(dict(
                FID=fid, OP='C',
                loc_name=_loc_name(f'G_{line.section_id}'),
                fold_id=diag_of(line.from_node), iCol=1, iVis=1, iLevel=1,
                rCenterX=center[0], rCenterY=center[1], sSymNam='d_lin',
                pDataObj=line_fids[line.section_id],
                iRot=irot, rSizeX=layout.tam('d_lin'), rSizeY=layout.tam('d_lin'),
            ))
            mid = len(augmented) // 2
            left = list(reversed(augmented[:mid + 1]))
            right = list(augmented[mid:])
            left[0] = center
            left[-1] = node_xy[line.from_node]
            right[0] = center
            right[-1] = node_xy[line.to_node]
            for con_nr, con_points in ((0, left), (1, right)):
                con_fid = reg.new()
                conectores.append(dict(
                    FID=con_fid, OP='C',
                    loc_name=_loc_name(f'GCO_{con_nr + 1}_{line.section_id}'),
                    fold_id=fid, iDatConNr=con_nr, **_connector_values(con_points),
                ))

        # Interruptores sin tramo: símbolo d_couple entre sus dos barras, a escala real.
        for acoplador, coup_fid in coupler_rows:
            a = node_xy.get(acoplador.node_a)
            b = node_xy.get(acoplador.node_b)
            if a is None or b is None:
                continue
            center = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            fid = reg.new()
            graphic_fids[f'coupler:{acoplador.section_id}:{acoplador.name}'] = fid
            graficos.append(dict(
                FID=fid, OP='C',
                loc_name=_loc_name(f'G_{acoplador.name}'),
                fold_id=diag_fids.get(red_del_par(acoplador.node_a, acoplador.node_b), diagram_fid),
                iCol=1, iVis=1, iLevel=1,
                rCenterX=center[0], rCenterY=center[1], sSymNam='d_couple',
                pDataObj=coup_fid, iRot=_line_irot([a, center, b]),
                rSizeX=layout.tam('d_couple'), rSizeY=layout.tam('d_couple'),
            ))
            for con_nr, extremo in ((0, a), (1, b)):
                conectores.append(dict(
                    FID=reg.new(), OP='C',
                    loc_name=_loc_name(f'GCO_{con_nr + 1}_{acoplador.name}'),
                    fold_id=fid, iDatConNr=con_nr,
                    **_connector_values([center, extremo]),
                ))

        # Enlaces entre alimentadores: sus dos barras son copias del mismo nodo de la
        # base, en el mismo punto. El símbolo se aparta un poco para que se vea.
        for enlace, coup_fid in tie_rows:
            a = node_xy.get(enlace.node_a)
            b = node_xy.get(enlace.node_b)
            if a is None or b is None:
                continue
            center = (a[0] + layout.source_offset / 2, a[1] + layout.source_offset / 2)
            fid = reg.new()
            graphic_fids[f'tie:{enlace.name}'] = fid
            graficos.append(dict(
                FID=fid, OP='C', loc_name=_loc_name(f'G_{enlace.name}'),
                fold_id=diag_fids.get(red_del_par(enlace.node_a, enlace.node_b), diagram_fid),
                iCol=1, iVis=1, iLevel=1,
                rCenterX=center[0], rCenterY=center[1], sSymNam='d_couple',
                pDataObj=coup_fid, iRot=0,
                rSizeX=layout.tam('d_couple'), rSizeY=layout.tam('d_couple'),
            ))
            for con_nr, extremo in ((0, a), (1, b)):
                conectores.append(dict(
                    FID=reg.new(), OP='C',
                    loc_name=_loc_name(f'GCO_{con_nr + 1}_{enlace.name}'),
                    fold_id=fid, iDatConNr=con_nr,
                    **_connector_values([center, extremo]),
                ))

        # Free loads only (no SED): d_load on the sheet. SED-backed loads are
        # modules inside SecSubProd — matching NA295, they get no IntGrf.
        free_load_keys = [key for key in load_keys if key not in nested_load_keys]
        loads_by_anchor: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for key in free_load_keys:
            load = loads_by_key[key]
            loads_by_anchor[diagram_anchor_node(model, load.node_id, neighbors=neighbors)].append(key)
        for anchor_id, keys in loads_by_anchor.items():
            node_x, node_y = node_xy[anchor_id]
            offsets = _radial_offsets(len(keys), radius=layout.load_radius)
            for key, (dx, dy) in zip(keys, offsets):
                load = loads_by_key[key]
                x, y = node_x + dx, node_y + dy
                fid = reg.new(); graphic_fids[f'load:{key[0]}:{key[1]}'] = fid
                graficos.append(dict(
                    FID=fid, OP='C', loc_name=_loc_name(f'G_{load.display_name or load.device_number}'),
                    fold_id=diag_of(anchor_id), iCol=1, iVis=1, iLevel=1,
                    rCenterX=x, rCenterY=y, sSymNam='d_load', pDataObj=load_fids[key],
                    iRot=int(round(math.degrees(math.atan2(dy, dx)))) % 360,
                    rSizeX=layout.tam('d_load'), rSizeY=layout.tam('d_load'),
                ))
                con_fid = reg.new()
                conectores.append(dict(
                    FID=con_fid, OP='C',
                    loc_name=_loc_name(f'GCO_{load.device_number}'), fold_id=fid,
                    iDatConNr=0, **_connector_values([(x, y), (node_x, node_y)]),
                ))

        # SEDs → SecSubProd triangle (no IntGrfcon; nested ElmLod is the module).
        seds_by_anchor: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for key in sed_keys:
            sed = seds_by_key[key]
            seds_by_anchor[diagram_anchor_node(model, sed.node_id, neighbors=neighbors)].append(key)
        for anchor_id, keys in seds_by_anchor.items():
            node_x, node_y = node_xy[anchor_id]
            # Single SED sits on the bus; several share a small ring.
            radius = 0.0 if len(keys) == 1 else layout.sed_radius
            offsets = _radial_offsets(len(keys), radius=radius) if radius else [(0.0, 0.0)] * len(keys)
            for key, (dx, dy) in zip(keys, offsets):
                sed = seds_by_key[key]
                x, y = node_x + dx, node_y + dy
                fid = reg.new(); graphic_fids[f'sed:{key[0]}:{key[1]}'] = fid
                graficos.append(dict(
                    FID=fid, OP='C', loc_name=_loc_name(f'gnoT {sed.loc_name}'),
                    fold_id=diag_of(anchor_id), iCol=1, iVis=1, iLevel=1,
                    rCenterX=x, rCenterY=y, sSymNam='SecSubProd', pDataObj=sed_fids[key],
                    iRot=0, rSizeX=layout.sed_size, rSizeY=layout.sed_size,
                ))

        # Una red externa dibujada por fuente: en una red unida, una por alimentador.
        for indice, (nombre_fuente, nodo_fuente, fid_fuente) in enumerate(fuentes):
            if nodo_fuente not in node_xy:
                continue
            src_x, src_y = node_xy[nodo_fuente]
            sx, sy = src_x - layout.source_offset, src_y + layout.source_offset
            src_graph_fid = reg.new()
            graphic_fids['source' if indice == 0 else f'source:{nombre_fuente}'] = src_graph_fid
            graficos.append(dict(
                FID=src_graph_fid, OP='C', loc_name=_loc_name(f'G_Source_{nombre_fuente}'),
                fold_id=diag_of(nodo_fuente), iCol=1, iVis=1, iLevel=1,
                rCenterX=sx, rCenterY=sy, sSymNam='d_net', pDataObj=fid_fuente,
                iRot=0, rSizeX=layout.tam('d_net'), rSizeY=layout.tam('d_net'),
            ))
            src_con_fid = reg.new()
            conectores.append(dict(
                FID=src_con_fid, OP='C', loc_name=_loc_name(f'GCO_Source_{nombre_fuente}'),
                fold_id=src_graph_fid, iDatConNr=0, **_connector_values([(sx, sy), (src_x, src_y)]),
            ))

        if not diagram_sheet.formato:
            diagram_sheet = _al_origen_de_cada_diagrama(graficos, conectores, diagram_sheet,
                                                        diagram_fid)
        rows['IntGrf'].extend(_make_row(schema, 'IntGrf', **v) for v in graficos)
        rows['IntGrfcon'].extend(_make_row(schema, 'IntGrfcon', **v) for v in conectores)

    # 115:RF-6: la marca de lo que crea el conversor, con un FID pedido al final para no renumerar nada.
    rows['General'].append(_make_row(schema, 'General', FID=reg.new(), Descr='Source', Val=MARCA_DEL_CONVERSOR))
    preamble = [
        '*' * 80,
        '*',
        f'* {_ORIGEN_DGS.get(getattr(model, "fuente", "txt"), _ORIGEN_DGS["txt"])} to DIgSILENT DGS converter',
        f'* Compatibility profile: {schema.profile}',
        f'* Project: {model.name}',
        '* Reference DGS runtime dependency: NONE',
        '*',
        '*' * 80,
        '',
    ]
    output = list(preamble)
    used_tables = {
        'General', 'ElmNet', 'ElmTerm', 'TypLne', 'ElmLne', 'ElmLod', 'ElmXnet',
        'StaCubic', 'StaSwitch', 'ElmFeeder',
    }
    if complete_capacitors:
        used_tables.add('ElmShnt')
    if rows['ElmVoltreg']:
        used_tables |= {'ElmVoltreg', 'TypVoltreg'}
    if sed_keys:
        used_tables |= {'ElmSubstat', 'ElmTr2', 'TypTr2', 'ElmCoup'}
    if rows['ElmZone']:
        used_tables.add('ElmZone')                                   # 022:RF-15
    if rows['ElmSubstat']:
        used_tables.add('ElmSubstat')                                # 022:RF-9
    if rows['ElmCoup']:
        # Los enlaces entre alimentadores también son ElmCoup, y pueden existir en una
        # red sin ninguna SED. Atar la tabla solo a las SED los dejaba fuera del
        # fichero sin ningún aviso: las filas se construían y no se escribían.
        used_tables.add('ElmCoup')
    if geography is not None:
        used_tables |= {'IntGrf', 'IntGrfcon', 'IntGrfnet'}
    if rows['Matrix']:
        used_tables.add('Matrix')
    for table in schema.table_order:
        if table not in used_tables:
            continue
        output.append(schema.header(table))
        output.extend(rows[table])
        output.extend(['', ''])
    # DIgSILENT lee el DGS con la página de códigos ANSI (cp1252): en UTF-8, «SET 86 Señor de
    # Luren» llegaba como «SeÃ±or» (una distribuidora real por SET, 2026-10-18). Con nombres ASCII el
    # fichero es el mismo byte a byte.
    path.write_text('\n'.join(output), encoding=DGS_ENCODING, errors='replace')

    return DgsManifest(
        network_fid=network_fid,
        type_fids=type_fids,
        node_fids=node_fids,
        line_fids=line_fids,
        load_fids=load_fids,
        source_fid=source_fid,
        source_cubic_fid=source_cubic_fid,
        line_cubic_fids=line_cubic_fids,
        switch_fids=switch_fids,
        shunt_fids=shunt_fids,
        capacitor_banks=tuple(capacitor_banks),
        capacitor_issues=tuple(capacitor_issues),
        source_fids=source_fids,
        diagram_fid=diagram_fid,
        graphic_fids=graphic_fids,
        sed_fids=sed_fids,
        visible_pointterm_nodes=tuple(sorted(visible_nodes)),
        diagram_sheet=diagram_sheet,
        diagram_grid_mm=layout.grid if geography is not None else 0.0,
    )

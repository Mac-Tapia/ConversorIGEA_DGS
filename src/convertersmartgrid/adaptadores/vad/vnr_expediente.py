"""El estudio VNR con el expediente VNR-GIS completo (spec 108, RF-71 a RF-74, RF-76 y RF-77).

Orden del usuario del 2026-12-06: «el estudio de VNR se debe hacer con las redes de VNR-GIS … con el expediente
completo». Cada elemento sale de su tabla del expediente (``connectors/expediente_vnr``), con su código VNR, su cantidad
y su unidad, y su traza a la tabla y a la fila del ``.bak``: la red MT y BT con sus neutros y su alumbrado, las SED, las
estructuras, los equipos, el alumbrado público y los suministros. Nada se toma del modelo que se arma para DIgSILENT.

El contrato que consume el VAD (tarjeta «vad», 2026-12-06) es :func:`inventario` → :class:`InventarioExpediente`, con
:meth:`InventarioExpediente.por_sistema`, y :func:`vnr_del_expediente` → ``EstudioVnr`` (el VNR con el SICODI).

Los códigos se reconocen con la base de parámetros del propio expediente (``admCodigosNorma``, con su subcomponente),
además del Anexo 2: así un código que el Anexo 2 describe sin material y sección que adaptar (el neutro subterráneo
N203506 del espacio de prueba) se valoriza con su código y se conserva; un código que no está en ninguno de los dos es
un hueco con su tabla y sus filas. La franja costera del ambiente corrosivo (art. 22.1) es un dato de la empresa: se lee
del perfil (``vnr.franja_costera``), nunca se supone.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from ...aplicacion.vad.vnr_guia import (EQUIPO_POR_PREFIJO, SIN_CODIGO, ItemMetrado, VnrGuiaError, adaptar_equipo,
                                        codigo_de_equipo, es_corrosivo)
from ...dominio.registro_normativo import RegistroNormativo
from ..entrada.vnr.reglas_tramo import ESTADOS_VNR
from .vnr_estudio import POSTES, EstudioVnr, estudio_vnr

#: Dónde deja la carga el inventario del expediente para los módulos (estudio VNR, VAD).
EXPEDIENTE_VNR = Path('derivados') / 'vnr' / 'expediente.json'
ESQUEMA = 'expediente_vnr_v1'

#: Componentes de VNR-GIS (``cfgComponente``, iguales para toda concesionaria) en los que se busca el código de cada
#: elemento, y la palabra de la descripción del subcomponente que lo distingue dentro de su componente.
COMPONENTES: dict[str, tuple[set[str], tuple[str, ...], tuple[str, ...]]] = {
    #  elemento: (componentes, debe decir alguna de, no debe decir ninguna de)
    'tramo_mt': ({'101', '102'}, (), ('NEUTRO',)),
    'neutro_mt': ({'101', '102'}, ('NEUTRO',), ()),
    'estructura_mt': ({'104'}, (), ()),
    'equipo_mt': ({'103', '105'}, (), ()),
    'sed': ({'201', '202'}, (), ()),
    'tramo_bt': ({'301', '302'}, ('SERVICIO PARTICULAR',), ('NEUTRO', 'ESTRUCTURA', 'ALUMBRADO')),
    'neutro_bt': ({'301', '302'}, ('NEUTRO',), ()),
    'alumbrado_bt': ({'301', '302'}, ('ALUMBRADO',), ('EQUIPOS', 'ESTRUCTURAS')),
    'estructura_bt': ({'301', '302'}, ('ESTRUCTURAS',), ()),
    'luminaria': ({'301', '302'}, ('EQUIPOS DE ALUMBRADO',), ()),
    'control_ap': ({'301', '302'}, ('CONTROL',), ()),
    'suministro': ({'501'}, (), ()),
}
SUBTERRANEOS = {'102', '302'}


@dataclass(frozen=True)
class ElementoVnr:
    """Un elemento del expediente: su sistema eléctrico, qué es, su código VNR, su tensión (letra de la Tabla 9 del
    Anexo 3), su cantidad y unidad, y su traza (tabla y fila del ``.bak``)."""

    sistema: str
    elemento: str
    codigo: str
    tension: str
    cantidad: float
    unidad: str
    tabla: str
    fila: str
    estado: str = ''
    salida_mt: str = ''
    sed: str = ''
    subterraneo: bool | None = None
    subcomponente: str = ''
    x: float | None = None
    y: float | None = None
    geometria: tuple = ()
    datos: dict = field(default_factory=dict, hash=False, compare=False)


@dataclass
class InventarioExpediente:
    huella: str
    via: str
    elementos: tuple[ElementoVnr, ...]
    huecos: list[str] = field(default_factory=list)
    tablas: dict[str, str] = field(default_factory=dict)
    no_leidas: dict[str, list[str]] = field(default_factory=dict)
    tablas_red: dict[str, int] = field(default_factory=dict)
    tablas_param: dict[str, int] = field(default_factory=dict)
    #: código VNR → filas de ``admCodigosNorma`` ({subcomponente, secundario, descripcion}).
    codigos: dict[str, list[dict]] = field(default_factory=dict)
    subcomponentes: dict[str, dict] = field(default_factory=dict)
    sistemas: dict[str, dict] = field(default_factory=dict)
    #: subcomponente → cantidad del metrado que consolidó el propio VNR-GIS (``vnrMetradoPreIE``), para cotejar.
    metrado_vnrgis: dict[str, float] = field(default_factory=dict)
    #: estado VNR → filas que no se valorizan (proyectadas o retiradas).
    excluidos: dict[str, int] = field(default_factory=dict)
    huella_bak: str = ''

    def por_sistema(self) -> dict[str, dict[str, list[dict]]]:
        """108:RF-76: sistema → elemento → [{codigo, tension, unidad, cantidad, filas, tabla}] (cantidad sumada; filas,
        cuántas filas del ``.bak`` la forman)."""
        suma: dict[tuple, list] = {}
        for e in self.elementos:
            k = (e.sistema, e.elemento, e.codigo, e.tension, e.unidad, e.tabla)
            v = suma.setdefault(k, [0.0, 0])
            v[0] += e.cantidad
            v[1] += 1
        salida: dict[str, dict[str, list[dict]]] = {}
        for (s, el, c, t, u, tabla), (cant, n) in sorted(suma.items()):
            salida.setdefault(s, {}).setdefault(el, []).append(
                {'codigo': c, 'tension': t, 'unidad': u, 'cantidad': round(cant, 6), 'filas': n, 'tabla': tabla})
        return salida

    def sectores(self) -> list[str]:
        return sorted({str(d.get('sector') or '') for d in self.sistemas.values() if d.get('sector')})


def _s(fila: Mapping, campo: str) -> str:
    v = fila.get(campo)
    return '' if v is None else str(v).strip()


def _f(fila: Mapping, campo: str) -> float | None:
    v = fila.get(campo)
    try:
        return None if v is None or v == '' else float(v)
    except (TypeError, ValueError):
        return None


def _valorizable(estado: str) -> bool:
    """Arts. 9.5 y 18: se valoriza lo construido (E, M, N); lo proyectado o retirado no. Sin estado, cuenta."""
    return not estado or ESTADOS_VNR.get(estado.upper()) == 'in_service'


#: 108:RF-79: la ``Propiedad`` de lo que no es de la distribuidora. Expediente real de la empresa de prueba (2026-12-07):
#: sin los tramos «T» el conversor y ``vnrMetradoPreIE`` dan lo mismo en 1101 (2 703,1 km), 1201, 1301 a 1304, 1401,
#: 2101 a 2501 y la red BT; con ellos, 1101 salía un 45,6 % por encima.
PROPIEDAD_DE_TERCEROS = 'T'


def _de_terceros(fila: Mapping) -> bool:
    return _s(fila, 'Propiedad').upper() == PROPIEDAD_DE_TERCEROS


def _largo(puntos) -> float:
    return sum(math.dist(a, b) for a, b in zip(puntos, puntos[1:]))


def inventario(exp) -> InventarioExpediente:
    """108:RF-71, RF-76: el inventario completo del expediente (``ExpedienteVnr``), por elemento y con su traza."""
    f, t = exp.filas, exp.tablas
    huecos: list[str] = []
    sis_de_salida = {_s(r, 'CodSalidaMT'): _s(r, 'CodSisElectrico') for r in f.get('salida_mt', [])}
    seds = {_s(r, 'CodSed'): r for r in f.get('sed', [])}
    sed_de_sbt = {_s(r, 'CodSalidaBT'): _s(r, 'CodSed') for r in f.get('salida_bt', [])}
    ten_de_sbt = {_s(r, 'CodSalidaBT'): _s(r, 'CodTenNomi3') for r in f.get('salida_bt', [])}
    tmt = {_s(r, 'CodTramoMT'): r for r in f.get('tramo_mt', [])}
    tbt = {_s(r, 'CodTramoBT'): r for r in f.get('tramo_bt', [])}
    vertices: dict[str, dict[str, list]] = {'vertice_mt': defaultdict(list), 'vertice_bt': defaultdict(list)}
    for concepto, clave in (('vertice_mt', 'CodTramoMT'), ('vertice_bt', 'CodTramoBT')):
        for v in f.get(concepto, []):
            x, y = _f(v, 'UTMEste'), _f(v, 'UTMNorte')
            if x is not None and y is not None:
                vertices[concepto][_s(v, clave)].append((_f(v, 'SecVertice') or 0.0, x, y))
    geo = {c: {k: tuple((x, y) for _, x, y in sorted(p)) for k, p in d.items()} for c, d in vertices.items()}

    def salida_de_sed(sed: str) -> str:
        return _s(seds.get(sed, {}), 'CodSalidaMT')

    def salida_de_sbt(sbt: str) -> str:
        return salida_de_sed(sed_de_sbt.get(sbt, ''))

    elementos: list[ElementoVnr] = []
    excluidos: Counter = Counter()
    sin_sistema: Counter = Counter()
    sin_largo: Counter = Counter()

    def agregar(elemento, codigo, tension, cantidad, unidad, concepto, fila, estado, salida='', sed='', sub=None,
                x=None, y=None, geometria=(), datos=None, terceros=False):
        if not _valorizable(estado):
            excluidos[estado.upper()] += 1
            return
        if terceros:                                                              # 108:RF-79
            excluidos[f'propiedad {PROPIEDAD_DE_TERCEROS}'] += 1
            return
        sistema = sis_de_salida.get(salida, '')
        if not sistema:
            sin_sistema[t.get(concepto, concepto)] += 1
        elementos.append(ElementoVnr(sistema, elemento, codigo, tension, float(cantidad), unidad,
                                     t.get(concepto, concepto), fila, estado, salida, sed, sub, '', x, y,
                                     geometria, datos or {}))

    for cod, r in tmt.items():
        g = geo['vertice_mt'].get(cod, ())
        largo = _f(r, 'Longitud')
        largo = largo if largo is not None else (_largo(g) if len(g) >= 2 else None)
        if largo is None:
            sin_largo[t.get('tramo_mt', 'tramo_mt')] += 1
            continue
        sub = _s(r, 'CodTipoRed').upper() == 'S'
        salida, estado, ten = _s(r, 'CodSalidaMT'), _s(r, 'EstadoVnr'), _s(r, 'CodTenNomi')
        agregar('tramo_mt', _s(r, 'CodNorma'), ten, largo / 1000.0, 'km', 'tramo_mt', cod, estado, salida, '', sub,
                geometria=g, terceros=_de_terceros(r))
        if _s(r, 'CodNormaNeutro'):
            agregar('neutro_mt', _s(r, 'CodNormaNeutro'), ten, largo / 1000.0, 'km', 'tramo_mt', cod, estado, salida,
                    '', sub, terceros=_de_terceros(r))
    for cod, r in tbt.items():
        g = geo['vertice_bt'].get(cod, ())
        largo = _f(r, 'Longitud')
        largo = largo if largo is not None else (_largo(g) if len(g) >= 2 else None)
        if largo is None:
            sin_largo[t.get('tramo_bt', 'tramo_bt')] += 1
            continue
        sbt = _s(r, 'CodSalidaBT')
        sub = _s(r, 'CodTipoRed').upper() == 'S'
        sed, estado, ten = sed_de_sbt.get(sbt, ''), _s(r, 'EstadoVnr'), ten_de_sbt.get(sbt, '')
        salida = salida_de_sed(sed)
        agregar('tramo_bt', _s(r, 'CodNormaFase'), ten, largo / 1000.0, 'km', 'tramo_bt', cod, estado, salida, sed,
                sub, geometria=g, terceros=_de_terceros(r))
        for campo, elemento in (('CodNormaNeutro', 'neutro_bt'), ('CodNormaAP', 'alumbrado_bt')):
            if _s(r, campo):
                agregar(elemento, _s(r, campo), ten, largo / 1000.0, 'km', 'tramo_bt', cod, estado, salida, sed, sub,
                        terceros=_de_terceros(r))
    for cod, r in seds.items():
        agregar('sed', _s(r, 'CodNorma'), _s(r, 'CodTenNomi1'), 1, 'unidad', 'sed', cod, _s(r, 'EstadoVnr'),
                _s(r, 'CodSalidaMT'), cod, None, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'tension_bt': _s(r, 'CodTenNomi2'), 'kva': _f(r, 'PotInstalada'),
                       'md_kw': _f(r, 'MaxDemTotal')}, terceros=_de_terceros(r))
    for r in f.get('estructura', []):
        mt, bt = _s(r, 'CodTramoMT'), _s(r, 'CodTramoBT')
        if mt:
            tramo = tmt.get(mt, {})
            salida, sed, ten, nivel = _s(tramo, 'CodSalidaMT'), '', _s(tramo, 'CodTenNomi'), 'MT'
        else:
            tramo = tbt.get(bt, {})
            sbt = _s(tramo, 'CodSalidaBT')
            sed = sed_de_sbt.get(sbt, '')
            salida, ten, nivel = salida_de_sed(sed), ten_de_sbt.get(sbt, ''), 'BT'
        agregar('estructura', _s(r, 'CodNorma'), ten, 1, 'unidad', 'estructura', _s(r, 'CodEstructura'),
                _s(r, 'EstadoVnr'), salida, sed, None, _f(r, 'UTMEste'), _f(r, 'UTMNorte'),
                datos={'nivel': nivel, 'material': _s(r, 'CodMaterial')}, terceros=_de_terceros(r))
    for r in f.get('equipo_mt', []):
        tramo_cod, sed = _s(r, 'CodTramoMT'), _s(r, 'CodSed')
        tramo = tmt.get(tramo_cod)
        if tramo is not None:
            salida, ten, sub = _s(tramo, 'CodSalidaMT'), _s(tramo, 'CodTenNomi'), _s(tramo, 'CodTipoRed').upper() == 'S'
        else:
            salida, ten, sub = salida_de_sed(sed), _s(seds.get(sed, {}), 'CodTenNomi1'), False
        agregar('equipo_mt', _s(r, 'CodNorma'), ten, 1, 'unidad', 'equipo_mt', _s(r, 'CodEqp'), _s(r, 'EstadoVnr'),
                salida, sed, sub, datos={'prefijo': _s(r, 'CodTipoEquipoProteccion').upper()},
                terceros=_de_terceros(r))
    for r in f.get('luminaria', []):
        sbt = _s(tbt.get(_s(r, 'CodTramoBT'), {}), 'CodSalidaBT')
        agregar('luminaria', _s(r, 'CodNorma'), ten_de_sbt.get(sbt, ''), 1, 'unidad', 'luminaria',
                _s(r, 'CodLuminaria'), _s(r, 'EstadoVnr'), salida_de_sbt(sbt), sed_de_sbt.get(sbt, ''),
                terceros=_de_terceros(r))
    for r in f.get('control_ap', []):
        sbt = _s(r, 'CodSalidaBT')
        agregar('control_ap', _s(r, 'CodNorma'), ten_de_sbt.get(sbt, ''), 1, 'unidad', 'control_ap',
                _s(r, 'CodEqpControlAP'), _s(r, 'EstadoVnr'), salida_de_sbt(sbt), sed_de_sbt.get(sbt, ''),
                terceros=_de_terceros(r))
    # 108:RF-79: el suministro no se filtra por su Propiedad: en el expediente real las 276 235 filas son «T» y
    # vnrMetradoPreIE no trae su subcomponente con que cotejarlo.
    for r in f.get('suministro', []):
        sed = _s(r, 'CodSed')
        agregar('suministro', _s(r, 'CodNorma'), _s(seds.get(sed, {}), 'CodTenNomi2'), 1, 'unidad', 'suministro',
                _s(r, 'CodSuministro'), _s(r, 'EstadoVnr'), salida_de_sed(sed), sed)

    codigos: dict[str, list[dict]] = defaultdict(list)
    for r in f.get('codigo_norma', []):
        codigos[_s(r, 'CodNorma')].append({'subcomponente': _s(r, 'CodSubComponente'),
                                           'secundario': _s(r, 'CodSecundario'), 'descripcion': _s(r, 'Descripcion')})
    subcomponentes = {_s(r, 'CodSubComponente'): {'componente': _s(r, 'CodComponente'),
                                                  'descripcion': _s(r, 'Descripcion'), 'unidad': _s(r, 'UndMetrado')}
                      for r in f.get('subcomponente', [])}
    if not codigos:
        huecos.append('sin la base de parámetros del expediente (admCodigosNorma): los códigos se reconocen solo con '
                      'el Anexo 2; cargue el .bak de parámetros junto al de la red')
    for tabla, n in sorted(sin_sistema.items()):
        huecos.append(f'{n} filas de {tabla} sin sistema eléctrico: no cuelgan de una salida MT del expediente')
    for tabla, n in sorted(sin_largo.items()):
        huecos.append(f'{n} filas de {tabla} sin longitud ni vértices: no se metran')
    metrado: dict[str, float] = defaultdict(float)
    for r in f.get('metrado_vnrgis', []):
        if _valorizable(_s(r, 'EstadoVnr')):
            metrado[_s(r, 'CodSubComponente')] += _f(r, 'Cantidad') or 0.0
    sistemas = {_s(r, 'CodSisElectrico'): {'nombre': _s(r, 'Nombre'), 'sector': _s(r, 'CodSectorTipico')}
                for r in f.get('sistema', [])}
    inv = InventarioExpediente('', getattr(exp, 'via', ''), tuple(elementos), huecos, dict(t), exp.no_leidas(),
                               dict(exp.tablas_red), dict(exp.tablas_param), dict(codigos), subcomponentes, sistemas,
                               dict(metrado), dict(excluidos), getattr(exp, 'huella_bak', ''))
    inv.elementos = tuple(_con_subcomponente(e, inv) for e in inv.elementos)
    inv.huella = huella_de(inv)
    return inv


def _clave_componente(e: ElementoVnr) -> str:
    if e.elemento == 'estructura':
        return 'estructura_mt' if e.datos.get('nivel') == 'MT' else 'estructura_bt'
    return e.elemento


def subcomponente_de(inv: InventarioExpediente, e: ElementoVnr) -> str:
    """El subcomponente de VNR-GIS del código de ``e``, por su componente y por la descripción del subcomponente; vacío
    si la base de parámetros no lo trae para ese elemento."""
    comps, si, no = COMPONENTES[_clave_componente(e)]
    cand = []
    for c in inv.codigos.get(e.codigo, []):
        sc = inv.subcomponentes.get(c['subcomponente'], {})
        desc = sc.get('descripcion', '').upper()
        if sc.get('componente') not in comps:
            continue
        if si and not any(p in desc for p in si):
            continue
        if any(p in desc for p in no):
            continue
        cand.append((c['subcomponente'], sc.get('componente')))
    if e.subterraneo is not None and len({x for x, _ in cand}) > 1:
        cand = [x for x in cand if (x[1] in SUBTERRANEOS) == e.subterraneo] or cand
    return min(x for x, _ in cand) if cand else ''


def _con_subcomponente(e: ElementoVnr, inv: InventarioExpediente) -> ElementoVnr:
    sub = subcomponente_de(inv, e)
    if not sub:
        return e
    return ElementoVnr(e.sistema, e.elemento, e.codigo, e.tension, e.cantidad, e.unidad, e.tabla, e.fila, e.estado,
                       e.salida_mt, e.sed, e.subterraneo, sub, e.x, e.y, e.geometria, e.datos)


def huella_de(inv: InventarioExpediente) -> str:
    """La huella del inventario: de cada elemento, su traza, su código, su tensión y su cantidad."""
    h = hashlib.sha256()
    for e in sorted(inv.elementos, key=lambda e: (e.tabla, e.fila, e.elemento)):
        h.update(f'{e.tabla}|{e.fila}|{e.elemento}|{e.sistema}|{e.codigo}|{e.tension}|{e.cantidad:.6f}\n'
                 .encode('utf-8'))
    return h.hexdigest()


def cotejo_metrado(inv: InventarioExpediente) -> dict[str, dict]:
    """108:RF-73: lo que suma el conversor por subcomponente frente al metrado que consolidó VNR-GIS
    (``vnrMetradoPreIE``): la prueba de que se lee el expediente entero, sin repetir el cálculo de VNR-GIS."""
    nuestro: dict[str, float] = defaultdict(float)
    for e in inv.elementos:
        if e.subcomponente:
            nuestro[e.subcomponente] += e.cantidad
    salida = {}
    for sub in sorted(set(nuestro) | set(inv.metrado_vnrgis)):
        a, b = nuestro.get(sub, 0.0), inv.metrado_vnrgis.get(sub)
        salida[sub] = {'conversor': round(a, 6), 'vnrgis': None if b is None else round(b, 6),
                       'diferencia_pct': None if not b else round(100.0 * (a - b) / b, 3)}
    return salida


# ------------------------------------------------------------------------------------------- el estudio (RF-74)
def _kv(anexo2: Mapping, letra: str) -> float | None:
    texto = (anexo2.get('tensiones') or {}).get(letra)
    if not texto:
        return None
    valor = float(texto.split('/')[0].replace(',', '.').replace(' kV', '').replace(' V', ''))
    return valor / 1000.0 if texto.endswith(' V') else valor


def modelo_del_expediente(elementos: Iterable[ElementoVnr], anexo2: Mapping):
    """El modelo que recorre el estudio (``estudio_vnr``): los tramos MT y BT con su código y su geometría, y las SED
    con su punto, sus tensiones y su máxima demanda, todo del expediente."""
    from ..entrada.vnr.models import CanonicalModel, Load, LowVoltageSection, Node, Section, Transformer

    m = CanonicalModel()
    for e in elementos:
        if e.elemento == 'tramo_mt':
            m.sections.append(Section(e.fila, '', '', conductor_code=e.codigo + e.tension, nominal_kv=_kv(anexo2, e.tension),
                                      length_m=e.cantidad * 1000.0, geometry=[list(p) for p in e.geometria] or None,
                                      feeder_id=e.salida_mt, overhead=None if e.subterraneo is None else not e.subterraneo,
                                      source_layer=e.tabla, source_id=e.fila))
        elif e.elemento == 'tramo_bt':
            m.sections_bt.append(LowVoltageSection(e.fila, sed_id=e.sed, feeder_id=e.salida_mt,
                                                   conductor_code=e.codigo + e.tension, length_m=e.cantidad * 1000.0,
                                                   geometry=[list(p) for p in e.geometria] or None,
                                                   overhead=None if e.subterraneo is None else not e.subterraneo,
                                                   source_layer=e.tabla, source_id=e.fila))
        elif e.elemento == 'sed':
            nodo = f'SED:{e.fila}'
            m.nodes.append(Node(nodo, e.x, e.y, _kv(anexo2, e.tension), source_layer=e.tabla, source_id=e.fila))
            m.transformers.append(Transformer(e.fila, nodo, _kv(anexo2, e.tension),
                                              _kv(anexo2, e.datos.get('tension_bt') or ''), e.datos.get('kva'),
                                              source_layer=e.tabla, source_id=e.fila))
            if e.datos.get('md_kw'):
                m.loads.append(Load(e.fila, nodo, kw=float(e.datos['md_kw']), feeder_id=e.salida_mt,
                                    connected_kva=e.datos.get('kva'), source_layer=e.tabla, source_id=e.fila))
    return m


def _subfamilia(anexo2: Mapping, inv: InventarioExpediente, codigo: str, subcomponente: str) -> str:
    for c in anexo2.get('codigos', []):
        if c['codigo'] == codigo:
            return c['subcomponente'].split(' ', 1)[1] if ' ' in c['subcomponente'] else c['subcomponente']
    return inv.subcomponentes.get(subcomponente, {}).get('descripcion', '')


def _conocido(anexo2: Mapping, inv: InventarioExpediente, codigo: str) -> bool:
    return codigo in inv.codigos or any(c['codigo'] == codigo for c in anexo2.get('codigos', []))


def conservables(inv: InventarioExpediente, anexo2: Mapping) -> dict[str, dict]:
    """108:RF-72: los códigos de tramo que el expediente reconoce (en ``admCodigosNorma`` o en el Anexo 2): si el Anexo 2
    no da material y sección que adaptar, el tramo se conserva y se valoriza con su código, en vez de quedar sin VNR."""
    salida = {}
    for e in inv.elementos:
        if e.elemento in ('tramo_mt', 'tramo_bt') and e.codigo not in salida and _conocido(anexo2, inv, e.codigo):
            desc = next((c['descripcion'] for c in inv.codigos.get(e.codigo, [])), '')
            salida[e.codigo] = {'subfamilia': _subfamilia(anexo2, inv, e.codigo, e.subcomponente), 'descripcion': desc}
    return salida


def partidas_del_expediente(inv: InventarioExpediente, elementos: Iterable[ElementoVnr], anexo2: Mapping, sector: str,
                            registro: RegistroNormativo, huecos: list[str], fecha: str | None = None
                            ) -> list[ItemMetrado]:
    """108:RF-74: las partidas que el estudio no adapta por la red: neutros y alumbrado de los tramos, estructuras,
    equipos, luminarias, control del alumbrado y suministros, cada una con el código VNR de su fila. Los equipos con
    regla de adaptación (art. 29) se adaptan; sin regla para su sector o sin código adaptado en el Anexo 2, se conservan
    con su código (art. 23.6), como los tramos. Un código que ni el Anexo 2 ni ``admCodigosNorma`` tienen queda como
    hueco con su tabla y sus filas."""
    grupos: dict[tuple, list[ElementoVnr]] = defaultdict(list)
    for e in elementos:
        if e.elemento in ('tramo_mt', 'tramo_bt', 'sed'):
            continue
        aereo = not e.subterraneo
        sec = POSTES[sector] if aereo else 'X'
        grupos[(e.elemento, e.codigo, e.tension, sec, e.subcomponente, e.datos.get('prefijo', ''), bool(e.subterraneo),
                e.tabla)].append(e)
    items: list[ItemMetrado] = []
    for (elemento, codigo, tension, sec, sub, prefijo, subterraneo, tabla), lista in sorted(grupos.items()):
        cantidad = sum(e.cantidad for e in lista)
        nombre = f'{len(lista)} filas de {tabla} ({elemento})'
        if not codigo:
            huecos.append(f'{nombre} sin código VNR: no se valorizan')
            items.append(ItemMetrado(f'{SIN_CODIGO}{elemento}', cantidad, tension, sec, f'{nombre} sin código VNR'))
            continue
        if elemento == 'equipo_mt' and prefijo in EQUIPO_POR_PREFIJO:
            try:
                adaptado, _ = adaptar_equipo(EQUIPO_POR_PREFIJO[prefijo], subterraneo, sector, registro, fecha=fecha)
                cod_adapt, _ = codigo_de_equipo(anexo2, prefijo, _kv(anexo2, tension), adaptado)
                items.append(ItemMetrado(cod_adapt, cantidad, tension, sec, f'{nombre}: adaptado (art. 29)',
                                         _subfamilia(anexo2, inv, cod_adapt, '')))
                continue
            except VnrGuiaError as exc:
                motivo = f'{exc}; se conserva lo instalado con su código (art. 23.6)'
        else:
            motivo = 'se conserva con su código del expediente'
        if not _conocido(anexo2, inv, codigo):
            huecos.append(f'{nombre} con el código {codigo}: ni el Anexo 2 ni admCodigosNorma lo tienen; no se '
                          'valorizan')
            items.append(ItemMetrado(f'{SIN_CODIGO}{codigo}', cantidad, tension, sec, f'{nombre}: código {codigo} '
                                     'desconocido'))
            continue
        items.append(ItemMetrado(codigo, cantidad, tension, sec, f'{nombre}: {motivo}',
                                 _subfamilia(anexo2, inv, codigo, sub)))
    return items


def corrosivo_del_perfil(datos: Mapping | None, registro: RegistroNormativo, anexo6: Mapping, *,
                         fecha: str | None = None) -> Callable[[float, float], bool] | None:
    """108:RF-77: la función del ambiente corrosivo (art. 22.1) con la línea de costa que la empresa declara en su perfil
    (``vnr.franja_costera``: ``linea_costa`` en el CRS de trabajo, y ``departamento`` y ``provincia`` para la Tabla
    N.° 14 del Anexo 6). Sin ese dato, ``None``: el estudio lo dice como hueco y no supone ninguna costa."""
    franja = ((datos or {}).get('vnr') or {}).get('franja_costera') or {}
    linea = [tuple(map(float, p)) for p in franja.get('linea_costa') or []]
    if len(linea) < 2:
        return None
    dep, prov = str(franja.get('departamento') or ''), str(franja.get('provincia') or '')

    def distancia_km(x: float, y: float) -> float:
        mejor = math.inf
        for (ax, ay), (bx, by) in zip(linea, linea[1:]):
            dx, dy = bx - ax, by - ay
            largo2 = dx * dx + dy * dy
            u = 0.0 if largo2 == 0 else max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / largo2))
            mejor = min(mejor, math.hypot(x - ax - u * dx, y - ay - u * dy))
        return mejor / 1000.0

    return lambda x, y: es_corrosivo(distancia_km(x, y), registro, anexo6, departamento=dep, provincia=prov,
                                     fecha=fecha)


def vnr_del_expediente(inv: InventarioExpediente, *, sector: str, sector_sicodi: str, tabla_costos,
                       registro: RegistroNormativo, anexo2: Mapping, anexo6: Mapping,
                       corrosivo: Callable[[float, float], bool] | None = None, fecha: str | None = None,
                       sistemas: Iterable[str] | None = None) -> EstudioVnr:
    """108:RF-74, RF-76: el VNR con el SICODI (``tabla_costos``) de todo el expediente o de ``sistemas``: la red MT y BT
    y las SED adaptadas por la Guía, y las demás partidas del expediente con su código."""
    filtro = None if sistemas is None else set(sistemas)
    elegidos = [e for e in inv.elementos if filtro is None or e.sistema in filtro]
    huecos: list[str] = []
    adicionales = partidas_del_expediente(inv, elegidos, anexo2, sector, registro, huecos, fecha)
    estudio = estudio_vnr(modelo_del_expediente(elegidos, anexo2), sector=sector, sector_sicodi=sector_sicodi,
                          tabla_costos=tabla_costos, registro=registro, anexo2=anexo2, anexo6=anexo6,
                          corrosivo=corrosivo, fecha=fecha, conservar=conservables(inv, anexo2),
                          adicionales=adicionales)
    estudio.huecos[:0] = [*inv.huecos, *huecos]
    for it in adicionales:
        estudio.partidas[f'{it.origen.split(":")[0]} {it.codigo}/{it.tension}'] = it
    return estudio


# ------------------------------------------------------------------------------------------- en el espacio
def a_dict(inv: InventarioExpediente) -> dict:
    campos = ('sistema', 'elemento', 'codigo', 'tension', 'cantidad', 'unidad', 'tabla', 'fila', 'estado', 'salida_mt',
              'sed', 'subterraneo', 'subcomponente', 'x', 'y', 'geometria', 'datos')
    return {'esquema': ESQUEMA, 'huella': inv.huella, 'via': inv.via, 'huella_bak': inv.huella_bak,
            'huecos': inv.huecos, 'tablas': inv.tablas, 'no_leidas': inv.no_leidas, 'tablas_red': inv.tablas_red,
            'tablas_param': inv.tablas_param, 'codigos': inv.codigos, 'subcomponentes': inv.subcomponentes,
            'sistemas': inv.sistemas, 'metrado_vnrgis': inv.metrado_vnrgis, 'excluidos': inv.excluidos,
            'campos': list(campos),
            'elementos': [[getattr(e, c) if c != 'geometria' else [list(p) for p in e.geometria] for c in campos]
                          for e in inv.elementos]}


def de_dict(d: Mapping) -> InventarioExpediente:
    if d.get('esquema') != ESQUEMA:
        raise ValueError(f'el inventario del expediente no es {ESQUEMA}')
    campos = d['campos']
    elementos = []
    for fila in d['elementos']:
        v = dict(zip(campos, fila))
        v['geometria'] = tuple(tuple(p) for p in v.get('geometria') or ())
        elementos.append(ElementoVnr(**v))
    return InventarioExpediente(d['huella'], d.get('via', ''), tuple(elementos), list(d.get('huecos') or []),
                                d.get('tablas') or {}, d.get('no_leidas') or {}, d.get('tablas_red') or {},
                                d.get('tablas_param') or {}, d.get('codigos') or {}, d.get('subcomponentes') or {},
                                d.get('sistemas') or {}, d.get('metrado_vnrgis') or {}, d.get('excluidos') or {},
                                d.get('huella_bak', ''))


def guardar_en_espacio(raiz: Path | str, inv: InventarioExpediente) -> Path:
    """108:RF-71: el inventario del expediente queda en el espacio para el estudio VNR y el VAD."""
    from ...dominio.util import publicar_duradero

    from ...aplicacion import fuentes_empresa
    from ...dominio.util import write_json_atomic

    ruta = Path(raiz) / EXPEDIENTE_VNR
    publicar_duradero(ruta, json.dumps(a_dict(inv), ensure_ascii=False))
    # La pestaña no abre un inventario de cientos de MB: lo que necesita del expediente va al índice de la red.
    red = fuentes_empresa.red_del_espacio(raiz) or {'fuente': 'vnr', 'empresa': '', 'alimentadores': []}
    red['expediente'] = {'ruta': EXPEDIENTE_VNR.as_posix(), 'huella': inv.huella, 'via': inv.via,
                         'elementos': len(inv.elementos)}
    red['sectores'] = sorted(set(red.get('sectores') or []) | set(inv.sectores()))
    write_json_atomic(Path(raiz) / fuentes_empresa.RED_DEL_ESPACIO, red)
    return ruta


#: 108:RF-78: donde el VAD lee el inventario (``aplicacion.vad.procedimiento.INVENTARIO_VNR``, contrato
#: ``inventario_vnr_v1``).
INVENTARIO_PARA_VAD = Path('derivados') / 'vnr' / 'inventario_vnr.json'
CONTRATO_VAD = 'inventario_vnr_v1'


def _traza(e: ElementoVnr) -> dict | None:
    if len(e.geometria) >= 2:
        return {'tipo': 'LineString', 'coordenadas': [[float(p[0]), float(p[1])] for p in e.geometria]}
    if e.x is not None and e.y is not None:
        return {'tipo': 'Point', 'coordenadas': [float(e.x), float(e.y)]}
    return None


def inventario_para_vad(inv: InventarioExpediente, *, vnr_total: float, moneda: str) -> dict:
    """108:RF-78: el inventario del expediente en el contrato que lee el VAD (``inventario_vnr_v1``, 108:RF-47).

    La tarjeta del VNR guardaba ``expediente_vnr_v1`` y la del VAD leía ``inventario_vnr_v1``: escritas a la vez el
    2026-12-06, ninguna escribía lo que la otra leía, y el VAD nunca veía el expediente. Cada elemento va con su sistema,
    su sector típico, su código VNR, su cantidad, su unidad y su traza (los tramos con su LineString real); el VNR de
    referencia es el del estudio. Un tramo sin traza no se inventa: queda fuera y se cuenta en ``huecos``.
    """
    por_sistema: dict[str, list[dict]] = {}
    sin_traza: dict[str, int] = {}
    for e in inv.elementos:
        traza = _traza(e)
        if e.elemento in ('tramo_mt', 'tramo_bt') and (traza is None or traza['tipo'] != 'LineString'):
            sin_traza[e.sistema] = sin_traza.get(e.sistema, 0) + 1
            continue
        fila = {'elemento': e.elemento, 'codigo_vnr': e.codigo, 'cantidad': float(e.cantidad), 'unidad': e.unidad,
                'tension': e.tension, 'origen': {'tabla': e.tabla, 'fila': e.fila}}
        if traza is not None:
            fila['traza'] = traza
        por_sistema.setdefault(e.sistema, []).append(fila)
    sistemas = []
    huecos = list(inv.huecos)
    for codigo in sorted(por_sistema):
        sector = str((inv.sistemas.get(codigo) or {}).get('sector') or '')
        if not sector:
            huecos.append(f'{codigo}: el expediente no le da sector típico; no pasa al VAD')
            continue
        sistemas.append({'sistema': codigo, 'nombre': str((inv.sistemas.get(codigo) or {}).get('nombre') or ''),
                         'sector_tipico': sector, 'elementos': por_sistema[codigo]})
    huecos += [f'{s}: {n} tramos sin traza no pasan al VAD' for s, n in sorted(sin_traza.items())]
    return {'contrato': CONTRATO_VAD, 'expediente': {'huella': inv.huella, 'via': inv.via},
            'sistemas': sistemas, 'vnr': {'total': float(vnr_total), 'moneda': moneda}, 'huecos': huecos}


def guardar_para_vad(raiz: Path | str, inv: InventarioExpediente, *, vnr_total: float, moneda: str) -> Path:
    """108:RF-78: deja en el espacio el inventario que lee el VAD."""
    from ...dominio.util import publicar_duradero

    ruta = Path(raiz) / INVENTARIO_PARA_VAD
    publicar_duradero(ruta, json.dumps(inventario_para_vad(inv, vnr_total=vnr_total, moneda=moneda),
                                       ensure_ascii=False))
    return ruta


def del_espacio(raiz: Path | str) -> InventarioExpediente | None:
    ruta = Path(raiz) / EXPEDIENTE_VNR
    if not ruta.is_file():
        return None
    return de_dict(json.loads(ruta.read_text(encoding='utf-8')))

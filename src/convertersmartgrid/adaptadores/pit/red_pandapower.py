"""De ``RedArea`` a pandapower: el flujo del motor abierto para la red de transmisión del área (107:RF-3, RF-5).

Por qué no se reutiliza ``oraculo.red_pandapower`` ni sus auxiliares. Aquel construye un ``FeederModel`` de MT
(barra por nodo, SED a 0,22 kV), por fases y sin transformadores de tres devanados; sus auxiliares (``_ejecutar``,
``_tensiones``…) son privados, y usarlos crearía accesos privados entre módulos (``tools/arquitectura.py``). Aquí se
llama a pandapower directamente con los mismos parámetros de cálculo (Newton-Raphson, ``numba=False``, para que no
imprima su aviso en cada llamada), y de ``oraculo`` solo se usa ``disponible()``.

La referencia del flujo es la barra de suministro que trae la propia red: su red externa (la red equivalente de la SET
de cabecera o el punto de entrega del COES que exporta DIgSILENT como ``ElmXnet``). No se elige una barra cualquiera:
``referencias`` toma la única red externa o, si hay varias, las que la red declara de referencia (``tipo_barra`` SL, el
``bustp`` de DIgSILENT). Una red sin red externa, o con varias sin esa declaración, o con una que se declara PV o PQ
sin su consigna, es un ``PitError`` que lo nombra (107:RF-3, RF-4).

En un proyecto de transmisión la referencia puede ser una máquina (``ip_ctrl`` de DIgSILENT) y las redes externas,
PQ: ``tools/pit_pf.py`` exporta esa máquina como red externa SL, y cada red externa PQ o PV entra con su consigna
(``p_mw``, ``q_mvar``; la PV, con su tensión) como generación estática o generador de pandapower. Los acoplamientos
(``union``) son interruptores barra-barra: cerrados, pandapower une sus dos barras (107:RF-25). Las ramas serie
(``serie``: condensadores y reactancias serie) son impedancias de pandapower (107:RF-26).

La compensación capacitiva entra con ``q_mvar`` negativo, que es el convenio de pandapower para un banco que entrega
reactiva. ``fuera`` saca de servicio elementos para el N-1. La potencia sin servir es la de las cargas que quedan en
barras sin tensión (aisladas de la red externa).
"""
from __future__ import annotations

import copy
import math
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .. import oraculo
from ...dominio.pit import PitError
from ...aplicacion.pit.red_area import RedArea

__all__ = ['ResultadoCortocircuito', 'ResultadoFlujo', 'calcular', 'cortocircuito', 'enlaces',
           'faltan_para_cortocircuito',
           'con_traslados', 'inyecciones_externas', 'referencias']


@dataclass
class ResultadoFlujo:
    motor: str
    converge: bool
    fuera: tuple[str, ...] = ()
    tensiones_pu: dict[str, float] = field(default_factory=dict)
    cargabilidad_pct: dict[str, float] = field(default_factory=dict)
    #: Elemento → (P MW, Q Mvar) en su extremo de envío (``desde`` de la línea, ``hv`` del transformador), para el
    #: unifilar del F-212 (107:RF-15).
    flujos: dict[str, tuple[float, float]] = field(default_factory=dict)
    perdidas_mw: float | None = None
    #: 107:RF-109: las pérdidas de cada línea y transformador (MW), para sumarlas por parte del sistema equivalente
    #: (art. 20.1 de la Norma Tarifas), y la potencia activa en sus dos extremos (envío, llegada), para el Ingreso
    #: Tarifario de un elemento entre dos barras con Precios en Barra (art. 22.1).
    perdidas_elemento: dict[str, float] = field(default_factory=dict)
    extremos: dict[str, tuple[float, float]] = field(default_factory=dict)
    p_sin_servir_mw: float = 0.0
    sin_tension: list[str] = field(default_factory=list)
    #: 107:RF-274: de las barras sin tensión, las que tienen demanda en este estado.
    sin_servir: list[str] = field(default_factory=list)
    mensaje: str = ''
    #: 107:RF-251: la posición de la toma de cada transformador con la que se calculó el flujo.
    tomas: dict[str, float] = field(default_factory=dict)


#: El tipo de barra de la red externa que la hace referencia del flujo (``bustp`` de DIgSILENT).
_REFERENCIA = 'SL'
#: Los tipos de barra de una red externa que no es la referencia y entra con su consigna (107:RF-25).
_CON_CONSIGNA = ('PQ', 'PV')
#: 107:RF-26: la base de potencia de las ramas serie (``create_impedance`` las pide en por unidad).
_SN_SERIE_MVA = 100.0


def _tipo_barra(g: Mapping) -> str:
    return str(g.get('tipo_barra') or '').strip().upper()


def referencias(red: RedArea) -> list[dict]:
    """Las redes externas que son la referencia del flujo: la barra de suministro que da la propia red (107:RF-3).

    Con una sola red externa, esa, salvo que se declare PV o PQ. Con varias, las que la red declara ``tipo_barra`` SL
    (una red externa SL o la máquina de referencia de DIgSILENT, 107:RF-25); todas deben declarar su tipo. Una PQ o PV
    no es la referencia: entra con su consigna (``inyecciones_externas``), y sin ella es un error. Nunca se toma la
    primera por su orden: lo que no deja decidir la referencia es un ``PitError`` con las redes externas y lo que les
    falta.
    """
    externas = red.de_tipo('red_externa')
    if not externas:
        raise PitError(f'la red del área {red.area} no tiene barra de suministro: ninguna red externa (la red equivalente '
                       'de la SET de cabecera o el punto de entrega del COES) ni máquina de referencia, y sin ella el '
                       'flujo no tiene referencia')
    tipos = {g['id']: _tipo_barra(g) for g in externas}
    desconocidos = [i for i, t in tipos.items() if t and t not in (_REFERENCIA, *_CON_CONSIGNA)]
    sin_consigna = [g['id'] for g in externas if tipos[g['id']] in _CON_CONSIGNA and g.get('p_mw') in (None, '')]
    if desconocidos or sin_consigna:
        nombradas = sorted(desconocidos + sin_consigna)
        raise PitError(f'la red del área {red.area} declara {", ".join(f"{i} ({tipos[i]})" for i in nombradas)} sin '
                       f'su consigna de potencia (p_mw): el PIT modela la red externa de referencia ({_REFERENCIA}) y '
                       f'una PQ o PV solo como inyección con su consigna; dé su consigna, declárela {_REFERENCIA} o '
                       'quítela')
    if len(externas) > 1 and not all(tipos.values()):
        sin = sorted(i for i, t in tipos.items() if not t)
        raise PitError(f'la red del área {red.area} tiene {len(externas)} redes externas ({", ".join(sorted(tipos))}) '
                       f'y {", ".join(sin)} no declara su tipo de barra: diga cuáles son la referencia del flujo '
                       f'(tipo_barra {_REFERENCIA}, el bustp de DIgSILENT)')
    refs = [g for g in externas if tipos[g['id']] in ('', _REFERENCIA)]
    if not refs:
        raise PitError(f'la red del área {red.area} no tiene barra de suministro de referencia: '
                       f'{", ".join(f"{i} ({tipos[i]})" for i in sorted(tipos))} no son {_REFERENCIA} y no hay '
                       'máquina de referencia (el ip_ctrl de DIgSILENT); declare la referencia del flujo')
    return refs


def inyecciones_externas(red: RedArea) -> list[dict]:
    """107:RF-25: las redes externas PQ o PV que no son la referencia, con su consigna (la comprueba ``referencias``)."""
    return [g for g in red.de_tipo('red_externa') if _tipo_barra(g) in _CON_CONSIGNA]


def _lados_abiertos(e) -> set[str]:
    """107:RF-27: los lados con el interruptor de cubículo abierto (lista o texto separado por comas)."""
    v = e.get('abierto_en') or ()
    return {x.strip() for x in (v.split(',') if isinstance(v, str) else v) if str(x).strip()}


def _tomas(e) -> dict:
    """107:RF-27: los parámetros de toma de pandapower que trae el elemento."""
    claves = ('tap_side', 'tap_step_percent', 'tap_neutral', 'tap_pos', 'tap_min', 'tap_max')
    t = {k: e[k] for k in claves if e.get(k) is not None}
    # pandapower 3 solo aplica la toma si dice su tipo: la de DIgSILENT es de relación (en fase).
    return {**t, 'tap_changer_type': 'Ratio'} if 'tap_step_percent' in t and 'tap_side' in t else {}


def en_paralelo(red: RedArea) -> dict[str, str]:
    """107:RF-277: transformador → su grupo en paralelo: los que parten de la misma barra de alta y comparten una de
    menor tensión, contando como una las barras unidas por acoplamientos cerrados. Solo los grupos de dos o más."""
    import networkx as nx

    barras = nx.Graph()
    barras.add_nodes_from(b['id'] for b in red.de_tipo('barra'))
    barras.add_edges_from((u['desde'], u['hasta']) for u in red.de_tipo('union') if u.get('cerrado'))
    zona = {b: k for k, z in enumerate(nx.connected_components(barras)) for b in z}
    grupos, de_lado = nx.Graph(), {}
    for e in (*red.de_tipo('trafo2'), *red.de_tipo('trafo3')):
        if _lados_abiertos(e):
            continue
        grupos.add_node(e['id'])
        for lado in ('mv', 'lv'):
            if e.get(lado):
                clave = (zona.get(e['hv']), zona.get(e[lado]))
                grupos.add_edge(e['id'], de_lado.setdefault(clave, e['id']))
    return {t: min(g) for g in nx.connected_components(grupos) if len(g) > 1 for t in g}


def enlaces(red: RedArea) -> dict[str, tuple[str, str]]:
    """107:RF-284: línea o transformador → (enlace, circuito). Un circuito son los tramos unidos por derivaciones (barras
    sin demanda, transformador, fuente ni generación); un enlace, los circuitos que unen las mismas subestaciones."""
    import networkx as nx

    barras = nx.Graph()
    barras.add_nodes_from(b['id'] for b in red.de_tipo('barra'))
    barras.add_edges_from((u['desde'], u['hasta']) for u in red.de_tipo('union') if u.get('cerrado'))
    zona = {b: k for k, z in enumerate(nx.connected_components(barras)) for b in z}
    extremos = {b['id'] for b in red.de_tipo('barra') if b.get('rol') == 'carga'}
    for lista in red.elementos.values():
        for e in lista:
            if e.get('tipo') not in ('barra', 'union', 'linea'):
                extremos |= {e[k] for k in ('hv', 'mv', 'lv', 'barra') if e.get(k)}
    subestaciones = {zona[b] for b in extremos if b in zona}
    tramos, toca = nx.Graph(), {}
    for e in red.de_tipo('linea'):
        tramos.add_node(e['id'])
        for b in (e['desde'], e['hasta']):
            z = zona.get(b)
            if z in subestaciones:
                toca.setdefault(e['id'], set()).add(z)
            else:
                tramos.add_edge(e['id'], ('derivación', z))
    out = {t: (g, t) for t, g in en_paralelo(red).items()}
    for c in nx.connected_components(tramos):
        lineas = sorted(x for x in c if isinstance(x, str))
        une = sorted(set().union(*(toca.get(x, set()) for x in lineas)))
        # Un ramal sin salida o que une una sola subestación no comparte enlace con nadie.
        enlace = 'enlace ' + '-'.join(map(str, une)) if len(une) > 1 else lineas[0]
        out.update({x: (enlace, lineas[0]) for x in lineas})
    return out


def _regulaciones(red: RedArea, bus: Mapping[str, int], indices: Mapping[str, tuple[str, int]], en_comun
                  ) -> tuple[list[dict], list[str]]:
    """107:RF-251: las tomas que regulan solas, con su barra y su banda en la tensión común, y los avisos de las que
    piden regular y no se puede (sin banda, sin límites o con la barra remota fuera de la red): esas quedan fijas."""
    out, avisos = [], []
    grupos = en_paralelo(red)
    for e in (*red.de_tipo('trafo2'), *red.de_tipo('trafo3')):
        lado = e.get('reg_lado')
        if not lado or _lados_abiertos(e):
            continue
        barra = e.get('reg_barra') or e.get(lado)
        falta = [k for k in ('reg_vm_min_pu', 'reg_vm_max_pu', 'tap_min', 'tap_max', 'tap_neutral', 'tap_step_percent',
                             'tap_side') if e.get(k) is None]
        if barra not in bus:
            falta.append(f'la barra {barra}, que no está en la red')
        if falta:
            avisos.append(f"{e['id']}: toma automática sin {', '.join(falta)}; queda fija")
            continue
        tabla, i = indices[e['id']]
        # Subir la toma sube la tensión de su propio lado y baja la de los otros; con el escalón negativo, al revés.
        sube = (1 if lado == e['tap_side'] else -1) * (1 if float(e['tap_step_percent']) > 0 else -1)
        out.append({'id': e['id'], 'tabla': tabla, 'i': i, 'bus': bus[barra], 'sube': sube,
                    'grupo': grupos.get(e['id']) if lado != 'hv' else None,
                    'paso': abs(float(e['tap_step_percent'])) / 100,
                    'limites': (math.ceil(float(e['tap_min'])), math.floor(float(e['tap_max']))),
                    'banda': (en_comun(barra, e['reg_vm_min_pu']), en_comun(barra, e['reg_vm_max_pu']))})
    return out, avisos


def nominales_comunes(red: RedArea) -> dict[str, float]:
    """107:RF-29: la tensión nominal con que el motor abierto calcula cada barra: la común de su zona galvánica (las
    barras unidas por líneas, acoplamientos y ramas serie, sin transformadores), la más frecuente de la zona (y, si
    empatan, la mayor). En DIgSILENT dos barras de nominal distinta (220 y 221 kV, 60 y 62,4 kV) pueden estar unidas
    por una línea; pandapower trabaja en por unidad de cada barra y esa línea hacía de transformador ideal 220/221 (275
    líneas en la copia de transmisión del 22-11: miles de Mvar y el flujo no convergía)."""
    from collections import Counter

    import networkx as nx

    kv = {b['id']: float(b['kv']) for b in red.de_tipo('barra')}
    grafo = nx.Graph()
    grafo.add_nodes_from(kv)
    for tipo in ('linea', 'union', 'serie'):
        for e in red.de_tipo(tipo):
            if e.get('desde') in kv and e.get('hasta') in kv:
                grafo.add_edge(e['desde'], e['hasta'])
    comun: dict[str, float] = {}
    for zona in nx.connected_components(grafo):
        cuenta = Counter(round(kv[b], 6) for b in zona)
        vn = max(cuenta.items(), key=lambda par: (par[1], par[0]))[0]
        for b in zona:
            comun[b] = vn
    return comun


def _armar(pp, red: RedArea):
    """La red entera en servicio y sin demanda: lo que no cambia de un caso a otro (107:RF-247)."""
    # 107:RF-27: la frecuencia de las líneas (``f_hz``, la nominal del tipo en DIgSILENT): con la de fábrica de
    # pandapower (50 Hz) la susceptancia de una red de 60 Hz salía un 17 % baja.
    frecuencias = [float(e['f_hz']) for e in red.de_tipo('linea') if e.get('f_hz')]
    net = pp.create_empty_network(f_hz=frecuencias[0] if frecuencias else 50.0)
    bus = {}
    comun = nominales_comunes(red)                     # 107:RF-29
    propia = {b['id']: float(b['kv']) for b in red.de_tipo('barra')}
    for b in red.de_tipo('barra'):
        bus[b['id']] = pp.create_bus(net, vn_kv=comun[b['id']], name=b['id'])
    net.bus['kv_propio'] = [propia[str(n)] for n in net.bus.name]

    def en_comun(barra, vm):
        """107:RF-29: una consigna dada en la nominal propia de la barra, en la común con que se calcula."""
        return float(vm) * propia[barra] / comun[barra]

    for g in referencias(red):
        pp.create_ext_grid(net, bus[g['barra']], vm_pu=en_comun(g['barra'], g['vm_pu']), name=g['id'],
                           va_degree=float(g.get('va_grados') or 0.0))                         # 107:RF-245
    net['control_remoto'] = []
    for g in inyecciones_externas(red):
        # 107:RF-25: con el convenio de generación de pandapower, la consigna de DIgSILENT (pgini, qgini) tal cual.
        if _tipo_barra(g) == 'PV':
            # 107:RF-28: con sus límites de Q si los trae (un SVC); el flujo los aplica solo si se le pide.
            limites = {k: float(g[c]) for k, c in (('min_q_mvar', 'q_min_mvar'), ('max_q_mvar', 'q_max_mvar'))
                       if g.get(c) is not None}
            i = pp.create_gen(net, bus[g['barra']], p_mw=float(g['p_mw']), vm_pu=en_comun(g['barra'], g['vm_pu']),
                              name=g['id'], **limites)
            remoto = g.get('barra_control')
            if remoto and remoto in bus and remoto == g['barra']:
                # 107:RF-32: el controlador de estación regula la propia barra de la máquina: su consigna, sin vueltas.
                net.gen.at[i, 'vm_pu'] = en_comun(remoto, g['vm_pu'])
            elif remoto and remoto in bus:
                # 107:RF-31: un SVC que regula un nudo remoto (la barra de alta): la consigna es la de ese nudo, y
                # ``calcular`` corrige la tensión del PV hasta cumplirla.
                net['control_remoto'].append((i, bus[remoto], en_comun(remoto, g['vm_pu'])))
        else:
            pp.create_sgen(net, bus[g['barra']], p_mw=float(g['p_mw']), q_mvar=float(g.get('q_mvar') or 0.0),
                           name=g['id'])
    for e in red.de_tipo('union'):
        # 107:RF-25: un acoplamiento cerrado une sus dos barras (interruptor barra-barra de pandapower).
        pp.create_switch(net, bus[e['desde']], bus[e['hasta']], et='b',
                         closed=bool(e['cerrado']), name=e['id'])
    for e in red.de_tipo('serie'):
        # 107:RF-26: la rama serie como impedancia de pandapower, en por unidad de la tensión de su barra de origen.
        zb = float(net.bus.vn_kv.at[bus[e['desde']]]) ** 2 / _SN_SERIE_MVA
        pp.create_impedance(net, bus[e['desde']], bus[e['hasta']], rft_pu=float(e['r_ohm']) / zb,
                            xft_pu=float(e['x_ohm']) / zb, sn_mva=_SN_SERIE_MVA, name=e['id'])
    lineas, trafos, trafos3 = {}, {}, {}
    for e in red.de_tipo('linea'):
        lineas[e['id']] = pp.create_line_from_parameters(
            net, bus[e['desde']], bus[e['hasta']], length_km=float(e['longitud_km']),
            r_ohm_per_km=float(e['r_ohm_per_km']), x_ohm_per_km=float(e['x_ohm_per_km']),
            c_nf_per_km=float(e['c_nf_per_km']), max_i_ka=float(e['max_i_ka']), name=e['id'],
            # 107:RF-35: la conductancia de la línea, si el tipo la trae.
            g_us_per_km=float(e.get('g_us_per_km') or 0.0),
            parallel=int(e.get('paralelo') or 1))
        for lado in _lados_abiertos(e) & {'desde', 'hasta'}:
            pp.create_switch(net, bus[e[lado]], lineas[e['id']], et='l', closed=False)
    for e in red.de_tipo('trafo2'):
        trafos[e['id']] = pp.create_transformer_from_parameters(
            net, bus[e['hv']], bus[e['lv']], sn_mva=float(e['sn_mva']), vn_hv_kv=float(e['vn_hv_kv']),
            vn_lv_kv=float(e['vn_lv_kv']), vkr_percent=float(e['vkr_percent']), vk_percent=float(e['vk_percent']),
            pfe_kw=float(e['pfe_kw']), i0_percent=float(e['i0_percent']), name=e['id'],
            parallel=int(e.get('paralelo') or 1),
            shift_degree=float(e.get('shift_degree') or 0.0), **_tomas(e))
        for lado in _lados_abiertos(e) & {'hv', 'lv'}:
            pp.create_switch(net, bus[e[lado]], trafos[e['id']], et='t', closed=False)
    for e in red.de_tipo('trafo3'):
        n = int(e.get('paralelo') or 1)                   # 107:RF-27: n unidades iguales: n veces la potencia
        trafos3[e['id']] = pp.create_transformer3w_from_parameters(
            net, bus[e['hv']], bus[e['mv']], bus[e['lv']], vn_hv_kv=float(e['vn_hv_kv']),
            vn_mv_kv=float(e['vn_mv_kv']), vn_lv_kv=float(e['vn_lv_kv']), sn_hv_mva=n * float(e['sn_hv_mva']),
            sn_mv_mva=n * float(e['sn_mv_mva']), sn_lv_mva=n * float(e['sn_lv_mva']),
            vk_hv_percent=float(e['vk_hv_percent']), vk_mv_percent=float(e['vk_mv_percent']),
            vk_lv_percent=float(e['vk_lv_percent']), vkr_hv_percent=float(e['vkr_hv_percent']),
            vkr_mv_percent=float(e['vkr_mv_percent']), vkr_lv_percent=float(e['vkr_lv_percent']),
            pfe_kw=n * float(e['pfe_kw']), i0_percent=float(e['i0_percent']), name=e['id'],
            shift_mv_degree=float(e.get('shift_mv_degree') or 0.0),
            shift_lv_degree=float(e.get('shift_lv_degree') or 0.0), **_tomas(e))
        for lado in _lados_abiertos(e) & {'hv', 'mv', 'lv'}:
            pp.create_switch(net, bus[e[lado]], trafos3[e['id']], et='t3', closed=False)
    for e in red.de_tipo('compensacion'):
        # 107:RF-29: su Q es la de la nominal propia de su barra.
        pp.create_shunt(net, bus[e['barra']], q_mvar=-float(e['q_mvar']), p_mw=0.0, name=e['id'],
                        vn_kv=propia[e['barra']])
    indices = {**{k: ('trafo', i) for k, i in trafos.items()}, **{k: ('trafo3w', i) for k, i in trafos3.items()}}
    net['regulacion'], net['avisos_regulacion'] = _regulaciones(red, bus, indices, en_comun)
    return net, bus, lineas, trafos, trafos3


#: 107:RF-247: las redes ya armadas, por su contenido (nunca por identidad: una red cambiada es otra red).
_ARMADAS: OrderedDict[str, tuple] = OrderedDict()
_MAX_ARMADAS = 4
_CERROJO = threading.Lock()
_TABLAS_CON_SERVICIO = ('ext_grid', 'gen', 'sgen', 'impedance', 'line', 'trafo', 'trafo3w', 'shunt')


def _red(pp, red: RedArea, cargas: Mapping[str, tuple[float, float]], fuera: set[str]):
    """La red de un caso: la armada, copiada, con lo que está ``fuera`` y la demanda (107:RF-247). Armarla elemento a
    elemento era el 93 % del flujo (2,7 s con 209 barras el 23-12), y un diagnóstico con N-1 la repite en cada caso."""
    clave = repr(red.elementos)
    with _CERROJO:
        armada = _ARMADAS.get(clave)
        if armada is not None:
            _ARMADAS.move_to_end(clave)
    if armada is None:
        armada = _armar(pp, red)
        with _CERROJO:
            _ARMADAS[clave] = armada
            while len(_ARMADAS) > _MAX_ARMADAS:
                _ARMADAS.popitem(last=False)
    base, bus, lineas, trafos, trafos3 = armada
    net = copy.deepcopy(base)
    if fuera:
        for tabla in _TABLAS_CON_SERVICIO:
            if len(net[tabla]):
                net[tabla].loc[net[tabla].name.isin(fuera), 'in_service'] = False
        if len(net.switch):
            net.switch.loc[net.switch.name.isin(fuera), 'closed'] = False
    _una_consigna_por_barra(net)
    ajena = next((b for b in cargas if b not in bus), None)
    if ajena is not None:
        raise PitError(f'la demanda va a la barra {ajena}, que no está en la red del área {red.area}')
    if cargas:
        pp.create_loads(net, [bus[b] for b in cargas], p_mw=[float(p) for p, _q in cargas.values()],
                        q_mvar=[float(q) for _p, q in cargas.values()], name=list(cargas))
    return net, bus, lineas, trafos, trafos3


def _una_consigna_por_barra(net) -> None:
    """107:RF-31: pandapower no admite dos consignas de tensión distintas en la misma barra. En la copia de transmisión
    había máquinas en paralelo con 1,000 y 1,002: manda la de la red externa de la barra si la hay y, si no, la de la
    primera máquina; las demás se igualan a ella y se avisa."""
    net['avisos_consigna'] = []
    if not len(net.gen):
        return
    externas = {int(b): float(v) for b, v in zip(net.ext_grid.bus, net.ext_grid.vm_pu)}
    for b, grupo in net.gen[net.gen.in_service].groupby('bus'):
        manda = externas.get(int(b), float(grupo.vm_pu.iloc[0]))
        distintas = grupo[(grupo.vm_pu - manda).abs() > 1e-9]
        if len(distintas):
            net.gen.loc[distintas.index, 'vm_pu'] = manda
            nombres = ', '.join(str(n) for n in distintas.name)
            net['avisos_consigna'].append(f'{nombres}: otra consigna de tensión en la misma barra; se toma {manda:.4f}')


#: 107:RF-33: por debajo de esta tensión (en la nominal propia) la solución puede ser la de tensión baja; los pasos de la
#: carga del segundo intento, cada uno desde la solución del anterior.
_V_BAJA_PU = 0.8
_PASOS_CARGA = (0.5, 0.75, 1.0)


def _de_los_pasos(net, con_bancos: bool) -> dict:
    """107:RF-326: lo que se lleva de una parte al total en cada paso; con ``con_bancos``, también la compensación."""
    return {(t, c): net[t][c].copy() for t, c in (('load', 'p_mw'), ('load', 'q_mvar'), ('sgen', 'p_mw'),
                                                  ('sgen', 'q_mvar'), ('gen', 'p_mw'),
                                                  *((('shunt', 'q_mvar'),) if con_bancos else ())) if len(net[t])}


def _por_un_camino(pp, net, camino):
    """107:RF-326: ``camino`` con la compensación entera desde el primer paso y, si no converge, llevándola con la carga.

    El 26-12, a media carga y con todos sus bancos puestos, el final de una radial larga no tenía desde dónde arrancar: el
    motor decía que la red con un banco más «no converge», y la escalera descartaba el banco que la dejaba cumplir."""
    try:
        return camino(_de_los_pasos(net, False))
    except pp.LoadflowNotConverged:
        if not len(net.shunt):
            raise
        return camino(_de_los_pasos(net, True))


def _cargabilidad_tr3(net, i, potencias: dict) -> float:
    """107:RF-37: la cargabilidad del trafo3 como la da DIgSILENT: la corriente del devanado más cargado sobre su
    corriente nominal, Snom / (raíz de 3 · tensión nominal del devanado), con la potencia de referencia del elemento
    cuando la trae (si no, la del tipo): Inom_h de un trafo de 132 MVA y 220 kV es 0,3464 kA, la que da DIgSILENT."""
    fila, t3 = net.res_trafo3w.loc[i], net.trafo3w.loc[i]
    cargas = []
    for lado in ('hv', 'mv', 'lv'):
        sn = potencias.get(lado) or float(t3[f'sn_{lado}_mva'])
        corriente = float(fila[f'i_{lado}_ka'])
        if sn and not math.isnan(corriente):
            nominal = sn / (math.sqrt(3) * float(t3[f'vn_{lado}_kv']))
            cargas.append(100.0 * corriente / nominal)
    return max(cargas) if cargas else float('nan')


def _tension_propia(net):
    return net.res_bus.vm_pu * net.bus.vn_kv / net.bus.kv_propio


#: 107:RF-320: la caída (p.u.) que un movimiento de toma o un paso de demanda no produce sin cambiar de solución.
_SALTO_PU = 0.1


def _salta_a_baja(antes, ahora) -> bool:
    """107:RF-320: si alguna barra pasó de una tensión sana a la solución de tensión baja. Bajar de 0,8 poco a poco no es un
    salto: es una red al final de su capacidad, y su solución vale."""
    return bool(((antes >= _V_BAJA_PU) & (ahora < _V_BAJA_PU) & (antes - ahora > _SALTO_PU)).any())


def _solucion_alta(pp, net, opciones: dict):
    """107:RF-33: si el flujo deja barras por debajo de 0,8 p.u., puede haber caído en la solución de tensión baja de una
    radial larga (en la copia de transmisión, 0,50 p.u. donde DIgSILENT da 1,00). Se repite con la carga, la generación
    y las inyecciones llevadas de la mitad al total, cada paso desde la solución anterior; si converge y su tensión mínima
    es mayor, se queda esa y se avisa. No usa las tensiones de DIgSILENT: el motor abierto vale sin él."""
    v = _tension_propia(net)
    bajas = int((v < _V_BAJA_PU).sum())
    if not bajas:
        return net, None
    def camino(base):
        otra = copy.deepcopy(net)
        with oraculo.sin_avisos_numericos():                                            # 057:RF-7
            for k, paso in enumerate(_PASOS_CARGA):
                for (t, c), serie in base.items():
                    otra[t][c] = serie * paso
                pp.runpp(otra, init='auto' if k == 0 else 'results', **opciones)
            _control_remoto(pp, otra, opciones)
        return otra

    try:
        otra = _por_un_camino(pp, net, camino)
    except pp.LoadflowNotConverged:
        return net, (f'{bajas} barras por debajo de {_V_BAJA_PU} p.u.; el segundo intento por continuación de la carga no '
                     'converge: queda la primera solución')
    if float(_tension_propia(otra).min()) > float(v.min()) + 1e-3:
        return otra, (f'{bajas} barras por debajo de {_V_BAJA_PU} p.u. en el primer flujo (solución de tensión baja); se '
                      f'toma la del segundo intento por continuación de la carga, con mínima '
                      f'{float(_tension_propia(otra).min()):.3f} p.u.')
    return net, None


#: 107:RF-31: la tolerancia y las vueltas del control remoto de tensión (en por unidad de la nominal común).
_TOL_REMOTO_PU = 1e-4
_VUELTAS_REMOTO = 20


def _control_remoto(pp, net, opciones: dict) -> None:
    """107:RF-31: los PV que regulan un nudo remoto (un SVC y su barra de alta). pandapower solo regula la barra del PV:
    tras cada flujo se mueve la consigna del PV lo que le falta al nudo controlado, salvo si está en su límite de Q
    (entonces no sostiene nada), hasta cumplirla o agotar las vueltas."""
    pares = [(g, b, v) for g, b, v in net.get('control_remoto', []) if bool(net.gen.in_service.at[g])]
    for _vuelta in range(_VUELTAS_REMOTO):
        mover = []
        for g, b, objetivo in pares:
            q = float(net.res_gen.q_mvar.at[g])
            qmin = net.gen.min_q_mvar.at[g] if 'min_q_mvar' in net.gen else float('nan')
            qmax = net.gen.max_q_mvar.at[g] if 'max_q_mvar' in net.gen else float('nan')
            en_limite = (not math.isnan(qmin) and q <= qmin + 1e-6) or (not math.isnan(qmax) and q >= qmax - 1e-6)
            falta = objetivo - float(net.res_bus.vm_pu.at[b])
            if not en_limite and abs(falta) > _TOL_REMOTO_PU:
                mover.append((g, falta))
        if not mover:
            return
        # 107:RF-32: las máquinas de un controlador de estación regulan el mismo nudo: lo que le falta se reparte entre
        # las que se mueven, para no pasarse (todas a la vez, cada una con todo, oscilaba).
        nudo_de = {g: b for g, b, _v in pares}
        por_nudo: dict[int, int] = {}
        for g, _falta in mover:
            por_nudo[nudo_de[g]] = por_nudo.get(nudo_de[g], 0) + 1
        for g, falta in mover:
            net.gen.at[g, 'vm_pu'] = float(net.gen.vm_pu.at[g]) + falta / por_nudo[nudo_de[g]]
        with oraculo.sin_avisos_numericos():                                            # 057:RF-7
            pp.runpp(net, init='results', **opciones)


#: 107:RF-251: las vueltas del control de tomas y cuántas veces puede cambiar de sentido una toma antes de dejarla (el
#: ``Tap Hunting Detection`` de DIgSILENT, de fábrica 3).
_VUELTAS_TOMAS = 200
_CAMBIOS_SENTIDO = 3


def _con_sus_paralelos(net, primero: tuple, quietas: Mapping[str, str]) -> list[tuple]:
    """107:RF-277: la toma que toca y, un escalón en el mismo sentido, las de sus transformadores en paralelo.

    El 23-12, moviendo una sola, dos transformadores en paralelo acabaron en las tomas −5 y 0: por ellos circulaban unos
    12 Mvar, el estudio los daba por sobrecargados al 133 % y otro igual en paralelo subía la carga en vez de bajarla."""
    r, pos, nueva = primero
    mover = [primero]
    sube_tension = (nueva - pos) * r['sube'] > 0
    for otro in net.get('regulacion') or []:
        if (otro['id'] == r['id'] or not r.get('grupo') or otro.get('grupo') != r['grupo'] or otro['id'] in quietas
                or not bool(net[otro['tabla']].in_service.at[otro['i']])):
            continue
        p = float(net[otro['tabla']].tap_pos.at[otro['i']])
        n = min(max(p + otro['sube'] * (1 if sube_tension else -1), otro['limites'][0]), otro['limites'][1])
        if n != p:
            mover.append((otro, p, n))
    return mover


def _solucion(net) -> dict:
    """La solución de un flujo hecho: sus resultados y las consignas que movió el control remoto."""
    return {**{k: net[k].copy() for k in list(net.keys()) if k.startswith('res_') and hasattr(net[k], 'copy')},
            'consignas': net.gen.vm_pu.copy()}


def _volver_a(net, solucion: Mapping[str, Any]) -> None:
    """107:RF-301: deja la red como estaba en ``solucion``, sin calcular otra vez."""
    for k, tabla in solucion.items():
        if k == 'consignas':
            net.gen['vm_pu'] = tabla
        else:
            net[k] = tabla.copy()


def _regular_tomas(pp, net, opciones: dict) -> list[str]:
    """107:RF-251: mueve las tomas automáticas, en posiciones enteras, hasta que la barra que regula cada una entra en su
    banda o la toma llega a su límite, como el control discreto de DIgSILENT. Cada vuelta avanza los escalones que
    caben en lo que falta (uno como mínimo) y rehace el flujo desde el anterior. Devuelve los avisos."""
    sentido: dict[str, int] = {}
    cambios: dict[str, int] = {}
    quietas: dict[str, str] = {}
    de_una_en_una = False
    for _vuelta in range(_VUELTAS_TOMAS):
        mover = []
        for r in net.get('regulacion') or []:
            v = float(net.res_bus.vm_pu.at[r['bus']])
            if r['id'] in quietas or not bool(net[r['tabla']].in_service.at[r['i']]) or math.isnan(v):
                continue
            falta = r['banda'][0] - v if v < r['banda'][0] else r['banda'][1] - v if v > r['banda'][1] else 0.0
            if not falta:
                continue
            hacia = r['sube'] * (1 if falta > 0 else -1)
            pos = float(net[r['tabla']].tap_pos.at[r['i']])
            salto = 1 if de_una_en_una else max(1, int(abs(falta) / r['paso']))
            nueva = min(max(pos + hacia * salto, r['limites'][0]), r['limites'][1])
            if nueva == pos or (nueva - pos) * hacia < 0:
                continue                                # en su límite: no puede más
            if sentido.get(r['id'], hacia) != hacia:
                cambios[r['id']] = cambios.get(r['id'], 0) + 1
                if cambios[r['id']] >= _CAMBIOS_SENTIDO:
                    quietas[r['id']] = 'la banda es menor que su escalón'
                    continue
            sentido[r['id']] = hacia
            mover.append((r, pos, nueva))
        if not mover:
            break
        if de_una_en_una:
            mover = _con_sus_paralelos(net, mover[0], quietas)
        buena, antes = _solucion(net), _tension_propia(net)
        for r, _pos, nueva in mover:
            net[r['tabla']].at[r['i'], 'tap_pos'] = nueva
        try:
            with oraculo.sin_avisos_numericos():                                        # 057:RF-7
                pp.runpp(net, init='results', **opciones)
            _control_remoto(pp, net, opciones)
            # 107:RF-320: el 26-12, al final de una radial larga, una barra pasó de 0,89 a 0,47 p.u. por mover una toma: el
            # flujo había saltado a la solución de tensión baja, y las demás tomas siguieron bajando desde ella.
            if _salta_a_baja(antes, _tension_propia(net)):
                raise pp.LoadflowNotConverged('la toma lleva el flujo a la solución de tensión baja')
        except pp.LoadflowNotConverged:
            # Con ese movimiento no hay solución: se vuelve a la toma anterior y se sigue de una en una, un escalón cada
            # vez; la que ni así converge se deja donde estaba.
            for r, pos, _nueva in mover:
                net[r['tabla']].at[r['i'], 'tap_pos'] = pos
                if de_una_en_una:
                    quietas[r['id']] = 'con otra toma el flujo no converge'
            de_una_en_una = True
            # 107:RF-301: calcular desde cero caía en la solución de tensión baja (el 24-12, una barra de 0,89 a 0,68 p.u. al
            # añadir un banco en otra rama) y las tomas seguían bajando desde ella.
            _volver_a(net, buena)
    else:
        return [f'las tomas automáticas no se asientan en {_VUELTAS_TOMAS} vueltas']
    return [f'{k}: su toma automática se deja donde está: {causa}' for k, causa in sorted(quietas.items())]


#: 107:RF-320: el menor aumento de la demanda que se prueba antes de decir que no hay solución.
_PASO_MINIMO = 0.005


def _con_tomas_desde_media_carga(pp, net, opciones: dict):
    """107:RF-251: si con las tomas de partida no hay solución, se llega a la demanda entera por pasos, regulando en
    cada uno: una red que solo se sostiene con las tomas movidas no es una red sin solución."""
    return _por_un_camino(pp, net, lambda base: _por_pasos(pp, copy.deepcopy(net), base, opciones))


def _por_pasos(pp, otra, base: Mapping[tuple[str, str], Any], opciones: dict):
    """La red llevada al total de ``base`` por pasos, con las tomas reguladas en cada uno (107:RF-251, RF-320)."""
    hecho, pasos = 0.0, list(_PASOS_CARGA)
    while pasos:
        paso = pasos[0]
        buena = _solucion(otra) if hecho else None
        antes = _tension_propia(otra) if hecho else None
        for (t, c), serie in base.items():
            otra[t][c] = serie * paso
        try:
            with oraculo.sin_avisos_numericos():                                        # 057:RF-7
                pp.runpp(otra, init='results' if hecho else 'auto', **opciones)
            _control_remoto(pp, otra, opciones)
            if antes is not None and _salta_a_baja(antes, _tension_propia(otra)):
                raise pp.LoadflowNotConverged('el paso de carga lleva a la solución de tensión baja')
        except pp.LoadflowNotConverged:
            # 107:RF-320: cerca de su límite, una red admite el 1 % más de carga y no el 10 %: se prueba la mitad del paso.
            if buena is None or paso - hecho <= _PASO_MINIMO:
                raise
            _volver_a(otra, buena)
            pasos.insert(0, (hecho + paso) / 2)
            continue
        hecho = pasos.pop(0)
        if hecho < 1.0:
            _regular_tomas(pp, otra, opciones)
    return otra


def con_traslados(red: RedArea, cargas: Mapping[str, tuple[float, float]]) -> Mapping[str, tuple[float, float]]:
    """107:RF-288: la demanda con la parte que pasa a otra SET. Va en la red, y no en la demanda de quien llama, para que
    el diagnóstico, el N-1 y la valoración de una alternativa vean el mismo traslado; el total no cambia."""
    out = dict(cargas)
    for t in red.de_tipo('traslado'):
        p, q = cargas.get(t['desde'], (0.0, 0.0))
        f = float(t['fraccion'])
        for barra, signo in ((t['desde'], -f), (t['hasta'], f)):
            if p or q:
                antes = out.get(barra, (0.0, 0.0))
                out[barra] = (antes[0] + signo * p, antes[1] + signo * q)
    return out


def calcular(red: RedArea, cargas: Mapping[str, tuple[float, float]], *, fuera: Iterable[str] = ()) -> ResultadoFlujo:
    """Flujo de potencia con pandapower; ``cargas`` es barra → (P MW, Q Mvar)."""
    if not oraculo.disponible():
        raise PitError('pandapower no está instalado: el motor abierto del PIT no puede calcular')
    import pandapower as pp

    fuera = set(fuera)
    desconocidos = fuera - red.ids()
    if desconocidos:
        raise PitError(f'no se puede sacar de servicio {sorted(desconocidos)}: no están en la red del área')
    cargas = con_traslados(red, cargas)
    net, bus, lineas, trafos, trafos3 = _red(pp, red, cargas, fuera)
    res = ResultadoFlujo('abierto', False, tuple(sorted(fuera)))
    if not net.ext_grid.in_service.any():
        res.mensaje = ('el flujo no se puede calcular: ' + ', '.join(sorted(fuera)) + ' fuera de servicio deja la red '
                       'sin barra de suministro')
        return res
    try:
        # 107:RF-28: con desfases de grupo de conexión, el flujo calcula con ángulos (si no, pandapower los ignora y una
        # malla por trafos de grupos distintos queda mal).
        angulos = any(float(net[t][c].abs().sum()) > 0 for t, c in (('trafo', 'shift_degree'),
                                                                     ('trafo3w', 'shift_mv_degree'),
                                                                     ('trafo3w', 'shift_lv_degree')) if len(net[t]))
        angulos = angulos or bool(net.ext_grid.va_degree.abs().sum() > 0)
        # 107:RF-31: con PV que traen límites de Q (máquinas y SVC), el flujo los aplica: un PV en su límite pasa a PQ
        # y deja de sostener su consigna, como en DIgSILENT.
        limites_q = bool(len(net.gen)) and bool(net.gen[['min_q_mvar', 'max_q_mvar']].notna().any().any()) \
            if {'min_q_mvar', 'max_q_mvar'} <= set(net.gen.columns) else False
        opciones = dict(algorithm='nr', max_iteration=30, calculate_voltage_angles=angulos, numba=False,
                        enforce_q_lims=limites_q)
        try:
            with oraculo.sin_avisos_numericos():                                        # 057:RF-7
                pp.runpp(net, init='auto', **opciones)
            _control_remoto(pp, net, opciones)
        except pp.LoadflowNotConverged:
            if not net['regulacion']:
                raise
            net = _con_tomas_desde_media_carga(pp, net, opciones)
        net, aviso_alta = _solucion_alta(pp, net, opciones)
        avisos_tomas = _regular_tomas(pp, net, opciones)
    except pp.LoadflowNotConverged as exc:
        res.mensaje = f'el flujo no converge con pandapower: {exc}'
        return res
    res.converge = True
    # 107:RF-37: los trafo3 con potencia de referencia propia del elemento.
    carga_tr3 = {e['id']: {lado: e.get(f'sn_carga_{lado}_mva') for lado in ('hv', 'mv', 'lv')}
                 for e in red.de_tipo('trafo3') if any(e.get(f'sn_carga_{lado}_mva') for lado in ('hv', 'mv', 'lv'))}
    avisos = (list(net.get('avisos_consigna') or []) + ([aviso_alta] if aviso_alta else [])
              + list(net['avisos_regulacion']) + avisos_tomas)
    for tabla, ids in (('trafo', trafos), ('trafo3w', trafos3)):
        if 'tap_pos' in net[tabla]:
            res.tomas.update({k: float(net[tabla].tap_pos.at[i]) for k, i in ids.items()
                              if not math.isnan(float(net[tabla].tap_pos.at[i]))})
    aproximados = sorted(g['id'] for g in red.de_tipo('red_externa') if g.get('estatismo_aproximado'))
    if aproximados:
        # 107:RF-34: la limitación, dicha: con otra carga el SVC no reparte por estatismo.
        avisos.append(f"{', '.join(aproximados)}: estatismo aproximado por la tensión resuelta en el caso exportado; con "
                      'otra carga el SVC no reparte por estatismo')
    sin_limites = sorted(g['id'] for g in red.de_tipo('red_externa') if g.get('limites_q_sin_resolver'))
    if sin_limites:
        # 107:RF-43: el flujo de DIgSILENT no resolvió sus límites al exportar: regulan sin tope, y se dice.
        avisos.append(f"{', '.join(sin_limites)}: sin límites de Q resueltos por DIgSILENT al exportar (su flujo no "
                      'convergió): regulan sin tope y su tensión puede no ser la de DIgSILENT')
    if avisos:
        res.mensaje = '; '.join(avisos)
    vm = net.res_bus.vm_pu
    for nombre, i in bus.items():
        # 107:RF-29: en la nominal propia de la barra, la que da DIgSILENT.
        v = float(vm.at[i]) * float(net.bus.vn_kv.at[i]) / float(net.bus.kv_propio.at[i])
        if math.isnan(v):
            res.sin_tension.append(nombre)
        else:
            res.tensiones_pu[nombre] = v
    for tabla, ids, p, q in ((net.res_line, lineas, 'p_from_mw', 'q_from_mvar'),
                             (net.res_trafo, trafos, 'p_hv_mw', 'q_hv_mvar'),
                             (net.res_trafo3w, trafos3, 'p_hv_mw', 'q_hv_mvar')):
        for nombre, i in ids.items():
            c = float(tabla.loading_percent.at[i])
            if tabla is net.res_trafo3w and nombre in carga_tr3:
                c = _cargabilidad_tr3(net, i, carga_tr3[nombre])
            if not math.isnan(c):
                res.cargabilidad_pct[nombre] = c
            pq = (float(tabla[p].at[i]), float(tabla[q].at[i]))
            if not any(math.isnan(x) for x in pq):
                res.flujos[nombre] = pq
            perdida = float(tabla.pl_mw.at[i])
            if not math.isnan(perdida):
                res.perdidas_elemento[nombre] = perdida
            # La llegada es lo que sale por el otro extremo (en un trafo3, por los dos devanados de menor tensión).
            llegadas = ('p_mv_mw', 'p_lv_mw') if tabla is net.res_trafo3w else ({'p_from_mw': 'p_to_mw'}.get(p, 'p_lv_mw'),)
            extremos = (float(tabla[p].at[i]), -sum(float(tabla[c].at[i]) for c in llegadas))
            if not any(math.isnan(x) for x in extremos):
                res.extremos[nombre] = extremos
    sin = set(res.sin_tension)
    res.sin_servir = sorted(b for b, (p, q) in cargas.items() if b in sin and (p or q))
    res.p_sin_servir_mw = float(sum(p for b, (p, _q) in cargas.items() if b in sin))
    perdidas = [net.res_line.pl_mw.sum(), net.res_trafo.pl_mw.sum(), net.res_trafo3w.pl_mw.sum()]
    res.perdidas_mw = float(sum(x for x in perdidas if not math.isnan(x)))
    return res


# --------------------------------------------------------------------------- 107:RF-61 a RF-63: cortocircuito IEC 60909
#: La norma con que calcula el motor abierto (pandapower ``shortcircuit``): la corriente inicial simétrica Ik″ máxima de
#: un cortocircuito trifásico, con el factor de tensión cmax de su tabla 1 y la corrección K_T de los transformadores.
NORMA_CORTOCIRCUITO = 'IEC 60909-0:2016'
#: Lo que la norma pide de cada red externa (la red equivalente): su potencia de cortocircuito inicial máxima S″kQ.
DATOS_CORTOCIRCUITO = ('s_sc_max_mva',)
#: IEC 60909-0:2016, 6.2: sin la resistencia de la red equivalente, RQ = 0,1·XQ (con XQ = 0,995·ZQ).
RX_SIN_DATO = 0.1


@dataclass
class ResultadoCortocircuito:
    motor: str
    norma: str = NORMA_CORTOCIRCUITO
    #: Barra → Ik″ máxima trifásica (kA) y S″k = √3·Un·Ik″ (MVA).
    ikss_ka: dict[str, float] = field(default_factory=dict)
    skss_mva: dict[str, float] = field(default_factory=dict)
    sin_tension: list[str] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)


#: 107 T73: la Ik″ del motor abierto y la de ``ComShc`` (IEC 60909, máxima, trifásica) de DIgSILENT no difieren más
#: de esto en las barras de las redes externas con S″k conocida; allí la corriente la fija casi solo la red equivalente.
TOLERANCIA_CORTOCIRCUITO = 0.05


def comparar_cortocircuito(abierto: ResultadoCortocircuito, digsilent_ikss_ka: Mapping[str, float | None],
                           red: RedArea, *, tolerancia: float = TOLERANCIA_CORTOCIRCUITO) -> dict:
    """107:RF-61, T73: la diferencia relativa de la Ik″ por barra entre el motor abierto y DIgSILENT, con las mismas
    claves (el id de ``exportar_red``). El criterio se mide en las barras con red externa de S″k conocida: lejos de
    ellas la Ik″ depende de la K_T de cada transformador y de las máquinas, que DIgSILENT trata con su propio modelo."""
    con_skq = {str(g.get('barra')) for g in _equivalentes(red) if g.get('s_sc_max_mva') not in (None, '')}
    # 107:RF-238: también las barras de las máquinas síncronas con su x″d: allí la Ik″ la fija casi solo la máquina.
    con_skq |= {str(m['barra']) for m in _maquinas_cc(red) if m.get('clase') != 'estatica'}
    filas = []
    for barra in sorted(set(abierto.ikss_ka) | {str(b) for b, v in digsilent_ikss_ka.items() if v}):
        a, d = abierto.ikss_ka.get(barra), digsilent_ikss_ka.get(barra)
        dif = abs(a - float(d)) / float(d) if a is not None and d else None
        filas.append({'barra': barra, 'ikss_abierto_ka': a, 'ikss_digsilent_ka': d, 'diferencia': dif,
                      'con_red_externa': barra in con_skq})
    criterio = [f for f in filas if f['con_red_externa']]
    fuera = [f['barra'] for f in criterio if f['diferencia'] is None or f['diferencia'] > tolerancia]
    medidas = [f['diferencia'] for f in filas if f['diferencia'] is not None]
    return {'norma': abierto.norma, 'tolerancia': tolerancia, 'barras': filas, 'avisos': list(abierto.avisos),
            'barras_comparadas': len(medidas), 'barras_con_red_externa': len(criterio),
            'max_diferencia_red_externa': max((f['diferencia'] for f in criterio if f['diferencia'] is not None),
                                              default=None),
            'mediana_diferencia': sorted(medidas)[len(medidas) // 2] if medidas else None,
            'fuera_de_tolerancia': fuera, 'cumple': bool(criterio) and not fuera}


def comparar_con_digsilent(informe: Mapping, area: str, titular: str) -> dict:
    """107 T73: la comparación desde el informe de ``tools/pit_pf.py`` (su ``elementos`` y su ``cortocircuito``). El
    ámbito es el proyecto de transmisión entero: DIgSILENT no dice a qué SET pertenece una barra, así que entra desde
    su menor tensión, como en la exportación de la red."""
    from ...dominio.pit.ambito import AreaPit, reunir
    from ...aplicacion.pit.red_area import desde_ambito

    elementos = list(informe.get('elementos') or ())
    kv = [float(e['kv']) for e in elementos if e.get('tipo') == 'barra' and e.get('kv')]
    if not kv:
        raise PitError('el informe de DIgSILENT no trae barras con su tensión: no hay red que comparar')
    ambito = AreaPit(codigo=area, titulares=(titular,), set=(), set_alimentadores={}, tension_min_kv=min(kv),
                     compartidos={})
    red = desde_ambito(reunir(ambito, elementos))
    faltan = faltan_para_cortocircuito(red)
    if faltan:
        return {'no_disponible': faltan, 'cumple': False}
    return comparar_cortocircuito(cortocircuito(red), (informe.get('cortocircuito') or {}).get('ikss_ka') or {}, red)


#: 107:RF-238: lo que IEC 60909 pide de cada máquina, por clase: la síncrona, su reactancia subtransitoria y su tensión
#: nominal y su cos φ (la corrección K_G, 6.6.1); la estática, el cociente k entre su corriente de cortocircuito y la nominal.
DATOS_MAQUINA = {'sincrona': ('sn_mva', 'vn_kv', 'xdss_pu', 'cos_phi'), 'estatica': ('sn_mva', 'k_sc')}


def _equivalentes(red: RedArea) -> list[dict]:
    """107:RF-238: las redes externas que son una red equivalente. Una máquina exportada como red externa del flujo
    (``maquina`` o ``maquina_referencia``) aporta por su ``maquina_cc``, y un SVC (``compensador``) no aporta corriente de
    cortocircuito en IEC 60909; si la red no trae ninguna ``maquina_cc`` (un libro de antes), todas cuentan como
    equivalentes, como hasta ahora."""
    if not _maquinas_cc(red):
        return list(red.de_tipo('red_externa'))
    return [g for g in red.de_tipo('red_externa')
            if not (g.get('maquina') or g.get('maquina_referencia') or g.get('compensador'))]


def _maquinas_cc(red: RedArea) -> list[dict]:
    return list(red.de_tipo('maquina_cc'))


def faltan_para_cortocircuito(red: RedArea) -> list[str]:
    """107:RF-62: lo que le falta a la red para el cortocircuito de IEC 60909, por red externa («RE-1: s_sc_max_mva»);
    107:RF-238: y por máquina, el dato de su clase."""
    faltan = [f"{g['id']}: {clave}" for g in _equivalentes(red) for clave in DATOS_CORTOCIRCUITO
              if g.get(clave) in (None, '')]
    for m in _maquinas_cc(red):
        faltan += [f"{m['id']}: {clave}" for clave in DATOS_MAQUINA[_clase(m)] if m.get(clave) in (None, '')]
    return faltan


def _clase(m: Mapping) -> str:
    return 'estatica' if m.get('clase') == 'estatica' else 'sincrona'


def _maquinas_en_cortocircuito(pp, net, bus, red: RedArea, fuera: set[str], *, hay_equivalente: bool) -> None:
    """107:RF-238: cada ``maquina_cc`` como fuente de IEC 60909 en pandapower. La síncrona, un ``gen`` con su x″d, su
    resistencia (de p.u. en su base a ohmios) y su cos φ, con los que pandapower aplica la corrección K_G (6.6.1); la
    estática, un ``sgen`` de fuente de corriente con su k (6.6). Sin red equivalente, la primera síncrona es la referencia
    del cálculo: el cortocircuito no depende de cuál."""
    primera = not hay_equivalente
    for m in _maquinas_cc(red):
        servicio = m['id'] not in fuera
        sn = float(m['sn_mva'])
        if _clase(m) == 'estatica':
            pp.create_sgen(net, bus[m['barra']], p_mw=0.0, sn_mva=sn, k=float(m['k_sc']),
                           generator_type='current_source', name=m['id'], in_service=servicio)
            continue
        vn = float(m['vn_kv'])
        rdss = float(m.get('rdss_pu') or 0.0) * vn ** 2 / sn
        pp.create_gen(net, bus[m['barra']], p_mw=0.0, vm_pu=1.0, sn_mva=sn, vn_kv=vn, xdss_pu=float(m['xdss_pu']),
                      rdss_ohm=rdss, cos_phi=float(m['cos_phi']), name=m['id'], in_service=servicio,
                      slack=primera and servicio)
        primera = primera and not servicio


def cortocircuito(red: RedArea, *, fuera: Iterable[str] = ()) -> ResultadoCortocircuito:
    """107:RF-61: la Ik″ máxima trifásica de cada barra del área con pandapower, según IEC 60909.

    Cada red externa entra como red equivalente con su S″kQ y su R/X: la de referencia del flujo y también las PQ o PV,
    que en el flujo son una inyección y en el cortocircuito aportan su corriente por la red que representan. Sin R/X, la
    de la norma (``RX_SIN_DATO``), y se dice (107:RF-63). Lo que falta lo dice ``faltan_para_cortocircuito`` antes: aquí
    se calcula solo con todo.
    """
    if not oraculo.disponible():
        raise PitError('pandapower no está instalado: el motor abierto del PIT no puede calcular')
    faltan = faltan_para_cortocircuito(red)
    if faltan:
        raise PitError('cortocircuito IEC 60909 sin la potencia de cortocircuito de ' + ', '.join(faltan))
    import pandapower as pp
    import pandapower.shortcircuit as sc

    fuera = set(fuera)
    net, bus, _lineas, _trafos, _trafos3 = _red(pp, red, {}, fuera)
    res = ResultadoCortocircuito('abierto')
    externas = {g['id']: g for g in _equivalentes(red)}
    sin_rx = sorted(i for i, g in externas.items() if g.get('rx_max') in (None, ''))
    if sin_rx:
        res.avisos.append(f"{', '.join(sin_rx)}: sin R/X de la red equivalente; se toma R = "
                          f"{str(RX_SIN_DATO).replace('.', ',')}·X (IEC 60909-0, 6.2)")
    # Las PQ y PV del flujo salen de servicio y entran como red equivalente con su potencia de cortocircuito.
    for tabla in ('gen', 'sgen'):
        if len(net[tabla]):
            net[tabla]['in_service'] = False
    # 107:RF-238: la referencia del flujo que es una máquina (o un SVC) no es una red equivalente: sale y aporta, si es
    # máquina, por su ``maquina_cc``.
    for i, nombre in zip(net.ext_grid.index, net.ext_grid.name):
        if str(nombre) not in externas:
            net.ext_grid.at[i, 'in_service'] = False
    referencias_ids = set(net.ext_grid.name)
    for g in externas.values():
        if g['id'] not in referencias_ids:
            pp.create_ext_grid(net, bus[g['barra']], vm_pu=1.0, name=g['id'], in_service=g['id'] not in fuera)
    for i, nombre in zip(net.ext_grid.index, net.ext_grid.name):
        g = externas.get(str(nombre))
        if g is None:
            continue
        net.ext_grid.at[i, 's_sc_max_mva'] = float(g['s_sc_max_mva'])
        net.ext_grid.at[i, 'rx_max'] = float(g['rx_max']) if g.get('rx_max') not in (None, '') else RX_SIN_DATO
    _maquinas_en_cortocircuito(pp, net, bus, red, fuera, hay_equivalente=bool(externas))
    import warnings

    # 057:RF-7; el FutureWarning es de pandas dentro de pandapower (``build_branch``), no del cálculo.
    with oraculo.sin_avisos_numericos(), warnings.catch_warnings():
        warnings.simplefilter('ignore', FutureWarning)
        sc.calc_sc(net, case='max', fault='3ph', ip=False, ith=False)
    for nombre, i in bus.items():
        ik = float(net.res_bus_sc.ikss_ka.at[i])
        if math.isnan(ik) or ik <= 0.0:
            res.sin_tension.append(nombre)
            continue
        res.ikss_ka[nombre] = ik
        # S″k con la tensión nominal propia de la barra (107:RF-29), la que da DIgSILENT.
        res.skss_mva[nombre] = math.sqrt(3.0) * float(net.bus.kv_propio.at[i]) * ik
    if res.sin_tension:
        res.avisos.append(f'{len(res.sin_tension)} barras sin camino a una red externa: sin corriente de cortocircuito')
    return res

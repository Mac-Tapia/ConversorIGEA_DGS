"""La red del motor abierto desde el modelo convertido, sin DIgSILENT (117:RF-7, RF-12, RF-22; plan 117).

Los estudios abiertos (``motores_estudio``) trabajan sobre el grafo del gemelo: ``nodos`` con su tensión, su demanda y
su banco, y ``ramas`` con su impedancia en ohmios. Hasta el 2026-12-09 ese grafo solo salía de DIgSILENT (la captura
del gemelo tras su flujo, ``tools/digital_twin_snapshot_pf.py``), así que en un equipo sin DIgSILENT la web decía
«calibre antes y el gemelo la guarda» y no había nada que calibrar ni que estudiar (117 T13).

El plan de la 117 decide que la red abierta sale del **mismo modelo convertido** que escribe el DGS, por
``oraculo.red_pandapower`` (spec 057): aquí esa red de pandapower se pasa al grafo, elemento por elemento, sin inventar
nada. Cada tramo con su R, X y media capacidad en cada extremo; cada SED con su transformador referido a su lado de
alta (``muestra_radial._relaciones``) y su rama magnetizante; cada maniobra y cada tramo-conexión como acoplador; las
cargas netas por barra con su banco aparte. La fuente de cada alimentador es un nodo propio unido a su barra de cabecera
por un acoplador que lleva el nombre del alimentador: ``red.alimentadores`` lo reconoce como su cabecera (074:RF-11).
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from ...dominio.model import FeederModel

#: La clase de DIgSILENT de cada elemento, la que leen ``zonas_por_alimentador`` y ``red_pandapower``.
CLASE_LINEA, CLASE_TRAFO, CLASE_ACOPLADOR = 'ElmLne', 'ElmTr2', 'ElmCoup'


def _nombre_fuente(alimentador: str, nodos: Mapping[str, Any]) -> str:
    """El nodo de la fuente del alimentador: su nombre, o con una marca si ya es una barra de la red."""
    nombre = f'{alimentador}'
    return nombre if nombre not in nodos else f'{alimentador}#fuente'


def grafo_de_red(net, alimentador: str, *, frecuencia_hz: float = 60.0) -> dict[str, Any]:
    """117:RF-12: el grafo del gemelo de una red de pandapower de un alimentador (la de ``oraculo.red_pandapower``).

    Solo la red equilibrada: el flujo por fases del motor abierto parte de las letras de fase del grafo (082:RF-21), que
    el modelo convertido no le pasa todavía; ``resolver`` lo dice al pedirlo (117:RF-4, RF-28)."""
    nombre_barra = {int(i): str(net.bus.at[i, 'name']) for i in net.bus.index}
    kv = {nombre_barra[i]: float(net.bus.at[i, 'vn_kv']) for i in net.bus.index}
    nodos: dict[str, dict[str, Any]] = {n: {'kv': kv[n], 'p_mw': 0.0, 'q_mvar': 0.0} for n in sorted(kv)}
    for i in net.load.index:
        if not bool(net.load.at[i, 'in_service']):
            continue
        d = nodos[nombre_barra[int(net.load.at[i, 'bus'])]]
        escala = float(net.load.at[i, 'scaling'] or 1.0) if 'scaling' in net.load else 1.0
        d['p_mw'] += float(net.load.at[i, 'p_mw']) * escala
        d['q_mvar'] += float(net.load.at[i, 'q_mvar']) * escala
    for i in net.shunt.index:
        if not bool(net.shunt.at[i, 'in_service']):
            continue
        d = nodos[nombre_barra[int(net.shunt.at[i, 'bus'])]]
        # pandapower: ``q_mvar`` negativo es capacitivo. En el grafo, ``banco_q_mvar`` es lo que da el banco a 1 p.u. y la
        # ``q_mvar`` del nodo es la neta (``muestra_radial.muestra``).
        banco = -float(net.shunt.at[i, 'q_mvar'])
        d['banco_q_mvar'] = float(d.get('banco_q_mvar') or 0.0) + banco
        d['q_mvar'] -= banco
        if float(net.shunt.at[i, 'p_mw'] or 0.0):
            d['banco_p_mw'] = float(d.get('banco_p_mw') or 0.0) + float(net.shunt.at[i, 'p_mw'])
    ramas: list[dict[str, Any]] = []
    # Las maniobras de tramo: un tramo con una maniobra abierta queda abierto, como en DIgSILENT.
    abiertas_de_linea = {int(net.switch.at[i, 'element']) for i in net.switch.index
                         if net.switch.at[i, 'et'] == 'l' and not bool(net.switch.at[i, 'closed'])}
    omega = 2.0 * math.pi * frecuencia_hz
    for i in net.line.index:
        largo = float(net.line.at[i, 'length_km'])
        paralelo = float(net.line.at[i, 'parallel'] or 1.0) if 'parallel' in net.line else 1.0
        b_s = omega * float(net.line.at[i, 'c_nf_per_km'] or 0.0) * 1e-9 * largo * paralelo
        rama = {'id': str(net.line.at[i, 'name']), 'clase': CLASE_LINEA,
                'desde': nombre_barra[int(net.line.at[i, 'from_bus'])], 'hasta': nombre_barra[int(net.line.at[i, 'to_bus'])],
                'r_ohm': float(net.line.at[i, 'r_ohm_per_km']) * largo / paralelo,
                'x_ohm': float(net.line.at[i, 'x_ohm_per_km']) * largo / paralelo,
                'inom_ka': float(net.line.at[i, 'max_i_ka']) * paralelo, 'km': largo,
                'cerrada': bool(net.line.at[i, 'in_service']) and int(i) not in abiertas_de_linea}
        if b_s:
            rama['y_desde_s'] = rama['y_hasta_s'] = (0.0, b_s / 2.0)
        ramas.append(rama)
    for i in net.trafo.index:
        sn = float(net.trafo.at[i, 'sn_mva'])
        u_alta, u_baja = float(net.trafo.at[i, 'vn_hv_kv']), float(net.trafo.at[i, 'vn_lv_kv'])
        zb = u_alta ** 2 / sn
        vk, vkr = float(net.trafo.at[i, 'vk_percent']), float(net.trafo.at[i, 'vkr_percent'])
        r_ohm = vkr / 100.0 * zb
        x_ohm = math.sqrt(max(vk ** 2 - vkr ** 2, 0.0)) / 100.0 * zb
        rama = {'id': str(net.trafo.at[i, 'name']), 'clase': CLASE_TRAFO,
                'desde': nombre_barra[int(net.trafo.at[i, 'hv_bus'])], 'hasta': nombre_barra[int(net.trafo.at[i, 'lv_bus'])],
                'u_desde_kv': u_alta, 'u_hasta_kv': u_baja, 'sn_mva': sn, 'r_ohm': r_ohm, 'x_ohm': x_ohm,
                'inom_ka': sn / (math.sqrt(3.0) * u_alta), 'cerrada': bool(net.trafo.at[i, 'in_service'])}
        # La rama magnetizante en el lado de alta, en siemens a su tensión (115:RF-7 b): G de las pérdidas en vacío y B de
        # la corriente de vacío. Inductiva: consume reactiva, como en DIgSILENT.
        g = float(net.trafo.at[i, 'pfe_kw'] or 0.0) / 1000.0 / u_alta ** 2
        y = float(net.trafo.at[i, 'i0_percent'] or 0.0) / 100.0 * sn / u_alta ** 2
        if g or y:
            rama['y_desde_s'] = (g, -math.sqrt(max(y ** 2 - g ** 2, 0.0)))
        ramas.append(rama)
    for i in net.switch.index:
        if net.switch.at[i, 'et'] != 'b':
            continue
        ramas.append({'id': str(net.switch.at[i, 'name']), 'clase': CLASE_ACOPLADOR,
                      'desde': nombre_barra[int(net.switch.at[i, 'bus'])],
                      'hasta': nombre_barra[int(net.switch.at[i, 'element'])],
                      'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0, 'cerrada': bool(net.switch.at[i, 'closed'])})
    for i in net.ext_grid.index:
        cabecera = nombre_barra[int(net.ext_grid.at[i, 'bus'])]
        fuente = _nombre_fuente(alimentador, nodos)
        nodos[fuente] = {'kv': kv[cabecera], 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True,
                         'v_pu': float(net.ext_grid.at[i, 'vm_pu'])}
        ramas.append({'id': f'{alimentador}', 'clase': CLASE_ACOPLADOR, 'alimentador': alimentador, 'desde': fuente,
                      'hasta': cabecera, 'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0, 'cerrada': True})
    return {'nodos': nodos, 'ramas': ramas}


def grafo_de_modelo(model: FeederModel, alimentador: str | None = None) -> dict[str, Any]:
    """117:RF-12: el grafo del gemelo de un alimentador convertido, de su red de pandapower equilibrada (spec 057).

    ``alimentador`` es el nombre con que lo pide la web (el de la lista de la fuente y de la tabla de la máxima), que
    puede no ser el ``name`` del modelo: un TXT con ``NetworkId`` distinto del nombre del alimentador."""
    from ..oraculo import FRECUENCIA_HZ, red_pandapower

    net, _barra, informe = red_pandapower(model)
    grafo = grafo_de_red(net, alimentador or model.name, frecuencia_hz=FRECUENCIA_HZ)
    grafo['avisos'] = [h.linea() for h in informe.hallazgos]
    return grafo


def unir_grafos(grafos: Iterable[tuple[str, Mapping[str, Any]]]) -> dict[str, Any]:
    """Los grafos de varios alimentadores en una red, en el orden dado.

    Una barra que está en dos alimentadores (el extremo de un enlace normalmente abierto) entra una vez, con la demanda
    del primero que la trae, y se dice: sumarla contaría dos veces la misma carga."""
    nodos: dict[str, dict[str, Any]] = {}
    ramas: list[dict[str, Any]] = []
    vistas: set[str] = set()
    avisos: list[str] = []
    repetidas: list[str] = []
    for alimentador, g in grafos:
        for n, d in (g.get('nodos') or {}).items():
            if n in nodos:
                repetidas.append(n)
                continue
            nodos[n] = dict(d)
        for r in g.get('ramas') or []:
            if str(r.get('id')) in vistas:
                continue
            vistas.add(str(r.get('id')))
            ramas.append(dict(r))
        avisos.extend(f'{alimentador}: {a}' for a in g.get('avisos') or [])
    if repetidas:
        avisos.append(f'{len(repetidas)} barras en más de un alimentador, con la demanda del primero: '
                      + ', '.join(sorted(repetidas)[:5]) + ('…' if len(repetidas) > 5 else ''))
    return {'nodos': nodos, 'ramas': ramas, 'avisos': avisos}

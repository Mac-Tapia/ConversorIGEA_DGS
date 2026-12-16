"""Spec 118, RF-29: el motor abierto calcula en el mismo modo que el proyecto de DIgSILENT.

Chincha (2026-12-15): el operador pidió que el oráculo y DIgSILENT calculen igual, equilibrado o desbalanceado. El
oráculo elegía por fases solo porque el grafo traía letras, y un proyecto con ``iopt_net`` = 0 en su ComLdf quedaba
juzgado con una caída de hasta (2 + Z0/Z1) veces la de DIgSILENT en sus tramos monofásicos.
"""
from __future__ import annotations

import pytest

from convertersmartgrid.adaptadores.digital_twin import flujo_fases as ff
from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra, sistema_de

KV = 10.0


def _red(iopt_net):
    grafo = {'nodos': {'s': {'kv': KV, 'letras': 'ABC', 'fuente': True, 'v_pu': 1.0, 'p_mw': 0.0, 'q_mvar': 0.0},
                       'b': {'kv': KV, 'letras': 'A', 'p_mw': 0.01, 'q_mvar': 0.0,
                             'carga_fases_mw': {'A': 0.01}, 'carga_fases_mvar': {'A': 0.0}}},
             'ramas': [{'id': 'l', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'b', 'cerrada': True, 'r_ohm': 1.0,
                        'x_ohm': 1.0, 'r0_ohm': 3.0, 'x0_ohm': 3.0, 'inom_ka': 0.2, 'letras': 'A', 'fases': 1}]}
    if iopt_net is not None:
        grafo['controles'] = {'comldf': {'iopt_net': iopt_net, 'iopt_lev': 0}}
    return grafo


def test_118_rf29_equilibrado_si_el_proyecto_calcula_equilibrado():
    """118:RF-29 — con ``iopt_net`` = 0 el flujo es el Z-bus equilibrado, aunque el grafo traiga sus letras."""
    m = muestra(_red(0))
    assert m.equilibrado and m.fases is not None
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    ref = sistema_de(m).resolver(m.s_carga)
    b = m.ids.index('b')
    assert sol.motor == 'zbus' and sol.convergio
    assert sol.v[b] == pytest.approx(ref.v[b], abs=1e-12)
    assert ff.resolver_red_lote(sistema_de(m), [m.s_carga])[0].motor == 'zbus'


@pytest.mark.parametrize('iopt_net', (1, None))
def test_118_rf29_por_fases_si_desequilibrado_o_sin_dato(iopt_net):
    """118:RF-29 — con ``iopt_net`` = 1, o sin el dato, por fases: la fase sola cae (2 + Z0/Z1) veces la equilibrada."""
    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')
    m = muestra(_red(iopt_net))
    assert not m.equilibrado
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    equilibrada = muestra(_red(0))
    ref = sistema_de(equilibrada).resolver(equilibrada.s_carga)
    b = m.ids.index('b')
    assert sol.motor in ('pgm', 'dss') and sol.v_fases is not None
    assert (1.0 - sol.v_fases[b, 0]) / (1.0 - ref.v[b]) == pytest.approx(2.0 + 3.0, rel=0.01)   # Z0/Z1 = 3


def test_118_rf29_modo_del_comldf_con_valores_raros():
    """118:RF-29 — solo un 0 leído dice equilibrado; un texto o un vacío no cambian el modo de siempre."""
    for valor, esperado in ((0, True), ('0', True), (1, False), ('', False), ('x', False)):
        g = _red(None)
        g['controles'] = {'comldf': {'iopt_net': valor}}
        assert muestra(g).equilibrado is esperado, valor

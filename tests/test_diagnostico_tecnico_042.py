"""Spec 042, T111 (RF-158) — el diagnóstico con todos los problemas técnicos (interrupciones, vida útil, capacidad y
ampacidad corregida por la temperatura) y, de cada alternativa, qué problemas resuelve y cuánto mejora. Datos
inventados: un conductor viejo, caliente y al límite, un transformador lleno y un alimentador con interrupciones."""
from __future__ import annotations

import math
from datetime import datetime

import pytest

from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.aplicacion import pide
from convertersmartgrid.aplicacion import pide_diagnostico as dg
from convertersmartgrid.aplicacion.pide_diagnostico import indicadores_de_continuidad

VIDA = {'conductor_aereo': 30, 'transformador': 30}


def _alimentador(corriente_a=300.0, fab_conductor=1985, carga_kva=700.0):
    continuidad = indicadores_de_continuidad(
        [{'alimentador': 'F1', 'inicio': datetime(2026, m, 3), 'duracion_h': 2.5} for m in range(1, 9)],
        anio=2026, clientes_por_sed={'S1': 100, 'S2': 50}, alimentador_de_sed={'S1': 'F1', 'S2': 'F1'})
    return dict(
        anio=2026, t_ambiente_c=40.0, vida_util_por_tipo=VIDA, transformador_max_pct=100.0,
        lineas=[{'nombre': 'T-12', 'corriente_a': corriente_a, 'inom_a': 340.0, 't_max_c': 75.0, 't_ref_c': 25.0}],
        equipos=[{'nombre': 'T-12', 'tipo': 'conductor_aereo', 'anio_fabricacion': fab_conductor},
                 {'nombre': 'S1', 'tipo': 'transformador', 'anio_fabricacion': 2015}],
        transformadores=[{'nombre': 'S1', 'kva': 630.0, 'carga_kva': carga_kva}],
        continuidad=continuidad, tolerancia={'saifi': 6.0, 'saidi': 15.0})


def test_042_rf158_la_ampacidad_se_corrige_por_la_temperatura_ambiente():
    """042:RF-158 — 340 A a 25 °C con el conductor a 75 °C: a 40 °C admite 340·√(35/50) ≈ 284,5 A; más calor, menos."""
    i40 = pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=40.0)
    assert i40 == pytest.approx(340.0 * math.sqrt(35 / 50))
    assert pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=25.0) == 340.0
    assert pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=80.0) == 0.0
    with pytest.raises(pide.PideError, match='temperatura máxima'):
        pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=20.0, t_ambiente_ref_c=25.0, t_ambiente_c=30.0)


def test_042_rf158_el_diagnostico_da_todos_los_problemas_tecnicos():
    """042:RF-158 — 300 A no sobrecargan el conductor de 340 A, pero a 40 °C pasan su admisible; tiene 41 años con una
    vida útil de 30; el transformador lleva el 111 %; y 8 interrupciones de 2,5 h dan SAIFI 8 y SAIDI 20 sobre su
    tolerancia. Lo que falta para juzgar no se supone: se anota."""
    problemas, avisos = dg.problemas_tecnicos(**_alimentador())
    tipos = {(p.tipo, p.elemento) for p in problemas}
    assert tipos == {('ampacidad', 'T-12'), ('vida_util', 'T-12'), ('capacidad', 'S1'), ('confiabilidad', 'F1')}
    amp = next(p for p in problemas if p.tipo == 'ampacidad')
    assert amp.valor == 300.0 and amp.limite == pytest.approx(340.0 * math.sqrt(35 / 50), abs=1e-3)
    assert next(p for p in problemas if p.tipo == 'vida_util').valor == 41.0
    assert sorted(p.evidencia.split()[0] for p in problemas if p.tipo == 'confiabilidad') == ['SAIDI', 'SAIFI']
    assert not avisos
    _p, avisos = dg.problemas_tecnicos(anio=2026, lineas=[{'nombre': 'X', 'corriente_a': 10.0, 'inom_a': 100.0}],
                                         equipos=[{'nombre': 'R', 'tipo': 'reconectador', 'anio_fabricacion': 1990}],
                                         t_ambiente_c=40.0, vida_util_por_tipo=VIDA)
    assert _p == [] and any('t_max_c' in a for a in avisos) and any("'reconectador'" in a for a in avisos)


def test_042_rf158_cada_alternativa_dice_que_resuelve_y_cuanto_mejora():
    """042:RF-158 — la terna nueva baja la corriente del tramo a 150 A y lo renueva: resuelve la ampacidad y la vida
    útil; el transformador y las interrupciones quedan. La mejora de la ampacidad es hasta el límite del peor
    (300 − 284,5 A); y la alternativa la lleva consigo en la escalera."""
    sin, _ = dg.problemas_tecnicos(**_alimentador())
    con, _ = dg.problemas_tecnicos(**_alimentador(corriente_a=150.0, fab_conductor=2026))
    m = pide.mejora_por_alternativa(sin, con)
    assert m['resuelve'] == ['ampacidad en T-12', 'vida_util en T-12'] and m['nuevos'] == []
    assert set(m['quedan']) == {'capacidad en S1', 'confiabilidad en F1'}
    assert m['indicadores']['ampacidad']['despues'] is None
    assert m['indicadores']['ampacidad']['mejora'] == pytest.approx(300.0 - 340.0 * math.sqrt(35 / 50), abs=1e-3)
    assert m['indicadores']['capacidad']['mejora'] == 0.0
    tension = pide.mejora_por_alternativa([pide.Problema('tension', 'B1', 0.92, 0.95, 'caida_de_tension', '')],
                                          [pide.Problema('tension', 'B1', 0.94, 0.95, 'caida_de_tension', '')])
    assert tension['indicadores']['tension']['mejora'] == pytest.approx(0.02) and tension['quedan'] == ['tension en B1']
    op = {'nombre': 'terna', 'escalones': ('terna',), 'maxima': True, 'fraccion': 1.0, 'motivos': [],
          'costo': {'costo_anual': 100.0, 'inversion': 1000.0}, 'mejora': m}
    p = eo.parametros({'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005,
                                    'tolerancia_carga_pct': 1.0},
                       'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30},
                       'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}})
    assert eo.elegir([op], p)['alternativas'][0]['mejora'] == m

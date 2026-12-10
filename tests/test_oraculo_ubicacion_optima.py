"""087:RF-92 a RF-94 — el oráculo ubica bancos y reguladores en la troncal, y dice hasta dónde llegó su escalera.

Ica (2026-12-09), SM218: el regulador quedó fuera por un camino de 14,8 km (el umbral, 15 km), el valle comprobado con un
banco en cada barra de las cargas a la vez dejó la búsqueda sin bancos, y el oráculo dijo «ninguna variante cumple»
sin haber pasado de la terna. Usuario: «el oráculo debe aplicar la ubicación óptima de bancos en la troncal y de los
reguladores de tensión en la troncal».
"""
from __future__ import annotations

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.aplicacion import escalera_optima as eo
from test_optimizacion_oraculo import TIPOS, _id, _p
from test_valle import _puntos


def _cadena(n: int = 5, *, r: float = 1.2, x: float = 0.9, mw: float = 0.35):
    """S a 10 kV y la troncal T1…Tn hasta N1…Nn, con carga en cada barra: la tensión cae a lo largo."""
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0}}
    ramas = []
    previo = 'S'
    for i in range(1, n + 1):
        nodos[_id(f'N{i}', 'ElmTerm')] = {'kv': 10.0, 'p_mw': mw, 'q_mvar': mw * 0.3, 'fuente': False}
        ramas.append({'id': _id(f'T{i}', 'ElmLne'), 'desde': _id(previo, 'ElmTerm'), 'hasta': _id(f'N{i}', 'ElmTerm'),
                      'r_ohm': r, 'x_ohm': x, 'inom_ka': 0.3, 'largo_km': 1.0, 'cerrada': True})
        previo = f'N{i}'
    return {'nodos': nodos, 'ramas': ramas}


def _troncal(n: int = 5):
    return [{'nombre': f'T{i}', 'largo_m': 1000.0, 'corriente_a': 60.0, 'desde': 'S' if i == 1 else f'N{i - 1}',
             'hasta': f'N{i}', 'hasta_trifasica': True} for i in range(1, n + 1)]


def test_087_rf92_el_regulador_va_donde_el_oraculo_mide_la_mejor_tension():
    """087:RF-92 — cada tramo de la troncal se prueba (salvo el de la cabecera) y quedan las ubicaciones con la tensión
    mínima más alta, las que cumplen primero; es lo mismo que medir uno a uno."""
    ora = oo.Oraculo(_cadena(), [])
    p = _p(tension_min_pu=0.97, margen_sin_tasa_perfil=1.0)
    assert ora.medir([], 0).v_min < p.tension_min_pu
    r = oo.reguladores_optimos(ora, 'F1', 10.0, _troncal(), p, cuantos=2)
    assert r['probados'] == 4                                       # T2…T5: el primero sale de la cabecera
    a_mano = []
    for t in _troncal()[1:]:
        v = eo.regulador_en_tramo('F1', 10.0, t, p)
        e = ora.evaluar(v.obras, 0, p, (), 'F1')
        a_mano.append((not oo._cumple_en(e, p), -float(e['v_min']), t['nombre']))
    esperados = [n for *_x, n in sorted(a_mano)[:2]]
    assert [m['tramo'] for m in r['mejores']] == esperados
    assert [v.obras[0]['tramo'] for v in r['variantes']] == esperados


def test_087_rf92_el_regulador_medido_entra_aunque_el_camino_sea_corto():
    """087:RF-92 — con las ubicaciones del oráculo, el regulador entra en la escalera bajo ``regulador_min_km`` y se dice;
    sin ellas, 042:RF-49 sigue: un camino corto no lo plantea."""
    p = _p(regulador_min_km=15.0, margen_sin_tasa_perfil=1.0)
    regulador = eo.regulador_en_tramo('F1', 10.0, _troncal()[2], p)
    vs, av = eo.variantes('F1', 10.0, _troncal(), [], [], p, banco_kvar=None, reguladores=[regulador])
    assert any(v.escalones == ('regulador',) and v.obras[0]['tramo'] == 'T3' for v in vs)
    assert any('el regulador entra en la ubicación que el oráculo midió' in a for a in av)
    vs, av = eo.variantes('F1', 10.0, _troncal(), [], [], p, banco_kvar=None)
    assert not any('regulador' in v.escalones for v in vs)
    assert any('sin regulador: es para más de' in a for a in av)


def test_087_rf93_el_valle_barra_por_barra():
    """087:RF-93 — los módulos que admite el valle en cada barra son los del banco solo en ella; con todas a la vez
    admite menos, y no por eso las demás quedan sin bancos."""
    ora = oo.Oraculo(_cadena(mw=0.0), [], tipos=TIPOS)
    p = _p(tension_max_pu=1.02)
    barras = ['N2', 'N3', 'N5']
    por_barra = oo.modulos_en_valle_por_barra(ora, barras, 300.0, _puntos(1.0), p, tope=12)
    assert por_barra == {b: oo.modulos_en_valle(ora, [b], 300.0, _puntos(1.0), p, tope=12)['modulos'] for b in barras}
    juntas = oo.modulos_en_valle(ora, barras, 300.0, _puntos(1.0), p, tope=12)['modulos']
    assert juntas < max(por_barra.values()) and por_barra['N2'] > por_barra['N5']
    assert oo.modulos_en_valle_por_barra(ora, barras, None, _puntos(1.0), p) == {}


def test_087_rf93_bancos_en_barras_trifasicas_de_la_troncal_y_los_caminos():
    """087:RF-93 — las candidatas son las barras de llegada trifásicas de la troncal y de los caminos que existen sin
    las cargas nuevas; una monofásica o una NODE_T_ de la carga no entra."""
    from convertersmartgrid.presentacion.web import services

    tramos = [{'nombre': 'T1', 'hasta': 'A', 'hasta_trifasica': True},
              {'nombre': 'T2', 'hasta': 'B', 'hasta_trifasica': False},
              {'nombre': 'R1', 'hasta': 'C', 'fases': 3}, {'nombre': 'R2', 'hasta': 'D', 'fases': 1},
              {'nombre': 'R3', 'hasta': 'NODE_T_X', 'fases': 3}, {'nombre': 'T1', 'hasta': 'A', 'hasta_trifasica': True}]
    assert services._barras_trifasicas_de(tramos, ['A', 'B', 'C', 'D']) == ['A', 'C']


def test_087_rf94_sin_eleccion_dice_hasta_donde_llego_y_que_sigue():
    """087:RF-94 — «ninguna variante cumple» parecía el final de la escalera: dice lo que probó, la más cercana y que
    DIgSILENT sigue con la transferencia, el nivel, la obra integral, el alimentador nuevo o la SET nueva."""
    vs = [eo.Variante('sección X', ('seccion',), [], {}), eo.Variante('terna Y', ('terna',), [], {})]
    texto = oo._sin_eleccion(oo.Alimentador('F1', vs, lambda v, x: 1.0),
                             {'tabla': [{'nombre': 'terna Y', 'v_min': 0.9312}]})
    assert 'ninguna de sus 2 variantes de sección, terna cumple con el oráculo' in texto
    assert 'la más cercana, terna Y, deja 0.931 p.u.' in texto
    assert texto.endswith('alimentador nuevo o SET nueva')

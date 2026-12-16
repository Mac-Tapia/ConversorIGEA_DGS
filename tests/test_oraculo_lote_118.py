"""El oráculo evalúa en lote las variantes de una generación de la búsqueda global (spec 118, RF-12 y T17).

Chincha (2026-12-15): la escalera medía variante a variante; la búsqueda global pide decenas por generación. El lote debe
decir exactamente lo mismo que :meth:`Oraculo.evaluar` de cada una (la búsqueda y la escalera no pueden discrepar) con
menos llamadas al resolvedor.
"""
from __future__ import annotations

import random

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.aplicacion import busqueda_global_obras as bg
from convertersmartgrid.aplicacion.escalera_optima import Parametros

PREFIJO = 'Red:\\Proy\\'


def _id(nombre: str, clase: str) -> str:
    return f'{clase}:{PREFIJO}{nombre}.{clase}'


def _grafo(rng: random.Random):
    """Una troncal S–A–B–C sorteada, con la carga nueva en C."""
    r, x = rng.uniform(1.5, 3.0), rng.uniform(1.0, 2.5)
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0}}
    for n in 'ABC':
        nodos[_id(n, 'ElmTerm')] = {'kv': 10.0, 'p_mw': rng.uniform(0.1, 0.4), 'q_mvar': rng.uniform(0.02, 0.1),
                                    'fuente': False}
    ramas = []
    for i, (a, b) in enumerate([('S', 'A'), ('A', 'B'), ('B', 'C')], start=1):
        ramas.append({'id': _id(f'T{i}', 'ElmLne'), 'desde': _id(a, 'ElmTerm'), 'hasta': _id(b, 'ElmTerm'),
                      'r_ohm': r, 'x_ohm': x, 'inom_ka': 0.3, 'largo_km': 2.0, 'cerrada': True})
    nueva = {'variacion': 'Carga_X', 'nodo': _id('C', 'ElmTerm'), 'p_mw': rng.uniform(0.5, 1.2), 'q_mvar': 0.2}
    nodos[nueva['nodo']]['p_mw'] += nueva['p_mw']
    nodos[nueva['nodo']]['q_mvar'] += nueva['q_mvar']
    return {'nodos': nodos, 'ramas': ramas}, nueva


def _p() -> Parametros:
    return Parametros(cumplimiento=0.95, sorteos=4, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                      max_variantes=40, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                      cargabilidad_max_pct=100.0)


VARIANTES = [
    [],
    [{'clase': 'condensador', 'barra': 'C', 'q_kvar': 300.0}],
    [{'clase': 'condensador', 'barra': 'C', 'q_kvar': 600.0}],
    [{'clase': 'condensador', 'barra': 'B', 'q_kvar': 450.0}],
    [{'clase': 'terna', 'tramos': ['T1', 'T2']}],
    [{'clase': 'terna', 'tramos': ['T1', 'T2', 'T3']}, {'clase': 'condensador', 'barra': 'C', 'q_kvar': 300.0}],
]


@pytest.mark.parametrize('semilla', [1, 5, 9, 13])
def test_118_rf12_lote_igual_que_uno_a_uno(semilla):
    """118:RF-12 — ``evaluar_lote`` da, variante a variante, lo mismo que ``evaluar``, con sorteos."""
    rng = random.Random(semilla)
    grafo, nueva = _grafo(rng)
    factores = [rng.uniform(0.4, 1.0) for _ in range(3)]
    p = _p()
    uno = [oo.Oraculo(grafo, [nueva]).evaluar(v, 1, p, factores=factores) for v in VARIANTES]
    lote = oo.Oraculo(grafo, [nueva]).evaluar_lote(VARIANTES, 1, p, factores=factores)
    assert len(lote) == len(uno)
    for a, b in zip(uno, lote, strict=True):
        assert a['maxima'] == b['maxima'] and a['motivos'] == b['motivos']
        assert (a['fraccion'] is None) == (b['fraccion'] is None)
        if a['fraccion'] is not None:
            assert a['fraccion'] == pytest.approx(b['fraccion'])
        assert a['v_min'] == pytest.approx(b['v_min'], abs=1e-9)
        assert a['perdidas_kw'] == pytest.approx(b['perdidas_kw'], rel=1e-9, abs=1e-9)


@pytest.mark.parametrize('semilla', [3, 11])
def test_118_rf12_lote_con_factores_por_alimentador(semilla):
    """118:RF-12 — con el factor de cada sorteo por alimentador (un ``dict``, como los pasa la web), el lote no confunde
    ese ``dict`` con los argumentos por nombre y dice lo mismo que ``evaluar``. Chincha (2026-12-16): «_pedido() got an
    unexpected keyword argument 'CA101'» en cada «Con proyecto» con la búsqueda en sombra."""
    rng = random.Random(semilla)
    grafo, nueva = _grafo(rng)
    factores = [{'CA101': rng.uniform(0.4, 1.0), 'CA105': rng.uniform(0.4, 1.0)} for _ in range(3)]
    p = _p()
    uno = [oo.Oraculo(grafo, [nueva]).evaluar(v, 1, p, factores=factores) for v in VARIANTES]
    lote = oo.Oraculo(grafo, [nueva]).evaluar_lote(VARIANTES, 1, p, factores=factores)
    for a, b in zip(uno, lote, strict=True):
        assert a['maxima'] == b['maxima'] and (a['fraccion'] is None) == (b['fraccion'] is None)
        if a['fraccion'] is not None:
            assert a['fraccion'] == pytest.approx(b['fraccion'])


def test_118_rf12_lote_vacio():
    """118:RF-12 — sin variantes, sin flujos."""
    grafo, nueva = _grafo(random.Random(2))
    assert oo.Oraculo(grafo, [nueva]).evaluar_lote([], 1, _p()) == []


@pytest.mark.parametrize('m, esperado', [
    ({'maxima': True, 'fraccion': 1.0}, True),
    ({'maxima': True, 'fraccion': 0.9}, False),
    ({'maxima': True, 'fraccion': None}, False),
    ({'maxima': True, 'fraccion': 1.0, 'valle': False}, False),
    ({'maxima': False, 'fraccion': 1.0}, False),
])
def test_118_rf12_cumple_como_la_escalera(m, esperado):
    """118:RF-12, RF-13 — la búsqueda pide la fracción de sorteos y el valle, como ``escalera_optima.elegir``."""
    assert bg.cumple_como_la_escalera(m, 0.95) is esperado


def test_118_rf12_evaluador_de_oraculo_con_la_busqueda():
    """118:RF-10, RF-12 — la búsqueda global sobre el oráculo real: elige la más barata que cumple, como la fuerza bruta."""
    grafo, nueva = _grafo(random.Random(21))
    p = _p()
    familias = [
        bg.Familia('F1', 'bancos', (bg.Candidata('Banco 300', 1.0, obras=({'clase': 'condensador', 'barra': 'C',
                                                                            'q_kvar': 300.0},)),
                                    bg.Candidata('Banco 600', 1.6, obras=({'clase': 'condensador', 'barra': 'C',
                                                                            'q_kvar': 600.0},)))),
        bg.Familia('F1', 'terna', (bg.Candidata('Terna T1-T2', 5.0, obras=({'clase': 'terna', 'tramos': ['T1', 'T2']},),
                                                tramos=('T1', 'T2')),
                                   bg.Candidata('Terna T1-T3', 7.0, obras=({'clase': 'terna',
                                                                            'tramos': ['T1', 'T2', 'T3']},),
                                                tramos=('T1', 'T2', 'T3')))),
    ]
    ora = oo.Oraculo(grafo, [nueva])
    r = bg.buscar(familias, bg.evaluador_de_oraculo(ora, 1, p, factores=[0.6, 0.9]), poblacion=12, generaciones=6,
                  semilla=3)
    # La fuerza bruta con el mismo criterio.
    todas = []
    for g in [(a, b) for a in range(3) for b in range(3)]:
        sel = bg.decodificar(familias, g)
        m = ora.evaluar(sel.obras(), 1, p, factores=[0.6, 0.9])
        if bg.cumple_como_la_escalera(m, p.cumplimiento):
            todas.append(sel.costo_anual)
    if todas:
        assert r.mas_barata is not None and r.mas_barata.costo_anual == pytest.approx(min(todas))
    else:
        assert r.mas_barata is None

"""Sorteos de la cadena de Markov con una secuencia de Sobol (spec 118, RF-17).

Los 98 % de sorteos que pasan en Chincha se midieron con sorteos simples: con pocos sorteos quedan huecos en el año y
un instante malo puede no salir. La secuencia de Sobol mueve la misma cadena con menos huecos; la vía «aleatorio» se
queda igual para reproducir lo ya medido en DIgSILENT con su semilla.
"""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo


def _curva(semilla: int, horas: int = 24 * 60):
    """Una curva sintética de dos alimentadores con un ciclo diario y ruido sorteado."""
    rng = random.Random(semilla)
    curva = []
    for h in range(horas):
        base = 0.55 + 0.4 * (1 if 18 <= h % 24 <= 22 else 0) + rng.uniform(-0.1, 0.1)
        curva.append((h, {'A1': 1000 * base, 'A2': 800 * (base + rng.uniform(-0.05, 0.05))}))
    return curva


@pytest.mark.parametrize('semilla', [1, 7, 23, 101])
def test_118_rf17_sobol_es_determinista_y_valido(semilla):
    """118:RF-17 — con la misma semilla, los mismos sorteos; cada uno es un instante real de su nivel."""
    curva = _curva(semilla)
    maximas = {'A1': 1000.0, 'A2': 800.0}
    a = oo.sorteos_markov(curva, maximas, n=64, semilla=semilla, secuencia='sobol')
    b = oo.sorteos_markov(curva, maximas, n=64, semilla=semilla, secuencia='sobol')
    assert a == b
    assert len(a['sorteos']) == 64
    instantes = {str(t) for t, _ in curva}
    assert all(s['instante'] in instantes for s in a['sorteos'])
    assert all(0 <= s['nivel'] < a['niveles'] for s in a['sorteos'])


@pytest.mark.parametrize('semilla', [3, 11, 47])
def test_118_rf17_aleatorio_igual_que_antes(semilla):
    """118:RF-17 — la vía «aleatorio» (por defecto) da lo mismo que el código de antes con la misma semilla."""
    curva = _curva(semilla)
    maximas = {'A1': 1000.0, 'A2': 800.0}
    por_defecto = oo.sorteos_markov(curva, maximas, n=40, semilla=semilla)
    explicito = oo.sorteos_markov(curva, maximas, n=40, semilla=semilla, secuencia='aleatorio')
    assert por_defecto == explicito
    # Lo de antes, reproducido a mano con la cadena que devuelve: arranque y transiciones con random.choices.
    rng = random.Random(semilla)
    niveles = por_defecto['niveles']
    e = rng.choices(range(niveles), weights=por_defecto['estacionaria'])[0]
    assert por_defecto['sorteos'][0]['nivel'] == e


def test_118_rf17_sobol_cubre_los_niveles_mejor_o_igual():
    """118:RF-17 — con pocos sorteos, Sobol deja la frecuencia de cada nivel más cerca de la estacionaria."""
    error_sobol = error_simple = 0.0
    for semilla in range(20):
        curva = _curva(semilla)
        maximas = {'A1': 1000.0, 'A2': 800.0}
        for secuencia in ('sobol', 'aleatorio'):
            r = oo.sorteos_markov(curva, maximas, n=32, semilla=semilla, secuencia=secuencia)
            cuenta = [0] * r['niveles']
            for s in r['sorteos']:
                cuenta[s['nivel']] += 1
            err = sum(abs(c / 32 - p) for c, p in zip(cuenta, r['estacionaria'], strict=True))
            if secuencia == 'sobol':
                error_sobol += err
            else:
                error_simple += err
    assert error_sobol <= error_simple * 1.05


def test_118_rf17_elegir_como_choices():
    """118:RF-17 — ``_elegir`` reparte un uniforme por tramos acumulados, como random.choices."""
    pesos = [0.2, 0.5, 0.3]
    assert oo._elegir(0.0, pesos) == 0
    assert oo._elegir(0.19, pesos) == 0
    assert oo._elegir(0.21, pesos) == 1
    assert oo._elegir(0.69, pesos) == 1
    assert oo._elegir(0.71, pesos) == 2
    assert oo._elegir(0.999999, pesos) == 2

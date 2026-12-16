"""El expreso que se lleva una rama de conductor delgado la refuerza antes de ir a la SET nueva (spec 118, RF-26).

Chincha (2026-12-15): el expreso de un alimentador llegaba a la entrada de su rama, y las cargas nuevas seguían
colgando de kilómetros de conductor delgado; el flujo no convergía con ningún conductor de la troncal y la zona saltaba a
la SET nueva.
"""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.dominio.diagnostico_obras import refuerzo_de_rama_trasladada

RUTA = 'Network Model.IntPrjfolder\\Network Data.IntPrjfolder\\Red.ElmNet\\'


def _t(nombre):
    return f'ElmTerm:{RUTA}{nombre}.ElmTerm'


def _linea(nombre, a, b, km, rline):
    return {'id': f'ElmLne:{RUTA}{nombre}.ElmLne', 'clase': 'ElmLne', 'desde': _t(a), 'hasta': _t(b), 'cerrada': True,
            'km': km, 'r_ohm': km * rline, 'tipo': {'rline': rline}}


def _red(rng: random.Random):
    """Un nodo de expreso N0 con una rama en árbol sorteada; algunas líneas gruesas y otras delgadas."""
    ramas, barras = [], ['N0']
    for i in range(1, rng.randint(8, 30)):
        padre = rng.choice(barras)
        rline = rng.choice([0.125, 0.25, 0.663, 1.2])
        ramas.append(_linea(f'L{i}', padre, f'N{i}', rng.uniform(0.05, 1.5), rline))
        barras.append(f'N{i}')
    # Lo que no se refuerza nunca: un acoplador y una línea abierta que llega a otra rama.
    ramas.append({'id': f'ElmCoup:{RUTA}SW_X.ElmCoup', 'clase': 'ElmCoup', 'desde': _t(barras[-1]), 'hasta': _t('NX'),
                  'cerrada': True})
    ramas.append({**_linea('ABIERTA', 'NX', 'N0', 0.3, 0.663), 'cerrada': False})
    return ramas, barras


def _camino(ramas, origen, destino):
    """Las líneas cerradas de origen a destino, por fuerza bruta sobre el árbol."""
    ady = {}
    for r in ramas:
        if r.get('cerrada', True) is False:
            continue
        a, b = r['desde'].split('\\')[-1][:-8], r['hasta'].split('\\')[-1][:-8]
        ady.setdefault(a, []).append((b, r))
        ady.setdefault(b, []).append((a, r))
    pila = [(origen, [])]
    vistos = {origen}
    while pila:
        n, cam = pila.pop()
        if n == destino:
            return cam
        for m, r in ady.get(n, []):
            if m not in vistos:
                vistos.add(m)
                pila.append((m, cam + [r]))
    return []


@pytest.mark.parametrize('semilla', [1, 4, 9, 16, 25, 36])
def test_118_rf26_solo_las_lineas_del_camino_mas_delgadas_que_la_troncal(semilla):
    """118:RF-26 — del nodo del expreso a cada carga nueva, las líneas con más Ω/km que la troncal, sin repetir."""
    rng = random.Random(semilla)
    ramas, barras = _red(rng)
    nuevas = rng.sample(barras[1:], k=min(3, len(barras) - 1))
    elegidas = refuerzo_de_rama_trasladada(ramas, 'N0', nuevas, r_ohm_km_troncal=0.125)
    esperadas = []
    for b in nuevas:
        for r in _camino(ramas, 'N0', b):
            nombre = r['id'].split('\\')[-1][:-7]
            if r['clase'] == 'ElmLne' and r['tipo']['rline'] > 0.125 and nombre not in esperadas:
                esperadas.append(nombre)
    assert set(elegidas) == set(esperadas)
    assert len(elegidas) == len(set(elegidas))
    assert 'ABIERTA' not in elegidas and 'SW_X' not in elegidas


def test_118_rf26_el_caso_de_chincha():
    """118:RF-26 — la rama de 0,663 Ω/km hasta la carga lejana se refuerza; la línea ya gruesa y la del ramal sin carga
    nueva, no."""
    ramas = [_linea('A', 'N0', 'N1', 0.15, 0.663), _linea('B', 'N1', 'N2', 0.7, 0.663),
             _linea('C', 'N2', 'N3', 1.3, 0.125), _linea('D', 'N3', 'PREDIO', 1.19, 0.663),
             _linea('RAMAL', 'N1', 'OTRA', 2.0, 0.663)]
    assert refuerzo_de_rama_trasladada(ramas, _t('N0'), [_t('PREDIO')], r_ohm_km_troncal=0.125) == ['A', 'B', 'D']
    assert refuerzo_de_rama_trasladada(ramas, 'N0', ['PREDIO']) == ['A', 'B', 'C', 'D']


def test_118_rf26_carga_fuera_de_la_rama():
    """118:RF-26 — una barra que no cuelga del nodo del expreso no pide ningún refuerzo."""
    ramas = [_linea('A', 'N0', 'N1', 0.5, 0.663)]
    assert refuerzo_de_rama_trasladada(ramas, 'N0', ['LEJOS'], r_ohm_km_troncal=0.125) == []

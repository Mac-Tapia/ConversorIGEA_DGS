"""Crecimiento del proyecto existente con su banda del 10 al 90 % (spec 118, RF-18 y RF-19).

Todo sintético y sorteado con semilla: número de alimentadores, nombres, filas de la proyección, máximas de cabecera y
cargas en bloque. Ningún nombre de alimentador, sistema ni empresa (118:RF-23).
"""
from __future__ import annotations

import math
import random

import pytest

from convertersmartgrid.aplicacion.crecimiento_existente import (
    BANDA_BOOTSTRAP, BANDA_PROYECCION, BANDA_SIN_SERIE, ORIGEN_CABECERA, ORIGEN_MANUAL, ORIGEN_PROYECCION,
    ORIGEN_VEGETATIVO, CrecimientoError, crecimiento_del_existente, factores_del_escenario,
)

SEMILLAS = (3, 17, 2026, 90210)


def _nombre(rnd: random.Random) -> str:
    return ''.join(rnd.choice('ABCDEFGHJKLMNPQRSTUVWXYZ') for _ in range(2)) + str(rnd.randrange(100, 999))


def _nombres(rnd: random.Random, n: int) -> list[str]:
    salida: set[str] = set()
    while len(salida) < n:
        salida.add(_nombre(rnd))
    return sorted(salida)


def _filas(rnd: random.Random, alimentador: str, anios: int, *, con_banda: bool, tasa: float) -> list[dict]:
    """Filas como las de ``proyectar`` (031): varias cargas, ``anio`` 1..N, P y su banda del 5 al 95 %."""
    filas = []
    for c in range(rnd.randint(1, 5)):
        base = rnd.uniform(50, 900)
        for k in range(1, anios + 1):
            p = base * (1 + tasa) ** k * rnd.uniform(.98, 1.02)
            ancho = rnd.uniform(.03, .15) * math.sqrt(k)
            filas.append({'alimentador': alimentador, 'carga': f'{alimentador}-{c}', 'anio': k, 'p_kw': round(p, 3),
                          'p_q05_kw': round(p * (1 - ancho), 3) if con_banda else None,
                          'p_q95_kw': round(p * (1 + ancho), 3) if con_banda else None})
    return filas


def _maximas(rnd: random.Random, anios: list[int], tasa: float) -> dict[int, dict[int, float]]:
    base = rnd.uniform(800, 6000)
    return {a: {m: base * (1 + tasa) ** (a - anios[0]) * (1 + .15 * math.sin(m)) * rnd.uniform(.95, 1.05)
                for m in range(1, 13)} for a in anios}


def _sorteo(semilla: int) -> dict:
    """Un sistema sorteado: cada alimentador con el origen que le toca por construcción."""
    rnd = random.Random(semilla)
    nombres = _nombres(rnd, rnd.randint(1, 40))
    periodo = rnd.randint(1, 8)
    vegetativa = rnd.uniform(.01, .05)
    esperado, filas, cabecera, bloque, maximas, manuales = {}, [], {}, {}, {}, {}
    for a in nombres:
        caso = rnd.choice(('manual', 'proy_banda', 'proy_sin_banda', 'cabecera', 'bruta', 'pocos_anios', 'nada'))
        tasa = rnd.uniform(-.02, .08)
        anios = list(range(2020, 2020 + rnd.randint(2, 6)))
        if rnd.random() < .8:
            maximas[a] = _maximas(rnd, anios, tasa)
        if caso == 'manual':
            manuales[a] = round(rnd.uniform(-.05, .1), 4)
            filas += _filas(rnd, a, periodo + 1, con_banda=True, tasa=tasa)
            esperado[a] = ORIGEN_MANUAL
        elif caso.startswith('proy'):
            filas += _filas(rnd, a, periodo + 1 + rnd.randint(0, 3), con_banda=caso == 'proy_banda', tasa=tasa)
            esperado[a] = ORIGEN_PROYECCION
        elif caso in ('cabecera', 'bruta', 'pocos_anios'):
            anios = [2020, 2020 + (rnd.randint(2, 5) if caso != 'pocos_anios' else 1)]
            antes = rnd.uniform(800, 6000)
            despues = antes * (1 + tasa) ** (anios[1] - anios[0])
            entra = rnd.uniform(0, .3) * antes
            cabecera[a] = {'tasa': (despues / antes) ** (1 / (anios[1] - anios[0])) - 1, 'origen': 'medida',
                           'anios': anios, 'max_anterior_kw': antes, 'max_ultimo_kw': despues + entra}
            if caso != 'bruta':
                bloque[a] = entra
            esperado[a] = ORIGEN_CABECERA if caso == 'cabecera' else ORIGEN_VEGETATIVO
        else:
            esperado[a] = ORIGEN_VEGETATIVO
    return dict(nombres=nombres, periodo=periodo, vegetativa=vegetativa, esperado=esperado, filas=filas,
                cabecera=cabecera, bloque=bloque, maximas=maximas, manuales=manuales)


def _correr(s: dict, semilla: int = 0, **extra):
    return crecimiento_del_existente(s['nombres'], s['periodo'], tasa_vegetativa=s['vegetativa'], filas_proyeccion=s['filas'],
                                     modelo='modelo-x', tasas_cabecera=s['cabecera'], kw_en_bloque=s['bloque'],
                                     maximas_mensuales=s['maximas'], tasas_manuales=s['manuales'], semilla=semilla,
                                     remuestras=400, **extra)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf18_origen_de_cada_alimentador_y_aviso_para_el_registro(semilla):
    """118:RF-18 — manual, proyección, cabecera neta o vegetativa, según lo que trae cada alimentador, y lo dice."""
    s = _sorteo(semilla)
    r = _correr(s)
    assert list(r) == sorted(s['nombres'])
    for a, c in r.items():
        assert c.origen == s['esperado'][a], (semilla, a, c.aviso)
        assert c.aviso.startswith(f'{a}: ') and c.aviso.endswith('.')
        assert [f.anio for f in c.anios] == list(range(1, s['periodo'] + 1))
        if c.origen == ORIGEN_PROYECCION:
            assert c.modelo == 'modelo-x' and 'proyección' in c.aviso
        if c.origen == ORIGEN_VEGETATIVO:
            assert c.tasa == pytest.approx(s['vegetativa']) and 'vegetativo' in c.aviso


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf19_banda_ordenada_y_reproducible(semilla):
    """118:RF-19 — P10 ≤ central ≤ P90 en cada año; misma semilla, misma banda, sin importar el orden de entrada."""
    s = _sorteo(semilla)
    r = _correr(s, semilla=semilla)
    otra = _correr({**s, 'nombres': list(reversed(s['nombres']))}, semilla=semilla)
    assert r == otra
    for c in r.values():
        for f in c.anios:
            assert 0 <= f.p10 <= f.central <= f.p90
        if c.banda == BANDA_SIN_SERIE:
            assert all(f.p10 == f.central == f.p90 for f in c.anios)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf18_central_de_la_proyeccion_igual_que_el_corto_plazo(semilla):
    """118:RF-18 — el central de la proyección es el mismo factor que da ``factores_anuales_de_la_proyeccion`` (042:RF-133)."""
    from convertersmartgrid.adaptadores.proyeccion_anual import factores_anuales_de_la_proyeccion

    s = _sorteo(semilla)
    r = _correr(s)
    for a, c in r.items():
        if c.origen == ORIGEN_PROYECCION:
            ref = factores_anuales_de_la_proyeccion({'filas': s['filas']}, a, s['periodo'])
            assert ref is not None
            assert [f.central for f in c.anios] == pytest.approx([ref[k] for k in range(1, s['periodo'] + 1)])


def test_118_rf19_banda_de_la_proyeccion_llevada_al_10_y_90():
    """118:RF-19 — los cuantiles 5–95 de la proyección se estrechan con la normal al 10–90 %."""
    filas = [{'alimentador': 'F', 'anio': k, 'p_kw': 100.0 * 1.05 ** k, 'p_q05_kw': 100.0 * 1.05 ** k - 16.4485,
              'p_q95_kw': 100.0 * 1.05 ** k + 16.4485} for k in range(1, 4)]
    c = crecimiento_del_existente(['F'], 2, tasa_vegetativa=.03, filas_proyeccion=filas)['F']
    assert c.banda == BANDA_PROYECCION
    f = c.anios[0]
    p1 = 100.0 * 1.05 ** 2
    assert f.central == pytest.approx(1.05)
    assert f.p10 == pytest.approx((p1 - 12.8155) / 105.0, rel=1e-4)
    assert f.p90 == pytest.approx((p1 + 12.8155) / 105.0, rel=1e-4)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf18_nunca_la_tasa_bruta_de_la_cabecera(semilla):
    """118:RF-18 — sin lo que entró en bloque, la vegetativa; con él, la neta, topada por la vegetativa o el tope dado."""
    rnd = random.Random(semilla)
    a = _nombre(rnd)
    antes, entra = rnd.uniform(1000, 5000), rnd.uniform(100, 600)
    despues = antes * 1.02 ** 3
    medida = {'tasa': ((despues + entra) / antes) ** (1 / 3) - 1, 'origen': 'medida', 'anios': [2021, 2024],
              'max_anterior_kw': antes, 'max_ultimo_kw': despues + entra}
    bruta = crecimiento_del_existente([a], 3, tasa_vegetativa=.0346, tasas_cabecera={a: medida})[a]
    assert bruta.origen == ORIGEN_VEGETATIVO and 'bloque' in bruta.aviso
    neta = crecimiento_del_existente([a], 3, tasa_vegetativa=.0346, tasas_cabecera={a: medida}, kw_en_bloque={a: entra})[a]
    assert neta.origen == ORIGEN_CABECERA and neta.tasa == pytest.approx(.02)
    topada = crecimiento_del_existente([a], 3, tasa_vegetativa=.01, tasas_cabecera={a: medida}, kw_en_bloque={a: entra})[a]
    assert topada.tasa == pytest.approx(.01) and 'topada' in topada.aviso
    otro_tope = crecimiento_del_existente([a], 3, tasa_vegetativa=.01, tasas_cabecera={a: medida}, kw_en_bloque={a: entra},
                                          tope_cabecera=.05)[a]
    assert otro_tope.tasa == pytest.approx(.02)
    mediana = crecimiento_del_existente([a], 3, tasa_vegetativa=.0346, kw_en_bloque={a: entra},
                                        tasas_cabecera={a: {**medida, 'origen': 'mediana del sistema'}})[a]
    assert mediana.origen == ORIGEN_VEGETATIVO


def test_118_rf18_dos_anios_de_cabecera_no_bastan():
    """118:RF-18 — con dos años medidos (un solo cruce) sigue la vegetativa del perfil, salvo que se pidan menos."""
    medida = {'tasa': .15, 'origen': 'medida', 'anios': [2025, 2026], 'max_anterior_kw': 1000.0, 'max_ultimo_kw': 1150.0}
    c = crecimiento_del_existente(['F'], 2, tasa_vegetativa=.0346, tasas_cabecera={'F': medida}, kw_en_bloque={'F': 120.0})
    assert c['F'].origen == ORIGEN_VEGETATIVO and '2 años medidos' in c['F'].aviso
    c = crecimiento_del_existente(['F'], 2, tasa_vegetativa=.0346, tasas_cabecera={'F': medida}, kw_en_bloque={'F': 120.0},
                                  anios_minimos_cabecera=2)
    assert c['F'].origen == ORIGEN_CABECERA and c['F'].tasa == pytest.approx(.03)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_118_rf19_bootstrap_de_la_cabecera_se_abre_con_los_anios(semilla):
    """118:RF-19 — sin cuantiles, la banda sale del bootstrap de los residuos de la cabecera, con semilla, y se abre con k."""
    rnd = random.Random(semilla)
    a = _nombre(rnd)
    maximas = {a: _maximas(rnd, [2021, 2022, 2023], .03)}
    r1 = crecimiento_del_existente([a], 5, tasa_vegetativa=.03, maximas_mensuales=maximas, semilla=semilla)[a]
    r2 = crecimiento_del_existente([a], 5, tasa_vegetativa=.03, maximas_mensuales=maximas, semilla=semilla)[a]
    assert r1 == r2 and r1.banda == BANDA_BOOTSTRAP
    anchos = [math.log(f.p90 / f.p10) for f in r1.anios]
    assert all(x > 0 for x in anchos)
    assert anchos == sorted(anchos)
    assert anchos[-1] == pytest.approx(5 * anchos[0])


def test_118_rf19_sorteo_dentro_de_la_banda_y_escenarios():
    """118:RF-19 — el cuantil 10/50/90 da P10/central/P90, crece con ``u``, y el escenario P90 sirve a la búsqueda de obras."""
    rnd = random.Random(7)
    nombres = _nombres(rnd, 6)
    filas = [f for a in nombres for f in _filas(rnd, a, 5, con_banda=True, tasa=.04)]
    r = crecimiento_del_existente(nombres, 4, tasa_vegetativa=.03, filas_proyeccion=filas)
    for c in r.values():
        assert c.origen == ORIGEN_PROYECCION and c.banda == BANDA_PROYECCION
        for f in c.anios:
            assert c.sorteado(f.anio, .1) == pytest.approx(f.p10, rel=1e-9)
            assert c.sorteado(f.anio, .5) == pytest.approx(f.central, rel=1e-12)
            assert c.sorteado(f.anio, .9) == pytest.approx(f.p90, rel=1e-9)
            us = [i / 20 for i in range(1, 20)]
            valores = [c.sorteado(f.anio, u) for u in us]
            assert valores == sorted(valores)
    alto, central = factores_del_escenario(r, 3, 'p90'), factores_del_escenario(r, 3)
    assert set(alto) == set(nombres)
    assert all(alto[a] >= central[a] for a in nombres)
    with pytest.raises(CrecimientoError):
        factores_del_escenario(r, 3, 'p95')
    with pytest.raises(CrecimientoError):
        next(iter(r.values())).factor(99)


def test_118_rf18_proyeccion_incompleta_no_se_usa_a_medias():
    """118:RF-18 — una proyección a la que le falta un año del periodo no entra: sigue la vegetativa, y lo dice."""
    filas = [{'alimentador': 'F', 'anio': k, 'p_kw': 100.0 + k} for k in (1, 2, 4)]
    c = crecimiento_del_existente(['F'], 3, tasa_vegetativa=.03, filas_proyeccion=filas)['F']
    assert c.origen == ORIGEN_VEGETATIVO
    c = crecimiento_del_existente(['F'], 1, tasa_vegetativa=.03, filas_proyeccion=filas)['F']
    assert c.origen == ORIGEN_PROYECCION and c.anios[0].central == pytest.approx(102 / 101)
    assert c.banda == BANDA_SIN_SERIE and 'sin serie' in c.aviso


def test_118_rf18_entradas_invalidas():
    """118:RF-18 — periodo menor que un año o tasa vegetativa no finita se rechazan con su motivo."""
    with pytest.raises(CrecimientoError, match='periodo'):
        crecimiento_del_existente(['F'], 0, tasa_vegetativa=.03)
    with pytest.raises(CrecimientoError, match='vegetativa'):
        crecimiento_del_existente(['F'], 1, tasa_vegetativa=float('nan'))
    assert crecimiento_del_existente([], 3, tasa_vegetativa=.03) == {}

"""Spec 107 T75 — la proyección de las ventas de los usuarios regulados del PIT (107:RF-77 a 107:RF-81; Norma Tarifas,
arts. 3.1, 5.9.2, 6.1, 6.2 y 8.1.2.a; formatos F-104 a F-107).

Historias sintéticas sorteadas (dos semillas, dos sistemas eléctricos con nombres inventados, ventas que crecen con un
PBI y una población inventados): ningún dato de una empresa. El registro es el real (el horizonte de 30 años del num.
3.14 y la definición del Año Representativo del 3.1). Los estadísticos se cotejan con ``scipy.stats.linregress`` y con
``numpy``, calculados aparte."""
from __future__ import annotations

import importlib
import importlib.util
import math
import random
from pathlib import Path

import numpy as np
import pytest
from scipy import stats

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'
SEMILLAS = (5, 23)
REP = 2025
PRIMERO = REP - 20


def _mod():
    """El módulo de la proyección: su ausencia es la falla de la aserción, no un error de importación."""
    nombre = 'convertersmartgrid.adaptadores.pit.demanda_proyeccion'
    assert importlib.util.find_spec(nombre) is not None, \
        'el conversor no proyecta las ventas: falta convertersmartgrid.adaptadores.pit.demanda_proyeccion (107 T75)'
    return importlib.import_module(nombre)


def _historia(seed, *, atipico=None):
    rng = random.Random(seed)
    exo, ventas = {}, {}
    for a in range(PRIMERO, REP + 31):
        t = a - PRIMERO + 1
        exo[a] = {'pbi': 900 * 1.035 ** t * (1 + rng.uniform(-0.02, 0.02)), 'poblacion': 4e4 * 1.012 ** t}
    for s, f in (('SIS-SINT-1', 1.0), (f'SIS-SINT-{seed}', rng.uniform(0.2, 0.6))):
        ventas[s] = {}
        partes = (rng.uniform(0.1, 0.3), rng.uniform(0.2, 0.4))
        for a in range(PRIMERO, REP + 1):
            tot = f * 8e4 * (exo[a]['pbi'] / 900) ** 0.9 * (1 + rng.uniform(-0.015, 0.015))
            if atipico is not None and a == atipico:
                tot *= 0.7
            ventas[s][a] = {'at': tot * partes[0], 'mt': tot * partes[1], 'bt': tot * (1 - sum(partes))}
    return {'anio_representativo': REP, 'ventas': ventas, 'exogenas': exo}


def _total(ventas, s, a):
    return sum(ventas[s][a].values())


def test_107_rf77_anio_representativo_es_el_anterior_a_la_presentacion():
    """107:RF-77 — art. 3.1: «Año Representativo: Año anterior (enero a diciembre) al año que corresponde la
    presentación del estudio». Antes era un parámetro que pasaba quien llamaba, sin regla ni comprobación."""
    mod = _mod()
    reg = cargar_registro(NORMATIVA)
    anio, cita = mod.anio_representativo(reg, '2026-05-10')
    assert anio == 2025
    assert cita['regla'] == 'pit.norma_tarifas.3.1' and cita['pagina'] and cita['lineas']
    assert 'Año Representativo' in cita['cita_literal']
    assert mod.anio_representativo(reg, '2026-05-10', 2025)[0] == 2025
    with pytest.raises(PitError, match=r'2024.*2025|2025.*2024'):
        mod.anio_representativo(reg, '2026-05-10', 2024)


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf78_tendencias_con_su_ecuacion_r2_t_y_f(seed):
    """107:RF-78 — 8.1.2.a y F-106: por sistema eléctrico, los modelos tendenciales con su ecuación, su coeficiente
    de determinación (cuatro decimales) y las pruebas t y F, cotejados con ``linregress``; el F-106 sale llenado con
    ellos. Antes el conversor solo escribía lo que «daba la proyección» de otro."""
    mod = _mod()
    reg = cargar_registro(NORMATIVA)
    h = _historia(seed)
    r = mod.proyectar_ventas(reg, h, anio_0=REP)
    s = 'SIS-SINT-1'
    anios = sorted(h['ventas'][s])
    t = [a - PRIMERO + 1 for a in anios]
    y = [_total(h['ventas'], s, a) for a in anios]
    modelos = {m['forma']: m for m in r['tendencias'][s]}
    assert set(modelos) == {'lineal', 'exponencial', 'logaritmico', 'potencial'}
    for forma, x, yy in (('lineal', t, y), ('exponencial', t, np.log(y)), ('logaritmico', np.log(t), y),
                         ('potencial', np.log(t), np.log(y))):
        ref = stats.linregress(x, yy)
        m = modelos[forma]
        assert m['coeficientes']['b'] == pytest.approx(ref.slope, rel=1e-9)
        assert m['r2'] == round(ref.rvalue ** 2, 4)
        assert m['t']['prob'] == pytest.approx(ref.pvalue, rel=1e-6, abs=1e-300)
        assert m['f'] == pytest.approx(m['t']['valor'] ** 2, rel=1e-9) and m['f_prob'] == pytest.approx(ref.pvalue, rel=1e-6, abs=1e-300)
        assert len(m['proyeccion']) == r['horizonte'] + 1 == 31
    lin = modelos['lineal']
    assert lin['proyeccion'][5] == pytest.approx(lin['coeficientes']['a'] + lin['coeficientes']['b'] * (REP + 5 - PRIMERO + 1))
    from convertersmartgrid.adaptadores.pit.llenado import llenar_formatos
    hecho = llenar_formatos(reg, {'tendencias': {'fuente': {'nombre': 'historia sintética', 'huella': 'a' * 64},
                                                 'sistemas': r['tendencias']}})
    f106 = next(f for f in hecho['formatos'] if f['codigo'] == 'F-106')
    assert f106['estado'] == 'llenado'
    valores = {c['valor'] for c in hecho['celdas'] if c['cuadro'] == 'F-106'}
    assert lin['ecuacion'] in valores and lin['r2'] in valores


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf79_econometrico_por_combinaciones_con_sus_pruebas_de_validacion(seed):
    """107:RF-79 — 8.1.2.a y F-107: el econométrico del área se ajusta con cada combinación de las variables
    explicativas, con su ecuación, R², t por variable y F, y las pruebas de autocorrelación (Durbin-Watson),
    normalidad de los residuos (Jarque-Bera) y heterocedasticidad (Breusch-Pagan) que exige el F-107."""
    mod = _mod()
    reg = cargar_registro(NORMATIVA)
    h = _historia(seed)
    r = mod.proyectar_ventas(reg, h, anio_0=REP)
    nombres = sorted(m['nombre'] for m in r['econometricos'])
    assert nombres == sorted(['Econométrico pbi', 'Econométrico poblacion', 'Econométrico pbi+poblacion'])
    m = next(x for x in r['econometricos'] if x['nombre'] == 'Econométrico pbi+poblacion')
    anios = sorted(h['ventas']['SIS-SINT-1'])
    y = np.log([sum(_total(h['ventas'], s, a) for s in h['ventas']) for a in anios])
    X = np.column_stack([np.ones(len(anios)), np.log([h['exogenas'][a]['pbi'] for a in anios]),
                         np.log([h['exogenas'][a]['poblacion'] for a in anios])])
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ beta
    assert [m['coeficientes'][k] for k in ('constante', 'pbi', 'poblacion')] == pytest.approx(list(beta), rel=1e-8)
    assert m['r2'] == round(1 - (e @ e) / ((y - y.mean()) @ (y - y.mean())), 4)
    assert set(m['t']) == {'pbi', 'poblacion'}
    pr = m['pruebas']
    assert pr['durbin_watson'] == pytest.approx(((e[1:] - e[:-1]) ** 2).sum() / (e @ e))
    n = len(e)
    s3 = (e ** 3).mean() / (e ** 2).mean() ** 1.5
    k4 = (e ** 4).mean() / (e ** 2).mean() ** 2
    jb = n / 6 * (s3 ** 2 + (k4 - 3) ** 2 / 4)
    assert pr['jarque_bera']['estadistico'] == pytest.approx(jb) and pr['jarque_bera']['prob'] == pytest.approx(math.exp(-jb / 2))
    u = e ** 2
    bu, *_ = np.linalg.lstsq(X, u, rcond=None)
    ru = u - X @ bu
    lm = n * (1 - (ru @ ru) / ((u - u.mean()) @ (u - u.mean())))
    assert pr['breusch_pagan']['estadistico'] == pytest.approx(lm)
    assert pr['breusch_pagan']['prob'] == pytest.approx(stats.chi2.sf(lm, 2))
    from convertersmartgrid.adaptadores.pit.llenado import llenar_formatos
    hecho = llenar_formatos(reg, {'econometrico': {'fuente': {'nombre': 'historia sintética', 'huella': 'b' * 64},
                                                   'area': 'AREA-SINT', 'modelos': r['econometricos']}})
    assert next(f for f in hecho['formatos'] if f['codigo'] == 'F-107')['estado'] == 'llenado'
    assert {'pbi', 'poblacion'} <= {c['valor'] for c in hecho['celdas'] if c['cuadro'] == 'F-107'}


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf80_atipico_solo_se_excluye_con_su_causa(seed):
    """107:RF-80 — 8.1.2.a: «la eliminación de datos atípicos, sobre la base del conocimiento de sucesos o situaciones
    particulares». Un año declarado atípico con su causa sale del ajuste y queda con ella en el modelo; uno sin causa
    no se excluye y se avisa. El conversor no decide por su cuenta qué dato es atípico."""
    mod = _mod()
    reg = cargar_registro(NORMATIVA)
    raro = PRIMERO + 12
    h = _historia(seed, atipico=raro)
    s = 'SIS-SINT-1'
    con = mod.proyectar_ventas(reg, {**h, 'atipicos': [{'anio': raro, 'sistema': s, 'causa': 'suceso sintético'}]},
                               anio_0=REP)
    lin = next(m for m in con['tendencias'][s] if m['forma'] == 'lineal')
    assert raro not in lin['anios_ajuste'] and lin['excluidos'] == [{'anio': raro, 'causa': 'suceso sintético'}]
    anios = [a for a in sorted(h['ventas'][s]) if a != raro]
    ref = stats.linregress([a - PRIMERO + 1 for a in anios], [_total(h['ventas'], s, a) for a in anios])
    assert lin['coeficientes']['b'] == pytest.approx(ref.slope, rel=1e-9)
    otro = next(m for m in con['tendencias'][f'SIS-SINT-{seed}'] if m['forma'] == 'lineal')
    assert raro in otro['anios_ajuste'], 'el atípico de un sistema no sale del ajuste de otro'
    sin = mod.proyectar_ventas(reg, {**h, 'atipicos': [{'anio': raro, 'sistema': s}]}, anio_0=REP)
    assert raro in next(m for m in sin['tendencias'][s] if m['forma'] == 'lineal')['anios_ajuste']
    assert any(str(raro) in a and 'sin su causa' in a for a in sin['avisos']), sin['avisos']


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf81_ventas_de_30_anios_por_nivel_con_las_proporciones_del_anio_representativo(seed):
    """107:RF-81 — arts. 5.9.2, 6.1, 6.2.1 y 6.2.4: las ventas sin pérdidas de cada sistema por nivel, años 0 a 30
    (horizonte del registro), con el modelo elegido (el declarado o el de mayor R² ajustado entre los válidos) y las
    proporciones por nivel del Año Representativo; un año ya medido lleva su venta medida. Con el econométrico del área,
    el total se reparte entre los sistemas con su participación del Año Representativo."""
    mod = _mod()
    reg = cargar_registro(NORMATIVA)
    h = _historia(seed)
    r = mod.proyectar_ventas(reg, h, anio_0=REP)
    assert any('significación' in a for a in r['avisos']) and any('eleccion.metodo' in a for a in r['avisos'])
    for s, por in r['ventas'].items():
        assert all(len(v) == 31 for v in por.values())
        assert [por[n][0] for n in ('at', 'mt', 'bt')] == pytest.approx([h['ventas'][s][REP][n] for n in ('at', 'mt', 'bt')])
        validos = [m for m in r['tendencias'][s] if m['valido']]
        mejor = max(validos, key=lambda m: (m['r2_ajustado'], m['nombre']))
        assert r['elegidos'][s] == mejor['nombre']
        tot = _total(h['ventas'], s, REP)
        for i in (1, 15, 30):
            assert por['bt'][i] == pytest.approx(mejor['proyeccion'][i] * h['ventas'][s][REP]['bt'] / tot)
            assert sum(por[n][i] for n in ('at', 'mt', 'bt')) == pytest.approx(mejor['proyeccion'][i])
    area = mod.proyectar_ventas(reg, {**h, 'significacion': 0.01, 'eleccion': {'metodo': 'econometrico',
                                                                               'modelo_area': 'Econométrico pbi'}},
                                anio_0=REP)
    eco = next(m for m in area['econometricos'] if m['nombre'] == 'Econométrico pbi')
    total_rep = sum(_total(h['ventas'], s, REP) for s in h['ventas'])
    for s, por in area['ventas'].items():
        share = _total(h['ventas'], s, REP) / total_rep
        assert sum(por[n][10] for n in ('at', 'mt', 'bt')) == pytest.approx(eco['proyeccion'][10] * share)
    assert area['elegidos'] == {'area': 'Econométrico pbi'} and not any('significación' in a for a in area['avisos'])
    with pytest.raises(PitError, match='no está entre los ajustados'):
        mod.proyectar_ventas(reg, {**h, 'eleccion': {'metodo': 'tendencias', 'modelos': {'SIS-SINT-1': 'otro'}}},
                             anio_0=REP)

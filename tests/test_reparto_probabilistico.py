"""Spec 041: reparto probabilístico de las SED escaladas y SED medidas en «3.1 Demandas en bloque»."""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.dominio.ajuste_cabecera import (
    AjusteError, Fija, Objetivo, Probabilistico, montecarlo, muestra_de_reparto, percentil,
    probabilistico_de_fijas, probabilistico_del_perfil, reparto_inicial)


def _reparto(n_fijas=6, n_esc=8, pendiente_real=0.3):
    """Fijas con utilización = 0,4 × (kVA/100)^pendiente_real, sin ruido; escaladas por kVA."""
    objetivo = Objetivo(kw=3000.0, kvar=600.0, medidor='M')
    fijas, cargas, kva = {}, {}, {}
    for i in range(1, n_fijas + 1):
        k = 50.0 * 2 ** (i % 5)
        s = f'FX{i}'
        fijas[s] = Fija(s, kw=k * 0.4 * (k / 100.0) ** pendiente_real, kvar=10.0)
        cargas[s], kva[s] = (0.0, 0.0), k
    for i in range(1, n_esc + 1):
        s = f'ES{i}'
        cargas[s], kva[s] = (0.0, 0.0), 25.0 * i
    return reparto_inicial(objetivo, fijas, cargas, kva, fp=0.98)


def test_la_dispersion_sale_de_las_fijas_y_la_pendiente_es_cero():
    """041:RF-3, 095:RF-1, 095:RF-2 — de las fijas solo la dispersión de su utilización alrededor de su media; la
    pendiente con la potencia es 0 (AL299, 2026-11-06: con 0,306 las SED de 5 kVA quedaban al 2 % de su kVA); con
    menos de cinco fijas, nada."""
    import math
    prob = probabilistico_de_fijas(_reparto(pendiente_real=0.3), n=50, semilla=7)
    rep = _reparto(pendiente_real=0.3)
    logs = [math.log(p / rep.kva[s]) for s, (p, _q) in rep.fijas.items()]
    media = sum(logs) / len(logs)
    esperado = math.sqrt(sum((x - media) ** 2 for x in logs) / (len(logs) - 1))
    assert prob.pendiente == 0.0 and prob.dispersion == pytest.approx(esperado, rel=1e-9) and prob.dispersion > 0
    assert prob.n == 50 and prob.semilla == 7 and prob.fuente.startswith('fijas')
    assert probabilistico_de_fijas(_reparto(n_fijas=4)) is None


def test_el_perfil_solo_si_lo_dice_y_bien_escrito():
    """041:RF-3, 095:RF-3 — sin la sección del perfil, nada; con ella, su dispersión y la pendiente en 0, con el
    aviso de que se ignora; mal escrita, error."""
    assert probabilistico_del_perfil({'calibracion': {}}) is None
    prob = probabilistico_del_perfil({'calibracion': {'reparto_probabilistico': {
        'dispersion': 0.35, 'pendiente': 0.2, 'n': 80}}}, semilla=3)
    assert (prob.dispersion, prob.pendiente, prob.n, prob.semilla) == (0.35, 0.0, 80, 3)
    assert 'ignorada' in prob.fuente
    with pytest.raises(AjusteError):
        probabilistico_del_perfil({'calibracion': {'reparto_probabilistico': {'dispersion': -1}}})


def test_cada_muestra_conserva_el_total_y_la_mayor_potencia_va_mas_cargada():
    """041:RF-1, 041:RF-2, 041:RF-7 — cada SED escalada con su factor propio y la misma P base
    total; con la misma semilla, la misma muestra; y de mayor a menor potencia, más utilización
    esperada por kVA en las grandes."""
    rep = _reparto()
    prob = Probabilistico(dispersion=0.3, pendiente=0.4, n=1, semilla=11)
    m1 = muestra_de_reparto(rep, prob, random.Random(11))
    m2 = muestra_de_reparto(rep, prob, random.Random(11))
    assert m1.base == m2.base and m1.fijas == rep.fijas
    assert sum(p for p, _ in m1.base.values()) == pytest.approx(sum(p for p, _ in rep.base.values()))
    for s, (p, q) in m1.base.items():
        assert q / p == pytest.approx(rep.base[s][1] / rep.base[s][0])          # mismo FP
    azar = random.Random(5)
    util = {s: 0.0 for s in rep.base}
    for _ in range(400):
        m = muestra_de_reparto(rep, prob, azar)
        for s, (p, _q) in m.base.items():
            util[s] += p / rep.kva[s] / 400
    assert util['ES8'] > util['ES4'] > util['ES1']


def test_montecarlo_da_percentiles_por_potencia_y_el_p50():
    """041:RF-1, 041:RF-5, 041:RF-6, 041:RF-7 — N repartos cuadrados; por SED, de mayor a menor
    potencia, P05 ≤ P50 ≤ P95 de kW y de carga y la probabilidad de pasar del 100 %; el reparto
    P50 lleva la mediana de cada una; la misma semilla repite el resultado."""
    rep = _reparto()
    prob = Probabilistico(dispersion=0.4, pendiente=0.2, n=60, semilla=21)

    def cuadrar_muestra(m):
        carga = {s: 100.0 * m.a * p / rep.kva[s] * 2.2 for s, (p, _q) in m.base.items()}
        return m, {'carga': carga, 'fuera_de_banda': max(carga.values()) > 150.0}

    resumen, p50 = montecarlo(rep, prob, cuadrar_muestra, converger=False)
    assert resumen['muestras'] == resumen['validas'] == 60 and resumen['semilla'] == 21
    assert [x['sed'] for x in resumen['sed']] == [f'ES{i}' for i in range(8, 0, -1)]
    for x in resumen['sed']:
        assert x['kw_p05'] <= x['kw_p50'] <= x['kw_p95'] and x['carga_p05'] <= x['carga_p95']
        assert 0.0 <= x['prob_sobrecarga'] <= 1.0
    assert 0.0 <= resumen['prob_tension_fuera'] <= 1.0
    for x in resumen['sed']:
        assert p50.demandas[x['sed']].kw == pytest.approx(x['kw_p50'])
    otra, _ = montecarlo(rep, prob, cuadrar_muestra, converger=False)
    assert otra == resumen


def test_el_p50_conserva_la_base_total_y_su_factor_se_compara_con_el_determinista():
    """041:RF-5 — el P50 lleva la mediana de cada escalada y la P base total del determinista, así que el factor que
    lo cuadra mide la utilización como el determinista. El 26-11, SM115 desde VNR-GIS: muestras cuadradas con el
    oráculo, medianas 1,354 veces el reparto determinista; la base del P50 pasaba de 4 440 a 6 013 kW, DIgSILENT la
    cuadraba con 0,0397 y la 015:RF-71 lo invalidaba frente a 0,05, con una utilización real de 0,0537."""
    from convertersmartgrid.dominio.ajuste_cabecera import reparto_p50

    rep = _reparto().con_factores(0.0532, 0.0532)
    kw = {s: [1.354 * rep.a * p] for s, (p, _q) in rep.base.items()}
    p50 = reparto_p50(rep, kw)
    total = sum(p for p, _ in rep.base.values())
    assert sum(p for p, _ in p50.base.values()) == pytest.approx(total)
    assert p50.a == pytest.approx(1.354 * rep.a)
    for s in rep.base:
        assert p50.demandas[s].kw == pytest.approx(kw[s][0])
        assert p50.base[s][1] / p50.base[s][0] == pytest.approx(rep.base[s][1] / rep.base[s][0])


def test_percentil_interpola():
    """041:RF-6 — percentil lineal, ``None`` sin valores."""
    assert percentil([], 0.5) is None
    assert percentil([1.0, 2.0, 3.0, 4.0], 0.5) == pytest.approx(2.5)
    assert percentil([5.0], 0.95) == 5.0


# ------------------------------------------------------------------ el guion de DIgSILENT
from apoyo import cargar_herramienta  # noqa: E402
from test_ajuste_cabecera_guion import _app, _plan, _sed  # noqa: E402


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_041', tools_en_path=True)


def _plan_prob(**kw):
    return {**_plan(kw=300.0, kvar=60.0), 'probabilistico': {
        'n': 12, 'semilla': 99, 'perfil': {'dispersion': 0.3, 'pendiente': 0.2}},
        'banda_tension': [0.95, 1.05], **kw}


def test_el_guion_escribe_el_p50_y_reproduce_con_la_semilla(guion):
    """041:RF-3, 041:RF-4, 041:RF-5, 041:RF-6, 041:RF-7, 041:RF-8 — sin fijas bastantes, con el
    perfil: N repartos cuadrados en el mismo caso, el P50 cuadrado queda escrito y validado, y
    la misma semilla da el mismo resumen."""
    informe, rc = guion.ejecutar(_app(), _plan_prob())
    assert rc == 0, informe
    prob = informe['probabilistico']
    # 095:RF-3: la pendiente del perfil se ignora y se dice.
    assert prob['fuente'].startswith('perfil de empresa') and 'ignorada' in prob['fuente']
    assert prob['muestras'] == 12 and prob['escrito'] == 'P50'
    assert prob['validas'] == 12 and prob['semilla'] == 99
    kvas = [x['kva'] for x in prob['sed']]
    assert kvas == sorted(kvas, reverse=True)
    assert informe['cuadrado'] and abs(informe['cabecera']['kw'] - 300.0) <= 0.01 * 300.0
    otro, _ = guion.ejecutar(_app(), _plan_prob())
    assert [(x['sed'], x['kw_p50']) for x in otro['probabilistico']['sed']] == \
        [(x['sed'], x['kw_p50']) for x in prob['sed']]


def test_sin_fijas_ni_perfil_no_se_sortea_y_se_dice(guion):
    """041:RF-3 — sin fijas bastantes ni perfil, el reparto es el determinista y se dice."""
    informe, rc = guion.ejecutar(_app(), {**_plan(kw=300.0, kvar=60.0),
                                          'probabilistico': {'n': 5, 'semilla': 1, 'perfil': None}})
    assert rc == 0 and 'probabilistico' not in informe
    assert any('Reparto probabilístico no hecho' in a for a in informe['avisos'])


def test_la_sed_medida_en_31_queda_fija_y_fuera_del_sorteo(guion):
    """041:RF-9 — la SED con su demanda medida en «3.1 Demandas en bloque» entra fija a escala 1
    con esa medida, y no aparece en el reparto probabilístico."""
    informe, rc = guion.ejecutar(_app(), _plan_prob(sed_medidas=[
        {'sed': 'F1_S3', 'hoja': 'F1', 'kw': 42.0, 'kvar': 8.0}]))
    assert rc == 0, informe
    fila = _sed(informe, 'F1_S3')
    assert fila['origen'] != 'escala' and fila['despues']['kw'] == pytest.approx(42.0)
    assert informe['sed_medidas'][0]['sed'] == 'F1_S3'
    assert 'F1_S3' not in {x['sed'] for x in informe['probabilistico']['sed']}
    assert any('quedan fijas a escala 1' in a for a in informe['avisos'])


# ------------------------------------------------------------------ la web
def test_el_plan_guarda_las_medidas_de_31_y_las_da_al_alimentador(tmp_path):
    """041:RF-9 — el libro de 3.1 se guarda por proyecto y el plan de la calibración lleva solo
    las SED de ese alimentador; sin libro, ninguna."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'ws')
    assert services.sed_medidas_de(ws, 'P', ['SE1']) == []
    services._guardar_sed_medidas(ws, 'P', [
        {'sed': 'SE1', 'hoja': 'A1', 'kw': 10.0, 'kvar': 2.0, 'fp': 0.98},
        {'sed': 'SE9', 'hoja': 'B1', 'kw': 5.0, 'kvar': 1.0, 'fp': 0.98}])
    assert services.sed_medidas_de(ws, 'P', ['se1', 'SE2']) == [
        {'sed': 'SE1', 'hoja': 'A1', 'kw': 10.0, 'kvar': 2.0}]
    assert services.sed_medidas_de(ws, 'OTRO', ['SE1']) == []


def test_con_pendiente_cero_cada_escalada_espera_la_misma_utilizacion_de_su_kva():
    """095:RF-1, 095:RF-2 — con los parámetros que salen de las fijas, la utilización media (kW/kVA) de cada escalada
    es la misma: su P esperada es proporcional a su potencia instalada, y cada muestra conserva el total."""
    rep = _reparto(n_esc=8)
    prob = probabilistico_de_fijas(rep, n=1, semilla=3)
    azar = random.Random(3)
    util = {s: 0.0 for s in rep.base}
    n = 3000
    for _ in range(n):
        m = muestra_de_reparto(rep, prob, azar)
        for s, (p, _q) in m.base.items():
            util[s] += p / rep.kva[s] / n
    media = sum(util.values()) / len(util)
    assert all(abs(u / media - 1) < 0.08 for u in util.values()), util


def test_041_rf10_los_repartos_paran_solos_cuando_el_p50_ya_no_cambia():
    """041:RF-10 — Ica (2026-12-01): 200 repartos por alimentador, unos 2,4 min cada uno, una hora de un sistema cuyo
    cuadre tardaba 12 s. Cuando el P50 de cada SED deja de moverse se para, se dice con cuántas muestras, y con la misma
    semilla para en la misma; si el P50 sigue moviéndose, se hacen las N."""
    import inspect

    assert 'converger' in inspect.signature(montecarlo).parameters, 'falta 041:RF-10: no hay parada automática'
    rep = _reparto()
    prob = Probabilistico(dispersion=0.4, pendiente=0.2, n=200, semilla=21)

    def cuadrar_muestra(m):
        return m, {}

    resumen, p50 = montecarlo(rep, prob, cuadrar_muestra)
    hechas = resumen.get('muestras_hechas')
    assert hechas is not None and hechas < 200 and resumen['muestras'] == hechas, resumen.get('muestras')
    assert 'dejó de moverse' in resumen['convergencia']
    otra, _ = montecarlo(rep, prob, cuadrar_muestra)
    assert otra == resumen, 'la misma semilla para en la misma muestra'
    contadas = []

    def que_no_para(m):
        contadas.append(1)
        k = 1.0 + 0.02 * len(contadas)                                      # el P50 sigue subiendo
        return m.con_factores(m.a * k, m.b * k), {}

    resumen, _ = montecarlo(rep, prob, que_no_para)
    assert resumen['muestras'] == 200 and 'convergencia' not in resumen


class _OraculoRF12:
    """041:RF-12: un oráculo de prueba con estado entre el flujo y su lectura, como el de la calibración; se serializa."""

    def __init__(self):
        self.evaluaciones = 0
        self._ultimo = {}

    def __call__(self, reps):
        from convertersmartgrid.dominio.ajuste_cabecera import MedidaConjunta

        self.evaluaciones += 1
        kw = {k: sum(d.kw for d in r.demandas.values()) * 1.02 for k, r in reps.items()}
        self._ultimo = kw
        return MedidaConjunta(True, kw=kw, kvar={k: 0.3 * v for k, v in kw.items()})

    def lectura(self, f, rep, banda=None):
        return {'carga': {s: 50.0 for s in rep.base}, 'fuera_de_banda': False}


def _tareas_rf12():
    repartos, objetivos, tareas = {}, {}, []
    for k, f in enumerate(('A1', 'A2', 'A3')):
        repartos[f] = _reparto(n_esc=6 + k)
        objetivos[f] = Objetivo(kw=3000.0 + 100 * k, kvar=600.0, medidor=f'M{k}', alimentador=f)
    for k, (f, rep) in enumerate(repartos.items()):
        tareas.append({'alimentador': f, 'reparto': rep, 'prob': Probabilistico(dispersion=0.4, pendiente=0.2, n=40,
                                                                                 semilla=7 + k),
                       'repartos': repartos, 'objetivos': objetivos, 'oraculo': _OraculoRF12(),
                       'quietas': {x for x in repartos if x != f}, 'tolerancia': 0.01, 'max_flujos': 6, 'banda': None})
    return tareas


def test_041_rf12_los_repartos_en_paralelo_dan_lo_mismo_que_en_serie():
    """041:RF-12 (mejora continua) — Ica (2026-12-12): los repartos de cada alimentador iban uno tras otro, unos 2,5 min
    cada uno. En paralelo, con su copia del oráculo y su semilla, cada uno da lo mismo que en serie; si los procesos no
    arrancan, se hace en serie y se dice."""
    from convertersmartgrid.dominio import ajuste_cabecera as ac

    tareas = _tareas_rf12()
    serie, flujos_serie, aviso_serie = ac.montecarlo_en_paralelo(tareas, procesos=1)
    paralelo, flujos_par, aviso_par = ac.montecarlo_en_paralelo(tareas, procesos=2)
    assert aviso_serie == aviso_par == ''
    assert set(serie) == set(paralelo) == {'A1', 'A2', 'A3'}
    for f in serie:
        assert serie[f][0] == paralelo[f][0]
        assert {s: d.kw for s, d in serie[f][1].demandas.items()} == {s: d.kw for s, d in paralelo[f][1].demandas.items()}
    assert flujos_serie == flujos_par > 0


def test_041_rf12_sin_procesos_va_en_serie_y_lo_dice(monkeypatch):
    """041:RF-12: el paralelo acelera, no decide: si el proceso no arranca, en serie y con su aviso."""
    import concurrent.futures

    from convertersmartgrid.dominio import ajuste_cabecera as ac

    class Roto:
        def __init__(self, *a, **k):
            raise OSError('sin procesos')

    monkeypatch.setattr(concurrent.futures, 'ProcessPoolExecutor', Roto)
    dicho: list[str] = []
    monkeypatch.setattr(ac, '_repartos_de_un_alimentador', lambda t: (t['alimentador'], len(dicho), 0))
    hechos, _flujos, aviso = ac.montecarlo_en_paralelo(_tareas_rf12(), procesos=2, avisar=dicho.append)
    assert set(hechos) == {'A1', 'A2', 'A3'} and 'en serie' in aviso and 'sin procesos' in aviso
    assert dicho == [aviso] and set(hechos.values()) == {1}, 'se dice antes de empezar la serie, no al terminar'


def test_041_rf12_el_guion_junta_los_del_oraculo_en_paralelo():
    """041:RF-12: el guion manda en paralelo solo los repartos del oráculo; con DIgSILENT siguen en serie."""
    from pathlib import Path

    fuente = (Path(__file__).resolve().parents[1] / 'tools' / 'ajuste_cabecera_pf.py').read_text(encoding='utf-8')
    assert 'montecarlo_en_paralelo(en_paralelo, cancelado=cancelado,' in fuente
    assert 'avisar=lambda' in fuente, 'si cae a la serie, se dice en el momento'
    assert 'if oraculo is not None:\n            # 041:RF-12' in fuente

def test_con_pocas_fijas_la_dispersion_sale_de_las_fijas_de_la_empresa():
    """041:RF-12 — LL202 (2026-12-14) tenía 3 fijas: sin las 5 de la RF-3 ni perfil, el reparto no se hacía y el 78 %
    de la cabecera iba con un factor común. Con las fijas medidas de los demás alimentadores de la empresa sí se hace,
    sin las utilizaciones absurdas (menos del 0,5 % o más del triple de su kVA); sin bastantes, se dice."""
    import math

    from convertersmartgrid.dominio.ajuste_cabecera import probabilistico_de_empresa, probabilistico_del_plan

    pares = [(100.0, 30.0), (250.0, 50.0), (50.0, 20.0), (630.0, 200.0), (160.0, 40.0),
             (100.0, 0.001), (0.0, 10.0), (10.0, 500.0)]          # las tres últimas no cuentan
    prob = probabilistico_de_empresa(pares, n=40, semilla=5)
    logs = [math.log(kw / k) for k, kw in pares[:5]]
    m = sum(logs) / 5
    assert prob.dispersion == pytest.approx(math.sqrt(sum((x - m) ** 2 for x in logs) / 4))
    assert (prob.pendiente, prob.n, prob.semilla) == (0.0, 40, 5) and prob.fuente == 'fijas de la empresa (5)'
    assert probabilistico_de_empresa(pares[:4]) is None
    rep = _reparto(n_fijas=3)
    con, aviso = probabilistico_del_plan({'probabilistico': {'n': 30, 'semilla': 2, 'empresa': pares}}, rep)
    assert aviso is None and con.fuente.startswith('fijas de la empresa')
    sin, aviso = probabilistico_del_plan({'probabilistico': {'n': 30, 'semilla': 2, 'empresa': pares[:2]}}, rep)
    assert sin is None and 'empresa' in aviso


def test_041_rf12_la_red_factorizada_del_oraculo_viaja_a_otro_proceso():
    """041:RF-12 — Ica (2026-12-18): «cannot pickle 'SuperLU' object» dejó en serie los repartos de 27 alimentadores, 96
    minutos. La red del oráculo se serializa sin su LU, la rehace al llegar y resuelve lo mismo."""
    import pickle

    import numpy as np

    from convertersmartgrid.adaptadores.digital_twin.flujo import SistemaMallado

    z = np.array([.01 + .02j, .01 + .02j, .02 + .03j, .02 + .03j])
    red = SistemaMallado(np.array([[0, 1, 1, 2], [1, 0, 2, 1]]), z, np.array([True, False, False]),
                         np.array([1.02, 1.0, 1.0]), np.array([True, True, True]))
    copia = pickle.loads(pickle.dumps(red))
    s = np.array([0j, .1 + .03j, .2 + .05j])
    uno, otro = red.resolver(s), copia.resolver(s)
    for campo, valor in vars(uno).items():
        if isinstance(valor, np.ndarray):
            assert np.array_equal(valor, getattr(otro, campo)), campo


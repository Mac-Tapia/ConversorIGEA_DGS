"""La ventana de la máxima y los días atípicos del perfil (004:RF-159, 004:RF-160, 004:RF-163, 004:RF-164); recalibrar no proyecta (031:RF-46)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

from convertersmartgrid.aplicacion import demanda_medida as dm
from convertersmartgrid.dominio import perfil_empresa

INICIO = datetime(2026, 2, 1)


@pytest.fixture
def perfil(monkeypatch):
    datos: dict = {'calibracion': {}}
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *a, **k: datos)
    return datos['calibracion']


def _registros(cambios: dict[int, float]):
    # Diez días de 15 minutos con un ciclo suave entre 900 y 1 000 kW, y los valores de ``cambios`` en su sitio.
    kws = [950.0 + 50.0 * ((i % 96) / 95.0) for i in range(960)]
    for i, v in cambios.items():
        kws[i] = v
    return [dm.Registro(fecha=INICIO + i * timedelta(minutes=15), valores={'kw': kw, 'kvar': 10.0, 'kva': kw})
            for i, kw in enumerate(kws)]


def _maxima(regs):
    return dm.maxima_de_registros(regs, dm.MaximaCabecera('M1', 'A1'), '2026')


def test_004_rf159_la_ventana_del_perfil_fija_la_maxima(perfil):
    regs = _registros({200: 1040.0})
    assert _maxima(regs).kw < 1010.0, 'sin la clave, la media de una hora (RF-112)'
    perfil['ventana_maxima_min'] = 15
    r = _maxima(regs)
    assert r.kw == 1040.0 and r.ventana['registros'] == 1
    assert dm.registros_por_ventana(timedelta(minutes=15)) == 1


@pytest.mark.parametrize('malo', [0, -15, 2000, 'quince', True])
def test_004_rf159_un_valor_imposible_se_rechaza(perfil, malo):
    perfil['ventana_maxima_min'] = malo
    with pytest.raises(dm.DemandaError, match='ventana_maxima_min'):
        dm.ventana_sostenida_min()


def test_004_rf160_los_dias_atipicos_no_dan_la_maxima(perfil):
    perfil['ventana_maxima_min'] = 15
    regs = _registros({200: 1040.0, 500: 1030.0})          # 3 y 6 de febrero
    perfil['dias_atipicos'] = {'A1': ['2026-02-03']}
    r = _maxima(regs)
    assert r.kw == 1030.0 and any('declara atípicos' in a for a in r.avisos)
    perfil['dias_atipicos'] = {'A1': ['2026-02-03..2026-02-06']}
    assert _maxima(regs).kw == 1000.0
    perfil['dias_atipicos'] = {'OTRO': ['2026-02-03']}
    assert _maxima(regs).kw == 1040.0, 'los días de un alimentador no tocan a los demás'


@pytest.mark.parametrize('malo', ['03/02/2026', '2026-02-06..2026-02-03'])
def test_004_rf160_una_fecha_ilegible_se_rechaza(perfil, malo):
    perfil['dias_atipicos'] = {'A1': [malo]}
    with pytest.raises(dm.DemandaError, match='dias_atipicos.*A1'):
        dm.dias_sin_maxima('A1')


def test_031_rf46_solo_una_recalibracion_de_demandas_no_proyecta(tmp_path):
    from convertersmartgrid.presentacion.web import services

    def plan(nombre, **datos):
        ruta = tmp_path / nombre
        ruta.write_text(json.dumps(datos), encoding='utf-8')
        return ruta

    existente, otra, nueva = (plan('a.json', solo_demandas=True), plan('b.json', recalibracion=2),
                              plan('c.json', recalibracion=0))
    assert services._solo_demandas([existente, otra])
    assert not services._solo_demandas([existente, nueva]), 'una calibración nueva sí proyecta (RF-31)'
    assert not services._solo_demandas([]) and not services._solo_demandas([tmp_path / 'no_esta.json'])


def _anio(kw_de):
    """Un registro por hora de 2026: ``kw_de(fecha)``."""
    return {(f := datetime(2026, 1, 1) + timedelta(hours=h)): kw_de(f) for h in range(24 * 345)}


def _propia(serie, declarados=()):
    fuera = dm.atipicos_de_serie(serie, declarados)
    return [kw for f, kw in serie.items() if f not in fuera]


def test_004_rf163_los_dias_declarados_no_cuentan_para_lo_normal():
    """004:RF-163 — PO101 recibió 4 MW para siempre en noviembre: con los meses de antes declarados, su carga de hoy es
    la normal."""
    traslado = datetime(2026, 11, 30)
    serie = _anio(lambda f: (6000.0 if f >= traslado else 2000.0) + 10.0 * f.hour)
    antes = {f for f in serie if f < traslado}
    assert max(_propia(serie)) == 2230.0, 'sin declarar, la de antes'
    quedan = _propia(serie, antes)
    assert max(quedan) == 6230.0 and min(quedan) == 6000.0


def test_004_rf164_un_pico_de_casi_todos_los_meses_es_demanda_propia():
    """004:RF-164 — CHI201: el pico de las 19:00, en nueve de cada doce meses, no es una maniobra."""
    serie = _anio(lambda f: 1180.0 if f.hour == 19 and f.day % 3 == 0 and f.month > 2 else 700.0 + 2.0 * f.hour)
    assert dm.registros_de_maniobra([[(f, k, None) for f, k in serie.items()]]), 'los cuartiles solos lo quitaban'
    assert max(_propia(serie)) == 1180.0


def test_004_rf164_la_carga_de_un_vecino_en_pocos_meses_sigue_fuera():
    """004:RF-164 — PI102: la carga de AL104 en seis de doce meses no es suya, ni una falla de un solo día."""
    serie = _anio(lambda f: 3500.0 if f.month in (1, 2, 3, 10, 11, 12) and f.day < 5 else 1500.0 + 5.0 * f.hour)
    serie[datetime(2026, 7, 7, 3)] = 9000.0
    assert max(_propia(serie)) == 1615.0


def test_un_pico_apenas_mayor_que_el_resto_es_demanda_propia():
    """004:RF-165 — tres registros un 2 % por encima de la máxima que queda sin ellos no son una maniobra; uno que la
    dobla, sí, y con él sus vecinos."""
    from datetime import datetime, timedelta

    from convertersmartgrid.aplicacion import demanda_medida as dm

    # Cuartiles 500 y 540: lo que pasa de 540 + 3 × 40 = 660 sale por atípico.
    serie = {datetime(2026, 8, 1) + timedelta(minutes=15 * i): 480.0 + 20.0 * (i % 5) for i in range(96 * 20)}
    serie[datetime(2026, 8, 6, 20, 0)] = 655.0
    pico = [datetime(2026, 8, 4, 19, 0) + timedelta(minutes=15 * i) for i in range(3)]
    serie.update(zip(pico, (662.0, 668.0, 664.0), strict=True))
    assert dm.atipicos_de_serie(serie) == set()
    serie[pico[1]] = 1300.0
    assert dm.atipicos_de_serie(serie) == set(pico)

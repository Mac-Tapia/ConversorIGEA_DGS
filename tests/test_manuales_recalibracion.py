"""014:RF-36: al recalibrar, la medición nueva gana a la diferencia vieja y un reparto uniforme no es del operador."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

from ajuste_cabecera_pf import manuales_de_la_recalibracion  # noqa: E402


def _m(sed: str, antes: float, ahora: float) -> dict:
    return {'sed': sed, 'ajuste': {'kw': antes, 'kvar': 0.0}, 'manual': {'kw': ahora, 'kvar': 0.0}}


def _claves(filas: list[dict]) -> list[str]:
    return [f['sed'] for f in filas]


def test_medicion_nueva_y_reparto_no_son_del_operador():
    """014:RF-36: la medida va con su medición, el reparto se recalibra y lo del operador se conserva."""
    filas = [_m('SE1', 60, 121), _m('SE2', 100, 136.4), _m('SE3', 50, 68.2), _m('SE4', 20, 27.3), _m('SE5', 30, 200)]
    suyas, medidas, reparto = manuales_de_la_recalibracion(filas, {'SE1'})
    assert _claves(medidas) == ['SE1']
    assert _claves(reparto) == ['SE2', 'SE3', 'SE4']
    assert _claves(suyas) == ['SE5']


def test_sin_un_factor_comun_son_del_operador():
    """014:RF-36: pocas cargas, o cada una con su factor, siguen siendo cambios a mano."""
    for filas in ([_m('SE1', 10, 20), _m('SE2', 10, 20)],
                  [_m('SE1', 10, 20), _m('SE2', 10, 35), _m('SE3', 10, 50), _m('SE4', 10, 90)]):
        suyas, medidas, reparto = manuales_de_la_recalibracion(filas, set())
        assert suyas == filas and not medidas and not reparto


def test_si_no_queda_ninguna_libre_se_recalibran():
    """014:RF-36: IN216 tiene dos SED, una medida; la otra no puede quedar fija o la cabecera no cuadra."""
    filas = [_m('SE1', 30, 31), _m('SE2', 32.5, 37)]
    suyas, _medidas, reparto = manuales_de_la_recalibracion(filas, {'SE1'}, {'SE1', 'SE2'})
    assert not suyas and _claves(reparto) == ['SE2']
    suyas, _medidas, reparto = manuales_de_la_recalibracion(filas, {'SE1'}, {'SE1', 'SE2', 'SE3'})
    assert _claves(suyas) == ['SE2'] and not reparto


def test_004_rf161_las_medidas_de_otro_mes_ceden_si_no_caben_en_la_cabecera():
    """004:RF-161 — SL142 (Ica, 2026-12-18): 1 983 kW de fijas y 2 272 kW de SED medidas en abril contra 2 488 kW de
    cabecera. Ceden las que no tienen dato en el instante; las fijas y la medida a esa hora se quedan."""
    from convertersmartgrid.dominio.ajuste_cabecera import medidas_que_no_caben, preparar_alimentador

    fijas = {'SEA': 1500.0, 'SEB': 483.0}
    medidas = [{'sed': 'SE1', 'kw': 1200.0, 'kvar': 0.0, 'hoja': 'máximo del mes'},
               {'sed': 'SE2', 'kw': 100.0, 'kvar': 0.0, 'hoja': 'instante'},
               {'sed': 'SEB', 'kw': 500.0, 'kvar': 0.0, 'hoja': 'máximo del mes'}]
    assert medidas_que_no_caben(2488.0, fijas, medidas) == ['SE1', 'SEB']
    assert medidas_que_no_caben(4000.0, fijas, medidas) == [], 'si caben, cada una con su medición'

    plan = {'feeder': 'A1', 'objetivo': {'kw': 2488.0, 'kvar': 500.0}, 'kva_entrada': dict.fromkeys(
                ('SEA', 'SEB', 'SE1', 'SE2', 'SE3'), 2000.0), 'sed_medidas': medidas,
            'fixed_load_evidence': [{'sed': s, 'p_kw': kw, 'q_kvar': 0.0} for s, kw in fijas.items()]}
    r = preparar_alimentador(plan)
    assert r['demandas']['SEB'][0] == 483.0, 'su cliente fijo recupera su valor'
    assert r['demandas']['SE2'][0] == 100.0
    assert 0 < r['demandas']['SE1'][0] == r['demandas']['SE3'][0] < 1200.0

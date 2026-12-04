"""086:RF-143: la máxima propia de un alimentador no cuenta sus registros de maniobra o transferencia de carga.

Pisco, 2026-12-04: con la máxima de todo 2026, un alimentador que unas horas llevó la carga de otro daba esa carga como
su máxima (PA110: mediana 59 kW, 3 731 kW a las 04:15); quedaba dos veces en la red y el flujo no convergía.
Datos ficticios: medidor ``M1`` y alimentador ``A1``.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta

import pytest

from convertersmartgrid.aplicacion import demanda_medida as dm

T0 = datetime(2026, 3, 1)
Q = timedelta(minutes=15)


def _ciclo(dias=30):
    """Un ciclo diario de 300 a 600 kW, registros de 15 minutos."""
    return [450.0 + 150.0 * math.sin(2 * math.pi * (i % 96) / 96) for i in range(96 * dias)]


def _registros(kws):
    return [dm.Registro(T0 + i * Q, {'kw': kw, 'kvar': kw * 0.3}) for i, kw in enumerate(kws)]


def test_086_rf143_la_transferencia_no_es_su_maxima_propia():
    """086:RF-143 — tres horas llevando la carga de otro (3 000 kW) no son su máxima: la propia sale de su ciclo, y la
    de la transferencia queda como referencia con su aviso."""
    kws = _ciclo()
    for i in range(10 * 96 + 16, 10 * 96 + 28):                       # 04:00 a 07:00 del día 11
        kws[i] = 3000.0
    res = dm.maxima_de_registros(_registros(kws), dm.MaximaCabecera('M1', 'A1'), '2026')
    assert res.kw == pytest.approx(600.0, rel=0.01)
    assert res.maxima_con_transferencias['kw'] == pytest.approx(3000.0)
    assert any('transferencia' in a and 'no cuentan para su máxima propia' in a for a in res.avisos)
    assert dm.sostenida_de_curva([(r.fecha, r.valores['kw'], None) for r in _registros(kws)], '2026')['kw'] \
        == pytest.approx(600.0, rel=0.01)


def test_086_rf143_sin_registros_raros_la_maxima_es_la_de_siempre():
    """086:RF-143 — un alimentador sin maniobras conserva su máxima sostenida y no lleva aviso."""
    res = dm.maxima_de_registros(_registros(_ciclo()), dm.MaximaCabecera('M1', 'A1'), '2026')
    assert res.kw == pytest.approx(600.0, rel=0.01)
    assert res.maxima_con_transferencias is None
    assert not any('transferencia' in a for a in res.avisos)


def test_086_rf143_en_un_instante_dado_se_toma_ese_registro():
    """086:RF-143 — con un instante (el coincidente, 021:RF-50) se toma esa hora aunque sea de transferencia: el
    criterio coincidente tiene su propia regla (028:RF-39)."""
    kws = _ciclo()
    for i in range(10 * 96 + 16, 10 * 96 + 28):
        kws[i] = 3000.0
    instante = T0 + (10 * 96 + 27) * Q
    res = dm.maxima_de_registros(_registros(kws), dm.MaximaCabecera('M1', 'A1'), '2026', instante)
    assert res.kw == pytest.approx(3000.0)

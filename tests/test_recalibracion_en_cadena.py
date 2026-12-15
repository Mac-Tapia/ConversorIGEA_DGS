"""004:RF-129 — la recalibración en cadena hasta un rango de tasas de crecimiento.

Usuario (2026-12-11): «tiene que haber la opción de correr en cadena hasta un rango de porcentaje la recalibración».
"""
import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def sw():
    sys.path.insert(0, str(RAIZ / 'tools'))
    spec = importlib.util.spec_from_file_location('sistema_web_cadena_tasas', RAIZ / 'tools' / 'sistema_web.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rango_de_tasas(sw):
    """004:RF-129 — de la inicial a la final, ambas incluidas, sin errores de coma flotante."""
    assert sw.tasas_en_cadena(0.05, None, None) == [0.05]
    assert sw.tasas_en_cadena(None, None, None) == [None]
    assert sw.tasas_en_cadena(0.01, 0.05, 0.01) == [0.01, 0.02, 0.03, 0.04, 0.05]
    assert sw.tasas_en_cadena(None, 0.3, 0.1) == [0.0, 0.1, 0.2, 0.3]
    assert sw.tasas_en_cadena(0.0, 0.05, 0.02) == [0.0, 0.02, 0.04, 0.05]
    with pytest.raises(ValueError):
        sw.tasas_en_cadena(0.05, 0.01, 0.01)
    with pytest.raises(ValueError):
        sw.tasas_en_cadena(0.01, 0.05, 0)


def _falso(sw, falla_desde):
    pasadas = []

    def correr_con(tasa):
        pasadas.append(tasa)
        sw.SIN_VALIDAR.clear()
        if tasa is not None and tasa >= falla_desde:
            sw.SIN_VALIDAR.append('F1')
            return 1
        return 0
    return correr_con, pasadas


def test_se_para_en_la_primera_que_no_valida_y_vuelve_a_la_ultima_valida(sw, capsys):
    """004:RF-129 — se para en la primera tasa que no valida y «Sin proyecto» vuelve a la última que validó."""
    correr_con, pasadas = _falso(sw, 0.03)
    rc = sw.recalibrar_en_cadena(correr_con, [0.01, 0.02, 0.03, 0.04])
    assert pasadas == [0.01, 0.02, 0.03, 0.02]
    assert rc == 0
    salida = capsys.readouterr().out
    assert 'La tasa más alta que valida: 2 %' in salida and 'sin validar: F1' in salida


def test_todas_validan_sin_pasada_de_mas(sw):
    """004:RF-129 — si todas validan, queda la última, sin otra pasada."""
    correr_con, pasadas = _falso(sw, 1.0)
    assert sw.recalibrar_en_cadena(correr_con, [0.01, 0.02]) == 0
    assert pasadas == [0.01, 0.02]


def test_ninguna_valida(sw):
    """004:RF-129 — si ni la primera valida, se dice y devuelve su rc, sin seguir."""
    correr_con, pasadas = _falso(sw, 0.0)
    assert sw.recalibrar_en_cadena(correr_con, [0.01, 0.02]) == 1
    assert pasadas == [0.01]

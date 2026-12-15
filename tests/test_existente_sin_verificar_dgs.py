"""015:RF-79 — recalibrar un proyecto existente no se para por su «Caso base» frente al DGS del espacio.

Pisco (2026-12-11): el proyecto se importó del TXT de agosto y el espacio tenía ya el de octubre; siete alimentadores
quedaban «no verificados (gps_barras)» y la recalibración no calibraba ninguno.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from test_native_project_gate import _maxima, _workspace


@pytest.fixture
def con_vinculo(monkeypatch):
    from convertersmartgrid.adaptadores import powerfactory_binding as pfb
    from convertersmartgrid.presentacion.web import services

    class _Vinculo(SimpleNamespace):
        # Un vínculo con su conversión; lo demás que el plan lea, vacío.
        def __getattr__(self, nombre):
            return None

    vinculo = _Vinculo(origen='conversion')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {'binding': {}})
    monkeypatch.setattr(pfb.PowerFactoryProjectBinding, 'from_dict', staticmethod(lambda d: vinculo))
    monkeypatch.setattr(pfb, 'caso_base_verificado', lambda ws, p, f: {'A1': ['gps_barras']})
    return services


def test_015_rf79_sin_proyecto_existente_se_exige_el_caso_base(tmp_path, con_vinculo):
    """015:RF-79 — la primera calibración sigue exigiendo el «Caso base» verificado (015:RF-13)."""
    with pytest.raises(con_vinculo.UserError, match='gps_barras'):
        con_vinculo.ajuste_plan(_workspace(tmp_path), 'P', _maxima(), '', .01)


def test_015_rf79_proyecto_existente_se_recalibra_con_su_red(tmp_path, con_vinculo, monkeypatch):
    """015:RF-79 — con ``proyecto_existente`` no se verifica contra el DGS: el plan pasa la puerta del «Caso base»."""
    from convertersmartgrid.adaptadores import powerfactory_binding as pfb

    llamadas = []
    monkeypatch.setattr(pfb, 'caso_base_verificado', lambda *a: llamadas.append(a) or {'A1': ['gps_barras']})
    try:
        con_vinculo.ajuste_plan(_workspace(tmp_path), 'P', _maxima(), '', .01, proyecto_existente=True)
    except Exception as exc:  # noqa: BLE001 - el vínculo de prueba no da para el plan entero; solo importa la puerta
        assert 'gps_barras' not in str(exc), exc
    assert llamadas == []


def test_015_rf79_la_recalibracion_de_la_web_lo_dice_a_la_orden():
    """015:RF-79 — «Escanear y recalibrar» marca la orden como recalibración, también la de un sistema vinculado."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    assert "'--recalibracion'" in inspect.getsource(services.recalibrar_sistema)

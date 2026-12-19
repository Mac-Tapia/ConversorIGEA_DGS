"""031:RF-47: la recalibración no espera a una proyección anual ya cancelada (Ica, 2026-12-18)."""
from tools.sistema_web import _proyeccion_cancelada


def test_la_proyeccion_cancelada_no_se_espera_y_la_viva_si():
    assert _proyeccion_cancelada({'kind': 'proyeccion_anual', 'cancel_requested': True})
    assert not _proyeccion_cancelada({'kind': 'proyeccion_anual', 'cancel_requested': False})


def test_otro_trabajo_cancelado_se_espera():
    # Un ajuste cancelado sigue con DIgSILENT hasta que cierra su paso.
    assert not _proyeccion_cancelada({'kind': 'ajuste_aplicar', 'cancel_requested': True})

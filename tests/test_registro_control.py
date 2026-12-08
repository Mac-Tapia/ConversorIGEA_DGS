"""Spec 114 (RF-122, RF-7): el veredicto de la puerta de control queda registrado junto a la política. Datos sintéticos."""
from __future__ import annotations

import json

import pytest

from convertersmartgrid.adaptadores import registro_control as rc
from convertersmartgrid.dominio import puerta_control as pc
from convertersmartgrid.dominio.reglas_conversor import huella


def _veredicto(**kw):
    sistemas = [
        {'sistema': 'S1', 'visto': True, 'vp_politica': 900.0, 'vp_escalera': 1000.0, 'violaciones_tras_escudo': 0},
        {'sistema': 'S2', 'visto': False, 'vp_politica': 480.0, 'vp_escalera': 500.0, 'violaciones_tras_escudo': 0},
    ]
    filas = [{'sistema': 'S1', 'alimentador': f'A{i:03d}', 'factible': i % 3 != 0, 'digsilent': i % 3 != 0}
             for i in range(100)]
    kw.setdefault('huella_reglas_politica', huella())
    return pc.veredicto_de_control(sistemas, filas, **kw)


def test_114_rf122_la_que_pasa_queda_registrada_en_control_con_su_evidencia(tmp_path):
    """114:RF-122: la política que pasa queda registrada en control, con la huella de su evidencia."""
    v = _veredicto()
    ruta = rc.registrar_veredicto(tmp_path, v)
    assert ruta == tmp_path / rc.FICHERO_CONTROL
    guardado = json.loads(ruta.read_text(encoding='utf-8'))
    assert guardado['modo'] == pc.CONTROL and guardado['huella_evidencia'] == v['huella_evidencia']
    modo, motivo = rc.modo_registrado(tmp_path)
    assert modo == pc.CONTROL and v['huella_evidencia'] in motivo


def test_114_rf122_sin_registro_o_en_sombra_trabaja_en_sombra(tmp_path):
    """114:RF-122 (RF-7): sin veredicto, ilegible o con motivos, la política trabaja en sombra."""
    assert rc.modo_registrado(tmp_path)[0] == pc.SOMBRA
    (tmp_path / rc.FICHERO_CONTROL).write_text('{roto', encoding='utf-8')
    assert rc.modo_registrado(tmp_path)[0] == pc.SOMBRA
    rc.registrar_veredicto(tmp_path, _veredicto(huella_reglas_politica=None))
    assert rc.modo_registrado(tmp_path) == (pc.SOMBRA, 'la puerta de control la dejó en sombra')


def test_114_rf122_con_otras_reglas_vigentes_vuelve_a_sombra(tmp_path):
    """114:RF-122 con RF-113: un control aprobado con reglas que ya no son las vigentes vuelve a sombra."""
    v = dict(_veredicto(), huella_reglas='0' * 16)
    rc.registrar_veredicto(tmp_path, v)
    modo, motivo = rc.modo_registrado(tmp_path)
    assert modo == pc.SOMBRA and 'otra vez la puerta' in motivo


def test_114_rf122_solo_registra_veredictos_de_la_puerta(tmp_path):
    """114:RF-122: un diccionario que no salió de la puerta no se registra, ni en una carpeta que no existe."""
    with pytest.raises(ValueError, match='huella_evidencia'):
        rc.registrar_veredicto(tmp_path, {'modo': pc.CONTROL, 'motivos': [], 'puertas': {}, 'huella_reglas': huella()})
    with pytest.raises(FileNotFoundError):
        rc.registrar_veredicto(tmp_path / 'no_existe', _veredicto())

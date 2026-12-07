"""Spec 114 (RF-108 a RF-113): las reglas del conversor en un solo registro, para la escalera y para los agentes.

Usuario (2026-12-07): «el conversor aplicará las lecciones aprendidas, la mejora continua; esto mismo debe ser aplicado
para el entrenamiento de MADRL, ya que tomará el control». Antes, los agentes no conocían la recalibración sin cambios
físicos (101:RF-21), el bloque sin rehacer obras (042:RF-152), el cuadre (091:RF-39) ni el diagnóstico (091:RF-40), y la
versión de sus reglas era un texto fijo. Las redes de estas pruebas son sintéticas.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.dominio import reglas_conversor as rc

RAIZ = Path(__file__).resolve().parents[1]


def test_114_rf108_cada_regla_del_registro_tiene_su_prueba_en_los_agentes():
    """114:RF-108 — una regla nueva entra al registro con su prueba: cada id del registro aparece en alguna prueba de los
    agentes o de la escalera (este fichero o los suyos). Así ninguna lección queda solo en el conversor."""
    textos = ''.join(p.read_text(encoding='utf-8') for p in (RAIZ / 'tests').glob('test_*.py')
                     if p.name != 'test_reglas_conversor.py')
    propios = Path(__file__).read_text(encoding='utf-8')
    for r in rc.REGLAS:
        assert r.ambito in rc.AMBITOS
        assert re.search(r'\d{3}:RF-\d+', r.cita), r
        assert f"'{r.id}'" in propios or f"'{r.id}'" in textos, f'{r.id} sin prueba'


def test_114_rf113_la_huella_cambia_con_cualquier_regla(monkeypatch):
    """114:RF-113 — la versión de las reglas es la huella del registro, no un texto fijo: cambia si cambia una regla."""
    antes = rc.huella()
    assert antes == rc.huella() and len(antes) == 16
    otra = rc.Regla('obras_solo_si_hay_problemas', '042:RF-31', 'mascara', 'otro texto')
    monkeypatch.setattr(rc, 'REGLAS', (*rc.REGLAS[:2], otra, *rc.REGLAS[3:]))
    assert rc.huella() != antes


def test_114_rf109_en_la_recalibracion_y_en_el_bloque_con_obras_no_hay_obras_fisicas():
    """114:RF-109 — 'recalibracion_sin_cambios_fisicos' y 'bloque_sin_rehacer_obras': el modo de trabajo decide si un
    agente puede proponer obras; «Partir de los transformadores del archivo» lo pide el operador y sí cambia."""
    assert rc.modo_de_trabajo(recalibracion=True) == 'recalibracion'
    assert rc.modo_de_trabajo(recalibracion=True, transformadores_del_archivo=True) == 'calibracion'
    assert rc.modo_de_trabajo(bloque=True, con_obras=True) == 'bloque_con_obras'
    assert rc.modo_de_trabajo(bloque=True) == 'desde_cero'
    assert not rc.obras_admitidas('recalibracion') and not rc.obras_admitidas('bloque_con_obras')
    assert rc.obras_admitidas('desde_cero') and rc.obras_admitidas('calibracion')
    with pytest.raises(ValueError):
        rc.obras_admitidas('otro')


def test_114_rf109_la_escalera_y_los_agentes_leen_el_mismo_modo():
    """114:RF-109 — la calibración del conversor (101:RF-21) decide «sin cambios físicos» con el mismo registro."""
    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_rf109', tools_en_path=True)
    for plan in ({'recalibracion': 2}, {'recalibracion': 2, 'transformadores_del_archivo': True}, {'recalibracion': 0}):
        modo = rc.modo_de_trabajo(recalibracion=bool(plan.get('recalibracion')),
                                  transformadores_del_archivo=bool(plan.get('transformadores_del_archivo')))
        assert guion.sin_cambios_fisicos(plan) is (not rc.obras_admitidas(modo))


def test_114_rf111_maniobras_solo_en_interruptor_o_seccionador():
    """114:RF-111 — 'maniobras_solo_en_interruptor_o_seccionador': un fusible o un tramo no se maniobran; un acoplador
    sin uso declarado se admite y se dice."""
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'uso': 'cbk'}) == (True, None)
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'aUsage': 'dct'})[0]
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'uso': 'fusible'})[0] is False
    assert rc.maniobra_admitida({'clase': 'ElmLne'})[0] is False
    ok, motivo = rc.maniobra_admitida({'clase': 'ElmCoup'})
    assert ok and 'no consta' in motivo


def test_114_rf110_los_episodios_que_no_cuadran_o_sin_diagnostico_no_entrenan():
    """114:RF-110 — 'episodio_que_cuadra', 'episodio_con_diagnostico': lo que el conversor no da por bueno tampoco entrena
    a los agentes; y una obra física en una recalibración, tampoco."""
    assert rc.episodio_admitido({'caso': 'Sin proyecto'}) == (True, [])
    assert not rc.episodio_admitido({'cuadre': {'estado': 'no cuadra'}})[0]
    assert rc.episodio_admitido({'cuadre': {'estado': 'cuadra'}, 'caso': 'Con proyecto', 'diagnostico': 'en norma'})[0]
    assert not rc.episodio_admitido({'caso': 'Con proyecto'})[0]
    assert not rc.episodio_admitido({'modo': 'recalibracion', 'obras': [{'clase': 'banco'}]})[0]

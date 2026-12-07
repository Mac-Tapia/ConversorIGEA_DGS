"""Spec 101 (RF-21): la recalibración solo escala demandas; transformadores y bancos quedan como estaban.

Caso real (Pisco, 2026-12-07): al recalibrar con las máximas actualizadas, la calibración restituía los transformadores del
«Caso base», ponía los de ficha en los alimentadores que no se calibraban y retiraba los bancos de la calibración anterior.
El usuario: «la recalibración sin tocar lo físico, con la actualización de cargas máximas, pero sí al final se debe hacer
un diagnóstico para ver si con proyecto no existen problemas o están fuera de los límites de la normativa». Los dobles de
DIgSILENT y de la web de estas pruebas son sintéticos.
"""
from __future__ import annotations

import threading

import pytest

from apoyo import cargar_herramienta


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_rf21', tools_en_path=True)


def test_101_rf21_la_recalibracion_no_cambia_nada_fisico_salvo_el_archivo_pedido(guion):
    """101:RF-21 — la primera calibración puede cambiar lo físico; la recalibración no, salvo «Partir de los
    transformadores del archivo», que lo pide el operador."""
    assert not guion.sin_cambios_fisicos({'recalibracion': 0})
    assert guion.sin_cambios_fisicos({'recalibracion': 2})
    assert not guion.sin_cambios_fisicos({'recalibracion': 2, 'transformadores_del_archivo': True})


def test_101_rf21_el_proyecto_en_recalibracion_no_restituye_ni_cambia_ni_retira(guion, monkeypatch):
    """101:RF-21 — con todos los alimentadores en recalibración, ni la restitución de los transformadores (RF-16, RF-19),
    ni los de ficha de los que no se calibran (RF-20), ni el retiro de bancos (039:RF-44), ni los bancos que falten
    (021:RF-64); cada informe lo dice."""
    llamadas = []
    for nombre in ('agrandados_por_una_calibracion_anterior', 'retirar_transformadores_de_la_calibracion',
                   'transformadores_de_los_que_no_se_calibran', 'retirar_bancos_de_la_calibracion',
                   '_con_bancos_que_faltan'):
        monkeypatch.setattr(guion, nombre, lambda *a, _n=nombre, **k: llamadas.append(_n) or {})
    monkeypatch.setattr(guion, '_abrir_en_sin_proyecto', lambda app, planes: None)
    monkeypatch.setattr(guion, '_red_de_la_fuente', lambda app, planes: None)
    monkeypatch.setattr(guion, 'activar_proyecto', lambda *a, **k: object())
    monkeypatch.setattr(guion, '_devolver_cargas_nuevas', lambda app, estado: None)
    monkeypatch.setattr(guion, '_huella_despues', lambda *a: None)
    monkeypatch.setattr(guion, '_ejecutar_proyecto',
                        lambda app, planes, **k: [({'feeder': p['feeder'], 'avisos': []}, 0) for p in planes])
    planes = [{'project': 'P', 'feeder': f, 'recalibracion': 1, 'completar_bancos': True} for f in ('F1', 'F2')]
    resultados = guion.ejecutar_proyecto(object(), planes)
    assert llamadas == []
    assert all(inf['sin_cambios_fisicos'] and any('Recalibración' in a for a in inf['avisos'])
               for inf, _rc in resultados)
    # La primera calibración del proyecto sí los hace.
    llamadas.clear()
    guion.ejecutar_proyecto(object(), [{**p, 'recalibracion': 0} for p in planes])
    assert 'transformadores_de_los_que_no_se_calibran' in llamadas and 'retirar_bancos_de_la_calibracion' in llamadas


class _Ctx:
    def __init__(self):
        self.lineas = []
        self.job = type('J', (), {'cancel': threading.Event()})()

    def log(self, texto):
        self.lineas.append(texto)


def test_101_rf21_la_web_no_hace_rondas_de_transformadores_en_una_recalibracion(monkeypatch):
    """101:RF-21 — las rondas de la 101 (RF-1 a RF-6) no corren si todos los informes son de recalibración, aunque una
    SED pase de su transformador: queda en el informe para el diagnóstico."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'ajuste_transformadores_varios',
                        lambda *a, **k: pytest.fail('una recalibración no cambia transformadores'))
    sobre = {'sed': 'S1', 'transformadores': [{'transformador': 'T1', 'kva': 50}], 'propuesta': {'kva': 160}}
    informes = [{'feeder': 'F1', 'cuadrado': False, 'sin_cambios_fisicos': True, 'fijas_sobre_su_transformador': [sobre]}]
    ctx = _Ctx()
    hecho = services._transformadores_hasta_converger(None, ctx, 'tok', {'informes': informes})
    assert hecho['transformadores_automaticos'] == [] and any('Recalibración' in x for x in ctx.lineas)

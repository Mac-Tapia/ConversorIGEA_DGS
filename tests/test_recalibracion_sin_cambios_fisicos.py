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


def test_101_rf23_el_proyecto_de_digsilent_solo_recalibra_demandas(guion, monkeypatch):
    """101:RF-23 — un proyecto que el conversor no creó no cambia ni retira nada físico, aunque sea su primera
    calibración: tampoco lo marcado del conversor, que en una copia lleva el trabajo del operador."""
    llamadas = []
    for nombre in ('agrandados_por_una_calibracion_anterior', 'retirar_transformadores_de_la_calibracion',
                   'transformadores_de_los_que_no_se_calibran', 'retirar_bancos_de_la_calibracion',
                   '_con_bancos_que_faltan'):
        monkeypatch.setattr(guion, nombre, lambda *a, _n=nombre, **k: llamadas.append((_n, k.get('todos'))) or {})
    monkeypatch.setattr(guion, '_abrir_en_sin_proyecto', lambda app, planes: None)
    monkeypatch.setattr(guion, '_red_de_la_fuente', lambda app, planes: None)
    monkeypatch.setattr(guion, 'activar_proyecto', lambda *a, **k: object())
    monkeypatch.setattr(guion, '_devolver_cargas_nuevas', lambda app, estado: None)
    monkeypatch.setattr(guion, '_huella_despues', lambda *a: None)
    monkeypatch.setattr(guion, '_ejecutar_proyecto',
                        lambda app, planes, **k: [({'feeder': p['feeder'], 'avisos': []}, 0) for p in planes])
    planes = [{'project': 'P(1)', 'feeder': f, 'recalibracion': 1, 'solo_demandas': True, 'completar_bancos': True,
               'transformadores_del_archivo': True} for f in ('F1', 'F2')]
    resultados = guion.ejecutar_proyecto(object(), planes)
    assert llamadas == []
    assert all(inf['sin_cambios_fisicos'] for inf, _rc in resultados)


def test_101_rf24_la_huella_distingue_solo_demandas(tmp_path):
    """101:RF-24 — con la misma medida, la huella de solo demandas no es la de antes; la de antes no cambia."""
    from convertersmartgrid.presentacion.web import services

    ws = type('W', (), {'correcciones_cabecera': [], 'correcciones_medidor': []})()
    services_correcciones = services.correcciones_vigentes
    try:
        services.correcciones_vigentes = lambda _ws, _k: []
        antes = services.firma_de_calibracion(ws, 'M1', 100.0, 20.0, '2026-08-12 19:15', 'coincidentes')
        igual = services.firma_de_calibracion(ws, 'M1', 100.0, 20.0, '2026-08-12 19:15', 'coincidentes',
                                              solo_demandas=False)
        nueva = services.firma_de_calibracion(ws, 'M1', 100.0, 20.0, '2026-08-12 19:15', 'coincidentes',
                                              solo_demandas=True)
    finally:
        services.correcciones_vigentes = services_correcciones
    assert antes == igual and nueva != antes


def test_101_rf26_sin_demanda_y_sin_converger_es_de_la_red(guion):
    """101:RF-26 — un flujo que no converge con todos los factores casi en cero señala la red, no la demanda."""
    assert guion.falla_sin_demanda([{'converge': False, 'a': {'F1': 0.53, 'F2': 0.27}},
                                    {'converge': False, 'a': {'F1': 0.0005, 'F2': 0.0}}])
    assert not guion.falla_sin_demanda([{'converge': False, 'a': {'F1': 0.53}}, {'converge': True, 'a': {'F1': 0.0}}])
    assert not guion.falla_sin_demanda([]) and not guion.falla_sin_demanda(None)
    assert guion.falla_sin_demanda([{'converge': False, 'a': 0.0004}]), 'un alimentador solo guarda el factor sin más'


class _Ctx:
    def __init__(self):
        self.lineas = []
        self.job = type('J', (), {'cancel': threading.Event()})()

    def log(self, texto):
        self.lineas.append(texto)


def test_101_rf27_las_escaladas_en_cero_por_las_perdidas_son_de_la_red():
    """101:RF-27 — LL203 de Nasca(1) (2026-12-11, cifras redondeadas): 162 escaladas, una fija de 2 329 kW, 3 485 kW de
    cabecera y 1 046 kW perdidos en el flujo porque la copia no traía su regulador. El aviso decía «revise las fijas»."""
    from convertersmartgrid.dominio.ajuste_cabecera import escaladas_casi_cero
    escaladas = {f'SE{i:05d}': 0.6 for i in range(162)}
    red = escaladas_casi_cero('LL203', escaladas, 0.0243, 2329.0, 3485.0, fijas_coincidentes=True,
                              piso={'aplicado': False, 'alcanza': False, 'piso_kw': 1.0, 'con_potencia': 162,
                                    'pisos_kw': 162.0, 'disponible_kw': 110.0}, perdidas_kw=1046.0)
    assert red['invalida'] and red['causa'] == 'RED'
    assert 'la red no lleva su carga medida' in red['aviso'] and 'revise las fijas' not in red['aviso']
    assert '1,046.0 kW (30% de la cabecera)' in red['aviso']
    # con pérdidas normales sigue la causa de siempre: las fijas
    fijas = escaladas_casi_cero('LL203', escaladas, 0.0243, 2329.0, 3485.0, fijas_coincidentes=True,
                                piso={'aplicado': False, 'alcanza': False, 'piso_kw': 1.0, 'con_potencia': 162,
                                      'pisos_kw': 162.0, 'disponible_kw': 110.0}, perdidas_kw=200.0)
    assert fijas['invalida'] and fijas['causa'] is None and 'revise las fijas' in fijas['aviso']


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

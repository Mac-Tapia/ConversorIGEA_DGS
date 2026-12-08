"""Spec 091 (RF-39 a RF-41): el cuadre de la máxima con el flujo del sistema entero y el diagnóstico de «Con proyecto».

Caso real (Pisco, 2026-12-07): la sonda a mano leyó en «Sin proyecto» PA218 a +5,0 % de su máxima y PA110 a +2,9 %, y la
cadena no lo decía. El usuario: «la verificación y contrastación del cuadre con la ejecución total de flujo con máximas
demandas también debe estar implementada […] debería salir el mismo valor, cero la diferencia o con el error de
calibración» y «al final se debe hacer un diagnóstico para ver si con proyecto no existen problemas o están fuera de los
límites de la normativa». Los resultados de estas pruebas son sintéticos.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from apoyo import cargar_herramienta

RAIZ = Path(__file__).resolve().parents[1]
from convertersmartgrid.aplicacion.resumen_casos import cuadre_de_la_maxima, diagnostico_con_proyecto


def _fila(caso, alim, kw=None, converge=True, estudio='flujo'):
    return {'caso': caso, 'alimentador': alim, 'estudio': estudio, 'converge': converge, 'cabecera_kw': kw}


RESULTADOS = [_fila('Sin proyecto', 'F1', 1004.0), _fila('Sin proyecto', 'F2', 1050.0),
              _fila('Sin proyecto', 'F3', None, converge=False), _fila('Con proyecto', 'F1', 1500.0),
              _fila('Con proyecto', 'F2', 1600.0), _fila('Con proyecto', 'F3', None, converge=False),
              _fila('Sin proyecto', 'F1', 9999.0, estudio='flujo_desequilibrado')]
OBJETIVOS = {'F1': {'kw': 1000.0, 'fecha': '2026-03-10 19:15', 'tolerancia': 0.01},
             'F2': {'kw': 1000.0, 'tolerancia': 0.01}, 'F3': {'kw': 800.0}}


def test_091_rf39_la_cabecera_del_sistema_cuadra_con_la_maxima_dentro_de_su_tolerancia():
    """091:RF-39 — la cabecera de «Sin proyecto» del flujo del sistema frente a la máxima calibrada: dentro de la
    tolerancia de la calibración cuadra; fuera, no; sin flujo o sin máxima, se dice cuál falta."""
    filas = {f['alimentador']: f for f in cuadre_de_la_maxima(RESULTADOS, OBJETIVOS, ['F1', 'F2', 'F3', 'F4'])}
    assert filas['F1']['estado'] == 'cuadra' and filas['F1']['diferencia_kw'] == pytest.approx(4.0)
    assert filas['F2']['estado'] == 'no cuadra' and filas['F2']['diferencia_pct'] == pytest.approx(5.0)
    assert filas['F3']['estado'] == 'el flujo no converge'
    assert filas['F4']['estado'] == 'sin máxima calibrada'


def test_091_rf40_el_diagnostico_de_con_proyecto_dice_lo_que_queda_fuera_de_norma():
    """091:RF-40 — en «Con proyecto», por alimentador: en norma, fuera de norma con sus violaciones, o sin converger;
    las violaciones de «Sin proyecto» no cuentan aquí."""
    violaciones = [{'caso': 'Con proyecto', 'alimentador': 'F2', 'estudio': 'flujo', 'tipo': 'tension_baja',
                    'elemento': 'B7', 'valor': 0.93, 'limite': 0.95, 'nueva': True},
                   {'caso': 'Sin proyecto', 'alimentador': 'F1', 'estudio': 'flujo', 'tipo': 'tension_baja',
                    'elemento': 'B1', 'valor': 0.94, 'limite': 0.95, 'nueva': False}]
    filas = {f['alimentador']: f for f in diagnostico_con_proyecto(RESULTADOS, violaciones, ['F1', 'F2', 'F3'])}
    assert filas['F1']['estado'] == 'en norma' and not filas['F1']['violaciones']
    assert filas['F2']['estado'] == 'fuera de norma' and filas['F2']['violaciones'][0]['elemento'] == 'B7'
    assert filas['F3']['estado'] == 'no converge'


def test_091_rf43_con_una_central_en_el_tramo_cuadra_por_zonas():
    """091:RF-43 — Nasca (07-12): NA205 tiene la central en su tramo y se calibró por zonas; la cabecera del flujo es la
    que dejó la calibración, no la máxima entera. Cuadra si cada zona quedó en su objetivo y la cabecera es la calibrada;
    si una zona se aleja, no."""
    zonas = {'arriba_kw': 1565.8, 'arriba_objetivo_kw': 1563.5, 'abajo_kw': 9846.8, 'abajo_objetivo_kw': 9760.2,
             'cabecera_calculada_kw': 1858.2, 'generacion_kw': 9627.0}
    objetivos = {'N1': {'kw': 11323.7, 'tolerancia': 0.01, 'criterio': 'ZONAS_DE_LA_CENTRAL', 'zonas': zonas}}
    fila = cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 1858.2)], objetivos, ['N1'])[0]
    assert fila['estado'] == 'cuadra' and fila['criterio'] == 'por zonas de la central'
    assert fila['diferencia_kw'] == pytest.approx(0.0) and fila['zonas_pct']['abajo'] == pytest.approx(0.887, abs=1e-3)
    lejos = {'N1': {**objetivos['N1'], 'zonas': {**zonas, 'abajo_kw': 10400.0}}}
    assert cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 1858.2)], lejos, ['N1'])[0]['estado'] == 'no cuadra'
    movida = cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 2100.0)], objetivos, ['N1'])[0]
    assert movida['estado'] == 'no cuadra'
    # Sin el criterio, la misma cifra se compara con la máxima entera, como antes.
    sin = {'N1': {'kw': 11323.7, 'tolerancia': 0.01}}
    assert cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 1858.2)], sin, ['N1'])[0]['estado'] == 'no cuadra'


def test_091_rf42_la_maxima_de_cada_alimentador_es_la_de_su_ultima_calibracion(tmp_path):
    """091:RF-42 — Nasca (07-12): doce alimentadores calibrados a las 06:57 con un token y NA205 recalibrado a las 18:34
    con otro; el cuadre toma de cada uno su último informe, en cualquier ejecución del espacio y solo del proyecto."""
    import json
    import os

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    salida = tmp_path / 'runs' / 'r1' / 'salida'
    salida.mkdir(parents=True)

    def informe(nombre, feeder, kw, cuando, proyecto='P'):
        p = salida / f'ajuste_cabecera_aplicacion_{nombre}.json'
        p.write_text(json.dumps({'project': proyecto, 'feeder': feeder, 'objetivo': {'kw': kw}, 'tolerancia': 0.01,
                                 'criterio_cuadre': 'MAXIMA', 'flujos': [1, 2, 3]}), encoding='utf-8')
        os.utime(p, (cuando, cuando))

    informe('manana_1', 'F1', 100.0, 1000)
    informe('manana_2', 'F2', 200.0, 1000)
    informe('tarde', 'F2', 210.0, 2000)
    informe('otro', 'F3', 300.0, 3000, proyecto='OTRO')
    ultimos = services.ultimo_informe_por_alimentador(ws, 'P')
    assert sorted(ultimos) == ['F1', 'F2']
    assert ultimos['F1']['objetivo']['kw'] == 100.0 and ultimos['F2']['objetivo']['kw'] == 210.0
    assert 'flujos' not in ultimos['F2'] and ultimos['F2']['criterio_cuadre'] == 'MAXIMA'
    assert services.ultimo_informe_por_alimentador(ws, '') == {}


def test_091_rf44_los_estudios_toman_la_ultima_calibracion_de_cada_alimentador_del_mismo_anio(tmp_path):
    """091:RF-44 — Nasca (07-12): el plan de los estudios con el ajuste de NA205 dejaba fuera a los otros doce, calibrados
    con otro token. Cada alimentador pedido que no está en el ajuste entra con su última calibración aplicada en otra
    ejecución, del mismo año de casos; uno de otro año o sin calibrar queda fuera, y el ajuste pedido no cambia."""
    import json
    import os

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    salida = tmp_path / 'runs' / 'r1' / 'salida'
    salida.mkdir(parents=True)

    def informe(nombre, feeder, caso, cuando):
        p = salida / f'ajuste_cabecera_aplicacion_{nombre}.json'
        p.write_text(json.dumps({'project': 'P', 'feeder': feeder, 'caso': caso, 'objetivo': {'kw': 1.0},
                                 'variacion': None, 'cuadrado': True}), encoding='utf-8')
        os.utime(p, (cuando, cuando))

    informe('manana_1', 'F1', 'Sin proyecto', 1000)
    informe('manana_2', 'F2', 'Sin proyecto', 1000)
    informe('anio_1', 'F3', 'Sin proyecto 2025', 1500)
    pedido = {'project': 'P', 'informes': [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]}
    combinado, avisos = services.ajuste_con_los_ultimos(ws, 'P', pedido, ['F9', 'F1', 'F2', 'F3', 'F4'])
    assert [i['feeder'] for i in combinado['informes']] == ['F9', 'F1', 'F2']
    assert pedido['informes'] == [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]
    assert avisos and 'F1, F2' in avisos[0] and 'F3' not in avisos[0]
    base = services.base_del_ajuste(combinado, 'P')
    assert base['feeders'] == ['F9', 'F1', 'F2'] and base['anio_casos'] is None
    assert services.ajuste_con_los_ultimos(ws, 'P', pedido, ['F9']) == (pedido, [])
    fuente = (RAIZ / 'src/convertersmartgrid/presentacion/web/services.py').read_text(encoding='utf-8')
    plan = fuente[fuente.index('def estudios_plan('):]
    assert plan.index('ajuste_con_los_ultimos(') < plan.index('base_del_ajuste(ajuste, project)'), \
        'el plan de los estudios no combina las últimas calibraciones antes de su base'

class _WebCuadre:
    """Doble de la web: el último ajuste con la máxima de cada alimentador y el resultado de los estudios."""

    def __init__(self, resultado):
        self.resultado, self.posts = resultado, []

    def get(self, ruta, params=None):
        assert ruta == '/demanda/ajuste/ultimo'
        return {'ajuste': {'id': 'aj1', 'finished_at': 1.0, 'informes': [
            {'feeder': f, 'objetivo': {'kw': o['kw']}, 'tolerancia': o.get('tolerancia')} for f, o in OBJETIVOS.items()]}}

    def post(self, ruta, json=None, **_k):
        self.posts.append(ruta)
        return {'token': 'abc123abc123'} if ruta == '/pf/estudios/plan' else {'id': 'j1'}

    def esperar(self, trabajo, limite_s=0):
        return {'id': 'j1', 'status': 'done', 'result': self.resultado}


@pytest.fixture()
def sistema(monkeypatch, tmp_path):
    h = cargar_herramienta('sistema_web.py', 'sistema_web_cuadre', tools_en_path=True)
    monkeypatch.setattr(h, 'CADENA', h.Cadena(tmp_path / 'cadena.json'))
    return h


def test_091_rf39_rf40_la_cadena_dice_el_cuadre_y_el_diagnostico_y_falla_si_no_cuadra(sistema, capsys):
    """091:RF-39, RF-40 — tras los estudios, la cadena imprime el cuadre y el diagnóstico, los guarda en su paso y
    termina con 1 si un alimentador no cuadra con su máxima; con la misma huella, los repite sin volver a DIgSILENT."""
    web = _WebCuadre({'resultados': RESULTADOS, 'violaciones': []})
    assert sistema.estudios_e_informe(web, 'P', ['F1', 'F2'], ['flujo']) == 1
    salida = capsys.readouterr().out
    assert 'F1: máxima 1,000.0 kW, DIgSILENT 1,004.0 kW' in salida and 'cuadra' in salida
    assert 'No cuadran con su máxima: F2' in salida and 'F1: en norma' in salida
    paso = sistema.CADENA.paso('estudios')
    assert [c['estado'] for c in paso['cuadre']] == ['cuadra', 'no cuadra']
    # Retomada: los mismos estudios no se repiten, pero el cuadre se dice y sigue fallando.
    web.posts.clear()
    assert sistema.estudios_e_informe(web, 'P', ['F1', 'F2'], ['flujo']) == 1
    assert web.posts == [] and 'No cuadran con su máxima: F2' in capsys.readouterr().out


def test_091_rf41_toda_orden_termina_con_el_flujo_salvo_sin_diagnostico(sistema, monkeypatch):
    """091:RF-41 — sin ``--estudios``, la orden pide el flujo del sistema al terminar; con otros estudios, el flujo
    también; con ``--sin-diagnostico``, ninguno."""
    pedidos = []
    monkeypatch.setattr(sistema, '_calibrar_y_obras', lambda args, web: 0)
    monkeypatch.setattr(sistema, 'estudios_e_informe',
                        lambda web, proyecto, feeders, estudios, informe=False: pedidos.append(list(estudios)) or 0)
    monkeypatch.setattr(sistema, 'Web', lambda *a, **k: type('W', (), {'get': lambda self, r, **k: {}})())
    monkeypatch.setattr(sistema, 'Cadena', lambda ruta: sistema.CADENA)
    base = ['--espacio', 'e', '--zonal', 'Pisco', '--demanda-dir', '.', '--proyecto', 'P', '--con-proyecto', 'F1']
    for extra in ([], ['--estudios', 'contingencias'], ['--sin-diagnostico']):
        assert sistema.main(base + extra) == 0
    assert pedidos == [['flujo'], ['flujo', 'contingencias']]

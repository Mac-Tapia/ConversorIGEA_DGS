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


def test_091_rf60_la_tension_alta_de_una_barra_de_set_compartida_se_juzga_con_la_del_flujo():
    """091:RF-60 — Pisco (2026-12-22): PI102, PI103 y PI116 salen de la misma barra de 10 kV de la SET; cada uno se calibró
    con la tensión de su máxima (PI103 a 1,0399 p.u.) y la barra, una sola, quedó en el flujo a 1,0594 por la de PI102.
    Con la de su calibración, el diagnóstico daba fuera de norma lo que la escalera no podía corregir; con la del flujo
    (``fuente_pu`` de su fila) es de la barra de la SET. Lo que pasa la del flujo sigue contando, y sin ella vale la medida."""
    alta = {'caso': 'Con proyecto', 'estudio': 'flujo', 'tipo': 'tension_alta', 'elemento': '12621', 'valor': 1.0594,
            'limite': 1.05, 'nueva': False}
    filas_res = [{**_fila('Con proyecto', 'PI103', 3314.0), 'fuente_pu': 1.0594},
                 {**_fila('Con proyecto', 'PI116', 1040.0), 'fuente_pu': 1.0594},
                 _fila('Con proyecto', 'PI117', 900.0)]
    violaciones = [{**alta, 'alimentador': 'PI103'}, {**alta, 'alimentador': 'PI116', 'valor': 1.0700},
                   {**alta, 'alimentador': 'PI117'}]
    medidas = {'PI103': 1.0399, 'PI116': 1.0466, 'PI117': 1.0399}
    filas = {f['alimentador']: f for f in diagnostico_con_proyecto(filas_res, violaciones, ['PI103', 'PI116', 'PI117'],
                                                                   fuentes_pu=medidas)}
    assert filas['PI103']['estado'] == 'en norma' and filas['PI103']['informativas'][0]['elemento'] == '12621'
    assert filas['PI116']['estado'] == 'fuera de norma'        # 1,07 pasa la barra de la SET: es del alimentador
    assert filas['PI117']['estado'] == 'fuera de norma'        # sin la del flujo, la medida en su calibración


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


def test_091_rf50_el_dedicado_valido_se_juzga_con_su_tolerancia_de_medida():
    """091:RF-50 — Pisco (11-12): PA219, solo fijas, validado por su calibración a −2,3 % (tolerancia de medida más
    pérdidas, 6,1 %); el flujo del sistema da la cabecera de la calibración y el cuadre dice «cuadra». Si el flujo da otra
    cabecera que la calibrada, «no cuadra»; sin la marca de dedicado, el 1 % de siempre."""
    dedicado = {'texto': 'PA219: sus fijas a escala 1 dan 4637.8 kW […] vale.', 'perdidas_kw': 195.66,
                'tolerancia': 0.0612}
    objetivos = {'P1': {'kw': 4746.5, 'tolerancia': 0.01, 'dedicado': dedicado, 'cabecera_calibrada_kw': 4637.8}}
    fila = cuadre_de_la_maxima([_fila('Sin proyecto', 'P1', 4637.9)], objetivos, ['P1'])[0]
    assert fila['estado'] == 'cuadra' and fila['criterio'] == 'dedicado dentro de su medida'
    assert fila['tolerancia_pct'] == pytest.approx(6.12) and fila['diferencia_pct'] == pytest.approx(-2.288, abs=1e-3)
    assert fila['aviso'] == dedicado['texto']
    # El flujo dentro del 6,1 % de la máxima pero lejos de lo calibrado: algo cambió la demanda.
    movida = cuadre_de_la_maxima([_fila('Sin proyecto', 'P1', 4500.0)], objetivos, ['P1'])[0]
    assert movida['estado'] == 'no cuadra'
    sin = {'P1': {'kw': 4746.5, 'tolerancia': 0.01, 'cabecera_calibrada_kw': 4637.8}}
    assert cuadre_de_la_maxima([_fila('Sin proyecto', 'P1', 4637.9)], sin, ['P1'])[0]['estado'] == 'no cuadra'

    import contextlib, io
    sistema_web = cargar_herramienta('sistema_web.py', 'sistema_web_cuadre_rf50')
    salida = io.StringIO()
    with contextlib.redirect_stdout(salida):
        assert sistema_web.imprimir_cuadre_y_diagnostico({'cuadre': [fila], 'diagnostico': []}) == 0
    assert 'solo fijas' in salida.getvalue() and 'tolerancia de medida 6.1 %' in salida.getvalue()


def test_091_rf48_el_alimentador_dedicado_dice_la_diferencia_de_medidores_y_no_se_recalibra():
    """091:RF-48 — Ica (08-12): SM220 tiene un solo cliente fijo de 4 580,9 kW con 4 487,5 kW en su cabecera; con 245,3 kW
    de pérdidas, la calibración deja 4 826,2 kW y lo anota como diferencia de medidores. Si el flujo da esa cabecera, el
    cuadre dice «diferencia de medidores» (la orden siguiente no lo recalibra); si da otra, no cuadra."""
    dedicado = {'diferencia_medidores': True, 'texto': 'SM220: revise el medidor del cliente o el de la cabecera.'}
    objetivos = {'D1': {'kw': 4487.5, 'tolerancia': 0.01, 'dedicado': dedicado, 'cabecera_calibrada_kw': 4826.2}}
    fila = cuadre_de_la_maxima([_fila('Sin proyecto', 'D1', 4826.23)], objetivos, ['D1'])[0]
    assert fila['estado'] == 'diferencia de medidores' and fila['criterio'] == 'alimentador dedicado'
    assert fila['medidores_pct'] == pytest.approx(7.548, abs=1e-3) and fila['aviso'] == dedicado['texto']
    otra = cuadre_de_la_maxima([_fila('Sin proyecto', 'D1', 5100.0)], objetivos, ['D1'])[0]
    assert otra['estado'] == 'no cuadra'
    # Sin la marca de la calibración, la misma cifra se compara con la máxima del libro, como antes.
    sin = {'D1': {'kw': 4487.5, 'tolerancia': 0.01, 'cabecera_calibrada_kw': 4826.2}}
    assert cuadre_de_la_maxima([_fila('Sin proyecto', 'D1', 4826.23)], sin, ['D1'])[0]['estado'] == 'no cuadra'

    sistema_web = cargar_herramienta('sistema_web.py', 'sistema_web_cuadre')
    cadena = sistema_web.Cadena()
    cadena.datos['pasos']['estudios'] = {'cuadre': [fila, otra | {'alimentador': 'D2'}]}
    a_recalibrar, por_revisar = sistema_web.sin_cuadrar_de_la_cadena(cadena)
    assert a_recalibrar == ['D2'] and not por_revisar                    # el dedicado no se manda a recalibrar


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
    # La revisión del 07-12: F1, calibrado para los casos de siempre y DESPUÉS para 2025, entra con su calibración del
    # año que se estudia; antes la de 2025 la tapaba y F1 salía «no está calibrado».
    informe('anio_f1', 'F1', 'Sin proyecto 2025', 2000)
    pedido = {'project': 'P', 'informes': [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]}
    combinado, avisos, motivos = services.ajuste_con_los_ultimos(ws, 'P', pedido, ['F9', 'F1', 'F2', 'F3', 'F4'])
    assert [i['feeder'] for i in combinado['informes']] == ['F9', 'F1', 'F2']
    assert next(i for i in combinado['informes'] if i['feeder'] == 'F1')['caso'] == 'Sin proyecto'
    assert pedido['informes'] == [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]
    assert avisos and 'F1, F2' in avisos[0] and 'F3' not in avisos[0]
    assert motivos == {'F3': 'solo está calibrado para los casos de 2025'}, motivos
    base = services.base_del_ajuste(combinado, 'P')
    assert base['feeders'] == ['F9', 'F1', 'F2'] and base['anio_casos'] is None
    assert services.ajuste_con_los_ultimos(ws, 'P', pedido, ['F9']) == (pedido, [], {})
    de_2025 = {'project': 'P', 'informes': [{'feeder': 'F9', 'caso': 'Sin proyecto 2025', 'objetivo': {'kw': 2.0}}]}
    combinado, _avisos, motivos = services.ajuste_con_los_ultimos(ws, 'P', de_2025, ['F9', 'F1', 'F2', 'F3'])
    assert [i['feeder'] for i in combinado['informes']] == ['F9', 'F1', 'F3']
    assert motivos == {'F2': 'solo está calibrado para los casos de siempre, no los de este año'}
    fuente = (RAIZ / 'src/convertersmartgrid/presentacion/web/services.py').read_text(encoding='utf-8')
    plan = fuente[fuente.index('def estudios_plan('):]
    assert plan.index('ajuste_con_los_ultimos(') < plan.index('base_del_ajuste(ajuste, project)'), \
        'el plan de los estudios no combina las últimas calibraciones antes de su base'


def _espacio_con_informes(tmp_path):
    """Un espacio con su ejecución y una función para dejar en ella informes de calibración con su hora."""
    import json
    import os

    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    salida = tmp_path / 'runs' / 'r1' / 'salida'
    salida.mkdir(parents=True)

    def informe(nombre, feeder, cuando, **extra):
        p = salida / f'ajuste_cabecera_aplicacion_{nombre}.json'
        p.write_text(json.dumps({'project': 'P', 'feeder': feeder, 'caso': 'Sin proyecto', 'objetivo': {'kw': 1.0},
                                 'cuadrado': True, **extra}), encoding='utf-8')
        os.utime(p, (cuando, cuando))

    return ws, informe


def test_091_rf44_sin_alimentadores_pedidos_entran_todos_los_calibrados(tmp_path):
    """091:RF-44 — la orden de un zonal sin ``--alimentadores`` planea los estudios con ``feeders: []``: tras recalibrar
    NA205 aparte, el ajuste solo lo traía a él y los otros doce seguían «sin flujo del sistema». Sin pedidos, entran
    todos los calibrados del proyecto en el año del ajuste; el aviso no dice «otra ejecución» si es la misma."""
    from convertersmartgrid.presentacion.web import services

    ws, informe = _espacio_con_informes(tmp_path)
    informe('manana_1', 'F1', 1000)
    informe('manana_2', 'F2', 1000)
    informe('otro_anio', 'F3', 1000, caso='Sin proyecto 2025')
    pedido = {'project': 'P', 'informes': [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]}
    combinado, avisos, motivos = services.ajuste_con_los_ultimos(ws, 'P', pedido, [])
    assert [i['feeder'] for i in combinado['informes']] == ['F9', 'F1', 'F2'] and motivos == {}
    assert avisos and 'F1, F2' in avisos[0] and 'otra ejecución' not in avisos[0], avisos
    assert 'otra calibración del proyecto' in avisos[0]


def test_091_rf42_rf44_un_intento_fallido_no_tapa_la_calibracion_aplicada(tmp_path):
    """091:RF-42, RF-44 — F1 se calibra a las 06:57; a las 12:00 un intento de recalibrarlo falla («no tiene ElmFeeder con
    cabecera») sin tocar la red. El cuadre y los estudios siguen con la de las 06:57: antes el fallido, más reciente,
    sacaba a F1 de los estudios con el error viejo y el cuadre decía «sin máxima calibrada»."""
    from convertersmartgrid.presentacion.web import services

    ws, informe = _espacio_con_informes(tmp_path)
    informe('a', 'F1', 1000, objetivo={'kw': 500.0})
    informe('b', 'F1', 2000, error='F1 no tiene ElmFeeder con cabecera', objetivo=None)
    informe('c', 'F2', 2500, calibracion_revertida=True, objetivo={'kw': 9.0})
    informe('d', 'F2', 1500, objetivo={'kw': 300.0})
    informe('e', 'F3', 3000, no_empezado=True)
    ultimos = services.ultimo_informe_por_alimentador(ws, 'P')
    assert ultimos['F1']['objetivo'] == {'kw': 500.0} and ultimos['F2']['objetivo'] == {'kw': 300.0}
    assert 'F3' not in ultimos
    pedido = {'project': 'P', 'informes': [{'feeder': 'F9', 'caso': 'Sin proyecto', 'objetivo': {'kw': 2.0}}]}
    combinado, _avisos, _motivos = services.ajuste_con_los_ultimos(ws, 'P', pedido, ['F9', 'F1', 'F2', 'F3'])
    base = services.base_del_ajuste(combinado, 'P')
    assert base['feeders'] == ['F9', 'F1', 'F2'] and base['excluidos'] == []


def test_091_rf42_el_cuadre_toma_la_calibracion_de_los_casos_de_siempre(tmp_path):
    """091:RF-42 (025:RF-37) — el cuadre compara con la cabecera de «Sin proyecto»: F1 calibrado para los casos de siempre
    con 5 000 kW y después para «Sin proyecto 2025» con 4 700 kW da su máxima de 5 000; antes tomaba la de 2025 y decía
    «no cuadra» (+6,4 %) con un flujo que tiene la de 2026."""
    from convertersmartgrid.presentacion.web import services

    ws, informe = _espacio_con_informes(tmp_path)
    informe('siempre', 'F1', 1000, objetivo={'kw': 5000.0})
    informe('de_2025', 'F1', 2000, caso='Sin proyecto 2025', objetivo={'kw': 4700.0})
    informe('solo_2025', 'F2', 2000, caso='Sin proyecto 2025', objetivo={'kw': 100.0})
    ultimos = services.ultimo_informe_por_alimentador(ws, 'P')
    assert ultimos['F1']['objetivo'] == {'kw': 5000.0} and 'F2' not in ultimos


def test_091_rf43_la_zona_quieta_no_decide_el_cuadre():
    """091:RF-43 (021:RF-45) — NA205 con su zona de abajo de solo clientes fijos: la calibración la deja quieta y cuadra
    con la de arriba (+0,15 %) aunque abajo quede a −2,7 %. El cuadre dice el −2,7 % y no lo juzga; sin
    ``zonas_ajustadas`` (un informe anterior) juzga las dos, como antes."""
    zonas = {'arriba_kw': 1565.8, 'arriba_objetivo_kw': 1563.5, 'abajo_kw': 9496.7, 'abajo_objetivo_kw': 9760.2,
             'cabecera_calculada_kw': 1858.2, 'generacion_kw': 9627.0, 'zonas_ajustadas': ['arriba']}
    objetivos = {'N1': {'kw': 11323.7, 'tolerancia': 0.01, 'criterio': 'ZONAS_DE_LA_CENTRAL', 'zonas': zonas}}
    fila = cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 1858.2)], objetivos, ['N1'])[0]
    assert fila['estado'] == 'cuadra' and fila['zonas_que_deciden'] == ['arriba']
    assert fila['zonas_pct']['abajo'] == pytest.approx(-2.7, abs=0.01)
    sin_dato = {'N1': {**objetivos['N1'], 'zonas': {k: v for k, v in zonas.items() if k != 'zonas_ajustadas'}}}
    assert cuadre_de_la_maxima([_fila('Sin proyecto', 'N1', 1858.2)], sin_dato, ['N1'])[0]['estado'] == 'no cuadra'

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

    def trabajo(self, ident):
        assert ident == 'j1'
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


def test_091_rf49_retomada_rehace_el_diagnostico_con_el_criterio_vigente_sin_volver_a_digsilent(sistema, capsys):
    """091:RF-49 — Nasca (10-12): los estudios hechos con el criterio anterior daban fuera de norma por una barra de baja
    de una SED. Retomada la orden con la misma huella, el diagnóstico se rehace sobre las medidas guardadas del trabajo
    con el criterio vigente (solo barras de media, 042:RF-155), sin lanzar estudios en DIgSILENT."""
    def medida(caso, barras):
        return {'caso': caso, 'alimentador': 'F1', 'estudio': 'flujo', 'converge': True, 'cabecera_kw': 1004.0,
                'barras': barras, 'barras_mt': ['MT1'], 'elementos': [['L1 ElmLne 40.0']]}

    vieja = {'caso': 'Con proyecto', 'alimentador': 'F1', 'estudio': 'flujo', 'tipo': 'tension_baja',
             'elemento': 'BT1', 'valor': 0.90, 'limite': 0.95, 'nueva': 'sí'}
    resultado = {'resultados': [_fila('Sin proyecto', 'F1', 1004.0), _fila('Con proyecto', 'F1', 1500.0)],
                 'violaciones': [vieja],
                 'medidas': [medida('Sin proyecto', ['MT1 0.99', 'BT1 0.97']),
                             medida('Con proyecto', [['MT1', 0.98], 'BT 1 0.90'])],
                 'limites': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0,
                             'origen': 'perfil'}}
    web = _WebCuadre(resultado)
    sistema.estudios_e_informe(web, 'P', ['F1'], ['flujo'])
    assert 'F1: fuera de norma: tension_baja en BT1' in capsys.readouterr().out    # el criterio con que se hizo
    web.posts.clear()
    assert sistema.estudios_e_informe(web, 'P', ['F1'], ['flujo']) == 0
    salida = capsys.readouterr().out
    assert web.posts == [] and 'F1: en norma' in salida and 'BT1' not in salida
    assert [d['estado'] for d in sistema.CADENA.paso('estudios')['diagnostico']] == ['en norma']


class _WebPorAlimentador(_WebCuadre):
    """Doble de la web que responde a ``por_alimentador`` como ``/demanda/ajuste/ultimo`` (app.py) y anota lo pedido."""

    def __init__(self, resultado, por_alimentador):
        super().__init__(resultado)
        self.por_alimentador, self.pedidos = por_alimentador, []

    def get(self, ruta, params=None):
        self.pedidos.append(dict(params or {}))
        respuesta = super().get(ruta, params)
        if (params or {}).get('por_alimentador') == 'true':
            respuesta['por_alimentador'] = self.por_alimentador
        return respuesta


def test_091_rf42_rf43_la_cadena_pide_la_ultima_de_cada_uno_y_pasa_su_criterio(sistema, capsys):
    """091:RF-42, RF-43 — la cadena de ``tools/sistema_web.py``: pide ``por_alimentador``, ese informe manda sobre el del
    último ajuste y su ``criterio_cuadre`` llega al cuadre como criterio, con las zonas. Nasca (07-12): sin la petición,
    los doce volvían a «sin máxima calibrada»; leyendo otra clave, NA205 volvía a «no cuadra» al −83,6 %."""
    zonas = {'arriba_kw': 1565.8, 'arriba_objetivo_kw': 1563.5, 'abajo_kw': 9846.8, 'abajo_objetivo_kw': 9760.2,
             'cabecera_calculada_kw': 1858.2, 'generacion_kw': 9627.0, 'zonas_ajustadas': ['arriba']}
    por = {'F1': {'objetivo': {'kw': 1004.0}, 'tolerancia': 0.01},
           'N1': {'objetivo': {'kw': 11323.7}, 'tolerancia': 0.01, 'criterio_cuadre': 'ZONAS_DE_LA_CENTRAL',
                  'zonas': zonas}}
    resultado = {'resultados': [_fila('Sin proyecto', 'F1', 1004.0), _fila('Sin proyecto', 'N1', 1858.2)],
                 'violaciones': []}
    web = _WebPorAlimentador(resultado, por)
    rc, hecho = sistema.cuadre_y_diagnostico(web, 'P', ['F1', 'N1'], resultado)
    assert {'project': 'P', 'por_alimentador': 'true'} in web.pedidos
    filas = {c['alimentador']: c for c in hecho['cuadre']}
    # F1: el del último ajuste dice 1 000 kW; manda su última calibración, 1 004 kW.
    assert filas['F1']['maxima_kw'] == 1004.0 and filas['F1']['estado'] == 'cuadra'
    assert filas['N1']['criterio'] == 'por zonas de la central' and filas['N1']['estado'] == 'cuadra'
    assert rc == 0
    salida = capsys.readouterr().out
    assert 'N1: máxima 11,323.7 kW con la central (9,627.0 kW), por zonas: arriba +0.15 %, abajo +0.89 % (quieta, ' \
           'no decide)' in salida, salida


class _WebAjusteFallido(_WebPorAlimentador):
    """Doble cuyo último ajuste trae informes que no valen para el cuadre: uno fallido y uno de «Sin proyecto 2025»."""

    def __init__(self, resultado, por_alimentador, informes_del_ajuste):
        super().__init__(resultado, por_alimentador)
        self.informes_del_ajuste = informes_del_ajuste

    def get(self, ruta, params=None):
        respuesta = super().get(ruta, params)
        respuesta['ajuste']['informes'] = self.informes_del_ajuste
        return respuesta


def test_091_rf42_la_cadena_no_completa_con_un_intento_fallido_ni_con_otro_anio(sistema, capsys):
    """091:RF-42 — lo que ``por_alimentador`` no trae, la cadena lo completa con el último ajuste solo si es una
    calibración aplicada de los casos de siempre (el mismo criterio que la web, ``vale_para_el_cuadre``). Un intento
    fallido (con ``error``) o una calibración de «Sin proyecto 2025» no entraron en el flujo de «Sin proyecto»: con su
    máxima la orden terminaba en 1 con un «no cuadra» falso; ahora sale «sin máxima calibrada». El tercero, válido, sí
    completa."""
    informes = [{'feeder': 'F1', 'objetivo': {'kw': 4700.0}, 'error': 'no tiene ElmFeeder con cabecera'},
                {'feeder': 'F2', 'objetivo': {'kw': 4700.0}, 'caso': 'Sin proyecto 2025'},
                {'feeder': 'F3', 'objetivo': {'kw': 5000.0}, 'tolerancia': 0.01, 'caso': 'Sin proyecto'}]
    resultado = {'resultados': [_fila('Sin proyecto', f, 5000.0) for f in ('F1', 'F2', 'F3')], 'violaciones': []}
    web = _WebAjusteFallido(resultado, {}, informes)
    rc, hecho = sistema.cuadre_y_diagnostico(web, 'P', ['F1', 'F2', 'F3'], resultado)
    estados = {c['alimentador']: c['estado'] for c in hecho['cuadre']}
    assert estados == {'F1': 'sin máxima calibrada', 'F2': 'sin máxima calibrada', 'F3': 'cuadra'}
    assert rc == 0 and 'No cuadran' not in capsys.readouterr().out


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


def test_091_rf52_el_fuera_de_servicio_no_es_un_flujo_que_no_converge():
    """091:RF-52 — Pisco (2026-12-12): SI114, sin cargas y fuera de servicio, salía «el flujo no converge» con el flujo
    convergido; sin convergir sigue diciéndose así."""
    from convertersmartgrid.aplicacion.resumen_casos import CASOS, ESTUDIO_DEL_CUADRE, cuadre_de_la_maxima

    fila = {'caso': CASOS['sin_proyecto'], 'estudio': ESTUDIO_DEL_CUADRE, 'converge': True, 'cabecera_kw': None}
    objetivos = {'A1': {'kw': 24.0}, 'A2': {'kw': 30.0}}
    filas = [{**fila, 'alimentador': 'A1'}, {**fila, 'alimentador': 'A2', 'converge': False}]
    estados = {c['alimentador']: c['estado'] for c in cuadre_de_la_maxima(filas, objetivos, ['A1', 'A2'])}
    assert estados == {'A1': 'fuera de servicio', 'A2': 'el flujo no converge'}


def test_091_rf51_la_web_pide_el_flujo_y_el_resumen_ejecutivo_con_su_casilla():
    """091:RF-51 — la casilla «Resumen ejecutivo al final» de la recalibración pide en la misma orden el flujo del sistema
    y el resumen ejecutivo; su prueba de comportamiento está en ``frontend/test/operadorWeb.test.mjs``."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'features' / 'powerfactory'
    assert "if (e.resumen) { c.estudios = ['flujo']; c.informe = true; }" in (raiz / 'operadorWeb.ts').read_text(encoding='utf-8')
    assert 'Resumen ejecutivo al final' in (raiz / 'BotonesOperador.tsx').read_text(encoding='utf-8')

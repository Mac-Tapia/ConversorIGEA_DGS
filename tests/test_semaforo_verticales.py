"""Semáforo por vertical: verde, ámbar o rojo según sus specs, sus tareas abiertas, la aceptación y sus evidencias
(100:RF-25 a RF-32).

Plan a producción PM-24: para decidir qué vertical entra en producción había que cruzar a mano el estado de las specs,
sus tareas abiertas y la última aceptación. Las pruebas usan estados inventados para cada color y, al final, el recurso
real del repositorio para comprobar que cada spec declarada existe.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
RECURSO = RAIZ / 'src' / 'convertersmartgrid' / 'recursos' / 'estado_specs.json'


def _dominio():
    from convertersmartgrid.dominio import semaforo_verticales
    return semaforo_verticales


def _vertical(tabla: dict, clave: str) -> dict:
    return next(v for v in tabla['verticales'] if v['clave'] == clave)


def _sin_abiertas(_n: str) -> list:
    return []


SELLO = {'version': 'a' * 40, 'fecha': '2026-11-28T22:05:00+00:00',
         'casos': {'txt-alimentador': {'estado': 'aceptado', 'fin': '2026-11-28T17:00:00+00:00'}}}


def test_100_rf25_las_nueve_verticales_con_sus_specs_y_sin_empresa():
    """100:RF-25 — calibración, «Con proyecto», PIT, VAD, VNR, PIDE, pronóstico, asistente y agentes, cada una con specs
    que existen en el recurso real y no están retiradas; ningún nombre de una empresa en el módulo."""
    m = _dominio()
    claves = [v.clave for v in m.VERTICALES]
    assert claves == ['calibracion', 'con_proyecto', 'pit', 'vad', 'vnr', 'pide', 'pronostico', 'asistente',
                      'agentes']
    estados = json.loads(RECURSO.read_text(encoding='utf-8'))['estados']
    for v in m.VERTICALES:
        assert v.specs, v.clave
        for n in v.specs:
            assert estados.get(n) not in (None, 'retirada', 'reservada'), (v.clave, n)
    assert [v.clave for v in m.VERTICALES if v.aceptacion] == ['calibracion']
    texto = Path(m.__file__).read_text(encoding='utf-8')
    # Sin convenciones de una empresa (CRS, escala); los nombres reales los vigila test_sin_nombres_reales con su
    # lista local, fuera de git (MEJ7-NOMBRES).
    assert not re.search(r'EPSG|NA2\d\d', texto, re.I)


def test_100_rf28_verde_con_todo_cumplido_y_el_sello_de_la_version():
    """100:RF-28 — todas las specs cumplidas, sin tareas abiertas y, donde recorre la aceptación, el sello vigente."""
    m = _dominio()
    tabla = m.semaforo(lambda _n: 'cumplida', _sin_abiertas, version='a' * 40, aceptacion_vigente=SELLO,
                       ultima_aceptacion=SELLO, informes=[SELLO])
    assert {v['color'] for v in tabla['verticales']} == {'verde'}
    assert all(v['motivos'] == [] for v in tabla['verticales'])
    assert tabla['resumen'] == {'verde': 9, 'ambar': 0, 'rojo': 0}


def test_100_rf26_rojo_por_spec_sin_implementar_ilegible_o_evidencia_fallida():
    """100:RF-26 — una spec «aprobada», un estado que no se lee o el último informe de aceptación con un caso fallido
    ponen la vertical en rojo, con su motivo."""
    m = _dominio()
    pit = next(v for v in m.VERTICALES if v.clave == 'pit').specs[0]
    tabla = m.semaforo(lambda n: 'aprobada' if n == pit else 'cumplida',
                       lambda n: [{'id': 'T9', 'digsilent': False}] if n == pit else [],
                       version='a' * 40, aceptacion_vigente=SELLO, ultima_aceptacion=SELLO)
    v = _vertical(tabla, 'pit')
    assert v['color'] == 'rojo' and any(pit in x and 'T9' in x for x in v['motivos'])
    assert _vertical(tabla, 'vad')['color'] == 'verde'

    ilegible = m.semaforo(lambda _n: None, _sin_abiertas, version='x', aceptacion_vigente=None,
                          ultima_aceptacion=None)
    assert {v['color'] for v in ilegible['verticales']} == {'rojo'}

    fallido = {'version': 'a' * 40, 'fin': '2026-12-01T10:00:00+00:00',
               'casos': {'vnr-sistema': {'estado': 'fallo', 'causa': 'no converge'},
                         'txt-alimentador': {'estado': 'aceptado'}}}
    con_fallo = m.semaforo(lambda _n: 'cumplida', _sin_abiertas, version='a' * 40, aceptacion_vigente=SELLO,
                           ultima_aceptacion=SELLO, informes=[SELLO, fallido])
    cal = _vertical(con_fallo, 'calibracion')
    assert cal['color'] == 'rojo' and any('vnr-sistema' in x for x in cal['motivos'])
    assert cal['evidencia']['ok'] is False
    # El informe fallido es más reciente que el sello: manda él; uno anterior al sello no.
    viejo = {**fallido, 'fin': '2026-11-01T10:00:00+00:00'}
    assert _vertical(m.semaforo(lambda _n: 'cumplida', _sin_abiertas, version='a' * 40, aceptacion_vigente=SELLO,
                                ultima_aceptacion=SELLO, informes=[SELLO, viejo]), 'calibracion')['color'] == 'verde'


def test_100_rf27_ambar_por_digsilent_pendiente_o_sin_sello_de_la_version():
    """100:RF-27, RF-29 — una spec «implementada» con su tarea de DIgSILENT, o la versión en uso sin sello cuando la
    aceptación recorre la vertical, dan ámbar; el motivo dice la última aceptación de otra versión."""
    m = _dominio()
    pide = next(v for v in m.VERTICALES if v.clave == 'pide').specs[0]
    tabla = m.semaforo(lambda n: 'implementada' if n == pide else 'cumplida',
                       lambda n: [{'id': 'T4', 'digsilent': True}] if n == pide else [],
                       version='b' * 40, aceptacion_vigente=None, ultima_aceptacion=SELLO)
    v = _vertical(tabla, 'pide')
    assert v['color'] == 'ambar' and any('T4' in x and 'DIgSILENT' in x for x in v['motivos'])
    spec = next(s for s in v['specs'] if s['spec'] == pide)
    assert spec == {'spec': pide, 'estado': 'implementada', 'abiertas': [{'id': 'T4', 'digsilent': True}]}
    cal = _vertical(tabla, 'calibracion')
    assert cal['color'] == 'ambar'
    assert any('aaaaaaaaaaaa' in x and '28-11-2026' in x for x in cal['motivos'])
    assert _vertical(tabla, 'pit')['color'] == 'verde'          # la aceptación no recorre el PIT
    assert tabla['ultima_aceptacion'] == {'version': 'a' * 40, 'fecha': SELLO['fecha'], 'de_la_version_en_uso': False}


def test_100_rf29_rf30_el_recurso_lleva_las_tareas_abiertas_por_spec():
    """100:RF-29, RF-30 — el recurso de la entrega trae, por spec, sus tareas abiertas y si son de DIgSILENT, igual que
    las tareas de ``specs/``."""
    from apoyo import cargar_herramienta

    es = cargar_herramienta('estado_specs.py')
    datos = json.loads(RECURSO.read_text(encoding='utf-8'))
    esperadas = {s.numero: [{'id': t.id, 'digsilent': t.digsilent} for t in s.abiertas]
                 for s in es.leer_specs(RAIZ) if s.abiertas}
    assert datos['abiertas'] == esperadas
    m = _dominio()
    estado_de, abiertas_de = m.lectores_del_recurso(datos)
    alguna = next(iter(esperadas))
    assert abiertas_de(alguna) == esperadas[alguna]
    assert estado_de(alguna) == datos['estados'][alguna]
    assert m.lectores_del_recurso({})[0]('001') is None


def test_100_rf29_ultimo_sello_de_cualquier_version(tmp_path):
    """100:RF-29 — el sello aceptado más reciente, sea de la versión que sea; los ilegibles y los no aceptados no."""
    from convertersmartgrid.aplicacion.sello_aceptacion import ESQUEMA_SELLO, ultimo_sello

    assert ultimo_sello(tmp_path / 'no_hay') is None
    for nombre, fecha, veredicto in (('a', '2026-11-20T00:00:00', 'aceptada'), ('b', '2026-11-28T00:00:00', 'aceptada'),
                                     ('c', '2026-12-01T00:00:00', 'rechazada')):
        (tmp_path / f'sello_{nombre}.json').write_text(json.dumps(
            {'esquema': ESQUEMA_SELLO, 'veredicto': veredicto, 'version': nombre, 'fecha': fecha}), encoding='utf-8')
    (tmp_path / 'sello_roto.json').write_text('{', encoding='utf-8')
    assert ultimo_sello(tmp_path)['version'] == 'b'


def test_100_rf31_la_ruta_sirve_el_semaforo(tmp_path, monkeypatch):
    """100:RF-31 — ``GET /api/estudios/semaforo`` con las nueve verticales, del recurso real, y su contrato en el
    OpenAPI."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.setenv('CSG_ACEPTACION_DATA', str(tmp_path / 'sellos'))
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        r = cliente.get('/api/estudios/semaforo')
        assert r.status_code == 200, r.text
        tabla = r.json()
        esquema = cliente.get('/openapi.json').json()
    ref = esquema['paths']['/api/estudios/semaforo']['get']['responses']['200']['content']['application/json']['schema']
    assert ref['$ref'].endswith('/SemaforoVerticalesRespuesta')
    assert len(tabla['verticales']) == 9
    estados = json.loads(RECURSO.read_text(encoding='utf-8'))['estados']
    for v in tabla['verticales']:
        assert v['color'] in ('verde', 'ambar', 'rojo')
        for s in v['specs']:
            assert s['estado'] == estados[s['spec']]
    # Sin sellos en la carpeta, la vertical que recorre la aceptación no sale verde.
    assert _vertical(tabla, 'calibracion')['color'] != 'verde'
    assert tabla['ultima_aceptacion'] is None


def test_100_rf32_la_orden_escribe_texto_y_json_y_sale_con_1_en_rojo(tmp_path):
    """100:RF-32 — texto o ``--json``; 1 si alguna vertical está en rojo, 0 si no; el informe de aceptación cuenta."""
    recurso = tmp_path / 'estado.json'
    m = _dominio()
    todas = sorted({n for v in m.VERTICALES for n in v.specs})
    recurso.write_text(json.dumps({'version': 1, 'estados': {n: 'cumplida' for n in todas}, 'abiertas': {}}),
                       encoding='utf-8')
    sellos = tmp_path / 'sellos'
    sellos.mkdir()
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    orden = [sys.executable, str(RAIZ / 'tools' / 'semaforo_verticales.py'), '--recurso', str(recurso),
             '--sellos', str(sellos), '--version', 'c' * 40]
    r = subprocess.run([*orden, '--json'], capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
    assert r.returncode == 0, r.stdout + r.stderr          # sin sello: calibración en ámbar, nada en rojo
    datos = json.loads(r.stdout)
    assert _vertical(datos, 'calibracion')['color'] == 'ambar'
    informe = tmp_path / 'informe.json'
    informe.write_text(json.dumps({'version': 'c' * 40, 'fin': '2026-12-05T10:00:00+00:00',
                                   'casos': {'mdb-varios': {'estado': 'fallo', 'causa': 'sin datos'}}}),
                       encoding='utf-8')
    t = subprocess.run([*orden, '--informe', str(informe)], capture_output=True, text=True, encoding='utf-8', env=env,
                       timeout=120)
    assert t.returncode == 1, t.stdout + t.stderr
    assert 'rojo' in t.stdout and 'mdb-varios' in t.stdout


@pytest.mark.parametrize('falta', ['estado', 'abiertas'])
def test_100_rf30_recurso_incompleto_no_da_verde(falta):
    """100:RF-30 — sin estados que leer todo sale rojo; sin la lista de abiertas se leen como ninguna, y el color sale
    solo del estado."""
    m = _dominio()
    datos = {'estados': {n: 'cumplida' for v in m.VERTICALES for n in v.specs}}
    if falta == 'estado':
        datos = {}
    estado_de, abiertas_de = m.lectores_del_recurso(datos)
    tabla = m.semaforo(estado_de, abiertas_de, version='a' * 40, aceptacion_vigente=SELLO, ultima_aceptacion=SELLO)
    colores = {v['color'] for v in tabla['verticales']}
    assert colores == ({'rojo'} if falta == 'estado' else {'verde'})

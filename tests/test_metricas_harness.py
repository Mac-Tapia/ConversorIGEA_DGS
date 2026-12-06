"""Métricas del harness: puertas, trabajos de la web y turno de la suite, sumados por tipo (102:RF-36 a RF-43).

El 05-12 seis puertas corrieron a la vez y varias murieron sin JUnit (0xC00000FD, 0xC0000005); nadie lo supo hasta leer
los registros a mano. Estas pruebas reproducen esa forma con registros sintéticos de la cola (``cola_puerta.ps1``), los
veredictos que guarda ``tools/puerta_calidad.py``, el diario de operaciones de la web (061) y el turno de la suite (106).

Este fichero no nombra la tarjeta por su sigla: el conftest marcaría sus pruebas como de esa tarjeta (106:RF-6) y la
puerta las haría esperar su turno; las líneas del registro salen de ``MARCA_TURNO`` de la herramienta.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pytest

from apoyo import cargar_herramienta

RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def mh():
    return cargar_herramienta('metricas_harness.py')


def _registro(ruta: Path, lineas: list[str], fin: datetime) -> Path:
    ruta.write_text('\n'.join(lineas) + '\n', encoding='utf-8')
    marca = fin.timestamp()
    os.utime(ruta, (marca, marca))
    return ruta


def _corrida_cola(arbol: str, desde: str, commit: str, fin: str, cuerpo: list[str], rc: int) -> list[str]:
    return [f'{desde} [cola] esperando plaza para {arbol}', f'{desde} [cola] plaza Global\\csg-puerta-plaza-1',
            f'{commit} [cola] git commit (con su gancho)', *cuerpo, f'{fin} [cola] fin rc={rc} HEAD=abc1234 mensaje']


def test_102_rf38_rf42_seis_puertas_a_la_vez_y_caidas_sin_junit(mh, tmp_path):
    """102:RF-38, RF-42 — las caídas nativas sin JUnit del 05-12 (0xC00000FD, 0xC0000005 y 0xC0000409) se cuentan
    aparte, con su código en hexadecimal, y se ve que corrían seis puertas a la vez."""
    dia = datetime(2026, 12, 5, 12, 0, 0)
    codigos = [3221225725, 3221225477, None, None, 3221226505, None]
    for i, codigo in enumerate(codigos):
        if codigo:
            cuerpo = ['Puerta del commit: 117 ficheros de prueba.',
                      f'Puerta de calidad: pytest (suite) terminó con el código {codigo} sin dejar resultado.']
            rc = 1
        else:
            cuerpo = ['Puerta del commit: 40 ficheros de prueba.',
                      'Puerta de calidad: 900 pruebas, 0 fallidas, 0 omitidas.']
            rc = 0
        _registro(tmp_path / f'p{i}.log',
                  _corrida_cola(f'X:/wt_{i}', f'07:0{i}:00', f'07:0{i}:30', '07:40:00', cuerpo, rc), dia)
    corridas, errores = mh.leer_registros([tmp_path])
    assert errores == []
    assert len(corridas) == 6
    m = mh.metricas(corridas=corridas)
    commit = m['puertas']['commit']
    assert commit['corridas'] == 6
    assert commit['caidas_sin_resultado'] == 3
    assert commit['codigos_de_caida'] == {'0xC00000FD': 1, '0xC0000005': 1, '0xC0000409': 1}
    assert commit['fallidas'] == 0                         # una caída no es una prueba fallida
    assert commit['simultaneas_max'] == 6
    caidas = [c for c in corridas if c['resultado'] == 'caida']
    assert {c['codigo'] for c in caidas} == {'0xC00000FD', '0xC0000005', '0xC0000409'}


def test_102_rf38_codigos_de_pytest_y_negativos(mh):
    """102:RF-38 — los códigos de pytest (0 a 5) se dejan en decimal; los de Windows, en hexadecimal de 32 bits."""
    assert mh.codigo_legible(1) == '1'
    assert mh.codigo_legible(3221225725) == '0xC00000FD'
    assert mh.codigo_legible(-1073741571) == '0xC00000FD'
    assert mh.codigo_legible(3221226505) == '0xC0000409'
    assert mh.codigo_legible(4294967295) == '0xFFFFFFFF'


def test_102_rf37_rf39_duracion_espera_y_fallidas_por_puerta(mh, tmp_path):
    """102:RF-37, RF-39 — duración (mediana y máxima), fallidas, omitidas, espera de la cola y del turno de la suite."""
    dia = datetime(2026, 12, 5, 23, 0, 0)
    cuerpo_turno = ['Puerta del commit: 3 ficheros de prueba.',
                  f'{mh.MARCA_TURNO} 2026-12-05T08:12:00-05:00 pidió (plazo_s=7200.0)',
                  f'{mh.MARCA_TURNO} 2026-12-05T08:14:00-05:00 obtuvo (espera_s=120.0)',
                  'FALLA tests/test_a.py::test_x: AssertionError',
                  'Puerta de calidad: 50 pruebas, 1 fallidas, 2 omitidas.']
    lineas = (_corrida_cola('X:/wt_a', '08:00:00', '08:10:00', '08:30:00', cuerpo_turno, 1)
              + _corrida_cola('X:/wt_a', '09:00:00', '09:00:00', '09:10:00',
                              ['Puerta de calidad: 50 pruebas, 0 fallidas, 0 omitidas.'], 0))
    _registro(tmp_path / 'puerta_a.log', lineas, dia)
    corridas, _ = mh.leer_registros([tmp_path / 'puerta_a.log'])
    primera, segunda = corridas
    assert primera['espera_cola_s'] == 600 and primera['duracion_s'] == 1200
    assert primera['espera_turno_s'] == 120.0
    assert (primera['fallidas'], primera['omitidas'], primera['resultado']) == (1, 2, 'fallida')
    assert segunda['resultado'] == 'aprobada' and segunda['reintento'] is True      # RF-40
    m = mh.metricas(corridas=corridas)['puertas']['commit']
    assert (m['fallidas'], m['omitidas']) == (1, 2)
    assert m['duracion_s'] == {'mediana': 900.0, 'maxima': 1200.0}
    assert m['espera_cola_s']['maxima'] == 600
    assert m['espera_turno_s']['maxima'] == 120.0
    assert m['reintentos'] == 1


def test_102_rf40_reintentos_por_arbol_y_por_nombre_del_registro(mh, tmp_path):
    """102:RF-40 — sin cola, «t56_commit» y «t56_commit2» son el mismo árbol: la segunda es un reintento de la caída."""
    dia = datetime(2026, 12, 5, 7, 30, 0)
    _registro(tmp_path / 't56_commit.log',
              ['....', 'Puerta del commit: 117 ficheros de prueba.',
               'Puerta de calidad: pytest (suite) terminó con el código 3221225725 sin dejar resultado.', 'fin 1'], dia)
    _registro(tmp_path / 't56_commit2.log',
              ['....', 'Puerta del commit: 117 ficheros de prueba.',
               'Puerta de calidad: 700 pruebas, 0 fallidas, 0 omitidas.', 'fin 0'],
              datetime(2026, 12, 5, 8, 18, 0))
    _registro(tmp_path / 'otra.log', ['Puerta de calidad: 10 pruebas, 0 fallidas, 0 omitidas.', 'fin 0'], dia)
    corridas, _ = mh.leer_registros([tmp_path])
    por_registro = {c['registro']: c for c in corridas}
    assert por_registro['t56_commit.log']['resultado'] == 'caida'
    assert por_registro['t56_commit2.log']['reintento'] is True
    assert por_registro['otra.log']['reintento'] is False
    assert mh.metricas(corridas=corridas)['puertas']['commit']['reintentos'] == 1


def _veredicto(carpeta: Path, nombre: str, fecha: str, aprobada: bool, fallidas: int = 0, omitidas: int = 0,
               **extra) -> None:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / nombre).write_text(json.dumps({
        'fecha': fecha, 'aprobada': aprobada, 'total': 100,
        'fallidas': [{'prueba': f'f{i}', 'motivo': ''} for i in range(fallidas)],
        'omitidas': [{'prueba': f'o{i}', 'motivo': ''} for i in range(omitidas)], **extra}), encoding='utf-8')


def test_102_rf41_rojo_a_verde_de_los_veredictos_guardados(mh, tmp_path):
    """102:RF-41, RF-37 — de un veredicto no aprobado al siguiente aprobado, en horas, por tipo; la duración del árbol
    sale de su JUnit conservado."""
    carpeta = tmp_path / 'puerta_calidad'
    _veredicto(carpeta, 'a' * 40 + '.json', '2026-12-01T06:00:00', True)
    _veredicto(carpeta, 'b' * 40 + '.json', '2026-12-03T14:00:00', False, fallidas=2, omitidas=1)
    _veredicto(carpeta, 'c' * 40 + '.json', '2026-12-03T20:00:00', False, fallidas=1)
    _veredicto(carpeta, 'd' * 40 + '.json', '2026-12-04T02:00:00', True)
    (carpeta / 'arbol_1.suite.junit.xml').write_text(
        '<testsuites><testsuite name="pytest" tests="3" time="4200.5"/></testsuites>', encoding='utf-8')
    _veredicto(carpeta, 'arbol_1.json', '2026-12-02T10:00:00', True, formato=1,
               junits=[{'fichero': 'arbol_1.suite.junit.xml', 'sha256': 'x'}])
    veredictos, errores = mh.leer_veredictos(carpeta)
    assert errores == []
    m = mh.metricas(veredictos=veredictos)
    subida = m['veredictos']['subida']
    assert (subida['corridas'], subida['aprobadas'], subida['fallidas'], subida['omitidas']) == (4, 2, 3, 1)
    assert subida['rojo_a_verde_h'] == {'mediana': 12.0, 'maxima': 12.0}
    assert m['veredictos']['arbol']['duracion_s'] == {'mediana': 4200.5, 'maxima': 4200.5}


def _diario(raiz_web: Path, espacio: str, filas: list[dict]) -> None:
    ruta = raiz_web / espacio / 'salida' / 'observacion' / 'operaciones.sqlite3'
    ruta.parent.mkdir(parents=True)
    with sqlite3.connect(ruta) as db:
        db.execute('CREATE TABLE trabajos (espacio TEXT, job TEXT, creado REAL, contexto TEXT, payload TEXT, '
                   'seq INTEGER, PRIMARY KEY(espacio,job))')
        for i, f in enumerate(filas):
            db.execute('INSERT INTO trabajos VALUES(?,?,?,?,?,?)',
                       (espacio, f['id'], f['created_at'], '{}', json.dumps({**f, 'workspace_id': espacio}), i))
    db.close()


def test_102_rf37_rf39_rf40_trabajos_de_la_web_por_tipo(mh, tmp_path):
    """102:RF-37, RF-39, RF-40 — por tipo de trabajo: duración, espera del carril, fallidas, caídas (interrumpido) y
    reintentos del mismo tipo en el mismo espacio; el diario se abre sin escribir en él (RF-36)."""
    web = tmp_path / 'web'
    _diario(web, 'e1', [
        {'id': 'j1', 'kind': 'calibrar', 'status': 'failed', 'created_at': 0, 'started_at': 10, 'finished_at': 70},
        {'id': 'j2', 'kind': 'calibrar', 'status': 'done', 'created_at': 100, 'started_at': 130, 'finished_at': 230},
        {'id': 'j3', 'kind': 'convertir', 'status': 'interrumpido', 'created_at': 5, 'started_at': 6,
         'finished_at': None},
        {'id': 'j4', 'kind': 'convertir', 'status': 'running', 'created_at': 300, 'started_at': 301,
         'finished_at': None},
    ])
    ruta = next(web.rglob('operaciones.sqlite3'))
    antes = ruta.stat().st_mtime_ns, ruta.read_bytes()
    trabajos, errores = mh.leer_trabajos(web)
    assert errores == []
    assert (ruta.stat().st_mtime_ns, ruta.read_bytes()) == antes
    m = mh.metricas(trabajos=trabajos)['trabajos']
    cal = m['calibrar']
    assert (cal['corridas'], cal['fallidas'], cal['reintentos']) == (2, 1, 1)
    assert cal['duracion_s'] == {'mediana': 80.0, 'maxima': 100.0}
    assert cal['espera_s'] == {'mediana': 20.0, 'maxima': 30.0}
    conv = m['convertir']
    assert conv['caidas_sin_resultado'] == 1 and conv['en_curso'] == 1


def test_102_rf39_turno_de_la_suite(mh, tmp_path):
    """102:RF-39 — el registro del turno de la suite (106:RF-24): pedidos, obtenidos, sin turno y la espera."""
    ruta = tmp_path / 'tarjeta.lock.suite.jsonl'
    filas = [{'suceso': 'pidió', 'plazo_s': 7200}, {'suceso': 'obtuvo', 'espera_s': 30.0},
             {'suceso': 'soltó', 'con_turno_s': 900.0}, {'suceso': 'pidió'},
             {'suceso': 'sin turno', 'espera_s': 7200.0, 'motivo': 'ocupada'}]
    ruta.write_text('\n'.join(json.dumps(f) for f in filas) + '\nno es json\n', encoding='utf-8')
    turno, errores = mh.leer_turno(ruta)
    m = mh.metricas(turno=turno)['turno_suite']
    assert (m['pedidos'], m['obtenidos'], m['sin_turno']) == (2, 1, 1)
    assert m['espera_s'] == {'mediana': 3615.0, 'maxima': 7200.0}
    assert errores and 'línea 6' in errores[0]['motivo']


def test_102_rf43_fuentes_que_faltan_se_nombran_y_no_valen_cero(mh, tmp_path):
    """102:RF-43 — una fuente que no existe sale en los errores, y su bloque es None, no cero."""
    informe = mh.informe(veredictos=tmp_path / 'no_hay', registros=[tmp_path / 'tampoco.log'],
                         web=tmp_path / 'sin_web', turno=tmp_path / 'sin_turno.jsonl')
    fuentes = {e['fuente'] for e in informe['errores']}
    assert {str(tmp_path / 'no_hay'), str(tmp_path / 'tampoco.log'), str(tmp_path / 'sin_web'),
            str(tmp_path / 'sin_turno.jsonl')} <= fuentes
    assert informe['puertas'] is None and informe['veredictos'] is None
    assert informe['trabajos'] is None and informe['turno_suite'] is None


def test_102_rf36_la_orden_da_json_y_texto_sin_escribir(tmp_path):
    """102:RF-36 — ``--json`` y el texto salen de las mismas fuentes; la orden no crea nada en ellas."""
    dia = datetime(2026, 12, 5, 12, 0, 0)
    _registro(tmp_path / 'p.log', _corrida_cola(
        'X:/wt', '07:00:00', '07:00:10', '07:05:00',
        ['Puerta de calidad: pytest (suite) terminó con el código 3221225477 sin dejar resultado.'], 1), dia)
    antes = sorted(p.name for p in tmp_path.iterdir())
    env = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}
    orden = [sys.executable, str(RAIZ / 'tools' / 'metricas_harness.py'), '--registro', str(tmp_path),
             '--veredictos', str(tmp_path / 'v'), '--web', str(tmp_path / 'w'), '--turno', str(tmp_path / 'g')]
    r = subprocess.run([*orden, '--json'], capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    datos = json.loads(r.stdout)
    assert datos['puertas']['commit']['codigos_de_caida'] == {'0xC0000005': 1}
    t = subprocess.run(orden, capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
    assert t.returncode == 0 and '0xC0000005' in t.stdout and 'commit' in t.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == antes

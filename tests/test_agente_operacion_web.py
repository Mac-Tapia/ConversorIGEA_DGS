"""114:RF-185, RF-186: el agente de operación en la web y el arreglo del código de un trabajo que falló."""
from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion.asistente import almacen, mejoras
from convertersmartgrid.dominio import operacion_conversor as oc
from convertersmartgrid.presentacion.web import agente_sombra

FUENTE = '''"""Módulo de prueba."""


def mitad(valores):
    return sum(valores) / len(valores)
'''
ARREGLO = {'funcion': 'def mitad(valores):\n    return sum(valores) / len(valores) if valores else 0.0',
           'prueba': 'from convertersmartgrid.medias import mitad\n\n\ndef test_vacia():\n    assert mitad([]) == 0.0',
           'motivo': 'la lista llegaba vacía'}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    raiz = tmp_path / 'repo'
    (raiz / 'src' / 'convertersmartgrid').mkdir(parents=True)
    (raiz / 'src' / 'convertersmartgrid' / '__init__.py').write_text('', encoding='utf-8')
    (raiz / 'src' / 'convertersmartgrid' / 'medias.py').write_text(FUENTE, encoding='utf-8')
    (raiz / 'pyproject.toml').write_text('[tool.pytest.ini_options]\npythonpath = ["src"]\n', encoding='utf-8')
    for orden in (['init', '-q'], ['add', '.'], ['-c', 'user.name=p', '-c', 'user.email=p@localhost', 'commit', '-q', '-m', 'x']):
        subprocess.run(['git', *orden], cwd=raiz, check=True, capture_output=True)
    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path / 'asistente')
    monkeypatch.setattr('convertersmartgrid.dominio.edicion.exigir_desarrollo', lambda: None)
    monkeypatch.delenv('PYTHONPATH', raising=False)
    return raiz


def _traza(repo, linea=5):
    return (f'Traceback (most recent call last):\n  File "{repo}\\src\\convertersmartgrid\\medias.py", line {linea}, in mitad\n'
            '    return sum(valores) / len(valores)\nZeroDivisionError: division by zero')


def _modelo(**cambios):
    return lambda _sistema, _instruccion: json.dumps({**ARREGLO, **cambios})


def test_114_rf186_el_arreglo_queda_en_su_rama_y_su_prueba_reproduce_el_fallo(repo):
    """114:RF-186: rama aparte con el arreglo, su prueba y su nota en la spec; la copia de trabajo no cambia."""
    fila = mejoras.preparar_arreglo(repo, _traza(repo), _modelo())
    assert fila['suite']['codigo'] == 0 and fila['rama'].startswith('asistente/')
    assert [f.split('/')[0] for f in fila['ficheros']] == ['specs', 'src', 'tests']
    assert (repo / 'src' / 'convertersmartgrid' / 'medias.py').read_text(encoding='utf-8') == FUENTE
    from pathlib import Path
    assert 'if valores else' in (Path(fila['worktree']) / 'src' / 'convertersmartgrid' / 'medias.py').read_text(encoding='utf-8')
    assert mejoras.historial()[0]['decision'] is None


def test_114_rf186_una_prueba_que_pasa_sin_el_arreglo_no_demuestra_nada(repo):
    """114:RF-186: si la prueba ya pasaba con el código de antes, la propuesta queda como no superada."""
    floja = 'from convertersmartgrid.medias import mitad\n\n\ndef test_normal():\n    assert mitad([2, 4]) == 3'
    fila = mejoras.preparar_arreglo(repo, _traza(repo), _modelo(prueba=floja))
    assert fila['suite']['codigo'] == 1 and 'no reproduce' in fila['suite']['resumen']


@pytest.mark.parametrize('cambios, motivo', [
    ({'funcion': 'def otra(valores):\n    return 0'}, 'misma firma'),
    ({'funcion': 'def mitad(valores, x):\n    return 0'}, 'misma firma'),
    ({'funcion': 'def mitad(valores):\n    import os\n    return os.getcwd()'}, 'no se permite'),
    ({'prueba': 'def test_x():\n    open("x", "w")'}, 'no se permite'),
    ({'prueba': 'def test_x():\n    ().__class__.__subclasses__()'}, 'no se permite'),
    ({'prueba': 'def test_x():\n    f = open\n    f("x", "w")'}, 'no se permite'),
    ({'prueba': 'def test_x():\n    __builtins__["eval"]("1")'}, 'no se permite'),
    ({'prueba': 'x = 1'}, 'su prueba'),
    ({'funcion': 'def mitad(:'}, 'arreglo válido'),
    ({'funcion': 'def mitad(valores):\n    return sum(valores) / len(valores)'}, 'sin cambios')])
def test_114_rf186_lo_que_no_vale_no_llega_a_ejecutarse(repo, cambios, motivo):
    """114:RF-186: otra función, otra firma, código que toca el equipo o sin prueba se rechaza antes de crear la rama."""
    with pytest.raises(mejoras.PropuestaInvalida, match=motivo):
        mejoras.preparar_arreglo(repo, _traza(repo), _modelo(**cambios))
    assert not mejoras.historial()


def test_114_rf186_sin_linea_del_conversor_no_hay_arreglo(repo):
    """114:RF-186: un fallo que no nace en el código del conversor no se arregla con código."""
    with pytest.raises(mejoras.PropuestaInvalida, match='ninguna línea'):
        mejoras.preparar_arreglo(repo, 'El flujo no converge', _modelo())


def test_114_rf186_el_arreglo_pedido_desde_la_web_deja_su_recibo(repo, monkeypatch):
    """114:RF-186, 067:RF-41: el arreglo que pide el operador se propone sin fusionarse y deja su recibo
    (``mejoras.arreglo``), también cuando el fallo no se arregla con código."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'project_root', lambda: repo)
    ctx = SimpleNamespace(progress=lambda *_a: None, log=lambda *_a: None)
    r = services.agente_arreglar(ctx, _traza(repo).splitlines(), pedir=_modelo())
    assert r['pasa'] and mejoras.historial()[0]['decision'] is None
    with pytest.raises(services.UserError, match='Sin arreglo'):
        services.agente_arreglar(ctx, ['El flujo no converge'], pedir=_modelo())
    estados = [f['estado'] for f in almacen.leer('equipo_acciones') if f.get('herramienta') == 'mejoras.arreglo']
    assert estados[-1] == 'fallida' and 'terminada' in estados


@pytest.fixture
def espacio(tmp_path, monkeypatch):
    from convertersmartgrid.presentacion.web import jobs, services

    registro = tmp_path / 'terminados.jsonl'
    monkeypatch.setattr(jobs, 'registro_de_terminados', lambda: registro)
    monkeypatch.setattr(agente_sombra, 'carpeta_politica_operacion', lambda: tmp_path / 'modelo_operacion')
    monkeypatch.setattr(almacen, 'raiz', lambda: tmp_path / 'asistente')
    monkeypatch.setattr(services, 'asistente_vocabulario', lambda _ws: {'proyecto': ['PRUEBA'], 'alimentadores': []})
    monkeypatch.setattr(services, 'plan_propuesto', lambda _ws, d, _e: {'tarea': d.tarea, 'origen': d.origen})
    ws = SimpleNamespace(id='E1', root=tmp_path, inputs={'red': 1, 'loads': 1, 'equipment': 1}, loaded_at='hoy')
    return services, ws, registro


def test_114_rf185_sin_politica_lo_dice_y_no_propone(espacio):
    """114:RF-185: sin modelo traído de Colab no se inventa una propuesta; lo ya hecho se dice."""
    services, ws, registro = espacio
    r = agente_sombra.agente_operacion(ws, 'conversion')
    assert r['en_uso'] is False and r['plan'] is None and r['hecho'] is False
    registro.write_text(json.dumps({'kind': 'convert', 'status': 'done', 'workspace_id': 'E1'}), encoding='utf-8')
    assert agente_sombra.agente_operacion(ws, 'conversion')['hecho'] is True
    with pytest.raises(services.UserError, match='no opera'):
        agente_sombra.agente_operacion(ws, 'otra cosa')


def test_114_rf185_la_propuesta_es_un_plan_que_espera_al_operador(espacio, tmp_path, monkeypatch):
    """114:RF-185: el paso propuesto pasa al plan del asistente, sin ejecutarse, y queda registrado."""
    from convertersmartgrid.adaptadores import operacion_politica as op

    services, ws, _registro = espacio
    (tmp_path / 'modelo_operacion').mkdir()
    (tmp_path / 'modelo_operacion' / 'modelo.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(op, 'proponer', lambda _c, **k: {'accion': 'convertir', 'tarea': 'convertir', 'texto': 'Convertir.',
                                                         'hoy': 'Convertir.', 'coincide_con_hoy': True})
    r = agente_sombra.agente_operacion(ws, 'conversion')
    assert r['en_uso'] and r['plan'] == {'tarea': 'convertir', 'origen': 'agente'}
    fila = almacen.leer('agente_operacion')[-1]
    assert (fila['modulo'], fila['ya_terminados']) == ('conversion', 0) and 'conversion' in oc.ENTREGABLES


def test_114_rf185_la_ruta_de_la_web_llega_al_agente(tmp_path, monkeypatch):
    """114:RF-185: el botón encola el trabajo y este llega al agente. El 2026-12-31 la función cambió de módulo y la ruta
    quedó llamando a un nombre sin importar: ninguna prueba pasaba por ella y solo lo vio el análisis de la CI."""
    import time

    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setattr(agente_sombra, 'agente_operacion',
                        lambda _ws, entregable, proyecto=None: {'entregable': entregable, 'plan': None})
    with TestClient(create_app(tmp_path / 'web')) as http:
        wid = http.post('/api/workspaces', json={'name': 'agente'}).json()['id']
        r = http.post(f'/api/workspaces/{wid}/asistente/agente-operacion', json={'entregable': 'conversion'})
        assert r.status_code == 202, r.text
        limite = time.monotonic() + 60
        while (j := http.get(f"/api/jobs/{r.json()['id']}").json())['status'] not in ('done', 'failed', 'cancelled'):
            assert time.monotonic() < limite, 'la cola no terminó'
            time.sleep(0.05)
    assert j['status'] == 'done' and j['result']['entregable'] == 'conversion', j

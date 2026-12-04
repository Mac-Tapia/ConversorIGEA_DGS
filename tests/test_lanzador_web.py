"""001:RF-28 a RF-33 — el acceso directo no se queda parado con el puerto ocupado.

2026-10-15, fase comercial: con la web ya abierta, con un servidor de prueba arrancado con
``--no-browser`` o con uno colgado, el acceso directo se quedaba en «Presione una tecla».
Cada caso se prueba con un servidor falso en un puerto libre, nunca en el 8765.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from fastapi.testclient import TestClient  # noqa: E402

from convertersmartgrid.presentacion.web import __main__ as lanzador  # noqa: E402
from convertersmartgrid.presentacion.web import app as app_mod  # noqa: E402
from convertersmartgrid.presentacion.web.runtime import huella_del_codigo  # noqa: E402


def test_salida_nativa_con_bytes_no_utf8_no_pierde_el_pid(tmp_path):
    """001:RF-31 — netstat puede usar OEM aunque Python esté en UTF-8; el aviso conserva el PID."""
    import subprocess
    code = ('import sys,json;from convertersmartgrid.presentacion.web.__main__ import _salida;'
            'print(json.dumps(_salida([sys.executable,"-B","-c",'
            '"import sys;sys.stdout.buffer.write(bytes([255])+b\\\" proceso 12345\\\")"])))')
    env = {**os.environ, 'PYTHONPATH':str(ROOT / 'src')}
    result = subprocess.run([sys.executable,'-X','utf8','-B','-c',code],cwd=tmp_path,env=env,
                            capture_output=True,timeout=20)
    assert result.returncode == 0, result.stderr
    text = json.loads(result.stdout)
    assert 'proceso 12345' in text and '\\xff' in text


def _huella_actual() -> str:
    return huella_del_codigo(app_mod.frontend_dist())


class _Falso:
    """Un Conversor falso: responde ``/api/health`` y, si se acepta, se cierra al pedirlo."""

    def __init__(self, salud: dict | None, *, acepta_cierre: bool = False,
                 espacios: list | None = None) -> None:
        self.cierres = 0
        falso = self

        class Manejador(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _responder(self, codigo: int, datos) -> None:
                cuerpo = json.dumps(datos).encode()
                self.send_response(codigo)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def do_GET(self):
                if self.path == '/api/health' and salud is not None:
                    self._responder(200, salud)
                elif self.path == '/api/workspaces' and espacios is not None:
                    self._responder(200, espacios)
                else:
                    self._responder(500, {'detail': 'no'})

            def do_POST(self):
                if self.path == '/api/sistema/cerrar' and acepta_cierre \
                        and self.headers.get(app_mod.CABECERA_LANZADOR) == '1':
                    falso.cierres += 1
                    self._responder(202, {'cerrando': True})
                    threading.Thread(target=falso.cerrar, daemon=True).start()
                else:
                    self._responder(404, {'detail': 'no'})

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Manejador)
        self.port = self.httpd.server_address[1]
        self._hilo = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._hilo.start()

    def cerrar(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


def _salud(**servidor) -> dict:
    datos = {'version': '9.9', 'slots': {}}
    if servidor:
        datos['servidor'] = servidor
    return datos


@pytest.fixture
def uvicorn_falso(monkeypatch, tmp_path):
    """Sustituye uvicorn: anota en qué puerto arrancaría el servidor, sin arrancarlo."""
    arranques: list[dict] = []
    monkeypatch.setenv('CSG_REGISTRO_TRABAJOS', str(tmp_path / 'trabajos_web'))
    # Arrancar registra el cierre del servidor en el módulo de la web; sin aislarlo quedaba
    # puesto para el resto de la suite y test_seguridad_web recibía 202 en vez de 503.
    monkeypatch.setattr(app_mod, '_cierre', [])

    class Servidor:
        def __init__(self, config):
            self.config = config
            self.should_exit = False

        def run(self):
            arranques.append(self.config)

    monkeypatch.setitem(sys.modules, 'uvicorn', types.SimpleNamespace(
        Config=lambda *a, **k: k, Server=Servidor,
        run=lambda *a, **k: arranques.append(k)))
    monkeypatch.setattr(lanzador.webbrowser, 'open', lambda *_a, **_k: True)
    monkeypatch.delenv('CSG_WEB_HOST', raising=False)
    return arranques


def test_mismo_codigo_abierto_se_reutiliza(uvicorn_falso):
    """001:RF-28 — con el mismo código en el puerto, se abre ese y se sale con 0, sin pausa."""
    falso = _Falso(_salud(pid=1, huella=_huella_actual(), trabajos_en_curso=2))
    try:
        assert lanzador.main(['--port', str(falso.port), '--no-browser']) == 0
    finally:
        falso.cerrar()
    assert uvicorn_falso == []
    assert falso.cierres == 0


def test_otra_version_sin_trabajos_se_reemplaza(uvicorn_falso):
    """001:RF-29 — otra versión sin trabajos: se le pide cerrar y el nuevo usa el mismo puerto."""
    falso = _Falso(_salud(pid=1, huella='otra', trabajos_en_curso=0), acepta_cierre=True)
    assert lanzador.main(['--port', str(falso.port), '--no-browser']) == 0
    assert falso.cierres == 1
    assert [a['port'] for a in uvicorn_falso] == [falso.port]


def test_otra_version_con_trabajos_no_se_cierra(uvicorn_falso, capsys):
    """001:RF-30 — con trabajos en curso, se abre la versión anterior y se sale con 3."""
    falso = _Falso(_salud(pid=1, huella='otra', trabajos_en_curso=1), acepta_cierre=True)
    try:
        assert lanzador.main(['--port', str(falso.port), '--no-browser']) == lanzador.SALIDA_OTRA_VERSION
    finally:
        falso.cerrar()
    assert falso.cierres == 0 and uvicorn_falso == []
    assert '1 trabajo en curso' in capsys.readouterr().err


def test_version_antigua_sin_recuento_se_mira_por_espacios(uvicorn_falso):
    """001:RF-30 — un servidor sin ``servidor`` en health: si no se sabe, no se cierra."""
    falso = _Falso(_salud())
    try:
        assert lanzador.main(['--port', str(falso.port), '--no-browser']) == lanzador.SALIDA_OTRA_VERSION
    finally:
        falso.cerrar()
    assert uvicorn_falso == []
    assert lanzador.trabajos_en_curso('http://127.0.0.1:1/', _salud()) is None


def test_conversor_colgado_se_termina(uvicorn_falso, monkeypatch):
    """001:RF-31 — un Conversor que no responde se termina y el nuevo usa su puerto."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    s.listen(8)
    port = s.getsockname()[1]
    terminados = []
    monkeypatch.setattr(lanzador, 'conversor_en', lambda *_a, **_k: None)
    monkeypatch.setattr(lanzador, 'quien_escucha',
                        lambda _p: (999_999, 'python.exe -m convertersmartgrid.presentacion.web --no-browser'))
    monkeypatch.setattr(lanzador, '_terminar', lambda pid: (terminados.append(pid), s.close()))
    monkeypatch.setattr(lanzador, 'ESPERA_SIN_RESPUESTA_S', 0.1)                  # 081:RF-45
    monkeypatch.setattr(lanzador, '_anotar_terminado', lambda *_a: None)
    assert lanzador.main(['--port', str(port), '--no-browser']) == 0
    assert terminados == [999_999]
    assert [a['port'] for a in uvicorn_falso] == [port]


def _colgado_con_trabajos(monkeypatch, tmp_path, respuesta):
    """Un puerto ocupado por un Conversor que no responde y que anotó un trabajo en curso."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(('127.0.0.1', 0))
    s.listen(8)
    registro = tmp_path / 'trabajos_web'
    registro.mkdir(exist_ok=True)
    (registro / '999999.json').write_text(json.dumps({'pid': 999_999, 'en_curso': 1, 'hora': 0}))
    terminados = []
    monkeypatch.setattr(lanzador, 'conversor_en', lambda *_a, **_k: None)
    monkeypatch.setattr(lanzador, 'esperar_respuesta', lambda url, segundos: respuesta)
    monkeypatch.setattr(lanzador, 'quien_escucha',
                        lambda _p: (999_999, 'python.exe -m convertersmartgrid.presentacion.web'))
    monkeypatch.setattr(lanzador, '_terminar', lambda pid: (terminados.append(pid), s.close()))
    return s, terminados


def test_conversor_ocupado_con_trabajos_no_se_termina(uvicorn_falso, monkeypatch, tmp_path, capsys):
    """001:RF-34 — un Conversor que no responde pero anotó trabajos en curso no se termina: se
    espera y, si sigue sin responder, se muestra en el navegador y se sale con 3."""
    s, terminados = _colgado_con_trabajos(monkeypatch, tmp_path, None)
    try:
        assert lanzador.main(['--port', str(s.getsockname()[1]), '--no-browser']) == lanzador.SALIDA_OTRA_VERSION
    finally:
        s.close()
    assert terminados == [] and uvicorn_falso == []
    assert 'trabajos en curso' in capsys.readouterr().err


def test_conversor_ocupado_que_responde_al_esperar_se_reutiliza(uvicorn_falso, monkeypatch, tmp_path):
    """001:RF-34 — si al esperar responde y es el mismo código, se reutiliza como siempre."""
    s, terminados = _colgado_con_trabajos(
        monkeypatch, tmp_path, _salud(pid=999_999, huella=_huella_actual(), trabajos_en_curso=1))
    try:
        assert lanzador.main(['--port', str(s.getsockname()[1]), '--no-browser']) == 0
    finally:
        s.close()
    assert terminados == [] and uvicorn_falso == []


def test_el_servidor_anota_sus_trabajos_en_curso(tmp_path, monkeypatch):
    """001:RF-34 — el registro del proceso dice cuántos trabajos tiene sin terminar."""
    from convertersmartgrid.presentacion.web import jobs

    monkeypatch.setenv(jobs.VARIABLE_REGISTRO, str(tmp_path))
    gestor = jobs.JobManager(lambda *_a: None)
    suelta = threading.Event()
    job = gestor.submit('w', 'k', 't', lambda ctx: suelta.wait(5), lane='conversion')
    assert jobs.trabajos_anotados(os.getpid()) == 1
    suelta.set()
    for _ in range(100):
        if job.status in jobs.FINISHED:
            break
        time.sleep(0.05)
    assert jobs.trabajos_anotados(os.getpid()) == 0
    monkeypatch.delenv(jobs.VARIABLE_REGISTRO)
    assert jobs.trabajos_anotados(os.getpid()) is None


def test_otro_programa_en_el_puerto_se_usa_el_siguiente(uvicorn_falso, monkeypatch, capsys):
    """001:RF-31 — si el puerto lo tiene otro programa, no se toca y se arranca en otro."""
    monkeypatch.setattr(lanzador, 'conversor_en', lambda *_a, **_k: None)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        s.listen(8)
        port = s.getsockname()[1]
        assert lanzador.main(['--port', str(port), '--no-browser']) == 0
    assert len(uvicorn_falso) == 1 and uvicorn_falso[0]['port'] != port
    # El que escucha es esta prueba: el aviso lo nombra y no lo termina.
    assert f'proceso {os.getpid()}' in capsys.readouterr().out


def test_solo_un_servidor_del_conversor_cuenta_como_tal():
    """001:RF-31 — la comprobación de entorno del .bat no es un servidor que terminar."""
    assert lanzador.es_conversor('"C:\\py\\python.exe" -m convertersmartgrid.presentacion.web --no-browser')
    assert lanzador.es_conversor('C:\\venv\\Scripts\\convertersmartgrid-web.exe')
    assert not lanzador.es_conversor('python -m convertersmartgrid.presentacion.web.runtime --front')
    assert not lanzador.es_conversor('python -m http.server 8765')


def test_navegador_cuando_responde_y_ctrl_c_sin_error(monkeypatch, uvicorn_falso):
    """001:RF-32 — el navegador se abre al responder el servidor, y Ctrl+C sale con 0."""
    abiertos = []
    monkeypatch.setattr(lanzador.webbrowser, 'open', lambda url: abiertos.append(url))
    monkeypatch.setattr(lanzador, 'ESPERA_RECONEXION_S', 0.6)
    falso = _Falso(_salud())
    url = f'http://127.0.0.1:{falso.port}/'
    try:
        lanzador.abrir_cuando_responda(url, segundos=10).join(10)
    finally:
        falso.cerrar()
    assert abiertos == [url]

    class Interrumpido:
        def __init__(self, _config):
            self.should_exit = False

        def run(self):
            raise KeyboardInterrupt

    sys.modules['uvicorn'].Server = Interrumpido
    monkeypatch.setattr(lanzador, 'puerto_ocupado', lambda *_a: False)
    assert lanzador.main(['--no-browser']) == 0


def test_health_publica_el_servidor(tmp_path):
    """001:RF-33 — health da el PID, la huella del código y los trabajos en curso."""
    client = TestClient(app_mod.create_app(tmp_path))
    servidor = client.get('/api/health').json()['servidor']
    raiz = servidor.pop('raiz')                                                    # 081:RF-44
    assert Path(raiz).is_dir()
    assert servidor == {'pid': os.getpid(), 'huella': _huella_actual(), 'trabajos_en_curso': 0,
                        'paginas_abiertas': 0}                                    # 001:RF-35


def test_cierre_solo_desde_el_lanzador_local(tmp_path, monkeypatch):
    """001:RF-33 — sin cabecera o desde fuera, 403; con trabajos, 409; si no, se cierra."""
    monkeypatch.setattr(app_mod, '_cierre', [])
    app = app_mod.create_app(tmp_path)
    cabecera = {app_mod.CABECERA_LANZADOR: '1'}
    local = TestClient(app, client=('127.0.0.1', 50000))
    assert local.post('/api/sistema/cerrar').status_code == 403
    assert TestClient(app, client=('10.0.0.5', 50000)).post(
        '/api/sistema/cerrar', headers=cabecera).status_code == 403
    # Sin el servidor a mano (p. ej. con --reload), el lanzador termina el proceso.
    assert local.post('/api/sistema/cerrar', headers=cabecera).status_code == 503

    cerrado = threading.Event()
    app_mod.al_pedir_cierre(cerrado.set)
    soltar = threading.Event()
    app.state.jobs.submit('ws', 'prueba', 'Trabajo largo', lambda _ctx: soltar.wait(10), lane='conversion')
    try:
        r = local.post('/api/sistema/cerrar', headers=cabecera)
        assert r.status_code == 409 and '1 trabajo' in r.json()['detail']
    finally:
        soltar.set()
    limite = time.monotonic() + 10
    while app.state.jobs.en_curso() and time.monotonic() < limite:
        time.sleep(0.05)
    assert local.post('/api/sistema/cerrar', headers=cabecera).status_code == 202
    assert cerrado.wait(5)


def test_con_una_pagina_abierta_no_se_abre_otra_pestana(monkeypatch, capsys):
    """001:RF-35 — si el servidor dice que ya tiene una página conectada, el lanzador no abre
    otra pestaña: ni al arrancar ni al abrir de nuevo el acceso directo con el mismo código."""
    abiertos = []
    monkeypatch.setattr(lanzador.webbrowser, 'open', lambda url: abiertos.append(url))
    monkeypatch.setattr(lanzador, 'ESPERA_RECONEXION_S', 0.6)
    falso = _Falso(_salud(pid=1, huella=_huella_actual(), trabajos_en_curso=0, paginas_abiertas=1))
    url = f'http://127.0.0.1:{falso.port}/'
    try:
        lanzador.abrir_cuando_responda(url, segundos=10).join(10)
        assert lanzador.resolver_puerto('127.0.0.1', falso.port, abrir=True) == ('salir', 0)
    finally:
        falso.cerrar()
    assert abiertos == []
    assert 'no se abre otra pestaña' in capsys.readouterr().out


def test_tras_un_reinicio_espera_a_que_la_pagina_se_reconecte(monkeypatch):
    """001:RF-35 — tras un reinicio la pestaña abierta se reconecta sola en ~1,5 s: el lanzador
    la espera antes de decidir, y sin ninguna página abre una sola."""
    abiertos = []
    monkeypatch.setattr(lanzador.webbrowser, 'open', lambda url: abiertos.append(url))
    salud = _salud(pid=1, paginas_abiertas=0)
    falso = _Falso(salud)
    url = f'http://127.0.0.1:{falso.port}/'
    threading.Timer(0.8, lambda: salud['servidor'].update(paginas_abiertas=1)).start()
    try:
        assert lanzador.mostrar_en_navegador(url, lanzador.conversor_en(url), espera_s=4.0) is False
        assert abiertos == []
        salud['servidor']['paginas_abiertas'] = 0
        assert lanzador.mostrar_en_navegador(url, lanzador.conversor_en(url), espera_s=0.6) is True
    finally:
        falso.cerrar()
    assert abiertos == [url]


def test_la_salud_cuenta_las_paginas_conectadas(tmp_path, monkeypatch):
    """001:RF-35 — cada pestaña abierta tiene su WebSocket: ``/api/health`` las cuenta al
    conectarse y deja de contarlas al cerrarse."""
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(app_mod.create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        assert c.get('/api/health').json()['servidor']['paginas_abiertas'] == 0
        with c.websocket_connect(f'/api/workspaces/{wid}/ws'):
            limite = time.monotonic() + 5
            while c.get('/api/health').json()['servidor']['paginas_abiertas'] != 1:
                assert time.monotonic() < limite
                time.sleep(0.05)
        limite = time.monotonic() + 20
        while c.get('/api/health').json()['servidor']['paginas_abiertas'] != 0:
            assert time.monotonic() < limite, 'la página cerrada sigue contada'
            time.sleep(0.1)

"""La API web recorre el mismo camino que la GUI de escritorio, con el mismo motor.

Se usa el export sintético: no depende de los TXT reales y ejercita las dos
disposiciones de export (ver ``tests/synthetic_export.py``).

Spec 034: 034:RF-20.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('httpx2')

from fastapi.testclient import TestClient  # noqa: E402

from synthetic_export import CRS_SINTETICO, ExportSpec, write_export  # noqa: E402
from convertersmartgrid.presentacion.web.app import create_app  # noqa: E402

from apoyo import esperar_trabajo  # noqa: E402


def test_estado_aprendizaje_web_sin_ciclo_no_anuncia_entrenamiento(tmp_path,monkeypatch):
    """050:RF-10 — API tipada de siete fases, sin crear ni anunciar un entrenamiento."""
    from convertersmartgrid.aplicacion.aprendizaje_continuo import FASES
    monkeypatch.setenv('CSG_ASISTENTE_DATA',str(tmp_path/'asistente'))
    cliente=TestClient(create_app(tmp_path/'web'))
    r=cliente.get('/api/asistente/aprendizaje')
    assert r.status_code==200
    estado=r.json()
    assert set(estado['fases'])==set(FASES)
    assert all(f['estado']=='pendiente' for f in estado['fases'].values())
    assert estado['ultimo_ciclo'] is None and estado['conjunto_activo'] is None
    assert not (tmp_path/'asistente'/'aprendizaje').exists()
    esquema=cliente.get('/openapi.json').json()
    respuesta=esquema['paths']['/api/asistente/aprendizaje']['get']['responses']['200']
    assert respuesta['content']['application/json']['schema']['$ref'].endswith('/EstadoAprendizajeRespuesta')


def test_cancelacion_aprendizaje_web_valida_clave_y_ciclo_inexistente(tmp_path,monkeypatch):
    """050:RF-4/8 — rechazo claro de identificador inválido; sin ciclo no se crea un pedido."""
    monkeypatch.setenv('CSG_ASISTENTE_DATA',str(tmp_path/'asistente'))
    cliente=TestClient(create_app(tmp_path/'web'))
    r=cliente.post('/api/asistente/aprendizaje/no-es-una-huella/cancelar')
    assert r.status_code==422 and 'ciclo' in r.json()['detail']
    r=cliente.post('/api/asistente/aprendizaje/'+'b'*64+'/cancelar')
    assert r.status_code==200 and r.json()['solicitada'] is False
    assert not (tmp_path/'asistente/aprendizaje/ciclos').exists()


def test_cancelacion_aprendizaje_web_no_declara_etapa_terminada(tmp_path,monkeypatch):
    """050:RF-4/10 — pedir cancelar no equivale a haber parado; el diario original se conserva."""
    import json
    import os
    raiz=tmp_path/'asistente';monkeypatch.setenv('CSG_ASISTENTE_DATA',str(raiz))
    clave='c'*64;p=raiz/'aprendizaje/ciclos'/clave;p.mkdir(parents=True)
    (p/'en_curso').write_text(str(os.getpid()),encoding='utf-8')
    diario=json.dumps({'clave':clave,'snapshot_id':'d'*64,'estado':'en_curso'})
    (p/'ciclo.json').write_text(diario,encoding='utf-8')
    cliente=TestClient(create_app(tmp_path/'web'))
    r=cliente.post('/api/asistente/aprendizaje/'+clave+'/cancelar')
    assert r.status_code==200 and r.json()['solicitada'] is True
    assert 'etapa' in r.json()['mensaje'] and (p/'cancelar').is_file()
    e=cliente.get('/api/asistente/aprendizaje').json()
    assert e['ultimo_ciclo']['cancelacion_solicitada'] is True
    assert e['fases']['entrenamiento']['estado']=='en_curso'
    assert e['fases']['aceptacion_nativa']['estado']=='pendiente'
    assert (p/'ciclo.json').read_text(encoding='utf-8')==diario


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    app = create_app(tmp_path / 'web')
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def export(tmp_path):
    return write_export(ExportSpec(feeders=3), tmp_path / 'export')


def _workspace(client) -> str:
    r = client.post('/api/workspaces')
    assert r.status_code == 201
    return r.json()['id']


def _upload(client, wid: str, slot: str, path: Path) -> dict:
    with path.open('rb') as fh:
        r = client.post(f'/api/workspaces/{wid}/inputs/{slot}', files={'file': (path.name, fh)})
    assert r.status_code == 200, r.text
    return r.json()


def _loaded(client, export, *, geography: bool = False) -> str:
    wid = _workspace(client)
    red, loads, equip = export
    for slot, path in (('red', red), ('loads', loads), ('equipment', equip)):
        _upload(client, wid, slot, path)
    client.put(f'/api/workspaces/{wid}/options',
               json={'include_geography': geography, 'source_crs': CRS_SINTETICO})
    job = client.post(f'/api/workspaces/{wid}/load').json()
    state = esperar_trabajo(client, job)
    assert state['status'] == 'done', state
    return wid


def test_powerfactory_usa_un_dgs_unido_para_la_seleccion_exacta(tmp_path):
    import os

    from convertersmartgrid.presentacion.web.services import dgs_jobs
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    ws.out_dir.mkdir(parents=True)
    for name in ('AL101', 'AL102', 'RED_UNIDA'):
        (ws.out_dir / f'{name}.dgs').write_text('DGS', encoding='ascii')
    ws.groups['RED_UNIDA'] = {
        'name': 'RED_UNIDA', 'feeders': ['AL101', 'AL102'], 'status': 'ok',
        'converted_at': 20.0,
    }
    ws.conversions = {
        'NET_AL101': {'feeder': 'AL101', 'converted_at': 10.0},
        'NET_AL102': {'feeder': 'AL102', 'converted_at': 11.0},
    }

    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['RED_UNIDA']
    assert missing == []
    # 022:RF-52, 092 T2 (Pisco, 2026-11-08): los rótulos del vínculo traen el de la barra de SET.
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL101 + AL102', 'AL102'])
    assert [job[0] for job in jobs] == ['RED_UNIDA'] and missing == []

    ws.groups['RED_UNIDA'] = {
        'name': 'RED_UNIDA', 'feeders': ['AL101', 'AL102', 'AL103'],
        'requested_feeders': ['AL101', 'AL102'], 'status': 'ok',
        'converted_at': 20.0,
    }
    (ws.out_dir / 'AL103.dgs').write_text('DGS', encoding='ascii')
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['RED_UNIDA']
    assert missing == []

    ws.conversions['NET_AL103'] = {'feeder': 'AL103', 'converted_at': 21.0}
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['AL101', 'AL102']
    assert missing == []

    ws.conversions['NET_AL102']['converted_at'] = 21.0
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['AL101', 'AL102']
    assert missing == []

    ws.groups['RED_UNIDA'] = {
        'name': 'RED_UNIDA', 'feeders': ['AL101', 'AL102'], 'status': 'ok',
    }
    os.utime(ws.out_dir / 'AL101.dgs', ns=(10_000, 10_000))
    os.utime(ws.out_dir / 'AL102.dgs', ns=(11_000, 11_000))
    os.utime(ws.out_dir / 'RED_UNIDA.dgs', ns=(20_000, 20_000))
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['RED_UNIDA']
    assert missing == []

    os.utime(ws.out_dir / 'AL102.dgs', ns=(21_000, 21_000))
    jobs, missing = dgs_jobs(ws, ['AL101', 'AL102'])
    assert [job[0] for job in jobs] == ['AL101', 'AL102']
    assert missing == []


def test_powerfactory_importa_dgs_aunque_pandapower_avise_isla(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    dgs = ws.out_dir / 'RED.dgs'
    dgs.parent.mkdir(parents=True)
    dgs.write_text('DGS', encoding='ascii')
    dgs.with_name('RED_feeder_metadata.json').write_text('{}', encoding='utf-8')
    monkeypatch.setattr(services, 'dgs_jobs', lambda _ws, _feeders: ([('RED', dgs, None)], []))
    monkeypatch.setattr(services, '_script', lambda _name: tmp_path / 'script.py')
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, tmp_path / 'python.exe'))
    monkeypatch.setattr(services, 'pf_subprocess_env', lambda _pf_dir: {})
    monkeypatch.setattr(services, 'project_root', lambda: tmp_path)
    monkeypatch.setattr(services, 'powerfactory_status', lambda: {'interpreter_reason': 'test'})
    monkeypatch.setattr(services, 'pandapower_preflight', lambda *_args: {
        'disponible': True,
        'import_continued': True,
        'avisos': ['PE194: 2 barras sin alimentar. Se continúa con el import DGS completo.'],
        'feeders': [{'feeder': 'PE194', 'barras_sin_alimentar': 2}],
    })
    logs: list[str] = []
    commands: list[list[str]] = []
    def importar(command, **_kwargs):
        import json
        commands.append(command)
        dgs_fijado = command[command.index('--import-dgs') + 1]
        Path(command[command.index('--output-json') + 1]).write_text(json.dumps({
            'feeder': Path(dgs_fijado).stem, 'powerfactory_runtime_pass': True,
            'import': {'ok': True, 'dgs': dgs_fijado, 'project_path': 'UNITARIO',
                       'project_folder': command[command.index('--pf-carpeta') + 1]},
            'source_verification': {'status': 'NOT_REQUESTED'},
            'load_flow': {'requested': True, 'return_code': 0, 'ldf_valid': True},
        }), encoding='utf-8')
        return 0
    ctx = SimpleNamespace(
        log=logs.append,
        progress=lambda *_args: None,
        check_cancel=lambda: None,
        run_process=importar,
    )

    result = services.powerfactory_flow(ws, ctx, ['RED'])

    # 015:RF-41: el oráculo, con el modelo de la fuente y sus cargas, antes de importar.
    assert result['ok'] == 1
    assert result['preflight']['feeders'][0]['barras_sin_alimentar'] == 2
    assert len(commands) == 1
    fijado = Path(commands[0][commands[0].index('--import-dgs') + 1])
    assert fijado.name == dgs.name and fijado.parent != dgs.parent
    assert Path(commands[0][commands[0].index('--feeder-metadata') + 1]) == (
        fijado.with_name('RED_feeder_metadata.json'))
    assert not fijado.parent.exists()  # 065:RF-6: se limpia el pin, se conserva el DGS publicado.
    assert dgs.is_file()
    assert 'Se continúa con el import DGS completo.' in '\n'.join(logs)


def test_check_powerfactory_exige_metadata_para_no_dejar_columna_vacia(tmp_path, monkeypatch):
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    ws.out_dir.mkdir(parents=True)
    (ws.out_dir / 'RED.dgs').write_text('DGS', encoding='ascii')
    monkeypatch.setattr(services, '_script', lambda _name: tmp_path / 'script.py')
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, tmp_path / 'python.exe'))

    with pytest.raises(services.UserError, match='Falta la trazabilidad por alimentador'):
        services.check_powerfactory_flow(ws, ['RED'])


def test_health_expone_capacidades_y_presets_sin_crs_en_grados(client):
    body = client.get('/api/health').json()
    assert {'geography', 'xlsx', 'access'} <= set(body['capabilities'])
    codes = [p['code'] for p in body['crs_presets']]
    assert 'EPSG:4326' not in codes, 'un CRS en grados falsea las longitudes (C-01)'


def test_hoja_null_activa_lienzo_dinamico(client):
    wid = _workspace(client)
    fijo = client.put(f'/api/workspaces/{wid}/options', json={'hoja': 'A0'})
    assert fijo.json()['options']['hoja'] == 'A0'
    automatico = client.put(f'/api/workspaces/{wid}/options', json={'hoja': None})
    assert automatico.json()['options']['hoja'] is None


def test_flujo_completo_subir_cargar_convertir_descargar(client, export):
    wid = _loaded(client, export)
    feeders = client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']
    assert len(feeders) == 3
    name = feeders[0]['feeder']

    job = client.post(f'/api/workspaces/{wid}/convert', json={'feeders': [name]}).json()
    state = esperar_trabajo(client, job)
    assert state['status'] == 'done', state
    assert state['result']['summary']['ok'] == 1

    row = next(f for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']
               if f['feeder'] == name)
    assert row['conversion']['status'] == 'ok'
    assert row['conversion']['dgs'] == f'{name}.dgs'

    dgs = client.get(f'/api/workspaces/{wid}/files/{name}.dgs', params={'download': 1})
    assert dgs.status_code == 200 and len(dgs.content) > 100
    archive = client.post(f'/api/workspaces/{wid}/outputs/archive', json={'feeders': [name]})
    assert archive.status_code == 202
    prepared = esperar_trabajo(client, archive.json())
    assert prepared['status'] == 'done', prepared
    z = client.get(prepared['result']['download'])
    assert z.status_code == 200 and z.content[:2] == b'PK'


def test_el_estado_de_conversion_se_acumula_entre_lotes(client, export):
    """batch_manifest.json solo recuerda el último lote; la tabla recuerda todos."""
    wid = _loaded(client, export)
    names = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    for name in names[:2]:
        esperar_trabajo(client, client.post(f'/api/workspaces/{wid}/convert', json={'feeders': [name]}).json())
    rows = client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']
    assert sum(1 for r in rows if r['conversion'] and r['conversion']['status'] == 'ok') == 2


def test_el_registro_numera_los_eventos_para_no_perder_lineas(client, export):
    wid = _loaded(client, export)
    events = client.get(f'/api/workspaces/{wid}/events').json()
    seqs = [e['seq'] for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert any('Carga e inventario' in e['data'].get('text', '') for e in events if e['type'] == 'log')
    later = client.get(f'/api/workspaces/{wid}/events', params={'since': seqs[-1]}).json()
    # Desde la última vista no se repite ninguna. Que no llegue otra no es del registro: en la puerta del 2026-11-11, con
    # 4 766 pruebas en un proceso, una tarea de fondo de la carga escribió una línea más entre las dos lecturas.
    assert all(e['seq'] > seqs[-1] for e in later)


def test_websocket_entrega_el_registro(client, export):
    wid = _loaded(client, export)
    with client.websocket_connect(f'/api/workspaces/{wid}/ws?since=0') as ws:
        batch = ws.receive_json()
    # 086:RF-9: la numeración no empieza en 1: sigue creciendo de un arranque a otro.
    assert batch and [e['seq'] for e in batch] == sorted(e['seq'] for e in batch)
    _despertar_websocket(client, wid)


def _despertar_websocket(client, wid: str) -> None:
    """MEJ8: el servidor solo ve el cierre al mandar el siguiente latido (15 s); se le despierta sin añadir eventos.

    El bucle del WebSocket espera en ``events.wait`` y manda ``[]`` al vencer el plazo; despertado antes, manda el
    mismo latido vacío a la conexión cerrada y termina. El registro de eventos no cambia.
    """
    eventos = client.app.state.store.get(wid).events
    for _ in range(20):          # por si el hilo aún no había vuelto a esperar: como mucho 1 s
        with eventos._cond:
            eventos._cond.notify_all()
        time.sleep(0.05)


def test_un_fichero_en_la_casilla_equivocada_avisa_pero_entra(client, export):
    red, loads, equip = export
    wid = _workspace(client)
    body = _upload(client, wid, 'loads', equip)
    assert body['warning'], 'el catálogo en la casilla de CARGA debe avisar'
    assert body['workspace']['inputs']['loads']['name'] == equip.name


def test_asignacion_automatica_por_contenido(client, export):
    wid = _workspace(client)
    files = [('files', (p.name, p.read_bytes())) for p in reversed(export)]
    body = client.post(f'/api/workspaces/{wid}/inputs-auto', files=files).json()
    assert {a['slot'] for a in body['assigned']} == {'red', 'loads', 'equipment'}
    assert body['workspace']['missing_inputs'] == []


def test_convertir_sin_cargar_es_error_de_usuario_y_no_500(client, export):
    wid = _workspace(client)
    for slot, path in zip(('red', 'loads', 'equipment'), export):
        _upload(client, wid, slot, path)
    r = client.post(f'/api/workspaces/{wid}/convert', json={'all': True})
    assert r.status_code == 400
    assert 'Primero cargue' in r.json()['detail']


def test_crs_en_grados_se_rechaza_antes_de_convertir(client, export):
    pytest.importorskip('pyproj')
    wid = _loaded(client, export, geography=True)
    r = client.put(f'/api/workspaces/{wid}/options', json={'source_crs': 'EPSG:4326'})
    assert r.json()['warning']
    r = client.post(f'/api/workspaces/{wid}/convert', json={'all': True})
    assert r.status_code == 400


def test_cambiar_una_entrada_invalida_lo_cargado(client, export):
    wid = _loaded(client, export)
    assert client.get(f'/api/workspaces/{wid}').json()['loaded']
    _upload(client, wid, 'loads', export[1])
    assert not client.get(f'/api/workspaces/{wid}').json()['loaded']


def test_no_se_sirven_ficheros_fuera_de_la_salida(client, export):
    wid = _workspace(client)
    r = client.get(f'/api/workspaces/{wid}/files/../workspace.json')
    assert r.status_code in (400, 404)


def test_el_espacio_sobrevive_a_un_reinicio(tmp_path, export, monkeypatch):
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    root = tmp_path / 'web'
    with TestClient(create_app(root)) as c:
        wid = _workspace(c)
        _upload(c, wid, 'red', export[0])
        c.put(f'/api/workspaces/{wid}/options', json={'source_crs': 'EPSG:32717'})
    with TestClient(create_app(root)) as c:
        body = c.get(f'/api/workspaces/{wid}').json()
    assert body['inputs']['red']['name'] == export[0].name
    assert body['options']['source_crs'] == 'EPSG:32717'
    assert body['loaded'] is False, 'el dataset no se persiste: se vuelve a cargar'


def test_procesos_en_paralelo_se_eligen_y_se_validan(client):
    health = client.get('/api/health').json()
    assert health['parallel']['auto'] >= 1 and health['parallel']['cpus'] >= 1
    assert health['default_options']['workers'] == 0, 'automático por defecto'

    wid = _workspace(client)
    r = client.put(f'/api/workspaces/{wid}/options', json={'workers': 2})
    assert r.status_code == 200 and r.json()['options']['workers'] == 2
    for fuera_de_rango in (-1, 999):
        r = client.put(f'/api/workspaces/{wid}/options', json={'workers': fuera_de_rango})
        assert r.status_code == 422, fuera_de_rango


def test_convertir_en_paralelo_da_lo_mismo_que_en_serie(client, tmp_path):
    export = write_export(ExportSpec(feeders=5, sections_per_feeder=6, seed=7), tmp_path / 'export')
    resultados = {}
    for workers in (1, 2):
        wid = _loaded(client, export)
        client.put(f'/api/workspaces/{wid}/options', json={'workers': workers})
        job = client.post(f'/api/workspaces/{wid}/convert', json={'all': True}).json()
        state = esperar_trabajo(client, job, timeout=120)
        assert state['status'] == 'done', state
        assert state['result']['workers'] == workers
        assert state['result']['summary']['ok'] == 5
        nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
        resultados[workers] = {
            n: client.get(f'/api/workspaces/{wid}/files/{n}.dgs', params={'download': 1}).content
            for n in nombres
        }
    assert resultados[1] == resultados[2]


# ------------------------------------------------------------ rutas del disco del servidor
def _ruta_local(tmp_path, monkeypatch, **kwargs):
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'no-frontend'))
    red, _carga, _equipo = write_export(ExportSpec(feeders=2), tmp_path / 'e')
    with TestClient(create_app(tmp_path / 'web', **kwargs)) as c:
        wid = c.post('/api/workspaces').json()['id']
        health = c.get('/api/health').json()
        r = c.post(f'/api/workspaces/{wid}/inputs/red/path', json={'path': str(red)})
    return health['server_paths'], r.status_code


@pytest.mark.parametrize('host', ['0.0.0.0', '192.168.1.20', '::'])
def test_rutas_locales_cerradas_si_escucha_en_red_aunque_la_variable_diga_1(
        tmp_path, monkeypatch, host):
    """001:RF-15 — con host de red, 403 en /inputs/{slot}/path aunque CSG_WEB_SERVER_PATHS=1."""
    monkeypatch.setenv('CSG_WEB_SERVER_PATHS', '1')
    assert _ruta_local(tmp_path, monkeypatch, host=host) == (False, 403)


def test_rutas_locales_cerradas_si_no_se_sabe_donde_escucha(tmp_path, monkeypatch):
    """001:RF-15 — sin host (p. ej. `uvicorn --factory` a mano), cerradas por defecto."""
    monkeypatch.delenv('CSG_WEB_HOST', raising=False)
    monkeypatch.setenv('CSG_WEB_SERVER_PATHS', '1')
    assert _ruta_local(tmp_path, monkeypatch) == (False, 403)


def test_rutas_locales_abiertas_en_loopback_y_apagables(tmp_path, monkeypatch):
    """001:RF-15 — en 127.0.0.1 se admiten; la variable solo puede apagarlas."""
    monkeypatch.delenv('CSG_WEB_SERVER_PATHS', raising=False)
    assert _ruta_local(tmp_path / 'a', monkeypatch, host='127.0.0.1') == (True, 200)
    monkeypatch.setenv('CSG_WEB_HOST', 'localhost')
    assert _ruta_local(tmp_path / 'b', monkeypatch) == (True, 200)
    monkeypatch.setenv('CSG_WEB_SERVER_PATHS', '0')
    assert _ruta_local(tmp_path / 'c', monkeypatch, host='127.0.0.1') == (False, 403)


def test_el_lanzador_pasa_la_interfaz_de_escucha_a_la_api(monkeypatch):
    """001:RF-15 — `convertersmartgrid-web --host` llega a create_app, que con factory=True no tiene argumentos."""
    import sys
    import types

    from convertersmartgrid.presentacion.web import __main__ as lanzador

    llamadas = []
    class Servidor:
        def __init__(self, config):
            self.should_exit = False
            llamadas.append(config)

        def run(self):
            pass

    monkeypatch.setitem(sys.modules, 'uvicorn', types.SimpleNamespace(
        Config=lambda *a, **k: k, Server=Servidor, run=lambda *a, **k: llamadas.append(k)))
    monkeypatch.delenv('CSG_WEB_HOST', raising=False)
    monkeypatch.setenv('CSG_WEB_SERVER_PATHS', '1')
    # Sin esto la prueba fallaba con la web del operador abierta en el 8765.
    monkeypatch.setattr(lanzador, 'puerto_ocupado', lambda *_a: False)
    # 086:RF-20: fuera de esta máquina ya no arranca; lo prueba tests/test_seguridad_web.py.
    assert lanzador.main(['--host', 'localhost', '--no-browser']) == 0
    assert llamadas and llamadas[0]['host'] == 'localhost'
    import os
    assert os.environ['CSG_WEB_HOST'] == 'localhost'



# ------------------------------------------------------------ interruptores de conversión
# Cada interruptor del panel «Opciones de conversión» deja su fichero en la salida, tanto
# al convertir alimentadores sueltos como al unirlos. La red unida solo recibía «strict»:
# salía siempre georreferenciada y sin Excel, sin TSV y sin mapa, con los interruptores
# encendidos.
_INTERRUPTORES = {
    'write_preview': ('_preview.html', '_preview.geojson'),
    'export_xlsx': ('.xlsx',),
    'export_tsv': ('_dgs_tables/ElmLne.tsv',),
}


def _salidas(client, wid: str) -> set[str]:
    return {o['path'] for o in client.get(f'/api/workspaces/{wid}/outputs').json()}


def _convertir(client, wid: str, cuerpo: dict) -> dict:
    state = esperar_trabajo(client, client.post(f'/api/workspaces/{wid}/convert', json=cuerpo).json(),
                            timeout=120)
    assert state['status'] == 'done', state
    return state


@pytest.mark.parametrize('unir', [False, True], ids=['suelto', 'red_unida'])
@pytest.mark.parametrize('opcion', sorted(_INTERRUPTORES))
def test_cada_interruptor_deja_su_fichero(client, export, opcion, unir):
    wid = _loaded(client, export, geography=True)
    nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    r = client.put(f'/api/workspaces/{wid}/options', json={opcion: True})
    assert r.status_code == 200 and r.json()['options'][opcion] is True
    if unir:
        _convertir(client, wid, {'feeders': nombres[:2], 'unir': True, 'nombre': 'RED'})
        base = 'RED'
    else:
        _convertir(client, wid, {'feeders': nombres[:1]})
        base = nombres[0]
    salidas = _salidas(client, wid)
    assert f'{base}.dgs' in salidas
    for sufijo in _INTERRUPTORES[opcion]:
        assert f'{base}{sufijo}' in salidas, sorted(salidas)
    # Y apagado no deja nada: el fichero sale del interruptor, no de un valor por defecto.
    for otra, sufijos in _INTERRUPTORES.items():
        if otra != opcion:
            assert not any(f'{base}{s}' in salidas for s in sufijos), (otra, sorted(salidas))


def test_la_red_unida_trae_su_mapa_para_la_pestana_de_resultados(client, export):
    wid = _loaded(client, export, geography=True)
    nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    client.put(f'/api/workspaces/{wid}/options', json={'write_preview': True, 'export_xlsx': True})
    _convertir(client, wid, {'feeders': nombres[:2], 'unir': True, 'nombre': 'RED'})
    grupo = next(g for g in client.get(f'/api/workspaces/{wid}').json()['groups'] if g['name'] == 'RED')
    assert grupo['preview_html'] == 'RED_preview.html'
    assert grupo['xlsx'] == 'RED.xlsx'


@pytest.mark.parametrize('unir', [False, True], ids=['suelto', 'red_unida'])
def test_sin_georreferenciacion_no_hay_gps_ni_diagrama(client, export, unir):
    nombres_dgs = {}
    for geo in (True, False):
        wid = _loaded(client, export, geography=geo)
        nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
        if unir:
            _convertir(client, wid, {'feeders': nombres[:2], 'unir': True, 'nombre': 'RED'})
            base = 'RED'
        else:
            _convertir(client, wid, {'feeders': nombres[:1]})
            base = nombres[0]
        assert (f'{base}_geography.json' in _salidas(client, wid)) is geo
        nombres_dgs[geo] = client.get(f'/api/workspaces/{wid}/files/{base}.dgs',
                                      params={'download': 1}).content.decode('utf-8', 'replace')
    assert 'IntGrf' in nombres_dgs[True]
    assert 'IntGrf' not in nombres_dgs[False]


@pytest.mark.parametrize('unir', [False, True], ids=['suelto', 'red_unida'])
def test_el_modo_estricto_llega_al_motor(client, export, monkeypatch, unir):
    from convertersmartgrid.aplicacion import batch

    vistos = []
    original = batch.build_feeder_model

    def espia(*args, **kwargs):
        vistos.append(kwargs.get('strict'))
        return original(*args, **kwargs)

    monkeypatch.setattr(batch, 'build_feeder_model', espia)
    wid = _loaded(client, export)
    nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    client.put(f'/api/workspaces/{wid}/options', json={'strict': False, 'workers': 1})
    cuerpo = ({'feeders': nombres[:2], 'unir': True, 'nombre': 'RED'} if unir
              else {'feeders': nombres[:1]})
    _convertir(client, wid, cuerpo)
    assert vistos and all(v is False for v in vistos), vistos


def test_vista_previa_sin_georreferenciacion_se_rechaza_tambien_al_unir(client, export):
    wid = _loaded(client, export)
    nombres = [f['feeder'] for f in client.get(f'/api/workspaces/{wid}/feeders').json()['feeders']]
    client.put(f'/api/workspaces/{wid}/options', json={'write_preview': True})
    r = client.post(f'/api/workspaces/{wid}/convert',
                    json={'feeders': nombres[:2], 'unir': True, 'nombre': 'RED'})
    assert r.status_code == 400, r.text
    assert 'georreferenciación' in r.json()['detail']


def test_el_arranque_no_abre_otro_servidor_si_el_puerto_esta_ocupado(capsys, monkeypatch):
    """001:RF-31 — con el puerto y los siguientes en manos de otro programa, sale con 2 y lo nombra."""
    import socket

    from convertersmartgrid.presentacion.web import __main__ as lanzador

    # Otro programa (no un Conversor) y ningún puerto libre después: no hay qué hacer.
    monkeypatch.setattr(lanzador, 'conversor_en', lambda *_a, **_k: None)
    monkeypatch.setattr(lanzador, 'puerto_libre_siguiente', lambda *_a: None)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        s.listen(8)
        port = s.getsockname()[1]
        assert lanzador.puerto_ocupado('127.0.0.1', port)
        assert lanzador.main(['--port', str(port), '--no-browser']) == 2
    err = capsys.readouterr().err
    assert 'Ciérrelo con' in err
    # El que escucha es esta misma prueba: el aviso da su PID para cerrarlo sin ventana.
    assert f'proceso {os.getpid()}' in err


def test_086_rf56_el_perfil_se_carga_desde_la_web(client, tmp_path, monkeypatch):
    """086:RF-56 — con errores no se escribe nada; bueno, queda con su estructura y copia del anterior."""
    import json as _json

    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    destino = tmp_path / 'datos' / 'config' / 'perfil_empresa.json'
    monkeypatch.setenv(VARIABLE_RUTA, str(destino))
    malo = client.post('/api/perfil', files={'perfil': ('p.json', b'{no es json', 'application/json')})
    assert malo.status_code == 422 and not destino.exists()
    sin_estructura = client.post('/api/perfil', files={'perfil': ('p.json', b'{"estructura": "e.json"}', 'application/json')})
    assert sin_estructura.status_code == 422 and 'estructura' in sin_estructura.json()['detail'] and not destino.exists()
    perfil = {'crs_origen': 'EPSG:32718', 'calibracion': {'bancos_kvar_por_tension': {'10': 300}}}
    bueno = client.post('/api/perfil', files={'perfil': ('p.json', _json.dumps(perfil).encode(), 'application/json')})
    assert bueno.status_code == 200, bueno.text
    assert _json.loads(destino.read_text(encoding='utf-8'))['crs_origen'] == 'EPSG:32718'
    otro = {**perfil, 'crs_origen': 'EPSG:32717'}
    assert client.post('/api/perfil', files={'perfil': ('p.json', _json.dumps(otro).encode(), 'application/json')}).status_code == 200
    assert _json.loads((destino.parent / 'perfil_empresa.json.bak').read_text(encoding='utf-8'))['crs_origen'] == 'EPSG:32718'
    estado = client.get('/api/perfil').json()
    assert estado['existe'] and estado['errores'] == [] and isinstance(estado['faltan'], list)


# ------------------------------------------------------------ 086:RF-67 a RF-69, salidas a la red
def test_086_rf69_lista_las_salidas_con_su_estado_origen_y_destino(client, monkeypatch):
    """086:RF-69 — todas las salidas, con su estado, quién lo decide y adónde van; solo teselas se cambia."""
    from convertersmartgrid.dominio.salidas_red import SALIDAS

    for s in SALIDAS.values():
        monkeypatch.delenv(s.variable, raising=False)
    monkeypatch.setenv('CSG_EDICION', 'producto')
    r = client.get('/api/salidas')
    assert r.status_code == 200
    filas = {f['nombre']: f for f in r.json()['salidas']}
    assert set(filas) == set(SALIDAS)
    for nombre, f in filas.items():
        assert f['encendida'] is False and f['origen'] == 'edicion'
        assert f['destino'] == SALIDAS[nombre].destino and f['variable'] == SALIDAS[nombre].variable
        assert f['cambiable'] is (nombre == 'teselas')
    assert filas['teselas']['destino'] == 'OpenStreetMap y Esri World Imagery'
    r = client.post('/api/salidas/internet', json={'encendida': True})
    assert r.status_code == 403 and 'CSG_SALIDA_INTERNET' in r.json()['detail']
    assert client.post('/api/salidas/no_existe', json={'encendida': True}).status_code == 404
    assert client.post('/api/salidas/teselas', json={'encendida': 'quizá'}).status_code == 422
    assert client.post('/api/salidas/teselas', json={'encendida': True, 'otra': 1}).status_code == 422


def test_086_rf67_encender_el_fondo_de_mapa_se_recuerda_en_el_equipo(client, monkeypatch):
    """086:RF-67 — el POST lo guarda fuera de git y la conversión siguiente lo usa; un servidor nuevo lo lee igual."""
    from convertersmartgrid.dominio.salidas_red import SALIDAS, ruta_guardadas, salida_permitida

    monkeypatch.delenv(SALIDAS['teselas'].variable, raising=False)
    monkeypatch.setenv('CSG_EDICION', 'producto')
    assert salida_permitida('teselas') is False
    r = client.post('/api/salidas/teselas', json={'encendida': True})
    assert r.status_code == 200
    teselas = next(f for f in r.json()['salidas'] if f['nombre'] == 'teselas')
    assert teselas['encendida'] is True and teselas['origen'] == 'equipo' and teselas['cambiable'] is True
    assert json.loads(ruta_guardadas().read_text(encoding='utf-8')) == {'teselas': True}
    assert salida_permitida('teselas') is True
    r = client.post('/api/salidas/teselas', json={'encendida': False})
    assert next(f for f in r.json()['salidas'] if f['nombre'] == 'teselas')['encendida'] is False
    assert salida_permitida('teselas') is False


def test_086_rf68_con_la_variable_fijada_la_web_no_la_cambia(client, monkeypatch):
    """086:RF-68 — la variable manda: el GET dice «variable» y no cambiable, y el POST se niega sin tocar nada."""
    from convertersmartgrid.dominio.salidas_red import SALIDAS, ruta_guardadas

    monkeypatch.setenv(SALIDAS['teselas'].variable, '1')
    teselas = next(f for f in client.get('/api/salidas').json()['salidas'] if f['nombre'] == 'teselas')
    assert teselas['encendida'] is True and teselas['origen'] == 'variable' and teselas['cambiable'] is False
    r = client.post('/api/salidas/teselas', json={'encendida': False})
    assert r.status_code == 409 and SALIDAS['teselas'].variable in r.json()['detail']
    assert not ruta_guardadas().exists()


def _web_con_puerta(tmp_path, monkeypatch):
    """La aplicación con la puerta de 086:RF-17 a RF-21 encendida y la sesión de un arranque, como la usa el navegador."""
    from convertersmartgrid.dominio import sesion_web
    from convertersmartgrid.presentacion.web import seguridad

    puerto = 8793
    monkeypatch.setattr(sesion_web, 'EXIGIR_SEGURIDAD', True)
    monkeypatch.setenv(sesion_web.VARIABLE_CARPETA, str(tmp_path / 'sesiones'))
    monkeypatch.setenv(sesion_web.VARIABLE_PUERTO, str(puerto))
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    sesion = sesion_web.crear_sesion(puerto)
    app = create_app(tmp_path / 'web', host='127.0.0.1')
    cliente = TestClient(app, base_url=f'http://127.0.0.1:{puerto}', client=('127.0.0.1', 50000),
                         follow_redirects=False)
    cookie = {'Cookie': f'{seguridad.nombre_cookie(puerto)}={sesion.token}'}
    return app, cliente, cookie, f'http://127.0.0.1:{puerto}'


def test_086_rf21_la_web_incrusta_su_vista_previa_y_su_mapa_y_nada_mas(tmp_path, monkeypatch):
    """086:RF-21 — Modules.tsx y MapaCargas.tsx enseñan sus páginas en un iframe de la propia web: esas dos respuestas
    se dejan enmarcar solo por la web (SAMEORIGIN y frame-ancestors 'self') y siguen aisladas; el resto, DENY y 'none'.
    Antes la puerta les añadía DENY y el navegador dejaba el marco en blanco (revisión en pantalla, 2026-11-14)."""
    app, cliente, cookie, base = _web_con_puerta(tmp_path, monkeypatch)
    iframe = {**cookie, 'Accept': 'text/html', 'Sec-Fetch-Dest': 'iframe', 'Sec-Fetch-Site': 'same-origin'}
    with cliente as c:
        wid = c.post('/api/workspaces', headers={**cookie, 'Origin': base}).json()['id']
        salida = app.state.store.get(wid).out_dir
        salida.mkdir(parents=True, exist_ok=True)
        (salida / 'AL1_preview.html').write_text('<html>vista</html>', encoding='utf-8')
        incrustadas = [c.get(f'/api/workspaces/{wid}/files/AL1_preview.html', headers=iframe),
                       c.get(f'/api/workspaces/{wid}/mapa-cargas/pagina', params={'project': 'P'}, headers=iframe)]
        resto = [c.get('/api/health', headers=iframe),
                 c.get(f'/api/workspaces/{wid}/files/AL1_preview.html', params={'download': 'true'}, headers=iframe)]
    for r in incrustadas:
        assert r.status_code == 200 and 'location' not in r.headers
        assert r.headers['x-frame-options'] == 'SAMEORIGIN'
        assert "frame-ancestors 'self'" in r.headers['content-security-policy']
        assert r.headers['content-security-policy'].startswith('sandbox allow-scripts')
    for r in resto:
        assert r.headers['x-frame-options'] == 'DENY'
        assert "frame-ancestors 'none'" in r.headers['content-security-policy']


def _perfil_de_planificacion(monkeypatch, **planificacion) -> None:
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil',
                        lambda *a, **k: {'planificacion': dict(planificacion)})


def test_072_rf36_el_anio_de_presentacion_tiene_un_rango_y_la_web_lo_lee_de_la_api(client, monkeypatch):
    """072:RF-1, 072:RF-36 — un solo año de presentación: el de «Tipo de análisis» y el del paso 5 son el mismo valor.
    La revisión en pantalla (2026-11-14) vio dos campos con esa etiqueta y rangos distintos (1900–2200 y 2000–2100). Ahora
    el rango lo da la API con los tipos, y la ruta de los tipos y la de «Planificar» lo validan igual, con 422."""
    _perfil_de_planificacion(monkeypatch)
    r = client.get('/api/planeamiento/tipos')
    assert r.status_code == 200
    tipos = r.json()
    # Antes de indexar: sin el rango, la prueba cae por su aserción (la API no lo da), no por un KeyError.
    assert 'anio_presentacion_rango' in tipos, f'la ruta de los tipos no da el rango del año: {sorted(tipos)}'
    rango = tipos['anio_presentacion_rango']
    minimo, maximo = rango['min'], rango['max']
    assert isinstance(minimo, int) and isinstance(maximo, int) and minimo < maximo
    esquema = client.get('/openapi.json').json()
    pide = esquema['components']['schemas']['PideIn']['properties']['anio_presentacion']['anyOf'][0]
    assert (pide['minimum'], pide['maximum']) == (minimo, maximo)
    (parametro,) = [p for p in esquema['paths']['/api/planeamiento/tipos']['get']['parameters']
                    if p['name'] == 'anio_presentacion']
    assert (parametro['schema']['anyOf'][0]['minimum'], parametro['schema']['anyOf'][0]['maximum']) == (minimo, maximo)
    for dentro in (minimo, maximo):
        r = client.get('/api/planeamiento/tipos', params={'anio_presentacion': dentro})
        assert r.status_code == 200 and r.json()['estudio']['anio_presentacion'] == dentro
    for fuera in (minimo - 1, maximo + 1, 0, -2027):
        assert client.get('/api/planeamiento/tipos', params={'anio_presentacion': fuera}).status_code == 422, fuera
    for basura in ('dos mil', '2027.5'):
        assert client.get('/api/planeamiento/tipos', params={'anio_presentacion': basura}).status_code == 422, basura
    wid = _workspace(client)
    cuerpo = {'project': 'P', 'feeders': ['F1'], 'implementar': False, 'plazo': 'pide'}
    for fuera in (minimo - 1, maximo + 1):
        r = client.post(f'/api/workspaces/{wid}/pide', json={**cuerpo, 'anio_presentacion': fuera})
        assert r.status_code == 422, (fuera, r.text)
    assert not [j for j in client.app.state.jobs.list(wid) if j.kind == 'pide']


def test_072_rf36_el_anio_del_perfil_fuera_de_rango_se_rechaza_antes_de_encolar(client, monkeypatch):
    """072:RF-36 — sin año en la petición, el del perfil tiene que caer en el mismo rango; si no, 422 con un mensaje que
    dice qué año, cuál es el rango y dónde se corrige, y no se encola nada."""
    _perfil_de_planificacion(monkeypatch)
    tipos = client.get('/api/planeamiento/tipos').json()
    assert 'anio_presentacion_rango' in tipos, f'la ruta de los tipos no da el rango del año: {sorted(tipos)}'
    rango = tipos['anio_presentacion_rango']
    _perfil_de_planificacion(monkeypatch, anio_presentacion=rango['min'] - 1)
    wid = _workspace(client)
    r = client.post(f'/api/workspaces/{wid}/pide',
                    json={'project': 'P', 'feeders': ['F1'], 'implementar': False, 'plazo': 'pide'})
    assert r.status_code == 422
    detalle = r.json()['detail']
    assert str(rango['min'] - 1) in detalle and str(rango['min']) in detalle and str(rango['max']) in detalle
    assert 'perfil' in detalle
    assert not [j for j in client.app.state.jobs.list(wid) if j.kind == 'pide']


def test_rutas_del_pit_montadas_en_la_app(client):
    """107-P10c — la app real monta las rutas del PIT: /api/pit/expediente valida su pedido (422 sin datos) y
    /api/pit/areas responde con las áreas del perfil o con el motivo de que no las haya (no un 404)."""
    assert client.post('/api/pit/expediente', json={}).status_code == 422
    r = client.get('/api/pit/areas')
    assert r.status_code in (200, 422), r.text
    assert 'areas' in r.json() or 'detail' in r.json()


def test_072_rf45_el_proyecto_elegido_es_del_espacio_y_lo_lee_otra_pestana(client, tmp_path):
    """072:RF-45 (usuario, 2026-11-18: «evitar hacer doble trabajo») — el proyecto de DIgSILENT y sus alimentadores
    elegidos en una pestaña («Cargas en DIgSILENT») son del espacio: otra pestaña («PIDE»), que pide el espacio por su
    cuenta, lee los mismos, y quedan en su workspace.json (escritura atómica). Sin espacios sobrantes ni repetidos; «»
    deja el espacio sin proyecto."""
    wid = _workspace(client)
    vacio = client.get(f'/api/workspaces/{wid}').json()['options']
    assert vacio.get('pf_proyecto_elegido') is None and vacio.get('pf_alimentadores_elegidos') is None, vacio
    r = client.put(f'/api/workspaces/{wid}/options',
                   json={'pf_proyecto_elegido': ' Lote/P2 ', 'pf_alimentadores_elegidos': ['F3', ' F4', 'F3', '']})
    assert r.status_code == 200, r.text
    devuelto = r.json()['options']
    assert (devuelto.get('pf_proyecto_elegido'), devuelto.get('pf_alimentadores_elegidos')) == ('Lote/P2', ['F3', 'F4']), devuelto
    # Otra pestaña: una petición aparte, sin nada del navegador de la primera.
    otra = client.get(f'/api/workspaces/{wid}').json()['options']
    assert (otra.get('pf_proyecto_elegido'), otra.get('pf_alimentadores_elegidos')) == ('Lote/P2', ['F3', 'F4']), otra
    guardado = json.loads((tmp_path / 'web' / wid / 'workspace.json').read_text(encoding='utf-8'))['options']
    assert (guardado.get('pf_proyecto_elegido'), guardado.get('pf_alimentadores_elegidos')) == ('Lote/P2', ['F3', 'F4']), guardado
    # Las demás opciones no se tocan, y «» quita el proyecto.
    assert otra['target_crs'] == vacio['target_crs'] and otra['strict'] == vacio['strict']
    r = client.put(f'/api/workspaces/{wid}/options', json={'pf_proyecto_elegido': ''})
    assert r.status_code == 200 and r.json()['options'].get('pf_proyecto_elegido') is None


def test_028_rf21_un_proyecto_que_no_se_puede_recalibrar_no_es_un_error_de_la_web(client):
    """028:RF-21 (18-11, F03 de la e2e de VINCULO) — al elegir un proyecto que no salió de una conversión del espacio, la
    pestaña pedía sus datos de recalibrar y la web respondía 400: el navegador lo apuntaba como error de consola en cada
    pestaña que monta la demanda. Es un estado esperado: 200 con «disponible» falso y su motivo; lanzar el trabajo con ese
    proyecto sigue siendo un 400."""
    wid = _workspace(client)
    r = client.get(f'/api/workspaces/{wid}/demanda/recalibrar', params={'project': 'Prueba/P2'})
    assert r.status_code == 200, (r.status_code, r.text)
    datos = r.json()
    assert datos.get('disponible') is False and datos.get('causa') == 'no_recalibrable' and datos.get('motivo'), datos
    assert client.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                       json={'project': 'Prueba/P2', 'periodo': '2026-07'}).status_code == 400


def test_086_rf135_el_espacio_dice_que_curvas_de_maxima_tiene_en_memoria(client):
    """086:RF-135 — el servidor solo guarda en memoria las curvas de la última máxima buscada y las pierde al
    reiniciarse; el espacio dice de qué máximas las tiene, para que la web no pida las de otra y reciba 404."""
    wid = _workspace(client)
    datos = client.get(f'/api/workspaces/{wid}').json()
    assert datos.get('curvas_cabecera') == [], f'el espacio no dice qué curvas tiene: {sorted(datos)}'
    ws = client.app.state.store.get(wid)
    with ws.lock:
        ws.curvas_cabecera = {'job_ultimo': {'M1': {'curva': [], 'fuera': [], 'alimentador': 'A1'}}}
    assert client.get(f'/api/workspaces/{wid}').json()['curvas_cabecera'] == ['job_ultimo']
    r = client.get(f'/api/workspaces/{wid}/demanda/cabecera/job_anterior/curva', params={'medidor': 'M1'})
    assert r.status_code == 404, 'una máxima que no está en memoria se sigue diciendo con 404, no con datos viejos'


def test_catalogo_de_obras_en_la_web_y_en_excel(client, tmp_path):
    """118:RF-37 — la web da el resumen y los once tipos de la base de obras, y el libro Excel con una hoja por tabla."""
    from io import BytesIO

    from openpyxl import load_workbook

    r = client.get('/api/obras/catalogo')
    assert r.status_code == 200
    datos = r.json()
    assert len(datos['tipos']) == 11 and datos['tipos'][-1]['tipo'] == 'set_nueva'
    assert datos['resumen']['tipos_de_obra'] == 11
    r = client.get('/api/obras/catalogo.xlsx')
    assert r.status_code == 200
    libro = load_workbook(BytesIO(r.content))
    assert libro.sheetnames == ['Tipos de obra', 'Conductores', 'Obras posibles', 'Aplicadas', 'Cartera',
                                'Medidas en DIgSILENT']
    assert libro['Tipos de obra'].max_row == 12
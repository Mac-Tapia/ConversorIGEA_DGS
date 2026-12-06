"""086:RF-144 a RF-154: lo que el operador hace solo desde la web (informe del 2026-12-05, lotes W2, W5 y W6).

El usuario: «deben estar todos los botones y campos necesarios en la web y el frontend». El traslado del operador tenía
ruta y ningún botón (D6); las copias de prueba de DIgSILENT se borraban por consola; los avisos antes de lanzar solo
salían en el Registro. Las opciones de ``tools/sistema_web.py`` en la recalibración (D5) las prueba la rama feat/l6-cadena-sistema-web.
"""
from __future__ import annotations

import random
from pathlib import Path

import fake_pf
import pytest
from apoyo import cargar_herramienta, esperar_trabajo
from fastapi.testclient import TestClient

from convertersmartgrid.adaptadores.powerfactory_binding import (PowerFactoryProjectBinding, record_project_binding,
                                                                   vinculo_del_registro)
from convertersmartgrid.presentacion.web import jobs, services
from convertersmartgrid.presentacion.web.app import create_app

RAIZ = Path(__file__).resolve().parents[1]
borrar = cargar_herramienta('borrar_copias_prueba_pf.py', 'borrar_copias_rf150', tools_en_path=True)


@pytest.fixture()
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.setenv('CSG_ACEPTACION_DATA', str(tmp_path / 'aceptacion'))
    with TestClient(create_app(tmp_path / 'web')) as c:
        yield c


def _espacio(c):
    wid = c.post('/api/workspaces').json()['id']
    return wid, c.app.state.store.get(wid)


def _vinculo(project: str, folder: str, feeders=('F1',), cuando=1.0) -> PowerFactoryProjectBinding:
    return PowerFactoryProjectBinding(project=project, folder=folder, source_run_id='r1', source_mode='txt',
                                      source_fingerprint='a' * 64, feeders=tuple(feeders), dgs_sha256={'F1': 'b' * 64},
                                      native_inventory_sha256='c' * 64, native_reread={'status': 'ok'},
                                      accepted_at=cuando)


# ------------------------------------------------------------------ W2: el traslado del operador

ESCANEO = {'alimentadores': {'PA217': {
    'bancos': [{'banco': 'EBC_1', 'barra': '16726', 'q_nominal_kvar': 450.0, 'origen': 'operador'},
               {'banco': 'BC_CAL_1', 'barra': '16785', 'q_nominal_kvar': 450.0, 'origen': 'conversor'}],
    'tramos_cambiados': [{'tramo': 'SEC_1', 'cambios': {'ternas': [1, 2]}}],
    'generadores': [{'generador': 'G1', 'origen': 'operador'}]}}}


def test_086_rf144_la_web_ensena_lo_que_se_trasladaria(web):
    """086:RF-144 — del escaneo guardado del proyecto de origen: bancos del operador, tramos y lo que va a mano."""
    wid, ws = _espacio(web)
    ws.escaneo = {'P_VIEJO': ESCANEO, 'P_NUEVO': {'alimentadores': {}}}
    r = web.get(f'/api/workspaces/{wid}/powerfactory/cambios-operador', params={'destino': 'P_NUEVO'})
    assert r.status_code == 200 and r.json()['origenes'] == ['P_VIEJO']
    r = web.get(f'/api/workspaces/{wid}/powerfactory/cambios-operador',
                params={'origen': 'P_VIEJO', 'destino': 'P_NUEVO'}).json()
    assert [b['banco'] for b in r['bancos']] == ['EBC_1']
    assert r['tramos'] == [{'alimentador': 'PA217', 'tramo': 'SEC_1', 'ternas': 2}]
    assert r['sin_trasladar'] == [{'alimentador': 'PA217', 'que': 'generador', 'nombre': 'G1'}]
    assert not web.app.state.jobs.list(wid), 'enseñar la lista no lanza nada'


def test_086_rf146_mismo_proyecto_o_sin_escaneo_se_dice(web):
    """086:RF-146 — el mismo proyecto o uno sin escaneo guardado: 400 con su motivo y nada encolado."""
    wid, ws = _espacio(web)
    ws.escaneo = {'P_VIEJO': ESCANEO}
    url = f'/api/workspaces/{wid}/powerfactory/cambios-operador'
    r = web.get(url, params={'origen': 'P_VIEJO', 'destino': 'P_VIEJO'})
    assert r.status_code == 400 and 'mismo' in r.json()['detail']
    r = web.get(url, params={'origen': 'P_OTRO', 'destino': 'P_NUEVO'})
    assert r.status_code == 400 and 'no tiene escaneo guardado' in r.json()['detail']
    assert not web.app.state.jobs.list(wid)


# ------------------------------------------------------------------ W5: copias de prueba

def test_086_rf149_un_espacio_del_operador_no_borra_nada(web, monkeypatch):
    """086:RF-149 — un espacio que no es de pruebas no ofrece nada, y borrar da 403 sin abrir DIgSILENT."""
    wid, ws = _espacio(web)
    record_project_binding(ws, _vinculo('20261126-101010_CSG_TXT_PA217', 'EMPRESA'))
    llamado = []
    monkeypatch.setattr(services, 'guion_pf', lambda *a, **k: llamado.append(a) or (0, {}, None))
    lista = web.get(f'/api/workspaces/{wid}/pruebas/copias-pf').json()
    assert lista['de_prueba'] is False and lista['copias'] == [] and 'no es de pruebas' in lista['motivo']
    r = web.post(f'/api/workspaces/{wid}/pruebas/copias-pf/borrar',
                 json={'nombres': ['20261126-101010_CSG_TXT_PA217'], 'confirmar': True})
    assert r.status_code == 403 and not llamado and not web.app.state.jobs.list(wid)


def _de_prueba(c):
    from convertersmartgrid.aplicacion.sello_aceptacion import registrar_espacios

    wid, ws = _espacio(c)
    registrar_espacios([wid])
    return wid, ws


def test_086_rf147_solo_lo_que_importo_este_espacio_de_pruebas(web):
    """086:RF-147 — de un espacio de pruebas, solo sus importaciones con sello que ningún otro espacio aceptó después."""
    wid, ws = _de_prueba(web)
    _otro, ws_otro = _espacio(web)
    for nombre in ('20261126-101010_CSG_TXT_PA217', '20261126-111111_CSG_TXT_PA218', 'PISCO_A_MANO'):
        record_project_binding(ws, _vinculo(nombre, 'ACEPTACION'))
    # El operador aceptó después el mismo PA218 en su espacio: ya no es solo de las pruebas.
    record_project_binding(ws_otro, _vinculo('20261126-111111_CSG_TXT_PA218', 'EMPRESA', cuando=9.0))
    r = web.get(f'/api/workspaces/{wid}/pruebas/copias-pf').json()
    assert r['de_prueba'] is True
    assert [c['nombre'] for c in r['copias']] == ['20261126-101010_CSG_TXT_PA217']
    assert r['copias'][0]['carpeta'] == 'ACEPTACION'
    assert any('PA218' in e and 'otro espacio' in e for e in r['excluidos'])
    assert any('PISCO_A_MANO' in e for e in r['excluidos'])


def test_086_rf148_sin_confirmar_o_con_un_nombre_ajeno_no_se_encola(web, monkeypatch):
    """086:RF-148 — sin confirmar, o con un nombre que no está en la lista (aunque se parezca), 400 y nada encolado."""
    wid, ws = _de_prueba(web)
    record_project_binding(ws, _vinculo('20261126-101010_CSG_TXT_PA217', 'ACEPTACION'))
    url = f'/api/workspaces/{wid}/pruebas/copias-pf/borrar'
    r = web.post(url, json={'nombres': ['20261126-101010_CSG_TXT_PA217'], 'confirmar': False})
    assert r.status_code == 400 and 'Confirme' in r.json()['detail']
    r = web.post(url, json={'nombres': ['20261126-101010_CSG_TXT_PA217', '20261126-101010_CSG_TXT_PA21'],
                            'confirmar': True})
    assert r.status_code == 400 and 'PA21' in r.json()['detail'] and 'No se borra nada' in r.json()['detail']
    assert web.post(url, json={'nombres': [], 'confirmar': True}).status_code == 422
    assert not web.app.state.jobs.list(wid)


def _app_con_carpeta(nombres, carpeta='ACEPTACION'):
    app = fake_pf.App()
    destino = app.usuario.CreateObject('IntFolder', carpeta)
    sub = destino.CreateObject('IntFolder', 'sub')
    prjs = {n: fake_pf.nuevo_proyecto(app, destino, n) for n in nombres}
    prjs['sub/' + nombres[0]] = fake_pf.nuevo_proyecto(app, sub, nombres[0])     # mismo nombre en una subcarpeta
    fake_pf.nuevo_proyecto(app, app.usuario, nombres[0])                        # y fuera de la carpeta
    return app, destino, prjs


def test_086_rf150_el_guion_borra_solo_los_nombres_exactos_de_su_carpeta():
    """086:RF-150 — por su ruta exacta en la carpeta del plan; desactiva el activo; los demás y los de fuera, intactos."""
    rng = random.Random(150)
    nombres = [f'2026112{rng.randint(0, 9)}-1{i}0000_CSG_TXT_F{i}' for i in range(rng.randint(2, 4))]
    app, destino, prjs = _app_con_carpeta(nombres)
    prjs[nombres[0]].Activate()
    informe, codigo = borrar.ejecutar(app, {'folder': 'ACEPTACION', 'nombres': [nombres[0], nombres[0][:-1], 'NO_ESTA']})
    assert codigo == 0, informe
    assert informe['borrados'] == [nombres[0]] and informe['no_encontrados'] == [nombres[0][:-1], 'NO_ESTA']
    assert app.borrados == [prjs[nombres[0]]] and app.GetActiveProject() is None
    quedan = [p.loc_name for p in destino.GetContents('*.IntPrj')]
    assert sorted(quedan) == sorted(nombres[1:])
    assert [p.loc_name for p in app.usuario.GetContents('*.IntPrj')] == [nombres[0]], 'el de fuera no se toca'
    informe, codigo = borrar.ejecutar(app, {'folder': 'OTRA', 'nombres': [nombres[1]]})
    assert codigo == 0 and informe['no_encontrados'] == [nombres[1]] and len(app.borrados) == 1


def test_086_rf150_un_delete_que_no_borra_se_dice():
    """086:RF-150 — se relee la carpeta: si sigue, sale en ``siguen`` con código 2."""
    app, _destino, prjs = _app_con_carpeta(['20261126-101010_CSG_TXT_PA217'])
    prjs['20261126-101010_CSG_TXT_PA217'].Delete = lambda: 0                    # dice que sí y no borra
    informe, codigo = borrar.ejecutar(app, {'folder': 'ACEPTACION', 'nombres': ['20261126-101010_CSG_TXT_PA217']})
    assert codigo == 2 and informe['siguen'] == ['20261126-101010_CSG_TXT_PA217'] and not informe['borrados']


def test_086_rf151_lo_borrado_deja_de_estar_vinculado(web, monkeypatch):
    """086:RF-151 — el trabajo borra por el guion y quita el vínculo del espacio y del registro; el de otro, no."""
    wid, ws = _de_prueba(web)
    nombre = '20261126-101010_CSG_TXT_PA217'
    record_project_binding(ws, _vinculo(nombre, 'ACEPTACION'))
    ws.pf_projects = {'PA217': nombre}
    app, _destino, _prjs = _app_con_carpeta([nombre])
    planes = []

    def guion(_ws, _ctx, script, plan, **kw):
        planes.append((script, plan, kw))
        return 0, borrar.ejecutar(app, plan)[0], None

    monkeypatch.setattr(services, 'guion_pf', guion)
    job = web.post(f'/api/workspaces/{wid}/pruebas/copias-pf/borrar', json={'nombres': [nombre], 'confirmar': True})
    assert job.status_code == 202 and job.json()['kind'] == 'pf_borrar_copias'
    fin = esperar_trabajo(web, job.json())
    assert fin['status'] == 'done' and fin['result']['borrados'] == [nombre]
    assert planes == [('borrar_copias_prueba_pf.py', {'folder': 'ACEPTACION', 'nombres': [nombre]},
                       {'nombre': 'borrar_copias', 'cancelable': False})]
    assert nombre not in ws.pf_project_bindings and ws.pf_projects == {}
    assert vinculo_del_registro(ws, nombre) is None
    assert jobs.carril_de('pf_borrar_copias') == 'digsilent' and 'pf_borrar_copias' in jobs.USAN_DIGSILENT
    from convertersmartgrid.adaptadores.pf_arnes import GUIONES_SERVIBLES

    assert 'borrar_copias_prueba_pf.py' in GUIONES_SERVIBLES


# ------------------------------------------------------------------ W6: avisos antes de lanzar

def test_086_rf153_los_avisos_dicen_lo_que_falta(web, monkeypatch):
    """086:RF-153 — sin calibración, sin proyección aceptada, otra carpeta de empresa y DIgSILENT de otro trabajo."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import antes_de_lanzar

    wid, ws = _espacio(web)
    monkeypatch.setattr(services, 'destino_carpeta',
                        lambda _ws: SimpleNamespace(carpeta='EMPRESA_A', aviso=None, origen='perfil', empresa='A'))
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, p=None: 'EMPRESA_B' if p else 'EMPRESA_A')
    url = f'/api/workspaces/{wid}/antes-de-lanzar'
    r = web.get(url, params={'accion': 'con_proyecto', 'project': 'P1', 'feeders': ['F1']}).json()
    claves = [a['clave'] for a in r['avisos']]
    assert claves == ['otra_empresa', 'sin_calibracion', 'sin_proyeccion'], r
    assert not any(a['bloquea'] for a in r['avisos'])
    ws.calibraciones = {'P1': {'F1': {}}, 'P1@2025': {'F2': {}}}
    r = web.get(url, params={'accion': 'con_proyecto', 'project': 'P1', 'feeders': ['f1', 'F3']}).json()
    assert [a['texto'] for a in r['avisos'] if a['clave'] == 'sin_calibracion'] == ['Sin calibración en este espacio: F3.']
    monkeypatch.setattr(services, 'carpeta_de', lambda _ws, p=None: 'EMPRESA_A')
    r = web.get(url, params={'accion': 'calibrar', 'project': 'P1'}).json()
    assert r['avisos'] == []                       # calibrar no mira la calibración ni la proyección
    dueno = SimpleNamespace(title='Escalera · P9', workspace_id='otro')
    lista = antes_de_lanzar.avisos(ws, 'recalibrar', 'P1', [], dueno=dueno)
    assert lista[0]['clave'] == 'digsilent_ocupado' and 'de otro espacio' in lista[0]['texto']
    assert web.get(url, params={'accion': 'borrar_todo'}).status_code == 422


def test_086_rf153_la_proyeccion_aceptada_quita_su_aviso(web, monkeypatch):
    """086:RF-153 — con la proyección aceptada del proyecto, el aviso de la proyección no sale."""
    from convertersmartgrid.adaptadores import proyeccion_anual

    wid, ws = _espacio(web)
    ws.calibraciones = {'P1': {'F1': {}}}
    monkeypatch.setattr(proyeccion_anual, 'proyeccion_aceptada', lambda carpeta, p: {'modelo': 'M'})
    r = web.get(f'/api/workspaces/{wid}/antes-de-lanzar',
                params={'accion': 'con_proyecto', 'project': 'P1', 'feeders': ['F1']}).json()
    assert 'sin_proyeccion' not in [a['clave'] for a in r['avisos']]


def test_086_rf154_un_aviso_no_impide_lanzar(web, monkeypatch):
    """086:RF-154 — con avisos, la recalibración se encola igual: el aviso informa, no bloquea."""
    wid, ws = _espacio(web)
    monkeypatch.setattr(jobs.JobContext, 'run_process', lambda self, cmd, **kw: 0)
    libros = web.app.state.store.root.parent / 'libros'
    (libros / '2.-cabecera').mkdir(parents=True)
    ws.demanda = {'cabecera': {'path': str(libros / '2.-cabecera')}}
    avisos = web.get(f'/api/workspaces/{wid}/antes-de-lanzar',
                     params={'accion': 'recalibrar', 'project': '20261028_CSG_SISTEMA_CHINCHA'}).json()['avisos']
    r = web.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                 json={'project': '20261028_CSG_SISTEMA_CHINCHA', 'periodo': '2026'})
    assert r.status_code == 202, (avisos, r.text)


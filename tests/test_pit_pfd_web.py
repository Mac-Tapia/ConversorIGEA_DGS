"""Spec 107, RF-161 a RF-183 — el flujo del .pfd del PIT desde la web (rutas ``/api/pit/pfd``).

La app de la prueba registra solo el router del PIT. La cola ejecuta el trabajo al momento y DIgSILENT es un doble que
responde como ``tools/pit_pf.py``: la relectura de la carpeta, la lectura del modelo sobre una copia y la construcción
con su relectura (el diagnóstico sintético de ``datos_pit_pfd``)."""
from __future__ import annotations

import hashlib
import threading
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

import datos_pit_pfd as D
from convertersmartgrid.aplicacion import fuentes_empresa
from convertersmartgrid.presentacion.web.jobs import carril_de
from convertersmartgrid.presentacion.web.rutas_pit import crear_router

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'


class _Ctx:
    def __init__(self):
        self.cancel, self.avance = threading.Event(), []

    def progress(self, i, n, texto=''):
        self.avance.append((i, n, texto))


class _Cola:
    def __init__(self):
        self.trabajos = []

    def submit(self, ws, kind, title, fn, *, lane=None, digsilent=None):
        ctx = _Ctx()
        self.trabajos.append({'kind': kind, 'lane': lane or carril_de(kind), 'digsilent': bool(digsilent),
                              'resultado': fn(ctx), 'ctx': ctx})
        return type('Job', (), {'id': f'j{len(self.trabajos)}'})()


class _DIgSILENT:
    """El doble del guion: guarda cada plan y responde con la forma de su informe."""

    def __init__(self, huella: str = 'b' * 64):
        self.planes, self.huella = [], huella

    def __call__(self, wid, ctx, plan, nombre):
        self.planes.append((nombre, plan))
        if plan.get('listar_carpeta'):
            return 0, {'modelos': [{'proyecto': 'Vigente', 'marca': {'sha256': self.huella, 'fichero': 'v.pfd'}},
                                   {'proyecto': 'Anterior', 'marca': None}], 'copias': []}
        if plan.get('leer_modelo'):
            return 0, {'copia': {'copia': plan['project']}, 'diagnostico': D.diagnostico()}
        return 0, {'estructura': {'diagnostico': D.diagnostico(), 'sin_carga': {}}}


def _cliente(tmp_path, *, perfil=None, digsilent=None):
    cola = _Cola()
    app = FastAPI()
    perfil = {'pit': {'carpeta_digsilent': 'PIT-X'}} if perfil is None else perfil
    app.include_router(crear_router(cola, lambda ws: tmp_path / ws, lambda: perfil, NORMATIVA,
                                    digsilent=digsilent))
    return TestClient(app), cola


def _subir(cliente, nombre='modelo.pfd', contenido=b'PFD sintetico', periodo='2021-2025'):
    return cliente.post('/api/pit/pfd', data={'workspace_id': 'ws1', 'periodo': periodo, 'area': 'AD99'},
                        files={'file': (nombre, contenido, 'application/octet-stream')})


def test_107_rf161_la_web_sube_el_pfd_y_guarda_su_huella(tmp_path):
    """107:RF-161 — el .pfd subido queda registrado con la huella de sus bytes y el periodo declarado."""
    cliente, _ = _cliente(tmp_path)
    r = _subir(cliente)
    assert r.status_code == 200, r.text
    assert r.json()['huella'].startswith(hashlib.sha256(b'PFD sintetico').hexdigest()[:16])
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert [(x['periodo'], x['area'], x['vigente']) for x in estado['registrados']] == [('2021-2025', 'AD99', True)]
    assert estado['carpeta'] == 'PIT-X' and estado['falta_carpeta'] is None


def test_107_rf161_la_web_reemplaza_el_del_mismo_periodo_y_conserva_otros(tmp_path):
    """107:RF-161 — dos periodos declarados: el segundo del mismo periodo reemplaza al primero."""
    cliente, _ = _cliente(tmp_path)
    a = _subir(cliente, 'a.pfd', b'uno').json()
    b = _subir(cliente, 'b.pfd', b'dos').json()
    c = _subir(cliente, 'c.pfd', b'tres', periodo='2017-2021').json()
    assert b['reemplaza'] == a['id'] and c['reemplaza'] is None
    vigentes = {(x['periodo'], x['nombre']) for x in cliente.get(
        '/api/pit/pfd', params={'workspace_id': 'ws1'}).json()['registrados'] if x['vigente']}
    assert vigentes == {('2021-2025', 'b.pfd'), ('2017-2021', 'c.pfd')}


def test_107_rf162_la_web_rechaza_lo_que_no_es_un_pfd(tmp_path):
    """107:RF-162 — un fichero que no es .pfd o sin periodo válido: 422, sin registrar nada."""
    cliente, _ = _cliente(tmp_path)
    assert _subir(cliente, 'modelo.xlsx').status_code == 422
    assert _subir(cliente, periodo='2021').status_code == 422
    assert cliente.post('/api/pit/pfd', data={'workspace_id': 'ws1', 'periodo': '2021-2025',
                                              'area': 'AD99'}).status_code == 422
    assert cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()['registrados'] == []


def test_107_rf164_sin_la_carpeta_del_perfil_la_web_la_pide(tmp_path):
    """107:RF-164 — sin ``pit.carpeta_digsilent`` en el perfil, el estado lo dice y la relectura no se encola."""
    cliente, cola = _cliente(tmp_path, perfil={}, digsilent=_DIgSILENT())
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['carpeta'] is None and 'carpeta_digsilent' in estado['falta_carpeta']
    assert cliente.post('/api/pit/pfd/releer', json={'workspace_id': 'ws1'}).status_code == 422
    assert cola.trabajos == []


def test_107_rf173_rf174_los_ya_cargados_se_eligen_sin_reimportar(tmp_path):
    """107:RF-173, RF-174 — la relectura ofrece los .pfd ya importados con su huella y su periodo (el del registro
    con la misma huella); elegir uno no lanza ninguna importación ni ningún trabajo de DIgSILENT."""
    pf = _DIgSILENT(huella=hashlib.sha256(b'PFD sintetico').hexdigest())
    cliente, cola = _cliente(tmp_path, digsilent=pf)
    _subir(cliente)
    assert cliente.post('/api/pit/pfd/releer', json={'workspace_id': 'ws1'}).json() == {'job': 'j1'}
    assert cola.trabajos[0]['digsilent'] and pf.planes[0][1] == {'listar_carpeta': True, 'folder': 'PIT-X'}
    cargados = {c['proyecto']: c for c in cliente.get('/api/pit/pfd',
                                                       params={'workspace_id': 'ws1'}).json()['ya_cargados']}
    assert cargados['Vigente']['registrado'] and cargados['Vigente']['periodo'] == '2021-2025'
    assert not cargados['Anterior']['registrado'] and cargados['Anterior']['periodo'] == ''
    r = cliente.post('/api/pit/pfd/elegir', json={'workspace_id': 'ws1', 'rol': 'base', 'proyecto': 'Anterior',
                                                  'periodo': '2017-2021', 'area': 'AD99'})
    assert r.status_code == 200 and r.json()['origen'] == 'ya cargado'
    assert len(pf.planes) == 1 and len(cola.trabajos) == 1
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['base']['periodo'] == '2017-2021'
    assert next(c for c in estado['ya_cargados'] if c['proyecto'] == 'Anterior')['periodo'] == '2017-2021'
    assert cliente.post('/api/pit/pfd/elegir', json={'workspace_id': 'ws1', 'rol': 'base', 'proyecto': 'Otro',
                                                     'periodo': '2017-2021', 'area': 'AD99'}).status_code == 422


def test_107_rf176_el_f100_del_espacio_con_su_periodo_y_el_aviso_que_no_bloquea(tmp_path):
    """107:RF-176 — el F-100 ya cargado en el espacio con el periodo leído del libro; si no casa con el del .pfd de
    referencia, el aviso con su cita, sin bloquear."""
    pf = _DIgSILENT()
    cliente, _ = _cliente(tmp_path, digsilent=pf)
    raiz = tmp_path / 'ws1'
    fuentes_empresa.registrar(raiz, 'pit', D.libro_f100(tmp_path / 'F-100.xlsx', periodo='2025 - 2029'),
                              nombre='F-100.xlsx', periodo='2025-2029')
    cliente.post('/api/pit/pfd/releer', json={'workspace_id': 'ws1'})
    cliente.post('/api/pit/pfd/elegir', json={'workspace_id': 'ws1', 'rol': 'referencia', 'proyecto': 'Vigente',
                                              'periodo': '2021-2025', 'area': 'AD99'})
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['f100']['periodo'] == '2025-2029' and 'ruta' not in estado['f100']
    aviso = estado['aviso_periodo']
    assert aviso and aviso['bloquea'] is False and aviso['cita'] and '2025-2029' in aviso['aviso']


def test_107_rf183_analizar_y_construir_en_cola_con_sus_descargas(tmp_path):
    """107:RF-177, RF-181 a RF-183 — el análisis del ya cargado se lee sobre una copia que se borra; la construcción,
    sobre una copia del base que se queda; los dos con su resumen, sus descargas y la comparación."""
    pf = _DIgSILENT()
    cliente, cola = _cliente(tmp_path, digsilent=pf)
    raiz = tmp_path / 'ws1'
    assert cliente.post('/api/pit/pfd/analizar', json={'workspace_id': 'ws1'}).status_code == 422   # sin F-100
    fuentes_empresa.registrar(raiz, 'pit', D.libro_f100(tmp_path / 'F-100.xlsx'), nombre='F-100.xlsx',
                              periodo='2025-2029')
    cliente.post('/api/pit/pfd/releer', json={'workspace_id': 'ws1'})
    for rol, proyecto, periodo in (('referencia', 'Vigente', '2025-2029'), ('base', 'Anterior', '2021-2025')):
        cliente.post('/api/pit/pfd/elegir', json={'workspace_id': 'ws1', 'rol': rol, 'proyecto': proyecto,
                                                  'periodo': periodo, 'area': 'AD99'})
    assert cliente.post('/api/pit/pfd/analizar', json={'workspace_id': 'ws1'}).status_code == 200
    analisis = cola.trabajos[-1]['resultado']
    assert analisis['resumen']['grupos'] == {'carga': 2, 'reparto': 1, 'otro_valor': 1, 'fuera': 1, 'sin_carga': 1}
    assert set(analisis['descargas']) == {'json', 'xlsx'}
    leer = pf.planes[-1][1]
    assert leer['copiar_de'] == 'Vigente' and leer['borrar_copia'] is True and leer['leer_modelo']
    # 107:RF-242: sobre el anterior hace falta su propio F-100, que dice qué carga lleva cada barra.
    assert cliente.post('/api/pit/pfd/analizar', json={'workspace_id': 'ws1', 'rol': 'base'}).status_code == 422
    fuentes_empresa.registrar(raiz, 'f100_anterior', D.libro_f100(tmp_path / 'F-100-ant.xlsx'),
                              nombre='F-100-ant.xlsx', periodo='2021-2025')
    assert cliente.post('/api/pit/pfd/analizar', json={'workspace_id': 'ws1', 'rol': 'base'}).status_code == 200
    assert cola.trabajos[-1]['resultado']['barras'] == 3
    assert cliente.post('/api/pit/pfd/construir', json={'workspace_id': 'ws1', 'exportar': False}).status_code == 200
    construido = cola.trabajos[-1]['resultado']
    assert construido['misma'] is True and construido['copia'] == 'Anterior_csg'
    copia, plan = pf.planes[-2][1], pf.planes[-1][1]
    assert copia['copiar_de'] == 'Anterior' and copia['borrar_copia'] is False
    assert plan['project'] == 'Anterior_csg' and plan['folder'] == 'PIT-X' and plan['estructura']['casos']
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['construccion']['misma'] is True and {'json', 'xlsx'} <= set(estado['descargas'])
    assert {p['id']: p['estado'] for p in estado['pasos']}.get('diagnostico') == 'hecho'

def test_107_rf204_sin_el_f121_el_diagnostico_espera_y_lo_dice(tmp_path):
    """107:RF-204 — un F-100 sin el F-121 (solo sus entradas): el estado lo dice, el paso del diagnóstico «espera» con
    el motivo, y el análisis y la construcción responden 422 sin encolar nada en DIgSILENT. Con el F-121, el paso de la
    demanda está hecho y el análisis se encola."""
    import openpyxl

    pf = _DIgSILENT()
    cliente, cola = _cliente(tmp_path, digsilent=pf)
    raiz = tmp_path / 'ws1'
    wb = openpyxl.Workbook()
    wb.active.title = 'F-110'
    wb.active.append(['PLAN DE INVERSIONES 2025 - 2029'])
    sin = tmp_path / 'F-100 sin F-121.xlsx'
    wb.save(sin)
    fuentes_empresa.registrar(raiz, 'pit', sin, nombre='F-100.xlsx', periodo='2025-2029')
    cliente.post('/api/pit/pfd/releer', json={'workspace_id': 'ws1'})
    cliente.post('/api/pit/pfd/elegir', json={'workspace_id': 'ws1', 'rol': 'referencia', 'proyecto': 'Vigente',
                                              'periodo': '2025-2029', 'area': 'AD99'})
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['f121']['listo'] is False and 'F-121' in estado['f121']['motivo']
    diag = next(p for p in estado['pasos'] if p['id'] == 'diagnostico')
    assert diag['estado'] == 'espera' and 'F-121' in diag['motivo']
    antes = len(cola.trabajos)
    for ruta in ('/api/pit/pfd/analizar', '/api/pit/pfd/construir'):
        r = cliente.post(ruta, json={'workspace_id': 'ws1', 'exportar': False})
        assert r.status_code == 422 and 'F-121' in r.json()['detail'], ruta
    assert len(cola.trabajos) == antes
    fuentes_empresa.registrar(raiz, 'pit', D.libro_f100(tmp_path / 'F-100.xlsx'), nombre='F-100.xlsx',
                              periodo='2025-2029')
    estado = cliente.get('/api/pit/pfd', params={'workspace_id': 'ws1'}).json()
    assert estado['f121']['listo'] is True and estado['f121']['barras'] > 0
    assert {p['id']: p['estado'] for p in estado['pasos']}['diagnostico'] == 'listo'
    assert cliente.post('/api/pit/pfd/analizar', json={'workspace_id': 'ws1'}).status_code == 200

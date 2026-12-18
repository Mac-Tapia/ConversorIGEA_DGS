"""Spec 028: escaneo del alimentador antes de recalibrar, reglas y guion con ``fake_pf``."""
from __future__ import annotations

import random
import string

import fake_pf
import pytest
from apoyo import cargar_herramienta

from convertersmartgrid.aplicacion import escaneo as esc
from convertersmartgrid.adaptadores.validate import tramos_del_dgs

SEMILLA = random.randrange(1 << 30)


def _nombre(rnd: random.Random) -> str:
    return ''.join(rnd.choice(string.ascii_uppercase + string.digits) for _ in range(rnd.randint(3, 9)))


def test_reglas_origen_por_los_prefijos_del_conversor():
    """028:RF-3 / 028:RF-4 / 028:RF-5 / 028:RF-7 — lo propio por sus prefijos; cualquier otro
    nombre, sorteado, es del operador."""
    rnd = random.Random(SEMILLA)
    for prefijo, _que in esc.PREFIJOS_PROPIOS:
        assert esc.origen_de(prefijo + _nombre(rnd))['origen'] == 'conversor'
        assert esc.origen_de(_nombre(rnd).lower(), prefijo + 'x')['origen'] == 'conversor'
    for _ in range(50):
        n = _nombre(rnd).lower()
        assert esc.origen_de(n, None)['origen'] == 'operador', (SEMILLA, n)


def test_reglas_barra_de_la_central_y_resumen():
    """028:RF-11 / 028:RF-12 — la barra del generador del operador antes que la del conversor;
    con dos barras del mismo origen no se elige."""
    g = lambda barra, origen, servicio=True: {'barra': barra, 'origen': origen, 'en_servicio': servicio}
    escaneo = {'alimentadores': {
        'A': {'generadores': [g('B9', 'conversor'), g('B4', 'operador')], 'bancos': [
            {'banco': 'BC_CAL_A_1', 'origen': 'conversor'}, {'banco': 'X', 'origen': 'operador'}]},
        'B': {'generadores': [g('B1', 'conversor')]},
        'C': {'generadores': [g('B1', 'operador'), g('B2', 'operador')]},
        'D': {'generadores': [g('B1', 'operador', servicio=False)]}}}
    assert esc.nodo_de_central(escaneo, 'A') == 'B4'
    assert esc.nodo_de_central(escaneo, 'B') == 'B1'
    assert esc.nodo_de_central(escaneo, 'C') is None
    assert esc.nodo_de_central(escaneo, 'D') is None
    assert esc.nodo_de_central(None, 'A') is None
    r = esc.resumen(escaneo)['A']
    assert r == {'generadores': 2, 'generadores_del_operador': 1, 'bancos': 2,
                 'bancos_del_operador': 1, 'bancos_de_calibracion': 1, 'cargas_cambiadas': 0,
                 'tramos_nuevos': 0, 'tramos_nuevos_del_conversor': 0, 'tramos_cambiados': 0, 'reguladores': 0}


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('escanear_alimentador_pf.py', 'escanear_guion', tools_en_path=True)


def _con(app, alim: str, clase: str, nombre: str, barra: str):
    """Un objeto del operador conectado a ``barra`` del alimentador ``alim``."""
    red = app.proyecto.GetContents('*.ElmNet', 1)[0]
    elm = next(f for f in app.proyecto.GetContents('*.ElmFeeder', 1) if f.loc_name == alim)
    term = next(b for b in elm.GetObjs('ElmTerm') if b.loc_name == barra)
    obj = red.CreateObject(clase, nombre)
    cub = term.CreateObject('StaCubic', f'Cub_{nombre}')
    cub.obj_id, cub.obj_bus = obj, 0
    obj.bus1 = cub
    elm._objs.append(obj)
    return obj


def test_guion_lee_generadores_bancos_y_alimentador_que_falta(guion):
    """028:RF-1 / 028:RF-2 / 028:RF-4 / 028:RF-6 / 028:RF-8 — generador y banco del operador y
    de la calibración con su barra; un alimentador que no está se dice y los demás siguen; no
    escribe nada."""
    rnd = random.Random(SEMILLA)
    feeders = tuple(f'F{i}' for i in range(1, rnd.randint(2, 5)))
    app = fake_pf.proyecto(alimentadores=feeders, cargas_por_alim=4, bt=True, flujo=True)
    gen = _con(app, 'F1', 'ElmGenstat', 'GEN_OPERADOR', 'F1_B3')
    gen.pgini, gen.qgini, gen.outserv = 2.5, -0.3, 0
    for nombre in ('BC_CAL_F1_1', 'BANCO_OPERADOR'):
        b = _con(app, 'F1', 'ElmShnt', nombre, 'F1_B2')
        b.qcapn, b.ncapa, b.ncapx, b.outserv = 0.3, 1, 1, 0
    antes = len(app.creados)
    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': [*feeders, 'NO_ESTA']})
    assert rc == 0, informe
    assert 'no está' in informe['alimentadores']['NO_ESTA']['error']
    f1 = informe['alimentadores']['F1']
    [g] = f1['generadores']
    assert (g['generador'], g['barra'], g['origen']) == ('GEN_OPERADOR', 'F1_B3', 'operador')
    assert g['p_kw'] == pytest.approx(2500.0) and g['en_servicio']
    assert {b['banco']: b['origen'] for b in f1['bancos']} == {'BC_CAL_F1_1': 'conversor',
                                                            'BANCO_OPERADOR': 'operador'}
    assert f1['cargas_cambiadas'] == []
    assert all(not informe['alimentadores'][f].get('error') for f in feeders)
    assert len(app.creados) == antes, 'el escaneo no crea nada (RF-1)'
    assert esc.nodo_de_central(informe, 'F1') == 'F1_B3'


def test_ruta_de_la_web_guarda_el_escaneo_y_la_central_toma_su_barra(tmp_path, monkeypatch):
    """028:RF-9 / 028:RF-10 / 028:RF-12 — la ruta encola el escaneo en el carril de DIgSILENT,
    lo guarda en el espacio y la central declarada sin barra toma la del generador."""
    from apoyo import esperar_trabajo
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    informe = {'project': 'P', 'caso': 'Sin proyecto', 'avisos': [], 'variaciones': [],
               'alimentadores': {'A1': {'generadores': [{'generador': 'G', 'barra': 'N7', 'en_servicio': True,
                                                         'origen': 'operador'}],
                                        'bancos': [], 'cargas_cambiadas': []}}}
    pedidos = []
    monkeypatch.setattr(services, '_guion_pf', lambda ws, ctx, script, plan, **kw: (
        pedidos.append((script, plan)) or (0, dict(informe), tmp_path / 'r.json')))
    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'carpeta')
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        assert c.post(f'/api/workspaces/{wid}/powerfactory/escanear', json={'project': 'P', 'feeders': []}).status_code == 422
        job = c.post(f'/api/workspaces/{wid}/powerfactory/escanear', json={'project': 'P', 'feeders': ['A1']}).json()
        assert job['usa_digsilent']
        estado = esperar_trabajo(c, job)
        assert estado['status'] == 'done', estado
        assert estado['result']['resumen']['A1']['generadores_del_operador'] == 1
        assert c.get(f'/api/workspaces/{wid}/powerfactory/escaneo').json()['escaneo']['P']['caso'] == 'Sin proyecto'
        ws = c.app.state.store.get(wid)
    [(script, plan)] = pedidos
    assert script == 'escanear_alimentador_pf.py' and plan['feeders'] == ['A1']
    monkeypatch.setattr(services, 'demanda_central', lambda *a, **k: {'error': None, 'fecha': 'x'})
    avisos: list[str] = []
    central = services._central_del_plan(ws, 'J', 'A1', 'M', {'generacion': 'G1', 'llegada': 'G2',
                                                              'salida': 'G3', 'nodo': ''}, avisos, '')
    assert central['nodo'] == 'N7' and any('la de su generador en el escaneo' in x for x in avisos)


def test_guion_lista_lo_conectado_en_la_barra_de_cabecera(guion):
    """028:RF-29 — generador y banco en la barra de cabecera, aparte de los del alimentador."""
    rnd = random.Random(SEMILLA)
    feeders = tuple(f'F{i}' for i in range(1, rnd.randint(2, 4)))
    app = fake_pf.proyecto(alimentadores=feeders, cargas_por_alim=4, bt=True, flujo=True)
    red = app.proyecto.GetContents('*.ElmNet', 1)[0]
    elm = next(f for f in app.proyecto.GetContents('*.ElmFeeder', 1) if f.loc_name == 'F1')
    barra = elm.obj_id.cterm
    nombre_g, nombre_b = f'CT_{_nombre(rnd)}', f'BANCO_{_nombre(rnd)}'
    for clase, nombre in (('ElmGenstat', nombre_g), ('ElmShnt', nombre_b)):
        obj = red.CreateObject(clase, nombre)
        cub = barra.CreateObject('StaCubic', f'Cub_{nombre}')
        cub.obj_id, cub.obj_bus = obj, 0
        obj.bus1 = cub
        obj.outserv = 0
        if clase == 'ElmShnt':
            obj.qcapn, obj.ncapa = 0.3, 2
        else:
            obj.pgini, obj.qgini = 1.5, 0.1
    antes = len(app.creados)
    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': list(feeders)})
    assert rc == 0, informe
    f1 = informe['alimentadores']['F1']
    [g] = f1['generadores_en_barra']
    assert (g['generador'], g['barra'], g['en_servicio']) == (nombre_g, barra.loc_name, True), SEMILLA
    assert g['p_kw'] == pytest.approx(1500.0)
    [b] = f1['bancos_en_barra']
    assert (b['banco'], b['barra']) == (nombre_b, barra.loc_name) and b['q_nominal_kvar'] == pytest.approx(600.0)
    assert not f1['generadores'], 'lo de la barra no es del alimentador: no parte en zonas'
    assert len(app.creados) == antes


def test_front_selector_y_lo_detectado_con_el_escaneo_guardado():
    """028:RF-27 / 028:RF-30 / 028:RF-31 — el operador elige entre los tres análisis, y el escaneo
    automático de la recalibración también activa la selección."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    demanda = (raiz / 'features' / 'powerfactory' / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    # 086:RF-126 (T113): las opciones del ámbito, con su variante no coincidente, están en ambitoMaxima.ts.
    ambito = (raiz / 'features' / 'powerfactory' / 'ambitoMaxima.ts').read_text(encoding='utf-8')
    assert 'setPorBarra' not in demanda and 'type="checkbox" checked={porBarra}' not in demanda
    assert 'OPCIONES_AMBITO.map' in demanda
    for valor in ('alimentadores', 'set', 'sistema'):
        assert f"{{ valor: '{valor}'," in ambito
    assert "sistema_60kv: tipoAnalisis === 'sistema'" in demanda and 'alimentadores > 3' in ambito
    assert 'api.pfEscaneoGuardado(ws.id)' in demanda and 'function DetectadoEnElEscaneo' in demanda
    assert 'coincidente: !porBarra' in demanda


def test_front_con_el_boton_y_la_tabla():
    """028:RF-9 / 028:RF-10 / 028:RF-11 — el botón llama a la ruta, la tabla muestra lo hallado
    y un generador declara la central con su barra."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    demanda = (raiz / 'features' / 'powerfactory' / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    api = (raiz / 'api' / 'client.ts').read_text(encoding='utf-8')
    assert 'Escanear en DIgSILENT</button>' in demanda and 'api.pfEscanear(ws.id, project, feeders' in demanda
    assert '/powerfactory/escanear' in api
    assert 'function EscaneoTabla' in demanda and 'Generadores (centrales)' in demanda
    assert "n[f] = { ...CENTRAL_VACIA, nodo: elegidas[0] }" in demanda


@pytest.fixture(scope='module')
def ajuste():
    return cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_escaneo_guion', tools_en_path=True)


def test_la_central_es_el_generador_del_operador(ajuste):
    """028:RF-13 — con un generador del operador en la barra de la central no se crea otro:
    lleva la P y Q medidas en el instante y el informe lo dice."""
    from test_ajuste_central_guion import _app, _plan

    app = _app()
    gen = _con(app, 'F1', 'ElmGenstat', 'CT_A_MANO', 'F1_B3')
    gen.pgini, gen.qgini, gen.outserv = 0.1, 0.0, 0
    informe, rc = ajuste.ejecutar(app, _plan())
    assert rc == 0, informe
    assert not [o for o in app.creados if o._clase == 'ElmGenstat' and o.loc_name.startswith('Central_')]
    c = informe['central']
    assert c['del_operador'] and c['generador'] == 'CT_A_MANO' and not c['creado']
    assert (gen.pgini, gen.qgini) == (pytest.approx(0.6), pytest.approx(-0.04))
    assert 'que puso el operador en' in c['aviso'] and 'no se crea otro' in c['aviso']



def test_tramos_nuevos_frente_al_dgs(guion, tmp_path):
    """028:RF-17 — un tramo que no venía en el DGS aceptado sale como nuevo con sus barras."""
    dgs = tmp_path / 'red.dgs'
    dgs.write_text('$$General;ID(a:40);Descr(a:40);Val(a:40)\n  1;Version;6.0\n'
                   '$$ElmLne;FID(a:40);OP(a:1);loc_name(a:40);fold_id(p)\n'
                   '  10;C;F1_L1;4\n  11;C;F1_L2;4\n  12;C;F1_L3;4\n$$ElmTerm;FID(a:40);OP(a:1);loc_name(a:40)\n'
                   '  20;C;F1_L4;4\n', encoding='cp1252')
    assert tramos_del_dgs(dgs) == {'F1_L1', 'F1_L2', 'F1_L3'}
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=4, bt=True, flujo=True)
    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1'], 'tramos_dgs': sorted(tramos_del_dgs(dgs))})
    assert rc == 0
    [nuevo] = informe['alimentadores']['F1']['tramos_nuevos']
    assert nuevo['tramo'] == 'F1_L4' and nuevo['desde'] == 'F1_B3' and nuevo['hasta'] == 'F1_B4'
    assert esc.resumen(informe)['F1']['tramos_nuevos'] == 1


def test_tramos_cambiados_a_mano_en_una_variacion_del_operador(guion):
    """028:RF-26 — un tramo del DGS aceptado que graba una variación del operador sale como
    cambiado a mano, con su variación y su longitud de ahora; el de una variación del
    conversor («Fichas_») no. Usuario, 2026-10-28: «todas esas modificaciones manuales debe
    reconocerlas al momento de recalibrar»."""
    rnd = random.Random(SEMILLA)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=4, bt=True, flujo=True)
    lineas = {ln.loc_name: ln for ln in app.proyecto.GetContents('*.ElmLne', 1)}
    suyo, del_conversor = rnd.sample(sorted(n for n in lineas if n.startswith('F1_L')), 2)
    nombre = f'Terna_{_nombre(rnd)}'
    var = app.carpetas['scheme'].CreateObject('IntScheme', nombre)
    var.NewStage('Etapa', 1_760_000_000, 1)
    km = round(rnd.uniform(0.1, 3.0), 3)
    lineas[suyo].dline = km
    fichas = app.carpetas['scheme'].CreateObject('IntScheme', 'Fichas_P')
    fichas.NewStage('Etapa', 1_760_000_100, 1)
    lineas[del_conversor].dline = 9.0

    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1'],
                                       'tramos_dgs': sorted(lineas)})

    assert rc == 0, informe
    [fila] = informe['alimentadores']['F1']['tramos_cambiados']
    assert fila['tramo'] == suyo and fila['variacion'] == nombre and fila['km'] == pytest.approx(km)
    assert esc.resumen(informe)['F1']['tramos_cambiados'] == 1


def test_recalibrar_sin_bloqueos(tmp_path, monkeypatch):
    """028:RF-16 / 028:RF-19 / 028:RF-20 — la calibración escanea antes sin que se pida y, si el
    escaneo falla, calibra igual; una central sin barra ni generador no detiene el plan."""
    from threading import Event
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    ws = SimpleNamespace(escaneo={}, pf_project_bindings={}, root=tmp_path, calibraciones={})
    avisos: list[str] = []
    monkeypatch.setattr(services, 'demanda_central', lambda *a, **k: {'error': None})
    assert services._central_del_plan(ws, 'J', 'A1', 'M', {'generacion': 'G', 'llegada': 'L', 'salida': 'S',
                                                           'nodo': ''}, avisos, '') is None
    assert any('se calibra sin ella' in a for a in avisos)
    logs = []
    ctx = SimpleNamespace(log=logs.append, cancel=Event())
    monkeypatch.setattr(services, 'escanear_alimentadores',
                        lambda *a, **k: (_ for _ in ()).throw(services.UserError('DIgSILENT ocupado')))
    assert services._escanear_sin_bloquear(ws, ctx, 'P', ['A1'], None) is None
    assert any('se calibra igual' in x for x in logs)
    assert services._tramos_del_dgs_aceptado(ws, 'P') == set()


def test_generador_del_operador_sin_central(ajuste):
    """028:RF-18 — sin central declarada, el generador del operador se queda en la red y el
    informe lo dice; no se crea ninguno."""
    from test_ajuste_central_guion import _app, _plan

    app = _app()
    gen = _con(app, 'F1', 'ElmGenstat', 'GD_A_MANO', 'F1_B3')
    gen.pgini, gen.qgini, gen.outserv = 0.2, 0.0, 0
    plan = _plan()
    plan.pop('central')
    informe, _rc = ajuste.ejecutar(app, plan)
    assert informe['generadores_del_operador'] == [{'generador': 'GD_A_MANO', 'p_kw': 200.0}]
    assert any('la cabecera medida es la demanda menos su generación' in a for a in informe['avisos'])
    assert not [o for o in app.creados if o._clase == 'ElmGenstat' and o.loc_name.startswith('Central_')]


def test_boton_recalibrar_y_su_ruta(tmp_path, monkeypatch):
    """028:RF-21 / 028:RF-22 / 028:RF-23 / 028:RF-24 — la ruta saca el sistema del proyecto y la carpeta de
    los libros, corre ``sistema_web.py`` sin reconvertir en el carril de la recalibración y rechaza un
    proyecto que no es de un sistema; el front tiene su botón aparte."""
    from pathlib import Path

    from apoyo import esperar_trabajo
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import jobs, services
    from convertersmartgrid.presentacion.web.app import create_app

    ordenes = []
    monkeypatch.setattr(jobs.JobContext, 'run_process', lambda self, cmd, **kw: ordenes.append(cmd) or 0)
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    libros = tmp_path / 'referencia'
    (libros / '1.-medidores').mkdir(parents=True)
    (libros / '2.-cabecera').mkdir()
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        ws = c.app.state.store.get(wid)
        ws.demanda = {'medidores': {'path': str(libros / '1.-medidores' / 'm.xlsx')},
                      'cabecera': {'path': str(libros / '2.-cabecera')}}
        d = c.get(f'/api/workspaces/{wid}/demanda/recalibrar', params={'project': '20261028_CSG_SISTEMA_CHINCHA'}).json()
        assert d == {'zonal': 'Chincha', 'demanda_dir': str(libros)}
        assert c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                      json={'project': 'P_CA191', 'periodo': '2026-07'}).status_code == 400
        assert c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                      json={'project': 'X_SISTEMA_CHINCHA', 'periodo': 'julio'}).status_code == 422
        job = c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                     json={'project': '20261028_CSG_SISTEMA_CHINCHA', 'periodo': '2026-07'}).json()
        assert job['lane'] == 'recalibracion'  # 002:RF-40: su carril; sus pasos van en los de cada módulo
        fin = esperar_trabajo(c, job)
        assert fin['status'] == 'done' and fin['result']['texto'] == 'recalibrado y válido'
        # 028:RF-24: el proyecto de dos alimentadores unidos, por su grupo y sin barra.
        ws.pf_projects = {'IN191_TA295': '20261028_CSG_IN191_TA295', 'CA191': '20261028_CSG_CA191'}
        ws.groups = {'IN191_TA295': {'tipo': 'unida', 'feeders': ['IN191', 'TA295']}}
        d = c.get(f'/api/workspaces/{wid}/demanda/recalibrar', params={'project': '20261028_CSG_IN191_TA295'}).json()
        assert d['grupo'] == 'IN191_TA295' and d['alimentadores'] == ['IN191', 'TA295'] and d['zonal'] == ''
        assert c.get(f'/api/workspaces/{wid}/demanda/recalibrar',
                     params={'project': '20261028_CSG_CA191'}).json()['alimentadores'] == ['CA191']
        fin = esperar_trabajo(c, c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                                        json={'project': '20261028_CSG_IN191_TA295', 'periodo': '2026-07'}).json())
        assert fin['status'] == 'done'
    cmd, cmd2 = ordenes
    assert Path(cmd[1]).name == 'sistema_web.py' and '--reconvertir' not in cmd
    assert cmd[cmd.index('--zonal') + 1] == 'Chincha' and cmd[cmd.index('--periodo') + 1] == '2026-07'
    assert '--zonal' not in cmd2 and cmd2[cmd2.index('--red') + 1:cmd2.index('--grupo')] == ['IN191', 'TA295']
    assert cmd2[cmd2.index('--grupo') + 1] == 'IN191_TA295'
    # 039:RF-1: sin elegir, las fijas coincidentes con la cabecera.
    assert cmd[cmd.index('--criterio-fijas') + 1] == 'coincidente'
    demanda = (Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'features' / 'powerfactory' / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    assert 'Recalibrar «Sin proyecto»' in demanda and 'api.recalibrar(ws.id' in demanda


def test_recalibrar_solo_unos_alimentadores_del_sistema(tmp_path, monkeypatch):
    """028:RF-40 / 028:RF-41 / 028:RF-42 / 039:RF-8 — en un sistema se eligen los que se recalibran (Pisco, 2026-11-05: AL299 y
    PA297); van a ``--alimentadores`` con el instante del sistema (``--zonal``), y uno ajeno se rechaza antes de empezar."""
    from pathlib import Path

    from apoyo import esperar_trabajo
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import jobs
    from convertersmartgrid.presentacion.web.app import create_app

    ordenes = []
    monkeypatch.setattr(jobs.JobContext, 'run_process', lambda self, cmd, **kw: ordenes.append(cmd) or 0)
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    libros = tmp_path / 'referencia'
    (libros / '2.-cabecera').mkdir(parents=True)
    proyecto = '20261103_CSG_SISTEMA_VALLE'
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        ws = c.app.state.store.get(wid)
        ws.demanda = {'cabecera': {'path': str(libros / '2.-cabecera')}}
        ws.pf_projects = {'SISTEMA_VALLE': proyecto}
        ws.groups = {'SISTEMA_VALLE': {'tipo': 'sistema', 'feeders': ['VA101', 'VA202', 'VA303']}}
        d = c.get(f'/api/workspaces/{wid}/demanda/recalibrar', params={'project': proyecto}).json()
        assert d['zonal'] == 'Valle' and d['del_sistema'] == ['VA101', 'VA202', 'VA303'] and 'alimentadores' not in d
        r = c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                   json={'project': proyecto, 'periodo': '2026', 'solo': ['VA101', 'XX999']})
        assert r.status_code == 400 and 'XX999' in r.text and 'no es del sistema del proyecto: no se recalibra' in r.text
        assert not ordenes
        fin = esperar_trabajo(c, c.post(f'/api/workspaces/{wid}/demanda/recalibrar', json={
            'project': proyecto, 'periodo': '2026', 'solo': ['va303', 'VA101'], 'maximo_mes': ['va303']}).json())
        assert fin['status'] == 'done'
        fin = esperar_trabajo(c, c.post(f'/api/workspaces/{wid}/demanda/recalibrar',
                                        json={'project': proyecto, 'periodo': '2026'}).json())
        assert fin['status'] == 'done'
    cmd, todos = ordenes
    assert cmd[cmd.index('--zonal') + 1] == 'Valle' and cmd[cmd.index('--alimentadores') + 1:][:2] == ['VA303', 'VA101']
    assert cmd[cmd.index('--criterio-fijas') + 1] == 'coincidente'
    assert cmd[cmd.index('--maximo-mes') + 1:] [:1] == ['VA303']                  # 039:RF-8
    assert '--alimentadores' not in todos
    demanda = (Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'features' / 'powerfactory' / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    assert 'del_sistema' in demanda and 'criterio_fijas: criterioFijas, solo,' in demanda and 'AlimentadoresMaximoMes' in demanda


def test_solo_unos_busca_la_maxima_con_todo_el_sistema(monkeypatch):
    """028:RF-41 / 039:RF-8 — con ``--alimentadores`` la máxima se busca con todos los medidores del sistema (el instante del sistema)
    y el plan lleva solo los elegidos. Pisco (2026-11-05): con solo AL299 y PA297 el instante salió el 10-abr 12:00."""
    from pathlib import Path

    from apoyo import cargar_herramienta

    h = cargar_herramienta('sistema_web.py', 'sistema_web_solo')
    enviados = {}

    class Web:
        def get(self, ruta, **kw):
            if ruta == '':
                return {'loaded': True, 'jobs': [], 'pf_projects': {'SISTEMA_VALLE': 'P_SIS'}}
            if ruta == '/demanda/sistema':
                return {'sistema': {'grupo': 'SISTEMA_VALLE', 'alimentadores': ['F1', 'F2', 'F3'],
                                    'medidores': {'F1': ['M1'], 'F2': ['M2'], 'F3': ['M3']}}}
            return {'centrales': []}

        def post(self, ruta, **kw):
            enviados[ruta] = kw.get('json')
            return {'token': 't'} if ruta == '/demanda/ajuste/plan' else {'id': ruta, 'title': ruta}

        def esperar(self, trabajo):
            r = {'id': trabajo['id'], 'status': 'done', 'result': {}}
            if trabajo['id'] == '/powerfactory/caso-base':
                r['result'] = {'feeders': [{'feeder': f, 'status': 'VERIFICADO'} for f in ('F1', 'F2', 'F3')]}
            if trabajo['id'] == '/demanda/cabecera/buscar':
                r['result'] = {'resultados': [{'medidor': f'M{i}', 'alimentador': f'F{i}', 'kw': 1.0} for i in (1, 2, 3)],
                               'barras': []}
            if trabajo['id'].endswith('/aplicar'):
                r['result'] = {'informes': [{'feeder': 'F2', 'cuadrado': True, 'status': 'ok', 'flujos': 1,
                                             'validacion_posterior_nativa': {'status': 'VALIDO'}}]}
            return r

    codigo = h.correr(Web(), 'Valle', demanda_dir=Path('libros'), periodo='2026', reconvertir=False, transformadores=False,
                      tension_pu=None, bancos=True, solo=['f2'], maximo_mes=['f2'],
                      libros={'medidores': Path('m'), 'cabecera': Path('c'), 'clientes': Path('cl'), 'suministros': Path('s')})
    assert codigo == 0
    # 039:RF-8: el marcado, con su máximo del mes en el plan; con un año entero el plan cruza cada uno con su mes.
    assert '/demanda/clientes/cruzar' not in enviados
    assert enviados['/demanda/ajuste/plan']['criterio_por_alimentador'] == {'F2': 'maximo_mes'}
    assert [p['medidor'] for p in enviados['/demanda/cabecera/buscar']['medidores']] == ['M1', 'M2', 'M3']
    assert enviados['/demanda/cabecera/buscar']['sistema_60kv'] is True
    assert enviados['/demanda/ajuste/plan']['medidores'] == ['M2']


@pytest.mark.parametrize('grupo,feeders,project', [
    ('CA191', None, 'P_CA191'),
    ('RED', ['CA191', 'CA102'], 'P_RED'),
    ('SISTEMA_PISCO', ['CA191', 'CA102'], 'P_SISTEMA_PISCO'),
])
def test_recalibrar_alimentadores_usa_la_seleccion_guardada(tmp_path, monkeypatch, grupo, feeders, project):
    """RF-24: la pertenencia del espacio manda incluso si una red unida se llama SISTEMA_*."""
    from apoyo import esperar_trabajo
    from fastapi.testclient import TestClient
    from convertersmartgrid.presentacion.web import jobs
    from convertersmartgrid.presentacion.web.app import create_app

    ordenes = []
    monkeypatch.setattr(jobs.JobContext, 'run_process', lambda self, cmd, **kw: ordenes.append(cmd) or 0)
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        ws = c.app.state.store.get(wid)
        ws.pf_projects[grupo] = project
        ws.demanda = {'medidores': {'path': str(tmp_path / 'm.xlsx')}}
        if feeders:
            ws.groups[grupo] = {'tipo': 'unida', 'feeders': feeders}
        esperado = feeders or [grupo]
        ruta = f'/api/workspaces/{wid}/demanda'
        d = c.get(ruta + '/recalibrar', params={'project': project}).json()
        assert d['zonal'] == '' and d['grupo'] == grupo and d['alimentadores'] == esperado
        assert c.get(ruta + '/sistema', params={'project': project}).json()['sistema'] is None
        sistema = c.get(ruta + '/sistema', params={'project': project, 'todos': True}).json()['sistema']
        assert sistema['alimentadores'] == esperado
        job = c.post(ruta + '/recalibrar', json={
            'project': project, 'periodo': '2026-07', 'zonal': 'Pisco'}).json()
        assert esperar_trabajo(c, job)['status'] == 'done'
    [cmd] = ordenes
    assert '--zonal' not in cmd and '--reconvertir' not in cmd
    assert cmd[cmd.index('--red') + 1:cmd.index('--grupo')] == esperado
    assert cmd[cmd.index('--grupo') + 1] == grupo


def test_las_variaciones_del_catalogo_son_del_conversor():
    """032:RF-27 — ``Fichas_`` y ``SED_NTP_`` son del conversor para el escaneo (028)."""
    from convertersmartgrid.aplicacion import escaneo as esc

    for nombre in ('Fichas_CA191', 'SED_NTP_Chincha'):
        assert esc.origen_de('', nombre)['origen'] == 'conversor'
        assert nombre.startswith(esc.PREFIJOS_CATALOGO)


def _sin_proyecto(app, feeders=('F1',)):
    """«Caso base» y «Sin proyecto» como los deja la primera calibración (015:RF-16)."""
    import casos_pf

    informe, rc = casos_pf.preparar_sin(app, {'project': 'P', 'feeders': list(feeders), 'caso_base_sin_verificar': {}})
    assert rc == 0, informe
    sin = next((c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Sin proyecto'), None)
    assert sin is not None, f'sin «Sin proyecto» (semilla {SEMILLA})'
    return sin


def _activas_en(app, caso) -> list[str]:
    previo = app.GetActiveStudyCase()
    caso.Activate()
    out = [v.loc_name for v in app.GetActiveNetworkVariations()]
    previo.Activate()
    return out


def test_083_rf36_el_escaneo_enciende_las_variaciones_que_dejo_apagadas_un_corte(guion):
    """083:RF-36, 083:RF-29, 028:RF-15 — 086 T33: matar el servidor a media calibración dejó «Sin proyecto» con
    ``Fichas_`` y ``SED_NTP_`` apagadas (el ``finally`` que las enciende no corre). El escaneo de la orden siguiente no
    veía la central ni los bancos y el plan salía sin ellos. Ahora las enciende antes de leer y lo dice; las ajenas no
    las toca."""
    rnd = random.Random(SEMILLA)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=rnd.randint(3, 6), bt=True, flujo=True)
    sin = _sin_proyecto(app)
    del_operador = app.carpetas['scheme'].CreateObject('IntScheme', f'Obra_{_nombre(rnd)}')
    del_operador.NewStage('Etapa', 1_760_000_000, 0)
    for nombre in ('Fichas_P', 'SED_NTP_P'):
        app.carpetas['scheme'].CreateObject('IntScheme', nombre).NewStage('Etapa', 1_760_000_000, 0)
    assert _activas_en(app, sin) == [], 'como tras el corte: apagadas en «Sin proyecto»'

    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1']})

    assert rc == 0, informe
    activas = _activas_en(app, sin)
    assert {'Fichas_P', 'SED_NTP_P'} <= set(activas), activas
    assert del_operador.loc_name not in activas, 'lo apagado por el operador sigue apagado'
    assert len(informe.get('variaciones_encendidas') or []) == 2, informe
    assert any('apagadas' in a and 'Fichas_P' in a for a in informe['avisos'])
    assert {v['variacion']: v['activa'] for v in informe['variaciones']}['SED_NTP_P'], 'se lee con ellas activas'
    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1']})
    assert rc == 0 and 'variaciones_encendidas' not in informe


def test_083_rf35_el_escaneo_no_toma_por_manuales_las_cargas_de_una_orden_cortada(guion):
    """083:RF-35, 014:RF-10, 028:RF-6 — 086 T33: la orden cortada dejó escritas cargas de un alimentador y el escaneo
    siguiente las contaba como «cargas cambiadas» a mano. Las de su diario salen aparte, con lo que tenían antes; un
    cambio del operador que no está en el diario sigue siendo un cambio a mano."""
    import json
    import os
    from pathlib import Path

    rnd = random.Random(SEMILLA)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=4, bt=True, flujo=True)
    cargas = {o.loc_name: o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name.startswith('F1_S')}
    cortada, operador = rnd.sample(sorted(cargas), 2)

    def efectiva(o):
        k = float(getattr(o, 'scale0', 1.0) or 1.0)
        return [1000.0 * o.plini * k, 1000.0 * o.qlini * k]

    ultima = {'nombre': 'la calibración anterior', 'sed': {s: efectiva(o) for s, o in cargas.items()}}
    antes = [1000.0 * cargas[cortada].plini, 1000.0 * cargas[cortada].qlini]
    diario = Path(os.environ['CSG_PF_TURNO']).parent / 'escrito' / 'P.diario.json'
    diario.parent.mkdir(parents=True, exist_ok=True)
    diario.write_text(json.dumps({
        'estado': 'escribiendo cargas', 'proyecto': 'P',
        'ordenes': [{'token': 'tok1', 'orden': 'calibración', 'inicio': '2026-11-20 21:26:33'}],
        'cargas': {'F1': {cortada: {'antes': antes, 'token': 'tok1'}}}}), encoding='utf-8')
    cargas[cortada].plini *= rnd.uniform(1.3, 2.0)              # la orden cortada la escribió
    cargas[operador].plini *= rnd.uniform(0.3, 0.7)             # y el operador cambió otra a mano

    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1'], 'ultima_calibracion': {'F1': ultima}})

    assert rc == 0, informe
    f1 = informe['alimentadores']['F1']
    assert [c['sed'] for c in f1['cargas_cambiadas']] == [operador], f1['cargas_cambiadas']
    [fila] = f1.get('cargas_de_una_orden_cortada') or [None]
    assert fila is not None and fila['sed'] == cortada and fila['antes']['kw'] == pytest.approx(antes[0])


def test_028_rf1_sin_el_caso_del_anio_lee_el_sin_proyecto_que_hay_y_lo_dice(guion):
    """028:RF-1 — el 26-11, PA217 (20261112-113130_CSG_TXT_PA217) se escaneó en «Caso base»: con el año 2026 se buscaba
    «Sin proyecto 2026», el proyecto solo tenía «Sin proyecto» y los cambios del operador (tramos, cargas, bancos y
    maniobras) estaban ahí. Sin el caso del año, se lee el «Sin proyecto» que hay y se dice; nunca el «Caso base»."""
    rnd = random.Random(SEMILLA)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=rnd.randint(3, 6), bt=True, flujo=True)
    _sin_proyecto(app)
    informe, rc = guion.ejecutar(app, {'project': 'P', 'feeders': ['F1'], 'anio_casos': 2026})
    assert rc == 0, informe
    assert informe['caso'] == 'Sin proyecto', informe['caso']
    assert any('Sin proyecto 2026' in a and '«Sin proyecto»' in a for a in informe['avisos']), informe['avisos']


def test_028_rf45_lo_cambiado_en_sin_proyecto_frente_al_caso_base():
    """028:RF-45 — el 26-11 el operador cambió en «Sin proyecto» de PA217 tramos (nuevos y otro conductor), cargas,
    bancos y maniobras, y el escaneo decía «ninguno» en todo. Se compara cada alimentador en «Sin proyecto» con el
    «Caso base», donde no se hizo nada, y sale cada diferencia con su antes y su después; lo igual no sale."""
    from convertersmartgrid.aplicacion.escaneo import diferencias_frente_al_base

    base = {('ElmLne', 'T1'): {'tipo': 'AA35', 'km': 0.5, 'en_servicio': True, 'desde': 'A', 'hasta': 'B'},
            ('ElmLne', 'T2'): {'tipo': 'AA35', 'km': 0.2, 'en_servicio': True, 'desde': 'B', 'hasta': 'C'},
            ('ElmLod', 'SE1'): {'p_kw': 40.0, 'q_kvar': 8.0, 'en_servicio': True},
            ('ElmShnt', 'BC1'): {'en_servicio': True, 'q_kvar': 300.0},
            ('ElmCoup', 'S1'): {'cerrado': True}}
    sin = {**base,
           ('ElmLne', 'T1'): {**base[('ElmLne', 'T1')], 'tipo': 'AA70'},
           ('ElmLne', 'T9'): {'tipo': 'AA70', 'km': 1.1, 'en_servicio': True, 'desde': 'C', 'hasta': 'D'},
           ('ElmLod', 'SE1'): {'p_kw': 55.0, 'q_kvar': 8.0, 'en_servicio': True},
           ('ElmShnt', 'BC2'): {'en_servicio': True, 'q_kvar': 450.0},
           ('ElmCoup', 'S1'): {'cerrado': False}}
    del sin[('ElmLne', 'T2')]
    d = diferencias_frente_al_base(base, sin)
    assert [t['tramo'] for t in d['tramos_nuevos']] == ['T9'] and d['tramos_nuevos'][0]['km'] == 1.1
    assert [(t['tramo'], t['cambios']) for t in d['tramos_cambiados']] == [('T1', {'tipo': ('AA35', 'AA70')})]
    assert [t['tramo'] for t in d['tramos_quitados']] == ['T2']
    assert d['cargas_cambiadas'] == [{'carga': 'SE1', 'cambios': {'p_kw': (40.0, 55.0)}}]
    assert [b['banco'] for b in d['bancos_nuevos']] == ['BC2'] and d['bancos_cambiados'] == []
    assert d['maniobras_cambiadas'] == [{'maniobra': 'S1', 'cambios': {'cerrado': (True, False)}}]
    assert diferencias_frente_al_base(base, dict(base)) == {k: [] for k in d}


def test_028_rf45_sin_lo_del_conversor_ni_bancos_repetidos(guion):
    """028:RF-45 — el 26-11, SM218 salió con cientos de «tipo AA05003D → AA05003D_FICHA» (la variación de fichas del
    conversor, 032), 306 cargas (las que escribe la calibración) y los bancos EBC_1, EBC_2, ECB_3 dos veces. Solo cuenta
    lo del operador; las cargas a mano las dice la regla de la última calibración (014:RF-10); un banco ya listado lleva
    la marca, sin repetirse."""
    fila = {'bancos': [{'banco': 'EBC_1', 'origen': 'operador'}], 'tramos_nuevos': [], 'tramos_cambiados': [],
            'cargas_cambiadas': []}
    d = {'tramos_nuevos': [{'tramo': 'T9', 'km': 1.0}], 'tramos_quitados': [],
         'tramos_cambiados': [{'tramo': 'T1', 'cambios': {'tipo': ('AA05003D', 'AA05003D_FICHA')}},
                              {'tramo': 'T2', 'cambios': {'tipo': ('AA35', 'AA70')}}],
         'cargas_cambiadas': [{'carga': 'SE1', 'cambios': {'p_kw': (1.0, 2.0)}}],
         'bancos_nuevos': [{'banco': 'EBC_1'}, {'banco': 'BC_X'}], 'bancos_cambiados': [], 'maniobras_cambiadas': []}
    de_objeto = {('ElmLne', 'T1'): 'Fichas_P', ('ElmLne', 'T2'): 'Cambios_PA217', ('ElmLne', 'T9'): 'Cambios_PA217',
                 ('ElmShnt', 'BC_X'): 'SED_NTP_P'}
    guion._sumar_frente_al_base(fila, d, de_objeto)
    assert [t['tramo'] for t in fila['tramos_cambiados']] == ['T2']
    assert [t['tramo'] for t in fila['tramos_nuevos']] == ['T9']
    assert fila['cargas_cambiadas'] == []
    assert fila['bancos'][0].get('frente_al_caso_base') == 'nuevo'
    assert fila['frente_al_caso_base']['bancos_nuevos'] == []                 # EBC_1 ya listado; BC_X del conversor


def test_028_rf45_solo_obras_terna_seccion_bancos_y_sed():
    """028:RF-45 (usuario, 26-11) — «la actualización de parámetros no es necesario que se muestre; solo cuando se haya
    incrementado nueva terna, cambiado de sección de cable, implementado nuevos bancos y SED». Un tramo con otro conductor
    o con más ternas sale; uno que solo cambió de longitud, no; una SED (transformador) nueva o con otro, sí."""
    from convertersmartgrid.aplicacion.escaneo import diferencias_frente_al_base

    base = {('ElmLne', 'T1'): {'tipo': 'AA35', 'km': 0.5, 'ternas': 1, 'en_servicio': True},
            ('ElmLne', 'T2'): {'tipo': 'AA35', 'km': 0.5, 'ternas': 1, 'en_servicio': True},
            ('ElmLne', 'T3'): {'tipo': 'AA35', 'km': 0.5, 'ternas': 1, 'en_servicio': True},
            ('ElmTr2', 'TR_SE1'): {'tipo': '100 kVA', 'en_servicio': True}}
    sin = {**base, ('ElmLne', 'T1'): {**base[('ElmLne', 'T1')], 'ternas': 2},
           ('ElmLne', 'T2'): {**base[('ElmLne', 'T2')], 'km': 0.51},
           ('ElmLne', 'T3'): {**base[('ElmLne', 'T3')], 'tipo': 'AA70'},
           ('ElmTr2', 'TR_SE1'): {'tipo': '160 kVA', 'en_servicio': True},
           ('ElmTr2', 'TR_SE9'): {'tipo': '250 kVA', 'en_servicio': True}}
    d = diferencias_frente_al_base(base, sin)
    assert [(t['tramo'], t['cambios']) for t in d['tramos_cambiados']] == [
        ('T1', {'ternas': (1, 2)}), ('T3', {'tipo': ('AA35', 'AA70')})]
    assert [s['sed'] for s in d['sed_nuevas']] == ['TR_SE9']
    assert d['sed_cambiadas'] == [{'sed': 'TR_SE1', 'cambios': {'tipo': ('100 kVA', '160 kVA')}}]


def test_028_rf46_revisa_el_regulador_existente():
    """028:RF-46 — LL203 (27-11): 22,9 kV por unidad en estrella, 2 000 A para unos 85 A de carga y su barra L de otra
    tensión; cada cosa se dice. Uno bien puesto no da avisos."""
    from convertersmartgrid.aplicacion import escaneo as esc

    assert hasattr(esc, 'revisar_regulador'), 'falta 028:RF-46'
    mal = {'regulador': 'Step-Voltage Regulator', 'configuracion': 'estrella', 'ur_unidad_kv': 22.9, 'ir_a': 2000.0,
           'kv_s': 22.9, 'kv_l': 0.4, 'control': True}
    avisos = esc.revisar_regulador(mal, kv_red=22.9, carga_kw=3300.0)
    assert any('13.22 kV' in a for a in avisos) and any('sobredimensionado' in a for a in avisos)
    assert any('lado L es de 0.4 kV' in a for a in avisos)
    bien = {**mal, 'ur_unidad_kv': 13.22, 'ir_a': 219.0, 'kv_l': 22.9}
    # 118:RF-87: bien puesto, por su lado L la potencia sale: negativa en DIgSILENT (leído en Nasca, 2026-12-17).
    assert esc.revisar_regulador(bien, kv_red=22.9, carga_kw=-3300.0) == []
    assert any('no regula' in a for a in esc.revisar_regulador({**bien, 'control': False}, kv_red=22.9))



def test_028_rf46_el_escaneo_lee_el_regulador_del_alimentador(guion):
    """028:RF-46 — LL203 (27-11): el regulador que el operador puso a mano sale en el escaneo con sus barras, su tensión
    y corriente por unidad, si regula y de quién es; mal puesto, con sus avisos."""
    from types import SimpleNamespace as NS

    assert hasattr(guion, '_reguladores'), 'falta 028:RF-46'

    def barra(nombre, kv):
        return NS(cterm=NS(loc_name=nombre, uknom=kv))

    # Los nombres que da DIgSILENT (028 T20, LL203): estrella es ``config`` 2, la unidad en ``Un`` e ``In``, ``Sn`` en kVA.
    tipo = NS(loc_name='Step-Voltage Regulator', config=2, Un=22.9, In=2000.0, Sn=171.6)
    reg = NS(loc_name='Regulator01', typ_id=tipo, bus1=barra('NODE_S', 22.9), busl=barra('Terminal', 22.9),
             usetp=1.0, ntrcn=0, outserv=0)
    reg.GetAttribute = lambda a: {'m:Psum:busl': 3.3, 'Snom': 5148.0}[a]
    alims = NS(objetos=lambda f, clase: [reg] if clase == 'ElmVoltreg' else [])
    [r] = guion._reguladores(alims, 'LL203', {('ElmVoltreg', 'Regulator01'): 'Regulador LL203'})
    assert (r['barra_s'], r['barra_l'], r['configuracion'], r['ur_unidad_kv'], r['ir_a']) == (
        'NODE_S', 'Terminal', 'estrella', 22.9, 2000.0)
    assert r['control'] is False and r['origen'] == 'operador' and round(r['p_kw']) == 3300
    assert any('13.22 kV' in a for a in r['avisos']) and any('no regula' in a for a in r['avisos'])
    assert any('sobredimensionado' in a for a in r['avisos'])
    assert r['sn_kva'] == 171.6 and r['snom_kva'] == 5148.0, 'el tipo ya da kVA; el elemento, su potencia de paso'


def test_028_rf50_los_equipos_del_operador_quedan_en_operacion():
    """028:RF-50 — usuario, 2026-12-03: «debe revisar los elementos integrados manualmente… si no están, debe corregirlos
    y ponerlos en operación, como los bancos, reguladores». Universal: solo por la clase y el estado, sin nombres."""
    from convertersmartgrid.aplicacion.escaneo import revisar_operacion

    banco = revisar_operacion({'clase': 'ElmShnt', 'nombre': 'B1', 'en_servicio': False, 'conectado': True,
                               'barras_en_servicio': True, 'interruptores_cerrados': False, 'pasos_activos': 0,
                               'pasos_max': 3, 'q_paso_kvar': 150.0})
    assert [c[:2] for c in banco['correcciones']] == [('outserv', 0), ('interruptores', 1), ('ncapa', 3)]
    assert banco['sin_arreglo'] == []
    reg = revisar_operacion({'clase': 'ElmVoltreg', 'nombre': 'R1', 'en_servicio': True, 'conectado': True,
                             'control': False, 'barras_en_servicio': False})
    assert [c[:2] for c in reg['correcciones']] == [('barras', 0), ('ntrcn', 1)]
    suelto = revisar_operacion({'clase': 'ElmShnt', 'nombre': 'B2', 'en_servicio': True, 'conectado': False,
                                'q_paso_kvar': 0.0})
    assert suelto['correcciones'] == [] and len(suelto['sin_arreglo']) == 2
    isla = revisar_operacion({'clase': 'ElmLne', 'nombre': 'T1', 'en_servicio': True, 'conectado': True,
                              'energizado': False})
    assert isla['correcciones'] == [] and 'sin tensión' in isla['sin_arreglo'][0]
    bien = revisar_operacion({'clase': 'ElmShnt', 'nombre': 'B3', 'en_servicio': True, 'conectado': True,
                              'barras_en_servicio': True, 'interruptores_cerrados': True, 'pasos_activos': 1,
                              'pasos_max': 1, 'q_paso_kvar': 450.0, 'energizado': True})
    assert bien == {'correcciones': [], 'sin_arreglo': []}


@pytest.mark.parametrize('barra_kv', [10.0, 13.8, 22.9, 33.0])
def test_028_rf58_el_banco_del_operador_en_fase_neutro_pasa_a_su_tension_de_linea(barra_kv):
    """028:RF-58 — EBCPA1_1 de PA111 (Pisco, 2026-12-07): 6 kV de sus unidades en estrella en una barra de 10 kV;
    DIgSILENT lo toma como de línea y entregaba 2,8 veces sus kvar. Cualquier tensión: pasa a la de su barra (RF-64)."""
    import math

    from convertersmartgrid.aplicacion.escaneo import revisar_operacion

    base = {'clase': 'ElmShnt', 'nombre': 'B1', 'en_servicio': True, 'conectado': True, 'barras_en_servicio': True,
            'interruptores_cerrados': True, 'pasos_activos': 1, 'pasos_max': 1, 'q_paso_kvar': 960.0,
            'energizado': True, 'barra_kv': barra_kv}
    fase = round(barra_kv / math.sqrt(3.0), 1)
    r = revisar_operacion({**base, 'ushnm_kv': fase})
    assert [c[0] for c in r['correcciones']] == ['ushnm']
    assert r['correcciones'][0][1] == pytest.approx(barra_kv, abs=1e-6)
    assert 'fase-neutro' in r['correcciones'][0][2] and 'de su barra' in r['correcciones'][0][2]
    # El de la barra, o uno a menos de un 1 % de ella, se queda como está; sin dato tampoco se toca.
    for ushnm in (barra_kv, barra_kv * 1.005, None):
        assert revisar_operacion({**base, 'ushnm_kv': ushnm}) == {'correcciones': [], 'sin_arreglo': []}


@pytest.mark.parametrize('barra_kv', [10.0, 13.8, 22.9, 33.0])
def test_028_rf64_el_banco_toma_la_tension_nominal_de_su_barra(barra_kv):
    """028:RF-64 — EBCIN114 de Ica (2026-12-12): el escaneo los dejó a 6·√3 = 10,39 kV en su barra de 10 kV y daban el
    93 % de sus 450 kvar; el operador los quiere a la tensión de la barra. Cualquier tensión distinta de la de su barra
    (la de 6·√3 o una de catálogo como 10,5 kV en 10 kV) pasa a la de la barra con sus mismos kvar."""
    import math

    from convertersmartgrid.aplicacion.escaneo import revisar_operacion

    base = {'clase': 'ElmShnt', 'nombre': 'B1', 'en_servicio': True, 'conectado': True, 'barras_en_servicio': True,
            'interruptores_cerrados': True, 'pasos_activos': 1, 'pasos_max': 1, 'q_paso_kvar': 450.0,
            'energizado': True, 'barra_kv': barra_kv}
    for ushnm in (barra_kv / math.sqrt(3.0) * 1.0392 * math.sqrt(3.0), barra_kv * 1.05, barra_kv * 0.95):  # 6·√3 en 10
        r = revisar_operacion({**base, 'ushnm_kv': ushnm})
        assert r['correcciones'] == [('ushnm', round(barra_kv, 4), r['correcciones'][0][2])], (ushnm, r)
        assert 'no es la de su barra' in r['correcciones'][0][2]
    assert revisar_operacion({**base, 'ushnm_kv': barra_kv}) == {'correcciones': [], 'sin_arreglo': []}


def test_028_rf64_lo_que_graba_la_variacion_operacion_se_vuelve_a_revisar(guion):
    """028:RF-64 — EBCIN114 de Ica (2026-12-12): grabados por la variación ``Operacion_`` del escaneo, el siguiente los
    tomaba por del conversor y los saltaba (78 revisados de 80), sin ponerlos a la tensión de su barra."""
    from types import SimpleNamespace

    banco = SimpleNamespace(loc_name='EBC_X')
    assert guion._del_operador(banco, 'ElmShnt', {('ElmShnt', 'EBC_X'): 'Operacion_20261212_153855'}, set())
    assert not guion._del_operador(banco, 'ElmShnt', {('ElmShnt', 'EBC_X'): 'Demandas_IC103'}, set())


def test_028_rf59_el_equipo_nuevo_frente_al_base_sin_variacion_es_del_operador(guion):
    """028:RF-59 — EBCPA1_1 de PA111 (Pisco, 2026-12-07): puesto a mano sin variación que lo grabe, el escaneo lo
    daba «nuevo frente al Caso base» y de origen operador, pero la revisión de operación no lo miraba (``revisados: 0``)
    y su tensión fase-neutro quedaba sin corregir. Uno del conversor (``BC_CAL_``) no pasa a ser del operador."""
    from types import SimpleNamespace

    fila = {'bancos': [{'banco': 'B_OP', 'origen': 'operador', 'frente_al_caso_base': 'nuevo'},
                       {'banco': 'B_ARCHIVO', 'origen': 'operador'}],
            'frente_al_caso_base': {'sed_nuevas': [{'sed': 'SED_OP'}], 'tramos_nuevos': [{'tramo': 'L_OP'}]}}
    nuevos = guion._nuevos_frente_al_base(fila)
    assert nuevos == {('ElmShnt', 'B_OP'), ('ElmTr2', 'SED_OP'), ('ElmLne', 'L_OP')}
    assert guion._del_operador(SimpleNamespace(loc_name='B_OP'), 'ElmShnt', {}, set(), nuevos)
    assert not guion._del_operador(SimpleNamespace(loc_name='B_ARCHIVO'), 'ElmShnt', {}, set(), nuevos), \
        'lo que trae el archivo sin variación es de la fuente'
    cal = {('ElmShnt', 'BC_CAL_A1_1')}
    assert not guion._del_operador(SimpleNamespace(loc_name='BC_CAL_A1_1'), 'ElmShnt', {}, set(), cal)


def test_042_rf136_vinculantes_son_las_obras_del_operador():
    """042:RF-136 — las obras que el operador puso a mano son las vinculantes del PIT; las del conversor, no."""
    activas = ['Obra_PA217_bancos', 'Carga_SE1_PA217_2026', 'Fichas_PISCO', 'Ajuste_PA217_1', 'Operacion_20261203',
               'Ampliacion PA217 terna', 'Banco Pisco 2', 'Ampliacion PA217 terna']
    assert esc.vinculantes(activas) == ['Ampliacion PA217 terna', 'Banco Pisco 2']
    assert esc.vinculantes(None) == []


def test_028_rf62_los_tramos_del_conversor_no_cuentan_como_del_operador():
    """028:RF-62 — Nasca (2026-12-12): la conexión de la central y los cortes de la variación de fichas son del conversor;
    sin incremento en el TXT, el resumen no debe decir «tramos nuevos»."""
    from convertersmartgrid.aplicacion.escaneo import resumen
    r = resumen({'alimentadores': {'NA205': {'tramos_nuevos': [
        {'tramo': 'LMT_CT', 'origen': 'conversor'}, {'tramo': 'SEC_1_a', 'origen': 'conversor'},
        {'tramo': 'LMT_X', 'origen': 'operador'}]}}})['NA205']
    assert (r['tramos_nuevos'], r['tramos_nuevos_del_conversor']) == (1, 2)


def test_028_rf63_en_una_recalibracion_se_corrige_el_dato_y_no_la_decision_del_operador(guion, monkeypatch):
    """028:RF-63 — Ica (2026-12-12): EBCIN114 con 6 kV en una barra de 10 kV entregaba 2,8 veces sus 450 kvar; en una
    recalibración el escaneo lo veía y nadie lo corregía. El dato (``ushnm``) se corrige en su variación de «Sin
    proyecto»; lo que decide el operador (fuera de servicio) solo se dice. El alimentador queda marcado para recalibrar."""
    import importlib
    from types import SimpleNamespace

    cargas_pf = importlib.import_module('cargas_pf')
    creadas = []

    def crear(app, nombre, tipo):
        creadas.append(nombre)
        return SimpleNamespace(loc_name=nombre), None

    monkeypatch.setattr(cargas_pf, 'crear_variacion', crear, raising=False)
    monkeypatch.setattr(cargas_pf, 'flujo_de_carga', lambda app: {'converged': True}, raising=False)
    banco = SimpleNamespace(loc_name='EBC_1', ushnm=6.0, GetClassName=lambda: 'ElmShnt')
    apagado = SimpleNamespace(loc_name='EBC_2', outserv=1, GetClassName=lambda: 'ElmShnt')
    fichas = {'EBC_1': [('ushnm', 10.0, 'EBC_1: tensión fase-neutro; se pone la de su barra.')],
              'EBC_2': [('outserv', 0, 'EBC_2: estaba fuera de servicio; se pone en servicio.')]}
    monkeypatch.setattr(guion, '_del_operador', lambda *a, **k: True)
    monkeypatch.setattr(guion, '_ficha_operativa', lambda o, clase: ({'correcciones': fichas[o.loc_name],
                                                                      'sin_arreglo': []}, [], []))

    class Alims:
        elm = {'F1': object()}

        def objetos(self, f, clase):
            return [banco, apagado] if clase == 'ElmShnt' else []

    # Sin ninguna variación del operador que lo grabe: va a la variación propia del escaneo.
    app = SimpleNamespace(GetRecordingStage=lambda: None, GetActiveStudyCase=lambda: None,
                          GetActiveNetworkVariations=lambda: [], GetProjectFolder=lambda n: None)
    informe = {'alimentadores': {'F1': {'bancos': []}}, 'avisos': []}
    plan = {'poner_en_operacion': False, 'corregir_datos': True, 'stamp': 'x'}
    guion._operacion(app, Alims(), ['F1'], {}, set(), plan, informe, es_sin=True)
    assert banco.ushnm == 10.0 and apagado.outserv == 1, (banco, apagado)
    assert creadas and informe['operacion']['corregidos'] == ['EBC_1: tensión fase-neutro; se pone la de su barra.']
    assert any('no se cambia lo que decide el operador' in a for a in informe['avisos']), informe['avisos']
    assert informe['alimentadores']['F1']['operacion']['correcciones_de_dato']

    from convertersmartgrid.presentacion.web import services
    assert services.con_datos_corregidos(SimpleNamespace(escaneo={'P': informe}), 'P') == {'F1'}
    assert services.con_datos_corregidos(SimpleNamespace(escaneo={}), 'P') == set()


def test_028_rf65_el_equipo_de_una_etapa_del_operador_se_corrige_en_ella(guion, monkeypatch):
    """028:RF-65 — Ica (2026-12-12): EBCIN114 los creó el operador en su etapa «EBC», con la fecha del caso; la etapa
    ``Operacion_`` del escaneo tenía la misma, DIgSILENT aplicaba la del operador encima y tras tres escaneos los bancos
    seguían en 6 kV. El dato se corrige en la etapa del operador, sin variación nueva, y las ``Operacion_`` que solo
    grababan esos equipos se retiran; una que graba otro equipo se queda."""
    import importlib
    from types import SimpleNamespace

    cargas_pf = importlib.import_module('cargas_pf')
    creadas = []
    monkeypatch.setattr(cargas_pf, 'crear_variacion', lambda app, n, t: creadas.append(n) or (None, None), raising=False)
    monkeypatch.setattr(cargas_pf, 'flujo_de_carga', lambda app: {'converged': True}, raising=False)

    def obj(nombre, clase='ElmShnt', **kw):
        return SimpleNamespace(loc_name=nombre, GetClassName=lambda: clase, GetFullName=lambda: f'\\{nombre}', **kw)

    banco = obj('EBC_1', ushnm=6.0)
    estado = {'grabando': None}

    def etapa(nombre, cuando, objetos):
        e = obj(nombre, 'IntSstage', tAcTime=cuando, GetContents=lambda *a: objetos)
        e.Activate = lambda *a: estado.update(grabando=e)
        return e

    class Variacion:
        def __init__(self, nombre, etapas):
            self.loc_name, self.etapas, self.borrada = nombre, etapas, False

        def GetContents(self, *a):
            return self.etapas

        def Deactivate(self):
            pass

        def Delete(self):
            self.borrada = True

    del_operador = Variacion('BC_SM', [etapa('EBC', 100, [obj('EBC_1')])])
    sin_efecto = Variacion('Operacion_20261212_153855', [etapa('Etapa_operacion', 100, [obj('EBC_1')])])
    ajena = Variacion('Operacion_20261201_000000', [etapa('Etapa_operacion', 90, [obj('EBC_9')])])
    variaciones = [del_operador, sin_efecto, ajena]
    carpeta = SimpleNamespace(GetContents=lambda *a: variaciones)
    app = SimpleNamespace(GetRecordingStage=lambda: estado['grabando'],
                          GetActiveStudyCase=lambda: SimpleNamespace(iStudyTime=100),
                          GetActiveNetworkVariations=lambda: variaciones, GetProjectFolder=lambda n: carpeta)
    monkeypatch.setattr(guion, '_del_operador', lambda *a, **k: True)
    monkeypatch.setattr(guion, '_ficha_operativa', lambda o, clase: (
        {'correcciones': [('ushnm', 10.0, 'EBC_1: se pone la de su barra, 10 kV.')], 'sin_arreglo': []}, [], []))

    class Alims:
        elm = {'F1': object()}

        def objetos(self, f, clase):
            return [banco] if clase == 'ElmShnt' else []

    informe = {'alimentadores': {'F1': {'bancos': []}}, 'avisos': []}
    plan = {'poner_en_operacion': False, 'corregir_datos': True, 'stamp': 'x'}
    guion._operacion(app, Alims(), ['F1'], {}, set(), plan, informe, es_sin=True)
    op = informe['operacion']
    assert banco.ushnm == 10.0 and creadas == [], (creadas, op)
    assert op['etapas_del_operador'] == ['EBC'] and op['variacion'] is None
    assert op['retiradas'] == ['Operacion_20261212_153855'] and sin_efecto.borrada and not ajena.borrada


def test_028_rf65_el_equipo_de_la_red_base_va_a_la_etapa_que_graba_el_operador(guion):
    """028:RF-65 — EBCIN114 de Ica (2026-12-12) están en la red base: ninguna etapa los graba, y las variaciones propias
    no se aplicaban en la orden siguiente. Van a la etapa en que el operador graba sus cambios de «Sin proyecto»; si la
    que graba es del conversor, o posterior a la hora del caso, no."""
    from types import SimpleNamespace

    banco = SimpleNamespace(loc_name='EBC_1', GetClassName=lambda: 'ElmShnt')

    def app_con(grabando, hora=100):
        return SimpleNamespace(GetActiveStudyCase=lambda: SimpleNamespace(iStudyTime=hora),
                               GetActiveNetworkVariations=lambda: [], GetRecordingStage=lambda: grabando)

    def etapa(variacion, cuando=90):
        return SimpleNamespace(loc_name='EBC', tAcTime=cuando, GetParent=lambda: SimpleNamespace(loc_name=variacion))

    del_operador = etapa('BC_SM')
    assert guion._etapa_del_operador(app_con(del_operador), banco, 'ElmShnt') is del_operador
    assert guion._etapa_del_operador(app_con(etapa('Fichas_ICA')), banco, 'ElmShnt') is None
    assert guion._etapa_del_operador(app_con(etapa('BC_SM', 120)), banco, 'ElmShnt') is None
    assert guion._etapa_del_operador(app_con(None), banco, 'ElmShnt') is None


def test_028_rf65_la_etapa_de_la_correccion_vale_aunque_la_hora_del_caso_se_mueva(guion):
    """028:RF-65 — Ica (2026-12-12): cada recalibración adelanta 10⁶ s la hora de los casos y una orden cancelada la
    repone; la etapa ``Operacion_``, fechada un segundo antes de la hora del momento, quedó después de la siguiente y los
    bancos seguían en 6 kV. La etapa se fecha dos ventanas antes de la hora más temprana de los casos con variaciones
    (el «Caso base» no cuenta), y una ya anterior no se mueve."""
    from types import SimpleNamespace

    from cargas_pf import VENTANA_ETAPAS_S

    casos = [SimpleNamespace(loc_name='Caso base', iStudyTime=10), SimpleNamespace(loc_name='Sin proyecto', iStudyTime=5_000_000),
             SimpleNamespace(loc_name='Con proyecto', iStudyTime=4_000_000)]
    eventos = []
    variacion = SimpleNamespace(Deactivate=lambda: eventos.append('off'), Activate=lambda: eventos.append('on'))
    etapa = SimpleNamespace(tAcTime=4_999_999)
    carpetas = {'study': SimpleNamespace(GetContents=lambda *a: casos), 'scheme': SimpleNamespace(GetContents=lambda *a: [])}
    app = SimpleNamespace(GetProjectFolder=lambda n: carpetas[n])
    guion._antes_de_todos_los_casos(app, variacion, etapa)
    assert etapa.tAcTime == 4_000_000 - 2 * VENTANA_ETAPAS_S and eventos == ['off', 'on']
    # Cualquier vuelta de una recalibración (±10⁶ s) la deja antes de la hora de todos los casos.
    assert all(etapa.tAcTime < c.iStudyTime - VENTANA_ETAPAS_S for c in casos[1:])
    eventos.clear()
    guion._antes_de_todos_los_casos(app, variacion, etapa)
    assert eventos == [], 'una etapa ya anterior se queda donde está'

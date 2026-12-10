"""Spec 030, RF-21 a RF-27: «Recalibrar por año» desde la web, con la máxima pronosticada y las fijas de cada año.

Usuario, 2026-12-05: «la nueva recalibración se debe hacer desde la web, con los nuevos pronósticos máximos en cada año y
con sus pronósticos de clientes fijos». La pantalla es la 086 (RF-159 a RF-166, ``frontend/src/features/powerfactory/
porAnio.ts``); aquí, su backend: la proyección por año, generarla, y el trabajo que escribe cada año en «PIDE/Año NN»
con ``tools/pide_pf.py``. Datos sintéticos, número de alimentadores y de SED sorteados; DIgSILENT con ``fake_pf``.
"""
from __future__ import annotations

import json
import random

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.aplicacion import pide_corto_plazo as pcp

LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100, 'transformador_max_pct': 80}


# --------------------------------------------------------------------------- reparto de la demanda del año
def test_las_fijas_con_su_proyeccion_y_las_escaladas_cierran_la_maxima():
    """030:RF-26 — las SED de clientes fijos crecen con su propia proyección, las medidas con su alimentador, y las
    escaladas con el factor que deja la suma de todas en la del año 00 por el factor del año."""
    rnd = random.Random()
    n = rnd.randint(4, 40)
    sed = {f'S{i}': rnd.uniform(5, 300) for i in range(n)}
    fijas = {'S0': (sed['S0'], sed['S0'] * 1.30)}               # el cliente fijo crece más que su alimentador
    medidas = ['S1']
    # Por debajo del 1,30 de las fijas: con un factor mayor, las fijas crecen menos que su alimentador y las escaladas
    # suben más que él (la integración del 06-12 sorteó un factor mayor y la aserción de abajo cayó).
    factor = rnd.uniform(1.0, 1.25)
    d = pcp.demanda_por_carga(sed, factor, fijas, medidas)
    assert d['cargas']['S0'] == pytest.approx(1.30) and d['cargas']['S1'] == pytest.approx(factor)
    total = sum(v * d['cargas'].get(s, d['factor_escaladas']) for s, v in sed.items())
    assert total == pytest.approx(sum(sed.values()) * factor), 'el alimentador llega a su máxima del año'
    assert d['fijas_kw'] + d['medidas_kw'] + d['escaladas_kw'] == pytest.approx(total)
    assert d['factor_escaladas'] < factor, 'lo que crecen de más las fijas no se suma dos veces'
    # Una SED de fijas que la calibración no guardó no cuenta; sin escaladas no hay factor que calcular.
    assert 'SX' not in pcp.demanda_por_carga(sed, factor, {'SX': (1.0, 2.0)})['cargas']
    solo = pcp.demanda_por_carga({'S0': 100.0}, 1.1, {'S0': (100.0, 120.0)})
    assert solo['factor_escaladas'] is None and solo['escaladas_kw'] == 0.0
    # Fijas que pasan solas la máxima: las escaladas quedan en 0 y se dice.
    pasa = pcp.demanda_por_carga({'S0': 100.0, 'S1': 10.0}, 1.0, {'S0': (100.0, 150.0)})
    assert pasa['factor_escaladas'] == 0.0 and pasa['avisos']


def test_informes_por_anio_y_caso_como_los_lee_la_web():
    """030:RF-27 — un informe por año (en calendario) y caso pedido, con objetivo, lograda, fijas, escaladas, factor y
    bloque por alimentador; lo que no cumple en texto; el caso que el proyecto no tiene, saltado con su motivo."""
    filas = [{'anio': 2, 'diagnostico': {
        'sin': {'caso': 'PIDE/Año 02/Sin proyecto', 'escenario': 'PIDE/Año 02/Sin proyecto', 'converge': True,
                'perdidas_kw': 31.0, 'cabeceras_kw': {'F1': 1199.0},
                'problemas': [{'tipo': 'tension', 'elemento': 'B7', 'valor': 0.931, 'limite': 0.95}]},
        'con': {'caso': 'PIDE/Año 02/Con proyecto', 'escenario': 'PIDE/Año 02/Con proyecto', 'converge': False}}}]
    obj = {2: {'F1': {'objetivo_kw': 1200.0, 'fijas_kw': 300.0, 'escaladas_kw': 800.0, 'factor_escaladas': 1.05}}}
    r = pcp.informes_por_anio(filas, 2026, ['sin_proyecto', 'cargas_nuevas', 'con_proyecto'], obj, {2: {'F1': 150.0}})
    assert [(x['anio'], x['rol']) for x in r] == [(2028, 'sin_proyecto'), (2028, 'cargas_nuevas'), (2028, 'con_proyecto')]
    sin, cargas, con = r
    assert sin['alimentadores']['F1'] == {'objetivo_kw': 1200.0, 'lograda_kw': 1199.0, 'fijas_kw': 300.0,
                                          'escaladas_kw': 800.0, 'factor_escaladas': 1.05, 'bloque_kw': 0.0}
    assert sin['converge'] is True and sin['perdidas_kw'] == 31.0 and sin['problemas'] == ['B7 a 0.931 p.u. (límite 0.950)']
    assert cargas['saltado'] and 'Cargas nuevas' in cargas['saltado'] and cargas['alimentadores'] == {}
    assert con['converge'] is False and con['alimentadores']['F1']['bloque_kw'] == 150.0
    assert con['alimentadores']['F1']['lograda_kw'] is None


# --------------------------------------------------------------------------- en DIgSILENT (doble)
@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('pide_pf.py', 'pide_pf_guion_por_anio', tools_en_path=True)


def _proyecto(monkeypatch, feeders):
    casos_pf = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(casos_pf, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=tuple(feeders), cargas_por_alim=3, bt=True, flujo=True, escenario=True)
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    base = {'variaciones': [], 'feeders': list(feeders), 'ajustes': [], 'excluidos': []}
    plan = {'project': 'P', 'folder': None, 'feeders': list(feeders), 'base': base, 'caso_base_sin_verificar': {}}
    assert casos_pf.preparar_sin(app, plan)[1] == 0 and casos_pf.preparar_con(app, plan)[1] == 0
    app.carpetas['study'].AddCopy(casos_pf.caso(app, 'con'), 'Cargas nuevas')
    casos_pf.caso(app, 'sin').Activate()
    return app, {f.loc_name: f for f in app.proyecto.GetContents('*.ElmFeeder', 1)}


def _plan(feeders, ks, casos, factores_carga=None):
    periodo = max(ks)
    factores = {f: {'factores': {k: 1.0 + 0.1 * k for k in range(periodo + 1)}, 'origen': 'tasa_perfil'} for f in feeders}
    corto = {**pcp.plan_por_anios(feeders, periodo, factores), 'anios': ks, 'casos': casos,
             'factores_carga': factores_carga or {}}
    return {'project': 'P', 'feeders': list(feeders), 'case': 'sin_proyecto', 'anios': ks, 'casos_por_anio': True,
            'cargas_nuevas': [], 'corto_plazo': corto, 'limites': LIM,
            'native_action_context': contexto_nativo('P', list(feeders), 'pide')}


def test_solo_los_anios_y_casos_pedidos_con_el_factor_propio_de_las_fijas(guion, monkeypatch):
    """030:RF-25 / 030:RF-26 — solo los años y casos elegidos; la SED de clientes fijos con su propio factor en el
    escenario de cada año y las demás con el de su alimentador; cada caso con la cabecera lograda; la SED que no está en
    el proyecto se nombra."""
    feeders = ['F1', 'F2']
    app, elms = _proyecto(monkeypatch, feeders)
    fija = elms['F1'].GetObjs('ElmLod')[0]
    otra = elms['F1'].GetObjs('ElmLod')[1]
    base_fija, base_otra = fija.scale0, otra.scale0
    plan = _plan(feeders, [1, 3], ['sin', 'con'], {'1': {fija.loc_name: 1.5, 'NO_EXISTE': 2.0}, '3': {fija.loc_name: 1.9}})
    informe, rc = guion.ejecutar(app, plan)
    assert rc == 0, informe
    assert [a['anio'] for a in informe['anios']] == [1, 3], 'ni el año 00 ni los no pedidos'
    for fila in informe['anios']:
        assert set(fila['diagnostico']) == {'sin', 'con'}, '«Cargas nuevas» no se pidió'
        for d in fila['diagnostico'].values():
            if d['converge']:
                assert set(d['cabeceras_kw']) == set(feeders)
    raiz = next(x for x in app.carpetas['scen'].GetContents('*.IntFolder') if x.loc_name == 'PIDE')
    esc = {x.loc_name: {e.loc_name: e for e in x.GetContents('*.IntScenario')} for x in raiz.GetContents('*.IntFolder')}
    assert set(esc) == {'Año 01', 'Año 03'} and set(esc['Año 01']) == {'Sin proyecto', 'Con proyecto'}
    escritas = [(o, v, s) for o, attr, v, _e, s in app.escrituras if attr == 'scale0' and s is not None]
    for anio, propio in (('Año 01', 1.5), ('Año 03', 1.9)):
        s = esc[anio]['Sin proyecto']
        factor = 1.0 + 0.1 * int(anio[-2:])
        assert any(o is fija and v == pytest.approx(base_fija * propio) and s2 is s for o, v, s2 in escritas), anio
        assert any(o is otra and v == pytest.approx(base_otra * factor) and s2 is s for o, v, s2 in escritas), anio
    assert informe['cargas_sin_encontrar'] == ['NO_EXISTE']
    assert fija.scale0 == pytest.approx(base_fija), 'los casos del proyecto, como estaban (030:RF-6)'


def test_cancelar_termina_el_anio_en_curso_y_no_empieza_otro(guion, monkeypatch):
    """030:RF-25 (086:RF-162) — con la cancelación pedida no se empieza ningún año más; el informe lo dice."""
    app, _elms = _proyecto(monkeypatch, ['F1'])
    vistos = []

    def cancelado():
        vistos.append(1)
        return len(vistos) > 1
    informe, rc = guion.ejecutar(app, _plan(['F1'], [1, 2, 3], ['sin']), cancelado=cancelado)
    assert rc == 0 and informe['cancelado'] is True and [a['anio'] for a in informe['anios']] == [1]


# --------------------------------------------------------------------------- web
@pytest.fixture
def web(tmp_path, monkeypatch):
    """Un espacio con un proyecto calibrado en 2026: alimentadores y SED sorteados, clientes fijos y una SED medida."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    rnd = random.Random()
    feeders = sorted({f'AL{rnd.randint(100, 999)}' for _ in range(rnd.randint(2, 5))})
    perfil = {'planificacion': {'anios_horizonte': [4, 8, 12], 'crecimiento_demanda_anual': 0.03,
                                'periodo_corto_plazo_anios': 3}}
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_carpeta_de_proyeccion', lambda ws, p: tmp_path / 'proyeccion')
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        wid = cliente.post('/api/workspaces', json={'name': 'p'}).json()['id']
        ws = cliente.app.state.store.get(wid)
        ws.anios_casos['P'] = 2026
        calibracion = {}
        for f in feeders:
            sed = {f'{f}_S{i}': [rnd.uniform(10, 200), 1.0] for i in range(rnd.randint(3, 12))}
            primera = next(iter(sed))
            calibracion[f] = {'sed': sed, 'cabecera': {'kw': sum(v[0] for v in sed.values()) * 1.04, 'kvar': 1.0},
                              'fijas': [{'sed': primera, 'cliente': f'CLI_{f}', 'p_kw': sed[primera][0]}], 'anio': 2026}
        ws.calibraciones['P'] = calibracion
        services._guardar_sed_medidas(ws, 'P', [{'sed': list(calibracion[feeders[0]]['sed'])[1], 'kw': 40.0}])
        yield services, ws, cliente, feeders


def test_la_proyeccion_por_anio_con_su_origen_fijas_y_sed(web):
    """030:RF-21 / 030:RF-22 — por alimentador calibrado, la máxima del año 00 y la de cada año del corto plazo, en
    calendario, con su origen y su aviso; sus fijas y su SED medida en cada año; la norma y el modelo; el PIDE con sus
    años del largo plazo y la tasa del perfil sin proyección aceptada."""
    _services, ws, cliente, feeders = web
    r = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'P'})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p['anio_base'] == 2026 and p['anios'] == [2026, 2027, 2028, 2029] and p['periodo_corto'] == [2027, 2028, 2029]
    assert p['estudio'] == 'corto_plazo' and p['norma'] and p['aceptada'] is False and p['modelo'] is None
    assert sorted(p['alimentadores']) == feeders
    for f in feeders:
        a = p['alimentadores'][f]
        base = ws.calibraciones['P'][f]['cabecera']['kw']
        assert a['maximas_kw']['2026'] == pytest.approx(base)
        assert a['maximas_kw']['2029'] == pytest.approx(base * 1.03 ** 3)
        assert a['origen'] == 'tasa_perfil' and a['aviso'] and a['historico_solido'] is False and a['motivo_historico']
        assert a['fijas'][f'CLI_{f}']['p_kw']['2028'] == pytest.approx(ws.calibraciones['P'][f]['fijas'][0]['p_kw'] * 1.03 ** 2)
    medida = list(ws.calibraciones['P'][feeders[0]]['sed'])[1]
    assert p['alimentadores'][feeders[0]]['sed_actualizadas'][medida]['p_kw']['2027'] == pytest.approx(40.0 * 1.03)
    assert not p['alimentadores'][feeders[1]]['sed_actualizadas']
    pide = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'P', 'estudio': 'pide'}).json()
    assert pide['anios'] == [2026, 2030, 2034, 2038] and pide['estudio'] == 'pide' and 'PIDE' in pide['norma']
    assert pide['alimentadores'][feeders[0]]['origen'] == 'tasa_perfil'
    assert cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'P', 'estudio': 'otro'}).status_code == 422


def test_la_tasa_manual_cambia_la_proyeccion_y_no_recalibra(web):
    """030:RF-21 (031:RF-40, RF-41) — con una tasa manual guardada, el alimentador sale con origen «manual» y su
    máxima de cada año con esa tasa; guardarla no encola nada."""
    _services, ws, cliente, feeders = web
    f = feeders[0]
    assert cliente.put('/api/demanda/tasas', json={'space': ws.id, 'project': 'P', 'alimentadores': {f: 0.05}}).status_code == 200
    a = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'P'}).json()['alimentadores'][f]
    base = ws.calibraciones['P'][f]['cabecera']['kw']
    assert a['origen'] == 'manual' and a['maximas_kw']['2028'] == pytest.approx(base * 1.05 ** 2)
    assert not [j for j in cliente.app.state.jobs.active(ws.id)], 'guardar una tasa no recalibra'


def test_sin_calibracion_200_con_aviso(web):
    """030:RF-23 — un proyecto sin calibración guardada: 200, sin alimentadores y con el aviso de qué falta."""
    _services, ws, cliente, _feeders = web
    r = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'OTRO'})
    assert r.status_code == 200 and r.json()['alimentadores'] == {} and 'calibr' in r.json()['aviso']


def test_sin_tasa_en_el_perfil_la_vista_avisa_y_recalibrar_lo_exige(web, monkeypatch):
    """030:RF-23 — calibrado, pero sin «crecimiento_demanda_anual» en el perfil: la lectura de la pantalla da 200, sin
    alimentadores y con el aviso de qué falta; recalibrar lo sigue exigiendo con 422 y no encola. La e2e F14 del 09-12 lo
    halló: con el perfil de la empresa ficticia, abrir 2.6 tras calibrar dejaba un 422 en la consola del navegador."""
    _services, ws, cliente, _feeders = web
    sin_tasa = {'planificacion': {'anios_horizonte': [4, 8, 12], 'periodo_corto_plazo_anios': 3}}
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: sin_tasa)
    r = cliente.get('/api/demanda/proyeccion', params={'space': ws.id, 'project': 'P'})
    assert r.status_code == 200, r.text
    assert r.json()['alimentadores'] == {} and 'crecimiento_demanda_anual' in r.json()['aviso']
    cuerpo = {'space': ws.id, 'project': 'P', 'anios': 'todos', 'casos': 'todos', 'alimentadores': 'todos'}
    r = cliente.post('/api/demanda/recalibrar-anios', json=cuerpo)
    assert r.status_code == 422 and 'crecimiento_demanda_anual' in r.json()['detail'], r.text
    assert not [j for j in cliente.app.state.jobs.active(ws.id)]


def test_recalibrar_por_anio_valida_antes_de_encolar(web, monkeypatch):
    """030:RF-24 / 030:RF-25 — lo que no vale da 422 con su motivo y no encola; lo que vale encola ``recalibrar_anios`` en
    el carril de la recalibración, que usa DIgSILENT; generar encola la proyección anual."""
    services, ws, cliente, feeders = web
    monkeypatch.setattr(services, 'recalibrar_por_anios', lambda *a, **k: {'informes': []})
    monkeypatch.setattr(services, 'proyeccion_anual_del_proyecto', lambda *a, **k: {'avisos': []})
    cuerpo = {'space': ws.id, 'project': 'P', 'anios': 'todos', 'casos': 'todos', 'alimentadores': 'todos'}
    for cambio, texto in (({'anios': []}, 'año'), ({'casos': []}, 'caso'), ({'alimentadores': []}, 'alimentador'),
                          ({'anios': [2026]}, 'Caso base'), ({'anios': [2031]}, 'no es del estudio'),
                          ({'alimentadores': ['NADA']}, 'NADA')):
        r = cliente.post('/api/demanda/recalibrar-anios', json={**cuerpo, **cambio})
        assert r.status_code == 422 and texto in r.json()['detail'], (cambio, r.text)
    assert cliente.post('/api/demanda/recalibrar-anios', json={**cuerpo, 'casos': ['otro']}).status_code == 422
    assert not cliente.app.state.jobs.active(ws.id)
    r = cliente.post('/api/demanda/recalibrar-anios', json={**cuerpo, 'anios': [2028, 2027], 'casos': ['con_proyecto'],
                                                            'alimentadores': [feeders[-1]]})
    assert r.status_code == 202, r.text
    assert r.json()['kind'] == 'recalibrar_anios' and r.json()['lane'] == 'recalibracion' and r.json()['usa_digsilent']
    g = cliente.post('/api/demanda/proyeccion/generar', json={'space': ws.id, 'project': 'P'})
    assert g.status_code == 202 and g.json()['kind'] == 'proyeccion_anual'


def test_el_trabajo_escribe_cada_anio_con_su_maxima_y_sus_fijas(web, monkeypatch, tmp_path):
    """030:RF-26 / 030:RF-27 — el plan de ``pide_pf.py`` lleva solo los años y casos pedidos, la SED fija con su propio
    factor y las escaladas con el que cierra la máxima del año; el resultado trae ``informes`` por año y caso."""
    from convertersmartgrid.adaptadores.digital_twin import integration

    services, ws, _cliente, feeders = web

    class Lim:
        tension_min_pu, tension_max_pu, cargabilidad_max_pct, transformador_max_pct = 0.95, 1.05, 100, 80

    class Ctx:
        def log(self, *_a, **_k):
            pass

    monkeypatch.setattr(integration, 'normas_de', lambda *a, **k: {})
    monkeypatch.setattr(integration, 'limites_combinados', lambda *a, **k: Lim())
    monkeypatch.setattr(services, 'native_action_context', lambda ws, p, f, accion: {'feeders': list(f)})
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, p=None: 'Carpeta')
    monkeypatch.setattr(services, 'alternativas_de_la_escalera', lambda *a, **k: {})
    monkeypatch.setattr(services, '_ingreso_de_las_cargas',
                        lambda ws, p: [{'variacion': 'Carga_X', 'alimentador': feeders[0], 'kw': 300.0,
                                        'perfil': [[1, 0.5], [2, 1.0]]}])
    planes = []

    def guion(ws_, ctx, script, plan, **k):
        planes.append((script, plan, k))
        anios = [{'anio': a, 'diagnostico': {'con': {'caso': f'PIDE/Año {a:02d}/Con proyecto', 'escenario': 'e',
                                                     'converge': True, 'problemas': [],
                                                     'cabeceras_kw': {f: 1.0 for f in plan['feeders']}}}}
                 for a in plan['anios']]
        return 0, {'anios': anios, 'resumen_por_anio': ['r'], 'cargas_sin_encontrar': []}, None

    monkeypatch.setattr(services, '_guion_pf', guion)
    sel = services.seleccion_por_anio(ws, 'P', 'corto_plazo', [2028, 2027], ['con_proyecto'], 'todos')
    r = services.recalibrar_por_anios(ws, Ctx(), sel)
    script, plan, k = planes[0]
    assert script == 'pide_pf.py' and k['cancelable'] is True
    assert plan['anios'] == [1, 2] and plan['corto_plazo']['anios'] == [1, 2] and plan['corto_plazo']['casos'] == ['con']
    for f in feeders:
        c = ws.calibraciones['P'][f]
        sed = {s: v[0] for s, v in c['sed'].items()}
        fija = c['fijas'][0]['sed']
        propio = plan['corto_plazo']['factores_carga']['2'][fija]
        assert propio == pytest.approx(1.03 ** 2), 'el cliente fijo con su proyección (aquí, la del perfil)'
        escaladas = plan['corto_plazo']['factores']['2'][f]
        total = sum(v * plan['corto_plazo']['factores_carga']['2'].get(s, escaladas) for s, v in sed.items())
        assert total == pytest.approx(sum(sed.values()) * 1.03 ** 2), f'{f} llega a su máxima de 2028'
    assert [(x['anio'], x['rol']) for x in r['informes']] == [(2027, 'con_proyecto'), (2028, 'con_proyecto')]
    a = r['informes'][1]['alimentadores'][feeders[0]]
    assert a['objetivo_kw'] == pytest.approx(ws.calibraciones['P'][feeders[0]]['cabecera']['kw'] * 1.03 ** 2)
    assert a['lograda_kw'] == 1.0 and a['bloque_kw'] == pytest.approx(300.0) and a['fijas_kw'] > 0
    assert r['informes'][0]['alimentadores'][feeders[0]]['bloque_kw'] == pytest.approx(150.0)
    assert json.dumps(r), 'el resultado viaja en JSON'


def test_modelo_y_su_estado():
    """030:RF-21 (086:RF-166) — el modelo elegido con su estado: aceptada, validada o sin validar; sin proyección, nada."""
    from convertersmartgrid.presentacion.web import services

    assert services._modelo_de_la_proyeccion({'datos': None}) is None
    assert services._modelo_de_la_proyeccion({'datos': {'x': 1}, 'origen': 'proyeccion_aceptada', 'modelo': 'TFT'})['estado'] == 'aceptada'
    m = services._modelo_de_la_proyeccion({'datos': {'x': 1}, 'origen': 'sin_validar', 'modelo': 'TFT', 'validados': 2,
                                           'horizonte': 5})
    assert m == {'nombre': 'TFT', 'estado': 'sin validar', 'validados': 2, 'total': 5}

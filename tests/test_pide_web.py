"""Spec 024, T14: propuesta del PIDE, obras propias y decisiones del operador, desde la web."""
from __future__ import annotations

import json
import math

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('httpx2')

from fastapi.testclient import TestClient

from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios
from convertersmartgrid.aplicacion.pide_economia import propuesta_pide
from convertersmartgrid.presentacion.web import services
from convertersmartgrid.presentacion.web.app import create_app

PLAN = {'tasa_regulada': 0.12, 'tasa_privada': 0.12, 'vida_util_anios': 30, 'horizonte_anios': 20,
        'anios_pide': [4, 5, 6, 7], 'anios_horizonte': [4, 8], 'crecimiento_demanda_anual': 0.04,
        'pesos_art_15_3': {'subsanacion_calidad': 1, 'crecimiento_demanda': 1},
        'tarifas': {'MT3': {'energia_punta_kwh': 0.32, 'energia_fuera_punta_kwh': 0.28}}}
COSTOS = {'bancos': {'costo_unitario': 3500, 'unidad': 'Und', 'obras': 2, 'denominacion': 'Banco 300 kvar'},
          'nueva_terna': {'costo_unitario': 40000, 'unidad': 'Und', 'obras': 1, 'denominacion': 'Terna'}}


def _p(causa, elemento, valor, kv, alim='F1', tipo='tension'):
    return {'tipo': tipo, 'elemento': elemento, 'valor': valor, 'limite': 0.95, 'causa': causa,
            'evidencia': 'e', 'kv': kv, 'alimentador': alim}


INFORME = {'anios': [
    {'anio': 0, 'cabeceras_kw': {'F1': 1000.0}, 'vm_min': 0.90, 'problemas': [
        _p('caida_de_tension', 'B9', 0.90, 10.0), _p('caida_de_tension', 'B5', 0.93, 10.0),
        _p('caida_de_tension', 'S1_BT', 0.91, 0.38)]},
    {'anio': 4, 'cabeceras_kw': {'F1': 1170.0}, 'vm_min': 0.88, 'problemas': [
        _p('caida_de_tension', 'B9', 0.88, 10.0),
        _p('conductor_insuficiente', 'F1_L2.ElmLne', 104.0, None, tipo='cargabilidad')]}]}


def test_propuesta_del_pide_desde_el_diagnostico():
    """024:RF-45 / 024:RF-52 / 024:RF-59 / 024:RF-62 — del diagnóstico año a año a obras con su año,
    rubro, costo del CAPEX, prioridad y la obra que la construye; el banco va en la barra de media más baja.
    042:RF-155: la tensión en la barra de baja (S1_BT) no pide obra (usuario, 2026-12-10)."""
    p = propuesta_pide(INFORME, PLAN, costos=COSTOS, bancos_kvar={10.0: 300.0, 22.9: 450.0})
    por_alt = {o['alternativa']: o for o in p['obras']}
    banco = por_alt['bancos']
    assert banco['obra_011'] == {'clase': 'condensador', 'alimentador': 'F1', 'barra': 'B9',
                                 'q_kvar': 300.0, 'escalones': 1, 'casos': ['Con proyecto']}
    assert banco['anio'] == 4 and banco['rubro'] == 'mejoramiento' and banco['ci'] == 3500
    assert banco['caracter'] == 'general'
    assert 'nueva_sed' not in por_alt and all(o.get('elemento') != 'S1_BT' for o in p['obras'])
    assert sorted(o['prioridad'] for o in p['obras']) == list(range(1, len(p['obras']) + 1))
    assert p['formatos']['F09 Evaluación económica'] and p['formatos']['F12 Propuesta proyecto']


def test_el_orden_de_las_obras_no_cambia_al_pasar_a_la_moneda_de_trabajo():
    """025:RF-67 / 025:RF-77 (H4, condición del auditor): todo en soles, o tarifas y precio de compra en soles
    pasados a dólares con 3,5 y el CAPEX en dólares, dan las mismas obras en el mismo orden; solo cambia la
    escala del dinero."""
    from convertersmartgrid.aplicacion.pide_economia import plan_en_moneda_de_trabajo
    tc = 3.5
    plan_soles = {**PLAN, 'tarifas': {**PLAN['tarifas'], 'moneda': 'PEN'}, 'precio_compra_kwh': 0.70}
    costos_soles = {a: {**c, 'costo_unitario': c['costo_unitario'] * tc} for a, c in COSTOS.items()}
    en_soles = propuesta_pide(INFORME, plan_soles, costos=costos_soles, bancos_kvar={10.0: 300.0},
                              factor_carga=0.6, precio_compra_kwh=0.70, coym_pct_anual=2.0)
    plan_usd, avisos = plan_en_moneda_de_trabajo(plan_soles, moneda_trabajo='USD', tipo_cambio=tc)
    assert not avisos
    en_dolares = propuesta_pide(INFORME, plan_usd, costos=COSTOS, bancos_kvar={10.0: 300.0},
                                factor_carga=0.6, precio_compra_kwh=plan_usd['precio_compra_kwh'], coym_pct_anual=2.0)
    assert [(o['codigo'], o['prioridad']) for o in en_dolares['obras']] == \
        [(o['codigo'], o['prioridad']) for o in en_soles['obras']]
    # 072:RF-16 (H5): las obras sin costo en el libro quedan sin costo en las dos monedas, no en 0.
    assert [o['ci'] is None for o in en_dolares['obras']] == [o['ci'] is None for o in en_soles['obras']]
    assert [o['ci'] * tc for o in en_dolares['obras'] if o['ci'] is not None] == \
        pytest.approx([o['ci'] for o in en_soles['obras'] if o['ci'] is not None])


def test_sin_capex_se_dice():
    """024:RF-55 / 072:RF-16 (H5) — sin libro CAPEX las obras van sin costo, vacío y no 0, y se avisa."""
    p = propuesta_pide(INFORME, PLAN, costos={}, bancos_kvar=None)
    assert any('CAPEX' in a for a in p['avisos'])
    assert all(o['ci'] is None for o in p['obras'])
    assert next(o for o in p['obras'] if o['alternativa'] == 'bancos')['obra_011'] is None


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    with TestClient(create_app(tmp_path / 'web')) as c:
        yield c


def test_el_estudio_deja_sus_modulos_y_usa_la_confiabilidad_guardada(client, monkeypatch, tmp_path):
    """072:RF-1 / 072:RF-21 — con el año de la web salen los siete; sin él, se dice; F06 lee lo ya estudiado."""
    wid = client.post('/api/workspaces', json={'name': 'modulos'}).json()['id']
    ws = client.app.state.store.get(wid)
    perfil = {'planificacion': PLAN, 'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100},
              'empresa': 'Empresa de prueba'}
    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, project, feeders, action: {'feeders': ['F1'], 'project': project})
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, INFORME, tmp_path / 'pide.json'))
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    (ws.out_dir / 'estudio_sin_fiabilidad_x.json').write_text(json.dumps({'project': 'P', 'red': {'F1': {'saifi': 3.5}}}), encoding='utf-8')

    class Ctx:
        def log(self, _m):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    r = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'], implementar=False, anio_presentacion=2031)
    assert len(r['informes_planeamiento']) == 7 and all((ws.out_dir / f).is_file() for f in r['informes_planeamiento'])
    assert r['estudio']['anio_base'] == 2030
    assert not [h for h in r['huecos'] if h['formato'] == 'F06 Calidad suministro' and h['campo'] in (None, 'SAIFI')]
    assert 'hueco' in r['con_y_sin'], 'sin obras aplicadas, el motivo'
    sin = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'], implementar=False)
    assert sin['informes_planeamiento'] == [] and any('año de presentación' in a for a in sin['avisos'])


def test_pide_simula_y_aplica_solo_lo_que_funciona(client, monkeypatch, tmp_path):
    """024:RF-46 / 024:RF-47 / 024:RF-47b / 024:RF-47c / 024:RF-63 — las obras propias se simulan antes;
    solo las buenas se aplican solas en «Con proyecto» con su variación para deshacerlas; la
    que falla en la simulación queda con su motivo; se escriben los formatos."""
    wid = client.post('/api/workspaces', json={'name': 'pide'}).json()['id']
    ws = client.app.state.store.get(wid)
    perfil = {'planificacion': PLAN, 'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05,
                                                  'cargabilidad_max_pct': 100},
              'informes': {'norma': 'NTCSE'},
              'calibracion': {'bancos_kvar_por_tension': {'10': 300}}}
    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, project, feeders, action: {'feeders': ['F1'], 'project': project})
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    informe = {'anios': [dict(INFORME['anios'][0], problemas=INFORME['anios'][0]['problemas']
                              + [_p('caida_de_tension', 'C3', 0.92, 10.0, alim='F2')]),
                         INFORME['anios'][1]]}
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, informe, tmp_path / 'pide.json'))
    llamadas = []

    def obras(_ws, _ctx, project, feeders, ids, otro, *, simular):
        llamadas.append((simular, list(ids)))
        por_id = {o['id']: o for o in _ws.obras}
        if simular:   # el banco de F2 falla en la simulación
            return {'informe': {'obras': [{'obra': i + 1, 'error': 'no converge' if por_id[x]['alimentador'] == 'F2' else None}
                                          for i, x in enumerate(ids)]}}
        return {'informe': {'obras': [{'obra': i + 1, 'variacion': f'CSG obra {i + 1}'} for i in range(len(ids))]}}

    monkeypatch.setattr(services, 'obras_ejecutar', obras)

    class Ctx:
        def log(self, _m):
            pass

    r = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'])
    assert [(s, len(i)) for s, i in llamadas] == [(True, 2), (False, 1)]
    assert [x['alternativa'] for x in r['implementadas']] == ['bancos']
    assert 'CSG obra 1' in r['implementadas'][0]['aviso']
    f2 = next(o for o in r['obras'] if o['alimentador'] == 'F2')
    assert 'simulación' in f2['motivo_sin_obra']
    assert not any(o['alimentador'] == 'F2' for o in ws.obras)
    # Nunca en el «Caso base» ni en «Sin proyecto», donde está lo manual del operador.
    assert all(o['obra_011']['casos'] == ['Con proyecto'] for o in r['obras'] if o['obra_011'])
    assert (ws.out_dir / r['formatos']).is_file()


def test_decisiones_del_operador(client):
    """024:RF-48 — la decisión sobre una propuesta queda registrada para aprender; solo
    aceptada, rechazada o modificada."""
    wid = client.post('/api/workspaces', json={'name': 'd'}).json()['id']
    r = client.post(f'/api/workspaces/{wid}/pide/decision',
                    json={'project': 'P', 'codigo': 'AL01', 'decision': 'rechazada', 'comentario': 'caro'})
    assert r.status_code == 200 and r.json()['decision'] == 'rechazada'
    assert BuferEpisodios().decisiones()[-1]['codigo'] == 'AL01'
    assert client.post(f'/api/workspaces/{wid}/pide/decision',
                       json={'project': 'P', 'codigo': 'X', 'decision': 'quizas'}).status_code >= 400


def test_072_rf139_el_pide_deja_el_anexo_con_los_formatos_03_y_04_por_sistema_y_la_tabla_3(client, monkeypatch, tmp_path):
    """072:RF-131 / 072:RF-139 — el PIDE de la web deja junto a sus formatos el libro del Anexo: los Formatos N° 03 y 04
    con la cabecera Empresa, Sistema y Sector y su nota, la Tabla N° 3, el N° 02 y los huecos con su motivo."""
    from openpyxl import load_workbook

    wid = client.post('/api/workspaces', json={'name': 'anexo'}).json()['id']
    ws = client.app.state.store.get(wid)
    perfil = {'planificacion': PLAN, 'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05,
                                                  'cargabilidad_max_pct': 100},
              'empresa': 'Empresa de prueba'}
    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, project, feeders, action: {'feeders': ['F1'], 'project': project})
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, INFORME, tmp_path / 'pide.json'))

    class Ctx:
        def log(self, _m):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    r = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'], implementar=False)
    assert r.get('anexo'), 'el libro del Anexo'
    libro = load_workbook(ws.out_dir / r['anexo'], read_only=True)
    assert {'Tabla 3', 'F02 Anexo', 'Características', 'F03 Anexo', 'F04 Anexo', 'Huecos del Anexo'} <= set(libro.sheetnames)
    f03 = [list(f) for f in libro['F03 Anexo'].iter_rows(values_only=True)]
    assert f03[0][:3] == ['Empresa', 'Nombre:', 'Empresa de prueba']
    assert f03[1][0] == 'Sistema Eléctrico' and f03[3][1] == 'F1'
    assert any(f and f[0] and str(f[0]).startswith('Nota: Los datos corresponden al escenario de máxima demanda') for f in f03)

INFORME_T57 = {
    'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 1000.0}, 'vm_min': 0.97, 'problemas': [],
               'sed_bt': [{'sed': 'S1', 'alimentador': 'F1', 'kv': 0.38, 'vm': 0.97}]}],
    'red_anio_00': {'tramos': [{'alimentador': 'F1', 'tramo': 'L1', 'distancia_km': 0.0, 'p_kw': 1000.0,
                                'q_kvar': 400.0, 'cargabilidad_pct': 60.0},
                               {'alimentador': 'F1', 'tramo': 'L2', 'distancia_km': 1.5, 'p_kw': 600.0,
                                'q_kvar': 200.0, 'cargabilidad_pct': 120.0}],
                    'sed': {'S1': {'alimentador': 'F1', 'p_kw': 30.0, 'q_kvar': 10.0}},
                    'trafos': {'TR_S1': {'alimentador': 'F1', 'perdidas_kw': 0.9}}},
    'contingencias': [{'elemento': 'L1', 'alimentador': 'F1', 'converge': True, 'vm_min_pu': 0.88,
                       'cargabilidad_max_pct': 90.0, 'kw_sin_atender': 400.0}]}


def test_072_rf180_el_pide_de_la_web_pide_el_n1_y_deja_el_diagnostico_de_lo_existente(client, monkeypatch, tmp_path):
    """072:RF-180 / 072:RF-181 / 072:RF-182 / 072:RF-183 / 072:RF-184 / 072:RF-185 — el PIDE de la web pide a
    DIgSILENT el N-1 del año 00 (no con las obras) y deja en su libro del diagnóstico, con nombre propio, el perfil de
    P y Q, las contingencias juzgadas, la Tabla N° 3 del expediente VNR-GIS del espacio, el estado, la remodelación por
    fallas, la red de baja de cada SED y la Tabla N° 4; las fallas frecuentes llegan a la propuesta."""
    import types

    from openpyxl import load_workbook
    from test_pide_diagnostico_existente import DESC, _expediente

    from convertersmartgrid.adaptadores.vad import vnr_expediente as ve
    from convertersmartgrid.dominio.util import write_json_atomic

    wid = client.post('/api/workspaces', json={'name': 'existente'}).json()['id']
    ws = client.app.state.store.get(wid)
    plan = {**PLAN, 'umbral_fallas_anio': 2.0, 'fp_objetivo': 0.95, 'factor_perdidas': 0.3,
            'limites_emergencia': {'tension_min_pu': 0.90, 'cargabilidad_max_pct': 120, 'kw_sin_servir_max': 0}}
    perfil = {'planificacion': plan, 'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05,
                                                  'cargabilidad_max_pct': 100}, 'empresa': 'Empresa de prueba'}
    inv = ve.InventarioExpediente('h', 'prueba', tuple(_expediente()), anio_fijacion=2019,
                                  codigos={c: [{'descripcion': d}] for c, d in DESC.items()},
                                  seds_terceros=[{'codigo': 'T1', 'sistema': 'SE01', 'kva': 250.0, 'codigo_vnr': 'SC'}])
    write_json_atomic(ws.root / ve.EXPEDIENTE_VNR, ve.a_dict(inv))
    historico = {'reconocido': True, 'base': {'anios': 2.0, 'conteos': {'F1': {'linea': [9, 0, 10.0]}}}}
    planes = []

    def guion(_ws, _ctx, _nombre, plan_pf, **_k):
        planes.append(plan_pf)
        return 0, json.loads(json.dumps(INFORME_T57)), tmp_path / 'pide.json'

    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, project, feeders, action: {'feeders': ['F1'], 'project': project})
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, '_libro_empresa', lambda *_a, **_k: types.SimpleNamespace(historico=historico))

    class Ctx:
        def log(self, _m):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    r = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'], implementar=False)
    assert planes and planes[0].get('contingencias') is True
    assert str(r.get('anexo') or '').startswith('pide_diagnostico_'), r.get('anexo')
    libro = load_workbook(ws.out_dir / r['anexo'], read_only=True)
    hojas = {n: [list(f) for f in libro[n].iter_rows(values_only=True)] for n in libro.sheetnames}
    assert {'Perfil P y Q', 'Contingencias', 'Estado', 'Remodelación por fallas', 'Red BT por SED', 'Tabla 4',
            'F05 Anexo'} <= set(hojas)
    assert [f[1] for f in hojas['Perfil P y Q'][1:3]] == ['L1', 'L2']
    cont = {f[0]: f for f in hojas['Contingencias'][1:]}
    assert cont['L1'][2] is False and 'tensión' in cont['L1'][3]
    # El SE02 del expediente no tiene red de baja: el total de la empresa (Tabla N° 3) queda vacío y el sistema SE01
    # lleva lo suyo en su columna del Formato N° 02.
    f02 = hojas['F02 Anexo']
    col = f02[1].index('SE01')
    f02_se01 = {f[0]: f[col] for f in f02[4:]}
    assert f02_se01['BT Postes SP Concreto cantidad'] == 1 and f02_se01['SED Subterráneas Terceros kVA'] == 250
    tabla3 = {f[0]: f[1] for f in hojas['Tabla 3'][1:]}
    assert tabla3['BT Postes SP Concreto cantidad'] is None and tabla3['MT Redes Aéreas km'] is not None
    assert [f[0] for f in hojas['Red BT por SED'][1:]] == ['S1'] and hojas['Red BT por SED'][1][1] == pytest.approx(0.6)
    f04 = next(f for f in hojas['F04 Anexo'] if len(f) > 2 and f[2] == 'S1')
    assert f04[4] == pytest.approx(0.03) and f04[7] == pytest.approx(0.6)
    assert any(f[1] == 'F1 · linea' for f in hojas['Remodelación por fallas'][1:])
    assert any(o.get('rubro') == 'remodelacion' and o.get('elemento') == 'F1 · linea' for o in r['obras'])
    estado = {f[0]: f for f in hojas['Estado'][1:]}
    assert estado['SE01'][1] >= 3

def test_042_rf158_el_diagnostico_del_pide_trae_los_problemas_tecnicos(client, monkeypatch, tmp_path):
    """042:RF-158 (T111b, en el PIDE de la web): el libro del diagnóstico lleva la hoja «Problemas técnicos» con la
    ampacidad corregida por la temperatura del perfil y la capacidad de los transformadores del flujo; lo que el perfil
    no da (aquí, la vida útil por tipo) se cuenta como «sin juzgar», sin suponerlo."""
    import types

    from openpyxl import load_workbook

    wid = client.post('/api/workspaces', json={'name': 'tecnicos'}).json()['id']
    ws = client.app.state.store.get(wid)
    plan = {**PLAN, 't_ambiente_c': 40.0, 'conductor': {'t_max_c': 75.0, 't_ref_c': 25.0},
            'transformador_max_pct': 100.0}
    perfil = {'planificacion': plan, 'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05,
                                                  'cargabilidad_max_pct': 100}, 'empresa': 'Empresa de prueba'}
    informe = json.loads(json.dumps(INFORME_T57))
    # L1 lleva 300 A en un conductor de 340 A a 25 °C: a 40 °C admite 340·√(35/50) ≈ 284 A y se pasa; L2 no.
    informe['red_anio_00']['tramos'][0].update(corriente_a=300.0, inom_a=340.0)
    informe['red_anio_00']['tramos'][1].update(corriente_a=100.0, inom_a=340.0)
    informe['red_anio_00']['trafos']['TR_S1'].update(kva=100.0, carga_kva=130.0)

    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, project, feeders, action: {'feeders': ['F1'], 'project': project})
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, informe, tmp_path / 'pide.json'))
    monkeypatch.setattr(services, '_libro_empresa', lambda *_a, **_k: types.SimpleNamespace(historico=None))

    class Ctx:
        def log(self, _m):
            pass

        def __getattr__(self, _n):
            return lambda *a, **k: None

    r = services.pide_ejecutar(ws, Ctx(), 'P', ['F1'], implementar=False)
    libro = load_workbook(ws.out_dir / r['anexo'], read_only=True)
    filas = [list(f) for f in libro['Problemas técnicos'].iter_rows(values_only=True)]
    por = {(f[0], f[1]): f for f in filas[1:]}
    assert ('ampacidad', 'L1') in por and ('ampacidad', 'L2') not in por
    assert por[('ampacidad', 'L1')][3] == pytest.approx(340.0 * math.sqrt(35 / 50), abs=1e-3)
    assert por[('capacidad', 'TR_S1')][2] == pytest.approx(130.0)

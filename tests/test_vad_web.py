"""Spec 108, T29 y T39 a T42 — el estudio del VAD en la web, con sus rutas para la pestaña «Estudio VAD» (108:RF-26,
RF-35 a RF-43).

El detalle del estudio (su armado, sus observaciones, lo que pueden afectar y sus salidas), las observaciones del
regulador (registrar y responder) y el Informe Definitivo como trabajo. Sin datos de ninguna empresa: el perfil es
sintético y el caso, un JSON vacío.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from convertersmartgrid.presentacion.web import services

TDR = 'rcd-174-2025-os-cd'


@pytest.fixture
def web_vad(tmp_path, monkeypatch):
    import convertersmartgrid.dominio.perfil_empresa as perfil_empresa
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setattr(perfil_empresa, 'cargar_perfil',
                        lambda *a, **k: perfil_empresa.PerfilEmpresa(nombre='Distribuidora Sintética Norte'))
    for nombre, valor in (('CSG_ASISTENTE_DATA', tmp_path / 'asistente'), ('CSG_TWIN_DATA', tmp_path / 'gemelo'),
                          ('CSG_WEB_FRONTEND', tmp_path / 'sin_front'), ('CSG_ML_GPU_LOCK', tmp_path / 'gpu.lock'),
                          ('CSG_NORMATIVA_USUARIO', tmp_path / 'capa_normativa')):
        monkeypatch.setenv(nombre, str(valor))
    monkeypatch.setattr(services, '_asistente_modelos', lambda: (None, None))
    app = create_app(tmp_path / 'web')
    with TestClient(app) as cliente:
        yield cliente, app


def _esperar(cliente, trabajo: dict) -> dict:
    limite = time.monotonic() + 120
    while time.monotonic() < limite:
        r = cliente.get(f"/api/jobs/{trabajo['id']}").json()
        if r['status'] in ('done', 'failed', 'cancelled', 'parcial'):
            return r
        time.sleep(0.05)
    pytest.fail('la cola no terminó')


def _estudio(cliente) -> tuple[str, str]:
    wid = cliente.post('/api/workspaces').json()['id']
    r = cliente.post(f'/api/workspaces/{wid}/vad/estudios', json={'grupo': 1, 'version_tdr': TDR})
    assert r.status_code == 200, r.text
    return wid, r.json()['id']


def _destino_tabla(cliente, wid: str, eid: str) -> dict:
    """Una tabla del registro que una observación puede afectar, del detalle del estudio."""
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}')
    assert d.status_code == 200, d.text
    tablas = [x for x in d.json().get('destinos', []) if x['tipo'] == 'tabla']
    assert tablas, d.json().get('aviso_destinos')
    return tablas[0]


def test_108_rf26_el_detalle_dice_el_estudio_su_armado_sus_destinos_y_sus_salidas(web_vad):
    """108:RF-26 — el detalle trae el estudio y, tras armar, su manifiesto con el estado por sistema, lo que puede
    afectar una observación (tablas del registro y formatos del anexo 2) y las salidas con rutas del espacio; un
    estudio que no existe da 404."""
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}')
    assert d.status_code == 200, d.text
    d = d.json()
    assert d['estudio']['id'] == eid and d['armado'] is None and d['observaciones'] == [] and d['pendientes'] == []
    tipos = {x['tipo'] for x in d['destinos']}
    assert {'tabla', 'formato'} <= tipos, d['aviso_destinos']
    caso = [('files', ('sistemas.json', json.dumps({'sistemas': {'S1': {'anexo2': 'a.json'}}}).encode(), 'application/json')),
            ('files', ('a.json', b'{}', 'application/json'))]
    trabajo = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar', files=caso)
    assert trabajo.status_code == 202, trabajo.text
    assert _esperar(cliente, trabajo.json())['status'] == 'done'
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    assert d['armado']['terminado'] is True and set(d['armado']['sistemas']) == {'S1'}
    assert f'vad/{eid}/manifiesto.json' in d['salidas']
    assert all(not s.startswith(('/', '.')) and '\\' not in s and f'vad/{eid}/caso/' not in s for s in d['salidas'])
    assert cliente.get(f'/api/workspaces/{wid}/vad/no-existe').status_code == 404


def test_108_rf26_las_observaciones_se_registran_y_se_responden_por_la_web(web_vad):
    """108:RF-26 — una observación con un destino del estudio se registra pendiente; repetida o con un destino que el
    estudio no tiene da 422; su respuesta con sustento la deja respondida, y un cambio en lo que no afecta da 422;
    responder una que no existe da 404."""
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    destino = _destino_tabla(cliente, wid, eid)
    obs = {'numero': '1', 'fecha': '2041-03-01', 'texto': 'Sustente la tabla.', 'afecta': [destino]}
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/observaciones', json=obs)
    assert r.status_code == 200 and r.json() == {'numero': '1', 'estado': 'pendiente'}, r.text
    assert cliente.post(f'/api/workspaces/{wid}/vad/{eid}/observaciones', json=obs).status_code == 422
    ajena = {**obs, 'numero': '2', 'afecta': [{'tipo': 'tabla', 'id': 'no-existe-en-el-registro'}]}
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/observaciones', json=ajena)
    assert r.status_code == 422 and 'no tiene' in r.json()['detail']
    assert cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()['pendientes'] == ['1']
    ruta = f'/api/workspaces/{wid}/vad/{eid}/observaciones/1/respuesta'
    r = cliente.post(ruta, json={'respuesta': 'Se sustenta.', 'sustento': 'Anexo X', 'cambios': {'tabla otra': 'x'}})
    assert r.status_code == 422
    r = cliente.post(ruta, json={'respuesta': 'Se sustenta.', 'sustento': 'Anexo X'})
    assert r.status_code == 200 and r.json() == {'numero': '1', 'estado': 'respondida'}, r.text
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    assert d['pendientes'] == [] and d['observaciones'][0]['sustento'] == 'Anexo X'
    assert cliente.post(f'/api/workspaces/{wid}/vad/{eid}/observaciones/9/respuesta',
                        json={'respuesta': 'a', 'sustento': 'b'}).status_code == 404


def test_108_rf26_el_informe_definitivo_es_un_trabajo_con_sus_huecos_nombrados(web_vad, tmp_path):
    """108:RF-26 — con una observación sin responder, o respondida sin decir qué cambió en lo que afecta, el Informe
    Definitivo da 422 antes de encolar; con la respuesta completa se arma como trabajo: cada documento del registro con
    su fichero o con el motivo de su hueco, nunca vacío en silencio, y el detalle lo enseña con las rutas del espacio
    para descargarlo."""
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    destino = _destino_tabla(cliente, wid, eid)
    cliente.post(f'/api/workspaces/{wid}/vad/{eid}/observaciones',
                 json={'numero': '1', 'fecha': '2041-03-01', 'texto': 'Sustente.', 'afecta': [destino]})
    ruta = f'/api/workspaces/{wid}/vad/{eid}/informe-definitivo'
    r = cliente.post(ruta)
    assert r.status_code == 422 and '1: sin respuesta' in r.json()['detail']
    respuesta = f'/api/workspaces/{wid}/vad/{eid}/observaciones/1/respuesta'
    cliente.post(respuesta, json={'respuesta': 'Hecho.', 'sustento': 'S'})
    r = cliente.post(ruta)
    assert r.status_code == 422 and 'no dice qué cambió' in r.json()['detail']
    afectado = f"{destino['tipo']} {destino['id']}"
    cliente.post(respuesta, json={'respuesta': 'Hecho.', 'sustento': 'S', 'cambios': {afectado: 'no cambia: ya cumplía'}})
    r = cliente.post(ruta)
    assert r.status_code == 202 and r.json()['kind'] == 'vad_informe_definitivo', r.text
    fin = _esperar(cliente, r.json())
    assert fin['status'] == 'done', fin.get('error')
    docs = fin['result']['documentos']
    assert docs and all(d['ruta'] or d['motivo'] for d in docs)
    assert any(d['ruta_relativa'] for d in docs), 'al menos la respuesta a las observaciones se escribe'
    assert fin['result']['huecos'], 'sin los contenidos del estudio, sus documentos salen como huecos nombrados'
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    assert d['informe_definitivo']['documentos'] == docs
    assert any(s.startswith(f'vad/{eid}/informe_definitivo/') and s.endswith('.docx') for s in d['salidas'])


def test_108_rf26_el_caso_en_zip_queda_en_la_empresa_y_sirve_para_el_siguiente_armado(web_vad):
    """108:RF-26 con 109:RF-25 — el caso subido como .zip se registra en las fuentes de la empresa (clase «vad_caso») y
    arma; un segundo armado sin fichero toma el vigente de la empresa; sin ninguno, 400 con lo que falta."""
    import io
    import zipfile

    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    ruta = f'/api/workspaces/{wid}/vad/{eid}/armar'
    r = cliente.post(ruta, data={})
    assert r.status_code == 400 and 'vad_caso' in r.json()['detail']
    paquete = io.BytesIO()
    with zipfile.ZipFile(paquete, 'w') as z:
        z.writestr('sistemas.json', json.dumps({'sistemas': {'S1': {'anexo2': 'a.json'}}}))
        z.writestr('a.json', '{}')
    r = cliente.post(ruta, files=[('files', ('caso.zip', paquete.getvalue(), 'application/zip'))])
    assert r.status_code == 202, r.text
    assert _esperar(cliente, r.json())['status'] == 'done'
    fuentes = cliente.get(f'/api/workspaces/{wid}/fuentes', params={'clase': 'vad_caso'}).json()['fuentes']
    assert [f['nombre'] for f in fuentes] == ['caso.zip'] and fuentes[0]['vigente']
    r = cliente.post(ruta, data={})
    assert r.status_code == 202, r.text
    assert _esperar(cliente, r.json())['status'] == 'done'


# --- T39 a T42: el procedimiento del TdR desde la biblioteca y el espacio (108:RF-35 a RF-43) ------------------------

RAIZ = Path(__file__).resolve().parents[1]
ACTO_ANEXO = 'tdr-vad-2026-anexo-r033'


def _registrado(grupo: int) -> str:
    from convertersmartgrid.aplicacion import biblioteca_normativa as bn
    return str(bn.cargar_biblioteca(raiz=RAIZ, capa_usuario=RAIZ / 'no-existe').regla(f'vad.grupo.{grupo}.periodo')
               .regla.valor)


def test_108_rf35_rf36_el_estudio_se_crea_con_el_periodo_de_su_grupo(web_vad):
    """108:RF-35, 108:RF-36 — sin periodo, el estudio toma el de la regla de su grupo en el TdR elegido; un periodo
    distinto del registrado o un grupo que el TdR no registra dan 422 nombrando la regla."""
    cliente, _app = web_vad
    wid = cliente.post('/api/workspaces').json()['id']
    ruta = f'/api/workspaces/{wid}/vad/estudios'
    r = cliente.post(ruta, json={'grupo': 1, 'version_tdr': ACTO_ANEXO})
    assert r.status_code == 200, r.text
    assert r.json()['periodo'] == _registrado(1) and r.json()['version_tdr'] == ACTO_ANEXO
    r = cliente.post(ruta, json={'grupo': 2, 'periodo': '2041-2045', 'version_tdr': ACTO_ANEXO})
    assert r.status_code == 422 and 'vad.grupo.2.periodo' in r.json()['detail'] and _registrado(2) in r.json()['detail']
    r = cliente.post(ruta, json={'grupo': 9, 'version_tdr': ACTO_ANEXO})
    assert r.status_code == 422 and 'vad.grupo.9.periodo' in r.json()['detail']


def test_108_rf37_rf38_las_opciones_del_tdr_salen_de_la_biblioteca(web_vad, tmp_path):
    """108:RF-37, 108:RF-38 — ``GET …/vad/opciones`` da los TdR de la biblioteca con sus grupos, periodos y citas, y las
    etapas registradas; una regla de grupo de la capa del usuario aparece sin tocar el código."""
    cliente, _app = web_vad
    wid = cliente.post('/api/workspaces').json()['id']
    r = cliente.get(f'/api/workspaces/{wid}/vad/opciones')
    assert r.status_code == 200, r.text
    o = r.json()
    assert [t['acto'] for t in o['tdr']] == [ACTO_ANEXO]
    assert [(g['grupo'], g['periodo']) for g in o['tdr'][0]['grupos']] == [(1, _registrado(1)), (2, _registrado(2))]
    assert all(g['cita'] for g in o['tdr'][0]['grupos'])
    assert [e['numeral'] for e in o['etapas']] == ['4.1.1', '4.1.2', '4.1.3', '4.1.4'] and o['hueco_etapas'] == ''
    capa = tmp_path / 'capa_normativa'
    capa.mkdir(exist_ok=True)
    (capa / 'grupo3.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'amplia': ACTO_ANEXO, 'reglas': [
        {'clave': 'vad.grupo.3.periodo', 'valor': '2061-2065', 'articulo_o_anexo': 'Cuadro sintético', 'lineas': '3',
         'cita_literal': '«grupo 3»'}]}), encoding='utf-8')
    o = cliente.get(f'/api/workspaces/{wid}/vad/opciones').json()
    assert [g['grupo'] for g in o['tdr'][0]['grupos']] == [1, 2, 3]
    r = cliente.post(f'/api/workspaces/{wid}/vad/estudios', json={'grupo': 3, 'version_tdr': ACTO_ANEXO})
    assert r.status_code == 200 and r.json()['periodo'] == '2061-2065', r.text


def test_108_rf40_rf41_rf42_rf43_la_empresa_modelo_se_arma_desde_el_espacio(web_vad):
    """108:RF-40 a RF-43 — ``origen=espacio`` arma con los sistemas de la red convertida del espacio: sin red, 422 antes
    de encolar; con red, el trabajo termina con un sistema por sistema eléctrico, y el detalle trae las fuentes de cada
    formato y paso y las cuatro etapas con su estado y lo que falta."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    cliente, app = web_vad
    wid, eid = _estudio(cliente)
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    assert [e['estado'] for e in d['procedimiento']['etapas']] == ['sin_empezar'] * 4
    # 108:RF-82: el detalle trae los plazos del numeral 10; sin observaciones, el definitivo sin fecha.
    assert d['plazos']['informe'] and d['plazos']['definitivo'] is None and d['plazos']['cita'], d['plazos']
    ruta = f'/api/workspaces/{wid}/vad/{eid}/armar'
    r = cliente.post(ruta, data={'origen': 'espacio'})
    assert r.status_code == 422 and 'red convertida' in r.json()['detail'], r.text
    espacio = Path(app.state.store.get(wid).root)
    fe.guardar_red(espacio, fuente='vnr', empresa='Distribuidora Sintética Norte', alimentadores=['A1', 'A2', 'B1'],
                   canonical={'systems': [{'system_id': 'S1'}, {'system_id': 'S2'}],
                              'feeders': [{'feeder_id': 'A1', 'system_id': 'S1'}, {'feeder_id': 'A2', 'system_id': 'S1'},
                                          {'feeder_id': 'B1', 'system_id': 'S2'}]})
    r = cliente.post(ruta, data={'origen': 'espacio'})
    assert r.status_code == 202, r.text
    fin = _esperar(cliente, r.json())
    assert fin['status'] == 'done', fin.get('error')
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    assert set(d['armado']['sistemas']) == {'S1', 'S2'}
    formatos = {f['id']: f for f in d['fuentes']['formatos']}
    assert formatos['A-I-1']['estado'] == 'falta_fuente' and 'sicodi' in formatos['A-I-1']['motivo']
    etapas = d['procedimiento']['etapas']
    assert [e['numero'] for e in etapas] == ['I', 'II', 'III', 'IV']
    assert all(e['estado'] in ('incompleta', 'completa') and e['numeral'] for e in etapas)
    assert etapas[0]['estado'] == 'incompleta' and etapas[0]['falta']
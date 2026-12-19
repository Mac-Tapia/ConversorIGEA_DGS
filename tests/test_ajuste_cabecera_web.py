"""Spec 006: la API del ajuste a la máxima de cabecera (plan y trabajo de DIgSILENT).

El guion de DIgSILENT se sustituye por uno falso que devuelve el plan recibido: aquí se
prueba qué manda la web (objetivo, clientes, kVA de respaldo) y que corre en el carril
``powerfactory``. El guion de verdad se prueba en ``test_ajuste_cabecera_guion.py``.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

pytest.importorskip('fastapi')
pytest.importorskip('httpx2')
pytest.importorskip('python_calamine')
pytest.importorskip('openpyxl')

from fastapi.testclient import TestClient  # noqa: E402

from apoyo import esperar_trabajo  # noqa: E402
from convertersmartgrid.presentacion.web import services  # noqa: E402
from convertersmartgrid.presentacion.web.app import create_app  # noqa: E402
from test_demanda_medida_web import CABECERA, CLIENTES, _subir, _xlsx  # noqa: E402

GUION_FALSO = '''
import argparse, json
from pathlib import Path
p = argparse.ArgumentParser()
p.add_argument('--plan', action='append'); p.add_argument('--output-json', action='append')
p.add_argument('--simular', action='store_true'); p.add_argument('--cancel-file')
a = p.parse_args()
# Como el guion real: la primera línea sale con DIgSILENT ya conectado (005:RF-21).
print('Conectado a DIgSILENT como prueba.', flush=True)
# 021:RF-54: un proceso con todos los planes del proyecto.
for ruta_plan, ruta_salida in zip(a.plan, a.output_json):
  plan = json.loads(Path(ruta_plan).read_text(encoding='utf-8'))
  informe = {'modo': 'simular' if a.simular else 'aplicar', 'cuadrado': not a.simular,
             'recibido': plan}
  if not a.simular:
      informe.update(sed=[{'sed': 'S1', 'despues': {'kw': 40.0, 'kvar': 9.0}}],
                     escenario='Sin proyecto', escenarios=[{'escenario': 'Sin proyecto'}])
  if plan['project'] == 'SOBRE':
      # Spec 020: una fija sobrecargada con propuesta (S1) y otra sin ella (S2).
      informe['fijas_sobre_su_transformador'] = [
          {'sed': 'S1', 'carga_pct': 306.0, 'transformadores': [{'transformador': 'TR_S1'}],
           'propuesta': {'kva': 400, 'unidades': 1, 'tipo_nuevo': 'TR_400kVA_X_10-380V_DYN11'}},
          {'sed': 'S2', 'carga_pct': 150.0, 'transformadores': [],
           'propuesta': {'kva': None, 'motivo': 'la SED no tiene transformador en DIgSILENT'}}]
      if plan.get('transformadores'):
          informe['transformadores_implementados'] = {'cambios': plan['transformadores'],
                                                      'omitidas': []}
          informe['fijas_sobre_su_transformador'] = informe['fijas_sobre_su_transformador'][1:]
  if plan['project'] == 'SIN_KVA':
      informe = {'error': '1 SED sin potencia instalada: S9. Corríjalas antes de ajustar.'}
  if plan['project'] == 'FALLA_A1' and plan['feeder'] == 'A1':
      informe = {'error': 'A1 no tiene ElmFeeder con cabecera en el proyecto.'}
  if plan['project'] == 'ESPERAR_CANCELACION':
      import time
      limite = time.time() + 20
      while not Path(a.cancel_file).exists() and time.time() < limite:
          time.sleep(0.05)
      informe['cancelado'] = True
  if plan['project'] == 'RETOMA':
      # 028:RF-51, RF-57: como el de verdad, con su objetivo; cancelado, deja el factor del último flujo bueno, y con la
      # retoma en el plan termina sin esperar.
      informe.update(objetivo=plan['objetivo'], criterio_fijas=plan.get('criterio_fijas'))
      if not plan.get('retoma'):
          import time
          limite = time.time() + 20
          while not Path(a.cancel_file).exists() and time.time() < limite:
              time.sleep(0.05)
          informe.update(cancelado=True, cuadrado=False, factor_escala=1.25)
  Path(ruta_salida).write_text(json.dumps(informe), encoding='utf-8')
  informe_listo = True
'''

SUMINISTROS = {'s': [['Suministro', 'Suministro Act', 'SED', 'RADIAL'], [11, 9011, 'E1', 'A1'],
                     [12, 9012, 'E2', 'A2']]}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    from convertersmartgrid.aplicacion.demanda_medida import ClientPeriodEvidence
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding

    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    guion = tmp_path / 'ajuste_falso.py'
    guion.write_text(GUION_FALSO, encoding='utf-8')
    monkeypatch.setattr(services, '_require_pf', lambda: (tmp_path, sys.executable))
    monkeypatch.setattr(services, '_script', lambda _nombre: guion)
    monkeypatch.setattr(services, 'pf_subprocess_env', lambda _d: None)
    # Spec 015: el «Caso base» de cada alimentador, verificado.
    monkeypatch.setattr('convertersmartgrid.adaptadores.powerfactory_binding.caso_base_verificado',
                        lambda _ws, _project, _feeders: {})
    monkeypatch.setattr(
        'convertersmartgrid.adaptadores.powerfactory_binding.require_project_binding',
        lambda _ws, project, feeders: PowerFactoryProjectBinding(
            project=project, folder='ConverterSmartGrid', source_run_id='legacy-test-run',
            source_mode='txt', source_fingerprint='f' * 64, feeders=tuple(feeders),
            dgs_sha256={f: 'd' * 64 for f in feeders}, native_inventory_sha256='n' * 64,
            native_reread={'status': 'VERIFICADO_PERSISTENCIA'}, accepted_at=1.0,
        ),
    )
    monkeypatch.setattr(
        services, 'periodo_clientes_activo',
        lambda ws: ClientPeriodEvidence(
            status='CLIENT_PERIOD_VERIFIED' if ws.demanda.get('clientes') else 'NO_CLIENT_BOOK',
            period='2026-07' if ws.demanda.get('clientes') else None,
            file='clientes-prueba.xlsx' if ws.demanda.get('clientes') else None,
            sheet='resumen', fingerprint='c' * 64 if ws.demanda.get('clientes') else None,
            period_origin='fixture' if ws.demanda.get('clientes') else None,
            warning=None if ws.demanda.get('clientes') else
            'Sin libro de clientes importantes: todas las SED se escalan por kVA.',
        ),
    )
    with TestClient(create_app(tmp_path / 'web', host='127.0.0.1')) as c:
        yield c


def _maxima(client, medidores=(('A1', 'M1'),)):
    """Espacio con la cabecera subida y la máxima buscada; devuelve (wid, trabajo)."""
    wid = client.post('/api/workspaces').json()['id']
    r = client.post(f'/api/workspaces/{wid}/demanda/cabecera',
                    files=[('files', ('SISTEMA A.xlsx', _xlsx(CABECERA)))])
    assert r.status_code == 200
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={'medidores': [
        {'alimentador': a, 'medidor': m} for a, m in medidores]}).json()
    estado = esperar_trabajo(client, job)
    assert estado['status'] == 'done', estado
    return wid, job['id']


def _plan(client, wid, job_id, **kw):
    body = {'project': 'P', 'job_id': job_id, **kw}
    return client.post(f'/api/workspaces/{wid}/demanda/ajuste/plan', json=body)


def test_objetivo_es_la_maxima_de_la_tabla(client):
    """006:RF-1 — el objetivo es el kW y el kVAR que dio el trabajo de la máxima."""
    wid, job = _maxima(client)
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['feeder'] == 'A1'
    # 004:RF-112: la media de la hora 104–107 kW, la misma que la fila de la tabla (028:RF-44).
    assert body['objetivo']['kw'] == 105.5 and body['objetivo']['kvar'] == 10.0
    assert body['tolerancia'] == 0.01
    assert any('suministros' in a for a in body['avisos'])
    assert any('fuente canónica activa' in a.lower() for a in body['avisos'])


def test_varios_medidores_hay_que_elegir(client):
    """006:RF-2 — con varios medidores no se ajusta hasta elegir el de la cabecera."""
    wid, job = _maxima(client, (('A1', 'M1'), ('A1', 'M2')))
    r = _plan(client, wid, job)
    assert r.status_code == 400 and 'elija el medidor' in r.json()['detail']
    r = _plan(client, wid, job, medidor='M1')
    assert r.status_code == 200 and r.json()['objetivo']['kw'] == 105.5
    # M2 solo trae kW: sin kVAR ni FP no hay objetivo (RF-3).
    assert _plan(client, wid, job, medidor='M2').status_code == 400


def test_medidor_sin_maxima_no_se_ajusta(client):
    """006:RF-3 — un medidor sin máxima no da objetivo."""
    wid, job = _maxima(client, (('A1', 'NO'),))
    r = _plan(client, wid, job)
    assert r.status_code == 400 and 'NO' in r.json()['detail']


def test_trabajo_ajeno_o_inexistente(client):
    """006:RF-1 — solo la máxima buscada en este espacio."""
    wid, job = _maxima(client)
    otro = client.post('/api/workspaces').json()['id']
    assert _plan(client, otro, job).status_code == 404
    assert _plan(client, wid, 'no-existe').status_code == 404


@pytest.mark.parametrize('tol', [0.0, 0.0005, 0.2, -1])
def test_tolerancia_fuera_de_rango(client, tol):
    """006:RF-11 — la tolerancia va del 0,1 % al 10 %; fuera de eso, 422."""
    wid, job = _maxima(client)
    assert _plan(client, wid, job, tolerancia=tol).status_code == 422


def test_clientes_del_alimentador_van_al_plan(client):
    """006:RF-5 — el plan lleva los clientes cruzados de ese alimentador, no los demás."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', CLIENTES)
    body = _plan(client, wid, job).json()
    assert body['n_clientes'] == 1
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{body['token']}/simular").json()
    plan = esperar_trabajo(client, trabajo)['result']['informe']['recibido']
    assert [c['codigo'] for c in plan['clientes']] == ['11']


@pytest.mark.parametrize('ambiguo', [False, True])
def test_plan_usa_pertenencia_de_fuente_y_rechaza_ambiguedad(client, monkeypatch, ambiguo):
    """038:RF-5, 038:RF-8 — el plan usa la red antes del filtro y no omite una fija ambigua."""
    from types import SimpleNamespace

    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', {'s': [
        ['Suministro', 'SED', 'RADIAL'], [11, 'E1', 'ANTERIOR'],
    ]})
    _subir(client, wid, 'clientes', CLIENTES)
    cargas = {('SEC_2010_1_E1', 'DEV_2010_1_E1'): {'CustomerNumber': 'CUST_2010_1_E1'}}
    owners = {'SEC_2010_1_E1': 'NET_2030_1_A1'}
    if ambiguo:
        cargas[('SEC_2010_2_E1', 'DEV_2010_2_E1')] = {'CustomerNumber': 'CUST_2010_2_E1'}
        owners['SEC_2010_2_E1'] = 'NET_2030_2_B2'
    client.app.state.store.get(wid).dataset = SimpleNamespace(customer_loads=cargas, section_owner=owners)
    monkeypatch.setattr(services, '_kva_de_la_entrada', lambda *_: ({}, ''))
    r = _plan(client, wid, job)
    if ambiguo:
        assert r.status_code == 400 and 'ASIGNACION_SED_AMBIGUA' in r.json()['detail']
    else:
        assert r.status_code == 200 and r.json()['n_clientes'] == 1
        ws = client.app.state.store.get(wid)
        path = next(ws.plans_dir.glob(f"ajuste_cabecera_{r.json()['token']}*.json"))
        plan = json.loads(path.read_text(encoding='utf-8'))
        assert plan['clientes'][0]['radial'] == 'A1'
        assert plan['clientes'][0]['radial_libro'] == 'ANTERIOR'


def test_el_plan_lleva_el_fp_de_las_escaladas_del_perfil(client, tmp_path, monkeypatch):
    """015:RF-53 / 015:RF-54 / 015:RF-55 / 015:RF-57 — con el perfil de una distribuidora real el plan
    lleva 0,98 para las escaladas y las fijas siguen con su EA/ERI; sin perfil, nada; con
    un valor imposible no se prepara y se dice cuál."""
    import json as _json

    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', CLIENTES)

    def plan_recibido():
        token = _plan(client, wid, job).json()['token']
        trabajo = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular').json()
        return esperar_trabajo(client, trabajo)['result']['informe']['recibido']

    assert plan_recibido()['factor_potencia_cargas'] is None
    perfil = tmp_path / 'perfil_empresa.json'
    perfil.write_text(_json.dumps({'perfil': 'electro_dunas'}), encoding='utf-8')
    monkeypatch.setenv(VARIABLE_RUTA, str(perfil))
    plan = plan_recibido()
    assert plan['factor_potencia_cargas'] == 0.98
    assert all(d['metodo'] == 'ERI/EA' for f in plan['fixed_load_evidence']
               for d in f['derivaciones']), 'las fijas siguen con su EA/ERI'
    perfil.write_text(_json.dumps({'calibracion': {'factor_potencia_cargas': 1.5}}),
                      encoding='utf-8')
    r = _plan(client, wid, job)
    assert r.status_code >= 400 and 'factor_potencia_cargas' in r.text and '1.5' in r.text


def test_clientes_desmarcados_van_aparte(client):
    """006:RF-26 — el Nis desmarcado no suma a su SED: va al plan en ``desconectados``."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', CLIENTES)
    body = _plan(client, wid, job, desconectados=['11']).json()
    assert body['ajustes'][0]['n_clientes'] == 0 and body['ajustes'][0]['n_desconectados'] == 1
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{body['token']}/simular").json()
    plan = esperar_trabajo(client, trabajo)['result']['informe']['recibido']
    assert plan['clientes'] == [] and [c['sed'] for c in plan['desconectados']] == ['E1']


def test_simular_y_aplicar_en_el_carril_de_powerfactory(client):
    """006:RF-19 / 006:RF-20 — trabajos del carril powerfactory con el plan preparado."""
    wid, job = _maxima(client)
    token = _plan(client, wid, job, tolerancia=0.02).json()['token']
    for accion, modo in (('simular', 'simular'), ('aplicar', 'aplicar')):
        trabajo = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/{accion}')
        assert trabajo.status_code == 202 and trabajo.json()['usa_digsilent']
        estado = esperar_trabajo(client, trabajo.json())
        assert estado['status'] == 'done', estado
        informe = estado['result']['informe']
        assert informe['modo'] == modo
        assert informe['recibido']['tolerancia'] == 0.02
        assert informe['recibido']['variacion'].startswith('Ajuste_A1_')


def test_error_del_guion_llega_al_operador(client):
    """006:RF-24 — una SED sin kVA: el trabajo falla con el mensaje del guion."""
    wid, job = _maxima(client)
    token = client.post(f'/api/workspaces/{wid}/demanda/ajuste/plan',
                        json={'project': 'SIN_KVA', 'job_id': job}).json()['token']
    estado = esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar').json())
    assert estado['status'] == 'failed' and 'S9' in estado['error']


def test_plan_del_ajuste_no_sirve_para_cargas(client):
    """006:RF-19 — el token del ajuste no lanza el guion de cargas."""
    wid, job = _maxima(client)
    token = _plan(client, wid, job).json()['token']
    r = client.post(f'/api/workspaces/{wid}/lote/{token}/apply')
    assert r.status_code == 400
    assert client.post(f'/api/workspaces/{wid}/demanda/ajuste/zzz/aplicar').status_code == 404


def test_kva_de_respaldo_desde_la_entrada(client, monkeypatch):
    """006:RF-10 — con la entrada cargada, el plan lleva el kVA de cada SED del modelo."""

    class Sed:
        def __init__(self, code, kva):
            self.code, self.design_kva = code, kva

    class Modelo:
        seds = [Sed('E1', 200.0), Sed('E2', 0.0)]

    class Dataset:
        def feeder_ids(self):
            return ['a-1', 'B2']

    wid, job = _maxima(client)
    store = client.app.state.store
    store.get(wid).dataset = Dataset()
    vistos = []
    monkeypatch.setattr(services, 'build_model',
                        lambda ws, feeder, geography=None: vistos.append(feeder) or Modelo())
    token = _plan(client, wid, job).json()['token']
    estado = esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular').json())
    assert vistos == ['a-1'], 'el código del libro casa con el de la entrada sin guiones'
    assert estado['result']['informe']['recibido']['kva_entrada'] == {'E1': 200.0}
    assert json.dumps(estado['result']['informe'])


def test_ajuste_en_la_seccion_de_demanda_medida():
    """006:RF-23 — el ajuste va en «Demanda medida», con el proyecto de la pestaña de
    cargas y la máxima buscada. La interfaz no tiene pruebas de navegador: se comprueba
    en el código que la conexión existe."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'features' / 'powerfactory'
    cargas = (src / 'CargasTab.tsx').read_text(encoding='utf-8')
    demanda = (src / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    ajuste = (src / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    # Spec 008, RF-7: con los alimentadores marcados en el paso 2.
    assert '<DemandaMedida project={project} feeders={order} />' in cargas
    # Con la central térmica de cada alimentador (spec 021, RF-25).
    assert ('<AjusteCabecera project={project} maxima={ultimo} feeders={feeders} '
            'desconectados={desconectados}\n        centrales={') in demanda
    assert 'api.ajustePlan' in ajuste and 'job_id: maxima.id' in ajuste


def test_la_web_muestra_la_validacion_fisica_y_el_balance():
    """015:RF-49 / 015:RF-50 / 015:RF-51 — CA191, 2026-10-15: con FALLO_VALIDACION_NATIVA la
    caja decía «No cumple el 1 %: null. El escenario queda con el último reparto», cuando
    las cargas se habían revertido. Ahora dice que no se grabó nada y enseña el balance
    físico (escrito frente a consumido) y las cargas que no consumen lo suyo."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    ajuste = (raiz / 'features' / 'powerfactory' / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    tipos = (raiz / 'api' / 'types.ts').read_text(encoding='utf-8')
    assert "'FALLO_VALIDACION_NATIVA'" in tipos
    assert 'validacion_posterior_nativa?: ValidacionNativa' in tipos
    assert "inf.status === 'FALLO_VALIDACION_NATIVA' || inf.calibracion_revertida" in ajuste
    assert '{!simular && !revertida && (' in ajuste, 'sin «el escenario queda con…» si se revirtió'
    assert 'no se grabó nada' in ajuste
    assert '<BalanceFisico b={validacion.balance} />' in ajuste
    assert 'Consumido en el flujo (kW)' in ajuste and 'Causa probable: {b.causa_probable}' in ajuste
    assert "f.tipo === 'CONSUMO_DISTINTO_DE_LO_ESCRITO'" in ajuste
    assert '<ConsumoDistintoLista cargas={consumoDistinto.cargas} />' in ajuste
    # Los fallos de la validación (con «detalle») no se listan como escrituras rechazadas.
    assert '(inf.fallos ?? []).filter((x) => !x.detalle)' in ajuste
    # 015:RF-66: los bancos a su máxima capacidad, con sus escalones (086:RF-110: con la cuenta concordada, sin «(s)»).
    assert "cuenta(inf.bancos_puestos_a_maxima!.length, 'puesto', 'puestos')} a su máxima capacidad" in ajuste
    assert 'bancos_puestos_a_maxima?:' in tipos
    # 015:RF-63: los clientes compensados, con FP real y corregido.
    assert 'Clientes fijos compensados por su banco propio' in ajuste
    assert 'FP real (EA/ERI)' in ajuste and 'fijas_compensadas?: {' in tipos
    # 015:RF-59 / 015:RF-60: clientes sobre su transformador (desde la 020, al principio del
    # resultado) y bancos instalados.
    assert "plural(sobre.length, 'pide', 'piden')} más que su potencia instalada" in ajuste  # 086:RF-110: concordada, sin «(s)»
    assert 'Bancos de condensadores instalados en el proyecto' in ajuste
    assert 'fijas_sobre_su_transformador?: SedSobrecargada[]' in tipos and 'bancos?: {' in tipos
    # 015:RF-56: de dónde sale el factor de potencia de fijas y escaladas.
    assert 'fijas: string; escaladas: number | null; escaladas_origen: string;' in tipos
    # 015:RF-44: el reparto de las escaladas por potencia instalada se dice.
    assert 'repartidas por ${inf.factor_potencia_cargas.escaladas_reparto}' in ajuste
    assert 'Fijas: {inf.factor_potencia_cargas.fijas} · Escaladas:' in ajuste


def test_casilla_por_cliente_marcada_por_defecto():
    """006:RF-25 — la tabla del cruce tiene una casilla por cliente antes del Nis; empieza
    marcada (nadie desconectado) y lo desmarcado llega al plan del ajuste."""
    from pathlib import Path

    src = Path(__file__).resolve().parents[1] / 'frontend' / 'src' / 'features' / 'powerfactory'
    demanda = (src / 'DemandaMedida.tsx').read_text(encoding='utf-8')
    ajuste = (src / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    assert '<th>Conectado</th><th>Nis / Suministro</th>' in demanda
    assert 'checked={!desconectados.has(c.codigo)}' in demanda
    assert 'setDesconectados(new Set())' in demanda, 'un cruce nuevo empieza todo marcado'
    assert 'desconectados: [...desconectados]' in ajuste


# ----------------------------------------------------------------- spec 008
# Dos alimentadores, cada uno con su medidor de cabecera con kW y kVAR.
CABECERA_DOS = {
    'M1': CABECERA['M1'],
    'M3': [['Local Time', 'kVAR tot', 'kW tot']] + [[r[0], 20.0, 200.0 + i] for i, r in enumerate(CABECERA['M1'][1:])],
}


def _maxima_dos(client, medidores=(('A1', 'M1'), ('A2', 'M3'))):
    wid = client.post('/api/workspaces').json()['id']
    r = client.post(f'/api/workspaces/{wid}/demanda/cabecera',
                    files=[('files', ('SISTEMA B.xlsx', _xlsx(CABECERA_DOS)))])
    assert r.status_code == 200, r.text
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={'medidores': [
        {'alimentador': a, 'medidor': m} for a, m in medidores]}).json()
    assert esperar_trabajo(client, job)['status'] == 'done'
    return wid, job['id']


def test_varios_alimentadores_en_un_trabajo(client):
    """008:RF-10 / 008:RF-16 / 021:RF-54 — un plan por alimentador, todos en una sola
    ejecución del guion (calibrados a la vez), con un informe por alimentador."""
    wid, job = _maxima_dos(client)
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['feeders'] == ['A1', 'A2']
    assert [a['objetivo']['medidor'] for a in body['ajustes']] == ['M1', 'M3']
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{body['token']}/aplicar").json()
    assert trabajo['title'].startswith('Ajustar 2 alim.')
    estado = esperar_trabajo(client, trabajo)
    assert estado['status'] == 'done', estado
    informes = estado['result']['informes']
    assert [i['recibido']['feeder'] for i in informes] == ['A1', 'A2']
    variaciones = [i['recibido']['variacion'] for i in informes]
    assert variaciones[0].startswith('Ajuste_A1_') and variaciones[1].startswith('Ajuste_A2_')
    assert len(estado['result']['reports']) == 2


def test_orden_y_eleccion_de_los_medidores(client):
    """008:RF-12 / 008:RF-13 — ``medidores`` fija cuáles y en qué orden; dos medidores de un
    mismo alimentador piden elegir."""
    wid, job = _maxima_dos(client)
    body = _plan(client, wid, job, medidores=['M3', 'M1']).json()
    assert body['feeders'] == ['A2', 'A1']
    assert _plan(client, wid, job, medidores=['M3']).json()['feeders'] == ['A2']
    assert _plan(client, wid, job, medidores=['M9']).status_code == 400
    wid, job = _maxima_dos(client, (('A1', 'M1'), ('A1', 'M3')))
    r = _plan(client, wid, job)
    assert r.status_code == 400 and 'A1 tiene M1, M3' in r.json()['detail']
    assert _plan(client, wid, job, medidores=['M3']).json()['feeders'] == ['A1']


def _cabecera_sostenida():
    """A1 con un registro suelto de 900 kW y una hora seguida de 400 kW; A2 con su hora de 300 kW en otro momento."""
    from datetime import datetime, timedelta

    t0, q = datetime(2026, 7, 1), timedelta(minutes=15)
    a1 = lambda i: 900.0 if i == 2 else 400.0 if 8 <= i <= 11 else 100.0     # noqa: E731
    a2 = lambda i: 300.0 if 16 <= i <= 19 else 50.0                          # noqa: E731
    cab = [['Local Time', 'kVAR tot', 'kW tot']]
    return ({'M1': cab + [[t0 + i * q, 30.0, a1(i)] for i in range(24)],
             'M3': cab + [[t0 + i * q, 12.0, a2(i)] for i in range(24)]},
            [(t0 + k * q).isoformat(sep=' ') for k in range(24)])


@pytest.mark.parametrize('coincidente', [True, False])
def test_el_objetivo_de_cada_modo_es_la_fila_de_la_tabla(client, coincidente):
    """028:RF-44, 004:RF-112 — lo que se carga en DIgSILENT es la fila que enseña la tabla: en el coincidente, todos en
    el instante común; en el no coincidente, la máxima sostenida de cada uno. El pico y la propia, nunca."""
    hojas, t = _cabecera_sostenida()
    wid = client.post('/api/workspaces').json()['id']
    assert client.post(f'/api/workspaces/{wid}/demanda/cabecera',
                       files=[('files', ('SISTEMA C.xlsx', _xlsx(hojas)))]).status_code == 200
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={'coincidente': coincidente, 'medidores': [
        {'alimentador': a, 'medidor': m} for a, m in (('A1', 'M1'), ('A2', 'M3'))]}).json()
    estado = esperar_trabajo(client, job)
    assert estado['status'] == 'done', estado
    tabla = {r['alimentador']: r for r in estado['result']['resultados']}
    esperado = ({'A1': (t[11], 400.0), 'A2': (t[11], 50.0)} if coincidente
                else {'A1': (t[11], 400.0), 'A2': (t[19], 300.0)})
    assert {a: (r['fecha'], r['kw']) for a, r in tabla.items()} == esperado
    r = _plan(client, wid, job['id'])
    assert r.status_code == 200, r.text
    cargado = {a['objetivo']['alimentador']: a['objetivo'] for a in r.json()['ajustes']}
    for a, fila in tabla.items():
        assert (cargado[a]['fecha'], cargado[a]['kw'], cargado[a]['kvar']) == (fila['fecha'], fila['kw'], fila['kvar'])
        assert cargado[a]['kw'] != fila['pico']['kw'] or fila['pico']['kw'] == fila['kw']
    assert cargado['A1']['kw'] != 900.0, 'el pico suelto de 15 min no se carga'


def test_un_medidor_sin_maxima_no_para_los_demas(client):
    """008:RF-14 — con varios alimentadores, el que no tiene objetivo se avisa y se ajustan los demás."""
    wid, job = _maxima_dos(client, (('A1', 'M1'), ('A2', 'NO')))
    body = _plan(client, wid, job).json()
    assert body['feeders'] == ['A1']
    assert any(a.startswith('A2: no se ajusta') for a in body['avisos'])


def test_un_ajuste_que_falla_no_para_el_siguiente(client):
    """008:RF-14, 021:RF-57 — el error de un alimentador queda en su informe y el otro se ajusta."""
    wid, job = _maxima_dos(client)
    token = _plan(client, wid, job, project='FALLA_A1').json()['token']
    estado = esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar').json())
    # 081:RF-17, RF-19: el trabajo terminó y sigue sin parar, pero ya no se llama «done».
    assert estado['status'] == 'parcial', estado
    assert [p['alimentador'] for p in estado['result']['pendientes']] == ['A1']
    a1, a2 = estado['result']['informes']
    assert 'ElmFeeder' in a1['error'] and a1['feeder'] == 'A1'
    assert 'error' not in a2 and a2['recibido']['feeder'] == 'A2'


def test_cancelar_termina_el_proyecto(client):
    """021:RF-58 (cambia 008:RF-15) — los dos alimentadores van en una sola ejecución:
    cancelar la termina y los dos quedan cancelados con su informe."""
    import time

    wid, job = _maxima_dos(client)
    token = _plan(client, wid, job, project='ESPERAR_CANCELACION').json()['token']
    trabajo = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar').json()
    limite = time.time() + 20
    # Se cancela con el guion ya conectado: antes de conectar no hay alimentador en curso
    # que terminar y cancelar lo corta sin más (005:RF-21).
    def conectado() -> bool:
        return any('Conectado a DIgSILENT' in (e['data'].get('text') or '')
                   for e in client.get(f'/api/workspaces/{wid}/events').json())

    while time.time() < limite and not conectado():
        time.sleep(0.05)
    time.sleep(0.5)
    client.post(f"/api/jobs/{trabajo['id']}/cancel")
    estado = esperar_trabajo(client, trabajo)
    assert estado['status'] == 'cancelled'
    a1, a2 = estado['result']['informes']
    assert a1['cancelado'] and a2['cancelado'] and 'recibido' in a2


def test_028_rf57_la_retoma_se_dice_en_el_plan_y_las_entradas_salen_en_el_resultado(client):
    """028:RF-57, 028:RF-51 — cancelada a mitad, la calibración guarda su factor; el plan siguiente con la misma medida lo
    trae junto al alimentador (lo que 2.4 dice) y el ajuste que termina nombra el libro de sus entradas para descargarlo."""
    import time

    wid, job = _maxima(client)
    plan = _plan(client, wid, job, project='RETOMA').json()
    assert plan['ajustes'][0]['retoma'] is None
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{plan['token']}/aplicar").json()
    limite = time.time() + 20
    while time.time() < limite and not any('Conectado a DIgSILENT' in (e['data'].get('text') or '')
                                           for e in client.get(f'/api/workspaces/{wid}/events').json()):
        time.sleep(0.05)
    time.sleep(0.5)
    client.post(f"/api/jobs/{trabajo['id']}/cancel")
    assert esperar_trabajo(client, trabajo)['status'] == 'cancelled'

    plan = _plan(client, wid, job, project='RETOMA').json()
    retoma = plan['ajustes'][0]['retoma']
    assert retoma['factor_escala'] == 1.25 and retoma['cancelado'] is True
    estado = esperar_trabajo(client, client.post(f"/api/workspaces/{wid}/demanda/ajuste/{plan['token']}/aplicar").json())
    assert estado['status'] == 'done', estado
    entradas = estado['result']['entradas']
    assert entradas == 'entradas_calibracion_RETOMA.xlsx'
    r = client.get(f'/api/workspaces/{wid}/files/{entradas}?download=1')
    assert r.status_code == 200 and r.content[:2] == b'PK'
    assert client.get(f"/api/workspaces/{wid}/files/{estado['result']['report']}?download=1").status_code == 200


def test_sin_caso_base_verificado_no_se_calibra(client, monkeypatch):
    """015:RF-13, 015:RF-15 — un alimentador sin «Caso base» verificado no se calibra; con
    varios, los demás sí, y el que queda fuera se dice."""
    monkeypatch.setattr('convertersmartgrid.adaptadores.powerfactory_binding.caso_base_verificado',
                        lambda _ws, _project, feeders: {f: ['flujo'] for f in feeders if f == 'A1'})
    wid, job = _maxima(client)
    r = _plan(client, wid, job)
    assert r.status_code == 400 and 'no está verificado' in r.json()['detail']
    wid, job = _maxima_dos(client)
    r = _plan(client, wid, job, medidores=['M3', 'M1'])
    assert r.status_code == 200, r.text
    assert r.json()['feeders'] == ['A2']
    assert any('A1' in a and 'no está verificado' in a for a in r.json()['avisos'])


def test_la_calibracion_aplicada_queda_en_el_espacio_y_viaja_en_el_plan(client):
    """014:RF-10 / 015:RF-26 — la demanda que dejó la calibración se guarda en el espacio y
    el plan siguiente la manda al guion, para ver lo que el operador cambió a mano."""
    wid, job = _maxima(client)
    token = _plan(client, wid, job).json()['token']
    estado = esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar').json())
    assert estado['status'] == 'done', estado
    ws = client.app.state.store.get(wid)
    guardada = ws.calibraciones['P']['A1']
    assert guardada['sed'] == {'S1': [40.0, 9.0]} and guardada['escenario'] == 'Sin proyecto'
    assert 'fijas' in guardada, '015:RF-65: las fijas con su FP real y corregido, para el informe'
    token = _plan(client, wid, job).json()['token']
    plan = json.loads(Path(ws.cargas_planes[token]['path']).read_text(encoding='utf-8'))
    assert plan['ultima_calibracion']['sed'] == {'S1': [40.0, 9.0]}
    assert plan['caso_base_sin_verificar'] == {}


@pytest.mark.parametrize('proyecto', ['P', 'FALLA_A1'])
def test_calibrar_no_cambia_el_estado_del_caso_base(client, proyecto):
    """015:RF-22, 015:RF-24 — ni una calibración que cuadra ni una que falla cambian el
    estado verificado del «Caso base» en el vínculo."""
    wid, job = _maxima(client)
    ws = client.app.state.store.get(wid)
    vinculo = {'project': proyecto, 'feeders': ['A1'], 'native_reread': {
        'status': 'VERIFICADO_PERSISTENCIA',
        'caso_base': {'A1': {'status': 'VERIFICADO', 'fallos': []}}}}
    ws.pf_project_bindings[proyecto] = json.loads(json.dumps(vinculo))
    token = _plan(client, wid, job, project=proyecto).json()['token']
    esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar').json())
    assert ws.pf_project_bindings[proyecto] == vinculo


def test_la_calibracion_guarda_las_fijas_con_fp_real_y_corregido(tmp_path):
    """015:RF-65 — lo que la calibración deja en el espacio para el informe: por cliente, el FP
    real de su EA/ERI y el corregido, y si se supone compensado por su banco propio."""
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'ws')
    informe = {'cuadrado': True, 'escenario': 'Sin proyecto',
               'escenarios': [{'escenario': 'Sin proyecto'}], 'sed': [
        {'sed': 'SE1', 'despues': {'kw': 100.0, 'kvar': 20.3}, 'derivaciones': [
            {'cliente': 'C1', 'p_kw': 100.0, 'q_kvar': 20.3, 'fp': 0.98,
             'compensado': {'fp_ea_eri': 0.43, 'fp_escrito': 0.98, 'q_ea_eri_kvar': 210.0,
                            'q_escrita_kvar': 20.3}}]},
        {'sed': 'SE2', 'despues': {'kw': 50.0, 'kvar': 5.0}, 'derivaciones': []}]}
    services._guardar_calibracion(ws, 'P', 'A1', informe)
    (fija,) = ws.calibraciones['P']['A1']['fijas']
    assert fija == {'sed': 'SE1', 'cliente': 'C1', 'p_kw': 100.0, 'fp_real': 0.43,
                    'fp_corregido': 0.98, 'q_real_kvar': 210.0, 'q_kvar': 20.3,
                    'compensado': True}


def test_la_calibracion_guarda_lo_releido_en_digsilent_y_no_el_reparto(tmp_path):
    """014:RF-10 — se guarda lo que quedó escrito en DIgSILENT, releído, y no el reparto
    calculado: en SM298 diferían (SE42227, 1,718 kW guardados y 1,584 en DIgSILENT) y la
    siguiente calibración veía todas las cargas «cambiadas a mano» y tapaba a los clientes."""
    import random

    from convertersmartgrid.presentacion.web.workspace import Workspace

    rng = random.Random(32)
    n = rng.randint(3, 12)
    seds = [f'SE{rng.randint(10000, 99999)}-{i}' for i in range(n)]
    reparto = {s: (rng.uniform(1, 500), rng.uniform(0, 200)) for s in seds}
    escrito = {s: (kw * rng.uniform(0.85, 0.95), kvar * rng.uniform(0.85, 0.95))
               for s, (kw, kvar) in reparto.items()}
    ws = Workspace(id='w', root=tmp_path / 'ws')
    informe = {'cuadrado': True, 'escenario': 'Sin proyecto',
               'escenarios': [{'escenario': 'Sin proyecto'}],
               'sed': [{'sed': s, 'despues': {'kw': kw, 'kvar': kvar}, 'derivaciones': []}
                       for s, (kw, kvar) in reparto.items()],
               'relectura_cargas_nativas': {'despues': [
                   {'sed': s, 'p_kw': kw, 'q_kvar': kvar,
                    'escrita': {'p_kw': kw * 10, 'q_kvar': kvar * 10}}
                   for s, (kw, kvar) in escrito.items()]}}
    services._guardar_calibracion(ws, 'P', 'A1', informe)
    registro = ws.calibraciones['P']['A1']
    assert registro['sed'] == {s: list(v) for s, v in escrito.items()}
    # Y la P y la Q escritas, sin el factor de escala, con las que se buscan los cambios a mano.
    assert registro['escrita'] == {s: [kw * 10, kvar * 10] for s, (kw, kvar) in escrito.items()}


# --------------------------------------------------------------------------- spec 020
def test_el_plan_lleva_las_fichas_de_transformadores_del_perfil(client, tmp_path, monkeypatch):
    """020:RF-6 / 020:RF-10 / 020:RF-63 — con el perfil de una distribuidora real el plan lleva sus tablas de fichas;
    sin perfil, las NTP 370.400 del conversor, con su origen (antes ninguna: CA191 no se calibraba sin perfil)."""
    import json as _json

    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    wid, job = _maxima(client)
    monkeypatch.setenv(VARIABLE_RUTA, str(tmp_path / 'no_existe.json'))
    token = _plan(client, wid, job).json()['token']
    ws = client.app.state.store.get(wid)
    plan = json.loads(Path(ws.cargas_planes[token]['path']).read_text(encoding='utf-8'))
    assert plan['transformadores_sed']['origen'] == 'conversor' and len(plan['transformadores_sed']['tablas']) == 2
    perfil = tmp_path / 'perfil_empresa.json'
    perfil.write_text(_json.dumps({'perfil': 'electro_dunas'}), encoding='utf-8')
    monkeypatch.setenv(VARIABLE_RUTA, str(perfil))
    token = _plan(client, wid, job).json()['token']
    plan = json.loads(Path(ws.cargas_planes[token]['path']).read_text(encoding='utf-8'))
    assert plan['transformadores_sed']['umbral_carga_pct'] == 80
    assert len(plan['transformadores_sed']['tablas']) == 2


def _simulado(client, proyecto='SOBRE'):
    wid, job = _maxima(client)
    token = client.post(f'/api/workspaces/{wid}/demanda/ajuste/plan',
                        json={'project': proyecto, 'job_id': job}).json()['token']
    estado = esperar_trabajo(client, client.post(
        f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular').json())
    assert estado['status'] == 'done', estado
    return wid, token


def test_implementar_transformadores_en_el_carril_y_recalibra(client):
    """020:RF-15 / 020:RF-25 / 020:RF-28 — el botón lanza un trabajo de DIgSILENT con la propuesta
    del último ajuste (no la del navegador), que aplica y recalibra con el mismo plan; la
    calibración queda registrada como la del alimentador."""
    wid, token = _simulado(client)

    r = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores',
                    json={'feeder': 'A1', 'sed': ['S1']})

    assert r.status_code == 202 and r.json()['usa_digsilent']
    assert r.json()['kind'] == 'ajuste_transformadores'
    estado = esperar_trabajo(client, r.json())
    assert estado['status'] == 'done', estado
    informe = estado['result']['informe']
    recibido = informe['recibido']
    assert informe['modo'] == 'aplicar' and recibido['variacion'].startswith('Ajuste_A1_')
    (c,) = recibido['transformadores']
    assert c == {'sed': 'S1', 'transformador': 'TR_S1',
                 'propuesta': {'kva': 400, 'unidades': 1,
                               'tipo_nuevo': 'TR_400kVA_X_10-380V_DYN11'}}
    assert informe['transformadores_implementados']['cambios'] == [c]
    ws = client.app.state.store.get(wid)
    assert ws.calibraciones['SOBRE']['A1']['sed'] == {'S1': [40.0, 9.0]}
    assert (ws.out_dir / f'ajuste_cabecera_aplicacion_{token}.json').is_file()


@pytest.mark.parametrize('sed, texto', [([], 'al menos una SED'), (['S2'], 'S2'),
                                         (['S9'], 'S9')])
def test_sin_sed_o_sin_propuesta_no_se_encola(client, sed, texto):
    """020:RF-13 / 020:RF-14 — sin SED marcadas, o con una sin propuesta, se dice en el acto y no
    hay trabajo."""
    wid, token = _simulado(client)
    r = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores',
                    json={'feeder': 'A1', 'sed': sed})
    assert r.status_code == 400 and texto in r.text


def test_implementar_sin_ajuste_previo_se_rechaza(client):
    """020:RF-13 — la propuesta sale del ajuste: sin simular ni aplicar no hay qué implementar."""
    wid, job = _maxima(client)
    token = client.post(f'/api/workspaces/{wid}/demanda/ajuste/plan',
                        json={'project': 'SOBRE', 'job_id': job}).json()['token']
    r = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores',
                    json={'feeder': 'A1', 'sed': ['S1']})
    assert r.status_code == 400 and 'simule o aplique' in r.text


def test_la_web_avisa_de_las_sed_sobrecargadas_y_propone_transformadores():
    """020:RF-3 / 020:RF-4 / 020:RF-9 / 020:RF-13 / 020:RF-14 — PA297, 2026-10-16: SE30940 al 955 % solo
    se veía en un desplegable. Ahora va al principio del resultado, dice si es la causa
    probable, enseña la propuesta por SED con su ficha y una casilla marcada, y el botón
    queda desactivado sin casillas."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    ajuste = (raiz / 'features' / 'powerfactory' / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    tipos = (raiz / 'api' / 'types.ts').read_text(encoding='utf-8')
    api = (raiz / 'api' / 'client.ts').read_text(encoding='utf-8')
    cargas = (raiz / 'features' / 'powerfactory' / 'CargasTab.tsx').read_text(encoding='utf-8')
    # RF-3: al principio del resultado, antes del texto de la simulación y del de fallo.
    pos = ajuste.index('<SedSobrecargadas inf={inf} token={token} />')
    assert pos < ajuste.index('Nada se ha escrito en el proyecto')
    assert pos < ajuste.index('La validación física en DIgSILENT no pasa')
    # RF-4: la causa probable.
    assert 'inf.sobrecarga_causa_probable' in ajuste and 'Es la causa probable' in ajuste
    assert 'sobrecarga_causa_probable?: boolean' in tipos
    # RF-9: la propuesta con su ficha y la carga prevista.
    for texto in ('Propuesta', 'Po / Pc (W)', 'Io / uk (%)', 'Carga prevista', 'p!.norma',
                  'Sin propuesta: {p?.motivo'):
        assert texto in ajuste, texto
    assert 'tipo_nuevo?: string' in tipos and 'carga_pct_prevista?: number' in tipos
    # RF-13: una casilla por SED con propuesta, todas marcadas al principio.
    assert 'new Set(conPropuesta.map((x) => x.sed))' in ajuste
    assert 'type="checkbox"' in ajuste and 'Implementar transformadores' in ajuste
    # RF-14: el botón sin casillas, desactivado.
    assert "!marcadas.size ? 'Marque al menos una SED.'" in ajuste
    assert 'disabled={Boolean(motivoBoton)}' in ajuste
    # RF-15, RF-28: un trabajo; su resultado se ve y hace de base.
    assert 'api.ajusteTransformadores(ws.id, token, inf.feeder, [...marcadas])' in ajuste
    assert '/transformadores`' in api
    assert "j.kind === 'ajuste_transformadores'" in ajuste
    assert cargas.count("j.kind === 'ajuste_transformadores'") == 2


def test_la_web_dice_lo_que_dejaron_los_transformadores():
    """020:RF-24 / 020:RF-26 / 020:RF-32 — antes y después por SED y si la recalibración salió válida."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    ajuste = (raiz / 'features' / 'powerfactory' / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    assert '<TransformadoresImplementados inf={inf} />' in ajuste
    assert 'La calibración salió válida con ellos.' in ajuste
    assert 'Se quedan, pero no salió: ${r.motivos.join' in ajuste
    assert 'falta calibrar' in ajuste


# ---------------------------------------------------------------- spec 021: central térmica
CENTRAL = {'generacion': 'CG', 'llegada': 'CL', 'salida': 'CS', 'nodo': 'B5'}


def _maxima_con_central(client):
    """A1 con su central: los tres medidores en el mismo trabajo de la máxima (021:RF-25)."""
    from test_demanda_medida_web import _libros_con_central

    wid = client.post('/api/workspaces').json()['id']
    _libros_con_central(client, wid)
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={'medidores': [
        {'alimentador': 'A1', 'medidor': 'M1'}] + [
        {'alimentador': 'Central A1', 'medidor': m} for m in ('CG', 'CL', 'CS')]}).json()
    estado = esperar_trabajo(client, job)
    assert estado['status'] == 'done', estado
    return wid, job['id']


def _recibido(client, wid, token):
    trabajo = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular')
    estado = esperar_trabajo(client, trabajo.json())
    assert estado['status'] == 'done', estado
    return estado['result']['informe']['recibido']


def test_el_plan_lleva_la_central_y_su_maxima_de_demanda(client):
    """021:RF-25, 021:RF-35, 021:RF-95 — con la central declarada, el plan lleva su barra, sus medidores y el
    registro de mayor demanda con la central despachando (02:45), con sus zonas y lo que generaba entonces."""
    wid, job = _maxima_con_central(client)
    r = _plan(client, wid, job, medidores=['M1'], centrales={'A1': CENTRAL})
    assert r.status_code == 200, r.text
    plan = _recibido(client, wid, r.json()['token'])
    c = plan['central']
    assert c['nodo'] == 'B5' and c['medidores'] == {'generacion': 'CG', 'llegada': 'CL', 'salida': 'CS'}
    assert c['maxima']['fecha'] == '2026-07-01 02:45:00'
    assert (c['maxima']['arriba_kw'], c['maxima']['abajo_kw']) == (811.0, 6100.0)
    assert c['maxima']['generacion_kw'] == 6000.0


def test_sin_la_barra_de_la_central_se_calibra_sin_ella(client):
    """021:RF-25 / 028:RF-19 — sin la barra de la central ni generador en el escaneo, el plan
    sale sin central y lo dice; no se detiene (cambio del 2026-10-28)."""
    wid, job = _maxima_con_central(client)
    r = _plan(client, wid, job, medidores=['M1'], centrales={'A1': {**CENTRAL, 'nodo': ''}})
    assert r.status_code == 200, r.text
    assert any('se calibra sin ella' in a for a in r.json()['avisos'])
    assert not _recibido(client, wid, r.json()['token']).get('central')


def test_con_el_balance_roto_se_calibra_sin_la_central(client):
    """021:RF-30 — si los medidores no cuadran el balance de la barra, se avisa y el plan
    va sin la central."""
    wid, job = _maxima_con_central(client)
    r = _plan(client, wid, job, medidores=['M1'], centrales={'A1': {**CENTRAL, 'llegada': 'CS'}})
    assert r.status_code == 200, r.text
    assert any('central no usada' in a and 'balance' in a for a in r.json()['avisos'])
    assert 'central' not in _recibido(client, wid, r.json()['token'])


def test_sin_central_el_plan_no_cambia(client):
    """021:RF-46 — sin centrales declaradas, el plan es el de siempre."""
    wid, job = _maxima(client)
    assert 'central' not in _recibido(client, wid, _plan(client, wid, job).json()['token'])


def test_plan_coincidente_con_la_cabecera_negativa(client):
    """021:RF-50, 021:RF-51 — en el registro coincidente la cabecera de A1 es negativa (la
    central exporta hacia la SET, como NA295 el 2026-07-23 10:00): el plan sigue, con la
    demanda del alimentador como objetivo y las zonas de ese registro."""
    from test_demanda_medida_web import _libros_con_central

    wid = client.post('/api/workspaces').json()['id']
    _libros_con_central(client, wid)
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={
        'medidores': [{'alimentador': 'A1', 'medidor': 'M1'}] + [
            {'alimentador': 'Central A1', 'medidor': m} for m in ('CG', 'CL', 'CS')],
        'instante': '2026-07-01T00:15:00'}).json()
    estado = esperar_trabajo(client, job)
    fila = next(r for r in estado['result']['resultados'] if r['medidor'] == 'M1')
    assert fila['kw'] < 0, 'la cabecera exporta en ese registro'
    r = _plan(client, wid, job['id'], medidores=['M1'], centrales={'A1': CENTRAL})
    assert r.status_code == 200, r.text
    plan = _recibido(client, wid, r.json()['token'])
    assert plan['objetivo']['kw'] == pytest.approx(801.0 + 5100.0)
    assert plan['central']['maxima']['coincidente'] is True
    assert plan['central']['maxima']['fecha'] == '2026-07-01 00:15:00'


def test_tension_en_la_fuente_va_en_el_plan(client):
    """021:RF-61, 021:RF-63 — la tensión en la fuente que indica el operador va en el plan;
    sin ella, None; fuera de 0,9 a 1,1 pu, se rechaza."""
    wid, job = _maxima(client)
    token = _plan(client, wid, job, tension_fuente_pu=1.05).json()['token']
    assert _recibido(client, wid, token)['tension_fuente_pu'] == 1.05
    assert _recibido(client, wid, _plan(client, wid, job).json()['token'])['tension_fuente_pu'] is None
    assert _plan(client, wid, job, tension_fuente_pu=1.2).status_code == 422


def test_poner_los_bancos_que_falten_va_en_el_plan(client, monkeypatch):
    """021:RF-64, 021:RF-65 — la casilla va en el plan con el tamaño por tensión del
    perfil; sin marcarla, el plan no lo pide."""
    monkeypatch.setattr(services, 'datos_perfil', lambda *_a, **_k: {'calibracion': {
        'bancos_kvar_por_tension': {'10': 300, '22.9': 450}}}, raising=False)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *_a, **_k: {'calibracion': {
        'bancos_kvar_por_tension': {'10': 300, '22.9': 450}}})
    wid, job = _maxima(client)
    plan = _recibido(client, wid, _plan(client, wid, job, completar_bancos=True).json()['token'])
    assert plan['completar_bancos'] is True
    assert plan['bancos_kvar_por_tension'] == {'10.0': 300.0, '22.9': 450.0}
    plan = _recibido(client, wid, _plan(client, wid, job).json()['token'])
    assert plan['completar_bancos'] is False and plan['bancos_kvar_por_tension'] == {}


def test_solo_se_registra_la_calibracion_guardada(tmp_path):
    """014:RF-10, 015:RF-49 — una calibración cuyo escenario no se guardó (no pasó la
    validación física) no se registra: en NA295 (2026-10-17) dejó 93 cargas «cambiadas a
    mano» en la siguiente."""
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'ws')
    sed = [{'sed': 'SE1', 'despues': {'kw': 100.0, 'kvar': 20.0}}]
    services._guardar_calibracion(ws, 'P', 'A1', {'cuadrado': False, 'status': 'FALLO_VALIDACION_NATIVA',
                                                  'escenario': 'Sin proyecto', 'sed': sed})
    assert 'A1' not in ws.calibraciones.get('P', {})
    services._guardar_calibracion(ws, 'P', 'A1', {
        'cuadrado': True, 'sed': sed,
        'decision_carga_nativa': {'status': 'YA_CARGADO_VALIDADO'}})
    assert ws.calibraciones['P']['A1']['sed'] == {'SE1': [100.0, 20.0]}


def test_028_rf60_un_intento_que_no_queda_quita_la_huella_de_la_calibracion(tmp_path):
    """028:RF-60 — Pisco, 2026-12-07: AL209 con sus fijas en el máximo del mes no convergió con su red ya cambiada; al
    volver a las coincidentes, la huella de la mañana la dio por calibrada. Un intento que tocó DIgSILENT y no quedó
    deja el registro sin huella; uno que no tocó nada, no."""
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'ws')
    sed = [{'sed': 'SE1', 'despues': {'kw': 100.0, 'kvar': 20.0}}]
    objetivo = {'medidor': 'M1', 'kw': 1000.0, 'kvar': 200.0, 'fecha': '2026-07-14 16:45'}
    services._guardar_calibracion(ws, 'P', 'A1', {'cuadrado': True, 'sed': sed, 'objetivo': objetivo,
                                                  'criterio_fijas': 'coincidente', 'escenarios': ['Sin proyecto']})
    firma = ws.calibraciones['P']['A1']['firma']
    assert firma
    services._guardar_calibracion(ws, 'P', 'A1', {'error': 'TIMEOUT antes de DIgSILENT'})
    assert ws.calibraciones['P']['A1']['firma'] == firma, 'sin tocar DIgSILENT, la huella sigue'
    services._guardar_calibracion(ws, 'P', 'A1', {'cuadrado': False, 'status': 'NO_CONVERGE', 'sed': sed,
                                                  'objetivo': objetivo, 'criterio_fijas': 'maximo_mes'})
    registro = ws.calibraciones['P']['A1']
    assert registro['firma'] is None and registro['firma_invalidada']['por']
    assert registro['sed'] == {'SE1': [100.0, 20.0]}, 'lo guardado sigue'


def test_el_plan_lleva_la_barra_de_set_de_cada_alimentador(client, monkeypatch):
    """022:RF-41, 022:RF-41b, 022:RF-44 — con la máxima por barra, el plan de cada
    alimentador lleva su barra de SET (medida, fecha y central) y su objetivo es el de esa
    fecha; el que no tiene barra con medidor, ninguna."""
    from test_demanda_medida_web import _libros_por_barra

    wid = client.post('/api/workspaces').json()['id']
    _libros_por_barra(client, wid, monkeypatch)
    job = client.post(f'/api/workspaces/{wid}/demanda/cabecera/buscar', json={
        'medidores': [{'alimentador': a, 'medidor': m} for a, m in (('A1', 'M1'), ('A2', 'M3'), ('B1', 'M4'))],
        'por_barra': True}).json()
    estado = esperar_trabajo(client, job)
    assert estado['status'] == 'done', estado
    r = _plan(client, wid, job['id'], medidores=['M1', 'M3', 'M4'])
    assert r.status_code == 200, r.text
    token = r.json()['token']
    trabajo = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/simular').json()
    informes = esperar_trabajo(client, trabajo)['result']['informes']
    planes = {i['recibido']['feeder']: i['recibido'] for i in informes}
    assert planes['A1']['barra_set']['clave'] == planes['A2']['barra_set']['clave'] == 'SET X 10 kV'
    assert planes['A1']['barra_set']['centrales'][0]['medidor'] == 'CT_X'
    assert planes['A1']['objetivo']['fecha'] == planes['A1']['barra_set']['fecha']
    assert planes['B1']['barra_set'] is None


def test_proyecto_por_sistema_calibra_todos_y_dice_los_sin_medidor(client):
    """022:RF-52 / 022:RF-53 / 022:RF-54 — en un proyecto convertido por sistema eléctrico,
    los alimentadores con medidor se calibran a la vez y los que no tienen se dicen en el
    plan y en el resultado (Nasca, 2026-10-18: 15 de 17 sin medidor)."""
    wid, job = _maxima_dos(client)
    ws = client.app.state.store.get(wid)
    ws.groups['SISTEMA_X'] = {'tipo': 'sistema', 'feeders': ['A1', 'A2', 'B9'], 'status': 'ok'}
    ws.pf_projects['SISTEMA_X'] = 'P'
    sistema = client.get(f'/api/workspaces/{wid}/demanda/sistema', params={'project': 'P'}).json()
    assert sistema['sistema']['grupo'] == 'SISTEMA_X'
    assert sistema['sistema']['alimentadores'] == ['A1', 'A2', 'B9']
    assert client.get(f'/api/workspaces/{wid}/demanda/sistema',
                      params={'project': 'OTRO'}).json() == {'sistema': None}
    body = _plan(client, wid, job).json()
    assert body['feeders'] == ['A1', 'A2']
    assert body['sistema']['calibrados'] == ['A1', 'A2']
    assert body['sistema']['sin_medidor'] == ['B9']
    assert any('B9' in a and 'sin medidor en esta medición' in a for a in body['avisos'])
    estado = esperar_trabajo(client, client.post(
        f"/api/workspaces/{wid}/demanda/ajuste/{body['token']}/aplicar").json())
    assert estado['status'] == 'done', estado
    assert estado['result']['sistema']['sin_medidor'] == ['B9']


def test_el_plan_lleva_el_criterio_de_cada_alimentador(client):
    """039:RF-8 — cada plan con el criterio de su alimentador: el marcado, «máximo del mes»; el otro, el general."""
    import json

    wid, job = _maxima_dos(client)
    r = _plan(client, wid, job, criterio_fijas='coincidente', criterio_por_alimentador={'A2': 'maximo_mes'})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['criterios'] == {'A1': 'coincidente', 'A2': 'maximo_mes'}
    ws = client.app.state.store.get(wid)
    planes = {}
    for ruta in ws.cargas_planes[body['token']]['paths']:
        plan = json.loads(Path(ruta).read_text(encoding='utf-8'))
        planes[plan['feeder']] = plan['criterio_fijas']
    assert planes == {'A1': 'coincidente', 'A2': 'maximo_mes'}


def test_no_elegidos_ya_calibrados_conservan_su_calibracion(client):
    """028:RF-41 — al recalibrar solo unos, los ya calibrados que no se eligieron se dicen como «conservan su última
    calibración», no como «sin medidor… con la demanda del archivo» (Pisco, 2026-11-05: AL299 y PA297)."""
    wid, job = _maxima_dos(client)
    ws = client.app.state.store.get(wid)
    ws.groups['SISTEMA_X'] = {'tipo': 'sistema', 'feeders': ['A1', 'A2', 'B9', 'C7'], 'status': 'ok'}
    ws.pf_projects['SISTEMA_X'] = 'P'
    ws.calibraciones = {clave: {'A2': {'recalibracion': 5}, 'C7': {'recalibracion': 5}}
                        for clave in ('P', 'P@2025', 'P@2026')}
    body = _plan(client, wid, job, medidores=['M1']).json()
    assert body['feeders'] == ['A1']
    assert body['sistema']['conservan'] == ['A2', 'C7'] and body['sistema']['sin_medidor'] == ['B9']
    assert any('A2, C7' in a and 'conservan su última calibración' in a for a in body['avisos'])
    assert not any('A2' in a and 'quedan con la demanda del archivo' in a for a in body['avisos'])


def test_medida_por_encima_de_lo_que_da_la_red_no_se_calibra(client, monkeypatch):
    """022:RF-55 — un alimentador cuyo medidor da más que sus fijas y su kVA instalado por el
    FP no se calibra; con varios, se dice y se calibran los demás (Chincha, 2026-10-18:
    TM196, 3 133 kW con unos 230 kVA)."""
    def kva(_ws, alimentador):
        return ({'S1': 50.0}, '') if alimentador == 'A1' else ({'S2': 900.0}, '')

    monkeypatch.setattr(services, '_kva_de_la_entrada', kva)
    # 039:RF-43 se prueba aparte: aquí la medida no se corrige por balance, para ver la RF-55 sola.
    monkeypatch.setattr(services, '_corregir_por_balance', lambda *a, **k: [])
    assert services._capacidad_de_la_red({'S1': 50.0, 'S2': 100.0}, {}, 0.98) == pytest.approx(147.0)
    assert services._capacidad_de_la_red({}, {}, 0.98) is None
    wid, job = _maxima(client)
    r = _plan(client, wid, job)
    # 022:RF-117 con uno solo (TM103, 2026-12-04): el plan sin token dice cuál no cabe, para su máxima con el tope.
    assert r.status_code == 200, r.text
    uno = r.json()
    assert uno['token'] is None and [x['alimentador'] for x in uno['red_insuficiente']] == ['A1']
    assert any(a.startswith('A1: su medidor da') and 'su red puede dar' in a for a in uno['avisos'])
    wid, job = _maxima_dos(client)
    body = _plan(client, wid, job).json()
    assert body['feeders'] == ['A2']
    assert any(a.startswith('A1: su medidor da') and 'su red puede dar' in a for a in body['avisos'])


def test_transformadores_de_varios_alimentadores_en_un_trabajo(client):
    """022:RF-62 — ``por_alimentador`` lleva las SED de cada alimentador y se recalibra una
    sola vez; un alimentador sin nombre se rechaza."""
    wid, token = _simulado(client)
    r = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores',
                    json={'por_alimentador': {'': ['S1']}})
    assert r.status_code == 422
    r = client.post(f'/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores',
                    json={'por_alimentador': {'A1': ['S1']}})
    assert r.status_code == 202, r.text
    estado = esperar_trabajo(client, r.json())
    assert estado['status'] == 'done', estado
    assert [c['sed'] for c in estado['result']['informe']['recibido']['transformadores']] == ['S1']


def test_098_rf71_un_traslado_definitivo_cuenta_en_su_alimentador_nuevo(client, monkeypatch):
    """098:RF-71 — la SED que pasó para siempre de A2 a A1 lleva sus kVA y su cliente a A1 y sale de A2; trasladada
    otra vez, cuenta en el último. Otro proyecto del espacio no cambia (Pisco, 2026-12-18: AL105 a PO101)."""
    kva = {'A1': {'S1': 50.0}, 'A2': {'S2': 900.0, 'S3': 10.0}, 'A3': {}}
    monkeypatch.setattr(services, '_kva_de_la_entrada', lambda _ws, f: (dict(kva.get(f, {})), ''))
    monkeypatch.setattr(services, '_propietarios_de_la_fuente',
                        lambda _ws, _p=None: {s: {f} for f, v in kva.items() for s in v})
    wid, _job = _maxima(client)
    ws = client.app.state.store.get(wid)
    ruta = ws.root / services.TRANSFERENCIAS_DEFINITIVAS
    filas = [{'desde': 'A2', 'hacia': 'A1', 'sed': ['S2'], 'fecha': '2026-11-29'}]
    ruta.write_text(json.dumps({'P': filas}), encoding='utf-8')
    assert services._kva_reconstruido(ws, 'P', 'A1', kva['A1']) == ({'S1': 50.0, 'S2': 900.0}, {'A1', 'A2'})
    assert services._kva_reconstruido(ws, 'P', 'A2', kva['A2']) == ({'S3': 10.0}, {'A1', 'A2'})
    assert services._kva_reconstruido(ws, 'OTRO', 'A2', kva['A2']) == (kva['A2'], set())
    assert services.propietarios_de_sed(ws, 'P') == {'S1': {'A1'}, 'S2': {'A1'}, 'S3': {'A2'}}
    assert services.propietarios_de_sed(ws, 'OTRO')['S2'] == {'A2'}
    ruta.write_text(json.dumps({'P': [*filas, {'desde': 'A1', 'hacia': 'A3', 'sed': ['S2']}]}), encoding='utf-8')
    assert services._kva_reconstruido(ws, 'P', 'A1', kva['A1'])[0] == {'S1': 50.0}
    assert services._kva_reconstruido(ws, 'P', 'A3', {})[0] == {'S2': 900.0}
    ruta.write_text('{roto', encoding='utf-8')
    with pytest.raises(services.UserError, match='transferencias_definitivas'):
        services.propietarios_de_sed(ws, 'P')


def test_kva_del_alimentador_reconstruido(client, monkeypatch, tmp_path):
    """022:RF-63 — en un proyecto por sistema reconstruido, el kVA de cada alimentador es el
    de las SED que le asigna el DGS: A1 recibe S2 de A2 y ya puede dar su medida (TM196 y
    TM194 en Chincha, 2026-10-18)."""
    kva = {'A1': {'S1': 50.0}, 'A2': {'S2': 900.0, 'S3': 10.0}}
    monkeypatch.setattr(services, '_kva_de_la_entrada', lambda _ws, f: (dict(kva.get(f, {})), ''))
    wid, job = _maxima(client)
    ws = client.app.state.store.get(wid)
    (tmp_path / 'S_manifest.json').write_text(json.dumps({'estructura': {'reconstrucciones': [
        {'alimentador': 'A1', 'donante': 'A2', 'cargas_pasadas': 1}]}}), encoding='utf-8')
    (tmp_path / 'S_meta.json').write_text(json.dumps({'assignments': [
        {'class_name': 'ElmSubstat', 'substation': 'S1', 'feeder': 'A1'},
        {'class_name': 'ElmSubstat', 'substation': 'S2', 'feeder': 'A1'},
        {'class_name': 'ElmSubstat', 'substation': 'S3', 'feeder': 'A2'}]}), encoding='utf-8')
    ws.groups['S'] = {'tipo': 'sistema', 'feeders': ['A1', 'A2'], 'status': 'ok',
                      'dgs': str(tmp_path / 'S.dgs'), 'feeder_metadata': str(tmp_path / 'S_meta.json')}
    ws.pf_projects['S'] = 'P'
    assert services._kva_reconstruido(ws, 'P', 'A1', kva['A1']) == (
        {'S1': 50.0, 'S2': 900.0}, {'A1', 'A2'})
    assert services._kva_reconstruido(ws, 'P', 'A2', kva['A2']) == ({'S3': 10.0}, {'A1', 'A2'})
    assert services._kva_reconstruido(ws, 'OTRO', 'A1', kva['A1']) == ({'S1': 50.0}, set())
    # El donante que lo cedió todo no puede dar nada: su medida no se calibra (TM194).
    assert services._capacidad_de_la_red({}, {}, 0.98, reconstruido=True) == 0.0
    # Sus fijas del libro de suministros ya no son suyas si su SED pasó al otro.
    fija = type('F', (), {'kw': 500.0})()
    assert services._capacidad_de_la_red({}, {'S9': fija}, 0.98, reconstruido=True) == 0.0
    assert services._capacidad_de_la_red({'S9': 10.0}, {'S9': fija}, 0.98, reconstruido=True) == 500.0
    assert services._capacidad_de_la_red({}, {}, 0.98) is None
    body = _plan(client, wid, job).json()
    assert body.get('feeders') == ['A1'], body


# --------------------------------------------------------------------------- spec 032
def test_el_plan_lleva_las_fichas_de_los_conductores(client, monkeypatch):
    """032:RF-14 — el plan del ajuste lleva las fichas del catálogo (el subido a la web o el
    del proyecto) para ponerlas en «Sin proyecto»; sin catálogo, ninguna."""
    from convertersmartgrid.aplicacion.catalog import CorreccionConductor
    from convertersmartgrid.presentacion.web import services as srv

    wid, job = _maxima(client)
    ws = client.app.state.store.get(wid)
    monkeypatch.setattr(srv, 'catalogo_del_proyecto', lambda: None, raising=False)
    monkeypatch.setattr('convertersmartgrid.aplicacion.reglas.catalogo_del_proyecto', lambda: None)
    monkeypatch.setattr(type(ws), 'catalog_corrections', lambda self: None)
    token = _plan(client, wid, job).json()['token']
    plan = json.loads(Path(ws.cargas_planes[token]['path']).read_text(encoding='utf-8'))
    assert plan['fichas_conductores'] == {}
    monkeypatch.setattr(type(ws), 'catalog_corrections', lambda self: {
        'AA05003D': CorreccionConductor('AA05003D', {'r1_ohm_km': 0.6}, fuente='ficha Y')})
    token = _plan(client, wid, job).json()['token']
    plan = json.loads(Path(ws.cargas_planes[token]['path']).read_text(encoding='utf-8'))
    assert plan['fichas_conductores'] == {
        'AA05003D': {'valores': {'r1_ohm_km': 0.6}, 'fuente': 'ficha Y'}}


def test_se_implementan_tambien_las_escaladas_sobre_el_umbral(client):
    """032:RF-22 — la propuesta que se implementa sale del último ajuste: también las SED
    escaladas sobre el umbral (``sed_sobre_umbral``), no solo las fijas de la 020."""
    from convertersmartgrid.presentacion.web import services as srv

    wid, token = _simulado(client)
    ws = client.app.state.store.get(wid)
    ruta = ws.out_dir / f'ajuste_cabecera_simulacion_{token}.json'
    informe = json.loads(ruta.read_text(encoding='utf-8'))
    informe['sed_sobre_umbral'] = {'umbral_carga_pct': 80, 'sed': [
        {'sed': 'SE_E', 'tipo': 'escalada', 'nivel': 'sobre_umbral', 'clientes': [],
         'transformadores': [{'transformador': 'TR_SE_E'}],
         'propuesta': {'kva': 160, 'unidades': 1, 'tipo_nuevo': 'TR_160kVA'}}]}
    ruta.write_text(json.dumps(informe), encoding='utf-8')

    cambios = srv.ajuste_transformadores_pedido(ws, token, 'A1', ['SE_E', 'S1'])

    assert [c['sed'] for c in cambios] == ['SE_E', 'S1']
    assert cambios[0] == {'sed': 'SE_E', 'transformador': 'TR_SE_E',
                          'propuesta': {'kva': 160, 'unidades': 1, 'tipo_nuevo': 'TR_160kVA'}}


def test_la_web_muestra_conductores_con_ficha_y_nivel_de_cada_sed():
    """032:RF-17, 032:RF-22, 032:RF-28 — el resultado del ajuste enseña la tabla de conductores con su
    ficha (archivo frente a ficha, tramos, km y fuente) y, en la propuesta de SED, las fijas y
    escaladas tras calibrar con su nivel: más del 100 % o entre el umbral y el 100 %."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1] / 'frontend' / 'src'
    ajuste = (raiz / 'features' / 'powerfactory' / 'AjusteCabecera.tsx').read_text(encoding='utf-8')
    tipos = (raiz / 'api' / 'types.ts').read_text(encoding='utf-8')
    # RF-17: la tabla de conductores, con el «Caso base» dicho.
    assert '<ConductoresConFicha r={inf.conductores_ficha} />' in ajuste
    for texto in ('Archivo', 'Ficha', 'Tramos', 'Fuente', 'Sin ficha (quedan como en el archivo)',
                  'El «Caso base» sigue con los parámetros del archivo.'):
        assert texto in ajuste, texto
    assert 'conductores_ficha?: ConductoresFicha' in tipos
    # RF-22: la propuesta tras calibrar, con el mismo botón; RF-28: el nivel distinguido.
    assert 'inf.sed_sobre_umbral?.sed ?? inf.fijas_sobre_su_transformador' in ajuste
    assert "nivel?: 'sobre_100' | 'sobre_umbral'" in tipos
    assert 'más del 100 %' in ajuste and '<Nivel x={x} umbral={umbral} />' in ajuste
    assert 'SED_NTP_{inf.project}' in ajuste


def _clientes_con_hoja(dia: str):
    """CLIENTES con la hoja de 15 minutos de 11 de un solo día; su POT (5 kW) a las 00:15."""
    hoja = [['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
    hoja += [['11', dia, f'{k // 4:02d}:{15 * (k % 4):02d}', 1.25 if k == 1 else 0.5,
              0.25, 5.0 if k == 1 else 2.0] for k in range(8)]
    return {**CLIENTES, 'maestro_lib': [['numero_suministro', 'nombre_hoja_exportacion'], ['11', 'c11']],
            'c11': hoja}


def test_coincidente_sin_el_registro_del_instante_no_se_calibra_y_maximo_del_mes_si(client):
    """039:RF-1, 039:RF-4, 039:RF-6 — la máxima de A1 es del 01/07/2026 01:45 y la hoja de su
    fija solo trae el 02/07: con «coincidente» (por defecto) el plan no se prepara y dice el
    periodo; con «máximo del mes», la fija va con el registro de su POT y el plan lleva el
    criterio que se eligió."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', _clientes_con_hoja('02/07/2026'))
    r = _plan(client, wid, job)
    assert r.status_code == 400
    assert 'FIJAS_SIN_REGISTRO_COINCIDENTE' in r.json()['detail'] and '2026-07' in r.json()['detail']
    r = _plan(client, wid, job, criterio_fijas='maximo_mes')
    assert r.status_code == 200, r.text
    assert r.json()['criterio_fijas'] == 'maximo_mes'
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{r.json()['token']}/simular").json()
    plan = esperar_trabajo(client, trabajo)['result']['informe']['recibido']
    assert plan['criterio_fijas'] == 'maximo_mes'
    assert plan['clientes'][0]['fecha_registro'] == '02/07/2026 00:15'


def test_coincidente_con_el_registro_del_instante_va_al_plan(client):
    """039:RF-3, 039:RF-6 — con la hoja del día de la máxima, la fija va con su registro de
    las 01:45 y el plan dice «coincidente»."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', _clientes_con_hoja('01/07/2026'))
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{r.json()['token']}/simular").json()
    plan = esperar_trabajo(client, trabajo)['result']['informe']['recibido']
    assert plan['criterio_fijas'] == 'coincidente'
    cliente = plan['clientes'][0]
    assert cliente['fecha_registro'] == '01/07/2026 01:45' and cliente['p_registro_kw'] == pytest.approx(2.0)


def test_el_cliente_a_su_maxima_va_al_plan_y_no_bloquea_sin_el_instante(client):
    """039:RF-12, 039:RF-16, 039:RF-18, 039:RF-19, 039:RF-21 — la hoja de 11 no trae el instante de la máxima: con
    «coincidente» no se calibraría, pero marcado «a su máxima» va con su POT (5 kW) y el ERI × 4 de ese registro; su SED
    es una fija con esa P (las escaladas ponen el resto hasta la cabecera) y el plan lo lista para el informe."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', _clientes_con_hoja('02/07/2026'))
    r = _plan(client, wid, job, a_su_maxima=['11'])
    assert r.status_code == 200, r.text
    lista = r.json()['ajustes'][0]['fijas_a_su_maxima']
    assert [(x['codigo'], x['sed'], x['fecha']) for x in lista] == [('11', 'E1', '02/07/2026 00:15')]
    assert lista[0]['p_kw'] == pytest.approx(5.0) and lista[0]['q_kvar'] == pytest.approx(1.0)
    trabajo = client.post(f"/api/workspaces/{wid}/demanda/ajuste/{r.json()['token']}/simular").json()
    plan = esperar_trabajo(client, trabajo)['result']['informe']['recibido']
    assert plan['criterio_fijas'] == 'coincidente' and plan['fijas_a_su_maxima'] == lista
    cliente = plan['clientes'][0]
    assert cliente['criterio'] == 'a_su_maxima' and cliente['p_registro_kw'] is None
    assert cliente['fecha_registro'] == '02/07/2026 00:15' and not cliente.get('sin_coincidente')
    assert plan['fixed_load_evidence'][0]['p_kw'] == pytest.approx(5.0)


def test_el_plan_usa_la_seleccion_guardada_si_no_la_trae(client):
    """039:RF-15, 039:RF-16 — sin ``a_su_maxima`` en la petición, el plan toma la selección guardada en el espacio;
    con una lista vacía, ninguna."""
    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', _clientes_con_hoja('01/07/2026'))
    assert client.put(f'/api/workspaces/{wid}/demanda/clientes/a-su-maxima', json={'codigos': ['11']}).status_code == 200
    con = _plan(client, wid, job).json()['ajustes'][0]['fijas_a_su_maxima']
    assert len(con) == 1 and con[0]['p_kw'] == pytest.approx(5.0)
    assert _plan(client, wid, job, a_su_maxima=[]).json()['ajustes'][0]['fijas_a_su_maxima'] == []


def test_la_calibracion_guarda_su_perfil_de_tension_para_el_informe(tmp_path):
    """094:RF-2, 094:RF-3 — el perfil de la calibración queda con ella en el espacio y el informe de estudio lo toma de
    ahí, sin volver a leer DIgSILENT."""
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'ws')
    perfil = {'puntos': [{'barra': 'N1', 'km': 0.0, 'u': 1.01}, {'barra': 'N2', 'km': 3.5, 'u': 0.97}],
              'troncal': ['N1', 'N2'], 'ramales_largos': [], 'banda': [0.95, 1.05], 'q_cuadrada': True}
    informe = {'cuadrado': True, 'escenario': 'Sin proyecto', 'escenarios': [{'escenario': 'Sin proyecto'}],
               'sed': [{'sed': 'SE1', 'despues': {'kw': 50.0, 'kvar': 5.0}, 'derivaciones': []}], 'perfil_tension': perfil}
    services._guardar_calibracion(ws, 'P', 'A1', informe)
    assert ws.calibraciones['P']['A1']['perfil_tension'] == perfil
    assert services._calibracion_del_estudio(ws, {'project': 'P'}, 'A1')['perfil_tension'] == perfil
    assert services._calibracion_del_estudio(ws, {}, 'A1')['perfil_tension'] == perfil
    assert services._calibracion_del_estudio(ws, {'project': 'OTRO'}, 'A1') == {}


def test_022_rf95_la_sobrecarga_real_se_calibra_y_el_dato_roto_no():
    """022:RF-95 — el 2026-12-01 un alimentador real medía 2 087 kW (una punta que se repite en el mes) y su red daba
    1 838 kW con las SED a su placa: RF-55 no lo calibraba por un factor de 1,14. Hasta 1,5 veces la placa (IEC 60076-7)
    se calibra y se dice el factor; un dato roto como el de Chincha (3 133 kW con 230 kVA, factor 13,7) sigue fuera."""
    veredicto = getattr(services, 'capacidad_de_calibrar', None)
    assert veredicto is not None, 'falta services.capacidad_de_calibrar'
    kva = {f'S{i}': 1838.0 / 0.98 / 20 for i in range(20)}
    ok, texto = veredicto('A1', 2087.0, kva, {}, 0.98)
    assert ok and 'pasan de su placa' in texto and '1,14' in texto, texto
    ok, texto = veredicto('A1', 1800.0, kva, {}, 0.98)
    assert ok and texto == ''
    ok, texto = veredicto('TM', 3133.0, {'S1': 230.0}, {}, 0.98)
    assert not ok and 'su red puede dar' in texto


def test_022_rf96_el_plan_dice_que_red_no_puede_dar_su_medida(client, monkeypatch):
    """022:RF-96 — en Chincha (2026-12-01) un alimentador medía 3 420 kW con 11 kW de red en la fuente: el plan lo dice
    con sus dos cifras, para que la calibración del sistema lo reconstruya por medida, y calibra los demás."""
    def kva(_ws, alimentador):
        return ({'S1': 5.0}, '') if alimentador == 'A1' else ({'S2': 900.0}, '')

    monkeypatch.setattr(services, '_kva_de_la_entrada', kva)
    # 039:RF-43 se prueba aparte: aquí la medida no se corrige por balance, para ver la RF-55 sola.
    monkeypatch.setattr(services, '_corregir_por_balance', lambda *a, **k: [])
    wid, job = _maxima_dos(client)
    body = _plan(client, wid, job).json()
    assert body['feeders'] == ['A2']
    insuficiente = body.get('red_insuficiente')
    assert insuficiente and [x['alimentador'] for x in insuficiente] == ['A1'], body.get('red_insuficiente')
    assert insuficiente[0]['medido_kw'] > 1.5 * insuficiente[0]['capacidad_kw'] > 0
    assert insuficiente[0]['donantes'] == [] and any('no se reconstruye' in a for a in body['avisos'])


def test_022_rf96_solo_se_reconstruye_con_un_donante_de_su_misma_set():
    """022:RF-96 — Chincha (2026-12-01): TM106 sin red y clientes de TM104 al 476 % de su cabecera, en la misma SET: se
    reconstruye. Nasca, ese día: LL203 a 30 MW por su medidor y ningún vecino de su SET con clientes así: no se toca su
    red; ni con un donante de otra SET."""
    sets = {'TM106': 'SET 22', 'TM104': 'SET 22', 'LL203': 'SET 52', 'NA205': 'SET 51', 'LL202': 'SET 52'}
    fracciones = {'TM104': 60.66, 'NA205': 0.10, 'LL202': 0.5, 'X9': 4.0}
    r = services.donantes_de_la_red([{'alimentador': 'TM106'}, {'alimentador': 'LL203'}], fracciones, sets.get)
    assert [x['donantes'] for x in r] == [['TM104'], []]
    r = services.donantes_de_la_red([{'alimentador': 'LL203'}], {'X9': 4.0}, {'LL203': 'SET 52', 'X9': 'SET 1'}.get)
    assert r[0]['donantes'] == [], 'un donante de otra SET no cuenta'


def test_028_rf47_lo_calibrado_con_la_misma_huella_no_se_repite(client):
    """028:RF-47 — usuario, 2026-12-01: «en nada se debe hacer doble trabajo». Esa noche se recalibraron enteros tres
    sistemas ya calibrados. Con la misma medida, criterio y correcciones y la calibración cuadrada, no se repite; si
    cambia la de uno, solo ese; con ``recalibrar_todo``, todos; y todo al día no es un error."""
    from convertersmartgrid.presentacion.web import services

    firma = getattr(services, 'firma_de_calibracion', None)
    assert firma is not None, 'falta 028:RF-47: la calibración no sabe con qué se hizo'
    wid, job = _maxima_dos(client)
    ws = client.app.state.store.get(wid)
    primero = _plan(client, wid, job).json()
    assert sorted(primero['feeders']) == ['A1', 'A2']
    huellas = {a['feeder']: firma(ws, a['objetivo']['medidor'], a['objetivo']['kw'], a['objetivo'].get('kvar'),
                                  a['objetivo'].get('fecha'), primero['criterios'][a['feeder']])
               for a in primero['ajustes']}

    def calibrados(**cambio):
        ws.calibraciones = {clave: {f: {'recalibracion': 1, 'cuadrado': True, 'firma': cambio.get(f, h),
                                        'nombre': 'la calibración de prueba'} for f, h in huellas.items()}
                            for clave in ('P', 'P@2025', 'P@2026')}

    calibrados()
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['token'] is None and sorted(body['al_dia']) == ['A1', 'A2'], body
    assert any('no se repite' in a for a in body['avisos'])
    calibrados(A2='otra medida')
    body = _plan(client, wid, job).json()
    assert body['feeders'] == ['A2'], body.get('feeders')
    calibrados()
    body = _plan(client, wid, job, recalibrar_todo=True).json()
    assert sorted(body['feeders']) == ['A1', 'A2']
    assert firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente') == firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente')
    assert firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente') != firma(ws, 'M1', 10.0, 1.0, 'f', 'maximo_mes')
    # 039:RF-16 (usuario, 2026-12-10: las opciones del desplegable operativas): sin marcas, la huella de siempre; con un
    # cliente marcado a su máxima, otra, y la calibración ya no se salta.
    assert firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente', ()) == firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente')
    assert firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente', ['C9']) != firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente')
    calibrados()
    ws.fijas_a_su_maxima = ['C9']
    body = _plan(client, wid, job).json()
    assert body.get('token') and sorted(body['feeders']) == ['A1', 'A2'], body
    informe = {'objetivo': {'medidor': 'M1', 'kw': 10.0, 'kvar': 1.0, 'fecha': 'f'}, 'criterio_fijas': 'coincidente',
               'a_su_maxima_marcados': ['C9']}
    assert services._firma_del_informe(ws, informe) == firma(ws, 'M1', 10.0, 1.0, 'f', 'coincidente', ['C9'])


def test_028_rf47_la_orden_de_uno_del_sistema_tampoco_repite_lo_calibrado(client):
    """028:RF-47 — Nasca (2026-12-10): la orden que pedía solo NA205 del sistema lo recalibró con la misma huella y
    relanzó «Con proyecto» de los trece. El proyecto de varios alimentadores es el del sistema, aunque se pida uno; el
    proyecto de un alimentador solo se calibra si se pide."""
    from convertersmartgrid.presentacion.web import services

    wid, job = _maxima_dos(client, (('A1', 'M1'),))
    ws = client.app.state.store.get(wid)
    primero = _plan(client, wid, job).json()
    assert primero['feeder'] == 'A1'
    a = primero['objetivo']
    huella = services.firma_de_calibracion(ws, a['medidor'], a['kw'], a.get('kvar'), a.get('fecha'),
                                           primero['criterios']['A1'] if primero.get('criterios') else 'coincidente')
    ws.calibraciones = {clave: {'A1': {'recalibracion': 1, 'cuadrado': True, 'firma': huella, 'nombre': 'prueba'}}
                        for clave in ('P', 'P@2025', 'P@2026')}
    assert _plan(client, wid, job).json().get('token'), 'un proyecto de un alimentador se calibra si se pide'
    ws.pf_projects = {**(ws.pf_projects or {}), 'SISTEMA_B': 'P'}
    ws.groups = {**(ws.groups or {}), 'SISTEMA_B': {'tipo': 'sistema', 'feeders': ['A1', 'A2']}}
    body = _plan(client, wid, job).json()
    assert body.get('token') is None and body.get('al_dia') == ['A1'], body


def _dgs_de_un_sistema(ruta: Path, alimentador: str, sed: str) -> str:
    """Un DGS mínimo de una red: la barra de la SET, el interruptor de cabecera de ``alimentador`` y la carga de su
    ``sed`` aguas abajo. Devuelve su huella, como la guarda el vínculo del proyecto."""
    import hashlib

    texto = '\n'.join([
        '$$ElmTerm;FID(a:40);loc_name(a:40)', 'bS;SET', 'bA;A',
        '$$ElmCoup;FID(a:40);loc_name(a:40);on_off(i)', 'eC;CAB;1',
        '$$ElmLod;FID(a:40);loc_name(a:40)', f'eL;{sed}',
        '$$StaCubic;FID(a:40);fold_id(p);obj_id(p)', 'c0;bS;eC', 'c1;bA;eC', 'c2;bA;eL',
        '$$ElmFeeder;FID(a:40);loc_name(a:40);obj_id(p)', f'f1;{alimentador};c0', ''])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(texto.encode('cp1252'))
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def test_038_rf10_la_pertenencia_de_las_sed_es_la_del_proyecto_con_dos_sistemas_en_el_espacio(client, monkeypatch):
    """038:RF-10, 038:RF-9 — 05-12, un sistema real en un espacio con varios sistemas: la red cargada era la de la
    última conversión, de otro sistema, y las fijas del que se calibraba salían sin ubicación. Cada proyecto cruza sus
    fijas con los DGS de su vínculo; la red cargada solo cuenta si es la fuente con que se convirtió."""
    from types import SimpleNamespace

    wid, job = _maxima(client)
    _subir(client, wid, 'suministros', SUMINISTROS)
    _subir(client, wid, 'clientes', CLIENTES)
    ws = client.app.state.store.get(wid)
    for proyecto, run, alim, sed in (('P', 'run-p', 'A1', 'E1'), ('Q', 'run-q', 'B7', 'E9')):
        huella = _dgs_de_un_sistema(ws.root / 'runs' / run / 'salida' / f'{proyecto}.dgs', alim, sed)
        ws.pf_project_bindings[proyecto] = {'source_run_id': run, 'dgs_sha256': {alim: huella}}
    # La red cargada es la del otro sistema (Q), convertida la última.
    ws.dataset = SimpleNamespace(customer_loads={('SEC_9', 'DEV_9'): {'CustomerNumber': 'CUST_9_E9'}},
                                 section_owner={'SEC_9': 'NET_1_B7'})
    ws.loaded_run_id = 'run-q'
    monkeypatch.setattr(services, '_kva_de_la_entrada', lambda *_: ({}, ''))
    assert services.propietarios_de_sed(ws, 'P') == {'E1': {'A1'}}
    assert services.propietarios_de_sed(ws, 'Q') == {'E9': {'B7'}}
    assert services.propietarios_de_sed(ws, 'SIN_VINCULO') == services.propietarios_de_sed(ws)
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    plan = json.loads(next(ws.plans_dir.glob(f"ajuste_cabecera_{r.json()['token']}*.json")).read_text(encoding='utf-8'))
    fija = plan['clientes'][0]
    assert fija['ubicacion_sed'] == 'propio' and fija['radial'] == 'A1', fija
    # Sin DGS que leer y con la red cargada de otra fuente, no se dice nada de este proyecto: ninguna ubicación ajena.
    ws.pf_project_bindings['P'] = {'source_run_id': 'run-p'}
    assert services.propietarios_de_sed(ws, 'P') == {}


def test_022_rf120_el_plan_lleva_el_aviso_de_la_potencia_de_su_barra(client):
    """022:RF-120 — la fila de la máxima con la potencia de su barra (022:RF-113): el plan lleva su aviso para el
    informe de la calibración, y la respuesta del plan también lo dice."""
    wid, job = _maxima(client)
    aviso = ('sin potencia propia (sin columna de kW); se calibra con su barra SET 1 10 kV (B-1: 400,0 kW, 80,0 kvar el '
             '2026-07-20 21:15:00), 100.0% de ella (022:RF-113)')
    trabajo = client.app.state.jobs.get(job)
    trabajo.result['resultados'][0]['avisos'] = [*(trabajo.result['resultados'][0].get('avisos') or []), aviso, 'otro']
    r = _plan(client, wid, job)
    assert r.status_code == 200, r.text
    ws = client.app.state.store.get(wid)
    plan = json.loads(next(ws.plans_dir.glob(f"ajuste_cabecera_{r.json()['token']}*.json")).read_text(encoding='utf-8'))
    assert plan['avisos_de_la_medida'] == [aviso]
    assert any(aviso in a for a in r.json()['avisos']), r.json()['avisos']

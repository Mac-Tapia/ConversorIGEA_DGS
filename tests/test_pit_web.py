"""Spec 107 T13 — rutas propias del PIT, con el diagnóstico como trabajo en cola (107:RF-1, RF-3, RF-5, RF-10).

La app de la prueba registra solo este router (``web/app.py`` no se toca en la T13). La cola es un doble que ejecuta
el trabajo al momento con su progreso y su cancelación."""
from __future__ import annotations

from convertersmartgrid.presentacion.web.jobs import carril_de
import json
import threading

import openpyxl
from fastapi import FastAPI
from fastapi.testclient import TestClient

from datos_pit import perfil_a, perfil_b

from convertersmartgrid.presentacion.web.rutas_pit import crear_router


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
        self.trabajos.append({'kind': kind, 'lane': lane or carril_de(kind), 'digsilent': bool(digsilent), 'resultado': fn(ctx), 'ctx': ctx})
        return type('Job', (), {'id': f'j{len(self.trabajos)}'})()


def _cliente(tmp_path, caso, normativa=None, fuentes=None):
    claves = sorted({k for e in caso['elementos'] for k in e})
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Red'
    ws.append(claves)
    for e in caso['elementos']:
        ws.append([', '.join(e[k]) if isinstance(e.get(k), list) else e.get(k) for k in claves])
    espacio = tmp_path / 'ws1'
    espacio.mkdir()
    wb.save(espacio / 'red.xlsx')
    (espacio / 'proyeccion.json').write_text(json.dumps(caso['proyeccion']), encoding='utf-8')
    perfil = {**caso['perfil']}
    perfil['pit'] = {**perfil['pit'], 'libro_red': {'hoja': 'Red', 'columnas': {k: k for k in claves}},
                     'limites': {'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 100}}
    if normativa is None:
        normativa = tmp_path / 'normativa'
        normativa.mkdir()
        (normativa / 'r.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'normas': []}),
                                          encoding='utf-8')
    cola = _Cola()
    app = FastAPI()
    app.include_router(crear_router(cola, lambda ws: tmp_path / ws, lambda: perfil, normativa,
                                    fuentes=lambda: fuentes))
    return TestClient(app), cola


def test_diagnostico_en_cola_con_progreso(tmp_path):
    """107:RF-3 — el diagnóstico es un trabajo del carril de planeamiento (002:RF-40), con progreso por año y su salida en el PIT."""
    caso = perfil_b(15)
    cliente, cola = _cliente(tmp_path, caso)
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'],
                                                   'anios': caso['anios'], 'libro_red': 'red.xlsx',
                                                   'proyeccion': 'proyeccion.json'})
    assert r.status_code == 200 and r.json()['job'] == 'j1'
    t = cola.trabajos[0]
    assert t['lane'] == 'planeamiento' and not t['digsilent'] and len(t['ctx'].avance) == len(caso['anios'])
    assert 'expedientes_pit' in t['resultado']['salida'] and t['resultado']['completo'] is False


def test_rutas_propias_capacidades_y_areas(tmp_path):
    """107:RF-1, 107:RF-5 — /api/pit da las áreas del perfil y la matriz de motores sin licencia."""
    caso = perfil_b(15)
    cliente, _ = _cliente(tmp_path, caso)
    assert caso['area'] in [a['codigo'] for a in cliente.get('/api/pit/areas').json()['areas']]
    matriz = cliente.get('/api/pit/capacidades').json()
    assert matriz['licencia'] is False
    cc = next(m for m in matriz['matriz'] if m['motor'] == 'abierto' and m['estudio'] == 'cortocircuito')
    # 107:RF-61: el cortocircuito abierto es IEC 60909 con pandapower, si la red trae la potencia de cortocircuito.
    assert cc['alcance'] == 'completo' and 'IEC 60909' in cc['texto']
    deseq = next(m for m in matriz['matriz'] if m['motor'] == 'abierto' and m['estudio'] == 'flujo_desequilibrado')
    assert deseq['alcance'] == 'no_disponible' and 'OpenDSS' in deseq['texto']                    # 107:RF-64
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': [1],
                                                   'libro_red': 'red.xlsx', 'proyeccion': 'proyeccion.json',
                                                   'motor': 'digsilent'})
    # 107:RF-23: lo que se comprueba es que DIgSILENT esté disponible en el equipo, no la licencia.
    assert r.status_code == 422 and 'no está disponible' in r.json()['detail']


def test_fuera_del_espacio_y_observaciones(tmp_path):
    """107:RF-10 — las observaciones se registran por la web; una ruta fuera del espacio se rechaza."""
    caso = perfil_b(15)
    cliente, _ = _cliente(tmp_path, caso)
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': [1],
                                                   'libro_red': '../../fuera.xlsx', 'proyeccion': 'proyeccion.json'})
    assert r.status_code == 400
    elem = caso['pistas']['compartida']
    r = cliente.post('/api/pit/observaciones', json={
        'workspace_id': 'ws1', 'expediente': 'expedientes_pit/x',
        'observaciones': [{'numero': '1', 'fecha': '2031-01-01', 'texto': 'Asigne el compartido', 'afecta': 'elemento',
                           'referencia': elem, 'respuesta': 'Hecho'}],
        'referencias': {'elemento': {elem: {}}}})
    assert r.status_code == 200 and r.json()['observaciones'] == 1


# --- Expediente por la web (107-P10c) ---------------------------------------------------------------------------------

def _pedido(caso, **cambios):
    return {'workspace_id': 'ws1', 'area': caso['area'], 'periodo': '2025-2029', 'anios': caso['anios'][:2],
            'libro_red': 'red.xlsx', 'proyeccion': 'proyeccion.json', **cambios}


def test_expediente_en_cola_de_punta_a_punta(tmp_path):
    """107:RF-1, RF-9 y RF-14 (P10c) — POST /api/pit/expediente encola el armado en el carril de planeamiento, con progreso
    por pasos, y deja el expediente en el espacio; sin alternativas sale «DE DIAGNÓSTICO, no presentable a
    Osinergmin» con su pendiente, y sin carpeta de fuentes dice por qué no hay libro F-000."""
    from test_pit_formatos import NORMATIVA
    caso = perfil_a(27)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    r = cliente.post('/api/pit/expediente', json=_pedido(caso))
    assert r.status_code == 200, r.text
    assert r.json()['job'] == 'j1'
    t = cola.trabajos[0]
    assert t['kind'] == 'pit_expediente' and t['lane'] == 'planeamiento' and not t['digsilent'] and len(t['ctx'].avance) == 6
    resultado = t['resultado']
    assert resultado['tipo'] == 'DE DIAGNÓSTICO, no presentable a Osinergmin' and resultado['estado'] == 'incompleto'
    assert 'sin alternativas: no hay comparación ni programa' in {p['causa'] for p in resultado['pendientes']}
    assert 'CSG_FUENTES_NORMATIVAS' in resultado['libro_f000']['motivo']
    assert (tmp_path / 'ws1' / 'expedientes_pit' / caso['area'] / '2025-2029' / 'resumen.json').is_file()


def test_107_t64_el_expediente_acepta_por_anios(tmp_path):
    """107:RF-44 / 107:RF-50 (107 T64) — ``POST /api/pit/expediente`` con ``por_anios`` deja el estudio año a año en el
    expediente, con sus rutas en el espacio; unas cargas nuevas sin ``por_anios`` dan 422 antes de encolar."""
    from test_pit_formatos import NORMATIVA
    caso = perfil_a(27)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    (tmp_path / 'ws1' / 'nuevas.json').write_text('[]', encoding='utf-8')
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, cargas_nuevas='nuevas.json'))
    assert r.status_code == 422 and 'por_anios' in r.json()['detail'] and cola.trabajos == []
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, por_anios=True, cargas_nuevas='nuevas.json'))
    assert r.status_code == 200, r.text
    res = cola.trabajos[0]['resultado']
    assert [f['anio'] for f in res['por_anios']['anios']] == list(caso['anios'][:2])
    assert res['salidas_relativas']['estudio_por_anios'].endswith('/estudio_por_anios.json')
    assert res['salidas_relativas']['obras_por_anio'].endswith('/obras_por_anio.xlsx')


def test_expediente_rechaza_antes_de_encolar(tmp_path):
    """Aclaración de 107:RF-5 (P10c) — lo que se puede comprobar antes no se encola: un JSON de alternativas mal
    formado da 422 con el campo, una alternativa elegida que no está da 422, un fichero que falta da 422 y una ruta
    fuera del espacio da 400."""
    from test_pit_formatos import NORMATIVA
    caso = perfil_a(27)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    (tmp_path / 'ws1' / 'alternativas.json').write_text(json.dumps({'alternativas': [
        {'nombre': 'x', 'cambios': [{'accion': 'baja', 'elemento': 'L-1', 'anio': 'dos mil', 'titular': 't',
                                     'instalacion': 'i', 'descripcion': 'd'}]}]}), encoding='utf-8')
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, alternativas='alternativas.json',
                                                         alternativa_elegida='x'))
    assert r.status_code == 422 and 'alternativas[0].cambios[0].anio' in r.json()['detail']
    (tmp_path / 'ws1' / 'alternativas.json').write_text(json.dumps({'alternativas': [
        {'nombre': 'x', 'cambios': [{'accion': 'baja', 'elemento': 'L-1', 'anio': 2030, 'titular': 't',
                                     'instalacion': 'i', 'descripcion': 'd'}]}]}), encoding='utf-8')
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, alternativas='alternativas.json',
                                                         alternativa_elegida='otra'))
    assert r.status_code == 422 and 'alternativa_elegida' in r.json()['detail']
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, proyeccion='no_esta.json'))
    assert r.status_code == 422 and 'proyeccion' in r.json()['detail']
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, libro_red='../../fuera.xlsx'))
    assert r.status_code == 400
    assert cola.trabajos == []


def test_alternativa_elegida_sin_alternativas_es_un_error(tmp_path):
    """Aclaración de 107:RF-5 (P10c) — una alternativa elegida sin el JSON de alternativas no se ignora en silencio:
    da 422 con el campo y el motivo, y no se encola nada."""
    from test_pit_formatos import NORMATIVA
    caso = perfil_a(27)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    r = cliente.post('/api/pit/expediente', json=_pedido(caso, alternativa_elegida='refuerzo'))
    assert r.status_code == 422, r.text
    assert r.json()['detail'] == 'alternativa_elegida: hay alternativa elegida y no hay alternativas'
    assert cola.trabajos == []


# --- El panel del PIT en la web (107 T13, P10d) -----------------------------------------------------------------------

def test_107_t13_entradas_admite_los_cuatro_formatos_de_excel(tmp_path):
    """107 T13 (lector común) — el libro de la red sube en .xlsx, .xlsm, .xls y .xlsb: los cuatro que lee calamine."""
    caso = perfil_b(15)
    cliente, _ = _cliente(tmp_path, caso)
    for ext in ('.xlsx', '.xlsm', '.xls', '.xlsb'):
        r = cliente.post('/api/pit/entradas', data={'workspace_id': 'ws1'},
                         files=[('files', (f'red{ext}', b'PK', 'application/octet-stream'))])
        assert r.status_code == 200, (ext, r.text)
        assert r.json()['rutas'] == [f'entradas_pit/red{ext}']


def test_107_t13_los_resultados_traen_sus_rutas_dentro_del_espacio(tmp_path):
    """107 T13 (P10d) — el panel descarga lo que deja el trabajo y pide las observaciones de su expediente: el
    diagnóstico y el expediente devuelven sus rutas relativas al espacio, con «/»."""
    from test_pit_formatos import NORMATIVA
    caso = perfil_b(15)
    cliente, cola = _cliente(tmp_path, caso)
    cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios'],
                                               'libro_red': 'red.xlsx', 'proyeccion': 'proyeccion.json'})
    assert cola.trabajos[0]['resultado'].get('salida_relativa') == \
        f"expedientes_pit/{caso['area']}/diagnostico_de_trabajo.json"
    caso = perfil_a(27)
    otro = tmp_path / 'b'
    otro.mkdir()
    cliente, cola = _cliente(otro, caso, normativa=NORMATIVA)
    r = cliente.post('/api/pit/expediente', json=_pedido(caso))
    assert r.status_code == 200, r.text
    res = cola.trabajos[0]['resultado']
    assert res.get('carpeta_relativa') == f"expedientes_pit/{caso['area']}/2025-2029"
    assert res.get('salidas_relativas') and all(not v.startswith(('/', '.')) and '\\' not in v and ':' not in v
                                                for v in res['salidas_relativas'].values())
    assert set(res['salidas_relativas']) == set(res['salidas'])


# --- Las entradas del PIT desde las fuentes de la empresa (107 T31) ------------------------------------------------------

def _fuentes(tmp_path, ws='ws1'):
    """Registra el libro de la red y la proyección del espacio como fuentes de la empresa (109:RF-25)."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    raiz = tmp_path / ws
    return (fe.registrar(raiz, 'red_area', raiz / 'red.xlsx', nombre='red.xlsx'),
            fe.registrar(raiz, 'proyeccion', raiz / 'proyeccion.json', nombre='proyeccion.json'))


def test_107_rf19_el_diagnostico_toma_las_fuentes_de_la_empresa(tmp_path):
    """107:RF-19 — sin rutas, el diagnóstico toma el libro de la red y la proyección vigentes de la empresa; también por su
    id; sin ninguna fuente ni ruta, 422 con lo que falta; un id que no existe, 404."""
    caso = perfil_b(15)
    cliente, cola = _cliente(tmp_path, caso)
    pedido = {'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios']}
    r = cliente.post('/api/pit/diagnostico', json=pedido)
    assert r.status_code == 422 and 'red_area' in r.json()['detail'], r.text
    red, proy = _fuentes(tmp_path)
    r = cliente.post('/api/pit/diagnostico', json=pedido)
    assert r.status_code == 200, r.text
    r = cliente.post('/api/pit/diagnostico', json={**pedido, 'fuente_red_area': red.id, 'fuente_proyeccion': proy.id})
    assert r.status_code == 200, r.text
    assert len(cola.trabajos) == 2 and all(t['resultado'].get('salida_relativa') for t in cola.trabajos)
    r = cliente.post('/api/pit/diagnostico', json={**pedido, 'fuente_red_area': 'f' * 16})
    assert r.status_code == 404


def test_107_rf19_las_alternativas_solo_si_se_nombran_y_las_areas_dicen_la_empresa(tmp_path):
    """107:RF-19 — una fuente de alternativas de la empresa no entra en el expediente si no se nombra; nombrada, sí, con
    su alternativa elegida. Las áreas dicen la empresa del perfil, para avisar si la red del espacio es de otra."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    from test_pit_formatos import NORMATIVA

    caso = perfil_a(27)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    _fuentes(tmp_path)
    alternativas = tmp_path / 'ws1' / 'alternativas.json'
    alternativas.write_text(json.dumps({'alternativas': [
        {'nombre': 'x', 'cambios': [{'accion': 'baja', 'elemento': 'L-1', 'anio': 2030, 'titular': 't',
                                     'instalacion': 'i', 'descripcion': 'd'}]}]}), encoding='utf-8')
    alt = fe.registrar(tmp_path / 'ws1', 'alternativas', alternativas, nombre='alternativas.json')
    base = {'workspace_id': 'ws1', 'area': caso['area'], 'periodo': '2025-2029', 'anios': caso['anios'][:2]}
    # Las alternativas leídas se ven en los pendientes del armado: solo con ellas busca sus costos (pit.costos).
    costos = 'sin pit.costos en el perfil: no hay costos con que comparar las alternativas'
    r = cliente.post('/api/pit/expediente', json=base)
    assert r.status_code == 200, r.text
    assert costos not in cola.trabajos[-1]['resultado']['pendientes_del_armado'], 'sin nombrarlas, no entran'
    r = cliente.post('/api/pit/expediente', json={**base, 'fuente_alternativas': alt.id, 'alternativa_elegida': 'x'})
    assert r.status_code == 200, r.text
    assert costos in cola.trabajos[-1]['resultado']['pendientes_del_armado'], 'nombradas, se leen y se buscan sus costos'
    assert isinstance(cliente.get('/api/pit/areas').json().get('empresa'), str)

def test_107_rf58_el_procedimiento_de_la_norma_por_su_ruta(tmp_path):
    """107:RF-58 — /api/pit/procedimiento da los pasos de la Norma Tarifas en su orden, con su estado en el espacio, los
    periodos de la norma y los formatos exigidos (la biblioteca del programa, sin capa del usuario)."""
    import os
    from pathlib import Path

    caso = perfil_b(15)
    capa = tmp_path / 'capa'
    capa.mkdir()
    os.environ['CSG_NORMATIVA_USUARIO'], antes = str(capa), os.environ.get('CSG_NORMATIVA_USUARIO')
    try:
        cliente, _ = _cliente(tmp_path, caso, normativa=Path(__file__).resolve().parents[1] / 'config' / 'normativa')
        r = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1', 'area': caso['area']})
    finally:
        if antes is None:
            os.environ.pop('CSG_NORMATIVA_USUARIO')
        else:
            os.environ['CSG_NORMATIVA_USUARIO'] = antes
    assert r.status_code == 200, r.text
    datos = r.json()
    assert [p['id'] for p in datos['pasos']][:3] == ['demanda', 'red', 'diagnostico']
    assert all(p['estado'] in ('hecho', 'listo', 'falta') and p['numeral'] for p in datos['pasos'])
    assert datos['periodos'] and any(f['codigo'] == 'F-121' for f in datos['formatos'])


def test_114_rf85_rf80_107_t3_el_expediente_lee_el_pit_aprobado_lista_las_modificaciones_y_confirma_la_escalera(
        tmp_path, monkeypatch):
    """114:RF-80, RF-85, RF-86 y 107 T3 — ``POST /api/pit/expediente`` con ``por_anios`` lee el F-305 del PIT aprobado
    y se lo da al armado; deja los elementos de las modificaciones vigentes casados con el área (con su aviso si no hay
    lista local de nombres); y, con DIgSILENT, el plan de ``tools/pit_pf.py`` lleva lo que verifica de cada obra que
    propuso la escalera. Un F-305 que no se lee queda entre los pendientes y el expediente sale igual."""
    from test_pit_escalera_f100 import _libro_plan
    from test_pit_formatos import NORMATIVA
    from convertersmartgrid.presentacion.web import rutas_pit
    caso = perfil_a(27)
    vacia = tmp_path / 'sin_lista'
    vacia.mkdir()
    monkeypatch.setenv('CSG_NORMATIVA_ELEMENTOS', str(vacia))
    recibido, planes = {}, []
    escalera = {'eleccion': {'elegida': 'transformador'}, 'vinculantes': [], 'violaciones': {}, 'avisos': [],
                'citas': (), 'candidatas': [{'nombre': 'transformador', 'escalones': ['transformador'], 'cambios': [
                    {'accion': 'alta', 'elemento': {'id': 'T1-PIT', 'tipo': 'trafo2'},
                     'costo': {'codigo': 'TP-SINT', 'cantidad': 1.0}}]}]}

    def armar(raiz, perfil, registro, **k):
        recibido.update(k)
        carpeta = tmp_path / 'ws1' / 'expedientes_pit' / str(k['area']) / str(k['periodo'])
        carpeta.mkdir(parents=True, exist_ok=True)
        return {'carpeta': str(carpeta), 'salidas': {}, 'pendientes_del_armado': ['del armado'], 'avisos': [],
                'por_anios': {'anios': [], 'obras': [], 'escaleras': [{'anio': k['anios'][0], 'resultado': escalera}]}}

    monkeypatch.setattr(rutas_pit, 'armar_expediente', armar)
    cola = _Cola()
    _cliente(tmp_path, caso, normativa=NORMATIVA)        # deja el espacio con su red y su proyección
    perfil = {**caso['perfil']}
    claves = sorted({k for e in caso['elementos'] for k in e})
    perfil['pit'] = {**perfil['pit'], 'libro_red': {'hoja': 'Red', 'columnas': {k: k for k in claves}}}
    app = FastAPI()
    app.include_router(crear_router(cola, lambda ws: tmp_path / ws, lambda: perfil, NORMATIVA, licencia=lambda: True,
                                    digsilent=lambda ws, ctx, plan, nombre: planes.append(plan) or (0, {})))
    cliente = TestClient(app)
    _libro_plan(tmp_path / 'ws1', caso['pistas']['sets'][0])
    anios = caso['anios'][:2]
    pedido = _pedido(caso, por_anios=True, obras_aprobadas='F-300_400.xlsx', alternativa_aprobada='Alt1',
                     motor='digsilent', proyecto_pf='AD99_copia_prueba', casos_pf={str(a): f'C{a}' for a in anios})
    r = cliente.post('/api/pit/expediente', json=pedido)
    assert r.status_code == 200, r.text
    assert [o['modulo'] for o in recibido['plan_aprobado']['obras']] == ['TP-SINT', 'LT-SINT']
    res = cola.trabajos[-1]['resultado']
    elementos = json.loads((tmp_path / 'ws1' / res['salidas_relativas']['elementos_modificacion']).read_text(
        encoding='utf-8'))
    assert elementos['con_nombre'] is False and isinstance(elementos['elementos'], list)
    if elementos['elementos']:
        assert any('CSG_NORMATIVA_ELEMENTOS' in a for a in res['avisos'])
    confirmacion = planes[-1]['confirmacion']
    assert confirmacion[0]['proyecto'] == 'AD99_copia_prueba' and confirmacion[0]['elegida'] == 'transformador'
    assert confirmacion[0]['altas'][0]['modulo'] == 'TP-SINT'
    r = cliente.post('/api/pit/expediente', json={**pedido, 'alternativa_aprobada': 'Alt9'})
    assert r.status_code == 200, r.text
    res = cola.trabajos[-1]['resultado']
    assert recibido['plan_aprobado'] is None and res['pendientes_del_armado'][-1] == 'del armado'
    assert any(p.startswith('obras del PIT aprobado:') for p in res['pendientes_del_armado'])
    # 107:RF-271: con la red de partida, el F-300 que acompaña al F-100 no se toma por aprobado; una declaración sin su
    # documento se rechaza antes de encolar.
    obra = {'nombre': 'TR', 'plan': 'P', 'anio': anios[0], 'titular': 'T', 'elementos': ['x'],
            'fuente': {'documento': 'D', 'pagina': 1}}
    partida = tmp_path / 'ws1' / 'partida.json'
    partida.write_text(json.dumps({'obras': [obra]}), encoding='utf-8')
    libre = {k: v for k, v in pedido.items() if k not in ('obras_aprobadas', 'alternativa_aprobada')}
    monkeypatch.setattr(rutas_pit, 'buscar_junto_al_f100', lambda f, prefijo: tmp_path / 'ws1' / 'F-300_400.xlsx')
    r = cliente.post('/api/pit/expediente', json={**libre, 'red_partida': 'partida.json'})
    assert r.status_code == 200, r.text
    assert recibido['plan_aprobado'] is None and recibido['red_partida']['obras'] == [obra]
    partida.write_text(json.dumps({'obras': [{**obra, 'fuente': {}}]}), encoding='utf-8')
    r = cliente.post('/api/pit/expediente', json={**libre, 'red_partida': 'partida.json'})
    assert r.status_code == 422 and 'fuente.documento' in r.text


def test_107_rf19_rf25_la_red_del_area_desde_digsilent_queda_como_libro_de_la_empresa(tmp_path):
    """107:RF-19, RF-25 (T65) — ``POST /api/pit/red/digsilent`` exporta la red del proyecto de transmisión del área en
    una copia que se borra (``copiar_de``, ``exportar_red``, ``borrar_copia``), la escribe como libro de la red con las
    columnas del perfil y la registra como fuente «red_area»: el libro se lee de vuelta con los mismos elementos, y los
    lados abiertos de una rama (``abierto_en``) no se pierden."""
    from test_pit_formatos import NORMATIVA
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    from convertersmartgrid.aplicacion.pit.red_area import escribir_libro_red, leer_libro_red
    caso = perfil_a(27)
    elementos = [dict(e) for e in caso['elementos']]
    linea = next(e for e in elementos if e['tipo'] == 'linea')
    linea['abierto_en'] = ['hasta']
    _cliente(tmp_path, caso, normativa=NORMATIVA)
    perfil = {**caso['perfil']}
    perfil['pit'] = {**perfil['pit'], 'libro_red': {'fila_cabecera': 1}}
    planes = []

    def digsilent(ws, ctx, plan, nombre):
        planes.append((plan, nombre))
        return 0, {'elementos': elementos, 'copia': {'copia': plan['project'], 'borrada': True}}

    cola = _Cola()
    app = FastAPI()
    app.include_router(crear_router(cola, lambda ws: tmp_path / ws, lambda: perfil, NORMATIVA, licencia=lambda: True,
                                    digsilent=digsilent))
    cliente = TestClient(app)
    area = caso['perfil']['pit']['areas'][0]['codigo']
    r = cliente.post('/api/pit/red/digsilent', json={'workspace_id': 'ws1', 'area': area,
                                                     'proyecto_pf': 'AD99_transmision'})
    assert r.status_code == 200, r.text
    plan, nombre = planes[-1]
    assert plan['copiar_de'] == 'AD99_transmision' and plan['exportar_red'] and plan['borrar_copia']
    assert plan['project'] != 'AD99_transmision' and nombre == 'pit_red_digsilent'
    res = cola.trabajos[-1]['resultado']
    assert cola.trabajos[-1]['digsilent'] and res['elementos'] == len(elementos)
    vigente = fe.vigente(tmp_path / 'ws1', 'red_area')
    assert vigente is not None and vigente.id == res['fuente']
    leidos = {e['id']: e for e in leer_libro_red(fe.ruta(tmp_path / 'ws1', vigente.id), {'fila_cabecera': 1})}
    assert set(leidos) == {e['id'] for e in elementos}
    assert leidos[linea['id']]['abierto_en'] == 'hasta'
    for e in elementos:
        for k, v in e.items():
            if k in ('fuente', 'abierto_en') or v in (None, ''):
                continue
            esperado = [str(x) for x in v] if isinstance(v, list) else v
            assert leidos[e['id']].get(k) == esperado or (
                isinstance(v, (int, float)) and abs(float(leidos[e['id']][k]) - float(v)) < 1e-9), (e['id'], k)
    # Con las columnas que declara el perfil, se escriben esas y se dice cuáles del contrato quedan fuera.
    otro = escribir_libro_red(elementos, tmp_path / 'r.xlsx', {'columnas': {'id': 'ID', 'tipo': 'TIPO', 'kv': 'KV'}})
    assert otro['columnas'] == ['id', 'tipo', 'kv'] and 'desde' in otro['sin_columna']
    # Sin proyecto ni en el pedido ni en el perfil, el error lo dice antes de encolar.
    r = cliente.post('/api/pit/red/digsilent', json={'workspace_id': 'ws1', 'area': area})
    assert r.status_code == 422 and 'proyecto' in r.text

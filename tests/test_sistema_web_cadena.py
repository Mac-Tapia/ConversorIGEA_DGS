"""002:RF-48 a RF-52, 028:RF-52 a RF-55, 091:RF-36 a RF-38 — la cadena de ``tools/sistema_web.py`` de punta a punta:
retoma por su huella, se cancela, deja su error escrito y termina en los estudios y el informe; el escaneo pone en
operación los equipos del operador y se retoma; ``estudios_pf.py`` lleva el mismo arnés."""
from __future__ import annotations

import json
import random
import threading
from pathlib import Path
from types import SimpleNamespace

import fake_pf
import pytest
from apoyo import cargar_herramienta

from convertersmartgrid.adaptadores.pf_arnes import cancelado_por, huella_del_plan, informe_que_vale

SEMILLA = 20261205


@pytest.fixture(scope='module')
def sw():
    return cargar_herramienta('sistema_web.py', 'sistema_web_cadena')


@pytest.fixture(scope='module')
def escaneo():
    return cargar_herramienta('escanear_alimentador_pf.py', 'escanear_cadena', tools_en_path=True)


@pytest.fixture(scope='module')
def estudios():
    return cargar_herramienta('estudios_pf.py', 'estudios_cadena', tools_en_path=True)


# --- el arnés común: huella, retoma y cancelación ------------------------------------------------------------------

def test_huella_ignora_el_sello_y_cambia_con_lo_pedido():
    """002:RF-48 — la misma petición da la misma huella aunque cambie su sello; otro alimentador, otra."""
    rnd = random.Random(SEMILLA)
    feeders = [f'F{i}' for i in range(rnd.randint(2, 6))]
    a = {'project': 'P', 'feeders': feeders, 'estudio': 'flujo', 'stamp': 'x1', 'native_action_context': {'a': 1}}
    b = {**a, 'stamp': 'x2', 'native_action_context': {'b': 2}}
    assert huella_del_plan(a) == huella_del_plan(b)
    assert huella_del_plan({**a, 'feeders': feeders[:-1]}) != huella_del_plan(a)


def test_informe_que_vale_solo_el_terminado_del_mismo_plan(tmp_path):
    """002:RF-48 — se retoma el informe de la misma huella sin error; uno con error, cancelado o de otro plan, no."""
    huella = huella_del_plan({'project': 'P'})
    ruta = tmp_path / 'r.json'
    ruta.write_text(json.dumps({'huella': huella, 'medidas': {}}), encoding='utf-8')
    assert informe_que_vale(ruta, huella) == {'huella': huella, 'medidas': {}}
    assert informe_que_vale(ruta, 'otra') is None
    for malo in ({'error': 'x'}, {'cancelado': True}, {'no_terminado': True}):
        ruta.write_text(json.dumps({'huella': huella, **malo}), encoding='utf-8')
        assert informe_que_vale(ruta, huella) is None
    assert informe_que_vale(None, huella) is None and informe_que_vale(tmp_path / 'no', huella) is None


def test_cancelado_por_el_fichero(tmp_path):
    """002:RF-49 — la cancelación cooperativa: el guion mira si apareció el fichero."""
    marca = tmp_path / 'cancelar.flag'
    mirar = cancelado_por(marca)
    assert not mirar() and not cancelado_por(None)()
    marca.write_text('1')
    assert mirar()


# --- estudios_pf.py --------------------------------------------------------------------------------------------------

def test_estudios_retoma_sin_conectar_y_cancela_antes_de_empezar(estudios, tmp_path, monkeypatch):
    """002:RF-48 / 002:RF-49 — con ``--retomar`` del mismo plan, el informe se da sin abrir DIgSILENT; cancelado antes
    de empezar, no se ejecuta y lo dice."""
    plan = {'project': 'P', 'feeders': ['F1'], 'estudio': 'flujo', 'caso': 'sin', 'stamp': 's'}
    ruta_plan = tmp_path / 'plan.json'
    ruta_plan.write_text(json.dumps(plan), encoding='utf-8')
    previo = tmp_path / 'previo.json'
    previo.write_text(json.dumps({'huella': huella_del_plan(plan), 'caso': 'Sin proyecto', 'medidas': {'F1': {}}}),
                      encoding='utf-8')
    monkeypatch.setattr(estudios, 'native_action_block_report', lambda *a, **k: None)
    import convertersmartgrid.adaptadores.pf_arnes as arnes

    monkeypatch.setattr(arnes, 'conectar', lambda *a, **k: pytest.fail('no debía conectar con DIgSILENT'))
    salida = tmp_path / 'salida.json'
    assert estudios.main(['--plan', str(ruta_plan), '--output-json', str(salida), '--retomar', str(previo)]) == 0
    hecho = json.loads(salida.read_text(encoding='utf-8'))
    assert hecho['retomado_de'] == 'previo.json' and hecho['medidas'] == {'F1': {}}
    informe, rc = estudios.ejecutar(object(), plan, cancelado=lambda: True)
    assert rc == 2 and informe['cancelado'] and informe['huella'] == huella_del_plan(plan)


# --- el escaneo: operación, cancelación y retoma --------------------------------------------------------------------

class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _equipo(clase_nombre: str, **kw):
    interruptor = _Obj(on_off=0)
    barra = _Obj(outserv=0, **{'m:u': 1.0})
    celda = _Obj(cterm=barra, GetContents=lambda patron: [interruptor])
    return _Obj(loc_name=clase_nombre, bus1=celda, bus2=celda, **kw), interruptor


def test_ficha_operativa_corrige_bancos_y_no_toca_maniobras(escaneo):
    """028:RF-52 / 028:RF-53 — un banco del operador fuera de servicio, sin escalones y con la celda abierta se corrige;
    un tramo abierto se dice, sin corregirse: puede ser una maniobra del operador."""
    banco, _ = _equipo('BANCO_X', outserv=1, ncapa=0, ncapx=2, qcapn=0.3)
    ficha, _barras, interruptores = escaneo._ficha_operativa(banco, 'ElmShnt')
    assert {q for q, _v, _m in ficha['correcciones']} == {'outserv', 'interruptores', 'ncapa'}
    assert len(interruptores) == 1
    tramo, _ = _equipo('TRAMO_X', outserv=1)
    ficha, _b, _i = escaneo._ficha_operativa(tramo, 'ElmLne')
    assert ficha['correcciones'] == []
    assert any('maniobra del operador' in m for m in ficha['sin_arreglo'])


def test_operacion_corrige_en_su_variacion_solo_si_se_pide(escaneo, monkeypatch):
    """028:RF-52 — sin pedirlo, solo se avisa; pedido y en «Sin proyecto», se corrige en ``Operacion_<sello>`` y la
    grabación vuelve a la etapa que estaba."""
    import cargas_pf

    rnd = random.Random(SEMILLA)
    feeders = [f'F{i}' for i in range(1, rnd.randint(2, 4))]
    creadas = []
    etapa_previa = _Obj(Activate=lambda *a: None)
    # 028:RF-65: sin variaciones del operador activas, todo se corrige en ``Operacion_<sello>``.
    app = SimpleNamespace(GetRecordingStage=lambda: etapa_previa, GetActiveStudyCase=lambda: _Obj(iStudyTime=0),
                          GetActiveNetworkVariations=lambda: [])
    monkeypatch.setattr(cargas_pf, 'crear_variacion',
                        lambda app, nombre, tipo: creadas.append(nombre) or (_Obj(loc_name=nombre), None))
    monkeypatch.setattr(cargas_pf, 'flujo_de_carga', lambda app: {'converged': True})
    monkeypatch.setattr(escaneo, '_del_operador', lambda *a: True)
    monkeypatch.setattr(escaneo, '_antes_de_todos_los_casos', lambda *a: None)
    monkeypatch.setattr(escaneo, '_retirar_operacion_sin_efecto', lambda *a, **k: [])

    def informe_y_alims():
        bancos = {f: _equipo(f'BANCO_{f}', outserv=1, ncapa=1, ncapx=1, qcapn=0.3, GetClassName=lambda: 'ElmShnt')
                  for f in feeders}
        alims = SimpleNamespace(elm={f: None for f in feeders},
                                objetos=lambda f, clase: [bancos[f][0]] if clase == 'ElmShnt' else [])
        return {'alimentadores': {f: {} for f in feeders}, 'avisos': []}, alims, bancos

    informe, alims, bancos = informe_y_alims()
    escaneo._operacion(app, alims, feeders, {}, set(), {}, informe, True)
    assert informe['operacion']['por_corregir'] == len(feeders) and not creadas
    assert any('la calibración los corrige antes de aplicar' in a for a in informe['avisos'])
    assert all(b.outserv == 1 for b, _ in bancos.values())
    informe, alims, bancos = informe_y_alims()
    escaneo._operacion(app, alims, feeders, {}, set(), {'poner_en_operacion': True, 'stamp': 'S1'}, informe, True)
    assert creadas == ['Operacion_S1'] or creadas[0].endswith('S1')
    assert all(b.outserv == 0 and i.on_off == 1 for b, i in bancos.values())
    assert len(informe['operacion']['corregidos']) == 2 * len(feeders)
    assert informe['operacion']['flujo'] == {'converge': True}


def test_escaneo_se_cancela_entre_alimentadores_y_se_retoma(escaneo):
    """028:RF-54 / 028:RF-55 — cancelado, quedan pendientes y la orden sale bien; con el informe cortado del mismo
    plan, lo ya leído no se vuelve a leer, y de otro plan no se aprovecha nada."""
    rnd = random.Random(SEMILLA)
    feeders = tuple(f'F{i}' for i in range(1, rnd.randint(3, 5)))
    app = fake_pf.proyecto(alimentadores=feeders, cargas_por_alim=3, bt=True, flujo=True)
    plan = {'project': 'P', 'feeders': list(feeders)}
    cortado, rc = escaneo.ejecutar(app, plan, cancelado=lambda: True)
    assert rc == 0 and cortado['cancelado'] and cortado['pendientes'] == list(feeders)
    completo, rc = escaneo.ejecutar(app, plan)
    assert rc == 0 and not completo['cancelado']
    previo = {**completo, 'pendientes': list(feeders[1:])}
    retomado, _rc = escaneo.ejecutar(app, plan, previo=previo)
    assert retomado['retomados'] == [feeders[0]]
    assert retomado['alimentadores'][feeders[0]] == completo['alimentadores'][feeders[0]]
    otro, _rc = escaneo.ejecutar(app, {**plan, 'anio_casos': 2031}, previo=previo)
    assert 'retomados' not in otro


# --- la cadena de sistema_web.py -------------------------------------------------------------------------------------

class WebCadena:
    """La web para los estudios y el informe: el último ajuste, el plan, el trabajo y el resumen."""

    def __init__(self, *, fallido=False):
        self.posts: list[str] = []
        self.fallido = fallido

    def get(self, ruta, **kw):
        assert ruta == '/demanda/ajuste/ultimo'
        return {'ajuste': {'id': 'AJ1', 'finished_at': 100.0}}

    def post(self, ruta, **kw):
        self.posts.append(ruta)
        if ruta == '/pf/estudios/plan':
            return {'token': 'abcdef012345', 'avisos': []}
        if ruta.endswith('/ejecutar'):
            return {'id': 'J1', 'title': 'Estudios'}
        if ruta.endswith('/resumen'):
            return {'docx': 'resumen.docx', 'xlsx': None, 'huecos': []}
        raise AssertionError(ruta)

    def esperar(self, trabajo, limite_s=0):
        estudios = [{'estudio': 'flujo', 'caso': 'Sin proyecto', 'error': 'no converge' if self.fallido else None}]
        return {'id': trabajo['id'], 'status': 'done', 'result': {'estudios': estudios}}

    def trabajo(self, ident):
        # 091:RF-49: el resultado del trabajo ya hecho, sin medidas: la retomada dice lo guardado.
        return self.esperar({'id': ident})


def test_estudios_e_informe_al_final_sin_repetir(sw, tmp_path, monkeypatch):
    """091:RF-36 / 091:RF-37 — los estudios y luego el resumen; con la misma calibración y obras, no se repiten; con
    otras obras, sí."""
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'cadena.json'))
    web = WebCadena()
    assert sw.estudios_e_informe(web, 'P', ['F1'], ['flujo'], informe=True) == 0
    assert web.posts == ['/pf/estudios/plan', '/pf/estudios/abcdef012345/ejecutar', '/pf/estudios/abcdef012345/resumen']
    registro = json.loads((tmp_path / 'cadena.json').read_text(encoding='utf-8'))['pasos']
    assert registro['estudios']['estado'] == 'hecho' and registro['informe']['docx'] == 'resumen.docx'
    web2 = WebCadena()
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'cadena.json'))
    assert sw.estudios_e_informe(web2, 'P', ['F1'], ['flujo'], informe=True) == 0
    assert web2.posts == []
    sw.CADENA.anotar('con_proyecto', 'hecho', huella_obras='otras')
    assert sw.estudios_e_informe(web2, 'P', ['F1'], ['flujo'], informe=False) == 0
    assert web2.posts == ['/pf/estudios/plan', '/pf/estudios/abcdef012345/ejecutar']


def test_estudio_fallido_queda_escrito_sin_borrar_lo_anterior(sw, tmp_path, monkeypatch):
    """091:RF-38 / 002:RF-50 — un estudio con error deja el paso «con_fallos» con su motivo, la orden sale con 1 y los
    pasos anteriores siguen en el registro y en ``--resumen-json``."""
    resumen = tmp_path / 'resumen.json'
    monkeypatch.setattr(sw, '_RESUMEN', [resumen])
    resumen.write_text(json.dumps({'pendientes': ['F9']}), encoding='utf-8')
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'cadena.json'))
    sw.CADENA.anotar('calibracion', 'hecho', trabajo='J0')
    assert sw.estudios_e_informe(WebCadena(fallido=True), 'P', [], ['flujo'], informe=True) == 1
    datos = json.loads(resumen.read_text(encoding='utf-8'))
    pasos = datos['cadena']['pasos']
    assert pasos['calibracion']['estado'] == 'hecho' and datos['pendientes'] == ['F9']
    assert pasos['estudios']['estado'] == 'con_fallos' and 'no converge' in pasos['estudios']['fallidos'][0]
    assert 'informe' not in pasos


def test_error_de_un_paso_en_el_registro(sw, tmp_path, monkeypatch):
    """002:RF-50 — un error se dice y queda en el paso en curso, con su texto."""
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'c.json'))
    sw.CADENA.empezar('conversion')
    sw._error('la web no convirtió')
    paso = json.loads((tmp_path / 'c.json').read_text(encoding='utf-8'))['pasos']['conversion']
    assert paso['estado'] == 'error' and paso['error'] == 'la web no convirtió'


def test_web_cancelada_no_lanza_y_cancela_el_trabajo_en_curso(sw, tmp_path, monkeypatch):
    """002:RF-49 / 002:RF-51 — con el fichero de cancelación, no se lanza nada más por la web; el trabajo en curso se
    cancela por su ruta y se espera a que termine."""
    marca = tmp_path / 'cancelar.flag'
    web = sw.Web('http://127.0.0.1:1', 'E', cancelar=marca)
    estados = iter(['running', 'running', 'cancelled'])
    pedidos = []
    monkeypatch.setattr(web, '_pedir', lambda metodo, ruta, **kw: {'status': next(estados), 'id': 'J'})
    monkeypatch.setattr(web, '_una', lambda metodo, ruta, **kw: pedidos.append((metodo, ruta)))
    monkeypatch.setattr(sw.time, 'sleep', lambda s: marca.write_text('1'))
    with pytest.raises(sw.Cancelado):
        web.esperar({'id': 'J', 'title': 'Calibración'})
    assert pedidos == [('POST', '/api/jobs/J/cancel')]
    with pytest.raises(sw.Cancelado):
        web.post('/pf/estudios/plan', json={})


def test_main_cancelada_sale_con_4_y_lo_anota(sw, tmp_path, monkeypatch):
    """002:RF-49 / 002:RF-50 — la orden cancelada sale con el código 4, el de la web, y el paso queda «cancelado»;
    un error sale con 2 y queda escrito."""
    from convertersmartgrid.presentacion.web import services

    assert services.CADENA_CANCELADA == sw.CANCELADO
    monkeypatch.setattr(sw, 'otro_guion_del_espacio', lambda espacio: None)
    registro = tmp_path / 'cadena.json'
    base = ['--espacio', 'E', '--zonal', 'Z', '--demanda-dir', str(tmp_path), '--registro-cadena', str(registro)]

    def cancelada(args, web):
        sw.CADENA.empezar('calibracion')
        raise sw.Cancelado('cancelada')

    monkeypatch.setattr(sw, '_calibrar_y_obras', cancelada)
    assert sw.main(base) == sw.CANCELADO
    assert json.loads(registro.read_text(encoding='utf-8'))['pasos']['calibracion']['estado'] == 'cancelado'

    def falla(args, web):
        sw.CADENA.empezar('conversion')
        raise RuntimeError('POST /convert: 500')

    monkeypatch.setattr(sw, '_calibrar_y_obras', falla)
    assert sw.main(base) == 2
    paso = json.loads(registro.read_text(encoding='utf-8'))['pasos']['conversion']
    assert paso['estado'] == 'error' and '500' in paso['error']


def test_main_sigue_con_estudios_tras_calibrar(sw, tmp_path, monkeypatch):
    """091:RF-36 — con ``--estudios`` e ``--informe``, tras la calibración (aunque alguno quede sin validar) van los
    estudios del proyecto del grupo."""
    monkeypatch.setattr(sw, 'otro_guion_del_espacio', lambda espacio: None)
    monkeypatch.setattr(sw, '_calibrar_y_obras', lambda args, web: 1)
    monkeypatch.setattr(sw.Web, 'get', lambda self, ruta, **kw: {'pf_projects': {'SISTEMA_Z': 'PROY'}})
    pedidos = []
    monkeypatch.setattr(sw, 'estudios_e_informe', lambda web, proyecto, feeders, estudios, *, informe: (
        pedidos.append((proyecto, feeders, estudios, informe)) or 0))
    rc = sw.main(['--espacio', 'E', '--zonal', 'Z', '--demanda-dir', str(tmp_path), '--registro-cadena',
                  str(tmp_path / 'c.json'), '--estudios', 'flujo', 'cortocircuito', '--informe'])
    assert rc == 1 and pedidos == [('PROY', [], ['flujo', 'cortocircuito'], True)]


# --- la web: las opciones de la consola y lo que guarda -------------------------------------------------------------

def test_opciones_de_la_cadena_desde_la_web(tmp_path):
    """002:RF-52 — lo que solo daba la consola llega como argumentos de ``sistema_web.py``; el traslado del operador
    sale del escaneo guardado, y sin él se dice."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import RecalibrarIn

    body = RecalibrarIn(project='P', periodo='2026', recalibrar_todo=True, maxima='propia',
                        corregir_cabecera=[{'medidor': 'M1', 'factor': 1.5}], con_proyecto=['f1'], capex='capex.xlsx',
                        tipo_cambio=3.7, estudios=['flujo'], informe=True, trasladar_desde='OTRO')
    ws = SimpleNamespace(escaneo={'OTRO': {'alimentadores': {}}}, plans_dir=tmp_path)
    args = services.opciones_de_la_cadena(ws, 'J1', body.cadena())
    texto = ' '.join(args)
    for esperado in ('--maxima propia', '--recalibrar-todo', '--informe', '--corregir-cabecera M1 1.5',
                     '--con-proyecto F1', '--capex capex.xlsx', '--tipo-cambio 3.7', '--estudios flujo'):
        assert esperado in texto, (esperado, texto)
    traslado = Path(args[args.index('--trasladar-operador') + 1])
    assert json.loads(traslado.read_text(encoding='utf-8')) == {'alimentadores': {}}
    assert services.opciones_de_la_cadena(ws, 'J2', RecalibrarIn(project='P', periodo='2026').cadena()) == []
    # 004:RF-128: la tasa escrita en la web llega a la consola; la de la máxima de cabecera, no la de las fijas.
    assert services.opciones_de_la_cadena(ws, 'J4', RecalibrarIn(project='P', periodo='2026',
                                                                  crecimiento=0.05).cadena()) == ['--crecimiento', '0.05']
    with pytest.raises(services.UserError):
        services.opciones_de_la_cadena(SimpleNamespace(escaneo={}, plans_dir=tmp_path), 'J3',
                                       {'trasladar_desde': 'NADIE'})


def test_004_rf129_rango_de_tasas_desde_la_web(tmp_path):
    """004:RF-129 — «hasta (%)» y «paso (%)» de la web llegan a ``sistema_web.py`` como ``--crecimiento-hasta`` y
    ``--crecimiento-paso``, tras la tasa de partida; sin «hasta» no hay cadena de tasas y el paso solo no se admite."""
    from pydantic import ValidationError

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import RecalibrarIn

    ws = SimpleNamespace(escaneo={}, plans_dir=tmp_path)
    rnd = random.Random(SEMILLA)
    desde = round(rnd.uniform(0, 0.05), 3)
    hasta = round(desde + rnd.uniform(0.01, 0.05), 3)
    args = services.opciones_de_la_cadena(ws, 'J', RecalibrarIn(project='P', periodo='2026', crecimiento=desde,
                                                                crecimiento_hasta=hasta, crecimiento_paso=0.01).cadena())
    texto = ' '.join(args)
    assert f'--crecimiento-hasta {hasta:g}' in texto and '--crecimiento-paso 0.01' in texto
    assert (f'--crecimiento {desde:g}' in texto) == bool(desde)
    with pytest.raises(ValidationError):
        RecalibrarIn(project='P', periodo='2026', crecimiento=hasta, crecimiento_hasta=desde)
    with pytest.raises(ValidationError):
        RecalibrarIn(project='P', periodo='2026', crecimiento_paso=0.01)


def test_verdad_del_sistema_lleva_la_cadena(tmp_path):
    """002:RF-50 — el resultado del trabajo de la web lleva el registro de la cadena."""
    from convertersmartgrid.presentacion.web import services

    ruta = tmp_path / 'r.json'
    ruta.write_text(json.dumps({'cadena': {'pasos': {'estudios': {'estado': 'error', 'error': 'x'}}},
                                'pendientes': ['F1']}), encoding='utf-8')
    assert services._verdad_del_sistema(ruta, 0)['cadena']['pasos']['estudios']['error'] == 'x'
    assert services._verdad_del_sistema(ruta, 1)['pendientes'] == ['F1']
    assert 'cadena' not in services._verdad_del_sistema(tmp_path / 'no.json', 0)


def test_estudios_retomables_solo_de_corridas_cortadas(tmp_path):
    """002:RF-48 — la web reutiliza los estudios terminados de una corrida cortada del mismo proyecto; de una terminada
    o de otro proyecto, no."""
    from convertersmartgrid.presentacion.web import services

    for token, proyecto, estado in (('t1', 'P', 'cancelada'), ('t2', 'P', 'terminada'), ('t3', 'Q', 'fallida'),
                                    ('t4', 'P', 'en_curso')):
        (tmp_path / f'inf_{token}.json').write_text('{}', encoding='utf-8')
        (tmp_path / f'inf_{token}_malo.json').write_text('{}', encoding='utf-8')
        (tmp_path / f'estudios_corrida_{token}.json').write_text(json.dumps({
            'token': token, 'project': proyecto, 'estado': estado,
            'estudios': [{'report': f'inf_{token}.json'}, {'report': f'inf_{token}_malo.json', 'error': 'x'}]}),
            encoding='utf-8')
    ws = SimpleNamespace(out_dir=tmp_path)
    nombres = {p.name for p in services._estudios_retomables(ws, 'P', 't4')}
    assert nombres == {'inf_t1.json'}


def test_escaneo_de_la_web_pide_operacion_y_retoma_el_cortado(tmp_path, monkeypatch):
    """028:RF-52 / 028:RF-54 / 028:RF-55 — la web pide la operación al guion; un escaneo cortado se guarda, se dice
    cancelado y el siguiente pasa ``--retomar`` con su informe."""
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.jobs import JobCancelled

    pedidos = []
    respuesta = {'project': 'P', 'alimentadores': {'F1': {'generadores': [], 'bancos': [], 'cargas_cambiadas': []}},
                 'cancelado': True, 'pendientes': ['F2'], 'avisos': []}

    def guion(ws, ctx, script, plan, **kw):
        pedidos.append((plan, kw))
        (tmp_path / 'escaneo.json').write_text('{}', encoding='utf-8')
        return 0, dict(respuesta), tmp_path / 'escaneo.json'

    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, p: 'carpeta')
    monkeypatch.setattr(services, '_red_de_la_fuente_del_plan', lambda ws, p: {})
    ws = SimpleNamespace(escaneo={}, out_dir=tmp_path, calibraciones={}, lock=threading.Lock(), save=lambda: None)
    ctx = SimpleNamespace(log=lambda *a, **k: None)
    with pytest.raises(JobCancelled):
        services.escanear_alimentadores(ws, ctx, 'P', ['F1', 'F2'], operacion=True)
    plan, kw = pedidos[0]
    assert plan['poner_en_operacion'] is True and kw['cancelable'] is True and kw['args'] == ()
    assert ws.escaneo['P']['informe_json'] == 'escaneo.json'
    respuesta['cancelado'] = False
    services.escanear_alimentadores(ws, ctx, 'P', ['F1', 'F2'])
    plan, kw = pedidos[1]
    assert plan['poner_en_operacion'] is False and kw['args'][0] == '--retomar'
    # 028:RF-54: el escaneo que precede a la calibración no se corta; la cancelación la recoge la calibración.
    services._escanear_sin_bloquear(ws, ctx, 'P', ['F1'], None, operacion=True)
    assert pedidos[2][1]['cancelable'] is False


def test_091_rf46_con_un_estudio_fallido_el_cuadre_se_calcula_igual(sw, tmp_path, monkeypatch):
    """091:RF-46 — Ica (08-12): «Con proyecto» no convergió y la orden terminaba sin el cuadre de «Sin proyecto»."""
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'cadena.json'))
    llamadas = []
    monkeypatch.setattr(sw, 'cuadre_y_diagnostico',
                        lambda web, p, f, r: llamadas.append(r) or (0, {'cuadre': [{'alimentador': 'F1'}],
                                                                        'diagnostico': []}))
    assert sw.estudios_e_informe(WebCadena(fallido=True), 'P', ['F1'], ['flujo'], informe=False) == 1
    assert len(llamadas) == 1
    paso = json.loads((tmp_path / 'cadena.json').read_text(encoding='utf-8'))['pasos']['estudios']
    assert paso['estado'] == 'con_fallos' and paso['cuadre'] == [{'alimentador': 'F1'}]

def test_091_rf47_lo_que_no_cuadro_se_recalibra_una_vez(sw, tmp_path):
    """091:RF-47. Ica (2026-12-08): SM220, TA124 y SM119 no cuadraban y la orden siguiente no los recalibró."""
    ruta = tmp_path / 'cadena.json'
    cadena = sw.Cadena(ruta)
    cadena.anotar('estudios', 'con_fallos', cuadre=[
        {'alimentador': 'IC103', 'estado': 'cuadra'}, {'alimentador': 'SM220', 'estado': 'no cuadra'},
        {'alimentador': 'TA124', 'estado': 'no cuadra'}])
    assert sw.sin_cuadrar_de_la_cadena(cadena) == (['SM220', 'TA124'], [])
    # Recalibrados por su cuadre; TA124 cuadra después y SM220 no: SM220 queda por revisar, sin bucle.
    cadena.anotar('calibracion', 'hecho', recalibrados_por_cuadre=['SM220', 'TA124'])
    cadena.anotar('estudios', 'hecho', cuadre=[
        {'alimentador': 'SM220', 'estado': 'no cuadra'}, {'alimentador': 'TA124', 'estado': 'cuadra'}])
    leida = sw.Cadena(ruta)
    assert sw.sin_cuadrar_de_la_cadena(leida) == ([], ['SM220'])


# --- 022:RF-137: la cola de sistemas ---------------------------------------------------------------------------------
def test_022_rf137_la_cola_de_sistemas_corre_cada_sistema_por_su_cuenta(sw, monkeypatch, tmp_path):
    """022:RF-137 — usuario (13-12): «cada sistema es individual; solo por avance se hace en cola, nada está encadenado».
    La cola va en la orden: cada sistema con las opciones generales y sin las de otro; uno que no cierra o cae no para a
    los demás. Solo la cancelación del operador para la cola."""
    vistos, codigos = [], {}
    monkeypatch.setattr(sw, 'otro_guion_del_espacio', lambda espacio: None)

    def un_sistema(args):
        sw.FUERA_DE_SERVICIO['DE_' + args.zonal] = 'apuntado por este sistema'
        vistos.append((args.zonal, args.reconvertir, args.recalibracion, args.proyecto, args.periodo,
                       sorted(sw.FUERA_DE_SERVICIO)))
        return codigos.get(args.zonal, 0)
    monkeypatch.setattr(sw, '_un_sistema', un_sistema)
    orden = ['--espacio', 'E', '--zonal', 'Ica', '--demanda-dir', str(tmp_path), '--periodo', '2026', '--recalibracion',
             '--proyecto', 'P_ICA', '--y-despues', 'Chincha:reconvertir', 'Nasca']
    assert sw.main(orden) == 0
    assert vistos == [('Ica', False, True, 'P_ICA', '2026', ['DE_Ica']),
                      ('Chincha', True, False, None, '2026', ['DE_Chincha']),
                      ('Nasca', False, False, None, '2026', ['DE_Nasca'])], 'un sistema heredó lo de otro'
    vistos.clear()
    codigos['Ica'] = 1                                      # Ica no cierra: Chincha y Nasca corren igual
    assert sw.main(orden) == 1 and [v[0] for v in vistos] == ['Ica', 'Chincha', 'Nasca']
    vistos.clear()
    codigos['Ica'] = 0

    def cae_en_chincha(args):
        if args.zonal == 'Chincha':
            raise RuntimeError('sin conexión')
        return un_sistema(args)
    monkeypatch.setattr(sw, '_un_sistema', cae_en_chincha)
    assert sw.main(orden) == 1 and [v[0] for v in vistos] == ['Ica', 'Nasca'], 'un sistema que cae paró a los demás'
    monkeypatch.setattr(sw, '_un_sistema', un_sistema)
    vistos.clear()
    codigos.update(Ica=0, Chincha=sw.CANCELADO)
    assert sw.main(orden) == sw.CANCELADO and [v[0] for v in vistos] == ['Ica', 'Chincha']
    with pytest.raises(SystemExit):
        sw.main(['--espacio', 'E', '--zonal', 'Ica', '--demanda-dir', str(tmp_path), '--y-despues', 'Chincha:otra'])
    with pytest.raises(SystemExit):
        sw.main(['--espacio', 'E', '--red', 'SM218', '--demanda-dir', str(tmp_path), '--y-despues', 'Chincha'])


# --- 042:RF-192: el camino del proyecto nuevo -------------------------------------------------------------------------
class _Parar(Exception):
    """Corta la orden en cuanto queda anotado lo que la prueba mira."""


class _WebConversion:
    """La web hasta la conversión: sin trabajos, con la fuente cargada y los proyectos vinculados del espacio."""

    def __init__(self, vinculados):
        self.vinculados = dict(vinculados)

    def get(self, ruta, **kw):
        assert ruta == '', ruta
        return {'jobs': [], 'loaded': True, 'pf_projects': dict(self.vinculados)}

    def post(self, ruta, **kw):
        raise AssertionError(ruta)


def _hasta_la_conversion(sw, monkeypatch, tmp_path, *, vinculados=None, antes=None, recalibracion=False,
                         proyecto_existente=None, sin_fuente=False, ya_nuevo=False):
    """``correr`` hasta anotar el paso ``conversion``; devuelve ese paso y si la orden va por el camino nuevo."""
    ruta = tmp_path / 'cadena.json'
    ruta.write_text(json.dumps({'pasos': {'conversion': antes}} if antes else {'pasos': {}}), encoding='utf-8')

    class CadenaQueCorta(sw.Cadena):
        def anotar(self, nombre, estado, **campos):
            super().anotar(nombre, estado, **campos)
            if nombre == 'conversion' and estado == 'hecho':
                raise _Parar

    monkeypatch.setattr(sw, 'CADENA', CadenaQueCorta(ruta))
    monkeypatch.setattr(sw, 'FLUJO_NUEVO', ya_nuevo)
    monkeypatch.setattr(sw, 'RECALIBRACION', recalibracion)
    convertidos = []
    monkeypatch.setattr(sw, '_convertir_e_importar', lambda web, *, grupo, **k: (
        convertidos.append(grupo), (grupo, 'PROY_NUEVO'))[1])
    monkeypatch.setattr(sw, 'sin_conversion', lambda web, proyecto: sin_fuente)
    with pytest.raises(_Parar):
        sw.correr(_WebConversion(vinculados or {}), 'Z', demanda_dir=tmp_path, periodo=None, reconvertir=False,
                  transformadores=False, tension_pu=None, bancos=False, libros={},
                  proyecto_existente=proyecto_existente)
    return sw.CADENA.paso('conversion'), sw.FLUJO_NUEVO, convertidos


def _pedido_con_proyecto(sw, monkeypatch, tmp_path):
    """Lo que ``con_proyecto`` manda a ``/pf/obras/con-proyecto``, sin esperar el trabajo."""
    monkeypatch.setattr(sw, 'CADENA', sw.Cadena(tmp_path / 'cadena_obras.json'))
    pedidos = []

    class Web:
        def get(self, ruta, **kw):
            return {'jobs': []}

        def post(self, ruta, *, json=None, **kw):
            pedidos.append((ruta, json))
            raise _Parar

    with pytest.raises(_Parar):
        sw.con_proyecto(Web(), 'PROY_NUEVO', ['F1'])
    (ruta, cuerpo), = pedidos
    assert ruta == '/pf/obras/con-proyecto'
    return cuerpo


def test_042_rf192_la_orden_que_convierte_desde_cero_va_por_el_camino_nuevo(sw, monkeypatch, tmp_path):
    """042:RF-192 — usuario (2026-12-13): «no modifiques el flujo del existente o actualización; crea un nuevo flujo para
    este nuevo proyecto, pero no los mezcles: cada uno debe tener su propio camino». La orden que convierte e importa el
    sistema anota ``origen='nuevo'`` y su «Con proyecto» lleva ``flujo_nuevo``; al pasar al siguiente sistema de la cola
    (022:RF-137) no se hereda."""
    paso, nuevo, convertidos = _hasta_la_conversion(sw, monkeypatch, tmp_path)
    assert convertidos == ['SISTEMA_Z'] and paso['proyecto'] == 'PROY_NUEVO'
    assert nuevo and paso['origen'] == 'nuevo' and paso['nota'] == 'convertido e importado'
    assert _pedido_con_proyecto(sw, monkeypatch, tmp_path).get('flujo_nuevo') is True
    sw.reiniciar_estado_del_sistema()
    assert sw.FLUJO_NUEVO is False
    assert 'flujo_nuevo' not in _pedido_con_proyecto(sw, monkeypatch, tmp_path)


def test_042_rf192_al_retomar_el_proyecto_nuevo_sigue_por_su_camino(sw, monkeypatch, tmp_path):
    """042:RF-192 — la orden retomada (Pisco, cadena de ``sistema_web.py`` cortada tras importar) ya encuentra el
    proyecto vinculado y no lo convierte; la conversión anterior del mismo proyecto dice que nació nuevo (su ``origen``
    o, en un registro de antes, la nota «convertido e importado»), y sigue nuevo. La de otro proyecto no cuenta."""
    vinculados = {'SISTEMA_Z': 'PROY_NUEVO'}
    for antes in ({'estado': 'hecho', 'proyecto': 'PROY_NUEVO', 'origen': 'nuevo'},
                  {'estado': 'hecho', 'proyecto': 'PROY_NUEVO', 'nota': 'convertido e importado'}):
        paso, nuevo, convertidos = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados, antes=antes)
        assert not convertidos and nuevo and paso['origen'] == 'nuevo', (antes, paso)
        assert _pedido_con_proyecto(sw, monkeypatch, tmp_path).get('flujo_nuevo') is True
    otro = {'estado': 'hecho', 'proyecto': 'PROY_VIEJO', 'origen': 'nuevo'}
    paso, nuevo, _c = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados, antes=otro)
    assert not nuevo and paso['origen'] == 'existente'
    # Chincha (2026-12-13): la reconstrucción por medida de la misma orden importa otro proyecto del sistema; la orden
    # ya iba por el camino nuevo y lo sigue (en la siguiente del mismo proceso, la marca ya viene puesta).
    paso, nuevo, _c = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados, antes=otro,
                                           ya_nuevo=True)
    assert nuevo and paso['origen'] == 'nuevo'
    paso, nuevo, _c = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados, antes=otro,
                                           ya_nuevo=True, recalibracion=True)
    assert not nuevo, 'una recalibración nunca va por el camino nuevo'


def test_042_rf192_la_recalibracion_y_el_proyecto_existente_siguen_su_camino(sw, monkeypatch, tmp_path):
    """042:RF-192 — el proyecto que ya estaba (actualización por diferencias), la recalibración aunque el proyecto
    naciera nuevo y el proyecto propio de DIgSILENT (018:RF-25) no mandan ``flujo_nuevo``: su camino no cambia."""
    vinculados = {'SISTEMA_Z': 'PROY_NUEVO'}
    paso, nuevo, convertidos = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados)
    assert not convertidos and not nuevo and paso['origen'] == 'existente'
    assert paso['nota'] == 'ya importado: se actualiza por diferencias'
    assert 'flujo_nuevo' not in _pedido_con_proyecto(sw, monkeypatch, tmp_path)
    nacio_nuevo = {'estado': 'hecho', 'proyecto': 'PROY_NUEVO', 'origen': 'nuevo'}
    paso, nuevo, _c = _hasta_la_conversion(sw, monkeypatch, tmp_path, vinculados=vinculados, antes=nacio_nuevo,
                                           recalibracion=True)
    assert not nuevo and paso['origen'] == 'existente' and paso['nota'].startswith('recalibración')
    assert 'flujo_nuevo' not in _pedido_con_proyecto(sw, monkeypatch, tmp_path)
    propio = {'estado': 'hecho', 'proyecto': 'PROPIO', 'origen': 'nuevo'}
    paso, nuevo, convertidos = _hasta_la_conversion(sw, monkeypatch, tmp_path, antes=propio,
                                                    proyecto_existente='PROPIO', sin_fuente=True)
    assert not convertidos and not nuevo and paso['origen'] == 'existente'
    assert 'flujo_nuevo' not in _pedido_con_proyecto(sw, monkeypatch, tmp_path)
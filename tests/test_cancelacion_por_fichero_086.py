"""Spec 086, RF-183 y RF-184: los estudios sin calibración conservan el rol de «Sin proyecto» y «Con proyecto», y todo
trabajo de DIgSILENT que el operador puede cancelar para por el fichero de cancelación de su guion.

Salen de los recorridos e2e por módulo (L7, 2026-12-05): f15 estudiaba sin calibrar y el informe de 4.4 no encontraba
el flujo de «Sin proyecto»; f13, f14 y f16 cancelaban el «Caso base», deshacer un lote de cargas, la sustitución de
obras y el estudio del PIT matando el guion, sin que el informe dijera qué quedó hecho. Los guiones se prueban con el
doble de DIgSILENT (``fake_pf``) o con un guion falso; nunca con DIgSILENT real.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from apoyo import cargar_herramienta, esperar_trabajo
from apoyo_pf_web import guion_falso  # noqa: F401 - fixture de los guiones falsos
from test_estudios_pf_web import CON, SIN, _ejecutar, _plan, client  # noqa: F401 - client es fixture

#: Un ``estudios_pf.py`` falso que conecta (escribe una línea), y en las contingencias espera al fichero de cancelación
#: como el de verdad entre dos contingencias; anota con qué ``--cancel-file`` se le llamó.
ESTUDIOS_QUE_ESPERA = r'''
import argparse, json, time
from pathlib import Path
p = argparse.ArgumentParser()
for opcion in ('--plan', '--output-json', '--cancel-file'):
    p.add_argument(opcion)
a, _resto = p.parse_known_args()
plan = json.loads(Path(a.plan).read_text(encoding='utf-8'))
print('Conectado a DIgSILENT (simulado).', flush=True)
informe = {'recibido': plan, 'cancel_file': a.cancel_file, 'caso': plan['caso'], 'estudio': plan['estudio'],
           'avisos': [], 'medidas': {}}
if plan['estudio'] == 'contingencias':
    limite = time.time() + 30
    while time.time() < limite and not (a.cancel_file and Path(a.cancel_file).exists()):
        time.sleep(0.05)
    informe.update(cancelado=True, error='cancelado tras leer 0 de 3 contingencias: el N-1 no está completo')
else:
    informe['medidas'] = {f: {'converge': True, 'vm_min': 0.97, 'vm_min_barra': 'B1', 'vm_max': 1.0,
                              'vm_max_barra': 'B0', 'mas_cargado': 'L1', 'cargabilidad_max': 50.0,
                              'cabecera_kw': 1000.0, 'cabecera_kvar': 300.0, 'perdidas_kw': 20.0,
                              'barras': [['B0', 1.0], ['B1', 0.97]], 'elementos': [['L1', 'ElmLne', 50.0]]}
                          for f in plan['feeders']}
Path(a.output_json).write_text(json.dumps(informe), encoding='utf-8')
'''


# --------------------------------------------------------------------------- RF-183: estudios sin calibración
def test_086_rf183_sin_calibracion_sin_y_con_proyecto_conservan_su_rol(client):
    """086:RF-183 — sin calibración, «Sin proyecto» y «Con proyecto» elegidos por su nombre se estudian tal como están
    (el guion los recibe como casos del operador, 011:RF-131), pero la corrida guarda su rol: el informe de 4.4 encuentra
    el flujo de «Sin proyecto». Un caso cualquiera del operador sigue siendo solo eso."""
    from convertersmartgrid.presentacion.web import services

    otro = 'Caso del operador 7'
    wid = client.post('/api/workspaces').json()['id']
    plan = _plan(client, wid, None, feeders=['A1'], casos=[SIN, otro, CON], estudios=['flujo']).json()
    assert plan['calibrado'] is False
    estado = esperar_trabajo(client, _ejecutar(client, wid, plan['token']))
    assert estado['status'] == 'done', estado
    filas = estado['result']['estudios']
    assert [(e['rol'], e['caso']) for e in filas] == [('sin', SIN), ('caso', otro), ('con', CON)]
    ws = client.app.state.store.get(wid)
    recibidos = [json.loads((ws.out_dir / e['report']).read_text(encoding='utf-8'))['recibido'] for e in filas]
    assert [(p['caso'], p['nombre_caso']) for p in recibidos] == [('caso', SIN), ('caso', otro), ('caso', CON)]
    # Lo que lee el informe de 4.4: el flujo de «Sin proyecto» de esta corrida, por su rol.
    assert services.ultimo_estudio(ws, 'sin', 'P', 'A1')['medidas']['A1']['converge'] is True
    contexto = services.informes_contexto(ws, 'P', ['A1'])
    assert contexto['estudios']['sin'] is not None and 'A1' in contexto['estudios']['sin']['alimentadores']


def test_086_rf183_estudio_sin_calibrar_se_cancela_a_mitad_por_el_fichero(client, guion_falso):  # noqa: F811
    """086:RF-183 — un estudio sin calibrar recibe el fichero de cancelación; cancelar lo crea, el guion para entre dos
    contingencias y lo dice, y la corrida conserva el estudio terminado, con su rol, sin esperar al límite."""
    (guion_falso / 'falso_estudios_pf.py').write_text(ESTUDIOS_QUE_ESPERA, encoding='utf-8')
    wid = client.post('/api/workspaces').json()['id']
    plan = _plan(client, wid, None, feeders=['A1'], casos=[SIN]).json()
    job = _ejecutar(client, wid, plan['token'])
    limite = time.time() + 30
    while time.time() < limite:
        if ((client.get(f"/api/jobs/{job['id']}").json().get('progress') or {}).get('index', 0)) >= 1:
            break
        time.sleep(0.1)
    time.sleep(0.5)
    inicio = time.monotonic()
    client.post(f"/api/jobs/{job['id']}/cancel")
    estado = esperar_trabajo(client, job, timeout=60)
    assert time.monotonic() - inicio < 20, 'paró por el fichero, no por el límite del guion falso'
    assert estado['status'] == 'cancelled' and estado['result']['cancelado'] is True
    filas = {e['estudio']: e for e in estado['result']['estudios']}
    assert not filas['flujo']['error'] and filas['flujo']['rol'] == 'sin'
    assert 'cancelado' in filas['contingencias']['error'] and filas['contingencias']['rol'] == 'sin'
    ws = client.app.state.store.get(wid)
    bandera = json.loads((ws.out_dir / filas['contingencias']['report']).read_text(encoding='utf-8'))['cancel_file']
    assert bandera and bandera.endswith('.flag') and not Path(bandera).exists(), 'el fichero se retira al terminar'
    corrida = json.loads((ws.out_dir / f"estudios_corrida_{plan['token']}.json").read_text(encoding='utf-8'))
    assert corrida['estado'] == 'cancelada'


# --------------------------------------------------------------------------- RF-184: deshacer un lote de cargas
@pytest.fixture(scope='module')
def cargas_guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_cancelar_086', tools_en_path=True)


def test_086_rf184_deshacer_cargas_para_entre_dos_variaciones(cargas_guion):
    """086:RF-184 — deshacer un lote mira el fichero entre dos variaciones: lo borrado se queda borrado, lo que falta
    sale en ``pendientes`` y deshacer otra vez con el mismo informe sigue donde quedó."""
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas
    from test_cargas_pf_guion_007 import _app, _variaciones

    app = _app()
    plan = _plan_cargas(['F1'], nuevas=[_nueva('N1', barra='F1_B1'), _nueva('N2', barra='F1_B2')])
    aplicado, rc = cargas_guion.ejecutar(app, plan, simular=False)
    cargas = lambda: sorted(n for n in _variaciones(app) if n.startswith('Carga_'))  # noqa: E731
    assert rc == 0 and len(cargas()) == 2
    vistas = []

    def cancelado():
        vistas.append(1)
        return len(vistas) > 1                       # el operador cancela con la primera ya borrada
    informe, rc = cargas_guion.deshacer(app, plan, aplicado, simular=False, cancelado=cancelado)
    assert rc == 2 and informe['cancelado'] is True
    assert len(informe['variaciones']) == 1 and len(cargas()) == 1 and informe['pendientes'] == cargas()
    sigue, rc = cargas_guion.deshacer(app, plan, aplicado, simular=False)
    assert rc == 0 and not sigue['cancelado'] and cargas() == [] and sigue['no_estaban'] == informe['variaciones']


class _Ctx:
    """Contexto de trabajo con el registro en una lista y un ``run_process`` que deja el informe que se le diga."""

    def __init__(self, informe: dict, codigo: int = 0):
        self.informe, self.codigo = informe, codigo
        self.registro: list[str] = []
        self.ordenes: list[tuple[list[str], dict]] = []
        self.cancel = SimpleNamespace(is_set=lambda: False)

    def log(self, texto):
        self.registro.append(str(texto))

    def progress(self, *_a):
        pass

    def check_cancel(self):
        pass

    def run_process(self, cmd, **kw):
        cmd = [str(c) for c in cmd]
        self.ordenes.append((cmd, kw))
        Path(cmd[cmd.index('--output-json') + 1]).write_text(json.dumps(self.informe), encoding='utf-8')
        return self.codigo


def test_086_rf184_la_web_deshace_las_cargas_con_su_fichero_de_cancelacion(client, monkeypatch):
    """086:RF-184 — «Deshacer» un lote pasa ``--cancel-file`` al guion y cancela por él (no lo mata); un deshacer
    cancelado no es un error: el resultado dice qué se deshizo y qué queda."""
    from convertersmartgrid.presentacion.web import services

    wid = client.post('/api/workspaces').json()['id']
    ws = client.app.state.store.get(wid)
    token = 'lote086'
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    (ws.plans_dir / f'cargas_pf_{token}.json').write_text(json.dumps({'project': 'P'}), encoding='utf-8')
    (ws.out_dir / f'cargas_pf_aplicacion_{token}.json').write_text(json.dumps({'project': 'P'}), encoding='utf-8')
    monkeypatch.setattr(services, '_require_pf', lambda: (None, Path(sys.executable)))
    ctx = _Ctx({'project': 'P', 'modo': 'deshacer', 'cancelado': True, 'variaciones': ['Carga_N1'],
                'pendientes': ['Carga_N2']}, codigo=2)
    r = services.cargas_deshacer(ws, ctx, token)
    (cmd, kw), = ctx.ordenes
    assert cmd[cmd.index('--cancel-file') + 1] == str(kw['cancel_file'])
    assert r['informe']['cancelado'] is True and r['returncode'] == 2
    assert any('quedan Carga_N2' in linea for linea in ctx.registro), ctx.registro


# --------------------------------------------------------------------------- RF-184: la sustitución de obras
@pytest.mark.parametrize('cuando', ['antes', 'con_la_nueva'])
def test_086_rf184_la_sustitucion_cancelada_deja_la_vieja_activa(tmp_path, cuando):
    """086:RF-184 (098:RF-36) — la sustitución mira el fichero antes de tocar nada y con la nueva creada, antes de darla
    por buena: en los dos casos la vieja sigue, activa y entera; lo creado de la nueva se borra y el informe lo dice."""
    from test_obras_pf_guion import CON, _obra_terna
    from test_transferencia_operador import _activa, _con_obra_vieja, _existe

    obras = cargar_herramienta('obras_pf.py', f'obras_sustituir_cancelada_{cuando}', tools_en_path=True)
    app, _alims, f, vieja, plan = _con_obra_vieja(obras, tmp_path, 53)
    antes = {v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme', 1)}
    vistas = []

    def cancelado():
        vistas.append(1)
        return cuando == 'antes' or len(vistas) > 1
    informe, codigo = obras.sustituir(app, {**plan, 'obras': [_obra_terna(f, [CON], ('L2',))],
                                            'sustituir': {'variaciones': [vieja], 'operacion': [], 'alimentador': f}},
                                      cancelado=cancelado)
    assert codigo == 2 and informe['cancelado'] is True
    if cuando == 'con_la_nueva':
        assert not informe['sustitucion']['hecha'] and informe['sustitucion']['deshechas']
    assert _existe(app, vieja) and _activa(app, vieja), 'la vieja sigue, activa'
    assert {v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme', 1)} == antes
    assert not [e for e in obras.leer_aperturas(tmp_path / 'aperturas.json') if e.get('accion') == 'sustitucion']


def test_086_rf184_la_web_cancela_la_sustitucion_por_el_fichero(client, monkeypatch):
    """086:RF-184 — la sustitución de obras va con su fichero de cancelación como las demás obras; antes iba sin él y
    cancelar la mataba con la vieja apartada hasta la orden siguiente."""
    from convertersmartgrid.presentacion.web import services

    wid = client.post('/api/workspaces').json()['id']
    ws = client.app.state.store.get(wid)
    ws.obras = [{'id': 'o1', 'clase': 'terna', 'alimentador': 'A1', 'casos': [CON]}]
    pedidos = []

    def guion(_ws, _ctx, script, plan, **kw):
        pedidos.append((script, plan, kw))
        return 2, {'obras': [], 'cancelado': True, 'sustitucion': {'hecha': False, 'motivo': 'cancelada'}}, \
            ws.out_dir / 'obras_aplicacion.json'
    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'native_action_context', lambda _ws, _p, feeders, _a: {'feeders': list(feeders)})
    monkeypatch.setattr(services, '_gemelo', lambda *_a, **_k: None)
    services.obras_ejecutar(ws, _Ctx({}), 'P', ['A1'], None, '', simular=False,
                            sustituir={'variaciones': ['Obra_terna_1'], 'operacion': [], 'alimentador': 'A1'})
    (script, plan, kw), = pedidos
    assert script == 'obras_pf.py' and plan['sustituir'] and kw['cancelable'] is True


# --------------------------------------------------------------------------- RF-184: el «Caso base»
def test_086_rf184_el_caso_base_se_cancela_por_el_fichero(tmp_path, monkeypatch):
    """086:RF-184 — verificar el «Caso base» pasa ``--cancel-file`` al guion; el que vuelve cancelado sale «no
    verificado» con su motivo y los alimentadores que faltan no se empiezan."""
    from test_powerfactory_binding import _dos_espacios

    from convertersmartgrid.presentacion.web import services

    caso = _dos_espacios(tmp_path, monkeypatch)
    ctx = _Ctx({'cancelado': True, 'error': 'cancelado antes de comprobar la red: el «Caso base» no se verificó'},
               codigo=2)
    r = services.pf_verificar_base(caso.operador, ctx, caso.p_propio, [caso.propio])
    (cmd, kw), = ctx.ordenes
    assert cmd[cmd.index('--cancel-file') + 1] == str(kw['cancel_file'])
    fila, = r['feeders']
    assert fila['status'] == 'NO_VERIFICADO' and fila['cancelado'] is True and 'cancelado' in fila['motivo']


def test_086_rf184_el_guion_del_caso_base_para_entre_pasos(tmp_path):
    """086:RF-184 — con el fichero de cancelación el guion del «Caso base» sale con 2 y un informe que dice dónde paró;
    sin él, sigue."""
    guion = cargar_herramienta('powerfactory_acceptance.py', 'aceptacion_cancelar_086', tools_en_path=True)
    salida, bandera = tmp_path / 'informe.json', tmp_path / 'cancelar.flag'
    args = argparse.Namespace(cancel_file=str(bandera), output_json=str(salida))
    assert guion._salir_si_cancelado(args, 'comprobar la red') is None and not salida.exists()
    bandera.write_text('cancelar\n', encoding='utf-8')
    assert guion._salir_si_cancelado(args, 'comprobar la red') == 2
    informe = json.loads(salida.read_text(encoding='utf-8'))
    assert informe['cancelado'] is True and 'antes de comprobar la red' in informe['error']
    assert '--cancel-file' in guion._parser().format_help()


# --------------------------------------------------------------------------- RF-184: el PIT en DIgSILENT
def test_086_rf184_el_pit_en_digsilent_para_entre_dos_anios(monkeypatch):
    """086:RF-184 — el estudio del PIT en DIgSILENT mira el fichero entre dos años: los estudiados se quedan, sale con
    ``cancelado`` y el código 2, y el caso activo se restituye."""
    pit = cargar_herramienta('pit_pf.py', 'pit_pf_cancelar_086', tools_en_path=True)
    activados = []
    casos = {n: SimpleNamespace(loc_name=n, Activate=lambda n=n: activados.append(n)) for n in ('C2027', 'C2028')}
    previo = SimpleNamespace(loc_name='previo', Activate=lambda: activados.append('previo'))
    app = SimpleNamespace(GetProjectFolder=lambda _c: SimpleNamespace(GetContents=lambda *_a: list(casos.values())),
                          GetActiveStudyCase=lambda: previo)
    monkeypatch.setattr(pit, 'estado', lambda _app: {})
    monkeypatch.setattr(pit, '_ejecutar', lambda _app, e: {'estudio': e, 'ok': True})
    vistas = []

    def cancelado():
        vistas.append(1)
        return len(vistas) > 1
    plan = {'anios': {'2027': 'C2027', '2028': 'C2028'}, 'estudios': [pit.ESTUDIOS[0]]}
    informe, codigo = pit.estudiar(app, plan, cancelado=cancelado)
    assert codigo == 2 and informe['cancelado'] is True and list(informe['anios']) == ['2027']
    assert 'antes del año 2028' in informe['error'] and activados[-1] == 'previo'


def test_086_rf184_la_web_pasa_el_fichero_al_pit_en_digsilent():
    """086:RF-184 — la ruta del PIT en DIgSILENT llama a su guion cancelable, con el fichero; antes, sin él."""
    texto = (Path(__file__).resolve().parents[1] / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' /
             'app.py').read_text(encoding='utf-8')
    llamada = texto[texto.index("'pit_pf.py', plan,"):][:200]
    assert 'cancelable=True' in llamada, llamada


# --------------------------------------------------------------------------- RF-184: el agente en sombra
def test_086_rf184_el_agente_en_sombra_comprueba_la_cancelacion_entre_pasos(monkeypatch):
    """086:RF-184 — cancelada la propuesta del agente, no se lee la red ni se propone nada: antes esperaba a que el
    director terminara y registrara una propuesta que el operador ya no quería."""
    from convertersmartgrid.presentacion.web import agente_sombra
    from convertersmartgrid.presentacion.web.jobs import JobCancelled

    leidas = []
    monkeypatch.setattr(agente_sombra, 'exigir_vinculado', lambda _ws, p: p)
    monkeypatch.setattr(agente_sombra, 'politica_de_obras', lambda: object())
    monkeypatch.setattr(agente_sombra, 'red_del_proyecto', lambda *a: leidas.append(a) or {})

    class Cancelado(_Ctx):
        def check_cancel(self):
            raise JobCancelled()
    with pytest.raises(JobCancelled):
        agente_sombra.proponer(SimpleNamespace(id='W'), Cancelado({}), 'P', ['A1'], 'sin_proyecto', None)
    assert leidas == []

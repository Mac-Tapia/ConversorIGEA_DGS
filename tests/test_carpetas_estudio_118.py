"""Spec 118, RF-25: cada módulo en su carpeta de DIgSILENT del proyecto existente, sin pisar a otro ni al operador.

Medido en la rev. 2e4334ad6: el PIDE, el largo plazo y el corto plazo por años escribían en «PIDE/Año NN» y cada corrida
borraba los casos del mismo nombre (también los del operador); el PIT tenía dos claves de carpeta y la biblioteca de
tipos se creaba en la raíz del usuario. Pruebas con el doble de DIgSILENT (``tests/fake_pf.py``), sin datos reales.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.adaptadores.pit import obras_pfd
from convertersmartgrid.adaptadores.pit.motores import plan_pf
from convertersmartgrid.dominio import carpetas_estudio as ce
from convertersmartgrid.dominio.pit import PitError

LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100,
       'transformador_max_pct': 80}


@pytest.fixture(scope='module')
def pide():
    return cargar_herramienta('pide_pf.py', 'pide_pf_118', tools_en_path=True)


@pytest.fixture(scope='module')
def pit():
    return cargar_herramienta('pit_pf.py', 'pit_pf_118', tools_en_path=True)


@pytest.fixture(scope='module')
def obras():
    return cargar_herramienta('obras_pf.py', 'obras_pf_118', tools_en_path=True)


# --------------------------------------------------------------------------- la regla, sin DIgSILENT
def test_cada_modulo_y_tipo_tiene_su_carpeta():
    """118:RF-25 — PIDE en «PIDE/Año NN», largo plazo en «Largo plazo/Año NN», PIT en «PIT/Año NN»; el corto plazo por
    años en la del PIDE (es su cadena de años) y sus casos de siempre en la raíz; casos y escenarios con la misma ruta."""
    anio = random.Random().randint(0, 30)
    nn = f'Año {anio:02d}'
    assert ce.carpeta_estudio('pide', anio=anio).casos == ('PIDE', nn)
    assert ce.carpeta_estudio('largo_plazo', anio=anio).casos == ('Largo plazo', nn)
    assert ce.carpeta_estudio('pit', anio=anio).ruta_casos == f'PIT/{nn}'
    assert ce.carpeta_estudio('corto_plazo', 'por_anios', anio).casos == ('PIDE', nn)
    assert ce.carpeta_estudio('corto_plazo', 'casos').casos == ()
    assert ce.carpeta_estudio('pide', anio=anio, estudio_id='E1').ruta_escenarios == f'PIDE/E1/{nn}'
    assert {ce.carpeta_estudio(m, anio=anio).casos[0] for m in ('pide', 'largo_plazo', 'pit', 'vad', 'vnr')} == \
        {'PIDE', 'Largo plazo', 'PIT', 'VAD', 'VNR'}, 'ningún módulo comparte la carpeta de otro'
    with pytest.raises(ValueError):
        ce.carpeta_estudio('pide', 'largo_plazo')
    with pytest.raises(ValueError):
        ce.carpeta_estudio('desconocido')


def test_marca_tipo_del_plan_y_reutilizacion():
    """118:RF-25 — la marca del PIDE es la de siempre (030:RF-8) y la comparte el corto plazo; el largo plazo, la suya.
    El plan dice su tipo; lo marcado para el mismo estudio se reutiliza y lo demás es del operador."""
    assert ce.marca_del_caso('pide', None, 4, 'sin') == 'pide_04_sin'
    assert ce.marca_del_caso('corto_plazo', 'por_anios', 4, 'sin') == 'pide_04_sin'
    assert ce.marca_del_caso('largo_plazo', None, 12, 'con') == 'largo_plazo_12_con'
    assert ce.tipo_del_plan_pide({}) == ('pide', 'pide')
    assert ce.tipo_del_plan_pide({'corto_plazo': {'anios': [0]}}) == ('corto_plazo', 'por_anios')
    assert ce.tipo_del_plan_pide({'tipo_estudio': 'largo_plazo'}) == ('largo_plazo', 'largo_plazo')
    assert ce.tipo_del_plan_pide({'plazo': 'largo_plazo', 'corto_plazo': {}}) == ('largo_plazo', 'largo_plazo')
    with pytest.raises(ValueError):
        ce.tipo_del_plan_pide({'tipo_estudio': 'otro'})
    assert ce.reutilizacion(None, 'pide_04_sin', existe=False) == 'crear'
    assert ce.reutilizacion('pide_04_sin', 'pide_04_sin', existe=True) == 'reutilizar'
    assert ce.reutilizacion(None, 'pide_04_sin', existe=True) == 'del_operador'
    assert ce.reutilizacion('sin', 'pide_04_sin', existe=True) == 'del_operador', 'una copia del operador de un caso marcado'


def test_una_sola_clave_de_carpeta_del_pit_con_su_alias():
    """118:RF-25 — ``pit.digsilent.carpeta`` manda (y la de su área antes); ``pit.carpeta_digsilent`` se lee como alias;
    sin ninguna, ``None``: no se supone nombre."""
    assert ce.carpeta_proyectos_pit({'pit': {'carpeta_digsilent': 'Vieja'}}) == 'Vieja'
    ambos = {'pit': {'carpeta_digsilent': 'Vieja', 'digsilent': {'carpeta': 'Nueva',
                                                                  'areas': {'AD01': {'carpeta': 'Del área'}}}}}
    assert ce.carpeta_proyectos_pit(ambos) == 'Nueva'
    assert ce.carpeta_proyectos_pit(ambos, 'AD01') == 'Del área' and ce.carpeta_proyectos_pit(ambos, 'AD02') == 'Nueva'
    assert ce.carpeta_proyectos_pit({}) is None and ce.carpeta_proyectos_pit(None) is None
    assert obras_pfd.carpeta_pit_digsilent({'pit': {'digsilent': {'carpeta': 'Nueva'}}}) == 'Nueva'
    assert obras_pfd.carpeta_pit_digsilent({'pit': {'carpeta_digsilent': 'Vieja'}}) == 'Vieja'
    with pytest.raises(PitError, match='pit.digsilent.carpeta'):
        obras_pfd.carpeta_pit_digsilent({})


def test_sin_clave_el_plan_del_pit_va_a_la_carpeta_de_su_empresa():
    """118:RF-25 — sin carpeta en el pedido ni en el perfil, la del titular del área con la regla de las fuentes
    (``decidir_carpeta``): la suya, la del perfil; otra empresa, la de su nombre. Antes iba ``None`` y el guion caía en
    la del perfil aunque el proyecto fuera de otra empresa."""
    perfil = {'codigo_empresa': 'EMPA', 'carpeta_proyectos_pf': 'Proyectos EMPA',
              'pit': {'digsilent': {'proyecto': 'TR', 'casos': {'2031': 'C31'}}}}
    propia = SimpleNamespace(codigo='AD01', titulares=('EMPA',))
    ajena = SimpleNamespace(codigo='AD02', titulares=('EMPB',))
    assert plan_pf(perfil, propia, [2031])['folder'] == 'Proyectos EMPA'
    assert plan_pf(perfil, ajena, [2031])['folder'] == 'EMPB'
    assert plan_pf(perfil, ajena, [2031], carpeta='Pedida')['folder'] == 'Pedida', 'la del pedido manda'
    con_alias = {**perfil, 'pit': {**perfil['pit'], 'carpeta_digsilent': 'PIT-X'}}
    assert plan_pf(con_alias, ajena, [2031])['folder'] == 'PIT-X'


# --------------------------------------------------------------------------- PIDE y largo plazo en DIgSILENT (doble)
def _proyecto_pide(monkeypatch):
    casos_pf = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(casos_pf, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, bt=True, flujo=True, escenario=True)
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    base = {'variaciones': [], 'feeders': ['F1'], 'ajustes': [], 'excluidos': []}
    plan_casos = {'project': 'P', 'folder': None, 'feeders': ['F1'], 'base': base, 'caso_base_sin_verificar': {}}
    assert casos_pf.preparar_sin(app, plan_casos)[1] == 0 and casos_pf.preparar_con(app, plan_casos)[1] == 0
    casos_pf.caso(app, 'sin').Activate()
    return app, casos_pf


def _plan_pide(**extra):
    return {'project': 'P', 'feeders': ['F1'], 'case': 'sin_proyecto', 'tasa': 0.05, 'anios': [0, 4],
            'casos_por_anio': True, 'limites': LIM, 'native_action_context': contexto_nativo('P', ['F1'], 'pide'),
            **extra}


def _objetos(app, raiz, clave='study', clase='IntCase'):
    carpeta = next((x for x in app.carpetas[clave].GetContents('*.IntFolder') if x.loc_name == raiz), None)
    if carpeta is None:
        return {}
    return {(a.loc_name, c.loc_name): c for a in carpeta.GetContents('*.IntFolder') for c in a.GetContents(f'*.{clase}')}


def test_el_largo_plazo_no_pisa_al_pide_y_repetir_no_rehace(pide, monkeypatch):
    """118:RF-25 — el PIDE en «PIDE/Año NN» y el largo plazo en «Largo plazo/Año NN»: el segundo no toca los casos ni
    los escenarios del primero. Repetir cualquiera reutiliza lo suyo (los mismos objetos, marcados), sin borrar nada."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    assert pide.ejecutar(app, _plan_pide())[1] == 0
    del_pide = _objetos(app, 'PIDE')
    esc_pide = _objetos(app, 'PIDE', 'scen', 'IntScenario')
    assert set(del_pide) == {(a, c) for a in ('Año 00', 'Año 04') for c in ('Sin proyecto', 'Con proyecto')}
    informe, rc = pide.ejecutar(app, _plan_pide(tipo_estudio='largo_plazo'))
    assert rc == 0, informe
    assert informe['anios'][1]['casos']['sin']['caso'] == 'Largo plazo/Año 04/Sin proyecto'
    largo = _objetos(app, 'Largo plazo')
    assert set(largo) == set(del_pide)
    assert casos_pf.rol_de(largo[('Año 04', 'Con proyecto')]) == 'largo_plazo_04_con'
    assert _objetos(app, 'PIDE') == del_pide and _objetos(app, 'PIDE', 'scen', 'IntScenario') == esc_pide
    assert casos_pf.rol_de(del_pide[('Año 04', 'Sin proyecto')]) == 'pide_04_sin'
    for _ in range(2):
        assert pide.ejecutar(app, _plan_pide())[1] == 0
        assert pide.ejecutar(app, _plan_pide(tipo_estudio='largo_plazo'))[1] == 0
    assert _objetos(app, 'PIDE') == del_pide and _objetos(app, 'Largo plazo') == largo
    assert not [o for o in app.borrados if o.GetClassName() in ('IntCase', 'IntScenario')], 'nada se borró'
    assert all(casos_pf.rol_de(e) == f'pide_{a[-2:]}_{"sin" if c == "Sin proyecto" else "con"}'
               for (a, c), e in _objetos(app, 'PIDE', 'scen', 'IntScenario').items()), 'los escenarios, marcados'


def test_el_caso_del_operador_no_se_borra_y_el_estudio_se_para(pide, monkeypatch):
    """118:RF-25 — un «Sin proyecto» hecho a mano en «PIDE/Año 04» (sin la marca del conversor) no se borra ni se
    renombra: el PIDE se para con código 2 y lo dice, sin crear ningún caso de ese año."""
    app, _casos_pf = _proyecto_pide(monkeypatch)
    estudios = app.carpetas['study']
    raiz = estudios.CreateObject('IntFolder', 'PIDE')
    del_operador = raiz.CreateObject('IntFolder', 'Año 04').CreateObject('IntCase', 'Sin proyecto')
    informe, rc = pide.ejecutar(app, _plan_pide())
    assert rc == 2 and 'operador' in informe['error'] and 'PIDE/Año 04/Sin proyecto' in informe['error']
    assert del_operador not in app.borrados and del_operador.GetParent().loc_name == 'Año 04'
    assert set(_objetos(app, 'PIDE')) == {('Año 00', 'Sin proyecto'), ('Año 00', 'Con proyecto'),
                                          ('Año 04', 'Sin proyecto')}, 'el año 04 no se empezó'
    assert _objetos(app, 'PIDE')[('Año 04', 'Sin proyecto')] is del_operador


def test_el_escenario_de_antes_de_la_118_se_reconoce_por_su_caso(pide, monkeypatch):
    """118:RF-25 — los escenarios que dejó el PIDE antes no llevaban marca: el del mismo nombre junto a su caso marcado es
    del conversor; se reutiliza y queda marcado. Uno sin marca y sin caso del conversor al lado es del operador."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    assert pide.ejecutar(app, _plan_pide(anios=[0]))[1] == 0
    esc = _objetos(app, 'PIDE', 'scen', 'IntScenario')[('Año 00', 'Sin proyecto')]
    esc.desc = []                                                     # como lo dejó la versión anterior
    assert pide.ejecutar(app, _plan_pide(anios=[0]))[1] == 0
    assert _objetos(app, 'PIDE', 'scen', 'IntScenario')[('Año 00', 'Sin proyecto')] is esc
    assert casos_pf.rol_de(esc) == 'pide_00_sin'
    suelto = next(x for x in app.carpetas['scen'].GetContents('*.IntFolder') if x.loc_name == 'PIDE') \
        .CreateObject('IntFolder', 'Año 08').CreateObject('IntScenario', 'Sin proyecto')
    informe, rc = pide.ejecutar(app, _plan_pide(anios=[8]))
    assert rc == 2 and 'escenario' in informe['error'] and suelto not in app.borrados


# --------------------------------------------------------------------------- PIT por años (doble)
def _plan_pit(anios):
    from convertersmartgrid.adaptadores.pit.por_anio import plan_digsilent_por_anios

    estudio = {'anios': [{'anio': a, 'relativo': k + 1, 'carpeta': f'PIT/Año {k + 1:02d}'} for k, a in enumerate(anios)],
               'obras': []}
    return {'estudios': [], 'por_anios': plan_digsilent_por_anios(estudio, {a: f'Demanda {a}' for a in anios})}


def _proyecto_pit(anios):
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, escenario=True)
    for a in anios:
        app.carpetas['study'].CreateObject('IntCase', f'Demanda {a}')
    return app


def test_el_pit_reutiliza_lo_suyo_y_se_para_ante_lo_del_operador(pit):
    """118:RF-25 — «PIT/Año NN» de la regla única; repetir reutiliza los mismos casos y escenarios marcados, sin borrar;
    un caso del operador con el mismo nombre no se borra y el estudio se para con código 2."""
    anios = [2031, 2032]
    app = _proyecto_pit(anios)
    informe, rc = pit.casos_por_anios(app, _plan_pit(anios))
    assert rc == 0, informe
    primeros = _objetos(app, 'PIT')
    assert {a for a, _c in primeros} == {'Año 01', 'Año 02'}
    informe, rc = pit.casos_por_anios(app, _plan_pit(anios))
    assert rc == 0, informe
    assert _objetos(app, 'PIT') == primeros and all(c['reutilizado'] for f in informe['por_anios']
                                                     for c in f['casos'].values())
    assert not [o for o in app.borrados if o.GetClassName() in ('IntCase', 'IntScenario')]
    otra = _proyecto_pit(anios)
    raiz = otra.carpetas['study'].CreateObject('IntFolder', 'PIT')
    del_operador = raiz.CreateObject('IntFolder', 'Año 02').CreateObject('IntCase', 'Con proyecto')
    informe, rc = pit.casos_por_anios(otra, _plan_pit(anios))
    assert rc == 2 and 'operador' in informe['error'] and 'PIT/Año 02/Con proyecto' in informe['error']
    assert del_operador not in otra.borrados


# --------------------------------------------------------------------------- biblioteca de tipos
def test_la_biblioteca_de_tipos_va_en_la_carpeta_de_la_empresa_sin_duplicar(obras):
    """118:RF-25 — con la carpeta de la empresa del plan, la biblioteca se crea en ella; la que ya existe (en la carpeta
    o, de antes, en la raíz del usuario) se usa y no se duplica."""
    app = fake_pf.proyecto(alimentadores=('F1',))
    empresa = app.usuario.CreateObject('IntFolder', 'EMPA')
    avisos: list[str] = []
    prj, _equip = obras._proyecto_biblioteca(app, obras.BIBLIOTECA_TIPOS, avisos, 'EMPA')
    assert prj.GetParent() is empresa and 'EMPA' in avisos[-1]
    otra, _e = obras._proyecto_biblioteca(app, obras.BIBLIOTECA_TIPOS, [], 'EMPA')
    assert otra is prj and [p.loc_name for p in empresa.GetContents('*.IntPrj')] == [obras.BIBLIOTECA_TIPOS]
    # Una de antes en la raíz del usuario: se usa esa, no se crea otra en la carpeta.
    app2 = fake_pf.proyecto(alimentadores=('F1',))
    vieja, _e = obras._proyecto_biblioteca(app2, obras.BIBLIOTECA_TIPOS, [])
    app2.usuario.CreateObject('IntFolder', 'EMPA')
    assert obras._proyecto_biblioteca(app2, obras.BIBLIOTECA_TIPOS, [], 'EMPA')[0] is vieja
    informe, rc = obras.crear_tipos_regulador(app2, {'tensiones_kv': [22.9], 'folder': 'EMPA'})
    assert rc == 0 and informe['creados']
    assert sum(p.loc_name == obras.BIBLIOTECA_TIPOS for p in app2.usuario.GetContents('*.IntPrj', 1)) == 1


def test_118_rf25_la_web_pasa_el_tipo_de_estudio_al_plan_del_pide():
    """118:RF-25 — la web pone en el plan de ``pide_pf.py`` el tipo de estudio que pidió el operador: el largo plazo en su
    carpeta y, sin pedirlo, el PIDE. Antes el plan no lo llevaba y el largo plazo caía en la carpeta del PIDE."""
    import inspect

    from convertersmartgrid.presentacion.web import services as sv

    assert "'tipo_estudio': plazo or 'pide'" in inspect.getsource(sv.pide_ejecutar)
    assert ce.tipo_del_plan_pide({'tipo_estudio': 'largo_plazo'}) == ('largo_plazo', 'largo_plazo')
    assert ce.tipo_del_plan_pide({'tipo_estudio': 'pide'}) == ('pide', 'pide')
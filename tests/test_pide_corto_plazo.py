"""Spec 030, RF-16 a RF-20: el corto plazo año a año en DIgSILENT, con todos sus casos y escenarios.

El plan por año (``aplicacion.pide_corto_plazo``), su aplicación en ``tools/pide_pf.py`` contra ``fake_pf`` y su
enganche al final de «Con proyecto» de la web. El número de alimentadores y el periodo se sortean: nada fijo a Pisco.
"""
from __future__ import annotations

import random

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.aplicacion import pide_corto_plazo as pcp

LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100,
       'transformador_max_pct': 80}


# --------------------------------------------------------------------------- plan puro
def test_anios_del_00_al_del_periodo():
    """030:RF-16 — todos los años del corto plazo, del 00 al del periodo, sin saltos (no solo 0, 4, 8…)."""
    periodo = random.Random().randint(1, 8)
    assert pcp.anios_del_corto_plazo(periodo) == list(range(periodo + 1))
    assert pcp.anios_del_corto_plazo(4) == [0, 1, 2, 3, 4]
    with pytest.raises(ValueError):
        pcp.anios_del_corto_plazo(-1)


def test_factor_de_cada_anio_con_su_origen():
    """030:RF-17 — el factor de la proyección aceptada si cubre el periodo; si no, el de la tasa de su alimentador
    (029); si no, el del perfil; el año 00 es 1 y se dice de dónde sale."""
    proy = pcp.factores_del_alimentador('F1', 4, proyeccion={1: 1.1, 2: 1.2, 3: 1.25, 4: 1.3},
                                        tasa_alimentador=0.5, tasa_perfil=0.5)
    assert proy['origen'] == 'proyeccion_aceptada' and proy['factores'] == {0: 1.0, 1: 1.1, 2: 1.2, 3: 1.25, 4: 1.3}
    corta = pcp.factores_del_alimentador('F1', 4, proyeccion={1: 1.1}, tasa_alimentador=0.02, tasa_perfil=0.5)
    assert corta['origen'] == 'tasa_del_alimentador', 'una proyección que no cubre el periodo no se usa a medias'
    assert corta['factores'][3] == pytest.approx(1.02 ** 3) and corta['factores'][0] == 1.0
    assert '2.00 %' in corta['aviso'] and 'cabecera' in corta['aviso']
    perfil = pcp.factores_del_alimentador('F2', 4, tasa_perfil=0.03)
    assert perfil['origen'] == 'perfil' and perfil['factores'][4] == pytest.approx(1.03 ** 4)
    assert 'perfil' in perfil['aviso'] and 'F2' in perfil['aviso']
    nada = pcp.factores_del_alimentador('F3', 2)
    assert nada['origen'] is None and nada['factores'] == {0: 1.0, 1: 1.0, 2: 1.0} and 'F3' in nada['aviso']


def test_potencia_acumulada_de_cada_carga_nueva_por_anio():
    """030:RF-18 — lo acumulado de sus columnas de año hasta cada año, 0 antes de la primera; en el año 00 solo lo
    que entra ese año."""
    perfil = [[0, 700 / 94_000], [2, 0.5], [4, 1.0]]
    assert [pcp.fraccion_acumulada(perfil, a) for a in range(6)] == [700 / 94_000, 700 / 94_000, 0.5, 0.5, 1.0, 1.0]
    assert pcp.fraccion_acumulada([[3, 1.0]], 0) == 0.0 and pcp.fraccion_acumulada([[3, 1.0]], 2) == 0.0
    assert pcp.fraccion_acumulada(None, 0) == 1.0, 'sin columnas de año, entera desde el año 00'
    plan = pcp.plan_por_anios(['F1'], 4, {'F1': pcp.factores_del_alimentador('F1', 4, tasa_perfil=0.0)},
                              [{'variacion': 'Carga_A', 'perfil': [[1, 0.25], [3, 1.0]]}, {'variacion': 'Carga_B'}])
    assert [plan['nuevas'][str(a)]['Carga_A'] for a in range(5)] == [0.0, 0.25, 0.25, 1.0, 1.0]
    assert [plan['nuevas'][str(a)]['Carga_B'] for a in range(5)] == [1.0] * 5


def _alt(numero, nombre, *, elegida=False, plazo=None, aguanta=None, definitiva=None, aplicada=()):
    return {'numero': numero, 'nombre': nombre, 'elegida': elegida, 'plazo': plazo, 'aguanta_anios': aguanta,
            'definitiva': definitiva, 'aplicada': list(aplicada)}


def test_obras_desde_su_anio_y_la_siguiente_cuando_la_anterior_deja_de_aguantar():
    """030:RF-19 — la elegida desde el año 00; la siguiente desde el año después del último que aguanta la anterior;
    cada año ve solo las obras hasta él; la que no tiene variación se dice y no se inventa."""
    alts = {'F1': [_alt(1, 'bancos 2x300', elegida=True, plazo='corto plazo', aguanta=2, definitiva=False,
                        aplicada=['Obra_condensador_F1']),
                   _alt(2, 'sección', aguanta=1, definitiva=False),
                   _alt(3, 'terna', plazo='largo plazo', definitiva=True, aguanta=4, aplicada=['Obra_terna_F1'])],
            'F2': [_alt(1, 'regulador', elegida=True, plazo='corto y largo plazo', definitiva=True, aguanta=4,
                        aplicada=['Obra_regulador_F2'])],
            'F3': [_alt(1, 'bancos', elegida=True, plazo='corto plazo', aguanta=0, definitiva=False,
                        aplicada=['Obra_condensador_F3']),
                   _alt(2, 'nivel', plazo='largo plazo', definitiva=True)],
            'F4': [_alt(1, 'sección', aguanta=4)]}
    r = pcp.obras_por_anio(alts, 4)
    por = {(o['alimentador'], o['variacion']): o['anio'] for o in r['obras']}
    assert por == {('F1', 'Obra_condensador_F1'): 0, ('F1', 'Obra_terna_F1'): 3, ('F2', 'Obra_regulador_F2'): 0,
                   ('F3', 'Obra_condensador_F3'): 0}
    assert r['sin_variacion'] == [{'alimentador': 'F3', 'nombre': 'nivel', 'anio': 1, 'plazo': 'largo plazo'}]
    assert any('F3' in a and 'nivel' in a for a in r['avisos'])
    assert [pcp.obras_hasta(r['obras'], a) for a in (2, 3)] == [
        ['Obra_condensador_F1', 'Obra_condensador_F3', 'Obra_regulador_F2'],
        ['Obra_condensador_F1', 'Obra_condensador_F3', 'Obra_regulador_F2', 'Obra_terna_F1']]
    # Lo que entraría después del periodo es del largo plazo: no va a estos años.
    tarde = pcp.obras_por_anio({'F1': [_alt(1, 'a', elegida=True, aguanta=4, definitiva=False, aplicada=['V1']),
                                       _alt(2, 'b', plazo='largo plazo', definitiva=True, aplicada=['V2'])]}, 4)
    assert [o['variacion'] for o in tarde['obras']] == ['V1'] and tarde['fuera_del_periodo'] == []
    corto = pcp.obras_por_anio({'F1': [_alt(1, 'a', elegida=True, aguanta=1, definitiva=False, aplicada=['V1']),
                                       _alt(2, 'b', plazo='largo plazo', definitiva=False, aguanta=2, aplicada=['V2']),
                                       _alt(3, 'c', definitiva=True, aplicada=['V3'])]}, 4)
    assert [(o['variacion'], o['anio']) for o in corto['obras']] == [('V1', 0), ('V2', 2), ('V3', 3)]


def test_resumen_por_anio_caso_y_escenario():
    """030:RF-20 — por año y caso, su escenario, si converge y lo que no cumple: tensión, tramo y transformador."""
    filas = [{'anio': 0, 'diagnostico': {
        'sin': {'caso': 'PIDE/Año 00/Sin proyecto', 'escenario': 'PIDE/Año 00/Sin proyecto', 'converge': True,
                'problemas': []},
        'con': {'caso': 'PIDE/Año 00/Con proyecto', 'escenario': 'PIDE/Año 00/Con proyecto', 'converge': True,
                'problemas': [{'tipo': 'tension', 'elemento': 'B7', 'valor': 0.931, 'limite': 0.95},
                              {'tipo': 'cargabilidad', 'elemento': 'L3', 'valor': 112.0, 'limite': 100},
                              {'tipo': 'transformador', 'elemento': 'T1', 'valor': 91.0, 'limite': 80}]}}},
             {'anio': 3, 'diagnostico': {'cargas': {'caso': 'PIDE/Año 03/Cargas nuevas',
                                                    'escenario': 'PIDE/Año 03/Cargas nuevas', 'converge': False}}}]
    lineas = pcp.resumen_por_anio(filas)
    assert lineas[0] == ('Año 00 · Sin proyecto (caso PIDE/Año 00/Sin proyecto, escenario PIDE/Año 00/Sin proyecto): '
                         'converge y cumple.')
    assert 'B7 a 0.931 p.u.' in lineas[1] and 'tramo L3 al 112 %' in lineas[1] and 'transformador T1 al 91 %' in lineas[1]
    assert lineas[2].startswith('Año 03 · Cargas nuevas') and lineas[2].endswith('no converge.')


# --------------------------------------------------------------------------- en DIgSILENT (doble)
@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('pide_pf.py', 'pide_pf_guion_corto', tools_en_path=True)


def _proyecto_con_casos(monkeypatch, feeders):
    casos_pf = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(casos_pf, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=tuple(feeders), cargas_por_alim=2, bt=True, flujo=True, escenario=True)
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    base = {'variaciones': [], 'feeders': list(feeders), 'ajustes': [], 'excluidos': []}
    plan_casos = {'project': 'P', 'folder': None, 'feeders': list(feeders), 'base': base, 'caso_base_sin_verificar': {}}
    assert casos_pf.preparar_sin(app, plan_casos)[1] == 0 and casos_pf.preparar_con(app, plan_casos)[1] == 0
    con = casos_pf.caso(app, 'con')
    app.carpetas['study'].AddCopy(con, 'Cargas nuevas')
    con.Activate()
    # Una carga nueva (spec 007) en su variación y dos obras de la escalera, todas en «Con proyecto».
    elms = {f.loc_name: f for f in app.proyecto.GetContents('*.ElmFeeder', 1)}
    nueva = elms[feeders[0]].GetObjs('ElmLod')[-1]
    v = fake_pf.variacion_del_operador(app, f'Carga_N1_{feeders[0]}', [])
    v.GetContents('*.IntSstage')[0]._creados.append(nueva)
    # Como en DIgSILENT: «Sin proyecto» no tiene la variación y no ve la carga (118:RF-114).
    todos = app.GetCalcRelevantObjects
    monkeypatch.setattr(app, 'GetCalcRelevantObjects', lambda patron: [
        o for o in todos(patron) if o is not nueva or app.GetActiveStudyCase().loc_name != 'Sin proyecto'])
    for nombre in (f'Obra_condensador_{feeders[0]}', f'Obra_terna_{feeders[0]}'):
        fake_pf.variacion_del_operador(app, nombre, [])
    casos_pf.caso(app, 'sin').Activate()
    return app, casos_pf, elms, nueva


def _corto(feeders, periodo=4):
    factores = {f: pcp.factores_del_alimentador(f, periodo, tasa_perfil=0.1 * (i + 1)) for i, f in enumerate(feeders)}
    ingreso = [{'variacion': f'Carga_N1_{feeders[0]}', 'perfil': [[1, 0.5], [3, 1.0]]}]
    alts = {feeders[0]: [_alt(1, 'bancos', elegida=True, plazo='corto plazo', aguanta=2, definitiva=False,
                              aplicada=[f'Obra_condensador_{feeders[0]}']),
                         _alt(2, 'terna', plazo='largo plazo', definitiva=True, aplicada=[f'Obra_terna_{feeders[0]}'])]}
    return pcp.plan_por_anios(feeders, periodo, factores, ingreso, alts), ingreso


def _plan(feeders, corto, ingreso):
    return {'project': 'P', 'feeders': list(feeders), 'case': 'sin_proyecto', 'anios': corto['anios'],
            'casos_por_anio': True, 'cargas_nuevas': ingreso, 'corto_plazo': corto, 'limites': LIM,
            'native_action_context': contexto_nativo('P', list(feeders), 'pide')}


def _carpetas(app, clave, clase):
    raiz = next(x for x in app.carpetas[clave].GetContents('*.IntFolder') if x.loc_name == 'PIDE')
    return {x.loc_name: sorted(c.loc_name for c in x.GetContents(f'*.{clase}')) for x in raiz.GetContents('*.IntFolder')}


def test_cada_anio_del_corto_plazo_con_sus_tres_casos_y_escenarios(guion, monkeypatch):
    """030:RF-16 / 030:RF-17 — «Año 00» a «Año 04», cada uno con «Sin proyecto», «Cargas nuevas» y «Con proyecto» y un
    escenario por caso; la demanda existente de cada alimentador con el factor de su año, en el escenario de ese año.
    Tras el PIDE de largo plazo (años 0 y 4) no se duplica nada: las carpetas que coinciden se renuevan."""
    feeders = ['F1', 'F2']
    app, casos_pf, elms, nueva = _proyecto_con_casos(monkeypatch, feeders)
    corto, ingreso = _corto(feeders)
    largo = {**_plan(feeders, corto, ingreso), 'anios': [0, 4], 'tasa': 0.05}
    del largo['corto_plazo']
    assert guion.ejecutar(app, largo)[1] == 0
    informe, rc = guion.ejecutar(app, _plan(feeders, corto, ingreso))
    assert rc == 0, informe
    tres = ['Cargas nuevas', 'Con proyecto', 'Sin proyecto']
    esperado = {f'Año {a:02d}': tres for a in range(5)}
    assert _carpetas(app, 'study', 'IntCase') == esperado
    assert _carpetas(app, 'scen', 'IntScenario') == esperado
    assert [a['anio'] for a in informe['anios']] == [0, 1, 2, 3, 4]
    assert informe['corto_plazo']['origen'] == {'F1': 'perfil', 'F2': 'perfil'}
    assert informe['anios'][3]['factores'] == {'F1': pytest.approx(1.1 ** 3), 'F2': pytest.approx(1.2 ** 3)}
    # La demanda de cada año, escrita en el escenario de ese año.
    raiz = next(x for x in app.carpetas['scen'].GetContents('*.IntFolder') if x.loc_name == 'PIDE')
    esc = {x.loc_name: {e.loc_name: e for e in x.GetContents('*.IntScenario')} for x in raiz.GetContents('*.IntFolder')}
    existente = elms['F2'].GetObjs('ElmLod')[0]
    escritas = [(o, v, s) for o, attr, v, _e, s in app.escrituras if attr == 'scale0' and s is not None]
    for a in range(5):
        s = esc[f'Año {a:02d}']['Sin proyecto']
        assert any(o is existente and v == pytest.approx(1.2 ** a) and s2 is s for o, v, s2 in escritas), a
    assert len(casos_pf.casos_del_proyecto(app)) >= 3 and app.GetActiveStudyCase() is casos_pf.caso(app, 'sin')


def test_carga_nueva_y_obras_en_el_escenario_y_el_caso_de_cada_anio(guion, monkeypatch):
    """030:RF-18 / 030:RF-19 / 030:RF-20 — la carga nueva con lo acumulado hasta cada año (0 y fuera de servicio
    antes de su primera, sin tocar su variación); «Con proyecto» de cada año solo con las obras hasta su año (la
    siguiente desde que la anterior deja de aguantar); cada año diagnosticado en sus tres casos."""
    feeders = ['F1', 'F2']
    app, _casos_pf, _elms, nueva = _proyecto_con_casos(monkeypatch, feeders)
    corto, ingreso = _corto(feeders)
    informe, rc = guion.ejecutar(app, _plan(feeders, corto, ingreso))
    assert rc == 0, informe
    raiz = next(x for x in app.carpetas['scen'].GetContents('*.IntFolder') if x.loc_name == 'PIDE')
    esc = {x.loc_name: {e.loc_name: e for e in x.GetContents('*.IntScenario')} for x in raiz.GetContents('*.IntFolder')}
    for a, f in enumerate([0.0, 0.5, 0.5, 1.0, 1.0]):
        s = esc[f'Año {a:02d}']['Cargas nuevas']
        ultimo = [(attr, v) for o, attr, v, _e, s2 in app.escrituras if o is nueva and s2 is s]
        assert ('scale0', pytest.approx(f)) in ultimo, (a, ultimo)
        assert ('outserv', 0 if f > 0 else 1) in ultimo
    con = {a['anio']: a['diagnostico']['con'] for a in informe['anios']}
    assert [con[a]['obras'] for a in range(5)] == [['Obra_condensador_F1']] * 3 + [['Obra_condensador_F1',
                                                                                     'Obra_terna_F1']] * 2
    for fila in informe['anios']:
        assert set(fila['diagnostico']) == {'sin', 'cargas', 'con'}
        for rol, d in fila['diagnostico'].items():
            assert d['caso'] == d['escenario'] == f"PIDE/Año {fila['anio']:02d}/{pcp.NOMBRE_DEL_CASO[rol]}"
            assert isinstance(d['converge'], bool) and ('problemas' in d or not d['converge'])
    assert len(informe['resumen_por_anio']) == 15
    assert informe['resumen_por_anio'][0].startswith('Año 00 · Sin proyecto (caso PIDE/Año 00/Sin proyecto')


def test_el_anio_que_no_converge_se_dice_por_caso(guion, monkeypatch):
    """030:RF-20 — si un año no converge, el informe lo dice en cada uno de sus casos, y los demás años siguen."""
    feeders = ['F1']
    app, _casos_pf, elms, _nueva = _proyecto_con_casos(monkeypatch, feeders)
    corto, ingreso = _corto(feeders)
    corto['factores']['4'] = {'F1': 50.0}
    app.ldf.limite = 5 * sum(c.plini for c in elms['F1'].GetObjs('ElmLod'))
    informe, rc = guion.ejecutar(app, _plan(feeders, corto, ingreso))
    assert rc == 0, informe
    ultimo = informe['anios'][-1]['diagnostico']
    assert not ultimo['sin']['converge']
    assert any(l.startswith('Año 04 · Sin proyecto') and l.endswith('no converge.') for l in informe['resumen_por_anio'])
    assert informe['anios'][0]['diagnostico']['sin']['converge']


# --------------------------------------------------------------------------- web
def test_con_proyecto_deja_los_anios_del_corto_plazo(tmp_path, monkeypatch):
    """030:RF-16 / 030:RF-17 / 030:RF-19 — al terminar «Con proyecto» la web arma el plan por años con la proyección,
    la tasa de cada alimentador o la del perfil, las cargas y las obras de la escalera, y lo manda a ``pide_pf.py``
    sin pasos manuales; un fallo ahí no tumba «Con proyecto»."""
    from convertersmartgrid.adaptadores.digital_twin import integration
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    rnd = random.Random()
    n = rnd.randint(2, 6)
    feeders = [f'AL{i}' for i in range(n)]
    periodo = rnd.randint(2, 6)
    ws = Workspace(id='w', root=tmp_path / 'ws')
    planes = []

    class Ctx:
        def log(self, *_a, **_k):
            pass

    class Lim:
        tension_min_pu, tension_max_pu, cargabilidad_max_pct, transformador_max_pct = 0.95, 1.05, 100, 80

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {
        'planificacion': {'crecimiento_demanda_anual': 0.03, 'periodo_corto_plazo_anios': periodo}})
    # Sin estructura, ``estructura_empresa`` da ``None`` (022:RF-1), no un dict: con ``{}`` el sistema de cada
    # alimentador (108:RF-148, ``_sistemas_de``) caía con AttributeError y los años del PIDE no se creaban.
    monkeypatch.setattr(perfil_empresa, 'estructura_empresa', lambda: None)
    monkeypatch.setattr(integration, 'normas_de', lambda *a, **k: {})
    monkeypatch.setattr(integration, 'limites_combinados', lambda *a, **k: Lim())
    monkeypatch.setattr(services, 'native_action_context', lambda ws, p, f, accion: {'feeders': list(f)})
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, p=None: 'Carpeta')
    monkeypatch.setattr(services, '_carpeta_de_proyeccion', lambda ws, p: tmp_path / 'sin_proyeccion')
    monkeypatch.setattr(services, '_crecimiento_de_la_cabecera',
                        lambda ws, ctx, p, f, avisos, todos=False: {feeders[1]: {'tasa': 0.02}})
    monkeypatch.setattr(services, '_ingreso_de_las_cargas',
                        lambda ws, p: [{'variacion': 'Carga_X', 'sed': 'X', 'perfil': [[1, 1.0]]}])
    monkeypatch.setattr(services, 'alternativas_de_la_escalera', lambda ws, p, f=None: {
        feeders[0]: [_alt(1, 'bancos', elegida=True, aguanta=1, definitiva=False, aplicada=['Obra_b']),
                     _alt(2, 'terna', plazo='largo plazo', definitiva=True, aplicada=['Obra_t'])]})

    def guion(ws_, ctx, script, plan, **k):
        planes.append((script, plan))
        return 0, {'anios': [{'anio': a, 'diagnostico': {}} for a in plan['anios']], 'resumen_por_anio': ['r']}, None

    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'escalera_por_alimentador', lambda *a, **k: {'caben': 0, 'a_set_nueva': [],
                                                                                 'anio_casos': 2026})
    monkeypatch.setattr(services, '_registrar_corrida', lambda *a, **k: None)
    r = services.con_proyecto_optimizar(ws, Ctx(), 'P', feeders, escalera_primero=True)
    assert [nombre for nombre, _p in planes] == ['pide_pf.py']
    plan = planes[0][1]
    assert plan['anios'] == list(range(periodo + 1)) and plan['casos_por_anio'] and plan['anio_casos'] == 2026
    origen = plan['corto_plazo']['origen']
    # 118:RF-18 (usuario, 2026-12-10): la tasa bruta de la cabecera cuenta dos veces las cargas en bloque; va la vegetativa.
    assert origen[feeders[1]] == origen[feeders[0]] == 'perfil'
    assert plan['corto_plazo']['factores'][str(periodo)][feeders[1]] == pytest.approx(1.03 ** periodo)
    assert [(o['variacion'], o['anio']) for o in plan['corto_plazo']['obras']] == [('Obra_b', 0), ('Obra_t', 2)]
    assert plan['cargas_nuevas'][0]['variacion'] == 'Carga_X'
    assert r['pide_por_anios']['resumen'] == ['r'] and r['pide_por_anios']['anios'] == list(range(periodo + 1))
    # Un fallo de DIgSILENT en los años no tumba «Con proyecto».
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (1, {'error': 'sin motor'}, None))
    r = services.con_proyecto_optimizar(ws, Ctx(), 'P', feeders, escalera_primero=True)
    assert r['pide_por_anios'] == {'error': 'sin motor'} and 'escalera_por_cargas' in r

def test_030_rf28_los_anios_con_el_mismo_factor_que_la_escalera(tmp_path, monkeypatch):
    """030:RF-28 — Pisco (2026-12-07): la escalera eligió las obras con la proyección del modelo (3,5 %/año) y el PIDE por
    años, sin la «aceptada», las midió con la tasa de la cabecera (14,71 %/año): del año 02 al 04 no convergía. Con
    proyección o tasa manual para un alimentador, sus años llevan ese mismo factor; sin ella, la vegetativa."""
    from convertersmartgrid.adaptadores import proyeccion_anual
    from convertersmartgrid.adaptadores.digital_twin import integration
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    rnd = random.Random()
    feeders = [f'AL{i}' for i in range(rnd.randint(2, 6))]
    periodo = rnd.randint(2, 6)
    modelo = {k: 1.035 ** k for k in range(1, periodo + 1)}
    planes = []

    class Ctx:
        def log(self, *_a, **_k):
            pass

    class Lim:
        tension_min_pu, tension_max_pu, cargabilidad_max_pct, transformador_max_pct = 0.95, 1.05, 100, 80

    def alcance(carpeta, proyecto, f, per, tasa):
        if f == feeders[-1]:
            return {'factores': {k: (1 + tasa) ** k for k in range(1, per + 1)}, 'origen': 'perfil', 'tasa': tasa,
                    'aviso': f'sin pronóstico del modelo para {f}'}
        return {'factores': dict(modelo), 'origen': 'sin_validar', 'aviso': 'proyección del modelo elegido'}

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {
        'planificacion': {'crecimiento_demanda_anual': 0.03, 'periodo_corto_plazo_anios': periodo}})
    # Sin estructura, ``estructura_empresa`` da ``None`` (022:RF-1), no un dict: con ``{}`` el sistema de cada
    # alimentador (108:RF-148, ``_sistemas_de``) caía con AttributeError y los años del PIDE no se creaban.
    monkeypatch.setattr(perfil_empresa, 'estructura_empresa', lambda: None)
    monkeypatch.setattr(integration, 'normas_de', lambda *a, **k: {})
    monkeypatch.setattr(integration, 'limites_combinados', lambda *a, **k: Lim())
    monkeypatch.setattr(proyeccion_anual, 'alcance_anual', alcance)
    monkeypatch.setattr(services, 'native_action_context', lambda ws, p, f, accion: {'feeders': list(f)})
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, p=None: 'Carpeta')
    monkeypatch.setattr(services, '_carpeta_de_proyeccion', lambda ws, p: tmp_path / 'sin_aceptada')
    monkeypatch.setattr(services, '_crecimiento_de_la_cabecera',
                        lambda ws, ctx, p, f, avisos, todos=False: {x: {'tasa': 0.1471} for x in f})
    monkeypatch.setattr(services, '_ingreso_de_las_cargas', lambda ws, p: [])
    monkeypatch.setattr(services, 'alternativas_de_la_escalera', lambda ws, p, f=None: {})
    monkeypatch.setattr(services, '_guion_pf', lambda ws_, ctx, script, plan, **k: (
        planes.append(plan) or (0, {'anios': [{'anio': a, 'diagnostico': {}} for a in plan['anios']]}, None)))
    services.pide_corto_plazo_por_anios(Workspace(id='w', root=tmp_path / 'ws'), Ctx(), 'P', feeders, anio_casos=2026)
    (plan,) = planes
    factores, origen = plan['corto_plazo']['factores'], plan['corto_plazo']['origen']
    for f in feeders[:-1]:
        assert origen[f] == 'sin_validar'
        assert factores[str(periodo)][f] == pytest.approx(1.035 ** periodo), 'no la tasa de la cabecera'
    assert origen[feeders[-1]] == 'perfil'
    assert factores[str(periodo)][feeders[-1]] == pytest.approx(1.03 ** periodo), 'nunca la bruta de la cabecera (118:RF-18)'
    with pytest.raises(ValueError, match='todos los años'):
        pcp.factores_de_la_escalera('F1', 4, {'factores': {1: 1.0}, 'origen': 'manual'})


def test_108_rf148_un_fallo_de_la_estructura_no_corta_el_pide(monkeypatch, tmp_path):
    """108:RF-148: que las obras por año no se guarden para el VAD no para el PIDE, se dice en sus avisos. El 09-12 una
    estructura de la empresa con otra forma daba AttributeError en ``_sistemas_de`` y cortaba el PIDE entero."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services as sv

    def roto(_feeders):
        raise AttributeError("'dict' object has no attribute 'alimentador'")

    monkeypatch.setattr(sv, '_sistemas_de', roto)
    avisos: list[str] = []
    ws = SimpleNamespace(plans_dir=tmp_path)
    sv._motor_por_anio_para_el_vad(ws, 'Prueba/P1', ['A1'], {}, {}, 2026, avisos)
    assert len(avisos) == 1 and avisos[0].startswith('Las obras por año no quedaron para el VAD')


@pytest.fixture(autouse=True)
def _sin_cambios_a_mano(monkeypatch):
    """118:RF-74 — estas pruebas son de la escalera: el operador no puso nada a mano en «Con proyecto»."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *a, **k: {})

"""Spec 118, RF-113 a RF-115: los casos de los años llevan la demanda de la última calibración, en cualquier sistema.

Fallo del 2026-12-29: los años de dos sistemas seguían con la P y la Q de antes de recalibrar, y cumplían la norma que el caso
de hoy no cumplía. Con el doble de DIgSILENT (``tests/fake_pf.py``), con la potencia de cada carga en su escenario.
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from apoyo import cargar_herramienta
from test_carpetas_estudio_118 import _plan_pide, _proyecto_pide
from test_casos_convergen_118 import _anio, _con_cargas_nuevas

FACTORES = {'0': {'F1': 1.0}, '4': {'F1': 1.2}}
PLAN = {'project': 'P', 'feeders': ['F1'], 'modo': 'demanda', 'anios': [0, 4], 'factores': FACTORES}


@pytest.fixture
def pide():
    return cargar_herramienta('pide_pf.py', 'pide_pf_118e', tools_en_path=True)


def _cargas(app):
    return app.carpetas and [c for c in app.GetCalcRelevantObjects('*.ElmLod')]


def _con_escenario(app, caso, p, escala):
    """``caso`` con su propio escenario, donde cada carga lleva ``p`` MW y ``escala``."""
    caso.Activate()
    esc = app.carpetas['scen'].CreateObject('IntScenario', f'E_{caso.loc_name}')
    esc.Activate()
    for c in _cargas(app):
        c.plini, c.scale0 = p, escala


def _recalibrado(pide, monkeypatch):
    """Los años 00 y 04 hechos con 0,1 MW por carga y, después, el proyecto recalibrado: 0,3 MW en «Sin proyecto» y, en
    los otros dos casos, la misma potencia con un 10 % más de escala."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    _con_cargas_nuevas(app, casos_pf)
    app.escenario_manda = True
    hoy = {'sin': casos_pf.caso(app, 'sin'), 'con': casos_pf.caso(app, 'con'),
           'cargas': next(c for c in app.carpetas['study'].GetContents('*.IntCase')
                          if c.loc_name == casos_pf.nombre_cargas_nuevas(None))}
    for rol, caso in hoy.items():
        _con_escenario(app, caso, 0.1, 1.0)
    assert pide.ejecutar(app, _plan_pide())[1] == 0
    for rol, caso in hoy.items():
        caso.Activate()
        for c in _cargas(app):
            c.plini, c.scale0 = 0.3, 1.0 if rol == 'sin' else 1.1
    monkeypatch.setattr(pide, 'activar_proyecto', lambda a, *_x: a.proyecto)
    monkeypatch.setattr(pide, 'medir_la_norma', lambda *_a: {'converge': True, 'fuera_de_norma': {}})
    return app, hoy


def _kw(app, caso):
    caso.Activate()
    return {round(1000 * c.plini * c.scale0, 3) for c in _cargas(app)}


ESPERADO = {(0, 'Sin proyecto'): 300, (4, 'Sin proyecto'): 360, (0, 'Cargas nuevas'): 330, (4, 'Cargas nuevas'): 396,
            (0, 'Con proyecto'): 330, (4, 'Con proyecto'): 396}


@pytest.mark.parametrize('via', ['solo_demanda', 'corto_plazo'])
def test_los_anios_toman_la_demanda_recalibrada_de_su_caso(pide, monkeypatch, via):
    """118:RF-113, RF-115 — P, Q y escala del caso de hoy del mismo papel por el factor del año, por las dos vías; repetirlo
    da lo mismo y los casos de hoy no cambian, tampoco el crecimiento propio de «Cargas nuevas» y «Con proyecto»."""
    app, hoy = _recalibrado(pide, monkeypatch)
    plan = PLAN if via == 'solo_demanda' else _plan_pide(tasa=1.2 ** 0.25 - 1)
    for _ in range(2):
        informe, rc = pide.ejecutar(app, plan)
        assert rc == 0, informe
        for (a, nombre), kw in ESPERADO.items():
            assert _kw(app, _anio(app, a)[nombre]) == {float(kw)}, (a, nombre)
        assert {rol: _kw(app, c) for rol, c in hoy.items()} == {'sin': {300.0}, 'cargas': {330.0}, 'con': {330.0}}


def test_solo_la_demanda_no_toca_variaciones_y_dice_lo_que_separa_al_anio(pide, monkeypatch):
    """118:RF-115 — la variación de más o de menos y la fuente con otra tensión se dicen; no se cambian."""
    app, hoy = _recalibrado(pide, monkeypatch)
    v = app.carpetas['scheme'].CreateObject('IntScheme', 'Obra_del_anio')
    v.NewStage('Etapa', 1, 1)
    v.Deactivate()
    _anio(app, 4)['Con proyecto'].Activate()
    v.Activate()
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0 and informe['anios']['PIDE/Año 04']['con']['variaciones_de_mas'] == ['Obra_del_anio']
    assert not informe['anios']['PIDE/Año 00']['con']['variaciones_de_mas']
    _anio(app, 4)['Con proyecto'].Activate()
    assert v in app.GetActiveNetworkVariations()


def test_un_anio_sin_escenario_no_escribe_la_demanda_de_todos(pide, monkeypatch):
    """118:RF-115 — sin escenario, la P iría a la red común: se para y los casos de hoy quedan igual."""
    app, hoy = _recalibrado(pide, monkeypatch)
    antes = {rol: _kw(app, c) for rol, c in hoy.items()}
    monkeypatch.setattr(app, 'GetActiveScenario', lambda: None)
    informe, rc = pide.ejecutar(app, PLAN)
    monkeypatch.undo()
    assert rc == 2 and 'escenario' in informe['error']
    assert {rol: _kw(app, c) for rol, c in hoy.items()} == antes


def test_una_sed_que_ya_existia_no_es_carga_nueva(pide):
    """118:RF-114 — la etapa de una carga nueva guarda también SED de antes: crecen con su alimentador."""
    fotos = {'sin': {'r/1': {'nombre': 'SED_1'}, 'r/2': {'nombre': 'SED_2'}}}
    assert pide.solo_las_nuevas({'SED_1': [[1, 1.0]], 'Nueva': [[2, 1.0]]}, fotos) == {'Nueva': [[2, 1.0]]}


def test_la_carga_nueva_se_reconoce_aunque_digsilent_la_numere(pide):
    """118:RF-114 — «X(2)» en la etapa y «X(1)» en la red son la misma; una SED numerada de antes no se confunde, y con dos
    nombres iguales vale la que entra antes."""
    fotos = {'sin': {'r/1': {'nombre': 'X'}, 'r/2': {'nombre': 'SED(1)'}},
             'cargas': {'r/1': {'nombre': 'X'}, 'r/2': {'nombre': 'SED(1)'}, 'r/3': {'nombre': 'X(1)'}, 'r/4': {'nombre': 'Z'},
                        'r/5': {'nombre': 'Del_operador'}}}
    nuevas = pide.solo_las_nuevas({'X(2)': [[2, 1.0]], 'SED(1)': [[1, 1.0]], 'Z(1)': [[3, 1.0]], 'Z(4)': [[1, .5], [2, 1.0]]},
                                  fotos)
    assert nuevas['X(1)'] == [[2, 1.0]] and nuevas['Z'] == [[1, .5], [2, 1.0]]
    assert not {'X', 'SED(1)', 'Del_operador'} & set(nuevas)


def test_la_carga_nueva_entra_en_su_anio_y_no_crece(pide):
    """118:RF-113 — con lo que entró hasta el año, aunque hoy esté apagada; en el año 00 de la orden, como hoy."""
    class C(NS):
        def GetFullName(self):
            return self.loc_name

    def app():
        cs = [C(loc_name='Nueva', plini=.5, qlini=.1, scale0=1.15, outserv=0, mode_inp='PQ')]
        return cs[0], NS(GetCalcRelevantObjects=lambda _q: cs)

    foto = {pide.clave_pf(app()[0]): {'p': .5, 'q': .1, 'escala': 0.0, 'fuera': 1, 'nombre': 'Nueva'}}
    esperado = {(0, True): (0.0, 1), (0, False): (0.0, 1), (1, False): (.25, 0), (2, False): (1.0, 0)}
    for (anio, como_hoy), (escala, fuera) in esperado.items():
        c, a = app()
        pide.poner_la_demanda(a, foto, {pide.clave_pf(c): 1.3}, {'Nueva': [[1, .25], [2, 1.0]]}, anio, como_hoy=como_hoy)
        assert (c.scale0, c.outserv) == (escala, fuera), (anio, como_hoy)


def test_la_carga_sin_alimentador_en_el_anio_crece_con_el_de_sin_proyecto(pide):
    """118:RF-113 — la que pasó a una SET nueva no cuelga de ningún ``ElmFeeder`` y antes no crecía."""
    app = NS(GetActiveProject=lambda: NS(GetContents=lambda *_a: []))
    assert pide.factores_de_las_cargas(app, lambda _e: 1.1, {'c1': 1.2}) == {'c1': 1.2}


def test_la_web_pide_solo_la_demanda(monkeypatch):
    """118:RF-115 — una sola orden, con el factor de cada alimentador en cada año pedido, el 0 incluido."""
    from convertersmartgrid.presentacion.web import services as sv

    planes = []
    monkeypatch.setattr(sv, 'native_action_context', lambda *_a: {'feeders': ['F1']})
    monkeypatch.setattr(sv, 'ajuste_aplicado_en_disco', lambda *_a: {})
    monkeypatch.setattr(sv, 'carpeta_de', lambda *_a: None)
    monkeypatch.setattr(sv, '_ingreso_de_las_cargas', lambda *_a: [])
    monkeypatch.setattr(sv, '_factores_por_anio', lambda *_a: {'F1': {'factores': {0: 1.0, 1: 1.1, 2: 1.2}}})
    monkeypatch.setattr(sv, '_guion_pf', lambda _w, _c, guion_, plan, **_k: planes.append(plan) or (0, {'anios': {}}, None))
    sv.demanda_de_los_anios(NS(), NS(log=print), ' P ', [2, 0])
    assert [(p['modo'], p['anios'], p['factores']) for p in planes] == [
        ('demanda', [0, 2], {'0': {'F1': 1.0}, '2': {'F1': 1.2}})]
    with pytest.raises(sv.UserError):
        sv.demanda_de_los_anios(NS(), NS(log=print), 'P', [])

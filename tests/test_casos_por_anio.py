"""Spec 025, T6: «Sin proyecto <año>» y «Con proyecto <año>» en el mismo proyecto de DIgSILENT.

El usuario (2026-10-23): «la recalibración con el modelo de año 2025 debe ser aparte de 2026,
cada uno debe hacerse de forma individual, no deben mezclarse». Los casos sin año en el
nombre son los que ya existen (los de 2026); otro año tiene los suyos, copia del «Caso base».
Con el doble ``fake_pf``; el año se sortea.
"""
from __future__ import annotations

import random

import pytest

from test_casos_pf import (  # noqa: F401 - el fixture autouse también vale aquí
    _activas_en, _caso, _plan_ajuste, _red_calibrada, _sin_activar_proyecto, ajuste_pf, casos_pf)

ANIO = random.Random().randint(2015, 2035)


def _nombres(app):
    return sorted(c.loc_name for c in app.carpetas['study'].GetContents('*.IntCase'))


def test_nombre_del_caso_por_anio():
    """025:RF-14, RF-17 — con año, «Sin proyecto <año>»; sin año, los nombres de siempre."""
    assert casos_pf.nombre_caso('sin', ANIO) == f'Sin proyecto {ANIO}'
    assert casos_pf.nombre_caso('con', ANIO) == f'Con proyecto {ANIO}'
    assert casos_pf.nombre_caso('base', ANIO) == 'Caso base'
    assert [casos_pf.nombre_caso(r) for r in ('base', 'sin', 'con')] == list(casos_pf.NOMBRES.values())


def test_sin_proyecto_del_anio_junto_a_los_actuales():
    """025:RF-14, RF-15, RF-17 — se crea «Sin proyecto <año>», copia del «Caso base» y con su
    escenario; los casos sin año siguen siendo los mismos objetos."""
    app, _base = _red_calibrada(escenario=True)
    antes = {r: c for r, c in casos_pf.casos_del_proyecto(app).items()}
    informe, rc = casos_pf.preparar_sin(app, {'project': 'P', 'feeders': ['F1'],
                                              'caso_base_sin_verificar': {}, 'anio_casos': ANIO})
    assert rc == 0, informe
    assert _nombres(app) == sorted(['Caso base', 'Sin proyecto', 'Con proyecto',
                                    f'Sin proyecto {ANIO}'])
    assert casos_pf.casos_del_proyecto(app) == antes
    del_anio = casos_pf.casos_del_proyecto(app, ANIO)
    assert set(del_anio) == {'base', 'sin'} and del_anio['base'] is antes['base']
    assert casos_pf.rol_de(del_anio['sin']) == f'sin@{ANIO}'
    assert informe['casos']['sin']['nombre'] == f'Sin proyecto {ANIO}'
    assert _activas_en(app, del_anio['sin'])[1].loc_name == f'Sin proyecto {ANIO}'


def test_el_anio_parte_del_caso_base_y_no_de_la_otra_calibracion():
    """025:RF-15, 025:RF-19 — calibrado «Sin proyecto» (2026), «Sin proyecto <año>» tiene la
    demanda del «Caso base»: los sin medición de ese año quedan con la del archivo."""
    app, _base = _red_calibrada(manda=True)
    informe, rc = ajuste_pf.ejecutar(app, _plan_ajuste())
    assert rc == 0, informe
    carga = next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'F1_S1')

    def p_en(caso):
        previo = app.caso
        caso.Activate()
        valor = carga.plini
        previo.Activate()
        return valor

    casos = casos_pf.casos_del_proyecto(app)
    assert p_en(casos['sin']) != pytest.approx(p_en(casos['base']))       # 2026 calibró
    casos_pf.preparar_sin(app, {'project': 'P', 'feeders': ['F1'],
                                'caso_base_sin_verificar': {}, 'anio_casos': ANIO})
    del_anio = casos_pf.casos_del_proyecto(app, ANIO)
    assert p_en(del_anio['sin']) == pytest.approx(p_en(casos['base']))


def test_con_proyecto_del_anio_es_copia_de_su_sin_proyecto():
    """025:RF-16 — «Con proyecto <año>» sale de «Sin proyecto <año>», con su escenario."""
    app, base = _red_calibrada(escenario=True)
    informe, rc = casos_pf.preparar(app, {'project': 'P', 'feeders': ['F1'], 'base': base,
                                          'caso_base_sin_verificar': {}, 'anio_casos': ANIO})
    assert rc == 0, informe
    del_anio = casos_pf.casos_del_proyecto(app, ANIO)
    assert set(del_anio) == {'base', 'sin', 'con'}
    assert del_anio['con'].loc_name == f'Con proyecto {ANIO}'
    assert casos_pf.rol_de(del_anio['con']) == f'con@{ANIO}'
    assert _activas_en(app, del_anio['con'])[1].loc_name == f'Con proyecto {ANIO}'
    assert len(_nombres(app)) == 5


def test_el_ajuste_del_anio_solo_escribe_en_sus_casos():
    """025:RF-18 — la calibración de un año va a sus escenarios; los de otro año, intactos."""
    app, _base = _red_calibrada()
    plan = {**_plan_ajuste(), 'anio_casos': ANIO}
    informe, rc = ajuste_pf.ejecutar(app, plan)
    assert rc == 0, informe
    assert informe['caso'] == f'Sin proyecto {ANIO}'
    escritas = [e for e in app.escrituras if getattr(e[0], '_clase', '') == 'ElmLod'
                and e[1] != 'i_scale']
    assert escritas and {e[4].loc_name for e in escritas} <= {f'Sin proyecto {ANIO}',
                                                             f'Con proyecto {ANIO}'}


def test_un_caso_del_anio_que_no_creo_el_sistema_no_se_toca():
    """025:RF-21 — un «Sin proyecto <año>» del operador: no se toca y se pide renombrarlo."""
    app, _base = _red_calibrada()
    ajeno = app.carpetas['study'].CreateObject('IntCase', f'Sin proyecto {ANIO}')
    informe, rc = casos_pf.preparar_sin(app, {'project': 'P', 'feeders': ['F1'],
                                              'caso_base_sin_verificar': {}, 'anio_casos': ANIO})
    assert rc == 2 and f'Sin proyecto {ANIO}' in informe['error'] and 'renómbrelo' in informe['error']
    assert casos_pf.rol_de(ajeno) is None
    assert casos_pf.casos_del_proyecto(app, ANIO).get('sin') is None


def test_el_proyecto_entero_se_calibra_en_los_casos_del_anio():
    """025:RF-18 (021:RF-54) — un sistema entero, todos sus alimentadores en «Sin proyecto
    <año>»; «Sin proyecto» sin año no se crea ni se toca."""
    from test_ajuste_cabecera_guion import _app
    from test_ajuste_proyecto_guion import _de

    app = _app(escenario=True)
    planes = [{**_de(_plan_ajuste(), 'F1', 300.0), 'anio_casos': ANIO},
              {**_de(_plan_ajuste(), 'F2', 220.0), 'anio_casos': ANIO}]
    (f1, rc1), (f2, rc2) = ajuste_pf.ejecutar_proyecto(app, planes)
    assert (rc1, rc2) == (0, 0), (f1, f2)
    assert f1['caso'] == f2['caso'] == f'Sin proyecto {ANIO}'
    assert f1['escenarios'][0]['escenario'] == f'Sin proyecto {ANIO}'
    assert 'Sin proyecto' not in _nombres(app)


def test_planes_de_anios_distintos_no_se_calibran_juntos():
    """025:RF-18 — un año cada vez: dos planes de años distintos no se mezclan en un ajuste."""
    from test_ajuste_cabecera_guion import _app
    from test_ajuste_proyecto_guion import _de

    app = _app(escenario=True)
    planes = [{**_de(_plan_ajuste(), 'F1', 300.0), 'anio_casos': ANIO},
              {**_de(_plan_ajuste(), 'F2', 220.0), 'anio_casos': None}]
    resultados = ajuste_pf.ejecutar_proyecto(app, planes)
    assert all(rc == 2 and 'años distintos' in inf['error'] for inf, rc in resultados)
    assert casos_pf.casos_del_proyecto(app, ANIO) == {}


# =========================================================================== T7: plan y registro
def _ws(tmp_path, monkeypatch, *, calibrado: bool, anios=(2025, 2026)):
    from test_client_period_contract import _workspace
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'ConverterSmartGrid')
    ws = _workspace(tmp_path, with_client_book=False)
    ws.demanda['cabecera'] = {'path': str(tmp_path), 'anios': list(anios)}
    if calibrado:                     # calibrado antes de la spec 025: sin el año guardado
        ws.calibraciones['P'] = {'A1': {'sed': {'S1': [10.0, 2.0]}, 'nombre': 'la anterior'}}
    return ws, services


def _maxima_de(anio):
    from test_client_period_contract import _maxima
    return _maxima(f'{anio}-07-16 11:00:00')


def test_plan_de_otro_anio_va_a_sus_casos(tmp_path, monkeypatch):
    """025:RF-14, RF-17, RF-24 — un proyecto ya calibrado: su año sin sufijo es el de la
    cabecera más reciente (y se dice); 2025 va a «Sin proyecto 2025», 2026 a los de siempre."""
    ws, services = _ws(tmp_path, monkeypatch, calibrado=True)
    plan = services.ajuste_plan(ws, 'P', _maxima_de(2025), '', .01)
    assert (plan['anio_medicion'], plan['anio_casos'], plan['caso']) == (2025, 2025, 'Sin proyecto 2025')
    assert any('2026' in a and 'se calibró sin guardar el año de la medición' in a for a in plan['avisos'])
    datos = __import__('json').loads(
        __import__('pathlib').Path(ws.cargas_planes[plan['token']]['path']).read_text(encoding='utf-8'))
    assert datos['anio_casos'] == 2025 and datos['caso'] == 'Sin proyecto 2025'
    assert datos['ultima_calibracion'] is None            # la de 2026 no es de este año
    plan = services.ajuste_plan(ws, 'P', _maxima_de(2026), '', .01)
    assert (plan['anio_casos'], plan['caso']) == (None, 'Sin proyecto')


def test_primer_anio_que_se_calibra_toma_los_casos_sin_anio(tmp_path, monkeypatch):
    """025:RF-17, RF-20 — en un proyecto nuevo, el primer año va a «Sin proyecto»; queda
    registrado y el siguiente año va a los suyos."""
    ws, services = _ws(tmp_path, monkeypatch, calibrado=False)
    plan = services.ajuste_plan(ws, 'P', _maxima_de(2025), '', .01)
    assert plan['anio_casos'] is None
    informe = {'sed': [{'sed': 'S1', 'despues': {'kw': 5.0, 'kvar': 1.0}}],
               'escenarios': [{}], 'cuadrado': True, 'caso': 'Sin proyecto'}
    services._guardar_calibracion(ws, 'P', 'A1', informe, anio_casos=None, anio_medicion=2025)
    assert ws.anios_casos == {'P': 2025} and ws.calibraciones['P']['A1']['anio'] == 2025
    plan = services.ajuste_plan(ws, 'P', _maxima_de(2026), '', .01)
    assert (plan['anio_casos'], plan['caso']) == (2026, 'Sin proyecto 2026')


def test_la_calibracion_de_cada_anio_se_guarda_aparte(tmp_path, monkeypatch):
    """025:RF-20 — la de 2025 en su clave; la de 2026 no cambia y no se compara con ella."""
    ws, services = _ws(tmp_path, monkeypatch, calibrado=True)
    antes = dict(ws.calibraciones['P'])
    informe = {'sed': [{'sed': 'S1', 'despues': {'kw': 7.0, 'kvar': 1.0}}],
               'escenarios': [{}], 'cuadrado': True, 'caso': 'Sin proyecto 2025'}
    services._guardar_calibracion(ws, 'P', 'A1', informe, anio_casos=2025, anio_medicion=2025)
    assert ws.calibraciones['P'] == antes
    assert ws.calibraciones['P@2025']['A1']['sed'] == {'S1': [7.0, 1.0]}
    assert 'P' not in ws.anios_casos
    datos = __import__('json').loads(__import__('pathlib').Path(ws.cargas_planes[
        services.ajuste_plan(ws, 'P', _maxima_de(2025), '', .01)['token']]['path']).read_text(encoding='utf-8'))
    assert datos['ultima_calibracion']['sed'] == {'S1': [7.0, 1.0]}


def test_maximas_de_dos_anios_no_se_calibran_juntas(tmp_path, monkeypatch):
    """025:RF-18 — un año cada vez."""
    ws, services = _ws(tmp_path, monkeypatch, calibrado=True)
    filas = _maxima_de(2025) + [{**_maxima_de(2026)[0], 'medidor': 'L-A2', 'alimentador': 'A2'}]
    with pytest.raises(services.UserError, match='años distintos'):
        services.ajuste_plan(ws, 'P', filas, '', .01)


# =========================================================================== T13: cargas
def test_cargas_y_demandas_van_a_los_casos_del_anio():
    """025:RF-36, 025:RF-38 — con la base calibrada en un año, las demandas en «Sin proyecto
    <año>» y la carga nueva en «Con proyecto <año>»; los casos sin año, intactos."""
    from test_casos_pf import CLIENTES  # noqa: F401 - mismo proyecto de prueba
    from test_casos_pf import cargas_guion
    from test_cargas_pf_guion import _demanda, _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    sin_2026, con_2026 = casos_pf.caso(app, 'sin'), casos_pf.caso(app, 'con')
    antes_2026 = (_activas_en(app, sin_2026)[0], _activas_en(app, con_2026)[0])
    plan = {**_plan_cargas(['F1'], demandas=[_demanda('F1_S1', 30.0, 10.0)],
                           nuevas=[_nueva('N1', barra='F1_B2', tension_bt_kv=0.38)]),
            'base': base, 'anio_casos': ANIO}
    informe, rc = cargas_guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    assert informe['casos'] == {'demandas': f'Sin proyecto {ANIO}', 'cargas': f'Con proyecto {ANIO}'}
    carga = informe['cargas'][0]['variacion']
    del_anio = casos_pf.casos_del_proyecto(app, ANIO)
    assert _activas_en(app, del_anio['con'])[0] == [carga]
    assert _activas_en(app, del_anio['sin'])[0] == []
    assert (_activas_en(app, sin_2026)[0], _activas_en(app, con_2026)[0]) == antes_2026
    escritas = [e for e in app.escrituras if getattr(e[0], '_clase', '') == 'ElmLod'
                and e[0].loc_name == 'F1_S1']
    assert escritas and {e[4].loc_name for e in escritas} <= {f'Sin proyecto {ANIO}',
                                                             f'Con proyecto {ANIO}'}


def test_el_anio_de_las_cargas_sale_de_su_base():
    """025:RF-37 — el año de los casos, del caso en que se grabó la calibración base."""
    from convertersmartgrid.presentacion.web import services

    def ajuste(caso):
        return {'project': 'P', 'informes': [{'feeder': 'A1', 'caso': caso, 'cuadrado': True,
                                              'sed': []}]}

    assert services.base_del_ajuste(ajuste(f'Sin proyecto {ANIO}'), 'P')['anio_casos'] == ANIO
    assert services.base_del_ajuste(ajuste('Sin proyecto'), 'P')['anio_casos'] is None


def _activas_por_nombre(app, nombre):
    caso = next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == nombre)
    return set(_activas_en(app, caso)[0])


def test_las_obras_del_anio_van_a_sus_casos(monkeypatch):
    """025:RF-41 — con un año, la obra en «Sin proyecto <año>» y en «Con proyecto <año>», que
    se crea como su copia después de la obra; los casos sin año no la tienen."""
    from test_obras_pf_guion import _calibrada, _obra_terna, _plan as _plan_obras, _terna
    from test_obras_pf_guion import guion as obras_guion

    app, alims = _calibrada(random.Random(4))
    monkeypatch.setitem(obras_guion.CONSTRUCTORES, 'terna', _terna)
    assert casos_pf.preparar_sin(app, {'project': 'P', 'feeders': alims, 'anio_casos': ANIO,
                                       'caso_base_sin_verificar': {}})[1] == 0
    plan = {**_plan_obras(alims, obras=[_obra_terna(alims[0], ['Sin proyecto', 'Con proyecto'])]),
            'anio_casos': ANIO}
    informe, rc = obras_guion.aplicar(app, plan)
    assert rc == 0, informe
    obra = informe['obras'][0]['variacion']
    assert obra in _activas_por_nombre(app, f'Sin proyecto {ANIO}')
    assert obra in _activas_por_nombre(app, f'Con proyecto {ANIO}')
    assert casos_pf.rol_de(casos_pf.caso(app, 'con', ANIO)) == f'con@{ANIO}'
    for caso in ('Sin proyecto', 'Con proyecto', 'Caso base'):
        assert obra not in _activas_por_nombre(app, caso), caso


def test_las_cargas_reutilizadas_traen_sus_obras():
    """025:RF-42 — una carga de los casos sin año reutilizada en «Con proyecto <año>» activa
    allí también las obras sobre las que se creó, sin duplicarlas."""
    from test_casos_pf import _variacion, cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    casos_pf.caso(app, 'con').Activate()
    obra = _variacion(app, 'Obra_enlace_F1_F2')                  # activa en «Con proyecto»
    nueva = [_nueva('N1', barra='F1_B2', tension_bt_kv=0.38)]
    primera, rc = cargas_guion.ejecutar(app, {**_plan_cargas(['F1'], nuevas=nueva), 'base': base},
                                        simular=False)
    assert rc == 0, primera
    antes = set(app.carpetas['scheme'].GetContents('*.IntScheme'))
    informe, rc = cargas_guion.ejecutar(
        app, {**_plan_cargas(['F1'], nuevas=nueva), 'base': base, 'anio_casos': ANIO}, simular=False)
    assert rc == 0, informe
    assert informe['reutilizadas'] and informe['obras_activadas'] == [obra.loc_name]
    activas = _activas_por_nombre(app, f'Con proyecto {ANIO}')
    assert obra.loc_name in activas and primera['cargas'][0]['variacion'] in activas
    assert set(app.carpetas['scheme'].GetContents('*.IntScheme')) == antes   # nada duplicado
    assert 'operacion_de_las_obras' in informe                   # 025:RF-42b, también aquí


def test_las_obras_traen_su_operacion_al_caso_del_anio(monkeypatch):
    """025:RF-42b — IN191 + TA295 (2026-10-23): el enlace activo en «Con proyecto <año>» pero
    fuera de servicio en su escenario. Lo que las obras cambiaron en «Con proyecto» respecto de
    «Sin proyecto» se escribe en el escenario del año; lo que el año ya cambió por su cuenta se
    deja y se avisa; lo que no cambiaron las obras no se toca; vuelve el caso del principio."""
    from test_casos_pf import _Caso, _Esc, _Obj

    class App:
        def __init__(self):
            self.escenario = _Esc()
            self.casos = {r: _Caso(self, r) for r in ('sin0', 'con0', 'sin', 'con')}
            self.casos['con'].loc_name = f'Con proyecto {ANIO}'
            self.activo = self.casos['sin']

        def GetActiveStudyCase(self):
            return self.activo

        def GetActiveScenario(self):
            return self.escenario

    app = App()
    enlace, tramo, propio, quieto = _Obj('Enlace'), _Obj('SEC_1'), _Obj('SW_1'), _Obj('SW_2')
    R = 'P/Red/'
    fotos = {
        'sin0': {R + 'SEC_1': (tramo, {'outserv': 0}), R + 'SW_1': (propio, {'on_off': 1}),
                 R + 'SW_2': (quieto, {'on_off': 1})},
        'con0': {R + 'Enlace': (enlace, {'outserv': 0}), R + 'SEC_1': (tramo, {'outserv': 1}),
                 R + 'SW_1': (propio, {'on_off': 0}), R + 'SW_2': (quieto, {'on_off': 1}),
                 R + 'Nuevo': (_Obj('Nuevo'), {'outserv': 0})},
        'sin': {R + 'SEC_1': (tramo, {'outserv': 0}), R + 'SW_1': (propio, {'on_off': 1}),
                R + 'SW_2': (quieto, {'on_off': 1})},
        'con': {R + 'Enlace': (enlace, {'outserv': 1}), R + 'SEC_1': (tramo, {'outserv': 0}),
                R + 'SW_1': (propio, {'on_off': 2}), R + 'SW_2': (quieto, {'on_off': 1})},
    }
    monkeypatch.setattr(casos_pf, '_foto_operacion', lambda a: fotos[a.activo.rol])
    monkeypatch.setattr(casos_pf, 'caso', lambda a, rol, anio=None: a.casos[rol + '0'])
    inicial = app.activo

    out = casos_pf.operacion_de_las_obras(app, {'sin': app.casos['sin'], 'con': app.casos['con']})

    assert enlace.escrito == {'outserv': 0} and tramo.escrito == {'outserv': 1}
    assert propio.escrito == {} and out['conflictos'] == [
        {'objeto': 'SW_1', 'dato': 'on_off', 'con': 0, 'anio': 2}]
    assert quieto.escrito == {} and out['faltan'] == ['Nuevo']
    assert app.escenario.guardado == 1 and app.activo is inicial
    assert all('obras' in a and 'Con proyecto' in a for a in out['avisos']) and len(out['avisos']) == 3


def test_dice_que_cargas_no_convergen_juntas(monkeypatch):
    """025:RF-43, 025:RF-48 — si «Con proyecto <año>» no converge con sus cargas nuevas, dice que
    cada una sola sí y cuál basta quitar, probándolas con las demás inactivas; al terminar
    todas siguen activas."""
    from test_casos_pf import cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    real = cargas_guion.flujo_de_carga

    def flujo(app_, *a, **k):
        activas = {v.loc_name for v in (app_.GetActiveNetworkVariations() or [])}
        dos = sum(n.startswith(('Carga_N1_', 'Carga_N2_')) for n in activas)
        return {**real(app_, *a, **k), 'converged': dos < 2}

    monkeypatch.setattr(cargas_guion, 'flujo_de_carga', flujo)
    nuevas = [_nueva('N1', barra='F1_B2', tension_bt_kv=0.38),
              _nueva('N2', barra='F1_B3', tension_bt_kv=0.38)]
    informe, rc = cargas_guion.ejecutar(
        app, {**_plan_cargas(['F1'], nuevas=nuevas), 'base': base, 'anio_casos': ANIO}, simular=False)
    j = informe['no_convergen_juntas']
    assert j['caso'] == f'Con proyecto {ANIO}' and j['solas_que_no_convergen'] == []
    assert len(j['basta_quitar_una_de']) == 2 and len(j['cargas']) == 2
    assert any('cada una sola, sí' in a and 'Hacen falta obras' in a for a in informe['avisos'])
    assert set(j['cargas']) <= _activas_por_nombre(app, f'Con proyecto {ANIO}')


# =========================================================================== T23: «Cargas nuevas»
def _caso_por_nombre(app, nombre):
    return next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == nombre)


def test_cargas_nuevas_es_copia_del_sin_proyecto_con_sus_cargas():
    """025:RF-61, 025:RF-62, 025:RF-63, 025:RF-64 — «Cargas nuevas <año>», copia de «Sin
    proyecto <año>» con un escenario propio copia del suyo y con las variaciones de las cargas
    nuevas, cada una la suya, sin ninguna obra; converge."""
    from test_casos_pf import cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    nuevas = [_nueva('N1', barra='F1_B2', tension_bt_kv=0.38),
              _nueva('N2', barra='F1_B3', tension_bt_kv=0.38)]
    informe, rc = cargas_guion.ejecutar(
        app, {**_plan_cargas(['F1'], nuevas=nuevas), 'base': base, 'anio_casos': ANIO}, simular=False)
    assert rc == 0, informe
    nombre = f'Cargas nuevas {ANIO}'
    caso = _caso_por_nombre(app, nombre)
    assert casos_pf.rol_de(caso) == f'cargas@{ANIO}'
    propias = [c['variacion'] for c in informe['cargas']]
    activas, escenario = _activas_en(app, caso)
    assert sorted(propias) == activas and not any(v.startswith('Obra_') for v in activas)
    sin = casos_pf.caso(app, 'sin', ANIO)
    assert escenario.loc_name == nombre and escenario is not _activas_en(app, sin)[1]
    assert _activas_en(app, sin)[0] == []
    assert informe['cargas_nuevas']['converge'] and informe['cargas_nuevas']['activas'] == propias
    assert len(casos_pf.casos_del_proyecto(app, ANIO)) == 3          # los de la 011, aparte


def test_cargas_nuevas_una_a_una_hasta_donde_converge(monkeypatch):
    """025:RF-65, 025:RF-66 — la carga que ya no deja converger queda inactiva en «Cargas nuevas
    <año>» con su motivo para la web, la siguiente se sigue probando y el caso queda
    convergido; «Con proyecto <año>» sigue con todas."""
    from test_casos_pf import cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    real = cargas_guion.flujo_de_carga

    def flujo(app_, *a, **k):
        activas = {v.loc_name for v in (app_.GetActiveNetworkVariations() or [])}
        n2 = any(n.startswith('Carga_N2_') for n in activas)
        otras = any(n.startswith(('Carga_N1_', 'Carga_N3_')) for n in activas)
        return {**real(app_, *a, **k), 'converged': not (n2 and otras)}

    monkeypatch.setattr(cargas_guion, 'flujo_de_carga', flujo)
    nuevas = [_nueva(f'N{i}', barra=f'F1_B{i + 1}', tension_bt_kv=0.38) for i in (1, 2, 3)]
    informe, rc = cargas_guion.ejecutar(
        app, {**_plan_cargas(['F1'], nuevas=nuevas), 'base': base, 'anio_casos': ANIO}, simular=False)
    d = informe['cargas_nuevas']
    var = {c['sed']: c['variacion'] for c in informe['cargas']}
    assert d['activas'] == [var['N1'], var['N3']] and d['converge'] is True
    (fuera,) = d['no_convergen']
    assert fuera['variacion'] == var['N2'] and fuera['sed'] == 'N2'
    assert 'N2' in fuera['texto'] and 'ya no converge' in fuera['texto']
    assert any('ya no converge' in a and 'N2' in a for a in informe['avisos'])
    assert _activas_en(app, _caso_por_nombre(app, f'Cargas nuevas {ANIO}'))[0] == sorted([var['N1'], var['N3']])
    assert set(var.values()) <= _activas_por_nombre(app, f'Con proyecto {ANIO}')


def test_cargas_nuevas_sin_las_obras_de_con_proyecto():
    """025:RF-64 — las obras que «Con proyecto <año>» activa para las cargas reutilizadas
    (RF-42) no pasan a «Cargas nuevas <año>»."""
    from test_casos_pf import _variacion, cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    casos_pf.caso(app, 'con').Activate()
    obra = _variacion(app, 'Obra_enlace_F1_F2')
    nueva = [_nueva('N1', barra='F1_B2', tension_bt_kv=0.38)]
    assert cargas_guion.ejecutar(app, {**_plan_cargas(['F1'], nuevas=nueva), 'base': base},
                                 simular=False)[1] == 0
    informe, rc = cargas_guion.ejecutar(
        app, {**_plan_cargas(['F1'], nuevas=nueva), 'base': base, 'anio_casos': ANIO}, simular=False)
    assert rc == 0, informe
    assert obra.loc_name in _activas_por_nombre(app, f'Con proyecto {ANIO}')
    activas = _activas_por_nombre(app, f'Cargas nuevas {ANIO}')
    assert obra.loc_name not in activas and informe['reutilizadas'][0]['variacion'] in activas


# =========================================================================== T26: copia fresca (PA297)
def _diagnostico(app, *, anio=ANIO, cargas=('N1',), **kw):
    """«Cargas nuevas» con ``casos_pf.cargas_nuevas`` y un flujo que siempre converge; las variaciones
    de carga quedan inactivas en el caso activo, como las deja la inserción."""
    from test_casos_pf import _variacion

    variaciones = []
    for sed in cargas:
        v = _variacion(app, f'Carga_{sed}_F1_20261112_100000')
        v.Deactivate()
        variaciones.append(v)
    sin = casos_pf.caso(app, 'sin')
    return casos_pf.cargas_nuevas(app, sin, anio, variaciones, lambda _a: (True, []), **kw), sin, variaciones


def _banco_en(app, variacion_nombre, barra='F1_B2', nombre='BC_OPERADOR'):
    """El operador pone un banco en ``barra`` con una variación activa en el caso activo."""
    from test_casos_pf import _variacion

    v = _variacion(app, variacion_nombre)
    etapa = v.GetContents('*.IntSstage')[0]
    app.grabando = etapa
    red = next(o for o in app.proyecto.GetContents('*.ElmNet', 1))
    banco = red.CreateObject('ElmShnt', nombre)
    banco.ncapa, banco.qcapn, banco.outserv = 1, 0.3, 0
    cub = next(b for b in red.GetContents('*.ElmTerm') if b.loc_name == barra).CreateObject(
        'StaCubic', f'c_{nombre}')
    cub.obj_id = banco
    app.grabando = None
    return v, banco


def test_cargas_nuevas_se_copia_de_nuevo_en_cada_insercion():
    """025:RF-79 — en cada inserción «Cargas nuevas <año>» se borra y se copia otra vez de «Sin
    proyecto <año>»: el caso de la inserción anterior no se reutiliza, queda uno solo y trae la hora
    de estudio que «Sin proyecto» tiene ahora (PA297, 2026-11-12)."""
    from test_casos_pf import cargas_guion
    from test_cargas_pf_guion import _nueva, _plan as _plan_cargas

    app, base = _red_calibrada(escenario=True)
    plan = {**_plan_cargas(['F1'], nuevas=[_nueva('N1', barra='F1_B2', tension_bt_kv=0.38)]),
            'base': base, 'anio_casos': ANIO}
    informe, rc = cargas_guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    nombre = f'Cargas nuevas {ANIO}'
    primero = _caso_por_nombre(app, nombre)
    sin = casos_pf.caso(app, 'sin', ANIO)
    sin.iStudyTime = int(sin.iStudyTime) + 3600           # el operador cambió la hora de «Sin proyecto»
    plan2 = {**plan, 'nuevas': [_nueva('N2', barra='F1_B3', tension_bt_kv=0.38)]}
    informe, rc = cargas_guion.ejecutar(app, plan2, simular=False)
    assert rc == 0, informe
    segundo = _caso_por_nombre(app, nombre)
    assert segundo is not primero and primero in app.borrados
    assert [c.loc_name for c in app.carpetas['study'].GetContents('*.IntCase')].count(nombre) == 1
    assert casos_pf.rol_de(segundo) == f'cargas@{ANIO}' and segundo.iStudyTime == sin.iStudyTime
    d = informe['cargas_nuevas']
    assert d['recreado'] is True and d['igualdad']['iguales'] is True and d['intentos'] == 1
    assert len(d['activas']) == 2 and d['con_frente_a_sin']['caso'] == f'Con proyecto {ANIO}'


def test_cargas_nuevas_trae_los_bancos_y_las_ternas_que_el_operador_puso_en_sin_proyecto():
    """025:RF-79, 025:RF-81 — lo que el operador cambió en «Sin proyecto» después de la inserción
    anterior (un banco y un tramo con dos conductores en paralelo) está en la copia nueva, y la
    comparación lo da por igual."""
    app, _base = _red_calibrada(escenario=True)
    app.atributos_en_variacion = True
    _diagnostico(app, anio=None)
    sin = casos_pf.caso(app, 'sin')
    sin.Activate()
    tramo = next(o for o in app.GetCalcRelevantObjects('*.ElmLne') if o.loc_name == 'F1_L2')
    var, banco = _banco_en(app, 'Operador_bancos_PA297')
    app.grabando = var.GetContents('*.IntSstage')[0]
    tramo.nlnum = 2
    app.grabando = None
    informe, _sin, _v = _diagnostico(app, anio=None, cargas=('N2',))
    caso = _caso_por_nombre(app, 'Cargas nuevas')
    activas, _esc = _activas_en(app, caso)
    assert var.loc_name in activas
    assert informe['igualdad']['iguales'] is True, informe['igualdad']
    caso.Activate()
    assert banco in app.GetCalcRelevantObjects('*.ElmShnt') and tramo.nlnum == 2


def test_cargas_nuevas_pone_al_dia_sus_etapas_antes_de_activar_cargas(monkeypatch):
    """025:RF-80 — ``etapas_al_dia`` se llama con «Cargas nuevas» activo y antes de activar ninguna
    carga nueva."""
    app, _base = _red_calibrada(escenario=True)
    vistos = []

    def al_dia(a):
        vistos.append((a.GetActiveStudyCase().loc_name,
                       [v.loc_name for v in a.GetActiveNetworkVariations() if v.loc_name.startswith('Carga_')]))
        return []

    monkeypatch.setattr(casos_pf, 'etapas_al_dia', al_dia)
    informe, _sin, variaciones = _diagnostico(app, anio=None)
    # La primera, antes de ninguna carga; la siguiente, ya con la carga activa (025:RF-89).
    assert vistos == [('Cargas nuevas', []), ('Cargas nuevas', [variaciones[0].loc_name])]
    assert informe['activas'] == [variaciones[0].loc_name]


def test_una_etapa_fechada_despues_de_la_hora_del_caso_queda_aplicada():
    """025:RF-80 — una etapa de una variación activa en «Sin proyecto», fechada después de la hora
    del caso (SM298, PRUEBA_007), queda antes de la hora de «Cargas nuevas», y se avisa."""
    from test_casos_pf import _variacion

    app, _base = _red_calibrada(escenario=True)
    sin = casos_pf.caso(app, 'sin')
    sin.Activate()
    v = _variacion(app, 'Fichas_F1_20261112')
    etapa = v.GetContents('*.IntSstage')[0]
    etapa.tAcTime = int(sin.iStudyTime) + 5
    informe, _sin, _v = _diagnostico(app, anio=None)
    caso = _caso_por_nombre(app, 'Cargas nuevas')
    assert v.loc_name in _activas_en(app, caso)[0]
    assert int(etapa.tAcTime) <= int(caso.iStudyTime)
    assert informe['etapas_adelantadas'] == [v.loc_name]
    assert any('no veía las etapas de' in a and 'se adelantan a la hora del caso' in a and v.loc_name in a for a in informe['avisos'])


def test_la_etapa_de_una_carga_nueva_fechada_despues_de_la_hora_queda_aplicada():
    """025:RF-89 — Pisco y Nasca (06-12): «Cargas nuevas» tenía activas las 16 y las 43 variaciones de carga, pero sus
    etapas eran de 1 a 16 s posteriores a la hora del caso, la de «Sin proyecto», y DIgSILENT no las aplicaba: el caso
    daba 57,9 MW como «Sin proyecto» y no los 81,2 MW de «Con proyecto». Las etapas se adelantaban antes de activar las
    cargas; la de cada carga queda ahora antes de la hora del caso al activarla, y se avisa."""
    app, _base = _red_calibrada(escenario=True)
    sin = casos_pf.caso(app, 'sin')
    informe, _sin, (v,) = _diagnostico_con_etapa_tardia(app, sin)
    caso = _caso_por_nombre(app, 'Cargas nuevas')
    etapa = v.GetContents('*.IntSstage')[0]
    assert v.loc_name in _activas_en(app, caso)[0] and informe['activas'] == [v.loc_name]
    assert int(etapa.tAcTime) <= int(caso.iStudyTime), (etapa.tAcTime, caso.iStudyTime)
    assert v.loc_name in informe['etapas_adelantadas']


def _diagnostico_con_etapa_tardia(app, sin):
    """Una carga nueva cuya etapa es 5 s posterior a la hora de «Sin proyecto», como las de Pisco."""
    from test_casos_pf import _variacion

    v = _variacion(app, 'Carga_N1_F1_20261203_114031')
    v.Deactivate()
    v.GetContents('*.IntSstage')[0].tAcTime = int(sin.iStudyTime) + 5
    return casos_pf.cargas_nuevas(app, sin, None, [v], lambda _a: (True, [])), sin, [v]


def test_la_comparacion_detecta_un_banco_y_dos_conductores_que_faltan():
    """025:RF-81 — objeto a objeto en los alimentadores marcados: el banco que está en «Sin
    proyecto» y no en la copia, y el tramo con ``nlnum`` 2 en uno y 1 en el otro, se listan."""
    app, _base = _red_calibrada(escenario=True)
    app.atributos_en_variacion = True
    sin = casos_pf.caso(app, 'sin')
    copia = app.carpetas['study'].AddCopy(sin, 'Copia')
    sin.Activate()
    var, _banco = _banco_en(app, 'Operador_bancos_PA297')
    tramo = next(o for o in app.GetCalcRelevantObjects('*.ElmLne') if o.loc_name == 'F1_L2')
    app.grabando = var.GetContents('*.IntSstage')[0]
    tramo.nlnum = 2
    app.grabando = None
    ref = casos_pf.foto_de_red(app, ['F1'])
    copia.Activate()
    otra = casos_pf.foto_de_red(app, ['F1'])
    difs = casos_pf.diferencias_de_red(ref, otra, 'Sin proyecto', 'Copia')
    textos = [d['texto'] for d in difs]
    assert 'en «Sin proyecto» hay ElmShnt BC_OPERADOR y en «Copia» no' in textos
    assert any(d['objeto'] == 'F1_L2' and d['dato'] == 'nlnum' and d['ref'] == 2 and d['otro'] == 1
               for d in difs)
    assert not any(d['objeto'].startswith('F2_') for d in difs)            # solo los marcados
    sin.Activate()
    assert casos_pf.diferencias_de_red(ref, casos_pf.foto_de_red(app, ['F1']), 'Sin proyecto', 'Sin') == []


@pytest.mark.parametrize('persiste', [False, True])
def test_si_la_copia_sale_distinta_se_rehace_una_vez_y_si_sigue_se_avisa(monkeypatch, persiste):
    """025:RF-83 — si la copia sale distinta se borra y se copia otra vez; si sigue distinta, se
    avisa con la lista y las cargas se activan igual (reconstruir, no bloquear)."""
    app, _base = _red_calibrada(escenario=True)
    real = casos_pf.diferencias_de_red
    llamadas = []
    falta = {'clase': 'ElmShnt', 'objeto': 'BC_1', 'dato': None,
             'texto': 'en «Sin proyecto» hay ElmShnt BC_1 y en «Cargas nuevas» no'}

    def comparar(ref, otra, *a, **k):
        llamadas.append(1)
        return [falta] if persiste or len(llamadas) == 1 else real(ref, otra, *a, **k)

    monkeypatch.setattr(casos_pf, 'diferencias_de_red', comparar)
    informe, _sin, variaciones = _diagnostico(app, anio=None)
    assert informe['intentos'] == 2 and len(llamadas) == 2
    assert app.borrados and app.borrados[-1].loc_name == 'Cargas nuevas'
    assert [c.loc_name for c in app.carpetas['study'].GetContents('*.IntCase')].count('Cargas nuevas') == 1
    assert informe['activas'] == [variaciones[0].loc_name] and informe['converge'] is True
    avisos = [a for a in informe['avisos'] if '025:RF-83' in a]
    assert informe['igualdad']['iguales'] is not persiste
    assert (avisos and 'BC_1' in avisos[0]) if persiste else not avisos


def test_si_digsilent_no_deja_borrar_el_caso_se_reutiliza_sin_duplicarlo():
    """025:RF-79 — si ``Delete`` falla, no queda un segundo «Cargas nuevas»: se reutiliza el que hay,
    se compara igual y se avisa."""
    app, _base = _red_calibrada(escenario=True)
    _diagnostico(app, anio=None)
    viejo = _caso_por_nombre(app, 'Cargas nuevas')
    object.__setattr__(viejo, 'Delete', lambda: 1)
    informe, _sin, variaciones = _diagnostico(app, anio=None, cargas=('N2',))
    assert _caso_por_nombre(app, 'Cargas nuevas') is viejo
    assert [c.loc_name for c in app.carpetas['study'].GetContents('*.IntCase')].count('Cargas nuevas') == 1
    assert any('no dejó borrar' in a and 'se reutiliza y se compara con él' in a for a in informe['avisos'])
    assert informe['igualdad']['iguales'] is True and variaciones[0].loc_name in informe['activas']


@pytest.mark.parametrize('con_el_del_sistema', [False, True])
def test_un_caso_del_operador_llamado_cargas_nuevas_no_se_toca(con_el_del_sistema):
    """025:RF-61, 025:RF-79 — un «Cargas nuevas» sin la marca del sistema no se borra ni se cambia,
    y tampoco se rehace el del sistema a su lado; se avisa."""
    app, _base = _red_calibrada(escenario=True)
    if con_el_del_sistema:
        _diagnostico(app, anio=None)
    carpeta = app.carpetas['study']
    ajeno = carpeta.CreateObject('IntCase', 'Cargas nuevas')
    ajeno.desc = ['del operador']
    casos = list(carpeta.GetContents('*.IntCase'))
    borrados = list(app.borrados)
    informe, _sin, _v = _diagnostico(app, anio=None, cargas=('N2',))
    assert app.borrados == borrados and list(carpeta.GetContents('*.IntCase')) == casos
    assert ajeno.desc == ['del operador'] and informe['converge'] is None
    assert any('que no creó el sistema' in a for a in informe['avisos'])


def test_con_proyecto_frente_a_sin_proyecto_sin_sus_obras_ni_sus_cargas():
    """025:RF-82 — «Con proyecto» se compara con «Sin proyecto» sin lo que traen sus obras y sus
    cargas nuevas: el banco de una obra no se lista; el del operador que no pasó, sí, con aviso."""
    app, _base = _red_calibrada(escenario=True)
    sin, con = casos_pf.caso(app, 'sin'), casos_pf.caso(app, 'con')
    con.Activate()
    _banco_en(app, 'Obra_bancos_F1', barra='F1_B3', nombre='BC_OBRA')
    sin.Activate()
    _banco_en(app, 'Operador_bancos_PA297')
    out = casos_pf.con_frente_a_sin(app, sin, con, ['F1'], lambda _a: (True, []))
    textos = [d['texto'] for d in out['diferencias']]
    assert textos == ['en «Sin proyecto» hay ElmShnt BC_OPERADOR y en «Con proyecto» no']
    assert out['iguales'] is False and '025:RF-82' in out['avisos'][0]
    assert app.GetActiveStudyCase() is sin


# =========================================================================== T15: escalera
def _tipo_linea(nombre, kv, ka, aereo=True, origen='proyecto'):
    return {'nombre': nombre, 'clase': 'TypLne', 'origen': origen, 'proyecto': '',
            'datos': {'uline': kv, 'sline': ka, 'cohl_': 1 if aereo else 0}}


def _perfil_escalera(costos):
    return {'escalera': {'cumplimiento': 0.95, 'sorteos': 20, 'semilla': 1, 'tolerancia_pu': 0.005,
                         'tolerancia_carga_pct': 1, 'max_variantes': 100, 'costos_unitarios': costos,
                         # 086:RF-177: la lista la da el perfil; aquí, la del único tipo de la red falsa.
                         'secciones_normalizadas': ['AAAC']},
            # 086:RF-178: los criterios que antes completaba el código, ahora del perfil, con los mismos valores.
            'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0,
                              'factor_seguridad_set_sin_tasa': 1.25, 'crecimiento_demanda_anual': 0.03,
                              'set_nueva_desde_kw': 10000, 'radio_zona_set_km': 10},
            'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}


def _escalera_falsa(tmp_path, monkeypatch, evaluar, costos, *, alimentadores=('F1',), activa=True,
                    existe=True):
    """El servicio de la escalera con DIgSILENT, los libros y el perfil sustituidos."""
    from datetime import datetime, timedelta

    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: _perfil_escalera(costos))
    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda _d: {10.0: 300})
    monkeypatch.setattr(services, 'ajuste_aplicado_en_disco', lambda *_a, **_k: {'informes': [
        {'feeder': f, 'caso': f'Sin proyecto {ANIO}', 'objetivo': {'kw': 1000.0, 'medidor': 'M1'}}
        for f in alimentadores]})
    t0 = datetime(ANIO, 1, 1)
    monkeypatch.setattr(services, '_curva_del_anio', lambda *_a, **_k: {
        f: [(t0 + timedelta(hours=h), 500.0 + (h % 24) * 20) for h in range(24 * 30)] for f in alimentadores})
    monkeypatch.setattr(services, 'obras_bibliotecas', lambda *a, **k: {'informe': {
        'alimentadores': {f: {'kv': 10.0} for f in alimentadores}, 'tipos': [_tipo_linea('AAAC 240', 10, 0.55)]}})
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda *_a: [
        {'sed': f'Q{f}', 'alimentador': f, 'barra': f'{f}_B4', 'criterio': 'barra de la troncal más cercana'}
        for f in alimentadores])
    # El contexto firmado lleva los alimentadores del plan, uno por alimentador.
    monkeypatch.setattr(services, 'native_action_context', lambda ws_, p_, feeders, accion: {'feeders': list(feeders)})
    planes = []

    def guion(ws_, ctx, script, plan, *, nombre, args=(), **_k):
        assert plan['native_action_context']['feeders'] == plan['feeders'], 'contexto de otro alimentador'
        planes.append((args, plan))
        if '--escalera-datos' in args:
            (f,) = plan['feeders']
            return 0, {'variaciones_activas': guion.variaciones, 'alimentadores': {f: {
                'troncal': [{'nombre': f'T{i}', 'largo_m': 1000.0, 'corriente_a': 100.0, 'hasta': f'{f}_T{i}'}
                            for i in range(3)],  # 042:RF-128: el banco va en una barra de la troncal
                'fuera_desde': None, 'indices': {f'{f}_B4': 2},
                'existen': [f'{f}_B4'] if existe else []}}}, None
        return 0, {'variantes': [evaluar(v['nombre']) for v in plan['variantes']]}, None

    guion.variaciones = ['Carga_Q']
    monkeypatch.setattr(services, '_guion_pf', guion)
    aplicadas = []

    def ejecutar(ws_, ctx, project, feeders, ids, otro, *, simular, anio_casos=None, apartar_cargas_de=None,
                 apartar_variaciones=None, **_k):
        aplicadas.append(([o['clase'] for o in ws_.obras if o['id'] in ids], otro, anio_casos))
        ejecutar.apartadas.append(list(apartar_cargas_de or []))
        return {'informe': {'obras': [{'variacion': 'Obra_x',
                                       'casos_activos': [f'Con proyecto {ANIO}'] if activa else []}]}}

    ejecutar.apartadas = []

    monkeypatch.setattr(services, 'obras_ejecutar', ejecutar)

    class Ctx:
        def log(self, *_a):
            pass

        def check_cancel(self):
            pass

    return services, ws, Ctx(), planes, aplicadas, ejecutar.apartadas


def test_la_escalera_elige_la_mas_barata_que_cumple_y_aplica_solo_esa(tmp_path, monkeypatch):
    """025:RF-49, 025:RF-53, 025:RF-54, 025:RF-55, 025:RF-52b — se miden todas las variantes con los
    sorteos de la curva del año; gana la de menor costo anual entre las que cumplen y solo esa se
    aplica, en «Con proyecto» del año; la que cumple sin costo y la que no cumple dicen por qué."""
    def evaluar(nombre):
        cumple = not nombre.startswith('bancos') and '+' not in nombre
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None,
                'perdidas_kw': 10.0, 'motivos': [] if cumple else ['no converge']}

    services, ws, ctx, planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    r = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)
    assert all(p['apartar_cargas_de'] == [] for _a, p in planes)        # 025:RF-69, solo F1
    (f1,) = r['alimentadores']
    assert f1['elegida'].startswith('sección') and r['sorteos'] == 20
    assert aplicadas == [(['seccion'], 'CSG_Biblioteca_tipos', ANIO)]
    (_args, ev), = [x for x in planes if '--evaluar' in x[0]]
    assert len(ev['sorteos']) == 20 and ev['anio_casos'] == ANIO and ev['barras_cargas'] == ['F1_B4']
    motivos = {t['nombre']: t['motivo'] for t in f1['tabla']}
    assert any(n.startswith('bancos') and 'no cumple con la máxima' in m for n, m in motivos.items())
    assert any(n.startswith('terna') and ('cuesta más' in m or 'escalón anterior' in m) for n, m in motivos.items())   # 042:RF-56, 098:RF-45


def test_en_un_anio_del_pide_la_escalera_mide_la_maxima_y_cuatro_anios_mas(tmp_path, monkeypatch):
    """118:RF-90, RF-92 — en los casos de un año del PIDE la variante se mide en la máxima proyectada del año, sin los sorteos
    de la curva de la medición (Pisco, año 08: 6 min por variante con 200 sorteos), y tiene que aguantar los 4 años
    siguientes con la demanda relativa a ese año."""
    def evaluar(nombre):
        cumple = nombre.startswith('sección')
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None, 'perdidas_kw': 10.0,
                'motivos': [] if cumple else ['no converge']}

    services, ws, ctx, planes, _aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    from convertersmartgrid.adaptadores import proyeccion_anual as pa
    # 118:RF-92: la demanda de los años 9 a 12 relativa a la del 8 (crece 10 % al año desde el 8).
    monkeypatch.setattr(pa, 'alcance_anual', lambda _c, _p, _f, periodo, _t: {
        'factores': {k: (1.1 ** (k - 8) if k >= 8 else 1.0) for k in range(1, periodo + 1)}, 'origen': 'aceptada',
        'aviso': '', 'tasa': None})
    marca = services.CASOS_DE_ANIO.set('PIDE/Año 08')
    try:
        services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO, por_alternativas=True)
    finally:
        services.CASOS_DE_ANIO.reset(marca)
    (_args, ev), = [x for x in planes if '--evaluar' in x[0]]
    assert ev['sorteos'] == [{'instante': 'máxima', 'factores': {}}] and ev['casos_de_anio'] == 'PIDE/Año 08'
    h = ev['horizonte']
    assert h['anios'] == [1, 2, 3, 4] and h['desde_el_anio'] == 8 and h['nuevas'] == {str(k): {} for k in range(1, 5)}
    assert [round(h['factores'][str(k)]['F1'], 4) for k in range(1, 5)] == [1.1, 1.21, 1.331, 1.4641]


@pytest.mark.parametrize('bajas, espera, no_dice', [
    ({'previo': [{'barra': 'RAMAL', 'u': 0.9449, 'sin': 0.9452}], 'causado': [], 'sin_comparacion': []},
     ('Déficit previo, fuera de esta obra', 'RAMAL', '0,9449 p.u.'), ('sin comparación',)),
    ({'previo': [], 'causado': [], 'sin_comparacion': [{'barra': 'T_NUEVO', 'u': 0.94, 'sin': None}]},
     ('sin comparación disponible', 'T_NUEVO'), ('revio',)),
])
def test_la_escalera_dice_las_barras_bajas_de_la_obra_que_elige(tmp_path, monkeypatch, bajas, espera, no_dice):
    """086:RF-48, 086:RF-50 — elige y aplica la obra igual, y el aviso dice qué sigue bajo el límite, sin códigos."""
    def evaluar(nombre):
        cumple = nombre.startswith('sección')
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None, 'perdidas_kw': 10.0,
                'motivos': [], 'u_min_mt': bajas['previo'][0]['u'] if bajas['previo'] else 0.94, 'bajo_limite': bajas}

    services, ws, ctx, _planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    assert f1['elegida'].startswith('sección') and aplicadas, 'la obra se elige y se aplica igual'
    assert f1['bajo_limite'] == bajas
    aviso = next(a for a in f1['avisos'] if 'bajo el límite' in a)
    assert 'basta para las cargas nuevas' in aviso
    assert all(x in aviso for x in espera) and not any(x in aviso for x in no_dice)
    assert 'RF-' not in aviso


def test_la_escalera_sin_barras_bajas_no_anade_avisos(tmp_path, monkeypatch):
    """086:RF-50 — sin barras bajas, los avisos de siempre."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': nombre.startswith('sección'), 'fraccion': 1.0, 'perdidas_kw': 10.0,
                'motivos': [], 'u_min_mt': 0.96, 'bajo_limite': {'previo': [], 'causado': [], 'sin_comparacion': []}}

    services, ws, ctx, *_resto = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    assert not any('bajo el límite' in a for a in f1['avisos'])


def test_una_evaluacion_de_antes_sin_el_detalle_no_da_un_ok_falso(tmp_path, monkeypatch):
    """086:RF-50 — 025:RF-73 reutiliza 24 h una evaluación que solo trae la mínima: se dice y no se afirma que sea previa."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': nombre.startswith('sección'), 'fraccion': 1.0, 'perdidas_kw': 10.0,
                'motivos': [], 'u_min_mt': 0.9449}

    services, ws, ctx, *_resto = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    aviso = next(a for a in f1['avisos'] if 'bajo el límite' in a)
    assert 'no da el detalle por barra' in aviso and 'revio' not in aviso


def test_la_escalera_no_pone_bancos_en_el_nodo_que_crea_la_variacion_de_la_carga(tmp_path, monkeypatch):
    """025:RF-44 — si DIgSILENT dice que la barra de la carga nueva no existe sin ella (un
    NODE_T_ de su variación) y la lectura no da barra existente en su tramo, no hay variante con
    bancos."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'perdidas_kw': 10.0, 'motivos': []}

    services, ws, ctx, planes, _aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000},
        existe=False)
    r = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)
    (_args, ev), = [x for x in planes if '--evaluar' in x[0]]
    nombres = [v['nombre'] for v in ev['variantes']]
    # 042:RF-128: el banco va en la troncal, nunca en la barra de la carga ni en el nodo que crea su variación.
    barras = {o['barra'] for v in ev['variantes'] for o in v['obras'] if o['clase'] == 'condensador'}
    assert nombres and barras and barras <= {'F1_T0', 'F1_T1', 'F1_T2'}, barras
    assert not any(n.startswith('regulador') for n in nombres)      # 042:RF-49: esta red es corta


def test_la_escalera_sin_ninguna_que_cumpla_no_aplica_nada(tmp_path, monkeypatch):
    """025:RF-56 — si ninguna variante cumple, no se aplica ninguna y se dice la más cercana. La que
    cumple con la máxima no tiene costo, así que 063:RF-33 tampoco la elige."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': nombre.startswith('terna'), 'fraccion': 0.5,
                'perdidas_kw': None, 'motivos': ['no converge']}

    services, ws, ctx, _planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000})
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    assert f1['elegida'] is None and f1['mas_cercana'].startswith('terna') and aplicadas == []
    assert any('y no se aplica nada' in a for a in f1['avisos'])


def test_la_evaluacion_terminada_con_el_mismo_plan_se_reutiliza(tmp_path):
    """025:RF-73 — una evaluación terminada con el mismo plan (salvo el contexto firmado) se
    reutiliza; con otros sorteos, con error o de hace más de 24 h, no."""
    import json
    import os
    import time

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    plan = {'project': 'P', 'feeders': ['F1'], 'sorteos': [{'F1': 0.5}], 'apartar_cargas_de': ['F2'],
            'native_action_context': {'firma': 'a'}}
    informe = {'variantes': [{'nombre': 'terna', 'maxima': True}]}

    def guardar(nombre, p, datos, edad_s=0.0):
        (ws.plans_dir / nombre).write_text(json.dumps(p), encoding='utf-8')
        ruta = ws.out_dir / nombre
        ruta.write_text(json.dumps(datos), encoding='utf-8')
        os.utime(ruta, (time.time() - edad_s, time.time() - edad_s))

    guardar('escalera_evaluar_a.json', plan, informe)
    assert services._evaluacion_hecha(ws, {**plan, 'native_action_context': {'firma': 'b'}}) == informe
    assert services._evaluacion_hecha(ws, {**plan, 'sorteos': [{'F1': 0.6}]}) is None
    assert services._evaluacion_hecha(ws, {**plan, 'apartar_cargas_de': []}) is None
    assert services._evaluacion_hecha(ws, {**plan, 'estado_con_proyecto': ['Obra_terna_F1']}) is None
    guardar('escalera_evaluar_a.json', plan, {'error': 'no converge', 'variantes': []})
    assert services._evaluacion_hecha(ws, plan) is None
    guardar('escalera_evaluar_a.json', plan, {**informe, 'cancelado': True})
    assert services._evaluacion_hecha(ws, plan) is None
    guardar('escalera_evaluar_a.json', plan, informe, edad_s=services.VIGENCIA_EVALUACION_S + 60)
    assert services._evaluacion_hecha(ws, plan) is None


def test_la_escalera_no_vuelve_a_medir_lo_ya_evaluado(tmp_path, monkeypatch):
    """025:RF-73 — con la evaluación de F1 ya hecha, el servicio no llama al guion para medirla."""
    def evaluar(nombre):
        cumple = nombre.startswith('terna') and '+' not in nombre
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None,
                'perdidas_kw': 10.0, 'motivos': [] if cumple else ['no converge']}

    services, ws, ctx, planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'nueva_terna': 40000})
    vistos = []

    def hecha(ws_, plan):
        vistos.append(plan['estado_con_proyecto'])
        return {'variantes': [evaluar(v['nombre']) for v in plan['variantes']]}

    monkeypatch.setattr(services, '_evaluacion_hecha', hecha)
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    assert not [a for a, _p in planes if '--evaluar' in a]
    assert f1['elegida'].startswith('terna') and len(aplicadas) == 1
    assert vistos == [['Carga_Q']]


def test_si_ya_cumple_con_barras_bajas_tambien_lo_dice(tmp_path, monkeypatch):
    """086:RF-48, 086:RF-50 — «ya cumple» es para las cargas: las barras bajas que siguen se dicen al lado."""
    services, ws, ctx, _planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, lambda n: {'nombre': n}, {'nueva_terna': 40000})
    falso = services._guion_pf
    bajas = {'previo': [{'barra': 'RAMAL', 'u': 0.9449, 'sin': 0.9452}], 'causado': [], 'sin_comparacion': []}

    def guion(ws_, ctx_, script, plan, *, nombre, args=(), **k):
        if '--evaluar' in args:
            return 0, {'variantes': [], 'ya_cumple': {'fraccion': 1.0, 'perdidas_kw': 5.0, 'bajo_limite': bajas}}, None
        return falso(ws_, ctx_, script, plan, nombre=nombre, args=args, **k)

    monkeypatch.setattr(services, '_guion_pf', guion)
    (f1,) = services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)['alimentadores']
    assert aplicadas == [] and f1['ya_cumple']
    assert any('Déficit previo, fuera de esta obra: RAMAL a 0,9449 p.u.' in a and 'bajo el límite' in a for a in f1['avisos'])


def test_si_con_proyecto_ya_cumple_no_se_aplica_nada_y_queda_resuelto(tmp_path, monkeypatch):
    """025:RF-74 — si «Con proyecto» ya cumple, no se elige ni se aplica nada, se dice, y el
    alimentador cuenta como resuelto para los siguientes."""
    services, ws, ctx, planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, lambda n: {'nombre': n}, {'nueva_terna': 40000}, alimentadores=('F1', 'F2'))
    falso = services._guion_pf

    def guion(ws_, ctx_, script, plan, *, nombre, args=(), **k):
        if '--evaluar' in args:
            planes.append((args, plan))
            return 0, {'variantes': [], 'ya_cumple': {'fraccion': 1.0, 'perdidas_kw': 5.0}}, None
        return falso(ws_, ctx_, script, plan, nombre=nombre, args=args, **k)

    monkeypatch.setattr(services, '_guion_pf', guion)
    r = services.obras_escalera(ws, ctx, 'P', ['F1', 'F2'], anio_casos=ANIO)
    assert aplicadas == []
    assert all(f['elegida'] is None and any('ya cumple con lo que tiene' in a for a in f['avisos']) for f in r['alimentadores'])
    de_f2 = [p for a, p in planes if p['feeders'] == ['F2']]
    assert de_f2 and all(p['apartar_cargas_de'] == [] for p in de_f2)


def test_sin_el_estado_de_con_proyecto_se_vuelve_a_medir(tmp_path, monkeypatch):
    """025:RF-73 — si la lectura no dice qué variaciones están activas, no se reutiliza nada."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': False, 'fraccion': None, 'perdidas_kw': None,
                'motivos': ['no converge']}

    services, ws, ctx, planes, _aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'nueva_terna': 40000})
    services._guion_pf.variaciones = None
    monkeypatch.setattr(services, '_evaluacion_hecha', lambda *_a: pytest.fail('no debe reutilizar'))
    services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO)
    assert [a for a, _p in planes if '--evaluar' in a]


@pytest.mark.parametrize('activa', [True, False])
def test_la_elegida_se_aplica_con_las_mismas_cargas_apartadas_y_solo_activa_resuelve(
        tmp_path, monkeypatch, activa):
    """025:RF-69 cambiado por 087:RF-60 — la elegida de F1 se evalúa y se aplica con las cargas nuevas de F2 activas,
    como el sistema real (Pisco, 2026-11-25: con las de los demás apartadas, el sistema entero no cumplía al juntarlas);
    y si la obra de F1 no converge al aplicarla, se dice (Pisco, 2026-10-24: la de SI293 quedó inactiva)."""
    def evaluar(nombre):
        cumple = nombre.startswith('terna') and '+' not in nombre
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None,
                'perdidas_kw': 10.0, 'motivos': [] if cumple else ['no converge']}

    services, ws, ctx, planes, _aplicadas, apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'nueva_terna': 40000}, alimentadores=('F1', 'F2'), activa=activa)
    r = services.obras_escalera(ws, ctx, 'P', ['F1', 'F2'], anio_casos=ANIO)
    assert apartadas[0] == []
    de_f2 = [p for _a, p in planes if p['feeders'] == ['F2']]
    assert de_f2 and all(p['apartar_cargas_de'] == [] for p in de_f2)
    f1 = r['alimentadores'][0]
    assert any('su flujo no converge al aplicarla' in a for a in f1['avisos']) is (not activa)

def test_la_base_de_las_cargas_se_encuentra_en_otra_ejecucion(tmp_path):
    """025:RF-37 (007:RF-40) — la calibración de 2025 quedó en la ejecución anterior; al
    volver a cargar la fuente hay otra, y la base pedida por su token se sigue encontrando.
    Sin token también (2026-10-24: tras reiniciar la web, el paso de cargas de Pisco no
    encontraba su base); si la ejecución activa tiene una del proyecto, manda esa."""
    import json
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    vieja = tmp_path / 'runs' / 'r1' / 'salida'
    vieja.mkdir(parents=True)
    (vieja / 'ajuste_cabecera_aplicacion_tok123_1.json').write_text(json.dumps(
        {'project': 'P', 'feeder': 'A1', 'caso': f'Sin proyecto {ANIO}'}), encoding='utf-8')
    ws.active_run_id = 'r2'
    (tmp_path / 'runs' / 'r2' / 'salida').mkdir(parents=True)
    hallado = services.ajuste_aplicado_en_disco(ws, None, 'tok123')
    assert hallado and hallado['id'] == 'disco:tok123' and hallado['feeders'] == ['A1']
    assert services.ajuste_aplicado_en_disco(ws, 'P')['id'] == 'disco:tok123'
    assert services.ajuste_aplicado_en_disco(ws, 'OTRO') is None
    (tmp_path / 'runs' / 'r2' / 'salida' / 'ajuste_cabecera_aplicacion_nuevo_1.json').write_text(
        json.dumps({'project': 'P', 'feeder': 'A1', 'caso': 'Sin proyecto'}), encoding='utf-8')
    assert services.ajuste_aplicado_en_disco(ws, 'P')['id'] == 'disco:nuevo'


def test_la_base_de_un_solo_alimentador_se_encuentra_por_su_token(tmp_path):
    """025:RF-37 (007:RF-40) — la calibración de un proyecto de un solo alimentador deja su
    informe sin ``_n`` (``…_<token>.json``); pedida por su token, en la ejecución activa o en
    otra, se encuentra igual (CA191, 2026-10-24: «No se encuentra el ajuste de la base»)."""
    import json
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path)
    activa = tmp_path / 'runs' / 'r1' / 'salida'
    activa.mkdir(parents=True)
    ws.active_run_id = 'r1'
    (activa / 'ajuste_cabecera_aplicacion_tok1.json').write_text(json.dumps(
        {'project': 'P', 'feeder': 'CA191', 'caso': 'Sin proyecto'}), encoding='utf-8')
    (activa / 'ajuste_cabecera_aplicacion_tok10_1.json').write_text(json.dumps(
        {'project': 'P', 'feeder': 'OTRO', 'caso': 'Sin proyecto'}), encoding='utf-8')
    hallado = services.ajuste_aplicado_en_disco(ws, None, 'tok1')
    assert hallado and hallado['id'] == 'disco:tok1' and hallado['feeders'] == ['CA191']
    ws.active_run_id = 'r2'
    (tmp_path / 'runs' / 'r2' / 'salida').mkdir(parents=True)
    hallado = services.ajuste_aplicado_en_disco(ws, None, 'tok1')
    assert hallado and hallado['feeders'] == ['CA191']


def test_volver_a_calibrar_el_anio_reutiliza_sus_casos():
    """025:RF-18 (011:RF-6) — la segunda calibración del año no crea casos nuevos."""
    app, _base = _red_calibrada()
    plan = {**_plan_ajuste(), 'anio_casos': ANIO}
    assert ajuste_pf.ejecutar(app, plan)[1] == 0
    antes = _nombres(app)
    assert ajuste_pf.ejecutar(app, plan)[1] == 0
    assert _nombres(app) == antes


def test_la_sustitucion_con_casos_del_anio_queda(tmp_path, monkeypatch):
    """098:RF-36 (A) — con ``anio_casos``, la fila dice «Con proyecto» y el caso se llama «Con proyecto <año>»: la nueva
    se da por buena igual, y la vieja se borra; antes se deshacía siempre (CA191_CHN192 tiene casos de año)."""
    from test_obras_pf_guion import _calibrada, _obra_terna, _plan as _plan_obras, _terna
    from test_obras_pf_guion import guion as obras_guion

    app, alims = _calibrada(random.Random(7))
    monkeypatch.setitem(obras_guion.CONSTRUCTORES, 'terna', _terna)
    assert casos_pf.preparar_sin(app, {'project': 'P', 'feeders': alims, 'anio_casos': ANIO,
                                       'caso_base_sin_verificar': {}})[1] == 0
    plan = {**_plan_obras(alims, obras=[_obra_terna(alims[0], ['Sin proyecto', 'Con proyecto'])],
                          aperturas_fichero=str(tmp_path / 'aperturas.json')), 'anio_casos': ANIO}
    informe, rc = obras_guion.aplicar(app, plan)
    assert rc == 0, informe
    vieja = informe['obras'][0]['variacion']
    hecho, rc = obras_guion.sustituir(app, {**plan, 'obras': [_obra_terna(alims[0], ['Con proyecto'], ('L2',))],
                                            'sustituir': {'variaciones': [vieja], 'operacion': [], 'alimentador': alims[0]}})
    assert hecho['sustitucion']['hecha'], hecho['sustitucion']
    (nueva,) = hecho['sustitucion']['nuevas']
    assert nueva in _activas_por_nombre(app, f'Con proyecto {ANIO}')
    assert vieja not in {v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme', 1)}


@pytest.mark.parametrize('kw, guarda', [({}, True), ({'basta_una': True, 'por_alternativas': True}, True),
                                         ({'basta_una': True, 'aplicar': True}, True),
                                         ({'basta_una': True, 'aplicar': False}, False)])
def test_114_rf45_la_escalera_del_con_proyecto_deja_sus_episodios(tmp_path, monkeypatch, kw, guarda):
    """114:RF-45 — Pisco e Ica (2026-12-03) terminaron su «Con proyecto» sin un solo episodio: la web mide cada escalón
    con ``basta_una`` y ``por_alternativas`` y aplica con ``basta_una``, y el enganche solo saltaba sin ``basta_una``.
    Ahora deja su episodio todo lo que mide alternativas o aplica; solo la pregunta suelta de si hay obra no."""
    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'perdidas_kw': 10.0, 'motivos': []}

    services, ws, ctx, _planes, _aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000})
    avisados: list[str] = []
    monkeypatch.setattr(services, 'AL_TERMINAR_ESCALERA', [lambda *_a, fase, **_k: avisados.append(fase)])
    services.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=2026, **kw)
    assert bool(avisados) is guarda


def _escalera_de_tres(tmp_path, monkeypatch, evaluar, conjunto: bool):
    """042:RF-169: la escalera de F1, F2 y F3 sin aplicar nada, con la huella de su red, y lo que pide cada orden."""
    services, ws, ctx, planes, aplicadas, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000},
        alimentadores=('F1', 'F2', 'F3'))
    falso = services._guion_pf

    def guion(ws_, ctx_, script, plan, *, nombre, args=(), **k):
        if '--escalera-datos' in args:
            rc, datos, rep = falso(ws_, ctx_, script, plan, nombre=nombre, args=args, **k)
            return rc, {**datos, 'huella_red': 'misma red'}, rep
        if plan.get('primeras_en_conjunto'):
            planes.append((args, plan))
            primeras = {}
            for f, pedidas in plan['primeras_en_conjunto'].items():
                filas = []
                for v in pedidas['variantes']:          # como el guion: hasta la primera que cumple con la máxima
                    filas.append({**evaluar(v['nombre']), 'fraccion': None, 'en_conjunto': sorted(plan['primeras_en_conjunto'])})
                    if filas[-1]['maxima']:
                        break
                primeras[f] = {'filas': filas, 'sigue': 'cumple con la máxima' if filas[-1]['maxima'] else 'sin más variantes'}
            return 0, {'primeras': primeras}, None
        if '--evaluar' in args:
            planes.append((args, plan))
            ya = {x['nombre']: x for x in plan.get('ya_medidas') or []}
            return 0, {'variantes': [ya.get(v['nombre']) or evaluar(v['nombre']) for v in plan['variantes']]}, None
        return falso(ws_, ctx_, script, plan, nombre=nombre, args=args, **k)

    guion.variaciones = falso.variaciones
    monkeypatch.setattr(services, '_guion_pf', guion)
    if not conjunto:
        monkeypatch.setattr(services, '_primeras_en_conjunto', lambda *_a, **_k: None, raising=False)
    r = services.obras_escalera(ws, ctx, 'P', ['F1', 'F2', 'F3'], anio_casos=ANIO, aplicar=False, memo={})
    return r, planes, aplicadas


def test_042_rf169_tres_alimentadores_miden_sus_variantes_en_una_orden_y_eligen_lo_mismo(tmp_path, monkeypatch):
    """042:RF-169 — con tres alimentadores con variantes por medir, una sola orden ``--evaluar`` lleva las variantes de los
    tres para medirlas juntas; lo que no cumple con la máxima no se mide otra vez en la orden de cada uno (098:RF-32), y
    cada alimentador sale con la misma tabla, el mismo veredicto y la misma elegida que con su escalera propia."""
    def evaluar(nombre):
        cumple = nombre.startswith('sección') and '+' not in nombre
        return {'nombre': nombre, 'maxima': cumple, 'fraccion': 1.0 if cumple else None, 'perdidas_kw': 10.0,
                'motivos': [] if cumple else ['no converge'], 'u_cargas': {'B4': 0.97 if cumple else 0.91}}

    junta, planes, aplicadas = _escalera_de_tres(tmp_path / 'junta', monkeypatch, evaluar, conjunto=True)
    propia, planes_propia, aplicadas_propia = _escalera_de_tres(tmp_path / 'propia', monkeypatch, evaluar, conjunto=False)
    assert not [p for _a, p in planes_propia if p.get('primeras_en_conjunto')]
    (conjunta,) = [p for _a, p in planes if p.get('primeras_en_conjunto')]
    assert conjunta['feeders'] == ['F1', 'F2', 'F3'] and conjunta['sorteos'] == [] and conjunta['variantes'] == []
    assert set(conjunta['primeras_en_conjunto']) == {'F1', 'F2', 'F3'}
    # Las que el conjunto mide antes de la primera que cumple con la máxima: esas no se miden otra vez.
    medidas_juntas = {}
    for f, x in conjunta['primeras_en_conjunto'].items():
        nombres = [v['nombre'] for v in x['variantes']]
        primera = next((i for i, n in enumerate(nombres) if evaluar(n)['maxima']), len(nombres))
        medidas_juntas[f] = nombres[:primera]
    assert all(medidas_juntas.values()), medidas_juntas
    for f in ('F1', 'F2', 'F3'):
        (de_f,) = [p for a, p in planes if '--evaluar' in a and p['feeders'] == [f]]
        assert set(medidas_juntas[f]) <= {x['nombre'] for x in de_f.get('ya_medidas') or []}, f
    resumen = [lambda a: (a['alimentador'], a['elegida'], a.get('ya_cumple'),
                          [(t['nombre'], t['maxima'], t['factible'], t['motivo']) for t in a['tabla']])]
    assert [resumen[0](a) for a in junta['alimentadores']] == [resumen[0](a) for a in propia['alimentadores']]
    assert all(a['elegida'] and a['elegida'].startswith('sección') for a in junta['alimentadores'])
    assert aplicadas == aplicadas_propia == []

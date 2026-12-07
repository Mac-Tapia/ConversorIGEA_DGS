"""Spec 072, RF-114 a RF-117: cada año del PIDE recalibrado con el pronóstico de cada alimentador y sus tres casos.

Usuario, 2026-12-07: «el PIDE ya debe trabajar sincronizado con el pronóstico del modelo según alimentador; en cada año
debe recalibrar en todos los años y en todos los casos aplicando las variaciones; en el caso con cargas incrementar las
cargas nuevas que entran en ese año, y en el caso con proyecto se planean las obras si requiere, considerando las obras
vinculantes». El PIDE de Pisco con 245daee3 escalaba sus años con una sola tasa, solo diagnosticaba «Sin proyecto» y
dejaba fuera el pronóstico emitido mientras no se aceptara. Datos sintéticos; DIgSILENT con ``fake_pf``.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.aplicacion import pide_corto_plazo as pcp


# --------------------------------------------------------------------------- RF-114
def test_072_rf114_sin_aceptada_el_pide_usa_el_pronostico_del_modelo_elegido(tmp_path, monkeypatch):
    """072:RF-114 — sin proyección aceptada, los años del PIDE salen del pronóstico emitido del modelo elegido para ese
    alimentador, con su origen y su aviso; la tasa del perfil solo si el modelo no lo trae."""
    from convertersmartgrid.adaptadores import proyeccion_anual as pa
    from convertersmartgrid.presentacion.web import services

    rnd = random.Random()
    ks = sorted(rnd.sample(range(1, 21), rnd.randint(2, 6)))
    crec = {k: 1.0 + rnd.uniform(0.01, 0.05) * k for k in range(1, 21)}
    monkeypatch.setattr(pa, 'proyeccion_emitida', lambda carpeta, p: {'modelo': 'M_ELEGIDO'})
    monkeypatch.setattr(pa, 'factores_anuales_de_la_proyeccion',
                        lambda datos, f, periodo: dict(crec) if datos and f == 'F1' else None)
    r = services._factores_del_estudio(tmp_path, 'P', 'F1', 'pide', ks, 0.03, None)
    assert r['origen'] == 'sin_validar' and 'M_ELEGIDO' in r['aviso']
    assert r['factores'] == {k: pytest.approx(crec[k]) for k in ks}
    otro = services._factores_del_estudio(tmp_path, 'P', 'F2', 'pide', ks, 0.03, None)
    assert otro['origen'] == 'tasa_perfil' and otro['factores'][ks[-1]] == pytest.approx(1.03 ** ks[-1])


@pytest.fixture
def web(tmp_path, monkeypatch):
    """Un espacio con un proyecto calibrado: alimentadores y SED sorteados, con un cliente fijo cada uno."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    rnd = random.Random()
    feeders = sorted({f'AL{rnd.randint(100, 999)}' for _ in range(rnd.randint(2, 5))})
    perfil = {'planificacion': {'anios_horizonte': [4, 8, 12], 'crecimiento_demanda_anual': 0.03,
                                'periodo_corto_plazo_anios': 3}}
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: perfil)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.estructura_empresa', lambda *a, **k: None)
    monkeypatch.setattr(services, '_carpeta_de_proyeccion', lambda ws, p: tmp_path / 'proyeccion')
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, p=None: 'Carpeta')
    monkeypatch.setattr(services, 'alternativas_de_la_escalera', lambda *a, **k: {})
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        wid = cliente.post('/api/workspaces', json={'name': 'p'}).json()['id']
        ws = cliente.app.state.store.get(wid)
        ws.anios_casos['P'] = 2026
        calibracion = {}
        for f in feeders:
            sed = {f'{f}_S{i}': [rnd.uniform(10, 200), 1.0] for i in range(rnd.randint(3, 12))}
            primera = next(iter(sed))
            calibracion[f] = {'sed': sed, 'cabecera': {'kw': sum(v[0] for v in sed.values()) * 1.04, 'kvar': 1.0},
                              'fijas': [{'sed': primera, 'cliente': f'CLI_{f}', 'p_kw': sed[primera][0]}], 'anio': 2026}
        ws.calibraciones['P'] = calibracion
        yield services, ws, feeders


class _Lim:
    tension_min_pu, tension_max_pu, cargabilidad_max_pct, transformador_max_pct = 0.95, 1.05, 100, 80


def test_072_rf114_rf115_el_plan_del_pide_recalibra_largo_plazo_y_detallado_con_sus_tres_casos(web, monkeypatch):
    """072:RF-114 / 072:RF-115 — el plan del PIDE lleva el año 00, los del largo plazo y los del detallado sin repetir;
    los tres casos; cada alimentador en su máxima del año, con su cliente fijo con su propia proyección; las cargas
    nuevas con lo que entró hasta cada año."""
    services, ws, feeders = web
    monkeypatch.setattr(services, '_ingreso_de_las_cargas',
                        lambda ws, p: [{'variacion': 'Carga_X', 'alimentador': feeders[0], 'kw': 300.0,
                                        'perfil': [[5, 0.5], [7, 1.0]]}])
    estudio = SimpleNamespace(largo_plazo=(4, 8, 12), detalle_pide=(4, 5, 6, 7))
    avisos: list[str] = []
    plan = services._pide_recalibrado(ws, 'P', feeders + ['SIN_CALIBRAR'], estudio, _Lim(),
                                      {'feeders': feeders}, avisos)
    assert plan is not None, avisos
    assert plan['anios'] == [0, 4, 5, 6, 7, 8, 12] and plan['corto_plazo']['anios'] == plan['anios']
    assert plan['corto_plazo']['casos'] == ['sin', 'cargas', 'con'] and plan['casos_por_anio'] is True
    assert sorted(plan['feeders']) == feeders and any('SIN_CALIBRAR' in a for a in avisos)
    for f in feeders:
        c = ws.calibraciones['P'][f]
        sed = {s: v[0] for s, v in c['sed'].items()}
        for k in (5, 12):
            esc = plan['corto_plazo']['factores'][str(k)][f]
            por = plan['corto_plazo']['factores_carga'][str(k)]
            total = sum(v * por.get(s, esc) for s, v in sed.items())
            assert total == pytest.approx(sum(sed.values()) * 1.03 ** k), f'{f} en su máxima del año {k}'
    assert plan['corto_plazo']['nuevas']['4']['Carga_X'] == 0.0
    assert plan['corto_plazo']['nuevas']['6']['Carga_X'] == pytest.approx(0.5)
    assert plan['corto_plazo']['nuevas']['8']['Carga_X'] == pytest.approx(1.0)


# --------------------------------------------------------------------------- RF-115 y RF-117 en DIgSILENT (doble)
@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('pide_pf.py', 'pide_pf_guion_072_rf114', tools_en_path=True)


def _proyecto(monkeypatch, feeders):
    casos_pf = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(casos_pf, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=tuple(feeders), cargas_por_alim=3, bt=True, flujo=True, escenario=True)
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    base = {'variaciones': [], 'feeders': list(feeders), 'ajustes': [], 'excluidos': []}
    plan = {'project': 'P', 'folder': None, 'feeders': list(feeders), 'base': base, 'caso_base_sin_verificar': {}}
    assert casos_pf.preparar_sin(app, plan)[1] == 0 and casos_pf.preparar_con(app, plan)[1] == 0
    app.carpetas['study'].AddCopy(casos_pf.caso(app, 'con'), 'Cargas nuevas')
    casos_pf.caso(app, 'sin').Activate()
    return app


def _plan(feeders, ks, lim):
    factores = {f: {'factores': {k: 1.0 + 0.1 * k for k in range(max(ks) + 1)}, 'origen': 'sin_validar'} for f in feeders}
    corto = {**pcp.plan_por_anios(feeders, max(ks), factores), 'anios': ks, 'casos': ['sin', 'cargas', 'con'],
             'factores_carga': {}}
    return {'project': 'P', 'feeders': list(feeders), 'case': 'sin_proyecto', 'anios': ks, 'casos_por_anio': True,
            'cargas_nuevas': [], 'corto_plazo': corto, 'limites': lim,
            'native_action_context': contexto_nativo('P', list(feeders), 'pide')}


def test_072_rf115_los_tres_casos_de_cada_anio_y_cada_problema_con_su_caso(guion, monkeypatch):
    """072:RF-115 — cada año diagnostica sus tres casos y cada problema dice de qué caso es."""
    feeders = ['F1', 'F2']
    app = _proyecto(monkeypatch, feeders)
    # Un mínimo de tensión inalcanzable: todas las barras incumplen y cada caso tiene problemas que nombrar.
    lim = {'tension_min_pu': 2.0, 'tension_max_pu': 3.0, 'cargabilidad_max_pct': 100, 'transformador_max_pct': 80}
    informe, rc = guion.ejecutar(app, _plan(feeders, [0, 4, 5], lim))
    assert rc == 0, informe
    assert [a['anio'] for a in informe['anios']] == [0, 4, 5]
    vistos = set()
    for fila in informe['anios']:
        assert set(fila['diagnostico']) == {'sin', 'cargas', 'con'}
        for rol, d in fila['diagnostico'].items():
            assert d['caso'].endswith(pcp.NOMBRE_DEL_CASO[rol])
            for p in d.get('problemas') or []:
                assert p['caso'] == rol, (rol, p)
                vistos.add(rol)
    assert vistos == {'sin', 'cargas', 'con'}, 'cada caso con sus problemas, y nombrados'


def test_072_rf117_el_estudio_de_caso_base_queda_como_estaba(guion, monkeypatch):
    """072:RF-117 — los años son copias en «PIDE/Año NN»; los casos del estudio de caso base siguen, con su demanda,
    y el caso activo vuelve a ser el de antes."""
    feeders = ['F1']
    app = _proyecto(monkeypatch, feeders)
    antes = {c.loc_name: c for c in app.carpetas['study'].GetContents('*.IntCase')}
    activo = app.GetActiveStudyCase()
    cargas = [c for e in app.proyecto.GetContents('*.ElmFeeder', 1) for c in e.GetObjs('ElmLod')]
    demanda = {id(c): c.scale0 for c in cargas}
    lim = {'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 100, 'transformador_max_pct': 80}
    informe, rc = guion.ejecutar(app, _plan(feeders, [0, 4], lim))
    assert rc == 0, informe
    despues = {c.loc_name: c for c in app.carpetas['study'].GetContents('*.IntCase')}
    assert all(despues.get(n) is c for n, c in antes.items()), 'ningún caso del estudio de caso base se renueva'
    assert all(c.scale0 == pytest.approx(demanda[id(c)]) for c in cargas), 'su demanda, como estaba'
    assert app.GetActiveStudyCase() is activo
    assert all(r['caso'].startswith('PIDE/Año ') for f in informe['anios'] for r in f['casos'].values())


# --------------------------------------------------------------------------- RF-116
def test_072_rf116_las_obras_parten_de_lo_que_no_cumple_con_las_cargas_nuevas():
    """072:RF-116 — las obras del PIDE se plantean con lo que no cumple «Cargas nuevas» de cada año (y si no converge,
    eso); el año sin ese caso, con «Sin proyecto»; el informe de los formatos no cambia."""
    from convertersmartgrid.presentacion.web.services import problemas_para_las_obras

    sin = [{'tipo': 'tension', 'elemento': 'B1', 'caso': 'sin'}]
    cargas = [{'tipo': 'tension', 'elemento': 'B9', 'caso': 'cargas'}, {'tipo': 'cargabilidad', 'elemento': 'L2', 'caso': 'cargas'}]
    informe = {'anios': [
        {'anio': 0, 'converge': True, 'problemas': sin, 'diagnostico': {'sin': {'converge': True, 'problemas': sin},
                                                                         'cargas': {'converge': True, 'problemas': cargas}}},
        {'anio': 4, 'converge': True, 'problemas': sin, 'diagnostico': {'cargas': {'converge': False}}},
        {'anio': 8, 'converge': True, 'problemas': sin}]}
    r = problemas_para_las_obras(informe)
    assert [p['elemento'] for p in r['anios'][0]['problemas']] == ['B9', 'L2']
    assert r['anios'][1]['converge'] is False and r['anios'][1]['problemas'][0]['causa'] == 'no_converge'
    assert r['anios'][2]['problemas'] == sin
    assert informe['anios'][0]['problemas'] == sin, 'el informe original queda con sus tres casos'

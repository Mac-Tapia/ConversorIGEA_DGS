"""087:RF-1 a RF-6, RF-10 a RF-13, RF-28 — el oráculo en la escalera por alimentador, por tandas."""
from __future__ import annotations

import pytest
from apoyo import activar_perfil_de_referencia, cargar_herramienta
from test_optimizacion_oraculo import _alimentador, _dos_cargas, _espacio, _grafo, _p, NUEVA, TIPOS

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.aplicacion.escalera_optima import Variante
from convertersmartgrid.presentacion.web import services
from convertersmartgrid.presentacion.web.jobs import JobCancelled


class _Ctx:
    def __init__(self):
        self.textos = []

    def log(self, texto='', *_a, **_k):
        self.textos.append(texto)

    def check_cancel(self):
        pass


def _aplicadas():
    return [{'sed': 'A', 'alimentador': 'F1', 'kw': 100.0, 'variacion': 'Carga_A'}]


def _v(n):
    return Variante(n, ('bancos',), [{'clase': 'condensador', 'barra': 'B', 'q_kvar': 100.0}], {'bancos': 1.0})


@pytest.fixture(autouse=True)
def _medicion_aparte(monkeypatch, tmp_path):
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    # 086:RF-178: el plan por etapas pide el crecimiento del perfil; con el de referencia, el 3 % de antes.
    activar_perfil_de_referencia(monkeypatch, tmp_path)
    # 087:RF-45: la confirmación conjunta tiene sus pruebas en test_obras_integrales; aquí, que cumple.
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: {'cumple': True})


def _con_seleccion(monkeypatch, seleccion, cumple_en):
    llamadas = []
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: seleccion)

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, solo=None, **k):
        llamadas.append({'aplicar': aplicar, 'variantes': [v.nombre for v in (variantes_de or {}).get(feeders[0], [])], 'solo': solo})
        if aplicar:
            return {'alimentadores': []}
        nombres = llamadas[-1]['variantes']
        tabla = [{'nombre': n, 'maxima': n == cumple_en, 'fraccion': 1.0 if n == cumple_en else None,
                  'factible': n == cumple_en} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': cumple_en if cumple_en in nombres else None, 'tabla': tabla}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)
    return llamadas


def _seleccion(n, buenas=None):
    orden = [_v(f'v{i}') for i in range(n)]
    buenas = n if buenas is None else buenas
    tabla = [{'nombre': v.nombre, 'cumple': i < buenas, 'costo_anual': 1000.0 + i if i < buenas else None, 'v_min': 0.97}
             for i, v in enumerate(orden)]
    return {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {'cumplen': 1}, 'pareto': {'frente': []},
                                     'perdidas_energia': {'energia_kwh_anio': 10.0}, 'ya_cumple': False}}, 'tanda': 3}


def test_digsilent_mide_primero_una_tanda_y_para_si_cumple(monkeypatch):
    """087:RF-1, 087:RF-2 — del orden del oráculo, DIgSILENT mide solo la primera tanda si en ella hay obra."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(7), 'v1')
    r = services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    medidas = [x for x in llamadas if not x['aplicar']]
    assert [x['variantes'] for x in medidas][0] == ['v0', 'v1', 'v2'] and not any(x['variantes'] for x in medidas[1:])
    assert r['por_alimentador']['F1']['cumple']   # 098:RF-46: los demás escalones se evalúan; no traen candidatas


def test_si_la_tanda_no_cumple_mide_la_siguiente_y_aplica_la_medida(monkeypatch):
    """087:RF-3, 087:RF-12 — hasta agotar; se aplica la que midió DIgSILENT, aunque no esté en la lista de la escalera."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(7), 'v4')
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    medidas = [x['variantes'] for x in llamadas if not x['aplicar']]
    assert medidas[:2] == [['v0', 'v1', 'v2'], ['v3', 'v4', 'v5']] and not any(medidas[2:])   # 098:RF-46
    aplicada = next(x for x in llamadas if x['aplicar'])
    assert aplicada['variantes'] == ['v4'] and aplicada['solo'] == {'F1': 'v4'}



def test_098_rf51_no_confirma_el_escalon_que_no_puede_costar_menos(monkeypatch):
    """098:RF-51 — Pisco (2026-11-25), usuario: «la escalera ¿no la hace el oráculo? se hace doble trabajo». Con los
    bancos ya confirmados a 1000 al año, la sección (5000) y la terna (9000) del oráculo no pueden ganar (098:RF-46):
    DIgSILENT no las mide y el Registro lo dice. Una más barata o casi igual sí se mide."""
    def var(nombre, clase):
        return Variante(nombre, (clase,), [{'clase': clase}], {clase: 1.0})

    def seleccion(costo_seccion):
        orden = [var('b0', 'bancos'), var('s0', 'seccion'), var('t0', 'terna')]
        costos = {'b0': 1000.0, 's0': costo_seccion, 't0': 9000.0}
        tabla = [{'nombre': v.nombre, 'cumple': True, 'costo_anual': costos[v.nombre], 'v_min': 0.97} for v in orden]
        return {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                         'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}, costos

    def preparar(costo_seccion):
        sel, costos = seleccion(costo_seccion)
        medidas = []
        monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
        monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
        monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)

        def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
            if aplicar:
                return {'alimentadores': []}
            nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
            medidas.extend(nombres)
            tabla = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': costos[n]}
                     for n in nombres]
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None,
                                       'tabla': tabla}]}
        monkeypatch.setattr(services, 'obras_escalera', escalera)
        return medidas

    medidas = preparar(5000.0)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert medidas == ['b0'], medidas
    assert r['por_alimentador']['F1']['cumple']
    assert any('no puede ganar y DIgSILENT no la mide' in t and 'seccion' in t for t in ctx.textos), ctx.textos
    # La sección del oráculo casi al mismo costo que los bancos sí se confirma: el oráculo estima las pérdidas.
    medidas = preparar(1050.0)
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert medidas == ['b0', 's0'], medidas


def test_087_rf59_digsilent_confirma_cada_alimentador_mientras_el_oraculo_elige_el_siguiente(monkeypatch):
    """087:RF-59 — usuario (2026-11-25): «cuando el oráculo termina le pasa a DIgSILENT; así van avanzando casi en
    paralelo, ya son diferentes motores». El oráculo no entrega F2 hasta que DIgSILENT haya confirmado F1: si DIgSILENT
    esperase a todos, esto no termina."""
    import threading

    confirmado_f1 = threading.Event()
    orden_eventos: list[str] = []

    def eleccion(nombre):
        v = _v(f'{nombre}_v0')
        return {'orden': [v], 'tabla': [{'nombre': v.nombre, 'cumple': True, 'costo_anual': 1000.0, 'v_min': 0.97}],
                'bayesiana': {}, 'pareto': {'frente': []}, 'perdidas_energia': {}, 'ya_cumple': False}

    def elegir(listo):
        orden_eventos.append('oraculo F1')
        listo('F1', eleccion('F1'))
        assert confirmado_f1.wait(timeout=20), 'DIgSILENT esperó a que el oráculo terminase todos'
        orden_eventos.append('oraculo F2')
        listo('F2', eleccion('F2'))
        return {}

    ctx = _Ctx()
    assert hasattr(services, '_SeleccionEnCurso'), 'sin canalización: DIgSILENT espera a que el oráculo elija todos'
    en_curso = services._SeleccionEnCurso(ctx, 3, elegir, 0.0, lambda: 7)
    aplicadas = [{'sed': 'A', 'alimentador': 'F1', 'kw': 100.0, 'variacion': 'Carga_A'},
                 {'sed': 'B', 'alimentador': 'F2', 'kw': 100.0, 'variacion': 'Carga_B'}]
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: aplicadas)
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: en_curso)

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        if nombres and not aplicar:
            orden_eventos.append(f'digsilent {feeders[0]}')
        if aplicar:
            if feeders[0] == 'F1':
                confirmado_f1.set()
            return {'alimentadores': []}
        tabla = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': 1000.0} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None, 'tabla': tabla}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)

    r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1', 'F2'])
    assert orden_eventos.index('digsilent F1') < orden_eventos.index('oraculo F2'), orden_eventos
    assert r['por_alimentador']['F1']['cumple'] and r['por_alimentador']['F2']['cumple']
    assert r['metodo'] == 'oraculo' and r['oraculo']['flujos'] == 7


def test_042_rf139_digsilent_toma_el_primero_que_entrega_el_oraculo(monkeypatch):
    """042:RF-139 — Nasca, 2026-12-03: el oráculo entregó NA102, NA203 y NA205 y DIgSILENT, en orden alfabético, esperó
    a LL202 más de una hora. Aquí el oráculo no entrega LL202 hasta que DIgSILENT confirme NA102."""
    import threading

    confirmado = threading.Event()
    eventos: list[str] = []

    def eleccion(nombre):
        v = _v(f'{nombre}_v0')
        return {'orden': [v], 'tabla': [{'nombre': v.nombre, 'cumple': True, 'costo_anual': 1000.0, 'v_min': 0.97}],
                'bayesiana': {}, 'pareto': {'frente': []}, 'perdidas_energia': {}, 'ya_cumple': False}

    def elegir(listo):
        listo('NA102', eleccion('NA102'))
        confirmado.wait(timeout=5)
        eventos.append('oraculo LL202')
        listo('LL202', eleccion('LL202'))
        return {}

    en_curso = services._SeleccionEnCurso(_Ctx(), 3, elegir, 0.0, lambda: 2)
    aplicadas = [{'sed': 'A', 'alimentador': 'NA102', 'kw': 100.0, 'variacion': 'Carga_A'},
                 {'sed': 'B', 'alimentador': 'LL202', 'kw': 100.0, 'variacion': 'Carga_B'}]
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: aplicadas)
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: en_curso)

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        if nombres and not aplicar:
            eventos.append(f'digsilent {feeders[0]}')
        if aplicar:
            if feeders[0] == 'NA102':
                confirmado.set()
            return {'alimentadores': []}
        tabla = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': 1000.0} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None, 'tabla': tabla}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)

    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['NA102', 'LL202'])
    assert 'digsilent NA102' in eventos and eventos.index('digsilent NA102') < eventos.index('oraculo LL202'), eventos


def test_087_rf59_el_oraculo_avisa_cada_alimentador_y_toma_el_candado():
    """087:RF-59 — `seleccion_por_alimentador` entrega cada uno a `listo` en cuanto lo elige, con el candado tomado."""
    import threading

    import inspect

    assert 'listo' in inspect.signature(oo.seleccion_por_alimentador).parameters, 'el oráculo no avisa por alimentador'
    candado = threading.Lock()
    vistos = []
    ora, alims, p = _alimentador_y_oraculo_para_rf59()
    out = oo.seleccion_por_alimentador(ora, alims, p, listo=lambda f, e: vistos.append((f, e is not None, candado.locked())),
                                       candado=candado, evaluaciones_bayes=0)
    assert [f for f, _e, _l in vistos] == [a.nombre for a in alims if ora.activas(len(ora.nuevas), a.nombre)]
    assert all(not locked for _f, _e, locked in vistos)          # se avisa ya soltado: quien confirma puede usarlo
    assert set(out) == {f for f, e, _l in vistos if e}


def _alimentador_y_oraculo_para_rf59():
    """El oráculo de dos cargas y su alimentador de `test_optimizacion_oraculo`."""
    return _dos_cargas(), [_alimentador()], _p()


def test_098_rf45_el_escalon_resuelto_por_la_obra_ya_aplicada_lo_dice_asi(monkeypatch):
    """098:RF-45 — Pisco (2026-11-25): con la obra ya aplicada que cumple, el escalón de bancos decía «DIgSILENT midió 1 y
    cumplen 0; cumple: candidata por coste». Ahora dice que ninguna del escalón cumple y que la aplicada sí."""
    sel = _seleccion(1)
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        if aplicar:
            return {'alimentadores': []}
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        tabla = [{'nombre': n, 'maxima': False, 'factible': False} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': tabla,
                                   'vieja': {'nombre': 'obra aplicada: terna', 'factible': True, 'costo_anual': 500.0}}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    bancos = next(t for t in ctx.textos if 'escalón bancos' in t)
    assert 'la obra ya aplicada sí' in bancos and 'candidata por coste' not in bancos, bancos


def test_098_rf46_la_nueva_mas_barata_gana_a_la_obra_ya_aplicada(monkeypatch):
    """098:RF-46 con 098:RF-36 — Pisco (2026-11-25), AL209: con la obra ya aplicada que cumple (500 al año), cada escalón
    salía con el costo de ella y ganaba el de bancos, que no trae obra: «se conserva… sin ella ninguna alternativa
    cumple», aunque la terna medida (300) cumplía y costaba menos. Ahora gana la terna y es la que se propone sustituir."""
    def var(nombre, clase):
        return Variante(nombre, (clase,), [{'clase': clase}], {clase: 1.0})

    orden = [var('b0', 'bancos'), var('t0', 'terna')]
    tabla = [{'nombre': 'b0', 'cumple': False, 'costo_anual': 100.0, 'v_min': 0.9},
             {'nombre': 't0', 'cumple': True, 'costo_anual': 300.0, 'v_min': 0.97}]
    sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                    'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
    vieja = {'nombre': 'obra aplicada: terna y regulador', 'variaciones': ['Obra_terna_F1'], 'obras': []}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)
    monkeypatch.setattr(services, '_obras_a_comparar', lambda *a, **k: {'F1': vieja})
    propuestas = []
    monkeypatch.setattr(services, '_sustituir', lambda ws, ctx, project, f, v, fila, aplicar, anio: (
        propuestas.append(fila.get('elegida')) or {'ok': True, 'hecha': None}))

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        filas = [{'nombre': n, 'maxima': n == 't0', 'fraccion': 1.0 if n == 't0' else None, 'factible': n == 't0',
                  'costo_anual': 300.0 if n == 't0' else 100.0} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': 't0' if 't0' in nombres else None,
                                   'tabla': filas, 'vieja': {'nombre': vieja['nombre'], 'factible': True,
                                                             'costo_anual': 500.0}}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    eleccion = next(t for t in ctx.textos if 'se elige la más barata' in t)
    assert 't0' in eleccion and '300' in eleccion, eleccion
    assert propuestas == ['t0'], propuestas


def test_087_rf74_el_oraculo_recibe_la_obra_que_la_escalera_aparta(monkeypatch):
    """087:RF-74 — Pisco (2026-12-03, PA217): la escalera medía sin la obra de la corrida anterior (098:RF-36) y el
    oráculo se leía con ella: 9 de 9 variantes en desacuerdo. La lectura del oráculo aparta las mismas obras, con su
    operación, y solo las de los alimentadores que se miden."""
    vieja = {'nombre': 'obra aplicada: terna', 'variaciones': ['Obra_terna_F1', 'Obra_terna_F1_2'],
             'operacion': [{'clase': 'maniobra', 'tramo': 'L7'}], 'obras': []}
    otra = {'nombre': 'obra aplicada: sección', 'variaciones': ['Obra_seccion_F9'], 'obras': []}
    recibido = {}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_obras_a_comparar', lambda *a, **k: {'F1': vieja})
    monkeypatch.setattr(services, '_seleccion_por_oraculo',
                        lambda *a, **k: recibido.update(k) or {})
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: {'alimentadores': []})
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert recibido.get('comparar') == {'F1': vieja}

    planes = []
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    monkeypatch.setattr(services, '_guion_pf', lambda ws, ctx, guion, plan, **k: (planes.append(plan) or (1, {}, None)))
    comun = {'p': _p(), 'perfil': {}, 'lectura': {}, 'anio_casos': 2026}
    with pytest.raises(services._SinOraculo):
        services._preparar_oraculo(object(), _Ctx(), 'P', ['F1'], [], comun, {'F1': vieja, 'F9': otra})
    assert planes[-1]['apartar_obras'] == ['Obra_terna_F1', 'Obra_terna_F1_2']
    assert planes[-1]['operacion_apartadas'] == vieja['operacion']
    with pytest.raises(services._SinOraculo):
        services._preparar_oraculo(object(), _Ctx(), 'P', ['F1'], [], comun)
    assert 'apartar_obras' not in planes[-1]


def test_098_rf52_lo_medido_se_reutiliza_tras_reiniciar_la_web(tmp_path):
    """098:RF-52 — Pisco (2026-11-25): tras reiniciar la web, DIgSILENT volvió a medir en AL209 lo que ya había medido
    con la misma red (8 minutos), porque lo medido solo vivía en la memoria del trabajo. Ahora queda en el espacio."""
    import types

    ws = types.SimpleNamespace(root=tmp_path)
    plan = {'project': 'P', 'anio_casos': 2026, 'feeders': ['F1'], 'estado_con_proyecto': {'Carga_A': 1},
            'huella_red': 'abc', 'sorteos': 200, 'parametros': {}, 'valle': None,
            'variantes': [{'nombre': 'terna', 'obras': [{'clase': 'terna'}]}]}
    ev = {'variantes': [{'nombre': 'terna', 'maxima': True, 'fraccion': 1.0, 'perdidas_kw': 10.0, 'sorteos_medidos': 200,
                         'u_cargas': {'B1': 0.97}}]}
    assert hasattr(services, '_memo_de_medidas'), 'lo medido no se guarda en el espacio: se pierde al reiniciar'
    memo = services._memo_de_medidas(ws)
    services._guardar_medidas(plan, ev, memo)
    otra_web = services._memo_de_medidas(ws)                       # otro trabajo, tras reiniciar
    ya, nuevas = services._medidas_ya_hechas(_Ctx(), 'F1', plan, otra_web)
    assert list(ya) == ['terna'] and nuevas == []
    # Con otra red no vale.
    ya, nuevas = services._medidas_ya_hechas(_Ctx(), 'F1', {**plan, 'huella_red': 'otra'}, otra_web)
    assert ya == {} and len(nuevas) == 1


def test_087_rf60_digsilent_confirma_cada_alimentador_con_las_cargas_de_todos(monkeypatch):
    """087:RF-60 — Pisco (2026-11-25): cada alimentador se confirmaba con las cargas nuevas de los demás apartadas y la
    confirmación conjunta no cumplía (una SET compartida); hubo que rehacer obras por rondas. Ahora DIgSILENT mide cada
    uno con las de todos activas, como el oráculo."""
    aplicadas = [{'sed': 'A', 'alimentador': 'F1', 'kw': 100.0, 'variacion': 'Carga_A'},
                 {'sed': 'B', 'alimentador': 'F2', 'kw': 100.0, 'variacion': 'Carga_B'}]
    sel = _seleccion(1)
    sel['alimentadores']['F2'] = sel['alimentadores']['F1']
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: aplicadas)
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)
    activas = {}

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, cargas_activas=None, **k):
        activas.setdefault(feeders[0], set()).update(cargas_activas or [])
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        tabla = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': 1000.0} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None, 'tabla': tabla}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1', 'F2'])
    assert activas == {'F1': {'Carga_A', 'Carga_B'}, 'F2': {'Carga_A', 'Carga_B'}}, activas
    # Rehecho solo F1, la carga de F2 también va.
    activas.clear()
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert activas == {'F1': {'Carga_A', 'Carga_B'}}, activas


def test_087_rf60_el_oraculo_mide_cada_alimentador_con_las_cargas_de_todos():
    """087:RF-60 — el oráculo inyectaba en el flujo de un alimentador solo sus cargas nuevas; la de otro alimentador que
    comparte la red no bajaba su tensión. Ahora el flujo lleva todas; lo que se le exige sigue siendo de sus cargas."""
    from test_optimizacion_oraculo import _grafo, _id, TIPOS

    nuevas = [{'variacion': 'Carga_G', 'nodo': _id('B', 'ElmTerm'), 'p_mw': 1.0, 'q_mvar': 0.2, 'alimentador': 'F1',
               'barra': 'B'},
              {'variacion': 'Carga_H', 'nodo': _id('A', 'ElmTerm'), 'p_mw': 0.6, 'q_mvar': 0.1, 'alimentador': 'F2',
               'barra': 'A'}]
    ora = oo.Oraculo(_grafo(r=2.5, x=1.875, nueva_mw=1.0), nuevas, tipos=TIPOS)
    de_f1 = ora.medir([], 2, 1.0, 'F1')
    de_todos = ora.medir([], 2, 1.0)
    assert de_f1.u == pytest.approx(de_todos.u), (de_f1.u, de_todos.u)
    assert ora.barras_de(2, 'F1') == ['B']                     # el criterio sigue siendo de sus cargas


def test_042_rf58_se_guardan_las_alternativas_de_todos_los_escalones_con_la_elegida(monkeypatch, tmp_path):
    """042:RF-58 con 098:RF-46 — Pisco (2026-11-25), PA217: el fichero de alternativas guardaba las del último escalón
    medido («terna + regulador, 117 641, la que se aplica») y no la elegida entre todos (la sección, 73 727). El informe
    se arma con ese fichero: ahora lleva las de todos los escalones que cumplen, por costo, con la elegida marcada."""
    def var(nombre, clase):
        return Variante(nombre, (clase,), [{'clase': clase}], {clase: 1.0})

    orden = [var('s0', 'seccion'), var('t0', 'terna')]
    tabla = [{'nombre': 's0', 'cumple': True, 'costo_anual': 70.0, 'v_min': 0.97},
             {'nombre': 't0', 'cumple': True, 'costo_anual': 110.0, 'v_min': 0.97}]
    sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                    'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)
    guardadas = {}
    monkeypatch.setattr(services, '_guardar_alternativas_escalera',
                        lambda ws, project, f, alts: guardadas.__setitem__(f, list(alts)))
    costos = {'s0': 73727.0, 't0': 117641.0}

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        if aplicar:
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': (k.get('solo') or {}).get(feeders[0])}]}
        filas = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': costos[n]} for n in nombres]
        alts = [{'numero': 1, 'nombre': n, 'costo_anual': costos[n], 'elegida': True} for n in nombres]
        if alts:   # como obras_escalera: cada escalón guarda las suyas (la última pisaba a las anteriores)
            services._guardar_alternativas_escalera(ws, project, feeders[0], alts)
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None, 'tabla': filas,
                                   'alternativas': alts}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    import types

    services.escalera_por_alimentador(types.SimpleNamespace(out_dir=tmp_path), _Ctx(), 'P', ['F1'])
    alts = guardadas['F1']
    assert [a['nombre'] for a in alts] == ['s0', 't0'], alts
    assert [a['elegida'] for a in alts] == [True, False] and [a['numero'] for a in alts] == [1, 2]


def test_087_rf61_la_obra_que_falta_se_reaplica_y_la_aprobada_nunca_se_retira(monkeypatch):
    """087:RF-61 — Pisco (2026-11-25): AL209 quedó sin obra en el proyecto (una ronda la apartó para rehacerla y se
    canceló) y la confirmación conjunta medía sin ella, ronda tras ronda con los mismos números. Ahora la conjunta dice
    qué obra falta, se vuelve a aplicar la elegida sin evaluar de nuevo, y ninguna ronda aparta ni sustituye la aprobada."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(3), 'v0')
    respuestas = iter([{'cumple': False, 'faltan_obras': {'F1': ['la elegida «v0»']},
                        'por_alimentador': {'F1': ['su obra no está activa']}}, {'cumple': True}])
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: next(respuestas))
    vistas = []
    original = services.obras_escalera

    def escalera(ws, ctx, project, feeders, **k):
        vistas.append(k)
        return original(ws, ctx, project, feeders, **k)
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    reaplicadas = [k for k in vistas if k.get('aplicar') and k.get('solo') == {'F1': 'v0'}]
    assert len(reaplicadas) == 2, vistas                       # la de la escalera y la que se vuelve a aplicar
    assert not any(k.get('apartar_obras') or k.get('sustituir') for k in vistas)
    assert any('se vuelve a aplicar «v0»' in t and 'no estaba activa' in t for t in ctx.textos), ctx.textos
    assert r['conjunto'] == {'cumple': True}


def test_087_rf61_una_ronda_con_la_misma_respuesta_no_se_repite(monkeypatch):
    """087:RF-61 — la misma respuesta de la conjunta que la ronda anterior no se arregla repitiendo: se para y se dice."""
    _con_seleccion(monkeypatch, _seleccion(3), 'v0')
    igual = {'cumple': False, 'por_alimentador': {'F1': ['la carga nueva en B queda a 0.948 p.u.']}}
    contadas = []
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: contadas.append(1) or dict(igual))
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert len(contadas) == 2, contadas                        # la primera y la de la ronda 1; la 2 no se hace
    assert any('la ronda dio lo mismo que la anterior; no se repite' in t for t in ctx.textos), ctx.textos


def test_087_rf61_lo_que_falta_en_con_proyecto_segun_la_lectura():
    """087:RF-61 — sin ninguna obra activa del alimentador que se resolvió con obra, o con una aplicada inactiva."""
    import types

    ws = types.SimpleNamespace(obras_aplicadas=[{'variacion': 'Obra_seccion_F2', 'origen': 'escalera'},
                                                {'variacion': 'Obra_terna_F3', 'origen': 'operador'}])
    faltan = services._obras_que_faltan(ws, ['F1', 'F2', 'F3'], ['Obra_terna_F3', 'Carga_X'], {'F1': 'terna'})
    assert faltan == {'F1': ['la elegida «terna»'], 'F2': ['Obra_seccion_F2']}, faltan
    assert services._obras_que_faltan(ws, ['F1'], None, {'F1': 'terna'}) == {}   # sin lectura no se supone


def test_solo_las_cumplidoras_y_una_tanda_de_cercanas():
    """087:RF-39 — de 9 variantes, 2 cumplidoras en el oráculo y una tanda de 3 cercanas: las otras 4 no se miden."""
    assert [v.nombre for v in oo.a_confirmar(_seleccion(9, buenas=2)['alimentadores']['F1'], 3)] == ['v0', 'v1', 'v2', 'v3', 'v4']
    assert [v.nombre for v in oo.a_confirmar(_seleccion(9, buenas=0)['alimentadores']['F1'], 3)] == ['v0', 'v1', 'v2']


def test_si_no_cumplen_va_a_la_obra_integral_sin_medir_las_demas(monkeypatch):
    """087:RF-40 — ninguna de las de RF-39 cumple: no se insiste con las otras, el alimentador va a la obra integral."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(9, buenas=2), 'v8')
    ctx = _Ctx()
    r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    medidas = [x['variantes'] for x in llamadas if not x['aplicar']]
    # Después, sin lista del oráculo, el paso a 22,9 kV (087:RF-41) y transferir o trasladar (087:RF-31).
    assert medidas[:2] == [['v0', 'v1', 'v2'], ['v3', 'v4']] and not any(medidas[2:])  # 098:RF-45: cada escalón después
    assert not r['por_alimentador']['F1']['cumple'] and not any(x['aplicar'] for x in llamadas)
    assert not any('no se prueban' in t for t in ctx.textos)   # 098:RF-45: ya no se salta a la obra integral


def test_lo_predicho_y_lo_medido_quedan_y_manda_digsilent(monkeypatch):
    """087:RF-6 — el oráculo daba por buenas todas; DIgSILENT rechaza y no se elige ninguna."""
    _con_seleccion(monkeypatch, _seleccion(4), 'ninguna')
    r = services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    f1 = r['por_alimentador']['F1']
    assert not f1['cumple'] and len(f1['oraculo']['comparacion']) == 4
    fila = f1['oraculo']['comparacion'][0]
    assert fila['oraculo_cumple'] is True and fila['digsilent_maxima'] is False
    assert f1['oraculo']['perdidas_energia'] and f1['oraculo']['pareto'] is not None and f1['oraculo']['bayesiana']


def test_sin_oraculo_mide_digsilent_como_siempre(monkeypatch):
    """087:RF-4 — si el oráculo falla no se queda sin obras: se dice el motivo y mide DIgSILENT."""
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('sin grafo')))
    ctx = _Ctx()
    assert services._seleccion_por_oraculo(object(), ctx, 'P', ['F1'], _aplicadas(), {}, {}) == {}
    assert any('El oráculo no puede' in t and 'sin grafo' in t for t in ctx.textos)
    llamadas = _con_seleccion(monkeypatch, {}, 'x')
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert llamadas[0]['variantes'] == []


def test_la_cancelacion_no_se_toma_por_un_fallo_del_oraculo(monkeypatch):
    """087:RF-4 — cancelar el trabajo no cae a medir en DIgSILENT."""
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: (_ for _ in ()).throw(JobCancelled()))
    with pytest.raises(JobCancelled):
        services._seleccion_por_oraculo(object(), _Ctx(), 'P', ['F1'], _aplicadas(), {}, {})


def test_el_oraculo_recibe_los_tramos_sobrecargados():
    """087:RF-5 — el constructor del oráculo pasa a las variantes el mismo dato que la escalera."""
    import inspect

    fuente = inspect.getsource(services._preparar_oraculo)
    assert "sobrecargados=d.get('sobrecargados')" in fuente and "'cargabilidad_max_pct'" in fuente


def test_087_rf58_la_seleccion_dice_su_avance_y_se_puede_cancelar(monkeypatch):
    """087:RF-58 — el 2026-11-25 un sistema de 17 alimentadores pasó más de 40 minutos en la selección sin una línea en el
    Registro y sin atender la cancelación: cada alimentador dice que empieza y cómo acaba, y los bloques de la búsqueda
    también; el aviso puede cortar el trabajo."""
    assert hasattr(oo, 'BLOQUE_PROGRESO'), 'la selección no da su avance'
    monkeypatch.setattr(oo, 'BLOQUE_PROGRESO', 1)
    lineas: list[str] = []
    e = oo.seleccion_por_alimentador(_dos_cargas(), [_alimentador(_espacio())], _p(), evaluaciones_bayes=5,
                                     progreso=lineas.append)['F1']
    assert e is not None and lineas[0].startswith('F1: selección de obras con el oráculo (1 de 1'), lineas
    assert any('búsqueda bayesiana' in x for x in lineas) and lineas[-1].startswith('F1: ') and ' s).' in lineas[-1], lineas

    class Cancelado(Exception):
        pass

    def cortar(texto: str) -> None:
        if 'búsqueda bayesiana' in texto:
            raise Cancelado
    with pytest.raises(Cancelado):
        oo.seleccion_por_alimentador(_dos_cargas(), [_alimentador(_espacio())], _p(), evaluaciones_bayes=5, progreso=cortar)


def test_el_que_ya_cumple_no_gasta_busqueda():
    """087:RF-10, 087:RF-11 — sin bayesiana ni frente para quien ya cumple; con ellas, para quien no."""
    ora = oo.Oraculo(_grafo(r=0.1, x=0.1), [{**NUEVA, 'alimentador': 'F1', 'barra': 'B'}], tipos=TIPOS)
    e = oo.seleccion_por_alimentador(ora, [_alimentador(_espacio())], _p(), evaluaciones_bayes=5)['F1']
    assert e['ya_cumple'] and e['bayesiana'] is None and e['pareto'] is None
    malo = _dos_cargas()
    e = oo.seleccion_por_alimentador(malo, [_alimentador(_espacio())], _p(), evaluaciones_bayes=5)['F1']
    assert not e['ya_cumple'] and e['bayesiana']['evaluaciones'] > 0 and e['pareto'] is not None
    assert [v.nombre for v in e['orden']] and e['elegida'] == e['orden'][0].nombre


def test_las_perdidas_de_energia_con_la_cadena_de_markov():
    """087:RF-13 — la media por probabilidad estacionaria de las pérdidas de cada nivel, por 8 760 h."""
    ora = _dos_cargas()
    markov = {'estacionaria': [0.25, 0.75], 'sorteos': [{'nivel': 0, 'factores': {'F1': 0.5}}, {'nivel': 1, 'factores': {'F1': 1.0}}]}
    r = oo.perdidas_de_energia_markov(ora, [], 2, markov, 'F1')
    esperado = 0.25 * ora.medir([], 2, 0.5, 'F1').perdidas_kw + 0.75 * ora.medir([], 2, 1.0, 'F1').perdidas_kw
    assert r['perdidas_medias_kw'] == pytest.approx(esperado, abs=1e-3) and r['energia_kwh_anio'] == pytest.approx(esperado * 8760.0, rel=1e-3)
    assert oo.perdidas_de_energia_markov(ora, [], 2, {'estacionaria': [], 'sorteos': []}) is None


def test_las_tandas_no_pierden_ninguna_variante():
    """087:RF-3 — todas las variantes, en su orden, de n en n."""
    orden = [_v(str(i)) for i in range(7)]
    assert [len(t) for t in oo.tandas(orden, 3)] == [3, 3, 1]
    assert [v for t in oo.tandas(orden, 3) for v in t] == orden


def test_la_base_de_sin_proyecto_se_mide_una_vez(tmp_path):
    """087:RF-28 — guardada y leída; si no son los mismos sorteos o no hay fichero, se vuelve a medir."""
    guion = cargar_herramienta('obras_pf.py', 'obras_rf28', tools_en_path=True)
    ruta = str(tmp_path / 'base.json')
    assert guion.base_guardada(ruta, 2, 0) is None and guion.base_guardada(None, 2, 0) is None
    medida = {'converge': True, 'u': {'B': 0.97}, 'carga': {'L': 40.0}, 'perdidas_kw': 1.5}
    guion.guardar_base(ruta, [medida, medida], [])
    assert guion.base_guardada(ruta, 2, 0) == ([medida, medida], [])
    assert guion.base_guardada(ruta, 1, 0) is None and guion.base_guardada(ruta, 2, 1) is None
    assert guion.base_guardada(ruta, 3, 0) == ([medida, medida], [])        # 042:RF-87: la primera etapa vale
    guion.guardar_base(None, [], [])


def test_cada_combinacion_con_su_fichero_base():
    """087:RF-28 — otras cargas apartadas son otra base; sin carpeta del trabajo no se guarda nada."""
    from pathlib import Path

    uno = services._fichero_base({'dir_base': 'x'}, {'feeders': ['F1'], 'apartar_variaciones': ['a']})
    dos = services._fichero_base({'dir_base': 'x'}, {'feeders': ['F1'], 'apartar_variaciones': ['b']})
    assert uno != dos and Path(uno['base_sin_fichero']).parent == Path('x')
    assert services._fichero_base(None, {}) == {}


def test_el_margen_de_demanda_por_biseccion():
    """087:RF-29 — sin holgura, 0; con ella, justo antes de incumplir; con la obra, más que sin ella."""
    malo = _dos_cargas()
    assert oo.margen_de_demanda(malo, [], 2, _p(), 'F1') == 0.0
    ora = oo.Oraculo(_grafo(r=1.2, x=0.9), [{**NUEVA, 'alimentador': 'F1', 'barra': 'B'}], tipos=TIPOS)
    p = _p()
    m = oo.margen_de_demanda(ora, [], 1, p, 'F1')
    assert m > 0
    medida = ora.medir([], 1, 1.0 + m, 'F1')
    assert all(p.tension_min_pu <= u for u in medida.u.values())
    terna = [{'clase': 'terna', 'tramos': ['T1', 'T2']}]
    assert oo.margen_de_demanda(ora, terna, 1, p, 'F1') > m


def test_el_perfil_puede_apagar_el_oraculo_para_comparar(monkeypatch):
    """087:RF-30 — con ``escalera.usar_oraculo`` falso se mide todo en DIgSILENT, y se dice el método."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(4), 'x')
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: {'escalera': {'usar_oraculo': False}})
    r = services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert llamadas[0]['variantes'] == [] and r['metodo'] == 'escalera'


def test_lo_medido_se_guarda_sin_nombres(monkeypatch, tmp_path):
    """087:RF-17 — el conjunto del modelo lleva números y el resultado de DIgSILENT; ningún nombre de variante."""
    from convertersmartgrid.dominio import modelo_obras as mo

    _con_seleccion(monkeypatch, _seleccion(4), 'v1')
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    filas = mo.leer(tmp_path / 'variantes_medidas.jsonl')
    assert len(filas) == 3 and sum(f['cumple'] for f in filas) == 1
    # 087:RF-62, RF-64: la etiqueta, si fue la elegida y los motivos en clases; ningún nombre. 082:RF-112: y lo que midió
    # DIgSILENT (solo números), la versión del oráculo y la fecha.
    assert all(set(f) == {'sistema', 'grupo', 'rasgos', 'cumple', 'etiqueta', 'elegida', 'motivo_oraculo', 'motivo_digsilent',
                          'digsilent', 'version_oraculo', 'fecha'}
               and set(f['rasgos']) == set(mo.RASGOS) and set(f['digsilent']) <= set(mo.MEDIDO_DE_DIGSILENT)
               for f in filas)
    assert 'v1' not in (tmp_path / 'variantes_medidas.jsonl').read_text(encoding='utf-8')


def test_lo_medido_queda_guardado_aunque_el_trabajo_caiga_despues(monkeypatch, tmp_path):
    """087:RF-75 — cada tanda se escribe al medirse: el 06-12 Nasca cayó en el alimentador 12 de 14 (MemoryError) y, como
    las variantes se escribían al final del trabajo, se perdió lo medido en los 12. Aquí cae en la segunda tanda: la
    primera, ya medida, tiene que estar en disco."""
    from convertersmartgrid.dominio import modelo_obras as mo

    llamadas = _con_seleccion(monkeypatch, _seleccion(7), 'v4')      # la primera tanda (v0 a v2) no cumple
    medir = services.obras_escalera

    def cae_en_la_segunda_tanda(ws, ctx, project, feeders, **k):
        if 'v3' in [v.nombre for v in (k.get('variantes_de') or {}).get(feeders[0], [])]:
            raise MemoryError
        return medir(ws, ctx, project, feeders, **k)
    monkeypatch.setattr(services, 'obras_escalera', cae_en_la_segunda_tanda)
    with pytest.raises(MemoryError):
        services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert [x['variantes'] for x in llamadas] == [['v0', 'v1', 'v2']]
    assert len(mo.leer(tmp_path / 'variantes_medidas.jsonl')) == 3


def _por_escalon(monkeypatch, tmp_path, filas_de):
    """La escalera por escalones con un ``obras_escalera`` que responde según el escalón pedido y apunta lo aplicado."""
    from convertersmartgrid.aplicacion import escalera_optima as eo

    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: {})
    guardadas, aplicadas = {}, []
    monkeypatch.setattr(services, '_guardar_alternativas_escalera',
                        lambda ws, project, f, alts: guardadas.__setitem__(f, list(alts)))

    def escalera(ws, ctx, project, feeders, *, aplicar=False, escalones=None, solo=None, **k):
        if aplicar:
            aplicadas.append((solo or {}).get(feeders[0]))
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': (solo or {}).get(feeders[0])}]}
        fila = filas_de(eo.ESCALONES[max(escalones[0], 0)] if escalones else None)
        return {'alimentadores': [{'alimentador': feeders[0], **fila}] if fila else []}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    import types

    services.escalera_por_alimentador(types.SimpleNamespace(out_dir=tmp_path), _Ctx(), 'P', ['F1'])
    return guardadas, aplicadas


def _fila_de(nombre, costo, llega):
    return {'elegida': nombre,
            'tabla': [{'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': costo}],
            'alternativas': [{'numero': 1, 'nombre': nombre, 'costo_anual': costo, 'elegida': True,
                              'definitiva': llega, 'aguanta_anios': 4 if llega else 0}]}


def test_042_rf125_entre_escalones_gana_la_que_llega_al_periodo_de_corto_plazo(monkeypatch, tmp_path):
    """042:RF-125 — LL202 (2026-11-30): entre escalones ganaba el regulador (3 724 al año, no aguanta ningún año del
    periodo) a la sección de 29 tramos (113 374 al año, aguanta los 4), al revés que la regla de cada escalón (098:RF-37)."""
    def filas(escalon):
        if escalon == 'seccion':
            return _fila_de('seccion 29 tramos', 113374.0, True)
        if escalon == 'nivel':
            return _fila_de('regulador 100 A', 3724.0, False)
        return {}

    guardadas, aplicadas = _por_escalon(monkeypatch, tmp_path, filas)
    assert aplicadas == ['seccion 29 tramos'], aplicadas
    marcada = [a['nombre'] for a in guardadas['F1'] if a['elegida']]
    assert marcada == ['seccion 29 tramos'], guardadas['F1']


def test_042_rf125_si_ninguna_llega_gana_la_mas_barata(monkeypatch, tmp_path):
    """042:RF-125 — sin ninguna que llegue al periodo, la más barata (098:RF-46), como antes."""
    def filas(escalon):
        if escalon == 'seccion':
            return _fila_de('seccion', 113374.0, False)
        if escalon == 'nivel':
            return _fila_de('regulador', 3724.0, False)
        return {}

    guardadas, aplicadas = _por_escalon(monkeypatch, tmp_path, filas)
    assert aplicadas == ['regulador'], aplicadas


def test_042_rf124_al_aplicar_se_usa_la_variante_medida_y_no_otra():
    """042:RF-124 — LL202 (2026-11-30): al aplicar «regulador 100 A en SEC_1091_316218» las variantes se generaron de
    nuevo sin ella, el filtro volvió a todas y se aplicó una sección de 30 tramos que nadie había elegido."""
    assert hasattr(services, 'solo_la_elegida'), 'al aplicar, el filtro vuelve a todas las variantes'
    medida = _v('regulador')
    memo = {}
    services.recordar_la_elegida(memo, 'F1', medida)
    otras = [_v('seccion 30'), _v('seccion 29')]
    assert services.solo_la_elegida(otras, 'F1', 'regulador', memo) == [medida]
    assert services.solo_la_elegida(otras + [_v('regulador')], 'F1', 'regulador', None)[0].nombre == 'regulador'
    with pytest.raises(services.UserError, match='no se aplica otra'):
        services.solo_la_elegida(otras, 'F1', 'regulador', {})


def test_087_rf95_la_escalera_deja_la_terna_si_solo_falla_por_sobretension(monkeypatch):
    """087:RF-95 — Nasca (2026-12-09), NA205: doce tandas de terna y sección, todas en el 10-20 % de los sorteos por las
    cargas nuevas a 1,05-1,12 p.u. con factor negativo. Tras la primera tanda así, ninguna más de conductor."""
    from convertersmartgrid.dominio import reglas_conversor as rc
    assert rc.regla('escalon_que_no_corrige_la_causa').cita == '087:RF-95'

    def var(n):
        return Variante(n, ('terna',), [{'clase': 'terna'}], {'terna': 1.0})

    orden = [var(f't{i}') for i in range(7)]
    tabla = [{'nombre': v.nombre, 'cumple': True, 'costo_anual': 1000.0 + i, 'v_min': 0.97} for i, v in enumerate(orden)]
    sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                    'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)
    medidas, escalones = [], []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, escalones=None, **k):
        if aplicar:
            return {'alimentadores': []}
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        medidas.append(nombres)
        escalones_llamados.append(escalones)
        filas = [{'nombre': n, 'maxima': True, 'fraccion': 0.2, 'factible': False, 'escalones': ('terna',),
                  'sorteos_fallidos': [{'instante': 't', 'factores': {'F1': -0.11},
                                        'motivos': ['la carga nueva en NODE_T queda a 1.0857 p.u.']}]} for n in nombres]
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': filas}]}

    escalones_llamados = escalones
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert [m for m in medidas if m] == [['t0', 't1', 't2']], medidas
    assert any('sobretensión' in t and 'no se miden más tandas de conductor' in t for t in ctx.textos), ctx.textos
    # La transferencia, el nivel y el regulador se evalúan después.
    from convertersmartgrid.aplicacion import escalera_optima as eo
    assert any(e and e[0] >= eo.ESCALON_TRANSFERENCIA for e in escalones_llamados), escalones_llamados

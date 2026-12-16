"""087:RF-1 a RF-6, RF-10 a RF-13, RF-28 — el oráculo en la escalera por alimentador, por tandas."""
from __future__ import annotations

import contextlib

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


@contextlib.contextmanager
def _camino_nuevo():
    """042:RF-192: el camino del proyecto nuevo (convertido desde cero), como lo fija ``con_proyecto_optimizar`` con
    ``flujo_nuevo``; al salir, el del existente, que es el de por defecto."""
    marca = services.FLUJO_NUEVO.set(True)
    try:
        yield
    finally:
        services.FLUJO_NUEVO.reset(marca)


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


def test_098_rf64_la_escalera_se_cierra_con_tres_alternativas_medidas(monkeypatch):
    """098:RF-64 — Ica (2026-12-13), usuario: «si buscara las tres alternativas, una ya solucionada ya debería terminar».
    Con tres bancos medidos que cumplen, DIgSILENT no pasa a la sección, la terna, la transferencia ni el regulador; con
    una sola, la escalera sigue."""
    def preparar(cumplen):
        orden = [_v('b0'), _v('b1'), _v('b2')]
        tabla = [{'nombre': v.nombre, 'cumple': True, 'costo_anual': 1000.0 + i, 'v_min': 0.97} for i, v in enumerate(orden)]
        sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                        'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
        escalones = []
        monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
        monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
        monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)

        def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
            if aplicar:
                return {'alimentadores': []}
            escalones.append(k.get('escalones'))
            nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
            tabla_m = [{'nombre': n, 'maxima': n in cumplen, 'fraccion': 1.0, 'factible': n in cumplen,
                        'costo_anual': 1000.0} for n in nombres]
            buenas = [n for n in nombres if n in cumplen]
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': buenas[0] if buenas else None,
                                       'tabla': tabla_m}]}
        monkeypatch.setattr(services, 'obras_escalera', escalera)
        return escalones

    escalones = preparar({'b0', 'b1', 'b2'})
    ctx = _Ctx()
    r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert r['por_alimentador']['F1']['cumple']
    assert escalones == [(-1, 0)], escalones
    assert any('la escalera se cierra sin medir los escalones siguientes' in t for t in ctx.textos), ctx.textos
    # Con una sola que cumple, los escalones siguientes sí se evalúan (098:RF-46).
    escalones = preparar({'b0'})
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert len(escalones) > 1, escalones


def test_098_rf65_una_confirmada_y_las_demas_del_oraculo_cierran_el_alimentador():
    """098:RF-65 — usuario (2026-12-13): «una vez dada la solución con la primera alternativa, las demás también ya
    debería darlas; ese alimentador se cierra y continúa el siguiente». Con una confirmada en DIgSILENT y dos buenas del
    oráculo más caras, se cierra; con una buena sin medir que puede salir más barata, sin ninguna confirmada o con menos
    de tres entre confirmadas y buenas, no."""
    def tabla(*filas):
        return {'tabla': [{'nombre': n, 'cumple': c, 'costo_anual': k} for n, c, k in filas]}

    dos_caras = tabla(('b0', True, 1000.0), ('s0', True, 2000.0), ('t0', True, 3000.0))
    assert services.ALTERNATIVAS_QUE_BASTAN == 3
    assert services._cierra_con_el_oraculo(1, 1000.0, dos_caras, {'b0'})
    # Una buena sin medir que, con el margen de las pérdidas (098:RF-51), puede bajar de la confirmada: se mide.
    casi_igual = tabla(('b0', True, 1000.0), ('s0', True, 1050.0), ('t0', True, 3000.0))
    assert not services._cierra_con_el_oraculo(1, 1000.0, casi_igual, {'b0'})
    assert not services._cierra_con_el_oraculo(1, 1000.0, tabla(('s0', True, 500.0), ('t0', True, 3000.0)), {'b0'})
    # Sin ninguna confirmada, el oráculo solo no cierra nada.
    assert not services._cierra_con_el_oraculo(0, None, dos_caras, set())
    assert not services._cierra_con_el_oraculo(0, 1000.0, dos_caras, set())
    # Una confirmada y una sola buena del oráculo: dos, menos de tres.
    una = tabla(('b0', True, 1000.0), ('s0', True, 2000.0), ('t0', False, 3000.0))
    assert not services._cierra_con_el_oraculo(1, 1000.0, una, {'b0'})
    # Las buenas ya medidas no cuentan como del oráculo, ni las que no tienen costo.
    assert not services._cierra_con_el_oraculo(1, 1000.0, dos_caras, {'b0', 's0'})
    sin_costo = tabla(('b0', True, 1000.0), ('s0', True, 2000.0), ('t0', True, None))
    assert not services._cierra_con_el_oraculo(1, 1000.0, sin_costo, {'b0'})
    # Sin costo de la confirmada, o sin oráculo, no se sabe si alguna es más barata.
    assert not services._cierra_con_el_oraculo(1, float('inf'), dos_caras, {'b0'})
    assert not services._cierra_con_el_oraculo(1, 1000.0, None, {'b0'})


def test_098_rf65_la_escalera_no_mide_mas_escalones_con_una_confirmada_y_dos_del_oraculo(monkeypatch):
    """098:RF-65 — Ica (2026-12-13): IN113 ya tenía su terna confirmada y DIgSILENT seguía con los escalones siguientes
    hasta reunir tres medidas. En el camino del proyecto nuevo (042:RF-192), con los bancos confirmados (1000 al año) y
    la sección (2000) y la terna (3000) buenas en el oráculo, la escalera se cierra en el primer escalón; con la sección
    casi al costo de los bancos (1050), aún puede ganar y se mide. Control: en el camino del existente, el mismo
    alimentador no se cierra con una confirmada (098:RF-64 pide tres medidas)."""
    def var(nombre, clase):
        return Variante(nombre, (clase,), [{'clase': clase}], {clase: 1.0})

    def preparar(costo_seccion):
        orden = [var('b0', 'bancos'), var('s0', 'seccion'), var('t0', 'terna')]
        costos = {'b0': 1000.0, 's0': costo_seccion, 't0': 3000.0}
        tabla = [{'nombre': v.nombre, 'cumple': True, 'costo_anual': costos[v.nombre], 'v_min': 0.97} for v in orden]
        sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                        'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
        escalones, medidas = [], []
        monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
        monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
        monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)

        def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
            if aplicar:
                return {'alimentadores': []}
            escalones.append(k.get('escalones'))
            nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
            medidas.extend(nombres)
            tabla_m = [{'nombre': n, 'maxima': True, 'fraccion': 1.0, 'factible': True, 'costo_anual': costos[n]}
                       for n in nombres]
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': nombres[0] if nombres else None,
                                       'tabla': tabla_m}]}
        monkeypatch.setattr(services, 'obras_escalera', escalera)
        return escalones, medidas

    with _camino_nuevo():
        escalones, medidas = preparar(2000.0)
        ctx = _Ctx()
        r = services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
        assert r['por_alimentador']['F1']['cumple']
        assert escalones == [(-1, 0)] and medidas == ['b0'], (escalones, medidas)
        assert any('DIgSILENT confirmó 1 alternativa' in t and 'el oráculo da las demás' in t for t in ctx.textos), ctx.textos
        escalones, medidas = preparar(1050.0)
        services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
        assert medidas[:2] == ['b0', 's0'] and len(escalones) > 1, (escalones, medidas)
    # Control: el camino del existente sigue con los escalones siguientes.
    escalones, medidas = preparar(2000.0)
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert len(escalones) > 1, escalones
    assert not any('el oráculo da las demás' in t for t in ctx.textos), ctx.textos


def test_087_rf102_antecedentes_parecidos_que_fallaron_no_se_repiten():
    """087:RF-102 — lo medido en otros alimentadores con un problema parecido: bastantes fallos y ninguno bueno en un
    escalón bastan para no medirlo; uno bueno, pocos, un problema distinto o el propio alimentador, no."""
    from convertersmartgrid.dominio import modelo_obras as mo

    rasgos = {k: 0.0 for k in mo.RASGOS}
    problema = mo.problema_de({'margen': -0.20}, 1000.0)
    assert problema == {'margen': -0.2, 'kw_nuevas': 1000.0} and mo.problema_de({}, 10.0) is None

    def filas(n, cumple=False, margen=-0.22, kw=900.0, grupo=None, escalon=0):
        # De dos alimentadores de otros sistemas y empresas: el búfer es uno para todos.
        return [mo.fila_medida('S', grupo or f'E{i % 2}/OTRO{i % 2}', rasgos, cumple, escalon=escalon,
                               problema={'margen': margen, 'kw_nuevas': kw}) for i in range(n)]

    assert filas(1)[0]['escalon'] == 0 and filas(1)[0]['problema'] == {'margen': -0.22, 'kw_nuevas': 900.0}
    assert mo.sin_exito_en_similares(filas(5), 0, problema, 'S/F1') == 5
    assert mo.sin_exito_en_similares(filas(4), 0, problema, 'S/F1') is None                    # pocos
    assert mo.sin_exito_en_similares(filas(5) + filas(1, cumple=True), 0, problema, 'S/F1') is None   # uno sirvió
    assert mo.sin_exito_en_similares(filas(5, margen=0.30), 0, problema, 'S/F1') is None        # otro problema
    assert mo.sin_exito_en_similares(filas(5, kw=100.0), 0, problema, 'S/F1') is None           # otras cargas
    assert mo.sin_exito_en_similares(filas(5, grupo='S/F1'), 0, problema, 'S/F1') is None       # el mismo
    assert mo.sin_exito_en_similares(filas(9, grupo='S/F2'), 0, problema, 'S/F1') is None       # uno solo no basta
    assert mo.sin_exito_en_similares(filas(5, escalon=2), 0, problema, 'S/F1') is None          # otro escalón
    viejas = [{k: v for k, v in f.items() if k not in ('escalon', 'problema')} for f in filas(9)]
    assert mo.sin_exito_en_similares(viejas, 0, problema, 'S/F1') is None                      # filas de antes


def test_087_rf102_la_escalera_salta_el_escalon_que_fallo_en_los_parecidos(monkeypatch, tmp_path):
    """087:RF-102 — Ica (2026-12-13), usuario: «el oráculo debe usar los antecedentes… no sirve empezar desde cero».
    Con cinco bancos medidos sin cumplir en otro alimentador con un problema parecido, los bancos no se miden aquí."""
    import json

    from convertersmartgrid.dominio import modelo_obras as mo

    rasgos = {k: 0.0 for k in mo.RASGOS}
    ruta = tmp_path / 'variantes_medidas.jsonl'
    ruta.write_text(''.join(json.dumps(mo.fila_medida('S', f'S/OTRO{i % 2}', rasgos, False, escalon=0,
                                                      problema={'margen': -0.2, 'kw_nuevas': 100.0})) + '\n'
                            for i in range(5)), encoding='utf-8')
    orden = [_v('b0'), Variante('s0', ('seccion',), [{'clase': 'seccion'}], {'seccion': 1.0})]
    tabla = [{'nombre': v.nombre, 'cumple': True, 'costo_anual': 1000.0, 'v_min': 0.97} for v in orden]
    sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                    'perdidas_energia': {}, 'ya_cumple': False, 'margen': -0.2}}, 'tanda': 3}
    medidas = []
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, **k):
        if aplicar:
            return {'alimentadores': []}
        nombres = [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]
        medidas.extend(nombres)
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': []}]}
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert 'b0' not in medidas and 's0' in medidas, medidas
    assert any('con un problema parecido' in t and 'no se mide' in t for t in ctx.textos), ctx.textos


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


def test_091_rf59_la_eleccion_de_la_pasada_anterior_no_se_repite(monkeypatch):
    """091:RF-59 — Ica (2026-12-12): DIgSILENT se cerró a mitad del «Con proyecto» y la vuelta volvió a elegir con el
    oráculo los 13 alimentadores. Con su elección en ``previas``, el alimentador no se elige otra vez y sigue a DIgSILENT."""
    ora, alims, p = _alimentador_y_oraculo_para_rf59()
    nombre = alims[0].nombre
    assert ora.activas(len(ora.nuevas), nombre)

    def no_debe(*a, **k):
        raise AssertionError('se volvió a elegir un alimentador que ya tenía su elección')
    monkeypatch.setattr(oo, '_seleccion_de_un_alimentador', no_debe)
    monkeypatch.setattr(oo, '_cortes_o_ninguno', no_debe)        # sin pendientes no se buscan los cortes del grafo
    previa = {'elegida': 'Obra_terna_X', 'factible': True}
    vistos, lineas = [], []
    out = oo.seleccion_por_alimentador(ora, alims, p, previas={nombre: previa}, evaluaciones_bayes=0,
                                       listo=lambda f, e: vistos.append((f, e)), progreso=lineas.append)
    assert out == {nombre: previa} and vistos == [(nombre, previa)]
    assert any('no se repite' in t for t in lineas), lineas


def test_091_rf59_la_eleccion_se_guarda_con_su_huella_y_caduca(tmp_path, monkeypatch):
    """091:RF-59 — lo elegido queda en el espacio para la vuelta siguiente; pasada la vigencia ya no cuenta, y una obra
    aplicada o una carga distinta cambian la huella, así que esa elección se hace otra vez."""
    from types import SimpleNamespace

    ws = SimpleNamespace(root=tmp_path)
    a = SimpleNamespace(nombre='IN112', obras_previas=(), variantes=[SimpleNamespace(nombre='terna')])
    h = services._huella_de_eleccion('P', 'aj1', a, [SimpleNamespace(nombre='C1')], 7)
    services._guardar_eleccion(ws, 'P|IN112', h, {'elegida': 'terna'})
    g = services._elecciones_guardadas(ws)['P|IN112']
    assert g['huella'] == h and g['eleccion'] == {'elegida': 'terna'}
    con_obra = SimpleNamespace(nombre='IN112', obras_previas=('Obra_banco_IN112',), variantes=a.variantes)
    assert services._huella_de_eleccion('P', 'aj1', con_obra, [SimpleNamespace(nombre='C1')], 7) != h
    assert services._huella_de_eleccion('P', 'aj1', a, [SimpleNamespace(nombre='C2')], 7) != h
    assert services._huella_de_eleccion('P', 'aj2', a, [SimpleNamespace(nombre='C1')], 7) != h
    real = services.time.time
    monkeypatch.setattr(services.time, 'time', lambda: real() + services.VIGENCIA_EVALUACION_S + 60)
    assert services._elecciones_guardadas(ws) == {}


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


def test_087_rf105_en_el_proyecto_nuevo_solo_las_buenas_del_oraculo():
    """087:RF-105 — usuario (2026-12-13): «DIgSILENT debe validar solo con las alternativas que le pasa el oráculo, nada
    más». En el camino del proyecto nuevo (042:RF-192, ``solo_buenas``), de 9 variantes con 2 buenas solo van esas 2, y
    sin ninguna buena, ninguna; sin tabla del oráculo (no juzgó ninguna), las primeras de la tanda. Una «cumple» sin
    costo no es buena: el oráculo tampoco la elige (``elegir_para_k``). Control: sin ``solo_buenas`` (el existente y la
    actualización), las buenas y una tanda de las más cercanas, como antes (087:RF-39)."""
    dos = _seleccion(9, buenas=2)['alimentadores']['F1']
    assert [v.nombre for v in oo.a_confirmar(dos, 3, solo_buenas=True)] == ['v0', 'v1']
    assert oo.a_confirmar(_seleccion(9, buenas=0)['alimentadores']['F1'], 3, solo_buenas=True) == []
    assert [v.nombre for v in oo.a_confirmar(dos, 3)] == ['v0', 'v1', 'v2', 'v3', 'v4']          # control
    orden = [_v(f'v{i}') for i in range(5)]
    assert [v.nombre for v in oo.a_confirmar({'orden': orden}, 3, solo_buenas=True)] == ['v0', 'v1', 'v2']
    assert [v.nombre for v in oo.a_confirmar({'orden': orden, 'tabla': []}, 0, solo_buenas=True)] == ['v0']
    tabla = [{'nombre': 'v3', 'cumple': True, 'costo_anual': 10.0}, {'nombre': 'v1', 'cumple': True, 'costo_anual': None},
             {'nombre': 'v0', 'cumple': False, 'costo_anual': 5.0}]
    # En el orden del oráculo, no en el de la tabla, y sin tope de tanda.
    assert [v.nombre for v in oo.a_confirmar({'orden': orden, 'tabla': tabla}, 1, solo_buenas=True)] == ['v3']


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


def test_087_rf106_el_que_ya_cumple_no_sortea_sus_variantes(monkeypatch):
    """087:RF-106 — PE104 de Chincha (2026-12-13), con su banco repuesto: «ya cumple sin obra» tras 12 167 flujos y 190 s,
    sus 28 variantes con los 200 sorteos cada una. El que ya cumple juzga sus variantes solo con la máxima: el orden sigue
    ahí por si DIgSILENT no lo confirma, sin los sorteos de cada una."""
    ora = oo.Oraculo(_grafo(r=0.1, x=0.1), [{**NUEVA, 'alimentador': 'F1', 'barra': 'B'}], tipos=TIPOS)
    sorteos = [0.8 + 0.01 * i for i in range(40)]
    a = _alimentador(_espacio())
    original = oo.elegir_para_k
    vistos: list[tuple] = []

    def espia(oraculo, alims, k, p, factores=(), **kw):
        vistos.append(tuple(factores))
        return original(oraculo, alims, k, p, factores, **kw)
    monkeypatch.setattr(oo, 'elegir_para_k', espia)
    e = oo.seleccion_por_alimentador(ora, [a], _p(), sorteos, evaluaciones_bayes=5)['F1']
    assert e['ya_cumple'] and [v.nombre for v in e['orden']], e
    assert vistos == [()], 'las variantes de quien ya cumple se juzgan solo con la máxima'
    vistos.clear()
    e = oo.seleccion_por_alimentador(_dos_cargas(), [a], _p(), sorteos, evaluaciones_bayes=0)['F1']
    assert not e['ya_cumple'] and vistos == [tuple(sorteos)], 'quien no cumple sí se sortea'


def test_087_rf107_ninguna_cumple_dice_por_que():
    """087:RF-107 — TM102 de Chincha (2026-12-13): «la más cercana deja 1,013 p.u.» parecía en norma; la troncal quedaba al
    130 % con los 6,9 MW de su carga nueva. El aviso dice lo que deja fuera a la más cercana."""
    a = _alimentador(_espacio())
    e = {'tabla': [{'nombre': 'terna', 'v_min': 1.013, 'motivos': ['SEC_1 al 130 %', 'SEC_2 al 316 %', 'otro']}]}
    texto = oo._sin_eleccion(a, e)
    assert 'deja 1.013 p.u.' in texto and 'no cumple por: SEC_1 al 130 %; SEC_2 al 316 %' in texto, texto
    assert 'otro' not in texto
    assert 'no cumple por' not in oo._sin_eleccion(a, {'tabla': [{'nombre': 'terna', 'v_min': 0.9}]})


def test_087_rf98_ya_cumple_con_las_obras_que_con_proyecto_ya_tiene():
    """087:RF-98 — IN111 (Ica, 2026-12-12): el oráculo leyó «Con proyecto» con dos ternas y una sección de corridas
    anteriores y dijo «ya cumple sin obra»; en «Sin proyecto» DIgSILENT medía 0,869 p.u. Lo que cumple, cumple con ellas,
    y se dice cuáles; sin obras previas, el aviso de siempre. Sin flujo de «Con proyecto» el oráculo no se contrasta, y se
    dice."""
    import dataclasses
    import inspect

    from convertersmartgrid.presentacion.web import services

    ora = oo.Oraculo(_grafo(r=0.1, x=0.1), [{**NUEVA, 'alimentador': 'F1', 'barra': 'B'}], tipos=TIPOS)
    previas = ['Obra_seccion_F1_2', 'Obra_terna_F1']
    lineas: list[str] = []
    a = dataclasses.replace(_alimentador(_espacio()), obras_previas=previas)
    e = oo.seleccion_por_alimentador(ora, [a], _p(), evaluaciones_bayes=0, progreso=lineas.append)['F1']
    assert e['ya_cumple'] and e['obras_previas'] == previas
    assert 'ya cumple sin obra nueva, con las que «Con proyecto» ya tiene: Obra_seccion_F1_2, Obra_terna_F1' in lineas[-1]
    lineas.clear()
    e = oo.seleccion_por_alimentador(ora, [_alimentador(_espacio())], _p(), evaluaciones_bayes=0,
                                     progreso=lineas.append)['F1']
    assert e['obras_previas'] == [] and 'F1: ya cumple sin obra (' in lineas[-1]
    fuente = inspect.getsource(services._preparar_oraculo)
    assert 'obras_previas=previas' in fuente and "_es_obra_de(str(v), f)" in fuente
    assert "datos.get('converge') is False" in fuente and 'El oráculo no se contrasta con DIgSILENT' in fuente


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
    # 087:RF-102: el escalón (un número) y, si el oráculo da margen, el problema (números): ningún nombre.
    # 082:RF-135: lo que el oráculo vio de la variante (si era dudosa y su carga máxima), solo números y un booleano.
    assert all(set(f.get('oraculo') or {}) <= {'dudosa', 'carga_max_pct'} for f in filas)
    assert all(set(f) - {'problema', 'oraculo'} == {'sistema', 'grupo', 'rasgos', 'cumple', 'etiqueta', 'elegida', 'motivo_oraculo',
                                         'motivo_digsilent', 'digsilent', 'version_oraculo', 'fecha', 'escalon',
                                         # 082:RF-130, RF-131: la factible y la definitiva aparte, y el primer motivo
                                         'factible', 'definitiva', 'primer_motivo'}
               and isinstance(f['escalon'], int)
               and all(isinstance(v, float) for v in (f.get('problema') or {}).values())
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


def test_087_rf100_con_una_carga_que_no_cabe_el_ninguna_cumple_del_oraculo_no_se_mide(monkeypatch):
    """087:RF-100 — Ica (2026-12-12), IN112: el oráculo daba las variantes de bancos, sección y terna sin cumplir con la
    RDP Lomas de Carhuas, que no cabe; DIgSILENT midió igual las «más cercanas» de cada escalón, 40 minutos sin
    converger. Con la carga que no cabe, esos escalones no se miden y la escalera pasa a la transferencia y al nivel;
    sin carga que no cabe, se confirman como siempre (087:RF-39)."""
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.aplicacion import escalera_optima as eo

    assert oo.ninguna_cumple({'tabla': [{'cumple': False}, {'cumple': False}]})
    assert not oo.ninguna_cumple({'tabla': [{'cumple': False}, {'cumple': True}]})
    assert not oo.ninguna_cumple({'tabla': []})

    def var(n, esc):
        return Variante(n, (esc,), [{'clase': esc}], {esc: 1.0})

    def correr(con_culpable, v_juzgada=0.6):
        orden = [var('b0', 'bancos'), var('s0', 'seccion'), var('t0', 'terna')]
        tabla = [{'nombre': v.nombre, 'cumple': False, 'costo_anual': 1000.0, 'v_min': 0.6,
                  'v_min_juzgadas': v_juzgada} for v in orden]
        # 087:RF-103: la tensión mínima del perfil, sin pedir el tipo de cambio de los precios de pérdidas.
        monkeypatch.setattr(eo, 'parametros', lambda *a, **k: SimpleNamespace(tension_min_pu=0.95, moneda=''))
        sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                        'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 1}

        def seleccion(*a, partida=None, **k):
            if con_culpable and partida is not None:
                partida['oraculo'] = {'culpables': ['Carga_A']}
            return sel

        monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
        monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
        monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
        llamados = []

        def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, escalones=None, **k):
            if aplicar:
                return {'alimentadores': []}
            llamados.append((escalones, [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]))
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': []}]}

        monkeypatch.setattr(services, 'obras_escalera', escalera)
        ctx = _Ctx()
        services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
        return llamados, ctx.textos

    llamados, textos = correr(True)
    conductor = [n for e, n in llamados if e and e[1] < eo.ESCALON_TRANSFERENCIA and n]
    assert conductor == [], llamados
    assert any('no cabe en la red de hoy' in t and 'DIgSILENT no las mide' in t for t in textos), textos
    assert any(e and e[0] >= eo.ESCALON_TRANSFERENCIA for e, _n in llamados), llamados

    # 087:RF-101 (Ica, 2026-12-13, SM117 y SM218): sin carga que no cabe, tampoco se miden si todas quedan lejos.
    llamados, textos = correr(False)
    assert [n for e, n in llamados if e and e[1] < eo.ESCALON_TRANSFERENCIA and n] == [], llamados
    assert any('por debajo de la tensión mínima' in t and 'DIgSILENT no las mide' in t for t in textos), textos
    assert any(e and e[0] >= eo.ESCALON_TRANSFERENCIA for e, _n in llamados), llamados

    # 087:RF-103 (Ica, 2026-12-13, SM117): cerca del límite el oráculo yerra hacia abajo (0,942 p.u. suyo, 0,964 p.u.
    # de DIgSILENT con bancos y terna): se mide una tanda de las más cercanas de cada escalón.
    llamados, textos = correr(False, v_juzgada=0.942)
    assert [n for e, n in llamados if e and e[1] < eo.ESCALON_TRANSFERENCIA and n], llamados
    assert not any('DIgSILENT no las mide' in t for t in textos), textos
    # Con la carga que no cabe, el veredicto del oráculo basta aunque quede cerca (087:RF-100).
    llamados, _t = correr(True, v_juzgada=0.942)
    assert [n for e, n in llamados if e and e[1] < eo.ESCALON_TRANSFERENCIA and n] == [], llamados


def test_087_rf103_lejos_del_limite_solo_con_todas_las_tensiones_juzgadas():
    """087:RF-103 — una candidata sin tensión juzgada (por cargabilidad o sin converger) no se da por lejana."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    assert oo.lejos_del_limite({'tabla': [{'v_min_juzgadas': 0.89}, {'v_min_juzgadas': 0.905}]}, 0.95)
    assert not oo.lejos_del_limite({'tabla': [{'v_min_juzgadas': 0.914}]}, 0.95)       # Pisco, 2026-12-01
    assert not oo.lejos_del_limite({'tabla': [{'v_min_juzgadas': 0.90}, {'v_min_juzgadas': 0.942}]}, 0.95)
    assert not oo.lejos_del_limite({'tabla': [{'v_min_juzgadas': 0.90}, {'v_min_juzgadas': None}]}, 0.95)
    assert not oo.lejos_del_limite({'tabla': []}, 0.95)


def test_087_rf101_el_escalon_con_alguna_buena_del_oraculo_si_se_mide(monkeypatch):
    """087:RF-101 — el oráculo solo ahorra DIgSILENT cuando no da ninguna buena en el escalón; si da una, se confirma
    (087:RF-39)."""
    llamadas = _con_seleccion(monkeypatch, _seleccion(4, buenas=1), 'v0')
    services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'])
    assert [x['variantes'] for x in llamadas if not x['aplicar']][0][:1] == ['v0']


def test_087_rf105_la_escalera_no_mide_un_escalon_sin_buenas_aunque_este_cerca_del_limite(monkeypatch):
    """087:RF-105 — usuario (2026-12-13): «DIgSILENT debe validar solo con las alternativas que le pasa el oráculo, nada
    más». Ica, SM117: los bancos a 0,942 p.u. en el oráculo, cerca de 0,95, iban a DIgSILENT como «las más cercanas»
    (087:RF-103). En el camino del proyecto nuevo (042:RF-192) los bancos, sin ninguna buena, no se miden, y de la sección
    solo la buena, no su vecina que el oráculo da sin cumplir. Control: en el camino del existente, cerca del límite se
    mide la tanda de las más cercanas, como antes."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import escalera_optima as eo

    def var(n, esc):
        return Variante(n, (esc,), [{'clase': esc}], {esc: 1.0})

    orden = [var('b0', 'bancos'), var('b1', 'bancos'), var('s0', 'seccion'), var('s1', 'seccion')]
    tabla = [{'nombre': 'b0', 'cumple': False, 'costo_anual': 900.0, 'v_min': 0.942, 'v_min_juzgadas': 0.942},
             {'nombre': 'b1', 'cumple': False, 'costo_anual': 950.0, 'v_min': 0.940, 'v_min_juzgadas': 0.940},
             {'nombre': 's0', 'cumple': True, 'costo_anual': 2000.0, 'v_min': 0.96, 'v_min_juzgadas': 0.96},
             {'nombre': 's1', 'cumple': False, 'costo_anual': 1900.0, 'v_min': 0.946, 'v_min_juzgadas': 0.946}]
    monkeypatch.setattr(eo, 'parametros', lambda *a, **k: SimpleNamespace(tension_min_pu=0.95, moneda=''))
    sel = {'alimentadores': {'F1': {'orden': orden, 'tabla': tabla, 'bayesiana': {}, 'pareto': {'frente': []},
                                    'perdidas_energia': {}, 'ya_cumple': False}}, 'tanda': 3}
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: sel)
    medidas = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, variantes_de=None, escalones=None, **k):
        if aplicar:
            return {'alimentadores': []}
        medidas.append((escalones, [v.nombre for v in (variantes_de or {}).get(feeders[0], [])]))
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': []}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)

    def conductor():
        return [n for e, n in medidas if e and e[1] < eo.ESCALON_TRANSFERENCIA and n]

    with _camino_nuevo():
        ctx = _Ctx()
        services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert conductor() == [['s0']], medidas
    assert any('escalón bancos' in t and 'sin cumplir;' in t and 'DIgSILENT no las mide' in t for t in ctx.textos), ctx.textos
    # Control: el existente mide la tanda de las más cercanas de cada escalón (087:RF-39, RF-103).
    medidas.clear()
    ctx = _Ctx()
    services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    assert conductor() == [['b0', 'b1'], ['s0', 's1']], medidas
    assert not any('DIgSILENT no las mide' in t for t in ctx.textos), ctx.textos


def test_087_rf104_la_ronda_de_la_conjunta_mide_solo_lo_que_eligio_el_oraculo(monkeypatch):
    """087:RF-104 — Ica (2026-12-13): la ronda de la confirmación conjunta de SM218 medía en DIgSILENT sus 150
    variantes, una a una, después de que el oráculo diera sus 89 sin cumplir. Con la elección del oráculo, la ronda mide
    solo esas; sin ella, como siempre."""
    def var(n):
        return Variante(n, ('bancos',), [{'clase': 'bancos'}], {'bancos': 1.0})

    def correr(del_oraculo):
        llamadas = []
        conjuntos = iter([{'cumple': True}])
        monkeypatch.setattr(services, '_afectados_del_conjunto', lambda *a, **k: ['F1'])
        monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: next(conjuntos))

        def escalera(ws, ctx, project, feeders, *, variantes_de=None, **k):
            llamadas.append(variantes_de)
            return {'alimentadores': [{'alimentador': feeders[0], 'elegida': 'v0'}]}

        monkeypatch.setattr(services, 'obras_escalera', escalera)
        ctx = _Ctx()
        services._rondas_del_conjunto(object(), ctx, 'P', ['F1'], {'cumple': False, 'por_alimentador': {'F1': ['x']}},
                                      por_alim={'F1': []}, elegidas={}, todas_las_cargas=['Carga_A'], memo={},
                                      opciones={}, por_feeder={}, escalera=None, del_oraculo=del_oraculo)
        return llamadas, ctx.textos

    llamadas, textos = correr({'F1': [var('v0'), var('v1')]})
    assert [v.nombre for v in llamadas[0]['F1']] == ['v0', 'v1']
    assert any('mide solo las 2 variantes que el oráculo ya eligió' in t for t in textos), textos
    llamadas, _t = correr(None)
    assert llamadas == [None]

    # Sin elección (su escalera venía guardada, Ica 2026-12-13: SM218 iba a medir 146), el oráculo elige en la ronda.
    llamadas = []
    conjuntos = iter([{'cumple': True}])
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: next(conjuntos))
    monkeypatch.setattr(services, 'obras_escalera', lambda ws, ctx, p, fs, *, variantes_de=None, **k: (
        llamadas.append(variantes_de), {'alimentadores': [{'alimentador': fs[0], 'elegida': 'v9'}]})[1])
    ctx = _Ctx()
    services._rondas_del_conjunto(object(), ctx, 'P', ['F1'], {'cumple': False, 'por_alimentador': {'F1': ['x']}},
                                  por_alim={'F1': []}, elegidas={}, todas_las_cargas=['Carga_A'], memo={},
                                  opciones={}, por_feeder={}, escalera=None, del_oraculo={},
                                  elegir=lambda f: [var('v9')])
    assert [v.nombre for v in llamadas[0]['F1']] == ['v9']

def test_024_rf76_la_aplicacion_sin_cambios_no_relee_el_gemelo():
    """024:RF-76 — Ica (2026-12-13): retomada la corrida, las 34 cargas ya estaban en DIgSILENT y no se tocó ninguna,
    pero el gemelo releía la red (28 MB) y capturaba otro episodio igual."""
    base = {'feeders': [{'feeder': 'F1', 'creadas': [], 'actualizadas': [], 'fallos': []}], 'cargas': [],
            'calibradas_cambiadas': [], 'variaciones_activas_inicio': ['BC', 'Fichas'],
            'variaciones_activas_fin': ['Fichas', 'BC']}
    assert services.cargas_sin_cambios(base)
    assert not services.cargas_sin_cambios({**base, 'feeders': [{'feeder': 'F1', 'creadas': ['C1']}]})
    assert not services.cargas_sin_cambios({**base, 'calibradas_cambiadas': ['S1']})
    assert not services.cargas_sin_cambios({**base, 'variaciones_activas_fin': ['BC']})
    assert not services.cargas_sin_cambios({**base, 'cancelado': True})


def test_042_rf179_el_oraculo_no_elige_para_el_que_ya_tiene_su_escalera_guardada(monkeypatch):
    """042:RF-179 — Ica (2026-12-13): SM218 tuvo 5 minutos de oráculo y luego «su escalera ya terminó con estas
    mismas cargas: no se repite». La escalera guardada se mira antes: el oráculo no elige para él."""
    pedidos = []
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: _aplicadas())
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_resultado_escalera_previo',
                        lambda ws, project, f, huella: {'resultado': 'cumple', 'cumple': True, 'por_feeder': {}})

    def seleccion(ws, ctx, project, feeders, aplicadas, *a, **k):
        pedidos.append((list(feeders), list(aplicadas)))
        return {}

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: {'alimentadores': []})
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: {'cumple': True})
    ctx = _Ctx()
    try:
        services.escalera_por_alimentador(object(), ctx, 'P', ['F1'])
    except Exception:  # noqa: BLE001 - lo que siga después no importa aquí
        pass
    assert pedidos == [], pedidos
    assert any('el oráculo no la vuelve a elegir' in t for t in ctx.textos), ctx.textos

def test_042_rf181_el_expreso_que_solo_deja_tramos_sobrecargados_se_refuerza_y_se_mide_otra_vez(monkeypatch):
    """042:RF-181 — Ica (2026-12-13): el expreso de SM218 dejaba la tensión en norma y solo fallaba por dos tramos de
    cobre de 10 mm² (128 m) al 153 %; se retiraba y la zona iba a una SET nueva."""
    from types import SimpleNamespace

    from convertersmartgrid.dominio import perfil_empresa

    assert services.tramos_solo_sobrecargados(['SEC_1 al 153 %', 'SEC_2 al 152 %', 'SEC_1 al 153 %']) == ['SEC_1', 'SEC_2']
    assert services.tramos_solo_sobrecargados(['SEC_1 al 153 %', 'la carga nueva en X queda a 0.93 p.u.']) == []
    assert services.tramos_solo_sobrecargados([]) == []

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: ({}, []))
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    expreso = {'expreso': {'alimentadores_nuevos': [{'alimentador': 'SM218', 'nodo': '10779', 'tipo': 'AA12003D'}]}}
    monkeypatch.setattr(services, 'set_nueva_proponer', lambda *a, **k: {'obras': [expreso]})
    anadidas, retiradas = [], []
    monkeypatch.setattr(services, 'obra_anadir', lambda ws, obra: anadidas.append(obra) or {'id': 'r1'})
    monkeypatch.setattr(services, 'obras_ejecutar', lambda *a, **k: {'informe': {'obras': [{'clase': 'seccion'}]}})
    monkeypatch.setattr(services, 'retirar_obras', lambda ws, ctx, p, f, v: retiradas.append(list(v)))

    def correr(medidas):
        anadidas.clear()
        retiradas.clear()
        cola = list(medidas)
        monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, {'anios': {'0': cola.pop(0)}}, ''))
        ws = SimpleNamespace(obras_aplicadas=[])
        ctx = SimpleNamespace(log=lambda m: None)
        return services._probar_alimentador_nuevo(ws, ctx, 'P', ['SM218'], [{'alimentador': 'SM218'}], 1, capex=None,
                                                  alimentadores_nuevos=1, anio_casos=None, nombre='Z', oraculo=None)

    r = correr([{'cumple': False, 'motivos': ['SEC_1091_314006 al 153 %', 'SEC_1091_309863 al 152 %']},
                {'cumple': True, 'motivos': []}])
    assert r['cumple'], 'el expreso se retiró por dos tramos sobrecargados'
    assert anadidas == [{'clase': 'seccion', 'alimentador': 'SM218', 'casos': ['Con proyecto'],
                         'tramos': ['SEC_1091_314006', 'SEC_1091_309863'],
                         'tipo': {'nombre': 'AA12003D', 'clase': 'TypLne', 'origen': 'proyecto', 'proyecto': ''}}]
    # Con una tensión fuera de norma, reforzar tramos no basta: se retira sin refuerzo (118:RF-27: en la troncal hasta las
    # cargas y en la de su rama, una medida cada una).
    r = correr([{'cumple': False, 'motivos': ['SEC_1 al 153 %', 'la carga nueva en X queda a 0.93 p.u.']}] * 2)
    assert not r['cumple'] and anadidas == []


def test_042_rf186_el_expreso_es_primero_una_sola_troncal_que_libera_carga(monkeypatch, tmp_path):
    """042:RF-186 — usuario (Ica, 2026-12-13): SM218 es muy largo; la solución es una troncal nueva desde una celda de la
    misma barra que se lleve las SED de su recorrido. El expreso salía partido en tres ramas de 2 o 3 barras sin ninguna
    SED, una por carga nueva. Primero una sola rama por alimentador; las partidas solo si esa no cumple."""
    from types import SimpleNamespace

    from convertersmartgrid.dominio import perfil_empresa

    # Sin las secciones normalizadas del perfil local: con ellas cada forma se prueba una vez por conductor (042:RF-196)
    # y la cuenta de esta prueba dependería de la máquina.
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: ({}, []))
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    pedidos = []

    def probar(*a, max_ramas, **k):
        if k.get('por_carga'):                    # 118:RF-27: la troncal hasta las cargas, antes y aparte
            return {'cumple': False, 'motivos': []}
        pedidos.append(max_ramas)
        return {'cumple': max_ramas in cumplen, 'motivos': [f'con {max_ramas}']}
    monkeypatch.setattr(services, '_probar_un_expreso', probar)
    ws, ctx = SimpleNamespace(obras_aplicadas=[]), SimpleNamespace(log=lambda m: None)

    def correr(zona, nuevos=4):
        pedidos.clear()
        return services._probar_alimentador_nuevo(ws, ctx, 'P', ['SM218'], zona, 1, capex=None,
                                                  alimentadores_nuevos=nuevos, anio_casos=None, nombre='Z', oraculo=None)
    tres = [{'alimentador': 'SM218', 'sed': s} for s in ('SED_A', 'SED_B', 'SED_C')]
    cumplen = {1}
    assert correr(tres)['cumple'] and pedidos == [1], 'no se probó primero la troncal única'
    cumplen = {None}
    r = correr(tres)
    assert r['cumple'] and pedidos == [1, None], 'sin la troncal única no se prueban las ramas partidas'
    cumplen = set()
    r = correr(tres)
    assert not r['cumple'] and r['motivos'] == ['con 1', 'con None']
    assert (correr(tres[:1]), pedidos) and pedidos == [1], 'con una carga, partir da la misma rama'
    assert (correr(tres, nuevos=1), pedidos) and pedidos == [1]


def test_042_rf192_con_proyecto_optimizar_fija_el_camino_solo_mientras_trabaja(monkeypatch):
    """042:RF-192 — usuario (2026-12-13): «no modifiques el flujo del existente o actualización; crea un nuevo flujo para
    este nuevo proyecto, pero no los mezcles». ``con_proyecto_optimizar`` fija el camino del proyecto nuevo solo durante
    su trabajo: al terminar, y también si falla, el siguiente «Con proyecto» de la misma web (un proyecto existente)
    vuelve al camino de siempre. Sin ``flujo_nuevo``, el del existente."""
    vistos = []

    def trabajo(ws, ctx, project, feeders, **k):
        vistos.append(services.FLUJO_NUEVO.get())
        if project == 'FALLA':
            raise RuntimeError('DIgSILENT no responde')
        return {'codigo': 0}

    monkeypatch.setattr(services, '_con_proyecto_optimizar', trabajo)
    assert services.FLUJO_NUEVO.get() is False
    assert services.con_proyecto_optimizar(object(), _Ctx(), 'P', ['F1'], flujo_nuevo=True) == {'codigo': 0}
    assert services.FLUJO_NUEVO.get() is False
    with pytest.raises(RuntimeError, match='no responde'):
        services.con_proyecto_optimizar(object(), _Ctx(), 'FALLA', ['F1'], flujo_nuevo=True)
    assert services.FLUJO_NUEVO.get() is False
    services.con_proyecto_optimizar(object(), _Ctx(), 'P', ['F1'])
    assert vistos == [True, True, False]


def test_042_rf192_la_web_pasa_flujo_nuevo_al_con_proyecto(monkeypatch, tmp_path):
    """042:RF-192 — ``POST /pf/obras/con-proyecto`` acepta ``flujo_nuevo`` (lo manda ``tools/sistema_web.py`` para el
    proyecto convertido desde cero) y lo pasa a ``con_proyecto_optimizar``; sin él, ``False``: el camino del existente."""
    import time

    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.app import ObrasIn, create_app

    assert ObrasIn(project='P').flujo_nuevo is False and ObrasIn(project='P', flujo_nuevo=True).flujo_nuevo is True
    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    monkeypatch.delenv('CSG_WEB_RELANZAR', raising=False)
    pedidos = []
    monkeypatch.setattr(services, 'con_proyecto_optimizar', lambda ws, ctx, project, feeders, **kw: (
        pedidos.append((project, kw.get('flujo_nuevo'))) or {'codigo': 0}))
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        for cuerpo in ({'project': 'NUEVO', 'feeders': ['F1'], 'flujo_nuevo': True}, {'project': 'EXISTENTE', 'feeders': ['F1']}):
            antes = len(pedidos)
            assert c.post(f'/api/workspaces/{wid}/pf/obras/con-proyecto', json=cuerpo).status_code == 202
            fin = time.time() + 10
            while len(pedidos) == antes and time.time() < fin:
                time.sleep(0.05)
    assert pedidos == [('NUEVO', True), ('EXISTENTE', False)], pedidos


def test_042_rf190_lo_que_no_sirvio_en_el_expreso_de_otro_sistema_no_se_repite(monkeypatch, tmp_path):
    """042:RF-190 — usuario (13-12): «los arreglos que se hacen en un sistema, para todos». La troncal única de SM218 de Ica
    (4,8 MW) se construyó y midió para no cumplir; las ramas partidas sí. Con dos zonas parecidas de otros alimentadores
    donde la troncal única no cumplió, la de otro sistema va directo a las ramas partidas; con una sola, o si alguna
    cumplió, se prueba como siempre. Lo que no llegó a medirse no cuenta.

    042:RF-192 (usuario, 2026-12-13: «no modifiques el flujo del existente o actualización; crea un nuevo flujo para este
    nuevo proyecto»): el salto vale solo en el camino del proyecto nuevo; en el existente se prueba la troncal única
    aunque haya antecedentes, y lo medido se apunta en los dos."""
    import json
    from types import SimpleNamespace

    from convertersmartgrid.dominio import modelo_obras as mo
    from convertersmartgrid.dominio import perfil_empresa

    # Sin las secciones del perfil local (042:RF-196): la cuenta no depende de la máquina.
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: ({}, []))
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    pedidos, cumplen = [], set()

    def probar(*a, max_ramas, **k):
        if k.get('por_carga'):                    # 118:RF-27: la troncal hasta las cargas, antes y aparte
            return {'cumple': False, 'motivos': [], 'medido': False}
        pedidos.append(max_ramas)
        return {'cumple': max_ramas in cumplen, 'motivos': [], 'medido': True}
    monkeypatch.setattr(services, '_probar_un_expreso', probar)
    ws, ctx = SimpleNamespace(obras_aplicadas=[]), SimpleNamespace(log=lambda m: None)

    def correr(proyecto, alim, kw):
        pedidos.clear()
        zona = [{'alimentador': alim, 'kw': kw / 2}, {'alimentador': alim, 'kw': kw / 2}]
        return services._probar_alimentador_nuevo(ws, ctx, proyecto, [alim], zona, 1, capex=None,
                                                  alimentadores_nuevos=4, anio_casos=None, nombre='Z', oraculo=None)
    cumplen = {None}
    with _camino_nuevo():
        correr('ICA', 'SM218', 4800.0)
        assert pedidos == [1, None], 'con un solo antecedente ya se saltó la troncal única'
    # El proyecto existente: lo medido se apunta igual.
    correr('ICA', 'IN110', 5200.0)
    assert pedidos == [1, None]
    filas = mo.leer(tmp_path / mo.EXPRESOS_MEDIDOS)
    assert [(f['forma'], f['cumple']) for f in filas] == [('troncal_unica', False), ('ramas_partidas', True)] * 2
    assert 'SM218' not in json.dumps([f['problema'] for f in filas]), 'el problema lleva nombres'
    # Control (042:RF-192): con los dos antecedentes de Ica, el existente prueba la troncal única como siempre.
    r = correr('CHINCHA', 'PE106', 4000.0)
    assert r['cumple'] and pedidos == [1, None], 'el camino del existente saltó la troncal única'
    with _camino_nuevo():
        r = correr('CHINCHA', 'PE104', 4000.0)
        assert r['cumple'] and pedidos == [None], 'lo aprendido en Ica no sirvió en Chincha'
        correr('CHINCHA', 'PE105', 400.0)
        assert pedidos == [1, None], 'una zona de otro tamaño no es parecida'
        mo.anadir(tmp_path / mo.EXPRESOS_MEDIDOS,                # en NA205 de Nasca la troncal única sí cumplió
                  [mo.fila_expreso('NASCA', 'NASCA/NA205', 'troncal_unica', {'kw_nuevas': 4500.0, 'cargas': 2.0}, True)])
        correr('CHINCHA', 'PE104', 4000.0)
        assert pedidos == [1, None], 'con un antecedente que cumplió se saltó la troncal única'
    assert mo.expreso_sin_exito_en_similares([], 'troncal_unica', None, 'x') is None
    with pytest.raises(ValueError):
        mo.fila_expreso('S', 'G', 'otra', {'kw_nuevas': 1.0}, False)


def test_042_rf189_el_expreso_que_no_se_pudo_construir_no_se_mide(monkeypatch):
    """042:RF-189 — Ica (2026-12-13): la troncal de SM218 rechazada por la comprobación física se «midió» sin ella, con
    la carga más lejana a 0,853 p.u., la misma tensión que sin obra: una medida entera perdida."""
    from types import SimpleNamespace

    from convertersmartgrid.dominio import perfil_empresa
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: ({}, []))
    monkeypatch.setattr(services, 'set_nueva_proponer', lambda *a, **k: {
        'obras': [{'clase': 'expreso', 'error': 'alimentador expreso hasta 10441 mal modelado: …'}]})
    medidas = []
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: medidas.append(a) or (0, {}, ''))
    ws, ctx = SimpleNamespace(obras_aplicadas=[]), SimpleNamespace(log=lambda m: None)
    r = services._probar_un_expreso(ws, ctx, 'P', ['SM218'], [{'alimentador': 'SM218'}], 1, capex=None,
                                    alimentadores_nuevos=4, anio_casos=None, nombre='Z', oraculo=None, max_ramas=1)
    assert not r['cumple'] and 'mal modelado' in r['motivos'][0] and medidas == [], 'se midió una obra que no existe'


def test_042_rf186_set_nueva_proponer_respeta_las_ramas_pedidas():
    """042:RF-186 — con ``max_ramas=1`` la rama es la del ancestro común de las cargas nuevas, con todo lo que cuelga."""
    from convertersmartgrid.aplicacion import set_nueva as sn
    from convertersmartgrid.dominio.troncal import Barra, Tramo, red_de

    barras = [Barra(b, 22.9, None) for b in ('CAB', 'T1', 'T2', 'X', 'L1', 'L2', 'L3')]
    tramos = [Tramo('S1', 'CAB', 'T1', 100, True), Tramo('S2', 'T1', 'T2', 100, True), Tramo('S3', 'T2', 'X', 100, True),
              Tramo('A1', 'X', 'L1', 100, True), Tramo('A2', 'X', 'L2', 100, True), Tramo('A3', 'T2', 'L3', 100, True)]
    red = red_de(barras, tramos)
    kw = {'T2': 300.0, 'X': 500.0, 'L1': 10.0, 'L2': 10.0, 'L3': 10.0}
    (una,) = sn.ramas_a_trasladar(red, 'CAB', {'L1', 'L2', 'L3'}, kw, max_ramas=1)
    assert una['nodo'] == 'T2' and set(una['barras']) == {'T2', 'X', 'L1', 'L2', 'L3'} and una['kw_existente'] == 830.0
    partidas = sn.ramas_a_trasladar(red, 'CAB', {'L1', 'L2', 'L3'}, kw, max_ramas=3)
    assert len(partidas) > 1 and sum(r['kw_existente'] for r in partidas) < 830.0
    fuente = __import__('inspect').getsource(services.set_nueva_proponer)
    assert 'max_ramas=cupo' in fuente and 'if max_ramas is not None' in fuente


def test_042_rf184_desde_sus_obras_no_cambia_la_huella_sin_obras_propias():
    """042:RF-184 — Ica (2026-12-13): la retoma arrancó con «desde sus obras» por el expreso que dejó la corrida
    cancelada; lo retiró antes de medir, pero la huella ya era otra y la escalera de SM218 se repitió entera."""
    from types import SimpleNamespace

    def ws(*obras):
        return SimpleNamespace(obras_aplicadas=[{'project': 'P', 'variacion': f'V{i}', 'obra': o}
                                                for i, o in enumerate(obras)])
    assert services.desde_sus_obras_cuenta(ws(), 'P', 'SM218', True) is False
    # El expreso y la SET nueva se retiran antes de medir: no cuentan como obra propia.
    assert services.desde_sus_obras_cuenta(ws({'clase': 'expreso', 'alimentador': 'SM218'}), 'P', 'SM218', True) is False
    assert services.desde_sus_obras_cuenta(ws({'clase': 'terna', 'alimentador': 'SM218'}), 'P', 'SM218', True) is True
    assert services.desde_sus_obras_cuenta(ws({'clase': 'terna', 'alimentador': 'SM218'}), 'P', 'SM218', False) is False
    assert services.desde_sus_obras_cuenta(ws({'clase': 'terna', 'alimentador': 'SM117'}), 'P', 'SM218', True) is False
    cargas = [{'variacion': 'C1', 'sed': 'S', 'kw': 1.0}]
    sin = services._huella_escalera('P', 'SM218', cargas, ['C1'], 'b', {'desde_sus_obras': False})
    con = services._huella_escalera('P', 'SM218', cargas, ['C1'], 'b', {
        'desde_sus_obras': services.desde_sus_obras_cuenta(ws({'clase': 'expreso', 'alimentador': 'SM218'}), 'P',
                                                            'SM218', True)})
    assert sin == con, 'la huella cambió por «desde sus obras» sin obras propias'


def test_042_rf185_la_ronda_salta_al_que_ya_termino_su_escalera_sin_obra_que_cumpla(monkeypatch):
    """042:RF-185 — Ica (2026-12-13): SM218 venía con su escalera guardada en «a_set_nueva»; cada ronda de la conjunta
    pedía al oráculo su elección (3 min) para reutilizar las mismas medidas y llegar a lo mismo."""
    llamadas, elegidos, confirmadas = [], [], []
    monkeypatch.setattr(services, '_afectados_del_conjunto', lambda *a, **k: ['SM218'])
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: confirmadas.append(1) or {'cumple': False})
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: llamadas.append(1) or {'alimentadores': []})
    ctx = _Ctx()
    conjunto, _e = services._rondas_del_conjunto(
        object(), ctx, 'P', ['SM218'], {'cumple': False, 'por_alimentador': {'SM218': ['x']}}, por_alim={'SM218': []},
        elegidas={}, todas_las_cargas=['C'], memo={}, opciones={}, por_feeder={}, escalera=None, del_oraculo={},
        elegir=lambda f: elegidos.append(f) or [], sin_obra={'SM218'})
    assert llamadas == [] and elegidos == [] and confirmadas == [], 'la ronda repitió lo ya medido'
    assert conjunto == {'cumple': False, 'por_alimentador': {'SM218': ['x']}}
    assert any('no la repite' in t for t in ctx.textos), ctx.textos


def test_098_rf66_con_una_obra_confirmada_no_se_miden_traspasos_que_ya_cuestan_mas():
    """098:RF-66 — Chincha (2026-12-13): PE104 cumplía con un banco de 450 kvar (993 USD al año) y la escalera mandaba a
    DIgSILENT dos enlaces nuevos, cuyo tramo solo ya costaba más. Con el tope, el enlace caro no se mide; la transferencia
    por un enlace que ya existe (sin obra que costear) y la que no tiene costo en el CAPEX, sí."""
    from test_escalera_optima import P
    costos = {'nuevo_alimentador': {'costo_unitario': 50000, 'unidad': 'km'}}
    caro = Variante('enlace nuevo de 7 km con CA105', ('transferencia',), [], {'transferencia': 7.0})
    existente = Variante('transferencia por el enlace que ya existe', ('transferencia',), [], {})
    sin_costo = Variante('con regulador', ('regulador',), [], {'regulador': 1})
    ctx = _Ctx()
    quedan = services._traspasos_que_pueden_ganar(ctx, 'PE104', [caro, existente, sin_costo], costos, P, None, 993.0,
                                                  moneda='USD')
    assert [v.nombre for v in quedan] == [existente.nombre, sin_costo.nombre]
    assert any('no pueden ganar y DIgSILENT no las mide' in t and 'CA105' in t for t in ctx.textos), ctx.textos
    # Sin pasar del tope con el margen de la poda, se mide: el piso no es el costo final.
    barato = services._traspasos_que_pueden_ganar(_Ctx(), 'PE104', [caro], costos, P, None, 1e9)
    assert barato == [caro]

def test_098_rf67_la_obra_elegida_con_la_maxima_cierra_el_alimentador():
    """098:RF-67 — Chincha (2026-12-13): PE104 eligió un banco de 450 kvar (993 USD al año) que cumplía con la máxima en
    DIgSILENT y daba el 91,3 % de los sorteos; el escalón decía «cumplen 0» y RF-65 no cerraba. Ahora la elegida cuenta:
    con dos buenas del oráculo, más caras, el alimentador se cierra; con una buena del oráculo más barata, no."""
    banco = {'elegida': {'nombre': 'bancos 1×450 kvar'}, 'tabla': [{'nombre': 'bancos 1×450 kvar', 'factible': False}]}
    assert services._confirmadas_para_cerrar(0, [banco]) == 1
    assert services._confirmadas_para_cerrar(2, [banco]) == 2
    assert services._confirmadas_para_cerrar(0, [{'ya_cumple': True, 'elegida': None}]) == 0
    e_or = {'tabla': [{'nombre': 'seccion', 'cumple': True, 'costo_anual': 11739.0},
                      {'nombre': 'terna', 'cumple': True, 'costo_anual': 19044.0}]}
    medidas = {'bancos 1×450 kvar'}
    assert services._cierra_con_el_oraculo(services._confirmadas_para_cerrar(0, [banco]), 993.0, e_or, medidas)
    assert not services._cierra_con_el_oraculo(0, 993.0, e_or, medidas), 'sin contar la elegida no cerraba'
    mas_barata = {'tabla': e_or['tabla'] + [{'nombre': 'otra', 'cumple': True, 'costo_anual': 500.0}]}
    assert not services._cierra_con_el_oraculo(1, 993.0, mas_barata, medidas), 'una más barata del oráculo se mide'

def test_042_rf193_la_retoma_reconoce_la_escalera_que_aplico_su_propia_obra(tmp_path):
    """042:RF-193 — Chincha (2026-12-13): la escalera se guarda con la huella de antes de aplicar su obra; al aplicarla,
    «desde sus obras» cuenta y la retoma habría repetido CA101, CA105, PE102 y PE103 en DIgSILENT. Con solo las obras de
    la escalera, puestas antes de guardar, el resultado vale; con una del operador o puesta después, no."""
    import time
    from types import SimpleNamespace
    ws = SimpleNamespace(root=tmp_path, obras_aplicadas=[])
    cargas, todas, opciones = [{'variacion': 'C1', 'sed': 'S1', 'kw': 300}], ['C1'], {'anio': 2026}
    sin_obras = services._huella_escalera('P', 'F1', cargas, todas, 'b1', {**opciones, 'desde_sus_obras': False})
    antes = time.time()
    ws.obras_aplicadas.append({'project': 'P', 'variacion': 'Obra_F1', 'obra': {'alimentador': 'F1', 'clase': 'terna'},
                               'aplicada': antes, 'origen': 'escalera'})
    services._guardar_resultado_escalera(ws, 'P', 'F1', sin_obras, {}, 'cumple')
    retoma = services._previo_de_la_retoma
    assert retoma(ws, 'P', 'F1', cargas, todas, 'b1', opciones, True)['resultado'] == 'cumple'
    assert retoma(ws, 'P', 'F1', cargas, todas, 'b1', opciones, False) is not None
    ws.obras_aplicadas.append({'project': 'P', 'variacion': 'Obra_op', 'obra': {'alimentador': 'F1', 'clase': 'bancos'},
                               'aplicada': antes, 'origen': 'operador'})
    assert retoma(ws, 'P', 'F1', cargas, todas, 'b1', opciones, True) is None, 'una obra del operador cambia la red'
    ws.obras_aplicadas[-1].update(origen='escalera', aplicada=antes + 3600)
    assert retoma(ws, 'P', 'F1', cargas, todas, 'b1', opciones, True) is None, 'una obra puesta después, también'
    assert retoma(ws, 'P', 'F1', [{'variacion': 'C2', 'sed': 'S1', 'kw': 1}], todas, 'b1', opciones, True) is None

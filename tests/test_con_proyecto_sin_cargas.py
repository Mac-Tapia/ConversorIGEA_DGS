"""086:RF-76 — «Con proyecto» sin cargas nuevas: obras solo donde el estado actual viola límites.

una distribuidora real <código> (T32, 2026-11-12): calibrado a 0,568 p.u. en la fase A, sin cargas nuevas, y la web respondía
«Ningún alimentador marcado tiene cargas nuevas aplicadas: no hay nada que optimizar». Las obras solo si hay problemas:
aquí los había.
"""
from __future__ import annotations

import pytest


class _Ctx:
    def __init__(self):
        self.textos: list[str] = []

    def log(self, t):
        self.textos.append(t)

    def check_cancel(self):
        pass


def _sin_cargas(monkeypatch, tmp_path, bajas):
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [])
    monkeypatch.setattr(services, '_obras_a_comparar', lambda *a, **k: {})
    monkeypatch.setattr(services, '_transferencias_como_alternativa', lambda *a, **k: {})
    tocadas = {'reponer': 0, 'oraculo': 0}

    def _reponer(*a, **k):
        tocadas['reponer'] += 1

    def _oraculo(*a, **k):
        tocadas['oraculo'] += 1
        return {}

    monkeypatch.setattr(services, '_reponer_cargas_nuevas', _reponer)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', _oraculo)
    monkeypatch.setattr(services, '_bajas_sin_cargas', lambda ws, ctx, project, feeders, opciones: bajas)
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: {'cumple': True})
    llamadas = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, traspaso=False, previas=None, **k):
        f = feeders[0]
        llamadas.append((f, 'aplica' if aplicar else 'mide', bool(previas)))
        return {'alimentadores': [{'alimentador': f, 'elegida': None if traspaso else 'bancos 2×300 kvar', 'tabla': []}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)
    return services, llamadas, tocadas


def test_sin_cargas_nuevas_solo_el_que_viola_limites_lleva_obra(monkeypatch, tmp_path):
    """086:RF-76 — NJA292 viola y sube su escalera; NJA293 cumple y queda sin obras; sin reponer cargas ni oráculo."""
    services, llamadas, tocadas = _sin_cargas(monkeypatch, tmp_path, {'NJA292': ['N_7', 'N_5'], 'NJA293': []})
    ctx = _Ctx()
    r = services.escalera_por_alimentador(object(), ctx, 'P', ['NJA292', 'NJA293'])
    assert [x for x in llamadas if x[0] == 'NJA292'][-1] == ('NJA292', 'aplica', True)
    assert not [x for x in llamadas if x[0] == 'NJA293']
    assert r['caben'] == 0 and r['orden'] == [] and r['a_set_nueva'] == []
    assert r['por_alimentador']['NJA292']['barras_bajas'] == ['N_7', 'N_5']
    assert 'NJA293' not in r['por_alimentador']
    assert tocadas == {'reponer': 0, 'oraculo': 0}
    assert any('Sin cargas nuevas aplicadas' in t for t in ctx.textos)


def test_cargas_pedidas_que_no_estan_aplicadas_se_rechazan_diciendo_cuales(monkeypatch, tmp_path):
    """086:RF-76 — pedir SE0001 sin que esté aplicada no se convierte en «corregir el estado actual» a escondidas."""
    services, llamadas, _ = _sin_cargas(monkeypatch, tmp_path, {'F1': ['B1']})
    with pytest.raises(services.UserError, match='SE0001'):
        services.escalera_por_alimentador(object(), _Ctx(), 'P', ['F1'], cargas=['SE0001'])
    assert llamadas == []


def test_optimizar_sin_cargas_va_a_la_escalera_por_alimentador(monkeypatch, tmp_path):
    """086:RF-76 — el botón de la web pide «Con proyecto»; sin cargas no hay bisección ni SET nueva que proponer."""
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [])
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {'planificacion': {}})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento',
                        lambda perfil, *a, **k: ({'planificacion': {'radio_zona_set_km': None, 'set_nueva_desde_kw': None}}, []))
    monkeypatch.setattr(services, '_registrar_corrida', lambda *a, **k: None)
    vistas = []

    def por_alimentador(ws, ctx, project, feeders, **k):
        vistas.append(feeders)
        return {'project': project, 'orden': [], 'caben': 0, 'por_alimentador': {}, 'escalera': None, 'a_set_nueva': []}

    def no(*a, **k):
        raise AssertionError('sin cargas no se busca cuántas caben ni se propone SET nueva')

    monkeypatch.setattr(services, 'escalera_por_alimentador', por_alimentador)
    monkeypatch.setattr(services, 'optimizar_con_proyecto', no)
    monkeypatch.setattr(services, 'set_nueva_proponer', no)
    ctx = _Ctx()
    r = services.con_proyecto_optimizar(object(), ctx, 'P', ['NJA292'])
    assert vistas == [['NJA292']]
    assert r['escalera_por_cargas']['orden'] == [] and r['set_nueva'] == {'zonas': [], 'avisos': []}
    assert any('Ninguna carga nueva aplicada' in t for t in ctx.textos)


class _Llego(Exception):
    """La ejecución pasó del punto que se prueba."""


def test_098_rf53_con_proyecto_se_crea_si_falta_y_la_escalera_lo_lee(monkeypatch):
    """098:RF-53 — sistema Nasca (2026-12-01): sin cargas nuevas nadie había creado «Con proyecto» y las 17 lecturas de la
    escalera fallaron con «falta Con proyecto». Si falta y está «Sin proyecto», se crea como su copia y se dice; sin «Sin
    proyecto» no se crea nada (015:RF-17)."""
    from apoyo import cargar_herramienta

    obras = cargar_herramienta('obras_pf.py', 'obras_rf53', tools_en_path=True)
    casos_mod = obras.con_o_copia.__globals__
    creados = []

    def crear(app, sin, anio):
        creados.append((sin, anio))
        return 'CON'

    monkeypatch.setitem(casos_mod, 'crear_con_proyecto', crear)
    avisos: list = []
    assert obras.con_o_copia(None, {}, 2026, avisos) is None and not creados, 'sin «Sin proyecto» no se crea'
    assert obras.con_o_copia(None, {'sin': 'S', 'con': 'C'}, 2026, avisos) == 'C' and not creados
    casos = {'sin': 'S'}
    assert obras.con_o_copia(None, casos, 2026, avisos) == 'CON' and casos['con'] == 'CON'
    assert creados == [('S', 2026)] and 'se creó como copia' in avisos[-1]

    def alimentadores(*a, **k):
        raise _Llego
    monkeypatch.setattr(obras, 'activar_proyecto', lambda app, nombre, carpeta=None: object())
    monkeypatch.setattr(obras, 'casos_del_proyecto', lambda app, anio=None: {'sin': 'S'})
    monkeypatch.setattr(obras, 'Alimentadores', alimentadores)
    with pytest.raises(_Llego):
        obras.datos_escalera(None, {'project': 'P', 'feeders': ['F1'], 'anio_casos': 2026})


def _bajas(monkeypatch, respuestas):
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, tc=None: ({}, []))
    monkeypatch.setattr(eo, 'parametros', lambda perfil, tc=None: SimpleNamespace(tension_min_pu=0.95,
                                                                                   cargabilidad_max_pct=100.0))
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    monkeypatch.setattr(services, '_guion_pf', lambda ws, ctx, guion, plan, **k: respuestas[plan['feeders'][0]])
    return services


def test_098_rf54_sin_ninguna_lectura_el_trabajo_para_con_la_causa(monkeypatch):
    """098:RF-54 — Nasca (2026-12-01): los 17 fallos quedaron en el Registro y el trabajo siguió como si todos
    cumplieran. Sin ninguna lectura, se para con lo que devolvió DIgSILENT; con alguna, sigue."""
    fallo = (2, {'error': 'falta «Con proyecto»'}, None)
    services = _bajas(monkeypatch, {'F1': fallo, 'F2': fallo})
    with pytest.raises(services.UserError, match='falta «Con proyecto»'):
        services._bajas_sin_cargas(object(), _Ctx(), 'P', ['F1', 'F2'], {})
    services = _bajas(monkeypatch, {'F1': fallo, 'F2': (0, {'alimentadores': {'F2': {'bajas': [{'barra': 'B'}]}}}, None)})
    assert services._bajas_sin_cargas(object(), _Ctx(), 'P', ['F1', 'F2'], {}) == {'F2': ['B']}


def test_098_rf58_una_sola_lectura_para_todos_los_sin_cargas(monkeypatch):
    """098:RF-58 — Ica (2026-12-09): 13 corridas de DIgSILENT seguidas, una por alimentador sin cargas nuevas, mientras
    el oráculo ya había elegido los demás. Una sola lectura da los de todos; por alimentador, solo el que no devolvió."""
    services = _bajas(monkeypatch, {})
    lee = {'F1': {'bajas': [{'barra': 'B1'}]}, 'F2': {'bajas': []}, 'F3': {'bajas': [{'barra': 'B3'}]}}
    corridas = []

    def guion(ws, ctx, guion_, plan, **k):
        fs = list(plan['feeders'])
        corridas.append(fs)
        return 0, {'alimentadores': {f: lee[f] for f in fs if f != 'F3' or len(fs) == 1}}, None

    monkeypatch.setattr(services, '_guion_pf', guion)
    assert services._bajas_sin_cargas(object(), _Ctx(), 'P', ['F1', 'F2', 'F3'], {}) == {
        'F1': ['B1'], 'F2': [], 'F3': ['B3']}
    assert corridas == [['F1', 'F2', 'F3'], ['F3']]


def test_098_rf55_la_preparacion_comun_no_pide_cargas_nuevas(monkeypatch):
    """098:RF-55 — Nasca (2026-12-01): «Con proyecto» sin cargas nuevas acabó «fallido» con «no hay escalera que hacer»
    al preparar la confirmación del sistema entero. La preparación común sigue; la escalera de un alimentador sin
    cargas ni límites violados sigue diciéndolo."""
    from types import SimpleNamespace

    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, tc=None: ({}, []))
    monkeypatch.setattr(perfil_empresa, 'bancos_kvar_por_tension', lambda perfil: {})
    monkeypatch.setattr(eo, 'parametros', lambda perfil, tc=None: SimpleNamespace(
        moneda='USD', escala_capex=1.0, migrar_desde_kv=None, migrar_a_kv=None, sorteos=1, semilla=0,
        secciones=('AA05003D',)))   # 086:RF-177: las secciones las da el perfil, no el código
    monkeypatch.setattr(services, 'ajuste_aplicado_en_disco', lambda ws, project: {'informes': []})
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [])

    def curva(*a, **k):
        raise _Llego
    monkeypatch.setattr(services, '_curva_del_anio', curva)
    with pytest.raises(_Llego):
        services.obras_escalera(object(), _Ctx(), 'P', ['F1'], anio_casos=2026, memo={}, solo_comun=True)
    with pytest.raises(services.UserError, match='no hay escalera que hacer'):
        services.obras_escalera(object(), _Ctx(), 'P', ['F1'], anio_casos=2026, memo={})


def test_042_rf138_el_avance_dice_el_alimentador_y_cuantos_van(monkeypatch, tmp_path):
    """042:RF-138 — Ica (2026-12-03): 30 alimentadores y casi 2 h con la web en «trabajando…». El avance dice el
    alimentador que se mide y cuántos van, y acaba en la confirmación conjunta."""
    services, _llamadas, _ = _sin_cargas(monkeypatch, tmp_path, {'NJA292': ['N_7'], 'NJA293': []})
    ctx = _Ctx()
    avances: list[tuple[int, int, str]] = []
    ctx.progress = lambda i, n, etiqueta='': avances.append((i, n, etiqueta))
    services.escalera_por_alimentador(object(), ctx, 'P', ['NJA292', 'NJA293'])
    assert avances and all(n == 3 for _i, n, _e in avances)
    assert avances[0][0] == 0 and 'NJA292' in avances[0][2] and 'NJA293' in avances[0][2]
    assert avances[-1] == (2, 3, 'Confirmación conjunta del sistema')


def test_042_rf159_la_escalera_por_alimentador_mira_la_capacidad_de_las_set(monkeypatch, tmp_path):
    """042:RF-159 — el «Con proyecto» por alimentador consulta la capacidad firme de las SET (F-202 con las cargas
    nuevas) antes de dar su resultado, y la devuelve con él; antes las cargas iban a la SET nueva sin mirarla."""
    services, _llamadas, _ = _sin_cargas(monkeypatch, tmp_path, {'NJA292': ['N_7'], 'NJA293': []})
    vistos = []
    monkeypatch.setattr(services, '_capacidad_de_las_set',
                        lambda ws, ctx, project, anio: vistos.append((project, anio)) or {'pasan': [], 'avisos': []})
    r = services.escalera_por_alimentador(object(), _Ctx(), 'P', ['NJA292', 'NJA293'], anio_casos=2027)
    assert vistos == [('P', 2027)] and r['capacidad_set'] == {'pasan': [], 'avisos': []}


def test_098_rf59_el_sin_cargas_con_un_tramo_sobrecargado_sube_su_escalera(monkeypatch, tmp_path):
    """098:RF-59 — Pisco (2026-12-12): AL106, PA108 y PI103 quedaron «dentro de límites» con tramos al 106 %, 126 % y
    104 %, porque solo se miraban las barras bajas. El tramo sobrecargado también hace subir la escalera; la SED
    sobrecargada sola no (la escalera de media no la corrige)."""
    services = _bajas(monkeypatch, {})
    lee = {'F1': {'bajas': [], 'sobrecargados': [{'nombre': 'SEC_1', 'carga_pct': 126.0}]},
           'F2': {'bajas': [], 'sobrecargados': [], 'seds_sobrecargadas': [{'sed': 'SE1'}]}}
    monkeypatch.setattr(services, '_guion_pf', lambda ws, ctx, g, plan, **k: (0, {'alimentadores': lee}, None))
    r = services._bajas_sin_cargas(object(), _Ctx(), 'P', ['F1', 'F2'], {})
    assert r == {'F1': [], 'F2': []} and r.sobrecargas == {'F1': ['SEC_1']}

    llamadas = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, traspaso=False, **k):
        llamadas.append((feeders[0], aplicar))
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': 'refuerzo de 1 tramo', 'tabla': []}]}

    monkeypatch.setattr(services, '_bajas_sin_cargas', lambda *a, **k: r)
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    de_sin = services._escalera_sin_cargas(object(), _Ctx(), 'P', ['F1', 'F2'], [], {}, {})
    assert set(de_sin) == {'F1'} and ('F1', True) in llamadas


def test_098_rf60_la_escalera_del_sin_cargas_pide_la_norma_al_guion(monkeypatch):
    """098:RF-60 — el sin cargas nuevas sube su escalera con ``absoluto``; ``obras_escalera`` lo toma como objetivo
    propio aunque sus barras previas vengan vacías (AL106 solo traía un tramo sobrecargado)."""
    services = _bajas(monkeypatch, {})
    import inspect
    fuente = inspect.getsource(services.obras_escalera)
    r = services._BajasSinCargas({'F1': []})
    r.sobrecargas = {'F1': ['SEC_1']}
    vistos = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, traspaso=False, **k):
        vistos.append(k)
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': None, 'tabla': []}]}

    monkeypatch.setattr(services, '_bajas_sin_cargas', lambda *a, **k: r)
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    services._escalera_sin_cargas(object(), _Ctx(), 'P', ['F1'], [], {}, {})
    assert vistos and all(k.get('absoluto') is True and k.get('previas') == {'F1': []} for k in vistos)
    assert 'previas is not None and f in previas' in fuente and "'objetivo_absoluto': True" in fuente


def test_098_rf60_sin_variantes_y_sin_barras_bajas_no_cae():
    """098:RF-60 — AL106 de Pisco (2026-12-12), sin enlaces y solo con tramos sobrecargados: la pasada de la transferencia
    quedaba sin variantes y el aviso nombraba ``barras[0]`` de una lista vacía (IndexError), sin llegar a la del refuerzo."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.obras_escalera)
    assert "hasta = barras[0] if barras else 'sus tramos sobrecargados'" in fuente
    assert 'hasta {barras[0]}' not in fuente
    assert 'elif objetivo_previo and vs and barras:' in fuente


def test_042_rf172_se_completan_tres_alternativas_con_las_buenas_del_oraculo():
    """042:RF-172 — LL204 de Nasca (2026-12-12) salió con una sola alternativa: los bancos bastaban y la escalera paró en
    ese escalón. Se completa hasta tres con las que el oráculo da por buenas, marcadas como medidas por el oráculo; las
    que no cumplen o no tienen costo no entran, y lo confirmado por DIgSILENT no se repite."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    confirmada = [{'numero': 1, 'nombre': 'bancos 1×450 kvar', 'costo_anual': 100.0, 'elegida': True}]
    e_or = {'orden': [SimpleNamespace(nombre='seccion A', escalones=('seccion',)),
                      SimpleNamespace(nombre='paso a 22.9 kV', escalones=('nivel',))],
            'tabla': [{'nombre': 'bancos 1×450 kvar', 'cumple': True, 'costo_anual': 100.0},
                      {'nombre': 'paso a 22.9 kV', 'cumple': True, 'costo_anual': 900.0},
                      {'nombre': 'seccion A', 'cumple': True, 'costo_anual': 300.0},
                      {'nombre': 'terna B', 'cumple': False, 'costo_anual': 200.0},
                      {'nombre': 'sin costo', 'cumple': True, 'costo_anual': None}]}
    r = services._completar_con_el_oraculo(confirmada, e_or)
    assert [a['nombre'] for a in r] == ['bancos 1×450 kvar', 'seccion A', 'paso a 22.9 kV']
    assert [a['numero'] for a in r] == [1, 2, 3] and r[0]['elegida'] and not r[1]['elegida']
    assert r[1]['medida_por'] == 'oráculo' and r[2]['tipo'] == 'definitiva integral'
    assert services._completar_con_el_oraculo(confirmada, None) == confirmada
    tres = confirmada + [{'nombre': 'x', 'costo_anual': 1.0}, {'nombre': 'y', 'costo_anual': 2.0}]
    assert services._completar_con_el_oraculo(tres, e_or) == tres


def test_042_rf172_al_aplicar_no_se_reescriben_las_alternativas_ni_se_poda_la_integral():
    """042:RF-172 — PI103 de Pisco (2026-12-12) midió 8 variantes que cumplían y quedó con una: la pasada que aplica la
    elegida guardaba las suyas. Y el escalón del nivel no se poda por costo mientras no haya definitiva integral."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.obras_escalera)
    i = fuente.index('        if solo and f in solo:\n            # 042:RF-55, RF-58')
    assert fuente.index('_guardar_alternativas_escalera(ws, project, f', i) > i
    assert 'tope=tope_actual() if con_integral else None' in inspect.getsource(services.escalera_por_alimentador)
    assert '_completar_con_el_oraculo(combinadas, e_or)' in inspect.getsource(services.escalera_por_alimentador)


def test_098_rf61_la_vuelta_del_cierre_juzga_la_escalera_con_la_norma():
    """098:RF-61 — en la vuelta del cierre (``desde_sus_obras``) la escalera con cargas nuevas pide la norma al guion,
    aunque no traiga barras previas: lo que ya estaba fuera de norma en «Sin proyecto» no «ya cumple»."""
    import inspect
    from convertersmartgrid.presentacion.web import services
    fuente = inspect.getsource(services.escalera_por_alimentador)
    assert 'absoluto=desde_sus_obras' in fuente
    oe = inspect.getsource(services.obras_escalera)
    assert "**({'objetivo_absoluto': True} if absoluto else {})" in oe


def test_042_rf173_las_obras_que_existen_apagadas_se_reactivan_y_no_se_rehacen():
    """Nasca (2026-12-12): las obras de LL203, NA203 y NA205 existían apagadas en «Con proyecto»; sin reactivarlas, la
    verificación los mandaba «desde cero» por la escalera."""
    from convertersmartgrid.aplicacion.obras_pf import obras_apagadas
    proyecto = ['Obra_terna_LL203', 'Obra_terna_NA203', 'Obra_terna_NA203_2', 'Obra_enlace_NA205_NA203',
                'Obra_terna_PI101', 'Carga_X_NA205_1', 'Obra_condensador_LL204']
    activas = ['Obra_condensador_LL204', 'Carga_X_NA205_1']
    assert obras_apagadas(proyecto, activas, ['LL203', 'NA203', 'NA205', 'LL204']) == [
        'Obra_enlace_NA205_NA203', 'Obra_terna_LL203', 'Obra_terna_NA203', 'Obra_terna_NA203_2']


def test_042_rf174_la_obra_de_un_equipo_es_de_su_alimentador():
    """042:RF-174 — Nasca (2026-12-12): ``Obra_transformador_NA203_SE50324`` es de NA203; de NA20 o NA2031, no."""
    from convertersmartgrid.aplicacion.obras_pf import es_obra_de, obras_apagadas
    assert es_obra_de('Obra_transformador_NA203_SE50324', 'NA203')
    assert es_obra_de('Obra_terna_NA203_2', 'NA203')
    assert not es_obra_de('Obra_transformador_NA203_SE50324', 'NA20')
    assert not es_obra_de('Obra_terna_NA2031', 'NA203')
    assert obras_apagadas(['Obra_transformador_NA203_SE50324'], [], ['NA203']) == ['Obra_transformador_NA203_SE50324']


def test_042_rf175_la_tension_de_la_set_y_los_trafos_no_suben_la_escalera():
    """042:RF-175 — Nasca (2026-12-12): PU203 con 1,063 p.u. desde su cabecera (1,061) y un transformador al 233 % no
    son violaciones tras el bloque; la tensión baja o una línea sobrecargada sí."""
    from convertersmartgrid.aplicacion.obras_pf import fuera_de_norma_tras_bloque
    estados = {
        'PU203': {'tension_minima': [0.99, 'B1'], 'tension_maxima': [1.063, 'B2'], 'tension_fuente': 1.061,
                  'cargabilidad_maxima': [60.0, 'L1'], 'cargabilidad_transformador': [233.0, 'TR_X']},
        'NA205': {'tension_minima': [0.927, 'B3'], 'tension_maxima': [1.03, 'B4'], 'tension_fuente': 1.03,
                  'cargabilidad_maxima': [120.0, 'L2']},
        'X': {'tension_minima': [0.99, 'B5'], 'tension_maxima': [1.07, 'B6'], 'tension_fuente': 1.02,
              'cargabilidad_maxima': [50.0, 'L3']}}
    fuera = fuera_de_norma_tras_bloque(estados, 0.95, 1.05, 100.0)
    assert set(fuera) == {'NA205', 'X'}
    assert 'L2' in fuera['NA205'] and '0.927' in fuera['NA205']


def test_042_rf176_solo_la_sobretension_prueba_sin_los_bancos():
    """042:RF-176 — usuario (Pisco, 2026-12-12): «si hay sobretensión en barra, solo desactiva el banco, corre el flujo y
    ve si cumple». CHI201 (1,063 p.u. con su cabecera a 1,027, tramos al 18 %) lo prueba; con una barra bajo el mínimo o
    un tramo sobre su límite, no: apagar un banco no lo resuelve."""
    from convertersmartgrid.aplicacion.obras_pf import NOMBRE_BANCOS_FUERA, es_obra_de, solo_sobretension

    chi = {'tension_minima': [0.961, 'A'], 'tension_maxima': [1.063, 'B'], 'cargabilidad_maxima': [17.7, 'L']}
    assert solo_sobretension(chi, 0.95, 1.05, 100.0)
    assert not solo_sobretension({**chi, 'tension_minima': [0.94, 'A']}, 0.95, 1.05, 100.0)
    assert not solo_sobretension({**chi, 'cargabilidad_maxima': [104.0, 'L']}, 0.95, 1.05, 100.0)
    assert not solo_sobretension({**chi, 'tension_maxima': [1.04, 'B']}, 0.95, 1.05, 100.0)
    assert es_obra_de(NOMBRE_BANCOS_FUERA.format('CHI201'), 'CHI201')
    assert not es_obra_de(NOMBRE_BANCOS_FUERA.format('CHI201'), 'CHI20')


def test_042_rf176_el_guion_apaga_los_bancos_y_se_queda_solo_si_cumple(monkeypatch):
    """042:RF-176 — con los bancos fuera de servicio se corre el flujo: si cumple, quedan fuera y el alimentador sale de
    ``fuera_de_norma``; si no, vuelven a servicio y la variación recién creada se quita."""
    import importlib.util
    import sys
    from pathlib import Path
    from types import SimpleNamespace as N

    ruta = Path(__file__).resolve().parents[1] / 'tools' / 'cargas_pf.py'
    monkeypatch.syspath_prepend(str(ruta.parent))
    spec = importlib.util.spec_from_file_location('cargas_pf_rf176', ruta)
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)

    class Variacion:
        borrada = False

        def Deactivate(self):
            return 0

        def Delete(self):
            Variacion.borrada = True
            return 0

    ajuste = N(variacion_grabando=lambda app, nombre, etiqueta: (Variacion(), True))
    monkeypatch.setitem(sys.modules, 'ajuste_cabecera_pf', ajuste)
    banco = N(loc_name='BC_1', outserv=0, qcapn=0.3)
    elm = N(GetObjs=lambda clase: [banco] if clase == 'ElmShnt' else [])
    alims = N(elm={'F1': elm})
    lim = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0}
    alta = {'tension_minima': [0.97, 'A'], 'tension_maxima': [1.063, 'B'], 'cargabilidad_maxima': [20.0, 'L']}
    monkeypatch.setattr(guion, 'flujo_con_mensajes', lambda app: (True, []))

    monkeypatch.setattr(guion, 'estado_de_norma', lambda e: {**alta, 'tension_maxima': [1.03, 'B']})
    norma = {'fuera_de_norma': {'F1': 'tensión 1.063'}, 'estados': {'F1': dict(alta)}, 'limites': lim}
    assert guion.bancos_fuera_por_sobretension(None, alims, norma) == {'F1': ['BC_1']}
    assert banco.outserv == 1 and norma['fuera_de_norma'] == {} and not Variacion.borrada

    banco.outserv = 0
    monkeypatch.setattr(guion, 'estado_de_norma', lambda e: {**alta, 'tension_minima': [0.93, 'A']})
    norma = {'fuera_de_norma': {'F1': 'tensión 1.063'}, 'estados': {'F1': dict(alta)}, 'limites': lim}
    assert guion.bancos_fuera_por_sobretension(None, alims, norma) == {}
    assert banco.outserv == 0 and 'F1' in norma['fuera_de_norma'] and Variacion.borrada


@pytest.fixture(autouse=True)
def _sin_cambios_a_mano(monkeypatch):
    """118:RF-74 — estas pruebas son de la escalera: el operador no puso nada a mano en «Con proyecto»."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *a, **k: {})

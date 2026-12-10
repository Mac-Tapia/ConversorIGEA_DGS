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

"""«Con proyecto» siempre convergido antes de la escalera (spec 087, RF-76 a RF-82).

Caso real (2026-12-08, paso 2): «Con proyecto», con las cargas nuevas de todos los alimentadores y la obra del operador,
no convergía antes de ninguna obra; la escalera del primer alimentador probó 19 variantes en más de dos horas y todas
salieron «no aplicada: … no converge» con el mismo mensaje de DIgSILENT. Usuario: «no converge = error, se corrige en
físico»; los ajustes del flujo no cuentan y apartar cargas solo sirve para medir. Las pruebas usan redes sintéticas, dobles
de DIgSILENT y nombres sintéticos.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

import pytest
from apoyo import cargar_herramienta

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo  # noqa: E402
from convertersmartgrid.presentacion.web import services  # noqa: E402

PREFIJO = 'Red:\\Proy\\'
FEEDERS = ['F1', 'F2', 'F3']
MENSAJE = 'err - No convergence in load flow'


# =========================================================================== el oráculo predice (RF-76)
def _id(nombre: str, clase: str) -> str:
    return f'{clase}:{PREFIJO}{nombre}.{clase}'


def _oraculo(nuevas: list[tuple[str, float]], base_b_mw: float = 0.3) -> oo.Oraculo:
    """Fuente S a 10 kV, troncal S–A–B de 5 Ω y las cargas nuevas en B; su flujo deja de converger hacia los 4 MW."""
    extra = sum(p for _n, p in nuevas)
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.2, 'q_mvar': 0.05, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': base_b_mw + extra, 'q_mvar': 0.1 + extra * 0.2, 'fuente': False}}
    ramas = [{'id': _id('T1', 'ElmLne'), 'desde': _id('S', 'ElmTerm'), 'hasta': _id('A', 'ElmTerm'), 'r_ohm': 2.5,
              'x_ohm': 1.875, 'inom_ka': 0.2, 'largo_km': 2.0, 'cerrada': True},
             {'id': _id('T2', 'ElmLne'), 'desde': _id('A', 'ElmTerm'), 'hasta': _id('B', 'ElmTerm'), 'r_ohm': 2.5,
              'x_ohm': 1.875, 'inom_ka': 0.2, 'largo_km': 2.0, 'cerrada': True}]
    return oo.Oraculo({'nodos': nodos, 'ramas': ramas},
                      [{'variacion': n, 'nodo': _id('B', 'ElmTerm'), 'p_mw': p, 'q_mvar': p * 0.2, 'alimentador': 'F1'}
                       for n, p in nuevas])


def _prediccion(ora):
    funcion = getattr(oo, 'cargas_que_no_caben', None)
    assert funcion is not None, 'falta optimizacion_oraculo.cargas_que_no_caben (087:RF-76)'
    return funcion(ora)


def test_087_rf76_el_oraculo_dice_que_carga_no_cabe_cuanto_cabe_y_el_elemento():
    """087:RF-76 — una carga que sola no converge: es la que no cabe, con la parte que la red admite y la barra y el tramo
    que lo impiden; la pequeña no se culpa."""
    r = _prediccion(_oraculo([('Carga_G', 6.0), ('Carga_P', 0.1)]))
    assert r['culpables'] == ['Carga_G'] and r['criterio'] == 'solas' and not r['red_sin_cargas_no_converge']
    g = r['por_que']['Carga_G']
    assert g['alimentador'] == 'F1' and g['p_mw'] == 6.0 and g['sola_converge'] is False
    assert 0.3 < g['fraccion_que_cabe'] < 1.0
    assert g['barra'] == 'B' and g['tramo'] == 'T1' and g['u_pu'] < 0.95
    # Con todas cabiendo, nada que decir.
    assert _prediccion(_oraculo([('Carga_P', 0.1)])) is None


def test_087_rf76_si_ninguna_basta_las_mayores_hasta_que_converja():
    """087:RF-76 — cuatro cargas que caben solas y no basta quitar una: las mayores, de una en una, hasta converger."""
    r = _prediccion(_oraculo([('Carga_A', 1.6), ('Carga_B', 1.5), ('Carga_C', 1.4), ('Carga_D', 1.3)]))
    assert r['criterio'] == 'las_mayores' and r['culpables'] == ['Carga_A', 'Carga_B']
    assert all(r['por_que'][v]['sola_converge'] for v in r['culpables'])
    # Y el oráculo sin ellas converge: lo demás se elige sobre una red que converge.
    sin = oo.sin_las_cargas(_oraculo([('Carga_A', 1.6), ('Carga_B', 1.5), ('Carga_C', 1.4), ('Carga_D', 1.3)]),
                            r['culpables'])
    assert [c['variacion'] for c in sin.nuevas] == ['Carga_C', 'Carga_D']
    assert sin.medir([], len(sin.nuevas)).converge


def test_087_rf77_sin_cargas_tampoco_converge_es_la_red_de_partida():
    """087:RF-77 — si ni sin cargas nuevas converge, no se culpa a ninguna carga: es la red de partida."""
    r = _prediccion(_oraculo([('Carga_P', 0.1)], base_b_mw=8.0))
    assert r['red_sin_cargas_no_converge'] is True and r['culpables'] == []


# =========================================================================== DIgSILENT aísla (RF-77)
class _Variacion:
    def __init__(self, nombre, activas, terca=False):
        self.loc_name, self._activas, self.terca = nombre, activas, terca

    def Activate(self):
        if not self.terca:
            self._activas.add(self.loc_name)

    def Deactivate(self):
        self._activas.discard(self.loc_name)


class _App:
    """«Con proyecto» con cuatro cargas; converge si la potencia activa no pasa de ``limite`` (``None``: nunca)."""

    def __init__(self, potencias: dict[str, float], limite: float | None):
        self.activas: set[str] = set()
        self.variaciones = {n: _Variacion(n, self.activas) for n in potencias}
        for v in self.variaciones.values():
            v.Activate()
        self.potencias, self.limite = potencias, limite

    def GetActiveNetworkVariations(self):
        return [v for n, v in self.variaciones.items() if n in self.activas]

    def flujo(self, _app):
        total = sum(self.potencias[n] for n in self.activas)
        ok = self.limite is not None and total <= self.limite
        return ok, [] if ok else ['warn - Newton-Raphson Algorithm did not converge', MENSAJE]


POTENCIAS = {'Carga_SA_F1_x': 1.6, 'Carga_SB_F2_x': 1.5, 'Carga_SC_F3_x': 1.4, 'Carga_SD_F1_x': 1.3}


def test_087_rf77_digsilent_aisla_las_mayores_o_dice_que_es_la_red_de_partida():
    """087:RF-77 — ninguna sola lo rompe ni basta quitar una: con el orden de potencias, las mayores hasta que converja
    (no todas); si ni sin cargas converge, ninguna culpable y ``sin_cargas_converge`` falso. Todo queda activo."""
    import inspect

    casos = cargar_herramienta('casos_pf.py', 'casos_pf_rf77', tools_en_path=True)
    assert 'orden' in inspect.signature(casos.por_que_no_converge).parameters, 'falta el orden de potencias (087:RF-77)'
    caso = SimpleNamespace(loc_name='Con proyecto', Activate=lambda: None)
    orden = sorted(POTENCIAS, key=lambda n: -POTENCIAS[n])
    app = _App(POTENCIAS, limite=3.0)
    r = casos.por_que_no_converge(app, caso, app.flujo, FEEDERS, orden=orden)
    assert r['culpables'] == ['Carga_SA_F1_x', 'Carga_SB_F2_x'] and r['sin_cargas_converge'] is True
    assert r['de_alimentador'] == {'Carga_SA_F1_x': 'F1', 'Carga_SB_F2_x': 'F2'}
    assert MENSAJE in r['mensajes'] and app.activas == set(POTENCIAS)
    rota = _App(POTENCIAS, limite=None)
    r = casos.por_que_no_converge(rota, caso, rota.flujo, FEEDERS, orden=orden)
    assert r['sin_cargas_converge'] is False and r['culpables'] == [] and rota.activas == set(POTENCIAS)


def test_087_rf78_lo_apartado_vuelve_y_se_relee():
    """087:RF-78 — lo apartado para medir vuelve activo y se comprueba releyendo; la que no vuelve se dice en el informe."""
    obras = cargar_herramienta('obras_pf.py', 'obras_rf78', tools_en_path=True)
    assert hasattr(obras, 'devolver_y_releer') and hasattr(obras, 'avisar_no_devueltas'), 'falta la relectura (087:RF-78)'
    activas: set[str] = set()
    buena, terca = _Variacion('Carga_SB_F2_x', activas), _Variacion('Carga_SC_F3_x', activas, terca=True)
    app = SimpleNamespace(GetActiveNetworkVariations=lambda: [v for v in (buena, terca) if v.loc_name in activas])
    caso = SimpleNamespace(Activate=lambda: None)
    faltan = obras.devolver_y_releer(app, caso, [buena, terca])
    assert faltan == ['Carga_SC_F3_x'] and 'Carga_SB_F2_x' in activas
    informe: dict = {}
    obras.avisar_no_devueltas(informe, faltan)
    assert informe['no_devueltas'] == ['Carga_SC_F3_x'] and 'Carga_SC_F3_x' in informe['avisos'][0]
    assert obras.devolver_y_releer(app, caso, [buena]) == []


# =========================================================================== los ajustes del flujo no corrigen (RF-81)
def test_087_rf81_en_la_escalera_los_ajustes_del_flujo_no_cuentan(monkeypatch):
    """087:RF-81 — en la escalera, una obra con la que no converge queda inactiva aunque más iteraciones la hicieran
    converger: no se prueban los ajustes del flujo."""
    obras = cargar_herramienta('obras_pf.py', 'obras_rf81', tools_en_path=True)
    usados = []
    monkeypatch.setattr(obras, '_flujo_y_mensajes', lambda app: {'converged': False, 'mensajes': [MENSAJE]})
    monkeypatch.setattr(obras, '_con_ajustes_del_solver',
                        lambda app, fila, plan: usados.append(1) or ({'converged': True}, ['más iteraciones']))
    monkeypatch.setattr(obras, 'diagnostico', lambda *a, **k: {})
    monkeypatch.setattr(obras, 'Alimentadores', lambda *a, **k: None)
    monkeypatch.setattr(obras, 'cerrar_lo_abierto', lambda *a, **k: None)
    caso = SimpleNamespace(Activate=lambda: None)
    app = SimpleNamespace(GetRecordingStage=lambda: None)
    variacion = SimpleNamespace(Deactivate=lambda: usados.append('desactivada'))
    obra = SimpleNamespace(alimentador='F1')
    fila = {'flujo': {}, 'avisos': [], 'casos_activos': [], 'variacion': 'Obra_x'}
    obras._flujo_con_la_obra(app, None, {'con': caso}, obra, fila, variacion, 'con',
                             {'ajustes_solo_diagnostico': True})
    assert 1 not in usados and 'desactivada' in usados, usados
    assert not fila['casos_activos'] and any('no cuentan' in a for a in fila['avisos']), fila['avisos']


# =========================================================================== la web: primero los que no caben (RF-78 a RF-82)
class _Ctx:
    def __init__(self):
        self.textos = []

    def log(self, texto='', *_a, **_k):
        self.textos.append(texto)

    def check_cancel(self):
        pass


def _ws(tmp_path):
    for d in ('salida', 'out', 'planes'):
        (tmp_path / d).mkdir(exist_ok=True)
    return SimpleNamespace(root=tmp_path, out_dir=tmp_path / 'out', plans_dir=tmp_path / 'planes', obras_aplicadas=[])


def _aplicadas():
    rng = random.Random(3)
    return [{'sed': f'S{f}', 'alimentador': f, 'kw': 100.0 * (i + 1), 'variacion': f'Carga_S{f}_{f}_x',
             'lat': -14.0 + rng.uniform(-0.1, 0.1), 'lon': -75.0 - i} for i, f in enumerate(FEEDERS)]


def _escalera(monkeypatch, tmp_path, *, cumple_f2=True, sin_validar_f2=None, confirma=True):
    """El orquestador con el oráculo, DIgSILENT y la escalera de cada alimentador sustituidos: el oráculo dice que la
    carga de F2 no cabe en «Con proyecto»."""
    aplicadas = _aplicadas()
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [dict(c) for c in aplicadas])
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_retirar_obras', lambda *a, **k: None)
    monkeypatch.setattr(services, '_geografias_del_proyecto', lambda ws, project, fs: {})
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'Carpeta')
    monkeypatch.setattr(services, 'native_action_context', lambda ws_, p_, feeders, accion: {'feeders': list(feeders)})

    def seleccion(*_a, partida=None, **_k):
        assert partida is not None, 'el orquestador no comparte lo que no cabe con el oráculo (087:RF-76)'
        partida['oraculo_converge'] = False
        partida['oraculo'] = {'red_sin_cargas_no_converge': False, 'culpables': ['Carga_SF2_F2_x'], 'criterio': 'solas',
                              'por_que': {'Carga_SF2_F2_x': {'alimentador': 'F2', 'p_mw': 0.2, 'sola_converge': False,
                                                             'fraccion_que_cabe': 0.4, 'barra': 'F2_B9', 'u_pu': 0.81,
                                                             'tramo': 'F2_T3', 'carga_pct': 140.0}}}
        return {}

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    lecturas = []

    def guion(ws_, ctx, script, plan, *, nombre, args=(), **_k):
        lecturas.append(dict(plan))
        return 0, {'converge': confirma or 'Carga_SF2_F2_x' in (plan.get('apartar_variaciones') or []),
                   'variaciones_activas': [c['variacion'] for c in aplicadas]}, None

    monkeypatch.setattr(services, '_guion_pf', guion)
    hechos = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, cargas_activas=None, **k):
        f = feeders[0]
        hechos.append(('aplica' if aplicar else 'evalua', f))
        if f == 'F2' and sin_validar_f2:
            return {'alimentadores': [{'alimentador': f, 'partida': {'sin_validar': sin_validar_f2}}]}
        if f == 'F2' and not cumple_f2:
            return {'alimentadores': [{'alimentador': f, 'tabla': [{'nombre': 'terna', 'factible': False}]}]}
        return {'alimentadores': [{'alimentador': f, 'elegida': f'obra de {f}', 'aplicada': ['Obra'],
                                   'tabla': [{'nombre': f'obra de {f}', 'factible': True, 'costo_anual': 10.0}]}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: {'cumple': True})
    return hechos, lecturas


def test_087_rf78_el_alimentador_de_la_que_no_cabe_va_primero_y_su_obra_la_corrige(monkeypatch, tmp_path):
    """087:RF-77 / 087:RF-78 / 087:RF-82 — el oráculo dice que la carga de F2 no cabe: DIgSILENT confirma «Con proyecto» sin ella
    antes de ninguna escalera, F2 sube su escalera antes que F1 y su obra la corrige; el informe da por carga el
    elemento, lo que dijo DIgSILENT y el cambio físico."""
    hechos, lecturas = _escalera(monkeypatch, tmp_path)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert lecturas and lecturas[0]['apartar_variaciones'] == ['Carga_SF2_F2_x'], lecturas
    assert lecturas[0].get('ajustes_solo_diagnostico') is True
    assert hechos[0] == ('evalua', 'F2'), hechos
    assert any('confirma' in t and 'Carga_SF2_F2_x' in t for t in ctx.textos), ctx.textos
    (fila,) = r['no_caben']
    assert fila['variacion'] == 'Carga_SF2_F2_x' and fila['alimentador'] == 'F2'
    assert 'corregida' in fila['cambio'] and 'obra de F2' in fila['cambio']
    assert fila['elemento']['barra'] == 'F2_B9'
    assert any('F2_B9' in t and 'corregida' in t for t in ctx.textos), ctx.textos
    assert not r['sin_validar']


def test_087_rf79_la_que_ninguna_obra_corrige_va_a_la_set_nueva(monkeypatch, tmp_path):
    """087:RF-79 — si ninguna obra de F2 deja converger su carga, va a la SET nueva; nunca queda apartada."""
    _hechos, _lecturas = _escalera(monkeypatch, tmp_path, cumple_f2=False)
    r = services.escalera_por_alimentador(_ws(tmp_path), _Ctx(), 'P', FEEDERS)
    (fila,) = r['no_caben']
    assert 'SET nueva' in fila['cambio'], fila
    assert [c['sed'] for c in r['a_set_nueva']] == ['SF2']
    assert all('apartad' not in c['cambio'] for c in r['no_caben'])


def test_087_rf80_sin_poder_validar_no_se_miden_mas_escalones(monkeypatch, tmp_path):
    """087:RF-80 — la lectura de F2 dice que no puede validarse ninguna obra: no se miden sus demás escalones, no se
    aplica nada en él, sale en ``sin_validar`` y se sigue con los demás."""
    hechos, _lecturas = _escalera(monkeypatch, tmp_path, sin_validar_f2='la red de partida no converge')
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert [h for h in hechos if h[1] == 'F2'] == [('evalua', 'F2')], hechos
    assert r['sin_validar'] == ['F2'] and r['por_alimentador']['F2']['cumple'] is False
    assert ('aplica', 'F1') in hechos and ('aplica', 'F3') in hechos
    assert any('sin validar' in t and 'F2' in t for t in ctx.textos), ctx.textos


# =========================================================================== la lectura de un alimentador (RF-77, RF-78)
def test_087_rf78_la_escalera_aparta_solo_las_ajenas_para_medir(monkeypatch, tmp_path):
    """087:RF-77 / 087:RF-78 / 087:RF-81 — la lectura de F1 dice que «Con proyecto» no converge: DIgSILENT aísla la carga de F2,
    se relee con ella apartada, F1 mide y aplica con ella apartada (solo para medir) y sin ajustes del flujo."""
    from test_casos_por_anio import ANIO, _escalera_falsa

    def evaluar(nombre):
        return {'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'perdidas_kw': 10.0, 'motivos': []}

    services_, ws, ctx, planes, _aplicadas_, _apartadas = _escalera_falsa(
        tmp_path, monkeypatch, evaluar, {'bancos': 9000, 'nueva_terna': 40000, 'cambio_seccion': 30000},
        alimentadores=('F1', 'F2'))
    original = services_._guion_pf
    ejecutadas = []

    def guion(ws_, ctx_, script, plan, *, nombre, args=(), **k):
        rc, datos, rep = original(ws_, ctx_, script, plan, nombre=nombre, args=args, **k)
        if '--escalera-datos' in args:
            apartada = 'Carga_QF2_F2_x' in (plan.get('apartar_variaciones') or [])
            datos = {**datos, 'converge': apartada}
            if plan.get('diagnosticar_partida'):
                datos['partida'] = {'culpables': ['Carga_QF2_F2_x'], 'de_alimentador': {'Carga_QF2_F2_x': 'F2'},
                                    'sin_cargas_converge': True, 'mensajes': [MENSAJE]}
        return rc, datos, rep

    monkeypatch.setattr(services_, '_guion_pf', guion)
    previo = services_.obras_ejecutar

    def ejecutar(*a, apartar_variaciones=None, **k):
        ejecutadas.append(list(apartar_variaciones or []))
        return previo(*a, apartar_variaciones=apartar_variaciones, **k)

    monkeypatch.setattr(services_, 'obras_ejecutar', ejecutar)
    r = services_.obras_escalera(ws, ctx, 'P', ['F1'], anio_casos=ANIO, memo={})
    datos = [p for a, p in planes if '--escalera-datos' in a]
    assert any(p.get('diagnosticar_partida') for p in datos), datos
    assert 'Carga_QF2_F2_x' in datos[-1]['apartar_variaciones']
    medidas = [p for a, p in planes if '--escalera-datos' not in a]
    assert medidas and all('Carga_QF2_F2_x' in p['apartar_variaciones'] for p in medidas)
    assert all(p.get('ajustes_solo_diagnostico') is True for p in medidas)
    assert ejecutadas and all('Carga_QF2_F2_x' in e for e in ejecutadas), ejecutadas
    (f1,) = r['alimentadores']
    assert f1['partida']['apartadas_para_medir'] == ['Carga_QF2_F2_x'] and not f1['partida']['sin_validar']


# =========================================================================== el oráculo vuelve tras DIgSILENT (RF-88)
def test_087_rf88_el_oraculo_vuelve_cuando_digsilent_aisla_lo_que_impide_converger(monkeypatch, tmp_path):
    """087:RF-88 — Ica (2026-12-09): el oráculo no convergía ni sin las cargas nuevas porque la que lo impedía era de
    otra corrida; DIgSILENT la aisló, pero el oráculo ya se había rendido y todo se midió en DIgSILENT. Tras aislarla, el
    oráculo vuelve a leer la red sin ella."""
    _escalera(monkeypatch, tmp_path)
    llamadas = []

    def seleccion(*_a, partida=None, **_k):
        llamadas.append(sorted(partida.get('culpables') or {}))
        if len(llamadas) == 1:
            partida['oraculo_converge'] = False
            partida['oraculo'] = {'red_sin_cargas_no_converge': True, 'culpables': [], 'por_que': {}}
        return {}

    def comprobar(ws, ctx, project, f0, anio, partida, alimentador_de, orden_kw):
        partida.setdefault('culpables', {})['Carga_Previa_F2_y'] = 'F2'

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    monkeypatch.setattr(services, '_comprobar_partida', comprobar)
    ctx = _Ctx()
    services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert llamadas == [[], ['Carga_Previa_F2_y']], llamadas
    assert any('vuelve a leer' in t and 'Carga_Previa_F2_y' in t for t in ctx.textos), ctx.textos


def test_087_rf88_sin_culpables_aisladas_no_se_repite_el_oraculo(monkeypatch, tmp_path):
    """087:RF-88 — si DIgSILENT tampoco aísla ninguna carga (la red de partida no converge), no se relee."""
    _escalera(monkeypatch, tmp_path)
    llamadas = []

    def seleccion(*_a, partida=None, **_k):
        llamadas.append(1)
        partida['oraculo_converge'] = False
        partida['oraculo'] = {'red_sin_cargas_no_converge': True, 'culpables': [], 'por_que': {}}
        return {}

    def comprobar(ws, ctx, project, f0, anio, partida, alimentador_de, orden_kw):
        partida['red_no_converge'] = 'la red de partida no converge'

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    monkeypatch.setattr(services, '_comprobar_partida', comprobar)
    services.escalera_por_alimentador(_ws(tmp_path), _Ctx(), 'P', FEEDERS)
    assert llamadas == [1]


def test_087_rf88_la_lectura_del_oraculo_aparta_las_cargas_que_impiden_converger(monkeypatch, tmp_path):
    """087:RF-88 — la red que lee el oráculo es la que DIgSILENT confirmó que converge: sin las culpables."""
    planes = []

    class _Alto(Exception):
        pass

    def guion(ws_, ctx, script, plan, *, nombre, args=(), **_k):
        planes.append(dict(plan))
        raise _Alto

    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'carpeta_de', lambda ws, project: 'Carpeta')
    monkeypatch.setattr(services, 'native_action_context', lambda *a, **k: {})
    monkeypatch.setattr(services, '_fichas_sed_del_perfil', lambda: {})
    p = SimpleNamespace(tension_min_pu=0.95, cargabilidad_max_pct=100.0, semilla=1)
    comun = {'p': p, 'perfil': {}, 'lectura': {}, 'anio_casos': 2026}
    orden = [{'sed': 'S1', 'variacion': 'Carga_S1_F1_x', 'barra': 'B1', 'alimentador': 'F1'},
             {'sed': 'S2', 'variacion': 'Carga_Previa_F2_y', 'barra': 'B2', 'alimentador': 'F2'}]
    with pytest.raises(_Alto):
        services._preparar_oraculo(_ws(tmp_path), _Ctx(), 'P', ['F1', 'F2'], orden, comun,
                                   partida={'culpables': {'Carga_Previa_F2_y': 'F2'}})
    (plan,) = planes
    assert plan['apartar_variaciones'] == ['Carga_Previa_F2_y']
    assert [c['variacion'] for c in plan['nuevas']] == ['Carga_S1_F1_x']
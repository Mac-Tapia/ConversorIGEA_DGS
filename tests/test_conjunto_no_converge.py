"""La confirmación conjunta que no converge (spec 087, RF-70 a RF-73).

Nasca (2026-12-03): cada alimentador cumplía por separado, la confirmación conjunta de «Con proyecto» no convergía en
ninguno y la web empezó a rehacer la escalera de los 17; una sola carga nueva, puesta a 55 km de su alimentador, lo
rompía. Las pruebas usan dobles de DIgSILENT y nombres sintéticos.
"""
from __future__ import annotations

import pytest

import json
import random
from types import SimpleNamespace

from apoyo import cargar_herramienta

from convertersmartgrid.presentacion.web import services

FEEDERS = ['F1', 'F2', 'F3']


# =========================================================================== el guion: qué cargas lo rompen (RF-70)
class _Variacion:
    def __init__(self, nombre, activas):
        self.loc_name, self._activas = nombre, activas

    def Activate(self):
        self._activas.add(self.loc_name)

    def Deactivate(self):
        self._activas.discard(self.loc_name)


class _App:
    """Un «Con proyecto» con tres cargas nuevas, una por alimentador; el flujo no converge si la de ``mala`` está activa."""

    def __init__(self, mala: str):
        self.activas: set[str] = set()
        self.variaciones = [_Variacion(f'Carga_S{f}_{f}_20261203', self.activas) for f in FEEDERS]
        for v in self.variaciones:
            v.Activate()
        self.mala = mala
        self.flujos = 0

    def GetActiveNetworkVariations(self):
        return [v for v in self.variaciones if v.loc_name in self.activas]

    def flujo(self, _app):
        self.flujos += 1
        rota = any(self.mala in n for n in self.activas)
        return (not rota, ['DIgSILENT: el flujo de carga no converge en 25 iteraciones'] if rota else [])


def test_rf70_el_guion_aisla_las_cargas_que_rompen_el_conjunto_y_da_los_mensajes():
    """087:RF-70 — sin converger, cada carga sola y el caso sin cada una: la culpable, su alimentador y lo que dijo
    DIgSILENT; todas las variaciones quedan activas como estaban."""
    casos = cargar_herramienta('casos_pf.py', 'casos_pf_rf62', tools_en_path=True)
    funcion = getattr(casos, 'por_que_no_converge', None)
    assert funcion is not None, 'falta casos_pf.por_que_no_converge (087:RF-70)'
    app = _App('SF2')
    caso = SimpleNamespace(loc_name='Con proyecto', Activate=lambda: None)
    r = funcion(app, caso, app.flujo, FEEDERS)
    assert r['culpables'] == ['Carga_SF2_F2_20261203'] and r['alimentadores'] == ['F2']
    assert r['solas_que_no_convergen'] == ['Carga_SF2_F2_20261203']
    assert any('no converge' in m for m in r['mensajes'])
    assert app.activas == {v.loc_name for v in app.variaciones}
    # Si converge, nada que aislar.
    sana = _App('NINGUNA')
    assert funcion(sana, caso, sana.flujo, FEEDERS) is None and sana.flujos == 1


def test_rf70_la_conjunta_del_guion_lo_pide_cuando_no_converge():
    """087:RF-70 — la confirmación conjunta del guion de obras llama al aislamiento cuando el flujo no converge."""
    import inspect

    fuente = inspect.getsource(cargar_herramienta('obras_pf.py', 'obras_rf62', tools_en_path=True).evaluar)
    assert 'por_que_no_converge(' in fuente and "['no_converge']" in fuente


# =========================================================================== la web: la ronda solo donde hace falta
class _Ctx:
    def __init__(self):
        self.textos = []

    def log(self, texto='', *_a, **_k):
        self.textos.append(texto)

    def check_cancel(self):
        pass


def _no_converge(culpable_de: str, mensajes=('DIgSILENT: el flujo de carga no converge',)):
    """La conjunta que no converge: todos los alimentadores con motivos, y la carga que lo rompe."""
    return {'cumple': False, 'maxima': False, 'motivos': ['el flujo no converge'],
            'por_alimentador': {f: ['el flujo no converge'] for f in FEEDERS},
            'no_converge': {'culpables': [f'Carga_S{culpable_de}_{culpable_de}_x'], 'alimentadores': [culpable_de],
                            'solas_que_no_convergen': [f'Carga_S{culpable_de}_{culpable_de}_x'],
                            'basta_quitar_una_de': [f'Carga_S{culpable_de}_{culpable_de}_x'],
                            'mensajes': list(mensajes)}}


def _aplicadas(puntos: dict[str, tuple[float, float]]):
    return [{'sed': f'S{f}', 'alimentador': f, 'kw': 100.0, 'variacion': f'Carga_S{f}_{f}_x', 'lat': la, 'lon': lo}
            for f, (la, lo) in puntos.items()]


def _escalera_con(monkeypatch, tmp_path, conjuntas, aplicadas, geografias=None):
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: {})
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [dict(c) for c in aplicadas])
    monkeypatch.setattr(services, '_reponer_cargas_nuevas', lambda *a, **k: None)
    monkeypatch.setattr(services, '_retirar_obras', lambda *a, **k: None)
    monkeypatch.setattr(services, '_geografias_del_proyecto', lambda ws, project, fs: geografias or {})
    hechos = []

    def escalera(ws, ctx, project, feeders, *, aplicar=False, cargas_activas=None, **k):
        hechos.append(('aplica' if aplicar else 'evalua', feeders[0], bool(k.get('por_alternativas'))))
        return {'alimentadores': [{'alimentador': feeders[0], 'elegida': f'obra de {feeders[0]}', 'aplicada': ['Obra']}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)
    respuestas = list(conjuntas)
    monkeypatch.setattr(services, 'confirmar_conjunto', lambda *a, **k: respuestas.pop(0) if len(respuestas) > 1
                        else respuestas[0])
    return hechos


def _ws(tmp_path):
    for d in ('salida', 'out', 'planes'):
        (tmp_path / d).mkdir(exist_ok=True)
    return SimpleNamespace(root=tmp_path, out_dir=tmp_path / 'out', plans_dir=tmp_path / 'planes', obras_aplicadas=[])


def test_rf71_la_ronda_va_solo_al_alimentador_de_la_carga_que_lo_rompe(monkeypatch, tmp_path):
    """087:RF-70 / 087:RF-71 — la conjunta no converge y los tres salen con motivos; la ronda va solo a F2, el de la carga
    que lo rompe, y el registro da los mensajes de DIgSILENT."""
    rng = random.Random(7)
    puntos = {f: (-14.0 + rng.uniform(-0.1, 0.1), -75.0 - i) for i, f in enumerate(FEEDERS)}
    hechos = _escalera_con(monkeypatch, tmp_path, [_no_converge('F2'), {'cumple': True}], _aplicadas(puntos))
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    rondas = [h for h in hechos if h[0] == 'aplica' and h[2]]
    assert rondas == [('aplica', 'F2', True)], hechos
    assert any('el flujo no converge; lo rompen' in t and 'Carga_SF2_F2_x' in t for t in ctx.textos), ctx.textos
    assert any('no converge' in t and 'DIgSILENT' in t for t in ctx.textos)
    assert r['conjunto']['cumple']


def _geografia(tmp_path, nodos_de: dict[str, list[tuple[str, float, float]]]):
    datos = {'format': 'convertersmartgrid-geography-v1', 'feeder': 'SISTEMA_X', 'redes': ['r'],
             'nodes': {n: {'lat': la, 'lon': lo} for ns in nodos_de.values() for n, la, lo in ns},
             'alimentadores_de_nodo': {n: [f] for f, ns in nodos_de.items() for n, _a, _b in ns}}
    ruta = tmp_path / 'SISTEMA_X_geography.json'
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    return {f: (ruta, 'red unida') for f in nodos_de}


def _nodos(f, lat, lon, n=20):
    return [(f'{f}_N{i}', lat + 0.001 * i, lon + 0.0015 * i) for i in range(n)]


def test_rf71_la_carga_fuera_de_su_alimentador_se_corrige_sin_ronda(monkeypatch, tmp_path):
    """087:RF-71 / 004:RF-119 — la carga que lo rompe está a 55 km de su alimentador en la red unida: no hay ronda de
    obras para él; se dice la carga y el motivo y se pide corregirla."""
    base = {f: (-14.0, -75.0 - i) for i, f in enumerate(FEEDERS)}
    geos = _geografia(tmp_path, {f: _nodos(f, *base[f]) for f in FEEDERS})
    puntos = {**{f: (la + 0.0002, lo) for f, (la, lo) in base.items()}, 'F1': (base['F1'][0] + 0.5, base['F1'][1])}
    hechos = _escalera_con(monkeypatch, tmp_path, [_no_converge('F1')], _aplicadas(puntos), geos)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert not [h for h in hechos if h[0] == 'aplica' and h[2]], hechos
    corregir = r['por_alimentador']['F1'].get('corregir_carga') or {}
    assert corregir.get('sed') == 'SF1' and 'km de F1' in corregir.get('motivo', '')
    assert any('rompe la conjunta' in t and 'SF1' in t and 'corr' in t for t in ctx.textos), ctx.textos


def test_rf71_la_ampliacion_lejos_de_su_cliente_se_corrige_sin_ronda(monkeypatch, tmp_path):
    """087:RF-71 / 040:RF-16 — la que lo rompe es la ampliación de un cliente con otra carga en su alimentador, en otro
    punto: se pide ponerla en el punto de su cliente, sin ronda de obras."""
    base = {f: (-14.0, -75.0 - i) for i, f in enumerate(FEEDERS)}
    aplicadas = _aplicadas({f: (la + 0.0002, lo) for f, (la, lo) in base.items()})
    aplicadas.append({'sed': 'SU-100 a 400 kW-Cliente Nueve SRL-Lugar', 'alimentador': 'F3', 'kw': 300.0,
                      'variacion': 'Carga_SU-100_a_400_F3_x', 'lat': base['F3'][0] + 0.004, 'lon': base['F3'][1]})
    aplicadas.append({'sed': 'EMPRESA CLIENTE NUEVE S.R.L.', 'alimentador': 'F3', 'kw': 100.0,
                      'variacion': 'Carga_EMPRESA_CLIENTE_NUEVE_F3_x', 'lat': base['F3'][0] + 0.0001,
                      'lon': base['F3'][1]})
    conjunta = _no_converge('F3')
    conjunta['no_converge']['culpables'] = ['Carga_SU-100_a_400_F3_x']
    hechos = _escalera_con(monkeypatch, tmp_path, [conjunta], aplicadas, {})
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert not [h for h in hechos if h[0] == 'aplica' and h[2]], hechos
    corregir = r['por_alimentador']['F3'].get('corregir_carga') or {}
    assert corregir.get('sed', '').startswith('SU-100 a 400 kW') and 'Cliente Nueve' in corregir.get('motivo', '')


def test_rf72_la_carga_que_sola_no_converge_va_primero_y_no_se_da_por_cumplido(monkeypatch, tmp_path):
    """087:RF-72 — la aplicación dejó una carga que sola tampoco converge: su alimentador empieza por ella, y mientras la
    conjunta no converja «Con proyecto» no cumple."""
    rng = random.Random(11)
    puntos = {f: (-14.0 + rng.uniform(-0.1, 0.1), -75.0 - i) for i, f in enumerate(FEEDERS)}
    aplicadas = _aplicadas(puntos) + [{'sed': 'SF2B', 'alimentador': 'F2', 'kw': 50.0, 'variacion': 'Carga_SF2B_F2_x',
                                       'lat': puntos['F2'][0], 'lon': puntos['F2'][1] + 0.001}]
    ws = _ws(tmp_path)
    (tmp_path / 'salida' / 'cargas_pf_aplicacion_20261203_abc.json').write_text(json.dumps({
        'project': 'P', 'no_convergen_juntas': {'caso': 'Con proyecto', 'cargas': [c['variacion'] for c in aplicadas],
                                                'solas_que_no_convergen': ['Carga_SF2B_F2_x'],
                                                'basta_quitar_una_de': ['Carga_SF2B_F2_x']}}), encoding='utf-8')
    vistas = []
    hechos = _escalera_con(monkeypatch, tmp_path, [_no_converge('F2')], aplicadas)
    monkeypatch.setattr(services, '_seleccion_por_oraculo',
                        lambda ws_, ctx_, project, feeders, cargas, *a, **k: vistas.append(list(cargas)) or {})
    ctx = _Ctx()
    r = services.escalera_por_alimentador(ws, ctx, 'P', FEEDERS)
    de_f2 = [c['sed'] for c in vistas[0] if c['alimentador'] == 'F2']
    assert de_f2[0] == 'SF2B', vistas
    assert r['por_alimentador']['F2']['primera_carga'] == 'SF2B'
    assert r['por_alimentador']['F2']['cumple'] is False and not r['conjunto']['cumple']
    assert any('no cumple mientras la confirmación conjunta no converja' in t for t in ctx.textos), ctx.textos
    assert hechos


# =========================================================================== solo la conjunta (RF-73)
def test_rf73_solo_la_conjunta_desde_la_web_sin_evaluar_escaleras(monkeypatch, tmp_path):
    """087:RF-73 — «Con proyecto» con ``solo_conjunto``: confirma el sistema con las obras aprobadas y hace las rondas
    de RF-70 y RF-71, sin evaluar la escalera de ningún alimentador ni pasar por el oráculo."""
    from convertersmartgrid.presentacion.web import app as app_web

    assert 'solo_conjunto' in app_web.ObrasIn.model_fields
    rng = random.Random(5)
    puntos = {f: (-14.0 + rng.uniform(-0.1, 0.1), -75.0 - i) for i, f in enumerate(FEEDERS)}
    hechos = _escalera_con(monkeypatch, tmp_path, [_no_converge('F3'), {'cumple': True}], _aplicadas(puntos))
    oraculo = []
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *a, **k: oraculo.append(1) or {})
    ctx = _Ctx()
    r = services.con_proyecto_optimizar(_ws(tmp_path), ctx, 'P', FEEDERS, solo_conjunto=True)
    assert hechos == [('aplica', 'F3', True)] and not oraculo, hechos
    assert r['conjunto']['cumple'] and r.get('solo_conjunto') is True


def test_rf73_sistema_web_pide_solo_la_conjunta_tras_aplicar_el_libro(tmp_path, monkeypatch):
    """087:RF-73 — `tools/sistema_web.py --solo-conjunto`: vuelve a aplicar el libro de cargas nuevas y pide a la web
    solo la confirmación conjunta."""
    herramienta = cargar_herramienta('sistema_web.py', 'sistema_web_rf65', tools_en_path=True)
    hechos = []

    class Web:
        def __init__(self, *a, **k):
            pass

        def get(self, ruta, **kw):
            return {'jobs': []}

        def post(self, ruta, json=None, **kw):
            hechos.append(('post', ruta, json))
            return {'id': 'J', 'status': 'queued'}

        def esperar(self, trabajo, limite_s=0):
            return {'id': trabajo['id'], 'status': 'done', 'result': {'conjunto': {'cumple': True}}}

    monkeypatch.setattr(herramienta, 'Web', Web)
    monkeypatch.setattr(herramienta, 'otro_guion_del_espacio', lambda espacio: None)
    monkeypatch.setattr(herramienta, 'sin_calibracion_valida', lambda proyecto, alimentadores: {})   # 022:RF-111
    monkeypatch.setattr(herramienta, 'aplicar_cargas_nuevas', lambda web, p, f, libro: hechos.append(('cargas', p)) or 0)
    import inspect

    assert '--solo-conjunto' in inspect.getsource(herramienta.main), 'falta --solo-conjunto (087:RF-73)'
    herramienta._RESUMEN[:] = []
    (tmp_path / 'libro.xlsx').write_bytes(b'')          # 004:RF-142: el libro tiene que existir
    rc = herramienta.main(['--espacio', 'E', '--zonal', 'Z', '--demanda-dir', str(tmp_path), '--sin-diagnostico', '--con-proyecto', 'F1',
                           'F2', '--proyecto', 'P', '--cargas-nuevas', str(tmp_path / 'libro.xlsx'), '--solo-conjunto'])
    assert rc == 0, hechos
    assert hechos[0] == ('cargas', 'P')
    (_post, ruta, cuerpo), = [h for h in hechos if h[0] == 'post']
    assert ruta == '/pf/obras/con-proyecto' and cuerpo['solo_conjunto'] is True and cuerpo['feeders'] == ['F1', 'F2']


@pytest.fixture(autouse=True)
def _sin_cambios_a_mano(monkeypatch):
    """118:RF-74 — estas pruebas son de la escalera: el operador no puso nada a mano en «Con proyecto»."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *a, **k: {})

"""087:RF-62 a RF-69 — el oráculo, tan preciso que DIgSILENT solo verifique la obra (card oraculo-precision-087).

Pisco (2026-12-03): el diagnóstico de solo lectura del oráculo halló cuatro fallos, por orden de peso:

- A. El conjunto del modelo de obras guardaba como «cumple» la variante elegida y no la factible, con las que no se
  aplicaron y con repeticiones (RF-62 a RF-65).
- B. La Q de cada nodo ya es neta de sus bancos (045:RF-3) y el resolvedor los volvía a sumar: en el grafo de Pisco el
  sesgo de tensión frente a DIgSILENT era de +0,035 p.u. (RF-66).
- C. La corrección con lo medido (098:RF-30) tomaba la caída desde 1,0 p.u. con fuentes entre 1,013 y 1,047, se
  quedaba en su tope de 3,0 en 349 de las 487 barras que corregía y no tocaba la carga de las líneas (RF-67, RF-68).
- D. Lo guardado no explicaba el rechazo: la tensión mínima era la de todo el sistema y el motivo no quedaba (RF-69).

Redes sintéticas cuya respuesta se conoce; sin DIgSILENT.
"""
from __future__ import annotations

import json

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra, sistema_de
from convertersmartgrid.aplicacion.escalera_optima import Parametros, Variante
from convertersmartgrid.dominio import modelo_obras as mo
from convertersmartgrid.presentacion.web import services

PREFIJO = 'Red:\\P087\\'


def _id(nombre: str, clase: str = 'ElmTerm') -> str:
    return f'{clase}:{PREFIJO}{nombre}.{clase}'


def _p(**kw) -> Parametros:
    base = dict(cumplimiento=0.95, sorteos=4, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                max_variantes=40, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                cargabilidad_max_pct=100.0)
    base.update(kw)
    return Parametros(**base)


def _linea(a: str, b: str, r: float, x: float, inom_ka: float = 0.2) -> dict:
    return {'id': _id(f'L{a}{b}', 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(a), 'hasta': _id(b),
            'r_ohm': r, 'x_ohm': x, 'inom_ka': inom_ka, 'largo_km': 1.0, 'cerrada': True}


# =========================================================================== A: la etiqueta del modelo de obras
def _v(nombre: str) -> Variante:
    return Variante(nombre, ('bancos',), [{'clase': 'condensador', 'barra': 'B12', 'q_kvar': 300.0}], {'bancos': 1.0})


def _tanda_medida():
    """Una tanda de DIgSILENT: v0 y v1 factibles, v1 la elegida; v2 no cumple; v3 no se aplicó; v0 llega dos veces."""
    tanda = [_v('v0'), _v('v1'), _v('v2'), _v('v3')]
    fila = {'elegida': 'v1', 'tabla': [
        {'nombre': 'v0', 'factible': True, 'motivo': ''},
        {'nombre': 'v1', 'factible': True, 'motivo': ''},
        {'nombre': 'v2', 'factible': False, 'motivo': 'no cumple con la máxima: la carga nueva en B12 queda a 0.93 p.u.'},
        {'nombre': 'v0', 'factible': True, 'motivo': ''},
        {'nombre': 'v3', 'factible': False, 'no_aplicada': True, 'motivo': 'no se aplicó donde se mide'}]}
    e = {'tabla': [{'nombre': 'v0', 'cumple': True, 'v_min': 0.94, 'v_min_juzgadas': 0.96, 'motivos': []},
                   {'nombre': 'v1', 'cumple': True, 'v_min': 0.94, 'v_min_juzgadas': 0.97, 'motivos': []},
                   {'nombre': 'v2', 'cumple': False, 'v_min': 0.93, 'v_min_juzgadas': 0.94,
                    'motivos': ['la carga nueva en B12 queda a 0.94 p.u.', 'LNE_77 pasa al 104 %']}]}
    return fila, tanda, e


def test_087_rf62_la_etiqueta_es_la_factible_y_no_la_elegida():
    """087:RF-62 — Pisco (2026-12-03): con dos factibles en la tanda y una elegida, el modelo aprendía que la otra
    factible «no cumple». Las dos factibles llevan True y la que no cumple, False."""
    filas = services._variantes_medidas('P', 'F1', *_tanda_medida())
    assert [f['cumple'] for f in filas] == [True, True, False]


def test_087_rf63_sin_las_no_aplicadas_ni_repetidas():
    """087:RF-63 — la que no se aplicó donde se mide no es un resultado, y una variante cuenta una vez."""
    filas = services._variantes_medidas('P', 'F1', *_tanda_medida())
    assert len(filas) == 3


def test_087_rf64_guarda_la_elegida_y_los_motivos_sin_nombres():
    """087:RF-64 — si fue la elegida y por qué no cumplió en el oráculo y en DIgSILENT, en clases sin nombres de barra
    ni de tramo."""
    filas = services._variantes_medidas('P', 'F1', *_tanda_medida())
    assert [f.get('elegida') for f in filas] == [False, True, False]
    assert filas[2].get('motivo_digsilent') == ['tension_carga_nueva']
    assert filas[2].get('motivo_oraculo') == ['cargabilidad', 'tension_carga_nueva']
    assert filas[0].get('motivo_oraculo') == [] and filas[0].get('motivo_digsilent') == []
    texto = json.dumps(filas, ensure_ascii=False)
    assert 'B12' not in texto and 'LNE_77' not in texto and 'v1' not in texto


def _filas_antiguas(sistemas: int = 3) -> list[dict]:
    """Filas como las del fichero antes de RF-62: sin ``etiqueta`` y con un modelo que se aprende (supera al costo)."""
    filas = []
    for s in range(sistemas):
        for g in range(6):
            for i in range(8):
                rasgos = {k: 0.0 for k in mo.RASGOS}
                rasgos.update(km_terna=float(i), costo_anual=10.0 + i)
                filas.append({'sistema': f'S{s}', 'grupo': f'S{s}/G{g}', 'rasgos': rasgos, 'cumple': i >= 6})
    return filas


def test_087_rf65_las_filas_con_la_etiqueta_antigua_no_entrenan():
    """087:RF-65 — mientras el modelo no se reentrene con la etiqueta buena, no se usa, aunque las filas viejas
    pasaran la puerta de 087:RF-19."""
    r = mo.entrenar(_filas_antiguas(), 3)
    assert not r['pasa'] and r['modelo'] is None and 'etiqueta' in r['motivo']


def test_087_rf65_el_registro_dice_por_que_no_se_usa(monkeypatch, tmp_path):
    """087:RF-65 — el Registro del trabajo dice que hay filas con la etiqueta antigua y que no cuentan."""
    ruta = tmp_path / 'variantes_medidas.jsonl'
    mo.anadir(ruta, _filas_antiguas())
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: {})
    textos: list[str] = []

    class _Ctx:
        def log(self, t):
            textos.append(t)

    assert services._modelo_de_obras(_Ctx()) is None
    assert any('Modelo de obras sin usar' in t and 'etiqueta antigua' in t for t in textos), textos


def test_087_rf65_con_la_etiqueta_nueva_el_modelo_sigue_su_puerta():
    """087:RF-65 — las filas nuevas (las de ``fila_medida``) entrenan como antes y pasan la puerta de 087:RF-19."""
    filas = [mo.fila_medida(f['sistema'], f['grupo'], f['rasgos'], f['cumple']) for f in _filas_antiguas()]
    r = mo.entrenar(filas, 3)
    assert r['pasa'] and r['modelo'] is not None


# =========================================================================== B: los bancos, una sola vez
def _grafo_banco(*, banco: bool) -> dict:
    """S (1,0 p.u.) – A, con 0,4 MW y 0,1 Mvar de carga en A; con ``banco``, 0,6 Mvar de banco en A (Q neta −0,5)."""
    nodos = {_id('S'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A'): {'kv': 10.0, 'p_mw': 0.4, 'q_mvar': 0.1 - 0.6, 'fuente': False}}
    if banco:
        nodos[_id('A')].update(banco_q_mvar=0.6, carga_q_mvar=0.1, carga_p_mw=0.4)
    return {'nodos': nodos, 'ramas': [_linea('S', 'A', 1.0, 2.0)]}


def test_087_rf66_el_banco_cuenta_una_vez_como_en_la_fisica():
    """087:RF-66 — la tensión del oráculo es la del flujo del grafo tal cual (``muestra``: carga bruta y banco como
    admitancia), no la de la Q neta más el banco otra vez."""
    g = _grafo_banco(banco=True)
    m = muestra(g)
    exacta = float(sistema_de(m).resolver(m.s_carga).v[m.ids.index(_id('A'))])
    assert oo.Oraculo(g, []).medir([], 0).u['A'] == pytest.approx(exacta, abs=1e-9)


def test_087_rf66_con_banco_igual_que_con_la_q_neta_sin_banco():
    """087:RF-66 — el nodo con su banco da la misma tensión que el mismo nodo con esa Q y sin banco: solo cambia que el
    banco va con |V|², milésimas de p.u. Contado dos veces, subía 0,012 p.u."""
    con = oo.Oraculo(_grafo_banco(banco=True), []).medir([], 0).u['A']
    sin = oo.Oraculo(_grafo_banco(banco=False), []).medir([], 0).u['A']
    assert abs(con - sin) < 1e-3


def test_087_rf66_el_factor_de_demanda_no_escala_el_banco():
    """087:RF-66 — en un sorteo o en valle la carga se escala y el banco no (``escalar_nodo``)."""
    g = _grafo_banco(banco=True)
    gm = {'nodos': {n: dict(d) for n, d in g['nodos'].items()}, 'ramas': g['ramas']}
    gm['nodos'][_id('A')].update(p_mw=0.2, q_mvar=0.05 - 0.6, carga_p_mw=0.2, carga_q_mvar=0.05)
    m = muestra(gm)
    exacta = float(sistema_de(m).resolver(m.s_carga).v[m.ids.index(_id('A'))])
    assert oo.Oraculo(g, []).medir([], 0, 0.5).u['A'] == pytest.approx(exacta, abs=1e-9)


# =========================================================================== C: la corrección con lo medido
FUENTE_PU = 1.04
CADENA = ('A', 'B', 'C', 'D')


def _grafo_cadena(escala: float = 1.0) -> dict:
    """S a 1,04 p.u. y la troncal S–A–B–C–D, con 0,5 MW y 0,15 Mvar por barra por ``escala``."""
    nodos = {_id('S'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': FUENTE_PU}}
    for n in CADENA:
        nodos[_id(n)] = {'kv': 10.0, 'p_mw': 0.5 * escala, 'q_mvar': 0.15 * escala, 'fuente': False}
    ramas = [_linea(a, b, 1.0, 0.8) for a, b in zip(('S',) + CADENA[:-1], CADENA, strict=True)]
    return {'nodos': nodos, 'ramas': ramas}


def _verdad(escala_lectura: float = 1.5, factor: float = 1.0):
    """Lo que «mide DIgSILENT»: la misma red con 1,5 veces la carga (la fase más cargada de un flujo desequilibrado)."""
    return oo.Oraculo(_grafo_cadena(escala_lectura), []).medir([], 0, factor)


def _oraculo_con_lectura(escala_lectura: float = 1.5):
    verdad = _verdad(escala_lectura)
    g = _grafo_cadena()
    g['nodos'][_id('S')]['u_medida'] = FUENTE_PU
    for n in CADENA:
        g['nodos'][_id(n)]['u_medida'] = verdad.u[n]
    return oo.Oraculo(g, []), verdad


def test_087_rf67_la_correccion_toma_la_caida_desde_su_fuente():
    """087:RF-67 — Pisco (2026-12-03): fuentes entre 1,013 y 1,047 p.u.; con la caída desde 1,0, la barra a más de 1,0
    no se corregía. Con la fuente a 1,04, tras corregir el oráculo da lo medido con menos de 0,005 p.u. de error."""
    ora, verdad = _oraculo_con_lectura()
    corregida = ora.medir([], 0)
    errores = {n: abs(corregida.u[n] - verdad.u[n]) for n in CADENA}
    assert max(errores.values()) < 0.005, errores


def test_087_rf67_la_correccion_vale_con_otra_demanda():
    """087:RF-67 — la proporción de la caída se conserva con otra demanda (un sorteo al 70 %): sigue por debajo de
    0,005 p.u. frente a la misma lectura con esa demanda."""
    ora, _ = _oraculo_con_lectura()
    verdad = _verdad(factor=0.7)
    corregida = ora.medir([], 0, 0.7)
    errores = {n: abs(corregida.u[n] - verdad.u[n]) for n in CADENA}
    assert max(errores.values()) < 0.005, errores


def test_087_rf67_sin_tope_que_deje_la_barra_lejos_de_lo_medido():
    """087:RF-67 — una lectura con tres veces y media la carga: la proporción pasa de 3, el tope de antes, y la barra
    tiene que quedar igual en lo medido."""
    ora, verdad = _oraculo_con_lectura(3.5)
    corregida = ora.medir([], 0)
    assert max(abs(corregida.u[n] - verdad.u[n]) for n in CADENA) < 0.005


def test_087_rf68_la_carga_de_las_lineas_tambien_se_corrige():
    """087:RF-68 — si la caída medida es 1,5 veces la del oráculo, la corriente de la fase que la causa también: la
    carga de cada línea corregida queda a menos del 5 % de la medida."""
    ora, verdad = _oraculo_con_lectura()
    corregida = ora.medir([], 0)
    rel = {t: abs(corregida.carga[t] - verdad.carga[t]) / verdad.carga[t] for t in verdad.carga}
    assert rel and max(rel.values()) < 0.05, rel


# =========================================================================== D: lo que explica el rechazo
def _grafo_dos_ramas() -> dict:
    """S–A–B con la carga nueva en B, cercana; S–A–C con una carga grande lejos: C es la barra más baja del sistema."""
    nodos = {_id('S'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.03, 'fuente': False},
             _id('B'): {'kv': 10.0, 'p_mw': 0.3, 'q_mvar': 0.09, 'fuente': False},
             _id('C'): {'kv': 10.0, 'p_mw': 1.5, 'q_mvar': 0.45, 'fuente': False}}
    ramas = [_linea('S', 'A', 0.3, 0.3), _linea('A', 'B', 0.3, 0.3), _linea('A', 'C', 3.0, 2.0)]
    return {'nodos': nodos, 'ramas': ramas}


NUEVA_B = {'variacion': 'C_B', 'nodo': _id('B'), 'p_mw': 0.2, 'q_mvar': 0.06, 'alimentador': 'F1', 'barra': 'B'}


def test_087_rf69_la_tension_minima_de_las_barras_juzgadas():
    """087:RF-69 — la tensión mínima de las barras que juzga el criterio, aparte de la de todo el sistema."""
    ora = oo.Oraculo(_grafo_dos_ramas(), [NUEVA_B])
    e = ora.evaluar([], 1, _p(), alimentador='F1')
    medida = ora.medir([], 1)
    assert e.get('v_min_juzgadas') == pytest.approx(medida.u['B'], abs=1e-12)
    assert e['v_min'] < e['v_min_juzgadas']


def test_087_rf69_la_tabla_del_oraculo_y_los_rasgos_la_llevan():
    """087:RF-69 — la tabla de la elección la lleva por variante, y los rasgos del modelo de obras también."""
    ora = oo.Oraculo(_grafo_dos_ramas(), [NUEVA_B])
    banco = Variante('banco', ('bancos',), [{'clase': 'condensador', 'barra': 'B', 'q_kvar': 150.0}], {'bancos': 1.0})
    a = oo.Alimentador('F1', [banco], lambda v, _perd: 1.0)
    fila = oo.elegir_para_k(ora, [a], 1, _p(), evaluaciones_bayes=0, pareto=False, permutaciones=0)['F1']['tabla'][0]
    assert fila.get('v_min_juzgadas') is not None and fila['v_min_juzgadas'] > fila['v_min']
    r = mo.rasgos_de(banco, fila)
    assert r.get('v_min_juzgadas') == pytest.approx(fila['v_min_juzgadas'])
    assert set(r) == set(mo.RASGOS)

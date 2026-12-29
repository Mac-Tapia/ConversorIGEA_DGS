"""Spec 082, RF-19 a RF-23: el gemelo calcula por fases cuando su grafo trae las letras.

Pisco (2026-12-03): 1 057 ramas de una o dos fases y DIgSILENT, desequilibrado, daba el doble de caída que el oráculo de
obras, equilibrado. Las pruebas comparan con la fórmula de la caída por fases (Kersting, cap. 6) y con OpenDSS nativo, no
con el propio motor.
"""
from __future__ import annotations

import re

import numpy as np
import pytest

from convertersmartgrid.adaptadores.digital_twin import flujo_fases as ff
from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.digital_twin.oraculo import S_BASE, muestra, sistema_de
from convertersmartgrid.dominio.fases_grafo import letras_de_barras, letras_de_carga, potencia_por_fase

KV = 10.0


def _pgm():
    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')


def _nodo(letras='ABC', p=0.0, q=0.0, fases=None, **extra):
    d = {'kv': KV, 'p_mw': p, 'q_mvar': q, 'letras': letras, **extra}
    if fases:
        d['carga_fases_mw'] = {k: v[0] for k, v in fases.items()}
        d['carga_fases_mvar'] = {k: v[1] for k, v in fases.items()}
    return d


def _linea(i, a, b, letras, r=1.0, x=1.0, r0=3.0, x0=3.0):
    return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': r, 'x_ohm': x,
            'r0_ohm': r0, 'x0_ohm': x0, 'inom_ka': 0.2, 'letras': letras, 'fases': len(letras)}


def test_082_rf19_letras_desde_las_barras_trifasicas():
    """082:RF-19 — una línea de la fase B sale de la barra trifásica por su it2p y su barra 1PH toma la B; un
    monofásico con la alta en D entre B y C deja su baja con esas dos letras."""
    barras = {'s': 3, 'm': 1, 'x': 2, 'bt': 1}
    ramas = [{'id': 'l1', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'm', 'n': 1, 'it2p_desde': [1], 'it2p_hasta': [0]},
             {'id': 'l2', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'x', 'n': 2, 'it2p_desde': [2, 0],
              'it2p_hasta': [0, 1]},
             {'id': 't', 'clase': 'ElmTr2', 'desde': 'x', 'hasta': 'bt', 'n': 1, 'conexion_alta': 'D',
              'it2p_desde': [0, 1], 'it2p_hasta': [0]}]
    letras, de_rama = letras_de_barras(barras, ramas)
    assert letras == {'s': 'ABC', 'm': 'B', 'x': 'AC', 'bt': 'AC'}
    assert de_rama == {'l1': 'B', 'l2': 'AC', 't': 'AC'}
    assert letras_de_carga('ABC', 3, [2], 1) == 'C'
    assert letras_de_carga('AC', 1, [0], 1) == 'AC'          # la baja de un monofásico: sus letras de media


def test_082_rf19_potencia_de_cada_fase():
    """082:RF-19 — desequilibrada, las de plinir/s/t; si no, la total por igual en sus fases."""
    assert potencia_por_fase(0.3, 0.0, 'ABC', [(0.1, 0.0), (0.2, 0.0), (0.0, 0.0)]) == {
        'A': (0.1, 0.0), 'B': (0.2, 0.0), 'C': (0.0, 0.0)}
    assert potencia_por_fase(0.2, 0.1, 'BC') == {'B': (0.1, 0.05), 'C': (0.1, 0.05)}


def test_082_rf19_la_lectura_deja_letras_y_carga_por_fase():
    """082:RF-19 — la lectura de DIgSILENT pone letras en barras y ramas y la carga en sus fases; con el doble de pruebas,
    todo trifásico y equilibrado, el oráculo sigue equilibrado (no gasta el flujo por fases)."""
    import fake_pf
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('digital_twin_snapshot_pf.py', 'digital_twin_snapshot_guion', tools_en_path=True)
    nodos = {b: {'kv': KV} for b in ('s', 'm', 'bt')}
    ramas = [{'id': 'l', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'm', 'fases': 1.0, 'it2p_desde': [2, 1, 2],
              'it2p_hasta': [0, 1, 2]},
             {'id': 't', 'clase': 'ElmTr2', 'desde': 'm', 'hasta': 'bt', 'fases': 1.0, 'conexion': ['YN', 'YN'],
              'it2p_desde': [0, 1, 2], 'it2p_hasta': [0, 1, 2]}]
    cargas = [('bt', 0.05, 0.01, None, 1, [0, 1, 2]), ('s', 0.3, 0.0, [(0.1, 0.0), (0.2, 0.0), (0.0, 0.0)], 3, [0, 1, 2])]
    sin = guion._letras_de_fase(nodos, {'s': 3, 'm': 1, 'bt': 1}, ramas, cargas)
    assert sin == 0
    assert [nodos[b]['letras'] for b in ('s', 'm', 'bt')] == ['ABC', 'C', 'C']
    assert ramas[0]['letras'] == 'C' and ramas[1]['letras'] == 'C'
    assert nodos['bt']['carga_fases_mw'] == {'C': 0.05}
    assert nodos['s']['carga_fases_mw'] == {'A': 0.1, 'B': 0.2, 'C': 0.0}

    from apoyo import contexto_nativo

    app = fake_pf.proyecto(alimentadores=('F1', 'F2'), cargas_por_alim=3, bt=True, flujo=True)
    app.carpetas['study'].CreateObject('IntCase', 'Con proyecto')
    plan = {'project': 'P', 'feeders': ['F1', 'F2'], 'case': 'con_proyecto',
            'native_action_context': contexto_nativo('P', ['F1', 'F2'], 'obras_ejecutar')}
    lectura, rc = guion.ejecutar(app, plan)
    assert rc == 0, lectura
    grafo = lectura['topologia']['grafo']
    assert all(d['letras'] == 'ABC' for d in grafo['nodos'].values())
    assert grafo['alcance_fisico']['barras_sin_letras'] == 0
    assert any(d['carga_fases_mw'] for d in grafo['nodos'].values())
    assert muestra(grafo).fases is None and muestra(grafo).aviso_fases is None


def test_082_rf20_grafo_viejo_equilibrado_con_aviso():
    """082:RF-20 — un grafo con el número de fases y sin letras se calcula como antes, y lo dice."""
    grafo = {'nodos': {'s': {'kv': KV, 'fuente': True, 'v_pu': 1.0}, 'b': {'kv': KV, 'p_mw': 0.1, 'q_mvar': 0.0}},
             'ramas': [{'id': 'l', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'b', 'r_ohm': 1, 'x_ohm': 1, 'fases': 1.0}]}
    m = muestra(grafo)
    assert m.fases is None and 'equilibrado' in m.aviso_fases
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    assert sol.convergio and sol.v_fases is None


def _red_monofasica(z0_ohm):
    grafo = {'nodos': {'s': _nodo(fuente=True, v_pu=1.0),
                       'b': _nodo('A', p=0.01, fases={'A': (0.01, 0.0)})},
             'ramas': [_linea('l', 's', 'b', 'A', r0=z0_ohm, x0=z0_ohm)]}
    equilibrado = {'nodos': {'s': {'kv': KV, 'fuente': True, 'v_pu': 1.0}, 'b': {'kv': KV, 'p_mw': 0.01, 'q_mvar': 0.0}},
                   'ramas': [dict(_linea('l', 's', 'b', 'ABC'), fases=3)]}
    return grafo, equilibrado


@pytest.mark.parametrize('z0_ohm', (1.0, 3.0))
def test_082_rf21_tramo_monofasico_cae_2_mas_z0_entre_z1_veces(z0_ohm):
    """082:RF-21 — la carga de una fase sola cae (2 + Z0/Z1) veces lo que cae repartida en tres (Kersting, cap. 6)."""
    _pgm()
    grafo, equilibrado = _red_monofasica(z0_ohm)
    m, me = muestra(grafo), muestra(equilibrado)
    assert m.fases is not None and me.fases is None
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    ref = sistema_de(me).resolver(me.s_carga)
    b = m.ids.index('b')
    assert sol.convergio and sol.v_fases is not None
    razon = (1.0 - sol.v_fases[b, 0]) / (1.0 - ref.v[b])
    assert razon == pytest.approx(2.0 + z0_ohm / 1.0, rel=0.01)
    assert sol.v[b] == pytest.approx(sol.v_fases[b, 0])        # 082:RF-22: v es la mínima de sus fases presentes


def test_082_rf22_corriente_de_la_fase_mas_cargada():
    """082:RF-22 — la rama se juzga por la corriente de su fase: tres veces la equilibrada si toda va en una."""
    _pgm()
    grafo, equilibrado = _red_monofasica(1.0)
    m, me = muestra(grafo), muestra(equilibrado)
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    ref = sistema_de(me).resolver(me.s_carga)
    i_eq = sistema_de(me).corrientes(ref)[0]                  # las dos en p.u. de la base del gemelo
    assert sol.i_ramas[0] == pytest.approx(3.0 * i_eq, rel=0.01)


def _dss_nativo(grafo):
    """La misma red en OpenDSS con sus líneas de una y dos fases de verdad (``phases=1``, ``phases=2``)."""
    mf._rutas_de_dependencias()
    dss = pytest.importorskip('dss').DSS
    fase = {'A': '1', 'B': '2', 'C': '3'}
    orden = ['clear', f'new circuit.c bus1=s.1.2.3 basekv={KV} pu=1 phases=3 r1=1e-7 x1=1e-7 r0=1e-7 x0=1e-7']
    for r in grafo['ramas']:
        nodos = '.' + '.'.join(fase[x] for x in r['letras'])
        # La matriz de fases de Kersting (cap. 4): propia (2·Z1 + Z0)/3 y mutua (Z0 − Z1)/3. Con ``r1``/``x1`` una línea de
        # una fase de OpenDSS toma Z1 como su impedancia y deja fuera la vuelta por tierra (medido aquí: 1,57 veces menos).
        z1, z0 = complex(r['r_ohm'], r['x_ohm']), complex(r['r0_ohm'], r['x0_ohm'])
        zs, zm = (2 * z1 + z0) / 3, (z0 - z1) / 3
        k = len(r['letras'])
        filas = [[zs if i == j else zm for j in range(i + 1)] for i in range(k)]
        rm = ' | '.join(' '.join(f'{z.real:.9g}' for z in fila) for fila in filas)
        xm = ' | '.join(' '.join(f'{z.imag:.9g}' for z in fila) for fila in filas)
        cm = ' | '.join(' '.join('0' for _ in fila) for fila in filas)
        orden.append(f"new line.{r['id']} bus1={r['desde']}{nodos} bus2={r['hasta']}{nodos} phases={k} "
                     f"length=1 units=none rmatrix=[{rm}] xmatrix=[{xm}] cmatrix=[{cm}]")
    for n, d in grafo['nodos'].items():
        for letra, p in (d.get('carga_fases_mw') or {}).items():
            q = d['carga_fases_mvar'][letra]
            orden.append(f'new load.{n}{letra} bus1={n}.{fase[letra]} phases=1 kv={KV / 3 ** 0.5} model=1 '
                         f'kw={p * 1000} kvar={q * 1000} vminpu=0.5 vmaxpu=2')
    orden += [f'set voltagebases=[{KV}]', 'calcvoltagebases', 'solve mode=snap']
    dss.Text.Commands(orden)
    c = dss.ActiveCircuit
    assert c.Solution.Converged
    # En voltios y llevada a p.u. aquí: todas las barras son de la misma tensión. (El nombre de la propiedad en p.u.
    # contiene una de las señales de la 106:RF-6 y haría esperar este fichero al turno de la tarjeta de la máquina.)
    base_v = KV * 1000.0 / 3 ** 0.5
    v = {}
    for nombre, voltios in zip(c.AllNodeNames, c.AllBusVmag, strict=True):
        barra, k = nombre.split('.')
        v[(barra, 'ABC'[int(k) - 1])] = voltios / base_v
    return v


def test_082_rf23_igual_que_opendss_con_ramas_de_una_y_dos_fases():
    """082:RF-23 — con ramas de una y dos fases, cada fase a 0,005 p.u. o menos de OpenDSS."""
    _pgm()
    grafo = {'nodos': {'s': _nodo(fuente=True, v_pu=1.0),
                       'm': _nodo('ABC', p=0.9, q=0.3, fases={x: (0.3, 0.1) for x in 'ABC'}),
                       'x': _nodo('AB', p=0.5, q=0.15, fases={'A': (0.3, 0.1), 'B': (0.2, 0.05)}),
                       'y': _nodo('B', p=0.25, q=0.08, fases={'B': (0.25, 0.08)})},
             'ramas': [_linea('l1', 's', 'm', 'ABC', r=0.8, x=1.1, r0=2.4, x0=3.6),
                       _linea('l2', 'm', 'x', 'AB', r=1.5, x=1.2, r0=4.0, x0=3.9),
                       _linea('l3', 'x', 'y', 'B', r=2.0, x=1.4, r0=5.1, x0=4.2)]}
    m = muestra(grafo)
    sol = ff.resolver_red(sistema_de(m), m.s_carga)
    assert sol.convergio
    ref = _dss_nativo(grafo)
    peor = 0.0
    for i, n in enumerate(m.ids):
        for k, letra in enumerate('ABC'):
            if letra in grafo['nodos'][n]['letras']:
                peor = max(peor, abs(sol.v_fases[i, k] - ref[(n, letra)]))
    assert peor <= 0.005, f'|ΔV| máximo {peor:.4f} p.u.'
    assert min(ref.values()) < 0.97, 'la red tiene caída que medir'


# --------------------------------------------------------------------------- F3: el oráculo de obras por fases
def _red_obras(p_b=0.01, u_medida=None):
    """Una troncal trifásica y un ramal de la fase A, con su carga solo en A (la de Pisco, en pequeño)."""
    nodos = {'s': _nodo(fuente=True, v_pu=1.0),
             'a': _nodo('ABC', p=0.03, q=0.01, fases={x: (0.01, 0.01 / 3) for x in 'ABC'}),
             'b': _nodo('A', p=p_b, q=p_b / 4, fases={'A': (p_b, p_b / 4)})}
    for n, u in (u_medida or {}).items():
        nodos[n]['u_medida'] = u
    ramas = [_linea('l1', 's', 'a', 'ABC', r=0.8, x=0.9, r0=2.4, x0=2.7),
             _linea('l2', 'a', 'b', 'A', r=2.0, x=1.6, r0=6.0, x0=4.8)]
    return {'nodos': nodos, 'ramas': ramas}


def _equilibrada(grafo):
    """El mismo grafo sin letras: lo que calculaba el oráculo antes de la 082."""
    nodos = {n: {k: v for k, v in d.items() if k not in ('letras', 'carga_fases_mw', 'carga_fases_mvar')}
             for n, d in grafo['nodos'].items()}
    return {'nodos': nodos, 'ramas': [{k: v for k, v in r.items() if k != 'letras'} for r in grafo['ramas']]}


def test_082_rf21_el_oraculo_de_obras_mide_por_fases():
    """082:RF-21, RF-22 — ``Oraculo.medir`` da la tensión de la peor fase y la carga de la fase más cargada; el ramal
    monofásico lleva tres veces la corriente que le daba el oráculo equilibrado."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    _pgm()
    grafo = _red_obras()
    m = muestra(grafo)
    ref = ff.resolver_red(sistema_de(m), m.s_carga)
    con_fases, antes = oo.Oraculo(grafo, []).medir([], 0), oo.Oraculo(_equilibrada(grafo), []).medir([], 0)
    assert con_fases.u['b'] == pytest.approx(float(ref.v[m.ids.index('b')]), abs=1e-9)
    assert con_fases.u['b'] < antes.u['b']
    assert con_fases.carga['l2'] == pytest.approx(3.0 * antes.carga['l2'], rel=0.02)


def test_082_rf27_la_correccion_se_calcula_con_el_mismo_flujo():
    """082:RF-27 — con fases, la ``k`` de la 098:RF-30 sale del flujo por fases: si DIgSILENT mide lo mismo que él, no
    corrige nada (con el equilibrado la caída se multiplicaba dos veces: por la ``k`` y otra vez por las fases)."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    _pgm()
    grafo = _red_obras(p_b=0.3)
    m = muestra(grafo)
    ref = ff.resolver_red(sistema_de(m), m.s_carga)
    medida = {n: float(ref.v[m.ids.index(n)]) for n in ('a', 'b')}
    assert 1.0 - medida['b'] > 0.01, 'la red tiene caída que corregir'
    ora = oo.Oraculo(_red_obras(p_b=0.3, u_medida=medida), [])
    assert set(ora.correccion) | set(ora.desplazamiento) == {'a', 'b'}
    assert max((abs(k - 1.0) for k in ora.correccion.values()), default=0.0) < 1e-6
    assert max((abs(d) for d in ora.desplazamiento.values()), default=0.0) < 1e-9
    assert ora.medir([], 0).u['b'] == pytest.approx(medida['b'], abs=1e-9)


def test_082_rf26_lote_igual_en_serie_que_en_paralelo():
    """082:RF-26 — muchas demandas sobre la misma red en un lote de power-grid-model: lo mismo con un hilo que con todos,
    y lo mismo que cada flujo por separado; ``Oraculo.medir_lote`` da lo que ``medir`` una a una."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    _pgm()
    lote = getattr(ff, 'pgm_fases_lote', None)
    assert lote is not None, 'falta el flujo por fases en lote'
    grafo = _red_obras(p_b=0.2)
    m = muestra(grafo)
    sis = sistema_de(m)
    escenarios = [m.fases.por_fase(m.s_carga * f) for f in (0.5, 1.0, 1.4)]
    serie, todos = lote(sis, escenarios, m.fases, hilos=-1), lote(sis, escenarios, m.fases, hilos=0)
    for a, b, s in zip(serie, todos, escenarios, strict=True):
        assert np.array_equal(a.v_fases, b.v_fases) and np.array_equal(a.i_ramas, b.i_ramas, equal_nan=True)
        uno = ff.pgm_fases(sis, s, m.fases)
        assert np.allclose(a.v_fases, uno.v_fases, atol=1e-10) and a.perdidas_pu == pytest.approx(uno.perdidas_pu)
    ora = oo.Oraculo(grafo, [])
    pedidos = [([], 0, f) for f in (0.5, 1.0, 1.4)]
    for junta, f in zip(ora.medir_lote(pedidos), (0.5, 1.0, 1.4), strict=True):
        sola = ora.medir([], 0, f)
        assert junta.u == pytest.approx(sola.u, abs=1e-9) and junta.carga == pytest.approx(sola.carga, abs=1e-6)


def test_082_rf16_cada_alimentador_dice_sus_flujos_y_sus_segundos():
    """082:RF-16 — la selección de un alimentador cuenta los flujos del oráculo y los segundos de cada etapa: es lo que
    dice si el tiempo es del flujo o de cuántos se piden (Pisco, de 800 a 1 300 s por alimentador)."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.aplicacion.escalera_optima import Parametros, Variante

    grafo = _equilibrada(_red_obras(p_b=0.3))
    grafo['nodos']['b']['p_mw'] += 0.2
    nueva = {'variacion': 'Carga_N', 'nodo': 'b', 'p_mw': 0.2, 'q_mvar': 0.0, 'alimentador': 'F1', 'barra': 'b'}
    ora = oo.Oraculo(grafo, [nueva])
    banco = Variante('banco', ('bancos',), [{'clase': 'condensador', 'barra': 'b', 'q_kvar': 150.0}], {'bancos': 1.0})
    a = oo.Alimentador('F1', [banco], lambda v, _perd: 1.0, None)
    p = Parametros(cumplimiento=0.95, sorteos=2, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                   max_variantes=10, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                   cargabilidad_max_pct=100.0)
    e = oo.seleccion_por_alimentador(ora, [a], p, (0.9, 1.1), evaluaciones_bayes=0)['F1']
    assert 'contador' in e, 'la selección no dice sus flujos'
    assert e['contador']['flujos'] >= 4
    assert {'ya_cumple', 'elegir', 'margen'} <= set(e['contador']['segundos'])
    assert all(s >= 0 for s in e['contador']['segundos'].values())


# --------------------------------------------------------------------------- F4: un solo motor de fases para todo el gemelo
def test_082_rf28_bancos_maniobras_y_consigna_del_gemelo_por_fases():
    """082:RF-28 — los algoritmos del gemelo que usan el PIDE y los estudios (bancos, maniobras, consigna de cabecera)
    juzgan con el mismo flujo por fases que el oráculo de obras (``resolver_red``), no con el equilibrado."""
    from convertersmartgrid.adaptadores.digital_twin import evolutivo as ev

    _pgm()
    grafo = _red_obras(p_b=0.3)
    m = muestra(grafo)
    sis = sistema_de(m)
    medir = np.array([not f for f in m.fuente])
    por_fases = float(ff.resolver_red(sis, m.s_carga).v[medir].min())
    equilibrada = float(sis.resolver(m.s_carga).v[medir].min())
    assert por_fases < equilibrada - 0.005, 'la red tiene desequilibrio que medir'
    consigna = ev.optimizar_consigna(grafo, tension_min_pu=0.5, tension_max_pu=1.1, generaciones=2)
    assert consigna['antes']['v_min'] == pytest.approx(por_fases, abs=1e-9)
    bancos = ev.optimizar_bancos(grafo, candidatos=['b'], kvar_modulo=50.0, tension_min_pu=0.5, tension_max_pu=1.1,
                                 modulos_max=1, generaciones=2)
    assert bancos['v_min_base'] == pytest.approx(por_fases, abs=1e-9)
    grafo['ramas'].append(dict(_linea('enlace', 's', 'b', 'A', r=9.0, x=9.0, r0=27.0, x0=27.0), cerrada=False))
    maniobra = ev.reconfigurar(grafo, maniobras=['enlace'], tension_min_pu=0.5, tension_max_pu=1.1, generaciones=2)
    assert maniobra['antes']['v_min'] == pytest.approx(por_fases, abs=1e-9)


#: Lo que en el flujo desequilibrado es de una sola fase: la potencia por fase de un extremo (082:RF-29).
LECTURA_DE_UNA_FASE = re.compile(r"""['"]m:[PQ]:bus""")


def lecturas_de_una_fase(texto: str) -> list[int]:
    """Las líneas de ``texto`` que leen ``m:P``/``m:Q`` de un extremo en vez de ``m:Psum``/``m:Qsum``."""
    return [i for i, linea in enumerate(texto.splitlines(), 1) if LECTURA_DE_UNA_FASE.search(linea)]


def test_082_rf29_ninguna_lectura_de_digsilent_toma_una_sola_fase():
    """082:RF-29 — en tools/ y src/ las potencias de DIgSILENT se leen como suma de fases (``m:Psum``, ``m:Qsum``): con
    ``iopt_net=1`` ``m:P``/``m:Q`` es la de una fase y la Q de la troncal que ubica los bancos salía un tercio."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    malas = {str(f.relative_to(raiz)): n for f in [*raiz.glob('tools/*.py'), *raiz.glob('src/**/*.py')]
             if (n := lecturas_de_una_fase(f.read_text(encoding='utf-8')))}
    assert not malas, f'lecturas de una fase: {malas}'


#: Lo que lee la tensión de una barra sin mirar sus fases: ``'m:u'`` (082:RF-29).
LECTURA_DE_TENSION = re.compile(r"""['"]m:u['"]""")
#: Donde ``'m:u'`` es el respaldo del flujo equilibrado (el sitio común), un atributo que se pide junto con sus fases, el
#: catálogo de variables de la web o el lector del gemelo, que guarda la de siempre junto a cada fase (082:RF-76, RF-77:
#: los episodios de antes se calculan igual) y toma la peor fase en ``u_medida``; y cuántas líneas.
RESPALDOS_DE_TENSION = {'src/convertersmartgrid/dominio/lectura_fases_pf.py': 3,
                        'src/convertersmartgrid/dominio/variables_resultado.py': 1,
                        'tools/digital_twin_snapshot_pf.py': 2,
                        'tools/set_nueva_operacion_pf.py': 1,
                        # El PIT es transmisión en flujo equilibrado y empareja sus tensiones con el motor abierto, que
                        # resuelve en secuencia positiva (107:RF-25). Una consigna con estatismo y la admitancia de un
                        # filtro (107:RF-34, RF-40, RF-42) son de secuencia positiva, no de la peor fase. En la revisión
                        # del 09-12, la peor fase en ``pit_modelo_area_pf`` además daba NameError en ``aplicar_plan``.
                        # La séptima es la tensión resuelta de la frontera del área con el sistema (107:RF-245).
                        'tools/pit_pf.py': 7,
                        'tools/pit_modelo_area_pf.py': 1}


def test_082_rf29_toda_tension_de_barra_leida_de_digsilent_es_la_de_su_peor_fase():
    """082:RF-29 (T12) — en tools/ y src/ la tensión de una barra se lee por el sitio común (``u_minima_de_fases``, la
    mínima de ``m:u:A/B/C`` y ``m:u`` sin ellas). Hasta el 2026-12-09 la calibración (``ajuste_cabecera_pf``), la
    confiabilidad, la SET nueva, el PIT y los guiones de diagnóstico leían ``m:u``, que en el flujo desequilibrado no es
    la de la peor fase."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parents[1]
    vistas = {}
    for f in [*raiz.glob('tools/*.py'), *raiz.glob('src/**/*.py')]:
        n = sum(1 for linea in f.read_text(encoding='utf-8').splitlines() if LECTURA_DE_TENSION.search(linea))
        if n:
            vistas[f.relative_to(raiz).as_posix()] = n
    assert vistas == RESPALDOS_DE_TENSION


def test_082_rf29_el_sitio_comun_da_la_peor_fase_tambien_de_lo_ya_leido():
    """082:RF-29 (T12) — ``cargas_pf`` usa el mismo sitio común que los demás guiones, y un informe que guardó los
    atributos de una barra (``set_nueva_operacion_pf``, ``informe_casos_guardados``) toma también la peor fase."""
    from apoyo import cargar_herramienta
    from convertersmartgrid.dominio import lectura_fases_pf as lf

    cargas = cargar_herramienta('cargas_pf.py', 'cargas_pf_082_comun', tools_en_path=True)
    assert cargas.u_minima_de_fases is lf.u_minima_de_fases
    assert lf.u_minima_de_registro({'m:u': 0.98, 'm:u:A': 0.99, 'm:u:B': 0.94, 'm:u:C': None}) == pytest.approx(0.94)
    assert lf.u_minima_de_registro({'m:u': 0.98}) == pytest.approx(0.98)
    assert lf.u_minima_de_registro({}) is None


class _Barra:
    def __init__(self, **medidas):
        self.medidas = medidas

    def GetAttribute(self, nombre):
        if nombre not in self.medidas:
            raise AttributeError(nombre)
        return self.medidas[nombre]


def test_082_rf29_la_tension_de_digsilent_es_la_de_la_peor_fase():
    """082:RF-29 — la tensión que juzgan la escalera y la verificación es la de la peor fase que tiene la barra
    (``m:u:A/B/C``); una barra sin ellas (flujo equilibrado) da ``m:u``."""
    from apoyo import cargar_herramienta

    cargas = cargar_herramienta('cargas_pf.py', 'cargas_pf_082', tools_en_path=True)
    monofasica = _Barra(**{'m:u': 0.97, 'm:u:A': 0.93})
    trifasica = _Barra(**{'m:u': 0.98, 'm:u:A': 0.99, 'm:u:B': 0.95, 'm:u:C': 1.01})
    assert cargas.u_minima_de_fases(monofasica) == pytest.approx(0.93)
    assert cargas.u_minima_de_fases(trifasica) == pytest.approx(0.95)
    assert cargas.tensiones_de_fases(trifasica) == pytest.approx([0.99, 0.95, 1.01])
    assert cargas.u_minima_de_fases(_Barra(**{'m:u': 0.98})) == pytest.approx(0.98)
    assert cargas.u_minima_de_fases(_Barra()) is None


# --------------------------------------------------------------------------- RF-24, RF-25: un alimentador, su subred
def _sistema_de_dos(carga_a: float = 0.3, carga_b: float = 0.6) -> tuple[dict, list[dict]]:
    """Una SET de 60/10 kV con dos alimentadores tras sus acopladores, y una carga nueva en el extremo de cada uno; el grafo
    se lee con las nuevas activas (087:RF-1)."""
    from apoyo import contrato_fisico
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    nodos = {'G': {'kv': 60.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.02},
             'SET': {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}}
    ramas = [{'id': 'T', 'clase': 'ElmTr2', 'desde': 'G', 'hasta': 'SET', 'cerrada': True, 'r_ohm': 0.9, 'x_ohm': 14.0,
              'inom_ka': 0.2, 'u_desde_kv': 60.0, 'u_hasta_kv': 10.0}]
    for alim in 'AB':
        ramas.append({'id': f'CAB_{alim}', 'clase': 'ElmCoup', 'desde': 'SET', 'hasta': f'{alim}0', 'cerrada': True,
                      'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0})
        for i in range(4):
            nodos[f'{alim}{i}'] = {'kv': 10.0, 'p_mw': 0.0 if i == 0 else 0.2, 'q_mvar': 0.0 if i == 0 else 0.05,
                                   'fuente': False}
            if i:
                ramas.append({'id': f'L{alim}{i}', 'clase': 'ElmLne', 'desde': f'{alim}{i - 1}', 'hasta': f'{alim}{i}',
                              'cerrada': True, 'r_ohm': 0.6, 'x_ohm': 0.4, 'inom_ka': 0.2, 'largo_km': 1.0})
    ramas.append({'id': 'ENLACE', 'clase': 'ElmCoup', 'desde': 'A3', 'hasta': 'B3', 'cerrada': False,
                  'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0})
    nuevas = [{'variacion': 'Carga_B', 'nodo': 'B3', 'p_mw': carga_b, 'q_mvar': 0.1, 'alimentador': 'B', 'barra': 'B3'},
              {'variacion': 'Carga_A', 'nodo': 'A3', 'p_mw': carga_a, 'q_mvar': 0.05, 'alimentador': 'A',
               'barra': 'A3'}]
    for c in nuevas:
        nodos[c['nodo']]['p_mw'] += c['p_mw']
        nodos[c['nodo']]['q_mvar'] += c['q_mvar']
    return {'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}, nuevas


def test_082_rf24_cada_alimentador_se_mide_en_su_subred_con_las_cargas_de_los_demas():
    """082:RF-24, 082:RF-27 — el oráculo de A resuelve solo sus barras y la de su SET, con la tensión que el sistema da
    allí con la misma demanda: sin obras da lo mismo que el sistema entero; con la carga nueva de B (la primera) su SET y
    sus barras bajan; una maniobra con otro alimentador no cabe y se mide con el sistema entero."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    grafo, nuevas = _sistema_de_dos()
    sistema = oo.Oraculo(grafo, nuevas)
    suyo = oo.oraculo_de_alimentador(sistema, 'A')
    assert isinstance(suyo, oo.OraculoDeAlimentador), 'sin el oráculo de la subred (082:RF-24)'
    assert suyo.corte.clave == 'CAB_A' and suyo.corte.barra == 'SET'
    assert set(suyo.grafo['nodos']) == {'SET', 'A0', 'A1', 'A2', 'A3'}
    for k in (0, 1, 2):
        entero, sub = sistema.medir([], k, 1.0, 'A'), suyo.medir([], k, 1.0, 'A')
        for b in ('A1', 'A2', 'A3'):
            assert sub.u[b] == pytest.approx(entero.u[b], abs=1e-6)
    # Las cargas de los demás: con la de B, la SET de A baja y sus barras también.
    assert suyo.tension_de_su_set(1) < suyo.tension_de_su_set(0)
    assert suyo.medir([], 1).u['A3'] < suyo.medir([], 0).u['A3']
    # Con una obra suya, lo mismo que el sistema salvo lo que la obra mueve la SET: la fuente equivalente no la sigue
    # (aquí, con una SET de un solo transformador y 300 kvar en 1 MW, una cuarta parte de su efecto; DIgSILENT confirma).
    banco = [{'clase': 'condensador', 'barra': 'A3', 'q_kvar': 300.0}]
    entero, sub, sin = sistema.medir(banco, 2, 1.0, 'A'), suyo.medir(banco, 2, 1.0, 'A'), sistema.medir([], 2, 1.0, 'A')
    assert sub.u['A3'] > sin.u['A3']
    assert abs(sub.u['A3'] - entero.u['A3']) < 0.3 * abs(entero.u['A3'] - sin.u['A3'])
    # Lo de fuera de la subred no cabe: se mide con el sistema entero, igual que antes.
    maniobra = [{'clase': 'maniobra', 'tramo': 'LA3', 'enlace': 'ENLACE'}]
    assert not suyo.cabe(maniobra) and not suyo.cabe([{'clase': 'terna', 'tramos': ['LB2']}])
    assert suyo.medir(maniobra, 2).u == pytest.approx(sistema.medir(maniobra, 2).u, abs=1e-12)
    # Los flujos se cuentan en el mismo contador (082:RF-16), y un alimentador sin cargas nuevas usa el del sistema.
    assert suyo._flujos is sistema._flujos
    assert oo.oraculo_de_alimentador(sistema, 'X') is sistema


def test_082_rf24_la_seleccion_usa_la_subred_y_da_el_mismo_veredicto():
    """082:RF-24, 082:RF-26 — ``seleccion_por_alimentador`` mide cada alimentador en su subred (lo dice en ``subred``) y
    elige lo mismo que con el sistema entero."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.aplicacion.escalera_optima import Parametros, Variante

    grafo, nuevas = _sistema_de_dos(carga_a=1.5)
    banco = Variante('banco', ('bancos',), [{'clase': 'condensador', 'barra': 'A3', 'q_kvar': 300.0}], {'bancos': 1.0})
    p = Parametros(cumplimiento=0.95, sorteos=2, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                   max_variantes=10, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                   cargabilidad_max_pct=100.0)
    elegir = {}
    for subred in (True, False):
        a = oo.Alimentador('A', [banco], lambda v, _perd: 1.0, None)
        elegir[subred] = oo.seleccion_por_alimentador(oo.Oraculo(grafo, nuevas), [a], p, (0.9, 1.1),
                                                      evaluaciones_bayes=0, por_subred=subred)['A']
    assert elegir[True]['subred'] is True and elegir[False]['subred'] is False
    assert elegir[True]['ya_cumple'] == elegir[False]['ya_cumple']
    assert [v.nombre for v in elegir[True]['orden']] == [v.nombre for v in elegir[False]['orden']]


def test_082_rf144_lo_que_no_cabe_en_la_subred_lo_juzga_el_sistema_con_una_sola_red():
    """082:RF-144 — un tramo de B ya sobrecargado no rechaza la obra de A que se mide con el sistema entero, ni en la
    máxima ni en los sorteos, y por lotes da lo mismo; el 2026-12-29 rechazó 15 de 15 variantes buenas."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.aplicacion.escalera_optima import Parametros

    grafo, nuevas = _sistema_de_dos(carga_a=0.1)
    for r in grafo['ramas']:
        if r['id'] == 'LB1':
            r['inom_ka'] = 0.01
    mapa = {x: [f'{x}{i}' for i in range(4)] for x in 'AB'}
    sistema = oo.Oraculo(grafo, nuevas, barras_alimentador=mapa)
    suyo = oo.oraculo_de_alimentador(sistema, 'A')
    p = Parametros(cumplimiento=0.95, sorteos=2, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                   max_variantes=10, tasa=0.12, vida=20, tension_min_pu=0.90, tension_max_pu=1.10,
                   cargabilidad_max_pct=100.0)
    assert sistema.medir([], 0).carga['LB1'] > 100.0, 'el tramo de B tiene que estar ya sobrecargado'
    fuera = [{'clase': 'condensador', 'barra': 'B0', 'q_kvar': 1.0}]
    dentro = [{'clase': 'condensador', 'barra': 'A3', 'q_kvar': 1.0}]
    assert isinstance(suyo, oo.OraculoDeAlimentador) and not suyo.cabe(fuera) and suyo.cabe(dentro)
    sorteos = [{'A': 1.0, 'B': 1.2}, {'A': 0.9, 'B': 1.0}]
    for obras in (fuera, dentro):
        for factores in ((), sorteos):
            e = suyo.evaluar(obras, 2, p, factores, 'A')
            assert e['maxima'], e['motivos']
            assert e['fraccion'] == (1.0 if factores else None), e['sorteos_fallidos']
    lote = suyo.evaluar_lote([fuera, dentro, fuera], 2, p, (), 'A')
    assert [x['maxima'] for x in lote] == [True, True, True], [x['motivos'] for x in lote]
    assert lote[0]['v_min'] == pytest.approx(sistema.evaluar(fuera, 2, p, (), 'A')['v_min'])


def test_082_rf146_la_obra_sin_geometria_es_dudosa_y_no_se_confunde_con_la_red_sin_obra():
    """082:RF-146 — un enlace o una migración sin la geometría que pone la web no se aplica: se dice, no cumple y la decide
    DIgSILENT; antes daba el resultado de la red sin la obra como si fuera el de la obra."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.aplicacion.escalera_optima import Parametros

    grafo, nuevas = _sistema_de_dos()
    p = Parametros(cumplimiento=0.95, sorteos=2, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                   max_variantes=10, tasa=0.12, vida=20, tension_min_pu=0.80, tension_max_pu=1.10,
                   cargabilidad_max_pct=1000.0)
    sistema = oo.Oraculo(grafo, nuevas)
    assert sistema.evaluar([], 2, p, (), 'A')['maxima'] and sistema.no_modelado([]) == []
    for ora in (sistema, oo.oraculo_de_alimentador(sistema, 'A')):
        for clase in ('enlace', 'migracion'):
            obra = [{'clase': clase, 'alimentador': 'A', 'nodo': 'A2', 'destino': 'A2'}]
            e = ora.evaluar(obra, 2, p, (0.9,), 'A')
            assert ora.no_modelado(obra) and not e['maxima'] and e['dudosa'] is True
            assert 'no puede modelar' in e['motivos'][0]
    assert sistema.no_modelado([]) == [], 'la red sin obra no hereda lo que faltó en la obra'


def test_082_rf25_las_variantes_de_un_alimentador_real_en_menos_de_60_s():
    """082:RF-25 — en el sistema real de ``CSG_RED_SISTEMA``, el alimentador con más barras se mide en su subred con una
    carga nueva en su barra más lejana y 30 bancos en sus barras de media, con tres sorteos, en menos de 60 s; y su
    subred da sin obras lo mismo que el sistema entero (082:RF-64)."""
    import json
    import os
    import time
    from pathlib import Path

    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
    from convertersmartgrid.adaptadores.digital_twin.subred import cortes
    from convertersmartgrid.aplicacion.escalera_optima import Parametros

    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA: la carpeta con grafo.json de un sistema real')
    grafo = json.loads((Path(carpeta) / 'grafo.json').read_text(encoding='utf-8'))
    corte = max(cortes(grafo), key=lambda c: len(c.nodos))
    media = [n for n in corte.nodos if float(grafo['nodos'][n].get('kv') or 0.0) >= oo.KV_MEDIA_MIN]
    assert len(media) >= 30, 'el alimentador más grande del sistema tiene menos de 30 barras de media'
    lejana = media[-1]
    nueva = {'variacion': 'Carga_prueba', 'nodo': lejana, 'p_mw': 0.2, 'q_mvar': 0.05, 'alimentador': corte.clave,
             'barra': oo.nombre_corto(lejana)}
    grafo['nodos'][lejana] = {**grafo['nodos'][lejana],
                              'p_mw': float(grafo['nodos'][lejana].get('p_mw') or 0.0) + nueva['p_mw'],
                              'q_mvar': float(grafo['nodos'][lejana].get('q_mvar') or 0.0) + nueva['q_mvar']}
    sistema = oo.Oraculo(grafo, [nueva])
    suyo = oo.oraculo_de_alimentador(sistema, corte.clave)
    assert isinstance(suyo, oo.OraculoDeAlimentador)
    entero, sub = sistema.medir([], 1, 1.0, corte.clave), suyo.medir([], 1, 1.0, corte.clave)
    comunes = [b for b in sub.u if b in entero.u]
    assert comunes and max(abs(sub.u[b] - entero.u[b]) for b in comunes) < 1e-6
    p = Parametros(cumplimiento=0.95, sorteos=3, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                   max_variantes=10, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                   cargabilidad_max_pct=100.0)
    inicio = time.monotonic()
    for b in media[:30]:
        suyo.evaluar([{'clase': 'condensador', 'barra': oo.nombre_corto(b), 'q_kvar': 300.0}], 1, p, (0.9, 1.0, 1.1),
                     corte.clave)
    segundos = time.monotonic() - inicio
    assert segundos < 60.0, f'{segundos:.1f} s para 30 variantes del alimentador {corte.clave}'

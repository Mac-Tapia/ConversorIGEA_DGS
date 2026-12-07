"""Spec 082, RF-99 a RF-104: OpenDSS también resuelve por fases el gemelo, y el motor se elige.

Orden del usuario (2026-12-06): «¿Por qué OpenDSS no está operativo? […] se supone que ellos también calculan». OpenDSS
estaba instalado y solo resolvía la red equilibrada (``motores_flujo.dss``); el oráculo por fases era solo
power-grid-model, que no tiene ramas de una o dos fases (issue 1691) y las modela trifásicas con su secuencia cero.

Las pruebas comparan con OpenDSS armado aparte desde el grafo, con sus líneas de una y dos fases de verdad, y con la
caída por fases de Kersting (cap. 6); no con el propio motor.
"""
from __future__ import annotations

import time

import numpy as np
import pytest

from convertersmartgrid.adaptadores.digital_twin import flujo_fases as ff
from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra, sistema_de

KV = 10.0


def _motores():
    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')
    pytest.importorskip('dss')


def _dss_fases():
    """El flujo por fases con OpenDSS: su ausencia es la falla de la aserción, no un error de importación."""
    f = getattr(ff, 'dss_fases', None)
    assert f is not None, 'falta el flujo por fases con OpenDSS (082:RF-99)'
    return f


def _nodo(letras='ABC', p=0.0, q=0.0, fases=None, **extra):
    d = {'kv': KV, 'p_mw': p, 'q_mvar': q, 'letras': letras, **extra}
    if fases:
        d['carga_fases_mw'] = {k: v[0] for k, v in fases.items()}
        d['carga_fases_mvar'] = {k: v[1] for k, v in fases.items()}
    return d


def _linea(i, a, b, letras, r=1.0, x=1.0, r0=3.0, x0=3.0):
    return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': r, 'x_ohm': x,
            'r0_ohm': r0, 'x0_ohm': x0, 'inom_ka': 0.2, 'letras': letras, 'fases': len(letras)}


def _red_desequilibrada():
    """Una troncal trifásica, un ramal de dos fases y uno de una (la de Pisco y Nasca, en pequeño)."""
    return {'nodos': {'s': _nodo(fuente=True, v_pu=1.0),
                      'm': _nodo('ABC', p=0.9, q=0.3, fases={x: (0.3, 0.1) for x in 'ABC'}),
                      'x': _nodo('AB', p=0.5, q=0.15, fases={'A': (0.3, 0.1), 'B': (0.2, 0.05)}),
                      'y': _nodo('B', p=0.25, q=0.08, fases={'B': (0.25, 0.08)})},
            'ramas': [_linea('l1', 's', 'm', 'ABC', r=0.8, x=1.1, r0=2.4, x0=3.6),
                      _linea('l2', 'm', 'x', 'AB', r=1.5, x=1.2, r0=4.0, x0=3.9),
                      _linea('l3', 'x', 'y', 'B', r=2.0, x=1.4, r0=5.1, x0=4.2)]}


def _nativo(grafo):
    """La red del grafo en OpenDSS, armada aquí con sus líneas de una y dos fases (matriz de fases de Kersting, cap. 4:
    propia (2·Z1 + Z0)/3 y mutua (Z0 − Z1)/3) y las cargas de cada fase; tolerancia estricta, para comparar a 1e-6."""
    mf._rutas_de_dependencias()
    dss = pytest.importorskip('dss').DSS
    fase = {'A': '1', 'B': '2', 'C': '3'}
    orden = ['clear', f'new circuit.c bus1=s.1.2.3 basekv={KV} pu=1 phases=3 r1=1e-7 x1=1e-7 r0=1e-7 x0=1e-7']
    for r in grafo['ramas']:
        nodos = '.' + '.'.join(fase[x] for x in r['letras'])
        z1, z0 = complex(r['r_ohm'], r['x_ohm']), complex(r['r0_ohm'], r['x0_ohm'])
        zs, zm = (2 * z1 + z0) / 3, (z0 - z1) / 3
        k = len(r['letras'])
        filas = [[zs if i == j else zm for j in range(i + 1)] for i in range(k)]
        rm = ' | '.join(' '.join(f'{z.real:.12g}' for z in fila) for fila in filas)
        xm = ' | '.join(' '.join(f'{z.imag:.12g}' for z in fila) for fila in filas)
        cm = ' | '.join(' '.join('0' for _ in fila) for fila in filas)
        orden.append(f"new line.{r['id']} bus1={r['desde']}{nodos} bus2={r['hasta']}{nodos} phases={k} "
                     f"length=1 units=none rmatrix=[{rm}] xmatrix=[{xm}] cmatrix=[{cm}]")
    for n, d in grafo['nodos'].items():
        for letra, p in (d.get('carga_fases_mw') or {}).items():
            q = d['carga_fases_mvar'][letra]
            orden.append(f'new load.{n}{letra} bus1={n}.{fase[letra]} phases=1 kv={KV / 3 ** 0.5} model=1 '
                         f'kw={p * 1000} kvar={q * 1000} vminpu=0.05 vmaxpu=2')
    orden += [f'set voltagebases=[{KV}]', 'calcvoltagebases', 'set tolerance=1e-11', 'set maxiterations=200',
              'solve mode=snap']
    dss.Text.Commands(orden)
    c = dss.ActiveCircuit
    assert c.Solution.Converged
    base_v = KV * 1000.0 / 3 ** 0.5
    v = {}
    for nombre, voltios in zip(c.AllNodeNames, c.AllBusVmag, strict=True):
        barra, k = nombre.split('.')
        v[(barra, 'ABC'[int(k) - 1])] = voltios / base_v
    return v


def test_082_rf99_opendss_por_fases_igual_que_opendss_armado_desde_el_grafo():
    """082:RF-99 — ``dss_fases`` resuelve la red del gemelo con las ramas de una y dos fases que trae el grafo: cada fase
    a 1e-6 p.u. de la misma red armada aparte en OpenDSS; ``v`` es la peor de las fases presentes, una fase que la barra
    no tiene no existe (``nan``) y la solución dice que la calculó OpenDSS."""
    _motores()
    dss_fases = _dss_fases()
    grafo = _red_desequilibrada()
    m = muestra(grafo)
    sol = dss_fases(sistema_de(m), m.fases.por_fase(m.s_carga), m.fases)
    assert sol.convergio and sol.motor == 'dss'
    ref = _nativo(grafo)
    peor = 0.0
    for i, n in enumerate(m.ids):
        letras = grafo['nodos'][n]['letras']
        for k, letra in enumerate('ABC'):
            if letra in letras:
                peor = max(peor, abs(sol.v_fases[i, k] - ref[(n, letra)]))
            else:
                assert np.isnan(sol.v_fases[i, k]), (n, letra)
        assert sol.v[i] == pytest.approx(min(ref[(n, x)] for x in letras), abs=1e-6)
    assert peor <= 1e-6, f'|ΔV| máximo {peor:.2e} p.u.'
    assert min(ref.values()) < 0.97, 'la red tiene caída que medir'


@pytest.mark.parametrize('z0_ohm', (1.0, 3.0))
def test_082_rf99_tramo_monofasico_cae_2_mas_z0_entre_z1_veces(z0_ohm):
    """082:RF-99 — con OpenDSS, la carga de una fase sola cae (2 + Z0/Z1) veces lo que cae repartida en tres (Kersting,
    cap. 6), y la rama lleva tres veces la corriente de la equilibrada en su fase."""
    _motores()
    dss_fases = _dss_fases()
    grafo = {'nodos': {'s': _nodo(fuente=True, v_pu=1.0), 'b': _nodo('A', p=0.01, fases={'A': (0.01, 0.0)})},
             'ramas': [_linea('l', 's', 'b', 'A', r0=z0_ohm, x0=z0_ohm)]}
    equilibrado = {'nodos': {'s': {'kv': KV, 'fuente': True, 'v_pu': 1.0}, 'b': {'kv': KV, 'p_mw': 0.01, 'q_mvar': 0.0}},
                   'ramas': [dict(_linea('l', 's', 'b', 'ABC'), fases=3)]}
    m, me = muestra(grafo), muestra(equilibrado)
    sol = dss_fases(sistema_de(m), m.fases.por_fase(m.s_carga), m.fases)
    ref = sistema_de(me).resolver(me.s_carga)
    b = m.ids.index('b')
    assert sol.convergio
    assert (1.0 - sol.v_fases[b, 0]) / (1.0 - ref.v[b]) == pytest.approx(2.0 + z0_ohm, rel=0.01)
    i_eq = sistema_de(me).corrientes(ref)[0]
    assert sol.i_ramas[0] == pytest.approx(3.0 * i_eq, rel=0.01)


def test_082_rf99_igual_que_power_grid_model_donde_los_dos_son_exactos():
    """082:RF-99 — en líneas sin capacidad, el trifásico con secuencia cero de power-grid-model es exacto en las fases
    presentes: los dos motores dan lo mismo a 1e-6 p.u., y lo mismo la corriente de la fase más cargada y las pérdidas."""
    _motores()
    dss_fases = _dss_fases()
    m = muestra(_red_desequilibrada())
    sis = sistema_de(m)
    s = m.fases.por_fase(m.s_carga)
    a, b = dss_fases(sis, s, m.fases), ff.pgm_fases(sis, s, m.fases)
    presentes = m.fases.presentes
    assert np.max(np.abs(a.v_fases[presentes] - b.v_fases[presentes])) <= 1e-6
    assert np.allclose(a.v, b.v, atol=1e-6)
    assert np.allclose(a.i_ramas, b.i_ramas, rtol=1e-5, equal_nan=True)
    assert a.perdidas_pu == pytest.approx(b.perdidas_pu, rel=1e-4)
    assert np.allclose(a.s_fuentes, b.s_fuentes, atol=1e-6)


def test_082_rf100_lote_de_opendss_igual_que_cada_flujo():
    """082:RF-100 — muchas demandas sobre la misma red: OpenDSS arma el circuito una vez y solo cambia las cargas; cada
    escenario da lo mismo que su flujo por separado."""
    _motores()
    _dss_fases()
    lote = getattr(ff, 'dss_fases_lote', None)
    assert lote is not None, 'falta el lote de OpenDSS (082:RF-100)'
    m = muestra(_red_desequilibrada())
    sis = sistema_de(m)
    escenarios = [m.fases.por_fase(m.s_carga * f) for f in (0.5, 1.0, 1.3)]
    for junto, s in zip(lote(sis, escenarios, m.fases), escenarios, strict=True):
        solo = ff.dss_fases(sis, s, m.fases)
        assert junto.motor == 'dss' and junto.convergio
        assert np.allclose(junto.v_fases, solo.v_fases, atol=1e-9, equal_nan=True)
        assert np.allclose(junto.i_ramas, solo.i_ramas, atol=1e-9, equal_nan=True)
    assert lote(sis, [], m.fases) == []


def test_082_rf101_rf102_el_motor_se_elige_y_cada_solucion_lo_dice(monkeypatch):
    """082:RF-101, RF-102, RF-105 — por defecto power-grid-model, como antes; el pedido, ``CSG_MOTOR_FLUJO`` o el perfil
    (``escalera.motor_oraculo``, que el oráculo de obras recibe como ``motor_fases``) eligen OpenDSS; un motor equilibrado
    en la variable no cambia el de fases, y uno desconocido es un error."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    _motores()
    _dss_fases()
    grafo = _red_desequilibrada()
    m = muestra(grafo)
    sis = sistema_de(m)
    monkeypatch.delenv(mf.VARIABLE_MOTOR, raising=False)
    assert ff.resolver_red(sis, m.s_carga).motor == 'pgm'
    assert ff.resolver_red(sis, m.s_carga, motor='dss').motor == 'dss'
    assert [s.motor for s in ff.resolver_red_lote(sis, [m.s_carga] * 2, motor='dss')] == ['dss', 'dss']
    assert ff.resolver_red(sis, m.s_carga, motor='auto').motor == 'pgm'
    monkeypatch.setenv(mf.VARIABLE_MOTOR, 'dss')
    assert ff.resolver_red(sis, m.s_carga).motor == 'dss'
    assert [s.motor for s in ff.resolver_red_lote(sis, [m.s_carga])] == ['dss']
    monkeypatch.setenv(mf.VARIABLE_MOTOR, 'newton')
    assert ff.resolver_red(sis, m.s_carga).motor == 'pgm'
    monkeypatch.delenv(mf.VARIABLE_MOTOR)
    with pytest.raises(ValueError, match='motor'):
        ff.resolver_red(sis, m.s_carga, motor='cymdist')
    ora = oo.Oraculo(grafo, [], motor_fases='dss')
    assert ora.medir([], 0).motor == 'dss'
    assert [x.motor for x in ora.medir_lote([([], 0, 1.0), ([], 0, 0.8)])] == ['dss', 'dss']
    assert oo.Oraculo(grafo, []).medir([], 0).motor == 'pgm'
    sin_fases = muestra({'nodos': {'s': {'kv': KV, 'fuente': True, 'v_pu': 1.0}, 'b': {'kv': KV, 'p_mw': 0.1}},
                         'ramas': [{'id': 'l', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'b', 'r_ohm': 1, 'x_ohm': 1}]})
    assert ff.resolver_red(sistema_de(sin_fases), sin_fases.s_carga).motor == 'zbus'


def test_082_rf101_la_escalera_de_la_web_pasa_el_motor_del_perfil():
    """082:RF-101 — la escalera de la web construye su oráculo con ``escalera.motor_oraculo`` del perfil."""
    from pathlib import Path

    texto = (Path(__file__).resolve().parents[1] / 'src/convertersmartgrid/presentacion/web/services.py').read_text(
        encoding='utf-8')
    assert "motor_fases=ajustes.get('motor_oraculo')" in texto


def test_082_rf103_sin_el_motor_pedido_se_dice_y_decide_el_otro(monkeypatch):
    """082:RF-103 — sin OpenDSS decide power-grid-model; sin power-grid-model, OpenDSS; sin ninguno, el Z-bus
    equilibrado. Cada vez se dice en los avisos."""
    _motores()
    _dss_fases()
    m = muestra(_red_desequilibrada())
    sis = sistema_de(m)
    monkeypatch.delenv(mf.VARIABLE_MOTOR, raising=False)
    original_dss, original_pgm = ff._dss, ff._pgm

    def falta(nombre):
        def _f():
            raise mf.MotorNoDisponible(f'{nombre} no está instalado')
        return _f

    monkeypatch.setattr(ff, '_dss', falta('dss-python'))
    sol = ff.resolver_red(sis, m.s_carga, motor='dss')
    assert sol.motor == 'pgm' and sol.convergio and any('OpenDSS' in a for a in sol.avisos)
    assert [s.motor for s in ff.resolver_red_lote(sis, [m.s_carga], motor='dss')] == ['pgm']
    monkeypatch.setattr(ff, '_dss', original_dss)
    monkeypatch.setattr(ff, '_pgm', falta('power-grid-model'))
    sol = ff.resolver_red(sis, m.s_carga)
    assert sol.motor == 'dss' and sol.convergio and any('power-grid-model' in a for a in sol.avisos)
    monkeypatch.setattr(ff, '_dss', falta('dss-python'))
    sol = ff.resolver_red(sis, m.s_carga)
    assert sol.motor == 'zbus' and sol.v_fases is None and any('equilibrado' in a for a in sol.avisos)
    monkeypatch.setattr(ff, '_pgm', original_pgm)


def test_082_rf104_la_herramienta_compara_los_dos_motores_sobre_la_misma_red():
    """082:RF-104 — ``tools/comparar_motores_fases.py`` mide los dos motores sobre la misma red y la misma demanda: tiempo
    por flujo y por lote, desviación máxima y media de la tensión por fase en media y ramas sobre el 100 % de cada uno."""
    from apoyo import cargar_herramienta

    _motores()
    _dss_fases()
    cm = cargar_herramienta('comparar_motores_fases.py', 'comparar_motores_fases_082')
    grafo = _red_desequilibrada()
    grafo['ramas'][2]['inom_ka'] = 0.01                         # el ramal de una fase, sobrecargado en los dos
    t0 = time.perf_counter()
    r = cm.comparar(grafo, lote=3, repeticiones=1)
    assert time.perf_counter() - t0 < 60
    assert set(r['motores']) == {'pgm', 'dss'}
    for motor in ('pgm', 'dss'):
        d = r['motores'][motor]
        assert d['converge'] and d['segundos_flujo'] > 0 and d['segundos_lote'] > 0 and d['escenarios_lote'] == 3
        assert any(x.endswith('l3') or x == 'l3' for x in d['ramas_sobre_100'])
    dif = r['diferencia']
    assert dif['fases_comparadas'] > 0 and 0.0 <= dif['media_pu'] <= dif['max_pu'] <= 1e-6
    assert dif['ramas_solo_pgm'] == [] and dif['ramas_solo_dss'] == []
    assert r['referencia'] is None                              # sin la tensión de DIgSILENT por fase en el grafo


def test_082_rf104_con_la_tension_de_digsilent_mide_cada_motor_contra_ella():
    """082:RF-104 — si la lectura trae la tensión de DIgSILENT de cada fase, la herramienta mide cada motor contra ella."""
    from apoyo import cargar_herramienta

    _motores()
    _dss_fases()
    cm = cargar_herramienta('comparar_motores_fases.py', 'comparar_motores_fases_082b')
    grafo = _red_desequilibrada()
    m = muestra(grafo)
    sol = ff.pgm_fases(sistema_de(m), m.fases.por_fase(m.s_carga), m.fases)
    fases = {n: [float(x) for x in sol.v_fases[i]] for i, n in enumerate(m.ids)}
    r = cm.comparar(grafo, lote=2, repeticiones=1, tensiones_fases=fases)
    ref = r['referencia']
    assert ref is not None and ref['fases_comparadas'] > 0
    assert ref['pgm']['max_pu'] <= 1e-9 and ref['dss']['max_pu'] <= 1e-6


def test_082_rf104_pisco_real_los_dos_motores_convergen(tmp_path):
    """082:RF-104 — en el sistema real de ``CSG_RED_SISTEMA`` los dos motores resuelven la misma demanda y la herramienta
    deja su informe (sin letras de fase en el grafo, lo dice y no compara)."""
    import os
    from pathlib import Path

    from apoyo import cargar_herramienta

    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('sin CSG_RED_SISTEMA (114 T13)')
    _motores()
    _dss_fases()
    cm = cargar_herramienta('comparar_motores_fases.py', 'comparar_motores_fases_082c')
    salida = tmp_path / 'informe.json'
    assert cm.main([str(Path(carpeta) / 'grafo.json'), '--lote', '2', '--repeticiones', '1',
                    '--salida', str(salida)]) == 0
    import json

    r = json.loads(salida.read_text(encoding='utf-8'))
    if r.get('sin_fases'):
        assert 'letras' in r['sin_fases']
    else:
        assert r['motores']['pgm']['converge'] and r['motores']['dss']['converge']

"""Spec 114 (RF-114): los agentes ven las fases de la red con el motor abierto por fases.

``MotorAbierto`` resolvía el flujo equilibrado y el agente veía una tensión por barra: un ramal monofásico cargado en una
fase no se veía, ni su tensión ni su carga (lleva en su fase tres veces la corriente equilibrada). Las redes de estas
pruebas son sintéticas; en las del entorno MASAC la solución por fases se simula, y en las de MAPPO-GAT se usa
power-grid-model de verdad (se omiten sin él). Con ``CSG_RED_SISTEMA`` se prueba además el grafo de un sistema real.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
import pytest

from convertersmartgrid.adaptadores import madrl_obras as mo
from convertersmartgrid.adaptadores import masac_entorno as me
from convertersmartgrid.adaptadores.digital_twin.flujo import Solucion
from convertersmartgrid.adaptadores.digital_twin.muestra_radial import muestra
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = me.ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=None,
                        paso_consigna_pu=0.01)
RED_REAL = os.environ.get('CSG_RED_SISTEMA', '')


def _red():
    return me.red_sintetica(3, sistemas=1, sets=1, alimentadores=2, barras=5, carga_mw=0.3)


def _pgm():
    from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf

    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')


def _ramal_monofasico(p_mw: float = 1.6):
    """Un troncal trifásico de 10 kV y un ramal de la fase A con ``p_mw``: con 0,2 kA de Inom, 1,6 MW van al 46 % de la
    corriente equilibrada del ramal y a casi el 140 % en su fase."""
    def nodo(letras, **extra):
        return {'kv': 10.0, 'letras': letras, 'p_mw': 0.0, 'q_mvar': 0.0, **extra}

    def linea(i, a, b, letras):
        return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': 0.05, 'x_ohm': 0.05,
                'r0_ohm': 0.15, 'x0_ohm': 0.15, 'inom_ka': 0.2, 'km': 0.5, 'letras': letras, 'fases': len(letras)}

    nodos = {'S': nodo('ABC', fuente=True, v_pu=1.0), 'T1': nodo('ABC', p_mw=0.1, q_mvar=0.02),
             'T2': nodo('ABC', p_mw=0.1, q_mvar=0.02),
             'R1': nodo('A', p_mw=p_mw, q_mvar=0.0, carga_fases_mw={'A': p_mw}, carga_fases_mvar={'A': 0.0})}
    ramas = [linea('L1', 'S', 'T1', 'ABC'), linea('L2', 'T1', 'T2', 'ABC'), linea('LR', 'T1', 'R1', 'A')]
    return {'nodos': nodos, 'ramas': ramas}


# ------------------------------------------------------------------ el entorno MASAC (EntornoAgente)
def test_114_rf114_el_tramo_de_fases_dice_la_minima_de_cada_fase_el_desequilibrio_y_la_carga():
    """114:RF-114 — la mínima de cada fase de la zona (1 si ninguna barra la tiene), el mayor desequilibrio entre las
    fases presentes de una barra, la carga de la fase más cargada de sus ramas (la equilibrada donde no la hay) y la
    marca del flujo por fases."""
    t = {'N1': (0.97, 0.99, 1.0), 'N2': (0.93, 0.0, 0.0), 'N3': (0.96, 0.98, 0.95)}
    assert me.TAM_FASES == 6
    assert me.tramo_de_fases(t, ['N1', 'N2', 'N3'], True, {'L1': 120.0}, ['L1', 'L2'], {'L1': 40.0, 'L2': 80.0}) == \
        pytest.approx([0.93, 0.98, 0.95, 0.03, 1.2, 1.0])
    # Equilibrado: tensiones a 1, sin desequilibrio, la carga equilibrada y la marca en cero.
    assert me.tramo_de_fases({}, ['N1'], False, {}, ['L2'], {'L2': 80.0}) == pytest.approx([1.0, 1.0, 1.0, 0.0, 0.8, 0.0])
    m = type('M', (), {'ids': ['N1', 'N2']})()
    assert me.tension_por_fase(m, {'v_fases': np.array([[1.0, 0.9, 0.95], [np.nan, 0.92, np.nan]])}) == {
        'N1': (1.0, 0.9, 0.95), 'N2': (0.0, 0.92, 0.0)}
    assert me.tension_por_fase(m, {'v': [1.0, 1.0]}) == {}


def test_114_rf114_la_carga_de_cada_rama_es_la_de_su_fase_mas_cargada():
    """114:RF-114 — ``carga_por_fase``: la mayor de las dos aristas de cada rama sobre su Inom, en la base de
    ``m.inom``; sin corriente por fases (``nan``) o sin Inom, la rama no entra."""
    m = type('M', (), {'ramas': ['L1', 'L1', 'T1', 'T1', 'L2', 'L2'],
                       'inom': np.array([0.5, 0.5, 0.2, 0.2, 0.0, 0.0])})()
    i = np.array([0.6, 0.55, np.nan, np.nan, 0.3, 0.3])
    assert mo.carga_por_fase(m, i) == {'L1': pytest.approx(120.0)}
    assert mo.carga_por_fase(m, None) == {}


def test_114_rf114_con_el_motor_por_fases_el_alimentador_ve_sus_fases(monkeypatch):
    """114:RF-114 — con ``MotorAbiertoFases`` la observación del alimentador lleva el tramo de las fases (seis valores),
    la sobrecarga se mide con la fase más cargada y el flujo dice que fue por fases; sin él, las dimensiones de siempre."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    def por_fases(sis, s, **kw):
        n = len(s)
        vf = np.ones((n, 3))
        vf[1:, 0] = 0.93                                      # la fase A cae en todo lo que no es la fuente
        i = np.full(len(sis._arista[0]), 5.0)                 # una fase muy por encima de cualquier Inom
        return Solucion(v=vf.min(axis=1), theta=np.zeros(n), iteraciones=3, convergio=True, perdidas_pu=0.0,
                        s_fuentes=np.zeros(n, dtype=complex), v_fases=vf, i_ramas=i, motor='pgm')

    monkeypatch.setattr(flujo_fases, 'resolver_red', por_fases)
    g = _red()
    con = me.EntornoAgente(g, P, evaluador=me.MotorAbiertoFases())
    sin = me.EntornoAgente(g, P)
    assert con.fases and not sin.fases
    assert con.dimensiones()['alimentador'][0] == sin.dimensiones()['alimentador'][0] + me.TAM_FASES
    assert con.dimensiones() == me.dimensiones_de(P, fases=True) and sin.dimensiones() == me.dimensiones_de(P)
    obs, _info = con.reset(seed=1)
    sin.reset(seed=1)
    alimentador = next(a for a in con.possible_agents if a.startswith('alimentador:'))
    tramo = list(obs[alimentador]['observation'][-me.TAM_FASES:] if isinstance(obs[alimentador], dict)
                 else obs[alimentador][-me.TAM_FASES:])
    assert tramo[0] < 0.94 and tramo[1] == 1.0 and tramo[2] == 1.0, tramo
    assert tramo[3] > 0.06 and tramo[5] == 1.0, tramo
    e = con.estado
    assert e.carga_fases, 'la carga de la fase más cargada de cada rama'
    ramas = con._ramas_de[alimentador]
    esperada = max(e.carga_fases.get(r, e.carga_rama.get(r, 0.0)) for r in ramas)
    assert tramo[4] == pytest.approx(esperada / 100, rel=1e-6)
    assert tramo[4] > max(e.carga_rama.get(r, 0.0) for r in ramas) / 100, 'la de su fase, no la equilibrada'
    assert e.maxima.sobrecarga > sin.estado.maxima.sobrecarga, 'la sobrecarga de la fase entra en la medida'


def test_114_rf114_sin_motor_por_fases_el_flujo_es_equilibrado_y_se_marca(monkeypatch):
    """114:RF-114 — sin motor por fases (o con una red sin fases) el evaluador da el flujo equilibrado con su aviso, y
    la marca del tramo queda en cero: el agente sabe que no vio las fases."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases, motores_flujo

    def ninguno(*_a, **_k):
        raise motores_flujo.MotorNoDisponible('no instalado')

    monkeypatch.setattr(flujo_fases, 'pgm_fases', ninguno)
    monkeypatch.setattr(flujo_fases, 'dss_fases', ninguno)
    g = _red()
    for d in g['nodos'].values():
        d['letras'] = 'ABC'
    primera = next(n for n, d in g['nodos'].items() if not d.get('fuente') and float(d.get('p_mw') or 0) > 0)
    g['nodos'][primera]['letras'] = 'A'
    r = me.MotorAbiertoFases().predecir(g)
    assert r['convergio'] and r['por_fases'] is False and 'v_fases' not in r and 'carga_fases' not in r
    assert any('equilibrado' in a for a in r['avisos']), r['avisos']
    e = me.EntornoAgente(g, P, evaluador=me.MotorAbiertoFases())
    obs, _info = e.reset(seed=1)
    alimentador = next(a for a in e.possible_agents if a.startswith('alimentador:'))
    vector = obs[alimentador]['observation'] if isinstance(obs[alimentador], dict) else obs[alimentador]
    tramo = list(vector[-me.TAM_FASES:])
    assert tramo[:4] == [1.0, 1.0, 1.0, 0.0] and tramo[5] == 0.0, tramo
    equilibrada = max((e.estado.carga_rama.get(x, 0.0) for x in e._ramas_de[alimentador]), default=0.0)
    assert tramo[4] == pytest.approx(equilibrada / 100), 'sin fases, la carga equilibrada'


def test_114_rf114_el_paso_por_subred_conserva_la_sobrecarga_de_la_fase(monkeypatch):
    """114:RF-114, 114:RF-41 — con ``por_subred`` el paso se mide con la carga de la fase más cargada (la de la última
    red entera más lo que cambió la subred), no con la equilibrada: una obra que no toca la fase sobrecargada no la
    hace desaparecer, y el estado lleva la misma carga por fase con que se midió."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    def por_fases(sis, s, **kw):
        n = len(s)
        vf = np.ones((n, 3))
        i = np.full(len(sis._arista[0]), 5.0)                 # todas las fases muy por encima de su Inom, y quedan
        return Solucion(v=vf.min(axis=1), theta=np.zeros(n), iteraciones=3, convergio=True, perdidas_pu=0.0,
                        s_fuentes=np.zeros(n, dtype=complex), v_fases=vf, i_ramas=i, motor='pgm')

    monkeypatch.setattr(flujo_fases, 'resolver_red', por_fases)
    e = me.EntornoAgente(_red(), P, evaluador=me.MotorAbiertoFases(), por_subred=True)
    obs, _info = e.reset(seed=1)
    inicial = e.estado.maxima.sobrecarga
    assert inicial > 0
    con_obra = [a for a in e.agents if a.startswith('alimentador:') and obs[a]['action_mask'][1:].any()]
    assert con_obra, 'algún alimentador tiene una obra que hacer'
    accion = int(np.flatnonzero(obs[con_obra[0]]['action_mask'][1:])[0]) + 1
    _o, _r, terminados, truncados, _i = e.step({a: accion if a == con_obra[0] else me.NADA for a in e.agents})
    assert not (any(terminados.values()) or any(truncados.values())), 'la fase sigue sobrecargada'
    assert e.estado.motor.endswith('(subred)') and e.flujos_subred == 2
    entera = e.medir(e.grafo, e.bancos_agregados)
    assert e.estado.maxima.sobrecarga > 0, 'la sobrecarga de la fase no se pierde en el paso por subred'
    assert e.estado.maxima.sobrecarga == pytest.approx(entera.maxima.sobrecarga, rel=0.05)
    assert e.estado.carga_fases and set(e.estado.carga_fases) == set(entera.carga_fases)


def test_114_rf114_el_alimentador_no_ve_las_fases_que_su_barra_no_tiene():
    """114:RF-114 — con power-grid-model de verdad, la barra del ramal de la fase A lleva 0 en B y C, y su tramo no
    tiene desequilibrio: pgm resuelve las tres fases de cada nodo y daba tensión (≈1 p.u.) en las que la barra no tiene,
    que entraban en la mínima de B y C y en un desequilibrio falso; con OpenDSS salían ``nan``, y la misma red daba otra
    observación según el motor."""
    _pgm()
    g = _ramal_monofasico()
    m = muestra(g)
    r = me.MotorAbiertoFases(motor='pgm').predecir(g)
    assert r['por_fases'] and r['motor'] == 'pgm', r.get('avisos')
    t = me.tension_por_fase(m, r)
    assert t['R1'][0] > 0.5 and t['R1'][1] == 0.0 and t['R1'][2] == 0.0, t['R1']
    tramo = me.tramo_de_fases({'R1': t['R1']}, ['R1'], True)
    assert tramo[1] == 1.0 and tramo[2] == 1.0 and tramo[3] == 0.0, tramo


def _reguladores_en_red(g):
    """Un regulador con consigna 1,0 p.u. y ±10 % en la primera rama entre dos barras que no son fuente."""
    m = muestra(g)
    fuentes = {n for n, d in g['nodos'].items() if d.get('fuente')}
    rama = next(r for r in g['ramas'] if r['desde'] not in fuentes and r['hasta'] not in fuentes
                and m.ids.index(r['hasta']) > 0)
    return {**g, 'reguladores': [{'rama': rama['id'], 'consigna_pu': 1.0, 'rango_pct': 10.0}]}


def test_114_rf114_el_regulador_lleva_tambien_las_tensiones_de_cada_fase(monkeypatch):
    """114:RF-114, 114:RF-98 — aguas abajo de un regulador las fases que ve el alimentador salen reguladas, como la
    tensión por barra con que se miden las violaciones: la mínima de las fases presentes de cada barra es su tensión.
    Antes la barra subía a la consigna y sus fases seguían en 0,93: la observación mostraba una subtensión que la
    recompensa ya no castigaba."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    def por_fases(sis, s, **kw):
        n = len(s)
        vf = np.ones((n, 3))
        vf[1:, 0] = 0.93
        return Solucion(v=vf.min(axis=1), theta=np.zeros(n), iteraciones=3, convergio=True, perdidas_pu=0.0,
                        s_fuentes=np.zeros(n, dtype=complex), v_fases=vf, i_ramas=np.zeros(len(sis._arista[0])),
                        motor='pgm')

    monkeypatch.setattr(flujo_fases, 'resolver_red', por_fases)
    g = _reguladores_en_red(_red())
    e = me.EntornoAgente(g, P, evaluador=me.MotorAbiertoFases())
    e.reset(seed=1)
    reguladas = [n for n, x in e.estado.tension.items() if x > 0.99]
    assert reguladas, 'el regulador sube alguna barra a su consigna'
    for n, t in e.estado.tension_fases.items():
        presentes = [x for x in t if x > 0]
        assert min(presentes) == pytest.approx(e.estado.tension[n], abs=1e-9), (n, t, e.estado.tension[n])


def test_114_rf114_sin_converger_por_fases_prueba_newton_antes_del_barrido_radial(monkeypatch):
    """114:RF-114, 083:RF-17 — si el flujo por fases (o el Z-bus en que cae una red sin letras) no converge,
    ``MotorAbiertoFases`` prueba Newton, como ``MotorAbierto``, antes del barrido radial que no ve los lazos de una
    transferencia a medio hacer; la marca de fases queda en falso y se dice en sus avisos."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    def no_converge(sis, s, **kw):
        n = len(s)
        return Solucion(v=np.zeros(n), theta=np.zeros(n), iteraciones=50, convergio=False, perdidas_pu=0.0,
                        s_fuentes=np.zeros(n, dtype=complex), motor='zbus')

    pedidos: list[str] = []

    def newton(sis, s, motor):
        pedidos.append(motor)
        n = len(s)
        return Solucion(v=np.full(n, 0.97), theta=np.zeros(n), iteraciones=4, convergio=True, perdidas_pu=0.001,
                        s_fuentes=np.zeros(n, dtype=complex)), 'newton'

    monkeypatch.setattr(flujo_fases, 'resolver_red', no_converge)
    monkeypatch.setattr(me, 'resolver_con', newton)
    r = me.MotorAbiertoFases().predecir(_red())
    assert pedidos == ['newton'], 'el Z-bus ya no convergió: Newton directamente'
    assert r['convergio'] and r['motor'] == 'newton' and r['por_fases'] is False and 'v_fases' not in r
    assert np.allclose(r['v'], 0.97)
    assert any('newton' in a.lower() for a in r['avisos']), r['avisos']


def test_114_rf114_el_paso_por_subred_sigue_las_tensiones_de_cada_fase(monkeypatch):
    """114:RF-114, 114:RF-41 — con ``por_subred`` las tensiones de cada fase siguen las obras del paso (la última red
    entera más lo que cambió la subred), como la tensión por barra: antes quedaban congeladas en la medida del reset
    hasta terminar, con la marca de flujo por fases en 1, y un banco que subía la fase A no cambiaba el tramo."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    def por_fases(sis, s, **kw):
        # La fase A baja con la reactiva que consume la red: un banco la sube, sin sacarla de la subtensión.
        n = len(s)
        vf = np.ones((n, 3))
        vf[:, 0] = 0.90 - 0.1 * float(np.imag(s).sum())
        return Solucion(v=vf.min(axis=1), theta=np.zeros(n), iteraciones=3, convergio=True, perdidas_pu=0.0,
                        s_fuentes=np.zeros(n, dtype=complex), v_fases=vf, i_ramas=np.zeros(len(sis._arista[0])),
                        motor='pgm')

    monkeypatch.setattr(flujo_fases, 'resolver_red', por_fases)
    e = me.EntornoAgente(_red(), P, evaluador=me.MotorAbiertoFases(), por_subred=True)
    obs, _info = e.reset(seed=1)
    antes = dict(e.estado.tension_fases)
    eleccion = None
    for a in e.agents:
        if not a.startswith('alimentador:'):
            continue
        for i, x in enumerate(e.huecos[a]):
            if x is not None and x.tipo == 'banco' and obs[a]['action_mask'][i]:
                eleccion = (a, i)
                break
        if eleccion:
            break
    assert eleccion, 'algún alimentador tiene un banco que poner'
    a, i = eleccion
    _o, _r, terminados, truncados, _i = e.step({x: i if x == a else me.NADA for x in e.agents})
    assert not (any(terminados.values()) or any(truncados.values())), 'la fase A sigue baja'
    assert e.estado.motor.endswith('(subred)')
    entera = e.medir(e.grafo, e.bancos_agregados)
    cambiadas = [n for n in antes if e.estado.tension_fases[n][0] > antes[n][0] + 1e-6]
    assert cambiadas, 'el banco sube la fase A en el tramo del paso por subred'
    # En la zona del alimentador de la obra, las fases del paso son las de la red entera; en todas, la fase peor es la
    # tensión por barra del paso (lo que la obra cambia en los vecinos lo mide la red entera al terminar, RF-41).
    for n in e.estructura[a].nodos:
        assert e.estado.tension_fases[n] == pytest.approx(entera.tension_fases[n], abs=1e-9), n
    for n, t in e.estado.tension_fases.items():
        assert min(x for x in t if x > 0) == pytest.approx(e.estado.tension[n], abs=1e-9), n


# ------------------------------------------------------------------ MAPPO-GAT (EntornoObras y madrl_politica)
def test_114_rf114_el_entorno_de_obras_mide_por_fases_si_se_pide():
    """114:RF-114 — ``EntornoObras(por_fases=True)`` mide con el flujo por fases del gemelo: el ramal monofásico al 46 %
    equilibrado va a casi el 140 % en su fase y cuenta como sobrecarga; sin pedirlo, la medida de siempre."""
    _pgm()
    g = _ramal_monofasico()
    m = muestra(g)
    sol = mo.flujo_por_fases(m)
    assert sol is not None and sol.v_fases is not None
    fase = mo.carga_por_fase(m, sol.i_ramas)
    equilibrada = mo.cargas_de_rama(m, np.asarray(sol.v), np.asarray(sol.theta))
    assert fase['LR'] > 100.0 > equilibrada['LR'], (fase, equilibrada)
    assert fase['LR'] / equilibrada['LR'] == pytest.approx(3.0, rel=0.1), 'tres veces la corriente equilibrada'
    zonas = {'A': list(g['nodos'])}
    por_fases = mo.EntornoObras(g, zonas, OBRAS, por_fases=True)
    siempre = mo.EntornoObras(g, zonas, OBRAS)
    assert por_fases.por_fases and not siempre.por_fases
    assert por_fases.estado.sobrecarga > 0 and siempre.estado.sobrecarga == 0
    assert por_fases.estado.vm_min < siempre.estado.vm_min, 'la fase A cae más que la media de las tres'


def test_114_rf114_la_observacion_del_grafo_lleva_la_tension_de_cada_fase_con_su_version():
    """114:RF-114 — con fases, cada barra lleva la tensión de A, B y C (0 en la que no tiene) y la marca del flujo por
    fases, con la observación ``OBSERVACION_FASES``; sin pedirlo, la ``gatv2-escalera-v3`` de siempre."""
    _pgm()
    from convertersmartgrid.adaptadores import madrl_politica as mp

    assert mp.OBSERVACION == 'gatv2-escalera-v3' and mp.OBSERVACION_FASES != mp.OBSERVACION
    g = _ramal_monofasico()
    zonas = {'A': list(g['nodos'])}
    plano = mo.EntornoPlano(mo.EntornoObras(g, zonas, OBRAS, por_fases=True))
    plano.reiniciar()
    o = mp.observacion_grafo(plano)
    assert o['observacion'] == mp.OBSERVACION_FASES
    assert o['x'].shape == (len(g['nodos']), mp.RASGOS + mp.RASGOS_FASES)
    fila = o['x'][muestra(g).ids.index('R1'), mp.RASGOS:]
    assert fila[0] > 0.5 and fila[1] == 0.0 and fila[2] == 0.0 and fila[4] == 1.0, fila
    # La carga de la fase A del ramal (casi el 140 %), no la equilibrada (46 %): la barra lo dice aunque su tensión
    # siga en norma.
    assert fila[3] > 1.0, fila
    sin = mp.observacion_grafo(plano, fases=False)
    assert sin['observacion'] == mp.OBSERVACION and sin['x'].shape[1] == mp.RASGOS
    assert np.array_equal(sin['x'], o['x'][:, :mp.RASGOS]), 'lo de siempre no cambia'
    # Una red sin letras: la equilibrada en las tres fases y la marca en cero.
    plano_eq = mo.EntornoPlano(mo.EntornoObras(
        {'nodos': {n: {k: v for k, v in d.items() if k != 'letras'} for n, d in g['nodos'].items()},
         'ramas': [{k: v for k, v in r.items() if k not in ('letras', 'fases')} for r in g['ramas']]},
        zonas, OBRAS, por_fases=True))
    plano_eq.reiniciar()
    xe = mp.observacion_grafo(plano_eq)['x']
    assert np.allclose(xe[:, mp.RASGOS:mp.RASGOS + 3], xe[:, [mp.RASGOS - 1] * 3]) and not xe[:, -1].any()
    assert 0.0 < xe[muestra(g).ids.index('R1'), mp.RASGOS + 3] < 1.0, 'sin fases, la carga equilibrada'


def test_114_rf114_la_politica_por_fases_se_guarda_y_abre_con_su_observacion(tmp_path):
    """114:RF-114 — la política por fases tiene su primera capa más ancha, se guarda con ``OBSERVACION_FASES`` y se abre
    con ella; con la observación que no es la suya, un error que lo dice."""
    _pgm()
    torch = pytest.importorskip('torch')
    pytest.importorskip('torch_geometric')
    from convertersmartgrid.adaptadores import madrl_politica as mp

    g = _ramal_monofasico()
    plano = mo.EntornoPlano(mo.EntornoObras(g, {'A': list(g['nodos'])}, OBRAS, por_fases=True))
    plano.reiniciar()
    o = mp.observacion_grafo(plano)
    torch.manual_seed(0)
    politica = mp.crear_politica(fases=True)
    with torch.no_grad():
        logits, _v = politica(o)
    assert len(logits) == len(o['mascara'])
    with pytest.raises(mp.PoliticaError, match='observación'):
        mp.crear_politica()(o)
    manifiesto = mp.guardar_mappo(tmp_path / 'm', politica, OBRAS, [('g.json', g)])
    assert manifiesto['observacion'] == mp.OBSERVACION_FASES
    abierta = mp.cargar_mappo(tmp_path / 'm')
    assert abierta.fases and abierta.observacion == mp.OBSERVACION_FASES
    with torch.no_grad():
        assert torch.allclose(abierta(o)[0], logits)
    assert json.loads((tmp_path / 'm' / mp.MANIFIESTO).read_text(encoding='utf-8'))['observacion'] == \
        mp.OBSERVACION_FASES


def test_114_rf114_la_sombra_mide_con_la_medida_de_su_politica(monkeypatch):
    """114:RF-114 — la propuesta en sombra de una política por fases mide sus pasos con ``EntornoObras(por_fases=True)``,
    la de su entrenamiento; la de siempre, con el barrido equilibrado."""
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.adaptadores import mappo_sombra as ms

    vistos: list[bool] = []

    class _Alto(Exception):
        pass

    def entorno(*_a, por_fases=False, **_k):
        vistos.append(por_fases)
        raise _Alto

    monkeypatch.setattr(ms, 'EntornoObras', entorno)
    for fases in (True, False):
        politica = type('Politica', (), {'familia': mp.FAMILIA, 'fases': fases})()
        with pytest.raises(_Alto):
            ms.proponer_mappo_en_sombra(_red(), P, politica)
    assert vistos == [True, False]


def test_114_rf114_nsga2_por_sistema_optimiza_cada_alimentador_por_fases(monkeypatch):
    """114:RF-114 — ``control_nsga2_sistema`` optimiza la subred de cada alimentador con la medida de su entorno: por
    fases, el ramal monofásico al 140 % en su fase entra en la búsqueda; y ``comparar_controles`` la propaga."""
    _pgm()
    g = _ramal_monofasico()
    entorno = mo.EntornoObras(g, {'A': list(g['nodos'])}, OBRAS, por_fases=True)
    assert not entorno.por_zona['A'].en_norma and entorno.acciones['A']
    medidas: list[tuple[bool, float]] = []

    def nsga2(sub, **_k):
        medidas.append((sub.por_fases, sub.estado.sobrecarga))
        return {'evaluaciones': 0, 'en_norma': False, 'costo': 0.0}

    monkeypatch.setattr(mo, 'control_nsga2', nsga2)
    mo.control_nsga2_sistema(entorno)
    assert medidas and medidas[0][0] is True and medidas[0][1] > 0, medidas
    r = mo.comparar_controles(g, {'A': list(g['nodos'])}, OBRAS, lambda e: {'por_fases': e.por_fases},
                              por_fases=True)
    assert r['nsga2'] == {'por_fases': True} and r['inicio']['sobrecarga'] > 0


# ------------------------------------------------------------------ la red real (CSG_RED_SISTEMA)
@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
def test_114_rf114_la_red_real_da_sus_fases_o_dice_que_no_trae_letras():
    """114:RF-114, 082:RF-19, RF-20 — sobre el grafo de un sistema real, el evaluador por fases da la tensión de cada
    fase de cada barra y la observación la lleva con la marca en 1; si el grafo no trae las letras de fase, lo dice en
    sus avisos, va equilibrado y la observación lleva la equilibrada con la marca en 0."""
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.adaptadores.digital_twin.muestra_radial import (
        ModeloRadial,
        tiene_letras,
    )

    grafo = json.loads((Path(RED_REAL) / 'grafo.json').read_text(encoding='utf-8'))
    m = muestra(grafo)
    r = me.MotorAbiertoFases().predecir(grafo)
    assert r['convergio'], r.get('avisos')
    radial = ModeloRadial().predecir(grafo)
    v = np.asarray(radial['v'])
    columnas = mp.rasgos_de_fases(m, v, np.asarray(radial['theta']))
    assert columnas.shape == (len(m.ids), mp.RASGOS_FASES)
    assert (columnas[:, 3] >= 0).all() and columnas[:, 3].any(), 'la carga de las ramas de cada barra'
    if tiene_letras(grafo):
        assert r['por_fases'] is True and np.asarray(r['v_fases']).shape == (len(m.ids), 3)
        tensiones = me.tension_por_fase(m, r)
        assert len(tensiones) == len(m.ids)
        assert columnas[:, 4].all(), 'la observación dice que vio las fases'
        assert np.allclose(columnas[:, :3], [tensiones[n] for n in m.ids])
        assert r['carga_fases'], 'la carga de la fase más cargada de cada rama'
    else:
        assert m.aviso_fases and 'equilibrado' in m.aviso_fases
        assert r['por_fases'] is False and 'v_fases' not in r
        assert m.aviso_fases in r['avisos'], r['avisos']
        assert not columnas[:, 4].any(), 'la observación dice que no vio las fases'
        assert np.allclose(columnas[:, :3], v[:, None])

def test_114_rf114_mappo_tambien_ve_las_fases_reguladas(monkeypatch):
    """114:RF-114, 114:RF-98 — en la observación de MAPPO-GAT, aguas abajo de un regulador las fases suben con el mismo
    factor que con_reguladores da a su barra, como en MASAC. Antes salían a 0,93 con la barra ya en su consigna."""
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra
    from convertersmartgrid.adaptadores.madrl_obras import con_reguladores

    g = _reguladores_en_red(_red())
    m = muestra(g)
    n = len(m.ids)
    vf = np.ones((n, 3))
    vf[1:, 0] = 0.93
    sol = Solucion(v=vf.min(axis=1), theta=np.zeros(n), iteraciones=3, convergio=True, perdidas_pu=0.0,
                   s_fuentes=np.zeros(n, dtype=complex), v_fases=vf, motor='pgm')
    monkeypatch.setattr(mp, 'flujo_por_fases', lambda _m: sol)
    monkeypatch.setattr(mp, 'tension_de_fases_presentes', lambda _m, x: np.asarray(x, dtype=float))
    rasgos = mp.rasgos_de_fases(m, np.ones(n), np.zeros(n), g)
    regulada = con_reguladores(g, m, sol.v)
    subidas = [i for i in range(n) if regulada[i] > sol.v[i] + 1e-6]
    assert subidas, 'el regulador sube alguna barra'
    for i in subidas:
        assert rasgos[i, :3].min() == pytest.approx(regulada[i], abs=1e-9)
    sin_grafo = mp.rasgos_de_fases(m, np.ones(n), np.zeros(n))
    assert sin_grafo[subidas[0], :3].min() == pytest.approx(0.93)


# ------------------------------------------------------------------ 114 T48: las letras desde el DGS de la conversión
def _dgs_sintetico(tmp_path):
    """Un DGS del conversor con una barra trifásica S, otra T1, un ramal de una fase (``nlnph`` 1) que toma la fase B de
    T1 (``it2p1`` = 1) hasta R1 (``phtech`` 6: una fase) y una carga en R1 escrita por igual en sus tres columnas."""
    texto = '\n'.join([
        '$$ElmTerm;FID(a:40);OP(a:1);loc_name(a:40);phtech(i)',
        '1;C;S;0', '2;C;T1;0', '3;C;R1;6',
        '$$TypLne;FID(a:40);OP(a:1);loc_name(a:40);nlnph(i)',
        '10;C;TRI;3', '11;C;MONO;1',
        '$$ElmLne;FID(a:40);OP(a:1);loc_name(a:40);typ_id(p)',
        '20;C;L1;10', '21;C;LR;11',
        '$$ElmLod;FID(a:40);OP(a:1);loc_name(a:40);plini(r);qlini(r);outserv(i);i_sym(i);plinir(r);plinis(r);'
        'plinit(r);qlinir(r);qlinis(r);qlinit(r)',
        '30;C;C1;0.5;0.1;0;1;0.1666666667;0.1666666667;0.1666666667;0.0333333333;0.0333333333;0.0333333333',
        '$$StaCubic;FID(a:40);OP(a:1);loc_name(a:40);fold_id(p);obj_bus(i);obj_id(p);it2p1(i);it2p2(i);it2p3(i)',
        '40;C;a;1;0;20;0;1;2', '41;C;b;2;1;20;0;1;2',
        '42;C;c;2;0;21;1;0;2', '43;C;d;3;1;21;0;1;2',
        '44;C;e;3;0;30;0;1;2',
    ])
    ruta = tmp_path / 'RED.dgs'
    ruta.write_text(texto + '\n', encoding='latin-1')
    return ruta


def _grafo_sin_letras():
    def i(clase, n):
        return f'{clase}:Network Model.IntPrjfolder\\Red.ElmNet\\{n}.{clase}'

    def nodo(**extra):
        return {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'carga_p_mw': 0.0, 'carga_q_mvar': 0.0, **extra}

    nodos = {i('ElmTerm', 'S'): nodo(fuente=True, v_pu=1.0), i('ElmTerm', 'T1'): nodo(),
             i('ElmTerm', 'R1'): nodo(p_mw=1.0, q_mvar=0.2, carga_p_mw=1.0, carga_q_mvar=0.2),
             i('ElmTerm', 'Q'): nodo()}
    ramas = [{'id': i('ElmLne', n), 'clase': 'ElmLne', 'desde': i('ElmTerm', a), 'hasta': i('ElmTerm', b),
              'cerrada': True, 'r_ohm': 0.05, 'x_ohm': 0.05, 'inom_ka': 0.2, 'km': 0.5, 'fases': f}
             for n, a, b, f in (('L1', 'S', 'T1', 3.0), ('LR', 'T1', 'R1', 1.0), ('LQ', 'T1', 'Q', 3.0))]
    return {'version': 3, 'nodos': nodos, 'ramas': ramas}


def test_114_rf114_t48_las_letras_salen_del_dgs_de_la_conversion(tmp_path):
    """114:RF-114, 082:RF-19, RF-20 — un grafo leído sin letras toma las del DGS de su conversión: el ramal de una fase
    toma la fase B de su barra por su cubículo, su barra queda «B», su carga va entera a B con el total del grafo (la
    escala que leyó DIgSILENT), y lo que no está en el DGS se cuenta en el informe sin inventarle nada."""
    from convertersmartgrid.adaptadores.digital_twin.fases_del_dgs import con_letras_del_dgs
    from convertersmartgrid.adaptadores.digital_twin.flujo_fases import aviso_sin_letras, tiene_letras

    g = _grafo_sin_letras()
    assert aviso_sin_letras(g) and not tiene_letras(g)
    nuevo, informe = con_letras_del_dgs(g, _dgs_sintetico(tmp_path))
    assert 'letras' not in next(iter(g['nodos'].values())), 'el grafo de entrada no cambia'
    por_nombre = {k.split('\\')[-1]: d for k, d in nuevo['nodos'].items()}
    ramas = {r['id'].split('\\')[-1]: r for r in nuevo['ramas']}
    assert por_nombre['S.ElmTerm']['letras'] == 'ABC' and por_nombre['T1.ElmTerm']['letras'] == 'ABC'
    assert ramas['LR.ElmLne']['letras'] == 'B' and por_nombre['R1.ElmTerm']['letras'] == 'B'
    assert por_nombre['R1.ElmTerm']['carga_fases_mw'] == pytest.approx({'B': 1.0})
    assert por_nombre['R1.ElmTerm']['carga_fases_mvar'] == pytest.approx({'B': 0.2})
    assert tiene_letras(nuevo) and aviso_sin_letras(nuevo) is None
    assert informe['aplicado'] and informe['barras_sin_pareja'] == 1 and informe['ramas_sin_pareja'] == 1
    assert informe['ramas_de_menos_de_tres'] == 1 and len(informe['huella']) == 64
    assert nuevo['alcance_fisico']['fases_de']['origen'] == 'dgs'
    # Lo leído de DIgSILENT manda: un grafo que ya trae letras no se toca.
    otra, segundo = con_letras_del_dgs(nuevo, _dgs_sintetico(tmp_path))
    assert not segundo['aplicado'] and otra == nuevo


def test_114_t48_la_herramienta_escribe_el_grafo_con_letras(tmp_path, capsys):
    """114:RF-114, 082:RF-19 — ``tools/fases_del_grafo.py`` escribe el grafo con sus letras en otra ruta y dice su informe;
    con una barra sin pareja en el DGS sale con 2, y nunca escribe sobre el grafo de entrada."""
    import importlib.util

    spec = importlib.util.spec_from_file_location('fases_del_grafo', Path(__file__).parents[1] / 'tools' /
                                                  'fases_del_grafo.py')
    herramienta = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(herramienta)
    g = _grafo_sin_letras()
    entrada = tmp_path / 'grafo.json'
    entrada.write_text(json.dumps(g), encoding='utf-8')
    assert herramienta.main(['--grafo', str(entrada), '--dgs', str(_dgs_sintetico(tmp_path)),
                             '--salida', str(entrada)]) == 1
    assert herramienta.main(['--grafo', str(entrada), '--dgs', str(_dgs_sintetico(tmp_path)),
                             '--salida', str(tmp_path / 'f.json')]) == 2
    del g['nodos'][next(k for k in g['nodos'] if k.endswith('\\Q.ElmTerm'))]
    g['ramas'] = [r for r in g['ramas'] if not r['id'].endswith('LQ.ElmLne')]
    entrada.write_text(json.dumps(g), encoding='utf-8')
    salida = tmp_path / 'grafo_fases.json'
    assert herramienta.main(['--grafo', str(entrada), '--dgs', str(_dgs_sintetico(tmp_path)),
                             '--salida', str(salida)]) == 0
    assert capsys.readouterr().out.count('"aplicado": true') == 2, 'el informe de las dos que leyeron el DGS'
    escrito = json.loads(salida.read_text(encoding='utf-8'))
    assert all('letras' in d for d in escrito['nodos'].values())


@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
def test_114_rf114_t48_la_red_real_trae_sus_tres_fases_y_se_ve_el_ramal_monofasico():
    """114:RF-114, 082:RF-19, RF-21, RF-22 (T48) — el grafo de un sistema real leído sin letras (``CSG_RED_SISTEMA``,
    2026-11-28) toma las suyas del DGS de la misma conversión, que va en la misma carpeta: ninguna barra ni rama queda
    sin pareja, el evaluador por fases resuelve la red con sus tres fases, MAPPO-GAT y MASAC lo marcan en su observación,
    y un tramo de una fase cargado se ve: su fase lleva carga, las que no tiene van en 0 y su carga es mayor que la
    equilibrada; el alimentador que lo tiene ve el desequilibrio entre las fases de sus barras."""
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.adaptadores.digital_twin.fases_del_dgs import con_letras_del_dgs
    from convertersmartgrid.adaptadores.digital_twin.flujo_fases import tiene_letras
    from convertersmartgrid.adaptadores.digital_twin.muestra_radial import ModeloRadial
    from convertersmartgrid.adaptadores.madrl_obras import cargas_de_rama
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, parametros_de

    carpeta = Path(RED_REAL)
    dgs = sorted(carpeta.glob('*.dgs'))
    if not dgs:
        pytest.skip('CSG_RED_SISTEMA no trae el DGS de la conversión con que se importó su proyecto (114 T48): sin él '
                    'no hay letras de fase que dar a su grafo')
    grafo, informe = con_letras_del_dgs(json.loads((carpeta / 'grafo.json').read_text(encoding='utf-8')), dgs[0])
    assert informe['aplicado'] and informe['barras_sin_pareja'] == 0 and informe['ramas_sin_pareja'] == 0, informe
    assert informe['barras_sin_letras'] == 0 and informe['ramas_de_menos_de_tres'] > 0, informe
    assert tiene_letras(grafo)
    r = me.MotorAbiertoFases().predecir(grafo)
    assert r['convergio'] and r['por_fases'] is True and r['estudio'] == 'flujo_desequilibrado', r.get('avisos')
    m = muestra(grafo)
    assert np.asarray(r['v_fases']).shape == (len(m.ids), 3)
    tensiones = me.tension_por_fase(m, r)
    # Un tramo de una fase cargado: carga en su fase, 0 en las otras, y más que la equilibrada.
    equilibrada = cargas_de_rama(m, np.asarray(r['v']), np.asarray(r['theta']))
    mono = [x for x in grafo['ramas'] if x['clase'] == 'ElmLne' and len(x.get('letras') or 'ABC') == 1]
    assert mono, 'la red real tiene tramos de una fase'
    tramo = max(mono, key=lambda x: max(r['carga_fases_por_rama'].get(x['id']) or (0.0,)))
    por_fase = dict(zip('ABC', r['carga_fases_por_rama'][tramo['id']]))
    assert por_fase[tramo['letras']] > 1.0, por_fase
    assert all(v == 0.0 for k, v in por_fase.items() if k != tramo['letras']), por_fase
    assert r['carga_fases'][tramo['id']] > equilibrada.get(tramo['id'], 0.0), 'la fase lleva más que la equilibrada'
    extremo = next(n for n in (tramo['hasta'], tramo['desde']) if len(grafo['nodos'][n]['letras']) == 1)
    barra = tensiones[extremo]
    assert barra['ABC'.index(tramo['letras'])] > 0 and sum(1 for x in barra if x > 0) == 1, barra
    # MAPPO-GAT: la observación de cada barra lleva sus fases con la marca en 1.
    radial = ModeloRadial().predecir(grafo)
    columnas = mp.rasgos_de_fases(m, np.asarray(radial['v']), np.asarray(radial['theta']), grafo)
    assert columnas[:, 4].all(), 'MAPPO-GAT vio las fases'
    # MASAC: el alimentador del tramo ve sus fases, su desequilibrio y la carga de su fase.
    datos = json.loads((carpeta / 'parametros.json').read_text(encoding='utf-8'))
    e = EntornoAgente(grafo, parametros_de(datos), evaluador=me.MotorAbiertoFases())
    obs, _info = e.reset(seed=1)
    assert e.fases and e.estado.carga_fases
    alimentador = next(a for a in e.possible_agents if a.startswith('alimentador:')
                       and tramo['id'] in e._ramas_de[a])
    vector = obs[alimentador]['observation'] if isinstance(obs[alimentador], dict) else obs[alimentador]
    fases = list(vector[-me.TAM_FASES:])
    assert fases[5] == 1.0 and fases[3] > 0.0, fases
    assert fases[4] >= por_fase[tramo['letras']] / 100 - 1e-6, fases

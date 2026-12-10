"""Spec 117: los estudios del motor abierto sobre el grafo del gemelo, su despacho en paralelo a DIgSILENT, la web y lo
que piden los agentes (114:RF-114, RF-119).

Cada cifra se compara con un cálculo a mano o con un segundo motor independiente, nunca con el mismo motor (117:RF-9):
el cortocircuito con la fórmula de IEC 60909 y con pandapower, el flujo del oráculo con pandapower, la fiabilidad con
los puntos de carga calculados a mano (Billinton y Allan, cap. 7). Las redes son sintéticas y de tamaño sorteado o
mínimo: ninguna prueba fija cuántos alimentadores tiene la red.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.digital_twin import motores_flujo as mf
from convertersmartgrid.adaptadores.masac_entorno import (
    MotorAbiertoFases,
    red_sintetica,
)
from convertersmartgrid.adaptadores.motores_estudio import agentes as ag
from convertersmartgrid.adaptadores.motores_estudio import balance_y_tension as bt
from convertersmartgrid.adaptadores.motores_estudio import calibracion as cal
from convertersmartgrid.adaptadores.motores_estudio import caso as cs
from convertersmartgrid.adaptadores.motores_estudio import contingencias as ct
from convertersmartgrid.adaptadores.motores_estudio import cortocircuito as cc
from convertersmartgrid.adaptadores.motores_estudio import despacho as dp
from convertersmartgrid.adaptadores.motores_estudio import fiabilidad as fb
from convertersmartgrid.adaptadores.motores_estudio import red as rd
from convertersmartgrid.adaptadores.motores_estudio import temporales as tp
from convertersmartgrid.dominio import motor_estudios as me

LIMITES = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0}
KV = 10.0


def _pgm():
    mf._rutas_de_dependencias()
    pytest.importorskip('power_grid_model')


def _pandapower():
    pytest.importorskip('pandapower')


def _red_cc() -> dict:
    """Una fuente de 60 kV con su potencia de cortocircuito, una línea, un transformador D-YN y una línea de 10 kV."""
    return {'nodos': {'S': {'kv': 60.0, 'fuente': True, 'v_pu': 1.0, 'scc_mva': 300.0, 'scc_min_mva': 200.0,
                            'rx': 0.1, 'z0_z1': 1.0},
                      'A': {'kv': 60.0}, 'B': {'kv': 10.0}, 'C': {'kv': 10.0, 'p_mw': 0.5, 'q_mvar': 0.2}},
            'ramas': [{'id': 'L1', 'clase': 'ElmLne', 'desde': 'S', 'hasta': 'A', 'r_ohm': 1.0, 'x_ohm': 3.0,
                       'r0_ohm': 3.0, 'x0_ohm': 9.0, 'inom_ka': 0.4, 'km': 10.0},
                      {'id': 'T1', 'clase': 'ElmTr2', 'desde': 'A', 'hasta': 'B', 'r_ohm': 1.44, 'x_ohm': 14.4,
                       'inom_ka': 0.24, 'u_desde_kv': 60.0, 'u_hasta_kv': 10.0, 'conexion': ['D', 'YN']},
                      {'id': 'L2', 'clase': 'ElmLne', 'desde': 'B', 'hasta': 'C', 'r_ohm': 0.5, 'x_ohm': 0.4,
                       'r0_ohm': 1.5, 'x0_ohm': 1.2, 'inom_ka': 0.3, 'km': 1.0}]}


def _nodo(letras='ABC', p=0.0, q=0.0, fases=None, **extra):
    d = {'kv': KV, 'p_mw': p, 'q_mvar': q, 'letras': letras, **extra}
    if fases:
        d['carga_fases_mw'] = {k: v[0] for k, v in fases.items()}
        d['carga_fases_mvar'] = {k: v[1] for k, v in fases.items()}
    return d


def _linea(i, a, b, letras, r=1.0, x=1.0, r0=3.0, x0=3.0, inom=0.2):
    return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': r, 'x_ohm': x,
            'r0_ohm': r0, 'x0_ohm': x0, 'inom_ka': inom, 'letras': letras, 'fases': len(letras)}


def _red_monofasica() -> dict:
    """Una troncal trifásica y un ramal de la fase A cargado solo en ella (114:RF-114: el que el agente no veía)."""
    return {'nodos': {'s': _nodo(fuente=True, v_pu=1.0), 'm': _nodo(),
                      'b': _nodo('A', p=0.05, fases={'A': (0.05, 0.0)})},
            'ramas': [_linea('t', 's', 'm', 'ABC'), _linea('l', 'm', 'b', 'A')]}


def _red_sin_letras() -> dict:
    return {'nodos': {'s': {'kv': KV, 'fuente': True, 'v_pu': 1.0}, 'b': {'kv': KV, 'p_mw': 0.1, 'q_mvar': 0.0}},
            'ramas': [{'id': 'l', 'clase': 'ElmLne', 'desde': 's', 'hasta': 'b', 'r_ohm': 1, 'x_ohm': 1,
                       'inom_ka': 0.2}]}


def _red(semilla=3, **kw) -> dict:
    kw = {'sistemas': 1, 'sets': 1, **kw}
    return red_sintetica(semilla, **kw)


# ============================================================================ T3: casos (RF-10, RF-11)
def test_117_rf10_caso_cada_caso_suma_lo_suyo_y_dice_su_huella():
    """117:RF-10 / 117:RF-25 — «Caso base» tal cual, «Sin proyecto» con la calibrada, «Cargas nuevas» con su variación y
    «Con proyecto» con sus obras; cada uno con la huella del modelo y la suya."""
    g = _red_sin_letras()
    base = cs.caso_abierto(g, 'Caso base')
    assert base.grafo['nodos']['b']['p_mw'] == pytest.approx(0.1) and base.evidencia['demanda'] == 'leida'
    with pytest.raises(rd.EstudioAbiertoError, match='calibr'):
        cs.caso_abierto(g, 'Sin proyecto')
    sin = cs.caso_abierto(g, 'Sin proyecto', demanda_calibrada={'b': (0.2, 0.05)})
    assert sin.grafo['nodos']['b']['p_mw'] == pytest.approx(0.2)
    nueva = cs.CargaNueva('C1', 'b', 0.3, 0.1, 2027, 'Variación C1')
    cargas = cs.caso_abierto(g, 'Cargas nuevas', demanda_calibrada={'b': (0.2, 0.05)}, cargas_nuevas=[nueva])
    assert cargas.grafo['nodos']['b']['p_mw'] == pytest.approx(0.5)
    assert cargas.evidencia['cargas_nuevas'][0]['variacion'] == 'Variación C1'
    obra = cs.Obra('O1', 2027, 'banco', {'nodo': 'b', 'q_mvar': 0.1})
    con = cs.caso_abierto(g, 'Con proyecto', demanda_calibrada={'b': (0.2, 0.05)}, cargas_nuevas=[nueva],
                          obras=[obra])
    assert con.grafo['nodos']['b']['banco_q_mvar'] == pytest.approx(0.1)
    huellas = {x.evidencia['huella_caso'] for x in (base, sin, cargas, con)}
    assert len(huellas) == 4 and {x.evidencia['huella_modelo'] for x in (base, sin, cargas, con)} == {rd.huella(g)}
    assert g['nodos']['b']['p_mw'] == 0.1, 'el grafo de entrada no cambia'


def test_117_rf11_caso_de_un_anio_solo_lo_que_entra_hasta_ese_anio():
    """117:RF-11 — la proyección del año por alimentador; solo las cargas y obras de ese año o antes; sin el factor del
    año de un alimentador, error y no un factor 1 callado."""
    g = _red(alimentadores=2, barras=5, carga_mw=0.2)
    calibrada = {n: cs.demanda_de(d) for n, d in g['nodos'].items() if not d.get('fuente')}
    nombres = sorted(rd.alimentadores(g))
    proy = {a: {2027: 1.1, 2028: 1.2} for a in nombres}
    barra = rd.alimentadores(g)[nombres[0]][-1]
    cargas = [cs.CargaNueva('C27', barra, 0.1, 0.0, 2027), cs.CargaNueva('C29', barra, 0.4, 0.0, 2029)]
    obras = [cs.Obra('O28', 2028, 'banco', {'nodo': barra, 'q_mvar': 0.05})]
    c = cs.caso_abierto(g, 'Con proyecto', anio=2027, demanda_calibrada=calibrada, proyeccion=proy,
                        cargas_nuevas=cargas, obras=obras)
    assert [x['id'] for x in c.evidencia['cargas_nuevas']] == ['C27']
    assert sorted(c.evidencia['fuera_del_anio']) == ['C29', 'O28'] and c.evidencia['obras'] == []
    p0 = calibrada[barra][0]
    assert cs.demanda_de(c.grafo['nodos'][barra])[0] == pytest.approx(p0 * 1.1 + 0.1)
    with pytest.raises(rd.EstudioAbiertoError, match='2030'):
        cs.caso_abierto(g, 'Sin proyecto', anio=2030, demanda_calibrada=calibrada, proyeccion=proy)


# ============================================================================ T4: flujo (RF-13, RF-25)
def test_117_rf13_flujo_equilibrado_en_las_columnas_de_digsilent_y_con_un_segundo_motor():
    """117:RF-13, RF-9 — el flujo del oráculo da las columnas de los estudios de DIgSILENT por red y por alimentador, y
    coincide con pandapower (otro motor) por barra."""
    _pandapower()
    from convertersmartgrid.aplicacion.estudios_pf import COLUMNAS_RESULTADOS

    g = _red(alimentadores=2, barras=6, carga_mw=0.3)
    r = dp.correr_abierto(me.PedidoEstudio('flujo', 'Sin proyecto', opciones={'limites': LIMITES}), g,
                          disponibles={'oraculo'})
    assert r.converge and r.motor == 'oraculo' and r.evidencia['estado'] == 'hecho'
    faltan = set(COLUMNAS_RESULTADOS) - {'caso', 'alimentador', 'estudio'} - set(r.resumen)
    assert not faltan, faltan
    assert set(r.resumen['por_alimentador']) == set(rd.alimentadores(g))
    assert r.evidencia['huella_modelo'] == rd.huella(g) and r.version
    otro = rd.resultado('flujo', rd.resolver(g, motor='pandapower'), g)
    assert otro.motor == 'pandapower'
    comp = me.comparar(r, otro, me.Tolerancia(dv_pu=0.005, di_rel=0.05, dp_rel=0.05))
    assert comp['barras_comunes'] >= len(g['nodos']) - 1
    assert comp['max_dv_pu'] < 0.005, comp


def test_117_rf13_flujo_por_fases_y_el_bloqueado_sin_fases():
    """117:RF-13, RF-4 — el desequilibrado da cada fase con power-grid-model; sin las letras de fase se bloquea con su
    motivo en vez de entregar un equilibrado como por fases."""
    _pgm()
    r = dp.correr_abierto(me.PedidoEstudio('flujo_desequilibrado', 'Sin proyecto'), _red_monofasica(),
                          disponibles={'pgm'})
    assert r.converge and r.evidencia['por_fases'] and r.motor == 'pgm'
    assert {x['fase'] for x in r.barras if x['id'] == 'b'} == {'A'}
    b = dp.correr_abierto(me.PedidoEstudio('flujo_desequilibrado', 'Sin proyecto'), _red_sin_letras(),
                          disponibles={'pgm'})
    assert not b.converge and b.evidencia['estado'] == 'bloqueado' and 'fases' in b.evidencia['motivo']
    nada = dp.correr_abierto(me.PedidoEstudio('flujo_desequilibrado', 'Sin proyecto'), _red_monofasica(),
                             disponibles={'oraculo'})
    assert nada.evidencia['estado'] == 'bloqueado' and 'no está instalado' in nada.evidencia['motivo']


# ============================================================================ T5: cortocircuito (RF-14)
def test_117_rf14_cortocircuito_trifasico_igual_que_a_mano_y_que_pandapower():
    """117:RF-14, RF-9 — la Ik″ trifásica máxima de IEC 60909 (c = 1,1) en la fuente y tras la línea, a mano; la
    bifásica es √3/2 de la trifásica; pandapower (otro motor) da lo mismo dentro del 2 %."""
    _pgm()
    _pandapower()
    g = _red_cc()
    zq = 1.1 * 60.0 ** 2 / 300.0
    rq, xq = zq * 0.1 / math.sqrt(1.01), zq / math.sqrt(1.01)
    ik3 = cc.ik_pgm(g, '3F', 'max')
    assert ik3['S'] == pytest.approx(1.1 * 60.0 / (math.sqrt(3) * zq), rel=1e-6)
    assert ik3['A'] == pytest.approx(1.1 * 60.0 / (math.sqrt(3) * abs(complex(rq + 1.0, xq + 3.0))), rel=1e-6)
    ik2 = cc.ik_pgm(g, '2F', 'max')
    assert all(ik2[n] == pytest.approx(ik3[n] * math.sqrt(3) / 2, rel=1e-6) for n in ik3)
    assert all(cc.ik_pgm(g, '3F', 'min')[n] < ik3[n] for n in ik3)
    for falla in ('3F', '2F', '1FT'):
        otro = cc.ik_pandapower(g, falla, 'max')
        for n, x in cc.ik_pgm(g, falla, 'max').items():
            assert x == pytest.approx(otro[n], rel=0.02), (falla, n)


def test_117_rf14_cortocircuito_cuatro_fallas_violaciones_y_falla_a_tierra_bloqueada_sin_homopolar():
    """117:RF-14, RF-4, RF-29 — las cuatro fallas en máximo y mínimo con su violación frente a la ruptura; sin la
    secuencia cero, las fallas a tierra se bloquean con su motivo y la trifásica se calcula igual."""
    _pgm()
    g = _red_cc()
    r = dp.correr_abierto(me.PedidoEstudio('cortocircuito', 'Sin proyecto', fallas=cc.FALLAS,
                                           opciones={'limites_ka': {60: 2.0}}), g, disponibles={'pgm'})
    assert r.motor == 'pgm' and r.converge and not r.evidencia['bloqueadas']
    assert {x['fase'] for x in r.barras} == {f'{f}|{c}' for f in cc.FALLAS for c in cc.CASOS_SC}
    viol = r.evidencia['violaciones']
    assert viol and all(v['margen'] < 0 and v['limite'] == 2.0 for v in viol)
    assert {v['elemento'] for v in viol} == {'S', 'A'}
    sin_cero = _red_cc()
    del sin_cero['nodos']['S']['z0_z1']
    b = cc.cortocircuito(sin_cero, ('3F', '1FT'), ('max',))
    assert 'homopolar' in b.evidencia['bloqueadas']['1FT|max'] and b.evidencia['calculadas'] == ['3F|max']
    # pandapower no calcula la bifásica a tierra: se bloquea, no se sustituye.
    _pandapower()
    p = cc.cortocircuito(g, ('3F', '2FT'), ('max',), motor='pandapower')
    assert '2FT|max' in p.evidencia['bloqueadas'] and p.evidencia['calculadas'] == ['3F|max']


# ============================================================================ T6: contingencias y apertura (RF-15, RF-18)
def test_117_rf15_contingencias_n1_con_su_margen_y_troncal():
    """117:RF-15, RF-18 — el N-1 de una red radial sin respaldo deja carga sin servir con su elemento y su margen; la
    troncal de cada alimentador es su camino más largo."""
    g = _red(alimentadores=1, barras=5, carga_mw=0.2)
    r = ct.contingencias(g, LIMITES)
    assert r.resumen['contingencias'] > 0 and r.resumen['no_cubiertas'] > 0 and not r.resumen['cumple']
    sin_servir = [v for v in r.evidencia['violaciones'] if v['magnitud'] == 'sin_servir_mw']
    assert sin_servir and all(v['margen'] == -v['valor'] and v['limite'] == 0.0 for v in sin_servir)
    t = ct.troncales(g)
    (unico,) = t.evidencia['troncales'].values()
    assert unico['largo_m'] > 0 and unico['tramos']


def test_117_rf18_punto_de_apertura_y_transferencia_entre_dos_alimentadores():
    """117:RF-18 — el punto de apertura del lazo de un enlace no deja más violaciones ni más pérdidas que la apertura de
    hoy, y dice qué demanda cambia de alimentador."""
    g = _red(alimentadores=2, barras=6, carga_mw=0.3)
    enlace = next(r['id'] for r in g['ramas'] if r['id'].endswith('ENL'))
    r = ct.punto_apertura(g, enlace, LIMITES)
    candidatos = {c['abrir']: c for c in r.evidencia['candidatos']}
    assert enlace in candidatos and r.resumen['abrir'] in candidatos
    assert r.resumen['ahorro_kw'] >= -1e-9
    if r.resumen['abrir'] != enlace:
        assert r.resumen['transferido_mw'] > 0
    with pytest.raises(rd.EstudioAbiertoError, match='cerrado'):
        ct.punto_apertura(g, next(x['id'] for x in g['ramas'] if x['id'].endswith('SEC')), LIMITES)


# ============================================================================ T7: balance, condensadores, perfil (RF-16, RF-17)
def test_117_rf16_balance_de_fases_reparte_los_ramales_y_sin_fases_se_bloquea():
    """117:RF-16 — tres ramales monofásicos colgados de la misma fase se reparten entre las tres y el desbalance baja;
    sin las fases de la red, el estudio se bloquea."""
    _pgm()
    nodos = {'s': _nodo(fuente=True, v_pu=1.0), 'm': _nodo()}
    ramas = [dict(_linea('cab', 's', 'm', 'ABC'), alimentador='F1')]
    for i in range(3):
        nodos[f'b{i}'] = _nodo('A', p=0.05, fases={'A': (0.05, 0.0)})
        ramas.append(_linea(f'r{i}', 'm', f'b{i}', 'A'))
    g = {'nodos': nodos, 'ramas': ramas}
    r = bt.balance_fases(g)
    (por,) = r.resumen['por_alimentador'].values()
    antes, despues = por['antes'], por['despues']
    assert r.resumen['propuestas'] == 2
    assert {p['a'] for p in r.evidencia['propuestas']} == {'B', 'C'}
    assert despues['corriente'] < antes['corriente']
    fases = despues['corriente_fases']
    assert max(fases) - min(fases) < 0.05 * max(fases), 'cada fase con un ramal: las tres corrientes casi iguales'
    with pytest.raises(me.FueraDeAlcance, match='fases'):
        bt.balance_fases(_red_sin_letras())


def test_117_rf17_condensadores_mejoran_la_maxima_sin_romper_el_valle_y_perfil_de_tension():
    """117:RF-17 — un banco en un alimentador cargado sube la tensión mínima sin pasar el techo en el valle; la consigna
    elegida es la que deja menos violaciones en la máxima y el valle."""
    g = _red(alimentadores=1, barras=8, carga_mw=0.45)
    r = bt.condensadores(g, LIMITES, bancos_mvar_por_kv={10.0: 0.3}, factor_valle=0.3, max_bancos=2)
    f0 = rd.resolver(g)
    assert r.resumen['bancos'] >= 1
    assert r.resumen['vm_min'] > f0.vm_extremos()[0][0]
    assert all(p['vm_max_valle'] <= max(LIMITES['tension_max_pu'], 1.0) + 1e-6 for p in r.evidencia['propuestas'])
    with pytest.raises(me.FueraDeAlcance, match='módulos'):
        bt.condensadores(g, LIMITES, bancos_mvar_por_kv={}, factor_valle=0.3, max_bancos=1)
    p = bt.perfil_tension(g, LIMITES, factor_valle=0.3, consignas=(0.98, 1.0, 1.025, 1.05))
    elegida = p.resumen['consigna_pu']
    filas = {x['consigna_pu']: x for x in p.evidencia['consignas']}
    total = {u: x['violaciones_maxima'] + x['violaciones_valle'] for u, x in filas.items()}
    assert total[elegida] == min(total.values())


# ============================================================================ T8: temporales, PV y alojamiento (RF-19)
def test_117_rf19_temporal_serie_pv_y_alojamiento():
    """117:RF-19 — la serie cuasi-estática integra las pérdidas de cada instante; la curva PV llega al colapso con su λ
    crítico; la capacidad de alojamiento crece cerca de la cabecera."""
    g = _red(alimentadores=1, barras=6, carga_mw=0.3)
    (nombre,) = rd.alimentadores(g)
    s = tp.series_temporales(g, {nombre: [0.5, 1.0]}, intervalo_h=1.0, limites=LIMITES)
    instantes = s.evidencia['instantes']
    assert s.resumen['energia_perdida_kwh'] == pytest.approx(sum(x['perdidas_kw'] for x in instantes))
    assert instantes[1]['perdidas_kw'] > instantes[0]['perdidas_kw']
    with pytest.raises(rd.EstudioAbiertoError, match='perfiles'):
        tp.series_temporales(g, {}, intervalo_h=1.0)
    pv = tp.curvas_pv(g, paso=2.0, lambda_max=200.0, tolerancia=0.05)
    assert pv.resumen['colapso'] and pv.resumen['lambda_critico'] > 1.0
    vs = [x['vm_min'] for x in sorted(pv.evidencia['puntos'], key=lambda x: x['lambda'])]
    assert vs == sorted(vs, reverse=True), 'la tensión baja al subir la demanda'
    barras = rd.alimentadores(g)[nombre]
    cerca, lejos = barras[1], barras[-1]
    a = tp.alojamiento(g, LIMITES, factor_demanda=0.3, max_mw=20.0, tolerancia_mw=0.05, barras=[cerca, lejos])
    por = a.evidencia['por_barra']
    assert por[cerca]['mw'] >= por[lejos]['mw'] and por[lejos]['limita'] is not None


# ============================================================================ T9: fiabilidad (RF-20)
def _red_fiabilidad(con_respaldo: bool) -> dict:
    nodos = {'S': {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}, 'N0': {'kv': 10.0},
             'N1': {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.0, 'clientes': 10},
             'M': {'kv': 10.0}, 'N2': {'kv': 10.0, 'p_mw': 0.2, 'q_mvar': 0.0, 'clientes': 20}}
    ramas = [{'id': 'CAB', 'clase': 'ElmCoup', 'desde': 'S', 'hasta': 'N0', 'alimentador': 'F'},
             {'id': 'L1', 'clase': 'ElmLne', 'desde': 'N0', 'hasta': 'N1', 'r_ohm': 0.1, 'x_ohm': 0.1, 'km': 2.0},
             {'id': 'SEC', 'clase': 'ElmCoup', 'desde': 'N1', 'hasta': 'M', 'uso': 'seccionador'},
             {'id': 'L2', 'clase': 'ElmLne', 'desde': 'M', 'hasta': 'N2', 'r_ohm': 0.1, 'x_ohm': 0.1, 'km': 3.0}]
    if con_respaldo:
        nodos['S2'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
        ramas.append({'id': 'ENL', 'clase': 'ElmCoup', 'desde': 'N2', 'hasta': 'S2', 'cerrada': False})
    return {'nodos': nodos, 'ramas': ramas}


TASAS = {'ElmLne': {'lambda_km': 0.1, 'r_h': 4.0}, 'conmutacion_h': 1.0}


def test_117_rf20_fiabilidad_igual_que_los_puntos_de_carga_a_mano():
    """117:RF-20 — λ y U de cada barra y SAIFI, SAIDI, CAIDI y ENS calculados a mano: la falla de L1 deja N1 y N2 en
    reparación; la de L2 deja N1 la maniobra (el seccionador aísla) y N2 la reparación; con un enlace de respaldo, N2
    vuelve tras la maniobra en la falla de L1."""
    r = fb.fiabilidad(_red_fiabilidad(False), TASAS, limites={'saifi': 0.4})
    b = {x['id']: x for x in r.barras}
    assert b['N1']['lambda'] == pytest.approx(0.5) and b['N1']['u_h'] == pytest.approx(0.2 * 4 + 0.3 * 1)
    assert b['N2']['lambda'] == pytest.approx(0.5) and b['N2']['u_h'] == pytest.approx(0.2 * 4 + 0.3 * 4)
    assert r.resumen['saifi'] == pytest.approx(0.5)
    assert r.resumen['saidi'] == pytest.approx((1.1 * 10 + 2.0 * 20) / 30)
    assert r.resumen['caidi'] == pytest.approx(r.resumen['saidi'] / 0.5)
    assert r.resumen['ens_kwh'] == pytest.approx(1.1 * 100 + 2.0 * 200)
    (v,) = r.evidencia['violaciones']
    assert v['elemento'] == 'F' and v['margen'] == pytest.approx(0.4 - 0.5)
    con = fb.fiabilidad(_red_fiabilidad(True), TASAS)
    n2 = next(x for x in con.barras if x['id'] == 'N2')
    assert n2['u_h'] == pytest.approx(0.2 * 1 + 0.3 * 4)


def test_117_rf20_fiabilidad_sin_tasas_no_se_calcula_y_reconectadores():
    """117:RF-20, RF-4 — sin las tasas del libro el estudio no se calcula y dice qué falta; un reconectador en la mejor
    línea baja el SAIFI de la red."""
    with pytest.raises(me.FueraDeAlcance, match='conmutacion_h'):
        fb.fiabilidad(_red_fiabilidad(False), {'ElmLne': {'lambda_km': 0.1, 'r_h': 4.0}})
    r = dp.correr_abierto(me.PedidoEstudio('fiabilidad', 'Sin proyecto', opciones={}), _red_fiabilidad(False),
                          disponibles={'propio'})
    assert r.evidencia['estado'] == 'bloqueado' and 'tasas' in r.evidencia['motivo']
    rec =fb.reconectadores(_red_fiabilidad(False), TASAS, cuantos=1)
    assert rec.resumen['reconectadores'] == ['L2'] and rec.resumen['saifi_despues'] < rec.resumen['saifi_antes']


# ============================================================================ T10: calibración (RF-12)
def test_117_rf12_calibracion_abierta_a_la_maxima_con_la_forma_de_digsilent():
    """117:RF-12 — cada alimentador cuadra su máxima de cabecera en el mismo flujo, con el informe en las claves del de
    DIgSILENT (``status``, ``cuadrado``, ``cabecera``, ``perdidas``, ``desvio``) y la demanda calibrada por barra, que
    es la entrada de «Sin proyecto»."""
    g = _red(alimentadores=2, barras=6, carga_mw=0.25)
    zonas = rd.alimentadores(g)
    maximas = {}
    for i, (a, barras) in enumerate(sorted(zonas.items())):
        leida = sum(float(g['nodos'][n].get('p_mw') or 0.0) for n in barras) * 1000.0
        maximas[a] = {'kw': leida * (1.3 + 0.2 * i), 'kvar': leida * 0.5, 'medidor': f'M{i}', 'fecha': '2026-05-01'}
    r = cal.calibrar(g, maximas, tolerancia=0.01)
    assert r.estudio == 'calibracion' and r.converge and r.resumen['cuadrados'] == len(maximas)
    for a, inf in r.evidencia['informes'].items():
        assert {'status', 'cuadrado', 'cabecera', 'perdidas', 'desvio', 'objetivo', 'motor'} <= set(inf)
        assert inf['cuadrado'] and inf['status'] == 'OK' and abs(inf['desvio']['kw']) <= 0.01
        assert inf['cabecera']['kw'] == pytest.approx(maximas[a]['kw'], rel=0.01)
        assert inf['perdidas']['kw'] > 0 and inf['factor']['p'] > 1.0
    sin = cs.caso_abierto(g, 'Sin proyecto', demanda_calibrada=r.evidencia['demanda_calibrada'])
    f = rd.resolver(sin.grafo)
    medida = cal._medida(sin.grafo, f, {a: zonas[a] for a in maximas})
    for a in maximas:
        assert medida[a][0] == pytest.approx(maximas[a]['kw'], rel=0.011)


def test_117_rf12_calibracion_parte_del_escalado_de_su_maxima_y_no_de_la_demanda_convertida():
    """117:RF-12 (T13, Pisco en el navegador, 2026-12-09) — un alimentador cuya demanda convertida está muy por encima de
    su máxima (PA109: 34 veces) no convergía en el primer flujo, a escala 1, y como el flujo es común se quedaban sin
    calibrar los 19. La calibración parte de la escala de la máxima sobre la demanda de cada uno, que es un punto que
    converge, y cuadra a todos."""
    g = _red(alimentadores=2, barras=6, carga_mw=0.25)
    zonas = rd.alimentadores(g)
    a, b = sorted(zonas)
    maximas = {}
    for i, x in enumerate((a, b)):
        leida = sum(float(g['nodos'][n].get('p_mw') or 0.0) for n in zonas[x]) * 1000.0
        maximas[x] = {'kw': leida * 1.2, 'kvar': leida * 0.4, 'medidor': f'M{i}', 'fecha': '2026-05-01'}
    for n in zonas[b]:                                # la demanda convertida de b, 300 veces la que mide su cabecera
        d = g['nodos'][n]
        for k in ('p_mw', 'q_mvar'):
            if d.get(k):
                d[k] = float(d[k]) * 300.0
    assert not rd.resolver(g).converge, 'la red de la prueba debe no converger a escala 1'
    r = cal.calibrar(g, maximas, tolerancia=0.01)
    assert r.converge and r.resumen['cuadrados'] == 2, r.diagnosticos
    assert r.evidencia['informes'][b]['factor']['p'] < 0.01


def test_117_rf12_un_alimentador_que_no_converge_solo_no_frena_a_los_demas():
    """117:RF-12 (T13) — el flujo es común: si la red de un alimentador no converge ni sola con su máxima, su informe
    dice NO_CONVERGE con el motivo, vuelve a su demanda convertida, y los demás cuadran igual."""
    g = _red(alimentadores=2, barras=6, carga_mw=0.25)
    zonas = rd.alimentadores(g)
    a, b = sorted(zonas)
    maximas = {}
    for i, x in enumerate((a, b)):
        leida = sum(float(g['nodos'][n].get('p_mw') or 0.0) for n in zonas[x]) * 1000.0
        maximas[x] = {'kw': leida * (1.2 if x == a else 500.0), 'kvar': leida * 0.4, 'medidor': f'M{i}'}
    r = cal.calibrar(g, maximas, tolerancia=0.01)
    ia, ib = r.evidencia['informes'][a], r.evidencia['informes'][b]
    assert ia['cuadrado'] and ia['status'] == 'OK', ia
    assert ib['status'] == 'NO_CONVERGE' and 'no converge sola' in ib['motivo'], ib
    for n in zonas[b]:
        assert r.evidencia['demanda_calibrada'][n] == pytest.approx(cs.demanda_de(g['nodos'][n]))


def test_117_rf12_calibracion_que_no_cuadra_lo_dice():
    """117:RF-12 — con todas las cargas fijas no hay qué escalar: el alimentador no cuadra y su informe dice por qué."""
    g = _red(alimentadores=1, barras=5, carga_mw=0.2)
    for d in g['nodos'].values():
        if not d.get('fuente'):
            d['fija'] = True
    (a,) = rd.alimentadores(g)
    r = cal.calibrar(g, {a: {'kw': 5000.0, 'kvar': 1000.0}}, max_flujos=3)
    inf = r.evidencia['informes'][a]
    assert not inf['cuadrado'] and inf['status'] == 'VIOLACION_FISICA' and inf['motivo']
    with pytest.raises(rd.EstudioAbiertoError, match='no están en la red'):
        cal.calibrar(g, {'NO_EXISTE': {'kw': 1.0}})


# ============================================================================ T13: sin DIgSILENT, del modelo convertido
def _modelos_convertidos(tmp_path, layout: str, semilla: int):
    """Alimentadores convertidos de un export sintético sorteado: su número y su tamaño salen de la semilla."""
    import random
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    from synthetic_export import ExportSpec, load_export

    from convertersmartgrid.dominio.model import build_feeder_model

    azar = random.Random(semilla)
    spec = ExportSpec(feeders=azar.randint(2, 4), sections_per_feeder=azar.randint(4, 8),
                      loads_per_feeder=azar.randint(2, 4), layout=layout, seed=semilla)
    ds = load_export(spec, tmp_path / f'{layout}_{semilla}')
    return {f: build_feeder_model(ds, f, strict=True) for f in ds.feeder_ids()}


def test_117_rf7_la_variable_oculta_digsilent(tmp_path, monkeypatch):
    """117:RF-7, RF-22 — con ``CSG_SIN_DIGSILENT`` el conversor no ve ninguna DIgSILENT, ni la de ``PF_PYTHON``: la web
    queda como en un equipo sin él (es la variable del recorrido de la T13); sin la variable, la de ``PF_PYTHON`` vuelve."""
    from convertersmartgrid.adaptadores import powerfactory_env as pe
    from convertersmartgrid.presentacion.web import services

    api_pf = tmp_path / 'Python' / '3.12'
    api_pf.mkdir(parents=True)
    monkeypatch.setenv('PF_PYTHON', str(api_pf))
    # El nombre literal, el que se escribe en el lanzador: sin el arreglo la prueba cae por aserción, no por importación.
    monkeypatch.setenv('CSG_SIN_DIGSILENT', '1')
    try:
        assert pe.pf_python_dir() is None, 'CSG_SIN_DIGSILENT no oculta la DIgSILENT de PF_PYTHON'
        assert pe.instalaciones() == []
        assert services.powerfactory_status(refresh=True)['available'] is False
        assert not services.digsilent_disponible()
        monkeypatch.setenv('CSG_SIN_DIGSILENT', '0')
        assert pe.pf_python_dir() == api_pf
    finally:
        monkeypatch.delenv('CSG_SIN_DIGSILENT', raising=False)
        monkeypatch.delenv('PF_PYTHON', raising=False)
        services.powerfactory_status(refresh=True)      # que la caché no quede con el estado de esta prueba


@pytest.mark.parametrize('layout', ('reducido', 'completo'))
def test_117_rf12_la_red_abierta_sale_del_modelo_convertido_con_la_fisica_del_oraculo(tmp_path, layout):
    """117:RF-12, RF-7 — sin DIgSILENT la red del motor abierto sale del modelo convertido (plan 117): el grafo da el
    mismo flujo que la red de pandapower del oráculo (057) sobre ese modelo, con su alimentador reconocido por su
    cabecera. La diferencia que queda (< 1e-3 p.u.) es la rama magnetizante de las SED en el lado de alta, donde
    pandapower la pone en medio de su modelo en T."""
    _pandapower()
    import pandapower as pp

    from convertersmartgrid.adaptadores import oraculo
    from convertersmartgrid.adaptadores.motores_estudio import grafo_modelo as gm

    modelos = _modelos_convertidos(tmp_path, layout, 11)
    for nombre, modelo in modelos.items():
        net, _barra, _inf = oraculo.red_pandapower(modelo)
        oraculo.ejecutar(pp, net)
        g = gm.grafo_de_modelo(modelo, nombre)
        assert list(rd.alimentadores(g)) == [nombre]
        f = rd.resolver(g)
        assert f.converge
        for i in net.bus.index:
            assert f.v[str(net.bus.at[i, 'name'])] == pytest.approx(float(net.res_bus.at[i, 'vm_pu']), abs=1e-3)
        assert f.cabecera_kw == pytest.approx(float(net.res_ext_grid.p_mw.sum()) * 1000.0, rel=1e-3)
    unida = gm.unir_grafos([(n, gm.grafo_de_modelo(m, n)) for n, m in sorted(modelos.items())])
    assert sorted(rd.alimentadores(unida)) == sorted(modelos)


class _Ctx:
    def __init__(self):
        self.lineas = []

    def progress(self, *_a, **_k):
        pass

    def log(self, m):
        self.lineas.append(m)


def test_117_rf12_calibracion_abierta_del_espacio_con_la_maxima_de_la_web(tmp_path):
    """117:RF-12 — con la tabla de la máxima de la web, cada alimentador convertido cuadra su máxima en el mismo flujo;
    el informe de cada uno tiene la forma del de DIgSILENT y dice que no hay fijas; quedan los grafos de «Caso base» y
    «Sin proyecto»; un alimentador sin máxima válida no para a los demás."""
    _pandapower()
    from convertersmartgrid.adaptadores.motores_estudio import grafo_modelo as gm
    from convertersmartgrid.presentacion.web import estudios_abiertos_api as api

    modelos = _modelos_convertidos(tmp_path, 'reducido', 23)
    nombres = sorted(modelos)
    filas = []
    for i, n in enumerate(nombres[:-1]):
        leida = rd.resolver(gm.grafo_de_modelo(modelos[n])).cabecera_kw
        filas.append({'alimentador': n, 'medidor': f'M{i}', 'kw': leida * (1.25 + 0.1 * i), 'kvar': leida * 0.3,
                      'fecha': '2026-05-01 19:00'})
    filas.append({'alimentador': nombres[-1], 'medidor': 'MX', 'error': 'sin registros'})

    class Ws:
        root = tmp_path / 'espacio'

    pedido = api.PedidoCalibracionAbierta(job_id='j1', tolerancia=0.01)
    r = api.calibrar_con_abierto(Ws(), filas, pedido, _Ctx(), modelo_de=lambda _w, f: modelos[f])
    assert r['alimentadores'] == nombres[:-1] and r['cuadrados'] == nombres[:-1]
    assert nombres[-1] in r['sin_maxima'] and r['proyecto'] == api.PREFIJO_PROYECTO + r['token']
    for fila in filas[:-1]:
        inf = r['informes'][fila['alimentador']]
        assert {'status', 'cuadrado', 'cabecera', 'perdidas', 'desvio', 'objetivo', 'motor'} <= set(inf)
        assert inf['status'] == 'OK' and inf['cabecera']['kw'] == pytest.approx(fila['kw'], rel=0.01)
        assert any('Sin fijas' in a for a in inf['avisos'])
    carpeta = api.carpeta_calibraciones(Ws()) / r['token']
    assert (carpeta / 'informes' / f'{nombres[0]}.json').is_file()
    sin = api.grafo_de_la_calibracion(Ws(), r['proyecto'], 'Sin proyecto')
    medida = rd.resolver(sin).cabecera_kw
    assert medida == pytest.approx(sum(f['kw'] for f in filas[:-1]), rel=0.02)
    assert api.grafo_de_la_calibracion(Ws(), 'P', 'Sin proyecto') is None
    from convertersmartgrid.presentacion.web.requisitos import UserError
    with pytest.raises(UserError, match='Con proyecto'):
        api.grafo_de_la_calibracion(Ws(), r['proyecto'], 'Con proyecto')
    with pytest.raises(UserError, match='máxima'):
        api.calibrar_con_abierto(Ws(), filas[-1:], pedido, _Ctx(), modelo_de=lambda _w, f: modelos[f])
    assert [c['token'] for c in api.lista_de_calibraciones(Ws())] == [r['token']]


def test_117_rf7_rf12_rf22_web_sin_digsilent_calibra_y_estudia_el_modelo_convertido(tmp_path, monkeypatch):
    """117:RF-7, RF-12, RF-22 (T13) — en un equipo sin DIgSILENT, la web calibra con el motor abierto los alimentadores
    convertidos con la máxima que buscó (su trabajo) y estudia sobre esa calibración con el proyecto ``abierto:…``;
    con DIgSILENT, la calibración abierta se niega (409) y se calibra en él."""
    _pandapower()
    from fastapi.testclient import TestClient

    from convertersmartgrid.adaptadores.motores_estudio import grafo_modelo as gm
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app
    from convertersmartgrid.presentacion.web.jobs import CARRIL_DE_TIPO

    assert CARRIL_DE_TIPO.get('calibracion_abierta') == 'abierto', 'la calibración abierta no va en el carril abierto'
    modelos = _modelos_convertidos(tmp_path, 'completo', 5)
    filas = [{'alimentador': n, 'medidor': f'M{i}', 'fecha': '2026-05-01 19:00',
              'kw': rd.resolver(gm.grafo_de_modelo(m)).cabecera_kw * 1.2, 'fp': 0.95}
             for i, (n, m) in enumerate(sorted(modelos.items()))]
    hay = {'digsilent': False}
    monkeypatch.setattr(services, 'digsilent_disponible', lambda: hay['digsilent'])
    monkeypatch.setattr(services, 'build_model', lambda _ws, f, **_k: modelos[f])
    app = create_app(tmp_path / 'web')

    def esperar(cliente, job_id):
        limite = time.monotonic() + 300
        while cliente.get(f'/api/jobs/{job_id}').json()['status'] in ('queued', 'running'):
            assert time.monotonic() < limite
            time.sleep(0.1)
        return cliente.get(f'/api/jobs/{job_id}').json()

    with TestClient(app) as cliente:
        wid = cliente.post('/api/workspaces').json()['id']
        maxima = app.state.jobs.submit(wid, 'demanda_cabecera', 'Máxima de cabecera',
                                       lambda _ctx: {'resultados': filas, 'project': None})
        assert esperar(cliente, maxima.id)['status'] == 'done'
        assert cliente.post(f'/api/workspaces/{wid}/calibracion-abierta', json={'job_id': 'no'}).status_code == 404
        job = cliente.post(f'/api/workspaces/{wid}/calibracion-abierta', json={'job_id': maxima.id}).json()
        fin = esperar(cliente, job['id'])
        assert fin['status'] == 'done', fin
        cal_ = cliente.get(f'/api/workspaces/{wid}/calibracion-abierta').json()['calibraciones'][0]
        assert cal_['cuadrados'] == sorted(modelos) and cal_['casos'] == ['Caso base', 'Sin proyecto']
        assert cliente.post(f'/api/workspaces/{wid}/estudios-abiertos',
                            json={'project': cal_['proyecto'], 'caso': 'Con proyecto',
                                  'estudios': ['flujo']}).status_code == 400
        est = cliente.post(f'/api/workspaces/{wid}/estudios-abiertos',
                           json={'project': cal_['proyecto'], 'caso': 'Sin proyecto',
                                 'estudios': ['flujo', 'perfil_tension', 'contingencias']}).json()
        assert esperar(cliente, est['id'])['status'] == 'done'
        lista = {x['estudio']: x for x in cliente.get(f'/api/workspaces/{wid}/estudios-abiertos').json()['estudios']}
        assert lista['flujo']['entregado'] == 'abierto' and lista['flujo']['caso'] == 'Sin proyecto'
        # Los límites de los estudios (011:RF-35) van solos: el N-1 no queda bloqueado por no traerlos el pedido.
        assert 'limites' not in ' '.join(lista['contingencias'].get('notas') or []), lista['contingencias']
        assert lista['contingencias']['entregado'] == 'abierto', lista['contingencias']
        hay['digsilent'] = True
        assert cliente.post(f'/api/workspaces/{wid}/calibracion-abierta',
                            json={'job_id': maxima.id}).status_code == 409


# ============================================================================ T11: paralelo, web e informe
def _resultado_digsilent(grafo, delta_v=0.0) -> me.ResultadoEstudio:
    r = rd.resultado('flujo', rd.resolver(grafo), grafo)
    return me.ResultadoEstudio(estudio='flujo', motor='digsilent', converge=True,
                               barras=[{**b, 'v_pu': b['v_pu'] + delta_v} for b in r.barras], ramas=r.ramas,
                               resumen=dict(r.resumen), evidencia={'estado': 'hecho'})


def test_117_rf5_paralelo_ninguno_espera_al_otro_y_se_comparan(tmp_path):
    """117:RF-5, RF-6 — DIgSILENT no termina hasta ver el resultado del abierto en disco: si el abierto esperara a
    DIgSILENT, no terminaría ninguno. Con los dos, la comparación por barra con su tolerancia."""
    g = _red(alimentadores=2, barras=5, carga_mw=0.2)
    carpeta = tmp_path / 'estudios' / 'e1'

    def digsilent():
        limite = time.monotonic() + 60
        while not (carpeta / 'abierto.json').is_file():
            assert time.monotonic() < limite, 'el abierto esperó a DIgSILENT'
            time.sleep(0.05)
        return _resultado_digsilent(g, delta_v=0.002)

    e = dp.despachar(carpeta, me.PedidoEstudio('flujo', 'Sin proyecto'), g, digsilent=digsilent,
                     digsilent_disponible=True, disponibles={'oraculo'})
    assert e['plan'] == ['abierto', 'digsilent'] and e['entregado'] == 'digsilent'
    comp = json.loads((carpeta / 'comparacion.json').read_text(encoding='utf-8'))
    assert comp['max_dv_pu'] == pytest.approx(0.002, abs=1e-9) and comp['dentro_de_tolerancia']
    assert e['motores']['abierto']['estado'] == 'hecho' and e['motores']['abierto']['motor'] == 'oraculo'


def test_117_rf7_rf8_paralelo_sin_digsilent_solo_el_abierto_y_el_fallo_de_uno_no_tira_el_otro(tmp_path):
    """117:RF-7 — sin DIgSILENT corre solo el abierto y se entrega; 117:RF-8 — si DIgSILENT falla, se entrega el
    abierto con la nota del fallo, y si el abierto falla, el de DIgSILENT."""
    g = _red(alimentadores=1, barras=5, carga_mw=0.2)
    p = me.PedidoEstudio('flujo', 'Sin proyecto')
    solo = dp.despachar(tmp_path / 'a', p, g, disponibles={'oraculo'})
    assert solo['plan'] == ['abierto'] and solo['entregado'] == 'abierto'
    assert not (tmp_path / 'a' / 'digsilent.json').exists()

    def roto():
        raise RuntimeError('licencia no disponible')

    e = dp.despachar(tmp_path / 'b', p, g, digsilent=roto, digsilent_disponible=True, disponibles={'oraculo'})
    assert e['entregado'] == 'abierto' and any('licencia' in n for n in e['notas'])
    assert e['motores']['digsilent']['estado'] == 'fallo'
    sin_red = dp.despachar(tmp_path / 'c', p, {'nodos': {}, 'ramas': []},
                           digsilent=lambda: _resultado_digsilent(g), digsilent_disponible=True,
                           disponibles={'oraculo'})
    assert sin_red['entregado'] == 'digsilent'


def test_117_rf5_paralelo_carril_abierto_dentro_de_la_corrida_de_digsilent(tmp_path):
    """117:RF-5, RF-8 — el carril abierto de la corrida de estudios lanza su estudio, guarda lo de DIgSILENT a su lado
    y, sin red del gemelo de un caso, deja el motivo y DIgSILENT sigue."""
    from convertersmartgrid.presentacion.web.estudios_abiertos_api import CarrilAbierto

    g = _red(alimentadores=1, barras=5, carga_mw=0.2)

    class Ws:
        root = tmp_path

    carril = CarrilAbierto(Ws(), 'P', 'T1', grafo_de=lambda _p, rol: g if rol == 'sin' else None,
                           disponibles={'oraculo'})
    futuro = carril.lanzar('sin', 'Sin proyecto', 'flujo', opciones={'limites': LIMITES})
    sin_red = carril.lanzar('con', 'Con proyecto', 'flujo')
    assert carril.lanzar('sin', 'Sin proyecto', 'armonicos') is None, 'lo no disponible no se lanza'
    futuro.result(timeout=120)
    sin_red.result(timeout=120)
    f = rd.resolver(g)
    (a,) = rd.alimentadores(g)
    inf = {'medidas': {a: {'converge': True, 'cabecera_kw': f.cabecera_kw, 'cabecera_kvar': f.cabecera_kvar,
                           'perdidas_kw': f.perdidas_kw, 'vm_min': f.vm_extremos()[0][0],
                           'barras': [[n, x] for n, x in f.v.items()]}}}
    carril.digsilent('sin', 'Sin proyecto', 'flujo', inf)
    carril.cerrar(esperar=True)
    e = dp.leer_estudio(carril.carpeta('sin', 'flujo'))
    assert e['entregado'] == 'digsilent' and e['comparacion']['max_dv_pu'] < 1e-6
    sin = dp.leer_estudio(carril.carpeta('con', 'flujo'))
    assert sin['motores']['abierto']['estado'] == 'fallo' and 'gemelo' in sin['motores']['abierto']['motivo']


def test_117_rf22_rf23_web_ofrece_estudia_sin_digsilent_y_lista_motor_estado(tmp_path, monkeypatch):
    """117:RF-22 — la web dice qué estudio ofrece el motor abierto; RF-7, RF-23 — sin DIgSILENT estudia con el abierto
    en su carril y la lista dice el motor, su estado y la comparación."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import estudios_abiertos_api as api
    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app
    from convertersmartgrid.presentacion.web.jobs import carril_de

    assert carril_de(api.KIND) == 'abierto' != carril_de('estudios')
    g = _red(alimentadores=1, barras=5, carga_mw=0.2)
    monkeypatch.setattr(api, 'grafo_del_caso', lambda _p, _c: g)
    monkeypatch.setattr(services, 'digsilent_disponible', lambda: False)
    app = create_app(tmp_path / 'web')
    with TestClient(app) as cliente:
        ofrece = cliente.get('/api/motor-abierto').json()
        assert ofrece['digsilent'] is False
        por = {x['estudio']: x for x in ofrece['estudios']}
        assert por['flujo']['ofrecido'] and por['flujo']['con'] == 'abierto'
        assert not por['armonicos']['ofrecido'] and por['armonicos']['motivo']
        wid = cliente.post('/api/workspaces').json()['id']
        job = cliente.post(f'/api/workspaces/{wid}/estudios-abiertos',
                           json={'project': 'P', 'estudios': ['flujo', 'armonicos']}).json()
        limite = time.monotonic() + 120
        while cliente.get(f"/api/jobs/{job['id']}").json()['status'] in ('queued', 'running'):
            assert time.monotonic() < limite
            time.sleep(0.1)
        fin = cliente.get(f"/api/jobs/{job['id']}").json()
        assert fin['status'] == 'done', fin
        lista = {x['estudio']: x for x in cliente.get(f'/api/workspaces/{wid}/estudios-abiertos').json()['estudios']}
        assert lista['flujo']['entregado'] == 'abierto' and lista['flujo']['motores']['abierto']['estado'] == 'hecho'
        assert lista['armonicos']['entregado'] is None and lista['armonicos']['notas']
        detalle = cliente.get(f"/api/workspaces/{wid}/estudios-abiertos/{lista['flujo']['id']}").json()
        assert detalle['resultados']['abierto']['motor'] in me.ESTADO_ABIERTO['flujo'].motores
        assert detalle['resultados']['abierto']['version']
        assert cliente.post(f'/api/workspaces/{wid}/estudios-abiertos',
                            json={'project': 'P', 'estudios': ['no_existe']}).status_code == 400


def test_117_rf24_informe_dice_el_motor_de_cada_tabla():
    """117:RF-24, RF-7 — el caso del informe hecho con el flujo abierto lleva su motor, y bajo cada tabla va la nota;
    lo calculado con DIgSILENT no la lleva."""
    from convertersmartgrid.adaptadores import informe_docx
    from convertersmartgrid.adaptadores.informes import Caso, motor_de_tabla
    from convertersmartgrid.aplicacion.estudios_pf import Limites

    g = _red(alimentadores=1, barras=5, carga_mw=0.2)
    r = dp.correr_abierto(me.PedidoEstudio('flujo', 'Sin proyecto'), g, disponibles={'oraculo'})
    caso = Caso.desde_medida('Sin proyecto', rd.medida_para_informe(r), Limites(**LIMITES))
    assert caso.converge and caso.motor == 'oraculo' and caso.fuente.kw == pytest.approx(r.resumen['cabecera_kw'])
    assert caso.perdidas is not None and caso.perdidas.kvar > 0
    nota = motor_de_tabla(caso)
    assert 'motor abierto' in nota and 'sin DIgSILENT' in nota
    assert motor_de_tabla(Caso.desde_medida('x', {'converge': False}, Limites(**LIMITES))) is None

    class Escritor:
        def __init__(self):
            self.parrafos, self.tablas = [], []

        def parrafo(self, t):
            self.parrafos.append(t)

        def tabla(self, cab, filas):
            self.tablas.append((cab, filas))

    e = Escritor()
    informe_docx._datos_fuente(e, caso, 'Datos de la fuente:')
    informe_docx._tabla_tension(e, caso)
    assert e.parrafos.count(nota) == 2 and len(e.tablas) == 2


# ============================================================================ T14, T15: agentes (RF-26 a RF-31)
def test_117_rf26_rf27_agentes_and_fases_tension_y_carga_de_cada_fase():
    """117:RF-26, RF-27, RF-31; 114:RF-114 — el ramal monofásico cargado se ve: su fase A cae y lleva la corriente, con
    0 en B y C; el resultado dice el estudio, el motor, la versión y el estado."""
    _pgm()
    x = ag.flujo_para_agente(_red_monofasica())
    assert x['estudio'] == 'flujo_desequilibrado' and x['por_fases'] and x['estado'] == 'hecho'
    assert x['motor'] == 'pgm' and x['version'] and not x['bloqueados']
    va, vb, vc = x['v_fases']['b']
    assert 0 < va < 1.0 and vb == 0.0 and vc == 0.0
    ca, cb, cc_ = x['carga_fases']['l']
    assert ca > 0 and cb == 0.0 and cc_ == 0.0
    ta, tb, tc = x['carga_fases']['t']
    assert ta == pytest.approx(ca, rel=0.05) and tb < 0.05 * ta and tc < 0.05 * ta
    m = MotorAbiertoFases().predecir(_red_monofasica())
    assert m['estudio'] == 'flujo_desequilibrado' and m['version'] and m['estado'] == 'hecho'
    assert tuple(m['carga_fases_por_rama']['l'])[1:] == (0.0, 0.0)


def test_117_rf28_agentes_and_fases_sin_fases_flujo_equilibrado_con_su_motivo():
    """117:RF-28 — sin las letras de fase, el agente recibe el estudio ``flujo`` con ``por_fases`` en falso y su motivo,
    y el ``flujo_desequilibrado`` queda bloqueado sin contar como hecho."""
    x = ag.flujo_para_agente(_red_sin_letras())
    assert x['estudio'] == 'flujo' and not x['por_fases'] and x['converge']
    assert x['hechos'] == ['flujo'] and 'flujo_desequilibrado' in x['bloqueados'] and x['motivo']
    assert x['v_fases'] is None and x['carga_fases'] is None and x['version'] is not None
    m = MotorAbiertoFases().predecir(_red_sin_letras())
    assert m['estudio'] == 'flujo' and not m['por_fases'] and m['motivo']
    assert m['bloqueados'] == {'flujo_desequilibrado': m['motivo']}


@pytest.mark.skipif(not os.environ.get('CSG_RED_SISTEMA'),
                    reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
def test_117_rf28_agentes_and_fases_red_real_por_fases_o_con_su_motivo():
    """117:RF-26, RF-28; 114:RF-114 — con el grafo de un sistema real: si trae las letras de sus fases, cada barra con sus
    tres tensiones; si no, el agente recibe el equilibrado con ``por_fases`` en falso y su motivo, nunca un equilibrado
    que pase por desequilibrado (114 T48 se cierra con un grafo real que traiga las fases)."""
    grafo = json.loads((Path(os.environ['CSG_RED_SISTEMA']) / 'grafo.json').read_text(encoding='utf-8'))
    m = MotorAbiertoFases().predecir(grafo)
    con_letras = any(r.get('letras') for r in grafo.get('ramas') or [])
    if con_letras:
        _pgm()
        assert m['por_fases'] and m['estudio'] == 'flujo_desequilibrado'
        assert len(m['v_fases']) == len(m['ids']) and all(len(t) == 3 for t in m['v_fases'])
    else:
        assert not m['por_fases'] and m['estudio'] == 'flujo' and m['motivo']
        assert m['bloqueados'] == {'flujo_desequilibrado': m['motivo']}


def test_117_rf29_agentes_and_restricciones_n1_cortocircuito_y_fiabilidad_con_su_margen():
    """117:RF-29, RF-31; 114:RF-119 — N-1, cortocircuito y fiabilidad de una red con violaciones conocidas: cada una con
    su elemento, su límite y su margen, el motor y su versión; la medida da el lagrangiano y el escudo rechaza la
    acción que sube la corriente de falla."""
    _pgm()
    g = _red_cc()
    tasas = {'ElmLne': {'lambda_km': 0.1, 'r_h': 4.0}, 'ElmTr2': {'lambda': 0.02, 'r_h': 10.0}, 'conmutacion_h': 1.0}
    x = ag.restricciones_para_agente(g, LIMITES, tasas=tasas, limites_ka={60: 2.0, 10: 50.0},
                                     limites_fiabilidad={'saifi': 0.1}, disponibles={'pgm', 'oraculo', 'propio'})
    est = x['estudios']
    assert {k: v['estado'] for k, v in est.items()} == dict.fromkeys(ag.RESTRICCIONES, 'hecho')
    assert all(v['version'] and v['motor'] for v in est.values())
    assert est['cortocircuito']['motor'] == 'pgm' and est['fiabilidad']['motor'] == 'propio'
    for v in x['violaciones']:
        assert {'estudio', 'elemento', 'limite', 'margen'} <= set(v) and v['margen'] < 0
    assert {v['estudio'] for v in x['violaciones']} == set(ag.RESTRICCIONES)
    assert x['cumple'] is False
    medida = x['medida']
    assert medida.cortocircuito_ka == pytest.approx(cc.ik_pgm(g, '3F')['S'] - 2.0)
    assert medida.saifi > 0 and medida.sin_servir_mw > 0
    from convertersmartgrid.adaptadores.madrl_obras import Lagrange
    lam = Lagrange(multiplicadores={'cortocircuito_ka': 1.0, 'saifi': 2.0})
    assert ag.penalidad_restricciones(lam, medida) == pytest.approx(medida.cortocircuito_ka + 2 * medida.saifi)
    with pytest.raises(ValueError, match='sin medida'):
        ag.penalidad_restricciones(Lagrange(), medida)
    mas = _red_cc()
    mas['nodos']['S']['scc_mva'] = 600.0
    despues = ag.restricciones_para_agente(mas, LIMITES, tasas=tasas, limites_ka={60: 2.0, 10: 50.0},
                                           estudios=('cortocircuito',), disponibles={'pgm'})
    antes = ag.restricciones_para_agente(g, LIMITES, tasas=tasas, limites_ka={60: 2.0, 10: 50.0},
                                         estudios=('cortocircuito',), disponibles={'pgm'})
    decision = ag.escudo_restricciones(antes, despues)
    assert not decision.admitida and 'ruptura' in decision.motivo
    assert ag.escudo_restricciones(antes, antes).admitida


def test_117_rf30_agentes_and_restricciones_lo_que_no_se_calcula_no_cuenta_como_cumplido():
    """117:RF-30 — sin tasas, la fiabilidad llega bloqueada con su motivo; sin motor de cortocircuito instalado, el
    cortocircuito también; ninguno cuenta como cumplido aunque el resto no tenga violaciones."""
    g = _red_cc()
    x = ag.restricciones_para_agente(g, LIMITES, estudios=('cortocircuito', 'fiabilidad'),
                                     disponibles={'oraculo', 'propio'})
    assert x['estudios']['fiabilidad']['estado'] == 'bloqueado' and 'tasas' in x['estudios']['fiabilidad']['motivo']
    assert x['estudios']['cortocircuito']['estado'] == 'bloqueado'
    assert 'instalado' in x['estudios']['cortocircuito']['motivo']
    assert all(v['cumple'] is None for v in x['estudios'].values()) and x['cumple'] is False
    assert set(x['pendientes']) == {'cortocircuito', 'fiabilidad'}
    assert x['medida'].saifi is None and x['medida'].cortocircuito_ka is None
    from convertersmartgrid.adaptadores.madrl_obras import Lagrange
    assert ag.penalidad_restricciones(Lagrange(multiplicadores={'saifi': 5.0}), x['medida']) == 0.0


# ============================================================================ estados (RF-2, RF-3)
def test_117_rf2_estados_lo_cerrado_esta_implementado_con_motores_que_lo_declaran():
    """117:RF-2, RF-3 — los estudios de las T4 a T10 están implementados, cada uno con motores que los declaran y con un
    estudio que los calcula en ``despacho``; ninguno cae en un motor de secuencia positiva si es por fases."""
    hechos = ('flujo', 'flujo_desequilibrado', 'cortocircuito', 'contingencias', 'fiabilidad', 'reconectadores',
              'alojamiento', 'curvas_pv', 'cuasi_dinamica', 'troncal', 'punto_apertura', 'condensadores',
              'balance_fases', 'perfil_tension', 'calibracion')
    estudios = dp._estudios()
    for e in hechos:
        estado = me.ESTADO_ABIERTO[e]
        assert estado.madurez == 'implementado' and e in estudios, e
        for m in estado.motores:
            assert e in me.CAPACIDADES[m].estudios, (e, m)
    assert not me.CAPACIDADES['oraculo'].desequilibrio
    assert me.CAPACIDADES['pgm'].falla_a_tierra and not me.CAPACIDADES['pandapower'].falla_a_tierra


def test_042_rf155_el_motor_abierto_no_juzga_las_barras_de_baja():
    """042:RF-155 — usuario (2026-12-10): la tensión se juzga solo en las barras de media; la de baja de una SED a
    0,90 p.u. no es violación, la de media a 0,93 sí."""
    f = rd.Flujo(True, 'oraculo', 'zbus', False, v={'SE1': 0.93, 'SE1_BT': 0.90, 'SE2': 0.99},
                 kv={'SE1': 22.9, 'SE1_BT': 0.38, 'SE2': 22.9})
    viol = rd.violaciones_de_flujo(f, {'tension_min_pu': 0.95, 'tension_max_pu': 1.05})
    assert [(x['tipo'], x['elemento']) for x in viol] == [('subtension', 'SE1')]

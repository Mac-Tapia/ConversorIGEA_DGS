"""Spec 114: el entorno donde aprenden los agentes de obras (RF-159 a RF-165) y la corriente con tomas (082:RF-151).

El 2026-12-30, con cuatro redes reales, una llegaba a norma en el quinto paso y el episodio acababa en el cuarto; la
sección no se ofrecía, el regulador no se medía y la transferencia entre dos SET no existía. Aquí, con redes pequeñas
sin ninguna empresa, cada uno de esos fallos.
"""
from __future__ import annotations

import copy
from dataclasses import replace

import numpy as np
import pytest

from convertersmartgrid.adaptadores import madrl_obras as mo
from convertersmartgrid.adaptadores import masac_entorno as me
from convertersmartgrid.adaptadores.digital_twin.muestra_radial import ModeloRadial
from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra

CONDUCTORES = tuple((f'C{i}', 10.0, 0.5 - 0.08 * i, 0.38, 0.3 + 0.1 * i) for i in range(5))
OBRAS = mo.ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=0,
                           costo_seccion_km=15.0, costo_regulador=40.0, conductores=CONDUCTORES,
                           regulador_min_km=1.0, margen_sin_tasa=1.25)
P = me.ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, max_tomas=0,
                        max_consignas=0)


def _linea(ident, a, b, **extra):
    return {'id': ident, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'r_ohm': 0.5, 'x_ohm': 0.4, 'inom_ka': 0.3,
            'km': 1.0, 'cerrada': True, **extra}


def _maniobra(ident, a, b, cerrada=True, **extra):
    return {'id': ident, 'clase': 'ElmCoup', 'desde': a, 'hasta': b, 'cerrada': cerrada, **extra}


def _red(ramales=((6, 0.35),), v_pu=1.0):
    """Una SET que es su propia fuente en 10 kV y un alimentador AL con los ramales ``(barras, MW por barra)``."""
    nodos = {'F': {'kv': 10.0, 'fuente': True, 'v_pu': v_pu}, 'N0': {'kv': 10.0}}
    ramas = [_maniobra('CAB', 'F', 'N0', alimentador='AL')]
    for k, (n, mw) in enumerate(ramales):
        antes = 'N0'
        for i in range(1, n + 1):
            b = f'R{k}N{i}'
            nodos[b] = {'kv': 10.0, 'p_mw': mw, 'q_mvar': mw * 0.5}
            ramas.append(_linea(f'R{k}L{i}', antes, b))
            antes = b
    return {'nodos': nodos, 'ramas': ramas}


def _con_regulador(posicion=8.0, **toma):
    """La red con un regulador automático que ya existe, en la mitad de su recorrido, tras el segundo tramo."""
    red = _red(((6, 0.3),))
    red['nodos']['R0N2b'] = {'kv': 10.0}
    for r in red['ramas']:
        if r['desde'] == 'R0N2':
            r['desde'] = 'R0N2b'
    red['ramas'].append({'id': 'REG', 'clase': 'ElmVoltreg', 'desde': 'R0N2', 'hasta': 'R0N2b', 'r_ohm': 0.0,
                         'x_ohm': 0.03, 'inom_ka': 0.4, 'cerrada': True, 'u_desde_kv': 10.0, 'u_hasta_kv': 10.0,
                         'toma': {'automatica': True, 'lado': 1, 'maximo': 16.0, 'minimo': -16.0, 'neutra': 0.0,
                                  'paso_pct': 0.625, 'posicion': 0.0, 'posicion_efectiva': posicion, **toma}})
    return red


def _tension(grafo):
    m = muestra(grafo)
    v = mo.con_reguladores(grafo, m, np.asarray(ModeloRadial().predecir(grafo)['v']))
    return dict(zip(m.ids, map(float, v), strict=True))


def test_114_rf159_el_episodio_tiene_los_pasos_de_su_escalera():
    """114:RF-159 — bancos + candidatas de sección, terna y regulador + una transferencia; el declarado se respeta."""
    assert OBRAS.max_pasos == OBRAS.max_bancos + 3 * OBRAS.candidatos + 1
    assert replace(OBRAS, max_pasos=0, candidatos=5, max_bancos=4).max_pasos == 4 + 15 + 1
    assert replace(OBRAS, max_pasos=6).max_pasos == 6
    assert mo.ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=0, max_pasos=0,
                              escalones=('transferencia',)).max_pasos == 1
    e = me.EntornoAgente(_red(), P)
    e.reset(seed=1)
    assert e.limite_pasos == OBRAS.max_pasos


def test_114_rf160_los_conductores_salen_de_las_lineas_aereas_trifasicas_que_usa_la_red(tmp_path):
    """114:RF-160 — ni el cable, ni el de dos fases, ni el de otra empresa, ni el que la red no usa; uno por tensión."""
    from convertersmartgrid.aplicacion import catalogo_obras as co

    ruta = tmp_path / 'obras.sqlite'

    def tipo(nombre, r, x, i, kv=10.0, empresa='Una'):
        return {'nombre': nombre, 'kv': kv, 'r_ohm_km': r, 'x_ohm_km': x, 'inom_ka': i, 'empresa': empresa}

    co.ampliar({'conductores': [tipo('AEREO_LARGO', .6, .45, .2), tipo('AEREO', .6, .45, .2),
                                tipo('AEREO_22', .6, .45, .2, kv=22.9), tipo('CABLE', .15, .12, .37),
                                tipo('DOS_FASES', 1.1, .44, .14), tipo('SIN_USO', .3, .4, .4),
                                tipo('AJENO', .27, .43, .34, empresa='Otra')]}, ruta)
    red = {'nodos': {}, 'ramas': [
        {'clase': 'ElmLne', 'tipo': {'rline': r, 'xline': x, 'sline': i, 'nlnph': n, 'bline': b}}
        for r, x, i, n, b in ((.6, .45, .2, 3, 3.1), (.15, .12, .37, 3, 95.0), (1.1, .44, .14, 2, 3.0),
                              (.27, .43, .34, 3, 3.0))]}
    assert [c[0] for c in co.conductores_de_la_red(red, empresa='Una', ruta=ruta)] == ['AEREO', 'AEREO_22']
    assert co.conductores_de_la_red({'nodos': {}, 'ramas': []}, empresa='Una', ruta=ruta) == ()


def test_114_rf160_cada_ramal_con_baja_tension_tiene_su_camino_y_se_ofrece_el_conductor_mayor():
    """114:RF-160 — dos ramales en baja tensión: con solo la barra peor, el segundo no tenía ninguna obra."""
    e = mo.EntornoObras(red := _red(((7, 0.4), (6, 0.45))), mo.zonas_por_alimentador(red), OBRAS)
    ternas = [x for lista in e.acciones.values() for x in lista if x.tipo == 'terna']
    assert {x.elemento[:2] for x in ternas} == {'R0', 'R1'}
    secciones = [x for lista in e.acciones.values() for x in lista if x.tipo == 'seccion']
    assert len(secciones) == OBRAS.candidatos and {x.elemento[:2] for x in secciones} == {'R0', 'R1'}
    assert CONDUCTORES[-1][0] in {x.conductor[0] for x in secciones}
    pocas = secciones[:2]
    assert mo._repartidas(pocas, 3) == pocas


def test_114_rf160_la_seccion_no_borra_la_terna():
    """114:RF-160 — el conductor nuevo va en el circuito que estaba; el otro sigue en paralelo, en cualquier orden."""
    terna = mo.Accion('terna', 'R0L1', 1.0, ramas=('R0L1',), km=1.0)
    seccion = mo.Accion('seccion', 'R0L1', 1.0, ramas=('R0L1',), km=1.0, conductor=('C', 0.2, 0.3, 0.5))
    g = _red()
    rama = next(r for r in g['ramas'] if r['id'] == 'R0L1')
    mo.aplicar(g, terna, OBRAS)
    assert (rama['r_ohm'], rama['x_ohm'], rama['inom_ka']) == pytest.approx((0.25, 0.2, 0.6))
    mo.aplicar(g, seccion, OBRAS)
    z = 1 / (1 / complex(0.2, 0.3) + 1 / complex(0.5, 0.4))
    assert complex(rama['r_ohm'], rama['x_ohm']) == pytest.approx(z)
    assert 0.5 < rama['inom_ka'] <= 0.8


def test_114_rf161_el_regulador_para_en_su_banda_y_el_dibujado_al_reves_regula_aguas_abajo():
    """114:RF-161, 082:RF-121 — por tomas hasta la banda, como el oráculo; nunca la consigna exacta."""
    from convertersmartgrid.aplicacion.catalogo_reguladores import tomas_hasta_la_banda

    assert tomas_hasta_la_banda(0.92, 1.0, 0.01, 0.00625, 16, 16) == 13
    assert tomas_hasta_la_banda(0.92, 1.0, 0.01, 0.00625, 4, 16) == 4
    assert tomas_hasta_la_banda(1.0, 1.0, 0.01, 0.00625, 16, 16) == 0
    assert tomas_hasta_la_banda(1.05, 1.0, 0.01, 0.00625, 16, 16) < 0
    g = _red()
    mo.aplicar(g, mo.Accion('regulador', 'R0L4', 1.0), OBRAS)
    v = _tension(g)
    assert 0.99 <= v['R0N4'] < 1.0
    al_reves = copy.deepcopy(g)
    r = next(x for x in al_reves['ramas'] if x['id'] == 'R0L4')
    r['desde'], r['hasta'] = r['hasta'], r['desde']
    assert _tension(al_reves) == pytest.approx(v)


def test_114_rf161_el_regulador_automatico_que_ya_esta_sigue_su_tension():
    """114:RF-161 — con su toma clavada en la de la máxima, en valle daba una sobretensión que la red no tiene."""
    red = _con_regulador()
    con = mo.con_automaticos(red)
    assert con is not red and 'reguladores' not in red
    assert mo.con_automaticos(con) is con
    en_maxima = _tension(red)['R0N2b']
    assert _tension(con)['R0N2b'] == pytest.approx(en_maxima)
    valle, valle_con = mo.grafo_en_valle(red, 0.1, {}), mo.grafo_en_valle(con, 0.1, {})
    assert _tension(valle)['R0N2b'] > en_maxima + 0.015
    assert abs(_tension(valle_con)['R0N2b'] - en_maxima) <= 0.01 + 1e-9
    # En el tope de sus tomas no se sabe qué consigna tiene; sin control automático, la toma es fija.
    assert mo.con_automaticos(tope := _con_regulador(16.0)) is tope
    assert mo.con_automaticos(fija := _con_regulador(automatica=False)) is fija


@pytest.mark.parametrize('por_subred', [False, True])
def test_114_rf161_masac_ve_el_regulador_en_el_paso_en_que_lo_pone(por_subred):
    """114:RF-161 — la subred del paso no lo medía: se pagaba y no cambiaba nada hasta terminar el episodio."""
    p = replace(P, obras=replace(OBRAS, escalones=('regulador',), max_pasos=5))
    e = me.EntornoAgente(_red(), p, por_subred=por_subred)
    e.reset(seed=1)
    a = next(x for x in e.possible_agents if x.startswith('alimentador:'))
    i = next(k for k, x in enumerate(e.huecos[a]) if x is not None and x.tipo == 'regulador')
    reg = e.huecos[a][i].elemento
    barra = e._rama[reg]['hasta']
    antes = e.estado.tension[barra]
    e.step({a: i})
    assert e.estado.tension[barra] > antes + 0.02


def test_114_rf162_la_obra_que_crea_sobretension_se_retira_sin_cobrarla_y_abre_el_siguiente():
    """114:RF-162 — en los dos entornos: la red queda como estaba, no se paga y se abre el escalón siguiente."""
    red = _red()
    p = replace(P, obras=replace(OBRAS, escalones=('terna', 'regulador')))
    # MAPPO-GAT
    o = mo.EntornoObras(red, mo.zonas_por_alimentador(red), p.obras, factor_valle=0.4)
    zona = next(iter(o.zonas))
    i = next(k for k, x in enumerate(o.acciones[zona]) if x.tipo == 'terna')
    o.vara_valle = mo.Vara(o.vara_valle.piso, {n: x - 1.0 for n, x in o.vara_valle.techo.items()}, o.vara_valle.tope_carga)
    o._medidas.clear()
    o._medir()                                      # con el techo tan bajo, cualquier subida en valle es sobretensión
    ramas = copy.deepcopy(o.grafo['ramas'])
    o.paso({zona: i + 1})
    assert o.grafo['ramas'] == ramas and o.costo == 0 and not o.obras()
    assert i in o.hechas[zona] and i in o.retiradas[zona]
    assert 'regulador' in o.permitidas(zona)[1]
    # MASAC
    e = me.EntornoAgente(red, p)
    e.reset(seed=1)
    a = next(x for x in e.possible_agents if x.startswith('alimentador:'))
    v = e.vara['valle']
    e.vara['valle'] = mo.Vara(v.piso, {n: x - 1.0 for n, x in v.techo.items()}, v.tope_carga)
    e.estado = e._medir()
    ramas = copy.deepcopy(e.grafo['ramas'])
    k = next(k for k, x in enumerate(e.huecos[a]) if x is not None and x.tipo == 'terna')
    e.step({a: k})
    assert e.grafo['ramas'] == ramas and e.costo_obras == 0
    assert e.historial[-1]['acciones'] == {} and a in e.historial[-1]['retiradas']


def _dos_set(cola_mw):
    """AL1 largo con su seccionador, y AL2 en otra SET (otra fuente), con una maniobra abierta entre los dos."""
    red = _red(((6, 0.45),))
    red['ramas'] = [_maniobra('SEC', 'R0N3', 'R0N4') if r['id'] == 'R0L4' else r for r in red['ramas']]
    red['nodos'] |= {'G': {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}, 'M0': {'kv': 10.0},
                     'M1': {'kv': 10.0, 'p_mw': cola_mw, 'q_mvar': cola_mw / 2}}
    red['ramas'] += [_maniobra('CAB2', 'G', 'M0', alimentador='AL2'), _linea('ML1', 'M0', 'M1'),
                     _maniobra('ENL', 'M1', 'R0N6', cerrada=False)]
    return red


def test_114_rf163_la_transferencia_entre_dos_set_la_ofrece_el_agente_del_sistema():
    """114:RF-163 — cada SET es su fuente; las une una maniobra abierta. Los estudios (RF-60) siguen por fuente."""
    e = me.EntornoAgente(red := _dos_set(0.1), P)
    e.reset(seed=1)
    sistemas = [a for a, ag in e.estructura.items() if ag.nivel == 'sistema']
    assert len(sistemas) == 1
    assert [x.elemento for x in e.huecos[sistemas[0]] if x is not None and x.tipo == 'transferencia'] == ['ENL|SEC']
    assert sum(ag.nivel == 'sistema' for ag in me.jerarquia(red).values()) == 2
    sin = {**red, 'ramas': [r for r in red['ramas'] if r['id'] != 'ENL']}
    assert sum(ag.nivel == 'sistema' for ag in me.jerarquia(sin, unir_por_maniobras=True).values()) == 2


@pytest.mark.parametrize(('cola_mw', 'queda'), [(0.1, True), (3.3, False)])
def test_114_rf162_la_transferencia_que_saca_de_norma_al_vecino_se_deshace(cola_mw, queda):
    """114:RF-162 — pasar la cola a un vecino que cumplía y deja de cumplir no arregla nada: vuelve como estaba."""
    p = replace(P, factor_valle=None, obras=replace(OBRAS, escalones=('transferencia',), max_pasos=3))
    e = me.EntornoAgente(_dos_set(cola_mw), p)
    e.reset(seed=1)
    vecino = 'alimentador:AL2'
    assert e.estado.en_norma_agente(vecino) and not e.estado.en_norma_agente('alimentador:AL')
    a = next(x for x, ag in e.estructura.items() if ag.nivel == 'sistema')
    i = next(k for k, x in enumerate(e.huecos[a]) if x is not None and x.tipo == 'transferencia')
    assert e.mascara(a)[i]
    e.step({a: i})
    assert e._rama['ENL']['cerrada'] is queda and e._rama['SEC']['cerrada'] is not queda
    assert e.estado.en_norma_agente(vecino)
    assert e.costo_maniobras == pytest.approx(P.costo_maniobra if queda else 0.0)


@pytest.mark.parametrize('familia', ['masac_obras', 'madrl_obras'])
def test_114_rf164_una_red_que_ya_cumple_no_sale_a_colab(familia):
    """114:RF-164 — el paquete del 21-12 llevaba una red en norma y MASAC entrenó sin una sola decisión."""
    from dataclasses import asdict

    from convertersmartgrid.presentacion.web.entrenar_colab import _motivo_fuera

    r = me.factibilidad_obras(_red(((3, 0.05),)), asdict(P), familia=familia)
    assert r['ya_cumple'] and not r['factible'] and 'ya cumple' in r['motivo']
    assert 'ya cumple' in _motivo_fuera(r)
    otra = me.factibilidad_obras(_red(), asdict(P), familia=familia)
    assert otra['factible'] and not otra['ya_cumple'] and otra['escalera']['obras']


def test_114_rf165_la_paciencia_cuenta_desde_que_aprende():
    """114:RF-165 — con la memoria aún corta no se para; con ella, la paciencia sigue parando."""
    pytest.importorskip('torch')
    from convertersmartgrid.adaptadores.masac_politica import ConfigMASAC, entrenar_masac
    from convertersmartgrid.aplicacion.entrenamiento_remoto import AJUSTES_GPU_GRANDE

    e = me.EntornoAgente(_red(), P)
    cfg = ConfigMASAC(mejora_minima=1e9, episodios=12, semilla=1, evaluar_cada=1, paciencia=2, ocultas=8, lote=4)
    agente, curva = entrenar_masac(e, replace(cfg, inicio=10_000))
    assert len(curva) == 12 and agente.actualizaciones == 0
    agente, curva = entrenar_masac(e, replace(cfg, inicio=1))
    assert len(curva) < 12 and agente.actualizaciones > 0
    orden = AJUSTES_GPU_GRANDE['masac_obras'].split()
    assert orden[orden.index('--inicio') + 1] == orden[orden.index('--lote') + 1]


@pytest.mark.parametrize('motor', ['pgm', 'dss'])
def test_082_rf151_la_corriente_del_regulador_es_la_que_pasa(motor):
    """082:RF-151 — con toma, la serie del π lleva una corriente que circula y no pasa: 27 % salía como 2198 %."""
    pytest.importorskip({'pgm': 'power_grid_model', 'dss': 'dss'}[motor])
    red = _con_regulador()
    for d in red['nodos'].values():
        d['letras'] = 'ABC'
    for r in red['ramas']:
        r['letras'] = 'ABC'
    # Un final de una fase: con la red equilibrada el gemelo no necesita el motor por fases y no da corrientes por fase.
    red['nodos']['R0N6'] |= {'letras': 'A', 'p_mw': 0.03, 'q_mvar': 0.015}
    next(r for r in red['ramas'] if r['id'] == 'R0L6')['letras'] = 'A'
    m = muestra(red)
    sol = mo.flujo_por_fases(m, motor)
    assert sol is not None and sol.convergio
    fases = mo.carga_por_fase(m, sol.i_ramas)
    equilibrada = mo.cargas_de_rama(m, np.asarray(sol.v), np.asarray(sol.theta))
    assert fases['REG'] == pytest.approx(equilibrada['REG'], rel=0.09)


def test_114_rf166_la_puerta_juzga_la_politica_con_el_valle_con_que_aprendio(tmp_path, monkeypatch):
    """114:RF-166 — la puerta y la escalera medían solo la máxima: una obra con sobretensión en valle pasaba."""
    pytest.importorskip('torch_geometric')
    from convertersmartgrid.adaptadores import madrl_politica as mp
    from convertersmartgrid.adaptadores.madrl_puerta import obras_de_la_politica

    vistos = []

    def evaluar(plano, _politica):
        vistos.append((plano.e.factor_valle, plano.e.por_fases))
        return {'en_norma': False, 'costo': 0.0}

    monkeypatch.setattr(mp, 'evaluar_politica', evaluar)
    politica = mp.crear_politica(fases=True)
    assert obras_de_la_politica(_red(), OBRAS, politica, factor_valle=0.4)[1] == []
    assert vistos == [(0.4, True)]                      # 114:RF-167: y por fases, si aprendió por fases
    red = _red()
    m = mp.guardar_mappo(tmp_path, mp.crear_politica(), OBRAS, [('grafo.json', red)], factor_valle=0.4)
    assert m['factor_valle'] == 0.4


def _con_fases():
    """Un ramal de una fase cargado: al 100 % o menos equilibrado, sobrecargado en su fase."""
    red = _red(((4, 0.1),))
    for d in red['nodos'].values():
        d['letras'] = 'ABC'
    for r in red['ramas']:
        r['letras'] = 'ABC'
    red['nodos']['R0N4'] |= {'letras': 'A', 'p_mw': 0.9, 'q_mvar': 0.3}
    ultima = next(r for r in red['ramas'] if r['id'] == 'R0L4')
    ultima |= {'letras': 'A', 'inom_ka': 0.1}
    return red


def test_114_rf167_todo_el_entrenamiento_mide_por_fases(tmp_path):
    """114:RF-167 — un ramal de una fase con su fase sobrecargada salía «en norma» del paquete medido equilibrado."""
    pytest.importorskip('power_grid_model')
    import json
    from dataclasses import asdict

    from convertersmartgrid.aplicacion.entrenamiento_remoto import FAMILIAS

    red = _con_fases()
    assert me.factibilidad_obras(red, asdict(P), familia='madrl_obras')['ya_cumple']
    (tmp_path / 'grafo.json').write_text(json.dumps(red), encoding='utf-8')
    (tmp_path / 'parametros.json').write_text(json.dumps(asdict(P)), encoding='utf-8')
    for familia in ('madrl_obras', 'masac_obras'):
        r = me.factibilidad_de_carpeta(tmp_path, familia)
        assert not r['ya_cumple'] and r['factible'], (familia, r['motivo'])
        assert '--por-fases' in FAMILIAS[familia]['entrenar'].split()


def test_114_rf167_masac_guarda_con_que_flujo_aprendio_y_se_juzga_con_el(tmp_path):
    """114:RF-167 — la política por fases tiene otras dimensiones: medida equilibrada, la puerta la rechazaba."""
    pytest.importorskip('torch')
    pytest.importorskip('power_grid_model')
    from convertersmartgrid.adaptadores.masac_politica import MASAC, ConfigMASAC, cargar_masac, guardar_masac
    from convertersmartgrid.adaptadores.masac_sombra import proponer_en_sombra

    red = _con_fases()
    e = me.EntornoAgente(red, P, evaluador=me.MotorAbiertoFases())
    guardar_masac(tmp_path, MASAC.para(e, ConfigMASAC(ocultas=8)), por_fases=e.fases)
    politica = cargar_masac(tmp_path)
    assert politica.fases
    assert proponer_en_sombra(red, P, politica)['agente']


def test_114_rf168_un_estado_ya_medido_no_se_vuelve_a_calcular_y_da_lo_mismo(monkeypatch):
    """114:RF-168 — con la memoria y sin ella, el mismo episodio paso a paso; repetido, ningún flujo."""
    red = _red()
    e = mo.EntornoObras(red, mo.zonas_por_alimentador(red), OBRAS, factor_valle=0.4)
    sin = mo.EntornoObras(red, mo.zonas_por_alimentador(red), OBRAS, factor_valle=0.4)
    cuenta = [0]
    medir = mo.EntornoObras.medir_grafo

    def contar(self, *a):
        cuenta[0] += self is e
        return medir(self, *a)

    monkeypatch.setattr(mo.EntornoObras, 'medir_grafo', contar)
    rng = np.random.default_rng(5)
    zona = next(iter(e.zonas))
    for _ in range(4):
        e.reiniciar()
        sin._medidas.clear()
        sin.reiniciar()
        fin, jugadas = False, []
        while not fin:
            permitidas = np.flatnonzero(e.mascara(zona))
            jugadas.append(int(rng.choice(permitidas[1:] if len(permitidas) > 1 else permitidas)))
            sin._medidas.clear()
            (r, fin), (r2, fin2) = e.paso({zona: jugadas[-1]}), sin.paso({zona: jugadas[-1]})
            assert (r, fin) == (pytest.approx(r2), fin2) and e.estado.vm_min == pytest.approx(sin.estado.vm_min)
    hechos = cuenta[0]
    e.reiniciar()
    for i in jugadas:
        e.paso({zona: i})
    assert cuenta[0] == hechos


@pytest.mark.parametrize('por_subred', [False, True])
def test_114_rf169_esperar_un_paso_no_es_rendirse(por_subred):
    """114:RF-169 — con obras posibles, «nada» gasta un paso y no pide ningún flujo; al último paso se cobra la norma."""
    e = me.EntornoAgente(_red(), P, por_subred=por_subred)
    e.reset(seed=1)
    flujos = [0]
    predecir = e.evaluador.predecir

    class Contador:
        def predecir(self, g):
            flujos[0] += 1
            return predecir(g)

    e.evaluador = Contador()
    e.step({})
    assert e.agents and flujos[0] == 0 and e.historial[-1]['recompensa'] == 0
    while e.agents:
        e.step({})
    assert e.pasos == e.limite_pasos and e.historial[-1]['componentes']['norma'] < 0


def test_114_rf170_el_costo_no_tapa_la_tension_y_la_primera_politica_es_uniforme():
    """114:RF-170 — con un costo de 909 en la entrada, el actor decidía solo por él y la entropía caía a cero."""
    torch = pytest.importorskip('torch')
    from convertersmartgrid.adaptadores.masac_politica import MASAC, ConfigMASAC

    agente = MASAC({'alimentador': (6, 4)}, 5, ConfigMASAC(ocultas=16, semilla=3))
    red = agente.niveles['alimentador']
    obs = torch.tensor([[909.0, 0.93, 1.0, 0.0, 817.0, 540.0]])
    p = torch.softmax(red.logits(obs, torch.tensor([[True, True, True, False]])), 1)[0]
    assert p[3] == 0 and torch.allclose(p[:3], torch.full((3,), 1 / 3), atol=0.05)
    assert red.q1(torch.cat([torch.full((1, 5), 900.0), obs], 1)).abs().max() < 0.5
    assert red.actor[0](obs).abs().max() < 7


def test_114_rf171_la_transicion_llega_a_la_siguiente_decision_del_agente():
    """114:RF-171 — los pasos sin elección no se guardan, pero lo que se ganó en ellos sí cuenta, descontado."""
    pytest.importorskip('torch')
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.masac_politica import transiciones

    def ve(n, x):
        return {'observation': np.full(2, float(x)), 'action_mask': np.array([True] + [True] * n + [False] * (2 - n))}

    # A elige en el paso 0 y en el 3; B, solo en el 1. El episodio termina en el 3.
    vistas = [{'A': ve(1, 0), 'B': ve(0, 0)}, {'A': ve(0, 1), 'B': ve(2, 1)}, {'A': ve(0, 2), 'B': ve(0, 2)},
              {'A': ve(2, 3), 'B': ve(0, 3)}, {'A': ve(0, 4), 'B': ve(0, 4)}]
    pasos = [{'obs': vistas[t], 'acciones': {'A': 1, 'B': 0}, 'recompensa': -(10.0 ** t), 'estado': np.array([t]),
              'siguiente': vistas[t + 1], 'siguiente_estado': np.array([t + 1]), 'fin': t == 3} for t in range(4)]
    entorno = SimpleNamespace(estructura={a: SimpleNamespace(nivel=a) for a in 'AB'})
    hechas = transiciones(SimpleNamespace(pasos=pasos), entorno, 2.0, 0.5)
    assert [(n, t['pasos'], t['fin'], t['obs2'][0], t['recompensa']) for n, t in hechas] == [
        ('A', 3, False, 3.0, pytest.approx(-(1 + 0.5 * 10 + 0.25 * 100) / 2)),
        ('B', 3, True, 4.0, pytest.approx(-(10 + 0.5 * 100 + 0.25 * 1000) / 2)),
        ('A', 1, True, 4.0, pytest.approx(-500.0))]


def test_114_rf172_la_entropia_de_un_episodio_vale_menos_que_incumplir():
    """114:RF-172 — con la temperatura en 1, alargar el episodio daba más que dejar la red en norma."""
    pytest.importorskip('torch')
    from convertersmartgrid.adaptadores.masac_politica import MASAC, ConfigMASAC

    cfg = ConfigMASAC(ocultas=8)
    e = me.EntornoAgente(_red(), P)
    e.reset(seed=1)
    alfa = float(MASAC.para(e, cfg).niveles['alimentador'].log_alfa.exp().detach())
    assert alfa == pytest.approx(cfg.alfa_inicial)
    opciones = max(int(e.mascara(a).sum()) for a in e.agents)
    assert alfa * e.limite_pasos * np.log(opciones) < e.penalidad_final() / e.presupuesto


def test_114_rf173_cada_agente_aprende_de_su_zona_y_el_retorno_sigue_siendo_del_equipo():
    """114:RF-173 — con la recompensa común, el alimentador que se arregla con una obra aprendía a no ponerla."""
    e = me.EntornoAgente(_red(), P)
    e.reset(seed=1)
    otro = next(a for a in e.agents if e.mascara(a)[1:].any())
    fin, primera = False, True
    while not fin:
        costo = e.costo_de[otro]
        _o, r, ter, tru, info = e.step({otro: int(np.flatnonzero(e.mascara(otro))[1])} if primera else {})
        puesto = (e.costo_de[otro] - costo) / e.escala
        fin = any(ter.values()) or any(tru.values())
        assert len(set(r.values())) == 1
        if not fin:
            comun = info[otro]['recompensa']['tiempo'] + info[otro]['recompensa']['perdidas']
            assert info[otro]['propia'] == pytest.approx(comun - puesto)
            assert all(info[a]['propia'] == pytest.approx(comun) for a in info if a != otro)
        primera = False
    zona = {a: 0.0 for a in e.estructura} if e.estado.en_norma else e.penalidad_por_zona()
    for a in e.estructura:
        assert (zona[a] >= e.presupuesto) == (not e.estado.en_norma_agente(a))


def test_114_rf174_la_transferencia_que_empeora_a_uno_que_ya_incumplia_se_deshace():
    """114:RF-174 — solo se miraba al que cumplía: el que ya estaba fuera recibía la cola y se quedaba sin arreglo."""
    p = replace(P, factor_valle=None, obras=replace(OBRAS, escalones=('transferencia',), max_pasos=3))
    e = me.EntornoAgente(_dos_set(5.0), p)
    e.reset(seed=1)
    vecino = 'alimentador:AL2'
    antes = e.estado.por_agente[vecino].sobrecarga
    assert antes > 0
    a = next(x for x, ag in e.estructura.items() if ag.nivel == 'sistema')
    i = next(k for k, x in enumerate(e.huecos[a]) if x is not None and x.tipo == 'transferencia')
    assert e.mascara(a)[i]
    e.step({a: i})
    assert not e._rama['ENL']['cerrada'] and e._rama['SEC']['cerrada']
    assert e.estado.por_agente[vecino].sobrecarga == pytest.approx(antes) and e.costo_maniobras == 0.0


def test_114_rf175_el_tramo_cambiado_deja_de_verse_sobrecargado_por_subred():
    """114:RF-175 — la subred equilibrada no trae carga por fase: la de partida se quedaba y pedía más obras."""
    pytest.importorskip('power_grid_model')
    red = _red(((3, 1.6),))
    red['nodos'] |= {'X0': {'kv': 10.0}, 'X1': {'kv': 10.0, 'p_mw': 0.05, 'q_mvar': 0.02}}
    red['ramas'] += [_maniobra('CAB2', 'F', 'X0', alimentador='AL2'), _linea('XL1', 'X0', 'X1', fases=1)]
    for x in (*red['nodos'].values(), *red['ramas']):
        x['letras'] = 'ABC'
    red['nodos']['X1']['letras'] = red['ramas'][-1]['letras'] = 'A'
    e = me.EntornoAgente(red, replace(P, factor_valle=None), evaluador=me.MotorAbiertoFases(), por_subred=True)
    e.reset(seed=1)
    a = 'alimentador:AL'
    antes = e.estado.por_agente[a].sobrecarga
    assert antes > 0 and e.estado.carga_fases
    while e.agents and e.mascara(a)[1]:
        e.step({a: 1})
        assert e.estado.por_agente[a].sobrecarga == pytest.approx(e._medir().por_agente[a].sobrecarga, abs=1.0)
    assert any(x[0] == 'seccion' for h in e.historial for x in h['acciones'].values())
    assert e.estado.por_agente[a].sobrecarga < antes


def test_114_rf176_tras_un_paso_sin_actuar_no_se_vuelve_a_ofrecer_nada():
    """114:RF-176 — la política sin azar repetía «nada» hasta el último paso con la red igual, y la puerta la rechazaba."""
    e = me.EntornoAgente(_red(), P)
    e.reset(seed=1)
    a = 'alimentador:AL'
    assert e.mascara(a)[me.NADA] and e.mascara(a)[1:].any()
    e.step({})
    assert not e.mascara(a)[me.NADA] and e.mascara(a)[1:].any()
    e.step({a: 1})
    assert e.mascara(a)[me.NADA]
    # Una política que siempre prefiere «nada» si se la dejan llega a norma igual.
    r = me.jugar(e, lambda _a, _o, m: me.NADA if m[me.NADA] else int(np.flatnonzero(m)[0]), semilla=1)
    assert r.resultado['en_norma']

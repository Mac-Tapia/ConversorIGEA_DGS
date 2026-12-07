"""Spec 074: el entorno multiagente de obras, su máscara, sus penalidades y sus controles."""
from __future__ import annotations

import copy
import itertools

import numpy as np
import pytest

from convertersmartgrid.adaptadores.digital_twin.oraculo import ModeloRadial, muestra
from convertersmartgrid.adaptadores.madrl_obras import (
    NINGUNA,
    EntornoError,
    EntornoObras,
    EntornoPlano,
    Lagrange,
    ParametrosObras,
    candidatos_de,
    cargas_de_rama,
    comparar_controles,
    control_escalera,
    control_nsga2,
    control_nsga2_sistema,
    evaluar_grafo,
    fidelidad,
    puerta_del_aprendizaje,
    subred,
    zonas_por_alimentador,
    zonas_por_fuente,
)

P = ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3, costo_banco=10.0,
                    costo_terna_km=50.0, candidatos=4, max_bancos=2, max_pasos=6)


def _linea(prefijo: str, n: int, p_mw: float, r: float = 0.6, inom: float = 1.0, km: float | None = 1.0) -> tuple[dict, list]:
    nodos = {f'{prefijo}{i}': {'kv': 10.0, 'p_mw': p_mw, 'q_mvar': p_mw * 0.5} for i in range(1, n)}
    nodos[f'{prefijo}0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'{prefijo}L{i}', 'clase': 'ElmLne', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}', 'r_ohm': r,
              'x_ohm': r / 2, 'inom_ka': inom, 'cerrada': True, **({'km': km} if km else {})} for i in range(n - 1)]
    return nodos, ramas


def _red(cargado=True, km=1.0):
    n1, r1 = _linea('A', 8, 0.4 if cargado else 0.01, km=km)
    n2, r2 = _linea('B', 6, 0.01, km=km)
    return {'nodos': {**n1, **n2}, 'ramas': r1 + r2}, {'A': [f'A{i}' for i in range(8)], 'B': [f'B{i}' for i in range(6)]}


def test_la_fisica_mide_y_una_isla_no_es_subtension():
    """074:RF-1 — la red cargada viola; la ligera, no; una barra sin fuente no cuenta como subtensión."""
    g, _z = _red()
    e = evaluar_grafo(g, P)
    assert not e.en_norma and e.subtension > 0 and e.vm_min < 0.95
    assert evaluar_grafo(_red(cargado=False)[0], P).en_norma
    g2, _z = _red(cargado=False)
    g2['nodos']['ISLA'] = {'kv': 10.0, 'p_mw': 1.0}
    assert evaluar_grafo(g2, P).en_norma
    # Una rama pequeña se sobrecarga sin que caiga la tensión.
    n, r = _linea('C', 3, 2.0, r=0.01, inom=0.05)
    assert evaluar_grafo({'nodos': n, 'ramas': r}, P).sobrecarga > 0


def test_la_carga_no_depende_de_la_impedancia_de_un_tramo_corto():
    """074:RF-1 — el oráculo sube la z de los tramos cortos; la corriente sale de la suma aguas abajo."""
    n, r = _linea('C', 3, 1.0, r=1e-7, inom=0.1)
    m = muestra({'nodos': n, 'ramas': r})
    o = ModeloRadial().predecir({'nodos': n, 'ramas': r})
    cargas = cargas_de_rama(m, np.asarray(o['v']), np.asarray(o['theta']))
    # 2 MW + 1 Mvar en 10 kV pasan por el primer tramo: |S| / (√3·10 kV) = 129 A sobre 100 A.
    assert cargas['CL0'] == pytest.approx(100 * np.hypot(2, 1) / (3 ** 0.5 * 10) / 0.1, rel=0.01)
    assert cargas['CL1'] == pytest.approx(cargas['CL0'] / 2, rel=0.01)


def test_el_entorno_debe_reproducir_lo_medido():
    """074:RF-7 — con lo que da la propia física vale; con otra medida, o sin ella, no."""
    n, r = _linea('C', 4, 0.1)
    g = {'nodos': n, 'ramas': r}
    m = muestra(g)
    o = ModeloRadial().predecir(g)
    v, th = np.asarray(o['v']), np.asarray(o['theta'])
    propias = cargas_de_rama(m, v, th)
    tensiones = {x: float(v[i]) for i, x in enumerate(m.ids)}
    assert fidelidad(g, tensiones, propias)['vale'] is True
    assert fidelidad(g, {x: u - 0.05 for x, u in tensiones.items()}, propias)['vale'] is False
    assert fidelidad(g, tensiones, {x: c + 50 for x, c in propias.items()})['vale'] is False
    # Una sola rama muy errada, con la media baja: esa rama es la que decidiría una obra.
    una = {x: c + (30 if x == 'CL0' else 0) for x, c in propias.items()}
    assert fidelidad(g, tensiones, una, max_error_carga_pct=100)['vale'] is False
    sin = fidelidad(g, {}, {})
    assert sin['vale'] is False and 'medidas' in sin['motivo']


def test_una_zona_por_cada_fuente():
    """074:RF-1 — sale de la red, sin tabla de alimentadores; una barra sin fuente no entra en ninguna."""
    n1, r1 = _linea('A', 3, 0.1)
    n2, r2 = _linea('B', 2, 0.1)
    z = zonas_por_fuente({'nodos': {**n1, **n2, 'ISLA': {'kv': 10.0}}, 'ramas': r1 + r2})
    assert z == {'A0': ['A0', 'A1', 'A2'], 'B0': ['B0', 'B1']}
    r1[0]['cerrada'] = False
    assert zonas_por_fuente({'nodos': n1, 'ramas': r1})['A0'] == ['A0']


def test_el_entorno_no_toca_el_grafo_de_entrada():
    """074:RF-1 — el mismo grafo sirve de nuevo: la red real no cambia por entrenar."""
    g, z = _red()
    antes = copy.deepcopy(g)
    e = EntornoObras(g, z, P)
    control_escalera(e)
    assert g == antes and e.costo > 0
    with pytest.raises(EntornoError):
        EntornoObras(g, {}, P)


def test_obras_solo_si_hay_problemas():
    """074:RF-2 — un alimentador en norma solo puede no hacer nada, aunque otro tenga problemas."""
    g, z = _red()
    e = EntornoObras(g, z, P)
    assert e.mascara('B').tolist() == [True] + [False] * len(e.acciones['B'])
    assert e.mascara('A').sum() > 1
    limpia = EntornoObras(*_red(cargado=False), P)
    assert limpia.mascara('A').sum() == 1
    r = control_escalera(limpia)
    assert r['costo'] == 0 and r['obras'] == [] and r['en_norma']


def test_la_escalera_pone_los_bancos_antes_que_la_terna():
    """074:RF-2 — mientras quepan bancos no se ofrece terna; agotados, sí."""
    e = EntornoObras(*_red(), P)
    tipos = [a.tipo for a in e.acciones['A']]
    assert 'banco' in tipos and 'terna' in tipos

    def permitidos():
        return {tipos[i - 1] for i in np.flatnonzero(e.mascara('A')) if i != NINGUNA}

    assert permitidos() == {'banco'}
    for _ in range(P.max_bancos):
        if e.estado.en_norma:
            break
        e.paso({'A': int(np.flatnonzero(e.mascara('A'))[1]), 'B': NINGUNA})
    assert not e.estado.en_norma, 'la red de prueba necesita más de sus bancos para que se vea la terna'
    assert permitidos() == {'terna'}
    with pytest.raises(EntornoError, match='máscara'):
        EntornoObras(*_red(), P).paso({'B': 1})


def test_sin_metrado_ni_costo_no_hay_terna():
    """074:RF-3 — sin largo o sin costo declarado no se supone: la terna no se ofrece."""
    g, z = _red(km=None)
    assert {a.tipo for a in candidatos_de(g, set(z['A']), P)} == {'banco'}
    g, z = _red()
    sin_costo = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0)
    assert {a.tipo for a in candidatos_de(g, set(z['A']), sin_costo)} == {'banco'}
    # 114:RF-98: la terna va por el camino entero hasta la barra peor (063:RF-32): siete tramos de 1 km.
    assert any(a.costo == 7 * 50.0 for a in candidatos_de(g, set(z['A']), P) if a.tipo == 'terna')


def test_las_penalidades_se_aprenden_y_la_recompensa_paga_el_costo():
    """074:RF-4 — el multiplicador sube al incumplir y baja al cumplir; la obra cuesta y violar cuesta más."""
    g, z = _red()
    violacion = evaluar_grafo(g, P)
    lag = Lagrange()
    antes = lag.multiplicadores['subtension']
    lag.actualizar(violacion)
    assert lag.multiplicadores['subtension'] > antes
    en_norma = evaluar_grafo(_red(cargado=False)[0], P)
    for _ in range(20000):                    # 074:RF-32: con tasa 0,01 baja 1e-4 por episodio que cumple
        lag.actualizar(en_norma)
    assert lag.multiplicadores['subtension'] == 0.0, 'nunca negativo'
    assert EntornoObras(g, z, P).paso({'A': NINGUNA, 'B': NINGUNA})[0] < 0, 'violar y no hacer nada se paga'
    assert EntornoObras(*_red(cargado=False), P).paso({'A': NINGUNA, 'B': NINGUNA})[0] == 0.0
    con_obra = EntornoObras(g, z, P, Lagrange(multiplicadores={}))
    assert con_obra.paso({'A': int(np.flatnonzero(con_obra.mascara('A'))[1]), 'B': NINGUNA})[0] == -1.0, 'sin penalidad, el costo'


def _red_con_arreglo():
    """Una red fuera de norma que unos módulos de banco en una barra dejan en norma (114:RF-100)."""
    n = {f'A{i}': {'kv': 10.0, 'p_mw': 0.35, 'q_mvar': 0.3} for i in range(1, 7)}
    n['A0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    r = [{'id': f'AL{i}', 'clase': 'ElmLne', 'desde': f'A{i}', 'hasta': f'A{i + 1}', 'r_ohm': 0.6, 'x_ohm': 0.5, 'inom_ka': 1.0,
          'cerrada': True} for i in range(6)]
    return {'nodos': n, 'ramas': r}, {'A': list(n)}, ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=5, max_bancos=5)


def test_rendirse_no_sale_mas_barato_que_arreglar():
    """074:RF-4 — la violación se cobra al final y pesa más que las obras, con los multiplicadores iniciales."""
    g, z, p = _red_con_arreglo()
    rendirse = EntornoObras(g, z, p).paso({'A': NINGUNA})[0]
    e = EntornoObras(g, z, p)
    assert not e.estado.en_norma
    total, fin = 0.0, False
    while not fin:
        r_paso, fin = e.paso({'A': int(np.flatnonzero(e.mascara('A'))[1])})
        total += r_paso
        if not fin:
            assert r_paso == -1.0, 'a medio camino solo se paga la obra'
    assert e.estado.en_norma and total > rendirse


def test_un_paso_sin_obras_termina_el_episodio():
    """074:RF-1 — sin gasto no hay nada más que esperar: un agente no se queda dando vueltas."""
    assert EntornoObras(*_red(), P).paso({'A': NINGUNA, 'B': NINGUNA})[1] is True


def test_los_agentes_cooperan_en_la_misma_red():
    """074:RF-1 — pasos simultáneos: los dos gastan en un mismo paso y la recompensa es común."""
    n1, r1 = _linea('A', 8, 0.4)
    n2, r2 = _linea('B', 8, 0.4)
    e = EntornoObras({'nodos': {**n1, **n2}, 'ramas': r1 + r2}, {'A': list(n1), 'B': list(n2)}, P)
    e.paso({'A': int(np.flatnonzero(e.mascara('A'))[1]), 'B': int(np.flatnonzero(e.mascara('B'))[1])})
    assert e.costo == 2 * P.costo_banco and len(e.obras()) == 2


def test_nsga2_y_escalera_sobre_las_mismas_obras():
    """074:RF-5 — los dos resuelven la misma red; NSGA-II no paga más que la óptima por fuerza bruta."""
    g, z, p = _red_con_arreglo()
    e = EntornoObras(g, z, p)
    assert not e.estado.en_norma, 'sin problemas, esta prueba se cumpliría con cero obras'
    nsga = control_nsga2(e, generaciones=25, poblacion=24)
    esc = control_escalera(EntornoObras(g, z, p))
    assert nsga['en_norma'] and esc['en_norma']
    # 114:RF-100: los módulos de un alimentador van en una sola barra, hasta ``max_bancos``.
    bancos = [a for a in e.acciones['A'] if a.tipo == 'banco']
    mejor = None
    for a, k in itertools.product(bancos, range(p.max_bancos + 1)):
        copia = copy.deepcopy(g)
        copia['nodos'][a.elemento]['q_mvar'] -= k * a.q_mvar
        if evaluar_grafo(copia, p).en_norma and (mejor is None or k * p.costo_banco < mejor):
            mejor = k * p.costo_banco
    assert mejor is not None and nsga['costo'] == mejor
    assert esc['costo'] >= mejor, 'la escalera nunca puede ganar a la óptima'


def test_el_entorno_plano_es_el_mismo_entorno():
    """074:RF-9 — una obra por paso, con la máscara del entorno, y las penalidades suben al terminar sin cumplir."""
    e = EntornoObras(*_red(), P)
    plano = EntornoPlano(e)
    obs = plano.reiniciar()
    assert obs.shape == (plano.tam_observacion,) and plano.n_acciones == 1 + sum(len(x) for x in e.acciones.values())
    m = plano.mascara()
    assert m[0] and m.sum() > 1 and not any(m[1 + i] for i, (a, _x) in enumerate(plano.todas) if a == 'B')
    elegida = int(np.flatnonzero(m)[1])
    obs2, r, fin = plano.paso(elegida)
    assert e.costo == P.costo_banco and r < 0 and not fin and obs2[4 + 2 * (elegida - 1)] == 1.0
    antes = e.lagrange.multiplicadores['subtension']
    _o, _r, fin = plano.paso(0)
    assert fin and e.lagrange.multiplicadores['subtension'] > antes
    assert plano.reiniciar()[4] == 0.0 and e.costo == 0.0


def test_comparar_deja_la_referencia():
    """074:RF-5 — el punto de partida y los dos controles, con sus evaluaciones."""
    g, z = _red()
    r = comparar_controles(g, z, P, medir_nsga2=lambda e: control_nsga2(e, generaciones=5, poblacion=10))
    assert r['inicio']['en_norma'] is False and r['acciones']['A'] > 0
    assert r['escalera']['control'] == 'escalera' and r['nsga2']['evaluaciones'] > 0


def _sistema(n_alim=3, carga=0.35):
    """Una SET con su barra, una fuente y un alimentador detrás de cada interruptor de cabecera."""
    nodos = {'SET': {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}, 'BARRA': {'kv': 10.0}}
    ramas = [{'id': 'TR', 'clase': 'ElmLne', 'desde': 'SET', 'hasta': 'BARRA', 'r_ohm': 0.01, 'x_ohm': 0.01, 'inom_ka': 10.0}]
    for a in range(n_alim):
        nodos[f'F{a}_0'] = {'kv': 10.0}
        ramas.append({'id': f'CB{a}', 'clase': 'ElmCoup', 'desde': 'BARRA', 'hasta': f'F{a}_0', 'r_ohm': 0.0, 'x_ohm': 0.0,
                      'inom_ka': 0.0})
        for i in range(1, 7):
            nodos[f'F{a}_{i}'] = {'kv': 10.0, 'p_mw': carga if a == 0 else 0.05, 'q_mvar': (carga if a == 0 else 0.05) * 0.85}
            ramas.append({'id': f'F{a}L{i}', 'clase': 'ElmLne', 'desde': f'F{a}_{i - 1}', 'hasta': f'F{a}_{i}', 'r_ohm': 0.6,
                          'x_ohm': 0.5, 'inom_ka': 1.0})
    return {'nodos': nodos, 'ramas': ramas}


def test_un_agente_por_alimentador_del_sistema():
    """074:RF-11 — cada cabecera es un alimentador; la barra de la SET no es de ninguno."""
    z = zonas_por_alimentador(_sistema())
    assert sorted(z) == ['CB0', 'CB1', 'CB2'] and z['CB0'] == sorted(f'F0_{i}' for i in range(7))
    assert not any('BARRA' in v or 'SET' in v for v in z.values())
    n, r = _linea('A', 3, 0.1)
    assert zonas_por_alimentador({'nodos': n, 'ramas': r}) == {'A0': ['A0', 'A1', 'A2']}, 'sin cabeceras, la fuente'


def test_nsga2_del_sistema_resuelve_cada_alimentador_y_mide_el_conjunto():
    """074:RF-12 — solo el alimentador con problemas lleva obras, y el sistema queda en norma medido junto."""
    g = _sistema()
    p = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=5, max_bancos=5)
    e = EntornoObras(g, zonas_por_alimentador(g), p)
    assert [a for a, x in e.por_zona.items() if not x.en_norma] == ['CB0']
    r = control_nsga2_sistema(e, generaciones=20, poblacion=20)
    assert r['en_norma'] and r['alimentadores_en_norma'] == 3 and r['alimentadores'] == 3
    assert r['obras'] and all(o.startswith('CB0:') for o in r['obras'])
    assert r['por_alimentador']['CB1'] == {'en_norma': True, 'obras': 0}
    sub = subred(g, set(zonas_por_alimentador(g)['CB0']))
    assert {'SET', 'BARRA'} <= set(sub['nodos']) and not any(n.startswith('F1') for n in sub['nodos'])


def test_el_plano_da_pasos_para_todo_el_sistema():
    """074:RF-11 — una obra por paso: el límite crece con los alimentadores."""
    g = _sistema()
    plano = EntornoPlano(EntornoObras(g, zonas_por_alimentador(g), P))
    assert plano.e.limite_pasos == P.max_pasos * 3


@pytest.mark.parametrize('aprendido, referencia, sigue, palabra', [
    ([{'en_norma': True, 'costo': 10}], [{'en_norma': True, 'costo': 10}], True, 'referencia'),
    ([{'en_norma': False, 'costo': 1}], [{'en_norma': True, 'costo': 10}], False, 'norma'),
    ([{'en_norma': True, 'costo': 11}], [{'en_norma': True, 'costo': 10}], False, 'cuesta'),
    ([], [], False, 'no vistos'),
    ([{'en_norma': True, 'costo': 1}], [], False, 'no vistos'),
    # Donde la referencia tampoco llega, la red no cuenta.
    ([{'en_norma': True, 'costo': 10}, {'en_norma': False, 'costo': 5}],
     [{'en_norma': True, 'costo': 10}, {'en_norma': False, 'costo': 5}], True, 'referencia'),
    ([{'en_norma': False, 'costo': 5}], [{'en_norma': False, 'costo': 5}], False, 'no deja en norma'),
])
def test_la_puerta_no_deja_seguir_sin_superar_al_control(aprendido, referencia, sigue, palabra):
    """074:RF-6 — 100 % en norma y costo no peor; barato y fuera de norma no pasa."""
    r = puerta_del_aprendizaje(aprendido, referencia)
    assert r['sigue'] is sigue and palabra in r['motivo']



def _con_sed(carga_mw: float) -> dict:
    """Un tramo de media y una SED de 100 kVA con ``carga_mw`` en su barra de baja: la forma de una captura real."""
    return {'nodos': {'F': {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}, 'M': {'kv': 10.0},
                      'BT': {'kv': 0.22, 'p_mw': carga_mw, 'q_mvar': carga_mw * 0.3}},
            'ramas': [{'id': 'L1', 'clase': 'ElmLne', 'desde': 'F', 'hasta': 'M', 'r_ohm': 0.05, 'x_ohm': 0.05,
                       'inom_ka': 0.3, 'km': 1.0, 'cerrada': True},
                      {'id': 'TR_SED', 'clase': 'ElmTr2', 'desde': 'M', 'hasta': 'BT', 'r_ohm': 1.0, 'x_ohm': 4.0,
                       'inom_ka': 0.0058, 'relacion': 10.0 / 0.22, 'u_desde_kv': 10.0, 'u_hasta_kv': 0.22,
                       'cerrada': True}]}


def test_074_rf18_la_sobrecarga_de_una_sed_no_es_violacion_del_entorno():
    """074:RF-18 — 30-11: en las seis redes de la puerta las sobrecargas sin obra posible eran de transformadores de SED
    (en la de entrenamiento, 644 y 630 %): ni NSGA-II ni la política podían llegar a la norma."""
    g = _con_sed(0.4)                       # unos 420 kVA en una SED de 100 kVA
    m = muestra(g)
    o = ModeloRadial().predecir(g)
    assert cargas_de_rama(m, np.asarray(o['v']), np.asarray(o['theta']))['TR_SED'] > 100, 'la SED de la prueba no se sobrecarga'
    e = evaluar_grafo(g, P)
    assert e.sobrecarga == 0 and e.en_norma, e
    # El tramo de media sí cuenta: con su capacidad rebajada, la misma red sale fuera de norma.
    g['ramas'][0]['inom_ka'] = 0.01
    assert evaluar_grafo(g, P).sobrecarga > 0


def test_074_rf19_las_ternas_empiezan_por_los_tramos_sobrecargados():
    """074:RF-19 — 30-11: ninguno de los tramos sobrecargados de las cinco redes no vistas era candidato; lo eran solo los
    de mayor resistencia."""
    nodos = {'A0': {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}}
    nodos.update({f'A{i}': {'kv': 10.0, 'p_mw': 0.3, 'q_mvar': 0.1} for i in range(1, 5)})
    ramas = [{'id': f'L{i}', 'clase': 'ElmLne', 'desde': f'A{i}', 'hasta': f'A{i + 1}', 'cerrada': True, 'km': 1.0,
              'r_ohm': 0.01 if i == 0 else 0.6, 'x_ohm': 0.01 if i == 0 else 0.3, 'inom_ka': 0.03 if i == 0 else 1.0}
             for i in range(4)]
    g = {'nodos': nodos, 'ramas': ramas}
    uno = ParametrosObras(0.9, 1.05, 100.0, 0.3, 10.0, costo_terna_km=50.0, candidatos=1)
    ternas = [a.elemento for a in candidatos_de(g, set(nodos), uno) if a.tipo == 'terna']
    assert ternas == ['L0'], ternas


def test_074_rf21_los_seccionadores_tras_un_tramo_no_abren_otro_alimentador():
    """074:RF-21 — 30-11: CA101_CHN102, de dos alimentadores, salía con 44: cada seccionador abría uno, las barras entre la
    fuente y el primero quedaban sin agente y NSGA-II optimizaba cada trozo con otra física."""
    n, r = _linea('A', 5, 0.1)
    r[2] = {**r[2], 'clase': 'ElmCoup', 'id': 'SECC', 'r_ohm': 0.0, 'x_ohm': 0.0, 'km': None}
    assert zonas_por_alimentador({'nodos': n, 'ramas': r}) == {'A0': ['A0', 'A1', 'A2', 'A3', 'A4']}
    # En la barra de la SET, sin tramo antes, el acoplador sí es la cabecera de su alimentador.
    z = zonas_por_alimentador(_sistema())
    assert sorted(z) == ['CB0', 'CB1', 'CB2']

def test_114_rf109_en_la_recalibracion_mappo_no_tiene_obras_que_elegir():
    """114:RF-109 — 'recalibracion_sin_cambios_fisicos' y 'bloque_sin_rehacer_obras': con el mismo alimentador fuera de
    norma, en una recalibración o en un bloque con obras ya hechas la máscara solo deja «no hacer nada»; desde cero, la
    escalera ofrece sus obras ('obras_solo_si_hay_problemas', 'escalera_en_orden')."""
    g, z = _red()
    desde_cero = EntornoObras(g, z, P)
    assert desde_cero.mascara('A').sum() > 1 and desde_cero.mascara('B').sum() == 1
    for modo in ('recalibracion', 'bloque_con_obras'):
        e = EntornoObras(g, z, P, modos={'A': modo})
        assert e.mascara('A').tolist() == [True] + [False] * len(e.acciones['A']), modo
        assert control_escalera(e)['obras'] == [], modo
    with pytest.raises(ValueError):
        EntornoObras(g, z, P, modos={'A': 'otro'})


def test_114_rf112_lo_que_puso_el_operador_no_se_ofrece():
    """114:RF-112 — 'obras_del_operador_vinculantes': una barra o un tramo marcado por el operador (o pedido) no entra
    en ninguna obra de MAPPO-GAT, y el motivo queda dicho."""
    g, z = _red()
    libre = EntornoObras(g, z, P)
    tocados = {x.elemento for x in libre.acciones['A']} | {r for x in libre.acciones['A'] for r in x.ramas}
    assert tocados
    uno = sorted(tocados)[0]
    e = EntornoObras(g, z, P, protegidos=[uno])
    assert all(uno != x.elemento and uno not in x.ramas for x in e.acciones['A'])
    assert 'obras_del_operador_vinculantes' in e.motivos['A']['operador']
    marcado = copy.deepcopy(g)
    if uno in marcado['nodos']:
        marcado['nodos'][uno]['operador'] = True
    else:
        next(r for r in marcado['ramas'] if r['id'] == uno)['operador'] = True
    assert uno in EntornoObras(marcado, z, P).protegidos

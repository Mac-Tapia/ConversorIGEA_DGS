"""Entorno de varios sistemas y empresas con el año del PIDE como paso (spec 114, T49, RF-115).

Redes sintéticas de ``masac_entorno.red_sintetica``: dos sistemas de dos empresas que se llaman igual por dentro (las
dos tienen ``S0``, ``S0T0F0``…), como dos empresas reales cuyas barras se numeran desde cero. Los tamaños esperados se
cuentan de cada red sola, nunca se fijan.
"""
from __future__ import annotations

import copy

import pytest

from convertersmartgrid.adaptadores.coordinacion_agentes import (
    ContextoDemanda,
    DemandaAlimentador,
)
from convertersmartgrid.adaptadores.digital_twin.contratos_fisicos import (
    CONTROLES_LDF,
    REPRESENTACION,
    validar_alcance_fisico,
)
from convertersmartgrid.adaptadores.madrl_anios import (
    AniosError,
    EntornoAnios,
    agentes_por_nivel,
    contexto_unido,
    escalera_por_anios,
    nombre_unido,
    unir_redes,
)
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import (
    ParametrosAgente,
    jerarquia,
    red_sintetica,
)

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)
ANIOS = [2026, 2027, 2028]


def _dos_empresas(carga_mw: float = 0.3):
    a = red_sintetica(3, sistemas=1, sets=2, alimentadores=2, barras=6, carga_mw=carga_mw)
    b = red_sintetica(4, sistemas=1, sets=1, alimentadores=2, barras=6, carga_mw=carga_mw)
    return {'empA': a, 'empB': b}


def _niveles(grafo, estructura=None):
    salida: dict[str, int] = {}
    for ag in jerarquia(grafo, estructura).values():
        salida[ag.nivel] = salida.get(ag.nivel, 0) + 1
    return salida


def _entorno(f2027: float, f2028: float, **opciones) -> tuple[EntornoAnios, object]:
    u = unir_redes(_dos_empresas())
    codigos = [c for por in u.codigos.values() for c in por.values()]
    factores = {c: {2027: f2027, 2028: f2028} for c in codigos}
    return EntornoAnios(u.grafo, P, ANIOS, factores=factores, estructura=u.estructura, **opciones), u


@pytest.mark.parametrize('semillas', [(1, 2), (5, 9), (11, 12)])
def test_114_rf115_unir_redes_sin_tamanos_fijos(semillas):
    """114:RF-115: la unión de dos empresas forma un agente por alimentador, uno por SET y uno por sistema de cada red,
    sin tamaños fijos (los sorteados por ``red_sintetica``), y no toca las redes de entrada."""
    redes = {f'emp{i}': red_sintetica(s) for i, s in enumerate(semillas)}
    antes = copy.deepcopy(redes)
    u = unir_redes(redes)
    assert redes == antes
    esperado: dict[str, int] = {}
    for g in redes.values():
        for nivel, n in _niveles(g).items():
            esperado[nivel] = esperado.get(nivel, 0) + n
    assert _niveles(u.grafo, u.estructura) == esperado
    # La jerarquía que se deduce de la red unida sola es la misma que la de su estructura: el prefijo no la cambia.
    assert _niveles(u.grafo) == esperado
    assert len(u.grafo['nodos']) == sum(len(g['nodos']) for g in redes.values())
    assert len(u.grafo['ramas']) == sum(len(g['ramas']) for g in redes.values())


def test_114_rf115_cada_alimentador_en_su_set_y_su_sistema():
    """114:RF-115: dos sistemas que se llaman igual en dos empresas siguen siendo dos, y cada alimentador queda en la
    SET y el sistema que su red sola le daba, con el prefijo de su red."""
    redes = _dos_empresas()
    u = unir_redes(redes)
    agentes = jerarquia(u.grafo, u.estructura)
    for prefijo, g in redes.items():
        for ag in jerarquia(g).values():
            unido = agentes[f'{ag.nivel}:{nombre_unido(prefijo, ag.codigo)}']
            assert unido.nodos == frozenset(nombre_unido(prefijo, n) for n in ag.nodos)
            if ag.superior:
                nivel, codigo = ag.superior.split(':', 1)
                assert unido.superior == f'{nivel}:{nombre_unido(prefijo, codigo)}'
    assert {d['red'] for d in u.estructura.values()} == set(redes)
    sistemas = [a for a in agentes.values() if a.nivel == 'sistema']
    assert len(sistemas) == len(redes)


def _con_contrato(g, **extra):
    """Una red sintética con el contrato físico de un grafo capturado (versión 4, ComLdf y alcance declarado)."""
    return {**g, 'version': 4, 'controles': {'comldf': dict.fromkeys(CONTROLES_LDF, 0)},
            'alcance_fisico': {'representacion': REPRESENTACION, 'no_representados': {}}, **extra}


def test_114_rf115_union_conserva_elementos_y_rechaza_lo_que_no_casa():
    """114:RF-115: bancos y fuentes llevan la barra de su red; lo que es de cada red va en ``por_red``; dos versiones
    distintas del grafo o un prefijo con separador no se unen."""
    a, b = _dos_empresas().values()
    a = {**a, 'version': 4, 'bancos': [{'id': 'B1', 'nodo': 'S0T0F0N3', 'q_mvar': 0.3}], 'origen': {'n': 1}}
    b = {**b, 'version': 4, 'origen': {'n': 2}}
    u = unir_redes({'empA': a, 'empB': b})
    assert u.grafo['version'] == 4
    assert u.grafo['bancos'] == [{'id': 'empA/B1', 'nodo': 'empA/S0T0F0N3', 'q_mvar': 0.3}]
    assert u.grafo['por_red'] == {'empA': {'origen': {'n': 1}}, 'empB': {'origen': {'n': 2}}}
    with pytest.raises(AniosError, match='version'):
        unir_redes({'empA': a, 'empB': {**b, 'version': 3}})
    with pytest.raises(AniosError, match='prefijo'):
        unir_redes({'emp:A': a})
    with pytest.raises(AniosError, match='ninguna red'):
        unir_redes({})


def test_114_rf115_union_conserva_el_alcance_fisico():
    """114:RF-115, 045:RF-4: la física vale para la red unida si vale para cada red; los equipos no representados y los
    bloqueos heredados de una red pasan a la raíz con su prefijo, nunca escondidos en ``por_red``."""
    a, b = (_con_contrato(g) for g in _dos_empresas().values())
    assert validar_alcance_fisico(a) == validar_alcance_fisico(b) == ()
    u = unir_redes({'empA': a, 'empB': b})
    assert validar_alcance_fisico(u.grafo) == ()
    con_tr3 = {**b, 'alcance_fisico': {'representacion': REPRESENTACION, 'no_representados': {'ElmTr3': ['T3']}}}
    u = unir_redes({'empA': a, 'empB': con_tr3})
    assert u.grafo['alcance_fisico']['no_representados'] == {'ElmTr3': ['empB/T3']}
    assert validar_alcance_fisico(u.grafo)
    bloqueada = {**b, 'bloqueos_heredados': ['flujo desequilibrado']}
    assert validar_alcance_fisico(unir_redes({'empA': a, 'empB': bloqueada}).grafo) == ('empB: flujo desequilibrado',)
    sin_alcance = {k: v for k, v in b.items() if k != 'alcance_fisico'}
    assert validar_alcance_fisico(unir_redes({'empA': a, 'empB': sin_alcance}).grafo)
    otra = {**b, 'alcance_fisico': {'representacion': 'trifasica'}}
    with pytest.raises(AniosError, match='representación'):
        unir_redes({'empA': a, 'empB': otra})


def test_114_rf115_cada_paso_es_un_anio():
    """114:RF-115: con un paso por año, el episodio tiene tantos pasos como años y cada ``info`` dice su año."""
    e, _u = _entorno(1.3, 1.35)
    obs, info = e.reset(seed=3)
    assert {i['anio'] for i in info.values()} == {2026}
    vistos = []
    while e.agents:
        acciones = {a: 1 if e.estructura[a].nivel == 'alimentador' and obs[a]['action_mask'][1] else 0 for a in e.agents}
        obs, _r, terminados, _t, info = e.step(acciones)
        vistos.append(next(iter(info.values()))['anio'])
    assert vistos == ANIOS
    assert all(terminados.values())
    assert [r['anio'] for r in next(iter(info.values()))['obras_por_anio']] == ANIOS


def test_114_rf115_obras_heredadas_con_su_anio_de_entrada():
    """114:RF-115: la demanda crece con el factor de cada año; las obras de 2027 siguen en 2028 con su año de entrada
    y no se repiten, y la info del final dice las obras de cada año."""
    e, u = _entorno(1.3, 1.35, pasos_por_anio=3)
    r = escalera_por_anios(e)
    por = {x['anio']: x for x in r['por_anio']}
    assert por[2026]['obras'] == []                       # el año base está en norma
    assert por[2027]['obras']                             # con un 30 % más, hacen falta obras
    assert por[2028]['obras'] == []                       # las de 2027 bastan con un 35 %: no se repiten
    assert all(x['en_norma'] for x in r['por_anio'])
    assert {o['anio_entrada'] for o in r['obras']} == {2027}
    assert r['costo_obras'] == pytest.approx(sum(o['costo'] for o in r['obras']))
    # En la red de 2028 están los bancos de 2027, como bancos de la red, y la demanda crecida.
    g2028 = e.grafo_del_anio(2)
    base = u.grafo['nodos']
    for o in r['obras']:
        assert o['tipo'] == 'banco'
        assert g2028['nodos'][o['elemento']]['banco_q_mvar'] > 0
    carga = next(n for n, d in base.items() if d.get('p_mw'))
    assert g2028['nodos'][carga]['p_mw'] == pytest.approx(base[carga]['p_mw'] * 1.35)
    fuente = next(n for n, d in base.items() if d.get('fuente'))
    assert g2028['nodos'][fuente] == base[fuente]


def test_114_rf115_tope_de_bancos_cuenta_los_heredados():
    """114:RF-115, RF-100: los módulos de banco de una barra suman los de todos los años, sin pasar ``max_bancos``."""
    e, _u = _entorno(1.3, 1.7, pasos_por_anio=3)
    r = escalera_por_anios(e)
    assert r['por_anio'][-1]['obras']                     # 2028 también necesitó obras
    por_barra: dict[str, int] = {}
    for o in r['obras']:
        if o['tipo'] == 'banco':
            por_barra[o['elemento']] = por_barra.get(o['elemento'], 0) + o['modulos']
    assert por_barra and max(por_barra.values()) <= OBRAS.max_bancos


def test_114_rf115_demanda_desde_el_contexto_de_la_proyeccion():
    """114:RF-115, RF-47: con la proyección (``ContextoDemanda``) la demanda del año es su factor, el alimentador la ve
    en su observación, y un año más allá de la proyección se dice en vez de repetir el último."""
    u = unir_redes(_dos_empresas())
    codigo = min(u.estructura)
    contexto = ContextoDemanda(2, {codigo: DemandaAlimentador((1.1, 1.2), (1.1, 1.2), (1.1, 1.2))})
    e = EntornoAnios(u.grafo, P, ANIOS, contexto=contexto, estructura=u.estructura)
    zona = e.estructura[f'alimentador:{codigo}'].nodos
    carga = next(n for n in sorted(zona) if u.grafo['nodos'][n].get('p_mw'))
    assert e.grafo_del_anio(2)['nodos'][carga]['p_mw'] == pytest.approx(u.grafo['nodos'][carga]['p_mw'] * 1.2)
    otro = next(n for n, d in u.grafo['nodos'].items() if d.get('p_mw') and n not in zona)
    assert e.grafo_del_anio(2)['nodos'][otro]['p_mw'] == pytest.approx(u.grafo['nodos'][otro]['p_mw'])
    assert e.dimensiones()['alimentador'][0] > EntornoAnios(u.grafo, P, ANIOS, factores={},
                                                            estructura=u.estructura).dimensiones()['alimentador'][0]
    with pytest.raises(AniosError, match='2029'):
        EntornoAnios(u.grafo, P, [2026, 2027, 2028, 2029], contexto=contexto, estructura=u.estructura)


def test_114_rf115_factor_que_falta_se_dice():
    """114:RF-115: un alimentador sin factor para su año no recibe uno inventado: su demanda se queda y la info lo
    dice."""
    u = unir_redes(_dos_empresas())
    codigos = sorted(u.estructura)
    e = EntornoAnios(u.grafo, P, ANIOS, factores={codigos[0]: {2027: 1.1, 2028: 1.2}}, estructura=u.estructura)
    _o, info = e.reset(seed=1)
    assert 'sin_factor' not in next(iter(info.values()))          # el año base no necesita factor
    _o, _r, _t, _tr, info = e.step(dict.fromkeys(e.agents, 0))
    assert next(iter(info.values()))['sin_factor'] == codigos[1:]   # lo dice al empezar 2027
    while e.agents:
        e.step(dict.fromkeys(e.agents, 0))
    assert [r['sin_factor'] for r in e.por_anio] == [[], codigos[1:], codigos[1:]]
    with pytest.raises(AniosError, match='uno de los dos'):
        EntornoAnios(u.grafo, P, ANIOS, estructura=u.estructura)
    with pytest.raises(AniosError, match='crecientes'):
        EntornoAnios(u.grafo, P, [2027, 2026], factores={}, estructura=u.estructura)


def test_114_rf115_determinista_y_sin_tocar_la_entrada():
    """114:RF-115: con la misma semilla, el mismo episodio; la red unida de entrada no cambia."""
    e1, u = _entorno(1.3, 1.7, pasos_por_anio=3)
    antes = copy.deepcopy(u.grafo)
    r1 = escalera_por_anios(e1, semilla=7)
    e2, _u = _entorno(1.3, 1.7, pasos_por_anio=3)
    assert escalera_por_anios(e2, semilla=7) == r1
    assert u.grafo == antes
    assert agentes_por_nivel(e1) == _niveles(u.grafo, u.estructura)


def test_114_rf115_contexto_de_cada_empresa_con_sus_codigos():
    """114:RF-115, RF-47: la proyección de cada empresa trae sus códigos originales; ``contexto_unido`` los lleva a la
    red unida, la demanda de 2028 crece en las dos redes y el alimentador sin pronóstico se dice en ``sin_factor``."""
    redes = _dos_empresas()
    u = unir_redes(redes)
    contextos = {}
    sin_proyeccion = max(u.codigos['empB'])            # a un alimentador de empB le falta la proyección
    for prefijo in redes:
        codigos = [c for c in sorted(u.codigos[prefijo]) if (prefijo, c) != ('empB', sin_proyeccion)]
        contextos[prefijo] = ContextoDemanda(2, {c: DemandaAlimentador((1.1, 1.2), (1.1, 1.2), (1.1, 1.2))
                                                 for c in codigos})
    falta = u.codigos['empB'][sin_proyeccion]
    e = EntornoAnios(u.grafo, P, ANIOS, contexto=contexto_unido(contextos, u), estructura=u.estructura)
    g2028 = e.grafo_del_anio(2)
    for prefijo in redes:
        for codigo in u.codigos[prefijo].values():
            zona = e.estructura[f'alimentador:{codigo}'].nodos
            carga = next(n for n in sorted(zona) if u.grafo['nodos'][n].get('p_mw'))
            factor = 1.0 if codigo == falta else 1.2
            assert g2028['nodos'][carga]['p_mw'] == pytest.approx(u.grafo['nodos'][carga]['p_mw'] * factor)
    _o, info = e.reset(seed=1)
    assert 'sin_factor' not in next(iter(info.values()))
    while e.agents:
        e.step(dict.fromkeys(e.agents, 0))
    assert [r['sin_factor'] for r in e.por_anio] == [[], [falta], [falta]]
    with pytest.raises(AniosError, match='mismo periodo'):
        contexto_unido({'empA': contextos['empA'], 'empB': ContextoDemanda(3, {})}, u)
    with pytest.raises(AniosError, match='sin su red'):
        contexto_unido({'empC': contextos['empA']}, u)


def _sobrecargada(f2027: float, f2028: float, **opciones):
    """Dos empresas con tramos de poca capacidad: la sobrecarga solo la corrige la terna (sin conductores, no hay
    sección)."""
    redes = {}
    for prefijo, g in _dos_empresas().items():
        g = copy.deepcopy(g)
        for r in g['ramas']:
            if r.get('inom_ka'):
                r['inom_ka'] = 0.03
        redes[prefijo] = g
    u = unir_redes(redes)
    codigos = [c for por in u.codigos.values() for c in por.values()]
    factores = {c: {2027: f2027, 2028: f2028} for c in codigos}
    return EntornoAnios(u.grafo, P, ANIOS, factores=factores, estructura=u.estructura, **opciones), u


def test_114_rf115_terna_heredada_no_se_repite():
    """114:RF-115: con una sobrecarga que sigue en los años siguientes, la terna de un año no se vuelve a ofrecer ni a
    aplicar sobre sus ramas: cada rama lleva un solo circuito más (r/2, no r/4) y su costo se cobra una vez."""
    e, u = _sobrecargada(1.3, 1.7, pasos_por_anio=3)
    r = escalera_por_anios(e)
    ternas = [o for o in r['obras'] if o['tipo'] == 'terna']
    assert ternas                                                      # la sobrecarga pide terna
    # Por rama, en qué años entró una terna. Dentro de un mismo año ``EntornoAgente`` puede poner ternas de caminos
    # anidados (eso es del entorno de obras, no de los años); entre años, la rama con terna no recibe otra.
    anios_de: dict[str, list[int]] = {}
    por_rama: dict[str, int] = {}
    for h in e.heredadas:
        if h.accion.tipo == 'terna':
            for rama in h.accion.ramas:
                anios_de.setdefault(rama, []).append(h.anio_entrada)
                por_rama[rama] = por_rama.get(rama, 0) + 1
    assert anios_de and all(len(set(a)) == 1 for a in anios_de.values())
    assert not r['por_anio'][-1]['en_norma']                           # la sobrecarga sigue en 2028
    assert not [o for x in r['por_anio'][1:] for o in x['obras'] if o['tipo'] == 'terna']
    base = {x['id']: x for x in u.grafo['ramas']}
    for rama in e.grafo_del_anio(2)['ramas']:
        if rama['id'] in por_rama:
            assert rama['r_ohm'] == pytest.approx(base[rama['id']]['r_ohm'] / (1 + por_rama[rama['id']]))
    # En el año siguiente, el hueco de la terna heredada está hecho y su máscara no la ofrece.
    e.reset(seed=1)
    while e.anio == ANIOS[0] and e.agents:
        e.step({a: 1 if e.estructura[a].nivel == 'alimentador' and e.mascara(a)[1] else 0 for a in e.agents})
    assert e.anio == ANIOS[1]
    for a in e.agents:
        for i, x in enumerate(e.entorno.huecos[a]):
            if x is not None and x.tipo == 'terna' and set(x.ramas) & set(por_rama):
                assert i in e.entorno.hechas[a] and not e.mascara(a)[i]


def test_114_rf115_lagrange_aprende_de_un_anio_al_siguiente():
    """114:RF-115, 074:RF-4, RF-27: los multiplicadores de Lagrange son los del episodio por años: lo que sube al cerrar
    un año que incumple sigue en el siguiente y en el próximo episodio, y se actualizan también cuando el año cierra
    por sus pasos."""
    e, _u = _sobrecargada(1.3, 1.7, pasos_por_anio=3)
    e.reset(seed=1)
    while e.anio == ANIOS[0] and e.agents:
        e.step({a: 1 if e.estructura[a].nivel == 'alimentador' and e.mascara(a)[1] else 0 for a in e.agents})
    assert e.entorno.lagrange is e.lagrange
    assert e.lagrange.multiplicadores['sobrecarga'] > 1.0            # 2026 cerró con sobrecarga
    while e.agents:
        e.step(dict.fromkeys(e.agents, 0))
    tras_episodio = dict(e.lagrange.multiplicadores)
    e.reset(seed=2)
    assert e.entorno.lagrange.multiplicadores == tras_episodio
    # Con un paso por año, cada año cierra una vez y actualiza una vez: lo haga el entorno de obras o el cierre por pasos.
    e1, _u = _sobrecargada(1.3, 1.7, pasos_por_anio=1)
    llamadas = []
    original = e1.lagrange.actualizar
    e1.lagrange.actualizar = lambda ev: (llamadas.append(1), original(ev))[1]
    escalera_por_anios(e1)
    assert len(llamadas) == len(ANIOS)


def _comprobar_contrato(e: EntornoAnios, elegir) -> int:
    """El contrato de ``ParallelEnv``: los cinco diccionarios cubren los mismos agentes; el que sale de ``agents`` sale
    con su terminación y el que entra trae su observación. Devuelve cuántos salieron antes del final."""
    obs, _info = e.reset(seed=4)
    assert set(obs) == set(e.agents)
    salieron = 0
    while e.agents:
        antes = set(e.agents)
        obs, rec, term, trunc, info = e.step({a: elegir(e, a) for a in e.agents})
        assert set(obs) == set(rec) == set(term) == set(trunc) == set(info)
        assert antes <= set(rec)
        hechos = {a for a in rec if term[a] or trunc[a]}
        assert set(e.agents) == (antes - hechos) | (set(rec) - antes)
        assert set(e.agents) <= set(obs)
        if e.agents:
            salieron += len(hechos)
    return salieron


def test_114_rf115_agente_que_sale_sale_con_su_terminacion(monkeypatch):
    """114:RF-115: si el entorno del año nuevo ya no tiene a una SET (una maniobra heredada la dejó sin acciones,
    114:RF-36), sale con ``terminated`` y su última observación; los cinco diccionarios cubren a los mismos agentes."""
    def escalera(e, a):
        return 1 if e.estructura[a].nivel == 'alimentador' and e.mascara(a)[1] else 0

    for semilla in (1, 5, 9):
        u = unir_redes({'empA': red_sintetica(semilla), 'empB': red_sintetica(semilla + 1)})
        codigos = [c for por in u.codigos.values() for c in por.values()]
        e = EntornoAnios(u.grafo, P, ANIOS, factores={c: {2027: 1.3, 2028: 1.7} for c in codigos},
                         estructura=u.estructura)
        _comprobar_contrato(e, escalera)
    # Forzado: desde 2027 una SET deja de tener acciones.
    e, _u = _entorno(1.3, 1.35)
    sets = sorted(a for a in e.estructura if e.estructura[a].nivel == 'set')
    assert sets
    original = e._entorno_del_anio

    def sin_la_set(i):
        entorno = original(i)
        if i:
            entorno.possible_agents = [a for a in entorno.possible_agents if a != sets[0]]
        return entorno

    monkeypatch.setattr(e, '_entorno_del_anio', sin_la_set)
    assert sets[0] in e.reset(seed=4)[0]
    assert _comprobar_contrato(e, escalera) >= 1


# ------------------------------------------------------------------ la red real (CSG_RED_SISTEMA)
def test_114_rf115_la_red_real_junto_a_otra_empresa_juega_por_anios():
    """114:RF-115 (T49) — el grafo del gemelo de un sistema real (``CSG_RED_SISTEMA``) unido a la red de otra empresa
    forma sus agentes y coordinadores sin tamaños fijos (los que da cada red sola), y cada paso del episodio es un año."""
    import json
    import os
    from pathlib import Path

    from convertersmartgrid.adaptadores.masac_entorno import parametros_de

    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA: la carpeta con grafo.json y parametros.json de un sistema real')
    real = json.loads((Path(carpeta) / 'grafo.json').read_text(encoding='utf-8'))
    p = parametros_de(json.loads((Path(carpeta) / 'parametros.json').read_text(encoding='utf-8')))
    redes = {'real': real, 'otra': red_sintetica(7, sistemas=1)}
    u = unir_redes(redes)
    esperado: dict[str, int] = {}
    for g in redes.values():
        for nivel, n in _niveles(g).items():
            esperado[nivel] = esperado.get(nivel, 0) + n
    assert _niveles(u.grafo, u.estructura) == esperado
    assert esperado.get('sistema', 0) >= 2 and esperado.get('alimentador', 0) > esperado.get('set', 0) >= 2
    codigos = [c for por in u.codigos.values() for c in por.values()]
    e = EntornoAnios(u.grafo, p, ANIOS, factores={c: {2027: 1.02, 2028: 1.04} for c in codigos},
                     estructura=u.estructura)
    _obs, info = e.reset(seed=2)
    assert {i['anio'] for i in info.values()} == {ANIOS[0]}
    vistos = []
    while e.agents:
        _obs, _r, _term, _trunc, info = e.step({a: 0 for a in e.agents})
        vistos.append(next(iter(info.values()))['anio'])
    assert vistos == ANIOS

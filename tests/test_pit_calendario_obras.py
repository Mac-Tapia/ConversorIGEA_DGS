"""Spec 107, RF-306 — el calendario de obras del PIT se decide de una vez y se comprueba. Obras, costos y redes sintéticos."""
from __future__ import annotations

import itertools
import random
from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores.pit import calendario_obras as co
from convertersmartgrid.adaptadores.pit.por_anio import Obra
from convertersmartgrid.aplicacion.modulos_estandar import ModuloDeObra

ANIOS = [2030, 2031, 2032]
CATALOGO = SimpleNamespace(variantes={})
BAJA = {'elemento': 'B', 'magnitud': 'tension_pu', 'valor': 0.93, 'limite': 0.95}
ALTA = {'elemento': 'B', 'magnitud': 'tension_pu', 'valor': 1.06, 'limite': 1.05}


def _alta(eid, usd=0.0, tipo='linea', **extra):
    return {'accion': 'alta', 'elemento': {'id': eid, 'tipo': tipo, 'desde': 'A', 'hasta': 'B'}, 'usd': usd, **extra}


def _nueva(anio):
    return Obra(f'plan ({anio})', anio, [])


def _plan(obras):
    return {o.anio_entrada: sorted(c['elemento']['id'] for c in o.cambios) for o in obras}


def _hay(obras, anio):
    return {c['elemento']['id']: c['elemento'] for o in obras if o.anio_entrada <= anio for c in o.cambios}


def _costo(obras):
    return sum(c['usd'] / 1.12 ** (o.anio_entrada - ANIOS[0]) for o in obras for c in o.cambios)


def _buscar(obras, fallos, perdidas=lambda _a, _hay: 0.0, sobrantes=(), siguen=lambda _a: (), catalogo=CATALOGO, costo=_costo):
    """``fallos(año, equipos)``: los problemas de la red de ese año; ``perdidas``, sus MW, a 1 USD el MW."""
    con_n1 = []

    def flujo(otras, a):
        return perdidas(a, _hay(otras, a)), fallos(a, _hay(otras, a))

    def problemas(otras, a):
        con_n1.append((a, set(_hay(otras, a))))
        return flujo(otras, a)

    def valor(otras):
        return costo(otras) + sum(perdidas(a, _hay(otras, a)) for a in ANIOS)
    q = co.Consultas(costo, valor, lambda casos: [flujo(o, a) for o, a in casos], problemas, dict.fromkeys(ANIOS, 1.0), siguen)
    r, avisos = co.mejor_calendario(obras, ANIOS, catalogo, _nueva, q, sobrantes)
    return r, avisos, con_n1, valor


def test_107_rf306_cambios_que_solo_ahorran_juntos():
    """107:RF-306 — adelantar L encarece y quitar Q sola saca un año de norma; juntos ahorran. La celda va con su equipo, la
    maniobra se queda en su año y el plan de partida no se toca."""
    obras = [Obra('a', 2030, [_alta('T', 500), {'accion': 'maniobra', 'elemento': {'id': 'E', 'tipo': 'linea'}, 'usd': 0}]),
             Obra('b', 2031, [_alta('Q', 400, 'compensacion')]),
             Obra('c', 2032, [_alta('L', 700), _alta('L/celda', 10, 'celda', obra='L')])]
    antes = _plan(obras)
    r, avisos, _n, _v = _buscar(obras, lambda a, hay: [] if 'T' in hay and (a < 2031 or 'L' in hay or (a < 2032 and 'Q' in hay))
                                else [BAJA])
    assert _plan(r) == {2030: ['E', 'T'], 2031: ['L', 'L/celda']} and _plan(obras) == antes
    assert len(avisos) == 1 and 'L en 2031 y no en 2032' in avisos[0] and 'sin Q (2031)' in avisos[0]


@pytest.mark.parametrize('semilla', range(25))
def test_107_rf306_es_el_mas_barato_de_todos(semilla):
    """107:RF-306 — con redes sorteadas en que un equipo más nunca estorba y las pérdidas se suman, el calendario es el mejor de
    todos los posibles, probados uno a uno."""
    azar = random.Random(semilla)
    ids = [f'E{i}' for i in range(5)]
    usd = {i: azar.uniform(100, 1000) for i in ids}
    ahorro = {(a, i): azar.uniform(0, 200) for a in ANIOS for i in ids}
    # Cada año, varias necesidades; cada una la cubre cualquiera de los suyos.
    pide = {a: [set(azar.sample(ids, azar.randint(1, 3))) for _ in range(azar.randint(1, 3))] for a in ANIOS}
    fallos = lambda a, hay: [] if all(n & set(hay) for n in pide[a]) else [BAJA]  # noqa: E731
    perdidas = lambda a, hay: 1000 - sum(ahorro[a, i] for i in hay)  # noqa: E731
    obras = [Obra('todo', 2030, [_alta(i, usd[i]) for i in ids[:4]])]
    if any(fallos(a, _hay(obras, a)) for a in ANIOS):
        obras = [Obra('todo', 2030, [_alta(i, usd[i]) for i in ids])]
    puestos = {c['elemento']['id'] for c in obras[0].cambios}
    r, _avisos, con_n1, valor = _buscar(obras, fallos, perdidas, [_alta(i, usd[i]) for i in ids if i not in puestos])
    assert not any(fallos(a, _hay(r, a)) for a in ANIOS)

    def todas():
        for entra in itertools.product([*ANIOS, None], repeat=len(ids)):
            otras = [Obra(str(a), a, [_alta(i, usd[i]) for i, x in zip(ids, entra) if x == a]) for a in ANIOS]
            if not any(fallos(a, _hay(otras, a)) for a in ANIOS):
                yield valor(otras)
    optimo = min(todas())
    assert optimo - 1e-6 <= valor(r) <= optimo * (1 + co.GANANCIA_MINIMA) + 1.0
    assert len(con_n1) < 4 ** len(ids) / 4


def test_107_rf306_el_tamano_y_el_equipo_que_sobro():
    """107:RF-306 — el transformador mayor cuesta más y ahorra el banco; el que la escalera retiró entra si sale a cuenta."""
    t = _alta('T', 300, 'trafo2') | {'elemento': {'id': 'T', 'tipo': 'trafo2', 'hv': 'A', 'lv': 'B', 'sn_mva': 15.0,
                                                  'vn_hv_kv': 60.0, 'vn_lv_kv': 10.0}}
    catalogo = SimpleNamespace(tablas={}, variantes={'transformador': tuple(
        ModuloDeObra('transformador', f'TP-{s}', 'transmision', sn_mva=float(s), kv=60.0) for s in (15, 20, 30))})
    precio = lambda c: 20.0 * c['elemento']['sn_mva'] if c['elemento']['id'] == 'T' else c['usd']  # noqa: E731
    costo = lambda obras: sum(precio(c) / 1.12 ** (o.anio_entrada - 2030) for o in obras for c in o.cambios)  # noqa: E731
    fallos = lambda a, hay: [] if 'T' in hay and (hay['T']['sn_mva'] >= 20 or 'Q' in hay) else [BAJA]  # noqa: E731
    r, avisos, _n, _v = _buscar([Obra('a', 2030, [t, _alta('Q', 400, 'compensacion')])], fallos, catalogo=catalogo, costo=costo)
    assert _plan(r) == {2030: ['T']} and r[0].cambios[0]['elemento']['sn_mva'] == 20.0 and 'T de 20 MVA en 2030' in avisos[0]
    r, avisos, _n, _v = _buscar([Obra('a', 2030, [_alta('L', 900)])], lambda a, hay: [] if hay else [BAJA],
                                sobrantes=[_alta('M', 500), _alta('M/celda', 10, 'celda', obra='M')])
    assert _plan(r) == {2030: ['M', 'M/celda']} and 'M en 2030 (no estaba en el plan)' in avisos[0]


def test_107_rf306_manda_el_valor_presente_real():
    """107:RF-306 — si las pérdidas de quitar los dos no son la suma de las de quitar cada uno, el plan estimado no se toma; y un
    plan sin nada que ganar no pide flujos con N-1 fuera de los suyos."""
    obras = lambda: [Obra('a', 2030, [_alta('L', 100), _alta('M', 100)])]  # noqa: E731
    r, avisos, _n, _v = _buscar(obras(), lambda _a, _h: [], lambda _a, hay: {2: 0, 1: 1, 0: 900}[len(hay)])
    assert len(_hay(r, 2032)) == 1 and avisos
    r, avisos, con_n1, _v = _buscar(obras(), lambda _a, hay: [] if len(hay) == 2 else [BAJA])
    assert _plan(r) == {2030: ['L', 'M']} and avisos == [] and all(len(hay) == 2 for _a, hay in con_n1)


def test_107_rf306_una_tension_alta_no_descarta_los_conjuntos_menores():
    """107:RF-306 — con los dos bancos el año pasa del límite alto y con uno cumple: el que falla por tensión alta se descarta
    solo; y lo que falta un año también falta en los siguientes con la misma red."""
    fallos = lambda a, hay: [ALTA] if {'P', 'Q', 'L'} <= set(hay) else [] if 'P' in hay else [BAJA]  # noqa: E731
    obras = [Obra('a', 2030, [_alta('P', 300, 'compensacion'), _alta('Q', 200, 'compensacion')])]
    r, _a, _n, _v = _buscar(obras, fallos, sobrantes=[_alta('L', 900)], siguen=lambda a: [x for x in ANIOS if x > a])
    assert _plan(r) == {2030: ['P']}


def test_107_rf306_la_tension_alta_se_descarta_por_sus_bancos():
    """107:RF-306 — P y Q juntos pasan del límite alto con cualquier otra cosa puesta: se aprende una vez, no por cada conjunto
    que los lleva; y no se confunde con lo que falta, así que los menores que cumplen se encuentran."""
    ids = [f'E{i}' for i in range(6)]
    fallos = lambda _a, hay: ([ALTA] if {'P', 'Q'} <= set(hay) else [] if ('P' in hay or 'Q' in hay)  # noqa: E731
                              and len(hay) >= 3 else [BAJA])
    obras = [Obra('a', 2030, [_alta('P', 300, 'compensacion'), *(_alta(i, 200 + n) for n, i in enumerate(ids))])]
    r, _a, con_n1, _v = _buscar(obras, fallos, sobrantes=[_alta('Q', 10, 'compensacion')],
                                siguen=lambda a: [x for x in ANIOS if x > a])
    assert _plan(r) == {2030: ['E0', 'E1', 'Q']}
    assert sum({'P', 'Q'} <= hay for _a, hay in con_n1) <= 6


def test_107_rf306_lo_que_no_se_puede_mover_se_queda():
    """107:RF-306 — un equipo no entra antes que la barra de su SET nueva, el que lleva una maniobra en el plan se queda, y un
    plan sin valorar o sin compras vuelve como estaba."""
    barra = {'accion': 'alta', 'obra': 'SET', 'usd': 0, 'elemento': {'id': 'B', 'tipo': 'barra'}}
    toma = {'accion': 'maniobra', 'elemento': {'id': 'T', 'tipo': 'trafo2'}, 'usd': 0}
    obras = [Obra('s', 2031, [barra]), Obra('b', 2032, [_alta('L', 100), _alta('T', 100, 'trafo2'), toma])]
    r, _a, _n, _v = _buscar(obras, lambda _a, _h: [], lambda _a, hay: 0 if 'L' in hay else 900)
    assert _plan(r) == {2031: ['B', 'L'], 2032: ['T', 'T']}
    assert _buscar([Obra('s', 2031, [barra])], lambda _a, _h: [])[1] == []
    q = co.Consultas(_costo, lambda _o: None, lambda _c: [], lambda _o, _a: (0.0, []), {})
    assert co.mejor_calendario(obras, ANIOS, CATALOGO, _nueva, q)[1] == []


def test_107_rf306_con_mucho_que_probar_se_queda_con_lo_comprobado(monkeypatch):
    """107:RF-306 — al llegar al tope de comprobaciones lo dice, y entrega un plan que cumple; si los conjuntos no caben en
    memoria, sobra primero lo que la escalera no compró."""
    monkeypatch.setattr(co, 'MAX_COMPROBACIONES', 4)
    fallos = lambda _a, hay: [] if len(hay) >= 3 else [BAJA]  # noqa: E731
    obras = [Obra('a', 2030, [_alta(f'E{i}', 100 + i) for i in range(6)])]
    r, avisos, _n, _v = _buscar(obras, fallos)
    assert not any(fallos(a, _hay(r, a)) for a in ANIOS) and any('paró en 4 comprobaciones' in a for a in avisos)
    monkeypatch.setattr(co, 'MAX_ESTADOS', 64)
    assert [e.eid for e in co._equipos(obras, ANIOS, CATALOGO, [_alta('X', 1)])] == [f'E{i}' for i in range(6)]
    monkeypatch.setattr(co, 'MAX_ESTADOS', 32)
    assert co._equipos(obras, ANIOS, CATALOGO, []) == []

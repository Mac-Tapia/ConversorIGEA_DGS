"""Spec 107, RF-296 a RF-298 — los planes completos del PIT: cada estrategia recorre todos los años con sus obras
heredadas, se valora entera (inversión, COyM y pérdidas) y se elige por valor presente. Redes y costos sintéticos."""
from __future__ import annotations

import json

import pytest

from datos_norma import DECLARACION, tablas
from datos_pit import perfil_a
from test_pit_por_anio import LIMITES, _anios, _caso, _registro

from convertersmartgrid.adaptadores.pit import armado, escalera, planes, por_anio
from convertersmartgrid.adaptadores.pit.por_anio import EstudioPorAnios, Obra
from convertersmartgrid.aplicacion.modulos_estandar import catalogo_de_obras


def _estudio(obras=(), no_cumplen=(), perdidas=(2.0, 3.0), sin=2.0, anios=(2031, 2033)):
    e = EstudioPorAnios('8', 'abierto', obras=list(obras), no_cumplen=list(no_cumplen))
    e.anios = [{'anio': a, 'casos': {'sin': {'perdidas_mw': sin}, 'cargas': {}, 'con': {
        'perdidas_mw': p, 'problemas': [{'elemento': 'x'}] if a in no_cumplen else []}}} for a, p in zip(anios, perdidas)]
    return e


def _obra(nombre, anio, k=1):
    return Obra(nombre, anio, [{'accion': 'alta', 'k': k, 'elemento': {'id': nombre}}])


@pytest.fixture
def _valor(monkeypatch):
    """Un registro con tasa 10 %, COyM 5 % y las obras a 100 USD."""
    reglas = {'pit.tasa_actualizacion': 0.10, 'pit.coym_pct': 5, planes.norma.FACTOR_PERDIDAS: {'lineal': 0, 'cuadratico': 1}}
    monkeypatch.setattr(planes, 'regla_vigente', lambda _r, c, _f: {'valor': reglas[c]} if c in reglas else None)
    monkeypatch.setattr(planes.norma, 'anios_del_horizonte', lambda _r, a, _f: list(range(a[0], a[0] + 10)))
    monkeypatch.setattr(planes.norma, 'factor_de_perdidas', lambda fc, _c: fc)
    monkeypatch.setattr(planes, 'aplicar', lambda red, _c: red)
    monkeypatch.setattr(planes, 'inversion_de_cambios', lambda c, _t: ({'USD': 100.0 * len(c)}, {}, []))

    def coym(res, cambios, _red, _reg, anios, _u, _a):
        res.coym_por_anio = {a: {'USD': 5.0 * len(cambios)} for a in anios[1:]}
        return [], []
    monkeypatch.setattr(planes, 'coym_de_cambios', coym)
    return lambda e, v=None: planes.valorar_plan(e, None, {a: {'b': (10.0, 0.0)} for a in range(2031, 2041)}, None, {},
                                                 valoracion=v)


def test_107_rf297_cada_obra_cuenta_desde_su_anio(_valor):
    """107:RF-297 — la obra del tercer año se actualiza dos años y no paga COyM antes; sin precios, las pérdidas no entran
    y se dice."""
    r = _valor(_estudio([_obra('a', 2031), _obra('b', 2033)]))
    assert r['inversion'] == pytest.approx(100 + 100 / 1.1 ** 2)
    assert r['coym'] == pytest.approx(5 / 1.1 + 5 / 1.1 ** 2)
    assert r['valor_presente'] == pytest.approx(r['inversion'] + r['coym']) and r['moneda'] == 'USD'
    assert r['perdidas'] is None and any('sin sus pérdidas' in a for a in r['avisos'])


def test_107_rf297_las_perdidas_son_las_de_la_red_de_cada_anio(_valor):
    """107:RF-297 — la diferencia con el primer año sin obras, en potencia y energía, con el año intermedio en línea recta y
    los precios en la moneda de la inversión."""
    v = {'precios_barra': {'moneda': 'PEN', 'potencia_kw_mes': 4.0, 'energia_kwh': 0.4,
                           'tipo_cambio': {'moneda': 'USD', 'valor': 4.0}}, 'factor_carga': 0.5}
    r = _valor(_estudio([_obra('a', 2031)]), v)
    assert r['perdidas_mw'] == {2031: 2.0, 2032: 2.5, 2033: 3.0}
    horas = planes.norma.horas_del_anio
    e0 = 2.0 * 0.5 * horas(2031)
    esperado = sum(((x - 2.0) * 12000 * 1.0 + (x * 0.5 * horas(a) - e0) * 1000 * 0.1) / 1.1 ** (a - 2031)
                   for a, x in ((2031, 2.0), (2032, 2.5), (2033, 3.0)))
    assert r['perdidas'] == pytest.approx(esperado) and esperado > 0


def test_107_rf297_un_anio_sin_solucion_no_se_valora(_valor):
    """107:RF-297 — un plan con un año sin flujo no tiene valor presente y nombra el año."""
    r = _valor(_estudio([_obra('a', 2031)], perdidas=(2.0, None)))
    assert r['valor_presente'] is None and any('2033' in m for m in r['motivos'])


def test_107_rf298_se_elige_por_valor_presente_entre_los_que_cumplen():
    """107:RF-298 — el barato que no cumple no gana; si ninguno cumple, el que menos deja fuera, dicho como tal."""
    p = lambda vp, fuera=(), n=0: {'valor': {'valor_presente': vp}, 'no_cumplen': list(fuera), 'elementos_fuera': n}  # noqa: E731
    assert planes.elegir_plan([p(1, (2031,), 1), p(9), p(5)])[0] == 2
    k, motivo = planes.elegir_plan([p(1, (2031, 2032), 1), p(9, (2032,), 3), p(8, (2032,), 4)])
    assert k == 1 and 'ningún plan cumple' in motivo
    assert planes.elegir_plan([p(None, (2031,), 1), p(None, (), 0)]) == (1, 'ningún plan se pudo valorar entero')


def test_107_rf296_cada_estrategia_es_un_plan_y_los_iguales_cuentan_una_vez():
    """107:RF-296 — se estudian las tres estrategias, las que dan las mismas obras son un plan y se dice cuántos hay; una
    cancelación no elige."""
    obras = {'compensacion': [_obra('a', 2031)], 'terna': [_obra('a', 2031)], 'set_nueva': [_obra('s', 2031, 2)]}
    vistos = []
    e = planes.estudiar_planes(lambda s, _a: vistos.append(s) or _estudio(obras[s]),
                               lambda x: {'valor_presente': 1.0 if x.obras[0].nombre == 's' else 2.0})
    assert vistos == list(escalera.CONJUNTOS) and [p['elegido'] for p in e.planes] == [False, True]
    assert e.obras[0].nombre == 's' and any('solo hay 2 planes' in a for a in e.avisos)
    cortado = _estudio([_obra('a', 2031)])
    cortado.cancelado = True
    c = planes.estudiar_planes(lambda _s, _a: cortado, lambda _x: pytest.fail('no se valora'))
    assert c.cancelado and not any('plan elegido' in a for a in c.avisos)


def test_107_rf307_dos_estrategias_que_acaban_igual_siguen_siendo_dos_alternativas():
    """107:RF-307 — la mejora lleva las líneas a las obras de los bancos, en otro orden: se compara el plan propio de las
    líneas, y se dice; sin plan propio distinto cuenta una vez."""
    a, b, propio = _obra('a', 2031), _obra('b', 2031), _obra('l', 2031)
    junta = Obra('ab', 2031, [*b.cambios, *a.cambios])

    def estudiar(s, _a):
        e = _estudio({'compensacion': [a, b], 'terna': [junta], 'set_nueva': [_obra('s', 2031)]}[s])
        e.sin_mejorar = _estudio([propio]) if s == 'terna' and con_propio else None
        return e
    vp = lambda x: {'valor_presente': 1.0 if x.obras[0].nombre in ('a', 'ab') else 2.0}  # noqa: E731
    con_propio = True
    e = planes.estudiar_planes(estudiar, vp)
    assert [p['cambios'][0]['elemento']['id'] for p in e.planes] == ['a', 'l', 's'] and e.planes[0]['elegido']
    assert any('sin mejorar' in x for x in e.planes[1]['avisos']) and e.sin_mejorar is None
    con_propio = False
    assert len(planes.estudiar_planes(estudiar, vp).planes) == 2


def test_107_rf296_el_expediente_compara_planes_y_la_obra_no_responde_por_los_anios_siguientes(tmp_path):
    """107:RF-296 — con el motor real: la obra del año 2 entra aunque el año 3 necesite otra más, y el plan elegido queda en
    el fichero del estudio con los comparados."""
    x = _caso(perfil_a, 11, {1: 0.5, 2: 1.2, 3: 2.4})
    a1, a2, a3 = _anios(x, 3)
    avances = []
    r = armado.estudio_por_anios_del_expediente(
        tmp_path, x['area'], x['red'], x['filas'], [a1, a2, a3], LIMITES, _registro(tmp_path), [], tablas(),
        catalogo=catalogo_de_obras(DECLARACION, tablas()), on_progress=lambda *a: avances.append(a))
    e = json.loads((tmp_path / armado.ESTUDIO_POR_ANIOS).read_text(encoding='utf-8'))
    assert e == json.loads(json.dumps(r['estudio'], default=str)) and e['no_cumplen'] == []
    assert {o['anio_entrada'] for o in e['obras']} == {a2, a3}
    assert sum(p['elegido'] for p in e['planes']) == 1 and any('plan elegido' in a for a in e['avisos'])
    assert (next(iter(escalera.CONJUNTOS.values())), 1, 3, a1) in avances


ENLACE = {'id': 'L9', 'nombre': 'L9', 'tipo': 'linea', 'abierto_en': 'hasta'}


def _con_enlaces(vp, cierra, no_cumplen=()):
    """El estudio de una red con un enlace abierto: ``vp`` por estado del enlace; ``cierra``: si la escalera lo cierra."""
    pedidos = []

    def estudiar(estrategia, _avance, cierres=True, obras_dadas=None):
        obras = list(obras_dadas) if obras_dadas is not None else [_obra(f'o-{estrategia}', 2031)]
        if cierra and cierres and obras_dadas is None:
            obras.append(Obra('cierre', 2031, [escalera.cierre_de(ENLACE)]))
        cerrado = any(c['accion'] == 'maniobra' for o in obras for c in o.cambios)
        e = _estudio(obras, no_cumplen if not cerrado else ())
        e.vp = vp[cerrado]
        pedidos.append((estrategia, cierres, obras_dadas is not None))
        return e
    valorar = lambda e: {'valor_presente': e.vp, 'moneda': 'USD', 'motivos': []}   # noqa: E731
    return planes.estudiar_planes(estudiar, valorar, None, None, [ENLACE]), pedidos


@pytest.mark.parametrize('cierra', [True, False])
@pytest.mark.parametrize('vp, queda_cerrado', [({True: 90.0, False: 100.0}, True), ({True: 100.0, False: 90.0}, False)])
def test_107_rf318_el_enlace_se_decide_por_valor_presente(cierra, vp, queda_cerrado):
    """107:RF-318 — lo cierre o no la escalera, se estudia el plan con el otro estado y gana el que cuesta menos."""
    e, pedidos = _con_enlaces(vp, cierra)
    cerrado = any(c['accion'] == 'maniobra' for o in e.obras for c in o.cambios)
    assert cerrado is queda_cerrado and sum(p['elegido'] for p in e.planes) == 1
    ultimo = (False, False) if cierra and queda_cerrado else (True, True)
    assert pedidos[-1][1:] == ultimo and any(a.startswith('enlaces: ') for a in e.avisos)


def test_107_rf318_abrirlo_y_no_cumplir_no_gana():
    """107:RF-318 — el plan sin cerrar que deja un año fuera de norma no se elige aunque cueste menos, y se dice."""
    e, _ = _con_enlaces({True: 100.0, False: 50.0}, True, no_cumplen=(2033,))
    assert any(c['accion'] == 'maniobra' for o in e.obras for c in o.cambios)
    assert any(a.startswith('enlaces: ') and 'no cumple en 2033' in a for a in e.avisos)


def test_107_rf319_el_enlace_se_cierra_tambien_en_el_plan_que_gana_abierto():
    """107:RF-319 — ganó el plan sin cerrar: se cierra en él, con su estrategia para que se complete y se mejore, una sola vez."""
    e, pedidos = _con_enlaces({True: 100.0, False: 90.0}, True)
    assert [p[1:] for p in pedidos[-2:]] == [(False, False), (True, True)] and pedidos[-1][0] == pedidos[-2][0] is not None
    assert e.planes[-1]["plan"].endswith("sin cerrar enlaces, cerrando L9") and not e.planes[-1]["elegido"]
    _e, pedidos = _con_enlaces({True: 90.0, False: 100.0}, True)
    assert not pedidos[-1][2]


def test_107_rf319_el_equipo_nuevo_no_repite_el_de_un_anio_posterior():
    """107:RF-319 — la escalera completa un año y el plan ya trae para otro posterior un equipo con ese identificador."""
    alta = lambda eid, **x: {'accion': 'alta', 'elemento': {'id': eid, 'tipo': 'linea'}, **x}   # noqa: E731
    obras = [Obra('o', 2033, [alta('L-PIT'), alta('L-PIT2')])]
    nuevos = por_anio._sin_repetir_id([alta('L-PIT'), alta('L-PIT/celda', obra='L-PIT'), alta('M-PIT')], obras)
    assert [c['elemento']['id'] for c in nuevos] == ['L-PIT3', 'L-PIT3/celda', 'M-PIT'] and nuevos[1]['obra'] == 'L-PIT3'


def test_107_rf318_la_escalera_no_cierra_si_se_le_prohibe(monkeypatch):
    """107:RF-318 — con ``cierres=False`` el conjunto se arma sin probar el enlace."""
    llamadas = []
    monkeypatch.setattr(escalera, '_cierres', lambda red, viol, _m, _a: llamadas.append(1) or ([], red, viol))
    monkeypatch.setattr(escalera, '_paso', lambda *_a: [])
    for cierres in (True, False):
        escalera.conjuntos(None, {2031: [{'elemento': 'x', 'magnitud': 'v'}]}, None, lambda r: {}, solo='terna', cierres=cierres)
    assert llamadas == [1]

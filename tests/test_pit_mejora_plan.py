"""Spec 107, RF-302 — el plan de obras completo se abarata sin sacar ningún año de norma. Obras y costos sintéticos."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores.pit.alternativas import aplicar
from convertersmartgrid.adaptadores.pit.escalera import remedios_de_tension
from convertersmartgrid.adaptadores.pit.mejora_plan import cambiar_de_anio, compras, mejorar, movimientos
from convertersmartgrid.adaptadores.pit.por_anio import Obra, _con_las_del_plan
from convertersmartgrid.aplicacion.modulos_estandar import CatalogoObras, ModuloDeObra
from convertersmartgrid.aplicacion.pit.red_area import RedArea

ANIOS = [2030, 2031, 2032]
CATALOGO = SimpleNamespace(variantes={})


def _alta(eid, usd=0, tipo='linea', **extra):
    return {'accion': 'alta', 'elemento': {'id': eid, 'tipo': tipo, 'desde': 'A', 'hasta': 'B'}, 'usd': usd, **extra}


def _nueva(anio):
    return Obra(f'plan ({anio})', anio, [])


def _plan(obras):
    return {o.anio_entrada: [c['elemento']['id'] for c in o.cambios] for o in obras}


def _costo(obras):
    return sum(c['usd'] / 1.12 ** (o.anio_entrada - ANIOS[0]) for o in obras for c in o.cambios)


def _mejorar(obras, basta, valor=_costo, bancos=lambda _o, _a: (), sobrantes=()):
    """``basta(año, presentes)``: si el año está en norma con los equipos presentes."""
    probados = []

    def falla(otras):
        probados.append(_plan(otras))
        return next((a for a in ANIOS if not basta(a, {i for b, ids in _plan(otras).items() if b <= a for i in ids})), None)
    r, avisos = mejorar(obras, ANIOS, CATALOGO, _nueva, _costo, falla, valor, bancos, sobrantes)
    return _plan(r), avisos, probados


def _dos():
    return [Obra('a', 2030, [_alta('T', 1000, 'trafo3'), _alta('T/celda', 10, 'celda', obra='T')]),
            Obra('b', 2032, [_alta('L', 700), _alta('L/celda', 10, 'celda', obra='L')])]


def test_107_rf302_la_obra_posterior_se_adelanta_y_sobra_la_primera():
    """107:RF-302 — el primer año pide el transformador o la línea y el último la línea: queda la línea desde el primero, con
    su celda, y sin el transformador ni la suya; el plan de partida no se toca."""
    obras = _dos()
    plan, avisos, _p = _mejorar(obras, lambda a, hay: 'L' in hay or (a < 2032 and 'T' in hay))
    assert plan == {2030: ['L', 'L/celda']} and len(avisos) == 1 and 'todos los años cumplen' in avisos[0]
    assert _plan(obras) == {2030: ['T', 'T/celda'], 2032: ['L', 'L/celda']}


def test_107_rf304_la_obra_que_sobro_un_anio_en_lugar_de_otra():
    """107:RF-304 — la escalera retiró la línea M por sobrante; puesta en el año del transformador lo hace innecesario y después
    sobra la otra línea. Entra con su celda, y la que el plan ya tiene no se ofrece otra vez."""
    sobran = [_alta('M', 800), _alta('M/celda', 10, 'celda', obra='M'), _alta('L', 700), _alta('M', 800),
              {'accion': 'maniobra', 'elemento': {'id': 'E', 'tipo': 'linea'}}]
    basta = lambda a, hay: 'M' in hay or ('T' in hay and (a < 2032 or 'L' in hay))  # noqa: E731
    plan, avisos, _p = _mejorar(_dos(), basta, sobrantes=sobran)
    assert plan == {2030: ['M', 'M/celda']} and 'M en lugar de T (2030)' in avisos[0]
    assert _mejorar(_dos(), basta)[0] == _plan(_dos())
    assert not [q for q, _o in movimientos(_dos(), ANIOS, CATALOGO, _nueva, sobran) if q.startswith('L en lugar')]


def test_107_rf302_ningun_cambio_saca_un_anio_de_norma():
    """107:RF-302 — si cada año necesita lo suyo, el plan no cambia aunque haya planes más baratos."""
    plan, avisos, probados = _mejorar(_dos(), lambda a, hay: 'T' in hay and (a < 2032 or 'L' in hay))
    assert plan == {2030: ['T', 'T/celda'], 2032: ['L', 'L/celda']} and avisos == [] and probados


def test_107_rf302_manda_el_valor_presente_con_las_perdidas():
    """107:RF-302 — la inversión sola no basta: si las pérdidas se comen el ahorro, el cambio no entra; y lo que no ahorra
    inversión no se calcula."""
    perdidas = lambda obras: _costo(obras) + (0 if any('T' in ids for ids in _plan(obras).values()) else 5000)  # noqa: E731
    plan, avisos, probados = _mejorar(_dos(), lambda a, hay: bool(hay), perdidas)
    assert plan[2030] == ['T', 'T/celda'] and all('sin T (' not in a for a in avisos)
    assert all(sum(len(ids) for ids in p.values()) <= 4 for p in probados)


def test_107_rf302_un_banco_cubre_lo_poco_que_falta_si_sale_a_cuenta():
    """107:RF-302 — la línea adelantada deja el segundo año corto de tensión: el plan la toma con el banco de ese año si los dos
    cuestan menos que lo que quitan, y se queda como estaba si no."""
    basta = lambda a, hay: ('L' in hay and (a != 2031 or 'Q' in hay)) or (a < 2032 and 'T' in hay)  # noqa: E731
    for usd, queda in ((50, {2030: ['L', 'L/celda'], 2031: ['Q']}), (1000, {2030: ['T', 'T/celda'], 2032: ['L', 'L/celda']})):
        plan, avisos, _p = _mejorar(_dos(), basta, bancos=lambda _o, a, usd=usd: [_alta('Q', usd, 'compensacion')])
        assert plan == queda and any('con Q en 2031' in a for a in avisos) == (usd == 50)


def test_107_rf302_solo_la_tension_que_falta_por_poco_pide_banco():
    """107:RF-302 — el banco va a la barra que recibe la demanda; con una sobrecarga o mucha falta, no; una alta por poco no lo impide."""
    red = RedArea('X', {'barra': [{'id': 'A', 'tipo': 'barra', 'rol': 'enlace', 'vn_kv': 60.0},
                                  {'id': 'B', 'tipo': 'barra', 'rol': 'carga', 'vn_kv': 10.0}],
                        'trafo2': [{'id': 'T', 'tipo': 'trafo2', 'hv': 'A', 'lv': 'B'}]})
    modulo = ModuloDeObra('compensacion', 'SC', 'transmision', q_mvar=2.5)
    catalogo = CatalogoObras({'compensacion': modulo}, {})
    poca = {'elemento': 'A', 'magnitud': 'tension_pu', 'valor': 0.944, 'limite': 0.95}
    (c,) = remedios_de_tension(red, [poca, poca], catalogo)
    assert c['elemento']['barra'] == 'B' and c['elemento']['q_mvar'] == 2.5
    alta = {**poca, 'elemento': 'B', 'valor': 1.051, 'limite': 1.05}
    assert len(remedios_de_tension(red, [poca, alta], catalogo)) == 1 and remedios_de_tension(red, [alta], catalogo) == []
    for otra in ({**poca, 'valor': 0.92}, {**alta, 'valor': 1.08}, {**poca, 'magnitud': 'cargabilidad_pct'},
                 {'elemento': None, 'magnitud': 'no_converge'}):
        assert remedios_de_tension(red, [poca, otra], catalogo) == []


def test_107_rf303_antes_que_un_banco_otra_toma_u_otra_consigna():
    """107:RF-303 — la barra alta por una milésima baja con un escalón de su transformador, sin inversión, y la baja sube con el
    contrario; al que regula solo se le mueve la consigna, dentro de la norma; el que no declara recorrido, el que está en su
    límite y el que va en paralelo no se tocan."""
    t = {'id': 'T', 'tipo': 'trafo2', 'hv': 'A', 'lv': 'B', 'nombre': 'T', 'tap_side': 'hv', 'tap_pos': -2.0, 'tap_min': -13.0,
         'tap_max': 13.0, 'tap_step_percent': 2.0}
    red = lambda **x: RedArea('X', {'barra': [{'id': 'B', 'tipo': 'barra', 'rol': 'carga', 'vn_kv': 23.0}], 'trafo2': [{**t, **x}]})  # noqa: E731
    alta = {'elemento': 'B', 'magnitud': 'tension_pu', 'valor': 1.051, 'limite': 1.05}
    vacio = CatalogoObras({}, {})
    (c,) = remedios_de_tension(red(), [alta], vacio)
    assert c['accion'] == 'maniobra' and c['sin_inversion'] and c['elemento'] == {**t, 'tap_pos': -1.0}
    assert c['descripcion'] == 'toma de T de -2 a -1' and aplicar(red(), [c]).de_tipo('trafo2')[0]['tap_pos'] == -1.0
    baja = {**alta, 'valor': 0.94, 'limite': 0.95}
    assert remedios_de_tension(red(), [baja], vacio)[0]['elemento']['tap_pos'] == -3.0
    assert remedios_de_tension(red(tap_side='lv'), [baja], vacio)[0]['elemento']['tap_pos'] == -1.0
    assert remedios_de_tension(red(tap_step_percent=-2.0), [baja], vacio)[0]['elemento']['tap_pos'] == -1.0
    solo = {'reg_lado': 'lv', 'reg_vm_min_pu': 1.0, 'reg_vm_max_pu': 1.03}
    (c,) = remedios_de_tension(red(**solo), [alta], vacio)
    assert c['elemento'] == {**t, **solo, 'reg_vm_min_pu': 0.98, 'reg_vm_max_pu': 1.01} and '0.98 y 1.01' in c['descripcion']
    dos = red()
    dos.elementos['trafo2'].append({**t, 'id': 'T2'})
    assert remedios_de_tension(dos, [alta], vacio) == []
    for x in ({**solo, 'reg_vm_min_pu': 0.96}, {'tap_max': -2.0}, {'tap_min': None}, {'tap_step_percent': None}):
        assert remedios_de_tension(red(**x), [alta], vacio) == []


def test_107_rf302_se_aplaza_lo_que_entra_antes_de_hacer_falta():
    """107:RF-302 — una obra que el primer año no pide entra el año en que hace falta, en una obra nueva si ese año no tenía."""
    plan, avisos, _p = _mejorar([Obra('a', 2030, [_alta('T', 1000), _alta('L', 700)])],
                                lambda a, hay: 'T' in hay and (a < 2031 or 'L' in hay))
    assert plan == {2030: ['T'], 2031: ['L']} and len(avisos) == 1


def test_107_rf300_la_unidad_unica_con_el_banco_que_ya_se_compraba():
    """107:RF-300 con RF-302 — una sola unidad deja un año fuera por poco y el banco que el plan compraba después lo cubre: van
    los dos cambios a la vez; cada uno por separado no servía."""
    trafo = lambda eid: _alta(eid, 1000, 'trafo2', costo={}) | {'elemento': {  # noqa: E731
        'id': eid, 'tipo': 'trafo2', 'hv': 'A', 'lv': 'B', 'sn_mva': 8.0, 'vn_hv_kv': 60.0, 'vn_lv_kv': 10.0}}
    modulo = ModuloDeObra('transformador', 'TP-15', 'transmision', sn_mva=15.0, kv=60.0)
    obras = [Obra('a', 2030, [trafo('T-PIT')]), Obra('b', 2031, [trafo('T-PIT2')]), Obra('c', 2032, [_alta('Q', 50, 'compensacion')])]
    catalogo = SimpleNamespace(variantes={'transformador': (modulo,)}, tablas={})
    casos = {que: _plan(otras) for que, otras in movimientos(obras, ANIOS, catalogo, _nueva) if 'una sola unidad' in que}
    assert list(casos.values()) == [{2030: ['T-PIT'], 2032: ['Q']}, {2030: ['T-PIT', 'Q']}, {2030: ['T-PIT'], 2031: ['Q']}]
    assert any(que.endswith('con Q en 2030 y no en 2032') for que in casos)


@pytest.mark.parametrize('obra', [
    Obra('b', 2031, [_alta('L')], retirada=2032), Obra('b', 2031, [_alta('L')], sustituye=['a']),
    Obra('b', 2031, [_alta('L', obra='SET nueva')]), Obra('b', 2031, [{'accion': 'maniobra', 'elemento': 'L'}])])
def test_107_rf302_no_toca_lo_que_va_entero(obra):
    """107:RF-302 — una obra retirada o definitiva, el equipo de una SET nueva y una maniobra no son compras sueltas."""
    assert compras([obra]) == [] and list(movimientos([obra], ANIOS, CATALOGO, _nueva)) == []


def test_107_rf302_no_se_adelanta_a_su_barra():
    """107:RF-302 — la ampliación conectada a la barra de una SET nueva no entra antes que la SET."""
    barra = {'accion': 'alta', 'obra': 'SET', 'elemento': {'id': 'B', 'tipo': 'barra'}}
    obras = [Obra('a', 2030, [_alta('T')]), Obra('s', 2031, [barra]), Obra('b', 2032, [_alta('L')])]
    assert not any('L en 2030' in que for que, _o in movimientos(obras, ANIOS, CATALOGO, _nueva))
    assert _plan(cambiar_de_anio(obras, {'T': None}, _nueva)) == {2031: ['B'], 2032: ['L']}


def test_107_rf302_digsilent_confirma_las_obras_del_plan_mejorado():
    """107:RF-302 con 114:RF-80 — la elegida de cada año lleva las obras que quedaron en él; el año sin obras, ninguna."""
    esc = [{'anio': a, 'resultado': {'eleccion': {'elegida': 'x'}, 'candidatas': [{'nombre': 'x', 'cambios': [_alta('T')]}]}}
           for a in (2030, 2032)]
    uno, otro = _con_las_del_plan(esc, [Obra('a', 2030, [_alta('L')])])
    assert [c['elemento']['id'] for c in uno['resultado']['candidatas'][0]['cambios']] == ['L']
    assert otro['resultado']['eleccion']['elegida'] is None and esc[1]['resultado']['eleccion']['elegida'] == 'x'

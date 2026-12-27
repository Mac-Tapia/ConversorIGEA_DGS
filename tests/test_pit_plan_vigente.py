"""Spec 107, RF-308 a RF-312 — el plan de inversiones vigente, armado en la red del estudio desde sus formatos y estudiado
como referencia de las alternativas. Libros, redes y nombres inventados."""
from __future__ import annotations

import copy
from types import SimpleNamespace as NS

import pytest
from openpyxl import Workbook
from test_pit_por_anio import LIMITES, _anios, _caso, _registro, _tablas, perfil_a

from convertersmartgrid.adaptadores.pit import plan_vigente as pv
from convertersmartgrid.adaptadores.pit import planes
from convertersmartgrid.adaptadores.pit.alternativas import aplicar
from convertersmartgrid.adaptadores.pit.obras_aprobadas import leer_lineas_del_plan
from convertersmartgrid.adaptadores.pit.por_anio import (
    EstudioPorAnios,
    estudiar_por_anios,
)
from convertersmartgrid.aplicacion.pit.red_area import RedArea
from convertersmartgrid.dominio.pit.ambito import PitError

FUENTE = {'documento': 'F-203 del plan', 'pagina': 'fila 9'}
CATALOGO = NS(variantes={'set_comun': (NS(codigo='OC-SINT'),)})


def _b(i, kv, set_=None, **k):
    return {'id': i, 'tipo': 'barra', 'nombre': i, 'kv': kv, **({'set': set_, 'rol': 'carga'} if set_ else {}), **k}


def _t2(i, hv, lv, s):
    return {'id': i, 'tipo': 'trafo2', 'nombre': i, 'hv': hv, 'lv': lv, 'sn_mva': s, 'vn_hv_kv': 66.0, 'vn_lv_kv': 13.2,
            'vk_percent': 9.0, 'vkr_percent': 0.5, 'pfe_kw': 10.0, 'i0_percent': 0.2, 'tap_pos': 3}


def _red():
    lt = {'id': 'LT1', 'tipo': 'linea', 'nombre': 'LT1', 'desde': 'NORTE 66', 'hasta': 'SUR 66', 'kv': 66.0, 'longitud_km': 8.0,
          'r_ohm_per_km': 0.2, 'x_ohm_per_km': 0.4, 'c_nf_per_km': 9.0, 'max_i_ka': 0.4}
    red = RedArea('Z')
    for e in [_b('NORTE 66', 66.0), _b('SUR 66', 66.0), _b('Derv. SUR 66', 66.0), _b('N13', 13.2, 'NORTE N13'), _b('S13', 13.2, 'SUR S13'),
              _t2('TN', 'NORTE 66', 'N13', 10.0), _t2('TS', 'SUR 66', 'S13', 20.0), lt,
              {'id': 'G', 'tipo': 'red_externa', 'barra': 'NORTE 66', 'vm_pu': 1.0}]:
        red.elementos.setdefault(e['tipo'], []).append(e)
    return red


def _libro(ruta, lineas=(), elementos=()):
    """Un F-300 con su F-301 (la cabecera en tres filas, como el oficial) y su F-305."""
    w = Workbook()
    h = w.active
    h.title = 'F-301 Alt1'
    for f in ([None, None, 'NOMBRE DE LÍNEA', None, None, 'TENSIÓN', 'Nro.', 'LONGITUD', None, 'FACTOR'],
              ['AÑO', 'CÓDIGO', None, None, 'TITULAR', 'NOMINAL', 'DE TERNAS', '(km)', 'MÓDULO', 'COSTO'],
              [None, None, 'S.E. Inicio', 'S.E. Llegada', None, '(kV)', None, None, None, '(1)'], *lineas,
              ['TOTAL']):
        h.append(f)
    h = w.create_sheet('F-305 Alt1')
    h.append(['Año', 'Titular', 'Código', 'Nombre', 'Instalación', 'Elemento', 'Módulo', 'kV', 'Nivel', 'Longitud'])
    for f in elementos:
        h.append(f)
    w.save(ruta)
    return ruta


def _el(anio, nombre, inst, elemento, modulo, kv=66.0, km=None, titular='T1'):
    return [anio, titular, 'C', nombre, inst, elemento, modulo, kv, 'AT', km]


def _armar(tmp_path, elementos, lineas=(), red=None, partida=(), **dicho):
    _libro(tmp_path / 'f300.xlsx', lineas, elementos)
    leido = pv.leer_plan_vigente({'libro': 'f300.xlsx', 'alternativa': 'Alt1', **dicho}, tmp_path)
    return pv.armar(red or _red(), leido, CATALOGO, partida)


def _altas(r, tipo):
    return [c for o in r['obras'] for c in o.cambios if c['accion'] == 'alta' and c['elemento']['tipo'] == tipo]


def test_107_rf308_el_f301_da_los_extremos_y_el_factor_del_segundo_circuito(tmp_path):
    """107:RF-308 — la cabecera repartida en tres filas se lee por sus rótulos; la fila del total no es un tramo."""
    f = _libro(tmp_path / 'x.xlsx', [[2031, 'L1', 'SET Norte', 'SET Sur', 'T1', 66, 2, 7.5, 'LT-A', 0.25]])
    (t,) = leer_lineas_del_plan(f, alternativa='Alt1')
    assert (t['anio'], t['desde'], t['hasta'], t['kv'], t['ternas'], t['longitud_km'], t['modulo'], t['factor']) == (
        2031, 'SET Norte', 'SET Sur', 66.0, 2, 7.5, 'LT-A', 0.25)


@pytest.mark.parametrize('texto, unidad, esperado', [
    ('Transformador 60/22,9/10 kV - 25/25/20 MVA', 'kV', [60.0, 22.9, 10.0]), ('TP 66/13.2 KV-30 MVA', 'MVA', [30.0]),
    ('Celda de medición', 'kV', [])])
def test_107_rf308_los_valores_nominales_del_nombre(texto, unidad, esperado):
    """107:RF-308 — tensiones y potencias por devanado, con coma o punto."""
    assert pv.nominales(texto, unidad) == esperado


def test_107_rf308_la_set_se_halla_por_su_nombre_y_no_su_derivacion():
    """107:RF-308 — las barras de la SET y las de sus transformadores; «Derv. SUR» no es la SET Sur."""
    assert pv.barras_de_set(_red(), 'SET Sur') == {'SUR 66', 'S13'} and pv.barras_de_set(_red(), 'SET Este') == set()


def test_107_rf308_el_transformador_y_la_terna_se_suman_a_los_que_hay(tmp_path):
    """107:RF-308 — en sus mismas barras, con los parámetros de los de la red y su propia potencia; el segundo circuito
    cuesta su factor y los tramos de una línea son una sola en el flujo."""
    r = _armar(tmp_path, [_el(2031, 'TP 66/13,8 kV - 30 MVA', 'SET Sur', 'Transformador', 'TP-A'),
                          _el(2032, 'aéreo', 'Linea', 'Linea', 'LT-A', km=7.5), _el(2032, 'subterráneo', 'Linea', 'Linea', 'LT-B', km=0.5)],
               [[2032, 'L1', 'SET Norte', 'SET Sur', 'T1', 66, 1, 7.5, 'LT-A', 0.25],
                [2032, 'L2', 'SET Norte', 'SET Sur', 'T1', 66, 1, 0.5, 'LT-B', 1]])
    assert not r['pendientes'] and [o.anio_entrada for o in r['obras']] == [2031, 2032]
    t, = _altas(r, 'trafo2')
    e = t['elemento']
    assert (e['hv'], e['lv'], e['sn_mva'], e['vn_lv_kv'], e['pfe_kw']) == ('SUR 66', 'S13', 30.0, 13.2, 15.0) and 'tap_pos' not in e
    assert t['costo'] == {'codigo': 'TP-A', 'cantidad': 1.0}
    lt, = _altas(r, 'linea')
    assert lt['elemento']['longitud_km'] == 8.0 and lt['elemento']['r_ohm_per_km'] == 0.2 and lt['sin_inversion']
    assert {(c['costo']['codigo'], c['costo']['cantidad']) for c in r['obras'][1].cambios if c.get('costo')} == {
        ('LT-A', 1.875), ('LT-B', 0.5)}


def test_107_rf308_lo_que_no_se_conecta_se_nombra_y_se_paga(tmp_path):
    """107:RF-308 — una línea a una SET que no está y un transformador sin nominales entran con su costo, nombrados."""
    r = _armar(tmp_path, [_el(2031, 'línea', 'Linea', 'Linea', 'LT-A', km=5), _el(2031, 'TP sin datos', 'SET Sur', 'Transformador', 'TP-A')],
               [[2031, 'L1', 'SET Norte', 'SET Oeste', 'T1', 66, 1, 5, 'LT-A', 1]])
    assert len(r['pendientes']) == 2 and any('SET Oeste' in p for p in r['pendientes'])
    assert {c['costo']['codigo'] for o in r['obras'] for c in o.cambios} == {'LT-A', 'TP-A'} and not _altas(r, 'linea')


def test_107_rf308_la_linea_entre_dos_fronteras_no_cambia_el_flujo(tmp_path):
    """107:RF-308 — entre dos barras a tensión fija la línea haría circular la diferencia entre ellas: solo se paga."""
    red = _red()
    red.elementos['red_externa'].append({'id': 'G2', 'tipo': 'red_externa', 'barra': 'SUR 66', 'vm_pu': 0.98})
    r = _armar(tmp_path, [_el(2031, 'línea', 'Linea', 'Linea', 'LT-A', km=5)], [[2031, 'L1', 'SET Norte', 'SET Sur', 'T1', 66, 1, 5, 'LT-A', 1]], red)
    assert not _altas(r, 'linea') and not r['pendientes'] and any('fronteras' in a for a in r['avisos'])


SET_NUEVA = [_el(2031, 'TP 66/13,2 kV - 15 MVA', 'SET Este', 'Transformador', 'TP-A'), _el(2031, 'línea', 'Linea', 'Linea', 'LT-A', km=5)]
A_ESTE = [[2031, 'L1', 'SET Norte', 'SET Este', 'T1', 66, 1, 5, 'LT-A', 1]]
TRASLADO = {'nombre': 'Este toma carga', 'anio': 2031, 'fuente': FUENTE, 'cambios': [
    {'accion': 'alta', 'elemento': {'nombre': 'Lod Este', 'tipo': 'traslado', 'desde': 'S13', 'hasta': 'SET Este 13.2', 'fraccion': 0.4}}]}


def test_107_rf311_la_set_nueva_con_su_linea_y_la_carga_declarada(tmp_path):
    """107:RF-311 — la SET se crea con sus barras y sus obras comunes, su línea la alimenta y la carga es la declarada."""
    r = _armar(tmp_path, SET_NUEVA, A_ESTE, operacion=[TRASLADO])
    assert not r['pendientes'] and len(_altas(r, 'barra')) == 2
    red = aplicar(_red(), [c for o in r['obras'] for c in o.cambios])
    assert red.de_tipo('traslado')[0]['hasta'] == _altas(r, 'trafo2')[0]['elemento']['lv'] and _altas(r, 'traslado')[0]['sin_inversion']
    assert _altas(r, 'linea')[0]['elemento']['hasta'] == _altas(r, 'trafo2')[0]['elemento']['hv']
    assert any((c.get('costo') or {}).get('codigo') == 'OC-SINT' for o in r['obras'] for c in o.cambios)


def test_107_rf311_sin_declarar_se_pide_la_carga_y_la_alimentacion(tmp_path):
    """107:RF-311 — una SET nueva que nada alimenta o que no toma carga no dice nada de la red: se pide."""
    r = _armar(tmp_path, SET_NUEVA[:1])
    assert any('alimenta' in p for p in r['pendientes']) and any('carga que toma' in p for p in r['pendientes'])


def test_107_rf311_el_que_sale_deja_sus_barras_al_que_entra_el_mismo_anio(tmp_path):
    """107:RF-311 — la baja va después de la obra: antes, el transformador nuevo creaba otra SET al lado."""
    r = _armar(tmp_path, [_el(2031, 'TP 66/13,2 kV - 30 MVA', 'SET Sur', 'Transformador', 'TP-A')], operacion=[
        {'nombre': 'Sale TS', 'anio': 2031, 'fuente': FUENTE, 'cambios': [{'accion': 'baja', 'elemento': 'TS'}]}])
    red = aplicar(_red(), [c for o in r['obras'] for c in o.cambios])
    assert not r['pendientes'] and [t['lv'] for t in red.de_tipo('trafo2')] == ['N13', 'S13'] and not _altas(r, 'barra')


@pytest.mark.parametrize('dicho, falta', [
    ({'operacion': [{**TRASLADO, 'fuente': {'documento': 'x'}}]}, 'fuente.pagina'), ({'libro': '../fuera.xlsx'}, 'libro'),
    ({'ya_en_la_red': [{'nombre': 'x', 'fuente': FUENTE}]}, 'filas')])
def test_107_rf311_sin_documento_o_fuera_del_espacio_no_entra(tmp_path, dicho, falta):
    """107:RF-311 — cada entrada declara su documento y su página, y el libro es del espacio."""
    with pytest.raises(PitError, match=falta):
        _armar(tmp_path, [], **dicho)


def test_107_rf308_lo_que_ya_trae_la_red_y_lo_de_otros_titulares_no_se_cuenta(tmp_path):
    """107:RF-308 — ni dos veces la misma obra ni la de quien no se compara; y la partida de un año sirve al plan."""
    tp = 'TP 66/13,2 kV - 30 MVA'
    r = _armar(tmp_path, [_el(2031, tp, 'SET Sur', 'Transformador', 'TP-A'), _el(2031, tp, 'SET Norte', 'Transformador', 'TP-B', titular='T2'),
                          _el(2032, tp, 'SET Oeste', 'Transformador', 'TP-C')],
               titulares=['T1'], ya_en_la_red=[{'nombre': 'TS', 'filas': [2], 'fuente': FUENTE}],
               partida=[{'anio': 2032, 'cambios': [{'accion': 'alta', 'elemento': _b('OESTE 66', 66.0)}]}])
    assert [c['costo']['codigo'] for c in _altas(r, 'trafo2')] == ['TP-C'] and _altas(r, 'trafo2')[0]['elemento']['hv'] == 'OESTE 66'
    assert not any((c.get('costo') or {}).get('codigo') == 'OC-SINT' for o in r['obras'] for c in o.cambios)


def test_107_rf312_la_reserva_va_aparte(tmp_path):
    """107:RF-312 — el transformador de reserva no se conecta ni entra en las obras; queda con su módulo equivalente."""
    r = _armar(tmp_path, [_el(2031, 'TP 66/13,2 kV - 30 MVA - RESERVA', 'Área', 'Transformador', 'TP-A_R')], equivalencias={'TP-A_R': 'TP-A'})
    assert not r['obras'] and [c['costo'] for c in r['aparte']] == [{'codigo': 'TP-A', 'cantidad': 1.0}]


def test_107_rf309_las_obras_dadas_se_estudian_sin_buscar_otras(tmp_path):
    """107:RF-309 — cada obra desde su año y con los diagnósticos de siempre; el año que no cumple queda dicho, sin obra nueva."""
    x = _caso(perfil_a, 7, {1: 0.4, 2: 1.4, 3: 3.0})
    t = x['trafo']
    obra = planes_obra('dada', x['a0'] + 1, [{'accion': 'alta', 'elemento': {**copy.deepcopy(t), 'id': 'otro'}}])
    e = estudiar_por_anios(x['area'], x['red'], x['filas'], _anios(x, 3), LIMITES, _registro(tmp_path), [], _tablas(), obras_dadas=[obra])
    assert [f['casos']['con']['obras'] for f in e.anios] == [[], ['dada'], ['dada']]
    assert e.no_cumplen == [x['a0'] + 2] and [o.nombre for o in e.obras] == ['dada']


def planes_obra(nombre, anio, cambios):
    from convertersmartgrid.adaptadores.pit.por_anio import Obra
    return Obra(nombre, anio, cambios)


def _comparar(vp_vigente, no_cumplen=(), pendientes=()):
    def estudiar(estrategia, _avance, obras_dadas=None):
        e = EstudioPorAnios('Z', 'abierto', obras=[planes_obra(estrategia or 'v', 2031, [{'accion': 'alta', 'k': estrategia, 'elemento': {'id': 'x'}}])])
        e.anios = [{'anio': 2031, 'casos': {'con': {'problemas': [], 'caso': 'c', 'escenario': 'e', 'carpeta': 'p'}}}]
        e.no_cumplen = list(no_cumplen) if obras_dadas is not None else []
        e.vp = vp_vigente if obras_dadas is not None else 100.0
        return e
    valorar = lambda e: {'valor_presente': e.vp, 'moneda': 'USD', 'motivos': [] if e.vp is not None else ['sin flujo']}
    vigente = {'obras': [], 'aparte': [], 'avisos': [], 'pendientes': list(pendientes), 'fuente': {}}
    return planes.estudiar_planes(estudiar, valorar, None, vigente)


def test_107_rf309_el_vigente_es_referencia_y_no_se_elige():
    """107:RF-309 — aunque cueste menos no se elige, y entonces se dice que el elegido no es el de mínimo costo."""
    e = _comparar(60.0)
    assert [p.get('referencia', False) for p in e.planes][-1] and sum(p['elegido'] for p in e.planes) == 1 and not e.planes[-1]['elegido']
    assert any('no es el mínimo costo' in a for a in e.avisos)
    otro = _comparar(60.0, no_cumplen=[2031])
    assert not any('no es el mínimo costo' in a for a in otro.avisos) and any('no cumple en 2031' in a for a in otro.avisos)


@pytest.mark.parametrize('vp, pendientes, dicho', [(60.0, ['falta la carga'], 'falta la carga'), (None, [], 'sin flujo')])
def test_107_rf310_a_medias_no_es_comparable(vp, pendientes, dicho):
    """107:RF-310 — con una obra sin armar o un año sin flujo, el valor presente no se compara y se dice por qué."""
    e = _comparar(vp, pendientes=pendientes)
    assert e.planes[-1]['comparable'] is False and any('no es comparable' in a and dicho in a for a in e.avisos)


def test_107_rf321_la_set_que_nace_de_un_equipo_rotado_tiene_su_nivel(tmp_path):
    """107:RF-321 — su tensión se conoce al armarla, no al empezar: sin ella sus celdas no tenían porcentaje de COyM."""
    rota = {'nombre': 'rota', 'anio': 2031, 'fuente': FUENTE, 'cambios': [
        {'accion': 'alta', 'elemento': {'nombre': 'ESTE 66', 'tipo': 'barra', 'kv': 66.0, 'set': 'SET ESTE'}},
        {'accion': 'alta', 'elemento': {'nombre': 'ESTE 13', 'tipo': 'barra', 'kv': 13.2, 'set': 'SET ESTE'}},
        {'accion': 'alta', 'como': 'TN', 'elemento': {'nombre': 'T ESTE', 'hv': 'ESTE 66', 'lv': 'ESTE 13'}}]}
    r = _armar(tmp_path, [_el(2031, 'Celda de transformador', 'SET ESTE', 'Celda', 'CE-1', kv=13.2)], operacion=[rota])
    celdas = _altas(r, 'celda')
    assert celdas and all(c['elemento']['kv_primario'] == 66.0 and c['elemento']['kv'] for c in celdas)


def test_107_rf322_el_vigente_que_no_cumple_se_compara_tambien_completado():
    """107:RF-322 — dos filas de referencia: el plan como es y el mismo con lo que le falta; el que cumple no se completa."""
    assert [p['plan'] for p in _comparar(60.0).planes if p.get('referencia')] == ['plan vigente']
    e = _comparar(60.0, no_cumplen=[2031])
    tal_cual, completado = (p for p in e.planes if p.get('referencia'))
    assert (tal_cual['estrategia'], completado['plan']) == (None, 'plan vigente, completado') and completado['estrategia']
    assert not completado['elegido'] and any('completado con lo que le falta' in a for a in e.avisos)


def test_107_rf322_lo_que_completa_un_plan_no_toca_sus_obras():
    """107:RF-322 — una obra fija no se quita, no se aplaza ni recibe lo que se añade el mismo año."""
    from dataclasses import replace

    from convertersmartgrid.adaptadores.pit import mejora_plan, unidad_unica
    alta = lambda i: {'accion': 'alta', 'elemento': _t2(i, 'NORTE 66', 'N13', 10.0)}  # noqa: E731
    fija, libre = replace(planes_obra('v', 2031, [alta('A'), alta('B')]), fija=True), planes_obra('n', 2032, [alta('C')])
    assert [c['elemento']['id'] for _a, c in mejora_plan.compras([fija, libre])] == ['C']
    assert unidad_unica.repetidas([fija, libre]) == [] and unidad_unica.repetidas([replace(fija, fija=False)])
    movidas = mejora_plan.cambiar_de_anio([fija, libre], {'C': 2031}, lambda a: planes_obra('nueva', a, []))
    assert [(o.nombre, [c['elemento']['id'] for c in o.cambios]) for o in movidas] == [('v', ['A', 'B']), ('nueva', ['C'])]


def test_107_rf319_un_plan_de_partida_se_completa_con_la_escalera(tmp_path):
    """107:RF-319 — con ``estrategia`` el plan dado es el punto de partida: el año que no cumple busca su obra, sin tocar los demás."""
    x = _caso(perfil_a, 7, {1: 0.4, 2: 1.4, 3: 3.0})
    dada = planes_obra('dada', x['a0'] + 1, [{'accion': 'alta', 'elemento': {**copy.deepcopy(x['trafo']), 'id': 'otro'}}])
    alternativa = {'nombre': 'más', 'cambios': [{'accion': 'alta', 'elemento': {**copy.deepcopy(x['trafo']), 'id': 'tercero'}}]}
    pide = lambda **k: estudiar_por_anios(x['area'], x['red'], x['filas'], _anios(x, 3), LIMITES, _registro(tmp_path),  # noqa: E731
                                          [alternativa], _tablas(), obras_dadas=[dada], **k)
    assert [o.nombre for o in pide().obras] == ['dada']
    e = pide(estrategia='terna')
    assert [(o.nombre, o.anio_entrada) for o in e.obras][:1] == [('dada', x['a0'] + 1)]
    assert e.avisos != pide().avisos

"""Spec 107, RF-90 a RF-109 (T77 y T78) — la asignación de pago, los costos y el Estudio de Tarifas y Compensaciones
de la Norma Tarifas (RCD 217-2013-OS/CD, arts. 3, 4, 13 a 28; num. 5.10 y 5.11; F-301 a F-306, F-401, F-501 a F-523),
con las reglas del registro normativo REAL y elementos sintéticos: ninguna cifra ni nombre de una empresa."""
from __future__ import annotations

import importlib
import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

from test_pit_formatos import NORMATIVA

from convertersmartgrid.dominio.registro_normativo import cargar_registro

FECHA = '2026-12-08'
TASA = 0.12


def _modulo(nombre: str):
    assert importlib.util.find_spec(nombre) is not None, f'falta el módulo {nombre}'
    return importlib.import_module(nombre)


def _t():
    return _modulo('convertersmartgrid.dominio.pit.tarifas')


def _est():
    return _modulo('convertersmartgrid.adaptadores.pit.estudio_tarifas')


@pytest.fixture(scope='module')
def registro():
    return cargar_registro(NORMATIVA)


def _r(registro, clave):
    return registro.regla(clave, FECHA).regla.valor


def _mod(codigo, costo, mn=0.4, me=0.4, al=0.1, cu=0.1):
    return {'codigo': codigo, 'costo': costo, 'componentes': {'MN': costo * mn, 'ME': costo * me, 'Al': costo * al,
                                                              'Cu': costo * cu}}


def _entrada():
    """Un área sintética: una SET nueva con dos celdas, un transformador y la celda de acoplamiento, una línea, un
    SSTD existente, un SSTG y una SED; flujos de dos sistemas y la energía del periodo."""
    comunes = dict(set='S1', set_nueva=True, anio=2027, titular='T-A', tipo_sistema='SCTPI', plan_inversiones=True,
                   ubicacion='costa', accion='alta', asignado='demanda')
    elementos = [
        {'id': 'CL1', 'tipo': 'celda', 'kv': 60, 'modulo': _mod('CE060', 100.0), **comunes},
        {'id': 'CL2', 'tipo': 'celda', 'kv': 60, 'modulo': _mod('CE060', 300.0), **comunes},
        {'id': 'ACO', 'tipo': 'celda', 'kv': 60, 'funcion': 'acoplamiento', 'modulo': _mod('CA060', 50.0), **comunes},
        {'id': 'TR1', 'tipo': 'trafo2', 'vn_hv_kv': 60, 'vn_lv_kv': 10, 'modulo': _mod('TP060', 1000.0), **comunes},
        {'id': 'L1', 'tipo': 'linea', 'kv': 220, 'desde': 'S0', 'hasta': 'S1', 'cantidad': 10, 'circuitos': 1,
         'preparada_doble_terna': True, 'modulo': _mod('TA220P-X', 50.0), 'entre_barras_con_precio': True,
         **{**comunes, 'set': None, 'set_nueva': False}},
        {'id': 'SD1', 'tipo': 'linea', 'kv': 60, 'tipo_sistema': 'SSTD', 'fecha_alta': '2001-01-01', 'titular': 'T-B',
         'anio': 2001, 'accion': 'existente', 'acta_alta_validada': True, 'modulo': _mod('LT060', 200.0),
         'ubicacion': 'costa'},
        {'id': 'SG1', 'tipo': 'linea', 'kv': 60, 'tipo_sistema': 'SSTG', 'en_sea': True, 'titular': 'T-B',
         'anio': 2020, 'accion': 'existente', 'acta_alta_validada': True, 'generador': 'G-1',
         'modulo': _mod('LT060', 120.0), 'ubicacion': 'costa'},
        {'id': 'SED1', 'tipo': 'set', 'kv_mayor': 22.9, 'tipo_sistema': 'SCTPI', 'plan_inversiones': True},
    ]
    sistema = {'anios': {a: {'demandas_coincidente': {'DMT': 40, 'DAT_A': 5, 'DAT_B': 3, 'DMAT_B': 2},
                             'perdidas_coincidente': {'MAT': 0.5, 'MAT/AT': 0.6, 'AT': 0.4, 'AT/MT': 0.8},
                             'demandas_maxima': {'DMT': 44, 'DAT_A': 5, 'DAT_B': 3, 'DMAT_B': 2},
                             'perdidas_maxima': {'MAT': 0.6, 'MAT/AT': 0.7, 'AT': 0.5, 'AT/MT': 0.9},
                             'energia_mwh': 300000.0, 'pmax_mw': 54.0}
                         for a in (2027, 2028, 2029, 2030)}}
    return {'area': 'AD-SINT', 'ubicacion': 'costa', 'elementos': elementos,
            'comunes': {'S1|2027': {'obras_civiles': 140.0}},
            'incrementales': {'S1|2027': {'centro_control': 40.0, 'telecom': 20.0}},
            'sistemas': {'SIS-1': sistema, 'SIS-2': sistema},
            'energia_representativa': [10, 9, None, 10, 11, 12, 12, 11, 10, 9, 8, 10],
            'energia_anual': {a: {'DMT': 200000.0, 'DAT_A': 30000.0, 'DAT_B': 20000.0, 'DMAT_B': 10000.0}
                              for a in (2027, 2028, 2029, 2030)},
            'anio_inicio_peajes': 2027, 'tipo_cambio': 3.5,
            'barras_referencia': [{'id': 'BR1', 'precio_reflejado': 30.0}, {'id': 'BR2', 'precio_reflejado': 28.0}],
            'it_meses': {'L1': [{'p1_mw': 50, 'p2_mw': 49.5, 'precio_potencia1': 1.0, 'precio_potencia2': 1.05,
                                 'e1_mwh': 30000, 'e2_mwh': 29700, 'precio_energia1': 0.03,
                                 'precio_energia2': 0.031}] * 12},
            'indices': {'TC': (3.6, 3.5), 'IPM': (110.0, 100.0), 'Pc': (420.0, 400.0), 'Pal': (2600.0, 2500.0)},
            'grupos_generacion': {'GG-1': {'instalaciones': ['SG1'], 'porcentajes': {'G-1': 60, 'G-2': 40}}},
            'cma_sstd': 70.0, 'fa_sstd': 1.1,
            'existentes': [{'id': 'X1', 'cma': 10.0, 'validada_liquidacion': True},
                           {'id': 'X2', 'cma': 5.0, 'validada_liquidacion': False},
                           {'id': 'X3', 'cma': 4.0, 'del_plan_anterior': True, 'en_servicio': True, 'liquidada': False},
                           {'id': 'X4', 'cma': 2.0, 'baja': True, 'validada_liquidacion': True}],
            'bajas': [{'id': 'B1', 'titular': 'T-A', 'cma': 10.0}]}


@pytest.fixture(scope='module')
def estudio(registro):
    """El estudio del área sintética; sin el módulo, ``None`` y cada prueba falla en su propia aserción."""
    if importlib.util.find_spec('convertersmartgrid.adaptadores.pit.estudio_tarifas') is None:
        return None
    return _est().estudiar_tarifas(_entrada(), registro, FECHA)


def test_107_rf90_tipo_de_sistema_del_art_4_y_rechazo_fuera_de_la_lista(registro):
    """107:RF-90 — cada elemento con su tipo del art. 4 desde la regla del registro; el SSTL cuenta como SSTD; un tipo
    fuera de la lista se rechaza nombrando el elemento; sin tipo, hueco."""
    T = _t()
    tipos = _r(registro, T.TIPOS)
    assert set(tipos) == {'SSTD', 'SSTG', 'SSTGD', 'SSTL', 'SCTPT', 'SCTPI', 'SCTLN', 'ST059'}
    c = T.clasificar([{'id': 'a', 'tipo_sistema': 'sstl'}, {'id': 'b', 'tipo_sistema': 'SCTPI'}, {'id': 'c'}], tipos)
    assert (c[0]['tipo_sistema'], c[0]['tipo_origen'], c[0]['pago_tipo']) == ('SSTD', 'SSTL', 'demanda')
    assert c[1]['grupo'] == 'SCT' and c[2]['tipo_sistema'] is None and 'art. 4' in c[2]['causa_tipo']
    with pytest.raises(Exception, match=r'x1.*SSTX.*SSTD'):
        T.clasificar([{'id': 'x1', 'tipo_sistema': 'SSTX'}], tipos)


def test_107_rf91_ser_por_tipo_y_del_area(registro):
    """107:RF-91 — el SER de cada tipo según el 13.1, la unión del Área con su origen (13.3) y los SSTD y SCTPT sin
    los arts. 10 a 12 (13.2)."""
    T = _t()
    el = T.clasificar([
        {'id': 'd1', 'tipo_sistema': 'SSTD', 'fecha_alta': '2006-07-23'},
        {'id': 'd2', 'tipo_sistema': 'SSTD', 'fecha_alta': '2010-01-01'},
        {'id': 'd3', 'tipo_sistema': 'SSTD', 'fecha_alta': '2000-01-01', 'baja': True},
        {'id': 'g1', 'tipo_sistema': 'SSTG', 'en_sea': True}, {'id': 'g2', 'tipo_sistema': 'SSTGD'},
        {'id': 'p1', 'tipo_sistema': 'SCTPT', 'plan_transmision': True},
        {'id': 'i1', 'tipo_sistema': 'SCTPI', 'plan_inversiones': True},
        {'id': 'c1', 'tipo_sistema': 'ST059', 'contrato': True}], _r(registro, T.TIPOS))
    ser = T.conformar_ser(el, _r(registro, T.SER), _r(registro, T.SET_KV), _r(registro, T.EXCLUSION_AREA))
    assert [x['elemento'] for x in ser['area']] == ['d1', 'g1', 'p1', 'i1', 'c1']
    assert ser['tipos_en_el_area'] == ['SCTPI', 'SCTPT', 'SSTD', 'SSTG', 'ST059']
    assert ser['sin_criterios_10_12'] == ['d1', 'p1']
    fuera = {x['elemento']: x['causa'] for x in ser['fuera']}
    assert '13.1' in fuera['d2'] and 'baja' in fuera['d3'] and 'SEA' in fuera['g2']


def test_107_rf92_fuera_del_area_lo_exclusivo_y_las_sed(registro):
    """107:RF-92 — fuera del SER lo usado o pagado en exclusiva por su titular o un Usuario Libre (3.2) y la
    subestación de menos de 30 kV (3.28); la de 30 kV es SET (3.27)."""
    T = _t()
    assert _r(registro, T.SET_KV) == 30
    el = T.clasificar([{'id': 'u', 'tipo_sistema': 'SCTPI', 'plan_inversiones': True, 'uso_exclusivo': 'usuario_libre'},
                       {'id': 's1', 'tipo': 'set', 'kv_mayor': 22.9, 'tipo_sistema': 'SCTPI', 'plan_inversiones': True},
                       {'id': 's2', 'tipo': 'set', 'kv_mayor': 30, 'tipo_sistema': 'SCTPI', 'plan_inversiones': True}],
                      _r(registro, T.TIPOS))
    ser = T.conformar_ser(el, _r(registro, T.SER), _r(registro, T.SET_KV), _r(registro, T.EXCLUSION_AREA))
    fuera = {x['elemento']: x['causa'] for x in ser['fuera']}
    assert '3.2' in fuera['u'] and 'SED' in fuera['s1'] and [x['elemento'] for x in ser['area']] == ['s2']


def test_107_rf93_asignacion_de_pago_por_elemento(registro):
    """107:RF-93 — 14.3.1, 14.3.2, 14.5.1, 14.5.2 y 14.5.4 con la regla del registro; el SSTD al 100 % a la demanda;
    un SSTGD sin porcentaje del estudio queda como hueco."""
    T = _t()
    el = T.clasificar([
        {'id': 'e1', 'tipo_sistema': 'SCTPI', 'uso_exclusivo_de': 'demanda'},
        {'id': 'e2', 'tipo_sistema': 'SCTPI', 'uso_exclusivo_de': 'generacion'},
        {'id': 'a1', 'tipo': 'celda', 'funcion': 'acoplamiento', 'tipo_sistema': 'SCTPI', 'set': 'S'},
        {'id': 'a2', 'tipo': 'celda', 'funcion': 'acoplamiento', 'tipo_sistema': 'SCTPT', 'requerida_por': 'generacion',
         'set': 'S'},
        {'id': 'c1', 'tipo': 'celda', 'tipo_sistema': 'SCTPT', 'pct_demanda': 80, 'set': 'S2'},
        {'id': 'c2', 'tipo': 'celda', 'tipo_sistema': 'SCTPT', 'pct_demanda': 40, 'set': 'S2'},
        {'id': 'a3', 'tipo': 'celda', 'funcion': 'acoplamiento', 'tipo_sistema': 'ST059', 'set': 'S2'},
        {'id': 'd', 'tipo_sistema': 'SSTD'}, {'id': 'gd', 'tipo_sistema': 'SSTGD'}], _r(registro, T.TIPOS))
    a = T.asignar_pago(el, _r(registro, T.ASIGNACION))
    assert (a['e1']['demanda_pct'], a['e1']['regla']) == (100, '14.3.1')
    assert (a['e2']['generacion_pct'], a['e2']['regla']) == (100, '14.3.2')
    assert (a['a1']['demanda_pct'], a['a1']['regla']) == (100, '14.5.1')
    assert (a['a2']['generacion_pct'], a['a2']['regla']) == (100, '14.5.2')
    assert a['a3']['demanda_pct'] == pytest.approx(60) and a['a3']['regla'].startswith('14.5.4')
    assert a['d']['demanda_pct'] == 100 and a['gd']['demanda_pct'] is None and a['gd']['causa']


def test_107_rf94_modulo_eficiente_a_nuevo_e_incremental():
    """107:RF-94 — el módulo de menor costo entre los que coinciden en clima, altitud, terreno, espacio y zona (15.4);
    sin depreciación (15.5); la sustitución por la diferencia, salvo el transformador (15.6)."""
    T = _t()
    attrs = dict(clima='templado', altitud='0-1000', terreno='normal', espacio='holgado', zona='rural')
    cand = [{'codigo': 'M1', 'costo': 90, **attrs}, {'codigo': 'M2', 'costo': 70, **attrs},
            {'codigo': 'M3', 'costo': 10, **{**attrs, 'zona': 'urbana'}}]
    m, _ = T.elegir_modulo({'id': 'e', **attrs}, cand)
    assert m['codigo'] == 'M2'
    m, causa = T.elegir_modulo({'id': 'e', **{**attrs, 'terreno': None}}, cand)
    assert m is None and 'terreno' in causa
    assert T.valor_nuevo(70, 2, 0.5) == {'costo': 70.0, 'depreciacion': 0.0}
    assert T.inversion_incremental(120, 70, 'linea')[0] == 50
    assert T.inversion_incremental(120, 70, 'trafo2')[0] == 120
    assert T.inversion_incremental(60, 70, 'linea')[0] is None


def test_107_rf95_faxc_de_las_reasignadas(registro, estudio):
    """107:RF-95 — al SCT reasignado por el DS 018-2021-EM se le aplica su FAXC al costo, al COyM y al CMA; sin FAXC,
    hueco; y su fórmula de actualización es la de su proceso (28.6)."""
    T = _t()
    assert T.con_faxc(100, {'id': 'r', 'reasignada_ds_018_2021': True, 'faxc': 0.9}, 'CMA')[0] == pytest.approx(90)
    v, causa = T.con_faxc(100, {'id': 'r', 'reasignada_ds_018_2021': True}, 'COyM')
    assert v is None and 'FAXC' in causa
    assert T.con_faxc(100, {'id': 'n'}, 'CMA')[0] == 100
    entrada = _entrada()
    entrada['elementos'][3] = {**entrada['elementos'][3], 'reasignada_ds_018_2021': True, 'faxc': 0.5}
    con = _est().estudiar_tarifas(entrada, registro, FECHA)
    assert con['costos']['TR1']['costo'] == pytest.approx(estudio['costos']['TR1']['costo'] * 0.5)
    assert any(h['paso'] == '28.6' and h['elemento'] == 'TR1' for h in con['huecos'])


def test_107_rf96_prorrateo_desagregacion_doble_terna_y_subterranea(registro, estudio):
    """107:RF-96 — comunes, centro de control y telecomunicaciones prorrateados entre los elementos nuevos de la SET
    nueva por su costo, sin la celda de acoplamiento (16.1.1 a 16.1.3); MN/ME/Al/Cu (16.2); el factor de la doble terna
    con un circuito (16.5); los circuitos subterráneos por valor presente (16.6)."""
    T = _t()
    c = estudio['costos']
    # Base del prorrateo: CL1 100, CL2 300, TR1 1000 (la ACO no reparte) = 1400; comunes 140, cc 40, tel 20.
    assert c['CL2']['alicuotas'] == pytest.approx({'comunes': 30.0, 'centro_control': 300 / 1400 * 40,
                                                   'telecom': 300 / 1400 * 20})
    assert c['ACO']['alicuotas'] == {'comunes': 0.0, 'centro_control': 0.0, 'telecom': 0.0}
    assert c['ACO']['costo_total'] == 50
    assert sum(c['CL2']['componentes'].values()) == pytest.approx(c['CL2']['costo_total'])
    f = _r(registro, T.DOBLE_TERNA)['TA220P']
    assert f == pytest.approx(0.78195859) and c['L1']['factor'] == pytest.approx(f)
    assert c['L1']['costo'] == pytest.approx(50 * 10 * f)
    assert T.factor_doble_terna('TA220P', True, 2, {'TA220P': f})[0] == 1.0
    assert T.factor_doble_terna('ZZ', True, 1, {'TA220P': f})[0] is None
    s = T.comparar_subterranea(180, 100, 100, 5, TASA)
    assert s['elegida'] == 'desfasados' and s['circuitos_independientes']
    assert s['vp_desfasados'] == pytest.approx(100 + 100 / 1.12 ** 5)
    pr = T.prorratear([{'id': 'x', 'set': 'E', 'anio': 1, 'costo': 10, 'set_nueva': False}], {'E|1': {'c': 5}})
    assert pr['sin_repartir'] and 'existente' in pr['sin_repartir'][0]['causa']


def test_107_rf97_coym_sin_sstd_nacional_y_sumado(registro, estudio):
    """107:RF-97 — el SSTD sin COyM (17.1), el COyM de procedencia nacional (17.4) con el porcentaje del registro,
    junto a su costo en el F-305 (18.2) y sumado por titular, parte y año en el F-401 (18.3)."""
    T = _t()
    assert estudio['coym']['SD1']['coym'] is None and '17.1' in estudio['coym']['SD1']['causa']
    tr = estudio['coym']['TR1']
    assert tr['procedencia'] == 'MN' and tr['coym'] == pytest.approx(estudio['costos']['TR1']['costo_total']
                                                                     * tr['pct'] / 100)
    f305 = {x['codigo']: x for x in estudio['formatos']['F-305']['filas']}
    assert f305['TR1']['coym'] == pytest.approx(tr['coym']) and f305['TR1']['costo_total'] > 0
    f401 = estudio['formatos']['F-401']['filas']
    esperado = sum(estudio['coym'][e]['coym'] for e in ('CL1', 'CL2', 'ACO'))
    fila = next(x for x in f401 if x['titular'] == 'T-A' and x['parte'] == 'AT' and x['anio'] == 2027)
    assert fila['coym'] == pytest.approx(esperado)
    assert T.sumar([{'k': 1, 'v': 2}, {'k': 1, 'v': 3}, {'k': 2, 'v': None}], ('k',), 'v') == {(1,): 5.0}


def test_107_rf98_sistema_equivalente_exclusiones_y_ponderacion(registro, estudio):
    """107:RF-98 — los retiros de cada parte del 19.5, la agrupación del 19.6, la exclusión del 19.8 y del 19.2, la
    ponderación de los años y sistemas (19.4, 19.7) y la barra de referencia de menor precio (19.1)."""
    T = _t()
    r = T.retiros({'DMT': 40, 'DAT_A': 5, 'DAT_B': 3, 'DMAT_B': 2}, {'MAT/AT': 0.6, 'AT': 0.4, 'AT/MT': 0.8})
    assert r == pytest.approx({'AT/MT': 40, 'AT': 43.8, 'MAT/AT': 49.2, 'MAT': 51.8})
    ag = _r(registro, T.AGRUPACION)
    assert T.parte_de_transformador(['MAT', 'MT'], ag) == 'AT/MT'
    assert T.parte_de_transformador(['AT', 'MAT'], ag) == 'MAT/AT'
    # 107:RF-350: dos devanados en media son la misma relación que uno.
    assert T.parte_de_transformador(['AT', 'MT', 'MT'], ag) == 'AT/MT' and T.parte_de_transformador(['MT', 'MT'], ag) is None
    ex = _r(registro, T.EXCLUSION_FPMD)
    assert not T.incluido_en_fpmd({'tipo_sistema': 'SSTG'}, ex)[0]
    assert not T.incluido_en_fpmd({'tipo_sistema': 'SCTPI', 'asignado': 'generacion'}, ex)[0]
    assert not T.incluido_en_fpmd({'tipo_sistema': 'SCTPI', 'entre_barras_con_precio': True}, ex)[0]
    assert not T.incluido_en_fpmd({'tipo_sistema': 'SCTPI'}, ex, {'demanda_pct': 0})[0]
    assert T.ponderar({1: 1.01, 2: 1.03}, {1: 1, 2: 3}) == pytest.approx(1.025)
    assert estudio['barra_referencia']['id'] == 'BR2'
    area = estudio['fpmd']['area']['fpmdp']
    assert set(area) == set(T.PARTES) and area['AT/MT'] == pytest.approx(1 + 0.8 / 40)


def test_107_rf99_fpmdp_y_fpmde(registro, estudio):
    """107:RF-99 — FPMdP = 1 + p/P con el flujo coincidente (20.3) y FPMdE = 1 + p·fperd/fcarga con el de la máxima y
    el FC = E/(Pmax·T) de la proyección (21.2, 21.3)."""
    T = _t()
    assert T.fpmdp(2, 100) == pytest.approx(1.02)
    a = _r(registro, 'pit.factor_perdidas')
    assert T.fpmde(0.05, 0.5, a) == pytest.approx(1 + 0.05 * (0.3 * 0.5 + 0.7 * 0.25) / 0.5)
    fila = estudio['fpmd']['sistemas']['SIS-1']['anios'][2027]
    fc = 300000 / (54 * 8760)
    assert fila['factor_carga'] == pytest.approx(fc)
    p_pu = 0.9 / 44
    assert fila['fpmde']['AT/MT'] == pytest.approx(1 + p_pu * (0.3 * fc + 0.7 * fc ** 2) / fc)
    assert fila['fpmdp']['MAT'] == pytest.approx(1 + 0.5 / fila['retiros_coincidente']['MAT'])


def test_107_rf100_ingreso_tarifario(registro, estudio):
    """107:RF-100 — el IT de L1 (MAT, entre barras con precio, asignado a la demanda) es P2·Pr2 − P1·Pr1 cada mes y su
    total a fin de año con la tasa mensual; un elemento de AT no tiene IT."""
    T = _t()
    it = estudio['it']['L1']
    assert it['aplica'] and it['it_potencia'][0] == pytest.approx(49.5 * 1.05 - 50 * 1.0)
    tm = (1 + TASA) ** (1 / 12) - 1
    assert it['anualizado_potencia'] == pytest.approx(sum(it['it_potencia'][0] * (1 + tm) ** (12 - j)
                                                          for j in range(1, 13)))
    assert not T.ingreso_tarifario({'parte': 'AT', 'entre_barras_con_precio': True}, [], TASA)['aplica']
    assert estudio['formatos']['F-511']['filas'][0]['elemento'] == 'L1'


def test_107_rf101_energia_mensual_y_su_valor_presente(estudio):
    """107:RF-101 — los Feei suman 1 y el mes sin dato toma el del siguiente (23.2); la energía mensual por parte
    (23.1) y su VP con la tasa mensual (23.3)."""
    T = _t()
    fee, avisos = T.factores_estacionales([10, None, 30, 20, 10, 10, 10, 10, 10, 10, 10, 10])
    assert sum(fee) == pytest.approx(1) and fee[1] == fee[2] and 'mes 2' in avisos[0]
    en = estudio['energia']
    assert len(en['mensual_mwh']['AT/MT']) == 48
    assert sum(en['mensual_mwh']['AT/MT'][:12]) == pytest.approx(200000)
    assert en['vp_mwh']['AT/MT'] == pytest.approx(T.vp_mensual(en['mensual_mwh']['AT/MT'], TASA))
    with pytest.raises(Exception, match='12'):
        T.factores_estacionales([1, 2])


def test_107_rf102_cma_por_elemento_en_dolares_y_soles(registro, estudio):
    """107:RF-102 — CMA = CI·frc(12 %, 30) + COyM (24.2), preliminar sin Acta (24.9), con coeficientes (24.7) y en
    soles con el tipo de cambio (24.6); el SSTD no se recalcula."""
    T = _t()
    from convertersmartgrid.dominio.util import frc
    c = estudio['cma']['TR1']
    esperado = estudio['costos']['TR1']['costo_total'] * frc(0.12, 30) + estudio['coym']['TR1']['coym']
    assert c['cma'] == pytest.approx(esperado) and c['preliminar']
    assert c['soles'] == pytest.approx(esperado * 3.5)
    assert sum(c['coeficientes'].values()) == pytest.approx(1)
    assert estudio['cma']['SD1']['cma'] is None
    assert T.a_soles(10, None)[0] is None


def test_107_rf103_actualizacion_bajas_y_cma_del_area(estudio):
    """107:RF-103 — el CMA actualizado con su FA (24.3); la baja se deduce actualizada con la fórmula del SSTD (24.4,
    24.1.7); el CMA del área con solo lo validado y lo del plan anterior en servicio sin liquidar (24.8, 24.10)."""
    T = _t()
    assert T.actualizar(10, 1.2)[0] == pytest.approx(12) and T.actualizar(10, None)[0] is None
    t = estudio['cma_titulares']['T-A']
    assert t['deducido_por_bajas'] == pytest.approx(11)
    a = estudio['cma_area']
    assert a['cma'] == pytest.approx(70 + 10 + 4 - 2) and a['incluidos'] == ['X1', 'X3', 'X4']
    assert [x['elemento'] for x in a['fuera']] == ['X2']


def test_107_rf104_peaje_unitario_y_acumulado(estudio):
    """107:RF-104 — PU = VP(CMA − IT) / VP(energía) a 4 años en ctm S/./kWh por parte, por titular y del área (25.1,
    25.2), y el acumulado MAT, AT, MT (26.1)."""
    T = _t()
    pu = T.peaje_unitario([100.0] * 4, [10.0] * 48, TASA, 4)
    tm = (1 + TASA) ** (1 / 12) - 1
    vp_c = sum(100 / 1.12 ** i for i in range(1, 5))
    vp_e = sum(10 / (1 + tm) ** j for j in range(1, 49))
    assert pu['pu'] == pytest.approx(vp_c / vp_e * 0.1)
    assert T.peaje_acumulado({'MAT': 1, 'MAT/AT': 2, 'AT': 3, 'AT/MT': 4}) == {'MAT': 1, 'AT': 6, 'MT': 10}
    p = estudio['peajes']
    assert set(p) == {'T-A', 'T-B', 'AREA'} and p['AREA']['pu']['AT']['pu'] > 0
    assert p['AREA']['pu']['AT']['pu'] == pytest.approx(p['T-A']['pu']['AT']['pu'] + p['T-B']['pu']['AT']['pu'])
    with pytest.raises(Exception, match='25.1'):
        T.peaje_unitario([1.0] * 3, [1.0] * 48, TASA, 4)


def test_107_rf105_compensacion_mensual(registro, estudio):
    """107:RF-105 — un monto por grupo de generadores (27.1), CM como pagos uniformes de 12 meses (27.3), repartido
    con los porcentajes del procedimiento (27.2), que tienen que sumar 100."""
    T = _t()
    tm = (1 + TASA) ** (1 / 12) - 1
    assert T.compensacion_mensual(120, TASA, 12) == pytest.approx(120 * tm / (1 - (1 + tm) ** -12))
    g = estudio['compensaciones']['GG-1']
    assert g['asignacion']['G-1'] == pytest.approx(g['cm'] * 0.6) and g['cm'] > 0
    with pytest.raises(Exception, match='27.2'):
        T.asignar_compensacion({'g': {'cma_generacion': [1.0], 'porcentajes': {'a': 50}}}, TASA, 12)


def test_107_rf106_formulas_de_actualizacion(registro, estudio):
    """107:RF-106 — coeficientes a, b, c y d como cociente de cada componente (28.4), FA con los índices (28.3), una
    fórmula por elemento SCT y una por generador SSTG (28.1); sin un índice, el FA no se calcula."""
    T = _t()
    formula = _r(registro, T.FORMULA)
    coef = T.coeficientes({'MN': 40, 'ME': 40, 'Al': 10, 'Cu': 10}, formula)
    assert coef == pytest.approx({'a': 0.4, 'b': 0.4, 'c': 0.1, 'd': 0.1})
    fa, faltan = T.factor_actualizacion(coef, {'TC': (3.6, 3.5), 'IPM': (110, 100), 'Pc': (420, 400),
                                               'Pal': (2600, 2500)}, formula)
    assert fa == pytest.approx(0.4 * 3.6 / 3.5 + 0.4 * 1.1 + 0.1 * 1.05 + 0.1 * 1.04) and not faltan
    assert T.factor_actualizacion(coef, {'TC': (3.6, 3.5)}, formula) == (None, ['IPM', 'Pc', 'Pal'])
    assert 'TR1' in estudio['formulas']['SCT'] and 'G-1' in estudio['formulas']['SSTG']


def test_107_rf107_estudio_en_el_orden_del_grafico_2(estudio):
    """107:RF-107 — el estudio sigue el 5.11.1 a 5.11.5, trae lo del 5.10 y los huecos con su paso; el existente sin
    Acta validada no se costea (5.11.2)."""
    _est()
    assert [s[:6] for s in estudio['secuencia']] == ['5.11.1', '5.11.2', '5.11.3', '5.11.4', '5.11.5']
    for k in ('asignacion', 'costos', 'coym', 'fpmd', 'it', 'cma', 'peajes', 'compensaciones', 'formulas',
              'resumen_ejecutivo'):
        assert estudio[k], k
    assert 'Peaje acumulado' in ' '.join(estudio['resumen_ejecutivo'])
    entrada = _entrada()
    entrada['elementos'][5] = {**entrada['elementos'][5], 'acta_alta_validada': False}
    entrada.pop('tipo_cambio')
    sin = _est().estudiar_tarifas(entrada, cargar_registro(NORMATIVA), FECHA)
    pasos = {h['paso'] for h in sin['huecos']}
    assert {'5.11.2', '24.6', '25.1'} <= pasos and sin['peajes'] is None and sin['cma']['TR1']['cma'] is not None


def test_107_rf108_contenido_de_los_formatos(estudio):
    """107:RF-108 — cada formato del Título IV del estudio con su tabla y su artículo; F-510 con cuatro decimales."""
    E = _est()
    f = estudio['formatos']
    assert set(f) == set(E.FORMATOS_TARIFAS)
    vacios = sorted(c for c, d in f.items() if not d['filas'])
    assert vacios == [], vacios
    assert all(d['articulo'] for d in f.values())
    for x in f['F-510']['filas']:
        if x['fpmdp'] is not None:
            assert round(x['fpmdp'], 4) == x['fpmdp']
    lineas = {x['codigo']: x for x in f['F-301']['filas']}
    assert set(lineas) == {'L1', 'SD1', 'SG1'} and lineas['L1']['factor'] < 1 == lineas['SD1']['factor']


def test_107_rf109_perdidas_por_elemento_del_motor_abierto():
    """107:RF-109 — el flujo de pandapower da las pérdidas de cada línea y transformador, que suman las totales, y la
    potencia en sus dos extremos; sumadas por parte del sistema equivalente con la parte de cada elemento. El nivel de
    tensión es el de la definición 29.2 (AT desde 30 kV y por debajo de 138 kV), no la lista de tensiones del 12.1.1:
    una red de 69/10 kV tiene todas sus líneas de 69 kV y sus transformadores con su parte."""
    pytest.importorskip('pandapower')
    from datos_pit import perfil_a
    from convertersmartgrid.adaptadores.pit.red_pandapower import calcular
    from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
    from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
    T = _t()
    assert hasattr(T, 'NIVELES_TENSION'), 'falta la regla de los niveles de tensión del 29.2'
    registro = cargar_registro(NORMATIVA)
    niveles = registro.regla(T.NIVELES_TENSION, FECHA).regla.valor
    assert [T.nivel_de_tension(v, niveles) for v in (500, 220, 138, 69, 66, 30, 29.9, 22.9, 1, 0.38)] == [
        'MAT', 'MAT', 'MAT', 'AT', 'AT', 'AT', 'MT', 'MT', 'BT', 'BT']
    caso = perfil_a(33)  # 69/10 kV: 69 kV no está en la lista del 12.1.1 y es AT por el 29.2
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    r = calcular(red, {f'B-{s}-MT': (1.0, 0.3) for s in caso['pistas']['sets']})
    assert r.converge
    perdidas = getattr(r, 'perdidas_elemento', None)
    assert perdidas, 'el flujo no da las pérdidas de cada elemento'
    assert sum(perdidas.values()) == pytest.approx(r.perdidas_mw)
    for e, (envio, llegada) in r.extremos.items():
        assert envio - llegada == pytest.approx(perdidas[e], abs=1e-6), e
    ag = registro.regla(T.AGRUPACION, FECHA).regla.valor
    E = _est()
    partes = {e['id']: E.parte_del_elemento(e, niveles, ag, red)[0] for t in ('linea', 'trafo2', 'trafo3')
              for e in red.de_tipo(t)}
    sin_parte = [e['id'] for t in ('linea', 'trafo2', 'trafo3') for e in red.de_tipo(t)
                 if max(float(e.get(k) or 0) for k in ('kv', 'vn_hv_kv')) >= 30 and partes[e['id']] is None]
    assert not sin_parte, f'elementos de AT sin parte: {sin_parte}'
    assert {'AT', 'AT/MT'} <= set(partes.values())
    por_parte = E.perdidas_por_parte(perdidas, partes)
    con_parte = sum(v for k, v in perdidas.items() if partes.get(k))
    assert sum(por_parte.values()) == pytest.approx(con_parte) and con_parte > 0


def test_107_rf90_reglas_de_tarifas_citadas_en_la_copia_oficial(registro):
    """107:RF-90 a RF-106 — cada regla de ``rcd_217_2013_tarifas.json`` cita literal, página y líneas de la copia de
    texto de la norma: la cita es la de los numerales del registro de artículos, y con la copia oficial
    (CSG_FUENTES_NORMATIVAS) cada numeral está en esas líneas."""
    ruta = NORMATIVA / 'rcd_217_2013_tarifas.json'
    assert ruta.is_file(), 'faltan las reglas de tarifas en el registro normativo'
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    por_lineas: dict[str, list[str]] = {}
    for a in json.loads((NORMATIVA / 'rcd_217_2013_articulos.json').read_text(encoding='utf-8'))['reglas']:
        por_lineas.setdefault(a['lineas'], []).append(a['cita_literal'])
    piezas = {}
    for r in datos['reglas']:
        assert r['pagina'] and r['lineas'] and r['cita_literal'], r['clave']
        assert registro.regla(r['clave'], FECHA).norma.acto == 'RCD 217-2013-OS/CD'
        # La cita es, en orden, la de cada numeral de sus líneas en el registro de artículos: nada añadido.
        tramos = r['lineas'].split(', ')
        elegidas = [next((c for c in por_lineas.get(t, ()) if c in r['cita_literal']), None) for t in tramos]
        assert None not in elegidas and ' '.join(elegidas) == r['cita_literal'], r['clave']
        piezas[r['clave']] = dict(zip(tramos, elegidas))
    base = os.environ.get('CSG_FUENTES_NORMATIVAS')
    if not base:
        pytest.skip('CSG_FUENTES_NORMATIVAS no está: la copia oficial está fuera de git')
    norma = registro.norma('RCD 217-2013-OS/CD')
    copia = Path(base) / norma.fichero_local
    if not copia.is_file():
        pytest.skip(f'falta la copia de texto {copia}: póngala en la carpeta de fuentes normativas')
    assert hashlib.sha256(copia.read_bytes()).hexdigest() == norma.sha256_texto, 'la copia no es la registrada'
    texto = copia.read_text(encoding='utf-8').splitlines()
    plano = lambda s: ''.join(s.split())  # noqa: E731 - la copia corta las palabras al final de línea
    for r in datos['reglas']:
        for tramo in r['lineas'].split(', '):
            desde, hasta = (int(x) for x in tramo.split('-'))
            bloque = plano(' '.join(texto[desde - 1:hasta]))
            assert plano(piezas[r['clave']][tramo])[:60] in bloque, (r['clave'], tramo)

def _ft():
    return _modulo('convertersmartgrid.adaptadores.pit.formatos_tarifas')


def _llenar(registro, estudio, entrada=None):
    from convertersmartgrid.adaptadores.pit import llenado
    assert hasattr(llenado, 'llenar_formatos_de_tarifas'), 'llenado no llena los formatos de tarifas'
    return llenado.llenar_formatos_de_tarifas(
        registro, {'fuente': {'nombre': 'estudio_sintetico', 'huella': 'f' * 64}, 'estudio': estudio,
                   'entrada': entrada or _entrada()}, FECHA)


def test_107_rf108_formatos_celda_a_celda_en_la_plantilla_oficial(registro, estudio):
    """107:RF-108 — F-301 a F-306, F-401 y F-501 a F-523 se escriben celda a celda en su plantilla transcrita: cada
    valor en la celda de su sección, con su traza; los rótulos de ejemplo que sobran se vacían; una hoja por año o
    por titular; las filas que faltan se insertan; las sombreadas no se escriben, y lo que no llega es un hueco con su
    motivo."""
    E = _est()
    ft = _ft()
    assert set(ft.CONSTRUCTORES) == set(E.FORMATOS_TARIFAS)
    r = _llenar(registro, estudio)
    assert [f['codigo'] for f in r['formatos']] == list(ft.CONSTRUCTORES)
    v = {c['celda']: c for c in r['celdas']}
    valor = lambda celda: v[celda]['valor']  # noqa: E731
    c = estudio['costos']
    # F-301: la línea L1 en su fila, con el valor total y el TOTAL del área; el TOTAL de la plantilla (A26) se vacía.
    fila = next(k[len('F-301!B'):] for k, x in v.items() if k.startswith('F-301!B') and x['valor'] == 'L1')
    assert valor(f'F-301!T{fila}') == round(c['L1']['costo_total'], 2) and valor(f'F-301!J{fila}') == 'TA220P-X'
    assert valor('F-301!A13') == 'TOTAL' and valor('F-301!T13') == pytest.approx(
        round(sum(c[i]['costo_total'] for i in ('L1', 'SD1', 'SG1')), 2))
    assert valor('F-301!A26') is None and v['F-301!A26']['traza']['motivo']
    assert valor('F-301!B4') == 'AD-SINT'
    # F-305: nivel (29.2) y parte de cada elemento; F-510 con cuatro decimales.
    fila = next(k[len('F-305!C'):] for k, x in v.items() if k.startswith('F-305!C') and x['valor'] == 'TR1')
    assert (valor(f'F-305!H{fila}'), valor(f'F-305!I{fila}'), valor(f'F-305!J{fila}')) == ('60/10', 'AT', 'AT/MT')
    assert valor('F-510!C8') == round(estudio['fpmd']['area']['fpmdp']['MAT'], 4) and valor('F-510!B8') == 'FPMdP'
    # F-302 por titular y año; el total de la SET; lo que no viene desagregado queda vacío con su motivo (16.2).
    assert (valor('F-302!B6'), valor('F-302!J6')) == ('T-A', 2027)
    total = next(k for k, x in v.items() if k.startswith('F-302!A') and x['valor'] == 'TOTAL SUBESTACIÓN')
    assert valor(total.replace('!A', '!X')) == pytest.approx(round(sum(c[i]['costo_total'] for i in
                                                                       ('CL1', 'CL2', 'ACO', 'TR1')), 2))
    assert valor('F-302!H14') is None and '16.2' in v['F-302!H14']['traza']['motivo']
    # F-306: dos titulares y el total del SER, mes a mes en los 4 años: no caben y se insertan filas.
    ins = r['resultados']['F-306']['insertar_en']
    assert ins and ins[0]['fila'] == 65 and valor('F-306!A6') == 'Titular T-A'
    # F-503 una hoja por año del periodo; F-516 la compensación en soles con el tipo de cambio.
    copias = r['resultados']['F-503']['hojas_a_copiar']
    assert [x['a'] for x in copias] == ['F-503 (2)', 'F-503 (3)', 'F-503 (4)'] and valor('F-503 (4)!B3') == 2030
    assert valor('F-516!B8') == 'GG-1' and valor('F-516!H8') == round(estudio['compensaciones']['GG-1']['cm'] * 3.5)
    # F-518: el VP de la anualidad y del COyM va en celdas sombreadas: no se escribe.
    assert ('F-518!B17' not in v or v['F-518!B17']['valor'] is None) and not r['resultados']['F-518']['avisos']
    assert valor('F-518!A19') == 'Total' and valor('F-518!B19') is not None
    # F-501 sin la energía por sistema y nivel: hueco nombrado, nunca supuesto.
    assert any('energia_mensual_representativa' in h['causa'] for h in r['resultados']['F-501']['huecos'])
    for x in r['celdas']:
        assert all(x['traza'].get(k) for k in ('fuente', 'calculo', 'motor', 'regla')), x['id']
        assert x['valor'] is not None or x.get('no_llenar') or x['traza'].get('motivo'), x['id']
    # Si la plantilla cambia, el mapeo lo dice en vez de escribir en otra celda.
    from convertersmartgrid.adaptadores.pit.plantillas import cargar_mapeo
    from convertersmartgrid.dominio.pit import PitError
    mapeo = cargar_mapeo()
    mapeo['formatos']['F-301']['zonas'][0]['comprobar'][0][2] = 'OTRO RÓTULO'
    with pytest.raises(PitError, match='F-301'):
        ft.mapeador('F-301')(registro, {'fuente': {'nombre': 'x', 'huella': 'h'}, 'estudio': estudio,
                                        'entrada': _entrada(), 'mapeo': mapeo}, FECHA)


def test_107_rf108_formatos_registrados_y_en_el_expediente(tmp_path, registro):
    """107:RF-108 — los 30 formatos están en ``llenado.MAPEADORES`` con la fuente del estudio y en
    ``config/pit_mapeo_formatos.json`` con sus zonas; ``armar_expediente`` con la entrada de tarifas emite sus celdas
    en los cuadros del expediente y devuelve los huecos de cada formato."""
    ft = _ft()
    from convertersmartgrid.adaptadores.pit.llenado import MAPEADORES
    from convertersmartgrid.adaptadores.pit.plantillas import cargar_mapeo
    mapeo = cargar_mapeo()
    for codigo in ft.CONSTRUCTORES:
        assert MAPEADORES[codigo][0] == ft.FUENTE, codigo
        assert mapeo['formatos'][codigo]['zonas'], codigo
    from test_pit_armado import _armar, _caso
    x = _caso(tmp_path)
    r = _armar(x, tarifas=_entrada(), fecha_apertura=FECHA)
    assert set(r['tarifas']['formatos']) == set(ft.CONSTRUCTORES)
    cuadros = json.loads(Path(r['salidas']['cuadros']).read_text(encoding='utf-8'))
    assert set(ft.CONSTRUCTORES) <= {c['cuadro'] for c in cuadros}
    assert any(c['celda'] == 'F-510!C8' and c['valor'] is not None for c in cuadros)


def test_107_rf118_una_sola_regla_del_nivel_de_tension_del_29_2():
    """107:RF-118, 107:RF-98 — el diagnóstico, los formatos y las tarifas clasifican con la misma regla del 29.2 y la
    misma función: el 2026-12-08 había tres copias en el registro con tres formas distintas, y una podía cambiar sin
    las otras."""
    from convertersmartgrid.dominio.pit import norma, presentacion
    T = _t()
    registro = cargar_registro(NORMATIVA)
    reglas = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(Path(NORMATIVA).glob('*.json'))]
    copias = [r['clave'] for d in reglas if isinstance(d, dict) for r in d.get('reglas') or ()
              if isinstance(r, dict) and str(r.get('clave')).startswith(('pit.niveles_tension_rangos',
                                                                     'pit.tarifas.niveles_tension',
                                                                     'pit.diagnostico.niveles_tension'))]
    assert copias == [norma.NIVELES_29_2], copias
    assert T.NIVELES_TENSION == norma.NIVELES_29_2
    for kv, nivel in ((138, 'MAT'), (66, 'AT'), (30, 'AT'), (22.9, 'MT'), (0.38, 'BT'), (200, None)):
        assert presentacion.nivel_por_rango(kv, registro, FECHA) == nivel
        assert T.nivel_de_tension(kv, registro.regla(T.NIVELES_TENSION, FECHA).regla.valor) == nivel
"""Spec 107, RF-313 a RF-317 — la reserva compartida de transformadores calculada sobre la red del plan. Redes, nombres y
cifras inventados; las reglas, las del registro real."""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from convertersmartgrid.adaptadores.pit import reserva_transformadores as rt
from convertersmartgrid.adaptadores.pit.red_pandapower import calcular
from convertersmartgrid.aplicacion.modulos_estandar import (
    ModuloDeObra,
    ModuloFueraDeCatalogo,
)
from convertersmartgrid.aplicacion.pit.red_area import RedArea
from convertersmartgrid.dominio.pit.ambito import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
DOC = {'documento': 'Estudio sintético', 'pagina': '1'}
ANIOS = range(2031, 2041)


def _declarado(tasa=(0.01, 0.02), **otros):
    return {'parametros': {'tasa_falla_grave': {'valor': list(tasa), **DOC}, 'horas_reposicion': {'valor': 3000, **DOC},
                           'horas_instalacion': {'valor': 5, **DOC}, 'costo_racionamiento_usd_mwh': {'valor': 700, **DOC}}, **otros}


def _red(trafos):
    """Una barra de 66 kV con los transformadores pedidos: (nombre, SET, MVA, kV secundario)."""
    red = RedArea('Z')
    poner = lambda e: red.elementos.setdefault(e['tipo'], []).append(e)
    poner({'id': 'B66', 'tipo': 'barra', 'nombre': 'B66', 'kv': 66.0})
    poner({'id': 'G', 'tipo': 'red_externa', 'barra': 'B66', 'vm_pu': 1.0})
    for nombre, set_, mva, kv in trafos:
        if set_ not in red.ids():
            poner({'id': set_, 'tipo': 'barra', 'nombre': set_, 'kv': kv, 'set': set_, 'rol': 'carga'})
        poner({'id': nombre, 'tipo': 'trafo2', 'nombre': nombre, 'hv': 'B66', 'lv': set_, 'sn_mva': mva, 'vn_hv_kv': 66.0, 'vn_lv_kv': kv,
               'vk_percent': 9.0, 'vkr_percent': 0.5, 'pfe_kw': 10.0, 'i0_percent': 0.2, 'titular': 'T1'})
    return red


class _Catalogo:
    """Módulos de 10, 20 y 40 MVA; uno mayor no existe."""

    def para(self, tipo, *, kv=None, sn_mva=None, devanados=None):
        for s in (10.0, 20.0, 40.0):
            if s >= sn_mva:
                return ModuloDeObra(tipo, f'TP-{s:.0f}', 'transmision', sn_mva=s, devanados=devanados)
        raise ModuloFueraDeCatalogo(f'sin módulo de {sn_mva} MVA')


@pytest.fixture
def calcula(monkeypatch):
    registro = cargar_registro(RAIZ / 'config' / 'normativa')

    def hacer(red, cargas, declarado=None, costo=20_000.0, redes=None):
        monkeypatch.setattr(rt, 'inversion_de_cambios',
                            lambda cs, _t: ({'USD': costo * float(cs[0]['costo']['codigo'].split('-')[1])}, {}, []))
        return rt.calcular_reserva(declarado or _declarado(), area='Z', redes=redes or {a: red for a in (2031, 2040)},
                                   demanda={a: cargas for a in (2031, 2040)}, factor_carga=dict.fromkeys(ANIOS, 0.6),
                                   catalogo=_Catalogo(), tablas={}, registro=registro)
    return hacer


def _pns(red, cargas, eid):
    return rt.pns_del_transformador(red, cargas, eid, calcular(red, cargas))


def test_107_rf313_solo_deja_de_servirse_lo_que_el_otro_no_lleva():
    """107:RF-313 — el único de su SET deja toda su carga; con otro en paralelo, solo lo que pasa de su capacidad."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T2', 'S1', 10.0, 13.2), ('T3', 'S2', 20.0, 13.2)])
    cargas = {'S1': (14.0, 0.0), 'S2': (9.0, 2.0)}
    assert _pns(red, cargas, 'T3') == (pytest.approx(9.0), 'flujo')
    mw, como = _pns(red, cargas, 'T1')
    assert como == 'flujo' and mw == pytest.approx(4.0, abs=0.35)
    assert _pns(red, cargas, 'T2')[0] == 0


def test_107_rf313_sin_flujo_sale_del_balance_y_se_dice():
    """107:RF-313 — si con la red del plan no hay solución, cuenta la carga de sus barras menos la capacidad de los otros."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T2', 'S1', 10.0, 13.2)])
    mw, como = rt.pns_del_transformador(red, {'S1': (14.0, 0.0)}, 'T1', NS(converge=False))
    assert mw == pytest.approx(4.0) and 'balance' in como


def test_107_rf313_la_carga_trasladada_cuenta_donde_llega():
    """107:RF-313 — la PNS ve la demanda después de los traslados del plan."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T3', 'S2', 20.0, 13.2)])
    red.elementos['traslado'] = [{'id': 'x', 'tipo': 'traslado', 'desde': 'S1', 'hasta': 'S2', 'fraccion': 0.5}]
    assert _pns(red, {'S1': (10.0, 0.0)}, 'T3')[0] == pytest.approx(5.0)


def test_107_rf314_la_reserva_ocupada_no_evita_nada():
    """107:RF-314 — dos equipos iguales evitan menos del doble que uno: mientras repone uno, el otro no la tiene."""
    p = rt.leer_parametros(_declarado())
    uno, dos = rt.energia_evitada([[10.0]], 0.01, p)[0], rt.energia_evitada([[10.0], [10.0]], 0.01, p)[0]
    assert uno == pytest.approx(10 * 0.01 * 2995 / (1 + 0.01 * 3000 / 8760))
    assert uno < dos < 2 * uno and rt.energia_evitada([], 0.01, p) == []


@pytest.mark.parametrize('clave', rt.PARAMETROS)
def test_107_rf314_un_parametro_sin_documento_no_entra(clave):
    """107:RF-314 — cada parámetro lleva su documento y su página."""
    d = _declarado()
    d['parametros'][clave].pop('pagina')
    with pytest.raises(PitError, match=clave):
        rt.leer_parametros(d)


def test_107_rf315_cubre_igual_o_menor_con_sus_mismos_niveles():
    """107:RF-315 — una de tres devanados vale para uno de dos de sus niveles, y nunca para uno mayor."""
    r = {'kv': (60.0, 22.9, 10.0), 'mva': 25.0}
    assert rt._cubre(r, {'kv': (58.0, 10.0), 'mva': 25.0}) and rt._cubre(r, {'kv': (62.0, 22.9), 'mva': 9.0})
    assert not rt._cubre(r, {'kv': (60.0, 10.0), 'mva': 30.0}) and not rt._cubre(r, {'kv': (60.0, 33.0), 'mva': 9.0})
    assert not rt._cubre({'kv': (60.0, 10.0), 'mva': 25.0}, {'kv': (60.0, 22.9, 10.0), 'mva': 9.0})


def test_107_rf315_la_existente_descuenta_lo_que_ya_cubre(calcula):
    """107:RF-315 — con una reserva que ya sirve para todos, no se compra otra."""
    red, cargas = _red([('T1', 'S1', 20.0, 13.2)]), {'S1': (15.0, 0.0)}
    sin = calcula(red, cargas)
    assert [e['atiende'] for e in sin['elegidas']] == [['T1']] and sin['elegidas'][0]['set'] == 'S1' and sin['inversion_usd'] == 400_000
    con = calcula(red, cargas, _declarado(existentes=[{'nombre': 'R', 'kv': [66, 13.2], 'mva': 20, 'fuente': DOC}]))
    assert con['elegidas'] == [] and con['reservas'] == [{'nombre': 'R', 'set': None, 'mva': 20.0, 'existente': True, 'atiende': ['T1']}]


def test_107_rf316_una_por_cada_grupo_que_no_comparte_niveles(calcula):
    """107:RF-316 — dos niveles distintos piden dos reservas; el que no pierde carga no pide ninguna."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T2', 'S2', 20.0, 33.0), ('T3', 'S3', 20.0, 22.9)])
    r = calcula(red, {'S1': (15.0, 0.0), 'S2': (14.0, 0.0)})
    assert sorted(e['atiende'][0] for e in r['elegidas']) == ['T1', 'T2']


def test_107_rf316_lo_que_solo_conviene_con_la_tasa_alta_no_es_firme(calcula):
    """107:RF-316 — con el extremo bajo no supera el beneficio/costo: se nombra y no se elige."""
    red, cargas = _red([('T1', 'S1', 20.0, 13.2)]), {'S1': (3.0, 0.0)}
    r = calcula(red, cargas, _declarado(tasa=(0.001, 0.05)))
    assert not r['elegidas'] and any('no es firme' in a for a in r['avisos'])
    assert not any('no es firme' in a for a in calcula(red, cargas, _declarado(tasa=(0.05, 0.05)))['avisos'])


def test_107_rf313_uno_que_entra_despues_no_cuenta_antes(calcula):
    """107:RF-313 — la PNS de un equipo que entra en el último año es cero en el primero."""
    antes, luego = _red([('T1', 'S1', 20.0, 13.2)]), _red([('T1', 'S1', 20.0, 13.2), ('T9', 'S9', 20.0, 13.2)])
    r = calcula(None, {'S1': (15.0, 0.0)}, redes={2031: antes, 2040: luego})
    assert {t['nombre']: t['pns_mw'][2031] for t in r['transformadores']}['T9'] == 0 and len(r['horizonte']) == 10


def test_107_rf313_los_de_mucha_tension_y_los_sin_modulo_se_nombran(calcula):
    """107:RF-313 — sobre el límite del registro van por criterios de demanda; sin módulo que lo cubra, se dice."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T8', 'S8', 90.0, 13.2)])
    grande = copy.deepcopy(red.elementos['trafo2'][0]) | {'id': 'TG', 'nombre': 'TG', 'vn_hv_kv': 220.0}
    red.elementos['trafo2'].append(grande)
    r = calcula(red, {'S1': (15.0, 0.0)})
    assert any(a.startswith('TG: 220 kV') for a in r['avisos']) and any(a.startswith('T8: sin reserva posible') for a in r['avisos'])
    assert 'TG' not in {t['nombre'] for t in r['transformadores']}


def test_107_rf313_el_horizonte_incompleto_no_se_extrapola(calcula):
    """107:RF-313 — la red del plan tiene que llegar al último año del horizonte del registro."""
    red = _red([('T1', 'S1', 20.0, 13.2)])
    with pytest.raises(PitError, match='la red del plan, a 2031'):
        calcula(red, {'S1': (15.0, 0.0)}, redes={2031: red})


def test_107_rf313_las_tablas_del_procedimiento_salen_llenas(calcula):
    """107:RF-313 — la Tabla 1 con la PNS de cada año y la 2 con la mayor, solo de los que pierden carga."""
    red = _red([('T1', 'S1', 20.0, 13.2), ('T3', 'S3', 20.0, 13.2)])
    t = rt.tablas_calculadas(calcula(red, {'S1': (15.0, 0.0)}))
    columnas = cargar_registro(RAIZ / 'config' / 'normativa').regla('pit.reserva.formato.tabla_1', None).regla.valor['columnas']
    assert len(t['tabla_1']) == 1 and set(t['tabla_1'][0]) <= set(columnas) and t['tabla_1'][0]['PNS [MW/Año] Año10'] == 15.0
    assert [f['Subestación'] for f in t['tabla_2']] == ['S1']


def test_107_rf314_el_factor_de_carga_de_la_set_manda_sobre_el_del_area(calcula):
    """107:RF-314 — el declarado de su SET o de su equipo; los demás, el del área; y sin documento no entra."""
    red, cargas = _red([('T1', 'SET Norte', 20.0, 13.2), ('T2', 'SET Sur', 20.0, 13.2)]), {'SET Norte': (9.0, 0.0), 'SET Sur': (9.0, 0.0)}
    r = calcula(red, cargas, _declarado(factor_carga={'fuente': DOC, 'valores': {'Norte': 0.3}}))
    assert {t['nombre']: t['factor_carga'][2031] for t in r['transformadores']} == {'T1': 0.3, 'T2': 0.6}
    with pytest.raises(PitError, match='factor_carga'):
        calcula(red, cargas, _declarado(factor_carga={'valores': {'Norte': 0.3}}))

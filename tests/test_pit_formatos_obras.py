"""Los formatos del Sistema Eléctrico a Remunerar, F-201 a F-211, en su plantilla oficial (107:RF-158).

Antes salían como plantilla «sin mapeo»: ningún cálculo del planeamiento ni el programa de la alternativa elegida
llegaba a ellos. Las plantillas son las transcritas del registro normativo del repositorio; los datos son sintéticos.
"""
from __future__ import annotations

import importlib
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'
FUENTE = {'nombre': 'programa_sintetico.json', 'huella': 'c' * 64}


def _fo():
    """El módulo nuevo; sin él la prueba falla por su aserción, no por un error de importación (copia en rojo)."""
    assert importlib.util.find_spec('convertersmartgrid.adaptadores.pit.formatos_obras') is not None, \
        'falta formatos_obras'
    return importlib.import_module('convertersmartgrid.adaptadores.pit.formatos_obras')


@pytest.fixture(scope='module')
def registro():
    return cargar_registro(NORMATIVA)


def _celda(r, ref):
    hallada = [c for c in r['celdas'] if c['celda'] == ref and not c.get('limpiar')]
    assert hallada, f'sin la celda {ref}'
    return hallada[-1]


def _llenar(registro, codigo, datos):
    return _fo().CONSTRUCTORES[codigo](registro, {'fuente': FUENTE, 'area': 'AD-SINT', **datos}, None)


def test_107_rf158_f201_capacidad_optima_por_zona(registro):
    """107:RF-158 — F-201: cada potencia evaluada con su costo total y la óptima de la SET céntrica; la periférica sin
    evaluación sale vacía con su causa."""
    r = _llenar(registro, 'F-201', {'sistema': 'S1', 'criterios': {'centrica': ['f.u. 1,0']},
                                    'optimas': {'centrica': {'filas': [{'mva': 25.0, 'costo_total': 10.5},
                                                                       {'mva': 40.0, 'costo_total': 9.25}],
                                                             'optima_mva': 40.0}}})
    assert _celda(r, 'F-201!B4')['valor'] == 'AD-SINT' and _celda(r, 'F-201!A9')['valor'] == '- f.u. 1,0'
    assert _celda(r, 'F-201!A14')['valor'] == 25.0 and _celda(r, 'F-201!B15')['valor'] == 9.25
    assert _celda(r, 'F-201!B18')['valor'] == 40.0
    peri = _celda(r, 'F-201!B30')
    assert peri['valor'] is None and 'periferica' in peri['traza']['motivo']
    assert any(c['celda'] == 'F-201!A16' and c.get('limpiar') for c in r['celdas'])
    assert r['regla']['clave'] == 'pit.formato.F-201' and r['insertar_en'] == []


def test_107_rf158_f202_f203_por_devanado_con_totales_e_inserciones(registro):
    """107:RF-158 — F-202 y F-203: por SET la máxima demanda sin decimales, cada devanado, la potencia instalada y el
    factor de uso (por devanado con tres devanados); los totales de las SET AT/MT en las filas 50 y 51; lo que no cabe
    en el grupo se inserta y lo de abajo se desplaza."""
    fo = _fo()
    anios = range(31)
    cargab = [{'set': f'S{i}', 'trafo': 'T1', 'devanado': 'lv', 'capacidad_mva': 30.0,
               'demanda_mva': {a: 20.4 + a for a in anios}} for i in range(5)]
    r = _llenar(registro, 'F-202', {'cargabilidad': cargab, 'niveles': {f'S{i}': 'AT/MT' for i in range(5)},
                                    'sistemas': {f'S{i}': 'SIS' for i in range(5)}})
    assert _celda(r, 'F-202!C30')['valor'] == 'MAX. DEM.' and _celda(r, 'F-202!G30')['valor'] == 20
    assert _celda(r, 'F-202!G32')['valor'] == 30.0 and _celda(r, 'F-202!G33')['valor'] == pytest.approx(0.68)
    # 5 SET de 4 filas = 20 filas: caben justo en las 20 del grupo AT/MT (30 a 49); los totales quedan en 50 y 51.
    assert r['insertar_en'] == [] and _celda(r, 'F-202!G50')['valor'] == 102
    assert _celda(r, 'F-202!G51')['valor'] == 150.0
    assert any('supera su capacidad en el año 10' in a for a in r['avisos'])
    mas = _llenar(registro, 'F-202', {'cargabilidad': cargab + [dict(cargab[0], set='S5')],
                                      'niveles': {f'S{i}': 'AT/MT' for i in range(6)}})
    assert mas['insertar_en'] == [{'hoja': 'F-202', 'bloque': 'set_AT/MT', 'fila': 50, 'filas': 4}]
    assert _celda(mas, 'F-202!G54')['valor'] == 122 and _celda(mas, 'F-202!C50')['valor'] == 'MAX. DEM.'
    tres = [{'set': 'M', 'trafo': 'T3', 'devanado': d, 'capacidad_mva': c, 'demanda_mva': {a: c * 0.5 for a in anios}}
            for d, c in (('hv', 40.0), ('mv', 30.0), ('lv', 10.0))]
    r3 = _llenar(registro, 'F-203', {'cargabilidad': tres, 'niveles': {'M': 'MAT/AT'},
                                     'comentarios': {'M': 'rotación del T3'}})
    assert _celda(r3, 'F-203!G10')['valor'] == 20 and _celda(r3, 'F-203!G14')['valor'] == 40.0
    usos = [_celda(r3, f'F-203!C{f}')['valor'] for f in (15, 16, 17)]
    assert usos == ['FACTOR DE USO T3:hv', 'FACTOR DE USO T3:mv', 'FACTOR DE USO T3:lv']
    assert _celda(r3, 'F-203!AL15')['valor'] == 'rotación del T3'
    with pytest.raises(PitError, match='nivel'):
        _llenar(registro, 'F-202', {'cargabilidad': cargab})


def test_107_rf158_f204_f207_alimentadores_y_seccion(registro):
    """107:RF-158 — F-204: las cinco filas de cada SET por año; F-207: cada sección admisible con su VP y la óptima."""
    fo = _fo()
    pl = importlib.import_module('convertersmartgrid.adaptadores.pit.planeamiento')
    alim = pl.alimentadores_mt(registro, {'S1': {a: 9.0 + a for a in range(31)}}, {'S1': 5.0}, {'S1': 2})
    r = _llenar(registro, 'F-204', {'alimentadores': alim, 'kv': {'S1': 22.9}})
    assert _celda(r, 'F-204!B8')['valor'] == 'S1' and _celda(r, 'F-204!E8')['valor'] == 9
    assert _celda(r, 'F-204!E9')['valor'] == 5 and _celda(r, 'F-204!F11')['valor'] == 2
    assert _celda(r, 'F-204!G12')['valor'] == 1 and _celda(r, 'F-204!D10')['valor'] == 22.9
    sec = {'filas': [{'admisible': True, 'seccion_mm2': 240, 'codigo': 'C240', 'inversion': 1.0, 'oym': 2.0,
                      'perdidas': 3.0, 'total': 6.0},
                     {'admisible': False, 'seccion_mm2': 70, 'codigo': 'C70'}], 'optima': 'C240'}
    r7 = _llenar(registro, 'F-207', {'proyecto': 'LT sintética', 'seccion': sec})
    assert _celda(r7, 'F-207!B9')['valor'] == 'C240' and _celda(r7, 'F-207!F9')['valor'] == 6.0
    assert _celda(r7, 'F-207!B14')['valor'] == 'C240' and _celda(r7, 'F-207!B5')['valor'] == 'LT sintética'
    assert any(c['celda'] == 'F-207!A10' and c.get('limpiar') for c in r7['celdas'])


def _red():
    barras = [{'id': 'B220', 'kv': 220.0, 'set': 'SET-M'}, {'id': 'B60', 'kv': 60.0, 'set': 'SET-M'},
              {'id': 'C60', 'kv': 60.0, 'set': 'SET-N'}, {'id': 'C10', 'kv': 10.0, 'set': 'SET-N'}]
    return SimpleNamespace(elementos={
        'barra': barras,
        'linea': [{'id': 'LX', 'desde': 'B220', 'hasta': 'B60', 'longitud_km': 5.0, 'doble_terna': True}],
        'trafo2': [{'id': 'TM', 'hv': 'B220', 'lv': 'B60', 'sn_mva': 100.0, 'vn_hv_kv': 220.0}]})


def _cambios():
    return [
        {'accion': 'alta', 'anio': 2028, 'codigo_modulo': 'LT-060', 'elemento': {
            'id': 'L-N', 'tipo': 'linea', 'desde': 'B60', 'hasta': 'C60', 'longitud_km': 12.0, 'r_ohm_per_km': 0.2,
            'x_ohm_per_km': 0.4, 'c_nf_per_km': 10.0, 'max_i_ka': 0.4, 'titular': 'Titular sintético'}},
        {'accion': 'alta', 'anio': 2029, 'codigo_modulo': 'TP-60/10', 'elemento': {
            'id': 'T-N', 'tipo': 'trafo2', 'hv': 'C60', 'lv': 'C10', 'sn_mva': 25.0, 'vn_hv_kv': 60.0,
            'vn_lv_kv': 10.0, 'vk_percent': 10.0, 'vkr_percent': 0.5, 'pfe_kw': 25.0}},
        {'accion': 'alta', 'anio': 2029, 'codigo_modulo': 'CL-060', 'elemento': {
            'id': 'CL-1', 'tipo': 'celda', 'funcion': 'linea', 'set': 'SET-N', 'kv': 60.0, 'destino': 'SET-M'}},
        {'accion': 'alta', 'anio': 2030, 'elemento': {'id': 'CP-1', 'tipo': 'compensacion', 'barra': 'C10',
                                                      'q_mvar': 2.4, 'clase': 'capacitor', 'bancos': 2}},
        {'accion': 'baja', 'anio': 2031, 'elemento': 'LX'}]


def test_107_rf158_f206_f209_f210_f211_desde_el_programa(registro):
    """107:RF-158 — desde el programa de la elegida y la red: F-206 con los parámetros de cada alta (lo que falta,
    hueco); F-209 con cada equipo en su fila, 0 antes y 1 desde su puesta en servicio; F-210 con el código modular en
    el año de entrada; F-211 con el resumen por año y nivel (doble terna duplica)."""
    fo = _fo()
    ser = fo.fuente_ser(_red(), _cambios(), anio_1=2027, area='AD-SINT', fuente=FUENTE, sistema='SIS',
                        declarados={'sets': {'SET-N': {'region': 'Costa', 'altitud': 50, 'zona': 'Urbana'}}})
    assert set(ser['formatos']) == {'F-206', 'F-209', 'F-210', 'F-211'}
    llenar = {c: fo.mapeador(c)(registro, ser, None) for c in fo.CONSTRUCTORES}
    f206 = llenar['F-206']
    assert _celda(f206, 'F-206!A11')['valor'] == 'B60 - C60' and _celda(f206, 'F-206!C11')['valor'] == 60.0
    assert _celda(f206, 'F-206!M11')['valor'] == pytest.approx(2 * 3.141592653589793 * 60 * 10e-9, rel=1e-4)
    assert _celda(f206, 'F-206!K23')['valor'] == pytest.approx(0.1) and _celda(f206, 'F-206!C23')['valor'] == 'SET-N'
    assert _celda(f206, 'F-206!K45')['valor'] == 2.4 and _celda(f206, 'F-206!L45')['valor'] == 2
    assert any('L-N' in h['causa'] and 'peso_kg_m' in h['causa'] for h in f206['huecos'])
    f209 = llenar['F-209']
    assert _celda(f209, 'F-209!A42')['valor'] == 'SET-N' and _celda(f209, 'F-209!I42')['valor'] == 'Costa'
    assert _celda(f209, 'F-209!B43')['valor'] == 'Celda de Línea a SET-M'
    assert [_celda(f209, f'F-209!{l}43')['valor'] for l in 'HIJ'] == [0, 0, 1]
    assert _celda(f209, 'F-209!B44')['valor'] == 'Transformador de Potencia'
    assert _celda(f209, 'F-209!G44')['valor'] == 'TP-60/10' and _celda(f209, 'F-209!B45')['valor'] == 'Compensador'
    f210 = llenar['F-210']
    assert _celda(f210, 'F-210!B18')['valor'] == 'L-N' and _celda(f210, 'F-210!F18')['valor'] == 12.0
    assert _celda(f210, 'F-210!H18')['valor'] == 'LT-060' and _celda(f210, 'F-210!G18')['valor'] is None
    assert _celda(f210, 'F-210!C18')['valor'] == 'Titular sintético'
    f211 = llenar['F-211']
    assert [_celda(f211, f'F-211!{l}9')['valor'] for l in 'BCDE'] == [1, 10.0, 1, 100]
    assert [_celda(f211, f'F-211!{l}11')['valor'] for l in 'FGHI'] == [1, 12.0, 0, 0]
    assert [_celda(f211, f'F-211!{l}12')['valor'] for l in 'FGHI'] == [1, 12.0, 1, 25]
    # La línea LX se da de baja en 2031 (año 5): sigue en el año 4 y ya no en el 5.
    assert _celda(f211, 'F-211!B13')['valor'] == 1
    assert _celda(f211, 'F-211!B14')['valor'] == 0 and _celda(f211, 'F-211!C14')['valor'] == 0.0
    sin = llenar['F-201']
    assert sin['celdas'] == [] and 'F-201' in sin['huecos'][0]['causa']


def test_107_rf158_llenado_registra_los_formatos_del_ser(registro):
    """107:RF-158 — F-201 a F-211 (sin el F-205 ni el F-208) tienen mapeador en ``llenado``: dejan de salir «sin
    mapeo»; sin la fuente ``ser``, salen como plantilla con su causa."""
    fo = _fo()
    from convertersmartgrid.adaptadores.pit import llenado
    for c in ('F-201', 'F-202', 'F-203', 'F-204', 'F-206', 'F-207', 'F-209', 'F-210', 'F-211'):
        assert llenado.MAPEADORES[c][0] == fo.FUENTE
    resultado = llenado.llenar_formatos(registro, {})
    f210 = next(f for f in resultado['formatos'] if f['codigo'] == 'F-210')
    assert f210['estado'] == 'plantilla' and '«ser»' in f210['causa']
    assert 'F-210' not in resultado['pendientes_de_mapeo']

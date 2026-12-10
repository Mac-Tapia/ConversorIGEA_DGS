"""Los vínculos del Gráfico 2 hacia y desde el SER y las alternativas de la modificación (107 T79, 107:RF-130 y RF-131).

Demanda → SER: la demanda de cada SET del F-204 es la suma de la de sus barras en el F-120, sin decimales. SER →
Inversión: la longitud de una línea nueva del F-301 y del F-305 es la de sus parámetros en el F-206. La modificación del
Plan (5.8.3.d, que remite al 5.7.4) da por presentes las alternativas solo con sus pérdidas valoradas en el F-205.
Todo sintético: ninguna distribuidora ni dato real.

Los módulos y funciones nuevos se buscan dentro de cada prueba: sin ellos la prueba falla por aserción y dice qué falta.
"""
from __future__ import annotations

import importlib
import inspect
import json
from pathlib import Path

from test_pit_presentacion import CAUSAL, VIGENTE, _fila
from test_pit_vinculos import REG, _de, _tarifas
from test_pit_tarifas import FECHA

from convertersmartgrid.adaptadores.pit.libros import libros_de_la_entrega, vinculos_entre_libros
from convertersmartgrid.dominio.pit.programa import Programa

FUENTE = {'nombre': 'ser_sintetico.json', 'huella': 'c' * 64}


def _f120(filas):
    """Celdas del F-120 como las escribe su mapeador: por barra, su SET y la potencia de cada año (``potencia_mw[i]``)."""
    celdas = []
    for k, (s, barra, serie) in enumerate(filas, start=1):
        base = {'cuadro': 'F-120', 'bloque': 'devanados', 'fila': k, 'traza': {}}
        celdas += [{**base, 'id': f'F-120!devanados:{k}:set', 'campo': 'set', 'celda': f'F-120!B{12 + k}', 'valor': s},
                   {**base, 'id': f'F-120!devanados:{k}:barra', 'campo': 'barra', 'celda': f'F-120!C{12 + k}',
                    'valor': barra}]
        celdas += [{**base, 'id': f'F-120!devanados:{k}:potencia_mw[{i}]', 'campo': 'potencia_mw',
                    'celda': f'F-120!{"EFGH"[i]}{12 + k}', 'valor': v} for i, v in enumerate(serie)]
    return celdas


def _f204():
    fo = importlib.import_module('convertersmartgrid.adaptadores.pit.formatos_obras')
    pl = importlib.import_module('convertersmartgrid.adaptadores.pit.planeamiento')
    alim = pl.alimentadores_mt(REG, {'S1': {a: 9.0 + a for a in range(31)}}, {'S1': 5.0}, {'S1': 2})
    return fo.CONSTRUCTORES['F-204'](REG, {'fuente': FUENTE, 'area': 'AD-SINT', 'alimentadores': alim,
                                           'kv': {'S1': 22.9}}, None)


def _llenado(*resultados, otras=()):
    return {'formatos': [{'codigo': r['codigo'], 'estado': 'llenado', 'huecos': []} for r in resultados]
            + [{'codigo': c, 'estado': 'llenado', 'huecos': []} for c in otras],
            'celdas': [c for r in resultados for c in r['celdas']]}


# --- RF-130: Demanda → SER y SER → Inversión -----------------------------------------------------------------------

def test_107_rf130_la_demanda_del_f204_es_la_suma_de_sus_barras_en_el_f120():
    """107:RF-130 — el F-204 declara que la demanda de la SET en el año i sale del F-120 (la suma de sus barras, sin
    decimales); con el F-120 llenado, se vincula como ROUND(SUM(…),0) hacia el otro libro, y si el F-120 dice otra
    cosa no se vincula y se nombra."""
    vinculos_del_expediente = _de('adaptadores.pit.vinculos_formatos', 'vinculos_del_expediente')
    f204 = _f204()
    e8 = next(c for c in f204['celdas'] if c['celda'] == 'F-204!E8')
    assert e8.get('origen') == {'formato': 'F-120', 'fila_con': {'set': 'S1'}, 'campo': 'potencia_mw[0]',
                                'suma': True, 'redondeo': 0}
    assert not any(c.get('origen') for c in f204['celdas'] if c['campo'] != 'demanda_mw')
    f120 = {'codigo': 'F-120', 'celdas': _f120([('S1', 'B1', [4.2, 5.0]), ('S1', 'B2', [4.9, 5.4]),
                                                 ('S2', 'B3', [7.0, 7.0])])}
    ll = _llenado(f204, f120)
    r = vinculos_del_expediente(ll, REG, FECHA)
    por = {v['celda']: v for v in r['vinculos']}
    assert por['F-204!E8'] == {'celda': 'F-204!E8', 'origen': ['F-120!E13', 'F-120!E14'], 'redondeo': 0}
    # Año 1: 5,0 + 5,4 = 10,4, que sin decimales es el 10 del F-204; la SET S2 no entra en la suma.
    assert por['F-204!F8']['origen'] == ['F-120!F13', 'F-120!F14']
    libros = libros_de_la_entrega(REG, ll, FECHA)
    nombres = {l['libro']: Path(l['libro']).stem + '.xlsx' for l in libros if l['libro']}
    formulas = {f['celda']: f['formula'] for fs in vinculos_entre_libros(r['vinculos'], libros, nombres, REG, FECHA,
                                                                          carpeta='C:/entrega').values() for f in fs}
    assert formulas['F-204!E8'].startswith('=ROUND(SUM(') and formulas['F-204!E8'].endswith("F-120'!E14),0)")
    assert '[01-' in formulas['F-204!E8']
    # Un F-120 que no cuadra con el F-204: no se vincula y se nombra.
    malo = {'codigo': 'F-120', 'celdas': _f120([('S1', 'B1', [2.0, 2.0])])}
    r2 = vinculos_del_expediente(_llenado(_f204(), malo), REG, FECHA)
    assert not any(v['celda'] == 'F-204!E8' for v in r2['vinculos'])
    assert any(s['celda'] == 'F-204!E8' and 'no coincide' in s['causa'] for s in r2['sin_vinculo'])


def test_107_rf130_la_longitud_de_una_linea_nueva_sale_del_f206():
    """107:RF-130 — SER → Inversión: la longitud de la línea L1 en el F-301 y en el F-305 se vincula con la del F-206
    (por su código); las líneas existentes, que el F-206 no lista, no se vinculan ni son un pendiente."""
    vinculos_del_expediente = _de('adaptadores.pit.vinculos_formatos', 'vinculos_del_expediente')
    ll = _tarifas()
    base = {'cuadro': 'F-206', 'bloque': 'linea', 'fila': 11, 'traza': {}}
    ll['formatos'].append({'codigo': 'F-206', 'estado': 'llenado', 'huecos': []})
    ll['celdas'] += [{**base, 'id': 'F-206!linea:11:B', 'campo': 'codigo', 'celda': 'F-206!B11', 'valor': 'L1'},
                     {**base, 'id': 'F-206!linea:11:H', 'campo': 'longitud_km', 'celda': 'F-206!H11', 'valor': 10.0}]
    r = vinculos_del_expediente(ll, REG, FECHA)
    desde_206 = {v['celda'].split('!')[0] for v in r['vinculos'] if v['origen'] == 'F-206!H11'}
    assert desde_206 == {'F-301', 'F-305'}
    assert not any(s['origen']['formato'] == 'F-206' for s in r['sin_vinculo'])
    # Sin el F-206 (el SER no llegó), la longitud no tiene de dónde salir y tampoco es un pendiente.
    sin = vinculos_del_expediente(_tarifas(), REG, FECHA)
    assert not any(s['origen']['formato'] == 'F-206' for s in sin['sin_vinculo'])


# --- RF-131: las alternativas de la modificación con sus pérdidas valoradas ---------------------------------------

def _modificacion(tmp_path, celdas_f205):
    _de('adaptadores.pit.modificacion_plan', 'completar_modificacion')
    mp = importlib.import_module('convertersmartgrid.adaptadores.pit.modificacion_plan')
    vigente = tmp_path / 'vigente'
    vigente.mkdir(parents=True)
    (vigente / 'cuadros.json').write_text(json.dumps([]), encoding='utf-8')
    nuevo = Programa('AD-X', [_fila(2027, 'alta', 'E1'), _fila(2027, 'alta', 'E7')])
    pedido = {'razones': {'E1': {'causal': CAUSAL, 'sustento': 'la demanda crece'}}}
    cambios, post = mp.cambios_de_la_modificacion(VIGENTE, nuevo, pedido, REG)
    comp = {'orden': ['A', 'B'], 'alternativas': [{'nombre': 'A', 'completa': True, 'valor_presente': 10.0},
                                                  {'nombre': 'B', 'completa': True, 'valor_presente': 12.0}]}
    return mp.completar_modificacion(vigente, celdas_f205, comp, nuevo, cambios, post, pedido, REG)


def _f205(perdidas):
    celdas = []
    for k, (nombre, p) in enumerate(perdidas, start=1):
        base = {'cuadro': 'F-205', 'bloque': 'alternativas', 'fila': k, 'traza': {}}
        celdas += [{**base, 'id': f'F-205!alternativas:{k}:nombre', 'campo': 'nombre', 'valor': nombre},
                   {**base, 'id': f'F-205!alternativas:{k}:perdidas', 'campo': 'perdidas', 'valor': p},
                   {**base, 'id': f'F-205!alternativas:{k}:costo_total', 'campo': 'costo_total', 'valor': 20.0}]
    return celdas


def test_107_rf131_las_alternativas_de_la_modificacion_van_con_sus_perdidas_valoradas(tmp_path):
    """107:RF-131 — dos alternativas completas con sus pérdidas valoradas en el F-205: el aspecto d) está presente y
    cada alternativa lleva su valor presente y sus pérdidas; si a una le faltan las pérdidas (o no hay F-205), d) falta
    y el hueco nombra la alternativa."""
    con = _modificacion(tmp_path / 'con', _f205([('A', 1.5), ('B', 2.5)]))
    assert con['aspectos']['d']['estado'] == 'presente'
    assert [(a['nombre'], a['perdidas_vp']) for a in con.get('alternativas') or ()] == [('A', 1.5), ('B', 2.5)]
    sin = _modificacion(tmp_path / 'sin', _f205([('A', 1.5), ('B', None)]))
    assert sin['aspectos']['d']['estado'] == 'falta'
    assert any(h['campo'] == 'modificacion.d' and "'B'" in h['causa'] and 'pérdidas' in h['causa']
               for h in sin['huecos'])
    nada = _modificacion(tmp_path / 'nada', [])
    assert nada['aspectos']['d']['estado'] == 'falta'
    assert 'perdidas' in inspect.getsource(importlib.import_module(
        'convertersmartgrid.adaptadores.pit.modificacion_plan').completar_modificacion)

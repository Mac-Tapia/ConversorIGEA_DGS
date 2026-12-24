"""La resolución de Precios en Barra que carga el operador y las demandas nuevas del num. 8.1.2.c (107:RF-83).

Antes, los precios de la Barra de Referencia los escribía el área en el perfil sin resolución ni página, y las demandas
nuevas reconocidas en la fijación no entraban al estudio. Todo con datos sintéticos.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path

import pytest

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'


def _modulo(nombre):
    """El módulo nuevo; sin él la prueba falla por su aserción, no por un error de importación (copia en rojo)."""
    assert importlib.util.find_spec(f'convertersmartgrid.adaptadores.pit.{nombre}') is not None, f'falta {nombre}'
    return importlib.import_module(f'convertersmartgrid.adaptadores.pit.{nombre}')


def _resolucion(carpeta: Path, *, desde='2026-05-01', hasta='2027-04-30', pdf=b'%PDF sintetico', barras=None,
                demandas=None, sha=None) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    (carpeta / 'resolucion.pdf').write_bytes(pdf)
    datos = {'esquema': 'precios_barra_v1', 'resolucion': 'Resolución sintética 001', 'vigencia':
             {'desde': desde, 'hasta': hasta},
             'documento': {'nombre': 'resolucion.pdf', 'sha256': sha or hashlib.sha256(pdf).hexdigest()},
             'barras': barras if barras is not None else [
                 {'barra': 'BARRA-REF 220', 'moneda': 'S/', 'potencia_kw_mes': 25.5, 'energia_kwh': 0.18,
                  'pagina': '12', 'cita': 'Cuadro 3, fila 4'}],
             'demandas_nuevas': demandas if demandas is not None else [
                 {'nombre': 'Proyecto minero X', 'sistema': 'SIS-1', 'potencia_mw': {'2027': 5.0, '2030': 8.0},
                  'pagina': '40', 'cita': 'Cuadro 9'}]}
    ruta = carpeta / 'precios.json'
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding='utf-8')
    return ruta


def test_107_rf83_precios_de_la_barra_de_referencia_con_su_cita(tmp_path):
    """107:RF-83 — la resolución vigente da los precios de la barra del área con su página, su cita y la huella del
    PDF, y las demandas nuevas que reconoce."""
    pb = _modulo('precios_barra')
    lectura = pb.leer_precios_barra(_resolucion(tmp_path), '2026-12-08')
    assert lectura['huecos'] == [] and lectura['documento']['verificado'] is True
    precios, motivo = pb.precios_de_referencia(lectura, 'BARRA-REF 220')
    assert motivo == '' and precios['potencia_kw_mes'] == 25.5 and precios['energia_kwh'] == 0.18
    assert precios['fuente']['pagina'] == '12' and precios['fuente']['cita'] == 'Cuadro 3, fila 4'
    dem = pb.demandas_reconocidas(lectura)
    assert dem[0]['nombre'] == 'Proyecto minero X' and dem[0]['potencia_mw'] == {2027: 5.0, 2030: 8.0}
    assert dem[0]['cita']['pagina'] == '40' and dem[0]['sustento'] == 'precios_en_barra'


def test_107_rf83_sin_resolucion_o_fuera_de_vigencia_es_hueco(tmp_path):
    """107:RF-83 — sin la transcripción, o con una que no rige en la fecha del estudio, no hay precios ni demandas:
    queda el hueco con su motivo, y nunca se toman los de otra fijación."""
    pb = _modulo('precios_barra')
    sin = pb.leer_precios_barra(None, '2026-12-08')
    assert sin['barras'] == {} and 'no cargó' in sin['huecos'][0]
    vieja = pb.leer_precios_barra(_resolucion(tmp_path, desde='2024-05-01', hasta='2025-04-30'), '2026-12-08')
    assert vieja['barras'] == {} and vieja['demandas_nuevas'] == [] and 'no está vigente' in vieja['huecos'][0]
    precios, motivo = pb.precios_de_referencia(vieja, 'BARRA-REF 220')
    assert precios is None and 'no está vigente' in motivo


def test_107_rf83_pdf_distinto_o_barra_sin_cita_es_un_error(tmp_path):
    """107:RF-83 — un PDF que no es el de la transcripción, o una barra sin su página, detienen la lectura."""
    pb = _modulo('precios_barra')
    with pytest.raises(PitError, match='no es la misma resolución'):
        pb.leer_precios_barra(_resolucion(tmp_path / 'a', sha='0' * 64), '2026-12-08')
    sin_cita = [{'barra': 'B', 'moneda': 'S/', 'potencia_kw_mes': 1, 'energia_kwh': 1, 'pagina': '', 'cita': 'c'}]
    with pytest.raises(PitError, match='pagina'):
        pb.leer_precios_barra(_resolucion(tmp_path / 'b', barras=sin_cita), '2026-12-08')


def test_107_rf83_el_estudio_usa_la_resolucion_y_si_falta_lo_dice(tmp_path):
    """107:RF-83 — el armado toma la barra del área de la resolución del perfil; sin ella, los precios del perfil con
    el motivo de que no tienen resolución citada, o ninguno con su hueco."""
    pb = _modulo('precios_barra')
    _resolucion(tmp_path / 'pb')
    perfil = {'pit': {'precios_barra': 'pb/precios.json', 'areas': [{'codigo': 'A1', 'barra_referencia':
                                                                        'BARRA-REF 220'}]}}
    con = pb.precios_del_estudio(tmp_path, perfil, 'A1', {'moneda': 'S/', 'potencia_kw_mes': 1.0,
                                                          'energia_kwh': 1.0}, '2026-12-08')
    assert con['precios']['potencia_kw_mes'] == 25.5 and con['precios']['fuente']['resolucion']
    assert con['pendientes'] == [] and con['demandas'][0]['nombre'] == 'Proyecto minero X'
    respaldo = {'moneda': 'S/', 'potencia_kw_mes': 1.0, 'energia_kwh': 1.0}
    sin = pb.precios_del_estudio(tmp_path, {'pit': {'areas': [{'codigo': 'A1'}]}}, 'A1', respaldo, '2026-12-08')
    assert sin['precios'] == respaldo and 'sin resolución citada' in sin['pendientes'][0]
    nada = pb.precios_del_estudio(tmp_path, {'pit': {}}, 'A1', {}, '2026-12-08')
    assert nada['precios'] is None and 'sin precios en barra' in nada['pendientes'][0]


def test_107_rf294_el_tipo_de_cambio_viene_con_su_fecha_y_la_barra_del_pit(tmp_path):
    """107:RF-294 — el tipo de cambio de la transcripción llega con los precios; sin fecha ni fuente es un error. Con el
    área deducida del F-100, la barra de referencia es la de ``pit``."""
    pb = _modulo('precios_barra')
    ruta = _resolucion(tmp_path / 'pb')
    datos = json.loads(ruta.read_text(encoding='utf-8'))
    datos['tipo_cambio'] = {'moneda': 'USD', 'valor': 4, 'fecha': '2026-03-31', 'fuente': 'venta, sintético'}
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    perfil = {'pit': {'precios_barra': 'pb/precios.json', 'barra_referencia': 'BARRA-REF 220',
                      'areas': [{'codigo': 'A1'}]}}
    con = pb.precios_del_estudio(tmp_path, perfil, 'A1', None, '2026-12-08')
    assert con['precios']['energia_kwh'] == 0.18 and con['precios']['tipo_cambio']['valor'] == 4.0
    datos['tipo_cambio'].pop('fecha')
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    with pytest.raises(PitError, match='fecha'):
        pb.leer_precios_barra(ruta, '2026-12-08')


def test_107_rf295_la_energia_del_f119_sin_la_muy_alta_tension(tmp_path):
    """107:RF-295 — la energía del área es la de alta y media del F-119; un libro sin esa hoja no da ninguna."""
    import openpyxl
    from convertersmartgrid.adaptadores.pit.procedimiento import energia_del_f100

    wb = openpyxl.Workbook()
    wb.active.title = 'F-119'
    for fila in (['OSINERGMIN'], [], [None, 'AÑO', 'MAT (1)', 'AT (1)', 'MT (1)', 'TOTAL'], [None, 2031, 900, 10, 90, 1000],
                 [None, 2032, 900, 12, 95, 1007], [None, 'Tasa Promedio', 0.01], ['(1) Sumatoria']):
        wb['F-119'].append(fila)
    wb.save(tmp_path / 'f.xlsx')
    assert energia_del_f100(tmp_path / 'f.xlsx') == {2031: 100000.0, 2032: 107000.0}
    wb['F-119'].title = 'F-118'
    wb.save(tmp_path / 'g.xlsx')
    assert energia_del_f100(tmp_path / 'g.xlsx') == {}


def test_107_rf83_demandas_nuevas_solo_con_su_sustento(tmp_path):
    """107:RF-83 (num. 8.1.2.c) — las reconocidas entran con su cita; las del estudio, solo con factibilidad o el
    documento de la institución, y su tasa comparada con la del sistema."""
    dn = _modulo('demanda_norma')
    registro = cargar_registro(NORMATIVA)
    (tmp_path / 'fact.pdf').write_bytes(b'factibilidad')
    reconocidas = [{'nombre': 'R1', 'sistema': 'S', 'potencia_mw': {2027: 1.0}, 'sustento': 'precios_en_barra'}]
    nuevas = [{'nombre': 'N1', 'sistema': 'S', 'potencia_mw': {0: 10.0, 10: 20.0},
               'sustento': {'tipo': 'factibilidad', 'documento': 'fact.pdf'}},
              {'nombre': 'N2', 'sistema': 'S', 'potencia_mw': {0: 1.0, 1: 2.0}, 'sustento': {}},
              {'nombre': 'N3', 'sistema': 'S', 'potencia_mw': {0: 1.0, 1: 2.0},
               'sustento': {'tipo': 'institucion', 'documento': 'falta.pdf'}}]
    r = dn.validar_demandas_nuevas(registro, nuevas, reconocidas, {'S': 3.0}, tmp_path, tolerancia_pp=2.0)
    nombres = [a['nombre'] for a in r['aceptadas']]
    assert nombres == ['R1', 'N1']
    assert r['aceptadas'][0]['traza']['regla'] == 'pit.norma_tarifas.8.1.2.c'
    n1 = r['aceptadas'][1]
    assert n1['documento']['huella'] == hashlib.sha256(b'factibilidad').hexdigest()
    assert n1['similitud']['tasa_pct'] == pytest.approx((2 ** 0.1 - 1) * 100)
    assert any('N1' in a and 'se aparta' in a for a in r['avisos'])
    assert any(h.startswith('N2') for h in r['huecos']) and any(h.startswith('N3') for h in r['huecos'])

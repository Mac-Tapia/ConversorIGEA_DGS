"""Spec 107 (RF-336 a RF-338): las explicativas del F-104 desde los libros del INEI. Libros inventados con su misma forma."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import exogenas_area as ex  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.adaptadores.pit.f100_productores import exogenas  # noqa: E402
from convertersmartgrid.dominio.pit import PitError  # noqa: E402


def _pbi(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    for i, (unidad, valores) in enumerate((('(Participación porcentual)', (60.0, 61.0, 40.0, 39.0)),
                                           ('(Miles de soles)', (1000000.0, 2000000.0, 3000000.0, 5000000.0)))):
        ws = wb.active if i == 0 else wb.create_sheet()
        ws.append([f'Cuadro N° {i + 1}'])
        ws.append(['Producto Bruto Interno por Años, según Departamentos'])
        ws.append(['Valores a Precios Constantes de 2007'])
        ws.append([unidad])
        ws.append(['Departamentos', 2030, '2031E/'])
        ws.append(['Áncora', valores[0], valores[1]])
        ws.append(['Belén', valores[2], valores[3]])
    wb.save(ruta)
    return ruta


def _poblacion(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(['POBLACIÓN ESTIMADA AL 30 DE JUNIO, SEGÚN DEPARTAMENTO'])
    ws.append(['Ubigeo', 'Departamento', 2030, None, None, 2031, None, None])
    ws.append([None, None, 'Total ', 'Hombre', 'Mujer', 'Total ', 'Hombre', 'Mujer'])
    ws.append(['010000', 'Áncora', 100, 40, 60, 200, 90, 110])
    ws.append(['020000', 'Belén', 300, 140, 160, 400, 190, 210])
    wb.save(ruta)
    return ruta


def _declaracion(**cambios) -> dict:
    return {'esquema': ex.ESQUEMA, 'facturacion_miles': {'2030': 600, '2031': 500},
            'fuentes': {'ventas': 'comercial', 'ipc': 'INEI', 'facturacion': 'comercial'},
            'departamentos': {'Áncora': {'ventas_mwh': {'2030': 250, '2031': 500}, 'ipc': {'2030': 100, '2031': 110}},
                              'Belén': {'ventas_mwh': {'2030': 750, '2031': 500}, 'ipc': {'2030': 120, '2031': 130}}}, **cambios}


def test_107_rf336_cada_anio_se_pondera_con_sus_propias_ventas(tmp_path):
    """107:RF-336 — PBI, población e IPC con los pesos de su año, y la tarifa en la base del IPC; lo estimado se dice."""
    pbi, pob = ex.leer_pbi(_pbi(tmp_path / 'a.xlsx')), ex.leer_poblacion(_poblacion(tmp_path / 'b.xlsx'))
    a, b = ex.calcular(pbi, pob, _declaracion())
    assert (a['pbi'], a['poblacion'], a['ipc']) == pytest.approx((2500.0, 250.0, 115.0))
    assert a['tarifa'] == pytest.approx(600 / 1000 * 100 / 1.15) and a['preliminar'] == []
    assert (b['pbi'], b['poblacion'], b['ipc']) == pytest.approx((3500.0, 300.0, 120.0)) and b['preliminar'] == ['pbi']


def test_107_rf337_sin_dato_del_anio_queda_vacio_con_su_motivo(tmp_path):
    """107:RF-337 — sin ventas, sin publicación del INEI o sin facturación, la celda queda vacía y dice por qué."""
    pbi, pob = ex.leer_pbi(_pbi(tmp_path / 'a.xlsx')), ex.leer_poblacion(_poblacion(tmp_path / 'b.xlsx'))
    d = _declaracion(facturacion_miles={'2030': 600})
    d['departamentos']['Áncora']['ventas_mwh'] = {'2030': 250, '2031': 500, '2032': 1}
    d['departamentos']['Belén']['ventas_mwh'] = {'2030': 750, '2032': 1}
    _a, b, c = ex.calcular(pbi, pob, d)
    assert b['pbi'] is None and 'Belén' in b['motivos']['pbi']
    assert c['pbi'] is None and 'INEI' in c['motivos']['pbi'] and 'facturación' in c['motivos']['tarifa']
    d['departamentos']['Ceiba'] = d['departamentos'].pop('Belén')
    with pytest.raises(PitError, match='Ceiba'):
        ex.calcular(pbi, pob, d)
    ruta = tmp_path / 'd.json'
    ruta.write_text(json.dumps(_declaracion(fuentes={})), encoding='utf-8')
    with pytest.raises(PitError, match='fuente'):
        ex.leer_declaracion(ruta)


def test_107_rf336_los_libros_se_reconocen_por_su_contenido(tmp_path):
    """107:RF-336 — el enlace se busca por su título, y un libro que no es el pedido se rechaza."""
    html = ('<a href="/m/x_1.xlsx">Ica 2007 - 2031</a><a class="z" href="/m/pbi_99.xlsx"><b>PER&Uacute;:</b> Producto Bruto '
            'Interno por A&ntilde;os, seg&uacute;n\n Departamentos</a>')
    pagina, palabras = ex.PAGINAS_INEI['pbi']
    assert ex.enlace_del_libro(html, pagina, palabras).endswith('.pe/m/pbi_99.xlsx')
    with pytest.raises(PitError):
        ex.enlace_del_libro('', pagina, palabras)
    with pytest.raises(PitError):
        ex.leer_pbi(_poblacion(tmp_path / 'b.xlsx'))
    with pytest.raises(PitError):
        ex.leer_poblacion(_pbi(tmp_path / 'a.xlsx'))


def test_107_rf338_el_libro_entra_como_fuente_del_f100(tmp_path):
    """107:RF-338 — el libro calculado llena los años que trae; los demás, y las columnas que no trae, siguen publicados."""
    pbi, pob = ex.leer_pbi(_pbi(tmp_path / 'a.xlsx')), ex.leer_poblacion(_poblacion(tmp_path / 'b.xlsx'))
    d = _declaracion()
    libro = ex.escribir_libro(tmp_path / 'exo.xlsx', ex.calcular(pbi, pob, d), d, pbi, pob,
                              [{'dato': 'pbi', 'fuente': 'INEI', 'huella': 'h'}])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-104'
    ws.append([None, 'PBI', None, 'NÚMERO DE CLIENTES', 'POBLACIÓN', 'OTRAS (1)'])
    ws.append(['AÑO (2)', '(Millones. S/. de 2007)', 'TASA DE', 'Nro', None, 'Tarifa Real\ncts'])
    ws.append([None, None, 'CRECIM. (%)', 'CLIENTES', 'HABITANTES', None])
    for i, anio in enumerate(range(2028, 2032)):
        ws.append([f'=A{3 + i}+1' if i else anio, 10.0 + i, f'=B{4 + i}/B{3 + i}-1' if i else None, 500.0 + i, 90.0 + i, 30.0 + i])
    med = wb.create_sheet('Med')
    med.append(['Fecha', 'kWh'])
    for h in range(3):
        med.append([datetime(2031, 1, 1, h), 5.5 * h])
    wb.save(tmp_path / 'f.xlsx')
    res = fp.construir_libro(tmp_path / 'f.xlsx', tmp_path / 'n.xlsx', anio_base=2031,
                             fuentes={'exogenas': exogenas(ruta=libro, clasificacion=fp.clasificar_libro(tmp_path / 'f.xlsx'))},
                             reglas=[{'hojas': '^F-104', 'clase': 'exogenas'}], conservar=True)
    res_hoja = next(h for h in res['hojas'] if h['hoja'] == 'F-104')
    assert not res_hoja['huecos'] and res_hoja['escritas'] == 6
    n = openpyxl.load_workbook(tmp_path / 'n.xlsx')['F-104']
    assert [n.cell(r, 2).value for r in range(4, 8)] == pytest.approx([10.0, 11.0, 2500.0, 3500.0])
    assert [n.cell(r, 5).value for r in range(4, 8)] == pytest.approx([90.0, 91.0, 250.0, 300.0])
    assert n.cell(7, 6).value == pytest.approx(500 / 1000 * 100 / 1.2)
    assert [n.cell(r, 4).value for r in range(4, 8)] == [500.0, 501.0, 502.0, 503.0]
    assert res['formulas_iguales']


def test_107_rf339_la_historia_con_anios_de_formula_se_conserva_al_correr(tmp_path):
    """107:RF-339, RF-340 — de 2031 a 2032 con los años como «=A4+1»: cada año guarda lo suyo y la moneda no cambia de año."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-104'
    ws.append(['AÑO', 'PBI (Millones S/. de 2027)', 'Ventas 2031'])
    for i in range(4):
        ws.append([f'=A{1 + i}+1' if i else 2028, 10.0 + i, 20.0 + i])
    med = wb.create_sheet('Med')
    med.append(['Fecha', 'kWh'])
    for h in range(3):
        med.append([datetime(2031, 1, 1, h), 5.5 * h])
    wb.save(tmp_path / 'f.xlsx')
    fp.construir_libro(tmp_path / 'f.xlsx', tmp_path / 'n.xlsx', anio_base=2032, fuentes={'exogenas': None},
                       reglas=[{'hojas': '^F-104', 'clase': 'exogenas'}], conservar=True)
    n = openpyxl.load_workbook(tmp_path / 'n.xlsx')['F-104']
    assert (n['A2'].value, n['A3'].value) == (2029, '=A2+1')
    assert [n.cell(r, 2).value for r in range(2, 6)] == [11.0, 12.0, 13.0, None]
    assert (n['B1'].value, n['C1'].value) == ('PBI (Millones S/. de 2027)', 'Ventas 2032')

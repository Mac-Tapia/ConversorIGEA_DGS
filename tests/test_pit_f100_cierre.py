"""Spec 107 (RF-234): el F-100 construido comparado hoja a hoja con el de referencia, con la causa de cada diferencia.

Sintética: una plantilla con una hoja de medición sin fuente, una historia de ventas con un año distinto en la fuente y
una hoja de cálculo que suma la historia. Real: la modificación 2025 del F-100 (``CSG_PIT_F100_MOD``) reconstruida con
sus propias celdas como plantilla y la medición de 2025 de la carpeta de demanda (``CSG_DEMANDA_DIR``).
"""
from __future__ import annotations

import json
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_cierre as cierre  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402

REGLAS = [{'hojas': '^Medicion$', 'clase': 'medicion'}, {'hojas': '^Hist$', 'clase': 'ventas'}]


def _plantilla(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    m = wb.active
    m.title = 'Medicion'
    m['C1'], m['C2'], m['B3'], m['C3'] = 'SET UNO', 'Barra 10kV', 'Fecha y Hora', 'kWh'
    for i in range(4):
        m.cell(4 + i, 1, i + 1)
        m.cell(4 + i, 2, datetime(2025, 1, 1, 0, 15) + timedelta(minutes=15 * i))
        m.cell(4 + i, 3, 10.0 + i)
    h = wb.create_sheet('Hist')
    h['A3'], h['B3'], h['C3'] = 'AÑO', 'MT', 'BT'
    for i, a in enumerate(range(2021, 2026)):
        h.cell(4 + i, 1, a)
        h.cell(4 + i, 2, 100.0 + i)
        h.cell(4 + i, 3, 50.0 + i)
    c = wb.create_sheet('Calc')
    c['A1'] = 'CÁLCULO'
    c['B2'] = '=SUM(Hist!B4:B8)'
    c['B3'] = '=SUM(Hist!C4:C8)*2'
    wb.save(ruta)
    # La referencia guarda los valores calculados, como Excel: se escriben a mano en una copia con valores.
    return ruta


def _referencia(plantilla: Path, ruta: Path) -> Path:
    """La referencia: la misma plantilla con los valores de sus fórmulas guardados (lo que deja Excel)."""
    from convertersmartgrid.adaptadores.pit.recalculo import calcular
    wb = openpyxl.load_workbook(plantilla)
    valores = calcular(wb, ['Calc'])['hojas']['Calc']
    for celda, v in valores.items():
        wb['Calc'][celda] = v
    wb.save(ruta)
    return ruta


def _ventas(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    s = wb.active
    s.append(['Año', 'MT', 'BT'])
    for i, a in enumerate(range(2021, 2026)):
        s.append([a, 100.0 + i + (7.0 if a == 2024 else 0.0), 50.0 + i])
    wb.save(ruta)
    return ruta


def test_107_rf234_cada_diferencia_con_su_causa(tmp_path):
    """107:RF-221/234 — el libro nuevo contra la referencia: la hoja sin fuente queda como hueco con el motivo de la
    construcción; el año en que la fuente trae otra venta es una diferencia del conversor con su celda; la hoja de
    cálculo que suma la historia difiere por arrastre de «Hist», y la que no toma de ninguna hoja distinta coincide."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    referencia = _referencia(plantilla, tmp_path / 'ref.xlsx')
    res = fp.construir_libro(plantilla, tmp_path / 'nuevo.xlsx', anio_base=2025,
                             fuentes={'ventas': _ventas(tmp_path / 'v.xlsx'), 'medicion': None}, reglas=REGLAS,
                             motivos={'medicion': 'falta la medición de cabecera'})
    # openpyxl no guarda el valor calculado junto a la fórmula: la referencia lleva los valores y la clasificación es la
    # de la plantilla (en un libro de Excel real, la misma).
    comp = cierre.comparar_con_referencia(tmp_path / 'nuevo.xlsx', referencia, estado=res,
                                          clasificacion=fp.clasificar_libro(plantilla))
    por = {f['hoja']: f for f in comp['hojas']}
    med = por['Medicion']['causas']
    assert {x['clase'] for x in med} == {'hueco'} and all('medición' in x['causa'] for x in med)
    hist = por['Hist']['causas']
    assert [(x['columna'], x['clase'], x['celdas']) for x in hist] == [('B', 'valor', 1)]
    assert hist[0]['ejemplo'] == {'celda': 'B7', 'construido': 110.0, 'referencia': 103.0}
    calc = por['Calc']['causas']
    assert len(calc) == 1 and calc[0]['clase'] == 'arrastre' and 'Hist' in calc[0]['causa'] and calc[0]['celdas'] == 1
    assert comp['sin_causa'] == 1                      # la venta distinta: la única que no es un dato que falta
    texto = cierre.texto(comp, titulo='prueba')
    assert 'Hist (' in texto and 'arrastre: 1 celdas' in texto


def test_107_rf234_la_hoja_mixta_arrastra_sus_propios_huecos(tmp_path):
    """107:RF-221/234 — una hoja mixta (medición con su total por fórmula) sin fuente: las celdas de entrada son huecos con
    su motivo y el total difiere por arrastre de esas mismas celdas, no «sin causa» (Registros de la modificación
    2025)."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    wb = openpyxl.load_workbook(plantilla)
    for i in range(4):
        wb['Medicion'].cell(4 + i, 4, f'=C{4 + i}*0.25')
    wb.save(plantilla)
    from convertersmartgrid.adaptadores.pit.recalculo import calcular
    ref = openpyxl.load_workbook(plantilla)
    for hoja in ('Medicion', 'Calc'):
        for celda, v in calcular(ref, [hoja])['hojas'][hoja].items():
            ref[hoja][celda] = v
    ref.save(tmp_path / 'ref.xlsx')
    res = fp.construir_libro(plantilla, tmp_path / 'nuevo.xlsx', anio_base=2025,
                             fuentes={'ventas': _ventas(tmp_path / 'v.xlsx'), 'medicion': None}, reglas=REGLAS,
                             motivos={'medicion': 'falta la medición de cabecera'})
    comp = cierre.comparar_con_referencia(tmp_path / 'nuevo.xlsx', tmp_path / 'ref.xlsx', estado=res,
                                          clasificacion=fp.clasificar_libro(plantilla))
    med = {f['hoja']: f for f in comp['hojas']}['Medicion']
    assert med['tipo'] == 'mixta'
    clases = {x['clase'] for x in med['causas']}
    assert clases == {'hueco', 'arrastre'}, med
    assert all('Medicion' in x['causa'] for x in med['causas'] if x['clase'] == 'arrastre')


# --- Real: la modificación 2025 -----------------------------------------------------------------------------------

F100_MOD = os.environ.get('CSG_PIT_F100_MOD')
DEMANDA = os.environ.get('CSG_DEMANDA_DIR')
EVIDENCIA = os.environ.get('CSG_EVIDENCIA_F100_CIERRE')


def test_107_rf234_la_modificacion_2025_hoja_a_hoja(tmp_path, monkeypatch, perfil_real):
    """107:RF-221/234 — la modificación 2025 como plantilla de su propio año base, con la medición de 2025 y la estructura
    de la empresa: cada hoja comparada con la entregada. Lo que el conversor escribe coincide; lo que no tiene fuente en
    el espacio es hueco con su motivo, y las hojas de cálculo difieren solo por arrastre de esas hojas."""
    if not (F100_MOD and DEMANDA):
        pytest.skip('CSG_PIT_F100_MOD y CSG_DEMANDA_DIR: la modificación 2025 y la carpeta de demanda')
    from convertersmartgrid.adaptadores.pit import f100_periodo as f100
    from convertersmartgrid.aplicacion import demanda_medida as dm
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    from convertersmartgrid.dominio.perfil_empresa import estructura_empresa

    libros = sorted(Path(DEMANDA).rglob('*.xls*'))
    medicion = next(p for p in libros if '2025' in p.parent.name and dm.tipo_de_libro(p) == 'cabecera')
    medidores = next(p for p in libros if dm.tipo_de_libro(p) == 'medidores')
    plantilla = tmp_path / 'F-100_MOD.xlsx'
    shutil.copyfile(F100_MOD, plantilla)
    raiz = tmp_path / 'espacio'
    raiz.mkdir()
    fe.registrar(raiz, 'f100', plantilla)
    fe.registrar(raiz, 'medicion', medicion)
    activo = tmp_path / 'perfil.json'
    activo.write_text(json.dumps({'perfil': perfil_real.nombre}), encoding='utf-8')
    estructura = estructura_empresa(activo)
    f100.guardar_ajustes(raiz, anio_base=2025, registros={'AV': ['TMB1T2'], 'AO': ['B-PN1T1']})
    contexto = {'estructura': estructura, 'medidores': medidores,
                'huella': f100.huella_de_contexto(medidores, estructura)}
    # Sin conservar lo publicado: esta prueba mide lo que el conversor produce por sí solo contra lo entregado.
    estado = f100.construir_en_espacio(raiz, contexto=contexto, conservar=False)
    assert estado['libro'], estado.get('motivo')
    comp = cierre.comparar_con_referencia(raiz / f100.CARPETA / estado['libro'], plantilla, estado=estado)
    informe = cierre.texto(comp, titulo='F-100 de la modificación 2025 reconstruido con las fuentes del espacio')
    if EVIDENCIA:
        Path(EVIDENCIA).write_text(informe, encoding='utf-8')
    por = {f['hoja']: f for f in comp['hojas']}
    # «Registros»: las cuatro barras medidas coinciden; lo vacío es hueco con su causa (sin medida, sin registro).
    reg = por['Registros']
    assert reg['iguales'] >= 4 * 35000, informe
    # Sus fórmulas (los totales por SET) difieren solo por arrastre de esos huecos de la propia hoja.
    assert all(x['clase'] in ('hueco', 'arrastre') for x in reg['causas']), informe
    assert all('Registros' in x['causa'] for x in reg['causas'] if x['clase'] == 'arrastre'), informe
    # Ninguna hoja de cálculo difiere sin que difiera una de sus hojas de origen.
    assert not [(f['hoja'], x) for f in comp['hojas'] for x in f['causas'] if x['clase'] == 'sin_causa'
                and f['tipo'] == 'calculo'], informe

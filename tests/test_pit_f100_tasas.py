"""Spec 107 (RF-237): «Tasas» del F-100 desde la proyección por sistema de la 031.

Sintéticas, con la forma de la hoja de la modificación 2025: la sección «tasas de crecimiento» con su fila de años (el
primero escrito y los demás «=+E2+1»), una fila AT y otras MT+BT por sistema, y debajo las pérdidas equivalentes y las
ventas. Real: la misma hoja del F-100 de la modificación 2025 (``CSG_PIT_F100_MOD``), solo en copia.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_tasas as tasas  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.dominio.pit import PitError  # noqa: E402

F100_MOD = os.environ.get('CSG_PIT_F100_MOD')
SISTEMAS = ('Sistema Uno', 'Sistema Dos')


def _plantilla(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Tasas'
    ws['C1'] = 'TASAS DE CRECIMIENTO'
    ws.append([])
    for c, v in zip('CDEFG', ('SISTEMA', 'NT', 2025, '=+E2+1', '=+F2+1')):
        ws[f'{c}2'] = v
    ws['C3'], ws['D3'] = 'ÁREA 9', 'AT'
    for i, s in enumerate(SISTEMAS, start=4):
        ws[f'C{i}'], ws[f'D{i}'] = s, 'MT+BT'
    for r in range(3, 6):
        for c in 'EFG':
            ws[f'{c}{r}'] = 1.03
    ws['C8'] = 'PÉRDIDAS EQUIVALENTES (SICOM)'
    for c, v in zip('CDEFG', ('SISTEMA', 'NT', 2025, '=+E9+1', '=+F9+1')):
        ws[f'{c}9'] = v
    ws['C10'], ws['D10'] = 'ÁREA 9', 'AT'
    ws['C11'], ws['D11'] = 'ÁREA 9', 'MT+BT'
    for c in 'EFG':
        ws[f'{c}10'] = 1
    ws['E11'], ws['F11'], ws['G11'] = 1.08, '=E11', '=F11'
    ws['C13'] = 'VENTAS (MWh)'
    for c, v in zip('CDEFG', ('SISTEMA', 'NT', 2025, '=+E14+1', '=+F14+1')):
        ws[f'{c}14'] = v
    ws['C15'], ws['D15'] = 'ÁREA 9', 'AT'
    ws['E15'], ws['F15'], ws['G15'] = 0, '=E15', '=F15'
    wb.save(ruta)
    return ruta


def _proyeccion(carpeta: Path, energia: dict[str, dict[int, float]]) -> Path:
    carpeta.mkdir(parents=True, exist_ok=True)
    por = [{'codigo': f'S{i}', 'nombre': s, 'anios': {str(k): {'anio_calendario': a, 'mwh': mwh}
                                                       for k, (a, mwh) in enumerate(sorted(energia[s].items()))}}
           for i, s in enumerate(energia)]
    (carpeta / tasas.TABLA_N1).write_text(json.dumps({'por_sistema': por}), encoding='utf-8')
    return carpeta


def _producir(plantilla: Path, entorno: dict):
    clas = fp.clasificar_libro(plantilla)
    wb = openpyxl.load_workbook(plantilla)
    return tasas.tasas(entorno)(wb, clas.hoja('Tasas'), clas, 0)


def test_107_rf237_las_tasas_salen_de_la_proyeccion_por_sistema(tmp_path):
    """107:RF-220/237 — la tasa de cada sistema y año es su energía proyectada sobre la del año anterior (la 031 ya lleva
    la tasa manual del operador); la fila AT queda vacía con su motivo, y las pérdidas en AT valen 1 por la norma."""
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    carpeta = _proyeccion(tmp_path / 'proyeccion', {
        'Sistema Uno': {2024: 1000.0, 2025: 1050.0, 2026: 1102.5, 2027: 1157.625},
        'Sistema Dos': {2024: 200.0, 2025: 210.0, 2026: 214.2}})          # 2027 fuera de su horizonte
    celdas, motivos = _producir(plantilla, {'fuentes': {'proyeccion': carpeta}})
    e, f, g = (fp.numero(x) for x in 'EFG')
    assert celdas[(4, e)] == pytest.approx(1.05) and celdas[(4, f)] == pytest.approx(1.05)
    assert celdas[(4, g)] == pytest.approx(1.05)
    assert celdas[(5, e)] == pytest.approx(1.05) and celdas[(5, f)] == pytest.approx(1.02)
    assert (5, g) not in celdas and '2027 fuera del horizonte' in motivos['G']
    assert all((3, c) not in celdas for c in (e, f, g)) and 'AT' in motivos['E']
    assert all(celdas[(10, c)] == 1.0 for c in (e, f, g))                 # pérdidas equivalentes en AT
    assert (11, e) not in celdas and (15, e) not in celdas                # nadie las da: hueco con su motivo
    assert 'ninguna fuente' in motivos['E']


def test_107_rf237_sin_proyeccion_cada_columna_dice_por_que(tmp_path):
    """107:RF-220/237 — sin la proyección de la 031 en el espacio, o con un fichero que no es la suya, ninguna tasa se
    inventa: todas quedan vacías con el motivo."""
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    celdas, motivos = _producir(plantilla, {'fuentes': {}, 'motivos': {'proyeccion': 'no se cargó la proyección'}})
    assert not any(r < 8 for r, _ in celdas)
    assert all('no se cargó la proyección' in motivos[x] for x in 'EFG')
    ajeno = tmp_path / 'otro.json'
    ajeno.write_text('{"filas": []}', encoding='utf-8')
    with pytest.raises(PitError):
        tasas.leer_por_sistema(ajeno)
    celdas, motivos = _producir(plantilla, {'fuentes': {'proyeccion': ajeno}})
    assert not any(r < 8 for r, _ in celdas) and 'por_sistema' in motivos['E']


def test_107_rf237_la_hoja_de_la_modificacion_2025(tmp_path):
    """107:RF-220/237 — en la hoja real, cada sistema MT+BT con proyección recibe su tasa en todos sus años y el AT queda
    vacío con su motivo; las pérdidas equivalentes en AT valen 1."""
    if not F100_MOD:
        pytest.skip('CSG_PIT_F100_MOD: la modificación 2025 del F-100')
    plantilla = tmp_path / 'F-100_MOD.xlsx'                         # el libro oficial, solo en copia
    shutil.copyfile(F100_MOD, plantilla)
    clas = fp.clasificar_libro(plantilla)
    h = clas.hoja('Tasas')
    etiquetas = {r: e for r, e in h.etiquetas.items() if len(e) > 1 and fp.normal(str(e[1])) == 'mt+bt'}
    nombres = sorted({str(e[0]) for r, e in etiquetas.items() if r < 12})
    carpeta = _proyeccion(tmp_path / 'proyeccion', {n: {a: 100.0 * 1.04 ** (a - 2020) for a in range(2020, 2061)}
                                                    for n in nombres})
    wb = openpyxl.load_workbook(plantilla)
    celdas, motivos = tasas.tasas({'fuentes': {'proyeccion': carpeta}})(wb, h, clas, 0)
    wb.close()
    filas = sorted(r for r in etiquetas if r < 12)
    columnas = [c for c in h.celdas if any(r in h.celdas[c] for r in filas)]
    escritas = [celdas.get((r, c)) for r in filas for c in columnas if r in h.celdas[c]]
    assert escritas and all(v == pytest.approx(1.04) for v in escritas), motivos
    assert 'AT' in motivos['E']

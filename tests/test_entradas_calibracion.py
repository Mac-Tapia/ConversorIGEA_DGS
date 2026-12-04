"""006:RF-49: el libro de las máximas de cabecera y los clientes fijos con que se calibró y recalibró un proyecto.

El 2026-12-03 Pisco se había calibrado el 01-12 en un espacio y recalibrado el 03-12 en otro; sus máximas, la tensión
de la barra y los clientes fijos solo estaban en los JSON de cada ajuste.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import openpyxl

from convertersmartgrid.adaptadores.entradas_calibracion import HOJA_FIJAS, HOJA_MAXIMAS, libro_del_proyecto

PROYECTO = 'P_SISTEMA'


def _ajuste(espacio: Path, token: str, n: int, feeder: str, *, tipo: str, numero: int, cuadrado: bool, q: float,
            mtime: float, run: bool = False) -> None:
    salida = espacio / ('runs/r1/salida' if run else 'salida')
    salida.mkdir(parents=True, exist_ok=True)
    (espacio / 'planes').mkdir(exist_ok=True)
    informe = {
        'project': PROYECTO, 'feeder': feeder, 'modo': 'aplicar', 'cuadrado': cuadrado,
        'status': 'OK' if cuadrado else 'FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO',
        'tipo_ajuste': {'tipo': tipo, 'numero': numero},
        'criterio_fijas': 'coincidente',
        'objetivo': {'kw': 3000.0, 'kvar': q, 'medidor': f'L-{feeder}', 'fecha': '2026-07-02 20:00:00'},
        'tension_fuente': {'origen': 'medida', 'kv': 10.34, 'pu': 1.034, 'nominal_kv': 10.0, 'medidor': f'L-{feeder}',
                           'columna': 'barra SET 10 kV'},
        'sed': [{'sed': 'S1', 'origen': 'escala', 'derivaciones': []},
                {'sed': 'S2', 'origen': 'cliente', 'clientes': ['C1'],
                 'derivaciones': [{'cliente': 'C1', 'p_kw': 400.0, 'q_kvar': 300.0, 'metodo': 'REGISTRO_DEL_INSTANTE',
                                   'fecha': '02/07/2026 20:00'}]}]}
    plan = {'project': PROYECTO, 'feeder': feeder,
            'clientes': [{'codigo': 'C1', 'nombre': 'Cliente uno', 'sed': 'S2', 'radial': feeder,
                          'radial_libro': 'OTRO', 'radial_fuente': feeder, 'pot': 450.0, 'ea': 1000.0, 'eri': 500.0,
                          'p_registro_kw': 399.0, 'q_registro_kvar': 299.0, 'a_su_maxima': False,
                          'nota_asignacion': 'el libro lo pone en OTRO'}]}
    nombre = f'{token}_{n}.json'
    ruta = salida / f'ajuste_cabecera_aplicacion_{nombre}'
    ruta.write_text(json.dumps(informe), encoding='utf-8')
    (espacio / 'planes' / f'ajuste_cabecera_{nombre}').write_text(json.dumps(plan), encoding='utf-8')
    os.utime(ruta, (mtime, mtime))


def _filas(libro: Path, hoja: str) -> list[dict]:
    ws = openpyxl.load_workbook(libro)[hoja]
    cols = [c.value for c in ws[1]]
    return [dict(zip(cols, r)) for r in ws.iter_rows(min_row=2, values_only=True)]


def test_006_rf49_libro_con_la_calibracion_y_la_recalibracion_de_varios_espacios(tmp_path):
    a, b = tmp_path / 'espacio_a', tmp_path / 'espacio_b'
    _ajuste(a, 'aaa', 1, 'F1', tipo='CALIBRACION', numero=0, cuadrado=False, q=-200.0, mtime=1_000, run=True)
    _ajuste(a, 'aaa', 2, 'F2', tipo='CALIBRACION', numero=0, cuadrado=False, q=100.0, mtime=1_000, run=True)
    _ajuste(b, 'bbb', 1, 'F1', tipo='RECALIBRACION', numero=3, cuadrado=True, q=-200.0, mtime=2_000)
    # Otro proyecto en el mismo espacio: no entra.
    _ajuste(b, 'ccc', 1, 'F9', tipo='CALIBRACION', numero=0, cuadrado=True, q=0.0, mtime=3_000)
    otro = b / 'salida' / 'ajuste_cabecera_aplicacion_ccc_1.json'
    otro.write_text(otro.read_text(encoding='utf-8').replace(PROYECTO, 'OTRO_PROYECTO'), encoding='utf-8')

    resumen = libro_del_proyecto(PROYECTO, [a, b], tmp_path / 'libro.xlsx')

    assert resumen['alimentadores'] == 2 and resumen['filas_maximas'] == 3
    maximas = _filas(Path(resumen['libro']), HOJA_MAXIMAS)
    assert [(f['Alimentador'], f['Ajuste'], f['Vigente']) for f in maximas] == [
        ('F1', 'Calibración', 'no'), ('F1', 'Recalibración 3', 'sí'), ('F2', 'Calibración', 'sí')]
    f1 = maximas[1]
    assert (f1['P (kW)'], f1['Q (kvar)'], f1['S (kVA)'], f1['fp'], f1['Carácter']) == (
        3000.0, -200.0, 3006.66, 0.9978, 'capacitivo')
    assert (f1['Tensión en barra (kV)'], f1['Tensión en barra (p.u.)'], f1['Medidor']) == (10.34, 1.034, 'L-F1')
    assert f1['Fecha y hora de la máxima'] == '2026-07-02 20:00:00'
    assert (f1['Clientes fijos'], f1['P de fijas (kW)'], f1['Cuadra'], f1['Estado']) == (1, 400.0, 'sí', 'OK')
    assert (maximas[0]['Cuadra'], maximas[0]['Estado']) == ('no', 'FALLO_VALIDACION_NATIVA_EN_EL_PROYECTO')

    fijas = _filas(Path(resumen['libro']), HOJA_FIJAS)
    assert len(fijas) == 3
    c = next(f for f in fijas if f['Ajuste'] == 'Recalibración 3')
    # Lo escrito en la calibración (su derivación) manda sobre el registro del plan.
    assert (c['Alimentador'], c['Suministro'], c['Nombre'], c['SED']) == ('F1', 'C1', 'Cliente uno', 'S2')
    assert (c['Alimentador del libro'], c['Alimentador en la red']) == ('OTRO', 'F1')
    assert (c['P (kW)'], c['Q (kvar)'], c['fp'], c['Método']) == (400.0, 300.0, 0.8, 'REGISTRO_DEL_INSTANTE')
    assert c['Nota'] == 'el libro lo pone en OTRO'


def test_006_rf49_la_calibracion_aplicada_deja_su_libro_en_la_salida(tmp_path):
    from convertersmartgrid.presentacion.web.services import _libro_de_entradas

    a, b = tmp_path / 'espacio_a', tmp_path / 'espacio_b'
    _ajuste(a, 'aaa', 1, 'F1', tipo='CALIBRACION', numero=0, cuadrado=True, q=50.0, mtime=1_000)
    (b / 'salida').mkdir(parents=True)
    registro: list[str] = []
    ws = SimpleNamespace(root=b, out_dir=b / 'salida')

    destino = _libro_de_entradas(ws, SimpleNamespace(log=registro.append), PROYECTO)

    assert destino == b / 'salida' / f'entradas_calibracion_{PROYECTO}.xlsx' and destino.is_file()
    assert registro == [f'Libro de entradas de la calibración: {destino.name} (1 alimentadores, 1 clientes fijos).']
    # Sin ningún ajuste aplicado del proyecto, se dice y la calibración sigue.
    registro.clear()
    assert _libro_de_entradas(ws, SimpleNamespace(log=registro.append), 'SIN_AJUSTES') is None
    assert 'no se escribió' in registro[0]

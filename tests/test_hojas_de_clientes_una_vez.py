"""039:RF-48: las hojas de un libro de clientes se reconocen una sola vez por libro, no una vez por alimentador.

Pisco, 2026-12-04: con la máxima propia cada alimentador busca sus fijas en su propio instante, y el plan del ajuste
leía todas las hojas de cada libro de clientes 22 veces (más de 5 minutos sin avanzar).
"""
from __future__ import annotations

import os
from datetime import datetime

import pytest
from test_oraculo_calibracion import _libro


def _clientes(ruta):
    _libro(ruta, {
        'resumen': [['Nis', 'EA'], ['999', 1.0]],
        'Admacon': [['CLIENTE', 281000289, '', 'CONCESION'], [''], ['SUMINISTRADOR'], [''],
                    ['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'ERC', 'POT'],
                    [281000289, '23/01/2026', '12:15', 3.0, 1.0, 0.0, 12.0],
                    [281000289, '24/01/2026', '12:15', 4.0, 2.0, 0.0, 16.0]],
        'Otro': [['CLIENTE', 181000546, '', 'CONCESION'], [''], ['SUMINISTRADOR'], [''],
                 ['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'ERC', 'POT'],
                 [181000546, '23/01/2026', '12:15', 1.0, 0.5, 0.0, 4.0]]})


def test_039_rf48_cada_alimentador_en_su_instante_lee_las_cabeceras_una_vez(tmp_path, monkeypatch):
    """039:RF-48 — dos alimentadores con su propio instante sobre el mismo libro: las cabeceras de las hojas se leen
    una vez, y cada uno recibe el registro de su instante."""
    from convertersmartgrid.aplicacion import demanda_medida as dm

    ruta = tmp_path / 'c.xlsx'
    _clientes(ruta)
    dm._CLAVES_POR_LIBRO.clear()
    leidas = []
    original = dm.iterar_filas_de_hoja
    monkeypatch.setattr(dm, 'iterar_filas_de_hoja', lambda libro, hoja: (leidas.append(hoja), original(libro, hoja))[1])
    uno, _ = dm.registros_de_maxima(ruta, {'281000289': 12.0}, instante=datetime(2026, 1, 23, 12, 15),
                                    solo_instante=True)
    otro, _ = dm.registros_de_maxima(ruta, {'281000289': 16.0, '181000546': 4.0},
                                     instante=datetime(2026, 1, 24, 12, 15), solo_instante=True)
    assert uno['281000289'] == ('23/01/2026 12:15', pytest.approx(4.0), pytest.approx(12.0))
    assert otro['281000289'] == ('24/01/2026 12:15', pytest.approx(8.0), pytest.approx(16.0))
    assert otro['181000546'] is None
    assert sorted(leidas) == ['Admacon', 'Otro'], 'cada hoja se reconoce una sola vez'


def test_039_rf48_un_libro_que_cambia_se_lee_otra_vez(tmp_path):
    """039:RF-48 — la clave del libro es su ruta con su tamaño y su fecha: si se reemplaza, sus hojas se leen de nuevo."""
    from convertersmartgrid.aplicacion import demanda_medida as dm

    ruta = tmp_path / 'c.xlsx'
    _clientes(ruta)
    dm._CLAVES_POR_LIBRO.clear()
    dm.registros_de_maxima(ruta, {'281000289': 12.0}, instante=datetime(2026, 1, 23, 12, 15), solo_instante=True)
    _libro(ruta, {'Nuevo': [['CLIENTE', 281000289], [''], [''], [''],
                            ['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'ERC', 'POT'],
                            [281000289, '23/01/2026', '12:15', 5.0, 1.0, 0.0, 20.0]]})
    st = ruta.stat()
    os.utime(ruta, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
    reg, _ = dm.registros_de_maxima(ruta, {'281000289': 20.0}, instante=datetime(2026, 1, 23, 12, 15),
                                    solo_instante=True)
    assert reg['281000289'] == ('23/01/2026 12:15', pytest.approx(4.0), pytest.approx(20.0))

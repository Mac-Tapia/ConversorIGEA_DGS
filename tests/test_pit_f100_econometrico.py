"""Spec 107 (RF-236): los modelos econométricos del F-107 estimados sobre la historia del F-104.

Sintéticas: la ecuación en la notación de la hoja, una historia inventada con su modelo exacto y la muestra declarada.
Real: el F-100 de la modificación 2025 (``CSG_PIT_F100_MOD``), con su propia historia y la muestra 1997-2022: los seis
modelos dan el R², el F y las t que entregó la empresa (la historia se revisó en algunos años: tolerancia del 1 %).
"""
from __future__ import annotations

import math
import os
import shutil
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_econometrico as eco  # noqa: E402
from convertersmartgrid.adaptadores.pit import f100_periodo as f100  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.dominio.pit import PitError  # noqa: E402

F100_MOD = os.environ.get('CSG_PIT_F100_MOD')


def test_107_rf236_la_ecuacion_en_la_notacion_de_la_hoja():
    """107:RF-219/236 — logaritmos, rezagos, la constante, AR(1) y el impulso de un año; lo desconocido es un error."""
    ec = eco.parsear('LOG(VENTAS) C\nLOG(TARIFA(-1))\nLOG(PBI)\nLOG(CLIENTES)\nAR(1)')
    assert ec.dependiente == eco.Termino('VENTAS', log=True) and ec.constante and ec.ar1
    assert ec.terminos[0] == eco.Termino('TARIFA', rezago=1, log=True)
    ec = eco.parsear('VENTAS C \nPBI(-1)\nTARIFA\nPOBLACIÓN\nD2015')
    assert ec.terminos == [eco.Termino('PBI', rezago=1), eco.Termino('TARIFA'), eco.Termino('POBLACION'),
                           eco.Termino('D2015', impulso=2015)]
    for malo in ('VENTAS C LLUVIA', 'VENTAS C MA(1)', ''):
        with pytest.raises(PitError):
            eco.parsear(malo)


def test_107_rf236_mco_y_ar1_recuperan_su_modelo():
    """107:RF-219/236 — una historia hecha con su modelo: MCO recupera los coeficientes con R² 1; con errores AR(1), la
    máxima verosimilitud da ρ cerca del verdadero y cinco t (constante, dos explicativas, AR(1) y SIGMASQ). La muestra
    declarada deja fuera los años que no entran."""
    pbi = {a: 100.0 + 7 * (a - 1990) + (a % 3) for a in range(1990, 2021)}
    tarifa = {a: 30.0 + ((a * 7) % 5) for a in range(1990, 2021)}
    ventas = {a: 50.0 + 2.0 * pbi[a] - 3.0 * tarifa[a] for a in range(1990, 2021)}
    hist = {'PBI': pbi, 'TARIFA': tarifa, 'VENTAS': ventas}
    aj = eco.estimar(eco.parsear('VENTAS C PBI TARIFA'), hist, hasta=2015)
    assert aj['muestra'] == (1990, 2015) and aj['n'] == 26
    assert [round(b, 6) for b in aj['coeficientes']] == [50.0, 2.0, -3.0] and aj['r2'] > 0.999999
    import numpy as np
    u, ruido = 0.0, list(np.random.default_rng(7).normal(size=31))
    con_ar = {}
    for i, a in enumerate(range(1990, 2021)):
        u = 0.6 * u + 5 * ruido[i]
        con_ar[a] = ventas[a] + u
    aj = eco.estimar(eco.parsear('VENTAS C PBI TARIFA AR(1)'), {**hist, 'VENTAS': con_ar})
    assert len(aj['t']) == 3 + 2 and 0.2 < aj['rho'] < 0.95
    assert eco.proyectar(eco.parsear('VENTAS C PBI TARIFA'), eco.estimar(eco.parsear('VENTAS C PBI TARIFA'), hist),
                         hist, 2030) is None                       # sin explicativas de 2030: no se inventa


def test_107_rf236_la_muestra_se_declara_y_se_comprueba(tmp_path):
    """107:RF-219/236 — la muestra del F-107 en los ajustes del F-100 entra en la huella; una muestra al revés se rechaza."""
    f100.guardar_ajustes(tmp_path, f107_muestra={'desde': 1997, 'hasta': 2022})
    assert f100.leer_ajustes(tmp_path)['f107_muestra'] == {'desde': 1997, 'hasta': 2022}
    with pytest.raises(PitError):
        f100.guardar_ajustes(tmp_path, f107_muestra={'desde': 2022, 'hasta': 1997})
    with pytest.raises(PitError):
        f100.guardar_ajustes(tmp_path, f107_muestra={'inicio': 1997})


#: Lo que entregó la empresa en el F-107 de la modificación 2025: R², F y las t de cada modelo, en su orden.
ENTREGADO = {
    'C': (0.987, 289.1582, [3.2029, -2.7126, 2.5332, 1.7361, 9.0222, 2.4483]),
    'D': (0.8871, 57.6174, [5.4704, -4.3308, 2.0647, -0.0495]),
    'E': (0.9754, 150.9638, [1.8829, -1.964, 2.087, 1.1073, 10.1509, 2.9952]),
    'F': (0.9399, 82.0616, [7.1368, 6.9595, -5.3654, -2.8798, 1.3664]),
    'G': (0.9276, 64.0851, [7.7019, 2.0409, -6.1301, 0.2745, 1.4858]),
    'H': (0.9161, 80.098, [7.2139, -6.3993, 14.1394, 2.0407]),
}


def test_107_rf236_los_seis_modelos_de_la_modificacion_2025(tmp_path):
    """107:RF-219/236 — con la historia del F-104 de la modificación 2025 y la muestra 1997-2022, cada modelo de su
    cabecera da su R², su F y sus t (al 1 %: la historia se revisó en algunos años); las proyecciones sin explicativas
    futuras quedan vacías con su motivo."""
    if not F100_MOD:
        pytest.skip('CSG_PIT_F100_MOD: la modificación 2025 del F-100')
    plantilla = tmp_path / 'F-100_MOD.xlsx'                         # el libro oficial, solo en copia
    shutil.copyfile(F100_MOD, plantilla)
    clas = fp.clasificar_libro(plantilla)
    h = clas.hoja('F-107')
    wb = openpyxl.load_workbook(plantilla, keep_links=False)
    celdas, motivos = eco.econometrico('^F-104$', {'ajustes': {'f107_muestra': {'desde': 1997, 'hasta': 2022}}})(
        wb, h, clas, 0)
    guardado = openpyxl.load_workbook(plantilla, read_only=True, data_only=True)
    filas = {r: list(fila) for r, fila in enumerate(guardado['F-107'].iter_rows(values_only=True), start=1)}
    guardado.close()
    def fila_de(texto: str, columna: int = 0, desde: int = 1) -> int:
        return next(r for r in sorted(filas) if r >= desde and fp.normal(str(filas[r][columna] or '')).startswith(texto))
    r_r2, r_f = fila_de('determinacion'), fila_de('valor', desde=fila_de('estadistico f'))
    r_t = fila_de('variable 1')
    errores = []
    for letra, (r2, f, ts) in ENTREGADO.items():
        c = fp.numero(letra)
        if not math.isclose(celdas[(r_r2, c)], r2, abs_tol=6e-4):
            errores.append(f'{letra} R² {celdas[(r_r2, c)]:.4f} ≠ {r2}')
        if not math.isclose(celdas[(r_f, c)], f, rel_tol=0.01):
            errores.append(f'{letra} F {celdas[(r_f, c)]:.4f} ≠ {f}')
        for i, t in enumerate(ts):
            v = celdas.get((r_t + 2 * i, c))
            if v is None or not math.isclose(v, t, rel_tol=0.01, abs_tol=2e-3):
                errores.append(f'{letra} t{i + 1} {v} ≠ {t}')
    assert not errores, errores
    assert all('explicativas proyectadas' in motivos[x] for x in ENTREGADO), motivos

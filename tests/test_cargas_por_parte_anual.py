"""Spec 030, RF-29 a RF-32: cada parte anual de una carga del libro va a DIgSILENT como su carga, con un nombre corto
(iniciales, alimentador, año y parte), sin que la regla de duplicados las junte; y «Con proyecto» puede quedarse en sus
casos, sin las carpetas de los años."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import cargas_pf as c

RAIZ = Path(__file__).resolve().parents[1]

CABECERA = ['N°', 'EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon', 2026, 2027, 2028, 2029, 'TOTAL']


def _libro(*filas):
    """Las filas de un libro de solicitudes sintético: (exp, descripción, troncal, lat, lon, {año: kW})."""
    cuerpo = []
    for n, (exp, desc, troncal, lat, lon, partes) in enumerate(filas, 1):
        anios = [partes.get(a, 0) for a in (2026, 2027, 2028, 2029)]
        cuerpo.append([n, exp, desc, sum(anios), troncal, lat, lon, *anios, sum(anios)])
    filas_leidas, errores = c.leer_hoja_nuevas(CABECERA, cuerpo, 'Hoja', fp_por_defecto=0.95)
    assert errores == []
    return filas_leidas


def test_030_rf29_rf30_una_carga_por_parte_anual_con_su_nombre_corto():
    """030:RF-29, RF-30 — la fila de tres partes da tres cargas, una por año, con su kW y su año; la de una sola parte,
    una carga sin número de parte. Los nombres son las iniciales del cliente, el alimentador y el año."""
    filas = _libro(('E-1', 'CONDOMINIO MARINO', 'F209', -13.70, -76.20, {2027: 2000, 2028: 1500, 2029: 500}),
                   ('E-2', 'SU Granja Norte S.A.C.', 'F209', -13.80, -76.10, {2027: 600}))
    avisos: list[str] = []
    salida = c.cargas_por_parte_anual(filas, avisos)
    assert [(x.sed, x.kw, x.anio_ingreso, x.parte) for x in salida] == [
        ('CM_F209_27_1', 2000.0, 2027, 1), ('CM_F209_28_2', 1500.0, 2028, 2), ('CM_F209_29_3', 500.0, 2029, 3),
        ('GN_F209_27', 600.0, 2027, 0)]
    # Cada parte entra en su año con su potencia, y sus kvar en la misma proporción que la fila.
    assert [x.etapas for x in salida[:3]] == [((2027, 2000.0),), ((2028, 1500.0),), ((2029, 500.0),)]
    assert sum(x.kvar for x in salida[:3]) == pytest.approx(filas[0].kvar)
    # Conservan la descripción, el expediente, el punto y la fila del libro de la que salen.
    assert {(x.descripcion, x.expediente, x.lat, x.grupo_partes) for x in salida[:3]} == {
        ('CONDOMINIO MARINO', 'E-1', -13.70, filas[0].grupo_partes)}
    assert any('3 partes por año' in a for a in avisos)
    assert max(len(x.sed) for x in salida) <= c.LARGO_NOMBRE_PF


def test_030_rf29_iniciales_del_cliente_sin_razon_social_ni_lugar():
    """030:RF-29 — las iniciales salen de lo que distingue al cliente: sin «SU», la razón social, la potencia ni el
    lugar tras la coma, y una palabra escrita junta se parte por sus mayúsculas."""
    assert c.iniciales_del_cliente('EMPRESA EXPORTADORA DEL SUR SAC, El Puerto – Pueblo') == 'ES'
    assert c.iniciales_del_cliente('SU-443.12 a 1500 kW-PlantaRojaMinera-Lugar') == 'PRM'
    assert c.iniciales_del_cliente('SU Inversiones Altas S.A.C.') == 'IA'
    assert c.iniciales_del_cliente('') == 'C'


def test_030_rf29_la_sigla_y_la_sed_mandan_y_dos_clientes_no_comparten_nombre():
    """030:RF-29 — con sigla (093:RF-1) el nombre parte de ella; una fila con su SED (ampliación de una existente) no se
    renombra; dos clientes distintos con las mismas iniciales se distinguen con un número tras ellas."""
    cab = ['SIGLAS DE CARGA', 'SED', 'DESCRIPCION', 'Kw', 'TRONCAL', 'Lat', 'Lon', 2027, 2028]
    cuerpo = [['PI_15', '', 'Cliente Uno', 300, 'F1', -13.7, -76.2, 100, 200],
              ['', 'SE0007', 'Ampliacion de SE0007', 50, 'F1', -13.7, -76.3, 50, 0],
              ['', '', 'Agricola Bella', 80, 'F1', -13.6, -76.2, 80, 0],
              ['', '', 'Avicola Brava', 90, 'F1', -13.5, -76.2, 90, 0]]
    filas, errores = c.leer_hoja_nuevas(cab, cuerpo, 'Hoja')
    assert errores == []
    nombres = [x.sed for x in c.cargas_por_parte_anual(filas)]
    assert nombres == ['PI_15_F1_27_1', 'PI_15_F1_28_2', 'SE0007', 'AB_F1_27', 'AB2_F1_27']


def test_030_rf31_las_partes_de_una_fila_no_son_duplicadas_pero_las_de_otra_si():
    """030:RF-31 — las partes de una fila, en el mismo punto, son cargas distintas para la regla de duplicados (099:RF-1,
    RF-14); dos filas distintas en el mismo punto siguen siendo la misma carga, como antes."""
    filas = _libro(('E-1', 'CONDOMINIO MARINO', 'F209', -13.70, -76.20, {2027: 2000, 2028: 1500}),
                   ('E-2', 'Granja Alta', 'F209', -13.80, -76.10, {2027: 100}),
                   ('E-3', 'Granja Alta', 'F209', -13.80, -76.10, {2027: 120}))
    nuevas = [x.para_pf() for x in c.cargas_por_parte_anual(filas)]
    assert c.duplicadas_por_cliente(nuevas) == {'GA_F209_27': 'GA2_F209_27'}
    assert c.partes_de_la_misma_fila(nuevas[0], nuevas[1])
    assert not c.partes_de_la_misma_fila(nuevas[2], nuevas[3])
    assert not c.partes_de_la_misma_fila(nuevas[0], nuevas[0])


def test_030_rf30_sin_partes_por_anio_el_libro_se_lee_como_antes(tmp_path):
    """030:RF-30 — sin ``por_parte_anual`` (el PIT y el F-100 leen el libro entero) nada se parte ni se renombra; con
    él, cada parte también la reclama el libro por su nombre (099:RF-13)."""
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(CABECERA)
    ws.append([1, 'E-1', 'CONDOMINIO MARINO', 3500, 'F209', -13.7, -76.2, 0, 2000, 1500, 0, 3500])
    ruta = tmp_path / 'libro.xlsx'
    wb.save(ruta)
    entero = c.leer_nuevas(ruta)
    assert [(x.sed, x.kw) for x in entero.filas] == [('CONDOMINIO MARINO', 3500.0)]
    partes = c.leer_nuevas(ruta, por_parte_anual=True)
    assert [x.sed for x in partes.filas] == ['CM_F209_27_1', 'CM_F209_28_2']
    assert {r['sed'] for r in partes.del_libro} >= {'CONDOMINIO MARINO', 'CM_F209_27_1', 'CM_F209_28_2'}


def test_030_rf31_el_guion_no_toma_una_parte_por_otra(monkeypatch):
    """030:RF-31 — en el guion, la huella de la carga guarda su fila y su parte: la otra parte de la misma fila en el
    mismo punto no la reconoce como suya."""
    sys.path.insert(0, str(RAIZ / 'tools'))
    import cargas_pf as guion

    filas = _libro(('E-1', 'CONDOMINIO MARINO', 'F209', -13.70, -76.20, {2027: 2000, 2028: 1500}))
    uno, dos = (x.para_pf() for x in c.cargas_por_parte_anual(filas))
    huella = guion.huella_de_la_fila(uno)
    assert huella['grupo_partes'] == uno['grupo_partes'] and huella['parte'] == 1
    assert guion.partes_de_la_misma_fila(dos, {**huella, 'sed': uno['sed']})


def test_030_rf29_el_plan_del_modulo_parte_solo_si_se_pide(monkeypatch, tmp_path):
    """030:RF-29, RF-30 — la ruta del plan de «Cargas en DIgSILENT» pasa ``por_parte_anual`` al lector; sin el campo,
    el módulo lee el libro como siempre."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv('CSG_WEB_FRONTEND', str(tmp_path / 'sin_front'))
    vistos = []
    monkeypatch.setattr(services, 'cargas_plan', lambda *a, **k: vistos.append(k.get('por_parte_anual')) or {'token': 't'})
    with TestClient(create_app(tmp_path / 'web')) as cliente:
        wid = cliente.post('/api/workspaces', json={'name': 'cargas'}).json()['id']
        _plan(cliente, wid)
    assert vistos == [False, True]


def _plan(cliente, wid):
    for extra in ({}, {'por_parte_anual': 'true'}):
        r = cliente.post(f'/api/workspaces/{wid}/lote/plan', data={'project': 'P', 'feeders': ['F1'], **extra},
                         files={'create_file': ('libro.xlsx', b'x')})
        assert r.status_code == 200, r.text

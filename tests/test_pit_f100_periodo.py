"""Spec 107 (RF-210 a RF-236): el F-100 vigente como plantilla del periodo nuevo.

Sintéticas: un libro pequeño con hojas de entrada (medición cada 15 minutos, historia de ventas por año, tendencias),
de cálculo y un parámetro, con nombres inventados. Reales: el F-100 vigente (``CSG_PIT_F100``) para la clasificación y
el recálculo, y el de la modificación 2025 (``CSG_PIT_F100_MOD``) para las tendencias del F-106.
"""
from __future__ import annotations

import hashlib
import math
import os
import types
from datetime import datetime, timedelta
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_periodo as f100  # noqa: E402
from convertersmartgrid.adaptadores.pit import f100_productores as prod  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.adaptadores.pit.recalculo import NA, NOMBRE, Libro  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
REGLAS = [{'hojas': '^Medicion$', 'clase': 'medicion'}, {'hojas': '^Hist$', 'clase': 'ventas'}]


def _plantilla(ruta: Path, *, anio: int = 2022, lecturas: int = 8) -> Path:
    """Un libro de formatos de juguete: Medicion (entrada, lista con fechas), Hist (años y ventas, TOTAL fórmula),
    Tend (tendencias por año y R²), Calc (cálculo) y Param (un selector suelto)."""
    wb = openpyxl.Workbook()
    m = wb.active
    m.title = 'Medicion'
    m['C1'], m['C2'] = 'SET UNO', 'Barra 10kV'
    m['B3'], m['C3'], m['D3'] = 'Fecha y Hora', 'kWh', 'kVARh'
    inicio = datetime(anio, 1, 1, 0, 15)
    for i in range(lecturas):
        m.cell(4 + i, 1, i + 1)
        m.cell(4 + i, 2, inicio + timedelta(minutes=15 * i))
        m.cell(4 + i, 3, 100.0 + i)
        m.cell(4 + i, 4, 10.0 + i)
    fin = 3 + lecturas
    m.cell(fin + 1, 3, f'=SUM(C4:C{fin})')
    m.cell(fin + 1, 4, f'=MAX(D4:D{fin})')
    h = wb.create_sheet('Hist')
    h['A1'] = f'VENTAS — RCD 217-2013 (año base {anio})'
    h['A3'], h['B3'], h['C3'], h['D3'] = 'AÑO', 'MT', 'BT', 'TOTAL VENTAS'
    for i, a in enumerate(range(anio - 4, anio + 1)):
        h.cell(4 + i, 1, a)
        h.cell(4 + i, 2, 1000.0 + 100 * i)
        h.cell(4 + i, 3, 500.0 + 50 * i)
        h.cell(4 + i, 4, f'=B{4 + i}+C{4 + i}')
    t = wb.create_sheet('Tend')
    t['A3'], t['B3'], t['C3'] = 'AÑO', 'Lineal', 'Exponencial'
    t['A4'] = anio
    for i in range(1, 4):
        t.cell(4 + i, 1, f'=A{3 + i}+1')
    for i in range(4):
        t.cell(4 + i, 2, 9999.0)
        t.cell(4 + i, 3, 8888.0)
    t['A9'], t['B9'], t['C9'] = 'DETERMINACION (r2)', 0.5, 0.5
    c = wb.create_sheet('Calc')
    c['A1'] = 'CÁLCULO'
    c['B2'] = "=Medicion!C" + str(fin + 1) + "*0.25"
    c['B3'] = "=SUMIF(Hist!A4:A8,\">=\"&(Hist!A8-1),Hist!D4:D8)"
    c['B4'] = "=IFERROR(VLOOKUP(Hist!A8,Hist!A4:D8,4,FALSE),0)"
    c['B5'] = "=Tend!B4+Param!B2"
    p = wb.create_sheet('Param')
    p['A2'], p['B2'] = 'Selector', 1
    wb.save(ruta)
    return ruta


def _ventas(ruta: Path, anios: range) -> Path:
    wb = openpyxl.Workbook()
    s = wb.active
    s.title = 'Ventas'
    s.append(['Comercial de la empresa'])
    s.append(['Año', 'MT', 'BT'])
    for a in anios:
        s.append([a, 2000.0 + (a - anios[0]) * 10, 700.0 + (a - anios[0])])
    wb.save(ruta)
    return ruta


def _medicion(ruta: Path, anio: int, lecturas: int) -> Path:
    wb = openpyxl.Workbook()
    s = wb.active
    s.append(['', 'SET UNO', 'SET UNO'])
    s.append(['', 'Barra 10kV', 'Barra 10kV'])
    s.append(['Fecha y Hora', 'kWh', 'kVARh'])
    for i in range(lecturas):
        s.append([datetime(anio, 1, 1, 0, 15) + timedelta(minutes=15 * i), 50.0 + i, 5.0 + i])
    wb.save(ruta)
    return ruta


def test_107_rf210_rf211_rf212_clasifica_entradas_calculo_origenes_y_anios(tmp_path):
    """107:RF-210/211/212 — cada hoja con sus celdas de entrada y de cálculo, de qué hojas toma y el año base
    (el de la medición) con los años de cabecera; el índice 1..n, el título y el selector suelto no son datos."""
    clas = fp.clasificar_libro(_plantilla(tmp_path / 'f.xlsx'))
    tipos = {h.nombre: h.tipo for h in clas.hojas}
    assert tipos == {'Medicion': 'mixta', 'Hist': 'mixta', 'Tend': 'mixta', 'Calc': 'calculo', 'Param': 'parametros'}
    med = clas.hoja('Medicion')
    assert [c.letra for c in med.columnas_entrada] == ['B', 'C', 'D']
    assert med.columnas_entrada[1].cabecera == 'SET UNO | Barra 10kV | kWh'
    assert clas.hoja('Calc').origenes == ['Hist', 'Medicion', 'Param', 'Tend']
    assert clas.hoja('Param').a_dict()['parametros'] == {'B2': 1}
    assert clas.anio_base == 2022
    assert clas.hoja('Hist').anios_cabecera == [2018, 2019, 2020, 2021, 2022]
    assert clas.orden_de_calculo().index('Calc') > max(clas.orden_de_calculo().index(n) for n in ('Hist', 'Medicion'))


def test_107_rf213_rf214_construye_sin_copiar_el_periodo_anterior(tmp_path):
    """107:RF-213/214 — años desplazados, cada entrada con su fuente o vacía como hueco con su motivo (nunca el
    valor anterior), fórmulas idénticas antes y después y la plantilla sin tocar."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    sha = hashlib.sha256(plantilla.read_bytes()).hexdigest()
    ventas = _ventas(tmp_path / 'ventas.xlsx', range(2020, 2026))
    res = fp.construir_libro(plantilla, tmp_path / 'out' / 'nuevo.xlsx', anio_base=2025,
                             fuentes={'ventas': ventas, 'medicion': None}, reglas=REGLAS,
                             motivos={'medicion': 'falta la medición'})
    assert hashlib.sha256(plantilla.read_bytes()).hexdigest() == sha
    assert res['desplazamiento'] == 3 and res['formulas_iguales']
    assert res['formulas'] == {n: {'antes': a['antes'], 'despues': a['antes']} for n, a in res['formulas'].items()}
    wb = openpyxl.load_workbook(tmp_path / 'out' / 'nuevo.xlsx')
    hist = wb['Hist']
    assert [hist.cell(r, 1).value for r in range(4, 9)] == [2021, 2022, 2023, 2024, 2025]
    # 2021-2025 en la fuente: MT y BT del año desplazado; la TOTAL sigue siendo la fórmula.
    assert hist['B4'].value == 2010.0 and hist['C8'].value == 705.0 and hist['D4'].value == '=B4+C4'
    assert hist['A1'].value == 'VENTAS — RCD 217-2013 (año base 2022)'          # el título no se mueve
    med = wb['Medicion']
    assert all(med.cell(r, c).value is None for r in range(4, 12) for c in (2, 3, 4))   # sin medición: vacía
    assert med['A4'].value == 1                                                       # el índice se conserva
    assert wb['Param']['B2'].value == 1                                               # el parámetro se conserva
    assert wb.calculation.fullCalcOnLoad is True
    por_hoja = {h['hoja']: h for h in res['hojas']}
    assert por_hoja['Medicion']['estado'] == 'sin_fuente'
    assert {x['motivo'] for x in por_hoja['Medicion']['huecos']} == {'falta la medición'}
    assert por_hoja['Hist']['estado'] == 'actualizada'
    # La hoja sin regla también queda vacía, con su motivo.
    assert por_hoja['Tend']['estado'] == 'sin_fuente'
    assert wb['Tend']['B4'].value is None
    assert 'ninguna fuente' in por_hoja['Tend']['motivo']


def test_107_rf215_lista_por_orden_y_huecos_de_filas(tmp_path):
    """107:RF-215 — una hoja sin etiqueta única por fila (la medición) se escribe en el orden de la fuente, columna a
    columna por su rótulo; si la fuente trae menos filas, el resto queda vacío y se cuenta como hueco."""
    plantilla = _plantilla(tmp_path / 'f.xlsx', lecturas=8)
    med = _medicion(tmp_path / 'm.xlsx', 2025, 6)
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2025, fuentes={'medicion': med},
                             reglas=REGLAS)
    ws = openpyxl.load_workbook(tmp_path / 'n.xlsx')['Medicion']
    assert ws['B4'].value == datetime(2025, 1, 1, 0, 15) and ws['C4'].value == 50.0 and ws['D9'].value == 10.0
    assert ws['C10'].value is None and ws['C11'].value is None
    hoja = next(h for h in res['hojas'] if h['hoja'] == 'Medicion')
    assert hoja['estado'] == 'actualizada'
    assert sum(x['celdas'] for x in hoja['huecos']) == 6                 # 2 filas × 3 columnas sin valor


def test_107_rf216_recalculo_en_python(tmp_path):
    """107:RF-216 — el evaluador calcula las hojas pedidas desde el libro escrito, con SUMIF, VLOOKUP, IFERROR y
    referencias entre hojas; una función desconocida da #NAME? y se nombra, sin inventar el valor."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    wb = openpyxl.load_workbook(plantilla)
    libro = Libro.de_openpyxl(wb)
    v = libro.calcular_hoja('Calc')
    assert v[(2, 2)] == pytest.approx(sum(100.0 + i for i in range(8)) * 0.25)
    assert v[(3, 2)] == pytest.approx((1300 + 650) + (1400 + 700))
    assert v[(4, 2)] == pytest.approx(1400 + 700)
    assert v[(5, 2)] == pytest.approx(9999.0 + 1)
    raro = Libro({'H': {(1, 1): '=FUNCIONRARA(1)', (1, 2): '=VLOOKUP(9,A5:B6,2,FALSE)', (1, 3): '=A1&"x"'}})
    assert raro.valor('H', 1, 1) == NOMBRE and 'FUNCIONRARA' in raro.desconocidas
    assert raro.valor('H', 1, 2) == NA
    assert raro.valor('H', 1, 3) == NOMBRE


def test_107_rf218_tendencias_ajustadas_por_el_conversor(tmp_path):
    """107:RF-218 — el F-106 lo calcula el conversor: cada forma ajustada sobre las ventas totales de la hoja de
    historia ya escrita, por año del horizonte, con su R²; no se copia el patrón del libro."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    ventas = _ventas(tmp_path / 'v.xlsx', range(2020, 2026))
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2025, fuentes={'ventas': ventas},
                             reglas=REGLAS, productores_hoja=[('^Tend$', prod.tendencias('^Hist$'))])
    ws = openpyxl.load_workbook(tmp_path / 'n.xlsx')['Tend']
    # Historia 2021-2025: total = 2700 + 11·(año − 2020) → la lineal la reproduce y su R² es 1.
    for r, anio in zip(range(4, 8), range(2025, 2029)):
        assert ws.cell(r, 2).value == pytest.approx(2700 + 11 * (anio - 2020))
    assert ws['B9'].value == pytest.approx(1.0)
    assert ws['C4'].value != 8888.0 and ws['C4'].value == pytest.approx(2755, rel=1e-3)
    assert next(h for h in res['hojas'] if h['hoja'] == 'Tend')['estado'] == 'actualizada'


def _espacio(tmp_path: Path) -> Path:
    raiz = tmp_path / 'espacio'
    raiz.mkdir()
    return raiz


def _config(tmp_path: Path) -> dict:
    return {'esquema': 'pit_f100_fuentes_v1',
            'fuentes': [{'clase': 'f100', 'rotulo': 'F-100 vigente', 'plantilla': True},
                        {'clase': 'medicion', 'rotulo': 'Medición', 'tambien': ['demanda']},
                        {'clase': 'ventas', 'rotulo': 'Ventas'}],
            'reglas': REGLAS, 'productores': [{'hojas': '^Tend$', 'productor': 'tendencias', 'historia': '^Hist$'}],
            'calcular': ['^Calc$']}


def test_107_rf222_rf223_rf224_construccion_en_el_espacio_por_huella(tmp_path, monkeypatch):
    """107:RF-222/223/224 — con las fuentes del espacio el libro se construye; con la misma huella no se
    repite; al reemplazar una fuente se rehace y la hoja que no cambió de fuente queda «sin cambios»; una fuente ya
    cargada para otro módulo (clase «demanda») vale para la medición, con su origen a la vista."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    raiz = _espacio(tmp_path)
    config = _config(tmp_path)
    monkeypatch.setattr(f100, 'cargar_config', lambda ruta=None: config)
    sin = f100.construir_en_espacio(raiz, config=config)
    assert sin['libro'] is None and 'F-100 vigente' in sin['motivo']
    fe.registrar(raiz, 'f100', _plantilla(tmp_path / 'F-100_AREA.xlsx'))
    fe.registrar(raiz, 'demanda', _medicion(tmp_path / 'm.xlsx', 2025, 8))
    fe.registrar(raiz, 'ventas', _ventas(tmp_path / 'v.xlsx', range(2020, 2026)))
    filas = {f['clase']: f for f in f100.fuentes_del_espacio(raiz, config)}
    assert filas['medicion']['cargada'] and filas['medicion']['origen'] == 'demanda'
    est = f100.construir_en_espacio(raiz, config=config)
    assert est['anio_base'] == 2025 and est['libro'] == 'F-100_AREA_periodo_2025.xlsx'
    assert (raiz / f100.CARPETA / est['libro']).is_file()
    assert est['cierre']['calculadas'] == ['Calc'] and not est['cierre']['errores_de_calculo']
    assert {h['hoja']: h['estado'] for h in est['hojas']} == {'Medicion': 'actualizada', 'Hist': 'actualizada',
                                                             'Tend': 'actualizada'}
    assert f100.al_dia(raiz, config)
    assert f100.construir_en_espacio(raiz, config=config).get('repetido') is True
    fe.registrar(raiz, 'ventas', _ventas(tmp_path / 'v2.xlsx', range(2019, 2026)))
    otra = f100.construir_en_espacio(raiz, config=config)
    assert not otra.get('repetido')
    estados = {h['hoja']: h['estado'] for h in otra['hojas']}
    assert estados['Medicion'] == 'sin_cambios' and estados['Hist'] == 'actualizada'
    vista = f100.hojas_de_entrada(raiz, config)
    assert vista['al_dia'] and vista['huella'] == otra['huella'] and vista['construido']


def test_107_rf225_subir_una_fuente_reconstruye_sin_pulsar(tmp_path, monkeypatch):
    """107:RF-225/226 — subir una fuente del F-100 por la web deja el libro reconstruido sin llamar a «construir»;
    las rutas dan las fuentes con su estado y las hojas; la web real encadena la subida con la construcción."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import rutas_pit_f100 as rutas
    from convertersmartgrid.presentacion.web.fuentes_api import registrar_rutas_fuentes

    config = _config(tmp_path)
    monkeypatch.setattr(f100, 'cargar_config', lambda ruta=None: config)
    raiz = _espacio(tmp_path)
    ws = types.SimpleNamespace(root=raiz, id='c' * 16)
    trabajos = []

    class Ctx:
        def log(self, _t):
            pass

    def submit(w, tipo, titulo, fn):
        trabajos.append(tipo)
        fn(Ctx())                                              # la cola de juguete corre el trabajo en el acto
        return {'id': f'j{len(trabajos)}'}

    def al_registrar(w, fuente):
        if rutas.es_fuente_f100(fuente.clase):
            rutas.relanzar_si_cambia(submit, w)

    app = FastAPI()
    registrar_rutas_fuentes(app, ws_or_404=lambda wid: ws, guardar_subida=lambda d, s: d.write_bytes(s.file.read()),
                            al_registrar=al_registrar)
    app.include_router(rutas.crear_router_f100(ws_or_404=lambda wid: ws, submit=submit))
    with TestClient(app) as c:
        for clase, ruta in (('f100', _plantilla(tmp_path / 'F-100_X.xlsx')),
                            ('medicion', _medicion(tmp_path / 'm.xlsx', 2025, 8)),
                            ('ventas', _ventas(tmp_path / 'v.xlsx', range(2020, 2026)))):
            r = c.post(f'/api/workspaces/{ws.id}/fuentes', data={'clase': clase},
                       files={'file': (ruta.name, ruta.read_bytes())})
            assert r.status_code == 200, r.text
        assert trabajos == ['pit_f100'] * 3
        estado = c.get(f'/api/pit/f100/{ws.id}').json()
        assert estado['al_dia'] and estado['libro'] == 'F-100_X_periodo_2025.xlsx'
        assert [f['cargada'] for f in estado['fuentes']] == [True, True, True]
        assert {h['hoja'] for h in estado['hojas']} == {'Medicion', 'Hist', 'Tend'}
        # La misma subida otra vez no relanza nada; el botón relanza a mano.
        r = c.post(f'/api/workspaces/{ws.id}/fuentes', data={'clase': 'ventas'},
                   files={'file': ('v.xlsx', (tmp_path / 'v.xlsx').read_bytes())})
        assert trabajos == ['pit_f100'] * 3
        assert c.post(f'/api/pit/f100/{ws.id}/construir', json={'forzar': True}).json()['job'] == 'j4'
        assert c.get(f'/api/pit/f100/{ws.id}/libro').status_code == 200
        r = c.put(f'/api/pit/f100/{ws.id}/ajustes', json={'anio_base': 2026})
        assert r.status_code == 200 and r.json()['job'] == 'j5'
    app_py = (RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'app.py').read_text(encoding='utf-8')
    assert 'relanzar_si_cambia(submit, ws)' in app_py and 'crear_router_f100(' in app_py


def test_107_rf227_configuracion_real_de_fuentes_y_productores():
    """107:RF-227 — la configuración del repositorio da una clase registrable a cada fuente y cada regla, y sus
    productores existen."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe

    config = f100.cargar_config()
    clases = {f['clase'] for f in config['fuentes']}
    assert clases <= set(fe.CLASES) and {r['clase'] for r in config['reglas']} <= clases | {'parametro'}
    assert prod.productores_de_hoja(config)
    assert f100.clases_f100(config) >= {'f100', 'medicion', 'demanda', 'ventas'}


# --- Reales -----------------------------------------------------------------------------------------------------------

F100 = os.environ.get('CSG_PIT_F100')
F100_MOD = os.environ.get('CSG_PIT_F100_MOD')


@pytest.fixture(scope='module')
def clas_vigente():
    if not F100:
        pytest.skip('CSG_PIT_F100: el F-100 vigente publicado')
    return fp.clasificar_libro(F100)


def test_107_rf210_rf212_clasificacion_del_f100_vigente(clas_vigente):
    """107:RF-210/212 — en el F-100 vigente: las hojas de entrada y las de cálculo del análisis del 09-12, el año
    base de su medición y las columnas de entrada del F-113 en sus dos bloques."""
    c = clas_vigente
    tipos = {h.nombre: h.tipo for h in c.hojas}
    entrada = {n for n, t in tipos.items() if t in ('entrada', 'mixta')}
    assert {'Registros', 'F-102', 'F-103', 'F-104', 'F-105', 'F-106', 'F-107', 'F-108', 'Tasas', 'F-113',
            'F-120'} <= entrada
    assert any(n.startswith('Factib.') for n in entrada)
    calculo = {'F-101', 'F-109', 'F-110', 'F-110 (SET)', 'F-111', 'F-112', 'F-114', 'F-115', 'F-116', 'F-116 (SET)',
               'F-117', 'F-118', 'F-119', 'F-120 (SET)', 'F-121', 'F-122'}
    assert all(tipos[n] == 'calculo' for n in calculo)
    assert c.anio_base == 2022
    f113 = {x.letra: x for x in c.hoja('F-113').columnas_entrada}
    for col in ('E', 'F', 'G', 'H', 'I', 'M', 'N', 'AZ'):
        assert f113[col].fila_min == 11
    for col in ('J', 'K', 'L', 'O'):
        assert (f113[col].fila_min, f113[col].fila_max) == (356, 470)
    assert [x.letra for x in c.hoja('F-102').columnas_entrada] == ['D']
    assert [x.letra for x in c.hoja('F-103').columnas_entrada] == ['N', 'O', 'Q', 'R']
    assert [x.letra for x in c.hoja('F-108').columnas_entrada] == ['C', 'G']
    assert c.hoja('F-121').origenes == ['F-111', 'F-117', 'F-120']
    orden = c.orden_de_calculo()
    # F-102 toma de Registros y del F-113; el F-121, del F-120 y este de la cadena F-113 → F-116.
    assert orden.index('Registros') < orden.index('F-102') and orden.index('F-113') < orden.index('F-102')
    assert orden.index('F-113') < orden.index('F-120') < orden.index('F-121')


def test_107_rf216_el_recalculo_reproduce_el_f121_y_el_f122_del_vigente():
    """107:RF-216 — el evaluador del conversor, sobre las fórmulas del F-100 vigente, da los mismos F-121 y F-122 que
    Excel guardó en el libro (toda la cadena desde Registros)."""
    if not F100:
        pytest.skip('CSG_PIT_F100: el F-100 vigente publicado')
    from convertersmartgrid.adaptadores.pit.recalculo import Rango, serial
    wb = openpyxl.load_workbook(F100, keep_links=False)
    libro = Libro.de_openpyxl(wb)
    guardado = openpyxl.load_workbook(F100, read_only=True, data_only=True)
    for hoja in ('F-121', 'F-122'):
        valores = libro.calcular_hoja(hoja)
        cache = {(r, c): v for r, fila in enumerate(guardado[hoja].iter_rows(values_only=True), start=1)
                 for c, v in enumerate(fila, start=1)}
        distintas = []
        for p, v in valores.items():
            g = serial(cache.get(p))
            if p == (1, 38) or isinstance(v, Rango):
                continue                                           # el nombre del fichero (CELL) no es un dato
            if isinstance(g, (int, float)) and isinstance(v, (int, float)):
                igual = math.isclose(g, v, rel_tol=1e-9, abs_tol=1e-9)
            else:
                igual = str(g if g is not None else '') == str(v if v is not None else '') or (g is None and v == 0)
            if not igual:
                distintas.append((p, g, v))
        assert not distintas, f'{hoja}: {len(distintas)} celdas distintas, p. ej. {distintas[:3]}'
    assert not libro.desconocidas


def test_107_rf218_las_tendencias_reproducen_el_f106_de_la_modificacion():
    """107:RF-218 — sobre las ventas del F-105 de la modificación 2025, el ajuste del conversor da las seis curvas de
    su F-106 en todos sus años y su R²."""
    if not F100_MOD:
        pytest.skip('CSG_PIT_F100_MOD: el F-100 de la modificación del PIT con su año base')
    wb = openpyxl.load_workbook(F100_MOD, keep_links=False)
    clas = fp.clasificar_libro(F100_MOD)
    celdas, motivos = prod.tendencias('^F-105$')(wb, clas.hoja('F-106'), clas, 0)
    assert not motivos
    guardado = openpyxl.load_workbook(F100_MOD, read_only=True, data_only=True)['F-106']
    cache = {(r, c): v for r, fila in enumerate(guardado.iter_rows(values_only=True), start=1)
             for c, v in enumerate(fila, start=1)}
    comparadas = 0
    for p, v in celdas.items():
        g = cache.get(p)
        assert isinstance(g, (int, float)), p
        assert v == pytest.approx(g, rel=1e-5, abs=1e-6), (p, g, v)
        comparadas += 1
    assert comparadas == sum(len(f) for f in clas.hoja('F-106').celdas.values())


def test_107_rf213_rf214_rf216_el_vigente_como_plantilla_sin_fuentes(tmp_path, clas_vigente):
    """107:RF-213/214/216 — el F-100 vigente como plantilla de 2026 sin ninguna fuente: todas sus fórmulas
    idénticas, el vigente sin tocar, los años desplazados, ninguna entrada con el valor de 2022 y cada hoja de entrada
    «sin fuente» con su motivo; el F-121 se calcula igual sobre el libro vacío."""
    from convertersmartgrid.adaptadores.pit.recalculo import calcular
    sha = hashlib.sha256(Path(F100).read_bytes()).hexdigest()
    reglas = f100.cargar_config()['reglas']
    res = fp.construir_libro(F100, tmp_path / 'nuevo.xlsx', anio_base=2026, fuentes={}, reglas=reglas,
                             clasificacion=clas_vigente,
                             tras_escribir=lambda wb, _c: calcular(wb, ['F-121'], nombre='nuevo.xlsx'))
    assert hashlib.sha256(Path(F100).read_bytes()).hexdigest() == sha
    assert res['desplazamiento'] == 4 and res['formulas_iguales']
    assert all(v['antes'] == v['despues'] for v in res['formulas'].values())
    assert {h['estado'] for h in res['hojas']} == {'sin_fuente'}
    assert all(h['huecos'] and h['motivo'] for h in res['hojas'])
    assert res['calculado']['hojas']['F-121'] and not res['calculado']['desconocidas']
    wb = openpyxl.load_workbook(tmp_path / 'nuevo.xlsx', read_only=True)
    ws = wb['Registros']
    fila5 = next(ws.iter_rows(min_row=5, max_row=5, values_only=True))
    assert fila5[0] == 1 and all(v is None for v in fila5[1:4])
    tasas = next(wb['Tasas'].iter_rows(min_row=2, max_row=2, values_only=True))
    assert tasas[4] == 2026

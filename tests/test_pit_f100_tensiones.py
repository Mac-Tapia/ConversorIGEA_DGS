"""Spec 107 (RF-235): la tensión de cada barra del F-102 y del F-120 del F-100 nuevo, de la red del área.

Sintética: una plantilla con las dos hojas por barra (sistema, SET, código de barra y tensión) y un libro de red del
área con las barras por su código, y la tensión del modelo del PIT por la carga con que el F-121 casa cada código.
Real (107 T109): la modificación 2025 (``CSG_PIT_F100_MOD``) frente al diagnóstico de su ``.pfd`` (``CSG_PIT_PFD_DIAG``),
porque sus códigos no nombran ninguna barra del modelo y sí casan con sus cargas.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_productores as prod  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402

BARRAS = [('Sur', 'ALFA', 'ALFA0010', 10.0), ('Sur', 'ALFA', 'ALFA0023', 22.9), ('Sur', 'ALFA', 'ALFA0010_2', 10.0),
          ('Norte', 'BETA', 'BETA0013', 13.8)]


def _plantilla(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    for nombre in ('F-102', 'F-120'):
        ws = wb.active if nombre == 'F-102' else wb.create_sheet(nombre)
        ws.title = nombre
        # La serie de años de la cabecera (2025, 2026) es la que da el año base del libro (``_anio_base``): un año
        # suelto no abre serie y la plantilla no se reconocería.
        ws['A5'], ws['B5'], ws['C5'], ws['D5'], ws['E5'], ws['F5'] = ('Sistema', 'SET', 'Barra', 'Tensión (kV)',
                                                                      2025, 2026)
        for i, (sis, st, barra, kv) in enumerate(BARRAS):
            r = 6 + i
            ws.cell(r, 1, sis)
            ws.cell(r, 2, st)
            ws.cell(r, 3, barra)
            ws.cell(r, 4, 99.0)                                       # la del periodo anterior: nunca debe quedar
            ws.cell(r, 5, f'=D{r}*2')
            ws.cell(r, 6, f'=E{r}*2')
    wb.save(ruta)
    return ruta


def _red(ruta: Path, sin: str = '') -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Barras'
    ws.append(['id', 'tipo', 'kv', 'set', 'titular'])
    for _s, st, barra, kv in BARRAS:
        if barra != sin:
            ws.append([barra.lower(), 'barra', kv, st, 'Empresa'])
    wb.save(ruta)
    return ruta


def test_107_rf235_tension_de_cada_barra_desde_la_red_del_area(tmp_path):
    """107:RF-230/235 — cada fila del F-102 y del F-120 toma la tensión de su barra en la red del área, por su código (sin
    distinguir mayúsculas); la barra que la red no trae queda vacía con su motivo y no se deduce del código; sin red,
    toda la columna es hueco con su motivo."""
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    red = _red(tmp_path / 'red.xlsx', sin='BETA0013')
    entorno = {'fuentes': {'red_area': red}, 'contexto': {}, 'motivos': {}}
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2025, fuentes={'red_area': red},
                             reglas=[{'hojas': '^F-1(02|20)$', 'clase': 'red_area'}],
                             productores_hoja=prod.productores_de_hoja(
                                 {'productores': [{'hojas': '^F-1(02|20)$', 'productor': 'tensiones'}]}, entorno))
    wb = openpyxl.load_workbook(tmp_path / 'n.xlsx')
    for hoja in ('F-102', 'F-120'):
        ws = wb[hoja]
        assert [ws.cell(6 + i, 4).value for i in range(len(BARRAS))] == [10.0, 22.9, 10.0, None]
        assert ws['E6'].value == '=D6*2'
    huecos = {(h['hoja'], x['columna']): x['motivo'] for h in res['hojas'] for x in h['huecos']}
    assert set(huecos) == {('F-102', 'D'), ('F-120', 'D')}
    assert 'BETA0013' in huecos[('F-102', 'D')] and 'no se deducen' in huecos[('F-102', 'D')]
    sin = fp.construir_libro(plantilla, tmp_path / 's.xlsx', anio_base=2025, fuentes={'red_area': None},
                             reglas=[{'hojas': '^F-1(02|20)$', 'clase': 'red_area'}],
                             productores_hoja=[('^F-1(02|20)$', prod.tensiones({'fuentes': {}}))])
    assert {x['motivo'] for h in sin['hojas'] for x in h['huecos']} == {'falta la red del área en el espacio'}


def _comparacion() -> dict:
    """Lo que ``estructura_pfd.comparar_f121`` deja de un modelo cuyas barras no se llaman como los códigos: ALFA0010 en
    una carga, ALFA0023 repartida en dos de la misma barra, ALFA0010_2 en dos de tensiones distintas, BETA0013 con
    otro valor (casa por el nombre, no por la P)."""
    def c(nombre, kv, barra):
        return {'carga': nombre, 'p_mw': 1.0, 'kv': kv, 'barra_modelo': barra}
    return {'casos': [{'caso': '2025_D', 'barras': [
        {'barra': 'ALFA0010', 'grupo': 'carga', 'cargas': [c('lod a10', 10.0, 'S1\\1.ElmTerm')]},
        {'barra': 'ALFA0023', 'grupo': 'reparto', 'cargas': [c('lod a23', 22.9, 'S1\\2.ElmTerm'),
                                                             c('lod a23b', 22.9, 'S1\\2.ElmTerm')]},
        {'barra': 'ALFA0010_2', 'grupo': 'reparto', 'cargas': [c('lod x', 10.0, 'S1\\3.ElmTerm'),
                                                               c('lod y', 60.0, 'S1\\4.ElmTerm')]},
        {'barra': 'BETA0013', 'grupo': 'otro_valor', 'cargas': [c('lod b', 13.8, 'S2\\1.ElmTerm')]}]}]}


def test_107_rf235_tension_del_modelo_del_pit_por_la_carga_que_casa_el_f121(tmp_path):
    """107:RF-230/235 — sin la barra en el libro de la red, la tensión es la de la barra del modelo de la carga con que el
    F-121 casa el código (grupos «carga» y «reparto»); con cargas en barras de tensiones distintas queda vacía con ese
    motivo; «otro_valor» no da tensión."""
    from convertersmartgrid.adaptadores.pit import estructura_pfd
    t = estructura_pfd.tensiones_por_codigo(_comparacion())
    assert {k: v['kv'] for k, v in t['codigos'].items()} == {'ALFA0010': 10.0, 'ALFA0023': 22.9}
    assert t['codigos']['ALFA0023']['barras'] == ['S1\\2.ElmTerm']
    assert '10, 60 kV' in t['sin_tension']['ALFA0010_2'] and 'BETA0013' not in t['sin_tension']
    plantilla = _plantilla(tmp_path / 'f.xlsx')
    entorno = {'fuentes': {}, 'contexto': {'tensiones_pfd': t}, 'motivos': {}}
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2025, fuentes={'red_area': None},
                             reglas=[{'hojas': '^F-1(02|20)$', 'clase': 'red_area'}],
                             productores_hoja=[('^F-1(02|20)$', prod.tensiones(entorno))])
    wb = openpyxl.load_workbook(tmp_path / 'n.xlsx')
    assert [wb['F-120'].cell(6 + i, 4).value for i in range(len(BARRAS))] == [10.0, 22.9, None, None]
    motivo = {(h['hoja'], x['columna']): x['motivo'] for h in res['hojas'] for x in h['huecos']}[('F-102', 'D')]
    assert 'ni el modelo del PIT' in motivo and 'distinta tensión' in motivo and 'no se deducen' in motivo
    # El libro de la red manda sobre el modelo: su barra se toma de él aunque el modelo dé otra tensión.
    red = _red(tmp_path / 'red.xlsx')
    entorno = {'fuentes': {'red_area': red}, 'contexto': {'tensiones_pfd': {'codigos': {'ALFA0010': {'kv': 60.0}}}},
               'motivos': {}}
    fp.construir_libro(plantilla, tmp_path / 'r.xlsx', anio_base=2025, fuentes={'red_area': red},
                       reglas=[{'hojas': '^F-1(02|20)$', 'clase': 'red_area'}],
                       productores_hoja=[('^F-1(02|20)$', prod.tensiones(entorno))])
    assert openpyxl.load_workbook(tmp_path / 'r.xlsx')['F-102']['D6'].value == 10.0


F100_MOD = os.environ.get('CSG_PIT_F100_MOD')
PFD_DIAG = os.environ.get('CSG_PIT_PFD_DIAG')


def test_107_rf235_tensiones_de_la_modificacion_2025_desde_su_modelo(tmp_path):
    """107:RF-235 (T109) — la modificación 2025 del F-100 (``CSG_PIT_F100_MOD``) y el diagnóstico de su ``.pfd``
    (``CSG_PIT_PFD_DIAG``, con la barra de cada carga): el F-121 casa cada código con su carga, y la tensión del F-102 y
    del F-120 sale de la barra del modelo de esa carga. Cada celda escrita coincide con la entregada; las vacías llevan
    su motivo."""
    if not (F100_MOD and PFD_DIAG):
        pytest.skip('CSG_PIT_F100_MOD y CSG_PIT_PFD_DIAG: la modificación 2025 y el diagnóstico de su .pfd')
    import json
    import shutil

    from convertersmartgrid.adaptadores.pit import estructura_pfd, procedimiento
    from convertersmartgrid.adaptadores.pit.reproduccion import leer_formato_publicado

    diag = json.loads(Path(PFD_DIAG).read_text(encoding='utf-8'))
    cargas = [x for p in diag['proyectos'] for c in p.get('casos') or () for x in c.get('cargas') or ()]
    assert cargas and all('kv' in x for x in cargas), 'el diagnóstico es anterior a la barra de cada carga'
    plantilla = tmp_path / 'F-100_MOD.xlsx'
    shutil.copyfile(F100_MOD, plantilla)
    barras = estructura_pfd.barras_f121(leer_formato_publicado(plantilla, procedimiento.FORMATO_FLUJO))
    tensiones = estructura_pfd.tensiones_por_codigo(estructura_pfd.comparar_f121(diag, barras))
    entorno = {'fuentes': {}, 'contexto': {'tensiones_pfd': tensiones}, 'motivos': {}}
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2025, fuentes={'red_area': None},
                             reglas=[{'hojas': '^F-1(02|20)$', 'clase': 'red_area'}],
                             productores_hoja=[('^F-1(02|20)$', prod.tensiones(entorno))])
    nuevo = openpyxl.load_workbook(tmp_path / 'n.xlsx', data_only=False)
    entregado = openpyxl.load_workbook(plantilla, data_only=True)
    huecos = {(h['hoja'], x['columna']): x['motivo'] for h in res['hojas'] for x in h['huecos']}
    escritas, filas, distintas = 0, 0, []
    for hoja in ('F-102', 'F-120'):
        ws, ref = nuevo[hoja], entregado[hoja]
        cab = next((c for fila in ws.iter_rows(min_row=1, max_row=15) for c in fila
                    if isinstance(c.value, str) and 'tension' in fp.normal(c.value)), None)
        assert cab is not None, hoja
        for r in range(cab.row + 1, ws.max_row + 1):
            esperado = ref.cell(r, cab.column).value
            if not isinstance(esperado, (int, float)):
                continue
            filas += 1
            v = ws.cell(r, cab.column).value
            if isinstance(v, (int, float)):
                escritas += 1
                if abs(float(v) - float(esperado)) > 0.05:
                    distintas.append((hoja, r, v, esperado))
        # Lo que queda vacío lleva su motivo: no está en el modelo o sus cargas están en barras de otra tensión.
        if escritas < filas:
            assert huecos.get((hoja, cab.column_letter)), (hoja, huecos)
    print(f'T109: {escritas} de {filas} tensiones desde el modelo; distintas {len(distintas)}')
    assert escritas > 0, huecos
    assert not distintas, distintas[:10]


def test_107_rf235_el_diagnostico_del_pfd_da_la_barra_y_su_tension_de_cada_carga():
    """107:RF-230/235 — ``tools/pfd_diagnostico.leer_cargas`` deja de cada carga su barra (ElmTerm por ``bus1``) y su
    tensión nominal; una carga sin conectar queda sin barra, no con una inventada."""
    import importlib.util
    raiz = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location('pfd_diagnostico_t109', raiz / 'tools' / 'pfd_diagnostico.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class Obj:
        def __init__(self, nombre, **kw):
            self.loc_name = nombre
            self.__dict__.update(kw)

        def GetFullName(self):  # noqa: N802 - la API de PowerFactory
            return f'Red\\{self.loc_name}'

        def GetContents(self, *_a):  # noqa: N802 - sin características
            return []

    barra = Obj('12(1).ElmTerm', uknom=22.9)
    conectada = Obj('empresaI_023', bus1=Obj('cub', cterm=barra), plini=1.2, qlini=0.3, scale0=1.0, outserv=0)
    suelta = Obj('suelta', bus1=None, plini=0.1, qlini=0.0, scale0=1.0, outserv=0)

    class App:
        def GetCalcRelevantObjects(self, _patron):  # noqa: N802
            return [conectada, suelta]

    mod._datos_de_red = lambda _prj: []
    cargas = {c['carga']: c for c in mod.leer_cargas(App(), None)}
    assert cargas['empresaI_023']['barra'] == 'Red\\12(1).ElmTerm' and cargas['empresaI_023']['kv'] == 22.9
    assert cargas['suelta']['barra'] is None and cargas['suelta']['kv'] is None


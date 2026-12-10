"""Spec 107 (RF-229): el F-113 del F-100 desde los libros de clientes importantes y el bloque de cargas nuevas.

Sintética, con la forma de la modificación 2025: un bloque de usuarios con medición (máxima, coincidentes y energía) y
otro de demandas incorporadas (potencia pedida y factores de su barra). Los doce libros mensuales del año base van en un
.zip con el libro de suministros, que da el alimentador y une el código renumerado; «Registros» deja la curva de la
barra. Real: los libros de clientes de 2025 (``CSG_DEMANDA_DIR``) contra el F-113 de la modificación 2025
(``CSG_PIT_F100_MOD``), solo en copia: la evidencia va a ``CSG_EVIDENCIA_F113``.
"""
from __future__ import annotations

import os
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_usuarios as fu  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402
from convertersmartgrid.dominio.estructura import (AlimentadorEstructura, Estructura, SetElectrica,  # noqa: E402
                                                   Sistema)

ANIO = 2025
PASO = timedelta(minutes=15)
#: El instante de la máxima de la barra (y de su SET y su sistema) y el que declara el operador para el SEIN.
T_BARRA = datetime(ANIO, 3, 10, 19, 0)
T_SEIN = datetime(ANIO, 3, 10, 18, 30)


def _libro(path: Path, hojas: dict[str, list[list]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, filas in hojas.items():
        ws = wb.create_sheet(nombre)
        for fila in filas:
            ws.append(fila)
    wb.save(path)
    return path


def _plantilla(ruta: Path) -> Path:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-113'
    ws['A2'] = 'INFORMACIÓN BÁSICA DE USUARIOS LIBRES Y DEMANDAS INCORPORADAS'
    cab = {'A': ('SISTEMA', 'ELÉCTRICO', None), 'B': ('SUBESTACIÓN', None, None), 'C': ('BARRA', None, None),
           'D': ('NOMBRE', 'USUARIO', None), 'E': ('TENSIÓN (2)', '(kV)', None),
           'F': ('Máxima Demanda', None, '(MW)'), 'G': ('Coincidente', 'con Max SET', '(MW)'),
           'H': ('Coincidente', 'con Max SEIN', '(MW)'), 'I': ('Energía (3)', None, '(MWh)'),
           'J': ('FPHMS (4)', None, None), 'K': ('FCP(4)', None, None), 'L': ('FS(4)', None, None),
           'M': ('Coincidente', 'con Max SE', '(MW)'), 'N': ('Coincidente', 'con Devanado', '(MW)'),
           'O': (None, None, 'FC')}
    for c, textos in cab.items():
        for r, t in zip((8, 9, 10), textos):
            if t:
                ws[f'{c}{r}'] = t
    ws['R10'], ws['S10'] = ANIO, '=+R10+1'
    for r in (11, 12, 13):                                 # con medición propia (lo de la modificación, a reemplazar)
        ws[f'A{r}'], ws[f'B{r}'], ws[f'C{r}'], ws[f'D{r}'] = 'Viejo', 'VIEJA', 'VIEJ010', f'USUARIO {r}'
        for c, v in zip('EFGHIMN', (10, 1.0, 0.9, 0.8, 5000, 0.7, 0.95)):
            ws[f'{c}{r}'] = v
        for c, f in zip('JKLO', (f'=IFERROR(M{r}/F{r},0)', f'=IFERROR(G{r}/F{r},0)', f'=IFERROR(H{r}/F{r},0)',
                                  f'=IFERROR(I{r}*1/8760/F{r},0)')):
            ws[f'{c}{r}'] = f
        ws[f'R{r}'], ws[f'S{r}'] = f'=+I{r}', f'=+R{r}'
    for r in (14, 15):                                     # demandas incorporadas
        ws[f'A{r}'], ws[f'B{r}'], ws[f'C{r}'], ws[f'D{r}'] = 'Viejo', 'VIEJA', 'VIEJ010', f'FACTIBILIDAD {r}'
        ws[f'E{r}'], ws[f'F{r}'] = 10, 1.2
        ws[f'I{r}'] = f'=+F{r}*O{r}*8760'
        for c, v in zip('JKLO', (0.9, 1, 0.8, 0.4)):
            ws[f'{c}{r}'] = v
        ws[f'S{r}'] = f'=$I{r}*S$8'
    wb.save(ruta)
    return ruta


def _clientes(carpeta: Path) -> Path:
    """Doce libros mensuales de dos clientes (el 700 renumerado desde mayo como 9700) y el libro de suministros."""
    zona = carpeta / 'fuente'
    (zona / str(ANIO)).mkdir(parents=True)
    for mes in range(1, 13):
        codigo_700 = '700' if mes < 5 else '9700'
        resumen = [['SUMINISTRO', 'NOMBRE', 'EA_TOTAL', 'ERI_TOTAL', 'POT_MAX'],
                   [codigo_700, 'PLANTA SIETE', 1000.0 * mes, 10.0, 300.0 + mes],
                   ['800', 'FRIO OCHO', 500.0, 5.0, 120.0]]
        hojas = {'Resumen': resumen}
        if mes == 3:                                       # su curva del mes de las máximas
            hojas['maestro_lib'] = [['numero_suministro', 'nombre_hoja_exportacion'], ['700', 'c700'], ['800', 'c800']]
            for codigo, kw_pico, kw_sein in (('700', 250.0, 200.0), ('800', 100.0, 40.0)):
                filas = [['SUMINISTRO', 'FECHA', 'HORA', 'EA', 'ERI', 'POT']]
                t = datetime(ANIO, 3, 10, 18, 0)
                while t <= datetime(ANIO, 3, 10, 19, 30):
                    kw = kw_pico if t == T_BARRA else kw_sein if t == T_SEIN else 10.0
                    filas.append([codigo, f'{t:%d/%m/%Y}', f'{t:%H:%M}', kw / 4, 0.0, kw])
                    t += PASO
                hojas[f'c{codigo}'] = filas
        _libro(zona / str(ANIO) / f'{mes:02d}{ANIO % 100:02d} Pulso.xlsx', hojas)
    _libro(zona / 'Clientes_spl.xlsx', {'Hoja1': [
        ['Suministro Act', 'Suministro', 'SED', 'Radial', 'Nombre cliente'],
        ['9700', '700', 'SE1', 'A1', 'PLANTA SIETE'], ['800', '800', 'SE2', 'A1', 'FRIO OCHO']]})
    destino = carpeta / 'clientes.zip'
    with zipfile.ZipFile(destino, 'w') as z:
        for p in zona.rglob('*'):
            if p.is_file():
                z.write(p, p.relative_to(zona).as_posix())
    return destino


def _entorno(tmp_path: Path, **extra) -> dict:
    estructura = Estructura(zonales=['Z'], sets={'SET 1': SetElectrica('SET 1', 'Uno', 'Z')},
                            alimentadores={'A1': AlimentadorEstructura('A1', 'SET 1', 'SE1')},
                            sistemas={'SE1': Sistema('SE1', 'Sistema Uno')})
    curva = {}
    t = datetime(ANIO, 1, 1, 0, 15)
    while t < datetime(ANIO + 1, 1, 1):
        curva[t] = 2000.0 if t == T_BARRA else 1500.0 if t == T_SEIN else 1000.0
        t += PASO
    barras = {'curvas_kw': {'Z': curva}, 'kv_alimentador': {'A1': 10.0}, 'paso': PASO,
              'columnas': [{'letra': 'Z', 'set_codigo': 'SET 1', 'kv': 10.0, 'magnitud': 'kw', 'cabecera': '',
                            'set_texto': 'UNO', 'barra_texto': 'Barra 10kV', 'alimentadores': ['A1']}]}
    return {'contexto': {'estructura': estructura}, 'barras': barras, 'ajustes': {}, **extra}


def _producir(plantilla: Path, entorno: dict):
    clas = fp.clasificar_libro(plantilla)
    wb = openpyxl.load_workbook(plantilla)
    return fu.usuarios(entorno)(wb, clas.hoja('F-113'), clas, 0)


def test_107_rf229_usuarios_con_medicion_y_demandas_incorporadas(tmp_path):
    """107:RF-229 — cada cliente de los libros del año base sale una vez (el código renumerado se une por el libro de
    suministros), con su máxima, su energía de los doce meses y sus coincidentes en el instante de la máxima de su
    barra, SET, sistema y del SEIN declarado; la carga nueva lleva lo que pide y los factores de su barra; la fila que
    sobra queda vacía con su motivo, nunca con el usuario del periodo anterior."""
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    nuevas = _libro(tmp_path / 'nuevas.xlsx', {'H': [['DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'BARRA'],
                                                     ['Planta nueva', 600, 'A1', 'B1']]})
    entorno = _entorno(tmp_path, fuentes={'clientes': _clientes(tmp_path), 'cargas_nuevas': nuevas})
    entorno['ajustes'] = {'sein_maxima': T_SEIN.isoformat(sep=' ', timespec='minutes')}
    celdas, motivos = _producir(plantilla, entorno)
    n = {k: fp.numero(k) for k in 'ABCDEFGHIJKLMNO'}
    # Ordenados por sistema, SET y nombre: FRIO OCHO, PLANTA SIETE.
    assert [celdas[(r, n['D'])] for r in (11, 12)] == ['FRIO OCHO', 'PLANTA SIETE']
    assert celdas[(11, n['A'])] == 'Sistema Uno' and celdas[(11, n['B'])] == 'Uno'
    assert celdas[(11, n['C'])] == 'UNO Barra 10kV' and celdas[(11, n['E'])] == 10.0
    assert celdas[(12, n['F'])] == pytest.approx(0.312)                    # la mayor POT, en diciembre
    assert celdas[(12, n['I'])] == pytest.approx(sum(1000.0 * m for m in range(1, 13)) / 1000)
    for campo in 'GMN':
        assert celdas[(12, n[campo])] == pytest.approx(0.25), campo           # en la máxima de barra, SET y sistema
    assert celdas[(12, n['H'])] == pytest.approx(0.2)                       # en la máxima del SEIN
    assert celdas[(11, n['G'])] == pytest.approx(0.1)
    assert celdas[(13, n['D'])] is None and celdas[(13, n['F'])] is None
    assert 'fila sin usuario' in motivos['F']
    # La demanda incorporada: lo que pide y los factores de la curva de su barra sobre su máxima.
    assert celdas[(14, n['D'])] == 'Planta nueva' and celdas[(14, n['F'])] == pytest.approx(0.6)
    assert celdas[(14, n['J'])] == pytest.approx(1.0) and celdas[(14, n['K'])] == pytest.approx(1.0)
    assert celdas[(14, n['L'])] == pytest.approx(0.75)
    assert 0.5 < celdas[(14, n['O'])] < 0.51
    assert celdas[(15, n['D'])] is None and 'fila sin carga nueva' in motivos['J']
    informe = entorno['informes']['f113']
    assert {u['codigo'] for u in informe['libres']} == {'9700', '800'}


DEMANDA = os.environ.get('CSG_DEMANDA_DIR')
F100_MOD = os.environ.get('CSG_PIT_F100_MOD')


def test_107_rf229_los_usuarios_de_2025_contra_la_modificacion(tmp_path):
    """107:RF-229 — con los doce libros de clientes importantes de 2025 y el libro de suministros, el F-113 de la
    modificación 2025 se reproduce en la máxima de cada usuario de MT: al menos el 90 % de sus filas con demanda tiene un
    usuario con la misma máxima (al 0,5 %; los libros no traen los nombres del formato, así que el cotejo es por valor).
    Las que faltan se nombran en la evidencia: son los usuarios en AT, que no están en los libros de MT y van en el
    perfil (``pit.usuarios_libres``). La plantilla y los libros se leen en copia o sin escribir en ellos."""
    if not (DEMANDA and F100_MOD):
        pytest.skip('CSG_DEMANDA_DIR y CSG_PIT_F100_MOD: los libros de clientes de 2025 y la modificación 2025')
    import shutil
    raiz = Path(DEMANDA)
    suministros = next(iter(sorted((raiz / '3.-suministrocliente').glob('*.xlsx'))), None)
    plantilla = tmp_path / 'F-100_MOD.xlsx'
    shutil.copyfile(F100_MOD, plantilla)
    clas = fp.clasificar_libro(plantilla)
    h = clas.hoja('F-113')
    entorno = {'fuentes': {'clientes': raiz / '4.-clientesimportantes'}, 'ajustes': {},
               'contexto': {'suministros': suministros}}
    wb = openpyxl.load_workbook(plantilla)
    hoja = wb['F-113']
    referencia = {r: (hoja.cell(r, 4).value, hoja.cell(r, 6).value, hoja.cell(r, 9).value, hoja.cell(r, 5).value)
                  for r in sorted(h.celdas[fp.numero('G')])}
    celdas, motivos = fu.usuarios(entorno)(wb, h, clas, 2025 - int(clas.anio_base))
    wb.close()
    informe = entorno['informes']['f113']
    usuarios = [u for u in informe['libres'] if u['maxima_mw']]

    def kv(x: tuple) -> float:
        try:
            return float(x[3])
        except (TypeError, ValueError):
            return 0.0
    con_demanda = {r: x for r, x in referencia.items() if isinstance(x[1], (int, float)) and x[1] > 0}
    mt = {r: x for r, x in con_demanda.items() if kv(x) < 33}
    casa = {r: next((u for u in usuarios if abs(u['maxima_mw'] - x[1]) <= 0.005 * x[1]), None)
            for r, x in con_demanda.items()}
    casan_mt = [r for r in mt if casa[r]]
    energia = [r for r in casan_mt if isinstance(mt[r][2], (int, float)) and casa[r]['energia_mwh'] is not None
               and abs(casa[r]['energia_mwh'] - mt[r][2]) <= 0.01 * max(mt[r][2], 1e-6)]
    lineas = ['F-113 de 2025 desde los libros de clientes importantes contra la modificación 2025 (107:RF-229)',
              f'usuarios escritos: {len(informe["libres"])} en {len(referencia)} filas; filas con demanda: '
              f'{len(con_demanda)} ({len(mt)} en MT, {len(con_demanda) - len(mt)} en AT)',
              f'MT con la misma máxima (0,5 %): {len(casan_mt)} de {len(mt)}; y con la misma energía (1 %): '
              f'{len(energia)}',
              'AT (60 y 220 kV): no están en los libros de clientes de MT; van en el perfil (pit.usuarios_libres):',
              *[f'  fila {r}: {x[0]} · {x[3]} kV · {x[1]:.4f} MW' for r, x in sorted(con_demanda.items()) if r not in mt],
              'MT sin usuario con su máxima en los libros:',
              *[f'  fila {r}: {x[0]} · {x[1]:.4f} MW' for r, x in sorted(mt.items()) if not casa[r]],
              'Avisos de los libros:', *[f'  {a}' for a in sorted(set(informe['avisos']))[:40]]]
    if os.environ.get('CSG_EVIDENCIA_F113'):
        Path(os.environ['CSG_EVIDENCIA_F113']).write_text('\n'.join(lineas) + '\n', encoding='utf-8')
    assert len(casan_mt) >= 0.9 * len(mt), '\n'.join(lineas)


def test_107_rf229_sin_fuentes_ni_sein_cada_hueco_dice_por_que(tmp_path):
    """107:RF-229 — sin los libros de clientes, sin el libro de cargas nuevas o sin la máxima del SEIN declarada, nada
    se copia del periodo anterior: las celdas quedan vacías con el motivo de lo que falta."""
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    celdas, motivos = _producir(plantilla, _entorno(tmp_path, fuentes={},
                                                    motivos={'clientes': 'no se subieron los libros de clientes'}))
    assert all(celdas[(r, fp.numero('F'))] is None for r in range(11, 16))
    assert all(celdas[(r, fp.numero('D'))] is None for r in range(11, 16))
    assert 'no se subieron los libros de clientes' in motivos['F']
    assert 'cargas nuevas' in motivos['J']
    entorno = _entorno(tmp_path, fuentes={'clientes': _clientes(tmp_path / 'c')})
    celdas, motivos = _producir(plantilla, entorno)
    assert celdas[(12, fp.numero('G'))] == pytest.approx(0.25) and celdas[(12, fp.numero('H'))] is None
    assert 'máxima del SEIN' in motivos['H']

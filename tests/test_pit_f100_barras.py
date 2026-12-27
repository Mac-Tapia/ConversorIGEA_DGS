"""Las barras del F-100 que se reconocen por su nombre y las que se añaden por ser nuevas (spec 107, RF-343 a RF-345)."""
from __future__ import annotations

from datetime import datetime, timedelta

import openpyxl
import pytest

from convertersmartgrid.adaptadores.pit import f100_barras as fb
from convertersmartgrid.adaptadores.pit import f100_usuarios as fu
from convertersmartgrid.adaptadores.pit.recalculo import calcular
from convertersmartgrid.dominio.estructura import AlimentadorEstructura, Estructura, SetElectrica, Sistema


def _estructura() -> Estructura:
    alim = {'NO101': ('S1', 'E1'), 'NO201': ('S1', 'E1'), 'RI201': ('S2', 'E2'), 'VA201': ('S3', 'E3'),
            'NU101': ('S4', 'E1'), 'NU102': ('S4', 'E1'), 'LE201': ('S5', 'E4'), 'SN101': ('S5', 'E9')}
    return Estructura(zonales=['Z'],
                      sets={c: SetElectrica(c, n, 'Z') for c, n in
                            (('S1', 'El Norte'), ('S2', 'Molino'), ('S3', ''), ('S4', 'Costa Nueva'), ('S5', ''))},
                      alimentadores={a: AlimentadorEstructura(a, s, e) for a, (s, e) in alim.items()},
                      sistemas={c: Sistema(c, n) for c, n in (('E1', 'Costa'), ('E2', 'Ribera Rural'), ('E3', 'Valle Alto'),
                                                              ('E4', 'Lejana - Otra'))})


KV = {'NO101': 10.0, 'NO201': 22.9, 'RI201': 22.9, 'NU102': 10.0, 'LE201': 22.9}


def _libro() -> openpyxl.Workbook:
    """Una hoja de barras con su total y otra que la sigue fila a fila, una con las cargas y una que cita los totales."""
    wb = openpyxl.Workbook()
    ws, seg, cargas, fin = wb.active, wb.create_sheet('F-121'), wb.create_sheet('F-117'), wb.create_sheet('Resumen')
    ws.title = 'F-102'                                      # la medida, sin las barras que solo tienen cargas
    for c, v in enumerate(('Costa', 'NORTE', 'NORTE010', 10), 1):
        ws.cell(8, c, v)
    ws = wb.create_sheet('F-120')
    for r, f in enumerate((('Costa', 'NORTE', 'NORTE010', 10), ('Ribera, Ribera Rural', 'RIBERA', 'RIBER010', 10),
                           ('Ribera, Ribera Rural', 'RIBERA', 'RIBER023', 22.9), ('Sierra, Valle Alto', 'SIERRA', 'SIERR023', 22.9)), 8):
        for c, v in enumerate(f, 1):
            ws.cell(r, c, v)
            seg.cell(r, c, f"=+'F-120'!{'ABCD'[c - 1]}{r}")
        for h in (ws, seg):
            h.cell(r, 5, f"=SUMIF('F-117'!$C:$C,'{h.title}'!$C{r},'F-117'!E:E)")
        cargas.cell(r, 3, f[2])
        cargas.cell(r, 5, 1.0)
    for h in (ws, seg):
        h['B13'], h['E13'], h['A15'] = 'TOTAL', '=SUM(E8:E12)', 'Nota'
        h.merge_cells('A15:C15')
    fin['A1'], fin['A2'] = "='F-121'!E13*2", "=VLOOKUP(\"SIERR023\",'F-120'!$C$8:$E$12,3,0)"
    return wb


CODIGOS = {'NORTE010', 'RIBER010', 'RIBER023'}


def test_107_rf343_rf344_la_barra_sale_de_los_nombres_o_es_nueva():
    """107:RF-343, 107:RF-344 — por la SET, por la que da nombre al sistema o por la única del sistema; una tensión, una SET o
    un sistema que el formato no tiene es una barra nueva; sin tensión ni nombre, no se inventa."""
    base = fb.hoja_de_barras(_libro(), CODIGOS)
    assert (base.nombre, base.columna, list(base.filas.values())) == ('F-120', 3, [8, 9, 10, 11])
    e = _estructura()
    dado = {a: fb.resolver(a, e, KV, base.barras) for a in e.alimentadores}
    assert {a: (b['codigo'], nueva) for a, (b, nueva, _) in dado.items() if b} == {
        'NO101': ('NORTE010', False), 'NO201': ('NORTE023', True), 'RI201': ('RIBER023', False),
        'VA201': ('SIERR023', False), 'NU101': ('CNUEV010', True), 'NU102': ('CNUEV010', True), 'LE201': ('LEJAN023', True)}
    assert dado['NO201'][0]['sistema'] == 'Costa' and dado['NO201'][0]['set'] == 'NORTE'
    assert dado['LE201'][0]['sistema'] == 'Lejana - Otra' and dado['SN101'][0] is None
    assert fb.codigo_nuevo('Norte', 10.0, {'NORTE010'}) == 'NORTE010_2'


def test_107_rf344_factores_de_las_barras_medidas_mas_cercanas():
    """107:RF-344 — los de su SET; sin ella, la media de su sistema, y si no, la del área."""
    t = [datetime(2025, 1, 1) + timedelta(minutes=15 * k) for k in range(4)]
    curvas = {'A': dict(zip(t, (10.0, 5.0, 5.0, 0.0))), 'B': dict(zip(t, (4.0, 8.0, 4.0, 0.0)))}
    barras = fu.Barras({'curvas_kw': curvas, 'columnas': [
        {'letra': x, 'magnitud': 'kw', 'set_codigo': s} for x, s in (('A', 'S1'), ('B', 'S2'))], 'codigos': {
        'A': {'codigo': 'NORTE010', 'sistema': 'Costa', 'set': 'NORTE'},
        'B': {'codigo': 'RIBER023', 'sistema': 'Ribera', 'set': 'RIBERA'}}}, _estructura())
    suya, _ = barras.factores_de_referencia({'set': 'NORTE', 'sistema': 'Costa'}, t[1])
    assert suya == {'fphms': 1.0, 'fcp': 1.0, 'fs': 0.5, 'fc': 0.5}
    area, de = barras.factores_de_referencia({'set': 'OTRA', 'sistema': 'Lejana'}, None)
    assert area['fc'] == pytest.approx(0.5) and 'fs' not in area and '2 barras' in de and 'área' in de
    # 107:RF-347: el sistema de la única barra de la SET no tiene máxima; ese factor sale del área y los demás, de la SET.
    maxima = barras.maxima
    barras.maxima = lambda que, cod: None if que == 'sistema' and cod == barras.sistema_de_set('S1') else maxima(que, cod)
    mixta, de = barras.factores_de_referencia({'set': 'NORTE', 'sistema': 'Costa'}, t[1])
    assert mixta['fc'] == 0.5 and mixta['fcp'] == 1.0 and 'fphms' in mixta and 'fphms: media de 2 barras medidas del área' in de


def test_107_rf345_las_filas_nuevas_suman_y_nada_mas_cambia():
    """107:RF-345 — dos barras nuevas con sus fórmulas en las dos hojas; el total sube solo lo suyo y quien lo citaba lo
    sigue citando; la celda unida de la nota baja con su fila."""
    wb = _libro()
    antes = calcular(wb, ['F-120', 'F-121', 'Resumen'])['hojas']
    base = fb.hoja_de_barras(wb, CODIGOS)
    nuevas = [{'codigo': 'NORTE023', 'sistema': 'Costa', 'set': 'NORTE', 'tension': 22.9},
              {'codigo': 'CNUEV010', 'sistema': 'Costa', 'set': 'COSTA NUEVA', 'tension': 10.0}]
    corridas = fb.insertar(wb, base, nuevas)
    for r, b in ((20, 'NORTE023'), (21, 'CNUEV010')):
        wb['F-117'].cell(r, 3, b)
        wb['F-117'].cell(r, 5, 0.25)
    despues = calcular(wb, ['F-120', 'F-121', 'Resumen'])['hojas']
    assert antes['F-121']['E13'] == 4.0 and despues['F-121']['E15'] == 4.5
    assert [despues['F-121'][f'{c}12'] for c in 'ABCDE'] == ['Costa', 'NORTE', 'NORTE023', 22.9, 0.25]
    assert all(despues[h][k] == v for h in ('F-120', 'F-121') for k, v in antes[h].items() if int(k[1:]) < 12)
    assert despues['Resumen'] == {'A1': 9.0, 'A2': 1.0}
    assert wb['F-120']['A17'].value == 'Nota' and [str(m) for m in wb['F-120'].merged_cells.ranges] == ['A17:C17']
    assert set(corridas) == {'F-120', 'F-121', 'Resumen'} and 'E8' not in corridas['F-120']
    assert fb.insertar(wb, base, []) == {}


def test_107_rf346_una_cuenta_escrita_es_un_dato_y_lo_que_no_llega_se_dice():
    """107:RF-346 — «=2.14*0» es un dato y «=F9*2» una fórmula; una barra que no alcanza lo de sus cargas sale con su nombre."""
    assert [fu.cuenta_escrita(v) for v in ('=2.14*0', '=1.5+0.5', '=F9*2', 3.0, None)] == [0.0, 2.0, None, None, None]
    wb = _libro()
    base = fb.hoja_de_barras(wb, CODIGOS)
    hojas = calcular(wb, ['F-121'])['hojas']
    cargas = [{'barra': b, 'kw': kw, 'fphms': 0.5, 'fc': 0.5, 'nombre': n} for b, kw, n in
              (('NORTE010', 1000.0, 'Llega'), ('RIBER023', 3000.0, 'Se pierde'))]
    fuera = fb.cargas_que_no_llegan(base, hojas, cargas, [])
    assert len(fuera) == 1 and 'RIBER023' in fuera[0] and 'Se pierde' in fuera[0]


def test_107_rf346_la_cuenta_que_se_cambia_queda_anotada():
    """107:RF-346 — una cuenta escrita a mano que el productor sustituye queda anotada, y sin declararlo no se cambia: el
    control de fórmulas del libro paraba la construcción real."""
    from types import SimpleNamespace

    import openpyxl

    from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp
    ws = openpyxl.Workbook().active
    ws['A1'], ws['A2'] = '=2.14*0', 3.0
    h = SimpleNamespace(nombre='H', tipo='entrada', celdas={1: [1, 2]}, columnas_entrada=[SimpleNamespace(letra='A', cabecera='MW')])

    def productor(*_):
        return {(1, 1): 5.0, (2, 1): 3.0}, []
    with pytest.raises(fp.FormatosError, match='sin declararlo'):
        fp._producir_hoja(ws, h, productor, None, None, 0)
    productor.sustituye_formulas = True
    assert fp._producir_hoja(ws, h, productor, None, None, 0).sustituidas == ['A1'] and ws['A1'].value == 5.0

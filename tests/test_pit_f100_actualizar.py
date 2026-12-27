"""Spec 107 (RF-330 a RF-335): el F-100 publicado se actualiza con lo que trae el espacio y conserva lo demás.

Sintéticas, con nombres inventados: la historia ya publicada al correr los años, las ventas por año y sistema en bloques
repetidos, y el bloque de cargas nuevas del F-113 con su cronograma, sus filas de reserva y su código de barra.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

openpyxl = pytest.importorskip('openpyxl')

from convertersmartgrid.adaptadores.pit import f100_usuarios as fu  # noqa: E402
from convertersmartgrid.adaptadores.pit import formatos_plantilla as fp  # noqa: E402

REGLAS = [{'hojas': '^Hist$', 'clase': 'ventas'}]


def _medicion(wb, anio: int) -> None:
    """Una hoja con lecturas fechadas: de ella sale el año base de la plantilla."""
    m = wb.create_sheet('Med')
    m['A1'], m['B1'] = 'Fecha', 'kWh'
    for i in range(3):
        m.cell(2 + i, 1, datetime(anio, 1, 1, i))
        m.cell(2 + i, 2, 5.5 * i)


def _hist(res: dict) -> dict:
    return next(h for h in res['hojas'] if h['hoja'] == 'Hist')


def _historia(ruta: Path, base: int = 2022) -> Path:
    wb = openpyxl.Workbook()
    h = wb.active
    h.title = 'Hist'
    h['A3'], h['B3'], h['C3'], h['D3'] = 'AÑO', 'MT', 'BT', 'TOTAL'
    for i, a in enumerate(range(base - 4, base + 1)):
        h.cell(4 + i, 1, a)
        h.cell(4 + i, 2, 50000.0 + a)
        h.cell(4 + i, 3, 10000.0 + a)
        h.cell(4 + i, 4, f'=B{4 + i}+C{4 + i}')
    _medicion(wb, base)
    wb.save(ruta)
    return ruta


def _libro(ruta: Path, filas: list[list]) -> Path:
    wb = openpyxl.Workbook()
    for f in filas:
        wb.active.append(f)
    wb.save(ruta)
    return ruta


def test_107_rf330_correr_los_anios_conserva_la_historia_publicada(tmp_path):
    """107:RF-330 — de 2022 a 2023: los años 2019-2022 ya publicados se quedan en su año, y 2023, que nadie da, es el único
    hueco; con la fuente de 2023, no queda ninguno y la fuente manda sobre lo publicado."""
    plantilla = _historia(tmp_path / 'f.xlsx')
    res = fp.construir_libro(plantilla, tmp_path / 'a.xlsx', anio_base=2023, fuentes={'ventas': None}, reglas=REGLAS,
                             motivos={'ventas': 'faltan las ventas'}, conservar=True)
    ws = openpyxl.load_workbook(tmp_path / 'a.xlsx')['Hist']
    assert [ws.cell(r, 1).value for r in range(4, 9)] == [2019, 2020, 2021, 2022, 2023]
    assert [ws.cell(r, 2).value for r in range(4, 9)] == [52019.0, 52020.0, 52021.0, 52022.0, None]
    hoja = _hist(res)
    assert (hoja['estado'], hoja['conservadas']) == ('publicada', 8)
    assert sum(x['celdas'] for x in hoja['huecos']) == 2 and res['formulas_iguales']

    ventas = _libro(tmp_path / 'v.xlsx', [['Año', 'MT', 'BT'], [2022, 1.0, 2.0], [2023, 3.0, 4.0]])
    res = fp.construir_libro(plantilla, tmp_path / 'b.xlsx', anio_base=2023, fuentes={'ventas': ventas}, reglas=REGLAS,
                             conservar=True)
    ws = openpyxl.load_workbook(tmp_path / 'b.xlsx')['Hist']
    assert [ws.cell(r, 2).value for r in range(4, 9)] == [52019.0, 52020.0, 52021.0, 1.0, 3.0]
    assert _hist(res)['estado'] == 'actualizada' and not _hist(res)['huecos']


def test_107_rf330_nunca_conserva_el_valor_de_otro_anio(tmp_path):
    """107:RF-330 — si el salto deja fuera toda la historia publicada, no se conserva nada."""
    res = fp.construir_libro(_historia(tmp_path / 'f.xlsx'), tmp_path / 'a.xlsx', anio_base=2030, fuentes={}, reglas=REGLAS,
                             conservar=True)
    ws = openpyxl.load_workbook(tmp_path / 'a.xlsx')['Hist']
    assert all(ws.cell(r, 2).value is None for r in range(4, 9)) and _hist(res)['conservadas'] == 0


def test_107_rf331_ventas_por_anio_y_sistema(tmp_path):
    """107:RF-331 — los años repetidos una vez por sistema toman la fila de su año y su sistema, aunque la fuente venga en
    otro orden; en orden de lista, las ventas de un sistema caían en otro."""
    wb = openpyxl.Workbook()
    h = wb.active
    h.title = 'Hist'
    r = 1
    for sistema in ('Norte', 'Centro', 'Sur'):
        h.cell(r, 1, f'SISTEMA ELÉCTRICO: {sistema}')
        h.cell(r + 1, 1, 'AÑO')
        h.cell(r + 1, 2, 'MT')
        for i, a in enumerate((2021, 2022)):
            h.cell(r + 2 + i, 1, a)
            h.cell(r + 2 + i, 2, 9999.0)
        r += 5
    _medicion(wb, 2022)
    wb.save(tmp_path / 'f.xlsx')
    filas = [['Sistema', 'Año', 'MT']] + [[s, a, v + a] for a in (2022, 2021)
                                          for s, v in (('Sur', 30000.0), ('Norte', 10000.0), ('Centro', 20000.0))]
    fp.construir_libro(tmp_path / 'f.xlsx', tmp_path / 'n.xlsx', anio_base=2022, reglas=REGLAS,
                       fuentes={'ventas': _libro(tmp_path / 'v.xlsx', filas)})
    ws = openpyxl.load_workbook(tmp_path / 'n.xlsx')['Hist']
    assert [ws.cell(r, 2).value for r in (3, 4, 8, 9, 13, 14)] == [12021.0, 12022.0, 22021.0, 22022.0, 32021.0, 32022.0]


def test_107_rf332_cronograma_propio_y_formula_declarada(tmp_path):
    """107:RF-332 — la parte de cada año sale de las etapas o del año de ingreso, y sin ninguno vale la rampa del formato; la
    fórmula cambia solo en la referencia a la rampa. Un productor que cambia fórmulas sin declararlo no deja libro."""
    anios = {19: 2025, 20: 2026, 21: 2027}
    carga = SimpleNamespace(etapas=((2026, 100.0), (2027, 300.0)), anio_ingreso=None, kw=400.0)
    assert fu.cronograma_de(carga, anios, 2025) == {19: 0.0, 20: 0.25, 21: 1.0}
    assert fu.cronograma_de(SimpleNamespace(etapas=(), anio_ingreso=2026, kw=1.0), anios, 2025) == {19: 0.0, 20: 1.0, 21: 1.0}
    assert fu.cronograma_de(SimpleNamespace(etapas=(), anio_ingreso=None, kw=1.0), anios, 2025) is None
    assert fu.rampa_propia('=$I282*T$8', 20, 0.25, 282, 344) == '=$I344*0.25'
    assert fu.rampa_propia('=$I282*1', 20, 0.25, 282, 344) is None

    def cambia(wb, h, clas, delta):
        return {(4, 4): '=B4'}, {}
    plantilla = _historia(tmp_path / 'f.xlsx')
    with pytest.raises(fp.FormatosError, match='sin declararlo'):
        fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2022, fuentes={}, reglas=REGLAS,
                            productores_hoja=[('^Hist$', cambia)])
    assert not (tmp_path / 'n.xlsx').exists()
    cambia.sustituye_formulas = True
    res = fp.construir_libro(plantilla, tmp_path / 'n.xlsx', anio_base=2022, fuentes={}, reglas=REGLAS,
                            productores_hoja=[('^Hist$', cambia)])
    assert _hist(res)['sustituidas'] == 1


def test_107_rf333_ninguna_carga_se_pierde_al_agrupar():
    """107:RF-333 — con menos filas que cargas se juntan las menores de una misma barra, nunca de barras distintas, y la
    potencia total es la misma."""
    cargas = [SimpleNamespace(alimentador=a, kw=kw, etapas=(), anio_ingreso=None, sed=f'S{kw}', descripcion='', tipo_solicitud='')
              for a, kw in (('A', 10.0), ('A', 20.0), ('A', 900.0), ('B', 5.0), ('B', 700.0))]
    grupos = fu.agrupar_las_que_no_caben(cargas, 4, lambda c: c.alimentador)
    assert len(grupos) == 4 and sum(c.kw for g in grupos for c in g) == 1635.0
    assert [sorted(c.kw for c in g) for g in grupos if len(g) > 1] == [[10.0, 20.0]]
    junta = fu.unir(next(g for g in grupos if len(g) > 1), 2025)
    assert junta.kw == 30.0 and junta.etapas == ((2025, 10.0), (2025, 20.0))
    assert len(fu.agrupar_las_que_no_caben(cargas, 1, lambda c: c.alimentador)) == 2       # una por barra, y quien llama lo dice


def test_107_rf332_rf333_rf334_rf335_el_bloque_de_cargas_nuevas_entero(tmp_path):
    """107:RF-332 a RF-335 — tres cargas y dos filas: la tercera va a la fila de reserva con sus fórmulas; cada una con su
    cronograma y con el código de barra, el sistema y la SET del formato; y la que se publicaba y el libro no trae, nombrada."""
    from test_pit_f100_usuarios import _entorno, _plantilla
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    wb = openpyxl.load_workbook(plantilla)
    wb['F-113']['S16'] = '=$I16*S$8'                                       # la reserva: solo la rampa
    wb.save(plantilla)
    nuevas = _libro(tmp_path / 'nuevas.xlsx', [['DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'BARRA', 'AÑO INGRESO']]
                    + [[f'Planta {i}', 100 * i, 'A1', 'B1', 2026] for i in (1, 2, 3)])
    entorno = _entorno(tmp_path, fuentes={'cargas_nuevas': nuevas})
    entorno['barras']['codigos'] = {'Z': {'codigo': 'UNOO010', 'sistema': 'SISTEMA 1', 'set': 'UNO'}}
    clas = fp.clasificar_libro(plantilla)
    celdas, _ = fu.usuarios(entorno)(openpyxl.load_workbook(plantilla), clas.hoja('F-113'), clas, 0)
    informe = entorno['informes']['f113']
    assert [(f['fila'], f['nombre']) for f in informe['incorporadas']] == [(14, 'Planta 1'), (15, 'Planta 2'), (16, 'Planta 3')]
    assert [celdas[(16, c)] for c in (1, 2, 3)] == ['SISTEMA 1', 'UNO', 'UNOO010']
    assert celdas[(16, 6)] == pytest.approx(0.3) and celdas[(16, 9)] == '=+F16*O16*8760'
    assert celdas[(16, 19)] == '=$I16*1.0' and informe['incorporadas'][2]['cronograma'] == {'2026': 1.0}
    assert any('FACTIBILIDAD 14' in a and 'por confirmar' in a for a in informe['avisos'])


def test_107_rf334_codigos_del_pie_de_registros():
    """107:RF-334 — el código de cada barra es el rótulo del pie que otra hoja lleva en sus filas junto a su sistema y su
    SET; un rótulo que ninguna usa no es un código."""
    from convertersmartgrid.adaptadores.pit import f100_registros as fr
    wb = openpyxl.Workbook()
    ws = wb.active
    ws['C12'], ws['D12'] = 'UNOO010', 'OTRO'
    hojas = [SimpleNamespace(etiquetas={8: ('Sistema Uno', 'UNO', 'UNOO010')})]
    columnas = [SimpleNamespace(letra='C', columna=3), SimpleNamespace(letra='D', columna=4)]
    assert fr.codigos_de_barra(ws, columnas, 10, SimpleNamespace(hojas=hojas)) == {
        'C': {'codigo': 'UNOO010', 'sistema': 'Sistema Uno', 'set': 'UNO'}}


def test_107_rf341_la_barra_sale_del_f100_publicado():
    """107:RF-341 — el alimentador que la estructura no ubica toma la barra de su misma carga publicada (con o sin «S.U.»),
    también los demás de su SET si la barra es de su tensión; el factor de la barra es el habitual, y sin mayoría, ninguno."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for f in (['Sis', 'LAGO', 'LAGO010', 'S.U. Molino Azul', 10.0, .5], ['Sis', 'LAGO', 'LAGO010', 'Otra', 10.0, .5],
              ['Sis', 'RIO', 'RIO023', 'SU Pozo Norte', 22.9, .7], ['Sis', 'RIO', 'RIO023', 'Tres', 22.9, .8]):
        ws.append(f)
    de_carga, por_barra = fu.barras_publicadas(ws, {'sistema': 1, 'set': 2, 'barra': 3, 'nombre': 4},
                                               {'tension': 5, 'fphms': 6}, [1, 2, 3, 4])
    assert por_barra['LAGO010']['fphms'] == .5 and por_barra['RIO023']['fphms'] is None
    lineas = {a: SimpleNamespace(set_codigo=s) for a, s in (('A1', 'S1'), ('A2', 'S1'), ('A3', 'S1'), ('B1', 'S2'))}
    barras = fu.Barras({'kv_alimentador': {'A1': 10.0, 'A2': 10.0, 'A3': 22.9, 'B1': 10.0}},
                       SimpleNamespace(alimentador=lineas.get))
    cargas = [SimpleNamespace(alimentador=a, descripcion=d, sed='') for a, d in
              (('A1', 'MOLINO AZUL'), ('A2', 'Nueva'), ('A3', 'Nueva dos'), ('B1', 'Pozo Norte'))]
    assert fu.asignar_por_lo_publicado(cargas, barras, de_carga, por_barra) == {'A1': 'LAGO010', 'A2': 'LAGO010', 'B1': 'RIO023'}


def test_107_rf216_xlookup_exacta():
    """107:RF-216 — XLOOKUP exacta en columnas enteras, con su valor de reserva; otro modo queda como no calculado."""
    from convertersmartgrid.adaptadores.pit.recalculo import NA, NOMBRE, Libro
    libro = Libro({'H': {(1, 1): 'a', (2, 1): 'b', (1, 2): 5.0, (2, 2): 7.0, (1, 4): '=_xlfn.XLOOKUP("b",A:A,B:B)/7',
                         (2, 4): '=_xlfn.XLOOKUP("z",A:A,B:B)', (3, 4): '=_xlfn.XLOOKUP("z",A:A,B:B,3)',
                         (4, 4): '=_xlfn.XLOOKUP("b",A:A,B:B,0,-1)'}})
    assert [libro.valor('H', r, 4) for r in range(1, 5)] == [1.0, NA, 3.0, NOMBRE]


def test_107_rf347_el_factor_que_falta_a_una_barra_publicada(tmp_path, monkeypatch):
    """107:RF-347 — la barra está en el formato, pero su sistema no tiene máxima medida: su factor es el medio de las barras
    vecinas y se dice; los que sí se miden no cambian."""
    from test_pit_f100_usuarios import _entorno, _plantilla
    plantilla = _plantilla(tmp_path / 'F-100.xlsx')
    nuevas = _libro(tmp_path / 'nuevas.xlsx', [['DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'BARRA', 'AÑO INGRESO'],
                                               ['Planta', 100, 'A1', 'B1', 2026]])
    clas = fp.clasificar_libro(plantilla)

    def construir():
        entorno = _entorno(tmp_path, fuentes={'cargas_nuevas': nuevas})
        entorno['barras']['codigos'] = {'Z': {'codigo': 'UNOO010', 'sistema': 'SISTEMA 1', 'set': 'UNO'}}
        fu.usuarios(entorno)(openpyxl.load_workbook(plantilla), clas.hoja('F-113'), clas, 0)
        return entorno['informes']['f113']
    antes = construir()['incorporadas'][0]
    maxima = fu.Barras.maxima
    monkeypatch.setattr(fu.Barras, 'maxima', lambda s, que, cod: None if que == 'sistema' else maxima(s, que, cod))
    monkeypatch.setattr(fu.Barras, 'factores_de_referencia', lambda *_: ({'fphms': .4, 'fc': .1}, 'media de 2 barras medidas del área'))
    informe = construir()
    f = informe['incorporadas'][0]
    assert (f['fphms'], f['fc']) == (.4, antes['fc']) and antes['fc'] not in (None, .1)
    assert any('UNOO010 le falta fphms: media de 2 barras medidas del área' in a for a in informe['avisos'])

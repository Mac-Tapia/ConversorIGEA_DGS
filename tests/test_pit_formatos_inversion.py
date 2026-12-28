"""Los formatos de inversión y COyM del estudio del plan, desde la alternativa elegida (107:RF-348 a RF-352)."""
from __future__ import annotations

import copy
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from convertersmartgrid.adaptadores.pit import formatos_tarifas as ft
from convertersmartgrid.adaptadores.pit.alternativas import _nivel_f205, con_tension_nominal
from convertersmartgrid.adaptadores.pit.formatos_inversion import CODIGOS, fuente_inversion
from convertersmartgrid.adaptadores.pit.llenado import formatos_en_blanco
from convertersmartgrid.adaptadores.pit.procedimiento import registro_pit
from convertersmartgrid.aplicacion.costos_fuentes import leer_modulos_transmision
from convertersmartgrid.dominio.pit import PitError

FECHA = '2026-12-01'
RAIZ = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def registro():
    return registro_pit(RAIZ / 'config' / 'normativa')


def _red():
    e = {'barra': [{'id': 'B-MAT', 'kv': 220.0, 'nombre': 'NORTE 220'}, {'id': 'B-AT', 'kv': 60.0, 'nombre': 'NORTE 60'},
                   {'id': 'B-MT', 'kv': 10.0, 'set': 'NORTE'}, {'id': 'B-SUR', 'kv': 60.0, 'nombre': 'SUR 60'}],
         'trafo3': [{'id': 'T0', 'hv': 'B-MAT', 'mv': 'B-AT', 'lv': 'B-MT', 'vn_hv_kv': 210.0, 'vn_mv_kv': 62.3, 'vn_lv_kv': 10.3}]}
    return SimpleNamespace(elementos=e, de_tipo=lambda t: e.get(t, []))


def _libro(ruta, *, cobre=20.0):
    """Un libro de módulos con los rótulos del oficial: saltos de línea y unidad incluidos."""
    wb = openpyxl.Workbook()
    h = wb.active
    h.append(['CODIGO', 'Descripción', 'TOTAL', 'Total Moneda Extranjera\n(USD)', 'Total Moneda Nacional \n(USD)',
              'COMPONENTE ALUMINIO (USD)', 'COMPONENTE COBRE (USD)'])
    for codigo, me, mn, al in (('TP', 500.0, 280.0, 200.0), ('CE', 50.0, 30.0, 0.0), ('LT', 10.0, 60.0, 10.0), ('SC', 40.0, 40.0, 0.0)):
        h.append([codigo, f'módulo {codigo}', me + mn + al + 20.0, me, mn, al, cobre])
    wb.save(ruta)
    return leer_modulos_transmision(ruta, columnas={'codigo': 'CODIGO', 'nombre': 'Descripción', 'total': 'TOTAL'}, unidad='u',
                                    resolucion='SINT', anio=2026, moneda='USD', url='https://ejemplo.invalid',
                                    fecha_descarga='2026-11-01')


def _plan(tabla):
    altas = [('T1', 2026, 'TP', 1.0, {'tipo': 'trafo3', 'nombre': 'T1', 'hv': 'B-MAT', 'mv': 'B-AT', 'lv': 'B-MT', 'kv': 210.0,
                                     'vn_hv_kv': 210.0, 'vn_mv_kv': 62.3, 'vn_lv_kv': 10.3}),
             ('T1/celda hv', 2026, 'CE', 1.0, {'tipo': 'celda', 'kv': 210.0}),
             ('T1/celda lv', 2026, 'CE', 1.0, {'tipo': 'celda', 'kv': 10.3}),
             ('L1', 2028, 'LT', 2.5, {'tipo': 'linea', 'nombre': 'L1', 'desde': 'B-AT', 'hasta': 'B-SUR', 'kv': 60.0}),
             ('Q1', 2029, 'SC', 1.0, {'tipo': 'compensacion', 'barra': 'B-MT', 'kv': 10.0})]
    cambios, valorados = [], []
    for eid, anio, codigo, cantidad, e in altas:
        cambios.append({'accion': 'alta', 'anio': anio, 'elemento': {'id': eid, 'titular': 'T-A', **e},
                        'costo': {'codigo': codigo, 'cantidad': cantidad, 'unidad': 'u'}})
        u = next(c.total for c in tabla.filas.values() if c.codigo == codigo)
        valorados.append({'elemento': eid, 'codigo': codigo, 'cantidad': cantidad, 'costo_unitario': u, 'costo': u * cantidad,
                          'moneda': 'USD', 'nombre': f'módulo {codigo}'})
    evaluada = {'inversion_detalle': {'oficial': {'valorados': valorados}, 'empresa': []},
                'coym_detalle': [{'elemento': 'T1', 'anio': a, 'coym': 33.6, 'codigo': 'COMAT', 'ubicacion': 'costa'}
                                 for a in (2027, 2028)]}
    return {'nombre': 'plan', 'cambios': cambios}, evaluada


def _fuente(registro, tabla, **otros):
    elegida, evaluada = _plan(tabla)
    pedido = dict(area='X', fecha=FECHA, anios=range(2025, 2030), ubicacion='costa')
    return fuente_inversion(elegida, evaluada, _red(), tabla, registro, **{**pedido, **otros})


def _hoja(registro, codigo, fuente):
    r = ft.mapeador(codigo)(registro, fuente, FECHA)
    filas = {}
    for c in r['celdas']:
        filas.setdefault(c['fila'], {})[c['campo']] = c['valor']
    return r, filas


def test_107_rf348_rf349_cada_elemento_con_su_modulo_y_sus_componentes(tmp_path, registro):
    """107:RF-348, RF-349 — la alternativa elegida llena F-301, F-302 y F-305: cada elemento con su año, su módulo y su costo en
    moneda nacional, extranjera, aluminio y cobre, que suman el costo; los extremos de la línea, por su SET."""
    f = _fuente(registro, _libro(tmp_path / 'm.xlsx'))
    _r, filas = _hoja(registro, 'F-301', f)
    linea = next(x for x in filas.values() if x.get('B') == 'L1')
    assert (linea['A'], linea['C'], linea['D'], linea['I'], linea['J']) == (2028, 'NORTE', 'SUR 60', 2.5, 'LT')
    assert [linea[x] for x in 'OPQR'] == [150.0, 25.0, 25.0, 50.0] and linea['T'] == 250.0
    _r, filas = _hoja(registro, 'F-305', f)
    por = {x['C']: x for x in filas.values() if x.get('C') in ('T1', 'T1/celda hv', 'T1/celda lv', 'L1', 'Q1')}
    assert len(por) == 5 and sum(x['Y'] for x in por.values()) == pytest.approx(1000 + 100 + 100 + 250 + 100)
    assert {x['E'] for k, x in por.items() if k != 'L1'} == {'NORTE'} and por['T1']['K'] == 'Costa'
    assert por['T1']['AB'] == pytest.approx(1000 * 0.12414366 + 33.6, abs=0.01)
    # El porcentaje de pago no lo declara el estudio: vacío, no un 100 % supuesto.
    assert por['T1']['AD'] is None and por['T1']['AE'] is None
    r, filas = _hoja(registro, 'F-302', f)
    assert any(x.get('A') == 'SET NORTE' for x in filas.values())


def test_107_rf349_un_modulo_cuya_procedencia_no_suma_su_total_queda_sin_ella(tmp_path, registro):
    """107:RF-349 — si los cuatro componentes no suman el total del módulo, no son su desagregación: el costo queda y ellos no."""
    tabla = _libro(tmp_path / 'm.xlsx', cobre=99.0)
    assert all(c.procedencia is None and c.total > 0 for c in tabla.filas.values())
    r, filas = _hoja(registro, 'F-301', _fuente(registro, tabla))
    linea = next(x for x in filas.values() if x.get('B') == 'L1')
    assert linea['T'] == 250.0 and linea['O'] is None
    assert all(c['traza'].get('motivo') for c in r['celdas'] if c['valor'] is None)


def test_107_rf350_el_nivel_sale_de_la_tension_nominal_de_la_barra(tmp_path, registro):
    """107:RF-350 — un transformador de placa 210/62,3/10,3 kV entre barras de 220, 60 y 10 es MAT/AT, y sus celdas toman la del
    lado al que se conectan; sin barra conocida queda la de placa."""
    f = _fuente(registro, _libro(tmp_path / 'm.xlsx'))
    e = {x['id']: x for x in f['estudio']['elementos']}
    assert (e['T1']['nivel'], e['T1']['parte'], e['T1']['kv']) == ('MAT', 'MAT/AT', 220.0)
    assert (e['T1/celda hv']['parte'], e['T1/celda lv']['parte'], e['Q1']['parte']) == ('MAT', 'AT/MT', 'AT/MT')
    suelto = {'tipo': 'trafo2', 'hv': 'nadie', 'lv': 'B-MT', 'vn_hv_kv': 58.0, 'vn_lv_kv': 10.3}
    assert (con_tension_nominal(suelto, _red())['vn_hv_kv'], con_tension_nominal(suelto, _red())['vn_lv_kv']) == (58.0, 10.0)


def test_107_rf351_los_resumenes_van_por_anio_y_suman_lo_mismo_que_los_elementos(tmp_path, registro):
    """107:RF-351 — el F-306 y el F-401 llevan una fila por año del plan y el acumulado del último es la suma de los elementos."""
    f = _fuente(registro, _libro(tmp_path / 'm.xlsx'))
    for codigo, total in (('F-306', sum(k['costo_total'] for k in f['estudio']['costos'].values())),
                          ('F-401', sum(k['coym'] for k in f['estudio']['coym'].values()))):
        r, filas = _hoja(registro, codigo, f)
        anuales = [x for x in filas.values() if x.get('A') in range(2025, 2030)]
        assert [x['A'] for x in anuales] == [*range(2025, 2030)] * 2 and not r['huecos']   # el titular y el total del área
        assert anuales[4]['K'] == anuales[9]['K'] == pytest.approx(total, abs=0.05)
    # El banco entra el último año: su COyM no está en el flujo y sale del mismo cuadro.
    assert f['estudio']['coym']['Q1']['coym'] > 0


def test_107_rf348_lo_que_no_se_puede_llenar_se_dice(tmp_path, registro):
    """107:RF-348 — otra moneda, o un costo sin su alta, es un error que lo nombra y no un formato a medias."""
    tabla = _libro(tmp_path / 'm.xlsx')
    elegida, evaluada = _plan(tabla)
    pedido = dict(area='X', fecha=FECHA, anios=range(2025, 2030))
    otra = copy.deepcopy(evaluada)
    otra['inversion_detalle']['oficial']['valorados'][0]['moneda'] = 'PEN'
    with pytest.raises(PitError, match='PEN'):
        fuente_inversion(elegida, otra, _red(), tabla, registro, **pedido)
    with pytest.raises(PitError, match='L1'):
        fuente_inversion({**elegida, 'cambios': [c for c in elegida['cambios'] if c['elemento']['id'] != 'L1']}, evaluada, _red(),
                         tabla, registro, **pedido)


def test_107_rf352_un_formato_exigido_en_blanco_deja_el_expediente_incompleto(tmp_path):
    """107:RF-352 — el expediente nombra como pendiente cada formato exigido que sale en blanco; el F-212, que es un dibujo, no."""
    from test_pit_armado import _armar, _caso
    r = _armar(_caso(tmp_path))
    blancos = {p['campo'] for p in r['pendientes'] if 'sale en blanco' in p['causa']}
    assert r['estado'] == 'incompleto' and 'F-208' in blancos and 'F-212' not in blancos
    # El caso valora en una moneda sintética: los siete quedan en blanco y el armado dice por qué.
    assert set(CODIGOS) <= blancos and any('F-301' in p and 'US$' in p for p in r['pendientes_del_armado'])


def test_107_rf350_el_f205_cuenta_en_mat_at_el_transformador_con_terciario_en_media():
    """107:RF-350 — 220/60/10 kV va en MAT/AT también en el F-205, y 220/10 y 60/22,9/10 en AT/MT."""
    niveles = {'MAT': [220], 'AT': [60], 'MT': [10, 22.9]}
    casos = {(220, 60, 10): 'MAT/AT', (220, 60): 'MAT/AT', (220, 10): 'AT/MT', (60, 22.9, 10): 'AT/MT', (60, 60): None}
    for kvs, parte in casos.items():
        e = {'tipo': 'trafo3', **dict(zip(('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv'), kvs))}
        assert _nivel_f205(e, _red(), niveles)[0] == parte, kvs


def test_107_rf352_manda_el_libro_que_se_entrega():
    """107:RF-352 — el formato que va lleno en el libro publicado no está en blanco; el «llenado» sin ninguna celda, sí."""
    exigidos = [{'codigo': c, 'estado': e, 'causa': 'sin fuente'} for c, e in
                (('F-101', 'plantilla'), ('F-208', 'plantilla'), ('F-212', 'plantilla'), ('F-303', 'llenado'), ('F-305', 'llenado'))]
    libros = [{'formatos': [{'codigo': 'F-101', 'estado': 'llenado', 'causa': 'del publicado'}, *exigidos[1:]]}]
    resultados = {'F-303': {'celdas': [], 'huecos': [{'causa': 'sin costos comunes'}]}, 'F-305': {'celdas': [{}], 'huecos': []}}
    r = {x['campo']: x['causa'] for x in formatos_en_blanco(exigidos, libros, resultados, salvo=('F-212',))}
    assert set(r) == {'F-208', 'F-303'} and 'sin costos comunes' in r['F-303']


def test_107_rf353_una_linea_cuesta_lo_que_suman_sus_componentes_y_no_su_subtotal(tmp_path):
    """107:RF-353 — en la hoja de líneas «TOTAL GENERAL» es un subtotal: el costo es el de la línea por kilómetro sin IGV. En las demás
    hojas, sin esa columna, sigue siendo el total declarado."""
    wb = openpyxl.Workbook()
    comunes = ['Total Moneda Extranjera\n(USD)', 'Total Moneda Nacional\n(USD)', 'COMPONENTE ALUMINIO (USD)', 'COMPONENTE COBRE (USD)']
    h = wb.active
    h.append(['CODIGO', 'Descripción', 'TOTAL', 'SERVIDUMBRE', 'COSTO DE LA LINEA POR KM SIN IGV', 'COSTO DE LA LINEA POR KM (INC IGV)', *comunes])
    h.append(['LT', 'línea', 100.0, 20.0, 120.0, 141.6, 30.0, 80.0, 10.0, 0.0])
    h = wb.create_sheet('celdas')
    h.append(['CODIGO', 'Descripción', 'TOTAL', *comunes])
    h.append(['CE', 'celda', 100.0, 60.0, 40.0, 0.0, 0.0])
    wb.save(tmp_path / 'm.xlsx')
    tabla = leer_modulos_transmision(
        tmp_path / 'm.xlsx', columnas={'codigo': 'CODIGO', 'nombre': 'Descripción', 'total': 'TOTAL'}, unidad='u', resolucion='SINT',
        anio=2026, moneda='USD', url='https://ejemplo.invalid', fecha_descarga='2026-11-01', hoja=[wb.sheetnames[0], 'celdas'])
    por = {c.codigo: c for c in tabla.filas.values()}
    assert (por['LT'].total, por['CE'].total) == (120.0, 100.0)
    assert por['LT'].procedencia == {'MN': 80.0, 'ME': 30.0, 'Al': 10.0, 'Cu': 0.0}

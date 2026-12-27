"""Spec 107 T88 — las hojas de trabajo del expediente vigente que no son formatos (107:RF-190 a RF-203).

La matriz de entregables (107:RF-175) daba 6 piezas «no» y 11 «parcial»: registros, tasas, variantes por SET, el F-123
sin mapeo, factibilidades, el detalle de cada alternativa, la evaluación de mínimo costo, el COyM, la tabla de módulos
con sus hojas y la plantilla de la reserva. Cada una sale ahora de lo calculado. Todo sintético (nombres inventados);
la prueba real con ``CSG_PIT_F100`` comprueba que cada hoja del expediente vigente tiene su generador."""
from __future__ import annotations

import json
import os
import random
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from convertersmartgrid.adaptadores.pit import entregables_vigente, hojas_vigente as hv
from convertersmartgrid.adaptadores.pit.demanda_regulatoria import CurvaSumada, Topologia, tabla_de_registros
from convertersmartgrid.dominio.pit import PitError


def _fila(sistema, set_, barra, kv, serie, **extra):
    return {'sistema': sistema, 'set': set_, 'barra': barra, 'tension_kv': kv, 'potencia_mw': serie, **extra}


# ------------------------------------------------------------------------------------------------------------ RF-190
@pytest.mark.parametrize('seed', (5, 23))
def test_107_rf190_registros_de_cada_devanado_en_los_instantes_comunes(seed):
    """107:RF-190 — «Registros»: P y Q de cada devanado en el orden sistema → SET → devanado, solo en los instantes en
    que todos tienen registro; un devanado con hueco no entra y su causa se dice."""
    rng = random.Random(seed)
    t0 = datetime(2025, 1, 1)
    n = rng.randint(5, 12)
    curvas = {d: CurvaSumada(d, {t0 + timedelta(minutes=15 * i): (rng.uniform(1, 9), rng.uniform(0, 2))
                                 for i in range(n) if not (d == 'D2' and i == 0)}) for d in ('D1', 'D2')}
    curvas['D3'] = CurvaSumada('D3', {}, hueco='sin medida de A9')
    topo = Topologia({'SIS-X': ['S1', 'S2']}, {'S1': ['D1'], 'S2': ['D2', 'D3']},
                     {'D1': ['A1'], 'D2': ['A2'], 'D3': ['A9']})
    tabla = tabla_de_registros(curvas, topo)
    assert [c['devanado'] for c in tabla['columnas']] == ['D1', 'D2']
    assert len(tabla['filas']) == n - 1 and tabla['filas'][0][0] == t0 + timedelta(minutes=15)
    assert tabla['filas'][0][1:3] == list(curvas['D1'].puntos[t0 + timedelta(minutes=15)])
    assert tabla['huecos'] == ['D3: sin medida de A9']
    hoja = hv.hoja_registros(tabla)
    assert hoja.nombre == 'Registros' and hoja.libro == 'F-100'
    assert hoja.filas[2][1:] == ['D1', 'D1', 'D2', 'D2'] and hoja.filas[3][1:3] == ['kW', 'kVAR']
    assert hv.hoja_registros({'columnas': [], 'filas': []}) is None


# ------------------------------------------------------------------------------------------------------------ RF-191
def test_107_rf191_tasas_perdidas_equivalentes_y_ventas_de_la_cadena():
    """107:RF-191 — «Tasas»: venta del año entre la del anterior por sistema y nivel, (1 + %p) por nivel y las ventas."""
    serie = [{'at_mwh': 100.0, 'mt_mwh': 200.0, 'bt_mwh': 0.0, 'total_mwh': 300.0},
             {'at_mwh': 110.0, 'mt_mwh': 210.0, 'bt_mwh': 0.0, 'total_mwh': 320.0}]
    hoja = hv.hoja_tasas({'f108': {'SIS-Y': serie}, 'perdidas': {'p': {'at': 0.0, 'mt': 0.05, 'bt': 0.1}}}, 2024)
    filas = hoja.filas
    assert filas[1] == ['SISTEMA', 'NT', 2024, 2025]
    assert filas[2] == ['SIS-Y', 'AT', None, pytest.approx(1.1)] and filas[4] == ['SIS-Y', 'BT', None, None]
    assert ['MT', pytest.approx(1.05)] in filas and ['SIS-Y', 'TOTAL', 300.0, 320.0] in filas
    assert hv.hoja_tasas(None, 2024) is None


# ------------------------------------------------------------------------------------------------------------ RF-192
def test_107_rf192_variantes_por_set_y_las_del_sistema_a_remunerar():
    """107:RF-192 — la variante por SET suma los devanados de cada barra; con usuario, una fila por usuario; el
    «F-120 (SET)SER» solo con las SET que toca la alternativa elegida (por su ``set`` o por la de sus barras)."""
    filas = [_fila('S', 'SET-A', 'BA', 10.0, [1.0, 2.0], devanado='T1'),
             _fila('S', 'SET-A', 'BA', 10.0, [0.5, None], devanado='T2'),
             _fila('S', 'SET-B', 'BB', 22.9, [3.0, 3.5], devanado='T3')]
    h = hv.hoja_por_set('F-120 (SET)', 'F-100', filas, 2030)
    assert h.filas[0][-2:] == [2030, 2031]
    assert h.filas[1] == ['S', 'SET-A', 'BA', 10.0, 1.5, None] and h.filas[2][1] == 'SET-B'
    u = hv.hoja_por_set('F-116 (SET)', 'F-100', [{**filas[0], 'nombre': 'U1'}, {**filas[0], 'nombre': 'U2'}], 2030,
                        con_usuario=True)
    assert [f[4] for f in u.filas[1:]] == ['U1', 'U2'] and u.filas[0][4] == 'USUARIO'
    red = SimpleNamespace(elementos={'barra': [{'id': 'BB', 'set': 'SET-B'}]})
    sets = hv.sets_del_ser(red, [{'elemento': {'id': 'L1', 'desde': 'BB', 'hasta': 'BX'}}])
    assert sets == ['SET-B']
    ser = hv.hoja_por_set('F-120 (SET)SER', 'F-200', filas, 2030, sets=sets)
    assert [f[1] for f in ser.filas[1:]] == ['SET-B']
    assert hv.hoja_por_set('F-120 (SET)SER', 'F-200', filas, 2030, sets=['OTRA']) is None


# ------------------------------------------------------------------------------------------------------------ RF-193
def test_107_rf193_una_hoja_de_factibilidades_por_titular():
    """107:RF-193 — «Factib. <titular>» con las demandas nuevas que entraron por su factibilidad o su institución, el
    documento con su huella y la tasa comparada; las reconocidas en Precios en Barra no van."""
    aceptadas = [{'nombre': 'Carga 1', 'titular': 'TIT-A', 'origen': 'factibilidad', 'sistema': 'S',
                  'documento': {'nombre': 'c1.pdf', 'huella': 'f' * 64}, 'similitud': {'tasa_pct': 3.0,
                                                                                      'referencia_pct': 2.5,
                                                                                      'diferencia_pp': 0.5}},
                 {'nombre': 'Carga 2', 'origen': 'institucion', 'documento': {'nombre': 'c2.pdf'}},
                 {'nombre': 'Reconocida', 'origen': 'precios_en_barra'}]
    hojas = hv.hojas_factibilidad(aceptadas, 'TIT-B')
    assert [h.nombre for h in hojas] == ['Factib. TIT-A', 'Factib. TIT-B']
    assert hojas[0].filas[2][1:3] == ['c1.pdf', 'f' * 64] and hojas[0].filas[2][-1] == 0.5
    assert all(entregables_vigente.clave_de_hoja(h.nombre).startswith('FACTIB.') for h in hojas)


# ------------------------------------------------------------------------------------------------- RF-194 a RF-196
def _comparacion():
    alt = {'nombre': 'refuerzo', 'perdidas_mw': {2030: 0.2, 2031: 0.25}, 'perdidas_mwh': {2030: 900.0, 2031: 1000.0},
           'factor_carga': {2030: 0.6, 2031: 0.62}, 'perdidas_valor': {2030: 0.0, 2031: 50.0},
           'inversion': {'XTS': 500.0}, 'coym_por_anio': {2031: {'XTS': 10.0}},
           'inversion_detalle': {'oficial': {'valorados': [{'elemento': 'T-2', 'costo': 500.0, 'moneda': 'XTS'}]}},
           'valor_presente_desglose': {'XTS': {'inversion': 500.0, 'coym': 8.9, 'perdidas': 44.6, 'total': 553.5}},
           'motivos': []}
    return {'reglas': {'pit.tasa_actualizacion': {'valor': 0.12}}, 'alternativas': [alt], 'orden': ['refuerzo']}


def test_107_rf194_rf195_detalle_de_cada_alternativa_y_evaluacion_de_minimo_costo():
    """107:RF-194, RF-195 — «Alt1» con pérdidas, factor de carga, precios y costo por año; «Eval. de Minimo Costo»
    con la inversión en su año de ejecución, el flujo por año y su valor presente, y la de mínimo costo."""
    precios = {'moneda': 'XTS', 'potencia_kw_mes': 10.0, 'energia_kwh': 0.05}
    alts = hv.hojas_alternativas(_comparacion(), precios)
    assert [h.nombre for h in alts] == ['Alt1'] and alts[0].libro == 'F-205'
    assert alts[0].filas[1] == ['Concepto', 2030, 2031] and alts[0].filas[2] == ['Pérdidas de potencia (MW)', 0.2, 0.25]
    assert ['Precio de energía', 0.05, 'por kWh'] in alts[0].filas
    assert hv.hojas_alternativas(_comparacion(), None)[0].huecos
    ev = hv.hoja_eval_minimo_costo(_comparacion(), [{'nombre': 'refuerzo', 'cambios': [
        {'elemento': {'id': 'T-2'}, 'anio': 2031}]}], precios, 'AREA-X')
    assert [2031, 500.0, 10.0, 50.0, 560.0] in ev.filas and [2030, 0.0, 0.0, 0.0, 0.0] in ev.filas
    assert ['VALOR PRESENTE (XTS)', 500.0, 8.9, 44.6, 553.5] in ev.filas
    assert ev.filas[-1] == ['Alternativa de mínimo costo', 'refuerzo']


def test_107_rf196_cuadro_del_coym_de_la_regla_vigente():
    """107:RF-196 — «COYM»: el cuadro por ubicación y nivel con su código, o el porcentaje único, en fracción."""
    cuadro = {'porcentajes': {'costa': {'AT': 2.83, 'MT': 4.49}}, 'codigos': {'costa': {'AT': 'COAT'}}}
    h = hv.hoja_coym({'valor': cuadro, 'norma': 'NORMA-X'})
    assert h.filas[1] == ['COAT', 'costa', 'AT', pytest.approx(0.0283), 'NORMA-X']
    assert h.filas[2][0] is None and hv.hoja_coym({'valor': 2.0, 'norma': 'N'}).filas[1][3] == pytest.approx(0.02)
    assert hv.hoja_coym(None) is None


# ------------------------------------------------------------------------------------------------ RF-197, RF-198
def test_107_rf197_rf198_tabla_de_modulos_y_hojas_de_su_libro(tmp_path):
    """107:RF-197, RF-198 — «RESUMEN MODULOS <año>» desde la tabla de costos vigente; del libro de la fuente se copian
    los indirectos, los parámetros de obras civiles y las hojas de cálculo de módulo, con la huella del libro; las demás
    hojas (la tabla ya emitida, otras) no."""
    fuente = SimpleNamespace(resolucion='RES-X', moneda='XTS', anio=2023, nombre='Módulos', huella='a' * 64)
    costo = SimpleNamespace(codigo='TP-S', sector='', nombre='Transformador', unidad='u', componentes={'total': 9.0})
    h = hv.hoja_resumen_modulos(SimpleNamespace(fuente=fuente, filas={('TP-S', '', '', ''): costo}))
    assert h.nombre == 'RESUMEN MODULOS 2023' and h.filas[2] == [1, 'Transformador', 'TP-S', None, 'u', 9.0]
    assert entregables_vigente.clave_de_hoja(h.nombre).startswith('RESUMEN MODULOS')
    libro = openpyxl.Workbook()
    libro.active.title = 'RESUMEN MODULOS 2023'
    for nombre in ('INDIRECTOS SE', 'Parametros OC', 'TP-060MTMT-040COE_R', 'Notas'):
        libro.create_sheet(nombre).append([nombre, 1.5])
    ruta = tmp_path / 'modulos.xlsx'
    libro.save(ruta)
    copiadas = hv.hojas_de_la_fuente(ruta, ya=['RESUMEN MODULOS 2023'])
    assert [c.nombre for c in copiadas] == ['INDIRECTOS SE', 'Parametros OC', 'TP-060MTMT-040COE_R']
    assert copiadas[1].filas[0] == ['Parametros OC', 1.5] and 'sha256' in copiadas[0].fuente


# ------------------------------------------------------------------------------------------------------------ RF-199
def test_107_rf199_plantilla_de_la_reserva_con_la_demanda_de_cada_set():
    """107:RF-199 — «TRANSFORMADORES»: un transformador por fila con la demanda de su SET de los años 1 a 10 (sin el
    año 0) y su factor de carga; lo que la red no declara (módulo, tipo de sistema) se nombra."""
    f120 = hv.hoja_por_set('F-120 (SET)', 'F-100', [_fila('S', 'SET-A', 'BA', 10.0, [1.0, 2.0, 3.0])], 2025)
    red = SimpleNamespace(elementos={'trafo2': [{'id': 'T1', 'set': 'SET-A', 'modulo': 'TP-S', 'tipo_sistema': 'SST'},
                                                {'id': 'T2', 'set': 'SET-Z'}]})
    h = hv.hoja_transformadores(red, f120, area='AREA-X', fc_por_set={'SET-A': 0.7}, titular='TIT', anios=3)
    assert h.filas[0][-3:] == ['Año1', 'Año2', 'Año3']
    assert h.filas[1] == ['AREA-X', None, 'TIT', 'SET-A', None, 'SST', 'TP-S', 0.7, 2.0, 3.0, None]
    assert any('SET-Z' in x for x in h.huecos) and any('T2' in x and 'Módulo' in x for x in h.huecos)
    assert hv.hoja_transformadores(SimpleNamespace(elementos={}), f120, area='A') is None


# ------------------------------------------------------------------------------------------------------------ RF-200
def test_107_rf200_un_libro_por_grupo_con_nombres_validos_y_sin_repetir(tmp_path):
    """107:RF-200 — un libro por grupo en ``hojas_vigente``; un nombre repetido o con caracteres prohibidos se
    corrige; un libro fuera de los grupos se rechaza."""
    hojas = [hv.Hoja('Alt1', 'F-205', [['a']]), hv.Hoja('Alt1', 'F-205', [['b']]),
             hv.Hoja(hv._nombre('Factib. A/B:C'), 'F-100', [['c']])]
    salidas = hv.escribir_hojas(tmp_path, hojas)
    assert set(salidas) == {'F-205', 'F-100'} and salidas['F-205'].parent.name == hv.CARPETA
    assert openpyxl.load_workbook(salidas['F-205']).sheetnames == ['Alt1', 'Alt1 (2)']
    assert openpyxl.load_workbook(salidas['F-100']).sheetnames == ['Factib. A B C']
    assert not list((tmp_path / hv.CARPETA).glob('*.tmp'))
    with pytest.raises(PitError, match='libro'):
        hv.escribir_hojas(tmp_path, [hv.Hoja('X', 'OTRO', [])])


# ------------------------------------------------------------------------------------------------------------ RF-201
def test_107_rf201_el_armado_deja_las_hojas_en_el_expediente(tmp_path):
    """107:RF-201 — el expediente armado lleva sus hojas de trabajo en ``hojas_vigente`` (alternativas, evaluación,
    COyM, módulos y la plantilla de la reserva), en la relación de sustento; lo que falta (la demanda) se nombra."""
    from test_pit_armado import _armar, _caso

    r = _armar(_caso(tmp_path))
    nombres = {(h['libro'], h['hoja']) for h in r['hojas_vigente']}
    assert {('F-205', 'Alt1'), ('F-300', 'Eval. de Minimo Costo'), ('F-300', 'COYM'),
            ('F-300', 'RESUMEN MODULOS 2001'), ('Plantilla de Carga de Datos', 'TRANSFORMADORES')} <= nombres, nombres
    assert openpyxl.load_workbook(r['salidas']['hojas_F-300']).sheetnames[:3] == ['Eval. de Minimo Costo', 'COYM',
                                                                                  'RESUMEN MODULOS 2001']
    relacion = {f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))}
    assert {f'{hv.CARPETA}/F-205.xlsx', f'{hv.CARPETA}/F-300.xlsx'} <= relacion
    assert any(p.startswith('hojas del expediente vigente: Registros') for p in r['pendientes_del_armado'])
    # Cada hoja emitida es una pieza «sí» del catálogo de entregables (107:RF-175).
    catalogo = entregables_vigente.leer_catalogo()
    m = entregables_vigente.matriz([{'libro': h['libro'], 'hoja': h['hoja']} for h in r['hojas_vigente']], catalogo)
    assert m['sin_catalogo'] == [] and {p['estado'] for p in m['piezas']} == {'si'}


# ------------------------------------------------------------------------------------------------------------ RF-202
def test_107_rf202_el_f123_con_su_mapeo_comprobado_contra_la_plantilla():
    """107:RF-202 — las celdas del área, el año y el mapa del F-123 salen del mapeo, con cada rótulo comprobado en la
    plantilla transcrita; un rótulo que la plantilla ya no trae es un error que lo nombra."""
    from test_pit_formatos import NORMATIVA
    from convertersmartgrid.adaptadores.pit.densidad import resultado_f123
    from convertersmartgrid.adaptadores.pit.plantillas import cabecera_del_mapeo, cargar_mapeo
    from convertersmartgrid.dominio.registro_normativo import cargar_registro

    registro = cargar_registro(NORMATIVA)
    celdas = cabecera_del_mapeo(registro, 'F-123')
    assert celdas == {'area': 'B4', 'anio': 'H4', 'imagen': 'A6'}
    mapas = {'anios': {2030: {'dxf': 'a.dxf', 'csv': 'a.csv', 'png': 'a.png'}}, 'calculo': 'c', 'lado_m': 1000,
             'avisos': []}
    r = resultado_f123(mapas, 'AREA-X', celdas={**celdas, 'anio': 'I4'})
    assert [c['celda'] for c in r['celdas']] == ['F-123!B4', 'F-123!I4'] and r['imagenes'][0]['celda'] == 'F-123!A6'
    mapeo = cargar_mapeo()
    mapeo['formatos']['F-123']['cabecera'][1]['rotulo'] = [4, 'G', 'OTRO RÓTULO']
    with pytest.raises(PitError, match='OTRO RÓTULO'):
        cabecera_del_mapeo(registro, 'F-123', mapeo=mapeo)
    assert entregables_vigente.leer_catalogo()['F-123']['mapeo'] is True


# ------------------------------------------------------------------------------------------------------------ RF-203
def test_107_rf203_ninguna_pieza_queda_parcial_ni_sin_emitir():
    """107:RF-203 — el catálogo de entregables no tiene piezas «parcial» ni «no»: cada una con su generador."""
    catalogo = entregables_vigente.leer_catalogo()
    assert {k for k, v in catalogo.items() if v['estado'] != 'si'} == set()
    assert all(entregables_vigente.generador_existe(v.get('generador')) for v in catalogo.values())


@pytest.mark.skipif(not os.environ.get('CSG_PIT_F100'), reason='sin CSG_PIT_F100 (el F-100 del expediente vigente)')
def test_107_rf203_real_todas_las_hojas_del_expediente_vigente_con_generador():
    """107:RF-203 — todas las hojas de todos los libros del expediente vigente del área son piezas «sí»."""
    carpeta = Path(os.environ['CSG_PIT_F100']).parents[2]
    m = entregables_vigente.matriz(entregables_vigente.hojas_del_expediente(carpeta))
    assert m['sin_catalogo'] == [] and m['incoherentes'] == []
    assert m['cuenta']['parcial'] == 0 and m['cuenta']['no'] == 0, m['cuenta']

def test_107_rf205_el_manual_describe_el_flujo_del_pit_en_su_orden():
    """107:RF-205 — el manual del operador trae el flujo del PIT de punta a punta y en su orden."""
    manual = (Path(__file__).resolve().parents[1] / 'docs' / 'MANUAL_OPERADOR.md').read_text(encoding='utf-8')
    seccion = manual.split('### 11. El PIT de punta a punta', 1)[1].split('\n## ', 1)[0]
    hitos = ('F-100', 'F-121', '.pfd', 'copia', 'PIT-EDL', '20xx_D', 'Espera', 'escalera', 'MADRL', 'diferimiento',
             'periodo, año y obra', '20xx_P', 'F-200', 'F-300', 'comparación')
    posiciones = [seccion.find(h) for h in hitos]
    assert all(p >= 0 for p in posiciones), [h for h, p in zip(hitos, posiciones) if p < 0]
    orden = [seccion.find(h) for h in ('20xx_D', 'escalera', 'periodo, año y obra', '20xx_P', 'F-200')]
    assert orden == sorted(orden)


def test_107_rf328_las_hojas_del_libro_publicado_no_se_piden_y_la_set_sale_de_su_barra(tmp_path):
    """107:RF-328, RF-329 — con el libro de demanda publicado, sus hojas no se dan por falta; el transformador toma la SET de su
    barra aunque la red la nombre con la barra y la carga; y un dato que falta en varios se dice una vez."""
    f120 = [_fila('S', 'SET A', 'BA010', 10.0, [1.0, 2.0, 3.0])]
    red = SimpleNamespace(elementos={'barra': [{'id': 'b1', 'set': 'SET A BA010 Lod 1'}, {'id': 'b2', 'set': 'OTRA'}, {'id': 'h'}],
                                     'trafo2': [{'id': 'T1', 'hv': 'h', 'lv': 'b1'}, {'id': 'T2', 'hv': 'h', 'lv': 'b2'}]})
    assert hv.set_de_cada_barra(red, f120) == {'b1': 'SET A', 'b2': 'OTRA'}
    assert hv.sets_del_ser(red, [{'elemento': {'lv': 'b1', 'set': 'SET A BA010'}}], hv.set_de_cada_barra(red, f120)) == ['SET A']
    comun = dict(area='X', anio_0=2025, red=red, fuentes={}, registros=None, resumen={'filas': {'F-120': f120}},
                 demandas_nuevas=None, comparacion=None)
    sin = hv.hojas_del_expediente(tmp_path / 'a', **comun)['pendientes']
    con = hv.hojas_del_expediente(tmp_path / 'b', **comun, publicado={'hojas': ['Registros', 'Tasas', 'F-110 (SET)', 'F-116 (SET)',
                                                                               'F-120 (SET)', 'Factib. X']})['pendientes']
    assert [p.split(':')[0] for p in sin if p not in con] == ['Registros', 'Tasas', 'F-110 (SET)', 'F-116 (SET)', 'Factib.']
    modulo = [p for p in con if 'Módulo Estándar' in p]
    assert len(modulo) == 1 and '(2)' in modulo[0] and 'T1' in modulo[0] and 'T2' in modulo[0]
    assert next(p for p in con if 'sin demanda por año' in p).endswith('T2 (OTRA)')

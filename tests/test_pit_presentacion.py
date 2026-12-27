"""La presentación del estudio del PIT y de su modificación según la Norma Tarifas (107 T79, 107:RF-110 a RF-125).

Libros oficiales y su enlace (arts. 29 y 30), versión impresa foliada (5.5), Word y KMZ (5.6), memoria por sección
(5.4), UTM único y planilla conforme a obra (art. 31), niveles por rango y decimales (29.2), obras del plan aprobado y
SCTPT (5.7.2), propuesta con POC y CMA (5.7.6) y la modificación del Plan (5.8.1 a 5.8.3). Todo sintético: ninguna
distribuidora ni dato real.

Los módulos nuevos se importan dentro de cada prueba (``_de``): sin ellos la prueba falla por aserción y dice cuál
falta, en vez de romper la colección del fichero entero.
"""
from __future__ import annotations

import copy
import importlib
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from test_pit_armado import _armar, _caso, _excel
from test_pit_expediente import _piezas
from test_pit_formatos import FUENTE_RED, NORMATIVA, _red

from convertersmartgrid.adaptadores.pit.expediente import abrir, emitir
from convertersmartgrid.adaptadores.pit.llenado import llenar_formatos
from convertersmartgrid.adaptadores.pit.plantillas import cargar_mapeo
from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.pit.programa import FilaPrograma, Programa
from convertersmartgrid.dominio.registro_normativo import cargar_registro

REG = cargar_registro(NORMATIVA)


def _de(modulo: str, *nombres: str):
    """Las funciones de un módulo del paquete; si no existe el módulo o una función, la prueba falla diciéndolo."""
    try:
        m = importlib.import_module(f'convertersmartgrid.{modulo}')
    except ModuleNotFoundError:
        m = None
    assert m is not None, f'falta el módulo {modulo}'
    faltan = [n for n in nombres if not hasattr(m, n)]
    assert not faltan, f'{modulo} no tiene {faltan}'
    return [getattr(m, n) for n in nombres] if len(nombres) > 1 else getattr(m, nombres[0])


def _llenado_red(**cambios):
    return llenar_formatos(REG, {'red': {'fuente': FUENTE_RED, 'red': cambios.get('red') or _red()}})


# --- RF-110: un libro por libro oficial, con su versión impresa ------------------------------------------------------

def test_107_rf110_cada_formato_en_su_libro_oficial_con_su_estado():
    """107:RF-110 — los formatos se agrupan en los seis libros oficiales del registro; los F-5xx van como plantilla con
    la causa del art. 29.1 y los llenados con su estado."""
    libros_de_la_entrega = _de('adaptadores.pit.libros', 'libros_de_la_entrega')
    libros = libros_de_la_entrega(REG, _llenado_red())
    oficiales = [l for l in libros if l['libro']]
    assert len(oficiales) == 6 and all(l['sha256'] for l in oficiales)
    estado = {f['codigo']: f for l in libros for f in l['formatos']}
    assert estado['F-001']['estado'] == 'llenado'
    assert estado['F-501']['estado'] == 'plantilla' and '29.1' in estado['F-501']['causa']
    assert estado['F-301']['estado'] == 'plantilla' and estado['F-301']['causa']


def _excel_con_pdf(orden):
    """El motor simulado (openpyxl) y, si el plan lo pide, su versión impresa: un PDF mínimo en la ruta del plan."""
    import re
    plan = json.loads(Path(re.search(r"-LiteralPath '([^']+)'", orden).group(1)).read_text(encoding='utf-8'))
    resultado = _excel(orden)
    if plan.get('pdf'):
        pdf_de_texto = _de('adaptadores.pit.imprimible', 'pdf_de_texto')
        Path(plan['pdf']).write_bytes(pdf_de_texto([['libro impreso']]))
    return resultado


def test_107_rf110_el_libro_sale_sobre_su_plantilla_con_su_pdf_y_su_manifiesto(tmp_path, monkeypatch):
    """107:RF-110 — el libro se escribe sobre la copia de su plantilla oficial (sha comprobado), con su PDF al lado,
    ambos en el sustento, y libros.json lo dice; una plantilla con otro sha no se usa."""
    _de('adaptadores.pit.libros', 'escribir_libros')
    libros = importlib.import_module('convertersmartgrid.adaptadores.pit.libros')
    fuentes = tmp_path / 'fuentes' / 'libros'
    fuentes.mkdir(parents=True)
    oficial = openpyxl.Workbook()
    oficial.active.title = 'F-001'
    oficial.create_sheet('F-002')
    oficial.create_sheet('F-003')
    oficial.save(fuentes / 'demo.xlsx')
    import hashlib
    sha = hashlib.sha256((fuentes / 'demo.xlsx').read_bytes()).hexdigest()
    llenado = _llenado_red()
    monkeypatch.setattr(libros, 'libros_de_la_entrega', lambda registro, ll, fecha=None: [
        {'libro': 'demo.xlsx', 'sha256': sha,
         'formatos': [{'codigo': c, 'estado': 'llenado', 'causa': '', 'huecos': []}
                      for c in ('F-001', 'F-002', 'F-003')]}])
    mapeo = copy.deepcopy(cargar_mapeo())
    mapeo['alias']['F-000']['equivale_a'] = []
    mapeo['alias']['F-000']['plantilla_oficial'] = {'ruta_relativa': 'libros/demo.xlsx', 'sha256': sha}
    carpeta = abrir(tmp_path / 'ws', 'AD-X', '2025-2029', REG, fecha_apertura='2001-06-01')
    r = libros.escribir_libros(carpeta, REG, llenado, tmp_path / 'fuentes', ejecutar=_excel_con_pdf, mapeo=mapeo)
    fila = r['manifiesto']['libros'][0]
    assert fila['fichero'] == 'demo-AD-X_2025-2029.xlsx' and fila['pdf'] == 'demo-AD-X_2025-2029.pdf'
    assert (carpeta / fila['fichero']).is_file() and (carpeta / fila['pdf']).is_file()
    assert set(r['sustento']) == {fila['fichero'], fila['pdf']}
    assert json.loads((carpeta / 'libros.json').read_text(encoding='utf-8')) == r['manifiesto']
    assert hashlib.sha256((fuentes / 'demo.xlsx').read_bytes()).hexdigest() == sha
    # 107:RF-328: con sus formatos en un libro ya publicado no se escribe vacío; con otro que no los trae todos, sí.
    monkeypatch.setattr(libros, 'libros_de_la_entrega', lambda registro, ll, fecha=None: [
        {'libro': 'demo.xlsx', 'sha256': sha, 'formatos': [{'codigo': c, 'estado': 'plantilla', 'causa': 'x', 'huecos': []}
                                                           for c in ('F-001', 'F-002')]}])
    assert (carpeta / 'demo-AD-X_2025-2029.xlsx').is_file()                  # el de la vuelta anterior, que se retira
    for hojas, sale in ((['F-001', 'F-002', 'Otra'], False), (['F-001'], True)):
        r = libros.escribir_libros(carpeta, REG, llenado, tmp_path / 'fuentes', ejecutar=_excel_con_pdf, mapeo=mapeo,
                                   publicado={'nombre': 'F-100.xlsx', 'hojas': hojas})
        assert all((carpeta / f'demo-AD-X_2025-2029.{s}').is_file() is sale for s in ('xlsx', 'pdf'))
        assert bool(r['manifiesto']['libros'][0]['fichero']) is sale and bool(r['manifiesto']['pendientes']) is sale
    monkeypatch.setattr(libros, 'libros_de_la_entrega', lambda registro, ll, fecha=None: [
        {'libro': 'demo.xlsx', 'sha256': 'f' * 64, 'formatos': [{'codigo': 'F-001', 'estado': 'llenado'}]}])
    with pytest.raises(PitError, match='FUENTE ALTERADA'):
        libros.escribir_libros(carpeta, REG, llenado, tmp_path / 'fuentes', ejecutar=_excel_con_pdf, mapeo=mapeo)


def test_107_rf110_el_armado_entrega_los_libros_y_dice_los_que_faltan(tmp_path):
    """107:RF-110 — el expediente armado trae libros.json con los seis libros: el F-000 escrito y, sin su plantilla
    oficial en la carpeta de fuentes, cada uno de los demás con su motivo, sin detener el expediente."""
    x = _caso(tmp_path)
    r = _armar(x)
    manifiesto = r.get('libros')
    assert manifiesto is not None, 'el armado no entrega los libros de la entrega'
    assert (Path(r['carpeta']) / 'libros.json').is_file()
    motivos = [l['motivo'] for l in manifiesto['libros'] if l['libro']]
    assert len(motivos) == 6 and sum('falta la plantilla oficial' in m for m in motivos) == 5
    assert any('Información General' in m for m in motivos)


# --- RF-111: enlace del Gráfico 2 --------------------------------------------------------------------------------

def test_107_rf111_vinculos_solo_por_el_grafico_2_y_desde_un_origen_llenado():
    """107:RF-111 — F-201 ← F-120 (demanda → SER) es una fórmula hacia el otro libro; F-120 ← F-301 (inversión →
    demanda) no está en el Gráfico 2, y un origen sin llenar daría una celda vacía: los dos son errores."""
    libros_de_la_entrega, vinculos_entre_libros = _de('adaptadores.pit.libros', 'libros_de_la_entrega',
                                                      'vinculos_entre_libros')
    llenado = {'formatos': [{'codigo': c, 'estado': 'llenado'} for c in ('F-120', 'F-201', 'F-301')]}
    libros = libros_de_la_entrega(REG, llenado)
    nombres = {l['libro']: Path(l['libro']).stem + '.xlsx' for l in libros if l['libro']}
    salida = vinculos_entre_libros([{'celda': 'F-201!C10', 'origen': 'F-120!D12'}], libros, nombres, REG)
    [(libro, [v])] = salida.items()
    assert v['celda'] == 'F-201!C10' and v['formula'].startswith("='[") and v['formula'].endswith("F-120'!D12")
    with pytest.raises(PitError, match='Gráfico 2'):
        vinculos_entre_libros([{'celda': 'F-120!C10', 'origen': 'F-301!D12'}], libros, nombres, REG)
    with pytest.raises(PitError, match='no está llenado'):
        vinculos_entre_libros([{'celda': 'F-501!C10', 'origen': 'F-110!D12'}], libros, nombres, REG)


# --- RF-112: versión impresa por volúmenes y foliada --------------------------------------------------------------

def test_107_rf112_volumenes_impresos_con_rotulo_y_folio_consecutivo(tmp_path):
    """107:RF-112 — cada volumen en su PDF, cada hoja con el rótulo del volumen y su folio, sin reiniciar de un volumen
    al siguiente; el DXF es electrónico y queda como hueco; la relación lleva los folios impresos."""
    imprimir_expediente = _de('adaptadores.pit.imprimible', 'imprimir_expediente')
    from pypdf import PdfReader
    x = _piezas(tmp_path)
    (x['carpeta'] / 'plano.dxf').write_text('0\nEOF\n', encoding='utf-8')
    sustento = {'plano.dxf': {'descripcion': 'Plano de la red', 'uso': 'num. 5.6'}}
    base = dict(celdas=x['celdas'], diagnostico=x['diag'], comparacion=x['comp'], programa=x['prog'],
                sustento=sustento)
    emitir(x['carpeta'], x['registro'], **base)
    organizacion = {'volumenes': [{'volumen': 'I', 'titulo': 'Memoria'}, {'volumen': 'II', 'titulo': 'Cuadros'}],
                    'documentos': {'memoria.json': 'I', 'memoria.docx': 'I', 'cuadros.json': 'II',
                                   'plano.dxf': 'II'}}
    impreso = imprimir_expediente(x['carpeta'], organizacion, REG, rotulo='PIT AD')
    uno, dos = impreso['volumenes_impresos']
    assert dos['folio_desde'] == uno['folio_hasta'] + 1 and uno['folio_desde'] == 1
    paginas = PdfReader(dos['pdf']).pages
    assert len(paginas) == dos['folio_hasta'] - dos['folio_desde'] + 1
    texto = paginas[0].extract_text()
    assert f'Folio {dos["folio_desde"]:04d}' in texto and 'Volumen II' in texto
    assert [h['fichero'] for h in impreso['huecos']] == ['plano.dxf']
    salidas = emitir(x['carpeta'], x['registro'], **base, volumenes=impreso['volumenes'])
    filas = {f['fichero']: f for f in json.loads(salidas['relacion'].read_text(encoding='utf-8'))}
    for fichero in ('memoria.json', 'memoria.docx', 'cuadros.json'):
        assert filas[fichero]['folio_desde'] == impreso['folios'][fichero]['folio_desde'], fichero
    assert Path(impreso['carpeta']).parent == x['carpeta'].parent


def test_107_rf112_sin_volumenes_o_con_un_volumen_desconocido_no_se_imprime(tmp_path):
    """107:RF-112 — sin volúmenes, o con un documento en un volumen que no existe, es un error que lo nombra."""
    imprimir_expediente = _de('adaptadores.pit.imprimible', 'imprimir_expediente')
    carpeta = abrir(tmp_path / 'ws', 'AD-X', '2025-2029', REG, fecha_apertura='2001-06-01')
    with pytest.raises(PitError, match='volúmenes'):
        imprimir_expediente(carpeta, {'volumenes': []}, REG)
    with pytest.raises(PitError, match="'IX'"):
        imprimir_expediente(carpeta, {'volumenes': [{'volumen': 'I'}], 'documentos': {'expediente.json': 'IX'}}, REG)


# --- RF-113 y RF-115: Word y memoria por sección --------------------------------------------------------------------

def test_107_rf113_memoria_en_word_con_el_mismo_contenido_y_los_mismos_bytes(tmp_path):
    """107:RF-113 — la memoria sale también en .docx, con los datos de su JSON, y el mismo caso da los mismos bytes."""
    from docx import Document
    carpetas = []
    for n in ('uno', 'dos'):
        x = _piezas(tmp_path / n)
        emitir(x['carpeta'], x['registro'], celdas=x['celdas'], diagnostico=x['diag'], comparacion=x['comp'],
               programa=x['prog'])
        carpetas.append(x['carpeta'])
    word = carpetas[0] / 'memoria.docx'
    assert word.is_file(), 'la memoria no sale en Word'
    texto = '\n'.join(p.text for p in Document(str(word)).paragraphs)
    memoria = json.loads((carpetas[0] / 'memoria.json').read_text(encoding='utf-8'))
    assert all(k.replace('_', ' ').capitalize() in texto for k in memoria)
    assert word.read_bytes() == (carpetas[1] / 'memoria.docx').read_bytes()


def test_107_rf115_memoria_de_la_seccion_desde_sus_celdas_y_metodologia_fiel():
    """107:RF-115 — la sección de información general dice sus criterios (reglas), sus fuentes con huella y sus
    formatos; la metodología de las alternativas dice MW si las pérdidas no se valoraron."""
    secciones_de_memoria, metodologia_alternativas = _de('adaptadores.pit.entrega_estudio', 'secciones_de_memoria',
                                                         'metodologia_alternativas')
    secciones = secciones_de_memoria(_llenado_red()['celdas'])
    ig = secciones['informacion_general']
    assert ig['resultados']['formatos'] == ['F-001', 'F-002', 'F-003']
    assert ig['entradas']['fuentes'] == {FUENTE_RED['nombre']: FUENTE_RED['huella']}
    assert 'pit.formato.F-001' in ig['criterios'] and 'demanda' not in secciones
    sin_valor = SimpleNamespace(alternativas=[SimpleNamespace(perdidas_valor=None)], motor='abierto')
    con_valor = SimpleNamespace(alternativas=[SimpleNamespace(perdidas_valor={'total': 1.0})], motor='abierto')
    assert 'en MW' in metodologia_alternativas(sin_valor)
    assert 'valoradas' in metodologia_alternativas(con_valor)


# --- RF-114: KMZ -----------------------------------------------------------------------------------------------

def _celda(cuadro, bloque, fila, campo, valor):
    return {'id': f'{cuadro}|{bloque}|{fila}|{campo}', 'cuadro': cuadro, 'bloque': bloque, 'fila': fila,
            'campo': campo, 'valor': valor}


def test_107_rf114_instalaciones_en_kmz_con_el_crs_del_perfil(tmp_path):
    """107:RF-114 — cada SET en su UTM (convertido desde el CRS dado) y la línea entre sus dos SET; sin CRS no hay KMZ
    y se dice; una SET sin UTM es un pendiente; un CRS desconocido es un error."""
    escribir_kmz, comprobar_crs = _de('adaptadores.pit.entrega_estudio', 'escribir_kmz', 'comprobar_crs')
    celdas = [_celda('F-003', 'transformadores', 1, 'set', 'SET-A'),
              _celda('F-003', 'transformadores', 1, 'utm', '500000 8500000'),
              _celda('F-003', 'transformadores', 2, 'set', 'SET-B'),
              _celda('F-003', 'transformadores', 2, 'utm', '510000 8500000'),
              _celda('F-003', 'transformadores', 3, 'set', 'SET-C'),
              _celda('F-002', 'lineas', 1, 'nombre', 'SET-A-SET-B')]
    ruta, huecos = escribir_kmz(tmp_path, celdas, 'EPSG:32718')
    kml = zipfile.ZipFile(ruta).read('doc.kml').decode('utf-8')
    assert kml.count('<Point>') == 2 and kml.count('<LineString>') == 1
    assert '-75.0000000' in kml  # E 500000 es el meridiano central de la zona 18 (75° O)
    assert [h['campo'] for h in huecos] == ['instalaciones.kmz.SET-C']
    assert escribir_kmz(tmp_path / 'otra', celdas, None)[0] is None
    with pytest.raises(PitError, match='presentacion.crs'):
        comprobar_crs('EPSG:9999999')


# --- RF-116 y RF-117: art. 31 ------------------------------------------------------------------------------------

def test_107_rf116_una_set_con_dos_utm_queda_vacia_y_nombrada():
    """107:RF-116 — dos UTM distintos en la misma SET: ninguno se escribe y la SET es un hueco; con uno solo, la fila
    sin UTM lo toma."""
    from convertersmartgrid.adaptadores.pit.formatos_red import datos_f003
    red = _red()
    red.elementos['trafo2'][0]['utm'] = '500000 8500000'
    red.elementos['trafo3'][0]['utm'] = '500100 8500000'
    datos = datos_f003(red, FUENTE_RED)
    huecos = datos.get('_huecos') or []
    assert [h.get('set') for h in huecos] == ['SET-A'], 'el F-003 no comprueba un UTM único por SET'
    filas = [f for b in datos['bloques'].values() for f in b if isinstance(f, dict) and f.get('set') == 'SET-A']
    assert filas and all(f.get('utm') is None for f in filas)
    red = _red()
    red.elementos['trafo2'][0]['utm'] = '500000 8500000'
    filas = [f for b in datos_f003(red, FUENTE_RED)['bloques'].values() for f in b
             if isinstance(f, dict) and f.get('set') == 'SET-A']
    assert {f.get('utm') for f in filas} == {'500000 8500000'}


def test_107_rf117_tramo_sin_planilla_conforme_a_obra_es_un_hueco():
    """107:RF-117 — L2 sin planilla es un hueco del F-002; la de L1 va a los documentos de sustento."""
    red = _red()
    red.elementos['linea'][0]['planilla_conforme_obra'] = 'planilla_L1.pdf'
    resultado = _llenado_red(red=red)
    f002 = next(f for f in resultado['formatos'] if f['codigo'] == 'F-002')
    causas = [h.get('causa', '') for h in f002['huecos']]
    assert any('L2' in c and 'planilla' in c for c in causas), 'el F-002 no pide la planilla conforme a obra'
    assert not any('L1' in c and 'planilla' in c for c in causas)
    documentos = resultado['resultados']['F-002'].get('documentos_de_sustento') or []
    assert [d['documento'] for d in documentos] == ['planilla_L1.pdf']


# --- RF-118: art. 29.2 -------------------------------------------------------------------------------------------

def test_107_rf118_nivel_por_rango_decimales_y_anio_1_desde_mayo():
    """107:RF-118 — 66 kV es AT, 220 kV MAT y 200 kV ninguno; la potencia con dos decimales y la tensión con uno, con el
    redondeo en la traza; el período tarifario empieza en mayo y dura cuatro años."""
    nivel_por_rango, periodo_tarifario = _de('dominio.pit.presentacion', 'nivel_por_rango', 'periodo_tarifario')
    aplicar_decimales = _de('adaptadores.pit.libros', 'aplicar_decimales')
    assert [nivel_por_rango(kv, REG) for kv in (220, 138, 66, 30, 22.9, 1, 0.38, 200)] == [
        'MAT', 'MAT', 'AT', 'AT', 'MT', 'BT', 'BT', None]
    celdas = [{'id': 'p', 'campo': 'potencia_mw', 'valor': 1.23456, 'traza': {}},
              {'id': 't', 'campo': 'tension_kv', 'valor': 22.94, 'traza': {}},
              {'id': 'n', 'campo': 'longitud_km', 'valor': 1.23456, 'traza': {}}]
    cambios = aplicar_decimales({'celdas': celdas}, REG)
    assert [c['valor'] for c in celdas] == [1.23, 22.9, 1.23456]
    assert [c['id'] for c in cambios] == ['p', 't'] and '29.2' in celdas[0]['traza']['redondeo']
    p = periodo_tarifario(2025, REG)
    assert (p['desde'], p['hasta'], p['anios']) == ('2025-05-01', '2029-04-30', 4)


# --- RF-119 y RF-120: num. 5.7.2 y 5.7.6 --------------------------------------------------------------------------

def test_107_rf119_obras_del_plan_aprobado_existentes_o_a_demostrar_y_sctpt():
    """107:RF-119 — la obra que entra hasta abril del año de la fijación es existente; la posterior, o la no ejecutada,
    vuelve solo como parte de la alternativa de mínimo costo de una comparación; el SCTPT pide sus tres documentos."""
    clasificar, redemostradas, sctpt = _de('dominio.pit.presentacion', 'clasificar_obras_del_plan',
                                           'comprobar_redemostradas', 'sustento_sctpt')
    obras = clasificar([{'elemento': 'E1', 'poc_prevista': '2025-04'}, {'elemento': 'E2', 'poc_prevista': '2025-05'},
                        {'elemento': 'E3', 'poc_prevista': '2025-03', 'ejecutada': False}, {'elemento': 'E4'}],
                       2025, REG)
    assert [o['elemento'] for o in obras['existentes']] == ['E1']
    assert [o['elemento'] for o in obras['a_redemostrar']] == ['E2', 'E3']
    assert [h['elemento'] for h in obras['huecos']] == ['E4']
    comp = {'orden': ['B', 'A'], 'alternativas': [{'nombre': 'A', 'completa': True}, {'nombre': 'B', 'completa': True}]}
    cambios = [{'accion': 'alta', 'elemento': 'E2'}]
    assert 'mínimo costo' in redemostradas(obras['a_redemostrar'], comp, 'A', cambios)[0]['causa']
    assert redemostradas(obras['a_redemostrar'], comp, 'B', cambios) == []
    sola = {'orden': ['B'], 'alternativas': [{'nombre': 'B', 'completa': True}]}
    assert 'comparativo' in redemostradas(obras['a_redemostrar'], sola, 'B', cambios)[0]['causa']
    huecos = sctpt({'L9': 'SCTPT', 'L8': 'SST'},
                   {'c.pdf': {'sctpt': {'elemento': 'L9', 'documento': 'concesion_definitiva'}}}, REG)
    assert [(h['elemento'], h['documento']) for h in huecos] == [
        ('L9', 'descripcion_caracteristicas'), ('L9', 'plazo_puesta_en_operacion')]


def _fila(anio, accion, elemento, **otros):
    return FilaPrograma(anio=anio, accion=accion, elemento=elemento, tipo='trafo2', titular='TIT-1', area='AD-X',
                        instalacion='SET-A', **otros)


def test_107_rf120_propuesta_con_plazo_de_poc_cma_y_bajas_del_periodo():
    """107:RF-120 — cada alta con su POC (mes declarado o año dicho) y su CMA = @CI + COyM con la tasa y la vida útil
    del registro; las bajas del período (mayo 2025 a abril 2029) aparte de las de después."""
    propuesta_del_plan = _de('dominio.pit.presentacion', 'propuesta_del_plan')
    programa = Programa('AD-X', [_fila(2026, 'alta', 'E1'), _fila(2027, 'alta', 'E2'), _fila(2026, 'baja', 'E5'),
                                 _fila(2031, 'baja', 'E6')])
    comp = {'alternativas': [{'nombre': 'A', 'inversion_detalle': {
        'oficial': {'valorados': [{'elemento': 'E1', 'costo': 1000.0, 'moneda': 'USD'}]}},
        'coym_detalle': [{'elemento': 'E1', 'anio': 2026, 'coym': 20.0, 'moneda': 'USD'}]}]}
    p = propuesta_del_plan(programa, comp, 'A', REG, anio_fijacion=2025, poc={'E1': '2026-07'})
    e1, e2 = p['elementos']
    assert (e1['plazo_poc'], e1['precision_poc'], e2['plazo_poc']) == ('2026-07', 'mes', '2027')
    tasa = REG.regla('pit.tasa_actualizacion').regla.valor
    vida = REG.regla('pit.vida_util_anios').regla.valor
    anualidad = 1000.0 * tasa * (1 + tasa) ** vida / ((1 + tasa) ** vida - 1)
    assert e1['cma']['cma'] == pytest.approx(round(anualidad + 20.0, 2))
    assert e2['cma'] is None and [h['elemento'] for h in p['huecos']] == ['E2']
    assert [b['elemento'] for b in p['bajas_del_periodo']] == ['E5']
    assert [b['elemento'] for b in p['bajas_fuera_del_periodo']] == ['E6']
    with pytest.raises(PitError, match='E1'):
        propuesta_del_plan(programa, comp, 'A', REG, anio_fijacion=2025, poc={'E1': '2027-01'})


# --- RF-121 a RF-125: la modificación del Plan ---------------------------------------------------------------------

VIGENTE = Programa('AD-X', [_fila(2026, 'alta', 'E1'), _fila(2027, 'alta', 'E7')])
CAUSAL = 'cambios_significativos_demanda_proyectada'


def test_107_rf121_la_razon_es_una_causal_del_rlce_con_su_sustento():
    """107:RF-121 — texto libre, otra causal o una causal sin sustento son errores que nombran el Elemento."""
    cambios_de_la_modificacion = _de('adaptadores.pit.modificacion_plan', 'cambios_de_la_modificacion')
    nuevo = Programa('AD-X', [_fila(2027, 'alta', 'E1'), _fila(2027, 'alta', 'E7')])
    for razon in ('se adelanta', {'causal': 'inventada', 'sustento': 'x'}, {'causal': CAUSAL, 'sustento': ' '}):
        with pytest.raises(PitError, match='E1'):
            cambios_de_la_modificacion(VIGENTE, nuevo, {'razones': {'E1': razon}}, REG)
    cambios, _ = cambios_de_la_modificacion(VIGENTE, nuevo, {'razones': {'E1': {'causal': CAUSAL,
                                                                                'sustento': 'la demanda'}}}, REG)
    assert [(c['elemento'], c['causal'], c['razon']) for c in cambios] == [('E1', CAUSAL, f'{CAUSAL}: la demanda')]


def test_107_rf122_la_postergacion_de_una_obra_en_curso_no_es_modificacion():
    """107:RF-122 — E1 en curso (contrato vigente) que solo se posterga sale de los cambios, sin causal, con la vía de
    supervisión; con su oportunidad agotada lleva aviso; un hito que no es de la norma es un error."""
    cambios_de_la_modificacion = _de('adaptadores.pit.modificacion_plan', 'cambios_de_la_modificacion')
    nuevo = Programa('AD-X', [_fila(2028, 'alta', 'E1'), _fila(2027, 'alta', 'E7')])
    en_curso = {'E1': {'hito': 'contrato_ejecucion_obra_vigente'}}
    cambios, post = cambios_de_la_modificacion(VIGENTE, nuevo, {'obras_en_curso': en_curso}, REG)
    assert cambios == [] and [(p['elemento'], p['anio_vigente'], p['anio_nuevo']) for p in post] == [('E1', 2026, 2028)]
    assert post[0]['via'] and 'aviso' not in post[0]
    agotada = {'E1': {'hito': 'contrato_ejecucion_obra_vigente', 'postergaciones_previas': 1}}
    assert 'aviso' in cambios_de_la_modificacion(VIGENTE, nuevo, {'obras_en_curso': agotada}, REG)[1][0]
    with pytest.raises(PitError, match='hitos'):
        cambios_de_la_modificacion(VIGENTE, nuevo, {'obras_en_curso': {'E1': {'hito': 'licitada'}}}, REG)


def _modificacion(tmp_path, pedido, una_alternativa=False):
    cambios_de_la_modificacion, completar_modificacion = _de(
        'adaptadores.pit.modificacion_plan', 'cambios_de_la_modificacion', 'completar_modificacion')
    vigente = tmp_path / 'vigente'
    vigente.mkdir(parents=True)
    (vigente / 'cuadros.json').write_text(json.dumps([
        {'id': 'F-110|b|1|p', 'cuadro': 'F-110', 'celda': 'F-110!E13', 'valor': 10.0},
        {'id': 'F-110|b|2|p', 'cuadro': 'F-110', 'celda': 'F-110!E14', 'valor': 5.0},
        {'id': 'F-110|b|3|p', 'cuadro': 'F-110', 'celda': 'F-110!E15', 'valor': 1.0}]), encoding='utf-8')
    revisadas = [{'id': 'F-110|b|1|p', 'cuadro': 'F-110', 'celda': 'F-110!E13', 'valor': 12.5},
                 {'id': 'F-110|b|2|p', 'cuadro': 'F-110', 'celda': 'F-110!E14', 'valor': 5.0},
                 {'id': 'F-110|b|4|p', 'cuadro': 'F-110', 'celda': 'F-110!E16', 'valor': 2.0}]
    nuevo = Programa('AD-X', [_fila(2027, 'alta', 'E1'), _fila(2027, 'alta', 'E7'), _fila(2026, 'baja', 'E5'),
                              _fila(2031, 'baja', 'E6')])
    razon = {'causal': CAUSAL, 'sustento': 'la demanda crece'}
    pedido = {'razones': {'E1': razon, 'E5': razon, 'E6': razon}, **pedido}
    cambios, post = cambios_de_la_modificacion(VIGENTE, nuevo, pedido, REG)
    comp = {'orden': ['A', 'B'], 'alternativas': [{'nombre': 'A', 'completa': True, 'valor_presente': 10.0},
                                                  {'nombre': 'B', 'completa': not una_alternativa,
                                                   'valor_presente': 12.0}]}
    return completar_modificacion(vigente, revisadas, comp, nuevo, cambios, post, pedido, REG)


def test_107_rf123_resumen_ejecutivo_de_la_modificacion(tmp_path):
    """107:RF-123 — el resumen dice las celdas de demanda que cambian, la nueva alternativa con su valor presente y la
    reprogramación por tipo de cambio."""
    m = _modificacion(tmp_path, {})
    r = m['resumen_ejecutivo']
    assert r['demanda'] == {'celdas_que_cambian': 1, 'cuadros': ['F-110']}
    assert r['nueva_alternativa'] == {'nombre': 'A', 'valor_presente': 10.0}
    assert r['reprogramacion'] == {'elimina': 0, 'cambia': 1, 'agrega': 2, 'postergaciones_en_curso': 0}


def test_107_rf124_demanda_revisada_frente_a_la_del_plan_vigente(tmp_path):
    """107:RF-124 — cada celda de demanda que cambia con su diferencia, y las que solo están en uno de los dos."""
    d = _modificacion(tmp_path, {})['demanda_revisada']
    assert d['comparadas'] == 2
    assert [(c['id'], c['vigente'], c['revisada'], c['diferencia']) for c in d['cambian']] == [
        ('F-110|b|1|p', 10.0, 12.5, 2.5)]
    assert (d['solo_vigente'], d['solo_revisada']) == (['F-110|b|3|p'], ['F-110|b|4|p'])


def test_107_rf125_aspectos_minimos_no_relevantes_y_reprogramacion_del_periodo(tmp_path):
    """107:RF-125 — con una sola alternativa completa el aspecto d) falta (hueco) salvo que se sustente que no es
    relevante, y sin el año de la fijación falta la reprogramación f); con él, la reprogramación lleva el POC de cada
    alta y solo las bajas del Período Tarifario vigente."""
    sin = _modificacion(tmp_path / 'sin', {}, una_alternativa=True)
    assert sin['aspectos']['d']['estado'] == 'falta' and 'reprogramacion' not in sin
    assert {h['campo'] for h in sin['huecos']} == {'modificacion.d', 'modificacion.f'}
    con = _modificacion(tmp_path / 'con', {'anio_fijacion': 2025, 'poc': {'E1': '2027-03'},
                                           'no_relevantes': {'d': 'la modificación no cambia la alternativa'}},
                        una_alternativa=True)
    assert con['aspectos']['d'] == {'aspecto': con['aspectos']['d']['aspecto'], 'estado': 'no relevante',
                                    'sustento': 'la modificación no cambia la alternativa'}
    assert {k: v['estado'] for k, v in con['aspectos'].items()} == {
        'a': 'presente', 'b': 'presente', 'c': 'presente', 'd': 'no relevante', 'e': 'presente', 'f': 'presente'}
    assert con['huecos'] == []
    rep = con['reprogramacion']
    assert [(e['elemento'], e['plazo_poc']) for e in rep['elementos']] == [('E1', '2027-03')]
    assert [b['elemento'] for b in rep['bajas_del_periodo_vigente']] == ['E5']
    with pytest.raises(PitError, match='no_relevantes'):
        _modificacion(tmp_path / 'mal', {'no_relevantes': {'z': 'x'}})

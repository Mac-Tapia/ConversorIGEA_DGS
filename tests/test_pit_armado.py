"""Spec 107, P10c — el expediente del PIT se arma de punta a punta (107:RF-1 a RF-9, RF-13, RF-14; aclaración de
RF-5): red, diagnóstico, alternativas con sus costos vigentes, programa, cuadros, F-001 a F-003, libro F-000 y
emisión. Todo sintético: perfil y red sorteados, libro de módulos, libro «oficial» y Excel simulado con openpyxl."""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from datos_pit import perfil_a
from test_pit_formatos import NORMATIVA

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.adaptadores.pit.armado import armar_expediente, leer_alternativas
from convertersmartgrid.adaptadores.pit.expediente import TIPO_DIAGNOSTICO, TIPO_ESTUDIO, emitir
from convertersmartgrid.adaptadores.pit.plantillas import cargar_mapeo
from convertersmartgrid.dominio.registro_normativo import cargar_registro

COLUMNAS = {'codigo': 'Código Módulo', 'nombre': 'Descripción', 'unidad': 'Unidad', 'total': 'Costo Total'}


def _sha(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def _excel(orden):
    """Aplica el plan con openpyxl: inserta las filas y escribe las celdas, como el guion de Excel."""
    plan = json.loads(Path(re.search(r"-LiteralPath '([^']+)'", orden).group(1)).read_text(encoding='utf-8'))
    libro = openpyxl.load_workbook(plan['modelo'])
    for i in plan.get('insertar_filas') or ():
        libro[i['hoja']].insert_rows(i['fila'], i['filas'])
    for e in plan['escribir']:
        hoja, celda = e['celda'].rsplit('!', 1)
        libro[hoja][celda] = e['valor']
    libro.save(plan['destino'])
    return SimpleNamespace(returncode=0, stderr='')


def _caso(tmp_path, *, vigencia='2000-01-01'):
    """Espacio con el libro de la red y el de módulos, perfil con ``pit.costos``, registro real más las reglas
    económicas sintéticas, carpeta de fuentes con un libro «oficial» y su sha en el alias, y una alternativa."""
    caso = perfil_a(27)
    claves = sorted({k for e in caso['elementos'] for k in e})
    espacio = tmp_path / 'ws1'
    (espacio / 'costos').mkdir(parents=True)
    red = openpyxl.Workbook()
    hoja = red.active
    hoja.title = 'Red'
    hoja.append(claves)
    for e in caso['elementos']:
        hoja.append([', '.join(e[k]) if isinstance(e.get(k), list) else e.get(k) for k in claves])
    red.save(espacio / 'red.xlsx')
    modulos = openpyxl.Workbook()
    hoja = modulos.active
    hoja.title = 'Resumen'
    hoja.append(list(COLUMNAS.values()))
    hoja.append(['TP-S', 'Transformador sintético', 'u', 500.0])
    modulos.save(espacio / 'costos' / 'modulos.xlsx')
    perfil = copy.deepcopy(caso['perfil'])
    perfil['pit'].update(
        libro_red={'hoja': 'Red', 'columnas': {k: k for k in claves}},
        limites={'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 100},
        costos={'transmision': [{'lector': 'modulos_transmision', 'fichero': 'costos/modulos.xlsx',
                                 'sha256': _sha(espacio / 'costos' / 'modulos.xlsx'), 'vigencia_desde': vigencia,
                                 'resolucion': 'SINT-COSTOS', 'anio': 2001, 'moneda': 'XTS',
                                 'url': 'https://ejemplo.invalid', 'fecha_descarga': '2001-01-01',
                                 'columnas': COLUMNAS, 'hoja': 'Resumen'}]})
    extra = tmp_path / 'reglas'
    extra.mkdir()

    def regla(clave, valor):
        return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1'}

    # El registro real ya trae estas tres claves (la DL 25844, la RCD 217-2013 y la RCD 163-2021, desde P-REG y S1).
    # Desde RN-AMB, dos normas vigentes a la vez con la misma clave son ambiguas si la más reciente no modifica a la
    # otra: la sintética es la más reciente y las modifica, como una modificatoria publicada (RN-AMB, 107:RF-7).
    (extra / 'r.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'SINT-ECO', 'titulo': 'Reglas económicas sintéticas', 'estado_juridico': 'vigente_comprobada',
         'sha256': 'a' * 64, 'vigencia_desde': '2022-01-01',
         'modifica': ['DL 25844', 'RCD 217-2013-OS/CD', 'RCD 163-2021-OS/CD'],
         'reglas': [regla('pit.tasa_actualizacion', 0.12), regla('pit.vida_util_anios', 30),
                    regla('pit.coym_pct', 2.0)]}]}), encoding='utf-8')
    fuentes = tmp_path / 'fuentes'
    (fuentes / 'libros').mkdir(parents=True)
    oficial = openpyxl.Workbook()
    oficial.active.title = 'F-001'
    oficial.create_sheet('F-002')
    oficial.create_sheet('F-003')
    oficial.save(fuentes / 'libros' / 'informacion_general.xlsx')
    mapeo = copy.deepcopy(cargar_mapeo())
    mapeo['alias']['F-000']['plantilla_oficial'] = {
        'ruta_relativa': 'libros/informacion_general.xlsx',
        'sha256': _sha(fuentes / 'libros' / 'informacion_general.xlsx')}
    t = next(e for e in caso['elementos'] if e.get('tipo') == 'trafo2')
    anios = caso['anios'][:2]
    alternativas = {'alternativas': [{'nombre': 'refuerzo', 'cambios': [
        {'accion': 'alta', 'elemento': {**t, 'id': f'{t["id"]}-2'},
         'costo': {'codigo': 'TP-S', 'cantidad': 1, 'unidad': 'u'}, 'anio': anios[1], 'titular': t['titular'],
         'instalacion': t['set'], 'descripcion': 'Transformador en paralelo'}]}]}
    return {'caso': caso, 'espacio': espacio, 'perfil': perfil, 'registro': cargar_registro(NORMATIVA, extra),
            'fuentes': fuentes, 'mapeo': mapeo, 'anios': anios, 'alternativas': alternativas}


def _armar(x, **cambios):
    pedido = dict(area=x['caso']['area'], periodo='2025-2029', anios=x['anios'], libro_red=x['espacio'] / 'red.xlsx',
                  proyeccion=x['caso']['proyeccion'], fecha_apertura='2028-06-01', fuentes=x['fuentes'],
                  ejecutar=_excel, mapeo=x['mapeo'], alternativas=x['alternativas'], alternativa_elegida='refuerzo')
    pedido.update(cambios)
    return armar_expediente(x['espacio'], x['perfil'], x['registro'], **pedido)


def test_expediente_de_punta_a_punta_con_el_f000_dentro(tmp_path):
    """107:RF-1 a RF-9, RF-13 y RF-14 (P10c) — con alternativas y costos vigentes, el expediente sale como estudio:
    diagnóstico, comparación, programa, cuadros, resumen ejecutivo, F-001 a F-003 y el libro F-000-<área>_<periodo>
    en la carpeta, que figura en la relación del num. 5.3, con el F-000 cumplido."""
    x = _caso(tmp_path)
    r = _armar(x)
    assert r['tipo'] == TIPO_ESTUDIO
    assert {'diagnostico', 'alternativas', 'programa', 'cuadros', 'resumen_ejecutivo', 'relacion'} <= set(r['salidas'])
    nombre = f'F-000-{x["caso"]["area"]}_2025-2029.xlsx'
    assert r['libro_f000']['nombre'] == nombre and Path(r['libro_f000']['libro']).is_file()
    relacion = {f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))}
    assert nombre in relacion
    documentos = json.loads(Path(r['salidas']['relacion_documentos']).read_text(encoding='utf-8'))
    assert documentos['F-000']['cumplido'] is True
    cuadros = {c['cuadro'] for c in json.loads(Path(r['salidas']['cuadros']).read_text(encoding='utf-8'))}
    assert {'F-001', 'F-002', 'F-003'} <= cuadros


def test_107_t64_el_expediente_lleva_el_estudio_por_anios_y_su_tabla_de_obras(tmp_path):
    """107:RF-44 / 107:RF-50 (107 T64) — con ``por_anios``, el armado escribe ``estudio_por_anios.json`` (cada año con
    sus tres casos en «PIT/Año NN») y la tabla obra → año → caso y escenario en su libro Excel, los dos en la relación
    de sustento del expediente; sin ``por_anios`` no salen."""
    x = _caso(tmp_path)
    r = _armar(x, por_anios=True)
    assert {'estudio_por_anios', 'obras_por_anio'} <= set(r['salidas'])
    datos = json.loads(Path(r['salidas']['estudio_por_anios']).read_text(encoding='utf-8'))
    assert [f['anio'] for f in datos['anios']] == list(x['anios']) == [f['anio'] for f in r['por_anios']['anios']]
    assert all(set(f['casos']) == {'sin', 'cargas', 'con'} and f['carpeta'].startswith('PIT/Año ')
               for f in datos['anios'])
    libro = openpyxl.load_workbook(r['salidas']['obras_por_anio'])
    assert [c.value for c in libro['Obras por año'][1]] == ['obra', 'anio_entrada', 'caso', 'escenario', 'carpeta',
                                                             'retirada', 'definitiva']
    assert libro['Casos por año'].max_row == 1 + 3 * len(x['anios'])
    relacion = {f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))}
    assert {'estudio_por_anios.json', 'obras_por_anio.xlsx'} <= relacion
    otro = _armar(_caso(tmp_path / 'otro'))
    assert 'estudio_por_anios' not in otro['salidas'] and otro['por_anios'] is None


def test_sin_alternativas_es_de_diagnostico_y_nunca_completo(tmp_path):
    """Aclaración de 107:RF-5 (P10c; condición de 28) — sin alternativas, el expediente sale «DE DIAGNÓSTICO, no
    presentable a Osinergmin», en el resumen y en el resultado, con su pendiente; y no sale completo ni siquiera
    cuando la relación ya no tiene ningún hueco."""
    x = _caso(tmp_path)
    r = _armar(x, alternativas=None, alternativa_elegida=None)
    assert r['tipo'] == TIPO_DIAGNOSTICO == 'DE DIAGNÓSTICO, no presentable a Osinergmin'
    assert r['estado'] == 'incompleto'
    assert 'sin alternativas: no hay comparación ni programa' in {p['causa'] for p in r['pendientes']}
    resumen = json.loads(Path(r['salidas']['resumen']).read_text(encoding='utf-8'))
    assert resumen['tipo'] == TIPO_DIAGNOSTICO
    # Con todos los documentos en un volumen y con sus folios, la relación queda sin huecos: sigue sin ser completo.
    carpeta = Path(r['carpeta'])
    nombres = [f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))]
    volumenes = {'volumenes': [{'volumen': 'I', 'titulo': 'Único'}],
                 'documentos': {n: {'volumen': 'I', 'folios': 1} for n in [*nombres, 'relacion_documentos.json']}}
    celdas = json.loads((carpeta / 'cuadros.json').read_text(encoding='utf-8'))
    salidas = emitir(carpeta, x['registro'], celdas=celdas, volumenes=volumenes)
    assert json.loads(salidas['relacion_documentos'].read_text(encoding='utf-8'))['completa'] is True
    resumen = json.loads(salidas['resumen'].read_text(encoding='utf-8'))
    assert resumen['tipo'] == TIPO_DIAGNOSTICO and resumen['estado'] == 'incompleto'
    assert [p['campo'] for p in resumen['pendientes']] == ['alternativas']


@pytest.mark.parametrize('cambio, campo', [
    (lambda a: a['alternativas'][0]['cambios'][0]['costo'].update(cantidad=0),
     'alternativas[0].cambios[0].costo.cantidad'),
    (lambda a: a['alternativas'][0]['cambios'][0].pop('anio'), 'alternativas[0].cambios[0].anio'),
    (lambda a: a['alternativas'][0]['cambios'][0].update(accion='mueve'), 'alternativas[0].cambios[0].accion'),
    (lambda a: a['alternativas'][0]['cambios'][0].pop('descripcion'), 'alternativas[0].cambios[0].descripcion'),
    (lambda a: a['alternativas'].append(copy.deepcopy(a['alternativas'][0])), 'alternativas[1].nombre'),
])
def test_alternativas_mal_formadas_nombran_el_campo(tmp_path, cambio, campo):
    """Aclaración de 107:RF-5 (P10c) — el JSON de alternativas se valida campo a campo: el primero que falla es un
    error que lo nombra, con su ruta en el JSON."""
    alternativas = copy.deepcopy(_caso(tmp_path)['alternativas'])
    cambio(alternativas)
    with pytest.raises(PitError, match=re.escape(campo)):
        leer_alternativas(alternativas)


def test_sin_costos_vigentes_no_hay_comparacion_y_se_dice(tmp_path):
    """Aclaración de 107:RF-5 (P10c) — los costos van por vigencia (ficheros reemplazables por periodo): sin una
    fuente vigente en la fecha de apertura no se comparan las alternativas, el expediente sale de diagnóstico y el
    pendiente nombra el ámbito."""
    x = _caso(tmp_path, vigencia='2030-01-01')
    r = _armar(x)
    assert r['tipo'] == TIPO_DIAGNOSTICO
    assert any('pit.costos.transmision' in p and 'vigente' in p for p in r['pendientes_del_armado'])
    assert 'alternativas' not in r['salidas']


def test_costos_con_otro_sha_no_se_leen(tmp_path):
    """Aclaración de 107:RF-5 (P10c) — el fichero de costos se comprueba con el sha256 del perfil antes de leerlo:
    si no cuadra, es un error que lo dice y no se arma nada con él."""
    x = _caso(tmp_path)
    x['perfil']['pit']['costos']['transmision'][0]['sha256'] = '0' * 64
    with pytest.raises(PitError, match='sha256'):
        _armar(x)


def test_sin_carpeta_de_fuentes_no_sale_el_f000_y_se_dice(tmp_path):
    """Aclaración de 107:RF-14 (P10c) — sin carpeta de fuentes normativas no hay plantilla oficial: el libro F-000 no
    sale y el resultado dice por qué y qué variable falta; el expediente se emite igual."""
    x = _caso(tmp_path)
    r = _armar(x, fuentes=None)
    assert r['libro_f000']['libro'] is None and 'CSG_FUENTES_NORMATIVAS' in r['libro_f000']['motivo']
    assert 'resumen' in r['salidas']


def test_doctor_dice_si_falta_la_carpeta_de_fuentes_o_el_sha_no_cuadra(tmp_path):
    """107-P10c (condición de 28) — el doctor dice si falta CSG_FUENTES_NORMATIVAS y si el libro oficial de esa
    carpeta no cuadra con su sha256; con los dos bien, en verde."""
    from convertersmartgrid.presentacion.web.doctor import _fuentes_normativas
    x = _caso(tmp_path)
    sin = _fuentes_normativas({}, x['mapeo'])
    assert sin.ok is False and 'CSG_FUENTES_NORMATIVAS' in sin.detalle and sin.arreglo
    bien = _fuentes_normativas({'CSG_FUENTES_NORMATIVAS': str(x['fuentes'])}, x['mapeo'])
    assert bien.ok is True
    otro = copy.deepcopy(x['mapeo'])
    otro['alias']['F-000']['plantilla_oficial']['sha256'] = '0' * 64
    mal = _fuentes_normativas({'CSG_FUENTES_NORMATIVAS': str(x['fuentes'])}, otro)
    assert mal.ok is False and 'sha256' in mal.detalle and '0' * 64 in mal.detalle


# ------------------------------------------------------------------ enganches del armado: la escalera, las bajas, el
# dimensionamiento del planeamiento y la reserva (114:RF-78, RF-85; 107:RF-16, RF-151, RF-152, RF-154, RF-155)
def _area_del_perfil(x):
    return next(a for a in x['perfil']['pit']['areas'] if str(a['codigo']) == str(x['caso']['area']))


def test_114_rf78_107_rf151_el_armado_pasa_el_catalogo_las_bajas_y_el_plan_aprobado_al_estudio_por_anios(
        tmp_path, monkeypatch):
    """114:RF-78, RF-85, 107:RF-151 — con ``por_anios``, el armado da al estudio por años el catálogo de
    ``pit.modulos_obra`` con la tabla vigente (aunque no haya alternativas), las bajas que el área declara y el PIT
    aprobado; antes no le llegaba nada de eso y, sin alternativas, ni siquiera las tablas de costos."""
    from convertersmartgrid.adaptadores.pit import armado
    x = _caso(tmp_path)
    x['perfil']['pit']['modulos_obra'] = {'transformador': {'codigo': 'TP-S', 'unidad': 'u'}}
    bajas = [{'id': 'L-SINT', 'anio_baja': x['anios'][1], 'documento': 'DOC-SINT'}]
    (x['espacio'] / 'bajas.json').write_text(json.dumps({'bajas': bajas}), encoding='utf-8')
    _area_del_perfil(x)['bajas'] = 'bajas.json'
    vistos = {}
    original = armado.estudio_por_anios_del_expediente

    def espia(*a, **k):
        vistos.update(k, tablas=a[8])
        return original(*a, **k)

    monkeypatch.setattr(armado, 'estudio_por_anios_del_expediente', espia)
    plan = {'libro': 'F-300.xlsx', 'hoja': 'F-305 Alt1', 'sha256': 'b' * 64, 'obras': []}
    r = _armar(x, por_anios=True, alternativas=None, alternativa_elegida=None, plan_aprobado=plan)
    assert set(vistos['catalogo'].modulos) == {'transformador'} and vistos['tablas']
    assert vistos['bajas'] == bajas and vistos['plan_aprobado'] is plan
    assert r['por_anios']['vinculantes'] == []


def test_107_rf154_rf155_el_f201_y_el_f207_se_calculan_con_lo_que_declara_el_area(tmp_path):
    """107:RF-154, RF-155 — con los módulos y la demanda que el área declara en ``dimensionamiento`` de su JSON
    ``ser``, el armado calcula la capacidad óptima de la SET (F-201) y la sección óptima (F-207) con el planeamiento;
    sin ellos, cada formato nombra lo que falta."""
    x = _caso(tmp_path)
    sin = dict(fecha_apertura='2026-06-01')
    (x['espacio'] / 'ser_vacio.json').write_text(json.dumps({'sets': {}}), encoding='utf-8')
    _area_del_perfil(x)['ser'] = 'ser_vacio.json'
    r0 = _armar(x, **sin)
    assert any(p.startswith('F-201: el área no declara') for p in r0['pendientes_del_armado'])
    assert any(p.startswith('F-207: el área no declara') for p in r0['pendientes_del_armado'])
    modulos_t = [{'mva': 25.0, 'costo': 1000.0, 'coym_pct': 2.0}, {'mva': 50.0, 'costo': 1700.0, 'coym_pct': 2.0}]
    modulos_l = [{'codigo': 'LT-A', 'seccion_mm2': 120, 'r_ohm_km': 0.3, 'costo_km': 50.0, 'coym_pct': 2.0,
                  'capacidad_mw': 80.0},
                 {'codigo': 'LT-B', 'seccion_mm2': 240, 'r_ohm_km': 0.15, 'costo_km': 80.0, 'coym_pct': 2.0,
                  'capacidad_mw': 120.0}]
    dim = {'F-201': {'centrica': {'modulos': modulos_t, 'demanda_mva': {str(2027 + k): 20.0 + 2 * k for k in range(10)}}},
           'F-207': {'proyecto': 'LT-SINT', 'modulos': modulos_l, 'demanda_mw': [30.0 + k for k in range(40)],
                     'longitud_km': 12.0, 'kv': 60.0, 'precio_energia': 50.0, 'factor_carga': 0.6}}
    (x['espacio'] / 'ser.json').write_text(json.dumps({'sets': {}, 'dimensionamiento': dim}), encoding='utf-8')
    _area_del_perfil(x)['ser'] = 'ser.json'
    r = _armar(x, **sin)
    assert not [p for p in r['pendientes_del_armado'] if p.startswith(('F-201', 'F-207'))]
    celdas = json.loads(Path(r['salidas']['cuadros']).read_text(encoding='utf-8'))
    valores = {(c.get('campo'), c.get('valor')) for c in celdas if c.get('cuadro') in ('F-201', 'F-207')}
    secciones = {v for k, v in valores if k == 'seccion_optima'}
    assert secciones and secciones <= {'LT-A', 'LT-B'}
    assert {v for k, v in valores if k == 'optima_mva'} & {25.0, 50.0}


def test_107_rf16_la_reserva_del_area_sale_en_el_expediente_con_sus_tablas(tmp_path):
    """107:RF-16 — con la ENS evitada que el área declara sobre esta misma red, el armado evalúa la reserva compartida
    (``reserva.evaluar_reserva``) y deja ``reserva.json`` y las Tablas 1 a 3 en el expediente, en su relación de
    sustento; sin la declaración, lo nombra como pendiente y el expediente sale igual."""
    x = _caso(tmp_path)
    r0 = _armar(x, fecha_apertura='2026-06-01')
    assert 'reserva' not in r0['salidas']
    assert any('no se evalúa la reserva compartida' in p for p in r0['pendientes_del_armado'])
    huella = hashlib.sha256((x['espacio'] / 'red.xlsx').read_bytes()).hexdigest()
    area = str(x['caso']['area'])
    reserva = {'fuente': {'nombre': 'confiabilidad_sint.json', 'huella': 'c' * 64, 'area': area,
                          'anios': list(x['anios']), 'huella_red': huella},
               'costo_racionamiento_usd_mwh': 300.0, 'tasa': 0.12,
               'candidatos': [{'subestacion': 'S-A', 'titular': 'TIT-1', 'capacidad_mva': 25.0, 'tension_max_kv': 60.0,
                               'trifasico': True, 'transportable': True, 'inversion_usd': 1000.0,
                               'ens_evitada_mwh': [50.0] * 10},
                              {'subestacion': 'S-B', 'titular': 'TIT-1', 'capacidad_mva': 25.0, 'tension_max_kv': 60.0,
                               'trifasico': True, 'transportable': True, 'inversion_usd': 1000.0,
                               'ens_evitada_mwh': [0.1] * 10}],
               'tablas': {'tabla_1': [{'Área de Demanda': area, 'Año': x['anios'][0]}]}}
    (x['espacio'] / 'reserva_area.json').write_text(json.dumps(reserva), encoding='utf-8')
    _area_del_perfil(x)['reserva'] = 'reserva_area.json'
    r = _armar(x, fecha_apertura='2026-06-01')
    evaluacion = json.loads(Path(r['salidas']['reserva']).read_text(encoding='utf-8'))
    assert evaluacion['elegida']['subestacion'] == 'S-A' and len(evaluacion['candidatos']) == 2
    libro = openpyxl.load_workbook(r['salidas']['tablas_reserva'])
    assert libro.sheetnames == ['Tabla 1', 'Tabla 2', 'Tabla 3', 'Evaluación']
    assert libro['Tabla 1']['A2'].value == area
    relacion = {f['fichero'] for f in json.loads(Path(r['salidas']['relacion']).read_text(encoding='utf-8'))}
    assert {'reserva.json', 'tablas_reserva.xlsx'} <= relacion


def test_107_rf313_la_reserva_se_calcula_sobre_la_red_del_plan(tmp_path, monkeypatch):
    """107:RF-313, RF-314 — con los parámetros en ``entradas_pit/reserva.json``, el armado calcula la reserva con la red y la
    demanda de cada año del plan elegido y el factor de carga del área; sin estudio por años dice por qué no la calcula."""
    from convertersmartgrid.adaptadores.pit import armado
    x = _caso(tmp_path)
    doc = {'documento': 'DOC-SINT', 'pagina': '1'}
    declarado = {'parametros': {'tasa_falla_grave': {'valor': [0.01, 0.02], **doc}, 'horas_reposicion': {'valor': 3000, **doc},
                                'horas_instalacion': {'valor': 5, **doc}, 'costo_racionamiento_usd_mwh': {'valor': 700, **doc}}}
    (x['espacio'] / 'entradas_pit').mkdir(exist_ok=True)
    (x['espacio'] / 'entradas_pit' / 'reserva.json').write_text(json.dumps(declarado), encoding='utf-8')
    _area_del_perfil(x)['factor_carga'] = 0.6
    r0 = _armar(x, fecha_apertura='2026-06-01')
    assert any('sin la red del plan no se calcula la PNS' in p for p in r0['pendientes_del_armado'])
    # El horizonte del registro son diez años: el último, con la demanda del segundo.
    a0, a1, ultimo = x['anios'][0], x['anios'][1], x['anios'][0] + 9
    x['caso']['proyeccion'] = [*x['caso']['proyeccion'], *({**f, 'anio_calendario': ultimo} for f in x['caso']['proyeccion']
                                                           if int(f['anio_calendario']) == a1)]
    vistos = {}
    original = armado.calcular_reserva
    monkeypatch.setattr(armado, 'calcular_reserva', lambda d, **k: vistos.update(k, declarado=d) or original(d, **k))
    r = _armar(x, fecha_apertura='2026-06-01', por_anios=True, anios=[a0, a1, ultimo])
    assert vistos['declarado'] == declarado and set(vistos['redes']) == set(vistos['demanda']) == {a0, a1, ultimo}
    assert set(vistos['factor_carga'].values()) == {0.6}
    evaluacion = json.loads(Path(r['salidas']['reserva']).read_text(encoding='utf-8'))
    assert len(evaluacion['horizonte']) == 10 and any(any(t['pns_mw'].values()) for t in evaluacion['transformadores'])
    libro = openpyxl.load_workbook(r['salidas']['tablas_reserva'])
    assert libro['Tabla 1'].max_row > 1 and libro['Tabla 2'].max_row > 1

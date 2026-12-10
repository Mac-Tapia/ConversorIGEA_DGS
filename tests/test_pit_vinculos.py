"""Los libros de la entrega con todo su contenido y sus vínculos reales (107 T79, 107:RF-126 a RF-129).

Un formato en varias hojas (un sistema, un año, un titular) se copia en el libro (RF-126); los formatos del Estudio de
Tarifas van a sus libros oficiales (RF-127); las celdas que salen de otro formato del Gráfico 2 del art. 30.2 se
vinculan como fórmula, solo si el origen dice lo mismo (RF-128); y el CMA preliminar de la propuesta del Plan es el del
Estudio de Tarifas (RF-129). Todo sintético: ninguna distribuidora ni dato real.

Los módulos nuevos se importan dentro de cada prueba (``_de``): sin ellos la prueba falla por aserción y dice cuál
falta, en vez de romper la colección del fichero entero.
"""
from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path

import pytest

from test_pit_armado import _armar, _caso
from test_pit_formatos import NORMATIVA
from test_pit_tarifas import FECHA, _entrada

from convertersmartgrid.adaptadores.pit.cuadros import plan_de_formatos
from convertersmartgrid.adaptadores.pit.libros import libros_de_la_entrega, vinculos_entre_libros
from convertersmartgrid.dominio.pit import PitError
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


def _tarifas():
    """Lo llenado del Estudio de Tarifas del área sintética de ``test_pit_tarifas``."""
    from convertersmartgrid.adaptadores.pit.estudio_tarifas import estudiar_tarifas
    from convertersmartgrid.adaptadores.pit.llenado import llenar_formatos_de_tarifas
    ent = _entrada()
    est = estudiar_tarifas(ent, REG, FECHA)
    return llenar_formatos_de_tarifas(REG, {'fuente': {'nombre': 'estudio', 'huella': 'f' * 64}, 'estudio': est,
                                            'entrada': ent}, FECHA)


# --- RF-126: un formato en varias hojas -----------------------------------------------------------------------------

def test_107_rf126_el_formato_en_varias_hojas_copia_la_oficial_y_escribe_cada_copia(tmp_path):
    """107:RF-126 — el F-503 va una hoja por año: el plan del libro copia la hoja oficial («F-503 (2)»…), escribe en
    cada copia y el guion de Excel hace las copias antes de escribir; dos formatos que piden la misma copia son un
    error que la nombra."""
    ll = _tarifas()
    f503 = ll['resultados']['F-503']
    copias = [c['a'] for c in f503.get('hojas_a_copiar') or ()]
    assert copias == ['F-503 (2)', 'F-503 (3)', 'F-503 (4)']
    plan = plan_de_formatos([f503], modelo=tmp_path / 'm.xlsx', destino=tmp_path / 'd.xlsx')
    assert plan.get('copiar_hojas') == [{'de': 'F-503', 'a': h} for h in copias]
    assert {e['celda'].split('!')[0] for e in plan['escribir']} == {'F-503', *copias}
    guion = importlib.import_module('convertersmartgrid.adaptadores.libro_informe')._GUION_EXCEL
    assert guion.index('copiar_hojas') < guion.index('foreach ($e in $p.escribir)')
    otro = {**f503, 'codigo': 'F-505', 'celdas': [], 'hojas_a_copiar': [{'de': 'F-505', 'a': 'F-503 (2)'}]}
    with pytest.raises(PitError, match=r'F-503 \(2\)'):
        plan_de_formatos([f503, otro], modelo=tmp_path / 'm.xlsx', destino=tmp_path / 'd.xlsx')


# --- RF-127: el Estudio de Tarifas en sus libros oficiales -----------------------------------------------------------

def test_107_rf127_el_armado_con_tarifas_lleva_sus_formatos_a_los_libros(tmp_path, monkeypatch):
    """107:RF-127 — con la entrada del Estudio de Tarifas, F-301 a F-306, F-401 y F-501 a F-523 llegan llenados a los
    libros de Inversión, COyM y Tarifas (libros.json), no como plantilla; sin ella, siguen como plantilla."""
    armado = importlib.import_module('convertersmartgrid.adaptadores.pit.armado')
    ll = _tarifas()
    monkeypatch.setattr(armado, 'estudiar_tarifas', lambda t, r, f: {'huecos': [], 'peajes': {}})
    monkeypatch.setattr(armado, 'llenar_formatos_de_tarifas', lambda r, d, f: copy.deepcopy(ll))
    x = _caso(tmp_path)
    con = _armar(x, tarifas={'area': 'AD-SINT'})
    estado = {f['codigo']: f['estado'] for l in con['libros']['libros'] for f in l['formatos']}
    for codigo in ('F-301', 'F-305', 'F-306', 'F-401', 'F-503', 'F-514'):
        assert estado[codigo] == 'llenado', codigo
    (tmp_path / 'b').mkdir()
    sin = _armar(_caso(tmp_path / 'b'))
    estado = {f['codigo']: f['estado'] for l in sin['libros']['libros'] for f in l['formatos']}
    assert estado['F-305'] == 'plantilla' and estado['F-514'] == 'plantilla'


# --- RF-128: los vínculos reales del Gráfico 2 -----------------------------------------------------------------------

def test_107_rf128_las_celdas_derivadas_se_vinculan_con_su_origen_del_grafico_2():
    """107:RF-128 — sobre lo llenado: F-305 repite el F-301 (Inversión), F-513 el F-511 y el F-512 (Tarifas), el CI de
    F-514 sale del F-306 (Inversión → Tarifas) y su COyM, doce veces el de diciembre del F-401 (COyM → Tarifas); cada
    celda vinculada lo dice en su traza y vale lo que da su fórmula."""
    vinculos_del_expediente = _de('adaptadores.pit.vinculos_formatos', 'vinculos_del_expediente')
    ll = _tarifas()
    r = vinculos_del_expediente(ll, REG, FECHA)
    pares = {(v['celda'].split('!')[0], v['origen'].split('!')[0]) for v in r['vinculos']}
    assert {('F-305', 'F-301'), ('F-513', 'F-511'), ('F-513', 'F-512'), ('F-514', 'F-306'), ('F-514', 'F-401')} <= pares
    celdas = {c['celda']: c for c in ll['celdas']}
    for v in r['vinculos']:
        destino, origen = celdas[v['celda']], celdas[v['origen']]
        assert destino['valor'] == pytest.approx(origen['valor'] * v.get('factor', 1), abs=1e-6)
        assert v['origen'] in destino['traza']['vinculo'] and '30.2' in destino['traza']['vinculo']
    assert all(v.get('factor') == 12 for v in r['vinculos'] if v['origen'].startswith('F-401'))
    # Sin la demanda, el F-503 no se vincula con el F-119 y lo dice.
    assert any(s['origen']['formato'] == 'F-119' and 'no está llenado' in s['causa'] for s in r['sin_vinculo'])


def test_107_rf128_un_origen_que_dice_otra_cosa_no_se_vincula_y_se_nombra():
    """107:RF-128 — si el origen no coincide con la celda (más allá del redondeo), la fórmula cambiaría el número: no se
    vincula, la celda conserva su valor y el motivo nombra las dos celdas."""
    vinculos_del_expediente = _de('adaptadores.pit.vinculos_formatos', 'vinculos_del_expediente')
    ll = _tarifas()
    f301 = next(c for c in ll['celdas'] if c['cuadro'] == 'F-301' and c['campo'] == 'T' and c.get('clave'))
    f301['valor'] += 1.0
    r = vinculos_del_expediente(ll, REG, FECHA)
    assert not any(v['origen'] == f301['celda'] for v in r['vinculos'])
    [s] = [s for s in r['sin_vinculo'] if f301['celda'] in s['causa']]
    assert s['origen']['formato'] == 'F-301' and 'no coincide' in s['causa']


def test_107_rf128_la_formula_entre_libros_lleva_la_ruta_la_copia_y_el_factor(tmp_path):
    """107:RF-128 — una referencia a otro libro lleva la carpeta de la entrega (Excel resuelve un «[libro]» sin ruta
    contra su carpeta de trabajo); una hoja copiada es de su formato; el factor multiplica la referencia."""
    ll = {'formatos': [{'codigo': c, 'estado': 'llenado'} for c in ('F-119', 'F-401', 'F-503', 'F-514')]}
    libros = libros_de_la_entrega(REG, ll, FECHA)
    nombres = {l['libro']: Path(l['libro']).stem + '.xlsx' for l in libros if l['libro']}
    salida = vinculos_entre_libros([{'celda': 'F-503 (3)!N40', 'origen': 'F-119!E10', 'factor': 1000},
                                    {'celda': 'F-514!C12', 'origen': 'F-401!B15', 'factor': 12}],
                                   libros, nombres, REG, FECHA, carpeta=tmp_path)
    formulas = {f['celda']: f['formula'] for fs in salida.values() for f in fs}
    ruta = str(tmp_path.resolve())
    assert formulas['F-503 (3)!N40'].startswith(f"='{ruta}\\[") and formulas['F-503 (3)!N40'].endswith("F-119'!E10*1000")
    assert formulas['F-514!C12'].endswith("F-401'!B15*12")


def test_107_rf128_el_mapeo_declara_el_origen_de_una_columna(tmp_path):
    """107:RF-128 — un formato del mapeo (``config/pit_mapeo_formatos.json``) declara el origen de una columna, con los
    campos que identifican la fila de origen; la celda lo lleva y se vincula si el origen coincide."""
    plantillas = importlib.import_module('convertersmartgrid.adaptadores.pit.plantillas')
    _origen = getattr(plantillas, '_origen_de_columna', None)
    assert _origen is not None, 'plantillas no resuelve el origen declarado de una columna'
    col = {'campo': 'potencia_mw', 'origen': {'formato': 'F-120', 'campo': 'potencia_mw[1]',
                                              'fila_con': {'set': 'set', 'barra': 'barra'}}}
    o = _origen(col, {'set': 'S1', 'barra': 'B1', 'potencia_mw': 3.0})
    assert o == {'formato': 'F-120', 'campo': 'potencia_mw[1]', 'fila_con': {'set': 'S1', 'barra': 'B1'}}
    assert _origen({'campo': 'x'}, {'x': 1, '_origen': {'x': {'formato': 'F-119', 'campo': 'total_gwh'}}}) == {
        'formato': 'F-119', 'campo': 'total_gwh'}
    vinculos_del_expediente = _de('adaptadores.pit.vinculos_formatos', 'vinculos_del_expediente')
    celdas = [
        {'id': 'F-120!devanados:1:set', 'cuadro': 'F-120', 'bloque': 'devanados', 'fila': 1, 'campo': 'set',
         'celda': 'F-120!B13', 'valor': 'S1', 'traza': {}},
        {'id': 'F-120!devanados:1:barra', 'cuadro': 'F-120', 'bloque': 'devanados', 'fila': 1, 'campo': 'barra',
         'celda': 'F-120!C13', 'valor': 'B1', 'traza': {}},
        {'id': 'F-120!devanados:1:potencia_mw[1]', 'cuadro': 'F-120', 'bloque': 'devanados', 'fila': 1,
         'campo': 'potencia_mw', 'celda': 'F-120!F13', 'valor': 3.0, 'traza': {}},
        {'id': 'F-201!x:1:mw', 'cuadro': 'F-201', 'bloque': 'x', 'fila': 1, 'campo': 'mw', 'celda': 'F-201!D9',
         'valor': 3.0, 'traza': {}, 'origen': o}]
    ll = {'formatos': [{'codigo': c, 'estado': 'llenado', 'huecos': []} for c in ('F-120', 'F-201')], 'celdas': celdas}
    r = vinculos_del_expediente(ll, REG, FECHA)
    assert r['vinculos'] == [{'celda': 'F-201!D9', 'origen': 'F-120!F13'}]


def test_107_rf128_el_armado_pasa_los_vinculos_a_los_libros_y_nombra_los_que_no(tmp_path, monkeypatch):
    """107:RF-128 — el armado resuelve los vínculos de lo llenado y los pasa a los libros (libros.json los trae por
    libro como fórmula); los que no se pueden vincular van a los pendientes del armado con su causa."""
    armado = importlib.import_module('convertersmartgrid.adaptadores.pit.armado')
    ll = _tarifas()
    monkeypatch.setattr(armado, 'estudiar_tarifas', lambda t, r, f: {'huecos': [], 'peajes': {}})
    monkeypatch.setattr(armado, 'llenar_formatos_de_tarifas', lambda r, d, f: copy.deepcopy(ll))
    r = _armar(_caso(tmp_path), tarifas={'area': 'AD-SINT'})
    formulas = [v for l in r['libros']['libros'] for v in l.get('vinculos') or ()]
    assert any(v['celda'].startswith('F-305!') and "F-301'!" in v['formula'] for v in formulas)
    assert any(v['celda'].startswith('F-514!') and "F-306'!" in v['formula'] and '[' in v['formula'] for v in formulas)
    assert any('sin vínculo' in p for p in r['pendientes_del_armado'])


# --- RF-129: el CMA de la propuesta es el del Estudio de Tarifas -----------------------------------------------------

def test_107_rf129_el_cma_de_la_propuesta_es_el_de_tarifas(monkeypatch):
    """107:RF-129 — la propuesta del Plan calcula el CMA con ``tarifas.cma`` (art. 24.2), sin otra fórmula: si el cálculo
    de tarifas cambia, la propuesta cambia con él."""
    from test_pit_presentacion import _fila
    from convertersmartgrid.dominio.pit.programa import Programa
    presentacion = importlib.import_module('convertersmartgrid.dominio.pit.presentacion')
    assert not hasattr(presentacion, '_frc'), 'la propuesta conserva su propio factor de recuperación'
    llamadas = []

    def cma(ci, coym, tasa, vida, tipo_sistema=None):
        llamadas.append((ci, coym, tasa, vida))
        return {'anualidad': 7.0, 'cma': 7.0 + (coym or 0.0)}
    monkeypatch.setattr(presentacion, 'cma_tarifas', cma, raising=False)
    programa = Programa('AD-X', [_fila(2026, 'alta', 'E1')])
    comp = {'alternativas': [{'nombre': 'A', 'inversion_detalle': {
        'oficial': {'valorados': [{'elemento': 'E1', 'costo': 1000.0, 'moneda': 'USD'}]}},
        'coym_detalle': [{'elemento': 'E1', 'anio': 2026, 'coym': 20.0, 'moneda': 'USD'}]}]}
    p = presentacion.propuesta_del_plan(programa, comp, 'A', REG, anio_fijacion=2025, poc={'E1': '2026-07'})
    tasa = REG.regla('pit.tasa_actualizacion').regla.valor
    vida = REG.regla('pit.vida_util_anios').regla.valor
    assert llamadas == [(1000.0, 20.0, tasa, vida)]
    assert (p['elementos'][0]['cma']['anualidad_ci'], p['elementos'][0]['cma']['cma']) == (7.0, 27.0)
    assert json.dumps(p['elementos'][0]['cma']['calculo']).count('tarifas.cma') == 1

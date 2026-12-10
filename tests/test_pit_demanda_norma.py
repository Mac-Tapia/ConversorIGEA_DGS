"""Lo que faltaba de la demanda en la Norma Tarifas (107:RF-84 a 107:RF-89; num. 6.2.7, 6.2.8, 7.x, 8.1.2.b a
8.1.2.f, 8.1.3 a 8.1.5, 9.1.x y formatos F-102, F-108, F-113/114/116, F-120 a F-124).

Cada valor sale de una regla citada del registro normativo del repositorio; los datos son sintéticos.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'


def _modulo(nombre):
    """El módulo nuevo; sin él la prueba falla por su aserción, no por un error de importación (copia en rojo)."""
    assert importlib.util.find_spec(f'convertersmartgrid.adaptadores.pit.{nombre}') is not None, f'falta {nombre}'
    return importlib.import_module(f'convertersmartgrid.adaptadores.pit.{nombre}')


@pytest.fixture(scope='module')
def registro():
    return cargar_registro(NORMATIVA)


# ------------------------------------------------------------------------------------------------------- RF-84
def test_107_rf84_factor_literal_uno_mas_p_por_nivel(registro):
    """107:RF-84 (num. 8.1.3) — Potencia = Ventas·(1+%p)/(t·FC)·FCP: %p de MT es el PEMT; el de BT, la parte perdida de
    la cadena MT, SED y BT; AT y MAT sin pérdidas. La regla se cita del registro."""
    dn = _modulo('demanda_norma')
    r = dn.perdidas_literales(registro, {'PEMT': 2.0, 'PESED': 1.0, 'PEBT': 3.0})
    assert r['mt']['factor'] == pytest.approx(1.02)
    assert r['bt']['p'] == pytest.approx(1 - 0.98 * 0.99 * 0.97)
    assert r['bt']['factor'] == pytest.approx(1 + 1 - 0.98 * 0.99 * 0.97)
    assert r['at']['factor'] == 1.0 and r['mat']['factor'] == 1.0
    assert r['traza']['regla'] == 'pit.demanda.perdidas_literal' and r['traza']['pagina']
    with pytest.raises(PitError, match='PESED'):
        dn.perdidas_literales(registro, {'PEMT': 2.0, 'PEBT': 3.0})


# ------------------------------------------------------------------------------------------------------- RF-85
def test_107_rf85_codigo_de_barra_del_f102_con_el_modelo_de_osinergmin(registro):
    """107:RF-85 — el código de cada barra del F-102 es el del modelo de Osinergmin que carga el operador; uno
    declarado distinto o con otra estructura es un error; sin modelo, hueco con su motivo."""
    dn = _modulo('demanda_norma')
    modelo = {'SET-A 60': 'ABC060', 'SET-B 22.9': 'XYZ023'}
    filas = [{'barra': 'SET-A 60'}, {'barra': 'SET-B 22.9', 'codigo_barra': 'XYZ999'},
             {'barra': 'SET-C 10', 'codigo_barra': 'set-c'}]
    r = dn.validar_codigos_barra(registro, filas, modelo)
    assert r['filas'][0]['codigo_barra'] == 'ABC060' and r['estructuras'] == ['AAA999']
    assert any('XYZ999' in e for e in r['errores']) and any('set-c' in e for e in r['errores'])
    assert r['traza']['regla'] == 'pit.barras.codigo_f102'
    sin = dn.validar_codigos_barra(registro, filas, None)
    assert all(f['codigo_barra'] is None and 'modelo' in f['motivo'] for f in sin['filas'])


def test_107_rf85_ajuste_final_del_f108(registro):
    """107:RF-85 — el F-108 sigue el pie del cuadro: econométrico hasta el último año del periodo tarifario y, desde
    allí, la tasa de la recta hasta el tendencial del último año."""
    dn = _modulo('demanda_norma')
    econ = [100.0, 104.0, 108.0, 112.0, 116.0, 120.0]
    tend = [100.0 + 3 * i for i in range(11)]
    r = dn.ajuste_final_f108(registro, econ, tend)
    k = r['k']
    assert k == 4 and r['serie'][:5] == econ[:5]
    # Las tasas de la recta (120 en el año 5, 130 en el 10; 118 en el 4) se encadenan desde el 116 del año 4.
    assert r['serie'][-1] == pytest.approx(116.0 * 130.0 / 118.0)
    assert r['serie'][5] == pytest.approx(116.0 * 120.0 / 118.0)
    assert dn.comprobar_ajuste_final(registro, r['serie'], econ, tend) == []
    malo = list(r['serie'])
    malo[7] += 1
    assert dn.comprobar_ajuste_final(registro, malo, econ, tend)[0].startswith('año 7')


def test_107_rf85_sustento_de_f113_f114_f116_y_demandas_incorporadas(registro, tmp_path):
    """107:RF-85 — los documentos que sustentan F-113, F-114 y F-116 se toman del perfil con su huella y el que falta
    se nombra; una demanda incorporada (num. 6.2.8) necesita el documento de su magnitud y su cronograma al año 30."""
    dn = _modulo('demanda_norma')
    (tmp_path / 'carta.pdf').write_bytes(b'carta')
    (tmp_path / 'encuesta.pdf').write_bytes(b'encuesta')
    area = {'sustento_usuarios': {'suministradores': [{'usuario': 'U1', 'documento': 'carta.pdf'}],
                                  'encuestas': [{'usuario': 'U2', 'documento': 'encuesta.pdf'}]}}
    s = dn.sustento_de_usuarios(tmp_path, area)
    assert [d['nombre'] for d in s['formatos']['F-113']] == ['carta.pdf']
    assert s['formatos']['F-116'][0]['huella'] == hashlib.sha256(b'encuesta').hexdigest()
    assert s['huecos'] == []
    assert any('F-113' in h for h in dn.sustento_de_usuarios(tmp_path, {})['huecos'])
    inc = dn.demandas_incorporadas(registro, [
        {'nombre': 'I1', 'documento': 'carta.pdf', 'cronograma': {str(a): 1.0 for a in range(31)}},
        {'nombre': 'I2', 'documento': 'carta.pdf', 'cronograma': {'0': 1.0, '5': 2.0}},
        {'nombre': 'I3', 'cronograma': {str(a): 1.0 for a in range(31)}}], tmp_path)
    assert [v['nombre'] for v in inc['validas']] == ['I1']
    assert any(h.startswith('I2') and 'cronograma' in h for h in inc['huecos'])
    assert any(h.startswith('I3') for h in inc['huecos'])


def test_107_rf85_rf83_el_expediente_valida_las_demandas_nuevas_e_incorporadas(registro, tmp_path):
    """107:RF-85, 107:RF-83 — el armado de la demanda lleva las demandas nuevas y las incorporadas del área a su
    sustento y nombra en los pendientes la que no tiene documento."""
    de = _modulo('demanda_expediente')
    (tmp_path / 'doc.pdf').write_bytes(b'doc')
    (tmp_path / 'inc.json').write_text(json.dumps([
        {'nombre': 'I1', 'documento': 'doc.pdf', 'cronograma': {str(a): 1.0 for a in range(31)}},
        {'nombre': 'I2', 'cronograma': {str(a): 1.0 for a in range(31)}}]), encoding='utf-8')
    (tmp_path / 'nuevas.json').write_text(json.dumps([
        {'nombre': 'N1', 'sistema': 'S', 'potencia_mw': {'0': 1.0, '4': 2.0}, 'sustento': {}}]), encoding='utf-8')
    perfil = {'pit': {'areas': [{'codigo': 'A1', 'demanda': {'incorporadas': 'inc.json',
                                                             'demandas_nuevas': 'nuevas.json'}}]}}
    carpeta = tmp_path / 'exp'
    carpeta.mkdir()
    reconocidas = [{'nombre': 'R1', 'sistema': 'S', 'potencia_mw': {2027: 3.0}, 'sustento': 'precios_en_barra'}]
    salida = de.fuentes_de_demanda(tmp_path, perfil, registro, SimpleNamespace(codigo='A1'), None, carpeta,
                                   anio_0=2025, reconocidas=reconocidas)
    assert any('I2' in p for p in salida['pendientes']) and any('N1' in p for p in salida['pendientes'])
    guardado = json.loads((carpeta / de.SUSTENTO_DEMANDA).read_text(encoding='utf-8'))
    assert [v['nombre'] for v in guardado['demandas_incorporadas']['validas']] == ['I1']
    assert [a['nombre'] for a in guardado['demandas_nuevas']['aceptadas']] == ['R1']


# ------------------------------------------------------------------------------------------------------- RF-86
def test_107_rf86_totales_por_nivel_y_area_15(registro):
    """107:RF-86 — TOTAL MAT, AT, MT y TOTAL por año con los niveles de tensión del registro (num. 8.1.2.f); una
    barra sin nivel deja los totales vacíos con su motivo; el Área 15 suma las áreas y sus demandas MAT (num. 8.1.5)."""
    dn = _modulo('demanda_norma')
    filas = [{'set': 'S1', 'barra': 'B1', 'tension_kv': 220, 'potencia_mw': [10.0, 11.0]},
             {'set': 'S1', 'barra': 'B2', 'tension_kv': 60, 'potencia_mw': [5.0, 6.0]},
             {'set': 'S2', 'barra': 'B3', 'tension_kv': 22.9, 'potencia_mw': [2.0, 2.5]},
             {'set': 'S2', 'barra': 'B4', 'tension_kv': 10, 'potencia_mw': [1.0, 1.0]}]
    t = dn.totales_por_nivel(registro, filas)
    assert t['MAT'] == [10.0, 11.0] and t['AT'] == [5.0, 6.0] and t['MT'] == [3.0, 3.5]
    assert t['TOTAL'] == [18.0, 20.5] and t['motivos'] == []
    raro = dn.totales_por_nivel(registro, filas + [{'set': 'S3', 'barra': 'B5', 'tension_kv': 4.16,
                                                    'potencia_mw': [1.0, 1.0]}])
    assert raro['TOTAL'] == [None, None] and 'B5' in raro['motivos'][0]
    a15 = dn.agregar_area_15(registro, {'A1': t, 'A2': {'MAT': [1.0, 1.0], 'AT': [0.0, 0.0], 'MT': [0.0, 0.0]}},
                             [{'area': 'A1', 'nombre': 'Minera', 'potencia_mw': [4.0, 4.0]}])
    assert a15['area'] == '15' and a15['MAT'] == [15.0, 16.0] and a15['TOTAL'] == [23.0, 25.5]
    with pytest.raises(PitError):
        dn.agregar_area_15(registro, {})


# ------------------------------------------------------------------------------------------------------- RF-87
def test_107_rf87_densidad_de_cada_anio_igual_al_f120_con_radios(registro):
    """107:RF-87 (num. 8.1.4) — cuadrícula de 1 km² de la regla, cada año del horizonte, con la suma igual al F-120
    de ese año y el radio de influencia de cada SET; un año sin F-120 se avisa."""
    dn = _modulo('demanda_norma')
    assert dn.lado_de_cuadricula_m(registro) == 1000
    seds = [{'este': 500.0, 'norte': 500.0, 'kw': 1000.0, 'sistema': 'S'},
            {'este': 3500.0, 'norte': 500.0, 'kw': 3000.0, 'sistema': 'S'}]
    f120 = {a: 2.0 + a for a in range(30)}
    r = dn.densidades_del_horizonte(registro, seds, {'S': [1.0] * 31}, f120,
                                    [{'nombre': 'SET-1', 'este': 0.0, 'norte': 0.0},
                                     {'nombre': 'SET-2', 'este': 4000.0, 'norte': 0.0, 'nueva': True}])
    assert sorted(r['anios']) == list(range(31))
    for a in range(30):
        assert r['anios'][a]['suma_mw'] == pytest.approx(f120[a])
    s = r['anios'][0]['sets']
    assert s['SET-1']['cuadriculas'] == 1 and s['SET-2']['cuadriculas'] == 1 and s['SET-2']['nueva'] is True
    assert s['SET-1']['radio_km'] == pytest.approx((500 ** 2 * 2) ** 0.5 / 1000)
    assert any(a.startswith('año 30') for a in r['avisos'])


# ------------------------------------------------------------------------------------------------------- RF-88
def test_107_rf88_generacion_declarada_con_sustento_y_capacidad_requerida(registro, tmp_path):
    """107:RF-88 — solo la generación con su sustento de la regla y su documento; la capacidad requerida por año en
    el horizonte de 4 años (num. 7.1.1 y 9.1.2); la asignación compartida se dimensiona con la mayor (7.2 y 11.8)."""
    dn = _modulo('demanda_norma')
    assert dn.horizonte_generacion(registro, 2027) == [2027, 2028, 2029, 2030]
    (tmp_path / 'coes.pdf').write_bytes(b'coes')
    base = {'titular': 'T', 'sistema': 'S', 'central': 'C1', 'capacidad_mw': 20.0, 'desde': 2028}
    decl = dn.capacidades_declaradas(registro, [
        {**base, 'grupo': 'G1', 'sustento': {'tipo': 'conexion_coes', 'documento': 'coes.pdf'}},
        {**base, 'grupo': 'G2', 'sustento': {'tipo': 'rumor', 'documento': 'coes.pdf'}},
        {**base, 'grupo': 'G3', 'desde': 2040, 'sustento': {'tipo': 'conexion_coes', 'documento': 'coes.pdf'}}],
        2027, tmp_path)
    assert [g['grupo'] for g in decl['validas']] == ['G1'] and len(decl['huecos']) == 2
    req = dn.capacidad_requerida(decl['validas'], decl['anios'])
    assert req[2027] == {} and req[2028]['S']['total_mw'] == 20.0
    dim = dn.dimensionar_asignacion(registro, [{'id': 'L1', 'asignacion': 'compartida', 'sistema': 'S',
                                                'capacidad_mw': 15.0}], {'L1': {2028: 10.0, 2029: 30.0}}, req)
    assert dim[0]['anios'][2028]['requerida_mw'] == 20.0 and dim[0]['anios'][2029]['requerida_mw'] == 30.0
    assert dim[0]['insuficiente_en'] == [2028, 2029, 2030]
    f124 = dn.datos_f124_declarados(decl['validas'], {'nombre': 'g.json', 'huella': 'h'}, area='A1',
                                    tipo_sistema='Interconectado')
    assert f124['bloques']['grupos'][0]['anio'] == 2028 and 'conexion_coes' in f124['bloques']['grupos'][0]['sustento']
    assert f124['seccion_sustento'][0]['documento']['nombre'] == 'coes.pdf'


# ------------------------------------------------------------------------------------------------------- RF-89
def test_107_rf89_obra_fuera_de_concesion_sin_documento_no_es_admisible(registro, tmp_path):
    """107:RF-89 (num. 6.2.7) — una obra fuera del polígono de concesión necesita el documento de la entidad; sin él
    no es admisible; sin polígono, el alcance no se comprueba."""
    dn = _modulo('demanda_norma')
    (tmp_path / 'minem.pdf').write_bytes(b'minem')
    poligono = [(0, 0), (10, 0), (10, 10), (0, 10)]
    cambios = [{'accion': 'alta', 'elemento': {'id': 'D1', 'este': 5, 'norte': 5}},
               {'accion': 'alta', 'elemento': {'id': 'F1', 'coordenadas': [(5, 5), (20, 5)]}},
               {'accion': 'alta', 'elemento': {'id': 'F2', 'este': 30, 'norte': 30},
                'sustento_frontera': {'entidad': 'MINEM', 'documento': 'minem.pdf'}},
               {'accion': 'alta', 'elemento': {'id': 'X1'}}]
    r = dn.obras_fuera_de_concesion(registro, cambios, poligono, tmp_path)
    assert r['admisibles'] == ['D1', 'F2', 'X1'] and [o['id'] for o in r['no_admisibles']] == ['F1']
    assert r['sin_coordenadas'] == ['X1'] and r['sustento'][0]['entidad'] == 'MINEM'
    sin = dn.obras_fuera_de_concesion(registro, cambios, None, tmp_path)
    assert 'no se comprueba' in sin['hueco']

"""El planeamiento del PIT con los criterios de la Norma Tarifas (107:RF-150 a 107:RF-157; num. 3.8, 3.14, 3.26,
5.9.3.a, 5.9.4, 10.1 a 10.4, 11.2 a 11.7, 12.1.2 a 12.1.8 y 12.2.1, 12.3.2 a 12.3.5).

Antes la escalera y la comparación de alternativas no aplicaban estos numerales. Cada valor sale de la regla citada
del registro normativo del repositorio; los datos son sintéticos.
"""
from __future__ import annotations

import importlib
import importlib.util
import math
from pathlib import Path

import pytest

from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'


def _pl():
    """El módulo nuevo; sin él la prueba falla por su aserción, no por un error de importación (copia en rojo)."""
    assert importlib.util.find_spec('convertersmartgrid.adaptadores.pit.planeamiento') is not None, 'falta planeamiento'
    return importlib.import_module('convertersmartgrid.adaptadores.pit.planeamiento')


@pytest.fixture(scope='module')
def registro():
    return cargar_registro(NORMATIVA)


def _valor(registro, clave):
    return registro.regla(clave, None).regla.valor


# ------------------------------------------------------------------------------------------------------ RF-150
def test_107_rf150_anios_del_estudio_y_programa_desde_el_objetivo(registro):
    """107:RF-150 (num. 5.9.4 y 3.14) — el año 30 como objetivo, los años de programación del registro y los que
    resulten necesarios; la obra de la generación solo dentro de su horizonte de 4 años."""
    pl = _pl()
    a = pl.anios_del_estudio(registro, [6, 3, 40])
    assert a['objetivo'] == 30 and a['adicionales'] == [6]
    assert a['anios'] == sorted({*_valor(registro, 'pit.anios_programacion_demanda'), 6})
    p = pl.programar_desde_objetivo(registro, [{'id': 'L1', 'anio_requerido': 8},
                                               {'id': 'G1', 'anio_requerido': 3, 'asignacion': 'generacion'},
                                               {'id': 'G2', 'anio_requerido': 6, 'asignacion': 'generacion'},
                                               {'id': 'L2', 'anio_requerido': 31}], 2027)
    assert p['programa'] == {3: ['G1'], 8: ['L1']} and p['generacion'] == ['G1']
    assert [f['id'] for f in p['fuera']] == ['G2', 'L2'] and p['anios_generacion'] == [2027, 2028, 2029, 2030]


def test_107_rf150_red_inicial_y_estudio_del_sea(registro):
    """107:RF-150 (num. 3.26, 10.4 y 11.4) — la red inicial es la real o el SEA; el SEA de un tramo SCTLN elige la
    opción de menor costo sin la restricción de la tensión real y el Plan, a la tensión real."""
    pl = _pl()
    red, info = pl.red_inicial(registro, 'real')
    assert red == 'real' and info['origen'] == 'real'
    with pytest.raises(PitError, match='SEA'):
        pl.red_inicial(registro, 'real', desde_sea=True)
    opciones = {'T1': [{'kv': 60, 'costo_total': 100.0, 'capacidad_mw': 30}, {'kv': 138, 'costo_total': 90.0,
                                                                              'capacidad_mw': 80},
                       {'kv': 220, 'costo_total': 50.0, 'capacidad_mw': 5}]}
    r = pl.estudio_sea(registro, [{'id': 'T1', 'kv_real': 60, 'demanda_mw': 20}], opciones,
                       {'interesado': 'X', 'tipo': 'SCTLN', 'requerimiento': 'Oficio 1'})
    assert r['tramos'][0]['sea']['kv'] == 138 and r['tramos'][0]['plan']['kv'] == 60
    assert r['configuracion_conectados'] == 'SER'
    with pytest.raises(PitError, match='SCTLN'):
        pl.estudio_sea(registro, [], {}, {'interesado': 'X', 'tipo': 'SCTLN'})


# ------------------------------------------------------------------------------------------------------ RF-151
def test_107_rf151_periodo_plan_de_transmision_y_bajas(registro):
    """107:RF-151 (num. 10.2, 10.3, 11.2 y 11.7) — las obras de los 4 años del periodo; las del Plan de Transmisión
    del área como vinculantes con su huella; las bajas con su documento salen de su año en adelante."""
    pl = _pl()
    p = pl.plan_del_periodo(registro, [{'id': 'A', 'anio': 2026}, {'id': 'B', 'anio': 2027},
                                       {'id': 'C', 'anio': 2030}, {'id': 'D', 'anio': 2031}], 2027)
    assert [f['id'] for f in p['plan']] == ['B', 'C'] and [f['id'] for f in p['posteriores']] == ['D']
    assert p['periodo'] == [2027, 2030]
    sin = pl.obras_del_plan_de_transmision(registro, None, 'A1')
    assert sin['cambios'] == [] and 'no cargó' in sin['hueco']
    plan = {'documento': {'nombre': 'pt.pdf', 'sha256': 'a' * 64}, 'instalaciones': [
        {'id': 'LT-1', 'tipo': 'transmision', 'anio': 2028, 'areas': ['A1']},
        {'id': 'LT-2', 'tipo': 'transmision', 'anio': 2028, 'areas': ['A2']}]}
    c = pl.obras_del_plan_de_transmision(registro, plan, 'A1')['cambios']
    assert [x['elemento']['id'] for x in c] == ['LT-1'] and c[0]['vinculante'] is True
    b = pl.aplicar_bajas(registro, [{'id': 'X'}, {'id': 'Y'}], [{'id': 'X', 'anio_baja': 3, 'documento': 'd'}], 3)
    assert b['dados_de_baja'] == ['X'] and [e['id'] for e in b['elementos']] == ['Y']
    with pytest.raises(PitError, match='Altas y Bajas'):
        pl.aplicar_bajas(registro, [], [{'id': 'X', 'anio_baja': 1}], 1)


# ------------------------------------------------------------------------------------------------------ RF-152
def test_107_rf152_tramos_modulo_minimo_y_set_fijas(registro):
    """107:RF-152 (num. 3.8, 11.6 y 12.1.3) — un tramo entre SET o derivaciones con un solo Módulo Estándar; un
    componente menor que un módulo no entra (salvo la doble terna justificada); una SET existente no se mueve."""
    pl = _pl()
    t = pl.tramos_de_linea(registro, [{'id': 'L1', 'secciones': [
        {'desde': 'S1', 'hasta': 'P1', 'modulo': 'M60'}, {'desde': 'P1', 'hasta': 'D1', 'modulo': 'M60'},
        {'desde': 'D1', 'hasta': 'S2', 'modulo': 'M60'}]},
        {'id': 'L2', 'secciones': [{'desde': 'S1', 'hasta': 'P2', 'modulo': 'M60'},
                                   {'desde': 'P2', 'hasta': 'S2', 'modulo': 'M138'}]}], ['S1', 'S2'], ['D1'])
    assert [(x['linea'], x['desde'], x['hasta']) for x in t['tramos']][:2] == [('L1', 'S1', 'D1'), ('L1', 'D1', 'S2')]
    assert any('L2' in e and 'un solo Módulo' in e for e in t['errores'])
    m = pl.validar_modulo_minimo(registro, [
        {'accion': 'alta', 'elemento': {'id': 'A'}, 'codigo_modulo': 'M60'},
        {'accion': 'alta', 'elemento': {'id': 'B'}, 'codigo_modulo': 'PARCIAL'},
        {'accion': 'alta', 'elemento': {'id': 'C'}, 'codigo_modulo': 'M60', 'doble_terna_un_circuito': True,
         'justificacion': 'etapa 1'},
        {'accion': 'alta', 'elemento': {'id': 'D'}, 'codigo_modulo': 'M60', 'doble_terna_un_circuito': True}],
        ['M60'])
    assert [x['id'] for x in m['admitidos']] == ['A', 'C'] and [x['id'] for x in m['rechazados']] == ['B', 'D']
    e = pl.sin_reubicar_set(registro, {'S1': (0.0, 0.0)}, [
        {'accion': 'alta', 'elemento': {'id': 'S1', 'tipo': 'set', 'este': 500.0, 'norte': 0.0}},
        {'accion': 'reubicar', 'elemento': {'id': 'S1'}}, {'accion': 'alta', 'elemento': {'id': 'S9', 'tipo': 'set',
                                                                                          'este': 1.0, 'norte': 1.0}}])
    assert len(e) == 2 and all(x.startswith('S1') for x in e)


# ------------------------------------------------------------------------------------------------------ RF-153
def test_107_rf153_topologia_barras_y_orden_de_normas(registro):
    """107:RF-153 (num. 12.1.2, 12.1.4, 12.1.7 y 12.1.8.g) — la red del Año Representativo; barra simple salvo otra
    configuración sustentada con su sobrecosto; entre normas, la primera del orden del registro, y el gobierno solo si
    no contradice al CNE ni a la NTP."""
    pl = _pl()
    assert pl.topologia_del_anio_representativo(registro, '2025-11-30', 2025)['cumple'] is True
    assert 'Año Representativo' in pl.topologia_del_anio_representativo(registro, '2026-01-02', 2025)['aviso']
    c = pl.configuracion_de_barras(registro, [
        {'set': 'S1', 'configuracion': {'AT': 'doble'}},
        {'set': 'S2', 'configuracion': {'AT': 'doble', 'MT': 'simple'}, 'sustento': 'estudio de confiabilidad'}],
        {'AT:doble': 150.0, 'AT:simple': 100.0})
    assert c['no_admisibles'][0]['set'] == 'S1'
    s2 = [f for f in c['filas'] if f['set'] == 'S2' and f['nivel'] == 'AT'][0]
    assert s2['configuracion'] == 'doble' and s2['sobrecosto'] == 50.0
    r = pl.resolver_criterio(registro, [{'norma': 'IEC', 'valor': 1}, {'norma': 'NTP', 'valor': 2},
                                        {'norma': 'GOBIERNO', 'valor': 3}])
    assert r['elegido']['norma'] == 'NTP'
    with pytest.raises(PitError, match='12.1.7'):
        pl.resolver_criterio(registro, [{'norma': 'OTRA', 'valor': 1}])


# ------------------------------------------------------------------------------------------------------ RF-154
def test_107_rf154_convergencia_y_seccion_optima(registro):
    """107:RF-154 (num. 10.1 y 12.1.8.b) — la iteración termina cuando la elegida no cambia; la sección óptima es la
    de menor valor presente de inversión, OyM y pérdidas a 30 años entre las que llevan la máxima demanda."""
    pl = _pl()
    costos = {'a': 10, 'b': 8, 'c': 9, 'd': 7}
    r = pl.converger(['a', 'b'], lambda c: {'costo': costos[c], 'cumple': c != 'd'},
                     lambda c: {'b': ['c', 'd']}.get(c, []))
    assert r['elegida'] == 'b' and r['iteraciones'] == 2
    modulos = [{'codigo': 'C120', 'seccion_mm2': 120, 'r_ohm_km': 0.25, 'costo_km': 50000.0, 'coym_pct': 2.0,
                'capacidad_mw': 60.0},
               {'codigo': 'C240', 'seccion_mm2': 240, 'r_ohm_km': 0.12, 'costo_km': 70000.0, 'coym_pct': 2.0,
                'capacidad_mw': 80.0},
               {'codigo': 'C70', 'seccion_mm2': 70, 'r_ohm_km': 0.45, 'costo_km': 30000.0, 'coym_pct': 2.0,
                'capacidad_mw': 10.0}]
    dem = [20.0 + i for i in range(30)]
    s = pl.seccion_optima(registro, modulos, dem, 10.0, 60.0, 50.0, 0.6)
    filas = {f['codigo']: f for f in s['filas']}
    assert filas['C70']['admisible'] is False
    tasa = float(_valor(registro, 'pit.tasa_actualizacion'))
    assert filas['C120']['oym'] == pytest.approx(sum(500000 * 0.02 / (1 + tasa) ** (t - 1) for t in range(2, 31)))
    assert s['optima'] == min((f for f in s['filas'] if f['admisible']), key=lambda f: f['total'])['codigo']
    with pytest.raises(PitError, match='F-207'):
        pl.seccion_optima(registro, modulos, dem[:5], 10.0, 60.0, 50.0, 0.6)


# ------------------------------------------------------------------------------------------------------ RF-155
def test_107_rf155_cargabilidad_no_coincidente_y_capacidad_optima(registro):
    """107:RF-155 (num. 11.5 y 12.1.8.e) — la no coincidente de la SET, a MVA con el factor del registro, repartida
    por potencia y por devanado, con el año en que supera; la capacidad óptima es el módulo de menor costo total."""
    pl = _pl()
    fp = float(_valor(registro, 'pit.factor_potencia_barras_mt'))
    filas = pl.cargabilidad_no_coincidente(registro, [
        {'id': 'T1', 'set': 'S', 'sn_mva': 30.0}, {'id': 'T2', 'set': 'S', 'sn_mva': 10.0}],
        {'S': {0: 20.0, 5: 40.0}})
    t1 = next(f for f in filas if f['trafo'] == 'T1')
    assert t1['demanda_mva'][0] == pytest.approx(20.0 / fp * 0.75)
    assert t1['anio_supera'] == 5
    o = pl.capacidad_optima_set(registro, [{'mva': 25.0, 'costo': 1000.0, 'coym_pct': 2.0},
                                           {'mva': 50.0, 'costo': 1500.0, 'coym_pct': 2.0}],
                                {1: 20.0, 10: 45.0})
    assert o['optima_mva'] == min(o['filas'], key=lambda f: f['costo_total'])['mva']
    assert [f['unidades'] for f in o['filas']] == [2, 1]


# ------------------------------------------------------------------------------------------------------ RF-156
def test_107_rf156_alimentadores_transferencias_rotacion_y_compensacion(registro):
    """107:RF-156 (num. 12.1.8.a, d, f y 5.9.3.a) — alimentadores necesarios y nuevos por año con la capacidad del VAD;
    la transferencia por un enlace de MT difiere la obra; la rotación de transformadores antes que la obra nueva; el
    compensador solo si posterga una línea y es el de mínimo costo."""
    pl = _pl()
    a = pl.alimentadores_mt(registro, {'S': {0: 9.0, 1: 16.0}, 'X': {0: 1.0}}, {'S': 5.0}, {'S': 2})
    s = a[0]['anios']
    assert s[0] == {'demanda_mw': 9.0, 'existentes': 2, 'necesarios': 2, 'nuevos': 0}
    assert s[1]['necesarios'] == 4 and s[1]['nuevos'] == 2 and 'VAD' in a[1]['motivo']
    fu = float(_valor(registro, 'pit.factor_utilizacion_max'))
    t = pl.transferencia_mt(registro, {'S': 10.0, 'O': 20.0}, {'S': {1: 10.0 * fu + 2}, 'O': {1: 5.0}},
                            [{'de': 'S', 'a': 'O', 'mva': 5.0}])
    assert t[0]['difiere_obra'] is True and t[0]['mva'] == pytest.approx(2.0)
    m = pl.medidas_sin_inversion(registro, {'A': [{'id': 'TA', 'sn_mva': 10.0}], 'B': [{'id': 'TB', 'sn_mva': 25.0}]},
                                 {'A': 15.0 * fu, 'B': 8.0 * fu}, 100.0, 1000.0)
    assert m['medidas'][0]['medida'] == 'rotacion' and m['requieren_obra'] == []
    assert pl.compensacion_admisible(registro, 5, 9, True)['admisible'] is True
    assert pl.compensacion_admisible(registro, 5, 5, True)['admisible'] is False


# ------------------------------------------------------------------------------------------------------ RF-157
def test_107_rf157_calidad_confiabilidad_y_seguridad(registro):
    """107:RF-157 (num. 12.2.1, 12.3.2 a 12.3.5) — interrupciones por punto frente a la NTCSE del registro; criterios
    del Área 15; redundancia solo con su justificación; sistemas críticos y obras de seguridad pública."""
    pl = _pl()
    n_max = float(_valor(registro, 'vad.calidad.limite.interrupciones')['MAT_AT'])
    fallas = [{'elemento': 'L1', 'duracion_h': 1.0}] * int(2 * n_max + 2)
    r = pl.interrupciones_por_punto(registro, fallas, {'P1': ['L1'], 'P2': ['L9']}, 2)
    p1, p2 = r
    assert p1['cumple'] is False and p1['n_semestre'] == pytest.approx(n_max + 1) and p2['cumple'] is True
    with pytest.raises(PitError):
        pl.interrupciones_por_punto(registro, fallas, {'P1': ['L1']}, 0)
    c = pl.criterios_area_15(registro, [{'contingencia': 'N-1 L1', 'cargas': {'T1': 1.1}, 'tensiones': {}}])
    assert c[0]['cumple'] is False and 'sobrecarga' in c[0]['violaciones'][0]
    umbral = float(_valor(registro, 'pit.n1_demanda_min_mw'))
    assert pl.redundancia_admisible(registro, {'redundancia': True}, umbral + 1, True)['admisible'] is True
    assert pl.redundancia_admisible(registro, {'redundancia': True}, umbral - 1, True)['admisible'] is False
    crit = pl.sistemas_criticos(registro, [{'sistema': 'S1', 'documento': 'of.pdf'}], {})
    assert crit[0]['estado'] == 'supletoria_osinergmin'
    seg = pl.obras_de_seguridad_publica(registro, [{'linea': 'L1', 'condicion': 'faja', 'evaluacion': 'ev.pdf'},
                                                   {'linea': 'L2', 'condicion': 'faja', 'evaluacion': 'ev.pdf'}],
                                        ['L1'])
    assert [o['elemento']['linea'] for o in seg['obras']] == ['L1'] and seg['rechazadas'][0]['linea'] == 'L2'
    assert not math.isnan(n_max)

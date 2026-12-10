"""Spec 024, T13: metodología del PIDE sin DIgSILENT (mercado, diagnóstico, plan, formatos)."""
from __future__ import annotations

import random

import pytest
from openpyxl import load_workbook

from convertersmartgrid.aplicacion import pide
from convertersmartgrid.aplicacion import pide_economia as ec
from convertersmartgrid.aplicacion import pide_rubros as rubros

LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100,
       'transformador_max_pct': 80}


def _lectura(v_mt=0.97, v_bt=0.96, linea=60.0, trafo=50.0, sin=(), fp=None, perdidas=20.0):
    return {
        'topologia': {'barras': {'B_MT': {'nombre': 'B_MT', 'kv': 10.0},
                                 'B_BT': {'nombre': 'B_BT', 'kv': 0.38}}},
        'flujo': {
            'balance': {'unidad': 'kW', 'valores': {'cabeceras': {'F1': 1000.0}},
                        'fp_cabeceras': {'F1': fp} if fp is not None else {}},
            'perdidas': {'unidad': 'kW', 'valores': {'total': perdidas}},
            'cargabilidad': {'unidad': '%', 'valores': {'lineas': {'Red\\L1': linea},
                                                        'transformadores': {'Red\\T1': trafo}}},
            'tensiones': {'unidad': 'p.u.', 'valores': {'B_MT': v_mt, 'B_BT': v_bt},
                          'sin_tension': list(sin)},
            'confiabilidad': {'ausente': 'x'}},
    }


def test_crecimiento_y_proyeccion_a_20_anios():
    """024:RF-60 — tasa compuesta de la historia y proyección del año 00 al 20."""
    assert pide.tasa_de_crecimiento([100, 110, 121]) == pytest.approx(0.10)
    serie = pide.proyectar(5.0, 0.03)
    assert len(serie) == 21 and serie[0] == 5.0 and serie[20] == pytest.approx(5.0 * 1.03 ** 20)
    with pytest.raises(pide.PideError):
        pide.tasa_de_crecimiento([100])


def test_densidad_por_cuadriculas_de_la_tabla_2():
    """024:RF-60 — cuadrículas UTM alineadas a múltiplos del lado, demanda total y
    concentrada en MW y zona de la Tabla N.º 2."""
    puntos = [(400_100, 8_400_200, 3000, False), (400_900, 8_400_900, 1500, True),
              (401_100, 8_400_100, 100, False)]
    celdas = pide.cuadriculas(puntos, 1000)
    a = celdas[(400_000, 8_400_000)]
    assert a['mw'] == pytest.approx(4.5) and a['mw_concentradas'] == pytest.approx(1.5)
    assert a['zona'] == 'Muy Alta' and a['color'] == 'Rojo'
    assert celdas[(401_000, 8_400_000)]['zona'] == 'Baja'
    assert pide.zona_de_densidad(2.0) == ('Alta 2', 'Azul')
    with pytest.raises(pide.PideError):
        pide.cuadriculas(puntos, 300)


@pytest.mark.parametrize(('lectura', 'causa'), [
    (_lectura(v_mt=0.90), 'caida_de_tension'),
    (_lectura(v_mt=0.90, fp=0.85), 'factor_de_potencia'),
    (_lectura(v_bt=0.90, trafo=95.0), 'transformador_sobrecargado'),
    (_lectura(linea=120.0), 'conductor_insuficiente'),
    (_lectura(sin=['x', 'y']), 'isla_sin_fuente'),
    (_lectura(v_mt=1.08), 'sobretension'),
    (_lectura(perdidas=120.0), 'perdidas_sobre_reconocidas'),
])
def test_diagnostico_con_su_causa(lectura, causa):
    """024:RF-49 / 024:RF-50 / 024:RF-61 — cada problema con su ubicación y la causa que
    sostiene la evidencia del flujo."""
    problemas = pide.diagnosticar(lectura, perdidas_reconocidas_pct=8.0, fp_minimo=0.95, **LIM)
    assert causa in {p.causa for p in problemas}
    assert all(p.elemento and p.evidencia for p in problemas)


def test_red_que_cumple_no_tiene_problemas():
    """024:RF-49 — sin incumplimientos, el diagnóstico está vacío."""
    assert pide.diagnosticar(_lectura(), **LIM) == []


def test_anio_de_incumplimiento_con_la_demanda():
    """024:RF-51 — el primer año en que la caída o la carga pasan el límite."""
    assert pide.anio_de_incumplimiento(0.97, 0.95, 'tension', 0.05) == 11
    assert pide.anio_de_incumplimiento(70.0, 100, 'carga', 0.04) == 10
    assert pide.anio_de_incumplimiento(70.0, 100, 'carga', 0.0) is None
    assert pide.anio_de_incumplimiento(0.94, 0.95, 'tension', 0.03) == 0


def test_problemas_futuros_con_su_anio():
    """024:RF-51 — lo que hoy cumple y deja de cumplir dentro de los 20 años."""
    futuros = pide.problemas_futuros(_lectura(v_mt=0.97, linea=70.0), tasa=0.05, horizonte=20,
                                     tension_min_pu=0.95, cargabilidad_max_pct=100,
                                     transformador_max_pct=80)
    anios = {(p.tipo, p.elemento): p.anio for p in futuros}
    assert anios[('tension', 'B_MT')] == 11 and anios[('cargabilidad', 'L1')] == 8


def test_plan_por_etapas_sin_adelantar_obras():
    """024:RF-52 — una obra por causa en el año en que hace falta, la de menor costo entre
    las que la resuelven; lo de hoy entra en el primer año del PIDE."""
    problemas = [pide.Problema('tension', 'B1', 0.93, 0.95, 'caida_de_tension', 'e', 0),
                 pide.Problema('tension', 'B2', 0.94, 0.95, 'caida_de_tension', 'e', 0),
                 pide.Problema('cargabilidad', 'L7', 90, 100, 'conductor_insuficiente', 'e', 9)]
    obras = pide.plan_por_etapas(problemas, anios_pide=[4, 5, 6, 7])
    assert [(o.anio, o.alternativa) for o in obras] == [(4, 'bancos'), (9, 'cambio_seccion')]
    assert len(obras[0].problemas) == 2 and obras[0].rubro == 'mejoramiento'
    barato = pide.plan_por_etapas(problemas, anios_pide=[4], costo_relativo={'reguladores': 1, 'bancos': 5})
    assert barato[0].alternativa == 'reguladores'


def test_sorteo_de_redes_el_plan_cubre_cada_problema():
    """024:RF-52 — con problemas sorteados, cada causa resoluble tiene su obra y ninguna
    obra va antes del año de su problema."""
    semilla = random.randrange(1 << 30)
    rnd = random.Random(semilla)
    causas = list(pide.ALTERNATIVAS_POR_CAUSA)
    problemas = [pide.Problema('cargabilidad', f'E{i}', 1, 1, rnd.choice(causas), 'e', rnd.randint(0, 20))
                 for i in range(rnd.randint(1, 40))]
    obras = pide.plan_por_etapas(problemas, anios_pide=[4, 5, 6, 7])
    for p in problemas:
        o = next(o for o in obras if o.causa == p.causa and any(x.startswith(p.elemento + ':') for x in o.problemas))
        assert o.anio <= max(p.anio, 4), f'semilla {semilla}'


def test_formatos_01_a_15(tmp_path):
    """024:RF-63 — un libro con los quince formatos; el que no tiene datos lo dice."""
    ruta = pide.escribir_formatos(tmp_path / 'pide.xlsx',
                                  {'F01 Proyección': [['S1', 0, 100.0, 5.0, 3.0]]})
    libro = load_workbook(ruta)
    assert len(libro.sheetnames) == 15
    assert libro['F01 Proyección'].cell(2, 1).value == 'S1'
    assert libro['F09 Evaluación económica'].cell(2, 1).value == 'sin datos en esta ejecución'


# ------------------------------------------------------------------ rubros del art. 12.4 (072:RF-116 a RF-119)
TOL = {'saifi': 6.0, 'saidi': 10.0}
PLAN_E = {'tasa_regulada': 0.12, 'tasa_privada': 0.12, 'vida_util_anios': 30, 'horizonte_anios': 20,
          'anios_pide': [4, 5, 6, 7], 'pesos_art_15_3': {'subsanacion_calidad': 1, 'crecimiento_demanda': 1},
          'tarifas': {'MT3': {'energia_punta_kwh': 0.32, 'energia_fuera_punta_kwh': 0.28}}}
INFORME_SIN_PROBLEMAS = {'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 1000.0}, 'problemas': []}]}
CONF = {'F1': {'saifi': 12.0, 'saidi': 30.0, 'ens_kwh': 50_000.0, 'fiable': True, 'mejora_kwh': 20_000.0,
               'reconectadores': [{'elemento': 'F1_L5'}, {'elemento': 'F1_L9'}]},
        'F2': {'saifi': 2.0, 'saidi': 3.0, 'ens_kwh': 1_000.0, 'fiable': True, 'mejora_kwh': 300.0,
               'reconectadores': [{'elemento': 'F2_L1'}]},
        'F3': {'saifi': 9.0, 'saidi': 4.0, 'ens_kwh': 8_000.0, 'fiable': True, 'reconectadores': []},
        'F4': {'saifi': None, 'saidi': None, 'ens_kwh': None, 'fiable': False,
               'motivo': 'sin tensión antes de la falla'}}
CONT = [{'alimentador': 'F1', 'elemento': 'F1_L2', 'kw_sin_atender': 800.0, 'horas_por_anio': 4.0,
         'vecino': 'F2', 'punto_maniobra': 'SECC_12', 'margen_kw_vecino': 500.0},
        {'alimentador': 'F3', 'elemento': 'F3_L1', 'kw_sin_atender': 300.0, 'horas_por_anio': 2.0,
         'vecino': None, 'punto_maniobra': None},
        {'alimentador': 'F4', 'elemento': 'F4_L1', 'kw_sin_atender': 200.0, 'horas_por_anio': 2.0,
         'vecino': 'F5', 'punto_maniobra': 'SECC_45', 'margen_kw_vecino': 0.0},
        {'alimentador': 'F6', 'elemento': 'F6_L1', 'kw_sin_atender': 0.0, 'horas_por_anio': 2.0,
         'vecino': 'F7', 'punto_maniobra': 'SECC_67', 'margen_kw_vecino': 900.0}]


def test_072_rf116_fuera_de_tolerancia_propone_reconectadores_con_la_ens_que_evitan():
    """072:RF-116 — Norma Criterios y Metodología … del PIDE (prepublicada), Anexo, art. 12.4 b): con SAIFI o SAIDI de
    la spec 012 sobre la tolerancia del perfil, el PIDE formula la mejora de la calidad de suministro en los equipos que
    propuso la confiabilidad, con la ENS que evitan (la reducción que dio su estudio). El 08-12 el rubro solo tenía
    bancos y reguladores. Un alimentador en tolerancia no lleva obra; uno fuera sin candidato, o sin índices fiables,
    lo dice; sin tolerancia en el perfil no se juzga nada."""
    alts, avisos = rubros.alternativas_de_suministro(CONF, [], tolerancia=TOL)
    assert [(a['alimentador'], a['alternativa'], a['rubro']) for a in alts] == [('F1', 'reconectador', 'mejoramiento')]
    f1 = alts[0]
    assert f1['ens_evitada_kwh'] == pytest.approx(20_000.0) and f1['ens_kwh'] == pytest.approx(50_000.0)
    assert f1['elemento'] == 'F1_L5, F1_L9' and f1['causa'] == 'calidad_de_suministro'
    assert any('SAIFI' in p for p in f1['problemas']) and any('SAIDI' in p for p in f1['problemas'])
    assert any(a.startswith('F3') and 'candidato' in a for a in avisos)
    assert any(a.startswith('F4') and 'sin tensión' in a for a in avisos)
    sin_tol, avisos2 = rubros.alternativas_de_suministro(CONF, [], tolerancia=None)
    assert sin_tol == [] and any('tolerancia' in a for a in avisos2)


def test_072_rf116_carga_sin_atender_en_contingencia_da_un_enlace_en_su_punto_de_maniobra():
    """072:RF-116 — art. 12.4 e): la carga sin atender en contingencia se transfiere a otro alimentador solo en un punto
    de maniobra (interruptor o seccionador) y hasta el margen del vecino; la ENS que evita es esa potencia por las horas
    de interrupción al año. Sin punto de maniobra o sin margen no hay enlace, y se dice."""
    alts, avisos = rubros.alternativas_de_suministro({}, CONT, tolerancia=TOL)
    assert [(a['alimentador'], a['alternativa'], a['rubro']) for a in alts] == [
        ('F1', 'enlace_alimentadores', 'seguridad')]
    assert alts[0]['ens_evitada_kwh'] == pytest.approx(500.0 * 4.0)
    assert alts[0]['elemento'] == 'SECC_12' and 'F2' in alts[0]['problemas'][0]
    assert any(a.startswith('F3') and 'punto de maniobra' in a for a in avisos)
    assert any(a.startswith('F4') and 'margen' in a for a in avisos)
    # Las horas al año también salen de la tasa de falla por la duración de la reparación (spec 012).
    otra = [{**CONT[0], 'horas_por_anio': None, 'tasa_falla_anual': 0.5, 'horas_reparacion': 6.0,
             'margen_kw_vecino': 1_000.0}]
    assert rubros.alternativas_de_suministro({}, otra, tolerancia=TOL)[0][0]['ens_evitada_kwh'] == \
        pytest.approx(800.0 * 3.0)


def test_072_rf116_la_propuesta_las_evalua_con_la_ens_evitada_y_las_cuenta_en_su_rubro():
    """072:RF-116 / 072:RF-117 — en la propuesta, cada alternativa de suministro lleva su beneficio (la ENS que evita por
    su costo), su costo de calidad (la ENS que queda) y cuenta en su rubro; los formatos las traen."""
    plan = {**PLAN_E, 'costo_ens_kwh': 0.5, 'tolerancia_calidad_suministro': TOL}
    costos = {'reconectador': {'costo_unitario': 15_000.0, 'unidad': 'Und', 'obras': 1, 'denominacion': 'Reconectador'},
              'enlace_alimentadores': {'costo_unitario': 8_000.0, 'unidad': 'Und', 'obras': 1,
                                       'denominacion': 'Seccionador de enlace'}}
    p = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, plan, costos=costos, bancos_kvar=None, confiabilidad=CONF,
                          contingencias=CONT[:1])
    por = {o['alternativa']: o for o in p['obras']}
    assert {'reconectador', 'enlace_alimentadores'} <= set(por)
    rec, enl = por['reconectador'], por['enlace_alimentadores']
    assert rec['anio'] == 4 and rec['ci'] == 15_000.0 and rec['ens_evitada_kwh'] == pytest.approx(20_000.0)
    assert rec['regulada']['beneficio_anual'] == pytest.approx(20_000.0 * 0.5)
    assert rec['regulada']['cc'] == pytest.approx((50_000.0 - 20_000.0) * 0.5)
    assert enl['regulada']['cc'] == pytest.approx((50_000.0 - 2_000.0) * 0.5)
    assert rec['regulada']['van_beneficio'] == pytest.approx(
        -15_000.0 + sum(10_000.0 / 1.12 ** t for t in range(1, 21)))
    rub = {r['rubro']: r for r in p['por_rubro']}
    assert rub['seguridad']['obras'] == 1 and rub['mejoramiento']['obras'] == 1
    f09 = {f[2]: f for f in p['formatos']['F09 Evaluación económica']}
    assert f09[rec['codigo']][9] == pytest.approx(rec['regulada']['van_beneficio'])
    # Sin costo de la ENS en el perfil, el beneficio y el costo de calidad quedan vacíos con su motivo.
    sin = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, {**plan, 'costo_ens_kwh': None}, costos=costos, bancos_kvar=None,
                            confiabilidad=CONF, contingencias=CONT[:1])
    r2 = next(o for o in sin['obras'] if o['alternativa'] == 'reconectador')
    assert r2['regulada']['beneficio_anual'] is None and 'costo de la energía no suministrada' in r2['regulada']['calidad']


INST = [{'alimentador': 'F1', 'elemento': 'F1_L1', 'clase': 'linea', 'anio_instalacion': 1980},
        {'alimentador': 'F1', 'elemento': 'F1_L2', 'clase': 'linea', 'anio_instalacion': 2010},
        {'alimentador': 'F2', 'elemento': 'SED_7', 'clase': 'sed', 'estado': 'malo'},
        {'alimentador': 'F2', 'elemento': 'F2_L3', 'clase': 'linea', 'distancias_seguridad': 'no_cumple'},
        {'alimentador': 'F2', 'elemento': 'F2_L4', 'clase': 'linea', 'conductor_fuera_de_norma': True},
        {'alimentador': 'F3', 'elemento': 'F3_L1', 'clase': 'linea'},
        {'alimentador': 'F3', 'elemento': 'F3_L2', 'clase': 'linea', 'anio_instalacion': 2020, 'estado': 'bueno'}]


def test_072_rf118_remodelacion_por_vida_util_y_estado_y_seguridad_por_distancias():
    """072:RF-118 — art. 8.3, 8.4 g) y 12.4 c) y e): la instalación que pasa su vida útil (en el año en que la pasa,
    nunca antes del primero del PIDE), la de estado malo o con el conductor fuera de norma, se remodela; la que no cumple
    las distancias de seguridad lleva su obra de seguridad eléctrica. Cada una con su motivo. La que no trae ningún dato
    de estado ni de antigüedad no se propone: se dice. El 08-12 el rubro remodelación salía siempre vacío."""
    alts, sin_dato, _ = rubros.alternativas_de_remodelacion(INST, anio_00=2026, vida_util_anios=30, horizonte=20,
                                                           primer_anio=4)
    por = {a['elemento']: a for a in alts}
    assert set(por) == {'F1_L1', 'F1_L2', 'SED_7', 'F2_L3', 'F2_L4'}
    assert por['F1_L1']['anio'] == 4 and por['F1_L1']['alternativa'] == 'remodelacion'
    assert '46 años' in por['F1_L1']['motivo'] and '30' in por['F1_L1']['motivo']
    assert por['F1_L2']['anio'] == 14 and por['F1_L2']['rubro'] == 'remodelacion'
    assert por['SED_7']['anio'] == 4 and 'malo' in por['SED_7']['motivo']
    assert por['F2_L3']['alternativa'] == 'seguridad_electrica' and por['F2_L3']['rubro'] == 'seguridad'
    assert 'distancias' in por['F2_L3']['motivo'] and 'conductor' in por['F2_L4']['motivo']
    assert [s['elemento'] for s in sin_dato] == ['F3_L1'] and sin_dato[0]['motivo']


def test_072_rf118_sin_anio_00_la_antiguedad_no_se_juzga_y_sin_datos_el_rubro_lo_dice():
    """072:RF-118 — sin el año 00 del estudio, la edad de una instalación no se calcula ni se inventa: la que solo trae su
    año de instalación queda sin dato; la de estado malo se propone igual. Sin instalaciones, el rubro remodelación sale
    vacío con su motivo; con ellas, en la propuesta cuenta y deja dicho lo que faltó."""
    alts, sin_dato, avisos = rubros.alternativas_de_remodelacion(INST, anio_00=None, vida_util_anios=30, horizonte=20,
                                                                primer_anio=4)
    assert {a['elemento'] for a in alts} == {'SED_7', 'F2_L3', 'F2_L4'}
    assert {'F1_L1', 'F1_L2', 'F3_L1'} <= {s['elemento'] for s in sin_dato}
    assert any('año 00' in a for a in avisos)
    vacia = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, PLAN_E, costos={}, bancos_kvar=None)
    rub = {r['rubro']: r for r in vacia['por_rubro']}
    assert rub['remodelacion']['motivo'] == ec.MOTIVO_RUBRO_VACIO['remodelacion']
    con = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, PLAN_E, costos={}, bancos_kvar=None, instalaciones=INST, anio_00=2026)
    rub = {r['rubro']: r for r in con['por_rubro']}
    assert rub['remodelacion']['obras'] == 4 and rub['seguridad']['obras'] == 1
    assert [s['elemento'] for s in con['sin_dato_de_estado']] == ['F3_L1']
    assert any('F3_L1' in a for a in con['avisos'])


PROP = [{'codigo': 'EE-01', 'nombre': 'Telemedición de SED', 'tipo': 'innovacion_tecnologica', 'ci': 50_000.0,
         'beneficio_anual': 12_000.0, 'coym_anual': 1_000.0, 'anio': 5, 'alimentador': 'F1', 'usuarios': 2_000},
        {'codigo': 'EE-02', 'nombre': 'Luminarias LED', 'tipo': 'ahorro_energetico', 'ci': 80_000.0,
         'beneficio_anual': 2_000.0},
        {'codigo': 'EE-03', 'nombre': 'Sin beneficio', 'tipo': 'eficiencia', 'ci': 1_000.0},
        {'codigo': 'EE-04', 'nombre': 'Otro', 'tipo': 'pintura', 'ci': 10.0, 'beneficio_anual': 5.0}]


def test_072_rf119_la_empresa_propone_y_el_pide_los_evalua_y_los_lleva_a_los_formatos():
    """072:RF-119 — art. 5.4 y 12.4 d): los proyectos de ahorro energético, innovación tecnológica y eficiencia que propone
    la empresa entran con su rubro, su costo y su beneficio; se evalúan como las demás alternativas (VAN de su beneficio a
    la tasa regulada, beneficio/costo, costo por usuario) y van a los formatos. El que no rinde queda descartado con su
    motivo; el que no trae costo o beneficio, o un tipo que no es de este rubro, no se recibe y se dice."""
    alts, avisos = rubros.propuestas_de_la_empresa(PROP, primer_anio=4)
    assert [a['codigo_empresa'] for a in alts] == ['EE-01', 'EE-02']
    assert all(a['rubro'] == 'innovacion_eficiencia' for a in alts)
    assert any('EE-03' in a and 'beneficio' in a for a in avisos)
    assert any('EE-04' in a and 'tipo' in a for a in avisos)
    p = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, PLAN_E, costos={}, bancos_kvar=None, propuestas_empresa=PROP)
    por = {o['denominacion']: o for o in p['obras']}
    ee1, ee2 = por['Telemedición de SED'], por['Luminarias LED']
    assert ee1['anio'] == 5 and ee1['rubro'] == 'innovacion_eficiencia' and ee1['ci'] == 50_000.0
    assert ee1['indicadores']['costo_usuario'] == pytest.approx(25.0)
    van = -50_000.0 + sum(11_000.0 / 1.12 ** t for t in range(1, 21))
    assert ee1['regulada']['van_beneficio'] == pytest.approx(van)
    assert ee1['regulada']['beneficio_costo'] == pytest.approx((van + 50_000.0) / 50_000.0)
    assert ee1['descartada'] is None and 'rentabilidad' in ee2['descartada']
    rub = {r['rubro']: r for r in p['por_rubro']}
    assert rub['innovacion_eficiencia']['obras'] == 1 and rub['innovacion_eficiencia']['inversion'] == 50_000.0
    assert any(f[4] == 'Telemedición de SED' for f in p['formatos']['F12 Propuesta proyecto'])
    assert any(f[2] == ee1['codigo'] and f[4] == 2_000 for f in p['formatos']['F08 Alternativas PIDE'])


def test_072_rf119_sin_propuestas_el_rubro_sale_vacio_con_su_motivo():
    """072:RF-119 — sin proyectos de la empresa, el rubro de innovación y eficiencia sale vacío con «sin proyectos
    propuestos por la empresa»; el conversor no inventa ninguno."""
    assert rubros.propuestas_de_la_empresa([], primer_anio=4) == ([], [])
    p = ec.propuesta_pide(INFORME_SIN_PROBLEMAS, PLAN_E, costos={}, bancos_kvar=None, propuestas_empresa=None)
    rub = {r['rubro']: r for r in p['por_rubro']}
    assert rub['innovacion_eficiencia']['obras'] == 0
    assert rub['innovacion_eficiencia']['motivo'] == 'sin proyectos propuestos por la empresa'


def test_los_indicadores_por_usuario_y_por_km_solo_con_su_dato():
    """024:RF-58 — art. 15.2: el costo por usuario y por km de una obra sale solo si la red da sus usuarios o la obra su
    largo; antes ``propuesta_pide`` pasaba 0 y el indicador quedaba siempre vacío aunque el dato existiera."""
    informe = {'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 1000.0}, 'problemas': [
        {'tipo': 'cargabilidad', 'elemento': 'F1_L2.ElmLne', 'valor': 104.0, 'limite': 100.0,
         'causa': 'conductor_insuficiente', 'evidencia': 'e', 'kv': None, 'alimentador': 'F1', 'km': 2.0}]}]}
    costos = {'cambio_seccion': {'costo_unitario': 40_000.0, 'unidad': 'Und', 'obras': 1, 'denominacion': 'Sección'}}
    con = ec.propuesta_pide(informe, PLAN_E, costos=costos, bancos_kvar=None, usuarios_por_alimentador={'F1': 800})
    o = con['obras'][0]
    assert o['indicadores']['costo_usuario'] == pytest.approx(50.0) and o['indicadores']['costo_km'] == pytest.approx(20_000.0)
    sin = ec.propuesta_pide(informe | {'anios': [{**informe['anios'][0], 'problemas': [
        {k: v for k, v in informe['anios'][0]['problemas'][0].items() if k != 'km'}]}]}, PLAN_E, costos=costos,
        bancos_kvar=None)
    assert sin['obras'][0]['indicadores']['costo_usuario'] is None and sin['obras'][0]['indicadores']['costo_km'] is None

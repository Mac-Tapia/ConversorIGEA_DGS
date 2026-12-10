"""Spec 072, T57: el diagnóstico de lo existente con DIgSILENT y con las fuentes del espacio (072:RF-180 a RF-185).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 6.2, 8.1 a 8.4,
9.3 y 12.4, Formatos N° 02, 04 y 05. DIgSILENT es el doble ``fake_pf``; el expediente VNR-GIS, uno sintético de una
empresa de prueba: ningún dato de una distribuidora real.
"""
from __future__ import annotations

import datetime as dt
import math

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

from convertersmartgrid.adaptadores.vad.vnr_expediente import ElementoVnr
from convertersmartgrid.aplicacion import pide_diagnostico as dg
from convertersmartgrid.aplicacion import pide_rubros as rubros

LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100, 'transformador_max_pct': 80}


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('pide_pf.py', 'pide_pf_t57', tools_en_path=True)


def _app(feeders=('F1', 'F2')):
    app = fake_pf.proyecto(alimentadores=feeders, cargas_por_alim=3, bt=True, flujo=True)
    app.carpetas['study'].CreateObject('IntCase', 'Sin proyecto')
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    app.creados.clear()
    return app


def _plan(feeders, **extra):
    return {'project': 'P', 'feeders': list(feeders), 'case': 'sin_proyecto', 'tasa': 0.05, 'anios': [0, 4],
            'limites': LIM, 'native_action_context': contexto_nativo('P', list(feeders), 'pide'), **extra}


def _bbone(feeders):
    """``ComBbone`` que deja por alimentador una troncal con sus dos primeras líneas (como en los estudios, 011)."""
    from test_estudios_pf_guion import _bbone_que_crea

    return _bbone_que_crea(feeders)


def test_072_rf180_el_n1_del_anio_00_con_el_modulo_de_contingencias_y_la_carga_sin_atender(guion):
    """072:RF-180 — con «contingencias» el año 00 corre el N-1 de los tramos troncales con ``ComSimoutage``: cada
    contingencia con su tensión mínima, su cargabilidad y la carga sin atender; el análisis creado no queda en el caso,
    nada se saca de servicio a mano y los años siguen con su demanda."""
    feeders = ('F1', 'F2')
    app = _app(feeders)
    app.ordenes['ComBbone'] = fake_pf.Orden(app, 'BB', clase='ComBbone', efecto=_bbone(feeders))
    informe, rc = guion.ejecutar(app, _plan(feeders, contingencias=True))
    assert rc == 0, informe
    cont = informe.get('contingencias') or []
    assert sorted((c['alimentador'], c['elemento']) for c in cont) == sorted(
        (f, f'{f}_L{i}') for f in feeders for i in (1, 2))
    for c in cont:
        assert c['converge'] and c['vm_min_pu'] is not None and c['cargabilidad_max_pct'] is not None
        assert c['kw_sin_atender'] is not None and c['kw_sin_atender'] >= 0
    assert getattr(app, 'n1_ejecuciones', 0) == 1
    assert not app.caso.GetContents('*.ComSimoutage') and not [e for e in app.escrituras if e[1] == 'outserv']
    assert [a['anio'] for a in informe['anios']] == [0, 4] and app.ldf.scLoadFac == 100.0
    # Sin pedirlo no se corre: el N-1 cuesta una corrida por tramo troncal.
    otra = _app(feeders)
    informe2, _ = guion.ejecutar(otra, _plan(feeders))
    assert 'contingencias' not in informe2 and getattr(otra, 'n1_ejecuciones', 0) == 0


def test_072_rf181_p_y_q_de_cada_tramo_con_su_distancia_y_de_cada_sed_y_las_perdidas_de_los_transformadores(guion):
    """072:RF-181 / 072:RF-185 — el año 00 deja la P y la Q de cada tramo del lado de la cabecera con su distancia a
    ella, la de cada SED por su barra de baja y las pérdidas de cada transformador de distribución."""
    app = _app(('F1',))
    for tr in app.proyecto.GetContents('*.ElmTr2', 1):
        object.__setattr__(tr, 'c:Ploss', 0.7)
    informe, rc = guion.ejecutar(app, _plan(('F1',)))
    assert rc == 0, informe
    red = informe.get('red_anio_00') or {}
    tramos = {t['tramo']: t for t in red.get('tramos') or []}
    assert sorted(tramos) == ['F1_L1', 'F1_L2', 'F1_L3']
    assert [tramos[f'F1_L{i}']['distancia_km'] for i in (1, 2, 3)] == [0.0, 1.0, 2.0]
    # El doble solo da el flujo del tramo de cabecera: es la cabecera; a los demás no se les inventa un valor.
    assert tramos['F1_L1']['p_kw'] == pytest.approx(informe['anios'][0]['cabeceras_kw']['F1'])
    assert tramos['F1_L1']['q_kvar'] is not None
    assert tramos['F1_L2']['p_kw'] is None and tramos['F1_L3']['q_kvar'] is None
    sed = red.get('sed') or {}
    assert sorted(sed) == ['F1_S1', 'F1_S2', 'F1_S3'] and sed['F1_S2']['p_kw'] == pytest.approx(50.0)
    assert sed['F1_S2']['alimentador'] == 'F1'
    assert {t['perdidas_kw'] for t in (red.get('trafos') or {}).values()} == {0.7}
    assert guion.distancias_desde_cabecera([('a', 'b', 1.0), ('b', 'c', 2.0), ('a', 'c', 2.5)], 'a') == {
        'a': 0.0, 'b': 1.0, 'c': 2.5}


def _e(elemento, codigo, cantidad, *, sistema='SE01', unidad='unidad', sub=None, sed='', estado='E', fila='1',
       datos=None, x=None, y=None, geometria=()):
    return ElementoVnr(sistema, elemento, codigo, '', float(cantidad), unidad, 'tabla', fila, estado, 'SAL1', sed, sub,
                       '', x, y, tuple(geometria), datos or {})


DESC = {'P1': 'POSTE DE CONCRETO 13/400', 'P2': 'POSTE DE MADERA 8 M', 'SA': 'SED AEREA MONOPOSTE 3F 100 KVA',
        'SC': 'SED CASETA 3F 400 KVA', 'L1': 'LAMPARA VAPOR DE SODIO 70 W', 'L2': 'LAMPARA DE VAPOR DE MERCURIO 125 W',
        'BT': 'CAAI 3X35+1X25 MM2', 'CU': 'CONDUCTOR CU 16 MM2'}


def _expediente():
    return [
        _e('tramo_mt', 'AA70', 2.5, unidad='km', sub=False), _e('tramo_mt', 'N2X', 0.5, unidad='km', sub=True),
        _e('neutro_mt', 'N', 2.5, unidad='km', sub=False),
        _e('tramo_mt', 'AA70', 4.0, unidad='km', sub=False, sistema='SE02'),
        _e('equipo_mt', 'CUT', 1, sub=False),
        _e('estructura', 'P1', 1, datos={'nivel': 'MT'}), _e('estructura', 'P2', 1, datos={'nivel': 'MT'}),
        _e('estructura', 'P1', 1, datos={'nivel': 'BT', 'tramo_subterraneo': False}),
        _e('estructura', 'P1', 1, datos={'nivel': 'BT', 'tramo_subterraneo': True}),
        _e('sed', 'SA', 1, sed='S1', fila='S1', datos={'kva': 100.0, 'md_ap': 2.0}, x=0.0, y=0.0),
        _e('sed', 'SC', 1, sed='S2', fila='S2', datos={'kva': 400.0}),
        _e('tramo_bt', 'BT', 0.2, unidad='km', sub=False, sed='S1', geometria=((0, 0), (100, 0), (200, 0))),
        _e('tramo_bt', 'BT', 0.1, unidad='km', sub=False, sed='S1', geometria=((0, 0), (0, 100))),
        _e('alumbrado_bt', 'AP', 0.3, unidad='km', sub=False, sed='S1'),
        _e('luminaria', 'L1', 1, sed='S1'), _e('luminaria', 'L2', 1, sed='S1'),
    ]


def test_072_rf182_tabla_3_desde_el_expediente_vnr_con_postes_red_de_baja_alumbrado_y_sed_de_terceros():
    """072:RF-182 — con el expediente VNR-GIS la Tabla N° 3 lleva los postes de MT y de BT por material, las redes SP y
    AP, las lámparas por tipo y las SED de la empresa y de terceros por instalación; el neutro de cada sistema se
    deduce de su red MT y lo que el código no dice queda en los huecos."""
    elementos, huecos = dg.elementos_del_expediente(
        _expediente(), descripcion=lambda c: DESC.get(c, ''),
        seds_terceros=[{'codigo': 'T1', 'sistema': 'SE01', 'kva': 250.0, 'codigo_vnr': 'SC'},
                       {'codigo': 'T2', 'sistema': 'SE01', 'kva': None, 'codigo_vnr': 'SA'}])
    por_sistema = dg.metrados_tabla_3(elementos)['por_sistema']
    assert 'SE01' in por_sistema, 'la Tabla N° 3 no trae el sistema del expediente'
    t = por_sistema['SE01']
    assert t['MT Redes Aéreas km'] == pytest.approx(2.5) and t['MT Redes Subterráneas km'] == pytest.approx(0.5)
    assert t['MT Postes Concreto cantidad'] == 1 and t['MT Postes Madera cantidad'] == 1
    assert t['BT Postes SP Concreto cantidad'] == 1 and t['BT Postes AP Concreto cantidad'] == 1
    assert t['BT Redes SP Aéreas km'] == pytest.approx(0.3) and t['BT Redes AP Total km'] == pytest.approx(0.3)
    assert t['BT Equipos AP Vapor de Sodio cantidad'] == 1 and t['BT Equipos AP Vapor de Mercurio cantidad'] == 1
    assert t['SED Aéreas Empresa cantidad'] == 1 and t['SED Subterráneas Empresa kVA'] == pytest.approx(400.0)
    assert t['SED Subterráneas Terceros kVA'] == pytest.approx(250.0) and t['SED Total Terceros cantidad'] == 2
    assert t['MT EPyS En Redes Aéreas cantidad'] == 1
    assert any('sin potencia instalada' in h['motivo'] for h in huecos)
    neutro = dg.neutro_por_sistema(_expediente())
    assert {'SE01', 'SE02'} <= set(neutro)
    assert neutro['SE01']['neutro'] == 'a_tierra' and neutro['SE02']['neutro'] == 'aislado'
    c = dg.caracteristicas_por_sistema(elementos, sistemas={s: {'neutro': v['neutro']} for s, v in neutro.items()})
    assert c['sistemas']['SE01']['tipo_de_sistema'] == 'estrella neutro a tierra'


def test_072_rf183_antiguedad_acotada_por_la_fijacion_del_vnr_y_estandarizacion_por_el_codigo():
    """072:RF-183 — lo existente en la fijación del VNR ya estaba en la anterior (LCE, art. 77: cada cuatro años): su
    año de instalación se acota y da una edad mínima; lo nuevo, la de la fijación. La estandarización es la del código
    en la base de la norma. Con la edad mínima pasada la vida útil, la remodelación entra en el primer año del PIDE."""
    elementos = [_e('tramo_mt', 'AA70', 1.0, unidad='km', estado='E', fila='T1'),
                 _e('tramo_mt', 'RARO', 1.0, unidad='km', estado='N', fila='T2'),
                 _e('sed', 'SA', 1, estado='M', fila='S1'), _e('estructura', 'P1', 1, fila='E1')]
    inst, avisos = dg.instalaciones_del_expediente(elementos, anio_fijacion=2019, conocido=lambda c: c != 'RARO',
                                                   alimentador_de={'SAL1': 'A101'})
    por = {i['elemento']: i for i in inst}
    assert set(por) == {'tramo_mt T1', 'tramo_mt T2', 'sed S1'} and not avisos
    assert por['tramo_mt T1']['anio_instalacion_max'] == 2015 and por['tramo_mt T2']['anio_instalacion_max'] == 2019
    assert por['sed S1']['anio_instalacion_max'] == 2015 and 'art. 77' in por['sed S1']['origen_antiguedad']
    assert por['tramo_mt T2']['estandar'] is False and por['tramo_mt T1']['estandar'] is True
    assert por['tramo_mt T1']['alimentador'] == 'A101' and por['tramo_mt T1']['km'] == 1.0
    e = dg.estado_por_sistema(inst, anio_00=2048, vida_util_anios=30)['sistemas']['SE01']
    assert e['con_edad_minima'] == 3 and e['pasan_vida_util'] == 2 and e['sin_antiguedad'] == 0
    assert e['estandarizacion'] == {'estandar': 2, 'fuera de estándar': 1}
    alts, sin_dato, _ = rubros.alternativas_de_remodelacion(inst, anio_00=2048, vida_util_anios=30, horizonte=20,
                                                            primer_anio=4)
    assert sorted(a['elemento'] for a in alts) == ['sed S1', 'tramo_mt T1'] and not sin_dato
    assert all(a['anio'] == 4 and 'al menos 33 años' in a['motivo'] for a in alts)
    sin_fijacion, avisos = dg.instalaciones_del_expediente(elementos, anio_fijacion=None)
    assert all(i['anio_instalacion_max'] is None and i['estandar'] is None for i in sin_fijacion) and len(avisos) == 2


def test_072_rf184_fallas_frecuentes_por_alimentador_y_clase_del_historico_a_la_remodelacion():
    """072:RF-184 — el elemento que falla es la clase que dice la causa en su alimentador; solo las no programadas de la
    red de la empresa; frente al umbral del perfil se propone su remodelación en el primer año del PIDE."""
    historico = {'reconocido': True, 'base': {'anios': 2.0, 'conteos': {
        'A101': {'linea': [9, 3, 12.0], 'transformador': [1, 0, 2.0]}, 'A102': {'cable': [0, 4, 0.0]}}}}
    fallas, anios = dg.fallas_del_historico(historico)
    assert anios == 2.0 and fallas == {'A101 · linea': {'alimentador': 'A101', 'clase': 'linea', 'fallas': 9},
                                       'A101 · transformador': {'alimentador': 'A101', 'clase': 'transformador',
                                                                'fallas': 1}}
    alts, _ = dg.remodelacion_por_fallas(fallas, anios_periodo=anios, umbral_fallas_anio=2.0, primer_anio=4)
    assert [a['elemento'] for a in alts] == ['A101 · linea']
    titulos = ['Fecha inicio', 'Duración (h)', 'Alimentador', 'Causa', 'Tipo']
    filas = [[dt.datetime(2024, 1, 5), 2.0, 'A101', 'Caída de árbol sobre la línea', 'No programada'],
             [dt.datetime(2024, 6, 1), 1.0, 'A101', 'Falla del transformador', 'No programada'],
             [dt.datetime(2025, 1, 5), 3.0, 'A101', 'Mantenimiento de la línea', 'Programada'],
             [dt.datetime(2025, 3, 2), 1.0, 'A101', 'Falla en otra empresa (externa)', 'No programada']]
    inter = dg.interrupciones_del_historico(titulos, filas, ['A101'])
    assert [i['clase'] for i in inter] == ['linea', 'transformador', 'linea', None]
    contadas, periodo = dg.fallas_por_elemento(inter)
    assert {k: v['fallas'] for k, v in contadas.items()} == {'A101 · linea': 1, 'A101 · transformador': 1}
    assert periodo == pytest.approx((dt.datetime(2025, 3, 2) - dt.datetime(2024, 1, 5)).days / 365.25)
    p, _sd, _ = rubros.alternativas_de_remodelacion(
        [{'elemento': 'A101 · linea', 'alimentador': 'A101', 'fallas_frecuentes': alts[0]['motivo']}],
        anio_00=2026, vida_util_anios=30, horizonte=20, primer_anio=4)
    assert len(p) == 1 and p[0]['anio'] == 4 and 'fallas frecuentes' in p[0]['motivo']


def test_072_rf185_red_de_baja_caida_al_extremo_y_perdidas_tecnicas_sp_ap_y_sed():
    """072:RF-185 — la red de baja de cada SED del expediente (longitud, circuito más largo por la red, R del conductor
    por su sección) con la P y la Q del flujo da la caída al extremo y las pérdidas SP y AP con la carga repartida; las
    de los transformadores, de DIgSILENT; todo a la Tabla N° 4, al N° 05 y al N° 04."""
    assert dg.resistencia_de_texto('CAAI 3X35+1X25 MM2') == (pytest.approx(28.264 / 35), 'aluminio')
    assert dg.resistencia_de_texto('CONDUCTOR CU 16 MM2') == (pytest.approx(17.241 / 16), 'cobre')
    assert dg.resistencia_de_texto('SIN SECCION') == (None, None)
    red = dg.red_bt_por_sed(_expediente(), descripcion=lambda c: DESC.get(c, ''))
    assert set(red) == {'S1'}
    s1 = red['S1']
    assert s1['km_sp'] == pytest.approx(0.3) and s1['km_ap'] == pytest.approx(0.3) and s1['km'] == pytest.approx(0.6)
    assert s1['km_max'] == pytest.approx(0.2) and s1['r_ohm_km'] == pytest.approx(28.264 / 35)
    sed_pq = {'S1': {'p_kw': 30.0, 'q_kvar': 10.0}}
    bt, huecos = dg.caida_y_perdidas_bt(red, sed_pq, v_kv={'S1': 0.38}, ap_kw={'S1': 2.0})
    r = 28.264 / 35
    assert bt['S1']['caida_pct'] == pytest.approx(100 * (30 * 0.2 / 0.3) * 1e3 * r * 0.2 / (2 * 380 ** 2))
    i = math.hypot(30, 10) * 1e3 / (math.sqrt(3) * 380)
    assert bt['S1']['perdidas_sp_kw'] == pytest.approx(i ** 2 * r * 0.2 ** 2 / 0.3 / 1e3)
    i_ap = 2.0 * 1e3 / (math.sqrt(3) * 380)
    assert bt['S1']['perdidas_ap_kw'] == pytest.approx(i_ap ** 2 * r * 0.3 / 3 / 1e3) and not huecos
    sin_p, h = dg.caida_y_perdidas_bt(red, {}, v_kv=0.38)
    assert sin_p['S1']['caida_pct'] is None and 'la P de la SED' in h[0]['motivo']
    flujo = {'sed': {'S1': {'alimentador': 'A101', 'p_kw': 30.0, 'q_kvar': 10.0}},
             'trafos': {'TR_S1': {'alimentador': 'A101', 'perdidas_kw': 0.9}}}
    niveles = dg.tecnicas_bt_por_sistema(flujo, bt, sistema_de={'A101': 'SE01'}, factor_perdidas=0.3)
    n = niveles['SE01']['BT']
    assert n['ingreso_kw'] == pytest.approx(30.0) and n['tecnicas_kw']['SED'] == pytest.approx(0.9)
    assert n['tecnicas_kw']['redes_SP'] == pytest.approx(bt['S1']['perdidas_sp_kw'])
    assert n['tecnicas_mwh']['SED'] == pytest.approx(0.9 * 8760 * 0.3 / 1000)
    balance = dg.balance_de_perdidas(niveles)
    fila = next(f for f in balance['f05'] if f[0] == 'SE01')
    assert fila[7] == pytest.approx(100 * 0.9 / 30.0)
    f34 = dg.formatos_03_04('Empresa de prueba', {}, f03=[], sistema_de={'A101': 'SE01'}, sed_pq=sed_pq,
                            f04=[[None, 'A101', 'S1', 0.38, None, None, None, None, 2.0]], red_bt=bt)
    fila04 = next(f for f in f34['F04'] if len(f) > 2 and f[2] == 'S1')
    assert fila04[7] == pytest.approx(0.6) and fila04[8] == pytest.approx(round(2.0 + bt['S1']['caida_pct'], 2))

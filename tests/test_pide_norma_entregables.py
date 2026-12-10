"""Formulación, evaluación, priorización y entregables completos del PIDE (072:RF-140 a RF-159).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 5, 8.4 h), 9 a
20 y Formatos N° 07 a 15. Empresa y alimentadores sintéticos: ningún dato de una distribuidora.
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion import pide_economia as ec


def _modulo(nombre: str):
    """El módulo del requisito; sin él la prueba cae por aserción (no por un error de importación al recoger)."""
    assert importlib.util.find_spec(nombre) is not None, f'falta el módulo {nombre}'
    return importlib.import_module(nombre)


def _alt():
    return _modulo('convertersmartgrid.aplicacion.pide_alternativas')


PLAN = {'tasa_regulada': 0.12, 'tasa_privada': 0.10, 'vida_util_anios': 30, 'horizonte_anios': 20,
        'anios_pide': [4, 5, 6, 7], 'pesos_art_15_3': {'subsanacion_calidad': 1, 'crecimiento_demanda': 1},
        'tarifas': {'MT3': {'energia_punta_kwh': 0.32, 'energia_fuera_punta_kwh': 0.28}},
        'precio_potencia_kw_mes': 8.0}
FC, PRECIO = 0.6, 0.07
COSTOS = {'cambio_seccion': {'costo_unitario': 50_000.0, 'unidad': 'Und', 'obras': 1, 'denominacion': 'Cambio de sección'},
          'nueva_sed': {'costo_unitario': 20_000.0, 'unidad': 'Und', 'obras': 1, 'denominacion': 'SED nueva'},
          'reconectador': {'costo_unitario': 15_000.0, 'unidad': 'Und', 'obras': 1, 'denominacion': 'Reconectador'}}


def _informe():
    p4 = [{'tipo': 'cargabilidad', 'elemento': 'F1_L3', 'valor': 120.0, 'limite': 100.0,
           'causa': 'conductor_insuficiente', 'alimentador': 'F1', 'kv': 10.0, 'km': 1.5},
          {'tipo': 'cargabilidad', 'elemento': 'F1_L4', 'valor': 110.0, 'limite': 100.0,
           'causa': 'conductor_insuficiente', 'alimentador': 'F1', 'kv': 10.0, 'km': 1.0},
          {'tipo': 'cargabilidad', 'elemento': 'SED_9', 'valor': 130.0, 'limite': 100.0,
           'causa': 'transformador_sobrecargado', 'alimentador': 'F1', 'kv': 0.38, 'kva': 250.0}]
    return {'anios': [
        {'anio': 0, 'cabeceras_kw': {'F1': 1000.0}, 'problemas': [],
         'por_alimentador': {'F1': {'perdidas_kw': 40.0, 'vm_min': 0.97, 'cargabilidad_max_pct': 80.0}}},
        {'anio': 4, 'cabeceras_kw': {'F1': 1300.0}, 'problemas': p4,
         'por_alimentador': {'F1': {'perdidas_kw': 55.0, 'vm_min': 0.94, 'cargabilidad_max_pct': 120.0}}},
        {'anio': 8, 'cabeceras_kw': {'F1': 1500.0}, 'problemas': p4,
         'por_alimentador': {'F1': {'perdidas_kw': 70.0, 'vm_min': 0.93, 'cargabilidad_max_pct': 130.0}}}]}


def _propuesta(plan_extra=None, **kw):
    # Sin el requisito, la propuesta no admite sus entradas nuevas: la prueba cae por aserción, no por TypeError.
    admite = set(inspect.signature(ec.propuesta_pide).parameters)
    assert set(kw) <= admite, f'propuesta_pide no admite {sorted(set(kw) - admite)}'
    return ec.propuesta_pide(_informe(), {**PLAN, **(plan_extra or {})}, costos=COSTOS, bancos_kvar=None,
                             factor_carga=FC, precio_compra_kwh=PRECIO, coym_pct_anual=2.0, **kw)


def _por_alt(p):
    return {o['alternativa']: o for o in p['obras']}


def test_072_rf140_el_costo_de_perdidas_de_cada_alternativa_entra_en_el_costo_anual():
    """072:RF-140 — art. 14.1 c) y 14.4: las pérdidas de energía y de potencia con la alternativa, al precio del perfil,
    completan el costo anual. Antes ``cp_anual`` iba siempre None y el costo anual nunca se completaba."""
    p = _propuesta(perdidas_medidas={'F1': {'cambio_seccion': {'perdidas_kw': 30.0}}})
    sec = _por_alt(p)['cambio_seccion']
    lsf = 0.3 * FC + 0.7 * FC ** 2
    esperado = 30.0 * 8760 * lsf * PRECIO + 30.0 * 12 * 8.0
    assert sec['regulada']['cp'] == pytest.approx(esperado)
    assert sec['regulada']['completo'] is True and sec['regulada']['costo_anual'] is not None
    assert sec['perdidas']['energia'] == pytest.approx(30.0 * 8760 * lsf * PRECIO)
    # Sin medida con la obra, el costo de pérdidas queda vacío con su motivo (nunca 0).
    sed = _por_alt(p)['nueva_sed']
    assert sed['regulada']['cp'] is None and 'no se midieron' in sed['perdidas']['motivo']
    # Sin precio de la potencia, tampoco: se dice cuál falta.
    sin = _por_alt(_propuesta({'precio_potencia_kw_mes': None},
                              perdidas_medidas={'F1': {'cambio_seccion': {'perdidas_kw': 30.0}}}))['cambio_seccion']
    assert sin['regulada']['cp'] is None and 'potencia' in sin['perdidas']['motivo']


def test_072_rf140_una_alternativa_que_no_cambia_el_flujo_pierde_lo_del_alimentador():
    """072:RF-140 — un reconectador no cambia las pérdidas: con él, las del alimentador sin obra en su año."""
    kw, origen = _alt().perdidas_con_la_obra({'alimentador': 'F1', 'alternativa': 'reconectador', 'anio': 4},
                                             _informe()['anios'])
    assert kw == 55.0 and 'no cambia el flujo' in origen


def test_072_rf141_la_van_es_a_la_tasa_del_articulo_79():
    """072:RF-141 — art. 14.4: la VAN de la alternativa se descuenta a la tasa del art. 79 de la LCE (regulada), no a la
    privada; la TIR es la del mismo flujo."""
    plan = {**PLAN, 'precio_compra_kwh': PRECIO}
    ev = ec.evaluar(100_000.0, kw_nuevos=300.0, usuarios=0, km=0, coym_anual=2_000.0, cp_anual=1_000.0, plan=plan,
                    factor_carga=FC, precio_compra_kwh=PRECIO, opcion='MT3')
    assert ev.regulada.get('van_tasa_regulada') == pytest.approx(ec.van(ev.privada['flujos'], 0.12))
    assert ev.regulada['van_tasa_regulada'] != pytest.approx(ev.privada['van'])
    assert ev.regulada['tir'] == ev.privada['tir']


def test_072_rf142_cada_alternativa_lleva_su_metrado_y_sus_indicadores():
    """072:RF-142 — arts. 11.2, 11.6 a), 14.3: usuarios, km MT de los tramos que cambia, kVA de las SED y km BT, con lo
    que falta dicho; el costo por usuario y por km salen de ellos (antes iban siempre vacíos)."""
    p = _propuesta(usuarios_por_alimentador={'F1': 400})
    sec = next(o for o in p['obras'] if o.get('elemento') == 'F1_L4')
    sed = _por_alt(p)['nueva_sed']
    assert sec['km'] == pytest.approx(1.0) and sec['usuarios'] == 400
    assert sec['indicadores']['costo_km'] == pytest.approx(50_000.0 / 1.0)
    assert sec['indicadores']['costo_usuario'] == pytest.approx(50_000.0 / 400)
    assert sed.get('kva_sed') == pytest.approx(250.0)
    assert sec['km_bt'] is None and 'baja tensión' in sec['metrado_motivos']['km_bt']


def test_072_rf143_el_costo_se_desglosa_en_los_nueve_componentes():
    """072:RF-143 — art. 14.2: LP, RP, reforzamiento, EPyS, SED, SP, AP, equipos AP y conexiones; el total es su suma."""
    a = _alt()
    d = a.desglose_por_componente({'alternativa': 'cambio_seccion', 'ci': 50_000.0})
    assert d['componentes']['Reforzamiento'] == 50_000.0 and d['total'] == pytest.approx(50_000.0)
    assert set(d['componentes']) == set(a.COMPONENTES) and d['componentes']['SED'] == 0.0
    propio = a.desglose_por_componente({'alternativa': 'ahorro_energetico', 'ci': 9.0,
                                        'desglose': {'RP': 6.0, 'EPyS': 3.0}})
    assert propio['total'] == pytest.approx(9.0)
    sin = a.desglose_por_componente({'alternativa': 'cambio_seccion', 'ci': None})
    assert sin['total'] is None and sin['motivo']
    assert a.desglose_por_componente({'alternativa': 'x', 'ci': 5.0, 'desglose': {'Conexiones': 5.0}},
                                     sistema_ser=False)['total'] is None


def test_072_rf144_items_a_a_i_con_la_estructura_del_vnr():
    """072:RF-144 — art. 14.1 a) y Formato N° 15: materiales, stock, mano de obra y transporte del costo directo, y
    ingeniería, gastos generales e interés intercalario sobre él; el total es el costo."""
    est = {'materiales': 60, 'stock': 5, 'mano_de_obra': 25, 'transporte_equipos': 10, 'ingenieria': 5,
           'gastos_generales': 10, 'interes_intercalario': 5}
    r = _alt().items_del_costo(120_000.0, est)
    e = 120_000.0 / 1.20
    assert r['items']['E Costo directo'] == pytest.approx(e)
    assert r['items']['A Materiales'] == pytest.approx(0.6 * e)
    assert r['items']['I Costo indirecto'] == pytest.approx(120_000.0 - e)
    assert _alt().items_del_costo(1.0, None)['items'] is None
    assert '100 %' in _alt().items_del_costo(1.0, {**est, 'stock': 9})['motivo']


def test_072_rf145_el_coym_se_reparte_por_actividades():
    """072:RF-145 — art. 14.1 b): el COyM por actividades de OyM con el reparto del VAD del perfil."""
    r = _alt().coym_por_actividades(1_000.0, {'inspeccion': 30, 'mantenimiento_preventivo': 50, 'correctivo': 20})
    assert r['actividades'] == {'inspeccion': 300.0, 'mantenimiento_preventivo': 500.0, 'correctivo': 200.0}
    assert _alt().coym_por_actividades(1_000.0, None)['actividades'] is None
    p = _propuesta({'actividades_coym': {'inspeccion': 40, 'mantenimiento': 60}})
    sec = _por_alt(p)['cambio_seccion']
    assert sec['coym_por_actividades']['actividades']['inspeccion'] == pytest.approx(0.4 * 1_000.0)


def test_072_rf146_costos_elevados_frente_a_proyectos_ejecutados_la_descartan():
    """072:RF-146 — arts. 11.6 b), 14.3: un indicador por encima del de proyectos ejecutados de su tipo (más la
    tolerancia) descarta la alternativa por elevados costos; sin referencia, no se juzga."""
    p = _propuesta({'indicadores_ejecutados': {'cambio_seccion': {'costo_km': 10_000.0}},
                    'tolerancia_indicadores_pct': 10}, usuarios_por_alimentador={'F1': 400})
    sec = _por_alt(p)['cambio_seccion']
    assert sec['descartada'] and 'elevados costos' in sec['descartada']
    assert not _por_alt(p)['nueva_sed']['descartada']


def test_072_rf147_los_recursos_de_cada_anio_cortan_la_seleccion():
    """072:RF-147 — art. 15.1: en orden de prioridad, lo que no cabe en los recursos del año queda fuera."""
    p = _propuesta({'recursos_por_anio': {4: 30_000.0}})
    fuera = [o for o in p['obras'] if (o.get('descartada') or '').startswith('sin recursos')]
    dentro = [o for o in p['obras'] if not o.get('descartada')]
    # La SED (20 000) cabe; ninguno de los dos cambios de sección (50 000 cada uno) cabe en lo que queda.
    assert {o['alternativa'] for o in fuera} == {'cambio_seccion'} and len(fuera) == 2
    assert all(o['fuera_de_presupuesto']['recursos'] == 30_000.0 for o in fuera)
    assert sum(o['ci'] for o in dentro if o['anio'] == 4) <= 30_000.0
    assert any('recursos' in a for a in _propuesta()['avisos'])


def test_072_rf148_la_priorizacion_usa_los_seis_criterios_del_15_3():
    """072:RF-148 — art. 15.3: crecimiento de la demanda, ventas, calidad de producto, de suministro, vida útil y
    estado."""
    a = _alt()
    c = a.criterios_de({'alternativa': 'remodelacion', 'causa': 'vida_util', 'motivo': 'pasó su vida útil y su estado',
                        'kw_nuevos': 0})
    assert set(c) == set(a.CRITERIOS_ART_15_3)
    assert c['renovacion_vida_util'] == 1.0 and c['remodelacion_estado'] == 1.0 and c['crecimiento_demanda'] == 0.0
    p = _propuesta({'pesos_art_15_3': {'incremento_ventas': 5}})
    assert {o['alternativa'] for o in p['obras']} >= {'cambio_seccion'}


def test_072_rf149_la_evaluacion_tecnica_lleva_tension_cargabilidad_y_confiabilidad():
    """072:RF-149 — arts. 5.3.1, 13.1: por alternativa y año del estudio, tensión mínima, cargabilidad y confiabilidad
    sin y con la obra; la que cambia la topología queda sin medir con su motivo."""
    conf = {'F1': {'saifi': 5.0, 'saidi': 9.0, 'ens_kwh': 10_000.0, 'fiable': True}}
    p = _propuesta(confiabilidad=conf)
    codigo = next(o['codigo'] for o in p['obras'] if o.get('elemento') == 'F1_L3')
    assert 'evaluacion_tecnica' in p, 'la propuesta no trae la evaluación técnica'
    filas = [f for f in p['evaluacion_tecnica'] if f['codigo'] == codigo]
    assert [f['anio'] for f in filas] == [4, 8]
    assert filas[0]['vm_min'] == pytest.approx(0.94) and filas[0]['cargabilidad_max_pct'] == pytest.approx(120.0)
    assert filas[0]['confiabilidad']['con'] == filas[0]['confiabilidad']['sin']
    a = _alt()
    rec = a.confiabilidad_con_la_obra({'alternativa': 'reconectador', 'ens_evitada_kwh': 4_000.0}, conf['F1'])
    assert rec['con']['ens_kwh'] == pytest.approx(6_000.0)
    nuevo = a.confiabilidad_con_la_obra({'alternativa': 'nuevo_alimentador'}, conf['F1'])
    assert nuevo['con'] is None and 'topología' in nuevo['motivo']


def test_072_rf150_la_alternativa_se_compara_con_la_empresa_modelo():
    """072:RF-150 — arts. 9.1, 12.2: tensión, tipo de red y conductor frente a la empresa modelo del VAD."""
    a = _alt()
    modelo = {'tensiones_kv': [10.0, 22.9], 'tipos_de_red': ['aérea'], 'conductores': ['AAAC 70']}
    assert a.coherencia_con_empresa_modelo({'kv': 10.0, 'tipo_red': 'aérea'}, modelo)['coherente'] is True
    mal = a.coherencia_con_empresa_modelo({'kv': 13.2}, modelo)
    assert mal['coherente'] is False and '13.2' in mal['diferencias'][0]
    assert a.coherencia_con_empresa_modelo({'kv': 10.0}, None)['coherente'] is None
    p = _propuesta({'empresa_modelo': {'tensiones_kv': [22.9]}})
    assert any('empresa modelo' in x for x in p['avisos'])


def test_072_rf151_la_densidad_por_anio_define_las_caracteristicas():
    """072:RF-151 — arts. 9.3, 12.3, 10.b.07, 10.c.03: cuadrículas de los años 04 a 07, la zona de la obra y sus
    características del perfil; las cuadrículas en GeoJSON."""
    a = _alt()
    celdas = a.densidad_por_anio([(1100.0, 2100.0, 900.0, False), (1200.0, 2200.0, 400.0, True)], lado_m=500, tasa=0.05)
    assert sorted(celdas) == [4, 5, 6, 7]
    c4 = celdas[4][(1000, 2000)]
    assert c4['mw'] == pytest.approx(1.3 * 1.05 ** 4 / 1000 * 1000, rel=1e-6)
    zona = a.zona_de_la_obra({'utm': (1150.0, 2150.0)}, celdas[4], 500)
    assert zona == c4['zona']
    car = a.caracteristicas_por_densidad({}, zona, {zona: {'tipo_red': 'subterránea', 'topologia': 'anillo'}})
    assert car['caracteristicas']['tipo_red'] == 'subterránea'
    assert a.caracteristicas_por_densidad({}, zona, {})['caracteristicas'] is None
    gj = a.geojson_de_densidad(celdas[4], lado_m=500, anio=4, crs='EPSG:0000')
    assert gj['features'][0]['geometry']['coordinates'][0][0] == [1000, 2000]


def test_072_rf151_la_web_calcula_la_densidad_con_los_suministros_ubicados(monkeypatch):
    """072:RF-151 — arts. 9.3, 12.3 y 10.c.03: ``pide_ejecutar`` reúne las cargas de los nodos con coordenadas leídas
    (no las deducidas del grafo), las crece con la tasa de las cabeceras y da las cuadrículas de los años 04 a 07 con su
    GeoJSON en el CRS de la red."""
    from convertersmartgrid.dominio import model as modelo_red, perfil_empresa
    from convertersmartgrid.presentacion.web import services as sv

    assert hasattr(sv, '_densidad_del_pide'), 'falta la densidad de carga en el PIDE de la web'
    nodo = SimpleNamespace
    modelo = SimpleNamespace(
        loads=[SimpleNamespace(node_id='N1', p_mw=0.9), SimpleNamespace(node_id='N2', p_mw=0.4),
               SimpleNamespace(node_id='N3', p_mw=5.0)],
        nodes={'N1': nodo(x=1100.0, y=2100.0, coord_inferida=False), 'N2': nodo(x=1200.0, y=2200.0, coord_inferida=False),
               'N3': nodo(x=9000.0, y=9000.0, coord_inferida=True)})
    monkeypatch.setattr(sv, '_dataset_for_feeder', lambda ws, a: None)
    monkeypatch.setattr(modelo_red, 'build_feeder_model', lambda *a, **k: modelo)
    monkeypatch.setattr(perfil_empresa, 'crs_o_perfil', lambda crs: 'EPSG:0000')
    avisos: list[str] = []
    d = sv._densidad_del_pide(SimpleNamespace(), ['F1'], _informe(), {'lado_cuadricula_m': 500}, avisos)
    tasa = (1500.0 / 1000.0) ** (1 / 8) - 1
    assert d['tasa'] == pytest.approx(tasa) and sorted(d['celdas']) == [4, 5, 6, 7]
    assert list(d['celdas'][4]) == [(1000, 2000)]                 # el nodo deducido del grafo no entra
    assert d['celdas'][4][(1000, 2000)]['mw'] == pytest.approx(1.3 * (1 + tasa) ** 4)
    assert d['geojson'][4]['crs']['properties']['name'] == 'EPSG:0000' and not avisos
    sin = _alt().densidad_del_estudio([], _informe()['anios'], lado_m=500, crs=None)
    assert sin['celdas'] == {} and 'sin suministros' in sin['motivo']
    assert _alt().tasa_de_las_cabeceras([{'anio': 0, 'cabeceras_kw': {'F1': 1.0}}]) is None


def test_072_rf152_el_ambito_del_sistema_decide_si_entra_y_si_es_ser():
    """072:RF-152 — art. 11.5 y 14.2 i): LCE o LGER, concesión o ZRT; fuera del ámbito, fuera del PIDE."""
    a = _alt()
    ser = a.ambito_del_sistema('S1', {'S1': {'ley': 'LGER', 'zona': 'ZRT', 'sector': 'SER'}})
    assert ser['ser'] is True and ser['dentro'] is True
    assert a.ambito_del_sistema('S1', None)['dentro'] is None
    p = _propuesta({'ambito_sistemas': {'S1': {'ley': 'otra', 'zona': 'concesion'}}}, sistema_de={'F1': 'S1'})
    assert all('fuera del ámbito' in (o['descartada'] or '') for o in p['obras'])


def _obras_para_formatos():
    p = _propuesta({'ambito_sistemas': {'S1': {'ley': 'LCE', 'zona': 'concesion', 'codigo': 'SE01', 'nombre': 'Sur',
                                                'sector': 'ST2', 'ubicacion': {'departamento': 'D', 'provincia': 'P',
                                                                               'distrito': 'X'}}},
                    'estructura_costos': {'materiales': 60, 'stock': 5, 'mano_de_obra': 25, 'transporte_equipos': 10,
                                          'ingenieria': 5, 'gastos_generales': 10, 'interes_intercalario': 5}},
                   sistema_de={'F1': 'S1'}, usuarios_por_alimentador={'F1': 400},
                   perdidas_medidas={'F1': {'cambio_seccion': {'perdidas_kw': 30.0}}})
    return p


def test_072_rf153_los_formatos_del_anexo_van_por_sistema_con_cabecera_rubros_y_totales(tmp_path):
    """072:RF-153 — arts. 10 c), 17 c), 18 y Formatos N° 07 a 15: una hoja por formato y sistema, con Empresa y Sistema
    (código, nombre y sector), los cinco rubros aunque estén vacíos, sus totales y los años 01 a 04."""
    from openpyxl import load_workbook

    anexo = _modulo('convertersmartgrid.aplicacion.pide_anexo')
    p = _obras_para_formatos()
    ruta = anexo.escribir_formatos_del_anexo(tmp_path / 'anexo.xlsx', empresa='Empresa Sintética', obras=p['obras'],
                                             sistema_de={'F1': 'S1'})
    libro = load_workbook(ruta)
    f10 = [[c for c in fila] for fila in libro['F10 S1'].iter_rows(values_only=True)]
    assert list(f10[1][:3]) == ['Empresa', 'Nombre:', 'Empresa Sintética']
    assert f10[2][2] == 'SE01' and f10[2][6] == 'ST2'
    texto = [str(f[0]) for f in f10]
    assert any('Año 01 (04)' in t for t in texto) and texto.count('Total') == 4
    assert sum(t == 'Remodelación' for t in texto) == 4
    f13 = [f for f in libro['F13 S1'].iter_rows(values_only=True)]
    fila_sec = next(f for f in f13 if f[0] and str(f[0]).startswith('PR') and f[1] == 'Cambio de sección')
    assert fila_sec[2 + 2] == 50_000.0                        # columna «Reforzamiento»
    f15 = [f for f in libro['F15 S1'].iter_rows(values_only=True)]
    assert any(f[0] == 'A Materiales' for f in f15) and any(f[0] == 'I Costo indirecto' for f in f15)
    f14 = {f[0]: f for f in libro['F14 S1'].iter_rows(values_only=True) if f and f[0]}
    assert f14['Ubicación'][1] == 'D, P, X' and f14['Cantidad de Usuarios'][1] == 400


def _datos(entregable, p, **extra):
    exp = _modulo('convertersmartgrid.adaptadores.expediente_pide')
    plan = {**PLAN, 'responsables': [{'nombre': 'Ing. A', 'cargo': 'Jefe de planeamiento', 'colegiatura': '0001'}],
            'plazo_entrega': {'fecha': '2027-03-31', 'fuente': 'cronograma sintético'}, **extra}
    return exp, exp.DatosExpediente(entregable=entregable, empresa='Empresa Sintética', anio_presentacion=2027,
                                    anio_base=2026, obras=p['obras'], anios=_informe()['anios'],
                                    formatos={'F01 Proyección': [['S1', 2024, 100.0, 0.02, 3.0],
                                                                 ['S1', 2030, 130.0, 0.03, 4.0]]},
                                    propuesta=p, plan=plan, sistemas=['S1'])


def test_072_rf154_los_informes_tienen_todos_los_epigrafes_y_su_resumen_ejecutivo(tmp_path):
    """072:RF-154 — arts. 10 a) y b), 16.1, 17 a) y b): el resumen ejecutivo y el informe con cada epígrafe de su
    artículo en su orden; la descripción de la propuesta lleva el resumen por rubro con sus vacíos y su motivo."""
    import docx

    p = _obras_para_formatos()
    for entregable, n in (('largo_plazo', 15), ('pide', 17)):
        exp, d = _datos(entregable, p)
        cont = exp.contenido_informe(d)
        assert [c[0] for c in cont] == [k for k, _t in exp.EPIGRAFES[entregable]] and len(cont) == n
        assert 'Empresa Sintética' in cont[0][2][0]
    exp, d = _datos('pide', p)
    desc = dict((c[0], c) for c in exp.contenido_informe(d))['17.b.15'][2]
    assert any('Remodelación' in t and 'sin datos de antigüedad' in t for t in desc)
    crit = dict((c[0], c) for c in exp.contenido_informe(d))['17.b.03'][3]
    assert ['Tasa del art. 79 de la LCE', '0.12'] in crit
    exp.escribir_documento(tmp_path / 'r.docx', d, resumen=True)
    titulos = [x.text for x in docx.Document(tmp_path / 'r.docx').paragraphs if x.style.name.startswith('Heading')]
    assert 'Inversión por año y rubro' in titulos and 'Proyectos priorizados' in titulos


def test_072_rf155_plano_a3_a_escala_y_cronograma_gantt(tmp_path):
    """072:RF-155 — arts. 7.13, 16.2 c) y d), 17.c.06 y 07: plano A3 con el unifilar a 1:25 000, 1:50 000 o 1:100 000
    y Gantt de cada proyecto dentro de su año."""
    import ezdxf
    from openpyxl import load_workbook

    exp = _modulo('convertersmartgrid.adaptadores.expediente_pide')
    obra = {'codigo': 'AL01', 'alternativa': 'cambio_seccion', 'elemento': 'F1_L3', 'alimentador': 'F1',
            'anio': 5, 'trazo': [(1000.0, 2000.0), (4000.0, 3000.0)]}
    r = exp.plano_a3(tmp_path / 'p.dxf', obra, empresa='E', crs='EPSG:0000')
    assert r['escala'] == 25_000
    doc = ezdxf.readfile(r['plano'])
    marco = [e for e in doc.modelspace() if e.dxftype() == 'LWPOLYLINE' and e.dxf.layer == 'MARCO'][0]
    xs = [pt[0] for pt in marco.get_points()]
    assert max(xs) - min(xs) == pytest.approx(420.0)
    assert any('1:25,000' in e.dxf.text for e in doc.modelspace() if e.dxftype() == 'TEXT')
    assert exp.plano_a3(tmp_path / 'q.dxf', {**obra, 'trazo': [(0, 0), (30_000, 0)]}, empresa='E',
                        crs='X')['escala'] == 100_000
    assert exp.plano_a3(tmp_path / 's.dxf', {**obra, 'trazo': None}, empresa='E', crs='X')['plano'] is None
    g = exp.escribir_gantt(tmp_path / 'g.xlsx', [obra], anio_00=2026,
                           actividades=[{'actividad': 'Ingeniería', 'meses': 3}, {'actividad': 'Montaje', 'meses': 6}])
    filas = list(load_workbook(g['gantt']).active.iter_rows(values_only=True))
    assert filas[0][5] == '2031-01'
    assert filas[1][1] == 'Ingeniería' and filas[1][5:8] == ('■', '■', '■') and filas[1][8] in ('', None)
    assert filas[2][8] == '■' and g['motivo'] is None
    assert 'completa en su año' in exp.actividades_del_cronograma([{'actividad': 'x', 'meses': 13}])[1]


def _pdf_falso(docx_path):
    from pypdf import PdfWriter

    w = PdfWriter()
    w.add_blank_page(width=842, height=595)
    destino = Path(docx_path).with_suffix('.pdf')
    with destino.open('wb') as fh:
        w.write(fh)
    return destino, ''


def test_072_rf156_expediente_foliado_firmado_con_sustento_y_pdf_integrado(tmp_path):
    """072:RF-156 — arts. 10 c), 17 c), 19.1 a 19.4: los informes foliados con sello y firma, el índice de sustento con
    sus huellas y un PDF con los informes integrados."""
    import docx

    p = _obras_para_formatos()
    exp, d = _datos('pide', p)
    libro = tmp_path / 'formatos.xlsx'
    libro.write_bytes(b'x')
    r = exp.emitir_expediente(tmp_path / 'exp', d, sufijo='t1', crs='EPSG:0000', libro_formatos=libro,
                              hoy=date(2027, 1, 1), convertir=_pdf_falso)
    informe = docx.Document(tmp_path / 'exp' / r['informe'])
    pie = informe.sections[0].footer.paragraphs[0]._p.xml
    assert 'PAGE' in pie and 'Folio' in informe.sections[0].footer.paragraphs[0].text
    assert any('Ing. A' in c.text for t in informe.tables for c in t._cells)
    from pypdf import PdfReader

    assert len(PdfReader(tmp_path / 'exp' / r['pdf']).pages) == 2
    sust = {s['numeral']: s for s in r['indice']['sustento']}
    assert sust['17.c.01']['ficheros'][0]['sha256'] and sust['17.c.07']['falta'] is False


def test_072_rf156_el_sustento_lleva_los_anexos_calculados_y_los_planos_en_el_pdf(tmp_path):
    """072:RF-156 — arts. 10 c), 17 c), 19.4: los anexos ya calculados (mercado, diagnóstico, densidad, alternativas,
    evaluación técnica, COyM por actividades) van al sustento con su huella; el costeo por armados no se da por hecho; los
    planos A3 entran en el PDF integrado."""
    p = _obras_para_formatos()
    exp, d = _datos('largo_plazo', p)
    celdas = _alt().densidad_por_anio([(1100.0, 2100.0, 900.0, False)], lado_m=500, tasa=0.05)
    d.densidad = {'geojson': {t: _alt().geojson_de_densidad(c, lado_m=500, anio=t, crs='EPSG:0000')
                              for t, c in celdas.items()}}
    r = exp.emitir_expediente(tmp_path / 'lp', d, sufijo='t2', hoy=date(2027, 1, 1), convertir=_pdf_falso)
    sust = {s['numeral']: s for s in r['indice']['sustento']}
    assert [s['falta'] for s in (sust['10.c.02'], sust['10.c.03'], sust['10.c.04'], sust['10.c.05'])] == [False] * 4
    assert len(sust['10.c.03']['ficheros']) == 4
    p = _propuesta({'actividades_coym': {'inspeccion': 40, 'mantenimiento': 60},
                    'estructura_costos': {'materiales': 60, 'stock': 5, 'mano_de_obra': 25, 'transporte_equipos': 10,
                                          'ingenieria': 5, 'gastos_generales': 10, 'interes_intercalario': 5}})
    for o in p['obras']:
        o['utm'] = (1000.0, 2000.0)
    exp, d = _datos('pide', p)
    r = exp.emitir_expediente(tmp_path / 'pide', d, sufijo='t3', crs='EPSG:0000', hoy=date(2027, 1, 1),
                              convertir=_pdf_falso)
    sust = {s['numeral']: s for s in r['indice']['sustento']}
    assert not sust['17.c.02']['falta'] and not sust['17.c.03']['falta'] and not sust['17.c.05']['falta']
    assert sust['17.c.04']['falta'] is True                       # los ítems A a I no son el costeo por armados
    assert (tmp_path / 'pide' / 'sustento' / 'desglose_costos_t3.json').is_file()
    from pypdf import PdfReader

    planos = len(sust['17.c.06']['ficheros'])
    assert planos >= 1 and len(PdfReader(tmp_path / 'pide' / r['pdf']).pages) == 2 + planos


def test_072_rf157_la_lista_de_chequeo_y_el_plazo_dicen_lo_que_falta():
    """072:RF-157 — arts. 19.5, 20.1: el plazo del cronograma con su fuente y si venció, y la lista de chequeo de los
    arts. 10, 17, 19 y 20 con lo que le falta al expediente."""
    exp = _modulo('convertersmartgrid.adaptadores.expediente_pide')
    vencido = exp.plazo_de_entrega({'fecha': '2027-03-31', 'fuente': 'cronograma'}, date(2027, 4, 2))
    assert vencido['vencido'] is True and vencido['dias'] == -2
    assert exp.plazo_de_entrega(None, date(2027, 1, 1))['motivo']
    indice = {'sustento': [{'numeral': '17.c.04', 'titulo': 'armados', 'falta': True}]}
    ch = exp.comprobar_expediente('pide', {'resumen': True, 'informe': True, 'foliado': True, 'sin_firma': True,
                                           'formatos': True, 'pdf': None, 'pdf_faltan': ['sin Word']},
                                  indice, vencido)
    falta = {c['numeral'] for c in ch if not c['cumple']}
    assert {'19.2', '19.4', '20.1', '17.c.04'} <= falta and '17.a' not in falta


def test_072_rf158_la_web_lleva_la_confiabilidad_y_las_contingencias_a_la_propuesta(tmp_path):
    """072:RF-158 — arts. 12.4 b) y e), 13.2: ``pide_ejecutar`` lee el último estudio de confiabilidad de la 012 con su
    optimización de reconectadores y las contingencias, y la propuesta formula con ellos."""
    from convertersmartgrid.presentacion.web import services as sv

    assert hasattr(sv, '_suministro_para_el_pide'), 'falta el paso de la 012 y las contingencias al PIDE'
    (tmp_path / 'estudio_a_fiabilidad_1.json').write_text(json.dumps(
        {'project': 'P', 'red': {'F1': {'saifi': 12.0, 'saidi': 30.0, 'ens_kwh': 50_000.0, 'fiable': True}}}),
        encoding='utf-8')
    (tmp_path / 'estudio_a_reconectadores_1.json').write_text(json.dumps(
        {'project': 'P', 'propuesta': {'por_alimentador': {'F1': [{'tramo': 'F1_L5'}]}},
         'mejora': {'reduccion_kwh': 20_000.0}}), encoding='utf-8')
    (tmp_path / 'estudio_a_contingencias_1.json').write_text(json.dumps(
        {'project': 'P', 'contingencias': [{'alimentador': 'F1', 'elemento': 'F1_L2', 'kw_sin_atender': 800.0,
                                            'horas_por_anio': 4.0, 'vecino': 'F2', 'punto_maniobra': 'S12',
                                            'margen_kw_vecino': 500.0}]}), encoding='utf-8')
    avisos: list[str] = []
    conf, cont = sv._suministro_para_el_pide(SimpleNamespace(out_dir=tmp_path), 'P', {}, avisos)
    assert conf['F1']['reconectadores'][0]['elemento'] == 'F1_L5' and conf['F1']['mejora_kwh'] == 20_000.0
    assert cont[0]['kw_sin_atender'] == 800.0 and not avisos
    plan = {**PLAN, 'costo_ens_kwh': 0.5, 'tolerancia_calidad_suministro': {'saifi': 5.0, 'saidi': 10.0}}
    p = ec.propuesta_pide({'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 1.0}, 'problemas': []}]}, plan, costos=COSTOS,
                          bancos_kvar=None, confiabilidad=conf, contingencias=cont)
    assert {'reconectador', 'enlace_alimentadores'} <= {o['alternativa'] for o in p['obras']}
    _c, _k = sv._suministro_para_el_pide(SimpleNamespace(out_dir=tmp_path / 'vacio'), 'P', {}, avisos)
    assert any('confiabilidad' in a for a in avisos)


def test_072_rf159_las_interrupciones_por_causa_salen_con_su_mejora():
    """072:RF-159 — art. 8.4 h): las interrupciones del histórico de la 012 por alimentador y clase de su causa, al año,
    con la mejora que las reduce; sin histórico, se dice."""
    hist = {'reconocido': True, 'base': {'anios': 2.0, 'conteos': {'F1': {'linea': [10, 4, 30.0],
                                                                          'transformador': [2, 0, 8.0]}}}}
    r = _alt().interrupciones_por_causa(hist)
    assert r['filas'][0]['clase'] == 'linea' and r['filas'][0]['sostenidas_por_anio'] == 5.0
    assert 'reconectadores' in r['filas'][0]['mejora']
    assert _alt().interrupciones_por_causa(None)['motivo']

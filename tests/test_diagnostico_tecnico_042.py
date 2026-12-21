"""Spec 042, T111 (RF-158) — el diagnóstico con todos los problemas técnicos (interrupciones, vida útil, capacidad y
ampacidad corregida por la temperatura) y, de cada alternativa, qué problemas resuelve y cuánto mejora. Datos
inventados: un conductor viejo, caliente y al límite, un transformador lleno y un alimentador con interrupciones."""
from __future__ import annotations

import math
from datetime import datetime

import pytest

from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.aplicacion import pide
from convertersmartgrid.aplicacion import pide_diagnostico as dg
from convertersmartgrid.aplicacion.pide_diagnostico import indicadores_de_continuidad

VIDA = {'conductor_aereo': 30, 'transformador': 30}


def _alimentador(corriente_a=300.0, fab_conductor=1985, carga_kva=700.0):
    continuidad = indicadores_de_continuidad(
        [{'alimentador': 'F1', 'inicio': datetime(2026, m, 3), 'duracion_h': 2.5} for m in range(1, 9)],
        anio=2026, clientes_por_sed={'S1': 100, 'S2': 50}, alimentador_de_sed={'S1': 'F1', 'S2': 'F1'})
    return dict(
        anio=2026, t_ambiente_c=40.0, vida_util_por_tipo=VIDA, transformador_max_pct=100.0,
        lineas=[{'nombre': 'T-12', 'corriente_a': corriente_a, 'inom_a': 340.0, 't_max_c': 75.0, 't_ref_c': 25.0}],
        equipos=[{'nombre': 'T-12', 'tipo': 'conductor_aereo', 'anio_fabricacion': fab_conductor},
                 {'nombre': 'S1', 'tipo': 'transformador', 'anio_fabricacion': 2015}],
        transformadores=[{'nombre': 'S1', 'kva': 630.0, 'carga_kva': carga_kva}],
        continuidad=continuidad, tolerancia={'saifi': 6.0, 'saidi': 15.0})


def test_042_rf158_la_ampacidad_se_corrige_por_la_temperatura_ambiente():
    """042:RF-158 — 340 A a 25 °C con el conductor a 75 °C: a 40 °C admite 340·√(35/50) ≈ 284,5 A; más calor, menos."""
    i40 = pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=40.0)
    assert i40 == pytest.approx(340.0 * math.sqrt(35 / 50))
    assert pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=25.0) == 340.0
    assert pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=75.0, t_ambiente_ref_c=25.0, t_ambiente_c=80.0) == 0.0
    with pytest.raises(pide.PideError, match='temperatura máxima'):
        pide.ampacidad_a_temperatura(340.0, t_conductor_max_c=20.0, t_ambiente_ref_c=25.0, t_ambiente_c=30.0)


def test_042_rf158_el_diagnostico_da_todos_los_problemas_tecnicos():
    """042:RF-158 — 300 A no sobrecargan el conductor de 340 A, pero a 40 °C pasan su admisible; tiene 41 años con una
    vida útil de 30; el transformador lleva el 111 %; y 8 interrupciones de 2,5 h dan SAIFI 8 y SAIDI 20 sobre su
    tolerancia. Lo que falta para juzgar no se supone: se anota."""
    problemas, avisos = dg.problemas_tecnicos(**_alimentador())
    tipos = {(p.tipo, p.elemento) for p in problemas}
    assert tipos == {('ampacidad', 'T-12'), ('vida_util', 'T-12'), ('capacidad', 'S1'), ('confiabilidad', 'F1')}
    amp = next(p for p in problemas if p.tipo == 'ampacidad')
    assert amp.valor == 300.0 and amp.limite == pytest.approx(340.0 * math.sqrt(35 / 50), abs=1e-3)
    assert next(p for p in problemas if p.tipo == 'vida_util').valor == 41.0
    assert sorted(p.evidencia.split()[0] for p in problemas if p.tipo == 'confiabilidad') == ['SAIDI', 'SAIFI']
    assert not avisos
    _p, avisos = dg.problemas_tecnicos(anio=2026, lineas=[{'nombre': 'X', 'corriente_a': 10.0, 'inom_a': 100.0}],
                                         equipos=[{'nombre': 'R', 'tipo': 'reconectador', 'anio_fabricacion': 1990}],
                                         t_ambiente_c=40.0, vida_util_por_tipo=VIDA)
    assert _p == [] and any('t_max_c' in a for a in avisos) and any("'reconectador'" in a for a in avisos)


def test_042_rf158_cada_alternativa_dice_que_resuelve_y_cuanto_mejora():
    """042:RF-158 — la terna nueva baja la corriente del tramo a 150 A y lo renueva: resuelve la ampacidad y la vida
    útil; el transformador y las interrupciones quedan. La mejora de la ampacidad es hasta el límite del peor
    (300 − 284,5 A); y la alternativa la lleva consigo en la escalera."""
    sin, _ = dg.problemas_tecnicos(**_alimentador())
    con, _ = dg.problemas_tecnicos(**_alimentador(corriente_a=150.0, fab_conductor=2026))
    m = pide.mejora_por_alternativa(sin, con)
    assert m['resuelve'] == ['ampacidad en T-12', 'vida_util en T-12'] and m['nuevos'] == []
    assert set(m['quedan']) == {'capacidad en S1', 'confiabilidad en F1'}
    assert m['indicadores']['ampacidad']['despues'] is None
    assert m['indicadores']['ampacidad']['mejora'] == pytest.approx(300.0 - 340.0 * math.sqrt(35 / 50), abs=1e-3)
    assert m['indicadores']['capacidad']['mejora'] == 0.0
    tension = pide.mejora_por_alternativa([pide.Problema('tension', 'B1', 0.92, 0.95, 'caida_de_tension', '')],
                                          [pide.Problema('tension', 'B1', 0.94, 0.95, 'caida_de_tension', '')])
    assert tension['indicadores']['tension']['mejora'] == pytest.approx(0.02) and tension['quedan'] == ['tension en B1']
    op = {'nombre': 'terna', 'escalones': ('terna',), 'maxima': True, 'fraccion': 1.0, 'motivos': [],
          'costo': {'costo_anual': 100.0, 'inversion': 1000.0}, 'mejora': m}
    p = eo.parametros({'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005,
                                    'tolerancia_carga_pct': 1.0},
                       'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30},
                       'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}})
    assert eo.elegir([op], p)['alternativas'][0]['mejora'] == m


def test_042_rf158_la_escalera_de_la_web_dice_que_resuelve_cada_alternativa(monkeypatch):
    """042:RF-158 (T111b) — «Con proyecto»: los problemas del alimentador antes de las obras salen en su fila y cada variante
    medida dice cuáles resuelve; la que no se midió no dice nada, y las notas del informe lo cuentan."""
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.informes import notas_alternativas_escalera
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {'planificacion': {
        't_ambiente_c': 40.0, 'conductor': {'t_max_c': 75.0, 't_ref_c': 25.0}, 'vida_util_por_tipo': VIDA,
        'transformador_max_pct': 100.0, 'tolerancia_continuidad': {'saifi': 6.0}}})
    monkeypatch.setattr(services, '_informes_de_la_calibracion_vigente', lambda ws, p: [
        {'feeder': 'F1', 'sed': [{'sed': 'S1', 'kva': 100.0, 'despues': {'kw': 110.0, 'kvar': 30.0}}]}])
    monkeypatch.setattr(services, '_ultimo_estudio_012', lambda ws, p, e: {'red': {'F1': {'saifi': 8.0}}})
    datos = {'alimentadores': {'F1': {'troncal': [{'nombre': 'T-12', 'corriente_a': 300.0, 'inom_a': 340.0,
                                                   'anio_instalacion': 1985}],
                                      'bajas': [{'barra': 'B1', 'u': 0.92}], 'sobrecargados': []}}}
    evaluadas = [{'nombre': 'sección', 'u_min_mt': 0.97, 'carga_max_pct': 60.0, 'obras': [{'clase': 'seccion', 'tramos': ['T-12']}]},
                 {'nombre': 'banco', 'u_min_mt': 0.94, 'carga_max_pct': 88.0, 'obras': [{'clase': 'condensador'}]},
                 {'nombre': 'rota', 'error': 'x', 'obras': []}]
    fila, textos = {'avisos': []}, []
    p = SimpleNamespace(tension_min_pu=0.95, cargabilidad_max_pct=100.0)
    services._mejora_de_cada_variante(None, SimpleNamespace(log=textos.append), 'P', 'F1', datos, fila, evaluadas, p, 2026)
    assert {x['tipo'] for x in fila['problemas_tecnicos']} == {'ampacidad', 'vida_util', 'capacidad', 'confiabilidad', 'tension'}
    seccion, banco, rota = evaluadas
    assert set(seccion['mejora']['resuelve']) == {'ampacidad en T-12', 'vida_util en T-12', 'tension en F1'}
    assert set(seccion['mejora']['quedan']) == {'capacidad en S1', 'confiabilidad en F1'}
    assert banco['mejora']['resuelve'] == [] and banco['mejora']['indicadores']['tension']['mejora'] == pytest.approx(0.02)
    assert 'mejora' not in rota and any('problemas técnicos' in t for t in textos)
    notas = notas_alternativas_escalera({'F1': [{'numero': 1, 'mejora': seccion['mejora']}]})
    assert any('F1, alternativa 1: resuelve ampacidad en T-12' in n for n in notas)


PLAN = {'t_ambiente_c': 40.0, 'conductor': {'t_max_c': 75.0, 't_ref_c': 25.0}, 'transformador_max_pct': 100.0,
        'vida_util_por_tipo': {'tramo_mt': 30}, 'tolerancia_continuidad': {'saifi': 6.0, 'saidi': 15.0}}
LIMITES = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0}
HISTORICO = {'reconocido': True, 'base': {'anios': 2.0, 'conteos': {'F1': {'linea': [16, 3, 40.0]},
                                                                   'F2': {'linea': [2, 0, 1.0]}}}}


def test_042_rf158_t111b_la_carga_en_porcentaje_se_juzga_igual():
    """042:RF-158 — DIgSILENT da la carga de cada tramo y transformador en % de su nominal, no su corriente: 90 % pasa
    el admisible a 40 °C (√(35/50) ≈ 83,7 %) aunque no el 100 %; el transformador al 112 % pasa el 100 % del perfil."""
    problemas, avisos = dg.problemas_tecnicos(
        anio=2026, lineas=[{'nombre': 'L1', 'cargabilidad_pct': 90.0, 't_max_c': 75.0, 't_ref_c': 25.0},
                           {'nombre': 'L2', 'cargabilidad_pct': 80.0, 't_max_c': 75.0, 't_ref_c': 25.0}],
        transformadores=[{'nombre': 'T1', 'cargabilidad_pct': 112.0}], t_ambiente_c=40.0, transformador_max_pct=100.0)
    por = {(p.tipo, p.elemento): p for p in problemas}
    assert set(por) == {('ampacidad', 'L1'), ('capacidad', 'T1')} and not avisos
    assert por[('ampacidad', 'L1')].limite == pytest.approx(100.0 * math.sqrt(35 / 50), abs=1e-3)
    assert '%' in por[('ampacidad', 'L1')].evidencia and 'nominal' in por[('capacidad', 'T1')].evidencia


def test_042_rf158_t111b_equipos_y_continuidad_desde_las_fuentes_del_espacio():
    """042:RF-158 — la vida útil se juzga con la cota del año que traen las instalaciones del expediente (antes se leía
    un ``anio_instalacion`` que no existe y nunca se juzgaba); la confiabilidad, con el histórico de la 012 por año."""
    inst = [{'elemento': 'tramo_mt 7', 'alimentador': 'F1', 'anio_instalacion_max': 1990, 'origen_antiguedad': 'x'},
            {'elemento': 'F1 · linea', 'alimentador': 'F1', 'fallas_frecuentes': 'muchas'}]
    equipos = dg.equipos_de_instalaciones(inst)
    assert equipos == [{'nombre': 'tramo_mt 7', 'tipo': 'tramo_mt', 'anio_fabricacion': 1990, 'alimentador': 'F1'}]
    cont = dg.continuidad_del_historico(HISTORICO)
    assert cont['alimentadores']['F1']['saifi'] == 8.0 and cont['alimentadores']['F1']['saidi'] == 20.0
    assert cont['alimentadores']['F1']['n_d_cota_superior'] is True
    assert dg.continuidad_del_historico({'reconocido': False}) is None
    assert dg.continuidad_del_historico({'reconocido': True, 'base': {'conteos': {'F1': {}}}}) is None


def test_042_rf158_t111b_problemas_de_la_red_reune_flujo_y_tecnicos():
    """042:RF-158 — una sola medida da la tensión y la cargabilidad del flujo y los cuatro técnicos; la capacidad de los
    transformadores no se cuenta dos veces; sin temperatura, la ampacidad queda sin juzgar y se cuenta por motivo."""
    cont = dg.continuidad_del_historico(HISTORICO)
    problemas, avisos = dg.problemas_de_la_red(
        anio=2026, limites=LIMITES, plan=PLAN, u={'B1': 0.93, 'B2': 1.0}, carga_lineas={'L1': 105.0, 'L2': 90.0},
        carga_transformadores={'T1': 120.0},
        equipos=[{'nombre': 'tramo_mt 7', 'tipo': 'tramo_mt', 'anio_fabricacion': 1990}], continuidad=cont)
    tipos = sorted({(p.tipo, p.elemento) for p in problemas})
    assert tipos == [('ampacidad', 'L1'), ('ampacidad', 'L2'), ('capacidad', 'T1'), ('cargabilidad', 'L1'),
                     ('confiabilidad', 'F1'), ('tension', 'B1'), ('vida_util', 'tramo_mt 7')], tipos
    assert not avisos
    _p, avisos = dg.problemas_de_la_red(anio=2026, limites=LIMITES, plan={}, carga_lineas={'L1': 90.0, 'L2': 10.0})
    assert dg.avisos_por_motivo(avisos) == {'sin t_max_c, t_ref_c; la ampacidad no se corrige por temperatura': 2}


def test_042_rf158_t111b_el_diagnostico_de_con_proyecto_trae_los_cuatro_tipos(tmp_path, monkeypatch):
    """042:RF-158 — con la medida del flujo de «Con proyecto» de cada alimentador, el perfil, el expediente y el histórico
    del espacio, el diagnóstico trae ampacidad, vida útil, capacidad y confiabilidad; lo que falta (F2 sin instalaciones)
    se dice sin juzgar; el estado sigue siendo el del flujo. El resumen ejecutivo lo lleva en su sección, con sus
    conclusiones, a partir del último resultado de Estudios guardado."""
    import json
    import types

    from convertersmartgrid.aplicacion import resumen_casos as rc
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil', lambda *a, **k: {'planificacion': PLAN})
    inv = types.SimpleNamespace(elementos=(types.SimpleNamespace(elemento='tramo_mt', fila=7, estado='E', salida_mt='F1',
                                                                 sistema='S1', codigo='X', cantidad=1.0, unidad='km'),),
                                anio_fijacion=1990)
    monkeypatch.setattr(services, '_inventario_vnr_del_espacio', lambda _ws, _a: inv)
    monkeypatch.setattr(services, '_libro_empresa', lambda *_a, **_k: types.SimpleNamespace(historico=HISTORICO))
    contexto = services._contexto_tecnico(types.SimpleNamespace(), 'P', [])
    medidas = {'F1': {'converge': True, 'elementos': [('L1', 'ElmLne', 90.0), ('T1', 'ElmTr2', 120.0)]},
               'F2': {'converge': True, 'elementos': [('L2', 'ElmLne', 10.0)]}}
    tecnicos = services._tecnicos_por_alimentador(medidas, LIMITES, 2026, contexto)
    assert {p['tipo'] for p in tecnicos['F1']['problemas']} == {'ampacidad', 'vida_util', 'capacidad', 'confiabilidad'}
    assert any('vida útil' in m for m in tecnicos['F2']['sin_juzgar'])
    resultados = [{'caso': 'Con proyecto', 'estudio': 'flujo', 'alimentador': f, 'converge': True} for f in medidas]
    diag = rc.diagnostico_con_proyecto(resultados, [], ['F1', 'F2'], tecnicos=tecnicos)
    assert [d['estado'] for d in diag] == ['en norma', 'en norma']
    assert len(diag[0]['tecnicos']) == 5 and diag[1]['tecnicos'] == []
    # Guardado como lo deja Estudios, el resumen ejecutivo de «Con proyecto» lo lee sin recalcular.
    ws = types.SimpleNamespace(out_dir=tmp_path)
    (tmp_path / 'estudios_resultado_aaaaaaaaaaaa.json').write_text(json.dumps(
        {'project': 'P', 'resultados': resultados, 'violaciones': [], 'tecnicos': tecnicos}), encoding='utf-8')
    guardado = services._diagnostico_tecnico_guardado(ws, 'P')
    datos = rc.con_problemas_tecnicos({'caso': 'Con proyecto', 'cabecera': ('A',), 'filas': [('x',)],
                                       'conclusiones': ['c']}, guardado)
    assert [s['caso'] for s in datos['secciones']] == ['Con proyecto', 'Problemas técnicos de «Con proyecto»']
    assert {f[1] for f in datos['secciones'][1]['filas']} == set(rc.NOMBRE_TECNICO.values())
    assert any(c.startswith('Problemas técnicos de «Con proyecto»: F1:') for c in datos['conclusiones'])
    assert services._diagnostico_tecnico_guardado(ws, 'otro') is None
    assert rc.con_problemas_tecnicos({'caso': 'x'}, None) == {'caso': 'x'}

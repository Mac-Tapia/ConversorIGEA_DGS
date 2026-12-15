"""004:RF-139, 004:RF-140 — la auditoría alimentador por alimentador: el libro de cargas nuevas y la tasa de crecimiento,
frente a lo que DIgSILENT tiene de verdad tras la recalibración."""
from __future__ import annotations

import os
import random

from convertersmartgrid.aplicacion.auditoria_bloque import (auditar_cargas, auditar_fijas, auditar_tasa,
                                                            esperadas_por_alimentador, fijas_esperadas, nombre_base,
                                                            recortadas)

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


def _libro(rng, alimentadores):
    """Filas del libro como las deja el plan de cargas (``nuevas``), con un número variable por alimentador."""
    filas = []
    for f in alimentadores:
        for i in range(rng.randint(1, 6)):
            kw = rng.uniform(20, 900)
            filas.append({'sed': f'{f}_N{i}', 'alimentador': f, 'kw': kw, 'kvar': kw * 0.2,
                          'plini_mw': kw / 1000, 'qlini_mvar': kw * 0.2 / 1000, 'anio_ingreso': None})
    return filas


def _leidas_como_el_libro(esperadas):
    return {f: {n: {'p_mw': e['p_mw'], 'q_mvar': e['q_mvar'], 'activa': True, 'u': 1.0} for n, e in cargas.items()}
            for f, cargas in esperadas.items()}


def test_004_rf139_el_libro_aplicado_tal_cual_no_da_problemas():
    rng = random.Random(SEMILLA)
    alims = [f'F{i}' for i in range(rng.randint(2, 30))]
    filas = _libro(rng, alims)
    pedidos = rng.sample(alims, rng.randint(1, len(alims)))
    esperadas = esperadas_por_alimentador(filas, pedidos)
    assert set(esperadas) == set(pedidos), SEMILLA            # los demás alimentadores del libro no se auditan aquí
    assert auditar_cargas(esperadas, _leidas_como_el_libro(esperadas)) == {}, SEMILLA


def test_004_rf139_cada_desvio_se_dice_en_su_alimentador():
    rng = random.Random(SEMILLA)
    alims = [f'F{i}' for i in range(rng.randint(5, 30))]
    esperadas = esperadas_por_alimentador(_libro(rng, alims), alims)
    leidas = _leidas_como_el_libro(esperadas)
    f_falta, f_doble, f_fuera, f_p, f_u = rng.sample(alims, 5)
    falta = next(iter(leidas[f_falta]))
    del leidas[f_falta][falta]
    doble = next(iter(leidas[f_doble]))
    leidas[f_doble][f'{doble}(1)'] = dict(leidas[f_doble][doble])
    leidas[f_fuera][next(iter(leidas[f_fuera]))]['activa'] = False
    leidas[f_p][next(iter(leidas[f_p]))]['p_mw'] *= 1.05      # la tasa encima de una carga del libro
    leidas[f_u][next(iter(leidas[f_u]))]['u'] = None          # Pisco 11-12: la barra de la carga fuera del cálculo
    out = auditar_cargas(esperadas, leidas)
    assert set(out) == {f_falta, f_doble, f_fuera, f_p, f_u}, SEMILLA
    assert 'no está en DIgSILENT' in out[f_falta][0]
    assert 'veces' in out[f_doble][0]
    assert 'fuera de servicio' in out[f_fuera][0]
    assert 'el libro pide' in out[f_p][0]
    assert 'sin tensión' in out[f_u][0]


def test_004_rf139_las_partes_de_una_carga_se_suman_y_la_copia_se_reconoce():
    filas = [{'sed': 'X_1', 'alimentador': 'F', 'plini_mw': 0.3, 'qlini_mvar': 0.1},
             {'sed': 'X_1', 'alimentador': 'F', 'plini_mw': 0.2, 'qlini_mvar': 0.05}]
    esperadas = esperadas_por_alimentador(filas, ['F'])
    assert esperadas['F']['X_1']['filas'] == 2
    assert abs(esperadas['F']['X_1']['p_mw'] - 0.5) < 1e-12
    assert nombre_base('X_1(2)') == 'X_1'
    leidas = {'F': {'X_1(1)': {'p_mw': 0.5, 'q_mvar': 0.15, 'activa': True, 'u': 0.99}}}
    assert auditar_cargas(esperadas, leidas) == {}


def test_004_rf140_la_cabecera_y_la_tasa_de_cada_alimentador():
    rng = random.Random(SEMILLA)
    medido = rng.uniform(50, 9000)
    tasa = rng.choice([0.0346, 0.05, 0.07])
    plan = {'crecimiento': tasa, 'objetivo': {'kw': medido * (1 + tasa)}, 'tolerancia': 0.01}
    assert auditar_tasa(plan, medido * (1 + tasa) * 1.005, tasa) == [], SEMILLA
    sin_tasa = auditar_tasa({**plan, 'crecimiento': 0.0, 'objetivo': {'kw': medido}}, medido, tasa)
    assert len(sin_tasa) == 1 and 'se pidió' in sin_tasa[0], SEMILLA      # calibrado antes sin la tasa
    lejos = auditar_tasa(plan, medido, tasa)
    assert len(lejos) == 1 and 'objetivo' in lejos[0], SEMILLA
    assert auditar_tasa(plan, None, tasa) == ['su cabecera no tiene resultado en DIgSILENT']


def test_004_rf140_las_fijas_no_llevan_la_tasa():
    plan = {'clientes': [{'sed': 'S1', 'p_registro_kw': 281.4}, {'sed': 'S1', 'p_registro_kw': 18.6},
                         {'sed': 'S2', 'p_registro_kw': 100.0, 'a_su_maxima': True}, {'sed': 'S3'}]}
    esperadas = fijas_esperadas(plan)
    assert set(esperadas) == {'S1'} and abs(esperadas['S1'] - 0.3) < 1e-12
    assert auditar_fijas(esperadas, {'S1': 0.3}) == []
    assert auditar_fijas(esperadas, {}) == []                  # fuera de la red: lo juzga su propia comprobación
    malas = auditar_fijas(esperadas, {'S1': 0.3 * 1.05})
    assert len(malas) == 1 and '×1.0500' in malas[0]


def test_004_rf144_la_carga_que_el_alimentador_no_devuelve_se_busca_en_el_caso():
    """004:RF-144 — la carga del libro que su alimentador no devuelve se busca en el caso."""
    # Pisco (2026-12-12): seis cargas activas en «Con proyecto» se dieron por ausentes y la cadena paró las obras.
    from apoyo import cargar_herramienta

    guion = cargar_herramienta('auditar_bloque_pf.py', 'auditar_bloque_pf_rf144', tools_en_path=True)

    class Carga:
        def __init__(self, nombre):
            self.loc_name, self.outserv, self.plini, self.qlini = nombre, 0, 1.057, 0.3

    class Elm:
        def GetObjs(self, _clase):
            return [Carga('PI_1')]

    class Alims:
        elm = {'PA217': Elm()}

    class App:
        def GetCalcRelevantObjects(self, _patron):
            return [Carga('SU-443_12_a_1500_kW-PlantaItalicaMinera-'), Carga('OTRA')]

    guion._energizada = lambda c: True
    guion._tension = lambda c: 0.99
    guion.p_q = lambda c: (c.plini, c.qlini)
    esperadas = {'PA217': {'SU-443_12_a_1500_kW-PlantaItalicaMinera-': {'p_mw': 1.057, 'q_mvar': 0.3}}}
    leidas = guion.leer_cargas(Alims(), ['PA217'], esperadas, App())
    assert set(leidas['PA217']) == {'PI_1', 'SU-443_12_a_1500_kW-PlantaItalicaMinera-'}
    assert leidas['PA217']['SU-443_12_a_1500_kW-PlantaItalicaMinera-']['activa'] is True


def test_004_rf145_la_fija_repartida_en_su_grupo_se_compara_con_la_suma():
    """004:RF-145 — la fija repartida entre las SED de su grupo se audita con la suma (Pisco, SE30320 y sus -2, -3)."""
    from convertersmartgrid.aplicacion import auditoria_bloque as ab

    esperadas = {'SE30320': 0.3945}
    assert ab.auditar_fijas(esperadas, {'SE30320': 0.054, 'SE30320-2': 0.2, 'SE30320-3': 0.1405, 'SE303201': 9.0}) == []
    assert ab.auditar_fijas(esperadas, {'SE30320': 0.054}) != []          # sin su grupo, sí falta potencia


def test_004_rf144_la_copia_de_la_etapa_con_el_nombre_recortado_cuenta():
    """004:RF-144 — la copia de la etapa, con su nombre recortado a 40 caracteres y su «(2)», cuenta como la carga."""
    from convertersmartgrid.aplicacion import auditoria_bloque as ab

    clave = 'SU_Fundo_El_Eden__propiedad_de_Agricola_'
    esperadas = {'SI213': {clave: {'p_mw': 1.0, 'q_mvar': 0.3}}}
    leidas = {'SI213': {'SU_Fundo_El_Eden__propiedad_de_Agr(2)': {'p_mw': 1.0, 'q_mvar': 0.3, 'activa': True, 'u': 1.0}}}
    assert ab.auditar_cargas(esperadas, leidas) == {}
    corta = {'SI213': {'PI_1': {'p_mw': 1.0, 'q_mvar': 0.3}}}
    assert ab.auditar_cargas(corta, {'SI213': {'PI(2)': {'p_mw': 1.0, 'q_mvar': 0.3, 'activa': True, 'u': 1.0}}}) != {}


def test_004_rf147_el_alimentador_dedicado_no_lleva_la_tasa():
    """004:RF-147 — Pisco (PA219): el alimentador de solo fijas no lleva la tasa; vale entre el 90 % y el 105 % de su máxima."""
    from convertersmartgrid.aplicacion import auditoria_bloque as ab

    plan = {'crecimiento': 0.05, 'objetivo': {'kw': 4746.5}, 'tolerancia': 0.01,
            'kva_entrada': {'SE30907': 1840.0, 'SE30907-2': 1150.0, 'SE30907-3': 7360.0},
            'clientes': [{'sed': 'SE30907', 'p_registro_kw': 4442.1}]}
    assert ab.solo_fijas(plan)
    assert ab.auditar_tasa(plan, 4632.6, 0.05) == []                    # PA219: la diferencia de medidores vale
    con_escaladas = {**plan, 'kva_entrada': {**plan['kva_entrada'], 'SE1': 100.0}}
    assert not ab.solo_fijas(con_escaladas)
    assert ab.auditar_tasa(con_escaladas, 4632.6, 0.05) != []           # con escaladas, la tasa sí se exige


def test_004_rf148_el_nombre_sin_el_guion_bajo_final_es_la_misma_carga():
    """004:RF-148 — «…L_neas_» del libro es «…L_neas» en DIgSILENT (y «…L_neas(1)» en su etapa): no falta."""
    from convertersmartgrid.aplicacion import auditoria_bloque as ab
    esperadas = {'A1': {'Predio__L_neas_': {'p_mw': 0.03, 'q_mvar': 0.0061, 'filas': 1}}}
    leidas = {'A1': {'Predio__L_neas(1)': {'p_mw': 0.03, 'q_mvar': 0.0061, 'activa': True, 'u': 1.0}}}
    assert ab.auditar_cargas(esperadas, leidas) == {}
    assert ab.nombre_base('Predio__L_neas_') == ab.nombre_base('Predio__L_neas(1)') == 'Predio__L_neas'


def test_004_rf148_el_nombre_recortado_sin_su_guion_final_sigue_siendo_la_carga():
    """004:RF-148 — Nasca (2026-12-12): «PLANTA_PROCESADORA_LOS_ANGELES_DE_» en DIgSILENT es la del libro «…_DE_NAZCA»."""
    vistas = {nombre_base('PLANTA_PROCESADORA_LOS_ANGELES_DE_(1)'): [0.515]}
    clave = nombre_base('PLANTA_PROCESADORA_LOS_ANGELES_DE_NAZCA')
    assert recortadas(vistas, clave) == [0.515]


def test_039_rf58_la_fija_en_cero_se_audita_en_cero():
    """039:RF-58 — usuario (Nasca, 2026-12-12): la fija con 0 kW queda en 0; SE70086 de LL202 con 245 kW es un fallo."""
    plan = {'clientes': [{'sed': 'SE70086', 'p_registro_kw': 0.0}, {'sed': 'SE1', 'p_registro_kw': 100.0}]}
    assert fijas_esperadas(plan) == {'SE70086': 0.0, 'SE1': 0.1}
    assert auditar_fijas({'SE70086': 0.0}, {'SE70086': 0.245})


def test_004_rf150_las_fijas_que_libero_la_calibracion_no_se_auditan_como_fijas(tmp_path):
    """004:RF-150 — Ica (2026-12-12), SL142: SE4096A a SE4096D liberadas por la calibración van escaladas con su kVA (1 250 × 0,98 =
    1 225 kW); la auditoría las daba por fijas mal escritas (×2 a ×5) en un alimentador que cuadraba."""
    import importlib.util
    import json
    from pathlib import Path

    ruta = Path(__file__).resolve().parents[1] / 'tools' / 'auditar_bloque_pf.py'
    spec = importlib.util.spec_from_file_location('auditar_bloque_pf_prueba', ruta)
    guion = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guion)

    planes, salida = tmp_path / 'planes', tmp_path / 'runs' / 'r1' / 'salida'
    planes.mkdir()
    salida.mkdir(parents=True)
    plan = {'feeder': 'F1', 'clientes': [{'sed': 'SEA', 'p_registro_kw': 243.7}, {'sed': 'SEB', 'p_registro_kw': 50.0}]}
    (planes / 'ajuste_cabecera_x_1.json').write_text(json.dumps(plan), encoding='utf-8')
    (salida / 'ajuste_cabecera_aplicacion_x_1.json').write_text(
        json.dumps({'fijas_liberadas': [{'sed': 'SEA', 'p_kw': 243.7}]}), encoding='utf-8')

    leido = guion.ultimo_plan_por_alimentador([planes / 'ajuste_cabecera_x_1.json'])['F1']
    assert leido['fijas_liberadas_aplicacion'] == ['SEA']
    esperadas = fijas_esperadas(leido)
    assert esperadas == {'SEB': 0.05}
    assert auditar_fijas(esperadas, {'SEA': 1.225, 'SEB': 0.05}) == []
    # Sin su informe de aplicación nada se libera: la fija se sigue auditando.
    assert auditar_fijas(fijas_esperadas(plan), {'SEA': 1.225, 'SEB': 0.05})


def test_004_rf151_la_carga_que_impide_converger_no_es_una_que_falta():
    """004:RF-151 — Ica (2026-12-12), IN112: «Cargas nuevas» dejó inactiva la RDP Lomas de Carhuas porque con ella el flujo no
    converge (025:RF-66); la auditoría decía que «no está en DIgSILENT». Va a la escalera de «Con proyecto»."""
    esperadas = {'F1': {'RDP_X': {'p_mw': 1.664, 'q_mvar': 0.3}, 'OTRA': {'p_mw': 0.1, 'q_mvar': 0.02}}}
    leidas = {'F1': {}}
    con = auditar_cargas(esperadas, leidas, apartadas=['RDP_X'])
    assert not any('RDP_X' in p for p in con['F1']), con
    assert any('OTRA' in p and 'no está' in p for p in con['F1']), con
    sin = auditar_cargas(esperadas, leidas)
    assert any('RDP_X' in p and 'no está' in p for p in sin['F1']), sin

    # Ica (2026-12-12, segunda corrida): lo apartado es la variación, «Carga_<inicio>_<alimentador>_<fecha>»,
    # recortada a 40 caracteres; la carga del libro se reconoce por ese inicio y su alimentador, no por otro.
    libro = {'IN112': {'RDP_HHUU_Lomas_de_Carhuas__Ica': {'p_mw': 1.664, 'q_mvar': 0.338}},
             'IN114': {'RDP_HHUU_Lomas_de_Carhuas__Ica': {'p_mw': 1.664, 'q_mvar': 0.338}}}
    variacion = ['Carga_RDP_HHUU_Lom_IN112_20261203_023555']
    con = auditar_cargas(libro, {'IN112': {}, 'IN114': {}}, apartadas=variacion)
    assert 'IN112' not in con and any('no está' in p for p in con['IN114']), con
    assert auditar_cargas(libro, {'IN112': {}}, apartadas=['Carga_RDP_HHUU_Lom_IN1120_20261203_023555']).get('IN112')


def test_004_rf152_los_duplicados_se_reconocen_sin_flujo():
    """004:RF-152 — Ica (2026-12-12): «Con proyecto» sin converger se saltaba entero; los duplicados se cuentan igual."""
    from convertersmartgrid.aplicacion.auditoria_bloque import es_duplicada

    esperadas = {'F1': {'A': {'p_mw': 0.1, 'q_mvar': 0.0}}}
    leidas = {'F1': {'A': {'p_mw': 0.1, 'q_mvar': 0.0, 'activa': True, 'u': None},
                     'A(1)': {'p_mw': 0.1, 'q_mvar': 0.0, 'activa': True, 'u': None}}}
    problemas = auditar_cargas(esperadas, leidas)['F1']
    assert [p for p in problemas if es_duplicada(p)] == ['A: está 2 veces (A, A(1))'], problemas
    assert not es_duplicada('A: no está en DIgSILENT (el libro pide 100.0 kW)')

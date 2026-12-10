"""Spec 114 (RF-124 a RF-126): lo que el PIDE enseña a los agentes.

Usuario (2026-12-07): «ya existen muchas obras en los PIDE [de la empresa de referencia]; ahí busca e implementa para el entrenamiento de los
MADRL» y «deberán aprender a diagnosticar los casos sin proyecto, casos con carga, y en el caso con proyecto proponer
nuevas obras según la fórmula de los criterios de selección de alternativas del PIDE». Los datos de estas pruebas son
sintéticos: ningún alimentador ni empresa real.
"""
from __future__ import annotations

import pytest

from convertersmartgrid.adaptadores import madrl_pide as mp
from convertersmartgrid.aplicacion.pide_economia import Candidata, Evaluacion


def _episodio(etiqueta, alimentador, anio, obras, *, resultado='con_obra', inversion=1000.0):
    return {'schema': 'convertersmartgrid-agent-episode-v1', 'tipo': 'obras', 'alimentador': alimentador,
            'proyecto': 'PIDE X', 'anio_casos': anio, 'resultado': resultado,
            'separacion': {'fuente': 'pide', 'empresa': 'EMPRESA_X'}, 'procedencia': {'etiqueta': etiqueta},
            'elegida': {'obras': obras, 'inversion': inversion, 'anios': [anio] if anio else []},
            'cita': {'libro': 'libro.xlsx', 'fila': 3}}


def test_114_rf124_las_carteras_del_pide_son_demostraciones_del_coordinador_con_su_peso():
    """114:RF-124 — el aprobado enseña con peso 1, el anterior con 0,5; la referencia, lo medido, lo que no tiene
    alimentador, año o familia no entra, y se cuenta; cada demostración lleva las causas que resuelven sus familias."""
    episodios = [
        _episodio('pide_aprobado', '0101', 2029, [{'familia': 'nuevo_alimentador', 'nombre': 'Nuevo alimentador'}]),
        _episodio('pide_anterior', 'AL-2', 2023, [{'nombre': 'Instalación de banco de condensadores'}]),
        _episodio('pide_referencia', 'AL-3', 2030, [{'familia': 'cambio_tension'}]),
        _episodio('motor_nativo', 'AL-4', 2026, [{'familia': 'bancos'}]),
        _episodio('pide_aprobado', '', 2029, [{'familia': 'remodelacion'}]),
        _episodio('pide_aprobado', 'AL-5', None, [{'familia': 'remodelacion'}]),
        _episodio('pide_aprobado', 'AL-6', 2029, [{'nombre': 'algo sin familia'}]),
    ]
    demos, cuenta = mp.demostraciones_de_coordinador(episodios)
    assert cuenta == {'demostraciones': 2, 'otras_etiquetas': 2, 'sin_alimentador': 1, 'sin_anio': 1, 'sin_familia': 1}
    a, b = demos
    assert (a['alimentador'], a['anio'], a['familias'], a['peso']) == ('101', 2029, ['nuevo_alimentador'], 1.0)
    assert 'cabecera_sobrecargada' in a['causas'] and a['schema'] == mp.ESQUEMA_DEMOSTRACION
    assert (b['alimentador'], b['familias'], b['peso']) == ('AL2', ['bancos'], 0.5)
    assert b['cita'] == {'libro': 'libro.xlsx', 'fila': 3} and b['empresa'] == 'EMPRESA_X'


def test_114_rf124_la_reproduccion_de_la_cartera_dice_lo_que_coincide_sobra_y_falta():
    """114:RF-124 (072 T34) — por alimentador y familia, con el año dentro de la tolerancia."""
    aprobada = [{'alimentador': '0101', 'anio': 2029, 'familias': ['nuevo_alimentador']},
                {'alimentador': 'AL2', 'anio': 2030, 'familias': ['bancos', 'reguladores']}]
    propuesta = [{'alimentador': '101', 'anio': 2030, 'familias': ['nuevo_alimentador']},
                 {'alimentador': 'AL-2', 'anio': 2033, 'familia': 'bancos'},
                 {'alimentador': 'AL9', 'anio': 2029, 'familia': 'cambio_seccion'}]
    r = mp.reproduccion_de_cartera(propuesta, aprobada)
    assert r['coinciden'] == 2 and r['precision'] == pytest.approx(2 / 3) and r['exhaustividad'] == pytest.approx(2 / 3)
    assert r['f1'] == pytest.approx(2 / 3) and r['en_su_anio'] == pytest.approx(0.5)
    assert r['sobran'] == [('AL9', 'cambio_seccion')] and r['faltan'] == [('AL2', 'reguladores')]
    assert mp.reproduccion_de_cartera([], aprobada)['f1'] == 0.0


LIMITES = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0, 'transformador_max_pct': 80.0}


def test_114_rf125_el_diagnostico_de_cada_caso_es_el_del_pide_con_sus_alternativas():
    """114:RF-125 — la etiqueta sale de ``pide.diagnosticar``: una barra de media baja es caída de tensión; el
    transformador sobre el umbral, el transformador; una línea sobre su capacidad, el conductor. 042:RF-155: la barra de
    baja (BT1) no es problema (usuario, 2026-12-10)."""
    lectura = mp.lectura_del_flujo({'MT1': 0.93, 'MT2': 1.0, 'BT1': 0.92}, kv={'MT1': 10.0, 'MT2': 10.0, 'BT1': 0.38},
                                   lineas={'L1': 130.0, 'L2': 50.0}, transformadores={'TR1': 95.0})
    sin = mp.ejemplo_de_diagnostico('Sin proyecto', lectura, LIMITES)
    assert sin['caso'] == 'Sin proyecto'
    assert sin['causas'] == {'caida_de_tension': ['MT1'], 'conductor_insuficiente': ['L1'],
                             'transformador_sobrecargado': ['TR1']}
    assert {'bancos', 'nueva_sed', 'cambio_seccion'} <= set(sin['alternativas'])
    con = mp.ejemplo_de_diagnostico('Con proyecto', mp.lectura_del_flujo({'MT1': 0.99}, kv={'MT1': 10.0}), LIMITES)
    assert con['causas'] == {} and con['alternativas'] == []
    with pytest.raises(ValueError):
        mp.ejemplo_de_diagnostico('Otro caso', lectura, LIMITES)


def test_114_rf125_la_exactitud_del_diagnostico_es_por_causa():
    """114:RF-125 — una causa que el agente no ve o que inventa cuenta como cero en su media."""
    etiquetas = {'caida_de_tension': ['MT1', 'MT2'], 'conductor_insuficiente': ['L1']}
    igual = mp.exactitud_del_diagnostico(etiquetas, etiquetas)
    assert igual['f1_medio'] == 1.0
    parcial = mp.exactitud_del_diagnostico({'caida_de_tension': ['MT1'], 'sobretension': ['MT3']}, etiquetas)
    assert parcial['por_causa']['caida_de_tension']['f1'] == pytest.approx(2 / 3)
    assert parcial['por_causa']['conductor_insuficiente']['f1'] == 0.0
    assert parcial['por_causa']['sobretension']['f1'] == 0.0
    assert parcial['f1_medio'] == pytest.approx((2 / 3) / 3)
    assert mp.exactitud_del_diagnostico({}, {})['f1_medio'] == 1.0


def test_114_rf125_una_causa_vacia_en_los_dos_lados_no_cuenta():
    """114:RF-125 — una cabeza multietiqueta devuelve todas las causas, las vacías también: un diagnóstico perfecto sacaba
    0,5 (revisión del 2026-12-07) y ``{'sobretension': []}`` frente a ``{}`` daba 0 mientras ``{}`` frente a ``{}`` daba 1."""
    perfecto = mp.exactitud_del_diagnostico({'caida_de_tension': ['MT1'], 'sobretension': []},
                                            {'caida_de_tension': ['MT1']})
    assert perfecto['f1_medio'] == 1.0 and 'sobretension' not in perfecto['por_causa']
    assert mp.exactitud_del_diagnostico({'sobretension': []}, {})['f1_medio'] == 1.0
    # La causa que el agente no ve sigue contando como cero.
    assert mp.exactitud_del_diagnostico({'sobretension': []}, {'sobretension': ['MT1']})['f1_medio'] == 0.0


def _candidata(codigo, alternativa, ci, *, cumple=True, van_privado=None, problema='P1'):
    indicadores = {'costo_kw': ci / 100.0, 'costo_kwh': None, 'costo_usuario': ci / 10.0, 'costo_km': None}
    privada = {'van': van_privado} if van_privado is not None else None
    return Candidata(codigo, alternativa, problema, cumple, Evaluacion(ci, {'completo': True}, privada, indicadores))


def test_114_rf126_en_con_proyecto_la_recompensa_es_el_criterio_de_seleccion_del_pide():
    """114:RF-126 — la elegida por ``pide_economia.priorizar`` vale 1; otra que cumple, su puntaje frente al de la
    elegida (sobredimensionada si cuesta más); una que no cumple la norma o una ampliación con VAN privado negativo, −1."""
    def candidatas():
        return [_candidata('A', 'bancos', 100.0), _candidata('B', 'cambio_seccion', 400.0),
                _candidata('C', 'nueva_terna', 50.0, cumple=False),
                _candidata('D', 'nuevo_alimentador', 60.0, van_privado=-5.0)]

    assert mp.recompensa_por_criterio_pide(candidatas(), {'P1': 'A'}, {})['por_problema']['P1']['valor'] == 1.0
    b = mp.recompensa_por_criterio_pide(candidatas(), {'P1': 'B'}, {})['por_problema']['P1']
    assert 0.0 < b['valor'] < 1.0 and b['elegida_norma'] == 'A' and 'sobredimensionada' in b['motivo']
    c = mp.recompensa_por_criterio_pide(candidatas(), {'P1': 'C'}, {})['por_problema']['P1']
    assert c['valor'] == -1.0 and 'no cumple la norma' in c['motivo']
    d = mp.recompensa_por_criterio_pide(candidatas(), {'P1': 'D'}, {})['por_problema']['P1']
    assert d['valor'] == -1.0 and 'VAN privado negativo' in d['motivo']
    dos = mp.recompensa_por_criterio_pide(candidatas() + [_candidata('E', 'bancos', 10.0, problema='P2')],
                                          {'P1': 'A', 'P2': 'E'}, {})
    assert dos['media'] == 1.0
    with pytest.raises(ValueError):
        mp.recompensa_por_criterio_pide(candidatas(), {'P2': 'A'}, {})

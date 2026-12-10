"""Spec 114, RF-144 y RF-145: el flujo del PIT que conocen los agentes y la puerta de la propuesta de MADRL. Pasos,
escaleras y propuestas sintéticos: ningún dato de una empresa."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores.flujo_pit_agentes import (
    ETAPAS,
    FlujoPitError,
    admitir_propuesta,
    como_texto,
    estado_del_flujo,
    propuestas_admitidas,
)

MODELO = {'familia': 'madrl_obras', 'version': 'v-prueba'}
PROPUESTA = {'nombre': 'madrl: transformador', 'escalones': ['transformador'], 'origen': 'madrl', 'modelo': MODELO,
             'cambios': [{'accion': 'alta', 'elemento': {'id': 'T-NUEVO', 'tipo': 'trafo2'}}]}


def _proc(**estados):
    base = {'demanda': 'hecho', 'red': 'hecho', 'diagnostico': 'hecho', 'expediente': 'falta'}
    base.update(estados)
    return {'pasos': [{'id': k, 'estado': v, **({'falta': f'falta {k}'} if v != 'hecho' else {})}
                      for k, v in base.items()]}


def _escalera(elegida='transformador', n=3, avisos=()):
    return SimpleNamespace(eleccion={'elegida': elegida, 'ya_cumple': False},
                           candidatas=[{'nombre': str(i)} for i in range(n)], avisos=list(avisos))


def test_114_rf144_las_etapas_del_pit_en_su_orden():
    """114:RF-144 — siete etapas: F-100, .pfd vigente, diagnóstico, alternativas, variaciones, confirmación en
    DIgSILENT y expediente; el texto para el asistente las da en ese orden con lo que hace cada una."""
    assert [e['id'] for e in ETAPAS] == ['f100', 'pfd_vigente', 'diagnostico', 'alternativas', 'variaciones',
                                        'confirmacion', 'expediente']
    texto = como_texto()
    posiciones = [texto.index(e['nombre']) for e in ETAPAS]
    assert posiciones == sorted(posiciones)
    assert 'F-121' in texto and '20xx_P' in texto and 'al menos tres' in texto and 'aplazamiento' in texto


def test_114_rf144_la_etapa_en_curso_es_la_primera_que_falta():
    """114:RF-144 — sin F-100 el flujo está en «f100» y lo dice; con todo hasta la escalera, en las variaciones; con
    la confirmación de DIgSILENT y el expediente, completo. Un expediente sin confirmar no cuenta como hecho."""
    sin_f100 = estado_del_flujo(_proc(demanda='falta'))
    assert sin_f100['actual'] == 'f100' and not sin_f100['completo']
    assert 'falta demanda' in como_texto(sin_f100)
    con_escalera = estado_del_flujo(_proc(), escalera=_escalera())
    assert con_escalera['actual'] == 'variaciones'
    plan = {'elegida': 'transformador', 'casos': {2027: '2027_P'}, 'altas': [{'id': 'T-NUEVO'}]}
    sin_confirmar = estado_del_flujo(_proc(expediente='hecho'), escalera=_escalera(), plan=plan)
    assert sin_confirmar['actual'] == 'confirmacion'
    exp = next(e for e in sin_confirmar['etapas'] if e['id'] == 'expediente')
    assert exp['estado'] == 'listo' and 'sin la confirmación' in exp['falta']
    rechazado = estado_del_flujo(_proc(), escalera=_escalera(), plan=plan,
                                 confirmado={'cumple': False, 'motivo': 'sobrecarga en 2029_P'})
    assert rechazado['actual'] == 'confirmacion'
    assert '2029_P' in next(e for e in rechazado['etapas'] if e['id'] == 'confirmacion')['falta']
    completo = estado_del_flujo(_proc(expediente='hecho'), escalera=_escalera(), plan=plan,
                                confirmado={'cumple': True, 'casos': ['2027_P']})
    assert completo['completo'] and completo['actual'] is None


def test_114_rf144_menos_de_tres_alternativas_queda_en_el_flujo():
    """114:RF-144, RF-147 — el aviso de menos de tres alternativas de la escalera queda en su etapa."""
    aviso = 'la escalera plantea 1 alternativa (escalera) y se piden al menos 3: …'
    flujo = estado_del_flujo(_proc(), escalera=_escalera(n=1, avisos=[aviso]))
    alt = next(e for e in flujo['etapas'] if e['id'] == 'alternativas')
    assert alt['estado'] == 'hecho' and alt['avisos'] == [aviso]


def test_114_rf145_la_propuesta_del_agente_solo_entra_tras_el_diagnostico():
    """114:RF-145 — antes del diagnóstico la propuesta se rechaza nombrando la etapa; sin modelo o sin cambios,
    también; con todo, sale lista para la escalera con su origen y su modelo."""
    with pytest.raises(FlujoPitError, match='diagnóstico'):
        admitir_propuesta(estado_del_flujo(_proc(diagnostico='listo')), PROPUESTA)
    with pytest.raises(FlujoPitError, match='F-100'):
        admitir_propuesta(estado_del_flujo(_proc(demanda='falta')), PROPUESTA)
    flujo = estado_del_flujo(_proc())
    with pytest.raises(FlujoPitError, match='familia y la versión'):
        admitir_propuesta(flujo, {**PROPUESTA, 'modelo': {'familia': 'madrl_obras'}})
    with pytest.raises(FlujoPitError, match='escalones y sus cambios'):
        admitir_propuesta(flujo, {**PROPUESTA, 'cambios': []})
    lista = admitir_propuesta(flujo, PROPUESTA)
    assert lista['origen'] == 'madrl' and lista['modelo'] == MODELO and lista['cambios'] == PROPUESTA['cambios']


def test_114_rf145_la_escalera_avisa_y_sigue_con_la_propuesta_que_no_entra():
    """114:RF-145 — en la escalera, la del agente sin modelo queda fuera con su aviso; la del operador pasa como viene."""
    operador = {'nombre': 'operador: banco', 'escalones': ['banco'], 'cambios': [{'accion': 'alta'}]}
    sin_modelo = {**PROPUESTA, 'nombre': 'madrl sin modelo', 'modelo': None}
    admitidas, avisos = propuestas_admitidas([operador, sin_modelo, PROPUESTA])
    assert [p['nombre'] for p in admitidas] == ['operador: banco', PROPUESTA['nombre']]
    assert len(avisos) == 1 and 'madrl sin modelo' in avisos[0]
    _, antes = propuestas_admitidas([PROPUESTA], estado_del_flujo(_proc(diagnostico='falta')))
    assert antes and 'diagnóstico' in antes[0]

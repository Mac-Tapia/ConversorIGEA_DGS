"""Spec 117: contrato del motor de estudios, estados, compuertas, plan de motores y comparación."""
from __future__ import annotations

import pytest

from convertersmartgrid.dominio import matriz_estudios as mz
from convertersmartgrid.dominio import motor_estudios as me


def _r(motor, barras=(), ramas=(), resumen=None, converge=True, estudio='flujo'):
    return me.ResultadoEstudio(estudio=estudio, motor=motor, converge=converge, barras=list(barras),
                               ramas=list(ramas), resumen=dict(resumen or {}))


# --- contrato y estados -------------------------------------------------------------------------------------------

def test_contrato_resultado_ida_y_vuelta():
    """117:RF-1, RF-25: el resultado se guarda y se relee igual, con su evidencia."""
    r = _r('pgm', [{'id': 'B1', 'fase': 'A', 'v_pu': 0.98}], [{'id': 'L1', 'fase': 'A', 'i_ka': 0.1}],
           {'cabecera_kw': 1000.0})
    r.version, r.evidencia = '1.13.218', {'huella_modelo': 'abc'}
    assert me.ResultadoEstudio.de_dict(r.a_dict()) == r


def test_estados_cada_estudio_de_la_matriz_declara_su_estado_abierto():
    """117:RF-2: todo estudio de la matriz tiene su estado en el motor abierto, y la matriz dice lo mismo."""
    assert set(mz.ESTUDIOS) <= set(me.ESTADO_ABIERTO)
    for clave, (_nombre, celdas) in mz.ESTUDIOS.items():
        estado, celda = me.ESTADO_ABIERTO[clave], celdas['abierto']
        if estado.madurez == 'no_disponible':
            assert isinstance(celda, mz.NoDisponible), clave
            assert celda.motivo == estado.motivo, clave
        else:
            assert isinstance(celda, mz.Evidencia), clave
            assert '117' in celda.specs, clave


def test_estados_no_disponible_lleva_motivo_y_disponible_lleva_motor():
    """117:RF-2: un estado sin motivo o sin motor no se admite."""
    with pytest.raises(ValueError):
        me.EstadoAbierto('no_disponible')
    with pytest.raises(ValueError):
        me.EstadoAbierto('implementado')
    with pytest.raises(ValueError):
        me.EstadoAbierto('terminado', ('pgm',))


def test_estados_lo_que_nunca_calcula_el_abierto_tiene_motivo():
    """117:RF-21: armónicos sin fuentes, RMS, EMT, tierra y arco: no disponibles con motivo."""
    assert me.ESTADO_ABIERTO['armonicos'].madurez == 'no_disponible'
    assert {'dinamica_rms', 'emt', 'puesta_a_tierra', 'arco_electrico'} == set(me.NUNCA_EN_ABIERTO)
    assert all(me.NUNCA_EN_ABIERTO.values())


def test_estados_los_motores_preferidos_existen_y_calculan_el_estudio():
    """117:RF-3: cada motor citado por un estudio existe y declara ese estudio en su capacidad."""
    for clave, estado in me.ESTADO_ABIERTO.items():
        for motor in estado.motores:
            assert motor in me.CAPACIDADES, (clave, motor)
            assert clave in me.CAPACIDADES[motor].estudios, (clave, motor)


# --- compuertas y elección --------------------------------------------------------------------------------------

def test_compuertas_flujo_desequilibrado_no_va_por_secuencia_positiva():
    """117:RF-4: un motor sin desequilibrio no resuelve un flujo por fases."""
    solo_pos = me.CapacidadMotor('zbus', False, frozenset({'flujo', 'flujo_desequilibrado'}))
    p = me.PedidoEstudio('flujo_desequilibrado', 'Sin proyecto')
    assert 'secuencia positiva' in me.compuerta(p, solo_pos, tiene_secuencia_cero=True)


def test_compuertas_falla_a_tierra_sin_homopolar_no_se_degrada():
    """117:RF-4: una falla monofásica sin Z0 se bloquea, no se calcula como trifásica."""
    p = me.PedidoEstudio('cortocircuito', 'Sin proyecto', fallas=('3F', '1FT'))
    con_tierra = me.CapacidadMotor('x', True, frozenset({'cortocircuito'}), falla_a_tierra=True)
    motivo = me.compuerta(p, con_tierra, tiene_secuencia_cero=False)
    assert motivo and 'homopolar' in motivo and '1FT' in motivo
    assert me.compuerta(p, con_tierra, tiene_secuencia_cero=True) is None
    # El pandapower de hoy solo da la trifásica (107:RF-61): una falla a tierra se bloquea aunque haya Z0.
    assert 'fallas a tierra' in me.compuerta(p, me.CAPACIDADES['pandapower'], tiene_secuencia_cero=True)
    solo_3f = me.PedidoEstudio('cortocircuito', 'Sin proyecto', fallas=('3F',))
    assert me.compuerta(solo_3f, me.CAPACIDADES['pandapower'], tiene_secuencia_cero=False) is None


def test_compuertas_elegir_motor_por_capacidad_y_disponibilidad():
    """117:RF-3: el primer motor instalado por preferencia; ninguno → FueraDeAlcance con los motivos."""
    p = me.PedidoEstudio('flujo_desequilibrado', 'Sin proyecto')
    assert me.elegir_motor(p, {'pgm', 'pandapower'}, tiene_secuencia_cero=True) == 'pgm'
    assert me.elegir_motor(p, {'opendss'}, tiene_secuencia_cero=True) == 'opendss'
    with pytest.raises(me.FueraDeAlcance, match='no está instalado'):
        me.elegir_motor(p, set(), tiene_secuencia_cero=True)
    with pytest.raises(me.FueraDeAlcance, match='Sin fuentes armónicas'):
        me.elegir_motor(me.PedidoEstudio('armonicos', 'Sin proyecto'), {'pgm'}, tiene_secuencia_cero=True)


# --- plan de motores y entrega -----------------------------------------------------------------------------------

def test_paralelo_con_digsilent_corren_los_dos_y_sin_el_solo_el_abierto():
    """117:RF-5, RF-7."""
    assert me.plan_de_motores('flujo', digsilent_disponible=True, digsilent_implementa=True) == ('digsilent', 'abierto')
    assert me.plan_de_motores('flujo', digsilent_disponible=False, digsilent_implementa=True) == ('abierto',)
    assert me.plan_de_motores('armonicos', digsilent_disponible=True, digsilent_implementa=True) == ('digsilent',)
    assert me.plan_de_motores('armonicos', digsilent_disponible=False, digsilent_implementa=True) == ()


def test_paralelo_fallo_de_uno_no_tira_el_otro():
    """117:RF-8: gana el que converge, DIgSILENT si convergen los dos; el fallo queda anotado."""
    pf, ab = _r('digsilent'), _r('abierto', converge=False)
    ab.diagnosticos = ['no converge en 40 iteraciones']
    entregado, notas = me.resultado_entregado({'digsilent': pf, 'abierto': ab})
    assert entregado is pf and 'no converge' in notas[0]
    entregado, notas = me.resultado_entregado({'digsilent': None, 'abierto': _r('abierto')})
    assert entregado.motor == 'abierto' and 'sin resultado' in notas[0]
    entregado, _ = me.resultado_entregado({'digsilent': _r('digsilent'), 'abierto': _r('abierto')})
    assert entregado.motor == 'digsilent'


# --- comparación --------------------------------------------------------------------------------------------------

def test_comparacion_por_barra_y_fase_con_tolerancia():
    """117:RF-6: máximo y RMSE de ΔV por barra y fase, ΔI relativo y potencias, contra la tolerancia."""
    a = _r('abierto', [{'id': 'B1', 'fase': 'A', 'v_pu': 0.980}, {'id': 'B1', 'fase': 'B', 'v_pu': 0.990},
                       {'id': 'B2', 'fase': 'A', 'v_pu': 0.95}],
           [{'id': 'L1', 'fase': 'A', 'i_ka': 0.102}], {'cabecera_kw': 1010.0, 'perdidas_kw': 20.0})
    b = _r('digsilent', [{'id': 'B1', 'fase': 'A', 'v_pu': 0.984}, {'id': 'B1', 'fase': 'B', 'v_pu': 0.990}],
           [{'id': 'L1', 'fase': 'A', 'i_ka': 0.100}], {'cabecera_kw': 1000.0, 'perdidas_kw': 20.0})
    c = me.comparar(a, b, me.Tolerancia(dv_pu=0.01, di_rel=0.05, dp_rel=0.02))
    assert c['barras_comunes'] == 2 and c['cobertura'] == pytest.approx(2 / 3)
    assert c['max_dv_pu'] == pytest.approx(0.004)
    assert c['rmse_dv_pu'] == pytest.approx((0.004 ** 2 / 2) ** 0.5)
    assert c['max_di_rel'] == pytest.approx(0.02)
    assert c['resumen']['cabecera_kw']['diferencia'] == pytest.approx(10.0)
    assert c['dentro_de_tolerancia'] is True
    c2 = me.comparar(a, b, me.Tolerancia(dv_pu=0.001))
    assert c2['dentro_de_tolerancia'] is False and 'tensión' in c2['fuera'][0]


def test_comparacion_un_motor_no_se_valida_consigo_mismo():
    """117:RF-9."""
    with pytest.raises(ValueError, match='consigo mismo'):
        me.comparar(_r('abierto'), _r('abierto'))


def test_comparacion_tolerancia_del_perfil_por_estudio():
    """117:RF-6: la tolerancia sale del perfil, por estudio y con un comodín."""
    perfil = {'motor_abierto': {'tolerancias': {'*': {'dv_pu': 0.02}, 'cortocircuito': {'di_rel': 0.1}}}}
    t = me.tolerancia_de_perfil(perfil, 'cortocircuito')
    assert (t.dv_pu, t.di_rel, t.dp_rel) == (0.02, 0.1, 0.02)
    assert me.tolerancia_de_perfil(None, 'flujo') == me.Tolerancia()

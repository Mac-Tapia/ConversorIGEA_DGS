"""N-1 con el motor abierto como restricción de los agentes (114:RF-119, T53; 117:RF-15).

Red sintética de ``masac_entorno.red_sintetica``: una SET con dos alimentadores unidos en su cola por una maniobra
abierta de respaldo. Datos inventados, ningún nombre de distribuidora."""
from __future__ import annotations

import copy

import numpy as np
import pytest

from convertersmartgrid.adaptadores.digital_twin.oraculo import muestra
from convertersmartgrid.adaptadores.madrl_obras import (
    Lagrange,
    ParametrosObras,
    cargas_de_rama,
    evaluar_flujo,
    vara_de,
)
from convertersmartgrid.adaptadores.masac_entorno import MotorAbierto, red_sintetica
from convertersmartgrid.adaptadores.n1_motor_abierto import (
    EstudioN1Abierto,
    N1Error,
    cargas_de_transformadores,
    contingencias_de,
    escudo_n1,
    estudio_n1,
    penalidad_n1,
)

P = ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                    costo_banco=1.0)


def _red(carga_mw: float = 0.3, **kw):
    # Dos alimentadores de seis barras; ``S0T0F1ENL`` (abierta) une la cola de los dos.
    tam = {'sistemas': 1, 'sets': 1, 'alimentadores': 2, 'barras': 6} | kw
    return red_sintetica(1, carga_mw=carga_mw, **tam)


def _rama(g, nombre):
    return next(r for r in g['ramas'] if r['id'] == nombre)


def _flujo(g):
    r = MotorAbierto().predecir(g)
    return muestra(g), np.asarray(r['v']), np.asarray(r['theta'])


class _Contador:
    """El evaluador del entorno, contando las veces que se le pide un flujo: el N-1 no resuelve por su cuenta."""

    def __init__(self) -> None:
        self.motor, self.llamadas = MotorAbierto(), 0

    def predecir(self, grafo):
        self.llamadas += 1
        return self.motor.predecir(grafo)


def test_114_rf119_contingencias_son_ramas_en_servicio_y_fuentes():
    """114:RF-119 (117:RF-15): cada rama cerrada es una contingencia, y cada fuente, con su prefijo; la maniobra
    abierta, no."""
    g = _red()
    todas = contingencias_de(g)
    assert 'S0T0F1ENL' not in todas and 'fuente:S0' in todas
    assert todas == sorted([str(r['id']) for r in g['ramas'] if r['cerrada']] + ['fuente:S0'])
    assert contingencias_de(g, clases={'ElmTr2'}, fuentes=False) == ['S0T0TR']
    assert 'fuente:S0' not in contingencias_de(g, excluir={'fuente:S0'})


def test_114_rf119_una_contingencia_se_cubre_con_la_maniobra_de_respaldo_y_otra_no():
    """114:RF-119: el último tramo de un alimentador se recupera cerrando la maniobra de respaldo y no empeora nada;
    el transformador de la única SET no tiene respaldo y toda su demanda queda sin servir."""
    e = estudio_n1(_red(), P, ramas=['S0T0F1L4', 'S0T0TR'])
    cola, trafo = e.contingencias
    assert cola.rama == 'S0T0F1L4' and cola.respaldo == ('S0T0F1ENL',)
    assert cola.cubierta and cola.sin_alimentar == () and cola.sin_servir_mw == 0
    assert trafo.respaldo == () and not trafo.cubierta
    assert trafo.sin_servir_mw == pytest.approx(12 * 0.3 - 2 * 0.3)   # todas las barras con carga (N0 sin carga)
    assert 'S0T0F0N5' in trafo.sin_alimentar
    m = e.medida()
    assert m.contingencias == 2 and m.no_cubiertas == ('S0T0TR',) and m.n1 == 0.5 and not m.cumple
    assert m.sin_servir_mw == pytest.approx(trafo.sin_servir_mw)   # la peor, no la suma


def test_114_rf119_respaldo_con_violaciones_no_cubre():
    """114:RF-119: cerrar el respaldo tras perder la cabecera de un alimentador lo recupera todo, pero el otro no
    aguanta la carga: la subtensión empeora frente al caso intacto y la contingencia no queda cubierta."""
    c = estudio_n1(_red(), P, ramas=['S0T0F1L0']).contingencias[0]
    assert c.respaldo == ('S0T0F1ENL',) and c.sin_servir_mw == 0
    assert c.incremento.subtension > 0 and not c.cubierta


def test_114_rf119_la_rama_en_falta_no_es_su_propio_respaldo():
    """114:RF-119: si la contingencia es una maniobra (la cabecera), el respaldo es otra; no se vuelve a cerrar ella."""
    c = estudio_n1(_red(), P, ramas=['S0T0F1CAB']).contingencias[0]
    assert 'S0T0F1CAB' not in c.respaldo and c.respaldo == ('S0T0F1ENL',)


def test_114_rf119_solo_respaldo_en_interruptor_o_seccionador_y_sin_tocar_lo_del_operador():
    """114:RF-119 con 114:RF-111 y RF-9: un fusible no es respaldo, ni una maniobra que cambió el operador."""
    g = _red()
    enl = _rama(g, 'S0T0F1ENL')
    enl['uso'] = 'fus'
    c = estudio_n1(g, P, ramas=['S0T0F1L4']).contingencias[0]
    assert c.respaldo == () and c.sin_servir_mw == pytest.approx(0.3)
    enl.pop('uso')
    enl['operador'] = True
    assert estudio_n1(g, P, ramas=['S0T0F1L4']).contingencias[0].respaldo == ()
    enl.pop('operador')
    assert estudio_n1(g, P, ramas=['S0T0F1L4'], protegidos={'S0T0F1ENL'}).contingencias[0].respaldo == ()


def test_114_rf119_una_isla_del_caso_intacto_no_es_de_ninguna_contingencia():
    """114:RF-119: un alimentador que el caso intacto ya deja sin fuente (su cabecera abierta) no entra en el N-1: no
    se le busca respaldo ni su demanda cuenta como sin servir en una contingencia del otro alimentador."""
    g = _red()
    _rama(g, 'S0T0F1CAB')['cerrada'] = False
    e = estudio_n1(g, P, ramas=['S0T0F0L4', 'S0T0F0L0'])
    cabecera, cola = e.contingencias                          # en orden de su nombre
    # La cola de F0 no tiene respaldo vivo (la maniobra lleva a F1, sin fuente): solo su barra queda sin servir.
    assert cola.respaldo == () and cola.sin_servir_mw == pytest.approx(0.3) and cola.sin_alimentar == ('S0T0F0N5',)
    assert cabecera.respaldo == () and cabecera.sin_servir_mw == pytest.approx(5 * 0.3)
    assert not any(n.startswith('S0T0F1') for c in e.contingencias for n in c.sin_alimentar)


def test_114_rf119_lo_que_ya_estaba_fuera_no_se_cobra_en_cada_contingencia_y_no_cambia_con_el_tamano():
    """114:RF-119: con la vara del entorno en máxima y una red que ya parte con subtensión en otra SET, una contingencia
    bien recuperada queda cubierta (la subtensión previa sigue en su evaluación, no en su incremento), y la medida es la
    de la peor contingencia: con dos sistemas iguales sale la misma que con uno, aunque tenga el doble de
    contingencias."""
    medidas = []
    for sistemas in (1, 2):
        g = _red(0.05, sets=2, sistemas=sistemas)
        for nombre, nodo in g['nodos'].items():
            if 'T1F' in nombre:                                  # la segunda SET de cada sistema, cargada de más
                nodo['p_mw'], nodo['q_mvar'] = nodo['p_mw'] * 12, nodo['q_mvar'] * 12
        vara = vara_de(*_flujo(g), P, 'maxima')
        estudio = EstudioN1Abierto(g, P, vara=vara)
        assert estudio.base.subtension > 0                       # el caso intacto ya está fuera de la norma
        cola = estudio.contingencia('S0T0F1L4')
        assert cola.respaldo == ('S0T0F1ENL',) and cola.evaluacion.subtension > 0 and cola.cubierta
        medidas.append(estudio.correr().medida())
    uno, dos = medidas
    assert dos.contingencias == 2 * uno.contingencias
    # El flujo de la red más grande converge a su propia tolerancia: igual hasta la cuarta cifra, no al bit.
    assert dos.subtension == pytest.approx(uno.subtension, rel=1e-4)
    assert dos.sin_servir_mw == pytest.approx(uno.sin_servir_mw)
    assert dos.n1 == pytest.approx(uno.n1)


def test_114_rf119_transformadores_en_paralelo_reparten_y_el_n1_mide_su_sobrecarga():
    """114:RF-119 (117:RF-15): dos transformadores en paralelo al 70 % cada uno; al perder uno, el otro queda al 140 %
    y la contingencia no queda cubierta. En el caso intacto ninguno sale sobrecargado (el árbol de ``cargas_de_rama``
    ponía toda la corriente en uno)."""
    g = _red()
    segundo = copy.deepcopy(_rama(g, 'S0T0TR'))
    segundo['id'] = 'S0T0TR2'
    g['ramas'].append(segundo)
    for nombre in ('S0T0TR', 'S0T0TR2'):
        _rama(g, nombre)['inom_ka'] = 0.025
    m, v, th = _flujo(g)
    arbol = cargas_de_rama(m, v, th)
    assert max(arbol.get('S0T0TR', 0.0), arbol.get('S0T0TR2', 0.0)) > 100   # el árbol: uno con todo, otro nada
    reparto = cargas_de_transformadores(m, v, th)
    assert reparto['S0T0TR'] == pytest.approx(reparto['S0T0TR2']) and reparto['S0T0TR'] < 100
    for c in estudio_n1(g, P, ramas=['S0T0TR', 'S0T0TR2']).contingencias:
        assert c.sin_servir_mw == 0 and c.sobrecarga_trafos > 0
        assert c.incremento.sobrecarga == pytest.approx(c.sobrecarga_trafos) and not c.cubierta


def test_114_rf119_contingencia_de_una_fuente_con_transferencia_por_maniobra():
    """114:RF-119 (117:RF-15): dos SET con su fuente cada una, enlazadas por una maniobra abierta. Al perder una fuente,
    su SET se recupera cerrando el enlace entre SET; sin el enlace, toda su demanda queda sin servir."""
    g = _red(0.05, sets=2)
    g['nodos']['S9'] = {'kv': 60.0, 'fuente': True, 'v_pu': 1.0}
    _rama(g, 'S0T1LT')['desde'] = 'S9'
    assert {'fuente:S0', 'fuente:S9'} <= set(contingencias_de(g))
    c = estudio_n1(g, P, ramas=['fuente:S0']).contingencias[0]
    assert c.elemento == 'fuente:S0' and c.respaldo == ('S0T1ENLSET',) and c.sin_servir_mw == 0
    _rama(g, 'S0T1ENLSET')['uso'] = 'fus'
    sin = estudio_n1(g, P, ramas=['fuente:S0']).contingencias[0]
    assert sin.respaldo == () and sin.sin_servir_mw == pytest.approx(2 * 5 * 0.05) and not sin.cubierta
    with pytest.raises(N1Error, match='fuente'):
        EstudioN1Abierto(g, P).contingencia('fuente:S0T0A')


def test_114_rf119_escudo_rechaza_la_accion_que_rompe_el_n1_y_admite_la_que_no():
    """114:RF-119: el escudo compara el N-1 antes y después de la acción. Una carga nueva en la cola de un alimentador
    hace que contingencias antes cubiertas queden con violaciones: se rechaza con su motivo. Una transferencia que no
    deja más contingencias sin cubrir se admite."""
    antes = _red(0.05)
    despues = _red(0.05)
    despues['nodos']['S0T0F0N5']['p_mw'] += 1.5
    no = escudo_n1(antes, despues, P)
    assert not no.admitida and 'sin cubrir' in no.motivo
    assert len(no.despues.no_cubiertas) > len(no.antes.no_cubiertas)
    transferencia = _red(0.05)
    _rama(transferencia, 'S0T0F1ENL')['cerrada'] = True
    _rama(transferencia, 'S0T0F1SEC')['cerrada'] = False
    si = escudo_n1(antes, transferencia, P)
    assert si.admitida and si.motivo is None


def test_114_rf119_usa_el_flujo_del_evaluador_y_la_vara_del_caso_intacto():
    """114:RF-119: no hay flujo propio: cada medida pasa por el evaluador dado, y la vara es ``vara_de`` del caso
    intacto (nada peor que en el caso N), con lo que la violación coincide con ``evaluar_flujo`` sobre la misma red."""
    g = _red()
    contador = _Contador()
    estudio = EstudioN1Abierto(g, P, evaluador=contador)
    assert contador.llamadas == 1
    vara = vara_de(*_flujo(g), P, 'valle')
    assert dict(estudio.vara.piso) == dict(vara.piso) and dict(estudio.vara.tope_carga) == dict(vara.tope_carga)
    c = estudio.contingencia('S0T0F1L0')
    assert contador.llamadas > 1
    g2 = copy.deepcopy(g)
    _rama(g2, 'S0T0F1L0')['cerrada'] = False
    _rama(g2, 'S0T0F1ENL')['cerrada'] = True
    m2, v2, th2 = _flujo(g2)
    esperado = evaluar_flujo(m2, v2, th2, P, None, vara)[0]
    assert c.evaluacion.subtension == pytest.approx(esperado.subtension)


def test_114_rf119_medida_para_el_lagrangiano():
    """114:RF-119: la medida tiene los nombres de ``Evaluacion`` para los multiplicadores de ``Lagrange`` y los suyos
    (``n1``, ``sin_servir_mw``); un multiplicador sin medida es un error."""
    m = estudio_n1(_red(), P, ramas=['S0T0F1L0', 'S0T0F1L4', 'S0T0TR']).medida()
    lag = Lagrange()
    assert penalidad_n1(lag, m) == pytest.approx(m.subtension + m.sobretension + m.sobrecarga)
    propio = Lagrange(multiplicadores={'n1': 2.0, 'sin_servir_mw': 0.5})
    assert penalidad_n1(propio, m) == pytest.approx(2.0 * m.n1 + 0.5 * m.sin_servir_mw)
    propio.actualizar(m)   # el multiplicador sube mientras se incumple
    assert propio.multiplicadores['n1'] > 2.0
    with pytest.raises(N1Error):
        penalidad_n1(Lagrange(multiplicadores={'otra': 1.0}), m)


def test_114_rf119_determinista_y_sin_tocar_la_red():
    """114:RF-119: la misma red da el mismo estudio, y la red de entrada no cambia."""
    g = _red()
    antes = copy.deepcopy(g)
    a = estudio_n1(g, P).como_dict()
    b = estudio_n1(g, P).como_dict()
    assert a == b and g == antes
    assert a['medida']['contingencias'] == len(contingencias_de(g))


def test_114_rf119_errores_claros():
    """114:RF-119: una rama abierta o inexistente no es contingencia; una red sin fuente no tiene N-1."""
    g = _red()
    estudio = EstudioN1Abierto(g, P)
    with pytest.raises(N1Error, match='ya está abierta'):
        estudio.contingencia('S0T0F1ENL')
    with pytest.raises(N1Error, match='no está'):
        estudio.contingencia('NINGUNA')
    sin_fuente = {'nodos': {n: {k: v for k, v in d.items() if k != 'fuente'} for n, d in g['nodos'].items()},
                  'ramas': g['ramas']}
    with pytest.raises(N1Error, match='fuente'):
        EstudioN1Abierto(sin_fuente, P)

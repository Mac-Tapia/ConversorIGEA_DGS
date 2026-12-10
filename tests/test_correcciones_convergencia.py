"""Spec 114 (RF-110, regla 'flujo_que_converge'): un flujo que no converge es un error que el conversor corrige, y sus
correcciones son las demostraciones de los agentes.

Usuario (2026-12-07): «si no converge es error, debes corregir el conversor; los MADRL deben aprender a corregir». Las
redes y los informes de estas pruebas son sintéticos.
"""
from __future__ import annotations

import pytest

from convertersmartgrid.adaptadores import coordinacion_agentes as ca
from convertersmartgrid.adaptadores import correcciones_convergencia as cc
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import (
    EntornoAgente,
    MotorAbierto,
    ParametrosAgente,
    red_sintetica,
)
from convertersmartgrid.adaptadores.oraculo import CorreccionOraculo
from convertersmartgrid.dominio import reglas_conversor as rc
from convertersmartgrid.dominio.sed_potencia import CorreccionDemanda

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)


def _p() -> ParametrosAgente:
    return ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4,
                            paso_consigna_pu=0.01)


def _red():
    return red_sintetica(7, sistemas=1, sets=1, alimentadores=2, barras=7, carga_mw=0.4)


class _NoConverge:
    """El motor abierto, pero diciendo que el flujo no convergió: el caso que el conversor ya no acepta."""

    def predecir(self, grafo):
        return {**MotorAbierto().predecir(grafo), 'convergio': False}


def test_114_rf110_la_regla_flujo_que_converge_esta_en_el_registro_y_descarta_el_episodio():
    """114:RF-110 — 'flujo_que_converge': está en el registro con su cita (057, 101) y en el ámbito episodio; un episodio
    que no converge no entrena como bueno, por cualquiera de sus tres señales; sin señal se admite."""
    r = rc.regla('flujo_que_converge')
    assert r.ambito == 'episodio' and '057:RF-1' in r.cita and '101:RF-1' in r.cita
    assert r in [x for x in rc.REGLAS if x.ambito == 'episodio']
    for ep in ({'convergio': False}, {'flujo': {'estado': 'no_converge'}}, {'status': 'NO_CONVERGE'}):
        ok, motivos = rc.episodio_admitido(ep)
        assert not ok and any('no converge' in m for m in motivos), ep
    assert rc.episodio_admitido({'convergio': True})[0]
    assert rc.episodio_admitido({'flujo': {'estado': 'converge'}, 'status': 'VALIDO'})[0]
    assert rc.episodio_admitido({})[0]


def test_114_rf110_los_transformadores_de_la_101_son_demostraciones():
    """114:RF-110, 101:RF-1 a RF-9 — cada transformador cambiado por ronda. La última ronda de cada alimentador se juzga
    con la convergencia de su informe final, no con «quedó bien»; las anteriores y las que no tienen informe quedan sin
    dato y nunca como ejemplo bueno."""
    fila = {'sed': 'SED1', 'antes_kva': 50, 'antes_unidades': 1, 'kva': 160, 'unidades': 1}
    resultado = {
        'informes': [{'feeder': 'F1', 'status': 'VALIDO', 'cuadrado': True}, {'feeder': 'F2', 'status': 'NO_CONVERGE'}],
        'transformadores_automaticos': [
            {'ronda': 1, 'cambios': {'F2': [dict(fila, sed='SED2')], 'F1': [fila]}},
            {'ronda': 2, 'cambios': {'F2': [dict(fila, sed='SED2', antes_kva=160, kva=250)]}}]}
    ds = cc.desde_transformadores(resultado)
    # Otra ronda no dice que la anterior no convergiera: la abre cualquier informe mal del lote (cambios_automaticos).
    assert [(d.alimentador, d.correccion['ronda'], d.convergio_despues) for d in ds] == [
        ('F1', 1, True), ('F2', 1, None), ('F2', 2, False)]
    assert ds[0].antes['kva'] == 50 and ds[0].correccion['kva'] == 160 and ds[0].cita == '101:RF-1'
    eps = [d.como_episodio() for d in ds]
    assert [e['ejemplo'] for e in eps] == ['bueno', 'sin_dato', 'negativo']
    assert all(e['regla'] == 'flujo_que_converge' and e['reglas'] == rc.huella() for e in eps)
    assert cc.desde_transformadores({'informes': []}) == []

    # Convergió sin cuadrar: converge, y el cuadre va aparte; nunca «su flujo no converge».
    sin_cuadrar = cc.desde_transformadores({'informes': [{'feeder': 'F1', 'status': 'VALIDO', 'cuadrado': False}],
                                            'transformadores_automaticos': [{'ronda': 1, 'cambios': {'F1': [fila]}}]})
    (d,) = sin_cuadrar
    assert d.convergio_despues is True and d.extra['quedo_bien'] is False
    assert not any('no converge' in m for m in d.como_episodio()['motivos'])
    assert cc.convergio_de_informe({'status': 'VIOLACION_FISICA'}) is True
    assert cc.convergio_de_informe({'status': 'FALLO_VALIDACION_NATIVA'}) is None
    assert cc.convergio_de_informe({'feeder': 'F1', 'load_flow': {'return_code': 1}}) is False

    # Sin informe final no se sabe: no es un ejemplo bueno.
    (sin_informe,) = cc.desde_transformadores({'transformadores_automaticos': [
        {'ronda': 1, 'cambios': {'F1': [{'sed': 'S1', 'antes_kva': 50, 'kva': 160}]}}]})
    assert sin_informe.convergio_despues is None and sin_informe.como_episodio()['ejemplo'] != 'bueno'


def test_114_rf110_la_correccion_del_oraculo_de_la_057_es_una_demostracion():
    """114:RF-110, 057:RF-1 a RF-4 — la corrección del oráculo, como objeto o como ``demanda_corregida`` del informe de
    reglas; si no hizo falta corregir (sin calcular, o convergido sin SED cambiadas), no hay demostración."""
    cambio = CorreccionDemanda('SED1', 100.0, 300.0, 240.0, 'reducción por igual', 60.0, 48.0)
    obj = CorreccionOraculo(convergio=True, factor=0.8, cambios=[cambio], regla='por_igual')
    (d,) = cc.desde_oraculo('F1', obj)
    assert d.correccion['regla'] == 'por_igual' and d.correccion['factor'] == 0.8 and d.convergio_despues is True
    assert d.correccion['sed'] == 1 and d.como_episodio()['ejemplo'] == 'bueno'
    assert cc.desde_oraculo('F1', CorreccionOraculo()) == []
    # Lo que devuelve ``corregir_para_converger`` si el flujo ya convergía y solo había SED de relleno.
    assert cc.desde_oraculo('F1', CorreccionOraculo(convergio=True)) == []
    assert cc.desde_oraculo('F1', {'convergio': True, 'factor': None, 'sed': 0}) == []
    informes = [{'feeder': 'F2', 'demanda_corregida': {'convergio': False, 'factor': None, 'sed': 0,
                                                       'motivo': 'la causa no es la demanda'}},
                {'feeder': 'F3'}]
    (d2,) = cc.desde_informes_de_reglas(informes)
    assert d2.alimentador == 'F2' and d2.convergio_despues is False
    assert d2.como_episodio()['ejemplo'] == 'negativo'


def test_114_rf110_el_historial_de_digsilent_da_la_demanda_reducida_que_convergio():
    """114:RF-110, 078:RF-7, 015:RF-38 — el intento que no converge y el siguiente del conversor (la demanda reducida),
    leídos con ``estado_flujo``."""
    informe = {'load_flow': {'requested': True, 'ajuste_de_cargas': {
        'factor': 0.9, 'final_load_flow': {'return_code': 0, 'ldf_valid': True},
        'intentos': [{'factor': 1.0, 'converge': False}, {'factor': 0.9, 'converge': True}]}}}
    (d,) = cc.desde_digsilent('F1', informe)
    assert d.antes['converge'] is False and d.correccion['factor'] == 0.9 and d.convergio_despues is True
    assert cc.desde_digsilent('F1', {'load_flow': {'return_code': 0, 'ldf_valid': True}}) == []

    # El bucle y el ajuste encadenados: el paso del último intento del bucle a la demanda al 100 % no cambia nada.
    encadenado = {'load_flow_loop': {'attempts': [{'attempt': 1, 'intent': 'base', 'load_flow': {'pass': False}}]},
                  'load_flow': {'ajuste_de_cargas': {'intentos': [{'factor': 1.0, 'converge': False},
                                                                  {'factor': 0.9, 'converge': True}]}}}
    (d,) = cc.desde_digsilent('F1', encadenado)
    assert d.correccion['factor'] == 0.9 and d.convergio_despues is True

    # Un intento del bucle sin dato: no es un ejemplo bueno.
    (s,) = cc.desde_digsilent('F1', {'load_flow_loop': {'attempts': [
        {'attempt': 1, 'intent': 'base', 'load_flow': {'pass': False}},
        {'attempt': 2, 'intent': 'otra', 'load_flow': {}}]}})
    assert s.convergio_despues is None and s.como_episodio()['ejemplo'] != 'bueno'


def test_114_rf110_las_demostraciones_de_una_corrida_en_orden_fijo():
    """114:RF-110 — determinismo: la misma corrida da la misma lista, ordenada por origen y alimentador."""
    kwargs = {
        'resultado_calibracion': {'informes': [{'feeder': 'F1', 'cuadrado': True}],
                                  'transformadores_automaticos': [{'ronda': 1, 'cambios': {'F1': [{'sed': 'S'}]}}]},
        'informes_de_reglas': [{'feeder': 'F9', 'demanda_corregida': {'convergio': True, 'factor': 0.5, 'sed': 1}}],
        'informes_digsilent': {'F2': {'load_flow': {'ajuste_de_cargas': {'intentos': [
            {'factor': 1.0, 'converge': False}, {'factor': 0.8, 'converge': False}]}}}}}
    a, b = cc.demostraciones(**kwargs), cc.demostraciones(**kwargs)
    assert a == b
    assert [e['origen'] for e in a] == ['oraculo', 'transformadores', 'digsilent']
    assert a[-1]['ejemplo'] == 'negativo'


def test_114_rf110_la_calibracion_de_la_web_guarda_sus_correcciones_como_demostraciones(tmp_path, monkeypatch):
    """114:RF-110, 114:RF-45 — al terminar la calibración (``services.AL_TERMINAR_CALIBRACION``, que apunta la API del
    agente), los transformadores cambiados y los intentos del flujo quedan en el almacén de episodios con la fuente del
    proyecto, una sola vez; sin el contexto firmado se dice y la calibración sigue."""
    import inspect
    from types import SimpleNamespace

    from apoyo import contexto_nativo

    from convertersmartgrid.presentacion.web import agente_sombra, services
    from convertersmartgrid.presentacion.web.agente_sombra_api import registrar_rutas_agente

    monkeypatch.setenv('CSG_AGENTE_DATA', str(tmp_path / 'agente'))
    registrar_rutas_agente(SimpleNamespace(post=lambda *a, **k: (lambda f: f), get=lambda *a, **k: (lambda f: f)),
                           ws_or_404=None, submit=None)
    assert agente_sombra.guardar_demostraciones in services.AL_TERMINAR_CALIBRACION
    assert 'for avisar in AL_TERMINAR_CALIBRACION' in inspect.getsource(services.ajuste_ejecutar)
    fila = {'sed': 'SED1', 'antes_kva': 50, 'antes_unidades': 1, 'kva': 160, 'unidades': 1}
    resultado = {'informes': [{'feeder': 'F1', 'status': 'VALIDO', 'cuadrado': True, 'load_flow': {
        'ajuste_de_cargas': {'intentos': [{'factor': 1.0, 'converge': False}, {'factor': 0.9, 'converge': True}]}}}],
        'transformadores_automaticos': [{'ronda': 1, 'cambios': {'F1': [fila]}}]}
    monkeypatch.setattr(services, 'native_action_context',
                        lambda _ws, p, f, a: {**contexto_nativo(p, f, a),
                                              'source': {'source_mode': 'txt', 'source_fingerprint': 'f' * 64}})
    log: list[str] = []
    ctx = SimpleNamespace(log=log.append)
    r = agente_sombra.guardar_demostraciones(None, ctx, 'P', resultado)
    # Una corrección que convergió (ejemplo bueno) y otra que no (ejemplo malo): las dos enseñan.
    assert r == {'guardadas': 2, 'demostraciones': 2, 'buenas': 1}, log
    eps = ca.AlmacenEpisodios(agente_sombra.raiz_agente() / 'episodios').episodios(tipo='demostracion_convergencia')
    assert {e['origen'] for e in eps} == {'transformadores', 'digsilent'}
    assert all(e['schema'] == ca.ESQUEMA_EPISODIO and e['proyecto'] == 'P' and e['procedencia'] for e in eps)
    assert agente_sombra.guardar_demostraciones(None, ctx, 'P', resultado)['guardadas'] == 0, 'la misma, una vez'
    monkeypatch.setattr(services, 'native_action_context', lambda *_: {})
    assert agente_sombra.guardar_demostraciones(None, ctx, 'P', resultado) is None
    assert 'la calibración sigue' in log[-1]
    with pytest.raises(ca.CoordinacionError):
        ca.episodio_de_demostracion({'tipo': 'obras'}, proyecto='P', separacion={})


def test_114_rf110_la_penalidad_de_no_convergencia_se_activa_y_apagada_no_cambia_nada():
    """114:RF-110 — 'flujo_que_converge' en la recompensa: apagada, el entorno da lo mismo que el de siempre; activada,
    cada paso cuyo flujo no converge cuesta su factor en presupuestos, y el episodio no se admite como bueno."""
    assert cc.penalidad_no_convergencia(False, 3.0, 2.0) == 6.0
    assert cc.penalidad_no_convergencia(None, 3.0, 2.0) == cc.penalidad_no_convergencia(True, 3.0, 2.0) == 0.0
    with pytest.raises(ValueError):
        cc.penalidad_no_convergencia(False, 1.0, -1.0)

    base = EntornoAgente(_red(), _p())
    apagado = cc.EntornoQueConverge(_red(), _p())
    base.reset(seed=3)
    apagado.reset(seed=3)
    acciones = {a: 0 for a in base.agents}
    r_base = base.step(acciones)[1]
    r_apagado = apagado.step(acciones)[1]
    assert r_base == r_apagado
    assert apagado.convergio is True and apagado.historial[-1]['convergio'] is True
    assert apagado.episodio()['admitido']

    malo = cc.EntornoQueConverge(_red(), _p(), evaluador=_NoConverge(), penalidad_convergencia=2.0)
    sin_pen = cc.EntornoQueConverge(_red(), _p(), evaluador=_NoConverge())
    malo.reset(seed=3)
    sin_pen.reset(seed=3)
    r_malo, r_sin = malo.step(acciones)[1], sin_pen.step(acciones)[1]
    pen = 2.0 * malo.presupuesto
    assert all(r_malo[a] == pytest.approx(r_sin[a] - pen) for a in r_malo)
    assert malo.historial[-1]['componentes']['convergencia'] == pytest.approx(-pen)
    ep = malo.episodio()
    assert ep['convergio'] is False and not ep['admitido'] and any('no converge' in m for m in ep['motivos'])
    with pytest.raises(ValueError):
        cc.EntornoQueConverge(_red(), _p(), penalidad_convergencia=-1.0)


class _Interruptor:
    """El motor abierto con la convergencia que dice el interruptor: así la red de partida no converge y, tras la obra
    del agente, sí."""

    def __init__(self) -> None:
        self.converge = False

    def predecir(self, grafo):
        return {**MotorAbierto().predecir(grafo), 'convergio': self.converge}


def _con_obra_que_corrige(interruptor: _Interruptor, **kwargs):
    class _Entorno(cc.EntornoQueConverge):
        def _aplicar(self, x, agente=None):
            super()._aplicar(x, agente)
            interruptor.converge = True            # la obra corrige la no convergencia

    return _Entorno(red_sintetica(7, sistemas=1, sets=1, alimentadores=2, barras=7, carga_mw=1.2), _p(),
                    evaluador=interruptor, **kwargs)


@pytest.mark.parametrize('por_subred', [True, False])
def test_114_rf110_la_obra_que_corrige_la_no_convergencia_no_se_cobra(por_subred):
    """114:RF-110 — solo cuenta el flujo del estado con que acaba el paso: con ``por_subred`` el flujo de la subred
    antes de la obra no convergía y, con la obra, sí; el paso converge y no se cobra la penalidad."""
    interruptor = _Interruptor()
    env = _con_obra_que_corrige(interruptor, por_subred=por_subred, penalidad_convergencia=2.0)
    env.reset(seed=3)
    assert env.convergio is False and env.convergio_inicial is False
    alimentadores = [a for a in env.agents if a.startswith('alimentador:') and env.mascara(a)[1]]
    assert alimentadores, 'la red de la prueba debe estar fuera de norma para que haya obra'
    acciones = {a: 0 for a in env.agents} | {alimentadores[0]: 1}
    env.step(acciones)
    assert env.historial[-1]['acciones'], 'el paso debe aplicar una obra'
    assert env.convergio is True and env.historial[-1]['convergio'] is True
    assert env.historial[-1]['componentes']['convergencia'] == 0.0
    ep = env.episodio()
    assert ep['admitido'] and ep['convergio_inicial'] is False


def _fila(tabla, elegida='V1'):
    return {'alimentador': 'F1', 'tabla': tabla, 'elegida': elegida,
            'alternativas': [{'nombre': 'V1', 'costo_anual': 1.0, 'inversion': 2.0}],
            'obras_elegida': [{'clase': 'condensador', 'barra': 'B1'}]}


def test_114_rf110_el_episodio_de_obras_lleva_la_convergencia_y_colab_descarta_el_que_no_converge():
    """114:RF-110 — el episodio de la escalera lleva la convergencia de la elegida (``escalera_optima.cumple`` deja «no
    converge» en sus motivos), y el que no converge no se empaqueta para Colab."""
    assert ca.flujo_de_variante({'motivos': ['no converge'], 'maxima': False})['estado'] == 'no_converge'
    assert ca.flujo_de_variante({'motivos': [], 'maxima': True})['estado'] == 'converge'
    assert ca.flujo_de_variante({'motivos': ['B1 a 0.930 p.u.'], 'maxima': False})['estado'] == 'converge'
    assert ca.flujo_de_variante({'error': 'sin medida', 'motivos': []}) is None

    sep = {'fuente': 'txt', 'empresa': 'empresa_sintetica', 'huella_fuente': 'a' * 64}
    kw = {'proyecto': 'P', 'anio_casos': 2026, 'separacion': sep, 'contexto_nativo': {'context_sha256': 'b' * 64},
          'fase': 'evaluacion', 'instante': '2026-12-07T00:00:00+00:00'}
    bueno = ca.episodio_de_obras(_fila([{'nombre': 'V1', 'maxima': True, 'motivos': []}]), **kw)
    malo = ca.episodio_de_obras(_fila([{'nombre': 'V1', 'maxima': False, 'motivos': ['no converge']}]), **kw)
    assert bueno['flujo']['estado'] == 'converge' and malo['flujo']['estado'] == 'no_converge'
    assert 'flujo' not in ca.episodio_de_obras(_fila([], elegida=None), **kw)
    grafo = {'nodos': {'B1': {}}, 'ramas': []}
    salida, cuenta = ca.episodios_obras_para_colab([bueno, malo], grafo, proyecto='P')
    assert cuenta['episodios'] == 1 and cuenta['descartados_por_reglas'] == 1
    assert salida[0]['elegida']['obras'] == [{'clase': 'condensador', 'barra': 'B1'}]

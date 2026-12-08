"""Spec 114 (RF-122): la puerta de sombra a control de una política de los agentes. Datos sintéticos."""
from __future__ import annotations

import pytest

from convertersmartgrid.dominio import puerta_control as pc
from convertersmartgrid.dominio.concordancia_oraculo import CONCORDANCIA_MINIMA
from convertersmartgrid.dominio.reglas_conversor import huella


def _sistemas(**cambios):
    base = [
        {'sistema': 'S1', 'visto': True, 'vp_politica': 900.0, 'vp_escalera': 1000.0,
         'violaciones_tras_escudo': 0, 'acciones': 200, 'intervenciones_escudo': 4},
        {'sistema': 'S2', 'visto': False, 'vp_politica': 480.0, 'vp_escalera': 500.0,
         'violaciones_tras_escudo': 0, 'acciones': 100, 'intervenciones_escudo': 2},
    ]
    for nombre, campos in cambios.items():
        for s in base:
            if s['sistema'] == nombre:
                s.update(campos)
    return base


def _filas(aciertos: int, n: int):
    filas = []
    for i in range(n):
        dig = i % 3 != 0
        filas.append({'sistema': 'S1' if i % 2 else 'S2', 'alimentador': f'A{i:03d}',
                      'factible': dig if i < aciertos else not dig, 'digsilent': dig})
    return filas


def _veredicto(sistemas=None, filas=None, **kw):
    kw.setdefault('huella_reglas_politica', huella())
    return pc.veredicto_de_control(_sistemas() if sistemas is None else sistemas,
                                   _filas(100, 100) if filas is None else filas, **kw)


def test_114_rf122_pasa_a_control_con_todas_las_puertas_y_su_evidencia():
    """114:RF-122: la que pasa VP, violaciones, concordancia y generalización queda en control."""
    v = _veredicto()
    assert v['modo'] == pc.CONTROL and v['motivos'] == []
    assert set(v['puertas']) == {'reglas', 'valor_presente', 'violaciones', 'generalizacion',
                                 'concordancia'}
    assert all(p['pasa'] for p in v['puertas'].values())
    assert v['puertas']['concordancia']['wilson_inferior'] >= CONCORDANCIA_MINIMA
    assert v['puertas']['generalizacion']['no_vistos'] == ['S2']
    assert len(v['huella_evidencia']) == 64


def test_114_rf122_vp_peor_que_la_escalera_se_queda_en_sombra():
    """114:RF-122: un valor presente peor que el de la escalera deja la política en sombra, diciendo dónde."""
    v = _veredicto(_sistemas(S1={'vp_politica': 1000.5}))
    assert v['modo'] == pc.SOMBRA
    assert not v['puertas']['valor_presente']['pasa']
    assert any('valor_presente' in m and 'S1' in m for m in v['motivos'])
    # Con tolerancia, el mismo sol de más se admite: el umbral entra como parámetro.
    v = _veredicto(_sistemas(S1={'vp_politica': 1000.5}), umbrales=pc.UmbralesControl(tolerancia_vp=0.01))
    assert v['puertas']['valor_presente']['pasa']


def test_114_rf122_vp_que_falta_no_se_inventa():
    """114:RF-122 (RF-116): sin el VP de la escalera no se compara; se dice cuál falta y se queda en sombra."""
    v = _veredicto(_sistemas(S2={'vp_escalera': None}))
    assert v['modo'] == pc.SOMBRA
    assert v['puertas']['valor_presente']['faltan'] == ['S2 (vp_escalera)']
    # El sistema no visto sin VP tampoco cuenta como generalización.
    assert not v['puertas']['generalizacion']['pasa']


def test_114_rf122_una_violacion_tras_el_escudo_basta_para_sombra():
    """114:RF-122: cero violaciones tras el escudo."""
    v = _veredicto(_sistemas(S1={'violaciones_tras_escudo': 1}))
    assert v['modo'] == pc.SOMBRA and not v['puertas']['violaciones']['pasa']
    assert any(m.startswith('violaciones:') for m in v['motivos'])


def test_114_rf122_concordancia_con_la_cota_de_wilson_y_no_con_el_acierto_puntual():
    """114:RF-122 (082:RF-18): 19 de 20 es un 95 % puntual, pero su cota de Wilson no llega: sombra."""
    v = _veredicto(filas=_filas(19, 20))
    assert v['modo'] == pc.SOMBRA
    c = v['puertas']['concordancia']
    assert (c['aciertos'], c['n']) == (19, 20) and c['wilson_inferior'] < CONCORDANCIA_MINIMA
    v = _veredicto(filas=[])
    assert not v['puertas']['concordancia']['pasa']
    assert 'sin medidas de DIgSILENT' in v['puertas']['concordancia']['motivo']


def test_114_rf122_sin_sistema_no_visto_no_hay_control():
    """114:RF-122: la generalización pide un sistema que no estuvo en el entrenamiento; sin ``visto`` cuenta como visto."""
    v = _veredicto(_sistemas(S2={'visto': True}))
    assert v['modo'] == pc.SOMBRA and not v['puertas']['generalizacion']['pasa']
    sin_dato = _sistemas()
    del sin_dato[1]['visto']
    assert not _veredicto(sin_dato)['puertas']['generalizacion']['pasa']


def test_114_rf122_no_generaliza_si_falla_en_el_no_visto():
    """114:RF-122: gana en lo visto y pierde en el no visto: no generaliza."""
    v = _veredicto(_sistemas(S2={'vp_politica': 600.0}))
    assert not v['puertas']['generalizacion']['pasa']
    assert 'S2' in v['puertas']['generalizacion']['motivo']


def test_114_rf122_reglas_de_otra_huella_o_sin_huella_se_quedan_en_sombra():
    """114:RF-122 con RF-113: una política entrenada con otras reglas no toma el control."""
    assert _veredicto(huella_reglas_politica='0' * 16)['modo'] == pc.SOMBRA
    v = _veredicto(huella_reglas_politica=None)
    assert v['modo'] == pc.SOMBRA and not v['puertas']['reglas']['pasa']


def test_114_rf122_sin_evaluacion_se_queda_en_sombra():
    """114:RF-122: sin ningún sistema evaluado no hay veredicto de control."""
    v = _veredicto(sistemas=[])
    assert v['modo'] == pc.SOMBRA and 'evaluacion' in v['puertas']


def test_114_rf122_determinista_con_el_orden_de_entrada():
    """114:RF-122: la misma evidencia, en otro orden, da el mismo veredicto y la misma huella."""
    a = _veredicto()
    b = pc.veredicto_de_control(list(reversed(_sistemas())), list(reversed(_filas(100, 100))),
                                huella_reglas_politica=huella())
    assert a == b
    assert _veredicto(_sistemas(S1={'vp_politica': 901.0}))['huella_evidencia'] != a['huella_evidencia']


def test_114_rf122_intervenciones_del_escudo_solo_informan_sin_umbral():
    """114:RF-122: las puertas son cuatro (VP, violaciones, concordancia, generalización); la tasa del escudo (RF-108)
    no fija cifra en la spec, así que por defecto se informa y no bloquea; con un umbral explícito sí."""
    assert pc.UmbralesControl().tasa_intervenciones_maxima is None
    v = _veredicto(_sistemas(S1={'intervenciones_escudo': 30}))   # 32 de 300 = 10,7 %
    assert v['modo'] == pc.CONTROL and 'intervenciones' not in v['puertas']
    assert v['escudo']['tasa'] == pytest.approx(32 / 300)
    v = _veredicto(_sistemas(S1={'intervenciones_escudo': 30}),
                   umbrales=pc.UmbralesControl(tasa_intervenciones_maxima=0.05))
    assert v['modo'] == pc.SOMBRA and not v['puertas']['intervenciones']['pasa']


def test_114_rf122_filas_sin_veredicto_medido_no_cuentan():
    """114:RF-122 (RF-116): un «factible» o un DIgSILENT que falta (None, 'False') no se inventa como «no factible»."""
    falsas = [{'sistema': 'S1', 'alimentador': f'B{i:03d}', 'factible': None, 'digsilent': False} for i in range(80)]
    v = _veredicto(filas=falsas)
    assert not v['puertas']['concordancia']['pasa'] and v['puertas']['concordancia']['sin_medir'] == 80
    medidas = _filas(70, 70)
    sin_dig = [{'sistema': 'S2', 'alimentador': f'C{i:03d}', 'factible': False, 'digsilent': None} for i in range(30)]
    texto = [{'sistema': 'S2', 'alimentador': 'D000', 'factible': 'False', 'digsilent': True}]
    c = _veredicto(filas=medidas + sin_dig + texto)['puertas']['concordancia']
    assert (c['aciertos'], c['n'], c['sin_medir']) == (70, 70, 31)
    assert c['wilson_inferior'] < CONCORDANCIA_MINIMA and not c['pasa']
    assert '31 fila(s) sin los dos veredictos' in c['motivo']


def test_114_rf122_filas_repetidas_cuentan_una_vez():
    """114:RF-122 (082:RF-18): el mismo conjunto leído dos veces no sube la cota de Wilson."""
    filas = _filas(60, 60)
    una = _veredicto(filas=filas)['puertas']['concordancia']
    dos = _veredicto(filas=filas + [dict(f) for f in filas])['puertas']['concordancia']
    assert una['n'] == dos['n'] == 60 and dos['repetidas'] == 60
    assert not dos['pasa'] and dos['wilson_inferior'] == pytest.approx(una['wilson_inferior'])
    # Dos variantes distintas del mismo alimentador siguen contando por separado.
    a = {'sistema': 'S1', 'alimentador': 'A1', 'factible': True, 'digsilent': True, 'variante': 'v1'}
    assert _veredicto(filas=[a, {**a, 'variante': 'v2'}])['puertas']['concordancia']['n'] == 2


def test_114_rf122_acepta_el_conjunto_congelado_de_la_082():
    """114:RF-122 (082:RF-18): el conjunto de ``concordancia_oraculo.congelar`` entra tal cual y su huella va en la
    evidencia."""
    from convertersmartgrid.dominio.concordancia_oraculo import congelar
    crudas = [{'sistema': 'S1', 'grupo': f'A{i:03d}', 'cumple': i % 3 != 0,
               'rasgos': {'oraculo_cumple': float(i % 3 != 0), 'k': float(i)}} for i in range(100)]
    congelado = congelar(crudas)
    v = _veredicto(filas=congelado)
    assert v['puertas']['concordancia']['n'] == 100 and v['puertas']['concordancia']['pasa']
    otro = dict(congelado, huella='0' * 64)
    assert _veredicto(filas=otro)['huella_evidencia'] != v['huella_evidencia']


def test_114_rf122_sistema_repetido_o_sin_nombre_no_es_evidencia():
    """114:RF-122: la misma red como vista y como no vista no generaliza; un sistema sin nombre tampoco cuenta."""
    s = _sistemas()
    s.append({**s[1], 'visto': True})                       # S2 vista y no vista
    v = _veredicto(s)
    assert v['modo'] == pc.SOMBRA and v['puertas']['evaluacion']['repetidos'] == ['S2']
    assert 'generalizacion' not in v['puertas']
    s = _sistemas()
    s[0]['sistema'] = ''
    v = _veredicto(s)
    assert v['modo'] == pc.SOMBRA and v['puertas']['evaluacion']['sin_nombre'] == 1


def test_114_rf122_determinista_con_sistemas_del_mismo_nombre():
    """114:RF-122: con dos filas del mismo sistema, el orden de entrada no cambia la huella de la evidencia."""
    a = {'sistema': 'S1', 'visto': False, 'vp_politica': 900.0, 'vp_escalera': 1000.0, 'violaciones_tras_escudo': 0,
         'anio': 2026}
    b = {**a, 'vp_politica': 950.0, 'anio': 2027}
    assert _veredicto([a, b])['huella_evidencia'] == _veredicto([b, a])['huella_evidencia']
    sin_nombre = [{**a, 'sistema': None}, {**b, 'sistema': None}]
    assert _veredicto(sin_nombre)['huella_evidencia'] == _veredicto(sin_nombre[::-1])['huella_evidencia']
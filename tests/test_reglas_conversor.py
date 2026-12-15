"""Spec 114 (RF-108 a RF-113): las reglas del conversor en un solo registro, para la escalera y para los agentes.

Usuario (2026-12-07): «el conversor aplicará las lecciones aprendidas, la mejora continua; esto mismo debe ser aplicado
para el entrenamiento de MADRL, ya que tomará el control». Antes, los agentes no conocían la recalibración sin cambios
físicos (101:RF-21), el bloque sin rehacer obras (042:RF-152), el cuadre (091:RF-39) ni el diagnóstico (091:RF-40), y la
versión de sus reglas era un texto fijo. Las redes de estas pruebas son sintéticas.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.dominio import reglas_conversor as rc

RAIZ = Path(__file__).resolve().parents[1]


def test_114_rf108_cada_regla_del_registro_tiene_su_prueba_en_los_agentes():
    """114:RF-108 — una regla nueva entra al registro con su prueba: cada id del registro aparece en alguna prueba de los
    agentes o de la escalera (este fichero o los suyos). Así ninguna lección queda solo en el conversor."""
    textos = ''.join(p.read_text(encoding='utf-8') for p in (RAIZ / 'tests').glob('test_*.py')
                     if p.name != 'test_reglas_conversor.py')
    propios = Path(__file__).read_text(encoding='utf-8')
    for r in rc.REGLAS:
        assert r.ambito in rc.AMBITOS
        assert re.search(r'\d{3}:RF-\d+', r.cita), r
        assert f"'{r.id}'" in propios or f"'{r.id}'" in textos, f'{r.id} sin prueba'


def test_114_rf113_la_huella_cambia_con_cualquier_regla(monkeypatch):
    """114:RF-113 — la versión de las reglas es la huella del registro, no un texto fijo: cambia si cambia una regla."""
    antes = rc.huella()
    assert antes == rc.huella() and len(antes) == 16
    otra = rc.Regla('obras_solo_si_hay_problemas', '042:RF-31', 'mascara', 'otro texto')
    monkeypatch.setattr(rc, 'REGLAS', (*rc.REGLAS[:2], otra, *rc.REGLAS[3:]))
    assert rc.huella() != antes


def test_114_rf109_en_la_recalibracion_y_en_el_bloque_con_obras_no_hay_obras_fisicas():
    """114:RF-109 — 'recalibracion_sin_cambios_fisicos' y 'bloque_sin_rehacer_obras': el modo de trabajo decide si un
    agente puede proponer obras; «Partir de los transformadores del archivo» lo pide el operador y sí cambia."""
    assert rc.modo_de_trabajo(recalibracion=True) == 'recalibracion'
    assert rc.modo_de_trabajo(recalibracion=True, transformadores_del_archivo=True) == 'calibracion'
    assert rc.modo_de_trabajo(bloque=True, con_obras=True) == 'bloque_con_obras'
    assert rc.modo_de_trabajo(bloque=True) == 'desde_cero'
    assert not rc.obras_admitidas('recalibracion') and not rc.obras_admitidas('bloque_con_obras')
    assert rc.obras_admitidas('desde_cero') and rc.obras_admitidas('calibracion')
    with pytest.raises(ValueError):
        rc.obras_admitidas('otro')


def test_101_rf23_el_proyecto_existente_es_solo_demandas():
    """101:RF-23 — 'proyecto_existente_solo_demandas': su calibración no admite obras, ni con los transformadores del
    archivo, y la calibración del conversor lo lee del mismo registro."""
    assert rc.regla('proyecto_existente_solo_demandas').ambito == 'modo'
    modo = rc.modo_de_trabajo(recalibracion=False, transformadores_del_archivo=True, proyecto_existente=True)
    assert modo == 'recalibracion' and not rc.obras_admitidas(modo)
    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_rf23', tools_en_path=True)
    assert guion.sin_cambios_fisicos({'recalibracion': 0, 'solo_demandas': True, 'transformadores_del_archivo': True})


def test_114_rf109_la_escalera_y_los_agentes_leen_el_mismo_modo():
    """114:RF-109 — la calibración del conversor (101:RF-21) decide «sin cambios físicos» con el mismo registro."""
    guion = cargar_herramienta('ajuste_cabecera_pf.py', 'ajuste_cabecera_pf_rf109', tools_en_path=True)
    for plan in ({'recalibracion': 2}, {'recalibracion': 2, 'transformadores_del_archivo': True}, {'recalibracion': 0}):
        modo = rc.modo_de_trabajo(recalibracion=bool(plan.get('recalibracion')),
                                  transformadores_del_archivo=bool(plan.get('transformadores_del_archivo')))
        assert guion.sin_cambios_fisicos(plan) is (not rc.obras_admitidas(modo))


def test_114_rf111_maniobras_solo_en_interruptor_o_seccionador():
    """114:RF-111 — 'maniobras_solo_en_interruptor_o_seccionador': un fusible o un tramo no se maniobran; un acoplador
    sin uso declarado se admite y se dice."""
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'uso': 'cbk'}) == (True, None)
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'aUsage': 'dct'})[0]
    assert rc.maniobra_admitida({'clase': 'ElmCoup', 'uso': 'fusible'})[0] is False
    assert rc.maniobra_admitida({'clase': 'ElmLne'})[0] is False
    ok, motivo = rc.maniobra_admitida({'clase': 'ElmCoup'})
    assert ok and 'no consta' in motivo


def test_114_rf110_los_episodios_que_no_cuadran_o_sin_diagnostico_no_entrenan():
    """114:RF-110 — 'episodio_que_cuadra', 'episodio_con_diagnostico': lo que el conversor no da por bueno tampoco entrena
    a los agentes; y una obra física en una recalibración, tampoco."""
    assert rc.episodio_admitido({'caso': 'Sin proyecto'}) == (True, [])
    assert not rc.episodio_admitido({'cuadre': {'estado': 'no cuadra'}})[0]
    assert rc.episodio_admitido({'cuadre': {'estado': 'cuadra'}, 'caso': 'Con proyecto', 'diagnostico': 'en norma'})[0]
    assert not rc.episodio_admitido({'caso': 'Con proyecto'})[0]
    assert not rc.episodio_admitido({'modo': 'recalibracion', 'obras': [{'clase': 'banco'}]})[0]


# ------------------------------------------------------------------ 114:RF-127 a RF-129 (revisión del 2026-12-07)
def _contexto_nativo():
    return {'context_sha256': '2' * 64, 'source': {'source_mode': 'vnr', 'source_fingerprint': '1' * 64}}


def _fila_con_obra(alimentador='AL1'):
    return {'alimentador': alimentador, 'elegida': 'Bancos 1', 'huella_eleccion': f'h{alimentador}',
            'tabla': [{'nombre': 'Bancos 1', 'factible': True, 'costo_anual': 10.0}],
            'alternativas': [{'nombre': 'Bancos 1', 'costo_anual': 10.0, 'inversion': 50.0, 'anios': 4}],
            'obras_elegida': [{'clase': 'condensador', 'barra': 'N5'}]}


def test_114_rf127_el_episodio_de_la_escalera_lleva_lo_que_juzga_el_registro(tmp_path):
    """114:RF-127, 114:RF-110 — 'episodio_que_cuadra', 'episodio_con_diagnostico': el episodio que guarda la escalera
    lleva su caso, su diagnóstico, el cuadre de su calibración y su modo, y el filtro descarta uno real que no cuadra.

    Hasta el 2026-12-07 el productor no escribía ninguna de esas claves: ``episodios_obras_para_colab`` empaquetaba un
    alimentador que no cuadraba y ``descartados_por_reglas`` no aparecía nunca; la prueba anterior las ponía a mano."""
    from convertersmartgrid.adaptadores import coordinacion_agentes as ca

    almacen = ca.AlmacenEpisodios(tmp_path)
    resultado = {'anio_casos': 2026, 'alimentadores': [_fila_con_obra('AL1'), _fila_con_obra('AL2'),
                                                       {'alimentador': 'AL3', 'tabla': []}]}
    ca.episodios_de_escalera(resultado, almacen, proyecto='P', contexto_nativo=_contexto_nativo(), empresa='E',
                             fase='aplicacion',
                             cuadres={'AL1': {'estado': 'cuadra'}, 'AL2': {'estado': 'no cuadra'}})
    eps = {e['alimentador']: e for e in almacen.episodios(tipo='obras')}
    for e in eps.values():
        assert {'caso', 'diagnostico', 'cuadre', 'modo'} <= set(e)
        assert e['modo'] == 'desde_cero' and rc.es_con_proyecto(e['caso'])
    assert eps['AL1']['diagnostico']['estado'] == 'en norma con la obra' and rc.episodio_admitido(eps['AL1'])[0]
    ok, motivos = rc.episodio_admitido(eps['AL2'])
    assert not ok and 'episodio_que_cuadra' in motivos[0]
    # Sin variantes medidas DIgSILENT no dijo nada: no hay diagnóstico y no entrena.
    assert eps['AL3']['diagnostico'] is None and not rc.episodio_admitido(eps['AL3'])[0]
    grafo = {'nodos': {'N5': {}}, 'ramas': []}
    salida, cuenta = ca.episodios_obras_para_colab(list(eps.values()), grafo, proyecto='P')
    assert cuenta['episodios'] == 1 and cuenta['descartados_por_reglas'] == 1
    with pytest.raises(ca.CoordinacionError):
        ca.episodio_de_obras(_fila_con_obra(), proyecto='P', anio_casos=2026,
                             separacion=ca.separacion_de(_contexto_nativo(), 'E'),
                             contexto_nativo=_contexto_nativo(), fase='aplicacion', modo='otro')


def test_114_rf127_con_proyecto_se_reconoce_como_lo_escriba_cada_capa():
    """114:RF-127 — 'episodio_con_diagnostico': «Con proyecto», «Con proyecto 2026» y ``con_proyecto`` son el mismo caso;
    un diagnóstico que dice que no hubo flujo de «Con proyecto» no es un diagnóstico. Los motivos citan su regla por el
    registro (``regla``), no un texto suelto."""
    for caso in ('Con proyecto', 'Con proyecto 2026', 'con_proyecto'):
        assert not rc.episodio_admitido({'caso': caso})[0], caso
    assert not rc.episodio_admitido({'caso': 'con_proyecto', 'diagnostico': {'estado': 'sin flujo de «Con proyecto»'}})[0]
    assert rc.episodio_admitido({'caso': 'con_proyecto', 'diagnostico': {'estado': 'fuera de norma'}})[0]
    assert rc.episodio_admitido({'caso': 'sin_proyecto'})[0]
    _ok, motivos = rc.episodio_admitido({'caso': 'Con proyecto'})
    assert rc.regla('episodio_con_diagnostico').cita in motivos[0]
    with pytest.raises(KeyError):
        rc.regla('no_existe')
    assert not hasattr(rc, 'reglas_de'), 'lo que nada usa se retira (009:RF-15)'


def test_114_rf127_el_cuadre_sale_de_la_calibracion_vigente():
    """114:RF-127 — 'episodio_que_cuadra': el cuadre de un episodio es el veredicto de su calibración (017:RF-150): un aviso
    que no bloquea cuadra; sin cuadrar, no; sin calibración, se dice."""
    from convertersmartgrid.aplicacion.resumen_casos import cuadre_de_calibracion

    assert cuadre_de_calibracion({'cuadrado': True, 'status': 'AVISO_KVAR', 'objetivo': {'kw': 900}})['estado'] == 'cuadra'
    assert cuadre_de_calibracion({'cuadrado': False, 'motivo': 'no llega'})['estado'] == 'no cuadra'
    assert cuadre_de_calibracion(None)['estado'] == 'sin máxima calibrada'


def test_114_rf127_la_imitacion_tampoco_aprende_de_lo_que_no_cuadra():
    """114:RF-127, 114:RF-110 — 'episodio_que_cuadra': ``madrl_entrenar.py --episodios`` imita con ``demostraciones_de``,
    que hasta el 2026-12-07 no consultaba el registro."""
    from convertersmartgrid.adaptadores.madrl_politica import demostraciones_de

    base = {'tipo': 'obras', 'resultado': 'con_obra', 'proyecto': 'P', 'procedencia': {'etiqueta': 'motor_nativo'},
            'elegida': {'obras': [{'clase': 'condensador', 'barra': 'N5'}]}, 'caso': 'Con proyecto',
            'diagnostico': {'estado': 'en norma con la obra'}}
    demos, avisos = demostraciones_de([{**base, 'alimentador': 'AL1', 'cuadre': {'estado': 'cuadra'}},
                                       {**base, 'alimentador': 'AL2', 'cuadre': {'estado': 'no cuadra'}}])
    assert demos == [[('banco', 'N5')]]
    assert any(a.startswith('P/AL2: no se imita') for a in avisos)


def test_114_rf128_la_sombra_lee_modos_y_protegidos_del_espacio():
    """114:RF-128, 114:RF-109, 114:RF-112 — 'recalibracion_sin_cambios_fisicos', 'bloque_sin_rehacer_obras',
    'obras_del_operador_vinculantes': la web da a los agentes el modo de cada alimentador (por su código) y lo que puso el
    operador, con la identidad que tiene en la red capturada. Hasta el 2026-12-07 no daba ninguno."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import identidades_en_grafo
    from convertersmartgrid.presentacion.web import agente_sombra as ag

    informes = [{'feeder': 'AL1', 'sin_cambios_fisicos': True}, {'feeder': 'AL2'}]
    aplicadas = [{'project': 'P', 'origen': 'operador', 'obra': {'alimentador': 'AL2', 'barra': 'N5'}},
                 {'project': 'P', 'origen': 'escalera', 'obra': {'alimentador': 'AL2', 'barra': 'N6'}},
                 {'project': 'P', 'obra': {'alimentador': 'AL2', 'tramo': 'NOESTA'}},
                 {'project': 'OTRO', 'origen': 'operador', 'obra': {'alimentador': 'AL1', 'barra': 'N7'}}]
    assert ag.modos_de_trabajo('sin_proyecto', ['AL1', 'AL2'], informes, aplicadas, 'P', False) == {'AL1': 'recalibracion'}
    assert ag.modos_de_trabajo('con_proyecto', ['AL1', 'AL2'], informes, aplicadas, 'P', True) == {'AL2': 'bloque_con_obras'}
    assert ag.modos_de_trabajo('con_proyecto', ['AL1', 'AL2'], informes, aplicadas, 'P', False) == {}
    grafo = {'nodos': {'ElmTerm:Red\\N5': {}, 'ElmTerm:Red\\N6': {}, 'ElmTerm:Red\\N7': {}}, 'ramas': []}
    protegidos, sin_red = ag.protegidos_del_operador('con_proyecto', aplicadas, 'P', identidades_en_grafo(grafo))
    assert protegidos == ['ElmTerm:Red\\N5'] and sin_red == ['NOESTA']
    assert ag.protegidos_del_operador('sin_proyecto', aplicadas, 'P', identidades_en_grafo(grafo)) == ([], [])


def test_114_rf128_protege_los_tramos_de_seccion_y_la_maniobra_del_operador():
    """114:RF-128, 114:RF-112 — 'obras_del_operador_vinculantes': la sección y la terna guardan sus tramos en la lista
    ``tramos`` (escalera_optima, madrl_puerta, services._misma_obra) y la transferencia guarda su corte en ``maniobra``
    y su cierre en ``enlace`` (obras_integrales). Hasta el 2026-12-07 solo se leían ``barra`` y ``tramo``: una sección
    del operador en T12 y T13 quedaba sin proteger y sin aviso, y los agentes podían volver a proponerla allí."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import identidades_en_grafo
    from convertersmartgrid.presentacion.web import agente_sombra as ag

    aplicadas = [{'project': 'P', 'origen': 'operador',
                  'obra': {'clase': 'seccion', 'alimentador': 'AL2', 'tramos': ['T12', 'T13', 'T99']}},
                 {'project': 'P', 'origen': 'operador',
                  'obra': {'clase': 'maniobra', 'alimentador': 'AL2', 'tramo': 'T20', 'maniobra': 'S1',
                           'enlace': 'E1'}},
                 {'project': 'P', 'origen': 'escalera',
                  'obra': {'clase': 'terna', 'alimentador': 'AL2', 'tramos': ['T14']}}]
    grafo = {'nodos': {}, 'ramas': [{'id': f'ElmLne:Red\\{t}'} for t in ('T12', 'T13', 'T14', 'T20')]
             + [{'id': 'ElmCoup:Red\\S1'}, {'id': 'ElmCoup:Red\\E1'}]}
    protegidos, sin_red = ag.protegidos_del_operador('con_proyecto', aplicadas, 'P', identidades_en_grafo(grafo))
    assert protegidos == ['ElmCoup:Red\\E1', 'ElmCoup:Red\\S1', 'ElmLne:Red\\T12', 'ElmLne:Red\\T13',
                          'ElmLne:Red\\T20']
    assert sin_red == ['T99']

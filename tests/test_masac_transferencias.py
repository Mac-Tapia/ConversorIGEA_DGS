"""Spec 114: MASAC en las transferencias de carga entre 2 o 3 alimentadores, de un sistema o de dos por su SET.

El 2026-12-03 el usuario pidió «MASAC podría hacer estudios eléctricos en 2 o 3 alimentadores, transferencias de carga en
dos alimentadores o sistemas eléctricos por SET». La red es sintética y pequeña: un alimentador corto y ligero (AL1) y
otro largo y cargado (AL2) con un seccionador a mitad y una maniobra abierta entre los dos; pasar la cola de AL2 a AL1
deja los dos en norma, y eso es lo que tiene que encontrar MASAC. Entrena con torch en la CPU; el módulo toma el turno
de la GPU como los demás que importan torch (106:RF-6).
"""
from __future__ import annotations

import csv
import json

import pytest

from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import EntornoAgenteError, ParametrosAgente, red_sintetica

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)


def _linea(ident, a, b):
    return {'id': ident, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'r_ohm': 0.5, 'x_ohm': 0.4, 'inom_ka': 0.3,
            'km': 1.5, 'cerrada': True}


def _maniobra(ident, a, b, cerrada=True, **extra):
    return {'id': ident, 'clase': 'ElmCoup', 'desde': a, 'hasta': b, 'cerrada': cerrada, **extra}


def _set(s, nodos, ramas):
    nodos[f'{s}F'] = {'kv': 60.0, 'fuente': True, 'v_pu': 1.0}
    nodos[f'{s}A'] = {'kv': 60.0}
    nodos[f'{s}B'] = {'kv': 10.0}
    ramas.append({'id': f'{s}LT', 'clase': 'ElmLne', 'desde': f'{s}F', 'hasta': f'{s}A', 'r_ohm': 1.0, 'x_ohm': 3.0,
                  'inom_ka': 0.4, 'km': 10.0, 'cerrada': True})
    ramas.append({'id': f'{s}TR', 'clase': 'ElmTr2', 'desde': f'{s}A', 'hasta': f'{s}B', 'r_ohm': 1.44, 'x_ohm': 14.4,
                  'inom_ka': 0.24, 'u_desde_kv': 60.0, 'u_hasta_kv': 10.0, 'cerrada': True})


def _alimentador(nombre, barra, n, carga, nodos, ramas, seccionador=None):
    for i in range(n):
        nodos[f'{nombre}{i}'] = {'kv': 10.0, 'p_mw': carga if i else 0.0, 'q_mvar': carga * 0.6 if i else 0.0}
    ramas.append(_maniobra(f'{nombre}CAB', barra, f'{nombre}0', alimentador=nombre))
    for i in range(n - 1):
        crear = _maniobra if i == seccionador else _linea
        ramas.append(crear(f'{nombre}{"SEC" if i == seccionador else f"L{i}"}', f'{nombre}{i}', f'{nombre}{i + 1}'))


def _red(*, dos_sistemas=False, tercero=False, pesada=0.5, enlace=True):
    """AL1 (3 barras, 0,05 MW) y AL2 (7 barras, ``pesada`` MW) en la SET X, o AL2 en la SET Y de otro sistema."""
    nodos, ramas = {}, []
    _set('X', nodos, ramas)
    _alimentador('AL1', 'XB', 3, 0.05, nodos, ramas)
    if dos_sistemas:
        _set('Y', nodos, ramas)
    _alimentador('AL2', 'YB' if dos_sistemas else 'XB', 7, pesada, nodos, ramas, seccionador=2)
    if enlace:
        ramas.append(_maniobra('ENL', 'AL11', 'AL24', cerrada=False))
    if tercero:
        _alimentador('AL3', 'XB', 3, 0.05, nodos, ramas)
    return {'nodos': nodos, 'ramas': ramas}


def test_el_estudio_es_de_2_o_3_alimentadores_con_sus_agentes_y_sus_transferencias():
    """114:RF-59, 114:RF-60 — los agentes son los alimentadores y su SET; las acciones, solo las transferencias."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, transferencias_del

    e = entorno_de_estudio(_red(), ['AL1', 'AL2'], P)
    assert e.possible_agents == ['alimentador:AL1', 'alimentador:AL2', 'set:XA']
    assert [e.huecos[a][i].elemento for a, i in transferencias_del(e)] == ['ENL|AL2SEC']
    assert e.estudio == {'alimentadores': ['AL1', 'AL2'], 'sistemas': ['XF'], 'acciones': 'transferencias'}
    # Solo transferencias: ningún alimentador tiene obras ni la SET tomas.
    assert all(x is None or x.tipo in ('escalera', 'transferencia') for h in e.huecos.values() for x in h)
    # Tres alimentadores también; el tercero, sin maniobra con los otros, solo mira.
    tres = entorno_de_estudio(_red(tercero=True), ['AL1', 'AL2', 'AL3'], P)
    assert 'alimentador:AL3' in tres.possible_agents and len(transferencias_del(tres)) == 1


def test_entre_dos_sistemas_las_coordina_un_agente_comun_por_su_set():
    """114:RF-60 — de sistemas distintos, un agente común coordina sus SET y ofrece la transferencia entre ellos."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, transferencias_del

    e = entorno_de_estudio(_red(dos_sistemas=True), ['AL1', 'AL2'], P)
    assert e.estudio['sistemas'] == ['XF', 'YF']
    assert [a for a, _i in transferencias_del(e)] == ['sistema:entre XF y YF']
    assert e.estructura['set:XA'].superior == e.estructura['set:YA'].superior == 'sistema:entre XF y YF'


@pytest.mark.parametrize(('alimentadores', 'texto'), [
    (['AL1'], 'de 2 o 3 alimentadores, no de 1'),
    (['AL1', 'AL2', 'AL3', 'AL4'], 'no de 4'),
    (['AL1', 'AL9'], 'La red no tiene AL9; tiene: AL1, AL2'),
])
def test_sin_2_o_3_alimentadores_de_la_red_no_se_forma_y_dice_por_que(alimentadores, texto):
    """114:RF-61 — ni 1 ni 4 alimentadores, ni uno que la red no tiene."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio

    with pytest.raises(EntornoAgenteError, match=texto):
        entorno_de_estudio(_red(), alimentadores, P)


def test_sin_ninguna_transferencia_entre_ellos_no_se_forma():
    """114:RF-61 — sin maniobra abierta entre ellos no hay estudio de transferencias; con «todas», tampoco."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio

    for acciones in ('transferencias', 'todas'):
        with pytest.raises(EntornoAgenteError, match='no hay ninguna transferencia posible'):
            entorno_de_estudio(_red(enlace=False), ['AL1', 'AL2'], P, acciones=acciones)
    with pytest.raises(EntornoAgenteError, match='transferencias o todas'):
        entorno_de_estudio(_red(), ['AL1', 'AL2'], P, acciones='obras')


def test_la_referencia_recorre_todas_las_combinaciones_sin_lazos():
    """114:RF-62 — la mejor combinación recorriéndolas todas; dos que comparten maniobra no van juntas."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, referencia_exhaustiva

    e = entorno_de_estudio(_red(), ['AL1', 'AL2'], P)
    e.reset()
    assert not e.estado.en_norma
    r = referencia_exhaustiva(e)
    assert r['en_norma'] and r['obras'] == ['transferencia:ENL|AL2SEC'] and r['combinaciones'] == 2
    assert r['costo_maniobras'] == pytest.approx(1.0) and r['vm_min'] >= OBRAS.tension_min_pu
    assert not e._rama['ENL']['cerrada'], 'la referencia deja el entorno como estaba'
    # En la red de la 114 los dos sentidos de un enlace comparten su maniobra: de 4 combinaciones, 3 son radiales.
    g = red_sintetica(9, sistemas=1, sets=1, alimentadores=2, barras=6, carga_mw=0.3)
    sintetica = entorno_de_estudio(g, ['S0T0F0', 'S0T0F1'], P)
    assert referencia_exhaustiva(sintetica)['combinaciones'] == 3
    with pytest.raises(EntornoAgenteError, match='más de las 2 que se recorren'):
        referencia_exhaustiva(sintetica, max_combinaciones=2)


def test_dos_transferencias_no_comparten_maniobra():
    """114:RF-60 — hecha una, la que usa su misma maniobra sale de la máscara: abrir los dos seccionadores dejaba las
    colas aisladas, sin tensión que violar, y MASAC lo aprendía como «en norma» (2026-12-03)."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, transferencias_del

    g = red_sintetica(9, sistemas=1, sets=1, alimentadores=2, barras=6, carga_mw=0.6)
    e = entorno_de_estudio(g, ['S0T0F0', 'S0T0F1'], P)
    obs, _ = e.reset()
    (s, uno), (_s, otro) = transferencias_del(e)
    assert obs[s]['action_mask'][uno] and obs[s]['action_mask'][otro]
    # Los dos incumplen y el paso desharía la transferencia (114:RF-174): aquí se hace la maniobra sin juzgarla.
    e._aplicar(e.huecos[s][uno], s)
    e.hechas[s].add(uno)
    assert not e.mascara(s)[otro]
    assert e._rama[e.huecos[s][otro].elemento.split('|')[1]]['cerrada'], 'el otro seccionador sigue cerrado'


def test_masac_aprende_la_transferencia_y_deja_sus_metricas(tmp_path):
    """114:RF-59, 114:RF-63, 114:RF-66 — MASAC encuentra lo mismo que la referencia, con sus métricas por episodio."""
    from convertersmartgrid.adaptadores.masac_politica import COLUMNAS_METRICAS, ConfigMASAC, entrenar_masac, evaluar_masac
    from convertersmartgrid.adaptadores.masac_sombra import quien_acierta
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, referencia_exhaustiva

    e = entorno_de_estudio(_red(dos_sistemas=True), ['AL1', 'AL2'], P)
    referencia = referencia_exhaustiva(e)
    # Una transición elegible por episodio: con el arranque de 64 de Colab, en 30 episodios no actualizaría nunca.
    cfg = ConfigMASAC(episodios=30, semilla=1, inicio=8, lote=16)
    agente, curva = entrenar_masac(e, cfg, metricas=tmp_path / 'metricas.csv')
    r = evaluar_masac(e, agente)
    assert r['en_norma'] and quien_acierta(r, referencia) in ('agente', 'empate'), (r, referencia)
    filas = list(csv.DictReader((tmp_path / 'metricas.csv').open(encoding='utf-8')))
    assert len(filas) == len(curva) == 30 and tuple(filas[0]) == COLUMNAS_METRICAS
    assert any(f['alfa'] and f['entropia'] for f in filas), 'α y la entropía, una vez que actualiza'


def test_con_todas_las_acciones_el_estudio_ofrece_tambien_las_obras():
    """114:RF-67 — en un estudio, además de las transferencias, las obras de cada alimentador."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio

    e = entorno_de_estudio(_red(), ['AL1', 'AL2'], P, acciones='todas')
    assert any(x is not None and x.tipo == 'banco' for x in e.huecos['alimentador:AL2'])


def test_la_orden_transferencias_entrena_y_compara_con_la_referencia(tmp_path):
    """114:RF-59, 114:RF-62 — ``tools/masac_agente.py transferencias`` desde ficheros, sin DIgSILENT."""
    from dataclasses import asdict

    from apoyo import cargar_herramienta

    (tmp_path / 'grafo.json').write_text(json.dumps(_red()), encoding='utf-8')
    (tmp_path / 'parametros.json').write_text(json.dumps(asdict(P)), encoding='utf-8')
    masac = cargar_herramienta('masac_agente.py')
    orden = ['transferencias', '--grafo', str(tmp_path / 'grafo.json'), '--parametros', str(tmp_path / 'parametros.json'),
             '--episodios', '30', '--semilla', '1', '--inicio', '8', '--lote', '16', '--salida', str(tmp_path / 'r.json')]
    assert masac.main([*orden[:5], '--alimentadores', 'AL1', '--episodios', '1', '--semilla', '1']) == 2
    assert masac.main([*orden, '--alimentadores', 'AL1', 'AL2']) == 0
    r = json.loads((tmp_path / 'r.json').read_text(encoding='utf-8'))
    assert r['acierta'] in ('agente', 'empate') and r['referencia']['obras'] == ['transferencia:ENL|AL2SEC']
    assert r['estudio']['alimentadores'] == ['AL1', 'AL2'] and r['agentes'] == 3

def test_114_rf111_un_fusible_no_es_punto_de_transferencia():
    """114:RF-111 — 'maniobras_solo_en_interruptor_o_seccionador': el mismo enlace abierto, si es un fusible, no da
    ninguna transferencia ni un estudio de la red; si es un seccionador, sí."""
    from convertersmartgrid.adaptadores.masac_transferencias import entorno_de_estudio, estudios_de_la_red

    def con_uso(uso):
        g = _red()
        next(r for r in g['ramas'] if r['id'] == 'ENL')['uso'] = uso
        return g

    assert [e['alimentadores'] for e in estudios_de_la_red(con_uso('sdc'))] == [['AL1', 'AL2']]
    assert entorno_de_estudio(con_uso('sdc'), ['AL1', 'AL2'], P)
    assert estudios_de_la_red(con_uso('fusible')) == []
    with pytest.raises(EntornoAgenteError, match='no hay ninguna transferencia posible'):
        entorno_de_estudio(con_uso('fus'), ['AL1', 'AL2'], P)


def _solo_transferencias():
    from dataclasses import replace

    return replace(P, obras=replace(P.obras, candidatos=0, escalones=('transferencia',)), max_tomas=0, max_consignas=0)


def test_114_rf128_una_transferencia_no_toca_un_alimentador_en_recalibracion():
    """114:RF-128, 114:RF-109 — 'recalibracion_sin_cambios_fisicos', 'bloque_sin_rehacer_obras': la máscara del agente
    de SET no abre una transferencia que maniobra en un alimentador cuyo modo no admite cambios físicos.

    Hasta el 2026-12-07 bastaba con que el otro (AL2, fuera de norma y en su transferencia) la admitiera: con AL1 en
    recalibración, el agente de SET cerraba el enlace y abría maniobras que tocan AL1."""
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente

    def abierta(**kw):
        e = EntornoAgente(_red(), _solo_transferencias(), **kw)
        e.reset(seed=1)
        huecos = e.huecos['set:XA']
        i = next(k for k, x in enumerate(huecos) if x is not None and x.tipo == 'transferencia')
        return bool(e.mascara('set:XA')[i])

    assert abierta()
    for modo in ('recalibracion', 'bloque_con_obras'):
        assert not abierta(modos={'AL1': modo}), modo
        assert not abierta(modos={'AL2': modo}), modo
    with pytest.raises(EntornoAgenteError, match='no es ningún alimentador'):
        EntornoAgente(_red(), P, modos={'AL9': 'recalibracion'})


def test_114_rf128_mappo_lee_el_modo_por_el_codigo_del_alimentador():
    """114:RF-128, 114:RF-109 — 'recalibracion_sin_cambios_fisicos': MAPPO-GAT y MASAC leen el modo con la misma clave,
    el código del alimentador. Antes MAPPO-GAT solo entendía la zona (el id del acoplador de cabecera) y tiraba sin aviso
    ``{'AL2': 'recalibracion'}``: seguía ofreciendo obras donde MASAC ya no."""
    from convertersmartgrid.adaptadores.madrl_obras import EntornoError, EntornoObras, zonas_por_alimentador

    g = _red(enlace=False)
    zonas = zonas_por_alimentador(g)
    assert sorted(zonas) == ['AL1CAB', 'AL2CAB']
    libre = EntornoObras(g, zonas, OBRAS)
    assert libre.mascara('AL2CAB').sum() > 1, 'AL2 cargado: la escalera ofrece obras'
    e = EntornoObras(g, zonas, OBRAS, modos={'AL2': 'recalibracion'})
    assert e.modos == {'AL1CAB': 'desde_cero', 'AL2CAB': 'recalibracion'}
    assert e.mascara('AL2CAB').sum() == 1
    with pytest.raises(EntornoError, match='no es ningún alimentador'):
        EntornoObras(g, zonas, OBRAS, modos={'PE101': 'recalibracion'})


def test_114_rf128_la_regla_de_referencia_respeta_protegidos_y_modos():
    """114:RF-128, 114:RF-112 — 'obras_del_operador_vinculantes': la escalera con que se compara al agente en sombra
    usa los mismos protegidos y modos que él. Con ``masac_agente.py sombra --protegido`` la regla ponía su obra en lo
    que el operador había vetado y «acierta la regla» se decidía con ella."""
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente
    from convertersmartgrid.adaptadores.masac_sombra import regla_actual

    g = _red(enlace=False)
    libre = regla_actual(EntornoAgente(g, P), 'escalera')
    assert libre['obras'], 'AL2 cargado: la escalera pone obras'
    vetado = libre['obras'][0].rsplit(':', 1)[1]          # «zona:tipo:elemento»
    con_veto = regla_actual(EntornoAgente(g, P, protegidos=[vetado]), 'escalera')
    assert con_veto['obras'] and all(o.rsplit(':', 1)[1] != vetado for o in con_veto['obras'])
    assert regla_actual(EntornoAgente(g, P, modos={'AL2': 'recalibracion'}), 'escalera')['obras'] == []


def test_114_rf129_las_maniobras_sin_uso_se_dicen():
    """114:RF-129, 114:RF-111 — 'maniobras_solo_en_interruptor_o_seccionador': un acoplador sin uso en el grafo se
    admite diciendo que no consta; los tres llamadores tiraban ese «no consta» que pide la RF-111."""
    from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente
    from convertersmartgrid.adaptadores.masac_transferencias import estudios_de_la_red

    sin = estudios_de_la_red(_red())
    assert sin[0]['maniobras_sin_uso'] == ['ENL']
    g = _red()
    for r in g['ramas']:
        if r['clase'] == 'ElmCoup':
            r['uso'] = 'dct'
    assert 'maniobras_sin_uso' not in estudios_de_la_red(g)[0]
    assert EntornoAgente(_red(), _solo_transferencias()).maniobras_sin_uso == {'ENL', 'AL2SEC'}
    assert EntornoAgente(g, _solo_transferencias()).maniobras_sin_uso == set()

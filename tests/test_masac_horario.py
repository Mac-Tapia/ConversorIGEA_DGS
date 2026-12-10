"""Spec 114, RF-44 (T15): el control del agente en los módulos del conversor, en sombra, hora a hora.

(a) la conmutación horaria de los bancos frente a los bancos fijos que limita el valle (073); (b) las tomas de los
transformadores de SET y las consignas de barra frente a lo que fija la calibración (014, 021:RF-79); (d) el perfil de
tensión de las 24 horas del día de máxima en «Sin proyecto» y «Con proyecto», con pérdidas y violaciones por hora (094).
Cada módulo tiene su entorno de 24 horas con la curva de cada alimentador, su factibilidad (RF-34 con sus propias
acciones) y su puerta frente al método actual, que se llama sin reescribirlo. La (c), las transferencias, es la T26.

La red sintética es pequeña y deliberada: un alimentador largo (AL1) con un banco fijo en su cola que lo sostiene en la
máxima y lo pasa de 1,05 p.u. en el valle, y otro corto (AL2). Un agente que desconecta el banco en el valle gana a los
bancos fijos; uno que lo desconecta en la punta pierde. Con la red real (``CSG_RED_SISTEMA``) se forman los tres entornos
con la curva de forma tipo y el factor de valle medido del proyecto, y el método frente a sí mismo empata.
"""
from __future__ import annotations

import copy
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import ParametrosAgente

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=2, max_pasos=5)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4, paso_consigna_pu=0.01)

#: La curva del día de máxima de cada alimentador: valle de madrugada, punta a las 19 h.
CURVA_AL1 = (0.45, 0.4, 0.35, 0.3, 0.25, 0.3, 0.4, 0.55, 0.65, 0.7, 0.75, 0.75,
             0.7, 0.7, 0.7, 0.7, 0.75, 0.85, 0.95, 1.0, 0.95, 0.85, 0.7, 0.55)
CURVA_AL2 = (0.5, 0.45, 0.4, 0.4, 0.35, 0.4, 0.6, 0.8, 0.9, 1.0, 0.95, 0.9,
             0.85, 0.85, 0.8, 0.8, 0.8, 0.85, 0.9, 0.9, 0.85, 0.75, 0.65, 0.55)
CURVAS = {'AL1': CURVA_AL1, 'AL2': CURVA_AL2}
PUNTA = 19


def _mh():
    """El módulo, pedido así para que sin él la prueba falle por su aserción y no por un error de importación."""
    try:
        return importlib.import_module('convertersmartgrid.adaptadores.masac_horario')
    except ModuleNotFoundError as exc:
        pytest.fail(f'sin el entorno horario de la 114 (RF-44): {exc}')


def _red(*, banco=1.8, carga=0.3, u=1.02, n=8):
    """Fuente de 60 kV, transformador de SET con toma declarada, AL1 (``n`` barras de ``carga`` MW, banco fijo de
    ``banco`` Mvar en su penúltima barra) y AL2 corto y ligero."""
    nodos = {'F': {'kv': 60.0, 'fuente': True, 'v_pu': u}, 'A': {'kv': 60.0}, 'B': {'kv': 10.0}}
    ramas = [{'id': 'LT', 'clase': 'ElmLne', 'desde': 'F', 'hasta': 'A', 'r_ohm': 1.0, 'x_ohm': 3.0, 'inom_ka': 0.4,
              'km': 10.0, 'cerrada': True},
             {'id': 'TR', 'clase': 'ElmTr2', 'desde': 'A', 'hasta': 'B', 'r_ohm': 1.44, 'x_ohm': 14.4, 'inom_ka': 0.24,
              'u_desde_kv': 60.0, 'u_hasta_kv': 10.0, 'cerrada': True,
              'toma': {'paso_pct': 1.25, 'posicion': 0, 'neutra': 0, 'lado': 0, 'minimo': -8, 'maximo': 8}}]
    for nombre, k, c in (('AL1', n, carga), ('AL2', 4, 0.1)):
        for i in range(k):
            pc = c if i else 0.0
            nodos[f'{nombre}_{i}'] = {'kv': 10.0, 'carga_p_mw': pc, 'carga_q_mvar': pc * 0.6, 'p_mw': pc,
                                      'q_mvar': pc * 0.6, 'banco_q_mvar': 0.0}
        ramas.append({'id': f'{nombre}CAB', 'clase': 'ElmCoup', 'desde': 'B', 'hasta': f'{nombre}_0', 'cerrada': True,
                      'alimentador': nombre})
        for i in range(k - 1):
            ramas.append({'id': f'{nombre}L{i}', 'clase': 'ElmLne', 'desde': f'{nombre}_{i}',
                          'hasta': f'{nombre}_{i + 1}', 'r_ohm': 0.5, 'x_ohm': 0.4, 'inom_ka': 0.3, 'km': 1.5,
                          'cerrada': True})
    if banco:
        d = nodos[f'AL1_{n - 2}']
        d['banco_q_mvar'] = banco
        d['q_mvar'] -= banco
    return {'nodos': nodos, 'ramas': ramas}


def _con_carga_nueva(grafo, mw=0.6):
    """«Con proyecto»: la misma red con una carga nueva al final de AL1."""
    g = copy.deepcopy(grafo)
    ultima = max((n for n in g['nodos'] if n.startswith('AL1_')), key=lambda n: int(n.split('_')[1]))
    d = g['nodos'][ultima]
    d.update(carga_p_mw=d['carga_p_mw'] + mw, carga_q_mvar=d['carga_q_mvar'] + mw * 0.6,
             p_mw=d['p_mw'] + mw, q_mvar=d['q_mvar'] + mw * 0.6)
    return g


def _hora(entorno):
    return entorno.hora


# ------------------------------------------------------------------ curvas y valle
def test_114_rf44_la_curva_de_cada_alimentador_es_de_24_horas_y_se_pide_entera():
    """114:RF-44 — cada alimentador con su curva de las 24 horas del día de máxima, normalizada a su máxima; uno sin
    curva o con otro número de horas es un error que lo nombra, no una curva plana callada (117:RF-19)."""
    mh = _mh()
    curvas = mh.curvas_del_dia({'AL1': [2 * x for x in CURVA_AL1], 'AL2': CURVA_AL2}, ['AL1', 'AL2'])
    assert len(curvas['AL1']) == mh.HORAS == 24 and max(curvas['AL1']) == pytest.approx(1.0)
    assert curvas['AL1'][4] == pytest.approx(0.25)
    with pytest.raises(mh.EntornoHorarioError, match='AL2'):
        mh.curvas_del_dia({'AL1': CURVA_AL1}, ['AL1', 'AL2'])
    with pytest.raises(mh.EntornoHorarioError, match='24'):
        mh.curvas_del_dia({'AL1': CURVA_AL1[:23]}, ['AL1'])
    with pytest.raises(mh.EntornoHorarioError, match='AL1'):
        mh.curvas_del_dia({'AL1': [0.0] * 24}, ['AL1'])


def test_114_rf44_la_curva_sale_del_dia_de_maxima_de_los_registros():
    """114:RF-44 — de los registros de cabecera de cada alimentador, el día de la mayor suma y la media de cada hora de
    ese día, sobre su máxima."""
    from datetime import datetime, timedelta

    mh = _mh()
    inicio = datetime(2026, 3, 1)  # noqa: DTZ001 - la medición de cabecera va sin zona
    registros = {}
    for a, curva in CURVAS.items():
        filas = []
        for dia, escala in ((0, 0.8), (1, 1.0), (2, 0.9)):
            for h in range(24):
                for cuarto in range(4):
                    t = inicio + timedelta(days=dia, hours=h, minutes=15 * cuarto)
                    filas.append((t, 1000.0 * escala * curva[h], None))
        registros[a] = filas
    curvas, dia = mh.curvas_de_registros(registros)
    assert dia == '2026-03-02'
    assert curvas['AL1'] == pytest.approx(CURVA_AL1) and curvas['AL2'] == pytest.approx(CURVA_AL2)


def test_114_rf44_las_horas_de_valle_las_da_la_regla_de_la_073():
    """114:RF-44, 073:RF-42 — las horas de valle del día son las que no pasan del punto con que la 073 comprueba los
    bancos (``valle_de_alcance``, la demanda media sin ceros), sumando los alimentadores."""
    mh = _mh()
    horas, info = mh.horas_de_valle(mh.curvas_del_dia(CURVAS, CURVAS))
    assert 4 in horas and PUNTA not in horas and 9 not in horas
    assert info['comprobado'] is True and info['punto_kw'] > 0


# ------------------------------------------------------------------ (a) bancos
def test_114_rf44_a_entorno_de_bancos_de_24_horas():
    """114:RF-44 (a) — un agente por alimentador con bancos, que conecta o desconecta cada uno cada hora; el episodio
    son las 24 horas, la API es la de ``ParallelEnv`` y la red de entrada no se toca (RF-7)."""
    mh = _mh()
    red = _red()
    copia = copy.deepcopy(red)
    e = mh.EntornoHorario(red, CURVAS, P, 'bancos')
    assert e.possible_agents == ['alimentador:AL1']
    assert e.action_space('alimentador:AL1').n == 2
    obs, _infos = e.reset(seed=1)
    assert set(obs) == {'alimentador:AL1'} and obs['alimentador:AL1']['action_mask'].sum() == 2
    pasos = 0
    while e.agents:
        obs, _recompensas, terminados, _truncados, _infos = e.step({'alimentador:AL1': 1})
        pasos += 1
    assert pasos == 24 and all(terminados.values())
    assert red == copia


def test_114_rf44_a_sin_bancos_no_hay_entorno():
    """114:RF-44 (a), RF-61 — sin ningún banco ni existente ni nuevo, el entorno no se forma y lo dice."""
    mh = _mh()
    with pytest.raises(mh.EntornoHorarioError, match='banco'):
        mh.EntornoHorario(_red(banco=0.0), CURVAS, P, 'bancos')


def test_114_rf44_a_bancos_nuevos_entran_como_acciones():
    """114:RF-44 (a) — los bancos nuevos (los que dejó la escalera) se conmutan igual que los existentes."""
    mh = _mh()
    e = mh.EntornoHorario(_red(banco=0.0), CURVAS, P, 'bancos', bancos_nuevos={'AL1_4': 0.9})
    assert e.possible_agents == ['alimentador:AL1'] and e.action_space('alimentador:AL1').n == 2


def test_114_rf44_a_factible_con_sus_propias_acciones():
    """114:RF-44 (a), RF-34 — con la conmutación de sus bancos la red llega a norma cada hora (la sobretensión de
    valle de los bancos fijos se corrige desconectándolos); con una carga que ningún banco sostiene, no es factible y
    dice la hora y la violación."""
    mh = _mh()
    r = mh.factibilidad_horaria(mh.EntornoHorario(_red(), CURVAS, P, 'bancos'))
    assert r['factible'] is True, r['motivo']
    malo = mh.factibilidad_horaria(mh.EntornoHorario(_red(carga=0.8, banco=0.3), CURVAS, P, 'bancos'))
    assert malo['factible'] is False and malo['sin_accion']
    assert any(x['hora'] == PUNTA for x in malo['sin_accion'])
    assert 'subtensión' in malo['motivo'] and f'{PUNTA} h' in malo['motivo']


def test_114_rf44_a_puerta_frente_a_los_bancos_fijos():
    """114:RF-44 (a), RF-7, 073:RF-17 — en sombra, la conmutación que desconecta el banco en el valle gana a los bancos
    fijos (menos horas fuera de norma); la que lo desconecta en la punta pierde por la regla de la 073 en esa hora; el
    método frente a sí mismo empata. Nada se aplica."""
    mh = _mh()
    red = _red()
    copia = copy.deepcopy(red)
    e = mh.EntornoHorario(red, CURVAS, P, 'bancos')

    def en_valle_fuera(_a, _o, _m):
        return 0 if e.hora in e.horas_valle else 1

    def en_punta_fuera(_a, _o, _m):
        return 0 if e.hora == PUNTA else 1

    bueno = mh.puerta_horaria(e, en_valle_fuera)
    assert bueno['veredicto'] == 'agente' and bueno['gana'] is True
    assert bueno['en_sombra'] is True and bueno['aplicado'] is False
    assert bueno['agente']['horas_fuera_de_norma'] < bueno['metodo']['horas_fuera_de_norma']
    assert bueno['agente']['maniobras'] > 0 and '073' in bueno['regla']
    malo = mh.puerta_horaria(e, en_punta_fuera)
    assert malo['veredicto'] == 'metodo' and any(x['hora'] == PUNTA for x in malo['peor_por_hora'])
    assert mh.puerta_horaria(e, mh.regla_del_metodo(e))['veredicto'] == 'empate'
    assert red == copia


# ------------------------------------------------------------------ (b) tomas y consignas
def test_114_rf44_b_entorno_de_tomas_y_consignas():
    """114:RF-44 (b) — la SET mueve la toma de su transformador (si declara paso y límites) y el sistema la consigna
    de su fuente; el método es lo que fija la calibración: la toma de la red y la consigna que da
    ``consigna_de_la_fuente`` (021:RF-79)."""
    mh = _mh()
    e = mh.EntornoHorario(_red(banco=0.0, u=1.0), CURVAS, P, 'tomas', consignas_pu=(0.98, 1.0, 1.02, 1.04, 1.05))
    assert e.possible_agents == ['set:TR', 'sistema:F']
    assert e.action_space('set:TR').n == 17 and e.action_space('sistema:F').n == 5
    metodo = e.acciones_del_metodo()
    assert e.valor('set:TR', metodo['set:TR']) == 0 and e.valor('sistema:F', metodo['sistema:F']) == pytest.approx(1.0)


def test_114_rf44_b_sin_tomas_ni_consignas_no_hay_entorno():
    """114:RF-44 (b), RF-61 — sin toma declarada ni consignas que probar, el entorno no se forma y lo dice."""
    mh = _mh()
    red = _red(banco=0.0)
    del red['ramas'][1]['toma']
    p = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0)
    with pytest.raises(mh.EntornoHorarioError, match='toma'):
        mh.EntornoHorario(red, CURVAS, p, 'tomas')


def test_114_rf44_b_factible_y_puerta_frente_a_la_calibracion():
    """114:RF-44 (b), RF-34, RF-7 — con la consigna de la calibración la cola de AL1 baja de 0,95 p.u. en la punta;
    subirla en las horas de más demanda la deja en norma y gana a la calibración; bajarla en la punta pierde."""
    mh = _mh()
    e = mh.EntornoHorario(_red(banco=0.0, u=1.0), CURVAS, P, 'tomas', consignas_pu=(0.98, 1.0, 1.02, 1.04, 1.05))
    r = mh.factibilidad_horaria(e)
    assert r['factible'] is True, r['motivo']
    metodo = e.acciones_del_metodo()

    def alta_en_punta(a, _o, _m):
        if a == 'sistema:F':
            return 4 if CURVA_AL1[e.hora] >= 0.7 else metodo[a]
        return metodo[a]

    def baja_en_punta(a, _o, _m):
        if a == 'sistema:F':
            return 0 if e.hora == PUNTA else metodo[a]
        return metodo[a]

    bueno = mh.puerta_horaria(e, alta_en_punta)
    assert bueno['veredicto'] == 'agente', bueno
    assert bueno['metodo']['horas_fuera_de_norma'] > 0 and bueno['agente']['horas_fuera_de_norma'] == 0
    assert '014' in bueno['regla']
    assert mh.puerta_horaria(e, baja_en_punta)['veredicto'] == 'metodo'


def test_114_rf44_b_la_toma_mueve_la_tension():
    """114:RF-44 (b) — subir la toma del transformador de la SET cambia la tensión de los alimentadores en el flujo."""
    mh = _mh()
    e = mh.EntornoHorario(_red(banco=0.0, u=1.0), CURVAS, P, 'tomas', consignas_pu=(1.0,))
    metodo = e.acciones_del_metodo()
    base = e.medir(0, PUNTA, metodo)
    otra = e.medir(0, PUNTA, {**metodo, 'set:TR': 0})
    assert otra.vm_min != pytest.approx(base.vm_min)


# ------------------------------------------------------------------ (d) perfil de 24 horas
def test_114_rf44_d_perfil_de_24_horas_en_los_dos_casos():
    """114:RF-44 (d) — el perfil de las 24 horas en «Sin proyecto» y «Con proyecto», con pérdidas y violaciones por
    hora, bajo el control conjunto de bancos, tomas y consignas; sin «Con proyecto», solo el primero y se dice."""
    mh = _mh()
    red = _red()
    e = mh.EntornoHorario(red, CURVAS, P, 'perfil', con_proyecto=_con_carga_nueva(red),
                          consignas_pu=(1.0, 1.02, 1.04))
    assert e.casos == ['sin_proyecto', 'con_proyecto']
    assert {'alimentador:AL1', 'set:TR', 'sistema:F'} <= set(e.possible_agents)
    jugado = mh.jugar_horario(e, mh.regla_del_metodo(e))
    assert len(jugado['filas']) == 48
    fila = jugado['filas'][24 + PUNTA]
    assert fila['caso'] == 'con_proyecto' and fila['hora'] == PUNTA
    for clave in ('perdidas_kw', 'violaciones', 'vm_min', 'vm_max', 'bajo_limite', 'sobre_limite', 'en_norma'):
        assert clave in fila
    assert set(jugado['resumen']['por_caso']) == {'sin_proyecto', 'con_proyecto'}
    assert jugado['resumen']['por_caso']['con_proyecto']['energia_perdida_kwh'] > \
        jugado['resumen']['por_caso']['sin_proyecto']['energia_perdida_kwh']
    solo = mh.EntornoHorario(red, CURVAS, P, 'perfil', consignas_pu=(1.0, 1.02))
    assert solo.casos == ['sin_proyecto'] and any('Con proyecto' in a for a in solo.avisos)


def test_114_rf44_d_puerta_con_el_perfil_de_la_094():
    """114:RF-44 (d), 094:RF-13, RF-14 — la puerta compara el perfil completo de cada hora y caso con
    ``perfil_tension.comparar``: la referencia horaria nunca deja más barras fuera que el método y le gana; desconectar
    el banco en la punta deja más barras bajo el límite y pierde."""
    mh = _mh()
    red = _red()
    e = mh.EntornoHorario(red, CURVAS, P, 'perfil', con_proyecto=_con_carga_nueva(red), consignas_pu=(1.0, 1.02, 1.04))
    assert mh.factibilidad_horaria(e)['factible'] is True
    ref = mh.puerta_horaria(e, mh.politica_de_referencia(e))
    assert ref['veredicto'] == 'agente' and '094' in ref['regla']
    metodo = e.acciones_del_metodo()

    def sin_banco_en_punta(a, _o, _m):
        return 0 if a == 'alimentador:AL1' and e.hora == PUNTA else metodo[a]

    malo = mh.puerta_horaria(e, sin_banco_en_punta)
    assert malo['veredicto'] == 'metodo' and any(x['hora'] == PUNTA for x in malo['peor_por_hora'])


def test_114_rf44_la_referencia_nunca_pierde_frente_al_metodo():
    """114:RF-44, RF-62 — la referencia de cada hora (todas las combinaciones de las acciones del módulo, mientras no
    pasen de 256) nunca pierde la puerta: el método es una de las combinaciones."""
    mh = _mh()
    for modulo, extra in (('bancos', {}), ('tomas', {'consignas_pu': (0.98, 1.0, 1.02)})):
        e = mh.EntornoHorario(_red(), CURVAS, P, modulo, **extra)
        assert mh.puerta_horaria(e, mh.politica_de_referencia(e))['veredicto'] in ('agente', 'empate')


def test_114_rf44_modulo_desconocido():
    """114:RF-44 — los módulos horarios son (a) bancos, (b) tomas y (d) perfil; la (c) es la T26."""
    mh = _mh()
    assert mh.MODULOS == ('bancos', 'tomas', 'perfil')
    with pytest.raises(mh.EntornoHorarioError, match='transferencias'):
        mh.EntornoHorario(_red(), CURVAS, P, 'transferencias')


# ------------------------------------------------------------------ la herramienta
def test_114_rf44_la_orden_horario_de_masac_agente(tmp_path):
    """114:RF-44 — ``tools/masac_agente.py horario`` forma el entorno del módulo desde ficheros, dice su factibilidad
    y la puerta de la referencia frente al método actual, sin aplicar nada."""
    from dataclasses import asdict

    repo = Path(__file__).resolve().parents[1]
    (tmp_path / 'grafo.json').write_text(json.dumps(_red()), encoding='utf-8')
    (tmp_path / 'parametros.json').write_text(json.dumps(asdict(P)), encoding='utf-8')
    (tmp_path / 'curvas.json').write_text(json.dumps(CURVAS), encoding='utf-8')
    salida = tmp_path / 'r.json'
    orden = [sys.executable, str(repo / 'tools' / 'masac_agente.py'), 'horario', '--grafo', str(tmp_path / 'grafo.json'),
             '--parametros', str(tmp_path / 'parametros.json'), '--curvas', str(tmp_path / 'curvas.json'),
             '--modulo', 'bancos', '--salida', str(salida)]
    r = subprocess.run(orden, check=False, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=600, cwd=repo,
                       env={**os.environ, 'PYTHONPATH': str(repo / 'src')})
    assert r.returncode == 0, (r.stdout[-2000:], r.stderr[-2000:])
    datos = json.loads(salida.read_text(encoding='utf-8'))
    assert datos['factibilidad']['factible'] is True and datos['puerta']['aplicado'] is False
    assert datos['puerta']['veredicto'] in ('agente', 'empate')


# ------------------------------------------------------------------ la red real (CSG_RED_SISTEMA)
RED_REAL = os.environ.get('CSG_RED_SISTEMA', '')


def _curva_tipo(factor_valle: float) -> tuple[float, ...]:
    """La forma tipo del día de máxima con el factor de valle medido del proyecto: la carpeta de la red real no trae
    la curva de cada alimentador, que en la web sale de su medición de cabecera (``curvas_de_registros``)."""
    base = CURVA_AL1
    lo = min(base)
    return tuple(factor_valle + (x - lo) * (1.0 - factor_valle) / (1.0 - lo) for x in base)


@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
def test_114_rf44_los_tres_entornos_en_la_red_real():
    """114:RF-44 — en la red real, el alimentador con más bancos forma los tres entornos horarios (bancos, consigna y
    perfil) con sus 24 horas; su factibilidad responde con su motivo y el método frente a sí mismo empata."""
    from convertersmartgrid.adaptadores.madrl_obras import subred
    from convertersmartgrid.adaptadores.masac_entorno import parametros_de
    from convertersmartgrid.adaptadores.motores_estudio.red import alimentadores

    mh = _mh()
    carpeta = Path(RED_REAL)
    grafo = json.loads((carpeta / 'grafo.json').read_text(encoding='utf-8'))
    datos = json.loads((carpeta / 'parametros.json').read_text(encoding='utf-8'))
    p = parametros_de(datos)
    zonas = alimentadores(grafo)
    con_bancos = {a: sum(1 for n in b if float(grafo['nodos'][n].get('banco_q_mvar') or 0) > 0) for a, b in zonas.items()}
    elegido = max(sorted(con_bancos), key=lambda a: (min(con_bancos[a], mh.MAX_BANCOS_POR_AGENTE), -len(zonas[a])))
    assert 0 < con_bancos[elegido] <= mh.MAX_BANCOS_POR_AGENTE
    red = subred(grafo, set(zonas[elegido]))
    curvas = {a: _curva_tipo(float(datos.get('factor_valle') or 0.4)) for a in alimentadores(red)}
    u = [float(d.get('v_pu') or 1.0) for d in red['nodos'].values() if d.get('fuente')]
    consignas = tuple(sorted({round(u[0] + k * 0.01, 4) for k in (-1, 0, 1)}))
    for modulo in mh.MODULOS:
        e = mh.EntornoHorario(red, curvas, p, modulo, consignas_pu=consignas)
        r = mh.factibilidad_horaria(e)
        assert isinstance(r['factible'], bool) and (r['factible'] or r['motivo'])
        jugado = mh.jugar_horario(e, mh.regla_del_metodo(e))
        assert len(jugado['filas']) == 24 * len(e.casos)
        assert all(f['converge'] for f in jugado['filas'])
        assert mh.puerta_horaria(e, mh.regla_del_metodo(e))['veredicto'] == 'empate'

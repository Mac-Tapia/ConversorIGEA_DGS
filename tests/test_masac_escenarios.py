"""Spec 114 (lote L14): el paso por subred, los estudios de transferencia de una red, los escenarios de demanda desde
las curvas propias y las transferencias no declaradas en la observación de la SET.

Redes sintéticas sorteadas (``red_sintetica``) y la de transferencias de ``test_masac_transferencias``; la red real de un
sistema, con ``CSG_RED_SISTEMA`` (114 T13). Nada entrena: son el entorno, sus medidas y sus escenarios.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path

import numpy as np
import pytest

from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.adaptadores.masac_entorno import (
    NADA,
    EntornoAgente,
    EntornoAgenteError,
    MotorAbierto,
    ParametrosAgente,
    dimensiones_de,
    parametros_de,
    red_sintetica,
)

OBRAS = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, costo_terna_km=20.0, candidatos=3, max_bancos=3, max_pasos=4)
P = ParametrosAgente(obras=OBRAS, costo_maniobra=1.0, costo_perdidas_mw=5.0, factor_valle=0.4)


class _Contador(MotorAbierto):
    """El motor abierto que anota el tamaño de cada red que resuelve."""

    def __init__(self) -> None:
        super().__init__()
        self.barras: list[int] = []

    def predecir(self, grafo):
        self.barras.append(len(grafo.get('nodos') or {}))
        return super().predecir(grafo)


def _red(semilla: int, carga: float):
    rng = np.random.default_rng(semilla)
    return red_sintetica(semilla, sistemas=1, sets=1, alimentadores=int(rng.integers(2, 5)), barras=int(rng.integers(6, 10)),
                         carga_mw=carga)


# ------------------------------------------------------------------ 114:RF-41 y RF-92, paso por subred
@pytest.mark.parametrize('semilla', [3, 17, 29])
def test_el_paso_de_un_alimentador_se_mide_por_su_subred_y_cerca_de_la_red_entera(semilla):
    """114:RF-41, 114:RF-92 — con ``por_subred`` el paso de una obra resuelve solo la subred del alimentador (antes y después) y la
    medida combinada queda a menos de 0,005 p.u. de la red entera en cada barra."""
    grafo = _red(semilla, 0.3)
    contador = _Contador()
    e = EntornoAgente(grafo, P, evaluador=contador, por_subred=True)
    obs, _ = e.reset(seed=1)
    fuera = [a for a in e.agents if a.startswith('alimentador:') and obs[a]['action_mask'][2]]
    assert fuera, 'la red sorteada tiene que partir con un alimentador fuera de norma'
    contador.barras.clear()
    obs, _r, terminados, truncados, _i = e.step({a: 2 if a == fuera[0] else NADA for a in e.agents})
    total = len(grafo['nodos'])
    if not (any(terminados.values()) or any(truncados.values())):
        assert contador.barras and max(contador.barras) < total
        assert e.estado.motor.endswith('(subred)')
        assert e.flujos_subred == 2
        entera = e.medir(e.grafo, e.bancos_agregados)
        assert max(abs(e.estado.tension[n] - entera.tension[n]) for n in entera.tension) < 0.005
        assert e.estado.por_agente[fuera[0]].vm_min == pytest.approx(entera.por_agente[fuera[0]].vm_min, abs=0.005)


def test_al_terminar_el_episodio_se_mide_la_red_entera():
    """114:RF-41, 114:RF-92 — el sistema entero solo al terminar: el último paso lo mide la red completa, no la subred."""
    grafo = _red(5, 0.3)
    contador = _Contador()
    e = EntornoAgente(grafo, P, evaluador=contador, por_subred=True)
    obs, _ = e.reset(seed=1)
    while e.agents:
        contador.barras.clear()
        acciones = {a: 1 if a.startswith('alimentador:') and obs[a]['action_mask'][1] else NADA for a in e.agents}
        obs, *_ = e.step(acciones)
    assert len(grafo['nodos']) in contador.barras
    assert not e.estado.motor.endswith('(subred)')
    final = e.medir(e.grafo, e.bancos_agregados)
    assert e.estado.en_norma == final.en_norma and e.estado.tension == final.tension


def test_sin_por_subred_o_con_una_maniobra_el_paso_es_de_la_red_entera():
    """114:RF-41, 114:RF-92 — por defecto (la sombra y las puertas) y en un paso con toma o transferencia, la red entera."""
    grafo = _red(11, 0.5)
    contador = _Contador()
    e = EntornoAgente(grafo, P, evaluador=contador)
    obs, _ = e.reset(seed=1)
    contador.barras.clear()
    # La primera obra que deja la máscara: con un hueco fijo que no estaba abierto, el paso no hacía nada (114:RF-169).
    hacer = {a: int(np.flatnonzero(obs[a]['action_mask'])[1]) for a in e.agents
             if a.startswith('alimentador:') and obs[a]['action_mask'][1:].any()}
    assert hacer
    e.step(hacer)
    assert set(contador.barras) == {len(grafo['nodos'])} and e.flujos_subred == 0
    tomas = EntornoAgente(grafo, P, evaluador=_Contador(), por_subred=True)
    obs, _ = tomas.reset(seed=1)
    sets = [a for a in tomas.agents if a.startswith('set:') and obs[a]['action_mask'][1:].any()]
    if sets:
        accion = int(np.flatnonzero(obs[sets[0]]['action_mask'][1:])[0]) + 1
        tomas.step({a: accion if a == sets[0] else (2 if a.startswith('alimentador:') and obs[a]['action_mask'][2]
                                                     else NADA) for a in tomas.agents})
        assert tomas.flujos_subred == 0 and not tomas.estado.motor.endswith('(subred)')


# ------------------------------------------------------------------ 114:RF-91, estudios de una red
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


def _red_transferencias():
    """AL1 y AL2 en la SET X con su enlace; AL3 en la SET Y de otro sistema, enlazada con AL1; AL4 sin enlace.
    AL3 no tiene seccionador hacia su cabecera: el par AL1–AL3 solo puede ceder AL1, que tampoco lo tiene."""
    nodos, ramas = {}, []
    _set('X', nodos, ramas)
    _set('Y', nodos, ramas)
    _alimentador('AL1', 'XB', 3, 0.05, nodos, ramas)
    _alimentador('AL2', 'XB', 7, 0.5, nodos, ramas, seccionador=2)
    _alimentador('AL3', 'YB', 4, 0.05, nodos, ramas)
    _alimentador('AL4', 'YB', 3, 0.05, nodos, ramas)
    ramas.append(_maniobra('ENL12', 'AL11', 'AL24', cerrada=False))
    ramas.append(_maniobra('ENL13', 'AL12', 'AL33', cerrada=False))
    ramas.append(_maniobra('ENLOP', 'AL22', 'AL42', cerrada=False, operador=True))     # protegida: no cuenta
    return {'nodos': nodos, 'ramas': ramas}


def test_los_estudios_de_la_red_son_los_pares_con_una_maniobra_abierta_entre_ellos():
    """114:RF-91 — una pasada por las ramas: de un mismo sistema y entre sistemas; lo protegido no cuenta."""
    from convertersmartgrid.adaptadores.masac_transferencias import estudios_de_la_red

    estudios = estudios_de_la_red(_red_transferencias())
    assert [(e['alimentadores'], e['mismo_sistema'], e['maniobras']) for e in estudios] == [
        (['AL1', 'AL2'], True, ['ENL12']), (['AL1', 'AL3'], False, ['ENL13'])]
    assert estudios[1]['sistemas'] == ['XF', 'YF']
    assert estudios_de_la_red(_red_transferencias(), protegidos=['ENL13'])[-1]['alimentadores'] == ['AL1', 'AL2']
    # Las redes sorteadas: cada enlace entre alimentadores es un estudio, sea cual sea su tamaño.
    for semilla in (2, 9):
        red = red_sintetica(semilla, sistemas=1)
        enlaces = [r for r in red['ramas'] if not r['cerrada']]
        assert sum(len(e['maniobras']) for e in estudios_de_la_red(red)) == len(enlaces)


def test_la_referencia_de_la_red_sin_entrenar_y_el_motivo_del_que_no_forma_su_entorno():
    """114:RF-91, 114:RF-62, 114:RF-61 — la referencia exhaustiva de uno de cada clase, y por qué no el otro."""
    from convertersmartgrid.adaptadores.masac_transferencias import referencias_de_la_red

    r = referencias_de_la_red(_red_transferencias(), P)
    assert (r['estudios'], r['mismo_sistema'], r['entre_sistemas']) == (2, 1, 1)
    mismo, entre = r['elegidos']
    assert mismo['referencia']['en_norma'] and mismo['referencia']['obras'] == ['transferencia:ENL12|AL2SEC']
    assert 'referencia' not in entre and 'no hay ninguna transferencia posible' in entre['motivo']


def test_la_orden_estudios_dice_si_la_red_no_tiene_transferencias(tmp_path, capsys):
    """114:RF-91 — ``tools/masac_agente.py estudios``: la referencia con transferencias; sin enlaces, 2 y por qué."""
    import importlib.util

    spec = importlib.util.spec_from_file_location('masac_agente', Path(__file__).parents[1] / 'tools' / 'masac_agente.py')
    herramienta = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(herramienta)
    parametros = tmp_path / 'parametros.json'
    from dataclasses import asdict

    parametros.write_text(json.dumps(asdict(P)), encoding='utf-8')
    con = tmp_path / 'con.json'
    con.write_text(json.dumps(_red_transferencias()), encoding='utf-8')
    salida = tmp_path / 'estudios.json'
    assert herramienta.main(['estudios', '--grafo', str(con), '--parametros', str(parametros), '--salida', str(salida)]) == 0
    assert json.loads(salida.read_text(encoding='utf-8'))['estudios'] == 2
    sin = tmp_path / 'sin.json'
    red = _red_transferencias()
    red['ramas'] = [x for x in red['ramas'] if x['cerrada']]
    sin.write_text(json.dumps(red), encoding='utf-8')
    assert herramienta.main(['estudios', '--grafo', str(sin), '--parametros', str(parametros)]) == 2
    assert 'ninguna maniobra abierta entre dos alimentadores' in capsys.readouterr().out


def test_los_estudios_en_la_red_real_de_un_sistema():
    """114:RF-91 — en la red real (CSG_RED_SISTEMA) cada estudio une dos alimentadores suyos por maniobras abiertas, y
    cada elegido trae su referencia o el motivo por el que no forma su entorno."""
    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA: la carpeta con grafo.json y parametros.json de un sistema real')
    from convertersmartgrid.adaptadores.masac_entorno import jerarquia
    from convertersmartgrid.adaptadores.masac_transferencias import estudios_de_la_red, referencias_de_la_red

    grafo = json.loads((Path(carpeta) / 'grafo.json').read_text(encoding='utf-8'))
    p = parametros_de(json.loads((Path(carpeta) / 'parametros.json').read_text(encoding='utf-8')))
    codigos = {ag.codigo for ag in jerarquia(grafo).values() if ag.nivel == 'alimentador'}
    ramas = {str(r['id']): r for r in grafo['ramas']}
    estudios = estudios_de_la_red(grafo)
    for e in estudios:
        assert set(e['alimentadores']) <= codigos
        assert all(ramas[m]['clase'] == 'ElmCoup' and not ramas[m].get('cerrada', True) for m in e['maniobras'])
    r = referencias_de_la_red(grafo, p)
    assert r['estudios'] == len(estudios)
    assert all(('referencia' in e) != ('motivo' in e) for e in r['elegidos'])


# ------------------------------------------------------------------ 114:RF-93 a RF-95, escenarios desde el patrón
def _curvas(rng, alimentadores=3, anios=(2023, 2024, 2025), puntos=96):
    curvas = {}
    for k in range(alimentadores):
        base = float(rng.uniform(1000, 3000))
        dia = 0.6 + 0.4 * np.sin(np.linspace(0, np.pi, puntos))
        curvas[f'AL{k}'] = {a: list(base * (1.04 + 0.01 * k) ** i * dia) for i, a in enumerate(anios)}
    return curvas


def test_el_patron_sale_de_los_anios_consecutivos_medidos():
    """114:RF-93 — una tasa por alimentador y par de años consecutivos; el valle por su cuantil, no por un corte."""
    from convertersmartgrid.adaptadores.masac_escenarios import patron_de_curvas

    rng = np.random.default_rng(4)
    curvas = _curvas(rng)
    curvas['AL0'][2025] = curvas['AL0'][2025][:-1] + [0.0]            # un corte de suministro no es el valle
    curvas['AL9'] = {2020: [100.0, 50.0], 2022: [120.0, 60.0]}        # años salteados: no dan tasa
    patron = patron_de_curvas(curvas, origen='TXT de la empresa A, 2023–2025')
    assert patron.alimentadores == 3 and len(patron.tasas) == 6
    assert sorted(round(t, 4) for t in patron.tasas) == [0.04, 0.04, 0.05, 0.05, 0.06, 0.06]
    assert 0.6 <= patron.factor_valle < 0.7
    with pytest.raises(EntornoAgenteError, match='dos años consecutivos'):
        patron_de_curvas({'AL9': curvas['AL9']}, origen='x')
    with pytest.raises(EntornoAgenteError, match='de qué fuente'):
        patron_de_curvas(curvas, origen=' ')


@pytest.mark.parametrize('semilla', [1, 8])
def test_el_escenario_de_una_red_sin_medicion_sortea_anio_tasa_y_cargas_nuevas(semilla):
    """114:RF-94 — cada episodio: un año, una tasa del patrón por alimentador y cargas nuevas en barras con demanda;
    la misma semilla da el mismo escenario, la red de entrada no cambia y otra red no lo acepta."""
    from convertersmartgrid.adaptadores.masac_escenarios import escenario_de_patron, patron_de_curvas

    patron = patron_de_curvas(_curvas(np.random.default_rng(semilla)), origen='curvas propias')
    grafo = red_sintetica(semilla)
    copia = copy.deepcopy(grafo)
    escenario = escenario_de_patron(patron, grafo, periodo=5, cargas_nuevas_por_anio=1.5, kw_cargas_nuevas=[50, 200],
                                    factor_potencia=0.95)
    vistos = []
    for k in range(6):
        g = escenario(copy.deepcopy(grafo), np.random.default_rng(100 + k))
        d = g['escenario_demanda']
        assert d['origen'] == 'curvas propias' and d['generada'] and 0 <= d['anio'] <= 5
        for codigo, f in d['factores'].items():
            assert any(f == pytest.approx((1 + t) ** d['anio']) for t in patron.tasas), codigo
        for nueva in d['cargas_nuevas']:
            assert nueva['kw'] in (50, 200) and float(grafo['nodos'][nueva['nodo']]['p_mw']) > 0
        if d['anio'] == 0:
            assert not d['cargas_nuevas'] and all(f == 1.0 for f in d['factores'].values())
        vistos.append(d['anio'])
        repetido = escenario(copy.deepcopy(grafo), np.random.default_rng(100 + k))
        assert repetido == g
    assert len(set(vistos)) > 1 and grafo == copia
    otra = red_sintetica(semilla + 1, alimentadores=4)
    with pytest.raises(EntornoAgenteError, match='otra red'):
        escenario(otra, np.random.default_rng(1))
    with pytest.raises(EntornoAgenteError, match='potencias'):
        escenario_de_patron(patron, grafo, periodo=5, cargas_nuevas_por_anio=1.0, factor_potencia=0.9)
    with pytest.raises(EntornoAgenteError, match='factor de potencia'):
        escenario_de_patron(patron, grafo, periodo=5, cargas_nuevas_por_anio=1.0, kw_cargas_nuevas=[10])


def test_el_entorno_entrena_con_el_escenario_generado():
    """114:RF-94, 114:RF-5 — el entorno sortea la demanda del patrón en cada reinicio y el alimentador la ve si lleva la
    demanda (RF-47); con semillas distintas, redes distintas."""
    from convertersmartgrid.adaptadores.masac_escenarios import escenario_de_patron, patron_de_curvas

    patron = patron_de_curvas(_curvas(np.random.default_rng(2)), origen='curvas propias')
    grafo = red_sintetica(6, carga_mw=0.2)
    e = EntornoAgente(grafo, P, escenario=escenario_de_patron(patron, grafo, periodo=4))
    cargas = set()
    for semilla in range(5):
        e.reset(seed=semilla)
        cargas.add(round(sum(float(d.get('p_mw') or 0.0) for d in e.grafo['nodos'].values()), 6))
        assert e.grafo['escenario_demanda']['origen'] == 'curvas propias'
    assert len(cargas) > 1


def test_la_validacion_con_lo_medido_dice_que_parte_cae_en_el_intervalo():
    """114:RF-95 — el crecimiento medido frente al P05–P95 del patrón; con las mismas curvas, avisa que no valida."""
    from convertersmartgrid.adaptadores.masac_escenarios import patron_de_curvas, validar_con_medidos

    patron = patron_de_curvas(_curvas(np.random.default_rng(3)), origen='curvas propias')
    maximas = {'B1': {2024: 100.0, 2025: 105.0}, 'B2': {2024: 100.0, 2025: 140.0}, 'B3': {2025: 90.0}}
    r = validar_con_medidos(patron, maximas, origen_medidos='VNR-GIS de la empresa B')
    assert (r['dentro'], r['total'], r['fraccion']) == (1, 2, 0.5)
    assert r['fuera'][0]['alimentador'] == 'B2' and not r['avisos']
    mismo = validar_con_medidos(patron, maximas, origen_medidos='curvas propias')
    assert 'no es una validación' in mismo['avisos'][0]
    assert validar_con_medidos(patron, {'B3': {2025: 90.0}}, origen_medidos='x')['fraccion'] is None


# ------------------------------------------------------------------ 114:RF-96, transferencias no declaradas
def _curvas_set(rng, puntos=200, en=120, kw=300.0):
    a = 1000 + rng.normal(0, 5, puntos)
    b = 800 + rng.normal(0, 5, puntos)
    c = 600 + rng.normal(0, 5, puntos)
    a[en:] -= kw
    b[en:] += kw
    c[60] += 400                                                    # una punta suelta, no un cambio de nivel
    return {'A': list(a), 'B': list(b), 'C': list(c)}


def test_una_caida_y_una_subida_a_la_vez_son_una_transferencia_no_declarada():
    """114:RF-96 — el escalón de nivel en dos alimentadores de la SET, con su instante y su potencia; una punta no."""
    from convertersmartgrid.adaptadores.masac_escenarios import transferencias_no_declaradas

    eventos = transferencias_no_declaradas(_curvas_set(np.random.default_rng(1)), umbral=0.15, tolerancia=0.25,
                                           ventana=6)
    assert len(eventos) == 1
    ev = eventos[0]
    assert (ev['cede'], ev['recibe']) == ('A', 'B') and abs(ev['indice'] - 120) <= 6
    assert ev['kw'] == pytest.approx(300, rel=0.1) and ev['fraccion'] == pytest.approx(0.3, abs=0.05)
    # Si los dos bajan (una falla de la SET), no es una transferencia.
    curvas = _curvas_set(np.random.default_rng(1))
    curvas['B'] = list(np.asarray(curvas['B']) - np.r_[np.zeros(120), np.full(80, 600.0)])
    assert transferencias_no_declaradas(curvas, umbral=0.15, tolerancia=0.25, ventana=6) == []
    assert transferencias_no_declaradas({'A': curvas['A']}, umbral=0.15, tolerancia=0.25, ventana=6) == []
    with pytest.raises(EntornoAgenteError):
        transferencias_no_declaradas(curvas, umbral=0, tolerancia=0.25, ventana=6)


def test_el_agente_de_set_ve_los_cambios_de_perfil_de_sus_alimentadores():
    """114:RF-96 — la observación de la SET lleva cuántos cambios hubo y el mayor; sin ellos, el tamaño de siempre."""
    from convertersmartgrid.adaptadores.masac_escenarios import cambios_por_set

    grafo = red_sintetica(12, sistemas=1, sets=1, alimentadores=3, carga_mw=0.2)
    alimentadores = sorted(c for c in (r.get('alimentador') for r in grafo['ramas']) if c)
    rng = np.random.default_rng(5)
    base = _curvas_set(rng)
    curvas = dict(zip(alimentadores, (base['A'], base['B'], base['C']), strict=True))
    cambios = cambios_por_set(curvas, grafo, umbral=0.15, tolerancia=0.25, ventana=6)
    assert [len(v) for v in cambios.values()] == [1]
    sin = EntornoAgente(grafo, P)
    con = EntornoAgente(grafo, P, cambios_perfil=cambios)
    assert con.dimensiones()['set'][0] == sin.dimensiones()['set'][0] + 2 == dimensiones_de(P, cambios=True)['set'][0]
    assert con.dimensiones()['alimentador'] == sin.dimensiones()['alimentador']
    obs_con, _ = con.reset(seed=1)
    obs_sin, _ = sin.reset(seed=1)
    agente_set = next(a for a in con.estructura if a.startswith('set:'))
    if agente_set in obs_con:
        cola = obs_con[agente_set]['observation'][-2:]
        assert cola[0] == pytest.approx(0.5) and cola[1] == pytest.approx(0.3, abs=0.05)
        assert np.array_equal(obs_con[agente_set]['observation'][:-2], obs_sin[agente_set]['observation'])
    assert con.state().shape[0] == con.tam_estado

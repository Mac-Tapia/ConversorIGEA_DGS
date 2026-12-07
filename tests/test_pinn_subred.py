"""Spec 082, T20: la PINN aprende por alimentador, con su subred cortada en la barra de su SET (RF-56 a RF-64).

Investigación del 2026-12-06 (P8): Pisco, con 4 583 barras y 21 alimentadores, era una sola muestra por episodio, y la
calibración conforme tenía 4 familias cuando hacen falta 9 para publicar su cobertura. Cada alimentador, cortado en la barra
de su SET con la tensión que DIgSILENT dio allí, es una muestra de su propia familia. Las pruebas sintéticas no entrenan:
miden el corte, la fuente equivalente, el reparto y la predicción compuesta en la CPU. La de la red real (RF-64) pide
``CSG_RED_SISTEMA``.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import shlex
import time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from apoyo import cargar_herramienta, contrato_fisico

from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.aplicacion import entrenamiento_remoto as er

MODULO = 'convertersmartgrid.adaptadores.digital_twin.subred'


def _api(*nombres: str):
    """Lo que añade la T20: con el código anterior cada prueba cae aquí y dice qué falta."""
    assert importlib.util.find_spec(MODULO) is not None, '082 T20: falta el módulo digital_twin.subred'
    faltan = [n for n in nombres if not hasattr(orc, n) and not hasattr(orc.OraculoPINN, n)]
    if 'muestra' not in orc.Entrenamiento.__dataclass_fields__:
        faltan.append('Entrenamiento.muestra')
    for campo in ('red', 'cortes', 'alimentador'):
        if campo not in orc.Muestra.__dataclass_fields__:
            faltan.append(f'Muestra.{campo}')
    assert not faltan, f'082 T20: falta {", ".join(faltan)}'
    return importlib.import_module(MODULO)




def _sistema(n_a: int = 3, n_b: int = 4, *, v_fuente: float = 1.0) -> dict:
    """Una SET de 60/10 kV con dos alimentadores, cada uno tras su acoplador de cabecera, como los de un sistema real."""
    nodos = {'G': {'kv': 60.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': v_fuente},
             'SET': {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False, 'banco_q_mvar': 0.3}}
    ramas = [{'id': 'T', 'clase': 'ElmTr2', 'desde': 'G', 'hasta': 'SET', 'cerrada': True, 'r_ohm': 0.9, 'x_ohm': 14.0,
              'inom_ka': 0.2, 'u_desde_kv': 60.0, 'u_hasta_kv': 10.0}]
    for alim, n in (('A', n_a), ('B', n_b)):
        ramas.append({'id': f'CAB_{alim}', 'clase': 'ElmCoup', 'desde': 'SET', 'hasta': f'{alim}0', 'cerrada': True,
                      'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0})
        for i in range(n):
            nodos[f'{alim}{i}'] = {'kv': 10.0, 'p_mw': 0.0 if i == 0 else 0.15 + 0.05 * i,
                                   'q_mvar': 0.0 if i == 0 else 0.04, 'fuente': False}
            if i:
                ramas.append({'id': f'L{alim}{i}', 'clase': 'ElmLne', 'desde': f'{alim}{i - 1}', 'hasta': f'{alim}{i}',
                              'cerrada': True, 'r_ohm': 0.6, 'x_ohm': 0.4, 'inom_ka': 0.2})
    # Un enlace abierto entre los dos: no es de ninguno de los dos.
    ramas.append({'id': 'ENLACE', 'clase': 'ElmCoup', 'desde': f'A{n_a - 1}', 'hasta': f'B{n_b - 1}', 'cerrada': False,
                  'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0})
    return {'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


def _tensiones(grafo: dict, factor: float = 1.0) -> dict[str, float]:
    """Las de «DIgSILENT»: el flujo físico con la carga a corriente constante, como un cálculo distinto del de la base."""
    p = orc.ModeloMallado(exponente=1.0).predecir(grafo)
    return {n: float(v) for n, v in zip(p['ids'], p['v'], strict=True)}


# ---------------------------------------------------------------- RF-56, RF-57: el corte y su fuente equivalente
def test_082_rf56_cada_alimentador_es_una_muestra_cortada_en_la_barra_de_su_set():
    """082:RF-56 — dos alimentadores, dos muestras: las barras de cada uno más la de su SET, que es su fuente; ni la
    transmisión, ni el transformador de la SET, ni el enlace abierto con el otro."""
    sub = _api()
    g = _sistema()
    muestras, fuera = sub.muestras_por_alimentador(g, _tensiones(g), 'fam')
    assert not fuera
    assert sorted(m.alimentador for m in muestras) == ['CAB_A', 'CAB_B']
    por = {m.alimentador: m for m in muestras}
    assert por['CAB_A'].ids == sorted(['SET', 'A0', 'A1', 'A2'])
    assert por['CAB_B'].ids == sorted(['SET', 'B0', 'B1', 'B2', 'B3'])
    for m in muestras:
        assert [m.ids[i] for i in np.flatnonzero(m.fuente)] == ['SET']
        assert 'T' not in m.ramas and 'ENLACE' not in m.ramas


def test_082_rf57_la_fuente_equivalente_lleva_la_tension_que_midio_digsilent():
    """082:RF-57 — la consigna de la fuente equivalente es la tensión de DIgSILENT en la barra de la SET de ese
    episodio, no la de la fuente del sistema ni un 1,0 supuesto; y la barra de la SET no lleva el banco del sistema."""
    sub = _api()
    g = _sistema(v_fuente=1.03)
    t = _tensiones(g)
    t['SET'] = 0.987                                   # lo que dio DIgSILENT en ese episodio
    for m in sub.muestras_por_alimentador(g, t, 'fam')[0]:
        i = m.ids.index('SET')
        assert m.x[i, 4] == pytest.approx(0.987)
        assert m.s_carga[i] == 0 and m.s_shunt[i] == 0


def test_082_rf57_con_la_tension_del_sistema_la_subred_da_lo_mismo_que_el_sistema():
    """082:RF-57, 082:RF-64 — con la tensión que el sistema entero da en su SET, el flujo de la subred da en las barras
    del alimentador la misma tensión que el del sistema."""
    sub = _api()
    g = _sistema(5, 7)
    sistema = orc.ModeloMallado().predecir(g)
    v = dict(zip(sistema['ids'], sistema['v'], strict=True))
    for c in sub.cortes(g):
        p = orc.ModeloMallado().predecir(sub.subred(g, c, v[c.barra]))
        for n, vn in zip(p['ids'], p['v'], strict=True):
            assert vn == pytest.approx(v[n], abs=1e-8), n


# ---------------------------------------------------------------- RF-58: sin la tensión de la SET no entra
def test_082_rf58_sin_la_tension_de_su_set_el_alimentador_no_entra_y_se_dice_por_que():
    """082:RF-58 — sin la tensión de DIgSILENT en la barra de la SET (falta o es 0 p.u.), ningún alimentador de esa
    barra entra, y cada uno dice el motivo con la barra; no se supone 1,0 p.u."""
    sub = _api()
    g = _sistema()
    for t in ({k: v for k, v in _tensiones(g).items() if k != 'SET'}, {**_tensiones(g), 'SET': 0.0}):
        muestras, fuera = sub.muestras_por_alimentador(g, t, 'fam')
        assert muestras == []
        assert set(fuera) == {'CAB_A', 'CAB_B'}
        assert all('barra de su SET' in m and 'SET' in m for m in fuera.values())


# ---------------------------------------------------------------- RF-59: cada alimentador, su familia
def test_082_rf59_cada_alimentador_es_su_familia_y_la_comparten_sus_variantes_de_demanda():
    """082:RF-59 — cada alimentador tiene su familia; la misma maniobra con otra demanda (la misma familia del episodio)
    le da la misma, y otra maniobra, otra."""
    sub = _api()
    g = _sistema()
    uno = {m.alimentador: m.familia for m in sub.muestras_por_alimentador(g, _tensiones(g), 'fam1')[0]}
    g2 = json.loads(json.dumps(g))
    for d in g2['nodos'].values():
        d['p_mw'] = d['p_mw'] * 1.2
    otra_demanda = {m.alimentador: m.familia for m in sub.muestras_por_alimentador(g2, _tensiones(g2), 'fam1')[0]}
    otra_maniobra = {m.alimentador: m.familia for m in sub.muestras_por_alimentador(g, _tensiones(g), 'fam2')[0]}
    assert len(set(uno.values())) == 2
    assert uno == otra_demanda
    assert not set(uno.values()) & set(otra_maniobra.values())


# ---------------------------------------------------------------- RF-60: el reparto por episodio, sin fuga
class _Bufer:
    def __init__(self, episodios):
        self.episodios = episodios

    def leer(self, ident):
        g, t = self.episodios[ident]
        return SimpleNamespace(topologia={'grafo': g}, flujo={'tensiones': {'valores': t}})


def _prep(n_por_parte: int = 2):
    """Lo que deja ``_preparar_ajuste``: muestras de sistemas enteros repartidas por episodio, con su identidad."""
    episodios, grupos, identidades = {}, {}, {}
    for p, parte in enumerate(('entrenamiento', 'validacion', 'calibracion', 'prueba')):
        grupos[parte] = []
        for k in range(n_por_parte):
            g = _sistema(3 + k + n_por_parte * p, 4)          # cada partición con sus sistemas, como «un sistema fuera»
            ident = f'{parte}{k}'
            m = orc.muestra(g, _tensiones(g), f'fam-{ident}')
            episodios[ident] = (g, _tensiones(g))
            identidades[id(m)] = ident
            grupos[parte].append(m)
    return _Bufer(episodios), {'grupos': grupos, 'identidades': identidades}


def test_082_rf60_los_alimentadores_de_un_episodio_caen_en_su_particion_y_la_prueba_sigue_entera():
    """082:RF-60 — el reparto se hace por episodio antes de cortar: los alimentadores de un episodio de entrenamiento
    solo están en entrenamiento, ninguno de un episodio de validación o calibración cae en otra partición, y la prueba
    sigue siendo el sistema entero, con su red."""
    _api('_por_alimentador')
    bufer, prep = _prep()
    bloqueo, nuevo = orc._por_alimentador(bufer, prep, lambda _m: None)
    assert bloqueo is None and nuevo['unidad'] == 'alimentador'
    sistemas = {parte: {orc.red_de(m) for m in ms} for parte, ms in prep['grupos'].items()}
    for parte in ('entrenamiento', 'validacion', 'calibracion'):
        ms = nuevo['grupos'][parte]
        assert len(ms) == 2 * len(prep['grupos'][parte])
        assert all(m.alimentador for m in ms)
        assert {orc.red_de(m) for m in ms} == sistemas[parte]      # la subred sigue siendo de su sistema
        otras = set().union(*(sistemas[p] for p in sistemas if p != parte))
        assert not {orc.red_de(m) for m in ms} & otras
    assert nuevo['grupos']['prueba'] is not prep['grupos']['prueba']
    assert [id(m) for m in nuevo['grupos']['prueba']] == [id(m) for m in prep['grupos']['prueba']]
    # Más familias de calibración, sin un episodio nuevo: las de 2 episodios pasan a ser las de sus 4 alimentadores.
    assert len({m.familia for m in nuevo['grupos']['calibracion']}) == 4


def test_082_rf60_sin_alimentadores_que_ensenen_el_ajuste_se_bloquea_con_el_motivo():
    """082:RF-58, 082:RF-60 — si ningún alimentador de entrenamiento tiene la tensión de su SET, no se entrena con
    particiones vacías: se bloquea y dice el motivo."""
    _api('_por_alimentador')
    bufer, prep = _prep(1)
    for ident, (g, t) in list(bufer.episodios.items()):
        bufer.episodios[ident] = (g, {k: v for k, v in t.items() if k != 'SET'})
    bloqueo, _ = orc._por_alimentador(bufer, prep, lambda _m: None)
    assert bloqueo is not None and not bloqueo['entrenado']
    assert 'barra de su SET' in bloqueo['motivo']


# ---------------------------------------------------------------- RF-61: la red entera, alimentador por alimentador
def test_082_rf61_un_modelo_por_alimentador_predice_la_red_entera_por_sus_subredes(monkeypatch):
    """082:RF-61 — un modelo entrenado por alimentador predice un sistema entero con cada alimentador en su subred, cuya
    fuente lleva la tensión de la física en la barra de su SET; las barras que no son de ningún alimentador quedan con
    la física. También con el grafo rehecho de una muestra, que ya no trae la clase de sus ramas."""
    _api('_predecir_muestra')
    g = _sistema(4, 6)
    fisica = orc.ModeloMallado().predecir(g)
    v_fis = dict(zip(fisica['ids'], fisica['v'], strict=True))
    vistas = []

    def de_subred(self, m, respaldo_fisico=True):
        fuente = m.ids[int(np.flatnonzero(m.fuente)[0])]
        vistas.append((fuente, float(m.x[m.ids.index(fuente), 4]), len(m.ids)))
        p = orc.ModeloMallado().predecir_muestra(m)
        n = len(m.ids)
        return {'ids': m.ids, 'v': p['v'] + np.where(m.fuente, 0.0, 0.01), 'theta': p['theta'],
                'incertidumbre': np.full(n, 0.002), 'intervalo_pu': None, 'cobertura': None,
                'residuo': np.zeros(n), 'fuera_de_dominio': False, 'escala_correccion': 1.0,
                'respaldo_fisico': False, 'fraccion_fuera_de_dominio': 0.0, 'motivos': []}

    monkeypatch.setattr(orc.OraculoPINN, '_predecir_muestra', de_subred)
    modelo = orc.OraculoPINN([], orc.Entrenamiento(muestra='alimentador'), {})
    m_sis = orc.muestra(g, _tensiones(g))
    m_sis.cortes = importlib.import_module(MODULO).cortes_serializados(g)
    for grafo in (g, orc._grafo_de_muestra(m_sis)):
        vistas.clear()
        p = modelo.predecir(grafo)
        assert sorted(vistas) == sorted([('SET', pytest.approx(v_fis['SET']), 5), ('SET', pytest.approx(v_fis['SET']), 7)])
        v = dict(zip(p['ids'], p['v'], strict=True))
        for n in ('A1', 'A3', 'B5'):
            assert v[n] == pytest.approx(v_fis[n] + 0.01, abs=1e-8), n
        for n in ('G', 'SET'):
            assert v[n] == pytest.approx(v_fis[n], abs=1e-10), n
        sigma = dict(zip(p['ids'], p['incertidumbre'], strict=True))
        assert sigma['A1'] == pytest.approx(0.002) and sigma['G'] == 0.0
        assert len(p['residuo']) == len(p['ids']) and not p['fuera_de_dominio']


def test_082_rf61_un_modelo_por_sistema_predice_como_antes(monkeypatch):
    """082:RF-61, 082:RF-62 — sin la opción, la predicción es la de una muestra entera, como antes."""
    _api('_predecir_muestra')
    vistas = []
    monkeypatch.setattr(orc.OraculoPINN, '_predecir_muestra',
                        lambda self, m, respaldo_fisico=True: vistas.append(len(m.ids)) or {'ids': m.ids})
    g = _sistema()
    orc.OraculoPINN([], orc.Entrenamiento(), {}).predecir(g)
    assert vistas == [len(g['nodos'])]


# ---------------------------------------------------------------- RF-62: los modelos de antes
def test_082_rf62_un_modelo_guardado_sin_la_opcion_es_por_sistema():
    """082:RF-62 — la configuración de un ``modelo.json`` anterior, sin el campo, se abre como entrenada por sistema."""
    _api()
    guardada = {k: v for k, v in orc.Entrenamiento().__dict__.items() if k != 'muestra'}
    assert orc.Entrenamiento(**guardada).muestra == 'sistema'
    assert orc.Entrenamiento().muestra == 'sistema'
    assert orc.red_de(orc.muestra(_sistema())) == orc.red_de(orc.muestra(_sistema()))


# ---------------------------------------------------------------- RF-63: la GPU grande lo pide
def test_082_rf63_la_gpu_grande_pide_la_muestra_por_alimentador_y_la_herramienta_la_pasa(tmp_path, monkeypatch):
    """082:RF-63 — los ajustes de la H100 piden ``--muestra alimentador``, que ``tools/digital_twin_entrenar.py
    --solo-entrenar`` admite y lleva a ``entrenar_colab``."""
    _api()
    ajustes = shlex.split(er.AJUSTES_GPU_GRANDE['pinn_gemelo'])
    assert '--muestra' in ajustes and ajustes[ajustes.index('--muestra') + 1] == 'alimentador'
    assert 'muestra' in orc.AJUSTES_COLAB
    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    herramienta = cargar_herramienta('digital_twin_entrenar.py')
    vistos: dict = {}
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: 'doble')
    monkeypatch.setattr('convertersmartgrid.aplicacion.trabajadores_ml.turno_gpu', lambda *_a, **_k: nullcontext())
    monkeypatch.setattr(orc, 'entrenar_colab', lambda _datos, _salida, **k: vistos.update(k) or {'origen': 'colab'})
    rc = herramienta.main(['--solo-entrenar', str(tmp_path / 'datos'), '--salida', str(tmp_path / 'salida'),
                           '--raiz', str(tmp_path / 'bufer'), '--output-json', str(tmp_path / 'r.json'),
                           '--muestra', 'alimentador'])
    assert rc == 0 and vistos['ajustes'] == {'muestra': 'alimentador'}


def test_082_rf63_colab_corta_cada_episodio_del_paquete_en_sus_alimentadores(tmp_path, monkeypatch):
    """082:RF-56, 082:RF-63 — con la opción, Colab entrena con los alimentadores de cada episodio del paquete, en la
    partición de su episodio, y la deja en el ``modelo.json``."""
    _api()
    datos = tmp_path / 'datos'
    datos.mkdir()
    for k, parte in enumerate(orc.PARTICIONES_COLAB):
        g = _sistema(3 + k, 4)
        (datos / f'{parte}.jsonl').write_text(json.dumps({'id': f'ep{k}', 'grafo': g, 'tensiones': _tensiones(g),
                                                          'familia': f'f{k}'}) + '\n', encoding='utf-8')
    (datos / 'cfg.json').write_text(json.dumps(orc.Entrenamiento().__dict__), encoding='utf-8')
    vistos = {}

    def ajustar(grupos, cfg, actual, compatible, log):
        vistos.update(grupos=grupos, cfg=cfg)
        return [], [[(0, 0.001)]], [[]]

    monkeypatch.setattr(orc, '_ajustar_miembros', ajustar)
    monkeypatch.setattr(orc, '_torch', lambda: SimpleNamespace(save=lambda *_a: None, __version__='doble',
                                                               cuda=SimpleNamespace(is_available=lambda: False)))
    monkeypatch.setattr(orc, 'calibrar_conforme', lambda *_a: None)
    orc.entrenar_colab(datos, tmp_path / 'salida', ajustes={'muestra': 'alimentador'})
    assert vistos['cfg'].muestra == 'alimentador'
    for parte in orc.PARTICIONES_COLAB:
        assert sorted(m.alimentador for m in vistos['grupos'][parte]) == ['CAB_A', 'CAB_B']
    meta = json.loads((tmp_path / 'salida' / 'modelo.json').read_text(encoding='utf-8'))
    assert meta['cfg']['muestra'] == 'alimentador'


# ---------------------------------------------------------------- RF-64: la red real
@pytest.mark.skipif(not os.environ.get('CSG_RED_SISTEMA'), reason='sin CSG_RED_SISTEMA (la red de un sistema real)')
def test_082_rf64_en_un_sistema_real_cada_subred_da_lo_del_sistema_en_menos_tiempo():
    """082:RF-64 — en la red de un sistema real, cada alimentador cortado en su SET con la tensión que el sistema da allí
    tiene en sus barras la tensión del sistema entero (10⁻⁶ p.u.), y su flujo tarda menos que el del sistema entero."""
    sub = _api()
    g = json.loads((Path(os.environ['CSG_RED_SISTEMA']) / 'grafo.json').read_text(encoding='utf-8'))
    m = orc.muestra(g)
    t0 = time.perf_counter()
    sol = orc.sistema_de(m).resolver(m.s_carga)
    t_sistema = time.perf_counter() - t0
    assert sol.convergio
    v = dict(zip(m.ids, sol.v, strict=True))
    cortes = sub.cortes(g)
    assert len(cortes) >= 2
    tiempos = []
    for c in cortes:
        ms = orc.muestra(sub.subred(g, c, v[c.barra]))
        t0 = time.perf_counter()
        s = orc.sistema_de(ms).resolver(ms.s_carga)
        tiempos.append(time.perf_counter() - t0)
        assert s.convergio, c.clave
        dif = max(abs(float(s.v[i]) - v[n]) for i, n in enumerate(ms.ids) if ms.alimentado[i])
        assert dif < 1e-6, (c.clave, dif)
    assert max(tiempos) < t_sistema, (max(tiempos), t_sistema)

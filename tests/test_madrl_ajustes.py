"""MADRL con los límites del perfil, PPO con sus valores de referencia y parada temprana (2026-11-29).

Spec 074: 074:RF-15, 074:RF-16 y 074:RF-17; desde el 2026-12-03, los ajustes de MAPPO-GAT tras las corridas de Colab
(074:RF-28 a RF-33). Con redes sintéticas: ningún dato de la distribuidora.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

import pytest

torch = pytest.importorskip('torch')
pytest.importorskip('torch_geometric')

from convertersmartgrid.adaptadores.madrl_obras import EntornoObras, EntornoPlano, ParametrosObras  # noqa: E402
from convertersmartgrid.adaptadores.madrl_politica import Entrenamiento, entrenar_ppo  # noqa: E402
from convertersmartgrid.aplicacion import entrenamiento_remoto as er  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
P = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=5, max_bancos=5)
ENTORNO = {**os.environ, 'PYTHONIOENCODING': 'utf-8'}


def _grafo(n=7, p_mw=0.35, prefijo='A'):
    nodos = {f'{prefijo}{i}': {'kv': 10.0, 'p_mw': p_mw, 'q_mvar': p_mw * 0.85} for i in range(1, n)}
    nodos[f'{prefijo}0'] = {'kv': 10.0, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'{prefijo}L{i}', 'clase': 'ElmLne', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}',
              'r_ohm': 0.6, 'x_ohm': 0.5, 'inom_ka': 1.0, 'cerrada': True} for i in range(n - 1)]
    return {'nodos': nodos, 'ramas': ramas}


def _plano():
    g = _grafo()
    return EntornoPlano(EntornoObras(g, {'A': list(g['nodos'])}, P))


def test_074_rf15_la_orden_de_colab_lleva_los_limites_del_perfil_y_no_los_escritos():
    """074:RF-15 — la orden de Colab llevaba 0,95, 1,05, 100 % y un banco de 0,3 Mvar a costo 1 para cualquier empresa:
    ahora lee el ``parametros.json`` del paquete, que sale del perfil y de la medición."""
    orden = er.FAMILIAS['madrl_obras']['entrenar']
    assert '--parametros {datos}/parametros.json' in orden
    for fijo in ('--tension-min', '--tension-max', '--carga-max', '--banco-mvar', '--costo-banco'):
        assert fijo not in orden, fijo


def test_074_rf16_gae_con_lambda_uno_es_el_retorno_de_siempre_y_el_recorte_no_rompe():
    """074:RF-16 — con λ = 1 la ventaja es el retorno de Monte Carlo menos el valor, como antes; con λ = 0,95 y el
    recorte del gradiente (MAPPO) entrena igual."""
    a = entrenar_ppo(_plano(), Entrenamiento(iteraciones=3, episodios_por_iteracion=3, epocas=2, semilla=4))[1]
    b = entrenar_ppo(_plano(), Entrenamiento(iteraciones=3, episodios_por_iteracion=3, epocas=2, semilla=4,
                                             gae_lambda=1.0))[1]
    assert a == b
    c = entrenar_ppo(_plano(), Entrenamiento(iteraciones=3, episodios_por_iteracion=3, epocas=2, semilla=4,
                                             gae_lambda=0.95, recorte_gradiente=10.0, tasa=5e-4))[1]
    assert len(c) == 3
    ajuste = er.ajustes_colab()['gpu_grande']['madrl_obras']
    for opcion in ('--tasa 0.0005', '--epocas 10', '--gae-lambda 0.95', '--recorte-gradiente 10', '--paciencia 10'):
        assert opcion in ajuste, opcion


def test_074_rf17_para_cuando_deja_de_mejorar_y_guarda_la_mejor():
    """074:RF-17 — un techo de iteraciones no es un objetivo: se evalúa cada tanto, se guarda la mejor y se para."""
    politica, curva = entrenar_ppo(_plano(), Entrenamiento(iteraciones=200, episodios_por_iteracion=2, epocas=1,
                                                           semilla=2, evaluar_cada=1, paciencia=2))
    assert len(curva) < 200 and politica.mejor['iteraciones_hechas'] == len(curva)


def test_074_rf15_la_orden_lee_los_parametros_del_fichero(tmp_path):
    """074:RF-15 — ``madrl_entrenar.py`` entrena con los límites del fichero de parámetros, sin los sueltos."""
    (tmp_path / 'g.json').write_text(json.dumps(_grafo()), encoding='utf-8')
    (tmp_path / 'p.json').write_text(json.dumps({'obras': asdict(P)}), encoding='utf-8')
    r = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'madrl_entrenar.py'), '--grafo', str(tmp_path / 'g.json'),
                        '--parametros', str(tmp_path / 'p.json'), '--politica', 'gatv2', '--iteraciones', '2',
                        '--episodios-por-iteracion', '2', '--epocas', '1', '--evaluar-cada', '1', '--dispositivo', 'cpu',
                        '--salida', str(tmp_path / 'r.json')], capture_output=True, text=True, encoding='utf-8',
                       errors='replace', env=ENTORNO)
    assert r.returncode == 0, r.stdout + r.stderr
    salida = json.loads((tmp_path / 'r.json').read_text(encoding='utf-8'))
    assert salida['gatv2']['mejor']['iteracion'] in (1, 2)
    sin = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'madrl_entrenar.py'), '--grafo', str(tmp_path / 'g.json'),
                          '--politica', 'gatv2', '--dispositivo', 'cpu'], capture_output=True, text=True,
                         encoding='utf-8', errors='replace', env=ENTORNO)
    assert sin.returncode != 0 and '--parametros' in sin.stdout + sin.stderr


def _metricas(ruta):
    import csv

    return list(csv.DictReader(ruta.open(encoding='utf-8')))


def test_074_rf28_rf33_minilotes_por_epoca_y_metricas_por_iteracion(tmp_path):
    """074:RF-28, 074:RF-33 — en la corrida de Colab bdb72a42 (2026-12-03) cada época era un solo paso de gradiente con
    todo el lote y no quedaba ningún ``metricas.csv``: ahora cada época son sus minilotes y cada iteración, una fila."""
    from convertersmartgrid.adaptadores.madrl_politica import COLUMNAS_METRICAS

    _p, curva = entrenar_ppo(_plano(), Entrenamiento(iteraciones=2, episodios_por_iteracion=4, epocas=3, minilotes=4,
                                                     semilla=1), metricas=tmp_path / 'metricas.csv')
    filas = _metricas(tmp_path / 'metricas.csv')
    assert tuple(filas[0]) == COLUMNAS_METRICAS and len(filas) == len(curva) == 2
    assert all(int(f['actualizaciones']) == 3 * 4 for f in filas), 'cuatro minilotes por época'
    assert all(f['kl'] != '' and f['entropia'] != '' for f in filas)
    ajuste = er.ajustes_colab()['gpu_grande']['madrl_obras']
    assert '--episodios-por-iteracion 32' in ajuste and '--minilotes 4' in ajuste
    assert '--metricas {salida}/metricas.csv' in er.FAMILIAS['madrl_obras']['entrenar']


def test_074_rf29_el_critico_aprende_el_valor_normalizado_y_lo_guarda(tmp_path):
    """074:RF-29 — media y desviación móviles del valor (``ValueNorm`` de MAPPO), en los pesos guardados."""
    from convertersmartgrid.adaptadores.madrl_politica import cargar_mappo, guardar_mappo, norma_del_valor

    politica, _c = entrenar_ppo(_plano(), Entrenamiento(iteraciones=2, episodios_por_iteracion=3, epocas=1, semilla=1))
    media, desviacion = norma_del_valor(politica)
    assert (media, desviacion) != (0.0, 1.0) and desviacion >= 0.1
    guardar_mappo(tmp_path / 'm', politica, P, [('g.json', _grafo())])
    assert norma_del_valor(cargar_mappo(tmp_path / 'm')) == pytest.approx((media, desviacion))
    sin, _c = entrenar_ppo(_plano(), Entrenamiento(iteraciones=1, episodios_por_iteracion=2, epocas=1, semilla=1,
                                                   normalizar_valor=False))
    assert norma_del_valor(sin) == (0.0, 1.0)


def test_074_rf30_la_recompensa_se_escala_por_el_presupuesto(tmp_path):
    """074:RF-30 — sin escalar llegaba a los miles; PPO aprende con ella dividida por el presupuesto de obras de la red
    y la curva sigue en las unidades del entorno."""
    plano = _plano()
    entrenar_ppo(plano, Entrenamiento(iteraciones=2, episodios_por_iteracion=2, epocas=1, semilla=3),
                 metricas=tmp_path / 'm.csv')
    assert plano.e.presupuesto > 1
    for f in _metricas(tmp_path / 'm.csv'):
        assert float(f['retorno_escalado']) == pytest.approx(float(f['retorno']) / plano.e.presupuesto, rel=1e-4)
    entrenar_ppo(_plano(), Entrenamiento(iteraciones=1, episodios_por_iteracion=2, epocas=1, semilla=3,
                                         escalar_recompensa=False), metricas=tmp_path / 's.csv')
    f = _metricas(tmp_path / 's.csv')[0]
    assert float(f['retorno_escalado']) == pytest.approx(float(f['retorno']), rel=1e-4)


def test_074_rf31_gat_de_128_y_4_cabezas_en_colab_y_pequena_en_la_cpu(tmp_path):
    """074:RF-31 — en Colab GATv2 de 128 con 4 cabezas; en la CPU de la web, que solo infiere, 32 con 2."""
    from convertersmartgrid.adaptadores.madrl_politica import crear_politica, guardar_mappo

    assert '--ocultas 128 --cabezas 4' in er.ajustes_colab()['gpu_grande']['madrl_obras']
    pequena = crear_politica()
    assert (pequena.g1.out_channels, pequena.g1.heads) == (32, 2)
    m = guardar_mappo(tmp_path / 'm', crear_politica(128, 4), P, [('g.json', _grafo())])
    assert (m['ocultas'], m['cabezas']) == (128, 4)
    ayuda = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'madrl_entrenar.py'), '--help'], capture_output=True,
                           text=True, encoding='utf-8', errors='replace', env=ENTORNO, check=True).stdout
    assert '--ocultas' in ayuda and '--cabezas' in ayuda and '--minilotes' in ayuda and '--metricas' in ayuda


def test_074_rf32_los_multiplicadores_con_tope_en_la_observacion():
    """074:RF-32 — tasa 0,01 y tope 10 (en bdb72a42 el de sobrecarga llegó a 43,4 con 0,05 y sin tope), y la política
    los ve: con otros multiplicadores, otras probabilidades."""
    import torch as t

    from convertersmartgrid.adaptadores.madrl_obras import Evaluacion, Lagrange
    from convertersmartgrid.adaptadores.madrl_politica import crear_politica, observacion_grafo

    lag = Lagrange()
    assert (lag.tasa, lag.tope) == (0.01, 10.0)
    for _ in range(10_000):
        lag.actualizar(Evaluacion(subtension=0.0, sobretension=0.0, sobrecarga=50.0, vm_min=1.0))
    assert lag.multiplicadores['sobrecarga'] == 10.0 and lag.vector()[2] == 1.0
    plano = _plano()
    plano.reiniciar()
    o = observacion_grafo(plano)
    assert list(o['lagrange']) == pytest.approx(plano.e.lagrange.vector())
    t.manual_seed(0)
    politica = crear_politica()
    with t.no_grad():
        a = politica(o)[0]
        b = politica({**o, 'lagrange': o['lagrange'] * 0 + 1})[0]
    assert not t.allclose(a, b)

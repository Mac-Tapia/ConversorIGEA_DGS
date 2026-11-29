"""MADRL con los límites del perfil, PPO con sus valores de referencia y parada temprana (2026-11-29).

Spec 074: 074:RF-15, 074:RF-16 y 074:RF-17. Con redes sintéticas: ningún dato de la distribuidora.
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

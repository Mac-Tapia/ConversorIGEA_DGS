"""MASAC con el valle, la terna y el banco del perfil, sus hiperparámetros en la orden y la mejor política (2026-11-29).

Spec 114: 114:RF-28, 114:RF-29, 114:RF-30 y 114:RF-31. Con redes sintéticas: ningún dato de la distribuidora.
"""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

torch = pytest.importorskip('torch')

from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras  # noqa: E402
from convertersmartgrid.adaptadores.masac_entorno import EntornoAgente, ParametrosAgente, red_sintetica  # noqa: E402
from convertersmartgrid.adaptadores.masac_politica import ConfigMASAC, entrenar_masac, evaluar_masac  # noqa: E402
from convertersmartgrid.aplicacion import entrenamiento_remoto as er  # noqa: E402
from convertersmartgrid.aplicacion import valle as vl  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]


def _curvas():
    """Dos medidores de 120 días con forma diaria, ruido y 40 días de menos consumo, como una medición real: con valores
    planos el limpiador de la 073 los aparta como registros congelados."""
    import math
    import random
    rng = random.Random(3)
    t0 = datetime(2026, 1, 1)
    a, b = [], []
    for i in range(96 * 120):
        t = t0 + timedelta(minutes=15 * i)
        estacion = 0.7 if 40 <= i // 96 < 80 else 1.0
        forma = 1.0 + 0.5 * math.sin((t.hour + t.minute / 60 - 8) / 24 * 2 * math.pi)
        a.append((t, 100 * estacion * forma * (1 + rng.uniform(-0.03, 0.03)), 5.0))
        b.append((t, 60 * estacion * forma * (1 + rng.uniform(-0.03, 0.03)), 3.0))
    return {'M1': a, 'M2': b}


def test_114_rf28_el_factor_de_valle_sale_de_la_medicion():
    """114:RF-28 — el 2026-11-29 el paquete de MASAC salió con ``factor_valle`` nulo: el agente solo veía la máxima y
    los bancos se comprueban también en el valle. El factor es el valle de la 073 frente a la máxima del mismo año."""
    curvas = _curvas()
    factor, detalle = vl.factor_de_valle(curvas, vl.Ajustes(), '2026')
    v = vl.valle_de_alcance('alimentador', curvas, vl.Ajustes(), '2026')
    maxima = max(x[1] + y[1] for x, y in zip(curvas['M1'], curvas['M2']))
    assert v.comprobado and factor == pytest.approx(v.instante['kw'] / maxima, rel=1e-9), detalle
    assert 0.2 < factor < 0.5, 'el valle de la temporada baja de madrugada, frente a la punta del año'
    sin, motivo = vl.factor_de_valle({}, vl.Ajustes(), '2026')
    assert sin is None and motivo


def test_114_rf29_banco_y_terna_con_los_costos_de_la_escalera(monkeypatch):
    """114:RF-29, 114:RF-99 — el banco con el costo del perfil y la terna por km con la cadena de la escalera; maniobras
    y pérdidas con sus mismos pesos en bancos; sin libro ni oficial, la terna de referencia de la escalera, y se dice."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.presentacion.web import agente_sombra as ag
    from convertersmartgrid.presentacion.web import services
    monkeypatch.setattr('convertersmartgrid.dominio.perfil_empresa.datos_perfil',
                        lambda *a, **k: {'escalera': {'costos_unitarios': {'bancos': 8000}, 'moneda': 'USD'}})
    monkeypatch.setattr(services, 'costos_osinergmin_de_la_escalera', lambda *_a: (
        {eo.ALTERNATIVA['terna']: {'costo_unitario': 50000.0, 'unidad': 'km', 'origen': 'osinergmin'}}, []))
    monkeypatch.setattr(ag, 'factor_valle_de_red', lambda ws, feeders, log: 0.35)
    monkeypatch.setattr(services, 'capex_vigente', lambda _ws: None)     # sin libro CAPEX: el oficial
    monkeypatch.setattr('convertersmartgrid.aplicacion.estudios_pf.limites_de_perfil',
                        lambda: SimpleNamespace(tension_min_pu=.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0))
    avisos = []
    p = ag.parametros_de_red({'nodos': {}}, 300.0, ws=SimpleNamespace(root=None), feeders=['A01'], log=avisos.append)
    assert p.obras.costo_banco == 8000 and p.obras.costo_terna_km == 50000.0 and p.factor_valle == 0.35
    assert p.costo_maniobra == pytest.approx(800.0) and p.costo_perdidas_mw == pytest.approx(4000.0)
    monkeypatch.setattr(services, 'costos_osinergmin_de_la_escalera', lambda *_a: ({}, []))
    avisos.clear()
    p = ag.parametros_de_red({'nodos': {}}, 300.0, ws=SimpleNamespace(root=None), feeders=['A01'], log=avisos.append)
    # 114:RF-99: sin libro ni oficial, la terna que la escalera deduce del km de cambio de nivel, por confirmar.
    assert p.obras.costo_terna_km == pytest.approx(eo.COSTOS_NIVEL_DE_REFERENCIA['cambio_tension']
                                                   * eo.FACTOR_TERNA_SIN_CAPEX)
    assert any('terna' in a and 'por confirmar' in a for a in avisos)
    # Sin el espacio, como antes: los pesos de siempre y sin valle.
    p = ag.parametros_de_red({'nodos': {}}, 300.0)
    assert p.obras.costo_banco == ag.PESOS_SOMBRA['costo_banco'] and p.factor_valle is None


def test_114_rf30_se_guarda_la_mejor_politica_evaluada_y_no_la_ultima():
    """114:RF-30 — con 1000 episodios la política puede oscilar: cada tanto se evalúa sin azar y queda la mejor."""
    g = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
    obras = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
    e = EntornoAgente(g, ParametrosAgente(obras, 1.0, 5.0, factor_valle=0.4, paso_consigna_pu=0.01))
    agente, curva = entrenar_masac(e, ConfigMASAC(episodios=20, semilla=1, evaluar_cada=5))
    assert len(curva) == 20 and agente.mejor['episodio'] in (5, 10, 15, 20)
    final = evaluar_masac(e, agente)
    assert (final['en_norma'], -final['costo']) == (agente.mejor['en_norma'], -agente.mejor['costo'])
    sin, _ = entrenar_masac(e, ConfigMASAC(episodios=3, semilla=1))
    assert not hasattr(sin, 'mejor'), 'sin evaluar_cada no se elige ninguna'


def test_114_rf31_los_hiperparametros_van_en_la_orden_y_la_gpu_grande_usa_los_de_sac():
    """114:RF-31 — los valores del caso de juguete (tasas 3e-3, τ 0,05, redes de 64) no sirven para una red real en una
    A100: la orden admite cada hiperparámetro y con GPU grande lleva los de referencia de SAC (Haarnoja et al., 2018)."""
    ajuste = er.ajustes_colab()['gpu_grande']['masac_obras']
    for opcion in ('--episodios 1000', '--evaluar-cada 25', '--descuento 0.99', '--tasa-actor 0.0003', '--tau 0.005',
                   '--ocultas 256', '--lote 256', '--memoria 100000', '--entropia-objetivo 0.2',
                   '--recorte-gradiente 5'):
        assert opcion in ajuste, opcion
    ayuda = subprocess.run([sys.executable, str(RAIZ / 'tools' / 'masac_agente.py'), 'entrenar', '--help'],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', check=True,
                           env={**__import__('os').environ, 'PYTHONIOENCODING': 'utf-8'}).stdout
    for opcion in ('--tasa-actor', '--tasa-critico', '--tau', '--ocultas', '--lote', '--memoria', '--evaluar-cada',
                   '--descuento', '--entropia-objetivo', '--recorte-gradiente', '--inicio'):
        assert opcion in ayuda, opcion


def test_114_rf31_la_orden_entrena_con_sus_hiperparametros_y_guarda_la_mejor(tmp_path):
    """114:RF-31 — la orden de Colab entrena con lo que se le pasa y lo deja en el manifiesto del modelo."""
    g = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
    obras = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
    from dataclasses import asdict
    (tmp_path / 'g.json').write_text(json.dumps(g), encoding='utf-8')
    (tmp_path / 'p.json').write_text(json.dumps(asdict(ParametrosAgente(obras, 1.0, 5.0, factor_valle=0.4))),
                                     encoding='utf-8')
    orden = [sys.executable, str(RAIZ / 'tools' / 'masac_agente.py'), 'entrenar', '--grafo', str(tmp_path / 'g.json'),
             '--parametros', str(tmp_path / 'p.json'), '--episodios', '6', '--semilla', '3', '--dispositivo', 'cpu',
             '--salida', str(tmp_path / 'r.json'), '--modelo-salida', str(tmp_path / 'modelo'), '--ocultas', '32',
             '--tau', '0.01', '--evaluar-cada', '3']
    subprocess.run(orden, check=True, capture_output=True, env={**__import__('os').environ, 'PYTHONIOENCODING': 'utf-8'})
    r = json.loads((tmp_path / 'r.json').read_text(encoding='utf-8'))
    assert r['config']['ocultas'] == 32 and r['config']['tau'] == 0.01 and r['mejor']['episodio'] in (3, 6)
    m = json.loads((tmp_path / 'modelo' / 'modelo.json').read_text(encoding='utf-8'))
    assert m['config']['ocultas'] == 32 and m['mejor'] == r['mejor']


def test_114_rf32_masac_para_cuando_deja_de_mejorar():
    """114:RF-32 — el usuario, el 2026-11-29: «si ya convergió no es necesario poner muchos episodios»: con paciencia
    para tras esas evaluaciones sin mejorar y se queda con la mejor."""
    g = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
    obras = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
    e = EntornoAgente(g, ParametrosAgente(obras, 1.0, 5.0, factor_valle=0.4))
    agente, curva = entrenar_masac(e, ConfigMASAC(episodios=200, semilla=1, evaluar_cada=2, paciencia=2))
    assert len(curva) < 200 and agente.mejor['episodios_hechos'] == len(curva), 'siguió hasta el techo'


def _entorno_rf63():
    g = red_sintetica(7, sistemas=1, sets=1, alimentadores=1, barras=7, carga_mw=0.4)
    obras = ParametrosObras(0.95, 1.05, 100.0, 0.3, 10.0, candidatos=3, max_bancos=3, max_pasos=4)
    return EntornoAgente(g, ParametrosAgente(obras, 1.0, 5.0, factor_valle=0.4))


def test_114_rf63_la_memoria_guarda_la_recompensa_dividida_por_el_presupuesto():
    """114:RF-63 — en las corridas de Colab del 2026-12-03 la recompensa llegaba a los miles sin escalar; las
    transiciones la guardan dividida por el presupuesto de obras de la red, y la curva sigue siendo la del entorno."""
    from convertersmartgrid.adaptadores.masac_entorno import jugar
    from convertersmartgrid.adaptadores.masac_politica import transiciones

    e = _entorno_rf63()
    ep = jugar(e, lambda _a, _o, m: 1 if len(m) > 1 and m[1] else 0, semilla=1)
    assert e.presupuesto > 1
    crudas, escaladas = transiciones(ep, e), transiciones(ep, e, e.presupuesto)
    assert crudas and [t['recompensa'] / e.presupuesto for _n, t in crudas] == pytest.approx(
        [t['recompensa'] for _n, t in escaladas])
    assert ConfigMASAC().escalar_recompensa is True


def test_114_rf64_el_critico_ve_los_multiplicadores():
    """114:RF-64 — los multiplicadores de Lagrange están en el estado del crítico; una política anterior, sin ellos,
    no propone en sombra y se dice."""
    from convertersmartgrid.adaptadores.masac_politica import MASAC
    from convertersmartgrid.adaptadores.masac_sombra import SombraError, proponer_en_sombra

    e = _entorno_rf63()
    e.reset()
    antes = e.state()
    e.lagrange.multiplicadores['subtension'] = 5.0
    despues = e.state()
    assert len(antes) == len(despues) == e.tam_estado and not (antes == despues).all()
    vieja = MASAC.para(e, ConfigMASAC(), 'cpu')
    vieja.tam_estado = e.tam_estado - 3
    with pytest.raises(SombraError, match='vuelva a entrenarla'):
        proponer_en_sombra(e.original, e.p, vieja)


def test_114_rf65_rf66_memoria_de_diez_a_la_cinco_y_metricas_por_episodio(tmp_path):
    """114:RF-65, 114:RF-66 — memoria de 10⁵ por defecto y un ``metricas.csv`` con pérdidas, α y entropía por episodio,
    también en la orden de Colab."""
    import csv

    from convertersmartgrid.adaptadores.masac_politica import COLUMNAS_METRICAS

    assert ConfigMASAC().memoria == 100_000
    _agente, curva = entrenar_masac(_entorno_rf63(), ConfigMASAC(episodios=6, semilla=1, inicio=4, lote=8),
                                    metricas=tmp_path / 'metricas.csv')
    filas = list(csv.DictReader((tmp_path / 'metricas.csv').open(encoding='utf-8')))
    assert tuple(filas[0]) == COLUMNAS_METRICAS and len(filas) == len(curva) == 6
    assert {'perdida_critico', 'perdida_actor', 'alfa', 'entropia', 'lagrange_sobrecarga'} <= set(filas[0])
    assert any(f['alfa'] for f in filas), 'α, una vez que actualiza'
    assert '--metricas {salida}/metricas.csv' in er.FAMILIAS['masac_obras']['entrenar']

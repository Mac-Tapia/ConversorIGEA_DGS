"""Spec 114, T42: los enganches de la norma de los agentes en sus consumidores (RF-73, RF-75, RF-76, RF-83).

Hasta el 2026-12-09 las funciones de la norma (``limites_combinados`` con registro, ``parametros_con_la_norma`` y
``parametros_obras_de_la_norma``) estaban escritas y probadas, pero la web, el optimizador y la sombra seguían con los
límites y los costos del perfil. Aquí se comprueba cada enganche con registro, catálogo y red sintéticos; la demanda ya
armada del F-100 (RF-83) se prueba en ``test_pit_escalera_f100.py``."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from datos_norma import DECLARACION, registro, tablas

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.adaptadores.madrl_obras import ParametrosObras
from convertersmartgrid.aplicacion import escalera_optima
from convertersmartgrid.presentacion.web import agente_sombra, services

PERFIL = {'estudios': {'tension_min_pu': 0.9, 'tension_max_pu': 1.1, 'cargabilidad_max_pct': 80.0},
          'informes': {'norma': 'NTCSE'}}
BASE = ParametrosObras(tension_min_pu=0.9, tension_max_pu=1.1, cargabilidad_max_pct=80.0, banco_mvar=0.3,
                       costo_banco=10.0, costo_terna_km=50.0, candidatos=4, max_bancos=2, max_pasos=6)


def _espacio(tmp_path, kvs):
    out = tmp_path / 'out'
    out.mkdir(exist_ok=True)
    (out / 'dataset_inventory.json').write_text(json.dumps(
        {'feeders': [{'feeder': f, 'nominal_kv': kv} for f, kv in kvs.items()]}), encoding='utf-8')
    return SimpleNamespace(out_dir=out, root=tmp_path)


def test_114_rf75_t42_la_web_juzga_con_la_norma_por_nivel_y_sin_ella_con_el_perfil(tmp_path, monkeypatch):
    """114:RF-75 (T42) — ``services`` pasa a ``limites_combinados`` el registro y la tensión de los alimentadores: con
    una sola tensión, los límites de la biblioteca con sus citas; con dos o sin registro, los del perfil."""
    reg = registro(tmp_path)
    monkeypatch.setattr(services, '_registro_normativo_del_pide', lambda _avisos: reg)
    ws = _espacio(tmp_path, {'A01': 60.0, 'B01': 22.9})
    con_norma = services._limites_de_la_red(ws, PERFIL, ['A01'], estructura=None)
    assert con_norma.tension_min_pu == pytest.approx(0.95) and con_norma.citas
    dos_tensiones = services._limites_de_la_red(ws, PERFIL, ['A01', 'B01'], estructura=None)
    assert dos_tensiones.tension_min_pu == pytest.approx(0.9) and not dos_tensiones.citas
    monkeypatch.setattr(services, '_registro_normativo_del_pide', lambda _avisos: None)
    assert services._limites_de_la_red(ws, PERFIL, ['A01'], estructura=None).tension_min_pu == pytest.approx(0.9)


def test_114_rf76_t42_el_optimizador_toma_la_metodologia_solo_si_se_pide(tmp_path):
    """114:RF-76 (T42) — ``optimizacion_oraculo.parametros_de_la_norma`` cambia tasa, vida y límites por los de la
    metodología; sin entregable no cambia nada, y sin registro o sin tensión lo dice."""
    reg = registro(tmp_path)
    p0 = escalera_optima.Parametros(cumplimiento=0.95, sorteos=10, semilla=1, tolerancia_pu=0.0,
                                    tolerancia_carga_pct=0.0, max_variantes=5, tasa=0.07, vida=40,
                                    tension_min_pu=0.9, tension_max_pu=1.1, cargabilidad_max_pct=80.0,
                                    costos_unitarios={}, ternas={}, conductor_terna={})
    p, avisos = oo.parametros_de_la_norma(p0, reg, 22.9, 'pit')
    assert (p.tasa, p.vida, p.tension_min_pu) == (0.11, 25, 0.95)
    assert any('cargabilidad_max_pct' in a for a in avisos)
    assert oo.parametros_de_la_norma(p0, reg, 22.9, None) == (p0, [])
    igual, falta = oo.parametros_de_la_norma(p0, None, 22.9, 'pit')
    assert igual == p0 and 'registro normativo' in falta[0]
    igual, falta = oo.parametros_de_la_norma(p0, reg, None, 'pit')
    assert igual == p0 and 'tensión' in falta[0]


def test_114_rf73_t42_la_sombra_plantea_las_obras_con_el_catalogo_y_la_norma(tmp_path, monkeypatch):
    """114:RF-73 (T42) — ``agente_sombra.obras_con_la_norma`` da los parámetros del agente con los módulos del catálogo
    del perfil y los límites de la norma; sin catálogo declarado o sin registro, los del perfil y lo dice."""
    from convertersmartgrid.adaptadores.pit import armado

    reg = registro(tmp_path)
    monkeypatch.setattr(services, '_registro_normativo_del_pide', lambda _avisos: reg)
    monkeypatch.setattr(armado, 'tablas_de_costos', lambda _perfil, _raiz, _fecha: (tablas(), []))
    grafo = {'nodos': {f'N{i}': {'kv': 10.0} for i in range(4)}}
    ws = SimpleNamespace(root=tmp_path)
    log: list[str] = []
    perfil = {'escalera': {'modulos_obra': {'banco': DECLARACION['banco']}}}
    p = agente_sombra.obras_con_la_norma(BASE, grafo, ws, perfil, log.append)
    assert dict(p.modulos)['banco'] == 'BC-SINT' and p.tension_min_pu == pytest.approx(0.95)
    assert p.entregable == agente_sombra.ENTREGABLE_OBRAS and p.citas
    assert any('módulos del catálogo' in m for m in log)
    log.clear()
    assert agente_sombra.obras_con_la_norma(BASE, grafo, ws, {}, log.append) is BASE
    assert any('modulos_obra' in m for m in log)
    monkeypatch.setattr(services, '_registro_normativo_del_pide', lambda _avisos: None)
    assert agente_sombra.obras_con_la_norma(BASE, grafo, ws, perfil, log.append) is BASE

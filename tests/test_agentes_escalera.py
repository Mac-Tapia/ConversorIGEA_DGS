"""Spec 114, RF-98 a RF-103: los agentes de obras (MAPPO-GAT y MASAC) eligen entre los escalones de la escalera del
conversor, con sus costos, sus módulos de banco, su vara de máxima y valle y un contrato de acciones versionado.

Usuario, 2026-12-06: «la tensión no necesariamente se corrige con bancos; para eso está la escalera de bancos… el MADRL
debe trabajar con el conversor ya implementado». Las funciones nuevas se piden con ``_de`` para que, sin ellas, la prueba
falle por su aserción y no por un error de importación.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, fields
from pathlib import Path

import numpy as np
import pytest

from convertersmartgrid.adaptadores import madrl_obras as mo
from convertersmartgrid.adaptadores import masac_entorno as me
from convertersmartgrid.aplicacion import escalera_optima as eo


def _de(modulo, nombre: str):
    quien = getattr(modulo, '__name__', type(modulo).__name__)
    assert hasattr(modulo, nombre), f'{quien} no tiene {nombre}: los agentes no usan la escalera del conversor'
    return getattr(modulo, nombre)


def _linea(n: int = 8, p_mw: float = 0.25, x: float = 0.3, kv: float = 10.0, prefijo: str = 'A', km: float | None = 1.0,
           inom: float = 1.0):
    """Un alimentador radial de ``n`` barras, con su fuente dentro de la zona, como los pilotos de la 074."""
    nodos = {f'{prefijo}{i}': {'kv': kv, 'p_mw': p_mw, 'q_mvar': p_mw * 0.8} for i in range(1, n)}
    nodos[f'{prefijo}0'] = {'kv': kv, 'fuente': True, 'v_pu': 1.0}
    ramas = [{'id': f'{prefijo}L{i}', 'clase': 'ElmLne', 'desde': f'{prefijo}{i}', 'hasta': f'{prefijo}{i + 1}',
              'r_ohm': 0.6, 'x_ohm': x, 'inom_ka': inom, 'cerrada': True, **({'km': km} if km else {})}
             for i in range(n - 1)]
    return {'nodos': nodos, 'ramas': ramas}, {prefijo: list(nodos)}


def _p(**cambios) -> mo.ParametrosObras:
    base = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100.0, 'banco_mvar': 0.3,
            'costo_banco': 10.0, 'costo_terna_km': 50.0, 'candidatos': 3, 'max_bancos': 3, 'max_pasos': 8}
    return mo.ParametrosObras(**{**base, **cambios})


# ------------------------------------------------------------------ RF-98: los escalones y su orden
def test_114_rf98_las_acciones_son_los_escalones_de_la_escalera_sin_banco_automatico():
    """114:RF-98 — bancos en las barras de la troncal de ``barras_de_banco_en_troncal``, terna por camino con todas sus
    ramas; ni el banco automático ni su costo existen ya en ninguno de los dos entornos."""
    escalones_de = _de(mo, 'escalones_de')
    g, z = _linea()
    acciones, motivos = escalones_de(g, set(z['A']), _p())
    bancos = [a for a in acciones if a.tipo == 'banco']
    assert 0 < len(bancos) <= eo.PUNTOS_DE_BANCO and all(a.q_mvar == pytest.approx(0.3) for a in bancos)
    terna = next(a for a in acciones if a.tipo == 'terna')
    # La terna va por el camino entero hasta la barra peor (063:RF-32): siete tramos de 1 km a 50 por km.
    assert len(terna.ramas) == 7 and terna.costo == pytest.approx(7 * 50.0) and terna.elemento == terna.ramas[-1]
    assert {a.escalon for a in acciones} <= set(eo.ESCALONES)
    assert 'nivel' in motivos and 'seccion' in motivos and 'regulador' in motivos
    assert 'costo_banco_automatico' not in {f.name for f in fields(me.ParametrosAgente)}
    assert 'automatico' not in me.OBRAS_DE_ALIMENTADOR
    e = me.EntornoAgente(g, me.ParametrosAgente(_p(), 1.0, 5.0))
    e.reset(seed=1)
    tipos = {x.tipo for a in e.possible_agents for x in e.huecos[a] if x is not None}
    assert 'automatico' not in tipos and {'banco', 'terna'} <= tipos


def test_114_rf98_la_mascara_abre_cada_escalon_cuando_el_anterior_se_probo():
    """114:RF-98 — primero los bancos; probado un banco, también la terna; agotados los módulos, solo la terna."""
    abiertos = _de(mo, 'abiertos')
    assert abiertos({'bancos': True, 'terna': True}, ()) == ['bancos']
    assert abiertos({'bancos': True, 'terna': True}, {'bancos'}) == ['bancos', 'terna']
    assert abiertos({'bancos': False, 'seccion': False, 'terna': True}, ()) == ['terna'], 'un escalón sin obra se salta'
    g, z = _linea()
    e = mo.EntornoObras(g, z, _p(max_bancos=2))
    tipos = [a.tipo for a in e.acciones['A']]

    def permitidos() -> set[str]:
        return {tipos[i - 1] for i in np.flatnonzero(e.mascara('A')) if i != mo.NINGUNA}

    assert permitidos() == {'banco'}
    e.paso({'A': int(np.flatnonzero(e.mascara('A'))[1])})
    assert permitidos() == {'banco', 'terna'}
    e.paso({'A': int(np.flatnonzero(e.mascara('A'))[1])})
    if not e.estado.en_norma:
        assert permitidos() == {'terna'}, 'con los dos módulos de su tope, el banco ya no se ofrece'
    assert sum(e.modulos['A'].values()) == 2 and len(e.modulos['A']) == 1, 'los módulos, en una sola barra'


def test_114_rf98_masac_tiene_un_hueco_por_escalon():
    """114:RF-98 — el actor del alimentador: nada, «la escalera», los bancos de la escalera y ``candidatos`` de sección,
    terna y regulador; el estudio de transferencias no tiene obras."""
    p = me.ParametrosAgente(_p(candidatos=2), 1.0, 5.0)
    assert me.acciones_por_nivel(p)['alimentador'] == 2 + eo.PUNTOS_DE_BANCO + 3 * 2
    solo = me.ParametrosAgente(_p(candidatos=0, escalones=('transferencia',)), 1.0, 5.0)
    assert me.acciones_por_nivel(solo)['alimentador'] == 2


# ------------------------------------------------------------------ RF-99: costos y motivos
def test_114_rf99_seccion_regulador_y_nivel_con_sus_reglas_y_sus_motivos():
    """114:RF-99 — la sección con los conductores aptos y su km; el regulador solo en un camino de más de
    ``regulador_min_km`` y con su unidad del catálogo; sin costo o sin conductores, no se ofrecen y se dice por qué."""
    escalones_de = _de(mo, 'escalones_de')
    g, z = _linea(n=10, p_mw=0.3, km=2.0, inom=0.2)
    conductores = (('AAAC 120', 10.0, 0.28, 0.35, 0.33), ('AAAC 240', 10.0, 0.14, 0.33, 0.5))
    p = _p(conductores=conductores, costo_seccion_km=30.0, costo_regulador=900.0, regulador_min_km=15.0,
           margen_sin_tasa=1.0)
    acciones, motivos = escalones_de(g, set(z['A']), p)
    seccion = [a for a in acciones if a.tipo == 'seccion']
    assert seccion and all(a.costo == pytest.approx(a.km * 30.0) and a.conductor for a in seccion)
    reguladores = [a for a in acciones if a.tipo == 'regulador']
    assert reguladores and all(a.costo == 900.0 for a in reguladores)
    assert 'regulador' not in motivos and 'seccion' not in motivos and 'escalera_optima._escalon_nivel' in motivos['nivel']
    _a, motivos = escalones_de(g, set(z['A']), _p(regulador_min_km=50.0, costo_regulador=900.0, margen_sin_tasa=1.0))
    assert '042:RF-49' in motivos['regulador'] and 'conductores' in motivos['seccion']
    _a, motivos = escalones_de(g, set(z['A']), _p(regulador_min_km=15.0, margen_sin_tasa=1.0))
    assert 'sin costo del regulador' in motivos['regulador']


def test_114_rf99_los_costos_salen_de_la_cadena_de_la_escalera(monkeypatch):
    """114:RF-99 — ``costos_de_red`` usa ``costos_de_alternativas``: el banco y el regulador del perfil, y la sección y la
    terna que la escalera deduce del km de cambio de nivel, por confirmar, cada uno con su origen."""
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import agente_sombra

    _de(eo, 'parametros_de_costos')
    perfil = {'escalera': {'moneda': 'USD', 'costos_unitarios': {'bancos': 8000.0, 'reguladores': 30000.0}}}
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: perfil)
    c = agente_sombra.costos_de_red(None)
    esperado = eo.costos_de_alternativas({}, eo.parametros_de_costos(perfil))
    assert c['banco'] == 8000.0 and c['regulador'] == 30000.0 and c['origenes']['banco'] == 'perfil'
    assert c['terna_km'] == pytest.approx(esperado['nueva_terna']['costo_unitario'])
    assert c['seccion_km'] == pytest.approx(esperado['cambio_seccion']['costo_unitario'])
    assert 'por confirmar' in c['origenes']['terna_km'] and 'banco_automatico' not in c


# ------------------------------------------------------------------ RF-100: módulos por tensión y tope de valle
def test_114_rf100_el_banco_es_el_modulo_de_la_tension_de_su_alimentador():
    """114:RF-100 — 300 kvar en 10 kV y 450 kvar en 22,9 kV, el de la tensión más cercana; sin el mapa (parámetros
    anteriores), el banco común solo en la tensión de media más frecuente de la red."""
    assert 'bancos_mvar_por_kv' in {c.name for c in fields(mo.ParametrosObras)}, 'el banco no sale de la tensión'
    p = _p(bancos_mvar_por_kv=((10.0, 0.3), (22.9, 0.45)))
    assert p.banco_de(10.0) == 0.3 and p.banco_de(22.9) == 0.45 and p.banco_de(22.0) == 0.45
    assert _p().banco_de(22.9, kv_comun=10.0) is None and _p().banco_de(10.0, kv_comun=10.0) == 0.3
    escalones_de = _de(mo, 'escalones_de')
    g, z = _linea(kv=22.9, p_mw=1.2, x=1.0)
    acciones, _m = escalones_de(g, set(z['A']), p)
    assert {a.q_mvar for a in acciones if a.tipo == 'banco'} == {0.45}
    _a, motivos = escalones_de(g, set(z['A']), _p(), kv_comun=10.0)
    assert 'bancos_kvar_por_tension' in motivos['bancos']


def test_114_rf100_el_valle_fija_el_tope_de_modulos_y_cada_variante_se_mide_en_los_dos():
    """114:RF-100 — sin valle la escalera pone dos módulos; con valle el segundo pasa del límite, se quita, la barra queda
    con un módulo de tope y la escalera sigue con la terna (073:RF-19, RF-20)."""
    g, z = _linea(p_mw=0.2, x=1.0)
    p = _p(tension_max_pu=1.025, max_bancos=5)
    sin_valle = mo.control_escalera(mo.EntornoObras(g, z, p))
    assert sin_valle['en_norma'] and sum((sin_valle.get('modulos') or {}).values()) == 2
    e = mo.EntornoObras(g, z, p, factor_valle=0.05)
    r = mo.control_escalera(e)
    assert r['en_norma'] and r['modulos'] == {'A7': 1} and e.tope_valle == {'A7': 1}
    assert any(':terna:' in o for o in r['obras']) and r['costo'] == pytest.approx(10.0 + 7 * 50.0)
    # El módulo quitado no se cobra: un banco y la terna.
    assert e.medir_grafo(e.grafo, e.agregados)[0].en_norma


# ------------------------------------------------------------------ RF-101: la vara de la escalera
def test_114_rf101_la_sobretension_de_partida_solo_cuenta_si_una_obra_la_empeora():
    """114:RF-101 — una red que parte con sobretensión en valle está «en norma» para el entorno si nada la empeora;
    un banco que la sube sí cuenta. CAB_CHI201 de Pisco (2,95 p.u. en valle) no es una violación sin acción."""
    vara_de = _de(mo, 'vara_de')
    g, z = _linea(p_mw=0.01)
    g['nodos']['A0']['v_pu'] = 1.08
    p = _p()
    e = mo.EntornoObras(g, z, p, factor_valle=0.5)
    assert e.estado.en_norma, 'lo que ya estaba fuera no pide obras'
    absoluta = mo.evaluar_grafo(g, p)
    assert absoluta.sobretension > 0
    m = mo.muestra(g)
    r = mo.ModeloRadial().predecir(g)
    vara = vara_de(m, np.asarray(r['v']), np.asarray(r['theta']), p, 'valle')
    peor = dict(g, nodos={**g['nodos'], 'A7': {**g['nodos']['A7'], 'q_mvar': -1.5}})
    assert mo.evaluar_zonas(peor, p, None, vara)[0].sobretension > 0, 'empeorar sí cuenta'
    avisos = me.avisos_de_partida(g, me.ParametrosAgente(p, 1.0, 5.0, factor_valle=0.5))
    assert avisos and {a['caso'] for a in avisos} == {'maxima', 'valle'}


# ------------------------------------------------------------------ RF-102: «sin acción» solo sin escalón
def test_114_rf102_sin_accion_solo_si_ningun_escalon_la_corrige():
    """114:RF-102 — una sobrecarga con terna no es «sin acción»; sin costo de terna ni conductores, sí, y dice el motivo
    de cada escalón que la corregiría."""
    g, z = _linea(n=4, p_mw=1.5, inom=0.1)
    con = mo.EntornoObras(g, z, _p(tension_min_pu=0.5))
    assert con.estado.sobrecarga > 0 and _de(con, 'sin_oferta')() == []
    sin = mo.EntornoObras(g, z, _p(tension_min_pu=0.5, costo_terna_km=None))
    faltan = sin.sin_oferta()
    assert faltan and faltan[0]['violacion'] == 'sobrecarga'
    texto = ' '.join(faltan[0]['falta'])
    assert 'terna: sin costo' in texto and 'seccion:' in texto and 'nivel:' in texto
    datos = asdict(me.ParametrosAgente(_p(tension_min_pu=0.5, costo_terna_km=None), 1.0, 5.0))
    r = me.factibilidad_obras(g, datos, familia='masac_obras')
    assert r['factible'] is False and 'terna: sin costo' in r['motivo']


# ------------------------------------------------------------------ RF-103: el contrato
def test_114_rf103_una_politica_de_otro_contrato_se_rechaza(tmp_path, monkeypatch):
    """114:RF-103 — sin ``acciones`` o con otra, la puerta, el examen y la web la rechazan pidiendo reentrenar."""
    exigir = _de(mo, 'exigir_contrato')
    exigir({'acciones': mo.CONTRATO_ACCIONES})
    for viejo in ({}, {'acciones': 'v0'}, None):
        with pytest.raises(mo.EntornoError, match='vuelva a entrenarla'):
            exigir(viejo)
    assert me.EntornoAgente.metadata['acciones'] == mo.CONTRATO_ACCIONES
    from convertersmartgrid.adaptadores.madrl_politica import OBSERVACION
    from convertersmartgrid.presentacion.web import agente_sombra
    from convertersmartgrid.presentacion.web.requisitos import UserError

    (tmp_path / 'modelo.json').write_text(json.dumps({'observacion': OBSERVACION}), encoding='utf-8')
    monkeypatch.setattr(agente_sombra, 'carpeta_politica_obras', lambda: tmp_path)
    with pytest.raises(UserError, match='vuelva a entrenarla'):
        agente_sombra.exigir_politica_de_obras()
    # 114:RF-113: con la huella de las reglas de hoy, como la deja quien entrena (``manifiesto_modelo``).
    from convertersmartgrid.dominio.reglas_conversor import huella
    (tmp_path / 'modelo.json').write_text(json.dumps({'observacion': OBSERVACION, 'acciones': mo.CONTRATO_ACCIONES,
                                                      'reglas': huella()}), encoding='utf-8')
    assert agente_sombra.exigir_politica_de_obras() == tmp_path


# ------------------------------------------------------------------ la red real (RF-34 con RF-98 a RF-102)
RED_REAL = os.environ.get('CSG_RED_SISTEMA', '')


@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
@pytest.mark.parametrize('familia', ['madrl_obras', 'masac_obras'])
def test_114_rf102_la_red_real_es_factible_con_la_escalera(familia):
    """114:RF-34, RF-98 a RF-102 — en la red real (Pisco, 2026-12-06) las dos familias llegan a norma con los escalones
    de la escalera; la sobretensión de valle de partida queda como aviso, no como violación sin acción."""
    r = me.factibilidad_de_carpeta(Path(RED_REAL), familia)
    assert r['factible'] is True, r['motivo']
    assert r['sin_accion'] == [] and r.get('acciones') == _de(mo, 'CONTRATO_ACCIONES')
    assert all(a['violacion'] == 'sobretension' for a in r['avisos'])


@pytest.mark.skipif(not RED_REAL, reason='sin CSG_RED_SISTEMA (la red real de un sistema, fuera de git)')
@pytest.mark.parametrize('familia', ['madrl_obras', 'masac_obras'])
def test_114_rf98_rf103_humo_del_entrenamiento_en_cpu_con_la_red_real(familia, tmp_path):
    """114:RF-98, RF-103 (T45) — el montaje de ``madrl_entrenar.py`` y de ``masac_agente.py entrenar`` con la red real
    y sus parámetros termina con 0 en la CPU, con lo mínimo (una iteración o un episodio: no es un entrenamiento, que
    va por Colab), y la política que deja lleva el contrato de acciones de la escalera.

    El NSGA-II de comparación va con una generación: las 30 son 1200 flujos del sistema entero, y con otra sesión de la
    puerta a la vez pasaban de los 30 min (2026-12-22 y 23)."""
    import subprocess
    import sys

    repo = Path(__file__).resolve().parents[1]
    red = Path(RED_REAL)
    modelo = tmp_path / 'modelo'
    if familia == 'madrl_obras':
        orden = [repo / 'tools' / 'madrl_entrenar.py', '--grafo', red / 'grafo.json', '--parametros',
                 red / 'parametros.json', '--politica', 'gatv2', '--iteraciones', '1', '--generaciones-nsga2', '1',
                 '--dispositivo', 'cpu', '--modelo-salida', modelo, '--salida', tmp_path / 'r.json']
    else:
        orden = [repo / 'tools' / 'masac_agente.py', 'entrenar', '--grafo', red / 'grafo.json', '--parametros',
                 red / 'parametros.json', '--episodios', '1', '--semilla', '1', '--dispositivo', 'cpu',
                 '--modelo-salida', modelo, '--salida', tmp_path / 'r.json']
    r = subprocess.run([sys.executable, *map(str, orden)], capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=1800, cwd=repo)
    assert r.returncode == 0, (r.stdout[-3000:], r.stderr[-3000:])
    manifiestos = [json.loads(p.read_text(encoding='utf-8')) for p in modelo.rglob('*.json')]
    assert any(m.get('acciones') == _de(mo, 'CONTRATO_ACCIONES') for m in manifiestos if isinstance(m, dict))

"""Spec 082 (P2 de la investigación del 06-12): más familias reales para la PINN.

La matriz del gemelo (amplía 024:RF-11, RF-12 y 027:RF-4): demanda del valle a la punta por hipercubo latino, maniobras
N-1 solo en interruptores y seccionadores, y las obras de la escalera como contrafactuales propios; cada variante, su
familia, sin cambiar la del caso base. Pruebas puras y contra ``fake_pf``; la red real, con ``CSG_RED_SISTEMA``.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from pathlib import Path

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo, contrato_fisico

from convertersmartgrid.adaptadores.digital_twin import escenarios as es
from convertersmartgrid.adaptadores.digital_twin import matriz_familias as mf
from convertersmartgrid.adaptadores.digital_twin.oraculo import (
    VERSION_GRAFO,
    herencia_independiente,
)


def _red(rnd: random.Random, n: int = 12) -> dict:
    """Un alimentador radial de ``n`` barras con su cabecera (acoplador), un seccionador a mitad (tramo con interruptor
    en su cubículo), un enlace abierto con el vecino, un transformador y cargas sorteadas."""
    nodos = {'SET': {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0, 'angulo_deg': 0.0}}
    for i in range(n):
        p = rnd.uniform(0.05, 0.25)
        nodos[f'N{i}'] = {'kv': 10.0, 'p_mw': p, 'q_mvar': p / 3, 'fuente': False, 'carga_p_mw': p,
                          'carga_q_mvar': p / 3, 'gen_p_mw': 0.0, 'gen_q_mvar': 0.0, 'banco_q_mvar': 0.0}
    nodos['V0'] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False, 'carga_p_mw': 0.0, 'carga_q_mvar': 0.0,
                   'gen_p_mw': 0.0, 'gen_q_mvar': 0.0, 'banco_q_mvar': 0.0}
    ramas = [{'id': 'ElmCoup:Red\\CAB_F1.ElmCoup', 'clase': 'ElmCoup', 'desde': 'SET', 'hasta': 'N0', 'cerrada': True,
              'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0},
             {'id': 'ElmCoup:Red\\ENL_F1_F2.ElmCoup', 'clase': 'ElmCoup', 'desde': f'N{n - 1}', 'hasta': 'V0',
              'cerrada': False, 'r_ohm': 0.0, 'x_ohm': 0.0, 'inom_ka': 0.0}]
    for i in range(1, n):
        ramas.append({'id': f'ElmLne:Red\\F1_L{i}.ElmLne', 'clase': 'ElmLne', 'desde': f'N{rnd.randrange(max(0, i - 2), i)}',
                      'hasta': f'N{i}', 'cerrada': True, 'r_ohm': rnd.uniform(0.2, 0.8), 'x_ohm': rnd.uniform(0.2, 0.6),
                      'inom_ka': 0.2, 'fases': 3})
    ramas.append({'id': 'ElmLne:Red\\F1_X.ElmLne', 'clase': 'ElmLne', 'desde': 'N1', 'hasta': 'N2', 'cerrada': False,
                  'r_ohm': 0.3, 'x_ohm': 0.2, 'inom_ka': 0.2, 'fases': 3})
    return {'version': VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


#: Las obras de la escalera, como las guarda el espacio (``obras_pf.Obra.a_dict`` con su ``id``).
OBRAS = [
    {'id': 'a1', 'clase': 'condensador', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'barra': 'N7', 'q_kvar': 300.0,
     'escalones': 1},
    {'id': 'a2', 'clase': 'seccion', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'tramos': ['F1_L2', 'F1_L3'],
     'tipo': {'nombre': 'AAAC_120', 'origen': 'proyecto'}},
    {'id': 'a3', 'clase': 'terna', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'tramos': ['F1_L1']},
    {'id': 'a4', 'clase': 'regulador', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'tramo': 'F1_L4',
     'consigna_pu': 1.0, 'rango_pct': 10.0, 'pasos': 16},
    {'id': 'a5', 'clase': 'maniobra', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'vecino': 'F2',
     'maniobra': 'F1_L5', 'maniobra_clase': 'StaSwitch', 'enlace': 'ENL_F1_F2', 'enlace_clase': 'ElmCoup'},
    # Una SET nueva no es una obra de la escalera del gemelo: no entra en la matriz.
    {'id': 'a6', 'clase': 'set_nueva', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'ramas': ['F1/N3']},
]


def _familia_v1(episodio: dict) -> str:
    """La familia como se calculaba antes de la 082:RF-94 (proyecto, alimentadores y tramos abiertos)."""
    nativo, accion = episodio.get('nativo') or {}, episodio.get('accion') or {}
    abiertos = sorted((accion.get('escenario') or {}).get('tramos_abiertos') or
                      (episodio.get('topologia') or {}).get('frontera') or [])
    base = [nativo.get('project'), sorted(nativo.get('feeders') or []), abiertos]
    return hashlib.sha256(json.dumps(base, sort_keys=True).encode()).hexdigest()[:16]


def _episodio(v: mf.Variante, proyecto='P', feeders=('F1',)) -> dict:
    return {'nativo': {'project': proyecto, 'feeders': list(feeders)}, 'accion': {'escenario': v.escenario()}}


def test_matriz_con_hipercubo_por_estado_y_semilla_fija():
    """082:RF-90 — cada estado de la matriz (intacto, cada maniobra y cada obra) lleva los factores del hipercubo latino
    del valle a la punta; misma semilla, misma matriz."""
    semilla = random.randrange(1 << 30)
    rnd = random.Random(semilla)
    g = _red(rnd)
    factores = es.factores_hipercubo(0.35, 1.1, rnd.randint(3, 9), semilla)
    m = mf.matriz_familias(g, factores, obras=OBRAS, semilla=semilla)
    estados: dict = {}
    for v in m:
        estados.setdefault(v.familia_local, set()).add(v.factor_carga)
    assert estados and all(fs == set(factores) for fs in estados.values()), semilla
    assert m == mf.matriz_familias(g, factores, obras=list(reversed(OBRAS)), semilla=semilla)
    assert len({v.clave for v in m}) == len(m)


def test_n_menos_1_solo_en_interruptores_y_seccionadores():
    """082:RF-91 — la N-1 abre solo acopladores e interruptores de cubículo cerrados; nunca un tramo sin maniobra, un
    transformador ni un enlace que ya está abierto."""
    g = _red(random.Random(3))
    extra = ['StaSwitch:F1_L5']
    maniobras = mf.maniobras_del_grafo(g, extra)
    assert maniobras == ['ElmCoup:CAB_F1', 'StaSwitch:F1_L5']
    m = mf.matriz_familias(g, (0.5, 1.0), maniobras=extra)
    abiertas = {a for v in m for a in v.maniobras_abiertas}
    assert abiertas == set(maniobras)
    assert all(not v.escenario()['tramos_abiertos'] for v in m)
    v = next(v for v in m if v.maniobras_abiertas == ('StaSwitch:F1_L5',))
    cerradas = {r['id']: r['cerrada'] for r in mf.aplicar_variante(g, v)['ramas']}
    assert cerradas['ElmLne:Red\\F1_L5.ElmLne'] is False
    assert sum(not c for c in cerradas.values()) == sum(not r['cerrada'] for r in g['ramas']) + 1
    # «contingencias» sortea con su semilla entre las maniobras, nunca fuera de ellas.
    sorteo = mf.matriz_familias(g, (1.0,), maniobras=extra, contingencias=1, semilla=11)
    assert len([v for v in sorteo if v.maniobras_abiertas]) == 1
    assert sorteo == mf.matriz_familias(g, (1.0,), maniobras=extra, contingencias=1, semilla=11)


def test_obras_de_la_escalera_son_familias_propias():
    """082:RF-92 / 082:RF-94 — bancos, sección, terna, regulador y transferencia, cada uno su familia; los puntos de
    demanda de una variante comparten familia y partición; lo que no es de la escalera no entra."""
    g = _red(random.Random(5))
    m = mf.matriz_familias(g, (0.4, 0.8, 1.1), obras=OBRAS)
    clases = {(v.obra or {}).get('clase') for v in m} - {None}
    assert clases == set(mf.OBRAS_DE_LA_ESCALERA) == {'condensador', 'seccion', 'terna', 'regulador', 'maniobra'}
    assert all('id' not in (v.obra or {}) for v in m)
    por_familia: dict = {}
    for v in m:
        por_familia.setdefault(es.familia(_episodio(v)), set()).add(v.familia_local)
    assert all(len(s) == 1 for s in por_familia.values())
    assert len(por_familia) == 1 + 1 + 5            # intacto, la cabecera y las cinco obras
    for fam in por_familia:
        assert len({es.particion(fam)}) == 1
    # La misma obra repetida en el espacio no es otra familia.
    assert mf.contar_familias(mf.matriz_familias(g, (1.0,), obras=OBRAS + OBRAS[:2])) == len(por_familia)


def test_la_variante_no_inventa_sed_ni_cargas():
    """082:RF-93 — una variante no añade ni quita barras ni cargas: escala la demanda medida, abre maniobras y pone la
    obra donde la escalera la dejó; una obra en una barra que la red no tiene no entra en la matriz."""
    g = _red(random.Random(8))
    m = mf.matriz_familias(g, (0.6, 1.2), obras=OBRAS + [{**OBRAS[0], 'barra': 'NO_EXISTE'}])
    assert not any((v.obra or {}).get('barra') == 'NO_EXISTE' for v in m)
    cargas = {n for n, d in g['nodos'].items() if d.get('carga_p_mw')}
    for v in m:
        h = mf.aplicar_variante(g, v)
        assert set(h['nodos']) == set(g['nodos']) and len(h['ramas']) == len(g['ramas'])
        assert {n for n, d in h['nodos'].items() if d.get('carga_p_mw')} == cargas
        for n in cargas:
            assert h['nodos'][n]['carga_p_mw'] == pytest.approx(g['nodos'][n]['carga_p_mw'] * v.factor_carga)
    banco = next(v for v in m if (v.obra or {}).get('clase') == 'condensador' and v.factor_carga == 1.2)
    assert mf.aplicar_variante(g, banco)['nodos']['N7']['banco_q_mvar'] == pytest.approx(0.3)


def test_la_familia_del_caso_base_no_cambia_y_la_genealogia_sigue():
    """082:RF-95 / 082:RF-96 — un episodio sin maniobra ni obra de la matriz conserva su familia de antes; la de una
    variante lleva la versión del reparto; la genealogía de un modelo anterior sigue acreditada."""
    rnd = random.Random(random.randrange(1 << 30))
    viejos = [{'nativo': {'project': 'P', 'feeders': ['F1']},
               'accion': {'escenario': {'factor_carga': rnd.uniform(0.3, 1.3), 'tramos_abiertos': t}}}
              for t in ([], ['F1_L2'], ['F1_L3'])]
    viejos.append({'nativo': {'project': 'P', 'feeders': ['F1']}, 'accion': {}, 'topologia': {'frontera': ['X']}})
    assert [es.familia(e) for e in viejos] == [_familia_v1(e) for e in viejos]
    base = mf.Variante(0.8)
    assert es.familia(_episodio(base)) == _familia_v1(_episodio(base))
    assert mf.huella_de_variante(base.escenario()) is None
    variante = mf.Variante(0.8, ('ElmCoup:CAB_F1',))
    huella = mf.huella_de_variante(variante.escenario())
    assert huella and huella['reparto'] == mf.VERSION_REPARTO == 2
    assert es.familia(_episodio(variante)) != _familia_v1(_episodio(variante))
    # El modelo anterior vio las familias v1; las nuevas no caen en lo que vio.
    previas = {'entrenamiento': ['r:' + _familia_v1(viejos[0])], 'validacion': ['r:' + _familia_v1(viejos[1])]}
    actuales = {'calibracion': ['r:' + es.familia(_episodio(variante))], 'prueba': ['r:' + _familia_v1(viejos[2])]}
    assert herencia_independiente(previas, actuales)
    assert not herencia_independiente(previas, {'calibracion': ['r:' + es.familia(viejos[0])], 'prueba': []})


def test_preseleccion_con_la_fisica_en_lote_una_familia_cada_vez(monkeypatch):
    """082:RF-97 — sin oráculo, el flujo por fases en lote de 082:RF-25 (una llamada por estado topológico) mide la
    matriz; primero una variante de cada familia, la más exigida, y fuera la que deja sin tensión toda la carga."""
    from convertersmartgrid.adaptadores.digital_twin import flujo_fases

    g = _red(random.Random(13))
    llamadas = []
    real = flujo_fases.resolver_red_lote
    monkeypatch.setattr(flujo_fases, 'resolver_red_lote',
                        lambda sis, demandas, **k: llamadas.append(len(demandas)) or real(sis, demandas, **k))
    m = mf.matriz_familias(g, (0.4, 0.8, 1.2), obras=OBRAS[:3])
    familias = {v.familia_local for v in m}
    elegidas, informe = mf.preseleccionar(g, m, len(familias) - 1)
    assert llamadas and all(n == 3 for n in llamadas)
    # La cabecera abierta deja sin fuente toda la carga del alimentador: no enseña.
    assert all(v.maniobras_abiertas != ('ElmCoup:CAB_F1',) for v in elegidas)
    assert any(f['motivo'] for f in informe if f['maniobras_abiertas'] == ['ElmCoup:CAB_F1'])
    assert len({v.familia_local for v in elegidas}) == len(elegidas) == len(familias) - 1
    assert all(v.factor_carga == 1.2 for v in elegidas)          # en cada familia, la más exigida primero
    hechos = {elegidas[0].clave}
    otra, _ = mf.preseleccionar(g, m, 50, hechos=hechos)
    assert hechos.isdisjoint(v.clave for v in otra)


def test_preseleccion_con_el_oraculo_en_uso():
    """082:RF-97 — con el oráculo en uso, primero donde más duda, una familia cada vez, con la función de incertidumbre
    del aprendizaje activo (024:RF-40) sobre el estado de la variante."""
    g = _red(random.Random(17))
    m = mf.matriz_familias(g, (0.5, 1.0), obras=OBRAS[:2])
    vistos = []

    def incertidumbre_de(grafo):
        vistos.append(grafo)
        banco = grafo['nodos']['N7'].get('banco_q_mvar')
        return lambda e: (10.0 if banco else 1.0) + e.factor_carga

    elegidas, _ = mf.preseleccionar(g, m, 2, incertidumbre_de=incertidumbre_de)
    assert vistos and (elegidas[0].obra or {}).get('clase') == 'condensador' and elegidas[0].factor_carga == 1.0
    assert elegidas[1].familia_local != elegidas[0].familia_local


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('escenarios_pf.py', 'escenarios_pf_guion', tools_en_path=True)


def _app(seccionador=True):
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=3, bt=True, flujo=True)
    app.carpetas['study'].CreateObject('IntCase', 'Sin proyecto')
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    if seccionador:
        ln = next(o for o in app.proyecto.GetContents('*.ElmLne', 1) if o.loc_name == 'F1_L2')
        sw = ln.bus1.CreateObject('StaSwitch', 'Switch')
        sw.on_off = 1
    return app


def _plan(**extra):
    plan = {'project': 'P', 'feeders': ['F1'], 'case': 'sin_proyecto',
            'native_action_context': contexto_nativo('P', ['F1'], 'gemelo_escenarios')}
    plan.update(extra)
    return plan


def test_el_guion_lista_las_maniobras_y_abre_el_seccionador(guion):
    """082:RF-91 — la copia lista los seccionadores de cubículo de los tramos; el escenario abre el seccionador, no el
    tramo, y lo devuelve a su estado; una maniobra que no está no se simula con otro nombre."""
    app = _app()
    informe, rc = guion.ejecutar(app, _plan(solo_tramos=True))
    assert rc == 0 and informe.get('maniobras') == ['StaSwitch:F1_L2']
    escenarios = [{'factor_carga': 1.0, 'tramos_abiertos': []},
                  {'factor_carga': 1.0, 'tramos_abiertos': [], 'maniobras_abiertas': ['StaSwitch:F1_L2']},
                  {'factor_carga': 1.0, 'tramos_abiertos': [], 'maniobras_abiertas': ['ElmCoup:NO_ESTA']}]
    informe, rc = guion.ejecutar(app, _plan(escenarios=escenarios))
    assert rc == 0 and len(informe['escenarios']) == 2
    a, b = (f['lectura'] for f in informe['escenarios'])
    assert len(b['topologia']['componentes']) == len(a['topologia']['componentes']) + 1
    assert any('NO_ESTA' in x for x in informe['avisos'])
    sw = next(iter(app.proyecto.GetContents('*.StaSwitch', 1)))
    assert sw.on_off == 1 and all(not ln.outserv for ln in app.proyecto.GetContents('*.ElmLne', 1))


def test_el_guion_construye_cada_obra_en_su_copia(guion, monkeypatch):
    """082:RF-92 — cada obra se construye con el mismo guion de las obras (evaluando) en una copia propia, en el caso de
    los escenarios, y sus puntos de demanda se miden con ella; todas las copias se borran al terminar."""
    pedidos = []

    def aplicar(app, plan, simular=False, cancelado=None):
        pedidos.append(plan)
        assert app.GetActiveProject().loc_name == plan['project']
        ln = next(o for o in app.GetActiveProject().GetContents('*.ElmLne', 1) if o.loc_name == 'F1_L1')
        ln.nlnum = 2
        return {'obras': [{'obra': 1, 'variacion': 'Obra_1', 'error': ''}]}, 0

    monkeypatch.setattr(guion, '_aplicador_de_obras', lambda: aplicar, raising=False)
    app = _app(seccionador=False)
    obra = {k: v for k, v in OBRAS[2].items() if k != 'id'}
    escenarios = [{'factor_carga': 1.0, 'tramos_abiertos': []},
                  {'factor_carga': 0.5, 'tramos_abiertos': [], 'obra': obra},
                  {'factor_carga': 1.0, 'tramos_abiertos': [], 'obra': obra}]
    informe, rc = guion.ejecutar(app, _plan(escenarios=escenarios))
    assert rc == 0 and len(informe['escenarios']) == 3
    assert len(pedidos) == 1 and pedidos[0]['evaluando'] is True
    assert pedidos[0]['obras'] == [{**obra, 'casos': ['Sin proyecto']}]
    assert [f['escenario'].get('obra') for f in informe['escenarios']] == [None, obra, obra]
    copias = [o.loc_name for o in app.borrados if '_gemelo_' in o.loc_name]
    assert len(copias) == 2 and len(set(copias)) == 2


def test_la_web_arma_la_matriz_de_familias(monkeypatch, tmp_path):
    """082:RF-90 / 082:RF-91 / 082:RF-92 / 082:RF-97 — la web arma la matriz con las maniobras de la copia y las obras
    de la escalera de esos alimentadores, la preselecciona y manda a DIgSILENT las variantes con su obra y su maniobra."""
    from threading import Lock
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.digital_twin import buffer, oraculo
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    g = _red(random.Random(21))
    otra = {**OBRAS[0], 'id': 'z9', 'alimentador': 'OTRO'}
    ws = SimpleNamespace(lock=Lock(), curvas_cabecera={}, out_dir=tmp_path, root=tmp_path, obras=OBRAS + [otra])
    planes, recibidas = [], []

    def guion_pf(_ws, _ctx, _guion, plan, **_k):
        planes.append(plan)
        if plan.get('solo_tramos'):
            return 0, {'tramos': ['F1_L1'], 'maniobras': ['StaSwitch:F1_L5'], 'grafo': g}, None
        return 0, {'error': 'parado'}, None

    def preseleccionar(grafo, variantes, n, **k):
        recibidas.extend(variantes)
        return list(variantes)[:n], []

    monkeypatch.setattr(services, 'native_action_context', lambda *a: {'feeders': ['F1']})
    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'c')
    monkeypatch.setattr(services, '_guion_pf', guion_pf)
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *a, **k: {'gemelo': {}})
    monkeypatch.setattr(buffer, 'BuferEpisodios', lambda *a, **k: SimpleNamespace(consultar=lambda _c: []))
    monkeypatch.setattr(oraculo, 'incertidumbre_de_escenarios', lambda _g: None)
    monkeypatch.setattr(mf, 'preseleccionar', preseleccionar)
    with pytest.raises(services.UserError):
        services.gemelo_aprender(ws, SimpleNamespace(log=lambda _m: None), 'P', ['F1'], n=len(OBRAS) * 20)
    assert {a for v in recibidas for a in v.maniobras_abiertas} == {'ElmCoup:CAB_F1', 'StaSwitch:F1_L5'}
    assert {(v.obra or {}).get('clase') for v in recibidas} - {None} == set(mf.OBRAS_DE_LA_ESCALERA)
    assert all((v.obra or {}).get('alimentador') != 'OTRO' for v in recibidas)
    enviados = next(p for p in planes if not p.get('solo_tramos'))['escenarios']
    assert enviados and all(not e['tramos_abiertos'] for e in enviados)
    assert any(e.get('obra') for e in enviados) and any(e.get('maniobras_abiertas') for e in enviados)


def test_familias_de_la_red_real_solo_contando():
    """082:RF-98 — sobre el grafo de una red real (``CSG_RED_SISTEMA``), sin DIgSILENT: las familias que da la matriz
    son la del estado intacto más una por cada maniobra cerrada, y dice cuántas dejan carga con tensión."""
    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA no está definida (114 T13): la red real no se cuenta')
    g = json.loads((Path(carpeta) / 'grafo.json').read_text(encoding='utf-8'))
    cuenta = mf.contar_red(g, es.factores_hipercubo(0.4, 1.1, 8, 0)) or {}
    acopladores = sum(1 for r in g['ramas'] if r.get('clase') == 'ElmCoup' and r.get('cerrada', True))
    assert cuenta.get('maniobras') == acopladores
    assert cuenta.get('familias') == 1 + cuenta.get('maniobras', 0) + cuenta.get('obras', 0)
    assert cuenta.get('escenarios') == 8 * cuenta.get('familias', 0)
    assert 1 <= cuenta.get('familias_con_carga', 0) <= cuenta.get('familias', 0)
    print(f"\nRed real: {cuenta}")

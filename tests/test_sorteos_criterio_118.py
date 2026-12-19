"""Spec 118, RF-2: el oráculo juzga sus sorteos con el criterio de DIgSILENT (``tools/obras_pf.py``).

Sin DIgSILENT: la regla por etapas y la parada bayesiana sobre secuencias sorteadas con semilla, la demanda de cada
sorteo como la escribe ``obras_pf._Sorteo.escalar`` y una red sintética de dos alimentadores donde la media de los
factores (lo que hacía el oráculo) aprueba lo que el factor de cada alimentador (lo que hace DIgSILENT) rechaza.
"""
from __future__ import annotations

import os
import random
from pathlib import Path

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.dominio import sorteos_criterio as sc
from convertersmartgrid.dominio.seleccion_bayesiana import Seguimiento

RAIZ = Path(__file__).resolve().parents[1]
SEMILLA = int(os.environ.get('CSG_SCALE_SEED') or random.SystemRandom().randrange(1, 10**6))


def _p(**kw) -> eo.Parametros:
    base = {'cumplimiento': 0.95, 'sorteos': 200, 'semilla': 7, 'tolerancia_pu': 0.001, 'tolerancia_carga_pct': 1.0,
            'max_variantes': 40, 'tasa': 0.12, 'vida': 20, 'tension_min_pu': 0.95, 'tension_max_pu': 1.05,
            'cargabilidad_max_pct': 100.0}
    base.update(kw)
    return eo.Parametros(**base)


def _referencia(resultados: list[bool], p: eo.Parametros, bayesiana: bool) -> tuple[float, int]:
    """``sortear`` y ``por_etapas`` de ``tools/obras_pf.py`` (líneas 5402-5455 del 2026-12-15), copiados con sus nombres
    para que la prueba falle si el módulo se aparta de DIgSILENT; la guarda de abajo vigila que sigan siendo esas."""
    sorteos = resultados
    certeza: dict = {}

    def sortear(desde=0, hasta=None, fallos_antes=0):
        hasta = len(sorteos) if hasta is None else hasta
        seg = Seguimiento(len(sorteos), p.cumplimiento, bayesiana=bayesiana,
                          cumplen=desde - fallos_antes, fallan=fallos_antes)
        admite = int((1 - p.cumplimiento) * len(sorteos) + 1e-9)
        for bien in sorteos[desde:hasta]:
            if seg.anota(bien):
                break
        certeza.clear()
        certeza.update(seg.resumen())
        if seg.bayesiana:
            return seg.fraccion()
        fallos = seg.fallan
        if fallos > admite:
            return (len(sorteos) - fallos) / len(sorteos) if hasta == len(sorteos) else seg.cumplen / seg.medidos
        return (hasta - fallos) / hasta

    n = len(sorteos)
    en_primera = len(sorteos) if not 0 < p.sorteos_etapa < len(sorteos) else p.sorteos_etapa
    fraccion = sortear(0, en_primera)
    decidida = bool(certeza.get('parada')) if bayesiana else False
    if decidida or not eo.hace_falta_seguir(fraccion, en_primera, n, p):
        return fraccion, certeza.get('sorteos_usados') or en_primera
    fallos = round((1 - fraccion) * en_primera)
    fraccion = sortear(en_primera, n, fallos)
    return fraccion, certeza.get('sorteos_usados') or n


def test_la_regla_es_la_de_obras_pf_en_secuencias_sorteadas():
    """118:RF-2 — con secuencias sorteadas (semilla en el mensaje), la fracción, el veredicto y los sorteos usados son
    los de ``sortear``/``por_etapas`` de DIgSILENT, con y sin parada bayesiana, con etapas y sin ellas."""
    rng = random.Random(SEMILLA)
    for _ in range(300):
        n = rng.choice([1, 5, 10, 37, 50, 120, 200])
        prob = rng.choice([0.0, 0.5, 0.85, 0.93, 0.96, 0.99, 1.0])
        resultados = [rng.random() < prob for _ in range(n)]
        p = _p(sorteos=n, sorteos_etapa=rng.choice([0, 10, 50, 300]), cumplimiento=rng.choice([0.9, 0.95, 1.0]))
        for bayesiana in (False, True):
            esperado, usados = _referencia(resultados, p, bayesiana)
            j = sc.juzgar_sorteos(resultados, n, sc.CriterioSorteos.de_parametros(p, bayesiana=bayesiana))
            assert j['fraccion'] == pytest.approx(esperado), f'semilla {SEMILLA}'
            assert j['sorteos_usados'] == usados, f'semilla {SEMILLA}'
            assert j['cumple'] == (esperado >= p.cumplimiento), f'semilla {SEMILLA}'
            assert all(not resultados[i] for i in j['fallidos']), f'semilla {SEMILLA}'


def test_solo_pide_los_sorteos_que_mediria_digsilent():
    """118:RF-2 — ``cumple_en`` se pide en el orden de DIgSILENT y solo hasta donde él para: el oráculo se ahorra lo
    mismo que DIgSILENT."""
    rng = random.Random(SEMILLA + 1)
    for _ in range(100):
        resultados = [rng.random() < rng.choice([0.6, 0.97, 1.0]) for _ in range(200)]
        pedidos: list[int] = []

        def cumple_en(i, r=resultados, pedidos=pedidos):
            pedidos.append(i)
            return r[i]
        j = sc.juzgar_sorteos(cumple_en, 200, sc.CriterioSorteos(0.95))
        assert pedidos == list(range(len(pedidos))), f'semilla {SEMILLA}'
        assert len(pedidos) == j['sorteos_usados'], f'semilla {SEMILLA}'


def test_casos_que_se_vieron_en_digsilent():
    """118:RF-2 — lo medido el 2026-12-09: con ocho fallos en los diez primeros la posterior para en el 20 % (la mayoría
    de los 39 falsos factibles por «sorteos»); dos fallos al principio no la paran y la variante sigue hasta cumplir;
    sin fallos, la primera etapa basta; sin parada bayesiana, diez fallos en 200 cumplen el 95 % y once no."""
    c = sc.CriterioSorteos(0.95)
    j = sc.juzgar_sorteos([False] * 8 + [True] * 192, 200, c)
    assert (j['fraccion'], j['sorteos_usados'], j['cumple'], j['parada']) == (0.2, 10, False, 'no_cumple')
    j = sc.juzgar_sorteos([True] * 8 + [False] * 2 + [True] * 190, 200, c)
    assert j['cumple'] and j['parada'] == 'cumple' and j['sorteos_usados'] > 50
    j = sc.juzgar_sorteos([True] * 200, 200, c)
    assert (j['fraccion'], j['sorteos_usados'], j['cumple']) == (1.0, 50, True)
    sin_bayes = sc.CriterioSorteos(0.95, bayesiana=False)
    diez = [False] * 2 + [True] * 48 + [False] * 8 + [True] * 142
    j = sc.juzgar_sorteos(diez, 200, sin_bayes)
    assert (j['fraccion'], j['sorteos_usados'], j['cumple']) == (0.95, 200, True)
    once = [False] * 2 + [True] * 48 + [False] * 9 + [True] * 141
    j = sc.juzgar_sorteos(once, 200, sin_bayes)
    assert j['fraccion'] == pytest.approx(189 / 200) and not j['cumple']
    # Sin sorteos (la curva sin un instante con todos medidos, 042:RF-42), solo la máxima.
    assert sc.juzgar_sorteos([], 0, c)['fraccion'] is None and sc.juzgar_sorteos([], 0, c)['cumple']


def test_el_criterio_lee_los_parametros_y_la_etapa_de_la_escalera():
    """118:RF-2 — los umbrales salen de ``Parametros`` (los del perfil), no del código; la decisión de seguir es la de
    ``escalera_optima.hace_falta_seguir``."""
    p = _p(cumplimiento=0.9, sorteos_etapa=30, sorteos_decide_si=0.97, sorteos_decide_no=0.8)
    c = sc.CriterioSorteos.de_parametros(p, bayesiana=False)
    assert (c.cumplimiento, c.etapa, c.decide_si, c.decide_no, c.bayesiana) == (0.9, 30, 0.97, 0.8, False)
    d = _p()
    assert (d.sorteos_etapa, d.sorteos_decide_si, d.sorteos_decide_no) == (sc.ETAPA, sc.DECIDE_SI, sc.DECIDE_NO)
    rng = random.Random(SEMILLA + 2)
    for _ in range(200):
        f, medidos, total = rng.random(), rng.randrange(1, 300), rng.randrange(1, 300)
        assert c.hace_falta_seguir(f, medidos, total) == eo.hace_falta_seguir(f, medidos, total, p), f'semilla {SEMILLA}'


def test_guarda_la_regla_sigue_en_obras_pf_y_la_web_marca_la_parada():
    """118:RF-2 — si cambia la regla de DIgSILENT, esta prueba lo dice antes de que el oráculo juzgue con otra."""
    obras = (RAIZ / 'tools' / 'obras_pf.py').read_text(encoding='utf-8')
    for linea in ('admite = int((1 - p.cumplimiento) * len(sorteos) + 1e-9)',
                  'return (len(sorteos) - fallos) / len(sorteos) if hasta == len(sorteos) else seg.cumplen / seg.medidos',
                  'en_primera = len(sorteos) if not 0 < p.sorteos_etapa < len(sorteos) else p.sorteos_etapa',
                  'not hace_falta_seguir(fraccion, en_primera, n, p)',
                  'fallos = round((1 - fraccion) * en_primera)',
                  "c.scale0 = s0 * float(factores.get(f, 1.0))"):
        assert linea in obras, linea
    web = (RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'services.py').read_text(encoding='utf-8')
    # La web pasa la parada en sus dos órdenes a DIgSILENT, escrita o con su constante (082:RF-128).
    assert web.count("'parada_bayesiana': True") + web.count("'parada_bayesiana': PARADA_BAYESIANA") >= 2
    assert "'parada_bayesiana': True" in web or 'PARADA_BAYESIANA = True' in web


def test_demanda_del_sorteo_como_la_escribe_digsilent():
    """118:RF-2 — cada alimentador del plan con su factor (1 si el sorteo no lo trae) y los de fuera del plan en su
    máxima; ninguna media entre alimentadores."""
    rng = random.Random(SEMILLA + 3)
    for _ in range(50):
        todos = [f'F{i}' for i in range(rng.randrange(1, 12))]
        plan = rng.sample(todos, rng.randrange(1, len(todos) + 1))
        sorteo = {'instante': 't', 'factores': {f: rng.uniform(-0.8, 1.2) for f in todos if rng.random() < 0.9}}
        d = sc.demanda_del_sorteo(sorteo, plan)
        assert set(d) == set(plan)
        for f in plan:
            assert d[f] == sorteo['factores'].get(f, 1.0)
        de = {f'n_{f}': f for f in todos}
        for f in todos:
            esperado = d[f] if f in plan else 1.0
            assert sc.factor_de_nodo(f'n_{f}', de, d) == esperado, f'semilla {SEMILLA}'
        assert sc.factor_de_nodo('sin_alimentador', de, d) == 1.0
    # Sin factores (la máxima, 042:RF-42): todos en 1.
    assert sc.demanda_del_sorteo({'instante': 'máxima', 'factores': {}}, ['A', 'B']) == {'A': 1.0, 'B': 1.0}


# --------------------------------------------------------------------------- el oráculo con dos alimentadores
def _id(nombre: str, clase: str) -> str:
    return f'{clase}:Red:\\Proy\\{nombre}.{clase}'


def _red_de_dos(existente_a1: float = 3.0, nueva_mw: float = 0.1):
    """La SET S (a 1,03 p.u., regulada alta) con dos cabeceras (acopladores) y dos alimentadores: F1 (H1-A1-B1, la carga nueva en B1) y F2 (H2-A2).
    La carga nueva ya está en el nodo de B1, como en el grafo leído."""
    n = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.03}}
    for b in ('H1', 'A1', 'B1', 'H2', 'A2'):
        n[_id(b, 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}
    n[_id('A1', 'ElmTerm')].update(p_mw=existente_a1, q_mvar=0.0)
    n[_id('B1', 'ElmTerm')].update(p_mw=0.05 + nueva_mw, q_mvar=0.0)
    n[_id('A2', 'ElmTerm')].update(p_mw=1.0, q_mvar=0.2)

    def rama(nombre, a, b, clase='ElmLne', r=1.0, x=0.5):
        return {'id': _id(nombre, clase), 'clase': clase, 'desde': _id(a, 'ElmTerm'), 'hasta': _id(b, 'ElmTerm'),
                'r_ohm': r if clase == 'ElmLne' else 0.0, 'x_ohm': x if clase == 'ElmLne' else 0.0,
                'inom_ka': 0.4, 'largo_km': 2.0, 'cerrada': True}
    ramas = [rama('C1', 'S', 'H1', 'ElmCoup'), rama('C2', 'S', 'H2', 'ElmCoup'),
             rama('L1', 'H1', 'A1'), rama('L2', 'A1', 'B1'), rama('L3', 'H2', 'A2')]
    nueva = {'variacion': 'Carga_N', 'nodo': _id('B1', 'ElmTerm'), 'p_mw': nueva_mw, 'q_mvar': 0.0,
             'alimentador': 'F1', 'barra': 'B1'}
    return {'nodos': n, 'ramas': ramas}, nueva


def _oraculo():
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    grafo, nueva = _red_de_dos()
    return oo, oo.Oraculo(grafo, [nueva], barras_alimentador={'F1': ['H1', 'A1', 'B1'], 'F2': ['H2', 'A2']})


def test_cada_nodo_con_su_alimentador_y_la_demanda_comun_es_la_de_siempre():
    """118:RF-2 — cada nodo con el alimentador de su corte; con el mismo factor para todos, ``medir_con_demanda`` da lo
    mismo que ``medir`` con ese factor (la demanda de siempre), y un alimentador fuera del plan sigue en su máxima."""
    oo, ora = _oraculo()
    de = oo.alimentador_de_cada_nodo(ora)
    assert de[_id('A1', 'ElmTerm')] == de[_id('B1', 'ElmTerm')] == 'F1' and de[_id('A2', 'ElmTerm')] == 'F2'
    assert _id('S', 'ElmTerm') not in de
    rng = random.Random(SEMILLA + 4)
    for _ in range(5):
        f = rng.uniform(0.2, 1.0)
        comun = oo.medir_con_demanda(ora, [], 1, {'F1': f, 'F2': f})
        siempre = ora.medir([], 1, f)
        for b, u in siempre.u.items():
            assert comun.u[b] == pytest.approx(u, abs=1e-9), f'semilla {SEMILLA}'
    solo_f1 = oo.medir_con_demanda(ora, [], 1, {'F1': 0.3})
    assert solo_f1.u['A2'] == pytest.approx(ora.medir([], 1, 1.0).u['A2'], abs=1e-9)


def test_la_media_aprueba_lo_que_el_factor_de_cada_alimentador_rechaza():
    """118:RF-2 — NA205 (2026-12-09): con F1 en flujo inverso (factor -1) y F2 a 1, la media de los factores (0) deja la
    carga nueva en límites y el oráculo daba la variante por buena; con el factor de cada alimentador, como DIgSILENT, la
    carga nueva sube de 1,05 p.u. en ese instante y los sorteos no cumplen."""
    oo, ora = _oraculo()
    p = _p(sorteos=20, sorteos_etapa=50)
    rng = random.Random(SEMILLA + 5)
    sorteos = [{'instante': str(i), 'factores': {'F1': 3.0, 'F2': -1.0} if rng.random() < 0.5 else
                {'F1': rng.uniform(0.4, 0.9), 'F2': rng.uniform(0.4, 0.9)}} for i in range(20)]
    # Desde el 12-12 la sobretensión que ya trae la barra sin la carga nueva no es de la obra (042:RF-162), en el
    # oráculo y en DIgSILENT por igual: el instante que separa los dos criterios es el de F1 muy cargado con F2 en
    # flujo inverso, cuya media (1) deja la carga nueva en norma y cuyo factor propio la deja bajo el límite.
    sorteos[0] = {'instante': 'inverso', 'factores': {'F1': 3.0, 'F2': -1.0}}
    medias = [sum(s['factores'].values()) / len(s['factores']) for s in sorteos]
    antes = ora.evaluar([], 1, p, factores=medias, alimentador='F1')
    assert antes['maxima'] and antes['fraccion'] == 1.0                       # lo que veía el oráculo
    inverso = oo.medir_con_demanda(ora, [], 1, {'F1': 3.0, 'F2': -1.0}, 'F1')
    assert inverso.u['B1'] < p.tension_min_pu
    j = oo.sorteos_como_digsilent(ora, [], 1, p, sorteos, ['F1'], 'F1')
    assert not j['cumple'] and 0 in j['fallidos'], f'semilla {SEMILLA}'
    assert j['sorteos_usados'] <= len(sorteos)
    # Sin el instante inverso, los dos criterios coinciden: cumplen todos.
    normales = [s for s in sorteos if s['factores']['F1'] < 2.0]
    sin_inverso = oo.sorteos_como_digsilent(ora, [], 1, p, normales, ['F1', 'F2'], 'F1')
    assert sin_inverso['cumple'] and sin_inverso['fraccion'] == 1.0


def test_082_rf140_los_sorteos_por_lote_son_los_de_uno_en_uno(monkeypatch):
    """082:RF-140 — medir los sorteos en un lote da la misma tensión, la misma carga y el mismo juicio que de uno en uno,
    y la red sin obras se mide una vez por demanda aunque se juzguen varias variantes."""
    oo, ora = _oraculo()
    p = _p(sorteos=40, sorteos_etapa=50)
    rng = random.Random(SEMILLA + 6)
    sorteos = [{'instante': str(i), 'factores': {'F1': rng.uniform(0.3, 2.6), 'F2': rng.uniform(-0.5, 1.2)}}
               for i in range(40)]
    demandas = [s['factores'] for s in sorteos]
    juntas = oo.medir_demandas(ora, [], 1, demandas, 'F1')
    for demanda, m in zip(demandas, juntas, strict=True):
        sola = oo.medir_con_demanda(ora, [], 1, demanda, 'F1')
        assert m.converge == sola.converge and m.u == pytest.approx(sola.u, abs=1e-9), f'semilla {SEMILLA}'
        assert m.carga == pytest.approx(sola.carga, abs=1e-6), f'semilla {SEMILLA}'
    en_lote = oo.sorteos_como_digsilent(ora, [], 1, p, sorteos, ['F1', 'F2'], 'F1')
    monkeypatch.setattr(oo, 'SORTEOS_POR_LOTE', 1)
    assert oo.sorteos_como_digsilent(ora, [], 1, p, sorteos, ['F1', 'F2'], 'F1') == en_lote, f'semilla {SEMILLA}'
    sin_obras = []
    de_siempre = oo.medir_demandas
    monkeypatch.setattr(oo, 'medir_demandas', lambda o, obras, k, ds, *a, **kw: (
        sin_obras.extend(ds) if k == 0 else None) or de_siempre(o, obras, k, ds, *a, **kw))
    oo.sorteos_como_digsilent(ora, [], 1, p, sorteos, ['F1', 'F2'], 'F1')
    assert sin_obras == [], 'lo medido sin obras se reutiliza entre variantes'


def test_118_rf2_guarda_los_sorteos_de_los_dos_lados_con_la_variante_medida():
    """118:RF-2 — la variante medida guarda la fracción, los sorteos usados, la semilla y la secuencia del oráculo, las
    clases de los que fallan y de dónde sale el factor; y de DIgSILENT, la certeza y la tensión máxima. Sin nombres."""
    from convertersmartgrid.aplicacion.escalera_optima import Variante
    from convertersmartgrid.presentacion.web import services

    oo, ora = _oraculo()
    p = _p(sorteos=20, sorteos_etapa=50)
    v = Variante('v1', ('bancos',), [], {'bancos': 1.0})
    a = oo.Alimentador('F1', [v], lambda *_: 1.0)
    factores = [{'F1': 3.0, 'F2': 1.0} if i % 2 else {'F1': 0.6, 'F2': 0.6} for i in range(20)]
    e = oo.elegir_para_k(ora, [a], 1, p, factores, evaluaciones_bayes=0, permutaciones=0, pareto=False)['F1']
    assert e['sorteo'] == {'total': 20, 'semilla': p.semilla, 'secuencia': 'aleatorio', 'factor': 'alimentador'}
    t = e['tabla'][0]
    assert t['maxima'] and t['fraccion'] < p.cumplimiento and t['clases_fallidas']['tension_carga_nueva'] >= 1
    fila = {'elegida': None, 'tabla': [{'nombre': 'v1', 'maxima': True, 'fraccion': 0.5, 'factible': False,
                                        'carga_max_pct': 60.0, 'u_min_mt': 0.93, 'u_max_mt': 1.03, 'u_cargas': {'B1': 0.95},
                                        'certeza': {'probabilidad': 0.01, 'sorteos_usados': 12}}]}
    [f] = services._variantes_medidas('P', 'F1', fila, [v], e, cumplimiento=p.cumplimiento)
    assert f['oraculo']['fraccion'] == round(t['fraccion'], 4) and f['oraculo']['sorteos_usados'] == t['sorteos_medidos']
    assert f['oraculo']['semilla'] == p.semilla and f['oraculo']['secuencia'] == 'aleatorio'
    assert f['oraculo']['factor'] == 'alimentador' and f['oraculo']['clases_fallidas'] == t['clases_fallidas']
    d = f['digsilent']
    assert (d['u_max_mt'], d['u_min_juzgadas'], d['certeza'], d['sorteos_usados']) == (1.03, 0.95, 0.01, 12)
    assert 'B1' not in str(f)
    # La tabla de la escalera lleva la tensión máxima que midió DIgSILENT: sin ella la fila la guardaba siempre vacía.
    assert "'u_max_mt'," in (Path(services.__file__)).read_text(encoding='utf-8')


def test_082_rf142_el_sorteo_se_juzga_como_la_maxima():
    """082:RF-142 — en los sorteos con el factor de cada alimentador, la barra de baja de una carga nueva se juzga con la
    de media de su SED y ``absoluto`` también cuenta, como en la máxima; lo que cumple solo al borde es «dudosa»."""
    from convertersmartgrid.adaptadores import optimizacion_oraculo as oo

    grafo, nueva = _red_de_dos()
    ora = oo.Oraculo(grafo, [nueva], barras_alimentador={'F1': ['H1', 'A1', 'B1'], 'F2': ['H2', 'A2']})
    p = _p(sorteos=20, sorteos_etapa=50)
    factores = [{'F1': 0.8, 'F2': 0.8}] * 20
    assert ora.evaluar([], 1, p, factores, 'F1')['fraccion'] == 1.0
    # La carga en la barra de baja de su SED: sin tensión propia en el oráculo, que mide media.
    ora.barras_de = lambda k, alimentador=None: ['BT_de_B1']
    ora._media_de_baja = lambda: {'BT_de_B1': 'B1'}
    e = ora.evaluar([], 1, p, factores, 'F1')
    assert e['maxima'] and e['fraccion'] == 1.0 and e['sorteos_fallidos'] == []
    # 098:RF-60: lo que ya está bajo el límite y sigue así rechaza solo con ``absoluto``, sorteo a sorteo.
    del ora.barras_de
    bajo = [{'F1': 3.0, 'F2': 1.0}] * 20
    sorteos = [{'factores': f} for f in bajo]
    sin_cargas = oo.sorteos_como_digsilent(ora, [], 0, p, sorteos, ['F1', 'F2'], 'F1')
    con_absoluto = oo.sorteos_como_digsilent(ora, [], 0, p, sorteos, ['F1', 'F2'], 'F1', absoluto=True)
    assert sin_cargas['cumple'] and not con_absoluto['cumple'] and con_absoluto['motivos'][0]
    assert 0 <= con_absoluto['seguros'] <= sin_cargas['seguros'] <= 20

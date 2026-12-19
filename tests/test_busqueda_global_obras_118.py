"""Spec 118: búsqueda global de obras en bloque (118:RF-10 a RF-14).

Redes de juguete sorteadas, sin nombres reales (118:RF-23): la tensión de cada barra es la base más la suma de los
efectos de las obras elegidas, así que el óptimo se conoce por fuerza bruta y por el programa entero de HiGHS.
"""

from __future__ import annotations

import itertools
import random

import numpy as np
import pytest

from convertersmartgrid.aplicacion import busqueda_global_obras as bg

TMIN = 0.95


# --------------------------------------------------------------------------- instancias de juguete
def _red(seed: int, n_alim: int = 3, con_lineas: bool = False, compartida: bool = False):
    """Cada alimentador con bancos (1 a 3 módulos) y una transferencia (una en maniobra y otra no); con
    ``con_lineas``, sección y terna que comparten tramo; con ``compartida``, una barra de la SET que solo sube si
    todos ponen algo."""
    r = random.Random(seed)
    familias, base = [], {}
    for a in range(n_alim):
        alim = f'A{a}'
        barra = f'b{a}'
        base[barra] = TMIN - r.uniform(0.01, 0.04)
        modulo = r.uniform(0.008, 0.014)
        costo_mod = r.uniform(5.0, 9.0)
        bancos = tuple(bg.Candidata(f'{k} mod', costo_mod * k * (1 - 0.05 * (k - 1)), ({'clase': 'condensador'},),
                                    datos={'efecto': {barra: modulo * k, 'set': 0.004 * k}})
                       for k in (1, 2, 3))
        transf = (bg.Candidata('tr maniobra', r.uniform(10.0, 25.0), ({'clase': 'transferencia'},), en_maniobra=True,
                               datos={'efecto': {barra: r.uniform(0.02, 0.05), 'set': 0.002}}),
                  bg.Candidata('tr fuera', 1.0, ({'clase': 'transferencia'},), en_maniobra=False,
                               datos={'efecto': {barra: 0.2, 'set': 0.2}}))
        familias += [bg.Familia(alim, 'bancos', bancos), bg.Familia(alim, 'transferencia', transf)]
        if con_lineas:
            t = (f't{a}a', f't{a}b')
            familias += [bg.Familia(alim, 'seccion', (bg.Candidata('s1', 12.0, tramos=t[:1],
                                                                   datos={'efecto': {barra: 0.015}}),
                                                      bg.Candidata('s2', 18.0, tramos=t,
                                                                   datos={'efecto': {barra: 0.025}}))),
                         bg.Familia(alim, 'terna', (bg.Candidata('d1', 14.0, tramos=t[1:],
                                                                 datos={'efecto': {barra: 0.02}}),
                                                    bg.Candidata('d2', 22.0, tramos=t,
                                                                 datos={'efecto': {barra: 0.03}})))]
    if compartida:
        base['set'] = TMIN - 0.004 * 2 * n_alim + 0.001      # hace falta casi dos módulos por alimentador
    return familias, base


def _evaluador(base, registro=None, margen_horizonte=0.01):
    def evaluar_lote(sels):
        if registro is not None:
            registro.append(list(sels))
        out = []
        for s in sels:
            v = dict(base)
            for _, _, c in s.elegidas:
                for b, dv in c.datos.get('efecto', {}).items():
                    if b in v:
                        v[b] += dv
            vmin = min(v.values())
            out.append({'cumple': vmin >= TMIN - 1e-12, 'v_min': vmin,
                        'perdidas_kw': 100.0 - 50.0 * sum(v.values()) / len(v),
                        'definitiva': vmin >= TMIN + margen_horizonte,
                        'motivos': [] if vmin >= TMIN else [f'tensión {vmin:.3f}']})
        return out
    return evaluar_lote


def _fuerza_bruta(familias, base):
    ev = _evaluador(base)
    mejor = None
    for g in itertools.product(*[range(len(f.candidatas) + 1) for f in familias]):
        if list(g) != bg.reparar(familias, g):
            continue
        s = bg.decodificar(familias, g)
        if ev([s])[0]['cumple'] and (mejor is None or s.costo_anual < mejor):
            mejor = s.costo_anual
    return mejor


# --------------------------------------------------------------------------- pruebas
@pytest.mark.parametrize('seed', [0, 4, 7, 23])        # 0 y 4: sin el refinado local, el genético quedaba a +8,8 y +9,5 %
def test_halla_el_optimo_o_queda_dentro_de_la_cota_highs(seed):
    """118:RF-10, RF-14 — con tres alimentadores (bancos y transferencias, lineales) la elegida del genético es la
    óptima de la fuerza bruta o queda a no más del 5 % de la cota de HiGHS, que coincide con la fuerza bruta."""
    familias, base = _red(seed)
    res = bg.buscar(familias, _evaluador(base), tension_min=TMIN, poblacion=30, generaciones=25, semilla=seed)
    assert res.mas_barata is not None, f'semilla {seed}: ninguna cumple'
    cota = bg.cota_highs(bg.opciones_lineales(familias), base, TMIN, costo_elegida=res.mas_barata.costo_anual)
    optimo = _fuerza_bruta(familias, base)
    assert cota['cota'] == pytest.approx(optimo, rel=1e-9), f'semilla {seed}'
    assert cota['a_mas_de_la_tolerancia'] is False, f'semilla {seed}: brecha {cota["brecha"]:.3%}'
    assert res.mas_barata.costo_anual <= optimo * 1.05 + 1e-9


@pytest.mark.parametrize('seed', [2, 11, 31])
def test_la_reparacion_cumple_las_reglas_de_las_obras(seed):
    """118:RF-11 — ningún individuo reparado lleva sección y terna en el mismo tramo, ni una transferencia fuera de un
    punto de maniobra, ni cambia una obra fija; y lo que llega al evaluador ya va reparado."""
    familias, base = _red(seed, con_lineas=True)
    r = random.Random(seed)
    # Fijas: la terna d2 (todos sus tramos) en el primer alimentador y «sin bancos» en el último.
    fijas = {('A0', 'terna'): 2, ('A2', 'bancos'): 0}
    familias = [bg.Familia(f.alimentador, f.familia, f.candidatas, fijas.get((f.alimentador, f.familia)))
                for f in familias]

    def respeta(g):
        sel = bg.decodificar(familias, g)
        for f, i in zip(familias, g):
            if f.fija is not None:
                assert i == f.fija
        for a, fam, c in sel.elegidas:
            if fam == bg.FAMILIA_TRANSFERENCIA:
                assert c.en_maniobra is True
        tramos = {}
        for a, fam, c in sel.elegidas:
            for t in c.tramos:
                tramos.setdefault(t, set()).add(fam)
        assert not any({'seccion', 'terna'} <= fams for fams in tramos.values())

    xu = [len(f.candidatas) for f in familias]
    for _ in range(300):
        respeta(bg.reparar(familias, [r.randint(0, u) for u in xu]))

    registro = []
    bg.buscar(familias, _evaluador(base, registro), tension_min=TMIN, poblacion=20, generaciones=10, semilla=seed)
    for lote in registro:
        for s in lote:
            respeta(s.genes)


def test_evalua_una_vez_por_generacion_y_sin_repetir():
    """118:RF-12 — ``evaluar_lote`` recibe la generación entera: una llamada por generación como mucho, sin pedir dos
    veces la misma selección, y el resultado cuenta las evaluaciones y las llamadas."""
    familias, base = _red(5)
    for refinar in (0, 3):
        registro = []
        res = bg.buscar(familias, _evaluador(base, registro), tension_min=TMIN, poblacion=24, generaciones=12,
                        semilla=5, refinar=refinar)
        assert res.llamadas == len(registro)
        assert 2 <= res.llamadas <= res.generaciones + refinar         # y cada ronda de refinado, un lote más
        assert len(registro[0]) == 24                                   # la población inicial, de una vez
        genes = [s.genes for lote in registro for s in lote]
        assert len(genes) == len(set(genes)) == res.evaluaciones


def test_misma_semilla_mismo_resultado():
    """118:RF-10 — determinismo: la misma semilla da las mismas alternativas, el mismo frente y las mismas
    evaluaciones."""
    familias, base = _red(13, con_lineas=True)

    def corrida(s):
        r = bg.buscar(familias, _evaluador(base), tension_min=TMIN, poblacion=20, generaciones=10, semilla=s)
        return r.tabla(), [a.seleccion.genes for a in r.frente], r.evaluaciones, r.llamadas

    assert corrida(4) == corrida(4)


@pytest.mark.parametrize('seed', [3, 32])               # 32: sin el refinado local quedaba a +8,5 %
def test_tres_alimentadores_se_eligen_a_la_vez(seed):
    """118:RF-10 — con una barra de la SET compartida que ningún alimentador arregla solo, la búsqueda elige en una
    sola corrida obras de los tres alimentadores, y la más barata es la óptima del sistema entero."""
    familias, base = _red(seed, compartida=True)
    res = bg.buscar(familias, _evaluador(base), tension_min=TMIN, poblacion=30, generaciones=30, semilla=seed)
    assert res.mas_barata is not None
    assert set(res.mas_barata.seleccion.por_alimentador()) == {'A0', 'A1', 'A2'}
    optimo = _fuerza_bruta(familias, base)
    assert res.mas_barata.costo_anual <= optimo * 1.05 + 1e-9, f'semilla {seed}'


def test_resultado_con_la_forma_de_la_escalera():
    """118:RF-13 — alternativas que cumplen ordenadas por costo, la más barata primero y marcada como elegida, la
    definitiva (la más barata que cumple al horizonte) en la tabla, y el frente de Pareto sin dominadas."""
    familias, base = _red(8, con_lineas=True)
    res = bg.buscar(familias, _evaluador(base, margen_horizonte=0.02), tension_min=TMIN, poblacion=30,
                    generaciones=15, semilla=8, alternativas=3)
    alts = res.alternativas
    assert alts and all(a.cumple for a in alts)
    costos = [a.costo_anual for a in alts[:3]]
    assert costos == sorted(costos)
    assert alts[0] is res.mas_barata
    assert res.definitiva is not None and res.definitiva.definitiva and res.definitiva in alts
    assert res.definitiva.costo_anual >= res.mas_barata.costo_anual
    tabla = res.tabla()
    assert tabla[0]['elegida'] and tabla[0]['plazo'] in ('corto plazo', 'corto y largo plazo')
    assert any(t['plazo'] in ('largo plazo', 'corto y largo plazo') for t in tabla)
    for a in res.frente:
        for b in res.frente:
            assert not (b.costo_anual < a.costo_anual and b.perdidas_kw < a.perdidas_kw)
    assert res.evaluaciones > 0 and res.mas_cercana is None


def test_sin_ninguna_que_cumpla_da_la_mas_cercana():
    """118:RF-13 — si ninguna cumple (o no converge), no hay elegida: se da la de menor violación, sin aplicarla."""
    familias, base = _red(9, n_alim=2)
    base = {b: v - 0.3 for b, v in base.items()}

    def evaluar_lote(sels):
        out = _evaluador(base)(sels)
        # Las que no llevan obras «no convergen»: sin tensión ni pérdidas.
        return [{'cumple': False, 'v_min': None} if not s.elegidas else m for s, m in zip(sels, out)]

    res = bg.buscar(familias, evaluar_lote, tension_min=TMIN, poblacion=16, generaciones=6, semilla=9)
    assert res.mas_barata is None and res.definitiva is None and not res.alternativas
    assert res.mas_cercana is not None and res.mas_cercana.seleccion.elegidas
    assert res.mas_cercana.violacion < 1.0


def test_tension_como_objetivo():
    """118:RF-10 — la violación de tensión también puede ir como tercer objetivo en vez de restricción."""
    familias, base = _red(21)
    res = bg.buscar(familias, _evaluador(base), tension_min=TMIN, tension_como_objetivo=True, poblacion=24,
                    generaciones=15, semilla=21)
    assert res.mas_barata is not None
    assert res.mas_barata.costo_anual <= _fuerza_bruta(familias, base) * 1.05 + 1e-9


def test_semilla_de_la_escalera_entra_en_la_poblacion():
    """118:RF-13 — la elegida de la escalera (sembrada con ``codificar``) se evalúa y, si es la óptima, sale elegida."""
    familias, base = _red(17)
    registro = []
    optima = None
    for g in itertools.product(*[range(len(f.candidatas) + 1) for f in familias]):
        if list(g) != bg.reparar(familias, g):
            continue
        s = bg.decodificar(familias, g)
        if _evaluador(base)([s])[0]['cumple'] and (optima is None or s.costo_anual < optima.costo_anual):
            optima = s
    sembrada = bg.codificar(familias, {(f.alimentador, f.familia): i
                                       for f, i in zip(familias, optima.genes) if i})
    assert tuple(sembrada) == optima.genes
    res = bg.buscar(familias, _evaluador(base, registro), tension_min=TMIN, poblacion=12, generaciones=2, semilla=0,
                    iniciales=[sembrada])
    assert optima.genes in [s.genes for s in registro[0]]
    assert res.mas_barata.costo_anual == pytest.approx(optima.costo_anual)


def test_cota_highs_dice_la_brecha_y_lo_infactible():
    """118:RF-14 — la cota de HiGHS con módulos enteros, grupos excluyentes y obras fijas; marca una elegida a más del
    5 % y dice cuando no hay solución."""
    base = {'x': 0.93, 'y': 0.94}
    ops = [bg.OpcionLineal('b1', 10.0, {'x': 0.01, 'y': 0.005}, grupo='g', maximo=3),
           bg.OpcionLineal('b2', 25.0, {'x': 0.03, 'y': 0.03}, grupo='g'),
           bg.OpcionLineal('tr', 8.0, {'y': 0.02})]
    c = bg.cota_highs(ops, base, TMIN, costo_elegida=25.0)
    # b1×2 da x=0.95, y=0.95 → 20; b2 → 25; b1 y b2 se excluyen.
    assert c['cota'] == pytest.approx(20.0) and c['elegidas'] == {'b1': 2}
    assert c['a_mas_de_la_tolerancia'] is True and c['brecha'] == pytest.approx(0.25)
    assert bg.cota_highs(ops, base, TMIN, costo_elegida=20.5)['a_mas_de_la_tolerancia'] is False
    fija = [*ops[:2], bg.OpcionLineal('tr', 8.0, {'y': 0.02}, minimo=1)]
    assert bg.cota_highs(fija, base, TMIN)['cota'] == pytest.approx(28.0)
    sin = bg.cota_highs(ops, {**base, 'z': 0.5}, TMIN)
    assert sin['cota'] is None and sin['estado'] == 'infactible'
    imposible = bg.cota_highs([bg.OpcionLineal('b', 1.0, {'x': 0.001})], {'x': 0.5}, TMIN)
    assert imposible['cota'] is None


def test_obra_fija_fuera_de_rango_se_rechaza():
    """118:RF-11 — una obra fija que no está entre las candidatas es un error de quien llama, no se ignora."""
    with pytest.raises(ValueError):
        bg.Familia('A0', 'bancos', (bg.Candidata('1 mod', 1.0),), fija=2)
    with pytest.raises(ValueError):
        bg.buscar([], lambda s: [])
    assert np.array(bg.reparar([bg.Familia('A0', 'bancos', (bg.Candidata('1 mod', 1.0),), fija=1)], [0])).tolist() == [1]


def test_118_rf15_sombra_en_services_diagnostica_los_dos_casos_y_busca_con_la_base(monkeypatch):
    """118:RF-15, RF-43, 118:RF-48 — la búsqueda en sombra de «Con proyecto»: diagnostica cada alimentador con el oráculo sin y
    con las cargas nuevas, arma los genes con las variantes de la escalera y elige con el genético sin tocar la elegida
    del oráculo; si algo falla, lo dice y devuelve None."""
    from types import SimpleNamespace

    from convertersmartgrid.adaptadores.optimizacion_oraculo import Medida
    from convertersmartgrid.presentacion.web import services

    banco = {'clase': 'condensador', 'barra': 'B2', 'q_kvar': 300.0}
    seccion = {'clase': 'seccion', 'tramos': ['T1'], 'tipo': {'nombre': 'AA120'}}
    terna = {'clase': 'terna', 'tramos': ['T1'], 'tipo': {'nombre': 'AA070'}}

    class Oraculo:
        nuevas = [{'nodo': 'B2'}]
        barras_alimentador = {'A1': ['B1', 'B2']}

        def medir(self, obras, k, factor=1.0, alimentador=None):
            u = {'B1': 0.99, 'B2': 0.97 if k == 0 else 0.92}            # la carga nueva provoca la caída
            return Medida(True, u, {'T1': 60.0}, 10.0, min(u.values()))

        def barras_de(self, k, alimentador=None):
            return ['B2']

        def evaluar_lote(self, variantes, k, p, factores=(), alimentador=None, valle=None):
            out = []
            for obras in variantes:
                clases = {o['clase'] for o in obras}
                ok = bool(clases & {'seccion', 'terna'})
                out.append({'maxima': ok, 'fraccion': 1.0 if ok else 0.0, 'perdidas_kw': 5.0, 'v_min': 0.96 if ok else 0.92})
            return out

    variantes = [SimpleNamespace(nombre=n, obras=o, solo_evidencia=False)
                 for n, o in (('1 banco', [banco]), ('sección', [seccion]), ('terna', [terna]))]
    costos = {'1 banco': 5.0, 'sección': 20.0, 'terna': 30.0}
    alim = SimpleNamespace(nombre='A1', variantes=variantes, costo=lambda v, perd: costos[v.nombre])
    p = SimpleNamespace(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0, semilla=1,
                        cumplimiento=0.9)
    lineas = []
    ctx = SimpleNamespace(log=lineas.append)
    prep = {'ora': Oraculo(), 'p': p, 'alims': [alim], 'factores': (), 'valle': None}
    r = services._busqueda_global_en_sombra(ctx, prep, {'A1': {'elegida': 'terna', 'orden': [variantes[2]]}})
    assert r is not None and r['tabla'][0]['nombre'] == 'A1: sección' and r['tabla'][0]['elegida']
    assert 'seccion' in r['familias']['A1'] and 'oráculo eligió' in lineas[-1] and "'A1': 'terna'" in lineas[-1]
    assert services._busqueda_global_en_sombra(ctx, {}, {}) is None and 'no se pudo' in lineas[-1]
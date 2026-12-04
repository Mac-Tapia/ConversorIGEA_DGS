"""039:RF-52 y RF-53: el cliente que es su alimentador lleva lo que mide su cabecera, y un imposible no deja sin calibrar
a los que cuadran P y Q en la recalibración.

Ica, 2026-12-04: SM119 es casi solo su cliente (99,9 % de la energía) y en el registro de su máxima la cabecera medía
704 kW y el cliente 78 kW; con la fija a escala 1 no podía cuadrar, y los otros 29 quedaron sin calibrar aunque
cuadraban (IC103 +0,4 %), porque su Q no se marcaba cuadrada al parar por el imposible. Red sintética; ningún dato de
una empresa.
"""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.dominio import ajuste_cabecera as ac
from convertersmartgrid.dominio.ajuste_cabecera import (CAUSA_DEDICADO, Fija, MedidaConjunta, Objetivo, Reparto,
                                                       cuadrar_conjunto, fija_dedicada_desde_cabecera)


def _fija(p, q, cliente='C1'):
    return Fija('SE1', kw=p, kvar=q, clientes=[cliente],
                derivaciones=[{'cliente': cliente, 'p_kw': p, 'q_kvar': q, 'metodo': 'registro'}])


def test_039_rf52_el_dedicado_cuyo_registro_no_explica_su_cabecera_toma_la_cabecera():
    """039:RF-52 — 78 kW del cliente frente a 704 kW de su cabecera, con el 99,9 % de la energía: su fija pasa a 703 kW
    con su mismo factor de potencia, y se dice; el que sí la explica no cambia."""
    objetivo = Objetivo(704.0, 231.75, 'SM119')
    diag = {'cliente': 'C1', 'causa': CAUSA_DEDICADO, 'fraccion_energia': 0.999}
    salen, avisos = fija_dedicada_desde_cabecera({'SE1': _fija(78.4, 20.0)}, [diag, None], objetivo)
    f = salen['SE1']
    assert f.kw == pytest.approx(0.999 * 704.0) and f.kvar == pytest.approx(20.0 * 0.999 * 704.0 / 78.4)
    d = f.derivaciones[0]
    assert d['metodo'] == 'cabecera_dedicada' and d['p_registro_kw'] == pytest.approx(78.4)
    assert len(avisos) == 1 and 'C1' in avisos[0] and 'su medidor' in avisos[0] and avisos[0] in f.avisos
    # Con su registro ya cerca de la cabecera, su medida manda (RF-35).
    igual, nada = fija_dedicada_desde_cabecera({'SE1': _fija(690.0, 200.0)}, [diag], objetivo)
    assert igual['SE1'].kw == 690.0 and not nada
    # Sin diagnóstico de dedicado, ninguna fija se toca.
    otra, nada = fija_dedicada_desde_cabecera({'SE1': _fija(78.4, 20.0)}, [{'causa': 'HIPOTESIS', 'cliente': 'C1'}],
                                              objetivo)
    assert otra['SE1'].kw == 78.4 and not nada


def test_039_rf52_el_plan_lo_aplica_a_las_fijas_del_alimentador():
    """039:RF-52 — el plan del ajuste pasa sus fijas por la regla, con el diagnóstico de cada cliente."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.ajuste_plan)
    i = fuente.index('fixed = fijas_de(clientes, objetivo, fp_min_fijas)')
    assert 'fija_dedicada_desde_cabecera(' in fuente[i:i + 600]


PERDIDAS = 0.05


def test_039_rf53_parar_por_un_imposible_deja_la_q_cuadrada_de_los_demas():
    """039:RF-53 — en la recalibración (P y Q), los que cumplen las dos en el flujo común quedan con su Q cuadrada aunque
    el cuadre pare por un imposible; el imposible no."""
    rng = random.Random(7)
    repartos, objetivos, antes = {}, {}, {}
    for n in range(1, 4):
        k = f'A{n}'
        base = {f'{k}-S{i}': rng.uniform(50, 400) for i in range(1, 6)}
        fijas = {f'{k}-F1': rng.uniform(20, 200)}
        if k == 'A2':
            fijas[f'{k}-X'] = 1800.0
            medida = sum(fijas.values()) * (1 + PERDIDAS) / 1.2
        else:
            medida = (sum(fijas.values()) + 0.5 * sum(base.values())) * (1 + PERDIDAS)
        seds = {**{s: 'fija' for s in fijas}, **{s: 'kva' for s in base}}
        a0 = 0.4
        repartos[k] = Reparto(fijas={s: (p, 0.3 * p) for s, p in fijas.items()},
                              base={s: (p, 0.3 * p) for s, p in base.items()}, origen=seds,
                              kva={s: 100.0 for s in seds}, a=a0 * (1e-4 if k == 'A2' else 1), b=a0, solo_kw=True)
        objetivos[k] = Objetivo(medida, 0.3 * medida, k)
        antes[k] = a0

    def flujo(reps):
        carga = {k: r.totales()[0] for k, r in reps.items()}
        # La Q de cada uno ya es la medida: lo que se prueba es la marca al parar, no el paso de Q.
        return MedidaConjunta(True, kw={k: c * (1 + PERDIDAS) for k, c in carga.items()},
                              kvar={k: objetivos[k].kvar for k in reps}, carga_kw=carga)

    res = cuadrar_conjunto(repartos, objetivos, flujo, tolerancia=0.01, factores_iniciales=antes, con_q=list(repartos))
    assert not res.cuadrado and set(res.imposibles) == {'A2'}
    assert res.q_estado.get('A1') == ac.Q_CUADRADA and res.q_estado.get('A3') == ac.Q_CUADRADA, res.q_estado
    assert 'A2' not in res.q_estado or res.q_estado['A2'] != ac.Q_CUADRADA

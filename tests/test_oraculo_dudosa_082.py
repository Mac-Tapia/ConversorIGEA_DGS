"""Spec 082: el oráculo no da por segura una variante que solo cumple dentro de su propio error frente a DIgSILENT, y
juzga la carga del regulador (RF-133 a RF-136), en redes sintéticas cuya respuesta se conoce (sin DIgSILENT)."""
from __future__ import annotations

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.dominio import concordancia_oraculo as co
from convertersmartgrid.dominio import modelo_obras as mo

PREFIJO = 'Red:\\Proy\\'


def _id(nombre: str, clase: str) -> str:
    return f'{clase}:{PREFIJO}{nombre}.{clase}'


def _grafo(*, r=2.0, x=1.5):
    """Fuente S a 10 kV, la troncal S–A–B y la carga nueva de 1 MW en B, ya activa en el nodo."""
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.2, 'q_mvar': 0.05, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': 1.3, 'q_mvar': 0.3, 'fuente': False}}
    ramas = [{'id': _id('T1', 'ElmLne'), 'desde': _id('S', 'ElmTerm'), 'hasta': _id('A', 'ElmTerm'),
              'r_ohm': r, 'x_ohm': x, 'inom_ka': 0.2, 'largo_km': 2.0, 'cerrada': True},
             {'id': _id('T2', 'ElmLne'), 'desde': _id('A', 'ElmTerm'), 'hasta': _id('B', 'ElmTerm'),
              'r_ohm': r, 'x_ohm': x, 'inom_ka': 0.2, 'largo_km': 2.0, 'cerrada': True}]
    return {'nodos': nodos, 'ramas': ramas}


NUEVA = {'variacion': 'Carga_X', 'nodo': _id('B', 'ElmTerm'), 'p_mw': 1.0, 'q_mvar': 0.2}
TERNA = [{'clase': 'terna', 'tramos': ['T1', 'T2']}]


def _p(**kw) -> eo.Parametros:
    base = dict(cumplimiento=0.95, sorteos=4, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                max_variantes=40, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                cargabilidad_max_pct=100.0)
    base.update(kw)
    return eo.Parametros(**base)


def test_082_rf133_lo_que_cumple_dentro_del_error_del_oraculo_es_dudosa():
    """082:RF-133, RF-134 — la carga nueva 0,002 p.u. sobre el límite cumple, pero no en el peor caso del error del
    oráculo (0,005 p.u.): es «dudosa» y sigue cumpliendo, para que DIgSILENT la confirme. Con holgura, no es dudosa."""
    ora = oo.Oraculo(_grafo(), [NUEVA])
    u = ora.medir(TERNA, 1).u['B']
    al_borde = ora.evaluar(TERNA, 1, _p(tension_min_pu=u - 0.002))
    assert al_borde['maxima'] and al_borde['dudosa']
    holgada = ora.evaluar(TERNA, 1, _p(tension_min_pu=u - 0.02))
    assert holgada['maxima'] and not holgada['dudosa']
    # El margen es del perfil (``escalera.margen_oraculo_pu``): sin él, la misma variante es segura.
    assert not ora.evaluar(TERNA, 1, _p(tension_min_pu=u - 0.002, margen_oraculo_pu=0.0))['dudosa']
    # Lo que no cumple no es dudoso: ya lo rechaza el oráculo.
    fuera = ora.evaluar(TERNA, 1, _p(tension_min_pu=u + 0.002))
    assert not fuera['maxima'] and not fuera['dudosa']


def test_082_rf133_la_carga_al_borde_del_limite_es_dudosa():
    """082:RF-133 — un tramo al 99 % de su límite cumple, pero no con el error de carga del oráculo (2 %)."""
    ora = oo.Oraculo(_grafo(), [NUEVA])
    carga = max(ora.medir([], 1).carga.values())
    p = _p(tension_min_pu=0.5, cargabilidad_max_pct=carga + 1.0)
    e = ora.evaluar([], 1, p)
    assert e['maxima'] and e['dudosa'] and e['carga_max'] == pytest.approx(carga)
    assert not ora.evaluar([], 1, _p(tension_min_pu=0.5, cargabilidad_max_pct=carga + 5.0))['dudosa']


def test_082_rf133_el_margen_sale_del_perfil():
    """082:RF-133 — ``escalera.margen_oraculo_pu`` y ``escalera.margen_oraculo_carga_pct`` del perfil; sin ellos, los
    medidos contra DIgSILENT el 2026-12-15."""
    p = _p()
    assert (p.margen_oraculo_pu, p.margen_oraculo_carga_pct) == (eo.MARGEN_ORACULO_PU, eo.MARGEN_ORACULO_CARGA_PCT)
    peores = oo.peores_casos({'converge': True, 'u': {'B': 0.96}, 'carga': {'T1': 90.0}}, p)
    assert [x['u']['B'] for x in peores] == pytest.approx([0.955, 0.965])
    assert all(x['carga']['T1'] == pytest.approx(92.0) for x in peores)


def test_082_rf136_el_regulador_se_juzga_con_su_carga():
    """082:RF-136 — la carga del regulador es la corriente de su tramo frente a la nominal de su unidad (el nombre del
    tipo de catálogo la dice): con una unidad de 5 A en un tramo de decenas de amperios, el oráculo la rechaza como
    DIgSILENT (AL209, 2026-12-10); con una de 400 A, cumple."""
    ora = oo.Oraculo(_grafo(), [NUEVA])
    linea = ora.medir([], 1).carga['T2']
    amperios_tramo = linea / 100.0 * 200.0
    chica = {'clase': 'regulador', 'tramo': 'T2', 'consigna_pu': 1.0, 'rango_pct': 10.0,
             'tipo': {'nombre': 'VR32_10kV_5A', 'clase': 'TypVoltreg'}}
    m = ora.medir([chica], 1)
    assert m.carga['regulador en T2'] == pytest.approx(100.0 * amperios_tramo / 5.0, rel=1e-6)
    e = ora.evaluar([chica], 1, _p(tension_min_pu=0.5))
    assert not e['maxima'] and any('regulador en T2' in x for x in e['motivos'])
    grande = {**chica, 'tipo': {'nombre': 'VR32_10kV_400A', 'clase': 'TypVoltreg'}}
    assert ora.medir([grande], 1).carga['regulador en T2'] == pytest.approx(100.0 * amperios_tramo / 400.0, rel=1e-6)
    assert oo.amperios_de_regulador({'corriente_a': 219}) == 219.0
    assert oo.amperios_de_regulador({'tipo': 'sin corriente'}) is None


def test_082_rf135_la_fila_medida_guarda_la_duda_y_la_concordancia_la_cuenta_aparte():
    """082:RF-135 — la fila medida lleva si el oráculo la dio por dudosa y su carga máxima, sin cambiar los rasgos del
    modelo de obras; la concordancia cuenta las dudosas aparte, sin aciertos ni fallos."""
    rasgos = {k: 0.0 for k in mo.RASGOS}

    def medida(oraculo_cumple: bool, digsilent: bool, dudosa: bool):
        f = mo.fila_medida('S', 'S/F1', {**rasgos, 'oraculo_cumple': float(oraculo_cumple)}, digsilent,
                           oraculo={'dudosa': dudosa, 'carga_max_pct': 99.04})
        assert list(f['rasgos']) == list(mo.RASGOS)
        return f

    filas = [medida(True, True, False), medida(True, False, True), medida(False, False, False)]
    assert filas[1]['oraculo'] == {'dudosa': True, 'carga_max_pct': 99.0}
    r = co.concordancia([x for f in filas if (x := co.fila(f)) is not None])
    assert (r['n'], r['aciertos'], r['falsos_factibles'], r['dudosas']) == (2, 2, 0, 1)
    assert r['tasa_dudosas'] == pytest.approx(1 / 3)
    assert 'oraculo' not in mo.fila_medida('S', 'S/F1', rasgos, True)

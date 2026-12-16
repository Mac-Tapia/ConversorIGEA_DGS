"""Spec 118: el oráculo mide la troncal nueva y halla su refuerzo antes de que DIgSILENT construya nada.

Redes sintéticas cuya respuesta se conoce (sin DIgSILENT): una fuente S a 10 kV y la troncal S–A–B, con la carga en B.
Chincha (2026-12-15): la troncal de TM105 se construía y medía en DIgSILENT forma por forma; el oráculo, que no leía el
largo de las ramas reales ni el refuerzo que necesitaba, no daba ninguna por buena.
"""
from __future__ import annotations

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.aplicacion.escalera_optima import Parametros
from convertersmartgrid.presentacion.web.services import obras_de_troncal

PREFIJO = 'Red:\\Proy\\'


def _id(nombre: str, clase: str) -> str:
    return f'{clase}:{PREFIJO}{nombre}.{clase}'


def _grafo(*, inom_ka=0.05, carga_mw=1.3, r=0.3, x=0.2):
    """S–A–B con tramos delgados (``inom_ka``) y ``carga_mw`` en B (la nueva incluida, como la lee «Con proyecto»): con
    ella la corriente pasa de la nominal; la tensión no."""
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.05, 'q_mvar': 0.01, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': carga_mw, 'q_mvar': carga_mw * 0.2, 'fuente': False}}
    ramas = [{'id': _id(n, 'ElmLne'), 'desde': _id(a, 'ElmTerm'), 'hasta': _id(b, 'ElmTerm'), 'r_ohm': r, 'x_ohm': x,
              'inom_ka': inom_ka, 'km': 1.0, 'cerrada': True}
             for n, a, b in (('T1', 'S', 'A'), ('T2', 'A', 'B'))]
    return {'nodos': nodos, 'ramas': ramas}


def _p() -> Parametros:
    return Parametros(cumplimiento=0.95, sorteos=4, semilla=7, tolerancia_pu=0.001, tolerancia_carga_pct=1.0,
                      max_variantes=40, tasa=0.12, vida=20, tension_min_pu=0.95, tension_max_pu=1.05,
                      cargabilidad_max_pct=100.0)


GRUESO = {'nombre': 'AA240', 'rline': 0.14, 'xline': 0.33, 'sline': 0.55}
#: La carga nueva de B: sin ella los tramos van bajo su nominal y el juicio solo reclama lo que ella saca de límites.
NUEVA = {'variacion': 'Carga_X', 'nodo': _id('B', 'ElmTerm'), 'p_mw': 1.1, 'q_mvar': 0.22}


def test_118_rf31_el_largo_de_la_rama_tambien_en_km():
    """118:RF-31 — la lectura de DIgSILENT escribe ``km``; el largo de las líneas nuevas, ``largo_km``."""
    assert oo.largo_de_rama({'km': 2.5}) == 2.5
    assert oo.largo_de_rama({'largo_km': 1.0, 'km': 2.5}) == 1.0
    assert oo.largo_de_rama({'km': 0}) is None and oo.largo_de_rama({}) is None


def test_118_rf31_la_seccion_se_mide_en_las_ramas_reales():
    """118:RF-31 — con el largo en ``km``, la sección cambia la tensión: antes quedaba «no modelable»."""
    ora = oo.Oraculo(_grafo(), [], tipos={'AA240': GRUESO})
    obras = [{'clase': 'seccion', 'tramos': ['T1', 'T2'], 'tipo': {'nombre': 'AA240'}}]
    assert not ora.no_modelado(obras)
    assert ora.medir(obras, 0).u['B'] > ora.medir([], 0).u['B']


def test_118_rf30_la_troncal_nueva_como_obra_del_oraculo():
    """118:RF-30 — cada rama planeada pasa a una línea nueva desde la celda que abre su entrada; sin largo, nada."""
    ramas = [{'cabecera': 'S', 'nodo': 'B', 'entrada': 'T2', 'largo_km': 3.0}]
    assert obras_de_troncal(ramas, 'AA240') == [{'clase': 'linea_nueva', 'desde': 'S', 'hasta': 'B',
                                                 'tipo': {'nombre': 'AA240'}, 'largo_km': 3.0, 'abrir': ['T2']}]
    assert obras_de_troncal([{**ramas[0], 'largo_km': None}], 'AA240') is None
    ora = oo.Oraculo(_grafo(), [], tipos={'AA240': GRUESO})
    m = ora.medir(obras_de_troncal(ramas, 'AA240'), 0)
    assert m.converge and m.carga.get('T2', 0.0) == pytest.approx(0.0, abs=1e-6)   # la entrada abierta no lleva nada


def test_118_rf32_el_refuerzo_que_falta_lo_halla_el_oraculo():
    """118:RF-32 — los tramos que pasan de su carga se refuerzan con el conductor de la troncal, en una sola obra, y
    el juicio con ese refuerzo cumple."""
    ora = oo.Oraculo(_grafo(), [NUEVA], tipos={'AA240': GRUESO}, barras_alimentador={'F1': ['S', 'A', 'B']})
    p = _p()
    assert not ora.evaluar([], 1, p, alimentador='F1')['maxima']
    r = oo.refuerzo_hasta_cumplir(ora, [], p, ['F1'], 'S', GRUESO, k=1)
    assert r['cumple'] and r['motivos'] == []
    assert [o['clase'] for o in r['obras']] == ['seccion'] and sorted(r['obras'][0]['tramos']) == ['T1', 'T2']
    assert r['km'] == pytest.approx(2.0)
    assert ora.evaluar(r['obras'], 1, p, alimentador='F1')['maxima']


def test_118_rf32_si_el_conductor_no_lleva_mas_corriente_va_terna():
    """118:RF-32, 042:RF-99 — una sección con un conductor que lleva menos corriente que el tramo lo empeoraría
    (Chincha: la acometida de 0,37 kA pasaba a 0,34 kA y subía del 120 % al 132 %); va terna."""
    delgado = {'nombre': 'AA35', 'rline': 0.8, 'xline': 0.4, 'sline': 0.04}
    ora = oo.Oraculo(_grafo(), [NUEVA], tipos={'AA35': delgado}, barras_alimentador={'F1': ['S', 'A', 'B']})
    r = oo.refuerzo_hasta_cumplir(ora, [], _p(), ['F1'], 'S', delgado, k=1)
    assert 'seccion' not in [o['clase'] for o in r['obras']] and r['obras'][0]['clase'] == 'terna'


def test_118_rf32_lo_que_cumple_no_se_refuerza():
    """118:RF-32 — si la troncal ya cumple, el refuerzo es vacío."""
    ora = oo.Oraculo(_grafo(carga_mw=0.5), [{**NUEVA, 'p_mw': 0.3, 'q_mvar': 0.06}], tipos={'AA240': GRUESO},
                     barras_alimentador={'F1': ['S', 'A', 'B']})
    r = oo.refuerzo_hasta_cumplir(ora, [], _p(), ['F1'], 'S', GRUESO, k=1)
    assert r['cumple'] and r['obras'] == [] and r['km'] == 0.0


def test_118_rf32_solo_se_refuerza_lo_que_digsilent_tiene_en_el_alimentador():
    """118:RF-32 — un tramo con un extremo fuera de las barras de media del alimentador (la acometida de un cliente o
    un tramo de otro alimentador) ni se refuerza ni cuenta en el juicio: DIgSILENT lo rechazaba y deshacía la orden."""
    ora = oo.Oraculo(_grafo(), [NUEVA], tipos={'AA240': GRUESO}, barras_alimentador={'F1': ['S', 'A']})
    r = oo.refuerzo_hasta_cumplir(ora, [], _p(), ['F1'], 'S', GRUESO, k=1)
    assert all('T2' not in (o.get('tramos') or []) for o in r['obras'])
    assert all(not str(m).startswith('T2 ') for m in r['motivos'])

def _expreso(**extra):
    from convertersmartgrid.aplicacion.obras_pf import validar_obra
    return validar_obra({'clase': 'expreso', 'alimentador': 'F1', 'casos': ['Con proyecto'], 'ramas': ['F1/N2'],
                         **extra})


def test_118_rf33_la_troncal_nueva_puede_ir_a_otra_tension():
    """118:RF-33 — la troncal nueva con su celda va a 22,9 kV con el transformador nuevo de la SET; el alimentador
    existente sigue en su tensión (TM105 de Chincha, 2026-12-15)."""
    o = _expreso(kv_destino=22.9, transformador_set_mva=10, kv_alta=60)
    assert (o.kv_destino, o.transformador_set_mva, o.kv_alta) == (22.9, 10.0, 60.0)
    assert _expreso().kv_destino is None                       # sin tensión de destino, a la de la SET, como antes


def test_118_rf33_otra_tension_sin_transformador_se_rechaza():
    """118:RF-33 — a otra tensión hace falta saber de qué tamaño es el transformador nuevo de la SET."""
    from convertersmartgrid.aplicacion.obras_pf import ObrasError
    with pytest.raises(ObrasError, match='MVA'):
        _expreso(kv_destino=22.9)


def test_118_rf55_la_carga_de_la_linea_nueva_tambien_se_juzga():
    """118:RF-55 — una línea nueva que no lleva la corriente de lo que alimenta pasa del 100 % y el juicio la rechaza;
    con un conductor que la lleva, cumple. TM102 de Chincha (2026-12-15): el expreso AA120 pasaba en el oráculo y
    DIgSILENT lo medía al 125 %, porque la carga de las líneas nuevas no se miraba."""
    delgado = {'nombre': 'AA16', 'rline': 0.3, 'xline': 0.2, 'sline': 0.02}
    ora = oo.Oraculo(_grafo(inom_ka=0.5), [NUEVA], tipos={'AA16': delgado, 'AA240': GRUESO},
                     barras_alimentador={'F1': ['S', 'A', 'B']})
    p = _p()

    def linea(tipo):
        return [{'clase': 'linea_nueva', 'desde': 'S', 'hasta': 'B', 'tipo': {'nombre': tipo}, 'largo_km': 1.0,
                 'abrir': ['T2']}]

    m = ora.medir(linea('AA16'), 1)
    nuevas = {t: c for t, c in m.carga.items() if t not in ('T1', 'T2')}
    assert nuevas and max(nuevas.values()) > 100.0, m.carga
    juicio = ora.evaluar(linea('AA16'), 1, p, alimentador='F1')
    assert not juicio['maxima'] and any('pasa al' in x for x in juicio['motivos']), juicio
    assert ora.evaluar(linea('AA240'), 1, p, alimentador='F1')['maxima']
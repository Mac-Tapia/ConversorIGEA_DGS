"""Spec 107, RF-300 — un transformador del tamaño del horizonte en lugar de varios iguales en las mismas barras. Redes,
módulos y costos sintéticos."""
from __future__ import annotations

import json
from dataclasses import replace

import pytest

from datos_pit import perfil_a
from test_pit_por_anio import LIMITES, _anios, _caso, _registro, _tablas

from convertersmartgrid.adaptadores.pit import armado, unidad_unica as uu
from convertersmartgrid.adaptadores.pit.por_anio import Obra
from convertersmartgrid.aplicacion.modulos_estandar import catalogo_de_obras


def _catalogo(tamanos, costo):
    """Un módulo por tamaño (MVA) con el ``costo(mva)`` que se pida."""
    t = _tablas()['transmision']
    base = next(iter(t.filas.values()))
    filas = {(f'TP-{s:g}', '', '', ''): replace(base, codigo=f'TP-{s:g}', componentes={'total': costo(s)}) for s in tamanos}
    tablas = {'transmision': replace(t, filas=filas)}
    return catalogo_de_obras({'transformador': [{'codigo': f'TP-{s:g}', 'unidad': 'u', 'sn_mva': s} for s in tamanos]},
                             tablas), tablas


def _estudio(tmp_path, tamanos_rel, costo, factores=None):
    x = _caso(perfil_a, 11, factores or {1: 0.5, 2: 1.2, 3: 2.4})
    sn = x['trafo']['sn_mva']
    catalogo, tablas = _catalogo([sn * t for t in tamanos_rel], costo)
    r = armado.estudio_por_anios_del_expediente(tmp_path, x['area'], x['red'], x['filas'], _anios(x, 3), LIMITES,
                                                _registro(tmp_path), [], tablas, catalogo=catalogo)
    e = json.loads(json.dumps(r['estudio'], default=str))
    altas = [(o['anio_entrada'], c['elemento']['sn_mva'] / sn, c['costo']['codigo']) for o in e['obras']
             for c in o['cambios'] if c['elemento'].get('tipo') == 'trafo2']
    return x, e, altas, sn


def test_107_rf300_una_mayor_en_el_primer_anio_si_cumple_y_cuesta_menos(tmp_path):
    """107:RF-300 — dos unidades iguales en años distintos pasan a una sola, la menor que cumple todos los años; el caso de
    cada año, la tabla de obras y el aviso dicen lo mismo."""
    x, e, altas, sn = _estudio(tmp_path, (1, 1.2, 2, 3), lambda s: 1000.0 + s)
    _a1, a2, a3 = _anios(x, 3)
    assert altas == [(a2, pytest.approx(2.0), f'TP-{sn * 2:g}')] and e['no_cumplen'] == []
    con = {a['anio']: a['casos']['con'] for a in e['anios']}
    assert con[a3]['cumple'] and con[a3]['obras'] == con[a2]['obras'] == [f['obra'] for f in e['tabla_de_obras']]
    assert any(f'de {sn * 2:g} MVA en {a2}' in a and 'el valor presente del plan baja' in ' '.join(a.split()) for a in e['avisos'])
    # 114:RF-80: DIgSILENT confirma lo que hay en las escaleras: son las del plan mejorado.
    (esc,) = [s for s in e['escaleras'] if s['resultado']['eleccion']['elegida']]
    elegida = next(c for c in esc['resultado']['candidatas'] if c['nombre'] == esc['resultado']['eleccion']['elegida'])
    assert esc['anio'] == a2 and elegida['cambios'] == e['obras'][0]['cambios']


def test_107_rf300_se_quedan_las_del_plan_si_la_mayor_cuesta_mas(tmp_path):
    """107:RF-300 — cumplir no basta: con la mayor más cara que las dos, el plan no cambia."""
    x, e, altas, _sn = _estudio(tmp_path, (1, 2, 3), lambda s: s ** 4)
    assert [a for a, _k, _c in altas] == _anios(x, 3)[1:] and all(k == pytest.approx(1.0) for _a, k, _c in altas)


def test_107_rf300_se_prueban_todos_los_tamanos_que_bastan(tmp_path):
    """107:RF-300 — el menor que basta no es siempre el de menor valor presente: con el siguiente más barato, queda ese."""
    costo = lambda s: 5000.0 - 100.0 * s if s > 1 else 1.0  # noqa: E731
    _x, e, altas, _sn = _estudio(tmp_path, (1, 1.9, 2), costo)
    assert [round(k, 3) for _a, k, _c in altas] == [2.0] and e['no_cumplen'] == []


def test_107_rf300_sin_un_tamano_que_cumpla_el_plan_no_cambia(tmp_path):
    """107:RF-300 — el tamaño que no llega al último año no se elige aunque sea más barato."""
    x, e, altas, _sn = _estudio(tmp_path, (1, 1.2), lambda s: 1000.0 + s)
    assert len(altas) == 2 and e['no_cumplen'] == []


def _trafo3(eid, hv='A', **extra):
    return {'accion': 'alta', 'costo': {'codigo': 'x', 'cantidad': 1.0}, 'elemento': {
        'id': eid, 'tipo': 'trafo3', 'hv': hv, 'mv': 'B', 'lv': 'C', 'sn_hv_mva': 8.0, 'sn_mv_mva': 8.0, 'sn_lv_mva': 2.0,
        'pfe_kw': 16.0, 'vk_hv_percent': 8.3, 'vn_hv_kv': 58.0, 'vn_mv_kv': 22.9, 'vn_lv_kv': 3.2, 'nombre': 'T'}, **extra}


def test_107_rf300_solo_agrupa_las_mismas_barras():
    """107:RF-300 — otra barra, una obra retirada o el transformador de una SET nueva no son una repetición."""
    a, b = _trafo3('T-PIT'), _trafo3('T-PIT2')
    assert [[x for x, _c in g] for g in uu.repetidas([Obra('b', 2034, [b]), Obra('a', 2031, [a])])] == [[2031, 2034]]
    assert uu.repetidas([Obra('a', 2031, [a]), Obra('b', 2034, [_trafo3('Z', hv='Z')])]) == []
    assert uu.repetidas([Obra('a', 2031, [a]), Obra('b', 2034, [b], retirada=2036)]) == []
    assert uu.repetidas([Obra('a', 2031, [a]), Obra('b', 2034, [_trafo3('S', obra='SET nueva')])]) == []


def test_107_rf300_la_unidad_mayor_escala_sus_devanados_y_se_van_las_celdas_de_la_otra():
    """107:RF-300 — los tres devanados y el hierro crecen con la potencia, la impedancia en porcentaje no; la obra que se
    queda sin cambios desaparece y las del plan original no se tocan."""
    celda = lambda t: {'accion': 'alta', 'obra': t, 'elemento': {'id': f'{t}/celda hv', 'tipo': 'celda'}}  # noqa: E731
    baja = {'accion': 'baja', 'elemento': 'otro'}
    obras = [Obra('a', 2031, [_trafo3('T-PIT'), celda('T-PIT'), baja]), Obra('b', 2034, [_trafo3('T-PIT2'), celda('T-PIT2')])]
    catalogo, _t = _catalogo((9, 12, 16, 25), float)
    grupo, = uu.repetidas(obras)
    modulos = list(uu.tamanos(catalogo, grupo))
    assert [m.sn_mva for m in modulos] == [9, 12, 16]
    nuevas = uu.con_una_unidad(obras, grupo, modulos[-1], catalogo)
    assert [o.nombre for o in nuevas] == ['a'] and len(obras) == 2 and obras[0].cambios[0]['elemento']['sn_hv_mva'] == 8.0
    t = nuevas[0].cambios[0]
    assert [t['elemento'][k] for k in ('sn_hv_mva', 'sn_mv_mva', 'sn_lv_mva', 'pfe_kw', 'vk_hv_percent')] == [16, 16, 4, 32, 8.3]
    assert t['costo']['codigo'] == 'TP-16' and nuevas[0].cambios[1:] == [celda('T-PIT'), baja]

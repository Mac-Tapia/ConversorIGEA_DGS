"""Spec 118, RF-1, RF-3 y RF-4: la concordancia por versión y motivo, y la corrección del oráculo aprendida de lo medido.

Filas sintéticas y sorteadas con semilla, en la forma de ``modelo_obras.fila_medida``; sin nombres reales.
"""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.dominio import concordancia_oraculo as co
from convertersmartgrid.dominio import correccion_oraculo as cor

TMIN = 0.95


def _fila(sistema, oraculo, cumple, *, v=0.97, u=None, version=None, motivo_dig=(), motivo_ora=(), bancos=0.0,
          seccion=0.0, terna=0.0, reguladores=0.0):
    f = {'sistema': sistema, 'grupo': f'{sistema}/A1',
         'rasgos': {'n_obras': 1.0, 'bancos': bancos, 'km_seccion': seccion, 'km_terna': terna,
                    'reguladores': reguladores, 'costo_anual': 1.0, 'perdidas_kw': 1.0, 'v_min': v,
                    'oraculo_cumple': 1.0 if oraculo else 0.0, 'v_min_juzgadas': v},
         'cumple': cumple, 'etiqueta': 'factible', 'elegida': False, 'motivo_oraculo': list(motivo_ora),
         'motivo_digsilent': list(motivo_dig)}
    if u is not None:
        f['digsilent'] = {'maxima': cumple, 'carga_max_pct': 50.0, 'u_min_mt': u, 'u_max_mt': None, 'fraccion': None}
    if version:
        f['version_oraculo'] = version
    return f


def _sistema(nombre, n, sesgo, rng, *, version=None, clase=None):
    """Variantes de un sistema sorteado: DIgSILENT ve ``u`` y el oráculo ``u + sesgo`` (más ruido); DIgSILENT rechaza
    por tensión debajo de 0,95 y el oráculo aprueba lo que él ve en límites."""
    clase = clase or {'seccion': 1.0, 'terna': 1.0}
    filas = []
    for _ in range(n):
        u = rng.uniform(0.92, 0.99)
        v = u + sesgo + rng.gauss(0.0, 0.002)
        filas.append(_fila(nombre, v >= TMIN, u >= TMIN, v=v, u=u, version=version,
                           motivo_dig=() if u >= TMIN else ('tension_carga_nueva',),
                           motivo_ora=() if v >= TMIN else ('tension_carga_nueva',), **clase))
    return filas


def test_118_rf1_concordancia_por_version_y_motivo():
    """118:RF-1 — por versión: n, aciertos, falsos factibles y no factibles, Wilson y los motivos de DIgSILENT de los
    falsos factibles; las filas sin los dos veredictos no cuentan y las sin versión van aparte."""
    filas = [_fila('S1', True, True, version='v2'), _fila('S1', True, False, version='v2', motivo_dig=('sorteos',)),
             _fila('S1', True, False, version='v2', motivo_dig=('sorteos', 'cargabilidad')),
             _fila('S2', False, True, version='v2'), _fila('S2', True, False), _fila('S2', False, False)]
    sin_veredicto = _fila('S3', True, True, version='v2')
    del sin_veredicto['cumple']
    r = co.por_version_y_motivo([*filas, sin_veredicto])
    assert set(r) == {'v2', co.SIN_VERSION}
    v2 = r['v2']
    assert (v2['n'], v2['aciertos'], v2['falsos_factibles'], v2['falsos_infactibles']) == (4, 1, 2, 1)
    assert v2['concordancia'] == pytest.approx(0.25)
    assert v2['wilson_inferior'] == pytest.approx(co.wilson_inferior(1, 4))
    assert v2['motivos_falsos_factibles'] == {'sorteos': 2, 'cargabilidad': 1}
    viejas = r[co.SIN_VERSION]
    assert (viejas['n'], viejas['aciertos'], viejas['falsos_factibles']) == (2, 1, 1)
    assert viejas['motivos_falsos_factibles'] == {co.SIN_MOTIVO: 1}


def test_118_rf3_clase_de_obra_por_familias():
    """118:RF-3 — la clase de obra es la combinación de familias que trae la variante."""
    assert cor.clase_de({'bancos': 2.0}) == 'bancos'
    assert cor.clase_de({'km_seccion': 1.5, 'km_terna': 0.3, 'reguladores': 1.0}) == 'seccion+terna+regulador'
    assert cor.clase_de({'bancos': 0.0, 'km_seccion': 0.0}) == cor.SIN_OBRAS


def test_118_rf3_sesgo_y_margen_por_clase_que_cubre_el_95():
    """118:RF-3 — sesgo y margen por clase; el margen cubre el 95 % de lo medido; con pocas filas, la clase global; las
    filas sin la tensión de DIgSILENT no cuentan."""
    rng = random.Random(118)
    bancos = _sistema('S1', 200, 0.020, rng, clase={'bancos': 1.0})
    lineas = _sistema('S2', 200, 0.005, rng)
    pocas = _sistema('S3', 5, 0.050, rng, clase={'reguladores': 1.0})
    sin_medida = [_fila('S4', True, False, v=0.99, bancos=1.0) for _ in range(30)]
    c = cor.aprender([*bancos, *lineas, *pocas, *sin_medida])
    assert c['n'] == 405
    assert c['clases']['bancos']['sesgo'] == pytest.approx(0.020, abs=0.001)
    assert c['clases']['seccion+terna']['sesgo'] == pytest.approx(0.005, abs=0.001)
    assert c['clases']['regulador']['de'] == cor.GLOBAL and c['clases']['regulador']['n'] == 5
    assert c['clases']['regulador']['resta'] == c[cor.GLOBAL]['resta']
    for clase, filas in (('bancos', bancos), ('seccion+terna', lineas)):
        resta = c['clases'][clase]['resta']
        assert resta == pytest.approx(c['clases'][clase]['sesgo'] + c['clases'][clase]['margen'])
        cubiertas = sum(cor.residuo(f) <= resta for f in filas)
        assert cubiertas / len(filas) >= 0.95
    # corregir: la de su clase; una clase no medida, la global; sin corrección, nada.
    assert cor.corregir(0.97, 'bancos', c) == pytest.approx(0.97 - c['clases']['bancos']['resta'])
    assert cor.corregir(0.97, 'terna', c) == pytest.approx(0.97 - c[cor.GLOBAL]['resta'])
    assert cor.corregir(0.97, 'bancos', cor.aprender(sin_medida)) == 0.97


def test_118_rf3_juzgar_solo_cambia_lo_que_cruza_el_limite():
    """118:RF-3 — la corrección solo cambia el veredicto cuando la tensión cruza el límite; un rechazo por cargabilidad
    no lo arregla la tensión, y una aceptación ya por debajo del límite no era por tensión."""
    c = {'clases': {}, cor.GLOBAL: {'n': 50, 'sesgo': 0.01, 'margen': 0.01, 'resta': 0.02}}
    assert cor.juzgar(_fila('S', True, True, v=0.96), c, TMIN) is False            # 0,96 - 0,02 < 0,95
    assert cor.juzgar(_fila('S', True, True, v=0.98), c, TMIN) is True
    assert cor.juzgar(_fila('S', True, True, v=0.94), c, TMIN) is True             # ya debajo: no era la tensión
    negativa = {'clases': {}, cor.GLOBAL: {'n': 50, 'sesgo': -0.02, 'margen': 0.0, 'resta': -0.02}}
    assert cor.juzgar(_fila('S', False, True, v=0.94, motivo_ora=('tension_carga_nueva',)), negativa, TMIN) is True
    assert cor.juzgar(_fila('S', False, True, v=0.94, motivo_ora=('cargabilidad',)), negativa, TMIN) is False
    assert cor.juzgar(_fila('S', False, True, v=0.94), negativa, TMIN) is False    # sin motivo: no se sabe


def test_118_rf4_validada_por_grupos_sube_con_un_sesgo_real():
    """118:RF-4 — con un sesgo real de tensión, la corrección aprendida de los demás sistemas sube la concordancia de
    cada uno; el prefijo de la corrida no separa dos corridas del mismo sistema."""
    rng = random.Random(2026)
    filas = [f for i in range(4) for f in _sistema(f'20261201-10000{i}_S{i % 3}', 80, 0.02, rng, version='v1')]
    assert cor.grupo_de(filas[0]) == 'S0'
    r = cor.validar_por_grupos(filas, TMIN)
    assert set(r['por_grupo']) == {'S0', 'S1', 'S2'}
    assert r['sin_corregir']['n'] == r['corregida']['n'] == 320
    assert r['corregida']['aciertos'] > r['sin_corregir']['aciertos']
    assert r['corregida']['falsos_factibles'] < r['sin_corregir']['falsos_factibles']
    assert r['cambios']['arreglados'] > r['cambios']['estropeados']
    assert cor.vale(r) and cor.vale(r, 'v1')


def test_118_rf4_no_vale_si_los_rechazos_no_son_de_tension():
    """118:RF-4 — DIgSILENT rechaza por sus sorteos con la tensión en límites: la corrección no arregla esos falsos
    factibles y estropea aciertos; no se usa, y los motivos que quedan lo dicen. Juzgada por versión, una corrección que
    sube en el total puede bajar en la vigente."""
    rng = random.Random(7)
    filas = []
    for s in ('S1', 'S2', 'S3'):
        for _ in range(60):
            u = rng.uniform(0.95, 0.99)
            v = u + 0.02 + rng.gauss(0.0, 0.002)                    # el oráculo alto, pero DIgSILENT en límites
            cumple = rng.random() < 0.6
            filas.append(_fila(s, True, cumple, v=v, u=u, version='v9',
                               motivo_dig=() if cumple else ('sorteos',), seccion=1.0))
    r = cor.validar_por_grupos(filas, TMIN)
    assert not cor.vale(r)
    assert r['corregida']['falsos_infactibles'] > 0
    assert r['motivos_falsos_factibles_que_quedan'].get('sorteos', 0) > 0
    # Se mezclan con filas de un oráculo de antes que sí tenía el sesgo de tensión: el total sube, la vigente no.
    viejas = [f for i in range(3) for f in _sistema(f'S{i + 1}', 150, 0.02, rng)]
    r2 = cor.validar_por_grupos([*filas, *viejas], TMIN)
    assert cor.vale(r2) and not cor.vale(r2, 'v9')
    assert set(r2['por_version']) == {'v9', co.SIN_VERSION}


def test_118_rf3_el_residuo_compara_las_mismas_barras():
    """118:RF-3 — con la tensión de DIgSILENT en las barras de las cargas nuevas, el residuo compara esas y no la mínima
    de toda la media, que es de otra barra; una fila de antes, sin ella, se compara como siempre."""
    from convertersmartgrid.dominio import modelo_obras as mo

    rng = random.Random(118)
    for _ in range(30):
        otras, suyas = rng.uniform(0.90, 0.94), [rng.uniform(0.95, 1.0) for _ in range(rng.randrange(1, 6))]
        t = {'maxima': True, 'u_min_mt': otras, 'u_max_mt': 1.01, 'fraccion': 1.0, 'carga_max_pct': 50.0,
             'u_cargas': {f'B{i}': u for i, u in enumerate(suyas)},
             'certeza': {'probabilidad': 0.97, 'sorteos_usados': 50}}
        medido = mo.medido_en_digsilent(t)
        assert medido['u_min_juzgadas'] == min(suyas) and medido['certeza'] == 0.97 and medido['sorteos_usados'] == 50
        v = min(suyas) + 0.01
        f = _fila('S1', True, True, v=v, u=otras)
        assert cor.residuo(f) == pytest.approx(v - otras)
        f['digsilent'] = {**f['digsilent'], **medido}
        assert cor.residuo(f) == pytest.approx(0.01)
    # Una carga nueva sin tensión: no hay mínima de las barras juzgadas, no la de las demás.
    assert mo.medido_en_digsilent({'u_cargas': {'A': 0.97, 'B': None}})['u_min_juzgadas'] is None
    assert mo.medido_en_digsilent({})['u_min_juzgadas'] is None

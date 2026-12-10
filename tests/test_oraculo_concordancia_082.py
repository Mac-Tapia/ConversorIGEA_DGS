"""Spec 082, RF-110 a RF-116: el oráculo juzga cada variante con la misma red y la misma vara que DIgSILENT.

NA203 (Nasca, 2026-12-08): de 466 variantes medidas en DIgSILENT, 140 las dio por buenas el oráculo y DIgSILENT no; 102
eran de NA203, con terna o sección sobre la mitad «(1)» de un tramo partido por una carga nueva. DIgSILENT graba la obra
con las cargas apartadas y la lleva al tramo entero (``obras_pf._Plan.tramo``): la mitad se queda como estaba, al 190 %.
Las redes de aquí son sintéticas y su respuesta se conoce.
"""
from __future__ import annotations

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo
from convertersmartgrid.dominio import concordancia_oraculo as co
from convertersmartgrid.dominio import modelo_obras as mo

from test_optimizacion_oraculo import _id, _p


def _partido(*, nueva_b_mw: float = 2.0, nombre_t: str = 'NODE_T_CARGA'):
    """S –T1– A –T2– N –T2(1)– B: una carga nueva en N (la barra que creó al partir T2) y otra en B, aguas abajo.

    Sin cargas nuevas, T2(1) va por debajo de su nominal; con la de B, por encima; con la terna, otra vez por debajo."""
    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False},
             _id(nombre_t, 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.3, 'q_mvar': 0.06, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.5 + nueva_b_mw, 'q_mvar': 0.1 + 0.2 * nueva_b_mw,
                                   'fuente': False}}

    def linea(nombre, desde, hasta):
        return {'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': 0.3, 'x_ohm': 0.3, 'inom_ka': 0.12, 'largo_km': 1.0,
                'cerrada': True}

    ramas = [linea('T1', 'S', 'A'), linea('T2', 'A', nombre_t), linea('T2(1)', nombre_t, 'B')]
    nuevas = [{'variacion': 'Carga_N', 'nodo': _id(nombre_t, 'ElmTerm'), 'p_mw': 0.3, 'q_mvar': 0.06,
               'alimentador': 'F1', 'barra': nombre_t},
              {'variacion': 'Carga_B', 'nodo': _id('B', 'ElmTerm'), 'p_mw': nueva_b_mw, 'q_mvar': 0.2 * nueva_b_mw,
               'alimentador': 'F1', 'barra': 'B'}]
    return {'nodos': nodos, 'ramas': ramas}, nuevas


TERNA = [{'clase': 'terna', 'tramos': ['T1', 'T2', 'T2(1)']}]


def test_082_rf114_la_obra_del_tramo_partido_llega_a_su_mitad():
    """082:RF-114 (aclara RF-110) — la mitad «T2(1)» es el mismo tramo físico que partió la carga nueva: la terna pedida
    en T2, en T2(1) o en los dos refuerza las dos mitades, como hace ``obras_pf.py`` desde el 2026-12-09, y lo dice.
    NA203 (Nasca): con la mitad sin la obra, ninguna de las 147 variantes llegaba a la máxima en DIgSILENT."""
    grafo, nuevas = _partido()
    ora = oo.Oraculo(grafo, nuevas)
    assert ora.mitades == {'T2(1)': 'T2'}
    antes, sin = ora.medir([], 0), ora.medir([], 2)
    assert antes.carga['T2(1)'] < 100.0 < sin.carga['T2(1)']
    for tramos in (['T2'], ['T2(1)'], ['T2', 'T2(1)']):
        avisos: list[str] = []
        assert ora._tramos_de_la_obra({'clase': 'terna', 'tramos': tramos}, avisos) == ['T2', 'T2(1)'], tramos
        assert any('T2(1)' in a and 'T2' in a for a in avisos), avisos
        con = ora.medir([{'clase': 'terna', 'tramos': tramos}], 2)
        assert con.carga['T2(1)'] < 0.6 * sin.carga['T2(1)'], tramos                # la mitad, con su terna
        assert con.carga['T2'] < 0.6 * sin.carga['T2'], tramos                      # y el tramo entero
    e = ora.evaluar(TERNA, 2, _p(), (), 'F1')
    assert e['maxima'] is True, e['motivos']
    # 082:RF-112: cambia lo que el oráculo da por bueno, y su versión con ello.
    assert oo.VERSION_ORACULO >= '2026-12-09.2'


def test_082_rf115_el_regulador_regula_el_lado_sin_fuente():
    """082:RF-115 — NA205 (2026-12-08): el regulador de SEC_1091_305835 tiene su «desde» aguas abajo; el oráculo escalaba
    el lado de la fuente (barras de 1,041 a 1,065 p.u., «sale de los límites») y DIgSILENT daba 0,97 de mínima. Aquí REG
    va de B (aguas abajo) a A: la consigna se cumple en B y C sube; la fuente y A no se mueven."""
    def linea(nombre, desde, hasta, z):
        return {'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': z, 'x_ohm': z, 'inom_ka': 0.4, 'largo_km': 1.0, 'cerrada': True}

    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.0, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.0, 'fuente': False},
             _id('C', 'ElmTerm'): {'kv': 10.0, 'p_mw': 2.5, 'q_mvar': 0.5, 'fuente': False}}
    grafo = {'nodos': nodos, 'ramas': [linea('L1', 'S', 'A', 1.0), linea('REG', 'B', 'A', 0.01),
                                       linea('L2', 'B', 'C', 0.5)]}
    ora = oo.Oraculo(grafo, [{'variacion': 'Carga_C', 'nodo': _id('C', 'ElmTerm'), 'p_mw': 2.0, 'q_mvar': 0.4,
                              'alimentador': 'F1', 'barra': 'C'}])
    sin = ora.medir([], 1)
    con = ora.medir([{'clase': 'regulador', 'tramo': 'REG', 'consigna_pu': 1.0}], 1)
    assert sin.u['B'] < 0.97
    assert con.u['S'] == pytest.approx(1.0, abs=1e-6)
    assert con.u['A'] == pytest.approx(sin.u['A'], abs=1e-6)
    # 082:RF-121: en la banda de la consigna, como el ElmVoltreg de ``obras_pf.py``, no en la consigna exacta.
    assert 1.0 - 0.01 - 1e-9 <= con.u['B'] <= 1.0 + 0.01 + 1e-9
    assert con.u['C'] > sin.u['C'] + 0.02


def _con_regulador(z_linea: float):
    """S –L1– A –REG– B –L2– C, con la carga nueva en C; ``z_linea`` fija cuánto cae B sin regulador."""
    def linea(nombre, desde, hasta, z):
        return {'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': z, 'x_ohm': z, 'inom_ka': 0.4, 'largo_km': 1.0, 'cerrada': True}

    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.0, 'fuente': False},
             _id('B', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False},
             _id('C', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.5, 'q_mvar': 0.1, 'fuente': False}}
    grafo = {'nodos': nodos, 'ramas': [linea('L1', 'S', 'A', z_linea), linea('REG', 'A', 'B', 0.001),
                                       linea('L2', 'B', 'C', 0.5)]}
    return oo.Oraculo(grafo, [{'variacion': 'Carga_C', 'nodo': _id('C', 'ElmTerm'), 'p_mw': 1.5, 'q_mvar': 0.3,
                               'alimentador': 'F1', 'barra': 'C'}])


def test_082_rf121_el_regulador_sube_por_tomas_hasta_entrar_en_su_banda():
    """082:RF-121 — NA203 (2026-12-09): con «regulador 500 A en SEC_1091_1046793» el oráculo llevaba su barra a 1,000
    p.u. exactos y la carga nueva más alejada quedaba en 0,953; DIgSILENT, con el ElmVoltreg de ``obras_pf.py`` (consigna
    ±0,01, tomas de 10 % / 16), paraba en la primera toma dentro de la banda y la carga quedaba en 0,943: 49 falsos
    factibles de 70. El regulador sube toma a toma (``rango_pct`` / ``pasos``) hasta la banda y no más."""
    ora = _con_regulador(4.0)                       # B en 0,971 sin regulador: hacen falta 4 tomas de 0,625 %
    sin = ora.medir([], 1)
    assert 0.97 < sin.u['B'] < 0.972
    reg = {'clase': 'regulador', 'tramo': 'REG', 'consigna_pu': 1.0, 'rango_pct': 10.0, 'pasos': 16}
    con = ora.medir([reg], 1)
    assert con.aproximada
    assert con.u['B'] / sin.u['B'] == pytest.approx(1.0 + 4 * 0.00625, abs=1e-12)
    assert 0.99 <= con.u['B'] < 0.997                                # la primera toma que entra, no la consigna
    assert con.u['C'] / sin.u['C'] == pytest.approx(1.025, abs=1e-12)
    assert con.u['A'] == pytest.approx(sin.u['A'], abs=1e-12)
    # Dentro de la banda no se mueve.
    cerca = _con_regulador(0.05)
    assert 0.99 <= cerca.medir([], 1).u['B'] <= 1.01
    assert cerca.medir([reg], 1).u['B'] == pytest.approx(cerca.medir([], 1).u['B'], abs=1e-12)
    # Si las tomas no bastan, se queda en la última: el rango de la obra.
    corto = {**reg, 'rango_pct': 2.0, 'pasos': 4}
    base = _con_regulador(6.0).medir([], 1).u['B']
    assert base * 1.02 < 0.99
    assert _con_regulador(6.0).medir([corto], 1).u['B'] == pytest.approx(base * 1.02, abs=1e-12)
    assert oo.VERSION_ORACULO >= '2026-12-09.4'


def _dos_alimentadores():
    """S –TR– SETB, y de SETB dos alimentadores: F1 (T1 hasta A, con la carga nueva) y F2 (U1 hasta Z, largo). La carga
    de F1 baja la SET y Z, de F2, pasa de 0,963 a 0,948 p.u."""
    def linea(nombre, desde, hasta, z, inom=0.4):
        return {'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': z, 'x_ohm': z, 'inom_ka': inom, 'largo_km': 1.0,
                'cerrada': True}

    nodos = {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             _id('SETB', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False},
             _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 2.1, 'q_mvar': 0.42, 'fuente': False},
             _id('Z', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.4, 'q_mvar': 0.08, 'fuente': False}}
    grafo = {'nodos': nodos, 'ramas': [linea('TR', 'S', 'SETB', 0.6, 1.0), linea('T1', 'SETB', 'A', 0.05),
                                       linea('U1', 'SETB', 'Z', 7.0)]}
    nuevas = [{'variacion': 'Carga_A', 'nodo': _id('A', 'ElmTerm'), 'p_mw': 2.0, 'q_mvar': 0.4,
               'alimentador': 'F1', 'barra': 'A'}]
    return grafo, nuevas


def test_082_rf116_se_juzga_solo_lo_que_mide_digsilent():
    """082:RF-116 — Pisco (2026-12-04): al evaluar PA217 o AL209 en la red unida, el oráculo rechazaba por barras de SI112
    («13062 sale de los límites 0,972→0,895») que DIgSILENT no mide (``obras_pf.medida_para_criterio``: el alimentador,
    sus vecinos de maniobra y las barras de las cargas nuevas). Con las barras de cada alimentador, Z (de F2) no se juzga
    al evaluar F1; sí con una maniobra hacia F2; y sin el mapa, como antes."""
    grafo, nuevas = _dos_alimentadores()
    assert oo.Oraculo(grafo, nuevas).evaluar([], 1, _p(), (), 'F1')['maxima'] is False        # sin el mapa, como antes
    mapa = {'F1': ['SETB', 'A'], 'F2': ['Z']}
    ora = oo.Oraculo(grafo, nuevas, barras_alimentador=mapa)
    e = ora.evaluar([], 1, _p(), (), 'F1')
    assert e['maxima'] is True, e['motivos']
    assert ora._fuera_de_lo_medido([], 1, 'F1') == {'Z'}
    # Con una obra que trae a F2 (una maniobra con su vecino), DIgSILENT mide F2 y el oráculo también.
    assert ora._fuera_de_lo_medido([{'clase': 'maniobra', 'vecino': 'F2'}], 1, 'F1') == set()
    # Un alimentador que no está en el mapa: se juzga todo, nunca menos de lo que mide DIgSILENT.
    assert ora._fuera_de_lo_medido([{'clase': 'maniobra', 'vecino': 'F9'}], 1, 'F1') is None
    sub = oo.oraculo_de_alimentador(ora, 'F1')
    assert sub.barras_alimentador == mapa


def _con_ramal(barra_de_la_carga: str):
    """Los dos alimentadores con un ramal A –TM– M –TN– N en F1; la carga nueva de 2 MW en N. M y N no están en el mapa."""
    grafo, nuevas = _dos_alimentadores()
    grafo['nodos'][_id('N', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 2.0, 'q_mvar': 0.4, 'fuente': False}
    grafo['nodos'][_id('A', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False}
    grafo['nodos'][_id('M', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}
    for nombre, desde, hasta in (('TM', 'A', 'M'), ('TN', 'M', 'N')):
        grafo['ramas'].append({'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                               'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': 1.5, 'x_ohm': 1.5, 'inom_ka': 0.4,
                               'largo_km': 1.0, 'cerrada': True})
    nuevas = [{**nuevas[0], 'nodo': _id('N', 'ElmTerm'), 'barra': barra_de_la_carga}]
    return oo.Oraculo(grafo, nuevas, barras_alimentador={'F1': ['SETB', 'A'], 'F2': ['Z']})


def test_082_rf116_una_barra_del_alimentador_fuera_del_mapa_se_juzga():
    """082:RF-116 — solo se dejan fuera las barras de los otros alimentadores: una barra que no está en el mapa (M, de la
    red que existe, con la carga conectada en N) se juzga, como la mide DIgSILENT en el alimentador."""
    ora = _con_ramal('N')
    assert ora._fuera_de_lo_medido([], 1, 'F1') == {'Z'}
    assert ora.medir([], 1).u['M'] < 0.95 <= ora.medir([], 0).u['M']
    e = ora.evaluar([], 1, _p(), (), 'F1')
    assert e['maxima'] is False
    assert any(m.startswith('M sale de los límites') for m in e['motivos']), e['motivos']


def test_082_rf117_las_barras_que_crea_la_carga_nueva_no_estan_sin_proyecto():
    """082:RF-117 — LL202 (2026-11-27), AL105 (2026-12-03), CA101 y CHN102 (2026-11-05): la variación de la carga nueva crea
    al conectarse su ramal y su SED (``NODE_SEN0001`` y ``SEN0001``); en DIgSILENT no existen en «Sin proyecto» y no
    pueden «salir de los límites»: se juzga la barra de media de la carga. El oráculo las tenía sin carga en su «sin» y
    rechazaba («NODE_SEN0001 sale de los límites: 0,993 → 0,940») lo que DIgSILENT aceptaba."""
    ora = _con_ramal('A')                     # la carga se conecta en A, y M y N son de su variación
    assert ora._creadas_por_cargas() == {'M', 'N'}
    e = ora.evaluar([], 1, _p(), (), 'F1')
    assert not any(m.startswith(('M ', 'N ')) for m in e['motivos']), e['motivos']
    assert e['maxima'] is True, e['motivos']
    # La barra «NODE_T_» que crea una carga al partir un tramo tampoco existe sin ella (AL105, Pisco 2026-12-03:
    # «NODE_T_… sale de los límites: 1,016 → 0,887», la barra que creó la carga de SI112, de una carga de otro alimentador).
    assert oo.Oraculo(*_partido())._creadas_por_cargas() == {'NODE_T_CARGA'}
    # La barra de media sí se juzga: con la carga mucho mayor, A queda fuera y no cumple.
    grande = _con_ramal('A')
    grande.nuevas[0]['p_mw'] = 12.0
    grande._nodos[_id('N', 'ElmTerm')]['p_mw'] = 0.0
    assert grande.evaluar([], 1, _p(), (), 'F1')['maxima'] is False


def _un_tramo(circuitos: int = 1):
    """S –T1– A: T1 de 1 km de un conductor de 0,3 Ω/km, con ``circuitos`` en paralelo, como lo lee DIgSILENT."""
    grafo = {'nodos': {_id('S', 'ElmTerm'): {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
                       _id('A', 'ElmTerm'): {'kv': 10.0, 'p_mw': 1.0, 'q_mvar': 0.2, 'fuente': False}},
             'ramas': [{'id': _id('T1', 'ElmLne'), 'clase': 'ElmLne', 'desde': _id('S', 'ElmTerm'),
                        'hasta': _id('A', 'ElmTerm'), 'r_ohm': 0.3 / circuitos, 'x_ohm': 0.3 / circuitos,
                        'inom_ka': 0.12 * circuitos, 'largo_km': 1.0, 'cerrada': True,
                        'tipo': {'rline': 0.3, 'xline': 0.3, 'sline': 0.12, 'nlnph': 3.0}}]}
    tipos = {'GRUESO': {'rline': 0.1, 'xline': 0.1, 'sline': 0.3}, 'MEDIO': {'rline': 0.2, 'xline': 0.2, 'sline': 0.2},
             'MAYOR': {'rline': 0.05, 'xline': 0.05, 'sline': 0.5}}
    return oo.Oraculo(grafo, [], tipos=tipos)


def _r(ora, obras):
    return ora._ramas_con(obras, [])[ora.rama_de['T1']]


def test_082_rf119_cada_terna_suma_un_circuito_como_digsilent():
    """082:RF-119 — NA203 (2026-12-09, oráculo 2026-12-09.2): 56 de 59 variantes medidas eran falsos factibles. Las
    variantes llevan dos o tres ternas sobre los mismos tramos de la troncal; ``obras_pf.py`` suma un circuito con cada una
    (``nlnum`` n → n + 1) y el oráculo partía la impedancia por dos con cada una: tres ternas quedaban en 1/8 y no en 1/4,
    y la carga nueva más alejada daba 0,962 p.u. en el oráculo y 0,946 en DIgSILENT."""
    ora = _un_tramo()
    una = {'clase': 'terna', 'tramos': ['T1']}
    assert _r(ora, [una])['r_ohm'] == pytest.approx(0.15)
    assert _r(ora, [una, una])['r_ohm'] == pytest.approx(0.1)                  # tres circuitos, no 0,075
    assert _r(ora, [una, una, una])['r_ohm'] == pytest.approx(0.075)
    assert _r(ora, [una, una])['inom_ka'] == pytest.approx(0.36)
    # El conductor cambia solo si el de la obra lleva más corriente que el que tiene ya el tramo (042:RF-99), como
    # ``obras_pf._conductor_de_terna``: la segunda terna «MEDIO» se añade del tipo GRUESO que dejó la primera.
    gruesa = {'clase': 'terna', 'tramos': ['T1'], 'cambia_tipo': {'T1': 'GRUESO'}}
    media = {'clase': 'terna', 'tramos': ['T1'], 'cambia_tipo': {'T1': 'MEDIO'}}
    mayor = {'clase': 'terna', 'tramos': ['T1'], 'cambia_tipo': {'T1': 'MAYOR'}}
    assert _r(ora, [gruesa])['r_ohm'] == pytest.approx(0.05)
    assert _r(ora, [gruesa, media])['r_ohm'] == pytest.approx(0.1 / 3)
    assert _r(ora, [gruesa, mayor])['r_ohm'] == pytest.approx(0.05 / 3)
    # Un tramo que ya tiene dos circuitos en la red suma el tercero; la sección cambia el conductor de los dos.
    doble = _un_tramo(circuitos=2)
    assert _r(doble, [una])['r_ohm'] == pytest.approx(0.1)
    seccion = {'clase': 'seccion', 'tramos': ['T1'], 'tipo': {'nombre': 'GRUESO'}}
    assert _r(doble, [seccion])['r_ohm'] == pytest.approx(0.05)
    assert _r(doble, [seccion])['inom_ka'] == pytest.approx(0.6)
    assert oo.VERSION_ORACULO >= '2026-12-09.3'


def _con_susceptancia(bline: float = 4.0, circuitos: int = 1):
    """``_un_tramo`` con la susceptancia de su tipo (µS/km) repartida en sus dos extremos, como la lee DIgSILENT."""
    ora = _un_tramo(circuitos)
    i = ora.rama_de['T1']
    media = bline * 1e-6 * 1.0 / 2 * circuitos
    ora._ramas[i].update({'y_desde_s': [0.0, media], 'y_hasta_s': [0.0, media]})
    ora._ramas[i]['tipo'] = {**ora._ramas[i]['tipo'], 'bline': bline}
    ora.tipos.update({'GRUESO': {**ora.tipos['GRUESO'], 'bline': 5.0},
                      'CABLE': {'rline': 0.15, 'xline': 0.13, 'sline': 0.37, 'bline': 95.6}})
    return ora


def test_082_rf122_la_terna_y_la_seccion_cambian_tambien_la_susceptancia():
    """082:RF-122 — NA203 (2026-12-09): ``obras_pf.py`` cambia el ``typ_id`` y el ``nlnum`` del ElmLne, y DIgSILENT toma
    la susceptancia del tipo por circuito (``bline``, 4,35 µS/km el aéreo de 240 mm², 95,6 el cable de 120 mm²) por el
    número de circuitos; el oráculo dejaba la de la red leída. La rama lleva la misma ``b`` que el ElmLne releído."""
    ora = _con_susceptancia()
    una = {'clase': 'terna', 'tramos': ['T1']}
    assert _r(ora, [una])['y_desde_s'][1] == pytest.approx(2 * 2e-6)
    assert _r(ora, [una, una])['y_hasta_s'][1] == pytest.approx(3 * 2e-6)
    gruesa = {'clase': 'terna', 'tramos': ['T1'], 'cambia_tipo': {'T1': 'GRUESO'}}
    assert _r(ora, [gruesa])['y_desde_s'][1] == pytest.approx(2 * 5.0e-6 / 2)
    cable = {'clase': 'seccion', 'tramos': ['T1'], 'tipo': {'nombre': 'CABLE'}}
    assert _r(ora, [cable])['y_hasta_s'][1] == pytest.approx(95.6e-6 / 2)
    assert _r(_con_susceptancia(circuitos=2), [cable])['y_hasta_s'][1] == pytest.approx(2 * 95.6e-6 / 2)
    assert ora._ramas[ora.rama_de['T1']]['y_desde_s'][1] == pytest.approx(2e-6)       # la red leída, intacta
    assert oo.VERSION_ORACULO >= '2026-12-09.5'


def test_082_rf123_sin_cambia_tipo_el_conductor_lo_decide_la_regla_de_obras_pf():
    """082:RF-123 — la terna «refuerzo de N tramos» de NA203 (2026-12-09) llega con ``tipo`` y ``tipo_cable`` y sin
    ``cambia_tipo``, igual que los tramos que la escalera deja a la simulación (sin corriente leída). ``obras_pf._terna``
    pasa cada tramo al conductor de la obra si lleva más corriente que el suyo: el de cable si el tramo es cable y el
    aéreo si no (016:RF-7). El oráculo los dejaba con su conductor."""
    ora = _con_susceptancia()
    obra = {'clase': 'terna', 'tramos': ['T1'], 'tipo': {'nombre': 'GRUESO'}, 'tipo_cable': {'nombre': 'CABLE'}}
    assert _r(ora, [obra])['r_ohm'] == pytest.approx(0.05)                       # aéreo, a GRUESO, dos circuitos
    # Un tramo de cable (su tipo, con la capacitancia de un cable) pasa al cable de la obra, no al aéreo.
    ora.tipos['CABLE_VIEJO'] = {'rline': 0.3, 'xline': 0.3, 'sline': 0.12, 'bline': 80.0}
    i = ora.rama_de['T1']
    ora._ramas[i]['tipo'] = dict(ora.tipos['CABLE_VIEJO'])
    assert _r(ora, [obra])['r_ohm'] == pytest.approx(0.15 / 2)
    ora._ramas[i]['tipo'] = {**ora.tipos['CABLE_VIEJO'], 'cable': True, 'bline': 3.0}          # la red lo dice
    assert _r(ora, [obra])['r_ohm'] == pytest.approx(0.15 / 2)
    # Con ``cambia_tipo``, manda lo que decidió la escalera para ese tramo.
    assert _r(ora, [{**obra, 'cambia_tipo': {'T1': 'GRUESO'}}])['r_ohm'] == pytest.approx(0.05)


def test_082_rf120_se_juzga_la_barra_propia_de_la_carga_como_digsilent():
    """082:RF-120 — NA203 (2026-12-09): DIgSILENT juzga también la barra de la SED de cada carga nueva y su ``NODE_``
    (``obras_pf.barras_propias_de_cargas``, 042:RF-123), y rechazaba por ellas («la carga nueva en NODE_… queda a 0,946
    p.u.») lo que el oráculo aprobaba mirando solo la barra de media donde se conecta."""
    grafo, nuevas = _dos_alimentadores()
    nodos = grafo['nodos']
    nodos[_id('A', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.1, 'q_mvar': 0.02, 'fuente': False}
    nodos[_id('NODE_Planta_X', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}
    nodos[_id('Planta_X', 'ElmTerm')] = {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': False}
    nodos[_id('Planta_X_BT', 'ElmTerm')] = {'kv': 0.22, 'p_mw': 2.0, 'q_mvar': 0.4, 'fuente': False}
    for nombre, desde, hasta, z in (('TM', 'A', 'NODE_Planta_X', 1.5), ('TN', 'NODE_Planta_X', 'Planta_X', 0.01),
                                    ('TR_X', 'Planta_X', 'Planta_X_BT', 0.001)):
        grafo['ramas'].append({'id': _id(nombre, 'ElmLne'), 'clase': 'ElmLne', 'desde': _id(desde, 'ElmTerm'),
                               'hasta': _id(hasta, 'ElmTerm'), 'r_ohm': z, 'x_ohm': z, 'inom_ka': 0.4,
                               'largo_km': 1.0, 'cerrada': True})
    nuevas = [{**nuevas[0], 'nodo': _id('Planta_X_BT', 'ElmTerm'), 'barra': 'A', 'sed': 'Planta X'}]
    ora = oo.Oraculo(grafo, nuevas, barras_alimentador={'F1': ['SETB', 'A'], 'F2': ['Z']})
    # La de baja (0,22 kV) no: DIgSILENT juzga solo las de media.
    assert ora.barras_de(1, 'F1') == ['A', 'Planta_X', 'NODE_Planta_X']
    e = ora.evaluar([], 1, _p(), (), 'F1')
    assert e['maxima'] is False, e['motivos']
    assert any('Planta_X' in m for m in e['motivos']), e['motivos']
    assert e['v_min_juzgadas'] < 0.95


def test_082_rf110_otra_mitad_de_la_red_se_refuerza():
    """082:RF-110 — una «X(1)» que no parte ninguna carga nueva (la comparte una barra de la red, como LMT_CT(1)) es un
    tramo más: la terna la refuerza y la variante cumple."""
    grafo, nuevas = _partido(nombre_t='BARRA_RED')
    nuevas = [nuevas[1]]
    ora = oo.Oraculo(grafo, nuevas)
    assert ora.mitades == {}
    assert ora.medir([], 1).carga['T2(1)'] > 100.0
    assert ora.medir(TERNA, 1).carga['T2(1)'] < 0.6 * ora.medir([], 1).carga['T2(1)']
    assert ora.evaluar(TERNA, 1, _p(), (), 'F1')['maxima'] is True


def test_082_rf111_lo_que_no_se_puede_aplicar_no_cumple():
    """082:RF-111 — un tramo que no está en el grafo o una sección sin datos del conductor: el oráculo lo dice y no da la
    variante por buena, aunque sin la obra la red cumpla."""
    grafo, nuevas = _partido(nueva_b_mw=0.2)
    ora = oo.Oraculo(grafo, nuevas)
    assert ora.evaluar([], 2, _p(), (), 'F1')['maxima'] is True
    for obras in ([{'clase': 'terna', 'tramos': ['T9']}],
                  [{'clase': 'seccion', 'tramos': ['T1'], 'tipo': {'nombre': 'SIN_FICHA'}}]):
        e = ora.evaluar(obras, 2, _p(), (), 'F1')
        assert e['maxima'] is False, obras
        assert e['motivos'][0].startswith('el oráculo no puede modelar la variante'), e['motivos']
        assert mo.clases_de_motivo(e['motivos']) == ['no_modelada']


def test_082_rf112_cada_medida_guarda_lo_de_digsilent_y_la_version():
    """082:RF-112 — la variante medida guarda la máxima y la carga de DIgSILENT, la versión del oráculo y la fecha; la
    concordancia se mide también por versión."""
    rasgos = {k: 0.0 for k in mo.RASGOS}
    fila = mo.fila_medida('S', 'S/F1', {**rasgos, 'oraculo_cumple': 1.0}, False,
                          medido={'maxima': False, 'carga_max_pct': 190.04, 'u_min_mt': 0.9443, 'u_max_mt': 1.012,
                                  'fraccion': None}, version_oraculo=oo.VERSION_ORACULO, fecha='2026-12-09')
    assert fila['digsilent'] == {'maxima': False, 'carga_max_pct': 190.0, 'u_min_mt': 0.9443, 'u_max_mt': 1.012,
                                 'fraccion': None}
    assert fila['version_oraculo'] == oo.VERSION_ORACULO and fila['fecha'] == '2026-12-09'
    antigua = mo.fila_medida('S', 'S/F2', {**rasgos, 'oraculo_cumple': 0.0}, False)
    assert 'version_oraculo' not in antigua                       # sin versión, como las de antes: la huella no cambia
    conjunto = co.congelar([fila, antigua])
    r = co.concordancia(conjunto['filas'])
    assert r['por_version'][oo.VERSION_ORACULO]['falsos_factibles'] == 1
    assert r['por_version'][co.SIN_VERSION]['aciertos'] == 1


def test_082_rf112_rf113_la_web_guarda_lo_medido_y_no_lo_que_no_se_sorteo():
    """082:RF-112, RF-113 — ``_variantes_medidas`` guarda lo medido y la versión; la que cumplió con la máxima sin que
    se midieran sus sorteos no es un «no cumple» y no entra."""
    from convertersmartgrid.aplicacion.escalera_optima import Variante
    from convertersmartgrid.presentacion.web import services

    tanda = [Variante(n, ('terna',), [{'clase': 'terna', 'tramos': ['T1']}], {'terna': 1.0}) for n in ('a', 'b', 'c')]
    fila = {'elegida': 'a', 'tabla': [
        {'nombre': 'a', 'factible': True, 'maxima': True, 'fraccion': 1.0, 'carga_max_pct': 80.0, 'u_min_mt': 0.96,
         'u_max_mt': 1.01, 'motivo': ''},
        {'nombre': 'b', 'factible': False, 'maxima': False, 'fraccion': None, 'carga_max_pct': 190.0, 'u_min_mt': 0.94,
         'u_max_mt': 1.0, 'motivo': 'no cumple con la máxima: T2(1) pasa al 190 %'},
        {'nombre': 'c', 'factible': False, 'maxima': True, 'fraccion': None, 'carga_max_pct': 70.0,
         'motivo': 'cumple con la máxima; no se sorteó'}]}
    e = {'tabla': [{'nombre': n, 'cumple': True, 'motivos': []} for n in ('a', 'b', 'c')]}
    filas = services._variantes_medidas('P', 'F1', fila, tanda, e)
    assert [f['cumple'] for f in filas] == [True, False]
    assert filas[1]['digsilent']['carga_max_pct'] == 190.0 and filas[1]['digsilent']['maxima'] is False
    assert all(f['version_oraculo'] == oo.VERSION_ORACULO and f['fecha'] for f in filas)
    assert 'T2(1)' not in str(filas)

"""Spec 025, T18: variantes, criterio por sorteo, sorteos con semilla, costo y elección."""
from __future__ import annotations

import random
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import escalera_optima as eo

SEMILLAS = (3, 17, 41, 88)
PERFIL = {
    'escalera': {'cumplimiento': 0.95, 'sorteos': 200, 'semilla': 7, 'tolerancia_pu': 0.005,
                 'tolerancia_carga_pct': 1.0, 'max_variantes': 400,
                 'migrar_desde_kv': 10.0, 'migrar_a_kv': 22.9,
                 'regulador_min_km': 0},     # estas redes sorteadas son cortas; 042:RF-49 tiene sus pruebas
    'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
    'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100},
}
P = eo.parametros(PERFIL)
#: 025:RF-44: el regulador entra por defecto; un perfil puede quitarlo (``escalera.con_regulador``).
P_REG = P
P_SIN_REG = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'con_regulador': False}})


def _troncal(rng, n=None, corriente=None):
    n = n or rng.randint(4, 12)
    i0 = corriente or rng.uniform(150, 400)
    # 042:RF-128: con sus barras, donde va el banco (en la troncal, no en la barra de la carga).
    return [{'nombre': f'T{i}', 'largo_m': rng.uniform(100, 900), 'corriente_a': i0 * (1 - i / (n + 1)),
             'desde': f'TB{i}', 'hasta': f'TB{i + 1}'} for i in range(n)]


def _tipos(kv):
    return [{'nombre': f'AAAC_{s}', 'clase': 'TypLne', 'origen': 'proyecto',
             'datos': {'uline': kv, 'sline': s / 1000, 'cohl_': 1}} for s in (150, 300, 450, 700)]


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_variantes_en_el_orden_de_la_escalera_y_combinadas(semilla):
    """025:RF-44, 025:RF-49 — bancos, regulador, terna y sección, en ese orden, varias de cada
    una y sus combinaciones; bancos solo en barras que existen sin la carga."""
    rng = random.Random(semilla)
    kv = rng.choice([10.0, 22.9])
    troncal = _troncal(rng)
    cargas = [{'barra': 'B_EXISTE', 'existe': True, 'indice_troncal': len(troncal) - 1},
              {'barra': 'NODE_T_X', 'existe': False, 'indice_troncal': len(troncal) // 2}]
    vs, avisos = eo.variantes('F1', kv, troncal, cargas, _tipos(kv), P_REG, banco_kvar=450)
    solas = [v for v in vs if len(v.escalones) == 1 and not v.caminos]       # 098:RF-31: las de varios caminos, aparte
    orden = [v.escalones[0] for v in solas]
    assert orden == sorted(orden, key=eo.ORDEN.index) and set(orden) == set(eo.ORDEN)
    assert sum(e == 'terna' for e in orden) == 2 and sum(e == 'bancos' for e in orden) == 2
    assert any(len(v.escalones) == 2 for v in vs)
    for v in vs:
        for o in v.obras:
            assert o['casos'] == ['Con proyecto'] and o['alimentador'] == 'F1'
            if o['clase'] == 'condensador':
                # 042:RF-128: en la troncal, nunca en la barra de la carga.
                assert o['barra'] != 'B_EXISTE' and o['barra'] in {x['hasta'] for x in troncal}


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_regulador_antes_de_la_caida_y_con_la_corriente_del_tramo(semilla):
    """025:RF-60, 025:RF-59 — el regulador va en tramos antes del primero fuera de límites,
    con la unidad de catálogo más chica que lleva su corriente; la consigna es el centro de
    la banda del perfil."""
    rng = random.Random(semilla)
    troncal = _troncal(rng, n=10, corriente=rng.uniform(150, 450))
    fuera = rng.randint(3, 9)
    vs, _ = eo.variantes('F1', 22.9, troncal, [{'barra': 'B', 'existe': True, 'indice_troncal': 9}],
                         [], P_REG, banco_kvar=None, fuera_desde=fuera)
    regs = [o for v in vs if v.escalones == ('regulador',) for o in v.obras]
    assert regs and len(regs) <= 3
    por_nombre = {t['nombre']: (i, t) for i, t in enumerate(troncal)}
    for o in regs:
        i, t = por_nombre[o['tramo']]
        assert i < fuera
        corriente = int(o['tipo']['nombre'].split('_')[-1].rstrip('A'))
        assert corriente >= t['corriente_a'] and o['consigna_pu'] == pytest.approx(1.0)
        assert o['tipo']['proyecto'] == eo.BIBLIOTECA_TIPOS


def test_regulador_sin_corriente_admisible_se_dice():
    """025:RF-60 — si ningún tramo lleva una corriente que admita un regulador, se dice."""
    troncal = [{'nombre': 'T0', 'largo_m': 100, 'corriente_a': 900}]
    vs, avisos = eo.variantes('F1', 22.9, troncal, [], [], P_REG, banco_kvar=None)
    assert not any(v.escalones == ('regulador',) for v in vs)
    assert any('regulador' in a for a in avisos)


def _flujo(u, carga, converge=True):
    return {'converge': converge, 'u': u, 'carga': carga}


def test_087_rf96_transformadores_iguales_en_paralelo_se_cambian_cada_uno():
    """087:RF-96 — PA217 de Pisco (2026-12-12): TR_SE30642 y TR_SE30642-2 al 102,5 % quedaban sin obra («no se sabe
    cuál cambiar»). Iguales en paralelo, cada uno se cambia por la ficha de su parte; distintos, sigue sin obra."""
    trs = [{'transformador': 'TR_SE30642', 'kva': 250.0, 'unidades': 1, 'kv_at': 10.0},
           {'transformador': 'TR_SE30642-2', 'kva': 250.0, 'unidades': 1, 'kv_at': 10.0}]
    x = {'sed': 'SE30642', 'carga_pct': 102.5, 'kva_carga': 512.5, 'transformadores': trs,
         'propuesta': {'kva': 400.0, 'unidades': 1, 'por_unidad': 2, 'tipo_nuevo': 'T400'}}
    obras = eo.obras_transformador('PA217', [x])
    assert [o['transformador'] for o in obras] == ['TR_SE30642', 'TR_SE30642-2']
    assert all(o['kva'] == 400.0 and o['kva_carga'] == 256.2 for o in obras)
    assert eo.mva_de_transformadores(obras) == 0.8
    avisos = []
    sin = {**x, 'propuesta': {'kva': 400.0, 'unidades': 1}}
    assert eo.obras_transformador('PA217', [sin], avisos) == [] and avisos


def test_042_rf171_consigna_de_cabecera_cuando_la_fuente_pasa_el_maximo():
    """042:RF-171 — AL209 de Pisco (2026-12-12): la barra de la SET medida a 1,0585 p.u. en su máxima; ninguna obra de
    media la baja (RF-162) y el cierre lo daba fuera de norma. La consigna de cabecera (019:RF-12) va primera, sin
    inversión; con la fuente dentro del máximo no se propone."""
    avisos = []
    v = eo.variante_de_consigna('F1', 1.0585, P, avisos)
    assert v is not None and v.escalones == ('consigna',) and v.cantidades == {}
    assert v.obras == [{'clase': 'consigna', 'alimentador': 'F1', 'casos': [eo.CON_PROYECTO],
                        'consigna_pu': round(P.tension_max_pu - 2 * P.tolerancia_pu, 3)}]
    assert P.tension_min_pu <= v.obras[0]['consigna_pu'] < P.tension_max_pu and avisos
    assert eo.variante_de_consigna('F1', P.tension_max_pu, P, []) is None
    assert eo.variante_de_consigna('F1', None, P, []) is None
    assert eo.escalon(v.escalones) == -1 and eo.plazo_de(v.escalones) == 'corto'


def test_098_rf60_el_sin_cargas_nuevas_se_juzga_con_la_norma():
    """098:RF-60 — Pisco (2026-12-12): AL106, sin cargas nuevas y con SEC_1091_308162 al 106 %, salía «ya cumple»
    de su escalera: contra «Sin proyecto», que es la misma red, todo lo que viola «ya estaba». Con ``absoluto`` lo que
    sigue fuera de la norma no cumple; la sobretensión que ya trae la barra de la SET sigue aparte (042:RF-162)."""
    sin = _flujo({'A': 0.97, 'B': 0.90}, {'SEC_1': 105.6})
    misma = _flujo({'A': 0.97, 'B': 0.90}, {'SEC_1': 105.6})
    assert eo.cumple(sin, misma, [], P) == (True, [])
    ok, motivos = eo.cumple(sin, misma, [], P, absoluto=True)
    assert not ok and any('SEC_1 sigue sobre su límite' in m for m in motivos)
    assert any('B sigue bajo el límite' in m for m in motivos)
    corregida = _flujo({'A': 0.97, 'B': 0.96}, {'SEC_1': 70.0})
    assert eo.cumple(sin, corregida, [], P, absoluto=True) == (True, [])
    alta = _flujo({'A': 1.058}, {})
    assert eo.cumple(alta, _flujo({'A': 1.058}, {}), [], P, absoluto=True) == (True, [])


def test_cumple_no_empeorar_y_tension_de_las_cargas():
    """025:RF-50 — converge, cada carga nueva entre los límites y nada peor que «Sin proyecto»:
    lo que estaba dentro sigue dentro y lo que estaba fuera no empeora más que la tolerancia."""
    sin = _flujo({'A': 0.97, 'B': 0.90, 'C': 0.92}, {'L1': 80, 'L2': 130})
    bien = _flujo({'A': 0.96, 'B': 0.897, 'C': 0.95, 'N': 0.96}, {'L1': 99, 'L2': 130.5, 'LN': 50})
    assert eo.cumple(sin, bien, ['N'], P) == (True, [])
    for con, pista in ((_flujo({'A': 0.94}, {}), 'sale de los límites'),
                       (_flujo({'B': 0.89}, {}), 'baja más'),
                       (_flujo({'N': 0.93}, {}), 'carga nueva'),
                       (_flujo({}, {'L1': 101}), 'pasa al'),
                       (_flujo({}, {'L2': 135}), 'se carga más'),
                       (_flujo({}, {}, converge=False), 'no converge')):
        ok, motivos = eo.cumple(sin, con, ['N'], P)
        assert not ok and any(pista in m for m in motivos), (pista, motivos)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_sorteos_de_la_curva_con_semilla(semilla):
    """025:RF-51, 025:RF-58 — instantes de la curva del año comunes a todos los alimentadores,
    cada uno con su potencia entre su máxima; con la misma semilla, los mismos."""
    rng = random.Random(semilla)
    maximas = {'F1': 8000.0, 'F2': 4000.0}
    curva = [(f'2025-01-{d:02d} {h:02d}:00', {'F1': rng.uniform(2000, 8000), 'F2': rng.uniform(1000, 4000)})
             for d in range(1, 29) for h in range(24)]
    curva.append(('2025-02-01 00:00', {'F1': 5000.0}))                    # falta F2: no cuenta
    a = eo.sorteos(curva, maximas, 200, semilla)
    assert a == eo.sorteos(curva, maximas, 200, semilla) and len(a) == 200
    assert all(set(s['factores']) == {'F1', 'F2'} and 0 < s['factores']['F1'] <= 1 for s in a)
    assert a != eo.sorteos(curva, maximas, 200, semilla + 1)
    with pytest.raises(eo.EscaleraError, match='no se puede sortear'):
        eo.sorteos([('t', {'F1': 1.0})], maximas, 10, 1)


COSTOS = {'bancos': {'costo_unitario': 9000, 'unidad': 'Und'},
          'reguladores': {'costo_unitario': 60000, 'unidad': 'Und'},
          'nueva_terna': {'costo_unitario': 40000, 'unidad': 'km'},
          'cambio_seccion': {'costo_unitario': 30, 'unidad': 'm'}}


def test_costo_con_el_capex_y_el_art_14():
    """025:RF-53 — inversión con los costos unitarios del CAPEX (km o m) y costo anual con la
    anualidad del perfil; sin COyM ni precio de pérdidas, lo dice."""
    v = eo.Variante('x', ('terna', 'seccion'), [], {'terna': 2.0, 'seccion': 1.5})
    c = eo.costo(v, COSTOS, P, perdidas_kw=100, factor_perdidas=0.4)
    assert c['inversion'] == pytest.approx(2 * 40000 + 1500 * 30)
    assert c['costo_anual'] == pytest.approx(c['anualidad']) and len(c['avisos']) == 2
    con_todo = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'precio_perdidas_kwh': 0.1,
                                                     'precio_perdidas_kw_mes': 22, 'coym_pct_anual': 2}})
    c2 = eo.costo(v, COSTOS, con_todo, perdidas_kw=100, factor_perdidas=0.4)
    assert c2['costo_anual'] == pytest.approx(c['anualidad'] + 0.02 * c['inversion']
                                              + 100 * 0.4 * 8760 * 0.1 + 100 * 12 * 22)
    assert c2['avisos'] == []


def test_falta_un_dato_se_dice_y_no_se_supone():
    """025:RF-57 — sin la fracción, la tasa o el costo de una alternativa, se dice cuál."""
    with pytest.raises(eo.EscaleraError, match='escalera.cumplimiento.*planificacion.tasa_regulada'):
        eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'cumplimiento': None},
                       'planificacion': {'vida_util_anios': 30}})
    with pytest.raises(eo.EscaleraError, match='reguladores'):
        eo.costo(eo.Variante('r', ('regulador',), [], {'regulador': 1}), {}, P,
                 perdidas_kw=None, factor_perdidas=None)


def _evaluada(nombre, maxima, fraccion, costo_anual):
    return {'nombre': nombre, 'maxima': maxima, 'fraccion': fraccion,
            'costo': {'costo_anual': costo_anual}, 'motivos': [] if maxima else ['no converge']}


def test_elige_la_de_menor_costo_entre_las_que_cumplen():
    """025:RF-53, 025:RF-55, 025:RF-52b — gana la más barata de las que cumplen con la máxima y
    en el 95 % de los sorteos; cada otra dice por qué no."""
    r = eo.elegir([_evaluada('cara', True, 1.0, 900), _evaluada('barata', True, 0.97, 300),
                   _evaluada('poca', True, 0.80, 100), _evaluada('mala', False, None, 50)], P)
    assert r['elegida'] == 'barata' and r['mas_cercana'] is None
    motivos = {t['nombre']: t['motivo'] for t in r['tabla']}
    assert 'cuesta más' in motivos['cara'] and '80 %' in motivos['poca']
    assert 'no cumple con la máxima' in motivos['mala'] and motivos['barata'] == ''


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_primero_bancos_luego_seccion_luego_terna(semilla):
    """063:RF-21, 063:RF-22 — <sitio> en <código> (2026-11-01): 128 m de conductor salen más baratos que
    los bancos, pero si los bancos ya dejan la red en norma, se quedan los bancos; solo se sube de
    escalón si el anterior no cumple, y dentro del escalón gana la más barata."""
    rng = random.Random(semilla)
    assert eo.ORDEN[:3] == ('bancos', 'seccion', 'terna')
    for _ in range(50):
        precio = {e: rng.uniform(10, 1000) for e in ('b1', 'b2', 't', 'bs')}
        bancos = [dict(_evaluada('b1', True, 1.0, precio['b1']), escalones=('bancos',)),
                  dict(_evaluada('b2', True, 1.0, precio['b2']), escalones=('bancos',))]
        seccion = dict(_evaluada('s', True, 1.0, min(precio.values()) / 2), escalones=('seccion',))
        terna = dict(_evaluada('t', True, 1.0, precio['t']), escalones=('terna',))
        mixta = dict(_evaluada('bs', True, 1.0, precio['bs']), escalones=('bancos', 'seccion'))
        r = eo.elegir(bancos + [seccion, terna, mixta], P)
        assert r['elegida'] == min(('b1', 'b2'), key=precio.get), semilla
        motivos = {t['nombre']: t['motivo'] for t in r['tabla']}
        assert 'no hace falta' in motivos['s'] and 'no hace falta' in motivos['t']
        sin_bancos = [dict(b, maxima=False, motivos=['0,93 p.u.']) for b in bancos]
        r = eo.elegir(sin_bancos + [seccion, terna, mixta], P)
        assert r['elegida'] == 's', semilla              # la sección sola es la más barata del escalón
    assert eo.rango(()) < eo.rango(('bancos',)) < eo.rango(('seccion',)) < eo.rango(('terna',))
    assert eo.rango(('bancos', 'terna')) == eo.rango(('terna',))


def test_ninguna_cumple_dice_la_mas_cercana():
    """025:RF-56 — si ninguna cumple (ni con la máxima, 063:RF-33), no se elige ninguna y se dice
    la que más se acerca."""
    r = eo.elegir([_evaluada('a', False, 0.5, 1), _evaluada('b', False, 0.9, 2),
                   _evaluada('c', False, None, 0)], P)
    assert r['elegida'] is None and r['mas_cercana'] == 'b'


def test_precios_de_perdidas_a_la_moneda_de_trabajo():
    """025:RF-67, 025:RF-68 — los precios de pérdidas, publicados en soles, pasan a dólares con
    el tipo de cambio que da el operador, no el perfil; sin él, se dice que falta."""
    esc = {**PERFIL['escalera'], 'moneda': 'USD', 'moneda_precios_perdidas': 'PEN',
           'precio_perdidas_kwh': 0.1443, 'precio_perdidas_kw_mes': 22.06,
           'tipo_cambio_precios_perdidas': 9.99}                       # del perfil: no cuenta
    p = eo.parametros({**PERFIL, 'escalera': esc}, tipo_cambio=3.495)
    assert p.moneda == 'USD' and p.precio_perdidas_kwh == pytest.approx(0.1443 / 3.495)
    assert p.precio_perdidas_kw_mes == pytest.approx(22.06 / 3.495)
    for tc in (None, 0):
        with pytest.raises(eo.EscaleraError, match='tipo de cambio'):
            eo.parametros({**PERFIL, 'escalera': esc}, tipo_cambio=tc)


def test_costos_que_el_libro_no_tiene_vienen_del_perfil_y_sin_ellos_no_se_elige():
    """025:RF-53, 025:RF-56, 025:RF-57 — bancos y reguladores sin costo en el CAPEX: los da el
    perfil si los tiene; sin ninguno, la variante que cumple no se elige y dice por qué."""
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'escala_capex': 1,
                                               'costos_unitarios': {'bancos': 9000, 'reguladores': None}}})
    costos = eo.costos_de_alternativas({'nueva_terna': {'costo_unitario': 40000, 'unidad': 'km'}}, p)
    assert costos['bancos']['costo_unitario'] == 9000 and costos['bancos']['origen'] == 'perfil'
    assert 'reguladores' not in costos and costos['nueva_terna']['costo_unitario'] == 40000
    r = eo.elegir([{'nombre': 'reg', 'maxima': True, 'fraccion': 1.0, 'costo': None,
                    'sin_costo': 'el libro CAPEX no tiene costo de «reguladores»'},
                   {'nombre': 'terna', 'maxima': True, 'fraccion': 0.99, 'costo': {'costo_anual': 5.0}}], p)
    assert r['elegida'] == 'terna'
    assert 'sin costo' in next(t['motivo'] for t in r['tabla'] if t['nombre'] == 'reg')


def test_el_libro_capex_pasa_a_la_moneda_de_trabajo_con_su_escala():
    """025:RF-77 — un libro en miles (kUSD) se multiplica por la escala del perfil; los costos del
    perfil no se tocan; sin escala, con costos en el libro, se dice y no se costea."""
    libro = {'nueva_terna': {'costo_unitario': 60.9, 'unidad': 'KM'}}
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'escala_capex': 1000,
                                               'costos_unitarios': {'bancos': 8000}}})
    costos = eo.costos_de_alternativas(libro, p)
    assert costos['nueva_terna']['costo_unitario'] == pytest.approx(60900)
    assert costos['bancos']['costo_unitario'] == 8000
    sin = eo.parametros({**PERFIL, 'escalera': {k: v for k, v in PERFIL['escalera'].items() if k != 'escala_capex'}})
    with pytest.raises(eo.EscaleraError, match='escala_capex'):
        eo.costos_de_alternativas(libro, sin)
    # 042:RF-54; 087:RF-37: y el km de alimentador nuevo, deducido del cambio de tensión, por confirmar.
    # 098:RF-35: y la sección y la terna, del km del cambio de nivel, por confirmar.
    # 087:RF-85: y el cambio de transformador de SED, del MVA del elevador, por confirmar.
    assert set(eo.costos_de_alternativas({}, sin)) == set(eo.COSTOS_NIVEL_DE_REFERENCIA) | {'nuevo_alimentador', 'cambio_seccion',
                                                                                           'nueva_terna', 'cambio_transformador',
                                                                                           'transformador_set'}


def test_sin_regulador_salvo_que_el_perfil_lo_pida():
    """063:RF-26 (aclaración), 025:RF-44 — por defecto el regulador entra, al final del orden; un
    perfil con ``escalera.con_regulador: false`` lo quita."""
    rng = random.Random(SEMILLAS[0])
    troncal = _troncal(rng, n=10, corriente=300.0)
    carga = [{'barra': 'B', 'existe': True, 'indice_troncal': 9}]
    sin, _ = eo.variantes('F1', 22.9, troncal, carga, _tipos(22.9), P_SIN_REG, banco_kvar=450, fuera_desde=4)
    con, _ = eo.variantes('F1', 22.9, troncal, carga, _tipos(22.9), P, banco_kvar=450, fuera_desde=4)
    assert not any('regulador' in v.escalones for v in sin)
    assert any('regulador' in v.escalones for v in con)
    assert any(v.escalones == ('bancos',) for v in sin)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_la_seccion_sube_de_una_en_una(semilla):
    """063:RF-27 — SM298 (2026-11-01): el cambio de sección no salta a la mayor; las variantes de
    sección van de la menor apta a la mayor, todas, y si cumplen varias se queda la menor."""
    rng = random.Random(semilla)
    kv = rng.choice([10.0, 22.9])
    troncal = _troncal(rng)
    carga = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    tipos = _tipos(kv)
    vs, _ = eo.variantes('F1', kv, troncal, carga, tipos, P, banco_kvar=None)
    # 042:RF-197: las escalonadas (dos obras, mayor y menor) van aparte; aquí, las de una sección para todo el camino.
    secciones = [v for v in vs if v.escalones == ('seccion',) and len(v.obras) == 1]
    nombres = [v.obras[0]['tipo']['nombre'] for v in secciones]
    # 042:RF-117: los aptos llevan la corriente con el margen de seguridad de las obras.
    aptos = [t['nombre'] for t in eo.conductores_aptos(tipos, kv, max(float(t['corriente_a']) for t in troncal),
                                                         P.factor_seguridad_obras)]
    assert nombres == aptos and len(nombres) == len(set(nombres)), semilla
    evaluadas = [{'nombre': v.nombre, 'maxima': True, 'fraccion': 1.0, 'escalones': v.escalones,
                  'costo': {'costo_anual': 100.0 * (i + 1)}, 'motivos': []} for i, v in enumerate(secciones)]
    if evaluadas:
        assert eo.elegir(evaluadas, P)['elegida'] == secciones[0].nombre


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_la_seccion_solo_cambia_los_tramos_mas_delgados(semilla):
    """063:RF-30 — SM298 (2026-11-01): «sección CU 50 mm²» reemplazaba los 10,32 km y bajaba casi
    toda la troncal; ahora cada conductor solo cambia los tramos de menor corriente nominal, y
    no se propone si no mejora ninguno."""
    rng = random.Random(semilla)
    kv = 22.9
    troncal = _troncal(rng)
    tipos = _tipos(kv)
    aptos = eo.conductores_aptos(tipos, kv, max(float(t['corriente_a']) for t in troncal))
    if not aptos:
        pytest.skip('sin conductor apto en el sorteo')
    inoms = sorted({float(t['datos']['sline']) * 1000 for t in aptos})
    for t in troncal:
        t['inom_a'] = rng.choice([inoms[0] / 2, inoms[-1] * 2])         # delgado o más grueso que todos
    carga = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    vs, _ = eo.variantes('F1', kv, troncal, carga, tipos, P, banco_kvar=None)
    delgados = {t['nombre'] for t in troncal if t['inom_a'] < inoms[0]}
    for v in (v for v in vs if v.escalones == ('seccion',)):
        # 042:RF-197: una escalonada reparte los mismos tramos entre su mayor y su menor, sin repetir ninguno.
        partes = [o['tramos'] for o in v.obras]
        assert set().union(*map(set, partes)) == delgados, semilla
        assert sum(map(len, partes)) == len(set().union(*map(set, partes))), semilla
    if not delgados:
        assert not any(v.escalones == ('seccion',) for v in vs)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_obras_sobre_el_camino_electrico_de_la_carga(semilla):
    """063:RF-32 — <sitio> en <código> (2026-11-01) colgaba de un ramal a 17 km, no de la troncal más
    larga: el camino se busca por la red, y sección y terna van sobre él; la sección solo cambia
    sus tramos más delgados y que pueda llevar."""
    rng = random.Random(semilla)
    n = rng.randint(6, 40)
    red = [{'nombre': f'L{i}', 'desde': f'B{rng.randrange(i)}' if i else 'CAB', 'hasta': f'B{i}',
            'largo_m': rng.uniform(10, 900), 'corriente_a': rng.uniform(5, 80),
            'inom_a': rng.choice([106.0, 140.0, 340.0])} for i in range(n)]
    destino = f'B{n - 1}'
    camino = eo.camino_electrico(red, 'CAB', destino)
    assert camino and camino[0]['desde'] == 'CAB' and camino[-1]['hasta'] == destino, semilla
    assert all(a['hasta'] == b['desde'] for a, b in zip(camino, camino[1:])), semilla
    assert eo.camino_electrico(red, 'CAB', 'NO_EXISTE') == []
    carga = [{'barra': destino, 'existe': True, 'indice_troncal': None, 'camino': camino}]
    vs, _ = eo.variantes('F1', 22.9, [], carga, _tipos(22.9), P, banco_kvar=450)
    nombres_camino = {t['nombre'] for t in camino}
    for v in vs:
        for o in v.obras:
            if o['clase'] in ('terna', 'seccion'):
                assert set(o['tramos']) <= nombres_camino, semilla
            if o['clase'] == 'seccion':
                nueva = next(float(t['datos']['sline']) * 1000 for t in _tipos(22.9)
                             if t['nombre'] == o['tipo']['nombre'])
                assert all(next(t for t in camino if t['nombre'] == n_)['inom_a'] < nueva for n_ in o['tramos'])
    assert any(o['clase'] == 'terna' for v in vs for o in v.obras), semilla


def test_con_solucion_en_la_maxima_no_se_pasa_a_otras_obras():
    """063:RF-33 — SM298 (2026-11-01): banco + AA 120 mm² cumplía con la máxima y los sorteos daban
    94,5 %; se elige la primera por prioridad, se avisa, y no se sigue a la terna ni a la SET nueva."""
    tabla = [dict(_evaluada('banco+seccion', True, 0.945, 500.0), escalones=('bancos', 'seccion')),
             dict(_evaluada('terna', True, 0.945, 300.0), escalones=('terna',)),
             dict(_evaluada('banco', False, None, 50.0), escalones=('bancos',))]
    r = eo.elegir(tabla, P)
    # 098:RF-45: el escalón de la sección («sección + bancos») va antes que el de la terna, aunque cueste más.
    assert r['elegida'] == 'banco+seccion' and r['sin_confirmar_sorteos'] is True
    assert 'hay que revisar los sorteos' in next(t['motivo'] for t in r['tabla'] if t['nombre'] == 'banco+seccion')
    sin_maxima = eo.elegir([_evaluada('a', False, None, 10.0)], P)
    assert sin_maxima['elegida'] is None and 'sin_confirmar_sorteos' not in sin_maxima


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_cada_obra_dice_su_nodo_de_mt_o_sus_nodos_de_inicio_y_fin(semilla):
    """063:RF-31 — el banco dice el nodo de MT donde va; la sección y la terna, cada tramo con su
    nodo de inicio y su nodo final, y la obra entera desde el primero hasta el último, en orden
    de la cabecera a la carga (SM298, 2026-11-01: el informe no decía dónde iba cada obra)."""
    rng = random.Random(semilla)
    n = rng.randint(4, 30)
    red = [{'nombre': f'L{i}', 'desde': f'B{i - 1}' if i else 'CAB', 'hasta': f'B{i}',
            'largo_m': rng.uniform(10, 900), 'corriente_a': rng.uniform(5, 60),
            'inom_a': rng.choice([106.0, 140.0])} for i in range(n)]
    destino = f'B{n - 1}'
    camino = eo.camino_electrico(red, 'CAB', destino)
    carga = [{'barra': destino, 'existe': True, 'indice_troncal': None, 'camino': camino,
              'banco_en': f'B{n - 2}' if n > 1 else 'CAB'}]
    vs, _ = eo.variantes('F1', 22.9, [], carga, _tipos(22.9), P, banco_kvar=450)
    vistas = set()
    for v in vs:
        for o in v.obras:
            texto = eo.ubicacion(o)
            vistas.add(o['clase'])
            if o['clase'] == 'condensador':
                assert f"nodo de MT {o['barra']}" in texto, semilla
            elif o['clase'] in ('seccion', 'terna'):
                nodos = o['nodos']
                assert [x['tramo'] for x in nodos] == o['tramos'], semilla
                assert all(x['desde'] and x['hasta'] for x in nodos), semilla
                assert f"desde el nodo {nodos[0]['desde']} hasta el nodo {nodos[-1]['hasta']}" in texto
                assert nodos[-1]['hasta'] == destino or o['clase'] == 'seccion', semilla
    assert {'terna'} <= vistas, semilla


def test_solo_secciones_normalizadas_y_una_por_codigo():
    """042:RF-27 — Pisco: se probaban AA095, AA150 y CU070, cada uno dos veces; ahora solo los normalizados, el de ficha."""
    from convertersmartgrid.aplicacion.escalera_optima import normalizados

    tipos = [{'nombre': n, 'datos': {'uline': 22.9}} for n in
             ('AA09503D_22_9kV', 'AA12003D_22_9kV', 'AA12003D_22_9kV_FICHA', 'CU07003D_22_9kV', 'AA05003D_22_9kV')]
    nombres = sorted(t['nombre'] for t in normalizados(tipos, ('AA05003D', 'AA12003D', 'AA24003D', 'N212003D')))
    assert nombres == ['AA05003D_22_9kV', 'AA12003D_22_9kV_FICHA']
    assert len(normalizados(tipos, ())) == 5


def test_el_planeamiento_limita_al_80_por_ciento():
    """042:RF-28, RF-107 — con `cargabilidad_planeamiento_pct` el 80 % juzga la definitiva de largo plazo; la de corto
    plazo va con el de los estudios."""
    from convertersmartgrid.aplicacion import escalera_optima as eo

    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'cargabilidad_planeamiento_pct': 80, 'secciones_normalizadas': ['AA12003D']},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}
    p = eo.parametros(perfil)
    assert p.cargabilidad_largo_plazo_pct == 80 and p.secciones == ('AA12003D',)
    medida = {'converge': True, 'u': {}, 'carga': {'L1': 85.0}}
    assert not eo.definitiva(medida, p, largo_plazo=True)[0]
    ok, motivos = eo.cumple({'converge': True, 'u': {}, 'carga': {'L1': 50.0}},
                            {'converge': True, 'u': {}, 'carga': {'L1': 105.0}}, [], p)
    assert not ok and 'L1' in motivos[0]


def test_042_rf107_la_de_corto_plazo_carga_hasta_el_limite_de_los_estudios():
    """042:RF-107 — Pisco (2026-11-25): la obra de un alimentador «no cubría» por un tramo al 80 % en el año 5; el
    usuario: «no cubre al corto plazo, se debe considerar al 100 %». El 80 % queda para la definitiva."""
    from convertersmartgrid.aplicacion import escalera_optima as eo

    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'cargabilidad_planeamiento_pct': 80},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}
    p = eo.parametros(perfil)
    assert p.cargabilidad_max_pct == 100 and getattr(p, 'cargabilidad_largo_plazo_pct', None) == 80
    al_80 = {'converge': True, 'u': {}, 'carga': {'SEC_1': 80.4}}
    assert eo.definitiva(al_80, p) == (True, [])                       # corto plazo y año en que vuelven los problemas
    assert eo.definitiva(al_80, p, largo_plazo=True)[0] is False       # la definitiva, con el de planeamiento
    assert eo.cumple({'converge': True, 'u': {}, 'carga': {'SEC_1': 50.0}}, al_80, [], p)[0]
    # Sin límite de planeamiento, los dos son el de los estudios.
    sin = eo.parametros({**perfil, 'escalera': {k: v for k, v in perfil['escalera'].items()
                                                 if k != 'cargabilidad_planeamiento_pct'}})
    assert sin.cargabilidad_max_pct == sin.cargabilidad_largo_plazo_pct == 100


def test_el_240_sale_de_su_ficha_y_va_en_doble_terna():
    """042:RF-30 — Pisco: sin tipo AL 240 en la red nunca se probó; ahora se crea de su ficha y la escalera
    propone «sección + terna» solo en el mismo camino, antes que las demás combinaciones."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion.catalog import filas_de_conductores, tipo_de_ficha

    t = tipo_de_ficha('AA24003D', 22.9, filas_de_conductores())
    assert t['nombre'] == 'AA24003D_22_9kV_FICHA' and t['datos']['cohl_'] == 1
    assert 0.13 < t['datos']['rline'] < 0.15 and 500 < t['datos']['sline'] * 1000 < 600
    assert tipo_de_ficha('N212003D', 10, filas_de_conductores())['datos']['cohl_'] == 0

    troncal = [{'nombre': f'L{i}', 'largo_m': 1000.0, 'corriente_a': 300.0, 'inom_a': 340.0} for i in range(3)]
    cargas = [{'barra': 'B2', 'existe': False, 'indice_troncal': 2}, {'barra': 'B1', 'existe': False, 'indice_troncal': 1}]
    tipo = {'nombre': t['nombre'], 'clase': 'TypLne', 'datos': t['datos'], 'origen': 'otro', 'proyecto': eo.BIBLIOTECA_TIPOS}
    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'max_variantes': 40, 'secciones_normalizadas': ['AA24003D']},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}
    vs, _av = eo.variantes('F', 22.9, troncal, cargas, [tipo], eo.parametros(perfil), banco_kvar=None)
    dobles = [v for v in vs if set(v.escalones) == {'seccion', 'terna'} and not v.caminos]   # 098:RF-31: aparte
    assert dobles
    for v in dobles:
        sec = next(o for o in v.obras if o['clase'] == 'seccion')
        ter = next(o for o in v.obras if o['clase'] == 'terna')
        assert set(sec['tramos']) <= set(ter['tramos'])
    solas = [v for v in vs if len(v.escalones) == 1 and not v.caminos]
    assert vs.index(dobles[0]) == len(solas), 'la doble terna va primero entre las combinaciones'


def test_en_linea_larga_el_regulador_no_queda_fuera_del_tope():
    """042:RF-35 — con el camino largo, sección + terna + regulador entran antes del tope; con el corto, no se añaden."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion.catalog import filas_de_conductores, tipo_de_ficha

    t = tipo_de_ficha('AA24003D', 22.9, filas_de_conductores())
    tipo = {'nombre': t['nombre'], 'clase': 'TypLne', 'datos': t['datos'], 'origen': 'otro', 'proyecto': eo.BIBLIOTECA_TIPOS}
    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'max_variantes': 12, 'consigna_regulador_pu': 1.0, 'secciones_normalizadas': ['AA24003D']},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}

    def de(largo_m):
        troncal = [{'nombre': f'L{i}', 'largo_m': largo_m, 'corriente_a': 100.0, 'inom_a': 340.0} for i in range(6)]
        return eo.variantes('F', 22.9, troncal, [{'barra': 'B', 'existe': False, 'indice_troncal': 5}], [tipo],
                            eo.parametros(perfil), banco_kvar=None)

    largas, avisos = de(4000.0)
    triple = [v for v in largas if {'seccion', 'terna', 'regulador'} == set(v.escalones)]
    assert triple and any('se plantean reguladores, también con la doble terna' in a for a in avisos)
    cortas, avisos_c = de(100.0)
    assert not [v for v in cortas if len(v.escalones) == 3] and not any('se plantean reguladores, también con la doble terna' in a for a in avisos_c)


def test_en_linea_larga_los_bancos_tambien_a_dos_tercios():
    """042:RF-37, 042:RF-128 — sin la impedancia ni la reactiva de la troncal, la barra existente a 2/3, nunca la que crea
    una carga nueva, también en línea corta: el banco va siempre en la troncal."""
    from convertersmartgrid.aplicacion import escalera_optima as eo

    tramos = [{'nombre': f'L{i}', 'largo_m': 3000.0, 'hasta': f'B{i}'} for i in range(5)]
    assert eo.nodo_a_dos_tercios(tramos) == 'B2'
    tramos[2]['hasta'] = 'NODE_T_CARGA'
    assert eo.nodo_a_dos_tercios(tramos) in ('B1', 'B3')
    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'max_variantes': 40, 'modulos_max': 2},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}
    cargas = [{'barra': 'NODE_T_X', 'existe': False, 'camino': tramos}]
    vs, _a = eo.variantes('F', 22.9, tramos, cargas, [], eo.parametros(perfil), banco_kvar=450.0)
    barras = {o['barra'] for v in vs for o in v.obras if o['clase'] == 'condensador'}
    assert barras and barras <= {'B1', 'B3'}, barras
    cortos = [{**t, 'largo_m': 100.0} for t in tramos]
    vs, _a = eo.variantes('F', 22.9, cortos, [{**cargas[0], 'camino': cortos}], [], eo.parametros(perfil), banco_kvar=450.0)
    barras = {o['barra'] for v in vs for o in v.obras if o['clase'] == 'condensador'}
    assert barras and 'NODE_T_CARGA' not in barras and 'NODE_T_X' not in barras


def test_las_obras_se_integran_de_tres_y_de_cuatro_sin_repetir():
    """042:RF-38 — bancos + sección + terna + regulador juntos, sección y terna en el mismo camino, ninguna repetida."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion.catalog import filas_de_conductores, tipo_de_ficha

    t = tipo_de_ficha('AA24003D', 22.9, filas_de_conductores())
    tipo = {'nombre': t['nombre'], 'clase': 'TypLne', 'datos': t['datos'], 'origen': 'otro', 'proyecto': eo.BIBLIOTECA_TIPOS}
    perfil = {'escalera': {'cumplimiento': 0.95, 'sorteos': 10, 'tolerancia_pu': 0.005, 'tolerancia_carga_pct': 1.0,
                           'max_variantes': 500, 'modulos_max': 2, 'secciones_normalizadas': ['AA24003D']},
              'planificacion': {'tasa_regulada': 0.12, 'vida_util_anios': 30, 'factor_seguridad_set': 1.0, 'crecimiento_demanda_anual': 0.03},
              'estudios': {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100}}
    troncal = [{'nombre': f'L{i}', 'largo_m': 4000.0, 'corriente_a': 100.0, 'inom_a': 340.0, 'hasta': f'TB{i}'}
               for i in range(6)]                                        # 042:RF-128: el banco va en una de sus barras
    cargas = [{'barra': 'B5', 'existe': True, 'indice_troncal': 5}, {'barra': 'B2', 'existe': True, 'indice_troncal': 2}]
    vs, _a = eo.variantes('F', 22.9, troncal, cargas, [tipo], eo.parametros(perfil), banco_kvar=450.0)
    assert len({v.nombre for v in vs}) == len(vs)
    assert [v for v in vs if set(v.escalones) == set(eo.ORDEN)]
    for v in (x for x in vs if not x.caminos):     # 098:RF-31: las de varios caminos juntan obras de caminos distintos
        sec = [o for o in v.obras if o['clase'] == 'seccion']
        ter = [o for o in v.obras if o['clase'] == 'terna']
        if sec and ter:
            assert set(sec[0]['tramos']) <= set(ter[0]['tramos'])


def test_otra_empresa_sin_perfil_y_otra_tension_tiene_todas_las_obras():
    """042:RF-39, 042:RF-40 — sin perfil y a 13,8 kV: bancos, sección, terna y regulador; lo supuesto se dice y lo propio no se pisa."""
    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.aplicacion import set_nueva as sn
    from convertersmartgrid.aplicacion.catalog import filas_de_conductores, tipo_de_ficha
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento, perfil_de_referencia

    _, avisos = completar_planeamiento({})
    assert avisos and 'Supuestos técnicos de referencia, el perfil no los da' in avisos[0]
    # 086:RF-174: la otra empresa hereda el perfil de referencia, genérico; los criterios ya no están en el código.
    referencia = perfil_de_referencia()
    perfil = completar_planeamiento(referencia)[0]
    SECCIONES_DE_REFERENCIA = referencia['escalera']['secciones_normalizadas']
    BANCOS_KVAR_DE_REFERENCIA = {float(kv): kvar for kv, kvar in referencia['calibracion']['bancos_kvar_por_tension'].items()}
    p = eo.parametros(perfil)
    assert p.tension_min_pu == 0.95 and sn.parametros(perfil).anios == 5
    assert completar_planeamiento({'estudios': {'tension_min_pu': 0.9}})[0]['estudios']['tension_min_pu'] == 0.9
    filas = filas_de_conductores()
    tipos = []
    for c in SECCIONES_DE_REFERENCIA:
        t = tipo_de_ficha(c, 13.8, filas)
        assert t['datos']['uline'] == 13.8
        tipos.append({'nombre': t['nombre'], 'clase': 'TypLne', 'datos': t['datos'], 'origen': 'proyecto', 'proyecto': ''})
    banco = min(BANCOS_KVAR_DE_REFERENCIA.items(), key=lambda par: abs(par[0] - 13.8))[1]
    troncal = [{'nombre': f'L{i}', 'largo_m': 4000.0, 'corriente_a': 60.0, 'inom_a': 100.0, 'hasta': f'TB{i}'}
               for i in range(6)]  # 042:RF-128: el banco va en una barra de su troncal
    vs, _a = eo.variantes('F', 13.8, troncal, [{'barra': 'B', 'existe': True, 'indice_troncal': 5}], tipos, p, banco_kvar=banco)
    assert {e for v in vs for e in v.escalones} == set(eo.ORDEN)


def test_sin_medicion_las_obras_se_evaluan_en_la_maxima():
    """042:RF-42 — sin ningún instante con todos medidos no hay error: un solo punto, la máxima, y se dice."""
    from convertersmartgrid.aplicacion import escalera_optima as eo

    lista, avisos = eo.sorteos_o_maxima([], {'F1': 100.0}, 200, 1)
    assert lista == [{'instante': 'máxima', 'factores': {}}] and 'las obras se evalúan solo en la máxima' in avisos[0]
    lista, avisos = eo.sorteos_o_maxima([('t', {'F1': 50.0})], {'F1': 100.0}, 3, 1)
    assert len(lista) == 3 and lista[0]['factores'] == {'F1': 0.5} and not avisos


def test_cada_variante_refuerza_los_tramos_sobrecargados_de_cualquier_ramal():
    """042:RF-43 — un ramal al 141 %: un refuerzo solo y cada variante con él; sin repetir lo que ya hace la variante."""
    import math

    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento

    perfil = completar_planeamiento({'escalera': {'cargabilidad_planeamiento_pct': 80, 'max_variantes': 500}})[0]
    troncal = [{'nombre': f'L{i}', 'largo_m': 1000.0, 'corriente_a': 50.0, 'inom_a': 340.0} for i in range(3)]
    ramal = {'nombre': 'R1', 'largo_m': 500.0, 'carga_pct': 141.0, 'nlnum': 1, 'inom_a': 100.0, 'desde': 'A', 'hasta': 'B'}
    cargas = [{'barra': 'B2', 'existe': True, 'indice_troncal': 2}]
    vs, avisos = eo.variantes('F', 22.9, troncal, cargas, [], eo.parametros(perfil), banco_kvar=450.0, sobrecargados=[ramal])
    assert any('cada variante los refuerza' in a for a in avisos)
    assert vs[0].nombre.startswith('refuerzo de 1 tramos') and vs[0].cantidades['terna'] == 0.5
    for v in vs:
        ternas = [o for o in v.obras if o['clase'] == 'terna' and 'R1' in o['tramos']]
        assert len(ternas) == 1, v.nombre
    # Al 200 % con un límite de 80 % hacen falta 2 ternas más; si la variante ya pone una, solo falta otra.
    doble = {**ramal, 'carga_pct': 200.0}
    p = eo.parametros(perfil)
    assert math.ceil(200.0 / 80.0) - 1 == 2
    assert eo._ternas_que_faltan(doble, eo.Variante('', (), [], {}), {}, p.cargabilidad_largo_plazo_pct) == 2
    con_terna = eo.Variante('t', ('terna',), [{'clase': 'terna', 'tramos': ['R1']}], {})
    assert eo._ternas_que_faltan(doble, con_terna, {}, p.cargabilidad_largo_plazo_pct) == 1
    # 042:RF-107: la de corto plazo, con el 100 % de los estudios, pide una terna menos.
    assert eo._ternas_que_faltan(doble, eo.Variante('', (), [], {}), {}, p.cargabilidad_max_pct) == 1
    # Un conductor nuevo cinco veces mayor ya lo resuelve: no se añade terna.
    con_seccion = eo.Variante('s', ('seccion',), [{'clase': 'seccion', 'tramos': ['R1'], 'tipo': {'nombre': 'G'}}], {})
    assert eo._ternas_que_faltan(doble, con_seccion, {'G': 500.0}, p.cargabilidad_max_pct) == 0
    # Sin sobrecargas las variantes no cambian.
    limpias, _a = eo.variantes('F', 22.9, troncal, cargas, [], eo.parametros(perfil), banco_kvar=450.0)
    assert not [v for v in limpias if 'refuerzo' in v.nombre]


def test_el_camino_pasa_por_los_acopladores_y_solo_las_lineas_llevan_obra():
    """042:RF-44 — Pisco: el camino se cortaba en cada maniobra; con ella pasa, y el acoplador no se refuerza."""
    red = [{'nombre': 'L1', 'desde': 'CAB', 'hasta': 'A', 'largo_m': 100.0},
           {'nombre': 'SW', 'desde': 'A', 'hasta': 'B', 'largo_m': 0.0, 'puente': True},
           {'nombre': 'L2', 'desde': 'B', 'hasta': 'C', 'largo_m': 200.0}]
    assert eo.camino_electrico(red[:1] + red[2:], 'CAB', 'C') == []
    camino = eo.camino_electrico(red, 'CAB', 'C')
    assert [t['nombre'] for t in camino] == ['L1', 'SW', 'L2']
    assert [t['nombre'] for t in eo.solo_lineas(camino)] == ['L1', 'L2']


def _camino_que_cae():
    tensiones = [0.99, 0.98, 0.97, 0.96, 0.94, 0.92]
    barras = ['CAB'] + [f'B{i}' for i in range(len(tensiones))]
    return [{'nombre': f'L{i}', 'desde': barras[i], 'hasta': barras[i + 1], 'largo_m': 2000.0, 'corriente_a': 100.0 - 5 * i,
             'u': {barras[i + 1]: u}} for i, u in enumerate(tensiones)]


def test_el_regulador_va_donde_cae_la_tension():
    """042:RF-47 — en el primer tramo fuera del límite y a mitad de la caída; sin caída, en ninguno; nunca el de la cabecera."""
    camino = _camino_que_cae()
    assert eo.puntos_de_regulador(camino, 0.95) == [3, 4]
    assert eo.puntos_de_regulador(camino, 0.90) == []
    assert eo.puntos_de_regulador(camino, 0.995) == [1]


def test_la_unidad_lleva_la_corriente_bajo_el_limite_de_planeamiento():
    """042:RF-47 — 85 A al 80 % piden 106 A: la unidad de 150 A; las variantes van sobre el camino de la carga."""
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento

    # 086:RF-178: el margen sin tasa, 1,25, lo completaba el código; ahora lo da el perfil.
    perfil = completar_planeamiento({'escalera': {'cargabilidad_planeamiento_pct': 80, 'max_variantes': 500, 'regulador_min_km': 0},
                                     'planificacion': {'factor_seguridad_set_sin_tasa': 1.25}})[0]
    p = eo.parametros(perfil)
    camino = _camino_que_cae()
    vs, _a = eo.variantes('F', 22.9, [], [{'barra': 'B5', 'existe': False, 'camino': camino}], [], p, banco_kvar=None)
    solas = [v for v in vs if v.escalones == ('regulador',)]
    assert {v.obras[0]['tramo'] for v in solas} == {'L3', 'L4'}
    en_l3 = next(v for v in solas if v.obras[0]['tramo'] == 'L3')
    assert en_l3.nombre == 'regulador 150 A en L3' and en_l3.obras[0]['tipo']['proyecto'] == eo.BIBLIOTECA_TIPOS


def _tramos_de(km_total, n=4):
    return [{'nombre': f'T{i}', 'largo_m': km_total * 1000 / n, 'corriente_a': 100.0, 'desde': f'B{i}', 'hasta': f'B{i + 1}',
             'tipo': 'X', 'inom_a': 300.0} for i in range(n)]


@pytest.mark.parametrize('km,hay', [(9.0, False), (15.0, False), (15.5, True)])
def test_el_regulador_solo_pasa_de_15_km(km, hay):
    """042:RF-49 — el regulador es un caso extremo: en 15 km justos todavía no se plantea, y queda dicho."""
    esc = {k: v for k, v in PERFIL['escalera'].items() if k != 'regulador_min_km'}
    p = eo.parametros({**PERFIL, 'escalera': esc})
    vs, avisos = eo.variantes('F1', 22.9, _tramos_de(km), [], [], p, banco_kvar=None, fuera_desde=1)
    assert any('regulador' in v.escalones for v in vs) is hay
    assert any('sin regulador: es para más de' in a for a in avisos) is not hay


def test_el_largo_del_regulador_lo_da_el_perfil():
    """042:RF-49 — otra empresa puede poner su propio largo."""
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'regulador_min_km': 5}})
    vs, _ = eo.variantes('F1', 22.9, _tramos_de(9.0), [], [], p, banco_kvar=None, fuera_desde=1)
    assert any('regulador' in v.escalones for v in vs)


NIVEL = {'salida': 'B_22', 'nodo': 'N1', 'km': 12.0, 'seds': 40, 'compartida': True}


def test_a_10_kv_el_paso_a_22_9_va_solo_y_tras_la_transferencia():
    """042:RF-50, 042:RF-51 — con celda nueva en la barra de la SET; va solo y sin refuerzo. 098:RF-45: en el orden,
    tras los bancos, la sección, la terna y la transferencia."""
    vs, _ = eo.variantes('F1', 10.0, _tramos_de(5.0), [{'barra': 'B4', 'existe': True}], [], P, banco_kvar=300.0, nivel=NIVEL,
                         sobrecargados=[{'nombre': 'T1', 'largo_m': 10.0, 'corriente_a': 300.0, 'tipo': 'X', 'nlnum': 1, 'carga_pct': 120.0}])
    i = next(n for n, v in enumerate(vs) if 'nivel' in v.escalones)
    assert len([v for v in vs if 'nivel' in v.escalones]) == 1 and vs[i].escalones == ('nivel',)
    obra = vs[i].obras[0]
    assert (obra['clase'], obra['nodo'], obra['salida'], obra['kv_destino']) == ('migracion', 'N1', 'B_22', 22.9)
    assert len(vs[i].obras) == 1
    assert (eo.rango(('bancos',)) < eo.rango(('seccion',)) < eo.rango(('terna',)) < eo.rango(('transferencia',))
            < eo.rango(('nivel',)) < eo.rango(('regulador',)))


def test_a_22_9_kv_no_hay_paso_de_tension():
    """042:RF-50 — solo el alimentador a la tensión que se pasa."""
    vs, _ = eo.variantes('F1', 22.9, _tramos_de(5.0), [], [], P, banco_kvar=None, nivel=NIVEL)
    assert not [v for v in vs if 'nivel' in v.escalones]


def test_sin_barra_de_destino_ni_primer_nodo_sigue_a_la_set_nueva():
    """042:RF-53, 042:RF-178 — sin barra de destino y sin el primer nodo de la salida, lo dice y sigue la escalera."""
    for compartida in (False, True):
        solo = {'salida': '', 'nodo': '', 'km': 3.0, 'seds': 5, 'compartida': compartida}
        vs, avisos = eo.variantes('F1', 10.0, _tramos_de(5.0), [], [], P, banco_kvar=None, nivel=solo)
        assert not [v for v in vs if 'nivel' in v.escalones]
        assert any('primer nodo' in a and 'sigue la escalera hasta la SET nueva' in a for a in avisos)


def test_el_paso_de_tension_se_costea_aunque_el_libro_no_lo_traiga():
    """042:RF-54 — por km, SED y celda; del cambio de sección si lo hay, o de referencia, y marcado por confirmar."""
    v = next(v for v in eo.variantes('F1', 10.0, _tramos_de(5.0), [], [], P, banco_kvar=None, nivel=NIVEL)[0]
             if 'nivel' in v.escalones)
    costos = eo.costos_de_alternativas({}, P)
    assert 'por confirmar' in costos['cambio_tension']['origen'] and costos['celda']['unidad'] == 'Und'
    inversion = eo.costo(v, costos, P, perdidas_kw=0.0, factor_perdidas=None)['inversion']
    assert inversion == pytest.approx(12 * eo.COSTOS_NIVEL_DE_REFERENCIA['cambio_tension']
                                      + 40 * eo.COSTOS_NIVEL_DE_REFERENCIA['cambio_tension_sed']
                                      + eo.COSTOS_NIVEL_DE_REFERENCIA['celda'])
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'escala_capex': 1000}})
    con_libro = eo.costos_de_alternativas({'cambio_seccion': {'costo_unitario': 50.0, 'unidad': 'km'}}, p)
    assert con_libro['cambio_tension']['costo_unitario'] == 50000.0 and 'por confirmar' in con_libro['cambio_tension']['origen']


def _opcion(nombre, escalones, anual, fraccion=None, maxima=True):
    return {'nombre': nombre, 'escalones': escalones, 'maxima': maxima, 'fraccion': fraccion, 'motivos': [],
            'costo': {'costo_anual': anual, 'inversion': anual * 10}}


def test_hasta_3_alternativas_de_menor_a_mayor_costo_anual():
    """042:RF-55, 042:RF-56, 042:RF-58, 042:RF-135 — las 3 variantes más baratas que cumplen, aunque sean del mismo tipo
    de obra (usuario, 2026-12-02), de menor a mayor costo; 098:RF-45: se elige en el primer escalón que cumple (la
    sección), aunque el paso a 22,9 kV cueste menos."""
    d = eo.elegir([_opcion('sección', ('seccion',), 900.0, 1.0), _opcion('sección mayor', ('seccion',), 950.0),
                   _opcion('22,9 kV', ('nivel',), 700.0, 1.0), _opcion('terna', ('terna',), 1200.0),
                   _opcion('sección + terna', ('seccion', 'terna'), 1500.0), _opcion('no', ('terna',), 10.0, maxima=False)], P)
    assert d['elegida'] == 'sección'
    assert [(a['numero'], a['nombre']) for a in d['alternativas']] == [(1, '22,9 kV'), (2, 'sección'), (3, 'sección mayor')]
    assert [a['elegida'] for a in d['alternativas']] == [False, True, False]


def test_los_bancos_que_bastan_y_el_regulador_al_final_aunque_cuesten_otra_cosa():
    """042:RF-56 — bancos solos antes (063:RF-22), regulador solo si no hay otra (042:RF-49); la tabla sigue por costo."""
    d = eo.elegir([_opcion('sección', ('seccion',), 100.0, 1.0), _opcion('bancos', ('bancos',), 200.0, 1.0)], P)
    assert d['elegida'] == 'bancos' and [a['nombre'] for a in d['alternativas']] == ['sección', 'bancos']
    d = eo.elegir([_opcion('regulador', ('regulador',), 50.0, 1.0), _opcion('terna', ('terna',), 900.0, 1.0)], P)
    assert d['elegida'] == 'terna'
    assert eo.elegir([_opcion('regulador', ('regulador',), 50.0, 1.0)], P)['elegida'] == 'regulador'


def test_una_alternativa_que_los_sorteos_desmienten_no_se_presenta():
    """042:RF-57 — sin sortear sí se presenta y lo dice; con sorteos por debajo del criterio, no."""
    d = eo.elegir([_opcion('a', ('seccion',), 100.0, 0.5), _opcion('b', ('terna',), 200.0, 1.0), _opcion('c', ('nivel',), 300.0)], P)
    assert [a['nombre'] for a in d['alternativas']] == ['b', 'c'] and d['alternativas'][1]['fraccion'] is None


COMPARTIDA = {'salida': '', 'nodo': 'N1', 'km': 3.0, 'seds': 5, 'compartida': True}


def test_042_rf178_sin_barra_de_destino_transformador_nuevo_en_su_set():
    """042:RF-178 — la SET sin barra de 22,9 kV recibe un transformador nuevo de su alta a 22,9 kV (no un elevador
    colgado de la barra de 10 kV): obra de migración con sus MVA y su alta, costeada por MVA y por confirmar. Usuario
    (2026-12-12): «si la SET no tiene barra de 22,9 kV, proponer un trafo de 60/22,9 kV»."""
    for compartida in (True, False):
        vs, avisos = eo.variantes('F1', 10.0, _tramos_de(5.0), [], [], P, banco_kvar=None,
                                  nivel={**COMPARTIDA, 'compartida': compartida})
        (v,) = [v for v in vs if 'nivel' in v.escalones]
        obra = v.obras[0]
        assert (obra['clase'], obra['nodo'], obra['transformador_set_mva'], obra['kv_destino']) == ('migracion', 'N1', 5.0, 22.9)
        assert 'elevador_mva' not in obra and not obra.get('salida')
        assert 'transformador nuevo de 60/22.9 kV de 5 MVA en su SET' in v.nombre
        assert v.cantidades == {'nivel': 3.0, 'sed_nivel': 5.0, 'trafo_set_nivel': 5.0, 'celda_nivel': 1.0}
    # Sin la tensión de alta en el perfil, 60 kV supuesto y avisado.
    assert obra['kv_alta'] == 60.0 and any('planificacion.transformador_set.kv_alta' in a for a in avisos)
    p = eo.parametros({**PERFIL, 'planificacion': {**PERFIL['planificacion'], 'transformador_set': {'kv_alta': 66}}})
    vs, avisos = eo.variantes('F1', 10.0, _tramos_de(5.0), [], [], p, banco_kvar=None, nivel=COMPARTIDA)
    (v,) = [v for v in vs if 'nivel' in v.escalones]
    assert v.obras[0]['kv_alta'] == 66.0 and not any('kv_alta' in a for a in avisos)
    costos = eo.costos_de_alternativas({}, P)
    assert costos['transformador_set']['unidad'] == 'MVA' and 'por confirmar' in costos['transformador_set']['origen']
    assert eo.plazo_de(('trafo_set_nivel',)) == 'largo'


def test_042_rf178_el_transformador_lleva_el_margen_de_lo_que_no_cuenta_el_crecimiento():
    """042:RF-70, 042:RF-178 — 400 A a 10 kV son 6,93 MVA; por 1,25, 8,66: el de 10 MVA, no el de 7."""
    p = eo.parametros({**PERFIL, 'planificacion': {**PERFIL['planificacion'], 'factor_seguridad_set': 1.0,
                                                   'factor_seguridad_set_sin_tasa': 1.25}})
    assert eo.mva_transformador_set(10.0, 400.0, p) == 10.0
    assert eo.mva_transformador_set(10.0, 400.0, P) == 7.0


def test_una_alternativa_dice_si_cumple_en_valle():
    """042:RF-69 — la que no cumple en valle no se presenta; la que no se comprobó, sí, y lo dice."""
    d = eo.elegir([{**_opcion('a', ('seccion',), 100.0, 1.0), 'valle': False}, {**_opcion('b', ('terna',), 200.0, 1.0), 'valle': True},
                   _opcion('c', ('nivel',), 300.0, 1.0)], P)
    assert [(a['nombre'], a['valle']) for a in d['alternativas']] == [('b', True), ('c', None)]


def _p_con_factor():
    return eo.parametros({**PERFIL, 'planificacion': {**PERFIL['planificacion'], 'factor_seguridad_set': 1.0,
                                                      'factor_seguridad_set_sin_tasa': 1.25}})


def test_el_regulador_lleva_el_mismo_margen():
    """042:RF-71 — justo en la corriente de una unidad, sin factor basta esa; con 1,25 hace falta una mayor."""
    unidad = eo.unidad_para_corriente(22.9, 1.0)
    camino = [{**t, 'corriente_a': float(unidad.corriente_a)} for t in _camino_que_cae()]

    def nombres(p):
        return {v.nombre.split(' en ')[0] for v in eo._reguladores_en_caminos('F', 22.9, [camino], p, [])}

    assert nombres(P) == {f'regulador {unidad.corriente_a:g} A'}
    assert nombres(_p_con_factor()) and nombres(_p_con_factor()) != nombres(P)


@pytest.mark.parametrize('planificacion,factor', [({}, 1.0), ({'factor_seguridad_set': 1.1}, 1.1),
                                                  ({'factor_seguridad_set_sin_tasa': 1.25}, 1.25),
                                                  ({'factor_seguridad_set': 1.0, 'factor_seguridad_set_sin_tasa': 1.25}, 1.25)])
def test_el_factor_con_y_sin_el_dato_en_el_perfil(planificacion, factor):
    """042:RF-71 — una sola regla: sirve con un perfil parcial, y la SET da el mismo resultado sin contar la tasa."""
    from convertersmartgrid.aplicacion.set_nueva import Parametros, margen_sin_tasa

    p = eo.parametros({**PERFIL, 'planificacion': {**PERFIL['planificacion'], **planificacion}})
    assert p.factor_sin_tasa == factor
    assert margen_sin_tasa(planificacion.get('factor_seguridad_set_sin_tasa'), planificacion.get('factor_seguridad_set')) == factor
    if planificacion.get('factor_seguridad_set'):
        set_nueva = Parametros(5, planificacion['factor_seguridad_set'], {}, 1, planificacion.get('factor_seguridad_set_sin_tasa'))
        assert set_nueva.factor_para(0.0) == factor


def test_la_alternativa_dice_el_factor_si_lleva_regulador_o_elevador():
    """042:RF-72 — con regulador o elevador, su factor; con las demás, ninguno."""
    p = _p_con_factor()
    d = eo.elegir([_opcion('terna', ('terna',), 100.0, 1.0), _opcion('regulador', ('regulador',), 200.0, 1.0),
                   _opcion('paso con elevador dedicado', ('nivel',), 300.0, 1.0)], p)
    assert {a['nombre']: a['factor'] for a in d['alternativas']} == {'terna': None, 'regulador': 1.25, 'paso con elevador dedicado': 1.25}


def test_el_horizonte_con_la_tasa_del_alimentador_o_con_el_factor():
    """042:RF-73 — con tasa, 20, 10 y 5 años a interés compuesto; sin ella, un solo flujo con el factor."""
    p = _p_con_factor()
    h = eo.plan_de_horizonte('F1', 0.03, p)
    assert h['anios'] == [30, 15, 7] and h['factores']['30']['F1'] == pytest.approx(1.03 ** 30)
    sin = eo.plan_de_horizonte('F1', None, p)
    assert sin['anios'] == [30] and sin['factores']['30'] == {'F1': 1.25}
    assert eo.plan_de_horizonte('F1', -0.01, p)['anios'] == [30]


@pytest.mark.parametrize('medida,bien', [
    ({'converge': False}, False),
    ({'converge': True, 'u': {'A': 0.96}, 'carga': {'L': 50.0}}, True),
    ({'converge': True, 'u': {'A': 0.94}, 'carga': {}}, False),
    ({'converge': True, 'u': {'A': 1.06}, 'carga': {}}, False),
    ({'converge': True, 'u': {'A': 0.96}, 'carga': {'L': 120.0}}, False),
    ({'converge': True, 'u': {'SIN_TENSION': 0.0}, 'carga': {}}, True)])
def test_definitiva_es_en_absoluto(medida, bien):
    """042:RF-74 — todas las barras en límites y ningún tramo sobre el límite; una barra sin tensión no cuenta."""
    assert eo.definitiva(medida, P)[0] is bien


def test_el_alcance_no_cambia_el_orden_y_la_de_corto_plazo_llega_al_periodo():
    """042:RF-75 — el orden sigue por costo y cada una dice su alcance; 098:RF-37 cambia la elección: la temporal que no
    llega al año del periodo de corto plazo ya no es la elegida."""
    d = eo.elegir([{**_opcion('barata', ('seccion',), 100.0, 1.0), 'horizonte': {'definitiva': False, 'aguanta_anios': 5, 'motivos': ['x']}},
                   {**_opcion('cara', ('terna',), 900.0, 1.0), 'horizonte': {'definitiva': True, 'aguanta_anios': 20, 'motivos': []}},
                   _opcion('otra', ('nivel',), 950.0, 1.0)], P)
    assert d['elegida'] == 'cara'
    assert [(a['nombre'], a['definitiva'], a['aguanta_anios']) for a in d['alternativas']] == [
        ('barata', False, 5), ('cara', True, 20), ('otra', None, None)]


@pytest.mark.parametrize('sin,con,bien', [(1.049, 1.0503, True), (1.049, 1.0539, True), (1.049, 1.0545, False), (1.049, 1.057, False)])
def test_en_valle_subir_por_milesimas_no_es_culpa_de_la_obra(sin, con, bien):
    """042:RF-85 — con 0,005 p.u. de tolerancia, sobre el máximo; más que eso, sí."""
    medida = {'converge': True, 'u': {'B': con}, 'carga': {}}
    assert eo.cumple_en_valle({'u': {'B': sin}, 'carga': {}}, medida, [], P)[0] is bien
    assert eo.cumple({'u': {'B': sin}, 'carga': {}}, medida, [], P)[0] is False      # con la máxima sigue estricto


def test_en_valle_la_carga_nueva_sigue_estricta_y_por_abajo_tambien():
    """042:RF-85 — no vale para la barra de una carga nueva ni para bajar del mínimo."""
    assert eo.cumple_en_valle({'u': {'B': 1.049}, 'carga': {}}, {'converge': True, 'u': {'B': 1.051}, 'carga': {}}, ['B'], P)[0] is False
    assert eo.cumple_en_valle({'u': {'B': 0.951}, 'carga': {}}, {'converge': True, 'u': {'B': 0.948}, 'carga': {}}, [], P)[0] is False


def test_el_horizonte_usa_la_tasa_de_largo_plazo_del_perfil():
    """042:RF-86 — la del perfil; sin ella, la de referencia. No la medida, que en un alimentador salía 16,5 %."""
    p = eo.parametros({**PERFIL, 'planificacion': {**PERFIL['planificacion'], 'crecimiento_demanda_anual': 0.0346}})
    assert p.tasa_largo_plazo == 0.0346 and P.tasa_largo_plazo == 0.03
    assert eo.plan_de_horizonte('F1', p.tasa_largo_plazo, p)['factores']['30']['F1'] == pytest.approx(1.0346 ** 30)


@pytest.mark.parametrize('fraccion,medidos,seguir', [(1.0, 50, False), (0.98, 50, False), (0.96, 50, True), (0.90, 50, True),
                                                     (0.88, 50, False), (0.96, 200, False)])
def test_los_sorteos_siguen_solo_si_la_etapa_queda_cerca_del_criterio(fraccion, medidos, seguir):
    """042:RF-87 — lejos del 95 %, los demás no cambiarían la decisión; con todos medidos no hay más."""
    assert eo.hace_falta_seguir(fraccion, medidos, 200, P) is seguir


def test_la_definitiva_se_presenta_aunque_no_sea_de_las_tres_mas_baratas():
    """042:RF-91, 042:RF-93 — a la vida útil del perfil; sustituye a la tercera, y la elegida no se toca. 042:RF-157: la
    tercera era la única integral (``nivel``), así que vuelve en el lugar de la segunda: siguen siendo tres."""
    assert P.horizonte_anios == 30
    defi = {'definitiva': True, 'aguanta_anios': 30, 'motivos': []}
    d = eo.elegir([_opcion('a', ('seccion',), 100.0, 1.0), _opcion('b', ('terna',), 200.0), _opcion('c', ('nivel',), 300.0),
                   {**_opcion('d', ('seccion', 'terna'), 900.0), 'horizonte': defi}], P)
    assert [a['nombre'] for a in d['alternativas']] == ['a', 'c', 'd'] and d['elegida'] == 'a'


def test_el_refuerzo_de_un_tramo_aereo_es_primero_la_seccion():
    """042:RF-94, 042:RF-43 — PE192: el tramo aéreo al 136 % se cambia de sección; el cable y lo que ninguna sección
    resuelve van con terna."""
    import random

    from convertersmartgrid.aplicacion import escalera_optima as eo
    from convertersmartgrid.dominio.perfil_empresa import completar_planeamiento

    rng = random.Random(42094)
    kv = rng.choice([10.0, 13.2, 22.9])
    perfil = completar_planeamiento({'escalera': {'cargabilidad_planeamiento_pct': 100, 'max_variantes': 500}})[0]
    p = eo.parametros(perfil)
    tipos = _tipos(kv)                                       # 150, 300, 450 y 700 A, aéreos
    troncal = [{'nombre': f'L{i}', 'largo_m': 1000.0, 'corriente_a': 50.0, 'inom_a': 700.0} for i in range(3)]
    cargas = [{'barra': 'B2', 'existe': True, 'indice_troncal': 2}]
    largo = rng.uniform(100.0, 900.0)
    aereo = {'nombre': 'A1', 'largo_m': largo, 'carga_pct': 136.2, 'nlnum': 1, 'inom_a': 200.0, 'cable': False}
    cable = {'nombre': 'C1', 'largo_m': 50.0, 'carga_pct': 130.0, 'nlnum': 1, 'inom_a': 200.0, 'cable': True}
    imposible = {'nombre': 'X1', 'largo_m': 80.0, 'carga_pct': 500.0, 'nlnum': 1, 'inom_a': 200.0, 'cable': False}
    vs, _a = eo.variantes('F', kv, troncal, cargas, tipos, p, banco_kvar=450.0, sobrecargados=[aereo, cable, imposible])
    solo = vs[0]
    assert solo.nombre.startswith('refuerzo de 3 tramos sobrecargados')
    secciones = [o for o in solo.obras if o['clase'] == 'seccion']
    # 200 A × 1,362 = 272 A: el menor que lo deja bajo el 100 % es el de 300 A, no el de 450 ni el de 700.
    # 042:RF-117: A1 lleva 272 A (136,2 % de 200 A); con el 20 % de margen pide 327 A: AAAC_450, no AAAC_300.
    assert [(o['tipo']['nombre'], o['tramos']) for o in secciones] == [(tipos[2]['nombre'], ['A1'])]
    ternas = [t for o in solo.obras if o['clase'] == 'terna' for t in o['tramos']]
    assert 'A1' not in ternas and 'C1' in ternas and 'X1' in ternas
    assert abs(solo.cantidades['seccion'] - largo / 1000) < 1e-9 and 'seccion' in solo.escalones
    # Si la variante ya le pone obra al tramo, se completa con ternas como hasta ahora (RF-43).
    con_terna = eo.Variante('t', ('terna',), [{'clase': 'terna', 'tramos': ['A1']}], {})
    reforzada = eo._con_refuerzo(con_terna, 'F', [aereo], {}, p, eo.conductores_aptos(tipos, kv, None))
    assert not [o for o in reforzada.obras if o['clase'] == 'seccion']


def test_las_alternativas_se_miden_de_la_mas_barata_a_la_mas_cara():
    """042:RF-95 — de menor a mayor costo; sin costo al final y, entre iguales, el orden de la escalera."""
    import random

    from convertersmartgrid.aplicacion import escalera_optima as eo

    rng = random.Random(42095)
    costos = [rng.choice([None, 100.0, 250.0, 900.0, 40.0]) for _ in range(rng.randint(8, 20))]
    vs = [{'nombre': f'v{i}', 'costo_base': c} for i, c in enumerate(costos)]
    orden = eo.por_costo(vs)
    assert sorted(v['nombre'] for v in orden) == sorted(v['nombre'] for v in vs)
    claves = [(v['costo_base'] is None, v['costo_base'] or 0.0, int(v['nombre'][1:])) for v in orden]
    assert claves == sorted(claves)


# --------------------------------------------------------------------------- 042:RF-97 a RF-106
#: Conductores de una empresa ficticia (P13): tres aéreos normalizados, uno mayor sin normalizar y un cable.
CODIGOS = {'AX050': (150, 1), 'AX120': (300, 1), 'AX240': (450, 1), 'AX300': (700, 1), 'CX120': (320, 0)}


def _biblioteca_terna(kv):
    return [{'nombre': f'{c}_{kv:g}kV', 'clase': 'TypLne', 'origen': 'proyecto',
             'datos': {'uline': kv, 'sline': a / 1000, 'cohl_': cohl, 'rline': 30.0 / a, 'xline': 0.4}}
            for c, (a, cohl) in CODIGOS.items()]


def _p_terna(**escalera):
    esc = {**PERFIL['escalera'], 'secciones_normalizadas': ['AX050', 'AX120', 'AX240', 'CX120'], **escalera}
    return eo.parametros({**PERFIL, 'escalera': esc})


def _troncal_mixta(rng, n=None):
    """Tramos aéreos de 150 A (pasan a 120), de 450 A (ya mayores) y cables de 150 A, sorteados."""
    n = n or rng.randint(4, 10)
    out = []
    for i in range(n):
        cable = rng.random() < 0.3
        inom = 150.0 if cable or rng.random() < 0.6 else 450.0
        out.append({'nombre': f'T{i}', 'largo_m': rng.uniform(100, 900), 'corriente_a': 120.0, 'inom_a': inom,
                    'cable': cable, 'tipo': 'CX070' if cable else f'AX{int(inom)}'})
    return out


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_la_seccion_de_un_circuito_no_pasa_de_la_mayor_normalizada(semilla):
    """042:RF-97 — la sección llega al mayor normalizado (aquí AX240), nunca al AX300 de la biblioteca, también en el
    refuerzo de un tramo que ninguna sección resuelve y en los aptos que recibe la búsqueda del oráculo."""
    rng = random.Random(semilla)
    kv = rng.choice([10.0, 13.2, 22.9])
    p = _p_terna()
    tipos = _biblioteca_terna(kv)
    troncal = _troncal(rng, corriente=rng.uniform(100, 400))
    for t in troncal:
        t['inom_a'] = 150.0
    cargas = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    imposible = {'nombre': 'X1', 'largo_m': 80.0, 'carga_pct': 900.0, 'nlnum': 1, 'inom_a': 150.0, 'cable': False}
    vs, _av = eo.variantes('F', kv, troncal, cargas, tipos, p, banco_kvar=None, sobrecargados=[imposible])
    usados = {o['tipo']['nombre'] for v in vs for o in v.obras if o['clase'] == 'seccion'}
    assert usados and not any(n.startswith(('AX300', 'CX')) for n in usados)
    assert any(n.startswith('AX240') for n in usados)
    aptos = [t['nombre'] for t in eo.secciones_aptas(tipos, kv, None, p)]
    assert aptos == [f'AX050_{kv:g}kV', f'AX120_{kv:g}kV', f'AX240_{kv:g}kV']


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_conductor_terna_deja_los_dos_circuitos_en_el_del_perfil(semilla):
    """042:RF-98, 042:RF-99, 042:RF-103 — el tramo más delgado pasa al conductor del perfil (aéreo o cable) y la
    terna es del mismo; el que ya lleva más corriente añade la de su tipo, con aviso; el cambio se costea como
    sección de esos tramos (PE192, 2026-11-07: «la nueva terna debe ser en 120 mm², ambas ternas»)."""
    rng = random.Random(semilla)
    kv = rng.choice([10.0, 22.9])
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    troncal = _troncal_mixta(rng)
    cargas = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    vs, av = eo.variantes('F', kv, troncal, cargas, _biblioteca_terna(kv), p, banco_kvar=None)
    # 042:RF-127: una terna por calibre de la escalera; aquí, la de 120 mm², la que daba el perfil.
    ternas = [v for v in vs if v.escalones == ('terna',)]
    assert [v.obras[0]['tipo']['nombre'] for v in ternas][:3] == [f'AX050_{kv:g}kV', f'AX120_{kv:g}kV', f'AX240_{kv:g}kV']
    terna = next(v for v in ternas if v.obras[0]['tipo']['nombre'] == f'AX120_{kv:g}kV')
    (obra,) = terna.obras
    assert obra['tipo']['nombre'] == f'AX120_{kv:g}kV' and obra['tipo_cable']['nombre'] == f'CX120_{kv:g}kV'
    esperado = {t['nombre']: (f'CX120_{kv:g}kV' if t['cable'] else f'AX120_{kv:g}kV')
                for t in troncal if t['inom_a'] < (320 if t['cable'] else 300)}
    assert obra.get('cambia_tipo', {}) == esperado
    km = sum(t['largo_m'] for t in troncal if t['nombre'] in esperado) / 1000
    assert abs(terna.cantidades.get('seccion', 0.0) - km) < 1e-9
    assert abs(terna.cantidades['terna'] - sum(t['largo_m'] for t in troncal) / 1000) < 1e-9
    for nombre in (t['nombre'] for t in troncal if t['nombre'] not in esperado):
        assert any(nombre in a and 'ya lleva igual o más corriente que' in a for a in av)
    capex = {'nueva_terna': {'costo_unitario': 100.0, 'unidad': 'km'},
             'cambio_seccion': {'costo_unitario': 40.0, 'unidad': 'km'}}
    c = eo.costo(terna, capex, p, perdidas_kw=None, factor_perdidas=None)
    assert abs(c['inversion'] - (100.0 * terna.cantidades['terna'] + 40.0 * km)) < 1e-6


def test_conductor_terna_sin_la_clave_o_sin_el_tipo_la_terna_es_como_antes():
    """042:RF-100 — sin `escalera.conductor_terna`, o sin el conductor de cable en la biblioteca, la terna es la de
    siempre en esos tramos, y se dice."""
    rng = random.Random(42100)
    kv = 22.9
    troncal = _troncal_mixta(rng, 6)
    troncal[0].update(cable=True, inom_a=150.0)
    cargas = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    vs, av = eo.variantes('F', kv, troncal, cargas, _biblioteca_terna(kv), _p_terna(), banco_kvar=None)
    (obra,) = next(v for v in vs if v.escalones == ('terna',)).obras
    assert not {'tipo', 'tipo_cable', 'cambia_tipo'} & set(obra)
    assert any('el perfil no da escalera.conductor_terna' in a for a in av)
    sin_cable = [t for t in _biblioteca_terna(kv) if not t['nombre'].startswith('CX')]
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    vs, av = eo.variantes('F', kv, troncal, cargas, sin_cable, p, banco_kvar=None)
    (obra,) = next(v for v in vs if v.escalones == ('terna',)).obras
    assert 'tipo_cable' not in obra and troncal[0]['nombre'] not in obra.get('cambia_tipo', {})
    assert any(troncal[0]['nombre'] in a and 'sin el conductor' in a for a in av)


@pytest.mark.parametrize('semilla', SEMILLAS)
def test_conductor_terna_sin_doble_circuito_de_la_seccion(semilla):
    """042:RF-102 — con el conductor de la terna, ninguna variante pone sección y terna en el mismo tramo (el 240 va
    solo en un circuito), tampoco el refuerzo de los tramos sobrecargados; sin la clave, la doble terna de RF-30 sigue."""
    rng = random.Random(semilla)
    kv = rng.choice([10.0, 22.9])
    troncal = _troncal_mixta(rng)
    for t in troncal:
        t.update(cable=False, inom_a=150.0)
    cargas = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    tipos = _biblioteca_terna(kv)
    sobre = [{**troncal[0], 'carga_pct': rng.uniform(150, 400), 'nlnum': 1}]
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    vs, _av = eo.variantes('F', kv, troncal, cargas, tipos, p, banco_kvar=450.0, sobrecargados=sobre)
    assert vs and not any(eo.doble_con_seccion(v) for v in vs)
    assert any('terna' in v.escalones for v in vs) and any('seccion' in v.escalones for v in vs)
    vs, _av = eo.variantes('F', kv, troncal, cargas, tipos, _p_terna(), banco_kvar=450.0)
    assert any(eo.doble_con_seccion(v) for v in vs)


def test_conductor_terna_en_el_refuerzo_de_un_cable_cambia_y_suma_una():
    """042:RF-98, 042:RF-43 — un cable sobrecargado de 150 A recibe la terna del cable del perfil aunque el cambio de
    conductor bastara, porque un cable no cambia de sección solo (RF-94); el conductor cambia una vez."""
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    de_terna = eo.tipos_de_terna(_biblioteca_terna(10.0), 10.0, p)
    cable = {'nombre': 'C1', 'largo_m': 50.0, 'carga_pct': 180.0, 'nlnum': 1, 'inom_a': 150.0, 'cable': True,
             'tipo': 'CX070'}
    v = eo._con_refuerzo(eo.Variante('', (), [], {}), 'F', [cable], {}, p, (), de_terna)
    ternas = [o for o in v.obras if o['clase'] == 'terna']
    assert len(ternas) == 1 and ternas[0]['cambia_tipo'] == {'C1': 'CX120_10kV'}
    v = eo._con_refuerzo(eo.Variante('', (), [], {}), 'F', [{**cable, 'carga_pct': 500.0}], {}, p, (), de_terna)
    ternas = [o for o in v.obras if o['clase'] == 'terna']
    assert len(ternas) == 2 and [bool(o.get('cambia_tipo')) for o in ternas] == [True, False]


@pytest.mark.parametrize('valor, n', [(None, 3), (3, 3), (4, 4), (6, 6)])
def test_alternativas_del_perfil_de_3_a_6(valor, n):
    """042:RF-105 — `escalera.alternativas` dice cuántas se presentan; sin ella, 3, y la definitiva sustituye a la última."""
    p = _p_terna(**({} if valor is None else {'alternativas': valor}))
    assert p.alternativas == n
    rng = random.Random(42105 + n)
    clases = [('bancos',), ('seccion',), ('terna',), ('nivel',), ('seccion', 'terna'), ('regulador',), ('bancos', 'terna')]
    opciones = [_opcion(f'o{i}', c, rng.uniform(100, 1000), 1.0) for i, c in enumerate(clases)]
    d = eo.elegir(opciones, p)
    assert len(d['alternativas']) == n
    cara = max(opciones, key=lambda o: o['costo']['costo_anual'])
    defi = {**cara, 'horizonte': {'definitiva': True, 'aguanta_anios': 30, 'motivos': []}}
    d = eo.elegir([o for o in opciones if o is not cara] + [defi], p)
    assert len(d['alternativas']) == n and any(a['nombre'] == defi['nombre'] for a in d['alternativas'])


@pytest.mark.parametrize('valor', [2, 7, 0, 3.5, '4', True])
def test_alternativas_fuera_de_3_a_6_se_rechazan(valor):
    """042:RF-106 — un valor que no es un entero de 3 a 6 es un error que nombra la clave."""
    with pytest.raises(eo.EscaleraError, match='escalera.alternativas'):
        _p_terna(alternativas=valor)


def test_098_rf50_corto_plazo_se_aplica_y_largo_plazo_es_integral():
    """098:RF-50 — se aplica la de corto plazo aunque una integral cueste menos; si ninguna de corto cumple, la integral
    con su aviso; la de largo plazo solo sale de las integrales (22,9 kV, alimentador nuevo, SET nueva)."""
    assert eo.plazo_de(('bancos', 'seccion')) == 'corto' and eo.plazo_de(('regulador',)) == 'corto'
    assert eo.plazo_de(('transferencia',)) == 'corto' and eo.plazo_de(('traslado',)) == 'corto'
    assert all(eo.plazo_de((e,)) == 'largo' for e in ('sed_nivel', 'elevador_nivel', 'expreso', 'set_nueva'))
    terna = dict(_evaluada('terna', True, 1.0, 500), escalones=('terna',))
    nivel = dict(_evaluada('22,9 kV', True, 1.0, 300), escalones=('sed_nivel',))
    r = eo.elegir([terna, nivel], P)
    assert r['elegida'] == 'terna' and 'aviso_adelanta' not in r
    assert {t['nombre']: t['plazo'] for t in r['tabla']} == {'terna': 'corto', '22,9 kV': 'largo'}
    r = eo.elegir([dict(terna, maxima=False, motivos=['0,91 p.u.']), nivel], P)
    assert r['elegida'] == '22,9 kV' and 'se adelanta la inversión de largo plazo' in r['aviso_adelanta']
    hz = {'definitiva': True, 'aguanta_anios': 20}
    corto = dict(terna, horizonte={'definitiva': False, 'aguanta_anios': 4}, obras=[])
    terna_larga = dict(_evaluada('terna doble', True, 1.0, 200), escalones=('terna',), horizonte=hz, obras=[])
    expreso = dict(_evaluada('alimentador expreso', True, 1.0, 900), escalones=('expreso',), horizonte=hz, obras=[])
    largo = eo.largo_plazo([corto, terna_larga, expreso], corto)
    assert largo['nombre'] == 'alimentador expreso'                       # la terna, aunque aguante, no es integral
    largo = eo.largo_plazo([corto, terna_larga], corto)
    assert largo['nombre'] is None and 'ninguna obra integral' in largo['aviso']
    aguanta = dict(corto, horizonte=hz)
    assert 'no hace falta un proyecto integral' in eo.largo_plazo([aguanta, expreso], aguanta)['aviso']


def test_042_rf117_las_obras_de_linea_llevan_un_20_por_ciento_de_margen():
    """042:RF-117 — usuario (2026-11-30): «cambio de sección, nueva terna, nuevo alimentador deben tener un margen de
    seguridad de 20 %». El conductor de una obra lleva 1,2 veces su corriente; el cumplimiento sigue al 100 %, y el perfil
    puede dar otro margen con ``escalera.factor_seguridad_obras``."""
    assert getattr(eo, 'FACTOR_SEGURIDAD_OBRAS', None) == 1.2, 'las obras no tienen margen de seguridad'
    assert abs(P.limite_obras_pct - P.cargabilidad_max_pct / 1.2) < 1e-9
    tipos = _tipos(22.9)
    # 270 A: sin margen basta AAAC_300 (300 A); con el 20 % hacen falta 324 A, AAAC_450.
    assert eo.conductores_aptos(tipos, 22.9, 270.0)[0]['nombre'] == 'AAAC_300'
    assert eo.conductores_aptos(tipos, 22.9, 270.0, 1.2)[0]['nombre'] == 'AAAC_450'
    tramo = {'nombre': 'A1', 'carga_pct': 135.0, 'inom_a': 200.0, 'cable': False}
    assert eo._seccion_que_basta(tramo, tipos, P.limite_obras_pct)['nombre'] == 'AAAC_450'


def test_042_rf118_los_puntos_mas_criticos_con_su_caida_y_sin_la_obra():
    """042:RF-118 — usuario (2026-11-30, LL202): las obras «tienen que ver las caídas de tensión en los puntos más
    críticos»: cada alternativa y el «ya cumple» informan las barras de media con la tensión más baja, con su caída en
    % y su tensión sin la obra, de la peor a la mejor."""
    assert hasattr(eo, 'puntos_criticos'), 'no se informan los puntos críticos'
    con = {'B1': 0.97, 'B2': 0.952, 'B3': None, 'B4': 0.991, 'B5': 0.948}
    sin = {'B1': 0.95, 'B2': 0.93, 'B5': 0.91}
    pc = eo.puntos_criticos(con, sin, n=3)
    assert [p['barra'] for p in pc] == ['B5', 'B2', 'B1']
    assert pc[0] == {'barra': 'B5', 'u_pu': 0.948, 'caida_pct': 5.2, 'u_sin_obra_pu': 0.91, 'en_norma': None}
    # Con los límites de la norma del perfil, cada punto dice si queda dentro (usuario: «solo dentro de lo permitido»).
    con_norma = eo.puntos_criticos(con, sin, n=3, u_min=0.95, u_max=1.05)
    assert [p['en_norma'] for p in con_norma] == [False, True, True]
    assert eo.puntos_criticos(con)[0]['u_sin_obra_pu'] is None and len(eo.puntos_criticos(con)) == 4
    fuente = Path(cargar_obras_pf()).read_text(encoding='utf-8')
    assert fuente.count('u_min=p.tension_min_pu') >= 2, 'los puntos críticos no se miden con los límites de la norma'


def cargar_obras_pf():
    return Path(__file__).resolve().parents[1] / 'tools' / 'obras_pf.py'


def test_042_rf126_en_varios_caminos_la_seccion_tambien_sube_de_calibre_en_calibre():
    """042:RF-126 — con varios caminos a la vez, la sección saltaba a los dos calibres mayores (``aptos[-2:]``): en LL202
    (2026-12-01) no se midió ningún calibre intermedio. Ahora las variantes de varios caminos parten del menor calibre
    apto y suben uno a uno (50, 70, 120 y 240 mm² en Empresa A)."""
    kv = 22.9
    comun = [{'nombre': f'C{i}', 'largo_m': 400.0, 'corriente_a': 60.0, 'inom_a': 100.0} for i in range(3)]
    rama_a = comun + [{'nombre': f'A{i}', 'largo_m': 500.0, 'corriente_a': 40.0, 'inom_a': 100.0} for i in range(3)]
    rama_b = comun + [{'nombre': f'B{i}', 'largo_m': 700.0, 'corriente_a': 30.0, 'inom_a': 100.0} for i in range(4)]
    cargas = [{'barra': 'BA', 'existe': True, 'camino': rama_a}, {'barra': 'BB', 'existe': True, 'camino': rama_b}]
    tipos = _tipos(kv)                                          # 150, 300, 450 y 700 A
    vs, _ = eo.variantes('F1', kv, comun, cargas, tipos, P, banco_kvar=None)
    varios = [v for v in vs if v.caminos]
    calibres = {o['tipo']['nombre'] for v in varios for o in v.obras if o['clase'] == 'seccion'}
    aptos = [t['nombre'] for t in eo.conductores_aptos(tipos, kv, 60.0, P.factor_seguridad_obras)]
    assert aptos[0] in calibres, (sorted(calibres), aptos)
    assert set(aptos) <= calibres, 'cada calibre apto se mide, del menor al mayor'


def test_042_rf127_la_terna_nueva_sube_de_calibre_en_calibre():
    """042:RF-127 — la terna nueva iba siempre en 120 mm² (``escalera.conductor_terna``): ahora sube por las mismas
    secciones normalizadas que la sección, del menor calibre que lleva la corriente al mayor, los dos circuitos con el
    mismo conductor; el cable sigue con el del perfil."""
    kv = 22.9
    troncal = [{'nombre': f'T{i}', 'largo_m': 500.0, 'corriente_a': 90.0, 'inom_a': 100.0, 'cable': False,
                'tipo': 'AX035'} for i in range(5)]
    cargas = [{'barra': 'B', 'existe': True, 'indice_troncal': len(troncal) - 1}]
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    vs, _ = eo.variantes('F', kv, troncal, cargas, _biblioteca_terna(kv), p, banco_kvar=None)
    ternas = [v for v in vs if v.escalones == ('terna',) and not v.caminos]
    calibres = [v.obras[0]['tipo']['nombre'] for v in ternas]
    assert calibres[:3] == ['AX050_22.9kV', 'AX120_22.9kV', 'AX240_22.9kV'], calibres
    assert all(v.obras[0].get('tipo_cable', {}).get('nombre') == 'CX120_22.9kV' for v in ternas)


def test_042_rf128_el_banco_va_en_la_troncal_donde_mas_reduce_las_perdidas():
    """042:RF-128 — los bancos de la distribuidora van en la troncal del alimentador, en su barra de menores pérdidas,
    nunca en la barra de una carga nueva (usuario, 2026-12-01: «el banco tiene que ser en la troncal, no me sirve donde
    la carga»). Con la reactiva repartida a lo largo de la troncal, el mejor punto queda hacia sus dos tercios; nunca en
    una barra que no es trifásica ni en una que solo existe con la carga nueva."""
    kv = 22.9
    n = 12
    troncal = [{'nombre': f'T{i}', 'largo_m': 800.0, 'desde': f'B{i}', 'hasta': f'B{i + 1}', 'corriente_a': 100.0,
                'r_ohm': 0.3, 'x_ohm': 0.35, 'q_kvar': 1200.0 * (n - i) / n, 'hasta_trifasica': i != 8}
               for i in range(n)]
    optimas = getattr(eo, 'barras_de_banco_en_troncal', None)
    assert optimas is not None, 'falta la ubicación óptima del banco en la troncal'
    # Óptimo donde la reactiva del tramo baja a la mitad del banco: 800 kvar → Q_i = 400, en el tramo 8 (barra B9, que
    # no es trifásica); el mejor punto trifásico es B8 (Q_7 = 500 kvar), hacia los dos tercios.
    barras = optimas(troncal, 800.0, kv)
    assert barras and barras[0] == 'B8' and len(barras) <= 2 and 'B9' not in barras, barras
    # 022:RF-148: tampoco en la barra de una SED, con la impedancia de la troncal o sin ella.
    en_sed = [{**t, 'hasta_en_sed': t['hasta'] == 'B8'} for t in troncal]
    assert optimas(en_sed, 800.0, kv) and 'B8' not in optimas(en_sed, 800.0, kv)
    sin_datos = [{k: v for k, v in t.items() if k != 'r_ohm'} for t in en_sed]
    assert optimas(sin_datos, 800.0, kv) and 'B8' not in optimas(sin_datos, 800.0, kv)
    cargas = [{'barra': 'B_CARGA', 'existe': True, 'indice_troncal': n - 1}]
    vs, _ = eo.variantes('F1', kv, troncal, cargas, _tipos(kv), P, banco_kvar=800.0)
    bancos = [o for v in vs for o in v.obras if o['clase'] == 'condensador']
    assert bancos and all(o['barra'] in barras for o in bancos), {o['barra'] for o in bancos}


def test_042_rf129_si_ninguna_aguanta_el_periodo_gana_la_que_aguanta_mas_anios():
    """042:RF-129 — LL202 (2026-11-30): ninguna medida llegaba al año del periodo y se aplicó la más barata, un regulador
    que no aguantaba ninguno (3 724 al año, 0 años) frente a una sección que aguantaba más. Si ninguna llega, gana la que
    aguanta más años y, a igualdad, la más barata; y se dice."""
    def fila(nombre, escalones, costo, anios):
        return {'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'escalones': escalones, 'valle': True,
                'costo': {'costo_anual': costo}, 'motivos': [],
                'horizonte': {'definitiva': False, 'aguanta_anios': anios}}
    evaluadas = [fila('regulador 100 A', ('regulador',), 3724.0, 0), fila('sección 70 mm²', ('seccion',), 9000.0, 2),
                 fila('sección 120 mm²', ('seccion',), 12000.0, 3), fila('terna 70 mm²', ('terna',), 15000.0, 3)]
    r = eo.elegir(evaluadas, P)
    assert r['elegida'] == 'sección 120 mm²', r['elegida']
    assert 'aguanta más años' in r.get('aviso_periodo', ''), r.get('aviso_periodo')


def test_042_rf128_bancos_de_uno_a_tres_modulos_con_el_tope_del_valle():
    """042:RF-128, 073:RF-19 — usuario, 2026-12-01: «puede ser 2 o 3 según se requiera o el límite en ventana de valle»:
    hasta el máximo de la empresa (3 en Empresa A), y el valle puede admitir menos, nunca más."""
    p3 = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'modulos_max': 3}})
    troncal = [{'nombre': f'T{i}', 'largo_m': 600.0, 'hasta': f'B{i}', 'corriente_a': 80.0} for i in range(6)]
    cargas = [{'barra': 'C', 'existe': True, 'indice_troncal': 5}]

    def modulos(valle):
        vs, _ = eo.variantes('F', 10.0, troncal, cargas, _tipos(10.0), p3, banco_kvar=300.0, modulos_valle=valle)
        return sorted({o['escalones'] for v in vs if not v.solo_evidencia for o in v.obras
                       if o['clase'] == 'condensador'})                  # sin el de evidencia de 073:RF-20
    assert modulos(None) == [1, 2, 3]
    assert modulos(5) == [1, 2, 3], 'el valle no sube el máximo de la empresa'
    assert modulos(2) == [1, 2]


def test_042_rf132_el_informe_dice_lo_medido_por_escalon():
    """042:RF-132 — por escalón y en su orden, cada alternativa medida con su calibre, su resultado y los años que aguanta,
    y cuál se eligió: LL202 (2026-11-30) no decía qué se había medido antes del regulador."""
    def fila(nombre, escalones, costo, anios, definitiva=False):
        return {'nombre': nombre, 'maxima': True, 'fraccion': 1.0, 'escalones': escalones, 'valle': True,
                'costo': {'costo_anual': costo}, 'motivos': [],
                'horizonte': {'definitiva': definitiva, 'aguanta_anios': anios}}
    r = eo.elegir([fila('regulador 100 A', ('regulador',), 3724.0, 0),
                   fila('sección AA070 en 9 tramos', ('seccion',), 9000.0, 2),
                   fila('sección AA120 en 9 tramos', ('seccion',), 12000.0, 4, True),
                   fila('bancos 1×450 kvar en la troncal, en B8', ('bancos',), 1000.0, 0)], P)
    resumen = r['por_escalon']
    assert [x.split(':')[0] for x in resumen] == ['bancos', 'seccion', 'regulador'], resumen
    seccion = resumen[1]
    assert 'AA070' in seccion and 'aguanta 2 años' in seccion and 'AA120' in seccion and 'elegida' in seccion


def test_042_rf133_el_corto_plazo_se_mide_ano_a_ano_con_las_cargas_nuevas_por_su_ingreso():
    """042:RF-133 — usuario, 2026-12-01: «¿cómo se sabe que en el año 4 no aguanta?» y «las cargas nuevas deben llevar su
    año en que se van a conectar». El corto plazo va del año 1 al periodo, cada año con su factor (de la proyección o la
    tasa) y cada carga nueva con la fracción que ya entró: 0 antes de su año de ingreso, la acumulada si es fraccionada."""
    factores = {1: 1.03, 2: 1.06, 3: 1.10, 4: 1.13}
    ingreso = [{'nombre': 'CARGA_A', 'perfil': [[3, 1.0]]}, {'nombre': 'CARGA_B', 'perfil': [[1, 0.5], [3, 1.0]]},
               {'nombre': 'CARGA_C', 'perfil': [[0, 1.0]]}]
    plan = eo.plan_anual_de_corto_plazo('F1', factores, P, ingreso)
    assert plan['anual'] and plan['anios'] == [1, 2, 3, 4] and plan['periodo'] == 4
    assert [plan['factores'][str(k)]['F1'] for k in plan['anios']] == [1.03, 1.06, 1.10, 1.13]
    assert [plan['nuevas'][str(k)]['CARGA_A'] for k in plan['anios']] == [0.0, 0.0, 1.0, 1.0]
    assert [plan['nuevas'][str(k)]['CARGA_B'] for k in plan['anios']] == [0.5, 0.5, 1.0, 1.0]
    assert [plan['nuevas'][str(k)]['CARGA_C'] for k in plan['anios']] == [1.0] * 4


def test_042_rf133_los_factores_anuales_salen_de_la_proyeccion_aceptada():
    """042:RF-133, 031:RF-11 — la demanda proyectada de cada año frente a la del año del análisis; sin un año del periodo,
    nada (se sigue con la tasa y se dice)."""
    from convertersmartgrid.adaptadores.proyeccion_anual import factores_anuales_de_la_proyeccion

    datos = {'filas': [{'alimentador': 'F1', 'anio': 2026 + k, 'p_kw': 1000.0 * (1.0 + 0.05 * k)} for k in range(6)]
             + [{'alimentador': 'F2', 'anio': 2026, 'p_kw': 500.0}]}
    f = factores_anuales_de_la_proyeccion(datos, 'F1', 4)
    assert f == {1: 1.05, 2: 1.10, 3: 1.15, 4: 1.20}
    assert factores_anuales_de_la_proyeccion(datos, 'F2', 4) is None
    assert factores_anuales_de_la_proyeccion(datos, 'F9', 4) is None


def test_042_rf134_sin_sorteos_tambien_mandan_los_anios_que_aguanta():
    """042:RF-134 — AL105 (Pisco, 2026-12-02): sin sorteos, la elección «cumple con la máxima» tomó unos bancos que
    aguantaban 0 años por ser el primer escalón, frente a la sección de 70 mm² que aguantaba 4 y era definitiva."""
    def fila(nombre, escalones, costo, anios, definitiva=False):
        return {'nombre': nombre, 'maxima': True, 'fraccion': None, 'escalones': escalones, 'valle': True,
                'costo': {'costo_anual': costo}, 'motivos': [],
                'horizonte': {'definitiva': definitiva, 'aguanta_anios': anios}}
    seccion = fila('sección AA070 en 70 tramos', ('seccion',), 70483.0, 4, True)
    r = eo.elegir([fila('bancos 2×300 kvar en B1', ('bancos',), 1986.0, 0), seccion], P)
    assert r['elegida'] == seccion['nombre'], r['elegida']
    r = eo.elegir([fila('bancos 2×300 kvar en B1', ('bancos',), 1986.0, 4, True), seccion], P)
    assert r['elegida'] == 'bancos 2×300 kvar en B1', 'si los dos llegan, el primer escalón y el costo'


def test_042_rf137_alternativas_por_valor_presente_a_10_anios_como_el_pit():
    """042:RF-137 — usuario, 2026-12-03: «se debe usar la misma metodología del PIT». RCD 217-2013, 11.3: costo total en
    valor presente de inversión, COyM y pérdidas en 10 años (3.14). Una obra barata con muchas pérdidas cuesta más que
    una cara con pocas, aunque al año salga más barata."""
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'precio_perdidas_kwh': 0.1,
                                               'precio_perdidas_kw_mes': 0, 'coym_pct_anual': 2}})
    r, fp = float(p.tasa), 0.4
    barata = eo.con_valor_presente({'inversion': 1000.0, 'coym': 20.0, 'costo_anual': 500.0}, p, factor_perdidas=fp,
                                   perdidas_por_anio={0: 50.0, 1: 60.0, 4: 90.0})
    precio = fp * 8760 * 0.1
    esperado = 1000.0 + sum(20.0 / (1 + r) ** k for k in range(1, 11)) + sum(
        (60.0 if k < 4 else 90.0) * precio / (1 + r) ** k for k in range(1, 11))
    assert barata['valor_presente'] == pytest.approx(esperado) and barata['vp_completo']
    cara = eo.con_valor_presente({'inversion': 30000.0, 'coym': 600.0, 'costo_anual': 4000.0}, p, factor_perdidas=fp,
                                 perdidas_por_anio={0: 5.0})
    filas = [{'nombre': n, 'costo': c} for n, c in (('barata', barata), ('cara', cara))]
    orden = sorted(filas, key=eo.costo_comparable)
    assert [f['nombre'] for f in orden] == ['cara', 'barata'], 'en valor presente pesan las pérdidas de 10 años'
    # Desde su año de entrada: la inversión del año 2 vale menos hoy; sin pérdidas medidas, se dice.
    tarde = eo.con_valor_presente({'inversion': 1000.0, 'coym': 20.0}, p, factor_perdidas=fp, perdidas_por_anio={},
                                  anio_entrada=2)
    assert tarde['vp_inversion'] == pytest.approx(1000.0 / (1 + r) ** 2) and 'pérdidas medidas' in tarde['vp_falta']
    assert eo.costo_comparable({'costo': {'costo_anual': 7.0}}) == 7.0, 'sin valor presente, el costo anual'


def _con_fases(troncal, fases):
    """Los mismos tramos con las ``fases`` que se dan al final (monofásicos o bifásicos de cola)."""
    n = len(troncal)
    return [{**t, 'fases': fases if i >= n - 2 else 3} for i, t in enumerate(troncal)]


def test_042_rf140_la_seccion_no_cambia_los_tramos_monofasicos_ni_bifasicos():
    """042:RF-140 — NJA202 (2026-12-04): los 23 tramos monofásicos y los 3 bifásicos del camino de 98 km pasaban a un tipo
    trifásico con la sección, y el flujo de «Con proyecto» no convergía en ninguna de las 9 variantes. Con solo los
    trifásicos converge. La sección cambia los tramos de tres fases; los de una o dos se quedan con su tipo."""
    kv = 22.9
    troncal = [{'nombre': f'T{i}', 'largo_m': 500.0, 'corriente_a': 90.0, 'inom_a': 100.0, 'cable': False,
                'tipo': 'AX035', 'desde': f'B{i}', 'hasta': f'B{i + 1}'} for i in range(6)]
    for fases in (1, 2):
        mixta = _con_fases(troncal, fases)
        cargas = [{'barra': 'B', 'existe': True, 'camino': mixta}]
        vs, _ = eo.variantes('F', kv, mixta, cargas, _tipos(kv), P, banco_kvar=None)
        # 042:RF-197: una escalonada parte esos tramos entre sus dos obras; juntas cambian los mismos.
        secciones = [[o for o in v.obras if o['clase'] == 'seccion'] for v in vs]
        secciones = [s for s in secciones if s]
        assert secciones
        for obras in secciones:
            assert sum((o['tramos'] for o in obras), []) == ['T0', 'T1', 'T2', 'T3'], (fases, obras)
            for o in obras:
                assert [n['tramo'] for n in o['nodos']] == o['tramos']
    # Sin el dato (una lectura anterior), todos se tratan como trifásicos.
    cargas = [{'barra': 'B', 'existe': True, 'camino': troncal}]
    vs, _ = eo.variantes('F', kv, troncal, cargas, _tipos(kv), P, banco_kvar=None)
    assert all(sum(len(o['tramos']) for o in v.obras if o['clase'] == 'seccion') == 6
               for v in vs if any(o['clase'] == 'seccion' for o in v.obras))


def test_042_rf140_el_conductor_de_la_terna_tampoco_cambia_el_tipo_de_los_monofasicos():
    """042:RF-140 — con ``escalera.conductor_terna``, el tramo más delgado pasa al conductor del perfil, trifásico; en un
    tramo de una o dos fases la terna se añade de su mismo tipo y el tipo no cambia."""
    kv = 22.9
    troncal = [{'nombre': f'T{i}', 'largo_m': 500.0, 'corriente_a': 90.0, 'inom_a': 100.0, 'cable': False,
                'tipo': 'AX035', 'desde': f'B{i}', 'hasta': f'B{i + 1}'} for i in range(5)]
    mixta = _con_fases(troncal, 1)
    p = _p_terna(conductor_terna={'aereo': 'AX120', 'cable': 'CX120'})
    obra, _km = eo.obra_terna('F', mixta, p.ternas, eo.tipos_de_terna(_biblioteca_terna(kv), kv, p))
    assert obra['tramos'] == [t['nombre'] for t in mixta], 'la terna lleva todos los tramos'
    assert set(obra['cambia_tipo']) == {'T0', 'T1', 'T2'}, obra['cambia_tipo']


def test_042_rf140_el_refuerzo_de_sobrecargados_no_pasa_un_monofasico_a_trifasico():
    """042:RF-140 — un tramo monofásico sobrecargado no se refuerza con un cambio de sección trifásico."""
    t = {'nombre': 'M1', 'cable': False, 'inom_a': 100.0, 'carga_pct': 120.0, 'fases': 1}
    aptos = eo.conductores_aptos(_tipos(22.9), 22.9, None, 1.0)
    assert eo._seccion_que_basta(t, aptos, 100.0) is None
    assert eo._seccion_que_basta({**t, 'fases': 3}, aptos, 100.0) is not None


def test_042_rf140_la_variante_que_no_se_pudo_aplicar_dice_por_que_no_cumple():
    """042:RF-140 — NJA202 (2026-12-04): «…: no cumple con la máxima: » salía sin motivo cuando la obra no se pudo aplicar
    (el flujo no convergió); la tabla dice lo que informó DIgSILENT."""
    texto = 'no aplicada: Obra_seccion_F quedó inactiva en «Con proyecto»: Con la obra, el flujo no converge'
    r = eo.elegir([{'nombre': 'sección X en 3 tramos', 'maxima': False, 'motivos': [], 'fraccion': None,
                    'escalones': ('seccion',), 'no_aplicada': texto, 'error': texto}], P)
    assert r['elegida'] is None
    motivo = r['tabla'][0]['motivo']
    assert motivo.startswith('no cumple con la máxima: ') and 'el flujo no converge' in motivo, motivo


def _con_horizonte(op, aguanta, definitiva):
    return {**op, 'horizonte': {'definitiva': definitiva, 'aguanta_anios': aguanta, 'motivos': [] if definitiva else ['x']}}


def _alimentador_que_el_refuerzo_no_resuelve():
    """Los bancos no bastan con la máxima; la sección y la terna cumplen hoy y el crecimiento las deja cortas; las dos
    ternas, la migración a 22,9 kV y la SET nueva aguantan el horizonte."""
    return [_opcion('bancos', ('bancos',), 50.0, maxima=False),
            _con_horizonte(_opcion('sección', ('seccion',), 100.0, 1.0), 3, False),
            _con_horizonte(_opcion('terna', ('terna',), 200.0, 1.0), 6, False),
            _con_horizonte(_opcion('dos ternas', ('terna',), 400.0, 1.0), 30, True),
            _con_horizonte(_opcion('22,9 kV', ('nivel',), 600.0, 1.0), 30, True),
            _con_horizonte(_opcion('SET nueva', ('set_nueva',), 1500.0, 1.0), 30, True)]


def test_042_rf157_tres_alternativas_con_una_definitiva_integral_por_la_priorizacion_del_perfil():
    """042:RF-157 — un alimentador que el refuerzo no resuelve: al menos tres alternativas, de corto plazo y una
    definitiva integral (la migración, la más barata de las integrales, aunque las tres más baratas ya traigan una
    definitiva: entra en el lugar de la terna, que no es la elegida ni definitiva, y siguen siendo las tres del
    perfil), y con ``escalera.priorizacion`` ordenadas por su puntaje multiobjetivo, no solo por costo."""
    d = eo.elegir(_alimentador_que_el_refuerzo_no_resuelve(), P)
    alts = d['alternativas']
    assert d['elegida'] == 'dos ternas'
    assert [a['nombre'] for a in alts] == ['sección', 'dos ternas', '22,9 kV']
    assert [a['tipo'] for a in alts] == ['corto plazo', 'corto plazo', 'definitiva integral']
    assert all(a['puntaje'] is None for a in alts)
    for a in alts:      # cada una con su costo, pérdidas, calidad y el año hasta el que aguanta
        assert {'costo_anual', 'perdidas_kw', 'u_min_mt', 'aguanta_anios'} <= set(a)
    p = eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'priorizacion': {'costo': 1, 'horizonte': 2}}})
    alts = eo.elegir(_alimentador_que_el_refuerzo_no_resuelve(), p)['alternativas']
    # A mano: costo 100/c y horizonte (aguanta o 30 si es definitiva)/30 × 2: sección 1 + 0,2; dos ternas 0,25 + 2;
    # 22,9 kV 0,1667 + 2.
    assert [(a['numero'], a['nombre']) for a in alts] == [(1, 'dos ternas'), (2, '22,9 kV'), (3, 'sección')]
    assert [a['puntaje'] for a in alts] == pytest.approx([2.25, 2.0 + 100 / 600, 1.2])


@pytest.mark.parametrize('valor, error', [({'plazo': 1}, 'el criterio'), ({'costo': -1}, 'peso de 0 o más'),
                                          ({'costo': 0}, 'mayor que 0'), ([1], 'un objeto')])
def test_042_rf157_la_priorizacion_del_perfil_se_valida(valor, error):
    """042:RF-157 — un criterio desconocido, un peso negativo, todos en cero o algo que no es un objeto se nombran."""
    with pytest.raises(eo.EscaleraError, match=error):
        eo.parametros({**PERFIL, 'escalera': {**PERFIL['escalera'], 'priorizacion': valor}})


def _medida_rf95(nombre, motivos, escalones=('terna',), fraccion=0.2):
    return {'nombre': nombre, 'maxima': True, 'fraccion': fraccion, 'factible': False, 'escalones': escalones,
            'sorteos_fallidos': [{'instante': 't', 'factores': {'A': -0.11}, 'motivos': list(motivos)}]}


def test_087_rf95_la_tanda_de_conductor_que_solo_falla_por_sobretension_detiene_el_escalon():
    """087:RF-95: NA205 (Nasca, 2026-12-09) medía tandas de terna y sección sin fin, todas por sobretensión en valle."""
    sobre = ['la carga nueva en NODE_A queda a 1.1134 p.u.', 'B sale de los límites: 1.040 → 1.061 p.u.']
    porque = eo.solo_sobretension([_medida_rf95('terna 1', sobre), _medida_rf95('sección 2', sobre[:1])], P)
    assert porque and '1.113' in porque and 'regulador' in porque
    # Una que falla por tensión baja, o una que cumple: el escalón sigue.
    baja = ['la carga nueva en NODE_A queda a 0.93 p.u.']
    assert eo.solo_sobretension([_medida_rf95('terna 1', sobre), _medida_rf95('terna 2', baja)], P) is None
    assert eo.solo_sobretension([{**_medida_rf95('terna 1', sobre), 'factible': True}], P) is None
    # Todas con bancos: quitarlos podría bajar la tensión; el escalón sigue.
    assert eo.solo_sobretension([_medida_rf95('bancos+terna', sobre, ('bancos', 'terna'))], P) is None
    # Sin sorteos medidos o sin cumplir con la máxima, no se juzga.
    assert eo.solo_sobretension([{**_medida_rf95('terna 1', sobre), 'maxima': False}], P) is None
    assert eo.solo_sobretension([], P) is None


def test_042_rf162_la_sobretension_de_la_fuente_no_es_culpa_de_la_obra():
    """042:RF-162 — AL209 de Pisco (2026-12-12): la salida a 1,058 p.u. desde la SET; una obra que quita caída lleva la
    carga nueva de cabecera hacia la tensión de la fuente. Si ya estaba sobre el máximo sin la carga y la obra no la sube
    más de la tolerancia, cumple; si la sube más, o la barra estaba dentro, no."""
    hi = P.tension_max_pu
    sin = _flujo({'N': hi + 0.008, 'A': 1.0}, {})
    assert eo.cumple(sin, _flujo({'N': hi + 0.008, 'A': 1.0}, {}), ['N'], P) == (True, [])
    ok, motivos = eo.cumple(sin, _flujo({'N': hi + 0.008 + P.tolerancia_pu + 0.002, 'A': 1.0}, {}), ['N'], P)
    assert not ok and any('carga nueva en N' in m for m in motivos)
    ok, motivos = eo.cumple(_flujo({'N': 1.0}, {}), _flujo({'N': hi + 0.005}, {}), ['N'], P)
    assert not ok and any('carga nueva en N' in m for m in motivos)
    # Sin la barra en «Sin proyecto» (la crea la carga), el límite es estricto.
    ok, _m = eo.cumple(_flujo({'A': 1.0}, {}), _flujo({'N': hi + 0.005, 'A': 1.0}, {}), ['N'], P)
    assert not ok


def test_042_rf177_la_sobretension_de_la_barra_de_la_set_no_es_de_la_obra():
    """042:RF-177 — IN112 de Ica (2026-12-12): el paso a 22,9 kV por una celda en B_SET44_22_9kV, que ya trabaja a 1,0566
    p.u., dejó sus cargas en norma y sus barras de cabecera a 1,051-1,057; se descartaba por «sale de los límites». Hasta
    la tensión de la fuente con la variante, cumple; por encima de ella, o con la fuente dentro de la norma, no."""
    sin = _flujo({'C': 1.010, 'N': 0.896}, {})
    con = {**_flujo({'C': 1.0566, 'N': 1.011}, {}), 'fuentes': {'IN112': 1.0566}}
    assert eo.cumple(sin, con, ['N'], P) == (True, [])
    mas = {**_flujo({'C': 1.0566 + P.tolerancia_pu + 0.003, 'N': 1.011}, {}), 'fuentes': {'IN112': 1.0566}}
    ok, motivos = eo.cumple(sin, mas, ['N'], P)
    assert not ok and any('C sale de los límites' in m for m in motivos)
    dentro = {**_flujo({'C': 1.055, 'N': 1.011}, {}), 'fuentes': {'IN112': 1.03}}
    ok, motivos = eo.cumple(sin, dentro, ['N'], P)
    assert not ok and any('C sale de los límites' in m for m in motivos)
    # En el horizonte (042:RF-74), igual: hasta la tensión de la fuente no es motivo; por encima, sí.
    assert eo.definitiva({**_flujo({'C': 1.0505}, {}), 'fuentes': {'IN112': 1.0566}}, P) == (True, [])
    assert not eo.definitiva({**_flujo({'C': 1.0505}, {}), 'fuentes': {'IN112': 1.03}}, P)[0]
    assert not eo.definitiva({**_flujo({'C': 1.07}, {}), 'fuentes': {'IN112': 1.0566}}, P)[0]
    # La carga nueva a la tensión de la fuente tampoco es culpa de la obra.
    assert eo.cumple(sin, {**_flujo({'C': 1.02, 'N': 1.056}, {}), 'fuentes': {'IN112': 1.0566}}, ['N'], P) == (True, [])

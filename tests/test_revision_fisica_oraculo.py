"""Revisión física en el oráculo de «Con proyecto» y cargas sin dueño (spec 087, RF-89 a RF-91).

Caso real (2026-12-09): «Con proyecto» de un sistema de 30 alimentadores no convergía antes de ninguna obra. El oráculo
solo sabía culpar a cargas nuevas y, si ni sin ellas convergía, se rendía; la web decía «hay que corregir la red de
partida» y nadie la corregía. DIgSILENT halló que lo impedía una carga de una corrida anterior cuyo alimentador tenía sus
obras conservadas, así que se apartó solo para medir y se quedó sin dueño. Usuario: «el oráculo debe verlo todo» y «nada
debe quedar apartado». Las pruebas usan redes sintéticas, dobles de DIgSILENT y nombres sintéticos.
"""
from __future__ import annotations

import math

import pytest

pytest.importorskip('scipy')

from convertersmartgrid.adaptadores import optimizacion_oraculo as oo  # noqa: E402
try:
    from convertersmartgrid.adaptadores import revision_fisica as rf  # noqa: E402
except ImportError:                                                     # sin el arreglo: la prueba falla por aserción
    rf = None
from convertersmartgrid.aplicacion import obras_pf as dom  # noqa: E402
from convertersmartgrid.presentacion.web import services  # noqa: E402
from test_escalera_partida_no_converge import FEEDERS, _Ctx, _escalera, _ws  # noqa: E402

#: Fichas sintéticas de transformadores de SED: [Po W, Pc W, Io %, uk %] por kVA.
FICHAS = {'umbral_carga_pct': 80, 'tablas': [{'norma': 'Ficha sintética', 'codigo': 'FS', 'kv_min': 0, 'kv_max': 17.5,
                                              'fichas': {'50': [150, 800, 3.0, 4.0], '400': [700, 4500, 2.0, 4.0],
                                                         '630': [1000, 6500, 2.0, 4.0]}}]}
TIPOS = {'AL_35': {'rline': 0.9, 'xline': 0.4, 'sline': 0.15}, 'AL_70': {'rline': 0.45, 'xline': 0.38, 'sline': 0.22},
         'MAL_CERO': {'rline': 0.0, 'xline': 0.0, 'sline': 0.30}}


def _id(nombre: str, clase: str) -> str:
    return f'{clase}:Red:\\Proy\\{nombre}.{clase}'


def _barra(nombre: str, kv: float, p: float = 0.0, q: float = 0.0, fuente: bool = False) -> tuple[str, dict]:
    return _id(nombre, 'ElmTerm'), {'kv': kv, 'p_mw': p, 'q_mvar': q, 'fuente': fuente,
                                     **({'v_pu': 1.0} if fuente else {})}


def _linea(nombre, a, b, r, x, inom, largo, clase='ElmLne', cerrada=True):
    return {'id': _id(nombre, clase), 'clase': clase, 'desde': _id(a, 'ElmTerm'), 'hasta': _id(b, 'ElmTerm'),
            'r_ohm': r, 'x_ohm': x, 'inom_ka': inom, 'largo_km': largo, 'cerrada': cerrada}


def _trafo(nombre, alta, baja, kva=50.0):
    z = 0.04 * 10.0 ** 2 / (kva / 1000.0)                  # uk 4 % en ohmios del lado de alta
    return {'id': _id(nombre, 'ElmTr2'), 'clase': 'ElmTr2', 'desde': _id(alta, 'ElmTerm'),
            'hasta': _id(baja, 'ElmTerm'), 'r_ohm': z * 0.2, 'x_ohm': z * 0.98, 'cerrada': True,
            'inom_ka': kva / 1000.0 / (math.sqrt(3) * 10.0), 'u_desde_kv': 10.0, 'u_hasta_kv': 0.4, 'unidades': 1,
            'tipo': {'strn': kva / 1000.0, 'uktr': 4.0}}


# =========================================================================== RF-89: elemento por elemento
def test_087_rf89_la_revision_halla_cada_elemento_y_no_culpa_acopladores_ni_puentes():
    """087:RF-89 — un tramo con largo y sin impedancia, otro sin capacidad, un transformador de SED con su carga existente
    seis veces su nominal, una isla con carga y un tramo entre barras de distinta tensión, cada uno con su corrección; el
    acoplador y el puente sin largo (z≈0, inom 0, 082:RF-31) no son errores."""
    nodos = dict([_barra('S', 10.0, fuente=True), _barra('A', 10.0, 0.1, 0.02), _barra('B', 10.0, 0.1, 0.02),
                  _barra('C', 10.0), _barra('D', 10.0), _barra('E', 10.0, 0.05, 0.01), _barra('BT', 0.4, 0.29, 0.07),
                  _barra('X', 0.4), _barra('ISL', 10.0, 0.05, 0.01)])
    ramas = [_linea('L_OK', 'S', 'A', 1.0, 1.0, 0.2, 1.0), _linea('L_CERO', 'A', 'B', 0.0, 0.0, 0.2, 1.5),
             _linea('PUENTE', 'B', 'C', 0.0, 0.0, 0.0, 0.0), _linea('ACOPLA', 'C', 'D', 0.0, 0.0, 0.0, 0.0, 'ElmCoup'),
             _linea('L_SIN_I', 'D', 'E', 0.5, 0.4, 0.0, 0.8), _trafo('TR', 'B', 'BT'),
             _linea('L_MAL', 'A', 'X', 0.1, 0.1, 0.1, 0.1),
             _linea('ABIERTO', 'D', 'ISL', 0.0, 0.0, 0.0, 0.0, 'ElmCoup', cerrada=False)]
    assert rf is not None, 'falta la revisión física del oráculo (087:RF-89)'
    assert hasattr(services, '_obras_de_correccion'), 'la web no prepara las obras de corrección (087:RF-90)'
    hallazgos = rf.revisar({'nodos': nodos, 'ramas': ramas}, tipos=TIPOS, fichas=FICHAS,
                           semillas={_id('A', 'ElmTerm'): 'F1'})
    por = {h['elemento']: h for h in hallazgos}
    assert {e: h['clase'] for e, h in por.items()} == {
        'L_CERO': 'impedancia_nula', 'L_SIN_I': 'sin_capacidad', 'TR': 'transformador_sobrecargado',
        'L_MAL': 'tension_distinta', 'ISL': 'isla'}, por
    # El tramo sin impedancia, con el tipo del catálogo que cubre a sus vecinos (0,2 kA), nunca uno sin impedancia.
    assert por['L_CERO']['obra']['clase'] == 'seccion' and por['L_CERO']['obra']['tipo']['nombre'] == 'AL_70'
    assert por['L_CERO']['obra']['tramos'] == ['L_CERO'] and por['L_CERO']['alimentador'] == 'F1'
    assert por['L_SIN_I']['obra']['tipo']['nombre'] == 'AL_35'
    # El transformador por el de su ficha, que deja su carga existente en el umbral o por debajo.
    o = por['TR']['obra']
    assert o['clase'] == 'transformador' and o['transformador'] == 'TR' and o['kva_antes'] == pytest.approx(50.0)
    assert o['kva'] * o['unidades'] * 0.8 >= math.hypot(290, 70) and o['tipo_nuevo'].startswith('TR_400kVA')
    # Sin obra automática, lo que hay que hacer en DIgSILENT.
    assert por['L_MAL']['obra'] is None and 'mal conectado' in por['L_MAL']['propuesta']
    assert por['ISL']['obra'] is None and 'ABIERTO' in por['ISL']['propuesta']
    assert 'Revisión física' in rf.frase({'hallazgos': hallazgos, 'explica': False})
    # Las obras de corrección valen como obras de la escalera (las valida ``obras_pf.validar_obra``).
    for obra in services._obras_de_correccion(rf.obras_de(hallazgos),
                                              tipos_lista=[{'nombre': 'AL_70', 'origen': 'otro', 'proyecto': 'L'},
                                                           {'nombre': 'AL_35', 'origen': 'proyecto'}]):
        assert dom.validar_obra(obra).clase in ('seccion', 'transformador')


# =========================================================================== RF-89, RF-90: el oráculo corrige en físico
def _cargas_que_no_caben(ora, **kw):
    import inspect

    assert 'fichas' in inspect.signature(oo.cargas_que_no_caben).parameters, \
        'el oráculo no revisa la red en físico antes de culpar a las cargas (087:RF-89)'
    return oo.cargas_que_no_caben(ora, **kw)


def _oraculo(nuevas: list[tuple[str, str, float]], r_tramo: float = 0.5) -> oo.Oraculo:
    """Fuente S a 10 kV, un tramo hasta B y la SED de B con un transformador de 50 kVA que ya lleva 0,9 MW de carga
    existente: con él, «Con proyecto» no converge ni sin las cargas nuevas."""
    extra_b = sum(p for _n, barra, p in nuevas if barra == 'B')
    nodos = dict([_barra('S', 10.0, fuente=True), _barra('B', 10.0, 0.1 + extra_b, 0.02 + extra_b * 0.2),
                  _barra('B_BT', 0.4, 0.9, 0.2)])
    ramas = [_linea('T1', 'S', 'B', r_tramo, r_tramo * 0.75, 0.4, 1.0), _trafo('TR_SED_B', 'B', 'B_BT')]
    return oo.Oraculo({'nodos': nodos, 'ramas': ramas},
                      [{'variacion': n, 'nodo': _id(barra, 'ElmTerm'), 'p_mw': p, 'q_mvar': p * 0.2,
                        'alimentador': 'F1'} for n, barra, p in nuevas], tipos=TIPOS)


def test_087_rf89_rf90_el_transformador_mal_puesto_se_corrige_antes_de_culpar_cargas():
    """087:RF-89 / 087:RF-90 — sin la revisión, el oráculo se rendía («ni sin cargas converge»); con ella halla el
    transformador de la SED con su carga existente muy por encima de su nominal, comprueba que con el de su ficha converge
    con todas las cargas nuevas y no culpa a ninguna."""
    ora = _oraculo([('Carga_P', 'B', 0.05)])
    assert not ora.medir([], 0).converge                   # la red de partida, tal cual, no converge
    r = _cargas_que_no_caben(ora, fichas=FICHAS)
    assert r is not None and r['red_sin_cargas_no_converge'] is False, r
    assert r['culpables'] == [] and r['criterio'] == 'fisica'
    fisica = r['correcciones_fisicas']
    assert fisica['explica'] is True and fisica['converge_con'] is True
    (obra,) = fisica['obras']
    assert obra['clase'] == 'transformador' and obra['transformador'] == 'TR_SED_B' and obra['alimentador'] == 'F1'
    corregido = oo.con_correcciones(ora, fisica['obras'])
    m = corregido.medir([], 1)
    assert m.converge and m.carga_trafos['TR_SED_B'] <= 100.0


def test_087_rf90_con_la_red_corregida_se_buscan_las_cargas_que_no_caben():
    """087:RF-90 — corregido el transformador, la red converge sin cargas nuevas; la carga grande sigue sin caber y es la
    única culpable, buscada sobre la red corregida; la pequeña no se culpa."""
    ora = _oraculo([('Carga_G', 'B', 6.0), ('Carga_P', 'B', 0.05)], r_tramo=5.0)
    r = _cargas_que_no_caben(ora, fichas=FICHAS)
    assert r['red_sin_cargas_no_converge'] is False and r['culpables'] == ['Carga_G'], r
    assert r['correcciones_fisicas']['explica'] is True
    assert r['correcciones_fisicas']['converge_sin_cargas_con'] is True


def test_087_rf89_sin_nada_fisico_que_lo_explique_sigue_el_camino_de_las_cargas():
    """087:RF-89 — sin fichas no hay transformador que proponer: la revisión lo dice y el oráculo sigue como antes (la red
    de partida no converge, RF-80)."""
    r = _cargas_que_no_caben(_oraculo([('Carga_P', 'B', 0.05)]))
    assert r['red_sin_cargas_no_converge'] is True and r['culpables'] == []
    assert r.get('correcciones_fisicas'), 'el oráculo no dice lo que halló en físico (087:RF-89)'
    assert r['correcciones_fisicas']['explica'] is False
    (h,) = r['correcciones_fisicas']['hallazgos']
    assert h['clase'] == 'transformador_sobrecargado' and 'fichas' in h['propuesta']


# =========================================================================== RF-90: la web aplica antes de la escalera
def test_087_rf90_la_web_aplica_la_correccion_en_con_proyecto_antes_de_ninguna_escalera(monkeypatch, tmp_path):
    """087:RF-90 — lo que el oráculo comprobó se aplica en «Con proyecto» como obra de corrección, con su variación y sin
    ajustes del flujo (origen propio, RF-81), antes de medir ninguna escalera; el resultado lo dice con su hallazgo."""
    hechos, _lecturas = _escalera(monkeypatch, tmp_path)
    obra = {'clase': 'transformador', 'alimentador': 'F2', 'casos': ['Con proyecto'], 'sed': 'SED_9',
            'transformador': 'TR_SED_9', 'kva': 400.0, 'unidades': 1, 'po_w': 700.0, 'pc_w': 4500.0, 'io_pct': 2.0,
            'uk_pct': 4.0, 'tipo_nuevo': 'TR_400kVA_FS_10-400V'}
    hallazgo = {'clase': 'transformador_sobrecargado', 'elemento': 'TR_SED_9', 'alimentador': 'F2',
                'detalle': 'el transformador TR_SED_9 de 50 kVA lleva 300 kVA de carga existente (600 %)',
                'obra': obra, 'propuesta': 'el transformador TR_SED_9 por 1 × 400 kVA'}

    def seleccion(*_a, partida=None, **_k):
        partida['oraculo_converge'] = False
        partida['oraculo'] = {'red_sin_cargas_no_converge': False, 'culpables': [], 'por_que': {}, 'criterio': 'fisica',
                              'correcciones_fisicas': {'explica': True, 'converge_con': True, 'hallazgos': [hallazgo],
                                                       'obras': [obra]}}
        return {}

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    anadidas, ejecutadas = [], []
    monkeypatch.setattr(services, 'obra_anadir', lambda ws, o: anadidas.append(dict(o)) or {'id': f'o{len(anadidas)}'})

    def ejecutar(ws, ctx, project, feeders, ids, otro, *, simular, origen=None, **k):
        ejecutadas.append({'feeders': list(feeders), 'ids': list(ids), 'origen': origen, 'antes_de': len(hechos),
                           'simular': simular})
        return {'informe': {'obras': [{'obra': 1, 'variacion': 'Obra_transformador_F2',
                                       'casos_activos': ['Con proyecto 2026']}]}}

    monkeypatch.setattr(services, 'obras_ejecutar', ejecutar)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert ejecutadas, 'la corrección física no se aplicó en DIgSILENT (087:RF-90)'
    (e,) = ejecutadas
    assert e['antes_de'] == 0 and e['simular'] is False and e['feeders'] == ['F2']
    assert e['origen'] == services.ORIGEN_CORRECCION and anadidas[0]['transformador'] == 'TR_SED_9'
    (hecha,) = r['correcciones_fisicas']['aplicadas']
    assert hecha['confirmada'] is True and hecha['variaciones'] == ['Obra_transformador_F2']
    assert r['correcciones_fisicas']['hallazgos'][0]['elemento'] == 'TR_SED_9'
    assert any('corrección física' in t and 'TR_SED_9' in t and 'confirma' in t for t in ctx.textos), ctx.textos


# =========================================================================== RF-91: ninguna carga sin dueño
def _con_carga_previa(monkeypatch, tmp_path, *, cumple_f4: bool):
    """F4 no está en el trabajo (sus obras se conservaron) y su carga de una corrida anterior impide converger."""
    hechos, _lecturas = _escalera(monkeypatch, tmp_path)
    previas = services._cargas_nuevas_aplicadas(None, 'P')
    previas.append({'sed': 'SF4', 'alimentador': 'F4', 'kw': 900.0, 'variacion': 'Carga_SF4_F4_previa',
                    'lat': -14.0, 'lon': -76.0})
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda ws, project: [dict(c) for c in previas])

    def seleccion(*_a, partida=None, **_k):
        partida['oraculo_converge'] = False
        partida.setdefault('oraculo', {'red_sin_cargas_no_converge': True, 'culpables': [], 'por_que': {}})
        return {}

    def comprobar(ws, ctx, project, f0, anio, partida, alimentador_de, orden_kw):
        partida.setdefault('culpables', {})['Carga_SF4_F4_previa'] = alimentador_de['Carga_SF4_F4_previa']

    previo_escalera = services.obras_escalera

    def escalera(ws, ctx, project, feeders, **k):
        if feeders[0] == 'F4' and not cumple_f4:
            hechos.append(('aplica' if k.get('aplicar') else 'evalua', 'F4'))
            return {'alimentadores': [{'alimentador': 'F4', 'tabla': [{'nombre': 'terna', 'factible': False}]}]}
        return previo_escalera(ws, ctx, project, feeders, **k)

    monkeypatch.setattr(services, '_seleccion_por_oraculo', seleccion)
    monkeypatch.setattr(services, '_comprobar_partida', comprobar)
    monkeypatch.setattr(services, 'obras_escalera', escalera)
    return hechos


def test_087_rf91_la_carga_de_un_alimentador_con_obras_conservadas_reabre_su_escalera(monkeypatch, tmp_path):
    """087:RF-91 — la carga de F4 (fuera del trabajo, con sus obras conservadas) impide converger: F4 reabre su escalera
    para ella, la primera, y su obra la corrige; el informe lo dice y no queda «pendiente» ni apartada."""
    hechos = _con_carga_previa(monkeypatch, tmp_path, cumple_f4=True)
    ctx = _Ctx()
    r = services.escalera_por_alimentador(_ws(tmp_path), ctx, 'P', FEEDERS)
    assert hechos and hechos[0] == ('evalua', 'F4'), hechos
    assert r['reabiertos'] == ['F4']
    (fila,) = r['no_caben']
    assert fila['variacion'] == 'Carga_SF4_F4_previa' and fila['alimentador'] == 'F4'
    assert 'corregida' in fila['cambio'] and 'obra de F4' in fila['cambio'], fila
    assert any('reabre su escalera' in t and 'Carga_SF4_F4_previa' in t for t in ctx.textos), ctx.textos


def test_087_rf91_si_ninguna_obra_de_su_alimentador_basta_va_a_la_set_nueva(monkeypatch, tmp_path):
    """087:RF-91 / 087:RF-79 — si la escalera reabierta de F4 no la deja converger, la carga va a la SET nueva."""
    _con_carga_previa(monkeypatch, tmp_path, cumple_f4=False)
    r = services.escalera_por_alimentador(_ws(tmp_path), _Ctx(), 'P', FEEDERS)
    (fila,) = r['no_caben']
    assert 'SET nueva' in fila['cambio'], fila
    assert 'SF4' in [c['sed'] for c in r['a_set_nueva']]

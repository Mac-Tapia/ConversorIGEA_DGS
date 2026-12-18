"""Spec 004: ``tools/cargas_pf.py`` contra un DIgSILENT simulado (``fake_pf``).

DIgSILENT no se puede ejecutar en la suite (P11): estas pruebas comprueban la lógica del
guion —qué coincide, dónde se conecta, qué se escribe y en qué etapa— con objetos que
imitan la API. La prueba real la hace el usuario.
"""
from __future__ import annotations

import json
import math
import random
import os

import pytest

import fake_pf
from apoyo import cargar_herramienta, contexto_nativo

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion', tools_en_path=True)


def _demanda(sed, kw, kvar, hoja=''):
    return {'sed': sed, 'hoja': hoja, 'kw': kw, 'kvar': kvar, 'fp': 0.0,
            'plini_mw': kw / 1000.0, 'qlini_mvar': kvar / 1000.0}


def _nueva(sed, **extra):
    fila = {'sed': sed, 'hoja': '', 'alimentador': '', 'barra': '', 'lat': None, 'lon': None,
            'kva_instalado': 160.0, 'kw': 80.0, 'kvar': 30.0, 'fp': 0.0, 'tipo_linea': '',
            'tension_bt_kv': None}
    fila.update(extra)
    fila.update(plini_mw=fila['kw'] / 1000.0, qlini_mvar=fila['kvar'] / 1000.0)
    return fila


def _plan(feeders, demandas=(), nuevas=(), variacion='Cargas_20261008_120000'):
    return {'project': 'P', 'feeders': list(feeders), 'stamp': '20261008_120000',
            'variacion': variacion, 'demandas': list(demandas), 'nuevas': list(nuevas),
            'native_action_context': contexto_nativo('P', list(feeders), 'cargas'),
            # 015:RF-17: la web solo manda aplicar con el «Caso base» verificado.
            'caso_base_sin_verificar': {}}


def _carga(app, nombre):
    return next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == nombre)


# =========================================================================== variación
def _ver_cargas(app):
    """Activa las variaciones de las cargas nuevas para inspeccionar lo que crearon: el
    guion las deja desactivadas al terminar (007:RF-17)."""
    for v in app.carpetas['scheme'].GetContents('*.IntScheme'):
        if v.loc_name.startswith('Carga_'):
            v.Activate()


def test_cada_carga_en_su_variacion_y_las_demandas_en_el_escenario(guion):
    """004:RF-3 / 007:RF-9 / 015:RF-27 / 015:RF-29 — cada carga nueva va a su variación, en
    «Con proyecto», con el escenario apagado mientras se crea; las demandas, al escenario
    de «Sin proyecto» y al de «Con proyecto», sin variación. El escenario del operador
    queda en el «Caso base»."""
    app = fake_pf.proyecto(escenario=True)
    plan = _plan(['F1', 'F2'], [_demanda('F1_S1', 120, 40), _demanda('F2_S2', 90, 10)],
                 [_nueva('N1', barra='F1_B2')])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    variaciones = {v.loc_name: v for v in app.carpetas['scheme'].GetContents('*.IntScheme')}
    assert set(variaciones) == {'Carga_N1_F1_20261008_120000'}
    etapa_n1 = variaciones['Carga_N1_F1_20261008_120000'].GetContents('*.IntSstage')[0]
    escritas = [e for e in app.escrituras if e[0].GetClassName() in ('ElmLod', 'ElmTerm', 'ElmLne')]
    demandas = [e for e in escritas if e[0].loc_name in ('F1_S1', 'F2_S2')]
    nuevas = [e for e in escritas if 'N1' in e[0].loc_name]
    assert demandas and all(e[3] is None and e[4] is not None for e in demandas)
    assert {e[4].loc_name for e in demandas} == {'Sin proyecto', 'Con proyecto'}
    assert nuevas and all(e[3] is etapa_n1 and e[4] is None for e in nuevas)
    assert app.escenario is not None and app.escenario.loc_name == 'Operador'


def test_las_demandas_se_ven_con_el_escenario_de_sin_proyecto(guion):
    """004:RF-54 / 015:RF-19 / 015:RF-27 — con el escenario guardando las demandas, la
    actualizada manda en «Sin proyecto» y en «Con proyecto»; el escenario del operador, en
    el «Caso base», no cambia."""
    app = fake_pf.proyecto(escenario=True)
    app.escenario_manda = True
    app.escenario.fotografiar()
    operador = app.escenario
    carga = next(o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'F1_S1')
    antes = carga.plini
    plan = _plan(['F1'], [_demanda('F1_S1', 120, 40)], [])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    assert sorted(g['escenario'] for g in informe['escenarios']) == ['Con proyecto', 'Sin proyecto']
    assert operador.guardados == 0
    for caso in app.carpetas['study'].GetContents('*.IntCase'):
        caso.Activate()
        esperado = antes if caso.loc_name == 'Caso base' else 0.120
        assert carga.plini == pytest.approx(esperado), caso.loc_name


def test_nombre_de_variacion_libre_si_ya_existe(guion):
    """004:RF-4 — si el nombre ya existe en el proyecto se usa otro, sin pasar de 40."""
    app = fake_pf.proyecto()
    base = 'X' * 40
    app.carpetas['scheme'].CreateObject('IntScheme', base)
    app.carpetas['scheme'].CreateObject('IntScheme', base[:38] + '_2')
    libre = guion.nombre_libre(app.carpetas['scheme'], 'IntScheme', base)
    assert libre == base[:38] + '_3' and len(libre) <= 40


def test_un_alimentador_es_un_lote_de_uno(guion):
    """004:RF-5 — el mismo guion y el mismo informe para uno que para varios."""
    rng = random.Random(SEMILLA)
    alims = [f'A{i}' for i in range(rng.randint(2, 7))]
    app = fake_pf.proyecto(alimentadores=alims, cargas_por_alim=rng.randint(1, 5))
    uno, _ = guion.ejecutar(app, _plan(alims[:1], [_demanda(f'{alims[0]}_S1', 5, 1)]), simular=False)
    app = fake_pf.proyecto(alimentadores=alims)
    todos, _ = guion.ejecutar(app, _plan(alims, [_demanda(f'{a}_S1', 5, 1) for a in alims]),
                              simular=False)
    assert [f['feeder'] for f in uno['feeders']] == alims[:1]
    assert [f['feeder'] for f in todos['feeders']] == alims, f'semilla {SEMILLA}'
    assert set(uno['feeders'][0]) == set(todos['feeders'][0])


# =========================================================================== demandas
def test_demanda_que_coincide_se_actualiza(guion):
    """004:RF-6 — la carga de la SED en el alimentador elegido toma la demanda pedida."""
    app = fake_pf.proyecto()
    informe, rc = guion.ejecutar(app, _plan(['F1'], [_demanda('F1_S2', 250, 80)]), simular=False)
    carga = _carga(app, 'F1_S2')
    assert rc == 0
    assert carga.plini == pytest.approx(0.25)
    assert carga.qlini == pytest.approx(0.08)
    assert [a['sed'] for a in informe['feeders'][0]['actualizadas']] == ['F1_S2']


def test_demanda_sin_coincidencia_se_omite_y_sigue(guion):
    """004:RF-7 — una SED que no está en el alimentador se omite, se lista y no para nada."""
    app = fake_pf.proyecto()
    plan = _plan(['F1'], [_demanda('NO_EXISTE', 1, 0), _demanda('F2_S1', 1, 0),
                          _demanda('F1_S1', 7, 2)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0
    assert {o['sed'] for o in informe['sin_alimentador']} == {'NO_EXISTE', 'F2_S1'}
    assert _carga(app, 'F1_S1').plini == pytest.approx(0.007)


def test_demanda_ambigua_no_se_escribe(guion):
    """004:RF-8 — dos cargas con el mismo nombre en el alimentador: ambigua, sin tocar."""
    app = fake_pf.proyecto(alimentadores=('F1',))
    alim = app.proyecto.GetContents('*.ElmFeeder', 1)[0]
    otra = alim.GetParent().CreateObject('ElmLod', 'F1_S1')
    alim._objs.append(otra)
    app.escrituras.clear()
    informe, _rc = guion.ejecutar(app, _plan(['F1'], [_demanda('F1_S1', 99, 9)]), simular=False)
    assert [a['sed'] for a in informe['ambiguas']] == ['F1_S1']
    assert not [e for e in app.escrituras if e[0].GetClassName() == 'ElmLod']


@pytest.mark.parametrize('modo', ['PC', 'PQ'])
def test_escritura_por_modo_con_signo_de_q_y_relectura(guion, modo):
    """004:RF-9 — solo las entradas del modo, Q capacitiva con su signo, y releída.

    En el simulado, escribir S en modo P–cos φ recalcula P: si el guion escribiera los
    cuatro valores, la relectura daría otra P y la prueba fallaría.
    """
    app = fake_pf.proyecto(alimentadores=('F1',))
    carga = _carga(app, 'F1_S1')
    object.__setattr__(carga, 'mode_inp', modo)
    informe, rc = guion.ejecutar(app, _plan(['F1'], [_demanda('F1_S1', 300, -100)]), simular=False)
    assert rc == 0, informe
    assert carga.plini == pytest.approx(0.3)
    assert carga.qlini == pytest.approx(-0.1)
    escritos = {e[1] for e in app.escrituras if e[0] is carga}
    assert 'slini' not in escritos
    if modo == 'PC':
        assert carga.pf_recap == 1


def test_escritura_por_modo_sin_simulado(guion):
    """004:RF-9 — en SC, SP y QC se escriben solo sus dos entradas."""
    class Carga:
        i_sym = 0
        pf_recap = 0

    for modo, esperados in (('SC', {'slini', 'coslini', 'pf_recap'}), ('SP', {'slini', 'plini'}),
                            ('QC', {'qlini', 'coslini', 'pf_recap'})):
        c = Carga()
        c.mode_inp = modo
        guion.escribir_carga(c, 0.3, -0.1)
        assert set(vars(c)) - {'mode_inp'} == esperados, modo
        if 'slini' in esperados:
            assert c.slini == pytest.approx(math.hypot(0.3, 0.1))


def test_carga_monofasica_escribe_tambien_su_plini(guion):
    """054:RF-7 — una SED de menos de tres fases (i_sym=1, «1PH PH-E») consume las entradas de
    su modo: se escriben con la fase (en NJA292, 2026-11-01, quedaba la plini de la importación;
    en 0205, FP 1). La trifásica desequilibrada sigue con sus fases sin tocar su plini."""
    class Carga:
        i_sym = 1
        mode_inp = 'PC'
        pf_recap = 0

    mono = Carga()
    # DIgSILENT guarda las fases vacías como 8·10⁻¹¹, no como 0.
    mono.plinir, mono.plinis, mono.plinit = 8.08e-11, 8.08e-11, 0.002
    mono.qlinir, mono.qlinis, mono.qlinit = 0.0, 0.0, 0.0004
    mono.plini, mono.qlini = 0.002, 0.0004
    guion.escribir_carga(mono, 0.005, 0.001)
    assert (mono.plinit, mono.plini) == pytest.approx((0.005, 0.005))
    assert mono.coslini == pytest.approx(0.005 / math.hypot(0.005, 0.001))   # PC: P y cos φ
    tri = Carga()
    tri.plinir = tri.plinis = tri.plinit = 0.01
    tri.qlinir = tri.qlinis = tri.qlinit = 0.002
    guion.escribir_carga(tri, 0.06, 0.012)
    assert tri.plinir == pytest.approx(0.02)
    assert 'plini' not in vars(tri) and 'coslini' not in vars(tri)


# =========================================================================== cargas nuevas
def test_carga_nueva_en_la_barra_indicada(guion):
    """004:RF-10 — con barra en la fila, se conecta a ella sin línea de enlace si no hay GPS."""
    app = fake_pf.proyecto()
    informe, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=[_nueva('N1', barra='F2_B3')]),
                                 simular=False)
    assert rc == 0, informe
    creada = informe['feeders'][1]['creadas'][0]
    assert (creada['alimentador'], creada['barra'], creada['criterio']) == ('F2', 'F2_B3', 'barra indicada')
    assert not app.proyecto.GetContents('*.ElmLne', 1)[-1].loc_name.startswith('LNE_')


def test_barra_que_no_esta_en_el_proyecto_cae_a_las_coordenadas(guion):
    """004:RF-50 — la «BARRA» de un libro de planificación es la de la subestación: con
    coordenadas, la carga se ubica por ellas y se anota; sin ellas, no se crea."""
    app = fake_pf.proyecto(cargas_por_alim=4)
    destino = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F2_B3')
    nuevas = [_nueva('N1', barra='B 10 kV', lat=destino.GPSlat + 0.0003, lon=destino.GPSlon),
              _nueva('N2', barra='B 10 kV')]
    informe, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=nuevas), simular=False)
    assert rc == 0, informe
    creada = informe['feeders'][1]['creadas'][0]
    assert (creada['sed'], creada['barra'], creada['criterio']) == ('N1', 'F2_B3', 'barra más cercana por GPS')
    assert [n['sed'] for n in informe['no_creadas']] == ['N2']
    assert creada['nota'] and 'RF-50' in creada['nota']


def test_carga_nueva_en_la_barra_mas_cercana_por_gps(guion):
    """004:RF-11 — sin barra, la más cercana a sus coordenadas, con línea de esa longitud."""
    app = fake_pf.proyecto(cargas_por_alim=4)
    destino = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F2_B3')
    lat, lon = destino.GPSlat + 0.0003, destino.GPSlon
    informe, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=[_nueva('N1', lat=lat, lon=lon)]),
                                 simular=False)
    assert rc == 0, informe
    creada = informe['feeders'][1]['creadas'][0]
    assert creada['barra'] == 'F2_B3' and creada['criterio'] == 'barra más cercana por GPS'
    assert creada['distancia_m'] == pytest.approx(33.4, abs=0.5)
    _ver_cargas(app)
    linea = next(o for o in app.proyecto.GetContents('*.ElmLne', 1) if o.loc_name == 'LNE_N1')
    assert linea.dline == pytest.approx(creada['distancia_m'] / 1000.0)


def test_tipo_de_linea_de_la_fila_o_de_la_red(guion):
    """004:RF-12 — el tipo de la fila si existe en el proyecto; si no, el de una línea de
    la barra. Nunca un tipo nuevo con R y X a cero."""
    app = fake_pf.proyecto()
    b = next(x for x in app.proyecto.GetContents('*.ElmTerm', 1) if x.loc_name == 'F1_B1')
    # A unos 44 m: a 25 m o menos no hay cable ni, por tanto, tipo de línea (016:RF-88).
    cerca = dict(lat=b.GPSlat + 0.0004, lon=b.GPSlon)
    # La segunda al otro lado de la barra, a unos 110 m de la primera: a 25 m o menos sería duplicada (099:RF-14).
    otra = dict(lat=b.GPSlat - 0.0006, lon=b.GPSlon)
    plan = _plan(['F1'], nuevas=[_nueva('N1', tipo_linea='AAAC_F2', **cerca),
                                 _nueva('N2', tipo_linea='NO_EXISTE', **otra)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    tipos = {c['sed']: (c['tipo_linea'], c['origen_tipo_linea']) for c in informe['feeders'][0]['creadas']}
    assert tipos == {'N1': ('AAAC_F2', 'de la fila'), 'N2': ('AAAC_F1', 'de la red')}
    assert len(app.proyecto.GetContents('*.TypLne', 1)) == 2


def test_tensiones_y_frecuencia_del_proyecto(guion):
    """004:RF-13 — MT de la barra, BT de la fila o de los trafos del alimentador, Hz de la red."""
    app = fake_pf.proyecto(frnom=50.0)
    plan = _plan(['F1'], nuevas=[_nueva('N1', barra='F1_B1', kva_instalado=630),
                                 _nueva('N2', barra='F1_B2', tension_bt_kv=0.23)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    por_sed = {c['sed']: c for c in informe['feeders'][0]['creadas']}
    assert (por_sed['N1']['tension_mt_kv'], por_sed['N1']['tension_bt_kv']) == (10.0, 0.38)
    assert por_sed['N2']['tension_bt_kv'] == 0.23
    nuevo = next(t for t in app.proyecto.GetContents('*.TypTr2', 1) if t.loc_name.startswith('TR_630'))
    assert nuevo.frnom == 50.0


def test_sin_tension_de_baja_no_se_crea(guion):
    """004:RF-13 / RF-16 — sin BT en la fila ni trafos en el alimentador, no se inventa."""
    app = fake_pf.proyecto(con_trafos=False)
    informe, _rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', barra='F1_B1')]),
                                  simular=False)
    assert [n['sed'] for n in informe['no_creadas']] == ['N1']
    assert 'tensión de baja' in informe['no_creadas'][0]['motivo']


def test_carga_nueva_escrita_como_demanda_y_dibujada(guion):
    """004:RF-14 — P y cos φ de entrada (modo PC), releída, y en el diagrama de su barra."""
    app = fake_pf.proyecto()
    b = next(x for x in app.proyecto.GetContents('*.ElmTerm', 1) if x.loc_name == 'F1_B2')
    plan = _plan(['F1'], nuevas=[_nueva('N1', kw=120, kvar=-40, lat=b.GPSlat + 0.0004, lon=b.GPSlon)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    _ver_cargas(app)
    carga = _carga(app, 'N1')
    assert carga.plini == pytest.approx(0.12) and carga.qlini == pytest.approx(-0.04)
    assert 'slini' not in {e[1] for e in app.escrituras if e[0] is carga}
    creada = informe['feeders'][0]['creadas'][0]
    assert creada['error_relectura'] is None
    assert creada['dibujo']['dibujada'] is True
    simbolos = {g.sSymNam for g in app.proyecto.GetContents('*.IntGrf', 1)
                if getattr(g, 'pDataObj', None) is not None and 'N1' in g.pDataObj.loc_name}
    # 118:RF-65: la barra de media va dentro de la SED y, como en el DGS, no lleva símbolo propio.
    assert {'d_lin', 'SecSubProd'} <= simbolos and 'PointTerm' not in simbolos


def test_carga_nueva_que_ya_existe_no_se_crea(guion):
    """004:RF-15 — una SED que ya está en el alimentador no se duplica."""
    app = fake_pf.proyecto()
    informe, _rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('F1_S1', barra='F1_B1')]),
                                  simular=False)
    assert informe['no_creadas'] == [{'sed': 'F1_S1', 'motivo': 'ya existe en el alimentador'}]
    assert len([o for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'F1_S1']) == 1


def test_carga_no_conectable_se_omite_y_siguen_las_demas(guion):
    """004:RF-16 — sin GPS en las barras, la carga sin barra se omite con motivo; las demás siguen."""
    app = fake_pf.proyecto(con_gps=False)
    plan = _plan(['F1'], nuevas=[_nueva('N1', lat=-14.0, lon=-75.7), _nueva('N2', barra='F1_B1'),
                                 _nueva('N3', barra='NO_ESTA')])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0
    motivos = {n['sed']: n['motivo'] for n in informe['no_creadas']}
    assert set(motivos) == {'N1', 'N3'}
    assert 'GPS' in motivos['N1'] and 'NO_ESTA' in motivos['N3']
    assert [c['sed'] for c in informe['feeders'][0]['creadas']] == ['N2']


def test_mas_cercana_solo_en_media_y_antes_la_de_la_red(guion):
    """004:RF-48 — la barra de BT de una SED, aunque esté justo en el punto, no se elige; y
    la barra MT interna de una SED con el mismo GPS que su nodo cede ante el nodo."""
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=3)
    alim = app.proyecto.GetContents('*.ElmFeeder', 1)[0]
    nodo = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B2')
    punto = dict(lat=nodo.GPSlat + 0.0002, lon=nodo.GPSlon)
    sed = nodo.GetParent().CreateObject('ElmSubstat', 'SED_X')
    baja = sed.CreateObject('ElmTerm', 'A_BT')          # «A…» gana a «F1_B2» por nombre
    baja.uknom, baja.GPSlat, baja.GPSlon = 0.38, punto['lat'], punto['lon']
    interna = sed.CreateObject('ElmTerm', 'A_MT')
    interna.uknom, interna.GPSlat, interna.GPSlon = 10.0, nodo.GPSlat, nodo.GPSlon
    alim._objs.extend([sed, baja, interna])
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[_nueva('N1', **punto)]), simular=True)
    assert rc == 0, informe
    assert informe['feeders'][0]['crearian'][0]['barra'] == 'F1_B2'


def test_la_sed_nueva_lleva_su_gps(guion):
    """004:RF-49 — la SED, sus barras y su carga con el GPS de la fila o, sin él, el de la barra."""
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=3)
    b1 = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B1')
    punto = (b1.GPSlat + 0.0004, b1.GPSlon)
    plan = _plan(['F1'], nuevas=[_nueva('N1', lat=punto[0], lon=punto[1]), _nueva('N2', barra='F1_B3')])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    _ver_cargas(app)
    b3 = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B3')
    for sed, esperado in (('N1', punto), ('N2', (b3.GPSlat, b3.GPSlon))):
        sub = next(o for o in app.proyecto.GetContents('*.ElmSubstat', 1) if o.loc_name == sed)
        for obj in (sub, *sub.GetContents('*.ElmTerm'), *sub.GetContents('*.ElmLod')):
            assert (obj.GPSlat, obj.GPSlon) == pytest.approx(esperado), (sed, obj.loc_name)


# =========================================================================== ejecución
def test_simular_no_escribe(guion):
    """004:RF-17 — simular informa coincidencias, omitidas y conexión sin tocar el proyecto."""
    app = fake_pf.proyecto(escenario=True)
    plan = _plan(['F1'], [_demanda('F1_S1', 10, 1), _demanda('X', 1, 0)],
                 [_nueva('N1', barra='F1_B1')])
    informe, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 0 and informe['modo'] == 'simular'
    assert not app.escrituras and not app.creados
    f1 = informe['feeders'][0]
    assert [a['sed'] for a in f1['actualizarian']] == ['F1_S1']
    assert [c['barra'] for c in f1['crearian']] == ['F1_B1']
    assert [o['sed'] for o in informe['sin_alimentador']] == ['X']


def test_008_rf29_la_tension_minima_no_cuenta_las_barras_sin_tension(guion):
    """008:RF-29 (como 063:RF-43 y RF-44) — una barra a 0 p.u. es una isla sin fuente, no una caída: la verificación
    daba «vm_min 0,0» en una barra de un tramo fuera de servicio (080 T13, copia VNR-GIS, 17-11). La mínima y la
    máxima se juzgan en media tensión entre las barras con tensión, y las que no la tienen se dicen aparte."""
    app = fake_pf.proyecto()
    barras = app.proyecto.GetContents('*.ElmTerm', 1)
    assert len(barras) >= 4, [b.loc_name for b in barras]
    for b in barras:
        object.__setattr__(b, 'm_u', 0.99)
    object.__setattr__(barras[0], 'm_u', 0.0)              # isla sin fuente
    object.__setattr__(barras[1], 'm_u', 0.97)             # la mínima de verdad en media tensión
    barras[2].uknom = 0.38                                 # una barra de baja: no juzga si hay de media
    object.__setattr__(barras[2], 'm_u', 0.90)
    flujo = guion.flujo_de_carga(app)
    assert flujo['converged'] is True
    assert flujo['vm_min'] == pytest.approx(0.97) and flujo['vm_min_bus'] == barras[1].loc_name, flujo
    assert flujo['vm_max'] == pytest.approx(0.99), flujo
    assert flujo.get('sin_tension') == [barras[0].loc_name], flujo


def test_008_rf29_la_tension_minima_de_cada_alimentador_es_de_media(guion):
    """008:RF-29 por alimentador — ``medir_estado`` juzga la mínima de cada alimentador en media tensión, por el
    ``uknom`` de la barra y no por su nombre: en NA(1) (11-12) NA205 daba 0,857 en SE50096_BT, una barra de baja.
    Una barra sin tensión tampoco es la mínima; sin barras de media, se juzgan las que haya."""
    app = fake_pf.proyecto(alimentadores=('F1',), bt=True)
    alim = next(iter(app.proyecto.GetContents('*.ElmFeeder', 1)))
    bajas = [b for b in app.proyecto.GetContents('*.ElmTerm', 1) if float(b.uknom) < 1.0]
    assert bajas
    for b in bajas:
        if b not in alim._objs:
            alim._objs.append(b)
        object.__setattr__(b, 'm_u', 0.85)                 # la baja cae más, pero no cuenta
    medias = [b for b in app.proyecto.GetContents('*.ElmTerm', 1) if float(b.uknom) >= 1.0]
    for b in medias:
        object.__setattr__(b, 'm_u', 0.99)
    object.__setattr__(medias[0], 'm_u', 0.0)              # isla sin fuente
    object.__setattr__(medias[2], 'm_u', 0.96)             # la mínima de verdad en media
    alims = guion.Alimentadores(app, app.proyecto, ['F1'])
    fila = guion.medir_estado(app, alims, ['F1'])['feeders']['F1']
    assert fila['vm_min'] == pytest.approx(0.96) and fila['vm_min_bus'] == medias[2].loc_name, fila
    for b in medias:                                       # sin media con resultado: la de baja, la que haya
        object.__delattr__(b, 'm_u')
    fila = guion.medir_estado(app, alims, ['F1'])['feeders']['F1']
    assert fila['vm_min'] == pytest.approx(0.85), fila


@pytest.mark.parametrize('alimentadores, bt', [
    (('F1',), False),                                       # un alimentador
    (('F1', 'F2', 'F3'), False),                           # varios
    (('NORTE-01', 'SUR 02', 'C/03', 'ESTE_4', 'OESTE.5'), False),   # un sistema con los nombres de otra empresa
    (('A1', 'A2'), True),                                   # un proyecto con sus barras de baja y sus cabeceras
])
def test_004_rf18_cargas_de_punta_a_punta_en_cualquier_proyecto(guion, alimentadores, bt):
    """004:RF-3, RF-18 y 007:RF-9 — el módulo «Cargas en DIgSILENT» sobre un proyecto que no hizo el conversor (usuario,
    11-12: «puede ser otro proyecto de otra empresa»): con uno, varios o todos los alimentadores de un sistema, y
    nombres de cualquier forma, cada demanda va a su carga existente en «Sin proyecto» y «Con proyecto» sin tocar lo
    físico, cada carga nueva va a su variación propia en su alimentador, y el flujo final converge."""
    app = fake_pf.proyecto(alimentadores=alimentadores, bt=bt, escenario=True)
    nombres = {f.loc_name for f in app.proyecto.GetContents('*.ElmFeeder', 1)}
    assert nombres == set(alimentadores)
    demandas = [_demanda(f'{f}_S1', 100 + 10 * k, 20) for k, f in enumerate(alimentadores)]
    nuevas = [_nueva(f'N{k}', barra=f'{f}_B2') for k, f in enumerate(alimentadores)]
    fisico = {(o.GetClassName(), o.loc_name) for o in app.proyecto.GetContents('*.ElmTr2', 1)}
    fisico |= {(o.GetClassName(), o.loc_name) for o in app.proyecto.GetContents('*.ElmLne', 1)}
    informe, rc = guion.ejecutar(app, _plan(alimentadores, demandas, nuevas), simular=False)
    assert rc == 0, informe
    assert informe['flujo']['converged'] is True, informe['flujo']
    assert not informe.get('sin_alimentador') and not informe.get('ambiguas'), informe
    variaciones = [v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme')
                   if v.loc_name.startswith('Carga_')]
    assert len(variaciones) == len(alimentadores), variaciones
    escritas = [e for e in app.escrituras if e[0].GetClassName() == 'ElmLod'
                and e[0].loc_name in {d['sed'] for d in demandas}]
    assert {e[0].loc_name for e in escritas} == {d['sed'] for d in demandas}
    assert {e[4].loc_name for e in escritas if e[4] is not None} == {'Sin proyecto', 'Con proyecto'}
    # Lo físico de antes sigue ahí: ni un transformador ni un tramo de la red de partida se retira.
    despues = {(o.GetClassName(), o.loc_name) for o in app.proyecto.GetContents('*.ElmTr2', 1)}
    despues |= {(o.GetClassName(), o.loc_name) for o in app.proyecto.GetContents('*.ElmLne', 1)}
    assert fisico <= despues, fisico - despues


def test_flujo_final_con_tensiones_extremas(guion):
    """004:RF-18 — tras aplicar, ComLdf con la variación activa; converge y tensiones."""
    app = fake_pf.proyecto()
    for i, b in enumerate(app.proyecto.GetContents('*.ElmTerm', 1)):
        object.__setattr__(b, 'm_u', 0.95 + 0.01 * i)
    informe, _rc = guion.ejecutar(app, _plan(['F1'], [_demanda('F1_S1', 1, 0)]), simular=False)
    flujo = informe['flujo']
    assert flujo['converged'] is True
    assert flujo['vm_min'] == pytest.approx(0.95) and flujo['vm_min_bus'] == 'F1_B0'
    assert flujo['vm_max'] > flujo['vm_min']
    # 015:RF-27: las demandas no dejan variación; el flujo se lanza sobre «Sin proyecto».
    assert informe['demandas_en'] == 'Sin proyecto'


def test_flujo_que_no_converge_se_informa(guion):
    """004:RF-18 — un ComLdf que falla queda en el informe como no convergente."""
    app = fake_pf.proyecto()
    object.__setattr__(app.ldf, 'rc', 1)
    informe, _rc = guion.ejecutar(app, _plan(['F1'], [_demanda('F1_S1', 1, 0)]), simular=False)
    assert informe['flujo']['converged'] is False


def test_cancelar_termina_el_alimentador_en_curso(guion):
    """004:RF-19 — al cancelar no se empieza otro alimentador; el de curso termina entero."""
    app = fake_pf.proyecto(alimentadores=('F1', 'F2', 'F3'))
    vistos = []

    def cancelado():
        vistos.append(1)
        return len(vistos) > 1          # cancelan mientras se aplica F1

    plan = _plan(['F1', 'F2', 'F3'], [_demanda(f'{f}_S{i}', 1, 0) for f in ('F1', 'F2', 'F3')
                                      for i in (1, 2, 3)])
    informe, _rc = guion.ejecutar(app, plan, simular=False, cancelado=cancelado)
    assert informe['cancelado'] is True
    assert [f['feeder'] for f in informe['feeders']] == ['F1']
    assert len(informe['feeders'][0]['actualizadas']) == 3


def test_cancelar_por_fichero_desde_main(guion, tmp_path, monkeypatch):
    """004:RF-19 — ``--cancel-file`` presente: el guion no empieza ningún alimentador."""
    app = fake_pf.proyecto()
    import sys
    import types

    monkeypatch.setitem(sys.modules, 'powerfactory', types.SimpleNamespace(GetApplicationExt=lambda: app))
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps(_plan(['F1', 'F2'], [_demanda('F1_S1', 1, 0)])), encoding='utf-8')
    flag = tmp_path / 'cancelar.flag'
    flag.write_text('1')
    salida = tmp_path / 'informe.json'
    rc = guion.main(['--plan', str(plan), '--output-json', str(salida), '--cancel-file', str(flag)])
    informe = json.loads(salida.read_text(encoding='utf-8'))
    assert rc == 0 and informe['cancelado'] is True and informe['feeders'] == []


def test_informe_por_alimentador(guion):
    """004:RF-20 — antes y después de cada demanda, omitidas, ambiguas, creadas y no creadas."""
    app = fake_pf.proyecto()
    plan = _plan(['F1', 'F2'], [_demanda('F1_S1', 40, 5), _demanda('Z', 1, 0)],
                 [_nueva('N1', barra='F2_B1'), _nueva('N2')])
    informe, _rc = guion.ejecutar(app, plan, simular=False)
    f1, f2 = informe['feeders']
    act = f1['actualizadas'][0]
    assert act['antes']['plini'] == pytest.approx(0.05) and act['despues']['plini'] == pytest.approx(0.04)
    assert [c['sed'] for c in f2['creadas']] == ['N1']
    assert [n['sed'] for n in informe['no_creadas']] == ['N2']
    assert [o['sed'] for o in informe['sin_alimentador']] == ['Z']
    assert 'ambiguas' in informe


def test_un_alimentador_que_falla_no_para_los_demas(guion):
    """004:RF-21 — un fallo al escribir en F1 se informa y F2 se aplica igual."""
    app = fake_pf.proyecto()
    carga = _carga(app, 'F1_S1')
    object.__setattr__(carga, 'mode_inp', None)

    class Rota(type(carga)):
        def __setattr__(self, name, value):
            if name == 'plini':
                raise RuntimeError('objeto bloqueado')
            super().__setattr__(name, value)

    object.__setattr__(carga, '__class__', Rota)
    object.__setattr__(carga, 'mode_inp', 'PC')
    plan = _plan(['F1', 'F2'], [_demanda('F1_S1', 1, 0), _demanda('F2_S1', 2, 0)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 2
    f1, f2 = informe['feeders']
    assert f1['fallos'] and 'bloqueado' in f1['fallos'][0]['error']
    assert [a['sed'] for a in f2['actualizadas']] == ['F2_S1']


# =========================================================================== spec 005
def test_proyecto_por_su_ruta_en_la_carpeta(guion):
    """005:RF-16 — el guion abre el proyecto de la ruta en la carpeta, no otro de la raíz
    que se llame igual."""
    app = fake_pf.proyecto()
    elegido = app.proyecto
    carpeta = app.usuario.CreateObject('IntFolder', 'Red')
    carpeta.CreateObject('IntFolder', 'Oct').Move(elegido)
    otro = fake_pf.nuevo_proyecto(app, app.usuario, 'P', alimentadores=('F1',))
    app.creados.clear()
    app.escrituras.clear()
    plan = {**_plan(['F1'], [_demanda('F1_S1', 120, 40)]), 'project': 'Oct/P', 'folder': 'Red'}
    informe, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 0, informe
    assert app.GetActiveProject() is elegido and app.GetActiveProject() is not otro
    assert informe['project_path'] == 'Oct/P'


def test_ruta_que_no_existe_en_la_carpeta(guion):
    """005:RF-16 — una ruta que no está en la carpeta es un error que la nombra."""
    app = fake_pf.proyecto()
    app.usuario.CreateObject('IntFolder', 'Red')
    plan = {**_plan(['F1'], [_demanda('F1_S1', 1, 1)]), 'project': 'Oct/P', 'folder': 'Red'}
    informe, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 2 and 'Oct/P' in informe['error']


def test_error_inesperado_deja_informe(guion, tmp_path, monkeypatch):
    """008:RF-17, 118:RF-71 — si ``ejecutar`` revienta, ``main`` escribe el informe con el error, su tipo y dónde fue."""
    import sys
    import types

    app = fake_pf.proyecto()
    monkeypatch.setitem(sys.modules, 'powerfactory', types.SimpleNamespace(GetApplicationExt=lambda: app))

    def revienta(*_a, **_k):
        raise RuntimeError('la etapa de Cargas_F1 no quedó grabando')

    monkeypatch.setattr(guion, 'ejecutar', revienta)
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps(_plan(['F1'], [_demanda('F1_S1', 1, 0)])), encoding='utf-8')
    salida = tmp_path / 'informe.json'
    rc = guion.main(['--plan', str(plan), '--output-json', str(salida), '--simular'])
    informe = json.loads(salida.read_text(encoding='utf-8'))
    assert rc == 1 and informe['modo'] == 'simular'
    linea = revienta.__code__.co_firstlineno + 1
    assert informe['error'] == ('error inesperado del guion: RuntimeError: la etapa de Cargas_F1 no quedó grabando '
                                f'[test_cargas_pf_guion.py:{linea}]')


# =================================================== transformador de ficha (004:RF-68, RF-69)
def _fichas_del_perfil():
    """Una tabla de fichas como la de ``calibracion.transformadores_sed`` del perfil."""
    return {'umbral_carga_pct': 80, 'tablas': [{
        'norma': 'tabla de prueba', 'codigo': 'FICHA', 'kv_min': 0, 'kv_max': 17.5,
        'fichas': {'160': [460, 2350, 2.6, 4], '250': [650, 3250, 2.4, 4],
                   '315': [837, 4533, 2.19, 4], '630': [1411, 8136, 1.15, 4]}}]}


def _tr_de(app, sed):
    return next(t for t in app.proyecto.GetContents('*.ElmTr2', 1) if t.loc_name == f'TR_{sed}')


def test_sin_kva_en_el_libro_el_transformador_sale_de_la_ficha_al_umbral(guion):
    """004:RF-68 / 004:RF-69 — sin kVA en el libro, la menor potencia de la ficha con la máxima
    en el umbral del perfil, con Po, Pc, Io y uk de la ficha; por encima de la mayor, unidades
    en paralelo. PE192: 245,5 kVA en 250 kVA quedaban al 102,9 %."""
    rnd = random.Random(SEMILLA)
    kw_chica = rnd.uniform(201.0, 240.0)            # 0,8 × 250 < kVA ≤ 0,8 × 315
    kw_grande = rnd.uniform(1100.0, 1450.0)         # más de 0,8 × 630: unidades en paralelo
    plan = _plan(['F1'], nuevas=[
        _nueva('N1', barra='F1_B1', kw=kw_chica, kvar=0.0, kva_instalado=250.0, kva_deducido=True),
        _nueva('N2', barra='F1_B2', kw=kw_grande, kvar=0.0, kva_instalado=1600.0, kva_deducido=True)])
    plan['transformadores_sed'] = _fichas_del_perfil()
    informe, rc = guion.ejecutar(app := fake_pf.proyecto(), plan, simular=False)
    assert rc == 0, f'semilla {SEMILLA}: {informe}'
    _ver_cargas(app)
    por_sed = {c['sed']: c for c in informe['feeders'][0]['creadas']}
    n1, n2 = _tr_de(app, 'N1'), _tr_de(app, 'N2')
    assert (n1.typ_id.strn, n1.ntnum) == (0.315, 1), SEMILLA
    assert (n1.typ_id.pfe, n1.typ_id.pcutr, n1.typ_id.curmg, n1.typ_id.uktr) == (0.837, 4.533, 2.19, 4)
    unidades = math.ceil(kw_grande / (0.8 * 630))
    assert (n2.typ_id.strn, n2.ntnum) == (0.63, unidades), SEMILLA
    assert por_sed['N1']['transformador']['kva'] == 315 and por_sed['N1']['kva_instalado'] == 315
    assert por_sed['N2']['kva_instalado'] == 630 * unidades
    assert all(c['transformador']['carga_pct_prevista'] <= 80.0 for c in por_sed.values())


def test_kva_del_libro_con_su_ficha_y_sin_fichas_como_antes(guion):
    """004:RF-69 — el kVA del libro manda y lleva su ficha si la tabla la tiene; sin ella, el
    tipo se hace como antes y se avisa; sin fichas en el perfil, sin aviso nuevo."""
    plan = _plan(['F1'], nuevas=[_nueva('N1', barra='F1_B1', kva_instalado=160.0),
                                 _nueva('N2', barra='F1_B2', kva_instalado=200.0)])
    plan['transformadores_sed'] = _fichas_del_perfil()
    informe, rc = guion.ejecutar(app := fake_pf.proyecto(), plan, simular=False)
    assert rc == 0, informe
    _ver_cargas(app)
    por_sed = {c['sed']: c for c in informe['feeders'][0]['creadas']}
    assert (_tr_de(app, 'N1').typ_id.strn, _tr_de(app, 'N1').typ_id.pcutr) == (0.16, 2.35)
    assert por_sed['N2']['transformador'] is None and 'RF-69' in por_sed['N2']['aviso']
    informe, rc = guion.ejecutar(fake_pf.proyecto(), _plan(['F1'], nuevas=[
        _nueva('N1', barra='F1_B1', kva_deducido=True)]), simular=False)
    creada = informe['feeders'][0]['creadas'][0]
    assert rc == 0 and creada['transformador'] is None and 'RF-69' not in (creada['aviso'] or '')


def test_el_transformador_de_ficha_cuenta_la_corriente_a_la_tension_minima(guion):
    """004:RF-68 — aclaración: el umbral, con la corriente a la tensión mínima del perfil. PE192: el vivero, elegido al
    80 % a la nominal, quedó al 81,3 % en DIgSILENT con la baja a 0,96 p.u."""
    rnd = random.Random(SEMILLA + 68)
    u_min = rnd.choice([0.94, 0.95])
    kw = rnd.uniform(0.8 * 315 * u_min + 1.0, 0.8 * 315 - 1.0)   # cabe en 315 a la nominal, no a u_min
    kw_grande = rnd.uniform(1100.0, 1450.0)
    plan = _plan(['F1'], nuevas=[
        _nueva('N1', barra='F1_B1', kw=kw, kvar=0.0, kva_instalado=315.0, kva_deducido=True),
        _nueva('N2', barra='F1_B2', kw=kw_grande, kvar=0.0, kva_instalado=1600.0, kva_deducido=True)])
    plan['transformadores_sed'] = _fichas_del_perfil()
    plan['tension_min_pu'] = u_min
    informe, rc = guion.ejecutar(app := fake_pf.proyecto(), plan, simular=False)
    assert rc == 0, f'semilla {SEMILLA}: {informe}'
    _ver_cargas(app)
    por_sed = {c['sed']: c for c in informe['feeders'][0]['creadas']}
    assert _tr_de(app, 'N1').typ_id.strn == 0.63, SEMILLA
    assert _tr_de(app, 'N2').ntnum == math.ceil(kw_grande / u_min / (0.8 * 630)), SEMILLA
    assert all(c['transformador']['carga_pct_prevista'] <= 80.0 for c in por_sed.values())


def test_004_rf150_el_kva_del_libro_que_no_lleva_la_demanda_se_dimensiona_con_la_ficha(guion):
    """004:RF-150 — si la demanda de la carga pasa del umbral del kVA del libro, el transformador se dimensiona con la ficha
    para esa demanda, como sin kVA en el libro. Chincha (2026-12-14): 630 kVA para 6,9 MW y 1,75 MW, y «Con proyecto» no
    convergía con ninguna obra."""
    rnd = random.Random(SEMILLA + 150)
    kw_grande = rnd.uniform(1600.0, 7000.0)
    plan = _plan(['F1'], nuevas=[_nueva('N1', barra='F1_B1', kw=kw_grande, kvar=0.0, kva_instalado=630.0)])
    plan['transformadores_sed'] = _fichas_del_perfil()
    informe, rc = guion.ejecutar(app := fake_pf.proyecto(), plan, simular=False)
    assert rc == 0, f'semilla {SEMILLA}: {informe}'
    _ver_cargas(app)
    creada = informe['feeders'][0]['creadas'][0]
    n1 = _tr_de(app, 'N1')
    assert n1.typ_id.strn * 1000 * n1.ntnum * 0.8 >= kw_grande, SEMILLA
    assert creada['transformador']['carga_pct_prevista'] <= 80.0

def test_004_rf150_la_carga_ya_creada_con_transformador_chico_lo_cambia_sin_recrearse(guion):
    """004:RF-150 — la carga del bloque ya creada con un transformador que no lleva su demanda se reutiliza (su variación
    no se borra ni se recrea) y su transformador pasa a la ficha para esa demanda, con sus unidades en paralelo."""
    rnd = random.Random(SEMILLA + 151)
    kw_grande = rnd.uniform(1600.0, 7000.0)
    fila = _nueva('N1', barra='F1_B1', kw=kw_grande, kvar=0.0, kva_instalado=630.0)
    app = fake_pf.proyecto()
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[dict(fila)]), simular=False)
    assert rc == 0, informe
    _ver_cargas(app)
    assert _tr_de(app, 'N1').typ_id.strn * 1000 * _tr_de(app, 'N1').ntnum == 630
    plan = _plan(['F1'], nuevas=[dict(fila)])
    plan['transformadores_sed'] = _fichas_del_perfil()
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    assert [x['sed'] for x in informe['reutilizadas']] == ['N1'], informe
    _ver_cargas(app)
    n1 = _tr_de(app, 'N1')
    assert n1.typ_id.strn * 1000 * n1.ntnum * 0.8 >= kw_grande, SEMILLA
    assert [c['sed'] for c in informe['transformadores_corregidos']] == ['N1']

def test_linea_con_un_extremo_fuera_del_alimentador_no_es_candidata(guion):
    """016:RF-78 — una línea del ``ElmFeeder`` que no tiene sus dos extremos en barras suyas no
    es un tramo de su red (016:RF-2): no se ofrece para conectar. CA191_CHN192 (2026-11-13)
    acababa con «KeyError: 'SEC_1091_315216'» al aplicar las cargas."""
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=4, bt=True)
    suelta = next(o for o in app.proyecto.GetContents('*.ElmLne', 1) if o.loc_name == 'F1_L4')
    cub = next(c for c in app.proyecto.GetContents('*.StaCubic', 1)
               if c.obj_id is suelta and int(getattr(c, 'obj_bus', 0) or 0) == 1)
    cub.obj_id = None
    destino = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B2')
    plan = _plan(['F1'], nuevas=[_nueva('N1', lat=destino.GPSlat + 0.0003, lon=destino.GPSlon)])
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    creada = informe['feeders'][0]['creadas'][0]
    assert creada['sed'] == 'N1' and 'F1_L4' not in str(creada.get('tramo') or '')


def test_la_carga_que_ya_esta_en_digsilent_se_dice_con_su_nombre_punto_y_potencia(guion):
    """004:RF-77 — antes de conectar, la carga nueva que ya está en DIgSILENT se dice con su nombre, sus coordenadas y
    su potencia, y si se reutiliza o se reemplaza; nunca queda conectada dos veces (SECA001 y SECA0001 en CA191,
    2026-11-13)."""
    app = fake_pf.proyecto(cargas_por_alim=4)
    destino = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F2_B3')
    fila = _nueva('N1', lat=destino.GPSlat + 0.0003, lon=destino.GPSlon, coord_x=388631.0, coord_y=8503377.0)
    informe, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=[fila]), simular=False)
    assert rc == 0, informe
    assert informe['ya_en_digsilent'] == []
    # La misma fila otra vez: ya existe y se reutiliza, con su ficha.
    otra, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=[dict(fila)], variacion='Cargas_2'), simular=True)
    assert rc == 0, otra
    [ficha] = otra['ya_en_digsilent']
    assert (ficha['sed'], ficha['existente'], ficha['alimentador'], ficha['accion']) == ('N1', 'N1', 'F2', 'se reutiliza')
    assert ficha['kw'] == pytest.approx(80.0) and ficha['kvar'] == pytest.approx(30.0)
    assert ficha['utm'] == [388631.0, 8503377.0] and ficha['lat'] == pytest.approx(fila['lat'])
    # Con otra potencia en el mismo punto: 004:RF-143, la misma carga toma la potencia del libro; no se reemplaza.
    mayor = _nueva('N1', lat=fila['lat'], lon=fila['lon'], kw=120.0)
    cambio, rc = guion.ejecutar(app, _plan(['F1', 'F2'], nuevas=[mayor], variacion='Cargas_3'), simular=False)
    assert rc == 0, cambio
    acciones = {f['accion']: f for f in cambio['ya_en_digsilent']}
    assert set(acciones) == {'se actualiza su potencia', 'se reutiliza'}
    assert acciones['se actualiza su potencia']['kw'] == pytest.approx(120.0)
    # Una sola carga N1 en el proyecto: nunca dos veces.
    _ver_cargas(app)
    assert [o.loc_name for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name.startswith('N1')] == ['N1']
    assert [o.plini for o in app.proyecto.GetContents('*.ElmLod', 1) if o.loc_name == 'N1'] == [pytest.approx(0.12)]


class _CargaConHuella:
    """Una carga del bloque ya creada, con la huella de la fila con que se creó (004:RF-76)."""

    def __init__(self, guion, fila):
        self.loc_name, self.plini, self.qlini = 'PI_10', fila['kw'] / 1000, fila['kvar'] / 1000
        self.desc = [guion.HUELLA + __import__('json').dumps(guion.huella_de_la_fila(fila), sort_keys=True)]


def test_004_rf143_la_barra_del_libro_no_reemplaza_una_carga_en_su_mismo_punto(guion):
    # Pisco (2026-12-12): nueve cargas en el mismo punto UTM se borraron y se crearon de nuevo por la columna de barra.
    antes = _nueva('PLANTA INCUBACION SUR', lat=-13.7, lon=-76.2, barra='NODE_1080_1')
    carga = _CargaConHuella(guion, antes)
    assert guion.cambios_de_la_carga(carga, {**antes, 'barra': 'NODE_T_PLANTA'}) == []
    # Sin el punto, la barra sí decide.
    sin_punto = _nueva('SIN PUNTO', barra='B1')
    assert guion.cambios_de_la_carga(_CargaConHuella(guion, sin_punto), {**sin_punto, 'barra': 'B2'}) == ['su barra']
    # Otro punto: se reemplaza.
    lejos = {**antes, 'lat': -13.8}
    assert 'su ubicación' in guion.cambios_de_la_carga(carga, lejos)


def test_004_rf143_solo_la_potencia_se_actualiza_en_la_misma_carga(guion, monkeypatch):
    antes = _nueva('PARCELA 15', lat=-13.7, lon=-76.2)
    carga = _CargaConHuella(guion, antes)
    nueva = {**antes, 'kw': 420.0, 'kvar': 138.0, 'plini_mw': 0.42, 'qlini_mvar': 0.138}
    monkeypatch.setattr(guion, 'creadas_de_la_fila',
                        lambda fila, cand, indice, ya: ([{'carga': carga, 'variaciones': ['Carga_PI_12'], 'feeder': 'F'}],
                                                        'nombre'))
    escritas = []
    monkeypatch.setattr(guion, 'escribir_carga', lambda obj, p, q: escritas.append((obj, p, q)))
    assert guion.reemplazo_de(nueva, ['F'], {}) is None                    # no se borra ni se crea otra
    assert escritas == [(carga, 0.42, 0.138)]
    assert guion.huella_de(carga)['kw'] == 420.0

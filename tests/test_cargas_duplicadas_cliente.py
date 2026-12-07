"""Spec 099: el mismo cliente dos veces en el libro de cargas nuevas, por su nombre.

Caso real (CA191, 2026-11-07): «SU-1770KW-Tierra Larga - Distrito el Camen- Provincia de chincha» (CH_20) y
«SU-1390KW-TierraLarga-Chincha» (CH_23), a 2,6 km una de otra, se creaban las dos; cuenta CH_23, la última.
"""
from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion import cargas_pf as cp
from test_cargas_pf_guion import _nueva, _plan
from test_cargas_pf_guion_040 import _app, _punto, _variacion_con, _variaciones
from apoyo import fuente_servicios_web

TIERRA_1770 = 'SU-1770KW-Tierra Larga - Distrito el Camen- Provincia de chincha'
TIERRA_1390 = 'SU-1390KW-TierraLarga-Chincha'


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion_099', tools_en_path=True)


def test_el_mismo_cliente_con_otra_potencia_y_otra_escritura():
    """099:RF-2 — sin la potencia, los signos y las palabras genéricas, «Tierra Larga» y «TierraLarga» son el mismo
    cliente; Danper y Buganvilla no; una sola palabra distintiva solo con el nombre igual (YANACA y su sublote)."""
    assert cp.mismo_cliente(TIERRA_1770, TIERRA_1390)
    assert cp.mismo_cliente('SU Fundo Luciana, propiedad de Agricola Mancha Verde S.A.C.', 'Fundo Luciana')
    assert cp.mismo_cliente('HONGWEN POLYMETALLIC CORP. S.A.C. ', 'HONGWEN POLYMETALLIC CORP. S.A.C.')
    assert not cp.mismo_cliente('SU empresa Danper Trujillo SAC', 'S.U. HHUU BUGANVILLA')
    assert not cp.mismo_cliente('PREDIO SUBLOTE N°01-FUNDO YANACA', 'YANACA')
    assert 'tierralarga' in cp._con_compuestas(TIERRA_1770)
    assert not any('1770' in p for p in cp.palabras_del_cliente(TIERRA_1770))


def test_cuenta_la_ultima_fila_y_solo_en_su_alimentador():
    """099:RF-1, 099:RF-3, 099:RF-4 — en el mismo alimentador cuenta la última fila del libro, también por el mismo
    punto; en otro alimentador no es duplicada; en cadena, todas van a la última."""
    filas = [{'sed': 'CH_20', 'descripcion': TIERRA_1770, 'alimentador': 'F1'},
             {'sed': 'CH_10', 'descripcion': 'SU empresa Danper Trujillo SAC', 'alimentador': 'F1'},
             {'sed': 'CH_23', 'descripcion': TIERRA_1390, 'alimentador': 'F1'},
             {'sed': 'OTRA', 'descripcion': TIERRA_1390, 'alimentador': 'F2'},
             {'sed': 'P1', 'descripcion': 'Alfa', 'alimentador': 'F3', 'lat': -13.5, 'lon': -76.0},
             {'sed': 'P2', 'descripcion': 'Beta', 'alimentador': 'F3', 'lat': -13.5, 'lon': -76.0},
             {'sed': 'C1', 'descripcion': 'Fundo Rio Seco Norte', 'alimentador': 'F4'},
             {'sed': 'C2', 'descripcion': 'SU Fundo Rio Seco Norte 200kW', 'alimentador': 'F4'},
             {'sed': 'C3', 'descripcion': 'Fundo RioSeco Norte', 'alimentador': 'F4'}]
    assert cp.duplicadas_por_cliente(filas) == {'CH_20': 'CH_23', 'P1': 'P2', 'C1': 'C3', 'C2': 'C3'}


def test_sin_nombres_fijos_en_el_codigo():
    """099:RF-6 — ni clientes, ni alimentadores, ni empresas en las palabras genéricas ni en la regla (el caso real
    solo se cita en el comentario)."""
    assert not {'tierra', 'larga', 'chincha', 'yanaca', 'luciana', 'electro', 'dunas'} & cp.PALABRAS_GENERICAS
    import ast
    import textwrap

    literales = []
    for f in (cp.palabras_del_cliente, cp._con_compuestas, cp.mismo_cliente, cp.duplicadas_por_cliente):
        (fn,) = ast.parse(textwrap.dedent(inspect.getsource(f))).body
        docstring = ast.get_docstring(fn, clean=False)
        literales += [n.value for n in ast.walk(fn) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                      and n.value != docstring]
    for nombre in ('CA191', 'CH_2', 'TierraLarga', 'YANACA', 'Dunas'):
        assert not any(nombre.lower() in x.lower() for x in literales)


def test_la_anterior_no_se_crea_y_su_variacion_se_elimina(guion):
    """099:RF-1, 099:RF-5 — el guion no crea la fila anterior del mismo cliente, dice cuál cuenta y elimina la variación
    de carga nueva que se creó antes para ella; una del operador no se toca."""
    app = _app()
    vieja = _variacion_con(app, 'Carga_CH_20_F1_20261105_131302', [('ElmSubstat', 'CH_20'), ('ElmLod', 'CH_20')])
    obra = _variacion_con(app, 'Obra_operador', [('ElmLod', 'CH_20')])
    nuevas = [_nueva('CH_20', alimentador='F1', descripcion=TIERRA_1770, **_punto(app, 'F1_B2', 0.0005)),
              _nueva('CH_23', alimentador='F1', descripcion=TIERRA_1390, **_punto(app, 'F1_B4', 0.0005))]

    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=nuevas), simular=False)

    assert rc == 0, informe
    assert {c['sed'] for c in informe['cargas']} == {'CH_23'}
    (dup,) = informe['duplicadas']
    assert dup['sed'] == 'CH_20' and dup['duplicada_de'] == 'CH_23' and 'posterior en el libro: cuenta' in dup['motivo']
    assert [x['variacion'] for x in informe['eliminadas']] == [vieja.loc_name]
    assert vieja.loc_name not in _variaciones(app) and obra.loc_name in _variaciones(app)
    assert any(a.startswith('CH_20:') and 'CH_23' in a for a in informe['avisos'])


def test_la_web_ensena_las_repetidas_de_los_alimentadores_marcados():
    """099:RF-7 — al cargar el libro, el plan dice cada fila repetida de los alimentadores marcados, la que cuenta y por
    qué; las de un alimentador no marcado no salen."""
    filas = [{'sed': 'CH_20', 'descripcion': TIERRA_1770, 'alimentador': 'CA9', 'kw': 1770.0},
             {'sed': 'CH_23', 'descripcion': TIERRA_1390, 'alimentador': 'CA9', 'kw': 1390.0},
             {'sed': 'P1', 'descripcion': 'Alfa', 'alimentador': 'XX', 'lat': -13.5, 'lon': -76.0},
             {'sed': 'P2', 'descripcion': 'Beta', 'alimentador': 'XX', 'lat': -13.5, 'lon': -76.0}]
    (r,) = cp.repetidas_del_libro(filas, ['ca9 '])
    assert (r['sed'], r['cuenta'], r['kw'], r['cuenta_kw'], r['motivo']) == ('CH_20', 'CH_23', 1770.0, 1390.0,
                                                                          'mismo cliente')
    assert {x['motivo'] for x in cp.repetidas_del_libro(filas)} == {'mismo cliente', 'mismo punto'}
    fuente = fuente_servicios_web()
    assert "repetidas = repetidas_del_libro(plan['nuevas'], feeders)" in fuente and "'repetidas': plan['repetidas']" in fuente
    web = (Path(__file__).resolve().parents[1] / 'frontend/src/features/powerfactory/CargasTab.tsx').read_text(encoding='utf-8')
    assert 'plan.repetidas' in web and 'Cuenta' in web


def test_lo_repetido_no_llega_a_digsilent_y_su_variacion_se_borra_por_el_punto(guion):
    """099:RF-8, 099:RF-5 — la fila repetida no va en ``nuevas`` del plan; el guion solo borra la variación que se le
    creó antes, hallada por su punto aunque se llame por la descripción (CH_20 como «Carga_SU-1770KW-Ti_…»)."""
    app = _app()
    p20 = _punto(app, 'F1_B2', 0.0005)
    vieja = _variacion_con(app, 'Carga_SU-1770KW-Ti_F1_20261105_131302',
                           [('ElmSubstat', 'SU-1770KW-Tierra_Larga'), ('ElmLod', 'SU-1770KW-Tierra_Larga')])
    (etapa,) = vieja.GetContents('*.IntSstage')
    (carga,) = etapa.GetContents('*.ElmLod', 1)
    carga.GPSlat, carga.GPSlon = p20['lat'], p20['lon']
    ch20 = _nueva('CH_20', alimentador='F1', descripcion=TIERRA_1770, **p20)
    ch23 = _nueva('CH_23', alimentador='F1', descripcion=TIERRA_1390, **_punto(app, 'F1_B4', 0.0005))
    plan = _plan(['F1'], nuevas=[ch23])
    plan['repetidas_del_libro'] = [{**ch20, 'cuenta': 'CH_23'}]

    informe, rc = guion.ejecutar(app, plan, simular=False)

    assert rc == 0, informe
    assert {c['sed'] for c in informe['cargas']} == {'CH_23'}
    assert [x['variacion'] for x in informe['eliminadas']] == [vieja.loc_name]
    assert vieja.loc_name not in _variaciones(app)
    fuente = fuente_servicios_web()
    assert "plan['nuevas'] = [f for f in plan['nuevas'] if f['sed'] not in apartadas" in fuente


def test_099_rf9_dos_expedientes_del_mismo_cliente_son_dos_cargas():
    """099:RF-9 — el libro V4 (2026-12-03) trae SUREXPORT en PA217 con dos expedientes y dos potencias: son dos cargas,
    la segunda con su expediente en el nombre; la que repite su expediente sí es repetida, y sin la columna de
    expediente sigue la regla de RF-1."""
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon']
    filas = [['EXP-1', 'EMPRESA SUREXPORT SAC', 1900, 'PA217', -13.80, -76.20],
             ['EXP-2', 'EMPRESA SUREXPORT SAC', 1600, 'PA217', -13.81, -76.21],
             ['EXP-2', 'EMPRESA SUREXPORT SAC', 1600, 'PA217', -13.81, -76.21]]
    cargas, errores = cp.leer_hoja_nuevas(cabecera, filas, 'H')
    assert [(c.sed, c.expediente, c.kw) for c in cargas] == [
        ('EMPRESA SUREXPORT SAC', 'EXP-1', 1900.0), ('EMPRESA SUREXPORT SAC EXP-2', 'EXP-2', 1600.0)]
    assert len(errores) == 1 and 'repetida (fila 3)' in errores[0]
    assert cp.repetidas_del_libro([c.para_pf() for c in cargas]) == []
    sin_exp, errores = cp.leer_hoja_nuevas(cabecera[1:], [f[1:] for f in filas[:2]], 'H')
    assert len(sin_exp) == 1 and 'repetida' in errores[0]


def test_099_rf10_la_fila_de_totales_no_es_una_carga():
    """099:RF-10 — la fila de sumas al pie del V4, sin cliente, troncal ni expediente, se salta con un aviso."""
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon']
    avisos: list[str] = []
    cargas, errores = cp.leer_hoja_nuevas(
        cabecera, [['EXP-1', 'CLIENTE A', 500, 'NA203', -14.8, -74.9], [None, None, 96975.5, None, None, None]],
        'H', avisos=avisos)
    assert [c.sed for c in cargas] == ['CLIENTE A'] and errores == []
    assert any('fila de totales' in a for a in avisos)


def test_099_rf12_la_solicitud_sin_coordenadas_toma_el_punto_de_su_otra_fila():
    """099:RF-12 — el libro V4 (2026-12-06) trae la primera solicitud de SUREXPORT en PA217 sin coordenadas y la segunda
    con ellas: la primera toma el punto de la otra, con su aviso; un cliente distinto o de otro alimentador no presta
    su punto, y sin otra fila suya sigue siendo error."""
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon']
    filas = [['EXP-1', 'EMPRESA SUREXPORT SAC, El Paracas', 1900, 'PA217', '', ''],
             ['EXP-2', 'EMPRESA SUREXPORT SAC, El Paracas', 1600, 'PA217', -13.81, -76.21],
             ['EXP-3', 'AGRICOLA OTRA COSA SAC', 500, 'PA217', '', ''],
             ['EXP-4', 'FUNDO LEJANO NORTE', 300, 'PA218', '', ''],
             ['EXP-5', 'FUNDO LEJANO NORTE', 300, 'PA219', -13.70, -76.10]]
    avisos: list[str] = []
    cargas, errores = cp.leer_hoja_nuevas(cabecera, filas, 'H', avisos=avisos)
    por_exp = {c.expediente: c for c in cargas}
    assert set(por_exp) == {'EXP-1', 'EXP-2', 'EXP-5'}
    assert (por_exp['EXP-1'].lat, por_exp['EXP-1'].lon) == (pytest.approx(-13.81), pytest.approx(-76.21))
    assert por_exp['EXP-1'].kw == 1900.0
    assert any('fila 2' in a and 'toma las de la fila 3' in a for a in avisos)
    assert len(errores) == 2 and all('sin barra ni coordenadas' in e for e in errores)

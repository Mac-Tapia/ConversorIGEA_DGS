"""Specs 004 (RF-119 a RF-121), 040 (RF-14 a RF-18) y 099 (RF-11): la carga nueva en el alimentador que le toca.

Caso real (Nasca, 2026-12-03): en la red unida del sistema, una ampliación del libro de solicitudes,
«SU-<a> a <b> kW-<cliente>-<lugar>», llegó con un punto a unos 127 km de su alimentador; la zona se armó con todos los
nodos del sistema (radio de 172 km) y la carga se conectó con una línea de 55 km. «Con proyecto» dejó de converger en
todos los alimentadores. El mismo cliente tenía otra fila en el mismo alimentador, a 303 m de su red. Y en otro
alimentador, dos filas del mismo cliente con expedientes distintos quedaron las dos activas. Las redes, los nombres y
las cifras de estas pruebas son sintéticos y sorteados; la fila real se comprobó aparte, en solo lectura.
"""
from __future__ import annotations

import json
import os
import random
from types import SimpleNamespace

import pytest

import fake_pf
from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion.cargas_pf import (
    ampliacion_por_nombre, ampliaciones_por_nombre, distancia_gps_m, nodos_del_alimentador, pertenencia_del_dgs,
    repetidas_del_libro, verificar_ubicacion, verificar_ubicaciones, zona_del_alimentador,
)
from test_cargas_pf_guion import _nueva, _plan

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


# =========================================================================== red unida sorteada
def _cadena(rng, nombre, lat, lon, n):
    """Un alimentador como cadena de ``n`` nodos con pasos de unos 100 a 300 m."""
    nodos = []
    for i in range(n):
        nodos.append((f'{nombre}_N{i}', lat, lon))
        lat += rng.uniform(0.0009, 0.0027) * rng.choice((1, -1)) * 0.3
        lon += rng.uniform(0.0009, 0.0027)
    return nodos


def _sistema(rng):
    """Dos alimentadores de un mismo sistema a unos 150 a 250 km: el radio del sistema es de decenas de km y el de cada
    alimentador, de pocos km."""
    f1 = _cadena(rng, 'F1', -14.0 + rng.uniform(-0.2, 0.2), -75.7 + rng.uniform(-0.2, 0.2), rng.randint(20, 80))
    f2 = _cadena(rng, 'F2', f1[0][1] - rng.uniform(1.4, 2.2), f1[0][2] + rng.uniform(0.3, 1.0), rng.randint(20, 80))
    return f1, f2


def _geografia_unida(tmp_path, f1, f2, *, pertenencia: bool):
    datos = {'format': 'convertersmartgrid-geography-v1', 'feeder': 'SISTEMA_X', 'redes': ['Zonal SET 1'],
             'nodes': {n: {'lat': la, 'lon': lo} for n, la, lo in f1 + f2}}
    if pertenencia:
        datos['alimentadores_de_nodo'] = {**{n: ['F1'] for n, _a, _b in f1}, **{n: ['F2'] for n, _a, _b in f2}}
    ruta = tmp_path / 'SISTEMA_X_geography.json'
    ruta.write_text(json.dumps(datos), encoding='utf-8')
    return ruta


def _lejos_de_f1(f1):
    """Un punto a unos 55 km del nodo de cabecera de F1, hacia el norte."""
    _n, la, lo = f1[0]
    return la + 0.5, lo


def test_rf119_la_zona_de_un_alimentador_de_red_unida_es_solo_la_suya(tmp_path):
    """004:RF-119 — en una red unida, la zona de F1 se arma con los nodos de F1: una carga a 55 km de F1 queda fuera
    aunque esté dentro del radio del sistema entero, con su mensaje (004:RF-73)."""
    rng = random.Random(SEMILLA)
    f1, f2 = _sistema(rng)
    ruta = _geografia_unida(tmp_path, f1, f2, pertenencia=True)
    la, lo = _lejos_de_f1(f1)
    fila = {'sed': 'CARGA_LEJANA', 'alimentador': 'F1', 'lat': la, 'lon': lo}
    del_sistema = zona_del_alimentador('F1', [(n, a, b) for n, a, b in f1 + f2])
    assert not verificar_ubicacion(fila, del_sistema)['fuera'], f'semilla {SEMILLA}: el caso debe caber en el sistema'
    nodos = nodos_del_alimentador(ruta, 'F1')
    assert nodos is not None and {n for n, _a, _b in nodos} == {n for n, _a, _b in f1}, f'semilla {SEMILLA}'
    u = verificar_ubicacion(fila, zona_del_alimentador('F1', nodos))
    assert u['fuera'] and 'km de F1' in u['mensaje'], (SEMILLA, u)


def test_rf119_la_web_rechaza_en_red_unida_la_carga_lejos_de_su_alimentador(tmp_path, monkeypatch):
    """004:RF-119 / 004:RF-73 — el plan de la web con la geografía unida: la fila a 55 km de F1 no va a DIgSILENT y su
    error lo dice; la de F2 junto a su red sigue."""
    from convertersmartgrid.dominio import perfil_empresa
    from convertersmartgrid.presentacion.web import services

    rng = random.Random(SEMILLA)
    f1, f2 = _sistema(rng)
    ruta = _geografia_unida(tmp_path, f1, f2, pertenencia=True)
    monkeypatch.setattr(services, '_geografias_del_proyecto', lambda _ws, _p, fs: {
        f: (ruta, f'red convertida SISTEMA_X, sin la geografía propia de {f}') for f in fs})
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *a, **k: {})
    la, lo = _lejos_de_f1(f1)
    _n, la2, lo2 = f2[len(f2) // 2]
    plan = {'project': 'P', 'avisos': [], 'row_errors': [],
            'nuevas': [{'sed': 'CARGA_LEJANA', 'alimentador': 'F1', 'lat': la, 'lon': lo},
                       {'sed': 'CARGA_BUENA', 'alimentador': 'F2', 'lat': la2 + 0.0002, 'lon': lo2}]}
    services._verificar_ubicaciones_del_plan(SimpleNamespace(), plan, '')
    assert [f['sed'] for f in plan['nuevas']] == ['CARGA_BUENA'], (SEMILLA, plan['row_errors'])
    (rechazo,) = plan['ubicaciones_rechazadas']
    assert rechazo['sed'] == 'CARGA_LEJANA' and 'km de F1' in rechazo['mensaje']
    assert rechazo['mensaje'] in plan['row_errors']


def test_rf120_la_geografia_unida_dice_de_que_alimentador_es_cada_nodo():
    """004:RF-120 — la geografía de la red unida escribe la pertenencia de cada nodo, la misma que la unión."""
    from test_dgs_por_set import _geografia, _red_dividida

    from convertersmartgrid.adaptadores.geography import geography_to_dict

    red, _por_set = _red_dividida(random.Random(SEMILLA))
    datos = geography_to_dict(_geografia(red), red)
    esperada = {n: list(fs) for n, fs in sorted(red.combined.feeder_of_node.items()) if n in datos['nodes'] and fs}
    assert esperada, f'semilla {SEMILLA}: la red sorteada tiene nodos'
    assert datos.get('alimentadores_de_nodo') == esperada, f'semilla {SEMILLA}'


def test_rf120_sin_ella_se_deduce_del_dgs_de_la_conversion(tmp_path):
    """004:RF-120 — de una geografía unida de antes, la pertenencia sale del DGS: desde la cabecera de cada alimentador,
    por sus tramos y acopladores cerrados, sin pasar por la barra de la SET ni por otra cabecera; también el «Sin SET»."""
    from test_dgs_por_set import _red, _red_dividida

    from convertersmartgrid.adaptadores.dgs import write_dgs

    for nombre, red in (('fija', _red()), ('sorteada', _red_dividida(random.Random(SEMILLA))[0])):
        dgs = tmp_path / f'{nombre}.dgs'
        write_dgs(red, dgs)
        de = pertenencia_del_dgs(dgs.read_text(encoding='cp1252').splitlines())
        barras = {b.node_id for b in red.combined.barras_set}
        esperada = {n: list(fs) for n, fs in red.combined.feeder_of_node.items() if n not in barras}
        assert {n: de.get(n) for n in esperada} == esperada, (nombre, SEMILLA)
        # Las barras de baja de las SED, tras su transformador, son de su alimentador y de ninguno más.
        assert all(len(fs) == 1 for n, fs in de.items() if n not in barras), (nombre, SEMILLA)
        # Con la geografía unida sin pertenencia, la zona sale del DGS hermano.
        geo = tmp_path / f'{nombre}_geography.json'
        geo.write_text(json.dumps({'feeder': nombre, 'redes': ['r'], 'nodes': {
            n: {'lat': -14.0 + i * 1e-3, 'lon': -75.0} for i, n in enumerate(sorted(red.nodes))}}), encoding='utf-8')
        alguno = sorted(esperada.values())[0][0]
        nodos = nodos_del_alimentador(geo, alguno)
        assert nodos is not None and {n for n, _a, _b in nodos} == {n for n, fs in esperada.items() if alguno in fs}


# =========================================================================== ampliaciones por su nombre (040)
def test_040_rf14_la_ampliacion_se_reconoce_por_su_nombre():
    """040:RF-14 — «SU-<a> a <b> kW-<cliente>-<lugar>»: el cliente y el incremento <b> − <a>, con punto o coma decimal,
    con o sin «SU-» y con «kW» tras <a> o no; lo demás no es ampliación."""
    a = ampliacion_por_nombre('SU-1790.15 a 3077.54 kW-Cliente Uno SRL-Lugar-Ciudad')
    assert a is not None and a['cliente'] == 'Cliente Uno SRL'
    assert (a['kw_antes'], a['kw_despues']) == (1790.15, 3077.54) and a['incremento_kw'] == pytest.approx(1287.39)
    b = ampliacion_por_nombre('SU-480KWa1000KW-Planta Dos E.I.R.L.-Sector Tres')
    assert b is not None and b['cliente'] == 'Planta Dos E.I.R.L.' and b['incremento_kw'] == pytest.approx(520.0)
    c = ampliacion_por_nombre('250,5 a 400 kW - Fundo Cuatro')
    assert c is not None and c['incremento_kw'] == pytest.approx(149.5) and c['cliente'] == 'Fundo Cuatro'
    assert ampliacion_por_nombre('SU-700KW-PlantaBeneficios-Sector') is None
    assert ampliacion_por_nombre('SU-900 a 400 kW-Cliente Cinco') is None


def _filas_del_libro(rng):
    """La fila de referencia del cliente en F1, su ampliación con un punto a unos 127 km, y otra fila del mismo
    nombre en F2 (otro alimentador: no cuenta, 040:RF-2)."""
    la, lo = -14.0 + rng.uniform(-0.3, 0.3), -75.0 + rng.uniform(-0.3, 0.3)
    ref = {'sed': 'EMPRESA CLIENTE UNO S.C.R.L', 'descripcion': '', 'alimentador': 'F1', 'lat': la, 'lon': lo,
           'coord_x': 500000.0, 'coord_y': 8450000.0, 'kw': 997.0, 'expediente': 'EXP-1'}
    amp = {'sed': 'SU-1790.15 a 3077.54 kW-Cliente Uno SRL-Lugar-Ciudad', 'descripcion': '', 'alimentador': 'F1',
           'lat': la + 1.14, 'lon': lo - 0.2, 'coord_x': 415000.0, 'coord_y': 8455000.0, 'kw': 1287.39,
           'expediente': 'EXP-2'}
    otro = {'sed': 'CLIENTE UNO', 'descripcion': '', 'alimentador': 'F2', 'lat': la - 1.0, 'lon': lo, 'kw': 50.0,
            'expediente': 'EXP-3'}
    return ref, amp, otro


def test_040_rf15_rf16_la_ampliacion_va_al_punto_de_su_cliente():
    """040:RF-15 / 040:RF-16 — el cliente se normaliza como en 099 (sin «SU-…kW-», el lugar ni la razón social): la
    ampliación toma el punto de la fila de su cliente en su alimentador, con un aviso, y no son repetidas por el punto
    ni por el nombre, tengan o no expediente."""
    rng = random.Random(SEMILLA)
    for con_expediente in (True, False):
        ref, amp, otro = _filas_del_libro(rng)
        if not con_expediente:
            for f in (ref, amp, otro):
                f['expediente'] = ''
        filas, avisos = ampliaciones_por_nombre([ref, amp, otro])
        movida = next(f for f in filas if f['sed'] == amp['sed'])
        assert (movida['lat'], movida['lon']) == (ref['lat'], ref['lon']), SEMILLA
        assert (movida['coord_x'], movida['coord_y']) == (ref['coord_x'], ref['coord_y'])
        assert movida['ampliacion']['de'] == ref['sed'] and movida['ampliacion']['incremento_kw'] == pytest.approx(1287.39)
        assert movida['kw'] == amp['kw'] and movida['expediente'] == amp['expediente']
        (aviso,) = [a for a in avisos if amp['sed'] in a]
        assert 'ampliación de Cliente Uno SRL' in aviso and ref['sed'] in aviso and 'km' in aviso
        assert next(f for f in filas if f['sed'] == ref['sed']) == ref
        assert repetidas_del_libro(filas, ['F1']) == [], (con_expediente, SEMILLA)


def test_040_rf17_sin_su_cliente_y_fuera_es_error_de_fila():
    """040:RF-17 — una ampliación sin otra fila de su cliente en su alimentador y con el punto fuera de la zona se
    rechaza, y el error dice que es una ampliación sin otra carga suya en el alimentador."""
    rng = random.Random(SEMILLA)
    ref, amp, _otro = _filas_del_libro(rng)
    f1 = _cadena(rng, 'F1', ref['lat'], ref['lon'], 30)
    filas, _avisos = ampliaciones_por_nombre([amp])
    siguen, rechazadas = verificar_ubicaciones(filas, {'F1': zona_del_alimentador('F1', f1)})
    assert siguen == [], SEMILLA
    (r,) = rechazadas
    assert 'ampliación de Cliente Uno SRL' in r['mensaje'] and 'sin otra carga suya en F1' in r['mensaje']


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('cargas_pf.py', 'cargas_pf_guion_red_unida', tools_en_path=True)


def test_040_rf18_en_el_guion_va_a_la_sed_existente_de_su_cliente(guion):
    """040:RF-18 — en el guion, la ampliación por su nombre es de la SED existente cuya carga es del mismo cliente,
    aunque esté lejos: su carga va a la barra de baja de esa SED (040:RF-4)."""
    barra = SimpleNamespace(loc_name='BT_CLIENTE')
    existentes = [{'sed': 'OTRA_SED', 'gps': (-14.0, -75.0), 'barra': None, 'kva': 100.0, 'carga': None},
                  {'sed': 'CLIENTE_UNO_S_A_C', 'gps': (-14.2, -75.0), 'barra': barra, 'kva': 4000.0, 'carga': None}]
    fila = {'sed': 'SU-1790.15 a 3077.54 kW-Cliente Uno SRL-Lugar-Ciudad', 'descripcion': '', 'lat': -13.0,
            'lon': -75.5, 'kw': 1287.39, 'fp': 0.98,
            'ampliacion': ampliacion_por_nombre('SU-1790.15 a 3077.54 kW-Cliente Uno SRL-Lugar-Ciudad')}
    a = guion.ampliacion_de(fila, existentes)
    assert a is not None and a['sed'] == 'CLIENTE_UNO_S_A_C' and a['barra'] is barra
    assert 'Cliente Uno SRL' in a['criterio']


# =========================================================================== una variación, una fila (099:RF-11)
def _carga_con_huella(guion, fila, nombre):
    carga = SimpleNamespace(loc_name=nombre, GPSlat=fila['lat'], GPSlon=fila['lon'], plini=0.0, qlini=0.0)
    carga.desc = [guion.HUELLA + json.dumps(guion.huella_de_la_fila(fila))]
    carga.GetParent = lambda: None
    return carga


def test_rf11_una_variacion_de_carga_nueva_es_de_una_sola_fila(guion):
    """099:RF-11 — dos filas del mismo cliente con expedientes distintos: la del nombre entero se queda su variación;
    la otra, con el nombre recortado igual, no la toma, ni si la primera la reemplaza, ni si su huella guarda otro
    expediente."""
    primera = _nueva('CLIENTE POLIMETALICO DEL SUR S.A.C.', alimentador='F1', lat=-14.0, lon=-75.0,
                     expediente='EXP-1')
    # A más de 25 m: más cerca sería la misma carga (099:RF-14).
    segunda = _nueva('CLIENTE POLIMETALICO DEL SUR S.A.C. EXP-2', alimentador='F1', lat=-14.002, lon=-75.0,
                     expediente='EXP-2', kw=60.0)
    nombre = guion.nombre_pf(primera['sed'])
    carga = _carga_con_huella(guion, primera, nombre + '(1)')
    indice = {('F1', nombre): {'variaciones': ['Carga_CLIENTE_F1_viejo'], 'carga': carga, 'con_sed': [],
                               'feeder': 'F1', 'sin_alimentador_en_nombre': [], 'recortado': True}}
    # Por la huella: la carga se creó con EXP-1 y no es la de la fila de EXP-2.
    halladas, _criterio = guion.creadas_de_la_fila(segunda, ['F1'], indice)
    assert halladas == []
    # Sin huella de expediente (las de antes), la que reclama la otra fila por su nombre entero no se reutiliza.
    carga.desc = [guion.HUELLA + json.dumps({k: v for k, v in guion.huella_de_la_fila(primera).items()
                                             if k != 'expediente'})]
    ya = {'indice': indice, 'red': set(), 'exactas': {('F1', nombre)}}
    assert guion.ya_creada(segunda, ['F1'], set(), ya) is None
    # Y la que reemplaza la primera tampoco la reutiliza otra fila.
    ya = {'indice': indice, 'red': set(), 'reemplazadas': {'Carga_CLIENTE_F1_viejo'}}
    assert guion.ya_creada(segunda, ['F1'], set(), ya) is None
    # La primera, la suya, sí.
    assert guion.ya_creada(primera, ['F1'], set(), {'indice': indice, 'red': set()})[0]['variacion'] == \
        'Carga_CLIENTE_F1_viejo'


# =========================================================================== la variación de la fila rechazada
def _app():
    return fake_pf.proyecto(alimentadores=('F1', 'F2'), cargas_por_alim=4, bt=True, flujo=True)


def _variaciones_de(app, prefijo):
    return sorted(v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme') if v.loc_name.startswith(prefijo))


def _caso_base(app):
    next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Caso base').Activate()


def test_099_rf13_el_bloque_de_cada_alimentador_es_el_del_libro(guion):
    """099:RF-13 — Pisco (2026-12-07): el libro v2_1 deja una sola solicitud de un cliente que antes iba dos veces, y la
    carga de la que sale seguía en su variación junto a la nueva. Al aplicar el libro, por alimentador, sale del bloque
    la carga que ninguna fila reclama: por su expediente o, en una creada sin él en su huella, por su nombre; la que
    queda se reutiliza, la fila con error en el libro conserva la suya, y sin libro (el formulario) no se retira nada."""
    app = _app()
    b2 = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B2')
    # Más de 25 m entre las tres: a 25 m o menos serían la misma carga (099:RF-14).
    p1, p2, p3 = ((b2.GPSlat + 0.0006, b2.GPSlon), (b2.GPSlat - 0.0006, b2.GPSlon),
                  (b2.GPSlat + 0.0006, b2.GPSlon + 0.0012))
    vieja = _nueva('CLIENTE NORTE SAC', alimentador='F1', lat=p1[0], lon=p1[1], kw=1000.0, expediente='EXP-1')
    segunda = _nueva('CLIENTE NORTE SAC EXP-2', alimentador='F1', lat=p3[0], lon=p3[1], kw=1600.0,
                     expediente='EXP-2')
    otra = _nueva('VIVERO SUR', alimentador='F1', lat=p2[0], lon=p2[1], kw=300.0, expediente='EXP-3')
    libro = [{'alimentador': f['alimentador'], 'sed': f['sed'], 'expediente': f['expediente']}
             for f in (vieja, segunda, otra)]
    informe, rc = guion.ejecutar(app, {**_plan(['F1'], nuevas=[vieja, segunda, otra]), 'filas_del_libro': libro},
                                 simular=False)
    assert rc == 0 and len(informe['cargas']) == 3, informe
    var_segunda = next(c['variacion'] for c in informe['cargas'] if c['sed'] == segunda['sed'])
    var_vieja = next(c['variacion'] for c in informe['cargas'] if c['sed'] == vieja['sed'])
    # La carga de antes no guardaba el expediente en su huella: solo el nombre la une a la fila.
    carga = next(d['carga'] for (f, n), d in guion.indice_de_cargas_nuevas(app, ['F1']).items()
                 if n == guion.nombre_pf(vieja['sed']))
    h = guion.huella_de(carga)
    h.pop('expediente')
    carga.desc = [guion.HUELLA + json.dumps(h)]
    # El libro nuevo: una sola solicitud del cliente, la de EXP-2, ya sin su expediente en el nombre; VIVERO SUR sigue
    # en el libro, aunque ahora con error (no llega como fila).
    nueva = _nueva('CLIENTE NORTE SAC', alimentador='F1', lat=p3[0], lon=p3[1], kw=1600.0, expediente='EXP-2')
    libro = [{'alimentador': 'F1', 'sed': 'CLIENTE NORTE SAC', 'expediente': 'EXP-2'},
             {'alimentador': 'F1', 'sed': 'VIVERO SUR', 'expediente': 'EXP-3'}]
    _caso_base(app)
    sin_libro, rc = guion.ejecutar(app, {**_plan(['F1'], nuevas=[nueva]), 'filas_del_libro': []}, simular=True)
    assert rc == 0 and not any(x.get('fuera_del_libro') for x in sin_libro['no_creadas']), sin_libro
    _caso_base(app)
    segundo, rc = guion.ejecutar(app, {**_plan(['F1'], nuevas=[nueva]), 'filas_del_libro': libro}, simular=False)
    assert rc == 0, segundo
    fuera = [x for x in segundo['no_creadas'] if x.get('fuera_del_libro')]
    assert [(x['eliminar'], x['alimentador']) for x in fuera] == [([var_vieja], 'F1')], segundo['no_creadas']
    assert var_vieja not in _variaciones_de(app, 'Carga_'), 'la variación de la solicitud que salió del libro sigue'
    # La solicitud que queda reutiliza su carga, la de su expediente en su punto, sin crear otra.
    assert segundo['cargas'] == [], segundo['cargas']
    assert [x['variacion'] for x in segundo['no_creadas'] if x.get('reutilizada')] == [var_segunda]
    assert _variaciones_de(app, 'Carga_VIVERO'), 'la fila con error en el libro perdió su carga'
    # Otra vez el mismo libro: nada más sale.
    _caso_base(app)
    tercero, rc = guion.ejecutar(app, {**_plan(['F1'], nuevas=[nueva]), 'filas_del_libro': libro}, simular=False)
    assert rc == 0 and not any(x.get('fuera_del_libro') for x in tercero['no_creadas']), tercero['no_creadas']


def test_099_rf13_el_lector_registra_toda_fila_del_libro():
    """099:RF-13 — el plan lleva cada fila del libro, también la que sale con error, y el formulario ninguna."""
    from convertersmartgrid.aplicacion import cargas_pf as cp
    registro: list[dict] = []
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon']
    filas, errores = cp.leer_hoja_nuevas(cabecera, [['EXP-1', 'CLIENTE A', 500, 'F1', -14.0, -75.0],
                                                    ['EXP-2', 'CLIENTE B', 300, 'F2', '', '']], 'H', registro=registro)
    assert len(filas) == 1 and len(errores) == 1
    assert registro == [{'alimentador': 'F1', 'sed': 'CLIENTE A', 'expediente': 'EXP-1'},
                        {'alimentador': 'F2', 'sed': 'CLIENTE B', 'expediente': 'EXP-2'}]
    lectura = cp.Lectura(filas=filas, del_libro=registro)
    plan = cp.armar_plan(project='P', feeders=['F1'], demandas=None, nuevas=lectura)
    assert plan['filas_del_libro'] == registro
    assert cp.armar_plan(project='P', feeders=['F1'], demandas=None, nuevas=cp.Lectura(filas=filas))[
        'filas_del_libro'] == []


def test_099_rf14_el_incremento_lo_dice_el_documento_y_a_25_m_es_la_misma_en_el_libro():
    """099:RF-14 — usuario (2026-12-07): «la comparación para inserción puede ser en radio de 100 metros: si está una
    carga nueva, entonces es duplicado», luego «ponle 25 metros», y «si es incremento se meten ambos». Lo distingue la columna DOCUMENTO de la base
    de solicitudes («Incremento de potencia»; MACHU PICCHU FOODS SAC, AL209, no lo dice en su nombre) o, sin ella, la
    descripción («AMPC …», «SU-<a> a <b> kW-…»)."""
    from convertersmartgrid.aplicacion import cargas_pf as cp
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon', 'DOCUMENTO']
    leidas, errores = cp.leer_hoja_nuevas(cabecera, [
        ['EXP-1', 'CLIENTE ORIENTE SAC', 1600, 'F1', -14.0, -75.0, 'Incremento de potencia'],
        ['EXP-2', 'AMPC OTRO CLIENTE', 300, 'F1', -14.1, -75.0, 'Factibilidad y Pto. de diseño'],
        ['EXP-3', 'AMPC SIN COLUMNA', 300, 'F1', -14.2, -75.0, '']], 'H')
    assert errores == []
    assert [cp.es_incremento(c.para_pf()) for c in leidas] == [True, False, True]
    assert cp.es_incremento('SU-443_12_a_1500_kW-PlantaItalicaMinera') and not cp.es_incremento('AMPARO SAC')
    # En el libro: a 20 m en el mismo alimentador, cuenta la última; el incremento va con las dos; a 55 m es otra.
    a = {'sed': 'PREDIO UNO', 'alimentador': 'F1', 'lat': -14.0, 'lon': -75.0, 'expediente': 'EXP-1'}
    b = {'sed': 'PREDIO DOS', 'alimentador': 'F1', 'lat': -14.00018, 'lon': -75.0, 'expediente': 'EXP-2'}
    c = {'sed': 'PREDIO TRES', 'alimentador': 'F1', 'lat': -14.0001, 'lon': -75.0, 'expediente': 'EXP-3',
         'tipo_solicitud': 'Incremento de potencia'}
    lejos = {'sed': 'PREDIO CUATRO', 'alimentador': 'F1', 'lat': -14.0007, 'lon': -75.0, 'expediente': 'EXP-4'}
    otro_alim = {**b, 'sed': 'PREDIO CINCO', 'alimentador': 'F2'}
    assert cp.duplicadas_por_cliente([a, b, c, lejos, otro_alim]) == {'PREDIO UNO': 'PREDIO DOS'}


def test_099_rf14_en_digsilent_a_25_m_es_la_misma_y_el_incremento_va_aparte(guion):
    """099:RF-14 — la conexión va precisa en su coordenada: una carga ya creada a 20 m de la fila es la misma y se
    reemplaza en el punto del libro, sin otra aparte; un incremento de potencia a 11 m de ella va aparte, sin tocarla."""
    app = _app()
    b2 = next(x for x in app.proyecto.GetContents('*.ElmTerm', 1) if x.loc_name == 'F1_B2')
    antes = _nueva('CLIENTE SUR SAC', alimentador='F1', lat=b2.GPSlat + 0.0006, lon=b2.GPSlon, expediente='EXP-7')
    informe, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[antes]), simular=False)
    assert rc == 0 and len(informe['cargas']) == 1, informe
    (var_antes,) = _variaciones_de(app, 'Carga_CLIENTE_SUR')
    _caso_base(app)
    movida = {**antes, 'sed': 'CLIENTE SUR S.A.C.', 'lat': b2.GPSlat + 0.0006 + 0.00018}
    segundo, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[movida]), simular=False)
    assert rc == 0, segundo
    assert [c['sed'] for c in segundo['cargas']] == ['CLIENTE SUR S.A.C.'], segundo['no_creadas']
    assert var_antes not in _variaciones_de(app, 'Carga_'), 'la carga a 20 m quedó junto a la nueva'
    assert len(_variaciones_de(app, 'Carga_CLIENTE_SUR')) == 1
    # Un incremento a 11 m de ella va aparte, sin tocarla.
    _caso_base(app)
    inc = _nueva('CLIENTE SUR SAC AMPLIA', alimentador='F1', lat=movida['lat'] + 0.0001, lon=b2.GPSlon,
                 expediente='EXP-8', tipo_solicitud='Incremento de potencia')
    tercero, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[movida, inc]), simular=False)
    assert rc == 0, tercero
    assert [c['sed'] for c in tercero['cargas']] == ['CLIENTE SUR SAC AMPLIA'], tercero['no_creadas']
    assert not any(x.get('eliminar') for x in tercero['no_creadas']), tercero['no_creadas']


def test_099_rf9_el_nombre_de_la_segunda_solicitud_guarda_su_expediente():
    """099:RF-9 — el nombre de la segunda solicitud del mismo cliente se recorta antes de su expediente para que este
    quepa en los 40 caracteres de DIgSILENT (Pisco, 2026-12-07: «EMPRESA SUREXPORT PERÚ BERRIES SAC EXP-2026-000149»
    se recortaba al nombre de la primera)."""
    from convertersmartgrid.aplicacion import cargas_pf as cp
    cabecera = ['EXP', 'DESCRIPCION', 'DEM PROY (KW)', 'TRONCAL', 'Lat', 'Lon']
    cliente = 'EMPRESA AGROEXPORTADORA DEL SUR BERRIES SAC, El Lugar'
    leidas, errores = cp.leer_hoja_nuevas(cabecera, [['EXP-2026-000086', cliente, 1900, 'F1', -14.0, -75.0],
                                                     ['EXP-2026-000149', cliente, 1600, 'F1', -14.1, -75.0]], 'H')
    assert errores == [] and len(leidas) == 2
    segunda = leidas[1].sed
    assert segunda.endswith(' EXP-2026-000149') and len(segunda) <= 40   # loc_name de DIgSILENT


def test_rf121_la_variacion_de_la_fila_rechazada_se_elimina(guion):
    """004:RF-121 — una carga creada antes que ahora se rechaza por su ubicación no se queda en «Con proyecto»: su
    variación se desactiva y se elimina, y el informe lo dice; al simular, solo se lista."""
    app = _app()
    b2 = next(b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name == 'F1_B2')
    fila = _nueva('MAL_PUESTA', alimentador='F1', lat=b2.GPSlat + 0.0003, lon=b2.GPSlon)
    primero, rc = guion.ejecutar(app, _plan(['F1'], nuevas=[fila]), simular=False)
    assert rc == 0, primero
    (var,) = [v.loc_name for v in app.carpetas['scheme'].GetContents('*.IntScheme') if 'MAL_PUESTA' in v.loc_name]
    next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Caso base').Activate()
    otra = _nueva('OTRA', alimentador='F1', lat=b2.GPSlat - 0.0003, lon=b2.GPSlon)
    plan = {**_plan(['F1'], nuevas=[otra]),
            'ubicaciones_rechazadas': [{'sed': 'MAL_PUESTA', 'hoja': '', 'alimentador': 'F1', 'fuera': True,
                                        'mensaje': 'MAL_PUESTA: el punto queda a 127 km de F1'}]}
    simulado, rc = guion.ejecutar(app, plan, simular=True)
    assert rc == 0 and [x['variacion'] for x in simulado.get('eliminarian') or []] == [var], simulado
    next(c for c in app.carpetas['study'].GetContents('*.IntCase') if c.loc_name == 'Caso base').Activate()
    informe, rc = guion.ejecutar(app, plan, simular=False)
    assert rc == 0, informe
    (eliminada,) = informe['eliminadas']
    assert eliminada['variacion'] == var and eliminada['eliminada'] and 'ubicación' in eliminada['motivo']
    assert not [v for v in app.carpetas['scheme'].GetContents('*.IntScheme') if 'MAL_PUESTA' in v.loc_name]
    assert distancia_gps_m((otra['lat'], otra['lon']), (fila['lat'], fila['lon'])) > 1.0


def test_004_rf76_la_carga_fuera_del_libro_dice_por_que_se_retira(guion):
    """004:RF-76 — Pisco (11-12, libro v3): las cargas de libros anteriores que el nuevo ya no trae se retiraban con el
    motivo «la carga ya está en None»; el informe dice ahora que ninguna fila del libro la reclama."""
    from types import SimpleNamespace

    var = SimpleNamespace(loc_name='Carga_CONDOMINIO_N_AL209_20261203_114031')
    c011 = SimpleNamespace(es_de_carga_nueva=lambda v: v.loc_name.startswith('Carga_'))
    no_creadas = [{'sed': 'CONDOMINIO_NAUTICO', 'alimentador': 'AL209', 'fuera_del_libro': True,
                   'motivo': 'ninguna fila del libro en AL209 la reclama (su nombre): se retira del bloque',
                   'eliminar': [var.loc_name]}]
    (sobra,) = guion.variaciones_que_sobran(no_creadas, {}, {var.loc_name: var}, c011)
    assert sobra['variacion'] == var.loc_name and 'None' not in sobra['motivo']
    assert sobra['motivo'] == no_creadas[0]['motivo']

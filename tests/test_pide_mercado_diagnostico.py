"""Spec 072, T56 y T57: el mercado eléctrico (arts. 5.2 y 7, Formato N° 01) y el diagnóstico de lo existente (art. 8,
Formatos N° 02 a 06) de la Norma Criterios y Metodología … del PIDE (prepublicada), Anexo (072:RF-122 a RF-139).

Datos sintéticos de una empresa de prueba: ningún dato de una distribuidora real.
"""
from __future__ import annotations

import datetime as dt
import math
from types import SimpleNamespace

import pytest

from convertersmartgrid.aplicacion import pide_diagnostico as dg
from convertersmartgrid.aplicacion import pide_mercado as mk
from convertersmartgrid.aplicacion.pide import PideError, Problema

BASE = 2025


def _registros():
    out = []
    for anio in range(BASE - 9, BASE + 1):
        k = anio - (BASE - 9)
        out.append({'nivel': 'sistema', 'codigo': 'SE01', 'sistema': 'SE01', 'anio': anio,
                    'energia_mwh': 1000 * 1.05 ** k, 'demanda_mw': 0.25 * 1.05 ** k})
        for cod, sector, mercado, tension, e in (('S1', 'residencial', 'regulado', 'BT', 100 * 1.04 ** k),
                                                 ('S2', 'residencial', 'regulado', 'BT', 50 * 1.04 ** k),
                                                 ('S3', 'comercial', 'regulado', 'BT', 80 * 1.02 ** k),
                                                 ('G1', 'industrial', 'libre', 'MT', 500 * (2.0 if anio == BASE else 1.0))):
            out.append({'nivel': 'suministro', 'codigo': cod, 'sistema': 'SE01', 'anio': anio, 'energia_mwh': e,
                        'demanda_mw': e / 4000, 'sector': sector, 'mercado': mercado, 'tension': tension})
    # SED con un año sin registro: queda como hueco, no en cero.
    out += [{'nivel': 'sed', 'codigo': 'SED1', 'sistema': 'SE01', 'anio': a, 'energia_mwh': 10.0, 'demanda_mw': 0.004}
            for a in range(BASE - 9, BASE + 1) if a != BASE - 3]
    return out


# ------------------------------------------------------------------ mercado
def test_072_rf122_informacion_comercial_por_nivel_en_los_diez_anios_con_sus_huecos():
    """072:RF-122 — la información comercial por nivel en los diez años que terminan en el año 00, sin rellenar."""
    r = mk.informacion_comercial(_registros() + [_registros()[0]], anio_base=BASE)
    assert r['anios'] == list(range(BASE - 9, BASE + 1))
    assert set(r['por_nivel']['suministro']) == {'S1', 'S2', 'S3', 'G1'}
    assert len(r['por_nivel']['sistema']['SE01']['anios']) == 10
    huecos = {(h['nivel'], h['codigo']): h for h in r['huecos']}
    assert huecos[('circuito_bt', None)]['motivo'] == mk.SIN_NIVEL
    assert huecos[('alimentador', None)]['motivo'] == mk.SIN_NIVEL
    assert huecos[('sed', 'SED1')]['anios'] == [BASE - 3]
    assert BASE - 3 not in r['por_nivel']['sed']['SED1']['anios']
    assert any('repetidos' in a for a in r['avisos'])


def test_072_rf122_el_libro_comercial_se_lee_por_sus_titulos_y_su_unidad(tmp_path):
    """072:RF-122 — el libro de la empresa se lee por el título de cada columna; la unidad la dice el título."""
    from openpyxl import Workbook

    libro = Workbook()
    h = libro.active
    h.append(['Empresa de prueba'])
    h.append(['Nivel', 'Código', 'Sistema', 'Año', 'Energía (kW.h)', 'Demanda (kW)', 'Sector', 'Mercado',
              'Nivel de tensión'])
    h.append(['Suministro', 'S1', 'SE01', BASE, 120000, 30, 'Residencial', 'Regulado', 'BT'])
    h.append(['Circuito BT', 'C1', 'SE01', BASE, 500000, 120, None, None, 'BT'])
    ruta = tmp_path / 'comercial.xlsx'
    libro.save(ruta)
    r = mk.leer_registros_comerciales(ruta)
    assert r[0]['nivel'] == 'suministro' and r[0]['energia_mwh'] == pytest.approx(120.0)
    assert r[0]['demanda_mw'] == pytest.approx(0.03) and r[0]['sector'] == 'residencial'
    assert r[0]['mercado'] == 'regulado' and r[0]['tension'] == 'BT'
    assert r[1]['nivel'] == 'circuito_bt'
    h['E2'] = 'Energía'
    libro.save(ruta)
    with pytest.raises(PideError, match='unidad'):
        mk.leer_registros_comerciales(ruta)


def test_072_rf123_segmentos_por_sector_mercado_y_tension_con_los_grandes_consumidores_aparte():
    """072:RF-123 — tasas por sector, mercado y nivel de tensión; el gran consumidor, solo y fuera de su segmento."""
    r = mk.evolucion_por_segmento(_registros(), anio_base=BASE, umbral_gran_consumidor_mw=0.2)
    assert len(r['segmentos']) == 2
    seg = {(s['sector'], s['mercado'], s['tension']): s for s in r['segmentos']}
    assert ('industrial', 'libre', 'MT') not in seg          # G1 llega al umbral: se analiza aparte
    assert seg[('residencial', 'regulado', 'BT')]['tasa_energia'] == pytest.approx(0.04)
    assert seg[('comercial', 'regulado', 'BT')]['tasa_energia'] == pytest.approx(0.02)
    assert seg[('residencial', 'regulado', 'BT')]['energia_mwh'][BASE] == pytest.approx(150 * 1.04 ** 9)
    assert [g['cliente'] for g in r['grandes_consumidores']] == ['G1']
    assert r['grandes_consumidores'][0]['energia_mwh'][BASE] == pytest.approx(1000)
    sin = mk.evolucion_por_segmento(_registros(), anio_base=BASE)
    assert sin['grandes_consumidores'] == [] and sin['avisos']
    assert ('industrial', 'libre', 'MT') in {(s['sector'], s['mercado'], s['tension']) for s in sin['segmentos']}


def test_072_rf124_perdidas_y_factor_de_carga_con_su_evolucion_y_su_proyeccion():
    """072:RF-124 — pérdidas y factor de carga por sistema y nivel, medidos y proyectados por su tendencia."""
    balance = [{'sistema': 'SE01', 'nivel': 'MT', 'anio': a, 'ingreso_mwh': 1000.0, 'ventas_mwh': 1000.0 - (12 - (a - 2016) * 0.5) * 10,
                'demanda_mw': 0.25} for a in range(2016, BASE + 1)]
    balance.append({'sistema': 'SE02', 'nivel': 'BT', 'anio': BASE, 'ingreso_mwh': 100.0, 'ventas_mwh': 90.0,
                    'demanda_mw': 0.04})
    r = mk.perdidas_y_factor_de_carga(balance, anio_base=BASE, horizonte=20)
    se01 = r['sistemas']['SE01']['MT']
    assert se01['historico'][2016]['perdidas_pct'] == pytest.approx(12.0)
    assert se01['historico'][BASE]['fc'] == pytest.approx(1000 / (8760 * 0.25))
    assert se01['proyeccion'][BASE + 1]['perdidas_pct'] == pytest.approx(12 - 10 * 0.5)
    assert se01['proyeccion'][BASE + 20]['perdidas_pct'] == pytest.approx(0.0)      # acotada, nunca negativa
    assert len(se01['proyeccion']) == 20
    se02 = r['sistemas']['SE02']['BT']
    assert se02['historico'][BASE]['perdidas_pct'] == pytest.approx(10.0)
    assert se02['proyeccion'][BASE + 1]['perdidas_pct'] is None
    assert {(h['sistema'], h['campo']) for h in r['huecos']} == {('SE02', 'perdidas_pct'), ('SE02', 'fc')}


def test_072_rf125_proyectos_de_electrificacion_y_grandes_consumidores_desde_su_anio():
    """072:RF-125 — los proyectos de la empresa, la DGER y otras entidades y los planes de grandes consumidores."""
    proy = {'SE01': {a: {'mwh': 1000.0, 'mw': 0.25} for a in range(BASE + 1, BASE + 6)}}
    r = mk.sumar_proyectos(proy, [
        {'nombre': 'Electrificación rural', 'entidad': 'DGER', 'zona': 'ZRT', 'sistema': 'SE01', 'anio': BASE + 3,
         'mw': 0.1, 'fc': 0.4},
        {'nombre': 'Ampliación planta', 'tipo': 'gran_consumidor', 'sistema': 'SE01', 'anio': BASE + 2, 'mw': 0.5,
         'mwh': 2000.0},
        {'nombre': 'Sin entidad', 'zona': 'concesion', 'sistema': 'SE01', 'anio': BASE + 2, 'mw': 0.1, 'mwh': 1.0},
        {'nombre': 'Sin energía', 'entidad': 'empresa', 'zona': 'concesion', 'sistema': 'SE01', 'anio': BASE + 2,
         'mw': 0.1}])
    p = r['proyeccion']['SE01']
    assert p[BASE + 1] == {'mwh': 1000.0, 'mw': 0.25}
    assert p[BASE + 2]['mw'] == pytest.approx(0.75) and p[BASE + 2]['mwh'] == pytest.approx(3000.0)
    assert p[BASE + 3]['mwh'] == pytest.approx(3000.0 + 0.1 * 8760 * 0.4)
    assert proy['SE01'][BASE + 3]['mw'] == 0.25           # la proyección de entrada no se toca
    assert {x['nombre']: x['motivo'] for x in r['rechazados']} == {
        'Sin entidad': 'sin entidad de ' + ', '.join(mk.ENTIDADES), 'Sin energía': 'sin energía (MW.h) ni factor de carga'}


def test_072_rf126_formato_01_con_media_y_baja_tension_historico_y_proyectado():
    """072:RF-126 — el Formato N° 01 con su cabecera y el ingreso a MT y BT, diez años históricos y veinte proyectados."""
    hist = {n: {a: {'mwh': f * 1.05 ** (a - BASE), 'mw': f / 4000 * 1.05 ** (a - BASE)} for a in range(BASE - 9, BASE + 1)}
            for n, f in (('MT', 1000.0), ('BT', 800.0))}
    proy = {n: mk.proyectar_por_nivel(hist[n], anio_base=BASE) for n in ('MT', 'BT')}
    assert proy['BT'][BASE + 1]['mwh'] == pytest.approx(800 * 1.05)
    f = mk.formato_01('Empresa de prueba', {'codigo': 'SE01', 'nombre': 'Sistema Uno', 'sector': '2'},
                      historico=hist, proyeccion=proy, anio_base=BASE)
    assert f['cabecera'][0][2] == 'Empresa de prueba' and f['cabecera'][1][2] == 'SE01' and f['cabecera'][1][6] == '2'
    assert len(f['filas']) == 30 and f['filas'][0][0] == BASE - 9 and f['filas'][-1][0] == BASE + 20
    fila = next(x for x in f['filas'] if x[0] == BASE + 1)
    col = {c: i for i, c in enumerate(f['columnas'])}
    assert fila[col['MT Tasa energía %']] == pytest.approx(5.0)
    assert fila[col['BT Tasa demanda %']] == pytest.approx(5.0)
    assert fila[col['BT fc']] == pytest.approx(4000 / 8760)
    assert fila[col['Periodo']] == 'Proyección' and f['huecos'] == []


def test_072_rf127_alumbrado_publico_por_sed_con_fc_05_y_coincidencia_1():
    """072:RF-127 — la demanda de AP de cada SED con factor de carga 0,5 y coincidencia 1,0."""
    r = mk.demanda_ap_por_sed({'SED1': 4380.0, 'SED2': 21.9, 'SED3': None})
    assert r['kw'] == {'SED1': pytest.approx(1000.0), 'SED2': pytest.approx(5.0)}
    assert [h['sed'] for h in r['huecos']] == ['SED3']


def _urbano():
    return mk.clasificar_sistema({'codigo': 'SE01', 'nombre': 'Sistema Uno', 'sector': 'Urbano de media densidad'})


def _suministros():
    return [{'este': 500100.0, 'norte': 8500100.0, 'kw': 100.0, 'nivel': 'BT'},
            {'este': 500700.0, 'norte': 8500200.0, 'kw': 100.0, 'nivel': 'BT'},
            {'este': 501300.0, 'norte': 8500300.0, 'kw': 200.0, 'nivel': 'MT'},
            {'este': 501400.0, 'norte': 8500400.0, 'kw': 300.0, 'nivel': 'MT', 'concentrada': True},
            {'este': None, 'norte': 8500400.0, 'kw': 10.0, 'nivel': 'BT'}]


def test_072_rf128_zonificacion_de_un_sistema_urbano_escalada_a_su_maxima_en_wgs84():
    """072:RF-128 — cuadrículas UTM en MT y BT, la carga difusa escalada a la máxima del sistema, solo en WGS84."""
    z = mk.zonificacion(_urbano(), _suministros(), demanda_max_mw=1.0, crs='EPSG:32718',
                        ap_kw_por_sed={'SED1': 100.0}, punto_sed={'SED1': (500900.0, 8500900.0)})
    assert z['factor_escala'] == pytest.approx((1000 - 300 - 100) / 400)
    mt = z['niveles']['MT'][1000]
    assert sum(c['mw'] for c in mt.values()) == pytest.approx(1.0)
    assert mt[(501000, 8500000)]['mw_concentradas'] == pytest.approx(0.3)
    bt = z['niveles']['BT'][1000]
    assert sum(c['mw'] for c in bt.values()) == pytest.approx((200 * 1.5 + 100) / 1000)
    assert set(z['niveles']['MT']) == {1000, 500, 250}
    assert any('sin coordenada' in a for a in z['avisos'])
    with pytest.raises(PideError, match='WGS84'):
        mk.zonificacion(_urbano(), _suministros(), demanda_max_mw=1.0, crs='EPSG:24878')
    rural = mk.zonificacion(mk.clasificar_sistema({'codigo': 'SE02', 'sector': 'SER'}), _suministros(),
                            demanda_max_mw=1.0, crs='EPSG:32718')
    assert rural['niveles'] == {} and 'urbanas' in rural['motivo']


def test_072_rf129_mapas_a3_a_escala_con_sus_rotulos_y_los_requerimientos(tmp_path):
    """072:RF-129 — mapas de los años 00 a 20 en MT y BT, A3 a escala, rótulos en sus esquinas, dónde y cuándo."""
    celdas = {(0, 0): {'mw': 1.234, 'mw_concentradas': 0.5}}
    rot = mk.rotulos_de_cuadricula(celdas, 1000)
    assert [(r['esquina'], r['texto']) for r in rot] == [('superior_izquierda', '1.23'), ('inferior_izquierda', '0.50')]
    assert rot[0]['x'] < 500 and rot[0]['y'] > 500 and rot[1]['y'] < 500
    assert mk.hojas_a3({(0, 0): {}, (5000, 3000): {}}, 1000)[0] == 25_000
    assert mk.hojas_a3({(0, 0): {}, (12000, 5000): {}}, 1000)[0] == 50_000
    escala, hojas = mk.hojas_a3({(0, 0): {}, (80000, 0): {}}, 1000)
    assert escala == 100_000 and len(hojas) == 2
    zon = {a: mk.zonificacion(_urbano(), _suministros(), demanda_max_mw=1.0 + 0.1 * a, crs='EPSG:32718')
           for a in mk.ANIOS_MAPAS if a != 20}
    r = mk.mapas_de_densidad({'codigo': 'SE01', 'nombre': 'Sistema Uno'}, zon, tmp_path)
    pdfs = [m for m in r['mapas'] if 'pdf' in m]
    assert {(m['anio'], m['nivel']) for m in pdfs} == {(a, n) for a in (0, 4, 8, 12, 16) for n in ('MT', 'BT')}
    assert all(m['escala'] == 25_000 for m in pdfs)
    assert [h['anio'] for h in r['huecos']] == [20]
    caja = [float(x) for x in open(pdfs[0]['pdf'], 'rb').read().split(b'/MediaBox')[1].split(b']')[0]
            .strip(b' [').split()]
    assert caja[2] == pytest.approx(420 / 25.4 * 72, abs=0.1) and caja[3] == pytest.approx(297 / 25.4 * 72, abs=0.1)
    import ezdxf
    dxf = next(m['dxf'] for m in r['mapas'] if 'dxf' in m)
    textos = [e.dxf.text for e in ezdxf.readfile(dxf).modelspace().query('TEXT') if e.dxf.layer == 'ROTULOS']
    assert textos and len(textos) % 2 == 0
    req = mk.requerimientos({a: {'mwh': 1000 + a, 'mw': 1.0 + 0.1 * a} for a in range(21)}, zon)
    assert req['cuanto'][4] == [4, 1004, pytest.approx(1.4)]
    assert req['donde_y_cuando'][0]['desde'] == 0 and req['donde_y_cuando'][0]['hasta'] == 4
    assert all(d['incremento_mw'] > 0 for d in req['donde_y_cuando'])


def test_072_rf130_cada_sistema_en_sector_tipico_o_ser_con_su_ley():
    """072:RF-130 — sector de distribución típico (LCE) o SER (LGER); sin sector, el hueco nombrado."""
    r = {s['codigo']: s for s in mk.clasificar_sistemas([
        {'codigo': 'A', 'sector': 'Urbano de alta densidad'}, {'codigo': 'B', 'sector': 'SER'},
        {'codigo': 'C', 'sector': '3'}, {'codigo': 'D'}, {'codigo': 'E', 'sector': '4', 'urbano': True}])}
    assert len(r) == 5
    assert (r['A']['clase'], r['A']['ley'], r['A']['urbano']) == ('sector_tipico', 'LCE', True)
    assert (r['B']['clase'], r['B']['ley']) == ('SER', 'LGER')
    assert r['C']['clase'] == 'sector_tipico' and r['C']['urbano'] is None and r['C']['motivo'] == mk.SIN_URBANO
    assert r['D']['clase'] is None and r['D']['motivo'] == mk.SIN_SECTOR
    assert r['E']['urbano'] is True


# ------------------------------------------------------------------ diagnóstico
def _elementos():
    return [{'sistema': 'SE01', 'clase': 'tramo_mt', 'instalacion': 'aerea', 'km': 2.0, 'tipo': 'AAAC 70', 'kv': 10.0},
            {'sistema': 'SE01', 'clase': 'tramo_mt', 'instalacion': 'subterranea', 'km': 0.5, 'tipo': 'N2XSY 70',
             'kv': 10.0},
            {'sistema': 'SE01', 'clase': 'epys', 'instalacion': 'aerea', 'tipo': 'reconectador'},
            {'sistema': 'SE01', 'clase': 'poste_mt', 'material': 'Concreto armado', 'cantidad': 30},
            {'sistema': 'SE01', 'clase': 'poste_mt', 'material': 'Madera', 'cantidad': 5},
            {'sistema': 'SE01', 'clase': 'sed', 'instalacion': 'aerea', 'propietario': 'empresa', 'kva': 100.0},
            {'sistema': 'SE01', 'clase': 'sed', 'instalacion': 'subterranea', 'propietario': 'terceros', 'kva': 250.0},
            {'sistema': 'SE01', 'clase': 'sed', 'instalacion': 'aerea', 'kva': 50.0},
            {'sistema': 'SE01', 'clase': 'lampara', 'tipo': 'Vapor de sodio 70 W', 'cantidad': 12},
            {'sistema': 'SE01', 'clase': 'lampara', 'tipo': 'LED 40 W', 'cantidad': 3},
            {'sistema': 'SE02', 'clase': 'tramo_mt', 'instalacion': 'aerea', 'km': 1.0, 'kv': 22.9}]


def test_072_rf131_tabla_3_y_formato_02_con_las_columnas_del_anexo_y_sus_huecos():
    """072:RF-131 — la Tabla N° 3 y el Formato N° 02: cada columna del Anexo, y lo que la fuente no trae, vacío."""
    m = dg.metrados_tabla_3(_elementos())
    assert len(m['columnas']) == 46
    s1 = m['por_sistema']['SE01']
    assert s1['MT Redes Aéreas km'] == 2.0 and s1['MT Redes Total km'] == 2.5
    assert s1['MT Postes Concreto cantidad'] == 30 and s1['MT Postes Total cantidad'] == 35
    assert s1['SED Aéreas Empresa kVA'] == 100.0 and s1['SED Subterráneas Terceros cantidad'] == 1
    assert s1['SED Total Total kVA'] == 350.0                 # la de propietario desconocido no se cuenta
    assert s1['BT Equipos AP Vapor de Sodio cantidad'] == 12 and s1['BT Equipos AP Otros cantidad'] == 3
    assert s1['BT Redes SP Total km'] is None                 # la fuente no trae la red de baja
    assert m['por_sistema']['SE02']['MT Postes Total cantidad'] is None
    assert m['empresa']['MT Redes Total km'] == 3.5 and m['empresa']['MT Postes Total cantidad'] is None
    motivos = [h['motivo'] for h in m['huecos'] if h['sistema'] == 'SE01']
    assert any('sin propietario' in x for x in motivos) and any('servicio particular' in x for x in motivos)
    f02 = dg.formato_02(m, 'Empresa de prueba', {'SE01': {'nombre': 'Uno', 'sector': '2'}})
    assert f02[1] == ['Código', 'SE01', 'SE02'] and f02[3][1] == '2' and len(f02) == 4 + 46
    assert dg.tabla_3(m)[1] == ['MT Redes Aéreas km', 3.0]


def test_072_rf131_descripcion_de_cada_sistema_y_elementos_del_modelo_convertido():
    """072:RF-131 — tipo de sistema, topología, tensiones y tecnología de cada sistema, también desde el modelo."""
    linea = lambda s, a, b, aereo: SimpleNamespace(section_id=s, from_node=a, to_node=b, overhead=aereo,  # noqa: E731
                                                   length_m=1000.0, source_type_code='AAAC')
    modelo = SimpleNamespace(nominal_kv=10.0, lines=[linea('T1', 'A', 'B', True), linea('T2', 'B', 'C', True),
                                                     linea('T3', 'C', 'A', False)],
                             devices=[SimpleNamespace(section_id='T3', kind='seccionador', on_off=0)],
                             couplers=[], seds=[SimpleNamespace(section_id='T2', design_kva=160.0)])
    hecho = dg.elementos_del_modelo(modelo, 'SE01')
    assert len(hecho) == 2
    elementos, ramas = hecho
    assert {e['clase'] for e in elementos} == {'tramo_mt', 'epys', 'sed'}
    assert next(e for e in elementos if e['clase'] == 'epys')['instalacion'] == 'subterranea'
    c = dg.caracteristicas_por_sistema(elementos, sistemas={'SE01': {'neutro': 'aislado'}}, ramas={'SE01': ramas})
    s = c['sistemas']['SE01']
    assert s['tipo_de_sistema'] == 'delta neutro aislado'
    assert s['topologia'] == {'topologia': 'radial', 'caminos_cerrados': 0, 'enlaces_abiertos': 1}
    assert s['niveles_kv'] == [10.0] and s['tecnologia']['transformadores'] == {'160 kVA': 1}
    cerrado = dg.caracteristicas_por_sistema(elementos, ramas={'SE01': [(a, b, True) for a, b, _ in ramas]})
    assert cerrado['sistemas']['SE01']['topologia']['topologia'] == 'anillo'
    assert {h['campo'] for h in cerrado['huecos']} >= {'tipo de sistema', 'postes', 'lamparas'}


def test_072_rf132_estado_por_sistema_y_remodelacion_por_fallas_frecuentes():
    """072:RF-132 — antigüedad, conservación, estandarización y seguridad por sistema; remodelación por fallas."""
    e = dg.estado_por_sistema([
        {'sistema': 'SE01', 'anio_instalacion': 1985, 'estado': 'Malo', 'estandar': False,
         'distancias_seguridad': 'no_cumple'},
        {'sistema': 'SE01', 'anio_instalacion': 2015, 'estado': 'bueno', 'estandar': True},
        {'sistema': 'SE01'}], anio_00=BASE, vida_util_anios=30)
    s = e['sistemas']['SE01']
    assert s['instalaciones'] == 3 and s['pasan_vida_util'] == 1 and s['sin_antiguedad'] == 1
    assert s['edad_media_anios'] == pytest.approx(25.0) and s['edad_maxima_anios'] == 40
    assert s['conservacion'] == {'malo': 1, 'bueno': 1, 'sin dato': 1}
    assert s['estandarizacion'] == {'fuera de estándar': 1, 'estandar': 1, 'sin dato': 1}
    assert s['seguridad']['no_cumple'] == 1
    alt, avisos = dg.remodelacion_por_fallas({'T10': {'alimentador': 'AL1', 'fallas': 12},
                                              'T11': {'alimentador': 'AL1', 'fallas': 2}},
                                             anios_periodo=4, umbral_fallas_anio=2.0, primer_anio=4)
    assert [(a['elemento'], a['alternativa'], a['causa'], a['anio']) for a in alt] == [
        ('T10', 'remodelacion', 'fallas_frecuentes', 4)]
    assert avisos == []
    assert dg.remodelacion_por_fallas({'T10': {'fallas': 12}}, anios_periodo=4, umbral_fallas_anio=None,
                                      primer_anio=4)[0] == []


def test_072_rf133_contingencias_frente_a_los_limites_de_emergencia_y_perdidas_de_energia():
    """072:RF-133 — cada contingencia contra los límites de emergencia; la energía perdida del año base."""
    r = dg.diagnostico_en_contingencia([
        {'elemento': 'T1', 'alimentador': 'AL1', 'vm_min_pu': 0.93, 'cargabilidad_max_pct': 90, 'kw_sin_servir': 0},
        {'elemento': 'T2', 'alimentador': 'AL1', 'vm_min_pu': 0.88, 'cargabilidad_max_pct': 130, 'kw_sin_servir': 50,
         'recuperada_por': 'S5'}], tension_min_pu=0.90, cargabilidad_max_pct=120, kw_sin_servir_max=0)
    assert (r['cumplen'], r['no_cumplen']) == (1, 1)
    assert {v['campo'] for v in r['contingencias'][1]['violaciones']} == {'vm_min_pu', 'cargabilidad_max_pct',
                                                                          'kw_sin_servir'}
    sin = dg.diagnostico_en_contingencia([{'elemento': 'T1', 'vm_min_pu': 0.5}], tension_min_pu=None,
                                         cargabilidad_max_pct=None, kw_sin_servir_max=None)
    assert sin['cumplen'] == 1 and len(sin['avisos']) == 3
    assert dg.perdidas_de_energia(100.0, 0.3)['mwh'] == pytest.approx(262.8)
    assert dg.perdidas_de_energia(100.0, None)['mwh'] is None


def test_072_rf134_perfil_de_p_y_q_a_lo_largo_del_alimentador_y_compensacion_que_falta():
    """072:RF-134 — perfil de P y Q desde la cabecera, tramos sobre la cargabilidad y kvar para el fp objetivo."""
    r = dg.perfiles_pq([{'alimentador': 'AL1', 'tramo': 'T3', 'distancia_km': 3.0, 'p_kw': 400, 'q_kvar': 300,
                         'cargabilidad_pct': 40},
                        {'alimentador': 'AL1', 'tramo': 'T1', 'distancia_km': 0.0, 'p_kw': 1000, 'q_kvar': 750,
                         'cargabilidad_pct': 105}], cargabilidad_max_pct=100, fp_objetivo=0.95)
    a = r['alimentadores']['AL1']
    assert [x['tramo'] for x in a['perfil']] == ['T1', 'T3']
    assert a['fp_cabecera'] == pytest.approx(0.8) and a['sobre_cargabilidad'] == ['T1']
    assert a['kvar_para_fp_objetivo'] == pytest.approx(750 - 1000 * math.tan(math.acos(0.95)))


def test_072_rf135_tabla_4_y_formato_05_tecnicas_y_no_tecnicas_por_nivel_frente_al_vad():
    """072:RF-135 — pérdidas de energía y potencia por nivel: técnicas por componente, no técnicas y total."""
    n = {'ingreso_mwh': 1000.0, 'ingreso_kw': 250.0, 'total_mwh': 100.0, 'total_kw': 20.0,
         'tecnicas_mwh': {'SED': 20.0, 'redes_SP': 30.0, 'redes_AP': 10.0},
         'tecnicas_kw': {'SED': 5.0, 'redes_SP': 6.0, 'redes_AP': 1.0}}
    r = dg.balance_de_perdidas({'SE01': {'MT': n, 'BT': n},
                                'SE02': {'MT': {**n, 'tecnicas_mwh': {'SED': 20.0}}}},
                               reconocidas={'MT': {'energia_pct': 8.0, 'potencia_pct': 9.0}})
    assert len(r['f05']) == 4
    f05 = {(f[0], f[1]): f[2:] for f in r['f05'][1:]}
    assert f05[('SE01', 'MT')] == pytest.approx([2.0, 3.0, 1.0, 4.0, 10.0, 2.0, 2.4, 0.4, 3.2, 8.0])
    assert f05[('SE02', 'MT')][3] is None                         # sin una componente, no hay no técnicas
    assert r['tabla_4'][1][0] == 'MT' and r['tabla_4'][1][5] == pytest.approx(10.0)
    assert r['tabla_4'][1][4] is None                             # la empresa no deduce con un sistema incompleto
    assert any(h['sistema'] == 'SE02' and h['nivel'] == 'BT' for h in r['huecos'])
    assert {(x['magnitud'], round(x['exceso_pct'], 6)) for x in r['frente_al_vad']} == {('energía', 2.0),
                                                                                       ('potencia', -1.0)}


def test_072_rf136_enlaces_en_la_misma_set_o_en_otra_y_reconfiguracion_que_equilibra():
    """072:RF-136 — enlaces por SET con su equipo; la reconfiguración que equilibra dos alimentadores enlazados."""
    alim = {'AL1': {'set': 'SET A', 'kw': 6000.0, 'cargabilidad_pct': 120.0},
            'AL2': {'set': 'SET A', 'kw': 2000.0, 'cargabilidad_pct': 40.0},
            'AL3': {'set': 'SET B', 'kw': 1000.0, 'cargabilidad_pct': 50.0}}
    r = dg.enlaces_y_reconfiguracion([{'punto': 'E1', 'a': 'AL1', 'b': 'AL2', 'equipo': 'reconectador'},
                                      {'punto': 'E2', 'a': 'AL1', 'b': 'AL3', 'equipo': 'fusible'}], alim,
                                     cargabilidad_max_pct=100)
    assert [(e['punto'], e['ambito'], e['transferible'], e['bajo_carga']) for e in r['enlaces']] == [
        ('E1', 'misma SET', True, True), ('E2', 'otra SET', False, False)]
    assert len(r['reconfiguraciones']) == 1
    (p,) = r['reconfiguraciones']
    assert (p['donante'], p['receptor']) == ('AL1', 'AL2')
    assert p['kw'] == pytest.approx(2000.0) and p['cargabilidad_despues_pct'] == pytest.approx(80.0)


def test_072_rf137_opciones_de_maniobra_y_coordinacion_de_la_049():
    """072:RF-137 — opciones de maniobra, la carga que no se puede seccionar y la selectividad de la spec 049."""
    r = dg.maniobra_y_coordinacion(
        [{'codigo': 'R1', 'alimentador': 'AL1', 'tipo': 'reconectador', 'kw_aguas_abajo': 600.0},
         {'codigo': 'S1', 'alimentador': 'AL1', 'tipo': 'seccionador', 'kw_aguas_abajo': 200.0}],
        {'AL1': 1000.0, 'AL2': 500.0},
        coordinacion={'estado': 'no_cumple', 'violaciones': [{'tipo': 'cti', 'dispositivo': 'R1'},
                                                             {'tipo': 'cti', 'dispositivo': 'X9'}]})
    a = r['alimentadores']['AL1']
    assert a['opciones'] == 2 and a['kw_no_seccionable'] == pytest.approx(400.0)
    assert a['flexibilidad_pct'] == pytest.approx(60.0)
    assert a['coordinacion']['violaciones'] == [{'tipo': 'cti', 'dispositivo': 'R1'}]
    assert r['alimentadores']['AL2']['opciones'] == 0 and r['alimentadores']['AL2']['flexibilidad_pct'] is None
    assert dg.maniobra_y_coordinacion([], {'AL1': 1.0})['avisos']


def test_072_rf138_saifi_saidi_n_y_d_anuales_tabla_5_formato_06_y_escenario_base():
    """072:RF-138 — SAIFI, SAIDI, N y D del año, la Tabla N° 5, el Formato N° 06 y la confiabilidad en el escenario base."""
    clientes = {'A1': 100, 'A2': 300, 'B1': 50}
    alim = {'A1': 'AL1', 'A2': 'AL1', 'B1': 'AL2'}
    r = dg.indicadores_de_continuidad([
        {'alimentador': 'AL1', 'inicio': dt.datetime(BASE, 3, 1), 'duracion_h': 2.0, 'seds': ['A1']},
        {'alimentador': 'AL1', 'inicio': dt.datetime(BASE, 5, 1), 'duracion_h': 1.0},
        {'alimentador': 'AL1', 'inicio': dt.datetime(BASE - 1, 5, 1), 'duracion_h': 9.0},
        {'alimentador': 'AL2', 'inicio': f'{BASE}-07-01', 'duracion_h': 0.02}],
        anio=BASE, clientes_por_sed=clientes, alimentador_de_sed=alim, duracion_minima_h=0.05)
    a1 = r['alimentadores']['AL1']
    assert a1['saifi'] == pytest.approx((100 + 400) / 400) and a1['saidi'] == pytest.approx((100 * 2 + 400 * 1) / 400)
    assert (a1['n'], a1['d']) == (2, pytest.approx(3.0)) and a1['n_d_cota_superior'] is True
    assert r['alimentadores']['AL2']['saifi'] == 0 and r['excluidas'] == {
        'fuera del año': 1, 'más corta que la duración mínima del perfil': 1}
    t = dg.tabla_5(r, {'AL1': 'SE01', 'AL2': 'SE01'}, {'AL1': 'SET A'})
    assert t['f06'][1][:3] == ['SE01', 'SET A', 'AL1'] and t['f06'][1][5:7] == [2, pytest.approx(3.0)]
    assert t['tabla_5'][1][0] == 'SE01' and t['tabla_5'][1][1] == pytest.approx(500 / 450)
    problemas = dg.confiabilidad_inadecuada(r, {'saifi': 1.0, 'n': 5})
    assert [(p.elemento, p.tipo, p.causa) for p in problemas] == [('AL1', 'confiabilidad',
                                                                   'confiabilidad_fuera_de_tolerancia')]
    base = dg.escenario_base({'sistemas': {'SE01': {'tipo_de_sistema': 'x'}}}, {'sistemas': {}},
                             [*problemas, Problema('tension', 'B_MT', 0.9, 0.95, 'caida_de_tension', 'e')],
                             {'AL1': 'SE01', 'B_MT': 'SE01'})
    cond = base['sistemas']['SE01']['condiciones_inadecuadas']
    assert len(cond['confiabilidad']) == 1 and len(cond['tension']) == 1
    assert base['sistemas']['SE01']['caracteristicas'] == {'tipo_de_sistema': 'x'}


def test_072_rf138_las_interrupciones_se_leen_del_historico_como_en_la_confiabilidad():
    """072:RF-138 — el libro histórico de interrupciones se lee con las mismas columnas que la spec 012."""
    titulos = ['Fecha inicio', 'Hora inicio', 'Duración (min)', 'Alimentador', 'Causa']
    filas = [[dt.datetime(BASE, 1, 5), dt.time(10, 0), 90, 'AL1', 'Falla en red'],
             [dt.datetime(BASE, 2, 5), dt.time(11, 0), 30, 'AL2', 'Falla en red'],
             [None, None, 10, 'AL1', 'x']]
    r = dg.interrupciones_del_historico(titulos, filas, ['AL1', 'AL2'])
    assert [(i['alimentador'], i['duracion_h']) for i in r] == [('AL1', pytest.approx(1.5)), ('AL2', pytest.approx(0.5))]
    assert r[0]['inicio'].year == BASE


def test_072_rf139_formatos_03_y_04_por_sistema_con_su_cabecera_su_nota_y_la_demanda_de_cada_sed():
    """072:RF-139 — los Formatos N° 03 y 04 por sistema, con Empresa, Sistema y Sector, la nota y la P y el fp de la SED."""
    f03 = [['SET A', 'AL1', 10.0, 1.2, 0.95, 0.6, 8.0, 4.5], ['SET B', 'AL3', 22.9, 2.0, 0.9, 0.6, 20.0, 3.0]]
    f04 = [['SET A', 'AL1', 'SED1', 0.38, None, None, 0.6, None, 2.5]]
    r = dg.formatos_03_04('Empresa de prueba', {'SE01': {'nombre': 'Uno', 'sector': '2'}}, f03=f03, f04=f04,
                          sistema_de={'AL1': 'SE01', 'AL3': 'SE02'}, sed_pq={'SED1': {'p_kw': 80.0, 'q_kvar': 60.0}})
    h3 = r['F03']
    assert h3[0] == ['Empresa', 'Nombre:', 'Empresa de prueba']
    assert h3[1][:3] == ['Sistema Eléctrico', 'Código:', 'SE01'] and h3[1][6] == '2'
    assert h3[3][1] == 'AL1' and h3[4] == [dg.NOTA_MAXIMA]
    assert sum(1 for f in h3 if f and f[0] == 'Sistema Eléctrico') == 2
    fila = next(f for f in r['F04'] if f and f[0] == 'SET A')
    assert fila[4] == pytest.approx(0.08) and fila[5] == pytest.approx(0.8)
    assert r['F04'][4] == [dg.NOTA_F04]

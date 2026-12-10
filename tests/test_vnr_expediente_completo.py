"""108:RF-96 a RF-108: el expediente VNR-GIS entero según la Guía (RCD 232-2017-OS/CD): la organización, las INE, el
catastro y las conexiones (RF-96), la validación (RF-97 a RF-99), las altas y bajas por estado y fechas (RF-100), el
metrado existente (RF-101), la cabecera del Anexo 5 (RF-102), las INE reportadas, adaptadas y su D1 (RF-103 a RF-106),
las subestaciones B1 y B2 (RF-107) y el calendario del art. 19.1 (RF-108). Base inventada en SQLite con las tablas y
campos del expediente oficial; lo real, solo con ``CSG_VNR_BAK`` (se omite sin ella)."""
import os
import sqlite3
from pathlib import Path

import pytest

import test_vnr_expediente as base
from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_anexo2, cargar_anexo5

RAIZ = Path(__file__).resolve().parents[1]
REG = base.REG
A2 = cargar_anexo2(RAIZ / 'config' / 'vnr' / 'anexo2_codigos.json')
A5 = cargar_anexo5(RAIZ / 'config' / 'vnr' / 'anexo5_formatos.json')
X0, Y0 = base.X0, base.Y0

try:  # en la base no existen: la prueba falla por aserción, no por importación
    from convertersmartgrid.adaptadores.entrada.vnr.connectors import expediente_vnr as ex
    from convertersmartgrid.adaptadores.vad import vnr_altas_bajas as ab
    from convertersmartgrid.adaptadores.vad import vnr_expediente as ve
    from convertersmartgrid.adaptadores.vad import vnr_validacion as va
    from convertersmartgrid.aplicacion.vad import vnr_ine as vi
    from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_guia_tablas
    GUIA = cargar_guia_tablas()
except ImportError:  # pragma: no cover - solo en la base
    ex = ab = ve = va = vi = GUIA = None


def _m():
    assert None not in (ex, ab, ve, va, vi, GUIA), 'falta la lectura completa del expediente VNR-GIS (108:RF-96)'
    return ex, ve


def _cuadro(cod, campo, x0, y0, lado, *, desde=0, cerrar=False):
    pts = [(x0, y0), (x0 + lado, y0), (x0 + lado, y0 + lado), (x0, y0 + lado)]
    if cerrar:
        pts.append(pts[0])
    return [(cod, desde + i, x, y) for i, (x, y) in enumerate(pts)]


VER = ['Cod', 'SecVertice', 'UTMEste', 'UTMNorte']
NUEVAS = {
    'empEmpresa': (['CodEmpresa', 'Nombre', 'Datum', 'ZonaUTM', 'MaxDemTotal', 'MaxDemAP', 'AnhoFijacion'],
                   [('EMP1', 'Empresa de prueba', 'WGS84', '18', 1500.0, 120.0, '2027')]),
    'empCentroTransformacion': (['CodSet', 'Nombre', 'PotInstalada', 'CodTenNomiCT1', 'UTMEste', 'UTMNorte'],
                                [('SET1', 'SET uno', 25000.0, 'G', X0 - 30, Y0)]),
    'mtSalida': (['CodSalidaMT', 'CodSet', 'CodSisElectrico', 'CodTenNomi', 'EtiquetaSalida', 'CodTipoSalidaMT',
                  'UTMEste', 'UTMNorte'],
                 [('S1', 'SET1', 'SE01', 'D', 'A01', 'CT', X0 - 90, Y0),       # 60 m de su SET: más de 50 m
                  ('S9', 'SET1', 'SE99', 'D', 'A09', 'AS', X0 - 900, Y0)]),     # AS: sin la restricción
    'empUnidadGestion': (['CodUnidadGestion', 'CodTipoUnidadGestion', 'Nombre'], [('U1', 'SC', 'Sede')]),
    'empUnidadOrganica': (['CodUnidadOrganica', 'CodTipoUnidadOrganica', 'CodUnidadGestion'],
                          [('UO1', 'LI', 'U1'), ('UO2', 'AP', 'U1')]),
    'empRecursosHumanos': (['CodTipoCargo', 'CantidadEmpleados', 'CodUnidadOrganica'],
                           [('GE', 1, 'UO1'), ('SU', 2, 'UO1'), ('PR', 10, 'UO2'), ('TE', 20, 'UO2')]),
    'gdCentro': (['CodCGD', 'CodTipoGeneracionDistribuida', 'PotInstalada', 'EstadoVnr'], [('GD1', 'FV', 50.0, 'E')]),
    'mtNodoEnlace': (['CodNodoMT', 'CodTramoMT', 'CodSed', 'UTMEste', 'UTMNorte'],
                     [('NE1', 'T1', 'E1', X0 + 500, Y0 + 8)]),                  # 8 m de su SED: más de 5 m
    'btAcometida': (['CodAcometida', 'CodTipoInstalacion', 'CodTramoBT', 'EstadoVnr'], [('AC1', 'S', 'BT1', 'E')]),
    'verAcometida': (['CodAcometida', 'SecVertice', 'UTMEste', 'UTMNorte'],
                     [('AC1', 0, X0 + 520, Y0), ('AC1', 1, X0 + 520, Y0 + 15)]),
    'btPuntoConexionSuministro': (['CodPtoConexion', 'CodAcometida', 'EstadoVnr', 'UTMEste', 'UTMNorte'],
                                  [('PC1', 'AC1', 'E', X0 + 520, Y0 + 15), ('PC2', 'AC1', 'E', X0 + 520, Y0 + 16)]),
    'SuministroNoConvencional': (['CodSumNoConvencional', 'CodRegion', 'CodSisElectrico', 'CodNorma', 'EstadoVnr'],
                                 [('NC1', 'CO', 'SE01', 'MN00101', 'E')]),
    'inePredio': (['CodPredio', 'CodUnidadGestion', 'ClasificadorSCO', 'Superficie', 'CostoUnitario', 'EstadoVnr',
                   'Propiedad'],
                  [('PR1', 'U1', 'B3', 300.0, 400.0, 'E', 'D'), ('PR2', 'U1', 'A1', 500.0, 50.0, 'E', 'D'),
                   ('PR3', 'U1', 'B3', 100.0, 400.0, 'E', 'D'), ('PR9', 'U1', 'B3', 999.0, 1.0, 'E', 'T')]),
    'verPredio': (['CodPredio', 'SecVertice', 'UTMEste', 'UTMNorte'], _cuadro('PR1', '', X0 + 100, Y0 + 100, 20)),
    'ineEquipo': (['CodEquipo', 'CodUnidadGestion', 'ClasificadorSCO', 'Cantidad', 'CostoUnitario', 'EstadoVnr'],
                  [('EQ1', 'U1', 'G1', 100.0, 800.0, 'E'), ('EQ2', 'U1', 'C3', 3.0, 30000.0, 'E'),
                   ('EQ3', 'U1', 'H1', 2.0, None, 'E')]),
    'catVia': (['CodVia', 'Nombre', 'Denominacion'], [('V1', 'Calle', 'JR')]),
    'catTramoVia': (['CodTramoVia', 'CodVia', 'AnchoVia', 'CodTipoAlumbrado'], [('TV1', 'V1', 8.125, '3')]),
    'verTramoVia': (['CodTramoVia', 'SecVertice', 'UTMEste', 'UTMNorte'],
                    [('TV1', 0, X0, Y0 + 1), ('TV1', 1, X0 + 500, Y0 + 1)]),
    'catZonaMonumental': (['CodMonumental', 'Nombre'], [('ZM1', 'Centro histórico')]),
    'verZonaMonumental': (['CodMonumental', 'SecVertice', 'UTMEste', 'UTMNorte'],
                          _cuadro('ZM1', '', X0 + 690, Y0 - 10, 20, cerrar=True)),
    'catParque': (['CodParque', 'CodTipoParque'], [('PQ1', 'P')]),
    'verParque': (['CodParque', 'SecVertice', 'UTMEste', 'UTMNorte'], _cuadro('PQ1', '', X0 + 300, Y0 + 50, 10,
                                                                               cerrar=True)),
    'catManzana': (['CodManzana'], [('MZ1',)]),
    'verManzana': (['CodManzana', 'SecVertice', 'UTMEste', 'UTMNorte'],
                   _cuadro('MZ1', '', X0 + 200, Y0 + 50, 30, desde=1, cerrar=True)),   # secuencia desde 1
    'catZonaConcesion': (['CodConcesion'], [('ZC1',)]),
    'verZonaConcesion': (['CodConcesion', 'SecVertice', 'UTMEste', 'UTMNorte'],
                         _cuadro('ZC1', '', X0 - 2000, Y0 - 2000, 4000, cerrar=True)),
}


def _red(**cambios):
    red = {**base.RED, **NUEVAS}
    cols, filas = base.RED['Estructura']           # P4: estructura BT en el punto de la estructura MT P1
    red['Estructura'] = (cols, [*filas, ('P4', None, 'BT1', 'P4', 'PX0802', 'C', 'E', X0, Y0)])
    cols, filas = base.RED['Sed']                  # la SED elevadora (2 B1 del Anexo 2) es otra subestación
    b1 = next(c['codigo'] for c in A2['codigos'] if c['grupo'].split()[0] == '2'
              and c['subcomponente'].split()[0] == 'B1')
    red['Sed'] = (cols, [*filas, ('E9', 'U1', 'S1', 'D', 'G', 0.0, 5000.0, 'SE-9', b1, 'E', X0 + 10, Y0 + 10)])
    cols, filas = base.RED['Suministro']           # las conexiones con códigos del grupo 4 del Anexo 2 (16.4)
    red['Suministro'] = (cols, [(*f[:3], 'BT00031', *f[4:]) for f in filas])
    cols, filas = NUEVAS['SuministroNoConvencional']
    red['SuministroNoConvencional'] = (cols, [(*f[:3], 'BT00700', *f[4:]) for f in filas])
    red.update(cambios)
    return red


@pytest.fixture
def expediente(tmp_path):
    if ex is None:
        yield None
        return
    red, param = base._base(tmp_path / 'red.db', _red()), base._base(tmp_path / 'param.db', base.PARAM)
    with sqlite3.connect(red) as cr, sqlite3.connect(param) as cp:
        yield ex.leer_expediente(cr, cp)


def test_108_rf96_lee_organizacion_ine_catastro_y_conexiones(expediente):
    """108:RF-96 — la empresa, sus centros de transformación, unidades de gestión y orgánicas y su personal (art.
    5.4); los predios y el equipamiento de INE; las vías, tramos de vía, parques, manzanas, zonas históricas y de
    concesión; acometida y punto de conexión del suministro; el no convencional aparte; la generación distribuida
    leída y fuera del VNR."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    org = inv.anexos['organizacion']
    assert org['empresa']['codigo'] == 'EMP1' and org['empresa']['anio_fijacion'] == '2027'
    assert org['centros_transformacion']['SET1']['x'] == X0 - 30
    assert org['unidades_gestion']['U1']['tipo'] == 'SC'
    assert sum(r['cantidad'] for r in org['recursos_humanos']) == 33
    assert [p['codigo'] for p in inv.anexos['ine']['predios']] == ['PR1', 'PR2', 'PR3', 'PR9']
    assert {e['sco'] for e in inv.anexos['ine']['equipos']} == {'G1', 'C3', 'H1'}
    cat = inv.anexos['catastro']
    assert (cat['vias'], cat['tramos_via'], cat['parques'], cat['manzanas']) == (1, 1, 1, 1)
    assert set(cat['zonas_monumentales']) == {'ZM1'} and set(cat['zonas_concesion']) == {'ZC1'}
    assert inv.anexos['conexiones'] == {'acometidas': 1, 'por_instalacion': {'S': 1}, 'puntos_conexion': 2,
                                        'nodos_enlace': 1}
    u1 = next(e for e in inv.elementos if e.fila == 'U1')
    assert u1.datos['acometida'] == 'AC1' and u1.datos['instalacion'] == 'S'
    nc = next(e for e in inv.elementos if e.elemento == 'suministro_nc')
    assert (nc.fila, nc.sistema, nc.datos['region']) == ('NC1', 'SE01', 'CO')
    assert inv.excluidos['generación distribuida: sin subcomponente en el Anexo 3'] == 1
    assert inv.anexos['generacion_distribuida'][0]['codigo'] == 'GD1'
    assert ve.de_dict(ve.a_dict(inv)).anexos == inv.anexos


def test_108_rf96_zona_historica_y_calle_angosta_llegan_a_la_adaptacion(expediente):
    """108:RF-96, RF-120 — las zonas monumentales y los tramos de vía se leen una sola vez: el catastro del inventario
    nombra las mismas zonas con las que la adaptación (arts. 43 y 44) marca el tramo que va por una calle de 8,125 m
    (≤ 12 m, art. 44.1) como «calle_angosta» en ``Tramo.especial``."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    assert 'especiales' not in inv.anexos                                          # sin una segunda marca de tramos
    assert [z['codigo'] for z in inv.zonas_monumentales] == ['ZM1']
    assert inv.anexos['catastro']['zonas_monumentales'] == {'ZM1': inv.zonas_monumentales[0]['poligono']}
    assert [(v['codigo'], v['ancho_m']) for v in inv.vias] == [('TV1', 8.125)]
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                                registro=REG, anexo2=A2, anexo6=base.A6, sistemas=['SE01'])
    assert [a.existente.especial for a in est.adaptados_mt] == ['calle_angosta']   # T1 (T2 es subterráneo: N203506)


def test_108_rf97_identificadores_decimales_utm_fechas_y_codigos(expediente):
    """108:RF-97 — art. 9.2 (dos decimales), 9.3 (id único, alfanumérico, del ancho de su tabla del Anexo 4), 9.5
    (fechas), 5.3 y 9.6 (una zona UTM registrada) y los códigos de las tablas del Anexo 3, cada uno con su cita."""
    _m()
    v = va.validar_expediente(expediente, GUIA, REG)
    pr = v['por_regla']
    assert pr['vnr.guia.9.2'] == 1 and any('AnchoVia' in d['elemento'] for d in v['detalle'])
    assert pr.get('vnr.guia.9.3', 0) == 0
    malos = ex.ExpedienteVnr(filas={'sed': [{'CodSed': 'E-1'}, {'CodSed': 'E1'}, {'CodSed': 'E1'},
                                            {'CodSed': 'X' * 13}]}, tablas={'sed': 'Sed'})
    v2 = va.validar_expediente(malos, GUIA, REG)
    motivos = [d['motivo'] for d in v2['detalle'] if d['regla'] == 'vnr.guia.9.3']
    assert any('alfanumérico' in m for m in motivos) and any('repetido 2 veces' in m for m in motivos)
    assert any('13 caracteres' in m and 'admite 12' in m for m in motivos)
    assert all(d['cita'].startswith('RCD 232-2017-OS/CD') for d in v['detalle'])
    assert any(d['elemento'] == 'empSistemaElectrico.CodTipoSistema' and 'Tabla N° 23' in d['motivo']
               and d['motivo'].endswith(': U') for d in v['detalle'])            # «U» no es de la Tabla N° 23
    assert not any('CodTenNomi' in d['elemento'] for d in v['detalle'])           # «Y» (380/220 V) sí es de la 9
    assert any('FecPuestaServicio' in h for h in v['huecos'])
    fechas = ex.ExpedienteVnr(filas={'sed': [
        {'CodSed': 'A', 'EstadoVnr': 'E', 'FecPuestaServicio': '', 'FecRetiro': ''},
        {'CodSed': 'B', 'EstadoVnr': 'X', 'FecPuestaServicio': '2001-01-01', 'FecRetiro': ''},
        {'CodSed': 'C', 'EstadoVnr': 'E', 'FecPuestaServicio': '2001-01-01', 'FecRetiro': '2020-01-01'}]},
        tablas={'sed': 'Sed'})
    m3 = [d['motivo'] for d in va.validar_expediente(fechas, GUIA, REG)['detalle'] if d['regla'] == 'vnr.guia.9.5']
    assert m3 == ['1 elementos sin fecha de puesta en servicio', '1 eliminados (X) sin fecha de retiro',
                  '1 no eliminados con fecha de retiro']
    utm = ex.ExpedienteVnr(filas={'empresa': [{'CodEmpresa': 'E', 'Datum': 'WGS84', 'ZonaUTM': '16'}],
                                  'sed': [{'CodSed': 'A', 'UTMEste': 5.0, 'UTMNorte': Y0}]}, tablas={})
    m4 = va.validar_expediente(utm, GUIA, REG)['por_regla']
    assert m4['vnr.guia.9.6'] == 2


def test_108_rf98_geometria_secuencia_poligonos_y_distancias(expediente):
    """108:RF-98 — Anexo 1, num. 2 y Anexo 4: vértices desde cero (los de la base inventada empiezan en 1), el polígono
    abierto se cierra y se dice, la salida MT a más de 50 m de su SET (la AS no), el nodo de enlace a más de 5 m de su
    SED, el punto de conexión fuera del final de su acometida, y las SED dentro de la zona de concesión."""
    _m()
    v = va.validar_expediente(expediente, GUIA, REG)
    el = {d['elemento']: d for d in v['detalle']}
    assert 'verManzana MZ1' in el and 'desde cero' in el['verManzana MZ1']['motivo']
    assert 'verTramoMT T1' in el                                   # 1, 2: la base inventada empieza en 1
    assert any('verPredio PR1' in a and 'se cierra' in a for a in v['avisos'])
    assert v['poligonos']['CodPredio'] == 1
    assert 'mtSalida S1' in el and '60.00 m' in el['mtSalida S1']['motivo'] and 'mtSalida S9' not in el
    assert 'mtNodoEnlace NE1' in el and '8.00 m' in el['mtNodoEnlace NE1']['motivo']
    assert 'btPuntoConexionSuministro PC2' in el and 'btPuntoConexionSuministro PC1' not in el
    assert v['por_regla'].get('vnr.guia.8.i06', 0) == 0
    assert any('sin punto UTM' in h for h in v['huecos'])         # las luminarias de la base no traen punto
    tramo = [{'CodTramoBT': 'B', 'SecVertice': i, 'UTMEste': X0 + 10 * i, 'UTMNorte': Y0} for i in range(2)]
    mt = [{'CodTramoMT': 'M', 'SecVertice': i, 'UTMEste': X0 + 10 * i, 'UTMNorte': Y0} for i in range(2)]
    puntos = ex.ExpedienteVnr(filas={
        'vertice_bt': tramo, 'vertice_mt': mt,
        'sed': [{'CodSed': 'E', 'UTMEste': X0, 'UTMNorte': Y0}],
        'salida_bt': [{'CodSalidaBT': 'SB1', 'CodSed': 'E', 'UTMEste': X0 + 5, 'UTMNorte': Y0},
                      {'CodSalidaBT': 'SB2', 'CodSed': 'E', 'UTMEste': X0 + 7, 'UTMNorte': Y0}],
        'luminaria': [{'CodLuminaria': 'L1', 'CodTramoBT': 'B', 'UTMEste': X0 + 5, 'UTMNorte': Y0 + 1.5},
                      {'CodLuminaria': 'L2', 'CodTramoBT': 'B', 'UTMEste': X0 + 5, 'UTMNorte': Y0 + 2.5}],
        'equipo_mt': [{'CodEqp': 'Q1', 'CodTramoMT': 'M', 'UTMEste': X0 + 10, 'UTMNorte': Y0 + 0.05},
                      {'CodEqp': 'Q2', 'CodTramoMT': 'M', 'UTMEste': X0 + 10, 'UTMNorte': Y0 + 0.5}]}, tablas={})
    malos = {d['elemento'] for d in va.validar_expediente(puntos, GUIA, REG)['detalle']
             if d['regla'].startswith('vnr.guia.anexo1.2.')}
    assert malos == {'salida_bt SB2', 'luminaria L2', 'equipo_mt Q2'}


def test_108_rf99_doble_inclusion_y_estructuras_mt_sp_ap(expediente):
    """108:RF-99 — Anexo 1, num. 1.1 a 1.3: la estructura BT en el punto de una MT se reconoce solo en MT; un mismo
    suministro como convencional y no convencional es doble inclusión; el reparto MT, SP y AP."""
    _m()
    v = va.validar_expediente(expediente, GUIA, REG)
    assert v['estructuras'] == {'MT': 2, 'SP': 2, 'compartida_con_mt': 1}
    assert any(d['regla'] == 'vnr.guia.anexo1.1.3' and d['elemento'] == 'estructura P4' for d in v['detalle'])
    doble = ex.ExpedienteVnr(filas={'suministro': [{'CodSuministro': 'S1'}],
                                    'suministro_nc': [{'CodSumNoConvencional': 'S1'}],
                                    'vertice_mt': [{'CodTramoMT': 'A', 'SecVertice': 0, 'UTMEste': X0, 'UTMNorte': Y0},
                                                   {'CodTramoMT': 'A', 'SecVertice': 1, 'UTMEste': X0 + 9,
                                                    'UTMNorte': Y0},
                                                   {'CodTramoMT': 'B', 'SecVertice': 0, 'UTMEste': X0 + 9,
                                                    'UTMNorte': Y0},
                                                   {'CodTramoMT': 'B', 'SecVertice': 1, 'UTMEste': X0,
                                                    'UTMNorte': Y0}]}, tablas={})
    m = [d['elemento'] for d in va.validar_expediente(doble, GUIA, REG)['detalle']
         if d['regla'] == 'vnr.guia.anexo1.1.1']
    assert m == ['suministro S1', 'vertice_mt B']
    ap = ex.ExpedienteVnr(filas={'tramo_bt': [{'CodTramoBT': 'A', 'CodNormaFase': '', 'CodNormaAP': 'AP1'},
                                              {'CodTramoBT': 'S', 'CodNormaFase': 'SP1', 'CodNormaAP': 'AP1'}],
                                 'estructura': [{'CodEstructura': 'PA', 'CodTramoMT': '', 'CodTramoBT': 'A'},
                                                {'CodEstructura': 'PS', 'CodTramoMT': '', 'CodTramoBT': 'S'}]},
                          tablas={})
    # num. 1.5, casos 1 y 2: la red SP con AP sobre la misma estructura la cuenta en SP; la red AP sola, en AP
    assert va.validar_expediente(ap, GUIA, REG)['estructuras'] == {'AP': 1, 'SP': 1}


def test_108_rf100_altas_bajas_reemplazos_transferencias_y_transiciones():
    """108:RF-100 — Anexo 1, num. 3.4 a 3.8 con los casos del 3.7: una SED retirada en el año es baja; una nueva es
    alta; el cambio de un equipo por otro del mismo código en el mismo tramo no es ni alta ni baja; un ramal que pasa a
    otro alimentador no es alta; N que sigue en N y X que sigue en la base son transiciones inválidas."""
    _m()
    actual = {'sed': [
        {'CodSed': 'SE001', 'CodSalidaMT': 'PTE01', 'CodNorma': 'SM00501', 'EstadoVnr': 'E',
         'FecPuestaServicio': '1996-04-10', 'FecRetiro': ''},
        {'CodSed': 'SE002', 'CodSalidaMT': 'PTE01', 'CodNorma': 'SB01502', 'EstadoVnr': 'X',
         'FecPuestaServicio': '1996-04-10', 'FecRetiro': '2026-01-06'},
        {'CodSed': 'SE005', 'CodSalidaMT': 'PTE02', 'CodNorma': 'SM01001', 'EstadoVnr': 'N',
         'FecPuestaServicio': '2026-05-01', 'FecRetiro': ''},
        {'CodSed': 'SE003', 'CodSalidaMT': 'PTE02', 'CodNorma': 'SM01001', 'EstadoVnr': 'E',
         'FecPuestaServicio': '1996-04-10', 'FecRetiro': ''}],
        'equipo_mt': [
        {'CodEqp': 'Q1', 'CodTramoMT': 'T1', 'CodNorma': 'IN1', 'EstadoVnr': 'X', 'FecPuestaServicio': '2000-01-01',
         'FecRetiro': '2026-03-01'},
        {'CodEqp': 'Q7', 'CodTramoMT': 'T1', 'CodNorma': 'IN1', 'EstadoVnr': 'N', 'FecPuestaServicio': '2026-03-01',
         'FecRetiro': ''}]}
    anterior = {'sed': [
        {'CodSed': 'SE001', 'CodSalidaMT': 'PTE01', 'EstadoVnr': 'N'},
        {'CodSed': 'SE003', 'CodSalidaMT': 'PTE01', 'EstadoVnr': 'E'},
        {'CodSed': 'SE004', 'CodSalidaMT': 'PTE01', 'EstadoVnr': 'X'}]}
    actual['sed'].append({'CodSed': 'SE004', 'CodSalidaMT': 'PTE01', 'CodNorma': 'SM00501', 'EstadoVnr': 'X',
                          'FecPuestaServicio': '1996-04-10', 'FecRetiro': '2020-01-01'})
    r = ab.altas_bajas_del_expediente(actual, 2026, anterior=anterior, registro=REG)
    assert r['altas']['sed'] == ['SE005'] and r['bajas']['sed'] == ['SE002']
    assert r['altas']['equipo_mt'] == [] and r['bajas']['equipo_mt'] == []
    assert r['reemplazos'] == [{'concepto': 'equipo_mt', 'baja': 'Q1', 'alta': 'Q7', 'codigo': 'IN1'}]
    assert [(t['elemento'], t['de'], t['a']) for t in r['transferencias']] == [
        ('SE003', {'CodSalidaMT': 'PTE01'}, {'CodSalidaMT': 'PTE02'})]
    assert [t['elemento'] for t in r['transiciones']] == ['SE004']   # SE001 pasó de N a E: correcto
    assert any(t['elemento'] == 'SE004' and 'sigue en la base' in t['motivo'] for t in r['transiciones'])
    r2 = ab.altas_bajas_del_expediente({'sed': [{'CodSed': 'A', 'EstadoVnr': 'N'}]}, 2026,
                                       anterior={'sed': [{'CodSed': 'A', 'EstadoVnr': 'N'}]})
    assert r2['transiciones'][0]['motivo'].startswith('sigue en N')
    assert 'Anexo' in r['citas']['reemplazo']


def test_108_rf100_el_inventario_trae_las_altas_y_bajas_del_anio_de_corte(expediente):
    """108:RF-100, RF-108 — con el año de fijación de la empresa (2027), las altas y bajas son las del 2026; sin
    fechas en la base, se dice que salen solo del estado."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    a = inv.anexos['altas_bajas']
    assert a['anio'] == 2026 and any('sin fechas' in h for h in a['huecos'])


def test_108_rf101_vnr_del_metrado_existente(expediente):
    """108:RF-101 — el metrado existente con su propio código y el mismo SICODI: el tramo T1 de 0,5 km se valoriza
    como está (sin adaptar), las estructuras se miden sin costo propio y un código desconocido es hueco."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    r = ve.vnr_existente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                         registro=REG, anexo2=A2, elementos=[e for e in inv.elementos if e.sistema == 'SE01'])
    t1 = next(ln for ln in r.lineas if ln.item.codigo == 'AA05003')
    assert t1.item.cantidad == 0.5 and t1.subtotal == 500.0
    px = next(ln for ln in r.lineas if ln.item.codigo == 'PX0801')
    assert px.subtotal is None and 'unidad de costo' in px.motivo
    assert any(h.item.codigo.endswith('ZZ9999') for h in r.huecos)
    f = ve.formato_resumen(r, A2, A5, codigo='A1', clave='existente', tipo_metrado='existente')
    assert ('Tipo de metrado', 'existente') in f.cabecera


def test_108_rf102_cabecera_del_anexo5_en_el_libro_y_por_sistema(expediente, tmp_path):
    """108:RF-102 — la cabecera del Anexo 5 (código y nombre de la empresa, máximas demandas, tipo de metrado) sale de
    la tabla de la empresa, en el libro y en cada C1 con su sistema."""
    _m()
    from openpyxl import load_workbook

    from convertersmartgrid.adaptadores.vad.vnr_formatos import escribir_formatos
    inv = ve.inventario(expediente, A2, registro=REG)
    cab = ve.cabecera_del_inventario(inv)
    assert cab == {'codigo_empresa': 'EMP1', 'nombre_empresa': 'Empresa de prueba', 'md_kw': 1500.0,
                   'md_ap_kw': 120.0}
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                                registro=REG, anexo2=A2, anexo6=base.A6, sistemas=['SE01'])
    f = ve.formato_resumen(est.resultado, A2, A5, codigo='A1', cabecera=cab)
    ruta = escribir_formatos([f], tmp_path / 'vnr.xlsx')
    h = load_workbook(ruta)['A1']
    valores = {h.cell(i, 1).value: h.cell(i, 2).value for i in range(1, 10)}
    assert valores['Código de la empresa'] == 'EMP1' and valores['Máxima demanda total (kW)'] == '1500.00'
    assert valores['Tipo de metrado'] == 'adaptado'
    assert h.cell(9, 1).value == 'Grupo' and h.cell(9, 1).font.bold
    existente = ve.vnr_existente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                                 registro=REG, anexo2=A2)
    fx = ve.formato_resumen(existente, A2, A5, codigo='A1', tipo_metrado='existente')
    conexiones = {(x.grupo, x.item): x.cantidad for x in fx.filas if x.grupo == 'C'}
    assert conexiones == {('C', 'A1'): 2.0, ('C', 'A2'): 1.0}                     # 16.4: las conexiones con su fila
    assert not {'BT00031', 'BT00700'} & set(fx.sin_fila)
    from types import SimpleNamespace as N
    s = N(sistema='SE01', nombre='Sistema uno', sector_tipico='2', sector_sicodi='2', sector_guia='urbano',
          estudio=est)
    por = N(resultado=est.resultado, sistemas=[s], por_sector=lambda: {'2': [s]})
    fs = {x.hoja: x for x in ve.formatos_por_sistema(por, A2, A5, inv=inv)}
    assert ('Sector típico', '2') in fs['B1 2'].cabecera
    assert ('Código del sistema eléctrico', 'SE01') in fs['C1 SE01'].cabecera
    assert ('Código de la empresa', 'EMP1') in fs['C1 SE01'].cabecera


def test_108_rf103_ine_reportadas_por_unidad_de_gestion(expediente):
    """108:RF-103 — Anexo 4, Tablas N° 30 y 32: por unidad de gestión y subcomponente, la cantidad, el valor y el costo
    medio; lo de terceros no entra; sin costo unitario, el costo medio queda vacío."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    rep = vi.reportadas(inv.anexos['ine'])
    assert rep['U1']['B3']['cantidad'] == 400.0 and rep['U1']['B3']['costo_medio'] == 400.0
    assert rep['U1']['B3']['elementos'] == ['PR1', 'PR3']
    assert rep['U1']['H1']['costo_medio'] is None


def test_108_rf104_ine_dimensionadas_con_las_tablas_y_topadas_en_lo_reportado(expediente):
    """108:RF-104 — arts. 46 a 49 con los clientes (2 suministros de la SED de U1, 1 no convencional sin SED) y los 33
    trabajadores de U1 (sede): el C1 son 3 automóviles (GE y SU) y 1 camioneta de gerencia de línea; el C3 (montacargas)
    es cero con menos de 100 000 clientes; el G1 se topa en lo reportado (45.1); el H1 va por lo reportado."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    u = vi.ine_de_la_empresa(inv.anexos, inv.elementos, GUIA)['U1']
    assert (u.tipo, u.clientes) == ('SC', 2) and u.trabajadores == {'GE': 1.0, 'SU': 2.0, 'PR': 10.0, 'TE': 20.0}
    d = u.dimensionado
    assert d['C1'] == 4.0 and d['C3'] == 0.0 and d['C2'] == 1.0
    assert d['B2'] == 15.0 * 5 and d['A2'] == 15.0 * 5 + 150.0       # 3 autos + 2 camionetas; sin almacén de equipos
    # Tabla N° 36: laptop y monitor (GE, SU), PC y monitor (PR, TE); impresoras de GE y SU, más 1 cada 15 trabajadores
    assert d['G1'] == 1 * 2 + 2 * 2 + 10 * 2 + 20 * 2 and d['G2'] == 3 + 3
    assert d['F1'] == 1 * 4 + 2 * 4 + 10 + 20
    assert d['B4'] == 60.0 and abs(d['A4'] - 78.0) < 1e-9             # un centro Tipo 3
    assert u.adaptado['G1'] == min(d['G1'], 100.0) and u.adaptado['C3'] == 0.0
    assert u.adaptado['H1'] == 2.0
    assert u.adaptado['B3'] == min(d['B3'], 400.0)
    assert any('TcT' in n for n in u.notas)


def test_108_rf105_d1_por_unidad_de_gestion_y_vnr_de_las_ine(expediente):
    """108:RF-105 — un D1 por unidad de gestión con sus rubros A a H; el rubro con un subcomponente sin costo es
    hueco; las INE adaptadas entran al VNR como partidas y el A1 lleva su grupo 4."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    ine = ve.ine_del_inventario(inv, A5)
    d1 = ine['formatos'][0]
    assert (d1.codigo, d1.hoja) == ('D1', 'D1 U1')
    filas = {f.item: f for f in d1.filas}
    assert filas['H'].huecos and filas['H'].subtotal_miles is None
    assert filas['G'].cantidad == ine['unidades']['U1']['adaptado']['G1'] and filas['G'].costo_unitario == 800.0
    assert any('H1' in h for h in ine['huecos'])
    assert ine['vnr'] == sum(q * c for _, q, c in ine['partidas']) > 0
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                                registro=REG, anexo2=A2, anexo6=base.A6, sistemas=['SE01'])
    a1 = ve.formato_resumen(est.resultado, A2, A5, codigo='A1', ine=ine['formatos'])
    g4 = {f.item: f for f in a1.filas if f.grupo == '4'}
    assert g4['G'].cantidad == filas['G'].cantidad and g4['H'].huecos


def test_108_rf106_tablas_53_y_54_reparten_lo_adaptado(expediente):
    """108:RF-106 — Anexo 4, Tablas N° 53 y 54: lo adaptado de B3 se reparte entre PR1 y PR3 en el orden de su id y
    hasta lo de cada uno; lo de terceros no aparece."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    unidades = vi.ine_de_la_empresa(inv.anexos, inv.elementos, GUIA)
    t = vi.tablas_53_54(unidades, inv.anexos['ine'])
    b3 = [r for r in t['tabla_53'] if r['subcomponente'] == 'B3']
    adapt = unidades['U1'].adaptado['B3']
    assert [r['codigo'] for r in b3] == ['PR1', 'PR3']
    assert b3[0]['cantidad_adaptada'] == round(min(300.0, adapt), 2)
    assert abs(sum(r['cantidad_adaptada'] for r in b3) - adapt) < 0.01
    assert {r['codigo'] for r in t['tabla_54']} == {'EQ1', 'EQ2', 'EQ3'}


def test_108_rf107_subestaciones_b1_y_b2_en_el_a1_sin_costo(expediente):
    """108:RF-107 — la SED con código del 2 B1 del Anexo 2 es una subestación elevadora: va a la fila B1 del Formato
    N° 1 con su metrado y sin costo propio (unidad de costo «-» del Anexo 3), y no se adapta como SED de
    distribución."""
    _m()
    inv = ve.inventario(expediente, A2, registro=REG)
    e9 = next(e for e in inv.elementos if e.fila == 'E9')
    assert e9.elemento == 'subestacion' and e9.datos['fila_a1'] == '2 B1'
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=base._Tabla(),
                                registro=REG, anexo2=A2, anexo6=base.A6, sistemas=['SE01'])
    assert 'E9' not in [s['sed'] for s in est.seds]
    a1 = ve.formato_resumen(est.resultado, A2, A5, codigo='A1')
    b1 = next(f for f in a1.filas if (f.grupo, f.item) == ('2', 'B1'))
    assert b1.cantidad == 1.0 and b1.subtotal_miles is None and not b1.huecos
    assert est.resultado.completo or not any(h.item.codigo == e9.codigo for h in est.resultado.huecos)


def test_108_rf108_calendario_del_anio_de_fijacion():
    """108:RF-108 — art. 19.1: para la fijación 2027, la información al 31-12-2026 y el plazo hasta el último día
    hábil de febrero de 2027 (viernes 26); el año que declara la empresa se compara con el del estudio."""
    _m()
    from convertersmartgrid.aplicacion.vad import vnr_procedimiento as proc
    c = proc.calendario_de_fijacion(2027, GUIA, anio_declarado='2027')
    assert (c['corte'], c['limite']) == ('2026-12-31', '2027-02-26') and not c['incidencias']
    assert '19.1' in c['cita']
    assert proc.calendario_de_fijacion(2027, GUIA, anio_declarado='2023')['incidencias']
    assert proc.calendario_de_fijacion(2027, GUIA)['huecos']


@pytest.mark.skipif(not os.environ.get('CSG_VNR_BAK'), reason='sin CSG_VNR_BAK (expediente VNR-GIS real)')
def test_108_rf96_rf97_expediente_real_organizacion_catastro_y_validacion(tmp_path):
    """108:RF-96, RF-97 — en el expediente real, los conceptos nuevos se leen de sus tablas y la validación corre
    sobre ellos; lo que la base no trae queda como hueco, no como cero."""
    _m()
    conceptos = ['empresa', 'sistema', 'unidad_gestion', 'via', 'tramo_via', 'vertice_parque', 'parque',
                 'vertice_zona_concesion', 'zona_concesion', 'punto_conexion']
    exp = ex.cargar_expediente(os.environ['CSG_VNR_BAK'], carpeta_abierta=os.environ.get('CSG_VNR_ABIERTA') or tmp_path,
                               conceptos=conceptos)
    assert exp.filas.get('sistema') and exp.filas.get('punto_conexion')
    v = va.validar_expediente(exp, GUIA, REG)
    assert isinstance(v['incidencias'], int) and v['por_regla'] is not None
    assert all(d['cita'] for d in v['detalle'])

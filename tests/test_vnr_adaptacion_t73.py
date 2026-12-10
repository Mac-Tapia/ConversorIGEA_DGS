"""108:RF-110 a RF-121: los criterios de la Guía del VNR (RCD 232-2017-OS/CD) que el estudio tenía escritos pero no
aplicaba en su flujo: el alumbrado y la máxima demanda de cada SED en la zonificación, el uso industrial, el mapa de
densidad, el tipo y las fases de la SED existente, el tipo adaptado de la SED en la red BT, la tensión de 220 V, las
estructuras, el alumbrado con su tabla de potencias, sus pastorales, su control y sus postes, los equipos por su
función, las zonas históricas y las calles angostas, y las tablas del Anexo 4, num. 4.

Inventarios sintéticos con los códigos del Anexo 2 y una tabla de costos sintética; el expediente real, solo con
``CSG_VNR_BAK`` y ``CSG_VNR_PARAM_BAK`` (se omite sin ellas)."""
import inspect
import json
import os
from dataclasses import dataclass, fields
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.vad import vnr_expediente as ve
from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_anexo2, cargar_anexo6
from convertersmartgrid.dominio.registro_normativo import cargar_registro

try:  # antes de la 108:RF-110 el módulo no existe: las pruebas fallan por aserción, no por importación
    from convertersmartgrid.aplicacion.vad import vnr_adaptacion as va
except ImportError:  # pragma: no cover - solo antes del cambio
    va = None

RAIZ = Path(__file__).resolve().parents[1]
REG = cargar_registro(RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json')
A2 = cargar_anexo2(RAIZ / 'config' / 'vnr' / 'anexo2_codigos.json')
A6 = cargar_anexo6(RAIZ / 'config' / 'vnr' / 'anexo6_equivalencias.json')
CORTE = '2025-12-31'
X0, Y0 = 300_100.0, 8_600_100.0


def _va():
    assert va is not None, 'falta el módulo de los criterios de adaptación del flujo (108:RF-110 a RF-121)'
    return va


@dataclass(frozen=True)
class _Costo:
    componentes: dict


class _Tabla:
    filas = {('XX', 'D', 'C', '2'): _Costo({'total': 1000.0})}

    def __init__(self):
        self.pedidos = []

    def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
        self.pedidos.append((codigo, tension, estructura, sector, subfamilia))
        return _Costo({'total': 1000.0}), ''


_TABLAS = {'tramo_mt': 'mtTramo', 'tramo_bt': 'btTramo', 'sed': 'Sed', 'luminaria': 'btapLuminaria',
           'estructura': 'Estructura', 'equipo_mt': 'mtEquipo', 'control_ap': 'btapEquipoControl',
           'alumbrado_bt': 'btTramo', 'suministro': 'Suministro'}


def _el(elemento, codigo, tension, cantidad, fila, *, sub=None, x=None, y=None, geo=(), datos=None, sed='',
        sistema='SA'):
    unidad = 'km' if elemento.startswith(('tramo', 'alumbrado')) else 'unidad'
    return ve.ElementoVnr(sistema, elemento, codigo, tension, cantidad, unidad, _TABLAS[elemento], fila, 'E',
                          f'S{sistema}', sed, sub, '', x, y, tuple(geo), datos or {})


def _sed(fila, codigo, x, y, **datos):
    return _el('sed', codigo, 'D', 1, fila, x=x, y=y, sed=fila, datos={'tension_bt': 'X', **datos})


def _inv(elementos, **extra):
    campos = {f.name for f in fields(ve.InventarioExpediente)}
    assert set(extra) <= campos, f'el inventario no guarda {sorted(set(extra) - campos)} (108:RF-120)'
    return ve.InventarioExpediente('h' * 64, 'prueba', tuple(elementos),
                                   sistemas={'SA': {'nombre': 'Uno', 'sector': '2'}}, **extra)


def _estudio(inv, sector='urbano_media_baja', **kw):
    assert set(kw) <= set(inspect.signature(ve.vnr_del_expediente).parameters), \
        'el estudio no recibe el perfil VNR de la empresa (regiones y túneles; 108:RF-118, RF-119)'
    return ve.vnr_del_expediente(inv, sector=sector, sector_sicodi='2', tabla_costos=_Tabla(), registro=REG,
                                 anexo2=A2, anexo6=A6, fecha=CORTE, **kw)


def _items(est, palabra):
    return [ln.item for ln in est.resultado.lineas if palabra in ln.item.origen]


# ------------------------------------------------------------------------------------------------ 108:RF-110
def test_108_rf110_el_alumbrado_de_cada_luminaria_se_suma_a_su_sed_en_la_zonificacion():
    """108:RF-110 — art. 22.3: la demanda del AP se asigna a su SED (energía al factor de carga 0,5, coincidencia
    1,0). Con la demanda del servicio particular (``MaxDemSP``), la SED entra con ella más su alumbrado, que es la suma
    de las potencias de sus lámparas; sin luminarias, con el ``MaxDemAP`` del expediente. Una luminaria cuya potencia
    no se lee es un hueco nombrado."""
    m = _va()
    assert m.luminaria_de_descripcion('CORONA METALICA DE 06 REFLECTORES CON 2 LAMPARAS DE 400 W VAPOR DE SODIO'
                                      ).total_w == 4800.0
    assert m.luminaria_de_descripcion('LUMINARIA CON LAMPARA DE 70W VAPOR DE SODIO').total_w == 70.0
    assert m.demanda_ap_kw(700.0, REG, CORTE) == pytest.approx(0.7)
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=150.0, md_sp=100.0),
           _sed('E2', 'SM01502', X0 + 50, Y0, md_kw=30.0, md_sp=10.0, md_ap=2.0)]
    els += [_el('luminaria', 'LU07002', 'X', 1, f'L{i}', sed='E1') for i in range(10)]
    els.append(_el('luminaria', 'ZZ12345', 'X', 1, 'L99', sed='E1'))
    inv = _inv(els)
    assert hasattr(ve, 'demandas_de_las_sed'), 'el estudio no asigna la demanda del AP a su SED (108:RF-110)'
    demandas, huecos = ve.demandas_de_las_sed(inv, REG, A2, CORTE)
    assert demandas['E1']['alumbrado_kw'] == pytest.approx(0.7)
    assert demandas['E1']['md_kw'] == pytest.approx(100.0)
    assert demandas['E2']['alumbrado_kw'] == pytest.approx(2.0)
    assert any('L99' in h or 'ZZ12345' in h for h in huecos)
    z_mt, _ = ve.zonificacion_del_inventario(inv, REG, fecha=CORTE)
    assert sum(c.demanda_kw for c in z_mt.cuadriculas) == pytest.approx(100.7 + 12.0)


# ------------------------------------------------------------------------------------------------ 108:RF-111
def _expediente(filas):
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.expediente_vnr import ExpedienteVnr
    return ExpedienteVnr(filas=filas, tablas={k: k for k in filas})


def _dia(fecha, maximo):
    return [{'CodSed': 'E1', 'FechaLectura': fecha, 'HoraLectura': f'{h // 4:02d}:{15 * (h % 4):02d}',
             'MaxDemRegistrada': maximo if h == 80 else 10.0} for h in range(96)]


def test_108_rf111_la_md_de_la_sed_es_la_del_diagrama_del_anio_previo_a_la_fijacion():
    """108:RF-111 — arts. 22.4 y 25.2: la máxima demanda de la SED es la del año previo a la fijación del VNR
    (``empEmpresa.AnhoFijacion``) y se sustenta con su diagrama de carga de 24 horas a 15 minutos: la máxima de los
    días con sus 96 lecturas. Un día incompleto no sustenta; sin diagrama, la del expediente se usa y se nombra «sin
    sustento»."""
    m = _va()
    assert m.anio_de_la_md(2022, REG, CORTE)[0] == 2021
    lecturas = [(r['FechaLectura'], r['HoraLectura'], r['MaxDemRegistrada']) for r in _dia('2021-03-01', 80.0)]
    assert m.md_de_diagrama(lecturas, 2021) == (80.0, 1)
    filas = {
        'empresa': [{'CodEmpresa': 'EMP', 'AnhoFijacion': 2022}],
        'sistema': [{'CodSisElectrico': 'SA', 'Nombre': 'Uno', 'CodSectorTipico': '2'}],
        'salida_mt': [{'CodSalidaMT': 'S1', 'CodSisElectrico': 'SA', 'CodTenNomi': 'D', 'EtiquetaSalida': 'A1'}],
        'sed': [{'CodSed': s, 'CodSalidaMT': 'S1', 'CodTenNomi1': 'D', 'CodTenNomi2': 'X', 'PotInstalada': 160.0,
                 'CodNorma': 'SB16004', 'MaxDemTotal': 300.0, 'UTMEste': X0 + i * 300, 'UTMNorte': Y0,
                 'EstadoVnr': 'E'} for i, s in enumerate(('E1', 'E2'))],
        'diagrama_sed': [*_dia('2021-03-01', 80.0), *_dia('2021-03-02', 500.0)[:10], *_dia('2022-01-05', 900.0)],
    }
    inv = ve.inventario(_expediente(filas))
    assert getattr(inv, 'anio_fijacion', None) == 2022, 'el inventario no lee el año de la fijación (108:RF-111)'
    assert inv.md_diagrama['E1']['md_kw'] == 80.0 and inv.md_diagrama['E1']['anio'] == 2021
    assert 'E2' not in inv.md_diagrama
    est = _estudio(inv)
    seds = {s['sed']: s for s in est.seds}
    assert seds['E1']['md_kw'] == 80.0 and 'diagrama' in seds['E1']['md_origen']
    assert seds['E2']['md_kw'] == 300.0 and 'sin sustento' in seds['E2']['md_origen']
    assert any('E2' in h and 'diagrama' in h for h in est.huecos)


# ------------------------------------------------------------------------------------------------ 108:RF-112
def test_108_rf112_las_sed_de_uso_industrial_no_entran_en_el_mapa_de_bt():
    """108:RF-112 — art. 22.8: el mapa de BT considera las SED cuyo uso no es industrial (``CodTipoUsoSED`` IN, Tabla N°
    27 del Anexo 3); el de MT, todas."""
    inv = _inv([_sed('I1', 'SM01502', X0, Y0, md_kw=5000.0, uso='IN'),
                _sed('R1', 'SM01502', X0 + 600, Y0, md_kw=50.0, uso='CO')])
    z_mt, z_bt = ve.zonificacion_del_inventario(inv, REG, fecha=CORTE)
    assert any('I1' in c.seds for c in z_mt.cuadriculas)
    assert not any('I1' in c.seds for c in z_bt.cuadriculas)
    assert any('R1' in c.seds for c in z_bt.cuadriculas)


# ------------------------------------------------------------------------------------------------ 108:RF-113
def test_108_rf113_el_mapa_de_densidad_se_entrega_con_cada_cuadricula(tmp_path):
    """108:RF-113 — art. 22.7: los mapas de MT y de BT se entregan con cada cuadrícula (origen, lado, zona, densidad,
    demanda y SED) en GeoJSON, y la web los ofrece con la lista de sistemas del estudio."""
    m = _va()
    inv = _inv([_sed('E1', 'SM01502', X0, Y0, md_kw=5000.0), _sed('E2', 'SM01502', X0 + 2000, Y0, md_kw=10.0)])
    z_mt, z_bt = ve.zonificacion_del_inventario(inv, REG, fecha=CORTE)
    geo = m.mapa_geojson(z_mt, z_bt, crs='EPSG:32718')
    assert geo['type'] == 'FeatureCollection'
    assert len(geo['features']) == len(z_mt.cuadriculas) + len(z_bt.cuadriculas)
    p = geo['features'][0]['properties']
    assert {'mapa', 'origen_x', 'origen_y', 'lado_m', 'zona', 'densidad_mw_km2', 'demanda_kw', 'seds'} <= set(p)
    assert any(f['properties']['zona'] == 'Muy Alta' and f['properties']['lado_m'] == 1000.0 for f in geo['features'])
    from convertersmartgrid.presentacion.web import vnr_api
    assert {'mapa', 'anexo4'} <= set(vnr_api.VnrEstudioRespuesta.model_fields)
    assert hasattr(vnr_api, 'escribir_adaptacion'), 'la web no deja el mapa ni las tablas adaptadas (108:RF-113)'
    rutas = vnr_api.escribir_adaptacion(tmp_path, geo, {'tabla_44': []})
    assert rutas == {'mapa': 'vnr/mapa_densidad.geojson', 'anexo4': 'vnr/anexo4_adaptadas.json'}
    assert json.loads((tmp_path / 'mapa_densidad.geojson').read_text(encoding='utf-8'))['type'] == 'FeatureCollection'


# ------------------------------------------------------------------------------------------------ 108:RF-114
def test_108_rf114_el_tipo_y_las_fases_de_la_sed_salen_de_su_codigo():
    """108:RF-114 — arts. 25.4, 25.5, 30.4, 35.4 y 40.4: la tabla se aplica con el tipo existente y las fases de la SED,
    que dice la descripción de su código («1x» monofásica, «(3F)» trifásica). Antes se pasaba el tipo «Todas» y tres
    fases: una monoposte monofásica pequeña salía «Monoposte 3ø»."""
    m = _va()
    assert m.tipo_y_fases_de_sed('S.E. AEREA MONOPOSTE 1x1,5 kVA') == ('SAM Monoposte', 1)
    assert m.tipo_y_fases_de_sed('S.E. COMPACTA PEDESTAL 50 kVA (3F)') == ('Compacta Pedestal', 3)
    assert m.tipo_y_fases_de_sed('S.E. AEREA BIPOSTE 3x10 kVA') == ('SAB Biposte', 3)
    assert m.tipo_y_fases_de_sed('CELDA DE LLEGADA') is None
    est = _estudio(_inv([_sed('E1', 'SM00101', X0, Y0, md_kw=1.0)]))
    (s,) = est.seds
    assert s['tipo'] == 'Monoposte 1ø' and s['tipo_existente'] == 'SAM Monoposte' and s['fases'] == 1


# ------------------------------------------------------------------------------------------------ 108:RF-115
def test_108_rf115_la_bt_subterranea_sigue_a_su_sed_adaptada_y_va_a_220_v():
    """108:RF-115 — arts. 26.1.3 y 26.3: la red BT subterránea fuera de Muy Alta densidad de una SED que queda
    monoposte o biposte pasa a autoportante aérea (71 % y 29 % por SED); art. 26.4: la red BT adaptada va a 220 V."""
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0),
           _el('tramo_bt', 'NY07014', 'Y', 0.1, 'B1', sub=True, sed='E1', geo=((X0, Y0), (X0, Y0 - 100))),
           _el('tramo_bt', 'NY07014', 'Y', 0.05, 'B2', sub=True, sed='E1', geo=((X0, Y0 - 1), (X0 + 50, Y0 - 1)))]
    est = _estudio(_inv(els), sector='urbano_alta')
    assert [s['tipo'] for s in est.seds] == ['Monoposte 3ø']
    assert est.adaptados_bt and all(not a.subterranea for a in est.adaptados_bt)
    assert {a.subcomponente for a in est.adaptados_bt} == {'A.1.1', 'A.1.3'}
    bt = _items(est, 'BT adaptada')
    assert bt and {it.tension for it in bt} == {'X'}


# ------------------------------------------------------------------------------------------------ 108:RF-116
def test_108_rf116_las_estructuras_aereas_toman_el_material_de_su_sector():
    """108:RF-116 — arts. 23.1, 26.5, 28.9, 31.5, 33.6, 36.3 (concreto), 38.6 y 41.3 (madera): las estructuras de la
    red aérea adaptada llevan el material de la regla de su sector, y el estudio dice cuántas cambian."""
    m = _va()
    assert m.letra_de_postes(REG, 'urbano_alta', 'MT', A2, fecha=CORTE)[0] == 'C'
    assert m.letra_de_postes(REG, 'rural_ser', 'BT', A2, fecha=CORTE)[0] == 'A'
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0),
           _el('estructura', 'PX0801', 'D', 1, 'P1', datos={'nivel': 'MT', 'material': 'C'}),
           _el('estructura', 'PX0801', 'D', 1, 'P2', datos={'nivel': 'MT', 'material': 'A'})]
    est = _estudio(_inv(els), sector='rural_ser')
    (it,) = _items(est, '(estructura)')
    assert it.secundario == 'A' and it.cantidad == 2
    assert hasattr(est, 'criterios'), 'el estudio no dice qué criterios cambiaron el metrado (108:RF-116)'
    assert any('1 estructura' in c and 'madera' in c for c in est.criterios)


# ------------------------------------------------------------------------------------------------ 108:RF-117
def test_108_rf117_cada_luminaria_se_adapta_por_su_potencia_con_la_tabla_del_anexo_6():
    """108:RF-117 — arts. 27.1, 27.2, 27.4, 32, 37, 42 y Anexo 6, num. 3: la luminaria pasa a sodio o LED con la
    potencia del par «existente → adaptado» de la tabla de su sector y el código del Anexo 2 de la misma forma; los
    topes de 70 W y 50 W de sodio y 40 W de LED. Lo que la tabla no trae (halogenuro) se conserva y se nombra."""
    m = _va()
    assert m.potencia_adaptada('Mercurio', 125, 'urbano_alta', REG, A6, fecha=CORTE)[:2] == ('Sodio', 70.0)
    assert m.potencia_adaptada('Luz mixta', 120, 'urbano_media_baja', REG, A6, fecha=CORTE)[1] == 70.0
    assert m.potencia_adaptada('LED', 60, 'rural_ser', REG, A6, fecha=CORTE)[:2] == ('LED', 40.0)
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0),
           _el('luminaria', 'LU12501', 'X', 1, 'L1', sed='E1', datos={'pastoral': 'A'}),
           _el('luminaria', 'LU07007', 'X', 1, 'L2', sed='E1', datos={'pastoral': 'A'})]
    est = _estudio(_inv(els), sector='urbano_alta')
    codigos = {it.codigo for it in _items(est, '(luminaria)')}
    assert codigos == {'LU07002', 'LU07007'}
    assert any('L2' in h or ('LU07007' in h and 'Halogenuro' in h) for h in est.huecos)
    est = _estudio(_inv([els[0], _el('luminaria', 'LU40002', 'X', 1, 'L3', sed='E1', datos={'pastoral': 'H'})]),
                   sector='urbano_rural')
    assert {it.codigo for it in _items(est, '(luminaria)')} == {'LU07002'}


# ------------------------------------------------------------------------------------------------ 108:RF-118
def test_108_rf118_pastorales_control_y_postes_del_alumbrado():
    """108:RF-118 — arts. 27.3 y 32.3: pastoral metálico en los sectores urbanos de alta y de media y baja densidad
    (37.3 y 42.3: el reportado); 27.5 y 32.5: el control del AP se reparte por SED según su red de AP; 27.6 y 32.6:
    los postes exclusivos de la red subterránea de AP, su longitud entre 33,33 m, de concreto de 9 m; 26.6 y 27.7: lo
    que está en túneles y pasos a desnivel se mantiene."""
    m = _va()
    assert m.pastoral_adaptado('H', 'urbano_alta', REG, A2, fecha=CORTE)[0] == 'B'
    assert m.pastoral_adaptado('I', 'urbano_media_baja', REG, A2, fecha=CORTE)[0] == 'E'
    assert m.pastoral_adaptado('H', 'urbano_rural', REG, A2, fecha=CORTE)[0] == 'H'
    assert m.pastoral_adaptado('Q', 'urbano_alta', REG, A2, fecha=CORTE)[0] == 'Q'
    assert m.repartir_control(3, {'E1': 200.0, 'E2': 100.0}) == {'E1': 2, 'E2': 1}
    assert m.postes_de_ap(100.0, 33.33) == 3
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0), _sed('E2', 'SM01502', X0 + 30, Y0, md_kw=30.0),
           _el('luminaria', 'LU07002', 'X', 1, 'L1', sed='E1', datos={'pastoral': 'H'}),
           _el('luminaria', 'LU12501', 'X', 1, 'L9', sed='E1', datos={'pastoral': 'H'}),
           _el('alumbrado_bt', 'AP01013', 'X', 0.2, 'B1', sed='E1', sub=False),
           _el('alumbrado_bt', 'AP01013', 'X', 0.1, 'B2', sed='E2', sub=True),
           *[_el('control_ap', 'FC001', 'X', 1, f'C{i}', sed='E1') for i in range(3)],
           *[_el('estructura', 'PX0801', 'X', 1, f'P{i}', sed='E2',
                 datos={'nivel': 'BT', 'material': 'C', 'tramo_subterraneo': True}) for i in range(5)]]
    perfil = {'vnr': {'tuneles': {'luminarias': ['L9']}}}
    est = _estudio(_inv(els), sector='urbano_media_baja', perfil=perfil)
    lum = {it.codigo: it for it in _items(est, '(luminaria)')}
    assert lum['LU07002'].secundario == 'B'
    assert 'LU12501' in lum, 'la luminaria del túnel se mantiene (art. 27.7)'
    postes = {it.codigo: it.cantidad for it in _items(est, '(estructura)')}
    assert postes == {'PX0901': 3}
    filas = est.anexo4['tabla_49']
    assert sorted(f['sed'] for f in filas) == ['E1', 'E2', 'E2'] or sorted(f['sed'] for f in filas) == ['E1', 'E1',
                                                                                                         'E2']
    assert [f['sed'] for f in filas].count('E1') == 2


# ------------------------------------------------------------------------------------------------ 108:RF-119
def _tramo(fila, padre, largo, x, sub=False):
    return _el('tramo_mt', 'N205003' if sub else 'AA07003', 'D', largo / 1000.0, fila, sub=sub,
               geo=((x, Y0), (x + largo, Y0)), datos={'padre': padre})


def _equipo(fila, prefijo, codigo, *, tramo='', sed='', operacion='NC', mando='L', instalacion='E', sub=False):
    return _el('equipo_mt', codigo, 'D', 1, fila, sub=sub, sed=sed,
               datos={'prefijo': prefijo, 'tramo': tramo, 'operacion': operacion, 'mando': mando,
                      'instalacion': instalacion})


def test_108_rf119_los_equipos_se_reconocen_por_su_funcion_su_calidad_y_su_lugar():
    """108:RF-119 — arts. 24.2, 29.2, 34.2 y 39.2: cada equipo con su función en la red (troncal por el camino más largo,
    lateral, enlace normalmente abierto, cliente MT, transformación MT/BT) y su criterio de calidad (SAIFI, SAIDI); el
    que no se sabe dónde está no se reconoce. 24.4 y 29.4: el de la red subterránea, solo alojado en una SED o
    instalación interior. 29.5, 34.4 y 39.4: pararrayos solo en sierra y selva con nivel isoceráunico alto."""
    m = _va()
    arbol = {'T0': ('', 1000.0), 'T1': ('T0', 2000.0), 'T2': ('T0', 100.0), 'T3': ('T1', 500.0)}
    assert m.troncales(arbol) == {'T0', 'T1', 'T3'}
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0),
           _tramo('T0', '', 1000.0, X0), _tramo('T1', 'T0', 2000.0, X0 + 1000), _tramo('T2', 'T0', 100.0, X0 + 50),
           _tramo('T3', 'T1', 500.0, X0 + 3000),
           _equipo('Q1', 'SC', 'SC000002311', tramo='T1', mando='R'),
           _equipo('Q2', 'SF', 'SF000002311', tramo='T2'),
           _equipo('Q3', 'SC', 'SC000002311', tramo='T2', operacion='NA'),
           _equipo('Q4', 'SF', 'SF000002311', sed='E1'),
           _equipo('Q5', 'SE', 'SE000002311', tramo='T2', sub=True, instalacion='E'),
           _equipo('Q6', 'PA', 'PA000002313', tramo='T0'),
           _equipo('Q7', 'SF', 'SF000002311')]
    perfil = {'vnr': {'regiones': {'SA': {'region': 'CO'}}}}
    est = _estudio(_inv(els), sector='urbano_media_baja', perfil=perfil)
    eq = {e['equipo']: e for e in est.equipos if 'equipo' in e}
    assert eq['Q1']['funcion'] == 'troncal' and 'SAIFI' in eq['Q1']['calidad']
    assert eq['Q2']['funcion'] == 'lateral' and eq['Q3']['funcion'] == 'enlace'
    assert eq['Q4']['funcion'] == 'transformacion'
    assert not eq['Q5']['reconocido'] and not eq['Q6']['reconocido'] and not eq['Q7']['reconocido']
    assert all(eq[q]['reconocido'] for q in ('Q1', 'Q2', 'Q3', 'Q4'))
    assert sum(it.cantidad for it in _items(est, '(equipo_mt)')) == 4
    assert any('Q6' in h for h in est.huecos) and any('Q5' in h for h in est.huecos)
    sin_region = _estudio(_inv(els), sector='urbano_media_baja')
    assert next(e for e in sin_region.equipos if e.get('equipo') == 'Q6')['reconocido']
    assert any('vnr.regiones' in h for h in sin_region.huecos)


# ------------------------------------------------------------------------------------------------ 108:RF-120
def test_108_rf120_zonas_historicas_y_calles_angostas_salen_del_expediente():
    """108:RF-120 — arts. 43 y 44: un tramo o una SED dentro de una zona monumental del expediente
    (``catZonaMonumental`` y sus vértices) se adapta con el art. 43; uno sobre una vía de ancho declarado no mayor de 12
    m, con el art. 44 (una vía sin ancho no cuenta). Una SED subterránea instalada allí se queda subterránea."""
    m = _va()
    esp = m.Especiales([[(0, 0), (10, 0), (10, 10), (0, 10)]], [(8.0, [(100, 0), (100, 100)]),
                                                                  (0.0, [(200, 0), (200, 100)])], 12.0)
    assert esp(5, 5) == 'historica' and esp(104, 50) == 'calle_angosta' and esp(201, 50) == '' and esp(50, 50) == ''
    zona = [[X0 - 10, Y0 - 10], [X0 + 400, Y0 - 10], [X0 + 400, Y0 + 10], [X0 - 10, Y0 + 10]]
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0), _sed('E2', 'SP05004', X0 + 2000, Y0 + 500, md_kw=10.0),
           _el('tramo_mt', 'N205003', 'D', 0.3, 'T1', sub=True, geo=((X0, Y0), (X0 + 300, Y0)))]
    inv = _inv(els, zonas_monumentales=[{'codigo': 'Z1', 'nombre': 'centro', 'poligono': zona}],
               vias=[{'codigo': 'V1', 'ancho_m': 8.0, 'eje': [[X0 + 2002, Y0 + 400], [X0 + 2002, Y0 + 600]]}])
    est = _estudio(inv)
    assert 'art. 43' in est.adaptados_mt[0].regla
    seds = {s['sed']: s for s in est.seds}
    assert seds['E2']['tipo'] == 'Compacta Pedestal 3ø' and seds['E2']['especial'] == 'calle_angosta'


# ------------------------------------------------------------------------------------------------ 108:RF-121
def test_108_rf121_las_instalaciones_adaptadas_en_las_tablas_del_anexo_4():
    """108:RF-121 — Anexo 4, num. 4: el estudio deja las tablas N° 44 a 52 de las instalaciones adaptadas, con los
    códigos de la Tabla N° 30 del Anexo 3 para la zona de adaptación."""
    m = _va()
    assert m.codigo_de_zona('Alta 1', True, 'urbano_alta', A2) == '1C'
    assert m.codigo_de_zona('Muy Alta', False, 'urbano_alta', A2) == 'MA'
    assert m.codigo_de_zona('Baja', False, 'urbano_media_baja', A2) == 'ZN'
    els = [_sed('E1', 'SM01502', X0, Y0, md_kw=30.0), _tramo('T0', '', 1000.0, X0),
           _el('tramo_bt', 'AS07013', 'X', 0.05, 'B1', sub=False, sed='E1', geo=((X0, Y0), (X0, Y0 - 50))),
           _el('luminaria', 'LU07002', 'X', 1, 'L1', sed='E1', datos={'pastoral': 'H'}),
           _el('control_ap', 'FC001', 'X', 1, 'C1', sed='E1'),
           _equipo('Q1', 'SC', 'SC000002311', tramo='T0', mando='R', instalacion='E')]
    est = _estudio(_inv(els))
    assert hasattr(est, 'anexo4'), 'el estudio no deja las tablas del Anexo 4, num. 4 (108:RF-121)'
    t = est.anexo4
    assert set(t) == {f'tabla_{n}' for n in range(44, 53)}
    # T0 cruza dos zonas (Baja y Media): cada porción es una secuencia del mismo tramo.
    assert [(r['tramo'], r['secuencia']) for r in t['tabla_44']] == [('T0', 0), ('T0', 1)]
    t44 = t['tabla_44'][0]
    assert t44['red'] == 'A' and t44['zona'] == 'ZN'
    assert t44['tension'] == 'D' and t44['estructura'] == 'C'
    assert t['tabla_45'][0] == {'equipo': 'Q1', 'tension': 'D', 'instalacion': 'E', 'mando': 'R'}
    assert t['tabla_46'][0]['sed'] == 'E1' and t['tabla_46'][0]['zona'] == 'ZN'
    assert t['tabla_47'][0]['tramo'] == 'B1' and t['tabla_47'][0]['servicio'] == 'SP'
    assert t['tabla_48'][0] == {'luminaria': 'L1', 'red': 'A', 'pastoral': 'B'}
    assert t['tabla_49'][0]['codigo'] == 'FC001'


# ------------------------------------------------------------------------------------------------ 108:RF-146
def test_108_rf146_la_red_de_13_2_kv_en_urbano_alta_pasa_a_10_kv_deducida():
    """108:RF-146 — art. 23.1: en el urbano de alta densidad la red de MT es de 10 kV o 22,9 kV y el Anexo 6 solo trae
    la equivalencia de 2,3 y 5,8 kV a 10 kV. Una red de 13,2 kV pasa a la tensión admitida más próxima (10 kV) con la
    sección a potencia constante y la normalizada más próxima, el mismo método que reproduce las tablas 1 a 3 del
    Anexo 6, y se anota como deducida. Antes se quedaba en 13,2 kV con su letra «F»."""
    m = _va()
    assert hasattr(m, 'tension_adaptada') and hasattr(m, 'seccion_a_potencia_constante'), \
        'la tensión de MT no admitida por el sector no se adapta (108:RF-146)'
    kv, cita = m.tension_adaptada(13.2, 'urbano_alta', REG, fecha=CORTE)
    assert kv == 10.0 and 'art. 23' in cita and 'deducid' in cita
    assert m.tension_adaptada(10.0, 'urbano_alta', REG, fecha=CORTE) == (10.0, '')
    assert m.tension_adaptada(13.2, 'urbano_media_baja', REG, fecha=CORTE) == (13.2, '')
    assert m.seccion_a_potencia_constante(A6, 'AA Desnudo', 70.0, 13.2, 10.0) == 95.0
    filas = [(f['origen'], f['seccion_mm2'], kv0, v) for t in A6['tablas'] if t.get('tipo') == 'tension'
             for f in t['filas'] for kv0, v in zip((2.3, 5.8), f['valores'])]
    iguales = sum(m.seccion_a_potencia_constante(A6, o, s, kv0, 10.0) == v for o, s, kv0, v in filas)
    # 183 de 192: las que no, son las de 150 mm2 a 5,8 kV, que la tabla redondea hacia abajo (87 mm2 → 70 mm2).
    assert iguales >= 0.9 * len(filas), f'el método reproduce {iguales} de {len(filas)} filas del Anexo 6'
    els = [_el('tramo_mt', 'AA07003', 'F', 0.2, 'T1', geo=((X0, Y0), (X0 + 200, Y0)))]
    est = _estudio(_inv(els), sector='urbano_alta')
    (a,) = est.adaptados_mt
    assert 'deducid' in a.regla and '13,2 kV' in a.regla
    assert [f['tension'] for f in est.anexo4['tabla_44']] == ['D']
    assert any('13,2 kV' in c for c in est.criterios)


# ------------------------------------------------------------------------------------------------ 108:RF-147
def test_108_rf147_calle_angosta_solo_si_no_cumple_la_distancia_minima_del_cne():
    """108:RF-147 — art. 44.1: los criterios de las calles angostas se aplican «siempre y cuando no se pueda cumplir
    con las distancias mínimas de seguridad». La distancia es la horizontal a edificaciones de la Tabla 234-1 del
    CNE-Suministro 2011 (2,5 m en MT), registrada con su cita; el espacio que queda hasta la fachada es medio ancho de
    la vía menos la distancia del elemento a su eje. Antes toda instalación en una vía de 12 m o menos se adaptaba
    con el art. 44."""
    m = _va()
    assert hasattr(m, 'distancia_minima_de_seguridad'), 'el art. 44.1 no comprueba la distancia del CNE (108:RF-147)'
    reg = cargar_registro(RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json',
                          RAIZ / 'config' / 'normativa' / 'cne_suministro_2011.json')
    d, cita = m.distancia_minima_de_seguridad(reg, CORTE)
    assert d == 2.5 and 'RM 214-2011-MEM/DM' in cita and '234-1' in cita
    cne = reg.norma('RM 214-2011-MEM/DM')
    assert cne.obligatoria_en(CORTE) and cne.sha256 and not cne.solo_referencia
    esp = m.Especiales([], [(8.0, [(0, 0), (0, 100)]), (12.0, [(100, 0), (100, 100)])], 12.0, distancia_minima_m=2.5)
    assert esp(2.0, 50) == 'calle_angosta'      # 4 - 2 = 2 m hasta la fachada
    assert esp(1.0, 50) == ''                   # 4 - 1 = 3 m: cumple
    assert esp(100.5, 50) == ''                 # 6 - 0,5 = 5,5 m: cumple
    assert esp(104.0, 50) == 'calle_angosta'    # 6 - 4 = 2 m
    assert esp.cumplen == 2
    els = [_sed('E1', 'SM01502', X0 + 3, Y0 + 500, md_kw=10.0), _sed('E2', 'SM01502', X0 + 2000, Y0 + 500, md_kw=10.0)]
    vias = [{'codigo': 'V1', 'ancho_m': 8.0, 'eje': [[X0, Y0], [X0, Y0 + 1000]]},
            {'codigo': 'V2', 'ancho_m': 8.0, 'eje': [[X0 + 2000, Y0], [X0 + 2000, Y0 + 1000]]}]
    inv = _inv(els, vias=vias)
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=_Tabla(),
                                registro=reg, anexo2=A2, anexo6=A6, fecha=CORTE)
    seds = {s['sed']: s for s in est.seds}
    assert seds['E1']['especial'] == 'calle_angosta' and seds['E2']['especial'] == ''
    assert any('234-1' in c and 'cumplen' in c for c in est.criterios)
    sin_cne = _estudio(inv)
    assert any('CNE' in h for h in sin_cne.huecos)
    from convertersmartgrid.presentacion.web import vnr_api
    assert m.distancia_minima_de_seguridad(vnr_api._registro(), CORTE)[0] == 2.5, 'la web no carga el CNE (108:RF-147)'


# ------------------------------------------------------------------------------------------------ real
@pytest.mark.skipif(not (os.environ.get('CSG_VNR_BAK') and os.environ.get('CSG_VNR_PARAM_BAK')),
                    reason='sin CSG_VNR_BAK y CSG_VNR_PARAM_BAK (expediente VNR-GIS real)')
def test_108_rf110_rf111_rf114_rf119_expediente_real_lee_lo_que_la_guia_pide():
    """108:RF-110, RF-111, RF-112, RF-114, RF-117, RF-119, RF-120 — el expediente real, por la instancia de SQL Server
    y sin copia: el año de fijación, el uso y la demanda del SP y del AP de las SED, el pastoral de las luminarias, el
    padre de los tramos MT y la operación de los equipos; el tipo y las fases de casi todas las SED y la potencia de
    casi todas las luminarias se leen de la descripción de su código."""
    from convertersmartgrid.adaptadores.entrada.vnr.connectors import expediente_vnr as ex
    m = _va()
    exp = ex.cargar_expediente(os.environ['CSG_VNR_BAK'], param_bak=os.environ['CSG_VNR_PARAM_BAK'],
                               exportar=False, vias=('instancia',))
    inv = ve.inventario(exp)
    assert isinstance(inv.anio_fijacion, int)
    seds = [e for e in inv.elementos if e.elemento == 'sed']
    lums = [e for e in inv.elementos if e.elemento == 'luminaria']
    assert any(e.datos.get('uso') for e in seds) and any(e.datos.get('md_sp') is not None for e in seds)
    assert any(e.datos.get('pastoral') for e in lums)
    assert any(e.datos.get('padre') for e in inv.elementos if e.elemento == 'tramo_mt')
    assert any(e.datos.get('operacion') for e in inv.elementos if e.elemento == 'equipo_mt')

    def desc(codigo):
        return next((c['descripcion'] for c in inv.codigos.get(codigo, [])), '') or next(
            (c['descripcion'] for c in A2['codigos'] if c['codigo'] == codigo), '')
    leidas = sum(1 for e in seds if m.tipo_y_fases_de_sed(desc(e.codigo)))
    assert leidas >= 0.9 * len(seds)
    leidas = sum(1 for e in lums if m.luminaria_de_descripcion(desc(e.codigo)))
    assert leidas >= 0.9 * len(lums)
    demandas, _ = ve.demandas_de_las_sed(inv, REG, A2, CORTE)
    assert len(demandas) == len([e for e in seds if e.x is not None]) + len(inv.seds_terceros)

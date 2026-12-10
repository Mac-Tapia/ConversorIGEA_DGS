"""108:RF-71 a RF-77: el estudio VNR con el expediente VNR-GIS completo (la base de la red y la de parámetros), con
una base inventada mínima en SQLite que tiene las mismas tablas y campos que el expediente oficial. Lo real, solo con
``CSG_VNR_BAK`` y ``CSG_VNR_PARAM_BAK`` (se omite sin ellas)."""
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_anexo2, cargar_anexo6
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
REG = cargar_registro(RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json')
A2 = cargar_anexo2(RAIZ / 'config' / 'vnr' / 'anexo2_codigos.json')
A6 = cargar_anexo6(RAIZ / 'config' / 'vnr' / 'anexo6_equivalencias.json')

try:  # en ee217769 no existen: la prueba falla por aserción, no por importación
    from convertersmartgrid.adaptadores.entrada.vnr.connectors import expediente_vnr as ex
    from convertersmartgrid.adaptadores.vad import vnr_expediente as ve
except ImportError:  # pragma: no cover - solo en la base
    ex = ve = None


def _m():
    assert ex is not None and ve is not None, 'falta el lector del expediente VNR-GIS completo (108:RF-71)'
    return ex, ve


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


X0, Y0 = 300_000.0, 8_600_000.0

RED = {
    'empSistemaElectrico': (['CodSisElectrico', 'Nombre', 'CodSectorTipico', 'CodTipoSistema'],
                            [('SE01', 'Sistema uno', '2', 'U')]),
    'mtSalida': (['CodSalidaMT', 'CodSet', 'CodSisElectrico', 'CodTenNomi', 'EtiquetaSalida'],
                 [('S1', 'SET1', 'SE01', 'D', 'A01'), ('S9', 'SET9', 'SE99', 'D', 'A09')]),
    'mtTramo': (['CodTramoMT', 'CodSalidaMT', 'CodTenNomi', 'CodTipoCircuito', 'CodTipoRed', 'CodNorma',
                 'CodNormaNeutro', 'CodSoporte', 'EstadoVnr', 'Longitud', 'CodTramoMTPadre'],
                [('T1', 'S1', 'D', '1', 'A', 'AA05003', None, 'C', 'E', 500.0, None),
                 ('T2', 'S1', 'D', '1', 'S', 'N203506', None, 'X', 'E', 200.0, 'T1'),
                 ('T3', 'S1', 'D', '1', 'A', 'AA05003', None, 'C', 'P', 900.0, 'T1'),
                 ('T4', 'S8', 'D', '1', 'A', 'AA05003', None, 'C', 'E', 100.0, None)]),
    'verTramoMT': (['CodTramoMT', 'SecVertice', 'UTMEste', 'UTMNorte'],
                   [('T1', 1, X0, Y0), ('T1', 2, X0 + 500, Y0), ('T2', 1, X0 + 500, Y0), ('T2', 2, X0 + 700, Y0)]),
    'Sed': (['CodSed', 'CodUnidadGestion', 'CodSalidaMT', 'CodTenNomi1', 'CodTenNomi2', 'MaxDemTotal', 'PotInstalada',
             'EtiquetaCampo', 'CodNorma', 'EstadoVnr', 'UTMEste', 'UTMNorte'],
            [('E1', 'U1', 'S1', 'D', 'Y', 120.0, 160.0, 'SED-1', 'SM01502', 'E', X0 + 500, Y0)]),
    'btSalida': (['CodSalidaBT', 'CodSed', 'CodCG', 'CodTenNomi3', 'EtiquetaSalida'],
                 [('B1', 'E1', None, 'Y', 'S1')]),
    'btTramo': (['CodTramoBT', 'CodSalidaBT', 'CodTipoRed', 'CodNormaFase', 'CodNormaAP', 'CodNormaNeutro',
                 'CodSoporte', 'Longitud', 'EstadoVnr', 'CodTramoBTPadre'],
                [('BT1', 'B1', 'A', 'AS070116', 'AS070116', None, 'C', 40.0, 'E', None)]),
    'verTramoBT': (['CodTramoBT', 'SecVertice', 'UTMEste', 'UTMNorte'],
                   [('BT1', 1, X0 + 500, Y0), ('BT1', 2, X0 + 540, Y0)]),
    'Estructura': (['CodEstructura', 'CodTramoMT', 'CodTramoBT', 'EtiquetaCampo', 'CodNorma', 'CodMaterial',
                    'EstadoVnr', 'UTMEste', 'UTMNorte'],
                   [('P1', 'T1', None, 'P1', 'PX0801', 'C', 'E', X0, Y0),
                    ('P2', None, 'BT1', 'P2', 'PX0802', 'C', 'E', X0 + 540, Y0),
                    ('P3', 'T1', None, 'P3', 'ZZ9999', 'C', 'E', X0 + 250, Y0)]),
    'mtEquipo': (['CodEqp', 'CodTramoMT', 'CodSed', 'CodEstadoOperacion', 'CodTipoEquipoProteccion', 'CodNorma',
                  'EstadoVnr'],
                 [('Q1', None, 'E1', 'C', 'IN', 'IN063311023', 'E'), ('Q2', 'T1', None, 'C', 'PA', 'PA010002313', 'E')]),
    'btapLuminaria': (['CodLuminaria', 'CodTramoBT', 'CodNorma', 'EstadoVnr'], [('L1', 'BT1', 'LS07001', 'E')]),
    'btapEquipoControl': (['CodEqpControlAP', 'CodSalidaBT', 'CodTipoRed', 'CodNorma', 'EstadoVnr'],
                          [('C1', 'B1', 'A', 'CF00101', 'E')]),
    'Suministro': (['CodSuministro', 'CodPtoConexion', 'CodTipoSuministro', 'CodNorma', 'EstadoVnr', 'CodSed'],
                   [('U1', 'PC1', '1', 'MS00101', 'E', 'E1'), ('U2', 'PC2', '1', 'MS00101', 'E', 'E1')]),
    'vnrMetradoPreIE': (['CodMetrado', 'CodSubComponente', 'CodNorma', 'CodTenNomi', 'Cantidad', 'EstadoVnr'],
                        [(1, '1101', 'AA05003', 'D', 0.75, 'E')]),
    # 108:RF-96: catVia ya se lee (la vía del catastro); la tabla que el estudio no lee es otra.
    'catColorCable': (['CodColor', 'Nombre'], [('R', 'Rojo')]),
}
PARAM = {
    'admCodigosNorma': (['correlativoNorma', 'CodSecundario', 'CodSubComponente', 'CodNorma', 'Descripcion'],
                        [(1, '103', '1101', 'AA05003', 'RED AEREA AA 3x50 mm2'),
                         (2, '601', '1201', 'N203506', 'RED SUBTERRÁNEA - NEUTRO N2SXY 1x35 mm2'),
                         (3, '103', '3100', 'AS070116', 'AUTOPORTANTE 1x70+16'),
                         (4, '103', '3102', 'AS070116', 'AUTOPORTANTE 1x70+16'),
                         (5, '103', '1401', 'PX0801', 'ESTRUCTURA 8 m ALINEAMIENTO'),
                         (6, '103', '3106', 'PX0802', 'ESTRUCTURA 8 m CAMBIO DE DIRECCION'),
                         (7, '103', '2101', 'SM01502', 'S.E. AEREA MONOPOSTE 2x15 kVA'),
                         (8, '103', '1301', 'IN063311023', 'INTERRUPTOR'),
                         (9, '103', '1304', 'PA010002313', 'PARARRAYOS'),
                         (10, '103', '3104', 'LS07001', 'LUMINARIA'),
                         (11, '103', '3105', 'CF00101', 'CONTROL AP'),
                         (12, '103', '5101', 'MS00101', 'SUMINISTRO')]),
    'cfgSubComponente': (['CodSubComponente', 'CodComponente', 'CodTipSecundario', 'Descripcion', 'UndMetrado'],
                         [('1101', '101', 'P', 'RED AÉREA', 'km'), ('1201', '102', 'X', 'RED SUBTERRÁNEA', 'km'),
                          ('1301', '103', 'I', 'INTERRUPTORES', 'unidad'), ('1304', '103', 'I', 'OTROS', 'unidad'),
                          ('1401', '104', 'P', 'ESTRUCTURAS', 'unidad'), ('2101', '201', 'X', 'S.E.D AÉREA', 'unidad'),
                          ('3100', '301', 'P', 'SERVICIO PARTICULAR', 'km'),
                          ('3102', '301', 'P', 'ALUMBRADO PÚBLICO - SOBRE ESTRUCTURA SP', 'km'),
                          ('3104', '301', 'L', 'EQUIPOS DE ALUMBRADO PÚBLICO', 'unidad'),
                          ('3105', '301', 'X', 'EQUIPOS DE CONTROL DE ALUMBRADO PÚBLICO', 'unidad'),
                          ('3106', '301', 'P', 'ESTRUCTURAS DE LA RED AÉREA SERVICIO PARTICULAR', 'unidad'),
                          ('5101', '501', 'X', 'SUMINISTRO CONVENCIONAL', 'unidad')]),
    'admCostoAprobado': (['CodSetCosto', 'CodSectorTipico', 'CorrelativoNorma', 'CodTenNomi', 'CostoTotal'],
                         [(0, '2', 1, 'D', 15000.0)]),
    'cfgGrupo': (['Grupo', 'Nombre'], [('1', 'MT')]),
}


def _base(ruta: Path, tablas: dict) -> Path:
    cn = sqlite3.connect(ruta)
    for t, (cols, filas) in tablas.items():
        cn.execute(f'CREATE TABLE [{t}] (' + ', '.join(f'[{c}]' for c in cols) + ')')
        cn.executemany(f'INSERT INTO [{t}] VALUES ({", ".join("?" * len(cols))})', filas)
    cn.commit()
    cn.close()
    return ruta


@pytest.fixture
def expediente(tmp_path):
    if ex is None:  # en ee217769: la prueba falla por aserción en su cuerpo (_m), no en la preparación
        yield None
        return
    red, param = _base(tmp_path / 'red.db', RED), _base(tmp_path / 'param.db', PARAM)
    cr, cp = sqlite3.connect(red), sqlite3.connect(param)
    try:
        yield ex.leer_expediente(cr, cp)
    finally:
        cr.close()
        cp.close()


def test_108_rf71_rf73_lee_todas_las_tablas_del_expediente_y_dice_las_que_no(expediente):
    """108:RF-71, RF-73 — la red MT y BT, las SED, las estructuras, los equipos, el alumbrado y los suministros salen
    de sus tablas; de parámetros, los códigos y los subcomponentes; y se dice qué tablas no lee."""
    _m()
    t = expediente.tablas
    assert {t['tramo_mt'], t['tramo_bt'], t['sed'], t['estructura'], t['equipo_mt'], t['luminaria'],
            t['control_ap'], t['suministro'], t['codigo_norma'], t['subcomponente']} == {
        'mtTramo', 'btTramo', 'Sed', 'Estructura', 'mtEquipo', 'btapLuminaria', 'btapEquipoControl', 'Suministro',
        'admCodigosNorma', 'cfgSubComponente'}
    assert expediente.no_leidas() == {'red': ['catColorCable'], 'parametros': ['cfgGrupo']}
    assert expediente.tablas_red['Estructura'] == 3


def test_108_rf71_rf76_inventario_por_sistema_con_codigo_cantidad_unidad_traza_y_huella(expediente):
    """108:RF-71, 108:RF-76 — el contrato del VAD: por sistema y elemento, con código, cantidad, unidad y traza a la fila;
    lo proyectado no entra; lo que no cuelga de un sistema es un hueco con su tabla."""
    _, ve = _m()
    inv = ve.inventario(expediente)
    ps = inv.por_sistema()
    assert ps['SE01']['tramo_mt'] == [{'codigo': 'AA05003', 'tension': 'D', 'unidad': 'km', 'cantidad': 0.5,
                                       'filas': 1, 'tabla': 'mtTramo'},
                                      {'codigo': 'N203506', 'tension': 'D', 'unidad': 'km', 'cantidad': 0.2,
                                       'filas': 1, 'tabla': 'mtTramo'}]
    assert ps['SE01']['tramo_bt'][0]['codigo'] == 'AS070116' and ps['SE01']['tramo_bt'][0]['tension'] == 'Y'
    assert {k for k in ps['SE01']} == {'tramo_mt', 'tramo_bt', 'alumbrado_bt', 'sed', 'estructura', 'equipo_mt',
                                       'luminaria', 'control_ap', 'suministro'}
    assert ps['SE01']['suministro'][0]['cantidad'] == 2.0
    assert inv.excluidos == {'P': 1}
    assert any('mtTramo' in h and 'sin sistema' in h for h in inv.huecos)
    e = next(e for e in inv.elementos if e.fila == 'P2')
    assert (e.tabla, e.sistema, e.sed, e.subcomponente) == ('Estructura', 'SE01', 'E1', '3106')
    assert next(e for e in inv.elementos if e.elemento == 'alumbrado_bt').subcomponente == '3102'
    assert len(inv.huella) == 64 and ve.huella_de(inv) == inv.huella
    assert ve.de_dict(ve.a_dict(inv)).por_sistema() == ps


def test_108_rf72_rf74_el_estudio_valoriza_todo_el_expediente(expediente):
    """108:RF-72, RF-74 — el estudio con el SICODI valoriza MT, BT, SED, estructuras, equipos, alumbrado y
    suministros; el neutro N203506 se conserva con su código (no es hueco); un código que ni el Anexo 2 ni los
    parámetros traen es hueco con su tabla; el interruptor sin regla de adaptación se conserva (art. 23.6)."""
    _, ve = _m()
    inv = ve.inventario(expediente)
    tabla = _Tabla()
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=tabla, registro=REG,
                                anexo2=A2, anexo6=A6, sistemas=['SE01'])
    codigos = {ln.item.codigo for ln in est.resultado.lineas}
    assert {'N203506', 'PX0801', 'PX0802', 'LS07001', 'CF00101', 'MS00101', 'AS070116'} <= codigos
    assert not any('N203506' in h for h in est.huecos)
    assert any('ZZ9999' in h and 'Estructura' in h for h in est.huecos)
    assert [s['sed'] for s in est.seds] == ['E1']
    assert len(est.adaptados_mt) == 1
    assert any(ln.item.codigo.startswith('IN') or 'IN063311023' == ln.item.codigo for ln in est.resultado.lineas)
    assert not any('Interruptor' in h and 'no lo reconoce' in h for h in est.huecos)


def test_108_rf73_cotejo_con_el_metrado_que_consolido_vnrgis(expediente):
    """108:RF-73 — lo que suma el conversor por subcomponente frente a ``vnrMetradoPreIE``."""
    _, ve = _m()
    c = ve.cotejo_metrado(ve.inventario(expediente))
    assert c['1101'] == {'conversor': 0.6, 'vnrgis': 0.75, 'diferencia_pct': -20.0}
    assert c['3106']['vnrgis'] is None


def test_108_rf73_una_copia_vacia_con_los_mismos_campos_no_tapa_el_metrado(tmp_path):
    """108:RF-73 — caso real (2026-12-07, expediente de la empresa de prueba): ``Consolida_vnrMetradoAdaIE`` tiene los
    campos del metrado, menos columnas y ninguna fila; se elegía ella y el cotejo salía sin metrado de VNR-GIS, aunque
    ``vnrMetradoPreIE`` tenía 69 921 filas. Entre tablas con los mismos campos se lee la que tiene filas."""
    _, ve = _m()
    red = dict(RED)
    red['Consolida_vnrMetradoAdaIE'] = (['CodMetrado', 'CodSubComponente', 'CodNorma', 'CodTenNomi', 'Cantidad'], [])
    rr, rp = _base(tmp_path / 'red.db', red), _base(tmp_path / 'param.db', PARAM)
    with sqlite3.connect(rr) as cr, sqlite3.connect(rp) as cp:
        exp = ex.leer_expediente(cr, cp)
    assert exp.tablas['metrado_vnrgis'] == 'vnrMetradoPreIE'
    assert ve.cotejo_metrado(ve.inventario(exp))['1101']['vnrgis'] == 0.75


def test_108_rf75_la_copia_abierta_lee_la_tabla_con_filas_como_el_motor(tmp_path):
    """108:RF-75, RF-73 — caso real (2026-12-09, expediente de la empresa de prueba): la lectura con el motor elegía ya
    ``vnrMetradoPreIE`` (69 921 filas) y no la copia vacía ``Consolida_vnrMetradoAdaIE``, pero la copia abierta en
    SQLite elegía sus tablas sin contar filas: copiaba la vacía, y el expediente leído sin motor salía sin el metrado de
    VNR-GIS con que cotejar. La copia abierta copia las mismas tablas que lee el motor."""
    ex, ve = _m()
    red = dict(RED)
    red['Consolida_vnrMetradoAdaIE'] = (['CodMetrado', 'CodSubComponente', 'CodNorma', 'CodTenNomi', 'Cantidad'], [])
    rr, rp = _base(tmp_path / 'red.db', red), _base(tmp_path / 'param.db', PARAM)
    with sqlite3.connect(rr) as cr:
        ex.exportar_a_sqlite(cr, tmp_path / 'abierta' / 'red.sqlite', huella_bak='h' * 64, campos=ex.CAMPOS_RED)
    otra = ex.leer_sqlite(tmp_path / 'abierta' / 'red.sqlite', rp)
    assert otra.tablas['metrado_vnrgis'] == 'vnrMetradoPreIE'
    assert ve.cotejo_metrado(ve.inventario(otra))['1101']['vnrgis'] == 0.75


def test_108_rf150_estructuras_y_controles_bt_por_su_red_como_vnrgis(tmp_path):
    """108:RF-150 — expediente real de la empresa de prueba (2026-12-09): todas las estructuras BT iban a 3106 (108 267
    frente a 100 004 de ``vnrMetradoPreIE``, +8,3 %) y todos los controles del AP a 3105 (2 214 frente a 2 163). VNR-GIS
    los reparte por la red del tramo: la estructura de un tramo subterráneo va a 3206 (3 842), la de un tramo aéreo que
    solo lleva alumbrado a 3107 (4 421) y las demás a 3106; el control de la red subterránea (``CodTipoRed`` «S») a 3205
    (51). Con ese reparto, los cinco cuadran sin diferencia."""
    _, ve = _m()
    red = dict(RED)
    cols, filas = RED['btTramo']
    red['btTramo'] = (cols, [*filas,
                             ('BT2', 'B1', 'A', None, 'AS070116', None, 'C', 30.0, 'E', 'BT1'),   # solo alumbrado
                             ('BT3', 'B1', 'S', 'N203506', 'N203506', None, 'X', 20.0, 'E', 'BT1')])
    cols, filas = RED['Estructura']
    red['Estructura'] = (cols, [*filas, ('P4', None, 'BT2', 'P4', 'PX0802', 'C', 'E', X0 + 560, Y0),
                                ('P5', None, 'BT3', 'P5', 'PX0802', 'C', 'E', X0 + 580, Y0)])
    cols, filas = RED['btapEquipoControl']
    red['btapEquipoControl'] = (cols, [*filas, ('C2', 'B1', 'S', 'CF00101', 'E')])
    red['vnrMetradoPreIE'] = (RED['vnrMetradoPreIE'][0],
                              [*RED['vnrMetradoPreIE'][1], (2, '3106', 'PX0802', 'X', 1.0, 'E'),
                               (3, '3107', 'PX0802', 'X', 1.0, 'E'), (4, '3206', 'PX0802', 'X', 1.0, 'E'),
                               (5, '3105', 'CF00101', 'X', 1.0, 'E'), (6, '3205', 'CF00101', 'X', 1.0, 'E')])
    param = dict(PARAM)
    cols, filas = PARAM['admCodigosNorma']
    param['admCodigosNorma'] = (cols, [*filas, (13, '103', '3107', 'PX0802', 'ESTRUCTURA 8 m CAMBIO DE DIRECCION'),
                                       (14, '103', '3206', 'PX0802', 'ESTRUCTURA 8 m CAMBIO DE DIRECCION'),
                                       (15, '103', '3205', 'CF00101', 'CONTROL AP')])
    cols, filas = PARAM['cfgSubComponente']
    param['cfgSubComponente'] = (cols, [*filas,
                                        ('3107', '301', 'P', 'ESTRUCTURAS DE LA RED AÉREA ALUMBRADO PÚBLICO', 'unidad'),
                                        ('3205', '302', 'X', 'EQUIPOS DE CONTROL DE ALUMBRADO PÚBLICO', 'unidad'),
                                        ('3206', '302', 'P', 'ESTRUCTURAS DE LA RED SUBTERRÁNEA ALUMBRADO PÚBLICO',
                                         'unidad')])
    rr, rp = _base(tmp_path / 'red.db', red), _base(tmp_path / 'param.db', param)
    with sqlite3.connect(rr) as cr, sqlite3.connect(rp) as cp:
        inv = ve.inventario(ex.leer_expediente(cr, cp))
    sub = {e.fila: e.subcomponente for e in inv.elementos if e.elemento in ('estructura', 'control_ap')}
    assert (sub['P2'], sub['P4'], sub['P5']) == ('3106', '3107', '3206')
    assert (sub['C1'], sub['C2']) == ('3105', '3205')
    c = ve.cotejo_metrado(inv)
    assert all(c[s]['diferencia_pct'] == 0.0 for s in ('3105', '3106', '3107', '3205', '3206')), c
    # Y en el libro, cada una en su fila del Anexo 2. Caso real (estudio por la web, 2026-12-09): el código PX0801 está
    # en 1 D1, 3 A6.1, 3 A6.2 y 3 B6, y se tomaba la primera, así que 131 651 estructuras BT salían en la fila de MT
    # y las A6.1 y A6.2 en cero.
    from convertersmartgrid.aplicacion.vad.vnr_guia import fila_del_anexo2 as _fila_de
    fila = {sub: _fila_de(cod, A2, ve._subfamilia(A2, inv, cod, sub), ve.item_anexo2(A2, inv, cod, sub))
            for cod, sub in (('PX0801', '3106'), ('PX0801', '3107'), ('PX0801', '3206'),
                             ('FC001', '3105'), ('FC001', '3205'))}
    assert fila == {'3106': ('3', 'A6.1'), '3107': ('3', 'A6.2'), '3206': ('3', 'B6'),
                    '3105': ('3', 'A5'), '3205': ('3', 'B5')}
    assert _fila_de('PX0801', A2, ve._subfamilia(A2, inv, 'PX0801', '')) == ('1', 'D1')   # sin subcomponente, como antes


def test_108_rf79_lo_de_terceros_no_se_valoriza(tmp_path):
    """108:RF-79 — expediente real (2026-12-07): con los tramos de ``Propiedad`` «T» el conversor metraba 3 934,6 km
    de red aérea MT frente a 2 703,1 km de VNR-GIS; sin ellos dan lo mismo. Un tramo y una estructura de terceros se
    cuentan como excluidos y no entran en el inventario; sin el campo, todo cuenta como antes."""
    _, ve = _m()
    red = dict(RED)
    cols, filas = RED['mtTramo']
    red['mtTramo'] = ([*cols, 'Propiedad'], [(*f, 'T' if f[0] == 'T2' else 'D') for f in filas])
    cols, filas = RED['Estructura']
    red['Estructura'] = ([*cols, 'Propiedad'], [(*f, 'T' if f[0] == 'P1' else 'D') for f in filas])
    rr, rp = _base(tmp_path / 'red.db', red), _base(tmp_path / 'param.db', PARAM)
    with sqlite3.connect(rr) as cr, sqlite3.connect(rp) as cp:
        inv = ve.inventario(ex.leer_expediente(cr, cp))
    filas_inv = {(e.tabla, e.fila) for e in inv.elementos}
    assert ('mtTramo', 'T2') not in filas_inv and ('mtTramo', 'T1') in filas_inv
    assert ('Estructura', 'P1') not in filas_inv and ('Estructura', 'P2') in filas_inv
    assert inv.excluidos == {'P': 1, 'propiedad T': 2}
    c = ve.cotejo_metrado(inv)                         # T2 es la red subterránea (1201): sale entera
    assert c['1101']['conversor'] == 0.6 and c.get('1201', {}).get('conversor', 0.0) == 0.0


def test_108_rf77_la_franja_costera_sale_del_perfil_de_la_empresa(expediente):
    """108:RF-77 — sin la línea de costa en el perfil no hay función de ambiente (hueco); con ella, un punto a 1 km de
    la costa es corrosivo y uno a 20 km no."""
    _, ve = _m()
    assert ve.corrosivo_del_perfil({}, REG, A6) is None
    f = ve.corrosivo_del_perfil({'vnr': {'franja_costera': {'linea_costa': [[X0 - 1000, Y0 - 5000],
                                                                             [X0 - 1000, Y0 + 5000]]}}}, REG, A6)
    assert f(X0, Y0) is True and f(X0 + 19_000, Y0) is False
    est = ve.vnr_del_expediente(ve.inventario(expediente), sector='urbano_media_baja', sector_sicodi='2',
                                tabla_costos=_Tabla(), registro=REG, anexo2=A2, anexo6=A6)
    assert any('vnr.franja_costera' in h for h in est.huecos)


def test_108_rf75_la_copia_abierta_en_sqlite_da_la_misma_salida(tmp_path, expediente):
    """108:RF-75 — la segunda vía (la copia abierta en SQLite con la huella del .bak) da las mismas tablas, filas y
    cuentas que la lectura con el motor."""
    ex, ve = _m()
    red, param = _base(tmp_path / 'r2.db', RED), _base(tmp_path / 'p2.db', PARAM)
    with sqlite3.connect(red) as cr, sqlite3.connect(param) as cp:
        ex.exportar_a_sqlite(cr, tmp_path / 'abierta' / 'red.sqlite', huella_bak='h' * 64, campos=ex.CAMPOS_RED)
        ex.exportar_a_sqlite(cp, tmp_path / 'abierta' / 'param.sqlite', huella_bak='p' * 64, campos=ex.CAMPOS_PARAM)
    assert ex.huella_de_sqlite(tmp_path / 'abierta' / 'red.sqlite') == 'h' * 64
    otra = ex.leer_sqlite(tmp_path / 'abierta' / 'red.sqlite', tmp_path / 'abierta' / 'param.sqlite')
    assert otra.via == 'sqlite'
    assert otra.filas == expediente.filas
    assert otra.tablas == expediente.tablas
    assert otra.tablas_red == expediente.tablas_red and otra.tablas_param == expediente.tablas_param
    assert ve.inventario(otra).huella == ve.inventario(expediente).huella


def test_108_rf75_sin_motor_elige_la_copia_abierta_y_sin_ninguna_dice_que_instalar(tmp_path, monkeypatch):
    """108:RF-75 — sin la instancia ni LocalDB, se lee la copia abierta de la misma huella y se dice la vía; sin
    ninguna, el error dice qué instalar (no se instala nada solo)."""
    ex, _ = _m()
    from convertersmartgrid.adaptadores.entrada.vnr.connectors import sqlserver_vnr as sq

    bak = tmp_path / 'RED.bak'
    bak.write_bytes(b'copia inventada')
    def sin_motor(*a, **k):
        raise sq.MotorSqlNoDisponible('sin motor')
    monkeypatch.setattr(sq, 'restaurar', sin_motor)
    with pytest.raises(ex.SinViaDeLectura, match='LocalDB'):
        ex.cargar_expediente(bak, carpeta_abierta=tmp_path / 'abierta')
    h = sq.huella(bak)
    red = _base(tmp_path / 'r.db', RED)
    with sqlite3.connect(red) as cr:
        ex.exportar_a_sqlite(cr, tmp_path / 'abierta' / f'red_{h[:16]}.sqlite', huella_bak=h, campos=ex.CAMPOS_RED)
    exp = ex.cargar_expediente(bak, carpeta_abierta=tmp_path / 'abierta')
    assert exp.via == 'sqlite' and exp.huella_bak == h and exp.tablas['tramo_mt'] == 'mtTramo'


@pytest.mark.skipif(not (os.environ.get('CSG_VNR_BAK') and os.environ.get('CSG_VNR_PARAM_BAK')),
                    reason='sin CSG_VNR_BAK y CSG_VNR_PARAM_BAK (expediente VNR-GIS real)')
def test_108_rf71_rf73_rf75_expediente_real_entero(tmp_path):
    """108:RF-71, RF-73, RF-75, RF-150 — el expediente real: la red BT, las SED, las estructuras y los códigos de
    parámetros entran, y lo que suma el conversor por subcomponente cuadra con el metrado de VNR-GIS dentro del 1 % en
    todos los subcomponentes que VNR-GIS metra (108 T70). La excepción con su motivo es 1501 («seccionamientos y
    enlaces»): un subcomponente propio de VNR-GIS (``cfgSubComponente``, sin costo) que no está en el Anexo 3 de la Guía
    y que ninguna tabla del expediente trae; lo deduce el propio VNR-GIS."""
    ex, ve = _m()
    exp = ex.cargar_expediente(os.environ['CSG_VNR_BAK'], param_bak=os.environ['CSG_VNR_PARAM_BAK'],
                               carpeta_abierta=os.environ.get('CSG_VNR_ABIERTA') or tmp_path)
    assert exp.via in ex.VIAS
    for c in ('tramo_mt', 'tramo_bt', 'sed', 'estructura', 'equipo_mt', 'codigo_norma', 'subcomponente'):
        assert exp.filas.get(c), c
    inv = ve.inventario(exp)
    cot = ve.cotejo_metrado(inv)
    assert cot['1101']['vnrgis'] and abs(cot['1101']['diferencia_pct']) < 1.0
    fuera = {s: d for s, d in cot.items() if d['vnrgis'] and abs(d['diferencia_pct']) >= 1.0}
    assert set(fuera) <= {'1501'}, fuera

def test_108_rf72_codigos_del_anexo_2_que_el_estudio_no_leia():
    """108:RF-72 — el autoportante SP+AP (AS070116) se lee como la red SP de su material y sección, y el neutro
    subterráneo (N203506), que el Anexo 2 trae sin material y sección que adaptar, se valoriza con su código."""
    from convertersmartgrid.adaptadores.entrada.vnr.models.canonical import CanonicalModel, Section
    from convertersmartgrid.adaptadores.vad.vnr_estudio import estudio_vnr, instalacion_de_codigo
    try:
        i = instalacion_de_codigo(A2, 'AS070116')
    except Exception as exc:  # noqa: BLE001 - en ee217769 no lo lee
        raise AssertionError(f'el estudio no lee el autoportante SP+AP: {exc}') from exc
    assert (i.nivel, i.material, i.seccion_mm2, i.conductores) == ('BT', 'al autoportante', 70.0, 3)
    m = CanonicalModel()
    m.sections.append(Section('T2', 'a', 'b', conductor_code='N203506D', nominal_kv=10.0, length_m=200.0,
                              geometry=[[X0, Y0], [X0 + 200, Y0]], overhead=False))
    est = estudio_vnr(m, sector='urbano_alta', sector_sicodi='2', tabla_costos=_Tabla(), registro=REG, anexo2=A2,
                      anexo6=A6)
    assert not any('N203506' in h for h in est.huecos)
    linea = next(ln for ln in est.resultado.lineas if ln.item.codigo == 'N203506')
    assert linea.item.cantidad == 0.2 and linea.item.secundario == 'X' and linea.subtotal == 200.0


def test_108_rf78_el_vad_lee_el_inventario_que_deja_el_vnr(expediente, tmp_path):
    """108:RF-78 — lo que deja el estudio VNR con el expediente es lo que el VAD valida (inventario_vnr_v1, 108:RF-47):
    por sistema con su sector típico, cada elemento con su código, cantidad y unidad, los tramos con su LineString, y el
    VNR de referencia; un tramo sin traza no se inventa: queda fuera y se cuenta."""
    import dataclasses

    from convertersmartgrid.aplicacion.vad import procedimiento as proc

    _, ve = _m()
    assert hasattr(ve, 'guardar_para_vad'), 'el VNR no deja el inventario que lee el VAD (108:RF-78)'
    inv = ve.inventario(expediente)
    ruta = ve.guardar_para_vad(tmp_path, inv, vnr_total=12345.0, moneda='S/')
    assert ruta == tmp_path / proc.INVENTARIO_VNR
    leido = proc.leer_inventario_vnr(tmp_path)
    assert leido['expediente']['huella'] == inv.huella and leido['vnr'] == {'total': 12345.0, 'moneda': 'S/'}
    se01 = next(s for s in leido['sistemas'] if s['sistema'] == 'SE01')
    assert se01['sector_tipico']
    tramos = [e for e in se01['elementos'] if e['elemento'] == 'tramo_mt']
    assert tramos and all(e['traza']['tipo'] == 'LineString' for e in tramos)
    sin_traza = dataclasses.replace(inv, elementos=tuple(
        dataclasses.replace(e, geometria=(), x=None, y=None) if e.elemento == 'tramo_mt' else e for e in inv.elementos))
    d = ve.inventario_para_vad(sin_traza, vnr_total=1.0, moneda='S/')
    assert not any(e['elemento'] == 'tramo_mt' for s in d['sistemas'] for e in s['elementos'])
    assert any('tramos sin traza' in h for h in d['huecos'])


def test_108_rf160_el_elemento_sin_codigo_vnr_no_pasa_al_vad_y_se_cuenta(expediente, tmp_path):
    """108:RF-160 — un elemento que el expediente trae sin código VNR no tiene costo ni lo inventa el VAD: no pasa al
    inventario y se cuenta en sus huecos por sistema. Caso real (web de prueba, 2026-12-09): 9 147 tramos BT sin código
    pasaban con «codigo_vnr» vacío y el VAD no se armaba («SE0043 · tramo_bt: falta «codigo_vnr»»)."""
    import dataclasses

    from convertersmartgrid.aplicacion.vad import procedimiento as proc

    _, ve = _m()
    inv = ve.inventario(expediente)
    sin_codigo = dataclasses.replace(inv, elementos=tuple(
        dataclasses.replace(e, codigo='') if e.elemento == 'tramo_mt' else e for e in inv.elementos))
    n = sum(e.elemento == 'tramo_mt' for e in inv.elementos)
    ruta = ve.guardar_para_vad(tmp_path, sin_codigo, vnr_total=1.0, moneda='S/')
    leido = proc.leer_inventario_vnr(tmp_path)       # el VAD lo valida sin «falta codigo_vnr»
    assert ruta.is_file() and not any(e['elemento'] == 'tramo_mt' for s in leido['sistemas'] for e in s['elementos'])
    contados = [h for h in leido['huecos'] if 'sin código VNR' in h]
    assert contados and sum(int(h.split(': ')[1].split()[0]) for h in contados) == n


def test_108_rf152_el_inventario_lleva_el_vnr_de_cada_sistema_por_nivel(expediente, tmp_path):
    """108:RF-152 — el VAD anualiza el VNR de cada sistema por nivel (MT, SED y BT; las conexiones aparte): el estudio
    lo suma por el grupo del Anexo 2 de cada partida valorizada y el inventario para el VAD lo lleva, con el total del
    sistema que ya pedía el contrato (108:RF-47)."""
    from convertersmartgrid.aplicacion.vad import procedimiento as proc
    from convertersmartgrid.aplicacion.vad.vnr_guia import ItemMetrado, LineaVnr, ResultadoVnr

    _, ve = _m()
    a2 = cargar_anexo2()
    codigo_de = {g: next(c['codigo'] for c in a2['codigos'] if c['grupo'].split()[0] == g) for g in '123'}
    lineas = tuple(LineaVnr(ItemMetrado(codigo_de[g], 1.0, 'D', 'C', 'p'), v, v) for g, v in
                   (('1', 100.0), ('2', 30.0), ('3', 50.0), ('3', 20.0)))
    hueco = LineaVnr(ItemMetrado(codigo_de['1'], 1.0, 'D', 'C', 'p'), None, None, 'sin costo')
    por_nivel = ve.vnr_por_nivel(ResultadoVnr('ST2', (*lineas, hueco), (), '', ''), a2)
    assert por_nivel == {'BT': 70.0, 'MT': 100.0, 'SED': 30.0}
    ve.guardar_para_vad(tmp_path, ve.inventario(expediente), vnr_total=200.0, moneda='USD',
                        por_nivel={'SE01': por_nivel})
    vnr = proc.leer_inventario_vnr(tmp_path)['vnr']
    assert vnr['por_nivel'] == {'SE01': por_nivel} and vnr['por_sistema'] == {'SE01': 200.0}


def _tabla_sicodi(filas):
    from convertersmartgrid.aplicacion.costos_fuentes import Costo, FuenteCostos, TablaCostos
    fuente = FuenteCostos('SICODI', 'distribucion', 'RR sintética', 2023, 'USD', 'https://ejemplo.invalid', 'f', 'h')
    return TablaCostos(fuente, {k: Costo(*k, f'costo {k[0]}', {'total': v}, fuente, 'RED') for k, v in filas.items()})


def test_108_rf151_la_bt_y_los_equipos_con_la_clave_unica_del_sicodi():
    """108:RF-151 — caso real del 2026-12-09: el SICODI de la RR VAD 2023-2027 da la BT de 1 039 códigos con la letra X
    sola y el expediente declara su BT con Y (380/220 V) o Z (440/220 V); los equipos de la MT y el control del AP los
    da con un secundario sin estructura («E», «I», «X») y la partida lleva el material de sus postes. 1 077 + 101
    partidas quedaban sin costo y el VNR sin total. Con una sola letra de BT o un solo secundario sin estructura, esa
    fila, anotada; con dos, o con un material de estructura distinto, sigue el hueco: nunca el más parecido."""
    from convertersmartgrid.aplicacion.vad.vnr_guia import ItemMetrado, calcular_vnr

    tabla = _tabla_sicodi({('AS01611', 'X', 'C', 'ST2'): 100.0,          # BT: solo con X
                           ('FC001', 'X', 'X', 'ST2'): 7.0,              # control del AP: X y sin estructura
                           ('SF005001011', 'D', 'E', 'ST2'): 30.0,       # equipo MT: sin estructura
                           ('AA05003', 'D', 'A', 'ST2'): 50.0,           # MT con postes de madera
                           ('NN01', 'X', 'C', 'ST2'): 1.0, ('NN01', 'Y', 'C', 'ST2'): 2.0,   # dos letras de BT
                           ('PP01', 'D', 'E', 'ST2'): 3.0, ('PP01', 'D', 'I', 'ST2'): 4.0})  # dos secundarios
    items = [ItemMetrado('AS01611', 2.0, 'Y', 'C', 'red BT'), ItemMetrado('AS01611', 1.0, 'Z', 'C', 'red BT'),
             ItemMetrado('FC001', 3.0, 'Y', 'C', 'control AP'), ItemMetrado('SF005001011', 4.0, 'D', 'C', 'equipo'),
             ItemMetrado('AA05003', 1.0, 'D', 'C', 'MT en concreto'), ItemMetrado('NN01', 1.0, 'Z', 'C', 'BT'),
             ItemMetrado('PP01', 1.0, 'D', 'C', 'equipo')]
    r = calcular_vnr(items, tabla, 'ST2', REG)
    por = {(ln.item.codigo, ln.item.tension): ln for ln in r.lineas}
    assert por[('AS01611', 'Y')].subtotal == 200.0 and por[('AS01611', 'Z')].subtotal == 100.0
    assert 'letra X' in por[('AS01611', 'Y')].anotacion
    assert por[('FC001', 'Y')].subtotal == 21.0 and 'secundario X' in por[('FC001', 'Y')].anotacion
    assert por[('SF005001011', 'D')].subtotal == 120.0 and 'secundario E' in por[('SF005001011', 'D')].anotacion
    # Lo que no se resuelve sigue como hueco nombrado: un material de estructura distinto, dos letras o dos secundarios.
    huecos = {ln.item.codigo for ln in r.huecos}
    assert huecos == {'AA05003', 'NN01', 'PP01'} and all(ln.subtotal is None for ln in r.huecos)
    assert r.total is None


def test_108_rf151_la_mt_con_su_unica_tension_y_nunca_la_de_otro_nivel():
    """108:RF-151 — caso real del 2026-12-09: el SICODI de prueba da SE040002311 («SECCIONADOR UNIPOLAR x 1, 22.9 kV»)
    en ST2 solo con la letra D, IN063311023 («10 kV») solo con F, y el expediente los declara con G y D: 184 partidas de
    la MT sin costo. Con la única tensión de MT del código en el sector, esa fila, anotada. Un conductor de MT (AA01603)
    en un tramo con letra de BT no toma el costo de la MT, y un código con dos tensiones de MT sigue como hueco."""
    from convertersmartgrid.aplicacion.vad.vnr_guia import ItemMetrado, calcular_vnr

    tabla = _tabla_sicodi({('SE040002311', 'D', 'I', 'ST2'): 80.0,       # equipo MT: una tensión y sin estructura
                           ('AA01603', 'D', 'C', 'ST2'): 9.0,            # conductor MT: solo en la MT
                           ('QQ01', 'D', 'E', 'ST2'): 1.0, ('QQ01', 'F', 'E', 'ST2'): 2.0})  # dos tensiones de MT
    items = [ItemMetrado('SE040002311', 2.0, 'G', 'C', 'equipo'), ItemMetrado('AA01603', 1.0, 'X', 'C', 'tramo BT'),
             ItemMetrado('QQ01', 1.0, 'G', 'C', 'equipo')]
    r = calcular_vnr(items, tabla, 'ST2', REG)
    por = {ln.item.codigo: ln for ln in r.lineas}
    assert por['SE040002311'].subtotal == 160.0
    assert 'MT G con la letra D' in por['SE040002311'].anotacion and 'secundario I' in por['SE040002311'].anotacion
    assert {ln.item.codigo for ln in r.huecos} == {'AA01603', 'QQ01'} and r.total is None


def test_108_rf153_las_conexiones_fuera_del_vnr_del_vad_medidas_y_con_su_motivo():
    """108:RF-153 — caso real del 2026-12-09: 91 conexiones del expediente de la empresa de prueba (acometidas y
    suministros) sin costo en el SICODI dejaban el VNR sin total. La Guía 232-2017 (art. 16.4, num. 4) las costea en la
    fijación de los costos de conexión y el TdR del VAD (num. 6.3) excluye la atención de nuevos suministros: salen del
    total como excluidas por norma, medidas y con su motivo, sin valor (nunca cero) y sin contar como hueco. En el SER el
    VADBT sí las incluye (TdR 8.4.2): allí siguen siendo partidas que piden su costo."""
    from convertersmartgrid.aplicacion.vad.vnr_guia import SIN_CODIGO, ItemMetrado, calcular_vnr

    tabla = _tabla_sicodi({('AS01611', 'X', 'C', 'ST2'): 100.0, ('AS01611', 'X', 'C', 'SER'): 90.0})
    items = [ItemMetrado('AS01611', 2.0, 'X', 'C', 'red BT'),
             ItemMetrado('MT0001', 5.0, 'X', 'C', '5 filas de Suministro (suministro)', conexion=True),
             ItemMetrado(f'{SIN_CODIGO}suministro', 3.0, '', 'C', '3 filas sin código', conexion=True)]
    r = calcular_vnr(items, tabla, 'ST2', REG)
    assert r.huecos == () and r.completo and r.total == 200.0
    assert [ln.item.cantidad for ln in r.excluidas] == [5.0, 3.0]
    assert all(ln.subtotal is None and ln.costo_unitario is None for ln in r.excluidas), 'nunca cero'
    assert all('16.4' in ln.motivo and '6.3' in ln.motivo for ln in r.excluidas)
    ser = calcular_vnr(items, tabla, 'SER', REG)
    assert ser.excluidas == () and len(ser.huecos) == 2 and ser.total is None


def test_108_rf154_el_tramo_de_la_red_bt_con_conductor_de_aa_es_bt_por_su_red_y_su_letra():
    """108:RF-154 — caso real del 2026-12-09: 96 tramos de la tabla de tramos BT del expediente de prueba, con letra de
    BT (X, Y o Z, Tabla 9 del Anexo 3), declaran el conductor desnudo de aleación de aluminio con el código de la red
    aérea MT del Anexo 2 (AA01603 «CONDUCTOR DE AA O SIMIL. 3x16 mm2»); el estudio los adaptaba como MT con letra de BT y
    el SICODI no tiene esa clave. El nivel lo dan su red (art. 6.3: tramos de la red de BT) y su letra: el tramo es BT
    desnudo de aluminio y se adapta con la Tabla 7 del Anexo 6 (BT, origen «AL Desnudo»). Un tramo de la red MT, o uno
    con letra de MT, no cambia."""
    from convertersmartgrid.adaptadores.vad.vnr_estudio import instalacion_de_codigo, instalacion_en_su_red

    a2 = cargar_anexo2()
    mt = instalacion_de_codigo(a2, 'AA01603')
    assert (mt.nivel, mt.material, mt.seccion_mm2) == ('MT', 'aa desnudo', 16.0)
    bt, nota = instalacion_en_su_red(mt, de_la_red_bt=True, letra='Y')
    assert (bt.nivel, bt.material, bt.seccion_mm2, bt.conductores, bt.subterranea) == ('BT', 'al desnudo', 16.0, 3, False)
    assert '6.3' in nota and 'Tabla 7' in nota
    assert instalacion_en_su_red(mt, de_la_red_bt=False, letra='Y') == (mt, '')
    assert instalacion_en_su_red(mt, de_la_red_bt=True, letra='D') == (mt, '')
    cu = instalacion_de_codigo(a2, next(c['codigo'] for c in a2['codigos']
                                        if 'CONDUCTOR DE COBRE 3x' in c['descripcion'] and c['grupo'].startswith('1')))
    assert instalacion_en_su_red(cu, de_la_red_bt=True, letra='X')[0].material == 'cu desnudo'

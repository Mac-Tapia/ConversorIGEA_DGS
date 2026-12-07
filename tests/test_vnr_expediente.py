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
    'catVia': (['CodVia', 'Nombre', 'Denominacion'], [('V1', 'Calle', 'Av')]),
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
    assert expediente.no_leidas() == {'red': ['catVia'], 'parametros': ['cfgGrupo']}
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
    """108:RF-71, RF-73, RF-75 — el expediente real: la red BT, las SED, las estructuras y los códigos de parámetros
    entran, y lo que suma el conversor por subcomponente cuadra con el metrado de VNR-GIS en la red MT aérea."""
    ex, ve = _m()
    exp = ex.cargar_expediente(os.environ['CSG_VNR_BAK'], param_bak=os.environ['CSG_VNR_PARAM_BAK'],
                               carpeta_abierta=os.environ.get('CSG_VNR_ABIERTA') or tmp_path)
    assert exp.via in ex.VIAS
    for c in ('tramo_mt', 'tramo_bt', 'sed', 'estructura', 'equipo_mt', 'codigo_norma', 'subcomponente'):
        assert exp.filas.get(c), c
    inv = ve.inventario(exp)
    cot = ve.cotejo_metrado(inv)
    assert cot['1101']['vnrgis'] and abs(cot['1101']['diferencia_pct']) < 5.0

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

"""Casos adversariales del §10.7 del Plan Maestro que la 081 tenía sin prueba o a medias (081:RF-86).

Cada caso lleva su prueba y, donde el código no se protegía, su guarda: un error claro, un aviso o
una corrección anotada; nunca un fallo silencioso ni un valor inventado. A8 y A9 ya estaban cubiertos
(``tests/test_registro_normativo.py`` y ``tests/test_asistente_inyeccion.py``) y no se repiten aquí.

Spec 081: 081:RF-87 a 081:RF-99.
"""

from __future__ import annotations

import math
import zipfile
from datetime import datetime

import numpy as np
import pytest


# ------------------------------------------------------------------ A1: ZIP que descomprime enorme

def _zip_de_ceros(ruta, megas: int, nombre: str = 'red.txt') -> None:
    bloque = b'\0' * (1 << 20)
    with zipfile.ZipFile(ruta, 'w', zipfile.ZIP_DEFLATED) as z, z.open(nombre, 'w') as f:
        for _ in range(megas):
            f.write(bloque)


def test_081_rf87_un_zip_bomba_se_rechaza_antes_de_escribir(tmp_path):
    """081:RF-87 — 32 MiB de ceros en unos pocos kB: la tasa de descompresión delata la bomba y no se escribe nada,
    aunque el total quepa bajo el tope de tamaño del paquete."""
    from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import ArchiveSecurityError, safe_extract_zip

    bomba = tmp_path / 'paquete.zip'
    _zip_de_ceros(bomba, 32)
    destino = tmp_path / 'extraido'
    with pytest.raises(ArchiveSecurityError, match='tasa de descompresión') as error:
        safe_extract_zip(bomba, destino, uncompressed_limit_bytes=8 * 1024 **3)
    assert 'red.txt' in str(error.value)
    assert not [p for p in destino.rglob('*') if p.is_file()]


def test_081_rf87_el_paquete_con_bomba_no_se_publica(tmp_path):
    """081:RF-87 — por la entrada que usan la web y el CLI: la carpeta derivada no llega a existir."""
    from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import ArchiveSecurityError
    from convertersmartgrid.adaptadores.entrada.vnr.pipeline import safe_extract_package

    bomba = tmp_path / 'paquete.zip'
    _zip_de_ceros(bomba, 32)
    with pytest.raises(ArchiveSecurityError):
        safe_extract_package(bomba, tmp_path / 'derivado')
    assert not (tmp_path / 'derivado').exists()


def test_081_rf87_un_fichero_pequeno_muy_comprimible_si_entra(tmp_path):
    """081:RF-87 — la tasa solo se mira desde un tamaño: un fichero de 1 MiB de ceros es legítimo y se extrae."""
    from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import safe_extract_zip

    pequeno = tmp_path / 'paquete.zip'
    _zip_de_ceros(pequeno, 1)
    extraidos = safe_extract_zip(pequeno, tmp_path / 'extraido')
    assert [p.name for p in extraidos] == ['red.txt'] and extraidos[0].stat().st_size == 1 << 20


# ------------------------------------------------------------------ A2: EPSG equivocado o X/Y invertidas

#: Un punto cualquiera en el huso UTM 18 sur (no es de ninguna red: solo cae en tierra de ese huso).
X_UTM, Y_UTM = 420_000.0, 8_450_000.0


def _recuadro(puntos):
    xs, ys = [p[0] for p in puntos], [p[1] for p in puntos]
    return min(xs), min(ys), max(xs), max(ys)


def _modelo_y_geografia(crs: str, puntos: list[tuple[float, float]]):
    from convertersmartgrid.adaptadores.geography import GeoLine, GeographyManifest, GeoPoint, make_transformer
    from convertersmartgrid.dominio.model import FeederModel, Line, Node

    t = make_transformer(crs, 'EPSG:4326')
    ids = ['N1', 'N2']
    geo_nodos = {}
    for n, (x, y) in zip(ids, puntos, strict=True):
        lon, lat = t.transform(x, y)
        geo_nodos[n] = GeoPoint(lat=lat, lon=lon, x=x, y=y)
    modelo = FeederModel(
        name='AL01', network_id='NET', nominal_kv=10.0, source_node='N1',
        nodes={n: Node(n, x, y) for n, (x, y) in zip(ids, puntos, strict=True)},
        lines=[Line('S1', 'N1', 'N2', 'ABC', 'LINE:X', 'X', 100.0, True)], loads=[], devices=[], line_types={})
    lons = [p.lon for p in geo_nodos.values()]
    lats = [p.lat for p in geo_nodos.values()]
    geo = GeographyManifest(
        feeder='AL01', network_id='NET', source_node='N1', source_crs=crs, target_crs='EPSG:4326',
        nodes=geo_nodos, lines={'S1': GeoLine('S1', 'N1', 'N2', (geo_nodos['N1'], geo_nodos['N2']))},
        source_xy_bounds=_recuadro(puntos), target_bounds=(min(lons), min(lats), max(lons), max(lats)),
        intermediate_point_count=0, intermediate_section_count=0)
    return modelo, geo


def test_081_rf88_coordenadas_en_su_crs_no_dan_aviso():
    """081:RF-88 — el caso bueno: el recuadro cae en el área de uso del CRS declarado y no se avisa de nada."""
    from convertersmartgrid.adaptadores.geography import avisos_de_ubicacion, validate_geography

    puntos = [(X_UTM, Y_UTM), (X_UTM + 500, Y_UTM + 500)]
    assert avisos_de_ubicacion('EPSG:32718', _recuadro(puntos)) == []
    modelo, geo = _modelo_y_geografia('EPSG:32718', puntos)
    assert not [w for w in validate_geography(modelo, geo)['warnings'] if 'área de uso' in w]


def test_081_rf88_epsg_equivocado_se_avisa_con_el_crs_y_su_area():
    """081:RF-88 — las mismas coordenadas declaradas en un CRS de otro continente: el aviso nombra el CRS y su área, y
    llega a la validación geográfica que acompaña al DGS."""
    from convertersmartgrid.adaptadores.geography import avisos_de_ubicacion, validate_geography

    puntos = [(X_UTM, Y_UTM), (X_UTM + 500, Y_UTM + 500)]
    avisos = avisos_de_ubicacion('EPSG:2154', _recuadro(puntos))
    assert len(avisos) == 1 and 'EPSG:2154' in avisos[0] and 'área de uso' in avisos[0], avisos
    assert 'invertid' not in avisos[0]
    modelo, geo = _modelo_y_geografia('EPSG:2154', puntos)
    assert any('EPSG:2154' in w and 'área de uso' in w for w in validate_geography(modelo, geo)['warnings'])


def test_081_rf89_x_e_y_invertidas_se_dicen():
    """081:RF-89 — el norte en la columna X y el este en la Y: el aviso dice que parecen invertidas."""
    from convertersmartgrid.adaptadores.geography import avisos_de_ubicacion

    puntos = [(Y_UTM, X_UTM), (Y_UTM + 500, X_UTM + 500)]
    avisos = avisos_de_ubicacion('EPSG:32718', _recuadro(puntos))
    assert len(avisos) == 1 and 'invertid' in avisos[0], avisos


# ------------------------------------------------------------------ A3: mismo código en dos empresas

def test_081_rf90_mismo_codigo_en_dos_empresas_con_ciclos_distintos():
    """081:RF-90 — dos empresas con los mismos códigos de tramo y periodos distintos: se toma solo la empresa pedida y
    su propio último periodo, nunca el de la otra; sin empresa, error que pide elegirla."""
    from convertersmartgrid.adaptadores.entrada.vnr.pipeline import select_source_scope

    filas = []
    for empresa, periodo, longitud in (('EMPA', '2024', '10'), ('EMPB', '2025', '99')):
        for codigo in ('T1', 'T2'):
            filas.append({'CODTRAMOMT': codigo, 'CODEMP': empresa, 'ANIO': periodo, 'LONGITUD': longitud})
    elegidas, alcance = select_source_scope(filas, company='EMPA', period='latest_available')
    assert alcance == {'company': 'EMPA', 'period': '2024'}
    assert sorted(f['CODTRAMOMT'] for f in elegidas) == ['T1', 'T2']
    assert {f['LONGITUD'] for f in elegidas} == {'10'}
    with pytest.raises(ValueError, match='múltiples empresas'):
        select_source_scope(filas)


# ------------------------------------------------------------------ A4: conductor sin Z0

def _tipo_sin_z0(r0: float, x0: float):
    from convertersmartgrid.dominio.model import LineType

    return LineType('LINE:AA03503D', 'AA03503D', 'LINE', 0.9651, r0, 0.48, x0, 3.7, 3.7, 150.0)


def _modelo_con_tipo(tipo):
    from convertersmartgrid.dominio.model import FeederModel, Line, Node

    return FeederModel(name='AL01', network_id='NET', nominal_kv=22.9, source_node='N1',
                       nodes={'N1': Node('N1', 0.0, 0.0), 'N2': Node('N2', 100.0, 0.0)},
                       lines=[Line('SEC_0', 'N1', 'N2', 'ABC', tipo.key, tipo.code, 1000.0, True)],
                       loads=[], devices=[], line_types={tipo.key: tipo})


@pytest.mark.parametrize('r0,x0', [(0.0, 0.0), (0.0, 1.4), (float('nan'), 1.4), (2.4, float('nan'))])
def test_081_rf91_un_conductor_sin_homopolar_es_un_hallazgo_grave(r0, x0):
    """081:RF-91 — antes la auditoría solo miraba la homopolar copiada; sin R0 o X0 callaba, y el cortocircuito
    monofásico salía con impedancia homopolar nula."""
    from convertersmartgrid.aplicacion.catalog import auditar

    aud = auditar([_modelo_con_tipo(_tipo_sin_z0(r0, x0))])
    hallado = [h for h in aud.hallazgos if 'rline0' in h.atributo]
    assert len(hallado) == 1, aud.hallazgos
    assert hallado[0].severidad == 'grave' and 'sin secuencia homopolar' in hallado[0].mensaje


def test_081_rf91_una_homopolar_propia_no_se_acusa():
    """081:RF-91 — R0 y X0 de ficha, distintas de la directa: sin hallazgo de homopolar."""
    from convertersmartgrid.aplicacion.catalog import auditar

    aud = auditar([_modelo_con_tipo(_tipo_sin_z0(2.4, 1.6))])
    assert not [h for h in aud.hallazgos if 'rline0' in h.atributo]


# ------------------------------------------------------------------ A5: fecha serial de Excel

def test_081_rf92_la_fecha_serial_de_excel_se_lee_como_fecha():
    """081:RF-92 — una hoja con la fecha como número de serie (celda sin formato de fecha) daba registros con un
    número por fecha, que la máxima y la curva descartaban sin decirlo."""
    from convertersmartgrid.aplicacion.demanda_medida import ALIAS, registros_de_hoja

    filas = [['Fecha', 'kW tot'], [45658.5, 100.0], [45658.510416666664, 120.0]]
    registros, _ = registros_de_hoja(filas, ALIAS)
    assert [r.fecha for r in registros] == [datetime(2025, 1, 1, 12, 0), datetime(2025, 1, 1, 12, 15)]


def test_081_rf92_la_serial_en_la_cabecera_ancha_conserva_la_hora():
    """081:RF-92 — el lector de la cabecera a lo ancho (spec 051) da el mismo instante."""
    from convertersmartgrid.aplicacion.cabecera_ancha import instante

    assert instante(45658.75) == datetime(2025, 1, 1, 18, 0)
    assert instante(45658.0, 0.5) == datetime(2025, 1, 1, 12, 0)


@pytest.mark.parametrize('valor', [2026, 31, 0.5, True, float('nan'), 200000.0])
def test_081_rf92_un_numero_que_no_es_fecha_no_se_inventa(valor):
    """081:RF-92 — fuera de 1990–2100 un número no se toma por fecha: un año (2026) no se lee como 1905."""
    from convertersmartgrid.aplicacion.demanda_medida import fecha_de_serie_excel

    assert fecha_de_serie_excel(valor) is None


# ------------------------------------------------------------------ A6: reconectador abierto, enlace que malla

NETWORK = 'NET_2030_150_NA998'


def _txt(tmp_path, *, secciones, maniobras=(), carga_en='SEC_B'):
    from convertersmartgrid.adaptadores.dataset import DatasetRed

    tmp_path.mkdir(parents=True, exist_ok=True)
    red, carga, equipo = tmp_path / 'RED.txt', tmp_path / 'CARGA.txt', tmp_path / 'BD_Equipo.txt'
    nodos = sorted({n for _s, a, b in secciones for n in (a, b)})
    lineas = ['[NODE]', 'FORMAT_NODE=NodeID,CoordX,CoordY', *[f'{n},{30 * i},{40 * i}' for i, n in enumerate(nodos)],
              '[SOURCE]', 'FORMAT_SOURCE=NetworkID,NodeID,DesiredVoltage', f'{NETWORK},N1,13.2',
              '[SECTION]', 'FEEDER=' + NETWORK, 'FORMAT_SECTION=SectionID,FromNodeID,ToNodeID,Phase',
              *[f'{s},{a},{b},ABC' for s, a, b in secciones],
              '[LINE CONFIGURATION]', 'FORMAT_LINE CONFIGURATION=SectionID,LineCableID,Length,Overhead',
              *[f'{s},DEFAULT,50,1' for s, _a, _b in secciones]]
    if maniobras:
        lineas += ['[SWITCH SETTING]', 'FORMAT_SWITCHSETTING=SectionID,Location,EqID,EqNumber,EqPhase,Status',
                   *[f'{s},S,RECON,{eq},ABC,{estado}' for s, eq, estado in maniobras]]
    red.write_text('\n'.join([*lineas, '']), encoding='utf-8')
    carga.write_text('\n'.join([
        '[LOADS]', 'FORMAT_LOADS=SectionID,DeviceNumber,LoadType,Connection,Location',
        f'{carga_en},DEV_SE1001,SPOT,0,1',
        '[CUSTOMER LOADS]',
        'FORMAT_CUSTOMERLOADS=SectionID,DeviceNumber,CustomerNumber,CustomerType,'
        'Status,Year,ValueType,Phase,Value1,Value2,ConnectedKVA,KWH',
        f'{carga_en},DEV_SE1001,CUST_SE1001,1,1,2026,2,ABC,12.5,0.95,50,1200', '']), encoding='utf-8')
    equipo.write_text('[LINE]\nFORMAT_LINE=ID,R1,R0,X1,X0,B1,B0,Amps\nDEFAULT,0.3,0.5,0.4,1.4,0,0,250\n',
                      encoding='utf-8')
    return DatasetRed.from_files(red, carga, equipo)


def test_081_rf93_un_reconectador_abierto_que_deja_cargas_sin_servicio_se_avisa(tmp_path):
    """081:RF-93 — la isla estructural no lo veía: el tramo existe, pero su maniobra abierta corta la carga."""
    from convertersmartgrid.dominio.model import build_feeder_model

    ds = _txt(tmp_path, secciones=[('SEC_A', 'N1', 'N2'), ('SEC_B', 'N2', 'N3')], maniobras=[('SEC_B', 'R1', 0)])
    modelo = build_feeder_model(ds, 'NA998', strict=True)
    assert modelo.islands['sections'] == []
    avisos = [w for w in modelo.warnings if 'MANIOBRA_ABIERTA_SIN_SERVICIO' in w]
    assert len(avisos) == 1 and 'R1' in avisos[0] and '1 carga' in avisos[0], modelo.warnings


def test_081_rf93_una_maniobra_abierta_al_final_sin_cargas_no_avisa(tmp_path):
    """081:RF-93 — un punto de apertura que no deja ninguna carga ni SED sin servicio es la operación normal."""
    from convertersmartgrid.dominio.model import build_feeder_model

    ds = _txt(tmp_path, secciones=[('SEC_A', 'N1', 'N2'), ('SEC_B', 'N2', 'N3')],
              maniobras=[('SEC_B', 'R1', 0)], carga_en='SEC_A')
    modelo = build_feeder_model(ds, 'NA998', strict=True)
    assert not [w for w in modelo.warnings if 'MANIOBRA_ABIERTA_SIN_SERVICIO' in w], modelo.warnings


def test_081_rf94_un_enlace_cerrado_que_malla_se_avisa(tmp_path):
    """081:RF-94 — un tramo cerrado que une dos puntos ya unidos forma un lazo en una red radial."""
    from convertersmartgrid.dominio.model import build_feeder_model

    ds = _txt(tmp_path, secciones=[('SEC_A', 'N1', 'N2'), ('SEC_B', 'N2', 'N3'), ('SEC_C', 'N3', 'N1')],
              maniobras=[('SEC_C', 'E1', 1)])
    modelo = build_feeder_model(ds, 'NA998', strict=True)
    avisos = [w for w in modelo.warnings if 'LAZO_CERRADO' in w]
    assert len(avisos) == 1 and 'SEC_C' in avisos[0], modelo.warnings


def test_081_rf94_el_mismo_enlace_abierto_no_malla(tmp_path):
    """081:RF-94 — con su maniobra abierta, el enlace es el punto normalmente abierto y no hay lazo."""
    from convertersmartgrid.dominio.model import build_feeder_model

    ds = _txt(tmp_path, secciones=[('SEC_A', 'N1', 'N2'), ('SEC_B', 'N2', 'N3'), ('SEC_C', 'N3', 'N1')],
              maniobras=[('SEC_C', 'E1', 0)])
    modelo = build_feeder_model(ds, 'NA998', strict=True)
    assert not [w for w in modelo.warnings if 'LAZO_CERRADO' in w or 'MANIOBRA_ABIERTA' in w], modelo.warnings


# ------------------------------------------------------------------ A7: se cae SQL Server a mitad de la lectura

class _ErrorOdbc(Exception):
    """Lo que da pyodbc: ``args[0]`` es el SQLSTATE."""


class _Cursor:
    def __init__(self, motor):
        self.motor = motor
        self.filas = []

    def execute(self, sql, *params):
        if 'INFORMATION_SCHEMA' in sql:
            self.filas = [(t, c) for t, cs in self.motor.tablas.items() for c in cs]
            return self
        raise self.motor.error

    def fetchall(self):
        return self.filas


class _Conexion:
    def __init__(self, error):
        from convertersmartgrid.adaptadores.entrada.vnr.connectors.sqlserver_vnr import CAMPOS

        self.tablas = {'empSalidaMT': CAMPOS['salida'], 'empTramoMT': CAMPOS['tramo']}
        self.error = error

    def cursor(self):
        return _Cursor(self)


def test_081_rf95_la_conexion_perdida_no_se_toma_por_tabla_ilegible():
    """081:RF-95 — antes cada tabla se anotaba «ilegible» y la conversión seguía con un modelo sin tramos."""
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.sqlserver_vnr import (
        ConexionSqlPerdida, MotorSqlNoDisponible, leer_datos)

    caida = _ErrorOdbc('08S01', '[08S01] [Microsoft][ODBC Driver 18 for SQL Server]Communication link failure (0)')
    with pytest.raises(ConexionSqlPerdida, match='conexión') as error:
        leer_datos(_Conexion(caida))
    assert isinstance(error.value, MotorSqlNoDisponible)
    assert 'empSalidaMT' in str(error.value) or 'empTramoMT' in str(error.value)


def test_081_rf95_una_vista_rota_sigue_anotandose_como_ilegible():
    """081:RF-95 — el error de una vista que apunta a otra base (080) sigue sin tumbar la lectura."""
    from convertersmartgrid.adaptadores.entrada.vnr.connectors.sqlserver_vnr import leer_datos

    rota = _ErrorOdbc('42S02', "[42S02] Invalid object name 'VNRGISGART.dbo.norEquipo'")
    datos = leer_datos(_Conexion(rota))
    assert {i['tabla'] for i in datos.ilegibles} == {'empSalidaMT', 'empTramoMT'}


# ------------------------------------------------------------------ A10: candidato con corriente imposible

def _grafo_de_tres_barras():
    nodos = {'S': {'kv': 22.9, 'fuente': True, 'v_pu': 1.0},
             'A': {'kv': 22.9, 'p_mw': 0.4, 'q_mvar': 0.1},
             'B': {'kv': 22.9, 'p_mw': 0.3, 'q_mvar': 0.1}}
    ramas = [{'id': 'L1', 'desde': 'S', 'hasta': 'A', 'r_ohm': 0.6, 'x_ohm': 0.8, 'inom_ka': 0.2},
             {'id': 'L2', 'desde': 'A', 'hasta': 'B', 'r_ohm': 0.6, 'x_ohm': 0.8, 'inom_ka': 0.2}]
    return {'nodos': nodos, 'ramas': ramas}


class _CandidatoQueGiraUnAngulo:
    """Copia la tensión de la física (error de tensión cero) pero gira el ángulo de una barra."""

    nombre = 'candidato'

    def __init__(self, fisica, barra: str, giro: float):
        self.fisica, self.barra, self.giro = fisica, barra, giro

    def predecir(self, grafo):
        p = dict(self.fisica.predecir(grafo))
        th = np.array(p['theta'], dtype=float)
        th[p['ids'].index(self.barra)] += self.giro
        return {**p, 'theta': th}


def test_081_rf96_un_candidato_con_corriente_imposible_no_pasa_la_puerta():
    """081:RF-96 — tensión exacta y ángulo girado: el error de tensión es cero y la corriente de L2 es imposible."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    fisica = orc.ModeloMallado()
    m = orc.muestra(_grafo_de_tres_barras())
    candidato = _CandidatoQueGiraUnAngulo(fisica, 'B', 0.3)
    p, f = candidato.predecir(orc._grafo_de_muestra(m)), fisica.predecir(orc._grafo_de_muestra(m))
    assert np.allclose(p['v'], f['v'])
    fallos = orc.fallos_de_corriente(candidato, [m], fisica)
    assert len(fallos) == 1 and 'L2' in fallos[0] and 'corriente' in fallos[0], fallos


def test_081_rf96_la_fisica_como_candidato_pasa_la_puerta_de_corriente():
    """081:RF-96 — sin desviación no hay fallo: la guarda no acusa a lo que coincide con la física."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    fisica = orc.ModeloMallado()
    assert orc.fallos_de_corriente(fisica, [orc.muestra(_grafo_de_tres_barras())], fisica) == []


# ------------------------------------------------------------------ A11: converged=True con NaN o sin corrientes

def _flujo(tension_b1=0.97, *, cargabilidad=True):
    flujo = {'tensiones': {'unidad': 'p.u.', 'valores': {'B1': tension_b1, 'B2': 1.0}},
             'perdidas': {'unidad': 'kW', 'valores': {'total': 25.0}}}
    if cargabilidad:
        flujo['cargabilidad'] = {'unidad': '%', 'valores': {'lineas': {'L1': 60.0}, 'transformadores': {'T1': 50.0}}}
    return flujo


def _evaluar(flujo):
    from convertersmartgrid.adaptadores.digital_twin import evaluacion as ev
    from convertersmartgrid.dominio.digital_twin.episode import Caso

    return ev.evaluar(Caso.CASO_BASE, flujo, convergio=True, revertido=False, reabierto=True, limites=None,
                      calibracion_cuadra=True, referencia=None)


def test_081_rf97_convergido_con_tensiones_nan_se_rechaza_nombrando_la_barra():
    """081:RF-97 — el motor dijo que convergió; una tensión no finita no es un resultado."""
    from convertersmartgrid.dominio.digital_twin.episode import Clase

    r = _evaluar(_flujo(float('nan')))
    assert r.clase is Clase.REJECTED and any('B1' in b and 'no finit' in b for b in r.bloqueos), r


def test_081_rf97_convergido_con_cargabilidad_nan_se_rechaza():
    """081:RF-97 — lo mismo con una corriente (cargabilidad) no finita."""
    from convertersmartgrid.dominio.digital_twin.episode import Clase

    flujo = _flujo()
    flujo['cargabilidad']['valores']['lineas']['L1'] = math.inf
    r = _evaluar(flujo)
    assert r.clase is Clase.REJECTED and any('L1' in b for b in r.bloqueos), r


def test_081_rf98_convergido_sin_corrientes_se_rechaza():
    """081:RF-98 — tensiones sin cargabilidad: falta la mitad del resultado y no se toma por un flujo completo."""
    from convertersmartgrid.dominio.digital_twin.episode import Clase

    r = _evaluar(_flujo(cargabilidad=False))
    assert r.clase is Clase.REJECTED and any('corrientes' in b for b in r.bloqueos), r


def test_081_rf98_un_flujo_completo_y_finito_se_acepta():
    """081:RF-98 — el caso bueno no cambia: «Caso base» convergido, finito y con corrientes se acepta."""
    from convertersmartgrid.dominio.digital_twin.episode import Clase

    assert _evaluar(_flujo()).clase is Clase.ACCEPTED


# ------------------------------------------------------------------ inventario de la 081

def test_081_rf99_el_inventario_no_deja_huecos_en_los_casos_de_este_lote():
    """081:RF-99 — A1 a A7, A10 y A11 citan una prueba de este fichero y ninguno queda «sin prueba» ni «parcial»."""
    import re
    from pathlib import Path

    spec = (Path(__file__).resolve().parents[1] / 'specs' / '081-regresiones-permanentes' / 'spec.md').read_text(
        encoding='utf-8')
    for caso in ('A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A10', 'A11'):
        fila = re.search(rf'^\| {caso} \|.*$', spec, re.M)
        assert fila, caso
        assert 'tests/test_adversarial_081.py::' in fila.group(0), caso
        cobertura = fila.group(0).rstrip(' |').rsplit('|', 1)[-1].strip()
        assert cobertura.startswith('cubierto'), (caso, cobertura)


def test_082_rf31_un_acoplador_no_da_corriente_imposible_por_un_error_de_angulo():
    """082:RF-31 — auditoría del 06-12: los tres candidatos de la PINN traídos de Colab quedaron rechazados por
    «corriente imposible» en un ElmCoup con un tope de 0,00018 p.u.: con z≈0 cualquier error de ángulo da una corriente
    enorme que la física no calcula así (une sus dos barras). La rama de impedancia de acoplador se juzga por las de
    sus barras, no por la suya; un error grande sigue cayendo en la línea de al lado."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    grafo = _grafo_de_tres_barras()
    grafo['nodos']['A2'] = {'kv': 22.9}
    grafo['ramas'] = [grafo['ramas'][0],
                      {'id': 'ElmCoup:EQ_1', 'desde': 'A', 'hasta': 'A2', 'r_ohm': 0.0, 'x_ohm': 0.0},
                      {**grafo['ramas'][1], 'desde': 'A2'}]
    # La física deja entre las dos barras del acoplador el ruido de su solución (1e-10 rad): con z≈0 da un tope de
    # ~1e-4 p.u., el orden del 0,00018 de los exámenes del 06-12.
    fisica = _CandidatoQueGiraUnAngulo(orc.ModeloMallado(), 'A2', 1e-10)
    m = orc.muestra(grafo)
    leve =orc.fallos_de_corriente(_CandidatoQueGiraUnAngulo(fisica, 'A2', 1e-3), [m], fisica)
    assert not any('ElmCoup' in f for f in leve), leve
    grave = orc.fallos_de_corriente(_CandidatoQueGiraUnAngulo(fisica, 'A2', 0.3), [m], fisica)
    assert len(grave) == 1 and 'L2' in grave[0] and 'ElmCoup' not in grave[0], grave

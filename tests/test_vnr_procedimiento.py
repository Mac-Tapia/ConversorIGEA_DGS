"""108:RF-60 a RF-70 — el procedimiento de la Guía del VNR (RCD 232-2017-OS/CD) en la biblioteca, en la metodología del
entregable y en la web: el registro artículo por artículo, el calendario del art. 19.2, la validación previa de los arts.
9.3 y 9.6, las altas y bajas del art. 18, el D1 sin INE como hueco y la secuencia de la Guía que lee el asistente.

Sintéticas: inventarios inventados de dos concesiones y tablas de costos falsas; el registro es el del repositorio,
generado del texto oficial por ``tools/normativa/generar_guia_vnr_232.py``."""
import importlib.util
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.entrada.vnr.models.canonical import (CanonicalModel, Load, Node, Section,
                                                                         Transformer)
from convertersmartgrid.adaptadores.vad.vnr_estudio import estudio_vnr
from convertersmartgrid.aplicacion.vad.vnr_guia import altas_y_bajas, cargar_anexo2, cargar_anexo5, cargar_anexo6
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
REGISTRO = RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json'
REG = cargar_registro(REGISTRO)
A2, A5, A6 = cargar_anexo2(), cargar_anexo5(), cargar_anexo6()
ACTO = 'RCD 232-2017-OS/CD'
try:
    from convertersmartgrid.aplicacion.vad import vnr_procedimiento as proc
except ImportError:  # antes de la 108:RF-60 no existía: la prueba falla por su aserción, no al recogerla
    proc = None


def _p():
    assert proc is not None, '108:RF-60: falta el procedimiento de la Guía (aplicacion/vad/vnr_procedimiento.py)'
    return proc


def _reglas() -> dict[str, dict]:
    (norma,) = json.loads(REGISTRO.read_text(encoding='utf-8'))['normas']
    return {r['clave']: r for r in norma['reglas']}


def _registro_sin(tmp_path, *claves: str):
    datos = json.loads(REGISTRO.read_text(encoding='utf-8'))
    datos['normas'][0]['reglas'] = [r for r in datos['normas'][0]['reglas'] if r['clave'] not in claves]
    ruta = tmp_path / 'rcd.json'
    ruta.write_text(json.dumps(datos, ensure_ascii=False), encoding='utf-8')
    return cargar_registro(ruta)


# ------------------------------------------------------------------ RF-60: las reglas del procedimiento
@pytest.mark.parametrize('clave, articulo, literal', [
    ('vnr.informacion.identificadores', 'art. 9.3', 'sin repetición en su respectiva tabla'),
    ('vnr.informacion.altas_bajas', 'art. 9.5', 'la fecha de puesta en servicio, la fecha de retiro y el estado'),
    ('vnr.informacion.utm_zonas', 'art. 9.6', 'una sola zona 17, 18 o 19'),
    ('vnr.validacion.previa', 'art. 11.2', 'previamente a la remisión'),
    ('vnr.procedimiento.etapas', 'art. 14', 'Tercera Etapa. Cálculo del VNR Adaptado'),
    ('vnr.altas_bajas.etapas', 'art. 18', '7.- Determinación de Altas y Bajas'),
    ('vnr.remision.fecha', 'art. 19.2', 'último día hábil del mes de febrero del año de remisión'),
    ('vnr.remision.formatos', 'art. 20.2', '(Formato D1)')])
def test_108_rf60_el_procedimiento_de_la_guia_esta_en_la_biblioteca_con_su_cita(clave, articulo, literal):
    """108:RF-60 — cada regla del procedimiento que usa la web, del texto oficial, con su artículo, página y líneas."""
    assert clave in _reglas(), f'falta la regla {clave} en la biblioteca'
    r = _reglas()[clave]
    assert r['articulo_o_anexo'] == articulo and literal in r['cita_literal'] and r['pagina'] and r['lineas']
    vigente = REG.regla(clave, '2026-12-06')
    assert vigente.obligatoria and vigente.norma.acto == ACTO


def test_108_rf60_sin_una_regla_el_paso_es_un_hueco_que_la_nombra(tmp_path):
    """108:RF-60 — sin la regla del corte no hay calendario (error con su clave), y su paso de la secuencia es hueco."""
    reg = _registro_sin(tmp_path, _p().R_FECHA)
    with pytest.raises(_p().ProcedimientoError, match='vnr.remision.fecha'):
        _p().calendario(2026, reg)
    pasos = _p().secuencia(reg, _p().EstadoEspacio(), None)
    (paso,) = [p for p in pasos if 'fecha de corte' in p['paso']]
    assert paso['estado'] == _p().HUECO and 'vnr.remision.fecha' in paso['detalle']


# ------------------------------------------------------------------ RF-69: la Guía artículo por artículo
def test_108_rf69_la_guia_entera_articulo_por_articulo_con_su_texto_literal():
    """108:RF-69 — los 49 artículos de la Guía y sus disposiciones transitorias, cada uno con su texto literal, su
    numeral, su página y sus líneas, en la norma con su vigencia y su huella."""
    reglas = _reglas()
    articulos = sorted(k for k in reglas if k.startswith('vnr.guia.articulos.art_'))
    assert articulos == [f'vnr.guia.articulos.art_{n:02d}' for n in range(1, 50)]
    for n in range(1, 50):
        r = reglas[f'vnr.guia.articulos.art_{n:02d}']
        assert r['articulo_o_anexo'] == f'art. {n}' and r['cita_literal'].startswith(f'Artículo {n}.-'), n
        assert r['caracter'] == 'referencia' and r['pagina'] and r['lineas']
    assert reglas['vnr.guia.articulos.art_18']['valor'] == 'Determinación de Altas y Bajas'
    assert 'Primera.-' in reglas['vnr.guia.articulos.transitorias']['cita_literal']
    norma = REG.norma(ACTO)
    assert norma.sha256.startswith('c2236182c2032033') and norma.vigencia_desde == '2017-12-30'


def test_108_rf69_el_generador_para_si_los_articulos_no_van_seguidos():
    spec = importlib.util.spec_from_file_location('gen232', RAIZ / 'tools' / 'normativa' / 'generar_guia_vnr_232.py')
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert hasattr(gen, 'reglas_articulos'), '108:RF-69: el generador no lee la Guía artículo por artículo'
    texto =('x\nArtículo 1.- Objetivo\nUno.\nArtículo 2.- Alcance\nDos.\nDisposiciones Transitorias\nPrimera.- T\n'
             'Anexos\n')
    t = gen.Texto(texto)
    r = gen.reglas_articulos(t, 0, '')
    assert [x['clave'] for x in r] == ['vnr.guia.articulos.art_01', 'vnr.guia.articulos.art_02',
                                       'vnr.guia.articulos.transitorias']
    assert r[1]['cita_literal'] == 'Artículo 2.- Alcance Dos.'
    with pytest.raises(SystemExit, match='no van seguidos'):
        gen.reglas_articulos(gen.Texto(texto.replace('Artículo 2.-', 'Artículo 3.-')), 0, '')


# ------------------------------------------------------------------ RF-62: el calendario del art. 19.2
@pytest.mark.parametrize('remision, corte, limite', [(2026, '2025-12-31', '2026-02-27'),
                                                     (2027, '2026-12-31', '2027-02-26'),
                                                     (2028, '2027-12-31', '2028-02-29')])
def test_108_rf62_corte_y_plazo_salen_del_anio_de_remision(remision, corte, limite):
    """108:RF-62 — corte al 31 de diciembre del año anterior y límite el último día hábil de febrero (sin feriados
    registrados, el último de lunes a viernes, y se dice)."""
    c = _p().calendario(remision, REG)
    assert (c.corte, c.limite, c.anio_vnr) == (corte, limite, remision - 1)
    assert (c.altas_bajas_desde, c.altas_bajas_hasta) == (f'{remision - 1}-01-01', f'{remision - 1}-12-31')
    assert c.cita == f'{ACTO}, art. 19.2' and 'feriados' in c.nota


# ------------------------------------------------------------------ inventarios sintéticos
def _modelo(x0=300_000.0, y0=8_600_000.0, *, crs='EPSG:32718', extra=False):
    m = CanonicalModel()
    m.metadata['working_crs'] = crs
    m.nodes += [Node('N1', x0 + 100, y0 + 100, 10.0), Node('N2', x0 + 600, y0 + 100, 10.0),
                Node('S1', x0 + 600, y0 + 100, 0.22)]
    m.transformers.append(Transformer('SED1', 'S1', hv_kv=10.0, lv_kv=0.22, sn_kva=250.0))
    m.loads.append(Load('C1', 'S1', kw=200.0))
    m.sections.append(Section('MT1', 'N1', 'N2', conductor_code='CP05003D', nominal_kv=10.0, length_m=500.0,
                              geometry=[[x0 + 100, y0 + 100], [x0 + 600, y0 + 100]]))
    if extra:
        m.sections.append(Section('MT2', 'N2', 'N1', conductor_code='CP05003D', nominal_kv=10.0, length_m=300.0,
                                  geometry=[[x0 + 600, y0 + 100], [x0 + 600, y0 + 400]]))
    return m


@dataclass(frozen=True)
class _Costo:
    componentes: dict


class _Tabla:
    filas = {('XX', 'D', 'C', 'ST2'): None}

    def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
        return _Costo({'total': 1000.0}), ''


# ------------------------------------------------------------------ RF-64: validación previa
def test_108_rf64_identificadores_repetidos_y_utm_fuera_de_zona_son_incidencias():
    """108:RF-64 — art. 9.3: un identificador repetido en su tabla; art. 9.6: UTM de una zona no registrada o un CRS
    geográfico. Cada incidencia lleva su elemento y su cita; un inventario limpio no tiene ninguna."""
    assert _p().validar_inventario(_modelo(), REG)['incidencias'] == 0
    m = _modelo(crs='EPSG:4326')
    m.sections.append(m.sections[0])
    v = _p().validar_inventario(m, REG)
    motivos = {(i['regla'], i['elemento']) for i in v['detalle']}
    assert ('vnr.informacion.identificadores', 'tramo MT MT1') in motivos
    assert any(i['regla'] == 'vnr.informacion.utm_zonas' and 'EPSG:4326' in i['motivo'] for i in v['detalle'])
    assert all(i['cita'].startswith(ACTO) for i in v['detalle'])
    assert _p().validar_inventario(_modelo(crs='EPSG:32715'), REG)['incidencias'] == 1
    assert 'no declara' in _p().validar_inventario(_modelo(crs=''), REG)['detalle'][0]['motivo']


@pytest.mark.parametrize('crs, incidencias', [('EPSG:24877', 0), ('EPSG:24818', 0), ('EPSG:24879', 0),
                                              ('EPSG:24875', 1), ('EPSG:32718', 0)])
def test_108_rf64_utm_en_psad56_de_una_zona_registrada_es_valido(crs, incidencias):
    """108:RF-64 — art. 5.3 de la Guía: el inventario va en UTM con datum PSAD56 o WGS84. La revisión del 2026-12-08
    halló que la validación solo aceptaba WGS84 (EPSG 326xx/327xx) y marcaba como incidencia un PSAD56 válido."""
    assert _p().validar_inventario(_modelo(crs=crs), REG)['incidencias'] == incidencias


# ------------------------------------------------------------------ RF-65: altas y bajas por instalación
@pytest.mark.parametrize('x0, y0', [(300_000.0, 8_600_000.0), (700_000.0, 9_400_000.0)])
def test_108_rf65_altas_y_bajas_por_instalacion_con_la_misma_tabla(x0, y0):
    """108:RF-65 — el estudio da la partida de cada instalación; entre dos inventarios, el tramo nuevo es alta, el
    retirado baja, y su efecto en el VNR se valora con la misma tabla."""
    tabla = _Tabla()
    kw = dict(sector='urbano_alta', sector_sicodi='ST2', tabla_costos=tabla, registro=REG, anexo2=A2, anexo6=A6)
    antes, ahora = estudio_vnr(_modelo(x0, y0), **kw), estudio_vnr(_modelo(x0, y0, extra=True), **kw)
    assert hasattr(ahora, 'partidas'), 'el estudio no da la partida de cada instalación'
    assert 'SED SED1' in ahora.partidas and any(k.startswith('MT1/') for k in ahora.partidas)
    ab = altas_y_bajas(antes.partidas, ahora.partidas, tabla, 'ST2', REG)
    assert {a.split('/')[0] for a in ab.altas} == {'MT2'} and ab.bajas == ()  # una porción por zona
    assert ab.efecto == pytest.approx(ab.vnr_altas.total) and ab.efecto > 0
    inverso = altas_y_bajas(ahora.partidas, antes.partidas, tabla, 'ST2', REG)
    assert {b.split('/')[0] for b in inverso.bajas} == {'MT2'} and inverso.efecto == pytest.approx(-ab.efecto)


# ------------------------------------------------------------------ RF-66: los cuatro formatos, D1 sin INE como hueco
def test_108_rf66_los_formatos_del_art_20_2_y_el_d1_sin_ine_es_hueco():
    assert _p().formatos_de_la_guia(REG) == ('A1', 'B1', 'C1', 'D1')
    d1 = _p().formato_d1(A5, REG, moneda='USD')
    assert d1.codigo == 'D1' and d1.filas and d1.total_miles is None
    assert all(f.subtotal_miles is None and 'art. 12.1' in f.huecos[0] for f in d1.filas)
    item = d1.filas[0].item
    con = _p().formato_d1(A5, REG, ine={item: (2.0, 5000.0)}, moneda='USD')
    assert con.total_miles == pytest.approx(5.0)


# ------------------------------------------------------------------ RF-61: la secuencia con su estado
def test_108_rf61_la_secuencia_sigue_la_guia_con_el_estado_del_espacio():
    """108:RF-61 — los pasos en el orden de la Guía, cada uno con sus citas y su estado; sin nada en el espacio, la
    información falta; con un estudio completo, el cálculo está hecho y las altas y bajas dicen qué falta. Tras ellos,
    las etapas del art. 18 que hace el regulador."""
    cal = _p().calendario(2026, REG)
    vacio = _p().secuencia(REG, _p().EstadoEspacio(), cal)
    citas = [c for p in vacio for c in p['citas']]
    for art in ('art. 9.3', 'art. 9.6', 'art. 19.2', 'art. 11.2', 'art. 12.1', 'art. 22.1', 'art. 12.3', 'art. 17.2',
                'art. 18', 'art. 20.2'):
        assert f'{ACTO}, {art}' in citas, art
    assert [p['orden'] for p in vacio] == list(range(1, len(vacio) + 1))
    assert vacio[0]['estado'] == _p().FALTA and 'Entrada de datos' in vacio[0]['detalle']
    assert vacio[1]['estado'] == _p().HECHO and '2025-12-31' in vacio[1]['detalle']
    assert vacio[-1]['estado'] == _p().REGULADOR and 'verificacion en campo' in vacio[-1]['paso']
    resultado = {'validacion': {'incidencias': 0}, 'zonas_mt': {'Alta 1': 1}, 'tramos_mt': 1, 'tramos_bt': 0,
                 'completo': True, 'formatos': {'A1': {'huecos': 0}, 'D1': {'huecos': 8}}}
    lleno = _p().secuencia(REG, _p().EstadoEspacio(True, 'SICODI (RR)', resultado, '', 'sin antecedente'), cal)
    estados = {p['paso'].split(' ')[0]: p['estado'] for p in lleno}
    assert estados['calcular'] == _p().HECHO and estados['validar'] == _p().HECHO
    assert estados['determinar'] == _p().FALTA and estados['entregar'] == _p().HUECO


# ------------------------------------------------------------------ RF-70: el asistente y el RAG
def test_108_rf70_el_corpus_del_asistente_trae_la_guia_entera():
    """108:RF-70 — el corpus normativo del asistente (el que alimenta el RAG) contiene cada artículo de la Guía y cada
    regla de su procedimiento, con su cita."""
    from convertersmartgrid.aplicacion.asistente.corpus_normativo import biblioteca, trozos
    fuentes = {f: t for f, t, _ in trozos(biblioteca(RAIZ), '2026-12-06')}
    for n in range(1, 50):
        f = f'normativa:{ACTO}#vnr.guia.articulos.art_{n:02d}'
        assert f in fuentes and f'art. {n}' in fuentes[f], n
    for clave in ('vnr.remision.fecha', 'vnr.altas_bajas.etapas', 'vnr.remision.formatos', 'vnr.validacion.previa'):
        assert f'normativa:{ACTO}#{clave}' in fuentes


def test_108_rf70_como_se_elabora_el_vnr_sigue_los_pasos_de_la_guia_citando_su_numeral():
    """108:RF-70 — «¿Cómo se elabora el VNR según la normativa vigente?»: la metodología que contesta el asistente (y
    que el corpus de conocimiento convierte en su ejemplo) sigue los pasos de la Guía en su orden, cada uno con la
    norma y el numeral de sus reglas, sin huecos."""
    from convertersmartgrid.aplicacion.asistente.corpus_normativo import metodologia_de
    r = metodologia_de(RAIZ, 'vnr', '2026-12-06')
    assert r['existe'] and r['huecos'] == []
    pasos = r['secuencia']
    esperado = [('información', 'vnr.informacion.identificadores'), ('corte', 'vnr.remision.fecha'),
                ('validar', 'vnr.validacion.previa'), ('costos estándar', 'vnr.valorizacion.costos_ie'),
                ('zonificar', 'vnr.zonificacion.proceso'), ('adaptar', 'vnr.valorizacion.metrado_adaptado'),
                ('fórmula', 'vnr.formula'), ('altas y bajas', 'vnr.altas_bajas.etapas'),
                ('formatos', 'vnr.remision.formatos')]
    assert len(pasos) == len(esperado)
    for paso, (palabra, clave) in zip(pasos, esperado, strict=True):
        assert palabra in paso['texto'] and f'normativa:{ACTO}#{clave}' in paso['citas'], paso
    numerales = {c['fuente'].split('#')[1]: c['texto'] for c in r['citas']}
    assert 'art. 19.2' in numerales['vnr.remision.fecha'] and 'art. 18' in numerales['vnr.altas_bajas.etapas']

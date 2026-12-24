"""Spec 107, RF-52 a RF-60: el PIT sigue el procedimiento de la Norma Tarifas leído de la biblioteca normativa, con el
libro de demanda F-100 como fuente de la demanda, y la norma completa en el corpus del asistente.

Los espacios, perfiles, redes y libros F-100 son sintéticos (ningún dato de una empresa); la biblioteca es la del
programa (``config/normativa``), que es norma pública, más una capa del usuario temporal. La lectura de un F-100
publicado va aparte, con ``CSG_PIT_F100``."""
from __future__ import annotations

import json
import os
from pathlib import Path

import openpyxl
import pytest
from datos_pit import perfil_a
from test_pit_web import _cliente

from convertersmartgrid.aplicacion import fuentes_empresa
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
from convertersmartgrid.dominio.registro_normativo import cargar_registro

REPO = Path(__file__).resolve().parents[1]
NORMATIVA = REPO / 'config' / 'normativa'
SEED = 19
ETAPAS = ['demanda', 'red', 'diagnostico', 'alternativas', 'evaluacion', 'programacion', 'expediente']
PREGUNTA = '¿Cómo se elabora el PIT según la normativa vigente?'


@pytest.fixture(autouse=True)
def _capa_del_usuario(tmp_path, monkeypatch):
    """La capa del usuario de la biblioteca, vacía y propia de la prueba: nada de la instalación entra."""
    capa = tmp_path / 'capa_usuario'
    capa.mkdir()
    monkeypatch.setenv('CSG_NORMATIVA_USUARIO', str(capa))
    return capa


def _claves(carpeta: Path) -> set[str]:
    reg = cargar_registro(carpeta)
    return {r.clave for n in reg.normas.values() for r in n.reglas}


def _libro_f100(ruta: Path, red, anios, *, area: str | None = None, base: float = 4.0) -> Path:
    """Un libro de demanda F-100 sintético con su F-121 por barra (una fila por SET) y, si se da, la cabecera del área."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-121'
    ws.append(['F-121'])
    ws.append([f'ÁREA DE DEMANDA: {area}'] if area else [])
    ws.append(['SISTEMA', 'SUBESTACIÓN', 'BARRA', 'TENSIÓN (kV)'] + [''] * len(anios))
    ws.append(['', '', '', ''] + list(anios))
    for i, b in enumerate(x for x in red.de_tipo('barra') if x.get('rol') == 'carga'):
        ws.append(['SIS-1', f'SET {b["set"]}', f'{b["set"]}-MT', b['kv']] + [base + i + 0.5 * k for k in range(len(anios))])
    ws.append(['(1) nota'])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


def _red(caso):
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    return desde_ambito(reunir(area, caso['elementos']))


# ------------------------------------------------------------------ RF-52, RF-59 (la norma en la biblioteca)
def test_107_rf59_la_norma_tarifas_completa_esta_en_la_biblioteca():
    """107:RF-59 — artículo por artículo y numeral por numeral, con su texto literal y su página, los formatos de la
    Tabla 1 del art. 30.1, y el texto modificado con la norma que lo modifica (el original aparte)."""
    reg = cargar_registro(NORMATIVA)
    claves = {r.clave for n in reg.normas.values() for r in n.reglas}
    for clave in ('pit.norma_tarifas.art_1', 'pit.norma_tarifas.5.9.1', 'pit.norma_tarifas.5.9.3',
                  'pit.norma_tarifas.5.9.4', 'pit.norma_tarifas.5.7.6', 'pit.norma_tarifas.formato.F-121'):
        assert clave in claves, f'falta {clave} en la biblioteca'
    articulos = sorted(int(c.rsplit('_', 1)[1]) for c in claves if c.startswith('pit.norma_tarifas.art_'))
    assert articulos == list(range(1, articulos[-1] + 1)) and articulos[-1] >= 30
    formatos = {c.rsplit('.', 1)[1] for c in claves if c.startswith('pit.norma_tarifas.formato.')}
    assert {f'F-{n}' for n in range(101, 125)} <= formatos
    norma = reg.normas['RCD 217-2013-OS/CD']
    for r in (r for r in norma.reglas if r.clave.startswith('pit.norma_tarifas.')):
        assert r.cita_literal and (r.pagina or r.lineas), r.clave
    r591 = next(r for r in norma.reglas if r.clave == 'pit.norma_tarifas.5.9.1')
    assert r591.cita_literal.startswith('5.9.1') and 'proyección de la demanda' in r591.cita_literal
    # Una modificatoria: el texto vigente es el de la RCD 018-2018; el original queda con su pendiente.
    assert reg.regla('pit.norma_tarifas.12.3.1').norma.acto == 'RCD 018-2018-OS/CD'
    original = next(r for r in norma.reglas if r.clave == 'pit.norma_tarifas.12.3.1.texto_original')
    assert any(p.get('id', '').startswith('MOD-') for p in original.pendientes)


def test_107_rf52_cada_paso_y_formato_del_pit_sale_de_la_biblioteca(tmp_path, _capa_del_usuario):
    """107:RF-52 — los pasos (5.9), los formatos (5.7) y los periodos salen de la biblioteca, capa del usuario incluida;
    lo que falta se nombra por su clave."""
    claves = _claves(NORMATIVA)
    for clave in ('pit.plan.secuencia', 'pit.periodo_tarifario_anios', 'pit.anio_1_del_estudio', 'pit.periodo_plan',
                  'pit.areas_de_demanda', 'pit.plan.formatos_exigidos'):
        assert clave in claves, f'falta {clave} en la biblioteca'
    caso = perfil_a(SEED)
    # Una base sin la secuencia: el paso no se inventa, se nombra la regla que falta.
    cliente, _ = _cliente(tmp_path, caso)
    r = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1'})
    assert r.status_code == 200, r.text
    assert r.json()['pasos'] == [] and any('pit.plan.secuencia' in h for h in r.json()['huecos'])
    # La misma base con la secuencia en la capa del usuario (la de la pestaña «Biblioteca normativa»): ya hay pasos.
    secuencia = next(n for n in cargar_registro(NORMATIVA).normas.values()
                     for x in n.reglas if x.clave == 'pit.plan.secuencia')
    regla = next(x for x in secuencia.reglas if x.clave == 'pit.plan.secuencia')
    (_capa_del_usuario / 'secuencia.json').write_text(json.dumps({
        'esquema': 'registro_normativo_v1', 'normas': [{
            'acto': 'SINT-PIT', 'titulo': 'Norma sintética del PIT', 'estado_juridico': 'vigente_comprobada',
            'sha256': 'e' * 64, 'vigencia_desde': '2001-01-01',
            'reglas': [{'clave': regla.clave, 'valor': regla.valor, 'cita_literal': '«secuencia»', 'pagina': '1',
                        'articulo_o_anexo': 'art. 1'}]}]}), encoding='utf-8')
    r = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1'})
    assert [p['id'] for p in r.json()['pasos']] == ETAPAS
    assert r.json()['pasos'][0]['cita']['norma'] == 'SINT-PIT'


# ------------------------------------------------------------------ RF-53, RF-54 (áreas)
def test_107_rf53_las_areas_salen_del_catalogo_y_sin_ninguna_se_dice_como_declararla(tmp_path):
    """107:RF-53 — «08» es el Área de Demanda 8 del catálogo; un código que no está se aparta con su motivo; sin áreas,
    el motivo y cómo declararla."""
    caso = perfil_a(SEED)
    area = dict(caso['perfil']['pit']['areas'][0])
    caso['perfil'] = {'pit': {'areas': [{**area, 'codigo': '08'}, {**area, 'codigo': 'ZONA-X'}]}}
    cliente, _ = _cliente(tmp_path, caso, normativa=NORMATIVA)
    datos = cliente.get('/api/pit/areas').json()
    assert 'rechazadas' in datos and all('nombre' in a for a in datos['areas']), datos
    assert [(a['codigo'], a['nombre'], a['oficial']) for a in datos['areas']] == [('08', 'Área de Demanda 8', True)]
    assert [a['codigo'] for a in datos['rechazadas']] == ['ZONA-X'] and 'catálogo' in datos['rechazadas'][0]['motivo']
    (tmp_path / 'ws1').rename(tmp_path / 'ws_antes')
    caso['perfil'] = {'empresa': 'empresa A', 'pit': {}}
    cliente, _ = _cliente(tmp_path, caso, normativa=NORMATIVA)
    datos = cliente.get('/api/pit/areas').json()
    assert datos['areas'] == [] and datos['motivo']
    assert 'perfil_empresa.json' in datos['como_declarar'] and 'F-100' in datos['como_declarar']


def test_107_rf54_sin_areas_en_el_perfil_se_propone_la_del_f100(tmp_path):
    """107:RF-54 — el área de la cabecera del F-100, con las SET de sus filas, el titular de la empresa y la menor
    tensión de AT o MAT del 12.1.1, marcada «deducida del F-100»."""
    caso = perfil_a(SEED)
    red = _red(caso)
    caso['perfil'] = {'empresa': 'empresa A', 'pit': {}}
    cliente, _ = _cliente(tmp_path, caso, normativa=NORMATIVA)
    libro = _libro_f100(tmp_path / 'subidas' / 'F-100.xlsx', red, caso['anios'], area='8')
    fuentes_empresa.registrar(tmp_path / 'ws1', 'pit', libro, periodo='2025-2029')
    datos = cliente.get('/api/pit/areas', params={'workspace_id': 'ws1'}).json()
    assert len(datos['areas']) == 1, datos
    propuesta = datos['areas'][0]
    assert propuesta['codigo'] == '8' and propuesta['nombre'] == 'Área de Demanda 8'
    assert propuesta['origen'].startswith('deducida del F-100') and propuesta['titulares'] == ['empresa A']
    assert sorted(propuesta['set']) == sorted({b['set'] for b in red.de_tipo('barra') if b.get('rol') == 'carga'})
    assert propuesta['tension_min_kv'] == 33.0 and propuesta['huecos'] == []


# ------------------------------------------------------------------ RF-55 (periodo y años)
def test_107_rf55_periodo_y_anios_de_la_norma_sin_escribirlos(tmp_path):
    """107:RF-55 — el periodo aprobado y el siguiente (5.7.6), y los años del siguiente: año 1 = primer año de vigencia
    (nota 3 del F-121), programación 1-5, 8 y 10 (5.9.4) y horizontes de 30 y 10 años (3.14). El diagnóstico sin
    años usa los de la programación."""
    caso = perfil_a(SEED)
    cliente, cola = _cliente(tmp_path, caso, normativa=NORMATIVA)
    r = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1', 'periodo': '2029-2033'})
    assert r.status_code == 200, r.text
    datos = r.json()
    assert [(p['codigo'], p['estado']) for p in datos['periodos']] == [('2025-2029', 'aprobado'),
                                                                      ('2029-2033', 'siguiente')]
    anios = datos['anios']
    assert anios['anio_1'] == 2029 and anios['programacion'] == [2029, 2030, 2031, 2032, 2033, 2036, 2038]
    assert anios['horizonte_demanda'] == [2029, 2058] and anios['horizonte_alternativas'] == [2029, 2038]
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'],
                                                   'libro_red': 'red.xlsx', 'proyeccion': 'proyeccion.json'})
    assert r.status_code == 200, r.text
    assert cola.trabajos[-1]['resultado']['anios'] == [2029, 2030, 2031, 2032, 2033, 2036, 2038]
    assert cola.trabajos[-1]['resultado']['periodo'] == '2029-2033'


# ------------------------------------------------------------------ RF-56 (demanda del F-100)
def test_107_rf56_la_demanda_sale_del_f100_con_la_traza_a_su_celda(tmp_path):
    """107:RF-56 — sin proyección nombrada, el diagnóstico toma las cargas concentradas del F-121 con la traza de cada
    carga a su hoja, fila y columna; un F-100 de otra área se rechaza diciéndolo."""
    caso = perfil_a(SEED)
    red = _red(caso)
    cliente, cola = _cliente(tmp_path, caso)
    (tmp_path / 'ws1' / 'proyeccion.json').unlink()       # ninguna proyección en JSON: la demanda es la del F-100
    libro = _libro_f100(tmp_path / 'subidas' / 'F-100.xlsx', red, caso['anios'])
    fuentes_empresa.registrar(tmp_path / 'ws1', 'pit', libro, periodo='2025-2029')
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios'],
                                                   'libro_red': 'red.xlsx'})
    assert r.status_code == 200, r.text
    demanda = cola.trabajos[-1]['resultado']['demanda']
    assert demanda['origen'] == 'F-100' and demanda['formato'] == 'F-121' and demanda['anios'] == caso['anios']
    assert demanda['ejemplo']['hoja'] == 'F-121' and demanda['ejemplo']['fila'] >= 5 and demanda['ejemplo']['columna']
    traza = json.loads((tmp_path / 'ws1' / demanda['traza_relativa']).read_text(encoding='utf-8'))['traza']
    assert len(traza) == len([b for b in red.de_tipo('barra') if b.get('rol') == 'carga'])
    otro = _libro_f100(tmp_path / 'subidas' / 'F-100-otra.xlsx', red, caso['anios'], area='9')
    fuente = fuentes_empresa.registrar(tmp_path / 'ws1', 'pit', otro, periodo='2025-2029')
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios'],
                                                   'libro_red': 'red.xlsx', 'fuente_f100': fuente.id})
    assert r.status_code == 422 and 'Área de Demanda 9' in r.json()['detail']


def test_114_rf83_t42_la_web_diagnostica_con_la_demanda_del_f100_por_barra(tmp_path, monkeypatch):
    """114:RF-83 (T42) — con el F-100, la ruta del diagnóstico pasa a ``diagnosticar`` la demanda ya armada por barra
    (``CargasF100.por_anio``): cada barra de carga con su P y su Q, sin sumarlas por SET; la respuesta no la lleva."""
    from convertersmartgrid.presentacion.web import rutas_pit

    caso = perfil_a(SEED)
    red = _red(caso)
    cliente, cola = _cliente(tmp_path, caso)
    (tmp_path / 'ws1' / 'proyeccion.json').unlink()
    libro = _libro_f100(tmp_path / 'subidas' / 'F-100.xlsx', red, caso['anios'])
    fuentes_empresa.registrar(tmp_path / 'ws1', 'pit', libro, periodo='2025-2029')
    original, vistas = rutas_pit.diagnosticar, []

    def espia(*a, **kw):
        vistas.append(kw.get('demanda'))
        return original(*a, **kw)

    monkeypatch.setattr(rutas_pit, 'diagnosticar', espia)
    r = cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios'],
                                                   'libro_red': 'red.xlsx'})
    assert r.status_code == 200, r.text
    assert len(vistas) == 1 and vistas[0], 'la ruta no pasó la demanda por barra'
    barras_carga = {b['id'] for b in red.de_tipo('barra') if b.get('rol') == 'carga'}
    assert {b for cargas in vistas[0].values() for b in cargas} == barras_carga
    assert all(len(pq) == 2 for cargas in vistas[0].values() for pq in cargas.values())
    assert '_por_anio' not in cola.trabajos[-1]['resultado']['demanda']


# ------------------------------------------------------------------ RF-57, RF-58 (red y pasos)
def test_107_rf57_rf58_los_pasos_en_el_orden_de_la_norma_con_su_estado(tmp_path):
    """107:RF-57, 107:RF-58 — los pasos del 5.9 en su orden y con su numeral; la red dice lo que falta hasta que hay un
    libro de la red; el diagnóstico pasa a «hecho» al correrlo; los formatos del 5.7 con su título y su plantilla."""
    caso = perfil_a(SEED)
    cliente, _ = _cliente(tmp_path, caso, normativa=NORMATIVA)
    r = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1', 'area': caso['area']})
    assert r.status_code == 200, r.text
    datos = r.json()
    pasos = {p['id']: p for p in datos['pasos']}
    assert [p['id'] for p in datos['pasos']] == ETAPAS
    assert pasos['demanda']['numeral'].startswith('5.9.1') and pasos['programacion']['numeral'] == '5.9.4'
    assert pasos['diagnostico']['cita']['clave'] == 'pit.norma_tarifas.5.9.1'
    assert pasos['red']['estado'] == 'falta' and 'red_area' in pasos['red']['falta']
    assert pasos['demanda']['estado'] == 'falta' and 'F-100' in pasos['demanda']['falta']
    formatos = {f['codigo']: f for f in datos['formatos']}
    assert {'F-001', 'F-101', 'F-121', 'F-124', 'F-401'} <= set(formatos)
    assert formatos['F-101']['transcrito'] and formatos['F-101']['titulo'].startswith('FACTOR DE CARGA')
    assert not any(c.startswith('F-5') for c in formatos)                        # los de la fijación quedan fuera
    fuentes_empresa.registrar(tmp_path / 'ws1', 'red_area', tmp_path / 'ws1' / 'red.xlsx', periodo='2025-2029')
    cliente.post('/api/pit/diagnostico', json={'workspace_id': 'ws1', 'area': caso['area'], 'anios': caso['anios'],
                                               'libro_red': 'red.xlsx', 'proyeccion': 'proyeccion.json'})
    datos = cliente.get('/api/pit/procedimiento', params={'workspace_id': 'ws1', 'area': caso['area']}).json()
    pasos = {p['id']: p for p in datos['pasos']}
    assert pasos['red']['estado'] == 'hecho' and 'libro de la red' in pasos['red']['detalle']
    assert pasos['diagnostico']['estado'] == 'hecho'


# ------------------------------------------------------------------ RF-60 (asistente)
def test_107_rf60_el_corpus_tiene_la_norma_y_la_respuesta_sigue_sus_etapas():
    """107:RF-60 — cada regla de la Norma Tarifas es un trozo del corpus; «¿Cómo se elabora el PIT según la normativa
    vigente?» se responde con las etapas de la secuencia en su orden, cada una con su numeral y su cita verificable."""
    from convertersmartgrid.aplicacion.asistente import corpus_normativo
    from convertersmartgrid.aplicacion.asistente.indice import Fragmento, Indice, responder

    registro = corpus_normativo.biblioteca(REPO)
    trozos = corpus_normativo.trozos(registro)
    fuentes = {f for f, _, _ in trozos}
    for clave in ('pit.norma_tarifas.5.9.1', 'pit.norma_tarifas.5.9.3', 'pit.norma_tarifas.5.9.4', 'pit.plan.secuencia'):
        assert f'normativa:RCD 217-2013-OS/CD#{clave}' in fuentes, clave
    indice = Indice([Fragmento(i, f, t, v) for i, (f, t, v) in enumerate(trozos)])
    r = responder(indice, PREGUNTA, None, repo=REPO, usar_vectores=False)
    assert r['sabe'], r
    texto = r['respuesta']
    nombres = [e['nombre'] for e in registro.regla('pit.plan.secuencia').regla.valor['etapas']]
    posiciones = [texto.find(n) for n in nombres]
    assert -1 not in posiciones and posiciones == sorted(posiciones), texto
    for numeral in ('5.9.1', '5.9.2', '5.9.3', '5.9.4', '5.7.6'):
        assert f'{numeral}' in texto
    fuentes_citadas = [c['fuente'] for c in r['citas']]
    assert 'normativa:RCD 217-2013-OS/CD#pit.norma_tarifas.5.9.1' in fuentes_citadas
    assert all(corpus_normativo.verificar(registro, c['fuente'], c['texto']) for c in r['citas'])


def test_107_rf280_la_ubicacion_del_perfil_llega_al_area_deducida_del_f100(monkeypatch, tmp_path):
    """107:RF-280 — el área deducida del F-100 lleva la ubicación de ``pit.ubicacion``; sin ella, vacía."""
    from convertersmartgrid.adaptadores.pit import procedimiento

    registro = procedimiento.registro_pit(NORMATIVA)
    codigo = procedimiento.catalogo_de_areas(registro)['areas'][0]['codigo']
    libro = {'area': codigo, 'sets': ['SET-1'], 'nombre': 'f100.xlsx', 'filas': 1}
    monkeypatch.setattr(procedimiento, 'libro_f100', lambda raiz: libro)
    for pit, esperada in (({'ubicacion': ' Costa '}, 'costa'), ({}, '')):
        perfil = {'empresa': 'empresa A', 'pit': pit}
        assert procedimiento.propuesta_del_f100(libro, perfil, registro)['ubicacion'] == esperada
        area = procedimiento.area_del_estudio(tmp_path, perfil, registro, codigo)[0]
        assert area.ubicacion == esperada


# ------------------------------------------------------------------ RF-54, RF-56 con un F-100 publicado
@pytest.mark.skipif(not os.environ.get('CSG_PIT_F100'), reason='CSG_PIT_F100: un libro de demanda F-100 publicado')
def test_107_rf54_rf56_un_f100_publicado_da_su_area_y_su_serie(tmp_path):
    """107:RF-54, 107:RF-56 — con un F-100 publicado (fuera de git): su área sale de la cabecera, está en el catálogo,
    y su F-121 trae una serie por barra de 30 años desde el año 1 del periodo (3.14 y nota 3 del F-121)."""
    from convertersmartgrid.adaptadores.pit import procedimiento

    raiz = tmp_path / 'ws'
    raiz.mkdir()
    fuentes_empresa.registrar(raiz, 'pit', Path(os.environ['CSG_PIT_F100']))
    libro = procedimiento.libro_f100(raiz)
    assert libro is not None and not libro.get('error') and libro['filas'] > 0
    registro = procedimiento.registro_pit(NORMATIVA)
    propuesta = procedimiento.propuesta_del_f100(libro, {'empresa': 'empresa A'}, registro)
    assert propuesta is not None and propuesta['oficial'] and propuesta['set']
    anios = procedimiento.anios_del_periodo(registro, '2025-2029')
    assert {anios['anio_1'], anios['anio_1'] + 29} <= set(libro['anios'])

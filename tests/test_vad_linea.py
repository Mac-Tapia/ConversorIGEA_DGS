"""Spec 108, T30 (tramo A) — la línea del VAD de punta a punta desde el caso, por la web (108:RF-26).

Tras la empresa modelo, el armado encadena resultados, PIDE, calidad, explotación, tablas e informes, cada paso con su
estado y su hueco nombrado si el caso no trae su entrada; el Informe Definitivo usa lo que la línea deja. Con el registro
del TdR real y valores sintéticos sacados de sus propias fórmulas: ningún dato de una empresa.
"""
from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from convertersmartgrid.presentacion.web import services

RAIZ = Path(__file__).resolve().parents[1]
TDR = 'rcd-174-2025-os-cd'


@pytest.fixture
def web_vad(tmp_path, monkeypatch):
    import convertersmartgrid.dominio.perfil_empresa as perfil_empresa
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setattr(perfil_empresa, 'cargar_perfil',
                        lambda *a, **k: perfil_empresa.PerfilEmpresa(nombre='Distribuidora Sintética Norte'))
    for nombre, valor in (('CSG_ASISTENTE_DATA', tmp_path / 'asistente'), ('CSG_TWIN_DATA', tmp_path / 'gemelo'),
                          ('CSG_WEB_FRONTEND', tmp_path / 'sin_front'), ('CSG_ML_GPU_LOCK', tmp_path / 'gpu.lock'),
                          ('CSG_NORMATIVA_USUARIO', tmp_path / 'capa_normativa')):
        monkeypatch.setenv(nombre, str(valor))
    monkeypatch.setattr(services, '_asistente_modelos', lambda: (None, None))
    app = create_app(tmp_path / 'web')
    with TestClient(app) as cliente:
        yield cliente, app


def _exige():
    """Lo nuevo de la T30: su ausencia es la falla de la aserción, no un error al importar."""
    import importlib.util
    assert importlib.util.find_spec('convertersmartgrid.adaptadores.vad.linea') is not None, 'falta vad/linea.py (108 T30)'


def _esperar(cliente, trabajo: dict) -> dict:
    limite = time.monotonic() + 180
    while time.monotonic() < limite:
        r = cliente.get(f"/api/jobs/{trabajo['id']}").json()
        if r['status'] in ('done', 'failed', 'cancelled', 'parcial'):
            return r
        time.sleep(0.05)
    pytest.fail('la cola no terminó')


def _resultados_sinteticos(registro) -> dict:
    """Un sistema del primer ámbito del registro, con cada variable de sus fórmulas a 2 (sin dividir por cero)."""
    from convertersmartgrid.aplicacion.vad.formulas import variables
    from convertersmartgrid.aplicacion.vad.resultados_vad import ambitos, conceptos

    ambito = ambitos(registro)[0]
    valores, variantes = {}, {}
    for c in conceptos(registro, ambito):
        try:
            opciones = registro.regla(f'vad.variantes.{c}').regla.valor
        except Exception:  # noqa: BLE001 - un concepto sin variantes
            opciones = None
        clave = f'vad.formula.{c}'
        if opciones:
            variantes[c] = opciones[0]
            clave = f'{clave}.{opciones[0]}'
        valores.update({v: 2.0 for v in variables(str(registro.regla(clave).regla.valor))})
    for v in (registro.regla('vad.ponderacion').regla.valor or {}).values():
        valores.setdefault(v, 2.0)
    return {'ambito': ambito, 'moneda': 'USD', 'valores': valores, 'variantes': variantes}


def _caso(registro, *, estudio=None, extras=None, del_s1=None) -> bytes:
    from convertersmartgrid.aplicacion.vad.costos_explotacion import rubros

    rubro = rubros(registro)[0]
    explotacion = {rubro.clave: [{'descripcion': 'cuadrilla', 'cantidad': 2, 'costo_unitario': 10.0, 'moneda': 'USD',
                                  'fuente': 'dimensionado'}]}
    sistemas = {'S1': {'anexo2': 'a.json', 'resultados': 'r1.json', 'explotacion': 'x1.json', **(del_s1 or {})},
                'S2': {'resultados': 'r2.json'}}
    paquete = io.BytesIO()
    with zipfile.ZipFile(paquete, 'w') as z:
        z.writestr('sistemas.json', json.dumps({'sistemas': sistemas, **({'estudio': estudio} if estudio else {})}))
        z.writestr('a.json', '{}')
        z.writestr('r1.json', json.dumps(_resultados_sinteticos(registro)))
        z.writestr('r2.json', json.dumps(_resultados_sinteticos(registro)))
        z.writestr('x1.json', json.dumps(explotacion))
        for nombre, contenido in (extras or {}).items():
            z.writestr(nombre, json.dumps(contenido))
    return paquete.getvalue()


def _registro():
    from convertersmartgrid.dominio.registro_normativo import cargar_registro
    return cargar_registro(RAIZ / 'config' / 'vad', RAIZ / 'config' / 'normativa')


def _estudio(cliente) -> tuple[str, str]:
    wid = cliente.post('/api/workspaces').json()['id']
    r = cliente.post(f'/api/workspaces/{wid}/vad/estudios', json={'grupo': 1, 'version_tdr': TDR})
    assert r.status_code == 200, r.text
    return wid, r.json()['id']


def test_108_rf26_la_linea_encadena_los_pasos_desde_el_caso_y_nombra_lo_que_falta(web_vad):
    """108:RF-26 (T30) — el armado deja, tras la empresa modelo, el VAD de cada sistema y de la empresa, los costos de
    explotación, el libro de tablas (la 13 con el VAD por sistema) y los informes; el PIDE y la calidad, que el caso no
    trae, quedan «SIN_ENTRADA» con su motivo. El detalle enseña el estado de cada paso y sus salidas."""
    _exige()
    cliente, app = web_vad
    wid, eid = _estudio(cliente)
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar',
                     files=[('files', ('caso.zip', _caso(_registro()), 'application/zip'))])
    assert r.status_code == 202, r.text
    fin = _esperar(cliente, r.json())
    assert fin['status'] == 'done', fin.get('error')
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    pasos = d['linea']['pasos']
    assert d['linea']['terminada'] is True and set(pasos) == {
        'modelo_rural', 'dimensionamiento', 'costo_estandar', 'resultados', 'pide', 'cargos_adicionales',
        'caracterizacion', 'complementos_tdr', 'calidad', 'explotacion', 'coym', 'balance', 'tablas', 'informes',
        'entregables'}
    assert pasos['resultados']['estado'] in ('OK', 'INCOMPLETO') and pasos['resultados']['sistemas'] == 2
    assert pasos['explotacion']['estado'] == 'OK' and pasos['tablas']['estado'] == 'OK'
    assert pasos['informes']['estado'] == 'OK', pasos['informes']
    # Sin la red del espacio ni el sustento del caso, el tramo B (108 T30) también se nombra.
    for p in ('modelo_rural', 'dimensionamiento', 'costo_estandar', 'pide', 'cargos_adicionales', 'caracterizacion',
              'complementos_tdr', 'calidad', 'coym', 'balance'):
        assert pasos[p]['estado'] == 'SIN_ENTRADA' and pasos[p]['motivo'], pasos[p]
    for s in (f'vad/{eid}/tablas_resultados.xlsx', f'vad/{eid}/informe_resultados_relevantes.docx',
              f'vad/{eid}/informe_estudio.docx', f'vad/{eid}/resultados_vad.json'):
        assert s in d['salidas'], s
    from openpyxl import load_workbook
    libro = load_workbook(Path(app.state.store.get(wid).root) / 'vad' / eid / 'tablas_resultados.xlsx')
    hoja = next(h for h in libro.worksheets if str(h['A1'].value or '').startswith('Tabla 13'))
    assert {c.value for c in hoja['A'] if c.value in ('S1', 'S2')} == {'S1', 'S2'}, 'la tabla 13 trae el VAD por sistema'


def test_108_rf26_el_informe_definitivo_usa_lo_que_dejo_la_linea(web_vad):
    """108:RF-26 (T30) — tras la línea, el Informe Definitivo ya tiene el libro de las tablas de resultados: ese documento
    deja de ser un hueco."""
    _exige()
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar',
                     files=[('files', ('caso.zip', _caso(_registro()), 'application/zip'))])
    assert _esperar(cliente, r.json())['status'] == 'done'
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/informe-definitivo')
    assert r.status_code == 202, r.text
    fin = _esperar(cliente, r.json())
    assert fin['status'] == 'done', fin.get('error')
    assert not any('sin el libro de las tablas de resultados' in h for h in fin['result']['huecos']), fin['result']['huecos']


def test_108_rf26_cada_documento_escrito_del_informe_definitivo_se_descarga(web_vad):
    """108:RF-26 (T30) — cada documento escrito del Informe Definitivo se descarga por la ruta de ficheros que usa el
    panel. El recorrido en navegador real (frontend/test/e2e/f06_vad_linea.e2e.mjs) vio un 404: el VAD escribe en la
    raíz del espacio y la ruta solo miraba «salida/»."""
    _exige()
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar',
                     files=[('files', ('caso.zip', _caso(_registro()), 'application/zip'))])
    assert _esperar(cliente, r.json())['status'] == 'done'
    assert _esperar(cliente, cliente.post(f'/api/workspaces/{wid}/vad/{eid}/informe-definitivo').json())['status'] == 'done'
    docs = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()['informe_definitivo']['documentos']
    escritos = [d['ruta_relativa'] for d in docs if d.get('ruta_relativa')]
    assert escritos, docs
    for rel in escritos:
        r = cliente.get(f'/api/workspaces/{wid}/files/{rel}', params={'download': '1'})
        assert r.status_code == 200 and r.content, f'{rel}: {r.status_code}'


def test_108_rf26_una_entrada_del_estudio_que_no_existe_o_mal_nombrada_se_rechaza_antes(web_vad):
    """108:RF-26 (T30) — «estudio» con un paso que no es del estudio, o que nombra un fichero que no viene, da 422 antes de
    encolar."""
    _exige()
    cliente, _app = web_vad
    wid, eid = _estudio(cliente)
    ruta = f'/api/workspaces/{wid}/vad/{eid}/armar'
    for estudio, esperado in (({'otro': 'p.json'}, 'otro'), ({'pide': 'no_viene.json'}, 'no_viene.json')):
        r = cliente.post(ruta, files=[('files', ('caso.zip', _caso(_registro(), estudio=estudio), 'application/zip'))])
        assert r.status_code == 422 and esperado in r.json()['detail'], r.text


def test_108_rf95_la_linea_calcula_los_cargos_adicionales_y_los_lleva_al_informe(web_vad):
    """108:RF-95 (T75) — con «estudio.cargos_adicionales» la línea calcula la innovación, el plan SMI y el factor de
    reajuste por calidad, deja su fichero y sus cifras en el apartado del VAD adicional por proyectos; el detalle del
    procedimiento deja de nombrar esos rubros como pendientes. Hasta el 2026-12-08 la etapa III los nombraba siempre."""
    _exige()
    cliente, app = web_vad
    wid, eid = _estudio(cliente)
    proteccion, operacion = ('Equipamiento de protección, seccionamiento y maniobra MT.',
                             'Operación de equipamiento de protección, seccionamiento y maniobra MT.')
    memoria = {'descripcion': 'd', 'antecedentes': 'a', 'ventajas': 'v', 'impacto_eficiencia': 'i',
               'costos_implementacion_oym': 'c', 'tir': 0.2, 'van': 10.0, 'periodo_retorno': 3, 'cronograma': 'año 1'}
    cargos = {'contrato': 'cargos_adicionales_vad_v1', 'moneda': 'USD', 'ambito_fonafe': False,
              'innovacion': {'ingresos_anio_anterior': 1.0e7, 'pot0': {'MT': 5.0e4}, 'proyectos': [
                  {'id': 'P1', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': memoria,
                   'inversion': [4.0e4, 0, 0, 0], 'oym': [1.0e3] * 4}]},
              'smi': {'zonas': [{'codigo': 'Z1', 'nombre': 'Z1', 'sed': ['S-1'], 'medidores_por_anio': [100],
                                 'cuadro4': {'Medidores': 2.0e4}, 'cuadro5': {'OyM': 5.0e2},
                                 'cuadro6': {'Pérdidas': 4.0e3}}]},
              'reajuste_calidad': {'sistemas': [{
                  'sistema': 'S1', 'saifi_real': 10.0, 'saidi_real': 20.0,
                  'objetivos': [{'saifi': 9.0, 'saidi': 19.0}] * 3 + [{'saifi': 8.0, 'saidi': 15.0}],
                  'inversion': {proteccion: 1.0e5}, 'coym': {operacion: 5.0e3}, 'remuneracion_vadmt_anual': 1.0e6}]}}
    caso = _caso(_registro(), estudio={'cargos_adicionales': 'cargos.json'}, extras={'cargos.json': cargos})
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar', files=[('files', ('caso.zip', caso, 'application/zip'))])
    assert r.status_code == 202, r.text
    assert _esperar(cliente, r.json())['status'] == 'done'
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    paso = d['linea']['pasos']['cargos_adicionales']
    assert paso['estado'] == 'OK' and all(v['calculado'] for v in paso['rubros'].values()), paso
    carpeta = Path(app.state.store.get(wid).root) / 'vad' / eid
    guardado = json.loads((carpeta / 'cargos_adicionales.json').read_text(encoding='utf-8'))
    assert guardado['reajuste_calidad']['resultado']['sistemas']['S1']['factor'] > 1
    contenido = json.loads((carpeta / 'contenido_informes.json').read_text(encoding='utf-8'))
    nombres = [c['nombre'] for c in contenido['resultados']['12']]
    assert any('innovación' in n for n in nombres) and any('SMI' in n for n in nombres)
    assert any('Factor de reajuste' in n for n in nombres), nombres
    from convertersmartgrid.aplicacion.vad.procedimiento import _falta_de_etapa_iii
    assert not any('SMI' in f or 'reajuste' in f or 'innovación' in f for f in _falta_de_etapa_iii(d['linea']))


def test_108_rf145_la_linea_arma_las_partes_de_los_tdr_y_llena_los_capitulos_5_a_8(web_vad):
    """108:RF-145 (T75 a T77) — con «estudio.cargos_adicionales» y «estudio.complementos_tdr» la línea deja
    ``complementos_tdr.json`` con cada parte (calculada o con su hueco) y la cita de cada unidad, y el Informe del
    Estudio ya no sale vacío en los capítulos 5 (reajuste y su devolución), 6 (innovación), 7 (SMI) y 8 (FONAFE). Hasta
    el 2026-12-08 la línea lo escribía con contenido vacío."""
    _exige()
    cliente, app = web_vad
    wid, eid = _estudio(cliente)
    memoria = {'descripcion': 'd', 'antecedentes': 'a', 'ventajas': 'v', 'impacto_eficiencia': 'i',
               'costos_implementacion_oym': 'c', 'tir': 0.2, 'van': 10.0, 'periodo_retorno': 3, 'cronograma': 'año 1'}
    cargos = {'contrato': 'cargos_adicionales_vad_v1', 'moneda': 'USD', 'ambito_fonafe': False,
              'innovacion': {'ingresos_anio_anterior': 1.0e7, 'pot0': {'MT': 5.0e4}, 'proyectos': [
                  {'id': 'P1', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': memoria,
                   'inversion': [4.0e4, 0, 0, 0], 'oym': [1.0e3] * 4}]},
              'smi': {'zonas': [{'codigo': 'Z1', 'nombre': 'Z1', 'sed': ['S-1'], 'medidores_por_anio': [100],
                                 'cuadro4': {'Medidores': 2.0e4}, 'cuadro5': {'OyM': 5.0e2},
                                 'cuadro6': {'Pérdidas': 4.0e3}}]},
              'reajuste_calidad': {'sistemas': [{
                  'sistema': 'S1', 'saifi_real': 10.0, 'saidi_real': 20.0,
                  'objetivos': [{'saifi': 9.0, 'saidi': 19.0}] * 3 + [{'saifi': 8.0, 'saidi': 15.0}],
                  'inversion': {'Equipamiento de protección, seccionamiento y maniobra MT.': 1.0e5},
                  'coym': {'Operación de equipamiento de protección, seccionamiento y maniobra MT.': 5.0e3},
                  'remuneracion_vadmt_anual': 1.0e6}]}}
    complementos = {
        'seguimiento_calidad': {'sistemas': [{'sistema': 'S1', 'otorgado': [100.0] * 4,
                                              'objetivos': [{'saifi': 5, 'saidi': 10}] * 4,
                                              'reales': [{'saifi': 5, 'saidi': 10}] * 2 + [{'saifi': 5, 'saidi': 12}]}]},
        'tablas_adicionales': {'fonafe': {'MT': {'vnr_base': 1000.0, 'coym_base': 9.0, 'inversion': [100.0],
                                                 'coym': [10.0], 'pdm': [5.0]}}}}
    caso = _caso(_registro(), estudio={'cargos_adicionales': 'cargos.json', 'complementos_tdr': 'complementos.json'},
                 extras={'cargos.json': cargos, 'complementos.json': complementos})
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar', files=[('files', ('caso.zip', caso, 'application/zip'))])
    assert r.status_code == 202, r.text
    assert _esperar(cliente, r.json())['status'] == 'done'
    d = cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()
    paso = d['linea']['pasos'].get('complementos_tdr')
    assert paso and paso['estado'] == 'PARCIAL', paso
    assert 'seguimiento_calidad' in paso['calculadas'] and 'zonificacion' in paso['huecos']
    assert 'VAD adicional' in paso['huecos']['tablas_adicionales'], 'sin el VAD adicional se dice, y el FONAFE sigue'
    carpeta = Path(app.state.store.get(wid).root) / 'vad' / eid
    partes = json.loads((carpeta / 'complementos_tdr.json').read_text(encoding='utf-8'))
    assert partes['seguimiento_calidad']['resultado']['sistemas']['S1']['estado'] == 'incumple'
    assert all(partes['seguimiento_calidad']['citas'].values())
    estudio = json.loads((carpeta / 'contenido_informes.json').read_text(encoding='utf-8'))['estudio']
    assert {'5', '6', '7', '8'} <= set(estudio), sorted(estudio)
    assert any('Devolución' in c['nombre'] for c in estudio['5']) and any('VADMT' in c['nombre'] for c in estudio['8'])


# ------------------------------------------------------------------------------- enganches de los módulos del VAD
def _armar(cliente, caso: bytes) -> tuple[str, str, dict]:
    """Arma el caso por la ruta de la web y devuelve el espacio, el estudio y su detalle."""
    wid, eid = _estudio(cliente)
    r = cliente.post(f'/api/workspaces/{wid}/vad/{eid}/armar', files=[('files', ('caso.zip', caso, 'application/zip'))])
    assert r.status_code == 202, r.text
    fin = _esperar(cliente, r.json())
    assert fin['status'] == 'done', fin.get('error')
    return wid, eid, cliente.get(f'/api/workspaces/{wid}/vad/{eid}').json()


def _formato(id_formato: str):
    from convertersmartgrid.aplicacion.vad.anexo2 import cargar_formatos
    return cargar_formatos(RAIZ / 'config' / 'vad' / 'anexo2_formatos.json').formato(id_formato)


def _filas_vi(semilla: int) -> dict[str, float]:
    """Las filas de dato del A-VI (las que no tienen fórmula) con valores sorteados."""
    import random
    rnd = random.Random(semilla)
    return {f.id: round(rnd.uniform(10, 1e3), 3) for f in _formato('A-VI').filas
            if f.tipo != 'grupo' and not f.formula}


def test_108_rf11_la_linea_escribe_los_formatos_a_y_b_los_mapas_y_el_manifiesto(web_vad):
    """108:RF-11, 108:RF-9, 108:RF-13 — al cerrar la línea, el paso «entregables» escribe los Formatos A (de las tablas
    del anexo 2 del sistema) y B (de las de la empresa modelo) con sus fórmulas, los mapas del Anexo 9 y el manifiesto
    de fuentes con sus huellas; el detalle trae su índice y cada fichero se descarga por la ruta de ficheros del
    espacio. Hasta el 2026-12-09 el módulo de los entregables solo lo llamaban sus pruebas."""
    _exige()
    cliente, app = web_vad
    vi = _formato('A-VI')
    col = vi.columnas[0].id
    tablas = {'A-VI': {'filas': {k: {col: v} for k, v in _filas_vi(3).items()}}}
    entregables = {'fuentes_formatos': {'A-VI': 'balance sintético'}, 'crs_origen': 'EPSG:32719',
                   'capas': {'Suministro': [{'propiedades': {'Cod': 'S0001'},
                                             'geometria': {'type': 'Point', 'coordinates': [300_100.0, 8_500_100.0]}}]},
                   'fuentes': {'explotacion': {'ruta': 'x1.json', 'version': 'v1', 'regla': 'vad.anexo9.entidades'}}}
    caso = _caso(_registro(), estudio={'entregables': 'entregables.json'},
                 del_s1={'anexo2': 'tablas_a.json', 'anexo2_modelo': 'tablas_b.json'},
                 extras={'tablas_a.json': tablas, 'tablas_b.json': tablas, 'entregables.json': entregables})
    wid, eid, d = _armar(cliente, caso)
    paso = d['linea']['pasos']['entregables']
    assert paso['estado'] in ('OK', 'INCOMPLETO') and set(paso['partes']) == {'formatos', 'mapas', 'manifiesto'}, paso
    assert all(e in ('OK', 'INCOMPLETO') for e in paso['partes'].values()), paso
    indice = d['entregables']
    assert indice and set(indice['formatos']['libros']) == {'formatos_A_S1.xlsx', 'formatos_B_S1.xlsx'}, indice
    for libro in indice['formatos']['libros'].values():
        assert libro['problemas'] == [], libro['problemas']
    carpeta = f'vad/{eid}/entregables'
    for rel in (f'{carpeta}/formatos_A_S1.xlsx', f'{carpeta}/formatos_B_S1.xlsx', f'{carpeta}/mapas/Suministro.geojson',
                f'{carpeta}/manifiesto_fuentes.json', f'{carpeta}/entregables.json'):
        assert rel in d['salidas'], rel
        r = cliente.get(f'/api/workspaces/{wid}/files/{rel}', params={'download': '1'})
        assert r.status_code == 200 and r.content, f'{rel}: {r.status_code}'
    from openpyxl import load_workbook
    raiz = Path(app.state.store.get(wid).root)
    wb = load_workbook(raiz / carpeta / 'formatos_B_S1.xlsx')
    assert 'B-VI' in wb.sheetnames and wb['B-VI']['A3'].value == 'Datos: balance sintético'
    fila16 = next(c.row for c in wb['B-VI']['A'] if c.value == '(16)')
    assert str(wb['B-VI'].cell(fila16, 4).value).startswith('='), 'la fila (16) del A-VI va con su fórmula'
    manifiesto = json.loads((raiz / carpeta / 'manifiesto_fuentes.json').read_text(encoding='utf-8'))
    assert [f['nombre'] for f in manifiesto['fuentes']] == ['explotacion'] and len(manifiesto['fuentes'][0]['sha256']) == 64


def test_108_rf4_la_linea_caracteriza_la_carga_desde_la_medicion_de_15_min(web_vad):
    """108:RF-4 (T4) — con «estudio.caracterizacion» la línea calcula los factores básicos del Anexo 4 antes de las
    partes de los TdR: el factor de carga de cada elemento sale en forma cerrada de su escalón. Hasta el 2026-12-09
    ``caracterizar`` solo lo llamaban sus pruebas."""
    _exige()
    from datetime import datetime, timedelta
    cliente, app = web_vad
    dia = datetime(2031, 3, 4)  # noqa: DTZ001 - la medición del conversor va en hora local, sin zona

    def escalon(base, pico, desde, hasta):
        return [{'fecha': (dia + timedelta(minutes=15 * k)).isoformat(),
                 'kw': pico if desde <= (dia + timedelta(minutes=15 * k)).hour < hasta else base, 'kvar': 0.0}
                for k in range(96)]
    medicion = {'clasificacion': {'sed-a': 'MT', 'sed-b': 'MT'},
                'registros': {'sed-a': escalon(20.0, 120.0, 18, 20), 'sed-b': escalon(10.0, 80.0, 20, 23)}}
    caso = _caso(_registro(), estudio={'caracterizacion': 'medicion.json'}, extras={'medicion.json': medicion})
    wid, eid, d = _armar(cliente, caso)
    paso = d['linea']['pasos']['caracterizacion']
    assert paso['estado'] in ('OK', 'INCOMPLETO') and paso['elementos'] == 2 and paso['grupos'] == ['MT'], paso
    assert list(d['linea']['pasos']).index('caracterizacion') < list(d['linea']['pasos']).index('complementos_tdr')
    car = json.loads((Path(app.state.store.get(wid).root) / 'vad' / eid / 'caracterizacion_anexo4.json')
                     .read_text(encoding='utf-8'))
    assert car['por_elemento']['sed-a']['factor_carga'] == pytest.approx((2 * 120 + 22 * 20) / (24 * 120))


def test_108_rf8_la_linea_calcula_el_coym_tecnico_del_anexo7_y_lo_lleva_al_informe(web_vad):
    """108:RF-8, 108:RF-9, 108:RF-13 — con «estudio.coym» la línea multiplica las cantidades adaptadas por los costos
    unitarios estándar del Anexo 7, deja su fichero con la vigencia del TdR y la cifra en el apartado de los costos
    estándar de operación y mantenimiento. Sin costos unitarios, el paso queda «sin entrada» y la línea sigue."""
    _exige()
    cliente, app = web_vad
    coym = {'unitarios': {'Red de media tensión aérea': {'valor': 100.0, 'unidad': 'S/ /km', 'moneda': 'PEN',
                                                         'fuente': 'estudio sintético'}},
            'cantidades': {'S1': [{'componente': 'Red de media tensión aérea', 'valor': 12.5, 'unidad': 'km',
                                   'etapa': 'MT'}]}}
    caso = _caso(_registro(), estudio={'coym': 'coym.json'}, extras={'coym.json': coym})
    wid, eid, d = _armar(cliente, caso)
    paso = d['linea']['pasos']['coym']
    assert paso['estado'] in ('OK', 'INCOMPLETO') and paso['totales'] == {'PEN': pytest.approx(1250.0)}, paso
    assert paso['vigencia'].startswith('para el VAD'), paso['vigencia']
    carpeta = Path(app.state.store.get(wid).root) / 'vad' / eid
    contenido = json.loads((carpeta / 'contenido_informes.json').read_text(encoding='utf-8'))['resultados']
    assert any(c['nombre'] == 'COyM técnico de mantenimiento' and c['valor'] == 1250.0 for c in contenido['5'])
    sin = _caso(_registro(), estudio={'coym': 'coym.json'}, extras={'coym.json': {'unitarios': {}}})
    _wid, _eid, d = _armar(cliente, sin)
    assert d['linea']['pasos']['coym']['estado'] == 'SIN_ENTRADA' and d['linea']['terminada'] is True


def test_108_rf8_la_linea_cierra_el_balance_real_y_el_adaptado_del_a_vi(web_vad):
    """108:RF-8, 108:RF-9, 108:RF-13 — con «estudio.balance» la línea calcula el balance de la red real y el adaptado,
    que solo cambia las pérdidas por las estándar; deja ``balance.json`` y las pérdidas en los apartados del balance y
    de las pérdidas estándar del Informe de Resultados Relevantes. Hasta el 2026-12-09 solo lo llamaban sus pruebas."""
    _exige()
    cliente, app = web_vad
    real = {'S1': {'energia_mwh': _filas_vi(5), 'potencia_kw': _filas_vi(6)}}
    estandar = {'S1': {m: {f: real['S1'][m][f] * 0.9 for f in ('(18)', '(19)', '(29)', '(30)')}
                       for m in ('energia_mwh', 'potencia_kw')}}
    balance = {'real': real, 'estandar': estandar, 'maximas_medidas': {'S1': 1000.0}}
    caso = _caso(_registro(), estudio={'balance': 'balance.json'}, extras={'balance.json': balance})
    wid, eid, d = _armar(cliente, caso)
    paso = d['linea']['pasos']['balance']
    assert paso['estado'] in ('OK', 'INCOMPLETO') and paso['sistemas'] == ['S1'] and paso['adaptado'] is True, paso
    carpeta = Path(app.state.store.get(wid).root) / 'vad' / eid
    datos = json.loads((carpeta / 'balance.json').read_text(encoding='utf-8'))
    filas_real = datos['real']['sistemas']['S1']['filas']['energia_mwh']
    filas_adapt = datos['adaptado']['sistemas']['S1']['filas']['energia_mwh']
    assert filas_adapt['(18)'] == pytest.approx(filas_real['(18)'] * 0.9)
    assert filas_adapt['(11)'] == filas_real['(11)'], 'el adaptado no cambia lo que no son pérdidas'
    contenido = json.loads((carpeta / 'contenido_informes.json').read_text(encoding='utf-8'))['resultados']
    assert any('Pérdidas totales en energía, S1' == c['nombre'] for c in contenido['3']), contenido.get('3')
    assert any('Pérdidas estándar totales en energía, S1' == c['nombre'] for c in contenido['6']), contenido.get('6')

def _libro_inputs(ruta, hojas):
    """Un libro «Inputs VAD» sintético: cada hoja con filas de título, la cabecera y una fila por sistema."""
    import openpyxl
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, (cabecera, filas, *titulo) in hojas.items():
        h = wb.create_sheet(nombre)
        h.append(titulo[0] if titulo else ['Inputs'])
        h.append([None, *cabecera])
        for f in filas:
            h.append([None, *f])
    wb.save(ruta)
    return ruta


def test_108_rf152_las_variables_por_sistema_del_vigente_y_el_vnr_del_espacio(tmp_path):
    """108:RF-152 — caso real del 2026-12-09: el caso armado desde el espacio no traía los «resultados» de ningún
    sistema y el VAD salía «sin entrada». La anualidad del VNR sale del VNR por nivel del estudio del espacio, con el
    VNR no eléctrico del vigente repartido por el VNR eléctrico y el FRC del registro; el COyM, el mercado y el cargo
    fijo, de los libros del vigente, leídos por su cabecera. Un sistema sin VNR por nivel no tiene anualidad: su VAD
    queda como hueco y su cargo fijo, que no la necesita, sale."""
    from convertersmartgrid.adaptadores.vad.costos import factores_anualidad
    from convertersmartgrid.adaptadores.vad.linea import resultados_del_vigente
    from convertersmartgrid.aplicacion.vad.resultados_vad import DatosSistema, calcular_vad

    registro = _registro()
    demanda = _libro_inputs(tmp_path / 'demanda.xlsx', {'Demanda': (
        ['SISTEMA ELECTRICO', 'kW MT', 'kW BT'], [['SE0001_Norte', 1000.0, 400.0], ['SE0002_Sur', 500.0, 200.0]])})
    opex = _libro_inputs(tmp_path / 'opex.xlsx', {
        'Opex': (['SISTEMA ELECTRICO', 'MT', 'BT', 'SED'], [['SE0001_Norte', 30.0, 20.0, 10.0],
                                                            ['SE0002_SER_Sur', 15.0, 10.0, 5.0]],
                 # Arriba, la tabla de totales del vigente: «SISTEMA ELECTRICO», MT, BT y SED sin ningún sistema.
                 ['Opex', None, None, None, 'SISTEMA ELECTRICO', 'MT', 'BT', 'SED']),
        'VNR_NE': (['SISTEMA ELECTRICO', 'TOTAL - VNR NE'], [['SE0001_Norte', 600.0], ['SE0002_SER_Sur', 60.0]]),
        'CF': (['SISTEMA ELECTRICO', 'CFE', 'CFS', 'CFH', 'CFEAP', 'CCSP', 'CFHCO'],
               [['SE0001_Norte', 900.0, 90.0, 10.0, 0, None, None], ['SE0002_SER_Sur', 100.0, 0, 0, 0, 0, 0]]),
        'Clientes': (['SISTEMA ELECTRICO', 'CFE', 'CFS', 'CFH', 'CFEAP', 'CCSP', 'CFHCO'],
                     [['SE0001_Norte', 90.0, 9.0, 1.0, 0, 0, 0], ['SE0002_SER_Sur', 10.0, 0, 0, 0, 0, 0]])})
    caso = tmp_path / 'caso'
    caso.mkdir()
    (caso / 'inventario_SE0001.json').write_text(json.dumps(
        {'sistema': 'SE0001', 'sector_tipico': '2', 'vnr': 6000.0,
         'vnr_por_nivel': {'MT': 3000.0, 'SED': 1000.0, 'BT': 2000.0}}), 'utf-8')
    (caso / 'sistemas.json').write_text(json.dumps(
        {'sistemas': {'SE0001': {'inventario_vnr': 'inventario_SE0001.json'}, 'SE0002': {}}, 'origen': 'espacio'}),
        'utf-8')
    huecos = resultados_del_vigente(caso, {'demanda': demanda, 'opex': opex}, registro)
    _vida, frc, _ = factores_anualidad(registro, None)
    r1 = json.loads((caso / 'resultados_SE0001.json').read_text(encoding='utf-8'))
    # El no eléctrico (600) se reparte por el eléctrico (6000): el 50 % a la MT, como el vigente.
    assert r1['valores']['aVNRMT'] == pytest.approx((3000.0 + 300.0) * frc)
    assert r1['valores']['aVNRSED'] == pytest.approx((1000.0 + 100.0) * frc)
    assert r1['valores']['OyMMT'] == 30.0 and r1['valores']['MWBT'] == 400.0
    assert r1['valores']['CCCL'] == 1000.0 and r1['valores']['NCL'] == 100.0 and huecos['SE0001'] == []
    assert any('sin el VNR por nivel' in h for h in huecos['SE0002'])
    pasos = json.loads((caso / 'sistemas.json').read_text(encoding='utf-8'))['sistemas']
    assert pasos['SE0002']['resultados'] == 'resultados_SE0002.json'
    datos = [DatosSistema(s, d['ambito'], d['moneda'], d['valores']) for s, d in
             ((s, json.loads((caso / f'resultados_{s}.json').read_text(encoding='utf-8'))) for s in ('SE0001', 'SE0002'))]
    vad = calcular_vad(registro, datos)
    s1, s2 = vad.sistemas
    assert s1.valor('VADMT').valor == pytest.approx(((3300.0 * frc) + 30.0) / 1000.0)
    assert s2.valor('VADMT').hueco and s2.valor('CF').valor == pytest.approx(10.0)
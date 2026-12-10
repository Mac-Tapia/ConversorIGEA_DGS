"""108 T28 (108:RF-23, 108:RF-24): el estudio VNR desde la web (Guía del VNR, RCD 232-2017-OS/CD). El inventario es un canonical.json sintético
y el lector del SICODI se sustituye por una tabla sintética: el libro real no entra en la suite."""
import json
from dataclasses import dataclass

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from convertersmartgrid.adaptadores.entrada.vnr.models.canonical import (CanonicalModel, Load, Node, Section,
                                                                         Transformer)


@dataclass(frozen=True)
class _Costo:
    componentes: dict


@dataclass(frozen=True)
class _Fuente:
    huella: str = 'f' * 64


class _Tabla:
    def __init__(self):
        self.filas = {('XX', 'D', 'C', 'ST2'): _Costo({'total': 1.0})}
        self.fuente = _Fuente()

    def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
        return _Costo({'total': 10_000.0}), ''


def _canonical() -> bytes:
    m = CanonicalModel()
    m.nodes += [Node('N1', 300_100, 8_600_100, 10.0), Node('N2', 300_600, 8_600_100, 10.0),
                Node('S1', 300_600, 8_600_100, 0.22)]
    m.transformers.append(Transformer('SED1', 'S1', hv_kv=10.0, lv_kv=0.22, sn_kva=250.0))
    m.loads.append(Load('C1', 'S1', kw=200.0))
    m.sections.append(Section('MT1', 'N1', 'N2', conductor_code='CP05003D', nominal_kv=10.0, length_m=500.0,
                              geometry=[[300_100, 8_600_100], [300_600, 8_600_100]]))
    return json.dumps(m.to_dict()).encode()


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    from convertersmartgrid.aplicacion import costos_fuentes
    from convertersmartgrid.presentacion.web.jobs import Job, JobContext
    from convertersmartgrid.presentacion.web.vnr_api import registrar_rutas_vnr
    from convertersmartgrid.presentacion.web.workspace import WorkspaceStore

    # La copia de leer_sicodi que vad.costos toma al importarse no debe ser la falsa de esta prueba: si vad.costos se
    # importara por primera vez con el parche activo, las pruebas siguientes (test_vad_linea_b) leerían una tabla falsa.
    import convertersmartgrid.adaptadores.vad.costos  # noqa: F401
    monkeypatch.setattr(costos_fuentes, 'leer_sicodi', lambda *a, **k: _Tabla())
    ws = WorkspaceStore(tmp_path / 'web').create()

    def submit(w, kind, title, fn, *, lane='conversion'):
        job = Job(kind, title, w.id, lane, fn)
        job.result, job.status = fn(JobContext(job, lambda *a: None)), 'done'
        return job.public()

    def guardar(destino, subida):
        destino.write_bytes(subida.file.read())

    app = FastAPI()
    registrar_rutas_vnr(app, ws_or_404=lambda wid: ws, submit=submit, guardar_subida=guardar)
    with TestClient(app) as c:
        yield c, ws


DATOS = {'sector': 'urbano_alta', 'sector_sicodi': 'ST2', 'resolucion': 'RR VAD 2023-2027', 'anio': '2023',
         'moneda': 'PEN'}


def test_108_t28_web_lanza_el_estudio_y_deja_resultado_y_libro_de_formatos(cliente):
    c, ws = cliente
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    assert c.get(base).json() == {}
    r = c.post(base, data=DATOS, files=[('canonical', ('canonical.json', _canonical(), 'application/json')),
                                        ('sicodi', ('sicodi.xlsx', b'PK', 'application/octet-stream'))])
    assert r.status_code == 202
    res = c.get(base).json()
    assert res['completo'] and res['vnr_total'] > 0 and res['moneda'] == 'PEN' and res['huella_sicodi'] == 'f' * 64
    assert res['zonas_mt'] == {'Alta 1': 1} and res['seds'][0]['tipo'] == 'Compacta Pedestal 3ø'
    assert res['formula'].startswith('VNR = MIE * CEIE + MINE * CINE')
    assert (ws.out_dir / res['libro']).is_file() and res['libro'] == 'vnr/formatos_vnr.xlsx'
    assert 'anualidad' in res['anualidad_vnr_real'] or 'error' in res['anualidad_vnr_real']


@pytest.mark.parametrize('cambio, ficheros, texto', [
    ({'sector': 'urbano'}, None, 'Sector típico'),
    ({'moneda': ' '}, None, 'moneda'),
    ({}, [('canonical', ('inv.csv', b'x', 'text/csv')), ('sicodi', ('s.xlsx', b'PK', 'x'))], 'canonical.json'),
    ({}, [('canonical', ('c.json', b'{}', 'x')), ('sicodi', ('s.pdf', b'%PDF', 'x'))], 'SICODI')])
def test_108_t28_web_rechaza_lo_que_no_es_un_estudio_vnr(cliente, cambio, ficheros, texto):
    c, ws = cliente
    ficheros = ficheros or [('canonical', ('c.json', b'{}', 'x')), ('sicodi', ('s.xlsx', b'PK', 'x'))]
    r = c.post(f'/api/workspaces/{ws.id}/vnr/estudio', data={**DATOS, **cambio}, files=ficheros)
    assert r.status_code == 400 and texto in r.json()['detail']


def test_109_rf24_el_estudio_vnr_toma_la_red_del_espacio_y_el_sicodi_de_la_empresa(cliente, tmp_path):
    """109:RF-25 y RF-26 — sin subir nada: el inventario es la red que dejó la carga del espacio (el mismo conversor) y el
    SICODI es el libro vigente de la empresa. Sin red cargada ni SICODI, el error dice qué falta y dónde se carga."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    c, ws = cliente
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    r = c.post(base, data=DATOS)
    assert r.status_code == 400 and 'red VNR-GIS' in r.json()['detail']
    fe.guardar_red(ws.root, fuente='vnr', empresa='EMPA', alimentadores=['AL1'], canonical=json.loads(_canonical()))
    r = c.post(base, data=DATOS)
    assert r.status_code == 400 and 'sicodi' in r.json()['detail']
    libro = tmp_path / 'SICODI.xlsx'
    libro.write_bytes(b'PK')
    fe.registrar(ws.root, 'sicodi', libro, periodo='RR VAD 2023-2027')
    r = c.post(base, data=DATOS)
    assert r.status_code == 202 and c.get(base).json()['completo']


# ------------------------------------------------------------------ 108:RF-61 a RF-68: el procedimiento de la Guía
def _con_sector(sector: str) -> bytes:
    datos = json.loads(_canonical())
    datos.setdefault('metadata', {})['estructura_fuente'] = {'AL1': {'sistema_codigo': 'S1', 'sector': sector}}
    return json.dumps(datos).encode()


def _espacio_listo(ws, tmp_path, canonical: bytes | None = None, periodo='RR VAD 2023-2027'):
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    fe.guardar_red(ws.root, fuente='vnr', empresa='EMPA', alimentadores=['AL1'],
                   canonical=json.loads(canonical or _canonical()))
    libro = tmp_path / 'SICODI.xlsx'
    libro.write_bytes(b'PK')
    fe.registrar(ws.root, 'sicodi', libro, periodo=periodo)


def test_108_rf158_rf159_la_web_lista_lo_sin_costo_en_el_sicodi_y_el_operador_carga_su_costo(cliente, tmp_path,
                                                                                              monkeypatch):
    """108:RF-158 — la partida sin costo en el SICODI vigente no detiene el estudio: el VNR total sale con ella declarada,
    listada en el resultado y en el libro. 108:RF-159 — el operador carga su costo con su sustento (Guía art. 16.3) desde
    la web; el estudio siguiente lo usa y lo anota, y el total ya no lleva partidas declaradas."""
    from openpyxl import load_workbook
    from convertersmartgrid.aplicacion import costos_fuentes

    class _SinSed(_Tabla):
        def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
            return (None, '') if codigo.startswith('SP') else super().resolver(codigo, tension, estructura, sector)

    monkeypatch.setattr(costos_fuentes, 'leer_sicodi', lambda *a, **k: _SinSed())
    c, ws = cliente
    _espacio_listo(ws, tmp_path)
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    assert c.post(base, data=DATOS).status_code == 202
    res = c.get(base).json()
    (sin,) = res['sin_costo_sicodi']
    assert sin['codigo'].startswith('SP') and sin['sector'] == 'ST2' and 'art. 16.3' in sin['motivo']
    assert res['completo'] is False and res['vnr_total'] == pytest.approx(res['vnr_ie'])
    assert res['vnr_total_declarado'] is True
    libro = load_workbook(ws.out_dir / res['libro'])
    hoja = libro['Sin costo SICODI']
    assert any(sin['codigo'] == x.value for x in hoja['A'])
    costos = f'/api/workspaces/{ws.id}/vnr/costos_empresa'
    malo = c.post(costos, json={'costos': [{**{k: sin[k] for k in ('codigo', 'tension', 'secundario', 'sector')},
                                            'costo': 7_000.0, 'fuente': ''}]})
    assert malo.status_code == 400 and 'sustento' in malo.json()['detail']
    r = c.post(costos, json={'costos': [{**{k: sin[k] for k in ('codigo', 'tension', 'secundario', 'sector')},
                                         'costo': 7_000.0, 'fuente': 'factura F001-9'}]})
    assert r.status_code == 200 and c.get(costos).json()['costos'][0]['fuente'] == 'factura F001-9'
    assert c.post(base, data=DATOS).status_code == 202
    nuevo = c.get(base).json()
    assert nuevo.get('sin_costo_sicodi', []) == [] and nuevo['completo'] is True
    assert nuevo['vnr_total'] == pytest.approx(res['vnr_total'] + 7_000.0 * sin['cantidad'])
    assert not nuevo.get('vnr_total_declarado')


def test_108_rf62_rf63_sin_anio_resolucion_ni_sector_a_mano(cliente, tmp_path):
    """108:RF-62, RF-63 — el año sale del año de remisión (corte al 31-12 anterior), la resolución de la fuente SICODI
    registrada, el sector del SICODI del inventario y, en el segundo estudio, la moneda del primero."""
    c, ws = cliente
    _espacio_listo(ws, tmp_path, _con_sector('ST2'))
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    r = c.post(base, data={'sector': 'urbano_alta', 'anio_remision': '2026', 'moneda': 'USD'})
    assert r.status_code == 202, r.text
    res = c.get(base).json()
    assert res['calendario']['corte'] == '2025-12-31' and res['calendario']['limite'] == '2026-02-27'
    assert res['resolucion'] == 'RR VAD 2023-2027' and res['sector_sicodi'] == 'ST2' and res['moneda'] == 'USD'
    r = c.post(base, data={'sector': 'urbano_alta', 'anio_remision': '2027'})
    assert r.status_code == 202 and c.get(base).json()['moneda'] == 'USD'


def test_108_rf63_sin_sector_que_decida_el_estudio_lo_pide_con_las_opciones(cliente, tmp_path):
    """108:RF-63 — si el inventario no declara un sector que traiga el SICODI, el estudio lo pide nombrando ambos."""
    c, ws = cliente
    _espacio_listo(ws, tmp_path, _con_sector('7'))
    with pytest.raises(Exception, match='elija el sector típico del SICODI: el inventario declara 7'):
        c.post(f'/api/workspaces/{ws.id}/vnr/estudio', data={'sector': 'urbano_alta', 'moneda': 'USD'})


def test_108_rf66_rf64_el_libro_trae_los_cuatro_formatos_y_la_validacion(cliente, tmp_path):
    """108:RF-66 — A1, B1, C1 y D1 en el libro; el D1 sin INE con sus filas como hueco. 108:RF-64 — la validación previa
    del inventario queda en el resultado (sin CRS declarado, una incidencia del art. 9.6)."""
    from openpyxl import load_workbook
    c, ws = cliente
    _espacio_listo(ws, tmp_path)
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    assert c.post(base, data=DATOS).status_code == 202
    res = c.get(base).json()
    libro = load_workbook(ws.out_dir / res['libro'])
    assert libro.sheetnames == ['A1', 'B1', 'C1', 'D1']
    d1 = [str(x.value) for x in libro['D1']['H'] if x.value]
    assert any('sin los costos de las INE' in t for t in d1)
    assert res['formatos']['D1']['total_miles'] is None and res['formatos']['A1']['total_miles'] > 0
    assert res['formatos']['B1']['ambito'] == 'sector típico ST2'
    assert res['validacion']['incidencias'] == 1 and 'art. 9.6' in res['validacion']['detalle'][0]['cita']


def test_108_rf65_rf68_el_estudio_del_anio_siguiente_hace_las_altas_y_bajas(cliente, tmp_path):
    """108:RF-68 — cada estudio guarda su inventario por corte; 108:RF-65 — el del año siguiente lo toma como anterior y
    determina las altas y bajas (art. 18) con su libro. 108:RF-67 — sin VNR vigente registrado, dice por qué no
    compara."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    c, ws = cliente
    _espacio_listo(ws, tmp_path)
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    assert c.post(base, data={**DATOS, 'anio': '2024'}).status_code == 202
    primero = c.get(base).json()
    assert 'comparacion_vigente' in primero, 'el estudio no se compara con el VNR vigente'
    assert primero.get('altas_bajas') is None and 'no se compara' in primero['comparacion_vigente']['aviso']
    assert (ws.root / 'derivados' / 'vnr' / 'inventarios').is_dir()
    datos = json.loads(_canonical())
    datos['sections'].append({**datos['sections'][0], 'section_id': 'MT2'})
    fe.guardar_red(ws.root, fuente='vnr', empresa='EMPA', alimentadores=['AL1'], canonical=datos)
    assert c.post(base, data={**DATOS, 'anio': '2025'}).status_code == 202
    ab = c.get(base).json()['altas_bajas']
    assert ab['origen'].startswith('estudio VNR del espacio con corte 2024-12-31')
    assert ab['altas'] >= 1 and ab['bajas'] == 0 and all(a.startswith('MT2/') for a in ab['detalle']['altas'])
    assert (ws.out_dir / 'vnr' / 'altas_bajas_vnr.xlsx').is_file()


def test_108_rf61_la_pantalla_lee_la_secuencia_y_lo_que_el_espacio_tiene(cliente, tmp_path):
    """108:RF-61 — la secuencia de la Guía con su estado antes y después de cargar el espacio, el calendario del año de
    remisión y la resolución del SICODI registrado; los sectores del inventario, de la carga."""
    c, ws = cliente
    ruta = f'/api/workspaces/{ws.id}/vnr/procedimiento'
    vacio = c.get(ruta, params={'anio_remision': 2026}).json()
    assert 'calendario' in vacio, 'no hay procedimiento de la Guía en la web'
    assert vacio['calendario']['corte'] == '2025-12-31' and vacio['sicodi'] is None
    assert vacio['secuencia'][0]['estado'] == 'falta' and vacio['secuencia'][-1]['estado'] == 'regulador'
    _espacio_listo(ws, tmp_path, _con_sector('ST2'))
    lleno = c.get(ruta, params={'anio_remision': 2026}).json()
    assert lleno['red']['disponible'] and lleno['sectores_inventario'] == ['ST2']
    assert lleno['sicodi']['resolucion'] == 'RR VAD 2023-2027'
    assert lleno['secuencia'][0]['estado'] == 'hecho' and 'sin inventario anterior' in lleno['aviso_anterior']
    assert c.get(ruta, params={'anio_remision': 1500}).status_code == 422

# ------------------------------------------------------------------ 108:RF-74: el estudio con el expediente completo
def test_108_rf74_rf71_con_el_expediente_en_el_espacio_el_estudio_es_el_del_expediente(cliente, tmp_path):
    """108:RF-74, RF-71 — con el expediente VNR-GIS completo en el espacio, el estudio valoriza su red BT, sus SED y
    sus estructuras y dice que salió del expediente y por qué vía; la pantalla ve el expediente sin abrirlo."""
    import sqlite3

    from test_vnr_expediente import PARAM, RED, _base, _m
    ex, ve = _m()
    c, ws = cliente
    _espacio_listo(ws, tmp_path)
    with sqlite3.connect(_base(tmp_path / 'r.db', RED)) as cr, sqlite3.connect(_base(tmp_path / 'p.db', PARAM)) as cp:
        exp = ex.leer_expediente(cr, cp)
    exp.via = 'sqlite'
    ve.guardar_en_espacio(ws.root, ve.inventario(exp))
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    r = c.post(base, data={'sector': 'urbano_alta', 'sector_sicodi': 'ST2', 'anio_remision': '2026', 'moneda': 'PEN'})
    assert r.status_code == 202, r.text
    res = c.get(base).json()
    assert res['fuente_inventario']['origen'] == 'expediente VNR-GIS' and res['fuente_inventario']['via'] == 'sqlite'
    assert res['tramos_bt'] == 1 and [s['sed'] for s in res['seds']] == ['E1']
    assert not any('N203506' in h for h in res['huecos'])
    proc = c.get(f'/api/workspaces/{ws.id}/vnr/procedimiento', params={'anio_remision': 2026}).json()
    assert proc['red']['expediente']['via'] == 'sqlite' and '2' in proc['sectores_inventario']

"""108:RF-83 a RF-87: el estudio VNR por sistema eléctrico, cada uno con su sector típico (Guía del VNR, RCD
232-2017-OS/CD, arts. 22 a 42 y Anexo 5).

La revisión de la Guía unidad por unidad (2026-12-08) halló la raíz de casi todos los huecos de la adaptación: la web
pedía un solo sector típico para todo el inventario, aunque el expediente VNR-GIS declara el de cada sistema
(``empSistemaElectrico.CodSectorTipico``); el tope del 14 % y del 2 % se medía sobre toda la empresa y el libro traía un
solo B1 y un solo C1. Inventarios sintéticos de dos empresas, con códigos de sector distintos; tabla de costos sintética.
"""
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.vad import vnr_expediente as ve
from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_anexo2, cargar_anexo5, cargar_anexo6
from convertersmartgrid.dominio.registro_normativo import cargar_registro

RAIZ = Path(__file__).resolve().parents[1]
REG = cargar_registro(RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json')
#: La norma de los sectores de distribución típicos vigente al corte (RD 204-2025-MINEM/DGE): de ella sale qué
#: capítulo de la Guía corresponde al código de sector que declara el expediente.
SECTORES = cargar_registro(RAIZ / 'config' / 'normativa')
A2 = cargar_anexo2(RAIZ / 'config' / 'vnr' / 'anexo2_codigos.json')
A5 = cargar_anexo5(RAIZ / 'config' / 'vnr' / 'anexo5_formatos.json')
A6 = cargar_anexo6(RAIZ / 'config' / 'vnr' / 'anexo6_equivalencias.json')
CORTE = '2025-12-31'


@dataclass(frozen=True)
class _Costo:
    componentes: dict


class _Tabla:
    """Un SICODI sintético con los sectores dados: cada partida cuesta lo mismo y se anota con qué sector se pidió."""

    def __init__(self, sectores, costo=1000.0):
        self.filas = {('XX', 'D', 'C', s): _Costo({'total': costo}) for s in sectores}
        self.costo = costo
        self.pedidos = []

    def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
        self.pedidos.append((codigo, tension, estructura, sector, subfamilia))
        return _Costo({'total': self.costo}), ''


def _el(sistema, elemento, codigo, tension, cantidad, fila, *, sub=None, x=None, y=None, geo=(), datos=None, sed=''):
    unidad = 'km' if elemento.startswith('tramo') else 'unidad'
    tabla = {'tramo_mt': 'mtTramo', 'tramo_bt': 'btTramo', 'sed': 'Sed'}[elemento]
    return ve.ElementoVnr(sistema, elemento, codigo, tension, cantidad, unidad, tabla, fila, 'E', f'S{sistema}', sed,
                          sub, '', x, y, tuple(geo), datos or {})


def _sistema(s, x0, y0, *, mt=(('AA07003', False, 500.0),), bt=(('CU03513', False, 100.0),), md=40.0):
    """Un sistema con una SED y sus tramos MT y BT, cada tramo en línea recta desde la SED."""
    els = [_el(s, 'sed', 'SM01502', 'D', 1, f'E{s}', x=x0, y=y0, sed=f'E{s}',
               datos={'tension_bt': 'X', 'kva': 100.0, 'md_kw': md})]
    for i, (codigo, sub, largo) in enumerate(mt):
        els.append(_el(s, 'tramo_mt', codigo, 'D', largo / 1000.0, f'T{s}{i}', sub=sub,
                       geo=((x0, y0 + i), (x0 + largo, y0 + i))))
    for i, (codigo, sub, largo) in enumerate(bt):
        els.append(_el(s, 'tramo_bt', codigo, 'X', largo / 1000.0, f'B{s}{i}', sub=sub, sed=f'E{s}',
                       geo=((x0, y0 - i), (x0, y0 - i - largo))))
    return els


def _inventario(sistemas: dict, elementos) -> 've.InventarioExpediente':
    return ve.InventarioExpediente('h' * 64, 'prueba', tuple(elementos), sistemas=sistemas)


def _por_sistema():
    assert hasattr(ve, 'vnr_por_sistema'), 'el estudio no adapta ni valoriza cada sistema con su sector (108:RF-83)'
    return ve.vnr_por_sistema


# ------------------------------------------------------------------------------------------------ 108:RF-83
@pytest.mark.parametrize('declarados, del_sicodi, x0, y0', [
    (('1', '3'), ('1', '3'), 300_000.0, 8_600_000.0),          # empresa A: los mismos códigos en los dos
    (('1', '3'), ('ST1', 'ST3'), 700_000.0, 9_400_000.0)])     # empresa B: el SICODI los escribe con «ST»
def test_108_rf83_cada_sistema_se_adapta_y_valoriza_con_su_sector_tipico(declarados, del_sicodi, x0, y0):
    """108:RF-83 — la Guía adapta cada sistema eléctrico con los criterios del capítulo de su sector (arts. 23 a 42) y lo
    valoriza con su sector del SICODI. El expediente declara el sector de cada sistema; el operador no elige uno para
    todos. Un sistema sin sector declarado, o con uno que el SICODI no trae, no se supone: es un hueco con su nombre y no
    se valoriza."""
    vnr_por_sistema = _por_sistema()
    a, b = declarados
    sistemas = {'SA': {'nombre': 'Uno', 'sector': a}, 'SB': {'nombre': 'Dos', 'sector': b},
                'SC': {'nombre': 'Sin sector', 'sector': ''}, 'SD': {'nombre': 'Otro', 'sector': '7'}}
    elementos = [*_sistema('SA', x0, y0), *_sistema('SB', x0 + 20_000, y0), *_sistema('SC', x0 + 40_000, y0),
                 *_sistema('SD', x0 + 60_000, y0)]
    tabla = _Tabla(del_sicodi)
    est = vnr_por_sistema(_inventario(sistemas, elementos), tabla_costos=tabla, registro=REG,
                          registro_sectores=SECTORES, anexo2=A2, anexo6=A6, fecha=CORTE)
    por = {s.sistema: s for s in est.sistemas}
    assert sorted(por) == ['SA', 'SB']
    assert (por['SA'].sector_guia, por['SB'].sector_guia) == ('urbano_alta', 'urbano_rural')
    assert (por['SA'].sector_sicodi, por['SB'].sector_sicodi) == del_sicodi
    assert all(a_.regla.endswith('art. 23') for a_ in por['SA'].estudio.adaptados_mt)
    assert all(a_.regla.endswith('art. 33') for a_ in por['SB'].estudio.adaptados_mt)
    assert {p[3] for p in tabla.pedidos} == set(del_sicodi)
    assert por['SA'].estudio.resultado.sector_sicodi == del_sicodi[0]
    assert any('SC' in h and 'no declara su sector típico' in h for h in est.huecos), est.huecos
    assert any('SD' in h and '7' in h and 'SICODI' in h for h in est.huecos), est.huecos
    vnr_a, vnr_b = por['SA'].estudio.resultado.vnr_ie, por['SB'].estudio.resultado.vnr_ie
    assert est.resultado.vnr_ie == pytest.approx(vnr_a + vnr_b)
    assert est.completo is False and est.total is None        # faltan SC y SD: el VNR de la empresa no está entero


def test_108_rf83_el_sector_de_la_guia_sale_de_la_norma_de_sectores_vigente_al_corte():
    """108:RF-83 — el código del sector (1, 2, 3, 4, SER) no dice por sí mismo qué capítulo de la Guía aplica: lo dice la
    norma de los sectores típicos vigente (RD 204-2025-MINEM/DGE, art. 1), cuya descripción coincide con el título del
    capítulo. Antes de que esa norma rija no hay sector que suponer."""
    from convertersmartgrid.aplicacion.vad import vnr_guia as g
    assert hasattr(g, 'sector_de_la_guia'), 'no hay correspondencia entre el sector típico y la Guía (108:RF-83)'
    assert [g.sector_de_la_guia(c, SECTORES, CORTE)[0] for c in ('1', '2', '3', '4', 'SER', 'ST2')] == [
        'urbano_alta', 'urbano_media_baja', 'urbano_rural', 'rural_ser', 'rural_ser', 'urbano_media_baja']
    assert 'rd-204-2025-minem-dge' in g.sector_de_la_guia('2', SECTORES, CORTE)[1]
    with pytest.raises(g.VnrGuiaError, match='9'):
        g.sector_de_la_guia('9', SECTORES, CORTE)
    with pytest.raises(g.VnrGuiaError, match='2019-12-31'):
        g.sector_de_la_guia('2', SECTORES, '2019-12-31')


# ------------------------------------------------------------------------------------------------ 108:RF-84
def test_108_rf84_el_tope_del_14_y_del_2_por_ciento_es_de_cada_sistema():
    """108:RF-84 — arts. 28.7 y 31.3: el tope de red subterránea del sector urbano de media y baja densidad es «a nivel de
    sistema eléctrico». Con todo el inventario junto, la red aérea larga de un sistema tapaba la subterránea del otro:
    100 m de 2 100 m (4,8 %) no pasan del 14 %. Por sistema, la subterránea del primero es el 100 % de su red y pasa a
    aérea; la del segundo no se toca."""
    vnr_por_sistema = _por_sistema()
    sistemas = {'SA': {'nombre': 'Centro', 'sector': '2'}, 'SB': {'nombre': 'Valle', 'sector': '2'}}
    elementos = [*_sistema('SA', 300_000.0, 8_600_000.0, mt=(('N207003', True, 100.0),), bt=(('NY07013', True, 50.0),)),
                 *_sistema('SB', 305_000.0, 8_600_000.0, mt=(('AA07003', False, 2000.0),),
                           bt=(('CU03513', False, 3000.0),))]
    inv = _inventario(sistemas, elementos)
    junto = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=_Tabla(['2']),
                                  registro=REG, anexo2=A2, anexo6=A6, fecha=CORTE)
    assert any(a.subterranea for a in junto.adaptados_mt)     # el error de antes: el tope sobre la empresa no salta
    est = vnr_por_sistema(inv, tabla_costos=_Tabla(['2']), registro=REG, registro_sectores=SECTORES, anexo2=A2,
                          anexo6=A6, fecha=CORTE)
    sa = next(s for s in est.sistemas if s.sistema == 'SA').estudio
    assert sa.adaptados_mt and not any(a.subterranea for a in sa.adaptados_mt)
    assert all(a.regla.endswith('(28.7)') for a in sa.adaptados_mt)
    assert sa.adaptados_bt and not any(a.subterranea for a in sa.adaptados_bt)
    assert all(a.regla.endswith('(31.3)') for a in sa.adaptados_bt)
    sb = next(s for s in est.sistemas if s.sistema == 'SB').estudio
    assert not any(a.regla.endswith(('(28.7)', '(31.3)')) for a in [*sb.adaptados_mt, *sb.adaptados_bt])


# ------------------------------------------------------------------------------------------------ 108:RF-85
def test_108_rf85_un_b1_por_sector_tipico_y_un_c1_por_sistema_electrico():
    """108:RF-85 — art. 20.2 y Anexo 5: el Formato N° 2 (B1) es el VNR de cada sector típico y el N° 3 (C1) el de cada
    sistema eléctrico. Antes salía un B1 con el sector elegido y un C1 «inventario cargado» con lo mismo que el A1."""
    vnr_por_sistema = _por_sistema()
    sistemas = {'SA': {'nombre': 'Uno', 'sector': '2'}, 'SB': {'nombre': 'Dos', 'sector': '2'},
                'SC': {'nombre': 'Tres', 'sector': '3'}}
    elementos = [*_sistema('SA', 300_000.0, 8_600_000.0), *_sistema('SB', 320_000.0, 8_600_000.0),
                 *_sistema('SC', 340_000.0, 8_600_000.0, mt=(('AA07003', False, 900.0),))]
    est = vnr_por_sistema(_inventario(sistemas, elementos), tabla_costos=_Tabla(['2', '3']), registro=REG,
                          registro_sectores=SECTORES, anexo2=A2, anexo6=A6, fecha=CORTE)
    assert hasattr(ve, 'formatos_por_sistema'), 'no hay B1 por sector ni C1 por sistema (108:RF-85)'
    formatos = ve.formatos_por_sistema(est, A2, A5, moneda='PEN')
    por = {f.hoja: f for f in formatos}
    assert list(por) == ['A1', 'B1 2', 'B1 3', 'C1 SA', 'C1 SB', 'C1 SC']
    assert por['B1 2'].ambito.startswith('sector típico 2') and 'SA' in por['B1 2'].ambito
    assert por['C1 SC'].ambito.startswith('sistema eléctrico SC') and 'sector típico 3' in por['C1 SC'].ambito
    total = {h: f.total_miles for h, f in por.items()}
    assert total['A1'] == pytest.approx(total['C1 SA'] + total['C1 SB'] + total['C1 SC'])
    assert total['B1 2'] == pytest.approx(total['C1 SA'] + total['C1 SB'])
    assert total['B1 3'] == pytest.approx(total['C1 SC']) and total['C1 SC'] != total['C1 SA']


# ------------------------------------------------------------------------------------------------ 108:RF-86
def test_108_rf86_las_sed_de_terceros_entran_en_el_mapa_y_no_se_valorizan(tmp_path):
    """108:RF-86 — art. 22.4 y 22.8 num. 1: la densidad de cada cuadrícula suma la máxima demanda de las SED de la
    empresa y de terceros, y el mapa de MT las considera todas. Desde la 108:RF-79 las de terceros («Propiedad» T) se
    descartaban al leer el expediente y la zona salía con menos demanda de la que hay; siguen sin valorizarse."""
    from test_vnr_expediente import PARAM, RED, X0, Y0, _base
    from test_vnr_expediente import _Tabla as _TablaExp

    from convertersmartgrid.adaptadores.entrada.vnr.connectors import expediente_vnr as ex
    red = dict(RED)
    cols, filas = RED['Sed']
    tercero = ('E2', 'U1', 'S1', 'D', 'Y', 4000.0, 5000.0, 'SED-2', 'SM01502', 'E', X0 + 510, Y0 + 10)
    red['Sed'] = ([*cols, 'Propiedad'], [(*f, 'D') for f in filas] + [(*tercero, 'T')])
    with sqlite3.connect(_base(tmp_path / 'r.db', red)) as cr, sqlite3.connect(_base(tmp_path / 'p.db', PARAM)) as cp:
        inv = ve.inventario(ex.leer_expediente(cr, cp))
    assert not any(e.fila == 'E2' for e in inv.elementos) and inv.excluidos.get('propiedad T') == 1
    assert [s['codigo'] for s in getattr(inv, 'seds_terceros', [])] == ['E2'], \
        'las SED de terceros no llegan a la zonificación (108:RF-86)'
    assert ve.de_dict(json.loads(json.dumps(ve.a_dict(inv)))).seds_terceros == inv.seds_terceros
    est = ve.vnr_del_expediente(inv, sector='urbano_media_baja', sector_sicodi='2', tabla_costos=_TablaExp(),
                                registro=REG, anexo2=A2, anexo6=A6, sistemas=['SE01'])
    celda = next(c for c in est.mapa_mt.cuadriculas if 'E1' in c.seds)
    assert 'E2' in celda.seds and celda.demanda_kw == pytest.approx(4120.0)
    assert [s['sed'] for s in est.seds] == ['E1']
    assert not any('E2' in (ln.item.origen or '') for ln in est.resultado.lineas)


# ------------------------------------------------------------------------------------------------ 108:RF-87
@pytest.fixture
def cliente(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import convertersmartgrid.adaptadores.vad.costos  # noqa: F401 - ver test_vnr_api.cliente
    from convertersmartgrid.aplicacion import costos_fuentes
    from convertersmartgrid.presentacion.web.jobs import Job, JobContext
    from convertersmartgrid.presentacion.web.vnr_api import registrar_rutas_vnr
    from convertersmartgrid.presentacion.web.workspace import WorkspaceStore

    class _TablaWeb(_Tabla):
        fuente = type('F', (), {'huella': 'f' * 64})()

    monkeypatch.setattr(costos_fuentes, 'leer_sicodi', lambda *a, **k: _TablaWeb(['2', '3']))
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


def test_108_rf87_la_web_estudia_cada_sistema_sin_pedir_el_sector(cliente, tmp_path):
    """108:RF-87 — con el expediente en el espacio y un sector por sistema, la web no pide el sector típico: el
    resultado dice cada sistema con su sector, su capítulo de la Guía y su VNR, y el libro trae un B1 por sector y un
    C1 por sistema, además del A1 y el D1."""
    from openpyxl import load_workbook
    from test_vnr_api import _espacio_listo
    from test_vnr_expediente import PARAM, RED, _base

    from convertersmartgrid.adaptadores.entrada.vnr.connectors import expediente_vnr as ex
    c, ws = cliente
    _espacio_listo(ws, tmp_path)
    red = dict(RED)
    red['empSistemaElectrico'] = (RED['empSistemaElectrico'][0], [('SE01', 'Sistema uno', '2', 'U'),
                                                                    ('SE99', 'Sistema nueve', '3', 'U')])
    cols, filas = RED['mtTramo']
    red['mtTramo'] = (cols, [*filas, ('T9', 'S9', 'D', '1', 'A', 'AA05003', None, 'C', 'E', 300.0, None)])
    with sqlite3.connect(_base(tmp_path / 'r.db', red)) as cr, sqlite3.connect(_base(tmp_path / 'p.db', PARAM)) as cp:
        exp = ex.leer_expediente(cr, cp)
    ve.guardar_en_espacio(ws.root, ve.inventario(exp))
    base = f'/api/workspaces/{ws.id}/vnr/estudio'
    r = c.post(base, data={'anio_remision': '2026', 'moneda': 'PEN'})
    assert r.status_code == 202, r.text
    res = c.get(base).json()
    por = {s['sistema']: s for s in res.get('sistemas') or []}
    assert sorted(por) == ['SE01', 'SE99'], res.get('huecos')
    assert (por['SE01']['sector_tipico'], por['SE01']['sector_guia']) == ('2', 'urbano_media_baja')
    assert (por['SE99']['sector_tipico'], por['SE99']['sector_guia']) == ('3', 'urbano_rural')
    assert por['SE99']['vnr_ie'] > 0 and por['SE99']['tramos_mt'] == 1
    libro = load_workbook(ws.out_dir / res['libro'])
    assert libro.sheetnames == ['A1', 'B1 2', 'B1 3', 'C1 SE01', 'C1 SE99', 'D1', 'A1 existente']   # 108:RF-101
    assert res['formatos']['C1 SE99']['ambito'].startswith('sistema eléctrico SE99')

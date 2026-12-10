"""072:RF-104 a RF-112 — el PIDE sigue el procedimiento de su norma, leído de la biblioteca normativa.

La norma del PIDE es la «Norma Criterios y Metodología de Planificación para la Elaboración del Plan de Inversión en
Distribución Eléctrica (PIDE)», en prepublicación; la RM 428-2017-MEM/DM solo autoriza publicarla (usuario,
2026-12-06). Hasta ee217769 la biblioteca registraba de ella solo el art. 1 de la RM, los años salían de
``config/pide_universal_2017.json`` y la web enseñaba los pasos de sus pestañas, no los de la norma.

Las pruebas usan la biblioteca del repositorio (normas públicas) y espacios temporales con datos inventados mínimos; el
texto oficial solo con ``CSG_FUENTES_NORMATIVAS`` (fuera de git). Ninguna empresa, alimentador ni SED real.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion.biblioteca_normativa import VARIABLE_CAPA, cargar_biblioteca

try:
    from convertersmartgrid.aplicacion import procedimiento_pide as pp
except ImportError:
    class _SinModulo:
        """Sin el módulo (ee217769), cada prueba cae por su aserción al usarlo, no por un error de importación."""

        def __getattr__(self, nombre):
            raise AssertionError(f'falta aplicacion/procedimiento_pide.py ({nombre})')

    pp = _SinModulo()

RAIZ = Path(__file__).resolve().parents[1]
ACTO = 'Norma Criterios y Metodología del PIDE (prepublicada)'
TITULO = ('Norma Criterios y Metodología de Planificación para la Elaboración del Plan de Inversión en Distribución '
          'Eléctrica (PIDE)')
FICHERO = RAIZ / 'config' / 'normativa' / 'pide_norma_criterios_2017.json'


@pytest.fixture
def registro(tmp_path):
    """La biblioteca del programa sin la capa del usuario de esta máquina."""
    return cargar_biblioteca(capa_usuario=tmp_path / 'sin_capa')


def _norma(registro):
    assert ACTO in registro.normas, f'la biblioteca normativa no registra «{ACTO}»'
    return registro.norma(ACTO)


def _servicio(services, nombre):
    assert hasattr(services, nombre), f'services no tiene {nombre}'
    return getattr(services, nombre)


@pytest.fixture
def sin_capa(tmp_path, monkeypatch):
    monkeypatch.setenv(VARIABLE_CAPA, str(tmp_path / 'capa_vacia'))
    return tmp_path


def test_104_la_biblioteca_registra_la_norma_del_pide_articulo_por_articulo(registro):
    """072:RF-104 — la norma es un acto propio, «prepublicada», con su título exacto, publicada por la RM 428-2017, con
    su huella y los 20 artículos con su texto literal, la Tabla N° 1 y los formatos F01 a F15."""
    n = _norma(registro)
    assert n.titulo == TITULO and n.estado_juridico == 'prepublicada' and not n.obligatoria_en('2026-12-06')
    assert 'RM 428-2017-MEM/DM' in n.version and n.sha256 and n.sha256_texto and n.fichero_local == 'pide/rm_428_2017/Anexo.txt'
    articulos = {r.valor['numero']: r for r in n.reglas if r.clave.startswith(pp.PREFIJO_ARTICULO)}
    assert sorted(articulos) == list(range(1, 21)), 'faltan artículos de la norma del PIDE en la biblioteca'
    for numero, r in articulos.items():
        assert r.citada and r.articulo_o_anexo == f'art. {numero}'
        assert r.cita_literal.startswith(f'Artículo {numero}.-'), numero
    assert {r.valor['capitulo'] for r in articulos.values()} == {1, 2, 3, 4}
    assert 'Tabla N° 1' in articulos[7].cita_literal and 'Formato N° 15' in articulos[18].cita_literal
    formatos = registro.regla('pide.anexo.formatos').regla.valor
    assert sorted(formatos) == [f'F{i:02d}' for i in range(1, 16)]
    assert formatos['F01'] == 'Proyección de la Energía y Demanda Máxima'
    assert registro.regla('pide.anexo.tabla_1_anios').regla.valor == [0, 4, 8, 12, 16, 20]
    # La RM sigue siendo la que autoriza la publicación; no es la norma.
    assert registro.norma('RM 428-2017-MEM/DM').reglas[0].clave == 'vinculo.pide.criterios_en_consulta'


def test_104_los_pasos_del_procedimiento_salen_de_la_biblioteca(registro):
    """072:RF-104 — cada paso con su etapa, su artículo y sus formatos, en el orden de las etapas de los arts. 6.2 y
    11.6; los formatos llevan el nombre del art. 18."""
    pasos = pp.pasos_de_la_norma(registro)
    etapas = pp.etapas_de_la_norma(registro)
    assert etapas['largo_plazo']['cita']['articulo'] == 'art. 6.2' and etapas['pide']['cita']['articulo'] == 'art. 11.6'
    largo = [p['clave'] for p in pasos if p['etapa'] == 'largo_plazo']
    pide = [p['clave'] for p in pasos if p['etapa'] == 'pide']
    assert largo[:3] == etapas['largo_plazo']['pasos'] and pide[:5] == etapas['pide']['pasos']
    assert [p['orden'] for p in pasos] == sorted(p['orden'] for p in pasos)
    por = {p['clave']: p for p in pasos}
    assert por['mercado']['articulo'].startswith('art. 7') and [f['codigo'] for f in por['mercado']['formatos']] == ['F01']
    assert [f['codigo'] for f in por['diagnostico']['formatos']] == ['F02', 'F03', 'F04', 'F05', 'F06']
    assert por['formulacion_pide']['articulo'].startswith('art. 12') and por['evaluacion_economica']['formatos'][0] == \
        {'codigo': 'F09', 'nombre': 'Resultados de la Evaluación Económica'}
    assert all(p['cita']['acto'] == ACTO and p['cita']['estado'] == 'prepublicada' and p['cita_literal'] for p in pasos)
    codigos = {f['codigo'] for p in pasos for f in p['formatos']}
    assert codigos == {f'F{i:02d}' for i in range(1, 16)}, 'algún formato del art. 18 no tiene paso'


def test_104_sin_los_pasos_en_la_biblioteca_no_se_inventan(tmp_path):
    """072:RF-104 — una biblioteca sin la norma da un error que nombra lo que falta, sin pasos de reserva."""
    vacia = tmp_path / 'normativa'
    vacia.mkdir()
    (vacia / 'r.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'X', 'titulo': 'X', 'estado_juridico': 'prepublicada', 'reglas': [
            {'clave': 'pide.anexo.formatos', 'valor': {'F01': 'a'}, 'articulo_o_anexo': 'art. 18', 'pagina': '1',
             'cita_literal': 'c'}]}]}), encoding='utf-8')
    from convertersmartgrid.dominio.registro_normativo import cargar_registro
    with pytest.raises(pp.ProcedimientoError, match='procedimiento'):
        pp.pasos_de_la_norma(cargar_registro(vacia))


def test_105_los_anios_del_estudio_salen_de_la_norma(registro):
    """072:RF-105 — con el año de presentación: año 00 el anterior (art. 7.2), histórico de 10 años, Tabla N° 1
    (art. 7.8), alternativas de largo plazo (art. 9.1) y detalle del PIDE (art. 11.2), en años de calendario."""
    a = pp.anios_del_estudio(registro, 2031)
    assert a['anio_base'] == 2030 and a['historico'] == {**a['historico'], 'desde': 2021, 'hasta': 2030}
    assert [x['calendario'] for x in a['tabla_1']] == [2030, 2034, 2038, 2042, 2046, 2050]
    assert [x['calendario'] for x in a['largo_plazo']] == [2034, 2038, 2042, 2046, 2050]
    assert [x['calendario'] for x in a['detalle_pide']] == [2034, 2035, 2036, 2037]
    assert a['fin_horizonte'] == 2050
    assert a['citas']['anio_base']['articulo'] == 'art. 7.2' and a['citas']['detalle_pide']['articulo'] == 'art. 11.2'


def _capa_con(tmp_path, cambios: dict) -> Path:
    """Una capa del usuario con la norma del PIDE sustituida (mismo acto) y los valores de ``cambios``."""
    assert FICHERO.is_file(), f'falta {FICHERO.name}: la norma del PIDE no está en la biblioteca'
    datos = json.loads(FICHERO.read_text(encoding='utf-8'))
    for r in datos['normas'][0]['reglas']:
        if r['clave'] in cambios:
            r['valor'] = cambios[r['clave']]
    capa = tmp_path / 'capa'
    capa.mkdir(exist_ok=True)
    (capa / 'norma_pide_modificada.json').write_text(json.dumps(datos, ensure_ascii=False), encoding='utf-8')
    return capa


def test_106_los_tipos_de_analisis_leen_la_norma_de_la_biblioteca(tmp_path, monkeypatch):
    """072:RF-106 — el acto, el estado y los años de los tipos de análisis salen de la biblioteca: con la norma
    sustituida en la capa del usuario (valores inventados para la prueba), la web da los años nuevos, no los de
    ``pide_universal_2017.json``; y «prepublicada» no se presenta como vigente."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setenv(VARIABLE_CAPA, str(_capa_con(tmp_path, {'pide.anexo.anios_detalle_pide': [4, 5, 6, 7, 8]})))
    t = services.planeamiento_tipos(2031)
    assert t['norma']['acto'] == ACTO and t['norma']['estado_juridico'] == 'prepublicada' and t['norma']['vigente'] is False
    pide = next(x for x in t['tipos'] if x['clave'] == 'pide')
    assert [a['relativo'] for a in pide['anios']] == [4, 5, 6, 7, 8]
    assert t['horizonte_citas']['detalle_pide']['articulo'] == 'art. 11.2'
    assert {a['numero'] for a in pide['articulos']} == set(range(11, 18)), 'los artículos del PIDE son los del cap. 3'


def test_107_el_anio_siguiente_al_pide_aprobado(registro):
    """072:RF-107 — el periodo de un PIDE aprobado es su año de presentación; el siguiente, más el periodo de fijación
    (art. 11.1). Un periodo que no empieza por un año no se adivina."""
    assert pp.anio_presentacion_siguiente(registro, '2026') == 2030
    assert pp.anio_presentacion_siguiente(registro, '2023-2027') == 2027
    assert pp.anio_presentacion_siguiente(registro, 'vigente') is None
    assert pp.anio_presentacion_siguiente(registro, None) is None


def _espacio(tmp_path):
    from convertersmartgrid.presentacion.web.workspace import Workspace

    ws = Workspace(id='w', root=tmp_path / 'espacio')
    for d in (ws.root, ws.out_dir, ws.plans_dir):
        d.mkdir(parents=True, exist_ok=True)
    return ws


def _con_pide_aprobado(tmp_path, ws, periodo='2026'):
    from convertersmartgrid.aplicacion import antecedentes as ant

    libro = tmp_path / 'cartera_inventada.xlsx'
    libro.write_bytes(b'cartera de prueba')
    ant.registrar(ws.root, 'pide', libro, periodo=periodo, empresa='Empresa de prueba', rol='aprobado')


def test_107_el_procedimiento_toma_el_anio_del_pide_aprobado(tmp_path, monkeypatch, sin_capa):
    """072:RF-107 — sin año escrito ni en el perfil, el procedimiento usa el siguiente al PIDE aprobado vigente y lo
    dice; con un año escrito, manda el escrito."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'anio_presentacion_del_perfil', lambda perfil=None: None)
    ws = _espacio(tmp_path)
    sin = _servicio(services, 'pide_procedimiento')(ws, '')
    assert sin['anio_presentacion'] is None and sin['anios'] is None and sin['huecos']
    _con_pide_aprobado(tmp_path, ws)
    r = _servicio(services, 'pide_procedimiento')(ws, '')
    assert r['anio_presentacion'] == 2030 and r['origen_anio'] == 'pide_aprobado' and r['anios']['anio_base'] == 2029
    assert _servicio(services, 'pide_procedimiento')(ws, '', 2027)['origen_anio'] == 'escrito'


def test_107_planificar_usa_el_anio_del_pide_aprobado(tmp_path, monkeypatch):
    """072:RF-107 — «Planificar como PIDE» sin año ni perfil toma el siguiente al PIDE aprobado, en vez de rechazarse."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv(VARIABLE_CAPA, str(tmp_path / 'capa_vacia'))
    for nombre, valor in (('CSG_ASISTENTE_DATA', tmp_path / 'asistente'), ('CSG_TWIN_DATA', tmp_path / 'gemelo'),
                          ('CSG_WEB_FRONTEND', tmp_path / 'sin_front'), ('CSG_ML_GPU_LOCK', tmp_path / 'gpu.lock')):
        monkeypatch.setenv(nombre, str(valor))
    monkeypatch.setattr(services, '_asistente_modelos', lambda: (None, None))
    monkeypatch.setattr(services, 'anio_presentacion_del_perfil', lambda perfil=None: None)
    llamadas = []
    monkeypatch.setattr(services, 'pide_ejecutar', lambda ws, ctx, project, feeders, **kw: llamadas.append(kw) or {})
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        cuerpo = {'project': 'P', 'feeders': ['F1'], 'plazo': 'pide', 'implementar': False}
        assert c.post(f'/api/workspaces/{wid}/pide', json=cuerpo).status_code == 422
        raiz = next(p for p in (tmp_path / 'web').rglob('workspace.json')).parent
        from convertersmartgrid.presentacion.web.workspace import Workspace
        _con_pide_aprobado(tmp_path, Workspace(id=wid, root=raiz))
        assert c.post(f'/api/workspaces/{wid}/pide', json=cuerpo).status_code == 202
        for _ in range(200):
            if llamadas:
                break
            import time
            time.sleep(0.05)
    assert llamadas and llamadas[0]['anio_presentacion'] == 2030


def test_108_cada_paso_dice_lo_que_tiene_y_lo_que_le_falta(tmp_path, monkeypatch, sin_capa):
    """072:RF-108 — sin nada en el espacio, el mercado y el diagnóstico dicen qué les falta; con los libros de demanda
    cargados, el mercado ya no los pide; las entradas opcionales no bloquean."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'anio_presentacion_del_perfil', lambda perfil=None: None)
    monkeypatch.setattr(services, 'capex_vigente', lambda ws: None)
    ws = _espacio(tmp_path)
    r = {p['clave']: p for p in _servicio(services, 'pide_procedimiento')(ws, 'P', 2031)['pasos']}
    assert r['mercado']['estado'] == 'falta' and 'libros de demanda (cabecera y medidores)' in r['mercado']['falta']
    assert 'proyecto calibrado en «Sin proyecto»' in r['diagnostico']['falta']
    assert 'libro CAPEX vigente' in r['evaluacion_economica']['falta']
    assert r['priorizacion']['estado'] == 'listo' and not r['priorizacion']['entradas']
    assert all(e['opcional'] for e in r['formulacion_pide']['entradas']) and r['formulacion_pide']['estado'] == 'listo'
    ws.demanda = {'cabecera': {'path': 'c.xlsx'}, 'medidores': {'path': 'm.xlsx'}}
    monkeypatch.setattr(services, 'capex_vigente', lambda ws: {'ruta': 'x', 'nombre': 'capex_inventado.xlsx',
                                                               'origen': 'referencias'})
    r = {p['clave']: p for p in _servicio(services, 'pide_procedimiento')(ws, 'P', 2031)['pasos']}
    assert 'libros de demanda (cabecera y medidores)' not in r['mercado']['falta']
    assert r['evaluacion_economica']['estado'] == 'listo'
    assert next(e for e in r['evaluacion_economica']['entradas'] if e['clave'] == 'capex')['detalle'] == 'capex_inventado.xlsx'


def test_109_la_ruta_del_procedimiento(tmp_path, monkeypatch):
    """072:RF-109 — GET /pide/procedimiento da los pasos de la norma con su cita; el largo plazo, solo los de su etapa
    (art. 6.2); un año fuera de rango es 422."""
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.app import create_app

    monkeypatch.setenv(VARIABLE_CAPA, str(tmp_path / 'capa_vacia'))
    for nombre, valor in (('CSG_ASISTENTE_DATA', tmp_path / 'asistente'), ('CSG_TWIN_DATA', tmp_path / 'gemelo'),
                          ('CSG_WEB_FRONTEND', tmp_path / 'sin_front'), ('CSG_ML_GPU_LOCK', tmp_path / 'gpu.lock')):
        monkeypatch.setenv(nombre, str(valor))
    monkeypatch.setattr(services, '_asistente_modelos', lambda: (None, None))
    monkeypatch.setattr(services, 'anio_presentacion_del_perfil', lambda perfil=None: None)
    with TestClient(create_app(tmp_path / 'web')) as c:
        wid = c.post('/api/workspaces').json()['id']
        r = c.get(f'/api/workspaces/{wid}/pide/procedimiento', params={'anio_presentacion': 2031})
        assert r.status_code == 200
        datos = r.json()
        assert datos['norma'] == {'acto': ACTO, 'estado': 'prepublicada', 'obligatoria': False}
        assert datos['anios']['anio_base'] == 2030 and len(datos['pasos']) == 10
        assert all(p['cita']['articulo'] for p in datos['pasos'])
        largo = c.get(f'/api/workspaces/{wid}/pide/procedimiento', params={'tipo': 'largo_plazo'}).json()
        assert {p['etapa'] for p in largo['pasos']} == {'largo_plazo'}
        assert c.get(f'/api/workspaces/{wid}/pide/procedimiento', params={'anio_presentacion': 1500}).status_code == 422


def test_110_los_vinculos_del_pide_citan_la_norma_de_la_biblioteca(registro):
    """072:RF-110 — en config/modulos/vinculos.json, el PIDE y el largo plazo citan la norma (no la RM que la publica),
    y cada cita con clave la tiene en la biblioteca."""
    v = json.loads((RAIZ / 'config' / 'modulos' / 'vinculos.json').read_text(encoding='utf-8'))
    claves = {r.clave for r in _norma(registro).reglas}
    for modulo in ('pide', 'largo_plazo'):
        m = v['modulos'][modulo]
        assert m['norma']['acto'] == ACTO and m['norma']['publicada_por'] == 'RM 428-2017-MEM/DM'
        citas = [x['cita'] for g in ('compartidas', 'propias', 'entregables', 'consume_de') for x in m.get(g, [])]
        normativas = [c for c in citas if c.get('norma')]
        assert normativas and all(c['norma'] == ACTO and c['clave'] in claves for c in normativas), modulo


_CABECERA = re.compile(r'^\s*(“Año del Buen Servicio al Ciudadano”|Página \d+ de 34|PREPUBLICACIÓN)\s*$')


def test_111_las_citas_son_literales_del_texto_oficial(registro):
    """072:RF-111 — con la copia oficial (CSG_FUENTES_NORMATIVAS), la huella del texto es la registrada y cada cita es
    el texto de sus líneas, sin las cabeceras de página.

    Las reglas del registro completo (072:RF-120, ``tools/registro_norma_completa.py``) tienen su propia comprobación:
    se regeneran iguales desde la copia oficial (``tests/test_cobertura_normativa.py``), con sus viñetas sin el
    símbolo, sus cuadros como «Cuadro: … | …» y cada nombre de empresa como «[empresa]»; aquí van las reglas que
    aplica el conversor."""
    carpeta = os.environ.get('CSG_FUENTES_NORMATIVAS', '').strip()
    if not carpeta:
        pytest.skip('sin CSG_FUENTES_NORMATIVAS: la copia oficial de la norma está fuera de git')
    n = _norma(registro)
    ruta = Path(carpeta) / n.fichero_local
    assert hashlib.sha256(ruta.read_bytes()).hexdigest() == n.sha256_texto
    lineas = ruta.read_text(encoding='utf-8').split('\n')
    completo = Path(__file__).resolve().parents[1] / 'config' / 'normativa' / 'pide_norma_criterios_2017_articulos.json'
    del_registro_completo = {r['clave'] for r in json.loads(completo.read_text(encoding='utf-8'))['reglas']}
    aplicadas = [r for r in n.reglas if r.clave not in del_registro_completo]
    assert len(aplicadas) >= 40, 'las reglas que aplica el conversor siguen en el registro'
    for r in aplicadas:
        trozos = []
        for rango in r.lineas.split(','):
            a, _, b = rango.strip().partition('-')
            trozos += [x for x in lineas[int(a) - 1:int(b or a)] if not _CABECERA.match(x)]
        assert re.sub(r'\s+', ' ', ' '.join(trozos)).strip() == r.cita_literal, r.clave


def test_112_la_metodologia_del_pide_para_el_corpus_del_asistente(registro):
    """072:RF-112 — «¿Cómo se elabora el PIDE?» se responde con las etapas de los arts. 6.2 y 11.6, cada paso con su
    artículo y sus formatos, y el estado «prepublicada» de la norma; cada regla de la norma va citada."""
    e = pp.ejemplo_metodologia_pide(registro)
    assert e['entrada'].startswith('¿Cómo se elabora el PIDE') and e['grupo'] == 'metodologia:pide'
    s = e['salida']
    assert ACTO in s and 'prepublicada' in s and 'art. 6.2' in s and 'art. 11.6' in s
    posiciones = [s.index(p['titulo']) for p in pp.pasos_de_la_norma(registro)]
    assert posiciones == sorted(posiciones), 'los pasos no van en el orden de la norma'
    assert f'PIDE:{ACTO} art. 14.1 (art. 14)' in e['citas'] and f'PIDE:{ACTO} art. 6.2' in e['citas']
    n = _norma(registro)
    assert all(r.citada and r.clave.startswith('pide.') for r in n.reglas) and n.estado_juridico == 'prepublicada'

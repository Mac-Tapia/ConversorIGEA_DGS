"""Las piezas sueltas de la auditoría del 2026-12-09, enganchadas a la web (108, 113, 027, 031, 086, 002).

Cada pieza tenía sus pruebas y ningún flujo la usaba, o la usaba desde la consola: el estudio VNR sin avance ni
cancelación, el dataset regulatorio y el del PIDE solo con una orden, la Tabla N.° 1 escrita y nunca leída, y la copia
de los datos que solo avisaba. Sin datos de ninguna empresa: espacios y ficheros de juguete en carpetas temporales.
"""
from __future__ import annotations

import ast
import inspect
import json
import types
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]


class Ctx:
    """Un contexto de trabajo de juguete: guarda el registro, el avance y las órdenes que lanzaría."""

    def __init__(self, cancelar_en: int | None = None, codigo: int = 0, al_lanzar=None):
        self.lineas, self.avance, self.ordenes = [], [], []
        self.cancelar_en, self.codigo, self.al_lanzar = cancelar_en, codigo, al_lanzar
        self.comprobaciones = 0

    def log(self, texto):
        self.lineas.append(str(texto))

    def progress(self, i, total, etiqueta=''):
        self.avance.append((i, total, etiqueta))

    def check_cancel(self):
        self.comprobaciones += 1
        if self.cancelar_en is not None and self.comprobaciones >= self.cancelar_en:
            raise RuntimeError('cancelado')

    def run_process(self, orden, **kw):
        self.ordenes.append([str(x) for x in orden])
        if self.al_lanzar is not None:
            self.al_lanzar(orden)
        return self.codigo


# --- 108:RF-149: el estudio VNR con avance y cancelación entre etapas ------------------------------------------------

def test_108_rf149_el_estudio_vnr_avanza_y_se_cancela_entre_etapas():
    """108:RF-149 — cada etapa (validación, SICODI, estudio y formatos) atiende la cancelación y dice su avance antes de
    empezar; cancelado, no empieza la siguiente."""
    from convertersmartgrid.presentacion.web import vnr_api

    assert vnr_api.ETAPAS_VNR == ('validación', 'SICODI', 'estudio', 'formatos')
    ctx = Ctx()
    for etapa in vnr_api.ETAPAS_VNR:
        vnr_api._etapa(ctx, etapa)
    assert ctx.avance == [(0, 4, 'validación'), (1, 4, 'SICODI'), (2, 4, 'estudio'), (3, 4, 'formatos')]
    cortado = Ctx(cancelar_en=2)
    vnr_api._etapa(cortado, 'validación')
    with pytest.raises(RuntimeError, match='cancelado'):
        vnr_api._etapa(cortado, 'SICODI')
    assert cortado.avance == [(0, 4, 'validación')]


def test_108_rf149_calcular_pasa_por_las_cuatro_etapas_en_orden():
    """108:RF-149 — el cálculo del estudio VNR (por sector y por sistema) llama a sus etapas en el orden del estudio."""
    from convertersmartgrid.presentacion.web import vnr_api

    fuente = inspect.getsource(vnr_api)
    arbol = ast.parse(fuente)
    etapas = [n.args[1].value for n in ast.walk(arbol) if isinstance(n, ast.Call)
              and getattr(n.func, 'id', None) == '_etapa' and len(n.args) == 2]
    assert etapas[:4] == list(vnr_api.ETAPAS_VNR) and etapas.count('formatos') == 2


# --- 113:RF-163, RF-164: el dataset regulatorio desde la web -----------------------------------------------------------

def _fuentes_con_informes(tmp_path: Path) -> Path:
    fuentes = tmp_path / 'fuentes'
    pdf = fuentes / 'corpus' / 'pit_supervision' / 'EMPRESA_X' / '2041-01' / 'informe.pdf'
    pdf.parent.mkdir(parents=True)
    pdf.write_bytes(b'%PDF-1.4 juguete')
    return fuentes


def test_113_rf163_el_trabajo_construye_el_dataset_con_la_herramienta(tmp_path):
    """113:RF-163, 116:RF-43 — el trabajo lanza ``tools/dataset_regulatorio.py`` con la carpeta de la supervisión del
    PIT del corpus y la base viva de la carpeta del dataset; sin informes, lo dice y no lanza nada."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    from convertersmartgrid.presentacion.web import entrenar_colab as ec
    from convertersmartgrid.presentacion.web.requisitos import UserError

    with pytest.raises(UserError, match='supervisión del PIT'):
        ec.construir_dataset_regulatorio(Ctx(), environ={dr.VARIABLE_FUENTES: str(tmp_path)})
    fuentes = _fuentes_con_informes(tmp_path)
    env = {dr.VARIABLE_FUENTES: str(fuentes)}
    assert ec.informes_de_supervision(env) == fuentes / 'corpus' / 'pit_supervision'
    ctx = Ctx()
    r = ec.construir_dataset_regulatorio(ctx, environ=env)
    orden = ctx.ordenes[0]
    assert orden[1].replace('\\', '/').endswith('tools/dataset_regulatorio.py')
    assert orden[orden.index('--informes') + 1] == str(fuentes / 'corpus' / 'pit_supervision')
    # 116:RF-43: desde el 2026-12-17, la base viva de la carpeta del dataset; cada construcción es una versión suya.
    base = Path(orden[orden.index('--base') + 1])
    assert base == fuentes and r['destino'] == str(base) and '--destino' not in orden
    assert Path(orden[orden.index('--output-json') + 1]).parent == fuentes          # el informe local, fuera
    with pytest.raises(UserError, match='código 2'):
        ec.construir_dataset_regulatorio(Ctx(codigo=2), environ=env)


def test_113_rf163_preparar_colab_lo_construye_antes_si_falta(tmp_path, monkeypatch):
    """113:RF-163, 113:RF-164 — sin dataset vigente y con informes, el paquete lo construye antes; sin informes, el
    aviso nombra el botón de la web y ninguna orden de la consola."""
    from convertersmartgrid.aplicacion import dataset_regulatorio as dr
    from convertersmartgrid.presentacion.web import entrenar_colab as ec

    llamadas = []
    monkeypatch.setattr(dr, 'vigente', lambda environ=None: None)
    monkeypatch.setattr(ec, 'informes_de_supervision', lambda environ=None: tmp_path)
    monkeypatch.setattr(ec, 'construir_dataset_regulatorio', lambda ctx, environ=None: llamadas.append(ctx) or {})
    ctx = Ctx()
    assert ec._regulatorio_en(ctx, tmp_path / 'regulatorio')['incluido'] is False
    assert len(llamadas) == 1
    monkeypatch.setattr(ec, 'informes_de_supervision', lambda environ=None: None)
    ctx = Ctx()
    ec._regulatorio_en(ctx, tmp_path / 'regulatorio')
    assert len(llamadas) == 1
    aviso = ' '.join(ctx.lineas)
    assert ec.BOTON_DATASET_REGULATORIO in aviso and 'tools/' not in aviso
    assert 'tools/' not in dr.frenaje_admitido({}) and ec.BOTON_DATASET_REGULATORIO in dr.frenaje_admitido({})


def test_113_rf163_el_tipo_de_trabajo_tiene_su_carril_su_modulo_y_su_ruta():
    """113:RF-163, 027:RF-83 — los dos trabajos de datasets van en el carril del aprendizaje, en su módulo, y la web
    tiene la ruta del botón y su llamada."""
    from convertersmartgrid.dominio.contratos_modulos import modulo
    from convertersmartgrid.presentacion.web import jobs

    for tipo in ('dataset_regulatorio', 'pide_dataset'):
        assert jobs.CARRIL_DE_TIPO[tipo] == 'aprendizaje' and tipo in modulo('aprendizaje').tipos
    app = (RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'app.py').read_text(encoding='utf-8')
    assert "'/api/workspaces/{wid}/entrenamiento/colab/dataset_regulatorio'" in app
    cliente = (RAIZ / 'frontend' / 'src' / 'api' / 'client.ts').read_text(encoding='utf-8')
    assert '/entrenamiento/colab/dataset_regulatorio' in cliente


# --- 027:RF-83, RF-84: el dataset del PIDE al registrar el PIDE vigente ------------------------------------------------

def test_027_rf83_el_pide_registrado_construye_su_dataset(tmp_path, monkeypatch):
    """027:RF-83 — el trabajo lee el PIDE registrado en una copia temporal y lanza ``tools/construir_dataset_pide.py``
    dos veces (el corpus y sus ejemplos) sobre una carpeta nueva del almacén de datasets."""
    from convertersmartgrid.aplicacion import fuentes_empresa as fe
    from convertersmartgrid.dominio import runtime_paths
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(runtime_paths, 'ruta_componente', lambda c, *p, **k: tmp_path / 'almacen' / c)

    raiz = tmp_path / 'espacio'
    raiz.mkdir()
    libro = tmp_path / 'PIDE_vigente.xlsx'
    libro.write_bytes(b'libro de juguete')
    fuente = fe.registrar(raiz, 'pide', libro, nombre=libro.name, periodo='2041')
    vistos = []
    ws = types.SimpleNamespace(root=raiz, id='a' * 16, name='espacio')
    ctx = Ctx(al_lanzar=lambda orden: vistos.append(sorted(p.name for p in Path(orden[orden.index('--raiz') + 1]).iterdir())))
    r = services.construir_dataset_pide(ws, ctx, fuente.id)
    assert len(ctx.ordenes) == 2 and ctx.ordenes[1][-1] == '--solo-ejemplos'
    assert ctx.ordenes[0][1].replace('\\', '/').endswith('tools/construir_dataset_pide.py')
    assert vistos[0] == [fe.ruta(raiz, fuente.id).name]                 # el expediente, en su copia temporal
    destino = Path(ctx.ordenes[0][ctx.ordenes[0].index('--destino') + 1])
    assert destino.name == r['destino'] and destino.parent.name == 'pide_dataset'
    with pytest.raises(services.UserError, match='código 1'):
        services.construir_dataset_pide(ws, Ctx(codigo=1), fuente.id)


def test_027_rf83_la_subida_de_un_pide_encadena_su_trabajo(tmp_path):
    """027:RF-83 — registrar una fuente llama a lo que la web encadena, con el espacio y la fuente; la web lo usa para
    el PIDE vigente."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from convertersmartgrid.presentacion.web.fuentes_api import registrar_rutas_fuentes

    app = FastAPI()
    ws = types.SimpleNamespace(root=tmp_path, id='b' * 16)
    llamadas = []

    def guardar(destino, subida):
        destino.write_bytes(subida.file.read())

    registrar_rutas_fuentes(app, ws_or_404=lambda wid: ws, guardar_subida=guardar,
                            al_registrar=lambda w, f: llamadas.append((w, f.clase)))
    with TestClient(app) as c:
        r = c.post(f'/api/workspaces/{ws.id}/fuentes', data={'clase': 'pide', 'periodo': '2041'},
                   files={'file': ('pide.xlsx', b'juguete')})
    assert r.status_code == 200, r.text
    assert llamadas == [(ws, 'pide')]
    fuente = (RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'app.py').read_text(encoding='utf-8')
    assert "submit(ws, 'pide_dataset'" in fuente and 'al_registrar=_al_registrar_fuente' in fuente


def test_027_rf84_sin_dataset_del_pide_se_avisa():
    """027:RF-84 — sin dataset del PIDE, el PIDE lo dice en sus avisos con cómo se construye, sin orden de consola."""
    from convertersmartgrid.presentacion.web import services

    assert 'registrar el PIDE vigente' in services.AVISO_SIN_DATASET_PIDE
    assert 'tools/' not in services.AVISO_SIN_DATASET_PIDE
    fuente = inspect.getsource(services)
    assert 'avisos.append(AVISO_SIN_DATASET_PIDE)' in fuente


# --- 031:RF-45: la Tabla N.° 1 en los formatos y el informe del PIDE ---------------------------------------------------

TABLA = {'columnas': ['Código', 'Nombre', 'Sector', 'Energía (MW.h) Año 00'], 'filas': [['S1', 'Uno', '2', 10.0],
                                                                                    ['Total', '', '', 10.0]],
         'nota': 'La información corresponde a lo ingresado a media tensión.'}


def test_031_rf45_el_pide_lee_la_tabla_n1_de_la_proyeccion(tmp_path):
    """031:RF-45 — los formatos del PIDE toman la Tabla N.° 1 que dejó la proyección del proyecto; con proyección y sin
    tabla, lo avisan; sin proyección, nada."""
    from convertersmartgrid.adaptadores.proyeccion_anual import ARCHIVO_TABLA_N1
    from convertersmartgrid.presentacion.web import services

    ws = types.SimpleNamespace(plans_dir=tmp_path / 'planes')
    avisos: list[str] = []
    assert services._tabla_n1_guardada(ws, 'P1', avisos) is None and avisos == []
    carpeta = services._carpeta_de_proyeccion(ws, 'P1')
    carpeta.mkdir(parents=True)
    assert services._tabla_n1_guardada(ws, 'P1', avisos) is None and 'Tabla N.° 1' in avisos[0]
    (carpeta / ARCHIVO_TABLA_N1).write_text(json.dumps({'tabla_n1': TABLA, 'por_sistema': []}), encoding='utf-8')
    assert services._tabla_n1_guardada(ws, 'P1', []) == TABLA


def test_031_rf45_el_informe_del_diagnostico_lleva_la_tabla_n1():
    """031:RF-45 — el informe del diagnóstico pone la Tabla N.° 1 tras el F01; sin ella, no añade nada."""
    from convertersmartgrid.adaptadores import informes_planeamiento as ip

    class Escritor:
        def __init__(self):
            self.hechos = []

        def __getattr__(self, nombre):
            return lambda *a, **k: self.hechos.append((nombre, a))

    estudio = types.SimpleNamespace(anio_base=2041, largo_plazo=(4,), calendario=lambda a: 2041 + int(a))
    for formatos, esperada in (({'filas': {}, 'huecos': [], 'tabla_n1': TABLA}, True),
                               ({'filas': {}, 'huecos': []}, False)):
        e = Escritor()
        ip._diagnostico(e, types.SimpleNamespace(estudio=estudio, formatos=formatos, metodo_proyeccion=None, anios=[]))
        titulos = [a[0] for n, a in e.hechos if n == 'titulo']
        assert ('Resumen de la proyección por sistema (Tabla N.° 1)' in titulos) is esperada
        if esperada:
            assert ('tabla', (TABLA['columnas'], [['S1', 'Uno', '2', ip._texto(10.0)], ['Total', '', '', ip._texto(10.0)]])) \
                in e.hechos


# --- 086:RF-189: la copia de los datos desde el mantenimiento diario ----------------------------------------------------

def test_086_rf189_el_mantenimiento_lanza_la_copia_vencida(tmp_path, monkeypatch):
    """086:RF-189 — con la copia vencida y su carpeta recordada, el mantenimiento diario la lanza como trabajo; sin
    carpeta, con trabajos en curso o al día, no lanza nada. Los avisos no mandan a la consola."""
    from convertersmartgrid.presentacion.web import copia_datos as copia
    from convertersmartgrid.presentacion.web import copia_datos_api as api

    carpeta = tmp_path / 'copias'
    carpeta.mkdir()
    ws = types.SimpleNamespace(id='c' * 16)
    store = types.SimpleNamespace(list=lambda: [{'id': ws.id}], get=lambda wid: ws if wid == ws.id else None)
    lanzados = []

    def submit(w, tipo, titulo, fn):
        lanzados.append((w, tipo, titulo))
        return {'id': 'j1'}

    def correr(**kw):
        return api.copia_si_vence(store=store, submit=submit, raiz_datos=tmp_path / 'datos', **kw)

    monkeypatch.setattr(copia, 'carpeta_recordada', lambda: None)
    assert correr(en_curso=lambda: 0) is None
    monkeypatch.setattr(copia, 'carpeta_recordada', lambda: carpeta)
    monkeypatch.setattr(copia, 'estado_copia', lambda raiz, destino=None: {'vencida': True})
    assert correr(en_curso=lambda: 1) is None
    assert correr(en_curso=lambda: 0) == {'id': 'j1'} and lanzados == [(ws, api.KIND, lanzados[0][2])]
    monkeypatch.setattr(copia, 'estado_copia', lambda raiz, destino=None: {'vencida': False})
    assert correr(en_curso=lambda: 0) is None and len(lanzados) == 1
    monkeypatch.undo()
    aviso = copia.estado_copia(tmp_path / 'vacia', destino=tmp_path / 'sin_copias')['aviso']
    assert 'tools/' not in aviso and 'Hacer una copia ahora' in aviso


def test_086_rf189_la_revision_diaria_llama_a_la_copia_despues(tmp_path):
    """086:RF-189 — la revisión diaria, cuando corre, llama después a la copia; aplazada, no."""
    from convertersmartgrid.presentacion.web.retencion import RetencionDiaria

    store = types.SimpleNamespace(root=tmp_path / 'espacios')
    llamadas = []
    jobs = types.SimpleNamespace(mantenimiento_si_libre=lambda fn: {'estado': 'completada'})
    r = RetencionDiaria(store, jobs, despues=lambda: llamadas.append(1) or 'lanzada')
    assert r.revisar_si_vence()['copia_datos'] == 'lanzada' and llamadas == [1]
    ocupado = RetencionDiaria(store, types.SimpleNamespace(mantenimiento_si_libre=lambda fn: None),
                              despues=lambda: llamadas.append(2))
    assert ocupado.revisar_si_vence()['estado'] == 'aplazada' and llamadas == [1]
    app = (RAIZ / 'src' / 'convertersmartgrid' / 'presentacion' / 'web' / 'app.py').read_text(encoding='utf-8')
    assert 'despues=lambda: copia_si_vence(' in app


# --- 002:RF-65: el contrato declara lo que de verdad se lee ------------------------------------------------------------

def test_002_rf65_el_contrato_declara_los_consumos_reales():
    """002:RF-65 — el VAD lee del PIDE, el PIDE de las obras y del largo plazo, el largo plazo del PIDE, la proyección de
    la calibración y el gemelo de la calibración y de las obras; el PIT ya no dice consumir del PIDE, ni el PIDE del PIT
    o del VAD, ni el largo plazo del VAD."""
    from convertersmartgrid.dominio.contratos_modulos import modulo

    def origenes(nombre):
        return {e.origen for e in modulo(nombre).entradas}

    assert 'modulo:pide' in origenes('vad')
    assert {'modulo:obras', 'modulo:largo_plazo'} <= origenes('pide')
    assert 'modulo:pide' in origenes('largo_plazo')
    assert 'modulo:calibracion' in origenes('proyeccion')
    assert {'modulo:calibracion', 'modulo:obras'} <= origenes('gemelo')
    vinculos = json.loads((RAIZ / 'config' / 'modulos' / 'vinculos.json').read_text(encoding='utf-8'))['modulos']

    def consume(nombre):
        return {c['modulo'] for c in vinculos[nombre]['consume_de']}

    assert 'pide' not in consume('pit') and not {'pit', 'vad'} & consume('pide') and 'vad' not in consume('largo_plazo')

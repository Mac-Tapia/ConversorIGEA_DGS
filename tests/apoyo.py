"""Auxiliares compartidos por varias pruebas.

Estaban copiados: ``_module`` (cargar un script de ``tools/``) en cuatro ficheros y
``_wait`` (esperar a un trabajo de la API) en dos, con plazos distintos sin motivo.
"""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from contextlib import contextmanager
import time
from pathlib import Path
from types import ModuleType

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
WEB = Path(__file__).resolve().parents[1] / 'src' / 'convertersmartgrid' / 'presentacion' / 'web'


def fuente_servicios_web() -> str:
    """El texto de los servicios de la web: la fachada ``services.py`` y los módulos en que se partió (auditoría D.1,
    2026-11-24). Las pruebas que leen el código de los servicios lo leen entero, esté la función donde esté; los
    ``from __future__`` de cada módulo se quitan para que el conjunto se pueda analizar como un solo módulo."""
    partes = [WEB / 'services.py', *sorted(WEB.glob('servicios_*.py'))]
    textos = [p.read_text(encoding='utf-8') for p in partes]
    return textos[0] + ''.join('\n' + re.sub(r'(?m)^from __future__ import annotations\n', '', t) for t in textos[1:])


def bloque_de_tarea(texto: str, tarea: str) -> str | None:
    """El texto de la tarea ``tarea`` (``'T25'``) de un tasks.md, abierta o cerrada; ``None`` si no está.

    Las pruebas de los conjuntos de la 047 buscaban «- [ ] T25.» y cada una caía al cerrar su tarea: el 2026-11-24 la
    047q pasó y al cerrar de la T8 a la T25 fallaron las dieciséis a la vez."""
    m = re.search(rf'^- \[[ x]\] {re.escape(tarea)}\.', texto, re.M)
    return None if m is None else texto[m.end():].split('\n- [', 1)[0]


#: Carpeta que deja ``tools/aceptacion_nativa.py`` con lecturas e informes de DIgSILENT real (044, 045, 048 y
#: 049, T4). Las pruebas no se conectan a DIgSILENT (084:RF-21): releen esa evidencia, comprueban sus huellas
#: y vuelven a calcular los veredictos. Sin la variable se omiten, como las de los TXT reales con ``CSG_*``.
VARIABLE_EVIDENCIA_NATIVA = 'CSG_EVIDENCIA_NATIVA'


def evidencia_nativa(etapa: str):
    """(guion, carpeta, manifiesto, veredictos) de la evidencia nativa; se omite sin ella."""
    import json

    import pytest

    ruta = os.environ.get(VARIABLE_EVIDENCIA_NATIVA, '').strip()
    if not ruta:
        pytest.skip(f'Defina {VARIABLE_EVIDENCIA_NATIVA} con la carpeta de tools/aceptacion_nativa.py')
    guion = cargar_herramienta('aceptacion_nativa.py', 'aceptacion_nativa_evidencia', tools_en_path=True)
    carpeta = Path(ruta)
    manifiesto = json.loads((carpeta / guion.MANIFIESTO).read_text(encoding='utf-8'))
    assert manifiesto.get('schema') == guion.ESQUEMA
    assert guion.comprobar_huellas(carpeta, manifiesto) == [], 'la evidencia cambió desde que se escribió'
    assert manifiesto.get(etapa), f'la evidencia no tiene la etapa «{etapa}»'
    perfil = manifiesto.get('perfil')
    return guion, carpeta, manifiesto, guion.veredictos(carpeta, manifiesto, Path(perfil) if perfil else None)


def contexto_nativo(project: str, feeders: list[str] | tuple[str, ...], action: str) -> dict:
    """Contexto mínimo pero firmado para planes unitarios que llegan al ``main``."""
    from convertersmartgrid.dominio.native_action import build_native_action_context

    return build_native_action_context({'project': project}, project, feeders, action)


def espacio_txt_custodiado(raiz: Path, *, seed: int = 7801,
                          feeder_name: str | None = None):
    """Carga/convierte TXT sintéticos por la vía canónica, sin motor nativo.

    La identidad, selección, recibo y sidecars son los del productor de la web.
    ``feeder_name`` solo renombra el identificador generado antes de custodiarlo,
    para las pruebas que necesitan un rótulo concreto; no cambia sus parámetros.
    """
    from types import SimpleNamespace
    import threading

    from convertersmartgrid.presentacion.web import services
    from convertersmartgrid.presentacion.web.workspace import Workspace
    from synthetic_export import ExportSpec, write_export

    spec = ExportSpec(feeders=1, sections_per_feeder=6, loads_per_feeder=3, seed=seed)
    paths = write_export(spec, raiz / 'entrada_sintetica')
    if feeder_name is not None:
        for path in paths:
            path.write_text(path.read_text(encoding='utf-8').replace(spec.network_id(1), feeder_name),
                            encoding='utf-8')
    ws = Workspace(id=raiz.name, root=raiz)
    ws.options.update(input_mode='txt', include_geography=False, workers=1)
    for slot, path in zip(('red', 'loads', 'equipment'), paths, strict=True):
        ws.set_input(slot, path, origin='prueba_sintetica')
    ctx = SimpleNamespace(log=lambda *_: None, check_cancel=lambda: None,
                          progress=lambda *_: None, cancel=threading.Event())
    services.load_dataset(ws, ctx)
    services.convert(ws, ctx, ws.dataset.feeder_ids(), all_feeders=False)
    return ws


def vincular_proyecto(client, wid: str, project: str, feeders, *,
                      sin_verificar: tuple[str, ...] = ()) -> None:
    """Registra en un workspace de prueba el proyecto releído para su fuente activa.

    Con el «Caso base» de cada alimentador verificado (spec 015), salvo los de
    ``sin_verificar``.
    """
    from convertersmartgrid.adaptadores.powerfactory_binding import PowerFactoryProjectBinding

    project = str(project or '').strip()
    if not project:
        return
    ws = client.app.state.store.get(wid)
    assert ws is not None
    requested = {str(feeder).strip() for feeder in feeders if str(feeder).strip()}
    previous = (ws.pf_project_bindings.get(project) or {}).get('feeders') or []
    bound = tuple(sorted(requested | {str(feeder) for feeder in previous}))
    ws.active_run_id = 'web-test-run'
    ws.loaded_run_id = 'web-test-run'
    ws.loaded_source_mode = 'txt'
    ws.loaded_source_fingerprint = 'f' * 64
    binding = PowerFactoryProjectBinding(
        project=project, folder='ConverterSmartGrid', source_run_id='web-test-run',
        source_mode='txt', source_fingerprint='f' * 64, feeders=bound,
        dgs_sha256={feeder: 'd' * 64 for feeder in bound},
        native_inventory_sha256='n' * 64,
        native_reread={'status': 'VERIFICADO_PERSISTENCIA', 'caso_base': {
            feeder: ({'status': 'NO_VERIFICADO', 'fallos': ['flujo']} if feeder in sin_verificar
                     else {'status': 'VERIFICADO', 'fallos': []})
            for feeder in bound}},
        accepted_at=1.0,
    )
    ws.pf_project_bindings[project] = binding.as_dict()


def cargar_herramienta(fichero: str, nombre: str | None = None, *,
                       tools_en_path: bool = False) -> ModuleType:
    """Importa ``tools/<fichero>`` como módulo, sin que ``tools/`` sea un paquete.

    ``tools_en_path`` deja ``tools/`` en ``sys.path`` mientras se ejecuta el módulo,
    para los scripts que importan a sus vecinos.
    """
    path = TOOLS / fichero
    spec = importlib.util.spec_from_file_location(nombre or path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    if tools_en_path:
        sys.path.insert(0, str(TOOLS))
    try:
        spec.loader.exec_module(module)
    finally:
        if tools_en_path:
            sys.path.remove(str(TOOLS))
    return module


#: Estados en que un trabajo ya no cambia.
TERMINALES = ('done', 'parcial', 'no_converge', 'failed', 'cancelled', 'interrumpido')
#: B17: ninguna prueba espera trabajo real con un tope fijo corto, porque una puerta siempre corre con carga. Se espera
#: por estado y por avance: falla si el trabajo deja de avanzar en ``SIN_AVANCE_S`` o si pasa el tope total.
SIN_AVANCE_S = 120.0
TOPE_TRABAJO_S = 900.0


def esperar_trabajo(client, job: dict, timeout: float = SIN_AVANCE_S, *, tope: float = TOPE_TRABAJO_S,
                    pausa: float = 0.05) -> dict:
    """Espera a que un trabajo de la API termine y devuelve su estado final.

    ``timeout`` es la ventana sin avance: si en ese tiempo no cambian ni su estado ni su progreso, la espera falla y dice
    en qué se quedó. El tope total es ``tope`` (o ``timeout``, si es mayor), para un trabajo que avanza sin terminar.
    """
    # La web pudo responder un error en vez de un trabajo: se dice cuál. En la suite completa del 2026-11-10 solo
    # quedó «KeyError: 'id'» y no se supo qué había respondido.
    assert isinstance(job, dict) and 'id' in job, f'la web no devolvió un trabajo: {job!r}'
    nombre = job.get('title', job['id'])
    inicio = ultimo_cambio = time.monotonic()
    firma = None
    while True:
        state = client.get(f"/api/jobs/{job['id']}").json()
        if state['status'] in TERMINALES:
            return state
        ahora = time.monotonic()
        actual = (state['status'], repr(state.get('progress')), state.get('started_at'))
        if actual != firma:
            firma, ultimo_cambio = actual, ahora
        if ahora - ultimo_cambio > timeout:
            raise AssertionError(f'el trabajo {nombre} no avanzó en {timeout} s: sigue «{state["status"]}» con el '
                                 f'progreso {state.get("progress")!r}')
        if ahora - inicio > max(tope, timeout):
            raise AssertionError(f'el trabajo {nombre} avanzaba pero no terminó en {max(tope, timeout)} s: '
                                 f'«{state["status"]}», {state.get("progress")!r}')
        time.sleep(pausa)


#: Códigos de alimentador del perfil (letras de la SET y tres cifras) y SET por número o por siglas.
_CODIGO_ALIMENTADOR = re.compile(r'(?<![A-Za-z0-9])([A-Z]{2,5})(\d)\d(\d)(?![A-Za-z0-9])')
_SET_NUMERO = re.compile(r'(?<![A-Za-z0-9])SET (\d\d)(?!\d)')
_SET_SIGLAS = re.compile(r'(?<![A-Za-z0-9])SET [A-Z]([A-Z]+)(?![A-Za-z0-9])')


def anonimizar_codigos(texto: str) -> str:
    """Los códigos de un perfil real como los inventados de las pruebas, con la misma regla y sin nombrarlos.

    LIMPIEZA-CODIGOS (2026-11-22): el repositorio es público y sus pruebas no escriben los códigos reales de
    alimentador ni de SET; el perfil de la distribuidora de prueba (E1 de ``test_sin_nombres_reales``) sí los trae,
    porque es su tabla. Las pruebas que comprueban esa tabla la leen a través de esta regla: la segunda cifra del
    alimentador pasa a 9 (las siglas y el nivel de tensión de la primera cifra se conservan), la SET por número
    suma 40 y la SET por siglas cambia su primera letra por Q. Ningún código del perfil tiene un 9 en la segunda
    cifra ni una SET por encima de la 59, así que la regla no confunde dos alimentadores ni dos SET.
    """
    texto = _CODIGO_ALIMENTADOR.sub(lambda m: m.group(1) + m.group(2) + '9' + m.group(3), texto)
    texto = _SET_NUMERO.sub(lambda m: f'SET {int(m.group(1)) + 40}', texto)
    return _SET_SIGLAS.sub(lambda m: 'SET Q' + m.group(1), texto)


#: Lista local de términos que el repositorio público no escribe (la misma del checklist de integración), fuera de git.
VARIABLE_TERMINOS = 'CSG_TERMINOS_PROHIBIDOS'


def codigo_real(inventado: str) -> str:
    """El código real del que ``inventado`` es la versión de las pruebas (la regla de :func:`anonimizar_codigos`).

    Las pruebas con datos reales (``CSG_RED``, ``CSG_DEMANDA_DIR``…) necesitan el alimentador real, y el repositorio
    público solo escribe su versión inventada. El real sale de la lista local de ``CSG_TERMINOS_PROHIBIDOS``: el único
    código con las mismas siglas y las mismas cifras salvo la segunda. Sin la lista, la prueba se omite como las que
    no tienen sus datos, y la suite no se da por buena.
    """
    import json

    import pytest

    ruta = os.environ.get(VARIABLE_TERMINOS, '').strip()
    if not ruta or not Path(ruta).is_file():
        pytest.skip(f'Defina {VARIABLE_TERMINOS} con la lista local de términos: da el código real de {inventado}')
    m = re.fullmatch(r'([A-Za-z]+)(\d)9(\d*)', inventado)
    assert m, f'{inventado} no es un código inventado de las pruebas (segunda cifra 9)'
    patron = re.compile(re.escape(m.group(1)) + m.group(2) + r'\d' + m.group(3), re.I)
    lista = json.loads(Path(ruta).read_text(encoding='utf-8')).get('codigo de alimentador o SET', [])
    reales = [c for c in lista if patron.fullmatch(c) and c[len(m.group(1)) + 1] != '9']
    assert len(reales) == 1, f'{inventado}: {len(reales)} códigos reales posibles en la lista local'
    return reales[0].lower() if inventado.islower() else reales[0]


def perfiles_anonimizados(destino: Path) -> Path:
    """Copia de ``config/perfiles`` con sus códigos pasados por :func:`anonimizar_codigos`; devuelve la carpeta."""
    destino.mkdir(parents=True, exist_ok=True)
    for origen in (Path(__file__).resolve().parents[1] / 'config' / 'perfiles').glob('*.json'):
        (destino / origen.name).write_text(anonimizar_codigos(origen.read_text(encoding='utf-8')), encoding='utf-8')
    return destino


def contrato_fisico() -> dict:
    """Lo que un grafo versión 3 declara de su física (045:RF-3), para las redes sintéticas."""
    from convertersmartgrid.adaptadores.digital_twin.contratos_fisicos import CONTROLES_LDF, REPRESENTACION

    return {'alcance_fisico': {'representacion': REPRESENTACION, 'no_representados': {}},
            'controles': {'comldf': dict.fromkeys(CONTROLES_LDF, 0)}}


#: Segundos que una prueba que entrena espera su turno de GPU antes de fallar diciendo quién la tiene.
ESPERA_TURNO_GPU_S = 1800.0


@contextmanager
def turno_gpu_esperando(nombre: str, limite_s: float | None = None, pausa_s: float = 5.0):
    """El turno común de la GPU para una prueba que entrena, esperando a que lo suelte otro (043:RF-6).

    Una prueba que llama a ``oraculo.entrenar`` sin turno reabre su candidato en un hijo que sí lo pide
    (043:RF-5): con otro proceso en la GPU, el hijo lo encontraba ocupado, el candidato no se promovía y
    seis pruebas fallaban sin decir por qué (2026-11-03). Como un lanzador de ``tools/``, la prueba toma el
    turno y el hijo lo hereda; si no llega en ``limite_s`` (``CSG_GPU_ESPERA_S``), falla con «GPU ocupada».
    """
    from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

    limite = float(os.environ.get('CSG_GPU_ESPERA_S', ESPERA_TURNO_GPU_S)) if limite_s is None else limite_s
    fin = time.monotonic() + limite
    while True:
        turno = turno_gpu(nombre)
        try:
            turno.__enter__()
        except RuntimeError as exc:
            if 'GPU ocupada' not in str(exc) or time.monotonic() >= fin:
                raise
            time.sleep(pausa_s)
            continue
        break
    try:
        yield
    finally:
        turno.__exit__(None, None, None)


def activar_perfil_de_referencia(mp, carpeta: Path) -> Path:
    """086:RF-178: el perfil activo hereda ``config/perfiles/referencia.json``, con los criterios que el código traía fijos.

    Las pruebas escritas antes del 2026-12-05 contaban con el 3 % de crecimiento, el margen sin tasa de 1,25, las
    secciones AAAC y el radio de la SET nueva del código; ahora son del perfil, y con el de referencia dan lo mismo.
    """
    from convertersmartgrid.dominio.perfil_empresa import VARIABLE_RUTA

    activo = Path(carpeta) / 'perfil_empresa.json'
    activo.write_text('{"perfil": "referencia"}', encoding='utf-8')
    mp.setenv(VARIABLE_RUTA, str(activo))
    return activo

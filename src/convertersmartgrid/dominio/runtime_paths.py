"""Raíces externas de ejecución y custodia de temporales (spec 065).

Un worktree bajo .worktrees no convierte a su padre en un almacén externo: se
resuelve también el checkout primario antes de elegir staging y limpiar scratch.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import time
from typing import Iterator, Mapping
import uuid

#: El identificador estable de la instalación (086:RF-7), fuera de git: es de cada máquina.
FICHERO_INSTALACION = '.convertersmartgrid-instalacion.json'
#: Carpeta del paquete instalado que repite la forma del repositorio (``tools/``, ``config/``, ``frontend/dist/``),
#: con lo que ``config/entrega.json`` deja entrar. La rellena solo ``tools/construir_candidato.py`` (086:RF-36).
CARPETA_PROGRAMA = '_programa'
#: Dónde guarda una instalación lo que cambia en cada empresa; sin ella, en la carpeta del usuario.
VARIABLE_DATOS = 'CSG_DATOS_HOME'


def es_programa_instalado(raiz: Path) -> bool:
    """Si ``raiz`` es la carpeta de recursos de un paquete instalado, y no un árbol de desarrollo."""
    return raiz.name == CARPETA_PROGRAMA and raiz.parent.name == 'convertersmartgrid'


def raiz_programa() -> Path:
    """Lo que se lee y no cambia: guiones, plantillas, front compilado (086:RF-36).

    Un wheel en ``site-packages`` no tiene ``parents[2]/tools``: fuera del repositorio cada guion, cada
    fichero de ``config/`` y el front daban «no existe» en la primera orden, ya en casa del cliente.
    En un árbol de desarrollo sigue siendo la raíz del repositorio.
    """
    paquete = Path(__file__).resolve().parents[1]
    instalado = paquete / CARPETA_PROGRAMA
    return instalado if instalado.is_dir() else paquete.parents[1]


def raiz_local(programa: Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """Lo que se escribe en cada instalación: perfil, alias y catálogos, con ``config/`` e ``input/`` (086:RF-38).

    Actualizar sustituye la carpeta del programa, que puede además no admitir escritura: si el perfil de la
    empresa viviera dentro, la primera actualización se lo llevaría. En desarrollo es el propio repositorio.
    """
    env = os.environ if environ is None else environ
    raiz = raiz_programa() if programa is None else Path(programa)
    if not es_programa_instalado(raiz):
        # 106:RF-17: durante la suite, el config/ e input/ locales del checkout real son una carpeta vacía de la
        # sesión. Con el perfil_empresa.json de una distribuidora real (o su catálogo de input/), una prueba pasaba en esta
        # máquina y fallaba en otra (P13); la que necesite uno lo fija ella.
        return raiz_de_datos_heredados(raiz, env)
    otra = str(env.get(VARIABLE_DATOS) or '').strip()
    if otra:
        return Path(otra)
    base = env.get('LOCALAPPDATA') or env.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share'
    return Path(base) / 'ConverterSmartGrid' / 'datos'


def _primario(checkout: Path) -> Path:
    marker = checkout / '.git'
    if marker.is_file():
        text = marker.read_text(encoding='utf-8').strip()
        if text.startswith('gitdir:'):
            gitdir = (checkout / text.partition(':')[2].strip()).resolve()
            common = gitdir / 'commondir'
            if common.is_file():
                return (gitdir / common.read_text(encoding='utf-8').strip()).resolve().parent
    return checkout


def _externa(path: Path, checkout: Path, primario: Path) -> Path:
    absolute = path.expanduser().resolve()
    if any(absolute == root or absolute.is_relative_to(root) for root in (checkout, primario)):
        raise ValueError(f'La raíz temporal debe quedar fuera del código: {absolute}')
    return absolute


@dataclass(frozen=True)
class RutasRuntime:
    checkout: Path
    primario: Path
    identidad: str
    runtime: Path
    cache: Path
    temporales: Path

    def staging_para(self, destino: Path) -> Path:
        """Publicar por rename exige el mismo volumen, también en Windows.

        Otra unidad o una ruta de red no tiene raíz runtime propia: el temporal va junto al
        destino (086:RF-8). Antes se negaba, y un informe a ``\\\\servidor\\recurso`` fallaba al final
        de la corrida, con todo el cálculo ya hecho.
        """
        destination = destino.resolve()
        for base in (self.runtime, self.cache.parent):
            if os.path.normcase(destination.anchor) == os.path.normcase(base.anchor) and \
                    _mismo_dispositivo(destination.parent, base):
                return base / 'staging'
        return destination.parent


def _dispositivo(ruta: Path) -> int | None:
    """El dispositivo de ``ruta`` o de su antecesor más cercano que exista; None si no se lee."""
    for candidata in (ruta, *ruta.parents):
        try:
            return os.stat(candidata).st_dev
        except OSError:
            continue
    return None


def _mismo_dispositivo(a: Path, b: Path) -> bool:
    """086:RF-8: la raíz no basta en POSIX, donde todo cuelga de «/». El 2026-11-28 en Colab el destino estaba en
    Google Drive (``/content/drive``, otro sistema de ficheros) y el temporal en el disco de Colab: ``replace`` no
    mueve entre dispositivos y MASAC murió al publicar su manifiesto. Sin leer el dispositivo se supone el mismo,
    como antes."""
    da, db = _dispositivo(a), _dispositivo(b)
    return da is None or db is None or da == db


def _identidad_por_ruta(root: Path) -> str:
    """La identidad de antes de 086:RF-7; una instalación existente la conserva como la suya."""
    spelling = root.as_posix().casefold() if os.name == 'nt' else root.as_posix()
    return hashlib.sha256(spelling.encode('utf-8')).hexdigest()[:16]


def _leer_instalacion(root: Path) -> dict | None:
    """El fichero de identidad; uno ilegible no cambia la identidad a una nueva y vacía."""
    try:
        datos = json.loads((root / FICHERO_INSTALACION).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if isinstance(datos, dict) and re.fullmatch('[a-f0-9]{16,32}', str(datos.get('id') or '')):
        return datos
    return None


def fijar_identidad(paths: RutasRuntime, *, runtime_propio: bool = True) -> dict:
    """Deja escrita la identidad de esta instalación, una sola vez (086:RF-7).

    Va junto al programa porque desde ahí se calcula la raíz de datos: dentro de ella no se
    encontraría sin saber ya la identidad. Se queda con la que ya calculaba, de modo que la
    instalación existente sigue en su raíz sin mover un fichero, y desde entonces renombrar la
    carpeta no le cambia los datos. En la raíz de datos queda otra copia, que dice de quién son.
    """
    # Instalado, «junto al programa» no sirve: actualizar sustituye esa carpeta y la identidad se perdería.
    junto = raiz_local(paths.checkout)
    existente = _leer_instalacion(junto)
    datos = existente or {'version': 1, 'id': paths.identidad, 'creada': time.time()}
    if existente is None and runtime_propio:
        datos['runtime'] = str(paths.runtime)
    for carpeta in (junto, paths.runtime):
        ruta = carpeta / FICHERO_INSTALACION
        if carpeta == junto and existente is not None:
            continue
        if carpeta == paths.runtime and ruta.is_file():
            continue
        temporal = ruta.with_name(f'{ruta.name}.{uuid.uuid4().hex[:8]}')
        try:
            carpeta.mkdir(parents=True, exist_ok=True)
            with temporal.open('w', encoding='utf-8') as destino:
                destino.write(json.dumps(datos, ensure_ascii=False, indent=2) + '\n')
                destino.flush()
                os.fsync(destino.fileno())
            os.replace(temporal, ruta)
        except OSError:
            # Una carpeta de programa de solo lectura no impide trabajar: la ruta sigue dando la identidad.
            temporal.unlink(missing_ok=True)
    return datos


def rutas_runtime(checkout: Path | None = None,
                  environ: Mapping[str, str] | None = None) -> RutasRuntime:
    """Calcula rutas sin crear carpetas ni cambiar el entorno del llamador."""
    env = os.environ if environ is None else environ
    root = (checkout or raiz_programa()).resolve()
    primary = _primario(root)
    instalado = es_programa_instalado(root)
    # Instalada, la identidad y los datos cuelgan de la carpeta de datos: la del programa se sustituye al actualizar.
    junto = raiz_local(root, env).resolve() if instalado else root
    instalacion = _leer_instalacion(junto)
    identity = instalacion['id'] if instalacion else _identidad_por_ruta(junto)
    default_runtime = junto / 'runtime' if instalado else primary.parent / '.convertersmartgrid-runtime' / identity
    # Movida a otra carpeta madre sin sus datos, la raíz sigue donde estaba: la anotada.
    anotada = Path(str((instalacion or {}).get('runtime') or ''))
    if instalacion and instalacion.get('runtime') and not default_runtime.is_dir() and anotada.is_dir():
        default_runtime = anotada
    runtime = _externa(Path(env.get('CSG_RUNTIME_HOME') or default_runtime), root, primary)
    local = Path(env.get('LOCALAPPDATA') or env.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    cache = _externa(Path(env.get('CSG_CACHE_HOME') or local / 'ConverterSmartGrid' / identity / 'cache'), root, primary)
    temporary = _externa(Path(env.get('CSG_TEMP_HOME') or runtime / 'tmp'), root, primary)
    return RutasRuntime(root, primary, identity, runtime, cache, temporary)


def raiz_datos_web(programa: Path | None = None) -> Path:
    """Dónde viven los espacios de la web: ``CSG_WEB_DATA`` o la carpeta de ejecución (065:RF-10).

    Está aquí, y no solo en ``web.workspace``, porque el asistente y el gemelo guardan sus
    modelos junto a los espacios y no deben importar la presentación para saber dónde (002:RF-2).
    """
    env = os.environ.get('CSG_WEB_DATA', '').strip()
    return Path(env) if env else rutas_runtime(programa or raiz_programa()).runtime / 'data' / 'web'


#: La carpeta de datos de la sesión de pytest que fija ``tests/conftest.py`` (106:RF-16, RF-17); fuera de pytest no existe.
VARIABLE_SUITE = 'CSG_SUITE_DATOS'


#: Dónde se cargó de verdad este paquete, fijado al importarlo: una prueba que simula otro checkout sustituyendo
#: ``__file__``, ``raiz_programa`` o ``project_root`` (test_dominio_numeros_medidos lo hace con ``__file__``) usa el suyo.
_PAQUETE_CARGADO = Path(__file__).resolve().parents[1]


def _arboles_reales() -> set[Path]:
    """El árbol de donde se cargó este paquete y su checkout primario (106:RF-17)."""
    arbol = _PAQUETE_CARGADO.parents[1]
    return {arbol, _primario(arbol), _PAQUETE_CARGADO / CARPETA_PROGRAMA}


def raiz_de_datos_heredados(programa: Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """Bajo qué carpeta se buscan los datos locales de una instalación: su ``output/`` y, por :func:`raiz_local`, su
    ``config/`` e ``input/`` locales (106:RF-17).

    Es la del programa, salvo durante la suite si ese programa es el checkout real (el que se prueba o su primario):
    entonces es una carpeta de la sesión, vacía. 2026-11-13: en el árbol principal, ``raices_de_datos()`` daba
    ``output/web`` (19,1 GB y 8 533 ficheros del usuario) como raíz heredada, y dos pruebas de la copia de datos la
    copiaban a tmp hasta vencer su plazo; en un worktree limpio no existe y pasaban, y ninguna puerta lo vio. Un
    checkout que la prueba simule en otra carpeta conserva el suyo, y fuera de pytest nada cambia.
    """
    base = Path(programa) if programa is not None else raiz_programa()
    suite = str((os.environ if environ is None else environ).get(VARIABLE_SUITE) or '').strip()
    if suite and base.resolve() in _arboles_reales():
        return Path(suite) / 'checkout'
    return base


def raiz_componente(nombre: str, variable: str, programa: Path | None = None) -> Path:
    """Mantiene los modelos/episodios heredados hasta una migración explícita (065:RF-12)."""
    env = os.environ.get(variable, '').strip()
    if env:
        return Path(env)
    # 039:RF-39: ``_empresa``, el registro común de la empresa (las correcciones de sus medidores), como el del gemelo.
    if nombre not in ('_asistente', '_digital_twin', '_empresa'):
        raise ValueError('Componente de datos no reconocido.')
    legacy = raiz_de_datos_heredados(programa) / 'output' / 'web' / nombre
    if not os.environ.get('CSG_WEB_DATA', '').strip() and legacy.is_dir():
        return legacy
    return raiz_datos_web(programa) / nombre


def configurar_entorno(checkout: Path | None = None) -> RutasRuntime:
    """Configura este proceso y sus hijos antes de importar motores y librerías."""
    try:
        anteriores = json.loads(os.environ.get('CSG_RUTAS_AUTOMATICAS', '{}'))
    except ValueError:
        anteriores = {}
    if not isinstance(anteriores, dict):
        anteriores = {}
    inputs = dict(os.environ)
    for name in ('CSG_RUNTIME_HOME', 'CSG_CACHE_HOME', 'CSG_TEMP_HOME'):
        if inputs.get(name) == anteriores.get(name):
            inputs.pop(name, None)
    paths = rutas_runtime(checkout, inputs)
    fijar_identidad(paths, runtime_propio=not inputs.get('CSG_RUNTIME_HOME'))
    paths.temporales.mkdir(parents=True, exist_ok=True)
    paths.cache.mkdir(parents=True, exist_ok=True)
    os.environ.update(CSG_RUNTIME_HOME=str(paths.runtime), CSG_CACHE_HOME=str(paths.cache),
                      CSG_TEMP_HOME=str(paths.temporales), PYTHONDONTWRITEBYTECODE='1')
    for name in ('TEMP', 'TMP', 'TMPDIR'):
        os.environ[name] = str(paths.temporales)
    automaticas = {name: str(value) for name, value in {
        'CSG_RUNTIME_HOME': paths.runtime, 'CSG_CACHE_HOME': paths.cache,
        'CSG_TEMP_HOME': paths.temporales,
    }.items() if not inputs.get(name)}
    # Con un prefijo, Python deja de mirar los .pyc que el instalador compiló, y sin poder escribir nada
    # recompilaría pandas y compañía en cada arranque y en cada guion.
    instalado = es_programa_instalado(paths.checkout)
    for name, relative in {
        **({} if instalado else {'PYTHONPYCACHEPREFIX': 'python'}), 'RUFF_CACHE_DIR': 'ruff',
        'npm_config_cache': 'npm', 'TORCH_HOME': 'torch',
        'TORCHINDUCTOR_CACHE_DIR': 'torchinductor', 'TRITON_CACHE_DIR': 'triton',
        'HF_HOME': 'huggingface', 'HF_HUB_CACHE': 'huggingface/hub',
    }.items():
        override = os.environ.get(name)
        if override == anteriores.get(name):
            override = None
        value = _externa(Path(override or paths.cache / relative), paths.checkout, paths.primario)
        os.environ[name] = str(value)
        if not override:
            automaticas[name] = str(value)
    os.environ['CSG_RUTAS_AUTOMATICAS'] = json.dumps(automaticas)
    sys.dont_write_bytecode = True
    tempfile.tempdir = None
    return paths


def _retirar_propio(folder: Path) -> None:
    """copy2 conserva readonly: solo se cambia el atributo dentro de este scratch."""
    root = folder.resolve()

    def permitir_borrado(funcion, nombre, exc):
        path = Path(nombre)
        if (not isinstance(exc, PermissionError) or path.is_symlink() or path.is_junction()
                or not path.resolve().is_relative_to(root)):
            raise exc
        path.chmod(stat.S_IWRITE | stat.S_IREAD)
        for espera in (0.0, 0.1, 0.3, 0.6, 1.0):
            # WinError 32: otro proceso (antivirus, indexador) tiene el fichero abierto un instante.
            # La suite del 2026-11-03 cayó dos veces así al guardar un espacio; se reintenta.
            time.sleep(espera)
            try:
                funcion(path)
                return
            except PermissionError as otro:
                if getattr(otro, 'winerror', None) != 32:
                    raise
        raise exc

    shutil.rmtree(root, onexc=permitir_borrado)


@contextmanager
def temporal_administrado(paths: RutasRuntime | None = None, *, propietario: str) -> Iterator[Path]:
    """Cada trabajo limpia solo su directorio y conserva un manifiesto si cae el proceso."""
    policy = paths or rutas_runtime()
    policy.temporales.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='csg-job-', dir=policy.temporales)).resolve()
    nonce = uuid.uuid4().hex
    metadata = {'version': 1, 'proyecto': policy.identidad, 'propietario': propietario,
                'pid': os.getpid(), 'nonce': nonce, 'estado': 'activo', 'actualizado': time.time()}
    marker = folder / 'owner.json'
    marker.write_text(json.dumps(metadata, ensure_ascii=False), encoding='utf-8')
    try:
        yield folder
    finally:
        # No seguir una carpeta o un manifiesto sustituidos durante el trabajo.
        if (folder.is_dir() and not folder.is_symlink() and not folder.is_junction()
                and folder.parent == policy.temporales.resolve() and not marker.is_symlink()):
            current = json.loads(marker.read_text(encoding='utf-8')) if marker.is_file() else {}
            if current.get('nonce') == nonce:
                current.update(estado='terminado', actualizado=time.time())
                marker.write_text(json.dumps(current, ensure_ascii=False), encoding='utf-8')
                try:
                    _retirar_propio(folder)
                except OSError:
                    # Lo publicado ya está en su sitio: un temporal que no se deja borrar no hace fallar el
                    # trabajo. Queda «terminado» con su manifiesto y lo retira reconciliar_temporales.
                    pass


@contextmanager
def staging_publicacion(destino: Path) -> Iterator[Path]:
    """Entrega una ruta privada inexistente fuera del código y en el volumen destino."""
    policy = rutas_runtime()
    stage = policy.staging_para(destino)
    with temporal_administrado(replace(policy, temporales=stage),
                               propietario=f'publicacion:{destino.name}') as folder:
        # El artefacto puede llamarse owner.json: nunca reemplaza el manifiesto.
        yield folder / ('contenido-' + destino.name)


def reconciliar_temporales(paths: RutasRuntime | None = None, *,
                          propietarios_vigentes: set[str] | None = None,
                          simular: bool = True, ahora: float | None = None,
                          edad_minima_s: float = 7 * 86400) -> dict:
    """Selecciona restos terminales vencidos; desconocidos y activos se conservan.

    No basta con encontrar un nombre tmp. Un crash deja estado activo: requiere
    reconciliar su dueño antes de marcarlo terminal, no se supone por su edad.
    """
    policy = paths or rutas_runtime()
    active = propietarios_vigentes or set()
    now = time.time() if ahora is None else ahora
    selected, removed, errors = [], [], []
    root = policy.temporales.resolve()
    if not root.is_dir():
        return {'seleccionados': selected, 'retirados': removed, 'errores': errors, 'simulacion': simular}
    for child in root.iterdir():
        if not re.fullmatch(r'csg-job-[A-Za-z0-9_-]+', child.name):
            continue
        marker = child / 'owner.json'
        if (not child.is_dir() or child.is_symlink() or child.is_junction()
                or child.resolve().parent != root or marker.is_symlink() or not marker.is_file()):
            continue
        try:
            meta = json.loads(marker.read_text(encoding='utf-8'))
            owner = meta.get('propietario')
            updated = meta.get('actualizado')
            state = meta.get('estado')
            if state == 'activo' and type(meta.get('pid')) is int and meta['pid'] > 0:
                # pid_exists es de solo lectura en Windows; os.kill(pid, 0) allí
                # no tiene el contrato POSIX y no debe usarse para esta comprobación.
                try:
                    import psutil
                except ImportError:
                    continue
                if not psutil.pid_exists(meta['pid']):
                    state = 'abandonado'
            if (meta.get('version') != 1 or meta.get('proyecto') != policy.identidad
                    or state not in {'terminado', 'cancelado', 'abandonado'}
                    or not isinstance(owner, str) or not owner or owner in active
                    or not isinstance(updated, (int, float)) or not 0 <= updated < now - edad_minima_s):
                continue
            # Aunque rmtree no siga symlinks, la política no retira árboles redirigidos.
            redirected = any(Path(base, name).is_symlink() or Path(base, name).is_junction()
                             for base, dirs, files in os.walk(child, followlinks=False)
                             for name in (*dirs, *files))
            if redirected:
                continue
            selected.append(str(child))
            if not simular:
                # Releer evita borrar un dueño reactivado entre selección y ejecución.
                if json.loads(marker.read_text(encoding='utf-8')) != meta:
                    continue
                if child.resolve().parent != root:
                    continue
                _retirar_propio(child)
                removed.append(str(child))
        except (OSError, ValueError, TypeError) as exc:
            errors.append({'ruta': str(child), 'motivo': str(exc)})
    return {'seleccionados': selected, 'retirados': removed, 'errores': errors, 'simulacion': simular}


def revisar_temporales_runtime(*, ahora: float | None = None) -> list[dict]:
    """Reconciliación periódica de scratch/staging y descargas, con la misma custodia."""
    policy = rutas_runtime()
    roots = {policy.temporales, policy.runtime / 'staging', policy.cache.parent / 'staging'}
    downloads = policy.runtime / 'descargas'
    if downloads.is_dir() and not downloads.is_symlink() and not downloads.is_junction():
        roots.update(p for p in downloads.iterdir() if re.fullmatch('[a-f0-9]{16}', p.name)
                     and p.is_dir() and not p.is_symlink() and not p.is_junction())
    results = []
    for folder in sorted(roots):
        if folder.is_symlink() or folder.is_junction():
            results.append({'retirados': [], 'errores': [{'ruta': str(folder), 'motivo': 'raíz redirigida'}]})
            continue
        result = reconciliar_temporales(replace(policy, temporales=folder), simular=False, ahora=ahora)
        results.append({'raiz': str(folder), **result})
    return results

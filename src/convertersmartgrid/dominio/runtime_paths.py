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
from typing import Any, Iterator, Mapping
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
        destination = _resolver_sin_red(destino)
        for base in (self.runtime, self.cache.parent):
            if os.path.normcase(destination.anchor) == os.path.normcase(base.anchor) and \
                    _mismo_dispositivo(destination.parent, base):
                return base / 'staging'
        return destination.parent


def _resolver_sin_red(ruta: Path) -> Path:
    """La ruta absoluta, aunque su servidor de red no conteste.

    En Python 3.12, ``Path.resolve()`` deja pasar los errores 53 y 64 de Windows (red no
    encontrada o ya no disponible): la puerta del 15-12 cayó con ``\\\\servidor\\recurso`` según
    respondiera la red en ese momento. Sin red no hay enlaces que seguir, así que basta la ruta
    absoluta, y el informe no se pierde al final de la corrida (086:RF-8).
    """
    try:
        return ruta.resolve()
    except OSError:
        return Path(os.path.abspath(ruta))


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
    # Sin instalar, junto al propio checkout, como la lee ``rutas_runtime``: un worktree hereda el config/ de su primario,
    # no su identidad.
    junto = raiz_local(paths.checkout) if es_programa_instalado(paths.checkout) else paths.checkout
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
    # 065:RF-27: los temporales son el tipo ``tmp`` de la raíz de datos (``raiz_datos``, que se apoya en esta función).
    # 065:RF-34: con la raíz en la carpeta ``datos`` del repositorio, siguen fuera de él, en ``<runtime>/data/tmp``.
    datos = Path(str(env.get(VARIABLE_RAIZ_DATOS) or env.get('CSG_WEB_DATA') or '').strip() or runtime / 'data')
    if datos.expanduser().resolve() == primary / CARPETA_DATOS_DEL_REPOSITORIO and not instalado:
        datos = runtime / 'data'
    temporary = _externa(Path(env.get('CSG_TEMP_HOME') or datos / 'tmp'), root, primary)
    return RutasRuntime(root, primary, identity, runtime, cache, temporary)


def raiz_datos_web(programa: Path | None = None) -> Path:
    """Dónde viven los espacios de la web: ``CSG_WEB_DATA`` o la carpeta de ejecución (065:RF-10).

    Está aquí, y no solo en ``web.workspace``, porque el asistente y el gemelo guardan sus
    modelos junto a los espacios y no deben importar la presentación para saber dónde (002:RF-2).
    """
    # 065:RF-27: el tipo ``espacios`` de la raíz de datos, o ``<runtime>/data/web`` mientras no se haya migrado.
    return ruta_componente(ESPACIOS, programa=programa)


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
    checkout que la prueba simule en otra carpeta conserva el suyo.

    Fuera de la suite, un worktree es la misma instalación que su checkout primario: hereda su ``config/`` e ``input/``.
    2026-12-09: la web abierta desde un worktree no encontraba ``input/catalogo_parametros.xlsx`` ni el perfil, y 16
    de 101 alimentadores con tres conductores que solo ese catálogo completa salían en «Solo inventario».
    """
    base = Path(programa) if programa is not None else raiz_programa()
    suite = str((os.environ if environ is None else environ).get(VARIABLE_SUITE) or '').strip()
    if suite:
        return Path(suite) / 'checkout' if base.resolve() in _arboles_reales() else base
    return _primario(base.resolve())


def raiz_componente(nombre: str, variable: str, programa: Path | None = None) -> Path:
    """La carpeta propia de un componente (065:RF-12 y RF-28): su variable, la heredada o la de su tipo."""
    # 039:RF-39: ``_empresa``, el registro común de la empresa (las correcciones de sus medidores), como el del gemelo.
    if nombre not in ('_asistente', '_digital_twin', '_empresa') or VARIABLES_DE_COMPONENTE[nombre] != variable:
        raise ValueError('Componente de datos no reconocido.')
    return ruta_componente(nombre, programa=programa)


# --------------------------------------------------------------------------- una raíz de datos por tipos (065:RF-27)
#: 065:RF-27: la raíz de todos los datos, fuera del código. Convive con ``CSG_WEB_DATA``, que sigue fijando los espacios.
VARIABLE_RAIZ_DATOS = 'CSG_DATOS'
#: 065:RF-27: los tipos, uno por carpeta de la raíz. El 2026-12-06 había 21,6 GiB en ``output/web`` y otros tantos en
#: ``<runtime>/data/web``, con modelos, índices del RAG, bases y registros mezclados dentro de ``_asistente``.
TIPOS_DE_DATOS = ('datasets', 'bases_de_datos', 'pronosticos', 'rag', 'modelos', 'espacios', 'registros', 'tmp')
#: Los espacios de la web: su variable es ``CSG_WEB_DATA``; en la disposición de antes, la propia carpeta ``web``.
ESPACIOS = 'espacios'
#: La variable que fija la carpeta propia de cada componente, que entonces conserva su disposición interna (065:RF-29).
VARIABLES_DE_COMPONENTE = {'_asistente': 'CSG_ASISTENTE_DATA', '_digital_twin': 'CSG_TWIN_DATA',
                           '_empresa': 'CSG_EMPRESA_DATA', '_agente_masac': 'CSG_AGENTE_DATA', ESPACIOS: 'CSG_WEB_DATA'}
#: 065:RF-28: dónde va cada pieza. Clave: el componente de antes (su carpeta junto a los espacios) y la subcarpeta;
#: ``''`` es el resto del componente. Valor: el tipo y la ruta dentro de él. El porqué de cada una, en el plan de la 065.
DISPOSICION: dict[str, dict[str, tuple[str, ...]]] = {
    '_asistente': {
        '': ('registros', 'asistente'),                 # sus *.jsonl de solo añadir, sus *.json de estado y observacion/
        'model_registry': ('modelos', 'model_registry'),
        'modelos': ('modelos', 'asistente'),
        'colab': ('modelos', 'colab'),                  # colab/traidos: candidatos de Colab, nunca se borran
        'aprendizaje': ('datasets', 'aprendizaje'),
        'dataset': ('datasets', 'asistente'),
        'maestro_real': ('datasets', 'maestro_real'),
        'conocimiento': ('rag', 'conocimiento'),
        'corpus_llm': ('rag', 'corpus_llm'),
        'indice': ('rag', 'indice'),
        'normativa': ('rag', 'normativa'),
        'redaccion': ('rag', 'redaccion'),
    },
    # El índice episodios.sqlite3 y sus objetos/ son una sola base: el búfer comprueba el uno contra los otros.
    '_digital_twin': {'': ('bases_de_datos', 'gemelo'), 'modelos': ('modelos', 'gemelo'),
                      'modelos_temporales': ('modelos', 'gemelo_temporal')},
    '_empresa': {'': ('bases_de_datos', 'empresa')},
    '_agente_masac': {'': ('modelos', 'agente_masac')},
    '_vnr_catalog': {'': ('bases_de_datos', 'vnr_catalogo')},
    '_vnr_uploads': {'': ('tmp', 'vnr_subidas')},
    '_vnr_output': {'': ('datasets', 'vnr_salidas')},
    '_trabajos': {'': ('registros', 'trabajos')},
    '_mantenimiento': {'': ('registros', 'mantenimiento')},
    '_aceptacion': {'': ('registros', 'aceptacion')},
    'vinculos_pf.json': {'': ('bases_de_datos', 'vinculos_pf.json')},
    'corpus_llm': {'': ('rag', 'corpus_llm')},
    'pide_dataset': {'': ('datasets', 'pide_dataset')},
    ESPACIOS: {'': (ESPACIOS,)},
}


def _entorno(environ: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if environ is None else environ


def _valor(nombre: str, environ: Mapping[str, str] | None = None) -> str:
    return str(_entorno(environ).get(nombre) or '').strip()


#: 065:RF-34: la carpeta de datos de un árbol de desarrollo, en la raíz del repositorio principal e ignorada por git.
#: 065:RF-33: ``/datos/`` y las demás carpetas de tipo van en ``.gitignore`` solo en la raíz, para no tapar nada versionado.
CARPETA_DATOS_DEL_REPOSITORIO = 'datos'


def datos_del_repositorio(programa: Path | None = None) -> Path:
    """065:RF-34: ``<repositorio principal>/datos``: la misma desde el checkout y desde cualquiera de sus worktrees."""
    return _primario((programa or raiz_programa()).resolve()) / CARPETA_DATOS_DEL_REPOSITORIO


def raiz_datos(programa: Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """065:RF-27: ``CSG_DATOS``; sin ella, ``CSG_WEB_DATA`` si se fijó, y si no la de esta instalación.

    065:RF-34: en un árbol de desarrollo es la carpeta ``datos`` del repositorio principal, ignorada por git. Hasta el
    2026-12-06 era ``<runtime>/data``, en ``.convertersmartgrid-runtime/2b84792fb03419aa/data``: fuera de la vista del
    usuario y con el identificador de la instalación en la ruta («que salga a la raíz lo que corresponde»). Instalado,
    sigue en la carpeta de datos del usuario (086:RF-38), nunca en la del programa, que se sustituye al actualizar.
    Con solo ``CSG_WEB_DATA`` (pruebas y entregas que la fijaban), los tipos van dentro de ella, como antes ``_asistente``.
    """
    raiz = (programa or raiz_programa()).resolve()
    instalado = es_programa_instalado(raiz)
    propia = _valor(VARIABLE_RAIZ_DATOS, environ)
    if propia:
        ruta = Path(propia).expanduser().resolve()
        if not instalado and ruta == datos_del_repositorio(raiz):
            return ruta                                       # 065:RF-34: la única admitida dentro del repositorio
        # 065:RF-32: los datos nunca dentro del código: ni en el checkout, ni en su primario, ni en el programa instalado.
        return _externa(ruta, raiz, _primario(raiz))
    web = _valor('CSG_WEB_DATA', environ)
    if web:
        return Path(web)
    if not instalado:
        return datos_del_repositorio(raiz)
    return rutas_runtime(raiz, environ).runtime / 'data'


#: 113:RF-152: la carpeta del proyecto en Google Drive para escritorio; dentro, ``colab`` (lo que va y viene de Colab)
#: y ``modelos`` (lo que dejó cada entrenamiento, por familia).
DRIVE_PROYECTO = Path('G:/Mi unidad/ConverterSmartGrid')
#: 113:RF-152: otra carpeta para los resultados de entrenamiento (una unidad de Drive con otra letra, o un equipo sin él).
VARIABLE_RESULTADOS_ENTRENAMIENTO = 'CSG_RESULTADOS_ENTRENAMIENTO'
#: 113:RF-152: las partes de ``modelos`` que son resultados de entrenamiento y van a Drive: lo traído de Colab, por
#: familia, con sus exámenes. Se quedan en el equipo el registro de modelos (``model_registry``, con el activo, sus
#: punteros y su cerrojo), la sal de los seudónimos (``colab/sal_seudonimos.bin``: nunca sale, y otra nueva en Drive
#: cambiaría todos los seudónimos) y los paquetes preparados con sus rutas locales (``colab/preparados.json``).
RESULTADOS_DE_ENTRENAMIENTO = (('colab', 'traidos'),)


def raiz_resultados_entrenamiento(environ: Mapping[str, str] | None = None) -> Path | None:
    """113:RF-152, RF-153: dónde van los resultados de entrenamiento: su variable; si no, ``modelos`` del proyecto en
    Drive cuando Drive para escritorio está; si no, ninguna (se quedan en la raíz de datos). Nunca durante la suite.

    Usuario, 2026-12-09: «organizado por carpetas según el módulo o modelo que le corresponde y guardado en Drive; nada
    debe estar en el local o disco D». Ese día había 1 GiB de candidatos de Colab copiados a ``datos/modelos/colab`` y
    las carpetas de Drive vacías."""
    propia = _valor(VARIABLE_RESULTADOS_ENTRENAMIENTO, environ)
    if propia:
        return Path(propia)
    if _valor(VARIABLE_SUITE, environ):
        return None
    return DRIVE_PROYECTO / 'modelos' if DRIVE_PROYECTO.parent.is_dir() else None


def _huella(ruta: Path) -> str:
    h = hashlib.sha256()
    with open(ruta, 'rb') as f:
        for bloque in iter(lambda: f.read(1 << 20), b''):
            h.update(bloque)
    return h.hexdigest()


def llevar_resultados_a_drive(programa: Path | None = None,
                              environ: Mapping[str, str] | None = None) -> dict[str, Any]:
    """113:RF-176: lo que ya estaba en el disco de los resultados de entrenamiento (:data:`RESULTADOS_DE_ENTRENAMIENTO`)
    pasa a :func:`raiz_resultados_entrenamiento` con la misma ruta: cada fichero se copia si falta o es distinto, se
    comprueba su huella en el destino y solo entonces sale del equipo; las carpetas que quedan vacías, también. Sin Drive
    ni variable, o durante la suite, no mueve nada. Usuario, 2026-12-09: «nada debe estar en el local o disco D» y «no
    debes llenar el almacenamiento»: ese día quedaban 402 ficheros (1 GiB) de candidatos de Colab en
    ``datos/modelos/colab/traidos``."""
    destino_raiz = raiz_resultados_entrenamiento(environ)
    out: dict[str, Any] = {'movidos': 0, 'ya_estaban': 0, 'bytes': 0, 'errores': []}
    if destino_raiz is None:
        out['omitido'] = 'sin Drive ni carpeta de resultados (o durante la suite)'
        return out
    local_raiz = raiz_datos(programa, environ) / 'modelos'
    for partes in RESULTADOS_DE_ENTRENAMIENTO:
        origen, destino = local_raiz.joinpath(*partes), destino_raiz.joinpath(*partes)
        if not origen.is_dir() or _misma(origen, destino):
            continue
        for p in sorted(x for x in origen.rglob('*') if x.is_file() and not x.is_symlink()):
            d = destino / p.relative_to(origen)
            try:
                huella = _huella(p)
                if d.is_file() and d.stat().st_size == p.stat().st_size and _huella(d) == huella:
                    out['ya_estaban'] += 1
                else:
                    d.parent.mkdir(parents=True, exist_ok=True)
                    parcial = d.with_name(d.name + '.parcial')
                    shutil.copy2(p, parcial)
                    if _huella(parcial) != huella:
                        parcial.unlink(missing_ok=True)
                        raise OSError('la copia en el destino no tiene la misma huella')
                    os.replace(parcial, d)
                    out['movidos'] += 1
                out['bytes'] += p.stat().st_size
                p.unlink()
            except OSError as exc:
                out['errores'].append(f'{p.relative_to(local_raiz)}: {exc}')
        for c in sorted((x for x in origen.rglob('*') if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            if not any(c.iterdir()):
                c.rmdir()
    return out


def _es_resultado(tipo: str, partes: tuple[str, ...]) -> bool:
    """113:RF-152: si ``tipo``/``partes`` es un resultado de entrenamiento que va a Drive."""
    return tipo == 'modelos' and any(tuple(partes[:len(p)]) == p for p in RESULTADOS_DE_ENTRENAMIENTO)


def ruta_datos(tipo: str, *partes: str, programa: Path | None = None,
               environ: Mapping[str, str] | None = None) -> Path:
    """065:RF-28: la ruta de ``partes`` dentro del tipo ``tipo`` de la raíz de datos; la única que las compone.

    113:RF-152: los resultados de entrenamiento de ``modelos`` van a :func:`raiz_resultados_entrenamiento`."""
    if tipo not in TIPOS_DE_DATOS:
        raise ValueError(f'Tipo de datos no reconocido: {tipo}')
    if tipo == ESPACIOS and _valor('CSG_WEB_DATA', environ):
        return Path(_valor('CSG_WEB_DATA', environ), *partes)
    if _es_resultado(tipo, partes):
        fuera = raiz_resultados_entrenamiento(environ)
        if fuera is not None:
            return fuera.joinpath(*partes)
    return raiz_datos(programa, environ).joinpath(tipo, *partes)


def raiz_web_heredada(programa: Path | None = None, environ: Mapping[str, str] | None = None) -> Path:
    """La carpeta de los espacios antes de la 065:RF-27: ``CSG_WEB_DATA`` o ``<runtime>/data/web``."""
    web = _valor('CSG_WEB_DATA', environ)
    return Path(web) if web else rutas_runtime(programa or raiz_programa(), environ).runtime / 'data' / 'web'


def raices_heredadas(componente: str, programa: Path | None = None,
                     environ: Mapping[str, str] | None = None, *, todas: bool = False) -> list[Path]:
    """065:RF-29: dónde estaba ``componente`` en la disposición de antes, por orden de preferencia.

    El orden es el de antes de la 065:RF-27: el asistente, el gemelo y la empresa miraban primero ``output/web`` del
    checkout (sin ``CSG_WEB_DATA``) y después la carpeta de los espacios; lo demás (la cola, los vínculos, el catálogo
    VNR…) vivía junto a los espacios de la web. Con ``todas``, también las copias de ``output/web`` que la web ya no
    leía, para que la migración no deje nada atrás. Durante la suite, ``raiz_de_datos_heredados`` da una carpeta vacía
    de la sesión, nunca los datos del usuario (106:RF-17).
    """
    if componente not in DISPOSICION:
        raise ValueError(f'Componente de datos no reconocido: {componente}')
    heredados = raiz_de_datos_heredados(programa, environ)
    if componente == 'pide_dataset':
        return [heredados / 'output' / 'pide_dataset']
    web = raiz_web_heredada(programa, environ)
    if componente == 'corpus_llm':
        return [] if _valor('CSG_WEB_DATA', environ) else [web.parent / 'corpus_llm']
    salida = heredados / 'output' / 'web'
    if componente == ESPACIOS:
        return [web, salida] if todas and not _misma(web, salida) else [web]
    if componente in ('_asistente', '_digital_twin', '_empresa') and not _valor('CSG_WEB_DATA', environ):
        return [salida / componente, web / componente]
    return [web / componente, *([salida / componente] if todas and not _misma(web, salida) else [])]


def _ubicar(componente: str, clave: str, programa: Path | None, environ: Mapping[str, str] | None) -> Path:
    """La de la disposición por tipos; la heredada solo si existe y la nueva todavía no (065:RF-29)."""
    nueva = ruta_datos(*DISPOSICION[componente][clave], programa=programa, environ=environ)
    if nueva.exists():
        return nueva
    for raiz in raices_heredadas(componente, programa, environ):
        # Como antes: la primera carpeta del componente que exista manda, también para sus subcarpetas.
        if raiz.exists():
            vieja = raiz / clave if clave else raiz
            if vieja.exists():
                return vieja
            break
    return nueva


def ruta_componente(componente: str, *partes: str, programa: Path | None = None,
                    environ: Mapping[str, str] | None = None) -> Path:
    """065:RF-28: la ruta de ``partes`` de un componente de los datos, la única que las resuelve.

    Con la variable del componente fijada (``CSG_ASISTENTE_DATA``…), todo va dentro de ella con la disposición de
    antes: así la fijan las pruebas y las herramientas que trabajan sobre una copia (065:RF-29). Sin ella, cada pieza
    va a su tipo según ``DISPOSICION``, o a la disposición heredada mientras no se haya migrado.
    """
    if componente not in DISPOSICION:
        raise ValueError(f'Componente de datos no reconocido: {componente}')
    variable = VARIABLES_DE_COMPONENTE.get(componente)
    if variable and _valor(variable, environ):
        return Path(_valor(variable, environ), *partes)
    mapa = DISPOSICION[componente]
    clave = partes[0] if partes and partes[0] in mapa and partes[0] else ''
    resto = partes[1:] if clave else partes
    tipo, *dentro = mapa[clave]
    if _es_resultado(tipo, (*dentro, *resto)):
        # 113:RF-152: lo traído de Colab (``almacen.ruta('colab', 'traidos')``) se compone entero, para que el desvío a
        # Drive vea todas sus partes y no solo ``modelos/colab``.
        return ruta_datos(tipo, *dentro, *resto, programa=programa, environ=environ)
    return _ubicar(componente, clave, programa, environ).joinpath(*resto)


def _misma(a: Path, b: Path) -> bool:
    return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))


def ruta_vecina(base: Path, origen: tuple[str, ...], destino: tuple[str, ...], *,
                programa: Path | None = None) -> Path:
    """065:RF-29: la ruta de ``destino`` para quien recibió ``base`` como la de ``origen`` (componente y partes).

    Si ``base`` es la que da la disposición por tipos a ``origen``, la de ``destino`` sale de ella. Si no (una carpeta
    dada a mano: una prueba, ``--almacen`` de una herramienta, la variable del componente), se mantiene la
    disposición de antes, relativa a ``base``: ``<web>/<componente>/<partes>``, con los espacios en ``<web>``. Antes
    cada módulo hacía ``registro.raiz.parent / 'aprendizaje'`` o ``almacen.raiz().parent``, que con los tipos
    separados darían otra carpeta.
    """
    variable = VARIABLES_DE_COMPONENTE.get(origen[0])
    if not (variable and _valor(variable)) and _misma(base, ruta_componente(*origen, programa=programa)):
        return ruta_componente(*destino, programa=programa)
    # En la disposición de antes, los espacios son la propia carpeta web y cada componente cuelga de ella.
    de = origen[1:] if origen[0] == ESPACIOS else origen
    a = destino[1:] if destino[0] == ESPACIOS else destino
    comun = 0
    while comun < min(len(de), len(a)) and de[comun] == a[comun]:
        comun += 1
    ruta = Path(base)
    for _ in range(len(de) - comun):
        ruta = ruta.parent
    return ruta.joinpath(*a[comun:])


def junto_a_espacios(raiz_espacios: Path, componente: str, *partes: str, programa: Path | None = None) -> Path:
    """065:RF-29: lo que la web guardaba junto a sus espacios (la cola, el catálogo VNR, los vínculos…) visto desde
    ``raiz_espacios``: en su tipo si es la carpeta de espacios por defecto; si no, dentro de ella, como antes."""
    return ruta_vecina(raiz_espacios, (ESPACIOS,), (componente, *partes), programa=programa)


def plan_de_migracion(programa: Path | None = None, environ: Mapping[str, str] | None = None) -> list[dict]:
    """065:RF-30: qué se mueve de la disposición de antes a la de tipos: origen, destino y pieza, sin tocar nada.

    Recorre las carpetas heredadas de cada componente de ``DISPOSICION``: cada subcarpeta con destino propio va al
    suyo; lo demás del componente, fichero a fichero, al destino de su resto. Los espacios, carpeta a carpeta.
    """
    movimientos: list[dict] = []
    for componente, mapa in DISPOSICION.items():
        for raiz in raices_heredadas(componente, programa, environ, todas=True):
            if not raiz.exists():
                continue
            if componente == ESPACIOS:
                destino = ruta_datos(ESPACIOS, programa=programa, environ=environ)
                if _misma(raiz, destino):
                    continue
                for hijo in sorted(raiz.iterdir()):
                    if hijo.is_dir() and re.fullmatch('[a-f0-9]{8,32}', hijo.name):
                        movimientos.append({'componente': ESPACIOS, 'pieza': hijo.name, 'origen': hijo,
                                            'destino': destino / hijo.name})
                continue
            resto = ruta_datos(*mapa[''], programa=programa, environ=environ)
            if raiz.is_file() or len(mapa) == 1:
                movimientos.append({'componente': componente, 'pieza': '', 'origen': raiz, 'destino': resto})
                continue
            for hijo in sorted(raiz.iterdir()):
                if hijo.name in mapa and hijo.name:
                    destino = ruta_datos(*mapa[hijo.name], programa=programa, environ=environ)
                    movimientos.append({'componente': componente, 'pieza': hijo.name, 'origen': hijo,
                                        'destino': destino})
                else:
                    movimientos.append({'componente': componente, 'pieza': '', 'origen': hijo,
                                        'destino': resto / hijo.name})
    # 065:RF-34: la raíz anterior va primero: ya trae lo vigente (el registro de vínculos migrado y la retención del
    # 05-12); los restos viejos de ``output/web`` que la primera migración dejó en conflicto no le quitan el sitio.
    return _de_la_raiz_anterior(programa, environ) + movimientos


#: 065:RF-34: la raíz por tipos de antes del 2026-12-06 en un árbol de desarrollo; de su ``tmp`` solo se lleva lo que
#: es dato (las subidas del VNR): el resto son los temporales de la ejecución, que siguen allí.
RAIZ_ANTERIOR = 'raiz_anterior'
DATOS_EN_TMP = ('vnr_subidas',)


def _de_la_raiz_anterior(programa: Path | None, environ: Mapping[str, str] | None) -> list[dict]:
    """065:RF-34: cada pieza de ``<runtime>/data/<tipo>`` a la carpeta ``datos`` del repositorio, hijo a hijo, para que
    lo que ya esté en el destino se fusione sin sobrescribirse (RF-30)."""
    raiz = (programa or raiz_programa()).resolve()
    if es_programa_instalado(raiz) or _valor(VARIABLE_RAIZ_DATOS, environ) or _valor('CSG_WEB_DATA', environ):
        return []
    anterior = rutas_runtime(raiz, environ).runtime / 'data'
    nueva = datos_del_repositorio(raiz)
    if _misma(anterior, nueva):
        return []
    movimientos = []
    for tipo in TIPOS_DE_DATOS:
        carpeta = anterior / tipo
        if not carpeta.is_dir():
            continue
        for hijo in sorted(carpeta.iterdir()):
            if tipo == 'tmp' and hijo.name not in DATOS_EN_TMP:
                continue
            movimientos.append({'componente': RAIZ_ANTERIOR, 'pieza': f'{tipo}/{hijo.name}', 'origen': hijo,
                                'destino': nueva / tipo / hijo.name})
    return movimientos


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


def caches_hf(environ: dict[str, str] | None = None) -> list[Path]:
    """072:RF-190: dónde buscar un modelo de Hugging Face ya bajado, sin red: la caché de este proceso
    (``HF_HUB_CACHE``, que ``configurar_entorno`` pone por copia del programa) y la compartida del usuario
    (``~/.cache/huggingface/hub``), sin repetir."""
    env = os.environ if environ is None else environ
    candidatas = [Path(env['HF_HUB_CACHE'])] if env.get('HF_HUB_CACHE') else []
    candidatas.append(Path.home() / '.cache' / 'huggingface' / 'hub')
    vistas: list[Path] = []
    for c in candidatas:
        if c not in vistas:
            vistas.append(c)
    return vistas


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
    # 065:RF-27: los temporales que quedaron en ``<runtime>/tmp`` antes del tipo ``tmp`` se siguen reconciliando.
    if (policy.runtime / 'tmp').is_dir():
        roots.add(policy.runtime / 'tmp')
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


def raiz_agente_obras() -> Path:
    """``CSG_AGENTE_DATA`` o ``_agente_masac`` junto a los espacios de la web: los agentes de obras (114:RF-45).

    113:RF-105: los criterios de reentreno de la web leen aquí los punteros y los episodios de los agentes; tomarlos de
    ``web.agente_sombra`` cerraba un ciclo con ``web.services``.
    """
    return ruta_componente('_agente_masac')                    # 065:RF-28: modelos/agente_masac


#: 113:RF-94: la orden explícita de entrenar en este equipo; sin ella, el ciclo automático no entrena aquí.
VARIABLE_ENTRENAR_EN_EQUIPO = 'CSG_ENTRENAR_EN_EQUIPO'


def entrenamiento_en_equipo() -> bool:
    """113:RF-94 (usuario, 2026-12-06: «todos deberían lanzarse en H100»): el ciclo automático no entrena en la GPU ni
    en la CPU de este equipo salvo la orden explícita ``CSG_ENTRENAR_EN_EQUIPO=1``.

    Desde el 13-11 (071:RF-6) el ciclo común entrenaba aquí en cuanto la vigilancia contaba datos nuevos: el 06-12 a
    las 04:26 entrenó el PINN en la RTX 4060 mientras la puerta de calidad y DIgSILENT se disputaban la memoria, con 45
    órdenes que el operador había confirmado todas. Ahora el ciclo solo decide con los criterios de 113:RF-95 qué
    familia conviene reentrenar en Colab y examina lo que vuelve de allí."""
    return os.environ.get(VARIABLE_ENTRENAR_EN_EQUIPO, '0').strip() == '1'

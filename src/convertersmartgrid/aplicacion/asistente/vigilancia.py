"""Vigilancia de trabajos, modelos, resultados y pruebas (spec 026, RF-22 a RF-25).

Cada minuto, mientras la web está abierta, mira los trabajos (fallos, tiempos fuera de lo
habitual, colas paradas), los modelos (episodios u órdenes nuevas para reentrenar) y la
calidad de los resultados (flujos que no convergen, calibraciones fuera de tolerancia,
violaciones de la norma). Cada noche corre la suite y el inventario de la spec 009.

Lo que hace sola es lo que no toca la red ni el proyecto: reintentar un fallo transitorio
con remedio conocido (el 4002 de DIgSILENT, spec 019) y reentrenar los modelos con sus
puertas. Lo que escribe en DIgSILENT lo propone como una orden que el operador confirma
(RF-24 sigue a RF-8).
"""
from __future__ import annotations

import ast
import os
import re
import statistics
import subprocess
import sys
import sysconfig
import threading
import time
import traceback
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import almacen
from ...dominio.util import cuenta

#: Fallos con remedio conocido: reintentar (el 4002 de la spec 019).
TRANSITORIOS = (
    re.compile(r'\b4002\b'),
    re.compile(r'licencia.*(ocupada|en uso)', re.IGNORECASE),
)
#: 086:RF-26: los trabajos que se pueden repetir sin efecto: solo leen, de DIgSILENT o de los libros. Un 4002 a
#: mitad de unas obras las volvía a lanzar, y cada intento dejaba otra variación en el proyecto. Lo que no esté
#: aquí, falle como falle, se avisa y lo decide el operador.
TRABAJOS_IDEMPOTENTES = frozenset({
    'pf_projects', 'pf_verificar', 'pf_escaneo', 'guiones_listar', 'obras_bibliotecas', 'demanda_cabecera_index',
    'demanda_clientes_index',
})
#: Un trabajo que tarda más que esto veces su mediana (y al menos el mínimo) se avisa.
VECES_MEDIANA = 3.0
MINIMO_LARGO_S = 600.0
COLA_PARADA_S = 600.0


@dataclass
class Aviso:
    clave: str
    nivel: str              # 'info' | 'aviso' | 'error'
    texto: str
    accion: str | None = None           # lo que hace sola: 'reintentar', 'entrenar_gemelo', 'entrenar_asistente'
    propuesta: str | None = None        # una orden que el operador confirma
    trabajo: str | None = None


def donde_fallo(exc: BaseException) -> str:
    """``fichero:línea`` del último paso de la traza que no es de la biblioteca estándar (086:RF-138).

    Del 24-10 al 26-11 la vigilancia dejó 3391 avisos «la vigilancia falló: TypeError('sequence item 0: …')» sin
    decir dónde; el ``join`` que fallaba es de C y no deja paso propio, así que la línea útil es la que lo llama.
    """
    pasos = traceback.extract_tb(exc.__traceback__)
    estandar = os.path.normcase(sysconfig.get_paths().get('stdlib') or '\0')
    propios = [p for p in pasos if not os.path.normcase(p.filename).startswith(estandar)]
    paso = (propios or pasos or [None])[-1]
    return f'{Path(paso.filename).name}:{paso.lineno}' if paso is not None else 'sin traza'


def _aviso_de_revision(t: Mapping[str, Any], exc: Exception) -> Aviso:
    """086:RF-137: el trabajo que no se pudo revisar, con su causa y su línea; la vuelta sigue con los demás."""
    ident = t.get('id') if isinstance(t, Mapping) else None
    titulo = (t.get('title') if isinstance(t, Mapping) else None) or ident or 'sin nombre'
    return Aviso(f'revision:{ident}', 'aviso',
                 f'No se pudo revisar «{titulo}»: {exc!r} en {donde_fallo(exc)}; los demás trabajos sí se revisaron.',
                 trabajo=ident)


def nombres_de_alimentadores(valor: Any) -> list[str]:
    """Los nombres de los alimentadores de un resultado, vengan como texto o como diccionario (086:RF-136).

    «Verificar el Caso base» (``services.pf_verificar_base``) devuelve ``feeders`` como una fila por alimentador
    (``{'feeder': …, 'status': …, 'flujo': …}``) y el resto de trabajos como nombres: el ``' '.join`` de la
    vigilancia reventaba con la primera fila y abortaba la vuelta entera cada minuto. Lo que no trae nombre se omite.
    """
    if isinstance(valor, str):
        valor = [valor]
    if not isinstance(valor, (list, tuple)):
        return []
    nombres = []
    for v in valor:
        if isinstance(v, Mapping):
            v = next((v[k] for k in ('feeder', 'alimentador', 'short_name', 'name') if v.get(k)), None)
        if isinstance(v, str) and v.strip():
            nombres.append(v.strip())
    return nombres


def revisar_trabajos(trabajos: Iterable[Mapping[str, Any]], ahora: float,
                     reintentados: set[str] | None = None) -> list[Aviso]:
    """Fallos, trabajos largos para lo que suelen tardar y colas paradas (RF-22).

    Un trabajo que no se deja revisar da su propio aviso y no tapa a los demás (086:RF-137).
    """
    trabajos = list(trabajos)
    reintentados = reintentados or set()
    duraciones: dict[str, list[float]] = {}
    for t in trabajos:
        try:
            if t.get('status') == 'done' and t.get('started_at') is not None and t.get('finished_at') is not None:
                duraciones.setdefault(t['kind'], []).append(t['finished_at'] - t['started_at'])
        except (AttributeError, KeyError, TypeError):  # un trabajo con otra forma: sin duración, se avisa abajo (RF-137)
            continue
    ocupados = {t.get('lane') for t in trabajos if isinstance(t, Mapping) and t.get('status') == 'running'}
    avisos = []
    for t in trabajos:
        try:
            avisos.extend(_revisar_un_trabajo(t, ahora, reintentados, duraciones, ocupados))
        except Exception as exc:  # noqa: BLE001 - 086:RF-137: un trabajo con otra forma no aborta la vuelta
            avisos.append(_aviso_de_revision(t, exc))
    return avisos


def _revisar_un_trabajo(t: Mapping[str, Any], ahora: float, reintentados: set[str],
                        duraciones: Mapping[str, list[float]], ocupados: set[Any]) -> list[Aviso]:
    avisos = []
    estado = t.get('status')
    if estado == 'failed':
        error = str(t.get('error') or '')
        transitorio = any(p.search(error) for p in TRANSITORIOS) and t.get('kind') in TRABAJOS_IDEMPOTENTES
        reintentar = transitorio and t['id'] not in reintentados and not t['title'].endswith('(reintento)')
        avisos.append(Aviso(f"fallo:{t['id']}", 'error', f"Falló «{t['title']}»: {error[:300]}",
                            'reintentar' if reintentar else None, trabajo=t['id']))
    elif estado == 'running' and t.get('started_at') is not None:
        pasado = ahora - t['started_at']
        previas = duraciones.get(t['kind']) or []
        if previas and pasado > max(MINIMO_LARGO_S, VECES_MEDIANA * statistics.median(previas)):
            avisos.append(Aviso(f"largo:{t['id']}", 'aviso',
                                f"«{t['title']}» lleva {pasado / 60:.0f} min; suele tardar "
                                f"{statistics.median(previas) / 60:.0f} min.", trabajo=t['id']))
    elif estado == 'queued' and t.get('created_at') is not None \
            and ahora - t['created_at'] > COLA_PARADA_S and t.get('lane') not in ocupados:
        avisos.append(Aviso(f"cola:{t['id']}", 'aviso',
                            f"«{t['title']}» espera desde hace {(ahora - t['created_at']) / 60:.0f} min "
                            'con su carril libre: la cola parece parada.', trabajo=t['id']))
    return avisos


#: 050:RF-57: episodios nuevos de los agentes de obras que piden el ciclo; como los del gemelo (026:RF-23), porque
#: cada uno es un alimentador entero medido por DIgSILENT al terminar su escalera (114:RF-45).
MINIMO_EPISODIOS_AGENTES = 10
#: 050:RF-57: libros de cabecera nuevos o cambiados: cada libro es un mes nuevo o el mes en curso que creció.
MINIMO_LIBROS_CABECERA = 1
#: 050:RF-57: candidatos traídos de Colab sin puerta local: cada uno ya costó una corrida de Colab.
MINIMO_CANDIDATOS_COLAB = 1
#: 043 T13: órdenes cerradas del asistente (episodios de sus trazas, 043:RF-26); el mismo umbral que las órdenes
#: confirmadas, porque enseñan al mismo intérprete.
MINIMO_EPISODIOS_ORDENES = 20
#: 050:RF-57: qué dice el aviso de cada familia vinculada, con su umbral.
_VINCULADOS = (('agentes', MINIMO_EPISODIOS_AGENTES, 'episodios nuevos de los agentes de obras (MASAC y MAPPO-GAT)'),
               ('cabecera', MINIMO_LIBROS_CABECERA, 'libros nuevos o cambiados de la medición de cabecera (pronóstico 089)'),
               ('colab', MINIMO_CANDIDATOS_COLAB, 'candidatos traídos de Colab sin su puerta local'),
               ('ordenes', MINIMO_EPISODIOS_ORDENES, 'órdenes ejecutadas del asistente'))
#: 043 T13: las familias vinculadas cuyo aviso pide el reentreno del asistente y no la etapa de las vinculadas.
_DEL_ASISTENTE = frozenset({'ordenes'})


#: 026:RF-23: episodios del gemelo y órdenes del operador que piden un ciclo.
MINIMO_EPISODIOS_GEMELO = 10
MINIMO_ORDENES_ASISTENTE = 20


def revisar_modelos(*, episodios_nuevos: int, ordenes_nuevas: int, minimo_episodios: int = MINIMO_EPISODIOS_GEMELO,
                    minimo_ordenes: int = MINIMO_ORDENES_ASISTENTE, vinculados: Mapping[str, int] | None = None) -> list[Aviso]:
    """Reentrenar cuando hay bastante nuevo (RF-23); las puertas deciden si se promueve.

    050:RF-57: también los episodios de los agentes, la cabecera y lo traído de Colab (``vinculados``), cada uno con
    su umbral con nombre, piden el ciclo común."""
    avisos = []
    for clave, minimo, que in _VINCULADOS:
        n = int((vinculados or {}).get(clave) or 0)
        if n >= minimo:
            avisos.append(Aviso(f'{clave}:{n}', 'info', f'{n} {que}: requieren preparar un ciclo de aprendizaje.',
                                'entrenar_asistente' if clave in _DEL_ASISTENTE else 'entrenar_vinculados'))
    if episodios_nuevos >= minimo_episodios:
        avisos.append(Aviso(f'gemelo:{episodios_nuevos}', 'info',
                            f'{episodios_nuevos} episodios nuevos del gemelo: requieren preparar un ciclo de aprendizaje.',
                            'entrenar_gemelo'))
    if ordenes_nuevas >= minimo_ordenes:
        avisos.append(Aviso(f'asistente:{ordenes_nuevas}', 'info',
                            f'{ordenes_nuevas} órdenes nuevas confirmadas o corregidas: requieren preparar un ciclo de aprendizaje.',
                            'entrenar_asistente'))
    return avisos


def _recorrer(x: Any, ruta: str = ''):
    if isinstance(x, Mapping):
        for k, v in x.items():
            yield from _recorrer(v, f'{ruta}.{k}' if ruta else str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x[:200]):
            yield from _recorrer(v, f'{ruta}[{i}]')
    else:
        yield ruta, x


def revisar_calidad(trabajos: Iterable[Mapping[str, Any]], tolerancia_pct: float = 1.0) -> list[Aviso]:
    """Flujos que no convergen, calibraciones fuera de tolerancia y violaciones en los resultados
    de los trabajos terminados; cada uno con la orden que lo trataría (RF-24).

    Cada trabajo se revisa por su cuenta: uno cuyo resultado tiene otra forma da su aviso y los demás siguen
    (086:RF-137).
    """
    avisos = []
    for t in trabajos:
        try:
            avisos.extend(_calidad_de_un_trabajo(t, tolerancia_pct))
        except Exception as exc:  # noqa: BLE001 - 086:RF-137: un resultado con otra forma no aborta la vuelta
            avisos.append(_aviso_de_revision(t, exc))
    return avisos


def _calidad_de_un_trabajo(t: Mapping[str, Any], tolerancia_pct: float) -> list[Aviso]:
    avisos = []
    if t.get('status') not in ('done', 'parcial', 'no_converge') or not isinstance(t.get('result'), Mapping):
        return avisos
    r = t['result']
    pendientes = r.get('pendientes') or []
    if t.get('status') != 'done':                                          # 081:RF-23
        avisos.append(Aviso(f"parcial:{t['id']}", 'error',
                            f"«{t['title']}» terminó {t['status']}: "
                            + ('; '.join(f"{p.get('alimentador')} {p.get('estado')}" for p in pendientes[:10])
                               or 'vea su Registro') + '.', trabajo=t['id']))
    if r.get('caso_base_cambio'):                                          # 081:RF-34
        avisos.append(Aviso(f"caso_base:{t['id']}", 'error', r['caso_base_cambio']['texto'], trabajo=t['id']))
    proyecto = r.get('project') or ''
    feeders = ' '.join(nombres_de_alimentadores(r.get('feeders')))          # 086:RF-136
    no_converge = [ruta for ruta, v in _recorrer(r) if ruta.split('.')[-1] in ('converge', 'converged')
                   and v is False]
    if no_converge:
        avisos.append(Aviso(f"converge:{t['id']}", 'error',
                            f"«{t['title']}»: {cuenta(len(no_converge), 'flujo', 'flujos')} sin converger.", trabajo=t['id'],
                            propuesta=f'verifica el caso base de {proyecto} {feeders}'.strip()
                            if proyecto else None))
    fuera = [abs(v) for ruta, v in _recorrer(r) if re.search(r'error_pct$', ruta)
             and isinstance(v, (int, float)) and abs(v) > tolerancia_pct]
    if fuera:
        avisos.append(Aviso(f"calibracion:{t['id']}", 'aviso',
                            f"«{t['title']}»: {cuenta(len(fuera), 'calibración', 'calibraciones')} fuera de ±{tolerancia_pct:g} % "
                            f'(peor {max(fuera):.2f} %).', trabajo=t['id']))
    violaciones = r.get('violaciones')
    if isinstance(violaciones, list) and violaciones and proyecto:
        avisos.append(Aviso(f"norma:{t['id']}", 'aviso',
                            f"«{t['title']}»: {cuenta(len(violaciones), 'violación', 'violaciones')} de la norma.",
                            trabajo=t['id'], propuesta=f'haz el pide de {proyecto} {feeders}'.strip()))
    return avisos


def toca_suite(ahora: datetime, ultima: str | None, hora: int = 22) -> bool:
    """Una vez por noche, a partir de ``hora`` (RF-25)."""
    if ahora.hour < hora:
        return False
    return ultima is None or ultima[:10] != ahora.date().isoformat()


def rf_de_prueba(repo: Path, nodo: str) -> list[str]:
    """Los RF que cita la docstring de una prueba ``tests/x.py::test_y``."""
    fichero, _, nombre = nodo.partition('::')
    nombre = nombre.split('[')[0]
    try:
        arbol = ast.parse((repo / fichero).read_text(encoding='utf-8'))
    except (OSError, SyntaxError):
        return []
    for n in ast.walk(arbol):
        if isinstance(n, ast.FunctionDef) and n.name == nombre:
            return re.findall(r'\d{3}:RF-[\w-]+', ast.get_docstring(n) or '')
    return []


def correr_suite(repo: Path, *, argumentos: Iterable[str] = ('-q', '-rs', '-p', 'no:cacheprovider'),
                 limite_s: float = 4 * 3600, env: Mapping[str, str] | None = None,
                 registro: str = 'suite') -> dict[str, Any]:
    """La suite en otro proceso; lo que falla, con el RF que cita cada prueba (RF-25)."""
    inicio = time.monotonic()
    try:
        # «-rfE»: sin él, pytest no lista lo que falló y no habría RF que avisar.
        r = subprocess.run([sys.executable, '-m', 'pytest', *argumentos, '-rfE'], cwd=repo, capture_output=True,
                           text=True, encoding='utf-8', errors='replace', timeout=limite_s,
                           env=dict(env) if env is not None else None, check=False)
        salida, codigo = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired as exc:
        salida, codigo = str(exc.stdout or ''), -1
    fallidas = re.findall(r'^(?:FAILED|ERROR) (\S+)', salida, re.MULTILINE)
    resumen = next((linea for linea in reversed(salida.splitlines())
                    if re.search(r'\d+ (passed|failed)', linea)), '')
    fila = {'codigo': codigo, 'resumen': resumen.strip('= '), 'segundos': round(time.monotonic() - inicio),
            'fallidas': [{'prueba': f, 'rf': rf_de_prueba(repo, f)} for f in fallidas],
            'omitidas': len(re.findall(r'^SKIPPED', salida, re.MULTILINE))}
    almacen.anotar(registro, fila)
    return fila


#: Ficheros por tanda. Un solo proceso con toda la suite llegó a agotar la memoria de 16 GB compartidos
#: con otras sesiones; cada tanda devuelve la suya al terminar. Una tras otra, nunca a la vez (trabajo en serie).
FICHEROS_POR_TANDA = 25
#: Un fichero no tarda esto; una tanda colgada no debe tapar el resultado de las demás.
LIMITE_TANDA_S = 3600.0
#: Sin esto, cada proceso de numpy reserva un hilo por núcleo: medido al correr pruebas por fichero (spec 081).
ENTORNO_SUITE = {'OPENBLAS_NUM_THREADS': '1'}
#: 106:RF-16: dónde escribe la web; la suite nocturna no los hereda (cada sesión de pytest crea los suyos).
VARIABLES_DE_SALIDA_DE_LA_WEB = ('CSG_RUNTIME_HOME', 'CSG_ASISTENTE_DATA', 'CSG_TWIN_DATA', 'CSG_SUITE_DATOS',
                                 'CSG_TEMP_HOME')
EMPEZADA, INTERRUMPIDA = 'empezada', 'interrumpida'
#: 106:RF-25: memoria disponible (GiB) por debajo de la cual una tanda espera a un entrenamiento con el turno de GPU;
#: ``CSG_SUITE_MEMORIA_MIN_GIB`` la cambia. Plazo de esa espera, tras el que la tanda corre igual y lo dice.
MEMORIA_MIN_TANDA_GIB = 4.0
ESPERA_RECURSOS_S = 3 * 3600.0


def _memoria_disponible_gib() -> float:
    import psutil
    return psutil.virtual_memory().available / 2 ** 30


def sin_la_temporal_de_la_web(entorno: dict[str, str]) -> dict[str, str]:
    """106:RF-26 — TEMP, TMP y TMPDIR vuelven a la temporal del sistema si son la de la web (``CSG_TEMP_HOME``).

    ``runtime_paths.configurar_entorno`` los pone en ``<runtime>/tmp`` al arrancar la web; heredados, el ``mkdtemp`` de
    ``tests/conftest.py`` creaba la sesión de pruebas dentro del runtime real (suite del 25-11 a las 23:24: cuatro
    pruebas que pasan solas fallaron). Sin la variable no se puede dejar vacía: en Windows ``tempfile`` caería en la
    carpeta actual, el checkout. Una temporal que no es la de la web se respeta.
    """
    web = entorno.get('CSG_TEMP_HOME')
    if not web:
        return entorno
    raiz = os.path.normcase(os.path.normpath(web))
    sistema = (os.path.join(entorno['LOCALAPPDATA'], 'Temp') if os.name == 'nt' and entorno.get('LOCALAPPDATA')
               else None)
    for nombre in ('TEMP', 'TMP', 'TMPDIR'):
        valor = entorno.get(nombre)
        if not valor:
            continue
        ruta = os.path.normcase(os.path.normpath(valor))
        if ruta == raiz or ruta.startswith(raiz + os.sep):
            if sistema:
                entorno[nombre] = sistema
            else:
                entorno.pop(nombre)
    return entorno


def _otro_con_la_gpu() -> str | None:
    """El dueño vivo del turno de GPU de la máquina si no es este proceso (106:RF-25); si no, ``None``."""
    import json

    from ..training_coordinator import proceso_vivo, ruta_guardia_gpu
    from ..trabajadores_ml import quien_tiene_la_gpu
    ruta = ruta_guardia_gpu()
    try:
        dueno = json.loads(ruta.read_text(encoding='utf-8'))
        pid = int(dueno.get('pid'))
    except (OSError, ValueError, TypeError, AttributeError):
        return None
    if pid == os.getpid() or not proceso_vivo(pid, creado=dueno.get('creado')):
        return None
    return quien_tiene_la_gpu(ruta)


def esperar_recursos_de_tanda(*, memoria: Callable[[], float] = _memoria_disponible_gib,
                              dueno_gpu: Callable[[], str | None] = _otro_con_la_gpu, minimo_gib: float | None = None,
                              plazo_s: float = ESPERA_RECURSOS_S, pausa_s: float = 60.0, aviso_cada_s: float = 600.0,
                              reloj: Callable[[], float] = time.monotonic, dormir: Callable[[float], Any] = time.sleep,
                              avisar: Callable[[str], Any] = lambda m: print(m, file=sys.stderr, flush=True)) -> float:
    """106:RF-25 — antes de una tanda, espera mientras un entrenamiento tiene la GPU y falta memoria; da los segundos.

    La noche del 23 al 24-11, la suite por tandas corrió pytest junto a las redes del 089 T7 con menos de 1,5 GiB libres
    en 16 GiB, y la guardia de la cola de GPU cortó por memoria cinco entrenamientos seguidos. Con memoria suficiente,
    o sin nadie con el turno, no espera; al vencer el plazo corre igual y lo dice, para no dejar la suite sin hacer.
    """
    if minimo_gib is None:
        try:
            minimo_gib = float(os.environ.get('CSG_SUITE_MEMORIA_MIN_GIB') or MEMORIA_MIN_TANDA_GIB)
        except ValueError:
            minimo_gib = MEMORIA_MIN_TANDA_GIB
    inicio = reloj()
    ultimo = None
    while True:
        libre = memoria()
        otro = dueno_gpu() if libre < minimo_gib else None
        espera = reloj() - inicio
        if otro is None:
            if espera > 0:
                avisar(f'suite: la tanda sigue tras esperar {espera:.0f} s ({libre:.1f} GiB disponibles).')
            return espera
        if espera >= plazo_s:
            avisar(f'suite: plazo de {plazo_s:.0f} s vencido esperando memoria ({libre:.1f} de {minimo_gib:.1f} GiB; '
                   f'la GPU la tiene {otro}); la tanda corre igual.')
            return espera
        if ultimo is None or reloj() - ultimo >= aviso_cada_s:
            avisar(f'suite: la tanda espera: {libre:.1f} de {minimo_gib:.1f} GiB disponibles y la GPU la tiene {otro} '
                   f'({espera:.0f} de {plazo_s:.0f} s).')
            ultimo = reloj()
        dormir(pausa_s)


def tandas_de_pruebas(repo: Path, por_tanda: int = FICHEROS_POR_TANDA) -> list[list[str]]:
    """Los ficheros de pruebas en tandas, en orden estable (081:RF-38); el número no está fijado."""
    ficheros = sorted(p.relative_to(repo).as_posix() for p in (repo / 'tests').glob('test_*.py'))
    return [ficheros[i:i + por_tanda] for i in range(0, len(ficheros), por_tanda)]


def correr_por_tandas(repo: Path, *, tandas: list[list[str]] | None = None,
                      ejecutar: Callable[..., dict[str, Any]] = correr_suite,
                      env: Mapping[str, str] | None = None,
                      esperar: Callable[[], float] | None = None) -> dict[str, Any]:
    """Cada tanda en su proceso y el total al acabar (081:RF-38, RF-39); ``esperar``, antes de cada una (106:RF-25).

    Si algo la corta o revienta, queda «interrumpida» con su motivo (RF-40) y con las tandas que
    sí acabaron: la suite del 2026-11-03 murió con la web y su registro quedó en «empezada».
    """
    entorno ={**(dict(env) if env is not None else dict(os.environ)), **ENTORNO_SUITE}
    # Heredada del servidor, cada prueba que abre la web arrancaba la vigilancia del de verdad, y una suite que se
    # lanzara de noche podía lanzar otra: es la web, no las pruebas, quien vigila.
    entorno.pop('CSG_ASISTENTE_VIGILANCIA', None)
    # 106:RF-16 (2026-11-24): heredados de la web, el runtime y los almacenes del asistente y del gemelo de la suite
    # eran los del usuario: la noche del 23 al 24 las carpetas pytest-of-… estaban dentro del runtime real de la web y
    # test_el_runtime_de_la_suite_es_de_la_sesion falló. Son salidas de la web, no entradas de las pruebas: cada sesión
    # de pytest crea las suyas en su carpeta temporal (tests/conftest.py). Los datos de prueba (CSG_RED…) se quedan.
    sin_la_temporal_de_la_web(entorno)  # antes de quitar CSG_TEMP_HOME, que dice cuál es la de la web
    for variable in VARIABLES_DE_SALIDA_DE_LA_WEB:
        entorno.pop(variable, None)
    tandas = tandas_de_pruebas(repo) if tandas is None else tandas
    hechas: list[dict[str, Any]] = []
    try:
        for tanda in tandas:
            if esperar is not None:
                esperar()
            hechas.append(ejecutar(repo, argumentos=('-q', '-rs', '-p', 'no:cacheprovider', *tanda),
                                   limite_s=LIMITE_TANDA_S, env=entorno, registro='suite_tandas'))
    except BaseException as exc:  # noqa: BLE001 - también la señal de cierre: el registro no puede quedar a medias
        fila = {'codigo': -1, 'resumen': INTERRUMPIDA, 'motivo': repr(exc), **_totales(hechas, len(tandas))}
        almacen.anotar('suite', fila)
        if isinstance(exc, Exception):
            return fila
        raise
    fila = {'codigo': max((abs(h['codigo'] or 0) for h in hechas), default=0),
            'resumen': _texto_total(hechas, len(tandas)), **_totales(hechas, len(tandas))}
    almacen.anotar('suite', fila)
    return fila


def _totales(hechas: list[dict[str, Any]], total: int) -> dict[str, Any]:
    return {'tandas': f'{len(hechas)}/{total}', 'segundos': sum(h.get('segundos') or 0 for h in hechas),
            'fallidas': [f for h in hechas for f in h.get('fallidas') or []],
            'omitidas': sum(h.get('omitidas') or 0 for h in hechas)}


def _texto_total(hechas: list[dict[str, Any]], total: int) -> str:
    def suma(palabra: str) -> int:
        return sum(int(m) for h in hechas for m in re.findall(rf'(\d+) {palabra}', h.get('resumen') or ''))

    return f"{suma('passed')} passed, {suma('failed')} failed, {suma('skipped')} skipped en {total} tandas"


def revisar_suite(filas: list[dict[str, Any]], proceso_vivo: Callable[[Mapping[str, Any]], bool]) -> Aviso | None:
    """La última suite sigue «empezada» y su proceso ya no vive (081:RF-41): se cierra su registro y se avisa."""
    ultima = filas[-1] if filas else None
    if not ultima or ultima.get('resumen') != EMPEZADA or proceso_vivo(ultima):
        return None
    almacen.anotar('suite', {'codigo': -1, 'resumen': INTERRUMPIDA,
                             'motivo': f"el proceso {ultima.get('pid') or 'de la suite'} ya no vive y no dejó resultado"})
    return Aviso(f"suite:{ultima.get('fecha')}", 'error',
                 f"La suite empezada el {ultima.get('fecha')} se interrumpió sin dejar resultado: no probó nada esa noche.")


def lanzar_suite_separada(repo: Path, *, lanzar: Callable[..., Any] = subprocess.run) -> bool:
    """Lanza ``tools/suite_por_tandas.py``, que se separa de la web (081:RF-37). Devuelve si salió bien.

    Espera solo al paso intermedio, que termina enseguida y deja registrada la suite: así dos
    vueltas de la vigilancia no lanzan dos.
    """
    herramienta = Path(repo) / 'tools' / 'suite_por_tandas.py'
    if not herramienta.is_file() or not (Path(repo) / 'tests').is_dir():
        # 086:RF-15: el programa instalado no trae las pruebas (086 D4). Lanzarla igual anotaba cada noche una
        # suite «interrumpida» que nunca pudo empezar.
        return False
    try:
        r = lanzar([sys.executable, str(herramienta), '--separar'], cwd=str(repo), timeout=120, check=False,
                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if r.returncode == 0:
            return True
        motivo = f'el lanzador de la suite terminó con el código {r.returncode}'
    except (OSError, subprocess.SubprocessError) as exc:
        motivo = repr(exc)
    almacen.anotar('suite', {'codigo': -1, 'resumen': INTERRUMPIDA, 'motivo': motivo})
    return False


@dataclass
class Vigilante:
    """El ciclo de la web: cada ``intervalo_s``, revisa y actúa con las funciones que le pasan."""

    listar_trabajos: Callable[[], list[dict]]
    reintentar: Callable[[str], Any]
    entrenar_gemelo: Callable[[], Any]
    entrenar_asistente: Callable[[], Any]
    contar_nuevos: Callable[[], tuple[int, int]]
    repo: Path
    intervalo_s: float = 60.0
    hora_suite: int = 22
    reintentados: set[str] = field(default_factory=set)
    vistos: set[str] = field(default_factory=set)
    #: Si vive el proceso de una fila de la suite; lo pone la web, que puede preguntar al sistema (RF-41).
    proceso_vivo: Callable[[Mapping[str, Any]], bool] = lambda _fila: False
    #: 050:RF-4: si está, los datos nuevos del gemelo y del asistente lanzan un solo ciclo común,
    #: con sus motivos, en lugar de dos entrenamientos que leen el búfer en momentos distintos.
    ciclo: Callable[[list[str]], Any] | None = None
    #: 050:RF-56: lo nuevo de los agentes de obras, la cabecera y lo traído de Colab, por familia vinculada.
    contar_vinculados: Callable[[], Mapping[str, int]] | None = None
    #: 113:RF-104: motivos de un ciclo que no se admitió, por clave; se vuelven a pedir en la vuelta siguiente sin
    #: anotar otra vez el aviso.
    pendientes: dict[str, str] = field(default_factory=dict)
    _parar: threading.Event = field(default_factory=threading.Event)

    def _ya_visto_con_mas(self, clave: str) -> bool:
        """113:RF-98: un aviso de datos nuevos con una cuenta igual o menor que otra ya vista de la misma familia no es
        nuevo. El 06-12, de 04:25 a 04:27, «colab:24», «colab:23» y «colab:22» (la cuenta bajaba a medida que la
        etapa traía cada candidato) pidieron un ciclo por minuto: cada clave era distinta y ninguna estaba vista."""
        prefijo, _, n = clave.rpartition(':')
        if prefijo not in {'gemelo', 'asistente', 'agentes', 'cabecera', 'colab', 'ordenes'} or not n.isdecimal():
            return False
        return any(k.startswith(prefijo + ':') and k.rpartition(':')[2].isdecimal()
                   and int(k.rpartition(':')[2]) >= int(n) for k in self.vistos)

    def tic(self, ahora: float | None = None, fecha: datetime | None = None) -> list[Aviso]:
        """Una vuelta de vigilancia; devuelve los avisos nuevos (los ya dados no se repiten)."""
        ahora = time.time() if ahora is None else ahora
        trabajos = self.listar_trabajos()
        avisos = revisar_trabajos(trabajos, ahora, self.reintentados) + revisar_calidad(trabajos)
        # 086:RF-15 (usuario, 2026-11-13): igual en las dos ediciones; hasta entonces el producto ni reentrenaba ni
        # lanzaba la suite. Lo automático sigue pidiendo su permiso (071:RF-6, ``contar_nuevos``).
        episodios, ordenes = self.contar_nuevos()
        vinculados = self.contar_vinculados() if self.contar_vinculados is not None else None
        # 113:RF-88: lo de una familia vinculada que ya se usó (su cuenta bajó del umbral) deja de estar visto, para que
        # lo siguiente pida otro ciclo. Antes «colab:1» quedaba visto toda la sesión de la web: el segundo resultado de
        # Colab, con la misma cuenta, esperaba al reinicio.
        # 113:RF-104: igual el gemelo y el asistente. Con 113:RF-98 una cuenta menor que otra ya vista no era nueva, y
        # sus claves nunca salían de ``vistos``: tras un ciclo que consumía los datos (45, luego 0), los 30 siguientes
        # callaban hasta pasar de 45.
        cuentas = [(clave, int((vinculados or {}).get(clave) or 0), minimo) for clave, minimo, _q in _VINCULADOS]
        cuentas += [('gemelo', episodios, MINIMO_EPISODIOS_GEMELO), ('asistente', ordenes, MINIMO_ORDENES_ASISTENTE)]
        for clave, n, minimo in cuentas:
            if n < minimo:
                self.vistos.difference_update({k for k in self.vistos if k.startswith(f'{clave}:')})
                for k in [k for k in self.pendientes if k.startswith(f'{clave}:')]:
                    del self.pendientes[k]
        avisos += revisar_modelos(episodios_nuevos=episodios, ordenes_nuevas=ordenes, vinculados=vinculados)
        nuevos, motivos_ciclo = [], []
        del_ciclo = ('entrenar_gemelo', 'entrenar_asistente', 'entrenar_vinculados')
        for a in avisos:
            if a.clave in self.vistos or self._ya_visto_con_mas(a.clave):
                continue
            self.vistos.add(a.clave)
            if a.accion == 'reintentar' and a.trabajo:
                self.reintentados.add(a.trabajo)
                self.reintentar(a.trabajo)
            elif a.accion in del_ciclo and self.ciclo is not None:
                motivos_ciclo.append(a.texto)
            elif a.accion == 'entrenar_gemelo':
                self.entrenar_gemelo()
            elif a.accion == 'entrenar_asistente':
                self.entrenar_asistente()
            almacen.anotar('avisos', asdict(a))
            nuevos.append(a)
        if self.ciclo is not None:
            for a in nuevos:
                if a.accion in del_ciclo:
                    self.pendientes[a.clave] = a.texto
            motivos_ciclo = list(self.pendientes.values())
        if motivos_ciclo:
            admitida = self.ciclo(motivos_ciclo)
            # Sin plan o con datos incompletos, arreglar la causa debe permitir solicitar de nuevo el mismo lote: queda
            # pendiente y se pide en la vuelta siguiente. 113:RF-104: hasta el 06-12 se sacaba de ``vistos`` y la vuelta
            # siguiente anotaba el mismo aviso otra vez: «asistente:45» quedó una vez por minuto en ``avisos.jsonl``
            # (3160 avisos «asistente:» desde el 29-11, 3,7 MB) mientras la web tenía otro trabajo.
            if admitida is not False:
                self.pendientes.clear()
        fecha = fecha or datetime.now().astimezone()
        filas = almacen.leer('suite', 1)
        interrumpida = revisar_suite(filas, self.proceso_vivo)
        if interrumpida is not None:
            almacen.anotar('avisos', asdict(interrumpida))
            nuevos.append(interrumpida)
        ultima = (filas or [{}])[-1].get('fecha')
        if toca_suite(fecha, ultima, self.hora_suite):
            # 081:RF-37: en un hilo de este proceso, moría con la web y dejaba «empezada» para siempre.
            lanzar_suite_separada(self.repo)
        return nuevos

    def vuelta(self) -> list[Aviso]:
        """Una vuelta del bucle: ``tic`` sin dejar que su fallo tumbe la web.

        086:RF-138: el fallo se avisa con su ``fichero:línea`` y una vez por causa. Del 24-10 al 26-11 quedaron
        3391 avisos «la vigilancia falló: TypeError(…)» idénticos, uno por minuto, sin decir dónde fallaba.
        """
        try:
            return self.tic()
        except Exception as exc:  # noqa: BLE001 - la vigilancia no puede tumbar la web
            donde = donde_fallo(exc)
            clave = f'vigilancia:{type(exc).__name__}:{donde}'
            if clave not in self.vistos:
                self.vistos.add(clave)
                almacen.anotar('avisos', {'clave': clave, 'nivel': 'error',
                                          'texto': f'la vigilancia falló: {exc!r} en {donde}'})
            return []

    def arrancar(self) -> threading.Thread:
        def bucle():
            while not self._parar.wait(self.intervalo_s):
                self.vuelta()

        hilo = threading.Thread(target=bucle, name='csg-vigilancia', daemon=True)
        hilo.start()
        return hilo

    def parar(self) -> None:
        self._parar.set()

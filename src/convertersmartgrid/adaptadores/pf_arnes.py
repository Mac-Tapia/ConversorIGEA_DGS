"""Arnés de DIgSILENT: un solo dueño del motor en la máquina y una conexión común (spec 019).

El motor de PowerFactory solo admite un proceso a la vez. El 2026-10-15, con CA191, una
sesión lanzaba guiones mientras otra tenía DIgSILENT y los suyos morían con «Exit with
error code 4002» sin esperar ni decir quién lo tenía; la web solo ponía en fila los
suyos. Aquí el turno es de la máquina: un fichero creado en exclusiva que dice qué
proceso, qué guion y desde cuándo (RF-1, RF-2), que se libera solo si su dueño murió
(RF-4); y una conexión que reintenta mientras el motor siga ocupado (RF-3) y escribe la
primera línea en cuanto DIgSILENT responde (RF-6, 005:RF-21).

    from convertersmartgrid.adaptadores.pf_arnes import conectar, PFNoDisponible
    app = conectar('ajuste_cabecera_pf.py')     # el turno se suelta al salir el proceso
"""

from __future__ import annotations

from ..dominio.util import TOPE_INTENTOS_CERROJO, describir_cerrojo, intentar_cerrojo, publicar_duradero

import atexit
import importlib
import json
import os
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

#: Espera máxima por el motor (usuario, 2026-10-15: «10 minutos es suficiente»).
ESPERA_S = 600.0
#: Cada cuánto se mira si el motor quedó libre y se reintenta la conexión.
PAUSA_S = 2.0
#: Cada cuánto se repite el aviso de espera.
AVISO_S = 30.0
#: Ruta del fichero de turno para las pruebas o para otra máquina.
VARIABLE_TURNO = 'CSG_PF_TURNO'
#: Código de PowerFactory cuando otro proceso tiene el motor.
MOTOR_OCUPADO = '4002'
#: Lo que se espera a un proceso que soltó el turno al salir y aún cierra DIgSILENT
#: (019:RF-19); pasado, se le toma el turno igual.
CIERRE_S = 120.0
#: 019:RF-30: lo que se espera a que se cierre un PowerFactory.exe visto al pedir el turno antes de darlo por abierto a
#: mano. Pisco, 2026-12-12 01:05: el servidor se cerró por memoria (RF-29), el siguiente arrancó 8 s después y vio el
#: proceso 10568, ya cerrándose; «Con proyecto» y los estudios fallaron con «abierto a mano».
GRACIA_MANUAL_S = 90.0
#: Plazo para que ``GetApplicationExt`` responda (RF-23). Menor que el de la primera línea
#: de la web (180 s, ``jobs.LIMITE_ARRANQUE_PF_S``) para que el motivo lo dé el arnés
#: (RF-24); las conexiones normales tardan de 12 a 55 s (2026-10-24).
CONEXION_S = 150.0
#: Código de salida de un guion que el vigía terminó porque DIgSILENT no respondió (RF-23);
#: el de «fallo temporal, reintente» de ``sysexits.h``.
SIN_RESPUESTA = 75
#: Cada cuánto mira el vigía si ya conectó.
VIGIA_PAUSA_S = 0.25


class PFNoDisponible(RuntimeError):
    """No se puede hablar con DIgSILENT: sin API, ocupado más del límite o abierto a mano."""


class BorradoFueraDeProyecto(RuntimeError):
    """Se pidió borrar un objeto que no es del proyecto de la orden (084:RF-24)."""


def exigir_fuera_de_pruebas(modulo: Any, entorno: Any = None) -> None:
    """Una prueba no llega al DIgSILENT real (084:RF-21, RF-22).

    Las pruebas corren con datos sintéticos y el doble ``tests/fake_pf.py``. Con la API real esos datos
    dejarían proyectos en la base del operador, y no le prueban nada (usuario, 2026-10-01: «no hagas la
    prueba con datos no reales»). ``PYTEST_CURRENT_TEST`` lo heredan también los guiones que lanza una
    prueba; lo real se reconoce por ser la extensión compilada, que un doble nunca es.
    """
    entorno = os.environ if entorno is None else entorno
    if entorno.get('PYTEST_CURRENT_TEST') and Path(getattr(modulo, '__file__', '') or '').suffix.lower() == '.pyd':
        raise PFNoDisponible('Una prueba con datos sintéticos no se conecta al DIgSILENT real; '
                             'en DIgSILENT se prueba desde la web y con un proyecto importado.')


def proyecto_de(obj: Any) -> Any:
    """El ``IntPrj`` que contiene el objeto, o ``None`` si está fuera de todo proyecto."""
    actual = obj
    while actual is not None:
        if actual.GetClassName() == 'IntPrj':
            return actual
        actual = actual.GetParent()
    return None


def borrar_en_su_proyecto(obj: Any, proyecto: Any) -> Any:
    """``Delete`` solo si ``obj`` es del proyecto de la orden; si no, no se ejecuta (084:RF-24).

    Borrar en DIgSILENT no se deshace: una orden de limpiar un proyecto, aplicada también a otro, se
    llevó una SET nueva que era la obra planificada de ese otro (2026-11-01) y hubo que recrearla.
    """
    dueno = proyecto_de(obj)
    if proyecto is None or dueno is None or dueno.GetFullName() != proyecto.GetFullName():
        raise BorradoFueraDeProyecto(
            f"{getattr(obj, 'loc_name', obj)!r} es de {getattr(dueno, 'loc_name', None)!r}, no del proyecto de la "
            f"orden {getattr(proyecto, 'loc_name', None)!r}: no se borra.")
    return obj.Delete()


def _terminar_proceso(pid: int, codigo: int) -> None:
    """Termina ``pid`` con ``codigo``: en Windows con ``TerminateProcess``, que lo deja como
    código de salida; en otro sistema, con ``SIGKILL``."""
    if os.name == 'nt':
        import ctypes

        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x0001, False, int(pid))                     # PROCESS_TERMINATE
        if h:
            k32.TerminateProcess(h, int(codigo))
            k32.CloseHandle(h)
        return
    import signal

    os.kill(int(pid), signal.SIGKILL)


def vigilar_conexion(pid: int, plazo_s: float, marca: str | Path, turno: str | Path, *,
                     reloj: Callable[[], float] = time.monotonic,
                     dormir: Callable[[float], None] = time.sleep,
                     vivo: Callable[[int], bool] | None = None,
                     terminar: Callable[[int, int], None] = _terminar_proceso,
                     salida=None) -> bool:
    """El vigía de una conexión (RF-23), en un proceso aparte del guion.

    Corre fuera porque una llamada colgada a DIgSILENT puede retener el intérprete del
    guion, y entonces ningún hilo suyo llega a actuar. ``conectar`` escribe en ``marca``
    cada vez que DIgSILENT responde (un 4002 que se reintenta, RF-3, vuelve a contar el
    plazo) y «fin» al terminar de conectar. Si pasan ``plazo_s`` sin respuesta y el guion
    sigue vivo, escribe el motivo en la salida que comparten, lo termina con
    :data:`SIN_RESPUESTA` y suelta su turno. Devuelve si tuvo que terminarlo.
    """
    vivo = pid_vivo if vivo is None else vivo
    marca = Path(marca)

    def leida() -> tuple[str, float] | None:
        try:
            return marca.read_text(encoding='utf-8').strip(), marca.stat().st_mtime
        except OSError:
            return None

    ultima, limite = leida(), reloj() + plazo_s
    while True:
        actual = leida()
        if (actual and actual[0] == 'fin') or not vivo(pid):
            return False
        if actual != ultima:
            ultima, limite = actual, reloj() + plazo_s                    # respondió: otra vez
        if reloj() >= limite:
            break
        dormir(VIGIA_PAUSA_S)
    print(f'ERROR: DIgSILENT no respondió al conectar en {plazo_s:g} s (proceso {pid}): se termina '
          'el guion y se suelta su turno. Suele pasar justo después de cerrarse otro proceso de '
          'DIgSILENT; reintente (019:RF-23).', file=salida or sys.stdout, flush=True)
    terminar(pid, SIN_RESPUESTA)
    ruta = Path(turno)
    dueno = leer_turno(ruta)
    if dueno and int(dueno.get('pid') or 0) == int(pid):
        _borrar_si_sigue(ruta, dueno)
    return True


def _anotar(marca: Path, texto: str) -> None:
    try:
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(texto, encoding='utf-8')
    except OSError:
        pass


def _lanzar_vigia(plazo_s: float, marca: Path, turno: Path):
    """El vigía en su propio intérprete, con la salida del guion para que el motivo llegue
    al Registro de la web o a la consola."""
    src = str(Path(__file__).resolve().parents[2])
    codigo = (f'import sys; sys.path.insert(0, {src!r}); from convertersmartgrid.adaptadores.pf_arnes import vigilar_conexion; '
              f'vigilar_conexion({os.getpid()}, {float(plazo_s)!r}, {str(marca)!r}, {str(turno)!r})')
    banderas = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        return subprocess.Popen([sys.executable, '-c', codigo], stdin=subprocess.DEVNULL,
                                creationflags=banderas)
    except OSError:
        return None                       # sin vigía, la conexión sigue como antes


def ruta_turno() -> Path:
    """El fichero de turno de la máquina, común a la web, el CLI y otras sesiones."""
    if os.environ.get(VARIABLE_TURNO):
        return Path(os.environ[VARIABLE_TURNO])
    base = os.environ.get('LOCALAPPDATA') or tempfile.gettempdir()
    return Path(base) / 'convertersmartgrid' / 'powerfactory.turno'


def pid_vivo(pid: int) -> bool:
    """Si el proceso ``pid`` sigue vivo, sin tocarlo.

    En Windows ``os.kill(pid, 0)`` no consulta: termina el proceso. Se pregunta su código
    de salida con la API de Windows.
    """
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        codigo = ctypes.c_ulong()
        ok = kernel.GetExitCodeProcess(handle, ctypes.byref(codigo))
        kernel.CloseHandle(handle)
        return bool(ok) and codigo.value == 259           # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def inicio_proceso(pid: int) -> int | None:
    """Instante de creación del proceso ``pid`` (unidades del sistema), o ``None``.

    El par (pid, inicio) identifica un proceso aunque Windows reutilice su número: un
    turno de un proceso muerto cuyo pid tomó otro no debe parecer vivo (esperas de 10 min)
    ni llevar a cerrar un proceso ajeno (019:RF-19).
    """
    if pid <= 0:
        return None
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes

        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            tiempos = [wintypes.FILETIME() for _ in range(4)]
            if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in tiempos)):
                return None
            creado = tiempos[0]
            return (creado.dwHighDateTime << 32) | creado.dwLowDateTime
        finally:
            kernel.CloseHandle(handle)
    try:
        campos = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return int(campos[19])
    except (OSError, IndexError, ValueError):
        return None


def dueno_vivo(dueno: dict | None, vivo: Callable[[int], bool] = pid_vivo,
               inicio: Callable[[int], int | None] = inicio_proceso) -> bool:
    """Si el proceso que escribió ``dueno`` sigue vivo: su pid y, si se anotó, su inicio."""
    if not dueno:
        return False
    pid = int(dueno.get('pid') or 0)
    if not vivo(pid):
        return False
    anotado = dueno.get('inicio')
    if anotado is None:
        return True
    actual = inicio(pid)
    return actual is None or actual == anotado


def leer_turno(ruta: Path | None = None) -> dict | None:
    """Quién tiene el motor: ``{pid, inicio, guion, desde}``, o ``None`` si nadie."""
    try:
        return json.loads((ruta or ruta_turno()).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _escribir_turno(ruta: Path, datos: dict) -> None:
    """Reescribe el turno de golpe: quien lo lee nunca ve un fichero a medias."""
    # 001:RF-5: en Windows ``replace`` falla con «acceso denegado» si otro proceso lee el turno en ese
    # instante; ``publicar_duradero`` lo reintenta (086:RF-54) y limpia su temporal si no lo consigue.
    publicar_duradero(ruta, json.dumps(datos))


def marcar_turno(ruta: Path | None = None, **campos: Any) -> None:
    """Añade ``campos`` al turno si es de este proceso (p. ej. ``conectado``)."""
    ruta = ruta or ruta_turno()
    dueno = leer_turno(ruta)
    if dueno and int(dueno.get('pid') or 0) == os.getpid():
        _escribir_turno(ruta, {**dueno, **campos})


def _borrar_turno(ruta: Path) -> None:
    """Borra el turno; como al escribirlo, en Windows falla si otro proceso lo lee en ese instante (019:RF-28).

    Si sigue ocupado no se cae: el bucle del turno lo volverá a ver y a intentar.
    """
    for intento in range(20):
        try:
            ruta.unlink()
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if intento < 19:
                time.sleep(0.05)


def _borrar_si_sigue(ruta: Path, dueno: dict) -> None:
    """Borra el turno solo si sigue siendo ``dueno``.

    Dos procesos que ven a la vez un dueño muerto lo borraban los dos: el segundo
    borraba el turno recién tomado por el primero y entraban ambos (019:RF-19).
    """
    # 113:RF-113: leer, comparar y borrar bajo la guardia del sistema, como el turno de la GPU. Sin ella, entre la lectura
    # y el borrado otro proceso podía haber tomado el turno, y se borraba el suyo.
    from ..aplicacion.training_coordinator import abrir_guardia_exclusiva

    limite = time.monotonic() + 10.0
    while True:
        try:
            guardia = abrir_guardia_exclusiva(ruta.with_name(ruta.name + '.guard'))
            break
        except BlockingIOError:
            if time.monotonic() > limite:
                return                                        # otro libera o toma el turno ahora; se vuelve a mirar
            time.sleep(0.05)
    try:
        if leer_turno(ruta) == dueno:
            _borrar_turno(ruta)
    finally:
        guardia.close()


def _abierto_a_mano() -> list[int]:
    from .powerfactory_env import powerfactory_abierto

    return powerfactory_abierto()


def ultima_causa(cola: Path | None = None) -> str | None:
    """091:RF-2, RF-4: lo que dijo el último arranque del servidor; ``None`` si no dejó error.

    Solo del último intento: una línea de ayer daba por causa algo que ya no pasa.
    """
    registro = (cola or ruta_cola()) / 'servidor.log'
    try:
        with open(registro, encoding='utf-8', errors='replace') as f:
            lineas = f.readlines()[-200:]
    except OSError:
        return None
    inicio = max((i for i, x in enumerate(lineas) if 'conectando con DIgSILENT' in x), default=None)
    if inicio is None:
        return None
    errores = [x for x in lineas[inicio:] if 'ERROR:' in x]
    return errores[-1].split('ERROR:', 1)[1].strip() if errores else None


#: 086:RF-130: lo que dice la web cuando el motor lo tiene otra sesión; no es un problema de licencia.
OCUPADO_POR_OTRA_SESION = 'DIgSILENT está ocupado por otra sesión; espere su turno'


def ocupado_por_otra_sesion(dueno: dict | None, *, vivo: Callable[[dict | None], bool] = dueno_vivo,
                            propio: str | None = None) -> bool:
    """086:RF-130: el turno lo tiene un proceso vivo que no es el servidor de DIgSILENT de este programa.

    El servidor propio que se quedó abierto tras un fallo no es «otra sesión»: la causa es otra y se busca después.
    """
    if not dueno or not vivo(dueno):
        return False
    if propio is None:
        from .powerfactory_env import tools_dir

        propio = os.path.normcase(str(tools_dir().resolve()))
    return not (dueno.get('guion') == SERVIDOR and os.path.normcase(str(dueno.get('codigo') or '')) == propio)


def causa_sin_conexion(abierto: Callable[[], list[int]] | None = None, cola: Path | None = None,
                       turno: Callable[[], dict | None] | None = None) -> str:
    """091:RF-1 a RF-3: por qué una acción no pudo usar DIgSILENT, y qué hacer.

    La web decía «Ábralo y reintente» y lo que hacía falta era cerrarlo (019:RF-13): TM192, 2026-11-05.
    086:RF-130 (revisión de motores del 19-11): tras esperar diez minutos a que otra sesión soltase el motor, el guion
    sale con 3 y la web decía «compruebe su licencia»; ahora se mira antes quién tiene el turno. Con una ``cola``
    explícita (otra cola, una prueba) el turno se pasa también explícito: el de la máquina sería el de otra cola.
    """
    manuales = (abierto or _abierto_a_mano)()
    if manuales:
        return (f'DIgSILENT está abierto a mano (proceso {", ".join(map(str, manuales))}): ciérrelo y vuelva a '
                'intentarlo; la acción necesita usarlo sola.')
    dueno = (turno or (leer_turno if cola is None else (lambda: None)))()
    if ocupado_por_otra_sesion(dueno):
        desde = f' desde {dueno.get("desde")}' if dueno.get('desde') else ''
        return f'{OCUPADO_POR_OTRA_SESION} y vuelva a intentarlo (lo tiene {dueno.get("guion")}{desde}).'
    causa = ultima_causa(cola)
    if causa:
        return f'No se pudo usar DIgSILENT: {causa}'
    if muerte_reciente(cola):
        return MURIO_A_MITAD
    return 'No se pudo conectar con DIgSILENT: compruebe su licencia; el detalle está en el Registro.'


#: 091:RF-35: lo que dice la web cuando el proceso de DIgSILENT murió atendiendo la orden; no es la licencia.
MURIO_A_MITAD = ('El proceso de DIgSILENT murió a mitad de la orden; suele ser falta de memoria del equipo: '
                 'cierre lo que no use (otro cálculo, un entrenamiento) y vuelva a intentarlo; el detalle está en el Registro.')
#: 091:RF-35: hasta cuándo una orden muerta explica el fallo de ahora (como RF-2, lo de hace horas no).
VENTANA_MUERTE_S = 15 * 60


def muerte_reciente(cola: Path | None = None, *, ahora: Callable[[], float] = time.time) -> bool:
    """091:RF-35: una orden cuyo proceso de DIgSILENT murió a mitad en los últimos minutos.

    El 24-11 el ajuste de Pisco falló así (el equipo se quedó sin memoria) y la web dijo «compruebe su licencia»: la
    muerte la anota el servidor siguiente en el registro de la orden (``pf_servidor.limpiar_cola``) antes de volver a
    conectar, y ``ultima_causa`` solo mira lo que viene después de la última conexión."""
    carpeta = cola or ruta_cola()
    try:
        recientes = [p for p in carpeta.glob('*.log') if p.name != 'servidor.log'
                     and ahora() - p.stat().st_mtime <= VENTANA_MUERTE_S]
    except OSError:
        return False
    for p in recientes:
        try:
            if 'murió a mitad' in p.read_text(encoding='utf-8', errors='replace'):
                return True
        except OSError:
            continue
    return False


def barrer_marcas(ruta: Path, vivo: Callable[[int], bool] = pid_vivo) -> None:
    """091:RF-6: las marcas de conexión de procesos muertos; un proceso cortado no borra la suya.

    En la cola quedaban ``powerfactory.conexion_<pid>`` de hace días, de procesos ya cerrados.
    """
    for marca in ruta.parent.glob(f'{ruta.stem}.conexion_*'):
        pid = marca.name.rsplit('_', 1)[-1]
        if pid.isdigit() and not vivo(int(pid)):
            try:
                marca.unlink()
            except OSError:
                pass                        # otro la está retirando


def carpeta_del_codigo(guion: str | Path | None = None) -> str:
    """La carpeta del guion que corre, para saber de qué worktree es un proceso (019:RF-27)."""
    return os.path.normcase(str(Path(guion or sys.argv[0]).resolve().parent))


def tomar_turno(guion: str, *, espera_s: float = ESPERA_S,
                aviso: Callable[[str], None] = print,
                vivo: Callable[[int], bool] = pid_vivo,
                abierto: Callable[[], list[int]] = _abierto_a_mano,
                reloj: Callable[[], float] = time.monotonic,
                dormir: Callable[[float], None] = time.sleep,
                inicio: Callable[[int], int | None] = inicio_proceso,
                ahora: Callable[[], float] = time.time,
                gracia_manual_s: float = GRACIA_MANUAL_S) -> Path:
    """Toma el turno del motor para este proceso o lanza :class:`PFNoDisponible`.

    RF-13: con DIgSILENT abierto a mano no se lanza nada (usuario, 2026-10-15: «avisas»); RF-30: antes se le dan
    ``gracia_manual_s`` por si es el motor de un servidor que se está cerrando.
    RF-2: si otro proceso lo tiene, se espera hasta ``espera_s`` diciendo quién.
    RF-4: si su dueño ya no vive, se libera y se sigue. El turno se crea ya entero (``crear_exclusivo``); uno
    ilegible se respeta ``GRACIA_CERROJO_S`` por si un dueño antiguo lo está escribiendo, y después se libera
    con aviso. Un dueño legible y vivo nunca se libera.
    RF-19: un dueño que soltó el turno al salir sigue con el motor hasta morir; se le
    espera hasta ``CIERRE_S``.
    """
    manuales = abierto()
    hasta = reloj() + gracia_manual_s
    while manuales and reloj() < hasta:                                      # 019:RF-30
        dormir(2.0)
        manuales = abierto()
    if manuales:
        raise PFNoDisponible(
            f'DIgSILENT está abierto a mano (proceso {", ".join(map(str, manuales))}): '
            'ciérrelo para que la acción pueda usar el motor.')
    ruta = ruta_turno()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    limite = reloj() + espera_s
    ultimo_aviso = None
    cierre_pedido = False
    propio = {'pid': os.getpid(), 'inicio': inicio(os.getpid()), 'guion': guion,
              'codigo': carpeta_del_codigo()}                                # 019:RF-27
    vueltas = 0

    def rendirse(motivo: str) -> PFNoDisponible:
        return PFNoDisponible(f'No se pudo tomar el turno de DIgSILENT ({motivo}); lo tiene: '
                              f'{describir_cerrojo(ruta, ahora)} (019:RF-2, 019:RF-4).')

    while True:
        contenido = json.dumps({**propio, 'desde': datetime.now().isoformat(timespec='seconds')})
        resultado, dueno = intentar_cerrojo(ruta, contenido, valido=lambda d: isinstance(d, dict),
                                            aviso=aviso, ahora=ahora)
        if resultado == 'otra_vez':
            # Cambió entretanto u otro se llevó el apartado: se vuelve a mirar, con tope de vueltas y de plazo.
            vueltas += 1
            if vueltas >= TOPE_INTENTOS_CERROJO:
                raise rendirse(f'{vueltas} intentos sin conseguirlo')
            if reloj() >= limite:
                raise rendirse(f'tras esperar {espera_s / 60:.0f} min')
            dormir(0.01)
            continue
        if resultado == 'espera':
            # RF-4: ilegible y reciente: puede ser un dueño que lo está escribiendo; se espera dentro del plazo.
            if reloj() >= limite:
                raise PFNoDisponible(f'DIgSILENT sigue ocupado ({dueno}) tras esperar {espera_s / 60:.0f} '
                                     'min.')
            dormir(0.05)
            continue
        if resultado == 'ocupado':
            muerto = not dueno_vivo(dueno, vivo, inicio)
            cerrado = (dueno.get('liberado') is not None
                       and ahora() - float(dueno['liberado']) > CIERRE_S)
            if muerto or cerrado:
                # RF-4: el dueño murió sin soltarlo (una sonda cortada, un guion matado).
                # RF-19: o soltó al salir y lleva más de ``CIERRE_S`` sin acabar de cerrarse.
                _borrar_si_sigue(ruta, dueno)
                aviso(f"Turno de DIgSILENT liberado: {dueno.get('guion')} (proceso "
                      f"{dueno.get('pid')}) "
                      + ('ya no estaba vivo.' if muerto else
                         f'no terminó de cerrarse en {CIERRE_S:g} s.'))
                vueltas += 1
                if vueltas >= TOPE_INTENTOS_CERROJO:
                    raise rendirse(f'{vueltas} intentos sin conseguirlo')
                continue
            if int(dueno['pid']) == os.getpid():
                return ruta
            quien = (f"{dueno.get('guion')} (proceso {dueno.get('pid')}, desde "
                     f"{dueno.get('desde')})")
            if dueno.get('liberado') is not None:
                quien += ', cerrando DIgSILENT'
            if reloj() >= limite:
                raise PFNoDisponible(
                    f'DIgSILENT sigue ocupado por {quien} tras esperar {espera_s / 60:.0f} '
                    'min.')
            if not cierre_pedido and pedir_cierre_si_ocioso(dueno):
                # RF-14: el servidor sin órdenes cede el motor en vez de esperar sus 2 min.
                cierre_pedido = True
                aviso(f'DIgSILENT lo tiene {quien} sin órdenes: se le pide que se cierre '
                      '(019:RF-14).')
                ultimo_aviso = reloj()
            if ultimo_aviso is None or reloj() - ultimo_aviso >= AVISO_S:
                aviso(f'DIgSILENT ocupado por {quien}: esperando turno.')
                ultimo_aviso = reloj()
            dormir(PAUSA_S)
            continue
        return ruta


def soltar_turno(ruta: Path | None = None, *, al_salir: bool = False) -> None:
    """Suelta el turno si es de este proceso.

    Con ``al_salir`` (``atexit``, final del servidor) el motor de DIgSILENT aún se está
    cerrando dentro del proceso: se anota la hora y el turno sigue suyo hasta que muera
    (019:RF-19). 2026-10-19: tras importar CA191_PE194 el turno quedó libre antes de que
    el motor terminase de cerrarse, y el servidor que entró 11 s después no conectó en
    180 s; medido en DIgSILENT, un proceso sigue vivo tras soltarlo.
    """
    ruta = ruta or ruta_turno()
    dueno = leer_turno(ruta)
    if not dueno or int(dueno.get('pid') or 0) != os.getpid():
        return
    if al_salir:
        _escribir_turno(ruta, {**dueno, 'liberado': time.time()})
        return
    try:
        ruta.unlink()
    except FileNotFoundError:
        pass


def _soltar_al_salir(ruta: Path) -> None:
    soltar_turno(ruta, al_salir=True)


@contextmanager
def turno_del_motor(guion: str, **kw: Any) -> Iterator[Path]:
    """El turno del motor mientras dura el bloque (RF-1)."""
    ruta = tomar_turno(guion, **kw)
    try:
        yield ruta
    finally:
        soltar_turno(ruta)


def conectar(guion: str, *, espera_s: float = ESPERA_S, modulo: Any = None,
             aviso: Callable[[str], None] = print,
             reloj: Callable[[], float] = time.monotonic,
             dormir: Callable[[float], None] = time.sleep,
             plazo_conexion_s: float = CONEXION_S, vigia: Callable | None = None,
             **turno: Any) -> Any:
    """Turno + conexión a DIgSILENT: la única llamada a ``GetApplicationExt`` (RF-5).

    El turno se suelta al salir el proceso; si muere sin soltarlo, el siguiente lo libera
    (RF-4). Lanza :class:`PFNoDisponible` sin API, con el motor ocupado más del límite o
    con DIgSILENT abierto a mano. Un vigía en otro proceso termina este si DIgSILENT no
    responde en ``plazo_conexion_s`` (RF-23); ``vigia`` lo cambia en las pruebas.
    """
    if _APP_COMPARTIDA is not None:
        # 019:RF-7: dentro del servidor, la conexión y el turno ya son suyos.
        usuario = getattr(_APP_COMPARTIDA.GetCurrentUser(), 'loc_name', '?')
        print(f'Conectado a DIgSILENT como {usuario} (proceso que se queda abierto).',
              flush=True)
        return _APP_COMPARTIDA
    salida_sin_bufer()                                                     # RF-15
    if modulo is None:
        modulo = importar_api()
    exigir_fuera_de_pruebas(modulo)                                        # 084:RF-21
    ruta = tomar_turno(guion, espera_s=espera_s, aviso=aviso, reloj=reloj, dormir=dormir,
                       **turno)
    atexit.register(_soltar_al_salir, ruta)                               # RF-19
    limite = reloj() + espera_s
    inicio = reloj()
    barrer_marcas(ruta)                                                   # 091:RF-6
    marca = ruta.with_name(f'{ruta.stem}.conexion_{os.getpid()}')
    _anotar(marca, 'conectando')
    proc_vigia = (vigia or _lanzar_vigia)(plazo_conexion_s, marca, ruta)   # RF-23
    try:
        while True:
            try:
                app = modulo.GetApplicationExt()
                break
            except Exception as exc:  # noqa: BLE001 - PowerFactory lanza su propio ExitError
                # RF-3: otro proceso de fuera del turno (DIgSILENT recién cerrado, un guion
                # de una versión anterior) aún tiene el motor: se reintenta hasta el límite.
                if MOTOR_OCUPADO in str(exc) and reloj() < limite:
                    _anotar(marca, f'reintento {reloj():.1f}')
                    aviso(f'DIgSILENT aún ocupado ({exc}); reintento.')
                    dormir(PAUSA_S)
                    continue
                soltar_turno(ruta)
                raise PFNoDisponible(f'no se pudo conectar a DIgSILENT: {exc}') from exc
        # 081:RF-76: dentro de lo vigilado. 2026-11-05 (005 T12): la importación de PRUEBA_005
        # conectó y se quedó 30 min aquí sin gastar CPU; el vigía ya había leído «fin».
        usuario = getattr(app.GetCurrentUser(), 'loc_name', '?')
    finally:
        _anotar(marca, 'fin')
        if proc_vigia is not None:
            try:
                proc_vigia.wait(timeout=5)
                marca.unlink(missing_ok=True)
            except Exception:  # noqa: BLE001, S110 - si sigue vivo, aún tiene que ver el «fin»
                pass
    # RF-20: quien corta una orden distingue un servidor que conecta de uno que atiende.
    marcar_turno(ruta, conectado=True)
    # Primera línea solo con DIgSILENT ya respondiendo: la web la espera un tiempo
    # limitado y, si no llega, corta el guion (005:RF-21, 019:RF-6).
    print(f'Conectado a DIgSILENT como {usuario} ({reloj() - inicio:.0f} s).', flush=True)
    return app


def salida_sin_bufer() -> None:
    """La salida del guion línea a línea también cuando va a un fichero (RF-15).

    Redirigida, Python la guarda en bloques: la limpieza de Chincha (2026-10-18) no mostró
    nada en 10 minutos y no se sabía si esperaba turno o borraba.
    """
    for flujo in (sys.stdout, sys.stderr):
        try:
            flujo.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass                       # un flujo sustituido (pruebas, servidor): ya va así


def importar_api(importar: Callable[[str], Any] = importlib.import_module,
                 carpeta: Callable[[], Path | None] | None = None) -> Any:
    """El módulo ``powerfactory``, buscado también en la instalación de DIgSILENT (RF-16).

    Cada sonda de esta sesión (2026-10-18) fallaba con «No module named 'powerfactory'»
    hasta poner el ``PYTHONPATH`` a mano; la web ya lo ponía a sus guiones.
    """
    try:
        return importar('powerfactory')
    except ImportError as primero:
        if carpeta is None:
            from .powerfactory_env import pf_python_dir as carpeta
        ruta = carpeta()
        if ruta is None or str(ruta) in sys.path:
            raise PFNoDisponible(f'API de DIgSILENT no disponible ({primero}).') from primero
        sys.path.insert(0, str(ruta))
        try:
            return importar('powerfactory')
        except ImportError as exc:
            raise PFNoDisponible(f'API de DIgSILENT no disponible en {ruta} ({exc}).') from exc


@contextmanager
def caso_restituido(app: Any) -> Iterator[Any]:
    """Deja activo, al terminar, el caso de estudio que lo estaba al empezar (RF-10)."""
    inicial = app.GetActiveStudyCase()
    try:
        yield inicial
    finally:
        if inicial is not None and app.GetActiveStudyCase() is not inicial:
            try:
                inicial.Activate()
            except Exception:  # noqa: BLE001 - el proyecto pudo cerrarse; no tapa el error
                pass


@contextmanager
def paso(que: str, reloj: Callable[[], float] = time.monotonic) -> Iterator[None]:
    """Escribe la duración de un paso largo: activar, flujo, guardar (RF-6)."""
    inicio = reloj()
    try:
        yield
    finally:
        print(f'  {que}: {reloj() - inicio:.1f} s', flush=True)


# --------------------------------------------------------------------------- proceso que se queda
#: Guion del proceso que mantiene DIgSILENT abierto entre órdenes (019:RF-7).
SERVIDOR = 'pf_servidor.py'
#: Sin órdenes durante este tiempo, el servidor se cierra (usuario, 2026-10-15: 2 minutos).
INACTIVIDAD_S = 120.0
#: Carpeta de la cola de órdenes para las pruebas o para otra máquina.
VARIABLE_COLA = 'CSG_PF_COLA'
#: Guiones que el servidor puede atender: los que conectan con :func:`conectar`. La
#: aceptación (importa DGS y cambia de proyecto) sigue en su propio proceso.
# Los de la spec 024 también: fuera de la lista, la lectura del gemelo tras cada acción
# cerraba el servidor y abría DIgSILENT por su cuenta (AL195 + AL198, 2026-10-23: 2,5 min
# más por ajuste y 73 s de conexión en la acción siguiente).
GUIONES_SERVIBLES = frozenset({
    # 115:RF-1, 022:RF-100: el catálogo leído de DIgSILENT y la actualización por diferencias, por el servidor.
    'actualizar_red_pf.py', 'catalogo_pf.py',
    # 022:RF-100: la auditoría del proyecto frente al DGS del archivo, de solo lectura, por el mismo servidor (11-12).
    'auditar_red_pf.py',
    # 004:RF-139, RF-140: la auditoría del libro y la tasa por alimentador, de solo lectura, por el mismo servidor.
    'auditar_bloque_pf.py',
    'ajuste_cabecera_pf.py', 'cargas_pf.py', 'casos_pf.py', 'confiabilidad_pf.py',
    'digital_twin_snapshot_pf.py', 'escanear_alimentador_pf.py',
    'escenarios_pf.py', 'estudios_pf.py', 'hojas_diagrama_pf.py', 'obras_pf.py', 'pf_proyectos.py', 'pide_pf.py',
    # 064:RF-8: conectaba con ``conectar`` pero, fuera de la lista, cada orden de la SET
    # nueva cerraba el servidor y pagaba otra conexión (12 a 55 s).
    'set_nueva_operacion_pf.py',
    # 064:T7: la aceptación de la restitución tiene que pasar por ``atender``.
    'restitucion_pf.py',
    # 098: la lectura suelta de las transferencias del operador.
    'transferencia_operador_pf.py',
    # 028:RF-49: el traslado de los cambios del operador lo lanza la web con ``_guion_pf``, como el escaneo.
    'trasladar_operador_pf.py',
    # 086:RF-150: borrar las copias de prueba desde la web; solo las de la lista que decide la web.
    'borrar_copias_prueba_pf.py',
    # 049: la web lo lanza con ``_guion_pf`` como los demás; fuera de la lista, cada orden cerraba el servidor.
    'protecciones_pf.py',
    # 017:RF-124: la lectura de dónde está hoy cada carga nueva; fuera de la lista, cada «Actualizar desde
    # DIgSILENT» cerraba el servidor y pagaba otra conexión.
    'ubicacion_cargas_pf.py',
    'transferencia_pf.py', 'transformador_set_pf.py', 'verificar_pf.py',
    # 107 (FIX-107d): la red de transmisión del área y sus estudios por año. Activa un proyecto que ya existe y
    # estudia, como estudios_pf.py (no importa DGS ni crea proyectos); fuera de la lista, cada estudio del PIT
    # cerraba el servidor y pagaba otra conexión.
    'pit_pf.py',
    # 114:RF-89, RF-90: el modelo oficial del área, su inventario y las cargas del F-100 por año; activa un
    # proyecto que ya existe, como pit_pf.py.
    'pit_modelo_area_pf.py',
    # 111:RF-4, RF-17: la variación del plano estudiada en una copia del caso; activa un proyecto que ya existe.
    'variacion_plano_pf.py'})
#: Guiones que conectan con :func:`conectar` (064:RF-1) pero corren en su propio proceso:
#: los cuatro primeros importan DGS y crean proyectos, como la aceptación; los dos últimos
#: son sondas que el operador lanza a mano.
GUIONES_EN_SU_PROCESO = frozenset({
    'build_system_grid.py', 'convertir_grupos_mdb.py', 'prueba_representacion.py',
    'run_one_study.py', 'check_pf_license.py', 'show_pf_diagram.py',
    # 081:RF-79: la aceptación nativa (importar, verificar el «Caso base») conecta ya por el arnés.
    'powerfactory_acceptance.py',
    # 004:RF-81: importa un .pfd y crea proyectos, como la aceptación.
    'pfd_diagnostico.py',
    # 004:RF-125: la tasa de crecimiento de un caso, a mano (ninguna cadena la lanza: con la tasa ya en la calibración,
    # 004:RF-127, se aplicaría dos veces; ``--planes-calibracion`` lo impide).
    'crecimiento_caso_pf.py',
    # 101:RF-25: lo físico de un caso, de vuelta a la lectura del gemelo de antes de una corrida.
    'restituir_fisico_pf.py',
    # 098:RF-72: el traslado definitivo entre alimentadores, a mano.
    'transferencia_definitiva_pf.py'})


def guiones_de_digsilent() -> set[str]:
    """113:RF-103: los guiones que conectan con DIgSILENT, los únicos que el cierre de huérfanos puede terminar.

    Hasta el 2026-12-06 contaba toda la carpeta ``tools/``: la suite nocturna (``suite_por_tandas.py --correr``)
    vive separada de su padre a propósito, y la primera orden de DIgSILENT tras las 22:00 la mataba (01, 02 y
    03-12: la suite «interrumpida» en el mismo minuto que una conexión del servidor). Igual con la cadena de
    ``sistema_web.py`` que sobrevive a un reinicio de la web, o con ``entrenamiento_remoto.py``.
    """
    return set(GUIONES_SERVIBLES) | set(GUIONES_EN_SU_PROCESO) | {'pf_cliente.py'}


_APP_COMPARTIDA: Any = None


def compartir_app(app: Any) -> None:
    """El servidor deja su conexión para los guiones que atiende en su proceso (RF-7)."""
    global _APP_COMPARTIDA
    _APP_COMPARTIDA = app


def ruta_cola() -> Path:
    if os.environ.get(VARIABLE_COLA):
        return Path(os.environ[VARIABLE_COLA])
    return ruta_turno().parent / 'cola_pf'


#: Fichero de la cola con el que se pide al servidor ocioso que se cierre (RF-14).
CIERRE = 'cerrar.pedido'


def pedir_cierre_si_ocioso(dueno: dict | None) -> bool:
    """Pide al servidor que tiene el turno que se cierre si no tiene órdenes (RF-14).

    Devuelve si lo pidió. Con una orden en curso o en fila no se toca: es trabajo de otro.
    """
    if not dueno or dueno.get('guion') != SERVIDOR:
        return False
    cola = ruta_cola()
    if not cola.is_dir() or any(cola.glob('*.en_curso.json')) or any(cola.glob('*.orden.json')):
        return False
    (cola / CIERRE).write_text(str(os.getpid()), encoding='utf-8')
    return True


def codigo_cambiado(dueno: dict | None, raiz: Path | None = None) -> bool:
    """019:RF-31: si algún módulo del paquete se guardó después de arrancar el servidor, que sigue con el anterior.

    Ica (2026-12-18): el guion se carga de nuevo en cada orden, pero lo que importa de ``convertersmartgrid`` se queda el
    de la primera; una corrección de la calibración no habría llegado a la orden siguiente, sin decirlo.
    """
    try:
        desde = datetime.fromisoformat(str((dueno or {}).get('desde'))).timestamp()
    except ValueError:
        return False
    return any(f.stat().st_mtime > desde for f in (raiz or Path(__file__).resolve().parents[1]).rglob('*.py'))


def servidor_vivo(ruta: Path | None = None) -> dict | None:
    """El servidor que tiene el turno y atiende órdenes: ``{pid, guion, desde, ...}``.

    Uno que ya se despidió (``liberado``) no atiende nada aunque su proceso siga vivo
    mientras cierra DIgSILENT (019:RF-19).
    """
    dueno = leer_turno(ruta)
    if (dueno and dueno.get('guion') == SERVIDOR and dueno.get('liberado') is None
            and dueno_vivo(dueno)):
        return dueno
    return None


#: Variable con la que la web da al cliente el identificador de su orden (019:RF-20).
VARIABLE_ORDEN = 'CSG_PF_ORDEN'


def cerrar_servidor(orden: str | None = None) -> dict | None:
    """Cierra el servidor y libera el turno (019:RF-8, RF-9); devuelve el que cerró.

    Con ``orden`` (019:RF-20) solo se cierra si el corte es suyo: si atiende esa orden, o
    si sigue sin conectar (colgado en DIgSILENT, no atiende a nadie). Si la orden aún
    espera en la cola, se retira. Antes se cerraba siempre: el corte de una acción de un
    espacio tumbaba la orden que el servidor atendía para otro.
    """
    cola = ruta_cola()
    dueno = servidor_vivo()
    if orden is not None:
        (cola / f'{orden}.orden.json').unlink(missing_ok=True)
        if dueno is None:
            return None
        if dueno.get('conectado') and not (cola / f'{orden}.en_curso.json').exists():
            return None
    if dueno is None:
        return None
    from .powerfactory_env import terminar_arbol

    try:
        terminar_arbol(int(dueno['pid']))
    except (OSError, subprocess.SubprocessError):
        pass
    _borrar_si_sigue(ruta_turno(), dueno)
    return dueno


# =========================================================================== 002:RF-48 a RF-50: el arnés común
#: 002:RF-48: lo que cambia en cada corrida sin cambiar lo que se pide (el sello del plan, el contexto de la puerta
#: nativa) y la propia referencia al informe anterior: fuera de la huella, o nada se retomaría nunca.
CLAVES_SIN_HUELLA = frozenset({'stamp', 'native_action_context', 'retomar'})


def huella_del_plan(plan: dict[str, Any]) -> str:
    """002:RF-48: la huella de lo que se pide a un guion de DIgSILENT, la misma en la web, en el guion y en la cadena.

    El JSON del plan con sus claves en orden, sin :data:`CLAVES_SIN_HUELLA`. Dos planes que piden lo mismo dan la misma
    huella aunque se hayan escrito en otra corrida; uno que cambia un alimentador, un estudio o la calibración de la que
    parte, otra.
    """
    import hashlib

    limpio = {k: v for k, v in (plan or {}).items() if k not in CLAVES_SIN_HUELLA}
    texto = json.dumps(limpio, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()[:20]


def informe_que_vale(ruta: str | Path | None, huella: str) -> dict[str, Any] | None:
    """002:RF-48: el informe anterior de un guion si se puede retomar tal cual: misma huella, sin error, sin cancelar y
    terminado. ``None`` en cualquier otro caso (no existe, no es JSON, es de otro plan): entonces se ejecuta de nuevo."""
    if not ruta:
        return None
    try:
        informe = json.loads(Path(ruta).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(informe, dict) or informe.get('huella') != huella:
        return None
    if informe.get('error') or informe.get('cancelado') or informe.get('no_terminado'):
        return None
    return informe


def cancelado_por(ruta: str | Path | None) -> Callable[[], bool]:
    """002:RF-49: la cancelación cooperativa de un guion: la web crea ``--cancel-file`` y el guion lo mira entre dos
    unidades de trabajo (un alimentador, una contingencia), nunca a mitad de una. Sin fichero, nunca está cancelado."""
    marca = Path(ruta) if ruta else None
    return lambda: bool(marca is not None and marca.exists())

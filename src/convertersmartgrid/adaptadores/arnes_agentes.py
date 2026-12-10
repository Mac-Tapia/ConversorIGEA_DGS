"""El arnés de hilos de los agentes: cada entorno en su hilo, con su registro, su cancelación y su retoma (114:RF-118).

Hasta el 2026-12-07 cada entorno de agentes se jugaba a mano en un bucle (``masac_entorno.jugar``): uno por vez, sin
registro en disco, y una corrida cortada a mitad se repetía entera. Con varios sistemas eléctricos que entrenar a la vez
(RF-115, RF-123) eso no escala, y lo jugado se perdía si la máquina se suspendía. Este arnés:

- corre cada entorno en su propio hilo (el entorno se crea dentro del hilo: no se comparte entre hilos);
- registra cada episodio, al terminarlo, en una línea del JSONL de su entorno: índice, semilla, acciones, huella de la
  observación de cada paso, recompensa, en norma, motor, la huella de las reglas del conversor
  (``reglas_conversor.huella``, RF-113) y la versión de la política;
- se cancela por un fichero (``<carpeta>/cancelar`` para todos, ``<carpeta>/<entorno>.cancelar`` para uno): al verlo,
  el episodio en curso termina y se registra, y el hilo para sin perder nada de lo hecho;
- retoma desde el último episodio registrado sin repetirlo: la semilla de cada episodio sale de la semilla base y de su
  índice, así que una corrida cortada y retomada deja las mismas líneas que una seguida;
- nunca toca DIgSILENT: un entorno cuyo evaluador declara DIgSILENT se rechaza antes de jugar, y uno cuyo motor dice
  serlo se corta tras el ``reset`` o el primer paso que lo diga (el carril de DIgSILENT es único y serie, spec 019);
- juzga cada episodio con ``reglas_conversor.episodio_admitido`` (RF-110) con las obras físicas de cada alimentador y
  su propio modo, no con las maniobras de la SET ni con un modo común;
- una política, un entorno o un evaluador que usan la GPU (el PINN del oráculo) juegan cada episodio dentro del turno
  de GPU del proyecto
  (``trabajadores_ml.turno_gpu_si``, 106:RF-2) y, dentro del proceso, de uno en uno: la guardia del turno es exclusiva
  por máquina y dos hilos del mismo proceso se la disputarían.

Los hilos no ganan CPU por el GIL; aquí no se busca velocidad de cálculo sino que varios entornos avancen y se
registren a la vez mientras esperan su motor o su turno de GPU. Para repartir CPU pura, procesos (skill del backend).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from collections.abc import Callable, Iterable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..dominio import reglas_conversor

#: El fichero que cancela todos los entornos de la carpeta del arnés (convención de ``aprendizaje_continuo``).
CANCELAR_TODOS = 'cancelar'
#: Tope de pasos de un episodio: un entorno que nunca termina no deja el hilo colgado para siempre.
PASOS_MAXIMOS = 10_000
#: Lo que delata un motor de DIgSILENT en lo que devuelve el entorno.
_MOTORES_DIGSILENT = ('digsilent', 'powerfactory')
_NOMBRE_VALIDO = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$')


class ArnesError(ValueError):
    """Un trabajo que el arnés no puede correr o un registro que no puede retomar."""


@dataclass(frozen=True)
class Trabajo:
    """Un entorno que correr: su nombre (el de su JSONL), cómo crearlo, su política, cuántos episodios y su semilla.

    ``politica`` tiene ``version`` (texto), ``elegir(agente, observación, máscara, rng) -> int`` y, si usa la GPU,
    ``usa_gpu = True``. ``crear_entorno`` devuelve un entorno paralelo de PettingZoo como ``EntornoAgente``.
    """

    nombre: str
    crear_entorno: Callable[[], Any]
    politica: Any
    episodios: int
    semilla: int = 0


@dataclass
class ResultadoArnes:
    """Lo que dejó un entorno: cuántos episodios hay en su registro, cuántos jugó esta corrida y por qué paró."""

    nombre: str
    registro: Path
    hechos: int = 0
    nuevos: int = 0
    cancelado: bool = False
    error: str | None = None
    episodios: list[dict[str, Any]] = field(default_factory=list)


def semilla_de(semilla_base: int, indice: int) -> int:
    """La semilla del episodio ``indice``: solo depende de la base y del índice, para que retomar no cambie nada."""
    return int(np.random.SeedSequence([int(semilla_base), int(indice)]).generate_state(1, dtype=np.uint32)[0])


def leer_registro(ruta: Path | str) -> list[dict[str, Any]]:
    """Los episodios de un registro; una última línea a medias (la máquina se cortó escribiéndola) se quita del fichero.

    Una línea rota en medio, o índices que no siguen 0, 1, 2…, no se arreglan solos: se dice, porque retomar encima
    repetiría o saltaría episodios.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        return []
    datos = ruta.read_bytes()
    lineas = datos.split(b'\n')
    episodios: list[dict[str, Any]] = []
    bueno = 0  # bytes hasta el final de la última línea completa y válida
    for n, linea in enumerate(lineas):
        ultima = n == len(lineas) - 1
        if not linea.strip():
            if not ultima:
                bueno += len(linea) + 1
            continue
        try:
            fila = json.loads(linea.decode('utf-8'))
            if ultima:  # sin salto de línea al final: se cortó al escribirla
                raise ValueError('línea sin terminar')
        except (ValueError, UnicodeDecodeError):
            if ultima:
                break
            raise ArnesError(f'{ruta.name}: línea {n + 1} ilegible en medio del registro') from None
        if fila.get('indice') != len(episodios):
            raise ArnesError(f'{ruta.name}: línea {n + 1} con índice {fila.get("indice")}, se esperaba {len(episodios)}')
        episodios.append(fila)
        bueno += len(linea) + 1
    if bueno < len(datos):
        with ruta.open('r+b') as f:
            f.truncate(bueno)
    return episodios


def _rechazar_digsilent(entorno: Any, nombre: str) -> None:
    """Rechazo previo para quien lo declare (``usa_digsilent = True`` en el entorno o su evaluador).

    Ningún evaluador del conversor lo declara hoy (solo los módulos de la web), así que el control que de verdad cuenta
    es el del motor: ``jugar_episodio`` lo mira tras el ``reset`` y tras cada paso, y corta en cuanto lo ve.
    """
    evaluador = getattr(entorno, 'evaluador', None)
    if getattr(entorno, 'usa_digsilent', False) or getattr(evaluador, 'usa_digsilent', False):
        raise ArnesError(f'{nombre}: el entorno usa DIgSILENT; el arnés de los agentes solo corre el motor abierto')


def _motor_permitido(motor: Any, nombre: str) -> None:
    if motor and any(m in str(motor).casefold() for m in _MOTORES_DIGSILENT):
        raise ArnesError(f'{nombre}: el episodio lo resolvió «{motor}»; el arnés de los agentes nunca toca DIgSILENT')


def usa_gpu(politica: Any, entorno: Any) -> bool:
    """Si un episodio toca la GPU: la política, el entorno o su evaluador lo declaran, o el evaluador mide con un PINN.

    El PINN del gemelo solo corre en CUDA (``digital_twin.oraculo`` usa ``dispositivo()``), y ``OraculoConRespaldo``
    (114:RF-48) lo llama en cada paso de ``EntornoAgente.step``: con una política de CPU, dos hilos lo usarían a la vez
    fuera del turno de la GPU si solo se mirara la política.
    """
    evaluador = getattr(entorno, 'evaluador', None)
    candidatos = (politica, entorno, evaluador, getattr(evaluador, 'pinn', None))
    if any(getattr(x, 'usa_gpu', False) is True for x in candidatos if x is not None):
        return True
    return getattr(evaluador, 'pinn', None) is not None


def obras_por_agente(entorno: Any) -> dict[str, list[str]] | None:
    """Las obras físicas del episodio por el código del agente que las hizo, o ``None`` si el entorno no lo dice.

    ``acciones_hechas()`` (lo que ``resultado()['obras']`` devuelve) lleva también las tomas, consignas y
    transferencias de los agentes de SET y de sistema: juzgar 101:RF-21 con esa lista descartaba una recalibración que
    solo había movido una toma. Se sacan del historial las de ``OBRAS_DE_ALIMENTADOR`` y se agrupan por el código del
    agente, porque el modo es de cada alimentador (``EntornoAgente`` da ``'desde_cero'`` al que no está en ``modos``).
    """
    historial = getattr(entorno, 'historial', None)
    if historial is None:
        return None
    from .masac_entorno import OBRAS_DE_ALIMENTADOR

    por: dict[str, list[str]] = {}
    for paso in historial:
        for agente, (tipo, elemento) in sorted((paso.get('acciones') or {}).items()):
            if tipo in OBRAS_DE_ALIMENTADOR:
                codigo = str(agente).split(':', 1)[-1]
                por.setdefault(codigo, []).append(f'{agente}:{tipo}:{elemento}')
    return por


def juzgar(entorno: Any, obras: list[Any], nombre: str = '') -> tuple[bool, list[str]]:
    """114:RF-110 con el modo de cada alimentador: cada grupo de obras físicas con el modo de quien las hizo."""
    modos = dict(getattr(entorno, 'modos', None) or {})
    por = obras_por_agente(entorno)
    if por is None:
        if modos:
            # Sin historial no se sabe qué agente hizo cada obra ni si era física: aplicar un modo a todas descartaría
            # episodios buenos o admitiría malos. Se dice en vez de adivinar.
            raise ArnesError(f'{nombre}: el entorno tiene modos pero no su historial; no se puede juzgar '
                             'la recalibración por alimentador')  # 101:RF-21
        return reglas_conversor.episodio_admitido({'obras': list(obras)})
    motivos: list[str] = []
    for codigo, grupo in sorted(por.items()):
        _ok, m = reglas_conversor.episodio_admitido({'obras': grupo, 'modo': modos.get(codigo, 'desde_cero')})
        motivos.extend(f'{codigo}: {x}' for x in m)
    return not motivos, motivos


def _a_json(valor: Any) -> Any:
    if isinstance(valor, np.generic):
        return valor.item()
    if isinstance(valor, np.ndarray):
        return valor.tolist()
    raise TypeError(f'no serializable: {type(valor).__name__}')


def _huella_obs(obs: Mapping[str, Any]) -> str:
    """La huella de lo que vieron los agentes en un paso: la observación entera no cabe en el registro de cada episodio,
    pero con la huella se comprueba que una repetición vio lo mismo."""
    h = hashlib.sha256()
    for agente in sorted(obs):
        h.update(agente.encode('utf-8'))
        h.update(np.ascontiguousarray(obs[agente]['observation'], dtype=np.float32).tobytes())
    return h.hexdigest()[:16]


def jugar_episodio(entorno: Any, politica: Any, *, indice: int, semilla_base: int, nombre: str = '') -> dict[str, Any]:
    """Un episodio entero con su línea de registro; la política recibe un generador sembrado con la semilla del episodio."""
    semilla = semilla_de(semilla_base, indice)
    rng = np.random.default_rng(semilla)
    obs, _info = entorno.reset(seed=semilla)
    # El motor se mira en cuanto el entorno lo dice (EntornoAgente ya evalúa el flujo en el reset), no al final: con un
    # evaluador de DIgSILENT se jugaría si no el episodio entero fuera de su carril serie (spec 019).
    _motor_permitido(getattr(getattr(entorno, 'estado', None), 'motor', None), nombre)
    pasos: list[dict[str, Any]] = []
    total = 0.0
    ultimo: Mapping[str, Any] = {}
    while entorno.agents:
        if len(pasos) >= PASOS_MAXIMOS:
            raise ArnesError(f'{nombre}: el episodio {indice} pasó de {PASOS_MAXIMOS} pasos sin terminar')
        acciones = {a: int(politica.elegir(a, obs[a]['observation'], obs[a]['action_mask'], rng))
                    for a in entorno.agents}
        huella_obs = _huella_obs(obs)
        obs, recompensas, _terminados, _truncados, info = entorno.step(acciones)
        # La recompensa del entorno de obras es común a todos sus agentes (114:RF-4); con la media vale también para un
        # entorno que la reparta por agente.
        r = float(np.mean([float(v) for v in recompensas.values()])) if recompensas else 0.0
        total += r
        pasos.append({'acciones': dict(sorted(acciones.items())), 'obs': huella_obs, 'recompensa': r})
        if info:
            ultimo = next(iter(info.values())) or ultimo
            _motor_permitido(ultimo.get('motor'), nombre)
    if hasattr(entorno, 'resultado'):
        res = entorno.resultado('arnes')
        en_norma, motor, obras = res.get('en_norma'), res.get('motor'), res.get('obras') or []
    else:
        en_norma, motor, obras = ultimo.get('en_norma'), ultimo.get('motor'), ultimo.get('obras') or []
    motor = str(motor or '')
    _motor_permitido(motor, nombre)
    # 114:RF-110: el mismo filtro que aplica el conversor antes de entrenar; aquí se anota, no se descarta, para que el
    # registro diga todo lo jugado y quien entrene decida con el motivo a la vista.
    admitido, motivos = juzgar(entorno, list(obras), nombre)
    return {'indice': indice, 'semilla': semilla, 'semilla_base': int(semilla_base), 'pasos': pasos,
            'recompensa': total, 'en_norma': None if en_norma is None else bool(en_norma), 'motor': motor,
            'obras': list(obras), 'admitido': admitido, 'motivos': motivos,
            'reglas': reglas_conversor.huella(), 'politica': str(getattr(politica, 'version', '') or '')}


def _turno_gpu_del_proyecto(nombre: str, usa_gpu: bool) -> AbstractContextManager[Any]:
    from ..aplicacion.trabajadores_ml import turno_gpu_si
    return turno_gpu_si(nombre, usa_gpu)


class Arnes:
    """Corre los trabajos en hilos, uno por entorno, con su registro JSONL en ``carpeta``."""

    def __init__(self, carpeta: Path | str, *,
                 turno_gpu: Callable[[str, bool], AbstractContextManager[Any]] | None = None,
                 al_registrar: Callable[[str, dict[str, Any]], None] | None = None) -> None:
        self.carpeta = Path(carpeta)
        self.turno_gpu = turno_gpu or _turno_gpu_del_proyecto
        self.al_registrar = al_registrar
        # La guardia del turno es exclusiva por máquina: dos hilos de este proceso que la pidieran a la vez chocarían.
        self._gpu = threading.Lock()

    def registro(self, nombre: str) -> Path:
        return self.carpeta / f'{nombre}.jsonl'

    def fichero_cancelar(self, nombre: str | None = None) -> Path:
        return self.carpeta / (CANCELAR_TODOS if nombre is None else f'{nombre}.cancelar')

    def cancelar(self, nombre: str | None = None) -> Path:
        """Pide parar a un entorno (o a todos): termina su episodio en curso y para."""
        ruta = self.fichero_cancelar(nombre)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text('cancelar\n', encoding='utf-8')
        return ruta

    def _cancelado(self, nombre: str) -> bool:
        return self.fichero_cancelar().is_file() or self.fichero_cancelar(nombre).is_file()

    def correr(self, trabajos: Iterable[Trabajo]) -> dict[str, ResultadoArnes]:
        """Corre todos los trabajos a la vez y espera a que acaben, se cancelen o fallen; un fallo no para a los demás.

        Los ficheros de cancelación que quedaron de una corrida anterior se quitan al empezar: pertenecían a la que ya
        paró, y si se quedaran la retoma pararía sin jugar nada.
        """
        trabajos = list(trabajos)
        nombres = [t.nombre for t in trabajos]
        for t in trabajos:
            if not _NOMBRE_VALIDO.match(t.nombre) or t.nombre == CANCELAR_TODOS:
                raise ArnesError(f'nombre de entorno no válido para su fichero: «{t.nombre}»')
            if t.episodios < 0:
                raise ArnesError(f'{t.nombre}: episodios negativos ({t.episodios})')
        if len(set(nombres)) != len(nombres):
            raise ArnesError('dos entornos con el mismo nombre escribirían el mismo registro')
        self.carpeta.mkdir(parents=True, exist_ok=True)
        for ruta in [self.fichero_cancelar(), *(self.fichero_cancelar(n) for n in nombres)]:
            ruta.unlink(missing_ok=True)
        resultados = {t.nombre: ResultadoArnes(t.nombre, self.registro(t.nombre)) for t in trabajos}
        hilos = [threading.Thread(target=self._hilo, args=(t, resultados[t.nombre]), name=f'arnes-{t.nombre}',
                                  daemon=True) for t in trabajos]
        for h in hilos:
            h.start()
        for h in hilos:
            h.join()
        return resultados

    def _hilo(self, trabajo: Trabajo, res: ResultadoArnes) -> None:
        # En el borde del hilo se captura todo y se informa en su resultado: un entorno que revienta no tumba a los
        # demás (la misma independencia que tienen los alimentadores en el lote).
        try:
            self._jugar(trabajo, res)
        except Exception as exc:  # noqa: BLE001 - borde del hilo: se informa, no se calla
            res.error = f'{type(exc).__name__}: {exc}'

    def _jugar(self, trabajo: Trabajo, res: ResultadoArnes) -> None:
        hechos = leer_registro(res.registro)
        if hechos:
            # Retomar solo sigue la misma corrida: misma semilla base, mismas reglas (su huella es la versión con que se
            # juzga cada episodio, RF-113) y misma política; si no, el registro mezclaría dos corridas sin decirlo.
            ultima = hechos[-1]
            ahora = {'semilla_base': int(trabajo.semilla), 'reglas': reglas_conversor.huella(),
                     'politica': str(getattr(trabajo.politica, 'version', '') or '')}
            for clave, valor in ahora.items():
                if ultima.get(clave) != valor:
                    raise ArnesError(f'{trabajo.nombre}: el registro es de {clave} «{ultima.get(clave)}», no de '
                                     f'«{valor}»; retomar mezclaría dos corridas')
        res.hechos = len(hechos)
        if res.hechos >= trabajo.episodios:
            return
        entorno = trabajo.crear_entorno()
        _rechazar_digsilent(entorno, trabajo.nombre)
        # Después de crear el entorno: su evaluador (el PINN, en CUDA) también pide el turno.
        con_gpu = usa_gpu(trabajo.politica, entorno)
        with res.registro.open('a', encoding='utf-8', newline='\n') as f:
            for indice in range(res.hechos, trabajo.episodios):
                if self._cancelado(trabajo.nombre):
                    res.cancelado = True
                    return
                if con_gpu:
                    with self._gpu, self.turno_gpu(f'arnes-agentes-{trabajo.nombre}', True):
                        linea = jugar_episodio(entorno, trabajo.politica, indice=indice, semilla_base=trabajo.semilla,
                                               nombre=trabajo.nombre)
                else:
                    linea = jugar_episodio(entorno, trabajo.politica, indice=indice, semilla_base=trabajo.semilla,
                                           nombre=trabajo.nombre)
                # Cada episodio queda en disco al terminarlo: si la máquina se corta, lo jugado no se pierde.
                f.write(json.dumps(linea, ensure_ascii=False, sort_keys=True, default=_a_json) + '\n')
                f.flush()
                os.fsync(f.fileno())
                res.hechos += 1
                res.nuevos += 1
                res.episodios.append(linea)
                if self.al_registrar is not None:
                    self.al_registrar(trabajo.nombre, linea)


@dataclass(frozen=True)
class PoliticaDeNiveles:
    """Una política con un actor por nivel (MASAC: ``actuar(nivel, observación, máscara, deterministico=)``) en la forma
    que pide el arnés. El nivel sale del nombre del agente («alimentador:…», «set:…», «sistema:…», como los nombra
    ``masac_entorno``); sin azar, para que dos corridas del mismo registro jueguen lo mismo.

    ``version`` identifica la política en el registro (con ella el arnés se niega a retomar con otra); ``usa_gpu``, si
    sus redes están en la GPU (entonces cada episodio va con el turno de GPU del proyecto).
    """

    actor: Any
    version: str
    usa_gpu: bool = False

    def elegir(self, agente: str, obs: Any, mascara: Any, _rng: Any) -> int:
        return int(self.actor.actuar(str(agente).split(':', 1)[0], obs, mascara, deterministico=True))


@dataclass(frozen=True)
class ReglaComoPolitica:
    """Una regla fija ``regla(agente, observación, máscara)`` (la escalera del conversor) en la forma del arnés, para que
    quede en el registro con la misma vara que la política aprendida."""

    version: str
    regla: Callable[[str, Any, Any], int]

    def elegir(self, agente: str, obs: Any, mascara: Any, _rng: Any) -> int:
        return int(self.regla(agente, obs, mascara))


def entorno_recordado(crear_entorno: Callable[[], Any]) -> tuple[Callable[[], Any], list[Any]]:
    """El constructor que se da al arnés y la lista donde queda cada entorno que creó, con su último episodio jugado:
    la cartera y la recompensa por años se leen del entorno después de jugar. Vacía si el registro ya tenía todos los
    episodios y no se jugó ninguno."""
    creados: list[Any] = []

    def crear() -> Any:
        creados.append(crear_entorno())
        return creados[-1]
    return crear, creados

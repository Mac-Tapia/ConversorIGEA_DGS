"""Búfer local de episodios del gemelo digital (spec 024, T2).

Cada episodio es un objeto JSON inmutable en ``objetos/<ab>/<huella>.json``; esa es la
evidencia. SQLite es solo un índice para consultar y se rehace desde los objetos si se
borra o se corrompe (RF-6, RF-8, RF-9). No hay forma de borrar un episodio: lo que se
aprendió de un proyecto anterior tiene que seguir ahí para no olvidarlo (RF-10).
"""
from __future__ import annotations

from ...dominio.runtime_paths import staging_publicacion
from ...dominio.util import MemoPorFichero

import json
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path

from ...dominio.digital_twin.episode import (
    Episodio,
    EpisodioInvalido,
    contenido_canonico,
    episodio_a_dict,
    leer_episodio,
)

#: Versión del índice: si cambia su forma, el índice viejo se rehace solo.
VERSION_INDICE = 1

_SHA256 = re.compile(r'[0-9a-f]{64}')

#: 113:RF-172: si cada episodio trae la red de su proyecto. Un episodio no cambia nunca (su nombre es su huella), así que
#: se lee y se verifica una sola vez: el 2026-12-09 el panel de Colab releía 140 episodios en cada vista (8 s).
_CON_RED = MemoPorFichero('episodios_con_red')
#: 113:RF-178: lo que la lista del gemelo enseña de cada episodio, sin volver a cargar su red en memoria.
_RESUMEN = MemoPorFichero('episodios_resumen')
#: 113:RF-178: si cada episodio trae su red y si un escenario del aprendizaje activo la perturbó.
_RED_DE = MemoPorFichero('episodios_red')


def perturbado_por_escenario(e: Episodio) -> bool:
    """Si el episodio es de un escenario del aprendizaje activo: demanda escalada o tramos abiertos."""
    esc = (e.accion or {}).get('escenario') or {}
    return float(esc.get('factor_carga') or 1.0) != 1.0 or bool(esc.get('tramos_abiertos'))


class ColisionEpisodio(RuntimeError):
    """En la ruta de una huella hay un contenido distinto: no se pisa la evidencia."""


@dataclass(frozen=True)
class Consulta:
    """Filtros del índice; los vacíos no filtran (RF-8)."""

    proyecto: str | None = None
    alimentador: str | None = None
    caso: str | None = None
    clase: str | None = None
    accion: str | None = None
    fuente: str | None = None
    pf_version: str | None = None


def raiz_buffer() -> Path:
    """``CSG_TWIN_DATA`` o ``_digital_twin`` junto a los espacios de la web: siempre local."""
    env = os.environ.get('CSG_TWIN_DATA', '').strip()
    if env:
        return Path(env)
    # 002:RF-2: la raíz común está en runtime_paths; el gemelo no importa la web.
    from ...dominio.runtime_paths import raiz_componente
    return raiz_componente('_digital_twin', 'CSG_TWIN_DATA')


def ruta_gemelo(*partes: str) -> Path:
    """065:RF-28: una pieza del gemelo: ``modelos`` y ``modelos_temporales`` van a ``modelos/``; el búfer
    (``episodios.sqlite3`` y ``objetos/``) se queda en ``bases_de_datos/gemelo``. Con ``CSG_TWIN_DATA``, todo dentro."""
    from ...dominio.runtime_paths import ruta_vecina

    return ruta_vecina(raiz_buffer(), ('_digital_twin',), ('_digital_twin', *partes))


def _texto(episodio: Episodio) -> str:
    return contenido_canonico(episodio_a_dict(episodio)) + '\n'




#: 086:RF-117: un cerrojo por carpeta del búfer, para que las aperturas a la vez de un mismo proceso rehagan el índice
#: una sola vez (CI del 19-11: «WinError 32 … episodios.nuevo» en la e2e F03).
_CERROJOS: dict[str, threading.Lock] = {}
_CERROJOS_GUARDA = threading.Lock()


def _cerrojo_de(raiz: Path) -> threading.Lock:
    clave = os.path.normcase(str(raiz.resolve()))
    with _CERROJOS_GUARDA:
        return _CERROJOS.setdefault(clave, threading.Lock())


#: 086:RF-120: la identidad 043 deducida de los episodios que se grabaron sin ella, aparte de los objetos (no se
#: reescriben: su huella es su contenido, 024:RF-10) y fuera del índice SQLite (se rehace desde los objetos y la
#: perdería). Los 79 escenarios y 6 calibraciones reales del 2026-11-05 al 2026-11-09 se grabaron así, con la web aún
#: sin 050:RF-23, y la ablación de 045 T3 no tenía ningún episodio con huella 043.
ARCHIVO_IDENTIDAD_043 = 'identidad_043.jsonl'
ESQUEMA_IDENTIDAD_043 = 'convertersmartgrid-twin-identity-043-v1'
CAMPOS_IDENTIDAD_043 = ('period', 'criterio_fijas', 'profile_hash')


def _fila_identidad(fila: object, donde: str) -> dict:
    """Una fila del registro, validada: lo deducido siempre dice de dónde salió y quién lo declaró."""
    if not isinstance(fila, dict) or fila.get('schema') != ESQUEMA_IDENTIDAD_043:
        raise ValueError(f'{donde}: fila sin el esquema {ESQUEMA_IDENTIDAD_043}')
    campos, origen = fila.get('campos'), fila.get('origen')
    if not _SHA256.fullmatch(str(fila.get('episode_id') or '')):
        raise ValueError(f'{donde}: episode_id no es la huella de un episodio')
    if (not isinstance(campos, dict) or not campos or set(campos) - set(CAMPOS_IDENTIDAD_043)
            or any(v is None or not str(v).strip() for v in campos.values())):
        raise ValueError(f'{donde}: campos debe dar valores de {", ".join(CAMPOS_IDENTIDAD_043)}')
    if not isinstance(origen, dict) or set(origen) != set(campos) or not all(str(v).strip() for v in origen.values()):
        raise ValueError(f'{donde}: cada campo deducido lleva su origen')
    if not str(fila.get('declarado_por') or '').strip() or not str(fila.get('fecha') or '').strip():
        raise ValueError(f'{donde}: falta declarado_por o fecha')
    return fila


def leer_identidades_043(raiz: Path | str) -> dict[str, dict]:
    """``episode_id → fila`` del registro aparte; un búfer sin él (todos los anteriores) da ``{}``.

    Solo lee: la preparación del ciclo no puede escribir en el búfer que consume (050:RF-12).
    """
    ruta = Path(raiz) / ARCHIVO_IDENTIDAD_043
    if not ruta.is_file():
        return {}
    filas: dict[str, dict] = {}
    for n, linea in enumerate(ruta.read_text(encoding='utf-8').splitlines(), 1):
        if linea.strip():
            fila = _fila_identidad(json.loads(linea), f'{ruta.name}:{n}')
            filas[fila['episode_id']] = fila
    return filas


def registrar_identidades_043(raiz: Path | str, filas: list[dict]) -> int:
    """Añade al registro las filas de episodios que aún no tienen; devuelve cuántas añadió (086:RF-120).

    Se escribe entero en un temporal y se reemplaza de una vez: un corte a mitad no deja una línea partida. Nunca
    toca ``objetos/`` ni el índice, y no admite la fila de un episodio que no está en el búfer.
    """
    raiz = Path(raiz)
    ruta = raiz / ARCHIVO_IDENTIDAD_043
    with _cerrojo_de(raiz):
        previas = leer_identidades_043(raiz)
        nuevas: list[dict] = []
        for i, fila in enumerate(filas):
            fila = _fila_identidad(fila, f'fila {i}')
            eid = fila['episode_id']
            if not (raiz / 'objetos' / eid[:2] / f'{eid}.json').is_file():
                raise ValueError(f'fila {i}: el episodio {eid} no está en {raiz / "objetos"}')
            if eid not in previas and all(f['episode_id'] != eid for f in nuevas):
                nuevas.append(fila)
        if not nuevas:
            return 0
        texto = ruta.read_text(encoding='utf-8') if ruta.is_file() else ''
        if texto and not texto.endswith('\n'):
            texto += '\n'
        texto += ''.join(json.dumps(f, ensure_ascii=False, sort_keys=True) + '\n' for f in nuevas)
        with staging_publicacion(ruta) as tmp:
            with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
                f.write(texto)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, ruta)
    return len(nuevas)


class BuferEpisodios:
    def __init__(self, raiz: Path | str | None = None):
        self.raiz = Path(raiz) if raiz is not None else raiz_buffer()
        self.indice = self.raiz / 'episodios.sqlite3'
        (self.raiz / 'objetos').mkdir(parents=True, exist_ok=True)
        if not self._indice_valido():
            with _cerrojo_de(self.raiz):
                if not self._indice_valido():            # otro hilo pudo rehacerlo mientras se esperaba
                    self.reconstruir_indice()

    # ------------------------------------------------------------------ objetos

    def _ruta(self, episode_id: str) -> Path:
        return self.raiz / 'objetos' / episode_id[:2] / f'{episode_id}.json'

    def guardar(self, episodio: Episodio) -> Path:
        """Escribe el episodio si no estaba; si estaba igual, no toca nada (RF-6)."""
        ruta = self._ruta(episodio.episode_id)
        texto = _texto(episodio)
        if ruta.exists():
            if ruta.read_text(encoding='utf-8') != texto:
                raise ColisionEpisodio(f'{ruta}: otro contenido con la huella {episodio.episode_id}')
        else:
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with staging_publicacion(ruta) as tmp:
                with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(texto)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, ruta)
        with closing(self._conectar()) as con, con:
            self._indexar(con, episodio, ruta)
        return ruta

    def leer(self, episode_id: str) -> Episodio:
        # Solo una huella: el identificador llega de la web y no puede nombrar otra ruta.
        if not _SHA256.fullmatch(str(episode_id)):
            raise KeyError(f'«{episode_id}» no es la huella de un episodio')
        ruta = self._ruta(episode_id)
        if not ruta.is_file():
            raise KeyError(f'No hay episodio {episode_id} en {self.raiz}')
        return leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))

    def registrar_decision(self, decision: dict) -> dict:
        """Añade lo que decidió el operador sobre una propuesta (RF-48), con su fecha.

        Solo se añade, como los episodios: una decisión posterior no borra la anterior, y el
        entrenamiento las lee todas en orden.
        """
        from datetime import UTC, datetime

        fila = {**decision, 'fecha': datetime.now(UTC).isoformat(timespec='seconds')}
        with open(self.raiz / 'decisiones.jsonl', 'a', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(fila, ensure_ascii=False, sort_keys=True) + '\n')
            f.flush()
            os.fsync(f.fileno())
        return fila

    def decisiones(self) -> list[dict]:
        ruta = self.raiz / 'decisiones.jsonl'
        if not ruta.is_file():
            return []
        return [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines() if x.strip()]

    def cuarentena(self) -> list[Path]:
        """Manifiestos que no se pudieron leer al reconstruir, conservados tal cual."""
        return sorted((self.raiz / 'cuarentena').glob('*.json'))

    # ------------------------------------------------------------------ índice

    def _conectar(self) -> sqlite3.Connection:
        return sqlite3.connect(self.indice, timeout=30)

    def _indice_valido(self) -> bool:
        if not self.indice.is_file():
            return False
        try:
            with closing(self._conectar()) as con:
                version = con.execute('PRAGMA user_version').fetchone()[0]
                con.execute('SELECT count(*) FROM episodios').fetchone()
            return version == VERSION_INDICE
        except sqlite3.DatabaseError:
            return False

    @staticmethod
    def _crear(con: sqlite3.Connection) -> None:
        con.executescript(f"""
            CREATE TABLE episodios (
                episode_id TEXT PRIMARY KEY, clase TEXT, caso TEXT, proyecto TEXT,
                accion TEXT, fuente TEXT, pf_version TEXT, creado TEXT, ruta TEXT);
            CREATE TABLE alimentadores (episode_id TEXT, alimentador TEXT, orden INTEGER,
                PRIMARY KEY (episode_id, orden));
            CREATE INDEX ix_proyecto ON episodios (proyecto);
            CREATE INDEX ix_caso_clase ON episodios (caso, clase);
            CREATE INDEX ix_fuente ON episodios (fuente);
            CREATE INDEX ix_alimentador ON alimentadores (alimentador);
            PRAGMA user_version = {VERSION_INDICE};
        """)

    def _indexar(self, con: sqlite3.Connection, e: Episodio, ruta: Path) -> None:
        con.execute('INSERT OR IGNORE INTO episodios VALUES (?,?,?,?,?,?,?,?,?)', (
            e.episode_id, e.clase.value, e.caso.value, e.nativo['project'],
            e.accion.get('tipo'), e.fuente['source_fingerprint'], e.nativo.get('pf_version'),
            e.creado, ruta.relative_to(self.raiz).as_posix()))
        con.executemany('INSERT OR IGNORE INTO alimentadores VALUES (?,?,?)',
                        [(e.episode_id, f, i) for i, f in enumerate(e.nativo['feeders'])])

    def reconstruir_indice(self) -> int:
        """Rehace el índice desde los objetos; lo ilegible va a cuarentena (RF-9).

        Devuelve cuántos episodios quedaron indexados.
        """
        # 086:RF-117: un temporal propio por llamada; con uno común, otro proceso lo borraba o reemplazaba abierto.
        nuevo = self.indice.with_name(f'{self.indice.stem}.{os.getpid()}.{uuid.uuid4().hex[:8]}.nuevo')
        cuarentena = self.raiz / 'cuarentena'
        n = 0
        with closing(sqlite3.connect(nuevo)) as con, con:
            self._crear(con)
            for ruta in sorted((self.raiz / 'objetos').glob('*/*.json')):
                try:
                    e = leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))
                    if ruta.stem != e.episode_id:
                        raise EpisodioInvalido('episode_id', 'no coincide con el nombre del objeto')
                except (ValueError, OSError):
                    cuarentena.mkdir(exist_ok=True)
                    os.replace(ruta, cuarentena / ruta.name)
                    continue
                self._indexar(con, e, ruta)
                n += 1
        for intento in range(20):
            try:
                os.replace(nuevo, self.indice)
                return n
            except PermissionError:
                # 086:RF-117: en Windows el índice abierto por otro proceso no se reemplaza. Si ya es válido, otro
                # proceso lo rehízo con los mismos objetos: vale el suyo; si no, se reintenta un momento.
                if self._indice_valido():
                    nuevo.unlink(missing_ok=True)
                    return n
                time.sleep(0.05 * (intento + 1))
        nuevo.unlink(missing_ok=True)
        raise PermissionError(f'No se pudo reemplazar el índice {self.indice}: lo tiene abierto otro proceso.')

    def proyectos_con_red(self, caso: str = 'sin_proyecto') -> list[str]:
        """113:RF-26: los proyectos con una red capturada en ``caso``, en orden alfabético.

        La web los ofrece para preparar la política MADRL en Colab; de cada proyecto se leen sus episodios del más
        reciente hacia atrás hasta el primero que trae el grafo, así un proyecto calibrado cuesta una sola lectura.
        """
        with closing(self._conectar()) as con:
            filas = con.execute('SELECT proyecto, episode_id FROM episodios WHERE caso = ? '
                                'ORDER BY proyecto, creado DESC, episode_id DESC', (caso,)).fetchall()
        hallados: list[str] = []
        try:
            for proyecto, grupo in groupby(filas, key=lambda f: f[0]):
                for _, episode_id in grupo:
                    if _SHA256.fullmatch(str(episode_id)) and _CON_RED(self._ruta(episode_id), self._trae_red):
                        hallados.append(proyecto)
                        break
        finally:
            _CON_RED.guardar()
        return hallados

    def _trae_red(self, ruta: Path) -> bool:
        """113:RF-172: si el episodio de ``ruta`` trae el grafo de su red; ilegible, no (como antes, se salta)."""
        try:
            e = self.leer(ruta.stem)
        except (KeyError, OSError, ValueError):
            return False
        return bool(((e.topologia or {}).get('grafo') or {}).get('nodos'))

    def alguno(self, cumple, memo: MemoPorFichero | None = None) -> bool:
        """113:RF-149: si algún episodio cumple ``cumple``, leyendo del más reciente hacia atrás y parando en el primero.

        La fila de la PINN por fases pregunta si hay un episodio desequilibrado con la tensión de cada fase; ``consultar``
        leería el búfer entero (cientos de episodios el 08-12) en cada vista del panel. 113:RF-172: con ``memo``, lo que
        dio cada episodio (inmutable) se recuerda y no se vuelve a leer."""
        with closing(self._conectar()) as con:
            ids = [f[0] for f in con.execute('SELECT episode_id FROM episodios ORDER BY creado DESC, episode_id DESC')]

        def mira(episode_id: str) -> bool:
            try:
                return bool(cumple(self.leer(episode_id)))
            except (KeyError, OSError, ValueError):
                return False
        try:
            for episode_id in ids:
                if memo is None or not _SHA256.fullmatch(str(episode_id)):
                    if mira(episode_id):
                        return True
                elif memo(self._ruta(episode_id), lambda _r, e=episode_id: mira(e)):
                    return True
            return False
        finally:
            if memo is not None:
                memo.guardar()

    def consultar(self, consulta: Consulta) -> list[Episodio]:
        """Episodios que cumplen todos los filtros, por fecha y huella (RF-8)."""
        return list(self.iterar(consulta))

    def iterar(self, consulta: Consulta) -> Iterator[Episodio]:
        """082:RF-143: los mismos episodios que :meth:`consultar`, en el mismo orden, leídos de uno en uno.

        El 21-12 el paquete de la PINN por fases cayó con ``MemoryError``: ``consultar`` cargaba todos los episodios, con
        su red, para quedarse con una muestra de cada uno."""
        for i, _ in self._hallados(consulta):
            yield self.leer(i)

    def resumenes(self, consulta: Consulta, admite=lambda _proyecto: True) -> list[dict]:
        """113:RF-178: lo que la web lista de cada episodio de los proyectos que ``admite``, leído y verificado una vez.

        El 2026-12-19 la lista del gemelo cargaba en memoria los 1224 episodios con su red en cada visita: la web pasaba
        de 4,7 GB y las demás pestañas esperaban minutos. Aquí se lee uno cada vez y solo se guarda su resumen."""
        try:
            return [{'episode_id': i, **_RESUMEN(self._ruta(i), lambda _r, i=i: self._resumen(i))}
                    for i, proyecto in self._hallados(consulta) if _SHA256.fullmatch(str(i)) and admite(proyecto)]
        finally:
            _RESUMEN.guardar()

    def _resumen(self, episode_id: str) -> dict:
        e = self.leer(episode_id)
        return {'clase': e.clase.value, 'caso': e.caso.value, 'creado': e.creado, 'project': e.nativo['project'],
                'feeders': list(e.nativo['feeders']), 'accion': e.accion.get('tipo'),
                'bloqueos': list(e.aceptacion.get('bloqueos') or []),
                'violaciones': list(e.aceptacion.get('violaciones') or [])}

    def con_la_red(self, consulta: Consulta) -> list[Episodio]:
        """113:RF-178: solo el episodio del que ``evolutivo.red_del_gemelo`` toma la red: el más reciente que la trae, mejor
        sin perturbar; ninguno, si no hay. Antes se cargaban todos los del proyecto, con su red, para quedarse con uno."""
        ids = [i for i, _ in self._hallados(consulta) if _SHA256.fullmatch(str(i))]
        perturbado = None
        try:
            for i in reversed(ids):
                red = _RED_DE(self._ruta(i), lambda _r, i=i: self._red_que_trae(i))
                if red == 'limpia':
                    return [self.leer(i)]
                if red == 'perturbada' and perturbado is None:
                    perturbado = i
        finally:
            _RED_DE.guardar()
        return [self.leer(perturbado)] if perturbado else []

    def _red_que_trae(self, episode_id: str) -> str | None:
        e = self.leer(episode_id)
        if not ((e.topologia or {}).get('grafo') or {}).get('nodos'):
            return None
        return 'perturbada' if perturbado_por_escenario(e) else 'limpia'

    def _hallados(self, consulta: Consulta) -> list[tuple[str, str]]:
        """La huella y el proyecto de cada episodio que cumple los filtros, del índice, por fecha y huella."""
        donde, args = [], []
        for campo in ('proyecto', 'caso', 'clase', 'accion', 'fuente', 'pf_version'):
            valor = getattr(consulta, campo)
            if valor is not None:
                donde.append(f'e.{campo} = ?')
                args.append(valor)
        if consulta.alimentador is not None:
            donde.append('e.episode_id IN (SELECT episode_id FROM alimentadores WHERE alimentador = ?)')
            args.append(consulta.alimentador)
        sql = 'SELECT e.episode_id, e.proyecto FROM episodios e'
        if donde:
            sql += ' WHERE ' + ' AND '.join(donde)
        sql += ' ORDER BY e.creado, e.episode_id'
        with closing(self._conectar()) as con:
            return [(i, p) for i, p in con.execute(sql, args)]

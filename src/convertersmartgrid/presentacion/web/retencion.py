"""Retención de ejecuciones y temporales de la web, sin borrar fuentes ni modelos.

Solo se retiran árboles reconocidos y sin referencias. El reloj y el resultado se
persisten para no ejecutar otra limpieza diaria por cada reinicio del servidor.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import shutil
import stat
import threading
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from .source_runs import valid_run_id
from .workspace import expandir_rutas

RUN_EN_TEXTO = re.compile(r'\d{8}T\d{6}-[a-f0-9]{12}')
#: 062:RF-11: los planes que el guion de DIgSILENT consume una vez: el resultado queda en el espacio (las calibraciones,
#: la retoma) y en su informe. Los de la escalera no: la web vuelve a leerlos para hallar las obras de una variante.
PLAN_CONSUMIDO = re.compile(r'ajuste_cabecera_(?P<token>[0-9a-f]{12})(?:_\d+)?(?:_transformadores)?\.json')
SIETE_DIAS = 7 * 86400
PESOS = {'.pt', '.pth', '.onnx', '.gguf', '.safetensors', '.bin'}
_DOCUMENTOS = {'.pdf', '.docx', '.xlsx', '.xls', '.html'}


def es_valioso(path: Path) -> bool:
    """Un modelo o un informe: ni la limpieza lo retira ni la copia lo deja fuera (086:RF-10)."""
    name = path.name.lower()
    return path.suffix.lower() in (PESOS | _DOCUMENTOS) or any(
        token in name for token in ('informe', 'aceptacion', 'acceptance', 'native_report', 'modelo', 'checkpoint')
    )


class RetencionDiaria:
    """Política elegida por el operador: siete días, revisión cada24 horas."""

    def __init__(self, store, jobs, *, ahora: Callable[[], float] = time.time, registro_modelos: Path | None = None,
                 despues: Callable[[], object] | None = None):
        self.store, self.jobs, self.ahora = store, jobs, ahora
        #: 086:RF-189: lo que el mantenimiento diario hace tras su revisión (la copia de los datos que vence).
        self.despues = despues
        self.root = store.root.resolve()
        from ...dominio.runtime_paths import junto_a_espacios

        self.path = junto_a_espacios(self.root, '_mantenimiento', 'retencion.json')   # 065:RF-28
        # Con los datos por tipos, el resumen va en ``registros/mantenimiento``, fuera de la raíz de los espacios: se
        # custodia contra su propia raíz (la carpeta que contiene la suya). Contra la de los espacios, la revisión se
        # paraba sin retirar nada (auditoría del 2026-12-06 tras la mudanza).
        self.raiz_resumen = self.path.parent.parent.resolve()
        # 062:RF-12: el registro de modelos de estos espacios (065:RF-28: en su tipo, o junto a los espacios dados a mano).
        self.registro_modelos = Path(registro_modelos) if registro_modelos else junto_a_espacios(
            self.root, '_asistente', 'model_registry')
        self._lock = threading.Lock()
        self._ultimo_en_memoria: dict | None = None

    def estado(self) -> dict:
        ultimo = None
        error = None
        try:
            if self.path.parent.exists() and (not self.path.parent.is_dir() or not self._sin_redireccion(self.path.parent, self.raiz_resumen)):
                raise ValueError('No se puede custodiar el resumen de limpieza en esa carpeta')
            if self.path.exists():
                if not self._sin_redireccion(self.path, self.raiz_resumen):
                    raise ValueError('Resumen de limpieza con redirección')
                ultimo = json.loads(self.path.read_text(encoding='utf-8'))
                fecha = ultimo.get('terminada') if isinstance(ultimo, dict) else None
                if type(fecha) not in (int, float) or not math.isfinite(fecha):
                    raise ValueError('Resumen de retención no válido')
        except (OSError, ValueError) as exc:
            error = str(exc)
            ultimo = None
        if self._ultimo_en_memoria is not None:
            ultimo = self._ultimo_en_memoria
            if ultimo['errores']:
                error = '; '.join(ultimo['errores'])
        return {
            'retencion_dias': 7, 'intervalo_horas': 24,
            'ultima_revision': ultimo,
            'proxima_revision': ultimo['terminada'] + 86400 if ultimo else None,
            'error': error,
            'alcance': 'Ejecuciones y temporales obsoletos; originales, modelos e informes protegidos.',
        }

    async def vigilar(self, detener: asyncio.Event) -> None:
        """La espera se interrumpe al apagar la web; no crea un hilo huérfano."""
        while not detener.is_set():
            await asyncio.to_thread(self.revisar_si_vence)
            try:
                await asyncio.wait_for(detener.wait(), timeout=60)
            except TimeoutError:
                pass

    def revisar_si_vence(self) -> dict | None:
        with self._lock:
            estado = self.estado()
            if estado['proxima_revision'] and self.ahora() < estado['proxima_revision']:
                return None
            resultado = self.jobs.mantenimiento_si_libre(self._revisar)
            if resultado is None:
                return {'estado': 'aplazada', 'motivo': 'Hay trabajos en cola o en curso.'}
        if self.despues is not None:
            # 086:RF-189: fuera del cerrojo de admisión, porque lanza un trabajo; un fallo no tumba la revisión.
            try:
                resultado['copia_datos'] = self.despues()
            except Exception as exc:  # noqa: BLE001 - la copia se reintenta en la revisión siguiente
                logging.getLogger(__name__).error('El mantenimiento diario no pudo lanzar la copia: %s', exc)
        return resultado

    def _sin_redireccion(self, path: Path, raiz: Path | None = None) -> bool:
        """Comprueba todos los componentes antes de resolver o recorrer la ruta, dentro de ``raiz`` (los espacios)."""
        raiz = self.root if raiz is None else raiz
        try:
            relative = path.absolute().relative_to(raiz)
            current = raiz
            if raiz.is_symlink():
                return False
            for part in relative.parts:
                current = current / part
                s = current.lstat()
                if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 1024:
                    return False
            return path.resolve().is_relative_to(raiz) and path.resolve() != raiz
        except (ValueError, OSError):
            return False

    def _referencias(self) -> tuple[list, set[str], set[str]]:
        espacios, runs, rutas = [], set(), set()

        def recoger(value):
            if isinstance(value, dict):
                for item in value.values():
                    recoger(item)
            elif isinstance(value, (list, tuple)):
                for item in value:
                    recoger(item)
            elif isinstance(value, str):
                runs.update(RUN_EN_TEXTO.findall(value))
                if Path(value).is_absolute():
                    rutas.add(os.path.normcase(os.path.abspath(value)))

        for folder in self.root.iterdir() if self.root.exists() else ():
            if not re.fullmatch('[a-f0-9]{16}', folder.name):
                continue
            if not self._sin_redireccion(folder):
                raise ValueError(f'Espacio con redirección o inaccesible: {folder.name}')
            for name in ('workspace.json', 'conversiones.json'):
                p = folder / name
                if p.exists():
                    if not self._sin_redireccion(p):
                        raise ValueError(f'Metadatos con redirección: {p}')
                    data = json.loads(p.read_text(encoding='utf-8'))
                    if not isinstance(data, dict):
                        raise ValueError(f'Metadatos no válidos: {p}')
                    # 086:RF-6: guardadas son relativas; sin esto, un temporal en uso parecería libre.
                    recoger(expandir_rutas(data, folder))
            ws = self.store.get(folder.name)
            if ws is None:
                raise ValueError(f'No se pudo leer el espacio: {folder.name}')
            with ws.lock:
                for name in ('active_run_id', 'loaded_run_id', 'reconstruction_run_id',
                             'plans', 'cargas_planes', 'conversions', 'demanda', 'informes', 'inputs'):
                    recoger(getattr(ws, name, None))
            espacios.append(ws)
        return espacios, runs, rutas

    def _arbol(self, path: Path) -> list[Path]:
        pending, items = [path], []
        while pending:
            current = pending.pop()
            if not self._sin_redireccion(current):
                raise ValueError(f'Ruta con redirección o inaccesible: {current}')
            items.append(current)
            if current.is_dir():
                pending.extend(current.iterdir())
        return items

    @staticmethod
    def _inodo(path: Path) -> tuple[int, int]:
        st = path.stat()
        return st.st_dev, st.st_ino

    def _inodos_de(self, runs: Path, referidos: set[str]) -> set[tuple[int, int]]:
        """Ficheros de las ejecuciones vigentes; solo se calcula cuando un enlace queda retenido."""
        inodos: set[tuple[int, int]] = set()
        for name in referidos:
            folder = runs / name / 'originales'
            if valid_run_id(name) and folder.is_dir() and self._sin_redireccion(folder):
                for p in folder.rglob('*'):
                    try:
                        if p.is_file():
                            inodos.add(self._inodo(p))
                    except OSError:
                        continue  # justificado: el índice solo nombra el motivo; nada se borra con él.
        return inodos

    def _retirar_ejecucion(self, run: Path, items: list[Path]) -> tuple[int, int, list[Path]]:
        """062:RF-9, RF-10: retira la ejecución y cuenta aparte los bytes lógicos y los liberados.

        Desde 034:RF-42 una recarga custodia sus originales con un enlace duro a los de una
        ejecución anterior. En NTFS, quitar un enlace cuyo nombre retiene otro lector (un lector
        de esa ejecución, el antivirus) falla con «está siendo utilizado»: antes, ``rmtree`` lo
        convertía en un error y dejaba la ejecución a medio borrar. Ahora un enlace compartido
        retenido se queda, junto con el manifiesto que hace reconocible la ejecución, y la
        revisión siguiente lo termina. Un fichero sin otro enlace que no se pueda quitar sigue
        siendo un error, como hasta ahora.
        """
        files = [p for p in items if p.is_file()]
        dirs = [p for p in items if p.is_dir()]
        stats = {p: p.stat() for p in files}
        fechas = {d: d.stat() for d in dirs}
        en_run = Counter((s.st_dev, s.st_ino) for s in stats.values())
        manifest = run / 'source_manifest.json'
        logicos = liberados = 0
        retenidos: list[Path] = []
        liberado: set[tuple[int, int]] = set()
        # El manifiesto, al final: si algo queda, la ejecución sigue siendo reconocible.
        for p in sorted(files, key=lambda q: q == manifest):
            st = stats[p]
            clave = (st.st_dev, st.st_ino)
            compartido = st.st_nlink > en_run[clave]
            if p == manifest and retenidos:
                continue
            try:
                p.unlink()
            except OSError:
                if not compartido:
                    raise
                retenidos.append(p)
                continue
            logicos += st.st_size
            if not compartido and clave not in liberado:
                liberado.add(clave)
                liberados += st.st_size
        if not retenidos:
            shutil.rmtree(run)
            return logicos, liberados, retenidos
        for d in sorted(dirs, key=lambda q: len(q.parts), reverse=True):
            try:
                d.rmdir()
            except OSError:
                # Quitar entradas cambia la fecha de la carpeta; sin restituirla, la revisión siguiente
                # vería «actividad en los últimos siete días» y el resto esperaría otra semana.
                os.utime(d, ns=(fechas[d].st_atime_ns, fechas[d].st_mtime_ns))
        return logicos, liberados, retenidos

    @staticmethod
    def _anotar_retirado(report: dict, ruta: Path, tamano: int, enlaces: int) -> None:
        report['eliminados'].append(str(ruta))
        report['bytes_logicos_retirados'] += tamano
        report['bytes_liberados_en_disco'] += tamano if enlaces <= 1 else 0                  # 062:RF-10

    def _retirar_planes_consumidos(self, ws, rutas: set[str], ahora: float, report: dict) -> None:
        """062:RF-11: cada calibración deja un plan por alimentador (~1,7 MB) que el guion lee una vez; en este equipo
        se juntaron 1 465 (3,1 GB) el 2026-12-06. Se conservan la última calibración del espacio, lo referido y lo
        de los últimos siete días."""
        # Un espacio sin carpeta de planes (el de las trazas del asistente en sus pruebas) no tiene nada que revisar
        # aquí, y no debe cortar el resto de la revisión del espacio (043:RF-24).
        carpeta = getattr(ws, 'plans_dir', None)
        if carpeta is None or not Path(carpeta).is_dir():
            return
        carpeta = Path(carpeta)
        if not self._sin_redireccion(carpeta):
            raise ValueError(f'Planes con redirección: {carpeta}')
        por_token: dict[str, list[tuple[Path, os.stat_result]]] = {}
        for p in carpeta.iterdir():
            m = PLAN_CONSUMIDO.fullmatch(p.name)
            if m and p.is_file() and not p.is_symlink():
                por_token.setdefault(m['token'], []).append((p, p.stat()))
        if not por_token:
            return
        ultima = max(por_token, key=lambda t: max(st.st_mtime for _, st in por_token[t]))
        for token, ficheros in por_token.items():
            if token == ultima:
                continue
            for p, st in ficheros:
                if os.path.normcase(os.path.abspath(p)) in rutas or st.st_mtime >= ahora - SIETE_DIAS:
                    continue
                p.unlink()
                self._anotar_retirado(report, p, st.st_size, st.st_nlink)

    def _retirar_pesos_rechazados(self, ahora: float, report: dict) -> None:
        """062:RF-12: los pesos de los candidatos rechazados de hace más de siete días que nadie usa (51 del intérprete
        de órdenes, 1,7 GB, el 2026-12-06); para diagnosticarlos bastan sus métricas y su decisión, que se quedan."""
        from datetime import datetime, timezone

        from ...aplicacion.model_registry import EstadoModelo, RegistroModelo

        raiz = self.registro_modelos
        if not raiz.is_dir():
            return
        registro = RegistroModelo(raiz)
        fecha = datetime.fromtimestamp(ahora, timezone.utc).isoformat(timespec='seconds')
        for familia in sorted(raiz.iterdir()):
            candidatos = familia / 'candidates'
            if not candidatos.is_dir() or not re.fullmatch(r'[a-z][a-z0-9_]*', familia.name):
                continue
            protegidos = registro.protegidos(familia.name)
            for c in sorted(candidatos.iterdir()):
                decision = c / 'decision.json'
                if c.name in protegidos or not decision.is_file() or decision.stat().st_mtime >= ahora - SIETE_DIAS:
                    continue
                try:
                    if json.loads(decision.read_text(encoding='utf-8')).get('status') != EstadoModelo.RECHAZADO.value:
                        continue
                    # 062:RF-12. El motivo lo lee el operador en el registro del modelo: sin citas internas (spec 056).
                    for ruta, tamano, enlaces in registro.retirar_pesos(
                            familia.name, c.name, fecha=fecha,
                            motivo='candidato rechazado de más de siete días que nadie usa'):
                        self._anotar_retirado(report, ruta, tamano, enlaces)
                except (OSError, ValueError) as exc:
                    report['errores'].append(f'Candidato {familia.name}/{c.name[:12]}: {exc}')

    def _revisar(self) -> dict:
        ahora = self.ahora()
        report = {'estado': 'completada', 'iniciada': ahora, 'terminada': ahora,
                  'eliminados': [], 'conservados': [], 'errores': [], 'bytes_logicos_retirados': 0,
                  'bytes_liberados_en_disco': 0}
        try:
            if self.path.parent.exists() and (not self.path.parent.is_dir() or not self._sin_redireccion(self.path.parent, self.raiz_resumen)):
                raise ValueError('No se puede custodiar el resumen de limpieza en esa carpeta')
            espacios, referidos, rutas = self._referencias()
            for ws in espacios:
                with ws.lock:
                    runs = ws.root / 'runs'
                    if runs.exists():
                        if not self._sin_redireccion(runs):
                            raise ValueError(f'Carpeta de ejecuciones con redirección: {runs}')
                        for run in sorted(runs.iterdir()):
                            if not valid_run_id(run.name):
                                continue
                            try:
                                if run.name in referidos:
                                    report['conservados'].append({'ruta': str(run), 'motivo': 'referencia vigente'})
                                    continue
                                items = self._arbol(run)
                                manifest = json.loads((run / 'source_manifest.json').read_text(encoding='utf-8'))
                                if manifest.get('run_id') != run.name or manifest.get('mode') not in ('txt', 'mdb', 'vnr'):
                                    raise ValueError(f'Ejecución no reconocida: {run}')
                                if any(es_valioso(p) for p in items if p.is_file()):
                                    report['conservados'].append({'ruta': str(run), 'motivo': 'modelo o informe'})
                                    continue
                                if any(p.stat().st_mtime >= ahora - 7 * 86400 for p in items):
                                    report['conservados'].append({'ruta': str(run), 'motivo': 'actividad en los últimos siete días'})
                                    continue
                                # El árbol completo y su ruta absoluta se validaron antes del borrado.
                                logicos, liberados, retenidos = self._retirar_ejecucion(run, items)
                                report['bytes_logicos_retirados'] += logicos
                                report['bytes_liberados_en_disco'] += liberados
                                if retenidos:
                                    activa = self._inodos_de(runs, referidos)
                                    motivo = ('compartido con la ejecución activa'
                                              if any(self._inodo(p) in activa for p in retenidos)
                                              else 'compartido con otra ejecución')
                                    report['conservados'].append({
                                        'ruta': str(run), 'motivo': motivo,
                                        'ficheros': [str(p.relative_to(run)) for p in retenidos]})
                                else:
                                    report['eliminados'].append(str(run))
                            except (OSError, ValueError, TypeError, AttributeError) as exc:
                                report['errores'].append(str(exc))
                    try:
                        self._retirar_planes_consumidos(ws, rutas, ahora, report)                  # 062:RF-11
                    except (OSError, ValueError) as exc:
                        report['errores'].append(f'Planes de {ws.root.name}: {exc}')
                    # 043:RF-24: las trazas del asistente, con la misma regla de siete días que los temporales.
                    for folder in (ws.root / 'tmp', ws.inputs_dir / '_auto', ws.root / 'asistente_trazas'):
                        if not folder.exists():
                            continue
                        if not self._sin_redireccion(folder):
                            raise ValueError(f'Temporales con redirección: {folder}')
                        for p in folder.iterdir():
                            if not self._sin_redireccion(p):
                                report['errores'].append(f'Temporal con redirección: {p}')
                                continue
                            if not p.is_file() or os.path.normcase(os.path.abspath(p)) in rutas or es_valioso(p):
                                continue
                            if p.stat().st_mtime < ahora - 7 * 86400:
                                st = p.stat()
                                p.unlink()
                                report['eliminados'].append(str(p))
                                report['bytes_logicos_retirados'] += st.st_size
                                # 062:RF-10: con otro enlace, el disco no se libera.
                                report['bytes_liberados_en_disco'] += st.st_size if st.st_nlink <= 1 else 0
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            report['errores'].append(str(exc))
        try:
            self._retirar_pesos_rechazados(ahora, report)                                         # 062:RF-12
        except (OSError, ValueError, TypeError) as exc:
            report['errores'].append(f'Registro de modelos: {exc}')
        from ...dominio.runtime_paths import llevar_resultados_a_drive, revisar_temporales_runtime

        # 113:RF-176: lo traído de Colab que aún esté en el disco pasa a Drive, con su huella comprobada.
        try:
            report['resultados_a_drive'] = drive = llevar_resultados_a_drive()
            report['errores'].extend(f'Resultados a Drive: {e}' for e in drive['errores'])
        except OSError as exc:
            report['errores'].append(f'Resultados a Drive: {exc}')
        report['terminada'] = self.ahora()

        report['temporales_externos'] = revisar_temporales_runtime(ahora=self.ahora())
        for result in report['temporales_externos']:
            report['errores'].extend(str(item) for item in result['errores'])
        report['estado'] = 'incompleta' if report['errores'] else 'completada'
        for campo in ('eliminados', 'conservados', 'errores'):
            report[f'total_{campo}'] = len(report[campo])
            report[campo] = report[campo][-200:]
        try:
            # Un único resumen sustituido atómicamente: la limpieza no genera otro histórico ilimitado.
            self.path.parent.mkdir(parents=True, exist_ok=True)
            if not self._sin_redireccion(self.path.parent, self.raiz_resumen):
                raise ValueError('Carpeta de resumen con redirección')
            from ...dominio.util import write_json_atomic

            write_json_atomic(self.path, report)
        except (OSError, ValueError) as exc:
            report['errores'].append(str(exc))
            report['estado'] = 'incompleta'
            report['total_errores'] = len(report['errores'])
            logging.getLogger(__name__).error('No se pudo guardar la revisión de retención: %s', exc)
        self._ultimo_en_memoria = report
        return report

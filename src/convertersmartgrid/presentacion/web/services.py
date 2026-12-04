"""Las acciones de la interfaz, sin interfaz.

Cada función de aquí es lo que hacía un botón de la GUI de escritorio (retirada en la
spec 001), pero sin Tk y sin diálogos: recibe el espacio de trabajo y un
:class:`JobContext`, escribe en el Registro y devuelve un resultado serializable. Las
rutas de la API solo validan, encolan y responden.

Un defecto de aquella GUI se corrigió aquí en lugar de copiarse:

* «Aplicar catálogo corregido» corregía un modelo en memoria que se tiraba a
  continuación: ninguna conversión posterior lo usaba. Aquí el catálogo aplicado queda
  en el espacio y **toda conversión siguiente** lo pasa a ``convert_selection`` como
  ``catalog_corrections``, que es por donde el motor lo espera.
"""

from __future__ import annotations

import functools
import hashlib
import json
import math
import re
import shutil
import tempfile
import sys
import threading
import time
import uuid
from copy import copy, deepcopy
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path
from collections.abc import Mapping, Sequence
from typing import Any, Callable

from ...aplicacion.asistente.equipo import recibo_directo
from ...dominio.naming import feeder_short_name
from ...dominio.runtime_paths import raiz_local
from ...adaptadores.powerfactory_env import (
    pf_api_version, pf_python_dir, pf_subprocess_env, project_root, python_for_pf, tools_dir,
)
from ...adaptadores.powerfactory_binding import alimentadores_vinculados
from ...dominio.sesion_web import depurar_secretos
from ...dominio.util import nombre_seguro, publicar_duradero, write_json_atomic, cuenta as _cuenta, plural
from .jobs import LIMITE_ARRANQUE_PF_S, JobContext
from .requisitos import UserError, require_active_source_run, require_loaded
from .workspace import Workspace, leer_metadatos_espacio


# ---------------------------------------------------------------------------
# Capacidades del entorno
# ---------------------------------------------------------------------------


def _importable(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


def parallel_info() -> dict:
    """Lo que la interfaz necesita para explicar el selector de procesos."""
    import os

    from ...aplicacion.batch import AUTO_WORKERS_MAX

    cpus = os.cpu_count() or 1
    return {'cpus': cpus, 'auto': min(AUTO_WORKERS_MAX, cpus)}

def capabilities() -> dict[str, bool]:
    return {
        'geography': _importable('pyproj'),
        'xlsx': _importable('pandas') and _importable('openpyxl'),
        'access': _importable('pyodbc'),
        'pandapower': _importable('pandapower'),
    }


_PF_CACHE: dict[str, Any] | None = None


def powerfactory_status(refresh: bool = False) -> dict[str, Any]:
    """Qué PowerFactory hay y con qué intérprete se le hablaría.

    Se cachea: buscar el intérprete puede lanzar ``py -3.12``, que tarda.
    """
    global _PF_CACHE
    if _PF_CACHE is not None and not refresh:
        return _PF_CACHE
    pf_dir = pf_python_dir()
    interpreter, why = python_for_pf(pf_dir)
    _PF_CACHE = {
        'api_dir': str(pf_dir) if pf_dir else None,
        'api_version': pf_api_version(pf_dir),
        # 103:RF-3: la píldora decía «PowerFactory 3.12», la versión de Python de la API; ahora, la instalación.
        'instalacion': pf_dir.parent.parent.name if pf_dir and pf_dir.parent.name == 'Python' else None,
        'interpreter': str(interpreter) if interpreter else None,
        'interpreter_reason': why,
        'running_python': f'{sys.version_info.major}.{sys.version_info.minor}',
        'available': pf_dir is not None and interpreter is not None,
    }
    return _PF_CACHE


def powerfactory_instalaciones() -> dict[str, Any]:
    """103:RF-3: cada PowerFactory encontrada con la API que usaría, la elegida y la que está en uso."""
    import os

    from ...adaptadores.powerfactory_env import eleccion_guardada, elegir_api, instalaciones
    filas = []
    for inst in instalaciones():
        elegida = elegir_api(inst)
        filas.append({'nombre': inst.nombre, 'carpeta': str(inst.carpeta), 'version': list(inst.version),
                      'apis': [a.name for a in inst.apis], 'api': str(elegida[0]) if elegida else None,
                      'interprete': str(elegida[1]) if elegida else None,
                      'motivo': elegida[2] if elegida else
                      f"falta un intérprete de Python {', '.join(a.name for a in inst.apis)}"})
    eleccion = eleccion_guardada()
    en_uso = pf_python_dir()
    return {'instalaciones': filas, 'eleccion': str(eleccion) if eleccion else None,
            'en_uso': str(en_uso) if en_uso else None, 'fijada_por_variable': bool(os.environ.get('PF_PYTHON', '').strip())}


def powerfactory_elegir(carpeta_api: str | None) -> dict[str, Any]:
    """103:RF-3: el operador elige una de las encontradas (con intérprete), o vuelve a la más nueva que funcione."""
    from ...adaptadores.powerfactory_env import guardar_eleccion
    global _PF_CACHE
    if carpeta_api is None:
        guardar_eleccion(None)
    else:
        validas = {f['api'] for f in powerfactory_instalaciones()['instalaciones'] if f['api']}
        posibles = {str(Path(f['carpeta']) / 'Python' / v) for f in powerfactory_instalaciones()['instalaciones']
                    for v in f['apis']}
        if carpeta_api not in posibles:
            raise UserError(f'{carpeta_api} no es la API de ninguna PowerFactory encontrada en esta máquina.')
        if carpeta_api not in validas and python_for_pf(Path(carpeta_api))[0] is None:
            raise UserError(f'Para {carpeta_api} no hay un intérprete de Python {Path(carpeta_api).name}.')
        guardar_eleccion(Path(carpeta_api))
    _PF_CACHE = None
    return powerfactory_instalaciones()


def sin_conexion_digsilent() -> UserError:
    """091:RF-1 a RF-3: el error de una acción sin DIgSILENT, con su causa y lo que hay que hacer.

    Las seis acciones pedían abrirlo, y con DIgSILENT abierto a mano había que cerrarlo (TM192, 2026-11-05).
    """
    from ...adaptadores.pf_arnes import causa_sin_conexion

    return UserError(causa_sin_conexion())


def digsilent_disponible() -> bool:
    """086:RF-131, 107:RF-23, 111:RF-29: DIgSILENT se puede usar desde la web: hay una instalación con su API y el
    Python que esa versión pide. Es lo que dice la píldora de la web (``available``); no comprueba la licencia, que
    solo se sabe al conectar."""
    return bool(powerfactory_status().get('available'))


def _require_pf() -> tuple[Path | None, Path]:
    status = powerfactory_status()
    pf_dir = Path(status['api_dir']) if status['api_dir'] else None
    if status['interpreter'] is None:
        # 086:RF-131 (amplía 103:RF-4): la versión de Python la pide la PowerFactory detectada, sin ninguna fija, y el
        # operador no instala nada: el programa trae el Python de cada versión (103:RF-6).
        from ...adaptadores.powerfactory_env import falta_python_de_pf

        raise UserError(falta_python_de_pf(status.get('instalacion'), status.get('api_version')))
    return pf_dir, Path(status['interpreter'])


def comprobar_dgs_vinculados(ws: Workspace | EjecucionDelVinculo, aceptados: dict[str, str], feeders: list[str]) -> None:
    """El DGS que se usaría debe ser el que se aceptó en DIgSILENT (spec 018, RF-6).

    La huella de la fuente no basta: dos espacios con la misma fuente pueden tener opciones
    de conversión distintas y, con ellas, DGS distintos. Un alimentador sin huella
    registrada (vínculo de antes de la spec 018, o aceptado antes de registrarla) no se
    bloquea aquí; la comprobación de sidecar de cada acción sigue vigente.
    """
    from ...adaptadores.feeder_metadata import read_feeder_metadata

    jobs, _missing = dgs_jobs(ws, feeders)
    for feeder, dgs, _geo in jobs:
        esperado = str((aceptados or {}).get(feeder) or '')
        if not esperado:
            continue
        meta = dgs.with_name(f'{dgs.stem}_feeder_metadata.json')
        if not meta.is_file():
            continue
        try:
            actual = str(read_feeder_metadata(meta, expected_dgs=dgs).get('dgs_sha256') or '')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise UserError(
                f'PROJECT_BINDING_DGS_MISMATCH: no se puede leer el sidecar de {feeder}: {exc}'
            ) from exc
        if actual != esperado:
            raise UserError(
                f'PROJECT_BINDING_DGS_MISMATCH: el DGS de {feeder} ya no es el que se aceptó '
                f'en DIgSILENT ({esperado[:12]}… → {actual[:12]}…). Convierta con las mismas '
                'opciones de la aceptación, o reimporte y acepte el proyecto.'
            )


def alimentadores_pedidos(ws: Workspace, nombres: list[str]) -> list[str]:
    """Los alimentadores de lo pedido: el nombre de una red unida o por sistema del espacio
    vale por sus alimentadores (018:RF-14). Nasca, 2026-10-24: el «Caso base» pedido con
    ``SISTEMA_NASCA`` no era subconjunto de los alimentadores del vínculo."""
    salida: list[str] = []
    for nombre in nombres:
        nombre = str(nombre).strip()
        grupo = (ws.groups or {}).get(nombre) if nombre else None
        miembros = list((grupo or {}).get('feeders') or []) if isinstance(grupo, dict) else []
        salida += miembros or ([nombre] if nombre else [])
    return list(dict.fromkeys(salida))


def usar_ejecucion_del_vinculo(ws: Workspace, project: str, binding: Any, pedidos: list[str]) -> str | None:
    """Activa la ejecución del vínculo si la activa es de la misma fuente y no tiene el DGS
    aceptado (018:RF-15); devuelve el aviso, o None si no hizo falta.

    Nasca, 2026-10-24: tras importar ``SISTEMA_NASCA`` se volvió a cargar la misma fuente y la
    verificación del «Caso base» pedía ``CH191.dgs`` y los demás de la ejecución nueva.
    """
    activa = ws.active_run()
    if activa is None or not getattr(binding, 'source_run_id', None):
        return None
    if activa.run_id == binding.source_run_id:
        return None
    if (activa.mode, activa.fingerprint) != (binding.source_mode, binding.source_fingerprint):
        return None
    if not dgs_jobs(ws, pedidos)[1]:
        return None
    adoptar_fuente_del_vinculo(ws, project)
    return (f'Se usa la ejecución {binding.source_run_id}, con la que se aceptó {project}: la activa '
            f'({activa.run_id}) es de la misma fuente pero no tiene su DGS.')


class EjecucionDelVinculo:
    """Vista de solo lectura de la ejecución fuente del vínculo de un proyecto, de otra fuente (018:RF-20).

    Caso real (2026-11-27): un proyecto convertido en otro espacio se recalibraba desde el del operador, que tenía
    activa otra conversión de los TXT y otros proyectos convertidos con ella. Hacer activa la del vínculo (RF-10)
    los habría dejado fallando a todos. Esta vista da a ``dgs_jobs``, ``comprobar_dgs_vinculados`` y
    ``check_powerfactory_source_run`` los DGS, la geografía y el manifiesto de esa ejecución sin tocar el espacio:
    no tiene ``save`` ni ``lock``, y nada escribe en ella.
    """

    # Sin red en memoria ni reconstrucción propia: lo de esa ejecución se compara solo con su disco (018:RF-12).
    loaded_run_id = None
    reconstruction_run_id = None
    reconstruction_report_hash = None

    def __init__(self, snapshot: Any, grupos: dict[str, dict[str, Any]]):
        self._snapshot = snapshot
        self.groups = grupos
        # Las conversiones del espacio son de su fuente activa: sus fechas no dicen nada de los DGS unidos de esta.
        self.conversions: dict[str, Any] = {}

    @property
    def out_dir(self) -> Path:
        return self._snapshot.root / 'salida'

    def active_run(self):
        return self._snapshot


def _grupos_de_la_ejecucion(ws: Workspace, espacio: Path, run_id: str, salida: Path) -> dict[str, dict[str, Any]]:
    """Las redes unidas convertidas en esa ejecución, del espacio que la tiene y del propio, para ``dgs_jobs``."""
    try:
        ajenos = (leer_metadatos_espacio(espacio).get('groups') or {}) if espacio != ws.root else {}
    except (OSError, ValueError):
        ajenos = {}
    return {nombre: grupo for nombre, grupo in {**ajenos, **(ws.groups or {})}.items()
            if isinstance(grupo, dict) and run_id in str(grupo.get('dgs') or '')
            and (salida / f'{nombre}.dgs').is_file()}


def ejecucion_del_vinculo_de_otra_fuente(ws: Workspace, project: str, pedidos: list[str]):
    """El vínculo y la vista de su ejecución para verificar el «Caso base» con otra fuente activa (018:RF-20).

    La ejecución se busca como en RF-9 (en este espacio o en otro, por su identificador) y vale solo si su manifiesto
    es íntegro y tiene el modo y la huella del vínculo. Devuelve el vínculo, ya exigido con la identidad de esa
    ejecución, la vista y lo que se dice en el registro. Si no está, el error dice qué hacer (RF-21).
    """
    from types import SimpleNamespace

    from ...adaptadores.powerfactory_binding import ProjectBindingError, require_project_binding, vinculo_guardado
    from .source_runs import load_source_run

    try:
        raw = vinculo_guardado(ws, project) or {}
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    run_id = str(raw.get('source_run_id') or '')
    carpeta = _ejecucion_del_vinculo(ws, raw) if raw else None
    snapshot = None
    if carpeta is not None:
        try:
            # El identificador solo nombra la carpeta; el manifiesto íntegro (su huella, recalculada con sus
            # entradas) demuestra que es la fuente con que se convirtió el proyecto.
            snapshot = load_source_run(SimpleNamespace(root=carpeta.parent.parent), run_id)
        except (OSError, ValueError, KeyError, TypeError):
            snapshot = None
    if snapshot is None or (snapshot.mode, snapshot.fingerprint) != (raw.get('source_mode'),
                                                                    raw.get('source_fingerprint')):
        raise UserError(
            f'PROJECT_BINDING_SOURCE_UNAVAILABLE: {project} se convirtió con la ejecución {run_id or "—"}, de otra '
            f'fuente que la activa de este espacio ({ws.active_run_id or "—"}), y esa ejecución ya no está en disco '
            'o su manifiesto no es íntegro, así que no hay DGS con qué comparar su «Caso base». Vuelva a convertir '
            'sus alimentadores con la fuente activa e impórtelos para verificar el proyecto nuevo, o cargue en otro '
            'espacio la fuente con que se convirtió.')
    try:
        binding = require_project_binding(ws, project, pedidos,
                                          identidad=(snapshot.run_id, snapshot.mode, snapshot.fingerprint))
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    espacio = carpeta.parent.parent
    vista = EjecucionDelVinculo(snapshot, _grupos_de_la_ejecucion(ws, espacio, run_id, snapshot.root / 'salida'))
    aviso = (f'Se verifica con la ejecución {run_id}, con la que se convirtió {project} (espacio {espacio.name}), '
             f'solo leyéndola: la activa de este espacio ({ws.active_run_id}) es de otra fuente y no cambia.')
    return binding, vista, aviso


def native_action_context(
    ws: Workspace, project: str, feeders: list[str], action: str,
) -> dict[str, Any]:
    """Vincula toda acción nativa con la fuente y relectura PowerFactory aceptadas."""
    from ...dominio.native_action import build_native_action_context
    from ...adaptadores.powerfactory_binding import (
        ProjectBindingError, alimentadores_vinculados, project_binding_warnings,
        require_project_binding,
    )

    project = str(project or '').strip()
    # 018:RF-13: un proyecto que ya no está en DIgSILENT se dice aquí, antes de encolar y abrirlo.
    desaparecido = proyecto_desaparecido(ws, project)
    if desaparecido:
        raise UserError(desaparecido)
    normalized = sorted(set(alimentadores_pedidos(ws, list(feeders))))           # 018:RF-14
    if not normalized:
        normalized = sorted(set(alimentadores_vinculados(ws, project)))
    try:
        binding = require_project_binding(ws, project, normalized)
        comprobar_dgs_vinculados(ws, binding.dgs_sha256, normalized)
        warnings = project_binding_warnings(ws, project, normalized)
    except (ProjectBindingError, UserError) as exc:
        # 018:RF-19, regla del usuario (2026-11-13): «se recalibra cualquier proyecto que esté en DIgSILENT, haya sido
        # convertido o no por el conversor; no hay reglas ni restricciones para eso». Sin vínculo, o con uno que no se
        # puede usar, la acción sigue con el vínculo guardado si lo hay o con uno armado con el propio proyecto, y la
        # causa queda como aviso. La web bloqueaba 20261109-152654_CSG_TXT_CA191_CHN192, aceptado el día 9.
        binding = vinculo_del_proyecto(ws, project, normalized)
        warnings = [{'code': getattr(exc, 'code', 'PROJECT_BINDING_AVISO'), 'elements': [],
                     'message': aviso_sin_vinculo(binding, exc)}]
    return build_native_action_context(
        binding, project, normalized, action, warnings=warnings,
    )


def vinculo_del_proyecto(ws: Workspace, project: str, feeders: list[str]):
    """018:RF-19: el vínculo con que se trabaja cuando el de la conversión no se puede exigir.

    Si hay un vínculo guardado (también el de un registro heredado, 018:RF-18) se usa tal cual: lleva su «Caso base»
    y su procedencia. Si no hay ninguno, se arma con el propio proyecto de DIgSILENT (origen «proyecto»), sin fuente ni
    DGS: la calibración lee la red de DIgSILENT, como en la spec 004.
    """
    from ...adaptadores.powerfactory_binding import (
        MODO_PROYECTO, ORIGEN_PROYECTO, PowerFactoryProjectBinding, vinculo_guardado,
    )

    try:
        raw = vinculo_guardado(ws, project)
    except Exception:                                  # noqa: BLE001 - un registro ilegible no impide calibrar
        raw = None
    if raw:
        try:
            return PowerFactoryProjectBinding.from_dict(raw)
        except (KeyError, TypeError, ValueError):
            pass
    carpeta = str((getattr(ws, 'pf_inventory', {}) or {}).get('folder') or '').strip()
    return PowerFactoryProjectBinding(
        project=project, folder=carpeta, source_run_id='', source_mode=MODO_PROYECTO, source_fingerprint='',
        feeders=tuple(feeders), dgs_sha256={}, native_inventory_sha256='', native_reread={},
        origen=ORIGEN_PROYECTO,
    )


def aviso_sin_vinculo(binding, causa: Exception) -> str:
    """018:RF-19: lo que se dice, informativo y veraz, cuando no se usa el vínculo de la conversión."""
    if getattr(binding, 'origen', '') == 'proyecto':
        return ('Se trabaja con los datos del propio proyecto de DIgSILENT: no hay vínculo con una conversión de '
                f'esta web ({causa}).')
    return (f'Se usa el vínculo guardado del proyecto (ejecución {binding.source_run_id or "—"}) aunque no se pudo '
            f'comprobar contra la fuente de este espacio ({causa}).')


def _script(name: str) -> Path:
    path = tools_dir() / name
    if not path.is_file():
        raise UserError(f'No se encuentra el guion tools/{name}.')
    return path


# ---------------------------------------------------------------------------
# Carga del dataset
# ---------------------------------------------------------------------------


def check_ready(ws: Workspace) -> None:
    missing = ws.missing_inputs()
    if missing:
        raise UserError('Faltan entradas: ' + ', '.join(missing) + '.')
    aliases = ws.input_path('aliases')
    if aliases and not Path(aliases).is_file():
        raise UserError(f'No se encuentra el JSON de aliases: {aliases}')


def load_dataset(ws: Workspace, ctx: JobContext) -> dict:
    from ...aplicacion.inventory import build_dataset_inventory, format_inventory_report, write_inventory
    from ...aplicacion.batch import load_aliases
    from ...adaptadores.sources import adapter_for
    from .source_runs import SourceIntegrityError, create_source_run, guarded_source_run, load_source_run

    ctx.log('--- Carga e inventario de alimentadores ---')
    snapshot = create_source_run(ws)
    try:
        snapshot = load_source_run(ws, snapshot.run_id)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UserError(f'SOURCE_RUN_INTEGRITY: {exc}') from exc
    mode = snapshot.mode
    slots = ('mdb', 'equipment_mdb', 'study', 'aliases') if mode == 'mdb' else (
        'red', 'loads', 'equipment', 'equipment_extra', 'aliases')
    for slot in slots:
        if ws.input_path(slot):
            ctx.log(f'{slot}: {Path(ws.input_path(slot)).name}')

    try:
        with guarded_source_run(snapshot) as reading:
            captured = (snapshot.selection_token or {}).get('options') or {}
            aliases = load_aliases(snapshot.path_for('aliases') or None)
            loaded = adapter_for(
                mode,
                company=captured.get('source_company'),
                period=captured.get('source_period'),
            ).load(reading, aliases=aliases)
            read_receipt = reading.read_receipt
    except SourceIntegrityError as exc:
        raise UserError(f'SOURCE_RUN_INTEGRITY: {exc}') from exc
    dataset, catalog_report = loaded.dataset, loaded.catalog_report
    for aviso in (loaded.provenance or {}).get('vnr_avisos') or ():
        # 023:RF-4: la base de la huella no estaba en línea; 080:RF-49: el catálogo de la empresa trae filas de otra.
        if aviso.get('code') in ('BASE_VNR_RESTAURADA_DE_NUEVO', 'CATALOGO_CON_FILAS_DE_OTRA_EMPRESA'):
            ctx.log(aviso['detalle'])
    # 080:RF-55: si la vía de capas dejó objetos fuera, es lo primero que lee el operador en el registro.
    if (loaded.provenance or {}).get('capas_sin_modelar'):
        ctx.log(((loaded.provenance or {}).get('puertas_vnr') or {}).get('resumen') or 'Quedaron capas sin modelar.')
    # 080:RF-57 (H3): las incidencias de las puertas VNR en el registro del trabajo que ve el operador; solo informan.
    for incidencia in ((loaded.provenance or {}).get('puertas_vnr') or {}).get('incidencias') or ():
        ctx.log(f"Puerta {incidencia.get('gate') or '—'} ({incidencia.get('label')}): {incidencia.get('detail')} "
                '(solo informa)')
    from ...dominio.source_contract import audit_source

    source_audit = audit_source(dataset, loaded.provenance)
    loaded.audit = source_audit
    source_audit_dict = source_audit.as_dict()
    if catalog_report and (
        snapshot.path_for('equipment_extra') or catalog_report.get('final_coverage', 1.0) < 1.0
    ):
        ctx.log('--- Catálogo de conductores ---')
        ctx.log(catalog_report.get('text') or '')
    ctx.check_cancel()
    # Reglas de entrada del proyecto: coordenadas por el grafo y catálogo Excel.
    from ...aplicacion.reglas import catalogo_de_fuente, preparar_dataset

    entrada = preparar_dataset(dataset, catalogo=catalogo_de_fuente(loaded.provenance))
    ctx.log(entrada.texto())
    inventory = build_dataset_inventory(dataset, aliases=aliases)
    inventory['provenance'] = dict(loaded.provenance)
    inventory['universal_audit'] = source_audit_dict
    from .readiness import build_feeder_readiness

    readiness = build_feeder_readiness(
        dataset,
        inventory['feeders'],
        loaded.provenance,
        supplied=loaded.readiness,
        aliases=aliases,
        audit=source_audit_dict,
    )
    from .readiness import revisar_conductores

    reconstruidos = revisar_conductores(
        readiness, dataset, (d['codigo'] for d in entrada.conductores_deducidos))
    if reconstruidos:
        ctx.log(f'{_cuenta(reconstruidos, "alimentador", "alimentadores")} con conductores sin impedancia en la fuente: '
                'reconstruidos con el catálogo de fichas al cargar (CONDUCTOR_RECONSTRUIDO).')
    with ws.lock:
        if (ws.active_run_id != snapshot.run_id
                or ws.source_selection_token() != snapshot.selection_token):
            raise UserError('SOURCE_SELECTION_CHANGED: las entradas cambiaron durante la lectura; '
                            'no se publica el dataset anterior.')
    output_dir = snapshot.root / 'salida'
    output_dir.mkdir(parents=True, exist_ok=True)
    audit_path = output_dir / 'universal_source_audit.json'
    write_json_atomic(audit_path, source_audit_dict)
    inv_path = write_inventory(inventory, output_dir / 'dataset_inventory.json')
    ctx.log(format_inventory_report(inventory))
    ctx.log(f'Inventario JSON: {inv_path.name}')
    ctx.log(f'Auditoria universal: {source_audit.status} ({audit_path.name})')

    import time

    with ws.lock:
        if (ws.active_run_id != snapshot.run_id
                or ws.source_selection_token() != snapshot.selection_token):
            raise UserError('SOURCE_SELECTION_CHANGED: las entradas cambiaron antes de publicar el dataset.')
        ws.dataset = dataset
        ws.loaded_run_id = snapshot.run_id
        ws.loaded_source_mode = snapshot.mode
        ws.loaded_source_fingerprint = snapshot.fingerprint
        ws.loaded_selection_token = snapshot.selection_token
        ws.loaded_source_receipt = read_receipt
        ws.inventory = inventory
        ws.source_audit = source_audit_dict
        ws.feeder_readiness = readiness
        ws.catalog_report = catalog_report
        ws.reconstructed_dataset = None
        ws.reconstruction_report = None
        ws.reconstruction_report_hash = None
        ws.reconstruction_run_id = None
        ws.reconstruction_selection = ()
        ws.loaded_at = time.time()
        ws.plans.clear()
    return {
        'totals': inventory['totals'],
        'conversion': inventory['conversion'],
        'integrity': inventory['integrity'],
        'catalog_report': catalog_report,
        'universal_audit': source_audit_dict,
        **loaded.provenance,
    }


def feeder_rows(ws: Workspace) -> list[dict]:
    """Filas de la tabla: inventario + último resultado de conversión de cada una."""
    if not ws.inventory:
        return []
    rows = []
    for row in ws.inventory['feeders']:
        conv = ws.conversions.get(row['network_id']) or {}
        if conv.get('source_run_id') != ws.active_run_id:
            conv = {}
        dgs = conv.get('dgs')
        readiness = ws.feeder_readiness.get(row['network_id']) or {
            'status': 'INVENTORY_ONLY',
            'blocking_codes': ['READINESS_NOT_ASSESSED'],
        }
        reconstruction = conv.get('reconstruction') or {}
        if conv.get('status') == 'ok' and reconstruction.get('assumptions'):
            state = 'CONVERTED_WITH_ASSUMPTIONS'
        elif conv.get('status') == 'ok':
            state = 'DGS_READY'
        else:
            state = readiness['status']
        rows.append({
            **row,
            'readiness': state,
            'blocking_codes': list(readiness.get('blocking_codes') or []),
            'source_quality': readiness.get('source_quality'),
            'repair_count': readiness.get('repair_count', 0),
            'assumption_count': readiness.get('assumption_count', 0),
            'catalog_sources': list(readiness.get('catalog_sources') or []),
            'convergence_state': readiness.get('convergence_state'),
            'source_audit_status': readiness.get('source_audit_status'),
            'source_audit_counts': readiness.get('source_audit_counts') or {},
            'source_run_id': ws.loaded_run_id,
            'source_mode': ws.loaded_source_mode,
            'source_fingerprint': ws.loaded_source_fingerprint,
            'conversion': {
                'status': conv.get('status'),
                'error': conv.get('error'),
                'errors_total': conv.get('errors_total'),
                'warnings': len(conv.get('warnings') or []),
                'unresolved_line_types': conv.get('unresolved_line_types') or [],
                'dgs': _rel(ws, dgs),
                'preview_html': _rel(ws, conv.get('preview_html')),
                'xlsx': _rel(ws, conv.get('xlsx')),
                'validation_txt': _rel(ws, conv.get('validation_txt')),
                'counts': conv.get('counts'),
                'converted_at': conv.get('converted_at'),
                'output_name': conv.get('feeder'),
                'capacitor_banks': list(conv.get('capacitor_banks') or []),
                'capacitor_issues': list(conv.get('capacitor_issues') or []),
                'capacitor_reread': conv.get('capacitor_reread'),
            } if conv else None,
        })
    return rows


def _rel(ws: Workspace, path: str | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    try:
        rel = p.resolve().relative_to(ws.out_dir.resolve())
    except (ValueError, OSError):
        return None
    return rel.as_posix() if p.exists() else None


# ---------------------------------------------------------------------------
# Conversión
# ---------------------------------------------------------------------------


def _stamp_source_manifest(
    ws: Workspace,
    manifest: dict,
    snapshot,
    reconstruction: dict[str, Any] | None = None,
    catalog_sha256: str | None = None,
    read_receipt: dict | None = None,
) -> None:
    """Liga el manifiesto y la metadata DGS a la ejecución que los produjo."""
    source = {
        'source_run_id': snapshot.run_id,
        'source_mode': snapshot.mode,
        'source_fingerprint': snapshot.fingerprint,
    }
    manifest.update(source)
    manifest['source_read_receipt'] = read_receipt
    manifest['catalog_sha256'] = catalog_sha256
    if reconstruction is not None:
        manifest['reconstruction'] = reconstruction
    for item in manifest.get('feeders') or []:
        item.update(source)
        if reconstruction is not None:
            item['reconstruction'] = reconstruction
        metadata_path = item.get('feeder_metadata')
        if not metadata_path:
            continue
        path = Path(metadata_path)
        if not path.is_file():
            continue
        metadata = json.loads(path.read_text(encoding='utf-8'))
        metadata.update(source)
        if reconstruction is not None:
            metadata['reconstruction'] = reconstruction
        write_json_atomic(path, metadata)
    write_json_atomic(snapshot.root / 'salida' / 'batch_manifest.json', manifest)


def check_convert_options(ws: Workspace) -> None:
    """Lo que se comprueba antes de lanzar el lote."""
    opts = ws.options
    caps = capabilities()
    if opts['include_geography'] and not caps['geography']:
        raise UserError('Para georreferenciar instale pyproj (pip install -r requirements.txt) '
                        'o desactive «Georreferenciación».')
    if opts['write_preview'] and not opts['include_geography']:
        raise UserError('La vista previa del mapa requiere georreferenciación activa.')
    if opts['export_xlsx'] and not caps['xlsx']:
        raise UserError('Para Excel instale pandas y openpyxl, o desactive «Exportar Excel».')
    if opts['include_geography']:
        from ...adaptadores.geography import assert_metre_source_crs

        try:
            assert_metre_source_crs(crs_origen_exigido(ws))
        except ValueError as exc:
            raise UserError(str(exc)) from exc


def check_selection_readiness(
    ws: Workspace,
    feeders: list[str] | None,
    all_feeders: bool,
) -> list[str]:
    """Puerta común y síncrona para TXT, MDB y VNR-GIS."""
    require_loaded(ws)
    from .readiness import FeederReadinessError, validate_selection

    try:
        return validate_selection(
            (ws.inventory or {}).get('feeders') or [],
            ws.feeder_readiness,
            feeders,
            all_feeders=all_feeders,
        )
    except FeederReadinessError as exc:
        raise UserError(str(exc)) from exc


@dataclass(frozen=True)
class _FuenteDeConversion:
    """034:RF-20: una captura del dataset; validaciones nuevas nunca la sustituyen."""
    owner: Workspace
    view: Workspace
    snapshot: Any
    dataset: Any
    selection_json: str
    receipt_json: str | None
    catalog_identity: tuple

    def validate(self) -> None:
        """Invocar bajo owner.lock: solo coteja estado actual, no adquiere otro dataset."""
        current = self.owner.active_run()
        if (current is None or current.run_id != self.snapshot.run_id
                or current.mode != self.snapshot.mode or current.fingerprint != self.snapshot.fingerprint
                or self.owner.dataset is not self.dataset
                or self.owner.loaded_run_id != self.snapshot.run_id
                or json.dumps(self.owner.source_selection_token(), sort_keys=True) != self.selection_json
                or json.dumps(self.owner.loaded_source_receipt, sort_keys=True) != self.receipt_json):
            raise UserError('SOURCE_SELECTION_CHANGED: otra selección o carga sustituyó la captura; '
                            'no se publica el resultado anterior como vigente.')
        if (self.owner.catalog_file, self.owner.catalog_sha256) != self.catalog_identity:
            raise UserError('CATALOG_SELECTION_CHANGED: cambió el catálogo de la captura.')

    def receipt(self) -> dict | None:
        return json.loads(self.receipt_json) if self.receipt_json is not None else None

    def publish(self, action) -> None:
        """Solo publicación breve; el lector/conversor largo ya terminó fuera del lock."""
        with self.owner.lock:
            self.validate()
            action()
            for name in ('reconstructed_dataset', 'reconstruction_report', 'reconstruction_report_hash',
                         'reconstruction_run_id', 'reconstruction_selection', 'feeder_readiness'):
                setattr(self.owner, name, getattr(self.view, name))


def _capturar_fuente_de_conversion(owner: Workspace) -> _FuenteDeConversion:
    with owner.lock:
        snapshot = require_active_source_run(owner)
        if owner.loaded_source_receipt is None:
            raise UserError('SOURCE_READ_RECEIPT_MISSING: vuelva a cargar la fuente para '
                            'vincular el dataset con sus bytes efectivamente leídos.')
        view = copy(owner)  # dataset grande compartido por referencia, nunca copiado.
        view.options = deepcopy(owner.options)
        view.feeder_readiness = deepcopy(owner.feeder_readiness)
        view.plans = dict(owner.plans)
        view.conversions = dict(owner.conversions)
        view.groups = dict(owner.groups)
        view.no_disponibles = deepcopy(owner.no_disponibles)
        view.lock = threading.RLock()
        return _FuenteDeConversion(owner, view, snapshot, owner.dataset,
            json.dumps(owner.source_selection_token(), sort_keys=True),
            json.dumps(owner.loaded_source_receipt, sort_keys=True),
            (owner.catalog_file, owner.catalog_sha256))


def _con_custodia_de_conversion(function):
    """034:RF-20: las dos conversiones retienen las mismas guardas hasta terminar."""
    @functools.wraps(function)
    def ejecutar(ws, *args, **kwargs):
        from contextlib import ExitStack
        from ...adaptadores.fuentes_estables import abrir_fuente_estable
        from .source_runs import SourceIntegrityError, guarded_source_run
        source = _capturar_fuente_de_conversion(ws)
        try:
            with ExitStack() as held:
                reading = held.enter_context(guarded_source_run(source.snapshot))
                if source.receipt() != reading.read_receipt:
                    raise UserError('SOURCE_READ_RECEIPT_MISMATCH: el dataset no corresponde '
                                    'a los bytes retenidos por esta guarda.')
                with ws.lock:
                    source.validate()
                if source.catalog_identity[0]:
                    held.enter_context(abrir_fuente_estable(source.catalog_identity[0]))
                ws.catalog_corrections()  # Puede fijar la primera baseline, fuera del lock largo.
                with ws.lock:
                    if ws.catalog_file != source.catalog_identity[0]:
                        raise UserError('CATALOG_SELECTION_CHANGED: cambió la ruta del catálogo.')
                    source = replace(source, catalog_identity=(ws.catalog_file, ws.catalog_sha256))
                    source.validate()
                    source.view.catalog_sha256 = ws.catalog_sha256
                    source.view._corrections_cache = ws._corrections_cache
                kwargs['_source'] = source
                return function(source.view, *args, **kwargs)
        except SourceIntegrityError as exc:
            raise UserError(f'SOURCE_RUN_INTEGRITY: {exc}') from exc
        except ValueError as exc:
            raise UserError(str(exc)) from exc
    return ejecutar


@_con_custodia_de_conversion
def convert(ws: Workspace, ctx: JobContext, feeders: list[str] | None, all_feeders: bool,
            *, _source: _FuenteDeConversion | None = None) -> dict:
    from ...aplicacion.batch import convert_selection, load_aliases
    from .reconstruction_service import (
        matching_reconstruction,
        reconstruct_selection,
        reconstruction_evidence,
        resolve_selection,
    )

    snapshot = _source.snapshot
    selected, network_ids = resolve_selection(ws, feeders, all_feeders=all_feeders)
    ready_without_reconstruction = all(
        (ws.feeder_readiness.get(network_id) or {}).get('status')
        in {'CONVERSION_READY', 'READY_ORIGINAL'}
        for network_id in network_ids
    )
    if not ready_without_reconstruction:
        from ...dominio.dataset import DatasetRed

        # Keep the preflight fail-closed for adapter/test doubles that did not
        # provide a canonical dataset. Real TXT/MDB/VNR loads always do.
        if not isinstance(ws.dataset, DatasetRed):
            check_selection_readiness(ws, feeders, all_feeders)
    if not ready_without_reconstruction and not matching_reconstruction(ws, network_ids):
        ctx.log('La selección tiene datos incompletos: se crea una reconstrucción auditable.')
        reconstruct_selection(ws, selected, all_feeders=False)
    use_reconstruction = matching_reconstruction(ws, network_ids)
    dataset = ws.reconstructed_dataset if use_reconstruction else ws.dataset
    reconstruction = reconstruction_evidence(ws) if use_reconstruction else None
    opts = dict(ws.options)
    aliases = load_aliases(snapshot.path_for('aliases') or None)
    corrections = ws.catalog_corrections()
    catalog_identity = (ws.catalog_file, ws.catalog_sha256)
    if all_feeders:
        ctx.log(f"Alcance: todos ({len(ws.inventory['feeders']) if ws.inventory else '?'})")
    else:
        ctx.log(f'Alcance: {_cuenta(len(feeders or []), "seleccionado", "seleccionados")}: '
                + ', '.join((feeders or [])[:8]) + ('…' if len(feeders or []) > 8 else ''))
    if corrections:
        # 032:RF-2: el «Caso base» lleva los conductores del archivo; la ficha, en «Sin proyecto».
        ctx.log(f'Catálogo corregido: {_cuenta(len(corrections), "código", "códigos")} con ficha; se aplicarán al '
                'calibrar «Sin proyecto», no en el «Caso base».')
    ctx.log('--- Inicio de conversión ---')

    from ...aplicacion.batch import resolve_workers

    total = len(selected)
    workers = int(opts.get('workers') or 0)
    n_workers = resolve_workers(workers, max(total, 1))
    if n_workers > 1:
        ctx.log(f'Convirtiendo con {n_workers} procesos en paralelo.')

    def on_progress(network_id: str, index: int, total: int) -> None:
        name = feeder_short_name(network_id)
        ctx.progress(index, total, name)
        # En serie el aviso llega al empezar cada alimentador; en paralelo, al
        # terminar (varios están en marcha a la vez). El texto dice cuál de los dos.
        ctx.log(f'[{index}/{total}] {name} listo' if n_workers > 1 else f'[{index}/{total}] {name}…')

    from ...aplicacion.reglas import catalogo_de_fuente

    output_dir = snapshot.root / 'salida'
    manifest = convert_selection(
        dataset, None if all_feeders else selected, output_dir,
        all_feeders=all_feeders,
        aliases=aliases,
        strict=bool(opts['strict']),
        include_geography=bool(opts['include_geography']),
        source_crs=crs_origen(ws),
        target_crs=opts['target_crs'] or 'EPSG:4326',
        perfil=perfil_de(ws),
        export_xlsx=bool(opts['export_xlsx']),
        export_tsv=bool(opts['export_tsv']),
        write_preview=bool(opts['write_preview']),
        preview_backend='auto',
        on_progress=on_progress,
        cancel=ctx.cancel,
        # Sin catálogo corregido subido, valen las fichas del catálogo del proyecto.
        catalog_corrections=corrections or None,
        # El carril «engine» sigue siendo uno: dos lotes nunca compiten entre sí;
        # dentro de un lote, los alimentadores se reparten entre procesos.
        workers=workers,
        reglas=reglas_de(ws),
        # El dataset reconstruido ya contiene filas exactas y no puede volver a la
        # resolución difusa/DEFAULT del camino literal.
        catalogo=None if use_reconstruction else catalogo_de_fuente((ws.inventory or {}).get('provenance')),
    )
    def publish():
        _stamp_source_manifest(ws, manifest, snapshot, reconstruction, catalog_identity[1], _source.receipt())
        _source.validate()  # También ante callbacks reentrantes durante el sellado.
        _source.owner.record_conversions(manifest)
    _source.publish(publish)

    summary = manifest['summary']
    ctx.log(f"Solicitados: {summary['requested']} · OK: {summary['ok']} · "
            f"Omitidos: {summary.get('skipped', 0)} · Fallidos: {summary['failed']}")
    for item in manifest.get('feeders', []):
        name = item.get('feeder') or item.get('network_id', '?')
        status = item.get('status')
        if status == 'ok':
            counts = item.get('counts') or {}
            reglas = item.get('reglas') or {}
            extra = []
            if (reglas.get('trafomix') or {}).get('excluidos'):
                extra.append(f"trafomix excluidos={reglas['trafomix']['excluidos']}")
            if (reglas.get('puentes') or {}).get('tramos'):
                extra.append(f"puentes fundidos={reglas['puentes']['tramos']}")
            hoja = item.get('hoja') or {}
            if hoja:
                extra.append(f"hoja {hoja['formato']} {hoja['orientacion']} 1:{hoja['escala_1_a']:,}")
            ctx.log(f"  OK {name} → líneas={counts.get('source_lines', '?')} "
                    f"cargas={counts.get('source_loads', '?')} "
                    f"SED={counts.get('source_seds', counts.get('dgs_seds', '?'))}"
                    + (f" · {' · '.join(extra)}" if extra else ''))
        elif status == 'skipped':
            ctx.log(f"  OMITIDO {name}: {item.get('error') or 'sin topología'}")
        else:
            ctx.log(f"  BLOQUEADO_DATOS {name}: {item.get('error') or 'error de conversión'}")
    _log_conductores_deducidos(ctx, manifest)
    ctx.log('--- Fin de conversión ---')
    # 086:RF-142: la causa de cada alimentador que no se convirtió; sin ella, quien lanzó el trabajo solo veía «None».
    errores = {str(i.get('feeder') or i.get('network_id') or '?'): str(i.get('error') or i.get('status'))
               for i in manifest.get('feeders', []) if i.get('status') != 'ok'}
    return {
        'summary': summary,
        'status': manifest.get('status'),
        **({'errores': errores} if errores else {}),
        **({'error': manifest['error']} if manifest.get('error') else {}),
        'input_warnings': manifest.get('input_warnings') or [],
        'manifest': 'batch_manifest.json',
        'workers': manifest.get('workers', 1),
        'reconstruction': reconstruction,
    }


# ---------------------------------------------------------------------------
# PowerFactory: import + escenario + flujo
# ---------------------------------------------------------------------------


def powerfactory_targets(ws: Workspace | EjecucionDelVinculo, feeders: list[str]) -> list[str]:
    """Usa un DGS unido vigente cuando coincide con toda la selección."""
    from ...adaptadores.powerfactory_binding import alimentadores_de_rotulos

    # Pisco (092 T2, 2026-11-08): el «Caso base» pide los rótulos del vínculo, con los de barra de
    # SET («AL194 + AL195 + …»), y el grupo guarda los alimentadores sueltos: nunca coincidía y se
    # pedía un DGS por rótulo. Se compara con los alimentadores de los rótulos (022:RF-52).
    selected = alimentadores_de_rotulos(feeders)
    if len(selected) < 2:
        return list(feeders)
    latest_conversion = max(
        (float(item.get('converted_at') or 0)
         for item in ws.conversions.values()
         if item.get('feeder') in selected),
        default=0.0,
    )
    candidates: list[tuple[float, str]] = []
    for name, group in ws.groups.items():
        members = list(group.get('feeders') or [])
        requested_members = list(group.get('requested_feeders') or members)
        converted_at = group.get('converted_at')
        group_path = ws.out_dir / f'{name}.dgs'
        selection_matches = (
            set(members) == selected and len(members) == len(selected)
        ) or (
            set(requested_members) == selected and len(requested_members) == len(selected)
        )
        if group.get('status') != 'ok' or not selection_matches or not group_path.is_file():
            continue
        latest_member_conversion = max(
            (float(item.get('converted_at') or 0)
             for item in ws.conversions.values()
             if item.get('feeder') in set(members)),
            default=0.0,
        )
        if converted_at is not None:
            if float(converted_at) < max(latest_conversion, latest_member_conversion):
                continue
            group_time = float(converted_at)
        else:
            group_mtime = group_path.stat().st_mtime_ns
            individual_mtimes = [
                (ws.out_dir / f'{feeder}.dgs').stat().st_mtime_ns
                for feeder in members
                if (ws.out_dir / f'{feeder}.dgs').is_file()
            ]
            if individual_mtimes and group_mtime < max(individual_mtimes):
                continue
            group_time = group_path.stat().st_mtime
        candidates.append((group_time, name))

    if candidates:
        return [max(candidates)[1]]
    return list(feeders)


def dgs_jobs(ws: Workspace | EjecucionDelVinculo, feeders: list[str]) -> tuple[list[tuple[str, Path, Path | None]], list[str]]:
    jobs, missing = [], []
    for feeder in powerfactory_targets(ws, feeders):
        dgs = ws.out_dir / f'{feeder}.dgs'
        if not dgs.is_file():
            missing.append(feeder)
            continue
        geo = ws.out_dir / f'{feeder}_geography.json'
        jobs.append((feeder, dgs, geo if geo.is_file() else None))
    return jobs, missing


def check_powerfactory_source_run(
    ws: Workspace | EjecucionDelVinculo, feeders: list[str], *, exigir_red_cargada: bool = True,
) -> dict[str, Any]:
    """Liga cada DGS y sidecar al run activo antes de cualquier mutación en PF.

    ``exigir_red_cargada=False`` compara solo con el manifiesto en disco (018:RF-12): basta
    para leer un proyecto ya importado. Importar sigue exigiendo la red cargada.
    """
    from ...adaptadores.feeder_metadata import read_feeder_metadata
    from ...adaptadores.powerfactory_metadata import verify_reconstruction_contract

    if exigir_red_cargada:
        snapshot = require_active_source_run(ws)
    else:
        snapshot = ws.active_run()
        if snapshot is None:
            raise UserError('PROJECT_BINDING_NO_ACTIVE_SOURCE: este espacio de trabajo no tiene '
                            'una ejecución fuente activa.')
    jobs, missing = dgs_jobs(ws, feeders)
    if missing:
        raise UserError('Primero convierta a DGS. Faltan: '
                        + ', '.join(f'{name}.dgs' for name in missing[:12]))
    evidence: list[dict[str, Any]] = []
    for feeder, dgs, _geo in jobs:
        metadata_path = dgs.with_name(f'{dgs.stem}_feeder_metadata.json')
        if not metadata_path.is_file():
            raise UserError(f'POWERFACTORY_SOURCE_RUN_MISMATCH: {feeder} no tiene sidecar.')
        try:
            metadata = read_feeder_metadata(metadata_path, expected_dgs=dgs)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise UserError(
                f'POWERFACTORY_SOURCE_RUN_MISMATCH: {feeder}: {exc}'
            ) from exc
        actual = (
            metadata.get('source_run_id'),
            metadata.get('source_mode'),
            metadata.get('source_fingerprint'),
        )
        expected = (snapshot.run_id, snapshot.mode, snapshot.fingerprint)
        if actual != expected:
            raise UserError(
                f'POWERFACTORY_SOURCE_RUN_MISMATCH: {feeder} pertenece a '
                f'{actual[0] or "una ejecución sin identidad"}, no a {snapshot.run_id}.'
            )
        reconstruction_verification = None
        reconstruction = metadata.get('reconstruction')
        if reconstruction is not None and exigir_red_cargada and ws.loaded_run_id is None:
            # 092:RF-4: importar un DGS de reconstrucción sigue pidiendo la red cargada.
            raise UserError(
                f'SOURCE_RUN_MISMATCH: {feeder} sale de una reconstrucción y la red no está '
                'cargada en esta sesión de la web. Pulse «Cargar / listar alimentadores».'
            )
        if reconstruction is not None:
            # 092:RF-1: al leer un proyecto importado, el informe y el sidecar en disco bastan. Pisco (2026-11-05):
            # cargar la red creaba otra ejecución, adoptar la del vínculo la invalidaba (018:RF-15) y la verificación
            # pedía otra vez «Cargar / listar alimentadores», en un círculo que no se podía cumplir.
            propia = ws.reconstruction_run_id is not None or ws.reconstruction_report_hash is not None
            report_path = ws.out_dir / str(reconstruction.get('report') or '')
            try:
                reconstruction_verification = verify_reconstruction_contract(
                    metadata,
                    report_path,
                    expected_hash=ws.reconstruction_report_hash if (exigir_red_cargada or propia) else None,
                )
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise UserError(
                    f'POWERFACTORY_RECONSTRUCTION_MISMATCH: {feeder}: {exc}'
                ) from exc                                                        # 092:RF-2
            if (exigir_red_cargada or propia) and (                                  # 092:RF-3
                ws.reconstruction_run_id != snapshot.run_id
                or ws.reconstruction_report_hash
                != reconstruction_verification['report_sha256']
            ):
                raise UserError(
                    f'POWERFACTORY_RECONSTRUCTION_MISMATCH: {feeder} no pertenece '
                    'a la reconstrucción activa.'
                )
        evidence.append({
            'target': feeder,
            'dgs': dgs.name,
            'dgs_sha256': metadata['dgs_sha256'],
            'metadata': metadata_path.name,
            'reconstruction': reconstruction_verification,
        })
    return {
        'source_run_id': snapshot.run_id,
        'source_mode': snapshot.mode,
        'source_fingerprint': snapshot.fingerprint,
        'targets': evidence,
    }


def carpeta_pf() -> str:
    """Carpeta de DIgSILENT de los proyectos importados, según el perfil de empresa.

    Se valida aquí, antes de lanzar nada en DIgSILENT (spec 005, RF-4): un nombre que
    PowerFactory recorte o rechace dejaría la carpeta con otro nombre, y la siguiente
    lectura no la encontraría.
    """
    from ...adaptadores.carpeta_pf import CarpetaError, nombre_de_perfil

    try:
        return nombre_de_perfil(raiz_local(project_root()) / 'config' / 'perfil_empresa.json')
    except CarpetaError as exc:
        raise UserError(str(exc)) from exc


def _procedencia(ws: Workspace) -> dict:
    """De dónde salió lo cargado en el espacio; vacío si aún no hay nada cargado."""
    return (getattr(ws, 'inventory', None) or {}).get('provenance') or {}


def empresa_ajena(ws: Workspace) -> str | None:
    """La empresa de la fuente, si no es la del perfil activo (055:RF-6); ``None`` si es la suya o no se sabe.

    Un alimentador de una distribuidora se importó en la carpeta de otra porque el perfil local heredaba del suyo. Solo
    VNR-GIS dice su empresa; con un TXT o una .mdb, o sin ``codigo_empresa`` en el perfil, no se supone nada.
    """
    from ...dominio.perfil_empresa import PerfilError, datos_perfil

    empresa = str(_procedencia(ws).get('company') or '').strip()
    if not empresa:
        return None
    try:
        propia = str(datos_perfil().get('codigo_empresa') or '').strip()
    except PerfilError:
        return None
    return empresa if propia and empresa.casefold() != propia.casefold() else None


def destino_carpeta(ws: Workspace):
    """En qué carpeta de DIgSILENT va lo que hay cargado en el espacio (081:RF-50 a RF-55, 055:RF-7)."""
    from ...adaptadores.carpeta_pf import CarpetaError, decidir_carpeta
    from ...dominio.perfil_empresa import PerfilError, datos_perfil

    try:
        datos = datos_perfil()
    except PerfilError:
        datos = {}
    def del_perfil() -> str:
        try:
            return carpeta_pf()
        except UserError as exc:
            raise CarpetaError(str(exc)) from exc                              # 081:RF-61: lo resuelve la regla

    opciones = getattr(ws, 'options', None) or {}
    return decidir_carpeta(_procedencia(ws).get('company'), opciones.get('empresa_espacio'),
                           (datos.get('codigo_empresa'), datos.get('nombre_empresa'), datos.get('empresa')),
                           del_perfil,
                           # 005:RF-4: un perfil con su carpeta mal escrita se dice, no se toma por «sin perfil».
                           hay_perfil=bool(datos) or (raiz_local(project_root()) / 'config' / 'perfil_empresa.json').is_file())


def carpeta_de(ws: Workspace, proyecto: str | None = None) -> str:
    """La carpeta de DIgSILENT: la del vínculo de ``proyecto`` si ya se importó, o la de la regla.

    081:RF-54: lo importado no se vuelve a deducir. Si el operador cambia la empresa del espacio, el proyecto
    sigue donde está; la siguiente lectura lo buscaría en otra carpeta y no lo encontraría.
    """
    if proyecto:
        from ...adaptadores.powerfactory_binding import ProjectBindingError, vinculo_guardado

        try:
            carpeta = str((vinculo_guardado(ws, proyecto) or {}).get('folder') or '').strip()
        except ProjectBindingError:
            carpeta = ''
        if carpeta:
            return carpeta
    return destino_carpeta(ws).carpeta


def check_powerfactory_flow(ws: Workspace, feeders: list[str]) -> None:
    carpeta_de(ws)
    if not feeders:
        raise UserError('Seleccione al menos un alimentador ya convertido.')
    jobs, missing = dgs_jobs(ws, feeders)
    if not jobs:
        raise UserError('Primero convierta a DGS. Faltan: '
                        + ', '.join(f'{f}.dgs' for f in missing[:12]))
    missing_metadata = [
        dgs.name for _feeder, dgs, _geo in jobs
        if not dgs.with_name(f'{dgs.stem}_feeder_metadata.json').is_file()
    ]
    if missing_metadata:
        raise UserError(
            'Falta la trazabilidad por alimentador de '
            + ', '.join(missing_metadata[:8])
            + '. Vuelva a convertir esos alimentadores para generar el manifiesto.'
        )
    if ws.active_run_id:
        check_powerfactory_source_run(ws, feeders)
    _script('powerfactory_acceptance.py')
    _require_pf()


def pandapower_preflight(
    ws: Workspace,
    targets: list[str],
    ctx: JobContext,
) -> dict[str, Any]:
    """Calcula el modelo efectivo y sus miembros; avisa de lo que no converge y solo para una red vacía (081:RF-57, RF-59).

    La fuente puede haberse reconstruido y el perfil/alias pueden cambiar después:
    releerlos aquí validaría otra red (ARQ02). El productor conserva un snapshot
    seguro post-reglas, post-unión y post-SET enlazado al hash del DGS (065:RF-6).
    """
    from ...dominio.comprobacion_fases import comprobar_modelo
    from ...adaptadores.oraculo import disponible, validar, validar_unida
    from ...aplicacion.preflight_contract import load_contract
    from .jobs import JobCancelled

    disponible_actual = disponible()
    reports: list[dict[str, Any]] = []
    target_reports: list[dict[str, Any]] = []
    warnings: list[str] = []
    no_convergen: dict[str, str] = {}
    red_vacia: dict[str, str] = {}
    for index, target in enumerate(targets, start=1):
        ctx.check_cancel()
        ctx.progress(index - 1, len(targets), f'pandapower: {target}')
        try:
            if not disponible_actual:
                raise ValueError('pandapower no está disponible: control requerido no verificado.')
            contrato = load_contract(ws.out_dir / f'{target}.dgs')
            modelo = contrato['model']
            # 081:RF-59: lo único que para. Sin tramos no hay red que calcular ni que importar.
            if not any(m.lines for m in contrato['members']):
                red_vacia[target] = 'la red no tiene ningún tramo'
                continue
            group = ws.groups.get(target)
            if group and set(group.get('feeders') or []) != {m.name for m in contrato['members']}:
                raise ValueError('Los miembros del grupo cambiaron desde la conversión.')
            fallos = []
            for miembro in contrato['members']:
                ctx.check_cancel()
                report = validar(miembro)
                data = {**report.as_dict(), 'feeder': miembro.name, 'target': target}
                # 081:RF-1 a RF-4: lo que no cuadra se dice por elemento y la importación sigue.
                fases = comprobar_modelo(miembro)
                data['fases'] = fases.as_dict()
                if fases.hallazgos:
                    ctx.log(f'  {miembro.name}: {fases.resumen()}')
                    for linea in data['fases']['lineas']:
                        ctx.log(f'    {linea}')
                reports.append(data)
                ctx.log(f'  pandapower {miembro.name}: {report.resumen()}')
                if not report.disponible or not report.convergio:
                    motivo = '; '.join(h.linea() for h in report.errores) or report.resumen()
                    no_convergen[miembro.name] = motivo
                    fallos.append(f'{miembro.name}: {motivo}')
            # La unión introduce conexiones/SET que no existen en los miembros:
            # también se calcula el snapshot unido exacto, sin componerlo de nuevo.
            if modelo.combined is not None:
                ctx.check_cancel()
                unido = validar_unida(modelo)
                general = unido.general
                target_reports.append({'target': target, 'model_sha256': contrato['model_sha256'],
                                       **unido.as_dict()})
                if not general.disponible or not general.convergio:
                    fallos.append('; '.join(h.linea() for h in general.errores) or general.resumen())
            else:
                target_reports.append({'target': target, 'model_sha256': contrato['model_sha256'],
                                       'general': reports[-1]})
            if fallos:
                no_convergen[target] = '; '.join(fallos)
        except JobCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - en el borde, fallar cerrado e informar
            no_convergen[target] = f'Control previo no verificado: {exc}'
            ctx.log(f'  SIN VERIFICAR pandapower {target}: {no_convergen[target]}')
    return {
        'disponible': disponible_actual,
        'import_continued': not red_vacia,                                     # 081:RF-57, RF-59
        'feeders': reports,
        'targets': target_reports,
        'avisos': warnings,
        'no_convergen': no_convergen,
        'red_vacia': red_vacia,
    }


def powerfactory_flow(ws: Workspace, ctx: JobContext, feeders: list[str]) -> dict:
    """Fija entradas por trabajo para que una reconversión no cambie el DGS validado."""
    import copy
    import shutil
    from types import SimpleNamespace

    from ...dominio.runtime_paths import temporal_administrado
    from ...dominio.util import sha256_file

    salida_dir = ws.out_dir
    jobs, missing = dgs_jobs(ws, feeders)
    source_evidence = check_powerfactory_source_run(ws, feeders) if ws.active_run_id else None
    owner = getattr(getattr(ctx, 'job', None), 'id', None) or f'powerfactory:{uuid.uuid4().hex}'
    with temporal_administrado(propietario=owner) as entrada_dir:
        pinned_jobs, pin_errors, artifacts = [], {}, {}
        groups = copy.deepcopy(ws.groups)
        for target, dgs, geo in jobs:
            ctx.check_cancel()
            fijado = entrada_dir / dgs.name
            pinned_jobs.append((target, fijado, entrada_dir / geo.name if geo else None))
            paths = [dgs, dgs.with_name(f'{dgs.stem}_feeder_metadata.json')]
            sidecar = dgs.with_name(f'{dgs.stem}_preflight.json')
            if sidecar.is_file():
                paths.append(sidecar)
            if geo is not None:
                paths.append(geo)
            target_evidence = next((e for e in (source_evidence or {}).get('targets', [])
                                    if e['target'] == target), None)
            reconstruction = (target_evidence or {}).get('reconstruction')
            if reconstruction:
                nombre = str(reconstruction['report'])
                if Path(nombre).name != nombre:
                    pin_errors[target] = 'Ruta de informe de reconstrucción inválida.'
                    continue
                paths.append(salida_dir / nombre)
            try:
                hashes = {}
                for original in paths:
                    ctx.check_cancel()
                    digest = sha256_file(original)
                    destino = entrada_dir / original.name
                    # Varios targets pueden usar el mismo informe de reconstrucción;
                    # jamás sustituir una copia ya fijada por una versión posterior.
                    if destino.exists():
                        if sha256_file(destino) != digest:
                            raise ValueError(f'{original.name} cambió mientras se fijaban las entradas.')
                    else:
                        shutil.copyfile(original, destino)
                    if sha256_file(destino) != digest:
                        raise ValueError(f'{original.name} cambió mientras se copiaba.')
                    hashes[original.name] = digest
                if target_evidence and hashes[dgs.name] != target_evidence['dgs_sha256']:
                    raise ValueError('El DGS cambió después de verificar su ejecución fuente.')
                artifacts[target] = hashes
            except (OSError, ValueError) as exc:
                pin_errors[target] = f'No se pudo fijar la entrada del trabajo: {exc}'
        # Solo esta vista de entradas llega al oráculo. Los informes nativos siguen
        # escribiéndose en la salida durable del espacio; finally limpia solo el pin.
        control = SimpleNamespace(out_dir=entrada_dir, groups=groups, salida_dir=salida_dir)
        return _importar_dgs_fijados(ws, ctx, pinned_jobs, missing, source_evidence,
                                    control, pin_errors, artifacts)


def _validar_informe_actual(datos, *, feeder, dgs, metadata_path, digest, source, carpeta, rc):
    """La ruta privada identifica la petición; el contenido debe confirmar su procedencia."""
    from ...adaptadores.powerfactory_binding import PowerFactoryProjectBinding
    from ...dominio.util import sha256_file

    if rc not in {0, 2}:
        raise ValueError(f'El proceso terminó con código {rc}, sin aceptación nativa válida.')
    if not isinstance(datos, dict) or datos.get('feeder') != feeder:
        raise ValueError('El informe no identifica el alimentador de esta petición.')
    if datos.get('powerfactory_runtime_pass') is not (rc == 0):
        raise ValueError('El resultado del informe no corresponde al código del proceso.')
    if any(k in datos and datos[k] is not None and not isinstance(datos[k], dict)
           for k in ('feeder_metadata', 'capacitor_reread')):
        raise ValueError('La relectura/metadatos del informe no tiene el formato requerido.')
    importacion = datos.get('import')
    if not isinstance(importacion, dict) or type(importacion.get('ok')) is not bool:
        raise ValueError('El informe no contiene el resultado actual de importación.')
    if Path(str(importacion.get('dgs') or '')).resolve() != dgs.resolve():
        raise ValueError('El informe pertenece a otra ruta DGS/invocación.')
    if sha256_file(dgs) != digest:
        raise ValueError('La entrada fijada cambió durante la ejecución nativa.')
    procedencia = datos.get('source_verification')
    if not isinstance(procedencia, dict):
        raise ValueError('El informe no contiene verificación de procedencia.')
    metadata = json.loads(metadata_path.read_text(encoding='utf-8'))
    feeders = sorted({str(a.get('feeder') or '').strip()
                      for a in (metadata.get('assignments') or []) + (metadata.get('capacitor_banks') or [])
                      if str(a.get('feeder') or '').strip()})
    if source:
        if (procedencia.get('status') != 'VERIFIED_BEFORE_MUTATION'
                or any(procedencia.get(k) != source[k] for k in
                       ('source_run_id', 'source_mode', 'source_fingerprint'))
                or procedencia.get('dgs_sha256') != digest
                or procedencia.get('metadata_file') != metadata_path.name
                or sorted(procedencia.get('feeders') or []) != feeders):
            raise ValueError('El informe no corresponde a la fuente/hash de esta petición.')
    elif procedencia.get('status') != 'NOT_REQUESTED':
        raise ValueError('El informe declara una fuente no solicitada en esta petición.')
    proyecto = importacion.get('project_path') or importacion.get('project_name')
    if importacion['ok'] and (not isinstance(proyecto, str) or not proyecto.strip()
                             or importacion.get('project_folder') != carpeta):
        raise ValueError('El proyecto/carpeta importado no está identificado en el informe actual.')
    binding = datos.get('project_binding')
    if binding is not None:
        if not source or not importacion['ok'] or not isinstance(binding, dict) or not binding.get('binding_sha256'):
            raise ValueError('El vínculo no tiene procedencia o integridad demostrada para esta petición.')
        vinculo = PowerFactoryProjectBinding.from_dict(binding)
        if (vinculo.project != proyecto or vinculo.folder != carpeta
                or any(getattr(vinculo, k) != source[k] for k in
                       ('source_run_id', 'source_mode', 'source_fingerprint'))
                or set(vinculo.feeders) != set(feeders)
                or vinculo.dgs_sha256 != {feeder: digest}):
            raise ValueError('El vínculo pertenece a otro proyecto, fuente o DGS.')
    return proyecto if importacion['ok'] else None


def _publicar_informe_actual(ruta: Path, salida: Path) -> None:
    """Mantiene el basename público sin perder bytes de la evidencia anterior."""
    import shutil
    from ...dominio.runtime_paths import staging_publicacion
    from ...dominio.util import sha256_file

    for actual in (ruta, ruta.with_suffix('.txt')):
        if not actual.is_file():
            continue
        estable = salida / actual.name
        if estable.is_file():
            digest = sha256_file(estable)
            historico = salida / 'aceptaciones' / 'historicos' / f'{estable.stem}_{digest}{estable.suffix}'
            historico.parent.mkdir(parents=True, exist_ok=True)
            if not historico.exists():
                with staging_publicacion(historico) as stage:
                    shutil.copyfile(estable, stage)
                    stage.replace(historico)
        with staging_publicacion(estable) as stage:
            shutil.copyfile(actual, stage)
            stage.replace(estable)


def _causas_de_no_convergencia(flujo: dict, preflight: dict, feeder: str) -> list[dict]:
    """Las causas de un flujo que no converge (081:RF-25, RF-29), con lo que halló el oráculo de ese alimentador."""
    from ...dominio.resolver_convergencia import QUE_HACER, clasificar_causas

    oraculo = [str(h.get('texto') or h.get('detalle') or h) if isinstance(h, dict) else str(h)
               for r in preflight.get('feeders') or [] if r.get('feeder') == feeder or r.get('target') == feeder
               for h in r.get('hallazgos') or []]
    motivo = (preflight.get('no_convergen') or {}).get(feeder)                 # 081:RF-57: también lo que impedía importar
    if motivo:
        oraculo.append(str(motivo))
    causas = clasificar_causas('\n'.join([flujo.get('motivo') or '', *(flujo.get('fallos') or [])]), oraculo=oraculo)
    return [{'causa': c.tipo, 'detalle': c.detalle, 'elementos': list(c.elementos), 'que_hacer': QUE_HACER[c.tipo]}
            for c in causas]


def proyectos_con_trabajos_pendientes(ctx) -> list[str]:
    """100:RF-16: los proyectos de DIgSILENT que nombran los demás trabajos sin terminar de la web.

    Por el título («Ajustar … · <proyecto>») y por la petición con que se relanzan. El 25-11 dos clientes importaban
    el mismo alimentador a la vez y la retirada de las versiones anteriores (005:RF-22) borró el proyecto que el otro
    tenía en cola para calibrar. Sin la lista (un contexto de prueba), ninguno.
    """
    from ...adaptadores.carpeta_pf import proyectos_nombrados

    pendientes = getattr(ctx, 'pendientes', None)
    textos: list[str] = []
    for j in (pendientes() if callable(pendientes) else []):
        datos = (getattr(j, 'reanudar', None) or {}).get('datos') or {}
        textos += [getattr(j, 'title', None) or '', str(datos.get('project') or '')]
    return sorted(proyectos_nombrados(textos))


def _importar_dgs_fijados(ws, ctx, jobs, missing, source_evidence, control, pin_errors, artifacts) -> dict:
    """Calcula e importa las mismas copias privadas durante toda la vida del proceso."""
    script = _script('powerfactory_acceptance.py')
    ctx.log('--- Inicio DIgSILENT: import + escenario + flujo ---')
    ctx.log('--- Preflight pandapower: conectividad, islas y convergencia ---')
    preflight = pandapower_preflight(control, [name for name, _dgs, _geo in jobs], ctx)
    preflight['artifacts'] = artifacts
    # 081:RF-59, RF-60: solo para lo que no se puede importar: la red vacía y la copia que no se pudo fijar.
    no_se_importa = {**(preflight.get('red_vacia') or {}), **pin_errors}
    preflight['import_continued'] = not no_se_importa
    for aviso in preflight.get('avisos') or []:
        ctx.log(f'  AVISO pandapower: {aviso}')
    # 081:RF-57: lo que dice el oráculo es un aviso: DIgSILENT dice la última palabra (RF-58). Se nombra también en el
    # grupo: el productor de informes registra solo los miembros, y G={A,B} se importa avisando si falla A.
    avisos_oraculo = dict(preflight.get('no_convergen') or {})
    for target, _dgs, _geo in jobs:
        miembros = (control.groups.get(target) or {}).get('feeders') or [target]
        fallos = [f'{miembro}: {avisos_oraculo[miembro]}'
                  for miembro in miembros if miembro in avisos_oraculo]
        if fallos:
            avisos_oraculo[target] = '; '.join(fallos)
    for feeder, motivo in avisos_oraculo.items():
        ctx.log(f'  AVISO oráculo {feeder}: se importa igual y DIgSILENT dice la última palabra (081:RF-57). {motivo}')
    for feeder, motivo in no_se_importa.items():
        ctx.log(f'  NO SE IMPORTA {feeder}: {motivo}')
    ctx.log('Preflight terminado; se importa cada DGS solicitado.')

    destino = destino_carpeta(ws)
    carpeta = destino.carpeta
    if destino.aviso:
        ctx.log(destino.aviso)                                                 # 081:RF-53
    pf_dir, interpreter = _require_pf()
    ctx.log(f'Intérprete para la API: {interpreter}  [{powerfactory_status()["interpreter_reason"]}]')
    ctx.log(f'Carpeta de DIgSILENT: {carpeta}')
    for feeder in missing:
        ctx.log(f'  (sin DGS, se omite) {feeder}')
    env = pf_subprocess_env(pf_dir)
    from ...dominio.util import sha256_file
    invocation_id = uuid.uuid4().hex
    reports_dir = control.salida_dir / 'aceptaciones' / invocation_id
    reports_dir.mkdir(parents=True, exist_ok=False)
    reports = []
    request = {'schema_version': 'convertersmartgrid-import-request-v1',
               'invocation_id': invocation_id, 'job_id': getattr(getattr(ctx, 'job', None), 'id', None),
               'source': source_evidence, 'inputs': artifacts, 'reports': reports}
    write_json_atomic(reports_dir / 'request.json', request)
    from dataclasses import asdict

    from ...dominio.comprobacion_flujo import veredicto_importacion
    from ...adaptadores.powerfactory_metadata import FLUJO_CONVERGE, FLUJO_NO_CONVERGE, estado_flujo
    from ...dominio.resolver_convergencia import texto_de_resolucion

    lines, ok_n, fail_n, sin_aceptar = [], 0, 0, 0
    sin_resolver: dict[str, list[dict]] = {}
    for index, (feeder, dgs, geo) in enumerate(jobs, start=1):
        ctx.check_cancel()
        ctx.progress(index - 1, len(jobs), feeder)
        if feeder in no_se_importa:
            fail_n += 1
            lines.append(f'NO_IMPORTADO {feeder}: {no_se_importa[feeder]}')
            continue
        ctx.log(f'[{index}/{len(jobs)}] Import + escenario + flujo {feeder}…')
        # Importar, activar escenario y correr el flujo: segundos. Sin --run-studies
        # (el cortocircuito de una red unida tardaba más de 20 min y 7 GB de RAM en
        # cada clic) y sin --fix-until-converge, que ante un flujo que no converge
        # modifica el modelo (escala cargas) sin pedirlo. Los estudios se lanzan aparte.
        cmd = [str(interpreter), str(script), '--import-dgs', str(dgs),
               '--ensure-scenario', '--run-load-flow', '--pf-carpeta', carpeta]
        # 100:RF-16: justo antes de cada importación, por si otro trabajo se encoló durante la anterior.
        conservar = proyectos_con_trabajos_pendientes(ctx)
        if conservar:
            ctx.log(f'  Con trabajos pendientes en la web, no se borran al importar: {", ".join(conservar)}')
            cmd += ['--conservar', *conservar]
        metadata_path = dgs.with_name(f'{dgs.stem}_feeder_metadata.json')
        cmd += ['--feeder-metadata', str(metadata_path)]
        if source_evidence is not None:
            cmd += [
                '--source-run-id', source_evidence['source_run_id'],
                '--source-mode', source_evidence['source_mode'],
                '--source-fingerprint', source_evidence['source_fingerprint'],
            ]
            target_evidence = next(
                item for item in source_evidence['targets'] if item['target'] == feeder
            )
            reconstruction = target_evidence.get('reconstruction')
            if reconstruction:
                cmd += [
                    '--reconstruction-report',
                    str(control.out_dir / reconstruction['report']),
                    '--reconstruction-report-sha256', reconstruction['report_sha256'],
                ]
        if geo is not None:
            cmd += ['--manifest', str(geo)]
        acceptance_path = reports_dir / f'{feeder}_powerfactory_acceptance.json'
        cmd += ['--output-json', str(acceptance_path),
                '--output-txt', str(acceptance_path.with_suffix('.txt'))]
        rc = ctx.run_process(cmd, env=env, cwd=str(project_root()))
        report_evidence = {'target': feeder, 'native_rc': rc,
                           'report': acceptance_path.relative_to(control.salida_dir).as_posix(),
                           'valid': False}
        reports.append(report_evidence)
        try:
            acceptance = json.loads(acceptance_path.read_text(encoding='utf-8'))
            report_evidence['sha256'] = sha256_file(acceptance_path)
            proyecto = _validar_informe_actual(
                acceptance, feeder=feeder, dgs=dgs, metadata_path=metadata_path,
                digest=artifacts[feeder][dgs.name], source=source_evidence, carpeta=carpeta, rc=rc,
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            report_evidence['reason'] = str(exc)
            write_json_atomic(reports_dir / 'request.json', request)
            fail_n += 1
            lines.append(f'BLOQUEADO_INFORME {feeder}: sin informe válido de esta invocación; {exc}')
            continue
        report_evidence['valid'] = True
        flujo = estado_flujo(acceptance)                                       # 078:RF-1
        report_evidence['flujo'] = {k: flujo[k] for k in ('estado', 'return_code', 'motivo')}
        write_json_atomic(reports_dir / 'request.json', request)
        _publicar_informe_actual(acceptance_path, control.salida_dir)
        # Aunque termine el trabajo original, otra fuente puede estar ya activa:
        # conservar el informe en su run sin adjuntar sus resultados al nuevo espacio.
        misma_fuente = not source_evidence or ws.active_run_id == source_evidence['source_run_id']
        if not misma_fuente:
            ctx.log(f'  {feeder}: cambió la fuente activa; informe conservado sin modificar vínculos.')
        metadata = acceptance.get('feeder_metadata') or {}
        capacitor_reread = acceptance.get('capacitor_reread')
        if capacitor_reread and misma_fuente and proyecto:
            with ws.lock:
                for conversion in ws.conversions.values():
                    if conversion.get('feeder') == feeder:
                        conversion['capacitor_reread'] = capacitor_reread
                group = ws.groups.get(feeder)
                if group is not None:
                    group['capacitor_reread'] = capacitor_reread
                ws.save()
        if metadata.get('status') == 'assigned':
            ctx.log(f"  Columna Alimentador: {_cuenta(metadata.get('written', 0), 'objeto', 'objetos')} — "
                    f"{metadata.get('by_feeder', {})}")
        elif metadata.get('status') == 'failed':
            ctx.log(f"  ERROR columna Alimentador: {metadata.get('error')}")
        if proyecto and misma_fuente:
            # 015:RF-14: también si el «Caso base» no quedó verificado, para poder
            # volver a verificarlo tras corregirlo en DIgSILENT.
            _registrar_vinculo(ws, acceptance, proyecto)
            if not acceptance.get('project_binding'):
                # El guion crea el proyecto pero no adjunta vínculo cuando la importación
                # no quedó ok o la evidencia de la fuente no se verificó antes de mutar.
                # Sin este aviso, el proyecto aparece en DIgSILENT y la web lo bloquea sin
                # que nadie sepa por qué (caso CA191, 2026-10-14).
                ctx.log(f'  AVISO: {proyecto} existe en DIgSILENT pero el informe no trae '
                        'vínculo; este proyecto no se podrá calibrar desde esta web.')
            with ws.lock:
                ws.pf_projects[feeder] = proyecto
                ws.save()
            ctx.log(f'  proyecto de PowerFactory: {proyecto}')
        if rc == 0 and flujo['estado'] == FLUJO_CONVERGE and not flujo['limpio']:     # 081:RF-16
            # El flujo «convergió» con una SED sin servir: ni fallo ni «OK». Queda importado y se dice.
            sin_aceptar += 1
            lines.append(f"IMPORTADO_CON_CARGAS_SIN_SERVIR {feeder}: importado sin aceptar; {flujo['motivo']}")
        elif rc == 0 and flujo['estado'] == FLUJO_CONVERGE:
            ok_n += 1
            for texto in texto_de_resolucion({'anotaciones': flujo['correcciones']}):      # 081:RF-27
                lines.append(f'  {feeder}: {texto}')
            reducida = (f" con la demanda reducida al {float(flujo['factor_demanda']) * 100:.1f} %"
                        if flujo['factor_demanda'] is not None else '')
            lines.append(f"OK {feeder} → aceptación; flujo convergido (return_code {flujo['return_code']}){reducida}")
            if feeder in avisos_oraculo:                                       # 081:RF-58
                lines.append(f'  {feeder}: el oráculo no lo dio por bueno y DIgSILENT sí: {avisos_oraculo[feeder]}')
        elif rc == 0:
            # 078:RF-20 a RF-23: el guion termina con 0 si el flujo no calcula (015:RF-40), y esta línea
            # decía «OK … convergencia» en un proyecto sin calcular. Queda importado, no aceptado.
            sin_aceptar += 1
            prefijo = ('IMPORTADO_SIN_CONVERGENCIA' if flujo['estado'] == FLUJO_NO_CONVERGE
                       else 'IMPORTADO_SIN_DATO_DE_FLUJO')
            detalle = '; '.join([flujo['motivo'], *flujo['fallos'][:3],
                                 *([f'oráculo: {avisos_oraculo[feeder]}'] if feeder in avisos_oraculo else [])])
            lines.append(f'{prefijo} {feeder}: importado sin aceptar; {detalle}')
            for paso in flujo['historial']:                                    # 078:RF-24
                ctx.log(f'    intento {paso}')
            # 081:RF-25, RF-29: la causa, por alimentador: lo que dice DIgSILENT y lo que halló el oráculo.
            queda = flujo['queda'] or _causas_de_no_convergencia(flujo, preflight, feeder)
            sin_resolver[feeder] = queda
            for texto in texto_de_resolucion({'anotaciones': flujo['correcciones'], 'queda': queda}):
                lines.append(f'  {feeder}: {texto}')
        elif rc == 3:
            fail_n += 1
            lines.append(
                f'BLOQUEADO_DATOS {feeder}: API PowerFactory no disponible '
                '(abra PF o configure PF_PYTHON)'
            )
        else:
            fail_n += 1
            lines.append(f'BLOQUEADO_PERSISTENCIA {feeder}: código nativo {rc}')
    ctx.progress(len(jobs), len(jobs), '')
    for line in lines:
        ctx.log('  ' + line)
    ctx.log('--- Fin DIgSILENT ---')
    return {'ok': ok_n, 'failed': fail_n, 'sin_aceptar': sin_aceptar, 'requested': len(jobs),
            'missing_dgs': missing, 'lines': lines, 'preflight': preflight, 'sin_resolver': sin_resolver,
            'avisos_oraculo': avisos_oraculo,                                  # 081:RF-57
            'carpeta': asdict(destino),                                        # 081:RF-53, RF-54: también el supuesto
            'source': source_evidence, 'invocation_id': invocation_id, 'reports': reports,
            **veredicto_importacion(ok_n, fail_n, sin_aceptar)}                # 081:RF-22


# ---------------------------------------------------------------------------
# Modelos de un alimentador (cargas, SED nuevas, catálogo)
# ---------------------------------------------------------------------------


def perfil_de(ws: Workspace):
    """Perfil de empresa activo (``config/perfil_empresa.json``), o ninguno.

    Se lee en cada conversión, no al arrancar: quien crea el perfil con la web abierta no
    tiene que reiniciarla. Con la fuente de otra empresa, ninguno: su CRS, su patrón de SED de
    medición y su escala no son de esa red (055:RF-6).
    """
    from ...dominio.perfil_empresa import PerfilEmpresa, PerfilError, cargar_perfil

    if empresa_ajena(ws) is not None:
        return PerfilEmpresa()
    try:
        return cargar_perfil()
    except PerfilError as exc:
        raise UserError(f'Perfil de empresa: {exc}') from exc


def _resultado_perfil(r) -> dict[str, Any]:
    return {'errores': list(r.errores), 'desconocidas': list(r.desconocidas),
            'faltan': [{'clave': f.clave, 'funcion': f.funcion, 'si_falta': f.si_falta, 'opcional': f.opcional}
                       for f in r.faltan]}


def perfil_estado() -> dict[str, Any]:
    """086:RF-56: el perfil activo validado como «validar-perfil», para la web."""
    from ...dominio.perfil_empresa import ruta_perfil_activo
    from ...adaptadores.perfil_esquema import validar_fichero

    ruta = ruta_perfil_activo()
    return {'ruta': str(ruta), 'existe': ruta.is_file(), **_resultado_perfil(validar_fichero(None, None))}


def perfil_guardar(perfil: bytes, estructura: bytes | None = None) -> dict[str, Any]:
    """086:RF-56: el perfil de la empresa, y su estructura si la nombra, cargados desde la web.

    Se valida antes de escribir: con errores no se toca nada. Lo bueno queda en la carpeta de datos con copia del
    anterior. Programa instalado de prueba (2026-11-11): el perfil hubo que dejarlo a mano en la carpeta de datos; el
    usuario: «debe usar todos los perfiles de la empresa, todos los libros deben cargar desde la web».
    """
    import tempfile

    from ...dominio.perfil_empresa import ruta_perfil_activo
    from ...adaptadores.perfil_esquema import validar_fichero
    from ...dominio.util import publicar_duradero, write_json_atomic

    try:
        datos = json.loads(perfil.decode('utf-8-sig'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UserError(f'El perfil no es un JSON válido: {exc}') from exc
    if not isinstance(datos, dict):
        raise UserError('El perfil tiene que ser un objeto JSON.')
    nombre_estructura = datos.get('estructura')
    if nombre_estructura is not None:
        nombre_estructura = str(nombre_estructura)
        if Path(nombre_estructura).name != nombre_estructura:
            raise UserError('La estructura se nombra solo por su fichero, sin carpetas.')
    destino = ruta_perfil_activo()
    if nombre_estructura and estructura is None and not (destino.parent / nombre_estructura).is_file():
        raise UserError(f'El perfil nombra la estructura «{nombre_estructura}»: súbala junto con el perfil.')
    with tempfile.TemporaryDirectory() as tmp:
        prueba = Path(tmp) / destino.name
        prueba.write_text(json.dumps(datos, ensure_ascii=False), encoding='utf-8')
        if nombre_estructura:
            origen = estructura if estructura is not None else (destino.parent / nombre_estructura).read_bytes()
            (Path(tmp) / nombre_estructura).write_bytes(origen)
        r = validar_fichero(prueba, None)
    if r.errores:
        raise UserError('El perfil tiene errores y no se guardó: ' + '; '.join(r.errores[:10]))
    destino.parent.mkdir(parents=True, exist_ok=True)
    if nombre_estructura and estructura is not None:
        publicar_duradero(destino.parent / nombre_estructura, estructura)
    write_json_atomic(destino, datos, copia=True)
    return {'ruta': str(destino), 'existe': True, **_resultado_perfil(r)}


def perfil_info() -> dict[str, Any]:
    """El perfil activo para la interfaz; un perfil roto se informa, no tumba la página."""
    from ...dominio.perfil_empresa import PerfilError, cargar_perfil

    try:
        return {**cargar_perfil().valores(), 'error': None}
    except PerfilError as exc:
        return {'error': str(exc)}


def crs_presets() -> list[dict[str, str]]:
    """CRS sugeridos: el del perfil activo y los de ``config/perfiles``, sin repetir.

    Antes era una lista fija que empezaba por el UTM de Ica; ahora la dan los perfiles,
    y cualquier otro EPSG en metros se puede escribir a mano.
    """
    from ...dominio.perfil_empresa import PerfilError, cargar_perfil, perfil_con_nombre, perfiles_disponibles

    sugeridos: dict[str, str] = {}
    try:
        activo = cargar_perfil()
        if activo.crs_origen:
            sugeridos[activo.crs_origen] = f'Perfil activo{f" ({activo.nombre})" if activo.nombre else ""}'
    except PerfilError:
        pass
    for nombre in perfiles_disponibles():
        try:
            crs = perfil_con_nombre(nombre).crs_origen
        except PerfilError:
            continue
        if crs and crs not in sugeridos:
            sugeridos[crs] = f'Perfil {nombre}'
    return [{'code': code, 'label': label} for code, label in sugeridos.items()]


def crs_origen(ws: Workspace) -> str | None:
    """El CRS elegido en la web, el que trae la fuente o el del perfil de empresa; None si ninguno lo da (055:RF-7)."""
    de_la_fuente = _procedencia(ws).get('crs')
    return ws.options.get('source_crs') or de_la_fuente or perfil_de(ws).crs_origen


def crs_origen_exigido(ws: Workspace) -> str:
    """:func:`crs_origen`, o un error que dice cómo elegirlo (spec 002, RF-32)."""
    from ...adaptadores.geography import MENSAJE_FALTA_CRS

    crs = crs_origen(ws)
    if not crs:
        raise UserError(MENSAJE_FALTA_CRS)
    return crs


def fichas_conductores_de(ws: Workspace) -> dict[str, dict]:
    """Fichas de conductor para «Sin proyecto» (032:RF-14): el catálogo subido a la web o,
    sin él, el del proyecto; sin ninguno, vacío y el guion no cambia nada."""
    from ...aplicacion.catalog import fichas_para_pf, leer_catalogo
    from ...aplicacion.reglas import catalogo_de_fuente

    correcciones = ws.catalog_corrections()
    if not correcciones:
        ruta = catalogo_de_fuente((ws.inventory or {}).get('provenance'))    # 080:RF-49
        correcciones = leer_catalogo(ruta) if ruta else {}
    return fichas_para_pf(correcciones or {})


def _log_conductores_deducidos(ctx: JobContext, manifest: dict) -> None:
    """032:RF-4: lo único del catálogo que entra en el «Caso base», dicho como deducido."""
    for c in manifest.get('conductores_deducidos') or []:
        ctx.log(f"  Conductor deducido {c['codigo']}: la entrada no trae sus parámetros; "
                f"del catálogo {c['fuente']}, en {_cuenta(c['tramos'], 'tramo', 'tramos')}.")


def reglas_de(ws: Workspace):
    """Reglas del proyecto con la hoja elegida y las convenciones del perfil de empresa."""
    from dataclasses import replace

    from ...aplicacion.reglas import REGLAS_PROYECTO, reglas_de_perfil

    return reglas_de_perfil(perfil_de(ws), replace(REGLAS_PROYECTO, hoja=ws.options.get('hoja')))


def build_model(ws: Workspace, feeder: str, *, geography: bool | None = None, oraculo: bool = True):
    """El modelo del alimentador **con las reglas del proyecto**, igual que en el DGS.

    Las plantillas y los planes de cargas se construyen sobre él: si la plantilla
    listara trafomix o SED que el DGS ya no tiene, el plan buscaría en PowerFactory
    cargas que no existen.

    ``oraculo=False`` (111:RF-30) deja fuera solo la corrección del oráculo, que corre un flujo
    por alimentador y solo cambia la demanda de las cargas: para ver el plano basta, porque su
    vista no la lee.
    """
    require_loaded(ws)
    from ...dominio.model import build_feeder_model
    from ...aplicacion.reglas import aplicar_reglas, catalogo_de_fuente

    dataset = _dataset_for_feeder(ws, feeder)
    try:
        modelo = build_feeder_model(
            dataset, feeder, strict=False,
            include_geography=ws.options['include_geography'] if geography is None else geography,
        )
    except Exception as exc:  # noqa: BLE001 - se informa al operador
        raise UserError(f'No se pudo construir {feeder}: {exc}') from exc
    correcciones = ws.catalog_corrections()
    catalogo = catalogo_de_fuente((ws.inventory or {}).get('provenance'))    # 080:RF-49
    if not correcciones and catalogo:
        from ...aplicacion.catalog import leer_catalogo

        correcciones = leer_catalogo(catalogo)
    reglas = reglas_de(ws)
    if not oraculo:
        from dataclasses import replace

        reglas = replace(reglas, corregir_con_oraculo=False)
    aplicar_reglas(modelo, reglas, correcciones=correcciones)
    return modelo


def _dataset_for_feeder(ws: Workspace, feeder: str):
    """Use derived data only when it belongs to this active run and feeder."""
    if (
        ws.reconstructed_dataset is not None
        and ws.reconstruction_run_id == ws.loaded_run_id == ws.active_run_id
    ):
        try:
            network_id = ws.reconstructed_dataset.resolve_feeder(feeder)
        except KeyError:
            network_id = feeder
        if network_id in ws.reconstruction_selection:
            return ws.reconstructed_dataset
    return ws.dataset


# ---------------------------------------------------------------------------
# Varios alimentadores en un solo DGS
# ---------------------------------------------------------------------------


def group_selection(ws: Workspace, feeders: list[str], all_feeders: bool) -> list[str]:
    require_loaded(ws)
    from .reconstruction_service import resolve_selection

    feeders, _network_ids = resolve_selection(ws, feeders, all_feeders=all_feeders)
    if len(feeders) < 2:
        raise UserError('Para unir en un solo DGS seleccione al menos dos alimentadores.')
    # Solo los seleccionados: ver ``batch.convert_group``.
    return feeders


def estructura_resumen(ws: Workspace) -> dict:
    """Los zonales de la estructura con sus alimentadores en la entrega (022:RF-48)."""
    from ...dominio.estructura import asignar

    e, origen = _estructura_y_origen(ws)
    from dataclasses import asdict

    ajena = empresa_ajena(ws)
    destino = destino_carpeta(ws)
    # 055:RF-6: se dice en la web, para que no parezca que el perfil se aplicó.
    perfil_no_aplicado = {'perfil_no_aplicado': f'La fuente es de la empresa {ajena}: no se aplican las convenciones del '
                          f'perfil activo, y se importa en la carpeta «{destino.carpeta}» de DIgSILENT.'} if ajena else {}
    perfil_no_aplicado['carpeta_destino'] = asdict(destino)                    # 081:RF-53: dicho antes de importar
    if e is None:
        # 055:RF-4: la fuente no la trae: todos siguen convertibles uno a uno o unidos, y se dice.
        return {'origen': None, 'zonales': [], **perfil_no_aplicado,
                'aviso': 'Ni el Excel, ni el perfil, ni la fuente dan estructura: los '
                'alimentadores se convierten uno a uno o unidos.'}
    from .reconstruction_service import resolve_selection

    entrega, _ids = resolve_selection(ws, [], all_feeders=True)
    a = asignar(e, entrega)
    deducidos = [{'alimentador': f, 'set': e.set_de(f).codigo, 'zonal': e.set_de(f).zonal,
                  'regla': e.deducidos[f]} for f in sorted(a.set_de) if f in e.deducidos]
    de_set: dict[str, list[str]] = {}
    for f, s in sorted(a.set_de.items()):
        de_set.setdefault(s, []).append(f)
    return {'origen': origen, **perfil_no_aplicado, 'sin_set': a.sin_set, 'deducidos': deducidos, 'zonales': [
        {'nombre': z, 'sets': sorted(s for s in de_set if e.sets[s].zonal == z),
         'alimentadores': sorted(f for f, s in a.set_de.items() if e.sets[s].zonal == z),
         # 022:RF-82: cada SET con su rótulo y sus alimentadores, para convertirla sola.
         'sets_detalle': [{'codigo': s, 'rotulo': e.sets[s].rotulo, 'alimentadores': de_set[s]}
                          for s in sorted(de_set) if e.sets[s].zonal == z]}
        for z in a.zonales]}


def sistema_seleccion(ws: Workspace, zonales: list[str],
                      sets: list[str] | None = None) -> tuple[list[str], str, object]:
    """Los alimentadores de la entrega de los zonales o las SET elegidos (o de todos), el
    nombre del DGS y la estructura (022:RF-47 a RF-49, RF-82)."""
    from ...dominio.estructura import asignar, clave

    require_loaded(ws)
    e = estructura_del_espacio(ws)
    if e is None:
        raise UserError('La conversión por sistema eléctrico necesita la estructura de la empresa: '
                        'súbala en Excel en el paso de demanda o póngala en el perfil.')
    todos = group_selection(ws, [], True)
    a = asignar(e, todos)
    pedidos = [z for z in zonales if z]
    desconocidos = [z for z in pedidos if z not in e.zonales]
    if desconocidos:
        raise UserError(f"{plural(len(desconocidos), 'Zonal que no está', 'Zonales que no están')} en la estructura: {', '.join(desconocidos)}.")
    pedidas = [clave(s) for s in sets or () if clave(s)]
    desconocidas = [s for s in pedidas if s not in e.sets]
    if desconocidas:
        raise UserError(f"SET que no están en la estructura: {', '.join(desconocidas)}.")
    por_nombre = {f.upper(): f for f in todos}
    if pedidas:
        # RF-82: una SET (o varias) sola, con su red y sus barras, como en su sistema.
        elegidos = [por_nombre[f] for f, s in a.set_de.items() if s in pedidas]
        alcance = pedidas
    elif pedidos:
        elegidos = [por_nombre[f] for f, s in a.set_de.items() if e.sets[s].zonal in pedidos]
        alcance = pedidos
    else:
        elegidos = list(todos)                                       # RF-48: también «Sin SET»
        alcance = []
    if not elegidos:
        raise UserError('Ningún alimentador de la entrega es de ' + ', '.join(alcance) + '.')
    if pedidas:
        zonal = {e.sets[s].zonal for s in pedidas}
        base = '_'.join(sorted(zonal)) + '_' + '_'.join(pedidas)
    else:
        base = '_'.join(pedidos) if pedidos else 'ELECTRICO'
    nombre = nombre_seguro('SISTEMA_' + base, maximo=60)
    return sorted(elegidos), nombre.upper(), e


def group_name(nombre: str, feeders: list[str]) -> str:
    base = (nombre or '').strip() or '_'.join(feeders[:4]) + ('_ETC' if len(feeders) > 4 else '')
    return nombre_seguro(base, maximo=60)


@_con_custodia_de_conversion
def convert_group(
    ws: Workspace,
    ctx: JobContext,
    feeders: list[str],
    nombre: str,
    *,
    requested_feeders: list[str] | None = None,
    estructura=None,
    tipo: str = 'unida',
    reconstruir: dict | None = None,
    _source: _FuenteDeConversion | None = None,
) -> dict:
    import time

    from ...aplicacion.batch import convert_group as convertir_grupo
    from ...aplicacion.batch import load_aliases
    from ...aplicacion.reglas import catalogo_de_fuente
    from .reconstruction_service import (
        matching_reconstruction,
        reconstruct_selection,
        reconstruction_evidence,
        resolve_selection,
    )

    snapshot = _source.snapshot
    selected, network_ids = resolve_selection(ws, feeders, all_feeders=False)
    ready_without_reconstruction = all(
        (ws.feeder_readiness.get(network_id) or {}).get('status')
        in {'CONVERSION_READY', 'READY_ORIGINAL'}
        for network_id in network_ids
    )
    if not ready_without_reconstruction and not matching_reconstruction(ws, network_ids):
        ctx.log('La red unida contiene datos incompletos: se reconstruye el lote completo.')
        reconstruct_selection(ws, selected, all_feeders=False)
    use_reconstruction = matching_reconstruction(ws, network_ids)
    dataset = ws.reconstructed_dataset if use_reconstruction else ws.dataset
    reconstruction = reconstruction_evidence(ws) if use_reconstruction else None
    opts = dict(ws.options)
    ctx.log(f'--- Red unida {nombre}: {", ".join(feeders)} ---')

    def on_progress(network_id: str, index: int, total: int) -> None:
        name = feeder_short_name(network_id)
        ctx.progress(index, total, name)
        ctx.log(f'[{index}/{total}] {name}…')

    corrections = ws.catalog_corrections()
    catalog_identity = (ws.catalog_file, ws.catalog_sha256)
    output_dir = snapshot.root / 'salida'
    man = convertir_grupo(
        dataset, selected, output_dir, name=nombre,
        aliases=load_aliases(snapshot.path_for('aliases') or None),
        strict=bool(opts['strict']),
        # Las mismas opciones que un lote suelto: antes la red unida solo recibía
        # «strict» y salía siempre georreferenciada, sin Excel, sin TSV y sin mapa.
        include_geography=bool(opts['include_geography']),
        export_xlsx=bool(opts['export_xlsx']),
        export_tsv=bool(opts['export_tsv']),
        write_preview=bool(opts['write_preview']),
        source_crs=crs_origen(ws),
        target_crs=opts['target_crs'] or 'EPSG:4326',
        perfil=perfil_de(ws),
        catalog_corrections=corrections or None,
        reglas=reglas_de(ws),
        catalogo=None if use_reconstruction else catalogo_de_fuente((ws.inventory or {}).get('provenance')),
        on_progress=on_progress, cancel=ctx.cancel, estructura=estructura,
        reconstruir=reconstruir,                                       # 022:RF-61
    )
    man['source_read_receipt'] = _source.receipt()
    man['catalog_sha256'] = catalog_identity[1]
    for linea in _informe_por_set(man.get('estructura')):            # 022:RF-25, RF-34
        ctx.log(linea)
    source = {
        'source_run_id': snapshot.run_id,
        'source_mode': snapshot.mode,
        'source_fingerprint': snapshot.fingerprint,
    }
    man.update(source)
    if reconstruction is not None:
        man['reconstruction'] = reconstruction
    ctx.log(man.get('entrada') or '')
    _log_conductores_deducidos(ctx, man)
    if man.get('union'):
        ctx.log(man['union'])
    for alim, inf in (man.get('reglas_por_alimentador') or {}).items():
        t = (inf.get('trafomix') or {}).get('excluidos', 0)
        pu = (inf.get('puentes') or {}).get('tramos', 0)
        # 032:RF-5: el «Caso base» no lleva propuestas de SED; van a «Sin proyecto».
        ctx.log(f'  {alim}: puentes fundidos {pu}, trafomix excluidos {t}')
    if man.get('de_energised_nodes'):
        ctx.log(f"AVISO: {len(man['de_energised_nodes'])} barras sin camino a ninguna fuente: "
                'quedan en el DGS fuera de servicio.')
    if man['status'] == 'ok':
        hoja = man.get('hoja') or {}
        ctx.log(f"OK {nombre}.dgs — {man['counts'].get('dgs_lines', '?')} líneas; "
                f"hoja {hoja.get('formato')} {hoja.get('orientacion')}; "
                f"completitud: {'OK' if not man['completitud']['fallos'] else man['completitud']['fallos']}")
    else:
        ctx.log(f"BLOQUEADO_DATOS {nombre}: {man.get('error')}")
    def publish():
        metadata_path = man.get('feeder_metadata')
        if metadata_path and Path(metadata_path).is_file():
            metadata = json.loads(Path(metadata_path).read_text(encoding='utf-8'))
            metadata.update(source)
            if reconstruction is not None:
                metadata['reconstruction'] = reconstruction
            write_json_atomic(Path(metadata_path), metadata)
        write_json_atomic(output_dir / f'{nombre}_manifest.json', man)
        _source.validate()
        owner = _source.owner
        owner.groups[nombre] = {k: man.get(k) for k in (
            'name', 'feeders', 'status', 'error', 'dgs', 'feeder_metadata',
            'hoja', 'ties', 'completitud', 'source_run_id', 'source_mode',
            'source_fingerprint', 'reconstruction')}
        owner.groups[nombre]['preview_html'] = _rel(ws, man.get('preview_html'))
        owner.groups[nombre]['xlsx'] = _rel(ws, man.get('xlsx'))
        owner.groups[nombre]['requested_feeders'] = list(requested_feeders or feeders)
        owner.groups[nombre]['converted_at'] = time.time() if man['status'] == 'ok' else None
        # 022:RF-49, RF-51: «sistema» (por sistema eléctrico) o «unida» (dos o más).
        owner.groups[nombre]['tipo'] = tipo
        owner.save()
    _source.publish(publish)
    return {'group': nombre, 'status': man['status'], 'error': man.get('error'),
            'dgs': f'{nombre}.dgs' if man['status'] == 'ok' else None,
            'feeder_metadata': f'{nombre}_feeder_metadata.json' if man['status'] == 'ok' else None,
            'feeders': feeders, 'completitud': man.get('completitud'),
            'hoja': man.get('hoja'), 'manifest': f'{nombre}_manifest.json',
            'reconstruction': reconstruction}


# ---------------------------------------------------------------------------
# Cargas en varios alimentadores de un proyecto de PowerFactory
# ---------------------------------------------------------------------------


def pf_projects(ws: Workspace, ctx: JobContext) -> dict:
    """Proyectos de la carpeta de importación de PowerFactory y sus alimentadores (spec 005)."""
    from .jobs import TIEMPO_AGOTADO

    carpeta = carpeta_de(ws)
    pf_dir, interpreter = _require_pf()
    out = ws.out_dir / 'pf_proyectos.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.unlink(missing_ok=True)
    for intento in (1, 2):
        rc = ctx.run_process(
            [str(interpreter), str(_script('pf_proyectos.py')), '--output-json', str(out),
             '--carpeta', carpeta],
            env=pf_subprocess_env(pf_dir), cwd=str(project_root()),
            limite_arranque_s=LIMITE_ARRANQUE_PF_S,
        )
        if rc != TIEMPO_AGOTADO or intento == 2:
            break
        # 019:RF-18: con el límite pedido aquí, ``run_process`` no reintenta solo como con
        # los demás guiones. 2026-10-19: tras importar CA191_PE194, el servidor que arrancó
        # 11 s después no conectó en 180 s; el siguiente conectó en 20 s.
        ctx.log('Se reintenta una vez: DIgSILENT a veces no entrega el usuario a la primera.')
        ctx.check_cancel()
    if rc == TIEMPO_AGOTADO:
        raise UserError(
            f'PowerFactory no responde: en {LIMITE_ARRANQUE_PF_S:g} s no entregó el usuario '
            'de DIgSILENT. Los guiones de sesiones anteriores ya se cerraron solos (ver '
            'el Registro); si sigue igual, cierre la ventana de PowerFactory si está '
            'abierta o compruebe la licencia, y vuelva a leer los proyectos.')
    if rc == 3:
        raise sin_conexion_digsilent()
    if rc != 0 or not out.is_file():
        raise UserError(f'No se pudieron leer los proyectos de PowerFactory (código {rc}).')
    result = json.loads(out.read_text(encoding='utf-8'))
    if result.get('aviso'):
        ctx.log(f"AVISO: {result['aviso']}")
    with ws.lock:
        ws.pf_inventory = result
        ws.save()
    estado_vinculos(ws, result.get('projects') or [])
    return result


# Causas que se resuelven usando la ejecución fuente con la que se aceptó (018:RF-9).
_CAUSAS_DE_FUENTE = ('PROJECT_BINDING_NO_ACTIVE_SOURCE', 'PROJECT_BINDING_SOURCE_MISMATCH')


def estado_vinculos(ws: Workspace, projects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Añade a cada proyecto leído su vínculo, la causa del bloqueo y sus avisos.

    Se calcula con lo ya leído de DIgSILENT, sin volver a abrirlo: al usar la fuente del
    vínculo (018:RF-10) cambia la fuente activa, no el proyecto.
    """
    from ...adaptadores.powerfactory_binding import (
        ProjectBindingError, project_binding_warnings, require_project_binding,
        vinculo_guardado,
    )

    for project in projects:
        path = str(project.get('path') or project.get('name') or '')
        project['binding'] = None
        project['binding_fuente_disponible'] = False
        try:
            project['binding'] = vinculo_guardado(ws, path)
            require_project_binding(ws, path, project.get('feeders') or [])
        except ProjectBindingError as exc:
            # El código va aparte para que la web explique la causa sin parsear el texto.
            project['binding_blocked_code'] = exc.code
            project['binding_blocked_reason'] = str(exc)
            project['binding_warnings'] = []
            if exc.code in _CAUSAS_DE_FUENTE and project['binding']:
                project['binding_fuente_disponible'] = (
                    _ejecucion_del_vinculo(ws, project['binding']) is not None)
        else:
            project['binding_blocked_code'] = None
            project['binding_blocked_reason'] = None
            project['binding_warnings'] = project_binding_warnings(
                ws, path, project.get('feeders') or [],
            )
    return projects


def _ejecucion_del_vinculo(ws: Workspace, binding: dict[str, Any]) -> Path | None:
    """Carpeta de la ejecución fuente del vínculo, en este espacio o en otro (018:RF-9).

    Solo vale si su manifiesto tiene el modo y la huella del vínculo: el identificador solo
    nombra la carpeta, la huella demuestra que es la misma fuente. Se mira una carpeta por
    espacio de trabajo, nunca un recorrido de todas las ejecuciones.
    """
    from .source_runs import valid_run_id

    run_id = str(binding.get('source_run_id') or '')
    if not valid_run_id(run_id):
        return None
    candidatas = [ws.root / 'runs' / run_id]
    if ws.root.parent.is_dir():
        candidatas += [c / 'runs' / run_id for c in sorted(ws.root.parent.iterdir())
                       if c != ws.root and c.is_dir()]
    for carpeta in candidatas:
        try:
            manifiesto = json.loads((carpeta / 'source_manifest.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (isinstance(manifiesto, dict) and manifiesto.get('run_id') == run_id
                and manifiesto.get('mode') == binding.get('source_mode')
                and manifiesto.get('fingerprint') == binding.get('source_fingerprint')):
            return carpeta
    return None


def _espacio_que_acepto(ws: Workspace, project: str, run_id: str) -> Path | None:
    """Otro espacio que trabajó el proyecto con esa ejecución: de él sale el contexto.

    No basta con el de la carpeta copiada: al repetir el uso, la ejecución ya es la propia
    y la calibración o los libros de demanda se buscarían en el mismo espacio que no los
    tiene. Si varios lo tienen, el modificado más tarde.
    """
    mejor: tuple[float, Path] | None = None
    if not ws.root.parent.is_dir():
        return None
    for carpeta in ws.root.parent.iterdir():
        meta = carpeta / 'workspace.json'
        if carpeta == ws.root or not meta.is_file():
            continue
        try:
            datos = json.loads(meta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        vinculo = (datos.get('pf_project_bindings') or {}).get(project) or {}
        if vinculo.get('source_run_id') == run_id:
            cuando = meta.stat().st_mtime
            if mejor is None or cuando > mejor[0]:
                mejor = (cuando, carpeta)
    return mejor[1] if mejor else None


def adoptar_fuente_del_vinculo(ws: Workspace, project: str) -> dict[str, Any]:
    """Hace activa en el espacio la ejecución fuente con la que se aceptó el proyecto.

    Spec 018, RF-10. Caso real (CA191, 2026-10-15): el navegador abrió un espacio nuevo,
    sin fuente, y el proyecto quedó bloqueado aunque su ejecución seguía en disco en el
    espacio que lo aceptó y su «Caso base» estaba verificado. Se copia la ejecución (es
    inmutable; copiar, y no enlazar, evita que una reescritura en el origen cambie esta),
    y con ella la última calibración del proyecto, los DGS unidos de esa ejecución y, si el
    espacio no tiene ninguno, los libros de demanda medida: viven en el espacio y no en la
    ejecución, y sin ellos el paso 2 volvía a pedirlos. Las entradas no se tocan.
    """
    import shutil

    from ...adaptadores.powerfactory_binding import ProjectBindingError, vinculo_guardado

    project = str(project or '').strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    try:
        binding = vinculo_guardado(ws, project)
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    if not binding:
        raise UserError(f'PROJECT_BINDING_MISSING: el proyecto {project!r} no tiene aceptación '
                        'registrada en ningún espacio de trabajo.')
    origen = _ejecucion_del_vinculo(ws, binding)
    run_id = str(binding.get('source_run_id') or '')
    if origen is None:
        raise UserError(
            f'PROJECT_BINDING_SOURCE_UNAVAILABLE: la ejecución {run_id!r} con la que se aceptó '
            f'{project!r} ya no está en disco, o su manifiesto no es el de la aceptación. '
            'Cargue y convierta la misma fuente con las mismas opciones.')
    destino = ws.root / 'runs' / run_id
    if origen != destino:
        tmp = destino.with_name(destino.name + '.copia')
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(origen, tmp)
        shutil.rmtree(destino, ignore_errors=True)
        tmp.replace(destino)
    espacio_origen = _espacio_que_acepto(ws, project, run_id) or origen.parent.parent
    calibracion = None
    grupos: dict[str, dict[str, Any]] = {}
    demanda: dict[str, Any] = {}
    if espacio_origen != ws.root:
        try:
            # 086:RF-6: sus rutas enteras; guardadas son relativas a su espacio.
            datos = leer_metadatos_espacio(espacio_origen)
        except (OSError, ValueError):
            datos = {}
        calibracion = (datos.get('calibraciones') or {}).get(project)
        demanda = {tipo: meta for tipo, meta in (datos.get('demanda') or {}).items()
                   if isinstance(meta, dict) and Path(str(meta.get('path') or '')).exists()}
        for nombre, grupo in (datos.get('groups') or {}).items():
            if not isinstance(grupo, dict) or run_id not in str(grupo.get('dgs') or ''):
                continue
            grupos[nombre] = {
                k: (v.replace(str(origen), str(destino))
                    if k in ('dgs', 'feeder_metadata') and isinstance(v, str) else v)
                for k, v in grupo.items()
            }
    with ws.lock:
        if ws.loaded_run_id and ws.loaded_run_id != run_id:
            if ws.dataset is not None and ws.loaded_source_fingerprint and (
                    ws.loaded_source_fingerprint == binding.get('source_fingerprint')):
                # 018:RF-23: la misma fuente cargada otra vez (otra ejecución, la misma huella) es la red del vínculo: se
                # queda. Chincha, 2026-12-04: tras reiniciar la web, cargar creaba la ejecución 13:22, adoptar la de 10:25
                # la descartaba y el plan tomaba los kVA de todo el sistema: PE104 «cabía» con 179 742 kVA.
                ws.loaded_run_id = run_id
            else:
                # La red en memoria es de otra ejecución: dejarla haría creer que está cargada.
                ws.invalidate()
        ws.active_run_id = run_id
        if calibracion and project not in ws.calibraciones:
            ws.calibraciones[project] = calibracion
        for nombre, grupo in grupos.items():
            ws.groups.setdefault(nombre, grupo)
        if not ws.demanda and demanda:
            ws.demanda = demanda
        ws.save()
    inventario = pf_proyectos_guardados(ws)
    inventario['fuente_adoptada'] = {'project': project, 'source_run_id': run_id,
                                     'copiada_de': espacio_origen.name}
    return inventario


def pf_proyectos_guardados(ws: Workspace) -> dict[str, Any]:
    """Última lista de proyectos leída de la carpeta, con el vínculo recalculado (018:RF-13).

    Los trabajos viven en memoria: tras reiniciar la web la pestaña perdía la lista, y
    volver a leerla abre DIgSILENT y cada proyecto (231 s con 32 proyectos, 2026-10-15).
    La carpeta de DIgSILENT es común a los espacios: manda la lectura más reciente, sea de
    este espacio o de otro. Con la propia del 8 de noviembre, el espacio ofrecía
    20261105-124711_CSG_TXT_CA191_CHN192, ya borrado al importar la versión del día 9, y el
    ajuste fallaba con «no existe el proyecto» (2026-11-13).
    """
    otra = _lectura_mas_reciente_de_la_carpeta(ws)
    propia = ws.pf_inventory or {}
    if otra and (not propia.get('projects')
                 or _cuando_se_leyo(otra[1], otra[0]) > _cuando_se_leyo(propia, _mtime(ws.root / 'workspace.json'))):
        with ws.lock:
            ws.pf_inventory = otra[1]
            ws.save()
    inventario = dict(ws.pf_inventory or {})
    inventario['projects'] = estado_vinculos(
        ws, [dict(p) for p in inventario.get('projects') or []])
    return inventario


def _mtime(ruta: Path) -> float:
    try:
        return ruta.stat().st_mtime
    except OSError:
        return 0.0


def _cuando_se_leyo(inventario: dict, respaldo: float = 0.0) -> float:
    """Cuándo se leyó una lista de proyectos: su relectura más reciente, o la fecha del espacio."""
    return max((float(p.get('native_reread_at') or 0) for p in inventario.get('projects') or []),
               default=0.0) or respaldo


def _lecturas_de_la_carpeta(ws: Workspace, carpeta: str | None = None) -> list[tuple[float, dict[str, Any], bool]]:
    """Las listas de proyectos de una carpeta de DIgSILENT (la del espacio si no se dice), de todos los espacios:
    ``(cuándo, lista, propia)``. La de otra carpeta nunca cuenta."""
    if carpeta is None:
        try:
            carpeta = carpeta_de(ws)
        except UserError:
            return []
    out: list[tuple[float, dict[str, Any], bool]] = []
    propia = getattr(ws, 'pf_inventory', None) or {}
    if propia.get('projects') and propia.get('folder') in (None, carpeta):
        out.append((_cuando_se_leyo(propia, _mtime(ws.root / 'workspace.json')), propia, True))
    if not ws.root.parent.is_dir():
        return out
    for otra in ws.root.parent.iterdir():
        meta = otra / 'workspace.json'
        if otra == ws.root or not meta.is_file():
            continue
        try:
            inventario = json.loads(meta.read_text(encoding='utf-8')).get('pf_inventory') or {}
        except (OSError, ValueError, AttributeError):
            continue
        if inventario.get('folder') != carpeta or not inventario.get('projects'):
            continue
        out.append((_cuando_se_leyo(inventario, _mtime(meta)), inventario, False))
    return out


def _lectura_mas_reciente_de_la_carpeta(ws: Workspace) -> tuple[float, dict[str, Any]] | None:
    """La lectura de proyectos más reciente de otro espacio, de la misma carpeta de DIgSILENT, con su fecha."""
    otras = [(c, inv) for c, inv, propia in _lecturas_de_la_carpeta(ws) if not propia]
    return max(otras, key=lambda x: x[0]) if otras else None


def _nombres_de(inventario: dict) -> set[str]:
    return {str(x) for p in inventario.get('projects') or [] for x in (p.get('path'), p.get('name')) if x}


def proyecto_desaparecido(ws: Workspace, project: str) -> str | None:
    """El motivo si ``project`` ya no está en DIgSILENT según las lecturas de su carpeta (018:RF-13), o ``None``.

    Solo cuenta como desaparecido el que estaba en una lectura anterior y falta en la más reciente: uno recién
    importado, que aún no sale en ninguna, no se bloquea. Se propone el de sus mismos alimentadores por lo que
    lleva, no por el nombre: los proyectos de DIgSILENT pueden llamarse de cualquier forma (usuario, 2026-11-13).
    """
    project = str(project or '').strip()
    if not project:
        return None
    try:
        carpeta = carpeta_de(ws, project)                                       # la del vínculo, 081:RF-54
    except UserError:
        return None
    # Solo lecturas con su fecha de relectura: sin fecha no se sabe cuál es posterior, y no se rechaza (018:RF-19).
    lecturas = [(c, inv, propia) for _, inv, propia in _lecturas_de_la_carpeta(ws, carpeta)
                if (c := _cuando_se_leyo(inv)) > 0]
    if not lecturas:
        return None
    cuando, ultima, _ = max(lecturas, key=lambda x: x[0])
    if project in _nombres_de(ultima):
        return None
    visto = [(c, inv) for c, inv, _ in lecturas if project in _nombres_de(inv)]
    if not visto or max(c for c, _ in visto) >= cuando:
        return None
    _, donde = max(visto, key=lambda x: x[0])
    suyos = {str(f) for p in donde.get('projects') or [] if project in (p.get('path'), p.get('name'))
             for f in p.get('feeders') or []}
    # Primero los que llevan justo esos alimentadores; un sistema entero que también los trae, después.
    candidatos = [str(p.get('path') or p.get('name')) for p in sorted(
        ultima.get('projects') or [], key=lambda p: (len({str(f) for f in p.get('feeders') or []} - suyos),
                                                     str(p.get('path') or p.get('name'))))
                  if suyos and suyos <= {str(f) for f in p.get('feeders') or []}]
    fecha = datetime.fromtimestamp(cuando).strftime('%Y-%m-%d %H:%M') if cuando > 1e9 else 'la última'
    texto = (f'El proyecto {project} ya no está en la carpeta «{ultima.get("folder")}» de DIgSILENT: la lectura '
             f'de {fecha} no lo trae (se borró o se reemplazó al importar otra versión).')
    if candidatos:
        texto += (f' Con sus alimentadores ({", ".join(sorted(suyos))}) está: {", ".join(candidatos)}. '
                  'Elíjalo en el paso 1.')
    else:
        texto += ' Vuelva a leer los proyectos en el paso 1 y elija el vigente.'
    return texto


def _economia_del_lote(economia: dict | None):
    """``{'costos': {...}, 'tec': {...}}`` → (CostosUnitarios, ParametrosTec) validados."""
    from ...dominio.economia import CostosUnitarios, EconomiaError, ParametrosTec

    if not economia:
        return None, None
    try:
        costos = CostosUnitarios(**(economia.get('costos') or {}))
        costos.validar()
        tec = ParametrosTec(**economia['tec']) if economia.get('tec') else None
        if tec is not None:
            tec.validar()
    except (TypeError, KeyError) as exc:
        raise UserError(f'Datos económicos incompletos o con campos desconocidos: {exc}') from exc
    except EconomiaError as exc:
        raise UserError(str(exc)) from exc
    return costos, tec


def _ruta_sed_medidas(ws: Workspace, project: str) -> Path:
    return ws.root / 'demandas_en_bloque' / f'{nombre_seguro(project.strip())}.json'


def _guardar_sed_medidas(ws: Workspace, project: str, demandas: list[dict]) -> None:
    """Las demandas medidas por SED de «3.1 Demandas en bloque», para la calibración (041:RF-9).

    El libro se sube para cada envío y se borra; la calibración las necesita después: las SED
    con su medida entran fijas, como las de la tabla cruzada, y solo las demás se escalan con
    el reparto probabilístico (usuario, 2026-10-31: «en algún momento se cargará un archivo de
    todas las SED escaladas con sus mediciones reales, donde deberán ser fijas como las tablas
    cruzadas»; «es 3.1 demanda en bloque»). El último libro del proyecto reemplaza al anterior.
    """
    _ruta_sed_medidas(ws, project).parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(_ruta_sed_medidas(ws, project), {
        'project': project.strip(), 'guardado': time.strftime('%Y-%m-%d %H:%M:%S'),
        'demandas': [{k: d.get(k) for k in ('sed', 'hoja', 'kw', 'kvar')} for d in demandas]})


def sed_medidas_de(ws: Workspace, project: str, sed_del_alimentador) -> list[dict]:
    """Las SED de un alimentador con su demanda medida en 3.1 (041:RF-9), por su código."""
    from ...aplicacion.demanda_medida import clave_codigo

    ruta = _ruta_sed_medidas(ws, project)
    if not ruta.is_file():
        return []
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    suyas = {clave_codigo(str(s)) for s in sed_del_alimentador}
    return [d for d in datos.get('demandas') or []
            if clave_codigo(str(d.get('sed') or '')) in suyas and d.get('kw') is not None]


def cargas_plantilla(ws: Workspace, tipo: str, fmt: str) -> Path:
    """Plantilla **vacía** de demandas o de cargas nuevas: sin modelo ni entradas (RF-1)."""
    from ...aplicacion.cargas_pf import escribir_plantilla

    nombre = {'demandas': 'demandas', 'nuevas': 'cargas_nuevas'}[tipo]
    return escribir_plantilla(tipo, ws.out_dir / 'plantillas' / f'{nombre}.{fmt}')


def base_del_ajuste(ajuste: dict, project: str) -> dict:
    """La base de las cargas desde el resultado de un ajuste aplicado (spec 007, RF-1, RF-37).

    ``ajuste`` es el ``result`` del trabajo ``ajuste_aplicar``. Cada alimentador ajustado
    aporta su variación; el que falló o no se empezó queda fuera, con su motivo. La
    demanda que el ajuste dejó en cada SED va en ``sed``, para decir qué SED calibradas
    cambia el libro de demandas (RF-21).
    """
    if (ajuste.get('project') or '').strip() != project.strip():
        raise UserError(f"El ajuste es de {ajuste.get('project')!r}, no de {project!r}: "
                        'elija el mismo proyecto o quite la base.')
    informes = ajuste.get('informes') or ([ajuste['informe']] if ajuste.get('informe') else [])
    base = {'variaciones': [], 'feeders': [], 'ajustes': [], 'sed': {}, 'excluidos': []}
    for inf in informes:
        feeder = inf.get('feeder') or ''
        if inf.get('no_empezado'):
            base['excluidos'].append({'feeder': feeder, 'motivo': 'su ajuste no se empezó (cancelado)'})
            continue
        if inf.get('error') or inf.get('calibracion_revertida'):
            base['excluidos'].append({'feeder': feeder, 'motivo': inf.get('error')
                                      or 'su calibración no superó la relectura y se revirtió'})
            continue
        # 015:RF-26: la calibración está en el escenario de «Sin proyecto»; un ajuste de
        # antes de la spec 015 aún trae su variación, que se sigue nombrando.
        if inf.get('variacion'):
            base['variaciones'].append(inf['variacion'])
        base['feeders'].append(feeder)
        base['ajustes'].append({k: inf.get(k) for k in ('feeder', 'variacion', 'cuadrado', 'desvio',
                                                        'cabecera', 'objetivo', 'motivo')})
        for x in inf.get('sed') or []:
            despues = x.get('despues') or {}
            base['sed'][x['sed']] = {'kw': despues.get('kw'), 'kvar': despues.get('kvar'), 'feeder': feeder}
    if not base['feeders']:
        raise UserError('Ningún alimentador del ajuste quedó calibrado: no hay base. Quite la '
                        'base o vuelva a ajustar.')
    # 025:RF-37: las cargas van a los casos del año de su calibración («Sin proyecto 2025»
    # → 2025); la de los casos sin año, a los de siempre.
    import re

    anios = {int(m.group(1)) for inf in informes
             if (m := re.search(r'\s(\d{4})$', str(inf.get('caso') or '')))
             and (inf.get('feeder') or '') in base['feeders']}
    if len(anios) > 1:
        raise UserError('El ajuste base tiene calibraciones de años distintos: '
                        + ', '.join(map(str, sorted(anios))) + '.')
    base['anio_casos'] = next(iter(anios), None)
    return base


def cargas_plan(
    ws: Workspace, project: str, feeders: list[str],
    demandas_file: Path | None, nuevas_file: Path | None,
    nueva: dict | None = None, economia: dict | None = None,
    ajuste: dict | None = None, minima_m: float | None = None,
) -> dict:
    """Valida los libros y guarda el plan para ``tools/cargas_pf.py`` (spec 004).

    No mira las entradas del espacio: qué SED coincide y dónde se conecta cada carga
    nueva lo decide el guion en el proyecto de DIgSILENT (RF-1). Una fila con error se
    informa y no impide aplicar las demás. ``nueva`` es la carga del formulario: pasa por
    el mismo lector que el libro, para que no haya dos definiciones de «fila válida».
    """
    from dataclasses import asdict

    from ...aplicacion.cargas_pf import Lectura, armar_plan, leer_demandas, leer_hoja_nuevas, leer_nuevas, repetidas_del_libro
    from ...adaptadores.loads import LoadTemplateError

    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    action_context = native_action_context(ws, project, feeders, 'cargas')
    costos, tec = _economia_del_lote(economia)
    crs = crs_origen(ws) or ''
    base = base_del_ajuste(ajuste, project) if ajuste is not None else None
    try:
        demandas = leer_demandas(demandas_file) if demandas_file is not None else None
        # 004:RF-70: el FP del perfil para las cargas nuevas que solo traen kW; sin perfil, ninguno.
        from ...dominio.perfil_empresa import datos_perfil as _datos_perfil

        fp_perfil = (_datos_perfil().get('calibracion') or {}).get('factor_potencia_cargas')
        fp_perfil = float(fp_perfil) if isinstance(fp_perfil, (int, float)) else None
        nuevas = (leer_nuevas(nuevas_file, source_crs=crs, fp_por_defecto=fp_perfil)
                  if nuevas_file is not None else None)
        if nueva:
            nuevas = nuevas or Lectura()
            filas, errores = leer_hoja_nuevas(list(nueva), [list(nueva.values())], 'formulario',
                                              source_crs=crs, avisos=nuevas.avisos, fp_por_defecto=fp_perfil)
            # Spec 008, RF-24: primero la carga sola y después las del libro, el orden
            # del trabajo; con la misma SED en los dos, se crea la del formulario.
            nuevas.filas = filas + nuevas.filas
            nuevas.errores += errores
        if tec is not None and not (nuevas and nuevas.filas):
            raise UserError('La evaluación técnico-económica valora las cargas nuevas: '
                            'suba también el libro de cargas nuevas o use el formulario.')
        plan = armar_plan(
            project=project, feeders=feeders, demandas=demandas, nuevas=nuevas,
            costos=asdict(costos) if costos is not None else None,
            tec=None if tec is None else {'parametros': tec.to_dict(), 'comtececo': tec.a_comtececo()},
            carpeta=carpeta_de(ws, project), base=base, minima_m=minima_m,
        )
        plan['native_action_context'] = action_context
        # 004:RF-72 a RF-74: antes de ir a DIgSILENT, cada punto frente a la zona de su alimentador. SE0001 (PA297,
        # 2026-11-12) llegó con un dígito de menos en Y, se conectó con una línea de miles de km y no convergió.
        _verificar_ubicaciones_del_plan(ws, plan, crs)
        # 099:RF-8: lo repetido no va a DIgSILENT; de las repetidas solo viaja
        # lo necesario para borrar la variación que se les creó antes. Usuario (2026-11-07): «no debe ir a
        # DIgSILENT lo duplicado; eso debe bloquearse al momento de cargarlo».
        repetidas = repetidas_del_libro(plan['nuevas'], feeders)
        apartadas = {r['sed'] for r in repetidas}
        plan['repetidas_del_libro'] = [{**f, 'cuenta': next(r['cuenta'] for r in repetidas if r['sed'] == f['sed'])}
                                       for f in plan['nuevas'] if f['sed'] in apartadas]
        plan['nuevas'] = [f for f in plan['nuevas'] if f['sed'] not in apartadas]
        plan['repetidas'] = repetidas
        plan['aplicable'] = bool(plan['demandas'] or plan['nuevas'] or plan['repetidas_del_libro'])
        # 040:RF-5: las fichas del perfil para proponer el transformador de la SED de una
        # ampliación, las mismas que la calibración (020:RF-31).
        from ...adaptadores.digital_twin.integration import limites_combinados, normas_de
        from ...dominio.perfil_empresa import datos_perfil, estructura_empresa, seccion_transformadores_sed

        plan['transformadores_sed'] = seccion_transformadores_sed(datos_perfil())        # 020:RF-63
        # Aclaración de 004:RF-68: el transformador de una carga nueva, a la tensión mínima de sus normas.
        limites = limites_combinados(datos_perfil(), normas_de(estructura_empresa(), feeders))
        if limites is not None:
            plan['tension_min_pu'] = limites.tension_min_pu
        # 025:RF-36, RF-37: en los casos del año de la calibración base.
        plan['anio_casos'] = (base or {}).get('anio_casos')
        # 015:RF-17: «Sin» y «Con proyecto» solo se crean con el «Caso base» verificado.
        from ...adaptadores.powerfactory_binding import caso_base_verificado

        plan['caso_base_sin_verificar'] = caso_base_verificado(ws, project, feeders)
    except LoadTemplateError as exc:
        raise UserError(str(exc)) from exc
    if plan['demandas']:
        _guardar_sed_medidas(ws, project, plan['demandas'])                      # 041:RF-9
    token = uuid.uuid4().hex[:12]
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    path = ws.plans_dir / f'cargas_pf_{token}.json'
    write_json_atomic(path, plan)                                     # 001:RF-5 (H14)
    resumen = {
        'token': token, 'kind': 'cargas_pf', 'project': plan['project'],
        'folder': plan['folder'], 'feeders': plan['feeders'], 'variacion': plan['variacion'],
        'demandas': plan['demandas'][:500], 'nuevas': plan['nuevas'][:500],
        'n_demandas': len(plan['demandas']), 'n_nuevas': len(plan['nuevas']),
        'row_errors': plan['row_errors'], 'omitidas_por_el_operador': plan['omitidas_por_el_operador'],
        'sin_datos': plan['sin_datos'], 'applicable': plan['aplicable'],
        'tec': plan['tec']['parametros'] if plan['tec'] else None,
        'base': plan['base'], 'avisos': plan['avisos'],
        'calibradas_cambiadas': plan['calibradas_cambiadas'],
        'variacion_demandas': plan['variacion_demandas'],
        'native_action_context': action_context,
        # 099:RF-7: las filas repetidas de los alimentadores marcados, al cargar el libro y antes de aplicar.
        'repetidas': plan['repetidas'],
        # 004:RF-80: las filas fuera de su alimentador, con su propuesta, junto a la fila en la web.
        'ubicaciones_rechazadas': plan['ubicaciones_rechazadas'],
    }
    with ws.lock:
        ws.cargas_planes[token] = {'path': str(path), 'project': plan['project'],
                                   'feeders': plan['feeders'], 'applicable': plan['aplicable']}
    return resumen


def _geografias_del_proyecto(ws: Workspace, project: str, feeders: Sequence[str]) -> dict[str, tuple[Path, str]]:
    """Alimentador → la geografía de la red convertida con que se aceptó el proyecto (004:RF-72).

    La del propio alimentador (``<alimentador>_geography.json``, junto al DGS aceptado) o, en una red unida que no la
    trae, la de la red entera, y se dice. Sin vínculo ni DGS aceptado, ninguna: lo mide el guion (004:RF-75)."""
    rutas = _dgs_aceptados(ws, project.strip())
    out: dict[str, tuple[Path, str]] = {}
    if not rutas:
        # 004:RF-72, 017:RF-154: sin el DGS aceptado (otra huella tras reconvertir, o sin comprobar), la conversión de
        # la que salió el proyecto: el 2026-11-27 la carga SEN0001 de LL202 quedaba sin nodo ni red en el plan y el mapa.
        for carpeta in _salidas_de_la_ejecucion(ws, _vinculo_para_leer(ws, project.strip())):
            for f in feeders:
                propia = carpeta / f'{f}_geography.json'
                if f not in out and propia.is_file():
                    out[f] = (propia, f'red convertida de {f} (la conversión del proyecto)')
        return out
    carpeta = rutas[0].parent
    for f in feeders:
        propia = carpeta / f'{f}_geography.json'
        if propia.is_file():
            out[f] = (propia, f'red convertida de {f}')
            continue
        unida = next((r.with_name(f'{r.stem}_geography.json') for r in rutas
                      if r.with_name(f'{r.stem}_geography.json').is_file()), None)
        if unida is not None:
            out[f] = (unida, f'red convertida {unida.stem.removesuffix("_geography")}, sin la geografía propia de {f}')
    return out


def _verificar_ubicaciones_del_plan(ws: Workspace, plan: dict, crs: str) -> None:
    """004:RF-72 a RF-74: aparta del plan las cargas nuevas fuera de la zona de su alimentador, con su propuesta, y deja
    en las demás su nodo más cercano y su distancia. El tope del perfil (``cargas_nuevas.distancia_max_al_nodo_m``)
    manda sobre el radio del alimentador."""
    from ...aplicacion.cargas_pf import (ampliaciones_por_nombre, a_wgs84, nodos_del_alimentador, verificar_ubicaciones,
                                         zona_del_alimentador)
    from ...dominio.perfil_empresa import datos_perfil

    plan['ubicaciones_rechazadas'] = []
    tope = (datos_perfil().get('cargas_nuevas') or {}).get('distancia_max_al_nodo_m')
    plan['distancia_max_al_nodo_m'] = tope            # 004:RF-75: el mismo tope para el guion
    # 040:RF-14 a RF-16: antes de medir, cada ampliación por su nombre va al punto de la fila de su cliente. Nasca
    # (2026-12-03): «SU-<a> a <b> kW-<cliente>-…» traía un punto a 127 km y se creó con 55 km de línea.
    plan['nuevas'], avisos_amp = ampliaciones_por_nombre(plan['nuevas'])
    plan['avisos'] += avisos_amp
    con_punto = sorted({str(f.get('alimentador') or '').strip() for f in plan['nuevas'] if f.get('lat') is not None})
    if not con_punto:
        return
    zonas = {}
    for f, (ruta, fuente) in _geografias_del_proyecto(ws, plan['project'], [f for f in con_punto if f]).items():
        try:
            # 004:RF-119: en una red unida, solo los nodos del alimentador; Nasca (2026-12-03) armaba la zona con el
            # sistema entero, de 172 km de radio. Sin saber cuáles son, la mide el guion (RF-75).
            nodos = nodos_del_alimentador(ruta, f)
            if nodos is None:
                continue
            zonas[f] = zona_del_alimentador(f, nodos, tope, fuente)
        except (OSError, ValueError) as exc:
            plan['avisos'].append(f'{f}: no se pudo leer la geografía de la red convertida ({exc}); la ubicación de '
                                  'sus cargas nuevas la comprueba DIgSILENT.')
    siguen, rechazadas = verificar_ubicaciones(plan['nuevas'], zonas, (lambda pts: a_wgs84(pts, crs)) if crs else None)
    plan['nuevas'] = siguen
    plan['ubicaciones_rechazadas'] = rechazadas
    plan['row_errors'] += [r['mensaje'] for r in rechazadas]


def cargas_plan_de(ws: Workspace, token: str) -> dict:
    plan = ws.cargas_planes.get(token)
    # Un plan del ajuste (spec 006) comparte el registro, pero no es para cargas_pf.py.
    if plan is None or plan.get('kind') == 'ajuste_cabecera' or not Path(plan['path']).is_file():
        raise UserError('El plan ya no existe: vuelva a prepararlo.')
    if not plan['applicable']:
        raise UserError('El plan no tiene nada que aplicar: ninguna fila válida.')
    return plan


def cargas_ejecutar(ws: Workspace, ctx: JobContext, token: str, *, simular: bool) -> dict:
    """Simula o aplica el plan en DIgSILENT con ``tools/cargas_pf.py`` (RF-17 a RF-21).

    Cancelar no mata el guion: se le avisa con un fichero y termina el alimentador en
    curso (RF-19). El trabajo acaba con el informe, que dice qué no se empezó.
    """
    plan = cargas_plan_de(ws, token)
    pf_dir, interpreter = _require_pf()
    modo = 'simulacion' if simular else 'aplicacion'
    report = ws.out_dir / f'cargas_pf_{modo}_{token}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)
    flag = ws.plans_dir / f'cancelar_{token}.flag'
    flag.unlink(missing_ok=True)
    ctx.log(f"Proyecto de DIgSILENT: {plan['project']}  ·  orden: {', '.join(plan['feeders'])}")
    cmd = [str(interpreter), str(_script('cargas_pf.py')), '--plan', plan['path'],
           '--output-json', str(report), '--cancel-file', str(flag)]
    if simular:
        cmd.append('--simular')
    rc = ctx.run_process(cmd, env=pf_subprocess_env(pf_dir), cwd=str(project_root()),
                         cancel_file=flag)
    flag.unlink(missing_ok=True)
    if rc == 3:
        raise sin_conexion_digsilent()
    try:
        informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    except (OSError, ValueError):
        informe = {}
    if not informe:
        raise UserError(f'El guion terminó con el código {rc} sin dejar informe: vea el Registro.')
    if informe.get('error'):
        raise UserError(informe['error'])
    # 004:RF-77: la carga que ya está en DIgSILENT, con sus UTM en el CRS del perfil si su huella no las trae.
    for ficha in informe.get('ya_en_digsilent') or []:
        if not ficha.get('utm') and ficha.get('lat') is not None and ficha.get('lon') is not None:
            ficha['utm'] = _utm((ficha['lat'], ficha['lon']))
    if rc == 2:
        ctx.log('Hubo cargas que no se pudieron escribir o crear: vea «fallos» en el informe.')
    # WEB-RUTAS (007:RF-38): el token del lote viaja en el resultado, para ofrecer deshacerlo desde la web.
    resultado = {'returncode': rc, 'modo': informe.get('modo'), 'report': report.name,
                 'project': plan['project'], 'informe': informe, 'token': token}
    if not simular:
        # 024:RF-1: las cargas nuevas se crean en «Con proyecto» (spec 007).
        plan_json = json.loads(Path(plan['path']).read_text(encoding='utf-8'))
        resultado['digital_twin_episode'] = _gemelo(
            ws, ctx, plan_json, informe, caso='con_proyecto',
            rutas={'plan': Path(plan['path']), 'resultado': report})
    return resultado


def plan_para_deshacer(ws: Workspace, token: str) -> dict:
    """El plan ``token``, también tras reiniciar la web: los planes viven en memoria y su fichero queda (007:RF-38).

    Pisco de prueba (2026-11-07): tras reiniciar la web para cargar el código nuevo, el plan de las cargas aplicadas con
    Q = 0 ya no estaba en memoria y no había cómo deshacerlas.
    """
    if token in ws.cargas_planes:
        return cargas_plan_de(ws, token)
    ruta = ws.plans_dir / f'cargas_pf_{nombre_seguro(token)}.json'
    if not ruta.is_file():
        raise UserError('El plan ya no existe: vuelva a prepararlo.')
    return {'path': str(ruta), 'project': json.loads(ruta.read_text(encoding='utf-8')).get('project')}


def informe_de_aplicacion(ws: Workspace, token: str) -> Path:
    """El informe de la aplicación del plan ``token``; sin él no hay nada que deshacer (007:RF-38)."""
    plan_para_deshacer(ws, token)
    informe = next((r for r in [ws.out_dir / f'cargas_pf_aplicacion_{token}.json',
                                *sorted(ws.root.glob(f'runs/*/salida/cargas_pf_aplicacion_{token}.json'))] if r.is_file()), None)
    if informe is None:
        raise UserError('Ese plan no se ha aplicado: no hay nada que deshacer.')
    return informe


def cargas_deshacer(ws: Workspace, ctx: JobContext, token: str) -> dict:
    """Deshace la aplicación del plan con su informe, por ``tools/cargas_pf.py --deshacer`` (007:RF-38).

    Pisco de prueba (2026-11-07): unas cargas aplicadas sin el FP del perfil (la web sin reiniciar) entraron con Q = 0 y
    volver a aplicarlas las reutilizaba sin cambiarlas; el guion sabía deshacer y la web no lo ofrecía.
    """
    plan = plan_para_deshacer(ws, token)
    aplicado = informe_de_aplicacion(ws, token)
    pf_dir, interpreter = _require_pf()
    report = ws.out_dir / f'cargas_pf_deshacer_{token}.json'
    report.unlink(missing_ok=True)
    ctx.log(f"Deshacer en {plan['project']} lo que creó la aplicación {aplicado.name} (007:RF-38)")
    rc = ctx.run_process([str(interpreter), str(_script('cargas_pf.py')), '--plan', plan['path'],
                          '--output-json', str(report), '--deshacer', str(aplicado)],
                         env=pf_subprocess_env(pf_dir), cwd=str(project_root()))
    if rc == 3:
        raise sin_conexion_digsilent()
    try:
        informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    except (OSError, ValueError):
        informe = {}
    if not informe:
        raise UserError(f'El guion terminó con el código {rc} sin dejar informe: vea el Registro.')
    if informe.get('error'):
        raise UserError(informe['error'])
    return {'returncode': rc, 'report': report.name, 'project': plan['project'], 'informe': informe, 'token': token}


# ---------------------------------------------------------------------------
# Demanda medida (spec 004, RF-22 a RF-39)
# ---------------------------------------------------------------------------

DEMANDA_TIPOS = ('medidores', 'cabecera', 'suministros', 'clientes', 'estructura')
DEMANDA_ETIQUETAS = {
    'medidores': 'libro medidor por alimentador', 'cabecera': 'medición de cabecera',
    'suministros': 'libro de suministros', 'clientes': 'libro de clientes importantes',
    # Spec 022, RF-4: la tabla zonal → SET → alimentador de la empresa.
    'estructura': 'tabla de la estructura (zonal, SET y alimentadores)',
}


SIN_SUMINISTROS = ('Ningún libro de suministros en este hueco: sin él, todas las SED se escalan '
                   'con el factor de escala.')


def hay_suministros(ws: Workspace) -> bool:
    """Hueco de suministros con un libro elegido (004:RF-64); los guardados antes de la
    RF-64 no traen «seleccion» y valen como antes."""
    meta = ws.demanda.get('suministros')
    return bool(meta) and meta.get('seleccion', meta.get('name')) is not None


def demanda_alias():
    """Alias genéricos y, delante, los de la empresa en ``config/demanda_medida_alias.json``."""
    from ...aplicacion.demanda_medida import DemandaError, cargar_alias

    try:
        return cargar_alias(raiz_local(project_root()) / 'config' / 'demanda_medida_alias.json')
    except DemandaError as exc:
        raise UserError(str(exc)) from exc


def demanda_carpeta(ws: Workspace, tipo: str) -> Path:
    return ws.root / 'demanda' / tipo


def demanda_asignar(ws: Workspace, tipo: str, path: Path, origin: str) -> dict:
    """Guarda la fuente; cabecera, suministros y clientes admiten carpeta."""
    from ...aplicacion.demanda_medida import (
        EXTENSIONES,
        DemandaError,
        aviso_libros_de_clientes,
        descubrir_libro_suministros,
        libros_de_cabecera,
        libros_de_suministros,
    )

    if tipo == 'cabecera':
        from ...aplicacion.libros_por_anio import anios_de, arbol_de_libros
        try:
            libros = libros_de_cabecera([path])
            # 025:RF-3, RF-4: cada libro por su ruta relativa y los años; solo se lista,
            # sin abrir ninguno (P7): el índice con sus hojas es un trabajo aparte.
            arbol = arbol_de_libros(path) if path.is_dir() else []
        except Exception as exc:  # noqa: BLE001 - DemandaError o de E/S: error de usuario
            raise UserError(str(exc)) from exc
        meta = {'path': str(path), 'name': path.name, 'origin': origin,
                'source_kind': 'folder' if path.is_dir() else 'file',
                'libros': [x.relativa for x in arbol] if arbol else [p.name for p in libros],
                'anios': anios_de(arbol), 'indice': [], 'vigente': False, 'avisos': []}
    elif tipo == 'suministros':
        # Cada libro de la carpeta se lee una sola vez: la lista y la elección salen
        # del mismo puntaje (004:RF-58/RF-59).
        # 004:RF-64: nada se rechaza. Sin libro de suministros el hueco queda guardado sin
        # elección y con su aviso; el cruce lo trata como si faltaran los suministros.
        avisos: list[str] = []
        nombres: list[str] = []
        elegido: Path | None = None
        try:
            if path.is_dir():
                candidatos, de_clientes = libros_de_suministros(path, demanda_alias())
                if de_clientes:
                    avisos.append(aviso_libros_de_clientes(de_clientes))
                if candidatos:
                    elegido = max(candidatos, key=candidatos.__getitem__)
                    nombres = [p.name for p in candidatos]
                else:
                    avisos.append(SIN_SUMINISTROS)
            else:
                elegido = descubrir_libro_suministros(path, demanda_alias())
                nombres = [path.name]
        except (DemandaError, OSError, ValueError) as exc:
            avisos += [str(exc), SIN_SUMINISTROS]
        meta = {'path': str(path), 'name': path.name, 'origin': origin,
                'source_kind': 'folder' if path.is_dir() else 'file',
                'libros': nombres, 'seleccion': elegido.name if elegido else None, 'avisos': avisos}
    elif tipo == 'clientes' and path.is_dir():
        # El índice se construye en un trabajo aparte: un nombre no reconocido puede
        # obligar a abrir un libro grande para buscar una fecha interna (013:RF-4).
        meta = {'path': str(path), 'name': path.name, 'origin': origin,
                'source_kind': 'folder',
                'libros': [], 'catalogo': [], 'vigente': False, 'avisos': []}
    else:
        if not path.is_file() or path.suffix.lower() not in EXTENSIONES:
            # 091:RF-30: con un artículo fijo decía «el tabla de la estructura».
            raise UserError(f'{path.name}: «{DEMANDA_ETIQUETAS[tipo]}» debe ser un libro '
                            + ', '.join(EXTENSIONES))
        meta = {'path': str(path), 'name': path.name, 'origin': origin, 'source_kind': 'file'}
        if tipo == 'estructura':
            # 022:RF-5: una tabla mal formada se rechaza al subirla, nombrando la fila.
            from ...aplicacion.demanda_medida import leer_tabla_excel
            from ...dominio.estructura import EstructuraError
            try:
                e = leer_tabla_excel(path)
            except (EstructuraError, OSError, ValueError) as exc:
                raise UserError(f'Estructura: {exc}') from exc
            meta.update(zonales=len(e.zonales), sets=len(e.sets), alimentadores=len(e.alimentadores))
    with ws.lock:
        ws.demanda[tipo] = meta
        ws.save()
    return ws.public()


def _foto_fuente_clientes(path: Path) -> tuple[tuple[str, int, int], ...]:
    """Identidad observable del fichero/carpeta para detectar cambios durante el índice.

    Con sus subcarpetas de año (025:RF-1, RF-31): un libro nuevo en ``2025/`` también
    cambia la foto.
    """
    from ...aplicacion.libros_nuevos import foto_de_fuente

    return foto_de_fuente(path)       # 104:RF-1: la misma foto que compara el reconocimiento


def _aqui(fn, *args):
    return fn(*args)


def demanda_confirmar_formato(ws: Workspace, huella: str, columnas: Mapping[str, str | int]) -> dict:
    """089:RF-110: guarda en la fuente de clientes la regla de un formato (columna de cada campo, por su letra o su
    índice desde 0); el lector la aplica a todo libro con esa huella."""
    from ...aplicacion.demanda_medida import CAMPOS_DE_HOJA

    if not re.fullmatch(r'[0-9a-f]{12}', huella or ''):
        raise UserError('La huella del formato son 12 cifras hexadecimales, como la cita el aviso.')
    regla: dict[str, int] = {}
    for campo, valor in (columnas or {}).items():
        if campo not in CAMPOS_DE_HOJA:
            raise UserError(f'Campo desconocido {campo!r}; válidos: {", ".join(CAMPOS_DE_HOJA)}.')
        texto = str(valor).strip().upper()
        if texto.isdigit():
            regla[campo] = int(texto)
        elif re.fullmatch(r'[A-Z]{1,3}', texto):
            indice = 0
            for letra in texto:
                indice = indice * 26 + ord(letra) - 64
            regla[campo] = indice - 1
        else:
            raise UserError(f'{campo}: «{valor}» no es una columna (una letra, como K, o su número desde 0).')
    if not regla:
        raise UserError('Indique al menos una columna.')
    with ws.lock:
        meta = ws.demanda.get('clientes')
        if not meta:
            raise UserError('Falta la fuente de clientes importantes: indique un libro o una carpeta.')
        formatos = dict(meta.get('formatos') or {})
        formatos[huella] = {**formatos.get(huella, {}), **regla}
        meta['formatos'] = formatos
        ws.save()
    ws.events.append('log', {'text': f'Regla del formato {huella} guardada: '
                                     + ', '.join(f'{k} en la columna {v}' for k, v in sorted(regla.items()))
                                     + '; se aplica a los libros con ese formato (089:RF-110).'})
    return {'huella': huella, 'columnas': formatos[huella]}


def demanda_clientes_indexar(ws: Workspace, ctx: JobContext, *, ejecutar=None) -> dict:
    """Reescanea la fuente persistida y publica un catálogo mensual sin rutas absolutas.

    ``ejecutar(fn, *args)`` lee los libros donde diga quien llama: el carril de fondo, en un proceso que se termina si
    el operador lanza algo (104:RF-33).
    """
    from ...aplicacion.demanda_medida import DemandaError, catalogar_libros_clientes

    with ws.lock:
        meta = dict(ws.demanda.get('clientes') or {})
    if not meta:
        raise UserError('Falta la fuente de clientes importantes: indique un libro o una carpeta.')
    fuente = Path(meta.get('path', ''))
    foto_inicial = _foto_fuente_clientes(fuente)
    if not foto_inicial:
        raise UserError('No hay libros de clientes importantes en la fuente elegida.')

    ctx.progress(0, len(foto_inicial), 'Leyendo nombres y meses')
    try:
        catalogo = (ejecutar or _aqui)(
            catalogar_libros_clientes, fuente, perfil_de(ws).patron_libro_clientes, meta.get('asignaciones') or {})
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    # 104:RF-16: el libro que repite otro mes queda inactivo también al reindexar a mano.
    from dataclasses import replace as _reemplazar

    from ...aplicacion.libros_nuevos import libros_repetidos
    repetidos = libros_repetidos(ws.root / 'demanda')
    catalogo = [_reemplazar(x, activo=False, avisos=(*x.avisos, repetidos[x.nombre])) if x.nombre in repetidos else x
                for x in catalogo]
    ctx.check_cancel()
    foto_final = _foto_fuente_clientes(fuente)
    vigente = foto_final == foto_inicial
    avisos = [] if vigente else [
        'La carpeta cambió mientras se construía el índice; pulse «Actualizar índice» antes de usarla.'
    ]
    publico = [{
        'nombre': libro.nombre,
        'anio': libro.anio,
        'mes': libro.mes,
        'origen_mes': libro.origen_mes,
        'activo': libro.activo,
        'avisos': list(libro.avisos),
    } for libro in catalogo]
    # 025:RF-4: los años con libro, para el selector del paso 2.
    anios = sorted({libro.anio for libro in catalogo if libro.anio is not None})

    with ws.lock:
        actual = ws.demanda.get('clientes') or {}
        if actual.get('path') != str(fuente):
            raise UserError('La fuente de clientes cambió durante el índice; vuelva a actualizarla.')
        actual.update({
            'libros': [libro.nombre for libro in catalogo],
            'catalogo': publico,
            'anios': anios,
            'vigente': vigente,
            'avisos': avisos,
            'indexado_en': time.time(),
        })
        ws.save()
    ctx.progress(len(catalogo), len(catalogo), f'{_cuenta(len(catalogo), "libro", "libros")}')
    return {'catalogo': publico, 'anios': anios, 'vigente': vigente, 'avisos': avisos}


def demanda_cabecera_indexar(ws: Workspace, ctx: JobContext, *, ejecutar=None) -> dict:
    """Índice de la medición de cabecera por año (025:RF-28 a RF-33).

    Qué trae cada libro (año, hojas de medición, meses con registro) para que el operador
    vea cómo entró cada uno y elija el año. Seguirán llegando años, libros y hojas: solo se
    abren los libros nuevos o cambiados (por tamaño y fecha de modificación). Se publica al
    final, todo de una vez: cancelado o con un fallo, queda el índice anterior entero.
    """
    from ...aplicacion import demanda_medida as dm
    from ...aplicacion.libros_por_anio import anios_de, arbol_de_libros

    with ws.lock:
        meta = dict(ws.demanda.get('cabecera') or {})
    if not meta:
        raise UserError('Falta la medición de cabecera: indique un libro o una carpeta.')
    fuente = Path(meta.get('path', ''))
    foto_inicial = _foto_fuente_clientes(fuente)
    if not foto_inicial:
        raise UserError('No hay libros de medición de cabecera en la fuente elegida.')
    if fuente.is_dir():
        libros = [(x.ruta, x.relativa, x.anio) for x in arbol_de_libros(fuente)]
    else:
        libros = [(fuente, fuente.name, None)]
    anterior = {x.get('relativa'): x for x in meta.get('indice') or []}
    alias = demanda_alias()
    indice = []
    for n, (path, relativa, anio) in enumerate(libros, start=1):
        ctx.check_cancel()
        ctx.progress(n, len(libros), relativa)
        stat = path.stat()
        previo = anterior.get(relativa)
        if (previo and previo.get('size') == stat.st_size
                and previo.get('mtime_ns') == stat.st_mtime_ns and previo.get('anio') == anio):
            indice.append(previo)
            continue
        datos = (ejecutar or _aqui)(dm.indexar_libro_cabecera, path, alias)      # 104:RF-33: como en clientes
        if datos['error']:
            ctx.log(f'  {relativa}: {datos["error"]}')
        indice.append({'relativa': relativa, 'anio': anio, 'size': stat.st_size,
                       'mtime_ns': stat.st_mtime_ns, **datos})
    ctx.check_cancel()
    vigente = _foto_fuente_clientes(fuente) == foto_inicial
    avisos = [] if vigente else [
        'La carpeta cambió mientras se construía el índice; pulse «Actualizar índice» antes '
        'de buscar la máxima.']
    anios = anios_de(x for x in arbol_de_libros(fuente)) if fuente.is_dir() else []
    with ws.lock:
        actual = ws.demanda.get('cabecera') or {}
        if actual.get('path') != str(fuente):
            raise UserError('La medición de cabecera cambió durante el índice; vuelva a actualizarla.')
        actual.update({'libros': [x['relativa'] for x in indice], 'indice': indice,
                       'anios': anios, 'vigente': vigente, 'avisos': avisos,
                       'indexado_en': time.time()})
        ws.save()
    utiles = sum(1 for x in indice if not x.get('error'))
    ctx.progress(len(indice), len(indice), f'{utiles} de {_cuenta(len(indice), "libro", "libros")} con medición')
    return {'indice': indice, 'anios': anios, 'vigente': vigente, 'avisos': avisos}


def demanda_quitar(ws: Workspace, tipo: str) -> dict:
    import shutil

    with ws.lock:
        ws.demanda.pop(tipo, None)
        ws.save()
    shutil.rmtree(demanda_carpeta(ws, tipo), ignore_errors=True)
    return ws.public()


def _demanda_ruta(ws: Workspace, tipo: str, *, periodo: str | None = None) -> Path:
    meta = ws.demanda.get(tipo)
    if not meta or not Path(meta['path']).exists():
        raise UserError(f'Falta el {DEMANDA_ETIQUETAS[tipo]}: súbalo o indique su ruta.')
    path = Path(meta['path'])
    if tipo == 'suministros':
        from ...aplicacion.demanda_medida import DemandaError, descubrir_libro_suministros
        if not hay_suministros(ws):
            raise UserError(' '.join(meta.get('avisos') or [SIN_SUMINISTROS]))
        try:
            return descubrir_libro_suministros(path, demanda_alias())
        except DemandaError as exc:
            # 004:RF-64 en un hueco guardado antes de ella: la carpeta de clientes subida en
            # «Suministros» (2026-10-22) quedó con uno de sus libros elegido, y «Cruzar
            # clientes» seguía activo y fallaba en cada pulsación sin aviso en el hueco.
            with ws.lock:
                meta.update(seleccion=None, libros=[], avisos=[str(exc), SIN_SUMINISTROS])
                ws.save()
            raise UserError(str(exc)) from exc
    if tipo == 'clientes' and path.is_dir():
        if not meta.get('vigente'):
            raise UserError('Actualice el índice de clientes importantes antes de usar la carpeta.')
        activos = [x for x in meta.get('catalogo') or [] if x.get('activo')]
        if periodo:
            activos = [x for x in activos if str(x.get('mes') or '').strip() == periodo]
        if len(activos) != 1:
            detalle = f' para el periodo {periodo}' if periodo else ''
            raise UserError(
                f'La carpeta tiene {len(activos)} libros mensuales activos{detalle}; '
                'elija un mes (debe existir uno solo) para cruzar clientes.')
        elegido = path / activos[0]['nombre']
        if not elegido.is_file():
            raise UserError('El libro indexado ya no existe; pulse «Actualizar índice».')
        return elegido
    return path


def demanda_medidores(ws: Workspace, alimentador: str) -> dict:
    """Medidores del alimentador según el libro (RF-22). Vacío si no está (RF-23)."""
    from ...aplicacion.demanda_medida import DemandaError, leer_medidores, medidores_de

    if not alimentador.strip():
        raise UserError('Escriba el código de alimentador.')
    try:
        medidores = medidores_de(leer_medidores(_demanda_ruta(ws, 'medidores'), demanda_alias()),
                                 alimentador, _grafias(ws)(alimentador))
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    return {'alimentador': alimentador.strip(), 'medidores': medidores, 'encontrado': bool(medidores)}


def demanda_alimentadores(ws: Workspace) -> dict:
    """Alimentadores del libro de medidores, para el desplegable del código (RF-42)."""
    from ...aplicacion.demanda_medida import DemandaError, alimentadores_de, leer_medidores

    try:
        return {'alimentadores': alimentadores_de(
            leer_medidores(_demanda_ruta(ws, 'medidores'), demanda_alias()))}
    except DemandaError as exc:
        raise UserError(str(exc)) from exc


def sistema_del_proyecto(ws: Workspace, project: str, *, todos: bool = False) -> dict | None:
    """El sistema eléctrico de un proyecto de DIgSILENT, si se convirtió por sistema (022:RF-52).

    ``{'grupo', 'alimentadores', 'medidores', 'tipo'}``, con los medidores de alimentador de
    cada uno en el libro (vacío si no tiene). ``None`` si el proyecto no es de tipo «sistema»;
    con ``todos``, también el de un alimentador o de varios unidos (028:RF-24).
    """
    proyecto = project.strip()
    grupo = next((n for n, p in (ws.pf_projects or {}).items()
                  if p == proyecto and (todos or (ws.groups.get(n) or {}).get('tipo') == 'sistema')), None)
    if grupo is None and todos and proyecto not in (ws.pf_projects or {}).values():
        # 018:RF-18, 101:RF-17: el proyecto convertido en otro espacio de trabajo se calibra tal cual; sus alimentadores
        # salen de su vínculo, que es compartido. LL202 (27-11), convertido en otro espacio, daba «no se encontraron los
        # alimentadores del proyecto» y no se recalibraba.
        from ...adaptadores.powerfactory_binding import alimentadores_de_rotulos, alimentadores_vinculados

        vinculados = sorted(alimentadores_de_rotulos(alimentadores_vinculados(ws, proyecto)))
        if vinculados:
            grupo = vinculados[0] if len(vinculados) == 1 else ' + '.join(vinculados)
            return {'grupo': grupo, 'alimentadores': vinculados,
                    'medidores': medidores_por_alimentador(ws, vinculados),
                    'tipo': 'alimentador' if len(vinculados) == 1 else 'unida', 'de_otro_espacio': True}
    if grupo is None:
        return None
    # Un alimentador solo se guarda con su código y sin grupo (CA191 → su proyecto).
    alimentadores = list((ws.groups.get(grupo) or {}).get('feeders') or [grupo])
    medidores = medidores_por_alimentador(ws, alimentadores)
    return {'grupo': grupo, 'alimentadores': alimentadores, 'medidores': medidores,
            'tipo': (ws.groups.get(grupo) or {}).get('tipo') or ('unida' if grupo in ws.groups else 'alimentador')}


def sin_medidor_de_cabecera(ws: Workspace, alimentadores: list[str]) -> list[str]:
    """022:RF-97: los alimentadores que la tabla de equivalencias no asocia a ningún medidor de cabecera.

    Usuario, 2026-12-01: «los que no tienen medidor no deberían tener fuente; esos alimentadores no deberían entrar a la
    conversión». Sin tabla de equivalencias no se sabe, y si no asocia a ninguno no es la tabla de ese sistema: en los
    dos casos, ninguno.
    """
    try:
        _demanda_ruta(ws, 'medidores')
    except UserError:
        return []
    medidores = medidores_por_alimentador(ws, alimentadores)
    sin = [a for a in alimentadores if not medidores.get(a)]
    return [] if len(sin) == len(alimentadores) else sin


def medidores_por_alimentador(ws: Workspace, alimentadores: list[str]) -> dict[str, list[str]]:
    """Los medidores de cabecera de cada uno, leyendo el libro una vez; vacío sin libro (022:RF-54)."""
    from ...aplicacion.demanda_medida import DemandaError, leer_medidores, medidores_de

    try:
        filas = leer_medidores(_demanda_ruta(ws, 'medidores'), demanda_alias())
    except (DemandaError, UserError):
        return {a: [] for a in alimentadores}
    grafias = _grafias(ws)
    return {a: medidores_de(filas, a, grafias(a)) for a in alimentadores}


def asistente_cancelar(ws: Workspace, ctx: JobContext, plan_id: str, cancelar: Callable[[str], Any]) -> dict:
    """La orden de cancelar, confirmada, sin pasar por el carril ni la exclusión del asistente (070:RF-33).

    Un trabajo del asistente tiene su exclusión por espacio; pasar por ella daría «límite de concurrencia»
    justo mientras corre lo que se quiere parar. Solo cancela lo que el plan nombró al mostrarse.
    """
    from ...aplicacion.asistente import almacen

    guardado = asistente_plan(ws, plan_id)
    plan = guardado['plan']
    if plan.tarea != 'cancelar_trabajo' or not plan.listo:
        raise UserError('El plan no es una orden de cancelar completa.')
    _asistente_exigir_clic(guardado)                                          # 070:RF-90
    guardado['gobierno'].confirmar(plan)
    hechos = []
    for trabajo in guardado['extras'].get('cancelar') or []:
        job = cancelar(trabajo['id'])
        hechos.append({**trabajo, 'estado': job.status if job is not None else 'ya no existe'})
        ctx.log(f"Asistente: se cancela «{trabajo['titulo']}».")
    almacen.anotar('decisiones', {'plan': plan.id, 'tarea': plan.tarea, 'decision': 'confirmada', 'datos': hechos})
    guardado['terminado'] = True
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados

    PlanesGuardados(ws.root).borrar(plan_id)
    return {'plan': plan.id, 'tarea': plan.tarea, 'completo': True, 'cancelados': hechos,
            'texto': f'{_cuenta(len(hechos), "trabajo", "trabajos")} con la cancelación pedida: ninguno empieza otra parte y los '
                     'alimentadores en marcha terminan.'}


def es_orden_de_cancelar(texto: str) -> bool:
    """070:RF-33: se decide antes de encolar, por la frase, porque el carril depende de ello."""
    from ...aplicacion.asistente.sinteticos import normalizar
    from ...aplicacion.asistente.tareas import TAREAS

    import re

    t = normalizar(texto or '')
    return any(re.search(f, t) for f in TAREAS['cancelar_trabajo'].frases_literales)


def _grafias(ws: Workspace) -> Callable[[str], list[str]]:
    """Las otras grafías de un alimentador según la estructura del espacio, leída una vez
    (022:RF-81): la red trae CN191 y el libro de medidores, CHN191. Sin estructura, ninguna."""
    try:
        e = estructura_del_espacio(ws)
    except UserError:
        e = None
    return (lambda a: e.equivalentes(a)[1:]) if e is not None else (lambda a: [])


def _libros_de_cabecera(ws: Workspace, periodo: str | None) -> list[Path]:
    """Los libros de cabecera en que se busca la máxima del periodo (025:RF-8, RF-9, RF-31).

    Con carpetas de año, solo los del año del periodo y los sueltos: la máxima de 2025 no
    puede salir de un libro de 2026. Sin periodo, con años, no se busca: se mezclarían.
    """
    from ...aplicacion.demanda_medida import DemandaError
    from ...aplicacion.libros_por_anio import arbol_de_libros, libros_del_periodo

    ruta = _demanda_ruta(ws, 'cabecera')
    if not ruta.is_dir():
        return [ruta]
    meta = ws.demanda.get('cabecera') or {}
    if meta.get('indice') and not meta.get('vigente'):
        raise UserError('El índice de la medición de cabecera no está al día: pulse '
                        '«Actualizar índice» antes de buscar la máxima.')
    try:
        libros = libros_del_periodo(arbol_de_libros(ruta), periodo)
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    if not libros:
        raise UserError(f'No hay libros de medición de cabecera de {periodo}.')
    return [x.ruta for x in libros]


def demanda_cabecera(ws: Workspace, ctx: JobContext, pares: list[tuple[str, str]], *,
                     periodo: str | None = None, instante: datetime | None = None,
                     por_barra: bool = False, centrales_tramo: dict[str, str] | None = None,
                     centrales_set: dict[str, str] | None = None,
                     coincidente: bool = False,
                     centrales: dict[str, dict[str, str]] | None = None,
                     sistema_60kv: bool = False, project: str | None = None,
                     topes: dict[str, float] | None = None) -> dict:
    """Máxima de cada medidor en la medición de cabecera (RF-24 a RF-32). Es un trabajo:
    abrir los libros cuesta segundos (P7). Se cancela entre medidores.

    ``periodo``: la máxima de ese mes (013:RF-11). ``instante``: el registro de esa fecha
    y hora en todos los medidores, para calibrar a la vez (021:RF-50). ``coincidente``: en un
    proyecto de alimentadores, ese instante es el de su mayor demanda conjunta (028:RF-28). ``topes``: medidor → lo que
    su red de hoy da a su placa; su máxima propia se busca tras su último registro por encima (022:RF-116).
    """
    from ...aplicacion.demanda_medida import DemandaError, instante_coincidente, maximas

    if not pares:
        raise UserError('Indique al menos un medidor.')
    if por_barra and instante is None:
        return _demanda_por_barra(ws, ctx, pares, periodo, centrales_tramo,   # 022:RF-37 a RF-46, RF-88
                                  sistema_60kv=sistema_60kv,                  # 028:RF-31
                                  centrales_set=centrales_set,                # 086:RF-122
                                  project=project)                            # 039:RF-43
    alimentadores = {a: m for a, m in pares if not a.startswith('Central ')}
    conjunto = None
    if coincidente and instante is None and len(alimentadores) > 1:           # 028:RF-28
        libros = _libros_de_cabecera(ws, periodo)
        try:
            curvas = {r.medidor: r.curva for r in maximas(libros, pares, alias=demanda_alias(), periodo=periodo,
                                                          cancelado=ctx.cancel.is_set,
                                                          correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))}
        except DemandaError as exc:
            raise UserError(str(exc)) from exc
        de_central = {a: tuple(curvas.get(c.get(k)) or [] for k in ('generacion', 'llegada', 'salida'))
                      for a, c in (centrales or {}).items() if a in alimentadores}
        conjunto = instante_coincidente({a: curvas.get(m) or [] for a, m in alimentadores.items()},
                                        {a: c for a, c in de_central.items() if all(c)}, periodo)
        for aviso in conjunto['avisos']:
            ctx.log(f'  aviso: {aviso}')
        if conjunto['fecha'] is None:
            raise UserError('No hay un instante común a los alimentadores: ' + '; '.join(conjunto['avisos']))
        instante = conjunto['fecha']
        ctx.log(f'Instante común de los {len(alimentadores)} alimentadores: {instante}, '
                f'{conjunto["total_kw"]:,.1f} kW de demanda conjunta (028:RF-28).')
    # Con un instante, el año es el suyo (021:RF-50): sus libros, no todos.
    libros = _libros_de_cabecera(ws, periodo or (instante.strftime('%Y') if instante else None))
    alias = demanda_alias()
    ctx.log(f'Medición de cabecera: {", ".join(p.name for p in libros)} · {_cuenta(len(pares), "medidor", "medidores")}'
            + (f' · registro del {instante}' if instante else f' · máxima de {periodo}' if periodo else ''))
    try:
        res = maximas(libros, pares, alias=alias, periodo=periodo, instante=instante,
                      cancelado=ctx.cancel.is_set, correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'),     # 039:RF-26
                      progreso=lambda i, n, m: ctx.progress(i, n, m), topes=topes)                      # 022:RF-116
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    _tension_en_pu(ws, res)                                                     # 021:RF-74 a RF-76
    _tension_de_sus_barras(ws, ctx, res, libros, periodo)                       # 021:RF-78 (26-11)
    if _corregir_por_balance(ws, ctx, res, kva_de=_kva_instalado_de(ws, project)):           # 039:RF-43
        # Con la corrección registrada, la máxima, la curva y la tensión de barra se leen otra vez con ella.
        try:
            res = maximas(libros, pares, alias=alias, periodo=periodo, instante=instante,
                          cancelado=ctx.cancel.is_set, correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'),
                          topes=topes)
        except DemandaError as exc:
            raise UserError(str(exc)) from exc
        _tension_en_pu(ws, res)
        _tension_de_sus_barras(ws, ctx, res, libros, periodo)
        # 039:RF-50: la que aun corregida no cuadra queda apartada de la calibración.
        _corregir_por_balance(ws, ctx, res, kva_de=_kva_instalado_de(ws, project), solo_apartar=True)
    if instante is None:
        _potencia_de_su_barra(ws, ctx, res, libros, periodo, project)           # 022:RF-113, máxima propia
    for r in res:
        if r.error:
            ctx.log(f'  {r.medidor}: {r.error}')
        else:
            ctx.log(f'  {r.medidor}: kW máx {r.kw:g} el {r.fecha} ({r.libro} › {", ".join(r.hojas)})'
                    + (f'; {r.tension_kv:.3f} kV' if r.tension_kv is not None else '')
                    + (f' = {r.tension_pu:.4f} pu' if r.tension_pu is not None else ''))
        for aviso in r.avisos:
            ctx.log(f'    aviso: {aviso}')
    # La curva no va en el resultado, que viaja entero por el WebSocket: se guarda aparte
    # y se pide reducida (spec 006, RF-31 y RF-39).
    with ws.lock:
        # 013:RF-22: con su alimentador, para cruzar las cabeceras en la transferencia.
        ws.curvas_cabecera = {ctx.job.id: {r.medidor: {'curva': r.curva, 'fuera': r.fuera_de_curva,
                                                       'alimentador': r.alimentador}
                                           for r in res if r.curva}}
        ws.criterio_cabecera = {ctx.job.id: {'periodo': periodo, 'instante': instante}}
    return {'resultados': _con_tension_de_la_fuente(res, None),                 # 021:RF-79
            'cancelado': len(res) < len(pares),
            'periodo': periodo, 'instante': instante.isoformat(sep=' ') if instante else None,
            'coincidente': ({**conjunto, 'fecha': instante.isoformat(sep=' ')} if conjunto else None),
            # 028:RF-43: con qué criterio salió la tabla, para que la web no la muestre bajo otro ámbito.
            'ambito': ('coincidente' if conjunto else 'instante' if instante else
                       'propia' if len(alimentadores) > 1 else 'alimentador'),
            'maximas_propias': _maximas_propias(res, alimentadores, periodo)}


def _maximas_propias(res, alimentadores: dict[str, str], periodo: str | None) -> list[dict]:
    """La máxima de la cabecera de cada alimentador, para elegirla a mano como instante común (028:RF-32).

    Sale de la curva y no del resultado: con un instante común, ``r.fecha`` y ``r.kw`` son los de ese
    registro, y el desplegable se quedaba con una sola fecha repetida por alimentador.
    """
    from ...aplicacion.demanda_medida import sostenida_de_curva

    if len(alimentadores) < 2:
        return []
    propias = []
    for r in res:
        if alimentadores.get(r.alimentador) != r.medidor:
            continue
        # 004:RF-112: la máxima sostenida de una hora, la misma que da la tabla en el modo no coincidente.
        hallada = sostenida_de_curva(r.curva, periodo)
        if hallada is not None:
            propias.append({'alimentador': r.alimentador, 'fecha': hallada['fecha'].isoformat(sep=' '),
                            'kw': hallada['kw']})
    return propias


def _informe_por_set(e: dict | None) -> list[str]:
    """El informe de la conversión por zonal y SET, para el Registro (022:RF-25, RF-34)."""
    if not e:
        return []
    out = ['Por zonal y SET:']
    for zonal, sets in e['zonales'].items():
        out.append(f'  {zonal}: ' + '; '.join(
            f"{s} ({', '.join(d['barras'])}): {', '.join(d['alimentadores'])}" for s, d in sets.items()))
    if e['sin_set']:
        out.append('  Sin SET (con su red externa): ' + ', '.join(e['sin_set']))
    if e['faltan']:
        out.append(f"  De la estructura y no de la entrega: {len(e['faltan'])}")
    for a in e['aperturas']:
        out.append('  ' + a['texto'])
    ora = (e.get('oraculo') or {}).get('general') or {}
    out.append('  Oráculo de la red unida: ' + (ora.get('resumen') or 'no disponible'))
    return out


def estructura_del_espacio(ws: Workspace):
    """La estructura zonal → SET → alimentador del espacio: Excel, perfil o fuente (022:RF-4, 055:RF-2)."""
    return _estructura_y_origen(ws)[0]


def _estructura_y_origen(ws: Workspace) -> tuple[Any, str | None]:
    """La estructura y de dónde sale: el Excel; el perfil, si asigna SET a alguno cargado; si no, la fuente (055:RF-2).

    Con el perfil de una empresa y la fuente de otra, el perfil no asignaba ninguno y la web mostraba 0 sistemas de
    168 alimentadores, aunque la copia VNR-GIS trae su estructura.
    """
    from ...dominio.estructura import (
        EstructuraError,
        asignar,
        cabeceras_de_inventario,
        clave,
        completar,
        estructura_de_la_fuente,
    )
    from ...aplicacion.demanda_medida import leer_tabla_excel
    from ...dominio.perfil_empresa import PerfilError, estructura_empresa

    ruta = ((ws.demanda or {}).get('estructura') or {}).get('path')
    try:
        e = leer_tabla_excel(ruta) if ruta else estructura_empresa()
    except (EstructuraError, PerfilError) as exc:
        raise UserError(f'Estructura de la empresa: {exc}') from exc
    filas = (ws.inventory or {}).get('feeders') or []
    if ruta:
        origen = 'excel'
    else:
        origen = 'perfil'
        nombres = [clave(f.get('feeder')) for f in filas]
        if e is None or (nombres and not asignar(e, nombres).set_de):
            de_fuente = estructura_de_la_fuente(getattr(getattr(ws, 'dataset', None), 'estructura_fuente', None) or {})
            if de_fuente is not None:
                return de_fuente, 'fuente'                                  # 055:RF-2, RF-3
            return (None, None) if e is None else (e, 'perfil')
    # 022:RF-77: con los alimentadores de la entrega que la tabla aún no trae (Chincha
    # Nueva en RED_231026); un espacio cargado antes de RF-74 no tiene sus cabeceras y
    # solo coloca los de siglas conocidas hasta que se vuelve a cargar.
    return (completar(e, cabeceras_de_inventario(filas)) if e is not None and filas else e), origen


def _tension_en_pu(ws: Workspace, res: list) -> None:
    """La tensión medida de cada máxima en kV y en pu de la nominal de su alimentador (021:RF-74 a RF-76).

    La nominal es la de la barra de la fuente en la conversión del espacio; un alimentador que no
    está en ella queda en kV, sin pu, y se dice. En DIgSILENT, el guion la vuelve a pasar a pu con
    la de la barra de su red externa (021:RF-75).
    """
    from ...aplicacion.demanda_medida import poner_tension

    nominal = _kv_alimentadores(ws)
    for r in res:
        dueno = r.alimentador[len('Central '):] if r.alimentador.lower().startswith('central ') else r.alimentador
        poner_tension(r, nominal.get(dueno.strip().upper()))


def _kva_instalado_de(ws: Workspace, project: str | None) -> Callable[[str], float | None]:
    """039:RF-43: los kVA instalados de las SED de un alimentador: los de la fuente cargada o, sin ella, los del DGS del
    proyecto (095:RF-4), leído una vez. Nasca (2026-12-03): el trabajo de la máxima no tenía la fuente y LL101, a 12 MW de
    media con 4,3 MVA de SED, pasó sin balance."""
    from ...aplicacion.demanda_medida import clave_codigo

    del_dgs: dict[str, float] | None = None

    def kva_de(alimentador: str) -> float | None:
        nonlocal del_dgs
        entrada = sum(_kva_de_la_entrada(ws, alimentador)[0].values())
        if entrada or not project:
            return entrada or None
        if del_dgs is None:
            del_dgs = _kva_por_alimentador_del_dgs(ws, project)
        return del_dgs.get(clave_codigo(alimentador)) or None
    return kva_de


def _kva_por_alimentador_del_dgs(ws: Workspace, project: str) -> dict[str, float]:
    """Los kVA instalados de cada alimentador en el DGS del proyecto: la suma de sus SED (``kva_de_sed_del_dgs``) por el
    alimentador de cada carga (``actualizacion_red.alimentadores_de``); la carga de dos alimentadores no se cuenta."""
    from collections import defaultdict

    from ...adaptadores.validate import kva_de_sed_del_dgs, parse_dgs
    from ...aplicacion.actualizacion_red import alimentadores_de
    from ...aplicacion.demanda_medida import clave_codigo

    rutas = _dgs_aceptados(ws, project.strip())
    if not rutas:
        try:
            rutas = [r for c in _salidas_de_la_ejecucion(ws, _vinculo_para_leer(ws, project.strip()))
                     for r in sorted(c.glob('*.dgs'))][:1]
        except (AttributeError, OSError, UserError):
            rutas = []
    out: dict[str, float] = defaultdict(float)
    for ruta in rutas:
        try:
            kva, duenos = kva_de_sed_del_dgs(ruta), alimentadores_de(parse_dgs(ruta))
        except (OSError, ValueError):
            continue
        for sed, k in kva.items():
            suyos = duenos.get(('ElmLod', sed)) or set()
            if len(suyos) == 1 and k:
                out[clave_codigo(next(iter(suyos)))] += k
    return dict(out)


def _corregir_por_balance(ws: Workspace, ctx: JobContext, res: list,
                          kva_de: Callable[[str], float | None] | None = None, solo_apartar: bool = False) -> list[str]:
    """039:RF-43: el medidor de cabecera cuyo balance prueba que su hoja está en otra unidad se corrige solo.

    El balance es el de la barra de su SET (RF-27) o, sin ella, el de la potencia instalada de sus SED en la fuente
    cargada (``demanda_medida.escala_por_balance``). La corrección se registra como la del operador (RF-26, en el espacio
    y en el registro de la empresa, RF-39), con su motivo, y se dice; el libro no se toca. Un medidor que ya tiene una
    corrección no se corrige otra vez encima: se dice para revisarlo. Usuario, 2026-12-03, tras L-LL121 (LL101) a 12 MW
    de media con 4,3 MVA de SED: «esto debe ser para todos los medidores que presenten estos casos: hacer análisis y
    balances; no es posible que los alimentadores tengan una potencia como la que se veía en los medidores de los LL».
    Devuelve los medidores corregidos.
    """
    from ...aplicacion.demanda_medida import escala_por_balance, periodo_de_fecha

    if kva_de is None:
        kva_de = _kva_instalado_de(ws, None)
    de_medidor: dict[str, list[dict]] = {}
    for c in correcciones_vigentes(ws, 'correcciones_cabecera'):
        de_medidor.setdefault(str(c.get('medidor') or '').strip(), []).append(c)
    ya = set(de_medidor)
    corregidos: list[str] = []
    for r in res:
        if r.error or r.kw is None or str(r.alimentador).lower().startswith('central '):
            continue
        propuesta = escala_por_balance(r, None if r.escala_propuesta else kva_de(str(r.alimentador)))
        if propuesta is None:
            continue
        if propuesta['balance'] == 'barra':
            prueba = (f"mide {abs(r.kw):,.0f} kW, más que la barra {propuesta.get('barra')} que lo alimenta "
                      f"({propuesta.get('barra_kw'):,.0f} kW)")
        else:
            prueba = (f"lleva de media {propuesta['media_kw']:,.0f} kW, el {100 * propuesta['utilizacion']:,.0f} % de los "
                      f"{propuesta['kva_instalado']:,.0f} kVA de sus SED")
        if r.medidor in ya:
            # 039:RF-49 (Nasca, 2026-12-04): L-LL124 (LL204) tenía su corrección desde 2026-07 y la máxima propia de
            # 2026 cayó el 19-06, sin corregir: 5 348 kW en vez de ~535. La hoja entera está en la otra unidad, así que
            # la corrección que no cubre el mes de la máxima se extiende a toda la hoja y la máxima se lee otra vez.
            mes = periodo_de_fecha(r.fecha) or ''
            propias = de_medidor[r.medidor]
            cubre = any(not str(c.get('desde') or '') or (mes and str(c.get('desde')) <= mes) for c in propias)
            if not cubre and mes and not solo_apartar:
                ultima = propias[-1]
                registrar_correccion_cabecera(
                    ws, r.medidor, float(ultima.get('factor') or 1.0), bool(ultima.get('absoluto', True)), '',
                    f"toda la hoja (039:RF-49): la corrección desde {ultima.get('desde')} no cubría la máxima del {mes}; "
                    + prueba)
                de_medidor[r.medidor] = [*propias, {**ultima, 'desde': ''}]
                corregidos.append(r.medidor)
                ctx.log(f"  {r.alimentador}: {r.medidor} {prueba}: su corrección empezaba en {ultima.get('desde')} y la "
                        f'máxima es de {mes}; se extiende a toda la hoja.')
                continue
        if not propuesta.get('factor') or r.medidor in ya or solo_apartar:
            # 039:RF-50: una máxima que su barra o sus SED no pueden llevar no se calibra (usuario, 2026-12-04: «si
            # existe demanda de medición que un alimentador no podría llevar, no se debía calibrar con eso; para eso
            # existe el balance»). Antes solo se avisaba y LL204, con 5 348 kW, rompió el flujo común de los 13 de Nasca.
            aviso = (f'{r.alimentador}: {r.medidor} {prueba}; '
                     + ('ya tiene una corrección y sigue sin cuadrar' if r.medidor in ya
                        else 'ninguna escala de hoja lo deja creíble')
                     + ': no se calibra hasta corregir su medida; sigue con la demanda que tiene.')
            r.balance_imposible = aviso
            r.avisos.append(aviso)
            ctx.log(f'  aviso: {aviso}')
            continue
        motivo = f'automática por balance: {prueba}'
        registrar_correccion_cabecera(ws, r.medidor, float(propuesta['factor']), True,
                                      str(propuesta.get('desde') or ''), motivo)
        ya.add(r.medidor)
        corregidos.append(r.medidor)
        ctx.log(f"  {r.alimentador}: {r.medidor} {prueba}: su hoja está en otra unidad; se corrige con factor "
                f"{propuesta['factor']:g} y valor absoluto.")
    return corregidos


def _tension_de_sus_barras(ws: Workspace, ctx: JobContext, res: list, libros, periodo: str | None) -> None:
    """021:RF-78 (26-11): las máximas sin tensión en su hoja toman la de la barra de su SET y su nivel, en su registro; y
    039:RF-27 (27-11): la que mide más que esa barra lleva la escala que se propone.

    LL202 y LL203 salían con V (kV) y V (pu) en «—»; la tensión está en los medidores de barra de 10 o 22,9 kV de su
    SET, que el libro de medidores ya da. Sin estructura de la empresa o sin libro de medidores no se supone nada.
    """
    from ...aplicacion.demanda_medida import (DemandaError, barras_de_calibracion, escala_frente_a_su_barra,
                                              leer_medidores_de_barra, maximas, tension_de_su_barra)

    # 039:RF-27: todas, no solo las que no traen tensión: cada alimentador se compara con la barra que lo alimenta.
    faltan = sorted({str(r.alimentador).upper() for r in res
                     if not r.error and not str(r.alimentador).lower().startswith('central ')})
    if not faltan:
        return
    try:
        # Un dato que falta (estructura, libro de medidores) deja la máxima sin la tensión de barra, nunca sin máxima.
        estructura = estructura_del_espacio(ws)
        if estructura is None:
            return
        medidores = leer_medidores_de_barra(_demanda_ruta(ws, 'medidores'), demanda_alias())
        barras, _avisos = barras_de_calibracion(estructura, medidores, faltan, _kv_alimentadores(ws), {})
        barras = [b for b in barras if not getattr(b, 'alta', False) and b.medidores
                  and set(map(str.upper, b.alimentadores)) & set(faltan)]
        pares = [(b.clave, m) for b in barras for m in b.medidores]
        if not pares:
            return
        lecturas = maximas(libros, pares, alias=demanda_alias(), periodo=periodo, cancelado=ctx.cancel.is_set,
                           correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))
    except (DemandaError, UserError, OSError, ValueError) as exc:
        ctx.log(f'  aviso: tensión de las barras de SET no leída: {exc}')
        return
    de_barra = {(r.alimentador, r.medidor): r for r in lecturas}
    tension_de_su_barra(res, barras, de_barra)
    escala_frente_a_su_barra(res, barras, de_barra)                             # 039:RF-27 (27-11)
    for r in res:
        if r.tension_columna and str(r.tension_columna).startswith('barra '):
            ctx.log(f'  {r.alimentador}: tensión de la {r.tension_columna}: {r.tension_kv:,.3f} kV')
        if r.escala_propuesta:
            ctx.log(f'  aviso: {r.avisos[-1]}')


def _potencia_de_su_barra(ws: Workspace, ctx: JobContext, res: list, libros, periodo: str | None,
                          project: str | None) -> None:
    """022:RF-113 con la máxima propia (086:RF-126): los alimentadores de una barra de media sin ninguna potencia propia
    toman la máxima de su barra en el periodo, repartida por sus kVA. Nasca, 2026-12-04: PU202 y PU203 (hojas PU2 y PU3
    solo con tensión) y su barra B-PU2T1 con kW y kVAR. Sin estructura o sin libro de medidores no se supone nada."""
    from ...aplicacion.demanda_medida import (DemandaError, barras_de_calibracion, leer_medidores_de_barra, maxima_de_barra,
                                              maximas, repartir_barra_sin_medida)

    sin = sorted({str(r.alimentador).upper() for r in res
                  if r.error and not str(r.alimentador).lower().startswith('central ')})
    if not sin:
        return
    try:
        estructura = estructura_del_espacio(ws)
        if estructura is None:
            return
        medidores = leer_medidores_de_barra(_demanda_ruta(ws, 'medidores'), demanda_alias())
        todos = sorted({str(r.alimentador).upper() for r in res if not str(r.alimentador).lower().startswith('central ')})
        barras, _avisos = barras_de_calibracion(estructura, medidores, todos, _kv_alimentadores(ws), {})
        barras = [b for b in barras if not getattr(b, 'alta', False) and b.medidores
                  and set(map(str.upper, b.alimentadores)) <= set(sin)]
        pares = [(b.clave, m) for b in barras for m in b.medidores]
        if not pares:
            return
        lecturas = maximas(libros, pares, alias=demanda_alias(), periodo=periodo, cancelado=ctx.cancel.is_set,
                           correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))
    except (DemandaError, UserError, OSError, ValueError) as exc:
        ctx.log(f'  aviso: potencia de las barras de SET no leída: {exc}')
        return
    curva = {(r.alimentador, r.medidor): r.curva for r in lecturas if r.curva}
    info = []
    for b in barras:
        curvas = [curva[(b.clave, m)] for m in b.medidores if curva.get((b.clave, m))]
        mx = maxima_de_barra(curvas, periodo) if len(curvas) == len(b.medidores) else None
        if mx is not None:
            info.append({'clave': b.clave, 'alta': False, 'alimentadores': b.alimentadores, 'medidores': b.medidores,
                         'kw': mx['kw'], 'kvar': mx['kvar'], 'fecha': mx['fecha'].isoformat(sep=' ')})
    for aviso in repartir_barra_sin_medida(res, info, _kva_instalado_de(ws, project)):
        ctx.log(f'  aviso: {aviso}')


def _con_tension_de_la_fuente(res: list, barras: list[dict] | None) -> list[dict]:
    """Cada máxima con la tensión medida que iría a la fuente de su alimentador (021:RF-79, RF-85): la
    regla es del servidor, y 2.4 la muestra tal cual en su campo «Tensión en la fuente»."""
    from ...aplicacion.demanda_medida import tension_medida_de_la_fuente

    out = []
    for r in res:
        d = r.to_dict()
        d['tension_fuente'] = tension_medida_de_la_fuente(d, barras)
        out.append(d)
    return out


def _kv_alimentadores(ws: Workspace) -> dict[str, float]:
    """Tensión nominal de cada alimentador de la entrega (inventario de la ejecución)."""
    ruta = ws.out_dir / 'dataset_inventory.json'
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for f in datos.get('feeders') or []:
        try:
            out[str(f['feeder']).upper()] = float(f['nominal_kv'])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def demanda_centrales_de_barra(ws: Workspace) -> dict:
    """Las centrales térmicas (medidores CT…) del libro de medidores, con su SET, su tensión
    y los alimentadores de esa SET, para que el operador diga si están en la barra o en el
    tramo de un alimentador (022:RF-88). La propuesta: en el tramo, las del perfil
    (``centrales_termicas``, la de Nasca en NA295); en la barra, las demás (CT_PEDREG)."""
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo, leer_medidores_de_barra
    from ...dominio.perfil_empresa import PerfilError, centrales_termicas, datos_perfil

    try:
        filas = leer_medidores_de_barra(_demanda_ruta(ws, 'medidores'), demanda_alias())
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    try:
        perfil = centrales_termicas(datos_perfil())
    except PerfilError:
        perfil = {}
    del_perfil = {clave_codigo(c['generacion']): a for a, c in perfil.items()}
    e = estructura_del_espacio(ws)
    de_set: dict[str, list[str]] = {}
    if e is not None:
        for a in e.alimentadores.values():
            de_set.setdefault(a.set_codigo, []).append(a.codigo)
    # 086:RF-122: todas las SET de la estructura, con sus alimentadores, para elegir la de cada central; la web pone
    # primero las de los alimentadores analizados y dice cuáles no entran.
    sets = ([{'codigo': st.codigo, 'rotulo': st.rotulo, 'zonal': st.zonal, 'alimentadores': sorted(de_set.get(st.codigo, []))}
             for st in sorted(e.sets.values(), key=lambda x: (_numero_de_set(x.codigo), x.codigo))] if e is not None else [])
    out = []
    for m in filas:
        if not m.central:
            continue
        st = (e.set_de_texto(m.siglas) or e.set_de_medidor(m.medidor)) if e is not None else None
        out.append({'medidor': m.medidor, 'kv': m.kv, 'rotulo': m.rotulo,
                    'set': st.codigo if st else '', 'set_rotulo': st.rotulo if st else '',
                    'alimentadores': sorted(de_set.get(st.codigo, [])) if st else [],
                    'tramo': del_perfil.get(clave_codigo(m.medidor), '')})
    return {'centrales': out, 'sets': sets}


def _numero_de_set(codigo: str) -> int:
    """El número del código de una SET («SET» y su número), para ordenar las SET como se leen; sin número, al final."""
    import re

    m = re.search(r'(\d+)', codigo)
    return int(m.group(1)) if m else 10 ** 6


def _demanda_por_barra(ws: Workspace, ctx: JobContext, pares: list[tuple[str, str]],
                       periodo: str | None, centrales_tramo: dict[str, str] | None = None, *,
                       sistema_60kv: bool = False, centrales_set: dict[str, str] | None = None,
                       project: str | None = None) -> dict:
    """La máxima de cada barra de SET con medidor y sus alimentadores en esa fecha y hora
    (022:RF-37 a RF-46). El usuario, el 2026-10-17: «cuando se identifique el máximo valor
    en la barra, los alimentadores de la misma barra se deben calibrar con la misma fecha
    del medidor de barra, con fecha coincidente». Los de una barra sin medidor, con su
    propia máxima (RF-42).
    """
    from collections import defaultdict

    from ...aplicacion.demanda_medida import (DemandaError, balances_de_linea, barras_de_calibracion, centrales_en_su_set,
                                  escala_frente_a_su_barra, leer_medidores_de_barra, leer_medidores_de_linea,
                                  maximas_por_barra, repartir_barra_sin_medida)

    estructura = estructura_del_espacio(ws)
    if estructura is None:
        raise UserError('La máxima por barra necesita la estructura de la empresa: '
                        'súbala en Excel o póngala en el perfil.')
    libros = _libros_de_cabecera(ws, periodo)                          # 025:RF-8
    alias = demanda_alias()

    def duenio(a: str) -> str:
        return a[len('Central '):].strip() if a.lower().startswith('central ') else a

    # 022:RF-88: las centrales en el tramo de un alimentador, las que dice el operador y las
    # del formulario de la central de un alimentador (pares «Central NA295»); se miden con
    # él, en su instante, y no van a la barra.
    en_tramo = {m: duenio(a).upper() for a, m in pares if a.lower().startswith('central ')}
    # Solo las de los alimentadores pedidos: la de Nasca (perfil, NA295) entraba en Chincha
    # y traía la SET 91 a su calibración (DIgSILENT, 2026-10-28).
    del_sistema = {duenio(a).upper() for a, _m in pares if a}
    en_tramo.update({m.strip(): a.strip().upper() for m, a in (centrales_tramo or {}).items()
                     if m.strip() and a.strip().upper() in del_sistema})
    vistos = {m.upper() for _a, m in pares}
    pares = list(pares) + [(f'Central {a}', m) for m, a in en_tramo.items() if m.upper() not in vistos]
    try:
        medidores = leer_medidores_de_barra(_demanda_ruta(ws, 'medidores'), alias)
        alimentadores = sorted({duenio(a).upper() for a, _m in pares if a})
        # 086:RF-122: cada central en la SET que dijo el operador; la de una SET sin alimentadores analizados no entra.
        medidores, fuera = centrales_en_su_set(estructura, medidores, alimentadores, centrales_set, en_tramo)
        barras, avisos = barras_de_calibracion(estructura, medidores, alimentadores,
                                               _kv_alimentadores(ws), en_tramo)
        avisos = fuera + avisos
        balances = []
        if sistema_60kv:                                              # 028:RF-33, RF-34
            balances, de_lt = balances_de_linea(estructura, leer_medidores_de_linea(_demanda_ruta(ws, 'medidores'), alias),
                                                barras, alimentadores)
            avisos = avisos + de_lt
        ctx.log(f'Máxima por barra de SET: {_cuenta(len(barras), "barra", "barras")} con medidor para '
                f'{_cuenta(len(alimentadores), "alimentador", "alimentadores")}' + (f' · {periodo}' if periodo else ''))
        # 027:RF-25: los libros se leen en el proceso del trabajo, no en el de la API.
        avisos_base = list(avisos)
        res, info, avisos, de_barra, instantes = ctx.en_proceso(
            maximas_por_barra, libros, alias, barras, pares, periodo, avisos, comun_60kv=sistema_60kv,
            balances=balances, correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))                    # 039:RF-26
        # 039:RF-43: el balance de cada alimentador (su barra y sus SED) antes de calibrar; lo corregido se lee otra vez.
        escala_frente_a_su_barra(res, barras, {(r.alimentador, r.medidor): r for r in de_barra})
        if _corregir_por_balance(ws, ctx, res, kva_de=_kva_instalado_de(ws, project)):
            res, info, avisos, de_barra, instantes = ctx.en_proceso(
                maximas_por_barra, libros, alias, barras, pares, periodo, list(avisos_base), comun_60kv=sistema_60kv,
                balances=balances, correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))
            # 039:RF-50: la que aun corregida no cuadra queda apartada de la calibración.
            escala_frente_a_su_barra(res, barras, {(r.alimentador, r.medidor): r for r in de_barra})
            _corregir_por_balance(ws, ctx, res, kva_de=_kva_instalado_de(ws, project), solo_apartar=True)
        # 022:RF-113: la barra de media cuyos alimentadores no miden potencia (PU202 y PU203, Nasca) da la suya.
        avisos += repartir_barra_sin_medida(res, info, _kva_instalado_de(ws, project))
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    _tension_en_pu(ws, res)                                                     # 021:RF-74 a RF-76
    if sistema_60kv:
        # 028:RF-31: CHN191, CHN192 y CHN291 no tienen el registro del instante de Chincha: no se
        # les da otra fecha (el sistema tiene una sola), y el operador lo tiene que ver.
        # Si su medición empieza después (CHN191, desde el 24 de julio), se dice: no es un hueco.
        def _sin_registro(r) -> str:
            fechas = [f for f, kw, _q in r.curva or [] if f is not None and kw is not None]
            t = instantes.get(duenio(r.alimentador).upper())
            return (f'{r.alimentador} (su medición empieza el {min(fechas):%Y-%m-%d %H:%M})'
                    if fechas and t and min(fechas) > t else r.alimentador)

        sin_registro = sorted({_sin_registro(r) for r in res if r.error})
        if sin_registro:
            avisos.append(f'{", ".join(sin_registro)}: sin registro en el instante del sistema; '
                          'no se calibran con él: revise su medición.')
    for aviso in avisos:
        ctx.log(f'  aviso: {aviso}')
    with ws.lock:
        ws.curvas_cabecera = {ctx.job.id: {r.medidor: {'curva': r.curva, 'fuera': r.fuera_de_curva,
                                                       'alimentador': r.alimentador}
                                           for r in list(res) + list(de_barra) if r.curva}}
        ws.criterio_cabecera = {ctx.job.id: {'periodo': periodo, 'instante': None,
                                             'instantes': instantes}}
    return {'resultados': _con_tension_de_la_fuente(res, info), 'cancelado': False, 'periodo': periodo,
            'instante': None, 'por_barra': True, 'barras': info, 'avisos': avisos,
            'ambito': 'sistema' if sistema_60kv else 'set',                    # 028:RF-43
            'sistema_60kv': ({'fecha': next(iter(x['fecha'] for x in info), None),
                              # 028:RF-36: la demanda del sistema: lo neto de sus barras más lo que generan sus centrales.
                              'total_kw': (sum(x['kw'] or 0.0 for x in info if x['alta'])
                                           + sum(c['kw'] or 0.0 for x in info for c in x['centrales'])
                                           + sum(r.kw or 0.0 for r in res if r.alimentador.lower().startswith('central ')))}
                             if sistema_60kv else None)}


# Puntos de la curva que se envían a la web: con ~1 000 px de gráfica, más no se distinguen.
CURVA_MAX_PUNTOS = 2000


def demanda_curva(ws: Workspace, job_id: str, medidor: str, desde: datetime | None = None,
                  hasta: datetime | None = None) -> dict:
    """Curva de un medidor de la última máxima buscada, entera o por tramo (spec 006,
    RF-31, RF-32, RF-35, RF-38, RF-39). ``LookupError`` si no está: la API da 404."""
    from ...aplicacion.demanda_medida import clave_codigo, reducir_curva

    with ws.lock:
        curvas = ws.curvas_cabecera.get(job_id)
    if curvas is None:
        raise LookupError('La curva no es de la última máxima buscada: vuelva a buscarla.')
    clave = clave_codigo(medidor)
    nombre = next((m for m in curvas if m == medidor), None) or         next((m for m in curvas if clave_codigo(m) == clave), None)
    if nombre is None:
        raise LookupError(f'El medidor {medidor} no tiene curva en la última máxima buscada.')
    curva = curvas[nombre]['curva']
    tramo = reducir_curva(curva, desde, hasta, max_puntos=len(curva) or 1)
    puntos = reducir_curva(tramo, max_puntos=CURVA_MAX_PUNTOS)
    pico = max(curva, key=lambda p: p[1])
    return {'medidor': nombre, 'inicio': curva[0][0].isoformat(), 'fin': curva[-1][0].isoformat(),
            'maxima': {'fecha': pico[0].isoformat(), 'kw': pico[1]},
            'puntos': [[f.isoformat(), kw, kvar] for f, kw, kvar in puntos],
            'total': len(tramo), 'reducida': len(puntos) < len(tramo),
            'fuera_de_curva': curvas[nombre]['fuera']}


def demanda_medidores_externos(ws: Workspace, red: list[str]) -> dict:
    """Medidores del libro cuyo alimentador no es de la red (021:RF-26), y las centrales
    que guarda el perfil (021:RF-27).

    La red son los alimentadores del proyecto (``red``) y, si hay una entrada cargada, los
    de la entrada. En el libro de una distribuidora real la central de Nasca sale como CTBarra,
    CTLADOSET y CTLADOCARGA: no se reconoce por el nombre, sino porque no es ninguno de
    los alimentadores de la red.
    """
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo, leer_medidores
    from ...dominio.naming import feeder_short_name
    from ...dominio.perfil_empresa import PerfilError, centrales_termicas, datos_perfil

    de_la_red = {clave_codigo(a) for a in red if a.strip()}
    if ws.dataset is not None:
        de_la_red |= {clave_codigo(feeder_short_name(f)) for f in ws.dataset.feeder_ids()}
    try:
        filas = leer_medidores(_demanda_ruta(ws, 'medidores'), demanda_alias())
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    grafias = _grafias(ws)                                                      # 022:RF-81
    de_la_red |= {clave_codigo(e) for a in list(de_la_red) for e in grafias(a)}
    externos = [{'alimentador': m.alimentador, 'medidor': m.medidor} for m in filas
                if clave_codigo(m.alimentador) not in de_la_red]
    try:
        centrales, aviso = centrales_termicas(datos_perfil()), None
    except PerfilError as exc:
        centrales, aviso = {}, str(exc)
    return {'medidores': externos, 'centrales_perfil': centrales, 'aviso_perfil': aviso}


def demanda_central(ws: Workspace, job_id: str, *, alimentador: str, cabecera: str,
                    generacion: str, llegada: str, salida: str) -> dict:
    """Máxima de demanda de un alimentador con central, con las curvas de la última
    máxima buscada (021:RF-28 a RF-34). Es memoria, no libros: una fracción de segundo.
    ``LookupError`` si falta una curva: la API da 404."""
    from ...aplicacion.demanda_medida import clave_codigo, demanda_con_central

    with ws.lock:
        curvas = ws.curvas_cabecera.get(job_id)
    if curvas is None:
        raise LookupError('La curva no es de la última máxima buscada: vuelva a buscarla.')

    def curva(medidor: str) -> list:
        nombre = next((m for m in curvas if clave_codigo(m) == clave_codigo(medidor)), None)
        if nombre is None:
            raise LookupError(f'El medidor {medidor} no está en la última máxima buscada: '
                              'búsquela con los de la central.')
        return curvas[nombre]['curva']

    criterio = ws.criterio_cabecera.get(job_id) or {}
    # 022:RF-40: con la máxima por barra, el instante de la barra de su alimentador.
    instante = (criterio.get('instantes') or {}).get(alimentador) or criterio.get('instante')
    res = demanda_con_central(curva(cabecera), curva(generacion), curva(llegada), curva(salida),
                              criterio.get('periodo'), instante)
    return {'alimentador': alimentador, 'cabecera': cabecera, 'generacion': generacion,
            'llegada': llegada, 'salida': salida, **res.to_dict()}


def demanda_curva_central(ws: Workspace, job_id: str, *, alimentador: str, cabecera: str,
                          generacion: str, llegada: str, salida: str,
                          desde: datetime | None = None, hasta: datetime | None = None) -> dict:
    """Curva de la demanda de un alimentador con central (021:RF-47, RF-48), con la forma
    de la de un medidor; la máxima es la de la demanda, el objetivo del ajuste."""
    from ...aplicacion.demanda_medida import clave_codigo, curva_de_demanda, reducir_curva

    with ws.lock:
        curvas = ws.curvas_cabecera.get(job_id)
    if curvas is None:
        raise LookupError('La curva no es de la última máxima buscada: vuelva a buscarla.')

    def curva(medidor: str) -> list:
        nombre = next((m for m in curvas if clave_codigo(m) == clave_codigo(medidor)), None)
        if nombre is None:
            raise LookupError(f'El medidor {medidor} no está en la última máxima buscada.')
        return curvas[nombre]['curva']

    criterio = ws.criterio_cabecera.get(job_id) or {}
    instante = (criterio.get('instantes') or {}).get(alimentador) or criterio.get('instante')
    puntos, res = curva_de_demanda(curva(cabecera), curva(generacion), curva(llegada), curva(salida),
                                   criterio.get('periodo'), instante)
    if not puntos:
        raise LookupError(f'{alimentador}: sin demanda con la central ({res.error}).')
    tramo = reducir_curva(puntos, desde, hasta, max_puntos=len(puntos) or 1)
    reducidos = reducir_curva(tramo, max_puntos=CURVA_MAX_PUNTOS)
    return {'medidor': f'Demanda {alimentador}', 'inicio': puntos[0][0].isoformat(),
            'fin': puntos[-1][0].isoformat(),
            # La máxima marcada es la del objetivo (RF-48), que descarta las transferencias.
            'maxima': {'fecha': (res.fecha or '').replace(' ', 'T'), 'kw': res.demanda_kw}
            if res.fecha else {'fecha': max(puntos, key=lambda p: p[1])[0].isoformat(),
                               'kw': max(p[1] for p in puntos)},
            'puntos': [[f.isoformat(), kw, kvar] for f, kw, kvar in reducidos],
            'total': len(tramo), 'reducida': len(reducidos) < len(tramo), 'fuera_de_curva': 0}


def propietarios_de_sed(ws: Workspace) -> dict[str, set[str]]:
    """Los alimentadores de la red cargada en que está cada SED, por su nombre corto (038:RF-1; 105:RF-34).

    Se calcula una vez por red: un plan cruza por alimentador y la evolución de los clientes fijos lo consulta.
    """
    from ...dominio.model import extract_sed_code

    # Un plan llama este cruce por alimentador: no releer toda la red por cada uno (P2).
    with ws.lock:
        dataset = ws.dataset
        cache = ws._sed_owners_cache
        if cache is not None and cache[0] is dataset:
            nombres = cache[1]
        else:
            propietarios: dict[str, set[str]] = {}
            for (section, device), row in getattr(dataset, 'customer_loads', {}).items():
                sed = extract_sed_code(row.get('CustomerNumber', ''), device, section)
                owner = dataset.section_owner.get(section)
                if sed and owner:
                    propietarios.setdefault(sed, set()).add(owner)
            redes = {owner for owners in propietarios.values() for owner in owners}
            cortos_por_red = {owner: feeder_short_name(owner) for owner in redes}
            nombres = {}
            for sed, owners in propietarios.items():
                cortos = {cortos_por_red[owner] for owner in owners}
                # Dos NetworkID distintos con el mismo nombre corto siguen siendo ambiguos.
                nombres[sed] = cortos if len(cortos) == len(owners) else owners
            ws._sed_owners_cache = (dataset, nombres)
    return nombres


def _cruzar_clientes_en_red(ws: Workspace, clientes, suministros, libro=None):
    """038:RF-1: una pasada por fuente; la pertenencia precede al filtro por radial.

    091:RF-9: con ``libro``, el que no está en el libro de suministros se busca en su hoja.
    """
    from ...aplicacion.demanda_medida import DemandaError, completar_desde_hojas, cruzar, reconciliar_radiales

    cruzados, aparte = cruzar(clientes, suministros)
    nombres = propietarios_de_sed(ws)
    if libro is not None:
        try:
            de_su_hoja, aparte = completar_desde_hojas(aparte, libro, nombres)   # 091:RF-9
            cruzados = cruzados + de_su_hoja
        except (DemandaError, OSError):
            pass                        # el libro ya se leyó; sin sus hojas siguen aparte, con su motivo
    cruzados, ambiguos = reconciliar_radiales(cruzados, nombres, _set_de_alimentador(ws))          # 038:RF-9
    return cruzados, aparte + ambiguos


def _set_de_alimentador(ws: Workspace):
    """038:RF-9: la SET de un alimentador según la estructura de la empresa, o ``None`` si no se sabe."""
    try:
        estructura = estructura_del_espacio(ws)
    except Exception:                                   # noqa: BLE001 # justificado: sin estructura, se dice sin la SET
        return None
    if estructura is None:
        return None

    def set_de(alimentador: str) -> str | None:
        s = estructura.set_de(feeder_short_name(alimentador) or alimentador)
        return getattr(s, 'codigo', None) if s is not None else None
    return set_de


#: 039:RF-1: criterio de todas las fijas de la tabla cruzada; por defecto, coincidente.
CRITERIO_COINCIDENTE, CRITERIO_MAXIMO_MES = 'coincidente', 'maximo_mes'
#: 039:RF-32: la máxima del año de cada fija, de la evolución de los clientes fijos (105), en la tabla cruzada.
VALOR_MAXIMO_ANIO = 'maximo_anio'
CRITERIOS_FIJAS = (CRITERIO_COINCIDENTE, CRITERIO_MAXIMO_MES)


def _criterio_fijas(criterio: str | None) -> str:
    c = (criterio or CRITERIO_COINCIDENTE).strip()
    if c not in CRITERIOS_FIJAS:
        raise UserError(f'Criterio de las fijas «{c}»: es «{CRITERIO_COINCIDENTE}» o '
                        f'«{CRITERIO_MAXIMO_MES}».')
    return c


def criterios_por_alimentador(por_alimentador: dict[str, str] | None) -> dict[str, str]:
    """039:RF-7: el criterio de cada alimentador marcado, por su código en mayúsculas; los demás, el general."""
    return {str(a).strip().upper(): _criterio_fijas(c) for a, c in (por_alimentador or {}).items() if str(a).strip()}


def criterio_de(alimentador: str, general: str, por_alimentador: dict[str, str] | None) -> str:
    """039:RF-7, RF-8: el del alimentador si se marcó; si no, el general del selector."""
    return (por_alimentador or {}).get(str(alimentador).strip().upper(), general)


#: 039:RF-12, RF-14: el criterio de la fila del cliente que el operador subió «a su máxima».
CRITERIO_A_SU_MAXIMA = 'a_su_maxima'


def clientes_a_su_maxima(ws: Workspace, explicitos: list[str] | None = None) -> set[str]:
    """039:RF-16, RF-22: los códigos marcados, comparables (``clave_codigo``); sin lista, los del espacio."""
    from ...aplicacion.demanda_medida import clave_codigo

    codigos = ws.fijas_a_su_maxima if explicitos is None else explicitos
    return {k for k in (clave_codigo(c) for c in codigos or []) if k}


def guardar_a_su_maxima(ws: Workspace, codigos: list[str]) -> dict:
    """039:RF-13, RF-15: la selección «a su máxima» queda en el espacio y vuelve al reabrir la web."""
    limpios = list(dict.fromkeys(str(c).strip() for c in codigos or [] if str(c).strip()))
    with ws.lock:
        ws.fijas_a_su_maxima = limpios
        ws.save()
    return {'a_su_maxima': limpios}


#: 039:RF-24: el origen de una corrección del medidor deducida por la calibración; la del operador lleva «operador».
ORIGEN_AUTOMATICO = 'automatico'
ORIGEN_OPERADOR = 'operador'


def registrar_correccion_medidor(ws: Workspace, codigo: str, factor: float, desde: str, motivo: str = '', *,
                                 origen: str = ORIGEN_OPERADOR, evidencia: dict | None = None) -> dict:
    """039:RF-23: una corrección fechada del factor del medidor de un cliente, en el espacio; el libro no se toca.

    Vale desde el mes ``desde`` (``AAAA-MM``) y multiplica EA, ERI, POT y su registro (004:RF-111: con el FM anterior,
    ``factor_propuesto``). Con factor 1 se anula. Se guarda con su fecha; la última registrada manda. 039:RF-24: con su
    ``origen`` (la del operador, o la deducida por la calibración) y, si la hay, la ``evidencia`` que la justifica.
    """
    codigo = str(codigo or '').strip()
    if not codigo:
        raise UserError('Indique el cliente de la corrección.')
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', str(desde or '').strip()):
        raise UserError('La corrección necesita su mes de inicio (AAAA-MM).')
    if not (isinstance(factor, (int, float)) and math.isfinite(factor) and 0 < factor <= 100):
        raise UserError('El factor de la corrección debe ser un número positivo.')
    fila = {'codigo': codigo, 'factor': float(factor), 'desde': str(desde).strip(), 'motivo': str(motivo or '').strip(),
            'registrada': datetime.now().isoformat(timespec='seconds'), 'origen': origen or ORIGEN_OPERADOR}
    fila['evidencia'] = dict(evidencia) if evidencia else None
    with ws.lock:
        ws.correcciones_medidor = [*ws.correcciones_medidor, fila]
        ws.save()
    _al_registro_de_empresa('correcciones_medidor', fila)                                     # 039:RF-39
    return {'correcciones': correcciones_vigentes(ws, 'correcciones_medidor')}


#: 039:RF-39: las listas de correcciones de medidores que son de la empresa y no del espacio.
CORRECCIONES_DE_EMPRESA = ('correcciones_cabecera', 'correcciones_medidor')


def _registro_de_empresa() -> Path:
    """039:RF-39: el fichero de las correcciones de los medidores de la empresa del perfil, común a todos los espacios."""
    from ...dominio.perfil_empresa import PerfilError, datos_perfil
    from ...dominio.runtime_paths import raiz_componente

    try:
        datos = datos_perfil()
    except PerfilError:
        datos = {}
    clave = re.sub(r'[^A-Za-z0-9_-]+', '_', str(datos.get('codigo_empresa') or datos.get('empresa') or 'sin_perfil'))
    return raiz_componente('_empresa', 'CSG_EMPRESA_DATA') / f'{clave}_correcciones.json'


def _espacios_para_el_registro() -> list[Path]:
    """Los ``workspace.json`` de las carpetas de datos de la web (la propia y la heredada), para el primer llenado."""
    from ...dominio.runtime_paths import raiz_datos_web, raiz_de_datos_heredados

    raices = {raiz_datos_web(), raiz_de_datos_heredados() / 'output' / 'web'}
    return sorted({f for r in raices if r.is_dir() for f in r.glob('*/workspace.json')})


def _leer_registro_de_empresa() -> dict[str, list[dict]]:
    """039:RF-39: el registro común; la primera vez se llena con las correcciones ya registradas en los espacios."""
    ruta = _registro_de_empresa()
    if ruta.is_file():
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
            return {k: [dict(x) for x in datos.get(k) or [] if isinstance(x, dict)] for k in CORRECCIONES_DE_EMPRESA}
        except (OSError, ValueError):
            pass
    registro: dict[str, list[dict]] = {k: [] for k in CORRECCIONES_DE_EMPRESA}
    for f in _espacios_para_el_registro():
        try:
            d = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for k in CORRECCIONES_DE_EMPRESA:
            registro[k] += [dict(x) for x in d.get(k) or [] if isinstance(x, dict)]
    registro = {k: _sin_repetir(v) for k, v in registro.items()}
    _escribir_registro_de_empresa(registro)
    return registro


def _sin_repetir(filas: list[dict]) -> list[dict]:
    """Por la fecha de registro (la última manda, RF-26) y sin la misma corrección dos veces."""
    vistas, out = set(), []
    for x in sorted(filas, key=lambda y: str(y.get('registrada') or '')):
        clave = json.dumps(x, sort_keys=True, ensure_ascii=False, default=str)
        if clave not in vistas:
            vistas.add(clave)
            out.append(x)
    return out


def _escribir_registro_de_empresa(registro: Mapping[str, list[dict]]) -> None:
    ruta = _registro_de_empresa()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, {k: list(registro.get(k) or []) for k in CORRECCIONES_DE_EMPRESA})


def _al_registro_de_empresa(lista: str, fila: dict) -> None:
    registro = _leer_registro_de_empresa()
    registro[lista] = _sin_repetir([*registro.get(lista, []), dict(fila)])
    _escribir_registro_de_empresa(registro)


def correcciones_vigentes(ws: Workspace, lista: str) -> list[dict]:
    """039:RF-39: las del espacio y las del registro común de la empresa, por fecha de registro: las que usa toda
    calibración. El 2026-12-01 la del sistema Nasca corrió en otro espacio y no vio las de L-LL122 y L-LL123."""
    with ws.lock:
        propias = [dict(x) for x in getattr(ws, lista) or []]
    try:
        comunes = _leer_registro_de_empresa().get(lista, [])
    except OSError:
        comunes = []
    return _sin_repetir([*comunes, *propias])


def registrar_correccion_cabecera(ws: Workspace, medidor: str, factor: float, absoluto: bool, desde: str = '',
                                  motivo: str = '') -> dict:
    """039:RF-26: la corrección del operador de un medidor de cabecera, en el espacio; el libro no se toca.

    Multiplica P, Q y S de sus registros por ``factor`` y, con ``absoluto``, toma su valor absoluto, desde el mes
    ``desde`` (``AAAA-MM``; vacío, todos). La última registrada de ese medidor manda; factor 1 sin absoluto la anula. El
    26-11, LL203 (L-LL123) daba 31 078 kW de máxima: el medidor registraba diez veces de más y con el signo cambiado.
    """
    medidor = str(medidor or '').strip()
    if not medidor:
        raise UserError('Indique el medidor de cabecera que corrige.')
    desde = str(desde or '').strip()
    if desde and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', desde):
        raise UserError('El mes de inicio de la corrección es AAAA-MM, o vacío para todos los registros.')
    if not (isinstance(factor, (int, float)) and math.isfinite(factor) and 0 < factor <= 100):
        raise UserError('El factor de la corrección debe ser un número positivo.')
    fila = {'medidor': medidor, 'factor': float(factor), 'absoluto': bool(absoluto), 'desde': desde,
            'motivo': str(motivo or '').strip(), 'registrada': datetime.now().isoformat(timespec='seconds')}
    with ws.lock:
        ws.correcciones_cabecera = [*ws.correcciones_cabecera, fila]
        ws.save()
    _al_registro_de_empresa('correcciones_cabecera', fila)                                    # 039:RF-39
    return {'correcciones': correcciones_vigentes(ws, 'correcciones_cabecera')}


def correcciones_cabecera(ws: Workspace) -> dict:
    """039:RF-26: las correcciones de los medidores de cabecera registradas en el espacio."""
    return {'correcciones': correcciones_vigentes(ws, 'correcciones_cabecera')}            # 039:RF-39


def correcciones_medidor(ws: Workspace) -> dict:
    """039:RF-23: las correcciones del factor de medidor registradas en el espacio."""
    with ws.lock:
        return {'correcciones': list(ws.correcciones_medidor)}


def _corregir_cliente(ws: Workspace, c, mes: str | None) -> dict | None:
    """039:RF-23: aplica al cliente su corrección vigente del factor de su medidor y la devuelve para la fila."""
    from ...aplicacion.demanda_medida import aplicar_correccion, correccion_vigente

    with ws.lock:
        correccion = correccion_vigente(correcciones_vigentes(ws, 'correcciones_medidor'), c.codigo, mes)
    if correccion is None or aplicar_correccion(c, correccion) is None:
        return None
    return correccion


def _registro_corregido(reg, correccion: dict | None):
    """039:RF-23: el registro ``(fecha, kVAR, kW)`` de una fija por el factor de su corrección."""
    if not reg or not correccion:
        return reg
    f = float(correccion['factor'])
    return (reg[0], None if reg[1] is None else reg[1] * f, None if reg[2] is None else reg[2] * f)


def _anotar_medidor(fila: dict, cambios_fm: dict, correccion: dict | None, avisos: list[str]) -> None:
    """004:RF-111, 039:RF-23: en la fila del cliente, su aviso FM_CAMBIADO y la corrección que se le aplicó."""
    from ...aplicacion.demanda_medida import clave_codigo

    if correccion:
        fila['correccion_medidor'] = correccion
    cambio = cambios_fm.get(clave_codigo(fila.get('codigo')))
    if cambio:
        fila['fm_cambiado'] = cambio
        if not correccion and cambio['texto'] not in avisos:
            avisos.append(cambio['texto'])


def _fm_cambiados(ws: Workspace, libro: Path, mes: str | None, codigos: list[str]) -> dict[str, dict]:
    """004:RF-111: cliente (``clave_codigo``) → su aviso FM_CAMBIADO frente al libro del mes anterior, si lo hay."""
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo, fm_cambiados

    if not mes or not codigos or not re.fullmatch(r'\d{4}-\d{2}', mes):
        return {}
    anio, numero_mes = int(mes[:4]), int(mes[5:7])
    anterior = f'{anio - 1}-12' if numero_mes == 1 else f'{anio}-{numero_mes - 1:02d}'
    try:
        libro_anterior = _demanda_ruta(ws, 'clientes', periodo=anterior)
        if Path(libro_anterior) == Path(libro):
            return {}
        cambios = fm_cambiados(libro, libro_anterior, mes, anterior, codigos)
    except (DemandaError, UserError, OSError, ValueError):
        return {}
    return {clave_codigo(x['codigo']): x for x in cambios}


def _evolucion_del_anio(ws: Workspace, alimentador: str, anio: str) -> dict:
    """039:RF-31: la evolución de los clientes fijos (105) de un alimentador en los doce meses de un año: la guardada si
    sus libros no cambiaron; si no, se calcula una vez y se guarda en el espacio (``clientes_fijos/anual_*.json``)."""
    from ...adaptadores.evolucion_clientes import FuentesEvolucion, calcular_evolucion

    desde, hasta = f'{anio}-01', f'{anio}-12'
    meta = ws.demanda.get('clientes') or {}
    firma = sorted((str(x.get('mes')), str(x.get('path') or x.get('relativa') or ''), x.get('mtime_ns'))
                   for x in meta.get('catalogo') or [] if x.get('activo') and str(x.get('mes') or '').startswith(anio))
    ruta = ws.root / 'clientes_fijos' / f'anual_{nombre_seguro(alimentador)}_{anio}.json'
    try:
        guardada = json.loads(ruta.read_text(encoding='utf-8'))
        if guardada.get('firma') == json.loads(json.dumps(firma, default=str)):
            return guardada['datos']
    except (OSError, ValueError, KeyError):
        pass
    # Las mismas fuentes que la evolución de la web (``evolucion_fijas.fuentes``), sin la cabecera; se arman aquí porque
    # ese módulo depende de este.
    if not meta or not Path(str(meta.get('path', ''))).exists():
        raise UserError('Falta el libro o la carpeta de clientes importantes.')
    f = FuentesEvolucion(
        clientes=Path(meta['path']), suministros=_demanda_ruta(ws, 'suministros'),
        patron=perfil_de(ws).patron_libro_clientes, asignaciones=meta.get('asignaciones') or {},
        seds_red=propietarios_de_sed(ws) if getattr(ws, 'dataset', None) is not None else None)
    datos = calcular_evolucion(f, [alimentador], desde, hasta).datos
    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, {'firma': firma, 'datos': datos})
    return datos


def maxima_del_anio(ws: Workspace, codigo: str, anio: str, alimentador: str) -> dict | None:
    """039:RF-31: la máxima de todo el año de un cliente fijo, de la evolución de los clientes fijos (105:RF-5): el mes de
    mayor P máxima, con su fecha y hora y la Q en ese instante; ``None`` si la evolución no lo trae.

    Usuario (2026-11-27, PA217): «este dato se podría sacar de la evolución de demanda de los clientes fijos; debería ser
    para cualquier cliente fijo cada vez que se llame el trabajo». SE30940 (700064806) tenía 3,8 MW de máxima en 2026 y
    la calibración, con la del mes de la máxima de cabecera, la dejaba por debajo.
    """
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo

    try:
        datos = _evolucion_del_anio(ws, alimentador, anio)
    except (UserError, DemandaError, OSError, ValueError):
        return None
    cliente = next((c for c in datos.get('clientes') or [] if clave_codigo(c.get('codigo')) == clave_codigo(codigo)
                    or clave_codigo(codigo) in {clave_codigo(a) for a in c.get('anteriores') or []}), None)
    meses = [m for m in (cliente or {}).get('meses') or [] if m.get('p_max') is not None
             and str(m.get('mes') or '').startswith(anio)]
    if not meses:
        return None
    m = max(meses, key=lambda x: x['p_max'])
    return {'p_kw': float(m['p_max']), 'q_kvar': m.get('q_en_p_max'), 'fecha': m.get('fecha_p_max'), 'mes': m.get('mes')}


def _valor_del_anio(ws: Workspace, codigo: str, mes: str | None, alimentador: str | None) -> dict | None:
    """039:RF-32: la máxima del año de una fija para su columna de la tabla cruzada (P, Q, fecha y de dónde sale)."""
    anual = (maxima_del_anio(ws, codigo, mes[:4], alimentador)
             if mes and mes[:4].isdigit() and alimentador else None)
    if anual is None:
        return None
    try:
        fecha = datetime.fromisoformat(str(anual['fecha'])).strftime('%d/%m/%Y %H:%M')
    except (TypeError, ValueError):
        fecha = str(anual['fecha'] or '')
    return {'p_kw': anual['p_kw'], 'q_kvar': anual['q_kvar'], 'fecha': fecha, 'metodo': 'evolución de los fijos'}


def _a_su_maxima_del_anio(ws: Workspace, c, anio: str | None, alimentador: str | None, reg_max: dict,
                          avisos: list[str]) -> None:
    """039:RF-31 (amplía RF-12): el cliente marcado va con su máxima de todo el año, de la evolución de los clientes fijos;
    sin ella, con la del mes (RF-12), y se dice."""
    anual = (maxima_del_anio(ws, c.codigo, anio[:4], alimentador)
             if anio and anio[:4].isdigit() and alimentador else None)
    if anual is None:
        _a_su_maxima(c, reg_max, avisos)
        if anio:
            avisos.append(f'{c.codigo}: sin su evolución de {anio[:4]}: va con su máxima del mes.')
        return
    c.pot = anual['p_kw']
    # La fecha como la dan los registros de la tabla (``registros_de_maxima``): «01/07/2026 02:15».
    try:
        c.fecha_registro = datetime.fromisoformat(str(anual['fecha'])).strftime('%d/%m/%Y %H:%M')
    except (TypeError, ValueError):
        c.fecha_registro = str(anual['fecha'] or '')
    c.q_registro_kvar = anual['q_kvar']
    c.p_registro_kw = None
    avisos.append(f"{c.codigo}: a su máxima del año {anio[:4]}: {anual['p_kw']:,.1f} kW el {anual['fecha']}.")


def _a_su_maxima(c, reg_max: dict, avisos: list[str]) -> None:
    """039:RF-12, RF-20: el cliente marcado con el registro de su POT del mes (RF-2), sin kW del instante.

    Sin hoja, o sin su POT en ella, no hay registro: va con su POT y su EA/ERI del mes (004:RF-66)
    y se dice; no bloquea.
    """
    reg = reg_max.get(c.codigo)
    if reg:
        c.fecha_registro, c.q_registro_kvar, c.p_registro_kw = reg[0], reg[1], None
        return
    c.fecha_registro, c.q_registro_kvar, c.p_registro_kw = '', None, None
    avisos.append(f'{c.codigo}: a su máxima sin el registro de su POT en una hoja de 15 minutos; va con su '
                  'POT y su EA/ERI del mes.')


def _valor_fija(fila: dict, reg, en_el_instante: bool, obj, fp_min) -> dict | None:
    """039:RF-9: la P y la Q de una fija con un registro, con la misma cuenta del ajuste."""
    from ...dominio.ajuste_cabecera import derivacion_cliente

    fecha, q, p = reg if reg else ('', None, None)
    d = derivacion_cliente({**fila, 'fecha_registro': fecha, 'q_registro_kvar': q,
                            'p_registro_kw': p if en_el_instante else None}, obj.tan_phi, obj.fp, fp_min)
    if d is None:
        return None
    return {'p_kw': d['p_kw'], 'q_kvar': d['q_kvar'], 'fecha': d.get('fecha'), 'metodo': d['metodo']}


def _evidencia_fijas(ws: Workspace, job_id: str | None, periodo: str | None, clientes: list[dict],
                     medidor: str) -> dict[str, dict]:
    """015:RF-73 (a): cliente → los registros de su mes en que mide más que la cabecera de su alimentador.

    La cabecera es la curva de la máxima buscada (``ws.curvas_cabecera``) y el cliente, la de su hoja de 15 minutos del
    libro del mes. Sin una de las dos no hay evidencia y no se para: el guion sigue con las otras pruebas.
    """
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo, curvas_de_clientes
    from ...dominio.ajuste_cabecera import cliente_supera_cabecera

    codigos = [str(c.get('codigo') or '').strip() for c in clientes if str(c.get('codigo') or '').strip()]
    if not codigos or not medidor:
        return {}
    with ws.lock:
        curvas_cab = dict((ws.curvas_cabecera or {}).get(job_id or '') or {})
    nombre = next((m for m in curvas_cab if clave_codigo(m) == clave_codigo(medidor)), None)
    cabecera = (curvas_cab.get(nombre) or {}).get('curva') if nombre else None
    if not cabecera:
        return {}
    try:
        libro = _demanda_ruta(ws, 'clientes', periodo=periodo)
        curvas, _avisos = curvas_de_clientes(libro, codigos, mes=periodo)
    except (DemandaError, UserError, OSError, ValueError):
        return {}
    from ...aplicacion.demanda_medida import correccion_vigente
    from ...dominio.ajuste_cabecera import diagnostico_fija_imposible

    # 039:RF-24 (c): las cabeceras de los otros alimentadores del mismo trabajo (la misma SET o el mismo sistema). Solo
    # las de un alimentador: la de una barra de SET suma a todos y el cliente siempre cabría en ella.
    propio = clave_codigo((curvas_cab.get(nombre) or {}).get('alimentador') or '')
    vecinas = {str(v['alimentador']): v['curva'] for m, v in curvas_cab.items()
               if m != nombre and isinstance(v, dict) and v.get('curva') and v.get('alimentador')
               and clave_codigo(v['alimentador']) != propio}
    filas = {clave_codigo(c.get('codigo')): c for c in clientes if c.get('codigo')}
    out: dict[str, dict] = {}
    for codigo, curva in curvas.items():
        with ws.lock:
            correccion = correccion_vigente(correcciones_vigentes(ws, 'correcciones_medidor'), codigo, periodo)           # 039:RF-23
        if correccion:
            f = float(correccion['factor'])
            curva = [(t, kw * f, None if q is None else q * f) for t, kw, q in curva]
        fila = filas.get(clave_codigo(codigo)) or {}
        # 039:RF-24: antes de dar la fija por imposible, su causa; la corrección registrada manda (039:RF-23): con
        # una, aunque sea la anulación con factor 1, no se deduce otra.
        # 039:RF-36: la reasignación, solo al alimentador en que otra fuente pone al cliente: el radial del libro
        # comercial cuando difiere del de la red (038:RF-2), que es el que manda en el cruce.
        otros = [a for a in (fila.get('radial_libro'), fila.get('radial')) if a and clave_codigo(a) != propio]
        diag = diagnostico_fija_imposible(codigo, curva, cabecera, vecinas=vecinas, candidatos=otros,
                                          cambio_fm=None if correccion else fila.get('fm_cambiado'))
        if diag is None:
            continue
        if diag['accion'] in ('mantener_fija', 'revisar_equivalencia'):                        # 039:RF-35, RF-42
            out[codigo] = {'diagnostico': diag}
            continue
        if diag['accion'] == 'corregir_factor':
            registro = _corregir_fila_automaticamente(ws, fila, codigo, periodo, diag)
            out[codigo] = {'diagnostico': {**diag, 'correccion': registro}}
            continue
        if diag['accion'] == 'excluir_registros':
            _reparar_registro_excluido(fila, diag)
            out[codigo] = {'diagnostico': diag}
            continue
        if diag['accion'] == 'proponer_reasignacion':
            fila['reasignacion_propuesta'] = {'alimentador': diag['alimentador'], 'texto': diag['texto']}
        out[codigo] = {'supera_cabecera': cliente_supera_cabecera(curva, cabecera), 'diagnostico': diag}
    return out


def _corregir_fila_automaticamente(ws: Workspace, fila: dict, codigo: str, periodo: str | None, diag: dict) -> dict:
    """039:RF-24 (a): registra la corrección deducida del FM (origen «automático») y la aplica a la fila del cliente.

    Se registra como la del operador (039:RF-23), con su motivo y su evidencia: se ve en la web y se revierte con otra
    corrección (factor 1), que manda por ser la última.
    """
    cambio = diag.get('cambio_fm') or {}
    cab = diag.get('cabecera') or {}
    evidencia = {k: cambio.get(k) for k in ('fm_anterior', 'fm_actual', 'medidor_anterior', 'medidor_actual',
                                            'dia_anterior', 'kwh_anterior', 'dia', 'kwh', 'salto_energia', 'razon_fm')}
    evidencia.update(cabecera_kwh_anterior=cab.get('kwh_anterior'), cabecera_kwh=cab.get('kwh'),
                     cabecera_razon=cab.get('razon'), cabecera_estable=cab.get('estable'),
                     registros_sobre_la_cabecera=diag.get('registros'), exceso_max_kw=diag.get('exceso_max_kw'))
    hecho = registrar_correccion_medidor(ws, codigo, float(diag['factor']), str(periodo), diag['texto'],
                                         origen=ORIGEN_AUTOMATICO, evidencia=evidencia)
    fila_corr = hecho['correcciones'][-1]
    _escalar_fila(fila, float(diag['factor']))
    fila['correccion_medidor'] = fila_corr
    return fila_corr


def _escalar_fila(fila: dict, factor: float) -> None:
    """039:RF-24 (a): la fila del cliente de la tabla cruzada por el factor de su medidor, como ``aplicar_correccion``."""
    for campo in ('ea', 'eri', 'pot', 'q_registro_kvar', 'p_registro_kw', 'p_kw', 'q_kvar', 'diferencia_kw'):
        if isinstance(fila.get(campo), (int, float)):
            fila[campo] = fila[campo] * factor
    for valor in (fila.get('valores') or {}).values():
        if isinstance(valor, dict):
            for campo in ('p_kw', 'q_kvar'):
                if isinstance(valor.get(campo), (int, float)):
                    valor[campo] = valor[campo] * factor


def _misma_fecha(a: Any, b: Any) -> bool:
    """Dos fechas de registro (``dd/mm/AAAA HH:MM`` del libro o ISO de la curva) en el mismo minuto."""
    def leer(x):
        texto = str(x or '').strip()
        for formato in ('%d/%m/%Y %H:%M:%S', '%d/%m/%Y %H:%M'):
            try:
                return datetime.strptime(texto, formato)
            except ValueError:
                pass
        try:
            return datetime.fromisoformat(texto)
        except ValueError:
            return None
    da, db = leer(a), leer(b)
    return da is not None and db is not None and da.replace(second=0) == db.replace(second=0)


def _reparar_registro_excluido(fila: dict, diag: dict) -> None:
    """039:RF-24 (b): si la fija sale de un registro excluido del cliente, va con la mediana local que lo reemplaza."""
    for x in diag.get('excluidos') or []:
        if x.get('de') != 'cliente' or not _misma_fecha(fila.get('fecha_registro'), x.get('fecha')) or not x['kw']:
            continue
        factor = float(x['reemplazo_kw']) / float(x['kw'])
        campo = 'p_registro_kw' if isinstance(fila.get('p_registro_kw'), (int, float)) else 'pot'
        antes = fila.get(campo)
        for c in (campo, 'q_registro_kvar', 'p_kw', 'q_kvar'):
            if isinstance(fila.get(c), (int, float)):
                fila[c] = fila[c] * factor
        fila['registro_excluido'] = {'fecha': x['fecha'], 'campo': campo, 'kw': antes, 'reemplazo_kw': fila.get(campo),
                                     'texto': diag['texto']}
        return


def _sin_coincidente(codigo: str, instante: datetime | None) -> str:
    """El motivo de 039:RF-4, con el periodo que daría la misma fecha."""
    if instante is None:
        return (f'{codigo}: la máxima de su alimentador no tiene fecha y no hay registro '
                'coincidente; elija «máximo del mes».')
    return (f'{codigo}: el libro de clientes no tiene su registro del {instante:%d/%m/%Y %H:%M}; '
            f'elija el periodo {instante:%Y-%m} de los clientes o «máximo del mes».')


def demanda_clientes(ws: Workspace, alimentadores: list[str] | None = None,
                     *, periodo: str | None = None, instante: datetime | None = None,
                     maximas: dict[str, dict] | None = None,
                     criterio: str | None = None,
                     criterio_por_alimentador: dict[str, str] | None = None,
                     a_su_maxima: list[str] | None = None) -> dict:
    """Clientes importantes cruzados con los suministros (RF-33 a RF-37); con
    ``alimentadores``, solo los de esos alimentadores por su radial (RF-43).

    Con ``maximas`` (alimentador → su máxima de cabecera buscada), cada alimentador con el
    registro del instante de su máxima y el libro de su mes, y cada cliente con la P y la Q
    que el ajuste escribirá en su SED (035:RF-1 a RF-3).

    ``criterio`` (039:RF-1 a RF-4): «coincidente» (por defecto) toma de cada fija solo su
    registro del instante de la máxima, y la que no lo tiene va en ``no_coincidentes``;
    «maximo_mes», el registro de su POT del mes. ``criterio_por_alimentador``: el de los
    alimentadores marcados en el desplegable (039:RF-7); sin máximas buscadas no hay por
    alimentador y vale el general. ``a_su_maxima``: los clientes que van con su máxima del mes
    sea cual sea su criterio (039:RF-12); ``None``, los guardados en el espacio (RF-16).
    """
    criterio = _criterio_fijas(criterio)
    marcados = clientes_a_su_maxima(ws, a_su_maxima)
    if maximas:
        return _clientes_en_sus_maximas(ws, alimentadores or list(maximas), maximas, periodo,
                                        criterio, criterios_por_alimentador(criterio_por_alimentador),
                                        marcados)
    from ...aplicacion.demanda_medida import (DemandaError, clave_codigo, del_alimentador, leer_clientes,
                                  leer_suministros, registros_de_maxima)

    alias = demanda_alias()
    try:
        suministros, avisos_s = leer_suministros(_demanda_ruta(ws, 'suministros'), alias)
        libro = _demanda_ruta(ws, 'clientes', periodo=periodo)
        clientes, avisos_c = leer_clientes(libro, alias)
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    # Spec 013, RF-16: de qué libro y de qué mes salen los clientes; con siete libros
    # mensuales en la carpeta, el operador no lo deduce del nombre de la fuente.
    mes = next((str(x.get('mes') or '') or None
                for x in (ws.demanda.get('clientes') or {}).get('catalogo') or []
                if x.get('activo') and x.get('nombre') == libro.name), None)
    cruzados, aparte = _cruzar_clientes_en_red(ws, clientes, suministros, libro)
    alimentadores = [a.strip() for a in alimentadores or [] if a.strip()]
    de_otros = 0
    if alimentadores:
        cruzados, aparte, de_otros = del_alimentador(cruzados, aparte, alimentadores, corto=feeder_short_name)
    # 004:RF-66: la reactiva de cada cliente en el registro de 15 minutos de su POT, de su
    # hoja del mismo libro; solo los cruzados (los de un alimentador, en el plan).
    coincidente = criterio == CRITERIO_COINCIDENTE
    try:
        registro, avisos_r = registros_de_maxima(
            libro, {c.codigo: c.pot for c in cruzados},
            instante=instante if coincidente else None, solo_instante=coincidente)
    except DemandaError as exc:
        registro, avisos_r = {}, [str(exc)]
    # 039:RF-12: los marcados, con el registro de su POT; con «máximo del mes» ya es ``registro``.
    suyos_marcados = {c.codigo: c.pot for c in cruzados if clave_codigo(c.codigo) in marcados}
    reg_max: dict = registro if not coincidente else {}
    if suyos_marcados and coincidente:
        try:
            reg_max, _avisos = registros_de_maxima(libro, suyos_marcados)
        except DemandaError as exc:
            avisos_r = avisos_r + [str(exc)]
    avisos_max: list[str] = []
    filas = []
    cambios_fm = _fm_cambiados(ws, libro, mes or periodo, [c.codigo for c in cruzados])      # 004:RF-111
    avisos_fm: list[str] = []
    for c in cruzados:
        marcado = c.codigo in suyos_marcados
        if marcado:
            _a_su_maxima_del_anio(ws, c, (mes or periodo or '')[:4], c.radial or (alimentadores[0] if alimentadores else None),
                                  reg_max, avisos_max)                                   # 039:RF-31
        elif registro.get(c.codigo):
            c.fecha_registro, c.q_registro_kvar, c.p_registro_kw = registro[c.codigo]
        correccion = _corregir_cliente(ws, c, mes or periodo)                                 # 039:RF-23
        fila = c.to_dict()
        fila['a_su_maxima'] = marcado
        _anotar_medidor(fila, cambios_fm, correccion, avisos_fm)
        if marcado:
            fila['criterio'] = CRITERIO_A_SU_MAXIMA                              # 039:RF-14
        # Sin instante (la tabla sin máxima buscada) no hay con qué coincidir: su POT.
        # 039:RF-21: el marcado va a su máxima y no bloquea por el registro del instante.
        elif c.codigo in registro and registro[c.codigo] is None:
            fila['sin_coincidente'] = _sin_coincidente(c.codigo, instante)       # 039:RF-4
        filas.append(fila)
    avisos_c = avisos_c + avisos_r + avisos_max + avisos_fm
    return {
        'alimentadores': alimentadores,
        'libro': libro.name,
        'mes': mes,
        'criterio': criterio,
        'no_coincidentes': [f['sin_coincidente'] for f in filas if f.get('sin_coincidente')],
        'avisos_a_su_maxima': avisos_max,                                        # 039:RF-20
        'cruzados': filas,
        'no_cruzados': [c.to_dict() for c in aparte],
        'avisos': avisos_s + avisos_c,
        'totales': {'clientes': len(clientes), 'cruzados': len(cruzados), 'no_cruzados': len(aparte),
                    'por_actual': sum(c.cruzado_por == 'actual' for c in cruzados),
                    'por_anterior': sum(c.cruzado_por == 'anterior' for c in cruzados),
                    'por_hoja': sum(c.cruzado_por == 'hoja' for c in cruzados),            # 091:RF-10
                    'de_otros': de_otros},
    }


def _clientes_en_sus_maximas(ws: Workspace, alimentadores: list[str], maximas: dict[str, dict],
                             periodo: str | None, criterio: str = CRITERIO_COINCIDENTE,
                             por_alimentador: dict[str, str] | None = None,
                             marcados: set[str] | None = None) -> dict:
    """La tabla de clientes con lo que el ajuste escribirá (035:RF-1 a RF-3).

    Hasta el 2026-10-29 la tabla se cruzaba sin instante: la POT de cada cliente, cada una de
    su día, mientras el plan escribía la P y la Q del instante de la máxima de su alimentador
    (004:RF-67). Aquí cada alimentador va con el libro del mes de su máxima y el registro de
    su fecha y hora, y cada cliente con :func:`derivacion_cliente`, la cuenta de ``fijas_de``.
    Los libros se abren una vez por mes y los registros una vez por instante: los
    alimentadores de una barra de 60 kV comparten el suyo (022:RF-84).

    039:RF-9, RF-10: cada fija con sus dos valores, el coincidente y el de su máxima del mes, y la
    diferencia de P entre ellos; los ``marcados`` (códigos de ``clave_codigo``) van con el de su
    máxima (RF-12). Usuario, 2026-11-07: «un cliente entra con su máxima de operación y a veces no
    coincide con la máxima de la cabecera», y para la calidad de producto se sube a su máxima.
    """
    from ...dominio.ajuste_cabecera import AjusteError, derivacion_cliente, objetivo_de
    from ...aplicacion.demanda_medida import (DemandaError, clave_codigo, del_alimentador,
                                  leer_clientes, leer_suministros, registros_de_maxima)
    from ...dominio.perfil_empresa import PerfilError, datos_perfil, factor_potencia_cargas

    alias = demanda_alias()
    try:
        # 015:RF-62: el mismo mínimo de las fijas que usa el plan del ajuste.
        fp_min = factor_potencia_cargas(datos_perfil(), 'factor_potencia_minimo_fijas')
    except PerfilError as exc:
        raise UserError(f'Perfil de empresa: {exc}') from exc
    # 039:RF-7: también por criterio, porque un mismo instante y mes se leen distinto con cada uno.
    grupos: dict[tuple[str | None, datetime | None, str], list[str]] = {}
    objetivos, avisos = {}, []
    for f in alimentadores:
        crit = criterio_de(f, criterio, por_alimentador)
        m = maximas.get(f) or {}
        try:
            instante = datetime.fromisoformat(str(m['fecha'])) if m.get('fecha') else None
        except ValueError:
            instante = None
        try:
            objetivos[f] = objetivo_de({**m, 'alimentador': f})
        except AjusteError as exc:
            avisos.append(f'{f}: {exc} La tabla no puede decir su P y su Q.')
        if instante is None and crit == CRITERIO_MAXIMO_MES:
            avisos.append(f'{f}: sin fecha de su máxima; sus clientes con el registro de su POT.')
        mes = instante.strftime('%Y-%m') if instante else periodo
        grupos.setdefault((mes, instante, crit), []).append(f)
    try:
        suministros, avisos_s = leer_suministros(_demanda_ruta(ws, 'suministros'), alias)
    except DemandaError as exc:
        raise UserError(str(exc)) from exc
    avisos += avisos_s
    libros: dict[str | None, tuple] = {}
    marcados = marcados or set()
    cruzados_out, aparte_out, de_otros, leidos, no_coincidentes = [], {}, 0, [], []
    avisos_max: list[str] = []
    total_clientes = 0
    for (mes, instante, crit), feeders in sorted(grupos.items(), key=lambda g: (g[0][0] or '', str(g[0][1]), g[0][2])):
        coincidente = crit == CRITERIO_COINCIDENTE
        if mes:
            # 035:RF-17: el libro del mes de la máxima; solo si no está, el del mes anterior
            # más cercano, como el plan del ajuste, y dicho.
            evidencia = periodo_clientes_activo(ws, mes)
            if evidencia.status == 'NO_CLIENT_BOOK':
                avisos.append(f"{', '.join(feeders)}: {evidencia.warning}")
                continue
            if evidencia.status == 'CLIENT_PERIOD_PREVIOUS':
                avisos.append(f"{', '.join(feeders)}: {evidencia.warning}")
                mes = evidencia.period
        if mes not in libros:
            try:
                libro = _demanda_ruta(ws, 'clientes', periodo=mes)
                clientes, avisos_c = leer_clientes(libro, alias)
            except DemandaError as exc:
                raise UserError(str(exc)) from exc
            avisos += avisos_c
            total_clientes += len(clientes)
            libros[mes] = (libro, _cruzar_clientes_en_red(ws, clientes, suministros, libro))
            leidos.append({'mes': mes, 'libro': libro.name})
        libro, (todos, aparte_mes) = libros[mes]
        suyos, aparte, otros = del_alimentador(todos, aparte_mes, feeders, corto=feeder_short_name)
        de_otros += otros
        for c in aparte:
            aparte_out.setdefault(c.codigo, c)
        try:
            # 039:RF-2, RF-3: el registro de su POT del mes o solo el del instante.
            registro, avisos_r = registros_de_maxima(
                libro, {c.codigo: c.pot for c in suyos},
                instante=instante if coincidente else None, solo_instante=coincidente)
        except DemandaError as exc:
            registro, avisos_r = {}, [str(exc)]
        avisos += avisos_r
        # 039:RF-9: el registro del otro criterio, para ver los dos valores de cada fija juntos; sus
        # avisos son los de ese criterio, que aquí no se usa.
        pots = {c.codigo: c.pot for c in suyos}
        try:
            reg_max = registro if not coincidente else registros_de_maxima(libro, pots)[0]
            reg_inst = (registro if coincidente else registros_de_maxima(
                libro, pots, instante=instante, solo_instante=True)[0] if instante else {})
        except DemandaError:
            reg_max, reg_inst = (registro, {}) if not coincidente else ({}, registro)
        por_clave = {clave_codigo(f): f for f in feeders}
        cambios_fm = _fm_cambiados(ws, libro, mes, [c.codigo for c in suyos])          # 004:RF-111
        for c in suyos:
            marcado = clave_codigo(c.codigo) in marcados
            if marcado:
                _a_su_maxima_del_anio(ws, c, (mes or '')[:4], c.radial or (feeders[0] if feeders else None),
                                      reg_max, avisos_max)                              # 039:RF-12, RF-31
            elif registro.get(c.codigo):
                c.fecha_registro, c.q_registro_kvar, c.p_registro_kw = registro[c.codigo]
            correccion = _corregir_cliente(ws, c, mes)                             # 039:RF-23
            fila = c.to_dict()
            fila['a_su_maxima'] = marcado
            _anotar_medidor(fila, cambios_fm, correccion, avisos)
            # 039:RF-4: con hoja y sin su registro del instante (o sin fecha de la máxima,
            # sin nada con qué coincidir): no toma otro y lo dice. 039:RF-21: el marcado, no.
            a_su_mes = False
            if coincidente and not marcado and (c.codigo in registro and registro[c.codigo] is None
                                                or instante is None and c.codigo in registro):
                if reg_max.get(c.codigo):
                    # 039:RF-46 (cambia RF-4): sin su registro del instante, la fija va con su máxima del mes, donde sí
                    # tiene registro, y se dice; nada se queda en cero ni deja el alimentador sin calibrar. Usuario,
                    # 2026-12-03: «si no está, pon su máxima donde tiene registro; nada debe ser cero».
                    fila['fecha_registro'], fila['q_registro_kvar'], fila['p_registro_kw'] = reg_max[c.codigo]
                    a_su_mes = True
                    avisos.append(f"{_sin_coincidente(c.codigo, instante).split(';')[0]}; va con su máxima del mes "
                                  f"({reg_max[c.codigo][0]}).")
                else:
                    fila['sin_coincidente'] = _sin_coincidente(c.codigo, instante)
                    no_coincidentes.append(fila['sin_coincidente'])
                    if instante is None:
                        fila.update(fecha_registro=None, q_registro_kvar=None, p_registro_kw=None)
            f = por_clave.get(clave_codigo(c.radial))
            obj = objetivos.get(f) if f else None
            fila['alimentador_maxima'] = f
            fila['instante_maxima'] = instante.isoformat(sep=' ') if instante else None
            fila['criterio'] = (CRITERIO_A_SU_MAXIMA if marcado else CRITERIO_MAXIMO_MES if a_su_mes
                                else crit)                                              # 039:RF-8, RF-14, RF-46
            fila['criterio_alimentador'] = crit        # con el que iría sin marcar, para desmarcarlo en la web
            if obj is not None:
                d = derivacion_cliente(fila, obj.tan_phi, obj.fp, fp_min)
                if d is not None:
                    fila.update(p_kw=d['p_kw'], q_kvar=d['q_kvar'], fp_escrito=d['fp'],
                                metodo=d['metodo'], fecha_valores=d.get('fecha'),
                                compensado=d.get('compensado'))
                # 039:RF-9: sin la fecha de la máxima, o sin el registro de ese instante, no hay coincidente.
                sin_inst = instante is None or (c.codigo in reg_inst and reg_inst[c.codigo] is None)
                coinc = None if sin_inst else _valor_fija(fila, _registro_corregido(reg_inst.get(c.codigo), correccion),
                                                          True, obj, fp_min)
                maxi = _valor_fija(fila, _registro_corregido(reg_max.get(c.codigo), correccion), False, obj, fp_min)
                fila['valores'] = {CRITERIO_COINCIDENTE: coinc, CRITERIO_MAXIMO_MES: maxi,
                                   VALOR_MAXIMO_ANIO: _valor_del_anio(ws, c.codigo, mes, c.radial or f)}   # 039:RF-32
                # 039:RF-10: cuánto sube su P de la coincidente a su máxima del mes.
                if coinc is not None and maxi is not None:
                    fila['diferencia_kw'] = maxi['p_kw'] - coinc['p_kw']
                    fila['diferencia_pct'] = (100.0 * fila['diferencia_kw'] / abs(coinc['p_kw'])
                                              if coinc['p_kw'] else None)
            cruzados_out.append(fila)
    cruzados_out.sort(key=lambda x: (str(x.get('alimentador_maxima') or ''), str(x.get('sed') or ''),
                                     str(x.get('codigo') or '')))
    aparte_list = [c.to_dict() for c in aparte_out.values()]
    return {
        'alimentadores': alimentadores,
        'libro': ', '.join(x['libro'] for x in leidos),
        'mes': leidos[0]['mes'] if len(leidos) == 1 else None,
        'maximas': {f: (inst.isoformat(sep=' ') if inst else None)
                    for (_mes, inst, _c), fs in grupos.items() for f in fs},
        'criterio': criterio,
        # 039:RF-8: el de cada alimentador, el marcado o el general.
        'criterios': {f: c for (_mes, _inst, c), fs in grupos.items() for f in fs},
        'no_coincidentes': no_coincidentes,
        # 039:RF-15, RF-20: los marcados de esta tabla, y los que van con su EA/ERI del mes.
        'a_su_maxima': [f['codigo'] for f in cruzados_out if f.get('a_su_maxima')],
        'avisos_a_su_maxima': avisos_max,
        'cruzados': cruzados_out,
        'no_cruzados': aparte_list,
        'avisos': list(dict.fromkeys(avisos + avisos_max)),
        'totales': {'clientes': total_clientes, 'cruzados': len(cruzados_out),
                    'no_cruzados': len(aparte_list),
                    'por_actual': sum(c.get('cruzado_por') == 'actual' for c in cruzados_out),
                    'por_anterior': sum(c.get('cruzado_por') == 'anterior' for c in cruzados_out),
                    'por_hoja': sum(c.get('cruzado_por') == 'hoja' for c in cruzados_out),  # 091:RF-10
                    'de_otros': de_otros},
    }


def comparar_criterios_fijas(ws: Workspace, ctx: JobContext, project: str,
                             alimentadores: list[str], maximas: dict[str, dict],
                             periodo: str | None = None) -> dict:
    """Las fijas con los dos criterios, frente a la cabecera y a la red simulada (039:RF-5).

    NA293 (2026-10-31): con la POT de cada fija las 15 sumaban 3 725,5 kvar y la cabecera
    medía 1 711; en un mismo instante, 3 061 frente a 1 717. La red y los bancos ponen su P y su
    Q, las de la última simulación en DIgSILENT (cabecera simulada menos lo que consumen sus
    cargas). Con cada criterio se dice entre qué Q de cabecera puede quedar la red con las
    escaladas entre FP 1 y su mínimo, y si la medida cae ahí: si es coherente y la recalibración
    la cuadrará (035:RF-28). El usuario, el 2026-10-31, no entendía una «Q para las escaladas»
    negativa que la red no tiene. Solo lee: no abre DIgSILENT.
    """
    import math

    from ...dominio.ajuste_cabecera import TOLERANCIA_Q
    from ...dominio.perfil_empresa import PerfilError, datos_perfil, factor_potencia_cargas

    try:
        fp_minimo = (factor_potencia_cargas(datos_perfil(), 'factor_potencia_minimo_escaladas')
                     or factor_potencia_cargas(datos_perfil()))
    except PerfilError as exc:
        raise UserError(f'Perfil de empresa: {exc}') from exc
    tablas = {}
    for criterio in CRITERIOS_FIJAS:
        ctx.log(f'Fijas con el criterio «{criterio}»…')
        tablas[criterio] = _clientes_en_sus_maximas(ws, alimentadores, maximas, periodo, criterio)
    anio_base, _aviso = anio_de_los_casos(ws, project) if project.strip() else (None, None)
    en_disco = ajuste_aplicado_en_disco(ws, project) if project.strip() else None
    salida = []
    for f in alimentadores:
        filas: dict[str, dict] = {}
        sumas = {c: {'p_kw': 0.0, 'q_kvar': 0.0, 'sin_registro': 0} for c in CRITERIOS_FIJAS}
        for criterio, tabla in tablas.items():
            for c in tabla['cruzados']:
                if c.get('alimentador_maxima') != f or c.get('p_kw') is None:
                    continue
                fila = filas.setdefault(str(c.get('codigo')), {
                    'codigo': c.get('codigo'), 'sed': c.get('sed'), 'nombre': c.get('nombre')})
                fila[criterio] = {'p_kw': c['p_kw'], 'q_kvar': c.get('q_kvar'),
                                  'fecha': c.get('fecha_valores'), 'metodo': c.get('metodo'),
                                  'sin_coincidente': c.get('sin_coincidente')}
                # 039:RF-4: la que no tiene el registro no suma con otro.
                if c.get('sin_coincidente'):
                    sumas[criterio]['sin_registro'] += 1
                    continue
                sumas[criterio]['p_kw'] += c['p_kw']
                sumas[criterio]['q_kvar'] += c.get('q_kvar') or 0.0
        m = maximas.get(f) or {}
        cabecera = {'fecha': m.get('fecha'), 'kw': m.get('kw'), 'kvar': m.get('kvar')}
        anio = int(str(m['fecha'])[:4]) if str(m.get('fecha') or '')[:4].isdigit() else None
        anio_casos = anio if anio and anio_base and anio != anio_base else None
        previa = ((ws.calibraciones.get(clave_calibracion(project, anio_casos)) or {}).get(f)
                  if project.strip() else None) or {}
        red = None
        cab_sim = previa.get('cabecera') or {}
        if cab_sim.get('kvar') is not None and cab_sim.get('kw') is not None:
            p_cargas = sum(x for x, _q in (previa.get('sed') or {}).values() if x is not None)
            q_cargas = sum(q for _p, q in (previa.get('sed') or {}).values() if q is not None)
            red = {'calibracion': previa.get('nombre'), 'cabecera_kvar': cab_sim['kvar'],
                   'cargas_kvar': q_cargas, 'red_y_bancos_kvar': cab_sim['kvar'] - q_cargas,
                   'red_kw': cab_sim['kw'] - p_cargas, 'bancos_kvar': previa.get('bancos_kvar')}
        elif previa and en_disco:
            # Las calibraciones guardadas antes del 2026-10-31 no llevan la cabecera simulada;
            # su informe en disco sí (NA293: sin esto la comparación no descontaba la red).
            inf, nombre = next(((i, n) for i, n in zip(en_disco.get('informes') or [],
                                                         en_disco.get('reports') or [])
                                if i.get('feeder') == f and i.get('caso') == previa.get('caso')),
                               (None, None))
            cab_inf = (inf or {}).get('cabecera') or {}
            if inf is not None and cab_inf.get('kvar') is not None and cab_inf.get('kw') is not None:
                despues = [x.get('despues') or {} for x in inf.get('sed') or []]
                p_cargas = sum(d.get('kw') or 0.0 for d in despues)
                q_cargas = sum(d.get('kvar') or 0.0 for d in despues)
                red = {'calibracion': f'el informe {nombre}', 'cabecera_kvar': cab_inf['kvar'],
                       'cargas_kvar': q_cargas, 'red_y_bancos_kvar': cab_inf['kvar'] - q_cargas,
                       'red_kw': cab_inf['kw'] - p_cargas,
                       'bancos_kvar': (inf.get('cuadre_q') or {}).get('bancos_kvar')}
        coherencia = {}
        if red is not None and cabecera['kw'] is not None and cabecera['kvar'] is not None:
            medido = float(cabecera['kvar'])
            holgura = TOLERANCIA_Q * max(abs(medido), 1e-9)
            for criterio, sm in sumas.items():
                # Las escaladas ponen la P que falta; su Q va de 0 (FP 1) a la de su FP mínimo.
                esc_kw = max(0.0, float(cabecera['kw']) - sm['p_kw'] - red['red_kw'])
                q_fp1 = sm['q_kvar'] + red['red_y_bancos_kvar']
                q_min = (q_fp1 + esc_kw * math.tan(math.acos(fp_minimo))) if fp_minimo else q_fp1
                coherencia[criterio] = {
                    'escaladas_kw': esc_kw, 'q_fp1_kvar': q_fp1, 'q_fp_minimo_kvar': q_min,
                    'fp_minimo': fp_minimo,
                    'coherente': q_fp1 - holgura <= medido <= q_min + holgura,
                    'lado': ('alta' if medido < q_fp1 - holgura else
                             'baja' if medido > q_min + holgura else None)}
        salida.append({'alimentador': f, 'cabecera': cabecera, 'fijas': sorted(
            filas.values(), key=lambda x: (str(x.get('sed') or ''), str(x.get('codigo') or ''))),
            'sumas': sumas, 'red': red, 'coherencia': coherencia})
    avisos = list(dict.fromkeys(a for t in tablas.values() for a in t['avisos']))
    if not any(x['red'] for x in salida):
        avisos.append('Sin calibración guardada con su cabecera simulada: no se sabe la P y la Q de '
                      'la red ni de los bancos, ni si la medida es coherente; calibre antes.')
    return {'project': project, 'alimentadores': salida, 'avisos': avisos,
            'libro': tablas[CRITERIO_COINCIDENTE]['libro']}


def demanda_excel(ws: Workspace, datos: dict) -> Path:
    """Excel con lo que el operador ve en pantalla (RF-38): sin estado que se desfase."""
    import time as _time

    from ...aplicacion.demanda_medida import escribir_excel

    destino = ws.out_dir / 'demanda_medida' / f"demanda_medida_{_time.strftime('%Y%m%d_%H%M%S')}.xlsx"
    return escribir_excel(destino, cabecera=datos.get('cabecera') or [],
                          clientes=datos.get('clientes') or [],
                          no_cruzados=datos.get('no_cruzados') or [])


# ---------------------------------------------------------------------------
# Ajuste a la máxima de cabecera (spec 006)
# ---------------------------------------------------------------------------


def _kva_reconstruido(ws: Workspace, project: str, alimentador: str,
                      kva: dict[str, float]) -> tuple[dict[str, float], set[str]]:
    """El kVA de un alimentador como quedó en el DGS por sistema reconstruido (022:RF-63).

    La reconstrucción por medida pasa SED de un alimentador a otro (TM196 recibió las de
    TM194 en Chincha, 2026-10-18); el kVA de la entrada original seguía dando a TM196 sus
    339 kW y no se calibraba. Las SED salen de la metadata del DGS; el kVA de cada una, de
    los alimentadores que intervinieron. Sin reconstrucción, el de la entrada tal cual.
    Devuelve también los alimentadores que intervinieron (vacío si ninguno): entonces un
    kVA vacío es una red que lo cedió todo.
    """
    sistema = sistema_del_proyecto(ws, project)
    if sistema is None:
        return kva, set()
    grupo = ws.groups.get(sistema['grupo']) or {}
    if not grupo.get('dgs') or not grupo.get('feeder_metadata'):
        return kva, set()
    dgs = Path(str(grupo['dgs']))
    manifest = dgs.with_name(f"{sistema['grupo']}_manifest.json")
    metadata = Path(str(grupo.get('feeder_metadata') or ''))
    try:
        recs = (json.loads(manifest.read_text(encoding='utf-8')).get('estructura') or {}).get(
            'reconstrucciones') or []
    except (OSError, ValueError):
        return kva, set()
    implicados = {r['alimentador'] for r in recs if r.get('cargas_pasadas')} | {
        r['donante'] for r in recs if r.get('cargas_pasadas')}
    if alimentador not in implicados:
        return kva, set()
    try:
        asignadas = {a['substation'] for a in json.loads(metadata.read_text(encoding='utf-8'))
                     .get('assignments', [])
                     if a.get('class_name') == 'ElmSubstat' and a.get('feeder') == alimentador}
    except (OSError, ValueError):
        return kva, set()
    todas: dict[str, float] = {}
    for f in sorted(implicados):
        todas.update(kva if f == alimentador else _kva_de_la_entrada(ws, f)[0])
    return {sed: todas[sed] for sed in sorted(asignadas) if sed in todas}, implicados


def _capacidad_de_la_red(kva_entrada: dict[str, float], fijas: dict, fp: float | None,
                         reconstruido: bool = False) -> float | None:
    """Lo más que puede dar la red de un alimentador en kW (022:RF-55): sus fijas con su
    medida y las demás SED con su kVA instalado por el factor de potencia. ``None`` sin kVA
    de la entrada, para no rechazar sin saber; reconstruido, vacío es cero: TM194 cedió toda
    su red a TM196 y su medidor de 31 kW quedaba en el plan sin ninguna carga."""
    if not kva_entrada and not reconstruido:
        return None
    if reconstruido:
        # Las fijas del libro de suministros van por su RADIAL de siempre: si su SED pasó a
        # otro alimentador, ya no son de esta red (las de TM194 seguían sumando tras cederla).
        fijas = {sed: f for sed, f in fijas.items() if sed in kva_entrada}
    escaladas = sum(kva for sed, kva in kva_entrada.items() if sed not in fijas)
    return sum(f.kw for f in fijas.values()) + escaladas * (fp or 1.0)


#: 022:RF-95: la carga cíclica normal de un transformador de distribución (IEC 60076-7): hasta 1,5 veces su placa.
SOBRECARGA_CICLICA = 1.5
#: 022:RF-96: un alimentador es donante si la energía de un cliente fijo suyo pasa de la de su cabecera en esta fracción.
FRACCION_DONANTE = 1.05


def donantes_de_la_red(insuficientes: list[dict[str, Any]], fracciones: Mapping[str, float],
                       set_de: Callable[[str], str | None]) -> list[dict[str, Any]]:
    """022:RF-96: a cada alimentador cuya red no puede dar su medida, los de su misma SET cuyos clientes fijos miden más
    energía que su cabecera (``fracciones``: alimentador → la mayor fracción de un cliente suyo). Solo con los dos datos
    la red de uno está en el otro y se reconstruye.

    Chincha (2026-12-01): TM106 medía 3 420 kW con 11 kW de red y dos clientes de TM104 medían el 476 % y el 6 066 % de
    la energía de su cabecera. Nasca, ese mismo día: LL203 medía 30 MW con una red de 9 MW, con un medidor de mediana de
    24,5 MW en todo el mes y 2 300 registros desbordados, y ningún vecino de su SET tenía clientes así: es el medidor.
    """
    out = []
    for x in insuficientes:
        mi_set = set_de(str(x['alimentador']))
        donantes = sorted(a for a, f in fracciones.items() if f > FRACCION_DONANTE and a != x['alimentador']
                          and mi_set is not None and set_de(a) == mi_set)
        out.append({**x, 'donantes': donantes})
    return out


def plan_sin_ajustes(red_insuficiente: list[dict[str, Any]], avisos: list[str]) -> dict[str, Any]:
    """El plan sin ningún alimentador que calibrar (022:RF-117): con los que no caben en su red, la lista sin token, para
    que quien lo pidió los reconstruya (RF-96) o busque su máxima con la red de hoy (RF-116); sin ellos, el error.

    Chincha (2026-12-04): al recalibrar solo PE104 y PN106, los dos no cabían y el plan cortaba con «Ningún alimentador
    se puede calibrar» antes de decir cuáles no cabían: RF-116 no se repetía nunca cuando no quedaba otro que calibrar.
    """
    if red_insuficiente:
        return {'token': None, 'red_insuficiente': red_insuficiente, 'feeders': [], 'ajustes': [], 'avisos': avisos}
    raise UserError('Ningún alimentador se puede calibrar. ' + ' '.join(avisos))


def capacidad_de_calibrar(alimentador: str, medido_kw: float, kva_entrada: dict[str, float], fijas: dict,
                          fp: float | None, reconstruido: bool = False) -> tuple[bool, str]:
    """Si un alimentador se calibra frente a lo que su red puede dar (022:RF-55, RF-95), y lo que se dice.

    Se rechaza solo por encima de las fijas más 1,5 veces el kVA de las escaladas por el FP: el 2026-12-01 un alimentador
    real medía 2 087 kW, una punta que se repite en el mes, con 1 838 kW de placa (factor 1,14), y no se calibraba; el
    dato roto de Chincha (TM196, 3 133 kW con 230 kVA, factor 13,7) sigue fuera. Entre la placa y el límite, se calibra
    y se dice el factor con que las escaladas pasan de su placa.
    """
    nominal = _capacidad_de_la_red(kva_entrada, fijas, fp, reconstruido)
    if nominal is None or medido_kw <= nominal:
        return True, ''
    fijas_kw = sum(f.kw for sed, f in fijas.items() if not reconstruido or sed in kva_entrada)
    escaladas_kw = nominal - fijas_kw
    if escaladas_kw > 0 and medido_kw <= fijas_kw + SOBRECARGA_CICLICA * escaladas_kw:
        factor = f'{(medido_kw - fijas_kw) / escaladas_kw:.2f}'.replace('.', ',')
        return True, (f'{alimentador}: su medidor da {medido_kw:,.0f} kW y su red da {nominal:,.0f} kW con sus SED a su '
                      f'placa: sus escaladas pasan de su placa con un factor de {factor} (hasta '
                      f'{SOBRECARGA_CICLICA:g} veces, la carga cíclica de IEC 60076-7); se calibra.')
    return False, (f'{alimentador}: su medidor da {medido_kw:,.0f} kW y su red puede dar {nominal:,.0f} kW (fijas más '
                   f'kVA instalado de las escaladas por el FP, hasta {SOBRECARGA_CICLICA:g} veces su placa: '
                   f'{fijas_kw + SOBRECARGA_CICLICA * max(escaladas_kw, 0.0):,.0f} kW); no se calibra: revise el medidor '
                   'o si parte de su carga está en otro alimentador.')


def _feeder_de_la_entrada(ws: Workspace, alimentador: str) -> str | None:
    """El alimentador de la entrada cargada que corresponde a ese código, escrito como sea."""
    from ...aplicacion.demanda_medida import clave_codigo

    clave = clave_codigo(alimentador)
    # ``feeder_ids`` da el NetworkID entero («NET_2030_142_IN191»), que nunca coincidía
    # con el código del libro: IN191 y TA295 (2026-10-14) se calibraban sin el kVA de la
    # entrada con un aviso falso de «no está en la entrada cargada».
    return next((f for f in ws.dataset.feeder_ids()
                 if clave_codigo(feeder_short_name(f)) == clave or clave_codigo(f) == clave), None)


def sed_de_alimentador(ws: Workspace, alimentador: str) -> dict:
    """Las SED de un alimentador en la fuente cargada, con las reglas del DGS (070:RF-45).

    Por el modelo de ese alimentador, que usa los índices del dataset: nada de recorrer tablas (P2).
    """
    require_loaded(ws)
    feeder = _feeder_de_la_entrada(ws, alimentador)
    if feeder is None:
        raise UserError(f'{alimentador} no está en la fuente cargada.')
    modelo = build_model(ws, feeder, geography=False)
    return {'alimentador': alimentador, 'seds': [{'codigo': s.code, 'kva': float(s.design_kva) if s.design_kva else None}
                                                 for s in modelo.seds]}


def _kva_de_la_entrada(ws: Workspace, alimentador: str) -> tuple[dict[str, float], str]:
    """kVA de cada SED del alimentador en la entrada cargada (RF-10), y un aviso si no hay.

    Es el mismo modelo que da el DGS, con sus reglas: el kVA que DIgSILENT debería tener.
    El código del libro de medidores puede venir escrito de otra forma que el de la
    entrada («PA297» y «pa-217»): se compara con ``clave_codigo``.
    """
    if ws.dataset is None:
        return {}, ('Sin fuente canónica activa cargada: las SED sin transformador en '
                    'DIgSILENT no tendrán de dónde sacar su kVA.')
    feeder = _feeder_de_la_entrada(ws, alimentador)
    if feeder is None:
        return {}, f'{alimentador} no está en la entrada cargada: no hay kVA de respaldo.'
    try:
        modelo = build_model(ws, feeder, geography=False)
    except UserError as exc:
        return {}, f'{exc} No hay kVA de respaldo.'
    return {sed.code: float(sed.design_kva) for sed in modelo.seds if sed.design_kva}, ''


def periodo_clientes_activo(ws: Workspace, periodo: str | None = None):
    """Evidencia del libro activo; con ``periodo`` elige exactamente el mes de la máxima."""
    import hashlib

    from ...aplicacion.demanda_medida import ClientPeriodEvidence, catalogar_libros_clientes

    meta = dict(ws.demanda.get('clientes') or {})
    if not meta:
        return ClientPeriodEvidence(
            status='NO_CLIENT_BOOK', period=None, file=None, sheet=None,
            fingerprint=None, period_origin=None,
            warning='Sin libro de clientes importantes: todas las SED se escalan por kVA.',
        )
    source = Path(str(meta.get('path') or ''))
    if not source.exists():
        return ClientPeriodEvidence(
            status='CLIENT_PERIOD_UNKNOWN', period=None, file=source.name or None,
            sheet='resumen', fingerprint=None, period_origin=None,
            warning='La fuente activa de clientes importantes ya no existe.',
        )
    catalog = list(meta.get('catalogo') or [])
    if not catalog:
        try:
            catalog = [dict(vars(item)) for item in catalogar_libros_clientes(
                source, perfil_de(ws).patron_libro_clientes, meta.get('asignaciones') or {},
            )]
        except Exception as exc:  # noqa: BLE001 - se convierte en evidencia bloqueante
            return ClientPeriodEvidence(
                status='CLIENT_PERIOD_UNKNOWN', period=None, file=source.name,
                sheet='resumen', fingerprint=None, period_origin=None, warning=str(exc),
            )
    active = [item for item in catalog if item.get('activo')]
    anterior_de = None
    if periodo and source.is_dir() and len(active) > 1 and not any(
            str(item.get('mes') or '').strip() == periodo for item in active):
        # 035:RF-17: una carpeta de libros mensuales sin el del mes de la máxima. SM298
        # (2026-10-29) tiene su máxima de 2026 el 23 de octubre y el último libro de clientes
        # es el de septiembre; el usuario: «si no existe el mismo mes de la cabecera, usa el
        # mes anterior». Se toma el más cercano anterior que exista y se dice.
        anterior = mes_anterior_con_libro(active, periodo)
        if anterior is None:
            # 025:RF-11 (013:RF-13): ni ese mes ni uno anterior: sus SED por kVA.
            return ClientPeriodEvidence(
                status='NO_CLIENT_BOOK', period=None, file=None, sheet=None,
                fingerprint=None, period_origin=None,
                warning=(f'Sin libro de clientes importantes de {periodo} ni de un mes anterior '
                         f'en {source.name}: sus SED se reparten por kVA.'),
            )
        anterior_de, periodo = periodo, anterior
    if periodo:
        matching = [item for item in active if str(item.get('mes') or '').strip() == periodo]
        # Con un único libro conservamos su mes real para emitir MISMATCH; con una
        # carpeta multimensual solo es válida la coincidencia exacta.
        active = matching or (active if len(active) == 1 else [])
    if len(active) != 1:
        detalle = f' para {periodo}' if periodo else ''
        return ClientPeriodEvidence(
            status='CLIENT_PERIOD_UNKNOWN', period=None, file=None, sheet='resumen',
            fingerprint=None, period_origin=None,
            warning=(f'La fuente tiene {len(active)} libros activos{detalle}; '
                     'debe existir uno solo.'),
        )
    chosen = active[0]
    path = source if source.is_file() else source / str(chosen.get('nombre') or '')
    if not path.is_file():
        return ClientPeriodEvidence(
            status='CLIENT_PERIOD_UNKNOWN', period=None, file=path.name or None,
            sheet='resumen', fingerprint=None,
            period_origin=str(chosen.get('origen_mes') or '') or None,
            warning='El libro activo de clientes importantes ya no existe.',
        )
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    period = str(chosen.get('mes') or '').strip() or None
    if anterior_de and period:
        return ClientPeriodEvidence(
            status='CLIENT_PERIOD_PREVIOUS', period=period, file=path.name, sheet='resumen',
            fingerprint=digest, period_origin=str(chosen.get('origen_mes') or '') or None,
            warning=(f'Sin libro de clientes importantes de {anterior_de}: se usa el de '
                     f'{period} ({path.name}), el mes anterior más cercano con libro; sus '
                     'clientes no tienen el registro de la fecha de la máxima, van con el de su '
                     'POT de ese mes (035:RF-17, RF-18).'),
        )
    return ClientPeriodEvidence(
        status='CLIENT_PERIOD_VERIFIED' if period else 'CLIENT_PERIOD_UNKNOWN',
        period=period, file=path.name, sheet='resumen', fingerprint=digest,
        period_origin=str(chosen.get('origen_mes') or '') or None,
        warning=None if period else 'El libro activo no tiene un mes demostrable.',
    )


def mes_anterior_con_libro(catalogo: list[dict], periodo: str) -> str | None:
    """El mes más cercano anterior a ``periodo`` con libro de clientes activo (035:RF-17)."""
    meses = sorted({str(x.get('mes') or '').strip() for x in catalogo if x.get('activo')}
                   - {''})
    previos = [m for m in meses if m < periodo]
    return previos[-1] if previos else None


def _periodo_clientes_para_maxima(ws: Workspace, periodo: str | None):
    """Invoca el contrato mensual conservando extensiones antiguas de un solo argumento."""
    import inspect

    parameters = inspect.signature(periodo_clientes_activo).parameters
    if 'periodo' not in parameters:
        return periodo_clientes_activo(ws)
    return periodo_clientes_activo(ws, periodo)


def _medidores_del_ajuste(maximas: list[dict], medidor: str, medidores: list[str] | None) -> list[dict]:
    """Las filas de la máxima que se ajustan: una por alimentador (spec 008, RF-12, RF-13).

    Con ``medidores``, esos, en su orden. Con ``medidor``, ese solo (spec 006). Sin
    ninguno, todas las filas con medidor, si cada alimentador tiene una.
    """
    filas = [m for m in maximas if m.get('medidor')]
    if not filas:
        raise UserError('Busque antes la máxima de cabecera.')
    pedidos = [m.strip() for m in (medidores or []) if m.strip()]
    if not pedidos and medidor.strip():
        pedidos = [medidor.strip()]
    if pedidos:
        por_medidor = {m['medidor']: m for m in filas}
        faltan = [m for m in dict.fromkeys(pedidos) if m not in por_medidor]
        if faltan:
            raise UserError(f"{', '.join(faltan)} no está entre los medidores de la máxima buscada.")
        filas = [por_medidor[m] for m in dict.fromkeys(pedidos)]
    por_alim: dict[str, list[str]] = {}
    for m in filas:
        por_alim.setdefault(str(m.get('alimentador') or '').strip(), []).append(m['medidor'])
    dobles = {a: ms for a, ms in por_alim.items() if len(ms) > 1}
    if dobles:
        # RF-13: con dos medidores para un alimentador no se sabe cuál es su cabecera.
        a, ms = next(iter(dobles.items()))
        quien = f'{a} tiene' if a else 'La máxima tiene'
        raise UserError(f"{quien} {', '.join(ms)}: elija el medidor de la cabecera.")
    return filas


def _central_del_plan(ws: Workspace, job_id: str, alimentador: str, cabecera: str,
                      declarada: dict | None, avisos: list[str], pre: str) -> dict | None:
    """La central de un alimentador para su plan (021:RF-25, RF-30, RF-33), o ``None``.

    Sin la barra no se puede calibrar con ella (RF-25); con el balance de la barra roto,
    se avisa y se calibra sin ella (RF-30).
    """
    if not declarada:
        return None
    nodo = str(declarada.get('nodo') or '').strip()
    if not nodo:
        # 028:RF-12: sin barra declarada, la del generador que encontró el último escaneo.
        from ...aplicacion.escaneo import nodo_de_central

        proyecto = next((p for p, e in ws.escaneo.items() if alimentador in (e.get('alimentadores') or {})), None)
        nodo = nodo_de_central(ws.escaneo.get(proyecto), alimentador) or ''
        if nodo:
            avisos.append(f'{pre}la central va en la barra {nodo}, la de su generador en el escaneo.')
    if not nodo:
        # 028:RF-19: sin barra ni generador no se detiene el plan; se calibra sin la central.
        avisos.append(f'{pre}la central no tiene barra ni generador en DIgSILENT: se calibra sin '
                      'ella.')
        return None
    try:
        maxima = demanda_central(ws, job_id, alimentador=alimentador, cabecera=cabecera,
                                 generacion=declarada['generacion'], llegada=declarada['llegada'],
                                 salida=declarada['salida'])
    except LookupError as exc:
        raise UserError(f'{alimentador}: {exc}') from exc
    if maxima.get('error'):
        avisos.append(f"{pre}central no usada: {maxima['error']}.")
        return None
    return {'nodo': nodo, 'medidores': {k: declarada[k] for k in ('generacion', 'llegada', 'salida')},
            'maxima': maxima}


def ajuste_plan(ws: Workspace, project: str, maximas: list[dict], medidor: str,
                tolerancia: float, medidores: list[str] | None = None,
                desconectados: list[str] | None = None, *, job_id: str = '',
                centrales: dict[str, dict] | None = None,
                tension_fuente_pu: float | None = None,
                tensiones_fuente: dict[str, float | None] | None = None,
                completar_bancos: bool = False,
                transformadores_automaticos: bool = False,
                transformadores_del_archivo: bool = False,
                barras: list[dict] | None = None,
                criterio_fijas: str | None = None,
                criterio_por_alimentador: dict[str, str] | None = None,
                a_su_maxima: list[str] | None = None, recalibrar_todo: bool = False) -> dict:
    """Plan para ``tools/ajuste_cabecera_pf.py`` (spec 006, RF-1 a RF-3, RF-10).

    ``maximas`` es el resultado del trabajo de la máxima de cabecera que el operador ve
    en su tabla: el objetivo es ese mismo valor (RF-1), sin volver a abrir los libros de
    cabecera, que pesan cientos de MB. Con varios alimentadores (spec 008, RF-12) hay un
    plan por alimentador, el mismo JSON de la spec 006, y un solo token que los recorre.
    ``desconectados`` son los Nis que el operador desmarcó en la tabla del cruce (RF-26):
    van aparte en el plan, y el guion decide qué carga de SED se queda sin clientes.
    ``a_su_maxima``: los clientes que van con su máxima del mes (039:RF-12, RF-16); ``None``, los
    guardados en el espacio.
    ``tensiones_fuente``: la consigna de la fuente de cada alimentador cuyo campo tocó el operador en
    2.4 (un valor, o ``None`` si lo borró, 021:RF-80); los demás, ``tension_fuente_pu`` si se dio o, si
    no, la tensión medida de cada uno en el registro de su máxima (021:RF-79).
    """
    from dataclasses import replace

    import time as _time

    import zlib

    from ...dominio.ajuste_cabecera import (N_PROBABILISTICO, AjusteError, Objetivo, fija_dedicada_desde_cabecera,
                                            fijas_de, objetivo_de, probabilistico_del_perfil)
    from ...aplicacion.demanda_medida import (clave_codigo, consigna_de_la_fuente, origen_de_la_tension, periodo_de_fecha,
                                  tension_medida_de_la_fuente)
    from ...dominio.perfil_empresa import (PerfilError, bancos_kvar_por_tension, datos_perfil, factor_potencia_cargas,
                                  seccion_transformadores_sed)
    from ...adaptadores.powerfactory_binding import PowerFactoryProjectBinding, caso_base_verificado

    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    comprobar_que_se_calibra(project)                                          # 070:RF-61
    criterio_general = _criterio_fijas(criterio_fijas)                         # 039:RF-1
    por_alimentador = criterios_por_alimentador(criterio_por_alimentador)       # 039:RF-7
    marcados = clientes_a_su_maxima(ws, a_su_maxima)                           # 039:RF-16
    filas = _medidores_del_ajuste(maximas, medidor, medidores)
    # 025:RF-18: un año cada vez; antes que nada, para que el motivo sea este.
    anios_medidos = {int(str(f['fecha'])[:4]) for f in filas
                     if f.get('fecha') and not f.get('error') and str(f['fecha'])[:4].isdigit()}
    if len(anios_medidos) > 1:
        raise UserError('Las máximas son de años distintos (' + ', '.join(map(str, sorted(anios_medidos)))
                        + '): se calibra un año cada vez; busque la máxima con un solo año.')
    anio_medicion = next(iter(anios_medidos), None)
    # 015:RF-54, RF-57: el factor de potencia de las escaladas, del perfil de empresa.
    try:
        fp_cargas = factor_potencia_cargas(datos_perfil())
        # 015:RF-62: el mínimo de las fijas, por su banco propio.
        fp_min_fijas = factor_potencia_cargas(datos_perfil(), 'factor_potencia_minimo_fijas')
        # 035:RF-28: el FP más bajo de las escaladas al cuadrar la Q; sin él, su FP de perfil.
        fp_min_escaladas = factor_potencia_cargas(datos_perfil(), 'factor_potencia_minimo_escaladas')
        # 041:RF-3, RF-6: lo del perfil para el reparto probabilístico, si no hay fijas
        # bastantes, y la banda de tensión de sus estudios.
        prob_perfil = probabilistico_del_perfil(datos_perfil())
        est = datos_perfil().get('estudios') or {}
        banda = ([float(est['tension_min_pu']), float(est['tension_max_pu'])]
                 if est.get('tension_min_pu') is not None and est.get('tension_max_pu') is not None
                 else None)
        # 021:RF-65: el tamaño de los bancos que falten, por tensión.
        por_tension = bancos_kvar_por_tension(datos_perfil()) if completar_bancos else None
    except (PerfilError, AjusteError) as exc:
        raise UserError(f'Perfil de empresa: {exc}') from exc
    requested_feeders = [str(row.get('alimentador') or '').strip() for row in filas]
    action_context = native_action_context(ws, project, requested_feeders, 'ajuste')
    project_binding = PowerFactoryProjectBinding.from_dict(action_context['binding'])
    varios = len(filas) > 1
    stamp = _time.strftime('%Y%m%d_%H%M%S')
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:12]
    fuera = {str(c).strip() for c in desconectados or [] if str(c).strip()}
    ajustes, avisos, paths = [], [], []
    #: 022:RF-96: los que miden más de lo que su red puede dar ni a la carga cíclica de su placa, para reconstruirlos.
    red_insuficiente: list[dict[str, Any]] = []
    #: 022:RF-96: alimentador → la mayor fracción de la energía de su cabecera que mide un cliente fijo suyo.
    fracciones_clientes: dict[str, float] = {}
    #: 022:RF-112: alimentador sin una medición de cabecera válida → su causa; queda fuera de servicio, sin calibrar.
    fuera_de_servicio: dict[str, str] = {}
    #: 028:RF-47: los ya calibrados con la misma huella, que no se repiten.
    al_dia: list[str] = []
    # 025:RF-14, RF-17, RF-18: el año de la medición decide en qué casos se calibra. Los
    # casos sin año son los del año con que se calibraron; otro año va a «Sin proyecto
    # <año>», copia del «Caso base», sin mezclarse con el otro (usuario, 2026-10-23).
    from ...aplicacion.estudios_pf import SIN_PROYECTO
    anio_base, aviso_anio = anio_de_los_casos(ws, project)
    anio_casos = (anio_medicion if anio_medicion and anio_base and anio_medicion != anio_base
                  else None)
    if aviso_anio:
        avisos.append(aviso_anio)
    # El mismo nombre que da ``tools/casos_pf.nombre_caso``; el guion lo confirma en su informe.
    caso_calibracion = f'{SIN_PROYECTO} {anio_casos}' if anio_casos else SIN_PROYECTO
    # 015:RF-13, RF-15: sin «Caso base» verificado no se calibra; con varios, los demás sí.
    # 015:RF-70, regla del usuario (2026-11-13): un proyecto sin ninguna conversión vinculada no tiene contra qué
    # verificarse; se calibra con lo que trae DIgSILENT y se dice, en vez de bloquearlo.
    if project_binding.origen == 'proyecto':
        sin_verificar = {}
        avisos.append('Sin conversión vinculada: el «Caso base» no se verifica contra un DGS y se calibra con los datos '
                      'del propio proyecto de DIgSILENT.')
    else:
        sin_verificar = caso_base_verificado(ws, project, requested_feeders)
    # 032:RF-14: las fichas de los conductores, una vez para todo el proyecto.
    fichas_conductores = fichas_conductores_de(ws)
    red_fuente = None                       # 098:RF-14: se lee una vez, con el primer plan
    for fila in filas:
        alim_fila = str(fila.get('alimentador') or '').strip()
        if alim_fila in sin_verificar:
            motivo = (f"{alim_fila}: su «Caso base» no está verificado "
                      f"({', '.join(sin_verificar[alim_fila])}); verifíquelo en el paso 1.1.")
            if not varios:
                raise UserError(motivo)
            avisos.append(motivo + ' No se calibra.')
            continue
        if fila.get('balance_imposible'):
            # 039:RF-50 (Nasca, 2026-12-04): una máxima que su barra o sus SED no pueden llevar no entra al flujo común;
            # LL204 con 5 348 kW dejó sin calibrar a los 13. Los demás se calibran; él sigue con la demanda que tiene.
            if not varios and not (alim_fila and sistema_del_proyecto(ws, project) is not None):
                raise UserError(str(fila['balance_imposible']))
            avisos.append(str(fila['balance_imposible']))
            continue
        alimentador = str(fila.get('alimentador') or '').strip()
        pre = f'{alimentador}: ' if varios and alimentador else ''
        # Spec 021: con central, el objetivo es por zonas y en el registro de la máxima de
        # demanda (RF-33) o en el coincidente (RF-50); el mes de los clientes, el de ese
        # registro. La cabecera puede ser negativa (NA295 el 2026-07-23 10:00: −1 520,8 kW,
        # la central exporta hacia la SET): el objetivo del plan es la demanda del
        # alimentador, aguas arriba + aguas abajo, y la cabecera queda como dato.
        central = (_central_del_plan(ws, job_id, alimentador, str(fila.get('medidor') or ''),
                                     (centrales or {}).get(alimentador), avisos, pre)
                   if alimentador and not fila.get('error') else None)
        try:
            if central:
                m = central['maxima']
                objetivo = Objetivo(
                    kw=float(m['demanda_kw']),
                    kvar=float((m.get('arriba_kvar') or 0.0) + (m.get('abajo_kvar') or 0.0)),
                    medidor=str(fila.get('medidor') or ''), alimentador=alimentador,
                    fecha=m.get('fecha'))
            else:
                objetivo = objetivo_de(fila)
        except AjusteError as exc:
            # 022:RF-112: en un proyecto por sistema, también uno solo queda fuera de servicio en vez de parar.
            if not varios and not (alimentador and sistema_del_proyecto(ws, project) is not None):
                raise UserError(str(exc)) from exc
            # RF-14: un medidor sin máxima no impide ajustar los demás alimentadores. 022:RF-112 (Pisco, 2026-12-03:
            # AL107 y SI114 sin kW positivo, PI101 sin registro en el instante del sistema): sin medición válida, fuera
            # de servicio y sin calibrar.
            if alimentador:
                fuera_de_servicio[alimentador] = str(exc)
            avisos.append(f"{fila.get('alimentador') or fila['medidor']}: no se ajusta. {exc}")
            continue
        alimentador = objetivo.alimentador.strip()
        if not alimentador:
            raise UserError(f'{objetivo.medidor}: la máxima no dice de qué alimentador es.')
        pre = f'{alimentador}: ' if varios else ''
        criterio_fijas = criterio_de(alimentador, criterio_general, por_alimentador)   # 039:RF-8
        previa_cal = (ws.calibraciones.get(clave_calibracion(project, anio_casos)) or {}).get(alimentador) or {}
        if (varios and not recalibrar_todo and previa_cal.get('cuadrado') and previa_cal.get('firma')
                and previa_cal['firma'] == firma_de_calibracion(ws, objetivo.medidor, objetivo.kw, objetivo.kvar,
                                                                objetivo.fecha, criterio_fijas)):
            # 028:RF-47: la misma medida, el mismo criterio y las mismas correcciones: daría lo mismo.
            al_dia.append(alimentador)
            avisos.append(f"{alimentador}: ya está calibrado con la misma medida, criterio y correcciones "
                          f"({previa_cal.get('nombre') or 'su calibración'}): no se repite.")
            continue
        maximum_period = periodo_de_fecha(central['maxima']['fecha'] if central else objetivo.fecha)
        client_period = _periodo_clientes_para_maxima(ws, maximum_period)
        if client_period.status != 'NO_CLIENT_BOOK':
            if maximum_period is None:
                raise UserError(
                    f'MAXIMUM_PERIOD_UNKNOWN: {objetivo.medidor} no tiene una fecha '
                    'que demuestre el mes de la máxima.'
                )
            if client_period.period is None:
                raise UserError(
                    'CLIENT_PERIOD_UNKNOWN: '
                    + (client_period.warning or 'el libro activo no demuestra su mes')
                )
            previo = client_period.status == 'CLIENT_PERIOD_PREVIOUS'           # 035:RF-17
            otro = maximum_period != client_period.period and not previo
            period_evidence = {
                'status': ('CLIENT_PERIOD_PREVIOUS' if previo else
                           'CLIENT_PERIOD_MISMATCH' if otro else 'CLIENT_PERIOD_MATCH'),
                'maxima': maximum_period, 'clientes': client_period.period,
            }
            if otro:
                # 035:RF-19: un libro de otro mes no bloquea (usuario, 2026-10-29: «cuando se
                # hace cambio de mes con otro mes que no sea el de la cabecera no debe bloquear
                # nada»); se cruza con ese libro y se dice.
                client_period = replace(client_period, warning=(
                    f'La máxima es de {maximum_period} y el libro de clientes '
                    f'{client_period.file} es de {client_period.period}: se usan sus clientes, '
                    'sin el registro de la fecha de la máxima (035:RF-19).'))
            if (previo or otro) and pre + client_period.warning not in avisos:
                avisos.append(pre + client_period.warning)
        else:
            period_evidence = {
                'status': 'NO_CLIENT_BOOK', 'maxima': maximum_period, 'clientes': None,
            }
            if client_period.warning and client_period.warning not in avisos:
                avisos.append(client_period.warning)
        # 021:RF-79 a RF-82, RF-84, RF-85: la consigna de la fuente de este alimentador.
        # Un alimentador que no está en ``tensiones_fuente`` es uno cuyo campo el operador no tocó.
        indicadas = {clave_codigo(a): v for a, v in (tensiones_fuente or {}).items()}
        tocada = clave_codigo(alimentador) in indicadas
        tension, aviso = consigna_de_la_fuente(
            tension_medida_de_la_fuente(fila, barras), del_operador=tocada or tension_fuente_pu is not None,
            pu_operador=indicadas[clave_codigo(alimentador)] if tocada else tension_fuente_pu)
        if aviso:
            avisos.append(f'{alimentador}: {aviso}')
        kva_entrada, aviso = _kva_de_la_entrada(ws, alimentador)
        if not kva_entrada:
            # 095:RF-4: sin la fuente cargada en este espacio, la del DGS con que se convirtió el proyecto.
            kva_entrada = _kva_del_dgs_del_proyecto(ws, project)
            if kva_entrada:
                aviso = ''
        if aviso:
            avisos.append(pre + aviso)
        kva_entrada, implicados = _kva_reconstruido(ws, project, alimentador,
                                                    kva_entrada)                # 022:RF-63
        clientes: list[dict] = []
        fuera_de_la_red: list[dict] = []                                      # 038:RF-9
        avisos_max: list[str] = []
        # 025:RF-11: sin libro del mes de su máxima, todas sus SED por kVA.
        if (hay_suministros(ws) and ws.demanda.get('clientes')
                and client_period.status != 'NO_CLIENT_BOOK'):
            # 004:RF-67: los clientes fijos en el registro del objetivo (el instante de su
            # barra de 60 kV o la máxima del alimentador), coincidentes con él.
            try:
                instante_obj = datetime.fromisoformat(str(objetivo.fecha)) if objetivo.fecha else None
            except ValueError:
                instante_obj = None
            cruce = demanda_clientes(
                ws, sorted(implicados) or [alimentador], periodo=client_period.period,
                instante=instante_obj, criterio=criterio_fijas, a_su_maxima=sorted(marcados),
            )
            avisos_max = cruce.get('avisos_a_su_maxima') or []
            ambiguas = [c for c in cruce['no_cruzados'] if len(c.get('radiales_fuente') or []) > 1]
            if ambiguas:
                raise UserError('ASIGNACION_SED_AMBIGUA: no se puede preparar el ajuste; '
                                + '; '.join(c['motivo'] for c in ambiguas))
            clientes = cruce['cruzados']
            # 038:RF-9: la fija cuya SED está en otro alimentador (de su SET o del sistema) se calibra donde está; la
            # que no está en ninguno de la red cargada no entra, y se dice qué hacer. Nada se bloquea.
            for c in clientes:
                if c.get('ubicacion_sed') in ('misma_set', 'otra_set', 'no_en_red') and c.get('nota_asignacion'):
                    aviso = f"{alimentador}: fija {c.get('codigo')} ({c.get('nombre') or 'sin nombre'}): {c['nota_asignacion']}"
                    if aviso not in avisos:
                        avisos.append(aviso)
            fuera_de_la_red = [{'codigo': c.get('codigo'), 'nombre': c.get('nombre'), 'sed': c.get('sed'),
                                'alimentador_libro': c.get('radial_libro') or c.get('radial')}
                               for c in clientes if c.get('ubicacion_sed') == 'no_en_red']
            if implicados:
                # 022:RF-63: el libro de suministros dice el alimentador de siempre (RADIAL);
                # en una red reconstruida, los clientes son los de sus SED en el DGS: los
                # fijos de TM194 pasan con su SED a TM196.
                clientes = [c for c in clientes if str(c.get('sed') or '').strip() in kva_entrada]
        elif not paths:
            avisos.append('Sin libros de suministros y de clientes: todas las SED se reparten por kVA.')
        apagados = [c for c in clientes if str(c.get('codigo') or '').strip() in fuera]
        clientes = [c for c in clientes if str(c.get('codigo') or '').strip() not in fuera]
        # 039:RF-4: con «coincidente», una fija sin su registro del instante no toma otro y
        # no se aplica hasta que el operador elija el periodo de esa fecha o el máximo del mes.
        sin_registro = [c['sin_coincidente'] for c in clientes if c.get('sin_coincidente')]
        if sin_registro:
            motivo = pre + 'FIJAS_SIN_REGISTRO_COINCIDENTE: ' + ' '.join(sin_registro)
            if not varios:
                raise UserError(motivo)
            avisos.append(motivo + ' No se calibra.')
            continue
        # 015:RF-73 (a): los registros del mes en que un cliente mide más que su cabecera. 039:RF-24: antes de las fijas,
        # porque el diagnóstico corrige la fila del cliente (FM deducido o registro excluido) y lo dice.
        evidencia_fijas = (_evidencia_fijas(ws, job_id, client_period.period, clientes, objetivo.medidor)
                           if clientes and not central else {})
        for ev in evidencia_fijas.values():
            texto = (ev.get('diagnostico') or {}).get('texto')
            if texto and pre + texto not in avisos:
                avisos.append(pre + texto)
            fraccion = (ev.get('diagnostico') or {}).get('fraccion_energia')                    # 022:RF-96
            if fraccion is not None:
                fracciones_clientes[alimentador] = max(float(fraccion), fracciones_clientes.get(alimentador, 0.0))
        # 039:RF-42 (usuario, 2026-12-04): la equivalencia dudosa ya no aparta al alimentador; con su medidor se calibra
        # como dedicado a su cliente (``mantener_fija``) y su diagnóstico va en los avisos de arriba.
        fixed = fijas_de(clientes, objetivo, fp_min_fijas)
        # 039:RF-52: el cliente que es su alimentador y cuyo registro de la máxima no explica su cabecera (SM119, Ica).
        fixed, avisos_dedicado = fija_dedicada_desde_cabecera(
            fixed, [ev.get('diagnostico') for ev in evidencia_fijas.values()], objetivo)
        for aviso in avisos_dedicado:
            if pre + aviso not in avisos:
                avisos.append(pre + aviso)
        # 039:RF-18, RF-19: los clientes a su máxima, con lo que se escribe en su SED como fija; las
        # escaladas llenan lo que falta hasta la cabecera, como con cualquier fija.
        nombres = {str(c.get('codigo') or ''): c.get('nombre') for c in clientes}
        fijas_max = [{'codigo': d['cliente'], 'nombre': nombres.get(d['cliente']), 'sed': item.sed,
                      'p_kw': d['p_kw'], 'q_kvar': d['q_kvar'], 'fecha': d.get('fecha'), 'metodo': d['metodo']}
                     for item in fixed.values() for d in item.derivaciones
                     if clave_codigo(d['cliente']) in marcados]
        for aviso in avisos_max:
            if pre + aviso not in avisos:
                avisos.append(pre + aviso)
        fixed_evidence = [{
            'sed': item.sed, 'p_kw': item.kw, 'q_kvar': item.kvar, 'fp': item.fp,
            'clientes': list(item.clientes), 'derivaciones': list(item.derivaciones),
            'avisos': list(item.avisos),
        } for item in fixed.values()]
        for item in fixed.values():
            avisos.extend(pre + warning for warning in item.avisos if pre + warning not in avisos)
        # 022:RF-55: Chincha (2026-10-18), TM196 medía 3 133 kW con unos 230 kVA: su factor de escala de 13,7 hundía
        # la tensión y el sistema entero no convergía. 022:RF-95: hasta la carga cíclica de IEC 60076-7 se calibra.
        se_calibra, motivo = (capacidad_de_calibrar(alimentador, objetivo.kw, kva_entrada, fixed, fp_cargas,
                                                    bool(implicados)) if not central else (True, ''))
        if not se_calibra:
            red_insuficiente.append({'alimentador': alimentador, 'medido_kw': objetivo.kw,                # 022:RF-96
                                     'medidor': objetivo.medidor,
                                     'capacidad_kw': _capacidad_de_la_red(kva_entrada, fixed, fp_cargas,
                                                                          bool(implicados))})
            # 022:RF-117 también con uno solo: TM103 (Chincha, 2026-12-04) cortaba aquí con 400 y su máxima con el
            # tope (RF-116, RF-118) no se buscaba. El plan sin token lo dice (``plan_sin_ajustes``).
            avisos.append(motivo)
            continue
        if motivo:
            avisos.append(motivo)
        plan = {
            'schema': 'convertersmartgrid-ajuste-cabecera-v2', 'project': project.strip(),
            'folder': carpeta_de(ws, project), 'feeder': alimentador, 'stamp': stamp,
            'source': {
                'source_run_id': project_binding.source_run_id,
                'source_mode': project_binding.source_mode,
                'source_fingerprint': project_binding.source_fingerprint,
            },
            'project_binding': project_binding.as_dict(),
            'native_action_context': native_action_context(
                ws, project, [alimentador], 'ajuste',
            ),
            'periodo': period_evidence,
            'client_evidence': client_period.to_dict(),
            'criterio_fijas': criterio_fijas,                                    # 039:RF-6
            'fijas_a_su_maxima': fijas_max,                                      # 039:RF-18
            'fixed_load_evidence': fixed_evidence,
            'fijas_fuera_de_la_red': fuera_de_la_red,                              # 038:RF-9
            'variacion': f'Ajuste_{alimentador}_{stamp}',
            'objetivo': {'kw': objetivo.kw, 'kvar': objetivo.kvar, 'medidor': objetivo.medidor,
                         'alimentador': alimentador, 'fecha': objetivo.fecha},
            'clientes': clientes, 'desconectados': apagados, 'kva_entrada': kva_entrada,
            # 015:RF-73 (a), 039:RF-24: lo que queda sin explicar, con su diagnóstico; el guion libera esas fijas.
            'evidencia_fijas': evidencia_fijas,
            'tolerancia': tolerancia,
            # 022:RF-41b, RF-44: la barra de SET con medidor del alimentador, si la tiene.
            'barra_set': next((b for b in barras or []
                               if alimentador.upper() in b.get('alimentadores', [])), None),
            # 021:RF-61, RF-79: la consigna de la fuente en pu, o None (la de la red queda); con la
            # medida, su kV para que el guion la pase a pu con la nominal de su red externa (RF-75).
            'tension_fuente_pu': (tension or {}).get('pu'),
            'tension_fuente': tension,
            # 021:RF-64, RF-65: poner los bancos que falten, con el tamaño de su tensión.
            'completar_bancos': completar_bancos,
            # 083:RF-31: el guion pone los transformadores de la ficha antes de calibrar, sin repetir.
            'transformadores_automaticos': transformadores_automaticos,
            # 101:RF-16: antes de calibrar, los transformadores vuelven a los del archivo (solo la primera pasada).
            'transformadores_del_archivo': transformadores_del_archivo,
            # 015:RF-77: la media medida del periodo, para ver si la red convertida puede llevarla.
            'promedio_kw': fila.get('promedio_kw'),
            'bancos_kvar_por_tension': {str(k): v for k, v in (por_tension or {}).items()},
            # 015:RF-54: solo las escaladas; None deja la Q del archivo (RF-55).
            'factor_potencia_cargas': fp_cargas,
            'factor_potencia_minimo_fijas': fp_min_fijas,
            'factor_potencia_minimo_escaladas': fp_min_escaladas,
            # 041:RF-9: las SED con su demanda medida en «3.1 Demandas en bloque», fijas.
            'sed_medidas': sed_medidas_de(ws, project, kva_entrada),
            # 041:RF-1 a RF-7: el reparto probabilístico de las escaladas, con una semilla que
            # sale de lo que se calibra (la misma máxima, el mismo sorteo) y se guarda.
            'probabilistico': {
                'n': prob_perfil.n if prob_perfil else N_PROBABILISTICO,
                'semilla': zlib.crc32(f'{project.strip()}|{alimentador}|{objetivo.fecha}'.encode()),
                'perfil': ({'dispersion': prob_perfil.dispersion, 'pendiente': prob_perfil.pendiente}
                           if prob_perfil else None)},
            'banda_tension': banda,
            # 020:RF-6 a RF-12: las fichas del perfil para proponer transformadores nuevos;
            # el guion las valida con la misma lectura (020:RF-31).
            'transformadores_sed': seccion_transformadores_sed(),          # 020:RF-63: del perfil o del conversor
            # 032:RF-14: el «Caso base» lleva los conductores del archivo; su ficha se pone
            # en «Sin proyecto», en la variación de los conductores.
            'fichas_conductores': fichas_conductores,
            'caso_base_sin_verificar': {},
            # 025:RF-14, RF-24: el año de la medición y el de los casos en que se graba.
            'anio_medicion': anio_medicion, 'anio_casos': anio_casos, 'caso': caso_calibracion,
            # 014:RF-10: la demanda que dejó la última calibración, para ver lo manual; la
            # de los casos de este año (025:RF-20).
            'ultima_calibracion': (ws.calibraciones.get(clave_calibracion(project, anio_casos))
                                   or {}).get(alimentador),
            # 028:RF-51: lo alcanzado por la calibración interrumpida con esta misma medida.
            'retoma': retoma_del_plan(ws, project, anio_casos, alimentador, firma_de_calibracion(
                ws, objetivo.medidor, objetivo.kw, objetivo.kvar, objetivo.fecha, criterio_fijas)),
        }
        # 035:RF-21, RF-22: con una calibración anterior en estos casos, es la recalibración
        # n.º k y cuadra P y Q; la primera (0) solo la P.
        previa = (ws.calibraciones.get(clave_calibracion(project, anio_casos)) or {}).get(alimentador)
        plan['recalibracion'] = 0 if not previa else int(previa.get('recalibracion') or 0) + 1
        # 098:RF-14: para reconocer la transferencia que hizo el operador y calibrar con la red de la fuente.
        if red_fuente is None:
            red_fuente = _red_de_la_fuente_del_plan(ws, project.strip())
        plan.update(red_fuente)
        if central:
            plan['central'] = central
        nombre = (f'ajuste_cabecera_{token}.json' if not varios
                  else f'ajuste_cabecera_{token}_{len(paths) + 1}.json')
        path = ws.plans_dir / nombre
        write_json_atomic(path, plan)                                 # 001:RF-5 (H14)
        paths.append(str(path))
        ajustes.append({'feeder': alimentador, 'objetivo': plan['objetivo'],
                        'n_clientes': len(clientes), 'n_desconectados': len(apagados),
                        'n_sed_fijas': len(fixed_evidence),
                        'fijas_a_su_maxima': fijas_max,                          # 039:RF-18
                        'n_sed_escaladas_estimadas': max(0, len(kva_entrada) - len(fixed_evidence)),
                        'n_kva_entrada': len(kva_entrada), 'periodo': period_evidence,
                        'client_evidence': client_period.to_dict(),
                        # 021:RF-83: qué consigna va a su fuente y de dónde sale.
                        'tension_fuente': tension, 'tension_fuente_origen': origen_de_la_tension(tension)})
    # 022:RF-112: en un proyecto por sistema eléctrico, los que la tabla de equivalencias no asocia a ningún medidor de
    # cabecera (022:RF-97) también quedan fuera de servicio; nunca por no tener una calibración en este espacio (Pisco,
    # 2026-12-03: AL209 y CHI201, calibrados en otro espacio, salían «sin medidor»).
    sistema = sistema_del_proyecto(ws, project)
    if sistema is not None:
        sistema['sin_medidor'] = sin_medidor_de_cabecera(ws, list(sistema['alimentadores']))
        for a in sistema['sin_medidor']:
            fuera_de_servicio.setdefault(a, 'sin medidor de cabecera en la tabla de equivalencias')
    if not ajustes and fuera_de_servicio and (varios or sistema is not None):
        # 022:RF-112: nada que calibrar, pero sí cabeceras que abrir: un plan por alimentador, solo para eso.
        for a, causa in fuera_de_servicio.items():
            path = ws.plans_dir / f'ajuste_cabecera_{token}_{len(paths) + 1}.json'
            write_json_atomic(path, {
                'schema': 'convertersmartgrid-ajuste-cabecera-v2', 'project': project.strip(),
                'folder': carpeta_de(ws, project), 'feeder': a, 'stamp': stamp,
                'project_binding': project_binding.as_dict(),
                'native_action_context': native_action_context(ws, project, [a], 'ajuste'),
                'anio_casos': anio_casos, 'anio_medicion': anio_medicion, 'caso': caso_calibracion,
                'solo_fuera_de_servicio': True, 'fuera_de_servicio': {a: causa}})
            paths.append(str(path))
    elif paths:
        # 022:RF-113: los que se calibran ahora y una calibración anterior dejó fuera de servicio (PU202 y PU203, Nasca,
        # 2026-12-04, que pasan a calibrarse con su barra) vuelven a servicio: el guion cierra su cabecera otra vez.
        from ...adaptadores.entradas_calibracion import fuera_de_servicio_anterior

        anterior = fuera_de_servicio_anterior(project.strip())
        en_servicio = sorted({str(a['feeder']) for a in ajustes if str(a['feeder']).upper() in anterior})
        if fuera_de_servicio or en_servicio:
            primero = json.loads(Path(paths[0]).read_text(encoding='utf-8'))
            primero['fuera_de_servicio'] = fuera_de_servicio
            primero['en_servicio'] = en_servicio
            write_json_atomic(Path(paths[0]), primero)
            if en_servicio:
                avisos.append(f"{', '.join(en_servicio)}: estaban fuera de servicio y ahora se calibran; su cabecera se "
                              'cierra otra vez.')
    if not ajustes and not paths and al_dia:
        # 028:RF-47: todo al día: no hay nada que calibrar, y no es un error.
        return {'token': None, 'al_dia': al_dia, 'feeders': [], 'ajustes': [], 'avisos': avisos}
    if red_insuficiente:
        # 022:RF-96: solo con un donante de su misma SET (ver ``donantes_de_la_red``); sin él, es su medidor.
        try:
            estructura, _origen = _estructura_y_origen(ws)
        except UserError:
            estructura = None

        def set_de(a: str) -> str | None:
            st = estructura.set_de(a) if estructura is not None else None
            return st.codigo if st is not None else None

        red_insuficiente = donantes_de_la_red(red_insuficiente, fracciones_clientes, set_de)
        con = [x for x in red_insuficiente if x['donantes']]
        sin = [x for x in red_insuficiente if not x['donantes']]
        if con:
            avisos.append('Su red está en un vecino de su SET: ' + ', '.join(
                f"{x['alimentador']} en {' o '.join(x['donantes'])}" for x in con)
                + '; se reconstruyen por medida con la red vecina.')
        if sin:
            avisos.append('Su medida no cabe en su red y ningún vecino de su SET tiene clientes que midan más que su '
                          'cabecera: ' + ', '.join(x['alimentador'] for x in sin)
                          + '; no se reconstruye: revise su medidor.')
    if not ajustes and not paths:
        return plan_sin_ajustes(red_insuficiente, avisos)                                # 022:RF-117
    feeders = [a['feeder'] for a in ajustes] or list(fuera_de_servicio)
    # 022:RF-52, RF-53: en un proyecto por sistema eléctrico, lo que pasa con cada alimentador se dice.
    if sistema is not None:
        calibrados = {a['feeder'].upper() for a in ajustes}
        sistema['calibrados'] = [a['feeder'] for a in ajustes]
        # 028:RF-41: los que no se eligieron y tienen medición no se escriben: conservan su calibración. Pisco
        # (2026-11-05, solo AL299 y PA297) decía de los otros 20 «sin medidor… con la demanda del archivo».
        fuera = {a.upper() for a in fuera_de_servicio}
        sistema['fuera_de_servicio'] = dict(fuera_de_servicio)                           # 022:RF-112
        previas = {a.upper() for a in (ws.calibraciones.get(clave_calibracion(project, anio_casos)) or {})}
        if not sistema['sin_medidor']:
            # Sin la tabla de equivalencias no se sabe quién no tiene medidor: los no medidos ni calibrados se dicen,
            # sin sacarlos de servicio por una suposición (022:RF-112).
            sistema['sin_medidor'] = [a for a in sistema['alimentadores'] if a.upper() not in calibrados
                                      and a.upper() not in previas and a.upper() not in fuera]
        sin = {a.upper() for a in sistema['sin_medidor']}
        sistema['conservan'] = [a for a in sistema['alimentadores']
                                if a.upper() not in calibrados and a.upper() not in fuera and a.upper() not in sin]
        sistema.pop('medidores', None)
        if sistema['sin_medidor'] and not set(sin) <= fuera:
            avisos.append(f"{sistema['grupo']}: {len(sistema['sin_medidor'])} de {len(sistema['alimentadores'])} "
                          f"alimentadores sin medidor en esta medición ({', '.join(sistema['sin_medidor'])}): no se "
                          'calibran.')
        if sistema['conservan']:
            avisos.append(f"{sistema['grupo']}: {', '.join(sistema['conservan'])} no se recalibran y conservan su "
                          'última calibración.')
    if fuera_de_servicio:
        avisos.append('Fuera de servicio y sin calibrar, sin una medición de cabecera válida: '
                      + '; '.join(f'{a} ({c})' for a, c in fuera_de_servicio.items()) + '.')
    with ws.lock:
        ws.cargas_planes[token] = {'path': paths[0], 'paths': paths, 'project': project.strip(),
                                   'feeders': feeders, 'applicable': True,
                                   'kind': 'ajuste_cabecera', 'sistema': sistema,
                                   'anio_casos': anio_casos}
    if not ajustes:
        # 022:RF-112 (Nasca, 2026-12-03: PU202 y PU203, los únicos elegidos, sin medida válida): solo cabeceras que
        # abrir; sin ningún ajuste del que tomar el objetivo, el plan reventaba al responder (IndexError).
        return {'token': token, 'project': project.strip(), 'feeders': feeders, 'ajustes': [], 'avisos': avisos,
                'sistema': sistema, 'fuera_de_servicio': dict(fuera_de_servicio),
                'native_action_context': action_context, 'anio_medicion': anio_medicion, 'anio_casos': anio_casos,
                'caso': caso_calibracion, 'criterio_fijas': criterio_general, 'criterios': {}}
    primero = ajustes[0]
    return {'token': token, 'project': project.strip(), 'feeder': primero['feeder'],
            'red_insuficiente': red_insuficiente,                                        # 022:RF-96
            'objetivo': primero['objetivo'], 'tolerancia': tolerancia,
            'n_clientes': primero['n_clientes'], 'n_kva_entrada': primero['n_kva_entrada'],
            'n_sed_fijas': primero['n_sed_fijas'],
            'n_sed_escaladas_estimadas': primero['n_sed_escaladas_estimadas'],
            'periodo': primero['periodo'], 'client_evidence': primero['client_evidence'],
            'source': plan['source'], 'project_binding': plan['project_binding'],
            'native_action_context': action_context,
            'feeders': feeders, 'ajustes': ajustes, 'avisos': avisos, 'sistema': sistema,
            'anio_medicion': anio_medicion, 'anio_casos': anio_casos, 'caso': caso_calibracion,
            'criterio_fijas': criterio_general,
            # 039:RF-8: el de cada alimentador del plan.
            'criterios': {a['feeder']: criterio_de(a['feeder'], criterio_general, por_alimentador) for a in ajustes}}


def firma_de_calibracion(ws: Workspace, medidor: str, kw, kvar, fecha, criterio: str | None) -> str:
    """028:RF-47: la huella de lo que usa la calibración de un alimentador: su medidor, su máxima (kW, kvar y fecha), el
    criterio de las fijas y las correcciones vigentes (las de su cabecera y las de los clientes, 039:RF-39).

    Con la misma huella y una calibración cuadrada, recalibrar daría lo mismo: no se repite. Usuario, 2026-12-01: «en
    nada se debe hacer doble trabajo»; esa noche se recalibraron enteros tres sistemas ya calibrados.
    """
    from ...aplicacion.demanda_medida import clave_codigo

    propio = clave_codigo(medidor or '')
    datos = {
        'medidor': propio,
        'kw': round(float(kw or 0.0), 3), 'kvar': round(float(kvar or 0.0), 3), 'fecha': str(fecha or ''),
        'criterio': criterio or '',
        'cabecera': [c for c in correcciones_vigentes(ws, 'correcciones_cabecera')
                     if clave_codigo(c.get('medidor') or '') == propio],
        'clientes': correcciones_vigentes(ws, 'correcciones_medidor'),
    }
    return hashlib.sha256(json.dumps(datos, sort_keys=True, ensure_ascii=False, default=str)
                          .encode('utf-8')).hexdigest()[:20]


def clave_calibracion(project: str, anio_casos: int | None) -> str:
    """Clave de ``ws.calibraciones``: el proyecto, o ``<proyecto>@<año>`` para los casos de
    un año aparte (025:RF-20). La de 2025 no se compara con lo que dejó la de 2026."""
    p = project.strip()
    return f'{p}@{anio_casos}' if anio_casos else p


def anio_de_los_casos(ws: Workspace, project: str) -> tuple[int | None, str | None]:
    """Año de medición de los casos sin año del proyecto, y un aviso si se dedujo (025:RF-17).

    Se registra en la primera calibración que lo sabe. Un proyecto calibrado antes de esta
    spec no lo guardó: sus casos se toman como del año más reciente de la medición de
    cabecera (en una distribuidora real, los proyectos de 2026 calibrados con la de 2026), y se dice.
    """
    p = project.strip()
    if p in ws.anios_casos:
        return int(ws.anios_casos[p]), None
    registros = ws.calibraciones.get(p) or {}
    anios = {int(r['anio']) for r in registros.values() if isinstance(r, dict) and r.get('anio')}
    if len(anios) == 1:
        return anios.pop(), None
    reciente = max((ws.demanda.get('cabecera') or {}).get('anios') or [], default=None)
    if registros and reciente:
        return int(reciente), (
            f'«{p}» se calibró sin guardar el año de la medición: sus «Sin proyecto» y «Con '
            f'proyecto» se toman como de {reciente}, el año más reciente de la cabecera.')
    return None, None


def _guardar_calibracion(ws: Workspace, project: str, feeder: str, informe: dict, *,
                         anio_casos: int | None = None, anio_medicion: int | None = None) -> None:
    """La demanda que dejó la calibración en cada SED (015, T8; 014:RF-10).

    Por proyecto y año de los casos (025:RF-20), con el año de la medición.

    Sin error y sin revertir: una calibración que no quedó en el escenario no es con la
    que comparar lo que cambie el operador. Solo cuenta si el guion guardó el escenario
    (``escenarios``) o lo encontró ya calibrado: en NA295 (2026-10-17) se registró una que
    no pasó la validación física y no se guardó, y en la siguiente las 93 cargas salían
    «cambiadas a mano», fijas, y ninguna zona de la central quedaba para escalar.
    """
    ya = (informe.get('decision_carga_nativa') or {}).get('status') == 'YA_CARGADO_VALIDADO'
    if (informe.get('error') or informe.get('calibracion_revertida') or not informe.get('sed')
            or not (informe.get('escenarios') or ya)):
        return
    sed = {x['sed']: [(x.get('despues') or {}).get('kw'), (x.get('despues') or {}).get('kvar')]
           for x in informe['sed'] if (x.get('despues') or {}).get('kw') is not None}
    # 014:RF-10: lo que quedó en DIgSILENT, releído tras escribir, y no el reparto calculado.
    # SM298 (2026-10-28): se guardaba el reparto, que no coincide con lo escrito (SE42227
    # 1,718 kW guardados, 1,584 kW en DIgSILENT); la siguiente veía las 306 cargas «cambiadas
    # a mano», las dejaba fijas sin escribirlas, tapaba a los 15 clientes importantes y
    # volvía a guardar el reparto: el error se repetía en cada calibración.
    releidas = (informe.get('relectura_cargas_nativas') or {}).get('despues') or []
    sed.update({x['sed']: [x.get('p_kw'), x.get('q_kvar')] for x in releidas
                if x.get('sed') in sed and x.get('p_kw') is not None})
    # 014:RF-10: también la P y la Q escritas, sin el factor de escala, que es lo que cambia el
    # operador. SM298 (2026-10-28): entre dos calibraciones el scale0 de las escaladas pasó
    # de 0,10214 a 0,10305 sin que nadie tocara la red, y 257 cargas salían «a mano».
    escrita = {x['sed']: [(x.get('escrita') or {}).get('p_kw'), (x.get('escrita') or {}).get('q_kvar')]
               for x in releidas if x.get('sed') in sed and (x.get('escrita') or {}).get('p_kw') is not None}
    # 015:RF-65: los clientes fijos con su FP real (EA/ERI) y el corregido, para el informe.
    fijas = []
    for x in informe['sed']:
        for d in x.get('derivaciones') or []:
            comp = d.get('compensado') or {}
            fijas.append({
                'sed': x['sed'], 'cliente': d.get('cliente'), 'p_kw': d.get('p_kw'),
                'fp_real': comp.get('fp_ea_eri', d.get('fp')), 'fp_corregido': d.get('fp'),
                'q_real_kvar': comp.get('q_ea_eri_kvar', d.get('q_kvar')),
                'q_kvar': d.get('q_kvar'), 'compensado': bool(comp)})
    with ws.lock:
        por_feeder = ws.calibraciones.setdefault(clave_calibracion(project, anio_casos), {})
        # 035:RF-21: la primera calibración es la 0; cada una después, la recalibración n.º k.
        previa = por_feeder.get(feeder)
        numero = 0 if previa is None else int(previa.get('recalibracion') or 0) + 1
        por_feeder[feeder] = {
            'nombre': (f"la {'calibración' if numero == 0 else f'recalibración n.º {numero}'} del "
                       f"{informe.get('stamp') or time.strftime('%Y-%m-%d %H:%M')}"),
            'sed': sed, 'escrita': escrita, 'fijas': fijas, 'cuadrado': bool(informe.get('cuadrado')),
            'escenario': informe.get('escenario'), 'recorded_at': time.time(),
            'anio': anio_medicion, 'caso': informe.get('caso'), 'recalibracion': numero,
            'factor_escala': informe.get('factor_escala'),                  # 083:RF-9
            'perfil_tension': informe.get('perfil_tension'),                # 094:RF-2, RF-3
            # 039:RF-5: la cabecera simulada y los bancos, para la Q de la red sin las cargas.
            'cabecera': {k: (informe.get('cabecera') or {}).get(k) for k in ('kw', 'kvar')},
            'bancos_kvar': (informe.get('cuadre_q') or {}).get('bancos_kvar'),
            # 028:RF-47: con qué se calibró, para no repetirla con lo mismo.
            'firma': firma_de_calibracion(ws, (informe.get('objetivo') or {}).get('medidor') or '',
                                          (informe.get('objetivo') or {}).get('kw'),
                                          (informe.get('objetivo') or {}).get('kvar'),
                                          (informe.get('objetivo') or {}).get('fecha'), informe.get('criterio_fijas'))}
        if anio_medicion and not anio_casos:
            # 025:RF-17: desde ahora los casos sin año son de este año.
            ws.anios_casos.setdefault(project.strip(), int(anio_medicion))
        ws.save()


def _firma_del_informe(ws: Workspace, informe: dict) -> str:
    """028:RF-47: con qué medida, instante y criterio se calibró un alimentador."""
    objetivo = informe.get('objetivo') or {}
    return firma_de_calibracion(ws, objetivo.get('medidor') or '', objetivo.get('kw'), objetivo.get('kvar'),
                                objetivo.get('fecha'), informe.get('criterio_fijas'))


def _guardar_retoma(ws: Workspace, project: str, feeder: str, informe: dict, anio_casos: int | None) -> None:
    """028:RF-51: lo alcanzado por una calibración que no terminó, para retomarla y no empezar de nuevo.

    Usuario, 2026-12-04, al cancelar Ica para que Nasca fuera primero: «debe validar que lo de Ica no se pierda nada al
    retornar; eso debería ser para cualquier alimentador, sistema o empresa: cada vez que se interrumpe o se pasa a otro
    proyecto». Lo que se calibró y guardó ya no se repite (028:RF-47); lo que quedó a medias guarda el factor del último
    flujo bueno con la firma de su medida. La calibración que vale lo borra.
    """
    clave = clave_calibracion(project, anio_casos)
    calibrado = (ws.calibraciones.get(clave) or {}).get(feeder) or {}
    factor = informe.get('factor_escala')
    with ws.lock:
        por_feeder = ws.retomas.setdefault(clave, {})
        if calibrado.get('cuadrado') and calibrado.get('firma') == _firma_del_informe(ws, informe):
            if por_feeder.pop(feeder, None) is not None:
                ws.save()
            return
        if informe.get('error') or not isinstance(factor, (int, float)) or factor <= 0 or not informe.get('objetivo'):
            return
        por_feeder[feeder] = {'factor_escala': float(factor), 'firma': _firma_del_informe(ws, informe),
                              'cancelado': bool(informe.get('cancelado')), 'recorded_at': time.time()}
        ws.save()


def retoma_del_plan(ws: Workspace, project: str, anio_casos: int | None, feeder: str, firma: str) -> dict | None:
    """028:RF-51: la retoma de un alimentador, solo si es de la misma medida; con otra, se empieza de nuevo."""
    retoma = (ws.retomas.get(clave_calibracion(project, anio_casos)) or {}).get(feeder)
    return retoma if retoma and retoma.get('firma') == firma else None


def _correr_guion_ajuste(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                        paths: list[str], reports: list[Path], flag: Path, *,
                        simular: bool) -> tuple[list[dict], int]:
    """Una ejecución de ``tools/ajuste_cabecera_pf.py`` para los alimentadores de un
    proyecto, con un informe por alimentador.

    Todos a la vez, en los mismos flujos de carga (021:RF-54): el usuario, el 2026-10-17,
    «la calibración se debe hacer por proyecto en DIgSILENT […], no de forma
    independiente». La comparten el ajuste (spec 006) y los transformadores nuevos
    (020:RF-25), que recalibran con el mismo guion: aplicando, la calibración que valga
    queda registrada.
    """
    from ...dominio.comprobacion_flujo import motivo_de_informe, veredicto_calibracion

    pf_dir, interpreter = _require_pf()
    cmd = [str(interpreter), str(_script('ajuste_cabecera_pf.py'))]
    for path, report in zip(paths, reports):
        report.parent.mkdir(parents=True, exist_ok=True)
        report.unlink(missing_ok=True)
        cmd += ['--plan', path, '--output-json', str(report)]
    cmd += ['--cancel-file', str(flag)]
    if simular:
        cmd.append('--simular')
    ctx.log(f"Proyecto de DIgSILENT: {project}  ·  "
            + (f'alimentador {feeders[0]}' if len(feeders) == 1 else
               f"alimentadores {', '.join(feeders)}, calibrados a la vez"))
    rc = ctx.run_process(cmd, env=pf_subprocess_env(pf_dir), cwd=str(project_root()),
                         cancel_file=flag)
    if rc == 3:
        flag.unlink(missing_ok=True)
        raise sin_conexion_digsilent()
    informes = []
    # 025:RF-20: el año de los casos y de la medición, del plan que se ejecutó.
    try:
        primero = json.loads(Path(paths[0]).read_text(encoding='utf-8')) if paths else {}
    except (OSError, ValueError):
        primero = {}
    anios = {'anio_casos': primero.get('anio_casos'), 'anio_medicion': primero.get('anio_medicion')}
    for feeder, report in zip(feeders, reports):
        try:
            informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
        except (OSError, ValueError):
            informe = {}
        if not informe:
            informe = {'error': f'El guion terminó con el código {rc} sin dejar informe: vea el Registro.'}
        informe.setdefault('feeder', feeder)
        informe.setdefault('project', project)
        if informe.get('error'):
            ctx.log(f"{feeder}: {informe['error']}")
        elif not simular and not informe.get('cuadrado'):
            ctx.log(f"{feeder}: no quedó calibrado: {motivo_de_informe(informe)} Vea el diagnóstico.")
        if not simular:
            _guardar_calibracion(ws, project, feeder, informe, **anios)
            _guardar_retoma(ws, project, feeder, informe, anios['anio_casos'])          # 028:RF-51
        informes.append(informe)
    for pendiente in veredicto_calibracion(informes)['pendientes']:       # 081:RF-19: lo que dice el trabajo, en su Registro
        ctx.log(f"{pendiente['alimentador']}: {pendiente['estado']}: {pendiente['motivo']}")
    if not simular:
        _libro_de_entradas(ws, ctx, project)                              # 006:RF-49
    if not simular and paths and not primero.get('solo_fuera_de_servicio'):      # 022:RF-112: sin calibración, sin episodio
        # 024:RF-1 / RF-30: un episodio de «Sin proyecto» por proyecto, aceptado solo si
        # todos sus alimentadores cuadran con la medida.
        fallos = any(i.get('error') for i in informes)
        plan_json = json.loads(Path(paths[0]).read_text(encoding='utf-8'))
        _gemelo(ws, ctx, {**plan_json, 'project': project, 'feeders': list(feeders)},
                {'status': 'BLOQUEADO_DATOS' if fallos else 'OK', 'converged': not fallos,
                 'cuadrado': all(i.get('cuadrado') for i in informes)},
                caso='sin_proyecto', rutas={'plan': Path(paths[0]), 'resultado': reports[0]})
    return informes, rc


def _libro_de_entradas(ws: Workspace, ctx: JobContext, project: str) -> Path | None:
    """006:RF-49: el libro de las máximas y los clientes fijos con que se calibró y recalibró el proyecto.

    Reúne los ajustes aplicados de todos los espacios, porque el proyecto de DIgSILENT es uno (018): Pisco se calibró el
    01-12 en un espacio y se recalibró el 03-12 en otro. Un fallo al escribirlo no deshace la calibración: se dice.
    """
    from ...adaptadores.entradas_calibracion import libro_del_proyecto

    nombre = re.sub(r'[^A-Za-z0-9_.-]+', '_', str(project))
    destino = ws.out_dir / f'entradas_calibracion_{nombre}.xlsx'
    try:
        espacios = sorted(p for p in Path(ws.root).parent.iterdir() if p.is_dir())
        resumen = libro_del_proyecto(project, espacios, destino)
    except (OSError, ValueError) as exc:
        ctx.log(f'Libro de entradas de la calibración: no se escribió ({exc}).')
        return None
    ctx.log(f"Libro de entradas de la calibración: {destino.name} ({resumen['alimentadores']} alimentadores, "
            f"{resumen['clientes_fijos']} clientes fijos).")
    return destino


def _verdad_de_la_calibracion(ctx: JobContext, informes: list[dict]) -> dict:
    """Lo que el trabajo dice de sí mismo (081:RF-17 a RF-19, RF-33 a RF-36): nunca «done» con alimentadores sin converger.

    Un sistema de 22 alimentadores terminó «Calibración: done» con 17 NO_CONVERGE, porque un trabajo era «done» con
    solo no lanzar excepción. No para nada: lo calibrado queda, y lo demás se dice.
    """
    from ...dominio.comprobacion_flujo import revisar_huellas, veredicto_calibracion

    verdad = veredicto_calibracion(informes)
    grave = revisar_huellas(informes)
    if grave is not None:
        ctx.log(grave['texto'])
        verdad['caso_base_cambio'] = grave
        if verdad['estado_trabajo'] == 'done':
            verdad['estado_trabajo'] = 'parcial'
    # 086:RF-14: una huella lleva todas las cargas del proyecto; completa queda en el informe en disco.
    for informe in informes:
        if informe.get('caso_base_huella'):
            informe['caso_base_huella'] = {
                k: {c: (informe['caso_base_huella'].get(k) or {}).get(c) for c in ('sha256', 'flujo')}
                for k in ('antes', 'despues')}
    return verdad


def ajuste_ejecutar(ws: Workspace, ctx: JobContext, token: str, *, simular: bool) -> dict:
    """Simula o aplica el ajuste con ``tools/ajuste_cabecera_pf.py`` (RF-19 a RF-22).

    Como las cargas: cancelar no mata el guion, se le avisa con un fichero y termina el
    flujo en curso, dejando el escenario con el último reparto que convergió (RF-22). Con
    varios alimentadores del proyecto, una sola ejecución que los calibra a la vez
    (021:RF-54); el que no se puede preparar queda en su informe (RF-57).
    """
    plan = ws.cargas_planes.get(token)
    if plan is None or plan.get('kind') != 'ajuste_cabecera':
        raise UserError('El plan del ajuste ya no existe: vuelva a prepararlo.')
    paths = plan.get('paths') or [plan['path']]
    if not all(Path(p).is_file() for p in paths):
        raise UserError('El plan del ajuste ya no existe: vuelva a prepararlo.')
    _require_pf()                     # sin DIgSILENT se dice antes de empezar
    escaneo = _escanear_sin_bloquear(ws, ctx, plan['project'], list(plan['feeders']),
                                     plan.get('anio_casos'))                      # 028:RF-16
    modo = 'simulacion' if simular else 'aplicacion'
    flag = ws.plans_dir / f'cancelar_{token}.flag'
    flag.unlink(missing_ok=True)
    varios = len(paths) > 1
    reports = [ws.out_dir / f'ajuste_cabecera_{modo}_{token}{f"_{n + 1}" if varios else ""}.json'
               for n in range(len(paths))]
    informes, rc = _correr_guion_ajuste(ws, ctx, plan['project'], list(plan['feeders']),
                                        list(paths), reports, flag, simular=simular)
    flag.unlink(missing_ok=True)
    errores = [i for i in informes if i.get('error')]
    if errores and len(errores) == len(informes):
        raise UserError(' · '.join(f"{i['feeder']}: {i['error']}" if varios else i['error']
                                   for i in errores))
    resultado = {'returncode': rc, 'modo': informes[0].get('modo'),
                 'report': reports[0].name, 'reports': [r.name for r in reports],
                 'project': plan['project'], 'feeders': plan['feeders'], 'token': token,
                 'informe': informes[0], 'informes': informes,
                 'sistema': plan.get('sistema'),                                  # 022:RF-53
                 'escaneo': (escaneo or {}).get('resumen'),                       # 028:RF-16
                 **_verdad_de_la_calibracion(ctx, informes)}
    if simular:                                                                   # 101:RF-13
        return resultado
    return _transformadores_hasta_converger(ws, ctx, token, resultado)


#: Rondas de transformadores nuevos dentro de una calibración (101:RF-5).
RONDAS_TRANSFORMADORES = 3


def cambios_automaticos(informes: list[dict], hechos: Mapping[tuple[str, str], tuple[Any, Any]],
                        ) -> tuple[dict[str, list[dict]], list[str]]:
    """Las SED cuyo transformador impide calibrar, con su propuesta de la 020 (101:RF-1, RF-4, RF-6, RF-12).

    Solo las que pasan del 100 % de su potencia instalada: fijas (020:RF-1) y, tras el reparto, también
    escaladas (032:RF-22). Las que están entre el umbral del perfil y el 100 % quedan para el operador.
    ``hechos`` son las ya aplicadas, ``(alimentador, sed) -> (kva, unidades)``: la misma propuesta no
    vuelve a aplicarse. Devuelve los cambios por alimentador y, por SED sin propuesta, su motivo (RF-7).
    """
    from ...dominio.comprobacion_flujo import NO_QUEDO_BIEN

    if not any(i.get('error') or i.get('status') in NO_QUEDO_BIEN or i.get('cuadrado') is False
               for i in informes):
        return {}, []
    cambios: dict[str, list[dict]] = {}
    sin: list[str] = []
    for informe in informes:
        feeder = str(informe.get('feeder'))
        candidatas = {x['sed']: x for x in informe.get('fijas_sobre_su_transformador') or []}
        candidatas.update({x['sed']: x for x in (informe.get('sed_sobre_umbral') or {}).get('sed') or []
                           if x.get('nivel') == 'sobre_100'})
        for sed, x in candidatas.items():
            p = x.get('propuesta') or {}
            trs = x.get('transformadores') or []
            if p.get('kva') is None or len(trs) != 1:
                motivo = (p.get('motivo') or (f'{len(trs)} transformadores en la SED (020:RF-12)' if len(trs) > 1
                                              else 'sin transformador ni propuesta'))
                sin.append(f'{feeder}: {sed}: {motivo}')
                continue
            if hechos.get((feeder, sed)) == (p['kva'], p.get('unidades') or 1):
                continue
            cambios.setdefault(feeder, []).append({'sed': sed, 'transformador': trs[0]['transformador'],
                                                   'propuesta': p})
    return cambios, sin


def _transformadores_hasta_converger(ws: Workspace, ctx: JobContext, token: str, resultado: dict) -> dict:
    """Cambia los transformadores que impiden calibrar y recalibra, sin esperar al operador (spec 101).

    CA191 + CHN192 (2026-11-09): SE20701 pedía 1 506 kVA con 50 kVA y la calibración quedaba sin
    validar hasta pulsar «Implementar transformadores». El usuario: «no se acepta que no converge».
    """
    rondas: list[dict] = []
    hechos: dict[tuple[str, str], tuple[Any, Any]] = {}
    while True:
        cambios, sin = cambios_automaticos(resultado['informes'], hechos)
        for motivo in sin:                                                         # 101:RF-7
            ctx.log(f'Sin transformador nuevo para {motivo}.')
        if not cambios:                                                            # 101:RF-6
            break
        if len(rondas) >= RONDAS_TRANSFORMADORES:                                  # 101:RF-5
            ctx.log(f'Tras {RONDAS_TRANSFORMADORES} rondas de transformadores nuevos la calibración '
                    'sigue sin quedar válida: vea su motivo.')
            break
        if ctx.job.cancel.is_set():                                                # 101:RF-10, RF-11
            ctx.log('Trabajo cancelado: no se cambian más transformadores; los cambiados se conservan.')
            break
        ronda = {'ronda': len(rondas) + 1, 'cambios': {}}
        for feeder, cs in cambios.items():
            for c in cs:
                x = next(y for i in resultado['informes'] if str(i.get('feeder')) == feeder
                         for y in [*(i.get('fijas_sobre_su_transformador') or []),
                                   *((i.get('sed_sobre_umbral') or {}).get('sed') or [])]
                         if y['sed'] == c['sed'])
                tr = x['transformadores'][0]
                p = c['propuesta']
                fila = {'sed': c['sed'], 'antes_kva': tr.get('kva'), 'antes_unidades': tr.get('unidades') or 1,
                        'kva': p['kva'], 'unidades': p.get('unidades') or 1}
                ronda['cambios'].setdefault(feeder, []).append(fila)
                hechos[(feeder, c['sed'])] = (fila['kva'], fila['unidades'])
                ctx.log(f"{feeder}: {c['sed']} no cabe en su transformador: "                     # 101:RF-8
                        f"{fila['antes_unidades']} × {float(fila['antes_kva'] or 0):g} kVA → "
                        f"{fila['unidades']} × {fila['kva']:g} kVA (ronda {ronda['ronda']}).")
        rondas.append(ronda)
        ctx.log(f"Ronda {ronda['ronda']} de transformadores nuevos y recalibración del proyecto (101:RF-2, RF-3).")
        try:
            nuevo = ajuste_transformadores_varios(ws, ctx, token, cambios)
        except UserError as exc:
            # El error queda dicho y el resultado de la ronda anterior se conserva (020:RF-32).
            ctx.log(f"Ronda {ronda['ronda']} de transformadores nuevos sin terminar: {exc}")
            break
        resultado ={**resultado, **nuevo, 'sistema': resultado.get('sistema'),
                     'escaneo': resultado.get('escaneo')}
    resultado['transformadores_automaticos'] = rondas                              # 101:RF-9
    return resultado


def _plan_y_sufijo(plan: dict, feeder: str) -> tuple[str, str]:
    paths = plan.get('paths') or [plan['path']]
    if feeder not in plan['feeders']:
        raise UserError(f'{feeder} no está en este ajuste: vuelva a prepararlo.')
    n = plan['feeders'].index(feeder)
    return paths[n], (f'_{n + 1}' if len(paths) > 1 else '')


def ajuste_transformadores_pedido(ws: Workspace, token: str, feeder: str,
                                  seds: list[str]) -> list[dict]:
    """Las propuestas de las SED marcadas, tomadas del último informe del ajuste (020:RF-13).

    No se acepta lo que mande el navegador: solo la propuesta que dio el guion para ese
    plan y ese alimentador, al simular o al aplicar, la más reciente de las dos.
    """
    plan = ws.cargas_planes.get(token)
    if plan is None or plan.get('kind') != 'ajuste_cabecera':
        raise UserError('El plan del ajuste ya no existe: vuelva a prepararlo.')
    if not seds:
        raise UserError('Marque al menos una SED para implementar sus transformadores.')
    _, sufijo = _plan_y_sufijo(plan, feeder)
    informes = [p for p in (ws.out_dir / f'ajuste_cabecera_{m}_{token}{sufijo}.json'
                            for m in ('simulacion', 'aplicacion')) if p.is_file()]
    if not informes:
        raise UserError(f'{feeder}: simule o aplique el ajuste antes de implementar transformadores.')
    ultimo = max(informes, key=lambda p: p.stat().st_mtime)
    try:
        informe = json.loads(ultimo.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise UserError(f'No se pudo leer el informe del ajuste ({ultimo.name}): {exc}') from exc
    # 032:RF-22: las SED sobre el umbral tras calibrar (fijas y escaladas); las fijas de la
    # 020, que también salen al simular, valen si no hay otra propuesta de esa SED.
    propuestas = {x['sed']: x for x in informe.get('fijas_sobre_su_transformador') or []}
    propuestas.update({x['sed']: x for x in
                       (informe.get('sed_sobre_umbral') or {}).get('sed') or []})
    cambios, sin = [], []
    for sed in dict.fromkeys(seds):
        x = propuestas.get(sed)
        p = (x or {}).get('propuesta') or {}
        if not x or p.get('kva') is None or len(x.get('transformadores') or []) != 1:
            sin.append(sed)
            continue
        cambios.append({'sed': sed, 'transformador': x['transformadores'][0]['transformador'],
                        'propuesta': p})
    if sin:
        raise UserError(f"Sin propuesta de transformador en el último ajuste de {feeder}: "
                        f"{', '.join(sin)}. Vuelva a simular.")
    return cambios


def ajuste_transformadores(ws: Workspace, ctx: JobContext, token: str, feeder: str,
                           cambios: list[dict]) -> dict:
    """Implementa los transformadores y recalibra «Sin proyecto» en el mismo trabajo (020:RF-15, RF-25).

    Una copia del plan del ajuste con ``transformadores``; el informe sale como el de un
    ajuste aplicado, así que la calibración válida queda registrada (RF-28) y es la base
    de lo que siga (007:RF-40).
    """
    return ajuste_transformadores_varios(ws, ctx, token, {feeder: cambios})


def ajuste_transformadores_varios(ws: Workspace, ctx: JobContext, token: str,
                                  cambios_por: dict[str, list[dict]]) -> dict:
    """Los transformadores de varios alimentadores y una sola recalibración (022:RF-62).

    En Chincha (2026-10-18) las fijas sobre su transformador de CA191, PE192 y PN193 hundían
    la tensión de su barra de BT; uno a uno, cada alimentador recalibraba el sistema entero.
    """
    plan = ws.cargas_planes.get(token)
    if plan is None or plan.get('kind') != 'ajuste_cabecera':
        raise UserError('El plan del ajuste ya no existe: vuelva a prepararlo.')
    copias: dict[str, str] = {}
    for feeder, cambios in cambios_por.items():
        path, sufijo = _plan_y_sufijo(plan, feeder)
        try:
            datos = json.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise UserError('El plan del ajuste ya no existe: vuelva a prepararlo.') from exc
        datos['transformadores'] = cambios
        # 101:RF-16: la ronda pone los de su máxima; quitar otra vez la variación borraría los de la ronda anterior.
        datos['transformadores_del_archivo'] = False
        datos['ultima_calibracion'] = (ws.calibraciones.get(clave_calibracion(
            plan['project'], plan.get('anio_casos'))) or {}).get(feeder)            # 025:RF-20
        copia = ws.plans_dir / f'ajuste_cabecera_{token}{sufijo}_transformadores.json'
        write_json_atomic(copia, datos)                               # 001:RF-5 (H14)
        copias[path] = str(copia)
        ctx.log(f"{feeder}: transformadores nuevos para {', '.join(c['sed'] for c in cambios)}.")
    feeder = next(iter(cambios_por))
    flag = ws.plans_dir / f'cancelar_{token}.flag'
    flag.unlink(missing_ok=True)
    ctx.log('Después se recalibra «Sin proyecto» una sola vez.')
    # 021:RF-54: se recalibra el proyecto entero, con los transformadores en sus planes.
    paths = [copias.get(x, x) for x in (plan.get('paths') or [plan['path']])]
    varios = len(paths) > 1
    reports = [ws.out_dir / f'ajuste_cabecera_aplicacion_{token}{f"_{n + 1}" if varios else ""}.json'
               for n in range(len(paths))]
    informes, rc = _correr_guion_ajuste(ws, ctx, plan['project'], list(plan['feeders']), paths,
                                        reports, flag, simular=False)
    flag.unlink(missing_ok=True)
    n = plan['feeders'].index(feeder)
    informe = informes[n]
    if informe.get('error') and not informe.get('transformadores_implementados'):
        raise UserError(f"{feeder}: {informe['error']}")
    return {'returncode': rc, 'modo': informe.get('modo'), 'report': reports[n].name,
            'reports': [r.name for r in reports], 'project': plan['project'],
            'feeders': plan['feeders'], 'token': token, 'informe': informe, 'informes': informes,
            **_verdad_de_la_calibracion(ctx, informes)}


def identidad_de_captura(ws: Workspace, project: str | None, perfil: Mapping[str, Any]) -> dict[str, Any]:
    """050:RF-23: periodo, criterio de fijas y huella del perfil que el episodio guarda; lo que no consta, no va.

    Sin ellos el episodio no tiene identidad 043 (``ContextoExperimento``) y solo se puede completar después,
    con un complemento declarado.
    """
    from ...aplicacion.evaluacion_modelos import huella

    informes = _informes_de_la_calibracion_vigente(ws, project)
    periodo = next((str(c['periodo']) for c in (getattr(ws, 'criterio_cabecera', None) or {}).values()
                    if (c or {}).get('periodo')), None)
    if periodo is None:
        periodo = next((str(i['objetivo']['fecha'])[:7] for i in informes if (i.get('objetivo') or {}).get('fecha')), None)
    criterio = next((i.get('criterio_fijas') for i in informes if i.get('criterio_fijas')), None)
    return {k: v for k, v in (('periodo', periodo), ('criterio_fijas', criterio), ('profile_hash', huella(dict(perfil))))
            if v is not None}


def _informes_de_la_calibracion_vigente(ws: Workspace, project: str | None) -> list[dict[str, Any]]:
    """Los informes de la última calibración del proyecto que llegó a aplicarse (086:RF-120).

    Una calibración que falló entera (``error`` en todos sus informes, p. ej. «no existe el proyecto … en la carpeta
    de DIgSILENT», como pasó con dos proyectos el 2026-11-05) no cambió la red ni trae objetivo ni criterio: con ella el episodio
    salía sin periodo ni criterio de fijas aunque la anterior sí los tenía. Vale la anterior que se aplicó.
    """
    informes = (ajuste_aplicado_en_disco(ws, project) or {}).get('informes') or []
    if not informes or not all(i.get('error') for i in informes):
        return informes
    rutas: dict[str, Path] = {}
    for base, patron in ((getattr(ws, 'out_dir', None), 'ajuste_cabecera_aplicacion_*.json'),
                         (getattr(ws, 'root', None), 'runs/*/salida/ajuste_cabecera_aplicacion_*.json')):
        for ruta in (Path(base).glob(patron) if base else ()):
            rutas.setdefault(str(ruta.resolve()).casefold(), ruta)
    grupos = _ajustes_por_token(sorted(rutas.values()), str(project or '').strip(), None)
    for filas in sorted(grupos.values(), key=lambda fs: max(p.stat().st_mtime for _, p, _ in fs), reverse=True):
        propios = [i for _, _, i in sorted(filas, key=lambda f: f[0])]
        if not all(i.get('error') for i in propios):
            return propios
    return []


def ajuste_aplicado_en_disco(ws: Workspace, project: str | None,
                             token: str | None = None) -> dict[str, Any] | None:
    """El último ajuste aplicado del proyecto, rehecho con sus informes en disco (007:RF-40).

    Los trabajos viven en memoria; los informes ``ajuste_cabecera_aplicacion_<token>[_n]``
    quedan en la salida de la ejecución. Se devuelve con la forma del ``result`` del
    trabajo, y un ``id`` ``disco:<token>`` con el que la web lo pide como base. Con
    ``token`` y sin ``project`` vale el proyecto que diga el informe.
    """
    project = str(project or '').strip()
    rutas = list(ws.out_dir.glob('ajuste_cabecera_aplicacion_*.json'))
    if token and not any(_informe_del_token(p, token) for p in rutas):
        # 025:RF-37: pedido por su token, también en otra ejecución del espacio. Al volver a
        # cargar la fuente hay una ejecución nueva y la calibración de 2025 de Pisco quedó
        # en la anterior (2026-10-23): las cargas no encontraban su base.
        rutas = sorted(p for p in ws.root.glob(f'runs/*/salida/ajuste_cabecera_aplicacion_{token}*.json')
                       if _informe_del_token(p, token))
    grupos = _ajustes_por_token(rutas, project, token)
    if not grupos and not token:
        # 025:RF-37, también sin token: tras reiniciar la web, la base de Pisco no aparecía en
        # el paso de cargas: su calibración de 2025 estaba en la ejecución anterior (2026-10-24).
        grupos = _ajustes_por_token(sorted(ws.root.glob('runs/*/salida/ajuste_cabecera_aplicacion_*.json')),
                                    project, None)
    if not grupos:
        return None
    clave, filas = max(grupos.items(), key=lambda kv: max(p.stat().st_mtime for _, p, _ in kv[1]))
    filas.sort(key=lambda fila: fila[0])
    informes = [informe for _, _, informe in filas]
    return {'id': f'disco:{clave}', 'project': project or str(informes[0].get('project') or ''),
            'feeders': [str(i.get('feeder') or '') for i in informes],
            'modo': informes[0].get('modo'), 'report': filas[0][1].name,
            'reports': [p.name for _, p, _ in filas], 'returncode': 0,
            'informe': informes[0], 'informes': informes,
            'finished_at': max(p.stat().st_mtime for _, p, _ in filas)}


def _informe_del_token(path: Path, token: str) -> bool:
    """Si ``path`` es un informe de la calibración ``token``: ``…_<token>_<n>.json`` con
    varios alimentadores, ``…_<token>.json`` con uno solo (CA191, 2026-10-24)."""
    resto = path.stem.removeprefix('ajuste_cabecera_aplicacion_')
    return resto == token or resto.startswith(f'{token}_')


def _ajustes_por_token(rutas, project: str, token: str | None) -> dict[str, list[tuple[int, Path, dict]]]:
    """Los informes de calibración de ``rutas`` del proyecto, agrupados por su token."""
    grupos: dict[str, list[tuple[int, Path, dict]]] = {}
    for path in rutas:
        resto = path.stem.removeprefix('ajuste_cabecera_aplicacion_')
        clave, _, n = resto.partition('_')
        if token and clave != token:
            continue
        try:
            informe = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not isinstance(informe, dict) or (
                project and str(informe.get('project') or '').strip() != project):
            continue
        grupos.setdefault(clave, []).append((int(n) if n.isdigit() else 0, path, informe))
    return grupos


def _registrar_vinculo(ws: Workspace, acceptance: dict, proyecto: str):
    """Guarda el vínculo del informe de aceptación, con el estado de su «Caso base», y lo devuelve.

    Se guarda aunque el «Caso base» no quede verificado (015:RF-14) y se fusiona con el
    estado de los alimentadores verificados antes en el mismo proyecto.
    """
    binding_payload = acceptance.get('project_binding')
    if not binding_payload:
        return None
    from ...adaptadores.powerfactory_binding import (
        PowerFactoryProjectBinding, ProjectBindingError, fusionar_caso_base,
        record_project_binding, vinculo_guardado,
    )

    binding = PowerFactoryProjectBinding.from_dict(binding_payload)
    if binding.project != proyecto:
        raise UserError('PROJECT_BINDING_PROJECT_MISMATCH: el informe nativo no '
                        'corresponde al proyecto importado.')
    try:
        anterior = vinculo_guardado(ws, proyecto)
        fusionado = fusionar_caso_base(anterior, binding)
        record_project_binding(ws, fusionado)
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    return fusionado


def _caso_base_fusionado(acceptance: dict, fusionado) -> dict:
    """El «Caso base» del informe con el flujo registrado en el vínculo (078:RF-16, RF-18).

    El guion no conoce el vínculo: una verificación sin flujo sale sin dato, y lo que vale es lo
    registrado al importar. Los estados del vínculo van por alimentador y el informe puede ser de un
    grupo; todos los de una misma verificación son iguales.
    """
    caso = dict(acceptance.get('caso_base') or {})
    propios = ((acceptance.get('project_binding') or {}).get('native_reread') or {}).get('caso_base') or {}
    estados = (fusionado.native_reread.get('caso_base') or {}) if fusionado is not None else {}
    estado = next((estados[f] for f in propios if f in estados), None)
    comprobaciones = dict(caso.get('comprobaciones') or {})
    if estado is None or 'flujo' not in (estado.get('comprobaciones') or {}) or 'flujo' in comprobaciones:
        return caso
    flujo = estado.get('flujo') or {}
    registrado = f"Último flujo registrado: {flujo.get('motivo')} No se volvió a ejecutar."
    paso = bool(estado['comprobaciones']['flujo'])
    comprobaciones['flujo'] = {'pass': paso, 'fallos': [] if paso else [flujo.get('motivo')]}
    avisos = [a for a in caso.get('avisos') or [] if not a.startswith('Sin dato de convergencia:')]
    return {**caso, 'status': estado['status'], 'comprobaciones': comprobaciones, 'flujo': flujo,
            'avisos': [registrado, *avisos]}


def pf_verificar_base(ws: Workspace, ctx: JobContext, project: str, feeders: list[str]) -> dict:
    """Verifica el «Caso base» de un proyecto ya importado (spec 015, RF-1 a RF-14).

    Es la aceptación nativa sobre el proyecto existente, sin volver a importar: GPS y
    trazado frente a la geografía del archivo original, conectividad, diagrama,
    capacidades, y grupo de conexión y tensión de baja de los transformadores (que se
    corrigen). Sin flujo: la convergencia se prueba al importar el DGS, con el oráculo
    antes (RF-8, RF-39, RF-41). Se puede repetir tras corregir en DIgSILENT (RF-14). Uno a
    uno: un alimentador sin verificar no impide verificar los demás.
    """
    project = project.strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    from ...adaptadores.powerfactory_binding import ProjectBindingError, alimentadores_vinculados
    from ...adaptadores.powerfactory_binding import require_project_binding

    bound = alimentadores_vinculados(ws, project)
    pedidos = alimentadores_pedidos(ws, feeders) or list(bound)                     # 018:RF-14
    if not pedidos:
        raise UserError('Elija los alimentadores cuyo «Caso base» quiere verificar.')
    # Spec 018, RF-5: la exigencia va en el servidor, no solo en la interfaz. Sin vínculo se
    # verificaría un proyecto de procedencia desconocida, y la verificación graba un vínculo
    # nuevo con la fuente activa: justo el hueco que la aceptación existe para cerrar.
    # De dónde salen los DGS: la ejecución activa del espacio o, si el proyecto se convirtió con otra fuente, la de su
    # vínculo, solo leída (018:RF-20). El informe de la verificación se escribe siempre en el espacio que verifica.
    fuente: Workspace | EjecucionDelVinculo = ws
    try:
        binding = require_project_binding(ws, project, pedidos)
    except ProjectBindingError as exc:
        if exc.code != 'PROJECT_BINDING_SOURCE_MISMATCH':
            raise UserError(str(exc)) from exc
        binding, fuente, aviso = ejecucion_del_vinculo_de_otra_fuente(ws, project, pedidos)   # 018:RF-20, RF-21
    else:
        aviso = usar_ejecucion_del_vinculo(ws, project, binding, pedidos)              # 018:RF-15
    if aviso:
        ctx.log(aviso)
    jobs, missing = dgs_jobs(fuente, pedidos)
    if not jobs:
        raise UserError('Para verificar hace falta el DGS convertido de cada alimentador. Faltan: '
                        + ', '.join(f'{f}.dgs' for f in missing[:12]))
    comprobar_dgs_vinculados(fuente, binding.dgs_sha256, pedidos)
    # 018:RF-12: compara el DGS y su sidecar con el manifiesto en disco; la red en memoria
    # no hace falta, y exigirla obligaba a volver a cargarla tras reiniciar la web.
    source_evidence = check_powerfactory_source_run(fuente, [f for f, _d, _g in jobs],
                                                    exigir_red_cargada=False)
    pf_dir, interpreter = _require_pf()
    script = _script('powerfactory_acceptance.py')
    resultados: list[dict] = [{'feeder': f, 'status': 'NO_VERIFICADO',
                               'motivo': 'no hay DGS convertido'} for f in missing]
    for index, (feeder, dgs, geo) in enumerate(jobs, start=1):
        ctx.check_cancel()
        ctx.progress(index - 1, len(jobs), feeder)
        if geo is None:
            resultados.append({'feeder': feeder, 'status': 'NO_VERIFICADO',
                               'motivo': 'convertido sin georreferenciación: no hay con qué '
                                         'comparar el GPS'})
            continue
        report = ws.out_dir / f'{feeder}_caso_base.json'
        report.unlink(missing_ok=True)
        cmd = [str(interpreter), str(script), '--existing-project', project,
               '--pf-carpeta', carpeta_de(ws, project), '--source-dgs', str(dgs), '--manifest', str(geo),
               '--feeder-metadata', str(dgs.with_name(f'{dgs.stem}_feeder_metadata.json')),
               # 015:RF-39: sin flujo; la convergencia se probó al importar el DGS.
               '--require-diagram',
               '--source-run-id', source_evidence['source_run_id'],
               '--source-mode', source_evidence['source_mode'],
               '--source-fingerprint', source_evidence['source_fingerprint'],
               '--output-json', str(report),
               '--output-txt', str(report.with_suffix('.txt'))]
        target = next((t for t in source_evidence['targets'] if t['target'] == feeder), {})
        if target.get('reconstruction'):
            cmd += ['--reconstruction-report', str(fuente.out_dir / target['reconstruction']['report']),
                    '--reconstruction-report-sha256', target['reconstruction']['report_sha256']]
        ctx.log(f'[{index}/{len(jobs)}] Verificar el «Caso base» de {feeder} en {project}…')
        rc = ctx.run_process(cmd, env=pf_subprocess_env(pf_dir), cwd=str(project_root()))
        if rc == 3:
            raise sin_conexion_digsilent()
        try:
            acceptance = json.loads(report.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            resultados.append({'feeder': feeder, 'status': 'NO_VERIFICADO',
                               'motivo': f'el guion terminó con el código {rc} sin informe'})
            continue
        if acceptance.get('error') and rc != 0:
            # 018:RF-16: lo que dijo DIgSILENT, y si el proyecto ya no está (PE10 de prueba, 2026-11-10).
            ctx.log(f"  {feeder}: NO_VERIFICADO: {acceptance['error']}")
            resultados.append({'feeder': feeder, 'status': 'NO_VERIFICADO', 'motivo': acceptance['error'],
                               'proyecto_ausente': bool(acceptance.get('proyecto_ausente'))})
            continue
        caso = _caso_base_fusionado(acceptance, _registrar_vinculo(ws, acceptance, project))
        ctx.log(f"  {feeder}: {caso.get('status') or 'NO_VERIFICADO'}")
        for aviso in caso.get('avisos') or []:
            ctx.log(f'    {aviso}')
        resultados.append({'feeder': feeder, 'status': caso.get('status') or 'NO_VERIFICADO',
                           'comprobaciones': caso.get('comprobaciones') or {},
                           'avisos': caso.get('avisos') or [], 'flujo': caso.get('flujo'),
                           'transformadores_corregidos': caso.get('transformadores_corregidos') or [],
                           'report': report.name})
    ctx.progress(len(jobs), len(jobs), 'listo')
    verificados = [r['feeder'] for r in resultados if r['status'] == 'VERIFICADO']
    if verificados:
        # 024:RF-1 / RF-29: el «Caso base» verificado es la red tal como está. Solo con el flujo
        # convergido: el episodio dice ``converged`` y entrena al gemelo (078:RF-18).
        from ...dominio.native_action import build_native_action_context

        contexto = build_native_action_context(binding, project, verificados, 'verificar_base')
        _gemelo(ws, ctx, {'project': project, 'folder': carpeta_de(ws, project), 'feeders': verificados,
                          'native_action_context': contexto},
                {'status': 'OK', 'converged': True}, caso='caso_base',
                rutas={f'caso_base_{f}': ws.out_dir / f'{f}_caso_base.json' for f in verificados})
    return {'project': project, 'feeders': resultados}


def pf_verificar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str]) -> dict:
    """Convergencia del proyecto con lo que tenga activo (spec 008, RF-18, RF-19).

    No escribe en el proyecto: el guion solo ejecuta el flujo de carga y lee la cabecera
    de cada alimentador.
    """
    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    feeders = list(dict.fromkeys(f.strip() for f in feeders if f.strip()))
    action_context = native_action_context(ws, project, feeders, 'verificar')
    pf_dir, interpreter = _require_pf()
    token = uuid.uuid4().hex[:12]
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    path = ws.plans_dir / f'verificar_{token}.json'
    publicar_duradero(path, json.dumps({'project': project.strip(), 'folder': carpeta_de(ws, project),  # 001:RF-5
                                'feeders': feeders,
                                'native_action_context': action_context},
                               ensure_ascii=False))
    report = ws.out_dir / f'verificar_{token}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    ctx.log(f'Proyecto de DIgSILENT: {project.strip()}  ·  verificar la convergencia')
    rc = ctx.run_process([str(interpreter), str(_script('verificar_pf.py')), '--plan', str(path),
                          '--output-json', str(report)],
                         env=pf_subprocess_env(pf_dir), cwd=str(project_root()))
    if rc == 3:
        raise sin_conexion_digsilent()
    try:
        informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    except (OSError, ValueError):
        informe = {}
    if not informe:
        raise UserError(f'El guion terminó con el código {rc} sin dejar informe: vea el Registro.')
    if informe.get('error'):
        raise UserError(informe['error'])
    return {'returncode': rc, 'report': report.name, 'project': project.strip(),
            'informe': informe}


# ---------------------------------------------------------------------------
# Catálogo de parámetros eléctricos
# ---------------------------------------------------------------------------


def build_catalog(ws: Workspace, ctx: JobContext, feeders: list[str] | None) -> dict:
    from ...aplicacion.catalog import CatalogError, auditar, escribir_catalogo
    from ...dominio.model import build_feeder_model

    wanted = set(feeders or [])
    ids = ws.dataset.feeder_ids()
    models, failed = [], 0
    for index, net in enumerate(ids, start=1):
        ctx.check_cancel()
        ctx.progress(index, len(ids), feeder_short_name(net))
        try:
            m = build_feeder_model(ws.dataset, net, strict=False, include_geography=False)
        except Exception:  # noqa: BLE001 - un alimentador malo no tumba la auditoría
            failed += 1
            continue
        if not wanted or m.name in wanted:
            models.append(m)
    if failed:
        ctx.log(f'{_cuenta(failed, "alimentador no se pudo construir y queda", "alimentadores no se pudieron construir y quedan")} fuera del catálogo.')
    if not models:
        raise UserError('No se pudo construir ningún alimentador.')
    try:
        aud = auditar(models)
        dest = escribir_catalogo(aud, ws.out_dir / 'catalogo_parametros.xlsx',
                                 nominal_kv=models[0].nominal_kv)
    except CatalogError as exc:
        raise UserError(str(exc)) from exc
    ctx.log('--- Auditoría de parámetros eléctricos ---')
    ctx.log(aud.resumen())
    for h in aud.hallazgos:
        ctx.log('  ' + h.linea())
    return {
        'summary': aud.resumen(),
        'serious': len(aud.graves),
        'warnings': len(aud.avisos),
        'file': Path(dest).name,
        'findings': [
            {'severity': h.severidad, 'element': h.elemento, 'code': h.codigo,
             'attribute': h.atributo, 'model': h.valor_modelo, 'reference': h.valor_referencia,
             'unit': h.unidad, 'deviation_pct': h.desviacion_pct, 'km': h.km,
             'sections': h.tramos, 'message': h.mensaje}
            for h in aud.hallazgos[:500]
        ],
    }


#: 081:RF-70: lo que hace el catálogo subido. Decía «Reconvierta para llevarlo al DGS», pero el DGS escribe
#: los parámetros de la entrada (032:RF-2: ``Reglas.aplicar_fichas`` queda en False) y las fichas entran al
#: calibrar «Sin proyecto» (032:RF-14): el operador reconvertía y el DGS seguía igual.
AVISO_CATALOGO_APLICADO = ('Sus fichas se aplicarán al calibrar «Sin proyecto»; el DGS del «Caso base» '
                           'conserva los parámetros de la entrada.')


def apply_catalog(ws: Workspace, upload: Path, preview_feeder: str | None) -> dict:
    from ...aplicacion.catalog import CatalogError, aplicar_correcciones, leer_catalogo
    from ...adaptadores.fuentes_estables import abrir_fuente_estable

    try:
        with abrir_fuente_estable(upload) as held:
            corrections = leer_catalogo(held.path)
            digest = held.sha256
    except CatalogError as exc:
        raise UserError(str(exc)) from exc
    if not corrections:
        raise UserError(
            'El catálogo no trae ninguna fila marcada «ficha» o «derivado» con un valor '
            'que aplicar. Escriba el valor de la ficha en «R1_ficha_ohm_km» o '
            '«ampacidad_ficha_A» y ponga «ficha» en la columna «estado».'
        )
    dest = ws.root / 'catalogo_corregido.xlsx'
    upload.replace(dest)
    with abrir_fuente_estable(dest) as held:
        if held.sha256 != digest:
            raise UserError('CATALOG_CONTENT_CHANGED: cambió el catálogo mientras se aplicaba.')
        with ws.lock:
            ws.catalog_file = str(dest)
            ws.catalog_sha256 = digest
            ws.no_disponibles.pop('catalog_file', None)
            ws._corrections_cache = None
            ws.save()
    changes: list[dict] = []
    if preview_feeder and ws.dataset is not None:
        # Vista previa sobre un modelo desechable: el efecto real ocurre al calibrar «Sin proyecto».
        model = build_model(ws, preview_feeder, geography=False)
        for c in aplicar_correcciones(model, corrections):
            changes.append({'line': c.linea(), 'variation_pct': c.variacion_pct,
                            'code': c.codigo, 'attribute': c.atributo_pf})
    return {'codes': sorted(corrections), 'count': len(corrections),
            'preview_feeder': preview_feeder, 'changes': changes, 'aviso': AVISO_CATALOGO_APLICADO}


def clear_catalog(ws: Workspace) -> None:
    with ws.lock:
        if ws.catalog_file:
            try:
                Path(ws.catalog_file).unlink()
            except OSError:
                pass
        ws.catalog_file = None
        ws.catalog_sha256 = None
        ws.no_disponibles.pop('catalog_file', None)
        ws._corrections_cache = None
        ws.save()


# ---------------------------------------------------------------------------
# Sistema completo
# ---------------------------------------------------------------------------

#: Título y si usa DIgSILENT (002:RF-42); el carril, el del tipo ``system``.
SYSTEM_ACTIONS = {
    'grid': ('Red unida en una sola grid', True),
    'base': ('Escenario base año 0', True),
    'missing-data': ('Datos que faltan para el año 0', False),
}


def script_inputs(ws: Workspace) -> list[str]:
    if ws.options.get('input_mode') == 'mdb':
        if not ws.input_path('mdb'):
            raise UserError('Elija la base .mdb de CYMDIST en el paso 1.')
        args = ['--mdb', ws.input_path('mdb')]
        if ws.input_path('equipment_mdb'):
            args += ['--equipment-mdb', ws.input_path('equipment_mdb')]
        return args
    paths = {'--red': ws.input_path('red'), '--cargas': ws.input_path('loads'),
             '--equipos': ws.input_path('equipment')}
    missing = [k for k, v in paths.items() if not v]
    if missing:
        raise UserError('Elija los tres TXT en el paso 1. Sin indicar: ' + ', '.join(missing))
    args: list[str] = []
    for key, value in paths.items():
        args += [key, value]
    return args


#: Acciones del sistema que importan o estudian en DIgSILENT (064:RF-3).
ACCIONES_PF = frozenset({'grid', 'base'})


def system_command(ws: Workspace, action: str, interprete: Path | str | None = None) -> list[str]:
    """La orden de una acción del sistema; ``interprete`` es el de DIgSILENT para las de
    :data:`ACCIONES_PF` (064:RF-3)."""
    crs = crs_origen_exigido(ws)
    args = script_inputs(ws)
    py = str(interprete or sys.executable)
    if action == 'grid':
        out = ws.out_dir / 'sistema' / 'SISTEMA.dgs'
        return [py, str(_script('build_system_grid.py')), *args,
                '--nombre', 'SISTEMA', '--out', str(out), '--source-crs', crs,
                '--importar', '--run-load-flow', '--pf-carpeta', carpeta_de(ws)]
    if action == 'base':
        return [py, str(_script('base_scenario.py')), *args,
                '--nombre', 'PIDE_ANIO_0', '--out-dir', str(ws.out_dir / 'anio0'),
                '--source-crs', crs]
    if action == 'missing-data':
        return [sys.executable, str(_script('base_scenario.py')), *args,
                '--solo-datos', '--out-dir', str(ws.out_dir / 'anio0')]
    raise UserError(f'Acción desconocida: {action}')


def run_system(ws: Workspace, ctx: JobContext, action: str) -> dict:
    title = SYSTEM_ACTIONS[action][0]
    ctx.log(f'--- {title} ---')
    if action in ACCIONES_PF:
        # 064:RF-3: con el intérprete y el entorno de DIgSILENT, ``run_process`` lo trata como
        # guion de DIgSILENT: cierra huérfanos y pone el límite de arranque. Antes iba con el
        # intérprete de la web y sin ``PF_PYTHON``, como un proceso cualquiera.
        pf_dir, interprete = _require_pf()
        rc = ctx.run_process(system_command(ws, action, interprete),
                             env=pf_subprocess_env(pf_dir), cwd=str(project_root()))
    else:
        rc = ctx.run_process(system_command(ws, action), cwd=str(project_root()))
    if rc != 0:
        # 091:RF-3: pedía abrir PowerFactory, y la web lo abre sola si nadie lo tiene abierto a mano.
        ctx.log(f'El proceso devolvió el código {rc}. Causa frecuente: DIgSILENT abierto a mano, u '
                'otro proceso con su motor (solo admite uno).')
    return {'returncode': rc, 'action': action}


# ---------------------------------------------------------------------------
# Obras, estudios y transferencia sobre la red calibrada (spec 011)
# ---------------------------------------------------------------------------

#: Límite de cada estudio en cada caso si el operador no da otro (RF-39). Cada estudio va
#: en su proceso: un contingencias colgado cuesta ese estudio y no el resto (RF-40).
LIMITE_ESTUDIO_S = 1800.0
LIMITE_GEMELO_S = 300.0


#: Rol de un caso en los estudios (spec 037) → caso del episodio del gemelo (045:RF-1).
CASO_DEL_ROL = {'sin': 'sin_proyecto', 'cargas': 'cargas_nuevas', 'con': 'con_proyecto'}


def _gemelo(ws: Workspace, ctx: JobContext, plan: dict, informe: dict, *, caso: str,
            rutas: dict[str, Path | None], manual: bool = False) -> dict | None:
    """Episodio del gemelo digital tras una acción nativa ya terminada (024:RF-1).

    Relee el proyecto en otro proceso con ``tools/digital_twin_snapshot_pf.py`` y guarda el
    episodio en el búfer local. Lo que falle aquí queda como aviso en el Registro: la
    acción ya hecha no se repite ni se deshace.
    """
    from ...dominio.digital_twin.episode import Caso
    from ...adaptadores.digital_twin.integration import captura_activa, capturar_accion
    from ...dominio.perfil_empresa import datos_perfil, estructura_empresa

    try:
        perfil = datos_perfil()
    except Exception:  # noqa: BLE001 - sin perfil, el episodio de «Con proyecto» va a cuarentena
        perfil = {}
    ajustes = perfil.get('gemelo') or {}
    if not captura_activa() or ajustes.get('captura') is False:
        return None
    job = getattr(ctx, 'job', None)
    if job is not None and job.cancel.is_set():
        # 024:RF-9: cancelado el trabajo, la lectura se lanzaba igual y se cortaba al empezar;
        # el Registro decía «la lectura nativa falló: » sin causa (CA191 + CHN192, 2026-11-09).
        ctx.log('Gemelo digital: no se relee el proyecto porque el trabajo se canceló.')
        return None
    # La captura nunca retiene al operador: con PA297 (2026-10-22) la lectura esperó 26 min a
    # DIgSILENT con el límite de un estudio. Pasado el suyo, el episodio va a cuarentena.
    limite = float(ajustes.get('lectura_s') or LIMITE_GEMELO_S)
    contexto = plan.get('native_action_context') or {}
    firmados = list(contexto.get('feeders') or [])
    propios = [f for f in plan.get('feeders') or [] if f]
    plan_captura = {'project': plan.get('project'), 'folder': plan.get('folder'),
                    # El orden del plan expresa la orientación (RF-2); el contexto los ordena.
                    'feeders': propios if sorted(propios) == firmados else firmados,
                    'native_action_context': contexto or None,
                    'huellas_gps_esperadas': plan.get('huellas_gps_esperadas') or {},
                    **identidad_de_captura(ws, plan.get('project'), perfil),
                    **{k: plan[k] for k in ('anio_casos', 'periodo', 'criterio_fijas') if plan.get(k) is not None}}

    def leer(plan_lectura: dict) -> dict:
        _rc, lectura, _report = _guion_pf(ws, ctx, 'digital_twin_snapshot_pf.py', plan_lectura,
                                          nombre='gemelo_lectura', cancelable=False,
                                          limite_s=limite)
        return lectura

    try:
        estructura = estructura_empresa()
    except Exception:  # noqa: BLE001 - sin estructura no hay norma por sistema
        estructura = None
    return capturar_accion(plan_captura, informe, caso=Caso(caso), rutas=rutas, base=ws.out_dir,
                           leer=leer, perfil=perfil, estructura=estructura, log=ctx.log,
                           manual=manual)


def _estudio_del_plan(ws: Workspace, plan_pide: dict[str, Any], avisos: list[str]):
    """El estudio del año de presentación del perfil, con el aviso si el caso base es de otro año (072:RF-3)."""
    from ...dominio.estudio_planeamiento import EstudioError, aviso_del_anio_medido, estudio_de

    metodologia = json.loads((project_root() / 'config' / 'pide_universal_2017.json').read_text(encoding='utf-8'))
    try:
        estudio = estudio_de(plan_pide['anio_presentacion'], metodologia.get('horizonte') or {})
    except EstudioError as exc:
        raise UserError(f'Estudio de planeamiento: {exc}') from exc
    periodo = str(next(iter((ws.criterio_cabecera or {}).values()), {}).get('periodo') or '')
    aviso = aviso_del_anio_medido(estudio, int(periodo[:4]) if periodo[:4].isdigit() else None)
    if aviso:
        avisos.append(aviso)
    return estudio


def pide_custodiar_fuentes(ws: Workspace, perfil: bytes, evaluacion: bytes, corto_plazo: bytes) -> dict:
    """072:RF-24, 072:RF-28: custodia tres originales; nunca abre referencias subidas."""
    import hashlib
    import logging
    from ...dominio.runtime_paths import staging_publicacion

    try:
        originales = {'original_perfil': perfil, 'evaluacion': evaluacion, 'corto_plazo': corto_plazo}
        datos = {}
        for nombre, contenido in originales.items():
            if not contenido or len(contenido) > 20 * 1024 * 1024:
                raise ValueError(f'{nombre}: JSON vacío o mayor de 20 MiB')
            datos[nombre] = json.loads(contenido)
            if not isinstance(datos[nombre], dict):
                raise ValueError(f'{nombre}: se espera un objeto JSON')
        proyeccion = datos['original_perfil']
        if (proyeccion.get('evaluacion') or {}).get('sha256') != hashlib.sha256(evaluacion).hexdigest():
            raise ValueError('la evaluación subida no coincide con la huella del perfil')
        corto = datos['corto_plazo']
        if corto.get('estado') != 'aceptado' or any(k not in corto for k in
                ('caso', 'escenario', 'anio', 'anio_base', 'variaciones')):
            raise ValueError('falta la evidencia aceptada e identificada del corto plazo')
    except (ValueError, TypeError, AttributeError) as exc:
        raise UserError(f'Fuentes PIDE: {exc}') from exc
    carpeta = ws.plans_dir / 'pide_fuentes' / uuid.uuid4().hex
    publicado = False
    try:
        carpeta.parent.mkdir(parents=True, exist_ok=True)
        with staging_publicacion(carpeta) as stage:
            creado = False
            try:
                stage.mkdir()
                creado = True
                referencias = {}
                for nombre, contenido in originales.items():
                    (stage / f'{nombre}.json').write_bytes(contenido)
                    referencias[nombre] = {'ruta': str(carpeta / f'{nombre}.json'),
                                           'sha256': hashlib.sha256(contenido).hexdigest()}
                # Las referencias ya apuntan al destino final; el conjunto solo
                # se hace visible tras originales, derivado y procedencia.
                proyeccion['evaluacion'] = referencias['evaluacion']
                contenido = (json.dumps(proyeccion, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
                (stage / 'perfil.json').write_bytes(contenido)
                referencia = {'ruta': str(carpeta / 'perfil.json'), 'sha256': hashlib.sha256(contenido).hexdigest()}
                fuentes = {f'{k}_sha256': v['sha256'] for k, v in referencias.items()}
                fuentes.update(perfil_sha256=referencia['sha256'],
                    transformacion='Reserialización JSON UTF-8; solo cambia la referencia de evaluación a la copia custodiada del mismo SHA-256.')
                (stage / 'procedencia.json').write_text(json.dumps(fuentes, ensure_ascii=False, indent=2), encoding='utf-8')
                stage.rename(carpeta)
                publicado = True
            except OSError:
                # Si el disco falla también al cerrar owner.json, el contexto
                # no alcanza su limpieza. Retirar solo estos cinco ficheros
                # propios antes de salir evita abandonar copias del operador.
                if (creado and stage.is_dir() and not stage.is_symlink() and not stage.is_junction()
                        and stage.resolve().parent == stage.parent.resolve()):
                    for nombre in (*originales, 'perfil', 'procedencia'):
                        (stage / f'{nombre}.json').unlink(missing_ok=True)
                    stage.rmdir()
                raise
    except OSError as exc:
        if not publicado:
            raise UserError(f'Fuentes PIDE: no se pudo publicar la custodia completa: {exc}') from exc
        # Un fallo del recibo temporal posterior a rename no revoca la custodia
        # íntegra ya publicada ni debe dejar su token sin entregar al operador.
        logging.getLogger(__name__).warning('Custodia PIDE publicada; recibo temporal sin cerrar: %s', exc)
    return {'corto_plazo': {k: corto[k] for k in ('caso', 'escenario', 'anio', 'anio_base', 'variaciones')}
            | {'evidencia': referencias['corto_plazo']}, 'proyeccion_anual': referencia, 'fuentes': fuentes}


def pide_preparar_anual(ws: Workspace, project: str, feeders: list[str], anual: dict) -> dict:
    """072:RF-23, 072:RF-24, 072:RF-28: preflight CPU antes de la cola y del motor."""
    import hashlib
    import re

    from ...adaptadores.digital_twin.integration import limites_combinados, normas_de
    from ...dominio.perfil_empresa import datos_perfil, estructura_empresa
    from ...aplicacion.pide import PideError, leer_json_con_huella, leer_proyeccion_anual

    try:
        if not project.strip() or not feeders or len(set(feeders)) != len(feeders):
            raise PideError('elija proyecto y alimentadores únicos')
        raiz = (ws.plans_dir / 'pide_fuentes').resolve()
        if not raiz.is_relative_to(ws.root.resolve()):
            raise PideError('la custodia no pertenece al espacio')
        def leer(ref, nombre, archivo):
            ruta = Path(ref['ruta']).resolve()
            if not ruta.is_relative_to(raiz) or ruta.name != archivo or ruta.parent.parent != raiz:
                raise PideError(f'{nombre}: suba el archivo a la custodia de este espacio')
            return leer_json_con_huella(ref, nombre), ruta
        corto = anual['corto_plazo']
        evidencia, ruta_corto = leer(corto['evidencia'], 'corto plazo', 'corto_plazo.json')
        perfil, ruta_perfil = leer(anual['proyeccion_anual'], 'perfil anual', 'perfil.json')
        _evaluacion, ruta_evaluacion = leer(perfil['evaluacion'], 'evaluación anual', 'evaluacion.json')
        if not (ruta_corto.parent == ruta_perfil.parent == ruta_evaluacion.parent):
            raise PideError('las tres fuentes deben pertenecer a una misma carga custodiada')
        fuentes = json.loads((ruta_perfil.parent / 'procedencia.json').read_bytes())
        for nombre in ('original_perfil', 'evaluacion', 'corto_plazo', 'perfil'):
            if hashlib.sha256((ruta_perfil.parent / f'{nombre}.json').read_bytes()).hexdigest() != fuentes[f'{nombre}_sha256']:
                raise PideError(f'{nombre}: cambió la fuente custodiada')
        if evidencia.get('estado') != 'aceptado' or any(evidencia.get(k) != corto.get(k) for k in
                ('caso', 'escenario', 'anio', 'anio_base', 'variaciones')):
            raise PideError('el corto plazo no coincide con su evidencia aceptada')
        def identidad(valor, sufijo):
            return isinstance(valor, str) and ('\\' in valor or '/' in valor) and valor.endswith(sufijo)
        if not identidad(corto['caso'], '.IntCase') or not identidad(corto['escenario'], '.IntScenario'):
            raise PideError('el corto plazo requiere identidad completa de caso y escenario')
        if len(set(corto['variaciones'])) != len(corto['variaciones']) or any(
                not identidad(v, '.IntScheme') for v in corto['variaciones']):
            raise PideError('las obras de corto plazo requieren identidades físicas completas y únicas')
        if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', anual['estudio_id']):
            raise PideError('falta un identificador de estudio nuevo válido')
        fin = anual['anio_fin']
        if type(fin) is not int or fin - corto['anio'] > len(perfil.get('filas') or []):
            raise PideError('faltan filas para el horizonte anual solicitado')
        plan = {'project': project.strip(), 'feeders': list(feeders), 'modo': 'anual', **anual}
        datos = leer_proyeccion_anual(plan)
        if any(not identidad(k, '.ElmLod') for filas in datos['por_anio'].values() for k in filas):
            raise PideError('las cargas requieren identidad física completa')
        obras = plan.get('obras_por_anio') or []
        ids = [o['variacion'] for o in obras]
        if len(set(ids)) != len(ids) or any(not identidad(v, '.IntScheme') for v in ids):
            raise PideError('las obras anuales requieren identidades físicas completas y únicas')
        if any(o['anio'] not in datos['por_anio'] or o['variacion'] in corto['variaciones'] for o in obras):
            raise PideError('obra anual fuera del horizonte o ya incluida en el corto plazo')
        contexto = native_action_context(ws, project.strip(), feeders, 'pide')
        limites = limites_combinados(datos_perfil(), normas_de(estructura_empresa(), feeders))
        if limites is None:
            raise PideError('faltan límites de la norma de estos alimentadores en el perfil de empresa')
        plan.update(folder=carpeta_de(ws, project), native_action_context=contexto, fuentes=fuentes,
            limites={k: getattr(limites, k) for k in ('tension_min_pu', 'tension_max_pu',
                    'cargabilidad_max_pct', 'transformador_max_pct')})
        return plan
    except (PideError, OSError, ValueError, KeyError, TypeError) as exc:
        raise UserError(f'PIDE anual bloqueado: {exc}') from exc


def pide_anual_ejecutar(ws: Workspace, ctx: JobContext, plan: dict) -> dict:
    """072:RF-18, 072:RF-27: mismo controlador CLI, cancelación cooperativa y reporte íntegro."""
    ctx.check_cancel()
    anual = {k: plan[k] for k in ('estudio_id', 'anio_fin', 'corto_plazo', 'proyeccion_anual', 'obras_por_anio')}
    plan = pide_preparar_anual(ws, plan['project'], plan['feeders'], anual)
    ctx.check_cancel()
    ctx.log('PIDE anual: fuentes verificadas; cancelar termina la etapa y restituye el estado original.')
    rc, informe, report = _guion_pf(ws, ctx, 'pide_pf.py', plan, nombre='pide_anual', cancelable=True)
    informe.setdefault('estado', 'bloqueado')
    informe.setdefault('anios', [])
    informe.setdefault('restitucion', {'ok': False, 'diferencias': ['sin informe de relectura']})
    if informe['estado'] == 'completo' and not informe['restitucion'].get('ok'):
        informe['estado'] = 'bloqueado_restitucion'
        informe['error'] = 'El controlador no confirmó la restitución por relectura.'
    informe.update(project=plan['project'], feeders=plan['feeders'], modo='anual',
                   report=report.name, fuentes=plan['fuentes'], aceptacion_nativa=False)
    if rc or informe.get('estado') != 'completo':
        informe['estado_trabajo'] = 'parcial'
    # El resultado no desaparece al bloquearse o cancelar: conserva años,
    # motivo y restitución; JobManager mantiene el estado de cancelación.
    return informe


def _registro_normativo_del_pide(avisos: list[str]):
    """072:RF-47: el registro normativo del repositorio (``config/normativa``), el mismo que consulta el PIT. Si no se
    puede leer, None: el ranking sale como heurístico, no conforme, con su motivo, y se avisa."""
    from ...dominio.registro_normativo import RegistroError, cargar_registro

    try:
        return cargar_registro(project_root() / 'config' / 'normativa')
    except RegistroError as exc:
        avisos.append(f'Registro normativo sin leer ({exc}): el ranking del PIDE queda como heurístico, no conforme.')
        return None


def pide_ejecutar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                  capex: str | None = None, implementar: bool = True, anio_presentacion: int | None = None,
                  formato_01: str | None = None, plazo: str | None = None,
                  tipo_cambio: float | None = None) -> dict:
    """Metodología del PIDE sobre el proyecto, de punta a punta (spec 024, T13 y T14).

    Diagnostica cada año del horizonte en DIgSILENT (``tools/pide_pf.py``), arma las obras
    con el libro CAPEX y las prioriza por el art. 15; las que se construyen solas (bancos,
    ternas) del periodo del PIDE se simulan y, si funcionan, se aplican en «Con proyecto»
    sin esperar aprobación (RF-45 a RF-47, el usuario el 2026-10-21: «la implementa sola»).
    Deja los formatos 01 a 15 en Excel (RF-63).
    """
    from ...adaptadores.digital_twin.integration import limites_combinados, normas_de
    from ...dominio.perfil_empresa import bancos_kvar_por_tension, datos_perfil, estructura_empresa
    from ...aplicacion.pide import escribir_formatos
    from ...aplicacion.pide_economia import (
        EconomiaPideError,
        con_y_sin_de_las_aplicadas,
        costos_en_moneda_de_trabajo,
        costos_por_alternativa,
        plan_en_moneda_de_trabajo,
        propuesta_pide,
    )
    from ...adaptadores.entrada.capex import leer_capex_con_procedencia

    project = project.strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    contexto = native_action_context(ws, project, feeders, 'pide')
    perfil = datos_perfil()
    plan_pide = dict(perfil.get('planificacion') or {})
    if not plan_pide:
        raise UserError('El perfil de empresa no tiene «planificacion» (tasas, vida útil, horizonte).')
    feeders = list(contexto['feeders'])
    limites = limites_combinados(perfil, normas_de(estructura_empresa(), feeders))
    if limites is None:
        raise UserError('Faltan en el perfil los límites de la norma de estos alimentadores.')
    avisos: list[str] = []
    # 072:RF-1 a RF-3: con el año de presentación del estudio, los años salen de él; se presenta cada
    # 4 años, así que un perfil no puede dejar años de calendario fijos.
    if anio_presentacion:                                                       # 072:RF-1: lo pide la web
        plan_pide['anio_presentacion'] = anio_presentacion
    if formato_01 and formato_01.strip():
        plan_pide['formato_01'] = formato_01.strip().strip('"')
    estudio = None
    if plan_pide.get('anio_presentacion') is None:
        avisos.append('Sin año de presentación no hay estudio: no se generan los módulos del plan y del PIDE.')
    else:
        estudio = _estudio_del_plan(ws, plan_pide, avisos)
        plan_pide.update(anios_horizonte=list(estudio.largo_plazo), anios_pide=list(estudio.detalle_pide))
    tasa = plan_pide.get('crecimiento_demanda_anual')
    crecimiento = None
    # 031:RF-1: primero se pronostica; solo la proyección aceptada cambia los años: sin ella, lo de siempre, y se dice.
    proyectadas = _pronostico_primero(ws, ctx, project, feeders, estudio, perfil, avisos)
    if proyectadas:
        import statistics

        crecimiento = {a: {'tasa': r, 'origen': 'proyección aceptada'} for a, r in proyectadas.items()}
        tasa = statistics.median(proyectadas.values())
    elif tasa is None:
        # 029:RF-1 a RF-3: sin tasa del perfil, la de cada alimentador desde la cabecera.
        crecimiento = _crecimiento_de_la_cabecera(ws, ctx, project, feeders, avisos)
        medidas = [c['tasa'] for c in (crecimiento or {}).values() if c.get('tasa') is not None]
        if medidas:
            import statistics

            tasa = statistics.median(medidas)
    anios = [0] + list(plan_pide.get('anios_horizonte') or []) if tasa is not None else [0]
    if tasa is None:
        avisos.append('sin tasa de crecimiento de la demanda en el perfil ni en la cabecera: solo el '
                      'diagnóstico del año 00')
    plan = {'project': project, 'folder': carpeta_de(ws, project), 'feeders': feeders, 'case': 'sin_proyecto',
            'tasa': tasa if tasa is not None else 0.0, 'anios': anios,
            'casos_por_anio': True,                                            # 030:RF-1, RF-2
            'cargas_nuevas': _ingreso_de_las_cargas(ws, project),              # 030:RF-9 a RF-12
            **({'tasa_por_alimentador': {a: c['tasa'] for a, c in crecimiento.items() if c.get('tasa') is not None}}
               if crecimiento else {}),
            'limites': {'tension_min_pu': limites.tension_min_pu, 'tension_max_pu': limites.tension_max_pu,
                        'cargabilidad_max_pct': limites.cargabilidad_max_pct,
                        'transformador_max_pct': limites.transformador_max_pct},
            'native_action_context': contexto}
    costos: dict = {}
    procedencia_capex = None
    escalera = perfil.get('escalera') or {}
    # 025:RF-67, RF-77 (H4, 2026-11-14): las tarifas y el precio de compra, en la moneda de trabajo del CAPEX, con el
    # tipo de cambio que escribe el operador; sin él, la evaluación privada no se hace y se dice.
    plan_pide, avisos_moneda = plan_en_moneda_de_trabajo(plan_pide, moneda_trabajo=escalera.get('moneda'),
                                                         tipo_cambio=tipo_cambio)
    avisos += avisos_moneda
    if capex:
        # 025:RF-77 (H1, 2026-11-14): la escala y la moneda del libro son las del perfil, las de la escalera.
        # Antes iban escala 1 y moneda None: con un libro en kUSD el PIDE salía 1000 veces bajo.
        escala_capex = escalera.get('escala_capex')
        try:
            obras_capex, avisos_capex, procedencia_capex = leer_capex_con_procedencia(
                Path(capex.strip().strip('"')), plan_pide.get('capex') or {},
                contexto_unidades={'moneda': escalera.get('moneda') or plan_pide.get('moneda'),
                                   'escala_aplicada': escala_capex, 'tipo_cambio': None})
            costos = costos_en_moneda_de_trabajo(costos_por_alternativa(obras_capex), escala_capex)
        except (EconomiaPideError, OSError, ValueError) as exc:
            raise UserError(f'Libro CAPEX: {exc}') from exc
        avisos += avisos_capex
        plan['procedencia_capex'] = procedencia_capex
    ctx.log(f'PIDE de {project}: diagnóstico de los años {anios} en DIgSILENT…')
    _rc, informe, report = _guion_pf(ws, ctx, 'pide_pf.py', plan, nombre='pide', cancelable=False,
                                     limite_s=LIMITE_ESTUDIO_S)
    if informe.get('error'):
        raise UserError(informe['error'])
    propuesta = propuesta_pide(informe, plan_pide, costos=costos,
                               bancos_kvar=bancos_kvar_por_tension(perfil),
                               factor_carga=plan_pide.get('factor_carga'),
                               precio_compra_kwh=plan_pide.get('precio_compra_kwh'),
                               # 072:RF-22: el COyM del perfil, el mismo dato de la escalera (025:RF-53).
                               coym_pct_anual=(perfil.get('escalera') or {}).get('coym_pct_anual'),
                               # 072:RF-47: el estado legal de la norma del ranking, del registro normativo.
                               registro=_registro_normativo_del_pide(avisos),
                               fecha_norma=datetime.now().date().isoformat())
    avisos += propuesta['avisos']
    avisos += _pide_optimizar(project, propuesta['obras'], limites, perfil, plan_pide, costos, ctx)
    propuesta['procedencia_capex'] = procedencia_capex
    for obra in propuesta['obras']:
        if procedencia_capex and obra.get('alternativa') in costos:
            obra['procedencia_capex'] = procedencia_capex
    implementadas: list[dict] = []
    if implementar:
        implementadas = _pide_implementar(ws, ctx, project, feeders, propuesta['obras'],
                                          set(plan_pide.get('anios_pide') or []), procedencia_capex=procedencia_capex)
    token = uuid.uuid4().hex[:8]
    # 072:RF-12: con las obras ya en el proyecto, cada año se mide con las suyas y las de antes.
    obras_por_anio = [{'variacion': o['variacion_autonoma'], 'anio': o['anio']}
                      for o in propuesta['obras'] if o.get('variacion_autonoma')]
    if obras_por_anio:
        ctx.log(f'PIDE: midiendo cada año con sus obras acumuladas ({len(obras_por_anio)})…')
        _rc, con_obras, _report = _guion_pf(ws, ctx, 'pide_pf.py', {**plan, 'obras_por_anio': obras_por_anio},
                                            nombre='pide_con_obras', cancelable=False, limite_s=LIMITE_ESTUDIO_S)
        if con_obras.get('error'):
            avisos.append(f"Obras por año: {con_obras['error']}")
        else:
            informe = con_obras
    con_y_sin = con_y_sin_de_las_aplicadas(propuesta['obras'], informe.get('anios') or [], plan_pide,
                                           factor_carga=plan_pide.get('factor_carga'),
                                           precio_compra_kwh=plan_pide.get('precio_compra_kwh'))
    formatos = _formatos_del_pide(ws, project, propuesta, informe, plan_pide, estudio, feeders, avisos)
    libro = escribir_formatos(ws.out_dir / f'pide_{token}.xlsx', formatos['filas'], formatos['huecos'],
                              normativa=propuesta.get('normativa'))                    # 072:RF-47
    # 072:RF-34: el planeamiento de largo plazo escribe solo sus módulos; el PIDE, los dos, porque consume el plan (RF-4).
    informes_planeamiento = _informes_del_estudio(ws, token, project, estudio, formatos, informe, propuesta, con_y_sin,
                                                  perfil, avisos, plazo=plazo) if estudio else []
    # 027:RF-49: cada formato frente al entregado del mismo código, si hay corpus de ejemplos.
    from ...adaptadores.asistente.ejemplos_pide import comparar_formatos, ultimo_ejemplos
    from ...aplicacion.pide import FORMATOS

    comparacion = None
    ejemplos = ultimo_ejemplos(raiz_local(project_root()))
    if ejemplos is not None:
        comparacion = comparar_formatos(FORMATOS, formatos['filas'],
                                        json.loads(ejemplos.read_text(encoding='utf-8')))
        ctx.log('PIDE: campos que coinciden con lo entregado: ' + ', '.join(
            f"{c} {v['coinciden']}/{v['campos']}" for c, v in comparacion.items()))
    ctx.log(f"PIDE: {_cuenta(len(propuesta['obras']), 'obra propuesta', 'obras propuestas')}, {_cuenta(len(implementadas), 'aplicada', 'aplicadas')} "
            f'solas en «Con proyecto»; formatos en {libro.name}.')
    return {'project': project, 'feeders': feeders, 'report': report.name, 'formatos': libro.name,
            'estudio': estudio.resumen() if estudio else None,
            'crecimiento': crecimiento,                                         # 029:RF-5
            # Las barras de baja van al libro: en la respuesta serían miles de filas.
            'anios': [{k: v for k, v in a.items() if k not in ('problemas', 'sed_bt')} | {'problemas': len(a.get('problemas') or [])}
                      for a in informe.get('anios') or []],
            'obras': propuesta['obras'], 'implementadas': implementadas, 'avisos': avisos,
            'huecos': formatos['huecos'], 'con_y_sin': con_y_sin,                # 072:RF-14, RF-16
            'informes_planeamiento': informes_planeamiento,                      # 072:RF-13, RF-14
            'comparacion_formatos': comparacion, 'procedencia_capex': procedencia_capex,
            'normativa': propuesta.get('normativa'),                             # 072:RF-47
            'plazo': plazo}                                                      # 072:RF-29


def _informes_del_estudio(ws: Workspace, token: str, project: str, estudio, formatos: dict, informe: dict, propuesta: dict,
                          con_y_sin: dict, perfil: dict, avisos: list[str], *, plazo: str | None = None) -> list[str]:
    """Un documento por módulo del mismo estudio (072:RF-4, RF-17, RF-21). Un modelo que falte no pierde el cálculo."""
    from ...adaptadores.informes_planeamiento import DatosPlaneamiento, escribir_modulos

    seccion = perfil.get('informes') or {}
    valor = seccion.get('modelo_planeamiento')
    modelo = (Path(valor) if Path(valor).is_absolute() else raiz_local(project_root()) / valor) if valor else None
    metodologia = json.loads((project_root() / 'config' / 'pide_universal_2017.json').read_text(encoding='utf-8'))
    datos = DatosPlaneamiento(estudio=estudio, formatos=formatos, articulos=metodologia['articulos'],
                              anios=informe.get('anios') or [], obras=propuesta['obras'], con_y_sin=con_y_sin,
                              empresa=perfil.get('empresa'), proyecto=project, metodo_proyeccion=formatos.get('metodo'),
                              modelo=modelo, rotulos_cabecera=seccion.get('cabecera') or {},
                              procedencia_capex=propuesta.get('procedencia_capex'),
                              normativa=propuesta.get('normativa'),                    # 072:RF-47
                              alternativas_escalera=alternativas_de_la_escalera(ws, project))    # 042:RF-58
    from ...dominio.estudio_planeamiento import ENTREGABLE_DE

    hechos, fallos = escribir_modulos(ws.out_dir, token, datos,
                                      entregables={ENTREGABLE_DE['largo_plazo']} if plazo == 'largo_plazo' else None)
    avisos.extend(fallos)
    return hechos


def _calidad_guardada(ws: Workspace, project: str) -> dict | None:
    """Los índices del último estudio de confiabilidad del proyecto, para F06 (072:RF-16); no se recalcula."""
    for ruta in sorted(ws.out_dir.glob('estudio_*_fiabilidad_*.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            informe = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if informe.get('project') == project and informe.get('red'):
            return informe['red']
    return None


def _formatos_del_pide(ws: Workspace, project: str, propuesta: dict, informe: dict, plan_pide: dict, estudio,
                       feeders: list[str], avisos: list[str]) -> dict:
    """Reúne para los quince formatos lo que ya existe en el espacio y en el perfil (072:RF-13 a RF-16).

    Lo que no esté queda como hueco nombrado: ni el libro del mercado ni la estructura de la empresa son
    obligatorios para diagnosticar, y su falta no debe parar el estudio.
    """
    from ...aplicacion.formatos_pide import formatos_del_estudio
    from ...aplicacion.metrados import metrados_de_lineas
    from ...dominio.model import build_feeder_model
    from ...dominio.perfil_empresa import estructura_empresa
    from ...aplicacion.proyeccion_mercado import MercadoError, comparar_metodos, leer_formato_01

    series, metodo = [], 'tasa_de_un_anio'
    if plan_pide.get('formato_01'):
        try:
            series = leer_formato_01(plan_pide['formato_01'])
            # El método sale de medir contra lo ocurrido en estas mismas series (072:RF-10, RF-11).
            metodo = comparar_metodos(series, horizonte=4)['ganador']
        except (MercadoError, OSError, ValueError) as exc:
            avisos.append(f'Formato 01: {exc}')
    e = estructura_empresa()
    sistema_de, centro_de = {}, {}
    for a in feeders:
        fila, sede = (e.alimentador(a), e.set_de(a)) if e is not None else (None, None)
        if fila is not None and fila.sistema:
            sistema_de[a] = fila.sistema
        if sede is not None:
            centro_de[a] = sede.rotulo
    medidas = []
    for a in feeders:
        try:
            medidas.append((sistema_de.get(a), metrados_de_lineas(build_feeder_model(
                _dataset_for_feeder(ws, a), a, strict=False, include_geography=False).lines)))
        except Exception as exc:  # noqa: BLE001 - un alimentador sin red no tumba el estudio
            avisos.append(f'F02: {a} sin metrados ({exc}).')
    formatos = formatos_del_estudio(propuesta['obras'], informe.get('anios') or [], estudio=estudio, series=series,
                                    metodo=metodo, factor_carga=plan_pide.get('factor_carga'), metrados=medidas,
                                    calidad=_calidad_guardada(ws, project), sistema_de=sistema_de, centro_de=centro_de)
    return {**formatos, 'metodo': metodo if series else None}


def _ingreso_de_las_cargas(ws: Workspace, project: str) -> list[dict]:
    """Cada carga nueva aplicada con su variación y el año del PIDE en que entra (030:RF-10,
    RF-12): un año calendario se pasa a año del PIDE con el de la medición de la calibración."""
    import re

    base = None
    for criterio in (ws.criterio_cabecera or {}).values():
        m = re.match(r'(\d{4})', str((criterio or {}).get('periodo') or ''))
        if m:
            base = int(m.group(1))
    base = base or datetime.now().year
    def del_pide(a) -> int:
        return max(int(a) - base if int(a) >= 1900 else int(a), 0)

    out = []
    for c in _cargas_nuevas_aplicadas(ws, project):
        if not c.get('variacion'):
            continue
        etapas = [(del_pide(a), float(kw)) for a, kw in c.get('etapas') or []]
        total = sum(kw for _a, kw in etapas)
        if etapas and total > 0:
            # 030:RF-15: la fracción acumulada del total en cada año en que entra una parte.
            perfil, acumulado = [], 0.0
            for a, kw in sorted(etapas):
                acumulado += kw
                perfil.append([a, acumulado / total])
        else:
            a = c.get('anio_ingreso')
            perfil = [[0 if a in (None, '') else del_pide(a), 1.0]]
        out.append({'variacion': c['variacion'], 'sed': c.get('sed'), 'perfil': perfil})
    return out


def _crecimiento_de_la_cabecera(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                                avisos: list[str], *, todos: bool = False) -> dict | None:
    """La tasa de cada alimentador del sistema desde los libros de cabecera de cada año (spec 029).
    Sin sistema, sin medidores o sin dos años, ``None`` y el aviso: el PIDE sigue con el año 00.

    Con ``todos``, también de un proyecto de uno o varios alimentadores (042:RF-7): la SET nueva de
    NA293 + NA295 (2026-10-31) no tenía tasa porque su proyecto no es de un sistema entero, y la
    medición de cabecera de 2025 y 2026 estaba en la carpeta del espacio."""
    from ...aplicacion.crecimiento import curvas_por_anio, tasas_por_alimentador
    from ...aplicacion.demanda_medida import DemandaError
    from ...aplicacion.libros_por_anio import anios_de, arbol_de_libros

    def medidas() -> dict:
        sistema = sistema_del_proyecto(ws, project, todos=todos)
        ruta = _demanda_ruta(ws, 'cabecera') if (ws.demanda or {}).get('cabecera') else None
        if not sistema or ruta is None or not ruta.is_dir():
            avisos.append('la tasa de crecimiento por alimentador necesita un proyecto de sistema y la '
                          'carpeta de cabecera con sus años')
            return {}
        try:
            anios = anios_de(arbol_de_libros(ruta))
            libros = {a: _libros_de_cabecera(ws, str(a)) for a in anios}
        except (DemandaError, UserError) as exc:
            avisos.append(f'tasa de crecimiento: {exc}')
            return {}
        if len(libros) < 2:
            avisos.append(f'la cabecera solo tiene {list(libros)}: hacen falta dos años')
            return {}
        pares = [(a, m) for a, ms in sistema['medidores'].items() for m in ms if a in feeders]
        ctx.log(f'Crecimiento por alimentador desde la cabecera de {sorted(libros)} (029:RF-1)…')
        curvas = _en_proceso_con_reintento(ctx, avisos, 'la tasa de la cabecera', curvas_por_anio, libros, pares,
                                           demanda_alias())   # 029:RF-7, 098:RF-49
        return tasas_por_alimentador(curvas, feeders) if curvas is not None else {}

    clave = ('cabecera', project.strip(), tuple(sorted(feeders)), bool(todos))
    if clave in CRECIMIENTO_DEL_TRABAJO:
        # 098:RF-49: una vez por proyecto y trabajo: las rondas de la escalera no vuelven a leer los libros.
        ctx.log('Crecimiento por alimentador: el ya calculado en este trabajo (098:RF-49).')
        return CRECIMIENTO_DEL_TRABAJO[clave]
    tasas = medidas()
    # 042:RF-7: sin dos años de cabecera, la demanda registrada que los tiene es la de las fijas.
    sin = [f for f in feeders if (tasas.get(f) or {}).get('tasa') is None]
    if sin:
        for f, r in _crecimiento_de_las_fijas(ws, ctx, project, sin, avisos).items():
            if r is not None:
                tasas[f] = r
    for a, c in sorted(tasas.items()):
        if c.get('tasa') is not None:
            ctx.log(f"  {a}: {100 * c['tasa']:+.2f} %/año ({c['origen']}"
                    + (f", meses {c['meses']}, {c['max_anterior_kw']:,.0f} → {c['max_ultimo_kw']:,.0f} kW" if c.get('meses') else '')
                    + ')')
    resultado = tasas if any((c or {}).get('tasa') is not None for c in tasas.values()) else None
    CRECIMIENTO_DEL_TRABAJO[clave] = resultado
    return resultado


#: 098:RF-49: el crecimiento ya calculado en el proceso de la web, por proyecto y alimentadores, para no releer los
#: libros de cabecera y de clientes en cada ronda de la escalera.
CRECIMIENTO_DEL_TRABAJO: dict[tuple, Any] = {}


def _carpeta_de_proyeccion(ws: Workspace, project: str) -> Path:
    """Una carpeta por proyecto: la proyección de uno no vale para otro (072:RF-24)."""
    import hashlib

    return ws.plans_dir / 'proyeccion_anual' / hashlib.sha256(project.strip().encode('utf-8')).hexdigest()[:16]


def carpeta_de_proyeccion(ws: Workspace, project: str) -> Path:
    """114:RF-47: la misma carpeta de la proyección vigente para el agente que para la escalera (031:RF-11)."""
    return _carpeta_de_proyeccion(ws, project)


def _corto_plazo_anual(ws: Workspace, project: str, feeder: str, p) -> dict[str, Any]:
    """042:RF-133: el plan año a año del corto plazo de un alimentador: la demanda proyectada aceptada (o su tasa) y cada
    carga nueva desde su año de ingreso, por su nombre en DIgSILENT."""
    from ...adaptadores.proyeccion_anual import alcance_anual
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion.obras_pf import nombre_pf

    alcance = alcance_anual(_carpeta_de_proyeccion(ws, project), project, feeder, int(p.periodo_corto_plazo),
                            p.tasa_largo_plazo)
    ingreso = [{'nombre': nombre_pf(str(c.get('sed') or '')), 'perfil': c['perfil']}
               for c in _ingreso_de_las_cargas(ws, project) if c.get('sed')]
    plan = eo.plan_anual_de_corto_plazo(feeder, alcance['factores'], p, ingreso, alcance.get('tasa'))
    return {**plan, 'origen': alcance['origen'], 'aviso': alcance['aviso']}


def _tasa_de_alcance(ws: Workspace, project: str, feeder: str, tasa_perfil: float) -> dict[str, Any]:
    """031:RF-11, 042:RF-86: la proyección aceptada en lugar de la tasa del perfil; sin ella, la del perfil y lo dice."""
    from ...adaptadores.proyeccion_anual import tasa_de_alcance

    return tasa_de_alcance(_carpeta_de_proyeccion(ws, project), project, [feeder], tasa_perfil)


#: 089:RF-127: horas tras las que se vuelve a pedir la temperatura pública; antes, se usa la ya traída.
HORAS_CLIMA = 20


def exogenas_del_espacio(ws: Workspace, ctx: JobContext) -> dict[str, Any]:
    """089:RF-125 a RF-127: las exógenas del espacio, las mismas para el pronóstico de 15 minutos y la proyección anual.

    Una carpeta por espacio con el calendario de feriados del perfil y la temperatura horaria de su punto, y el registro
    de PBI y población del perfil con su región. El 2026-11-29 el pronóstico de Colab entrenó sin ninguna y la proyección
    del PIDE sin el registro, y el usuario pidió que «las proyecciones deben ser iguales ya sea para corto y largo plazo
    con las mismas variables exógenas». Lo que el perfil no declara no se supone (P13); sin red, la temperatura que ya
    hubiera, y si no hay ninguna, sin temperatura y lo dice.
    """
    from datetime import date, timedelta

    from ...dominio.perfil_empresa import calendario_feriados, datos_perfil, exogenas_anuales, punto_de_clima
    perfil = datos_perfil()
    calendario, punto, anual = calendario_feriados(perfil), punto_de_clima(perfil), exogenas_anuales(perfil)
    carpeta = ws.plans_dir / 'exogenas'
    carpeta.mkdir(parents=True, exist_ok=True)
    nombres = set()
    for fichero in (sorted(calendario.glob('*.csv')) if calendario is not None else ()):
        nombres.add(fichero.name)
        if not (carpeta / fichero.name).is_file() or (carpeta / fichero.name).read_bytes() != fichero.read_bytes():
            shutil.copy2(fichero, carpeta / fichero.name)
    temperatura = carpeta / 'temperatura.csv'
    if punto is not None:
        nombres.add(temperatura.name)
        vieja = not temperatura.is_file() or (datetime.now().timestamp() - temperatura.stat().st_mtime) > HORAS_CLIMA * 3600
        if vieja:
            orden = [sys.executable, str(tools_dir() / 'clima_publico.py'), '--latitud', str(punto['latitud']),
                     '--longitud', str(punto['longitud']), '--desde', punto['desde'],
                     '--hasta', (date.today() - timedelta(days=2)).isoformat(), '--salida', str(temperatura)]
            ctx.log(f"Exógenas: trayendo la temperatura horaria de {punto['lugar'] or 'su punto'} desde {punto['desde']}…")
            rc = ctx.run_process(orden, cwd=str(project_root()))
            if rc != 0:
                ctx.log(f"Exógenas: sin la temperatura pública (código {rc}); "
                        f"{'sigue la ya traída' if temperatura.is_file() else 'se pronostica sin temperatura'}.")
    for sobra in carpeta.iterdir():       # lo que el perfil ya no declara no entra en la firma
        if sobra.is_file() and sobra.name not in nombres:
            sobra.unlink()
    hay = any(carpeta.glob('*.csv'))
    return {'carpeta': carpeta if hay else None, 'calendario': calendario is not None,
            'temperatura': temperatura.is_file(), 'anual': anual[0] if anual else None,
            'region': anual[1] if anual else None}


def clientes_para_pronosticar(ws: Workspace) -> Path | None:
    """089:RF-124: la carpeta (o el libro) de clientes entera, con todos sus meses, para pronosticar.

    ``_demanda_ruta`` da un solo libro, el del mes con que se cruzan los clientes, y falla si hay varios activos: el
    2026-11-29 un espacio con 22 libros mensuales dejaba la proyección anual del PIDE y el dataset de Colab sin clientes
    (ni escaladas). El pronóstico lee la carpeta que crece cada mes, como el regenerado de libros nuevos (104).
    """
    meta = (getattr(ws, 'demanda', None) or {}).get('clientes') or {}
    ruta = Path(str(meta.get('path') or ''))
    return ruta if meta.get('path') and ruta.exists() else None


def _fuentes_de_demanda(ws: Workspace, feeders: list[str], exogenas: Path | None = None):
    """Los libros de demanda de este espacio para pronosticar, o ``None`` si falta la cabecera o la equivalencia."""
    from ...adaptadores.pronostico_demanda import Fuentes

    if not (ws.demanda or {}).get('cabecera') or not (ws.demanda or {}).get('medidores'):
        return None
    try:
        return Fuentes(cabecera=_demanda_ruta(ws, 'cabecera'), equivalencia=_demanda_ruta(ws, 'medidores'),
                       clientes=clientes_para_pronosticar(ws), patron_clientes=perfil_de(ws).patron_libro_clientes,
                       suministros=_demanda_ruta(ws, 'suministros') if hay_suministros(ws) else None, alimentadores=list(feeders),
                       exogenas=exogenas)
    except UserError:
        return None


def _pronostico_primero(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], estudio, perfil: dict, avisos: list[str]) -> dict[str, float] | None:
    """031:RF-1, RF-6, RF-7: la tasa de cada alimentador con la proyección aceptada; si no la hay, se pronostica y queda sin aceptar.

    Una proyección sin aceptar no cambia ningún año: la ve el operador con lo validado y lo que no, y decide (RF-7). El PIDE sigue
    entonces con la tasa de siempre, para no alterar lo ya entregado.
    """
    from ...adaptadores import proyeccion_anual as pa
    from ...aplicacion.escalera_optima import periodo_de_corto_plazo
    from ...dominio.perfil_empresa import estructura_empresa

    carpeta = _carpeta_de_proyeccion(ws, project)
    aceptada = pa.proyeccion_aceptada(carpeta, project)
    if aceptada is not None:
        tasas = {a: r for a, r in pa.tasas_de_la_proyeccion(aceptada).items() if a in feeders}
        ev = aceptada['evaluacion_leida']
        avisos.append(f"Proyección aceptada {aceptada['modelo']} ({(ev.get('aceptacion') or {}).get('via')}): pronosticados {ev.get('horizonte_anios')} años, "
                      f"validados contra lo ocurrido {ev.get('horizonte_validado_anios')}.")
        return tasas or None
    if estudio is None:
        avisos.append('Sin año de presentación no se pronostica: el PIDE sigue con la tasa del perfil o de la cabecera.')
        return None
    exo = exogenas_del_espacio(ws, ctx)      # 089:RF-127: las mismas que el pronóstico de 15 minutos
    fuentes = _fuentes_de_demanda(ws, feeders, exo['carpeta'])
    if fuentes is None:
        avisos.append('Sin los libros de cabecera y medidores en este espacio no se pronostica: el PIDE sigue con la tasa del perfil o de la cabecera.')
        return None
    e = estructura_empresa()
    sistema_de = {a: fila.sistema for a in feeders if e is not None and (fila := e.alimentador(a)) is not None and fila.sistema}
    sistemas = {} if e is None else {k: {'nombre': v.nombre, 'sector': v.sector} for k, v in e.sistemas.items()}
    ctx.log('PIDE: pronosticando los años del estudio antes de abrir sus casos (031:RF-1), sin GPU…')
    try:
        hecho = _en_proceso_con_reintento(ctx, avisos, 'la proyección anual', pa.pronosticar_estudio, fuentes, carpeta=carpeta, proyecto=project,
                                          anio_base=estudio.anio_base, anio_corto=periodo_de_corto_plazo(perfil), anio_fin=max(estudio.largo_plazo),
                                          empresa=perfil.get('empresa'), sistema_de=sistema_de, sistemas=sistemas, formato_01=(perfil.get('planificacion') or {}).get('formato_01'),
                                          exogenas_anuales=exo['anual'], region=exo['region'])
    except (ValueError, OSError) as exc:                  # sin datos que basten no se para el estudio: se dice
        avisos.append(f'La proyección anual no se pudo hacer: {exc}; el PIDE sigue con la tasa.')
        return None
    if not hecho:
        avisos.append('La proyección anual no terminó; el PIDE sigue con la tasa del perfil o de la cabecera.')
        return None
    avisos.append(f"Proyección anual en {hecho['referencia']['ruta']}, sin aceptar: no cambia los años de este estudio hasta que el operador la acepte.")
    return None


def _en_proceso_con_reintento(ctx: JobContext, avisos: list[str], que: str, fn, *args, **kwargs):
    """098:RF-49: ``ctx.en_proceso`` con un reintento; si el proceso que lee los libros vuelve a caer, el estudio sigue
    sin ese dato y lo dice. CA191 + CHN192 (2026-11-07): el lector de Excel (python-calamine) abortó tres veces con
    0xC0000409 al leer los libros con 1,4 GB libres, y tumbaba el trabajo entero tras horas de escalera."""
    for intento in (1, 2):
        try:
            return ctx.en_proceso(fn, *args, **kwargs)
        except RuntimeError as exc:
            if 'terminó sin resultado' not in str(exc):
                raise
            if intento == 1:
                ctx.log(f'El proceso que lee los libros para {que} cayó ({exc}); se reintenta una vez (098:RF-49).')
                continue
            avisos.append(f'{que}: el proceso que lee los libros cayó dos veces ({exc}); se sigue sin ese dato.')
            ctx.log(avisos[-1])
            return None


def _crecimiento_de_las_fijas(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                              avisos: list[str]) -> dict[str, dict | None]:
    """La tasa de cada alimentador desde la POT registrada de sus fijas (042:RF-7), para cualquier
    proyecto y empresa: las fijas de su última calibración, los libros de clientes del catálogo
    del espacio (su mes) y la tabla de suministros para el código anterior de cada cliente."""
    from ...aplicacion.crecimiento import pot_de_los_libros, tasa_de_las_fijas
    from ...aplicacion.demanda_medida import DemandaError, clave_codigo, leer_suministros

    cal = (getattr(ws, 'calibraciones', None) or {}).get(project.strip()) or {}
    fijas = {f: [str(x.get('cliente')) for x in (cal.get(f) or {}).get('fijas') or [] if x.get('cliente')]
             for f in feeders}
    meta = (ws.demanda or {}).get('clientes') or {}
    raiz = Path(meta.get('path') or '')
    libros = [(x['mes'], str(raiz / x['nombre'])) for x in meta.get('catalogo') or []
              if x.get('activo') and x.get('mes') and raiz.is_dir()]
    if not any(fijas.values()) or len({m[:4] for m, _ in libros}) < 2:
        avisos.append('sin fijas calibradas o sin libros de clientes de dos años: no hay tasa de las '
                      'fijas')
        return {f: None for f in feeders}
    anteriores: dict[str, set[str]] = {}
    try:
        suministros, _av = leer_suministros(_demanda_ruta(ws, 'suministros'), demanda_alias())
        for s in suministros:
            claves = {clave_codigo(c) for c in (s.actual, s.anterior) if c}
            for c in claves:
                anteriores.setdefault(c, set()).update(claves)
    except (DemandaError, UserError) as exc:
        avisos.append(f'tasa de las fijas sin la tabla de suministros (solo el código actual): {exc}')
    clientes = {f: [sorted(anteriores.get(clave_codigo(c), {clave_codigo(c)})) for c in cs]
                for f, cs in fijas.items()}
    ctx.log(f'Crecimiento desde las fijas registradas de {", ".join(feeders)} '
            f'({len(libros)} libros de clientes, 042:RF-7)…')
    clave = ('fijas', project.strip(), tuple(sorted(feeders)))
    if clave in CRECIMIENTO_DEL_TRABAJO:
        return CRECIMIENTO_DEL_TRABAJO[clave]                                            # 098:RF-49
    pot = _en_proceso_con_reintento(ctx, avisos, 'la tasa de las fijas', pot_de_los_libros, libros, demanda_alias(),
                                    cache=str(ws.out_dir / 'cache' / 'pot_clientes'))   # 042:RF-96, 098:RF-49
    resultado = tasa_de_las_fijas(pot, clientes) if pot is not None else {f: None for f in feeders}
    CRECIMIENTO_DEL_TRABAJO[clave] = resultado
    return resultado


def _pide_optimizar(project: str, obras: list[dict], limites, perfil: dict, plan_pide: dict,
                    costos: dict, ctx: JobContext) -> list[str]:
    """Ubicación y tamaño de los bancos del PIDE con el algoritmo genético y NSGA-II sobre la
    red del gemelo de este proyecto (024:RF-73). Sin red del gemelo, quedan los del
    diagnóstico; cada banco se simula después en DIgSILENT antes de aplicarse (RF-46)."""
    if not any((o.get('obra_011') or {}).get('clase') == 'condensador' for o in obras):
        return []
    try:
        from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
        from ...adaptadores.digital_twin.evolutivo import afinar_bancos_pide, red_del_gemelo
    except ImportError as exc:
        return [f'los bancos no se optimizan: falta {exc.name} (extra «ml»)']
    from ...adaptadores.digital_twin.contratos_fisicos import VERSION_GRAFO
    from ...dominio.perfil_empresa import bancos_kvar_por_tension
    from ...aplicacion.pide_economia import valor_kw_perdidas

    grafo = red_del_gemelo(BuferEpisodios().consultar(Consulta(proyecto=project, caso='sin_proyecto')))
    if grafo is None:
        return ['los bancos no se optimizan: el gemelo aún no tiene la red de este proyecto '
                '(«Aprender» en el paso del gemelo)']
    costo = (costos.get('bancos') or {}).get('costo_unitario')
    valor = valor_kw_perdidas(plan_pide, factor_carga=plan_pide.get('factor_carga'),
                              precio_compra_kwh=plan_pide.get('precio_compra_kwh'))
    ctx.log('PIDE: ubicación y tamaño de los bancos con el algoritmo genético y NSGA-II…')
    avisos = afinar_bancos_pide(obras, grafo, tension_min_pu=limites.tension_min_pu,
                                tension_max_pu=limites.tension_max_pu, bancos_kvar=bancos_kvar_por_tension(perfil),
                                tasa_demanda=float(plan_pide.get('crecimiento_demanda_anual') or 0.0),
                                costo_modulo=float(costo) if costo is not None else None,
                                valor_kw_perdidas=valor,
                                semilla=int((perfil.get('gemelo') or {}).get('semilla') or 0))
    if valor is None:
        avisos.append('sin factor de carga o precio de compra en el perfil, las pérdidas solo desempatan '
                      'entre bancos')
    if grafo.get('version') != VERSION_GRAFO:
        # 045:RF-2: se usa porque DIgSILENT confirma lo que salga, pero sin callarlo.
        avisos.append(f"la red del gemelo es un grafo de la versión {grafo.get('version')}, anterior a la "
                      f'{VERSION_GRAFO}: conviene volver a capturarla')
    return avisos


def _pide_implementar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                      obras: list[dict], anios_pide: set[int], *, procedencia_capex: dict | None = None) -> list[dict]:
    """Simula las obras propias que se construyen solas y aplica las que funcionan (RF-46,
    RF-47). Lo que choca con un cambio manual lo dice ``obras_pf`` y queda sin aplicar
    (RF-47b); cada aplicada se informa con su variación para deshacerla (RF-47c)."""
    elegibles = [o for o in obras if o.get('obra_011') and not o.get('descartada')
                 and not o.get('sobredimensionada') and (not anios_pide or o['anio'] <= max(anios_pide))]
    if not elegibles:
        return []
    ids = {}
    for o in elegibles:
        # El algoritmo genético puede repartir el banco de una obra en varias barras (024:RF-73).
        for obra in [o['obra_011'], *(o.get('obras_011_extra') or [])]:
            try:
                ids[obra_anadir(ws, obra)['id']] = o
            except UserError as exc:
                o['motivo_sin_obra'] = str(exc)
    if not ids:
        return []
    ctx.log(f'PIDE: simulando {_cuenta(len(ids), "obra propia", "obras propias")} antes de aplicarlas (RF-46)…')
    metadata = {'eleccion': {'procedencia_capex': procedencia_capex}} if procedencia_capex else {}
    sim = obras_ejecutar(ws, ctx, project, feeders, list(ids), '', simular=True, **metadata)
    filas = (sim.get('informe') or {}).get('obras') or []
    lista = list(ids)
    buenas = [lista[int(f['obra']) - 1] for f in filas
              if 1 <= int(f.get('obra') or 0) <= len(lista) and not f.get('error')]
    for i in set(lista) - set(buenas):
        ids[i]['motivo_sin_obra'] = 'la simulación en DIgSILENT no la dio por buena'
    with ws.lock:
        ws.obras = [o for o in ws.obras if o['id'] not in set(lista) - set(buenas)]
        ws.save()
    if not buenas:
        return []
    ctx.log(f'PIDE: aplicando {_cuenta(len(buenas), "obra", "obras")} en «Con proyecto» (RF-47)…')
    hecho = obras_ejecutar(ws, ctx, project, feeders, buenas, '', simular=False, **metadata)
    out = []
    for f in (hecho.get('informe') or {}).get('obras') or []:
        n = int(f.get('obra') or 0)
        if 1 <= n <= len(buenas) and f.get('variacion') and not f.get('error'):
            o = ids[buenas[n - 1]]
            o['variacion_autonoma'] = f['variacion']
            out.append({'codigo': o['codigo'], 'alternativa': o['alternativa'], 'variacion': f['variacion'],
                        'aviso': f"aplicada sola en «Con proyecto»; para deshacerla, desactive o borre "
                                 f"la variación {f['variacion']}"})
    return out


def gemelo_aprender(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                    n: int = 20, segundos: float | None = None, caso: str = 'sin_proyecto',
                    equilibrado: bool = False) -> dict:
    """Aprendizaje activo: escenarios simulados en una copia del proyecto (spec 024, T10).

    Lee los tramos, arma la matriz (demanda escalada y N-1), elige los que más enseñan
    (los de mayor incertidumbre del oráculo promovido o, sin él, los más distintos) entre
    los que aún no hay, los simula en DIgSILENT dentro del presupuesto de licencia del
    perfil y los guarda como ``counterfactual`` (RF-11, RF-40, RF-41). Después entrena si
    toca (RF-39).
    """
    from dataclasses import asdict
    from datetime import UTC, datetime

    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.digital_twin.capture import artefacto_de, construir_episodio
    from ...dominio.digital_twin.episode import Caso
    from ...adaptadores.digital_twin.escenarios import Escenario, elegir, factores_hipercubo, matriz, rango_medido
    from ...adaptadores.digital_twin.integration import limites_combinados, normas_de
    from ...dominio.perfil_empresa import datos_perfil, estructura_empresa

    project = project.strip()
    contexto = native_action_context(ws, project, feeders, 'gemelo_escenarios')
    perfil = datos_perfil()
    ajustes = dict(perfil.get('gemelo') or {})
    segundos = float(segundos or ajustes.get('licencia_s') or 600)
    feeders = list(contexto['feeders'])
    base = {'project': project, 'folder': carpeta_de(ws, project), 'feeders': feeders, 'case': caso,
            'native_action_context': contexto, **identidad_de_captura(ws, project, perfil)}
    _rc, tramos, _r = _guion_pf(ws, ctx, 'escenarios_pf.py', {**base, 'solo_tramos': True},
                                nombre='gemelo_tramos', cancelable=False, limite_s=segundos)
    if tramos.get('error'):
        raise UserError(tramos['error'])
    bufer = BuferEpisodios()
    hechos = {Escenario(float(e.accion['escenario']['factor_carga']),
                        tuple(e.accion['escenario'].get('tramos_abiertos') or ())).clave
              for e in bufer.consultar(Consulta(proyecto=project)) if e.accion.get('escenario')}
    incertidumbre = None
    try:
        from ...adaptadores.digital_twin.oraculo import incertidumbre_de_escenarios

        incertidumbre = incertidumbre_de_escenarios(tramos.get('grafo') or {})
    except ImportError:
        pass
    # 027:RF-4: la demanda de los escenarios cubre el rango medido de las cabeceras del
    # sistema (la última máxima buscada), por hipercubo latino; sin curvas, los factores fijos.
    semilla = int(ajustes.get('semilla') or 0)
    with ws.lock:
        ultimas = list(ws.curvas_cabecera.values())[-1] if ws.curvas_cabecera else {}
    # Las de los medidores de la máxima, que es la del sistema: el nombre de un medidor no
    # tiene por qué llevar el del alimentador (TMB6T2 es una barra de Chincha).
    curvas = [[p[1] for p in c.get('curva') or []] for c in ultimas.values()]
    rango = rango_medido(curvas)
    factores = (factores_hipercubo(*rango, int(ajustes.get('puntos_de_carga') or 8), semilla)
                if rango else None)
    if factores:
        ctx.log(f'Gemelo: demanda de {rango[0]:.2f} a {rango[1]:.2f} de la punta medida, '
                f'{len(factores)} factores por hipercubo latino (027:RF-4)')
    elegidos = elegir(matriz(tramos.get('tramos') or [], semilla=semilla,
                             **({'factores': factores} if factores else {})),
                      int(n), incertidumbre, hechos)
    if not elegidos:
        return {'project': project, 'simulados': 0, 'avisos': ['no quedan escenarios por simular']}
    ctx.log(f'Gemelo: {_cuenta(len(elegidos), "escenario", "escenarios")} en una copia de {project} '
            f'({"por incertidumbre" if incertidumbre else "por diversidad"})…')
    _rc, informe, report = _guion_pf(
        ws, ctx, 'escenarios_pf.py', {**base, 'escenarios': [asdict(e) for e in elegidos],
                                      **({'equilibrado': True} if equilibrado else {}),    # 045:RF-12
                                      'limite_s': segundos},
        nombre='gemelo_escenarios', cancelable=True, limite_s=segundos + 300)
    if informe.get('error') and not informe.get('escenarios'):
        raise UserError(informe['error'])
    limites = limites_combinados(perfil, normas_de(estructura_empresa(), feeders))
    clases: dict[str, int] = {}
    for fila in informe.get('escenarios') or []:
        e = construir_episodio(base, {'status': 'OK' if fila['converge'] else 'NO_CONVERGE',
                                      'converged': fila['converge'], 'aplicada': False,
                                      'escenario': fila['escenario']},
                               fila.get('lectura'), [artefacto_de(report, 'escenarios', ws.out_dir)],
                               caso=Caso(caso), limites=limites, referencia=None, calibracion_cuadra=True,
                               creado=datetime.now(UTC).isoformat(timespec='seconds'))
        bufer.guardar(e)
        clases[e.clase.value] = clases.get(e.clase.value, 0) + 1
    out = {'project': project, 'simulados': sum(clases.values()), 'clases': clases,
           'avisos': list(informe.get('avisos') or [])}
    out['entrenamiento'] = gemelo_entrenar(ws, ctx)
    if out['entrenamiento'].get('error') or out['entrenamiento'].get('sin_gpu'):
        # 086:RF-129: los escenarios quedaron simulados y guardados; el entrenamiento no: el trabajo lo dice.
        out['estado_trabajo'] = 'parcial'
        out['motivo'] = f"El entrenamiento no se hizo: {_motivo_del_informe(out['entrenamiento'])}"
    return out


def _motivo_del_informe(r: Mapping[str, Any]) -> str:
    """El motivo de un informe de entrenamiento o pronóstico que no salió bien, en una línea."""
    return str(r.get('motivo') or r.get('reason') or r.get('error') or 'sin motivo en el informe')


def _fallo_del_informe(r: Mapping[str, Any]) -> None:
    """086:RF-129 (amplía 024:RF-39, 046:RF-23): un informe sin GPU o con error hace fallar el trabajo con su motivo.

    Sin esto el trabajo terminaba «done» con ``{'error': 'terminó con el código 1 sin informe'}``: el guion no
    capturaba ``SinGPU``. Sin GPU se lanza ``SinGPU``, que la cola enseña en una línea, sin traza (086:RF-15).
    """
    from ...aplicacion.training_coordinator import SinGPU

    if r.get('sin_gpu'):
        raise SinGPU(_motivo_del_informe(r))
    if r.get('error'):
        raise UserError(_motivo_del_informe(r))


def _leer_informe_ml(report: Path, rc: int, que: str) -> dict:
    """El informe JSON de un trabajador de modelos; sin él, su error con el código de salida."""
    try:
        r = json.loads(report.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        r = None
    if not isinstance(r, dict):
        return {'entrenado': False, 'error': f'{que} terminó con el código {rc} sin informe: vea el Registro.'}
    return r


def gemelo_entrenar(ws: Workspace, ctx: JobContext, *, forzar: bool = False, estricto: bool = False) -> dict:
    """Entrena el oráculo en otro proceso (``tools/digital_twin_entrenar.py``, RF-39).

    Un fallo de memoria o de la GPU cae ese proceso, no la web: el 2026-10-22, entrenando
    dentro de la web con IN191–TA295 y 1,3 GB de RAM libre, la web se cayó.
    Con ``estricto`` (el trabajo es solo entrenar), sin GPU o con error el trabajo falla con su motivo (086:RF-129);
    sin él (dentro del aprendizaje activo) se devuelve el informe y quien llama lo dice.
    """
    import sys

    from ...adaptadores.digital_twin.buffer import raiz_buffer

    report = ws.out_dir / f'gemelo_entrenamiento_{uuid.uuid4().hex[:8]}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(_script('digital_twin_entrenar.py')), '--output-json', str(report),
           '--raiz', str(raiz_buffer())]
    if forzar:
        cmd.append('--forzar')
    rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
    r = _leer_informe_ml(report, rc, 'El entrenamiento')
    if r.get('error') or r.get('sin_gpu'):
        ctx.log(f"Gemelo: el entrenamiento no se hizo ({_motivo_del_informe(r)[:200]}); la web sigue.")
        if estricto:
            _fallo_del_informe(r)
    return {k: v for k, v in r.items() if k != 'traza'}


def gemelo_pronostico(ws: Workspace, ctx: JobContext, pedido: dict[str, Any]) -> dict:
    """Pronóstico de cabecera o de clientes fijos, en otro proceso que se puede cancelar (046:RF-23, RF-24).

    Solo por petición expresa. El resultado es un artefacto con la marca ``pronostico``: no pasa
    a la calibración, al «Caso base», a los informes ni a DIgSILENT (046:RF-20, RF-21). Entrenar en otro
    proceso protege a la web de un fallo de memoria o de la GPU, como ``gemelo_entrenar``.
    """
    import sys

    clase = str(pedido.get('clase') or '')
    if clase not in ('cabecera', 'cliente'):
        raise UserError('Indique la clase del pronóstico: cabecera o cliente.')
    libros = [str(x) for x in pedido.get('libros') or []]
    if not libros:
        raise UserError('Indique el libro de la medición.')
    zona, cadencia = str(pedido.get('zona_horaria') or ''), pedido.get('cadencia_min')
    if not zona or not cadencia:
        raise UserError('Indique la zona horaria y la cadencia de la medición: no se suponen.')
    algoritmos = [str(a) for a in pedido.get('algoritmos') or
                  ('ingenuo', 'estacional_semanal', 'gru', 'nhits', 'tft', 'patchtst')]
    marca = uuid.uuid4().hex[:8]
    report = ws.out_dir / f'pronostico_{clase}_{marca}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(_script('digital_twin_temporal_entrenar.py')), '--comparar', ','.join(algoritmos),
           '--clase', clase, '--zona-horaria', zona, '--cadencia-min', str(int(cadencia)),
           '--raiz', str(ws.out_dir / f'pronostico_{clase}'), '--output-json', str(report)]
    for libro in libros:
        cmd += ['--libro', libro]
    for alimentador, medidor in (pedido.get('pares') or {}).items():
        cmd += ['--par', f'{alimentador}={medidor}']
    for alimentador, c in (pedido.get('centrales') or {}).items():
        cmd += ['--central', f"{alimentador}={c['generacion']},{c['llegada']},{c['salida']}"]
    for cliente in pedido.get('clientes') or []:
        cmd += ['--cliente', str(cliente)]
    if pedido.get('horizontes'):
        cmd += ['--horizontes', ','.join(str(int(h)) for h in pedido['horizontes'])]
    rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
    r = _leer_informe_ml(report, rc, 'El pronóstico')
    # 086:RF-129: sin GPU o con el informe de ``trabajadores_ml.fallo``, el trabajo falla con su motivo, no «done».
    _fallo_del_informe(r)
    return r


def gemelo_temporal(ws: Workspace, ctx: JobContext, job_id: str, alimentadores: dict[str, str], *,
                    barra: str | None = None, sin_medidor: dict[str, float] | None = None,
                    fijas_kw: dict[str, float] | None = None, perdidas_pct: float = 0.0,
                    umbral_pct: float = 10.0) -> dict:
    """Gemelo temporal del mes con las curvas de la última máxima buscada (spec 024, T12).

    ``alimentadores``: alimentador → medidor. Entrena una GRU por cabecera con el 70 % del
    mes y reproduce el resto (RF-20, RF-37), localiza las desviaciones (RF-21), da el
    instante crítico coincidente (RF-37) y, con la barra, las pseudo-medidas de los
    alimentadores sin medidor por su kVA (RF-22).
    """
    from ...adaptadores.digital_twin.temporal import (
        desviaciones,
        elegido,
        instante_critico,
        metricas,
        modelo_temporal,
        pseudo_medidas,
    )

    with ws.lock:
        curvas = ws.curvas_cabecera.get(job_id)
    if curvas is None:
        raise UserError('Las curvas no son de la última máxima buscada: vuelva a buscarla.')
    faltan = [m for m in [*alimentadores.values(), *([barra] if barra else [])] if m not in curvas]
    if faltan:
        raise UserError(f"No hay curva de {', '.join(faltan)} en la última máxima buscada.")
    series = {a: curvas[m]['curva'] for a, m in alimentadores.items()}
    largo = min(len(c) for c in series.values())
    instantes = [p[0] for p in next(iter(series.values()))[:largo]]
    medidas = {a: [p[1] for p in c[:largo]] for a, c in series.items()}
    reproducidas, resultado = {}, {}
    avisos: list[str] = []
    for a, s in medidas.items():
        corte = int(0.7 * len(s))
        modelo = elegido(modelo_temporal(), s[:corte])       # 027:RF-11
        # 086:RF-27: sin GPU el trabajo sigue sin la GRU, y lo dice una vez, no por alimentador.
        if (aviso := getattr(modelo, 'aviso', None)) and aviso not in avisos:
            avisos.append(aviso)
            ctx.log(f'Gemelo temporal: {aviso}')
        r = modelo.reproducir(s)
        reproducidas[a] = r
        resultado[a] = {'modelo': modelo.nombre, **metricas(s[corte:], r[corte:])}
        mape = resultado[a]['mape_pct']
        ctx.log(f"Gemelo temporal {a}: {resultado[a]['modelo']}, error "
                + (f'{mape:.1f} %' if mape is not None else 'sin base para el porcentaje'))
    # 046:RF-25: la GRU ve la curva medida hasta el paso anterior; llamarlo pronóstico engañaría.
    out = {'salida': 'reconstruccion_un_paso',
           'aviso': 'Reconstrucción a un paso con lo medido: no es un pronóstico.',
           'avisos': avisos, 'alimentadores': resultado,
           'desviaciones': desviaciones(medidas, reproducidas, instantes, umbral_pct)[:200],
           'instante_critico': instante_critico(medidas, instantes)}
    if barra and sin_medidor:
        b = [p[1] for p in curvas[barra]['curva'][:largo]]
        est = pseudo_medidas(b, medidas, sin_medidor, fijas_kw=fijas_kw, perdidas_pct=perdidas_pct)
        out['pseudo_medidas'] = {a: {**e, 'kw_max': max(e['kw']) if e['kw'] else 0.0} for a, e in est.items()}
    return out


def pide_decision(ws: Workspace, project: str, codigo: str, decision: str, comentario: str = '') -> dict:
    """Lo que decidió el operador sobre una propuesta, para que el gemelo aprenda (RF-48)."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios

    if decision not in ('aceptada', 'rechazada', 'modificada'):
        raise UserError('La decisión es «aceptada», «rechazada» o «modificada».')
    return BuferEpisodios().registrar_decision({'project': project.strip(), 'codigo': codigo.strip(),
                                                'decision': decision, 'comentario': comentario.strip()})


def gemelo_episodios(ws: Workspace, filtros: dict[str, str | None]) -> list[dict]:
    """Episodios del búfer de los proyectos vinculados en este espacio (024:RF-8).

    Se ve lo de un proyecto que el espacio tiene vinculado, en el registro compartido de la
    spec 018: el mismo proyecto vinculado en otro espacio con la misma fuente también vale.
    """
    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.powerfactory_binding import alimentadores_vinculados

    consulta = Consulta(**{k: v for k, v in filtros.items() if v})
    visibles: dict[str, bool] = {}
    out = []
    for e in BuferEpisodios().consultar(consulta):
        proyecto = e.nativo['project']
        if proyecto not in visibles:
            visibles[proyecto] = bool(alimentadores_vinculados(ws, proyecto))
        if visibles[proyecto]:
            out.append({'episode_id': e.episode_id, 'clase': e.clase.value, 'caso': e.caso.value,
                        'creado': e.creado, 'project': proyecto, 'feeders': e.nativo['feeders'],
                        'accion': e.accion.get('tipo'),
                        'bloqueos': list(e.aceptacion.get('bloqueos') or []),
                        'violaciones': list(e.aceptacion.get('violaciones') or [])})
    return out


def gemelo_episodio(ws: Workspace, episode_id: str) -> dict:
    """El manifiesto de un episodio, si su proyecto está vinculado aquí; si no, ``KeyError``.

    Solo huellas y rutas de la evidencia: nunca el contenido de los ficheros de la empresa.
    """
    from ...adaptadores.digital_twin.buffer import BuferEpisodios
    from ...dominio.digital_twin.episode import episodio_a_dict
    from ...adaptadores.powerfactory_binding import alimentadores_vinculados

    e = BuferEpisodios().leer(episode_id)
    if not alimentadores_vinculados(ws, e.nativo['project']):
        raise KeyError(episode_id)
    return episodio_a_dict(e)


def guion_pf(ws: Workspace, ctx: JobContext, script: str, plan: dict, *, nombre: str,
             args: tuple[str, ...] = (), cancelable: bool = True,
             limite_s: float | None = None) -> tuple[int, dict, Path]:
    """Escribe el plan, ejecuta el guion de DIgSILENT y lee su informe.

    Es lo mismo que hacen el ajuste y las cargas, una vez para los guiones de la spec 011.
    Con ``cancelable``, cancelar le avisa con un fichero y el guion termina lo que tiene en
    curso; sin él, cancelar lo termina. Pasado ``limite_s``, el informe dice que no terminó.
    """
    from .jobs import TIEMPO_AGOTADO

    pf_dir, interpreter = _require_pf()
    token = uuid.uuid4().hex[:12]
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    ruta_plan = ws.plans_dir / f'{nombre}_{token}.json'
    write_json_atomic(ruta_plan, plan)                                # 001:RF-5 (H14)
    report = ws.out_dir / f'{nombre}_{token}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(interpreter), str(_script(script)), '--plan', str(ruta_plan),
           '--output-json', str(report), *args]
    flag = ws.plans_dir / f'cancelar_{token}.flag' if cancelable else None
    if flag is not None:
        cmd += ['--cancel-file', str(flag)]
    rc = ctx.run_process(cmd, env=pf_subprocess_env(pf_dir), cwd=str(project_root()),
                         cancel_file=flag, limite_s=limite_s)
    if flag is not None:
        flag.unlink(missing_ok=True)
    if rc == 3:
        raise sin_conexion_digsilent()
    if rc == TIEMPO_AGOTADO:
        return rc, {'no_terminado': True,
                    'error': f'no terminó en su límite de {limite_s:g} s'}, report
    try:
        informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    except (OSError, ValueError):
        informe = {}
    if not informe:
        informe = {'error': f'El guion terminó con el código {rc} sin dejar informe: vea el Registro.'}
    return rc, informe, report


def causa_del_guion(rc: int, informe: Mapping[str, Any]) -> str | None:
    """086:RF-133: por qué no terminó bien un guion de DIgSILENT, o None si salió con 0 y sin error.

    El error del informe es la causa; si no lo trae, el código con que salió.
    """
    error = str(informe.get('error') or '').strip()
    if rc == 0 and not error:
        return None
    return error or f'el guion terminó con el código {rc}: vea el Registro'


def exigir_guion(rc: int, informe: Mapping[str, Any], que: str) -> None:
    """086:RF-133: un trabajo que escribe en DIgSILENT termina «fallido» con su causa si el guion no salió bien.

    «Aplicar el libro» quedaba «done» aunque el guion saliera con 2 (bloque DIgSILENT del 20-11, 012 T17): el operador
    veía el trabajo terminado y el libro sin aplicar. Los trabajos que ya distinguen el código lo siguen haciendo a su
    manera; esto es para los que solo escriben.
    """
    causa = causa_del_guion(rc, informe)
    if causa is not None:
        raise UserError(f"{que}: {causa.rstrip('.')}.")


#: 004:RF-118: la carpeta del espacio donde se guardan los ``.pfd`` subidos; el guion los reconoce por su huella.
CARPETA_PFD = 'pfd'
#: Nombres que Windows reserva para dispositivos: un ``CON.pfd`` no se puede guardar.
_RESERVADOS_WINDOWS = frozenset({'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
                                 *(f'LPT{i}' for i in range(1, 10))})


def nombre_del_pfd(nombre: str) -> str:
    """004:RF-118: el nombre con que se guarda en el espacio un ``.pfd`` subido, o ``UserError`` si no es un ``.pfd``.

    Se conserva el nombre del fichero (el guion reconoce con él la versión anterior, RF-101), sin carpetas ni
    caracteres que Windows o DIgSILENT no admiten.
    """
    ruta = Path(str(nombre or '').replace('\\', '/').split('/')[-1])
    if ruta.suffix.lower() != '.pfd':
        raise UserError(f'«{ruta.name or nombre}» no es un fichero .pfd de DIgSILENT.')
    base = nombre_seguro(ruta.stem, defecto='proyecto')
    if base.upper() in _RESERVADOS_WINDOWS:
        base = f'pfd_{base}'
    return f'{base}.pfd'


def pfd_resumen(informe: Mapping[str, Any]) -> dict:
    """004:RF-118: lo que la web enseña del diagnóstico de un ``.pfd``, sacado del JSON de la corrida.

    Los avisos van agrupados con sus veces (RF-117), los del fichero y los de cada proyecto; el detalle entero sigue
    en el JSON y en el informe de texto, que se descargan.
    """
    from collections import Counter

    proyectos = []
    todos: list[str] = list(informe.get('avisos') or [])
    for d in informe.get('proyectos') or []:
        red = d.get('red') or {}
        proyectos.append({
            'proyecto': d.get('proyecto'), 'caso_activo': d.get('caso_activo'),
            'casos': len(d.get('casos') or []), 'escenarios': len(d.get('escenarios') or []),
            'variaciones': len(d.get('variaciones') or []), 'redes': len(red.get('redes') or []),
            'alimentadores': sum(len(r.get('alimentadores') or []) for r in red.get('redes') or []),
            'exportacion_reducida': bool(d.get('exportacion_reducida')),
            'version_anterior': (d.get('version_anterior') or {}).get('proyecto')})
        todos += list(d.get('avisos') or [])
    veces = Counter(todos)
    return {'fichero': informe.get('fichero'), 'sha256': informe.get('sha256'), 'carpeta': informe.get('carpeta'),
            'modo': informe.get('modo'), 'codigo': informe.get('codigo'), 'proyectos': proyectos,
            'avisos': [{'aviso': a, 'veces': veces[a]} for a in dict.fromkeys(todos)], 'total_avisos': len(todos),
            'errores': list(informe.get('errores') or [])}


def pfd_importar(ws: Workspace, ctx: JobContext, ruta: Path, *, reimportar: bool = False,
                 expediente: Path | None = None) -> dict:
    """004:RF-118: importa un ``.pfd`` subido al espacio en la carpeta de DIgSILENT de su empresa y lo diagnostica.

    Es ``tools/pfd_diagnostico.py`` (RF-81 a RF-107), el mismo guion de la prueba del 20-11 (004 T30), lanzado desde
    la web en el carril de DIgSILENT. Un código distinto de 0 deja el trabajo fallido con su causa (086:RF-133).
    """
    pf_dir, interpreter = _require_pf()
    decision = destino_carpeta(ws)                                    # la carpeta de la empresa del espacio
    carpeta = decision.carpeta
    if decision.aviso:
        ctx.log(decision.aviso)
    token = uuid.uuid4().hex[:12]
    report = ws.out_dir / f'pfd_diagnostico_{token}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(interpreter), str(_script('pfd_diagnostico.py')), '--pfd', str(ruta), '--output-json', str(report)]
    if carpeta:
        cmd += ['--carpeta', carpeta]
    if reimportar:
        cmd.append('--reimportar')
    ctx.log(f'{ruta.name} → carpeta «{carpeta}» de DIgSILENT' + (' (proyecto nuevo)' if reimportar else ''))
    rc = ctx.run_process(cmd, env=pf_subprocess_env(pf_dir), cwd=str(project_root()))
    if rc == 3:
        raise sin_conexion_digsilent()
    try:
        informe = json.loads(report.read_text(encoding='utf-8')) if report.is_file() else {}
    except (OSError, ValueError):
        informe = {}
    exigir_guion(rc, {'error': '; '.join(informe.get('errores') or [])} if informe else {},
                 f'No se diagnosticó {ruta.name}')
    texto = report.with_suffix('.txt')
    return {'returncode': rc, 'report': report.name, 'informe_texto': texto.name if texto.is_file() else None,
            'resumen': pfd_resumen(informe),
            'vinculos': pfd_vinculos_del_expediente(ws, expediente, informe, ctx) if expediente else []}


def pfd_vinculos_del_expediente(ws: Workspace, carpeta: Path, informe: dict, ctx: JobContext | None = None) -> list[dict]:
    """004:RF-109, RF-110: el proyecto de cada ``.pfd`` vinculado con los ficheros de la carpeta de su expediente por su
    contenido, con la evidencia de cada vínculo.

    Auditoría D.3 (2026-11-24): ``adaptadores/pfd_vinculos.py`` existía con sus pruebas (T28), pero ningún flujo lo
    llamaba y la web nunca enseñaba los vínculos que pide la prueba real (T30). La carpeta la indica el operador al
    importar (el ``.pfd`` subido se guarda aparte, con otros ``.pfd``, y esa no es su expediente); un fichero que no se
    puede leer va aparte con su motivo, nunca vinculado por suposición.
    """
    from ...adaptadores.pfd_vinculos import nombres_del_diagnostico, vincular

    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return []
    try:
        sets = sorted(estructura_del_espacio(ws).sets)
    except Exception:  # noqa: BLE001 - sin estructura del espacio se vincula sin SET; no para el diagnóstico
        sets = []
    salida = []
    for diag in informe.get('proyectos') or ():
        resultado = vincular(nombres_del_diagnostico(diag, sets), carpeta)
        salida.append({'proyecto': diag.get('proyecto'), **resultado})
        if ctx is not None:
            ctx.log(f"Expediente de «{diag.get('proyecto')}»: {_cuenta(len(resultado['vinculos']), 'vínculo', 'vínculos')} "
                    f"por contenido; {_cuenta(len(resultado['sin_vinculo']), 'nombre', 'nombres')} sin fichero que los nombre.")
    return salida


#: 002:RF-5 (spec 111): ``guion_pf`` es el nombre público para los demás módulos. El privado se queda como alias: lo
#: llaman las funciones de este módulo y lo sustituyen las pruebas.
_guion_pf = guion_pf


# ------------------------------------------------------------------ escaneo (spec 028)
def _vinculo_para_leer(ws: Workspace, project: str) -> dict:
    """El vínculo del proyecto para leer su conversión: el del registro compartido, el del espacio o el de la carpeta de
    datos anterior (018:RF-1, RF-18). Un registro ilegible no da ninguno: aquí solo se lee, nunca se exige."""
    from ...adaptadores.powerfactory_binding import vinculo_guardado

    try:
        return vinculo_guardado(ws, project) or ws.pf_project_bindings.get(project) or {}
    except Exception:                                  # noqa: BLE001 - leer la geografía nunca bloquea
        return ws.pf_project_bindings.get(project) or {}


def _salidas_de_la_ejecucion(ws: Workspace, vinculo: Mapping[str, Any]) -> list[Path]:
    """017:RF-154: dónde está la salida de la ejecución con que se convirtió el proyecto, en orden de preferencia.

    Primero el propio espacio; después los demás espacios de la misma carpeta de datos y los de la carpeta del registro
    heredado (018:RF-18). El 2026-11-27 LL202 se había convertido en un espacio de output/web y el operador lo estudiaba
    desde otro de la carpeta de ejecución: el plan y el mapa no encontraban su geografía y la ubicación salía «—».
    """
    run = str(vinculo.get('source_run_id') or '').strip()
    if not run or '/' in run or '\\' in run or run in ('.', '..'):
        return []
    raices = [ws.root]
    compartido = getattr(ws, 'vinculos_compartidos', None)
    for registro in (compartido, vinculo.get('registro_heredado')):
        if registro:
            raices += sorted(p for p in Path(registro).parent.glob('*') if p.is_dir() and p != ws.root)
    vistas: set[str] = set()
    out = []
    for raiz in raices:
        carpeta = raiz / 'runs' / run / 'salida'
        clave = str(carpeta).lower()
        if clave not in vistas and carpeta.is_dir():
            vistas.add(clave)
            out.append(carpeta)
    return out


def _dgs_aceptados(ws: Workspace, project: str) -> list[Path]:
    """Los DGS con que se aceptó el proyecto: los de la ejecución fuente cuya huella es la del vínculo (028:RF-17); la
    ejecución se busca también en los demás espacios (017:RF-154)."""
    import hashlib

    vinculo = _vinculo_para_leer(ws, project)
    huellas = set((vinculo.get('dgs_sha256') or {}).values())
    if not huellas:
        return []
    for carpeta in _salidas_de_la_ejecucion(ws, vinculo):
        rutas = [ruta for ruta in sorted(carpeta.glob('*.dgs')) if hashlib.sha256(ruta.read_bytes()).hexdigest() in huellas]
        if rutas:
            return rutas
    return []


def _kva_del_dgs_del_proyecto(ws: Workspace, project: str) -> dict[str, float]:
    """095:RF-4: el kVA de cada SED en el DGS con que se aceptó el proyecto o, sin huella, en el de su conversión; vacío si
    no hay ninguno. LL203 (27-11) se calibró en un espacio sin su fuente cargada y el plan iba sin kVA de la fuente."""
    from ...adaptadores.validate import kva_de_sed_del_dgs

    rutas = _dgs_aceptados(ws, project.strip())
    if not rutas:
        try:
            rutas = [r for c in _salidas_de_la_ejecucion(ws, _vinculo_para_leer(ws, project.strip()))
                     for r in sorted(c.glob('*.dgs'))][:1]
        except (AttributeError, OSError, UserError):
            rutas = []
    out: dict[str, float] = {}
    for ruta in rutas:
        try:
            out.update(kva_de_sed_del_dgs(ruta))
        except OSError:
            continue
    return out


def _tramos_del_dgs_aceptado(ws: Workspace, project: str) -> set[str]:
    """Los tramos del DGS con que se aceptó el proyecto (028:RF-17). Sin vínculo o sin el fichero, ninguno (no se dice
    «nuevo»)."""
    from ...adaptadores.validate import tramos_del_dgs

    return {t for ruta in _dgs_aceptados(ws, project) for t in tramos_del_dgs(ruta)}


PREFIJO_OPERADOR = 'la transferencia del operador'


def marcar_la_del_operador(variantes, zona: Mapping[str, Any]) -> list:
    """098:RF-44: de las variantes por el enlace del operador, la que abre su mismo corte es «la transferencia del
    operador»; las demás son otros puntos de corte de la misma."""
    from dataclasses import replace

    cortes = set(zona.get('corte') or ())
    out = []
    for v in variantes:
        m = next((o for o in v.obras if o.get('clase') == 'maniobra'), {})
        if m.get('maniobra') in cortes:
            v = replace(v, nombre=f"{PREFIJO_OPERADOR} ({zona.get('desde')} a {zona.get('hacia')}, abriendo {m['maniobra']})")
        out.append(v)
    return out


def fila_de_la_transferencia_del_operador(tabla, zona: Mapping[str, Any]) -> dict:
    """098:RF-44: la fila propia del informe para la transferencia del operador: con ella y sin ella, si resuelve al que
    cede y si el que recibe queda en norma (lo mide con los dos, 098:RF-25), y si se eligió."""
    t = next((x for x in tabla or [] if str(x.get('nombre') or '').startswith(PREFIJO_OPERADOR)), None)
    sed = f"{zona.get('n_sed')} SED, {float(zona.get('kw') or 0):,.0f} kW"
    if t is None:
        texto = f"la transferencia del operador de {zona.get('desde')} a {zona.get('hacia')} ({sed}) no se pudo medir"
    else:
        cifras = '; '.join(f'{b} {u:.3f}' for b, u in (t.get('u_cargas') or {}).items() if u is not None)
        estado = ('se elige' if t.get('factible') and not str(t.get('motivo') or '').startswith(('cuesta', 'no hace'))
                  else 'no se elige: ' + str(t.get('motivo') or 'no cumple'))
        texto = (f"la transferencia del operador de {zona.get('desde')} a {zona.get('hacia')} ({sed}): "
                 + (f'con ella, {cifras}; ' if cifras else '')
                 + (f"mínima de media {t['u_min_mt']:.3f} p.u.; " if t.get('u_min_mt') is not None else '') + estado
                 + '; sin ella, la escalera sigue con el alimentador completo')
    return {'texto': texto, 'zona': dict(zona), 'medida': t is not None,
            'fila': {'numero': 1, 'nombre': texto, 'escalones': ['transferencia'], 'inversion': None,
                     'costo_anual': (t or {}).get('costo_anual'), 'fraccion': (t or {}).get('fraccion'),
                     'u_min_mt': (t or {}).get('u_min_mt'), 'u_cargas': (t or {}).get('u_cargas'),
                     'elegida': False, 'plazo': None}}


#: 098:RF-48: por proyecto, los elementos de la transferencia del operador deshecha en «Con proyecto» en este trabajo.
TRANSFERENCIA_DESHECHA: dict[str, list[str]] = {}


def _transferencias_como_alternativa(ws, ctx: JobContext, project: str, feeders: list[str],
                                     anio_casos: int | None) -> dict[str, dict]:
    """098:RF-44: las transferencias del operador entre los alimentadores marcados, deshechas en «Con proyecto» para que
    la escalera del que cede las mida como una alternativa más; por alimentador que cede, su zona. Sin la red de la
    fuente o sin transferencias, nada. Usuario (2026-11-07): «para obras se propone la transferencia de carga y se
    analiza si da solución a la mala calidad de producto en la cola de CA191»."""
    fuente = _red_de_la_fuente_para_obras(ws, project)
    if not (fuente.get('dgs_fuente') or fuente.get('tramos_dgs')):
        return {}
    try:
        _rc, inf, _rep = _guion_pf(ws, ctx, 'transferencia_operador_pf.py', {
            'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio_casos,
            'feeders': list(feeders), **fuente,
            'native_action_context': native_action_context(ws, project, list(feeders), 'obras')},
            nombre='transferencia_en_con', args=('--deshacer-en-con',), cancelable=False)
    except UserError:
        raise
    except Exception as exc:  # noqa: BLE001 - sin poder deshacerla, la escalera trabaja con la red como está
        ctx.log(f'No se pudo deshacer en «Con proyecto» la transferencia del operador: {exc} (098:RF-44).')
        return {}
    out = {}
    # 098:RF-48: lo que se deshizo (enlace y corte), para que aplicar una obra no lo vuelva a copiar desde «Sin proyecto».
    TRANSFERENCIA_DESHECHA[project.strip()] = sorted({str(n) for z in inf.get('zonas') or []
                                                      for n in list(z.get('enlace') or []) + list(z.get('corte') or [])})
    for z in inf.get('zonas') or []:
        out[str(z['desde'])] = z
        ctx.log(f"En «Con proyecto», la transferencia del operador de {z['desde']} a {z['hacia']} ({z['n_sed']} SED, "
                f"{float(z['kw']):,.0f} kW) es una alternativa más de la escalera de {z['desde']}: se mide con ella, sin "
                'ella y con otros puntos de corte; «Sin proyecto» no se toca (098:RF-44).')
    return out


def _red_de_la_fuente_para_obras(ws, project: str) -> dict[str, Any]:
    """098:RF-43: la red de la fuente, para reconocer en «Con proyecto» la transferencia del operador y mover su corte;
    sin ella (un espacio sin DGS aceptado), nada."""
    try:
        return _red_de_la_fuente_del_plan(ws, project.strip())
    except Exception:  # noqa: BLE001 - sin la fuente, los enlaces son los de siempre
        return {}


def _red_de_la_fuente_del_plan(ws: Workspace, project: str) -> dict[str, Any]:
    """098:RF-14: lo que el guion necesita para reconocer una transferencia del operador frente a la fuente.

    Las rutas del DGS aceptado (el guion compara con él cada rama por clase, nombre y barras: 098:RF-16), sus tramos y
    lo que deja abierto, y la fecha de la importación (la transferencia es de después: 098:RF-4). Sin DGS, nada: el
    guion no llama «nuevo» a ningún tramo y no toca la red.

    La fecha es la del sello del nombre del proyecto, el de la importación (``20261105-124711_CSG_…``), o la del DGS
    si no lo tiene. No ``accepted_at``: cambia al volver a verificar el vínculo (CA191_CHN192 daba 2026-11-07 por una
    aceptación del 2026-11-05)."""
    from ...adaptadores.carpeta_pf import SELLO
    from ...adaptadores.dgs import DGS_ENCODING
    from ...adaptadores.validate import tramos_del_dgs
    from ...dominio.transferencia_operador import maniobras_abiertas_del_dgs

    rutas = _dgs_aceptados(ws, project)
    if not rutas:
        return {}
    abiertos: dict[str, list[str]] = {}
    for ruta in rutas:
        with open(ruta, encoding=DGS_ENCODING, errors='replace') as f:
            for clase, nombres in maniobras_abiertas_del_dgs(f).items():
                abiertos[clase] = sorted(set(abiertos.get(clase, [])) | set(nombres))
    sello = SELLO.match(project)
    fecha = (f'{sello.group(1)[:4]}-{sello.group(1)[4:6]}-{sello.group(1)[6:8]}' if sello
             else time.strftime('%Y-%m-%d', time.localtime(min(r.stat().st_mtime for r in rutas))))
    return {'dgs_fuente': [str(r) for r in rutas], 'tramos_dgs': sorted({t for r in rutas for t in tramos_del_dgs(r)}),
            'abiertos_dgs': abiertos, 'fecha_importacion': fecha}


def _escanear_sin_bloquear(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                           anio: int | None) -> dict | None:
    """028:RF-16: antes de calibrar se escanea; si falla, se dice y se calibra igual."""
    try:
        return escanear_alimentadores(ws, ctx, project, feeders, anio)
    except (UserError, OSError, ValueError) as exc:
        ctx.log(f'Escaneo antes de calibrar no disponible: {exc}; se calibra igual (028:RF-16).')
        return None


def escanear_alimentadores(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                           anio: int | None = None) -> dict[str, Any]:
    """Lee en DIgSILENT, sin escribir, los generadores, bancos, variaciones y cargas cambiadas
    de los alimentadores (028:RF-1 a RF-10) y lo guarda en el espacio para la calibración."""
    from ...aplicacion.escaneo import resumen

    if not project.strip() or not feeders:
        raise UserError('Elija el proyecto y al menos un alimentador para escanear.')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': list(feeders),
            'anio_casos': anio,
            'ultima_calibracion': ws.calibraciones.get(clave_calibracion(project.strip(), anio)) or {},
            'tramos_dgs': [], **_red_de_la_fuente_del_plan(ws, project.strip())}       # 028:RF-17, 098:RF-14
    _rc, informe, _report = _guion_pf(ws, ctx, 'escanear_alimentador_pf.py', plan, nombre='escaneo',
                                      cancelable=False)
    if informe.get('error'):
        raise UserError(f"Escaneo de {project}: {informe['error']}")
    informe['resumen'] = resumen(informe)
    for f, r in informe['resumen'].items():
        ctx.log(f"Escaneo {f}: {_cuenta(r['generadores'], 'generador', 'generadores')} ({r['generadores_del_operador']} del operador), "
                f"{_cuenta(r['bancos'], 'banco', 'bancos')} ({r['bancos_de_calibracion']} de la calibración), "
                f"{_cuenta(r['cargas_cambiadas'], 'carga cambiada', 'cargas cambiadas')}")
    with ws.lock:
        ws.escaneo[project.strip()] = informe
        ws.save()
    return informe


def trasladar_operador(ws: Workspace, ctx: JobContext, project: str, cambios: Mapping[str, Any]) -> dict[str, Any]:
    """028:RF-49: lleva a «Sin proyecto» de ``project`` los bancos y los tramos que el operador cambió en otro proyecto de
    la misma red, en los mismos nodos y tramos. Pisco (2026-12-02): al reconvertir con un archivo más nuevo, los bancos
    de once alimentadores y los 2 cables en paralelo de la troncal de PA217 se perdían."""
    if not project.strip():
        raise UserError('Elija el proyecto al que llevar los cambios del operador.')
    if not (cambios.get('bancos') or cambios.get('tramos')):
        raise UserError('No hay bancos ni tramos del operador que trasladar.')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'cambios': dict(cambios)}
    _rc, informe, _report = _guion_pf(ws, ctx, 'trasladar_operador_pf.py', plan, nombre='traslado_operador',
                                      cancelable=False)
    if informe.get('error'):
        raise UserError(f"Traslado a {project}: {informe['error']}")
    t, b = informe.get('tramos') or {}, informe.get('bancos') or {}
    ctx.log(f"Cambios del operador en «Sin proyecto» de {project} ({informe.get('variacion')}): "
            f"{_cuenta(len(t.get('aplicado') or []), 'tramo', 'tramos')} y "
            f"{_cuenta(len(b.get('aplicado') or []), 'banco', 'bancos')} aplicados, "
            f"{len(t.get('ya_estaba') or []) + len(b.get('ya_estaba') or [])} ya estaban, "
            f"{len(t.get('no_encontrado') or []) + len(b.get('sin_barra') or [])} no están en este proyecto.")
    for aviso in informe.get('avisos') or []:
        ctx.log(f'  {aviso}')
    return informe


def _ejecucion_con_los_dgs(ws: Workspace, activa, grupos: Sequence[str]):
    """La ejecución más reciente del espacio con la misma fuente que ``activa`` que tiene el DGS de todos ``grupos``."""
    from .source_runs import load_source_run

    if all((activa.root / 'salida' / f'{g}.dgs').is_file() for g in grupos):
        return activa
    for carpeta in sorted((ws.root / 'runs').glob('*'), key=lambda p: p.name, reverse=True):
        if not all((carpeta / 'salida' / f'{g}.dgs').is_file() for g in grupos):
            continue
        try:
            otra = load_source_run(ws, carpeta.name)
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if otra is not None and (otra.mode, otra.fingerprint) == (activa.mode, activa.fingerprint):
            return otra
    return None


def actualizar_red(ws: Workspace, ctx: JobContext, project: str) -> dict[str, Any]:
    """022:RF-100 a RF-104: el proyecto ya importado toma la red de la conversión activa del espacio por diferencias,
    sin reconvertir, y dice qué alimentadores hay que rehacer.

    Usuario, 2026-12-03: «si el proyecto ya existe en DIgSILENT no se reconvierte: se integran solo los elementos nuevos
    o cambiados… los cambios manuales del operador y los casos nunca se pierden»; «si no había ninguna modificación…
    de algún alimentador del sistema, ya no se toca, se mantiene y continúa con el flujo que le falta… debe evitar hacer
    doble trabajo». Compara el DGS con que se convirtió el proyecto (el de su vínculo, en este espacio o en otro) con el
    de la ejecución activa, aplica lo distinto en la red base (``tools/actualizar_red_pf.py``, que salta lo que ya está)
    y, si el «Caso base» converge, el vínculo pasa a la fuente nueva: la calibración la acepta sin reconvertir.
    """
    import hashlib

    from ...adaptadores.powerfactory_binding import (
        PowerFactoryProjectBinding, ProjectBindingError, record_project_binding, vinculo_guardado,
    )
    from ...adaptadores.validate import parse_dgs
    from ...aplicacion.actualizacion_red import alimentadores_tocados, diferencias, frase_conteo

    project = str(project or '').strip()
    try:
        raw = vinculo_guardado(ws, project) or {}
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    if not raw:
        raise UserError(f'{project} no tiene vínculo con una conversión: no se sabe con qué archivo se hizo. '
                        'Conviértalo e impórtelo desde la web.')
    anterior = PowerFactoryProjectBinding.from_dict(raw)
    run = ws.active_run()
    if run is None:
        raise UserError('Cargue y convierta la fuente nueva antes de actualizar la red del proyecto.')
    if (run.mode, run.fingerprint) == (anterior.source_mode, anterior.source_fingerprint):
        ctx.log(f'{project} ya se hizo con la fuente activa: no hay nada que actualizar.')
        # 022:RF-107: lo que cambió en la última actualización sigue pendiente aunque la red ya esté al día. Pisco
        # (2026-12-03): la calibración se cortó tras actualizar y, al retomar, «al día» sin lista recalibraba los 22.
        ultima = _ultima_actualizacion(ws, project)
        faltan = [r for r in REPARACIONES_DE_LA_ACTUALIZACION if not ultima.get(r)]
        reparado: dict[str, Any] = {}
        if ultima.get('source_run_id') == anterior.source_run_id and faltan:
            # 022:RF-108: una actualización de antes de sincronizar el GPS dejó tramos con el trazado viejo (Pisco,
            # 2026-12-03: 8 SEC_1091_* y el «Caso base» sin verificar). 115:RF-4: y el alimentador nuevo dentro de una
            # red (PO101), sin cargas. El guion sin diferencias solo repara eso; una vez por reparación.
            carpeta_vinculo = _ejecucion_del_vinculo(ws, raw)
            for grupo in sorted(anterior.dgs_sha256):
                dgs = (carpeta_vinculo / 'salida' / f'{grupo}.dgs') if carpeta_vinculo is not None else None
                if dgs is None or not dgs.is_file():
                    continue
                rc, informe, _r = _guion_pf(ws, ctx, 'actualizar_red_pf.py', {
                    'project': project, 'folder': carpeta_de(ws, project), 'dgs': str(dgs), 'diferencias': {}},
                    nombre='actualizar_red', cancelable=False)
                if rc or informe.get('error'):
                    raise UserError(f"Trazado GPS de {project}: {informe.get('error') or f'código {rc}'}.")
                cambiado = informe.get('gps_actualizado') or {}
                ctx.log(f"  Trazado y punto del archivo: {len(cambiado.get('ElmLne') or [])} tramos y "
                        f"{len(cambiado.get('ElmTerm') or [])} barras al día (022:RF-108).")
                for clase, nombres in (informe.get('gps_actualizado') or {}).items():
                    reparado.setdefault('gps', {})[clase] = reparado.get('gps', {}).get(clase, 0) + len(nombres)
                reparado.setdefault('alimentadores_a_su_carpeta', []).extend(informe.get('alimentadores_a_su_carpeta') or [])
                for f, cosas in (informe.get('etiquetas_de_alimentador') or {}).items():
                    reparado.setdefault('etiquetas_de_alimentador', {})[f] = len(cosas)
                    ctx.log(f'  {len(cosas)} elementos pasan a {f} en su etiqueta de alimentador (022:RF-110).')
                if informe.get('alimentadores_a_su_carpeta'):
                    ctx.log(f"  Alimentadores llevados a su carpeta: {', '.join(informe['alimentadores_a_su_carpeta'])} "
                            '(115:RF-4).')
            ultima = {**ultima, **{r: True for r in REPARACIONES_DE_LA_ACTUALIZACION}}
            _guardar_ultima_actualizacion(ws, project, ultima)
        if ultima.get('source_run_id') == anterior.source_run_id and ultima.get('tocados'):
            ctx.log(f"  Siguen pendientes de la última actualización: {', '.join(ultima['tocados'])}.")
            return {'project': project, 'al_dia': True, 'tocados': ultima['tocados'],
                    'sin_cambios': ultima.get('sin_cambios') or [], 'pendientes_de_la_ultima': True,
                    'reparado': reparado}
        return {'project': project, 'al_dia': True, 'tocados': {}, 'sin_cambios': list(anterior.feeders),
                'reparado': reparado}
    if run.mode != anterior.source_mode:
        raise UserError(f'{project} es de una fuente {anterior.source_mode} y la activa es {run.mode}: una fuente por '
                        'vez; no se mezclan.')
    carpeta = _ejecucion_del_vinculo(ws, raw)
    if carpeta is None:
        raise UserError(f'No está en disco la ejecución {anterior.source_run_id} con que se convirtió {project}: sin su '
                        'DGS no hay con qué comparar.')
    grupos = sorted(anterior.dgs_sha256) or [project.rsplit('_CSG_', 1)[-1].split('_', 1)[-1]]
    # Cargar la fuente crea otra ejecución sin DGS (Pisco, 2026-12-03: la 033723 tras la 011341 que lo convirtió): el
    # archivo nuevo es el de la ejecución más reciente de la misma fuente (modo y huella) que tenga esa red convertida.
    run = _ejecucion_con_los_dgs(ws, run, grupos) or run
    salida_nueva = run.root / 'salida'
    resultado: dict[str, Any] = {'project': project, 'tocados': {}, 'sin_cambios': [], 'solo_demanda_del_archivo': {},
                                 'alimentadores_quitados': [], 'quitados_del_archivo': {}, 'sed_nuevas': [],
                                 'sed_quitadas': [], 'ya_estaban': {}, 'copiados': {}, 'informes': {}, 'avisos': []}
    huellas: dict[str, str] = {}
    for grupo in grupos:
        viejo, nuevo = carpeta / 'salida' / f'{grupo}.dgs', salida_nueva / f'{grupo}.dgs'
        if not nuevo.is_file():
            # La ejecución activa no convirtió esta red: no hay archivo nuevo que integrar y el proyecto sigue igual.
            ctx.log(f'La ejecución activa ({run.run_id}) no tiene {grupo}: {project} se queda como está.')
            return {**resultado, 'sin_conversion': True, 'sin_cambios': list(anterior.feeders)}
        if not viejo.is_file():
            raise UserError(f'Falta el DGS de {grupo} en la ejecución {anterior.source_run_id} con que se convirtió '
                            f'{project}: sin él no hay con qué comparar.')
        dv, dn = parse_dgs(viejo), parse_dgs(nuevo)
        dif = diferencias(dv, dn)
        tocados = alimentadores_tocados(dv, dn, dif)
        ctx.log(f"{grupo}: {dif.resumen()}.")
        ctx.log(f"  Cambian {len(tocados['tocados'])} alimentadores ({', '.join(tocados['tocados']) or 'ninguno'}); "
                f"se conservan {len(tocados['sin_cambios'])} tal como están (022:RF-104).")
        # 022:RF-105: lo que trae el archivo nuevo, alimentador por alimentador, en las palabras del operador.
        for f, ficha in {**tocados['tocados'], **tocados['quitados_del_archivo']}.items():
            ctx.log(f"    {f}: {frase_conteo(ficha['conteo'])}")
        if tocados['sed_nuevas']:
            ctx.log(f"  SED nuevas en el archivo: {', '.join(tocados['sed_nuevas'])}")
        if tocados['sed_quitadas']:
            ctx.log(f"  SED que el archivo ya no trae: {', '.join(tocados['sed_quitadas'])}")
        resultado['sed_nuevas'] += tocados['sed_nuevas']
        resultado['sed_quitadas'] += tocados['sed_quitadas']
        resultado['quitados_del_archivo'].update(tocados['quitados_del_archivo'])
        resultado['tocados'].update(tocados['tocados'])
        resultado['sin_cambios'] += tocados['sin_cambios']
        resultado['solo_demanda_del_archivo'].update(tocados['solo_demanda_del_archivo'])
        resultado['alimentadores_quitados'] += tocados['alimentadores_quitados']
        if tocados['alimentadores_quitados']:
            ctx.log(f"  El archivo nuevo ya no trae {', '.join(tocados['alimentadores_quitados'])}: quedan en el "
                    'proyecto, sin borrar, y no se recalibran.')
        if not dif.vacio():
            plan = {'project': project, 'folder': carpeta_de(ws, project), 'dgs': str(nuevo),
                    'diferencias': dif.a_dict()}
            rc, informe, _report = _guion_pf(ws, ctx, 'actualizar_red_pf.py', plan, nombre='actualizar_red',
                                             cancelable=False)
            resultado['informes'][grupo] = informe
            if rc or informe.get('error'):
                raise UserError(f"Actualización de {project}: {informe.get('error') or f'código {rc}'}. El vínculo "
                                'sigue con la fuente anterior.')
            for aviso in informe.get('avisos') or []:
                ctx.log(f'  {aviso}')
            # 022:RF-105: lo que ya estaba en DIgSILENT (un parche anterior o el operador) frente a lo copiado ahora;
            # en Pisco (2026-12-03) las 7 SED y los 18 tramos del archivo del 23-10 ya estaban y no se duplicaron.
            for clave in ('ya_estaban', 'copiados'):
                for clase, nombres in (informe.get(clave) or {}).items():
                    resultado[clave][clase] = resultado[clave].get(clase, 0) + len(nombres)
            copiados = frase_conteo({'nuevo': resultado['copiados']}) if resultado['copiados'] else 'nada'
            ya = frase_conteo({'nuevo': resultado['ya_estaban']}) if resultado['ya_estaban'] else 'nada'
            ctx.log(f'  En DIgSILENT se copia {copiados}; ya estaba {ya}, que no se duplica.')
            if not (informe.get('flujo_caso_base') or {}).get('converged'):
                raise UserError(f'Tras actualizar {project}, el flujo del «Caso base» no converge: el vínculo sigue con '
                                'la fuente anterior. Revise los avisos del informe.')
        huellas[grupo] = hashlib.sha256(nuevo.read_bytes()).hexdigest()
    nuevos_alimentadores = [f for f in resultado['tocados'] if f not in anterior.feeders]
    binding = PowerFactoryProjectBinding(
        project=anterior.project, folder=anterior.folder, source_run_id=run.run_id, source_mode=run.mode,
        source_fingerprint=run.fingerprint, feeders=tuple(anterior.feeders) + tuple(nuevos_alimentadores),
        dgs_sha256=huellas, native_inventory_sha256=anterior.native_inventory_sha256,
        native_reread=dict(anterior.native_reread), origen=anterior.origen)
    try:
        record_project_binding(ws, binding)
    except ProjectBindingError as exc:
        raise UserError(str(exc)) from exc
    with ws.lock:
        for grupo in grupos:
            ws.pf_projects[grupo] = project
        ws.save()
    ctx.log(f'{project} queda vinculado a la ejecución {run.run_id}; se rehacen solo '
            f"{', '.join(resultado['tocados']) or 'ninguno'} (022:RF-103, RF-104).")
    resultado['sin_cambios'] = sorted(set(resultado['sin_cambios']))
    _guardar_ultima_actualizacion(ws, project, {'source_run_id': run.run_id, 'tocados': resultado['tocados'],
                                                'sin_cambios': resultado['sin_cambios'], 'fecha': time.time(),
                                                **{r: True for r in REPARACIONES_DE_LA_ACTUALIZACION}})
    return resultado


#: Lo que el guion de la actualización repara también en un proyecto que ya está al día, cada cosa una vez: el
#: trazado del archivo (022:RF-108), los alimentadores fuera de su carpeta (115:RF-4) y la etiqueta del alimentador de
#: cada elemento (022:RF-110).
REPARACIONES_DE_LA_ACTUALIZACION = ('gps_del_archivo', 'alimentadores_en_carpeta', 'etiquetas_de_alimentador')


def _ruta_ultima_actualizacion(ws: Workspace, project: str) -> Path:
    return Path(ws.root) / 'actualizaciones_red' / f'{nombre_seguro(project)}.json'


def _ultima_actualizacion(ws: Workspace, project: str) -> dict[str, Any]:
    """022:RF-107: lo que dejó la última actualización por diferencias de ``project``; vacío si no hay o no se lee."""
    try:
        return json.loads(_ruta_ultima_actualizacion(ws, project).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _guardar_ultima_actualizacion(ws: Workspace, project: str, datos: dict[str, Any]) -> None:
    ruta = _ruta_ultima_actualizacion(ws, project)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, datos)


# ------------------------------------------------------------------ obras (RF-95)
def obra_anadir(ws: Workspace, datos: dict) -> dict:
    """Valida una obra del formulario y la guarda en el espacio hasta aplicarla (RF-70, RF-95)."""
    from ...aplicacion.obras_pf import ObrasError, validar_obra

    try:
        obra = validar_obra(datos)
    except ObrasError as exc:
        raise UserError(str(exc)) from exc
    fila = {'id': uuid.uuid4().hex[:10], **obra.a_dict()}
    with ws.lock:
        ws.obras.append(fila)
        ws.save()
    return fila


def obra_quitar(ws: Workspace, obra_id: str) -> None:
    with ws.lock:
        quedan = [o for o in ws.obras if o['id'] != obra_id]
        if len(quedan) == len(ws.obras):
            raise UserError('Esa obra ya no está en el espacio.')
        ws.obras = quedan
        ws.save()


def obras_bibliotecas(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                      otro_proyecto: str = '', clases: list[str] | None = None,
                      secciones_nuevas: list[str] | None = None, crear_reguladores: bool = False) -> dict:
    """Alimentadores y tipos de las tres bibliotecas para el formulario (RF-88 a RF-94).

    La lectura queda en el espacio para no volver a abrir DIgSILENT al cambiar de obra.
    """
    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    action_context = native_action_context(ws, project, feeders, 'obras_bibliotecas')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project),
            'feeders': action_context['feeders'],
            'clases': list(clases or []), 'otro_proyecto': otro_proyecto.strip(),
            'native_action_context': action_context,
            **({'secciones_nuevas': secciones_nuevas} if secciones_nuevas else {}),   # 042:RF-30, RF-40
            **({'crear_reguladores': True} if crear_reguladores else {})}             # 042:RF-34
    ctx.log(f'Proyecto de DIgSILENT: {plan["project"]}  ·  leer bibliotecas de tipos')
    rc, informe, report = _guion_pf(ws, ctx, 'obras_pf.py', plan, nombre='obras_bibliotecas',
                                    args=('--bibliotecas',), cancelable=False)
    if informe.get('error'):
        raise UserError(informe['error'])
    with ws.lock:
        ws.pf_bibliotecas = {**informe, 'project': plan['project']}
    return {'returncode': rc, 'report': report.name, 'informe': informe}


def _curva_del_anio(ws: Workspace, ctx: JobContext, anio: int, medidores: dict[str, str],
                    avisos: list[str] | None = None) -> dict:
    """``{alimentador: [(instante, kW), …]}`` de la medición de cabecera del año (025:RF-51).

    Con sus propios libros del año, sin tocar la máxima que el operador buscó en la web. Con ``avisos``, lo que no
    tiene curva se dice y se sigue con el resto (042:RF-42); sin ellos, es un error.
    """
    from ...aplicacion.demanda_medida import DemandaError, maximas

    try:
        libros = _libros_de_cabecera(ws, str(anio))
        res = maximas(libros, list(medidores.items()), alias=demanda_alias(), periodo=str(anio),
                      cancelado=ctx.cancel.is_set, correcciones=correcciones_vigentes(ws, 'correcciones_cabecera'))   # 039:RF-26
    except (DemandaError, UserError, OSError) as exc:
        if avisos is None:
            raise UserError(str(exc)) from exc
        avisos.append(f'Sin curva de cabecera de {anio}: {exc}.')
        return {}
    por_medidor = {r.medidor: r for r in res}
    out = {}
    for f, medidor in medidores.items():
        r = por_medidor.get(medidor)
        if r is None or r.error or not r.curva:
            texto = (f'{f}: el medidor {medidor} no tiene curva de {anio} en la cabecera'
                     + (f': {r.error}' if r is not None and r.error else ''))
            if avisos is None:
                raise UserError(texto)
            avisos.append(f'{texto}; se evalúa a su demanda calibrada.')
            continue
        out[f] = [(t, kw) for t, kw, *_ in r.curva if kw is not None]
    return out


def _valle_del_proyecto(ws: Workspace, ctx: JobContext, anio: int, feeders: list[str], objetivos: dict,
                        perfil: dict, con_central: list[str]) -> dict:
    """Los puntos de valle del proyecto, de su medición (073:RF-1 a RF-12).

    Todos los alimentadores marcados, sumados en el mismo instante: se calibran juntos
    (028:RF-28) y juntos pasan por el valle. Nada se bloquea por esto: sin valle, el motivo (RF-24).
    """
    from ...aplicacion import valle as vl

    def sin_medir(motivo: str) -> dict:
        ctx.log(f'Valle sin comprobar: {motivo} (073:RF-24).')
        return vl.puntos_de_valle(vl.Valle(alcance='alimentador', motivo=motivo), {})

    # 073:RF-12, T9: con central, el valle sale de la demanda (cabecera más central, 021:RF-47) si el
    # perfil declara sus medidores; sin ellos la cabecera no es la demanda y queda sin comprobar.
    from ...aplicacion.demanda_medida import clave_codigo
    from ...dominio.perfil_empresa import PerfilError, centrales_termicas
    try:
        declaradas = centrales_termicas(perfil)
    except PerfilError:
        declaradas = {}
    centrales = {f: next((c for a, c in declaradas.items() if clave_codigo(a) == clave_codigo(f)), None)
                 for f in con_central}
    sin_medidores = [f for f, c in centrales.items() if c is None]
    if sin_medidores:
        return sin_medir(f"{', '.join(sin_medidores)} con central sin sus medidores en el perfil: su cabecera "
                         'no es su demanda (073:RF-12)')
    try:
        ajustes = vl.ajustes_de(perfil)
        libros = _libros_de_cabecera(ws, str(anio))
        pares = [(f, str(objetivos[f]['medidor'])) for f in feeders]
        pares += [(f'Central {f}', c[k]) for f, c in centrales.items() if c for k in vl.MEDIDORES_CENTRAL]
        curvas, avisos = vl.curvas_medidas(libros, pares, alias=demanda_alias(), cancelado=ctx.cancel.is_set)
    except Exception as exc:  # noqa: BLE001 - el valle no bloquea la escalera (073:RF-24); el motivo se dice
        return sin_medir(str(exc))
    for f, c in centrales.items():
        if c is None:
            continue
        cabecera = str(objetivos[f]['medidor'])
        demanda, motivo = vl.curva_con_central(curvas, cabecera, c)
        if motivo:
            return sin_medir(f'{f}: {motivo} (073:RF-12)')
        de_la_central = {clave_codigo(c[k]) for k in vl.MEDIDORES_CENTRAL}
        curvas = {m: v for m, v in curvas.items()
                  if clave_codigo(m) not in de_la_central and clave_codigo(m) != clave_codigo(cabecera)}
        curvas[cabecera] = demanda
        # La medida en valle escala las cargas y no toca el generador: se dice para no leerla como la
        # generación de ese instante.
        avisos.append(f'{f}: el valle sale de su demanda, cabecera más central, no de su cabecera; al medirlo, '
                      'la central sigue como en su calibración.')
    maximas_de = {str(objetivos[f]['medidor']): {'alimentador': f, 'kw': objetivos[f].get('kw'),
                                                 'kvar': objetivos[f].get('kvar')} for f in feeders}
    valle = vl.valle_de_alcance('alimentador', curvas, ajustes, str(anio))
    puntos = vl.puntos_de_valle(valle, maximas_de)
    puntos['avisos'] = [*avisos, *puntos['avisos']]
    if puntos['puntos']:
        for x in puntos['ventanas']:
            ctx.log(f"Valle de {x['anio']}: del {x['inicio']} al {x['fin']}, {x['duracion_dias']} días, "
                    f"{x['kwh_dia_dentro']:,.0f} kWh/día dentro y {x['kwh_dia_fuera']:,.0f} fuera (073:RF-36).")
        ctx.log('Punto para el flujo: ' + '; '.join(f"{x['etiqueta']}, {x['fecha']}" for x in puntos['puntos'])
                + ' (073:RF-1).')
    else:
        ctx.log(f"Valle sin comprobar: {puntos['motivo']} (073:RF-24).")
    return puntos


def _ruta_valle_de_obras(ws: Workspace) -> Path:
    return ws.out_dir / 'valle_de_obras.json'


def _guardar_valle_de_la_obra(ws: Workspace, project: str, alimentador: str, fila: dict) -> None:
    """Lo medido en valle de la variante aplicada, para el informe que se pida después (073:RF-32)."""
    ruta = _ruta_valle_de_obras(ws)
    datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    campos = ('valle', 'valle_motivos', 'valle_u_max', 'valle_nodo', 'valle_fecha', 'valle_sin_comprobar',
              'valle_casos')
    datos.setdefault(project.strip(), {})[alimentador] = {k: fila.get(k) for k in campos}
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, datos)


def _tasa_del_alimentador(ws: Workspace, ctx: JobContext, project: str, f: str, avisos: list[str]) -> float | None:
    """042:RF-73: la medida en la cabecera; lo que no se pueda leer se dice y no bloquea: se usa el factor."""
    try:
        return ((_crecimiento_de_la_cabecera(ws, ctx, project, [f], avisos, todos=True) or {}).get(f) or {}).get('tasa')
    except (UserError, KeyError, TypeError, ValueError, OSError) as exc:
        avisos.append(f'{f}: tasa de crecimiento sin leer: {exc}; el alcance se mide con el factor.')
        return None


def _barras_de(fuera: dict | None, clase: str) -> list[str]:
    """Las de esa clase de :func:`informes.clasificar_bajo_limite`, de la más baja a la menos (042:RF-64, RF-68)."""
    return [str(x['barra']) for x in sorted((fuera or {}).get(clase) or [], key=lambda x: (x['u'], x['barra']))]


def _ruta_alternativas_escalera(ws: Workspace) -> Path:
    return ws.out_dir / 'alternativas_escalera.json'


def _guardar_alternativas_escalera(ws: Workspace, project: str, alimentador: str, alternativas: list) -> None:
    """Para el informe que se pida después: el informe se arma con lo guardado al correr (042:RF-58)."""
    ruta = _ruta_alternativas_escalera(ws)
    datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    datos.setdefault(project.strip(), {})[alimentador] = alternativas
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, datos)


def alternativas_de_la_escalera(ws: Workspace, project: str | None, feeders=None) -> dict[str, list]:
    """Las alternativas guardadas por alimentador, de todos o de ``feeders`` (042:RF-58)."""
    ruta = _ruta_alternativas_escalera(ws)
    if not project or not ruta.is_file():
        return {}
    guardadas = json.loads(ruta.read_text(encoding='utf-8')).get(project.strip()) or {}
    return {f: a for f, a in guardadas.items() if feeders is None or f in feeders}


def valle_de_la_obra(ws: Workspace, project: str | None, alimentador: str) -> dict | None:
    """Lo guardado por :func:`_guardar_valle_de_la_obra`, o ``None`` si esa obra no pasó por aquí."""
    ruta = _ruta_valle_de_obras(ws)
    if not project or not ruta.is_file():
        return None
    return (json.loads(ruta.read_text(encoding='utf-8')).get(project.strip()) or {}).get(alimentador)


def hasta_la_red_existente(camino: list, existen: set) -> list:
    """042:RF-115: el camino de una carga nueva sin sus tramos propios: hasta la última barra de la red existente.

    La obra se lee y se graba con las cargas nuevas apartadas; el camino se calcula con ellas y acababa en la línea de
    enlace de la carga (``LNE_<SED>``), que entonces no existe. LL202 (27-11): toda sección y terna «hasta LNE_SEN0001»
    fallaba con «El tramo 'LNE_SEN0001' no es del alimentador LL202» y la evaluación no midió ninguna. Se corta mientras
    el último tramo acabe en una barra que no existe sin las cargas nuevas o sea la línea de enlace de una carga nueva.
    """
    import re

    # La mitad «(n)» de un tramo partido por la carga es red existente: la obra la trata como el tramo entero (CA191).
    partida = re.compile(r'\(\d+\)$')
    out = list(camino)
    while out:
        nombre = str(out[-1].get('nombre') or '')
        if not (nombre.startswith('LNE_') or (str(out[-1].get('hasta') or '') not in existen
                                              and not partida.search(nombre))):
            break
        out.pop()
    return out


def _carga_para_escalera(barra: str, existen: set, datos: dict) -> dict:
    """La carga como la ve la escalera: su barra, si existe sin las cargas nuevas, y su tramo.

    063:RF-25: si la barra la crea su propia variación, el banco va en la barra existente del
    tramo de la troncal que partió (``banco_en`` de la lectura), la de aguas arriba.
    """
    indice = (datos.get('indices') or {}).get(barra)
    camino = (datos.get('caminos') or {}).get(barra) or []                # 063:RF-32
    if barra not in existen:
        camino = hasta_la_red_existente(camino, existen)                   # 042:RF-115
    otra = (datos.get('banco_en') or {}).get(barra)
    # 042:RF-122: si la barra existe pero no es trifásica, el guion da en ``banco_en`` la trifásica de aguas arriba.
    if barra in existen and not otra:
        return {'barra': barra, 'existe': True, 'indice_troncal': indice, 'camino': camino}
    if otra:
        return {'barra': otra, 'existe': True, 'indice_troncal': indice, 'barra_carga': barra,
                'camino': camino}
    return {'barra': barra, 'existe': False, 'indice_troncal': indice, 'camino': camino}


def _fichero_base(memo: dict | None, comun: dict) -> dict:
    """087:RF-28: dónde guarda esta combinación de alimentadores y cargas apartadas sus sorteos base, durante el trabajo."""
    carpeta = (memo or {}).get('dir_base')
    if not carpeta:
        return {}
    clave = json.dumps([comun.get('feeders'), comun.get('apartar_cargas_de'), comun.get('apartar_variaciones'),
                        comun.get('anio_casos')], sort_keys=True, default=str)
    return {'base_sin_fichero': str(Path(carpeta) / (hashlib.sha256(clave.encode('utf-8')).hexdigest()[:24] + '.json'))}


def _previas_con_oraculo(ws: Workspace, ctx: JobContext, comun: dict, f: str, vs: list, objetivo: Sequence[str],
                         tipos, p) -> list:
    """087:RF-48: de las variantes de la obra del déficit previo, solo las que el oráculo da por buenas y una tanda de las
    más cercanas; las que no sabe calcular (el paso a 22,9 kV, RF-41), todas.

    Pisco (2026-11-04): la de las 80 barras bajas de PA297 medía en DIgSILENT sus 55 variantes una a una, a 46 s cada
    una, y las 22 primeras (bancos y regulador) se quedaban en 0,935 a 0,942 p.u. El grafo se lee de nuevo aquí: el de
    la selección es de antes de aplicar la obra de la carga, y el déficit se mide con ella puesta.
    """
    from ...adaptadores import optimizacion_oraculo as oo
    from .jobs import JobCancelled

    try:
        rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
            **comun, 'feeders': [f], 'barras': {f: []}, 'tension_min_pu': p.tension_min_pu,
            'cargabilidad_max_pct': p.cargabilidad_max_pct, 'migrar_a_kv': p.migrar_a_kv, 'nuevas': []},
            nombre='oraculo_previo', args=('--oraculo-datos',))
        if rc or not datos.get('grafo'):
            raise RuntimeError('no se pudo leer el grafo de «Con proyecto»')
        ora = oo.Oraculo(datos['grafo'], [], tipos={str(t.get('nombre')): t.get('datos') or {} for t in tipos})
        # 094:RF-19: los bancos solo salen del escalón de la escalera (042:RF-128, 073:RF-42); la variante del perfil ya
        # no entra en la selección de obras.
        lo = p.tension_min_pu - p.tolerancia_pu
        evaluadas = []
        for v in vs:
            if not oo.modelable(v):
                continue
            m = ora.medir(v.obras, 0)
            u = [m.u.get(str(b)) for b in objetivo] if m.converge else []
            peor = min((x for x in u if x is not None), default=0.0)
            evaluadas.append((v, bool(u) and all(x is not None and x >= lo for x in u), peor))
    except JobCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - sin oráculo mide DIgSILENT, como en 087:RF-4
        ctx.log(f'{f}, déficit previo: el oráculo no puede ({exc}): se miden en DIgSILENT las {len(vs)} variantes (087:RF-4).')
        return vs
    buenas = [v for v, ok, _u in evaluadas if ok]
    cercanas = [v for v, _ok, _u in sorted((e for e in evaluadas if not e[1]), key=lambda e: -e[2])][:TANDA_DIGSILENT]
    sin_oraculo = [v for v in vs if not oo.modelable(v)]
    elegidas = {id(v) for v in buenas + cercanas + sin_oraculo}
    filtradas = [v for v in vs if id(v) in elegidas]                     # en el orden de la escalera
    ctx.log(f'{f}, déficit previo: el oráculo da {len(buenas)} de {len(evaluadas)} por buenas; DIgSILENT mide '
            f'{len(filtradas)} de {len(vs)} (con {len(sin_oraculo)} que el oráculo no calcula) (087:RF-48).')
    return filtradas


def _variantes_de_traspaso(ws: Workspace, ctx: JobContext, comun: dict, f: str, d: Mapping[str, Any],
                           barras: Sequence[str], kv: float, tipos, p,
                           objetivos: Mapping[str, Any] | None = None,
                           con_enlaces: bool = True) -> tuple[list, list[str], list[str]]:
    """087:RF-31 a RF-33: las variantes de transferir y trasladar de ``f`` y los vecinos que hay que medir con él.

    Los nodos salen de la troncal y del camino de su carga mayor; los vecinos y su margen, de DIgSILENT
    (``obras_pf.py --vecinos``), una sola lectura para los dos nodos. 098:RF-21: con ``con_enlaces``, antes que ningún
    enlace nuevo, las transferencias por los enlaces que ya existen; sin ``con_enlaces``, porque el oráculo ya las juzgó
    y DIgSILENT las confirmó o descartó, no se repiten (098:RF-26).
    """
    from ...aplicacion import obras_integrales as oi

    avisos: list[str] = []
    por_enlace: list = []
    if con_enlaces:
        por_enlace, av_e = oi.variantes_por_enlace(f, d.get('enlaces') or [], p)
        avisos += av_e
        if por_enlace:
            ctx.log(f'{f}: {_cuenta(len(por_enlace), "transferencia", "transferencias")} por enlaces que ya existen, antes que un enlace nuevo '
                    '(098:RF-21).')
    caminos = d.get('caminos') or {}
    barra = next((b for b in barras if caminos.get(b)), None)
    if barra is None:
        vecinos_e = sorted({o['vecino'] for v in por_enlace for o in v.obras if o.get('vecino')})
        return por_enlace, vecinos_e, avisos + [f'{f}: sin el camino de su carga nueva no se sabe qué transferir ni '
                                                'trasladar con un enlace nuevo.']
    troncal = {str(t.get('nombre')) for t in d.get('troncal') or []}
    de = oi.nodos_de_traspaso(caminos[barra], troncal, barra, p)
    nodos = list(dict.fromkeys(list(de['transferencia']) + ([de['traslado']] if de['traslado'] else [])))  # 087:RF-52
    rc, leidos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {**comun, 'feeders': [f], 'nodos': {f: nodos}},
                                 nombre='vecinos', args=('--vecinos',))
    avisos += list(leidos.get('avisos') or [])
    if rc or leidos.get('error'):
        vecinos_e = sorted({o['vecino'] for v in por_enlace for o in v.obras if o.get('vecino')})
        return por_enlace, vecinos_e, avisos + [f"{f}: no se leyeron sus vecinos ({leidos.get('error') or rc})."]
    vecinos = (leidos.get('vecinos') or {}).get(f) or {}
    if objetivos is not None:
        # 087:RF-53: solo un vecino que opera, con demanda medida en su calibración. Pisco (2026-11-04): SC215 «ya no
        # opera» (sin calibración, 1,000 p.u. y 0,3 % de carga) y, por tener todo el margen, era el único propuesto.
        operan = {str(g) for g, o in objetivos.items() if float((o or {}).get('kw') or 0.0) > 0.0}
        fuera = sorted({x['alimentador'] for filas in vecinos.values() for x in filas if x['alimentador'] not in operan})
        vecinos = {n: [x for x in filas if x['alimentador'] in operan] for n, filas in vecinos.items()}
        if fuera:
            avisos.append(f"{f}: no se proponen como vecinos {', '.join(fuera)}: sin demanda medida en su calibración, no "
                          'operan.')
    vs, av = oi.variantes(f, kv, caminos[barra], troncal, barra, vecinos, tipos, p)
    vs = por_enlace + vs                                                          # 098:RF-21: los existentes primero
    vecinos = sorted({o['alimentador'] for v in vs for o in v.obras if o.get('clase') == 'enlace'}
                     | {o['vecino'] for v in vs for o in v.obras if o.get('clase') == 'maniobra'})
    if vs:
        ctx.log(f"{f}: se prueban {_cuenta(len(vs), 'variante', 'variantes')} de transferencia y traslado con "
                f"{', '.join(vecinos)} (087:RF-31, 098:RF-21).")
    return vs, vecinos, avisos + av


def _huella_de_la_medida(plan_ev: Mapping[str, Any]) -> str | None:
    """098:RF-32: lo que hace que dos medidas de una variante sean la misma: la red y las variaciones activas de «Con
    proyecto» (cargas nuevas y obras aplicadas), las cargas apartadas, las barras, los sorteos, el valle y los
    parámetros. Sin el estado de «Con proyecto» no se puede comprobar: ``None``."""
    import hashlib

    # 098:RF-32 (P1): con el contenido de la red (``huella_red`` de ``datos_escalera``), no solo los nombres de las
    # variaciones activas; sin él no se sabe si es la misma red.
    if plan_ev.get('estado_con_proyecto') is None or not plan_ev.get('huella_red'):
        return None
    claves = ('project', 'anio_casos', 'feeders', 'estado_con_proyecto', 'huella_red', 'apartar_cargas_de',
              'apartar_variaciones',
              'barras_cargas', 'cargas_sed', 'sorteos', 'parametros', 'valle', 'horizonte', 'alternativas', 'basta_una',
              'aplicando_elegida', 'costo_por_kw_perdido')
    datos = json.dumps({k: plan_ev.get(k) for k in claves}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(datos.encode('utf-8')).hexdigest()


def _medir_la_vieja(ws, ctx: JobContext, f: str, vieja: Mapping[str, Any], plan_ev: Mapping[str, Any], vs, costos,
                    p, factor_perdidas, memo) -> dict:
    """098:RF-36: la pila de obras que aplicó la escalera, medida como una variante con la red sin ella (está apartada en
    ``plan_ev``), con el costo de toda la pila. Lo ya medido con la misma huella se reutiliza (RF-32); lo dudoso no."""
    from ...aplicacion import escalera_optima as eo

    nombre = str(vieja.get('nombre') or ', '.join(vieja.get('variaciones') or []))
    igual = next((v for v in vs if v.nombre == vieja.get('nombre')), None)
    cantidades = vieja.get('cantidades') or (dict(igual.cantidades) if igual is not None else None)
    escalones = tuple(vieja.get('escalones') or (igual.escalones if igual is not None else ()))
    v_obj, sin_costo, costo_base = None, None, None
    if cantidades is not None:
        v_obj = eo.Variante(f'obra aplicada: {nombre}', escalones, [dict(o) for o in vieja.get('obras') or []],
                            dict(cantidades))
        try:
            costo_base = eo.costo(v_obj, costos, p, perdidas_kw=0.0, factor_perdidas=factor_perdidas)['costo_anual']
        except eo.EscaleraError as exc:
            sin_costo = str(exc)
    else:
        sin_costo = 'sin sus cantidades guardadas ni una variante igual'
    entrada = {'nombre': f'obra aplicada: {nombre}', 'obras': [dict(o) for o in vieja.get('obras') or []],
               'costo_base': costo_base, 'escalones': list(escalones)}
    plan_v = {k: x for k, x in plan_ev.items() if k not in ('alternativas', 'horizonte', 'ya_medidas', 'basta_una')}
    plan_v['variantes'] = [entrada]
    ya, nuevas = _medidas_ya_hechas(ctx, f, plan_v, memo)
    x = ya.get(entrada['nombre'])
    if nuevas:
        _rc, ev_v, _rep = _guion_pf(ws, ctx, 'obras_pf.py', plan_v, nombre='escalera_evaluar_vieja', args=('--evaluar',))
        if not ev_v.get('error'):
            _guardar_medidas(plan_v, ev_v, memo)
        x = next(iter(ev_v.get('variantes') or []), None)
    costo = None
    if v_obj is not None and x and costo_base is not None:
        try:
            costo = eo.costo(v_obj, costos, p, perdidas_kw=x.get('perdidas_kw'), factor_perdidas=factor_perdidas)
        except eo.EscaleraError as exc:
            sin_costo = str(exc)
    return _fila_de_la_vieja(x, nombre, costo, p, sin_costo)


def _huella_de_la_eleccion(plan_ev: Mapping[str, Any], costos: Mapping[str, Any]) -> str | None:
    """098:RF-36: lo que hace que la elección de un alimentador siga valiendo: la red como se mide (sin la obra que se
    compara), las barras de sus cargas nuevas, los sorteos, el valle, el horizonte, los parámetros y los costos unitarios.
    Sin la huella de la red, ``None``: se mide de nuevo."""
    import hashlib

    if not plan_ev.get('huella_red'):
        return None
    claves = ('project', 'anio_casos', 'huella_red', 'barras_cargas', 'sorteos', 'parametros', 'valle', 'horizonte',
              'alternativas', 'tipo_cambio', 'revision_codigo', 'costo_por_kw_perdido', 'factor_perdidas')
    datos = json.dumps({**{k: plan_ev.get(k) for k in claves}, 'costos': costos}, sort_keys=True, ensure_ascii=False,
                       default=str)
    return hashlib.sha256(datos.encode('utf-8')).hexdigest()


def _clave_variante(huella: str, v: Mapping[str, Any]) -> str:
    return huella + '|' + json.dumps({'nombre': v.get('nombre'), 'obras': v.get('obras')}, sort_keys=True,
                                     ensure_ascii=False, default=str)


def _medida_segura(x: Mapping[str, Any]) -> str | None:
    """098:RF-32: por qué una medida guardada no se reutiliza (sospechosa o incompleta), o ``None`` si se puede."""
    if x.get('error') or x.get('no_aplicada'):
        return 'su medida tuvo un error o no se aplicó'
    if x.get('maxima') and x.get('fraccion') is None:
        return 'cumple con la máxima y faltan sus sorteos'
    if not x.get('u_cargas'):
        return 'sin la tensión de sus cargas'
    return None


def _medidas_ya_hechas(ctx: JobContext, f: str, plan_ev: dict, memo: dict | None) -> tuple[dict, list]:
    """098:RF-32: las variantes del plan ya medidas con la misma huella, y las que hay que medir.

    La sección de 50 mm² de CA191 se midió dos veces con la misma red (2026-11-07, 0,901/0,866/0,897/0,846 las dos).
    Usuario: se vuelve a medir «si es necesario y no está seguro»: con otra huella (otra ronda con otras cargas u
    obras activas, 087:RF-47), sin huella comprobable o con un resultado sospechoso."""
    variantes = list(plan_ev.get('variantes') or [])
    huella = _huella_de_la_medida(plan_ev)
    guardadas = (memo or {}).get('medidas_por_variante') or {}
    if huella is None or not guardadas:
        if huella is None and variantes:
            ctx.log(f'{f}: sin el estado de «Con proyecto» y la huella de su red no se puede comprobar que la red sea la '
                    f'misma: se miden las {len(variantes)} variantes (098:RF-32).')
        return {}, variantes
    ya, nuevas, dudas = {}, [], []
    for v in variantes:
        x = guardadas.get(_clave_variante(huella, v))
        motivo = _medida_segura(x) if x is not None else None
        if x is not None and motivo is None:
            ya[v['nombre']] = x
        else:
            nuevas.append(v)
            if motivo:
                dudas.append(f"{v['nombre']}: {motivo}")
    if ya or dudas:
        ctx.log(f'{f}: {_cuenta(len(ya), "variante reutilizada, medida", "variantes reutilizadas, medidas")} con la misma red, cargas, obras, instante y sorteos; '
                f'{len(nuevas)} se miden en DIgSILENT' + (' (de nuevo: ' + '; '.join(dudas[:5]) + ')' if dudas else '')
                + ' (098:RF-32).')
    return ya, nuevas


def _guardar_medidas(plan_ev: Mapping[str, Any], ev: Mapping[str, Any], memo: dict | None) -> None:
    """098:RF-32: lo medido, por variante y por huella, para el resto del trabajo.

    098:RF-52: y en el espacio (``memo['ruta_medidas']``), para el trabajo siguiente aunque la web se reinicie."""
    huella = _huella_de_la_medida(plan_ev)
    if memo is None or huella is None:
        return
    por_nombre = {v['nombre']: v for v in plan_ev.get('variantes') or []}
    guardadas = memo.setdefault('medidas_por_variante', {})
    nuevas = []
    for x in ev.get('variantes') or []:
        v = por_nombre.get(x.get('nombre'))
        if v is not None:
            clave = _clave_variante(huella, v)
            guardadas[clave] = dict(x)
            nuevas.append({'clave': clave, 'medida': dict(x), 'hora': time.time()})
    ruta = memo.get('ruta_medidas')
    if ruta and nuevas:
        try:
            with _CANDADO_MEDIDAS, open(ruta, 'a', encoding='utf-8') as fh:
                for fila in nuevas:
                    fh.write(json.dumps(fila, ensure_ascii=False, default=str) + '\n')
        except OSError:
            pass                                    # guardar no puede hacer fallar la medida: sigue en la memoria


#: 098:RF-52: un escritor a la vez en el fichero de lo medido de cada espacio.
_CANDADO_MEDIDAS = threading.Lock()
#: 098:RF-52: el fichero de lo medido de cada espacio, y cuánto vale una medida (lo mismo que una evaluación, 025:RF-73).
FICHERO_MEDIDAS = 'medidas_por_variante.jsonl'


def _memo_de_medidas(ws: Workspace) -> dict:
    """098:RF-52: el ``memo`` de un trabajo con lo medido en el espacio en las últimas ``VIGENCIA_EVALUACION_S``, por su
    huella (la red, las cargas, las obras activas, el instante y los sorteos): lo que no sea de la misma red no se usa."""
    raiz = getattr(ws, 'root', None)
    if raiz is None:
        return {}
    ruta = Path(raiz) / FICHERO_MEDIDAS
    guardadas: dict[str, dict] = {}
    limite = time.time() - VIGENCIA_EVALUACION_S
    try:
        with open(ruta, encoding='utf-8') as fh:
            for linea in fh:
                try:
                    fila = json.loads(linea)
                except ValueError:
                    continue                        # una línea cortada por una caída no invalida las demás
                if float(fila.get('hora') or 0) >= limite and fila.get('clave'):
                    guardadas[str(fila['clave'])] = dict(fila.get('medida') or {})
    except OSError:
        pass
    return {'medidas_por_variante': guardadas, 'ruta_medidas': str(ruta)}


#: 042:RF-124: en ``memo``, la variante que eligió cada alimentador, la misma que midió DIgSILENT.
CLAVE_ELEGIDAS = 'variantes_elegidas'


def recordar_la_elegida(memo: dict | None, alimentador: str, variante: Any) -> None:
    """042:RF-124: guarda la variante elegida para aplicarla tal cual, aunque al aplicar las variantes salgan otras."""
    if memo is not None:
        memo.setdefault(CLAVE_ELEGIDAS, {})[(alimentador, variante.nombre)] = variante


def solo_la_elegida(vs: Sequence[Any], alimentador: str, nombre: str, memo: dict | None) -> list:
    """042:RF-124: al aplicar, la variante que se eligió: la que se midió (``memo``) o, si no se guardó, la de ese nombre
    entre las generadas; nunca otra en su lugar.

    LL202 (2026-11-30): el escalón del nivel y el regulador eligió «regulador 100 A en SEC_1091_316218»; al aplicarla las
    variantes se generaron sin ese escalón, el filtro volvía a todas (``... or vs``) y se aplicó una sección de 30 tramos
    (116 626 al año) que nadie había elegido, mientras la tabla de alternativas marcaba el regulador."""
    medida = ((memo or {}).get(CLAVE_ELEGIDAS) or {}).get((alimentador, nombre))
    if medida is not None:
        return [medida]
    halladas = [v for v in vs if v.nombre == nombre]
    if not halladas:
        raise UserError(f'{alimentador}: la obra elegida «{nombre}» no está entre las variantes que se generan al '
                        'aplicarla; no se aplica otra en su lugar. Vuelva a lanzar «Con proyecto».')
    return halladas


def llega_al_periodo(fila: Mapping[str, Any]) -> bool | None:
    """042:RF-125: si la elegida de un escalón aguanta el periodo de corto plazo (098:RF-37), según su alternativa
    medida; ``None`` si no se midió (sin obra, la ya aplicada que se conserva o sin horizonte)."""
    e = fila.get('elegida')
    nombre = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
    if not nombre or fila.get('ya_cumple') or fila.get('conserva'):
        return None
    definitiva = next((a.get('definitiva') for a in fila.get('alternativas') or [] if a.get('nombre') == nombre), None)
    return definitiva if isinstance(definitiva, bool) else None


def relegadas_por_plazo(filas: Sequence[Mapping[str, Any]]) -> list[bool]:
    """042:RF-125: cuáles se relegan por no llegar al periodo: solo las medidas que no llegan, y solo si otra medida
    llega. Las no medidas (o la obra ya aplicada) no se juzgan por plazo: decide su costo (098:RF-46, RF-36)."""
    plazos = [llega_al_periodo(x) for x in filas]
    hay = any(p is True for p in plazos)
    return [hay and p is False for p in plazos]


def obras_escalera(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                   anio_casos: int | None = None, tipo_cambio: float | None = None,
                   capex: str | None = None, cargas_activas: list[str] | None = None,
                   aplicar: bool = True, basta_una: bool = False, memo: dict | None = None,
                   variantes_de: dict | None = None, solo_comun: bool = False,
                   solo: dict | None = None, por_alternativas: bool = False, previas: dict | None = None,
                   etiqueta_previas: str = '', traspaso: bool = False, sin_oraculo: bool = False,
                   con_enlaces: bool = True, apartar_obras: dict | None = None,
                   conservar: dict | None = None, sustituir: dict | None = None,
                   huellas: dict | None = None, operador: dict | None = None,
                   escalones: tuple[int, int] | None = None) -> dict:
    """Escalera optimizada de obras sobre «Con proyecto <año>» (025:RF-44, RF-49 a RF-60, RF-67).

    042:RF-1 a RF-3: con ``cargas_activas`` (nombres de sus variaciones) solo esas cargas nuevas
    cuentan y las demás se apartan; sin ``aplicar`` se evalúa y no se crea ninguna obra, para
    saber cuántas caben en la red existente. Con ``basta_una`` solo se pregunta si hay obra:
    se para en la primera variante que cumple y en el primer alimentador sin ninguna. ``memo``
    guarda entre llamadas del mismo trabajo lo que no cambia (curva, sorteos, CAPEX, tipos).

    Usuario, 2026-10-24: «primero se debe probar bancos, después nueva terna, cambio de
    sección de cable, donde se debe iterar varias veces hasta obtener la mejor solución según
    la optimización y cálculos estocásticos». Por alimentador con cargas nuevas, uno tras
    otro: lee la troncal y sus corrientes (``obras_pf.py --escalera-datos``), arma las
    variantes (``escalera_optima.variantes``), las mide con la máxima y en los sorteos de la
    curva de cabecera del año (``--evaluar``, que no deja ninguna), las costea con el CAPEX
    en la moneda del perfil y aplica solo la de menor costo anual entre las que cumplen.
    """
    import re

    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion.escaneo import vinculantes as escaneo_vinculantes
    from ...adaptadores.informes import factor_de_carga, factor_de_perdidas
    from ...aplicacion.valle import frase_valle
    from ...aplicacion.pide_economia import EconomiaPideError, costos_por_alternativa
    from ...adaptadores.entrada.capex import leer_capex_con_procedencia
    from ...dominio.perfil_empresa import (SECCIONES_DE_REFERENCIA, PerfilError, bancos_kvar_por_tension,
                                  completar_planeamiento, datos_perfil)

    # 025:RF-57, RF-67, RF-68: antes de tocar DIgSILENT, el perfil y el tipo de cambio que
    # escribió el operador tienen que bastar para costear.
    try:
        perfil, supuestos = completar_planeamiento(datos_perfil(), tipo_cambio)       # 042:RF-39
        p = eo.parametros(perfil, tipo_cambio)
        kvar = bancos_kvar_por_tension(perfil)
    except (eo.EscaleraError, PerfilError) as exc:
        raise UserError(str(exc)) from exc
    if kvar is None:
        supuestos.append('Se omiten las alternativas de bancos: falta '
                         'calibracion.bancos_kvar_por_tension del perfil o entrada real (042:RF-39).')
    base = ajuste_aplicado_en_disco(ws, project)
    if not base:
        raise UserError('El proyecto no tiene calibración: calibre antes de la escalera (paso 2).')
    objetivos = {str(i.get('feeder')): i.get('objetivo') or {} for i in base.get('informes') or []}
    if anio_casos is None:
        anio_casos = next((int(m.group(1)) for i in base.get('informes') or []
                           if (m := re.search(r'(\d{4})$', str(i.get('caso') or '')))), None)
    cargas = _cargas_nuevas_aplicadas(ws, project)
    apartar_variaciones: list[str] = []
    if cargas_activas is not None:                                              # 042:RF-2
        activas = set(cargas_activas)
        apartar_variaciones = sorted(str(c['variacion']) for c in cargas
                                     if c.get('variacion') and c['variacion'] not in activas)
        cargas = [c for c in cargas if c.get('variacion') in activas]
    con_cargas = [f for f in feeders if any(clave_codigo(c.get('alimentador')) == clave_codigo(f) for c in cargas)]
    # 098:RF-29: el que viola límites sin cargas nuevas sube la escalera con sus barras bajas.
    con_cargas += [f for f in feeders if previas and previas.get(f) and f not in con_cargas]
    # 098:RF-55: la preparación común (la de la confirmación del sistema entero) no pide cargas nuevas. Nasca (2026-12-01):
    # «Con proyecto» sin cargas nuevas terminó en «fallido» al preparar la confirmación conjunta.
    if not con_cargas and not solo_comun:
        if cargas_activas is not None:
            return {'project': project.strip(), 'anio_casos': anio_casos, 'alimentadores': [], 'avisos': []}
        raise UserError('Ningún alimentador marcado tiene cargas nuevas aplicadas: no hay escalera que hacer.')
    # 042:RF-42: el que no tiene máxima o medidor se evalúa a su demanda calibrada, sin sortear.
    medidos = [f for f in feeders if (objetivos.get(f) or {}).get('kw') and (objetivos.get(f) or {}).get('medidor')]
    sin_medida = [f for f in feeders if f not in medidos]
    # 042: la bisección de cuántas cargas caben llama a la escalera varias veces en el mismo
    # trabajo; la curva, los sorteos, el CAPEX y los tipos no cambian entre llamadas y se leen
    # una vez (las bibliotecas de tipos tardaban 2 min 14 s por llamada en NA293 + NA295).
    config_capex = deepcopy((perfil.get('planificacion') or {}).get('capex') or {})
    contexto_capex = {'moneda': p.moneda, 'escala_aplicada': p.escala_capex, 'tipo_cambio': tipo_cambio}
    identidad_capex = json.dumps({'ruta': str(Path(capex.strip().strip('"')).resolve()) if capex and capex.strip() else None,
                                 'config': config_capex, 'contexto': contexto_capex}, sort_keys=True, ensure_ascii=False)
    # La ausencia actual tampoco puede heredar módulos de otra elección guardada en memo.
    clave_memo = ('comun', anio_casos, tuple(feeders), identidad_capex,
                  tuple(sorted(kvar.items())) if kvar is not None else None,
                  p.migrar_desde_kv, p.migrar_a_kv)
    if memo is not None and clave_memo in memo:
        anio_curva, curvas, sorteos, perdidas, costos, avisos, kvar, lectura, valle, procedencia_capex = memo[clave_memo]
        avisos = list(avisos)
    else:
        anio_curva = anio_casos or datetime.now().year
        avisos_medida = ([f"Sin máxima ni medidor de su calibración: {', '.join(sin_medida)}; se evalúa a su demanda calibrada "
                          '(042:RF-42).'] if sin_medida else [])
        curvas = _curva_del_anio(ws, ctx, anio_curva, {f: str(objetivos[f]['medidor']) for f in medidos}, avisos_medida)
        instantes: dict[Any, dict[str, float]] = {}
        for f, curva in curvas.items():
            for t, kw in curva:
                instantes.setdefault(t, {})[f] = kw
        sorteos, avisos_sorteo = eo.sorteos_o_maxima(sorted(instantes.items(), key=lambda x: x[0]),
                                                     {f: float(objetivos[f]['kw']) for f in curvas}, p.sorteos, p.semilla)
        avisos_medida += avisos_sorteo
        perdidas = {}
        for f, curva in curvas.items():
            fc = factor_de_carga([(t, kw, None) for t, kw in curva])
            perdidas[f] = factor_de_perdidas(fc) if fc else None
        ctx.log(f'Escalera de {project.strip()} en «Con proyecto{f" {anio_casos}" if anio_casos else ""}»: '
                f'{len(sorteos)} sorteos de la curva de {anio_curva}, costo en {p.moneda or "la moneda del perfil"}.')

        costos_capex, avisos = {}, list(supuestos) + avisos_medida
        procedencia_capex = None
        if capex and capex.strip():
            try:
                obras_capex, avisos_capex, procedencia_capex = leer_capex_con_procedencia(
                    Path(capex.strip().strip('"')), config_capex, contexto_unidades=contexto_capex)
            except (EconomiaPideError, OSError) as exc:
                raise UserError(f'Libro CAPEX: {exc}') from exc
            costos_capex = costos_por_alternativa(obras_capex)
            avisos += avisos_capex
        else:
            avisos.append('Sin libro CAPEX: solo se costean las alternativas que da el perfil.')
        oficiales, avisos_oficiales = _escalera_costos_osinergmin(getattr(ws, 'root', None), perfil,  # 072:RF-46
                                                                  p.moneda)
        avisos += avisos_oficiales
        costos = eo.costos_de_alternativas(costos_capex, p, oficiales)
        # 042:RF-30, RF-34, RF-40: lo que falta se crea, a la tensión de cada alimentador y para cualquier empresa.
        lectura = obras_bibliotecas(ws, ctx, project, feeders, otro_proyecto=eo.BIBLIOTECA_TIPOS,
                                    secciones_nuevas=list(p.secciones or SECCIONES_DE_REFERENCIA),
                                    crear_reguladores=p.con_regulador)['informe']
        # 073: el valle de la medición del año; lo que no se pueda leer se dice y no bloquea.
        try:
            valle = _valle_del_proyecto(ws, ctx, anio_curva, medidos, objetivos, perfil,
                                        [str(i.get('feeder')) for i in base.get('informes') or [] if i.get('central')])
        except (UserError, KeyError, TypeError, ValueError) as exc:             # 042:RF-42
            valle = {'avisos': [f'Valle sin comprobar: {exc}.']}
        avisos += list(valle.get('avisos') or [])
        if memo is not None:
            memo[clave_memo] = (anio_curva, curvas, sorteos, perdidas, costos, list(avisos), kvar, lectura, valle, procedencia_capex)
    if solo_comun:
        # 052: la misma preparación (perfil, curva, sorteos, CAPEX, bancos y tipos) para el oráculo.
        return {'p': p, 'perfil': perfil, 'anio_casos': anio_casos, 'objetivos': objetivos, 'curvas': curvas,
                'sorteos': sorteos, 'perdidas': perdidas, 'costos': costos, 'kvar': kvar, 'lectura': lectura,
                'avisos': list(avisos), 'valle': valle, 'procedencia_capex': procedencia_capex}

    resultado, resueltos = [], []
    ofrecidas: dict[str, list] = {}                                              # 114:RF-45
    for f in con_cargas:
        ctx.check_cancel()
        # El guion compara los alimentadores del plan con los del contexto firmado: cada
        # alimentador va con el suyo (Pisco, 2026-10-24: «BLOQUEADO_DATOS» con el de los dos).
        # 087:RF-60 (cambia 025:RF-69): activas las cargas nuevas de todos (las de ``cargas_activas``), no solo las suyas y
        # las de los ya resueltos; lo mismo para «Con proyecto», el PIDE, el largo plazo, el PIT y el VAD, que eligen sus
        # obras por aquí. Pisco (2026-11-25): con las de los demás apartadas, el sistema entero no cumplía al juntarlas.
        comun = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio_casos,
                 **({'procedencia_capex': procedencia_capex} if procedencia_capex else {}),
                 'native_action_context': native_action_context(ws, project, [f], 'obras'),
                 'apartar_cargas_de': [],
                 'apartar_variaciones': apartar_variaciones,
                 # 098:RF-44: el enlace de la transferencia del operador, deshecha en «Con proyecto», para proponerla.
                 **({'enlaces_del_operador': list(operador[f].get('enlace') or [])} if (operador or {}).get(f) else {}),
                 # 098:RF-36: la obra de la escalera que se compara, fuera de la medida y de vuelta al terminar.
                 **({'apartar_obras': list(apartar_obras[f]),
                     # 098:RF-36 (H): sin lo que abrió, cerró o activó en el flujo, deshecho y devuelto con la medida.
                     'operacion_apartadas': list(((conservar or {}).get(f) or (sustituir or {}).get(f) or {})
                                                 .get('operacion') or [])}
                    if apartar_obras and apartar_obras.get(f) else {})}
        de_f = [c for c in cargas if clave_codigo(c.get('alimentador')) == clave_codigo(f)]
        objetivo_previo = bool(previas and previas.get(f))                       # 042:RF-64
        if objetivo_previo:
            de_f = [{'barra': b, 'alimentador': f} for b in previas[f]]
        barras = list(dict.fromkeys(str(c['barra']) for c in de_f if c.get('barra')))
        # 042:RF-119: con la SED de cada una, para que el guion lea dónde entra hoy su línea de enlace.
        cargas_sed = {str(c['barra']): str(c['sed']) for c in de_f if c.get('barra') and c.get('sed')}
        rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
            **comun, 'feeders': [f], 'barras': {f: barras}, 'cargas_sed': {f: cargas_sed},
            'tension_min_pu': p.tension_min_pu,
            'cargabilidad_max_pct': p.cargabilidad_max_pct, 'migrar_a_kv': p.migrar_a_kv,
            **_red_de_la_fuente_para_obras(ws, project)},                                  # 098:RF-43
            nombre='escalera_datos', args=('--escalera-datos',))
        if datos.get('especiales_recuperadas') and hasattr(ws, 'obras_aplicadas'):             # 098:RF-36
            with ws.lock:
                _recomponer_por_diario(ws, project, datos)
                ws.save()
        d = (datos.get('alimentadores') or {}).get(f)
        fila: dict[str, Any] = {'alimentador': f, 'avisos': list(datos.get('avisos') or []),
                                'elegida': None, 'mas_cercana': None, 'tabla': [], 'aplicada': None}
        # 042:RF-138: las obras del operador ya están en la red que se mide; se listan aparte como vinculantes.
        fila['vinculantes'] = escaneo_vinculantes(datos.get('variaciones_activas'))
        if fila['vinculantes']:
            ctx.log(f"{f}: obras vinculantes del operador en la red de partida, sin proponerlas ni costearlas otra vez: "
                    f"{', '.join(fila['vinculantes'])} (042:RF-138).")
        if datos.get('error'):
            # 052: un error de lectura no es «ninguna variante cumple». El 2026-11-01, «falta Con
            # proyecto» en NA293 + NA295 mandó las 35 cargas a la SET nueva sin probar nada.
            raise UserError(f"{f}: {datos['error']}")
        if rc or not d:
            fila['avisos'].append(f'{f}: no se pudo leer su troncal en DIgSILENT.')
            resultado.append(fila)
            continue
        # 042: la barra de media de cada carga; la de una ampliación es la de baja de su SED.
        media = d.get('media') or {}
        barras = list(dict.fromkeys(media.get(b, b) for b in barras))
        kv = (lectura.get('alimentadores', {}).get(f) or {}).get('kv')
        banco = (min(kvar.items(), key=lambda par: abs(float(par[0]) - float(kv)))[1]
                 if kvar and kv else None)
        # 025:RF-44: banco solo en una barra que existe sin las cargas nuevas, como la ve
        # DIgSILENT; el texto del criterio no basta (una carga reutilizada dice «ya existe» y
        # puede estar en el NODE_T_ que creó su variación).
        existen = set(d.get('existen') or ())
        cargas_f = [_carga_para_escalera(media.get(str(c['barra']), str(c['barra'])), existen, d)
                    for c in (de_f[:1] if objetivo_previo else de_f) if c.get('barra')]
        vs, av = eo.variantes(f, float(kv or 0), d['troncal'], cargas_f, lectura.get('tipos') or [], p,
                              banco_kvar=banco, fuera_desde=d.get('fuera_desde'), sobrecargados=d.get('sobrecargados'),
                              nivel=d.get('nivel'))
        fila['avisos'] += av
        # 087:RF-31 a RF-33: la escalera no bastó; se prueba pasar la carga a un vecino con margen, midiéndolo también.
        vecinos_f: list[str] = []
        if sin_oraculo:
            # 087:RF-41: solo las que el oráculo no supo juzgar (el paso a 22,9 kV): las demás ya las confirmó o descartó.
            from ...adaptadores import optimizacion_oraculo as oo

            vs = [v for v in vs if not oo.modelable(v)]
        if traspaso:
            vs, vecinos_f, av_t = _variantes_de_traspaso(ws, ctx, comun, f, d, barras, float(kv or 0),
                                                         lectura.get('tipos') or [], p, objetivos, con_enlaces)
            fila['avisos'] += av_t
        if variantes_de is not None and f in variantes_de:
            # 052:RF-5: DIgSILENT confirma las que eligió el oráculo, en su orden.
            vs = list(variantes_de[f])
        if (operador or {}).get(f):
            # 098:RF-44: la transferencia del operador y los otros cortes por su enlace, en el escalón de la transferencia.
            from ...aplicacion import obras_integrales as oi_

            de_op, av_op = oi_.variantes_por_enlace(f, [{**e, 'devuelve_zona': True} for e in d.get('enlaces') or []
                                                        if e.get('enlace') in set(operador[f].get('enlace') or ())], p)
            vs = list(vs) + marcar_la_del_operador(de_op, operador[f])
            fila['avisos'] += av_op
        if escalones is not None and not (solo and f in solo):
            # 098:RF-45: solo las de estos escalones; los demás se evalúan en su turno.
            vs = [v for v in vs if escalones[0] <= eo.escalon(v.escalones) <= escalones[1]]
        if solo and f in solo:
            # 042:RF-29: al aplicar, solo la obra que eligió la evaluación del alimentador; no se repiten sus variantes.
            # 042:RF-124: la misma que se midió, nunca otra en su lugar.
            vs = solo_la_elegida(vs, f, solo[f], memo)
        # 098:RF-25: una transferencia por enlace existente se mide con los dos alimentadores, el que cede y el que recibe.
        de_enlace = [v for v in vs if any(o.get('clase') == 'maniobra' for o in v.obras)]
        vecinos_f = list(dict.fromkeys(list(vecinos_f) + [o['vecino'] for v in de_enlace for o in v.obras
                                                          if o.get('clase') == 'maniobra' and o.get('vecino')]))
        if de_enlace and not aplicar:
            ctx.log(f'{f}: DIgSILENT confirma {_cuenta(len(de_enlace), "transferencia", "transferencias")} por enlace existente, con '
                    f"{', '.join(vecinos_f)} (098:RF-26).")
        elif objetivo_previo and vs:
            vs = _previas_con_oraculo(ws, ctx, comun, f, vs, barras, lectura.get('tipos') or [], p)    # 087:RF-48
        if not vs:
            fila['avisos'].append(f'{f}: ninguna variante que probar.')
            if objetivo_previo:                                                  # 042:RF-66
                fila['alternativas'] = [{'numero': 1, 'nombre': f'ninguna obra corrige; no hay variante que probar hasta {barras[0]}',
                                         'escalones': [], 'inversion': None, 'costo_anual': None, 'fraccion': None, 'elegida': False}]
                _guardar_alternativas_escalera(ws, project, f'{f} · {etiqueta_previas}', fila['alternativas'])
            resultado.append(fila)
            continue
        ctx.log(f"{f}: {len(vs)} variantes en el orden {', '.join(eo.ORDEN)}…")   # 063:RF-21
        # 025:RF-71: el guion sortea de la más barata a la más cara; para ordenar, el costo anual
        # sin pérdidas de cada variante y lo que cuesta al año cada kW perdido en la máxima.
        def costo_base(v):
            try:
                return eo.costo(v, costos, p, perdidas_kw=0.0, factor_perdidas=perdidas.get(f))['costo_anual']
            except eo.EscaleraError:
                return None

        por_kw = ((p.precio_perdidas_kwh or 0.0) * (perdidas.get(f) or 0.0) * eo.HORAS_ANIO
                  + 12 * (p.precio_perdidas_kw_mes or 0.0))
        a_medir = [{'nombre': v.nombre, 'obras': v.obras, 'costo_base': costo_base(v), 'escalones': list(v.escalones)}
                   for v in vs]
        if por_alternativas and not (variantes_de and f in variantes_de) and not (solo and f in solo) and not objetivo_previo:
            # 042:RF-95: PE192 midió 34 variantes en el orden de la escalera; de la más barata a la más cara,
            # las primeras 3 que cumplen ya son las alternativas y RF-92 para antes.
            a_medir = eo.por_costo(a_medir)
        ofrecidas[f] = a_medir                                                   # 114:RF-45, RF-46
        plan_ev = {
            **comun, 'feeders': [f] + vecinos_f, 'costo_por_kw_perdido': por_kw,
            **({'native_action_context': native_action_context(ws, project, [f] + vecinos_f, 'obras')} if vecinos_f else {}),
            'variantes': a_medir,
            # 042:RF-59: la obra que esta corrida acaba de sortear no se vuelve a sortear al aplicarla.
            'barras_cargas': barras, 'sorteos': [] if (solo and f in solo) or objetivo_previo else sorteos, 'parametros': perfil,
            'cargas_sed': {f: cargas_sed},                                          # 042:RF-123
            # 087:RF-44: se aplica la obra elegida; la evaluación con sorteos ya dijo que hace falta.
            **({'aplicando_elegida': True} if solo and f in solo else {}),
            'tipo_cambio': tipo_cambio,
            **({'alternativas': p.alternativas,                                       # 042:RF-55, RF-105
                # 098:RF-37: la de corto plazo aguanta del año 0 al del periodo (4); el resto lo plantea el PIDE.
                'horizonte': _corto_plazo_anual(ws, project, f, p)}               # 042:RF-133 (antes 098:RF-37 en el año 4)
               if por_alternativas else {}),
            'otro_proyecto': eo.BIBLIOTECA_TIPOS, 'parada_bayesiana': True,               # 087:RF-8
            'revision_codigo': revision_de_la_escalera(),                                 # 087:RF-50
            **_fichero_base(memo, comun),                                                 # 087:RF-28
            'estado_con_proyecto': datos.get('variaciones_activas'), 'valle': valle,      # 073:RF-25
            'huella_red': datos.get('huella_red'),                                        # 098:RF-32
            **({'basta_una': True} if basta_una else {})}
        fila['huella_eleccion'] = _huella_de_la_eleccion({**plan_ev, 'factor_perdidas': perdidas.get(f)}, costos)
        vieja = (conservar or {}).get(f)
        if (vieja and fila['huella_eleccion'] and vieja.get('huella') == fila['huella_eleccion']
                and vieja.get('regla') == eo.REGLA_DE_PLAZOS):
            # Misma red sin ella, mismas cargas, sorteos y costos que cuando se eligió: sigue siendo la de corto plazo.
            fila['conserva'] = vieja.get('nombre')
            ctx.log(f"{f}: «{vieja.get('nombre')}» se eligió con esta misma red, cargas y costos: se conserva sin medir "
                    'de nuevo (098:RF-36).')
            resultado.append(fila)
            resueltos.append(f)
            continue
        # 025:RF-73: sin el estado de «Con proyecto» no se sabe si es la misma red: se mide.
        ev = _evaluacion_hecha(ws, plan_ev) if datos.get('variaciones_activas') is not None else None
        if ev is not None:
            ctx.log(f'{f}: se reutiliza su evaluación ya terminada con los mismos datos (025:RF-73).')
        else:
            # 098:RF-32: lo ya medido con la misma red, las mismas cargas, obras, instante y sorteos, no se repite. Va al
            # guion con la lista entera, que lo salta sin medirlo pero lo cuenta para parar (042:RF-90, RF-2): sin la
            # lista entera, la escalera seguía midiendo tras la primera que cumple, que era una de las ya medidas.
            ya, nuevas = _medidas_ya_hechas(ctx, f, plan_ev, memo)
            if ya:
                plan_ev['ya_medidas'] = list(ya.values())
            if nuevas or not ya:
                rc, ev, _rep = _guion_pf(ws, ctx, 'obras_pf.py', plan_ev, nombre='escalera_evaluar',
                                         args=('--evaluar',))
            else:
                # Todas sabidas: en el orden del plan, sin abrir DIgSILENT.
                ev = {'variantes': [ya[x['nombre']] for x in a_medir if x['nombre'] in ya]}
            if not ev.get('error'):
                _guardar_medidas(plan_ev, ev, memo)
        if ev.get('error'):
            raise UserError(ev['error'])
        if ev.get('ya_cumple'):                                                  # 025:RF-74
            fila['ya_cumple'] = True
            if ev['ya_cumple'].get('valle') is False:                            # 073:RF-26
                fila['avisos'].append(f'{f}: lo que ya tiene «Con proyecto» no cumple en valle: '
                                      + '; '.join(ev['ya_cumple'].get('valle_motivos') or []) + '.')
            fila['avisos'].append(f"{f}: «Con proyecto» ya cumple con lo que tiene (sorteos "
                                  f"{100 * float(ev['ya_cumple'].get('fraccion') or 0):.0f} %): no se aplica "
                                  'nada.')
            fila['bajo_limite'] = ev['ya_cumple'].get('bajo_limite')             # 086:RF-48
            fila['avisos'] += _avisos_bajo_limite(f, '«Con proyecto»', fila['bajo_limite'], None, p.tension_min_pu)
            resueltos.append(f)
            resultado.append(fila)
            continue
        por_nombre = {v.nombre: v for v in vs}
        evaluadas = []
        for x in ev.get('variantes') or []:
            v = por_nombre.get(x['nombre'])
            e = {'valle_sin_comprobar': valle.get('motivo') or None, **x, 'costo': None,   # 073:RF-31
                 'escalones': v.escalones if v is not None else (),                       # 063:RF-22
                 'obras': list(v.obras) if v is not None else []}                         # 098:RF-37
            if v is not None:
                try:
                    e['costo'] = eo.costo(v, costos, p, perdidas_kw=x.get('perdidas_kw'),
                                          factor_perdidas=perdidas.get(f))
                    # 042:RF-137: valor presente a 10 años con las pérdidas de cada año medido (RCD 217-2013, 11.3).
                    por_anio = {int(a): d.get('perdidas_kw') for a, d in
                                ((x.get('horizonte') or {}).get('por_anio') or {}).items() if d.get('perdidas_kw') is not None}
                    e['costo'] = eo.con_valor_presente(e['costo'], p, factor_perdidas=perdidas.get(f),
                                                       perdidas_por_anio={0: x.get('perdidas_kw'), **por_anio})
                except eo.EscaleraError as exc:
                    e['sin_costo'] = str(exc)
            evaluadas.append(e)
        decision = eo.elegir(evaluadas, p)
        if vieja and not (solo and f in solo):
            # 098:RF-36: la obra vieja, medida como una variante más con la red sin ella y juzgada con la misma regla.
            fila['vieja'] = _medir_la_vieja(ws, ctx, f, vieja, plan_ev, vs, costos, p, perdidas.get(f), memo)
            ctx.log(f"{f}: la obra aplicada «{vieja.get('nombre')}», medida sin ella: "
                    + ('cumple' if fila['vieja'].get('factible') else 'no cumple')
                    + (f", {fila['vieja']['costo_anual']:,.0f} al año" if fila['vieja'].get('costo_anual') else '')
                    + (f"; dudosa: {fila['vieja']['dudosa']}" if fila['vieja'].get('dudosa') else '') + ' (098:RF-36).')
        fila['alternativas'] = decision.get('alternativas') or []                # 042:RF-58
        for alternativa in fila['alternativas']:
            alternativa['procedencia_capex'] = procedencia_capex
        if por_alternativas:
            medida = _tasa_del_alimentador(ws, ctx, project, f, fila['avisos'])  # 042:RF-86: se dice, no se proyecta
            alcance = _tasa_de_alcance(ws, project, f, p.tasa_largo_plazo)       # 031:RF-11
            fila['avisos'].append(f"{f}: el alcance se proyecta con {100 * alcance['tasa']:.2f} %/año de largo plazo"
                                  + (f'; el crecimiento medido es {100 * medida:.2f} %/año' if medida is not None else '')
                                  + '.')
            fila['avisos'].append(f"{f}: {alcance['aviso']}")
            for alt in fila['alternativas']:
                alt['tasa_horizonte'] = alcance['tasa']
        if objetivo_previo:                                                      # 042:RF-65, RF-66
            cercana = next((t for t in decision['tabla'] if t['nombre'] == decision['mas_cercana']), None)
            fila['alternativas'] = ([{**a, 'fraccion': None} for a in fila['alternativas']] or [{
                'numero': 1, 'nombre': f"ninguna obra corrige; la más cercana: {decision['mas_cercana'] or 'ninguna'}"
                + (f": {cercana['motivo']}" if cercana and cercana.get('motivo') else ''),
                'escalones': [], 'inversion': None, 'costo_anual': None, 'fraccion': None, 'elegida': False}])
            _guardar_alternativas_escalera(ws, project, f'{f} · {etiqueta_previas}', fila['alternativas'])
        elif por_alternativas:
            _guardar_alternativas_escalera(ws, project, f, fila['alternativas'])
        fila.update(elegida=decision['elegida'], mas_cercana=decision['mas_cercana'],
                    tabla=[{k: t.get(k) for k in ('nombre', 'maxima', 'fraccion', 'certeza', 'motivos', 'motivo',
                                                  'factible', 'perdidas_kw', 'error', 'sin_sortear',
                                                  'u_cargas', 'u_min_mt', 'carga_max_pct',  # 063:RF-28, 087:RF-22
                                                  'bajo_limite',                            # 086:RF-48
                                                  'no_aplicada',                            # 098:RF-28
                                                  'valle', 'valle_motivos', 'valle_u_max', 'valle_nodo',
                                                  'valle_fecha', 'valle_sin_comprobar',
                                                  'valle_casos')}                           # 073:RF-30, RF-39
                           | {'valle_texto': frase_valle(t)}
                           | {'inversion': (t.get('costo') or {}).get('inversion'),
                              'costo_anual': (t.get('costo') or {}).get('costo_anual'),
                              # 063:RF-31: dónde va cada obra de la variante.
                              'ubicacion': [eo.ubicacion(o) for o in getattr(
                                  por_nombre.get(t.get('nombre')), 'obras', [])]}
                           for t in decision['tabla']])
        for t in fila['tabla']:                                                  # 098:RF-28
            if t.get('no_aplicada'):
                fila['avisos'].append(f"{f}: «{t['nombre']}»: {t['no_aplicada']}; no se cuenta como «no cumple».")
                ctx.log(f"{f}: «{t['nombre']}»: {t['no_aplicada']} (098:RF-28).")
        if (operador or {}).get(f):                                              # 098:RF-44
            fila['transferencia_del_operador'] = fila_de_la_transferencia_del_operador(decision['tabla'], operador[f])
            ctx.log(f"{f}: {fila['transferencia_del_operador']['texto']} (098:RF-44).")
            _guardar_alternativas_escalera(ws, project, f'{f} · transferencia del operador',
                                           [fila['transferencia_del_operador']['fila']])
        if decision.get('aviso_periodo'):                                        # 098:RF-37
            fila['avisos'].append(f"{f}: {decision['aviso_periodo']}")
        resumen = decision.get('por_escalon') or eo.resumen_por_escalon(decision.get('tabla') or [],
                                                                         decision.get('elegida'))
        if resumen:                                                              # 042:RF-132
            fila['por_escalon'] = resumen
            fila['avisos'].append(f'{f}: lo medido por escalón: ' + ' | '.join(resumen))
            ctx.log(f'{f}: lo medido por escalón (042:RF-132):\n  ' + '\n  '.join(resumen))
        if decision.get('aviso_adelanta'):                                       # 098:RF-50
            fila['avisos'].append(f"{f}: {decision['aviso_adelanta']}")
            ctx.log(f"{f}: {decision['aviso_adelanta']}")
        if decision['elegida']:                                                  # 098:RF-37
            recordar_la_elegida(memo, f, por_nombre[decision['elegida']])          # 042:RF-124
            fila['corto_plazo'] = decision['elegida']
            fila['obras_elegida'] = [dict(o) for o in por_nombre[decision['elegida']].obras]   # 098:RF-39
        if decision.get('aviso_valle'):                                          # 073:RF-20
            fila['avisos'].append(f"{f}: {decision['aviso_valle']}")
        if decision.get('sin_comprobar_valle'):                                  # 073:RF-24
            fila['avisos'].append(f"{f}: «{decision['elegida']}» cumple con la máxima; no comprobado en valle"
                                  + (f" ({valle['motivo']})" if valle.get('motivo') else '') + '.')
        if decision['elegida']:
            # 086:RF-48, RF-50: la obra basta para las cargas; lo que quede bajo el límite se dice aquí mismo.
            hecha = next(t for t in decision['tabla'] if t['nombre'] == decision['elegida'])
            fila['bajo_limite'] = hecha.get('bajo_limite')
            fila['avisos'] += _avisos_bajo_limite(f, f"«{decision['elegida']}»", hecha.get('bajo_limite'),
                                                  hecha.get('u_min_mt'), p.tension_min_pu)
            fila['ubicacion'] = [eo.ubicacion(o) for o in por_nombre[decision['elegida']].obras]
            for linea in fila['ubicacion']:
                ctx.log(f"{f}: «{decision['elegida']}»: {linea} (063:RF-31).")
        if decision['elegida'] and not aplicar:                                  # 042:RF-2
            resueltos.append(f)
        elif decision['elegida']:                                                # RF-54
            _guardar_valle_de_la_obra(ws, project, f, next(t for t in decision['tabla']          # 073:RF-32
                                                           if t['nombre'] == decision['elegida']))
            ids = [obra_anadir(ws, o)['id'] for o in por_nombre[decision['elegida']].obras]
            ctx.log(f"{f}: se aplica «{decision['elegida']}» en «Con proyecto»…")
            elegida_t = next(t for t in decision['tabla'] if t['nombre'] == decision['elegida'])
            v_e = por_nombre[decision['elegida']]
            # 098:RF-36 (M6): la huella del paso de evaluar de la elegida; si esta misma llamada evaluó entera, la suya.
            huella = (huellas or {}).get(f) or (None if solo and f in solo else fila.get('huella_eleccion'))
            hecho = obras_ejecutar(ws, ctx, project, list(dict.fromkeys(list(feeders) + vecinos_f)), ids,
                                   eo.BIBLIOTECA_TIPOS, simular=False,
                                   anio_casos=anio_casos, apartar_cargas_de=comun['apartar_cargas_de'],
                                   apartar_variaciones=apartar_variaciones,
                                   # 098:RF-36: de la escalera, con lo que hace falta para compararla la próxima vez.
                                   origen=ORIGEN_ESCALERA,
                                   eleccion={'nombre': decision['elegida'], 'regla': eo.REGLA_DE_PLAZOS,
                                             'procedencia_capex': procedencia_capex,
                                             'costo_anual': (elegida_t.get('costo') or {}).get('costo_anual'),
                                             'huella': huella, 'escalones': list(v_e.escalones),
                                             'cantidades': dict(v_e.cantidades)},
                                   sustituir=(sustituir or {}).get(f))
            hechas = (hecho.get('informe') or {}).get('obras') or []
            fila['aplicada'] = [o.get('variacion') for o in hechas]
            if (sustituir or {}).get(f):                                           # 098:RF-36
                fila['sustitucion'] = (hecho.get('informe') or {}).get('sustitucion') or {}
                if not fila['sustitucion'].get('hecha'):
                    fila['aplicada'] = []
                    hechas = []
            if fila['aplicada']:
                _marcar_aplicada(ws, project, f, decision['elegida'], [str(x) for x in fila['aplicada'] if x],
                                 list(v_e.obras))
            for o in hechas:                                                     # 098:RF-24
                t = o.get('transferencia')
                if t:
                    fila.setdefault('transferencias', []).append(t)
                    ctx.log(f"{f}: transferencia a {t['vecino']} por {t['enlace']}, abriendo {t['maniobra']}: "
                            f"{len(t['sed'])} SED, {t['kw']:,.1f} kW; " + '; '.join(
                                f"{g} {(t['antes'].get(g) or {}).get('u_min')} → {(t['despues'].get(g) or {}).get('u_min')} p.u., "
                                f"{(t['antes'].get(g) or {}).get('carga_max_pct')} → {(t['despues'].get(g) or {}).get('carga_max_pct')} %"
                                for g in t['despues']) + ' (098:RF-24).')
            fila['coordenadas'] = [u for o in hechas for u in o.get('ubicacion') or []]   # 087:RF-24, 042:RF-36
            fila['instalaciones'] = [i for o in hechas for i in o.get('instalaciones') or []]
            # 025:RF-69: resuelto solo si su obra quedó activa en «Con proyecto <año>»; si no,
            # sus cargas siguen apartadas para los siguientes.
            if hechas and all(any(str(c).startswith('Con proyecto') for c in o.get('casos_activos') or [])
                              for o in hechas):
                resueltos.append(f)
            else:
                fila['avisos'].append(f"{f}: «{decision['elegida']}» se creó pero no quedó activa en "
                                      '«Con proyecto»: su flujo no converge al aplicarla.')
        else:                                                                    # RF-56
            fila['avisos'].append(f"{f}: ninguna variante cumple; la más cercana es «{decision['mas_cercana']}», "
                                  'y no se aplica nada.')
            if basta_una:
                # 042:RF-2: con un alimentador sin obra ya se sabe que no caben; los demás no se
                # prueban (NA295 tardaba 40 min más tras fallar NA293).
                resultado.append(fila)
                break
        resultado.append(fila)
    salida = {'project': project.strip(), 'anio_casos': anio_casos, 'moneda': p.moneda, 'tipo_cambio': tipo_cambio,
              'procedencia_capex': procedencia_capex,
              'sorteos': len(sorteos), 'avisos': avisos, 'alimentadores': resultado, 'valle': valle}   # 073:RF-36
    if not basta_una or por_alternativas or aplicar:
        # 114:RF-45: cada alimentador de la escalera deja su episodio para los agentes. Solo la consulta suelta de
        # ``basta_una`` (¿hay obra?) no lo deja. El «Con proyecto» de la web mide cada escalón con ``basta_una`` y
        # ``por_alternativas`` (042:RF-135) y aplica con ``basta_una``: el 2026-12-03, Pisco e Ica terminaron sin un solo
        # episodio. El almacén descarta la misma medida repetida.
        # Lo del agente nunca tumba una escalera ya medida en DIgSILENT (en Chincha, 56 min): se dice y se sigue.
        for avisar in AL_TERMINAR_ESCALERA:
            try:
                avisar(ws, ctx, project.strip(), salida, fase='aplicacion' if aplicar else 'evaluacion',
                       ofrecidas=ofrecidas, objetivos=objetivos, revision=revision_de_la_escalera())
            except Exception as exc:  # noqa: BLE001 - se informa al operador y la escalera sigue
                ctx.log(f'Episodios del agente: no se guardan ({exc}); la escalera sigue.')
    return salida


#: 114:RF-45: quien guarda los episodios de los agentes al terminar la escalera. Lo apunta ``agente_sombra_api`` al montar
#: sus rutas: importar aquí la web del agente cerraría un ciclo (ella lee de este módulo).
AL_TERMINAR_ESCALERA: list[Callable[..., Any]] = []


def _avisos_bajo_limite(alimentador: str, obra: str, fuera: dict | None, u_min: float | None, limite: float) -> list[str]:
    """Lo que el operador lee cuando la escalera da por buena una obra con barras bajas (086:RF-48, RF-50).

    Sin el detalle no se afirma nada de esas barras: una evaluación de antes de esto se reutiliza 24 h
    (025:RF-73) y solo trae la mínima de media.
    """
    from ...adaptadores.informes import frases_bajo_limite

    frases = frases_bajo_limite(fuera)
    if frases:
        return [f'{alimentador}: {obra} basta para las cargas nuevas, pero el alimentador sigue con barras bajo el '
                f'límite de {limite:g} p.u. ' + ' '.join(frases)]
    if fuera is None and u_min is not None and u_min < limite:
        return [f'{alimentador}: {obra} basta para las cargas nuevas, pero el alimentador sigue con una mínima de media '
                f'de {u_min:.4f} p.u., bajo el límite de {limite:g} p.u.; esta evaluación no da el detalle por barra.']
    return []


#: 098:RF-36: de dónde viene una obra aplicada. Solo la de la escalera se compara y se retira sola.
ORIGEN_ESCALERA = 'escalera'
ORIGEN_OPERADOR = 'operador'


def _es_obra_de(nombre: str, alimentador: str) -> bool:
    """El nombre de variación ``Obra_<clase>_<alimentador>`` (con su número), como ``tools/obras_pf.es_obra_de``."""
    return bool(re.fullmatch(rf'Obra_[A-Za-z_]+?_{re.escape(alimentador)}(_\d+)?', str(nombre)))


def _registros_de(ws, project: str, f: str) -> list[dict]:
    from ...aplicacion.demanda_medida import clave_codigo

    return [a for a in getattr(ws, 'obras_aplicadas', None) or []
            if a.get('project') == project.strip()
            and (clave_codigo((a.get('obra') or {}).get('alimentador')) == clave_codigo(f)
                 or _es_obra_de(a.get('variacion'), f))]


#: 098:RF-36: el escalón de la escalera que deja cada clase de obra, para reconocer una obra aplicada sin origen guardado.
ESCALON_DE_CLASE = {'condensador': 'bancos', 'seccion': 'seccion', 'terna': 'terna', 'regulador': 'regulador',
                    'tension': 'nivel', 'maniobra': 'transferencia', 'migracion': 'transferencia'}


def _elegidas_guardadas(ws, project: str, f: str) -> list[dict]:
    from ...aplicacion.demanda_medida import clave_codigo

    try:
        guardadas = alternativas_de_la_escalera(ws, project)
    except (AttributeError, OSError, ValueError):
        return []
    return [a for clave, alts in guardadas.items() if clave_codigo(str(clave).split(' · ')[0]) == clave_codigo(f)
            for a in alts or [] if a.get('elegida')]


def _misma_obra(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """098:RF-36: dos obras iguales por su contenido: la misma clase y alimentador, y la misma barra y kvar, o los mismos
    tramos y tipo, o lo demás igual."""
    if not a or not b or a.get('clase') != b.get('clase') or str(a.get('alimentador')) != str(b.get('alimentador')):
        return False
    if a.get('clase') == 'condensador':
        return a.get('barra') == b.get('barra') and float(a.get('q_kvar') or 0) == float(b.get('q_kvar') or 0)
    if a.get('clase') in ('seccion', 'terna'):
        return (set(a.get('tramos') or ()) == set(b.get('tramos') or ())
                and (a.get('tipo') or {}).get('nombre') == (b.get('tipo') or {}).get('nombre'))
    claves = (set(a) | set(b)) - {'id'}
    return all(a.get(k) == b.get(k) for k in claves)


def _marcar_aplicada(ws, project: str, f: str, nombre: str, variaciones: list[str], obras: list[dict]) -> None:
    """098:RF-36 (M1): la elegida guardada de ``f`` lleva lo que se aplicó (variaciones y obras): solo eso es evidencia de
    que una obra es de la escalera; una elegida de una evaluación que no aplicó nada no lo es."""
    from ...aplicacion.demanda_medida import clave_codigo

    ruta = _ruta_alternativas_escalera(ws)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except (OSError, ValueError):
        return
    cambio = False
    for clave, alts in (datos.get(project.strip()) or {}).items():
        if clave_codigo(str(clave).split(' · ')[0]) != clave_codigo(f):
            continue
        for a in alts or []:
            if a.get('elegida') and a.get('nombre') == nombre:
                a['aplicada'] = list(variaciones)
                a['obras'] = [dict(o) for o in obras]
                cambio = True
    if cambio:
        write_json_atomic(ruta, datos)


def _evidencia_de_escalera(ws, project: str, f: str, registro: Mapping[str, Any]) -> dict | None:
    """098:RF-36 (M1): la elegida que la escalera aplicó y que es la obra del registro sin origen, por el nombre de su
    variación o por su contenido; ``None`` sin ella (una elegida de una evaluación que no aplicó nada no cuenta).

    De antes de guardarlo en la elegida, vale el plan con que la escalera aplicó su elegida (``aplicando_elegida``), con
    la variante del mismo nombre que la elegida guardada y una obra igual a la del registro. CHN192 (2026-11-07):
    «Obra_tension_CHN192» y «cambio a 22.9 kV con su fuente (29.30 km, 50 SED)» en ``escalera_evaluar_9665744fe586``."""
    obra = registro.get('obra') or {}
    escalon = ESCALON_DE_CLASE.get(str(obra.get('clase')))
    if not escalon:
        return None
    elegidas = [a for a in _elegidas_guardadas(ws, project, f) if escalon in (a.get('escalones') or ())]
    for a in reversed(elegidas):
        if a.get('aplicada') and (registro.get('variacion') in a['aplicada']
                                  or any(_misma_obra(o, obra) for o in a.get('obras') or [])):
            return a
    nombres = {a.get('nombre'): a for a in elegidas}
    plans_dir = getattr(ws, 'plans_dir', None)
    if not nombres or plans_dir is None:
        return None
    for ruta in sorted(Path(plans_dir).glob('escalera_evaluar_*.json'), reverse=True):
        try:
            plan = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not plan.get('aplicando_elegida') or plan.get('project') != project.strip():
            continue
        for v in plan.get('variantes') or []:
            if v.get('nombre') in nombres and any(_misma_obra(o, obra) for o in v.get('obras') or []):
                return nombres[v['nombre']]
    return None


def _obras_a_comparar(ws, ctx: JobContext, project: str, feeders: list[str]) -> dict[str, dict]:
    """098:RF-36: de cada alimentador, la pila de obras que aplicó la escalera, para medirla como una variante más y
    compararla con la de corto plazo (RF-37).

    Las de origen «escalera» y las aplicadas sin origen guardado de las que la escalera guardó la elección (M1). Lo que
    el operador hizo desde la pestaña de obras se respeta (040:RF-8, 014:RF-3: un cambio manual es intencional, se avisa
    y nunca se borra); lo aplicado sin origen ni evidencia no se toca y se dice.
    """
    out: dict[str, dict] = {}
    for f in feeders:
        registros = _registros_de(ws, project, f)
        pila, eleccion = [], {}
        for a in registros:
            if a.get('origen') == ORIGEN_ESCALERA:
                pila.append(a)
                eleccion = a.get('eleccion') or eleccion
            elif not a.get('origen'):
                evidencia = _evidencia_de_escalera(ws, project, f, a)
                if evidencia is None:
                    ctx.log(f"{f}: {a.get('variacion')} se aplicó sin guardar quién la eligió y la escalera no guardó su "
                            'elección: no se compara ni se retira (098:RF-36).')
                    continue
                pila.append(a)
                eleccion = eleccion or {'nombre': evidencia.get('nombre'), 'escalones': evidencia.get('escalones'),
                                        'deducida': True}
                ctx.log(f"{f}: {a.get('variacion')} se aplicó sin guardar su origen; la escalera guardó su elección "
                        f"(«{evidencia.get('nombre')}»): se compara con la de corto plazo (098:RF-36).")
        if not pila:
            continue
        out[f] = {'variaciones': [str(a['variacion']) for a in pila],
                  'obras': [a.get('obra') or {} for a in pila],
                  'operacion': [a['operacion'] for a in pila if a.get('operacion')],
                  'nombre': eleccion.get('nombre'), 'huella': eleccion.get('huella'), 'regla': eleccion.get('regla'),
                  'escalones': list(dict.fromkeys(e for a in pila for e in ((a.get('eleccion') or {}).get('escalones')
                                                                             or eleccion.get('escalones') or ()))),
                  'cantidades': _sumar_cantidades([(a.get('eleccion') or {}).get('cantidades') for a in pila]),
                  'eleccion': eleccion}
    return out


def _sumar_cantidades(listas) -> dict | None:
    if not listas or any(c is None for c in listas):
        return None
    total: dict[str, float] = {}
    for c in listas:
        for k, x in (c or {}).items():
            total[k] = total.get(k, 0.0) + float(x or 0.0)
    return total


def _fila_de_la_vieja(fila_medida: Mapping[str, Any] | None, nombre: str, costo: Mapping[str, Any] | None,
                      p, sin_costo: str | None = None) -> dict:
    """098:RF-36: la fila medida de la obra vieja, juzgada con la misma regla que las demás (factible, motivo) y con lo
    que la hace dudosa: un error, una variante no aplicada, sin sorteos o sin costo."""
    from ...aplicacion import escalera_optima as eo

    if not fila_medida:
        return {'nombre': nombre, 'factible': None, 'dudosa': 'no se pudo medir', 'costo_anual': None, 'motivo': ''}
    e = {**fila_medida, 'nombre': nombre, 'costo': dict(costo) if costo else None}
    if sin_costo:
        e['sin_costo'] = sin_costo
    t = eo.elegir([e], p)['tabla'][0]
    dudosa = ('su medida tuvo un error' if fila_medida.get('error') else
              'no se aplicó donde se mide' if fila_medida.get('no_aplicada') else
              'cumple con la máxima y faltan sus sorteos' if fila_medida.get('maxima') and fila_medida.get('fraccion') is None
              else 'sin su costo' if not costo else None)
    return {'nombre': nombre, 'factible': bool(t.get('factible')), 'motivo': t.get('motivo') or '',
            'costo_anual': (costo or {}).get('costo_anual'), 'dudosa': dudosa, 'u_min_mt': fila_medida.get('u_min_mt')}


def _decidir_sustitucion(fila: Mapping[str, Any], vieja: Mapping[str, Any]) -> tuple[bool, str, bool]:
    """098:RF-36: si la de corto plazo sustituye a la obra vieja, con la fila medida de la vieja de esta misma corrida
    (nunca un costo guardado de otra fecha); y si el alimentador queda resuelto (``ok``): solo si la que queda cumple.

    Devuelve ``(cambia, motivo, ok)``."""
    if fila.get('conserva'):
        return False, 'la red, las cargas y los costos son los de su elección: sigue siendo la de corto plazo', True
    if fila.get('ya_cumple'):
        return False, ('sin ella «Con proyecto» ya cumple: sobra; se conserva y el operador decide si la retira'), True
    e = fila.get('elegida')
    nueva = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
    v = fila.get('vieja') or {}
    if v.get('dudosa'):
        return False, f"la medida de la obra vieja es dudosa ({v['dudosa']}): se conserva sin sustituirla", bool(nueva)
    if not nueva:
        return False, ('sin ella ninguna alternativa cumple' + ('' if v.get('factible') else
                                                                 f"; ella tampoco: {v.get('motivo') or 'no cumple'}")), \
            bool(v.get('factible'))
    if nueva == vieja.get('nombre'):
        return False, 'vuelve a ser la de corto plazo', True
    if not v.get('factible'):
        return True, f"la obra vieja ya no cumple: {v.get('motivo') or 'no cumple'}", True
    tabla = {t.get('nombre'): t for t in fila.get('tabla') or []}
    costo_nueva = (tabla.get(nueva) or {}).get('costo_anual')
    if costo_nueva is None or v.get('costo_anual') is None:
        return False, 'sin el costo de las dos no se puede decir que la nueva cueste menos', True
    if float(costo_nueva) < float(v['costo_anual']):
        return True, f"«{nueva}» cumple y cuesta {float(costo_nueva):,.0f} al año frente a {float(v['costo_anual']):,.0f}", True
    return False, f"«{nueva}» no cuesta menos ({float(costo_nueva):,.0f} frente a {float(v['costo_anual']):,.0f} al año)", True


def _sustituir(ws, ctx: JobContext, project: str, f: str, vieja: dict, fila: Mapping[str, Any], aplicar_nueva,
               anio_casos: int | None) -> dict:
    """098:RF-36: «comparar y cambiar» sin borrar antes de tiempo. Con :func:`_decidir_sustitucion`; si cambia,
    ``aplicar_nueva(sustituir)`` aplica la nueva con la vieja apartada y la borra solo si la nueva quedó (el guion,
    ``obras_pf.sustituir``); si no, la vieja sigue, activa: nunca se recrea. Devuelve qué pasó y si queda resuelto."""
    cambia, motivo, ok = _decidir_sustitucion(fila, vieja)
    nombre = vieja.get('nombre') or ', '.join(vieja.get('variaciones') or [])
    if not cambia:
        ctx.log(f'{f}: se conserva «{nombre}»: {motivo} (098:RF-36).')
        return {'obra': nombre, 'sustituta': None, 'motivo': motivo, 'hecha': None, 'ok': ok}
    ctx.log(f'{f}: «{nombre}» se sustituye: {motivo}; primero se aplica la nueva y después se borra (098:RF-36).')
    hecha = aplicar_nueva({'variaciones': list(vieja.get('variaciones') or []),
                           'operacion': list(vieja.get('operacion') or []), 'alimentador': f})
    de_f = next(iter(hecha.get('alimentadores') or []), {})
    s = de_f.get('sustitucion') or {}
    if not s.get('hecha'):
        v = fila.get('vieja') or {}
        ctx.log(f"{f}: la nueva no queda ({s.get('motivo') or 'sin aplicar'}): sigue «{nombre}», activa (098:RF-36).")
        return {'obra': nombre, 'sustituta': None, 'motivo': s.get('motivo') or motivo, 'hecha': None,
                'ok': bool(v.get('factible')), 'repuesta': True}
    e = fila.get('elegida')
    nueva = str(e.get('nombre') if isinstance(e, dict) else e)
    ctx.log(f'{f}: «{nombre}» sustituida por «{nueva}» (098:RF-36).')
    return {'obra': nombre, 'sustituta': nueva, 'motivo': motivo, 'hecha': hecha, 'ok': True,
            'sin_borrar': s.get('sin_borrar') or []}


def retirar_obras(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], variaciones: list[str]) -> dict:
    """042:RF-61: retira de «Con proyecto» las variaciones de obra que nombra el operador (también las suyas) y las quita
    de lo aplicado. Pisco (2026-11-25): una SET nueva y un expreso quedaron aplicados por una petición sin la escalera y
    «rehacer obras» no los retiraba, porque protege las del operador."""
    pedidas = [str(v).strip() for v in variaciones if str(v).strip()]
    conocidas = {str(a.get('variacion')) for a in ws.obras_aplicadas or [] if a.get('project') == project.strip()}
    desconocidas = [v for v in pedidas if v not in conocidas]
    if desconocidas:
        raise UserError('No constan como aplicadas en este proyecto: ' + ', '.join(desconocidas) + '.')
    afectados = list(dict.fromkeys(feeders)) or sorted({
        str(a.get('alimentador') or '') for a in ws.obras_aplicadas or [] if a.get('variacion') in pedidas} - {''})
    ctx.log(f"Se retiran de «Con proyecto»: {', '.join(pedidas)} (042:RF-61).")
    _retirar_obras(ws, ctx, project, afectados, None, variaciones=pedidas)
    return {'project': project.strip(), 'retiradas': pedidas}


def _retirar_obras(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], anio_casos: int | None,
                   variaciones: list[str] | None = None, sin_origen: bool = False) -> None:
    """042:RF-60: lo elegido con reglas anteriores se quita de DIgSILENT y de lo aplicado, para evaluarlo de nuevo.

    098:RF-36: por los nombres exactos de sus variaciones: las que se piden o, sin pedirlas, las que aplicó la escalera
    en ``feeders`` (y, con ``sin_origen``, las aplicadas antes de guardar su origen solo si la escalera guardó su
    elección, M1: «rehacer obras» lo pide el operador). Las del operador, y las sin origen ni evidencia, nunca."""
    if variaciones is None:
        variaciones = []
        for f in feeders:
            for a in _registros_de(ws, project, f):
                if a.get('origen') == ORIGEN_ESCALERA:
                    variaciones.append(str(a['variacion']))
                elif sin_origen and not a.get('origen'):
                    if _evidencia_de_escalera(ws, project, f, a) is not None:
                        variaciones.append(str(a['variacion']))
                    else:
                        ctx.log(f"{f}: {a.get('variacion')} no se retira: se aplicó sin guardar quién la eligió y la "
                                'escalera no guardó su elección (098:RF-36).')
    variaciones = list(dict.fromkeys(variaciones))
    if not variaciones:
        ctx.log(f"{', '.join(feeders)}: ninguna obra de la escalera que retirar (098:RF-36).")
        return
    # 098:RF-36: con lo que cada obra aplicada hizo en la operación, para deshacerlo con ella.
    operacion = [a['operacion'] for a in ws.obras_aplicadas or []
                 if a.get('project') == project.strip() and a.get('operacion') and a.get('variacion') in variaciones]
    _rc, informe, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
        'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio_casos, 'feeders': list(feeders),
        'variaciones': variaciones, 'operacion_de_obras': operacion,
        'native_action_context': native_action_context(ws, project, list(feeders), 'obras')},
        nombre='retirar_obras', args=('--retirar-obras',))
    if informe.get('error'):
        raise UserError(informe['error'])
    retiradas = set(informe.get('retiradas') or ())
    ws.obras_aplicadas = [o for o in ws.obras_aplicadas
                          if not (o.get('project') == project.strip() and o.get('variacion') in retiradas)]
    # 042:RF-116: lo retirado se guarda en el acto. LL202 (2026-11-30): «rehacer obras» retiró Obra_terna_LL202 de
    # DIgSILENT y la escalera no puso otra, pero el espacio la siguió nombrando aplicada: el registro quedaba en memoria
    # y otro paso del trabajo guardaba el espacio que había leído antes.
    ws.save()
    ctx.log(f"Obras retiradas para rehacerlas: {', '.join(sorted(retiradas)) or 'ninguna'} (042:RF-60).")
    if informe.get('operacion_restituida'):
        ctx.log('Lo que abrieron, cerraron o activaron en el flujo, como estaba: '
                + ', '.join(informe['operacion_restituida']) + ' (098:RF-36).')
    for aviso in informe.get('avisos') or []:
        ctx.log(aviso)


def _reponer_cargas_nuevas(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                           anio_casos: int | None, variaciones: list[str]) -> None:
    """042:RF-32: una evaluación cortada no deja la escalera midiendo sin las cargas nuevas."""
    _rc, informe, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
        'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio_casos, 'feeders': list(feeders),
        'native_action_context': native_action_context(ws, project, list(feeders), 'obras'),
        'variaciones': sorted(variaciones)}, nombre='reponer_cargas', args=('--reponer-cargas',))
    if informe.get('error'):
        raise UserError(informe['error'])
    if informe.get('repuestas'):
        ctx.log(f"Cargas nuevas repuestas en «Con proyecto»: {', '.join(informe['repuestas'])} (042:RF-32).")
    for aviso in informe.get('avisos') or []:
        ctx.log(aviso)


#: Variantes que DIgSILENT mide de cada vez, si el perfil no da ``escalera.confirmar_en_digsilent`` (087:RF-2).
TANDA_DIGSILENT = 3


def _ruta_de_medicion(nombre: str) -> Path:
    """Los ficheros de medición, junto a la cola de DIgSILENT de esta máquina: locales, no salen de ella (constitución 9)."""
    from ...adaptadores import pf_arnes

    return pf_arnes.ruta_cola().parent / nombre


def _modelo_de_obras(ctx: JobContext):
    """087:RF-18, RF-19: el clasificador, solo si ya supera al orden por costo en un sistema que no ha visto."""
    from ...dominio import modelo_obras as mo
    from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

    minimo = int((completar_planeamiento(datos_perfil())[0]['escalera']).get('modelo_min_sistemas') or 3)
    try:
        r = mo.entrenar(mo.leer(_ruta_de_medicion('variantes_medidas.jsonl')), minimo)
    except Exception as exc:  # noqa: BLE001 - sin modelo se sigue por costo: el modelo solo ordena
        ctx.log(f'Sin modelo de obras: {exc} (087:RF-19).')
        return None
    ctx.log(f"Modelo de obras {'en uso' if r['pasa'] else 'sin usar'}: {r['motivo']} (087:RF-19).")
    if r.get('antiguas') and not r['pasa']:
        # 087:RF-65: Pisco (2026-12-03), las filas de antes guardaban la elegida como «cumple»: hasta reentrenar con las
        # de la etiqueta buena, el modelo no ordena nada y las obras van por costo.
        ctx.log(f"Modelo de obras sin usar: {r['antiguas']} filas tienen la etiqueta antigua (la elegida, no la factible) "
                'y no cuentan; se reentrena solo con las mediciones nuevas, y hasta entonces se mide por costo (087:RF-65).')
    return r['modelo']


def _variantes_medidas(project: str, f: str, fila: dict, tanda: list, e: dict) -> list[dict]:
    """087:RF-17: lo que se sabía de cada variante medida y si cumplió en DIgSILENT, sin nombres.

    087:RF-62 a RF-64: Pisco (2026-12-03), ``cumple`` era «fue la elegida» y con dos factibles en una tanda el modelo
    aprendía que la otra no cumplía. Ahora es la factible de DIgSILENT; la que no se aplicó donde se mide no es un
    resultado, cada variante cuenta una vez, y van la elegida y los motivos del oráculo y de DIgSILENT, sin nombres."""
    from ...dominio import modelo_obras as mo

    por = {v.nombre: v for v in tanda}
    predicho = {t['nombre']: t for t in e.get('tabla') or []}
    elegida = fila.get('elegida')
    elegida = elegida.get('nombre') if isinstance(elegida, dict) else elegida
    filas, vistas = [], set()
    for t in fila.get('tabla') or []:
        nombre = t.get('nombre')
        if nombre not in por or nombre in vistas or t.get('no_aplicada'):
            continue
        vistas.add(nombre)
        o = predicho.get(nombre) or {}
        filas.append(mo.fila_medida(project, f'{project}/{f}', mo.rasgos_de(por[nombre], o), bool(t.get('factible')),
                                    elegida=nombre == elegida, motivo_oraculo=o.get('motivos') or (),
                                    motivo_digsilent=t.get('motivo') or ''))
    return filas


def _plan_de_etapas(seleccion: dict) -> list[dict]:
    """087:RF-14, RF-15, RF-29: cuándo construir la obra de cada alimentador, con su margen sin ella."""
    from ...dominio import planeamiento_etapas as pe
    from ...dominio.perfil_empresa import TASA_CRECIMIENTO_DE_REFERENCIA, completar_planeamiento, datos_perfil

    plan = completar_planeamiento(datos_perfil())[0]['planificacion']
    obras = []
    for f, e in seleccion.items():
        fila = next((t for t in e.get('tabla') or [] if t.get('cumple') and t.get('costo_anual') is not None), None)
        if fila is not None:
            obras.append({'alimentador': f, 'nombre': fila['nombre'], 'costo_anual': fila['costo_anual'], 'margen': e.get('margen')})
    return pe.plan_por_etapas(obras, float(plan.get('crecimiento_demanda_anual') or TASA_CRECIMIENTO_DE_REFERENCIA),
                              int(plan.get('horizonte_anios') or 20), float(plan['tasa_regulada']))


def _revision_del_codigo() -> str:
    import subprocess

    try:
        return subprocess.run(['git', 'rev-parse', '--short', 'HEAD'], cwd=Path(__file__).resolve().parent, capture_output=True,
                              text=True, timeout=10, check=False).stdout.strip()
    except OSError:
        return ''


def _registrar_corrida(ctx: JobContext, project: str, resultado: dict, t0: float, fecha: str) -> None:
    """087:RF-21 a RF-23: la fila de esta corrida; si no se puede, se dice y el trabajo sigue valiendo."""
    from ...dominio import estadistica_ordenes as eo
    from ...dominio import medicion_obras as med
    from ...adaptadores import pf_arnes
    from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

    try:
        import psutil

        info = psutil.Process().memory_info()
        memoria = round(float(getattr(info, 'peak_wset', info.rss)) / 2 ** 20, 1)
    except (ImportError, OSError):
        memoria = None
    try:
        perfil = completar_planeamiento(datos_perfil())[0]
        lim, esc = perfil['estudios'], perfil['escalera']
        escalera = resultado.get('escalera_por_cargas') or {}
        med.anadir(_ruta_de_medicion(med.REGISTRO), med.fila_de_corrida(
            sistema=project.strip(), revision=_revision_del_codigo(), metodo=str(escalera.get('metodo') or 'escalera'), estado='done',
            fecha=fecha, resultado=resultado, tiempo_s=time.monotonic() - t0, oraculo=escalera.get('oraculo'), memoria_mb=memoria,
            ordenes=[o for o in eo.leer(pf_arnes.ruta_cola()) if o['fecha'] >= fecha],
            tension_min=float(lim['tension_min_pu']), tension_max=float(lim['tension_max_pu']),
            carga_max=float(lim['cargabilidad_max_pct']),       # 042:RF-107: el de la obra de corto plazo
            secciones=tuple(esc.get('secciones_normalizadas') or ())))
    except Exception as exc:  # noqa: BLE001 - medir no puede hacer fallar la corrida que mide
        ctx.log(f'No se pudo registrar la medición: {exc} (087:RF-21).')


#: 087:RF-47: rondas de rehacer obras tras una confirmación conjunta que no cumple; más no arreglan lo que dos no arreglaron.
RONDAS_CONJUNTO = 2


def _solas_que_no_convergen(ws: Workspace, project: str) -> list[str]:
    """087:RF-72: las variaciones de carga nueva que, en la última aplicación de cargas del proyecto, solas tampoco
    convergían (025:RF-43, ``no_convergen_juntas`` del informe del guion)."""
    raiz, salida = getattr(ws, 'root', None), getattr(ws, 'out_dir', None)
    if raiz is None:
        return []
    carpetas = [raiz / 'salida', *sorted((raiz / 'runs').glob('*/salida')), *([salida] if salida else [])]
    informes = sorted({p.resolve(): p for c in carpetas if Path(c).is_dir()
                       for p in Path(c).glob('cargas_pf_aplicacion_*.json')}.values(), key=lambda p: p.stat().st_mtime)
    for fichero in reversed(informes):
        try:
            datos = json.loads(fichero.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if str(datos.get('project') or '').strip() == project.strip():
            return list((datos.get('no_convergen_juntas') or {}).get('solas_que_no_convergen') or [])
    return []


def _carga_mal_ubicada(ws: Workspace, project: str, carga: Mapping[str, Any], aplicadas: Sequence[Mapping[str, Any]]) -> str | None:
    """087:RF-71: por qué una carga nueva que rompe la conjunta está mal puesta, o ``None``: fuera de la zona de su
    alimentador (004:RF-119) o ampliación por su nombre (040:RF-14) lejos de la carga de su cliente (040:RF-16).

    Nasca (2026-12-03): la ampliación de un cliente, con su punto a 127 km, se conectó a su alimentador con 55 km de
    línea y la conjunta no convergía; ninguna obra lo arregla: se corrige la carga."""
    from ...aplicacion.cargas_pf import (ampliacion_por_nombre, distancia_es, distancia_gps_m,
                                         mismo_cliente, nodos_del_alimentador, verificar_ubicacion, zona_del_alimentador)

    f = str(carga.get('alimentador') or '')
    punto = (carga.get('lat'), carga.get('lon'))
    if f and None not in punto:
        ruta = (_geografias_del_proyecto(ws, project, [f]).get(f) or (None, ''))[0]
        try:
            nodos = nodos_del_alimentador(ruta, f) if ruta else None
        except (OSError, ValueError):
            nodos = None
        if nodos:
            u = verificar_ubicacion(dict(carga), zona_del_alimentador(f, nodos))
            if u['fuera']:
                return u['mensaje']
    a = ampliacion_por_nombre(str(carga.get('sed') or ''))
    if a is None or None in punto:
        return None
    ref = next((c for c in aplicadas if c is not carga and str(c.get('alimentador') or '') == f
                and c.get('lat') is not None and c.get('lon') is not None
                and not ampliacion_por_nombre(str(c.get('sed') or ''))
                and mismo_cliente(a['cliente'], str(c.get('cliente') or c.get('sed') or ''))), None)
    if ref is None:
        return None
    d = distancia_gps_m((float(punto[0]), float(punto[1])), (float(ref['lat']), float(ref['lon'])))
    if d <= 1.0:                                      # el mismo punto de 040:RF-1
        return None
    return (f"{carga.get('sed')}: ampliación de {a['cliente']}, a {distancia_es(d)} de la carga de su cliente "
            f"{ref.get('sed')}: va en su punto; vuelva a aplicar el libro de cargas nuevas.")


def _afectados_del_conjunto(ws: Workspace, ctx: JobContext, project: str, conjunto: Mapping[str, Any],
                            por_alim: Mapping[str, list[dict]], por_feeder: dict) -> list[str]:
    """087:RF-47 con RF-70 y RF-71: los alimentadores cuya obra se rehace en la ronda.

    Sin converger, todos salen con motivos; la ronda va solo a los de las cargas que rompen la conjunta, y la de un
    alimentador cuya carga está mal puesta no se hace: se pide corregir la carga. Nasca (2026-12-03): la ronda empezó la
    escalera de los 17 alimentadores, 150 variantes cada uno, por una carga a 55 km del suyo."""
    nc = conjunto.get('no_converge') or {}
    if not nc:
        return [f for f in (conjunto.get('por_alimentador') or {}) if f in por_alim]
    culpables = list(nc.get('culpables') or [])
    ctx.log('Confirmación conjunta: el flujo no converge; lo rompen ' + (', '.join(culpables) or 'cargas sin aislar')
            + (f"; DIgSILENT: {' | '.join(str(m) for m in (nc.get('mensajes') or [])[:5])}" if nc.get('mensajes') else '')
            + ' (087:RF-70).')
    todas = [c for cs in por_alim.values() for c in cs]
    afectados = [f for f in nc.get('alimentadores') or [] if f in por_alim]
    for f in list(afectados):
        for c in [c for c in por_alim[f] if str(c.get('variacion')) in culpables]:
            motivo = _carga_mal_ubicada(ws, project, c, todas)
            if motivo:
                por_feeder.setdefault(f, {})['corregir_carga'] = {'sed': c.get('sed'), 'variacion': c.get('variacion'),
                                                                  'motivo': motivo}
                ctx.log(f"{f}: {c.get('sed')} rompe la conjunta y está mal puesta: {motivo} Hay que corregir la carga; no se buscan "
                        'obras para ella (087:RF-71).')
                if f in afectados:
                    afectados.remove(f)
    return afectados


def _rondas_del_conjunto(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], conjunto: dict, *,
                         por_alim: Mapping[str, list[dict]], elegidas: dict, todas_las_cargas: list[str], memo: dict,
                         opciones: dict, por_feeder: dict, escalera: dict | None) -> tuple[dict, dict | None]:
    """087:RF-45 a RF-47, RF-61, RF-70, RF-71: si el sistema entero no cumple, se rehace solo la obra de los afectados,
    con las cargas nuevas de los demás activas, y se confirma otra vez. Como mucho RONDAS_CONJUNTO: no se insiste."""
    anterior: str | None = None
    for ronda in range(1, RONDAS_CONJUNTO + 1):
        afectados = _afectados_del_conjunto(ws, ctx, project, conjunto, por_alim, por_feeder)
        if conjunto.get('cumple') or not afectados:
            break
        # 087:RF-61: la misma respuesta que la ronda anterior no se arregla repitiéndola: se para y se dice.
        firma = json.dumps(conjunto.get('por_alimentador'), sort_keys=True, ensure_ascii=False, default=str)
        if firma == anterior:
            ctx.log('Confirmación conjunta: la ronda dio lo mismo que la anterior; no se repite (087:RF-61). Vea sus '
                    'motivos: la obra elegida no alcanza con las cargas de todos o falta una obra de la SET.')
            break
        anterior = firma
        faltan = conjunto.get('faltan_obras') or {}
        for f in afectados:
            ctx.check_cancel()
            if f in faltan and elegidas.get(f):
                # 087:RF-61: se vuelve a aplicar la elegida, sin evaluar de nuevo sus variantes (042:RF-29).
                ctx.log(f'{f}: se vuelve a aplicar «{elegidas[f]}», que no estaba activa en «Con proyecto» (087:RF-61).')
                obras_escalera(ws, ctx, project, [f], cargas_activas=todas_las_cargas, aplicar=True, basta_una=True,
                               memo=memo, solo={f: elegidas[f]}, **opciones)
                continue
            # 087:RF-61: la obra aprobada (confirmada en DIgSILENT y aplicada) no se retira para rehacerla: se busca lo que
            # falte encima de ella, que sigue activa. Pisco (2026-11-25): la ronda apartó la terna de AL209 para medirla de
            # nuevo, se canceló a mitad y el alimentador quedó sin obra en el proyecto.
            ctx.log(f'{f}: con su obra aprobada activa, se busca lo que falta con las cargas nuevas de los demás '
                    f'(087:RF-47, RF-61, ronda {ronda}).')
            hecha = obras_escalera(ws, ctx, project, [f], cargas_activas=todas_las_cargas, aplicar=True,
                                   basta_una=True, memo=memo, por_alternativas=True, **opciones)
            de_f = next(iter(hecha.get('alimentadores') or []), {})
            por_feeder.setdefault(f, {})['conjunto'] = {'ronda': ronda, 'elegida': de_f.get('elegida'),
                                                        'aplicada': de_f.get('aplicada')}
            if escalera is not None:
                escalera['alimentadores'] = [x for x in escalera.get('alimentadores') or [] if x.get('alimentador') != f]
                escalera['alimentadores'].append(de_f)
        conjunto = confirmar_conjunto(ws, ctx, project, feeders, memo=memo, esperadas=elegidas, **opciones)
    return conjunto, escalera


def solo_confirmacion_conjunta(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                               anio_casos: int | None = None, tipo_cambio: float | None = None,
                               capex: str | None = None) -> dict:
    """087:RF-73: solo la confirmación conjunta de «Con proyecto», con las obras aprobadas activas y sus rondas (RF-70,
    RF-71), sin evaluar de nuevo la escalera de ningún alimentador (RF-61). Nasca (2026-12-03): corregida la carga mal
    puesta, lo que faltaba era confirmar el sistema, no repetir 17 escaleras."""
    from ...aplicacion.demanda_medida import clave_codigo

    aplicadas = [c for c in _cargas_nuevas_aplicadas(ws, project) if c.get('variacion')]
    por_alim: dict[str, list[dict]] = {}
    for c in aplicadas:
        f = next((x for x in feeders if clave_codigo(x) == clave_codigo(c.get('alimentador'))), None)
        if f is not None:
            por_alim.setdefault(f, []).append(c)
    opciones = {'anio_casos': anio_casos, 'tipo_cambio': tipo_cambio, 'capex': capex}
    memo = {**_memo_de_medidas(ws), 'dir_base': tempfile.mkdtemp(prefix='csg_base_')}
    por_feeder: dict[str, dict] = {}
    ctx.log(f'Solo la confirmación conjunta de {len(feeders)} alimentadores, con sus obras aprobadas (087:RF-73).')
    try:
        conjunto = confirmar_conjunto(ws, ctx, project, feeders, memo=memo, **opciones)
        conjunto, escalera = _rondas_del_conjunto(
            ws, ctx, project, feeders, conjunto, por_alim=por_alim, elegidas={},
            todas_las_cargas=[str(c['variacion']) for c in aplicadas], memo=memo, opciones=opciones,
            por_feeder=por_feeder, escalera=None)
    finally:
        shutil.rmtree(memo['dir_base'], ignore_errors=True)                           # 087:RF-28
    return {'project': project.strip(), 'solo_conjunto': True, 'conjunto': conjunto, 'por_alimentador': por_feeder,
            'escalera': escalera, 'orden': [], 'caben': 0, 'a_set_nueva': []}

def _alternativas_de_los_escalones(filas: Sequence[Mapping[str, Any]], elegida_fila: Mapping[str, Any]) -> list[dict]:
    """042:RF-58 con 098:RF-46: las alternativas de los escalones que cumplen, sin repetir, de menor a mayor costo anual,
    hasta ``escalera.alternativas``; la elegida marcada y siempre presente, aunque por costo quedase fuera."""
    from ...aplicacion import escalera_optima as eo

    e = elegida_fila.get('elegida')
    elegida = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
    if not elegida and (elegida_fila.get('vieja') or {}).get('factible'):
        elegida = (elegida_fila.get('vieja') or {}).get('nombre')
    por_nombre: dict[str, dict] = {}
    # 063:RF-31, 017:RF-147: dónde va cada obra (el nodo de MT del banco; el nodo de inicio y fin de cada tramo), de la
    # tabla de su escalón, para que el informe y el resumen la lean sin recalcularla.
    ubicacion = {str(t.get('nombre')): list(t.get('ubicacion') or []) for x in filas for t in x.get('tabla') or []
                 if t.get('ubicacion')}
    for x in filas:
        for a in x.get('alternativas') or []:
            if not a.get('ubicacion') and ubicacion.get(str(a.get('nombre'))):
                a = {**a, 'ubicacion': ubicacion[str(a.get('nombre'))]}
            nombre = str(a.get('nombre') or '')
            if not nombre or a.get('costo_anual') is None:
                continue
            if nombre not in por_nombre or a['costo_anual'] < por_nombre[nombre]['costo_anual']:
                por_nombre[nombre] = dict(a)
    orden = sorted(por_nombre.values(), key=lambda a: (float(a['costo_anual']), a['nombre']))
    tope = eo.MAX_ALTERNATIVAS
    salen = orden[:tope]
    if elegida and elegida in por_nombre and all(a['nombre'] != elegida for a in salen):
        salen = salen[:max(tope - 1, 0)] + [por_nombre[elegida]]
    return [{**a, 'numero': i, 'elegida': a['nombre'] == elegida} for i, a in enumerate(salen, 1)]


#: 098:RF-51: cuánto puede bajar al medirlo en DIgSILENT el costo que da el oráculo: el CAPEX es el mismo y solo
#: cambian las pérdidas, que el oráculo estima. Un escalón cuya más barata pasa del tope con este margen no puede ganar.
MARGEN_PODA_ESCALON = 0.10


def _costo_minimo_del_oraculo(orden: Sequence[Any], e_or: Mapping[str, Any] | None) -> float | None:
    """098:RF-51: el menor costo anual que el oráculo da a las variantes de un escalón; ``None`` si alguna no lo tiene,
    porque entonces no se puede asegurar que el escalón no gane."""
    if not orden or not e_or:
        return None
    costos = {t.get('nombre'): t.get('costo_anual') for t in e_or.get('tabla') or []}
    valores = [costos.get(v.nombre) for v in orden]
    if any(not isinstance(c, (int, float)) for c in valores):
        return None
    return float(min(valores))


def _obras_que_faltan(ws: Workspace, feeders: Sequence[str], activas: Sequence[str] | None,
                      esperadas: Mapping[str, Any] | None = None) -> dict[str, list[str]]:
    """087:RF-61: por alimentador, lo que falta en «Con proyecto» según la lectura de DIgSILENT: las variaciones de obra
    que el espacio da por aplicadas (de la escalera) y no están activas, y el alimentador que este trabajo resolvió con
    una obra (``esperadas``: su elegida) sin ninguna variación de obra suya activa. Vacío si no hay lectura."""
    if activas is None:
        return {}
    activas_set = {str(a) for a in activas}
    faltan: dict[str, list[str]] = {}
    for f, nombre in (esperadas or {}).items():
        patron = re.compile(rf'^Obra_\w+?_{re.escape(str(f))}(_\d+)?$')
        if nombre and not any(patron.match(a) for a in activas_set):
            faltan.setdefault(f, []).append(f'la elegida «{nombre}»')
    for o in getattr(ws, 'obras_aplicadas', None) or []:
        var = str(o.get('variacion') or '')
        if not var.startswith('Obra_') or o.get('origen') not in (None, 'escalera') or var in activas_set:
            continue
        f = next((x for x in feeders if re.search(rf'_{re.escape(str(x))}(_\d+)?$', var)), None)
        if f is not None:
            faltan.setdefault(f, []).append(var)
    return faltan


def confirmar_conjunto(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *, memo: dict,
                       anio_casos: int | None = None, tipo_cambio: float | None = None,
                       capex: str | None = None, esperadas: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """087:RF-45, RF-46: el sistema entero, con todas sus obras y todas sus cargas nuevas, en un solo flujo por instante.

    La escalera elige cada obra con los demás alimentadores apartados (025:RF-69): así se sabe de quién es cada una. Pero
    juntos pueden pesar donde se tocan (la SET, el transformador de 60 kV, el vecino que recibió una transferencia). Aquí
    se mide todo a la vez, con la máxima, los sorteos y el valle, y se dice de qué alimentadores son los motivos.
    """
    from ...aplicacion.demanda_medida import clave_codigo

    prep = obras_escalera(ws, ctx, project, feeders, anio_casos=anio_casos, tipo_cambio=tipo_cambio, capex=capex,
                          memo=memo, solo_comun=True)
    p, anio = prep['p'], prep['anio_casos']
    cargas = _cargas_nuevas_aplicadas(ws, project)
    con_cargas = [f for f in feeders if any(clave_codigo(c.get('alimentador')) == clave_codigo(f) for c in cargas)]
    medidos = list(feeders)
    comun = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio,
             'native_action_context': native_action_context(ws, project, medidos, 'obras'),
             'apartar_cargas_de': [], 'apartar_variaciones': []}
    barras_de = {f: sorted({str(c['barra']) for c in cargas if c.get('barra')
                            and clave_codigo(c.get('alimentador')) == clave_codigo(f)}) for f in con_cargas}
    _rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
        **comun, 'feeders': medidos, 'barras': barras_de, 'tension_min_pu': p.tension_min_pu,
        'cargabilidad_max_pct': p.cargabilidad_max_pct, 'migrar_a_kv': p.migrar_a_kv},
        nombre='conjunto_datos', args=('--escalera-datos',))
    barras = []
    for f, propias in barras_de.items():
        media = ((datos.get('alimentadores') or {}).get(f) or {}).get('media') or {}
        barras += [media.get(b, b) for b in propias]
    # 087:RF-61: antes de medir, que cada obra aplicada esté en «Con proyecto» y activa; si no, medir el conjunto no
    # sirve. Pisco (2026-11-25): la de AL209 no estaba en el proyecto y cada ronda daba lo mismo, hasta los decimales.
    faltan = _obras_que_faltan(ws, medidos, datos.get('variaciones_activas'), esperadas)
    if faltan:
        texto = '; '.join(f"{f}: {', '.join(v)}" for f, v in sorted(faltan.items()))
        ctx.log(f'Confirmación conjunta: obras aplicadas que no están activas en «Con proyecto»: {texto}; se vuelven a '
                'aplicar antes de medir (087:RF-61).')
        return {'cumple': False, 'faltan_obras': faltan,
                'por_alimentador': {f: [f"su obra no está activa en «Con proyecto»: {', '.join(v)}"]
                                    for f, v in faltan.items()},
                'motivos': [f'obras que no están activas: {texto}']}
    plan = {**comun, 'feeders': medidos, 'variantes': [], 'barras_cargas': list(dict.fromkeys(barras)),
            'sorteos': prep['sorteos'], 'parametros': prep['perfil'], 'tipo_cambio': tipo_cambio, 'valle': prep['valle'],
            'parada_bayesiana': True, 'solo_confirmar': True, **_fichero_base(memo, {**comun, 'feeders': medidos})}
    ctx.log(f'Confirmación conjunta: {len(medidos)} alimentadores, todas las obras y las {len(cargas)} cargas nuevas, '
            'en un solo flujo por instante (087:RF-45).')
    _rc, ev, _rep = _guion_pf(ws, ctx, 'obras_pf.py', plan, nombre='conjunto_evaluar', args=('--evaluar',))
    if ev.get('error'):
        raise UserError(f"Confirmación conjunta: {ev['error']}")
    c = ev.get('conjunto') or {}
    if c.get('cumple'):
        ctx.log(f"Confirmación conjunta: el sistema entero cumple (sorteos "
                f"{100 * float(c.get('fraccion') if c.get('fraccion') is not None else 1.0):.0f} %, valle "
                f"{'bien' if c.get('valle') is not False else 'no'}, sin barras aisladas) (087:RF-45).")
    else:
        # CA191 + CHN192 (2026-11-07): cumplía en la máxima y solo fallaba la fracción de sorteos
        # (81 %); el aviso salía vacío («no cumple: (087:RF-46)»). Se dice lo que falló (087:RF-46).
        motivos = list(c.get('motivos') or [])
        if not motivos and c.get('fraccion') is not None:
            motivos.append(f"cumple en el {100 * float(c['fraccion']):.0f} % de los sorteos"
                           + (' y en la máxima' if c.get('maxima') else ''))
        if not motivos and c.get('valle') is False:
            motivos.append('no cumple en el valle')
        ctx.log('Confirmación conjunta: el sistema entero no cumple: ' + ('; '.join(motivos[:5]) or 'sin motivo devuelto')
                + (f"; {_cuenta(len(c['aisladas']), 'barra aislada', 'barras aisladas')}" if c.get('aisladas') else '') + ' (087:RF-46).')
        for f, motivos in (c.get('por_alimentador') or {}).items():
            ctx.log(f"  {f}: {'; '.join(motivos[:3])} (087:RF-46).")
    return c


def _bajas_sin_cargas(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], opciones: dict) -> dict[str, list]:
    """098:RF-29: de cada alimentador marcado sin cargas nuevas, sus barras de media bajo el límite en «Con proyecto»."""
    from ...aplicacion import escalera_optima as eo
    from ...dominio.perfil_empresa import PerfilError, completar_planeamiento, datos_perfil

    try:
        perfil, _sup = completar_planeamiento(datos_perfil(), opciones.get('tipo_cambio'))
        p = eo.parametros(perfil, opciones.get('tipo_cambio'))
    except (eo.EscaleraError, PerfilError) as exc:
        raise UserError(str(exc)) from exc
    out: dict[str, list] = {}
    errores: dict[str, str] = {}
    for f in feeders:
        ctx.check_cancel()
        plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': opciones.get('anio_casos'),
                'native_action_context': native_action_context(ws, project, [f], 'obras'), 'feeders': [f],
                'barras': {f: []}, 'tension_min_pu': p.tension_min_pu, 'cargabilidad_max_pct': p.cargabilidad_max_pct,
                'apartar_cargas_de': [], 'apartar_variaciones': []}
        rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', plan, nombre='escalera_datos', args=('--escalera-datos',))
        d = (datos.get('alimentadores') or {}).get(f) or {}
        if rc or datos.get('error'):
            errores[f] = str(datos.get('error') or f'código {rc}')
            ctx.log(f"{f}: no se pudo leer si viola límites ({errores[f]}) (098:RF-29).")
            continue
        out[f] = [b['barra'] for b in d.get('bajas') or []]
    if errores and not out:
        # 098:RF-54: sin ninguna lectura no se sabe si alguno viola límites. Nasca (2026-12-01): los 17 fallos quedaron en
        # el Registro y el trabajo siguió como si todos cumplieran.
        causas = sorted(set(errores.values()))
        raise UserError(f"No se pudo leer en DIgSILENT si los alimentadores violan límites en «Con proyecto» "
                        f"({_cuenta(len(errores), 'alimentador', 'alimentadores')}): {'; '.join(causas[:3])}.")
    return out


def _escalera_sin_cargas(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], activas: list[str],
                         memo: dict, opciones: dict, comparar: dict | None = None) -> dict[str, dict]:
    """098:RF-29: el alimentador del proyecto que viola límites en «Con proyecto» sin cargas nuevas sube su escalera.

    CA191 + CHN192 (2026-11-07): CHN192 quedó en 0,73 p.u. en la zona que recibió y solo se trabajó CA191, que tenía
    las cargas nuevas. «Obras solo si hay problemas»: aquí los hay. Primero la transferencia (de vuelta o por un enlace
    que ya existe, 098:RF-21), después la escalera de siempre desde los bancos, con sus barras bajas como objetivo
    (042:RF-64) y todas las cargas nuevas del proyecto activas. Lo que se elige se aplica.
    """
    out: dict[str, dict] = {}
    for f, barras in _bajas_sin_cargas(ws, ctx, project, feeders, opciones).items():
        if not barras:
            ctx.log(f'{f}: sin cargas nuevas y dentro de límites en «Con proyecto»: no lleva obras (098:RF-29).')
            continue
        ctx.log(f"{f}: sin cargas nuevas, con {_cuenta(len(barras), 'barra', 'barras')} bajo el límite en «Con proyecto» (la más baja "
                f"{barras[0]}): sube su escalera, primero transfiriendo (098:RF-29).")
        comun = {'cargas_activas': activas, 'basta_una': True, 'memo': memo, 'por_alternativas': True,
                 'previas': {f: barras}, 'etiqueta_previas': 'sin cargas nuevas, fuera de límites', **opciones}
        vieja = (comparar or {}).get(f)
        de_eval = {'apartar_obras': {f: vieja['variaciones']}, 'conservar': {f: vieja}} if vieja else {}   # 098:RF-36
        fila, traspaso = {}, False
        for con_traspaso in (True, False):
            ctx.check_cancel()
            r = obras_escalera(ws, ctx, project, [f], aplicar=False, traspaso=con_traspaso, **comun, **de_eval)
            fila = next(iter(r.get('alimentadores') or []), {})
            if (fila.get('elegida') or fila.get('ya_cumple') or fila.get('conserva')
                    or (fila.get('vieja') or {}).get('factible')):
                traspaso = con_traspaso
                break
        escalera, sustitucion = None, None
        if vieja:
            e = fila.get('elegida')
            elegida = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
            sustitucion = _sustituir(ws, ctx, project, f, vieja, fila, lambda sust: obras_escalera(
                ws, ctx, project, [f], aplicar=True, traspaso=traspaso, solo={f: elegida}, **comun,
                apartar_obras={f: vieja['variaciones']}, sustituir={f: sust}, huellas={f: fila.get('huella_eleccion')}),
                opciones.get('anio_casos'))
            escalera = sustitucion.get('hecha')
        elif fila.get('elegida') and not fila.get('ya_cumple'):
            e = fila['elegida']
            elegida = str(e.get('nombre') if isinstance(e, dict) else e)
            ctx.check_cancel()
            escalera = obras_escalera(ws, ctx, project, [f], aplicar=True, traspaso=traspaso, solo={f: elegida}, **comun,
                                      huellas={f: fila.get('huella_eleccion')})
        ok = (sustitucion['ok'] if sustitucion is not None
              else bool(fila.get('elegida') or fila.get('ya_cumple') or fila.get('conserva')))
        ctx.log(f"{f}: " + (f"se corrige con «{fila.get('elegida')}» (098:RF-29)." if fila.get('elegida') else
                            'ninguna obra de su escalera lo corrige (098:RF-29).' if not ok else 'ya cumple (098:RF-29).'))
        out[f] = {'resumen': {'cargas': 0, 'kw': 0.0, 'cumple': ok, 'sin_cargas_nuevas': True, 'barras_bajas': barras,
                              'alternativas': fila.get('alternativas') or [], 'ya_cumple': bool(fila.get('ya_cumple')),
                              'elegida': fila.get('elegida'), 'bajo_limite': fila.get('bajo_limite'),
                              **({'sustituida': {k: v for k, v in sustitucion.items() if k != 'hecha'}}
                                 if sustitucion else {})},
                  'escalera': escalera}
    return out


def escalera_por_alimentador(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                             anio_casos: int | None = None, tipo_cambio: float | None = None,
                             capex: str | None = None, cargas: list[str] | None = None,
                             rehacer_obras: bool = False) -> dict:
    """042:RF-24: cada alimentador con sus cargas nuevas sube la escalera; los que no cumplen pasan sus cargas a la siguiente obra."""
    from ...aplicacion import escalera_optima as eo
    from ...dominio import modelo_obras as mo
    from ...adaptadores import optimizacion_oraculo as oo
    from ...adaptadores.informes import queda_deficit
    from ...aplicacion import set_nueva as sn
    from ...aplicacion.demanda_medida import clave_codigo
    from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

    marcados = {clave_codigo(f) for f in feeders}
    claves = {clave_codigo(n) for n in (cargas or [])}
    aplicadas = [c for c in _cargas_nuevas_aplicadas(ws, project)
                 if clave_codigo(c.get('alimentador')) in marcados and c.get('variacion')
                 and (not claves or clave_codigo(c.get('sed')) in claves)]
    if not aplicadas and claves:
        raise UserError('No están aplicadas en los alimentadores marcados: ' + ', '.join(cargas or []) + '.')
    if not aplicadas:
        # 086:RF-76: sin cargas nuevas, «Con proyecto» lleva obras solo si el estado actual viola límites. Un
        # alimentador de otra distribuidora (T32, 2026-11-12): calibrado bajo el límite en una fase y la web no ofrecía ninguna obra.
        ctx.log('Sin cargas nuevas aplicadas: cada alimentador marcado que viole límites en «Con proyecto» sube su '
                'escalera; el que cumple no lleva obras (086:RF-76, 098:RF-29).')
    if rehacer_obras:
        # 042:RF-60: lo pide el operador: las de la escalera y las aplicadas sin origen guardado; nunca las suyas.
        _retirar_obras(ws, ctx, project, feeders, anio_casos, sin_origen=True)
    # 098:RF-36: la obra que aplicó la escalera se mide fuera y se compara con la de corto plazo; cambia solo si la
    # nueva cumple y cuesta menos, y si algo falla tras retirarla, se repone.
    comparar = {} if rehacer_obras else _obras_a_comparar(ws, ctx, project, feeders)
    operador = _transferencias_como_alternativa(ws, ctx, project, feeders, anio_casos)       # 098:RF-44
    if aplicadas:
        _reponer_cargas_nuevas(ws, ctx, project, feeders, anio_casos, [str(c['variacion']) for c in aplicadas])
    opciones = {'anio_casos': anio_casos, 'tipo_cambio': tipo_cambio, 'capex': capex}
    # 087:RF-72: la carga que la aplicación dejó sin converger ni sola va primero en la escalera de su alimentador.
    solas = set(_solas_que_no_convergen(ws, project))
    if solas and aplicadas:
        aplicadas.sort(key=lambda c: str(c.get('variacion')) not in solas)
        ctx.log('Cargas nuevas que solas no convergen tras su aplicación: '
                + ', '.join(str(c.get('sed')) for c in aplicadas if str(c.get('variacion')) in solas)
                + '; su alimentador empieza por ellas (087:RF-72).')
    por_alim: dict[str, list[dict]] = {}
    for c in aplicadas:
        f = next((x for x in feeders if clave_codigo(x) == clave_codigo(c.get('alimentador'))), str(c.get('alimentador')))
        por_alim.setdefault(f, []).append(c)
    # 087:RF-60 (cambia 025:RF-69 aquí): DIgSILENT confirma cada alimentador con las cargas nuevas de todos activas, como
    # el oráculo. Pisco (2026-11-25): con las de los demás apartadas, la confirmación conjunta no cumplía por la SET
    # compartida y hubo que rehacer obras por rondas.
    # Todas las del proyecto, no solo las de los marcados: al rehacer un alimentador solo, las de los demás también van.
    todas_las_cargas = [str(c['variacion']) for c in _cargas_nuevas_aplicadas(ws, project) if c.get('variacion')]
    # 098:RF-52: con lo medido en el espacio por trabajos anteriores de la misma red, aunque la web se reiniciase.
    cumplen, resto, por_feeder, elegidas = [], [], {}, {}
    memo = {**_memo_de_medidas(ws), 'dir_base': tempfile.mkdtemp(prefix='csg_base_')}
    escalera = None
    # 087:RF-1: el oráculo (el PINN promovido o el flujo físico) ordena; DIgSILENT mide por tandas y es el que decide.
    # 087:RF-30: sin oráculo, para poder comparar los dos métodos sobre el mismo sistema.
    usar = (completar_planeamiento(datos_perfil())[0]['escalera']).get('usar_oraculo', True)
    seleccion = (_seleccion_por_oraculo(ws, ctx, project, feeders, aplicadas, opciones, memo, en_segundo_plano=True)
                 if usar and aplicadas else {})
    # 087:RF-59: el oráculo elige en su hilo mientras DIgSILENT hace los sin cargas nuevas y confirma los ya elegidos.
    en_curso = seleccion if isinstance(seleccion, _SeleccionEnCurso) else None
    de_oraculo = {} if en_curso else (seleccion.get('alimentadores') or {})
    modelo = _modelo_de_obras(ctx) if (de_oraculo or en_curso) else None              # 087:RF-18 a RF-20
    medidas: list[dict] = []
    # 098:RF-29: antes, los marcados sin cargas nuevas que violan límites en «Con proyecto»: su escalera, con la
    # transferencia primero. Arreglado el que recibió, el que cede vuelve a tener a quién transferir.
    sin_cargas = [f for f in feeders if f not in por_alim]
    # 098:RF-44: el que recibe una transferencia del operador va después del que cede: lo que este decide (con ella, sin
    # ella u otro corte) es la red con que se mide al que recibe.
    reciben = {str(z.get('hacia')) for z in operador.values()}
    # 042:RF-138 (usuario, 2026-12-03: «corrige el avance por alimentador en la web»): el «Con proyecto» de Ica, 30
    # alimentadores y casi 2 h, solo decía «trabajando…»; ahora, el alimentador que se mide y cuántos van.
    total_avance = len(sin_cargas) + len(por_alim) + 1
    hechos_avance = 0

    def _avance(etiqueta: str, cuantos: int = 0) -> None:
        nonlocal hechos_avance
        progreso = getattr(ctx, 'progress', None)       # el contexto de un guion o de una prueba puede no tenerlo
        if progreso is not None:
            progreso(hechos_avance, total_avance, etiqueta)
        hechos_avance += cuantos

    def _sin_cargas_de(lista):
        nonlocal escalera
        if not lista:
            return
        _avance(f"{', '.join(lista[:3])}{'…' if len(lista) > 3 else ''}: sin cargas nuevas, ¿violan límites?",
                len(lista))
        de_sin = _escalera_sin_cargas(ws, ctx, project, lista, [c['variacion'] for c in aplicadas], memo, opciones,
                                      comparar)
        for f_, r in de_sin.items():
            por_feeder[f_] = r['resumen']
            if r.get('escalera'):
                if escalera is None:
                    escalera = r['escalera']
                else:
                    escalera['alimentadores'] = list(escalera.get('alimentadores') or []) + list(
                        r['escalera'].get('alimentadores') or [])
    _sin_cargas_de([f for f in sin_cargas if f not in reciben])
    # 042:RF-139 (Nasca, 2026-12-03): DIgSILENT toma el primer alimentador que el oráculo entrega. Antes los recorría en
    # orden alfabético y esperó a LL202 desde las 16:48 mientras el oráculo, en el orden de la orden, entregaba NA102,
    # NA203 y NA205: más de una hora parado con tres alimentadores listos. Usuario: «el oráculo, cuando termina, pasa a
    # DIgSILENT; así estaba hecho».
    pendientes = sorted(por_alim)
    while pendientes:
        f = en_curso.siguiente(pendientes) if en_curso else pendientes[0]
        pendientes.remove(f)
        cs = por_alim[f]
        _avance(f"{f}: escalera con {_cuenta(len(cs), 'carga nueva', 'cargas nuevas')}", 1)   # 042:RF-138
        e_or = en_curso.de(f) if en_curso else de_oraculo.get(f)                       # 087:RF-59
        if e_or and modelo is not None:
            e_or['orden'] = mo.ordenar(modelo, e_or['orden'], {t['nombre']: t for t in e_or.get('tabla') or []})
        comparacion: list[dict] = []
        fila: dict = {}
        tanda = None
        vieja = comparar.get(f)
        de_eval = {'apartar_obras': {f: vieja['variaciones']}, 'conservar': {f: vieja}} if vieja else {}   # 098:RF-36
        if operador.get(f):
            de_eval['operador'] = {f: operador[f]}                                         # 098:RF-44
        traspaso = False
        # 098:RF-21: si el oráculo ya juzgó las transferencias por enlace existente (con bancos encima, 098:RF-25),
        # DIgSILENT ya confirmó las mejores: no se repiten aquí (098:RF-26).
        con_enlaces = not e_or
        registro_escalones: list[dict] = []

        def resuelto(x: Mapping[str, Any]) -> bool:
            # 098:RF-36 (M2): la obra vieja que se queda resuelve el alimentador solo si su fila medida cumple.
            return bool(x.get('elegida') or x.get('ya_cumple') or x.get('conserva') or (x.get('vieja') or {}).get('factible'))

        def evaluar_escalon(desde: int, hasta: int, tope: float | None = None, **extra) -> dict:
            """098:RF-45: un escalón (o un tramo de escalones) entero: el oráculo ordena y filtra los suyos y DIgSILENT
            confirma los mejores por tandas; sin oráculo, DIgSILENT los mide todos, en su orden.

            098:RF-51: ``tope``, el costo de la más barata ya confirmada; si la más barata del oráculo en este escalón
            pasa de él con margen, no puede ganar (RF-46) y DIgSILENT no la mide."""
            nonlocal tanda, comparacion, medidas
            orden = [v for v in (e_or or {}).get('orden') or [] if desde <= eo.escalon(v.escalones) <= hasta]
            nombre_esc = '/'.join(eo.ESCALONES[i] for i in range(max(desde, 0), min(hasta, len(eo.ESCALONES) - 1) + 1))
            reg = {'escalon': nombre_esc, 'oraculo': len(orden), 'confirmadas': 0, 'cumplen': 0}
            minimo = _costo_minimo_del_oraculo(orden, e_or)
            if tope is not None and minimo is not None and minimo > tope * (1.0 + MARGEN_PODA_ESCALON):
                reg.update(resuelve=False, podado=True)
                ctx.log(f'{f}: escalón {nombre_esc}: la más barata del oráculo cuesta {minimo:,.0f} al año, más que la ya '
                        f'confirmada ({tope:,.0f}): no puede ganar y DIgSILENT no la mide (098:RF-51).')
                registro_escalones.append(reg)
                return {}
            listas: list = [None]
            if orden:
                nombres = {v.nombre for v in orden}
                sub = {'orden': orden, 'tabla': [t for t in e_or.get('tabla') or [] if t.get('nombre') in nombres]}
                a_medir_esc = oo.a_confirmar(sub, seleccion.get('tanda') or 1)                 # 087:RF-39
                reg['descartadas'] = len(orden) - len(a_medir_esc)
                listas = oo.tandas(a_medir_esc, seleccion['tanda'])
            fila_e: dict = {}
            for tanda in listas:
                ctx.check_cancel()
                r_e = obras_escalera(ws, ctx, project, [f], cargas_activas=todas_las_cargas,
                                     aplicar=False, basta_una=True, memo=memo, por_alternativas=True, **opciones,
                                     **de_eval, escalones=(desde, hasta), **extra,
                                     **({'variantes_de': {f: tanda}} if tanda else {}))
                fila_e = next(iter(r_e.get('alimentadores') or []), {})
                medidas_t = [t for t in fila_e.get('tabla') or [] if not t.get('no_aplicada')]
                reg['confirmadas'] += len(medidas_t)
                reg['cumplen'] += sum(1 for t in medidas_t if t.get('factible'))
                if e_or and tanda and not fila_e.get('conserva'):
                    comparacion += _lo_predicho_y_lo_medido(fila_e, e_or)
                    medidas += _variantes_medidas(project, f, fila_e, tanda or [], e_or)       # 087:RF-17
                if resuelto(fila_e):
                    break                                                                      # 087:RF-3
            reg['resuelve'] = resuelto(fila_e)
            # 098:RF-45: resuelto por la obra que ya tenía aplicada, no por una de este escalón. Pisco (2026-11-25): el
            # Registro decía «cumplen 0; cumple» y parecía que el escalón daba por buena una variante que no cumplía.
            por_la_aplicada = reg['resuelve'] and not reg['cumplen'] and not fila_e.get('elegida') and not fila_e.get('ya_cumple')
            ctx.log(f"{f}: escalón {nombre_esc}: " + (f"el oráculo dio {_cuenta(reg['oraculo'], 'candidata', 'candidatas')} y descartó "
                                                      f"{reg.get('descartadas', 0)} (ni cumplen ni son de las más cercanas); "
                                                      if orden else '')
                    + f"DIgSILENT midió {reg['confirmadas']} y cumplen {reg['cumplen']}"
                    + ('; ninguna de este escalón cumple, pero la obra ya aplicada sí: se busca una más barata'
                       if por_la_aplicada else '; cumple: candidata por coste' if reg['resuelve'] else '; ninguna cumple')
                    + ' (098:RF-45).')
            registro_escalones.append(reg)
            return fila_e

        # 098:RF-45: bancos, sección y terna, cada uno entero; después la transferencia; después el nivel y el regulador.
        # Nada se salta, y la obra integral solo llega con todos evaluados. 098:RF-46: usuario (2026-11-07), «el coste
        # es lo que manda»: se evalúan todos los escalones y se elige la más barata de las que cumplen, de cualquiera.
        def costo_de(x: Mapping[str, Any]) -> float:
            if x.get('ya_cumple'):
                return 0.0
            e = x.get('elegida')
            nombre_e = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
            fila_t = next((t for t in x.get('tabla') or [] if t.get('nombre') == nombre_e), {})
            # 098:RF-46 con RF-36: el escalón que trae una obra propia cuesta lo que ella; la ya aplicada, solo el que no
            # trae ninguna (o la conserva). Pisco (2026-11-25), AL209: todos salían con el costo de la aplicada (339 017)
            # y ganaba el de bancos, sin obra: la terna medida, más barata, nunca se comparaba.
            if x.get('conserva') or (not nombre_e and (x.get('vieja') or {}).get('factible')):
                fila_t = x.get('vieja') or fila_t
            c = fila_t.get('costo_anual')
            return float(c) if isinstance(c, (int, float)) else float('inf')

        candidatas: list[tuple[float, int, dict, bool, Any]] = []

        def tope_actual() -> float | None:
            """098:RF-51: el costo de la más barata ya confirmada, si alguna lo tiene.

            042:RF-125: si alguna confirmada llega al periodo, solo esas: una más barata que no llega no gana a otra que
            sí, y no puede podar el escalón donde está."""
            fuera = relegadas_por_plazo([c[2] for c in candidatas])
            costos = [c[0] for c, r in zip(candidatas, fuera, strict=True) if not r and c[0] not in (float('inf'),)]
            return min(costos) if costos else None
        for i in range(0, eo.ESCALON_TRANSFERENCIA):
            de_i = evaluar_escalon(-1 if i == 0 else i, i, tope=tope_actual())
            if de_i.get('ya_cumple'):
                candidatas.append((0.0, len(candidatas), de_i, False, tanda))
                break                                                   # sin obra: nada puede costar menos
            if resuelto(de_i):
                candidatas.append((costo_de(de_i), len(candidatas), de_i, False, tanda))
            fila = fila or de_i
        if not any(c[2].get('ya_cumple') for c in candidatas):
            # 087:RF-31: la transferencia de carga, siempre desde una maniobra (098:RF-11), y la del operador (098:RF-44).
            de_t = evaluar_escalon(eo.ESCALON_TRANSFERENCIA, eo.ESCALON_TRANSFERENCIA, tope=tope_actual(), traspaso=True,
                                   con_enlaces=con_enlaces)
            if resuelto(de_t):
                candidatas.append((costo_de(de_t), len(candidatas), de_t, True, None))
            # 087:RF-41: el cambio de nivel y el regulador; el oráculo no modela el paso a 22,9 kV y DIgSILENT lo mide.
            de_n = evaluar_escalon(eo.ESCALON_NIVEL, len(eo.ESCALONES) - 1, tope=tope_actual(),
                                   **({'sin_oraculo': True} if e_or else {}))
            if resuelto(de_n):
                candidatas.append((costo_de(de_n), len(candidatas), de_n, False, None))
        ok = bool(candidatas)
        if candidatas:
            # 042:RF-125: la que llega al periodo de corto plazo antes que la más barata que no llega (098:RF-37), como
            # dentro de cada escalón; si ninguna llega, la más barata (098:RF-46).
            relegada = dict(zip((c[1] for c in candidatas), relegadas_por_plazo([c[2] for c in candidatas]), strict=True))
            costo_g, _i, fila, traspaso, tanda = min(candidatas, key=lambda c: (relegada[c[1]], c[0], c[1]))
            e_g = fila.get('elegida')
            nombre_g = (e_g.get('nombre') if isinstance(e_g, dict) else e_g) or (
                f"la obra ya aplicada «{(fila.get('vieja') or {}).get('nombre')}»" if (fila.get('vieja') or {}).get('factible')
                else 'sin obra')
            ctx.log(f"{f}: entre {_cuenta(len(candidatas), 'escalón que cumple', 'escalones que cumplen')} se elige la más barata: "
                    f"{nombre_g}"
                    + (f', {costo_g:,.0f} al año' if costo_g not in (0.0, float('inf')) else '') + ' (098:RF-46).')
        if candidatas:
            # 042:RF-58 con 098:RF-46: las de todos los escalones que cumplen, por costo y con la elegida marcada; cada
            # escalón guardaba las suyas y la última pisaba a las demás (Pisco, 2026-11-25, PA217).
            combinadas = _alternativas_de_los_escalones([c[2] for c in candidatas], fila)
            if combinadas:
                fila['alternativas'] = combinadas
                if getattr(ws, 'out_dir', None) is not None:
                    _guardar_alternativas_escalera(ws, project, f, combinadas)
        for alt in fila.get('alternativas') or []:
            ctx.log(f"{f}: alternativa {alt['numero']}: {alt['nombre']}, {alt['costo_anual']:,.0f} al año"
                    + (' (la que se aplica)' if alt['elegida'] else '') + ' (042:RF-58).')
        sustitucion = None
        if vieja:
            # 098:RF-36: con la vieja medida fuera; se cambia solo si la nueva cumple y cuesta menos, y si falla, se repone.
            e = fila.get('elegida')
            nombre_n = str(e.get('nombre') if isinstance(e, dict) else e) if e else None
            hallada = next((v for v in (tanda or ()) if v.nombre == nombre_n), None)
            sustitucion = _sustituir(ws, ctx, project, f, vieja, fila, lambda sust: obras_escalera(
                ws, ctx, project, [f], cargas_activas=todas_las_cargas, aplicar=True, basta_una=True,
                memo=memo, solo={f: nombre_n}, traspaso=traspaso, con_enlaces=con_enlaces, **opciones,
                apartar_obras={f: vieja['variaciones']}, sustituir={f: sust},
                huellas={f: fila.get('huella_eleccion')},
                **({'variantes_de': {f: [hallada]}} if hallada is not None else {})), anio_casos)
            ok = sustitucion['ok']
            hecha = sustitucion.get('hecha')
            if hecha is not None:
                elegidas[f] = sustitucion['sustituta']
                for de_f in hecha.get('alimentadores') or []:
                    de_f['alternativas'] = fila.get('alternativas') or []
                if escalera is None:
                    escalera = hecha
                else:
                    escalera['alimentadores'] = list(escalera.get('alimentadores') or []) + list(
                        hecha.get('alimentadores') or [])
        elif fila.get('elegida') and not fila.get('ya_cumple'):
            e = fila['elegida']                       # el nombre de la variante (escalera_optima.elegir)
            elegidas[f] = str(e.get('nombre') if isinstance(e, dict) else e)
            # 042:RF-48: enseguida: si DIgSILENT cae después, lo resuelto queda, y el siguiente se mide con esta obra.
            ctx.check_cancel()
            # La que halló la bayesiana no está en la lista de la escalera: se aplica la misma que se midió (087).
            hallada = next((v for v in (tanda or ()) if v.nombre == elegidas[f]), None)
            hecha = obras_escalera(ws, ctx, project, [f], cargas_activas=todas_las_cargas, aplicar=True,
                                   basta_una=True, memo=memo, solo={f: elegidas[f]}, traspaso=traspaso,
                                   con_enlaces=con_enlaces, **opciones, huellas={f: fila.get('huella_eleccion')},
                                   **({'variantes_de': {f: [hallada]}} if hallada is not None else {}))
            for de_f in hecha.get('alimentadores') or []:
                de_f['alternativas'] = fila.get('alternativas') or []            # 042:RF-58: las de la evaluación
            if escalera is None:
                escalera = hecha
            else:
                escalera['alimentadores'] = list(escalera.get('alimentadores') or []) + list(hecha.get('alimentadores') or [])
        from ...adaptadores.informes import ETIQUETA_PREVIO, ETIQUETA_SIN_COMPARACION

        aparte: dict[str, Any] = {'deficit_previo': None, 'sin_comparacion': None}
        for clase, clave, etiqueta in (('previo', 'deficit_previo', ETIQUETA_PREVIO),         # 042:RF-64
                                       ('sin_comparacion', 'sin_comparacion', ETIQUETA_SIN_COMPARACION)):   # 042:RF-68
            barras_bajas = _barras_de(fila.get('bajo_limite'), clase) if ok else []
            if not barras_bajas:
                continue
            ctx.check_cancel()
            ctx.log(f"{f}: {_cuenta(len(barras_bajas), 'barra baja', 'barras bajas')}, {etiqueta}; se evalúa su obra, aparte de la de la carga (042:RF-64).")
            previo = obras_escalera(ws, ctx, project, [f], cargas_activas=todas_las_cargas, aplicar=False,
                                    basta_una=True, memo=memo, por_alternativas=True, previas={f: barras_bajas},
                                    etiqueta_previas=etiqueta, **opciones)
            de_previo = next(iter(previo.get('alimentadores') or []), {})
            aparte[clave] = {'barras': barras_bajas, 'alternativas': de_previo.get('alternativas') or []}
            for alt in aparte[clave]['alternativas']:
                ctx.log(f"{f}, {etiqueta}: alternativa {alt['numero']}: {alt['nombre']}"
                        + (f", {alt['costo_anual']:,.0f} al año" if alt.get('costo_anual') is not None else '') + ' (042:RF-65).')
        if ok and not fila.get('conserva'):
            # 098:RF-39, RF-40: con la de corto plazo puesta, el año en que vuelve a salir de límites; su obra no se busca.
            # 098:RF-40: un fallo al buscarlo no deja sin la obra de hoy: se dice.
            corto = (fila.get('obras_elegida') if fila.get('elegida') and not fila.get('ya_cumple')
                     else (vieja or {}).get('obras') or [])
            aparte['vuelve_a_fallar'] = _anio_de_problemas(ws, ctx, project, f, corto, memo, opciones,
                                                           fila.get('elegida') or (vieja or {}).get('nombre'))
            probados = ((memo or {}).get('oraculo_prep') or {}).get('bancos_probados', {}).get(f)
            if probados:                                                                   # 098:RF-41
                aparte['bancos_probados'] = probados
                _anotar_en_la_elegida(ws, project, f, fila.get('elegida'), 'bancos_probados', probados)
        aparte['escalones'] = registro_escalones                                        # 098:RF-45
        por_feeder[f] = {'cargas': len(cs), 'kw': round(sum(float(c.get('kw') or 0) for c in cs), 1), 'cumple': ok, **aparte,
                         'alternativas': fila.get('alternativas') or [],                     # 042:RF-77
                         'ya_cumple': bool(fila.get('ya_cumple')), 'bajo_limite': fila.get('bajo_limite')}
        if sustitucion is not None:                                               # 098:RF-36
            por_feeder[f]['sustituida'] = {k: v for k, v in sustitucion.items() if k != 'hecha'}
        if e_or:
            por_feeder[f]['oraculo'] = {'comparacion': comparacion, 'bayesiana': e_or.get('bayesiana'), 'pareto': e_or.get('pareto'),
                                        'perdidas_energia': e_or.get('perdidas_energia'), 'ya_cumple': e_or.get('ya_cumple'),
                                        'margen': e_or.get('margen'), 'margen_con_obra': e_or.get('margen_con_obra')}
        # 086:RF-50: las cargas caben, lo que no siempre deja al alimentador entero dentro de sus límites.
        resto_bajo = ' El alimentador sigue con barras bajo el límite: vea sus avisos.' if queda_deficit(fila.get('bajo_limite')) else ''
        ctx.log(f"{f}: {_cuenta(len(cs), 'carga', 'cargas')}, {por_feeder[f]['kw'] / 1000:.2f} MW: "
                + ((f'cumple transfiriendo o trasladando carga a un vecino (087:RF-31).{resto_bajo}' if traspaso else
                    f'cumple con bancos, sección o terna (042:RF-24).{resto_bajo}') if ok else
                   'ni la escalera ni transferir o trasladar a un vecino bastan: va al alimentador nuevo o a la SET nueva '
                   '(042:RF-24, 087:RF-31).'))
        (cumplen if ok else resto).append(f)
    if en_curso is not None:
        de_oraculo = en_curso.alimentadores()                                          # 087:RF-59: ya terminó
    _sin_cargas_de([f for f in sin_cargas if f in reciben])                            # 098:RF-44
    _avance('Confirmación conjunta del sistema', 1)                                    # 042:RF-138
    # 087:RF-45 a RF-47: todo el sistema junto; si no cumple, se rehace solo la obra del alimentador afectado, ahora con
    # las cargas nuevas de los demás activas, y se confirma otra vez. Como mucho RONDAS_CONJUNTO: no se insiste.
    conjunto = confirmar_conjunto(ws, ctx, project, feeders, memo=memo, esperadas=elegidas, **opciones)
    conjunto, escalera = _rondas_del_conjunto(ws, ctx, project, feeders, conjunto, por_alim=por_alim, elegidas=elegidas,
                                              todas_las_cargas=todas_las_cargas, memo=memo, opciones=opciones,
                                              por_feeder=por_feeder, escalera=escalera)
    if not conjunto.get('cumple') and conjunto.get('no_converge'):
        # 087:RF-72: mientras la conjunta no converja, el alimentador cuya carga sola tampoco converge no cumple.
        for f, cs in por_alim.items():
            if cs and str(cs[0].get('variacion')) in solas:
                por_feeder.setdefault(f, {}).update(cumple=False, primera_carga=cs[0].get('sed'))
                ctx.log(f"{f}: «Con proyecto» no cumple mientras la confirmación conjunta no converja; su escalera empezó "
                        f"por {cs[0].get('sed')}, que sola tampoco converge (087:RF-72).")
    for f, cs in por_alim.items():
        if cs and str(cs[0].get('variacion')) in solas:
            por_feeder.setdefault(f, {}).setdefault('primera_carga', cs[0].get('sed'))
    shutil.rmtree(memo['dir_base'], ignore_errors=True)                               # 087:RF-28
    mo.anadir(_ruta_de_medicion('variantes_medidas.jsonl'), medidas)                  # 087:RF-17
    campos = ('sed', 'alimentador', 'kw', 'kvar', 'barra', 'variacion', 'tramo_partido', 'lat', 'lon')
    orden = sn.orden_de_cargas(aplicadas)
    return {'project': project.strip(), 'orden': [{k: c.get(k) for k in campos} for c in orden],
            'caben': sum(len(por_alim[f]) for f in cumplen), 'por_alimentador': por_feeder, 'escalera': escalera,
            'a_set_nueva': [{k: c.get(k) for k in campos} for f in resto for c in por_alim[f]],
            'metodo': 'oraculo' if de_oraculo else 'escalera', 'conjunto': conjunto,       # 087:RF-45
            'oraculo': {k: seleccion.get(k) for k in ('flujos', 'oraculo_s')},
            'etapas': _plan_de_etapas(de_oraculo)}                                    # 087:RF-14, RF-15


def optimizar_con_proyecto(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                           anio_casos: int | None = None, tipo_cambio: float | None = None,
                           capex: str | None = None, cargas: list[str] | None = None) -> dict:
    """Cuántas cargas nuevas caben en la red existente con la escalera, y cuáles no (042:RF-1 a RF-4).

    De mayor a menor potencia (usuario, 2026-10-31), se busca por bisección el mayor número k de
    cargas con el que la escalera de la 025 encuentra obra para todos los alimentadores, midiendo
    sin aplicar; después se aplica la escalera de esas k, con las demás apartadas. Las que quedan
    van a la SET nueva (RF-3, RF-5 en adelante). En NA293 + NA295 (2026-10-31) la escalera con
    las 37 a la vez no encontraba ninguna variante y no quedaba nada aplicado.
    """
    CRECIMIENTO_DEL_TRABAJO.clear()             # 098:RF-49: una vez por corrida, nunca de otra anterior
    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion import set_nueva as sn

    marcados = {clave_codigo(f) for f in feeders}
    pedidas = cargas
    cargas = [c for c in _cargas_nuevas_aplicadas(ws, project)
              if clave_codigo(c.get('alimentador')) in marcados and c.get('variacion')]
    if pedidas:
        # 063:RF-23, RF-24: la evaluación de la conexión de una carga cuenta solo esa; las demás se
        # apartan. <código> (2026-11-01): la de <sitio> contaba 4, con su copia del bloque mal ubicada.
        claves = {clave_codigo(n) for n in pedidas}
        cargas = [c for c in cargas if clave_codigo(c.get('sed')) in claves]
        if not cargas:
            raise UserError('No están aplicadas en los alimentadores marcados: ' + ', '.join(pedidas) + '.')
    if not cargas:
        raise UserError('Ningún alimentador marcado tiene cargas nuevas aplicadas: no hay nada que optimizar.')
    orden = sn.orden_de_cargas(cargas)
    opciones = {'anio_casos': anio_casos, 'tipo_cambio': tipo_cambio, 'capex': capex}
    memo: dict = {}
    try:
        return _optimizar_con_oraculo(ws, ctx, project, feeders, orden, opciones, memo)
    except _SinOraculo as exc:
        ctx.log(f'El oráculo no puede ({exc}): se busca en DIgSILENT como en la 042 (052:RF-8).')
    ctx.log(f'{len(orden)} cargas nuevas, de mayor a menor potencia: se busca cuántas caben en la red '
            'existente con la escalera de obras (042:RF-1).')

    def cabe(k: int) -> bool:
        ctx.check_cancel()
        r = obras_escalera(ws, ctx, project, feeders, cargas_activas=[c['variacion'] for c in orden[:k]],
                           aplicar=False, basta_una=True, memo=memo, **opciones)
        ok = all(f.get('elegida') or f.get('ya_cumple') for f in r.get('alimentadores') or [])
        ctx.log(f"Con las {k} mayores ({orden[k - 1]['sed']} la menor): "
                f"{'hay obra que cumple' if ok else 'ninguna variante cumple'} (042:RF-2).")
        return ok

    k, pruebas = sn.cuantas_caben(len(orden), cabe)
    escalera = None
    if k:
        ctx.log(f'Caben {k} de {len(orden)}: se aplica su escalera en «Con proyecto» (042:RF-4).')
        escalera = obras_escalera(ws, ctx, project, feeders, cargas_activas=[c['variacion'] for c in orden[:k]],
                                  aplicar=True, memo=memo, **opciones)
    resto = orden[k:]
    if resto:
        ctx.log(f"{_cuenta(len(resto), 'carga no cabe en la red existente y va', 'cargas no caben en la red existente y van')} a la SET nueva: "
                f"{', '.join(str(c['sed']) for c in resto)} (042:RF-3).")
    campos = ('sed', 'alimentador', 'kw', 'kvar', 'barra', 'variacion', 'tramo_partido', 'lat', 'lon')
    return {'project': project.strip(), 'orden': [{k_: c.get(k_) for k_ in campos} for c in orden],
            'caben': k, 'pruebas': pruebas, 'escalera': escalera,
            'a_set_nueva': [{k_: c.get(k_) for k_ in campos} for c in resto]}


def _pinn_promovido():
    """La PINN promovida, o None. 086:RF-15: también en la edición de producto (usuario, 2026-11-13)."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios
    from ...adaptadores.digital_twin.oraculo import cargar

    return cargar(BuferEpisodios())


class _SinOraculo(Exception):
    """El oráculo no puede hacer la búsqueda: se hace en DIgSILENT (052:RF-8)."""


def _preparar_oraculo(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], orden: list[dict], comun: dict) -> dict:
    """El oráculo de «Con proyecto» y las variantes de cada alimentador, de una sola lectura (052:RF-1, 087:RF-1)."""
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion import obras_integrales as oi
    from ...adaptadores import optimizacion_oraculo as oo
    from ...aplicacion.demanda_medida import clave_codigo

    p, perfil, lectura = comun['p'], comun['perfil'], comun['lectura']
    valle = comun.get('valle')
    ajustes = dict(perfil.get('escalera') or {})
    de = {clave_codigo(f): f for f in feeders}
    barras: dict[str, list[str]] = {f: [] for f in feeders}
    bancos_probados: dict[str, dict] = {}                                              # 098:RF-41
    for c in orden:
        f = de.get(clave_codigo(c.get('alimentador')))
        if f and c.get('barra') and str(c['barra']) not in barras[f]:
            barras[f].append(str(c['barra']))
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': comun['anio_casos'],
            'native_action_context': native_action_context(ws, project, feeders, 'obras'),
            'feeders': list(feeders), 'barras': barras, 'tension_min_pu': p.tension_min_pu,
            'cargabilidad_max_pct': p.cargabilidad_max_pct,                           # 087:RF-5
            'nuevas': [{k: c.get(k) for k in ('sed', 'variacion', 'barra', 'alimentador', 'kw', 'kvar')}
                       for c in orden]}
    rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', plan, nombre='oraculo_datos', args=('--oraculo-datos',))
    if datos.get('error'):
        raise UserError(datos['error'])
    if rc or not datos.get('grafo'):
        raise _SinOraculo('no se pudo leer el grafo de «Con proyecto»')
    por_var = {str(n.get('variacion')): n for n in datos.get('nuevas') or []}
    nuevas = []
    for c in orden:
        n = por_var.get(str(c.get('variacion')))
        f = de.get(clave_codigo(c.get('alimentador')))
        if n is None or not n.get('nodo') or f is None:
            raise _SinOraculo(f"sin la carga nueva {c.get('sed')} en el grafo")
        media = ((datos.get('alimentadores') or {}).get(f) or {}).get('media') or {}
        nuevas.append({**n, 'alimentador': f, 'barra': media.get(str(c.get('barra')), str(c.get('barra')))})
    tipos_lista = lectura.get('tipos') or []
    # 052:RF-17: el PINN promovido como segundo oráculo; sin él, sin GPU o si falla, el físico.
    pinn = None
    try:
        pinn = _pinn_promovido()
        if pinn is not None:
            from ...adaptadores.digital_twin.benchmark_fisico import comprobar_dominio

            # 045:RF-9: antes de inferir; fuera de lo validado decide la física, y se dice por qué.
            dominio = comprobar_dominio(datos['grafo'], {'dominio': pinn.dominio})
            if dominio['dentro']:
                pinn.predecir(datos['grafo'])
            else:
                ctx.log('PINN fuera de su dominio (' + '; '.join(dominio['bloqueos'][:3]) + '): decide el flujo físico.')
                pinn = None
    except Exception as exc:  # noqa: BLE001 - se dice y decide el flujo físico
        ctx.log(f'PINN no disponible ({exc}): decide el flujo físico (052:RF-17).')
        pinn = None
    ctx.log('Oráculos: ' + ('PINN promovido dentro de su dominio y flujo físico' if pinn is not None
                           else 'flujo físico') + ' (052:RF-17).')
    ora = oo.Oraculo(datos['grafo'], nuevas,
                     tipos={str(t.get('nombre')): t.get('datos') or {} for t in tipos_lista}, pinn=pinn)
    if not ora.medir([], 0).converge:
        raise _SinOraculo('el flujo del oráculo no converge sin obras')
    if ora.desvio:                                                                     # 098:RF-30
        ctx.log(f"Oráculo frente a DIgSILENT en {ora.desvio['barras']} barras de media: desvío medio "
                f"{ora.desvio['medio_pu']:+.4f} p.u., máximo {ora.desvio['max_pu']:+.4f} p.u.; cada barra se corrige "
                f"con lo medido, {ora.desvio.get('proporcion', 0)} por la proporción de su caída desde su fuente y "
                f"{ora.desvio.get('desplazamiento', 0)} por diferencia (098:RF-30, 087:RF-67).")
    # RF-14: los sorteos por la cadena de Markov de la curva de cabecera del año.
    instantes: dict = {}
    for f, curva in (comun.get('curvas') or {}).items():
        for t, kw in curva:
            instantes.setdefault(t, {})[f] = kw
    maximas = {f: float((comun['objetivos'].get(f) or {}).get('kw') or 0) for f in feeders}
    # El oráculo sortea como mucho ``escalera.sorteos_oraculo`` (50); DIgSILENT confirma con los suyos.
    n_sorteos = min(p.sorteos, int(ajustes.get('sorteos_oraculo') or 50))
    try:
        markov = oo.sorteos_markov(sorted(instantes.items(), key=lambda x: x[0]), maximas, n_sorteos, p.semilla,
                                   int(ajustes.get('niveles_markov') or oo.NIVELES_MARKOV))
    except ValueError as exc:                                                     # 042:RF-42
        ctx.log(f'Sin cadena de Markov ({exc}): el oráculo juzga solo la máxima (042:RF-42).')
        markov = {'sorteos': [], 'transicion': [], 'estacionaria': [], 'niveles': 0}
    factores = [sum(x['factores'].values()) / len(x['factores']) for x in markov['sorteos']]
    alims = []
    kvar = comun['kvar']
    for f in feeders:
        d = (datos.get('alimentadores') or {}).get(f)
        if not d or not any(c['alimentador'] == f for c in nuevas):
            continue
        kv = float(((lectura.get('alimentadores') or {}).get(f) or {}).get('kv') or 0)
        banco = (min(kvar.items(), key=lambda par: abs(float(par[0]) - kv))[1] if kvar and kv else None)
        existen = set(d.get('existen') or ())
        de_f = [c for c in nuevas if c['alimentador'] == f]
        cargas_f = [_carga_para_escalera(c['barra'], existen, d) for c in de_f]
        # 063:RF-25: el banco de una carga en un NODE_T_ va en la barra existente de su tramo.
        con_banco = sorted({x['barra'] for x in cargas_f if x['existe']})
        # 087:RF-55 a RF-57: la bayesiana y el NSGA-II prueban bancos en todo el alimentador, no solo en la barra de
        # la carga (AL299, 2026-11-06); el valle y la escalera de siempre siguen con la de la carga.
        en_todo = con_banco
        if banco and d.get('barras_media'):
            cand = oo.barras_candidatas(ora, f, len(nuevas), con_banco, d['barras_media'], banco,
                                        int(ajustes.get('candidatas_banco') or oo.CANDIDATAS_BANCO))
            en_todo = cand['barras']
            ctx.log(f"{f}: bancos candidatos en {len(en_todo)} de {cand['media']} barras de media del alimentador"
                    + (f" (las que más suben la tensión de sus cargas con el oráculo; {cand['descartadas']} fuera)"
                       if cand['descartadas'] else '') + ': ' + ', '.join(en_todo[:40])
                    + (' …' if len(en_todo) > 40 else '') + ' (087:RF-55 a RF-57).')
        # 073:RF-19: cuántos módulos prueba la escalera lo dice el valle, no una cifra.
        tope_valle = oo.modulos_en_valle(ora, con_banco, banco, valle, p, k=len(nuevas), alimentador=f,
                                         tope=p.modulos_max) if banco else None
        modulos_valle = tope_valle['modulos'] if tope_valle else None
        if tope_valle and tope_valle.get('aviso'):
            ctx.log(f"{f}: {tope_valle['aviso']} (073:RF-19).")
        # 098:RF-41: y mientras el oráculo vea que la barra peor mejora; se dice hasta cuántos y por qué se paró.
        mejora = oo.modulos_por_mejora(ora, con_banco, banco, valle, p, k=len(nuevas), alimentador=f,
                                       tope=p.modulos_max) if banco else None
        if mejora:
            modulos_valle = mejora['modulos'] if modulos_valle is None else min(int(modulos_valle), mejora['modulos'])
            ctx.log(f"{f}: bancos de {banco:g} kvar probados hasta {modulos_valle} módulos por barra: "
                    f"{mejora['motivo']} (098:RF-41).")
            bancos_probados[f] = {'modulos': modulos_valle, 'motivo': mejora['motivo'], 'kvar': banco}
        vs, av = eo.variantes(f, kv, d['troncal'], cargas_f, tipos_lista, p, banco_kvar=banco,
                              fuera_desde=d.get('fuera_desde'), modulos_valle=modulos_valle,
                              evidencia=not (tope_valle or {}).get('por_tope'),
                              sobrecargados=d.get('sobrecargados'))                   # 087:RF-5
        for aviso in av:
            ctx.log(aviso)
        # 094:RF-4, RF-5: los bancos según el perfil de cada alimentador, como una variante más que DIgSILENT confirma.
        # 094:RF-19: PA217 (Pisco, 2026-12-02): la variante de bancos según el perfil, de un módulo por barra hasta 1,0 p.u.,
        # sin el tope de la empresa ni la demanda media, se ponía la primera y mandaba (RF-18, retirado): 14 bancos de
        # 450 kvar en lugar de pasar a la sección y la terna. Los bancos solo salen del escalón de la escalera, con sus
        # módulos y comprobados con la demanda media (042:RF-128, 073:RF-42); si no bastan, sigue la escalera.
        por_enlace, av_e = oi.variantes_por_enlace(f, d.get('enlaces') or [], p)        # 098:RF-21
        for aviso in av_e:
            ctx.log(aviso)

        def costo(v, perdidas_kw, f=f):
            try:
                return eo.costo(v, comun['costos'], p, perdidas_kw=perdidas_kw,
                                factor_perdidas=comun['perdidas'].get(f))['costo_anual']
            except eo.EscaleraError:
                return None
        indices = [i for i in ((d.get('indices') or {}).get(c['barra']) for c in de_f) if i is not None]
        tramos = list(d['troncal'][:max(indices) + 1]) if indices else []
        # 063:RF-32: con el camino eléctrico de cada carga, el oráculo prueba sobre él.
        por_camino = {t['nombre']: t for c in de_f for t in ((d.get('caminos') or {}).get(c['barra']) or [])}
        if por_camino:
            tramos = list(por_camino.values())
        corrientes = [float(t['corriente_a']) for t in tramos if t.get('corriente_a') is not None]
        aptos = eo.secciones_aptas(tipos_lista, kv, max(corrientes) if corrientes else None, p)   # 063:RF-27, 042:RF-97
        espacio = oo.Espacio(f, en_todo, banco,
                             modulos_valle if modulos_valle is not None
                             else p.modulos_max if p.modulos_max is not None else eo.MODULOS_SIN_VALLE, tramos,
                             [{'nombre': t['nombre'], 'origen': t.get('origen') or 'proyecto',
                               'proyecto': t.get('proyecto') or ''} for t in aptos], p.ternas,
                             eo.tipos_de_terna(tipos_lista, kv, p)) if (tramos or banco) else None   # 042:RF-98
        if por_enlace:
            # 098:RF-25, RF-26: el oráculo juzga cada maniobra con la máxima, descarta lo que no sirve y, sobre la
            # topología de las mejores, vuelve a buscar desde los bancos; lo que sale compite por costo con lo demás.
            extra, r_t = oo.transferencias_con_oraculo(
                ora, oo.Alimentador(f, vs, costo, espacio), por_enlace, len(nuevas), p, valle=valle, semilla=p.semilla,
                confirmar=int(ajustes.get('transferencias_a_confirmar') or oo.TRANSFERENCIAS_A_CONFIRMAR),
                evaluaciones_bayes=int(ajustes.get('evaluaciones_transferencia') or oo.EVALUACIONES_CON_TRANSFERENCIA))
            vs = list(vs) + extra
            ctx.log(f"{f}: el oráculo genera {_cuenta(r_t['generadas'], 'transferencia', 'transferencias')} por enlace existente, descarta "
                    f"{len(r_t['descartadas'])}"
                    + (' (' + '; '.join(f"{x['nombre']}: {x['motivo']}" for x in r_t['descartadas'][:5]) + ')'
                       if r_t['descartadas'] else '')
                    + f", deja {len(r_t['pasan'])} y combina {r_t['combinadas']} con la escalera, en {r_t['flujos']} "
                    'flujos (098:RF-25, RF-26).')
        alims.append(oo.Alimentador(f, vs, costo, espacio))
    opciones_eleccion = {'evaluaciones_bayes': int(ajustes.get('evaluaciones_bayes') or oo.EVALUACIONES_BAYES),
                         'permutaciones': int(ajustes.get('permutaciones_shapley') or oo.PERMUTACIONES_SHAPLEY),
                         'semilla': p.semilla, 'valle': valle}
    return {'p': p, 'valle': valle, 'ora': ora, 'alims': alims, 'factores': factores, 'markov': markov,
            'bancos_probados': bancos_probados,
            'opciones_eleccion': opciones_eleccion, 'ajustes': ajustes}


class _SeleccionEnCurso:
    """087:RF-59: la elección del oráculo en un hilo aparte (solo CPU) mientras DIgSILENT trabaja: cada alimentador queda
    listo en cuanto se elige y quien confirma lo espera solo a él. Usuario (2026-11-25): «cuando el oráculo termina le pasa
    a DIgSILENT; así van avanzando casi en paralelo, ya son diferentes motores».

    Si el oráculo falla a mitad, los que faltan quedan sin elección y DIgSILENT los mide todos (087:RF-4); la cancelación
    del trabajo se devuelve a quien espera."""

    def __init__(self, ctx: JobContext, tanda: int, elegir: Callable[..., dict], t0: float, flujos: Callable[[], int]):
        import threading

        self.tanda = tanda
        self._ctx, self._flujos, self._t0 = ctx, flujos, t0
        self._listos: dict[str, dict | None] = {}
        self._cond = threading.Condition()
        self._fin = False
        self._error: BaseException | None = None
        self._hilo = threading.Thread(target=self._correr, args=(elegir,), name='oraculo_obras', daemon=True)
        self._hilo.start()

    def _correr(self, elegir: Callable[..., dict]) -> None:
        from .jobs import JobCancelled

        try:
            elegir(self._listo)
            self._ctx.log(f'Oráculo: {self._flujos()} flujos en {time.monotonic() - self._t0:.0f} s; DIgSILENT '
                          'confirma cada alimentador en cuanto el oráculo lo elige (087:RF-1, RF-59).')
        except JobCancelled as exc:
            self._error = exc
        except Exception as exc:  # noqa: BLE001 - 087:RF-4: sin oráculo se mide en DIgSILENT
            self._ctx.log(f'El oráculo no puede ({exc}): se miden en DIgSILENT los que falten (087:RF-4).')
        finally:
            with self._cond:
                self._fin = True
                self._cond.notify_all()

    def _listo(self, alimentador: str, eleccion: dict | None) -> None:
        with self._cond:
            self._listos[alimentador] = eleccion
            self._cond.notify_all()

    def de(self, alimentador: str) -> dict | None:
        """La elección de ``alimentador``, esperando solo a que el oráculo la tenga (o termine)."""
        with self._cond:
            while alimentador not in self._listos and not self._fin:
                self._cond.wait(timeout=5.0)
                self._ctx.check_cancel()
            if self._error is not None:
                raise self._error
            return self._listos.get(alimentador)

    def siguiente(self, pendientes: Sequence[str]) -> str:
        """042:RF-139: de ``pendientes``, el primero que el oráculo entregó; si ninguno está listo, espera al primero que
        llegue. Si el oráculo terminó sin alguno, el primero de la lista (087:RF-4: DIgSILENT lo mide sin elección)."""
        with self._cond:
            while True:
                listo = next((f for f in self._listos if f in pendientes), None)
                if listo is not None:
                    return listo
                if self._fin:
                    if self._error is not None:
                        raise self._error
                    return pendientes[0]
                self._cond.wait(timeout=5.0)
                self._ctx.check_cancel()

    def alimentadores(self) -> dict[str, dict]:
        self._hilo.join()
        if self._error is not None:
            raise self._error
        return {f: e for f, e in self._listos.items() if e is not None}

    def get(self, clave: str, defecto: Any = None) -> Any:
        if clave == 'tanda':
            return self.tanda
        if clave == 'flujos':
            return self._flujos()
        if clave == 'oraculo_s':
            return round(time.monotonic() - self._t0, 1)
        if clave == 'alimentadores':
            return self.alimentadores()
        return defecto

    def __getitem__(self, clave: str) -> Any:
        return self.get(clave)


def _seleccion_por_oraculo(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], aplicadas: list[dict],
                           opciones: dict, memo: dict, en_segundo_plano: bool = False) -> dict | _SeleccionEnCurso:
    """087:RF-1, RF-4: el orden de medir cada alimentador; vacío si el oráculo no puede, y entonces mide DIgSILENT todo.

    087:RF-59: con ``en_segundo_plano`` la lectura de la red se hace aquí (usa DIgSILENT) y la elección sigue en un hilo
    (:class:`_SeleccionEnCurso`) mientras DIgSILENT confirma lo que ya está elegido."""
    import threading

    from ...adaptadores import optimizacion_oraculo as oo
    from ...aplicacion import set_nueva as sn

    from .jobs import JobCancelled

    t0 = time.monotonic()
    try:
        comun = obras_escalera(ws, ctx, project, feeders, memo=memo, solo_comun=True, **opciones)
        if 'p' not in comun:
            raise _SinOraculo('ningún alimentador marcado tiene cargas nuevas')
        prep = _preparar_oraculo(ws, ctx, project, feeders, sn.orden_de_cargas(aplicadas), comun)
        def progreso(texto: str) -> None:
            # 087:RF-58: una línea en el Registro y la cancelación atendida, también a mitad de un alimentador.
            ctx.check_cancel()
            ctx.log(texto)

        if en_segundo_plano:
            prep['candado'] = threading.Lock()                                          # 098:RF-39 con 087:RF-59
            memo['oraculo_prep'] = prep
            tanda = int(prep['ajustes'].get('confirmar_en_digsilent') or TANDA_DIGSILENT)
            return _SeleccionEnCurso(ctx, tanda, lambda listo: oo.seleccion_por_alimentador(
                prep['ora'], prep['alims'], prep['p'], prep['factores'], semilla=prep['p'].semilla, valle=prep['valle'],
                markov=prep['markov'], evaluaciones_bayes=prep['opciones_eleccion']['evaluaciones_bayes'],
                progreso=progreso, listo=listo, candado=prep['candado']), t0, lambda: prep['ora'].evaluaciones)
        alimentadores = oo.seleccion_por_alimentador(
            prep['ora'], prep['alims'], prep['p'], prep['factores'], semilla=prep['p'].semilla, valle=prep['valle'],
            markov=prep['markov'], evaluaciones_bayes=prep['opciones_eleccion']['evaluaciones_bayes'], progreso=progreso)
    except JobCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - 087:RF-4: sin oráculo se mide en DIgSILENT, nunca se queda sin obras
        ctx.log(f'El oráculo no puede ({exc}): se miden las variantes en DIgSILENT (087:RF-4).')
        return {}
    ctx.log(f"Oráculo: {prep['ora'].evaluaciones} flujos en {time.monotonic() - t0:.0f} s; DIgSILENT confirma por tandas (087:RF-1).")
    memo['oraculo_prep'] = prep                                                         # 098:RF-39
    return {'alimentadores': alimentadores, 'tanda': int(prep['ajustes'].get('confirmar_en_digsilent') or TANDA_DIGSILENT),
            'flujos': prep['ora'].evaluaciones, 'oraculo_s': round(time.monotonic() - t0, 1)}


def _lo_predicho_y_lo_medido(fila: dict, e: dict) -> list[dict]:
    """087:RF-6: por variante medida, lo que dijo el oráculo y lo que midió DIgSILENT, que es el que manda."""
    predicho = {t['nombre']: t for t in e.get('tabla') or []}
    return [{'variante': t.get('nombre'), 'oraculo_cumple': (predicho.get(t.get('nombre')) or {}).get('cumple'),
             'oraculo_v_min': (predicho.get(t.get('nombre')) or {}).get('v_min'),
             'digsilent_maxima': t.get('maxima'), 'digsilent_fraccion': t.get('fraccion'), 'certeza': t.get('certeza')}
            for t in fila.get('tabla') or []]


def _optimizar_con_oraculo(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                           orden: list[dict], opciones: dict, memo: dict) -> dict:
    """La búsqueda de la 042 con el oráculo y la confirmación en DIgSILENT (spec 052).

    Una lectura de «Con proyecto» (RF-1); el oráculo busca k y elige por alimentador, con la
    escalera, la bayesiana, el frente, Markov y Shapley (RF-2 a RF-4, RF-11 a RF-16); DIgSILENT
    confirma la elegida con k y que con k + 1 no cabe, y si discrepa manda él (RF-5, RF-6). Lo
    predicho y lo medido van al informe y a un fichero (RF-7) con los tiempos (RF-10).
    """
    from ...aplicacion import escalera_optima as eo
    from ...adaptadores import optimizacion_oraculo as oo
    from ...aplicacion.demanda_medida import clave_codigo

    t0 = time.monotonic()
    comun = obras_escalera(ws, ctx, project, feeders, memo=memo, solo_comun=True, **opciones)
    if 'p' not in comun:
        raise _SinOraculo('ningún alimentador marcado tiene cargas nuevas')
    prep = _preparar_oraculo(ws, ctx, project, feeders, orden, comun)
    p, valle, ora, alims, factores, markov, opciones_eleccion = (
        prep[x] for x in ('p', 'valle', 'ora', 'alims', 'factores', 'markov', 'opciones_eleccion'))
    t_oraculo = time.monotonic()
    k, pruebas = oo.buscar_k(ora, alims, p, factores, valle=valle)
    ctx.log(f'Oráculo: caben {k} de {len(orden)} ({len(pruebas)} pruebas, {ora.evaluaciones} flujos) (052:RF-4).')
    eleccion = oo.elegir_para_k(ora, alims, k, p, factores, **opciones_eleccion) if k else {}
    s_oraculo = time.monotonic() - t_oraculo

    def confirmar(kk: int, ele: dict) -> tuple[bool, dict]:
        r = obras_escalera(ws, ctx, project, feeders, cargas_activas=[c['variacion'] for c in orden[:kk]],
                           aplicar=False, basta_una=False, memo=memo,
                           variantes_de={f: e['orden'][:3] for f, e in ele.items()}, **opciones)
        return all(a.get('elegida') or a.get('ya_cumple') for a in r.get('alimentadores') or []), r

    t_pf = time.monotonic()
    discrepancias: list[dict] = []
    confirmada: dict | None = None
    for _ in range(len(orden) + 1):
        if k == 0:
            # RF-5 en cualquier caso: que ni la mayor cabe también lo dice DIgSILENT.
            una = oo.elegir_para_k(ora, alims, 1, p, factores, evaluaciones_bayes=0, permutaciones=0,
                                   semilla=p.semilla, pareto=False, valle=valle)
            ok1, r1 = confirmar(1, una)
            if not ok1:
                break
            discrepancias.append({'cargas': 1, 'oraculo': 'no cabe', 'digsilent': 'cabe'})
            ctx.log('DIgSILENT cabe con 1 carga: se sube k (052:RF-6).')
            k = 1
            eleccion = oo.elegir_para_k(ora, alims, k, p, factores, **opciones_eleccion)
            continue
        ok, confirmada = confirmar(k, eleccion)
        if not ok:                                                          # RF-6: baja k
            discrepancias.append({'cargas': k, 'oraculo': 'cabe', 'digsilent': 'no cabe'})
            ctx.log(f'DIgSILENT no confirma {k} cargas: se prueba con {k - 1} (052:RF-6).')
            k -= 1
            confirmada = None
            eleccion = oo.elegir_para_k(ora, alims, k, p, factores, **opciones_eleccion) if k else {}
            continue
        if k < len(orden):                                                 # RF-5: el límite
            siguiente = oo.elegir_para_k(ora, alims, k + 1, p, factores, evaluaciones_bayes=0,
                                         permutaciones=0, semilla=p.semilla, pareto=False, valle=valle)
            ok1, _r = confirmar(k + 1, siguiente)
            if ok1:                                                         # RF-6: sube k
                discrepancias.append({'cargas': k + 1, 'oraculo': 'no cabe', 'digsilent': 'cabe'})
                ctx.log(f'DIgSILENT cabe con {k + 1} cargas: se sube k (052:RF-6).')
                k += 1
                eleccion = oo.elegir_para_k(ora, alims, k, p, factores, **opciones_eleccion)
                continue
        break
    comparacion = []                                                        # RF-7
    for a in (confirmada or {}).get('alimentadores') or []:
        predicho = {t['nombre']: t for t in (eleccion.get(a['alimentador']) or {}).get('tabla') or []}
        for t in a.get('tabla') or []:
            o = predicho.get(t.get('nombre')) or {}
            comparacion.append({'alimentador': a['alimentador'], 'variante': t.get('nombre'), 'cargas': k,
                                'oraculo_cumple': o.get('cumple'), 'oraculo_v_min': o.get('v_min'),
                                'oraculo_aproximada': o.get('aproximada'),
                                'digsilent_maxima': t.get('maxima'), 'digsilent_fraccion': t.get('fraccion')})
    escalera = None
    if k and confirmada:
        elegidas = {a['alimentador']: a.get('elegida') for a in confirmada.get('alimentadores') or []}
        ctx.log(f'Caben {k} de {len(orden)}, confirmado en DIgSILENT: se aplica (052:RF-5).')
        escalera = obras_escalera(ws, ctx, project, feeders, cargas_activas=[c['variacion'] for c in orden[:k]],
                                  aplicar=True, memo=memo, **opciones,
                                  variantes_de={f: [v for v in e['orden'] if v.nombre == elegidas.get(f)]
                                                or e['orden'][:1] for f, e in eleccion.items()})
    # 044:RF-6, RF-7: aplicada no es aceptada; se acepta con la medición nativa completa tras reabrir.
    aceptacion = (_aceptar_o_avisar(ws, ctx, project, feeders, ora, eleccion, escalera, comun)
                  if escalera else None)
    s_pf = time.monotonic() - t_pf
    resto = orden[k:]
    if resto:
        ctx.log(f"{_cuenta(len(resto), 'carga no cabe en la red existente y va', 'cargas no caben en la red existente y van')} a la SET nueva: "
                f"{', '.join(str(c['sed']) for c in resto)} (042:RF-3).")
    tiempos = {'oraculo_s': round(s_oraculo, 1), 'digsilent_s': round(s_pf, 1),
               'total_s': round(time.monotonic() - t0, 1), 'flujos_oraculo': ora.evaluaciones}
    resumen = {f: {x: e[x] for x in ('elegida', 'tabla', 'bayesiana', 'pareto', 'shapley')}
               for f, e in eleccion.items()}
    informe_oraculo = {'eleccion': resumen, 'discrepancias': discrepancias, 'comparacion': comparacion,
                       'tiempos': tiempos, 'valle': valle, 'aceptacion_nativa': aceptacion,
                       'markov': {x: markov[x] for x in ('estacionaria', 'transicion', 'niveles')}}
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ws.out_dir / f"oraculo_con_proyecto_{time.strftime('%Y%m%d_%H%M%S')}.json",
                      {'project': project.strip(), **informe_oraculo})
    ctx.log(f"Tiempos: oráculo {tiempos['oraculo_s']} s ({ora.evaluaciones} flujos), DIgSILENT "
            f"{tiempos['digsilent_s']} s (052:RF-10).")
    campos = ('sed', 'alimentador', 'kw', 'kvar', 'barra', 'variacion', 'tramo_partido', 'lat', 'lon')
    obras_elegidas = [o for f, e in eleccion.items() for v in e['orden'][:1] for o in v.obras]
    return {'project': project.strip(), 'orden': [{k_: c.get(k_) for k_ in campos} for c in orden],
            'caben': k, 'pruebas': pruebas, 'escalera': escalera,
            'a_set_nueva': [{k_: c.get(k_) for k_ in campos} for c in resto], 'oraculo': informe_oraculo,
            # 052:RF-18: para comprobar la SET nueva; no va al informe (no es JSON).
            '_oraculo': {'ora': ora, 'obras': obras_elegidas, 'p': p, 'valle': valle}}


class _SinMedicion(Exception):
    """No hubo lectura nativa con que aceptar (044:RF-7)."""


def _aceptar_o_avisar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], ora,
                      eleccion: dict, escalera: dict, comun: dict) -> dict:
    """La aceptación nativa sin parar la corrida: lo aplicado ya está en DIgSILENT y la SET nueva va después."""
    try:
        return _aceptar_con_medicion_nativa(ws, ctx, project, feeders, ora, eleccion, escalera, comun)
    except Exception as exc:  # noqa: BLE001 - borde de la web: se informa y no se acepta
        ctx.log(f'AVISO: no se pudo comprobar la aceptación nativa ({exc!r}): no se acepta y la corrida sigue '
                '(044:RF-7).')
        return {'verificada': False, 'aceptada': False, 'motivos': [f'error al comprobarla: {exc!r}']}


def _aceptar_con_medicion_nativa(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], ora,
                                 eleccion: dict, escalera: dict, comun: dict) -> dict:
    """Acepta lo aplicado en «Con proyecto» solo con la evaluación nativa completa (044:RF-6, RF-7).

    La 052 confirmaba en DIgSILENT con ``obras_pf`` (cumple o no, en la máxima y los sorteos) y daba por buena
    la obra sin comparar el oráculo con lo medido, sin reabrir y sin su referencia. Aquí se predice con el oráculo
    el estado que queda en DIgSILENT (las obras aplicadas con las cargas nuevas activas), se leen tras reabrir
    «Con proyecto» y «Sin proyecto» (``digital_twin_snapshot_pf.py``) y ``verificar_top_k`` decide. Lo que no pasa
    se avisa con su motivo y no se acepta; la obra queda en DIgSILENT (los cambios no se borran) y la corrida
    sigue con la SET nueva.
    """
    from ...adaptadores.digital_twin.evolutivo import verificar_top_k
    from ...adaptadores.digital_twin.integration import (TOLERANCIAS_ACEPTACION, contexto_de_lectura, limites_combinados,
                                            medicion_de_lecturas, normas_de)
    from ...aplicacion.evaluacion_modelos import huella
    from ...adaptadores.optimizacion_oraculo import KV_MEDIA_MIN
    from ...dominio.perfil_empresa import estructura_empresa

    filas = [a for a in escalera.get('alimentadores') or [] if a.get('aplicada')]
    aplicadas = [v for a in filas for v in a['aplicada'] if v]
    if not aplicadas:
        return {'verificada': None, 'aceptada': False, 'motivos': ['no quedó ninguna obra aplicada que aceptar']}
    elegidas = {a['alimentador']: a.get('elegida') for a in filas}
    variantes = {f: next((x for x in (eleccion.get(f) or {}).get('orden') or () if x.nombre == n), None)
                 for f, n in elegidas.items()}
    sin_prediccion = sorted(f for f, v in variantes.items() if v is None)
    if sin_prediccion:
        # Predecir sin sus obras sería comparar DIgSILENT con otra red.
        motivo = 'el oráculo no predijo la variante aplicada en ' + ', '.join(sin_prediccion)
        ctx.log(f'AVISO: no se acepta lo aplicado: {motivo} (044:RF-7).')
        return {'verificada': False, 'aceptada': False, 'motivos': [motivo]}
    obras = [o for v in variantes.values() for o in v.obras]
    # Lo que quedará leído: las obras con todas las cargas nuevas activas en «Con proyecto».
    prediccion = ora.medir(obras, len(ora.nuevas))
    alternativa = {'codigo': ' + '.join(f'{f}: {n}' for f, n in sorted(elegidas.items())), 'obras': obras,
                   'v_min': prediccion.v_min, 'perdidas_kw': prediccion.perdidas_kw, 'oraculo': prediccion.oraculo}
    perfil = comun.get('perfil') or {}
    calibracion = ajuste_aplicado_en_disco(ws, project) or {}
    periodo = next((str(c['periodo']) for c in (getattr(ws, 'criterio_cabecera', None) or {}).values()
                    if (c or {}).get('periodo')), None)
    accion = native_action_context(ws, project, feeders, 'obras')
    base = {'native_action_context': accion, 'year': comun.get('anio_casos'), 'period': periodo,
            'criterio_fijas': next((i.get('criterio_fijas') for i in calibracion.get('informes') or []
                                    if i.get('criterio_fijas')), None),
            'profile_hash': huella(perfil), 'case_role': 'con_proyecto'}
    lecturas: dict[str, dict] = {}

    def leer(caso: str) -> dict:
        plan = {'project': project.strip(), 'folder': carpeta_de(ws, project),
                'feeders': list(accion.get('feeders') or feeders), 'case': caso,
                'variaciones_esperadas': aplicadas if caso == 'con_proyecto' else [],
                'native_action_context': accion,
                **{k: v for k, v in (('anio_casos', base['year']), ('periodo', periodo),
                                     ('criterio_fijas', base['criterio_fijas'])) if v is not None}}
        _rc, lectura, _rep = _guion_pf(ws, ctx, 'digital_twin_snapshot_pf.py', plan, nombre=f'aceptacion_{caso}',
                                       cancelable=False)
        lecturas[caso] = lectura
        return lectura

    avisos: list[str] = []
    try:
        medicion = medicion_de_lecturas(leer('con_proyecto'), leer('sin_proyecto'), base, aplicadas=aplicadas,
                                        kv_min=KV_MEDIA_MIN)
    except UserError as exc:
        # Sin DIgSILENT no hay lectura: no se acepta, y lo demás sigue.
        medicion = None
        avisos.append(f'no se pudo leer DIgSILENT tras reabrir: {exc}')
    avisos += [f"lectura de «{caso}»: {lectura['error']}" for caso, lectura in lecturas.items()
               if isinstance(lectura, dict) and lectura.get('error')]
    ajustes = {**TOLERANCIAS_ACEPTACION, **((perfil.get('gemelo') or {}).get('aceptacion') or {})}
    try:
        estructura = estructura_empresa()
    except Exception:  # noqa: BLE001 - sin estructura no hay norma por sistema: evaluar lo dice
        estructura = None
    limites = limites_combinados(perfil, normas_de(estructura, feeders))
    esperado = contexto_de_lectura(lecturas.get('con_proyecto'), base, esperado=True)
    try:
        if medicion is None:
            raise _SinMedicion
        r = verificar_top_k([alternativa], lambda _alt: medicion, tolerancia_v_pu=ajustes['tolerancia_v_pu'],
                            tolerancia_perdidas=ajustes['tolerancia_perdidas'],
                            tolerancia_perdidas_kw=ajustes.get('tolerancia_perdidas_kw'),
                            contexto=esperado, limites=limites)
    except _SinMedicion:
        # Sin lectura, decir «no converge» sería falso: el motivo es la lectura, ya en ``avisos``.
        r = {'verificada': False, 'descartadas': []}
    except ValueError as exc:
        r = {'verificada': False, 'descartadas': [{'motivo': f'tolerancias del perfil no válidas: {exc}'}]}
    descartada = next(iter(r.get('descartadas') or []), {})
    resultado = {'verificada': bool(r.get('verificada')), 'aceptada': bool(r.get('verificada')),
                 'alternativa': alternativa['codigo'], 'oraculo': alternativa['oraculo'],
                 'prediccion': {'v_min': alternativa['v_min'], 'perdidas_kw': alternativa['perdidas_kw']},
                 'motivos': avisos + ([descartada['motivo']] if descartada.get('motivo') else []),
                 'evaluacion': r.get('evaluacion'), 'validacion': r.get('validacion'),
                 'tolerancias': ajustes, 'norma': limites.norma if limites is not None else None}
    if resultado['aceptada']:
        ctx.log(f"Aceptada en DIgSILENT con su evaluación nativa completa: {alternativa['codigo']} (044:RF-7).")
    else:
        ctx.log(f"AVISO: no se acepta {alternativa['codigo']}: {'; '.join(resultado['motivos'])}. La obra queda en "
                '«Con proyecto» sin aceptar y la corrida sigue (044:RF-6, RF-7).')
    return resultado


def _punto_utm(lat: float, lon: float) -> dict | None:
    """El punto de la SET nueva en el CRS del perfil, con :func:`_utm` (042:RF-12)."""
    from ...dominio.perfil_empresa import datos_perfil

    v = _utm((lat, lon))
    return {'crs': (datos_perfil() or {}).get('crs_origen'), 'este': v[0], 'norte': v[1]} if v else None


def barra_del_tramo_partido(carga: dict, tramos: list[dict], media: dict) -> str | None:
    """El extremo más cercano del tramo que parte la carga (042:RF-18): su nodo solo existe en su variación."""
    partido = carga.get('tramo_partido') or {}
    tramo = next((t for t in tramos if t['nombre'] == partido.get('tramo')), None)
    if tramo is None:
        return None
    punta = tramo['desde'] if float(partido.get('fraccion') or 0.0) <= 0.5 else tramo['hasta']
    return media.get(punta, punta)


def _escalera_costos_osinergmin(raiz: Path | None, perfil: Mapping[str, Any], moneda: str) -> tuple[dict, list[str]]:
    """072:RF-46: los costos oficiales de Osinergmin de la escalera, de ``escalera.costos_osinergmin`` del perfil.

    El SICODI vigente hoy se lee con el lector único de fuentes de costo (``pit.armado.tablas_declaradas``), por su
    sha256 y su vigencia: es reemplazable por periodo y nunca se fija por nombre ni versión. Sin la declaración, nada
    cambia; lo que falta (fuente vigente, huella, código, sector o estructura) va a los avisos y la escalera sigue con el
    perfil y la referencia, por confirmar (042:RF-54)."""
    from ...aplicacion import escalera_optima as eo
    from ...adaptadores.pit.armado import PitError, tablas_declaradas

    conf = (perfil.get('escalera') or {}).get('costos_osinergmin') or {}
    if not conf:
        return {}, []
    donde = 'escalera.costos_osinergmin'
    if raiz is None:
        return {}, [f'{donde}: sin el espacio de trabajo no se lee su SICODI; no se usan los costos oficiales']
    fuentes = [f for f in (conf.get('fuentes') or ()) if isinstance(f, Mapping)]
    if any(f.get('lector') != 'sicodi' for f in fuentes):
        return {}, [f'{donde}.fuentes: el lector de la escalera es «sicodi»; no se usan los costos oficiales']
    try:
        tablas, pendientes = tablas_declaradas({'distribucion': fuentes}, Path(raiz), datetime.now().date().isoformat(),
                                               donde=donde)
    except PitError as exc:
        return {}, [f'{exc}; no se usan los costos oficiales']
    tabla = tablas.get('distribucion')
    if tabla is None:
        return {}, pendientes
    sector, estructura = str(conf.get('sector_tipico') or '').strip(), str(conf.get('estructura') or '').strip()
    if not sector or not estructura:
        # 072:RF-7: sin sector y estructura no hay costo oficial; el aviso al operador no cita requisitos.
        return {}, [f'{donde}: faltan sector_tipico o estructura; el SICODI no da costo sin ellos']
    costos, avisos = eo.costos_osinergmin(tabla, conf.get('codigos') or {}, sector=sector, estructura=estructura,
                                         moneda=moneda)
    return costos, pendientes + avisos


def _expreso_costo_y_area(perfil: Mapping[str, Any], capex: str | None, ramas: Sequence[Mapping[str, Any]],
                          datos: Mapping[str, Any], nuevas: Sequence[Mapping[str, Any]], hechas: Sequence[Mapping[str, Any]],
                          nombre: str, avisos: list[str], *, raiz: Path | None = None) -> dict[str, Any]:
    """087:RF-34, RF-36 a RF-38: lo que cuesta el alimentador expreso (celda y km del libro CAPEX, con sus filas) y su área.

    ``raiz``: el espacio, para los costos oficiales de Osinergmin que declara el perfil (072:RF-46); sin él, como antes.

    Sin el largo medido en DIgSILENT (la obra diferida al plan completo, 042:RF-23), la recta de la cabecera al nodo por
    el factor de las vías; sin el costo en el libro, el más parecido o la referencia, por confirmar (087:RF-37).
    """
    from ...aplicacion import escalera_optima as eo
    from ...aplicacion import obras_integrales as oi
    from ...dominio.perfil_empresa import TASA_CRECIMIENTO_DE_REFERENCIA
    from ...aplicacion.pide_economia import EconomiaPideError, costos_por_alternativa
    from ...adaptadores.entrada.capex import leer_capex_con_procedencia
    from ...aplicacion.set_nueva import distancia_m
    from ...dominio.perfil_empresa import completar_planeamiento

    completo = completar_planeamiento(perfil)[0]
    costos_capex: dict = {}
    procedencia_capex = None
    if capex and capex.strip():
        try:
            obras_capex, _av, procedencia_capex = leer_capex_con_procedencia(
                Path(capex.strip().strip('"')), (perfil.get('planificacion') or {}).get('capex') or {},
                contexto_unidades={'moneda': (completo.get('escalera') or {}).get('moneda'),
                                   'escala_aplicada': (completo.get('escalera') or {}).get('escala_capex'),
                                   'tipo_cambio': None})
            costos_capex = costos_por_alternativa(obras_capex)
        except (EconomiaPideError, OSError) as exc:
            avisos.append(f'Libro CAPEX: {exc}; el expreso se costea con la referencia.')
    try:
        p_expreso = eo.parametros(completo)
        oficiales, avisos_oficiales = (_escalera_costos_osinergmin(raiz, completo, p_expreso.moneda)
                                       if raiz is not None else ({}, []))
        avisos += avisos_oficiales
        costos = eo.costos_de_alternativas(costos_capex, p_expreso, oficiales)
    except (ValueError, eo.EscaleraError) as exc:
        if procedencia_capex:
            procedencia_capex['contexto_unidades']['escala_aplicada'] = None
            procedencia_capex['contexto_unidades']['uso_costos'] = 'referencia_por_error_del_perfil'
        # 087:RF-37: nada queda sin costo: la referencia citada, por confirmar.
        costos = {alt: {'costo_unitario': v, 'unidad': 'Und' if alt == 'celda' else 'km',
                        'origen': eo.FUENTE_DE_REFERENCIA.get(alt) or 'referencia, por confirmar'}
                  for alt, v in eo.COSTOS_NIVEL_DE_REFERENCIA.items()}
        costos['nuevo_alimentador'] = {**costos['cambio_tension'], 'origen': 'referencia del cambio de tensión, por confirmar'}
        avisos.append(f'Sin los costos del perfil o del libro ({exc}): el expreso se costea con la referencia.')
    gps: dict[str, Any] = {}
    cabeceras: dict[str, str] = {}
    for f, d in (datos.get('alimentadores') or {}).items():
        cabeceras[f] = str(d.get('cabecera') or '')
        for b in d.get('barras') or []:
            gps[str(b['nombre'])] = b.get('gps')
    medidos = [x for o in hechas for x in ((o.get('expreso') or {}).get('alimentadores_nuevos') or [])]
    km, de_donde = 0.0, 'medido en DIgSILENT por las vías'
    if medidos:
        km = sum(float(x.get('largo_m') or 0.0) for x in medidos) / 1000.0
    else:
        de_donde = f'recta por {oi.FACTOR_RUTA:g}, hasta medirlo en DIgSILENT'
        for r in ramas:
            a, b = gps.get(cabeceras.get(str(r['alimentador']), '')), gps.get(str(r['nodo']))
            if a and b:
                km += distancia_m(tuple(a), tuple(b)) / 1000.0 * oi.FACTOR_RUTA
    celdas = max(1, len({str(r['alimentador']) for r in ramas}))
    km_u, celda_u = costos.get('nuevo_alimentador') or {}, costos.get('celda') or {}
    inversion = None
    if km_u.get('costo_unitario') and celda_u.get('costo_unitario'):
        inversion = km * float(km_u['costo_unitario']) + celdas * float(celda_u['costo_unitario'])
    costo = {'km': round(km, 3), 'km_de': de_donde, 'celdas': celdas, 'inversion': inversion,
             'costo_km': km_u.get('costo_unitario'), 'costo_celda': celda_u.get('costo_unitario'),
             # 087:RF-36: las filas del libro de donde sale, o de dónde sale la referencia.
             'fuente_km': km_u.get('proyectos') or km_u.get('origen'), 'fuente_celda': celda_u.get('proyectos') or celda_u.get('origen')}
    plan = perfil.get('planificacion') or {}
    tasa = float(plan.get('crecimiento_demanda_anual') or TASA_CRECIMIENTO_DE_REFERENCIA)
    anios = int(plan.get('vida_util_anios') or 30)
    existentes_kw = sum(float(r.get('kw_existente') or 0.0) for r in ramas)
    area = oi.area_propuesta(nombre, nuevas, ramas, gps, existentes_kw, (1.0 + tasa) ** anios, anios)    # 087:RF-38
    return {'costo': costo, 'area': area, 'procedencia_capex': procedencia_capex}


def set_nueva_proponer(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                       a_set_nueva: list[dict], *, capex: str | None, alimentadores_nuevos: int,
                       anio_casos: int | None = None, nombre: str = '', oraculo: dict | None = None,
                       expreso: bool = False, diferir: list | None = None) -> dict:
    """Diseña, sitúa y crea en «Con proyecto» la SET nueva de las cargas que no caben (042:RF-5 a RF-12).

    Lee la red en DIgSILENT (``obras_pf.py --set-nueva-datos``); por alimentador, las ramas que
    pasan (RF-6); la potencia de diseño con la tasa de la 029 a la vida útil y el factor de
    seguridad (RF-7); el menor módulo PIT del libro CAPEX que la cubre; el punto de Weber con los
    sorteos de crecimiento por zona (RF-9); y la obra ``set_nueva``, que en DIgSILENT acerca la
    SET a las barras que caen hasta que cumplen (RF-10, RF-11).
    """
    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion.escalera_optima import BIBLIOTECA_TIPOS
    from ...aplicacion.obras_pf import nombre_pf
    from ...dominio.perfil_empresa import datos_perfil
    from ...aplicacion import set_nueva as sn
    from ...aplicacion import sitio_set
    from ...dominio.troncal import Barra, Tramo, red_de

    if not a_set_nueva:
        return {'avisos': ['Todas las cargas nuevas caben en la red existente: no hace falta SET nueva.']}
    from ...dominio.perfil_empresa import TASA_CRECIMIENTO_DE_REFERENCIA, completar_planeamiento

    perfil, supuestos = completar_planeamiento(datos_perfil())                        # 042:RF-39
    try:
        p = sn.parametros(perfil)
    except sn.SetNuevaError as exc:
        raise UserError(f'SET nueva: {exc}') from exc
    modulos, avisos_libro = sn.modulos_del_libro(capex, p.modulos_pit)                # 042:RF-33
    por_alim: dict[str, list[dict]] = {}
    for c in a_set_nueva:
        por_alim.setdefault(next((f for f in feeders if clave_codigo(f) == clave_codigo(c.get('alimentador'))),
                                 str(c.get('alimentador'))), []).append(c)
    rc, datos, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
        'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': list(feeders), 'anio_casos': anio_casos,
        'barras': {f: sorted({str(c['barra']) for c in cs if c.get('barra')}) for f, cs in por_alim.items()},
        'native_action_context': native_action_context(ws, project, feeders, 'obras')},
        nombre='set_nueva_datos', args=('--set-nueva-datos',))
    if rc or datos.get('error'):
        raise UserError(datos.get('error') or 'No se pudo leer la red en DIgSILENT para la SET nueva.')
    nuevas_todas = {nombre_pf(str(c.get('sed') or '')) for c in _cargas_nuevas_aplicadas(ws, project)}

    def es_nueva(nombre: str) -> bool:
        # DIgSILENT pone sufijos («SU_PACKING…(2)»): por el nombre exacto, en NA293 + NA295
        # (2026-11-01) las cargas nuevas se contaban como demanda existente trasladada y crecían.
        return any(str(nombre).startswith(n[:36]) for n in nuevas_todas if n)
    avisos = list(datos.get('avisos') or [])
    cupo = max(1, int(alimentadores_nuevos) // max(1, len(por_alim)))
    ramas, trasladado, existentes, nuevas_pts, kv_mt = [], {}, [], [], None
    for f, cargas_f in sorted(por_alim.items()):
        d = (datos.get('alimentadores') or {}).get(f)
        if not d:
            raise UserError(f'{f}: no se leyó su red en DIgSILENT.')
        kv_mt = kv_mt or d['kv']
        red = red_de([Barra(b['nombre'], b.get('kv'), tuple(b['gps']) if b.get('gps') else None) for b in d['barras']],
                     [Tramo(t['nombre'], t['desde'], t['hasta'], float(t['largo_m'] or 0), bool(t['cerrado']))
                      for t in d['tramos']])
        barra_de = {c['nombre']: c for c in d['cargas']}
        destino = set()
        media = d.get('media') or {}
        for c in cargas_f:
            # La barra que dio la escalera, llevada a media (la carga está apartada y no se ve
            # en «Con proyecto»); si no la trae, la de la carga activa con su nombre.
            barra = media.get(str(c.get('barra') or ''))
            if barra is None:
                x = barra_de.get(nombre_pf(str(c.get('sed') or ''))) or next(
                    (v for k, v in barra_de.items() if es_nueva(k) and k.startswith(nombre_pf(str(c.get('sed') or ''))[:36])), None)
                barra = x['barra'] if x is not None else None
            if barra is None and str(c.get('barra') or '') in {b['nombre'] for b in d['barras']}:
                barra = str(c['barra'])               # la que registró su variación (007)
            if barra is None:
                barra = barra_del_tramo_partido(c, d['tramos'], media)         # 042:RF-18
            if barra is None:
                avisos.append(f"{c.get('sed')}: no se halló su barra en «Con proyecto» de {f}; "
                              'no entra en la SET nueva.')
                continue
            destino.add(barra)
        existentes_kw = {}
        for c in d['cargas']:
            if not es_nueva(c['nombre']):
                existentes_kw[c['barra']] = existentes_kw.get(c['barra'], 0.0) + float(c['kw'] or 0)
        try:
            sin_nuevas = d.get('existentes')
            ramas_f = sn.ramas_a_trasladar(red, d['cabecera'], destino, existentes_kw, max_ramas=cupo,
                                           existentes=set(sin_nuevas) | {d['cabecera']} if sin_nuevas else None)
        except sn.SetNuevaError as exc:
            raise UserError(f'{f}: {exc}') from exc
        gps = {b['nombre']: b.get('gps') for b in d['barras']}
        p_kw = q_kvar = 0.0
        for r in ramas_f:
            dentro = set(r['barras'])
            for c in d['cargas']:
                if c['barra'] in dentro and not es_nueva(c['nombre']):
                    p_kw, q_kvar = p_kw + float(c['kw'] or 0), q_kvar + float(c['kvar'] or 0)
                    if gps.get(c['barra']):
                        existentes.append((gps[c['barra']][0], gps[c['barra']][1], float(c['kw'] or 0)))
            ramas.append({**r, 'alimentador': f})
        trasladado[f] = (p_kw, q_kvar)
        for c in cargas_f:
            x = barra_de.get(nombre_pf(str(c.get('sed') or '')))
            if x is not None and gps.get(x['barra']):
                nuevas_pts.append((gps[x['barra']][0], gps[x['barra']][1], float(c.get('kw') or 0)))
    if expreso:
        # 042:RF-22: la zona no justifica SET; cada rama sale de la barra de media de la SET de su alimentador.
        if not ramas:
            return {'avisos': avisos + ['Ninguna rama que llevar al alimentador expreso.'], 'obra': None}
        hechas_e = []
        for f in sorted({r['alimentador'] for r in ramas}):
            obra = {'clase': 'expreso', 'alimentador': f, 'casos': ['Con proyecto'],
                    'ramas': [f"{r['alimentador']}/{r['nodo']}" for r in ramas if r['alimentador'] == f]}
            if diferir is not None:                                     # 042:RF-23
                diferir.append(obra)
                continue
            ident = obra_anadir(ws, obra)['id']
            hecho = obras_ejecutar(ws, ctx, project, feeders, [ident], BIBLIOTECA_TIPOS, simular=False,
                                   anio_casos=anio_casos)
            hechas_e += (hecho.get('informe') or {}).get('obras') or [hecho]
        resumen = _expreso_costo_y_area(perfil, capex, ramas, datos, a_set_nueva, hechas_e, nombre or 'EXPRESO', avisos,
                                        raiz=ws.root)
        return {'ramas': [{k: r[k] for k in ('alimentador', 'nodo', 'entrada', 'destino', 'kw_existente')} for r in ramas],
                'avisos': avisos, 'obras': hechas_e, **resumen}
    # 029:RF-6: la tasa del perfil, si la trae, vale para todos; si no, la medida de cada uno.
    tasa_perfil = (perfil.get('planificacion') or {}).get('crecimiento_demanda_anual')
    if tasa_perfil is not None:
        tasas = {f: float(tasa_perfil) for f in trasladado}
    else:
        tasas_det = _crecimiento_de_la_cabecera(ws, ctx, project, list(trasladado), avisos, todos=True) or {}
        tasas = {f: (tasas_det.get(f) or {}).get('tasa') for f in trasladado}
    tasas, avisos_tasa = sn.tasas_completas(tasas, TASA_CRECIMIENTO_DE_REFERENCIA)    # 042:RF-41
    avisos.extend(x for x in supuestos + avisos_tasa if x not in avisos)
    nuevas_pq = (sum(float(c.get('kw') or 0) for c in a_set_nueva), sum(float(c.get('kvar') or 0) for c in a_set_nueva))
    try:
        # La tasa ponderada sale del propio cálculo: primero sin margen, para saber cuál le toca (086:RF-51).
        sin_margen = sn.potencia_de_diseno(trasladado, nuevas_pq, tasas, anios=p.anios, factor_seguridad=1.0)
        factor_set = p.factor_para(sin_margen['tasa_ponderada'])
        diseno = sn.potencia_de_diseno(trasladado, nuevas_pq, tasas, anios=p.anios, factor_seguridad=factor_set)
    except sn.SetNuevaError as exc:
        raise UserError(str(exc)) from exc
    eleccion = sn.elegir_modulo(modulos, diseno['kva_diseno'], float(kv_mt or 0), max_unidades=p.max_unidades)
    if eleccion['modulo'] is None:                                                    # 042:RF-33
        eleccion = sn.modulo_deducido(modulos, diseno['kva_diseno'], float(kv_mt or 0), max_unidades=p.max_unidades)
    avisos.extend(x for x in avisos_libro if x not in avisos)
    escalera = (perfil.get('escalera') or {})
    # 042:RF-7: solo crece la demanda registrada; las cargas nuevas son fijas.
    registrada_kw = sum(pq[0] for pq in trasladado.values())
    ubic = sn.ubicacion_optima(existentes, nuevas_pts, incremento_kw=registrada_kw * (diseno['factor_crecimiento'] - 1.0),
                               zona_m=1000.0, sorteos=int(escalera.get('sorteos') or 200),
                               semilla=int(escalera.get('semilla') or 0))
    # 084:RF-1 a RF-8: un predio, no solo el óptimo eléctrico; el oráculo y DIgSILENT miden ya el punto apartado.
    trazados = [x for f in sorted(por_alim) for x in sitio_set.trazados_de_red(
        ((datos.get('alimentadores') or {}).get(f) or {}).get('barras') or [],
        ((datos.get('alimentadores') or {}).get(f) or {}).get('tramos') or [])]
    sitio = sitio_set.situar((ubic['lat'], ubic['lon']), trazados, sitio_set.parametros(perfil))
    ubic = {**ubic, 'lat': sitio['lat'], 'lon': sitio['lon']}
    avisos.extend(x for x in sitio['avisos'] if x not in avisos)
    ctx.log(sitio['frase'])
    informe = {'sitio': sitio, 'ramas': [{k: r[k] for k in ('alimentador', 'nodo', 'entrada', 'destino', 'kw_existente')}
                         | {'barras': len(r['barras'])} for r in ramas],
               'diseno': diseno, 'modulo': eleccion['modulo'], 'motivo_modulo': eleccion['motivo'],
               'ubicacion': {'lat': ubic['lat'], 'lon': ubic['lon'], 'dispersion_m': ubic['dispersion_m'],
                             'sorteos': ubic['sorteos'], 'utm': _punto_utm(ubic['lat'], ubic['lon'])},
               'avisos': avisos, 'obra': None}
    ctx.log(f"SET nueva: {diseno['kva_diseno'] / 1000:.1f} MVA de diseño a {p.anios} años "
            f"(tasa {100 * diseno['tasa_ponderada']:.2f} %/año, factor {factor_set:g}); "
            f"{eleccion['motivo']}; punto {ubic['lat']:.6f}, {ubic['lon']:.6f} (042:RF-7, RF-9).")
    if oraculo:
        informe['oraculo'] = _set_nueva_en_el_oraculo(oraculo, ramas, gps, ubic, float(kv_mt or 0))
        veredicto = ('cumple' if informe['oraculo']['cumple']
                     else 'no cumple: ' + '; '.join(informe['oraculo']['motivos'][:2]))
        ctx.log(f"Oráculo con la SET nueva {nombre}: {veredicto} (052:RF-18).")
    obra = {'clase': 'set_nueva', 'alimentador': sorted(trasladado)[0], 'casos': ['Con proyecto'],
            'destino': f"{ubic['lat']:.7f}, {ubic['lon']:.7f}",
            'ramas': [f"{r['alimentador']}/{r['nodo']}" for r in ramas],
            'mva': eleccion['modulo']['mva'], 'kv_alta': eleccion['modulo']['kv_at'], 'nombre_set': nombre,
            'unidades': int(eleccion['modulo'].get('unidades') or 1)}
    if diferir is not None:                                             # 042:RF-23
        diferir.append(obra)
        informe['obra'] = 'en el plan completo'
        return informe
    ident = obra_anadir(ws, obra)['id']
    hecho = obras_ejecutar(ws, ctx, project, feeders, [ident], BIBLIOTECA_TIPOS, simular=False,
                           anio_casos=anio_casos)
    hechas = (hecho.get('informe') or {}).get('obras') or []
    informe['obra'] = hechas[0] if hechas else hecho
    final = (hechas[0].get('set_nueva') if hechas else None) or {}
    if final.get('lat') is not None:
        # 084:RF-10: un punto cuyos flujos son de otro sitio no «cumple», diga lo que diga la obra.
        al_dia = sitio_set.flujos_al_dia((final['lat'], final['lon']), final.get('flujos_en_punto'))
        informe['ubicacion_final'] = {'lat': final['lat'], 'lon': final['lon'], 'cumple': bool(final.get('cumple')) and al_dia,
                                      'intentos': final.get('intentos'), 'utm': _punto_utm(final['lat'], final['lon']),
                                      'sitio': final.get('sitio'), 'flujos_en_punto': final.get('flujos_en_punto')}
        if not al_dia:
            avisos.append('Flujos sin repetir en el punto final de la SET nueva: repítalos antes de darla por buena.')
        avisos.extend(x for x in (final.get('sitio') or {}).get('avisos') or [] if x not in avisos)
    return informe


def _set_nueva_en_el_oraculo(oraculo: dict, ramas: list[dict], gps: dict, ubic: dict, kv: float) -> dict:
    """La SET nueva en el grafo del oráculo, con todas las cargas nuevas y la obra elegida (052:RF-18).

    Cada rama trasladada se abre en su tramo de entrada y se alimenta desde el punto elegido, a su
    distancia GPS, con la impedancia por km del tramo abierto; se juzga con el criterio de la escalera.
    """
    from ...aplicacion import set_nueva as sn
    from ...aplicacion.valle import frase_valle

    ora, obras, p, valle = oraculo['ora'], oraculo['obras'], oraculo['p'], oraculo.get('valle')
    filas = []
    for r in ramas:
        j = ora.rama_de.get(str(r.get('entrada')))
        tramo = ora._ramas[j] if j is not None else {}
        largo = float(tramo.get('largo_km') or 0.0)
        punto = gps.get(r.get('nodo'))
        filas.append({'entrada': r.get('entrada'), 'nodo': r.get('nodo'),
                      'distancia_km': (sn.distancia_m((ubic['lat'], ubic['lon']), tuple(punto)) / 1000.0
                                       if punto else 0.0),
                      'r_ohm_km': float(tramo.get('r_ohm') or 0.0) / largo if largo else 0.0,
                      'x_ohm_km': float(tramo.get('x_ohm') or 0.0) / largo if largo else 0.0,
                      'inom_ka': float(tramo.get('inom_ka') or 0.0)})
    sub = ora.con_set_nueva(filas, kv)
    # 073:RF-40: bancos y proyectos: la SET nueva también se comprueba en valle.
    e = sub.evaluar(obras, len(sub.nuevas), p, valle=valle)
    return {'cumple': bool(e['maxima']) and e.get('valle') is not False,
            'motivos': [*(e.get('motivos') or []), *(e.get('valle_motivos') or [])], 'v_min': e.get('v_min'),
            'ramas': filas, 'valle_texto': frase_valle(e)}


def con_proyecto_optimizar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                           anio_casos: int | None = None, tipo_cambio: float | None = None,
                           capex: str | None = None, alimentadores_nuevos: int = 4,
                           set_nueva_nombre: str = '', directo_set_nueva: bool = False,
                           cargas: list[str] | None = None, escalera_primero: bool = False,
                           rehacer_obras: bool = False, solo_conjunto: bool = False) -> dict:
    """«Con proyecto» optimizado: escalera carga a carga y SET nueva para las que no caben (spec 042).

    Con ``directo_set_nueva``, sin escalera: muchas cargas que bancos y ternas no resuelven van a
    una solución de transmisión, la SET nueva con sus transformadores (usuario, 2026-11-01).
    """
    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion.escalera_optima import BIBLIOTECA_TIPOS
    from ...dominio.perfil_empresa import datos_perfil

    if solo_conjunto:                                                                  # 087:RF-73
        return solo_confirmacion_conjunta(ws, ctx, project, feeders, anio_casos=anio_casos, tipo_cambio=tipo_cambio,
                                          capex=capex)
    t0_corrida, fecha_corrida = time.monotonic(), time.strftime('%Y-%m-%dT%H:%M:%S')
    marcados = {clave_codigo(f) for f in feeders}
    pedidas = {clave_codigo(n) for n in (cargas or [])}
    evaluadas = [c for c in _cargas_nuevas_aplicadas(ws, project)
                 if clave_codigo(c.get('alimentador')) in marcados and c.get('variacion')
                 and (not pedidas or clave_codigo(c.get('sed')) in pedidas)]
    umbral = (datos_perfil().get('planificacion') or {}).get('set_nueva_desde_kw')
    total_kw = sum(float(c.get('kw') or 0) for c in evaluadas)
    if not directo_set_nueva and umbral is not None and total_kw > float(umbral):
        # 042:RF-131 (sustituye a 063:RF-34): por grande que sea la suma, primero la escalera sobre la red existente; la
        # SET nueva solo para lo que ella no deja en norma. Usuario (2026-12-01): «la propuesta de nueva SET está
        # proponiendo por proponer».
        ctx.log(f'Las cargas nuevas suman {total_kw / 1000:.1f} MW, más que el umbral del perfil '
                f'({float(umbral) / 1000:g} MW): primero la escalera sobre la red existente; la SET nueva, solo para '
                'las que ella no deja en norma.')
    if directo_set_nueva:
        from ...aplicacion import set_nueva as sn

        todas = sn.orden_de_cargas(evaluadas)
        # 087:RF-54: como la escalera (042:RF-32), con las cargas nuevas puestas: una evaluación cortada antes pudo dejarlas
        # apartadas, y la de CHI291 (Pisco, 2026-11-04) quedaba «sin camino cerrado desde la cabecera».
        _reponer_cargas_nuevas(ws, ctx, project, feeders, anio_casos, [str(c['variacion']) for c in todas if c.get('variacion')])
        ctx.log(f'{len(todas)} cargas nuevas directo a la SET nueva {set_nueva_nombre}, sin escalera.')
        campos = ('sed', 'alimentador', 'kw', 'kvar', 'barra', 'variacion', 'tramo_partido', 'lat', 'lon')
        # 042:RF-80: la misma forma que los otros dos flujos: la web busca el proyecto y lee el orden.
        escalera = {'project': project.strip(), 'caben': 0, 'orden': [{k: c.get(k) for k in campos} for c in todas],
                    'pruebas': [], 'escalera': None, 'a_set_nueva': [{k: c.get(k) for k in campos} for c in todas]}
    elif escalera_primero or not (evaluadas or pedidas):                   # 042:RF-24, 086:RF-76
        if not (evaluadas or pedidas):
            ctx.log('Ninguna carga nueva aplicada en los alimentadores marcados: se corrige el estado actual con la '
                    'escalera por alimentador (086:RF-76).')
        escalera = escalera_por_alimentador(ws, ctx, project, feeders, anio_casos=anio_casos,
                                            tipo_cambio=tipo_cambio, capex=capex, cargas=cargas,
                                            rehacer_obras=rehacer_obras)
    else:
        escalera = optimizar_con_proyecto(ws, ctx, project, feeders, anio_casos=anio_casos,
                                          tipo_cambio=tipo_cambio, capex=capex, cargas=cargas)
    # La escalera ya se midió (y aplicó lo que cabe): si falta un dato de la SET nueva (042:RF-8),
    # se dice sin perder lo hecho. NA293 + NA295 (2026-10-31): una hora de escalera y el trabajo
    # salía «fallido» sin decir cuántas cargas cabían.
    # 042:RF-21, RF-22: por zona geográfica; SET nueva solo donde la zona la justifica.
    from ...aplicacion import set_nueva as sn
    from ...dominio.perfil_empresa import completar_planeamiento

    plan_perfil = completar_planeamiento(datos_perfil())[0]['planificacion']           # 042:RF-39
    zonas = sn.zonas_de_carga(escalera['a_set_nueva'], plan_perfil.get('radio_zona_set_km'))
    umbral_set = plan_perfil.get('set_nueva_desde_kw')
    oraculo = escalera.pop('_oraculo', None)
    por_zona = []
    diferidas: list[dict] = []
    for n, zona in enumerate(zonas, 1):
        kw = sum(float(c.get('kw') or 0) for c in zona)
        # 087:RF-54: una zona que no llega al umbral de la SET nueva va a un alimentador nuevo aunque sea la única. Pisco
        # (2026-11-04): los 0,66 MW de CHI291, solos, iban a una SET nueva entera.
        expreso = umbral_set is not None and kw < float(umbral_set)
        nombre_z = set_nueva_nombre if len(zonas) == 1 else f'{set_nueva_nombre or "SET NUEVA"} {n}'
        if not expreso:
            # 042:RF-130, RF-131: antes de una SET nueva, el alimentador nuevo desde la SET existente, medido en DIgSILENT;
            # la SET nueva solo si no deja la zona en norma. Usuario (2026-12-01): «la propuesta de nueva SET está
            # proponiendo por proponer, no hará otra manera de mejorar».
            probado = _probar_alimentador_nuevo(ws, ctx, project, feeders, zona, n, capex=capex,
                                                alimentadores_nuevos=alimentadores_nuevos, anio_casos=anio_casos,
                                                nombre=nombre_z, oraculo=oraculo)
            if probado.get('cumple'):
                por_zona.append({'zona': n, 'kw': round(kw, 1), 'solucion': 'expreso',
                                 'cargas': [c.get('sed') for c in zona], **probado['hecho']})
                continue
        ctx.log(f"Zona {n}: {kw / 1000:.2f} MW ({', '.join(str(c.get('sed'))[:30] for c in zona)}): "
                + ('alimentador expreso desde su SET (042:RF-22).' if expreso else f'SET nueva {nombre_z} (042:RF-22).'))
        try:
            hecho = set_nueva_proponer(ws, ctx, project, feeders, zona, capex=capex,
                                       alimentadores_nuevos=alimentadores_nuevos, anio_casos=anio_casos,
                                       nombre=nombre_z, oraculo=oraculo, expreso=expreso,
                                       diferir=diferidas if len(zonas) > 1 else None)
        except UserError as exc:
            ctx.log(f'Zona {n}: {exc}')
            hecho = {'avisos': [str(exc)]}
        por_zona.append({'zona': n, 'kw': round(kw, 1), 'solucion': 'expreso' if expreso else 'set_nueva',
                         'cargas': [c.get('sed') for c in zona], **hecho})
    set_nueva = por_zona[0] if len(por_zona) == 1 else {'zonas': por_zona,
                                                         'avisos': [a for z in por_zona for a in z.get('avisos') or []]}
    if diferidas:
        # 042:RF-23: los expresos antes que las SET nuevas, y un solo flujo con el plan completo.
        diferidas.sort(key=lambda o: o['clase'] != 'expreso')
        ids = [obra_anadir(ws, o)['id'] for o in diferidas]
        ctx.log(f'Plan completo: {_cuenta(len(ids), "obra", "obras")} de {len(zonas)} zonas, medidas juntas (042:RF-23).')
        hecho = obras_ejecutar(ws, ctx, project, feeders, ids, BIBLIOTECA_TIPOS, simular=False,
                               anio_casos=anio_casos, en_conjunto=True)
        set_nueva['plan_completo'] = (hecho.get('informe') or {}).get('plan_completo')
        set_nueva['obras'] = (hecho.get('informe') or {}).get('obras')
    resultado = {'project': project.strip(), 'escalera_por_cargas': escalera, 'set_nueva': set_nueva}
    _registrar_corrida(ctx, project, resultado, t0_corrida, fecha_corrida)            # 087:RF-21
    return resultado


VIGENCIA_EVALUACION_S = 24 * 3600


@functools.lru_cache(maxsize=1)
def revision_de_la_escalera() -> str:
    """087:RF-50: la huella del código que mide una variante: el guion, la planificación de las obras y el criterio.

    Pisco (2026-11-04): corregido el traslado a la misma tensión, la web reutilizó la evaluación de CHI291 hecha con el
    código anterior (025:RF-73), porque el plan era el mismo, y devolvió otra vez su error.
    """
    raiz = Path(__file__).resolve().parents[4]
    h = hashlib.sha256()
    for rel in ('tools/obras_pf.py', 'src/convertersmartgrid/aplicacion/obras_pf.py', 'src/convertersmartgrid/aplicacion/escalera_optima.py'):
        try:
            h.update((raiz / rel).read_bytes())
        except OSError:
            h.update(rel.encode('utf-8'))
    return h.hexdigest()[:16]


def _evaluacion_hecha(ws: Workspace, plan: dict) -> dict | None:
    """El informe de una evaluación de la escalera ya terminada con el mismo plan (025:RF-73).

    El contexto firmado cambia en cada petición y no cuenta; el resto del plan es lo que se
    midió, con las variaciones activas en «Con proyecto». Solo vale un informe terminado (sin
    error ni cancelación), con variantes y de las últimas 24 h. (Pisco, 2026-10-24: se
    reutilizó para PA297 una evaluación cancelada y medida con la obra de SI293 inactiva.)
    """
    def clave(p: dict) -> str:
        # 098:RF-32: lo ya medido que se le pasó al guion no cambia qué se mide: no cuenta.
        return json.dumps({k: v for k, v in p.items() if k not in ('native_action_context', 'base_sin_fichero',
                                                                     'ya_medidas')},
                          sort_keys=True, ensure_ascii=False, default=str)

    buscada = clave(json.loads(json.dumps(plan, ensure_ascii=False, default=str)))
    limite = time.time() - VIGENCIA_EVALUACION_S
    for ruta in sorted(ws.plans_dir.glob('escalera_evaluar_*.json'), key=lambda p: p.stat().st_mtime,
                       reverse=True):
        informe = ws.out_dir / ruta.name
        try:
            if informe.stat().st_mtime < limite or clave(json.loads(ruta.read_text(encoding='utf-8'))) != buscada:
                continue
            datos = json.loads(informe.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        # 087:RF-50: una variante con error no se midió: no se reutiliza (CHI291, Pisco, 2026-11-04).
        if (isinstance(datos, dict) and datos.get('variantes') and not datos.get('error')
                and not datos.get('cancelado') and not any(v.get('error') for v in datos['variantes'])):
            return datos
    return None


def _motivo_en_barra(motivos) -> tuple[str | None, float | None]:
    import re as _re

    for m in motivos or []:
        hallado = _re.match(r'^(.*) a ([0-9.]+) p\.u\.$', str(m))
        if hallado:
            return hallado.group(1), float(hallado.group(2))
    return None, None


def _probar_alimentador_nuevo(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], zona: list[dict], n: int,
                              *, capex, alimentadores_nuevos: int, anio_casos: int | None, nombre: str,
                              oraculo) -> dict[str, Any]:
    """042:RF-130: el alimentador nuevo (expreso) de una zona, creado y medido en DIgSILENT con sus alimentadores en el
    año del análisis (098:RF-39, ``--anio-problemas`` con el año 0). Si no los deja en norma se retira y se dice por qué:
    la zona va a la SET nueva (RF-131). ``{'cumple', 'hecho', 'motivos'}``."""
    from ...aplicacion.demanda_medida import clave_codigo
    from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

    antes = {str(o.get('variacion')) for o in ws.obras_aplicadas or [] if o.get('project') == project.strip()}
    try:
        hecho = set_nueva_proponer(ws, ctx, project, feeders, zona, capex=capex,
                                   alimentadores_nuevos=alimentadores_nuevos, anio_casos=anio_casos, nombre=nombre,
                                   oraculo=oraculo, expreso=True, diferir=None)
    except UserError as exc:
        ctx.log(f'Zona {n}: el alimentador nuevo no se pudo plantear: {exc}; va a la SET nueva (042:RF-131).')
        return {'cumple': False, 'motivos': [str(exc)]}
    if not hecho.get('obras'):
        ctx.log(f"Zona {n}: sin alimentador nuevo que plantear ({'; '.join(hecho.get('avisos') or [])}); va a la SET "
                'nueva (042:RF-131).')
        return {'cumple': False, 'motivos': list(hecho.get('avisos') or [])}
    de_la_zona = sorted({next((f for f in feeders if clave_codigo(f) == clave_codigo(c.get('alimentador'))),
                              str(c.get('alimentador'))) for c in zona})
    perfil = completar_planeamiento(datos_perfil())[0]
    _rc, inf, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {
        'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': anio_casos, 'feeders': de_la_zona,
        'tasa': 0.0, 'anios': [0], 'parametros': perfil,
        'native_action_context': native_action_context(ws, project, de_la_zona, 'obras')},
        nombre='alimentador_nuevo_cumple', args=('--anio-problemas',))
    medido = (inf.get('anios') or {}).get('0') or {}
    if not inf.get('error') and medido.get('cumple'):
        ctx.log(f"Zona {n}: el alimentador nuevo deja {', '.join(de_la_zona)} en norma: no hace falta SET nueva "
                '(042:RF-130).')
        return {'cumple': True, 'hecho': hecho, 'motivos': []}
    motivos = [inf['error']] if inf.get('error') else list(medido.get('motivos') or [])
    variaciones = sorted({str(o.get('variacion')) for o in ws.obras_aplicadas or []
                          if o.get('project') == project.strip()} - antes)
    if variaciones:
        try:
            retirar_obras(ws, ctx, project, de_la_zona, variaciones)
        except UserError as exc:
            ctx.log(f'Zona {n}: no se pudo retirar el alimentador nuevo: {exc}.')
    ctx.log(f"Zona {n}: el alimentador nuevo no deja la zona en norma ({'; '.join(motivos[:3]) or 'sin medida'}): se "
            'retira y va a la SET nueva (042:RF-131).')
    return {'cumple': False, 'motivos': motivos}


def _anio_de_problemas(ws, ctx: JobContext, project: str, f: str, obras_corto, memo: dict | None, opciones: dict,
                       nombre: str | None) -> dict:
    """098:RF-39, RF-40: en qué año el alimentador, con la obra de corto plazo puesta, vuelve a salir de límites con la
    demanda proyectada (``(1 + tasa)^año``; las cargas nuevas, constantes, 030:RF-9).

    El oráculo corregido con lo medido (RF-30) lo busca año a año hasta el horizonte; DIgSILENT lo confirma solo en ese
    año y en el anterior. Sin oráculo, o si DIgSILENT no lo confirma, DIgSILENT lo busca por bisección. La obra de ese
    año no se busca aquí: la plantea el PIDE partiendo de la de corto plazo (072). CA191 (2026-11-07): «terna en 62
    tramos + 240 mm² en 9 tramos en 3 caminos» cumplía hoy y fallaba en el año 7 de los tres que se probaban."""
    try:
        return _buscar_anio_de_problemas(ws, ctx, project, f, obras_corto, memo, opciones, nombre)
    except UserError:
        raise
    except Exception as exc:  # noqa: BLE001 - la obra de hoy queda; el dato del informe falta y se dice
        ctx.log(f'{f}: no se pudo buscar el año en que vuelve a fallar: {exc} (098:RF-40).')
        return {'obra': nombre, 'anio': None, 'aviso': f'sin el año en que vuelve a fallar: {exc}'}


def _buscar_anio_de_problemas(ws, ctx: JobContext, project: str, f: str, obras_corto, memo: dict | None,
                              opciones: dict, nombre: str | None) -> dict:
    from ...aplicacion import escalera_optima as eo
    from ...dominio.perfil_empresa import completar_planeamiento, datos_perfil

    perfil = completar_planeamiento(datos_perfil(), opciones.get('tipo_cambio'))[0]
    p = eo.parametros(perfil, opciones.get('tipo_cambio'))
    alcance = _tasa_de_alcance(ws, project, f, p.tasa_largo_plazo)       # 031:RF-11
    tasa, horizonte = alcance['tasa'], int(p.horizonte_anios)
    out: dict[str, Any] = {'obra': nombre, 'horizonte': horizonte, 'tasa': tasa, 'anio': None, 'oraculo': None}
    desde = int(p.periodo_corto_plazo) + 1            # 098:RF-37: hasta el periodo ya se midió que aguanta
    if not tasa or tasa <= 0:
        out['aviso'] = 'sin tasa de crecimiento no hay año en que vuelva a fallar'
        return out
    prep = (memo or {}).get('oraculo_prep') or {}
    ora = prep.get('ora')
    candidato, por_oraculo = None, False
    if ora is not None and obras_corto is not None:
        from contextlib import nullcontext

        try:
            k = len(ora.nuevas)
            antes = ora.evaluaciones

            def cumple_oraculo(anio: int) -> bool:
                m = ora.medir(list(obras_corto), k, (1.0 + tasa) ** anio, f)
                return eo.definitiva(m.para_criterio(), p)[0]
            # 087:RF-59: el oráculo puede estar eligiendo otro alimentador en su hilo; se espera a que suelte.
            with prep.get('candado') or nullcontext():
                candidato = eo.primer_anio_que_falla(cumple_oraculo, desde, horizonte)
            por_oraculo = True
            out['oraculo'] = {'anio': candidato, 'flujos': ora.evaluaciones - antes}
        except Exception as exc:  # noqa: BLE001 - sin oráculo busca DIgSILENT
            ctx.log(f'{f}: el oráculo no puede buscar el año ({exc}): lo busca DIgSILENT (098:RF-39).')
    base = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'anio_casos': opciones.get('anio_casos'),
            'feeders': [f], 'tasa': tasa, 'parametros': perfil, 'tipo_cambio': opciones.get('tipo_cambio'),
            'native_action_context': native_action_context(ws, project, [f], 'obras')}

    def digsilent(**k) -> dict:
        _rc, inf, _rep = _guion_pf(ws, ctx, 'obras_pf.py', {**base, **k}, nombre='anio_problemas',
                                   args=('--anio-problemas',))
        if inf.get('error'):
            raise UserError(inf['error'])
        return inf

    medidos = 0
    if por_oraculo:
        anios = [candidato - 1, candidato] if candidato else [horizonte]
        inf = digsilent(anios=[a for a in anios if a >= desde - 1])
        medidos += int(inf.get('medidos') or 0)
        vistos = inf.get('anios') or {}
        confirma = (all(vistos.get(str(a), {}).get('cumple') for a in anios if a >= desde - 1 and a != candidato)
                    and (candidato is None or vistos.get(str(candidato), {}).get('cumple') is False))
        if confirma:
            out['anio'] = candidato
            out['motivos'] = (vistos.get(str(candidato)) or {}).get('motivos') or []
        else:
            ctx.log(f"{f}: el oráculo daba el año {candidato or f'más allá de {horizonte}'} y DIgSILENT no lo confirma: "
                    'lo busca DIgSILENT (098:RF-39).')
            por_oraculo = False
    if not por_oraculo:
        inf = digsilent(buscar=horizonte, desde=desde)
        medidos += int(inf.get('medidos') or 0)
        out['anio'] = inf.get('primer_anio')
        out['motivos'] = ((inf.get('anios') or {}).get(str(out['anio'])) or {}).get('motivos') or []
    out['medidos_digsilent'] = medidos
    out['barra'], out['u'] = _motivo_en_barra(out.get('motivos'))
    out['aviso'] = (f"con «{nombre or 'lo que tiene'}», vuelve a tener problemas en el año {out['anio']}"
                    + (f" ({out['barra']} a {out['u']:.3f} p.u.)" if out['barra'] else
                       f" ({'; '.join(out['motivos'][:2])})" if out.get('motivos') else '')
                    + '; la alternativa para ese año se plantea en el PIDE partiendo de la de corto plazo'
                    if out['anio'] else f"con «{nombre or 'lo que tiene'}», cumple hasta el horizonte de {horizonte} años")
    ctx.log(f"{f}: {out['aviso']} (DIgSILENT midió {_cuenta(medidos, 'año', 'años')}; 098:RF-40).")
    _anotar_en_la_elegida(ws, project, f, nombre, 'vuelve_a_fallar',
                          {k: out.get(k) for k in ('anio', 'barra', 'u', 'horizonte')})
    return out


def _anotar_en_la_elegida(ws, project: str, f: str, nombre: str | None, clave: str, dato) -> None:
    """098:RF-40, RF-41: un dato de la elegida guardada (el año en que vuelve a fallar, los bancos probados), para el
    informe y la web (042:RF-58)."""
    from ...aplicacion.demanda_medida import clave_codigo

    try:
        ruta = _ruta_alternativas_escalera(ws)
        datos = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except (AttributeError, OSError, ValueError):
        return
    cambio = False
    for llave, alts in (datos.get(project.strip()) or {}).items():
        if clave_codigo(str(llave).split(' · ')[0]) != clave_codigo(f) or ' · ' in str(llave):
            continue
        for a in alts or []:
            if a.get('elegida') and (nombre is None or a.get('nombre') == nombre):
                a[clave] = dato
                cambio = True
    if cambio:
        write_json_atomic(ruta, datos)


def _recomponer_por_diario(ws, project: str, informe: Mapping[str, Any]) -> list[str]:
    """098:RF-36: una sustitución que el proceso dejó con la nueva comprobada y que la orden siguiente completó en
    DIgSILENT: lo aplicado del espacio se pone al día con su diario (fuera la vieja, dentro la nueva con su elección)."""
    hechas = []
    for e in informe.get('especiales_recuperadas') or []:
        if e.get('accion') != 'sustitucion' or e.get('paso') != 'nueva_verificada':
            continue
        if e.get('proyecto') and e['proyecto'] != project.strip():
            continue
        fuera = set(e.get('viejas') or ())
        ws.obras_aplicadas = [o for o in ws.obras_aplicadas or []
                              if not (o.get('project') == project.strip() and o.get('variacion') in fuera)]
        for n in e.get('nuevas') or []:
            if n.get('variacion') and not any(o.get('variacion') == n['variacion'] and o.get('project') == project.strip()
                                              for o in ws.obras_aplicadas):
                registrar_obra_aplicada(ws, project, n['variacion'], dict(n.get('obra') or {}), origen=ORIGEN_ESCALERA,
                                        eleccion=e.get('eleccion'))
                hechas.append(n['variacion'])
    return hechas


def registrar_obra_aplicada(ws: Workspace, project: str, variacion: str, obra: dict,
                            operacion: dict | None = None, origen: str = ORIGEN_OPERADOR,
                            eleccion: dict | None = None) -> None:
    """Una obra aplicada en DIgSILENT, con su proyecto y su variación (017:RF-35).

    Al aplicarse sale de ``ws.obras``; sin este registro el informe de estudio no veía
    ninguna obra de «Con proyecto» (CA191, 2026-10-15: salió solo el estado actual).
    """
    ws.obras_aplicadas = [o for o in ws.obras_aplicadas
                          if not (o.get('project') == project.strip()
                                  and o.get('variacion') == variacion)]
    ws.obras_aplicadas.append({'project': project.strip(), 'variacion': variacion,
                               'obra': {k: v for k, v in obra.items() if k != 'id'},
                               'aplicada': time.time(),
                               # 098:RF-36: lo que abrió, cerró y cambió en el flujo, para deshacerlo si se retira;
                               # quién la eligió (solo la de la escalera se compara y se retira) y con qué datos.
                               **({'operacion': operacion} if operacion else {}),
                               'origen': origen, **({'eleccion': eleccion} if eleccion else {})})


def obras_ejecutar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                   ids: list[str] | None, otro_proyecto: str, *, simular: bool,
                   anio_casos: int | None = None,
                   apartar_cargas_de: list[str] | None = None,
                   apartar_variaciones: list[str] | None = None, en_conjunto: bool = False,
                   origen: str = ORIGEN_OPERADOR, eleccion: dict | None = None,
                   sustituir: dict | None = None) -> dict:
    """Simula o aplica las obras guardadas con ``tools/obras_pf.py`` (RF-56 a RF-87).

    098:RF-36: ``origen`` dice quién eligió las obras: la escalera, o el operador (o cualquier otro camino), cuyas obras
    la escalera nunca retira.

    Al aplicar, las obras que quedaron creadas en el proyecto salen del espacio (RF-95):
    también la que no converge en un caso, que se conserva en el proyecto (RF-67). La que
    no se pudo crear se queda, para corregirla.
    """
    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    action_context = native_action_context(ws, project, feeders, 'obras')
    elegidas = [o for o in ws.obras if not ids or o['id'] in ids]
    if not elegidas:
        raise UserError('No hay obras que simular ni aplicar: defina alguna primero.')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project),
            'feeders': action_context['feeders'],
            'no_copiar_a_con': list(TRANSFERENCIA_DESHECHA.get(project.strip()) or []),           # 098:RF-48
            'obras': [{k: v for k, v in o.items() if k != 'id'} for o in elegidas],
            'otro_proyecto': otro_proyecto.strip(),
            'native_action_context': action_context,
            'anio_casos': anio_casos}                                   # 025:RF-41
    if (eleccion or {}).get('procedencia_capex'):
        plan['procedencia_capex'] = eleccion['procedencia_capex']
    if apartar_cargas_de:
        plan['apartar_cargas_de'] = list(apartar_cargas_de)            # 025:RF-69
    if apartar_variaciones:
        plan['apartar_variaciones'] = list(apartar_variaciones)        # 042:RF-2
    if en_conjunto:
        plan['en_conjunto'] = True                                      # 042:RF-23
    if sustituir and not simular:
        plan['sustituir'] = {**dict(sustituir), 'eleccion': eleccion, 'origen': origen}          # 098:RF-36
    modo = 'simulacion' if simular else 'aplicacion'
    ctx.log(f"Proyecto de DIgSILENT: {plan['project']}  ·  {_cuenta(len(elegidas), 'obra', 'obras')}")
    # 098:RF-36: la sustitución no se corta a mitad: su diario en disco la completa o la deshace si el proceso muere.
    rc, informe, report = _guion_pf(ws, ctx, 'obras_pf.py', plan, nombre=f'obras_{modo}',
                                    args=('--simular',) if simular else (), cancelable=not plan.get('sustituir'))
    if informe.get('error') and not informe.get('obras'):
        raise UserError(informe['error'])
    aplicadas: list[str] = []
    if not simular:
        for fila in informe.get('obras') or []:
            n = int(fila.get('obra') or 0)
            if 1 <= n <= len(elegidas) and fila.get('variacion') and not fila.get('error'):
                aplicadas.append(elegidas[n - 1]['id'])
        with ws.lock:
            # 017:RF-35: lo aplicado se recuerda con su variación para el informe de estudio.
            for fila in informe.get('obras') or []:
                n = int(fila.get('obra') or 0)
                if 1 <= n <= len(elegidas) and elegidas[n - 1]['id'] in aplicadas:
                    # 017:RF-127: con lo que dejó la obra (el largo y los extremos del enlace).
                    hecho = {'enlace': fila['enlace']} if fila.get('enlace') else {}
                    if fila.get('instalaciones'):                                  # 084:RF-17
                        hecho['instalaciones'] = fila['instalaciones']
                    if fila.get('clase') in ('terna', 'seccion'):                  # 017:RF-155: su ficha
                        hecho.update({k: fila[k] for k in ('elementos', 'ubicacion') if fila.get(k)})
                    if fila.get('clase') == 'migracion' and fila.get('parte'):     # 017:RF-44, RF-42f
                        hecho.update(transformadores=fila['parte'].get('seds', 0),
                                     ramales=len(fila['parte'].get('ramales') or ()),
                                     sin_alimentar=fila['parte'].get('sin_alimentar'))
                    operacion = {k: fila[k] for k in ('abiertos', 'cerrados', 'valores', 'flujo_activado') if fila.get(k)}
                    registrar_obra_aplicada(ws, plan['project'], fila['variacion'],
                                            {**elegidas[n - 1], **hecho},
                                            {**operacion, 'variacion': fila['variacion']} if operacion else None,
                                            origen=origen, eleccion=eleccion)
            ws.obras = [o for o in ws.obras if o['id'] not in aplicadas]
            sust = informe.get('sustitucion') or {}
            if sust.get('hecha'):                                                  # 098:RF-36
                fuera = set(sust.get('retiradas') or ())
                ws.obras_aplicadas = [o for o in ws.obras_aplicadas
                                      if not (o.get('project') == plan['project'] and o.get('variacion') in fuera)]
            elif plan.get('sustituir'):
                # La nueva se deshizo: sus obras no se quedan pendientes en el espacio como si fueran del operador.
                ids = {o['id'] for o in elegidas}
                ws.obras = [o for o in ws.obras if o['id'] not in ids]
            _recomponer_por_diario(ws, plan['project'], informe)
            ws.save()
        # 024:RF-1 / RF-32: las obras pasan a «Con proyecto» con su alternativa del PIDE.
        from ...adaptadores.digital_twin.integration import obras_pide

        _gemelo(ws, ctx, plan, {**informe, 'obras': obras_pide(plan['obras'], informe.get('obras') or [])},
                caso='con_proyecto', rutas={'resultado': report})
    return {'returncode': rc, 'report': report.name, 'project': plan['project'],
            'informe': informe, 'aplicadas': aplicadas}


# ------------------------------------------------------------------ estudios
def estudios_catalogo(ws: Workspace | None = None, project: str = '') -> dict:
    """Estudios ofrecidos, los demás con lo que les falta y los límites del perfil (011:RF-23,
    RF-24, RF-35); con el espacio y el proyecto, los de la 012 según su libro y la licencia
    (012:RF-1, RF-4, RF-19)."""
    from dataclasses import asdict

    from ...aplicacion.estudios_pf import EstudiosError, estudios_no_ofrecidos, estudios_ofrecidos, limites_de_perfil

    try:
        limites, error = asdict(limites_de_perfil()), None
    except EstudiosError as exc:
        limites, error = None, str(exc)
    libro = _libro_empresa(ws, project) if ws is not None else None
    sin_lic = list(ws.sin_licencia) if ws is not None else []
    # 049:RF-2: las protecciones dicen lo que falta con lo que comprobó DIgSILENT y el perfil.
    capacidades = _capacidades_protecciones(ws, project) if ws is not None else None
    # 012:RF-73 a RF-82: lo cargado desde la web también cumple las entradas de los estudios.
    from .entradas_estudios_api import entradas_cargadas

    cargadas = entradas_cargadas(ws, project) if ws is not None else set()
    no_ofrecidos = estudios_no_ofrecidos(libro, sin_lic, capacidades=capacidades, perfil=_perfil_protecciones()[0],
                                         entradas=cargadas)
    return {'ofrecidos': [{'clave': e.clave, 'nombre': e.nombre}
                          for e in estudios_ofrecidos(libro, sin_lic, entradas=cargadas)],
            'no_ofrecidos': no_ofrecidos, 'limites': limites,
            'error_limites': error, 'limite_s': LIMITE_ESTUDIO_S,
            'datos_empresa': datos_empresa_estado(ws, project) if ws is not None else None}


# ------------------------------------------------------------------ protecciones (049)
def _carpeta_protecciones(ws: Workspace, project: str) -> Path:
    """Lo que el estudio de protecciones guarda de un proyecto: capacidades y evaluaciones."""
    return ws.out_dir / 'protecciones' / nombre_seguro(project.strip(), defecto='PROYECTO')


def _leer_json_o_none(ruta: Path) -> dict | None:
    try:
        return json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else None
    except (OSError, ValueError):
        return None


def _capacidades_protecciones(ws: Workspace, project: str) -> dict | None:
    """El último inventario de capacidades del proyecto (049:RF-1), o ``None`` si no se comprobó."""
    return _leer_json_o_none(_carpeta_protecciones(ws, project) / 'capacidades.json') if project.strip() else None


def _perfil_protecciones() -> tuple[dict, str | None]:
    """El perfil activo y el error si no se puede leer: sin perfil, ningún criterio (P13)."""
    from ...dominio.perfil_empresa import PerfilError, datos_perfil

    try:
        return datos_perfil(), None
    except PerfilError as exc:
        return {}, str(exc)


def _inventario_protecciones(ws: Workspace, project: str) -> dict:
    from ...aplicacion.estudios_pf import inventario_de_protecciones

    tablas = getattr(ws.dataset, 'equipment_tables', None) if ws.dataset is not None else None
    inventario = inventario_de_protecciones(_libro_empresa(ws, project), tablas_fuente=tablas)
    # 049:RF-2: más los confirmados desde sus ficheros de ajustes; con el mismo identificador, manda el confirmado.
    propios = protecciones_dispositivos(ws, project)
    if propios:
        ids = {str(d.get('id')) for d in propios}
        inventario['dispositivos'] = [d for d in inventario.get('dispositivos') or [] if str(d.get('id')) not in ids]
        inventario['dispositivos'] += propios
    return inventario


from ...adaptadores.documentos_solicitud import EXTENSIONES_IMAGEN  # noqa: E402 (017:RF-136 ampliada)

#: Los ficheros de ajustes que se leen en Protecciones (049:RF-2): texto, PDF o imagen.
EXTENSIONES_AJUSTES = ('.txt', '.pdf', '.csv', '.set', '.rdb', '.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp')


def protecciones_carpeta_ajustes(ws: Workspace, project: str) -> Path:
    return _carpeta_protecciones(ws, project) / 'ajustes'


def protecciones_dispositivos(ws: Workspace, project: str) -> list[dict]:
    """Los dispositivos confirmados desde sus ficheros de ajustes (049:RF-2); ninguno si no hay."""
    datos = _leer_json_o_none(_carpeta_protecciones(ws, project) / 'dispositivos.json')
    return [dict(d) for d in (datos or {}).get('dispositivos') or [] if isinstance(d, dict)]


def protecciones_ajustes_leer(ws: Workspace, ctx: JobContext | None, project: str, rutas: list[Path]) -> dict:
    """Lee los ficheros de ajustes de relés y reconectadores y propone un dispositivo por fichero (049:RF-2).

    Usuario (2026-11-13): en Protecciones se cargan los TXT y PDF de ajustes del alimentador en análisis; antes solo
    había «bloqueado» y la hoja «Protecciones» del libro de la empresa, en otra pestaña. Nada se guarda aquí: lo leído
    se confirma en la web (:func:`protecciones_dispositivos_guardar`).
    """
    from ...adaptadores.documentos_solicitud import texto_de_fichero
    from ...aplicacion.protecciones import leer_ajustes

    lecturas = []
    for ruta in rutas:
        avisos: list[str] = []
        try:
            texto, _metodo, avisos = texto_de_fichero(ruta)
        except Exception as exc:                    # noqa: BLE001 - un fichero ilegible se dice y se sigue
            lecturas.append({'fichero': ruta.name, 'dispositivo': {'fuente': ruta.name}, 'faltan': [],
                             'errores': [f'no se pudo leer: {exc}'], 'leidos': [], 'avisos': []})
            continue
        lectura = {**leer_ajustes(texto, ruta.name), 'fichero': ruta.name, 'avisos': list(avisos)}
        if ctx is not None:
            ctx.log(f'{ruta.name}: {_cuenta(len(lectura["leidos"]), "dato leído", "datos leídos")}; faltan {len(lectura["faltan"])}.')
        lecturas.append(lectura)
    return {'project': project.strip(), 'lecturas': lecturas}


def protecciones_dispositivos_guardar(ws: Workspace, project: str, dispositivos: list[dict]) -> dict:
    """Guarda los dispositivos que el operador confirmó, con lo que aún les falta (049:RF-2, RF-3)."""
    from ...aplicacion.protecciones import validar_dispositivo

    project = project.strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    previos = {str(d.get('id')): d for d in protecciones_dispositivos(ws, project)}
    for d in dispositivos:
        if not str(d.get('id') or '').strip():
            raise UserError('Cada dispositivo necesita su identificador.')
        _faltan, errores = validar_dispositivo(d)
        if errores:
            raise UserError('; '.join(errores))
        previos[str(d['id'])] = dict(d)
    carpeta = _carpeta_protecciones(ws, project)
    carpeta.mkdir(parents=True, exist_ok=True)
    write_json_atomic(carpeta / 'dispositivos.json', {'dispositivos': list(previos.values())})   # 001:RF-5 (H14)
    return protecciones_estado(ws, project)


def protecciones_estado(ws: Workspace, project: str) -> dict:
    """Disponibilidad, capacidades y resultados del estudio de protecciones (049:RF-1, RF-2, RF-7, RF-10).

    Lo que se publica nunca es «el flujo converge»: la disponibilidad dice qué falta, y una
    evaluación dice qué fallas se evaluaron, cuáles no y qué criterios no se cumplen.
    """
    from ...aplicacion.protecciones import (AVISO_SELECTIVIDAD, ProteccionesError, comparar_casos,
                                disponibilidad_protecciones)

    project = project.strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    perfil, error_perfil = _perfil_protecciones()
    capacidades = _capacidades_protecciones(ws, project)
    try:
        disponibilidad = disponibilidad_protecciones(_inventario_protecciones(ws, project), capacidades or {}, perfil)
    except ProteccionesError as exc:
        disponibilidad = {'disponible': False, 'faltan': [str(exc)], 'bloqueos': [], 'alcance': {}, 'criterios': {}}
    if error_perfil:
        disponibilidad['faltan'].append(f'el perfil de empresa no se puede leer: {error_perfil}')
        disponibilidad['disponible'] = False
    carpeta = _carpeta_protecciones(ws, project)
    evaluaciones = {}
    for ruta in sorted(carpeta.glob('evaluacion_*.json')) if carpeta.is_dir() else ():
        e = _leer_json_o_none(ruta)
        if e is not None:
            evaluaciones[ruta.stem.removeprefix('evaluacion_')] = e
    comparacion = None
    if 'sin_proyecto' in evaluaciones and 'con_proyecto' in evaluaciones:
        try:
            comparacion = comparar_casos(evaluaciones['sin_proyecto'], evaluaciones['con_proyecto'])
        except ProteccionesError as exc:
            comparacion = {'error': str(exc)}
    resumen = None
    if capacidades:
        resumen = {k: capacidades.get(k) for k in ('version', 'caso', 'comprobado', 'avisos')}
        resumen['dispositivos'] = {c: v.get('cuantos', 0) for c, v in (capacidades.get('clases') or {}).items()}
    return {'project': project, 'disponibilidad': disponibilidad, 'capacidades': resumen,
            'evaluaciones': evaluaciones, 'comparacion': comparacion, 'aviso': AVISO_SELECTIVIDAD}


def protecciones_capacidades(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                             ejecutar_ordenes: bool) -> dict:
    """El inventario de la versión conectada (049:RF-1), como trabajo del carril de DIgSILENT."""
    project = project.strip()
    if not project:
        raise UserError('Elija el proyecto de DIgSILENT.')
    firmado = native_action_context(ws, project, feeders, 'protecciones')
    plan = {'project': project, 'folder': carpeta_de(ws, project), 'feeders': firmado['feeders'],
            'ejecutar_ordenes': bool(ejecutar_ordenes), 'native_action_context': firmado}
    ctx.log(f'Capacidades de protecciones en {project}')
    rc, informe, report = _guion_pf(ws, ctx, 'protecciones_pf.py', plan, nombre='protecciones_capacidades',
                                    args=('--capacidades',), cancelable=False)
    if rc == 0 and not informe.get('error'):
        informe['comprobado'] = datetime.now().isoformat(timespec='seconds')
        carpeta = _carpeta_protecciones(ws, project)
        carpeta.mkdir(parents=True, exist_ok=True)
        write_json_atomic(carpeta / 'capacidades.json', informe)
    return {'returncode': rc, 'report': report.name, 'informe': informe}


def protecciones_preparar(ws: Workspace, project: str, feeders: list[str], caso: str, periodo: str,
                          fallas: list[dict]) -> dict:
    """El plan de fallas, validado sin DIgSILENT (049:RF-2, RF-4, RF-8).

    Con el estudio bloqueado se dice la lista de lo que falta y no se encola nada: un trabajo
    que solo puede fallar no aporta, y la web tiene que enseñar el motivo (049:RF-10).
    """
    from ...aplicacion.protecciones import ProteccionesError, contexto_de_capacidades, plan_protecciones

    estado = protecciones_estado(ws, project)
    d = estado['disponibilidad']
    if not d['disponible']:
        raise UserError('El estudio de protecciones está bloqueado. Falta: ' + '; '.join(d['faltan'] + d['bloqueos']))
    capacidades = _capacidades_protecciones(ws, project) or {}
    if caso != capacidades.get('caso'):
        raise UserError(f'Las capacidades se comprobaron en «{capacidades.get("caso")}», no en «{caso}»: '
                        'compruébelas en el caso que va a estudiar.')
    inventario = _inventario_protecciones(ws, project)
    firmado = native_action_context(ws, project.strip(), feeders, 'protecciones')
    perfil, _error = _perfil_protecciones()
    try:
        contexto = contexto_de_capacidades(firmado, capacidades, caso, periodo, perfil, inventario['dispositivos'])
        plan = plan_protecciones(contexto, {**inventario, 'generacion': capacidades.get('generacion') or [],
                                            'capacidades': capacidades}, fallas)
    except ProteccionesError as exc:
        raise UserError(str(exc)) from exc
    return {**plan, 'folder': carpeta_de(ws, project), 'native_action_context': firmado}


def protecciones_ejecutar(ws: Workspace, ctx: JobContext, plan: dict) -> dict:
    """Las fallas en DIgSILENT y su evaluación con los criterios del perfil (049:RF-4 a RF-7)."""
    from ...aplicacion.protecciones import ProteccionesError, escribir_reporte, evaluar_coordinacion

    ctx.log(f"Protecciones: {_cuenta(len(plan['fallas']), 'falla', 'fallas')} en «{plan['caso']}» de {plan['project']}")
    rc, informe, report = _guion_pf(ws, ctx, 'protecciones_pf.py', plan, nombre='protecciones_fallas')
    if rc != 0 or informe.get('error'):
        return {'returncode': rc, 'report': report.name, 'informe': informe, 'evaluacion': None}
    perfil, _error = _perfil_protecciones()
    try:
        evaluacion = evaluar_coordinacion(informe.get('fallas') or [], {'dispositivos': plan['dispositivos']}, perfil)
    except ProteccionesError as exc:
        raise UserError(str(exc)) from exc
    evaluacion = {**evaluacion, 'contexto': plan['contexto'], 'clave_contexto': plan['clave_contexto'],
                  'caso': plan['caso'], 'cancelado': bool(informe.get('cancelado'))}
    carpeta = _carpeta_protecciones(ws, plan['project'])
    carpeta.mkdir(parents=True, exist_ok=True)
    write_json_atomic(carpeta / f"evaluacion_{plan['rol']}.json", evaluacion)
    rutas = escribir_reporte(evaluacion, carpeta, f"protecciones_{plan['rol']}")
    return {'returncode': rc, 'report': report.name, 'informe': informe, 'evaluacion': evaluacion,
            'ficheros': {k: Path(v).name for k, v in rutas.items()}}


# ------------------------------------------------------------------ libro de la empresa (012)
def _libro_empresa(ws: Workspace | None, project: str):
    """El ``datos_empresa.Libro`` guardado con el proyecto, o ``None`` (012:RF-19, RF-20)."""
    from ...aplicacion.datos_empresa import Libro

    meta = (ws.datos_empresa.get(project.strip()) if ws is not None else None) or {}
    libro = Libro.desde_dict(meta['libro']) if meta.get('libro') else None
    # 012:RF-81: más las tasas, tiempos y costes cargados en la web para este proyecto.
    if ws is None:
        return libro
    from ...adaptadores.entradas_estudios import combinar_con_libro
    from .entradas_estudios_api import guardadas

    return combinar_con_libro(libro, guardadas(ws, project))


def datos_empresa_estado(ws: Workspace, project: str) -> dict | None:
    """El libro del proyecto, su fecha de carga y lo que trae (012:RF-20)."""
    from ...aplicacion.datos_empresa import resumen

    meta = ws.datos_empresa.get(project.strip())
    libro = _libro_empresa(ws, project)
    if not meta or libro is None:
        return None
    return {**resumen(libro), 'nombre': meta['nombre'], 'cargado': meta['cargado'],
            'aplicado': meta.get('aplicado')}


def datos_empresa_subir(ws: Workspace, project: str, ruta: Path, nombre: str) -> dict:
    """Valida el libro entero al subirlo, sin abrir DIgSILENT, y lo guarda con el proyecto
    (012:RF-6, RF-16, RF-20, RF-62, RF-63). Un libro con errores no reemplaza al anterior."""
    from ...aplicacion.datos_empresa import DatosEmpresaError, leer_libro

    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT del libro.')
    try:
        libro = leer_libro(ruta, nombre, red=ws.dataset)
    except DatosEmpresaError as exc:
        raise UserError(str(exc)) from exc
    carpeta = ws.root / 'datos_empresa' / nombre_seguro(project.strip())
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / (nombre_seguro(Path(nombre).stem, defecto='libro') + Path(nombre).suffix.lower())
    if Path(ruta).resolve() != destino.resolve():
        import shutil

        shutil.copyfile(ruta, destino)
    with ws.lock:
        ws.datos_empresa[project.strip()] = {
            'path': str(destino), 'nombre': nombre, 'libro': libro.a_dict(),
            'cargado': datetime.now().isoformat(timespec='seconds'), 'aplicado': None}
        ws.save()
    return datos_empresa_estado(ws, project) or {}


def datos_empresa_plantilla(ws: Workspace) -> Path:
    """La plantilla descargable del libro (012:RF-7)."""
    from ...aplicacion.datos_empresa import plantilla

    return plantilla(ws.out_dir / 'plantilla_datos_empresa.xlsx')


def _clases_de_la_entrada(ws: Workspace, feeders: list[str]) -> dict[str, str]:
    """Clase de cada equipo de maniobra de la entrada cargada, por su número (012:RF-26).

    El DGS escribe interruptores, reconectadores y fusibles con el mismo ``aUsage``; sin la
    entrada, el guion solo reconoce los seccionadores y bloquea lo demás, como la 011
    (RF-129) con la transferencia.
    """
    ds = ws.dataset
    if ds is None:
        return {}
    cortos = set(feeders)
    out = {}
    for network_id, filas in getattr(ds, 'switching_by_feeder', {}).items():
        if network_id in cortos or feeder_short_name(network_id) in cortos:
            for clase, fila in filas:
                if fila.get('EqNumber'):
                    out[str(fila['EqNumber'])] = clase
    return out


def datos_empresa_aplicar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str]) -> dict:
    """Escribe el libro en la variación «Datos de confiabilidad» (012:RF-20 a RF-27, RF-69)."""
    libro = _libro_empresa(ws, project)
    if libro is None:
        raise UserError('El proyecto no tiene libro de la empresa: súbalo primero.')
    pedidos = list(dict.fromkeys(f.strip() for f in feeders if f.strip()))
    if not pedidos:
        raise UserError('Marque los alimentadores a los que aplicar el libro.')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': pedidos,
            'libro': libro.a_dict(), 'clases_equipo': _clases_de_la_entrada(ws, pedidos),
            'native_action_context': native_action_context(ws, project, pedidos, 'confiabilidad')}
    ctx.log(f"Libro {ws.datos_empresa[project.strip()]['nombre']} → {project.strip()}")
    rc, informe, report = _guion_pf(ws, ctx, 'confiabilidad_pf.py', plan, nombre='datos_confiabilidad',
                                    args=('--aplicar-datos',))
    exigir_guion(rc, informe, 'El libro no se aplicó')                                  # 086:RF-133
    if rc == 0 and not informe.get('error'):
        with ws.lock:
            meta = ws.datos_empresa[project.strip()]
            meta['aplicado'] = datetime.now().isoformat(timespec='seconds')
            if informe.get('libro_derivado'):
                # 012:RF-88: el histórico subido sin red convertida queda con las tasas que dio la
                # exposición leída del proyecto de DIgSILENT, y con su origen: el catálogo de
                # estudios y los informes usan desde ahora esas tasas.
                meta['libro'] = informe['libro_derivado']
            ws.save()
    return {'returncode': rc, 'report': report.name, 'informe': informe}


def faltan_recalibrar(ajuste: dict, pedidos: Sequence[str]) -> tuple[list[str], list[str]]:
    """091:RF-20, RF-22: de los pedidos, los que solo tienen la calibración y los que no dicen su tipo."""
    informes = ajuste.get('informes') or ([ajuste['informe']] if ajuste.get('informe') else [])
    tipos = {i.get('feeder'): (i.get('tipo_ajuste') or {}).get('tipo') for i in informes if isinstance(i, dict)}
    faltan = [f for f in pedidos if tipos.get(f) == 'CALIBRACION']
    sin_tipo = [f for f in pedidos if f in tipos and not tipos[f]]
    return faltan, sin_tipo


def avisos_de_recalibracion(ajuste: dict, pedidos: Sequence[str]) -> list[str]:
    """091:RF-20, RF-22: el orden es calibración, recalibración y estudio; lo que no lo sigue se avisa.

    La calibración solo cuadra la P: estudiar sobre ella es estudiar una red sin la revisión de la Q (TM192,
    2026-11-05). No se rechaza: nada bloquea salvo la red vacía, y el operador decide con el aviso a la vista.
    """
    faltan, sin_tipo = faltan_recalibrar(ajuste, pedidos)
    avisos = [f'{f}: solo tiene la calibración; falta recalibrar (paso 2.4) antes de los estudios: se estudia '
              'igual.' for f in faltan]
    return avisos + [f'{f}: su ajuste es anterior a la spec 091 y no dice su tipo; no consta su recalibración.'
                     for f in sin_tipo]


#: Los casos del conversor, en su orden de estudio (037:RF-3); por defecto, si el operador no elige otros.
CASOS_DEL_CONVERSOR = (('sin', 'Sin proyecto'), ('cargas', 'Cargas nuevas'), ('con', 'Con proyecto'))


def _nombre_del_rol(nombre: str, anio: Any) -> str:
    return f'{nombre} {anio}' if anio else nombre


def _casos_elegidos(casos: list[str] | None) -> list[str]:
    """Los nombres de los casos que eligió el operador, sin repetir y en su orden (011:RF-130)."""
    return list(dict.fromkeys(str(c).strip() for c in (casos or []) if str(c).strip()))


def _registros_de_entradas(ws: Workspace, project: str) -> dict:
    """Las entradas de los estudios cargadas desde la web para este proyecto (012:RF-83 a RF-86)."""
    from .entradas_estudios_api import registros_para_plan

    return registros_para_plan(ws, project)


def _estudios_sin_calibracion(ws: Workspace, project: str, pedidos: list[str], claves: list[str],
                              lim, libro, limite_s: float | None, opciones: dict | None,
                              casos: list[str]) -> dict:
    """El plan sin un ajuste a la máxima en el espacio: el estado de cada caso tal como está en DIgSILENT.

    011:RF-131. Orden del usuario (2026-11-13): «en la web 4.2 · Estudios yo debería hacer esos estudios en
    cualquier proyecto físico existente en DIgSILENT, con cualquier caso». Antes se paraba con «primero hay que
    calibrar». Sin calibración no hay objetivos de cabecera ni tolerancia del ajuste: no se inventan, se omiten,
    y no se preparan los casos del conversor (casos_pf.py los crearía); cada caso se estudia por su nombre.
    """
    from dataclasses import asdict

    if not pedidos:
        raise UserError('Marque al menos un alimentador para los estudios.')
    elegidos = casos or [n for _rol, n in CASOS_DEL_CONVERSOR]
    avisos = ['Este espacio no tiene una calibración aplicada en el proyecto: se estudia cada caso tal como '
              'está en DIgSILENT, sin comparar la cabecera con los objetivos de una calibración.']
    if not casos:
        avisos.append('No se eligió ningún caso: se estudian los del conversor que tenga el proyecto ('
                      + ', '.join(elegidos) + '); el que no exista se dice y se sigue con los demás.')
    token = uuid.uuid4().hex[:12]
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': pedidos,
            'base': None, 'calibrado': False, 'casos_elegidos': elegidos, 'estudios': claves,
            'limites': asdict(lim), 'anio_casos': None,
            'limite_s': float(limite_s or LIMITE_ESTUDIO_S), 'objetivos': {}, 'tolerancia': None,
            'opciones': dict(opciones or {}), 'libro': libro.a_dict() if libro is not None else None,
            'libro_cargado': (ws.datos_empresa.get(project.strip()) or {}).get('cargado'),
            'clases_equipo': _clases_de_la_entrada(ws, pedidos), 'avisos': avisos,
            # 012:RF-83 a RF-86: lo cargado desde la web también vale para un proyecto sin calibración de esta web.
            'entradas': _registros_de_entradas(ws, project),
            'native_action_context': native_action_context(ws, project, pedidos, 'estudios')}
    return _guardar_plan_estudios(ws, token, plan, [], avisos)


def _guardar_plan_estudios(ws: Workspace, token: str, plan: dict, excluidos: list, avisos: list) -> dict:
    ws.plans_dir.mkdir(parents=True, exist_ok=True)
    path = ws.plans_dir / f'estudios_{token}.json'
    write_json_atomic(path, plan)                                     # 001:RF-5 (H14)
    with ws.lock:
        ws.cargas_planes[token] = {'kind': 'estudios', 'path': str(path),
                                   'project': plan['project'], 'feeders': plan['feeders'],
                                   'applicable': True}
    casos = plan.get('casos_elegidos') or [_nombre_del_rol(n, plan['anio_casos'])
                                           for _rol, n in CASOS_DEL_CONVERSOR]
    return {'token': token, 'kind': 'estudios', 'project': plan['project'],
            'feeders': plan['feeders'], 'estudios': plan['estudios'], 'excluidos': excluidos,
            'casos': casos, 'calibrado': bool(plan.get('calibrado', True)),
            'avisos': avisos, 'limites': plan['limites'], 'limite_s': plan['limite_s']}


def estudios_plan(ws: Workspace, project: str, feeders: list[str], estudios: list[str],
                  ajuste: dict | None, limites: dict | None = None,
                  limite_s: float | None = None, opciones: dict | None = None,
                  casos: list[str] | None = None) -> dict:
    """Valida y guarda el plan de los estudios sobre la base calibrada (RF-12 a RF-15, RF-25).

    La base es la del último ajuste aplicado, la misma de las cargas (RF-12). Sin ajuste se
    estudia el estado de cada caso tal como está en DIgSILENT y se avisa (RF-131, que cambia
    RF-13); un alimentador sin variación de ajuste queda fuera, con el motivo (RF-14); uno que
    no cuadró se estudia y se avisa (RF-15). ``casos`` son los casos de DIgSILENT que eligió el
    operador por su nombre; sin ninguno, los del conversor (RF-130).
    """
    from dataclasses import asdict

    from ...aplicacion.estudios_pf import EstudiosError, limites_de_perfil, validar_estudios

    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    requested_for_gate = list(dict.fromkeys(f.strip() for f in feeders if f.strip()))
    native_action_context(ws, project, requested_for_gate, 'estudios')
    libro = _libro_empresa(ws, project)
    try:
        from .entradas_estudios_api import entradas_cargadas, registros_para_plan

        claves = list(validar_estudios(estudios, libro, ws.sin_licencia,          # 012:RF-4, RF-19
                                       entradas=entradas_cargadas(ws, project)))  # 012:RF-73 a RF-82
        lim = limites_de_perfil().con(**(limites or {}))
    except EstudiosError as exc:
        raise UserError(str(exc)) from exc
    elegidos = _casos_elegidos(casos)
    if ajuste is None:
        return _estudios_sin_calibracion(ws, project, requested_for_gate, claves, lim, libro,
                                         limite_s, opciones, elegidos)
    base = base_del_ajuste(ajuste, project)
    pedidos = list(dict.fromkeys(feeders)) or list(base['feeders'])
    excluidos = [x for x in base['excluidos'] if x['feeder'] in pedidos]
    fuera = {x['feeder'] for x in excluidos}
    excluidos += [{'feeder': f, 'motivo': 'no está calibrado'}
                  for f in pedidos if f not in base['feeders'] and f not in fuera]
    estudiables = [f for f in pedidos if f in base['feeders']]
    if not estudiables:
        raise UserError('Ningún alimentador marcado tiene su ajuste aplicado: primero hay que '
                        'calibrar.')
    avisos = [f"{a['feeder']}: su ajuste no cuadró ({a.get('motivo') or 'fuera de tolerancia'}); "
              'se estudia igual.' for a in base['ajustes']
              if a['feeder'] in estudiables and not a.get('cuadrado')]
    avisos += avisos_de_recalibracion(ajuste, estudiables)                   # 091:RF-20, RF-22
    token = uuid.uuid4().hex[:12]
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': estudiables,
            'base': base, 'calibrado': True, 'casos_elegidos': elegidos, 'avisos': avisos,
            'estudios': claves, 'limites': asdict(lim),
            'anio_casos': base.get('anio_casos'),
            'limite_s': float(limite_s or LIMITE_ESTUDIO_S),
            'objetivos': {a['feeder']: a.get('objetivo') for a in base['ajustes']
                          if isinstance(a.get('objetivo'), dict)},
            'tolerancia': float(ajuste.get('tolerancia') or 0.01),
            # Spec 012: opciones de los estudios (RF-37, RF-45, RF-53), el libro con que se
            # estudia, nombrado con su fecha (RF-20), y la clase de los equipos (RF-26).
            'opciones': dict(opciones or {}),
            'libro': libro.a_dict() if libro is not None else None,
            'libro_cargado': (ws.datos_empresa.get(project.strip()) or {}).get('cargado'),
            'clases_equipo': _clases_de_la_entrada(ws, estudiables),
            # 012:RF-83 a RF-86: lo cargado desde la web (Pcc, perfiles…) viaja al guion.
            'entradas': registros_para_plan(ws, project),
            'native_action_context': native_action_context(
                ws, project, estudiables, 'estudios',
            )}
    return _guardar_plan_estudios(ws, token, plan, excluidos, avisos)


def set_nueva_operacion(ws: Workspace, ctx: JobContext, project: str, feeders: list[str], *,
                        accion: str = 'diagnostico', cambios: list[dict] | None = None,
                        desactivar_variaciones: list[str] | None = None,
                        sincronizar_cargas: bool = False, conciliar_fases: bool = False,
                        verificar_flujos: bool = False,
                        salidas: list[dict] | None = None,
                        ajustes_flujo: dict[str, int] | None = None,
                        limites: dict[str, float] | None = None, limite_s: float = 1200,
                        reabrir: bool = True) -> dict:
    """Diagnóstico y refuerzos sobre una SET existente, por el arnés y con fuente vinculada.

    063:RF-36 a RF-38. <sitio> ya estaba situada y dimensionada: recrearla duplicaría
    activos y borraría la evidencia de sus conexiones. Cada cambio se valida por ruta
    nativa y se evalúa conservando las cargas y el escenario original.
    """
    from dataclasses import asdict

    from ...aplicacion.estudios_pf import limites_de_perfil

    if accion not in ('diagnostico', 'evaluar', 'aplicar'):
        raise UserError('La acción de la SET debe ser diagnóstico, evaluación o aplicación.')
    action_context = native_action_context(ws, project, feeders, 'obras')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': list(feeders),
            'native_action_context': action_context, 'accion': accion,
            'cambios': list(cambios or []), 'desactivar_variaciones': list(desactivar_variaciones or []),
            'sincronizar_cargas': sincronizar_cargas, 'ajustes_flujo': dict(ajustes_flujo or {}),
            'conciliar_fases': conciliar_fases,
            'verificar_flujos': verificar_flujos,
            'salidas': list(salidas or []),
            'limites': asdict(limites_de_perfil().con(**(limites or {}))),
            # El inventario estructural no consume demandas ni valida cargas previstas.
            # El clon histórico puede no incluir los planes comerciales posteriores.
            'nuevas': ([] if accion == 'diagnostico' and not verificar_flujos
                       else _cargas_nuevas_aplicadas(ws, project)), 'reabrir': reabrir}
    ctx.log(f'{project}: {accion} de SET existente; no se crea ni se desplaza la SET.')
    rc, informe, report = _guion_pf(ws, ctx, 'set_nueva_operacion_pf.py', plan,
                                   nombre='set_nueva_operacion', cancelable=False, limite_s=limite_s)
    if informe.get('error'):
        raise UserError(informe['error'])
    return {'project': project, 'returncode': rc, 'report': report.name, 'informe': informe,
            'aceptada': bool(informe.get('aceptada'))}


def _alternativas_del_proyecto(ws: Workspace, project: str, feeders: list[str]) -> list[dict]:
    """Las alternativas del informe con las obras aplicadas del proyecto (017:RF-128)."""
    from ...adaptadores.informes import alternativas_de_obras

    marcados = set(feeders)
    return alternativas_de_obras([a for a in ws.obras_aplicadas if a.get('project') == project
                                  and a['obra'].get('alimentador') in marcados])


def estudios_ejecutar(ws: Workspace, ctx: JobContext, token: str) -> dict:
    """Prepara los casos y ejecuta cada estudio en «Sin proyecto» y luego en «Con proyecto»
    (RF-25), cada uno en su proceso con su límite (RF-39, RF-40).

    Cancelar termina el estudio en curso, no empieza otro y conserva los terminados
    (RF-41): los ficheros se escriben con lo que haya.

    086:RF-11: la corrida queda registrada desde que empieza y se actualiza tras cada estudio. Lo que
    no termina no deja informe, y el registro es lo único que distingue «no terminó» de «no hay»: sin
    él, el informe tomaba por fecha el flujo de la corrida anterior. Si la web muere a media corrida,
    el registro se queda ``en_curso``, y eso también se dice.
    """
    meta = ws.cargas_planes.get(token)
    if meta is None or meta.get('kind') != 'estudios' or not Path(meta['path']).is_file():
        raise UserError('El plan de los estudios ya no existe: vuelva a prepararlo.')
    plan = json.loads(Path(meta['path']).read_text(encoding='utf-8'))
    corrida = {'token': token, 'project': plan['project'], 'feeders': list(plan['feeders']),
               'pedidos': list(plan['estudios']), 'inicio': time.time_ns(), 'estado': 'en_curso', 'estudios': []}
    _guardar_corrida(ws, corrida)
    try:
        return _correr_estudios(ws, ctx, token, plan, corrida)
    except BaseException as exc:
        _guardar_corrida(ws, {**corrida, 'estado': 'fallida', 'error': str(exc)})
        raise


def _guardar_corrida(ws: Workspace, corrida: dict) -> None:
    ws.out_dir.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ws.out_dir / f"estudios_corrida_{corrida['token']}.json", corrida)


def _correr_estudios(ws: Workspace, ctx: JobContext, token: str, plan: dict, corrida: dict) -> dict:
    """Los estudios de :func:`estudios_ejecutar`, con su registro al día (086:RF-11)."""
    from ...aplicacion.estudios_pf import (
        COLUMNAS_RESULTADOS, COLUMNAS_VIOLACIONES, CON_PROYECTO, SIN_PROYECTO, Limites,
        escribir_csv, filas_resultados, filas_violaciones,
    )
    from .jobs import JobCancelled

    nombres = {'sin': SIN_PROYECTO, 'cargas': 'Cargas nuevas', 'con': CON_PROYECTO}
    anio = plan.get('anio_casos')
    calibrado = plan.get('base') is not None
    elegidos = list(plan.get('casos_elegidos') or [])
    # 011:RF-130: con calibración, un caso elegido que es uno del conversor (con su año) conserva su rol, y con
    # él lo que hace hoy (el desvío de cabecera de «Sin proyecto», la herencia de «Con proyecto»). Cualquier
    # otro, y todos sin calibración (RF-131), se estudian por su nombre, tal como están.
    rol_de_nombre = {_nombre_del_rol(n, anio): r for r, n in CASOS_DEL_CONVERSOR} if calibrado else {}
    pedidos = [(rol_de_nombre.get(c, 'caso'), c) for c in elegidos]
    casos, casos_report = {}, None
    feeders = plan['feeders']
    if calibrado and (not elegidos or any(r != 'caso' for r, _c in pedidos)):
        ctx.log(f"Proyecto de DIgSILENT: {plan['project']}  ·  preparar los casos")
        from ...adaptadores.powerfactory_binding import caso_base_verificado

        _rc, casos, casos_report = _guion_pf(
            ws, ctx, 'casos_pf.py', {
                **{k: plan[k] for k in ('project', 'folder', 'feeders', 'base')},
                'anio_casos': anio, 'incluir_cargas_nuevas': True,
                'nuevas': _cargas_nuevas_aplicadas(ws, plan['project']),
                'native_action_context': plan['native_action_context'],
                # 015:RF-17: sin «Caso base» verificado no se crean «Sin» ni «Con proyecto».
                'caso_base_sin_verificar': caso_base_verificado(ws, plan['project'], plan['feeders']),
            },
            nombre='casos', cancelable=False)
        if casos.get('error'):
            raise UserError(casos['error'])                                # RF-13, RF-16
        feeders = casos.get('feeders') or plan['feeders']
        estudiables = ['sin'] + [r for r in ('cargas', 'con')
                                 if (casos.get('casos') or {}).get(r, {}).get('estudiable')]
        if elegidos:
            for r, c in pedidos:
                if r != 'caso' and r not in estudiables:
                    ctx.log(f'«{c}» no tiene cargas nuevas ni obras que estudiar: no se estudia.')
            pedidos = [(r, c) for r, c in pedidos if r == 'caso' or r in estudiables]
        else:
            pedidos = [(r, nombres[r]) for r in estudiables]
    else:
        ctx.log(f"Proyecto de DIgSILENT: {plan['project']}  ·  casos por su nombre: {', '.join(elegidos)}")
    corrida['feeders'] = list(feeders)
    total = len(pedidos) * len(plan['estudios'])
    resultados, informes, cancelado, n = [], [], False, 0
    red, capacidad, propuestas = [], [], []                   # spec 012
    try:
        for rol, nombre_pedido in pedidos:
            etiqueta = nombres.get(rol, nombre_pedido)
            for estudio in plan['estudios']:
                if ctx.cancel.is_set():
                    cancelado = True
                    break
                ctx.progress(n, total, f'{estudio} · {etiqueta}')
                n += 1
                sub = {'project': plan['project'], 'folder': plan['folder'], 'feeders': feeders,
                       'estudio': estudio, 'caso': rol, 'objetivos': plan['objetivos'],
                       'anio_casos': anio,
                       'tolerancia': plan['tolerancia'], 'stamp': token,
                       'native_action_context': plan['native_action_context'],
                       # Spec 012: lo que necesitan sus guiones.
                       **{k: plan.get(k) for k in ('limites', 'opciones', 'libro', 'clases_equipo', 'entradas')}}
                if rol == 'caso':
                    sub['nombre_caso'] = nombre_pedido                      # 011:RF-133
                if rol == 'con' and estudio in ('flujo', 'flujo_desequilibrado'):
                    # 017:RF-130: cada alternativa del informe medida en esta misma ejecución.
                    alternativas = _alternativas_del_proyecto(ws, plan['project'], feeders)
                    if len(alternativas) > 1:
                        sub['alternativas'] = alternativas
                rc, inf, report = _guion_pf(ws, ctx, 'estudios_pf.py', sub,
                                            nombre=f'estudio_{rol}_{estudio}', cancelable=False,
                                            limite_s=plan['limite_s'])
                if inf.get('no_terminado'):
                    ctx.log(f'{estudio} en «{etiqueta}»: {inf["error"]}; se sigue con el siguiente.')
                elif estudio == 'flujo' and rol in CASO_DEL_ROL and not inf.get('error'):
                    # 024:RF-1 / RF-28: el estado de cada caso, observado con su flujo. 045:RF-1: también
                    # «Cargas nuevas», que no se capturaba y no llegaba a ser un episodio de la red.
                    _gemelo(ws, ctx, sub, inf, caso=CASO_DEL_ROL[rol], rutas={'resultado': report})
                informes.append({'rol': rol, 'caso': etiqueta, 'estudio': estudio, 'returncode': rc,
                                 'nombre_caso': inf.get('nombre_caso') or (
                                     nombre_pedido if rol == 'caso' else _nombre_del_rol(etiqueta, anio)),
                                 'report': report.name, 'error': inf.get('error'),
                                 'no_terminado': bool(inf.get('no_terminado')),
                                 'obras_activas': inf.get('obras_activas') or [],     # RF-68
                                 'avisos': inf.get('avisos') or []})
                for f, medida in sorted((inf.get('medidas') or {}).items()):
                    resultados.append({'caso': etiqueta, 'alimentador': f,
                                       'estudio': estudio, **medida})
                _resultados_de_red(ws, estudio, etiqueta, inf, red, capacidad, propuestas)
                corrida['estudios'] = informes
                _guardar_corrida(ws, corrida)
            if cancelado:
                break
    except JobCancelled:
        cancelado = True
    if cancelado:
        ctx.log('Cancelado: se conservan los estudios terminados.')
    corrida.update(estudios=informes, estado='cancelada' if cancelado else 'terminada')
    _guardar_corrida(ws, corrida)
    limites = Limites(**plan['limites'])
    ficheros = []
    result_rows = filas_resultados(resultados, limites) if resultados else []
    violation_rows = filas_violaciones(resultados, limites) if resultados else []
    if resultados:
        for nombre, filas, columnas in (
                ('resultados', result_rows, COLUMNAS_RESULTADOS),
                ('violaciones', violation_rows, COLUMNAS_VIOLACIONES)):
            destino = escribir_csv(filas, columnas, ws.out_dir / f'estudios_{nombre}_{token}.csv')
            ficheros.append(destino.name)
    from ...aplicacion.estudios_red_pf import COLUMNAS_CAPACIDAD, COLUMNAS_RED, comparar, filas_red

    red_rows = filas_red(red) if red else []
    for nombre, filas, columnas in (('red', red_rows, COLUMNAS_RED),                # 012:RF-59
                                    ('capacidad', capacidad, COLUMNAS_CAPACIDAD)):  # 012:RF-49
        if filas:
            ficheros.append(escribir_csv(filas, columnas, ws.out_dir / f'estudios_{nombre}_{token}.csv').name)
    fiab = {c: {r['alimentador']: r for r in red if r['estudio'] == 'fiabilidad' and r['caso'] == c}
            for c in (SIN_PROYECTO, CON_PROYECTO)}
    resultado = {
        'token': token, 'project': plan['project'], 'feeders': feeders, 'casos': casos,
        'casos_report': casos_report.name if casos_report is not None else None,
        'estudios': informes, 'ficheros': ficheros,
        'medidas': resultados, 'resultados': result_rows, 'violaciones': violation_rows,
        'red': red_rows, 'capacidad': capacidad, 'propuestas': propuestas,
        'comparacion_ens': (comparar(fiab[SIN_PROYECTO], fiab[CON_PROYECTO])            # 012:RF-68
                            if any(fiab.values()) else None),
        'libro': ({'nombre': (plan['libro'] or {}).get('nombre'), 'cargado': plan.get('libro_cargado')}
                  if plan.get('libro') else None),                                   # 012:RF-20
        # 011:RF-130, RF-131: qué casos se pidieron y si había calibración, para el resumen (017:RF-142).
        'casos_estudiados': [c for _r, c in pedidos], 'calibrado': calibrado,
        'avisos_plan': list(plan.get('avisos') or []), 'limites': plan['limites'],
        'estudios_pedidos': list(plan['estudios']), 'cancelado': cancelado}
    # 017:RF-142: lo que el resumen ejecutivo lee después, sin volver a DIgSILENT (las medidas por barra, no).
    write_json_atomic(ws.out_dir / f'estudios_resultado_{token}.json',
                      {k: v for k, v in resultado.items() if k != 'medidas'})
    return resultado


#: Tope de violaciones en el Word del resumen, además de la hoja (017:RF-142); el libro y los CSV llevan todas.
TOPE_FILAS_RESUMEN = 40


def _resultado_guardado(ws: Workspace, token: str) -> dict:
    # El token lo da el plan (12 hexadecimales): nada de rutas que salgan de la salida del espacio.
    ruta = ws.out_dir / f'estudios_resultado_{token}.json'
    if not re.fullmatch(r'[0-9a-f]{12}', token) or not ruta.is_file():
        raise UserError('No hay un resultado guardado de esos estudios: ejecútelos (4.2) y vuelva a pedir el '
                        'resumen.')
    return json.loads(ruta.read_text(encoding='utf-8'))


def estudios_resumen(ws: Workspace, token: str) -> dict:
    """El resumen ejecutivo de una corrida de estudios, con lo que guardó al ejecutarse (017:RF-142, RF-143).

    Orden del usuario (2026-11-13): «una vez ejecutado cualquier estudio, yo debería hacer un informe o resumen
    ejecutivo». Se arma con el resultado guardado de la corrida, nunca con otra ejecución de DIgSILENT (como los
    informes de la 017): casos, estudios, resultados principales y violaciones, con sus cifras.
    """
    from ...adaptadores.informe_docx import escribir_resumen_estudios
    from ...adaptadores.libro_informe import ConfigLibro
    from ...dominio.perfil_empresa import datos_perfil

    from ...adaptadores.informes import ConfigInforme, InformeError

    resultado = _resultado_guardado(ws, token)
    destino = ws.out_dir / f'resumen_ejecutivo_estudios_{token}.docx'
    perfil = datos_perfil()
    # 066:RF-1, RF-2: el libro solo si el perfil de la empresa declara el de sus informes.
    con_libro = ConfigLibro.de_perfil(perfil, raiz_local(project_root())) is not None
    # 017:RF-142, decisión del usuario (2026-11-13): una hoja del informe modelo de la empresa. Sin modelo, o con uno
    # que no se puede abrir, la plantilla neutra (086:RF-31) y el motivo en los huecos: el resumen nunca se niega.
    modelo, rotulos, aviso = None, {}, None
    try:
        config = ConfigInforme.de_perfil(perfil, raiz_local(project_root()))
        ruta = config.modelos.get('estudio')
        if ruta is not None and Path(ruta).is_file():
            modelo, rotulos = Path(ruta), dict(config.rotulos_cabecera)
        elif ruta is not None:
            aviso = f'El informe modelo del perfil no está en {ruta}: el resumen va en la plantilla neutra.'
    except InformeError as exc:
        aviso = f'El perfil no da un informe modelo usable ({exc}): el resumen va en la plantilla neutra.'
    hecho = escribir_resumen_estudios(destino, resultado, libro=con_libro, modelo=modelo, rotulos=rotulos,
                                      tope=TOPE_FILAS_RESUMEN)
    if aviso:
        hecho['huecos'] = [aviso, *hecho['huecos']]
    return {'token': token, 'project': resultado.get('project'), 'docx': destino.name,
            'xlsx': hecho['xlsx'], 'huecos': hecho['huecos'], 'conclusiones': hecho['conclusiones']}


def _resultados_de_red(ws: Workspace, estudio: str, caso: str, inf: dict, red: list, capacidad: list,
                       propuestas: list) -> None:
    """Lo que devuelve un estudio de la 012 en las filas de sus ficheros y en las propuestas
    que el operador puede aceptar como obra (RF-39, RF-40, RF-47, RF-49, RF-56, RF-58, RF-59)."""
    from ...aplicacion.estudios_red_pf import filas_capacidad

    if inf.get('sin_licencia') and inf['sin_licencia'] not in ws.sin_licencia:     # RF-4
        with ws.lock:
            ws.sin_licencia.append(inf['sin_licencia'])
            ws.save()
    fiable = inf.get('fiable', True)
    if estudio == 'reconectadores':
        prop = inf.get('propuesta') or {}
        mejora = (inf.get('mejora') or {}).get('reduccion_kwh')
        for f, lista in sorted((prop.get('por_alimentador') or {}).items()):
            red.append({'caso': caso, 'alimentador': f, 'estudio': estudio, 'reconectadores': len(lista),
                        'mejora_kwh': mejora, 'fiable': fiable})
            propuestas += [{'tipo': 'reconectador', 'caso': caso, 'mejora_kwh': mejora, **p} for p in lista]
        return
    for f, fila in sorted((inf.get('red') or {}).items()):
        extra = {'bancos': len(fila.get('bancos') or [])} if estudio == 'condensadores' else {}
        red.append({'caso': caso, 'alimentador': f, 'estudio': estudio,
                    **{k: v for k, v in fila.items() if not isinstance(v, (list, dict))}, **extra,
                    'fiable': bool(fila.get('fiable', True) and fiable)})
        for b in fila.get('bancos') or []:
            propuestas.append({'tipo': 'condensador', 'caso': caso, 'alimentador': f, **b})
    if inf.get('nodos'):
        capacidad += filas_capacidad(caso, inf['nodos'])


# ------------------------------------------------------------------ transferencia
def _seccionadores_de_la_entrada(ws: Workspace, feeders: list[str]) -> list[str]:
    """Números de equipo de los seccionadores de la entrada cargada (RF-129).

    Solo hacen falta para un proyecto convertido antes de que el DGS distinguiera los
    seccionadores; sin entrada cargada, el guion lo dice.
    """
    return sorted(n for n, clase in _clases_de_la_entrada(ws, feeders).items() if clase == 'SWITCH')


def instantes_de_transferencia(ws: Workspace, cabecera_job_id: str | None,
                               feeders: list[str]) -> dict:
    """Periodo, candidatos y cobertura del instante común de dos alimentadores (013:RF-22,
    RF-27, RF-28), con las curvas de la máxima de cabecera buscada en 2.2 (sin id, la última).

    No se suman máximas independientes: cada candidato es un registro que los dos tienen a
    la misma fecha y hora. Sin periodo elegido no hay transferencia (RF-9); sin instantes
    comunes, tampoco (RF-29). Es memoria, no libros: tras reiniciar la web hay que volver a
    buscar la máxima.
    """
    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion.transferencia_pf import (
        candidatos_de_transferencia, curva_del_alimentador, en_el_periodo, instantes_comunes,
    )

    with ws.lock:
        job_id = cabecera_job_id or next(reversed(ws.curvas_cabecera), '')
        curvas = dict(ws.curvas_cabecera.get(job_id) or {})
        criterio = dict(ws.criterio_cabecera.get(job_id) or {})
    if not curvas:
        raise UserError('Busque antes la máxima de cabecera de los dos alimentadores (2.2): la '
                        'transferencia se calcula en sus registros de un mismo instante.')
    periodo = criterio.get('periodo')
    if not periodo:
        raise UserError('Elija el mes (o todo el año) y vuelva a buscar la máxima de cabecera: sin '
                        'periodo no se calcula la transferencia.')
    por_alim = {}
    for f in feeders:
        de_f = [e['curva'] for e in curvas.values()
                if clave_codigo(str(e.get('alimentador') or '')) == clave_codigo(f) and e.get('curva')]
        if not de_f:
            raise UserError(f'La última máxima buscada no tiene la cabecera de {f}: búsquela con '
                            'los dos alimentadores marcados.')
        por_alim[f] = curva_del_alimentador(de_f)
    instantes = instantes_comunes(por_alim, periodo)
    if not instantes:
        raise UserError(f'{feeders[0]} y {feeders[1]} no tienen ningún registro de cabecera a la misma '
                        f'fecha y hora en {periodo}: sin un instante común no se puede afirmar la '
                        'transferencia.')
    candidatos, cobertura = candidatos_de_transferencia(instantes, *feeders)
    cobertura['registros'] = {f: sum(1 for t, _kw, _q in c if en_el_periodo(t, periodo))
                              for f, c in por_alim.items()}
    return {'periodo': periodo, 'cabecera_job_id': job_id, 'cobertura': cobertura,
            'instantes': [{'fecha': i.fecha.isoformat(sep=' '),
                           'objetivos': {f: list(v) for f, v in i.objetivos.items()}} for i in candidatos]}


def transferencia_ejecutar(ws: Workspace, ctx: JobContext, project: str, feeders: list[str],
                           casos: list[str], limites: dict | None = None,
                           cabecera_job_id: str | None = None) -> dict:
    """Transferencia de carga entre dos alimentadores con ``tools/transferencia_pf.py``
    (RF-104 a RF-129) en el instante común del periodo (spec 013), con su libro descargable
    (RF-121; 013:RF-26)."""
    feeders = list(dict.fromkeys(f.strip() for f in feeders if f.strip()))
    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    if len(feeders) != 2:
        raise UserError('Elija dos alimentadores distintos.')
    action_context = native_action_context(ws, project, feeders, 'transferencia')
    temporal = instantes_de_transferencia(ws, cabecera_job_id, feeders)
    token = uuid.uuid4().hex[:12]
    fichero = ws.out_dir / f'transferencias_{token}.xlsx'
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': feeders,
            'casos': list(casos), 'limites': dict(limites or {}),
            'seccionadores': _seccionadores_de_la_entrada(ws, feeders),
            'native_action_context': action_context, **temporal}
    ctx.log(f"Proyecto de DIgSILENT: {plan['project']}  ·  transferencia {feeders[0]} ↔ {feeders[1]}")
    ctx.log(f"  {temporal['periodo']}: {_cuenta(temporal['cobertura']['instantes_comunes'], 'instante común', 'instantes comunes')}, "
            f"{_cuenta(len(temporal['instantes']), 'candidato no dominado', 'candidatos no dominados')} que se verifican en DIgSILENT")
    rc, informe, report = _guion_pf(ws, ctx, 'transferencia_pf.py', plan, nombre='transferencia',
                                    args=('--fichero', str(fichero)))
    if informe.get('error') and not informe.get('resultados'):
        raise UserError(informe['error'])
    from ...aplicacion.estudios_pf import CON_PROYECTO

    # 024:RF-1: la transferencia no cambia el proyecto; queda el estado del caso en que corrió.
    episodio = _gemelo(ws, ctx, plan, informe,
                       caso='con_proyecto' if CON_PROYECTO in casos else 'sin_proyecto',
                       rutas={'resultado': report})
    return {'returncode': rc, 'report': report.name, 'project': plan['project'],
            'fichero': fichero.name if fichero.is_file() else None, 'informe': informe,
            'digital_twin_episode': episodio}


# ------------------------------------------------------------------ guiones del operador
def guiones_listar(ws: Workspace, ctx: JobContext, project: str) -> dict:
    """Los guiones DPL y Python de los casos y de la carpeta de guiones (RF-27)."""
    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    bound = alimentadores_vinculados(ws, project.strip())
    action_context = native_action_context(ws, project, list(bound), 'guion')
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project),
            'feeders': list(bound), 'native_action_context': action_context}
    ctx.log(f'Proyecto de DIgSILENT: {plan["project"]}  ·  leer los guiones del operador')
    rc, informe, report = _guion_pf(ws, ctx, 'estudios_pf.py', plan, nombre='guiones',
                                    args=('--guion',), cancelable=False)
    if informe.get('error'):
        raise UserError(informe['error'])
    return {'returncode': rc, 'report': report.name, 'project': plan['project'],
            'guiones': informe.get('guiones') or []}


def guion_ejecutar(ws: Workspace, ctx: JobContext, project: str, nombre: str, origen: str,
                   parametros: dict[str, str], casos: list[str],
                   limite_s: float | None = None) -> dict:
    """Un guion del operador en cada caso pedido, con sus parámetros (RF-28 a RF-30).

    Cada caso va en su proceso, con el límite de los estudios. Si en un caso el guion
    devuelve error, se informa con su código y su salida y se sigue con el otro (RF-30).
    """
    from ...aplicacion.estudios_pf import CON_PROYECTO, SIN_PROYECTO
    from .jobs import JobCancelled

    if not project.strip() or not nombre.strip():
        raise UserError('Elija el proyecto y el guion.')
    bound = alimentadores_vinculados(ws, project.strip())
    action_context = native_action_context(ws, project, list(bound), 'guion')
    roles = {SIN_PROYECTO: 'sin', CON_PROYECTO: 'con'}
    malos = [c for c in casos if c not in roles]
    if malos or not casos:
        raise UserError(f'Los guiones se ejecutan en «{SIN_PROYECTO}» o «{CON_PROYECTO}»'
                        + (f', no en {", ".join(malos)}.' if malos else '.'))
    resultados, cancelado = [], False
    try:
        for n, caso in enumerate(casos):
            if ctx.cancel.is_set():
                cancelado = True
                break
            ctx.progress(n, len(casos), f'{nombre} · {caso}')
            plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'caso': roles[caso],
                    'feeders': list(bound), 'native_action_context': action_context,
                    'guion': {'nombre': nombre.strip(), 'origen': origen},
                    'parametros': dict(parametros)}
            rc, inf, report = _guion_pf(ws, ctx, 'estudios_pf.py', plan, nombre='guion',
                                        args=('--guion',), cancelable=False,
                                        limite_s=limite_s or LIMITE_ESTUDIO_S)
            if inf.get('error'):
                ctx.log(f'{nombre} en «{caso}»: {inf["error"]}; se sigue.')
            else:
                # 024:RF-1 / RF-29: lo que hace un guion del operador es intencional.
                _gemelo(ws, ctx, plan, inf, caso=f"{plan['caso']}_proyecto", rutas={'resultado': report},
                        manual=True)
            resultados.append({'caso': caso, 'returncode': rc, 'report': report.name,
                               'codigo_guion': inf.get('codigo_guion'), 'salida': inf.get('salida') or [],
                               'error': inf.get('error'), 'no_terminado': bool(inf.get('no_terminado'))})
    except JobCancelled:
        cancelado = True
    return {'project': project.strip(), 'guion': nombre.strip(), 'origen': origen,
            'resultados': resultados, 'cancelado': cancelado}


# ------------------------------------------------------------------ informes (spec 017)
#: Lo que puede separarse la cabecera del flujo desequilibrado de la del equilibrado (063:RF-45).
TOLERANCIA_FLUJOS = 0.02


def _corridas_de_estudios(ws: Workspace, project: str | None) -> list[dict]:
    """Las corridas registradas del proyecto, de la más reciente a la más antigua (086:RF-11)."""
    corridas = []
    for ruta in ws.out_dir.glob('estudios_corrida_*.json'):
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not project or str(datos.get('project') or '').strip() == project.strip():
            corridas.append(datos)
    return sorted(corridas, key=lambda c: c.get('inicio') or 0, reverse=True)


def _corrida_del_alimentador(corridas: list[dict], alimentador: str | None) -> dict | None:
    """La última corrida que pidió un flujo de ese alimentador.

    Una corrida de solo contingencias, o de otro alimentador, no deja sin datos a este: con AL01
    estudiado y después AL02, el informe de AL01 fallaba porque miraba solo el último (086:RF-11).
    """
    from ...aplicacion.demanda_medida import clave_codigo

    for corrida in corridas:
        if not set(corrida.get('pedidos') or ()) & set(ESTUDIOS_DEL_INFORME):
            continue
        if alimentador is None or any(clave_codigo(f) == clave_codigo(alimentador) for f in corrida.get('feeders') or ()):
            return corrida
    return None


def _diagnostico_de_flujos(sin: dict | None, cargas: dict | None, con: dict | None, alimentador: str,
                           lim) -> dict | None:
    """Lo que ocasionan las cargas nuevas y si «Con proyecto» lo corrige, con los flujos guardados de 4.2 (017:RF-106).

    Sin el flujo de «Cargas nuevas» no hay diagnóstico (``None``): sin cargas nuevas no hay nada que atribuirles.
    """
    from ...adaptadores.informes import diagnostico_de_cargas

    def medida(f):
        return ((f or {}).get('medidas') or {}).get(alimentador)
    if medida(cargas) is None:
        return None
    geo = ((cargas or {}).get('geo') or {}).get(alimentador) or ((sin or {}).get('geo') or {}).get(alimentador)
    return diagnostico_de_cargas(medida(sin), medida(cargas), medida(con), lim, geo)


def diagnostico_cargas(ws: Workspace, project: str, feeders: list[str]) -> dict:
    """El diagnóstico de cada alimentador para el panel de 4.2, con la última corrida de cada uno (086:RF-11)."""
    from ...aplicacion.estudios_pf import limites_de_perfil

    lim = limites_de_perfil()
    corridas = _corridas_de_estudios(ws, project)
    out = {}
    for f in feeders:
        c = _corrida_del_alimentador(corridas, f)
        flujos = {rol: _ultimo_estudio(ws, rol, project, None if c else f, c) for rol in ('sin', 'cargas', 'con')}
        d = _diagnostico_de_flujos(flujos['sin'], flujos['cargas'], flujos['con'], f, lim)
        if d is not None:
            out[f] = {**d, 'corrida': (c or {}).get('token')}
    return {'project': project.strip(), 'diagnosticos': out}


def ultimo_estudio(ws: Workspace, rol: str, project: str | None = None, alimentador: str | None = None,
                   corrida: dict | None = None) -> dict | None:
    """El flujo de ese caso con el que se arma el informe: el de la corrida, nunca el de otra.

    El informe se arma con lo que guardaron los estudios al ejecutar «Sin proyecto» y
    «Con proyecto» desde la web, no con otra ejecución de DIgSILENT (el usuario,
    2026-10-15). Se prefiere el flujo desequilibrado: da la tensión de cada fase (RF-17).
    Con ``project``, solo los de ese proyecto: un espacio puede haber estudiado otro antes.

    086:RF-11, RF-12: de la última corrida de ``alimentador`` (o de ``corrida``), y si esa no lo tiene,
    ``None``: tomar el último fichero por fecha daba, con «Con proyecto» cancelado, un «factible» con
    el flujo de la corrida anterior. Solo los flujos guardados sin registro, de antes de esta spec, se
    buscan por fecha; quien los use lo dice con :func:`_avisos_de_la_corrida`.

    063:RF-45: el desequilibrado solo vale si su cabecera cuadra con la del equilibrado. En SM298
    (2026-11-02) daba 11 873 kW frente a los 9 284 kW medidos, y el informe salía con cuellos del
    185 % que no existen; entonces se usa el equilibrado y lo dice ``_aviso_flujo``.
    """
    corrida = corrida or _corrida_del_alimentador(_corridas_de_estudios(ws, project), alimentador)

    def leer(fichero: Path) -> dict | None:
        try:
            datos = json.loads(fichero.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None                         # un informe a medias no impide el informe
        medidas = datos.get('medidas') or {}
        if not medidas or (alimentador is not None and alimentador not in medidas):
            return None
        return {**datos, '_fichero': fichero.name, **({'_corrida': corrida['token']} if corrida else {})}

    def ultimo(desequilibrado: bool) -> dict | None:
        if corrida is not None:
            estudio = 'flujo_desequilibrado' if desequilibrado else 'flujo'
            fila = next((e for e in corrida.get('estudios') or ()
                         if e.get('rol') == rol and e.get('estudio') == estudio and not e.get('no_terminado')), None)
            return leer(ws.out_dir / fila['report']) if fila else None
        patron = f'estudio_{rol}_flujo_{"desequilibrado_" if desequilibrado else ""}*.json'
        for fichero in sorted(ws.out_dir.glob(patron), key=lambda p: p.stat().st_mtime, reverse=True):
            if not desequilibrado and 'desequilibrado' in fichero.name:
                continue
            datos = leer(fichero)
            if datos is None:
                continue
            if project and str(datos.get('project') or '').strip() not in ('', project.strip()):
                continue
            return datos
        return None

    des, equi = ultimo(True), ultimo(False)
    if equi is not None:
        # En el flujo equilibrado DIgSILENT da las tres fases iguales: el informe lleva una sola
        # tensión, la trifásica (RF-18).
        equi['medidas'] = {f: {**m, 'vm_min_fases': None} for f, m in equi['medidas'].items()}
    if des is None or equi is None:
        return des or equi
    for f, m in des['medidas'].items():
        a, b = m.get('cabecera_kw'), (equi['medidas'].get(f) or {}).get('cabecera_kw')
        if a and b and abs(a - b) > TOLERANCIA_FLUJOS * abs(b):
            return {**equi, '_aviso_flujo': (
                f'El flujo desequilibrado de {f} da {a:,.0f} kW en cabecera y el equilibrado {b:,.0f} kW: no '
                'cuadra con la calibración, y el informe usa el equilibrado.')}  # 063:RF-45
    return des


#: 002:RF-5 (spec 111): ``ultimo_estudio`` es el nombre público para los demás módulos; el privado, alias para este
#: módulo y para las pruebas que lo sustituyen.
_ultimo_estudio = ultimo_estudio


def _avisos_de_la_corrida(corrida: dict | None, flujos: dict[str, dict | None], alimentador: str,
                          opcionales: tuple[str, ...] = ()) -> list[str]:
    """Lo que el informe no tiene de su corrida, con su motivo (086:RF-12): se entrega y lo dice.

    ``opcionales``: los casos que, si la corrida terminó y no los estudió, no faltan. Un informe de
    estudio sin obras no tiene «Con proyecto», y no por eso le falta algo.
    """
    # Va también al Word, y el Word no nombra los casos de DIgSILENT: habla de estados (017:RF-29).
    nombres = {'sin': 'estado actual', 'cargas': 'estado proyectado sin obras', 'con': 'estado proyectado'}
    avisos = [d['_aviso_flujo'] for d in flujos.values() if d and d.get('_aviso_flujo')]
    if corrida is None:
        usados = [nombres[r] for r, d in flujos.items() if d and d.get('_fichero')]
        if usados:
            avisos.append(f"Los flujos de {', '.join(usados)} se guardaron sin registro y no están ligados a "
                          'ninguna corrida: pueden ser de una ejecución anterior; repita los estudios.')  # 086:RF-11
        return avisos
    estado = corrida.get('estado')
    for rol, datos in flujos.items():
        filas = [e for e in corrida.get('estudios') or ()
                 if e.get('rol') == rol and e.get('estudio') in ESTUDIOS_DEL_INFORME]
        fallidas = [e for e in filas if e.get('no_terminado') or e.get('error')]
        caso = f'{nombres[rol]} de {alimentador}'
        if datos is not None:
            avisos += [f"El flujo desequilibrado del {caso} no sirve en esta corrida ({e.get('error') or 'no terminó'}): "
                       'el informe usa el equilibrado.'
                       for e in fallidas if e['estudio'] == 'flujo_desequilibrado']
            continue
        if fallidas:
            motivo = '; '.join(f"{e['estudio']}: {e.get('error') or 'no terminó'}" for e in fallidas)
        elif estado == 'en_curso':
            motivo = 'la corrida no terminó: se interrumpió o sigue en curso'
        elif estado == 'cancelada':
            motivo = 'la corrida se canceló antes de estudiarlo'
        elif estado == 'fallida':
            motivo = f"la corrida falló: {corrida.get('error') or 'vea el Registro'}"
        elif filas:
            motivo = 'el flujo no trae ese alimentador'
        elif rol in opcionales:
            continue
        else:
            motivo = 'esta corrida no lo estudió'
        avisos.append(f"Sin el flujo del {caso} en la corrida {corrida['token']} ({motivo}): el informe no usa uno "
                      'anterior; repita los estudios.')                  # 086:RF-12
    return avisos


def _flujos_del_informe(ws: Workspace, project: str | None, alimentador: str, roles: tuple[str, ...],
                        opcionales: tuple[str, ...] = (), token: str | None = None
                        ) -> tuple[dict[str, dict | None], dict | None, list[str]]:
    """Los flujos de un informe, todos de una corrida, esa corrida y lo que falta (086:RF-11, RF-12).

    ``token``: la corrida que acaba de lanzar el botón del informe; sin él, la última del alimentador.
    """
    corridas = _corridas_de_estudios(ws, project)
    corrida = next((c for c in corridas if c.get('token') == token), None) if token else None
    corrida = corrida or _corrida_del_alimentador(corridas, alimentador)
    flujos = {rol: _ultimo_estudio(ws, rol, project, alimentador, corrida) for rol in roles}
    return flujos, corrida, _avisos_de_la_corrida(corrida, flujos, alimentador, opcionales)


def _flujo_que_falta(project: str | None, alimentador: str) -> dict:
    """El caso de un flujo que su corrida no tiene: no converge para el informe, y no inventa nada."""
    return {'project': project, 'medidas': {alimentador: {'converge': False}}, '_fichero': None}


def _calibracion_del_estudio(ws: Workspace, estudio: dict, alimentador: str) -> dict:
    """La última calibración del alimentador: del proyecto del estudio si lo dice; si no, la única que haya."""
    proyecto = str(estudio.get('project') or '').strip()
    candidatas = ([ws.calibraciones.get(proyecto, {}).get(alimentador)] if proyecto else
                  [c.get(alimentador) for c in ws.calibraciones.values()])
    candidatas = [c for c in candidatas if c]
    return candidatas[0] if len(candidatas) == 1 else {}


def _fijas_de_la_calibracion(ws: Workspace, estudio: dict, alimentador: str) -> list[dict]:
    """Los clientes fijos de la última calibración del alimentador (015:RF-65)."""
    return list(_calibracion_del_estudio(ws, estudio, alimentador).get('fijas') or [])


def informe_estudio(ws: Workspace, ctx: JobContext | None, formulario: dict) -> dict:
    """Escribe el informe de estudio eléctrico de un alimentador (spec 017, RF-1b, RF-29, RF-30).

    Estado actual: el último flujo de «Sin proyecto»; proyectado: el de «Con proyecto» con
    las obras del espacio que están en ese caso. Los datos del cliente y del encabezado
    son los del formulario: del modelo solo se toma la forma.
    """
    from datetime import date as _date

    from ...aplicacion.estudios_pf import CON_PROYECTO, SIN_PROYECTO, Limites
    from ...adaptadores.informe_docx import DatosEstudio, escribir_informe_estudio
    from ...adaptadores.informes import (Caso, ConfigInforme, Encabezado, Etapa, InformeError, bajo_limite, etapa_de_obras,
                            obra_para_informe)
    from ...dominio.perfil_empresa import datos_perfil

    plan = _copia_del_plan(formulario)                                                # RF-105
    alimentador = str(formulario.get('alimentador') or '').strip()
    if not alimentador:
        raise UserError('Indique el alimentador del informe.')
    try:
        config = ConfigInforme.de_perfil(datos_perfil(), raiz_local(project_root()))
        limites = formulario.get('limites') or {}
        if limites:
            config = config.con_limites(**{k: limites.get(k) for k in
                                           ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct')})
        config = _bandas_del_formulario(config, formulario)                           # 086:RF-35
        config.modelo('estudio')
    except InformeError as exc:
        raise UserError(str(exc)) from exc
    lim: Limites = config.limites

    proyecto = str(formulario.get('project') or '').strip() or None
    flujos, corrida, avisos = _flujos_del_informe(ws, proyecto, alimentador, ('sin', 'con', 'cargas'),
                                                  opcionales=('con', 'cargas'))
    sin, con = flujos['sin'], flujos['con']
    if sin is None:
        # 086:RF-12: de una corrida que no llegó se entrega el informe diciéndolo; sin ninguna, no hay nada que entregar.
        if corrida is None:
            raise UserError(f'No hay un flujo de «{SIN_PROYECTO}» de {alimentador}: ejecute antes el '
                            'estudio de flujo en el paso de estudios.')
        sin = _flujo_que_falta(proyecto, alimentador)
    actual = Caso.desde_medida(SIN_PROYECTO, sin['medidas'][alimentador], lim)
    etapas = []
    obras = [o for o in (ws.obras or []) if o.get('alimentador') == alimentador
             and CON_PROYECTO in (o.get('casos') or [])]
    # 017:RF-35: y las ya aplicadas cuya variación está activa en el flujo de «Con proyecto».
    activas = set((con or {}).get('obras_activas') or [])
    obras += [a['obra'] for a in ws.obras_aplicadas
              if a.get('variacion') in activas and a['obra'].get('alimentador') == alimentador
              and (proyecto is None or a.get('project') == proyecto)]
    clave = etapa_de_obras(obras)
    fuentes = [sin['_fichero']] if sin['_fichero'] else []
    geo_sin = (sin.get('geo') or {}).get(alimentador) or {}
    # 017:RF-128: con alternativas medidas, una etapa por alternativa con sus obras propias;
    # el plano de cada una resalta todas las obras que lleva (RF-133).
    alternativas = [a for a in (con or {}).get('alternativas') or []
                    if alimentador in (a.get('medidas') or {})]
    resaltar: dict[str, dict] = {}
    geo_de: dict[str, dict] = {}
    existentes = sin['medidas'][alimentador].get('bancos') or []
    barras_nuevas = _barras_de_cargas_nuevas(ws, proyecto, alimentador)

    def bajas(medida: dict) -> dict | None:
        """086:RF-49: las barras bajas de la etapa, frente a «Sin proyecto»; guardadas ya por los estudios."""
        return bajo_limite(sin['medidas'][alimentador], medida, lim, barras_cargas=barras_nuevas,
                           tolerancia_pu=_tolerancia_pu_del_perfil())

    if con is not None and len(alternativas) > 1:
        por_variacion = {a['variacion']: a['obra'] for a in ws.obras_aplicadas
                         if a['obra'].get('alimentador') == alimentador
                         and (proyecto is None or a.get('project') == proyecto)}
        previas: set[str] = set()
        for alt in alternativas:
            geo_alt = (alt.get('geo') or {}).get(alimentador) or {}
            propias = [por_variacion[v] for v in alt['variaciones']
                       if v in por_variacion and v not in previas]
            todas = [por_variacion[v] for v in alt['variaciones'] if v in por_variacion]
            previas |= set(alt['variaciones'])
            # La consigna de cabecera es un ajuste de operación: va detrás de las obras.
            propias.sort(key=lambda o: o.get('clase') == 'consigna')
            descritas = [_obra_con_trechos(obra_para_informe(o), geo_alt, geo_sin) for o in propias]
            etapas.append(Etapa(alt['clave'], caso=Caso.desde_medida(
                CON_PROYECTO, alt['medidas'][alimentador], lim), obras=tuple(descritas),
                anio=formulario.get('anio'), valle=valle_de_la_obra(ws, proyecto, alimentador),
                bajo_limite=bajas(alt['medidas'][alimentador])))
            resaltar[alt['clave']] = _resaltar(todas, geo_alt, geo_sin, existentes)
            geo_de[alt['clave']] = geo_alt
        fuentes.append(con['_fichero'])
    elif con is not None and alimentador in (con.get('medidas') or {}) and clave:
        geo_con = (con.get('geo') or {}).get(alimentador) or {}
        etapas.append(Etapa(clave, caso=Caso.desde_medida(CON_PROYECTO, con['medidas'][alimentador], lim),
                            obras=tuple(_obra_con_trechos(obra_para_informe(o), geo_con, geo_sin)
                                        for o in obras),
                            anio=formulario.get('anio'), valle=valle_de_la_obra(ws, proyecto, alimentador),
                            bajo_limite=bajas(con['medidas'][alimentador])))
        resaltar[clave] = _resaltar(obras, geo_con, geo_sin, existentes)
        geo_de[clave] = geo_con
        fuentes.append(con['_fichero'])

    def lineas(valor) -> list[str]:
        if isinstance(valor, list):
            return [str(x).strip() for x in valor if str(x).strip()]
        return [x.strip() for x in str(valor or '').split('\n\n') if x.strip()]

    fecha = formulario.get('fecha')
    encabezado = Encabezado(fecha=_date.fromisoformat(fecha) if fecha else _date.today(),
                            asunto=str(formulario.get('asunto') or ''),
                            destinatario=str(formulario.get('destinatario') or ''),
                            lugar=str(formulario.get('lugar') or ''))
    imagenes = formulario.get('imagenes') or {}
    # 017:RF-11b: sin imágenes del formulario, las dibuja la web con la geografía y los
    # resultados que guardó el flujo de cada caso (DIgSILENT sin ventana no dibuja).
    from ...adaptadores.mapa_informe import MapaError, imagenes_del_estado

    _paso_informe(ctx, 1, 'imágenes')                                                   # RF-97
    varias = len(etapas) > 1
    estados = [('actual', geo_sin, 'estado actual')] + [
        (e.clave, geo_de.get(e.clave), f'alternativa {i}' if varias else 'estado proyectado')
        for i, e in enumerate(etapas, 1)]
    for clave, geo, estado in estados:
        if clave in imagenes or not geo:
            continue
        try:
            rutas = imagenes_del_estado(
                geo, ws.out_dir / 'imagenes_informe', f'{nombre_seguro(alimentador)}_{clave}',
                estado=estado, alimentador=alimentador,
                bandas_tension=config.bandas_tension_pct, bandas_carga=config.bandas_cargabilidad_pct,
                obras=resaltar.get(clave))
        except MapaError as exc:
            if ctx is not None:
                ctx.log(f'Sin imágenes del {estado}: {exc}')
            continue
        imagenes[clave] = {k: str(v) for k, v in rutas.items()}
    diagnostico = _diagnostico_de_flujos(sin, flujos.get('cargas'), con, alimentador, lim)    # 017:RF-106 ampliada
    datos = DatosEstudio(alimentadores=[alimentador], encabezado=encabezado, actual=actual, etapas=etapas,
                         diagnosticos={alimentador: diagnostico} if diagnostico else {},
                         imagenes={k: {i: Path(r) if r else None for i, r in v.items()}
                                   for k, v in imagenes.items()},
                         numero=formulario.get('numero') or None,
                         antecedentes=lineas(formulario.get('antecedentes')),
                         descripcion=lineas(formulario.get('descripcion')),
                         bancos=tuple({**b, 'utm': _utm(b.get('gps')),                    # RF-135
                                       'sed_cercana': _sed_cercana(b.get('gps'), geo_sin)}
                                      for b in sin['medidas'][alimentador].get('bancos') or ()),
                         fijas=tuple(_fijas_de_la_calibracion(ws, sin, alimentador)),
                         perfil_tension=_calibracion_del_estudio(ws, sin, alimentador).get('perfil_tension'),   # 094:RF-3
                         avisos=tuple(avisos), corrida=(corrida or {}).get('token'),
                         alternativas_escalera=alternativas_de_la_escalera(ws, proyecto, [alimentador]))   # 042:RF-58
    destino = ws.out_dir / f'informe_estudio_{nombre_seguro(alimentador)}_{uuid.uuid4().hex[:8]}.docx'
    _paso_informe(ctx, 2, 'documento')
    try:
        huecos = escribir_informe_estudio(config, destino, datos)
    except InformeError as exc:
        raise UserError(str(exc)) from exc
    if ctx is not None:
        ctx.log(f'Informe de estudio de {alimentador}: {destino.name} ({_cuenta(len(huecos), "hueco", "huecos")}).')
    avisos_perfil = _avisos_de_la_plantilla(ctx, destino)                            # 086:RF-31
    libro = _libro_del_informe(ctx, destino, {'actual': imagenes.get('actual') or {},
                                              'proyectado': imagenes.get(clave) or {}})     # 066:RF-12
    _paso_informe(ctx, 3, 'listo')
    resumen = json.loads(destino.with_suffix('.json').read_text(encoding='utf-8'))
    return {'project': proyecto or (sin or {}).get('project'), 'informe': destino.name, 'json': destino.with_suffix('.json').name,
            'textos_bajo_limite': resumen.get('textos_bajo_limite') or [],                  # 086:RF-49
            'corrida': (corrida or {}).get('token'), 'huecos': huecos, 'avisos_perfil': avisos_perfil, **libro, 'estudios': fuentes, 'etapa': clave, 'imagenes': _imagenes_para_la_web(ws, imagenes),
            'plan': _guardar_plan(destino, 'estudio', plan)}


def _bandas_del_formulario(config, formulario: dict):
    """Las bandas de coloreado con lo escrito en la web; sin ellas, las de los límites (086:RF-35)."""
    bandas = formulario.get('bandas') or {}
    return config.con_bandas(tension=bandas.get('tension'), carga=bandas.get('cargabilidad'))


def _avisos_de_la_plantilla(ctx: JobContext | None, destino: Path) -> list[str]:
    """Lo que el informe tomó sin que lo diera el perfil: al Registro y al resultado (086:RF-31, RF-35)."""
    avisos = json.loads(destino.with_suffix('.json').read_text(encoding='utf-8')).get('avisos_perfil') or []
    if ctx is not None:
        for aviso in avisos:
            ctx.log(aviso)
    return avisos


def _copia_del_plan(formulario: dict) -> dict:
    """El formulario tal como llegó, antes de que el informe le añada sus imágenes."""
    return json.loads(json.dumps(formulario, ensure_ascii=False, default=str))


def _guardar_plan(destino: Path, tipo: str, plan: dict) -> str:
    """017:RF-105: el plan del informe junto a su Word, para repetirlo desde la línea de
    órdenes (``tools/informe_web.py``) sin volver a escribir el formulario."""
    ruta = destino.with_name(f'{destino.stem}.plan.json')
    write_json_atomic(ruta, {'tipo': tipo, 'formulario': plan})
    return ruta.name


def _utm(lat_lon) -> list[float] | None:
    """Coordenadas en el CRS del perfil (UTM en una distribuidora real), para la cuadrilla; sin
    perfil o sin pyproj, nada (P13: no se supone un CRS)."""
    from ...dominio.perfil_empresa import datos_perfil

    from ...adaptadores.geography import make_transformer

    crs = (datos_perfil() or {}).get('crs_origen')
    if not crs or not lat_lon:
        return None
    try:
        este, norte = make_transformer('EPSG:4326', crs).transform(lat_lon[1], lat_lon[0])
    except (ImportError, ValueError):
        return None
    return [round(este, 1), round(norte, 1)]


def _sed_cercana(gps, geo: dict) -> list | None:
    """La SED más cercana a un banco y su distancia en m (017:RF-135).

    En CA191 dos bancos existentes están en el nodo «14717», un número de sección que no
    dice nada al lector: a 18 m está SE20730. Las SED son las barras de baja tensión de la
    geografía, con el nombre que les da el conversor («<SED>_BT»).
    """
    import math

    if not gps:
        return None
    mejor = None
    for nombre, lat, lon, _u, kv in geo.get('barras') or []:
        if lat is None or not kv or kv >= 1.0:
            continue
        dx = math.radians(lon - gps[1]) * math.cos(math.radians(lat))
        d = 6371000.0 * math.hypot(dx, math.radians(lat - gps[0]))
        if mejor is None or d < mejor[1]:
            mejor = [nombre.removesuffix('_BT'), round(d)]
    return mejor


def _obra_con_trechos(obra: dict, geo: dict, geo_sin: dict) -> dict:
    """La obra de conductor con sus trechos desde-hasta (017:RF-132)."""
    from dataclasses import asdict

    from ...adaptadores.informes import trechos_de_conductor

    if obra.get('tipo') != 'conductor' or not obra.get('tramos'):
        return obra
    trechos = (trechos_de_conductor(geo, obra['tramos'], geo_sin)
               or trechos_de_conductor(geo_sin, obra['tramos'], geo_sin))
    if not trechos:
        return obra
    filas = []
    for t in trechos:
        fila = asdict(t)
        fila['desde_utm'], fila['hasta_utm'] = _utm(t.desde_gps), _utm(t.hasta_gps)
        fila['desde_sed'], fila['hasta_sed'] = _sed_cercana(t.desde_gps, geo), _sed_cercana(t.hasta_gps, geo)
        filas.append(fila)
    return {**obra, 'trechos': filas}


def _resaltar(obras: list[dict], geo: dict, geo_sin: dict, existentes=()) -> dict:
    """Lo que el plano de una alternativa resalta: tramos cambiados, bancos nuevos y los
    existentes en su nodo (017:RF-133, RF-135)."""
    from ...adaptadores.informes import trechos_de_conductor

    tramos = [t for o in obras if o.get('clase') == 'seccion' for t in o.get('tramos') or []]
    trechos = trechos_de_conductor(geo, tramos, geo_sin) if tramos else []
    return {'tramos': tramos, 'trechos': [(t.desde, t.hasta) for t in trechos],
            'bancos': [(o.get('barra') or o.get('nodo') or '', float(o.get('q_kvar') or 0))
                       for o in obras if o.get('clase') == 'condensador'],
            'existentes': [(b.get('nodo') or b.get('barra') or '', float(b.get('kvar') or 0))
                           for b in existentes if b.get('en_servicio')]}


def _cargas_nuevas_aplicadas(ws: Workspace, project: str) -> list[dict]:
    """Las cargas nuevas que dejó en DIgSILENT la aplicación del paso 3 (spec 007), la
    última de cada una, con su kW y kvar del plan y si se ingresó sola o en bloque.

    El informe de factibilidad (017:RF-47, RF-53) sale de lo ya aplicado desde la web,
    no de otra ejecución: la barra donde se conectó es su punto de diseño.
    """
    from ...aplicacion.demanda_medida import clave_codigo

    vistas: dict[tuple[str, str], dict] = {}
    # 042:RF-1 (con 040:RF-6, RF-11): los informes de todas las ejecuciones del espacio, por fecha.
    # Con solo la activa, NA293 + NA295 (2026-10-31) daba 4 cargas en vez de 36: las otras 31 se
    # crearon el 29-10 en otra ejecución y hoy solo se reutilizaron, con su variación renombrada.
    carpetas = [ws.root / 'salida', *sorted((ws.root / 'runs').glob('*/salida')), ws.out_dir]
    informes = sorted({p.resolve(): p for c in carpetas if c.is_dir()
                       for p in c.glob('cargas_pf_aplicacion_*.json')}.values(), key=lambda p: p.stat().st_mtime)
    for fichero in informes:
        try:
            datos = json.loads(fichero.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if str(datos.get('project') or '').strip() != project.strip():
            continue
        quitadas = {x['variacion'] for x in datos.get('eliminadas') or [] if x.get('eliminada')}
        duplicadas = {clave_codigo(x.get('sed')) for x in datos.get('duplicadas') or []}
        for k in [k for k, v in vistas.items() if v['variacion'] in quitadas or k[1] in duplicadas]:
            del vistas[k]
        for x in datos.get('reutilizadas') or []:
            for k, v in vistas.items():
                if k[1] == clave_codigo(x.get('sed')) and (
                        not x.get('alimentador') or k[0] == clave_codigo(x['alimentador'])):
                    v['variacion'] = x['variacion']
        if not datos.get('cargas'):
            continue
        token = fichero.stem.rsplit('_', 1)[-1]
        plan_path = ws.plans_dir / f'cargas_pf_{token}.json'
        try:
            plan = json.loads(plan_path.read_text(encoding='utf-8')) if plan_path.is_file() else {}
        except (OSError, ValueError):
            plan = {}
        filas = {clave_codigo(n.get('sed')): n for n in plan.get('nuevas') or []}
        creadas = {clave_codigo(x.get('sed')): x for f in datos.get('feeders') or [] for x in f.get('creadas') or []}
        for c in datos['cargas']:
            fila = filas.get(clave_codigo(c.get('sed')), {})
            vistas[(clave_codigo(c.get('alimentador')), clave_codigo(c.get('sed')))] = {
                'sed': c.get('sed'), 'alimentador': c.get('alimentador'), 'barra': c.get('barra'),
                # 025:RF-44: si la barra ya existía o la crea la variación de la carga.
                'criterio': c.get('criterio'), # 042:RF-18: el tramo que parte, de lo que creó la variación.
                'tramo_partido': (creadas.get(clave_codigo(c.get('sed'))) or {}).get('tramo_partido'),
                'lat': fila.get('lat'), 'lon': fila.get('lon'),                        # 042:RF-21
                'variacion': c.get('variacion'), 'distancia_m': c.get('distancia_m'),
                'kw': fila.get('kw'), 'kvar': fila.get('kvar'), 'kva_instalado': fila.get('kva_instalado'),
                # 008:RF-24: la del formulario lleva la hoja «formulario»; las del libro, la suya.
                'sola': fila.get('hoja') == 'formulario', 'informe': fichero.name,
                'anio_ingreso': fila.get('anio_ingreso'),                     # 030:RF-10
                'etapas': fila.get('etapas') or [],                            # 030:RF-13
                # 017:RF-91: el nombre y las UTM que el operador ya escribió en «Una carga nueva».
                'cliente': fila.get('descripcion') or None,
                'utm_x': fila.get('coord_x'), 'utm_y': fila.get('coord_y'),
            }
    # 017:RF-124: el punto de diseño confirmado en DIgSILENT manda sobre la barra de la aplicación.
    from ...adaptadores.mapa_cargas import aplicar_puntos

    return aplicar_puntos(ws.root, project, list(vistas.values()))


def _factor_de_carga_cabecera(ws: Workspace, job_id: str | None) -> dict[str, dict]:
    """Factor de carga de cada medidor de la última máxima buscada, en el mes de su máxima
    (017:RF-60). La curva solo vive en memoria: tras reiniciar la web hay que volver a
    buscar la máxima o escribir el factor a mano (RF-61)."""
    from ...adaptadores.informes import factor_de_carga

    with ws.lock:
        curvas = dict(ws.curvas_cabecera.get(job_id or '') or {})
    out = {}
    for medidor, entrada in curvas.items():
        curva = entrada.get('curva') or []
        if not curva:
            continue
        pico = max(curva, key=lambda p: p[1])[0]
        del_mes = [p for p in curva if (p[0].year, p[0].month) == (pico.year, pico.month)]
        fc = factor_de_carga(del_mes)
        if fc is not None:
            out[medidor] = {'fc': round(fc, 4), 'mes': f'{pico.year:04d}-{pico.month:02d}'}
    return out


def avance_en_disco(ws: Workspace, project: str) -> dict:
    """Lo ya hecho en el proyecto según lo guardado en disco, no según los trabajos de la sesión (072:RF-33).

    Los trabajos viven en memoria: tras reiniciar la web, CA191_CHN192 (2026-11-13), calibrado, recalibrado y con
    su carga nueva aplicada, salía con todos los pasos «pendiente» y sin camino directo al estudio y al informe.
    """
    from ...aplicacion.demanda_medida import clave_codigo

    project = str(project or '').strip()
    if not project:
        return {'cargas': [], 'estudiados': [], 'obras': False, 'informes': []}
    cargas = [{'sed': c['sed'], 'alimentador': c['alimentador'], 'sola': bool(c.get('sola'))}
              for c in _cargas_nuevas_aplicadas(ws, project)]
    estudiados: list[str] = []
    for corrida in _corridas_de_estudios(ws, project):
        if any(e.get('rol') == 'con' and not e.get('no_terminado') and not e.get('error')
               for e in corrida.get('estudios') or []):
            estudiados += [f for f in corrida.get('feeders') or [] if f not in estudiados]
    obras = any(a.get('project') == project for a in ws.obras_aplicadas or [])
    deEllos = {clave_codigo(c['alimentador']) for c in cargas} | {clave_codigo(f) for f in estudiados}
    informes = [{'tipo': i['tipo'], 'docx': i['docx'], 'alimentadores': i['alimentadores']}
                for i in _informes_generados(ws)
                if any(clave_codigo(a) in deEllos for a in i['alimentadores'] or [])]
    return {'cargas': cargas, 'estudiados': estudiados, 'obras': obras, 'informes': informes}


def _informes_generados(ws: Workspace) -> list[dict]:
    """Los informes ya escritos en el espacio, el más reciente primero (017:RF-104)."""
    out = []
    for fichero in ws.out_dir.glob('informe_*.json'):
        docx_path = fichero.with_suffix('.docx')
        if not docx_path.is_file():
            continue
        try:
            datos = json.loads(fichero.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        alimentadores = datos.get('alimentadores') or (
            [datos['solicitud']['alimentador']] if datos.get('solicitud') else [])
        out.append({'tipo': datos.get('tipo'), 'docx': docx_path.name, 'json': fichero.name,
                    'alimentadores': alimentadores, 'numero': datos.get('numero'),
                    'fecha': (datos.get('encabezado') or {}).get('fecha'),
                    'huecos': datos.get('huecos') or [], 'factible': datos.get('factible'),
                    'queda_deficit': bool(datos.get('queda_deficit')),                 # 086:RF-50
                    'creado': docx_path.stat().st_mtime})
    return sorted(out, key=lambda x: x['creado'], reverse=True)


def informes_contexto(ws: Workspace, project: str, feeders: list[str], job_id: str | None = None) -> dict:
    """Lo que la web ya tiene para los dos informes (spec 017, paso 4.4): qué falta en el
    perfil, los flujos guardados de 4.2, las obras de «Con proyecto», las cargas nuevas del
    paso 3, el factor de carga de la máxima de 2.2 y los informes ya escritos.

    Solo lee lo guardado, nada de DIgSILENT, para que el operador vea antes de generar de
    dónde sale cada dato (RF-75 a RF-78, RF-89 a RF-92, RF-104).
    """
    from ...aplicacion.demanda_medida import clave_codigo
    from ...aplicacion.estudios_pf import CON_PROYECTO
    from ...adaptadores.informes import TIPOS, ConfigInforme, InformeError
    from ...dominio.perfil_empresa import datos_perfil

    faltan: dict[str, list[str]] = {}
    limites: dict = {}
    # 086:RF-28, RF-31, RF-35: lo que la pantalla dice o pide antes de generar.
    moneda, bandas, neutra = None, {'tension': None, 'cargabilidad': None}, {t: False for t in TIPOS}
    try:
        config = ConfigInforme.de_perfil(datos_perfil(), raiz_local(project_root()))
        moneda = config.moneda
        bandas = {'tension': config.bandas_tension_pct, 'cargabilidad': config.bandas_cargabilidad_pct}
        neutra = {t: config.modelos.get(t) is None for t in TIPOS}
        for tipo in TIPOS:
            # La banda y el umbral que falten se piden en el formulario (RF-81).
            faltan[tipo] = [x for x in config.faltan(tipo) if x.startswith('informes.')]
            modelo = config.modelos.get(tipo)
            if modelo is not None and not modelo.is_file():
                faltan[tipo].append(f'el modelo {modelo.name} no existe')
        limites = dict(config.limites_parciales)
    except InformeError as exc:
        faltan = {tipo: [str(exc)] for tipo in TIPOS}
    claves = {clave_codigo(f) for f in feeders}
    estudios: dict[str, dict | None] = {'sin': None, 'con': None}
    # 086:RF-11: lo que se ve aquí es lo que usará el informe: de cada alimentador, su última corrida.
    # Se lee una vez por corrida; los flujos sin registro, uno por alimentador, como los busca el informe.
    corridas = _corridas_de_estudios(ws, project)
    por_corrida: dict[str, tuple[dict | None, list[str]]] = {}
    for f in feeders:
        c = _corrida_del_alimentador(corridas, f)
        por_corrida.setdefault(c['token'] if c else f'sin registro {f}', (c, []))[1].append(f)
    avisos_corrida: list[dict] = []
    activas: set[str] = set()
    kv_de_barras: dict[str, dict[str, float]] = {}
    for c, suyos in por_corrida.values():
        flujos = {rol: _ultimo_estudio(ws, rol, project, None if c else suyos[0], c) for rol in estudios}
        for f in suyos:
            kv_de_barras[f] = _kv_de_barras(flujos, f)
        activas |= set((flujos['con'] or {}).get('obras_activas') or [])
        de_ellos = {clave_codigo(f) for f in suyos}
        for rol, datos in flujos.items():
            medidas = {f: bool(m.get('converge')) for f, m in ((datos or {}).get('medidas') or {}).items()
                       if clave_codigo(f) in de_ellos}
            if medidas:
                fila = estudios[rol] or {'fichero': datos['_fichero'], 'alimentadores': {}}
                fila['alimentadores'].update(medidas)
                estudios[rol] = fila
        for f in suyos:
            propios = {rol: d if d and f in (d.get('medidas') or {}) else None for rol, d in flujos.items()}
            avisos_corrida += [{'alimentador': f, 'corrida': (c or {}).get('token'), 'texto': texto}
                               for texto in _avisos_de_la_corrida(c, propios, f, opcionales=('con',))]
    obras: dict[str, int] = {}
    for o in ws.obras or []:
        if clave_codigo(o.get('alimentador')) in claves and CON_PROYECTO in (o.get('casos') or []):
            obras[o['alimentador']] = obras.get(o['alimentador'], 0) + 1
    # 017:RF-35: y las ya aplicadas activas en el último flujo de «Con proyecto», como las
    # cuenta el informe: el formulario decía «0 obras» con cuatro aplicadas en TA295 e
    # IN191 (2026-10-15).
    for a in ws.obras_aplicadas or []:
        f = a['obra'].get('alimentador')
        if a.get('variacion') in activas and a.get('project') == project.strip()                 and clave_codigo(f) in claves:
            obras[f] = obras.get(f, 0) + 1
    cargas = [c for c in _cargas_nuevas_aplicadas(ws, project) if clave_codigo(c['alimentador']) in claves]
    _set_y_tension_de_cargas(ws, cargas, kv_de_barras)
    return {'faltan': faltan, 'limites': limites, 'moneda': moneda, 'bandas': bandas, 'plantilla_neutra': neutra,
            'estudios': estudios, 'avisos_corrida': avisos_corrida, 'obras': obras,
            'cargas': cargas, 'factor_carga': _factor_de_carga_cabecera(ws, job_id),
            'generados': _informes_generados(ws),
            'formularios': dict((ws.informes.get('formularios') or {}).get(project.strip()) or {}),
            'libro_perdidas': _perdidas_del_libro(ws, list(feeders))}


def _kv_de_barras(flujos: dict, alimentador: str) -> dict[str, float]:
    """Tensión nominal de cada barra del alimentador en los flujos guardados de 4.2 (017:RF-91).

    «Con proyecto» primero: la barra de una carga nueva solo existe con su variación. La cabecera
    va con la clave ``''`` para la carga cuya barra no se encuentre.
    """
    out: dict[str, float] = {}
    for rol in ('sin', 'con'):
        geo = ((flujos.get(rol) or {}).get('geo') or {}).get(alimentador) or {}
        for fila in geo.get('barras') or []:
            if len(fila) >= 5 and fila[4]:
                out[str(fila[0])] = float(fila[4])
        if geo.get('cabecera') in out:
            out[''] = out[str(geo['cabecera'])]
    return out


def _set_y_tension_de_cargas(ws: Workspace, cargas: list[dict], kv_de_barras: dict[str, dict[str, float]]) -> None:
    """La SET del alimentador y la tensión de la barra de cada carga, para proponerlas en la solicitud
    (017:RF-91). Con CA191 (2026-11-13) el operador había escrito la carga en 3.2 y el informe le volvía a
    pedir cliente, ubicación, SET y tensión. Lo que no se sabe queda en ``None`` y se pide.
    """
    try:
        estructura = estructura_del_espacio(ws)
    except UserError:
        estructura = None
    for c in cargas:
        st = estructura.set_de(c['alimentador']) if estructura is not None else None
        c['set_nombre'] = st.rotulo if st is not None else None
        kv = kv_de_barras.get(c['alimentador']) or {}
        c['tension_kv'] = kv.get(str(c.get('barra') or '')) or kv.get('') or None


#: Tope de lo que se guarda de un formulario de 4.4: textos de antecedentes, no ficheros.
MAX_FORMULARIO_BYTES = 200_000


def informes_formulario_guardar(ws: Workspace, project: str, tipo: str, datos: dict) -> dict:
    """Lo escrito en un formulario de 4.4, con el espacio y en el servidor (017:RF-82)."""
    from ...adaptadores.informes import TIPOS

    if tipo not in TIPOS:
        raise UserError(f'Tipo de informe desconocido: {tipo}.')
    if len(json.dumps(datos, ensure_ascii=False)) > MAX_FORMULARIO_BYTES:
        raise UserError('El formulario es demasiado grande para guardarlo.')
    with ws.lock:
        ws.informes.setdefault('formularios', {}).setdefault(project.strip(), {})[tipo] = datos
        ws.save()
    return {'guardado': True}


def informes_carpeta_perdidas(ws: Workspace) -> Path:
    return ws.root / 'informes' / 'perdidas'


def informes_perdidas_asignar(ws: Workspace, path: Path, origin: str) -> dict:
    """El libro de pérdidas de la empresa del informe de factibilidad (017:RF-93)."""
    if not path.is_file() or path.suffix.lower() not in ('.xlsx', '.xlsm'):
        raise UserError(f'{path.name}: el libro de pérdidas tiene que ser .xlsx o .xlsm.')
    with ws.lock:
        ws.informes['libro_perdidas'] = {'path': str(path), 'name': path.name, 'origin': origin}
        ws.save()
    return {'name': path.name, 'origin': origin}


def informes_perdidas_quitar(ws: Workspace) -> dict:
    import shutil

    with ws.lock:
        ws.informes.pop('libro_perdidas', None)
        ws.save()
    shutil.rmtree(informes_carpeta_perdidas(ws), ignore_errors=True)
    return {'quitado': True}


def informes_carpeta_documentos(ws: Workspace, tipo: str) -> Path:
    """Los PDF del solicitante, solo en el espacio de trabajo (017:RF-141)."""
    return ws.root / 'informes' / 'documentos' / tipo


def informe_documentos(ws: Workspace, ctx: JobContext | None, tipo: str, rutas: list[Path]) -> dict:
    """Lee los PDF del solicitante y propone los datos del informe (017:RF-137 a RF-140).

    Es un trabajo: una página escaneada pasa por OCR y tarda segundos. El resultado no se
    escribe en el formulario: lo rellena la web, sin pisar lo que escribió el operador.
    """
    from ...adaptadores.documentos_solicitud import (antecedentes_de, de_cada_documento, leer_documento,
                                        propuesta_factibilidad)

    documentos = []
    for i, ruta in enumerate(rutas):
        if ctx:
            ctx.check_cancel()
            ctx.progress(i, len(rutas), ruta.name)
        doc = leer_documento(ruta, cancelado=ctx.check_cancel if ctx else None)
        if ctx:
            ctx.log(f'{ruta.name}: {_cuenta(doc.paginas, "página", "páginas")} por {doc.metodo}, {_cuenta(len(doc.datos), "dato", "datos")}.')
            for aviso in doc.avisos:
                ctx.log(f'  {ruta.name}: {aviso}')
        documentos.append(doc)
    if ctx:
        ctx.progress(len(rutas), len(rutas), 'listo')
    return {'tipo': tipo, 'documentos': [d.a_dict() for d in documentos],
            'propuesta': propuesta_factibilidad(documentos),
            # 063:RF-19, RF-20: cada fecha y cada alimentador con el documento del que sale.
            'fechas': de_cada_documento(documentos, 'fecha'),
            'alimentadores_leidos': de_cada_documento(documentos, 'alimentador'),
            'antecedentes': antecedentes_de(documentos)}


def _perdidas_del_libro(ws: Workspace, alimentadores: list[str]) -> dict | None:
    """Lo que el libro de pérdidas dice de cada alimentador, o por qué no se lee (RF-94).

    Las hojas y columnas las da el perfil de empresa (RF-63): sin ellas, el error nombra
    las claves que faltan.
    """
    from dataclasses import asdict

    from ...adaptadores.libros_informe import ColumnasPerdidas, LibroError, leer_libro_perdidas
    from ...dominio.perfil_empresa import datos_perfil

    meta = ws.informes.get('libro_perdidas')
    if not meta:
        return None
    out = {'name': meta['name'], 'origin': meta.get('origin'), 'lecturas': {}, 'error': None}
    try:
        columnas = ColumnasPerdidas.de_perfil(datos_perfil())
        for alimentador in alimentadores:
            out['lecturas'][alimentador] = asdict(leer_libro_perdidas(Path(meta['path']), alimentador, columnas))
    except LibroError as exc:
        out['error'] = str(exc)
    return out


def _proyecto_transmision(transmision: str | None) -> str:
    """El proyecto de transmisión pedido, o el del perfil de empresa (RF-65, RF-95)."""
    from ...adaptadores.informes import ConfigInforme, InformeError
    from ...dominio.perfil_empresa import datos_perfil

    if transmision and transmision.strip():
        return transmision.strip()
    try:
        proyecto = ConfigInforme.de_perfil(datos_perfil(), raiz_local(project_root())).proyecto_transmision
    except InformeError as exc:
        raise UserError(str(exc)) from exc
    if not proyecto:
        raise UserError('El perfil de empresa no indica el proyecto de transmisión '
                        '(informes.proyecto_transmision): escríbalo en 4.4.2.')
    return proyecto


def transformador_set_listar(ws: Workspace, ctx: JobContext, transmision: str | None = None) -> dict:
    """Cargas de barra del proyecto de transmisión con su transformador, y sus casos (T10).

    En AD08 no hay una carga por alimentador (sonda del 2026-10-15): el operador elige la
    de la barra de la SET de la que cuelga el alimentador.
    """
    proyecto = _proyecto_transmision(transmision)
    ctx.log(f'Proyecto de transmisión: {proyecto}  ·  cargas de barra y casos de estudio')
    _rc, informe, _report = _guion_pf(ws, ctx, 'transformador_set_pf.py',
                                      {'project': proyecto, 'folder': carpeta_de(ws, proyecto)},
                                      nombre='trafo_set_listar', args=('--listar',), cancelable=False)
    if informe.get('error'):
        raise UserError(informe['error'])
    return {**informe, 'project': proyecto}


def transformador_set_calcular(ws: Workspace, ctx: JobContext, project: str, alimentador: str,
                               carga: str, caso: str, transmision: str | None = None) -> dict:
    """Cargabilidad del devanado de la SET sin y con proyecto (spec 017, RF-65 a RF-68).

    Decidido por el usuario el 2026-10-15: sin proyecto, el caso de transmisión tal cual;
    con proyecto, a la carga de la barra se le suma el Δ P/Q de cabecera «Con − Sin
    proyecto» del alimentador, de los flujos que ya guardó 4.2: nada se vuelve a simular
    en el proyecto del alimentador. Nada se guarda en el de transmisión (RF-68).
    """
    from ...aplicacion.estudios_pf import CON_PROYECTO, SIN_PROYECTO

    proyecto = _proyecto_transmision(transmision)
    sin, con = _ultimo_estudio(ws, 'sin', project, alimentador), _ultimo_estudio(ws, 'con', project, alimentador)
    medidas = []
    for rol, datos in ((SIN_PROYECTO, sin), (CON_PROYECTO, con)):
        medida = ((datos or {}).get('medidas') or {}).get(alimentador)
        if not medida or medida.get('cabecera_kw') is None or medida.get('cabecera_kvar') is None:
            raise UserError(f'No hay un flujo convergido de «{rol}» de {alimentador} en 4.2: sin él no '
                            'se sabe cuánto sube la cabecera.')
        medidas.append(medida)
    delta_kw = float(medidas[1]['cabecera_kw']) - float(medidas[0]['cabecera_kw'])
    delta_kvar = float(medidas[1]['cabecera_kvar']) - float(medidas[0]['cabecera_kvar'])
    ctx.log(f'{proyecto} · {caso or "caso activo"} · {carga}: Δ de {alimentador} '
            f'{delta_kw:+.1f} kW, {delta_kvar:+.1f} kvar (de {sin["_fichero"]} y {con["_fichero"]})')
    rc, informe, report = _guion_pf(
        ws, ctx, 'transformador_set_pf.py',
        {'project': proyecto, 'folder': carpeta_de(ws, proyecto), 'caso': caso, 'carga': carga,
         'delta_kw': delta_kw, 'delta_kvar': delta_kvar},
        nombre='trafo_set', cancelable=False)
    if informe.get('error'):
        raise UserError(informe['error'])
    t_sin = ((informe.get('sin') or {}).get('trafos') or [None])[0]
    t_con = ((informe.get('con') or {}).get('trafos') or [None])[0]
    if t_sin is None or t_con is None:
        raise UserError(f'La barra de {carga} no tiene transformador con resultados en {informe.get("caso")}.')
    return {'project': proyecto, 'caso': informe.get('caso'), 'carga': carga, 'report': report.name,
            'delta_kw': delta_kw, 'delta_kvar': delta_kvar, 'avisos': informe.get('avisos') or [],
            'transformador': t_sin['nombre'],
            'devanado': {'kv': t_sin['kv'], 'sin_pct': t_sin['devanado_pct'], 'con_pct': t_con['devanado_pct']}}


#: Diferencia de potencia a partir de la cual manda la de DIgSILENT (kW): la escrita y la leída redondean distinto.
TOLERANCIA_KW_DIGSILENT = 1.0


def comprobar_carga_en_digsilent(ws: Workspace, ctx: JobContext, project: str, alimentador: str,
                                 sed: str) -> tuple[list[str], float | None]:
    """La carga del informe, comprobada en DIgSILENT antes de escribirlo: (avisos, kW de DIgSILENT si difiere).

    Usuario (2026-11-13): «el informe debe ser comprobado en DIgSILENT y modificarse según lo que hay en físico; su
    flujo es la guía». SECA001 seguía en la web con su variación ya inactiva en DIgSILENT, sustituida por SECA0001:
    el informe habría descrito una carga que no existe. Se lee, sin escribir, dónde está conectada hoy y con qué
    potencia; si no está, no hay informe; si cambió, se adopta lo de DIgSILENT (los cambios del operador allí son
    intencionales) y se dice. Después se corren los flujos sobre ese estado (063:RF-1).
    """
    from ...adaptadores.mapa_cargas import clave, guardar_puntos

    ctx.log(f'Comprobando en DIgSILENT, sin escribir, la carga {sed} de {alimentador}.')
    leido = mapa_leer_en_digsilent(ws, ctx, project, [alimentador], None)
    k = clave(alimentador, sed)
    fila = next((d for d in leido['diferencias'] if clave(d.get('alimentador'), d.get('sed')) == k), None)
    if fila is None or fila['estado'] == 'no_leida':
        vigentes = [d['sed'] for d in leido['diferencias'] if d.get('alimentador') == alimentador
                    and d['estado'] in ('igual', 'cambiada', 'solo_en_digsilent') and d.get('leido')]
        motivo = (fila or {}).get('error') or 'no se encontró en el proyecto'
        raise UserError(f'{sed} no está en DIgSILENT ({motivo}): el informe se hace sobre lo que hay en el proyecto. '
                        + (f'Cargas nuevas vigentes en {alimentador}: {", ".join(vigentes)}.' if vigentes
                           else 'Vuelva a aplicarla en el paso 3.'))
    avisos: list[str] = []
    if fila['estado'] == 'cambiada':
        crudas = json.loads((ws.out_dir / leido['lectura']).read_text(encoding='utf-8')).get('cargas') or []
        cruda = next(c for c in crudas if clave(c.get('alimentador'), c.get('sed')) == k)
        guardar_puntos(ws.root, project, [cruda], lectura=leido['lectura'])
        avisos.append(f"La conexión de {sed} se tomó de DIgSILENT: {'; '.join(fila['cambios'])}.")
    kw_pf = (fila.get('leido') or {}).get('kw')
    kw_web = (fila.get('guardado') or {}).get('kw')
    kw = None
    if kw_pf is not None and (kw_web is None or abs(float(kw_pf) - float(kw_web)) > TOLERANCIA_KW_DIGSILENT):
        kw = float(kw_pf)
        if kw_web is not None:
            avisos.append(f'La potencia de {sed} en DIgSILENT es {kw:.0f} kW, no {float(kw_web):.0f} kW: se usa la de '
                          'DIgSILENT.')
    for aviso in avisos:
        ctx.log(aviso)
    if not avisos:
        ctx.log(f'{sed}: conexión y potencia iguales en DIgSILENT.')
    return avisos, kw


def carga_del_informe(ws: Workspace, project: str, alimentador: str, sed: str) -> dict:
    """La carga nueva del informe de factibilidad, que tiene que estar aplicada y sola (RF-47)."""
    from ...aplicacion.demanda_medida import clave_codigo

    carga = next((c for c in _cargas_nuevas_aplicadas(ws, project)
                  if clave_codigo(c['sed']) == clave_codigo(sed)
                  and clave_codigo(c['alimentador']) == clave_codigo(alimentador)), None)
    if carga is None:
        raise UserError(f'{sed} no es una carga nueva aplicada en {alimentador} de {project}: '
                        'intégrela antes en el paso 3.')
    if not carga['sola']:
        raise UserError(f'{sed} se ingresó en bloque con el libro de cargas nuevas: el informe de '
                        'factibilidad es de una carga ingresada sola (formulario «Una carga nueva»).')
    return carga


def informe_vista_ubicacion(ws: Workspace, project: str, alimentador: str, sed: str, cliente: str = '',
                            potencia_kw: float | None = None, codigo: str = '') -> dict:
    """Vista previa de la imagen de ubicación del cliente antes de generar el informe (017:RF-124).

    Se dibuja con la geografía que guardó el último flujo de «Con proyecto», como la del
    informe (RF-11b): no hace falta DIgSILENT, así que no ocupa su carril.
    """
    from ...adaptadores.mapa_informe import MapaError, rotulo_de_carga, ubicacion_del_cliente

    carga = carga_del_informe(ws, project, alimentador, sed)
    con = _ultimo_estudio(ws, 'con', project, carga['alimentador'])
    geos = (con or {}).get('geo') or {}
    if not geos.get(carga['alimentador']):
        raise UserError(f'No hay un flujo de «Con proyecto» de {alimentador} con su geografía: ejecute '
                        'antes el estudio de flujo en 4.2.')
    kw = float(potencia_kw if potencia_kw is not None else carga.get('kw') or 0.0)
    texto = rotulo_de_carga(cliente.strip() or str(carga['sed']), kw, codigo.strip() or carga['barra'])
    destino = (ws.out_dir / 'imagenes_informe' /
               f'vista_ubicacion_{nombre_seguro(alimentador)}_{nombre_seguro(str(carga["sed"]))}.png')
    from ...adaptadores.mapa_cargas import fondo_del_informe

    fondo, sin_fondo = fondo_del_informe(getattr(ws, 'root', None))              # 017:RF-111: calles si el fondo está encendido
    try:
        ubicacion_del_cliente(geos, carga['alimentador'], carga['barra'], texto, destino,
                              titulo=f'Ubicación del cliente nuevo · {alimentador}',
                              punto=carga.get('nodo_gps'), fondo=fondo, sin_fondo=sin_fondo)
    except MapaError as exc:
        raise UserError(str(exc)) from exc
    return {'fichero': destino.relative_to(ws.out_dir).as_posix(), 'rotulo': texto}


def _barras_de_cargas_nuevas(ws: Workspace, project: str | None, alimentador: str) -> list[str]:
    """Las barras de las cargas nuevas del alimentador: una barra de carga baja nunca es un déficit previo (086:RF-49)."""
    if not project:
        return []
    return [str(c['barra']) for c in _cargas_nuevas_aplicadas(ws, project)
            if c.get('alimentador') == alimentador and c.get('barra')]


def _tolerancia_pu_del_perfil() -> float:
    """La de la escalera (025:RF-50), para juzgar igual. Sin ella, 0: cualquier bajada cuenta como causada."""
    from ...dominio.perfil_empresa import datos_perfil

    return float((datos_perfil().get('escalera') or {}).get('tolerancia_pu') or 0.0)


def _conclusion_conexion(ws: Workspace, project: str, alimentador: str, actual, con_estudio: dict | None,
                         lim, cargas: dict | None, con_obras: bool = False, fuera: dict | None = None) -> dict | None:
    """Si la carga se conecta ya, con obras o necesita refuerzo (063:RF-7 a RF-11).

    Con el estado actual, el de «Cargas nuevas» (la carga sin obras) y «Con proyecto» solo si
    tiene obras: sin ellas es la misma red que «Cargas nuevas». Sin el flujo de «Cargas
    nuevas» guardado no se concluye nada aquí. Con obras y sin el flujo de su corrida, no converge: la
    conclusión no puede salir de «Cargas nuevas» como si no las hubiera (086:RF-12).
    """
    from dataclasses import asdict

    from ...aplicacion.estudios_pf import CON_PROYECTO
    from ...adaptadores.informes import Caso, conclusion_factibilidad

    medida = ((cargas or {}).get('medidas') or {}).get(alimentador)
    if medida is None:
        return None
    con = None
    if con_estudio and (con_estudio.get('obras_activas') or (con_obras and not con_estudio.get('_fichero'))):
        con = Caso.desde_medida(CON_PROYECTO, con_estudio['medidas'][alimentador], lim)
    c = conclusion_factibilidad(actual, Caso.desde_medida('Cargas nuevas', medida, lim), con, lim, bajo_limite=fuera)
    return {**asdict(c), 'estudio_cargas': cargas['_fichero']}


def informe_factibilidad(ws: Workspace, ctx: JobContext | None, formulario: dict) -> dict:
    """Escribe el informe de factibilidad y punto de diseño de una carga nueva (spec 017,
    RF-47 a RF-72) con lo que ya guardó la web.

    Estado actual: el último flujo de «Sin proyecto» del paso 4.2; proyectado: el de «Con
    proyecto». Punto de diseño: la barra donde el paso 3 conectó la carga, con su tensión
    en el flujo de «Con proyecto» (RF-52, RF-53). Factor de carga de la máxima de cabecera
    del paso 2.2 o del formulario (RF-60, RF-61). Las pérdidas reconocidas y el
    transformador de la SET, del formulario mientras no se lean del libro de la empresa
    y del proyecto de transmisión (T5 y T10 de la spec): lo que falte queda señalado.
    """
    import math
    from datetime import date as _date

    plan = _copia_del_plan(formulario)                                                # RF-105
    from ...aplicacion.estudios_pf import CON_PROYECTO, SIN_PROYECTO
    from ...adaptadores.informe_docx import DatosFactibilidad, escribir_informe_factibilidad
    from ...adaptadores.informes import (Caso, ConfigInforme, Devanado, Encabezado, InformeError, Solicitud, bajo_limite,
                            cliente_ajeno, perdidas_anuales)
    from ...adaptadores.libros_informe import DatosPerdidas
    from ...dominio.perfil_empresa import datos_perfil

    project = str(formulario.get('project') or '').strip()
    alimentador = str(formulario.get('alimentador') or '').strip()
    carga = carga_del_informe(ws, project, alimentador, str(formulario.get('sed') or ''))
    try:
        config = ConfigInforme.de_perfil(datos_perfil(), raiz_local(project_root()))
        limites = formulario.get('limites') or {}
        if limites:
            config = config.con_limites(**{k: limites.get(k) for k in
                                           ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct')})
        config = _bandas_del_formulario(config, formulario)                           # 086:RF-35
        config.modelo('factibilidad')
    except InformeError as exc:
        raise UserError(str(exc)) from exc
    lim = config.limites

    if formulario.get('preparar_casos') and ctx is not None:
        # Antes de ocupar DIgSILENT: un libro de pérdidas que no se puede leer no depende de los flujos.
        previo = None if any(v not in (None, '') for v in (formulario.get('perdidas_reconocidas') or {}).values()) \
            else _perdidas_del_libro(ws, [alimentador])
        if previo and previo['error']:
            raise UserError(f'Libro de pérdidas: {previo["error"]}')
        # 017:RF-124 ampliada: lo que hay en DIgSILENT manda; después, sus flujos sobre ese estado.
        fisicos, kw_pf = comprobar_carga_en_digsilent(ws, ctx, project, alimentador, str(carga['sed']))
        carga = carga_del_informe(ws, project, alimentador, str(carga['sed']))
        if kw_pf is not None:
            carga = {**carga, 'kw': kw_pf}
        lanzada = preparar_flujos_del_informe(ws, ctx, project, alimentador)       # 063:RF-1
    else:
        fisicos, lanzada = [], None
    flujos, corrida, avisos = _flujos_del_informe(ws, project, alimentador, ('sin', 'con', 'cargas'),
                                                  opcionales=('cargas',), token=(lanzada or {}).get('token'))
    sin, con, cargas_est = flujos['sin'], flujos['con'], flujos['cargas']
    if ctx is not None:
        for aviso in avisos:
            ctx.log(aviso)
    avisos = [*fisicos, *avisos]                     # 017:RF-124 ampliada: lo tomado de DIgSILENT va al informe
    # 086:RF-12: lo que su corrida no tiene se entrega sin convergencia y dicho: nunca el anterior ni un
    # «factible». Sin ninguna corrida ni flujo guardado no hay nada que entregar.
    if corrida is None:
        for rol, datos in ((SIN_PROYECTO, sin), (CON_PROYECTO, con)):
            if datos is None:
                raise UserError(f'No hay un flujo de «{rol}» de {alimentador}: el proyecto no tiene ese '
                                'caso o su flujo no terminó; vea el Registro.')
    sin, con = sin or _flujo_que_falta(project, alimentador), con or _flujo_que_falta(project, alimentador)
    medida_sin, medida_con = sin['medidas'][alimentador], con['medidas'][alimentador]
    actual = Caso.desde_medida(SIN_PROYECTO, medida_sin, lim)
    proyectado = Caso.desde_medida(CON_PROYECTO, medida_con, lim)
    # 063:RF-7: «Cargas nuevas» es el estado proyectado sin obras.
    sin_obras = (Caso.desde_medida('Cargas nuevas', cargas_est['medidas'][alimentador], lim)
                 if cargas_est and alimentador in (cargas_est.get('medidas') or {}) else None)

    s = formulario.get('solicitud') or {}
    solicitud = Solicitud(
        cliente=str(s.get('cliente') or '').strip(), ubicacion=str(s.get('ubicacion') or '').strip(),
        tipo_solicitud=str(s.get('tipo_solicitud') or '').strip(), potencia_kw=float(s['potencia_kw']),
        fecha_solicitud=_date.fromisoformat(s['fecha_solicitud']), alimentador=alimentador,
        set_nombre=str(s.get('set_nombre') or '').strip(), tension_kv=float(s['tension_kv']),
        transformador=str(s.get('transformador') or '').strip(),
        expediente=str(s.get('expediente') or '').strip(), en_concesion=s.get('en_concesion'),
        potencia_actual_kw=(float(s['potencia_actual_kw'])
                            if s.get('potencia_actual_kw') not in (None, '') else None),
        nis=str(s.get('nis') or '').strip())                                         # 063:RF-14, RF-18
    # 063:RF-17: Pcc y UTM de la ficha, solo los que vinieron.
    ficha_punto = {k: float(v) for k, v in (formulario.get('punto_ficha') or {}).items()
                   if k in ('pcc_mva', 'utm_x', 'utm_y') and v not in (None, '')}
    # 063:RF-7: «Con proyecto» es el estado con obras solo si el alimentador las tiene.
    con_obras = any(a.get('project') == project and (a.get('obra') or {}).get('alimentador') == alimentador
                    for a in ws.obras_aplicadas)
    # 086:RF-48: las dos medidas ya guardan la tensión de cada barra: aquí no se vuelve a DIgSILENT.
    fuera = bajo_limite(medida_sin, medida_con, lim, tolerancia_pu=_tolerancia_pu_del_perfil(),
                        barras_cargas=[*_barras_de_cargas_nuevas(ws, project, alimentador), str(carga['barra'])])

    # RF-52: tensión de la barra de conexión en «Con proyecto»; kW y kvar, los de la carga.
    u = next((u for nombre, u in medida_con.get('barras') or [] if nombre == carga['barra']), None)
    punto = None
    if u is not None and medida_con.get('converge'):
        kw, kvar = float(carga.get('kw') or solicitud.potencia_kw), float(carga.get('kvar') or 0.0)
        kva = math.hypot(kw, kvar)
        kv_ll = u * solicitud.tension_kv
        punto = {'u_pu': u, 'kv_ll': kv_ll, 'kv_ln': kv_ll / math.sqrt(3), 'kva': kva, 'kw': kw,
                 'kvar': kvar, 'i_a': kva / (math.sqrt(3) * kv_ll) if kv_ll else None}

    fc = formulario.get('factor_carga')
    reconocidas = formulario.get('perdidas_reconocidas') or {}
    libro = None
    # RF-62: lo del libro de pérdidas subido en 4.4.2; 063:RF-41: lo escrito a mano manda campo a
    # campo. Un libro sin la celda del precio (066:RF-3): escribirlo no debe descartar lo demás.
    escrito = {k: v for k, v in reconocidas.items() if v not in (None, '')}
    leido = _perdidas_del_libro(ws, [alimentador])
    if leido and leido['error'] and not escrito:
        raise UserError(f'Libro de pérdidas: {leido["error"]}')
    if escrito or leido:
        base = (leido['lecturas'].get(alimentador) or {}) if leido and not leido['error'] else {}
        valor = {k: escrito.get(k, base.get(k)) for k in ('sistema_electrico', 'codigo_sistema', 'reconocido_kw_pct',
                                                          'reconocido_kwh_pct', 'precio_compra')}
        faltan = [n for k, n in (('reconocido_kw_pct', 'pérdidas reconocidas en potencia'),
                                 ('reconocido_kwh_pct', 'pérdidas reconocidas en energía'),
                                 ('precio_compra', 'precio de compra de la energía'))
                  if valor[k] is None]
        libro = DatosPerdidas(alimentador, valor['sistema_electrico'] or None, valor['reconocido_kw_pct'],
                              valor['reconocido_kwh_pct'], valor['precio_compra'], tuple(faltan),
                              valor['codigo_sistema'] or None)

    def perdidas(caso: Caso):
        if fc is None or not caso.converge or caso.fuente is None or caso.perdidas is None:
            return None
        try:
            return perdidas_anuales(caso.fuente.kw, caso.perdidas.kw, float(fc),
                                    libro.reconocido_kwh_pct if libro else None,
                                    libro.precio_compra if libro else None)
        except InformeError:
            return None

    t = formulario.get('transformador_set') or {}
    devanado = (Devanado(float(t['kv']), t.get('sin_pct'), t.get('con_pct'))
                if t.get('kv') and (t.get('sin_pct') is not None or t.get('con_pct') is not None) else None)
    # RF-50: otras cargas del alimentador ingresadas en bloque, que están en «Con proyecto».
    en_bloque = any(not c['sola'] for c in _cargas_nuevas_aplicadas(ws, project)
                    if c['alimentador'] == carga['alimentador'])
    fuentes = [f'el modelo de la red de media tensión del alimentador {alimentador} en DIgSILENT PowerFactory',
               'la máxima demanda medida en la cabecera del alimentador',
               f'la demanda de {solicitud.potencia_kw:g} kW solicitada por el interesado']
    fecha = formulario.get('fecha')
    encabezado = Encabezado(fecha=_date.fromisoformat(fecha) if fecha else _date.today(),
                            asunto=str(formulario.get('asunto') or ''),
                            destinatario=str(formulario.get('destinatario') or ''),
                            lugar=str(formulario.get('lugar') or ''))
    codigo = str(formulario.get('codigo_punto') or '').strip() or carga['barra']
    _paso_informe(ctx, 1, 'imágenes')                                                   # RF-97
    imagenes = _imagenes_factibilidad(ws, ctx, config, sin, con, carga, solicitud, codigo, devanado,
                                      cargas=cargas_est)
    _paso_informe(ctx, 2, 'documento')
    datos = DatosFactibilidad(
        encabezado=encabezado, actual=actual, proyectado=proyectado, solicitud=solicitud,
        punto_diseno=punto, codigo_punto=codigo,
        solicitudes_vigentes=en_bloque, perdidas_actual=perdidas(actual),
        perdidas_proyectado=perdidas(proyectado), libro=libro, devanado=devanado,
        caso_transmision=str(t.get('caso') or ''), fuentes=fuentes,
        numero=formulario.get('numero') or None, imagenes=imagenes, cargas=sin_obras,
        con_obras=con_obras, ficha_punto=ficha_punto,
        # 063:RF-46: el transformador de la SET entra solo si se calculó (usuario, 2026-11-01: «no se
        # requiere»); su ausencia no es un hueco ni impide concluir.
        incluir_transformador_set=devanado is not None,
        obras=_obras_del_informe(ws, project, alimentador, sin, con),
        valle=valle_de_la_obra(ws, project, alimentador),
        aviso_cliente=(f'el cliente «{solicitud.cliente}» no parece el de la carga «{carga["sed"]}»: compruebe la solicitud'
                       if cliente_ajeno(str(carga['sed']), solicitud.cliente) else ''),
        avisos=tuple(avisos), corrida=(corrida or {}).get('token'), bajo_limite=fuera,
        diagnostico=_diagnostico_de_flujos(sin, cargas_est, con, alimentador, lim))      # 017:RF-106 ampliada
    destino = ws.out_dir / (f'informe_factibilidad_{nombre_seguro(alimentador)}_'
                            f'{nombre_seguro(str(carga["sed"]))}_{uuid.uuid4().hex[:8]}.docx')
    try:
        huecos = escribir_informe_factibilidad(config, destino, datos)
    except InformeError as exc:
        raise UserError(str(exc)) from exc
    resumen = json.loads(destino.with_suffix('.json').read_text(encoding='utf-8'))
    if ctx is not None:
        ctx.log(f'Informe de factibilidad de {carga["sed"]} en {alimentador}: {destino.name} '
                f'({_cuenta(len(huecos), "hueco", "huecos")}); {"factible" if resumen.get("factible") else "no factible"}.')
        for texto in resumen.get('textos_bajo_limite') or []:                        # 086:RF-48, RF-49
            ctx.log(f'{alimentador}: {texto}')
    avisos_perfil = _avisos_de_la_plantilla(ctx, destino)                            # 086:RF-31
    from ...adaptadores.informe_docx import exportar_pdf

    pdf, sin_pdf = exportar_pdf(destino)                                             # 063:RF-42
    if ctx is not None and pdf is None:
        ctx.log(f'El PDF no se generó: {sin_pdf}. El Word editable sí está.')
    libro_xlsx = _libro_del_informe(ctx, destino, imagenes)                          # 066:RF-1
    _paso_informe(ctx, 3, 'listo')
    return {'project': project, 'corrida': (corrida or {}).get('token'),
            'conclusion_conexion': _conclusion_conexion(ws, project, alimentador, actual, con, lim, cargas_est, con_obras, fuera),
            'textos_bajo_limite': resumen.get('textos_bajo_limite') or [],               # 086:RF-48, RF-49
            'queda_deficit': bool(resumen.get('queda_deficit')),                         # 086:RF-50
            'informe': destino.name, 'json': destino.with_suffix('.json').name, 'huecos': huecos, 'avisos_perfil': avisos_perfil,
            'pdf': pdf.name if pdf else None, 'sin_pdf': sin_pdf, **libro_xlsx,
            'estudios': [f for f in (sin['_fichero'], con['_fichero']) if f], 'factible': resumen.get('factible'),
            'excesos': resumen.get('excesos') or [], 'punto_diseno': punto, 'carga': carga,
            'imagenes': _imagenes_para_la_web(ws, imagenes),
            'plan': _guardar_plan(destino, 'factibilidad', plan)}


def _libro_del_informe(ctx: JobContext | None, destino: Path, imagenes: dict) -> dict[str, Any]:
    """El libro del informe, si el perfil de la empresa lo declara (066:RF-1, 066:RF-2)."""
    from ...adaptadores.libro_informe import ConfigLibro, generar_libro
    from ...dominio.perfil_empresa import datos_perfil

    config = ConfigLibro.de_perfil(datos_perfil(), raiz_local(project_root()))
    if config is None:
        return {}
    resumen = json.loads(destino.with_suffix('.json').read_text(encoding='utf-8'))
    hecho = generar_libro(config, destino, resumen, imagenes)
    if ctx is not None:
        ctx.log(f'Libro del informe: {hecho.ruta.name} ({_cuenta(len(hecho.huecos), "hueco", "huecos")}, {_cuenta(len(hecho.avisos), "aviso", "avisos")}).'
                if hecho.ruta else f'El libro no se generó: {hecho.motivo}. El Word sí está.')
    return {'libro_xlsx': hecho.ruta.name if hecho.ruta else None, 'sin_libro': hecho.motivo,
            'huecos_libro': list(hecho.huecos), 'avisos_libro': list(hecho.avisos)}


#: Estudios que corre el informe de la carga nueva en cada caso (063:RF-6).
ESTUDIOS_DEL_INFORME = ('flujo', 'flujo_desequilibrado')


def preparar_flujos_del_informe(ws: Workspace, ctx: JobContext, project: str,
                                alimentador: str) -> dict:
    """063:RF-1, RF-3, RF-6: los casos y sus flujos, en el mismo trabajo del botón de 4.4.

    Es el paso 4.2 entero (``estudios_plan`` y ``estudios_ejecutar``: casos desde la
    recalibración, etapas al día y los flujos de «Sin proyecto», «Cargas nuevas» y «Con
    proyecto») sobre la base del último ajuste aplicado, solo para este alimentador. No hay
    un segundo camino hacia DIgSILENT. Antes el informe exigía haber corrido 4.2 a mano.
    """
    ctx.log(f'Informe de {alimentador}: se preparan los casos y se corren sus flujos (063:RF-1).')
    plan = estudios_plan(ws, project, [alimentador], list(ESTUDIOS_DEL_INFORME),
                         ajuste_aplicado_en_disco(ws, project))
    return estudios_ejecutar(ws, ctx, plan['token'])


#: Pasos del progreso de un informe (017:RF-97): casos, imágenes, documento.
PASOS_INFORME = 3


def _paso_informe(ctx: JobContext | None, n: int, que: str) -> None:
    """El progreso por pasos del informe; el detalle va al Registro (017:RF-97)."""
    if ctx is not None:
        ctx.progress(n, PASOS_INFORME, que)
        ctx.log(f'Informe: {que}…' if n < PASOS_INFORME else 'Informe: listo.')


def _imagenes_para_la_web(ws: Workspace, imagenes: dict[str, dict[str, Any]]) -> list[dict]:
    """Las imágenes del informe, relativas a la salida del espacio, para las miniaturas
    del resultado (017:RF-101)."""
    out = []
    for estado, por_modo in imagenes.items():
        for modo, ruta in por_modo.items():
            if not ruta:
                continue
            try:
                rel = Path(ruta).resolve().relative_to(ws.out_dir.resolve()).as_posix()
            except ValueError:
                continue                    # una del formulario fuera del espacio no se sirve
            out.append({'estado': estado, 'modo': modo, 'fichero': rel})
    return out


def _obras_del_informe(ws: Workspace, project: str, alimentador: str, sin: dict, con: dict) -> tuple[dict, ...]:
    """Las obras activas en el flujo de «Con proyecto» de ese alimentador (063:RF-53).

    T7 en SM298: el informe concluía «factible con las obras evaluadas» sin decir cuáles: el banco de
    450 kvar en 8904 y los 25 tramos a 120 mm² solo estaban en el informe hecho a mano.
    """
    from ...adaptadores.informes import obra_para_informe

    activas = set(con.get('obras_activas') or [])
    geo_con = (con.get('geo') or {}).get(alimentador) or {}
    geo_sin = (sin.get('geo') or {}).get(alimentador) or {}
    return tuple(_obra_con_trechos(obra_para_informe(a['obra']), geo_con, geo_sin) for a in ws.obras_aplicadas
                 if a.get('project') == project and a.get('variacion') in activas
                 and (a.get('obra') or {}).get('alimentador') == alimentador)


def _imagenes_factibilidad(ws: Workspace, ctx: JobContext | None, config, sin: dict, con: dict,
                           carga: dict, solicitud, codigo: str, devanado,
                           cargas: dict | None = None) -> dict[str, dict[str, Path]]:
    """Las imágenes del informe de factibilidad con lo que guardó la web (017:RF-11b):
    estado actual; proyectado sin obras (063:RF-47); proyectado con la carga nueva rotulada (RF-117); la ubicación del
    cliente entre los alimentadores cercanos (RF-109); el transformador de la SET (RF-119).
    Lo que no se puede dibujar se dice en el Registro y queda como hueco del informe."""
    from ...adaptadores.mapa_informe import (MapaError, imagenes_del_estado, rotulo_de_carga,
                                transformador_de_la_set, ubicacion_del_cliente)

    alimentador = carga['alimentador']
    carpeta = ws.out_dir / 'imagenes_informe'
    prefijo = f'factibilidad_{nombre_seguro(alimentador)}_{nombre_seguro(str(carga["sed"]))}'
    texto = rotulo_de_carga(solicitud.cliente or str(carga['sed']), solicitud.potencia_kw, codigo)
    out: dict[str, dict[str, Path]] = {}

    def intentar(que: str, hacer):
        try:
            return hacer()
        except MapaError as exc:
            if ctx is not None:
                ctx.log(f'Sin imagen de {que}: {exc}')
            return None

    bandas = {'bandas_tension': config.bandas_tension_pct, 'bandas_carga': config.bandas_cargabilidad_pct}
    for clave, datos, estado, cliente in (('actual', sin, 'estado actual', None),
                                          ('cargas', cargas or {}, 'estado proyectado sin obras', (carga['barra'], texto)),
                                          ('proyectado', con, 'estado proyectado', (carga['barra'], texto))):
        geo = (datos.get('geo') or {}).get(alimentador)
        if geo:
            r = intentar(estado, lambda g=geo, c=clave, e=estado, cl=cliente: imagenes_del_estado(
                g, carpeta, f'{prefijo}_{c}', estado=e, alimentador=alimentador, cliente=cl, **bandas))
            if r:
                out[clave] = dict(r)
    geos = con.get('geo') or {}
    if geos.get(alimentador):
        from ...adaptadores.mapa_cargas import fondo_del_informe

        fondo, sin_fondo = fondo_del_informe(getattr(ws, 'root', None))          # 017:RF-111: calles si el fondo está encendido
        r = intentar('ubicación del cliente', lambda: ubicacion_del_cliente(
            geos, alimentador, carga['barra'], texto, carpeta / f'{prefijo}_ubicacion_cliente.png',
            titulo=f'Ubicación del cliente nuevo · {alimentador}',
            punto=carga.get('nodo_gps'), fondo=fondo, sin_fondo=sin_fondo))
        if r:
            out.setdefault('proyectado', {})['ubicacion'] = r
    if devanado is not None and devanado.con_pct is not None:
        r = intentar('transformador de la SET', lambda: transformador_de_la_set(
            solicitud.transformador or 'Transformador', solicitud.set_nombre, [(devanado.kv, devanado.con_pct)],
            carpeta / f'{prefijo}_transformador.png',
            titulo=f'Transformador de la SET {solicitud.set_nombre} · estado proyectado',
            bandas_carga=config.bandas_cargabilidad_pct))
        if r:
            out['transformador'] = {'cargabilidad': r}
    return out


# ---------------------------------------------------------------------------
# Asistente de órdenes (spec 026)
# ---------------------------------------------------------------------------

#: Planes a la espera de confirmación, por espacio. Los que escriben también están en disco
#: (``planes_guardados``, 067:RF-12): esto es su copia viva, que un reinicio vacía.
_ASISTENTE_PLANES: dict[str, dict[str, dict]] = {}
_ASISTENTE_CERROJO = threading.Lock()


def gemelo_evaluar(ws: Workspace, ctx: JobContext) -> dict:
    """Cuánto se apartan de DIgSILENT el modelo del gemelo y la física (024:RF-74), en otro proceso."""
    import sys

    from ...adaptadores.digital_twin.buffer import raiz_buffer

    report = ws.out_dir / f'gemelo_evaluacion_{uuid.uuid4().hex[:8]}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    rc = ctx.run_process([sys.executable, str(_script('digital_twin_entrenar.py')), '--evaluar',
                          '--output-json', str(report), '--raiz', str(raiz_buffer())], cwd=str(project_root()))
    try:
        r = json.loads(report.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise UserError(f'La evaluación del gemelo terminó con el código {rc} sin informe.') from None
    _fallo_del_informe(r)                                                      # 086:RF-129: sin GPU, su motivo
    return {'modelo': r.get('modelo'), 'por_particion': r.get('por_particion'), 'informe': report.name,
            'unidades': r.get('unidades'), 'reparto': r.get('reparto'), 'politica_hash': r.get('politica_hash')}


def gemelo_deriva(ws: Workspace, ctx: JobContext) -> dict:
    """Deriva por familia y propuesta de reentrenar (027:RF-22, RF-23), en otro proceso."""
    import sys

    from ...adaptadores.digital_twin.buffer import raiz_buffer

    report = ws.out_dir / f'gemelo_deriva_{uuid.uuid4().hex[:8]}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    rc = ctx.run_process([sys.executable, str(_script('digital_twin_entrenar.py')), '--deriva',
                          '--output-json', str(report), '--raiz', str(raiz_buffer())], cwd=str(project_root()))
    try:
        r = json.loads(report.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise UserError(f'La revisión de la deriva terminó con el código {rc} sin informe.') from None
    _fallo_del_informe(r)                                                      # 086:RF-129: sin GPU, su motivo
    for m in r.get('motivos') or []:
        ctx.log(f'Gemelo: {m}')
    return r


def volver_al_modelo_anterior(modelo: str) -> dict:
    """Vuelve al modelo promovido antes del actual con una sola orden (027:RF-24)."""
    if modelo == 'gemelo':
        from ...adaptadores.digital_twin.buffer import BuferEpisodios, raiz_buffer
        from ...adaptadores.digital_twin.oraculo import volver_al_anterior

        version = volver_al_anterior(BuferEpisodios(raiz_buffer()))
    elif modelo in ('asistente', 'clasificador'):
        from ...aplicacion.asistente.modelos_en_uso import volver_al_anterior

        # 067:RF-23: por la misma vía que la puesta en uso, o el registro se queda en el otro modelo.
        try:
            version = volver_al_anterior('transformer' if modelo == 'asistente' else 'clasificador')
        except (OSError, ValueError) as exc:
            raise UserError(f'No se pudo anotar la vuelta en el registro de modelos: {exc}') from exc
    else:
        raise UserError('El modelo es «gemelo», «asistente» o «clasificador».')
    if version is None:
        raise UserError(f'El {modelo} no tiene un modelo anterior al que volver.')
    return {'modelo': modelo, 'version': version}


def asistente_grupos(ws: Workspace) -> list[str]:
    """Los grupos y sistemas ya convertidos que se pueden importar (078:RF-29).

    Aparte del vocabulario, que entra en la huella del corpus con que se entrena (070:RF-72).
    """
    return sorted(n for n, g in ws.groups.items()
                  if (g or {}).get('status') == 'ok' and (ws.out_dir / f'{n}.dgs').is_file())


def _alimentadores_del_vocabulario(filas: list[dict]) -> list[str]:
    """El código del alimentador, como en la tabla de la web y en las rutas (026:RF-6).

    Con el NetworkID de la fuente («NET_2030_179_PA297»), «convierte el PA297» decía que faltaban alimentadores
    (auditor, 2026-11-14). Un código que llevan dos redes (el mismo en dos SET, o repetido en la fuente) no
    identifica a ninguna: van sus NetworkID, y el plan pregunta cuál en vez de tomar uno en silencio.
    """
    from collections import Counter

    codigos = [str(r.get('feeder') or r['network_id']) for r in filas]
    repetidos = {c for c, n in Counter(codigos).items() if n > 1}
    return list(dict.fromkeys(str(r['network_id']) if c in repetidos else c for r, c in zip(filas, codigos)))


def asistente_vocabulario(ws: Workspace) -> dict[str, list[str]]:
    """Lo que existe y contra lo que se contrastan los datos de una orden (026:RF-6)."""
    vocab: dict[str, list[str]] = {
        'alimentadores': _alimentadores_del_vocabulario(feeder_rows(ws)),
        'proyecto': [str(p.get('name')) for p in pf_proyectos_guardados(ws).get('projects') or [] if p.get('name')],
    }
    try:
        e = estructura_del_espacio(ws)
    except (UserError, ValueError, OSError):
        e = None
    vocab['sistema'] = list(e.zonales) if e is not None else []
    vocab['set'] = sorted(e.sets) if e is not None else []                     # 070:RF-17
    if not vocab['alimentadores'] and e is not None:
        # Sin fuente cargada, los de la estructura de la empresa: tras reiniciar la web ningún
        # espacio tenía su inventario en memoria y el asistente no reconocía ni IN191 (2026-10-24).
        vocab['alimentadores'] = sorted(a.codigo for a in e.alimentadores.values())
    from ...aplicacion.asistente.clasificador import subtipos_del_perfil

    vocab['subtipo'] = subtipos_del_perfil()
    return vocab


def asistente_estado_modelos() -> dict:
    """043:RF-8: leer evidencia no equivale a entrenar ni aprobar un modelo."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.modelos_en_uso import FAMILIAS as FAMILIAS_EN_USO, aviso_provisional, uso_provisional
    from ...aplicacion.model_registry import EstadoModelo, RegistroModelo, estado_heredado, registros_de
    from ...aplicacion.training_coordinator import ORDEN_MODELOS

    raiz = almacen.raiz()
    ruta = raiz / 'training' / 'report.json'
    errores = []
    try:
        informe = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
        etapas = informe.get('stages', [])
        if not isinstance(etapas, list) or any(not isinstance(e, dict) for e in etapas):
            raise ValueError('informe de etapas inválido')
        nombres = [e.get('model') for e in etapas]
        if len(nombres) != len(set(nombres)):
            raise ValueError('informe con familias duplicadas')
        por_nombre = {e.get('model'): e for e in etapas}
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        informe, por_nombre = {}, {}
        errores.append(f'informe ilegible: {exc}')
    familias = []
    registro = RegistroModelo(raiz / 'model_registry')
    from ...adaptadores.digital_twin.buffer import raiz_buffer
    heredados = {'transformer': raiz / 'modelos/ordenes', 'clasificador': raiz / 'modelos/informes',
                 'pinn': raiz_buffer() / 'modelos', 'gru': raiz_buffer() / 'modelos_temporales'}
    for nombre in ORDEN_MODELOS:
        etapa = por_nombre.get(nombre, {})
        ruta_fuente = ruta
        # 043:RF-8: una familia puede anotar en varios nombres (el pronóstico, por clase): vale la decisión más reciente.
        rutas_ultima = {r: raiz / 'model_registry' / r / 'latest.json' for r in registros_de(nombre)}
        en_registro = max(rutas_ultima, key=lambda r: rutas_ultima[r].stat().st_mtime_ns if rutas_ultima[r].is_file() else -1)
        ruta_ultima = rutas_ultima[en_registro]
        try:
            if not etapa or (ruta_ultima.is_file() and (not ruta.is_file()
                    or ruta_ultima.stat().st_mtime_ns > ruta.stat().st_mtime_ns)):
                ultima = registro.ultimo(en_registro)
                if ultima is not None:
                    ruta_fuente = ruta_ultima
                    detalle = ultima['detalle']
                    etapa = {'status': ultima['status'], 'candidate_id': ultima['candidate_id'],
                             'modelo_registro': en_registro, 'model_manifest': detalle['model_manifest'],
                             'result': {'version': detalle['model_manifest'].get('version')},
                             'gates': detalle['decision'].get('gates') or {},
                             'reason': '; '.join(detalle['decision'].get('fallos') or ())}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            etapa = {'reason': f'última decisión sin evidencia verificable: {exc}'}
        estado = etapa.get('status')
        bloqueos = list(errores)
        if estado not in {e.value for e in EstadoModelo}:
            estado = None
            bloqueos.append('sin estado terminal registrado')
        candidato = etapa.get('candidate_id')
        algoritmo = etapa.get('algorithm') or (etapa.get('model_manifest') or {}).get('algorithm')
        puertas = etapa.get('gates') or {}
        en_uso_pinn = (estado_heredado(heredados[nombre]) or {}).get('version') if nombre == 'pinn' and nombre in heredados else None
        if estado == EstadoModelo.PROMOVIDO.value and not _pinn_promovida_en_uso(nombre, estado, etapa, en_uso_pinn):
            try:
                anotado = etapa.get('modelo_registro') or nombre
                if anotado not in registros_de(nombre):
                    raise ValueError(f'el informe anota la familia en {anotado}')
                activo = registro.activo(anotado)
                if not activo or activo.get('candidate_id') != candidato:
                    raise ValueError('sin candidato activo coincidente')
                # La integridad completa se comprueba al promover; aquí se consulta
                # su manifiesto sin releer gigabytes de pesos en una petición HTTP.
                detalle = registro.detalle(anotado, candidato, verificar_artefactos=False)
                puertas = detalle['decision'].get('gates') or {}
                if (detalle['decision'].get('status') != EstadoModelo.PROMOVIDO.value
                        or puertas.get('approved') is not True
                        or detalle['smoke_reload'].get('ok') is not True):
                    raise ValueError('sin puertas y reapertura aprobadas')
                algoritmo = detalle['model_manifest'].get('algorithm') or algoritmo
            except (OSError, ValueError, TypeError, KeyError) as exc:
                estado = None
                bloqueos.append(f'promoción sin evidencia verificable: {exc}')
        heredado = en_uso = provisional = None
        if nombre in heredados:
            try:
                heredado = estado_heredado(heredados[nombre])
                en_uso = heredado['version'] if heredado else None
                # 085:RF-30: en uso por decisión del usuario, ni aprobado ni heredado; su estado sigue siendo el del registro.
                if heredado and en_uso.startswith('prov-') and nombre in FAMILIAS_EN_USO:
                    uso = uso_provisional(nombre)
                    provisional = {**uso, 'aviso': aviso_provisional(uso)}
                    heredado = None
                    bloqueos.append(provisional['aviso'])
                # 067:RF-29: lo que puso el registro en uso no es un modelo heredado sin validar.
                # 071:RF-5: la PINN no pasa por el registro: su puntero es lo que la pone en uso.
                if heredado and _pinn_promovida_en_uso(nombre, estado, etapa, en_uso):
                    heredado = None
                if heredado and estado == EstadoModelo.PROMOVIDO.value and candidato and en_uso == f'reg-{candidato[:16]}':
                    heredado = None
                if heredado:
                    bloqueos.append(f'modelo heredado {heredado["version"]} presente; requiere validación actual '
                                    'y su puntero no acredita aceptación en el registro común')
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                bloqueos.append(f'modelo heredado ilegible: {exc}')
        familias.append({'familia': nombre, 'estado': estado, 'candidate_id': candidato, 'heredado': heredado,
                         'en_uso': en_uso, 'provisional': provisional,
                         'algorithm': algoritmo, 'report_path': str(ruta_fuente), 'gates': puertas,
                         'bloqueos': bloqueos + ([str(etapa['reason'])] if etapa.get('reason') else [])})
    return {'schema_version': 1, 'familias': familias,
            'complete': bool(informe.get('complete')) and all(f['estado'] for f in familias)}


def _pinn_promovida_en_uso(nombre: str, estado: str | None, etapa: dict[str, Any], en_uso: str | None) -> bool:
    """La PINN que el entrenamiento promovió y es la del puntero (071:RF-5): ``complete`` quedaba
    en falso justo cuando promovía, porque se le pedía un ``active.json`` que nadie escribe."""
    version = (etapa.get('result') or {}).get('version')
    from ...aplicacion.model_registry import EstadoModelo

    return nombre == 'pinn' and estado == EstadoModelo.PROMOVIDO.value and bool(version) and version == en_uso


def contexto_observacion(ws: Workspace) -> dict:
    """061:RF-1/3: contexto registrado, sin deducir identidad a partir de nombres."""
    return {'workspace_id':ws.id,'active_run_id':ws.active_run_id,
            'source_mode':ws.loaded_source_mode,'source_fingerprint':ws.loaded_source_fingerprint,
            'proyectos_registrados':dict(ws.pf_projects)}


def asistente_monitor(ws: Workspace,trabajos: list[dict],*,limite: int=50,errores: list[str]=()) -> dict:
    """061:RF-2/3/9: estado real de operaciones y evidencia; no ejecuta ni carga pesos."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.observacion import RegistroOperaciones,leer_evidencias,resumen_operacion
    from ...aplicacion.asistente.orquestador import ETAPAS
    import sqlite3
    fallos=list(errores)
    vivos={j['id'] for j in trabajos}
    try:
        operaciones=RegistroOperaciones(ws.out_dir/'observacion/operaciones.sqlite3',ws.id).leer(vivos=vivos,limite=limite)
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error) as exc:
        operaciones=[];fallos.append(f'diario no disponible: {exc}')
    # El estado vivo se mantiene visible incluso si una escritura del diario falló.
    por_id={j['id']:j for j in operaciones}
    for j in trabajos:
        anterior=por_id.get(j['id'],{})
        # _finish cambia memoria antes de persistir. Si la consulta quedó entre
        # ambos pasos, conserva el terminal más reciente sin perder su contexto.
        terminales=('done','parcial','no_converge','failed','cancelled')  # 081:RF-23
        usar_anterior=(anterior.get('status') in terminales and j.get('status') not in terminales)
        actual=anterior if usar_anterior else resumen_operacion(j)
        por_id[j['id']]={**anterior,**actual,'contexto':anterior.get('contexto',{}),'seguimiento':'en_sesion'}
    operaciones=sorted(por_id.values(),key=lambda j:j.get('created_at',0),reverse=True)
    control={}
    ruta=ws.out_dir/'agente_proyecto.json'
    try:
        if ruta.is_file():control=json.loads(ruta.read_text(encoding='utf-8'))
        etapas=control.get('etapas') or {}
        if not isinstance(etapas,dict) or any(not isinstance(v,dict) for v in etapas.values()):
            raise ValueError('etapas inválidas')
    except (OSError,ValueError,AttributeError) as exc:
        control={};etapas={};fallos.append(f'punto de control ilegible: {exc}')
    try:evidencias=leer_evidencias(almacen.raiz())
    except (OSError,ValueError,KeyError,TypeError) as exc:
        evidencias=[];fallos.append(f'evidencia con integridad no acreditada: {exc}')
    return {'schema_version':1,'workspace_id':ws.id,'contexto':contexto_observacion(ws),
            'modo':'supervisado','autonomia_habilitada':False,
            'bloqueos':['La autonomía integral requiere la aceptación conjunta de spec050.'],
            'registro_integro':not fallos,'errores_observacion':fallos,
            'trabajos':operaciones[:limite],
            'proyecto':{'identidad':control.get('identidad'),'etapas':[
                {'nombre':e.nombre,'opcional':e.opcional,**(etapas.get(e.nombre) or {'estado':'pendiente'})}
                for e in ETAPAS]},
            'modelos':asistente_estado_modelos(),'alcance_modelos':'global del equipo; no implica uso ni asignación a este proyecto',
            'evidencias':evidencias,'aceptacion_nativa':None}


def _asistente_modelos() -> tuple[Any, Any]:
    """El Transformer promovido y el cliente de Ollama, o ``None`` el que no esté (RNF «Compatible»)."""
    try:
        from ...aplicacion.asistente import transformer

        modelo = transformer.cargar()
    except (ImportError, RuntimeError, OSError, ValueError, KeyError):
        modelo = None
    from ...aplicacion.asistente.ollama import cliente_configurado

    return modelo, cliente_configurado()


def _asistente_con_modelo_provisional(plan) -> None:
    """Un modelo provisional se dice en cada plan, y ese plan espera al operador (085:RF-30, RF-32).

    Va en todos: el que interpreta mal no sabe que interpreta mal, y confirmar a ciegas es lo que esto quiere evitar."""
    from ...aplicacion.asistente.modelos_en_uso import uso_provisional

    try:
        uso = uso_provisional('transformer')
    except (OSError, ValueError):                          # el puntero o la anotación ilegibles: se confirma y se dice
        plan.solo_con_confirmacion = True
        plan.avisos.append('No se pudo leer si el modelo de órdenes es provisional: cada plan espera su confirmación.')
        return
    if uso is not None:
        plan.solo_con_confirmacion = True
        # Aclaración de 085:RF-30 (usuario, 2026-11-14): en cada plan, sin las cifras de la puerta, que salían en todas
        # las respuestas; esas cifras siguen en el estado de los modelos de la web (``aviso_provisional``).
        plan.avisos.append('Modelo de órdenes provisional, no pasa las puertas: cada plan espera su confirmación. '
                           'Sus cifras están en el estado de los modelos.')


def _asistente_clasificador():
    try:
        from ...aplicacion.asistente import clasificador

        return clasificador.cargar()
    except (ImportError, RuntimeError, OSError, ValueError, KeyError):
        return None


def _asistente_normativa_fuentes(fecha: str | None = None) -> dict:
    """026:RF-46: la huella de las fuentes oficiales de la biblioteca y su vigencia, como ``GET /api/normativa/fuentes``;
    solo lee. Dice cuáles no cuadran o faltan, y dónde ponerlas; nada se descarga."""
    from ...adaptadores.pit.armado import carpeta_de_fuentes
    from ...aplicacion import biblioteca_normativa as bn

    r = bn.comprobar_fuentes(carpeta_de_fuentes(), fecha or datetime.now().date().isoformat())
    malas = [f for f in r['normas'] if f['fuente'] in ('alterada', 'falta', 'sin_carpeta')]
    c = r['cuenta']
    n, alteradas = len(r['normas']), c.get('alterada', 0)
    # 086:RF-110: el número con su forma real, en singular o en plural.
    texto = (f"{n} {'norma' if n == 1 else 'normas'} en la biblioteca: {c.get('cuadra', 0)} con su fuente oficial que "
             f"cuadra, {alteradas} {'alterada' if alteradas == 1 else 'alteradas'}, {c.get('falta', 0)} sin su fuente, "
             f"{c.get('sin_fuente_local', 0)} sin fuente local registrada; "
             f"{sum(1 for f in r['normas'] if f['obliga'])} obligan hoy.")
    if not r['carpeta']:
        texto += ' Falta la carpeta de fuentes normativas (CSG_FUENTES_NORMATIVAS).'
    return {'texto': texto, 'cuenta': c,
            'revisar': [{k: f[k] for k in ('acto', 'fichero', 'fuente', 'motivo')} for f in malas]}


def _asistente_respuesta(ws: Workspace, plan, trabajos: list[dict]) -> dict:
    """Las consultas se responden en la misma petición con lo que ya hay (026:RF-9)."""
    t, datos = plan.tarea, plan.datos
    if t == 'estado':
        filas = feeder_rows(ws)
        salidas = [p for p in ws.out_dir.rglob('*') if p.is_file()] if ws.out_dir.is_dir() else []
        # La propia orden no es un trabajo del operador: «1 trabajo(s) en curso: Interpretar la orden» (auditor, 2026-11-14).
        en_curso = [j for j in trabajos if j.get('status') not in ('done', 'parcial', 'no_converge', 'failed', 'cancelled')
                    and j.get('kind') not in ('asistente_interpretar', 'asistente_control', 'asistente_indice')]
        def n(k, uno, varios):                                  # 086:RF-110: singular o plural reales
            return f'{k} {uno if k == 1 else varios}'

        # 026:RF-43: de cada trabajo, su carril, su avance y su resultado; y el último que falló, para repetirlo.
        def fila(j):
            return {'titulo': j.get('title'), 'estado': j.get('status'), 'carril': j.get('lane'),
                    'avance': j.get('progress'), 'error': j.get('error') or None}
        propios = [j for j in trabajos if j.get('kind') not in ('asistente_interpretar', 'asistente_control',
                                                                 'asistente_indice')]
        fallido = next((j for j in reversed(propios) if j.get('status') == 'failed'), None)
        texto = (f"{'Fuente cargada' if ws.dataset is not None else 'Sin fuente cargada'}; "
                 f"{n(len(filas), 'alimentador', 'alimentadores')}; {n(len(en_curso), 'trabajo en curso', 'trabajos en curso')}"
                 f"; {n(len(salidas), 'fichero de salida', 'ficheros de salida')}.")
        if fallido:
            texto += f" El último que falló: «{fallido.get('title')}» ({fallido.get('error') or 'sin motivo'})."
        return {'texto': texto, 'trabajos': [fila(j) for j in en_curso],
                'ultimo_fallido': fila(fallido) if fallido else None}
    if t == 'proyectos':
        nombres = [p.get('name') for p in pf_proyectos_guardados(ws).get('projects') or []]
        return {'texto': f'{_cuenta(len(nombres), "proyecto conocido", "proyectos conocidos")}.' if nombres else
                'La web aún no leyó los proyectos de DIgSILENT: pida «lee los proyectos de DIgSILENT».',
                'proyectos': nombres}
    if t == 'resultados_pide':
        hechos = [j for j in trabajos if j.get('kind') == 'pide' and j.get('status') == 'done'
                  and (not datos.get('proyecto') or (j.get('result') or {}).get('project') == datos['proyecto'])]
        if not hechos:
            return {'texto': 'No hay ningún PIDE terminado en este espacio' +
                    (f" para {datos['proyecto']}" if datos.get('proyecto') else '') + '.'}
        r = hechos[-1]['result']
        obras = [{k: o.get(k) for k in ('codigo', 'prioridad', 'anio', 'alternativa', 'alimentador', 'elemento',
                                        'ci', 'sobredimensionada', 'descartada')} for o in r.get('obras') or []]
        return {'texto': f"PIDE de {r.get('project')}: {_cuenta(len(obras), 'obra', 'obras')}, "
                         f"{_cuenta(len(r.get('implementadas') or []), 'aplicada sola', 'aplicadas solas')}; formatos en {r.get('formatos')}.",
                'obras': obras, 'entregables': ([r['formatos']] if r.get('formatos') else [])
                + list(r.get('informes_planeamiento') or []),
                'avisos': r.get('avisos') or []}
    if t == 'episodios':
        filas = gemelo_episodios(ws, {'proyecto': datos.get('proyecto')})
        cuenta: dict[str, int] = {}
        for f in filas:
            clave = f"{f.get('clase')} · {f.get('caso')}"
            cuenta[clave] = cuenta.get(clave, 0) + 1
        return {'texto': f'{_cuenta(len(filas), "episodio", "episodios")} en el búfer del gemelo.', 'por_clase': cuenta}
    if t == 'normativa_comprobar':
        return _asistente_normativa_fuentes()                                   # 026:RF-46, 107:RF-22
    if t == 'consultar_datos':
        from .asistente_consultas import responder

        return responder(sys.modules[__name__], ws, plan, trabajos)            # 070:RF-40 a RF-46
    if t == 'no_disponible':
        from .asistente_consultas import no_disponible

        return no_disponible(sys.modules[__name__], ws, plan)                  # 070:RF-47 a RF-49
    if t == 'pregunta':
        return asistente_pregunta(str(datos.get('texto') or plan.texto), espacio=ws.id, plan=plan.id)
    if t == 'clasificar_informe':
        # La orden entera: el trozo marcado se quedaba en «suministro para 800 kW» y perdía
        # «solicitud de factibilidad», que es lo que dice el tipo (2026-10-24).
        return asistente_clasificar(plan.texto)
    if t == 'buscar_internet':
        return asistente_buscar(ws, str(datos.get('texto') or plan.texto))
    raise UserError(f'La tarea {t} no es una consulta.')


def asistente_orden(ws: Workspace, texto: str, trabajos: list[dict] | None = None) -> dict:
    """Interpreta la orden, arma el plan y, si es una consulta, la responde (026:RF-2 a RF-9)."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.interprete import interpretar
    from ...aplicacion.asistente.plan import resolver

    texto = (texto or '').strip()
    if not texto:
        raise UserError('Escriba la orden.')
    if len(texto) > 2000:
        raise UserError('La orden es demasiado larga (máximo 2000 caracteres).')
    transformer, ollama = _asistente_modelos()
    from ...aplicacion.asistente.senales import MemoriaConversacion, contexto_para

    memoria = MemoriaConversacion(ws.root)                                     # 027:RF-73: la del espacio
    interp = interpretar(texto, transformer=transformer, ollama=ollama, contexto=contexto_para(texto, memoria=memoria),
                         umbrales=almacen.leer_json('umbrales') or {})                       # 027:RF-38
    plan = resolver(interp, asistente_vocabulario(ws), grupos=asistente_grupos(ws))
    if plan.tarea == 'repetir_trabajo':                       # 026:RF-43: el plan del último trabajo que falló
        plan = asistente_plan_repetido(ws, plan)
    if transformer is None:
        # 067:RF-8 a RF-10: seguir con Ollama está bien; callarlo, no.
        from ...aplicacion.asistente.plan import aviso_sin_transformer
        from ...aplicacion.asistente.transformer import motivo_no_disponible

        if (motivo := motivo_no_disponible()) is not None:
            plan.avisos.append(aviso_sin_transformer(motivo, plan.interpretado_por))
            almacen.anotar('avisos', {'espacio': ws.id, 'plan': plan.id, 'motivo_sin_transformer': motivo})   # 070:RF-51
    _asistente_con_modelo_provisional(plan)
    extras = _asistente_extras(ws, plan, trabajos or [])
    extras['_trabajos'] = trabajos or []                                       # solo para los requisitos (070:RF-32)
    _asistente_requisitos(ws, plan, extras)
    extras.pop('_trabajos')
    if plan.tarea in ('informe_estudio', 'informe_factibilidad'):
        if not plan.datos.get('subtipo'):
            c = _asistente_clasificador()
            if c is not None:
                r = c.clasificar(texto)
                if r['confianza_subtipo'] >= SUBTIPO_SEGURO:
                    plan.datos['subtipo'] = r['subtipo']
                    plan.razonamiento.append(f"subtipo de estudio: {r['subtipo']} según el clasificador "
                                             f"({r['confianza_subtipo']:.0%}).")  # 026:RF-14
                else:
                    # 026:RF-14: «informe de estudio eléctrico del QX511» salía de «transferencia» al 75 % y ese subtipo
                    # se guardaba como etiqueta del informe generado (auditor, 2026-11-14, F6). Sin seguridad, el del 4.4.
                    plan.razonamiento.append('subtipo de estudio: el del formulario del paso 4.4; la orden no lo dice y '
                                             f"el clasificador no está seguro ({r['subtipo']}, {r['confianza_subtipo']:.0%}).")
        if not extras.get('formulario') and plan.datos.get('proyecto'):
            plan.faltan.append('el formulario del informe: rellénelo una vez en el paso 4.4 de la web')
    from ...aplicacion.asistente.ejecutor import describir
    from ...aplicacion.asistente.equipo import GobiernoEquipo

    publico = plan.publico()
    if plan.tarea and plan.modo == 'trabajo':
        publico['pasos'] = describir(plan.tarea, plan.datos, extras)
    elif plan.tarea and plan.modo == 'etapas':
        publico['pasos'] = list(extras.get('etapas_en_palabras') or [])         # 070:RF-31, RF-51
        if extras.get('camino'):
            publico['camino'] = extras['camino']                                 # 026:RF-48
    gobierno = GobiernoEquipo.desde_plan(ws, plan, extras=extras)
    _asistente_dictamen(ws, plan, gobierno)                                      # 026:RF-47
    publico['equipo'] = gobierno.publico()
    publico.update(avisos=list(plan.avisos), razonamiento=list(plan.razonamiento))
    _asistente_guardar_plan(ws, plan, extras, gobierno)
    # 086:RF-19: la orden se guarda entera para auditar y aprender; un token pegado en ella, no.
    almacen.anotar('ordenes', {'espacio': ws.id, 'plan': plan.id, 'texto': depurar_secretos(texto), 'tarea': plan.tarea,
                               'modelo': plan.interpretado_por, 'confianza': plan.confianza, 'listo': plan.listo})
    out = {'plan': publico}
    try:
        # 086:RF-24: buscar en internet es una consulta y salía a la red al escribir la orden.
        if plan.listo and plan.modo == 'consulta' and not plan.espera_confirmacion:
            out['respuesta'] = _asistente_respuesta(ws, plan, trabajos or [])
    finally:
        _asistente_recordar_turno(ws, memoria, plan, texto, out.get('respuesta'))
    return out


def _asistente_recordar_turno(ws: Workspace, memoria, plan, texto: str, respuesta: Any) -> None:
    """027:RF-73: el turno queda en la conversación del espacio; si el disco falla, la orden sigue y queda el aviso."""
    from ...aplicacion.asistente import almacen

    texto_respuesta = respuesta.get('texto') if isinstance(respuesta, dict) else None
    try:
        memoria.recordar(plan=plan.id, texto=texto, tarea=plan.tarea, datos=plan.datos, respuesta=texto_respuesta)
    except OSError as e:
        almacen.anotar('avisos', {'espacio': ws.id, 'plan': plan.id, 'memoria_no_guardada': str(e)[:300]})


def asistente_memoria(ws: Workspace) -> dict:
    """027:RF-75: la conversación que el asistente recuerda en este espacio, con sus topes."""
    from ...aplicacion.asistente.senales import MemoriaConversacion

    return MemoriaConversacion(ws.root).publico()


def asistente_olvidar(ws: Workspace) -> dict:
    """027:RF-75: el operador borra la conversación del espacio; queda el olvido con su fecha."""
    from ...aplicacion.asistente.senales import MemoriaConversacion

    return MemoriaConversacion(ws.root).olvidar()


def _asistente_dictamen(ws: Workspace, plan, gobierno) -> dict | None:
    """026:RF-47: antes de escribir un entregable, el dictamen del equipo (fuentes, física, coste y riesgo) sacado de las
    corridas custodiadas del mismo proyecto y fuente (067:RF-1 a RF-5), sellado con el plan y enseñado con la
    confirmación. Con «riesgo», el asistente no escribe: lo enseña y pregunta (``GobiernoEquipo._validar``)."""
    from ...aplicacion.asistente.equipo import TAREAS_ENTREGABLE
    from ...aplicacion.asistente.evidencias_web import evidencias_del_contexto, huella_fuente

    if plan.tarea not in TAREAS_ENTREGABLE:
        return None
    proyecto = plan.datos.get('proyecto')
    fuente = huella_fuente(ws, proyecto)
    try:
        evidencia, ilegible = evidencias_del_contexto(ws.out_dir, proyecto, fuente), ''
    except (OSError, ValueError, KeyError, TypeError) as exc:
        evidencia, ilegible = {}, f'la evidencia del espacio no acredita su integridad: {exc}'
    dictamen = gobierno.dictaminar(evidencia, {'proyecto': proyecto, 'fuente': fuente}, ilegible=ilegible)
    plan.razonamiento.append(dictamen['resumen'])
    if dictamen['decision'] == 'riesgo':
        plan.avisos.append(dictamen['pregunta'])
    return dictamen


#: Tareas que necesitan la fuente del espacio (RED, CARGA y EQUIPOS, una .mdb o un VNR-GIS).
_NECESITAN_FUENTE = ('cargar_fuente', 'convertir', 'unir', 'convertir_sistema', 'sistema_completo', 'convertir_set',
                     'set_completo', 'alimentadores_completo', 'proyecto_entero')


#: 026:RF-14: la confianza con que el subtipo que propone el clasificador entra en el plan sin que la orden lo diga.
SUBTIPO_SEGURO = 0.9


def _asistente_requisitos(ws: Workspace, plan, extras: dict) -> None:
    """Lo que la tarea necesita del espacio, comprobado con la misma validación de la web
    antes de ofrecer confirmar (026:RF-6).

    «carga la fuente» en un espacio sin entradas se ofrecía para confirmar y fallaba después
    en la ruta con «Faltan entradas: RED…» (2026-10-24): lo que falta se dice en el plan. Con
    las entradas puestas y la fuente sin cargar, convertir empieza por cargarla.
    """
    from ...aplicacion.asistente.tareas import sin_citas
    from .asistente_operacion import requisitos

    requisitos(sys.modules[__name__], ws, plan, extras)                        # 070:RF-2 a RF-15
    if plan.tarea == 'informe_factibilidad' and all(plan.datos.get(k) for k in ('proyecto', 'alimentadores', 'sed')):
        # 067:RF-34: lo mismo que la ruta comprueba antes de encolar, antes de ofrecer confirmar.
        try:
            carga_del_informe(ws, plan.datos['proyecto'], plan.datos['alimentadores'][0], plan.datos['sed'])
        except UserError as exc:
            # 070:RF-11: el mensaje decía «paso 3», que el asistente no enseña.
            plan.faltan.append(f'{sin_citas(str(exc))} Conéctela antes con la orden de una carga nueva sola.')  # 070:RF-51
    if plan.tarea not in _NECESITAN_FUENTE or (plan.tarea != 'cargar_fuente' and ws.dataset is not None):
        return
    try:
        check_ready(ws)
    except UserError as exc:
        plan.faltan.append(f'las entradas del espacio. {sin_citas(str(exc))} Súbalas en «Entradas» (RED, CARGA y EQUIPOS, '
                           'una base .mdb o un paquete VNR-GIS) y repita la orden; para un proyecto ya '
                           'importado, use la fuente de su vínculo en «Cargas en DIgSILENT».')
        return
    if plan.tarea in ('convertir', 'unir', 'convertir_sistema', 'convertir_set'):
        extras['cargar_antes'] = True
        # 047:RF-2: el vínculo pendiente se satisface al leer las entradas antes de
        # convertir; sin entradas válidas se conserva el bloqueo anterior.
        plan.faltan[:] = [f for f in plan.faltan if not f.startswith(
            ('contexto vinculado de alimentadores:', 'contexto vinculado de sistema:', 'contexto vinculado de set:'))]
        plan.razonamiento.append('La fuente del espacio no está cargada: primero se carga, con sus entradas.')


def _asistente_extras(ws: Workspace, plan, trabajos: list[dict]) -> dict:
    """Lo que la web sabe y la orden no dice: la última máxima y el formulario guardado del informe."""
    extras: dict[str, Any] = {}
    maximas = [j for j in trabajos if j.get('kind') == 'demanda_cabecera' and j.get('status') == 'done']
    if maximas:
        extras['ultima_maxima'] = maximas[-1]
    if plan.tarea in ('informe_estudio', 'informe_factibilidad') and plan.datos.get('proyecto'):
        tipo = 'estudio' if plan.tarea == 'informe_estudio' else 'factibilidad'
        extras['formulario'] = ((ws.informes.get('formularios') or {}).get(plan.datos['proyecto']) or {}).get(tipo)
    return extras


def _asistente_guardar_plan(ws: Workspace, plan, extras: dict, gobierno) -> None:
    """El plan, vivo y, si escribe y está completo, en disco (067:RF-12)."""
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados
    from ...aplicacion.asistente.tareas import requiere_confirmacion

    # 086:RF-24: lo que usa la licencia también espera, y como lo que escribe sobrevive a un reinicio.
    if (plan.escribe or requiere_confirmacion(plan.tarea)) and plan.listo:
        PlanesGuardados(ws.root).guardar(plan, extras, gobierno)
    with _ASISTENTE_CERROJO:
        _ASISTENTE_PLANES.setdefault(ws.id, {})[plan.id] = {'plan': plan, 'extras': extras, 'gobierno': gobierno}


def _asistente_restaurar_plan(ws: Workspace, plan_id: str) -> dict | None:
    """El plan guardado tras un reinicio, con su sello y sin confirmación (067:RF-13 a RF-16)."""
    from ...aplicacion.asistente.equipo import GobiernoEquipo, PermisoDenegado
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados, plan_de

    doc = PlanesGuardados(ws.root).leer(plan_id)
    if doc is None:
        return None
    plan = plan_de(doc)
    try:
        gobierno = GobiernoEquipo.restaurar(ws, plan, extras=doc['extras'], sello=doc['sello'])
    except PermisoDenegado:
        return None
    with _ASISTENTE_CERROJO:
        return _ASISTENTE_PLANES.setdefault(ws.id, {}).setdefault(
            plan_id, {'plan': plan, 'extras': doc['extras'], 'gobierno': gobierno})


def asistente_plan(ws: Workspace, plan_id: str) -> dict:
    with _ASISTENTE_CERROJO:
        guardado = (_ASISTENTE_PLANES.get(ws.id) or {}).get(plan_id)
    if guardado is None:
        guardado = _asistente_restaurar_plan(ws, plan_id)
    if guardado is None:
        raise UserError('El plan ya no existe: vuelva a escribir la orden.')
    return guardado


def asistente_planes_guardados(ws: Workspace) -> dict:
    """Los planes que esperan al operador, también tras un reinicio; solo se leen (067:RF-13, RF-19)."""
    from ...aplicacion.asistente.equipo import PermisoDenegado
    from ...aplicacion.asistente.ejecutor import describir
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados

    filas = []
    guardados = PlanesGuardados(ws.root)
    documentos = guardados.listar()
    for doc in documentos:
        identificador = doc['plan']['id']
        try:
            guardado = asistente_plan(ws, identificador)
        except UserError:
            continue
        if guardado.get('en_curso') or guardado.get('terminado'):
            continue
        plan, gobierno = guardado['plan'], guardado['gobierno']
        try:
            gobierno._validar_contexto()
            vigente, motivo = True, ''
        except PermisoDenegado as exc:
            vigente, motivo = False, str(exc)
        # 067:RF-16: quien estaba ejecutándolo ya no existe; pudo quedar a medias.
        estado = 'interrumpido' if doc.get('estado') == 'ejecutando' else doc.get('estado')
        filas.append({**plan.publico(), 'pasos': describir(plan.tarea, plan.datos, guardado['extras']),
                      'equipo': gobierno.publico(),
                      'guardado': {'estado': estado, 'vigente': vigente, 'motivo': motivo, 'fecha': doc.get('fecha'),
                                   'ultimo_error': doc.get('ultimo_error') or ''}})
    return {'planes': filas, 'ilegibles': len(guardados.identificadores()) - len(documentos)}


def _ejemplo_de(texto: str, tarea: str, datos: dict) -> dict:
    """La orden como ejemplo de entrenamiento: cada dato con su posición en el texto (026:RF-19)."""
    from ...aplicacion.asistente.sinteticos import normalizar
    from ...aplicacion.asistente.tareas import TAREAS

    t = normalizar(texto)
    trozos = []
    for d in TAREAS[tarea].datos:
        valor = datos.get(d.nombre)
        for v in (valor if isinstance(valor, list) else [valor]):
            if v in (None, '') or not isinstance(v, (str, int)):
                continue
            i = t.find(normalizar(str(v)))
            if i >= 0 and not any(a < i + len(str(v)) and i < b for a, b, _ in trozos):
                trozos.append((i, i + len(str(v)), d.tipo))
    return {'texto': texto, 'tarea': tarea, 'datos': sorted(trozos)}


def asistente_confirmado_por_operador(ws: Workspace, plan_id: str) -> dict:
    """070:RF-90: el clic del operador en la ruta de confirmación, de un solo uso, para la próxima ejecución del plan.

    Hasta el 2026-11-19 el servicio confirmaba solo cualquier plan que le llegara (``gobierno.confirmar``), y la única
    barrera de lo que escribe era la condición de la ruta de la orden: otra vía que llamara al servicio escribía sin clic."""
    guardado = asistente_plan(ws, plan_id)
    guardado['confirmado_por_operador'] = True
    return guardado


def _asistente_exigir_clic(guardado: dict) -> None:
    """070:RF-90: lo que espera al operador no se ejecuta sin su clic, diga lo que diga el intérprete; el clic se gasta."""
    if guardado['plan'].espera_confirmacion and not guardado.pop('confirmado_por_operador', False):
        raise UserError('Este plan espera la confirmación del operador en la web: sin su clic no se escribe, envía ni '
                        'publica nada.')


def asistente_ejecutar(ws: Workspace, ctx: JobContext, plan_id: str, base: str, http: Any = None,
                      revisor: Any = None) -> dict:
    """El plan confirmado, con su estado en disco: un corte a mitad se dirá como interrumpido, nunca se
    reanuda solo (067:RF-14, RF-16), y lo terminado no se repite (067:RF-17, RF-18)."""
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados

    guardado = asistente_plan(ws, plan_id)
    if guardado.get('terminado'):
        raise UserError('Este plan ya se ejecutó: escriba la orden de nuevo si quiere repetirlo.')
    _asistente_exigir_clic(guardado)                                          # 070:RF-90
    disco = PlanesGuardados(ws.root)
    guardado['en_curso'] = True
    disco.marcar(plan_id, 'ejecutando')
    try:
        resultado = _asistente_ejecutar_plan(ws, ctx, guardado, base, http, revisor)
    except Exception as exc:
        guardado['en_curso'] = False
        guardado['gobierno'].confirmado = False
        disco.marcar(plan_id, 'pendiente', error=str(exc))
        raise
    guardado['en_curso'] = False
    if resultado.get('completo') is False:                      # cancelado: sigue por confirmar
        guardado['gobierno'].confirmado = False
        disco.marcar(plan_id, 'pendiente', error='cancelado por el operador')
    else:
        guardado['terminado'] = True
        disco.borrar(plan_id)
    return resultado


def _asistente_ejecutar_plan(ws: Workspace, ctx: JobContext, guardado: dict, base: str, http: Any,
                             revisor: Any) -> dict:
    """El plan confirmado, por las rutas y trabajos de la web (026:RF-10, RF-12); la orden queda
    como ejemplo confirmado (026:RF-19)."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.ejecutor import ClienteWeb, PasoFallido, ejecutar, entregables, pasos, revisar_tras_error
    from ...aplicacion.asistente.tareas import TAREAS_IDEMPOTENTES

    plan = guardado['plan']
    if not plan.listo:
        raise UserError('El plan no está completo: ' + '; '.join(plan.faltan))
    # La ruta de confirmación (o la autolectura) autoriza este plan del servidor;
    # su fuente y sus datos quedaron sellados cuando se mostró la propuesta.
    gobierno = guardado['gobierno']
    gobierno.confirmar(plan)
    almacen.anotar('ejemplos', {**_ejemplo_de(plan.texto, plan.tarea, plan.datos), 'origen': 'confirmado'})
    almacen.anotar('decisiones', {'plan': plan.id, 'tarea': plan.tarea, 'datos': plan.datos, 'decision': 'confirmada'})
    from ...aplicacion.asistente import senales

    senales.anotar('confirmada', plan=plan.id, texto=plan.texto, tarea=plan.tarea, datos=plan.datos,
                   modelo=plan.interpretado_por)                                    # 027:RF-35
    if plan.modo == 'consulta':
        # 086:RF-24: una consulta que esperaba su clic, como buscar en internet.
        return {'plan': plan.id, 'tarea': plan.tarea, **_asistente_respuesta(ws, plan, [])}
    if plan.modo == 'proceso':
        return gobierno.ejecutar_proceso(lambda: _asistente_proceso(ws, ctx, plan),
                                         cancelado=ctx.cancel.is_set)
    if plan.modo == 'etapas':
        from .asistente_operacion import ejecutar_etapas

        # Sin la acción exterior del gobierno: cada etapa abre la suya, y dos en el mismo espacio se excluyen.
        return {'plan': plan.id, 'tarea': plan.tarea,
                **ejecutar_etapas(sys.modules[__name__], ws, ctx, plan, guardado['extras'], base, http)}
    if http is None:
        import requests

        http = requests.Session()
    cliente = ClienteWeb(http, base.rstrip('/'), ws.id, cancelado=ctx.cancel.is_set, gobierno=gobierno)
    try:
        resultado = ejecutar(pasos(plan.tarea, plan.datos, guardado['extras']), cliente, ctx.log)
    except PasoFallido as exc:
        # 027:RF-20: el error vuelve al modelo y hay un único nuevo intento.
        _modelo, ollama = _asistente_modelos() if revisor is None else (None, revisor)
        decision = revisar_tras_error(plan.texto, plan.tarea, plan.datos, str(exc), ollama)
        if decision['accion'] == 'reintentar' and plan.tarea not in TAREAS_IDEMPOTENTES:
            # 086:RF-26: pudo quedar hecho a medias, y repetir sus pasos lo aplicaría dos veces.
            decision = {'accion': 'no_repetir',
                        'motivo': 'Esta tarea escribe en el proyecto y no se repite sola: revise qué quedó hecho.'}
        almacen.anotar('reintentos', {'plan': plan.id, 'tarea': plan.tarea, 'error': str(exc), **decision})
        if decision['accion'] != 'reintentar' or ctx.cancel.is_set():
            _asistente_fallo(plan, str(exc), decision['motivo'])
            raise UserError(f"El asistente paró: {exc}. {decision['motivo']}") from exc
        ctx.log(f"Asistente: «{exc}»; {decision['motivo']}: un nuevo intento (027:RF-20)")
        try:
            resultado = ejecutar(pasos(plan.tarea, plan.datos, guardado['extras']), cliente, ctx.log)
        except PasoFallido as exc2:
            _asistente_fallo(plan, str(exc2), 'falló también en el reintento')
            raise UserError(f'El asistente paró tras su único reintento: {exc2}') from exc2
        resultado['reintento'] = {'error': str(exc), **decision}
    if plan.tarea in ('informe_estudio', 'informe_factibilidad'):
        resultado['clasificacion'] = _asistente_clasificar_generado(ws, plan, entregables(resultado.get('resultado')))
    from .asistente_operacion import presentar

    presentar(ws, plan, resultado, guardado['extras'])                         # 070:RF-35, RF-37, RF-80
    ctx.log(f"Asistente: «{plan.tarea}» terminado; {_cuenta(len(resultado.get('entregables') or []), 'entregable', 'entregables')}.")
    return {'plan': plan.id, 'tarea': plan.tarea, **resultado}


def _asistente_fallo(plan, error: str, motivo: str) -> None:
    """La penalización de la acción y la nota para la próxima orden parecida (027:RF-35, RF-37)."""
    from ...aplicacion.asistente import senales

    senales.anotar('fallida', plan=plan.id, texto=plan.texto, tarea=plan.tarea, datos=plan.datos,
                   modelo=plan.interpretado_por, error=error)
    senales.reflexion(plan.texto, plan.tarea, f'la ejecución de «{plan.tarea}» falló: {error[:300]}', motivo)


def asistente_rechazar(ws: Workspace, plan_id: str) -> dict:
    """El operador rechaza el plan: penalización de la interpretación (027:RF-35)."""
    from ...aplicacion.asistente import almacen, senales

    plan = asistente_plan(ws, plan_id)['plan']
    almacen.anotar('decisiones', {'plan': plan.id, 'tarea': plan.tarea, 'decision': 'rechazada'})
    senales.anotar('rechazada', plan=plan.id, texto=plan.texto, tarea=plan.tarea, datos=plan.datos,
                   modelo=plan.interpretado_por)
    with _ASISTENTE_CERROJO:
        _ASISTENTE_PLANES.get(ws.id, {}).pop(plan.id, None)
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados

    PlanesGuardados(ws.root).borrar(plan.id)                               # 067:RF-17
    return {'plan': plan.id, 'rechazado': True}


def asistente_equipo(ws: Workspace) -> dict:
    """065:RF-22/23: permisos y decisiones efectivos, limitados al espacio pedido."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.equipo import inventario_equipo
    from ...aplicacion.asistente.evidencias_web import resumen_del_espacio
    with _ASISTENTE_CERROJO:
        permisos = [g['gobierno'].publico() for g in (_ASISTENTE_PLANES.get(ws.id) or {}).values()]
    try:
        evidencias, error_evidencias = resumen_del_espacio(ws.out_dir), ''         # 067:RF-7
    except (OSError, ValueError, KeyError, TypeError) as exc:
        evidencias, error_evidencias = [], f'evidencia con integridad no acreditada: {exc}'
    return {**inventario_equipo(), 'espacio': ws.id, 'permisos': permisos,
        'evidencias': evidencias, 'error_evidencias': error_evidencias,
        'acciones': [r for r in almacen.leer('equipo_acciones') if
                     (r.get('alcance') or {}).get('espacio') == ws.id][-50:],
        'revisiones': [r for r in almacen.leer('equipo_revisiones') if r.get('espacio') == ws.id][-50:]}


def asistente_revisar_plan(ws: Workspace, ctx: JobContext, plan_id: str, *, max_rondas: int = 2) -> dict:
    """047:RF-5/6/7: revisores locales sobre informes custodiados del mismo contexto.

    El cliente no suministra rutas, restricciones ni texto para autorizarse. Solo
    selecciona un plan guardado; la revisión documental nunca concede ejecución.
    """
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.evidencias_web import evidencias_del_contexto, huella_fuente
    from ...aplicacion.asistente.revision_roles import config_revision, revisar_propuesta, revisor_ollama
    from types import SimpleNamespace

    guardado = asistente_plan(ws, plan_id)
    gobierno, plan = guardado['gobierno'], guardado['plan']
    gobierno._validar_contexto()
    proyecto = plan.datos.get('proyecto')
    contexto = SimpleNamespace(project=proyecto, source_fingerprint=huella_fuente(ws, proyecto))
    try:
        evidencia = evidencias_del_contexto(ws.out_dir, proyecto, contexto.source_fingerprint)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise UserError(f'La evidencia del espacio no acredita su integridad: {exc}') from exc
    propuesta = {'plan': plan.publico(), 'alcance': 'revision_documental_supervisada',
                 'restricciones_deterministas': {'plan_completo': plan.listo,
                                                'contexto_vigente': True}}
    # Sin fuentes del contexto no se carga un modelo para fabricar consenso.
    from ...aplicacion.asistente.ollama import cliente_configurado
    presupuesto = config_revision()
    revisor = revisor_ollama(cliente_configurado(), num_predict=presupuesto['num_predict']) if evidencia else None
    registrar = lambda dato: almacen.anotar('equipo_revisiones', {
        'plan': plan.id, 'espacio': ws.id, 'tipo': 'intervencion', **dato})
    ctx.log('Revisión local: fuentes, física, coste y riesgo; no autoriza ejecución.')
    resultado = revisar_propuesta(propuesta, evidencia, contexto=contexto, revisor=revisor,
        cancelado=ctx.cancel.is_set, max_rondas=max_rondas, registrar=registrar,
        presupuesto_s=presupuesto['presupuesto_s'])
    gobierno._validar_contexto()
    if not evidencia:
        # 067:RF-6: el motivo genérico no decía qué hacer para que la revisión pudiera opinar.
        resultado['motivo'] = (f'Sin evidencia del proyecto {proyecto or "(el plan no nombra ninguno)"} y la fuente '
                               f'{contexto.source_fingerprint or "(sin huella)"}: genere antes un informe o un estudio '
                               'de ese proyecto; quedan custodiados solos.')
    almacen.anotar('equipo_revisiones', {'plan': plan.id, 'espacio': ws.id,
        'tipo': 'resultado', **resultado})
    return {'plan': plan.id, **resultado}


def asistente_custodiar_trabajo(ws: Workspace, trabajo: dict) -> str | None:
    """Lo que un trabajo terminado deja como evidencia (067:RF-1 a RF-4). Un fallo aquí no daña el trabajo,
    que ya terminó bien: se devuelve para el Registro."""
    from ...aplicacion.asistente.evidencias_web import custodiar_trabajo

    try:
        return custodiar_trabajo(ws, trabajo)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return f'«{trabajo.get("title")}» no se custodia como evidencia: {exc}'


def _proyecto_con_libros(ws: Workspace, datos: dict) -> dict:
    """070:RF-6: sin carpeta en la orden, la de los libros del espacio; lista y ejecución ven lo mismo."""
    if datos.get('ruta'):
        return datos
    carpeta = carpeta_de_libros(ws)
    return {**datos, 'ruta': carpeta} if carpeta else datos


def agente_proyecto_lista(ws: Workspace, datos: dict, reiniciar: bool = False, *, etapas: tuple | None = None,
                          control: str = 'agente_proyecto.json', omitir: dict | None = None) -> dict:
    """Las etapas antes del clic; solo lee (067:RF-37, 070:RF-51). Sin ``etapas``, las del proyecto entero hasta los
    módulos (027:RF-72)."""
    from ...aplicacion.asistente.orquestador import ETAPAS_PROYECTO_ENTERO as ETAPAS, lista_de_etapas

    datos = _proyecto_con_libros(ws, datos)
    ruta = ws.out_dir / control
    try:
        guardado = json.loads(ruta.read_text(encoding='utf-8')) if ruta.is_file() else {}
    except (OSError, ValueError) as exc:
        raise UserError(f'El punto de control del proyecto no se puede leer: {exc}') from exc
    lista = lista_de_etapas(datos, guardado if isinstance(guardado, dict) else {}, _agente_identidad(ws), reiniciar=reiniciar,
                            etapas=etapas or ETAPAS, omitir=omitir)
    if etapas is None:
        # 026:RF-48: el camino que propone el asistente va con la lista que ve el operador, sin depender del intérprete.
        from .asistente_operacion import camino_del_proyecto

        lista['camino'] = camino_del_proyecto(ws, lista, datos)
    if (aprendido := _propuesta_aprendida(ws)) is not None:
        lista['aprendido'] = aprendido
    return lista


def _propuesta_aprendida(ws: Workspace) -> dict | None:
    """026:RF-49: lo que el asistente propone porque lo aprendió del operador, solo si está promovido e intacto y su
    contexto (la fuente del espacio y lo último acabado en su diario) es uno de los aprendidos. Nunca ejecuta: se
    confirma como cualquier otra propuesta. Lo que no se puede leer no propone nada; el estado lo dice
    ``asistente_aprendido``."""
    import sqlite3

    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.dataset_entrenamiento import (anterior_del_espacio, leer_acciones_aprendidas,
                                                              propuesta_aprendida)

    try:
        en_uso = leer_acciones_aprendidas(almacen.raiz())['en_uso']
        if not en_uso:
            return None
        modo = str(ws.loaded_source_mode or '').casefold()
        return propuesta_aprendida(en_uso, fuente=modo if modo in {'txt', 'mdb', 'vnr'} else 'sin_fuente',
                                   anterior=anterior_del_espacio(ws.out_dir / 'observacion/operaciones.sqlite3', ws.id))
    except (OSError, ValueError, sqlite3.Error):
        return None


def _acciones_para_la_web(acciones: dict | None) -> dict | None:
    from ...aplicacion.asistente.dataset_entrenamiento import acciones_intactas

    if not acciones:
        return None
    return {'tabla': [[str(x) for x in fila] for fila in acciones.get('tabla') or []],
            'evaluacion': acciones.get('evaluacion'), 'puertas': acciones.get('puertas'),
            'huella': str(acciones.get('huella') or ''), 'promovido': acciones.get('promovido') is True,
            'intacto': acciones_intactas(acciones), 'promovido_por': acciones.get('promovido_por'),
            'promovido_en': acciones.get('promovido_en')}


def asistente_aprendido() -> dict:
    """026:RF-49: el candidato que dejó el dataset, con sus puertas, lo que está en uso y si se puede promover."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.dataset_entrenamiento import acciones_intactas, leer_acciones_aprendidas

    try:
        leido = leer_acciones_aprendidas(almacen.raiz())
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    candidato, en_uso = leido['candidato'], leido['en_uso']
    if not candidato:
        motivo = 'Aún no hay nada aprendido: se mide al construir el dataset.'
    elif not acciones_intactas(candidato):
        motivo = 'Lo aprendido cambió después de medirse: hay que construir el dataset de nuevo.'
    elif not (candidato.get('puertas') or {}).get('superadas'):
        motivo = 'No pasó sus puertas: ' + '; '.join((candidato.get('puertas') or {}).get('fallos') or ['sin evaluar'])
    elif en_uso and en_uso.get('huella') == candidato.get('huella'):
        motivo = 'Ya está en uso.'
    else:
        motivo = ''
    try:
        return {'candidato': _acciones_para_la_web(candidato), 'en_uso': _acciones_para_la_web(en_uso),
                'se_puede_promover': not motivo, 'motivo': motivo}
    except (TypeError, AttributeError) as exc:
        raise UserError(f'Lo aprendido no tiene la forma esperada: {exc}') from exc


def asistente_promover_aprendido(huella: str, confirmado_por: str) -> dict:
    """026:RF-49: promueve el candidato que el operador revisó; falla con su motivo si no se puede."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.dataset_entrenamiento import promover_y_guardar_acciones

    try:
        promover_y_guardar_acciones(almacen.raiz(), huella=huella, confirmado_por=confirmado_por, fecha=almacen.ahora())
    except ValueError as exc:
        raise UserError(f'No se promueve: {exc}.') from exc
    almacen.anotar('decisiones', {'decision': 'acciones_aprendidas_promovidas', 'huella': huella,
                                  'confirmado_por': confirmado_por})
    return asistente_aprendido()


def agente_proyecto_anotar(ws: Workspace, datos: dict, lista: dict) -> None:
    """Qué aceptó el operador con su único clic (067:RF-37)."""
    from ...aplicacion.asistente import almacen

    almacen.anotar('decisiones', {'espacio': ws.id, 'decision': 'lista_confirmada', 'tarea': 'proyecto_entero',
                                  'datos': datos, 'etapas_escritura': lista['etapas_escritura'],
                                  'confirmacion': lista['confirmacion']})


def _agente_identidad(ws: Workspace) -> dict:
    return {'workspace_id': ws.id, 'source_fingerprint': ws.loaded_source_fingerprint,
            'source_mode': ws.loaded_source_mode}


def agente_proyecto(ws: Workspace, ctx: JobContext, datos: dict, base: str, http: Any = None,
                    reiniciar: bool = False, *, etapas: tuple | None = None,
                    control: str = 'agente_proyecto.json') -> dict:
    """El proyecto entero desde el espacio, etapa por etapa y con su punto de control
    (027:RF-43, RF-44): retoma donde se cortó, sin repetir lo hecho."""
    import sys

    from ...aplicacion.asistente.ejecutor import ClienteWeb, PasoFallido
    from ...aplicacion.asistente.orquestador import ETAPAS_PROYECTO_ENTERO as ETAPAS, ejecutar_proyecto
    from ...aplicacion.asistente.observacion import preparar_control

    datos = _proyecto_con_libros(ws, datos)
    ruta = ws.out_dir / control
    def identidad():
        return {**_agente_identidad(ws),'solicitud':dict(datos)}
    try:
        punto=preparar_control(ruta,identidad(),reiniciar=reiniciar)
    except (OSError,ValueError) as exc:
        raise UserError(str(exc)) from exc
    punto.identidad_actual=identidad
    if http is None:
        import requests

        http = requests.Session()

    def proceso(tarea: str, d: dict) -> dict:
        if tarea == 'recalibrar':
            # 070:RF-26: la ruta da 409 con el carril del asistente ocupado, y aquí lo ocupa este mismo trabajo.
            return recalibrar_sistema(ws, ctx, d['proyecto'], d['periodo'], demanda_dir=d.get('ruta'))
        cmd = [sys.executable, str(_script('sistema_web.py')), '--espacio', ws.id, '--zonal', d['sistema'],
               '--periodo', d['periodo'], '--url', base.rstrip('/')]
        if d.get('ruta'):
            cmd += ['--demanda-dir', d['ruta']]
        rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
        if rc != 0:
            raise UserError(f'El sistema {d["sistema"]} no se pudo llevar hasta el final (código {rc}).')
        return {'codigo': rc}

    cliente = ClienteWeb(http, base.rstrip('/'), ws.id, cancelado=ctx.cancel.is_set)
    def gobierno_etapa(tarea, datos_etapa, extras):
        from ...aplicacion.asistente.equipo import GobiernoEquipo
        from ...aplicacion.asistente.plan import Plan
        from ...aplicacion.asistente.tareas import TAREAS
        definicion = TAREAS[tarea]
        plan = Plan(uuid.uuid4().hex[:12], 'Etapa autorizada del proyecto supervisado', tarea,
                    definicion.escribe, definicion.modo, datos=dict(datos_etapa))
        gobierno = GobiernoEquipo.desde_plan(ws, plan, extras=extras)
        # 026:RF-47: la etapa que escribe un entregable también lleva el dictamen del equipo; con «riesgo», no escribe.
        _asistente_dictamen(ws, plan, gobierno)
        # El operador aceptó esta etapa en la lista única que vio antes del clic (067:RF-37, RF-40).
        gobierno.confirmar(plan)
        gobierno.validar_cliente(cliente)
        return gobierno
    try:
        return ejecutar_proyecto(datos, cliente=cliente, control=punto, proceso=proceso, etapas=etapas or ETAPAS,
                                 log=ctx.log,avance=ctx.progress, gobierno_etapa=gobierno_etapa)
    except (PasoFallido, ValueError, RuntimeError) as exc:
        raise UserError(f'El agente paró; la próxima vez retoma desde aquí: {exc}') from exc


def _entorno_del_trabajo(ctx: JobContext) -> dict[str, str]:
    """El entorno de un proceso que llama a la web: lleva el trabajo que lo lanzó, para que no
    se espere a sí mismo (028:RF-21)."""
    import os

    return {**os.environ, 'CSG_TRABAJO_PROPIO': ctx.job.id}


def alimentadores_del_analisis(pares: list[tuple[str, str]]) -> list[str]:
    """Los alimentadores de una búsqueda; los medidores de una central no son otro alimentador (022:RF-88)."""
    return list(dict.fromkeys(a for a, _m in pares if a and not a.lower().startswith('central ')))


def comprobar_analisis_por_alimentadores(alimentadores: list[str]) -> None:
    """070:RF-57: el análisis por alimentadores es de 1 a 3; con más, no se calcula una «coincidente» engañosa."""
    from ...aplicacion.demanda_medida import MAX_ALIMENTADORES_ANALISIS

    if len(alimentadores) > MAX_ALIMENTADORES_ANALISIS:
        raise UserError(f'El análisis por alimentadores es de 1 a {MAX_ALIMENTADORES_ANALISIS}; son {len(alimentadores)}: '
                        'use el análisis por SET o por sistema eléctrico.')


def es_proyecto_de_transmision(project: str) -> bool:
    """070:RF-61: el del perfil; sin perfil no se supone ninguno (P13)."""
    from ...adaptadores.informes import ConfigInforme, InformeError
    from ...dominio.perfil_empresa import PerfilError, datos_perfil

    try:
        proyecto = ConfigInforme.de_perfil(datos_perfil(), raiz_local(project_root())).proyecto_transmision
    except (InformeError, PerfilError):
        return False
    return bool(proyecto) and proyecto.strip() == (project or '').strip()


def comprobar_que_se_calibra(project: str) -> None:
    if es_proyecto_de_transmision(project):
        raise UserError(f'{project} es el proyecto de transmisión: no se calibra; sirve para la cargabilidad '
                        'del transformador de la SET.')


def _set_del_grupo(ws: Workspace, grupo: str) -> tuple[str, str] | None:
    """La zonal y la SET de un grupo convertido como SET sola (022:RF-82), o ``None``.

    Por la estructura y no por el nombre: un zonal puede llevar «_» y el nombre solo no dice dónde acaba.
    """
    from ...dominio.estructura import clave

    try:
        e = estructura_del_espacio(ws)
    except UserError:
        return None
    if e is None:
        return None
    for codigo, fila in e.sets.items():
        if nombre_seguro(f'SISTEMA_{fila.zonal}_{clave(codigo)}', maximo=60).upper() == grupo:
            return fila.zonal, codigo
    return None


def carpeta_de_libros(ws: Workspace) -> str | None:
    """La carpeta común de los libros de demanda del espacio, o ``None`` si no tiene (028:RF-23, 070:RF-6)."""
    import os

    rutas = [str(Path(v['path']) if Path(v['path']).is_dir() else Path(v['path']).parent)
             for v in (ws.demanda or {}).values() if isinstance(v, dict) and v.get('path')]
    if not rutas:
        return None
    try:
        return os.path.commonpath(rutas)
    except ValueError:
        return rutas[0]


def recalibrar_datos(ws: Workspace, project: str) -> dict:
    """El sistema eléctrico del proyecto, o sus alimentadores si es de uno o de varios unidos, y
    la carpeta de los libros del espacio (028:RF-22 a RF-24)."""
    import re

    comprobar_que_se_calibra(project)                                          # 070:RF-61
    m = re.search(r'SISTEMA_([A-Za-z0-9]+)$', (project or '').strip())
    grupo = next((n for n, p in (ws.pf_projects or {}).items() if p == (project or '').strip()), None)
    if grupo is not None:
        # La selección registrada prevalece sobre un nombre que contenga SISTEMA_.
        m = (re.search(r'SISTEMA_([A-Za-z0-9]+)$', grupo)
             if (ws.groups.get(grupo) or {}).get('tipo') == 'sistema' else None)
    if not m and grupo is None:
        raise UserError(f'«{project}» no es el proyecto de un sistema eléctrico ni de alimentadores '
                        'convertidos en este espacio: conviértalos e impórtelos antes.')
    carpeta = carpeta_de_libros(ws)
    if carpeta is None:
        raise UserError('El espacio no tiene libros de demanda: asígnelos en «2.1».')
    # 070:RF-59: ``SISTEMA_<zonal>_<set>`` no casaba arriba y el proyecto de una SET se calibraba como alimentadores
    # sueltos, sin su máxima de barra.
    de_set = _set_del_grupo(ws, grupo) if grupo is not None and (ws.groups.get(grupo) or {}).get('tipo') == 'sistema' else None
    # 028:RF-40: los alimentadores del sistema, para elegir cuáles se recalibran (Pisco, 2026-11-05: solo AL299 y PA297).
    del_sistema = ({'del_sistema': list((ws.groups.get(grupo) or {}).get('feeders') or [])}
                   if grupo is not None and (ws.groups.get(grupo) or {}).get('feeders') else {})
    if de_set is not None:
        return {'zonal': de_set[0], 'set': de_set[1], 'demanda_dir': carpeta, **del_sistema}
    if m:
        return {'zonal': m.group(1).capitalize(), 'demanda_dir': carpeta, **del_sistema}
    alimentadores = list((ws.groups.get(grupo) or {}).get('feeders') or [grupo])
    return {'zonal': '', 'grupo': grupo, 'alimentadores': alimentadores, 'demanda_dir': carpeta}


def comprobar_solo_del_sistema(base: dict, solo: list[str] | None) -> list[str]:
    """028:RF-40, RF-42: los elegidos, en mayúsculas y sin repetir; uno que no es del sistema se dice antes de empezar."""
    elegidos = list(dict.fromkeys(str(a).strip().upper() for a in solo or [] if str(a).strip()))
    if not elegidos:
        return []
    if base.get('alimentadores'):
        raise UserError('Elegir alimentadores es para el proyecto de un sistema eléctrico; este ya se recalibra con los '
                        'suyos.')
    del_sistema = {a.upper() for a in base.get('del_sistema') or []}
    fuera = [a for a in elegidos if a not in del_sistema]
    if fuera:
        raise UserError(f"{', '.join(fuera)} no {'es' if len(fuera) == 1 else 'son'} del sistema del proyecto: "
                        'no se recalibra.')
    return elegidos


def _verdad_del_sistema(ruta: Path, rc: int) -> dict:
    """La lista de lo que ``tools/sistema_web.py`` no dejó calibrado (081:RF-21); un código 1 nunca es «done»."""
    if rc == 0:
        return {'estado_trabajo': 'done', 'pendientes': []}
    try:
        leido = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        leido = {}
    estado = leido.get('estado_trabajo')
    return {'estado_trabajo': estado if estado in ('parcial', 'no_converge') else 'parcial',
            'pendientes': leido.get('pendientes') or []}


def recalibrar_sistema(ws: Workspace, ctx: JobContext, project: str, periodo: str, *,
                       zonal: str | None = None, demanda_dir: str | None = None,
                       transformadores: bool = False,
                       criterio_fijas: str | None = None,
                       solo: list[str] | None = None,
                       maximo_mes: list[str] | None = None,
                       a_su_maxima: list[str] | None = None) -> dict:
    """Recalibra «Sin proyecto» del sistema sobre el proyecto ya importado: escaneo, máxima del
    periodo y calibración, sin reconvertir (028:RF-16, RF-21). Es ``tools/sistema_web.py`` sin
    ``--reconvertir``, el mismo recorrido del operador. ``solo``: los alimentadores del sistema
    que se recalibran; los demás conservan su última calibración (028:RF-40, RF-41)."""
    import sys

    base = recalibrar_datos(ws, project)
    solo = comprobar_solo_del_sistema(base, solo)
    zonal = '' if base.get('alimentadores') else ((zonal or '').strip() or base['zonal'])
    demanda_dir = (demanda_dir or '').strip() or base['demanda_dir']
    cmd = [sys.executable, str(_script('sistema_web.py')), '--espacio', ws.id,
           '--periodo', periodo, '--demanda-dir', demanda_dir]
    if zonal:
        cmd += ['--zonal', zonal]
        if base.get('set'):
            cmd += ['--set', base['set']]                                      # 070:RF-59
    else:
        # 028:RF-24: el proyecto de uno o de varios alimentadores unidos, por su grupo.
        zonal = ' + '.join(base['alimentadores'])
        cmd += ['--red', *base['alimentadores'], '--grupo', base['grupo']]
    if solo:
        # 028:RF-41: el instante sigue siendo el del sistema (``--zonal``); solo se escriben estos.
        cmd += ['--alimentadores', *solo]
    ctx.log(f'Recalibrar {zonal} ({project}) con {periodo}, libros de {demanda_dir}'
            + (f"; solo {', '.join(solo)}" if solo else '') + ' (028:RF-21).')
    if transformadores:
        cmd.append('--transformadores')
    cmd += ['--criterio-fijas', _criterio_fijas(criterio_fijas)]                # 039:RF-1
    marcados = list(dict.fromkeys(str(a).strip().upper() for a in maximo_mes or [] if str(a).strip()))
    if marcados:
        cmd += ['--maximo-mes', *marcados]                                      # 039:RF-8
    if a_su_maxima is not None:
        # 039:RF-16, RF-17: la selección de la tabla; sin ella, el guion usa la guardada en el espacio.
        cmd += ['--a-su-maxima', *dict.fromkeys(str(c).strip() for c in a_su_maxima if str(c).strip())]
    resumen = ws.out_dir / f'recalibrar_resumen_{ctx.job.id}.json'
    cmd += ['--resumen-json', str(resumen)]                                     # 081:RF-21
    rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
    if rc not in (0, 1):
        raise UserError(f'La recalibración de {zonal} no llegó al final (código {rc}): vea el Registro.')
    return {'project': project, 'zonal': zonal, 'periodo': periodo, 'codigo': rc,
            'texto': 'recalibrado y válido' if rc == 0 else 'recalibrado con fallos: vea el Registro',
            **_verdad_del_sistema(resumen, rc)}


def _asistente_proceso(ws: Workspace, ctx: JobContext, plan) -> dict:
    """Las tareas que son herramientas de tools/ (sistema completo, reentrenar el asistente)."""
    import sys

    if plan.tarea == 'entrenar_asistente':
        return asistente_entrenar(ws, ctx)
    if plan.tarea == 'benchmark_anonimo':
        return _asistente_benchmark(ws, ctx, plan)
    if plan.tarea == 'recalibrar':
        # 070:RF-26: la ruta da 409 con el carril del asistente ocupado, y aquí lo ocupa este mismo trabajo.
        return {'plan': plan.id, 'tarea': plan.tarea,
                **recalibrar_sistema(ws, ctx, plan.datos['proyecto'], plan.datos['periodo'], demanda_dir=plan.datos.get('ruta'))}
    from .asistente_operacion import alcance_de_sistema_web

    alcance, nombre = alcance_de_sistema_web(sys.modules[__name__], ws, plan)  # 070:RF-20, RF-21
    cmd = [sys.executable, str(_script('sistema_web.py')), '--espacio', ws.id, *alcance,
           '--periodo', plan.datos['periodo']]
    if plan.datos.get('ruta'):
        cmd += ['--demanda-dir', plan.datos['ruta']]
    resumen = ws.out_dir / f'sistema_resumen_{ctx.job.id}.json'
    cmd += ['--resumen-json', str(resumen)]                                     # 081:RF-21
    rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
    if rc not in (0, 1):
        raise UserError(f'{nombre} no se pudo llevar hasta el final (código {rc}).')
    return {'plan': plan.id, 'tarea': plan.tarea, 'codigo': rc,
            'texto': 'calibrado y válido' if rc == 0 else 'calibrado con fallos: vea el registro',
            **_verdad_del_sistema(resumen, rc)}


def _asistente_benchmark(ws: Workspace, ctx: JobContext, plan) -> dict:
    """070:RF-79, 112:RF-1 a RF-5: el benchmark de la fuente TXT cargada, con su herramienta y en esta máquina."""
    import sys

    destino = ws.out_dir / 'benchmarks' / f'benchmark_{ctx.job.id}'
    cmd = [sys.executable, str(_script('benchmark_anonimo.py')), '--red', ws.input_path('red'),
           '--carga', ws.input_path('loads'), '--equipo', ws.input_path('equipment'), '--destino', str(destino)]
    rc = ctx.run_process(cmd, cwd=str(project_root()), env=_entorno_del_trabajo(ctx))
    if rc == 2:
        raise UserError('No se emite el benchmark: el estudio no se reproduce o el control de reidentificación '
                        'encontró una fuga; el registro del trabajo dice cuál.')
    if rc != 0:
        raise UserError(f'El benchmark no se pudo generar (código {rc}).')
    return {'plan': plan.id, 'tarea': plan.tarea, 'codigo': 0, 'destino': str(destino),
            'texto': f'Benchmark emitido en {destino.name}, de uso local; la semilla de los seudónimos se queda en '
                     'este equipo.'}


def _asistente_clasificar_generado(ws: Workspace, plan, nombres: list[str]) -> dict | None:
    """El informe recién escrito, clasificado y guardado como ejemplo (026:RF-14)."""
    from ...aplicacion.asistente import clasificador

    docx = next((ws.out_dir / n for n in nombres if n.endswith('.docx') and (ws.out_dir / n).is_file()), None)
    if docx is None:
        return None
    texto = clasificador.texto_de_docx(docx)
    if not texto:
        return None
    tipo = 'estudio' if plan.tarea == 'informe_estudio' else 'factibilidad'
    c = _asistente_clasificador()
    r = c.clasificar(texto) if c is not None else None
    subtipo = plan.datos.get('subtipo') or (r or {}).get('subtipo')
    if subtipo:
        clasificador.registrar(texto, tipo, subtipo, 'generado')
    return {'tipo': tipo, 'subtipo': subtipo, 'clasificador': r}


def _asistente_plan_desde(ws: Workspace, texto: str, tarea: str, datos: Mapping[str, Any], origen: str, motivo: str):
    """Un plan nuevo con la tarea y los datos dados, resuelto con el vocabulario y el sello de ahora: la corrección del
    operador (026:RF-15) y la repetición de un trabajo que falló (026:RF-43)."""
    from ...aplicacion.asistente.interprete import Interpretacion
    from ...aplicacion.asistente.plan import resolver
    from ...aplicacion.asistente.tareas import TAREAS

    por_tipo: dict[str, list[dict]] = {}
    for d in TAREAS[tarea].datos:
        v = datos.get(d.nombre)
        for x in (v if isinstance(v, list) else [v]):
            if x not in (None, ''):
                por_tipo.setdefault(d.tipo, []).append({'valor': str(x), 'confianza': 1.0})
    interp = Interpretacion(texto, tarea, 1.0, origen, por_tipo, [], [motivo])
    plan = resolver(interp, asistente_vocabulario(ws), grupos=asistente_grupos(ws))
    _asistente_con_modelo_provisional(plan)
    return plan


def asistente_plan_repetido(ws: Workspace, plan):
    """026:RF-43: «repite el último trabajo que falló»: el último plan del asistente en este espacio que falló (no el
    cancelado por el operador) vuelve como un plan NUEVO con su misma tarea y sus mismos datos, con el sello de ahora y
    su confirmación de siempre; nunca se relanza el trabajo viejo a ciegas. Sin ninguno, la orden lo dice."""
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados, plan_de
    from ...aplicacion.asistente.tareas import TAREAS

    fallidos = [d for d in PlanesGuardados(ws.root).listar()
                if d.get('ultimo_error') and d.get('ultimo_error') != 'cancelado por el operador']
    if not fallidos:
        plan.tarea = None
        plan.faltan.append('no hay ningún trabajo del asistente que haya fallado en este espacio')
        return plan
    doc = fallidos[-1]                                         # el último en fallar (por la hora de su fichero)
    previo = plan_de(doc)
    if previo.tarea not in TAREAS:
        plan.tarea = None
        plan.faltan.append(f'el trabajo que falló era «{previo.tarea}», que esta versión ya no tiene')
        return plan
    nuevo = _asistente_plan_desde(ws, previo.texto, previo.tarea, previo.datos, 'repeticion',
                                  f"repite «{previo.texto}», que falló: {str(doc['ultimo_error'])[:200]}")
    if previo.datos.get('subtipo') and not nuevo.datos.get('subtipo'):
        nuevo.datos['subtipo'] = previo.datos['subtipo']
    return nuevo


def asistente_corregir(ws: Workspace, plan_id: str, *, tarea: str | None = None, datos: dict | None = None,
                       tipo_informe: str | None = None, subtipo: str | None = None) -> dict:
    """La corrección del operador: un plan nuevo y un ejemplo corregido para aprender (026:RF-15, RF-19)."""
    from ...aplicacion.asistente import almacen
    from ...aplicacion.asistente.tareas import TAREAS

    guardado = asistente_plan(ws, plan_id)
    previo = guardado['plan']
    tarea = tarea or previo.tarea
    if tarea not in TAREAS:
        raise UserError(f'Tarea desconocida: {tarea}.')
    datos = {**previo.datos, **(datos or {})}
    plan = _asistente_plan_desde(ws, previo.texto, tarea, datos, 'operador', 'corrección del operador')
    if subtipo:
        plan.datos['subtipo'] = subtipo
    almacen.anotar('ejemplos', {**_ejemplo_de(previo.texto, tarea, plan.datos), 'origen': 'corregido'})
    almacen.anotar('decisiones', {'plan': previo.id, 'nuevo': plan.id, 'decision': 'corregida', 'tarea_antes':
                                  previo.tarea, 'tarea': tarea})
    # 027:RF-35 a RF-37: penalización de lo que entendió el modelo, par de preferencia y nota.
    from ...aplicacion.asistente import senales

    senales.anotar('corregida', plan=previo.id, texto=previo.texto, tarea=previo.tarea, datos=previo.datos,
                   modelo=previo.interpretado_por)
    senales.par_de_preferencia(previo.texto, {'tarea': previo.tarea, 'datos': previo.datos},
                               {'tarea': tarea, 'datos': plan.datos})
    senales.reflexion(previo.texto, tarea, f'se entendió «{previo.tarea}» y el operador la corrigió',
                      f'la tarea es «{tarea}»')
    try:
        # 027:RF-73: la conversación recuerda lo corregido, no lo que se entendió.
        senales.MemoriaConversacion(ws.root).corregir(plan=previo.id, nuevo=plan.id, tarea=tarea, datos=plan.datos)
    except OSError as e:
        almacen.anotar('avisos', {'espacio': ws.id, 'plan': plan.id, 'memoria_no_guardada': str(e)[:300]})
    if subtipo or tipo_informe:
        from ...aplicacion.asistente import clasificador

        tipo = tipo_informe or ('factibilidad' if tarea == 'informe_factibilidad' else 'estudio')
        clasificador.registrar(previo.texto, tipo, subtipo or plan.datos.get('subtipo') or '', 'corregido')
    extras = dict(guardado['extras']) if tarea == previo.tarea else {}
    _asistente_requisitos(ws, plan, extras)
    from ...aplicacion.asistente.equipo import GobiernoEquipo
    from ...aplicacion.asistente.planes_guardados import PlanesGuardados
    gobierno = GobiernoEquipo.desde_plan(ws, plan, extras=extras)
    _asistente_guardar_plan(ws, plan, extras, gobierno)
    with _ASISTENTE_CERROJO:
        # La corrección revoca el permiso de la propuesta previa.
        _ASISTENTE_PLANES.get(ws.id, {}).pop(previo.id, None)
    PlanesGuardados(ws.root).borrar(previo.id)
    return {'plan': {**plan.publico(), 'equipo': gobierno.publico()}}


def asistente_pregunta(texto: str, *, espacio: str | None = None, plan: str | None = None) -> dict:
    """Cómo funciona el conversor, con cita de ficheros, funciones y RF (026:RF-17, RF-18), y los
    métodos con que se halló en el propio texto, que es lo que ve el operador (047:RF-26). Lee por el
    gobierno del equipo, como operador, lo que la pregunta nombra o el LLM pide (077:RF-26, RF-33)."""
    from ...aplicacion.asistente import indice, reranker
    from ...aplicacion.asistente.equipo import LecturaGobernada
    from ...aplicacion.asistente.lectura_proyecto import RESTRINGIDA, politica_local
    from ...aplicacion.asistente.ollama import cliente_configurado, destino_llm
    from ...aplicacion.asistente.tareas import sin_citas
    from ...adaptadores.documentos_solicitud import texto_pdf
    from .asistente_consultas import anotar_lecturas
    from ...aplicacion.trabajadores_ml import turno_gpu

    ollama = cliente_configurado()
    if ollama.modelos() is None:
        ollama = None
    repo = project_root()
    servir = reranker.servicio()                                         # 077:RF-47, RF-48
    politica = servir['politica']
    es_local, aviso = destino_llm()                                      # 077:RF-51, RF-57, RF-58
    lector = LecturaGobernada(repo, rol='operador', plan=plan, espacio=espacio,
                              politica=politica_local(texto_pdf) if es_local else RESTRINGIDA, aviso=aviso)
    reordenador = reranker.reordenador_de(politica, lambda: turno_gpu('reranker'))
    r = indice.responder(indice.cargar_o_construir(repo, servir['corpus']), texto, ollama, repo=repo,
                         reordenador=reordenador, usar_vectores=politica['hibrido'],
                         abstencion=servir['abstencion'],                 # 047:RF-31 a RF-33
                         lector=lector)
    anotar_lecturas(r['citas'])                                          # 077:RF-59
    # 070:RF-51: lo que lee el operador va sin citas ni la línea del motor («BM25 + vectores … reranker apartado: GPU
    # sin turno», auditor, 2026-11-14, F7); esa línea queda en «recuperacion» para el registro (047:RF-26).
    notas = [f'Solo se lee lo público, lectura restringida: {aviso}'] if aviso and not es_local else []
    if 'no es lo vigente' in r['recuperacion']:
        notas.append('Solo hay documentos históricos: no es lo vigente.')                 # 077:RF-8
    respuesta = r['respuesta']
    if r.get('sabe') and r.get('citas') and r.get('redactada_por') is None:
        # 070:RF-51 (18-11, F04 de la e2e de 104-T6): sin modelo que redacte, la respuesta eran los trozos literales de
        # las fuentes («[1] 022-… RF-52: …»), con sus requisitos a la vista. Esos trozos ya van en «Fuentes citadas»,
        # marcados como procedencia: el texto que lee el operador lo dice sin repetirlos.
        respuesta = ('No hay un modelo de lenguaje que redacte la respuesta: estas son las fuentes que lo tratan, por '
                     'orden de pertinencia.')
    return {'texto': '\n\n'.join([sin_citas(respuesta), *notas]), 'citas': r['citas'], 'sabe': r['sabe'],
            'metodos': r['metodos'], 'recuperacion': r['recuperacion'], 'corpus': servir['corpus']}


def asistente_vectores_pendientes() -> bool:
    """¿Hay vectores del índice por calcular y Ollama para hacerlo (047:RF-22)?"""
    from ...aplicacion.asistente import indice, reranker
    from ...aplicacion.asistente.ollama import cliente_configurado

    return indice.vectores_pendientes(project_root(), cliente_configurado(), reranker.servicio()['corpus'])


def asistente_calcular_vectores(ctx: JobContext, ceder) -> dict:
    """Los vectores del índice como trabajo: cancelable y cediendo el carril (047:RF-22, RF-24)."""
    from ...aplicacion.asistente import indice, reranker
    from ...aplicacion.asistente.ollama import cliente_configurado

    r = indice.calcular_vectores(project_root(), cliente_configurado(), cancelar=ctx.check_cancel, ceder=ceder,
                                 progreso=lambda n, total: ctx.progress(n, total, 'Vectores del índice'),
                                 corpus=reranker.servicio()['corpus'])
    ctx.log(f"Vectores del índice: {r['con_vector']} de {r['total']} ({r['estado']}).")
    return r


def asistente_clasificar(texto: str) -> dict:
    """El tipo y el subtipo de estudio de un texto o un pedido (026:RF-14)."""
    c = _asistente_clasificador()
    if c is None:
        return {'texto': 'El clasificador de informes aún no está entrenado: pida «reentrena el asistente».'}
    r = c.clasificar(texto)
    return {'texto': f"{r['tipo']} · {r['subtipo']} ({r['confianza_subtipo']:.0%})", **r}


def asistente_dominios_internet(nuevo: str | None = None, *, confirmado: bool = False) -> dict:
    """026:RF-50: la lista de dominios que el asistente puede leer; con ``nuevo``, el operador añade uno confirmado."""
    from ...aplicacion.asistente import internet

    if nuevo is not None:
        try:
            internet.agregar_dominio(nuevo, confirmado=confirmado)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
    todos = internet.dominios_permitidos()
    return {'base': list(internet.DOMINIOS_BASE), 'del_operador': [d for d in todos if d not in internet.DOMINIOS_BASE],
            'dominios': todos}


def asistente_buscar(ws: Workspace, texto: str) -> dict:
    """GitHub y arXiv con una consulta sin datos de la red (026:RF-29 a RF-31)."""
    from ...aplicacion.asistente.internet import Buscador

    from .asistente_consultas import terminos_devueltos

    from ...aplicacion.asistente.internet import url_de
    from ...dominio import privacidad
    from ...dominio.perfil_empresa import ruta_perfil_activo

    vocab = asistente_vocabulario(ws)
    # 026:RF-50: tampoco salen los nombres del perfil de la empresa (086:RF-29); un perfil ilegible no deja salir nada.
    try:
        perfil = privacidad.terminos_del_perfil(ruta_perfil_activo())
    except privacidad.PerfilIlegible as exc:
        return {'texto': f'No se buscó: {exc}.', 'bloqueada': 'perfil ilegible', 'github': [], 'arxiv': []}
    # 070:RF-46: lo que devolvió la consulta de datos no sale de la máquina, tenga la forma que tenga (P9).
    b = Buscador([*vocab['alimentadores'], *vocab['proyecto'], *vocab['sistema'], *(vocab.get('set') or []),
                  *terminos_devueltos(ws), *perfil])
    if (url := url_de(texto)) is not None:                                    # 026:RF-50: leer una página
        r = b.leer(url, motivo='orden del operador')
        if r['bloqueada'] or r.get('error'):
            return {'texto': f"No se leyó {url}: {r['bloqueada'] or r['error']}.", **r}
        p = r['pagina']
        return {'texto': f"Leída «{p['titulo'] or p['dominio']}» ({p['dominio']}, {p['fecha']}, huella "
                         f"{p['huella'][:12]}). Es un dato citado: el asistente no sigue lo que diga.", **r}
    r = b.buscar(texto, motivo='orden del operador')
    if r['bloqueada']:
        return {'texto': f"No se buscó: la consulta {r['bloqueada']} (P9). Escríbala solo con términos técnicos.",
                **r}
    return {'texto': f"{_cuenta(len(r['github']), 'repositorio', 'repositorios')} y {_cuenta(len(r['arxiv']), 'artículo', 'artículos')}.", **r}


def asistente_proponer_libreria(ws: Workspace, ctx: JobContext, paquete: str, motivo: str) -> dict:
    """Ficha de una librería en una rama aparte, con su suite, para que el operador decida (026:RF-32).

    067:RF-41: la rama queda con su recibo en ``equipo_acciones``; en el instalado no se llega a nada que anotar.
    """
    from ...dominio.edicion import exigir_desarrollo

    exigir_desarrollo()                     # 086:RF-15: antes de consultar PyPI, que en el instalado no llevaría a nada
    with recibo_directo('mejoras.libreria', responsable='operador', decision='peticion_del_operador',
                        espacio=getattr(ws, 'id', None), entradas={'paquete': paquete, 'motivo': motivo}) as evidencia:
        evidencia['salida'] = _proponer_libreria(ws, ctx, paquete, motivo)
    return evidencia['salida']


def _proponer_libreria(ws: Workspace, ctx: JobContext, paquete: str, motivo: str) -> dict:
    from ...aplicacion.asistente import mejoras
    from ...aplicacion.asistente.internet import Buscador

    vocab = asistente_vocabulario(ws)
    b = Buscador([*vocab['alimentadores'], *vocab['proyecto'], *vocab['sistema']])
    r = b.pypi(paquete.strip(), motivo)
    if r['bloqueada'] or not r['resultados']:
        raise UserError(f"No se pudo consultar {paquete}: {r['bloqueada'] or r.get('error') or 'no existe en PyPI'}.")
    ctx.log(f'Asistente: preparando la rama con la propuesta de {paquete}…')
    return mejoras.preparar_rama(project_root(), mejoras.propuesta_de_libreria(r['resultados'][0], motivo),
                                 suite=('-q', '-x', '-p', 'no:cacheprovider', 'tests/test_inventario.py'))


def asistente_decision_mejora(propuesta_id: str, decision: str, comentario: str = '') -> dict:
    """026:RF-28; 067:RF-41: la decisión del operador sobre una mejora, con su recibo."""
    from ...aplicacion.asistente import mejoras

    with recibo_directo('mejoras.decision', responsable='operador', decision='decision_del_operador',
                        entradas={'propuesta': propuesta_id, 'decision': decision}) as evidencia:
        try:
            evidencia['salida'] = mejoras.registrar_decision(propuesta_id, decision, comentario)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
    return evidencia['salida']


def asistente_registro() -> dict:
    """Lo que el asistente hizo y decidió, para auditarlo (026:RF-28, RF-31)."""
    from ...aplicacion.asistente import almacen, mejoras

    from ...aplicacion.asistente import senales

    from ...adaptadores.digital_twin.auditoria import Umbrales

    from ...aplicacion.asistente.aceptacion import estado_aceptacion
    reales = estado_aceptacion()['humanas']['unicas']
    return {'conjunto_real': [{'ordenes': reales, 'hacen_falta': Umbrales().min_ordenes_reales,      # 027:RF-17, RF-19
                               'confirmacion_obligatoria': True}],
            'senales': [{'tarea': k, **v} for k, v in sorted(senales.resumen().items())],   # 027:RF-35
            'preferencias': almacen.leer('preferencias', 50), 'reflexiones': almacen.leer('reflexiones', 50),
            'ordenes': almacen.leer('ordenes', 50), 'decisiones': almacen.leer('decisiones', 50),
            'mejoras': mejoras.historial(), 'internet': almacen.leer('internet', 50),
            'suite': almacen.leer('suite', 10), 'avisos': almacen.leer('avisos', 50),
            'equipo_acciones': almacen.leer('equipo_acciones', 50),
            'equipo_revisiones': almacen.leer('equipo_revisiones', 50)}


def asistente_nuevos() -> tuple[int, int]:
    """Episodios del gemelo y órdenes del operador desde el último reentrenamiento que lanzó la
    vigilancia, contando ficheros y líneas sin abrir los episodios (026:RF-23)."""
    from ...aplicacion.asistente import almacen
    from ...adaptadores.digital_twin.buffer import raiz_buffer

    objetos = raiz_buffer() / 'objetos'
    episodios = sum(1 for _ in objetos.rglob('*.json')) if objetos.is_dir() else 0
    ordenes = len(almacen.leer('ejemplos'))
    antes = almacen.leer_json('vigilancia') or {}
    return episodios - int(antes.get('episodios', episodios)), ordenes - int(antes.get('ordenes', 0))


def asistente_marcar_entrenado(gemelo: bool) -> None:
    """Lo que ya se usó para reentrenar, para no volver a lanzarlo cada minuto."""
    from ...aplicacion.asistente import almacen
    from ...adaptadores.digital_twin.buffer import raiz_buffer

    antes = almacen.leer_json('vigilancia') or {}
    objetos = raiz_buffer() / 'objetos'
    if gemelo:
        antes['episodios'] = sum(1 for _ in objetos.rglob('*.json')) if objetos.is_dir() else 0
    else:
        antes['ordenes'] = len(almacen.leer('ejemplos'))
    almacen.guardar_json('vigilancia', antes)


def asistente_entrenar(ws: Workspace, ctx: JobContext) -> dict:
    """Reentrena el Transformer y el clasificador en otro proceso (026:RF-20), con el vocabulario del espacio.

    067:RF-41: la ruta directa no pasa por el plan; el clic del operador queda con su recibo en ``equipo_acciones``.
    """
    with recibo_directo('asistente_entrenar', responsable='operador', decision='clic_del_operador',
                        espacio=getattr(ws, 'id', None)) as evidencia:
        evidencia['salida'] = _asistente_entrenar(ws, ctx)
    return evidencia['salida']


def _asistente_entrenar(ws: Workspace, ctx: JobContext) -> dict:
    import sys

    from ...aplicacion.asistente import almacen

    vocab = almacen.guardar_json('vocabulario', asistente_vocabulario(ws))
    report = ws.out_dir / f'asistente_entrenamiento_{uuid.uuid4().hex[:8]}.json'
    report.parent.mkdir(parents=True, exist_ok=True)
    rc = ctx.run_process([sys.executable, str(_script('asistente_entrenar.py')), '--vocabulario', str(vocab),
                          '--output-json', str(report), '--integral'], cwd=str(project_root()))
    try:
        resultado = json.loads(report.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise UserError(f'El entrenamiento del asistente terminó con el código {rc} sin informe.') from None
    if rc != 0 or resultado.get('training_completed') is False:
        raise UserError(f"El entrenamiento del asistente falló (código {rc}): "
                        f"{resultado.get('error') or resultado.get('motivo') or 'entrenamiento no completado'}. "
                        f'Informe: {report}')
    # 027:RF-38: con cada reentrenamiento, el umbral de cada tarea con las órdenes reales.
    from ...aplicacion.asistente.senales import calibrar_y_guardar

    resultado['umbrales'] = calibrar_y_guardar() if (resultado.get('ordenes') or {}).get('promovido') is True else {}
    # 067:RF-20, RF-24: «reentrenar» dice qué quedó en uso, y si cambió o no.
    partes = []
    for nombre, clave in (('Órdenes', 'ordenes'), ('Informes', 'informes')):
        r = resultado.get(clave)
        if isinstance(r, dict):
            partes.append(f"{nombre}: {'nuevo modelo en uso ' + str(r.get('version')) if r.get('promovido') else 'sigue el modelo en uso ' + str(r.get('en_uso') or '(ninguno)')}"
                          f"{'' if r.get('promovido') or not (r.get('motivo') or r.get('status')) else ' (' + str(r.get('motivo') or r.get('status')) + ')'}")
    resultado['texto'] = '. '.join(partes)
    if resultado['texto']:
        ctx.log(f"Asistente: {resultado['texto']}")
    if resultado['umbrales']:
        ctx.log(f"Asistente: umbrales por tarea {resultado['umbrales']} (027:RF-38)")
    return resultado


def planeamiento_tipos(anio_presentacion: int | None = None) -> dict:
    """072:RF-29 a RF-32, RF-37: los tres tipos de análisis para la web, con la metodología y el perfil activo.

    Sin año en la petición se usa el del perfil (``planificacion.anio_presentacion``); sin ninguno, los años van solo
    relativos al año 00. La web no copia ninguna de estas reglas: las lee de aquí.
    """
    from ...aplicacion.escalera_optima import ESCALON_DE, ESCALONES, OBRAS_DE_LARGO_PLAZO, periodo_de_corto_plazo
    from ...dominio.estudio_planeamiento import EstudioError, tipos_de_analisis
    from ...adaptadores.informes_planeamiento import MODULOS
    from ...dominio.perfil_empresa import datos_perfil

    perfil = datos_perfil()
    if anio_presentacion is None:
        anio_presentacion = anio_presentacion_del_perfil(perfil)
    metodologia = json.loads((project_root() / 'config' / 'pide_universal_2017.json').read_text(encoding='utf-8'))
    largo = {ESCALON_DE.get(e, e) for e in OBRAS_DE_LARGO_PLAZO}
    try:
        tipos = tipos_de_analisis(
            metodologia, periodo_corto=periodo_de_corto_plazo(perfil),
            modulos=[{'clave': m.clave, 'entregable': m.entregable, 'titulo': m.titulo, 'formatos': m.formatos}
                     for m in MODULOS],
            obras_corto=[e for e in ESCALONES if e not in largo],
            obras_largo=[e for e in ESCALONES if e in largo] + sorted(largo - set(ESCALONES)),
            anio_presentacion=anio_presentacion)
    except EstudioError as exc:
        raise UserError(f'Tipos de análisis: {exc}') from exc
    return tipos | {'anio_presentacion_perfil': anio_presentacion_del_perfil(perfil)}


def anio_presentacion_del_perfil(perfil: dict | None = None) -> int | None:
    """072:RF-36: el año de presentación del perfil activo, si lo declara como entero."""
    from ...dominio.perfil_empresa import datos_perfil

    valor = ((datos_perfil() if perfil is None else perfil).get('planificacion') or {}).get('anio_presentacion')
    return valor if type(valor) is int else None


# --------------------------------------------------------------------------- mapa de las cargas nuevas (017:RF-109, RF-124)
# Antes en web/mapa_cargas_api.py; viven aquí porque usan los privados de este módulo (test_capas, 2026-11-14).
def mapa_cargas_del_proyecto(ws: Workspace, project: str) -> list[dict]:
    """Las cargas nuevas aplicadas del proyecto, con su punto de diseño confirmado si lo hay."""
    from ...adaptadores.mapa_cargas import aplicar_puntos

    return aplicar_puntos(ws.root, project, _cargas_nuevas_aplicadas(ws, project))


def mapa_datos_para_la_web(ws: Workspace, project: str, alimentadores: list[str]) -> dict:
    """017:RF-109, RF-124: el mapa con la geografía del último flujo de «Con proyecto» de cada alimentador; sin él, la
    de la conversión del proyecto (RF-154), la que se cargó al convertir."""
    from ...adaptadores.mapa_cargas import datos_del_mapa, geo_de_la_conversion

    cargas = mapa_cargas_del_proyecto(ws, project)
    feeders = sorted({*(a for a in alimentadores if a), *(str(c['alimentador']) for c in cargas if c.get('alimentador'))})
    geos: dict[str, Any] = {}
    epoca: dict[str, float] = {}
    for f in feeders:
        con = _ultimo_estudio(ws, 'con', project, f) or {}
        geo = (con.get('geo') or {}).get(f)
        if geo:
            geos[f] = geo
            fichero = ws.out_dir / str(con.get('_fichero') or '')
            try:
                epoca[f] = fichero.stat().st_mtime if con.get('_fichero') else 0.0
            except OSError:
                epoca[f] = 0.0
    faltan = [f for f in feeders if f not in geos]
    for f, (ruta, _fuente) in (_geografias_del_proyecto(ws, project, faltan) if faltan else {}).items():
        try:
            geos[f] = geo_de_la_conversion(json.loads(ruta.read_text(encoding='utf-8')))
        except (OSError, ValueError):
            continue
    return datos_del_mapa(project, cargas, geos, utm=_utm, flujo_epoca=epoca, alimentadores=alimentadores)


def mapa_leer_en_digsilent(ws: Workspace, ctx: JobContext, project: str, alimentadores: list[str], anio: int | None) -> dict:
    """017:RF-124: lee en DIgSILENT, sin escribir, la conexión de hoy de cada carga y la compara con lo guardado."""
    from ...adaptadores.mapa_cargas import comparar
    from .requisitos import UserError

    cargas = mapa_cargas_del_proyecto(ws, project)
    feeders = sorted({*(a for a in alimentadores if a), *(str(c['alimentador']) for c in cargas if c.get('alimentador'))})
    plan = {'project': project.strip(), 'folder': carpeta_de(ws, project), 'feeders': feeders,
            'anio_casos': anio,
            'cargas': [{'sed': c.get('sed'), 'alimentador': c.get('alimentador'), 'variacion': c.get('variacion')}
                       for c in cargas]}
    ctx.log(f'Lectura en DIgSILENT, sin escribir, de {_cuenta(len(cargas), "carga nueva", "cargas nuevas")} de {project}.')
    _rc, informe, report = _guion_pf(ws, ctx, 'ubicacion_cargas_pf.py', plan, nombre='ubicacion_cargas',
                                              cancelable=False)
    if informe.get('error'):
        raise UserError(f"Lectura de {project} en DIgSILENT: {informe['error']}")
    diferencias = comparar(cargas, informe.get('cargas') or [])
    for d in diferencias:
        texto = '; '.join(d['cambios']) or d.get('error') or 'igual'
        ctx.log(f"  {d['sed']} ({d.get('alimentador')}): {d['estado']} — {texto}")
    for aviso in informe.get('avisos') or []:
        ctx.log(f'  Aviso: {aviso}')
    return {'project': project.strip(), 'lectura': report.name, 'caso': informe.get('caso'),
            'diferencias': diferencias, 'avisos': informe.get('avisos') or []}


def _nodos_de_los_tramos(ws: Workspace) -> dict[str, dict[str, tuple[str, str]]]:
    """017:RF-152: por alimentador, tramo → (nodo de inicio, nodo final), de su última lectura de la escalera guardada en
    el espacio (``escalera_datos_*.json``: troncal, caminos y sobrecargados); sin DIgSILENT."""
    por_alim: dict[str, dict[str, tuple[str, str]]] = {}
    rutas = sorted(ws.root.glob('runs/*/salida/escalera_datos_*.json'), key=lambda p: p.stat().st_mtime)
    for ruta in rutas:                                                  # la más reciente pisa a las anteriores
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for f, d in (datos.get('alimentadores') or {}).items():
            nodos: dict[str, tuple[str, str]] = {}
            grupos = [d.get('troncal') or [], d.get('sobrecargados') or [], *((d.get('caminos') or {}).values())]
            for grupo in grupos:
                for t in grupo if isinstance(grupo, list) else []:
                    if isinstance(t, dict) and t.get('nombre') and t.get('desde') and t.get('hasta'):
                        nodos[str(t['nombre'])] = (str(t['desde']), str(t['hasta']))
            if nodos:
                por_alim[str(f)] = nodos
    return por_alim


def _lecturas_de_variaciones(ws: Workspace, project: str) -> list[tuple[float, set[str]]]:
    """017:RF-153: las variaciones activas de cada lectura de la escalera del proyecto guardada en el espacio (en «Con
    proyecto»), con la hora de la lectura, de la más antigua a la más reciente."""
    out = []
    for ruta in ws.root.glob('runs/*/salida/escalera_datos_*.json'):
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
            cuando = ruta.stat().st_mtime
        except (OSError, ValueError):
            continue
        if str(datos.get('project') or '').strip() == project.strip() and 'variaciones_activas' in datos:
            out.append((cuando, {str(v) for v in datos.get('variaciones_activas') or []}))
    return sorted(out, key=lambda x: x[0])


def _fila_de_la_aplicacion(ws: Workspace, variacion: str) -> dict:
    """017:RF-155: lo que dejó en DIgSILENT la obra de la variación (sus elementos y extremos), del informe de su
    aplicación; para las aplicadas antes de guardarlo en el registro (la terna de LL202, 2026-11-27)."""
    carpetas = [ws.root / 'salida', *sorted((ws.root / 'runs').glob('*/salida'))] if (ws.root / 'runs').is_dir() \
        else [ws.root / 'salida']
    rutas = [r for c in carpetas for r in c.glob('obras_aplicacion_*.json')]
    for ruta in sorted(rutas, key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            datos = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for o in datos.get('obras') or []:
            if isinstance(o, dict) and o.get('variacion') == variacion and not o.get('error'):
                return o
    return {}


def _largos_de_la_conversion(ws: Workspace, project: str, feeder: str) -> dict[str, float]:
    """017:RF-155: el largo de cada tramo (km) por su trazado en la geografía de la conversión, si el tramo no lo trae."""
    import math

    hallada = _geografias_del_proyecto(ws, project, [feeder]).get(feeder)
    if hallada is None:
        return {}
    try:
        lineas = (json.loads(hallada[0].read_text(encoding='utf-8')).get('lines') or {})
    except (OSError, ValueError):
        return {}
    out = {}
    for nombre, linea in lineas.items():
        camino = [(p.get('x'), p.get('y')) for p in (linea or {}).get('path') or [] if isinstance(p, dict)]
        if len(camino) >= 2 and all(x is not None and y is not None for x, y in camino):
            out[str(nombre)] = sum(math.dist(a, b) for a, b in zip(camino, camino[1:])) / 1000.0
    return out


def _ficha_de_aplicada(ws: Workspace, project: str, obra: Mapping, variacion: str) -> dict | None:
    """017:RF-155: la ficha de una terna o cambio de sección aplicados, con lo guardado al aplicarla o, si no, con el
    informe de su aplicación y la geografía de la conversión."""
    from ...aplicacion.resumen_casos import CLASES_DE_LINEA, ficha_obra_de_linea

    if obra.get('clase') not in CLASES_DE_LINEA:
        return None
    hecha: Mapping = obra
    largos: dict[str, float] = {}
    try:
        if not obra.get('elementos'):
            hecha = _fila_de_la_aplicacion(ws, variacion)
        if not all(e.get('largo_m') is not None for e in hecha.get('elementos') or () if e.get('clase') == 'ElmLne'):
            largos = _largos_de_la_conversion(ws, project, str(obra.get('alimentador') or ''))
    except (AttributeError, OSError, ValueError, UserError):
        # Sin el informe de su aplicación o sin la geografía, la ficha sale con lo que haya y nombra los tramos sin largo.
        pass
    elementos = list(hecha.get('elementos') or [])
    return ficha_obra_de_linea(obra, elementos, hecha.get('ubicacion') or [], largos)


def _obras_aplicadas_para_resumen(ws: Workspace, project: str, avisos: list[str] | None = None) -> dict[str, list[dict]]:
    """017:RF-151, RF-152: las obras aplicadas del proyecto por alimentador, una por alternativa (las variaciones de una
    misma elección se juntan y su costo cuenta una vez), con dónde va cada una por sus nodos."""
    from ...aplicacion.resumen_casos import describir_obra, ubicacion_de_obra

    nodos = _nodos_de_los_tramos(ws)
    lecturas = _lecturas_de_variaciones(ws, project)
    por_alim: dict[str, dict[str, dict]] = {}
    for a in getattr(ws, 'obras_aplicadas', None) or []:
        if a.get('project') != project.strip():
            continue
        # 017:RF-153: una lectura de DIgSILENT posterior a su aplicación que no la tiene activa dice que ya no está.
        # Pisco (2026-11-25): el expreso y la SET nueva de AL209 se retiraron cuando se cortó la web, sin guardarse.
        # La más reciente: una intermedia pudo apartar las obras de otros alimentadores (antes de 087:RF-60).
        posterior = lecturas[-1][1] if lecturas and lecturas[-1][0] > float(a.get('aplicada') or 0) else None
        if posterior is not None and str(a.get('variacion')) not in posterior:
            if avisos is not None:
                avisos.append(f"{a.get('variacion')} consta como aplicada en el espacio, pero DIgSILENT ya no la tiene "
                              'activa en «Con proyecto»: no se cuenta en el resumen.')
            continue
        obra = a.get('obra') or {}
        f = str(obra.get('alimentador') or '')
        if not f:
            continue
        eleccion = a.get('eleccion') or {}
        nombre = str(eleccion.get('nombre') or a.get('variacion') or '')
        fila = por_alim.setdefault(f, {}).setdefault(nombre, {
            'nombre': nombre, 'costo_anual': eleccion.get('costo_anual'), 'inversion': eleccion.get('inversion'),
            'origen': a.get('origen'), 'variaciones': [], 'ubicacion': [],
            'descripcion': describir_obra(obra)})                                          # 017:RF-158
        fila['variaciones'].append(str(a.get('variacion') or ''))
        ficha = _ficha_de_aplicada(ws, project, obra, str(a.get('variacion') or ''))     # 017:RF-155
        if ficha is not None:
            fila.setdefault('fichas', []).append(ficha)
        donde = ubicacion_de_obra(obra, nodos.get(f) or {})
        if donde and donde not in fila['ubicacion']:
            fila['ubicacion'].append(donde)
    return {f: list(filas.values()) for f, filas in por_alim.items()}


def _estudios_de_flujo(ws: Workspace, project: str | None = None) -> list[dict]:
    """017:RF-156: el último estudio de flujo guardado de cada proyecto y caso del espacio (``estudio_*_flujo_*.json``)."""
    carpetas = [ws.root / 'salida', *sorted((ws.root / 'runs').glob('*/salida'))]
    ultimos: dict[tuple[str, str], tuple[float, dict]] = {}
    for carpeta in carpetas:
        for ruta in carpeta.glob('estudio_*_flujo_*.json'):
            try:
                datos = json.loads(ruta.read_text(encoding='utf-8'))
                m = ruta.stat().st_mtime
            except (OSError, ValueError):
                continue
            p, c = str(datos.get('project') or '').strip(), str(datos.get('caso') or datos.get('nombre_caso') or '')
            if not p or not c or not isinstance(datos.get('medidas'), dict) or (project and p != project.strip()):
                continue
            if (p, c) not in ultimos or m > ultimos[(p, c)][0]:
                ultimos[(p, c)] = (m, {'project': p, 'caso': c, 'medidas': datos['medidas']})
    return [v for _m, v in ultimos.values()]


def cuadro_de_perdidas(ws: Workspace, project: str | None = None) -> dict:
    """017:RF-156: el cuadro de pérdidas de los casos del espacio (o de un proyecto), con lo último medido en Estudios."""
    from ...aplicacion.resumen_casos import cuadro_de_perdidas as cuadro

    estudios = _estudios_de_flujo(ws, project)
    calibradas: dict[tuple[str, str], float] = {}                                     # 017:RF-157
    for p in sorted({e['project'] for e in estudios}):
        for i in (ajuste_aplicado_en_disco(ws, p) or {}).get('informes') or []:
            kw = ((i.get('objetivo') or {}).get('kw'))
            if i.get('feeder') and kw:
                calibradas[(p, str(i['feeder']))] = float(kw)
    return cuadro(estudios, calibradas)


def resumen_caso(ws: Workspace, project: str, caso: str) -> dict:
    """017:RF-144 a RF-149: el resumen ejecutivo de «Sin proyecto», «Cargas nuevas» o «Con proyecto» con lo guardado en
    el espacio (la calibración aplicada, las cargas aplicadas, las alternativas de la escalera), sin DIgSILENT; en una
    hoja del informe modelo de la empresa o en la plantilla neutra, y el libro si el perfil lo declara (como 017:RF-142)."""
    from ...adaptadores.informe_docx import escribir_resumen_caso
    from ...adaptadores.informes import ConfigInforme, InformeError
    from ...adaptadores.libro_informe import ConfigLibro
    from ...aplicacion import resumen_casos as rc
    from ...dominio.perfil_empresa import datos_perfil

    if not project.strip():
        raise UserError('Elija el proyecto de DIgSILENT.')
    datos_caso: dict[str, Any] = {}
    avisos_obras: list[str] = []                                                        # 017:RF-153
    todos = caso == 'sistema'                                                           # 017:RF-149
    if todos or caso == 'sin_proyecto':
        ajuste = ajuste_aplicado_en_disco(ws, project) or {}
        datos_caso['informes'] = list(ajuste.get('informes') or [])
    if todos or caso == 'cargas_nuevas':
        datos_caso['cargas'] = list(_cargas_nuevas_aplicadas(ws, project))
    if todos or caso == 'con_proyecto':
        alternativas = alternativas_de_la_escalera(ws, project)
        # 017:RF-147: solo las del alimentador (las «· sin cargas nuevas…» o «· transferencia…» son de otros apartados).
        propias = {f: a for f, a in alternativas.items() if '·' not in f}
        aparte = {f.split('·')[0].strip(): a for f, a in alternativas.items() if '·' in f}
        for f, a in aparte.items():
            propias.setdefault(f, a)
        datos_caso['alternativas'] = propias
        # 017:RF-151: lo que se aplica es lo del registro de obras aplicadas (lo que DIgSILENT tiene y retirar quita);
        # el fichero de alternativas junta corridas distintas.
        datos_caso['aplicadas'] = _obras_aplicadas_para_resumen(ws, project, avisos_obras)
        ajuste = ajuste_aplicado_en_disco(ws, project) or {}
        calibrados = [str(i.get('feeder')) for i in ajuste.get('informes') or [] if i.get('feeder')]
        datos_caso['sin_obra'] = [f for f in calibrados if f not in datos_caso['aplicadas']]
    if todos:
        datos_caso['perdidas'] = cuadro_de_perdidas(ws, project)                    # 017:RF-156
    try:
        datos = rc.resumen_del_sistema(**datos_caso) if todos else rc.resumen(caso, **datos_caso)
    except rc.ResumenError as exc:
        raise UserError(str(exc)) from exc
    perfil = datos_perfil()
    con_libro = ConfigLibro.de_perfil(perfil, raiz_local(project_root())) is not None
    modelo, rotulos, aviso = None, {}, None
    try:
        config = ConfigInforme.de_perfil(perfil, raiz_local(project_root()))
        ruta = config.modelos.get('estudio')
        if ruta is not None and Path(ruta).is_file():
            modelo, rotulos = Path(ruta), dict(config.rotulos_cabecera)
        elif ruta is not None:
            aviso = f'El informe modelo del perfil no está en {ruta}: el resumen va en la plantilla neutra.'
    except InformeError as exc:
        aviso = f'El perfil no da un informe modelo usable ({exc}): el resumen va en la plantilla neutra.'
    destino = ws.out_dir / f'resumen_ejecutivo_{caso}_{nombre_seguro(project.strip())}.docx'
    hecho = escribir_resumen_caso(destino, datos, project=project.strip(), libro=con_libro, modelo=modelo,
                                  rotulos=rotulos)
    if aviso:
        hecho['huecos'] = [aviso, *hecho['huecos']]
    hecho['huecos'] = [*hecho['huecos'], *avisos_obras]
    return {'project': project.strip(), 'caso': caso, 'docx': destino.name, 'xlsx': hecho['xlsx'],
            'huecos': hecho['huecos'], 'conclusiones': hecho['conclusiones'], 'filas': hecho['filas']}


# ---- 113: entrenar en Colab Pro como opción del local (RF-4, RF-10, RF-16) ----

def _raiz_del_programa() -> Path:
    """La carpeta del repositorio que sirve la web: su revisión es la que clonará Colab."""
    return Path(__file__).resolve().parents[4]


def git_web(*args: str) -> str:
    import subprocess
    try:
        return subprocess.run(['git', '-C', str(_raiz_del_programa()), *args], capture_output=True, text=True,
                              timeout=60, check=False).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def colab_estado() -> dict:
    """113:RF-16: las opciones de entrenamiento; sin Drive solo «En este equipo», sin ningún error."""
    from ...aplicacion import entrenamiento_remoto as er
    drive = er.carpeta_drive()
    paquetes = er.paquetes_de(drive / 'paquetes') if drive is not None else {}
    return {'opciones': er.opciones_de_entrenamiento(drive), 'drive': str(drive) if drive else None,
            'familias': sorted(er.FAMILIAS), 'reentrenar': er.avisos_de_reentreno(registro_colab()),
            'paquetes': [{'huella': h, 'familia': m['familia'], 'revision': m['revision'][:8], 'creado': m['creado'],
                          'ficheros': len(m['ficheros'])} for h, m in sorted(paquetes.items(),
                                                                             key=lambda x: x[1]['creado'])]}


def libros_de_cabecera(ws: Workspace, periodo: str | None) -> list[Path]:
    """114:RF-28: los libros de cabecera del periodo, para el valle del agente MASAC (``agente_sombra``)."""
    return _libros_de_cabecera(ws, periodo)


def costos_osinergmin_de_la_escalera(raiz: Path | None, perfil: Mapping[str, Any], moneda: str) -> tuple[dict, list[str]]:
    """114:RF-29: los costos oficiales de la escalera, para el agente MASAC (``agente_sombra``)."""
    return _escalera_costos_osinergmin(raiz, perfil, moneda)


def demanda_ruta(ws: Workspace, tipo: str) -> Path:
    """113:RF-27: el libro o la carpeta de demanda del espacio, para el panel de Colab (``entrenar_colab``)."""
    return _demanda_ruta(ws, tipo)


def registro_colab() -> Path:
    """113:RF-13: el registro local de lo preparado para Colab, en el almacén del asistente."""
    from ...aplicacion import entrenamiento_remoto as er
    from ...aplicacion.asistente import almacen
    return almacen.raiz() / 'colab' / er.REGISTRO_PREPARADOS


def colab_previa(familia: str, dataset: str) -> dict:
    """113:RF-4: qué sube, a dónde y desde qué revisión; si hay cambios sin commit o la revisión no está en GitHub."""
    from ...aplicacion import entrenamiento_remoto as er
    drive = er.carpeta_drive()
    if drive is None:
        raise UserError('Sin carpeta de Google Drive para Colab: entrena en este equipo, o instala Drive para '
                        'escritorio.')
    try:
        previa = er.previa_paquete(dataset, familia=familia)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    revision = git_web('rev-parse', 'HEAD').strip()
    return {**previa, 'revision': revision, 'en_github': bool(git_web('branch', '-r', '--contains', revision).strip()),
            'cambios_sin_commit': er.cambios_sin_commit(git_web('status', '--porcelain')),
            'destino': str(drive / 'paquetes')}


def colab_preparar(familia: str, dataset: str) -> dict:
    """113:RF-4, RF-5, RF-6: el paquete en Drive y el enlace del cuaderno en la revisión exacta."""
    from ...aplicacion import entrenamiento_remoto as er
    previa = colab_previa(familia, dataset)
    try:
        repositorio = er.repositorio_de(git_web('remote', 'get-url', 'origin'))
        from ...adaptadores.masac_entorno import factibilidad_de_carpeta  # 114:RF-34

        m = er.preparar_paquete(dataset, familia=familia, revision=previa['revision'],
                                destino=Path(previa['destino']), repositorio=repositorio,
                                factibilidad=factibilidad_de_carpeta)
    except (er.PaqueteProhibido, ValueError, OSError) as exc:
        raise UserError(f'No se preparó el paquete: {exc}') from exc
    er.registrar_preparado(registro_colab(), familia=familia, origen=dataset, ejemplos=er.ejemplos_de(dataset),
                           huella=m['huella'])
    return {'paquete': f'{familia}_{m["revision"][:8]}_{m["huella"][:8]}', 'huella': m['huella'],
            'ficheros': len(m['ficheros']), 'colab': er.url_colab(m['revision'], repositorio=repositorio)}


def colab_traer(destino: Path | None = None) -> dict:
    """113:RF-10, RF-11: trae los candidatos que cuadran, sin activar nada; los demás con su motivo."""
    from ...aplicacion import entrenamiento_remoto as er
    drive = er.carpeta_drive()
    if drive is None:
        raise UserError('Sin carpeta de Google Drive para Colab: no hay candidatos que traer.')
    from ...aplicacion.asistente import almacen
    destino = destino or almacen.raiz() / 'colab' / 'traidos'
    return {'candidatos': er.traer_candidatos(drive / 'candidatos', destino,
                                              revision=git_web('rev-parse', 'HEAD').strip(),
                                              paquetes=er.paquetes_de(drive / 'paquetes'))}


# --------------------------------------------------------------------------- CAPEX de las referencias (042:RF-113)
_HOJAS_CAPEX: dict[tuple[str, int, int], tuple[str, ...]] = {}


def _hojas_de(ruta: Path) -> tuple[str, ...]:
    """Los nombres de las hojas de un libro, recordados por su ruta, tamaño y fecha: se miran pocos libros y una vez."""
    from ...aplicacion.demanda_medida import abrir_libro

    try:
        st = ruta.stat()
    except OSError:
        return ()
    clave = (str(ruta), st.st_size, st.st_mtime_ns)
    if clave not in _HOJAS_CAPEX:
        try:
            _HOJAS_CAPEX[clave] = tuple(abrir_libro(ruta).sheet_names)
        except Exception:                              # noqa: BLE001 - un libro que no abre no es el CAPEX
            _HOJAS_CAPEX[clave] = ()
    return _HOJAS_CAPEX[clave]


def _carpetas_de_referencias(ws: Workspace) -> list[Path]:
    """Las carpetas de referencias del espacio: las de los libros de demanda ya cargados y la que las contiene."""
    out: list[Path] = []
    for meta in (ws.demanda or {}).values():
        ruta = str((meta or {}).get('path') or '').strip() if isinstance(meta, Mapping) else ''
        if not ruta or ruta.startswith('espacio:'):
            continue
        p = Path(ruta)
        carpeta = p if p.is_dir() else p.parent
        for c in (carpeta, carpeta.parent):
            if c.is_dir() and c not in out:
                out.append(c)
    return out


def capex_vigente(ws: Workspace) -> dict | None:
    """042:RF-113: el libro CAPEX de la empresa que se usa cuando el operador deja la casilla en blanco.

    El del perfil local (``planificacion.capex.libro``) si lo declara; si no, el de las referencias del espacio: entre
    los libros de las carpetas de la demanda ya cargada, el más reciente que tiene la hoja CAPEX del perfil (se reconoce
    por su contenido, no por su nombre: los libros se reemplazan cada periodo). El 2026-11-27 el operador no podía
    proponer las obras de LL202 sin escribir la ruta del libro CAPEX que ya estaba entre sus referencias.
    """
    from ...dominio.perfil_empresa import datos_perfil

    conf = (datos_perfil().get('planificacion') or {}).get('capex') or {}
    libro = str(conf.get('libro') or '').strip().strip('"')
    if libro and Path(libro).is_file():
        return {'ruta': libro, 'nombre': Path(libro).name, 'origen': 'perfil'}
    hoja = str(conf.get('hoja') or '').strip()
    if not hoja:
        return None
    candidatos = []
    for carpeta in _carpetas_de_referencias(ws):
        for ruta in sorted(carpeta.iterdir()) if carpeta.is_dir() else ():
            if ruta.is_file() and ruta.suffix.lower() in ('.xlsx', '.xlsm', '.xlsb', '.xls') \
                    and not ruta.name.startswith('~$') and hoja in _hojas_de(ruta):
                candidatos.append(ruta)
    if not candidatos:
        return None
    elegido = max(candidatos, key=lambda p: (p.stat().st_mtime, p.name))
    return {'ruta': str(elegido), 'nombre': elegido.name, 'origen': 'referencias'}


def capex_o_vigente(ws: Workspace, capex: str | None) -> str | None:
    """042:RF-113: el libro escrito por el operador manda; en blanco, el vigente de las referencias."""
    if capex and capex.strip():
        return capex
    vigente = capex_vigente(ws)
    return vigente['ruta'] if vigente else capex


# --------------------------------------------------------------------------- obra aparte (042:RF-114)
def obras_de_la_variante(ws: Workspace, project: str, feeder: str, nombre: str) -> list[dict]:
    """042:RF-114: las obras exactas de una variante medida por la escalera, por su nombre, de la evaluación más reciente.

    La tabla de «Obra aparte» guarda el nombre y la medida; las obras (cada banco con su barra y sus kvar) están en el
    plan de la evaluación que la midió. Se aplican esas, no otras deducidas del nombre.
    """
    from ...aplicacion.demanda_medida import clave_codigo

    buscado = clave_codigo(feeder)
    for ruta in sorted(ws.plans_dir.glob('escalera_evaluar_*.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            plan = json.loads(ruta.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if str(plan.get('project') or '').strip() != project.strip():
            continue
        for v in plan.get('variantes') or []:
            obras = [o for o in v.get('obras') or [] if isinstance(o, dict)]
            if v.get('nombre') == nombre and obras and all(clave_codigo(o.get('alimentador')) == buscado for o in obras):
                return [{k: x for k, x in o.items() if k != 'id'} for o in obras]
    raise UserError(f'No se encontraron las obras de «{nombre[:120]}» de {feeder} en las evaluaciones de {project}: '
                    'vuelva a proponer las obras automáticamente.')


def aplicar_obra_aparte(ws: Workspace, ctx: JobContext, project: str, feeder: str, nombre: str) -> dict:
    """042:RF-114: aplica en «Con proyecto» la obra de «Obra aparte» (déficit previo o sin comparación) que el operador elige.

    El 2026-11-27, con la terna de SEN0001 en LL202, quedaban 40 barras entre 0,92 y 0,95 p.u. que la carga no causa; su
    obra (12 bancos de 450 kvar) estaba medida pero la web no tenía cómo aplicarla. Va como obra del operador: la
    escalera nunca la retira (098:RF-36), y ``obras_ejecutar`` la crea y comprueba su persistencia como cualquier otra.
    """
    from ...aplicacion.escalera_optima import BIBLIOTECA_TIPOS

    obras = obras_de_la_variante(ws, project, feeder, nombre)
    ids = [obra_anadir(ws, o)['id'] for o in obras]
    ctx.log(f'{feeder}: {_cuenta(len(ids), "obra", "obras")} de «{nombre[:120]}» a «Con proyecto» (042:RF-114).')
    return obras_ejecutar(ws, ctx, project, [feeder], ids, BIBLIOTECA_TIPOS, simular=False)


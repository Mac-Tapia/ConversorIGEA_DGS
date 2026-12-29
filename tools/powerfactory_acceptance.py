#!/usr/bin/env python3
r"""Puerta de aceptación: importa un DGS en DIgSILENT PowerFactory por la API y lo valida.

Usa el módulo Python de PowerFactory (en ``PowerFactory 20xx/Python/3.xx``). Ejecútelo
con ese intérprete, o ponga en ``PYTHONPATH`` la carpeta Python de PF que corresponda,
con PowerFactory disponible (``GetApplication`` / ``GetApplicationExt``).

Comprueba:
  - La importación del DGS en un proyecto nuevo (o existente).
  - El caso de estudio base y el escenario de operación activos (los crea si faltan).
  - El inventario: líneas, cargas, maniobras, transformadores de SED (ElmTr2),
    condensadores (ElmShnt) y reguladores de tensión (ElmVoltreg).
  - La conectividad (StaCubic → ElmTerm).
  - La ubicación GPS escalada frente al manifiesto de geografía.
  - Opcional: la convergencia del flujo de carga (ComLdf) en el caso base.
  - Opcional: diagnóstico y correcciones hasta que el flujo converja (manual de
    usuario, cap. 24.6, y atributos de ComLdf de la ayuda de PF).
  - Opcional (``--run-studies``): ComLdf y ComShc, más el registro de estudios.
  - Tras importar o el flujo: guarda ``{alimentador}.dgs`` (y sus ficheros auxiliares)
    en la misma carpeta de salida que la conversión de la web y el CLI; y, si el flujo
    converge, puede exportar con ComExport un ``{alimentador}_pf_converged.dgs``.

Fuentes de la ayuda de DIgSILENT (instalación PF 2024)::

    Help/UserManual_en.pdf  — cap. 12.8 Commands, 24 Load Flow, 24.6 Troubleshooting,
                              25 Short-Circuit; activación de IntCase / IntScenario
    Help/PythonReference_en.pdf — Application.GetFromStudyCase, IsLdfValid,
                                  ComLdf.Execute (0/1/2), ComShc
    Help/DplReference_en.pdf — GetFromStudyCase crea la orden si falta;
                               Ldf:iopt_net = 0|1 (equilibrado|desequilibrado)
    localisation/*/data.db — etiquetas de atributos de ComLdf (iopt_lim, iopt_at, iopt_fl, …)
    Api/Example/src/ApiExample.cpp — ComImport + GetCaseObject(ComLdf) + IsLdfValid
                                     + ComExport / ExportDgsFile

Ejemplo::

    set PYTHONPATH=<carpeta de PowerFactory>\Python\3.x   (la que coincida con su Python; la web la elige sola)
    python tools\powerfactory_acceptance.py ^
      --import-dgs output\ALIMENTADOR.dgs ^
      --manifest output\ALIMENTADOR_geography.json ^
      --require-diagram --run-load-flow --fix-until-converge --run-studies
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import shutil
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any
if str(Path(__file__).resolve().parent) not in sys.path:  # ``_plural``, también cargado suelto (086:RF-110)
    sys.path.append(str(Path(__file__).resolve().parent))
from _plural import cuenta, plural  # noqa: E402


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def verify_source_contract(
    dgs_path: Path | None,
    metadata_path: Path | None,
    *,
    source_run_id: str | None,
    source_mode: str | None,
    source_fingerprint: str | None,
    reconstruction_report_path: Path | None = None,
    reconstruction_report_sha256: str | None = None,
) -> dict[str, Any]:
    """Verifica la procedencia antes de conectar o escribir en PowerFactory."""
    expected = (source_run_id, source_mode, source_fingerprint)
    if not any(expected):
        return {'status': 'NOT_REQUESTED'}
    if not all(expected):
        raise ValueError('source-run-id, source-mode y source-fingerprint son inseparables')
    if dgs_path is None or metadata_path is None or not metadata_path.is_file():
        raise ValueError('la verificación de procedencia requiere DGS y feeder metadata')
    payload = json.loads(metadata_path.read_text(encoding='utf-8'))
    actual = (
        payload.get('source_run_id'), payload.get('source_mode'),
        payload.get('source_fingerprint'),
    )
    if actual != expected:
        raise ValueError(
            f'procedencia del sidecar {actual!r} no coincide con la solicitada {expected!r}'
        )
    digest = _sha256_file(dgs_path)
    if payload.get('dgs_file') != dgs_path.name or payload.get('dgs_sha256') != digest:
        raise ValueError('el DGS no coincide con nombre/SHA-256 del feeder metadata')
    evidence = {
        'status': 'VERIFIED_BEFORE_MUTATION',
        'source_run_id': source_run_id,
        'source_mode': source_mode,
        'source_fingerprint': source_fingerprint,
        'dgs_sha256': digest,
        'metadata_file': metadata_path.name,
        'feeders': sorted({
            str(item.get('feeder') or '').strip()
            for item in (payload.get('assignments') or [])
            if str(item.get('feeder') or '').strip()
        } | {
            str(item.get('feeder') or '').strip()
            for item in (payload.get('capacitor_banks') or [])
            if str(item.get('feeder') or '').strip()
        }),
    }
    reconstruction = payload.get('reconstruction')
    if reconstruction is not None or reconstruction_report_path is not None:
        if reconstruction_report_path is None:
            raise ValueError('el DGS reconstruido requiere --reconstruction-report')
        from convertersmartgrid.adaptadores.powerfactory_metadata import verify_reconstruction_contract

        evidence['reconstruction'] = verify_reconstruction_contract(
            payload,
            reconstruction_report_path,
            expected_hash=reconstruction_report_sha256,
        )
    return evidence


def attach_source_evidence(report: dict[str, Any], evidence: dict[str, Any]) -> None:
    from convertersmartgrid.adaptadores.powerfactory_metadata import (
        classify_convergence,
        convergence_pass_de,
        estado_flujo,
        load_intervention_from_attempts,
    )

    report['source_verification'] = evidence
    report['source_run_id'] = evidence.get('source_run_id')
    report['source_mode'] = evidence.get('source_mode')
    report['source_fingerprint'] = evidence.get('source_fingerprint')
    if evidence.get('reconstruction'):
        report['reconstruction_verification'] = evidence['reconstruction']
    metadata = report.get('feeder_metadata') or {}
    loop = report.get('load_flow_loop') or {}
    final_load_flow = loop.get('final_load_flow') or {}
    capacitor_reread = report.get('capacitor_reread') or {}
    report['effective_reread'] = {
        'feeder_metadata': bool(metadata.get('reread_verified')),
        'feeder_objects': metadata.get('reread_count', 0),
        'comldf_executed': bool((report.get('load_flow') or {}).get('requested')),
        'comldf_valid': final_load_flow.get('ldf_valid', (report.get('load_flow') or {}).get('ldf_valid')),
        'capacitor_banks': (
            not capacitor_reread.get('expected')
            or capacitor_reread.get('status') in {
                'VERIFICADO_PERSISTENCIA', 'AVISO_PERSISTENCIA_CORREGIDA',
            }
        ),
    }
    report['rollback'] = metadata.get('rollback') or {
        'status': 'NOT_REQUIRED_ISOLATED_PROJECT',
        'attempted': False,
        'reason': 'DGS importado en proyecto nuevo; no se muta un proyecto preexistente.',
    }
    report['load_intervention'] = load_intervention_from_attempts(loop.get('attempts') or [])
    # 078:RF-1, RF-8: el último paso de todas las vías: aquí se fija lo que el informe dice del flujo.
    report['flujo'] = estado_flujo(report)
    report['convergence_pass'] = convergence_pass_de(report['flujo'])
    report['convergence_classification'] = classify_convergence(report)


def attach_project_binding(
    report: dict[str, Any],
    app: Any,
    evidence: dict[str, Any],
    import_info: dict[str, Any] | None,
    *,
    fallback_feeder: str,
) -> None:
    """Adjunta la identidad del proyecto y el estado de su «Caso base» (spec 015).

    El vínculo existe aunque el «Caso base» no quede verificado: es lo que deja volver a
    verificarlo desde la web después de corregirlo en DIgSILENT (RF-14). Qué se puede
    hacer con él lo decide ese estado: sin «Caso base» verificado no se calibra (RF-13).
    Antes, un proyecto existente quedaba «pendiente de convergencia» y el ajuste lo daba
    por bueno al cuadrar (CA191, 2026-10-13); ahora solo lo verifica la aceptación (RF-22).
    La huella del inventario es la de este momento: lo que cambie después se avisa (RF-30).
    """
    if not import_info or not import_info.get('ok'):
        return
    if evidence.get('status') != 'VERIFIED_BEFORE_MUTATION':
        return
    from convertersmartgrid.adaptadores.powerfactory_binding import (PowerFactoryProjectBinding, alimentadores_de_rotulos,
                                               native_inventory_evidence)

    feeders = tuple(evidence.get('feeders') or [fallback_feeder])
    caso = report.get('caso_base') or {'status': 'NO_VERIFICADO', 'comprobaciones': {},
                                       'avisos': ['Sin la geografía del archivo original '
                                                  'no se verifica.']}
    comprobaciones = {k: bool(v.get('pass')) for k, v in (caso.get('comprobaciones') or {}).items()}
    sin_fallo = {'VERIFICADO': [], 'SIN_DATO_DE_FLUJO': ['flujo sin dato']}.get(caso.get('status'),
                                                                                ['sin verificación completa'])
    estado = {
        'status': caso.get('status') or 'NO_VERIFICADO',
        'comprobaciones': comprobaciones,
        'fallos': sorted(k for k, ok in comprobaciones.items() if not ok) or sin_fallo,
        'recorded_at': time.time(),
    }
    if caso.get('flujo'):
        # 078:RF-16: lo que volver a verificar conserva, porque ahí no corre el flujo.
        estado['flujo'] = {k: caso['flujo'].get(k) for k in ('estado', 'motivo', 'return_code', 'factor_demanda')}
    verificado = estado['status'] == 'VERIFICADO'
    native_hash, native_manifest = native_inventory_evidence(app, feeders)
    binding = PowerFactoryProjectBinding(
        project=str(import_info.get('project_path') or import_info.get('project_name') or ''),
        folder=str(import_info.get('project_folder') or ''),
        source_run_id=str(evidence['source_run_id']),
        source_mode=str(evidence['source_mode']),
        source_fingerprint=str(evidence['source_fingerprint']),
        feeders=feeders,
        dgs_sha256={fallback_feeder: str(evidence['dgs_sha256'])},
        native_inventory_sha256=native_hash,
        native_reread={
            'status': 'VERIFICADO_PERSISTENCIA' if verificado else 'CASO_BASE_NO_VERIFICADO',
            # 022:RF-52: también cada alimentador del rótulo de su barra de SET.
            'caso_base': {feeder: dict(estado) for feeder in
                          sorted(set(feeders) | alimentadores_de_rotulos(feeders))},
            'recorded_at': time.time(),
            'effective_reread': dict(report.get('effective_reread') or {}),
            'capacitor_reread': dict(report.get('capacitor_reread') or {}),
            'inventory_manifest': native_manifest,
        },
    )
    report['project_binding'] = binding.as_dict()


# ---------------------------------------------------------------------------
# Attribute / object helpers
# ---------------------------------------------------------------------------

def _attr(obj: Any, name: str, default=None):
    if obj is None:
        return default
    try:
        value = obj.GetAttribute(name)
        if value is not None:
            return value
    except Exception:
        pass
    try:
        return getattr(obj, name)
    except Exception:
        return default


def _set_attr(obj: Any, name: str, value: Any) -> bool:
    try:
        obj.SetAttribute(name, value)
        return True
    except Exception:
        pass
    try:
        setattr(obj, name, value)
        return True
    except Exception:
        return False


def _name(obj: Any) -> str:
    return str(_attr(obj, 'loc_name', '') or '')


def _classname(obj: Any) -> str:
    try:
        return str(obj.GetClassName())
    except Exception:
        return ''


def _contents(obj: Any, pattern: str) -> list[Any]:
    if obj is None:
        return []
    try:
        return list(obj.GetContents(pattern, 1) or [])
    except TypeError:
        try:
            return list(obj.GetContents(pattern) or [])
        except Exception:
            return []
    except Exception:
        return []


def _calc_objects(app: Any, pattern: str) -> list[Any]:
    try:
        return list(app.GetCalcRelevantObjects(pattern) or [])
    except Exception:
        return []


# ---------------------------------------------------------------------------
# PowerFactory connection
# ---------------------------------------------------------------------------

def connect_powerfactory(*, start_engine: bool = True, command_line: str | None = None) -> Any:
    """Return PF Application; prefer running instance, else start engine."""
    # 019:RF-16: la API se busca también en la instalación de DIgSILENT, como en los demás
    # guiones; la aceptación lanzada a mano (VNR-GIS, 2026-10-18) no la encontraba.
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible as _SinApi  # noqa: PLC0415
    from convertersmartgrid.adaptadores.pf_arnes import exigir_fuera_de_pruebas, importar_api, salida_sin_bufer  # noqa: PLC0415

    salida_sin_bufer()
    try:
        pf = importar_api()
    except _SinApi as exc:
        raise ImportError(
            'Módulo powerfactory no disponible. Añada a PYTHONPATH la carpeta Python\\3.x de su PowerFactory '
            'que coincida con este intérprete, o lance el guion desde la web, que la elige sola.'
        ) from exc
    exigir_fuera_de_pruebas(pf)                                            # 084:RF-22

    # 081:RF-79: con el motor de la máquina se conecta por el arnés, con su turno y su vigía
    # (019:RF-23). PRUEBA_007 (2026-11-06): la verificación del «Caso base» quedó 10 min en
    # ``pf.GetApplication()`` sin CPU, fuera de toda vigilancia, y el carril de DIgSILENT parado.
    if start_engine and command_line is None:
        from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible as _NoConecta  # noqa: PLC0415
        from convertersmartgrid.adaptadores.pf_arnes import conectar  # noqa: PLC0415

        try:
            return conectar('powerfactory_acceptance.py')
        except _NoConecta as exc:
            raise RuntimeError(str(exc)) from exc

    # 019:RF-1, RF-2, RF-4, RF-13: el turno del motor de la máquina. Engancharse a un
    # DIgSILENT abierto (sin arrancar el motor) es elección del operador: no se le avisa.
    import atexit  # noqa: PLC0415

    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, soltar_turno, tomar_turno  # noqa: PLC0415

    try:
        turno = tomar_turno('powerfactory_acceptance.py',
                            **({} if start_engine else {'abierto': lambda: []}))
    except PFNoDisponible as exc:
        raise RuntimeError(str(exc)) from exc
    # 019:RF-19: al salir el motor aún se cierra; el turno sigue suyo hasta que muera.
    atexit.register(lambda: soltar_turno(turno, al_salir=True))

    app = pf.GetApplication()
    if app is not None:
        return app
    if not start_engine:
        raise RuntimeError('PowerFactory no está abierto (GetApplication devolvió None).')

    args = command_line or '-shared'
    for factory in (getattr(pf, 'GetApplicationExt', None), pf.GetApplication):
        if factory is None:
            continue
        try:
            app = factory(None, None, args)
        except TypeError:
            try:
                app = factory()
            except Exception:
                app = None
        except Exception:
            app = None
        if app is not None:
            return app
    raise RuntimeError(
        'No se pudo conectar a PowerFactory. Compruebe la licencia y que la API de Python sea de la misma '
        'PowerFactory que se abre.'
    )


# ---------------------------------------------------------------------------
# Import DGS + Study Case / Scenario
# ---------------------------------------------------------------------------

def _activate_project_by_path(app: Any, path: str, folder: str):
    """Punto único y sustituible para activar un proyecto existente por identidad."""
    from convertersmartgrid.adaptadores.carpeta_pf import activar_proyecto

    return activar_proyecto(app, path, folder)


def activate_existing_project(app: Any, project_path: str,
                              folder: str | None = None) -> dict[str, Any]:
    """Activa un proyecto nativo exacto sin crear ni importar otro proyecto."""
    from convertersmartgrid.adaptadores.carpeta_pf import nombre_de_perfil

    requested = str(project_path or '').strip()
    folder_name = str(folder or nombre_de_perfil()).strip()
    errors: list[str] = []
    project = None
    if not requested:
        errors.append('Debe indicarse la ruta exacta del proyecto existente.')
    else:
        try:
            project = _activate_project_by_path(app, requested, folder_name)
        except Exception as exc:  # noqa: BLE001 - evidencia del API nativo
            errors.append(f'No se pudo activar el proyecto existente {requested!r}: {exc}')
    ausente = bool(requested) and project is None and not errors
    if ausente:
        errors.append(
            f'No existe el proyecto {requested!r} en la carpeta {folder_name!r} ni en la raíz.'
        )
    active = None
    try:
        active = app.GetActiveProject()
    except Exception as exc:  # noqa: BLE001
        errors.append(f'No se pudo releer el proyecto activo: {exc}')
    project_name = _name(project) if project is not None else requested.split('\\')[-1]
    if project is not None and (active is None or _name(active) != project_name):
        errors.append(
            f'El proyecto activo es {_name(active) if active is not None else None!r}, '
            f'no {project_name!r}.'
        )
    return {
        'project_name': project_name,
        'project_requested': requested,
        'project_folder': folder_name,
        'project_path': requested,
        'dgs': None,
        'existing_project': True,
        'errors': errors,
        'warnings': [],
        'ausente': ausente,
        'ok': not errors,
    }


def informe_sin_activar(import_info: dict[str, Any]) -> dict[str, Any]:
    """018:RF-16: el informe de un proyecto existente que no se pudo activar, con su motivo."""
    errores = import_info.get('errors') or []
    return {'status': 'NO_VERIFICADO', 'project': import_info.get('project_requested'),
            'error': '; '.join(errores) or 'no se pudo activar el proyecto',
            'proyecto_ausente': bool(import_info.get('ausente'))}



def hojas_de_los_diagramas(app: Any, proyecto: Any) -> list[str]:
    """022:RF-144: tras importar, cada diagrama con una hoja que existe; devuelve los avisos.

    Con un nombre de SET largo, DIgSILENT corta el de la hoja y el diagrama se abre en blanco (Chincha,
    2026-12-16). Un fallo aquí no invalida la importación: la red está completa y se avisa.
    """
    from hojas_diagrama_pf import corregir

    try:
        cambios = corregir(app, proyecto)
    except Exception as exc:  # noqa: BLE001 - la red ya está importada
        return [f'No se pudo comprobar la hoja de los diagramas: {exc}']
    return [f"La hoja del diagrama {c['diagrama']!r} no se pudo corregir: {c['motivo']}."
            for c in cambios if not c['corregido']]


def import_dgs_file(
    app: Any,
    dgs_path: Path,
    *,
    project_name: str | None = None,
    carpeta: str | None = None,
    conservar: Sequence[str] = (),
) -> dict[str, Any]:
    """Importa un DGS con ComImport en un proyecto nuevo dentro de la carpeta (spec 005).

    ``ComImport`` con ``iopt_prj=0`` (ApiExample.cpp) crea el proyecto en la raíz del
    usuario, donde están también los proyectos hechos a mano y los importados antes de
    la spec 005. Por eso se importa con un nombre provisional único, se mueve a la
    carpeta y allí recibe el nombre libre: con el nombre final en la raíz chocaría con
    un proyecto antiguo que se llame igual (RF-20). Si no se puede mover, el proyecto
    recién creado se borra, para no dejarlo suelto en la raíz (RF-9).

    ``carpeta`` None toma la del perfil de empresa (``config/perfil_empresa.json``). ``conservar``: los proyectos
    con trabajos pendientes en la web, que la retirada de las versiones anteriores no borra (100:RF-16).
    """
    from convertersmartgrid.adaptadores.carpeta_pf import (
        CarpetaError, asegurar_carpeta, eliminar_versiones_anteriores, nombre_de_perfil, nombre_libre,
        validar_nombre,
    )

    dgs_path = Path(dgs_path).resolve()
    if not dgs_path.is_file():
        raise FileNotFoundError(f'DGS no encontrado: {dgs_path}')

    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    if project_name:
        if len(project_name) > 40:
            raise ValueError('El nombre de proyecto PowerFactory no puede superar 40 caracteres.')
        pedido = project_name
    else:
        pedido = _generated_project_name(stamp, dgs_path.stem, fuente_del_dgs(dgs_path))

    def fallo(*errores: str, carpeta_nombre: str | None = None) -> dict[str, Any]:
        return {'project_name': None, 'project_requested': pedido,
                'project_folder': carpeta_nombre, 'project_path': None,
                'dgs': str(dgs_path), 'errors': list(errores), 'warnings': [], 'ok': False}

    # El nombre se valida antes de tocar DIgSILENT (RF-4).
    try:
        nombre_carpeta = validar_nombre(carpeta) if carpeta is not None else nombre_de_perfil()
    except CarpetaError as exc:
        return fallo(str(exc))

    user = app.GetCurrentUser()
    if user is None:
        raise RuntimeError('GetCurrentUser() falló — sesión PF no válida')
    try:
        destino = asegurar_carpeta(user, nombre_carpeta)
    except CarpetaError as exc:
        return fallo(str(exc), carpeta_nombre=nombre_carpeta)

    en_raiz = {_name(p).lower() for p in (user.GetContents('*.IntPrj') or [])}
    provisional = f'_csg_{stamp}'
    n = 1
    while provisional.lower() in en_raiz:
        n += 1
        provisional = f'_csg_{stamp}_{n}'

    com = user.CreateObject('ComImport', f'DGSImport_{stamp}')
    if com is None:
        raise RuntimeError('No se pudo crear ComImport')

    # Official transfer order from ApiExample.cpp:
    # iopt_prj=0 (new project), targname, dgsFormat, fFile
    errors: list[str] = []
    try:
        app.DefineTransferAttributes('ComImport', 'iopt_prj,targname,dgsFormat,fFile')
        try:
            com.SetAttributes([0, provisional, 'DGS File', str(dgs_path)])
        except Exception:
            # Fallback attribute-by-attribute (PF version differences).
            for name, value in (
                ('iopt_prj', 0),
                ('targname', provisional),
                ('dgsFormat', 'DGS File'),
                ('fFile', str(dgs_path)),
                ('fName', str(dgs_path)),
            ):
                if not _set_attr(com, name, value):
                    errors.append(f'No se pudo asignar ComImport.{name}')
        rc = int(com.Execute())
        if rc != 0:
            errors.append(f'ComImport.Execute() returned {rc}')
    finally:
        try:
            com.Delete()
        except Exception:
            try:
                com.DeleteObject()
            except Exception:
                pass

    prj = next((p for p in (user.GetContents('*.IntPrj') or []) if _name(p) == provisional), None)
    if prj is None:
        return fallo(*errors, 'ComImport no creó el proyecto en la raíz del usuario.',
                     carpeta_nombre=nombre_carpeta)

    # DIgSILENT puede dejar activo el proyecto recién importado, y un proyecto activo no
    # se mueve.
    active = app.GetActiveProject()
    if active is not None and active == prj:
        prj.Deactivate()
    nombre = nombre_libre(destino, pedido)
    if int(destino.Move(prj)) != 0:
        try:
            prj.Delete()
        except Exception as exc:          # se informa: el operador lo borra a mano
            errors.append(f'No se pudo borrar el proyecto provisional {provisional!r} '
                          f'de la raíz: {exc}')
        return fallo(*errors, f'No se pudo mover el proyecto importado a la carpeta '
                     f'{nombre_carpeta!r}; no se dejó en la raíz del usuario.',
                     carpeta_nombre=nombre_carpeta)
    prj.loc_name = nombre

    warnings: list[str] = []
    if nombre != pedido:
        warnings.append(f'Ya había un proyecto {pedido!r} en la carpeta {nombre_carpeta!r}; '
                        f'se importó como {nombre!r}.')
    # Por objeto, no por nombre: ActivateProject(nombre) solo busca en la raíz del usuario.
    try:
        prj.Activate()
    except Exception as exc:
        errors.append(f'No se pudo activar el proyecto {nombre!r}: {exc}')
    active_after = app.GetActiveProject()
    if active_after is None or _name(active_after) != nombre:
        errors.append(f'El proyecto activo es '
                      f'{_name(active_after) if active_after is not None else None!r}, '
                      f'no el importado {nombre!r}.')
    if not errors:
        warnings += hojas_de_los_diagramas(app, active_after)
        # 005:RF-22: importado y activo el nuevo, las versiones obsoletas del mismo proyecto sobran.
        warnings += eliminar_versiones_anteriores(app, destino, nombre, conservar)

    return {
        'project_name': nombre,
        'project_requested': pedido,
        'project_folder': nombre_carpeta,
        'project_path': nombre,
        'dgs': str(dgs_path),
        'errors': errors,
        'warnings': warnings,
        'ok': not errors,
    }


#: Sigla de la fuente en el nombre del proyecto (056:RF-1), por lo que dice la cabecera del DGS (056:RF-3).
#: «CYMDIST» es la cabecera de los DGS de TXT escritos antes del 2026-11-22: se siguen leyendo como TXT.
SIGLA_POR_ORIGEN = {'TXT': 'TXT', 'CYMDIST': 'TXT', 'Access (.mdb)': 'MDB', 'VNR-GIS': 'VNR'}


def fuente_del_dgs(dgs_path: Path) -> str | None:
    """La sigla de la fuente de un DGS (TXT, MDB o VNR), leída de su cabecera; ``None`` si no la dice.

    Una conversión de VNR-GIS se importaba como ``…_CSG_<código VNR-GIS>`` y nada en DIgSILENT decía de qué fuente
    venía (2026-11-01). Se lee del fichero que se importa, no de un parámetro: es el que queda fijado.
    """
    try:
        with open(dgs_path, encoding='utf-8', errors='replace') as f:
            for _n, linea in zip(range(12), f):
                if linea.startswith('* ') and linea.rstrip().endswith(' to DIgSILENT DGS converter'):
                    return SIGLA_POR_ORIGEN.get(linea[2:].rstrip()[:-len(' to DIgSILENT DGS converter')])
    except OSError:
        return None
    return None


def _generated_project_name(stamp: str, dgs_stem: str, fuente: str | None = None) -> str:
    """``<sello>_CSG_<fuente>_<red>`` (056:RF-1, 058:RF-4); sin fuente, ``<sello>_CSG_<red>``.

    PowerFactory loc_name está limitado a 40 caracteres. Los proyectos ya importados no se renombran ni
    se reconocen por su nombre, sino por su vínculo (056:RF-2, spec 018). La regla vive en ``carpeta_pf``,
    que ``sistema_web.py`` usa para saber qué borraría una importación antes de pedirla (005:RF-24).
    """
    from convertersmartgrid.adaptadores.carpeta_pf import nombre_de_importacion

    return nombre_de_importacion(stamp, dgs_stem, fuente)


# ---------------------------------------------------------------------------
# Persist DGS into convert out_dir (+ optional ComExport after LDF)
# ---------------------------------------------------------------------------
# Individual convert (web workspace / CLI ``--out-dir`` / ``convert_selection``)
# writes ``{feeder}.dgs`` and sidecars there. The PF gate imports from that path
# into a *new* PF project; corrections stay in-memory unless we export.
# These helpers guarantee the convert folder always holds the DGS used/validated.

_FEEDER_SIDECAR_NAMES = (
    '{feeder}_geography.json',
    '{feeder}_geography_validation.txt',
    '{feeder}_validation.json',
    '{feeder}_validation.txt',
    '{feeder}_preview.html',
    '{feeder}_preview.geojson',
    '{feeder}.xlsx',
)


def resolve_convert_out_dir(
    dgs_path: Path | str,
    persist_dir: Path | str | None = None,
) -> Path:
    """Convert output folder: explicit ``persist_dir`` or parent of the DGS."""
    if persist_dir is not None:
        return Path(persist_dir).resolve()
    return Path(dgs_path).resolve().parent


def persist_feeder_dgs(
    dgs_path: Path | str,
    *,
    out_dir: Path | str | None = None,
    copy_sidecars: bool = True,
) -> dict[str, Any]:
    """Idempotently ensure ``{feeder}.dgs`` (+ known sidecars) live in convert out_dir.

    When ``dgs_path`` already is ``out_dir/{feeder}.dgs``, this is a no-op check.
    When the gate imported from another location, copies into ``out_dir``.
    """
    src = Path(dgs_path).resolve()
    dest_dir = resolve_convert_out_dir(src, out_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    feeder = src.stem
    dest_dgs = dest_dir / f'{feeder}.dgs'
    info: dict[str, Any] = {
        'ok': False,
        'feeder': feeder,
        'out_dir': str(dest_dir),
        'dgs': str(dest_dgs),
        'source_dgs': str(src),
        'copied_dgs': False,
        'already_in_place': False,
        'sidecars': [],
        'actions': [],
        'errors': [],
        'warnings': [],
    }
    if not src.is_file():
        info['errors'].append(f'Source DGS missing: {src}')
        return info

    try:
        if dest_dgs.resolve() == src.resolve():
            info['already_in_place'] = True
            info['actions'].append(f'DGS already in convert out_dir: {dest_dgs}')
        else:
            shutil.copy2(src, dest_dgs)
            info['copied_dgs'] = True
            info['actions'].append(f'Copied DGS -> {dest_dgs}')
    except OSError as exc:
        info['errors'].append(f'Failed to persist DGS: {exc}')
        return info

    if copy_sidecars:
        src_dir = src.parent
        for pattern in _FEEDER_SIDECAR_NAMES:
            name = pattern.format(feeder=feeder)
            src_side = src_dir / name
            dest_side = dest_dir / name
            if not src_side.is_file():
                continue
            try:
                if dest_side.resolve() == src_side.resolve():
                    info['sidecars'].append({'name': name, 'status': 'already_in_place'})
                    continue
                shutil.copy2(src_side, dest_side)
                info['sidecars'].append({'name': name, 'status': 'copied', 'path': str(dest_side)})
                info['actions'].append(f'Copied sidecar -> {dest_side}')
            except OSError as exc:
                info['warnings'].append(f'Sidecar {name}: {exc}')

    info['ok'] = dest_dgs.is_file() and not info['errors']
    if not info['ok'] and not info['errors']:
        info['errors'].append(f'DGS not present after persist: {dest_dgs}')
    return info


def _find_dgs_export_definitions(app: Any) -> Any | None:
    """Locate user IntFolder whose name contains 'DGS' and 'Definition' (ApiExample).

    Solo el primer nivel del usuario, que es donde ApiExample deja esa carpeta. La
    búsqueda recursiva recorría todos los proyectos importados con sus carpetas: con la
    base de PowerFactory llena, la importación de AL197 (3 tramos) sin georreferenciación
    pasaba de 8 minutos aquí, después de que el flujo ya hubiera convergido.
    """
    try:
        user = app.GetCurrentUser()
    except Exception:
        return None
    if user is None:
        return None
    try:
        folders = list(user.GetContents('*.IntFolder', 0) or [])
    except TypeError:
        try:
            folders = list(user.GetContents('*.IntFolder') or [])
        except Exception:
            folders = []
    except Exception:
        folders = []
    for folder in folders:
        name = _name(folder)
        if 'DGS' in name.upper() and 'DEFINITION' in name.upper():
            return folder
    return None


def export_dgs_file(app: Any, dest_path: Path | str) -> dict[str, Any]:
    """Best-effort ComExport of the active project to ``dest_path``.

    Mirrors DIgSILENT ``ApiExample.cpp`` ``ExportDgsFile`` (ComExport + optional
    export-definition folder). Fragile across PF setups — callers must fall back
    to ``persist_feeder_dgs`` when this fails.
    """
    dest = Path(dest_path).resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    info: dict[str, Any] = {
        'ok': False,
        'path': str(dest),
        'method': None,
        'return_code': None,
        'errors': [],
        'warnings': [],
        'help_refs': ['Api/Example/src/ApiExample.cpp — ExportDgsFile / ComExport'],
    }

    cmd = None
    try:
        cmd = app.GetFromStudyCase('ComExport')
    except Exception:
        cmd = None
    if cmd is None:
        try:
            cmd = app.GetCaseObject('ComExport')
        except Exception:
            cmd = None
    if cmd is None:
        try:
            user = app.GetCurrentUser()
            stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
            cmd = user.CreateObject('ComExport', f'DGSExport_{stamp}') if user else None
        except Exception as exc:
            info['errors'].append(f'Could not create ComExport: {exc}')
            return info
    if cmd is None:
        info['errors'].append('ComExport unavailable (GetFromStudyCase / CreateObject failed)')
        return info

    export_defs = _find_dgs_export_definitions(app)
    formats_tried: list[str] = []
    for fmt in ('DGS File', 'ASCII File'):
        formats_tried.append(fmt)
        applied = {}
        for name, value in (
            ('dgsFormat', fmt),
            ('fFile', str(dest)),
            ('fName', str(dest)),
        ):
            if _set_attr(cmd, name, value):
                applied[name] = value
        if export_defs is not None and _set_attr(cmd, 'pPer', export_defs):
            applied['pPer'] = _name(export_defs)
        # Optional version hint from ApiExample
        _set_attr(cmd, 'dgsVer', 'V5.00')
        try:
            # Bulk transfer when API supports it (ApiExample pattern)
            try:
                app.DefineTransferAttributes('ComExport', 'dgsVer,dgsFormat,fFile,pPer')
                if export_defs is not None:
                    cmd.SetAttributes(['V5.00', fmt, str(dest), export_defs])
            except Exception:
                pass
            rc = int(cmd.Execute())
            info['return_code'] = rc
            if rc == 0 and dest.is_file() and dest.stat().st_size > 0:
                info['ok'] = True
                info['method'] = f'ComExport:{fmt}'
                info['attrs'] = applied
                break
            if rc != 0:
                info['warnings'].append(f'ComExport({fmt}).Execute returned {rc}')
            elif not dest.is_file() or dest.stat().st_size == 0:
                info['warnings'].append(f'ComExport({fmt}) produced empty/missing file')
        except Exception as exc:
            info['warnings'].append(f'ComExport({fmt}) failed: {exc}')

    if not info['ok']:
        info['errors'].append(
            'ComExport did not produce a non-empty DGS '
            f'(tried formats: {", ".join(formats_tried)}; '
            f'export_defs={"yes" if export_defs else "no"})'
        )
    return info


def persist_after_pf_gate(
    dgs_path: Path | str,
    *,
    out_dir: Path | str | None = None,
    app: Any | None = None,
    export_converged: bool = True,
    converged: bool = False,
) -> dict[str, Any]:
    """Ensure convert-folder DGS; optionally ComExport ``{feeder}_pf_converged.dgs``.

    Preference order (per product decision):
      1. Always persist/copy converter ``{feeder}.dgs`` into out_dir (idempotent).
      2. If ``converged`` and ``export_converged`` and ``app`` given, try ComExport
         into ``{feeder}_pf_converged.dgs`` in the same folder.
      3. If export fails, keep converter DGS and record a warning (do not invent
         a fake converged file).
    """
    persist = persist_feeder_dgs(dgs_path, out_dir=out_dir)
    report: dict[str, Any] = {
        'ok': bool(persist.get('ok')),
        'persist': persist,
        'export_converged': None,
        'errors': list(persist.get('errors') or []),
        'warnings': list(persist.get('warnings') or []),
        'out_dir': persist.get('out_dir'),
        'dgs': persist.get('dgs'),
        'converged_dgs': None,
    }
    if not persist.get('ok'):
        return report

    if export_converged and converged and app is not None:
        feeder = persist['feeder']
        dest = Path(persist['out_dir']) / f'{feeder}_pf_converged.dgs'
        export_info = export_dgs_file(app, dest)
        report['export_converged'] = export_info
        if export_info.get('ok'):
            report['converged_dgs'] = export_info.get('path')
            report['warnings'].extend(export_info.get('warnings') or [])
        else:
            report['warnings'].append(
                'ComExport of converged project failed — converter DGS remains in '
                f"{persist['out_dir']} as {Path(persist['dgs']).name}. "
                'PF in-memory corrections (outserv/load scale) are not on disk.'
            )
            report['warnings'].extend(export_info.get('warnings') or [])
            for err in export_info.get('errors') or []:
                report['warnings'].append(f'export: {err}')
    elif export_converged and converged and app is None:
        report['warnings'].append(
            'Converged export requested but no PF app handle — only converter DGS persisted'
        )

    report['ok'] = bool(persist.get('ok')) and not report['errors']
    return report


def _pick_named(objects: list[Any], *, prefer_substrings: tuple[str, ...]) -> Any | None:
    if not objects:
        return None
    lowered = [(obj, _name(obj).casefold()) for obj in objects]
    for needle in prefer_substrings:
        for obj, name in lowered:
            if needle in name:
                return obj
    return objects[0]


def activate_base_study_and_scenario(app: Any) -> dict[str, Any]:
    """Activate Study Case base + Operation Scenario base when present."""
    info: dict[str, Any] = {
        'study_case': None,
        'scenario': None,
        'study_activated': False,
        'scenario_activated': False,
        'errors': [],
        'warnings': [],
    }

    study_folder = None
    scen_folder = None
    try:
        study_folder = app.GetProjectFolder('study')
    except Exception:
        pass
    try:
        scen_folder = app.GetProjectFolder('scen')
    except Exception:
        pass

    cases = _contents(study_folder, '*.IntCase') if study_folder else []
    if not cases:
        cases = _calc_objects(app, '*.IntCase')
    scenarios = _contents(scen_folder, '*.IntScenario') if scen_folder else []
    if not scenarios:
        scenarios = _calc_objects(app, '*.IntScenario')

    case = _pick_named(
        cases,
        prefer_substrings=('base', 'estudio base', 'study case', 'caso base', 'grund'),
    )
    scenario = _pick_named(
        scenarios,
        prefer_substrings=('base', 'operacion', 'operation', 'escenario base', 'betrieb'),
    )

    if case is None:
        info['warnings'].append('No IntCase found — using whatever study case PF left active')
    else:
        info['study_case'] = _name(case)
        try:
            rc = int(case.Activate())
            active_after = app.GetActiveStudyCase()
            already = active_after is not None and _name(active_after) == _name(case)
            # DIgSILENT may return 1 when the case is already active.
            info['study_activated'] = rc == 0 or already
            if not info['study_activated']:
                info['errors'].append(f'StudyCase.Activate() returned {rc}')
            elif rc != 0:
                info['warnings'].append(
                    f'StudyCase.Activate() returned {rc} but active case is {_name(active_after)!r} (treated OK)'
                )
        except Exception as exc:
            info['errors'].append(f'StudyCase.Activate failed: {exc}')

    if scenario is None:
        info['warnings'].append(
            'No IntScenario found — operation scenario not activated '
            '(PF may still run LDF on default state)'
        )
    else:
        info['scenario'] = _name(scenario)
        try:
            rc = int(scenario.Activate())
            active_after = app.GetActiveScenario()
            already = active_after is not None and _name(active_after) == _name(scenario)
            info['scenario_activated'] = rc == 0 or already
            if not info['scenario_activated']:
                info['errors'].append(f'Scenario.Activate() returned {rc}')
            elif rc != 0:
                info['warnings'].append(
                    f'Scenario.Activate() returned {rc} but active scenario is {_name(active_after)!r} (treated OK)'
                )
        except Exception as exc:
            info['errors'].append(f'Scenario.Activate failed: {exc}')

    active_case = app.GetActiveStudyCase()
    active_scen = app.GetActiveScenario()
    info['active_study_case'] = _name(active_case) if active_case else None
    info['active_scenario'] = _name(active_scen) if active_scen else None
    return info


def ensure_operation_scenario(
    app: Any,
    *,
    name: str = 'Operation Scenario',
) -> dict[str, Any]:
    """Find an IntScenario or create one, then activate it.

    DIgSILENT DGS imports often leave Study Case present but no operation
    scenario; load flow can still run, but web/acceptance expect an explicit
    IntScenario for operating state.
    """
    info: dict[str, Any] = {
        'scenario': None,
        'created': False,
        'activated': False,
        'errors': [],
        'warnings': [],
    }

    scen_folder = None
    try:
        scen_folder = app.GetProjectFolder('scen')
    except Exception:
        pass

    scenarios = _contents(scen_folder, '*.IntScenario') if scen_folder else []
    if not scenarios:
        scenarios = _calc_objects(app, '*.IntScenario')

    scenario = _pick_named(
        scenarios,
        prefer_substrings=('base', 'operacion', 'operation', 'escenario', 'betrieb'),
    )

    if scenario is None:
        parent = scen_folder
        if parent is None:
            try:
                parent = app.GetActiveProject()
            except Exception:
                parent = None
        if parent is None:
            info['errors'].append('No scenario folder / active project to create IntScenario')
            return info
        try:
            scenario = parent.CreateObject('IntScenario', name)
            if scenario is None:
                info['errors'].append(f'CreateObject(IntScenario, {name!r}) returned None')
                return info
            info['created'] = True
        except Exception as exc:
            info['errors'].append(f'CreateObject(IntScenario) failed: {exc}')
            return info

    info['scenario'] = _name(scenario)
    try:
        rc = int(scenario.Activate())
        active_after = app.GetActiveScenario()
        already = active_after is not None and _name(active_after) == _name(scenario)
        info['activated'] = rc == 0 or already
        if not info['activated']:
            info['errors'].append(f'Scenario.Activate() returned {rc}')
        elif rc != 0:
            info['warnings'].append(
                f'Scenario.Activate() returned {rc} but active scenario is '
                f'{_name(active_after)!r} (treated OK)'
            )
    except Exception as exc:
        info['errors'].append(f'Scenario.Activate failed: {exc}')

    if info['created'] and info['activated']:
        # Un escenario se define al guardarlo (manual PF 2024, 15.2) y no se guarda
        # solo (15.3.2): creado y activado sin Save quedaba vacío, y al reabrir el
        # proyecto activarlo no cargaba ningún dato de operación.
        try:
            scenario.Save()
        except Exception as exc:
            info['warnings'].append(f'Scenario.Save failed: {exc}')

    active_scen = app.GetActiveScenario()
    info['active_scenario'] = _name(active_scen) if active_scen else None
    return info


# ---------------------------------------------------------------------------
# Load flow + non-convergence corrections
# ---------------------------------------------------------------------------
# Correction order follows DIgSILENT User Manual §24.6 (Troubleshooting Load
# Flow Calculation Problems): relax regulation/limits → restore sources →
# remove unsupplied loads → shed/scale load → isolate islands → restore scale.
# Attribute names from PF Help localisation (ComLdf.*) and User Manual ch. 24.3.

CORRECTION_INTENTS: tuple[str, ...] = (
    'relaxed_ldf_options',
    'source_in_service',
    'disconnect_floating_loads',
    'scale_loads_50',
    'island_out_of_service',
    'scale_loads_75',
    'scale_loads_100',
)

# ComLdf.Execute return codes — PythonReference §5.4.23 ComLdf.Execute
_COMLDF_RC_MEANING: dict[int, str] = {
    0: 'OK',
    1: 'divergence of inner loops (often voltage stability / excess load)',
    2: 'divergence of outer loops (taps / Q-limits / shunt switching)',
}

# Documented ComLdf options applied for “relaxed” retries (User Manual §24.6.5
# and §24.3.1: disable reactive limits, disable auto taps; §24.4.5 flat start;
# Automatic Model Adaptation for Convergence = iopt_lev).
_RELAXED_COMLDF_ATTRS: tuple[tuple[str, Any], ...] = (
    ('iopt_lim', 0),       # Consider reactive power limits = off
    ('iopt_plim', 0),      # Consider active power limits = off
    ('iopt_at', 0),        # Automatic tap adjustment of transformers = off
    ('iopt_asht', 0),      # Automatic tap adjustment of shunts = off
    ('iPST_at', 0),        # Automatic tap adjustment of phase shifters = off
    ('iopt_pq', 0),        # Consider Voltage Dependency of Loads = off
    ('iopt_fl', 1),        # Flat Start = on (default AC initialisation)
    ('iopt_lev', 1),       # Automatic Model Adaptation for Convergence = on
    ('iopt_noinit', 0),    # do not force start-from-last-results
)


def _configure_comldf(
    cmd: Any,
    *,
    relaxed: bool = False,
    iopt_net: int | None = None,
    iopt_pq: int | None = None,
    iopt_lim: int | None = None,
    show_progress: bool = False,
) -> dict[str, Any]:
    """Set ComLdf attributes per DIgSILENT Help; return applied map."""
    applied: dict[str, Any] = {}
    # User Manual §24.3.1.1 / DPL: iopt_net=0 balanced AC, 1 unbalanced, …
    net_opt = 0 if iopt_net is None else iopt_net
    if _set_attr(cmd, 'iopt_net', net_opt):
        applied['iopt_net'] = net_opt

    if relaxed:
        for name, value in _RELAXED_COMLDF_ATTRS:
            if _set_attr(cmd, name, value):
                applied[name] = value
        # Caller overrides win when explicitly provided.
        if iopt_lim is not None and _set_attr(cmd, 'iopt_lim', iopt_lim):
            applied['iopt_lim'] = iopt_lim
        if iopt_pq is not None and _set_attr(cmd, 'iopt_pq', iopt_pq):
            applied['iopt_pq'] = iopt_pq
    else:
        # Standard MV feeder defaults: balanced AC; keep vendor defaults for
        # regulation unless the caller overrides.
        if iopt_lim is not None and _set_attr(cmd, 'iopt_lim', iopt_lim):
            applied['iopt_lim'] = iopt_lim
        if iopt_pq is not None and _set_attr(cmd, 'iopt_pq', iopt_pq):
            applied['iopt_pq'] = iopt_pq

    if show_progress and _set_attr(cmd, 'iopt_show', 1):
        # User Manual §24.6.4 — Show Convergence Progress Report
        applied['iopt_show'] = 1
    return applied


def execute_load_flow(
    app: Any,
    *,
    relaxed: bool = False,
    iopt_net: int | None = None,
    iopt_pq: int | None = None,
    iopt_lim: int | None = None,
    show_progress: bool = False,
) -> dict[str, Any]:
    """Execute ComLdf on the active study case and report IsLdfValid.

    Uses ``GetFromStudyCase('ComLdf')`` (creates command if missing — DPL /
    PythonReference). Validates with ``Application.IsLdfValid()``
    (ApiExample.cpp / PythonReference).
    """
    result: dict[str, Any] = {
        'pass': False,
        'return_code': None,
        'return_meaning': None,
        'ldf_valid': None,
        'relaxed': relaxed,
        'comldf_attrs': {},
        'errors': [],
        'help_refs': [
            'UserManual §24.3 ComLdf options / §24.6 troubleshooting',
            'PythonReference §5.4.23 ComLdf.Execute / Application.IsLdfValid',
        ],
    }
    try:
        # DPL GetFromStudyCase*: creates the command when absent (study-case
        # pattern — User Manual §12.8 Commands).
        cmd = app.GetFromStudyCase('ComLdf')
        if cmd is None:
            result['errors'].append('ComLdf not found/created in active study case')
            return result
        if iopt_net is None:
            # 054:RF-7: una red con líneas o trafos de menos de 3 fases, en desequilibrado; con
            # el equilibrado sus SED monofásicas quedaban a 0 pu (caso real, 2026-11-01).
            from convertersmartgrid.adaptadores.dgs import red_con_monofasicos

            if red_con_monofasicos(app):
                iopt_net = 1
                result['desequilibrado_por_fases'] = True
        result['comldf_attrs'] = _configure_comldf(
            cmd,
            relaxed=relaxed,
            iopt_net=iopt_net,
            iopt_pq=iopt_pq,
            iopt_lim=iopt_lim,
            show_progress=show_progress,
        )
        rc = int(cmd.Execute())
        result['return_code'] = rc
        result['return_meaning'] = _COMLDF_RC_MEANING.get(rc, f'unknown return code {rc}')
        ldf_valid = None
        try:
            ldf_valid = int(app.IsLdfValid()) == 1
        except Exception:
            try:
                ldf_valid = bool(app.Execute('IsLdfValid'))
            except Exception:
                ldf_valid = rc == 0
        result['ldf_valid'] = ldf_valid
        result['pass'] = rc == 0 and bool(ldf_valid)
        if rc != 0:
            result['errors'].append(
                f'Load flow ComLdf.Execute returned {rc} '
                f'({result["return_meaning"]})'
            )
        elif not ldf_valid:
            result['errors'].append('Load flow executed but IsLdfValid is false (no convergence)')
    except Exception as exc:
        result['errors'].append(f'Load flow execution failed: {exc}')
    return result


def _is_out_of_service(obj: Any) -> bool:
    val = _attr(obj, 'outserv', 0)
    try:
        return int(val) != 0
    except (TypeError, ValueError):
        return bool(val)


def _set_outserv(obj: Any, value: int) -> bool:
    return _set_attr(obj, 'outserv', value)


def _scale_load_powers(load: Any, factor: float, originals: dict[int, dict[str, float]]) -> bool:
    """Scale plini/qlini (or plinir/…) by factor relative to first-seen originals."""
    key = id(load)
    attrs = ('plini', 'qlini', 'plinir', 'plinis', 'plinit', 'qlinir', 'qlinis', 'qlinit')
    if key not in originals:
        snap: dict[str, float] = {}
        for name in attrs:
            raw = _attr(load, name, None)
            if raw is None:
                continue
            try:
                snap[name] = float(raw)
            except (TypeError, ValueError):
                continue
        originals[key] = snap
    snap = originals[key]
    if not snap:
        return False
    ok = False
    for name, base in snap.items():
        if _set_attr(load, name, base * factor):
            ok = True
    return ok


def _load_has_terminal(load: Any) -> bool:
    cub = _one_terminal_cubicle(load)
    return _terminal_of_cubicle(cub) is not None


def _sources(app: Any) -> list[Any]:
    found = _calc_objects(app, '*.ElmXnet')
    found.extend(_calc_objects(app, '*.ElmVac'))
    return found


def _loads(app: Any) -> list[Any]:
    return _calc_objects(app, '*.ElmLod')


def diagnose_nonconvergence(app: Any, *, last_ldf: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect likely causes when ComLdf does not converge.

    Grounded in User Manual §24.6 (unsupplied areas / islands, excess demand,
    outer-loop tap/Q-limit issues) and the PF object model (``outserv``,
    ElmXnet/ElmVac sources, ElmLod cubicle→terminal connectivity).
    """
    sources = _sources(app)
    loads = _loads(app)
    sources_oos = [_name(s) for s in sources if _is_out_of_service(s)]
    sources_ok = [_name(s) for s in sources if not _is_out_of_service(s)]
    floating = [_name(ld) for ld in loads if not _load_has_terminal(ld)]
    loads_oos = [_name(ld) for ld in loads if _is_out_of_service(ld)]
    loads_in = [ld for ld in loads if not _is_out_of_service(ld)]

    messages: list[str] = []
    try:
        # Best-effort: recent output window text (API varies by PF version).
        for method_name in ('GetOutputWindow', 'GetOutputWindowContent'):
            method = getattr(app, method_name, None)
            if method is None:
                continue
            try:
                text = method()
            except TypeError:
                text = method(0)
            if text:
                messages.append(str(text)[:2000])
            break
    except Exception:
        pass

    issues: list[str] = []
    if last_ldf and last_ldf.get('return_code') not in (None, 0):
        meaning = last_ldf.get('return_meaning') or _COMLDF_RC_MEANING.get(
            int(last_ldf['return_code']), ''
        )
        issues.append(
            f"ComLdf.Execute rc={last_ldf.get('return_code')} — {meaning} "
            '(PythonReference §5.4.23)'
        )
        if int(last_ldf.get('return_code') or 0) == 1:
            issues.append(
                'Inner-loop divergence hint (User Manual §24.6.4): excess P demand, '
                'weak feed, or voltage collapse — try load scaling / shed floating loads'
            )
        if int(last_ldf.get('return_code') or 0) == 2:
            issues.append(
                'Outer-loop divergence hint (User Manual §24.6.5): disable auto taps '
                '(iopt_at) and reactive limits (iopt_lim) — relaxed ComLdf options'
            )
    if not sources:
        issues.append('No ElmXnet/ElmVac voltage source found (no slack / external grid)')
    if sources_oos and not sources_ok:
        issues.append(
            f'All voltage sources out of service (outserv≠0): {sources_oos[:10]} '
            '(User Manual: calculations only on in-service equipment)'
        )
    elif sources_oos:
        issues.append(f'Some sources out of service (outserv≠0): {sources_oos[:10]}')
    if floating:
        issues.append(
            f'Loads without terminal connection (unsupplied / floating — §24.6.3): '
            f'{floating[:15]}'
        )
    if loads_in and not sources_ok:
        issues.append('Loads in service but no in-service source → unsupplied area (§24.6.3)')
    if not issues:
        issues.append(
            'No structural issue detected; try relaxed ComLdf options '
            '(iopt_lim/iopt_at/iopt_fl/iopt_lev) or load scaling (§24.6)'
        )

    return {
        'issues': issues,
        'sources_total': len(sources),
        'sources_in_service': sources_ok,
        'sources_out_of_service': sources_oos,
        'loads_total': len(loads),
        'loads_out_of_service': loads_oos,
        'floating_loads': floating,
        'pf_messages_sample': messages[:3],
        'help_refs': [
            'UserManual §24.6 Troubleshooting Load Flow Calculation Problems',
            'Element attribute outserv = Out of Service (localisation)',
        ],
    }


def apply_correction_intent(
    app: Any,
    intent: str,
    diagnosis: dict[str, Any],
    *,
    load_scale_originals: dict[int, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Apply one correction intent; returns description of the solution applied.

    Intents mirror DIgSILENT-documented countermeasures (User Manual §24.6):
    relax ComLdf regulation/limits, restore sources (``outserv=0``), take
    unsupplied loads out of service, scale/shed load, handle islands.
    """
    originals = load_scale_originals if load_scale_originals is not None else {}
    applied: dict[str, Any] = {
        'intent': intent,
        'ok': False,
        'solution': '',
        'actions': [],
        'changes': [],
        'errors': [],
        'help_refs': [],
    }

    if intent == 'relaxed_ldf_options':
        applied['ok'] = True
        applied['solution'] = (
            'Reintentar ComLdf con opciones documentadas: iopt_lim=0, iopt_at=0, '
            'iopt_fl=1 (flat start), iopt_lev=1 (Automatic Model Adaptation).'
        )
        applied['actions'].append(
            'next Execute uses _RELAXED_COMLDF_ATTRS '
            '(User Manual §24.3.1 / §24.6.5 / localisation ComLdf.*)'
        )
        applied['help_refs'] = [
            'UserManual §24.6.5 — load flow without reactive limits / without auto taps',
            'localisation: ComLdf.iopt_lim / iopt_at / iopt_fl / iopt_lev',
        ]
        return applied

    if intent == 'source_in_service':
        changed = []
        for src in _sources(app):
            if _is_out_of_service(src) and _set_outserv(src, 0):
                changed.append(_name(src))
                applied['changes'].append({
                    'object': _name(src), 'class': _classname(src), 'field': 'outserv',
                    'before': 1, 'after': 0,
                })
        applied['ok'] = True
        applied['solution'] = (
            'Poner fuentes de tensión (ElmXnet/ElmVac) en servicio (outserv=0).'
        )
        applied['actions'] = [f'outserv=0 → {n}' for n in changed] or ['ninguna fuente estaba fuera']
        applied['help_refs'] = ['Element attribute outserv = Out of Service']
        return applied

    if intent == 'disconnect_floating_loads':
        floating_names = set(diagnosis.get('floating_loads') or [])
        changed = []
        for ld in _loads(app):
            if _name(ld) in floating_names or not _load_has_terminal(ld):
                before = _attr(ld, 'outserv', 0)
                if _set_outserv(ld, 1):
                    changed.append(_name(ld))
                    applied['changes'].append({
                        'object': _name(ld), 'class': _classname(ld), 'field': 'outserv',
                        'before': before, 'after': 1,
                    })
        applied['ok'] = True
        applied['solution'] = (
            'Sacar de servicio cargas sin conexión a terminal (áreas no alimentadas §24.6.3).'
        )
        applied['actions'] = [f'outserv=1 → {n}' for n in changed] or ['no había cargas flotantes']
        applied['help_refs'] = ['UserManual §24.6.3 — unsupplied areas']
        return applied

    if intent in ('scale_loads_50', 'scale_loads_75', 'scale_loads_100'):
        factor = {'scale_loads_50': 0.5, 'scale_loads_75': 0.75, 'scale_loads_100': 1.0}[intent]
        changed = 0
        for ld in _loads(app):
            if _is_out_of_service(ld):
                continue
            before = {
                name: _attr(ld, name, None)
                for name in ('plini', 'qlini', 'plinir', 'plinis', 'plinit',
                             'qlinir', 'qlinis', 'qlinit')
                if _attr(ld, name, None) is not None
            }
            if _scale_load_powers(ld, factor, originals):
                changed += 1
                for name, value in before.items():
                    after = _attr(ld, name, None)
                    if after != value:
                        applied['changes'].append({
                            'object': _name(ld), 'class': _classname(ld), 'field': name,
                            'before': value, 'after': after,
                        })
        applied['ok'] = True
        applied['solution'] = (
            f'Escalar potencias de cargas activas al {int(factor * 100)}% del valor original '
            '(load shedding / rebalance — User Manual §24.6.4).'
        )
        applied['actions'].append(f'scaled {changed} loads to {factor}')
        applied['help_refs'] = [
            'UserManual §24.6.4 — load shedding for voltage stability',
            'ElmLod plini/qlini (or phasewise plinir…)',
        ]
        return applied

    if intent == 'island_out_of_service':
        # User Manual §24.6.3: unsupplied / isolated areas need a slack or must
        # be taken out of service. We OOS floating loads and restore sources.
        changed = []
        for ld in _loads(app):
            if _is_out_of_service(ld):
                continue
            if not _load_has_terminal(ld):
                before = _attr(ld, 'outserv', 0)
                if _set_outserv(ld, 1):
                    changed.append(_name(ld))
                    applied['changes'].append({
                        'object': _name(ld), 'class': _classname(ld), 'field': 'outserv',
                        'before': before, 'after': 1,
                    })
        for src in _sources(app):
            if _is_out_of_service(src) and _set_outserv(src, 0):
                changed.append(f'source:{_name(src)}')
                applied['changes'].append({
                    'object': _name(src), 'class': _classname(src), 'field': 'outserv',
                    'before': 1, 'after': 0,
                })
        applied['ok'] = True
        applied['solution'] = (
            'Sacar de servicio elementos claramente desconectados; asegurar fuente en servicio '
            '(islas / unsupplied areas — User Manual §24.6.3).'
        )
        applied['actions'] = [f'oos/restore → {n}' for n in changed] or ['sin cambios adicionales']
        applied['help_refs'] = ['UserManual §24.6.3 — isolated / unsupplied areas']
        return applied

    applied['errors'].append(f'Unknown correction intent: {intent}')
    return applied


def run_load_flow_until_converged(
    app: Any,
    *,
    max_intents: int = 7,
    intents: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Run ComLdf; on failure diagnose and apply correction intents until pass or exhausted."""
    sequence = list(intents or CORRECTION_INTENTS)[:max_intents]
    load_scale_originals: dict[int, dict[str, float]] = {}
    attempts: list[dict[str, Any]] = []

    first = execute_load_flow(app, relaxed=False)
    attempts.append({
        'attempt': 0,
        'phase': 'initial',
        'load_flow': first,
        'diagnosis': None,
        'correction': None,
    })
    if first.get('pass'):
        return {
            'pass': True,
            'attempts': attempts,
            'final_load_flow': first,
            'converged_after_intent': None,
        }

    diagnosis = diagnose_nonconvergence(app, last_ldf=first)
    attempts[-1]['diagnosis'] = diagnosis

    for idx, intent in enumerate(sequence, start=1):
        correction = apply_correction_intent(
            app,
            intent,
            diagnosis,
            load_scale_originals=load_scale_originals,
        )
        relaxed = intent == 'relaxed_ldf_options'
        ldf = execute_load_flow(app, relaxed=relaxed, show_progress=(idx == 1))
        entry = {
            'attempt': idx,
            'phase': 'correction',
            'intent': intent,
            'diagnosis': diagnosis,
            'correction': correction,
            'load_flow': ldf,
        }
        attempts.append(entry)
        if ldf.get('pass'):
            return {
                'pass': True,
                'attempts': attempts,
                'final_load_flow': ldf,
                'converged_after_intent': intent,
            }
        diagnosis = diagnose_nonconvergence(app, last_ldf=ldf)
        entry['diagnosis_after'] = diagnosis

    return {
        'pass': False,
        'attempts': attempts,
        'final_load_flow': attempts[-1]['load_flow'],
        'converged_after_intent': None,
        'exhausted': True,
        'final_diagnosis': diagnosis,
    }


# ---------------------------------------------------------------------------
# Study suite (extensible Com* runners for MV feeders)
# ---------------------------------------------------------------------------
# Registry of calculation modules. Each runner uses GetFromStudyCase(<Com*>)
# per User Manual §12.8 / DPL GetFromStudyCase*. Add new studies by registering
# a callable — do not claim modules that are not wired.

DEFAULT_STUDY_SUITE: tuple[str, ...] = (
    'load_flow',
    'short_circuit',
)

# Documented stubs — not executed until a runner is registered.
STUDY_SUITE_GAPS: dict[str, str] = {
    'contingency': 'ComContingency / ComSimoutage - not wired (needs contingency set)',
    'opf': 'ComOpf - not wired (optimisation licence / objective setup)',
    'rms': 'ComInc + ComSim - not wired (dynamic models beyond steady-state feeder gate)',
    'harmonics': 'ComHldf / harmonics - not wired',
    'reliability': 'ComNmink - not wired',
}


def execute_short_circuit(
    app: Any,
    *,
    all_busbars: bool = True,
    max_currents: bool = True,
    three_phase: bool = True,
) -> dict[str, Any]:
    """Execute ComShc (short-circuit) on the active study case.

    Attribute names from PF Help localisation (ComShc.iopt_*). Method defaults
    prefer IEC 60909 when the flag exists; values are applied defensively so
    missing licence / older schemas still report a clear status.

    Help: User Manual ch. 25 Short-Circuit Analysis; PythonReference §5.4.43 ComShc.
    """
    result: dict[str, Any] = {
        'study': 'short_circuit',
        'command': 'ComShc',
        'pass': False,
        'available': False,
        'return_code': None,
        'comshc_attrs': {},
        'fault_type': None,
        'errors': [],
        'warnings': [],
        'help_refs': [
            'UserManual ch. 25 Short-Circuit Analysis',
            'PythonReference §5.4.43 ComShc',
            'localisation: ComShc.iopt_mde / iopt_allbus / iopt_max / iopt_3psc',
        ],
    }
    try:
        cmd = app.GetFromStudyCase('ComShc')
    except Exception as exc:
        result['errors'].append(f'GetFromStudyCase(ComShc) failed: {exc}')
        result['warnings'].append(
            'ComShc unavailable — short-circuit module missing, not licensed, '
            'or API rejected creation (check PF licence)'
        )
        return result
    if cmd is None:
        result['errors'].append('ComShc not found/created in active study case')
        result['warnings'].append(
            'ComShc unavailable — likely missing short-circuit licence/module'
        )
        return result
    result['available'] = True

    # Defensive attribute set (only applied when SetAttribute succeeds).
    desired: list[tuple[str, Any]] = []
    # Method: prefer IEC 60909 flag when present; else leave vendor default.
    desired.append(('iopt_iec', 1))
    if all_busbars:
        # localisation: At: User Selection | Busbars and Junction Nodes | All Busbars
        desired.append(('iopt_allbus', 2))
    if max_currents:
        desired.append(('iopt_max', 1))
        desired.append(('iopt_min', 0))
    if three_phase:
        desired.append(('iopt_3psc', 1))
        desired.append(('iopt_shc', 0))  # Fault Type enum — 3ph when supported
    applied: dict[str, Any] = {}
    for name, value in desired:
        if _set_attr(cmd, name, value):
            applied[name] = value
    result['comshc_attrs'] = applied

    try:
        fault = None
        try:
            fault = int(cmd.GetFaultType())
        except Exception:
            fault = _attr(cmd, 'iopt_shc', None)
        result['fault_type'] = fault
    except Exception:
        pass

    try:
        rc = int(cmd.Execute())
        result['return_code'] = rc
        result['pass'] = rc == 0
        if rc != 0:
            msg = (
                f'ComShc.Execute returned {rc} — calculation failed or module '
                'not licensed for this project'
            )
            result['errors'].append(msg)
            # Common licence / method failures surface as non-zero rc.
            err_l = msg.lower()
            if 'licen' in err_l or rc in (1, 2, 3):
                result['warnings'].append(
                    'If the short-circuit licence is missing, PF still exposes ComShc '
                    'but Execute fails — see licence manager / Help licence extensions'
                )
    except Exception as exc:
        result['errors'].append(f'ComShc.Execute failed: {exc}')
        result['warnings'].append(
            'Short-circuit execution raised — often licence/module or incomplete '
            'fault setup on imported DGS feeder'
        )
    return result


def _run_study_load_flow(
    app: Any,
    *,
    fix_until_converge: bool = True,
    max_intents: int = 7,
) -> dict[str, Any]:
    if fix_until_converge:
        loop = run_load_flow_until_converged(app, max_intents=max_intents)
    else:
        ldf = execute_load_flow(app, relaxed=False)
        loop = {
            'pass': bool(ldf.get('pass')),
            'attempts': [{'attempt': 0, 'phase': 'initial', 'load_flow': ldf}],
            'final_load_flow': ldf,
            'converged_after_intent': None,
        }
    return {
        'study': 'load_flow',
        'command': 'ComLdf',
        'pass': bool(loop.get('pass')),
        'available': True,
        'load_flow_loop': loop,
        'errors': [] if loop.get('pass') else ['Load flow did not converge'],
        'warnings': [],
        'help_refs': [
            'UserManual §12.8 / §24 ComLdf',
            'PythonReference §5.4.23 ComLdf',
        ],
    }


def _run_study_short_circuit(app: Any, **_kwargs: Any) -> dict[str, Any]:
    return execute_short_circuit(app)


# study_id → runner(app, **kwargs) -> dict
STUDY_REGISTRY: dict[str, Any] = {
    'load_flow': _run_study_load_flow,
    'short_circuit': _run_study_short_circuit,
}


def list_study_suite() -> dict[str, Any]:
    """Describe runnable studies and documented gaps (for CLI/docs/tests)."""
    return {
        'default': list(DEFAULT_STUDY_SUITE),
        'registered': sorted(STUDY_REGISTRY.keys()),
        'gaps': dict(STUDY_SUITE_GAPS),
    }


def run_study_suite(
    app: Any,
    studies: tuple[str, ...] | list[str] | None = None,
    *,
    fix_until_converge: bool = True,
    max_intents: int = 7,
) -> dict[str, Any]:
    """Run a coherent study suite on the active project/study case.

    Default: load_flow (ComLdf, optional fix-until-converge) then short_circuit
    (ComShc). Unknown study ids are reported; known gaps are documented without
    claiming execution.
    """
    wanted = list(studies or DEFAULT_STUDY_SUITE)
    report: dict[str, Any] = {
        'ok': True,
        'studies_requested': wanted,
        'results': [],
        'errors': [],
        'warnings': [],
        'gaps_noted': [],
        'registry': list_study_suite(),
    }
    for study_id in wanted:
        if study_id in STUDY_SUITE_GAPS and study_id not in STUDY_REGISTRY:
            note = STUDY_SUITE_GAPS[study_id]
            report['gaps_noted'].append({'study': study_id, 'note': note})
            report['warnings'].append(f'Study {study_id!r} not wired: {note}')
            continue
        runner = STUDY_REGISTRY.get(study_id)
        if runner is None:
            report['errors'].append(f'Unknown study {study_id!r} — not in STUDY_REGISTRY')
            report['ok'] = False
            continue
        try:
            result = runner(
                app,
                fix_until_converge=fix_until_converge,
                max_intents=max_intents,
            )
        except Exception as exc:
            result = {
                'study': study_id,
                'pass': False,
                'available': False,
                'errors': [f'Study runner crashed: {exc}'],
                'warnings': [],
            }
        report['results'].append(result)
        report['warnings'].extend(result.get('warnings') or [])
        if not result.get('pass'):
            # Short-circuit may be unavailable (licence) without failing the
            # whole suite hard — mark warning but keep ok=False only for LDF
            # failure or hard errors.
            if study_id == 'load_flow':
                report['ok'] = False
                report['errors'].extend(result.get('errors') or [])
            elif not result.get('available'):
                report['warnings'].append(
                    f'{study_id}: module not available / not licensed — NO_APLICA'
                )
            else:
                report['ok'] = False
                report['errors'].extend(result.get('errors') or [])
    return report


def run_import_activate_flow(
    app: Any,
    dgs_path: Path,
    *,
    project_name: str | None = None,
    carpeta: str | None = None,
    feeder_metadata_path: Path | str | None = None,
    ensure_scenario: bool = True,
    run_load_flow_flag: bool = True,
    fix_until_converge: bool = True,
    max_intents: int = 7,
    run_studies: bool = False,
    studies: tuple[str, ...] | None = None,
    persist_dgs: bool = True,
    persist_dir: Path | str | None = None,
    export_converged_dgs: bool = True,
    conservar: Sequence[str] = (),
) -> dict[str, Any]:
    """Import DGS, activate study/scenario, run load flow and optional study suite.

    After a successful import, persists ``{feeder}.dgs`` into the convert out_dir
    (``persist_dir`` or parent of ``dgs_path``). When LDF converges, optionally
    tries ComExport to ``{feeder}_pf_converged.dgs`` in the same folder.
    """
    report: dict[str, Any] = {
        'dgs': str(Path(dgs_path).resolve()),
        'ok': False,
        'import': None,
        'study_scenario': None,
        'scenario_ensure': None,
        'feeder_metadata': None,
        'load_flow_loop': None,
        'study_suite': None,
        'dgs_persist': None,
        'errors': [],
        'warnings': [],
    }

    try:
        import_info = import_dgs_file(app, Path(dgs_path), project_name=project_name,
                                      carpeta=carpeta, conservar=conservar)
    except Exception as exc:
        report['errors'].append(f'DGS import failed: {exc}')
        return report
    report['import'] = import_info
    time.sleep(0.5)
    if not import_info.get('ok'):
        report['errors'].extend(import_info.get('errors') or [])
        return report

    study_info = activate_base_study_and_scenario(app)
    report['study_scenario'] = study_info
    report['warnings'].extend(study_info.get('warnings') or [])
    report['errors'].extend(study_info.get('errors') or [])

    if ensure_scenario and not study_info.get('scenario_activated'):
        scen_info = ensure_operation_scenario(app)
        report['scenario_ensure'] = scen_info
        report['warnings'].extend(scen_info.get('warnings') or [])
        report['errors'].extend(scen_info.get('errors') or [])
        # Refresh study_scenario active fields for callers.
        if scen_info.get('activated'):
            study_info['scenario'] = scen_info.get('scenario')
            study_info['scenario_activated'] = True
            study_info['active_scenario'] = scen_info.get('active_scenario')

    try:
        metadata = apply_imported_feeder_metadata_and_restore(
            app, import_info, dgs_path, feeder_metadata_path,
            restore_study=True, ensure_scenario=ensure_scenario,
        )
        report['feeder_metadata'] = metadata
        if metadata.get('warning'):
            report['warnings'].append(metadata['warning'])
        if metadata.get('study_restore', {}).get('errors'):
            report['errors'].extend(metadata['study_restore']['errors'])
    except Exception as exc:
        report['feeder_metadata'] = {
            'status': 'failed',
            'error': str(exc),
            'rollback': getattr(exc, 'rollback', {
                'status': 'NOT_AVAILABLE', 'attempted': False, 'restored': 0,
            }),
        }
        report['errors'].append(f'Feeder metadata assignment failed: {exc}')

    if run_studies:
        suite = run_study_suite(
            app,
            studies=studies,
            fix_until_converge=fix_until_converge,
            max_intents=max_intents,
        )
        report['study_suite'] = suite
        # Prefer attaching LDF loop from suite for callers.
        for res in suite.get('results') or []:
            if res.get('study') == 'load_flow':
                report['load_flow_loop'] = res.get('load_flow_loop')
                break
        report['warnings'].extend(suite.get('warnings') or [])
        if not suite.get('ok'):
            report['errors'].extend(suite.get('errors') or [])
    elif run_load_flow_flag:
        if fix_until_converge:
            loop = run_load_flow_until_converged(app, max_intents=max_intents)
        else:
            ldf = execute_load_flow(app, relaxed=False)
            loop = {
                'pass': bool(ldf.get('pass')),
                'attempts': [{'attempt': 0, 'phase': 'initial', 'load_flow': ldf}],
                'final_load_flow': ldf,
                'converged_after_intent': None,
            }
        report['load_flow_loop'] = loop
        if not loop.get('pass'):
            report['errors'].append('Load flow did not converge after corrections')
            final_diag = loop.get('final_diagnosis') or (
                (loop.get('attempts') or [{}])[-1].get('diagnosis')
            )
            if final_diag and final_diag.get('issues'):
                for issue in final_diag['issues']:
                    report['warnings'].append(f'LDF diagnosis: {issue}')

    if persist_dgs:
        converged = bool((report.get('load_flow_loop') or {}).get('pass'))
        # Persist even when LDF was not requested (import-only validation).
        if not run_load_flow_flag and not run_studies:
            converged = False
        persist_report = persist_after_pf_gate(
            Path(dgs_path),
            out_dir=persist_dir,
            app=app,
            export_converged=export_converged_dgs,
            converged=converged,
        )
        report['dgs_persist'] = persist_report
        report['warnings'].extend(persist_report.get('warnings') or [])
        if not persist_report.get('ok'):
            report['errors'].extend(persist_report.get('errors') or [])
            report['errors'].append(
                'DGS was not persisted into the convert out_dir after PowerFactory gate'
            )

    report['ok'] = not report['errors']
    return report


def apply_imported_feeder_metadata_and_restore(
    app: Any,
    import_info: dict[str, Any],
    dgs_path: Path | str,
    metadata_path: Path | str | None,
    *,
    restore_study: bool,
    ensure_scenario: bool,
) -> dict[str, Any]:
    from convertersmartgrid.adaptadores.powerfactory_metadata import apply_imported_feeder_metadata

    result = apply_imported_feeder_metadata(
        app, import_info, str(dgs_path), str(metadata_path) if metadata_path else None,
    )
    if result.get('status') == 'assigned' and restore_study:
        restored = activate_base_study_and_scenario(app)
        if ensure_scenario and not restored.get('scenario_activated'):
            restored['scenario_ensure'] = ensure_operation_scenario(app)
        result['study_restore'] = restored
    return result


# ---------------------------------------------------------------------------
# Network finders / connectivity
# ---------------------------------------------------------------------------

class _RedesUnidas:
    """Las redes de los zonales de un DGS unido por SET, vistas como una (spec 022, RF-8).

    La aceptación inventaria, cuenta y dibuja sobre una sola red; con una por zonal,
    su contenido es la suma del de todas, y su diagrama, el de todos sus diagramas.
    """

    def __init__(self, nombre: str, objetos: list[Any]) -> None:
        self.loc_name = nombre
        self.objetos = objetos
        self.faltan: list[str] = []                   # 022:RF-106: redes del archivo que el proyecto no tiene

    def GetContents(self, patron: str = '*', recursivo: int = 0) -> list[Any]:
        out: list[Any] = []
        for o in self.objetos:
            out.extend(_contents(o, patron) if recursivo else list(o.GetContents(patron) or []))
        return out

    def GetClassName(self) -> str:
        return _classname(self.objetos[0]) if self.objetos else 'ElmNet'

    def GetAttribute(self, nombre: str):
        if nombre == 'pDiagram':
            diagramas = [d for d in (_attr(o, 'pDiagram') for o in self.objetos) if d is not None]
            return _RedesUnidas(self.loc_name, diagramas) if diagramas else None
        return _attr(self.objetos[0], nombre) if self.objetos else None

    def GetFullName(self) -> str:
        return self.loc_name


def _find_networks(app: Any, nombres: list[str]):
    """Las redes de los zonales (022:RF-8), juntas, o ``None`` si no hay ninguna.

    022:RF-106: Pisco (2026-12-03), actualizado por diferencias con el archivo del 23-10, que trae la red «Pisco SET 35
    Pampa de Ocas» (la de PO101) y ya no trae «Pisco SET SC»: faltaba una y la verificación decía «No está la red
    SISTEMA_PISCO en el proyecto», y la calibración no tenía ningún alimentador verificado. Si falta alguna pero el
    proyecto tiene alguna de las pedidas, se verifica con todas las redes del proyecto (es el sistema entero) y las que
    faltan se dicen en ``faltan``; nada se bloquea.
    """
    candidates: list[Any] = []
    try:
        candidates.extend(_contents(app.GetProjectFolder('netdat'), '*.ElmNet'))
    except Exception:
        pass
    por_nombre = {_name(x): x for x in candidates}
    if not nombres:
        return None
    faltan = [n for n in nombres if n[:40] not in por_nombre]
    if not faltan:
        return _RedesUnidas(' + '.join(nombres), [por_nombre[n[:40]] for n in nombres])
    if len(faltan) == len(nombres):
        return None
    # Solo cuentan las redes del caso activo (UserManual §4.5.5, §12.3): una red que el caso no referencia no se calcula.
    activas = [x for x in candidates if not hasattr(x, 'IsCalcRelevant') or x.IsCalcRelevant()] or candidates
    unidas = _RedesUnidas(' + '.join(_name(x) for x in activas), activas)
    unidas.faltan = faltan
    return unidas


def _find_network(app: Any, feeder: str):
    candidates: list[Any] = []
    try:
        folder = app.GetProjectFolder('netdat')
        candidates.extend(_contents(folder, '*.ElmNet'))
    except Exception:
        pass
    if not candidates:
        candidates.extend(_calc_objects(app, '*.ElmNet'))
    exact = [x for x in candidates if _name(x) == feeder]
    if exact:
        return exact[0]
    folded = [x for x in candidates if _name(x).casefold() == feeder.casefold()]
    return folded[0] if folded else (candidates[0] if len(candidates) == 1 else None)


def _terminal_of_cubicle(cub: Any):
    if cub is None:
        return None
    term = _attr(cub, 'cterm')
    if term is not None:
        return term
    try:
        parent = cub.GetParent()
        if parent is not None and _classname(parent) == 'ElmTerm':
            return parent
    except Exception:
        pass
    return None


def _branch_cubicle(obj: Any, side: int):
    attr_name = 'bus1' if side == 0 else 'bus2'
    cub = _attr(obj, attr_name)
    if cub is not None:
        return cub
    for method_name in ('GetCubicle', 'GetBus'):
        try:
            method = getattr(obj, method_name)
            candidate = method(side)
            if candidate is not None:
                return candidate
        except Exception:
            continue
    return None


def _one_terminal_cubicle(obj: Any):
    cub = _attr(obj, 'bus1')
    if cub is not None:
        return cub
    for method_name in ('GetCubicle', 'GetBus'):
        try:
            candidate = getattr(obj, method_name)(0)
            if candidate is not None:
                return candidate
        except Exception:
            continue
    return None


def reread_capacitors(app: Any, expected: list[dict[str, Any]]) -> dict[str, Any]:
    """Relee y reconcilia todos los bancos; una diferencia nunca bloquea el flujo.

    Los bancos declarados por la fuente conservan su capacidad de origen. Los ``ElmShnt``
    que existen solamente en el proyecto nativo usan el catálogo de tensión: 300 kVAr
    para 10 kV y 450 kVAr para 22.9 kV. ``qcapn`` es la potencia por paso, por lo que el
    valor nominal del catálogo se divide entre ``ncapa``.
    """
    objects = list(_calc_objects(app, '*.ElmShnt'))
    by_identity: dict[tuple[str, str, str], list[Any]] = {}
    native_identity: dict[int, tuple[str, str, str]] = {}
    for obj in objects:
        cubicle = _one_terminal_cubicle(obj)
        terminal = _terminal_of_cubicle(cubicle)
        try:
            parent = obj.GetParent()
        except Exception:
            parent = None
        grid = _name(parent) if _classname(parent) == 'ElmNet' else ''
        if not grid and _classname(parent) == 'ElmSubstat':
            try:
                grandparent = parent.GetParent()
            except Exception:
                grandparent = None
            grid = _name(grandparent) if _classname(grandparent) == 'ElmNet' else ''
        key = (_name(obj), _name(terminal) if terminal is not None else '', grid)
        by_identity.setdefault(key, []).append(obj)
        native_identity[id(obj)] = key

    fields = ('ctech', 'shtype', 'qcapn', 'ncapx', 'ncapa', 'ushnm', 'outserv')
    banks: list[dict[str, Any]] = []
    mismatches: list[str] = []
    corrections: list[dict[str, Any]] = []
    consumed: set[int] = set()

    def equal_value(left: Any, right: Any) -> bool:
        try:
            # Los atributos Float32 de PowerFactory releen, por ejemplo, 0.3 como
            # 0.30000001192092896. Esa cuantización no es una diferencia eléctrica.
            return math.isclose(float(left), float(right), rel_tol=1e-7, abs_tol=1e-9)
        except (TypeError, ValueError):
            return left == right

    def actual_record(obj: Any, identity: tuple[str, str, str]) -> dict[str, Any]:
        cubicle = _one_terminal_cubicle(obj)
        terminal = _terminal_of_cubicle(cubicle)
        actual = {
            'loc_name': identity[0],
            'terminal': identity[1],
            'cubicle': _name(cubicle) if cubicle is not None else '',
            'grid': identity[2],
            'terminal_uknom_kv': _attr(terminal, 'uknom') if terminal is not None else None,
        }
        for field in fields:
            actual[field] = _attr(obj, field)
        return actual

    def record_total(actual: dict[str, Any]) -> None:
        try:
            actual['total_native_mvar'] = round(
                float(actual['qcapn']) * int(actual['ncapa']), 12,
            )
        except (TypeError, ValueError):
            actual['total_native_mvar'] = None

    def correct(obj: Any, actual: dict[str, Any], field: str, target: Any,
                *, catalog_kvar: float | None = None) -> None:
        if equal_value(actual.get(field), target):
            return
        before = actual.get(field)
        written = _set_attr(obj, field, target)
        reread = _attr(obj, field)
        if written and equal_value(reread, target):
            actual[field] = reread
            item = {
                'loc_name': actual['loc_name'], 'terminal': actual['terminal'],
                'cubicle': actual['cubicle'], 'grid': actual['grid'], 'field': field,
                'before': before, 'after': reread,
                'message': (
                    f"{actual['loc_name']} corregido en nodo {actual['terminal']} "
                    f"({actual['cubicle']}): {field} {before!r} → {reread!r}"
                ),
            }
            if catalog_kvar is not None:
                item['catalog_kvar'] = catalog_kvar
            corrections.append(item)
        else:
            mismatches.append(
                f"{actual['loc_name']} [{actual['terminal']}/{actual['cubicle']}] "
                f'{field}: esperado {target!r}, nativo {before!r}, no se pudo corregir'
            )

    for wanted in expected:
        identity = (
            str(wanted.get('loc_name') or ''),
            str(wanted.get('terminal') or ''),
            str(wanted.get('grid') or ''),
        )
        candidates = by_identity.get(identity, [])
        if not identity[2]:
            candidates = [obj for (name, terminal, _grid), values in by_identity.items()
                          if (name, terminal) == identity[:2] for obj in values]
        if len(candidates) != 1:
            mismatches.append(
                f'{identity[0]} [{identity[1]}/{identity[2]}]: '
                f'esperado un ElmShnt, encontrados {len(candidates)}'
            )
            continue
        obj = candidates[0]
        consumed.add(id(obj))
        actual = actual_record(obj, native_identity.get(id(obj), identity))
        for field in fields:
            expected_value = wanted.get(field)
            correct(obj, actual, field, expected_value)
        record_total(actual)
        actual['feeder'] = wanted.get('feeder')
        actual['network_id'] = wanted.get('network_id')
        actual['phases'] = wanted.get('phases')
        actual['capacity_source'] = 'source'
        actual['catalog_kvar'] = None
        banks.append(actual)

    # Bancos agregados manualmente en DIgSILENT: no estaban en el DGS/sidecar, pero
    # deben quedar visibles y reconciliados en la misma aceptación nativa.
    for obj in objects:
        if id(obj) in consumed:
            continue
        identity = native_identity[id(obj)]
        actual = actual_record(obj, identity)
        voltage = actual.get('terminal_uknom_kv') or actual.get('ushnm')
        try:
            voltage_value = float(voltage)
        except (TypeError, ValueError):
            voltage_value = None
        catalog_kvar = None
        if voltage_value is not None and math.isclose(voltage_value, 10.0, abs_tol=.5):
            catalog_kvar = 300.0
        elif voltage_value is not None and math.isclose(voltage_value, 22.9, abs_tol=1.0):
            catalog_kvar = 450.0
        actual['capacity_source'] = 'voltage_catalog'
        actual['catalog_kvar'] = catalog_kvar
        if catalog_kvar is None:
            mismatches.append(
                f"{actual['loc_name']} [{actual['terminal']}/{actual['cubicle']}]: "
                f'tensión {voltage!r} sin capacidad definida en el catálogo'
            )
        else:
            try:
                steps = max(1, int(actual.get('ncapa') or 1))
            except (TypeError, ValueError):
                steps = 1
            correct(
                obj, actual, 'qcapn', catalog_kvar / 1000.0 / steps,
                catalog_kvar=catalog_kvar,
            )
        record_total(actual)
        banks.append(actual)
    status = (
        'AVISO_PERSISTENCIA_NO_CORREGIDA' if mismatches
        else 'AVISO_PERSISTENCIA_CORREGIDA' if corrections
        else 'VERIFICADO_PERSISTENCIA'
    )
    return {
        'status': status,
        'blocks_conversion': False,
        'expected': len(expected),
        'reread': len(banks),
        'banks': banks,
        'mismatches': mismatches,
        'corrections': corrections,
        'rollback': {
            'status': 'NOT_REQUIRED_CORRECTION_APPLIED' if corrections else 'NOT_REQUIRED_READ_ONLY',
            'attempted': False,
            'reason': (
                'Las diferencias se corrigieron y releyeron en el proyecto nativo.'
                if corrections else 'No hubo correcciones nativas que revertir.'
            ),
        },
    }


def _full_name(obj: Any) -> str:
    try:
        return str(obj.GetFullName())
    except Exception:
        return ''


def _feeders_of(net: Any) -> list[Any]:
    """Los ElmFeeder de la grid ``net``.

    PowerFactory guarda los ElmFeeder del DGS en la carpeta «Feeders» de los datos de
    red, no dentro de la grid: contarlos dentro de ``net`` daba 0 en todos los
    alimentadores (red unida NA293_NA295: 0 contados, 2 en el proyecto). Se buscan en la
    carpeta de datos de red y se quedan los que arrancan en un cubículo de esta grid.
    """
    propios = list(_contents(net, '*.ElmFeeder'))
    try:
        datos = net.GetParent()
    except Exception:
        datos = None
    raiz = _full_name(net)
    if datos is None or not raiz:
        return propios
    vistos = {_full_name(f) for f in propios}
    for feeder in _contents(datos, '*.ElmFeeder'):
        nombre = _full_name(feeder)
        if nombre in vistos:
            continue
        cub = _attr(feeder, 'obj_id')
        if cub is not None and _full_name(cub).startswith(raiz + '\\'):
            propios.append(feeder)
            vistos.add(nombre)
    return propios


#: Separación admitida entre la curva de una línea en la grid y la del mapa geográfico.
#: PowerFactory guarda como mucho 20 puntos por conector: un trazado más largo se dibuja
#: en la grid con los 39 vértices que mejor lo siguen, a 1,3 m del GPS en IN191 + TA295.
TOLERANCIA_CURVA_M = 2.0


def separacion_curvas(grid: dict[str, list[tuple[float, float]]],
                      gps: dict[str, list[tuple[float, float]]]) -> dict[str, Any]:
    """Cuánto se separa la curva de cada línea en la grid de la del mapa, en metros.

    El mapa geográfico de PowerFactory no guarda gráficos: dibuja cada línea con su
    ``GPScoords``. La grid la dibuja con sus ``IntGrfcon``. Se pasa la hoja a metros con
    un ajuste lineal por eje sobre los extremos de todas las líneas (las barras) y se
    mide, línea a línea, la mayor distancia entre las dos polilíneas. El 2026-10-14 la
    grid recortaba cada línea a 7 vértices y el mapa la tenía entera: se separaban hasta
    257 m sin que ninguna comprobación lo viera.
    """
    comunes = [n for n in grid if len(grid[n]) >= 2 and len(gps.get(n) or []) >= 2]
    if not comunes:
        return {'compared': 0, 'distintas': 0, 'max_m': None, 'muestra': []}
    lat0 = sum(p[0] for n in comunes for p in gps[n]) / sum(len(gps[n]) for n in comunes)
    k = math.cos(math.radians(lat0))

    def metros(p):
        return (p[1] * 111320.0 * k, p[0] * 110574.0)

    def ajuste(pares):
        n = len(pares)
        sx = sum(a for a, _ in pares)
        sy = sum(b for _, b in pares)
        sxx = sum(a * a for a, _ in pares)
        sxy = sum(a * b for a, b in pares)
        den = n * sxx - sx * sx
        pendiente = (n * sxy - sx * sy) / den if den else 1.0
        return pendiente, (sy - pendiente * sx) / n

    px, py = [], []
    for n in comunes:
        for g, m in ((grid[n][0], metros(gps[n][0])), (grid[n][-1], metros(gps[n][-1]))):
            px.append((g[0], m[0]))
            py.append((g[1], m[1]))
    (ax, bx), (ay, by) = ajuste(px), ajuste(py)

    def dist(p, poli):
        mejor = math.inf
        for a, b in zip(poli, poli[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            largo = dx * dx + dy * dy
            t = 0.0 if largo == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / largo))
            mejor = min(mejor, math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy))
        return mejor

    peores: list[tuple[float, str]] = []
    for n in comunes:
        g = [(ax * x + bx, ay * y + by) for x, y in grid[n]]
        m = [metros(p) for p in gps[n]]
        peores.append((max(max(dist(p, g) for p in m), max(dist(p, m) for p in g)), n))
    peores.sort(reverse=True)
    distintas = [(d, n) for d, n in peores if d > TOLERANCIA_CURVA_M]
    return {'compared': len(comunes), 'distintas': len(distintas),
            'max_m': round(peores[0][0], 2), 'unidades_por_metro': round(1 / ax, 3) if ax else None,
            'muestra': [f'{n} ({d:.1f} m)' for d, n in distintas[:10]]}


def separacion_por_diagrama(curvas: list[dict[str, list[tuple[float, float]]]],
                            gps: dict[str, list[tuple[float, float]]]) -> dict[str, Any]:
    """``separacion_curvas`` con un ajuste por diagrama, sumado.

    Cada diagrama tiene su propio origen (022:RF-65): con un solo ajuste para todos, Nasca
    por SET (2026-10-24) daba las 2794 líneas distintas, hasta 145 km, con el mapa bien.
    """
    medidos = [p for p in (separacion_curvas(c, gps) for c in curvas) if p['compared']]
    if not medidos:
        return {'compared': 0, 'distintas': 0, 'max_m': None, 'muestra': []}
    return {'compared': sum(p['compared'] for p in medidos),
            'distintas': sum(p['distintas'] for p in medidos),
            'max_m': max(p['max_m'] for p in medidos),
            'unidades_por_metro': medidos[0].get('unidades_por_metro'),
            'muestra': [m for p in medidos for m in p['muestra']][:10]}


def curvas_de_la_grid(diagram: Any) -> dict[str, list[tuple[float, float]]]:
    """Polilínea de cada ``ElmLne`` en la grid: sus dos ``IntGrfcon`` unidos por el centro."""
    curvas: dict[str, list[tuple[float, float]]] = {}
    for grf in _contents(diagram, '*.IntGrf'):
        obj = _attr(grf, 'pDataObj')
        if obj is None or not _name(obj) or obj.GetClassName() != 'ElmLne':
            continue
        mitades = []
        for con in sorted(_contents(grf, '*.IntGrfcon'), key=_name):
            xs, ys = _attr(con, 'rX') or [], _attr(con, 'rY') or []
            mitades.append([(float(x), float(y)) for x, y in zip(xs, ys)
                            if not (float(x) == -1.0 and float(y) == -1.0)])
        if len(mitades) == 2 and mitades[0] and mitades[1]:
            curvas[_name(obj)] = list(reversed(mitades[0])) + mitades[1][1:]
    return curvas


def compare_line_gps(lines: list[Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Trazado GPS de cada ElmLne en PowerFactory frente al del manifiesto (spec 010).

    ``GPScoords`` llega como n filas de (latitud, longitud). Tolerancia 1e-7 grados,
    la misma que el GPS de las barras. Una línea del manifiesto sin trazado en
    PowerFactory cuenta como distinta: es la que se vería recta en la vista geográfica.
    """
    esperado = {str(k)[:40]: [(float(p['lat']), float(p['lon'])) for p in v.get('path') or []]
                for k, v in (manifest.get('lines') or {}).items()}
    with_path = compared = mismatches = 0
    muestra: list[str] = []
    for line in lines:
        try:
            gps = [tuple(float(x) for x in fila) for fila in (_attr(line, 'GPScoords') or [])]
        except (TypeError, ValueError):
            gps = []
        if gps:
            with_path += 1
        nombre = _name(line)
        puntos = esperado.get(nombre)
        if not puntos:
            continue
        compared += 1
        igual = len(gps) == len(puntos) and all(
            len(a) >= 2 and math.isclose(a[0], b[0], rel_tol=0.0, abs_tol=1e-7)
            and math.isclose(a[1], b[1], rel_tol=0.0, abs_tol=1e-7)
            for a, b in zip(gps, puntos))
        if not igual:
            mismatches += 1
            if len(muestra) < 10:
                muestra.append(nombre)
    return {'with_path': with_path, 'compared': compared, 'mismatches': mismatches,
            'mismatch_sample': muestra}


def inventory_network(net: Any) -> dict[str, int]:
    """Count DIgSILENT elements relevant to DGS acceptance."""
    all_terms = _contents(net, '*.ElmTerm')
    # SED triangles add internal MT/BT ElmTerm children — not TXT network buses.
    net_term_count = 0
    sed_internal_terms = 0
    for term in all_terms:
        try:
            parent = term.GetParent()
            parent_cls = _classname(parent) if parent is not None else ''
        except Exception:
            parent_cls = ''
        # Dentro de una SED solo son internas su barra de baja (``<SED>_BT``) y, sin barra
        # propia, la de media, que se llama como la SED. La barra propia (021:RF-12)
        # conserva el nombre de su nodo y la de una SET (022:RF-9) es de la red: en la
        # entrega de Empresa A por SET se contaban 5 910 barras de menos.
        # DIgSILENT renombra con «(n)» la barra que choca con otro objeto de la SED: en
        # SISTEMA_ICA desde VNR-GIS (2026-10-18), SE42014 y SE42176 se contaban de la red.
        # La SED de una carga nueva lleva su barra de media como ``<SED>_MT`` (004:RF-123).
        nombre = re.sub(r'\(\d+\)$', '', _name(term))
        if parent_cls == 'ElmSubstat' and (nombre.endswith('_BT') or nombre == _name(parent)
                                           or nombre == f'{_name(parent)}_MT'):
            sed_internal_terms += 1
        else:
            net_term_count += 1

    return {
        'nodes': net_term_count,
        'nodes_total_including_sed_internal': len(all_terms),
        'nodes_sed_internal': sed_internal_terms,
        'lines': len(_contents(net, '*.ElmLne')),
        'loads': len(_contents(net, '*.ElmLod')),
        'switches': len(_contents(net, '*.StaSwitch')),
        'sources': len(_contents(net, '*.ElmXnet')),
        'transformers': len(_contents(net, '*.ElmTr2')) + len(_contents(net, '*.ElmTr3')),
        'transformers_2w': len(_contents(net, '*.ElmTr2')),
        'transformers_3w': len(_contents(net, '*.ElmTr3')),
        'substations_sed': len([s for s in _contents(net, '*.ElmSubstat')
                                if str(_attr(s, 'sShort', '') or '') != 'SET']),
        'capacitors': len(_contents(net, '*.ElmShnt')),
        'regulators': len(_contents(net, '*.ElmVoltreg')),
        'feeders': len(_feeders_of(net)),
        'couplers': len(_contents(net, '*.ElmCoup')),
    }


# ---------------------------------------------------------------------------
# «Caso base» verificado (spec 015)
# ---------------------------------------------------------------------------

def _grupo_pf(tipo: Any) -> tuple[Any, Any, Any]:
    from convertersmartgrid.adaptadores.capacidades import grupo_canonico

    return grupo_canonico(_attr(tipo, 'tr2cn_h'), _attr(tipo, 'tr2cn_l'), _attr(tipo, 'nt2ag'))


def _float_o_none(valor: Any) -> float | None:
    try:
        x = float(valor)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def leer_equipos_pf(trafos: list[Any], lineas: list[Any]) -> dict[str, dict]:
    """Lo que DIgSILENT tiene de cada ``ElmTr2`` y ``ElmLne``, en la forma de ``capacidades``.

    015:RF-6, RF-7, RF-32, RF-33: capacidad por las unidades en paralelo, tensión de baja y
    grupo de conexión del tipo asignado. Sin tipo, todo queda sin definir.
    """
    from convertersmartgrid.adaptadores.capacidades import Linea, Trafo

    out_tr = {}
    for tr in trafos:
        tipo = _attr(tr, 'typ_id')
        u = int(_float_o_none(_attr(tr, 'ntnum')) or 1)
        strn = _float_o_none(_attr(tipo, 'strn')) if tipo is not None else None
        out_tr[_name(tr)] = Trafo(
            strn * u if strn is not None else None,
            _float_o_none(_attr(tipo, 'utrn_l')) if tipo is not None else None,
            _grupo_pf(tipo) if tipo is not None else (None, None, None), u)
    out_ln = {}
    for ln in lineas:
        tipo = _attr(ln, 'typ_id')
        u = int(_float_o_none(_attr(ln, 'nlnum')) or 1)
        ka = None
        if tipo is not None:
            aire = _float_o_none(_attr(tipo, 'InomAir'))
            ka = (aire if int(_float_o_none(_attr(ln, 'inAir')) or 0) == 1 and aire
                  else _float_o_none(_attr(tipo, 'sline')))
        out_ln[_name(ln)] = Linea(ka * u if ka is not None else None, u)
    return {'transformadores': out_tr, 'lineas': out_ln}


def _usuarios_del_tipo(tipo: Any, todos: list[Any]) -> list[Any]:
    return [t for t in todos if _attr(t, 'typ_id') is tipo]


def corregir_trafos(a_corregir: list[dict], trafos: list[Any], todos: list[Any]) -> list[dict]:
    """Grupo de conexión y tensión de baja de los transformadores de SED (015:RF-34 a RF-36).

    El archivo original dice cuál es el valor, así que no se bloquea: se corrige y se
    informa con el valor que tenía y el que deja (RF-35). Si el tipo lo usan también
    transformadores que no necesitan la corrección —un ``TypTr2`` de 220 V compartido
    con SED que sí son de 220 V—, se corrige una copia del tipo y solo se le asigna a los
    que la necesitan (RF-36); la copia se reutiliza si ya existe, para que volver a
    verificar no la duplique.
    """
    por_nombre = {_name(t): t for t in trafos}
    hechas: list[dict] = []
    grupos: dict[tuple, list[tuple[Any, dict]]] = {}
    for item in a_corregir:
        tr = por_nombre.get(item['nombre'])
        tipo = _attr(tr, 'typ_id') if tr is not None else None
        if tipo is None:
            hechas.append({**item, 'corregido': False, 'motivo': 'sin tipo asignado'})
            continue
        destino = (
            (item.get('kv_baja') or {}).get('archivo', _float_o_none(_attr(tipo, 'utrn_l'))),
            tuple((item.get('grupo') or {}).get('archivo', _grupo_pf(tipo))),
        )
        grupos.setdefault((id(tipo), destino), []).append((tr, item))
    for (_tid, (kv, grupo)), miembros in grupos.items():
        tipo = _attr(miembros[0][0], 'typ_id')
        usuarios = _usuarios_del_tipo(tipo, todos)
        nombres = {_name(t) for t, _ in miembros}
        propio = {_name(u) for u in usuarios} <= nombres
        objetivo = tipo
        if not propio:
            letras = ''.join(str(x) for x in grupo if x is not None)
            nombre = f"{_name(tipo)[:24]}_{round((kv or 0) * 1000)}V_{letras}"[:40]
            carpeta = tipo.GetParent()
            objetivo = next((t for t in _contents(carpeta, '*.TypTr2') if _name(t) == nombre), None)
            if objetivo is None:
                objetivo = carpeta.AddCopy(tipo, nombre)
        if kv is not None:
            _set_attr(objetivo, 'utrn_l', kv)
        if grupo[0] is not None:
            _set_attr(objetivo, 'tr2cn_h', grupo[0])
        if grupo[1] is not None:
            _set_attr(objetivo, 'tr2cn_l', grupo[1])
        if grupo[2] is not None:
            _set_attr(objetivo, 'nt2ag', grupo[2])
        for tr, item in miembros:
            if objetivo is not tipo:
                _set_attr(tr, 'typ_id', objetivo)
            hechas.append({**item, 'corregido': True, 'tipo': _name(objetivo),
                           'tipo_copiado': objetivo is not tipo})
    return sorted(hechas, key=lambda x: x['nombre'])


def variaciones_activas(app: Any) -> list[str]:
    try:
        return sorted(_name(v) for v in (app.GetActiveNetworkVariations() or []))
    except Exception:
        return []


#: 078:RF-15: el aviso que se quita si después llega el flujo de la importación, o el registrado.
AVISO_SIN_FLUJO = 'Sin dato de convergencia: esta verificación no ejecuta el flujo (015:RF-39).'


def _poner_flujo(caso_base: dict[str, Any], report: dict[str, Any]) -> None:
    """La lectura del flujo y el estado que resulta (078:RF-13 a RF-15), en un solo sitio.

    El flujo no bloquea (015:RF-38 a RF-40), pero se dice: con la comprobación ✗ y el estado
    VERIFICADO, el operador leía «verificado» en un proyecto que no calculó.
    """
    from convertersmartgrid.adaptadores.powerfactory_metadata import FLUJO_CONVERGE, FLUJO_NO_CONVERGE, estado_caso_base, estado_flujo

    flujo = estado_flujo(report)
    comprobaciones = caso_base['comprobaciones']
    if flujo['solicitado']:
        comprobaciones['flujo'] = {'pass': flujo['estado'] == FLUJO_CONVERGE,
                                   'fallos': [] if flujo['estado'] == FLUJO_CONVERGE else [flujo['motivo'], *flujo['fallos']]}
    caso_base['flujo'] = flujo
    avisos = [a for a in caso_base.get('avisos') or []
              if not a.startswith(('El flujo no converge:', 'Sin dato de convergencia:'))]
    if flujo['estado'] == FLUJO_NO_CONVERGE:
        avisos.insert(0, f"El flujo no converge: {flujo['motivo']}")
    elif flujo['estado'] == FLUJO_CONVERGE and not flujo['limpio']:           # 081:RF-15
        avisos.insert(0, f"El flujo converge sin servir todo: {flujo['motivo']}")
    elif flujo['estado'] != FLUJO_CONVERGE:
        avisos.insert(0, f"Sin dato de convergencia: {flujo['motivo']}" if flujo['solicitado'] else AVISO_SIN_FLUJO)
    caso_base['avisos'] = avisos
    fisico_ok = all(c['pass'] for k, c in comprobaciones.items() if k != 'flujo')
    caso_base['status'] = estado_caso_base(fisico_ok, flujo['estado'], limpio=flujo['limpio'])


def resumen_caso_base(report: dict[str, Any], equipos: dict[str, list],
                      correcciones: list[dict], variaciones: list[str]) -> dict[str, Any]:
    """Resultado por comprobación del «Caso base» (015:RF-9, RF-10).

    Bloquean el GPS de las barras, el trazado de las líneas, la conectividad, el diagrama
    y la capacidad definida. Una capacidad distinta, un equipo que el archivo no trae, una
    corrección de transformador o una variación activa se avisan. El flujo no bloquea y
    tiene su propio estado (078:RF-13 a RF-15).
    """
    gps = report.get('gps') or {}
    conn = report.get('connectivity') or {}

    def comprobacion(ok, fallos=None):
        return {'pass': bool(ok), 'fallos': list(fallos or [])}

    comprobaciones: dict[str, dict[str, Any]] = {
        'gps_barras': comprobacion(
            not gps.get('coordinate_mismatches') and not gps.get('invalid_in_manifest'),
            gps.get('invalid_names_sample')),
        'trazado_lineas': comprobacion(not gps.get('line_path_mismatches'),
                                       gps.get('line_path_mismatch_sample')),
        'conectividad': comprobacion(report.get('connectivity_pass'),
                                     [f"{conn.get('total_lines', 0) - conn.get('valid_lines', 0)} "
                                      'líneas sin dos barras']
                                     if conn.get('total_lines') != conn.get('valid_lines') else []),
        'diagrama': comprobacion(report.get('geographic_diagram_pass'),
                                 (report.get('diagram') or {}).get('fallos')),
        'capacidades': comprobacion(not equipos.get('sin_capacidad'), equipos.get('sin_capacidad')),
    }
    avisos = []
    for x in equipos.get('capacidad_distinta') or []:
        avisos.append(f"{x['nombre']}: {x['digsilent']} {x['magnitud']} en DIgSILENT y "
                      f"{x['archivo']} en el archivo original (corrección del operador).")
    for x in correcciones:
        detalle = '; '.join(f"{k} {x[k]['digsilent']} → {x[k]['archivo']}"
                            for k in ('kv_baja', 'grupo') if k in x)
        avisos.append(f"{x['nombre']}: corregido con el archivo original ({detalle})"
                      if x.get('corregido') else f"{x['nombre']}: no se pudo corregir "
                      f"({x.get('motivo')})")
    if gps.get('sin_coordenadas_en_archivo'):
        avisos.append(f"{gps['sin_coordenadas_en_archivo']} barras sin coordenadas en el archivo "
                      'original: no se compara su GPS.')
    if variaciones:
        avisos.append('Variaciones activas en el «Caso base»: ' + ', '.join(variaciones))
    # Lo que el archivo no trae se avisa con su nombre (015:RF-11): CA191, 2026-10-15, tenía
    # dos tramos partidos y tres condensadores dibujados a mano en el «Caso base» que solo
    # aparecían en los errores internos, sin llegar al operador.
    nuevos = [f"{x['clase']} {x['nombre']}" for x in equipos.get('no_en_archivo') or []]
    reread = report.get('capacitor_reread') or {}
    if int(reread.get('reread') or 0) > int(reread.get('expected') or 0):
        nuevos += [f"ElmShnt {b.get('loc_name')} en {b.get('terminal')} ({b.get('catalog_kvar') or ''} kvar)"
                   for b in reread.get('banks') or []][int(reread.get('expected') or 0):]
    if nuevos:
        avisos.append(f'{cuenta(len(nuevos), "equipo", "equipos")} en DIgSILENT que el archivo original no trae '
                      f"(cambio del operador): {', '.join(nuevos[:10])}"
                      + (f' y {len(nuevos) - 10} más' if len(nuevos) > 10 else '') + '.')
    curvas = (report.get('diagram') or {}).get('curvas_grid_mapa') or {}
    if curvas.get('distintas'):
        avisos.append(f"{curvas['distintas']} líneas con otra curva en el unifilar que en el mapa "
                      f"(máx. {curvas.get('max_m')} m): el unifilar es de un DGS anterior; el mapa "
                      'y el GPS están bien.')
    aviso = _aviso_convergencia((report.get('load_flow') or {}).get('ajuste_de_cargas'))
    if aviso:
        avisos.append(aviso)
    resumen = {'comprobaciones': comprobaciones, 'transformadores_corregidos': correcciones,
               'capacidad_distinta': list(equipos.get('capacidad_distinta') or []),
               'no_en_archivo': list(equipos.get('no_en_archivo') or []),
               'variaciones_activas': variaciones, 'avisos': avisos}
    _poner_flujo(resumen, report)                                              # 015:RF-8, RF-39; 078:RF-13
    return resumen


def converger_caso_base(app: Any, *, minimo: float = 0.1, paso: float = 0.1,
                        refinos: int = 4) -> dict[str, Any]:
    """Reduce por igual la demanda del «Caso base» hasta el mayor factor que converge (015:RF-38).

    CA191 (2026-10-14) no convergía con las cargas del archivo: ComLdf daba divergencia por
    exceso de carga. El usuario no quiere que eso bloquee: se baja la demanda de todas las
    cargas en servicio por el mismo factor, de 10 en 10 %, y se afina por bisección entre el
    último que no convergió y el primero que sí; queda el mayor que converge, grabado en el
    escenario del caso. Se escribe con ``escribir_carga`` (solo las entradas del modo de
    cada carga), como el ajuste. Si no converge ni con ``minimo``, la demanda vuelve a la
    original y solo se avisa (RF-40).
    """
    from cargas_pf import escribir_carga, potencia

    cargas = [c for c in _loads(app) if not _is_out_of_service(c)]
    originales = {id(c): potencia(c) for c in cargas}

    def con(factor: float) -> dict[str, Any]:
        for c in cargas:
            p_kw, q_kvar = originales[id(c)]
            escribir_carga(c, p_kw * factor / 1000.0, q_kvar * factor / 1000.0)
        return execute_load_flow(app, relaxed=False)

    intentos: list[dict[str, Any]] = []
    bueno, malo = None, 1.0
    factor = 1.0 - paso
    while factor >= minimo - 1e-9:
        ldf = con(factor)
        intentos.append({'factor': round(factor, 4), 'converge': bool(ldf.get('pass'))})
        if ldf.get('pass'):
            bueno = factor
            break
        malo = factor
        factor -= paso
    if bueno is None:
        con(1.0)
        return {'pass': False, 'factor': None, 'cargas': len(cargas), 'intentos': intentos}
    for _ in range(refinos):
        medio = (bueno + malo) / 2.0
        ldf = con(medio)
        intentos.append({'factor': round(medio, 4), 'converge': bool(ldf.get('pass'))})
        if ldf.get('pass'):
            bueno = medio
        else:
            malo = medio
    final = con(bueno)
    esc = app.GetActiveScenario()
    if esc is not None:
        esc.Save()
    return {'pass': bool(final.get('pass')), 'factor': bueno, 'cargas': len(cargas),
            'intentos': intentos, 'escenario': _name(esc) if esc is not None else None,
            'final_load_flow': final}


#: Fases de ``ElmShnt.ctech`` (3PH-D, 3PH-Y, 3PH-YN, 2PH-Y, 2PH-YN, 1PH PH-PH, 1PH PH-N, 1PH PH-E); DIgSILENT lo confirma en la T10.
_FASES_POR_CTECH = {0: 3, 1: 3, 2: 3, 3: 2, 4: 2, 5: 1, 6: 1, 7: 1}


def _entero(obj: Any, atributo: str) -> int | None:
    try:
        return int(_attr(obj, atributo))
    except (TypeError, ValueError):
        return None


def _barras_de(obj: Any) -> list[str]:
    nombres = []
    for atributo in ('bus1', 'bus2', 'bushv'):
        terminal = _terminal_of_cubicle(_attr(obj, atributo))
        if terminal is not None:
            nombres.append(_name(terminal))
    return nombres


def _fases_de_pf(obj: Any, clase: str) -> int | None:
    if clase in ('acoplador', 'regulador'):
        return _entero(obj, 'nphase')
    if clase == 'banco':
        return _FASES_POR_CTECH.get(_entero(obj, 'ctech'))
    return _entero(_attr(obj, 'typ_id'), 'nlnph' if clase == 'tramo' else 'nt2ph')


def elementos_de_pf(app: Any) -> tuple[list[Any], dict[str, Any], dict[str, Any]]:
    """El proyecto en la forma del contrato de fases (081:RF-10), sin escribir nada.

    Las cargas no van: una carga sin tipo toma la tecnología de su barra (054), y las que no llegan
    las ve la lectura tras el flujo. Devuelve también el objeto de cada elemento, para corregirlo.
    """
    from convertersmartgrid.dominio.comprobacion_fases import FASES_POR_PHTECH, Barra, Elemento

    barras = {}
    for t in _calc_objects(app, '*.ElmTerm'):
        n = FASES_POR_PHTECH.get(_entero(t, 'phtech'))
        if n is not None:
            barras[_name(t)] = Barra(_name(t), n)
    elementos, objetos = [], {}
    for patron, clase in (('*.ElmCoup', 'acoplador'), ('*.ElmShnt', 'banco'), ('*.ElmLne', 'tramo'),
                          ('*.ElmTr2', 'transformador'), ('*.ElmVoltreg', 'regulador')):
        for obj in _calc_objects(app, patron):
            n = _fases_de_pf(obj, clase)
            if n is None or _is_out_of_service(obj):
                continue
            elementos.append(Elemento(clase, _name(obj), tuple(_barras_de(obj)), n))
            objetos[f'{clase} {_name(obj)}'] = obj
    return elementos, barras, objetos


def corregir_fases_pf(app: Any) -> list[dict[str, Any]]:
    """Corrige lo que es del propio elemento (081:RF-26, RF-27): el acoplador y el banco.

    Tramos y transformadores comparten su tipo con otros: cambiarlo aquí arrastraría a todos; quedan
    dichos, y se arreglan al reconvertir. Lo escrito lo confirma el flujo que viene después.
    """
    from convertersmartgrid.dominio.comprobacion_fases import LETRAS_POR_FASES, comprobar
    from convertersmartgrid.adaptadores.dgs import _capacitor_technology

    elementos, barras, objetos = elementos_de_pf(app)
    anotaciones = []
    for h in comprobar(elementos, barras).hallazgos:
        obj, nuevas = objetos[f'{h.clase} {h.nombre}'], int(h.fases_barra)
        if h.clase == 'acoplador':
            _set_attr(obj, 'nphase', nuevas)
        elif h.clase == 'banco':
            ctech, ilcph = _capacitor_technology(LETRAS_POR_FASES[nuevas])
            _set_attr(obj, 'ctech', ctech)
            _set_attr(obj, 'ilcph', ilcph)
        else:
            continue
        anotaciones.append({'elemento': f'{h.clase} {h.nombre}', 'antes': f'{h.fases_elemento} fases',
                            'despues': f'{nuevas} fases', 'regla': 'las fases de su barra (081:RF-26)',
                            'evidencia': h.linea()})
    return anotaciones


def _mensajes_de_salida(app: Any) -> str:
    """Lo que dice DIgSILENT del último flujo (la ventana de salida), o nada si no se puede leer."""
    try:
        contenido = app.GetOutputWindow().GetContent()
    except Exception:
        return ''
    return '\n'.join(str(x) for x in contenido) if isinstance(contenido, (list, tuple)) else str(contenido or '')


def resolver_caso_base(app: Any, ldf: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Busca la causa y corrige lo reconstruible, hasta converger o no tener más (081:RF-25 a RF-29)."""
    from convertersmartgrid.dominio.comprobacion_fases import comprobar
    from convertersmartgrid.dominio.resolver_convergencia import FASES, resolver

    ultimo = [ldf]
    primera = [True]

    def medir() -> dict[str, Any]:
        if not primera[0]:
            ultimo[0] = execute_load_flow(app, relaxed=False)
        primera[0] = False
        elementos, barras, _ = elementos_de_pf(app)
        return {'estado': 'converge' if ultimo[0].get('pass') else 'no_converge',
                'return_code': ultimo[0].get('return_code'),
                'mensajes': '\n'.join([*(ultimo[0].get('errors') or []), str(ultimo[0].get('return_meaning') or ''),
                                       _mensajes_de_salida(app)]),
                'hallazgos_fases': [h.linea() for h in comprobar(elementos, barras).hallazgos]}

    res = resolver(medir, {FASES: lambda _causa: corregir_fases_pf(app)})
    return res.as_dict(), ultimo[0]


def dar_solucion(app: Any, ldf: dict[str, Any], load_flow: dict[str, Any], *, corregir: bool) -> bool:
    """El flujo del «Caso base» no convergió: la solución, sin parar nada; devuelve si convergió.

    Primero la causa (081:RF-25 a RF-29) y solo después bajar la demanda (015:RF-38), que la esconde (spec 057).
    Con «Sin proyecto» ya creado, el «Caso base» no se toca (081:RF-31, 015:RF-39).
    """
    # 078:RF-6: antes de tocar las cargas; 015:RF-40 lo pedía y esta vía no lo guardaba.
    load_flow['diagnostico'] = {'issues': diagnose_nonconvergence(app, last_ldf=ldf)['issues']}
    if not corregir:
        load_flow['ajuste_de_cargas'] = {'omitido': 'sin_proyecto'}
        return False
    resolucion, ultimo = resolver_caso_base(app, ldf)
    load_flow['resolucion'] = resolucion
    if ultimo.get('pass'):
        load_flow.update({'pass': True, 'return_code': ultimo.get('return_code'),
                          'return_meaning': ultimo.get('return_meaning'),
                          'ldf_valid': ultimo.get('ldf_valid'), 'errors': []})
        return True
    ajuste = converger_caso_base(app)
    load_flow['ajuste_de_cargas'] = ajuste
    if not ajuste.get('pass'):
        return False
    load_flow['pass'] = True
    resolucion['queda'] = []
    return True


def leer_tras_flujo(app: Any) -> dict[str, Any]:
    """Las barras de BT y las cargas que no se sirven, con el flujo ya calculado (081:RF-11 a RF-13).

    Solo lee. Con una SED fuera de su ramal, DIgSILENT «converge» y deja su barra de baja sin
    resultado. Si ninguna barra del proyecto tiene resultado, no hay lectura: se dice, sin
    sacar de ahí que todo está a cero.
    """
    from convertersmartgrid.dominio.comprobacion_flujo import comprobar_tras_flujo
    from convertersmartgrid.dominio.lectura_fases_pf import u_minima_de_fases

    # 082:RF-29: la peor fase de cada barra (``m:u`` sin fases, en el flujo equilibrado).
    barras = [{'nombre': _name(t), 'uknom_kv': _attr(t, 'uknom'), 'u_pu': u_minima_de_fases(t)}
              for t in _calc_objects(app, '*.ElmTerm')]
    if not any(b['u_pu'] is not None for b in barras):
        return {'sin_lectura': True, 'limpio': True, 'barras_bt_a_cero': 0, 'cargas_sin_consumo': 0}
    cargas = []
    for c in _loads(app):
        terminal = _terminal_of_cubicle(_one_terminal_cubicle(c))
        try:
            programada = float(_attr(c, 'plini') or 0) * float(1 if (e := _attr(c, 'scale0')) is None else e)
        except (TypeError, ValueError):
            programada = 0.0
        cargas.append({'nombre': _name(c), 'barra': _name(terminal) if terminal is not None else None,
                       'programada_mw': programada, 'consumo_mw': _attr(c, 'm:Psum:bus1'),
                       'en_servicio': not _is_out_of_service(c)})
    return comprobar_tras_flujo(barras, cargas)


def _aviso_convergencia(ajuste: dict[str, Any] | None) -> str | None:
    if not ajuste:
        return None
    if ajuste.get('omitido'):
        return ('El flujo del «Caso base» no converge con las cargas del archivo; «Sin proyecto» '
                'ya existe y el «Caso base» no se toca. No bloquea: «Sin proyecto» '
                'calibra con su propio escenario.')
    if ajuste.get('pass'):
        return (f"El flujo del «Caso base» no convergía con las cargas del archivo: su demanda "
                f"se redujo por igual al {ajuste['factor'] * 100:.1f} % en el escenario "
                f"{ajuste.get('escenario') or 'activo'} y converge.")
    return ('El flujo del «Caso base» no converge ni reduciendo la demanda al 10 %: la demanda '
            'queda la del archivo; vea el diagnóstico. No bloquea.')


def actualizar_flujo_caso_base(caso_base: dict[str, Any] | None, report: dict[str, Any]) -> None:
    """El flujo que corrió en la importación, en el resumen del «Caso base» (015:RF-8, 078:RF-14)."""
    if not caso_base or 'comprobaciones' not in caso_base or not caso_base['comprobaciones']:
        return
    aviso = _aviso_convergencia((report.get('load_flow') or {}).get('ajuste_de_cargas'))
    if aviso and aviso not in caso_base.setdefault('avisos', []):
        caso_base['avisos'].append(aviso)
    _poner_flujo(caso_base, report)


def sin_proyecto_existe(app: Any) -> bool:
    """Si ya está el caso «Sin proyecto» de la spec 011: entonces el base no se toca (015:RF-19)."""
    try:
        from casos_pf import casos_del_proyecto
    except ImportError:
        return False
    return casos_del_proyecto(app).get('sin') is not None


def activar_caso_base(app: Any) -> str | None:
    """Activa el caso que el sistema marcó como «Caso base» (spec 011), si lo hay."""
    try:
        from casos_pf import casos_del_proyecto
    except ImportError:
        return None
    caso = casos_del_proyecto(app).get('base')
    if caso is None:
        return None
    caso.Activate()
    return _name(caso)


# ---------------------------------------------------------------------------
# Acceptance core
# ---------------------------------------------------------------------------

def run_acceptance(
    app: Any,
    manifest_path: Path,
    *,
    run_load_flow: bool = False,
    fix_until_converge: bool = False,
    max_intents: int = 7,
    require_diagram: bool = False,
    export_wmf: str | None = None,
    require_equipment: bool = True,
    source_dgs: Path | None = None,
    corregir: bool = True,
) -> dict:
    manifest = json.loads(Path(manifest_path).read_text(encoding='utf-8'))
    feeder = manifest['feeder']
    expected = dict(manifest.get('expected_counts') or {})
    errors: list[str] = []
    warnings: list[str] = []

    if manifest.get('equipment_scope_note'):
        warnings.append(str(manifest['equipment_scope_note']))

    net = (_find_networks(app, list(manifest['redes'])) if manifest.get('redes')
           else _find_network(app, feeder))
    if net is None:
        errors.append(f'ElmNet {feeder!r} not found in the active project/network data folder')
        return {
            'feeder': feeder,
            'powerfactory_runtime_pass': False,
            'geographic_diagram_pass': False,
            'convergence_pass': None,
            'location_scale_pass': False,
            'connectivity_pass': False,
            'equipment_pass': False,
            'expected_counts': expected,
            'actual_counts': {},
            'gps': {'valid': 0, 'total': expected.get('nodes', 0), 'coverage_pct': 0.0},
            'connectivity': {'valid_lines': 0, 'total_lines': expected.get('lines', 0)},
            'diagram': {'object_name': None, 'render_evidence': None},
            'load_flow': {'requested': run_load_flow, 'pass': None, 'return_code': None},
            'errors': errors,
            'warnings': warnings,
            'caso_base': {'status': 'NO_VERIFICADO', 'comprobaciones': {},
                          'avisos': [f'No está la red {feeder} en el proyecto.']},
        }

    if getattr(net, 'faltan', None):                                            # 022:RF-106
        warnings.append(f"El proyecto no tiene las redes {', '.join(net.faltan)} del archivo convertido (una SET nueva "
                        'o renombrada); se verifica con todas las redes del proyecto.')
    actual = inventory_network(net)
    actual['intermediate_points'] = expected.get('intermediate_points')

    # Core electrical counts
    for key in ('nodes', 'lines', 'loads', 'switches', 'sources'):
        if key in expected and actual.get(key) != expected.get(key):
            errors.append(f'{key} count mismatch: expected {expected.get(key)}, actual {actual.get(key)}')

    # Equipment (SED trafos / capacitors / regulators)
    equipment_errors: list[str] = []
    for key in ('transformers', 'substations_sed', 'capacitors', 'regulators'):
        if key not in expected:
            continue
        if actual.get(key) != expected.get(key):
            msg = f'{key} count mismatch: expected {expected.get(key)}, actual {actual.get(key)}'
            if require_equipment:
                equipment_errors.append(msg)
            else:
                warnings.append(msg)
    if expected.get('capacitors', 0) == 0 and actual.get('capacitors', 0) == 0:
        warnings.append(
            'Sin bancos de condensadores en DGS: la entrada no trae ninguno colocado en la '
            'red ([SHUNT CAPACITOR SETTING] del RED o CYMSHUNTCAPACITOR de la .mdb); el '
            'catálogo de BD_Equipo solo no basta.'
        )
    if expected.get('regulators', 0) == 0 and actual.get('regulators', 0) == 0:
        warnings.append(
            'Sin reguladores de tensión en DGS: el RED export no trae REGULATOR SETTING '
            '(solo catálogo BD_Equipo).'
        )
    errors.extend(equipment_errors)
    equipment_pass = not equipment_errors

    capacitor_reread = reread_capacitors(app, list(manifest.get('capacitor_banks') or []))
    if capacitor_reread['status'] != 'VERIFICADO_PERSISTENCIA':
        warnings.extend(item['message'] for item in capacitor_reread.get('corrections') or [])
        warnings.extend(capacitor_reread.get('mismatches') or [])

    # GPS / scaled location
    terms = _contents(net, '*.ElmTerm')
    lines = _contents(net, '*.ElmLne')
    loads = _contents(net, '*.ElmLod')
    sources = _contents(net, '*.ElmXnet')

    expected_geo = {str(k)[:40]: v for k, v in manifest.get('nodes', {}).items()}
    valid_gps = 0
    bad_gps: list[str] = []
    sin_coordenadas_en_archivo = 0
    for term in terms:
        lat = _attr(term, 'GPSlat')
        lon = _attr(term, 'GPSlon')
        try:
            latf, lonf = float(lat), float(lon)
            ok = math.isfinite(latf) and math.isfinite(lonf) and -90 <= latf <= 90 and -180 <= lonf <= 180
        except (TypeError, ValueError):
            ok = False
        if ok:
            valid_gps += 1
        elif expected_geo and _name(term) not in expected_geo:
            # 015:RF-12: el archivo original no le da coordenadas; no hay con qué compararla.
            sin_coordenadas_en_archivo += 1
        else:
            bad_gps.append(_name(term))
    gps_coverage = (100.0 * valid_gps / len(terms)) if terms else 0.0
    if bad_gps:
        errors.append(f'{len(bad_gps)} ElmTerm objects have invalid GPSlat/GPSlon')

    if len(expected_geo) != len(manifest.get('nodes', {})):
        warnings.append(
            'Some source node names collide after 40-character DGS loc_name truncation; '
            'per-name GPS comparison skipped for those collisions.'
        )
    imported_by_name = {_name(t): t for t in terms}
    coordinate_mismatches = 0
    compared = 0
    for name, point in expected_geo.items():
        term = imported_by_name.get(name)
        if term is None:
            continue
        compared += 1
        try:
            latf = float(_attr(term, 'GPSlat'))
            lonf = float(_attr(term, 'GPSlon'))
            if not (
                math.isclose(latf, float(point['lat']), rel_tol=0.0, abs_tol=1e-7)
                and math.isclose(lonf, float(point['lon']), rel_tol=0.0, abs_tol=1e-7)
            ):
                coordinate_mismatches += 1
        except Exception:
            coordinate_mismatches += 1
    if coordinate_mismatches:
        errors.append(f'{coordinate_mismatches} ElmTerm GPS coordinates differ from the conversion manifest')
    location_scale_pass = coordinate_mismatches == 0 and not bad_gps and len(terms) > 0

    # Connectivity
    valid_lines = 0
    for line in lines:
        c1 = _branch_cubicle(line, 0)
        c2 = _branch_cubicle(line, 1)
        if (
            c1 is not None
            and c2 is not None
            and _terminal_of_cubicle(c1) is not None
            and _terminal_of_cubicle(c2) is not None
        ):
            valid_lines += 1
    if valid_lines != len(lines):
        errors.append(f'{len(lines) - valid_lines} ElmLne objects do not resolve to two valid terminal cubicles')

    unconnected_single = 0
    for obj in [*loads, *sources]:
        if _terminal_of_cubicle(_one_terminal_cubicle(obj)) is None:
            unconnected_single += 1
    if unconnected_single:
        errors.append(f'{unconnected_single} load/source objects do not resolve to a terminal cubicle')
    connectivity_pass = valid_lines == len(lines) and unconnected_single == 0

    trazados = compare_line_gps(lines, manifest)
    if trazados['mismatches']:
        errors.append(
            f"{trazados['mismatches']} ElmLne no tienen en PowerFactory el trazado GPS del "
            f"manifiesto (spec 010); ejemplos: {trazados['mismatch_sample']}")

    # Diagram
    diagram = _attr(net, 'pDiagram')
    diagram_name = _name(diagram) if diagram is not None else None
    graphic_count = None
    graphic_connector_count = None
    if diagram is not None:
        try:
            graphic_count = len(_contents(diagram, '*.IntGrf'))
            graphic_connector_count = len(_contents(diagram, '*.IntGrfcon'))
        except Exception:
            pass
    diagram_pass = diagram is not None
    # Motivo de cada fallo del diagrama, para que el «Caso base» no salga ✗ sin causa
    # (CA191, 2026-10-15: «diagrama» fallaba con la lista de fallos vacía).
    diagram_fallos: list[str] = [] if diagram is not None else ['la grid no tiene diagrama']
    if require_diagram and diagram is None:
        errors.append('ElmNet.pDiagram is empty/unresolved; required geographic/single-line diagram was not materialised')

    render_evidence = None
    if export_wmf:
        target = Path(export_wmf)
        target.parent.mkdir(parents=True, exist_ok=True)
        if diagram is None:
            errors.append('Cannot export rendering evidence because ElmNet.pDiagram is unresolved')
        else:
            try:
                board = app.GetGraphicsBoard()
                try:
                    diagram.Show()
                except Exception:
                    board.Show(diagram)
                board.WriteWMF(str(target))
                if target.exists() and target.stat().st_size > 0:
                    render_evidence = str(target)
                else:
                    errors.append('Graphics Board did not produce a non-empty WMF rendering')
            except Exception as exc:
                errors.append(f'Network diagram rendering/export failed: {exc}')
        diagram_pass = diagram_pass and render_evidence is not None

    if export_wmf and render_evidence is None:
        diagram_fallos.append('no se pudo exportar la imagen del diagrama')
    if require_diagram and graphic_count == 0:
        errors.append('Associated diagram exposes zero IntGrf objects')
        diagram_pass = False
        diagram_fallos.append('el diagrama no tiene objetos gráficos')
    # Una línea sin su recorrido real sale recta en la vista geográfica (spec 010, RF-7).
    if trazados['mismatches']:
        diagram_pass = False
        diagram_fallos.append(f"{trazados['mismatches']} líneas sin su trazado GPS")
    # La curva de cada línea en la grid tiene que ser la del mapa geográfico.
    curvas = None
    if diagram is not None:
        try:
            gps_lineas = {_name(l): [tuple(float(x) for x in fila)[:2]
                                     for fila in (_attr(l, 'GPScoords') or [])] for l in lines}
            diagramas = diagram.objetos if isinstance(diagram, _RedesUnidas) else [diagram]
            curvas = separacion_por_diagrama([curvas_de_la_grid(d) for d in diagramas], gps_lineas)
        except Exception as exc:  # noqa: BLE001 - se informa, no se adivina
            curvas = {'error': str(exc)}
            warnings.append(f'No se pudo comparar la grid con el mapa geográfico: {exc}')
        # Se avisa, no bloquea (015:RF-5 pide que el diagrama exista): la curva del
        # unifilar no entra en el cálculo, y el GPS y el trazado del mapa ya se comprueban
        # aparte. CA191, importado el 2026-10-14 con el escritor que recortaba las curvas,
        # quedaba sin calibrar por 296 curvas del unifilar con el mapa perfecto.
        if curvas.get('distintas'):
            warnings.append(
                f"{cuenta(curvas['distintas'], 'línea', 'líneas')} {plural(curvas['distintas'], 'tiene', 'tienen')} en la grid otra curva que en el mapa "
                f"geográfico (más de {TOLERANCIA_CURVA_M:g} m); ejemplos: {curvas['muestra']}. "
                'Reimporte el DGS actual si quiere el unifilar igual al mapa.')

    # 015:RF-6, RF-7, RF-32 a RF-36: capacidades, grupo y tensión de baja frente al DGS
    # importado; el grupo y la baja se corrigen antes del flujo para que no lo paren.
    equipos: dict[str, list] = {'sin_capacidad': [], 'capacidad_distinta': [],
                                'a_corregir': [], 'no_en_archivo': []}
    correcciones: list[dict] = []
    trafos = _contents(net, '*.ElmTr2')
    if source_dgs is not None and Path(source_dgs).is_file():
        from convertersmartgrid.adaptadores.capacidades import comparar_equipos, equipos_de_dgs
        from convertersmartgrid.adaptadores.validate import parse_dgs

        archivo = equipos_de_dgs(parse_dgs(source_dgs))
        equipos = comparar_equipos(archivo, leer_equipos_pf(trafos, lines))
        if equipos['a_corregir'] and corregir:
            correcciones = corregir_trafos(equipos['a_corregir'], trafos,
                                           _calc_objects(app, '*.ElmTr2') or trafos)
        elif equipos['a_corregir']:
            # 015:RF-19: con «Sin proyecto» creado, el «Caso base» ya no se toca; lo que
            # habría que corregir se dice y lo decide el operador.
            correcciones = [{**item, 'corregido': False,
                             'motivo': '«Sin proyecto» ya existe: el «Caso base» no se toca '
                                       ''} for item in equipos['a_corregir']]
        for x in equipos['sin_capacidad']:
            errors.append(f"{x['clase']} {x['nombre']} sin capacidad definida en DIgSILENT")
    else:
        warnings.append('Sin el DGS original no se comparan capacidades, grupo de conexión '
                        'ni tensión de baja (spec 015).')
        equipos['sin_capacidad'].append({'clase': 'DGS', 'nombre': 'archivo original ausente'})

    # Load flow convergence on active study case
    load_flow: dict[str, Any] = {
        'requested': run_load_flow,
        'pass': None,
        'return_code': None,
        'ldf_valid': None,
    }
    load_flow_loop = None
    convergence_pass = None
    tras_flujo = None
    if run_load_flow:
        if fix_until_converge:
            load_flow_loop = run_load_flow_until_converged(app, max_intents=max_intents)
            final = load_flow_loop.get('final_load_flow') or {}
            load_flow['pass'] = bool(load_flow_loop.get('pass'))
            load_flow['return_code'] = final.get('return_code')
            load_flow['ldf_valid'] = final.get('ldf_valid')
            load_flow['converged_after_intent'] = load_flow_loop.get('converged_after_intent')
            load_flow['attempts'] = len(load_flow_loop.get('attempts') or [])
            convergence_pass = load_flow['pass']
            if not convergence_pass:
                errors.append('Load flow did not converge after correction intents')
                for err in final.get('errors') or []:
                    errors.append(err)
                final_diag = load_flow_loop.get('final_diagnosis')
                if final_diag:
                    for issue in final_diag.get('issues') or []:
                        warnings.append(f'LDF diagnosis: {issue}')
        else:
            ldf = execute_load_flow(app, relaxed=False)
            load_flow['pass'] = ldf.get('pass')
            load_flow['return_code'] = ldf.get('return_code')
            load_flow['return_meaning'] = ldf.get('return_meaning')
            load_flow['ldf_valid'] = ldf.get('ldf_valid')
            load_flow['errors'] = list(ldf.get('errors') or [])                # 078:RF-6
            convergence_pass = bool(ldf.get('pass'))
            # 015:RF-38 a RF-40: no converger no bloquea; se reduce la demanda del «Caso
            # base» hasta que converja, salvo con «Sin proyecto» ya creado (RF-39).
            warnings.extend(ldf.get('errors') or [])
            if not convergence_pass:
                convergence_pass = dar_solucion(app, ldf, load_flow, corregir=corregir)
            if convergence_pass:
                tras_flujo = leer_tras_flujo(app)                              # 081:RF-11 a RF-13

    powerfactory_runtime_pass = not errors
    report = {
        'tras_flujo': tras_flujo,
        'feeder': feeder,
        'network_id': manifest.get('network_id'),
        'powerfactory_runtime_pass': powerfactory_runtime_pass,
        'geographic_diagram_pass': diagram_pass,
        'convergence_pass': convergence_pass,
        'location_scale_pass': location_scale_pass,
        'connectivity_pass': connectivity_pass,
        'equipment_pass': equipment_pass,
        'capacitor_reread': capacitor_reread,
        'expected_counts': expected,
        'actual_counts': actual,
        'gps': {
            'valid': valid_gps,
            'total': len(terms),
            'coverage_pct': round(gps_coverage, 9),
            'invalid_names_sample': bad_gps[:20],
            'coordinate_mismatches': coordinate_mismatches,
            'compared_terminals': compared,
            'invalid_in_manifest': len(bad_gps),
            'sin_coordenadas_en_archivo': sin_coordenadas_en_archivo,
            'lines_with_path': trazados['with_path'],
            'compared_line_paths': trazados['compared'],
            'line_path_mismatches': trazados['mismatches'],
            'line_path_mismatch_sample': trazados['mismatch_sample'],
        },
        'connectivity': {'valid_lines': valid_lines, 'total_lines': len(lines)},
        'diagram': {
            'object_name': diagram_name,
            'graphic_objects': graphic_count,
            'graphic_connections': graphic_connector_count,
            'render_evidence': render_evidence,
            'require_diagram': require_diagram,
            'curvas_grid_mapa': curvas,
            'fallos': diagram_fallos if not diagram_pass else [],
        },
        'load_flow': load_flow,
        'load_flow_loop': load_flow_loop,
        'errors': errors,
        'warnings': warnings,
    }
    report['caso_base'] = resumen_caso_base(report, equipos, correcciones,
                                            variaciones_activas(app))
    warnings.extend(a for a in report['caso_base']['avisos'] if a not in warnings)
    return report


def _write_reports(report: dict, json_path: Path, txt_path: Path) -> None:
    json_path.parent.mkdir(parents=True, exist_ok=True)
    txt_path.parent.mkdir(parents=True, exist_ok=True)
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    lines = [
        f"POWERFACTORY RUNTIME ACCEPTANCE: {report['feeder']}",
        '=' * 78,
        f"PowerFactory runtime PASS: {report['powerfactory_runtime_pass']}",
        f"Connectivity PASS:         {report.get('connectivity_pass')}",
        f"Location/scale PASS:       {report.get('location_scale_pass')}",
        f"Equipment PASS:            {report.get('equipment_pass')}",
        f"Caso base (spec 015):      {(report.get('caso_base') or {}).get('status')}",
        f"Geographic diagram PASS:   {report.get('geographic_diagram_pass')}",
        f"Curvas grid = mapa:        {((report.get('diagram') or {}).get('curvas_grid_mapa') or {}).get('compared')} "
        f"líneas, {((report.get('diagram') or {}).get('curvas_grid_mapa') or {}).get('distintas')} distintas, "
        f"máx. {((report.get('diagram') or {}).get('curvas_grid_mapa') or {}).get('max_m')} m",
        f"Convergence PASS:          {report.get('convergence_pass')}",
        f"Flujo (spec 078):          {(report.get('flujo') or {}).get('estado')} — {(report.get('flujo') or {}).get('motivo')}",
        f"Load flow executed:         {(report.get('load_flow') or {}).get('requested')}",
        f"Load flow PASS:             {(report.get('load_flow') or {}).get('pass')}",
        '',
        'COUNTS (expected vs DIgSILENT)',
    ]
    for key in sorted(set(report.get('expected_counts', {})) | set(report.get('actual_counts', {}))):
        lines.append(
            f"  {key}: expected={report.get('expected_counts', {}).get(key)} "
            f"actual={report.get('actual_counts', {}).get(key)}"
        )
    lines += [
        '',
        f"GPS terminals: {report['gps']['valid']}/{report['gps']['total']} ({report['gps']['coverage_pct']} %)",
        f"GPS mismatches vs manifest: {report['gps'].get('coordinate_mismatches')}",
        f"Lines with GPS path: {report['gps'].get('lines_with_path')}/"
        f"{report['connectivity']['total_lines']}; "
        f"path mismatches vs manifest: {report['gps'].get('line_path_mismatches')}",
        f"Lines with two valid terminal connections: "
        f"{report['connectivity']['valid_lines']}/{report['connectivity']['total_lines']}",
        f"Diagram object: {report['diagram']['object_name']}",
        f"Rendered evidence: {report['diagram']['render_evidence']}",
        '',
        f"ERRORS: {len(report['errors'])}",
    ]
    lines.extend(f'  - {x}' for x in report['errors'])
    lines.append(f"WARNINGS: {len(report['warnings'])}")
    lines.extend(f'  - {x}' for x in report['warnings'])
    flujo = report.get('flujo') or {}
    if flujo.get('fallos') or flujo.get('historial'):                          # 078:RF-28
        lines += ['', 'FLUJO']
        lines.extend(f'  - {x}' for x in flujo.get('fallos') or [])
        lines.extend(f"  intento: {h.get('accion') or json.dumps(h, ensure_ascii=False)} → "
                     f"converge={h.get('converge')} return_code={h.get('return_code')}"
                     for h in flujo.get('historial') or [])
    if report.get('import'):
        lines += ['', 'IMPORT', json.dumps(report['import'], ensure_ascii=False, indent=2)]
    if report.get('study_scenario'):
        lines += ['', 'STUDY / SCENARIO', json.dumps(report['study_scenario'], ensure_ascii=False, indent=2)]
    if report.get('scenario_ensure'):
        lines += ['', 'SCENARIO ENSURE', json.dumps(report['scenario_ensure'], ensure_ascii=False, indent=2)]
    if report.get('load_flow_loop'):
        loop = report['load_flow_loop']
        lines += [
            '',
            'LOAD FLOW CORRECTIONS',
            f"  pass={loop.get('pass')} converged_after={loop.get('converged_after_intent')!r}",
        ]
        for att in loop.get('attempts') or []:
            intent = att.get('intent') or att.get('phase')
            lf = att.get('load_flow') or {}
            corr = att.get('correction') or {}
            lines.append(
                f"  attempt {att.get('attempt')}: {intent} → ldf_pass={lf.get('pass')} "
                f"solution={corr.get('solution') or '-'}"
            )
            diag = att.get('diagnosis') or {}
            for issue in (diag.get('issues') or [])[:3]:
                lines.append(f"    diagnosis: {issue}")
    if report.get('study_suite'):
        suite = report['study_suite']
        lines += [
            '',
            'STUDY SUITE',
            f"  ok={suite.get('ok')} requested={suite.get('studies_requested')}",
        ]
        for res in suite.get('results') or []:
            lines.append(
                f"  - {res.get('study')}: pass={res.get('pass')} "
                f"available={res.get('available', True)} "
                f"command={res.get('command')}"
            )
            for err in (res.get('errors') or [])[:3]:
                lines.append(f"      error: {err}")
            for warn in (res.get('warnings') or [])[:3]:
                lines.append(f"      warn: {warn}")
        for gap in suite.get('gaps_noted') or []:
            lines.append(f"  gap: {gap.get('study')}: {gap.get('note')}")
    if report.get('dgs_persist'):
        persist = report['dgs_persist']
        lines += [
            '',
            'DGS PERSIST (convert out_dir)',
            f"  ok={persist.get('ok')} out_dir={persist.get('out_dir')}",
            f"  dgs={persist.get('dgs')}",
            f"  converged_dgs={persist.get('converged_dgs')}",
        ]
        for action in (persist.get('persist') or {}).get('actions') or []:
            lines.append(f"  - {action}")
        export_info = persist.get('export_converged') or {}
        if export_info:
            lines.append(
                f"  export: ok={export_info.get('ok')} method={export_info.get('method')!r} "
                f"path={export_info.get('path')}"
            )
    txt_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description='Import DGS into DIgSILENT PowerFactory and validate connectivity/convergence/GPS'
    )
    p.add_argument(
        '--manifest',
        help='Generated <FEEDER>_geography.json (optional if --import-dgs alone for import+LDF)',
    )
    project_source = p.add_mutually_exclusive_group()
    project_source.add_argument(
        '--import-dgs',
        help='Path to .dgs — imports via ComImport into a new PF project before checks',
    )
    project_source.add_argument(
        '--existing-project',
        help='Ruta exacta de un proyecto PF existente; lo activa y valida sin ComImport',
    )
    p.add_argument(
        '--source-dgs',
        help='DGS de procedencia usado solo para probar identidad al adoptar un proyecto existente',
    )
    p.add_argument('--project-name', help='Optional PF project name for ComImport')
    p.add_argument('--pf-carpeta', metavar='NOMBRE',
                   help='Carpeta de DIgSILENT donde queda el proyecto importado (spec 005). '
                        'Por defecto, la del perfil de empresa o «ConverterSmartGrid».')
    p.add_argument('--conservar', nargs='*', default=[], metavar='PROYECTO',
                   help='Proyectos con trabajos pendientes en la web: la retirada de las versiones anteriores '
                        'del importado no los borra (100:RF-16)')
    p.add_argument('--feeder-metadata', help='Sidecar de procedencia por alimentador ligado al DGS')
    p.add_argument('--source-run-id', help='Ejecución fuente que debe declarar el sidecar')
    p.add_argument('--source-mode', choices=('txt', 'mdb', 'vnr'), help='Modo de la ejecución fuente')
    p.add_argument('--source-fingerprint', help='SHA-256 de identidad de la ejecución fuente')
    p.add_argument('--reconstruction-report', help='Informe ligado al DGS reconstruido')
    p.add_argument('--reconstruction-report-sha256', help='SHA-256 canónico esperado del informe')
    p.add_argument(
        '--activate-base',
        action='store_true',
        default=True,
        help='Activate Study Case base + Operation Scenario base (default: on)',
    )
    p.add_argument('--no-activate-base', action='store_true', help='Skip study/scenario activation')
    p.add_argument(
        '--ensure-scenario',
        action='store_true',
        default=True,
        help='Create IntScenario if missing and activate it (default: on)',
    )
    p.add_argument('--no-ensure-scenario', action='store_true', help='Do not create IntScenario')
    p.add_argument('--run-load-flow', action='store_true', help='Execute ComLdf and require convergence')
    p.add_argument(
        '--fix-until-converge',
        action='store_true',
        help='On LDF failure: diagnose and apply correction intents until convergence',
    )
    p.add_argument('--max-intents', type=int, default=7, help='Max correction intents (default 7)')
    p.add_argument(
        '--run-studies',
        action='store_true',
        help=(
            'After import/activate, run the study suite (default: ComLdf + ComShc). '
            'Implies load-flow; see --studies'
        ),
    )
    p.add_argument(
        '--studies',
        default='',
        help=(
            'Comma-separated study ids for --run-studies '
            f'(default: {",".join(DEFAULT_STUDY_SUITE)}). '
            f'Registered: {",".join(sorted(STUDY_REGISTRY))}'
        ),
    )
    p.add_argument(
        '--list-studies',
        action='store_true',
        help='Print registered study suite / gaps and exit (no PF connection)',
    )
    p.add_argument('--require-diagram', action='store_true', help='Require ElmNet.pDiagram + IntGrf')
    p.add_argument(
        '--require-equipment',
        action='store_true',
        default=True,
        help='Fail if transformer/capacitor/regulator counts mismatch manifest (default)',
    )
    p.add_argument('--no-require-equipment', action='store_true')
    p.add_argument('--export-wmf', help='Optional WMF path for diagram rendering evidence')
    p.add_argument('--output-json', help='Runtime acceptance JSON report')
    p.add_argument('--cancel-file', help='Si aparece, el «Caso base» no empieza el paso siguiente (086:RF-184)')
    p.add_argument('--output-txt', help='Runtime acceptance text report')
    p.add_argument(
        '--persist-dir',
        help=(
            'Convert out_dir where {feeder}.dgs must remain after the gate '
            '(default: parent of --import-dgs, same as web/CLI individual convert)'
        ),
    )
    p.add_argument(
        '--no-persist-dgs',
        action='store_true',
        help='Do not copy/ensure DGS into convert out_dir after import/LDF',
    )
    p.add_argument(
        '--export-converged-dgs',
        action='store_true',
        default=True,
        help=(
            'After LDF convergence, try ComExport to {feeder}_pf_converged.dgs '
            'in the persist/convert folder (default: on)'
        ),
    )
    p.add_argument(
        '--no-export-converged-dgs',
        action='store_true',
        help='Skip ComExport of converged project (still persist converter DGS)',
    )
    p.add_argument('--no-start-engine', action='store_true', help='Do not call GetApplicationExt')
    p.add_argument('--pf-args', default='', help='Args for GetApplicationExt (default empty)')
    return p


def _salir_si_cancelado(args: argparse.Namespace, antes_de: str) -> int | None:
    """086:RF-184: con el fichero de cancelación de la web, para entre dos pasos con un informe que lo dice; sin él, None.

    Sin esto, cancelar el «Caso base» desde la web mataba el guion a mitad de la verificación (recorrido e2e f13, L7):
    el informe no se escribía y el alimentador quedaba «sin informe», sin decir que lo había parado el operador.
    """
    if not args.cancel_file or not Path(args.cancel_file).exists():
        return None
    texto = f'cancelado antes de {antes_de}: el «Caso base» no se verificó'
    print(texto, flush=True)
    if args.output_json:
        Path(args.output_json).write_text(json.dumps({'cancelado': True, 'error': texto}, indent=2,
                                                     ensure_ascii=False) + '\n', encoding='utf-8')
    return 2


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    if args.list_studies:
        print(json.dumps(list_study_suite(), indent=2, ensure_ascii=False))
        return 0

    ensure_scenario = args.ensure_scenario and not args.no_ensure_scenario
    manifest_path = Path(args.manifest) if args.manifest else None
    studies_arg = tuple(
        s.strip() for s in (args.studies or '').split(',') if s.strip()
    ) or None
    run_studies = bool(args.run_studies)
    want_flow = bool(args.run_load_flow or args.fix_until_converge or run_studies)
    source_dgs_path = Path(args.source_dgs) if args.source_dgs else (
        Path(args.import_dgs) if args.import_dgs else None
    )

    if manifest_path is None and not args.import_dgs and not args.existing_project:
        print('ERROR: provide --manifest, --import-dgs or --existing-project', file=sys.stderr)
        return 1
    if args.existing_project and source_dgs_path is None:
        print('ERROR: --existing-project requires --source-dgs for auditable identity', file=sys.stderr)
        return 1
    if manifest_path is not None and not manifest_path.is_file():
        print(f'ERROR: manifest not found: {manifest_path}', file=sys.stderr)
        return 1
    # 015:RF-1: un proyecto existente se verifica entero como «Caso base». CA191
    # (2026-10-13) se adoptó sin manifiesto y quedó con 0 de 0 barras comparadas.
    if args.existing_project and manifest_path is None:
        print('ERROR: --existing-project requiere --manifest: sin la geografía del archivo '
              'original no se puede verificar el «Caso base».', file=sys.stderr)
        return 1
    if args.existing_project and (args.fix_until_converge or args.run_load_flow
                                  or args.run_studies):
        # 015:RF-39: la convergencia se prueba al importar el DGS; un proyecto ya importado
        # se verifica sin correr el flujo ni tocar sus cargas.
        print('ERROR: con --existing-project no se corre el flujo (--run-load-flow, '
              '--fix-until-converge, --run-studies): la convergencia del «Caso base» se '
              'prueba al importar el DGS.', file=sys.stderr)
        return 1

    try:
        source_evidence = verify_source_contract(
            source_dgs_path,
            Path(args.feeder_metadata) if args.feeder_metadata else None,
            source_run_id=args.source_run_id,
            source_mode=args.source_mode,
            source_fingerprint=args.source_fingerprint,
            reconstruction_report_path=(
                Path(args.reconstruction_report) if args.reconstruction_report else None
            ),
            reconstruction_report_sha256=args.reconstruction_report_sha256,
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f'ERROR: POWERFACTORY_SOURCE_RUN_MISMATCH: {exc}', file=sys.stderr)
        return 4

    try:
        app = connect_powerfactory(
            start_engine=not args.no_start_engine,
            command_line=args.pf_args,
        )
    except (ImportError, RuntimeError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        return 3
    # Primera línea solo con DIgSILENT ya respondiendo (005:RF-21): ver ``run_process``.
    usuario = app.GetCurrentUser() if hasattr(app, 'GetCurrentUser') else None
    print(f'Conectado a DIgSILENT como {getattr(usuario, "loc_name", "?")}.', flush=True)
    cancelado = _salir_si_cancelado(args, 'activar el proyecto')
    if cancelado is not None:
        return cancelado

    import_info = None
    study_info = None
    scenario_ensure = None
    flow_only_report = None
    dgs_persist_report = None
    feeder_metadata_report = None
    want_persist = not args.no_persist_dgs
    want_export_converged = bool(args.export_converged_dgs) and not args.no_export_converged_dgs
    persist_dir = Path(args.persist_dir) if args.persist_dir else None

    if args.existing_project:
        import_info = activate_existing_project(
            app, args.existing_project, args.pf_carpeta,
        )
        if not import_info.get('ok'):
            for err in import_info.get('errors') or []:
                print(f'ERROR: {err}', file=sys.stderr)
            # 018:RF-16: el informe dice por qué. PE10 de prueba (2026-11-10): el proyecto vinculado ya no estaba
            # en DIgSILENT y la web solo supo «el guion terminó con el código 2 sin informe».
            if args.output_json:
                Path(args.output_json).write_text(json.dumps(informe_sin_activar(import_info), indent=2,
                                                             ensure_ascii=False) + '\n', encoding='utf-8')
            return 2
        print(f"Activated existing project without import: {import_info.get('project_path')}")
        study_errors: list[str] = []
        caso_base = activar_caso_base(app)
        if caso_base is not None:
            # 015:RF-1: con los casos de la spec 011 se verifica el «Caso base», no el
            # caso que quedó activo al cerrar DIgSILENT.
            study_info = {'active_study_case': caso_base, 'study_activated': True,
                          'scenario_activated': app.GetActiveScenario() is not None,
                          'errors': []}
        elif args.activate_base and not args.no_activate_base:
            study_info = activate_base_study_and_scenario(app)
            study_errors.extend(study_info.get('errors') or [])
            if ensure_scenario and not study_info.get('scenario_activated'):
                scenario_ensure = ensure_operation_scenario(app)
                study_errors.extend(scenario_ensure.get('errors') or [])
        feeder_metadata_report = {
            'status': 'ADOPTED_EXISTING_PROJECT',
            'reread_verified': True,
            'reread_count': len(_calc_objects(app, '*.ElmFeeder')),
            'project_path': import_info.get('project_path'),
            'project_folder': import_info.get('project_folder'),
            'warning': (
                'Proyecto existente adoptado por ruta exacta; no se ejecutó ComImport '
                'ni se creó un proyecto duplicado.'
            ),
        }
        loop = None
        suite = None
        flow_errors: list[str] = []
        flow_warnings: list[str] = [feeder_metadata_report['warning']]
        if run_studies:
            suite = run_study_suite(
                app, studies=studies_arg,
                fix_until_converge=bool(args.fix_until_converge),
                max_intents=args.max_intents,
            )
            loop = next(
                (item.get('load_flow_loop') for item in suite.get('results') or []
                 if item.get('study') == 'load_flow'),
                None,
            )
            flow_errors.extend(suite.get('errors') or [])
            flow_warnings.extend(suite.get('warnings') or [])
            flow_only_report = {
                'ok': bool(import_info.get('ok')) and not study_errors and not flow_errors,
                'load_flow_loop': loop,
                'study_suite': suite,
                'errors': study_errors + flow_errors,
                'warnings': flow_warnings,
            }
        # Sin estudios, el flujo lo corre ``run_acceptance`` después de corregir el grupo
        # y la tensión de baja de los transformadores (015:RF-34): correrlo aquí lo
        # haría antes de la corrección.
    elif args.import_dgs and (manifest_path is None or args.fix_until_converge or run_studies):
        # Web / one-shot path: import → scenario → LDF (+ optional study suite).
        try:
            flow_only_report = run_import_activate_flow(
                app,
                Path(args.import_dgs),
                project_name=args.project_name,
                carpeta=args.pf_carpeta,
                conservar=args.conservar,
                feeder_metadata_path=args.feeder_metadata,
                ensure_scenario=ensure_scenario,
                run_load_flow_flag=want_flow and not run_studies,
                fix_until_converge=bool(args.fix_until_converge),
                max_intents=args.max_intents,
                run_studies=run_studies,
                studies=studies_arg,
                persist_dgs=want_persist,
                persist_dir=persist_dir,
                export_converged_dgs=want_export_converged,
            )
            import_info = flow_only_report.get('import')
            study_info = flow_only_report.get('study_scenario')
            scenario_ensure = flow_only_report.get('scenario_ensure')
            feeder_metadata_report = flow_only_report.get('feeder_metadata')
            dgs_persist_report = flow_only_report.get('dgs_persist')
            if import_info:
                print(f"Imported DGS into project: {import_info.get('project_name')}")
            if study_info:
                print(
                    f"StudyCase={study_info.get('active_study_case')!r} "
                    f"Scenario={study_info.get('active_scenario')!r}"
                )
            if scenario_ensure:
                print(
                    f"Scenario ensure: created={scenario_ensure.get('created')} "
                    f"name={scenario_ensure.get('scenario')!r} "
                    f"activated={scenario_ensure.get('activated')}"
                )
            if feeder_metadata_report:
                print('Feeder metadata:', feeder_metadata_report)
            loop = flow_only_report.get('load_flow_loop') or {}
            print(f"Load flow converge: {loop.get('pass')} after={loop.get('converged_after_intent')!r}")
            for att in loop.get('attempts') or []:
                corr = att.get('correction') or {}
                lf = att.get('load_flow') or {}
                if corr.get('solution'):
                    print(f"  intent {att.get('intent')}: {corr.get('solution')} → pass={lf.get('pass')}")
            suite = flow_only_report.get('study_suite')
            if suite:
                print(f"Study suite ok={suite.get('ok')} requested={suite.get('studies_requested')}")
                for res in suite.get('results') or []:
                    print(
                        f"  study {res.get('study')}: pass={res.get('pass')} "
                        f"available={res.get('available', True)}"
                    )
            if dgs_persist_report:
                print(
                    f"DGS persist: ok={dgs_persist_report.get('ok')} "
                    f"out_dir={dgs_persist_report.get('out_dir')} "
                    f"dgs={dgs_persist_report.get('dgs')}"
                )
                if dgs_persist_report.get('converged_dgs'):
                    print(f"DGS converged export: {dgs_persist_report.get('converged_dgs')}")
            if not flow_only_report.get('ok') and manifest_path is None:
                for err in flow_only_report.get('errors') or []:
                    print(f'ERROR: {err}', file=sys.stderr)
                feeder = Path(args.import_dgs).stem
                report = {
                    'feeder': feeder,
                    'powerfactory_runtime_pass': False,
                    'connectivity_pass': None,
                    'location_scale_pass': None,
                    'equipment_pass': None,
                    'geographic_diagram_pass': None,
                    'convergence_pass': (flow_only_report.get('load_flow_loop') or {}).get('pass'),
                    'load_flow': {
                        'requested': True,
                        'pass': (flow_only_report.get('load_flow_loop') or {}).get('pass'),
                    },
                    'load_flow_loop': flow_only_report.get('load_flow_loop'),
                    'study_suite': flow_only_report.get('study_suite'),
                    'import': import_info,
                    'study_scenario': study_info,
                    'scenario_ensure': scenario_ensure,
                    'feeder_metadata': feeder_metadata_report,
                    'feeder_metadata': feeder_metadata_report,
                    'dgs_persist': dgs_persist_report,
                    'errors': list(flow_only_report.get('errors') or []),
                    'warnings': list(flow_only_report.get('warnings') or []),
                    'expected_counts': {},
                    'actual_counts': {},
                    'gps': {'valid': 0, 'total': 0, 'coverage_pct': 0.0},
                    'connectivity': {'valid_lines': 0, 'total_lines': 0},
                    'diagram': {'object_name': None, 'render_evidence': None},
                }
                dgs_path = Path(args.import_dgs)
                json_path = Path(args.output_json) if args.output_json else dgs_path.with_name(
                    f'{feeder}_powerfactory_acceptance.json'
                )
                txt_path = Path(args.output_txt) if args.output_txt else dgs_path.with_name(
                    f'{feeder}_powerfactory_acceptance.txt'
                )
                attach_source_evidence(report, source_evidence)
                _write_reports(report, json_path, txt_path)
                return 2
        except Exception as exc:
            print(f'ERROR: import/activate/flow failed: {exc}', file=sys.stderr)
            return 2
    elif args.import_dgs:
        try:
            import_info = import_dgs_file(
                app,
                Path(args.import_dgs),
                project_name=args.project_name,
                carpeta=args.pf_carpeta,
                conservar=args.conservar,
            )
            time.sleep(0.5)
            if not import_info['ok']:
                print('ERROR: DGS import reported issues:', file=sys.stderr)
                for err in import_info['errors']:
                    print(f'  - {err}', file=sys.stderr)
                return 2
            print(f"Imported DGS into project: {import_info['project_name']}")
        except Exception as exc:
            print(f'ERROR: DGS import failed: {exc}', file=sys.stderr)
            return 2

        if args.activate_base and not args.no_activate_base:
            study_info = activate_base_study_and_scenario(app)
            for err in study_info.get('errors') or []:
                print(f'WARN study/scenario: {err}', file=sys.stderr)
            print(
                f"StudyCase={study_info.get('active_study_case')!r} "
                f"Scenario={study_info.get('active_scenario')!r}"
            )
            if ensure_scenario and not study_info.get('scenario_activated'):
                scenario_ensure = ensure_operation_scenario(app)
                for err in scenario_ensure.get('errors') or []:
                    print(f'WARN ensure-scenario: {err}', file=sys.stderr)
                print(
                    f"Scenario ensure: created={scenario_ensure.get('created')} "
                    f"name={scenario_ensure.get('scenario')!r}"
                )
        try:
            feeder_metadata_report = apply_imported_feeder_metadata_and_restore(
                app, import_info, Path(args.import_dgs),
                Path(args.feeder_metadata) if args.feeder_metadata else None,
                restore_study=bool(args.activate_base and not args.no_activate_base),
                ensure_scenario=ensure_scenario,
            )
            if feeder_metadata_report.get('status') == 'assigned':
                print('Feeder metadata assigned:', feeder_metadata_report.get('by_feeder'))
            elif feeder_metadata_report.get('warning'):
                print('WARN feeder metadata:', feeder_metadata_report['warning'])
        except Exception as exc:
            feeder_metadata_report = {
                'status': 'failed',
                'error': str(exc),
                'rollback': getattr(exc, 'rollback', {
                    'status': 'NOT_AVAILABLE', 'attempted': False, 'restored': 0,
                }),
            }
            print(f'ERROR feeder metadata: {exc}', file=sys.stderr)
        if run_studies:
            suite = run_study_suite(
                app,
                studies=studies_arg,
                fix_until_converge=bool(args.fix_until_converge),
                max_intents=args.max_intents,
            )
            flow_only_report = {
                'ok': suite.get('ok'),
                'load_flow_loop': next(
                    (
                        r.get('load_flow_loop')
                        for r in suite.get('results') or []
                        if r.get('study') == 'load_flow'
                    ),
                    None,
                ),
                'study_suite': suite,
                'errors': list(suite.get('errors') or []),
                'warnings': list(suite.get('warnings') or []),
            }
            print(f"Study suite ok={suite.get('ok')}")
            for res in suite.get('results') or []:
                print(f"  study {res.get('study')}: pass={res.get('pass')}")
        if want_persist and dgs_persist_report is None:
            loop = (flow_only_report or {}).get('load_flow_loop') or {}
            dgs_persist_report = persist_after_pf_gate(
                Path(args.import_dgs),
                out_dir=persist_dir,
                app=app,
                export_converged=want_export_converged,
                converged=bool(loop.get('pass')),
            )
            print(
                f"DGS persist: ok={dgs_persist_report.get('ok')} "
                f"out_dir={dgs_persist_report.get('out_dir')} "
                f"dgs={dgs_persist_report.get('dgs')}"
            )
    else:
        # Manifest-only: activate existing project state.
        if args.activate_base and not args.no_activate_base:
            study_info = activate_base_study_and_scenario(app)
            print(
                f"StudyCase={study_info.get('active_study_case')!r} "
                f"Scenario={study_info.get('active_scenario')!r}"
            )
            if ensure_scenario and not study_info.get('scenario_activated'):
                scenario_ensure = ensure_operation_scenario(app)
        if run_studies:
            suite = run_study_suite(
                app,
                studies=studies_arg,
                fix_until_converge=bool(args.fix_until_converge),
                max_intents=args.max_intents,
            )
            flow_only_report = {
                'ok': suite.get('ok'),
                'load_flow_loop': next(
                    (
                        r.get('load_flow_loop')
                        for r in suite.get('results') or []
                        if r.get('study') == 'load_flow'
                    ),
                    None,
                ),
                'study_suite': suite,
                'errors': list(suite.get('errors') or []),
                'warnings': list(suite.get('warnings') or []),
            }

    if (
        want_persist
        and dgs_persist_report is None
        and args.import_dgs is None
        and manifest_path is not None
    ):
        feeder_guess = manifest_path.stem
        if feeder_guess.endswith('_geography'):
            feeder_guess = feeder_guess[: -len('_geography')]
        sibling = manifest_path.with_name(f'{feeder_guess}.dgs')
        if sibling.is_file():
            loop = (flow_only_report or {}).get('load_flow_loop') or {}
            dgs_persist_report = persist_after_pf_gate(
                sibling,
                out_dir=persist_dir or manifest_path.parent,
                app=app,
                export_converged=want_export_converged,
                converged=bool(loop.get('pass')),
            )

    if manifest_path is None:
        # Import+flow only (no geography acceptance).
        feeder = source_dgs_path.stem if source_dgs_path is not None else 'unknown'
        capacitor_contract: dict[str, Any] = {}
        if args.feeder_metadata and Path(args.feeder_metadata).is_file():
            try:
                capacitor_contract = json.loads(
                    Path(args.feeder_metadata).read_text(encoding='utf-8')
                )
            except (OSError, ValueError):
                capacitor_contract = {}
        capacitor_reread = reread_capacitors(
            app, list(capacitor_contract.get('capacitor_banks') or []),
        )
        report = {
            'feeder': feeder,
            'powerfactory_runtime_pass': bool(flow_only_report and flow_only_report.get('ok')),
            'connectivity_pass': None,
            'location_scale_pass': None,
            'equipment_pass': None,
            'geographic_diagram_pass': None,
            'convergence_pass': ((flow_only_report or {}).get('load_flow_loop') or {}).get('pass'),
            'load_flow': {
                'requested': want_flow,
                'pass': ((flow_only_report or {}).get('load_flow_loop') or {}).get('pass'),
                'return_code': ((flow_only_report or {}).get('load_flow_loop') or {})
                .get('final_load_flow', {})
                .get('return_code'),
            },
            'load_flow_loop': (flow_only_report or {}).get('load_flow_loop'),
            'study_suite': (flow_only_report or {}).get('study_suite'),
            'import': import_info,
            'adoption': import_info if args.existing_project else None,
            'study_scenario': study_info,
            'scenario_ensure': scenario_ensure,
            'feeder_metadata': feeder_metadata_report,
            'capacitor_reread': capacitor_reread,
            'dgs_persist': dgs_persist_report,
            'errors': list((flow_only_report or {}).get('errors') or []),
            'warnings': list((flow_only_report or {}).get('warnings') or []),
            'expected_counts': {},
            'actual_counts': {},
            'gps': {'valid': 0, 'total': 0, 'coverage_pct': 0.0},
            'connectivity': {'valid_lines': 0, 'total_lines': 0},
            'diagram': {'object_name': None, 'render_evidence': None},
        }
        if capacitor_reread['status'] != 'VERIFICADO_PERSISTENCIA':
            report['warnings'].extend(
                item['message'] for item in capacitor_reread.get('corrections') or []
            )
            report['warnings'].extend(capacitor_reread.get('mismatches') or [])
        if dgs_persist_report and not dgs_persist_report.get('ok'):
            report['errors'].extend(dgs_persist_report.get('errors') or [])
            report['powerfactory_runtime_pass'] = False
        dgs_path = source_dgs_path
        if dgs_path is None:  # protegido por las validaciones de entrada
            raise RuntimeError('No hay DGS de procedencia para escribir la aceptación')
        json_path = Path(args.output_json) if args.output_json else dgs_path.with_name(
            f'{feeder}_powerfactory_acceptance.json'
        )
        txt_path = Path(args.output_txt) if args.output_txt else dgs_path.with_name(
            f'{feeder}_powerfactory_acceptance.txt'
        )
        attach_source_evidence(report, source_evidence)
        attach_project_binding(
            report, app, source_evidence, import_info, fallback_feeder=feeder,
        )
        _write_reports(report, json_path, txt_path)
        print(f"PowerFactory runtime PASS: {report['powerfactory_runtime_pass']}")
        print(f"Convergence PASS: {report.get('convergence_pass')}")
        if dgs_persist_report:
            print(
                f"DGS persist: ok={dgs_persist_report.get('ok')} "
                f"out_dir={dgs_persist_report.get('out_dir')}"
            )
        print(f"JSON: {json_path}")
        print(f"TXT: {txt_path}")
        return 0 if report['powerfactory_runtime_pass'] else 2

    # If we already ran import+flow via run_import_activate_flow, skip re-running LDF
    # inside acceptance unless --run-load-flow without fix (already done). Prefer
    # attaching the loop and only running static/geo checks.
    already_flowed = flow_only_report is not None
    cancelado = _salir_si_cancelado(args, 'comprobar la red')
    if cancelado is not None:
        return cancelado
    report = run_acceptance(
        app,
        manifest_path,
        run_load_flow=want_flow and not already_flowed,
        fix_until_converge=bool(args.fix_until_converge) and not already_flowed,
        max_intents=args.max_intents,
        require_diagram=args.require_diagram,
        export_wmf=args.export_wmf,
        require_equipment=args.require_equipment and not args.no_require_equipment,
        source_dgs=source_dgs_path,
        corregir=not sin_proyecto_existe(app),
    )
    corregidos = [x for x in (report.get('caso_base') or {}).get('transformadores_corregidos') or []
                  if x.get('corregido')]
    if already_flowed and corregidos:
        # 015:RF-34: el flujo de la importación corrió antes de corregir los
        # transformadores; el que cuenta para el «Caso base» es el de después.
        ldf = execute_load_flow(app, relaxed=False)
        flow_only_report['load_flow_loop'] = {
            'pass': bool(ldf.get('pass')),
            'attempts': [{'attempt': 0, 'phase': 'tras_corregir_trafos', 'load_flow': ldf}],
            'final_load_flow': ldf, 'converged_after_intent': None,
        }
        flow_only_report['errors'] = [e for e in flow_only_report.get('errors') or []
                                      if 'converge' not in e.lower()]
    if import_info is not None:
        report['import'] = import_info
    if feeder_metadata_report is not None:
        report['feeder_metadata'] = feeder_metadata_report
        if feeder_metadata_report.get('status') == 'failed':
            report['errors'].append(
                f"Feeder metadata assignment failed: {feeder_metadata_report.get('error')}"
            )
    if study_info is not None:
        report['study_scenario'] = study_info
        for err in study_info.get('errors') or []:
            report['errors'].append(err)
    if scenario_ensure is not None:
        report['scenario_ensure'] = scenario_ensure
        for err in scenario_ensure.get('errors') or []:
            report['errors'].append(err)
    if already_flowed and flow_only_report is not None:
        loop = flow_only_report.get('load_flow_loop')
        report['load_flow_loop'] = loop
        report['study_suite'] = flow_only_report.get('study_suite')
        report['load_flow'] = {
            'requested': True,
            'pass': bool(loop and loop.get('pass')),
            'return_code': (loop or {}).get('final_load_flow', {}).get('return_code'),
            'ldf_valid': (loop or {}).get('final_load_flow', {}).get('ldf_valid'),
            'converged_after_intent': (loop or {}).get('converged_after_intent'),
            'attempts': len((loop or {}).get('attempts') or []),
        }
        report['convergence_pass'] = bool(loop and loop.get('pass'))
        ajuste = None
        if not report['convergence_pass']:
            ajuste = (converger_caso_base(app) if not sin_proyecto_existe(app)
                      else {'omitido': 'sin_proyecto'})
            report['load_flow']['ajuste_de_cargas'] = ajuste
            report['convergence_pass'] = bool(ajuste.get('pass'))
        actualizar_flujo_caso_base(report.get('caso_base'), report)
        if AVISO_SIN_FLUJO in report['warnings']:
            # run_acceptance corrió sin flujo porque ya se había hecho en la importación.
            report['warnings'].remove(AVISO_SIN_FLUJO)
        if not report['convergence_pass']:
            # 015:RF-40: se informa y no bloquea.
            report['warnings'].append('Load flow did not converge after correction intents')
        for err in flow_only_report.get('errors') or []:
            # 015:RF-38 a RF-40: lo del flujo se avisa; el resto sigue siendo error.
            destino = report['warnings'] if 'converge' in err.lower() else report['errors']
            if err not in destino:
                destino.append(err)
        for warn in flow_only_report.get('warnings') or []:
            if warn not in report['warnings']:
                report['warnings'].append(warn)
    if dgs_persist_report is not None:
        report['dgs_persist'] = dgs_persist_report
        for warn in dgs_persist_report.get('warnings') or []:
            if warn not in report['warnings']:
                report['warnings'].append(warn)
        if not dgs_persist_report.get('ok'):
            for err in dgs_persist_report.get('errors') or []:
                if err not in report['errors']:
                    report['errors'].append(err)
    report['powerfactory_runtime_pass'] = not report['errors']

    feeder = report['feeder']
    json_path = Path(args.output_json) if args.output_json else manifest_path.with_name(
        f'{feeder}_powerfactory_acceptance.json'
    )
    txt_path = Path(args.output_txt) if args.output_txt else manifest_path.with_name(
        f'{feeder}_powerfactory_acceptance.txt'
    )
    attach_source_evidence(report, source_evidence)
    attach_project_binding(
        report, app, source_evidence, import_info, fallback_feeder=feeder,
    )
    _write_reports(report, json_path, txt_path)

    print(f"PowerFactory runtime PASS: {report['powerfactory_runtime_pass']}")
    print(f"Connectivity PASS: {report.get('connectivity_pass')}")
    print(f"Location/scale PASS: {report.get('location_scale_pass')}")
    print(f"Equipment PASS: {report.get('equipment_pass')}")
    print(f"Geographic diagram PASS: {report['geographic_diagram_pass']}")
    caso = report.get('caso_base') or {}
    print(f"Caso base: {caso.get('status')}  "
          + ', '.join(f"{k}={'OK' if v['pass'] else 'FALLA'}"
                      for k, v in (caso.get('comprobaciones') or {}).items()))
    print(f"Convergence PASS: {report.get('convergence_pass')}")
    print(f"Flujo: {report['flujo']['estado']} — {report['flujo']['motivo']}")
    if dgs_persist_report:
        print(
            f"DGS persist: ok={dgs_persist_report.get('ok')} "
            f"out_dir={dgs_persist_report.get('out_dir')} "
            f"dgs={dgs_persist_report.get('dgs')}"
        )
        if dgs_persist_report.get('converged_dgs'):
            print(f"DGS converged export: {dgs_persist_report.get('converged_dgs')}")
    print(f"JSON: {json_path}")
    print(f"TXT: {txt_path}")
    return 0 if report['powerfactory_runtime_pass'] else 2


if __name__ == '__main__':
    raise SystemExit(main())

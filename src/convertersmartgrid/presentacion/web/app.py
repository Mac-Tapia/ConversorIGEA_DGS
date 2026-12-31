"""API HTTP del conversor: FastAPI sobre el motor ``convertersmartgrid``, sin reescribirlo.

Las rutas validan, encolan y responden; el trabajo lo hacen :mod:`.services` y el
motor. El progreso y el Registro llegan al navegador por un WebSocket por espacio
de trabajo (``/api/workspaces/{id}/ws``), numerado para que una reconexión no pierda
ni duplique líneas.

Si existe ``frontend/dist`` (``npm run build``), se sirve en ``/`` y la aplicación
entera queda en un solo proceso y un solo puerto.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import sys
import tempfile
import threading
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import (
    BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from ... import __version__, notas_de_la_version
from ...dominio import sesion_web
from ...aplicacion.asistente.equipo import recibo_directo
from ...dominio.edicion import estado_edicion, es_edicion_producto
from ...adaptadores.identify import comprobar_ranura, identificar
from ...adaptadores.powerfactory_env import project_root
from ...adaptadores.preview import politica_pagina_generada
from ...dominio.runtime_paths import junto_a_espacios, rutas_runtime, staging_publicacion, temporal_administrado
from . import services
from .copia_datos import carpeta_recordada, estado_copia
from .jobs import CEDIDO, FINISHED, JobManager, TrabajoRechazado, carril_de
from .seguridad import AlcanceEdicion, PresupuestoIngreso, TrazaPeticion, instalar_seguridad
from .api_contract import (JobRespuesta, HealthRespuesta, EspacioRespuesta, VersionRespuesta, DiagnosticoRespuesta,
    ResumenEspacioRespuesta, EntradaAsignadaRespuesta, AutoEntradasRespuesta,
    ArchivoRespuesta, AmbitoFuenteRespuesta, ElegirPowerFactoryPeticion, EstadoPowerFactoryRespuesta,
    InstalacionesPowerFactoryRespuesta, EstadoAprendizajeRespuesta,
    CancelacionAprendizajeRespuesta, CambiarSalidaPeticion, SalidasRedRespuesta,
    AprendidoRespuesta, AprendidoPreviaRespuesta, PromoverAprendidoPeticion)
from .api_contract import FormatoPeticion, LibrosNuevosRespuesta, RevisarLibrosRespuesta    # specs 089 y 104
from .api_contract import CorreccionesMedidorRespuesta                                  # 039:RF-23
from .api_contract import (ProyeccionGenerarPeticion, ProyeccionPorAnioRespuesta,     # 030:RF-21 a RF-25
                           RecalibrarAniosPeticion, PideEncadenarPeticion)
from .api_contract import CapexVigenteRespuesta  # 042:RF-113
from .api_contract import CuadroPerdidasRespuesta  # 017:RF-156
from .api_contract import TasasDemandaRespuesta, TasasManualesPeticion  # 031:RF-40
from .api_contract import (ColabEstadoRespuesta, ColabPrepararPeticion, ColabPreviaRespuesta,  # 113
                           ColabPaqueteRespuesta, ColabTraerRespuesta, ColabPanelRespuesta, ColabFilaPeticion,
                           ColabPreviaFilaRespuesta)
from .services import UserError
from .workspace import (
    BOOL_OPTIONS, DEFAULT_OPTIONS, MAX_WORKERS, SLOTS, EspacioNoUtilizable, Workspace, WorkspaceStore, safe_filename,
)
from ...dominio.util import cuenta


LOOPBACK_HOSTS = frozenset({'127.0.0.1', 'localhost', '::1'})


def _cerrar_entrenamiento_vigilado(proceso, gemelo: bool, herramienta: str) -> None:
    """Avanza el corte de datos solo si el entrenamiento en segundo plano terminó bien."""
    from ...aplicacion.asistente import almacen

    codigo = proceso.wait()
    if codigo == 0:
        services.asistente_marcar_entrenado(gemelo)
        return
    almacen.anotar('avisos', {
        'clave': f'entrenamiento:{herramienta}',
        'nivel': 'error',
        'texto': f'{herramienta} terminó con código {codigo}; los datos nuevos quedan pendientes.',
    })


def _sin_tumbar_la_web(anotar, *args) -> None:
    """Un registro que no se puede escribir no impide abrir ni cerrar la web (081:RF-42)."""
    try:
        anotar(*args)
    except OSError as exc:
        print(f'No se pudo anotar el arranque o el cierre: {exc}', file=sys.stderr)


def _suite_viva(fila) -> bool:
    """Si vive el proceso que escribió esa fila de la suite (081:RF-41), también con su número reutilizado."""
    from ...adaptadores.pf_arnes import dueno_vivo

    return bool(fila.get('pid')) and dueno_vivo(fila)


_cola_aprendizaje_lock = threading.Lock()


#: ``0`` para el reentreno automático: la orden explícita del operador, como ``CSG_TWIN_CAPTURA=0`` para la captura.
VARIABLE_AUTOENTRENAMIENTO = 'CSG_AUTOENTRENAMIENTO'
#: 113:RF-94: ``1`` deja que el ciclo automático entrene en este equipo; sin ella, nunca (se entrena en Colab, H100).
# 113:RF-94: vive en ``dominio.runtime_paths`` para que ``services`` la lea sin importar ``app`` (ciclo, 09-12).
from ...dominio.runtime_paths import VARIABLE_ENTRENAR_EN_EQUIPO, entrenamiento_en_equipo  # noqa: E402,F401
#: Otra ruta del plan del ciclo; sin ella, el de los datos del asistente (``aprendizaje/plan.json``).
VARIABLE_PLAN_APRENDIZAJE = 'CSG_APRENDIZAJE_PLAN'


def autoentrenamiento_activo() -> bool:
    """050:RF-4; 071:RF-6 (usuario, 2026-11-13): el reentreno automático va siempre, salvo la orden de pararlo.

    Hasta entonces hacía falta ``CSG_AUTOENTRENAMIENTO=1`` para empezar, y nadie la ponía en el equipo del cliente:
    el ciclo no corría nunca. Lo que no cambia es la puerta de promover (071:RF-3, RF-4).
    """
    return os.environ.get(VARIABLE_AUTOENTRENAMIENTO, '1').strip() != '0'


def ruta_plan_aprendizaje() -> Path:
    from ...aplicacion.asistente import almacen

    ruta = os.environ.get(VARIABLE_PLAN_APRENDIZAJE, '').strip()
    return Path(ruta) if ruta else almacen.ruta('aprendizaje', 'plan.json')      # 065:RF-28


def _espacio_de_la_ultima_corrida(jobs, excluidos: frozenset[str] | set[str] = frozenset()) -> str | None:
    """050:RF-37, RF-49: el espacio del último trabajo del operador en esta sesión de la web (no los del aprendizaje
    ni los de una aceptación)."""
    for trabajo in reversed(list(jobs.list())):
        espacio = getattr(trabajo, 'workspace_id', None)
        if espacio and espacio not in excluidos and not str(trabajo.kind).startswith('aprendizaje:'):
            return espacio
    return None


def _espacios_de_aceptacion() -> set[str]:
    """050:RF-49: los espacios que anotó la aceptación de la versión (100:RF-24); sin poder leerlos, ninguno."""
    from ...aplicacion.sello_aceptacion import carpeta_aceptacion, espacios_de_aceptacion

    try:
        return espacios_de_aceptacion(carpeta_aceptacion(project_root()))
    except (OSError, ValueError):
        return set()


class _CicloCedido(Exception):
    """050:RF-48: el ciclo suelta el carril; el motivo es para el Registro."""


def etapa_vinculados(ctx, ceder: Callable[[], str | None], raiz_ap: Path) -> dict | None:
    """050:RF-58 a RF-66: la etapa del ciclo de las familias vinculadas, en su proceso aparte y cediendo como el resto.

    Anota los episodios de los agentes en 043 de MASAC y MAPPO-GAT, registra el pronóstico 089 de los espacios con
    cabecera nueva y pasa la puerta local de lo traído de Colab (``aprendizaje_continuo.py vinculados``). El corte
    avanza solo con lo que la etapa usó bien (RF-58): si falla, sus datos siguen pendientes y el ciclo común sigue.
    """
    from ...aplicacion import aprendizaje_continuo as ac
    from ...aplicacion.asistente import almacen
    from ...adaptadores.powerfactory_env import tools_dir
    from .agente_sombra import episodios_de_agentes

    # 113:RF-88: antes de mirar qué hay, lo nuevo de Drive se trae como con el clic «Traer», sin activar nada, para
    # que su puerta local corra en esta misma etapa. Con la orden de parar (071:RF-6) no se trae nada.
    try:
        traidos = services.colab_traer_automatico(ctx.log) if autoentrenamiento_activo() else []
    except OSError as exc:
        # Drive que no responde no para la etapa: lo ya traído y las demás familias siguen; la vuelta siguiente reintenta.
        ctx.log(f'No se pudo leer Drive para traer lo de Colab: {exc}')
        traidos = []
    ctx.check_cancel()
    episodios = episodios_de_agentes()
    actual = services.aprendizaje_datos_vinculados(episodios)
    corte = (almacen.leer_json('vigilancia') or {}).get('vinculados') or {}
    informe = Path(raiz_ap) / 'vinculados' / f'{ctx.job.id}.json'
    nuevos = ac.nuevos_vinculados(actual, corte)
    # 043 T13: las órdenes del asistente las usa su reentreno, no esta etapa: solas no la lanzan.
    if not any(nuevos.get(k) for k in ac.DE_LA_ETAPA_VINCULADOS):
        if traidos:
            # Solo rechazados: el informe del ciclo los dice igual, con su motivo.
            _escribir_informe_vinculados(informe, {'traidos_de_drive': _veredictos_de_traidos(traidos, [])})
        return None
    orden = [sys.executable, str(tools_dir() / 'aprendizaje_continuo.py'), 'vinculados',
             '--registro', str(almacen.ruta('model_registry')), '--episodios', str(episodios),
             '--traidos', str(services.traidos_de_colab()), '--preparados', str(services.registro_colab()),
             '--salida', str(informe)]
    rutas = services.cabeceras_de_espacios()
    for espacio in ac.espacios_con_cabecera_nueva(actual, corte):
        if espacio in rutas:
            orden += ['--cabecera', f"{espacio}={rutas[espacio]['cabecera']}"]
            if rutas[espacio].get('medidores'):
                orden += ['--medidores', f"{espacio}={rutas[espacio]['medidores']}"]
    ctx.log('Familias vinculadas del ciclo: episodios de los agentes, pronóstico de cabecera y candidatos de Colab.')
    codigo = ctx.run_process(orden, cwd=str(project_root()), ceder=ceder)
    ctx.check_cancel()
    if codigo == CEDIDO:
        raise _CicloCedido('se paró la etapa de las familias vinculadas para dejar pasar a otro')
    try:
        datos = json.loads(informe.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        datos = None
    if codigo != 0 or not isinstance(datos, dict):
        ctx.log(f'La etapa de las familias vinculadas no terminó bien (código {codigo}); sus datos siguen pendientes.')
        return None
    services.aprendizaje_marcar_vinculados(actual, datos)                 # 050:RF-58
    if traidos:
        # 113:RF-88: el informe del ciclo dice qué se trajo de Drive y el veredicto de su puerta local.
        datos['traidos_de_drive'] = _veredictos_de_traidos(traidos, datos.get('colab') or [])
        _escribir_informe_vinculados(informe, datos)
        for fila in datos['traidos_de_drive']:
            if fila['aceptado']:
                ctx.log(f"Colab {fila.get('familia')}/{fila['candidato']}: traído de Drive, veredicto de su puerta "
                        f"local {fila['veredicto']}{' (en uso)' if fila['activado'] else ''}.")
    return datos


def _veredictos_de_traidos(traidos: list[dict], puertas: list[dict]) -> list[dict]:
    """113:RF-88: cada resultado de Drive con lo que pasó: traído y el veredicto de su puerta local (``status`` en 043),
    o no traído y su motivo."""
    # Por el nombre de su carpeta: la fila de un candidato que falló en su puerta no lleva familia.
    por_candidato = {f.get('candidato'): f for f in puertas if isinstance(f, dict)}
    salida = []
    for r in traidos:
        fila = {'candidato': r['candidato'], 'aceptado': bool(r.get('aceptado'))}
        if fila['aceptado']:
            puerta = por_candidato.get(r['candidato']) or {}
            fila.update(familia=r.get('familia'), activado=bool(puerta.get('activado')),
                        veredicto=puerta.get('status') or puerta.get('estado') or 'sin examinar',
                        motivos=list(puerta.get('motivos') or ([puerta['motivo']] if puerta.get('motivo') else [])))
        else:
            fila.update(activado=False, veredicto='no traído', motivos=[str(r.get('motivo') or '')])
        salida.append(fila)
    return salida


def _escribir_informe_vinculados(ruta: Path, datos: dict) -> None:
    from ...dominio.util import write_json_atomic

    ruta.parent.mkdir(parents=True, exist_ok=True)
    write_json_atomic(ruta, datos)


def encolar_ciclo_aprendizaje(jobs: JobManager, motivos: list[str], *,
                              gpu_de_otro: Callable[[], str | None] | None = None,
                              al_ceder: Callable[[], Any] | None = None):
    """050:RF-4/8: un trabajo común por plan vivo, en el carril de fondo, que cede al operador.

    050:RF-36, RF-44 (usuario, 2026-11-27: «nada debe estar bloqueado»): sin plan, o con uno que preparó el propio
    sistema, el trabajo prepara antes el plan con los datos de hoy. Hasta entonces anotaba «Falta el plan del ciclo»
    cada minuto y no entrenaba nunca, aunque ``tools/preparar_ciclo_aprendizaje.py`` ya sabía escribirlo.

    050:RF-47 a RF-50 (28-11, 11:31): al reiniciar la web, el ciclo se encoló con la GPU en manos de la suite, quedó
    «bloqueado: GPU ocupada» y siguió ocupando el carril; la aceptación de la versión esperó detrás hasta que se
    canceló a mano. Además había elegido como espacio uno de la aceptación, el del último trabajo de la web. Ahora no
    se encola con la GPU de otro (``gpu_de_otro``), cede el carril en cuanto llega otro trabajo o la GPU la toma otro
    (y ``al_ceder`` deja que la vigilancia lo pida de nuevo), y nunca elige un espacio de la aceptación.
    """
    from ...aplicacion import aprendizaje_continuo as ac
    from ...aplicacion.asistente import almacen
    from ...aplicacion.trabajadores_ml import gpu_de_otro as _gpu_real
    from ...adaptadores.powerfactory_env import tools_dir
    # 086:RF-15: también en la edición de producto. Solo lo para la orden explícita (071:RF-6).
    if not autoentrenamiento_activo():
        return None
    gpu = gpu_de_otro or _gpu_real
    ruta = ruta_plan_aprendizaje()
    raiz_ap = almacen.ruta('aprendizaje')                                       # 065:RF-28
    en_equipo = entrenamiento_en_equipo()
    # 113:RF-94: sin entrenar aquí no hace falta plan del ciclo común: ni se prepara ni se lee.
    preparar = en_equipo and (not ruta.is_file() or ac.plan_automatico(ruta))
    plan = None
    if not en_equipo:
        excluidos = _espacios_de_aceptacion()                                           # 050:RF-49
        espacio = (_espacio_de_la_ultima_corrida(jobs, excluidos)
                   or ac.espacio_mas_reciente(services.espacios_del_asistente(), excluir=excluidos))
        if not espacio:
            return False
        kind = 'aprendizaje:colab'
    elif preparar:
        excluidos = _espacios_de_aceptacion()                                           # 050:RF-49
        espacio = (_espacio_de_la_ultima_corrida(jobs, excluidos)
                   or ac.espacio_mas_reciente(services.espacios_del_asistente(), excluir=excluidos))
        if not espacio:
            # 050:RF-8, RF-43: sin ningún espacio no hay de dónde sacar fuentes; se dice una vez y se reintenta.
            ac.registrar_bloqueo(raiz_ap, 'cola', ['Sin ningún espacio de trabajo no se puede preparar el plan del '
                                                   'ciclo: se preparará solo en cuanto haya uno.'],
                                 solo_si_cambia=True, disparadores=motivos)
            return False
        kind = 'aprendizaje:automatico'
    else:
        try:
            plan = ac.cargar_plan_ciclo(ruta)
        except (OSError, ValueError) as exc:
            # 050:RF-8, RF-43: el plan del operador no se toca; su bloqueo se anota cuando cambia, no cada minuto.
            ac.registrar_bloqueo(raiz_ap, 'cola', [str(exc)], solo_si_cambia=True, disparadores=motivos)
            return False
        ac.olvidar_bloqueo(raiz_ap, 'cola')
        espacio = plan['workspace_id']
        kind = f'aprendizaje:{plan["plan_hash"]}'

    def motivo_para_ceder(ctx) -> Callable[[], str | None]:
        """050:RF-48: por qué el ciclo debe soltar el carril ahora, o None: otro trabajo de la web sin terminar (del
        operador o de una aceptación) o la GPU en manos de otro proceso."""
        pendientes = getattr(ctx, 'pendientes', list)

        def consultar() -> str | None:
            if not en_equipo:
                # 113:RF-111: sin entrenar aquí el ciclo solo anota y examina lo de Colab (las puertas que usan la GPU
                # piden su turno y, si no lo hay, quedan pendientes: 113:RF-107); no cede al operador.
                return None
            otros = [j for j in pendientes() if not str(getattr(j, 'kind', '')).startswith('aprendizaje:')]
            if otros:
                return f'«{otros[0].title}» espera en la cola; el ciclo de aprendizaje se pedirá de nuevo después'
            quien = gpu()
            if quien:
                return f'la GPU la tiene {quien}; el ciclo de aprendizaje se pedirá de nuevo cuando la suelte'
            return None
        return consultar

    def ejecutar(ctx):
        # 067:RF-41: sin plan ni clic, pero con su recibo; sigue encendido por defecto (071:RF-6).
        with recibo_directo('reentreno_automatico', responsable='vigilancia', decision='automatico_por_defecto',
                            espacio=espacio,
                            entradas={'motivos': list(motivos), 'plan_hash': plan['plan_hash'] if plan else None,
                                      'plan_automatico': preparar}) as evidencia:
            try:
                evidencia['salida'] = ciclo(ctx)
            except _CicloCedido as exc:
                # 050:RF-50: ni fallido ni hecho: los datos siguen sin usar y la vigilancia lo pide otra vez.
                ctx.log(f'El ciclo de aprendizaje cede el carril: {exc}.')
                if al_ceder is not None:
                    al_ceder()
                evidencia['salida'] = {'estado': 'cedido', 'motivo': str(exc)}
        return evidencia['salida']

    def preparar_plan(ctx) -> dict:
        """050:RF-36 a RF-41: el plan en una carpeta nueva; lo omitido y lo que falta, anotados una vez (RF-43)."""
        nombre = f'{datetime.now():%Y%m%dT%H%M%S%f}-{ctx.job.id}'
        carpeta = raiz_ap / 'preparaciones' / nombre
        informe = carpeta.parent / f'{nombre}.informe.json'
        ctx.log('Preparando el plan del ciclo de aprendizaje con los datos de hoy.')
        codigo = ctx.run_process([sys.executable, str(tools_dir() / 'preparar_ciclo_aprendizaje.py'),
            '--automatico', '--almacen', str(almacen.raiz()), '--salida', str(carpeta),
            '--plan-salida', str(ruta), '--informe', str(informe), '--workspace-id', str(espacio)],
            cwd=str(project_root()), ceder=motivo_para_ceder(ctx))
        ctx.check_cancel()
        if codigo == CEDIDO:
            raise _CicloCedido('se paró la preparación del plan para dejar pasar a otro')
        try:
            datos = json.loads(informe.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            datos = {}
        omitidas = datos.get('omitidas') or {}
        if omitidas:
            # 050:RF-41: una familia sin datos no para a las demás; se dice qué le falta.
            ac.registrar_bloqueo(raiz_ap, 'omision', [f'{f}: {"; ".join(map(str, m))}' for f, m in sorted(omitidas.items())],
                                 solo_si_cambia=True, familias_omitidas=sorted(omitidas))
        else:
            ac.olvidar_bloqueo(raiz_ap, 'omision')
        if codigo != 0:
            faltan = list(datos.get('faltan') or [f'la preparación del plan terminó con código {codigo}'])
            ac.registrar_bloqueo(raiz_ap, 'cola', faltan, solo_si_cambia=True, disparadores=motivos)
            raise ValueError('No se pudo preparar el plan del ciclo: ' + '; '.join(faltan))
        ac.olvidar_bloqueo(raiz_ap, 'cola')
        for familia, motivos_familia in sorted(omitidas.items()):
            ctx.log(f'{familia} queda fuera de este ciclo: {"; ".join(map(str, motivos_familia))}')
        return ac.cargar_plan_ciclo(ruta)

    def ciclo(ctx):
        ctx.check_cancel()
        ceder = motivo_para_ceder(ctx)
        if (motivo := ceder()) is not None:         # 050:RF-48: lo que llegó mientras esperaba en la cola
            raise _CicloCedido(motivo)
        if not entrenamiento_en_equipo():
            # 050:RF-70: el dataset v2 al día con sus fuentes; entrenando aquí, el plan automático ya construye uno nuevo.
            services.regenerar_dataset_v2(ctx, ceder=ceder)
            # 113:RF-94, RF-95: sin entrenar aquí; qué conviene reentrenar en Colab y por qué, y lo que vuelve de allí.
            decisiones = services.anotar_recomendaciones_de_reentreno()
            for d in decisiones:
                ctx.log(f"{d['familia']}: {d['motivo']}.")
            datos = etapa_vinculados(ctx, ceder, raiz_ap)
            return {'estado': 'sin_entrenar_en_el_equipo', 'recomendaciones': decisiones, 'vinculados': datos}
        # 050:RF-59 a RF-66: después del ciclo común, también si se bloqueó: los agentes, el pronóstico y lo traído de
        # Colab no dependen de que las siete familias tengan plan. Un ciclo que cede o se cancela no la corre.
        try:
            resultado = comun(ctx, ceder)
        except ValueError:
            etapa_vinculados(ctx, ceder, raiz_ap)
            raise
        etapa_vinculados(ctx, ceder, raiz_ap)
        return resultado

    def comun(ctx, ceder):
        actual = preparar_plan(ctx) if preparar else plan
        if (motivo := ceder()) is not None:
            raise _CicloCedido(motivo)
        cancelacion = Path(actual['raiz']) / 'solicitudes' / ctx.job.id / 'cancelar'
        ctx.log('Ciclo conjunto de aprendizaje: ' + '; '.join(motivos))
        codigo = ctx.run_process([sys.executable, str(tools_dir() / 'aprendizaje_continuo.py'),
            'plan', '--archivo', str(Path(ruta).resolve()), '--plan-hash', actual['plan_hash'],
            '--cancelar-archivo', str(cancelacion)], cwd=str(project_root()),
            cancel_file=cancelacion, ceder=ceder)
        ctx.check_cancel()
        if codigo == CEDIDO:
            raise _CicloCedido('se paró el entrenamiento para dejar pasar a otro; se retoma desde su última etapa')
        if codigo == ac.CICLO_EVALUADO:
            # 050:RF-55: evaluó sus datos y ningún modelo pasó sus puertas; se dan por usados para que el siguiente
            # ciclo espere a datos nuevos suficientes (026:RF-23). Antes, las mismas 45 órdenes lo relanzaban en cada
            # vuelta de la vigilancia y en cada reinicio de la web (04-12), con el mismo resultado.
            services.asistente_marcar_entrenado(True)
            services.asistente_marcar_entrenado(False)
            ctx.log('El ciclo evaluó sus datos y no promovió ningún modelo; el siguiente esperará a datos nuevos.')
            return ac.estado_aprendizaje(actual['raiz'])
        if codigo != 0:
            raise ValueError(f'Ciclo conjunto bloqueado o fallido (código {codigo}); revise sus fases y motivos.')
        # 050:RF-46: los datos que lo dispararon ya se usaron; si no, la vigilancia lo pediría otra vez con ellos.
        services.asistente_marcar_entrenado(True)
        services.asistente_marcar_entrenado(False)
        return ac.estado_aprendizaje(actual['raiz'])
    with _cola_aprendizaje_lock:
        trabajos = jobs.list()
        for trabajo in trabajos:
            if trabajo.status not in FINISHED and (trabajo.kind == kind or (
                    preparar and str(trabajo.kind).startswith('aprendizaje:'))):
                return trabajo
        if en_equipo and any(j.status not in FINISHED and not j.kind.startswith('aprendizaje:') for j in trabajos):
            # El carril engine no protege al operador que ya trabaja en PowerFactory.
            # False permite que vigilancia vuelva a solicitarlo cuando se libere.
            return False
        quien = gpu() if en_equipo else None
        if quien:
            # 050:RF-47: encolado, esperaría a la GPU con el carril tomado; se anota una vez y se pide más tarde.
            ac.registrar_bloqueo(raiz_ap, 'gpu', [f'La GPU la tiene {quien}: el ciclo de aprendizaje se encolará '
                                                  'cuando la suelte.'], solo_si_cambia=True, disparadores=motivos)
            return False
        ac.olvidar_bloqueo(raiz_ap, 'gpu')
        # 050:RF-54: su carril propio; ninguna orden del conversor espera ni se rechaza por un ciclo en curso.
        return jobs.submit(espacio, kind, 'Ciclo conjunto de aprendizaje', ejecutar)


def contar_vinculados_web() -> dict[str, int]:
    """050:RF-56: lo nuevo de los agentes de obras, la cabecera y lo de Colab, con la orden de parar (071:RF-6).

    113:RF-88 (usuario, 2026-12-05: «de forma automática sin que participes»): también cuenta lo que hay en Drive sin
    traer. Hasta entonces solo contaba lo ya traído, y eso solo llegaba si alguien pulsaba «Traer»: el resultado de
    Colab esperaba en Drive y el ciclo no lo veía. Se pregunta en cada vuelta de la vigilancia (cada minuto) y es
    barato: dos listas de carpetas, sin abrir artefactos; traer de verdad lo hace la etapa del ciclo."""
    from . import agente_sombra

    if not autoentrenamiento_activo():
        return {}
    nuevos = dict(services.aprendizaje_nuevos_vinculados(agente_sombra.episodios_de_agentes()))
    nuevos['colab'] = int(nuevos.get('colab') or 0) + services.colab_por_traer()
    return nuevos


def arrancar_vigilancia(jobs: JobManager):
    """La vigilancia del asistente mientras la web está abierta (026:RF-22 a RF-25)."""
    from ...aplicacion.asistente.vigilancia import Vigilante

    def reintentar(job_id: str) -> None:
        j = jobs.get(job_id)
        if j is None:
            return
        try:
            jobs.submit(j.workspace_id, j.kind, f'{j.title} (reintento)', j.fn, lane=j.lane, digsilent=j.usa_digsilent)
        except TrabajoRechazado:
            # 086:RF-86: con la copia de los datos en marcha no entra; se olvida el aviso para reintentarlo después.
            v.reintentados.discard(job_id)
            v.vistos.discard(f'fallo:{job_id}')

    v = Vigilante(listar_trabajos=lambda: [j.public() for j in jobs.list()], reintentar=reintentar,
                  entrenar_gemelo=lambda: None, entrenar_asistente=lambda: None,
                  # 071:RF-6: ve los datos nuevos salvo la orden de parar; se pregunta en cada vuelta, para que
                  # la orden valga sin reiniciar la web.
                  contar_nuevos=lambda: services.asistente_nuevos() if autoentrenamiento_activo() else (0, 0),
                  # 050:RF-56, 113:RF-88: los agentes de obras, la cabecera y lo de Colab (traído o aún en Drive),
                  # con la misma orden de parar.
                  contar_vinculados=contar_vinculados_web,
                  repo=project_root(), proceso_vivo=_suite_viva,
                  ciclo=lambda motivos: encolar_ciclo_aprendizaje(jobs, motivos, al_ceder=olvidar_avisos_del_ciclo))

    def olvidar_avisos_del_ciclo() -> None:
        # 050:RF-50: un ciclo que cedió el carril no gastó sus avisos; la vuelta siguiente lo pide otra vez.
        v.vistos.difference_update({k for k in list(v.vistos)
                                    if k.startswith(('gemelo:', 'asistente:', 'agentes:', 'cabecera:', 'colab:'))})
    v.arrancar()
    return v


def ruta_por_anio(nombre_subido: str) -> tuple[str | None, str]:
    """025:RF-85: de la ruta relativa con que llega un libro de una carpeta subida («Cabecera/2025/ene.xlsx»), su año
    (la última carpeta de cuatro cifras) y su ruta desde ese año, con cada parte saneada; sin año, solo el nombre.
    Nunca sale de la carpeta: «..» y las partes vacías se descartan."""
    partes = [x for x in re.split(r'[\\/]+', nombre_subido or '') if x not in ('', '.', '..')]
    if not partes:
        return None, safe_filename('')
    nombre = safe_filename(partes[-1])
    carpetas = partes[:-1]
    for i in range(len(carpetas) - 1, -1, -1):
        if re.fullmatch(r'\d{4}', carpetas[i]):
            return carpetas[i], '/'.join([carpetas[i], *(safe_filename(x) for x in carpetas[i + 1:]), nombre])
    return None, nombre


def _server_paths_allowed(host: str | None) -> bool:
    """Si se puede indicar una ruta del disco del servidor en lugar de subir el fichero.

    Útil en local —la base .mdb pesa cientos de MB y ya está en el disco—, peligroso
    si el servidor se expone en red: cualquiera leería cualquier fichero. Antes lo
    decidía solo la variable ``CSG_WEB_SERVER_PATHS``, que valía ``1`` por defecto y
    que el lanzador ponía a ``0`` con ``setdefault``: con la variable ya a ``1``, o
    arrancando con ``uvicorn --host 0.0.0.0`` sin el lanzador, quedaban abiertas a la
    red (spec 001, RF-15). Ahora manda la interfaz de escucha, y si no se conoce, se
    cierran. La variable solo puede apagarlas en local, nunca abrirlas fuera.
    """
    if (host or '').strip().lower() not in LOOPBACK_HOSTS:
        return False
    return os.environ.get('CSG_WEB_SERVER_PATHS', '1').strip() not in ('0', 'false', 'no', '')


# Cabecera con la que el lanzador pide cerrar el servidor. Una cabecera propia obliga al
# navegador a una consulta CORS previa, que solo pasan los orígenes de desarrollo: una
# página cualquiera no puede cerrar el Conversor con un formulario.
CABECERA_LANZADOR = 'X-CSG-Lanzador'
#: Lo que el lanzador dice para el registro de cierres (081:RF-42).
CABECERA_MOTIVO = 'X-CSG-Motivo'
#: Quien lo cerró, si lo pidió alguien; si no, el servidor se cerró por señal o Ctrl+C.
_motivo_cierre: list[str] = []

_cierre: list = []


def al_pedir_cierre(fn) -> None:
    """Registra cómo se cierra este proceso; lo pone el lanzador, que tiene el servidor."""
    _cierre[:] = [fn]


def frontend_dist() -> Path:
    env = os.environ.get('CSG_WEB_FRONTEND', '').strip()
    return Path(env) if env else project_root() / 'frontend' / 'dist'


# ---------------------------------------------------------------------------
# Modelos de petición
# ---------------------------------------------------------------------------


class DispositivosProteccionIn(BaseModel):
    """049:RF-2: los dispositivos confirmados desde sus ficheros de ajustes; cada uno se valida al guardar."""
    project: str
    dispositivos: list[dict] = Field(max_length=500)


class DescartarNoDisponibleIn(BaseModel):
    campo: str
    clave: str


class OptionsIn(BaseModel):
    input_mode: Literal['txt', 'mdb', 'vnr'] | None = None
    empresa_espacio: str | None = None                                          # 081:RF-51
    source_crs: str | None = None
    target_crs: str | None = None
    include_geography: bool | None = None
    strict: bool | None = None
    write_preview: bool | None = None
    export_xlsx: bool | None = None
    export_tsv: bool | None = None
    workers: int | None = Field(None, ge=0, le=MAX_WORKERS)
    hoja: Literal['A0', 'A1', 'A2', 'A3', 'A4'] | None = None
    # 072:RF-45: lo elegido en el paso 1 de cualquiera de las cuatro pestañas de DIgSILENT vale para las demás.
    pf_proyecto_elegido: str | None = Field(None, max_length=1000)
    pf_alimentadores_elegidos: list[str] | None = Field(None, max_length=5000)


class ServerPathIn(BaseModel):
    path: str


class PideFuenteIn(BaseModel):
    """072:RF-24: referencia a JSON custodiado, sin rutas arbitrarias."""
    ruta: str
    sha256: str = Field(pattern='^[0-9a-f]{64}$')


class PideCortoIn(BaseModel):
    caso: str
    escenario: str
    anio: int = Field(ge=4, strict=True)
    anio_base: int = Field(ge=1, strict=True)
    variaciones: list[str]
    evidencia: PideFuenteIn


class PideObraAnualIn(BaseModel):
    anio: int = Field(ge=5, strict=True)
    variacion: str


class PideAnualIn(BaseModel):
    estudio_id: str = Field(pattern='^[A-Za-z0-9][A-Za-z0-9_.-]{0,79}$')
    anio_fin: int = Field(ge=5, strict=True)
    corto_plazo: PideCortoIn
    proyeccion_anual: PideFuenteIn
    obras_por_anio: list[PideObraAnualIn] = Field(default_factory=list)


#: 072:RF-1, RF-36: el año de presentación del estudio, con un solo rango en «Planificar», en los tipos de análisis y en
#: la web, que lo lee de ``/api/planeamiento/tipos`` y no lo copia. Son límites de cordura de un año de calendario, no
#: años del estudio: estos salen del año que escribe el operador o del perfil (072:RF-1). El año de los casos
#: (``anio_casos``, 025:RF-41) es otro concepto, el de «Sin/Con proyecto <año>», y conserva su propio rango.
ANIO_PRESENTACION_MIN, ANIO_PRESENTACION_MAX = 2000, 2100


class PideIn(BaseModel):
    """072:RF-18: ambos flujos PIDE por el mismo endpoint, histórico por defecto."""
    project: str
    feeders: list[str] = Field(default_factory=list)
    modo: Literal['historico', 'anual'] = 'historico'
    anual: PideAnualIn | None = None
    capex: str | None = None
    implementar: bool = True
    # 072:RF-18: el mismo rango que la pantalla; un parámetro inválido es 422 (convención del auditor, 2026-11-14).
    anio_presentacion: int | None = Field(None, ge=ANIO_PRESENTACION_MIN, le=ANIO_PRESENTACION_MAX)
    formato_01: str | None = None
    # 072:RF-29, RF-34: el tipo de análisis elegido en la web; sin él, los dos entregables, como siempre.
    plazo: Literal['pide', 'largo_plazo'] | None = None
    # 025:RF-67, RF-77 (H4): el tipo de cambio del operador, el mismo campo y los mismos límites que la escalera.
    tipo_cambio: float | None = Field(None, gt=0, le=100_000)


class PideFuentesRespuesta(BaseModel):
    corto_plazo: PideCortoIn
    proyeccion_anual: PideFuenteIn
    fuentes: dict[str, Any]


# Libros de la demanda medida (spec 004, RF-39).
DemandaTipo = Literal['medidores', 'cabecera', 'suministros', 'clientes', 'estructura']


class DemandaMedidorIn(BaseModel):
    alimentador: str = ''
    medidor: str


class DemandaMedidoresIn(BaseModel):
    medidores: list[DemandaMedidorIn] = Field(default_factory=list)
    # 091:RF-14: para qué proyecto se busca; el plan no acepta la máxima de otro.
    project: str | None = None
    # Spec 013, RF-11: la máxima del mes elegido (AAAA-MM); 025:RF-7, la del año (AAAA);
    # vacío, la de todo el registro (solo sin carpetas de año, 025:RF-9).
    periodo: str | None = Field(None, pattern=r'^\d{4}(-(0[1-9]|1[0-2]))?$')
    # Spec 021, RF-50: en vez de la máxima, el registro de esta fecha y hora para todos.
    instante: datetime | None = None
    # Spec 022, RF-39 a RF-41: la máxima de cada barra de SET y sus alimentadores en esa fecha.
    por_barra: bool = False
    # 022:RF-88: las centrales (CT…) conectadas en un tramo de su alimentador, no en la barra:
    # {medidor: alimentador}.
    centrales_tramo: dict[str, str] = Field(default_factory=dict)
    # 086:RF-122: la SET de cada central que eligió el operador: {medidor: código de SET de la estructura}.
    centrales_set: dict[str, str] = Field(default_factory=dict)
    # 028:RF-28: proyecto de alimentadores: su único instante de mayor demanda conjunta, con los
    # medidores de sus centrales: {alimentador: {generacion, llegada, salida}}.
    coincidente: bool = False
    centrales: dict[str, dict[str, str]] = Field(default_factory=dict)
    # 028:RF-31: análisis de sistema eléctrico: el instante común de sus barras de 60 kV (con por_barra).
    sistema_60kv: bool = False
    # 022:RF-116: medidor → lo que su red de hoy da a su placa (kW); su máxima propia, tras su último registro por encima.
    topes: dict[str, float] = Field(default_factory=dict)


class DemandaClientesIn(BaseModel):
    """Alimentadores de la máxima buscada: el cruce se queda con sus clientes (RF-43)."""

    alimentadores: list[str] = Field(default_factory=list)
    # Spec 013, RF-12: con una carpeta de libros mensuales, el mes que eligió el operador; 091:RF-19: o el año entero,
    # y cada alimentador se cruza con el libro del mes de su máxima («Todo 2026» daba 422 el 26-11).
    periodo: str | None = Field(default=None, pattern=r'^\d{4}(-(0[1-9]|1[0-2]))?$')
    # 035:RF-1: la máxima buscada de cada alimentador (fecha, kw, kvar, fp): sus clientes
    # con el registro de ese instante y lo que el ajuste escribirá.
    maximas: dict[str, dict[str, Any]] = Field(default_factory=dict)
    # 039:RF-1: las fijas coincidentes con la cabecera (por defecto) o su máximo del mes.
    criterio: Literal['coincidente', 'maximo_mes'] = 'coincidente'
    # 039:RF-7: el criterio de los alimentadores marcados en el desplegable; los demás, ``criterio``.
    criterio_por_alimentador: dict[str, Literal['coincidente', 'maximo_mes']] = Field(default_factory=dict)
    # 039:RF-12, RF-16: los clientes «a su máxima»; sin el campo, los guardados en el espacio.
    a_su_maxima: list[str] | None = Field(default=None, max_length=20000)


class ASuMaximaIn(BaseModel):
    """039:RF-13, RF-15: los códigos de los clientes fijos que van a su máxima del mes."""

    codigos: list[str] = Field(default_factory=list, max_length=20000)


class CorreccionCabeceraIn(BaseModel):
    """039:RF-26: la corrección del operador de un medidor de cabecera (factor y valor absoluto de P, Q y S)."""

    medidor: str = Field(min_length=1, max_length=64)
    factor: float = Field(gt=0, le=100)
    absoluto: bool = False
    desde: str = Field(default='', pattern=r'^(\d{4}-(0[1-9]|1[0-2]))?$')
    motivo: str = Field(default='', max_length=500)


class CorreccionMedidorIn(BaseModel):
    """039:RF-23: la corrección fechada del factor del medidor de un cliente (004:RF-111: ``factor_propuesto``)."""

    codigo: str = Field(min_length=1, max_length=64)
    factor: float = Field(gt=0, le=100)
    desde: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    motivo: str = Field(default='', max_length=500)


class CompararFijasIn(BaseModel):
    """039:RF-5: los alimentadores de la máxima buscada y el proyecto de su última calibración."""

    project: str = ''
    alimentadores: list[str] = Field(default_factory=list, max_length=2000)
    periodo: str | None = Field(default=None, pattern=r'^\d{4}(-(0[1-9]|1[0-2]))?$')                # 091:RF-19
    maximas: dict[str, dict[str, Any]] = Field(default_factory=dict)


class TransformadoresIn(BaseModel):
    """020:RF-13: las SED marcadas de un alimentador del ajuste; 022:RF-62, las de varios
    a la vez (``por_alimentador``), con una sola recalibración del proyecto."""

    feeder: str = ''
    sed: list[str] = Field(default_factory=list, max_length=2000)
    por_alimentador: dict[str, list[str]] = Field(default_factory=dict)


class CentralIn(BaseModel):
    """Central térmica en el troncal de un alimentador (spec 021, RF-25)."""

    generacion: str = Field(min_length=1)
    llegada: str = Field(min_length=1)
    salida: str = Field(min_length=1)
    nodo: str = ''


class AjusteIn(BaseModel):
    """Ajuste a la máxima de cabecera (spec 006): el trabajo de la máxima que se ve."""

    project: str
    job_id: str
    medidor: str = ''
    # Spec 008, RF-12: un medidor por alimentador, en el orden de ajuste. Vacío: el de
    # ``medidor`` o, si cada alimentador de la máxima tiene uno, todos.
    medidores: list[str] = Field(default_factory=list, max_length=2000)
    # Spec 006, RF-26: Nis de los clientes importantes desmarcados en la tabla del cruce.
    desconectados: list[str] = Field(default_factory=list, max_length=20000)
    # 1 % por defecto; entre 0,1 % y 10 % (requisitos no funcionales de la spec 006).
    tolerancia: float = Field(0.01, ge=0.001, le=0.10)
    # Spec 021: la central de cada alimentador que la tiene, declarada en 2.2.
    centrales: dict[str, CentralIn] = Field(default_factory=dict)
    # Spec 021, RF-61: consigna de tensión de la fuente, en pu; vacío, la que tenga.
    tension_fuente_pu: float | None = Field(None, ge=0.9, le=1.1)
    # 021:RF-79, RF-80: la de cada alimentador cuyo campo tocó el operador en 2.4 (``None``, lo borró); los
    # que no están, ``tension_fuente_pu`` si se da o la medida de cada uno.
    tensiones_fuente: dict[str, Annotated[float, Field(ge=0.9, le=1.1)] | None] | None = Field(None, max_length=2000)
    # Spec 021, RF-64: poner los bancos que falten para el kVAR medido y recalibrar.
    completar_bancos: bool = False
    # 083:RF-31: las fijas sobre su transformador con ficha propuesta se cambian en la misma pasada.
    transformadores_automaticos: bool = False
    # 101:RF-16: partir de los transformadores del archivo, sin los que cambió una calibración anterior.
    transformadores_del_archivo: bool = False
    #: 028:RF-47: recalibrar también los que ya están calibrados con la misma medida.
    recalibrar_todo: bool = False
    #: 022:RF-135: los que la actualización por diferencias movió en sus SED: se recalibran aunque su huella esté al día.
    recalibrar_por_la_red: list[str] = Field(default_factory=list, max_length=2000)
    # 039:RF-1: el mismo criterio de las fijas que se eligió en la tabla cruzada.
    criterio_fijas: Literal['coincidente', 'maximo_mes'] = 'coincidente'
    # 039:RF-8: el de cada alimentador marcado en la tabla cruzada.
    criterio_por_alimentador: dict[str, Literal['coincidente', 'maximo_mes']] = Field(default_factory=dict)
    # 039:RF-16: los clientes «a su máxima»; sin el campo, los guardados en el espacio.
    a_su_maxima: list[str] | None = Field(default=None, max_length=20000)
    #: 004:RF-127: la tasa de crecimiento sobre la medición (0,07 = 7 %): la máxima de cabecera crece antes de calibrar;
    #: las fijas no, son fijas y constantes (usuario, 2026-12-11).
    crecimiento: float | None = Field(default=None, ge=0.0, le=1.0)
    #: 015:RF-79: recalibrar un proyecto que ya existe en DIgSILENT: solo demandas, sin verificar su «Caso base» contra
    #: el DGS de la última conversión del espacio.
    proyecto_existente: bool = False


class VerificarIn(BaseModel):
    """Verificación de la convergencia (spec 008): el proyecto y los alimentadores a medir."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)


class DemandaExcelIn(BaseModel):
    """Lo que el operador ve en pantalla: el Excel no se arma con estado guardado (RF-38)."""

    cabecera: list[dict[str, Any]] = Field(default_factory=list)
    clientes: list[dict[str, Any]] = Field(default_factory=list)
    no_cruzados: list[dict[str, Any]] = Field(default_factory=list)


class BibliotecasIn(BaseModel):
    """Lectura de alimentadores y tipos para el formulario de obras (spec 011, RF-88 a RF-94)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    otro_proyecto: str = ''
    clases: list[str] = Field(default_factory=list)


class ConcordanciaIn(BaseModel):
    """082:RF-137: los alimentadores donde medir y cuántas variantes del oráculo vigente hacen falta."""

    project: str = Field(min_length=1)
    feeders: list[str] = Field(min_length=1, max_length=2000)
    objetivo: int = Field(default=200, ge=1, le=5000)
    anio_casos: int | None = Field(default=None, ge=2000, le=2100)


class ObrasIn(BaseModel):
    """Obras guardadas que se simulan o aplican; sin ``ids``, todas (spec 011)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    ids: list[str] = Field(default_factory=list)
    otro_proyecto: str = ''
    # Spec 025, RF-41: las obras de los casos de ese año («Sin/Con proyecto 2025»).
    anio_casos: int | None = Field(None, ge=1900, le=2200)
    # Spec 025, RF-67: el tipo de cambio de los precios de pérdidas a la moneda del costo,
    # que escribe el operador; no sale del perfil.
    tipo_cambio: float | None = Field(None, gt=0, le=100_000)
    # Spec 025, RF-53: el libro CAPEX de la empresa, por su ruta en este equipo.
    capex: str = Field('', max_length=1000)
    rehacer_obras: bool = False                  # 042:RF-60
    # 042:RF-154: la escalera sigue desde las obras que ya hay, sin rehacerlas ni quitarlas (Nasca, 2026-12-07: NA205).
    desde_sus_obras: bool = False
    # 087:RF-73: solo la confirmación conjunta, con las obras aprobadas activas y sus rondas (Nasca, 2026-12-03).
    solo_conjunto: bool = False
    # 042:RF-192: el camino del proyecto nuevo (convertido desde cero); sin él, el del existente o la actualización.
    flujo_nuevo: bool = False
    # Spec 052, RF-19: el nombre de la SET nueva (p. ej. «SET <sitio>»).
    set_nueva_nombre: str = Field('', max_length=40)
    # Sin escalera: todas las cargas nuevas a la SET nueva (usuario, 2026-11-01).
    directo_set_nueva: bool = False
    # 042:RF-17: el operador pide la escalera aunque las cargas pasen del umbral del perfil.
    escalera_primero: bool = False
    # 063:RF-23: la evaluación de la conexión de estas cargas nuevas (por su nombre); sin ellas, todas.
    cargas: list[str] = Field(default_factory=list, max_length=500)
    # Spec 042, RF-6: cuántos alimentadores nuevos puede tener la SET nueva.
    alimentadores_nuevos: int = Field(4, ge=1, le=20)


class ObraAparteIn(BaseModel):
    """042:RF-114: la obra de «Obra aparte» que se aplica, por su alimentador y el nombre de su variante."""

    project: str = Field(min_length=1)
    feeder: str = Field(min_length=1, max_length=200)
    nombre: str = Field(min_length=1, max_length=4000)


class RetirarObrasIn(BaseModel):
    """042:RF-61: las variaciones de obra que el operador retira de «Con proyecto», por su nombre exacto."""

    project: str = Field(min_length=1)
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    variaciones: list[str] = Field(default_factory=list, max_length=500)


class ResumenCasoIn(BaseModel):
    """017:RF-144: el caso del que se pide el resumen ejecutivo."""

    project: str = Field(min_length=1)
    caso: Literal['sistema', 'sin_proyecto', 'cargas_nuevas', 'con_proyecto'] = 'sistema'   # 017:RF-149


class SetNuevaOperacionIn(BaseModel):
    """063:RF-36 a RF-38: diagnosticar o reforzar una SET existente, sin recrearla."""

    project: str = Field(min_length=1)
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    accion: Literal['diagnostico', 'evaluar', 'aplicar'] = 'diagnostico'
    cambios: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)
    desactivar_variaciones: list[str] = Field(default_factory=list, max_length=1000)
    sincronizar_cargas: bool = False
    conciliar_fases: bool = False
    verificar_flujos: bool = False
    salidas: list[dict[str, Any]] = Field(default_factory=list, max_length=1000)
    ajustes_flujo: dict[str, int] = Field(default_factory=dict)
    limites: dict[str, float] = Field(default_factory=dict)
    limite_s: float = Field(1200, ge=30, le=86400)
    reabrir: bool = True


class EstudiosIn(BaseModel):
    """Plan de los estudios sobre la base del último ajuste aplicado (spec 011, RF-12, RF-25)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    estudios: list[str] = Field(default_factory=list)
    ajuste_job_id: str | None = None
    limites: dict[str, float] = Field(default_factory=dict)
    # RF-39: límite por estudio y caso, entre 10 s y un día.
    limite_s: float | None = Field(None, ge=10, le=86400)
    # Spec 012: objetivo y máximos de reconectadores (RF-37), crecimiento conjunto (RF-45) y
    # contingencias de las curvas PV (RF-53).
    opciones: dict[str, Any] = Field(default_factory=dict)
    # 011:RF-130: los casos de DIgSILENT que se estudian, por su nombre; sin ninguno, los del conversor.
    casos: list[str] = Field(default_factory=list, max_length=500)


class DatosEmpresaAplicarIn(BaseModel):
    """Escribir el libro de la empresa en el proyecto (spec 012, RF-21)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)


class ProteccionesCapacidadesIn(BaseModel):
    """Inventario de la versión conectada para las protecciones (spec 049, RF-1)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    #: Ejecutar ``ComShc`` para saber si la licencia lo cubre (049:RF-1).
    ejecutar_ordenes: bool = False


class FallaIn(BaseModel):
    """Una falla del estudio de protecciones (049:RF-4): barra, tipo, fase e impedancia."""

    id: str = Field(min_length=1, max_length=120)
    tipo: Literal['trifasica', 'bifasica', 'monofasica', 'bifasica_tierra']
    ubicacion: str = Field(min_length=1, max_length=200)
    fase: Literal['a', 'b', 'c'] | None = None
    r_ohm: float = Field(ge=0)
    x_ohm: float = Field(ge=0)
    escenario: str | None = None
    protegen: list[str] = Field(default_factory=list, max_length=500)


class ProteccionesFallasIn(BaseModel):
    """Las fallas del estudio de protecciones en un caso (spec 049, RF-4 a RF-8)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2000)
    caso: str = Field(min_length=1)
    periodo: str = Field(pattern=r'^\d{4}-\d{2}$')
    fallas: list[FallaIn] = Field(min_length=1, max_length=2000)


class InformeEstudioIn(BaseModel):
    """Formulario del informe de estudio (spec 017): todo dato del cliente y del encabezado
    sale de aquí; del modelo de la empresa solo se toma la forma."""

    alimentador: str
    # Los flujos de 4.2 de ese proyecto: un espacio puede haber estudiado otro antes.
    project: str = ''
    fecha: str | None = None
    lugar: str = ''
    numero: str = ''
    asunto: str = ''
    destinatario: str = ''
    antecedentes: list[str] = Field(default_factory=list, max_length=200)
    descripcion: list[str] = Field(default_factory=list, max_length=200)
    limites: dict[str, float] = Field(default_factory=dict)
    # 086:RF-35: las bandas de coloreado que el perfil no da.
    bandas: dict[Literal['tension', 'cargabilidad'], list[float]] = Field(default_factory=dict)
    anio: int | None = None
    imagenes: dict[str, dict[str, str | None]] = Field(default_factory=dict)


class SolicitudIn(BaseModel):
    """Datos de la solicitud de la carga nueva (017:RF-51); el servidor los valida antes de
    empezar (RF-96), para no escribir un Word con antecedentes en blanco."""

    cliente: str = Field(min_length=1)
    ubicacion: str = Field(min_length=1)
    tipo_solicitud: str = Field(min_length=1)
    potencia_kw: float = Field(gt=0)
    fecha_solicitud: date
    set_nombre: str = Field(min_length=1)
    tension_kv: float = Field(gt=0)
    transformador: str = ''
    expediente: str = ''
    en_concesion: bool | None = None
    #: 063:RF-14, RF-15, RF-18: potencia previa de una ampliación, código interno de la
    #: ficha y NIS. El Word ya los escribía, pero la web no los recibía.
    potencia_actual_kw: float | None = Field(None, ge=0)
    codigo_ficha: str = ''
    nis: str = ''


class PuntoFichaIn(BaseModel):
    """063:RF-17: datos del punto de diseño que da la ficha; no son resultados del flujo."""

    pcc_mva: float | None = Field(None, gt=0)
    utm_x: float | None = None
    utm_y: float | None = None


class PerdidasReconocidasIn(BaseModel):
    """Lo que daría el libro de pérdidas de la empresa (RF-62), escrito a mano."""

    sistema_electrico: str = ''
    codigo_sistema: str = ''
    reconocido_kw_pct: float | None = Field(None, ge=0, le=100)
    reconocido_kwh_pct: float | None = Field(None, ge=0, le=100)
    precio_compra: float | None = Field(None, ge=0)


class TransformadorSetIn(BaseModel):
    """Cargabilidad del devanado de la SET (RF-66), leída por el operador en el proyecto
    de transmisión mientras el guion no la obtiene solo (T10 de la spec 017)."""

    kv: float | None = Field(None, gt=0)
    sin_pct: float | None = Field(None, ge=0)
    con_pct: float | None = Field(None, ge=0)
    caso: str = ''


class TransformadorListarIn(BaseModel):
    """Proyecto de transmisión; vacío, el del perfil de empresa (017:RF-95)."""

    transmision: str = ''


class TransformadorCalcularIn(BaseModel):
    """Carga de la barra de la SET en el proyecto de transmisión y su caso (017:RF-65b)."""

    project: str = Field(min_length=1)
    alimentador: str = Field(min_length=1)
    carga: str = Field(min_length=1)
    caso: str = ''
    transmision: str = ''


class InformeFormularioIn(BaseModel):
    """Lo escrito en un formulario de 4.4, para no perderlo al recargar (017:RF-82)."""

    project: str = Field(min_length=1)
    tipo: Literal['estudio', 'factibilidad']
    datos: dict[str, Any] = Field(default_factory=dict)


class InformeRepetirIn(BaseModel):
    """017:RF-159: el plan que un informe guardó junto a su Word (``<informe>.plan.json``)."""

    plan: str = Field(min_length=1, max_length=400)


class InformeFactibilidadIn(BaseModel):
    """Formulario del informe de factibilidad y punto de diseño (spec 017, RF-47 a RF-72)."""

    project: str = Field(min_length=1)
    alimentador: str = Field(min_length=1)
    sed: str = Field(min_length=1)
    fecha: str | None = None
    lugar: str = ''
    numero: str = ''
    asunto: str = ''
    destinatario: str = ''
    solicitud: SolicitudIn
    limites: dict[str, float] = Field(default_factory=dict)
    # 086:RF-35: las bandas de coloreado que el perfil no da.
    bandas: dict[Literal['tension', 'cargabilidad'], list[float]] = Field(default_factory=dict)
    factor_carga: float | None = Field(None, gt=0, le=1)
    perdidas_reconocidas: PerdidasReconocidasIn = Field(default_factory=PerdidasReconocidasIn)
    transformador_set: TransformadorSetIn = Field(default_factory=TransformadorSetIn)
    codigo_punto: str = ''
    punto_ficha: PuntoFichaIn = Field(default_factory=PuntoFichaIn)
    #: 063:RF-1: el botón prepara los casos y corre sus flujos en el mismo trabajo; ``False``
    #: escribe con los flujos ya guardados (las pruebas sin DIgSILENT, o rehacer el Word).
    preparar_casos: bool = True


class VistaUbicacionIn(BaseModel):
    """Vista previa de la ubicación del cliente nuevo (spec 017, RF-124)."""

    project: str = Field(min_length=1)
    alimentador: str = Field(min_length=1)
    sed: str = Field(min_length=1)
    cliente: str = ''
    potencia_kw: float | None = Field(None, gt=0)
    codigo_punto: str = ''


class TransferenciaIn(BaseModel):
    """Transferencia de carga entre dos alimentadores (spec 011, RF-104)."""

    project: str
    feeders: list[str] = Field(default_factory=list, max_length=2)
    casos: list[str] = Field(default_factory=lambda: ['Sin proyecto'])
    limites: dict[str, float] = Field(default_factory=dict)
    # 013:RF-22: la máxima de cabecera buscada en 2.2, con su periodo y sus curvas; sin
    # ella, la última.
    cabecera_job_id: str | None = None


class GuionesIn(BaseModel):
    """Guiones DPL y Python del operador en el proyecto (spec 011, RF-27)."""

    project: str


class GuionIn(BaseModel):
    """Un guion del operador en los casos elegidos, con sus parámetros (RF-28)."""

    project: str
    nombre: str
    origen: Literal['caso', 'proyecto'] = 'caso'
    parametros: dict[str, str] = Field(default_factory=dict)
    casos: list[str] = Field(default_factory=lambda: ['Sin proyecto', 'Con proyecto'])
    limite_s: float | None = Field(None, ge=10, le=86400)
    #: 086:RF-25: el guion hace en la red lo que quiera, y lo decide quien lo escribió: lo dice quien pulsa.
    confirmado: bool = False


class AsistenteOrdenIn(BaseModel):
    """Spec 026, RF-1: la orden escrita."""

    texto: str = Field(min_length=1, max_length=2000)


class AsistenteDirectorIn(BaseModel):
    """114:RF-121: el punto del flujo para el que el director de los agentes propone la tarea siguiente."""

    proyecto: str | None = Field(None, max_length=300)
    alimentadores: list[str] = Field(default_factory=list, max_length=2000)
    hechas: list[str] = Field(default_factory=list, max_length=50)
    modo: str | None = Field(None, max_length=60)


class AgenteOperacionIn(BaseModel):
    """114:RF-185: lo que el operador quiere dejar hecho; el agente propone el paso siguiente."""

    entregable: str = Field(min_length=1, max_length=60)
    proyecto: str | None = Field(None, max_length=300)


class AsistenteCorregirIn(BaseModel):
    """Spec 026, RF-15: lo que el operador corrige del plan."""

    tarea: str | None = None
    datos: dict[str, Any] = Field(default_factory=dict)
    tipo_informe: Literal['estudio', 'factibilidad'] | None = None
    subtipo: str | None = Field(None, max_length=200)


class AsistenteLibreriaIn(BaseModel):
    paquete: str = Field(min_length=1, max_length=100, pattern=r'^[A-Za-z0-9._-]+$')
    motivo: str = Field(min_length=1, max_length=1000)


class AsistenteDecisionIn(BaseModel):
    decision: Literal['aceptada', 'rechazada', 'modificada']
    comentario: str = Field('', max_length=2000)


class DominioInternetIn(BaseModel):
    dominio: str = Field(min_length=4, max_length=253)
    confirmado: bool = False


class VnrDownloadIn(BaseModel):
    publication_id: str


class SourceScopeIn(BaseModel):
    company: str | None = None
    period: str | None = None


class SelectionIn(BaseModel):
    feeders: list[str] = Field(default_factory=list)
    all: bool = False
    # Unir la selección en UN solo DGS (red unida), con este nombre.
    unir: bool = False
    nombre: str = ''


class AgenteProyectoListaIn(BaseModel):
    """027:RF-43: el proyecto desde cero de un sistema eléctrico; 067:RF-37: la lista de sus etapas."""

    sistema: str = Field(min_length=1)
    periodo: str = Field(pattern=r'^\d{4}(-\d{2})?$')
    ruta: str | None = None
    ruta_cargas: str | None = None
    formulario: dict[str, Any] | None = None
    reiniciar: bool = False


class AgenteProyectoIn(AgenteProyectoListaIn):
    """067:RF-38: la orden trae la huella de la lista que el operador vio."""

    confirmacion: str = Field(min_length=64, max_length=64)


class RecalibrarIn(BaseModel):
    """028:RF-21, RF-24: recalibrar el sistema o los alimentadores del proyecto ya importado."""

    project: str = Field(min_length=1)
    periodo: str = Field(pattern=r'^\d{4}(-(0[1-9]|1[0-2]))?$')
    zonal: str | None = None
    demanda_dir: str | None = None
    transformadores: bool = False
    # 039:RF-1: el criterio de las fijas, el mismo de la tabla cruzada.
    criterio_fijas: Literal['coincidente', 'maximo_mes'] = 'coincidente'
    # 028:RF-40: solo estos alimentadores del sistema; vacío, todos.
    solo: list[str] = Field(default_factory=list)
    # 039:RF-8: los que toman sus fijas con «máximo del mes»; los demás, ``criterio_fijas``.
    maximo_mes: list[str] = Field(default_factory=list)
    # 039:RF-16, RF-17: los clientes «a su máxima»; sin el campo, los guardados en el espacio.
    a_su_maxima: list[str] | None = Field(default=None, max_length=20000)
    # 002:RF-52 (hallazgo D5): lo que antes solo daba ``sistema_web.py`` por consola. Sin ellos, lo de siempre.
    recalibrar_todo: bool = False                                           # 028:RF-47
    maxima: Literal['propia', 'comun'] | None = None                        # 086:RF-126
    corregir_cabecera: list[CorreccionCabeceraIn] = Field(default_factory=list, max_length=200)   # 039:RF-30
    transformadores_del_archivo: bool = False                               # 101:RF-16
    trasladar_desde: str | None = Field(default=None, max_length=300)       # 028:RF-49: proyecto con su escaneo
    con_proyecto: list[str] = Field(default_factory=list, max_length=2000)  # 042:RF-31
    cargas_nuevas: str | None = Field(default=None, max_length=1000)        # 042:RF-31: ruta del libro
    # 004:RF-135: ruta del libro de demandas por SED (la plantilla de 3.1): esas SED entran fijas, sin tasa.
    demandas_sed: str | None = Field(default=None, max_length=1000)
    rehacer_obras: bool = False                                             # 042:RF-60
    obra_integral: bool = False                                             # 087:RF-54
    solo_conjunto: bool = False                                             # 087:RF-73
    tipo_cambio: float | None = Field(default=None, gt=0)
    capex: str | None = Field(default=None, max_length=1000)                # 042:RF-7: ruta del libro
    estudios: list[str] = Field(default_factory=list, max_length=100)       # 091:RF-36
    informe: bool = False                                                   # 091:RF-36
    # 004:RF-128: cualquier tasa escrita en la web (usuario, 2026-12-11: «la recalibración se debe hacer con cualquier
    # porcentaje de tasa de crecimiento; debe haber un campo para ello en la web»). Solo la máxima de cabecera crece.
    crecimiento: float | None = Field(default=None, ge=0.0, le=1.0)
    # 004:RF-129: la recalibración en cadena de ``crecimiento`` (o 0) hasta esta tasa, con su paso; sin ella, una pasada.
    crecimiento_hasta: float | None = Field(default=None, ge=0.0, le=1.0)
    crecimiento_paso: float | None = Field(default=None, gt=0.0, le=1.0)

    @model_validator(mode='after')
    def _rango_de_tasas(self) -> 'RecalibrarIn':
        """004:RF-129: «hasta» no baja de la tasa de partida y el paso solo vale con «hasta»: 422 antes de encolar, no un
        fallo de la cadena horas después."""
        if self.crecimiento_hasta is not None and self.crecimiento_hasta < (self.crecimiento or 0.0):
            raise ValueError('La tasa «hasta» debe ser mayor o igual que la de partida.')
        if self.crecimiento_paso is not None and self.crecimiento_hasta is None:
            raise ValueError('El paso de la tasa va con la tasa «hasta».')
        return self

    def cadena(self) -> dict[str, Any]:
        """002:RF-52: las opciones de la cadena para :func:`services.opciones_de_la_cadena`."""
        return self.model_dump(include={
            'recalibrar_todo', 'maxima', 'corregir_cabecera', 'transformadores_del_archivo', 'trasladar_desde',
            'con_proyecto', 'cargas_nuevas', 'rehacer_obras', 'obra_integral', 'solo_conjunto', 'tipo_cambio',
            'capex', 'estudios', 'informe', 'crecimiento', 'crecimiento_hasta', 'crecimiento_paso'})


class TrasladoOperadorIn(BaseModel):
    """028:RF-49: los cambios del operador (de :func:`aplicacion.escaneo.cambios_del_operador`) a llevar a ``project``."""

    project: str = Field(min_length=1)
    cambios: dict[str, list[dict[str, Any]]]


class ActualizarRedIn(BaseModel):
    """022:RF-100 a RF-104: el proyecto de DIgSILENT a actualizar con la conversión activa del espacio."""

    project: str = Field(min_length=1)


class EscaneoIn(BaseModel):
    """Spec 028: alimentadores de un proyecto de DIgSILENT a escanear."""

    project: str = Field(min_length=1)
    feeders: list[str] = Field(min_length=1)
    anio: int | None = None
    # 028:RF-52: también poner en operación, en su variación propia, los equipos del operador que no operan.
    operacion: bool = False


class SistemaIn(BaseModel):
    """Spec 022, RF-48: los zonales a convertir; vacío, todos. RF-61: los alimentadores a
    reconstruir con su medida y las medidas de los demás, en kW."""

    zonales: list[str] = Field(default_factory=list)
    sets: list[str] = Field(default_factory=list)          # 022:RF-82: una SET sola
    reconstruir: dict[str, float] = Field(default_factory=dict)
    medidas_kw: dict[str, float] = Field(default_factory=dict)
    # 022:RF-141: el vecino de cada uno que dio el plan; la reconstrucción solo se une a él.
    donantes: dict[str, list[str]] = Field(default_factory=dict)


class FeedersIn(BaseModel):
    feeders: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Aplicación
# ---------------------------------------------------------------------------


def create_app(
    data_root: Path | None = None, *, host: str | None = None, vnr_settings=None,
) -> FastAPI:
    """La API web, la única (spec 001, RF-11).

    ``host`` es la interfaz donde escucha el servidor; sin él se lee ``CSG_WEB_HOST``,
    que pone el lanzador, y si tampoco está, se trata como red (RF-15).
    ``vnr_settings`` configura las rutas de VNR.
    """
    if host is None:
        host = os.environ.get('CSG_WEB_HOST') or None
    store = WorkspaceStore(data_root)
    errores_observacion: dict[str,str] = {}

    def emit(workspace_id: str, kind: str, data: dict) -> None:
        ws = store.get(workspace_id)
        if ws is not None:
            if kind=='job':
                from ...aplicacion.asistente.observacion import RegistroOperaciones
                import sqlite3
                try:
                    RegistroOperaciones(ws.out_dir/'observacion/operaciones.sqlite3',ws.id).anotar(
                        data,services.contexto_observacion(ws))
                except (OSError,ValueError,TypeError,sqlite3.Error) as exc:
                    errores_observacion[workspace_id]=str(exc)
                    ws.events.append('log',{'job':data.get('id'),'text':f'Observación incompleta: {exc}'})
                    if data.get('status')=='queued':raise OSError('No se pudo registrar la operación nueva') from exc
                # 067:RF-1: todo trabajo pasa por aquí, también los que encola el asistente.
                if data.get('status') in ('done','parcial','no_converge') and (aviso:=services.asistente_custodiar_trabajo(ws,data)):
                    ws.events.append('log',{'job':data.get('id'),'text':aviso})
            ws.events.append(kind, data)

    # 086:RF-9: lo que quede a medias se ve tras reiniciar; vive junto a los espacios.
    jobs = JobManager(emit, diario=junto_a_espacios(store.root, '_trabajos'))    # 065:RF-28: registros/trabajos
    from .retencion import RetencionDiaria
    from .copia_datos_api import copia_si_vence
    # 086:RF-189: tras la limpieza diaria, la copia de los datos si venció y el equipo recuerda su carpeta.
    retencion = RetencionDiaria(store, jobs, despues=lambda: copia_si_vence(store=store, submit=submit,
                                                                             en_curso=jobs.en_curso,
                                                                             raiz_datos=store.root))
    # 104:RF-1, RF-2: los libros nuevos de demanda se reconocen solos.
    from .libros_nuevos import VigilanciaLibros
    libros_nuevos = VigilanciaLibros(store, jobs)
    from .runtime import huella_del_codigo

    huella = huella_del_codigo(frontend_dist())
    # Páginas conectadas por WebSocket (001:RF-35). Solo se toca desde el bucle de eventos.
    paginas = {'abiertas': 0}

    from .cierre import anotar_arranque, anotar_cierre

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        # Solo el servidor real (``__main__`` pone la variable): las pruebas crean la app a
        # cientos y no deben vigilar ni correr la suite de noche.
        vigilante = arrancar_vigilancia(jobs) if os.environ.get('CSG_ASISTENTE_VIGILANCIA') == '1' else None
        if vigilante is not None:                                              # 081:RF-42, RF-43
            _sin_tumbar_la_web(anotar_arranque, huella)
        detener_reanudacion = asyncio.Event()
        tarea_reanudacion = None
        if os.environ.get('CSG_WEB_RELANZAR') == '1':
            # 096:RF-5: como la vigilancia, solo el servidor real; las pruebas lo piden ellas.
            await asyncio.to_thread(_app.state.relanzar_interrumpidos, automatico=True)
            tarea_reanudacion = asyncio.create_task(_app.state.vigilar_interrumpidos(detener_reanudacion))
        _app.state.tarea_reanudacion = tarea_reanudacion
        detener_retencion = asyncio.Event()
        tarea_retencion = asyncio.create_task(retencion.vigilar(detener_retencion))
        detener_libros = asyncio.Event()                                       # 104:RF-1
        tarea_libros = asyncio.create_task(libros_nuevos.vigilar(detener_libros))
        try:
            yield
        finally:
            # La recuperación acaba antes de cerrar admisión; no queda un hilo encolando tras shutdown.
            detener_reanudacion.set()
            if tarea_reanudacion is not None:
                await tarea_reanudacion
            detener_retencion.set()
            await tarea_retencion
            detener_libros.set()                                               # 104:RF-1
            await tarea_libros
            libros_nuevos.parar()
            if vigilante is not None:
                _sin_tumbar_la_web(anotar_cierre, _motivo_cierre[0] if _motivo_cierre else 'señal, Ctrl+C o cierre de la ventana')
                vigilante.parar()
            await asyncio.to_thread(jobs.shutdown)

    # Sin /docs ni /redoc: traen su página de un CDN, una salida a la red que nadie pidió (086:RF-22).
    app = FastAPI(title='ConverterSmartGrid', version=__version__, lifespan=lifespan,
                  docs_url=None, redoc_url=None)
    app.state.store = store
    app.state.jobs = jobs
    app.state.retencion = retencion
    app.state.libros_nuevos = libros_nuevos

    from convertersmartgrid.adaptadores.entrada.vnr.web.app import create_router

    # Las rutas de VNR-GIS son parte de esta API y usan su cola de trabajos.
    app.include_router(create_router(store.root, jobs, vnr_settings))

    # 107 (P10c): las rutas del PIT (/api/pit/…), con la carpeta de fuentes normativas de CSG_FUENTES_NORMATIVAS.
    from convertersmartgrid.dominio.perfil_empresa import datos_perfil
    from convertersmartgrid.adaptadores.pit.armado import carpeta_de_fuentes
    from convertersmartgrid.presentacion.web.rutas_pit import crear_router as crear_router_pit
    # 107:RF-23: con DIgSILENT disponible (la misma comprobación que la píldora y los demás estudios de DIgSILENT), el
    # diagnóstico y el expediente encolan ``tools/pit_pf.py`` en el carril ``powerfactory`` con ``guion_pf``.
    app.include_router(crear_router_pit(
        jobs, lambda wid: ws_or_404(wid).root, datos_perfil, project_root() / 'config' / 'normativa',
        licencia=services.digsilent_disponible, fuentes=carpeta_de_fuentes,
        # 086:RF-184: cancelable por el fichero: el guion para entre dos años y restituye el caso activo.
        digsilent=lambda wid, ctx, plan, nombre: services.guion_pf(ws_or_404(wid), ctx, 'pit_pf.py', plan,
                                                                   nombre=nombre, cancelable=True)[:2],
        # 107:RF-161, RF-164: el .pfd del PIT se importa y diagnostica en la carpeta del PIT del perfil.
        importar_pfd=lambda wid, ctx, ruta, carpeta: services.pfd_importar(ws_or_404(wid), ctx, ruta,
                                                                           carpeta=carpeta)))
    # 086:RF-132: el trabajo dueño de cada petición (la cabecera de ``tools/sistema_web.py``), para la reserva de DIgSILENT.
    from .jobs import TrabajoPropio
    app.add_middleware(TrabajoPropio)

    # Solo el servidor de desarrollo de Vite. En producción el front se sirve desde
    # este mismo origen y CORS no interviene.
    dev_origins = os.environ.get('CSG_WEB_DEV_ORIGINS',
                                 '' if es_edicion_producto() else 'http://localhost:5173,http://127.0.0.1:5173')
    origenes_dev = tuple(o.strip() for o in dev_origins.split(',') if o.strip())
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(origenes_dev),
        allow_methods=['*'], allow_headers=['*'], expose_headers=['X-CSG-Traza'],
    )
    # 086:RF-16: dentro de la puerta: una petición sin sesión no llega a saber qué se vende y qué no.
    app.add_middleware(AlcanceEdicion)
    # 086:RF-113: la cota de la petición entera, mientras llega; por dentro de la puerta, que rechaza antes sin leer.
    app.add_middleware(PresupuestoIngreso)
    # Por fuera de CORS, y de todo lo demás: Host, Origin, token y política de contenido (086:RF-17 a RF-21).
    if sesion_web.EXIGIR_SEGURIDAD:
        instalar_seguridad(app, origenes_dev)
    # 086:RF-127: la referencia de soporte, por fuera de todo; la última que se añade es la primera que atiende.
    app.add_middleware(TrazaPeticion)

    @app.exception_handler(TrabajoRechazado)
    async def _trabajo_rechazado(_request: Request, exc: TrabajoRechazado):
        # 086:RF-86: también las rutas que encolan sin el ``submit`` de aquí (VNR-GIS, estudios enchufables).
        return JSONResponse(status_code=409, content={'detail': str(exc)})

    @app.exception_handler(UserError)
    async def _user_error(_request: Request, exc: UserError):
        return JSONResponse(status_code=400, content={'detail': str(exc)})

    def ws_or_404(wid: str) -> Workspace:
        ws = store.get(wid)
        if ws is None:
            # 086:RF-2, RF-5: uno dañado o más nuevo existe: dice qué le pasa, no «no encontrado».
            problema = store.problema(wid)
            if problema:
                raise HTTPException(409, problema['motivo'])
            raise HTTPException(404, 'Espacio de trabajo no encontrado.')
        return ws

    # Comprobar el carril y encolar van juntos: las rutas corren en hilos distintos, y dos
    # clics seguidos (o dos pestañas) pasaban los dos la comprobación y encolaban dos veces.
    # 086:RF-86 (aclaración 2026-11-13): borrar el espacio y reemplazar sus libros o sus PDF van bajo este mismo
    # cerrojo; reentrante porque la subida de los PDF publica y encola dentro de él.
    encolando = threading.RLock()

    def submit(ws: Workspace, kind: str, title: str, fn, *, lane: str | None = None, digsilent: bool | None = None,
               reanudar: dict | None = None, relanzado_de: str | None = None) -> dict:
        # 002:RF-40: el carril sale del tipo; ``lane`` y ``digsilent``, solo donde el tipo no basta (JobManager.submit).
        lane = lane or carril_de(kind)
        with encolando:
            if store.get(ws.id) is None:
                # El espacio se borró entre que la petición lo leyó y llegó aquí: un trabajo sobre una carpeta
                # que ya no existe escribía sus resultados en ninguna parte (auditoría c7, 2026-11-13).
                raise HTTPException(404, 'Espacio de trabajo no encontrado: se borró mientras se encolaba.')
            try:
                # 086:RF-86: antes que el carril ocupado, que es el de la propia copia, para decir qué espera.
                jobs.comprobar_exclusivo()
            except TrabajoRechazado as exc:
                raise HTTPException(409, str(exc)) from exc
            # 047:RF-24: los vectores del índice ceden ante cualquier orden, no la rechazan.
            # 002:RF-41: solo el propio carril del módulo; los demás módulos no lo ocupan.
            busy = [j for j in jobs.active(ws.id) if j.lane == lane and j.kind != 'asistente_indice']
            if busy:
                raise HTTPException(409, f'Ya hay un trabajo en curso en este espacio: «{busy[0].title}» '
                                         f'(carril «{lane}»). Espere a que termine o cancélelo.')
            try:
                return jobs.submit(ws.id, kind, title, fn, lane=lane, digsilent=digsilent, reanudar=reanudar,
                                   relanzado_de=relanzado_de).public()
            except TrabajoRechazado as exc:
                # 086:RF-86: mientras se copian los datos nada los cambia; lo decide la cola (jobs.EXCLUSIVOS).
                raise HTTPException(409, str(exc)) from exc
            except OSError as exc:
                raise HTTPException(503,str(exc)) from exc

    # ------------------------------------------------------------ sistema
    @app.get('/api/health', response_model=HealthRespuesta, response_model_exclude_unset=True)
    def health() -> dict:
        return {
            'version': __version__,
            'capabilities': services.capabilities(),
            'crs_presets': services.crs_presets(),
            'perfil_empresa': services.perfil_info(),
            'slots': SLOTS,
            'default_options': DEFAULT_OPTIONS,
            'server_paths': _server_paths_allowed(host),
            'parallel': services.parallel_info(),
            'source_modes': ['txt', 'mdb', 'vnr'],
            # Para el lanzador (spec 001, RF-28 a RF-30): si este servidor es el mismo
            # código, si se puede cerrar sin perder trabajo y qué proceso es.
            'servidor': {'pid': os.getpid(), 'huella': huella,
                         'trabajos_en_curso': jobs.en_curso(),
                         # RF-35: con una página conectada, el lanzador no abre otra pestaña.
                         'paginas_abiertas': paginas['abiertas'],
                         # 081:RF-44: de qué carpeta es; un lanzador de otra no lo sustituye.
                         'raiz': str(project_root())},
            # 086:RF-47: el aviso de que la última copia de los datos es vieja o no existe.
            # 086:RF-109: también las copias que hay en la carpeta recordada, no solo el registro de estos datos.
            'copia_datos': estado_copia(store.root, destino=carpeta_recordada()),
            'edicion': estado_edicion(),                                       # 086:RF-16
        }

    @app.get('/api/sistema/version', response_model=VersionRespuesta)
    def version_del_programa() -> dict:
        """086:RF-43: la misma versión que dicen la orden y el instalador, con sus notas."""
        return {'version': __version__, 'notas': notas_de_la_version()}

    @app.get('/api/sistema/diagnostico', response_model=DiagnosticoRespuesta)
    def diagnostico_del_programa() -> dict:
        """086:RF-40: la pantalla del doctor. Sin ``async``: corre en un hilo y no para la web mientras importa."""
        from .doctor import diagnosticar

        return diagnosticar()

    @app.post('/api/sistema/cerrar', status_code=202)
    def cerrar_servidor(request: Request) -> dict:
        """El lanzador pide cerrar este servidor para arrancar otra versión (RF-29, RF-33)."""
        cliente = request.client.host if request.client else ''
        if request.headers.get(CABECERA_LANZADOR) != '1' or cliente not in LOOPBACK_HOSTS:
            raise HTTPException(403, 'Solo el lanzador de esta máquina puede cerrar el servidor.')
        en_curso = jobs.en_curso()
        if en_curso:
            raise HTTPException(409, f'Hay {cuenta(en_curso, "trabajo", "trabajos")} en curso: no se cierra.')
        if not _cierre:
            raise HTTPException(503, 'Este servidor no admite el cierre por petición.')
        _motivo_cierre[:] = [request.headers.get(CABECERA_MOTIVO) or 'petición del lanzador, sin motivo']
        # Tras responder: si se cierra antes, el lanzador ve la conexión cortada.
        threading.Timer(0.2, _cierre[0]).start()
        return {'cerrando': True}

    @app.get('/api/powerfactory', response_model=EstadoPowerFactoryRespuesta, response_model_exclude_unset=True)
    def powerfactory(refresh: bool = False) -> dict:
        return services.powerfactory_status(refresh=refresh)

    @app.get('/api/powerfactory/instalaciones', response_model=InstalacionesPowerFactoryRespuesta)
    def powerfactory_instalaciones() -> dict:
        """103:RF-3: las PowerFactory encontradas en esta máquina y cuál se usa."""
        return services.powerfactory_instalaciones()

    @app.post('/api/powerfactory/instalaciones', response_model=InstalacionesPowerFactoryRespuesta)
    def powerfactory_elegir(peticion: ElegirPowerFactoryPeticion) -> dict:
        """103:RF-3: el operador elige otra PowerFactory; se recuerda en esta máquina."""
        try:
            return services.powerfactory_elegir(peticion.carpeta_api)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc

    # ------------------------------------------------------------ salidas a la red
    @app.get('/api/salidas', response_model=SalidasRedRespuesta)
    def salidas_red() -> dict:
        """086:RF-69: cada salida a la red con su estado, quién lo decide y adónde va."""
        from ...dominio.salidas_red import estado_salidas
        return {'salidas': estado_salidas()}

    @app.post('/api/salidas/{nombre}', response_model=SalidasRedRespuesta)
    def cambiar_salida_red(nombre: str, peticion: CambiarSalidaPeticion) -> dict:
        """086:RF-67, RF-68: el operador enciende o apaga el fondo de mapa; se recuerda en este equipo."""
        from ...dominio.salidas_red import (CAMBIABLES_DESDE_LA_WEB, SALIDAS, contraer, estado_salida, estado_salidas,
                                   guardar_salida)
        if nombre not in SALIDAS:
            raise HTTPException(404, f'No existe la salida a la red «{nombre}».')
        if nombre not in CAMBIABLES_DESDE_LA_WEB:
            raise HTTPException(403, contraer(f'La salida a {SALIDAS[nombre].destino} solo se cambia con '
                                              f'{SALIDAS[nombre].variable} al arrancar.'))
        if estado_salida(nombre)[1] == 'variable':
            raise HTTPException(409, f'La fija {SALIDAS[nombre].variable} al arrancar: quítela para cambiarla aquí.')
        guardar_salida(nombre, peticion.encendida)
        return {'salidas': estado_salidas()}

    # ------------------------------------------------------------ catálogo VNR oficial
    def _vnr_catalog_dir() -> Path:
        return junto_a_espacios(store.root, '_vnr_catalog')                     # 065:RF-28

    @app.get('/api/vnr/publications')
    def vnr_publications(refresh: bool = False) -> dict:
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.catalog import PublicationCatalog
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import (
            PORTAL_VNR, is_allowed_official_url, is_vnr_data_package,
            publication_evidence_sha256, refresh_official_catalog, vigentes_por_empresa,
        )
        from ...dominio.salidas_red import SALIDAS, motivo_apagada, salida_permitida

        report = None
        if refresh:
            raise HTTPException(409, 'Inicie la búsqueda como trabajo desde el espacio de trabajo.')
        catalog = PublicationCatalog.load(_vnr_catalog_dir())

        def es_paquete(publication) -> bool:
            return (is_vnr_data_package(publication)
                    and is_allowed_official_url(publication.download_url))

        # La vigencia la decide el servidor; la interfaz solo la muestra (080:RF-9).
        por_empresa = vigentes_por_empresa(p for p in catalog.publications() if es_paquete(p))
        rows = []
        for publication in catalog.publications():
            convertible = es_paquete(publication)
            grupo = por_empresa.get(publication.publication_id, {})
            rows.append({
                **publication.as_dict(),
                'empresa': grupo.get('empresa', publication.company),
                'vigente': grupo.get('vigente', False),
                'convertible': convertible,
                'status': (
                    'OFFICIAL_DATA_PACKAGE' if convertible
                    else 'REGULATORY_DOCUMENT_ONLY'
                ),
                'evidence_sha256': publication_evidence_sha256(publication),
            })
        available = any(row['convertible'] for row in rows)
        # 080:RF-62: la interfaz sabe si puede buscar en internet antes de intentarlo (086:RF-22).
        permitida = salida_permitida('vnr_oficial')
        return {
            'status': (
                'OFFICIAL_PACKAGE_AVAILABLE' if available
                else 'BLOCKED_MISSING_OFFICIAL_PACKAGE'
            ),
            'publications': rows,
            'portal': PORTAL_VNR,
            'refresh': report,
            'salida': {'permitida': permitida, 'motivo': None if permitida else motivo_apagada('vnr_oficial'),
                       'variable': SALIDAS['vnr_oficial'].variable},
        }

    @app.post('/api/workspaces/{wid}/vnr/publications/refresh', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def vnr_publications_refresh(wid: str) -> dict:
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import refresh_official_catalog

        def refresh(ctx):
            ctx.check_cancel()
            ctx.progress(0, 1, 'Consultar las publicaciones oficiales')
            _catalog, report = refresh_official_catalog(_vnr_catalog_dir())
            ctx.check_cancel()
            ctx.progress(1, 1, 'Catálogo actualizado')
            return {**vnr_publications(), 'refresh': report}

        # 080:RF-61: en el carril «red», no en el del motor: buscar en internet no bloquea la carga de la entrada.
        return submit(ws_or_404(wid), 'vnr_publications', 'Buscar publicación oficial VNR', refresh)

    # ------------------------------------------------------------ espacios
    @app.get('/api/workspaces', response_model=list[ResumenEspacioRespuesta], response_model_exclude_unset=True)
    def list_workspaces() -> list[dict]:
        return store.list()

    @app.post('/api/workspaces', status_code=201, response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def create_workspace() -> dict:
        return store.create().public()

    @app.get('/api/workspaces/{wid}', response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def get_workspace(wid: str) -> dict:
        ws = ws_or_404(wid)
        libros_nuevos.al_abrir(ws)                                             # 104:RF-1
        return {**ws.public(), 'jobs': [j.public() for j in jobs.list(wid)[-20:]]}

    @app.get('/api/workspaces/{wid}/runs')
    def source_runs(wid: str) -> list[dict]:
        """Historial inmutable de fuentes, limitado al espacio solicitado."""
        from .source_runs import load_source_run, valid_run_id

        ws = ws_or_404(wid)
        root = ws.root / 'runs'
        rows: list[dict] = []
        for folder in root.iterdir() if root.is_dir() else ():
            if not folder.is_dir() or not valid_run_id(folder.name):
                continue
            try:
                snapshot = load_source_run(ws, folder.name)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            rows.append({
                'run_id': snapshot.run_id,
                'mode': snapshot.mode,
                'created_at': snapshot.created_at,
                'fingerprint': snapshot.fingerprint,
                'files': len(snapshot.files),
                'active': snapshot.run_id == ws.active_run_id,
                'manifest_url': f'/api/workspaces/{wid}/runs/{snapshot.run_id}/manifest',
            })
        return sorted(rows, key=lambda row: (row['created_at'], row['run_id']), reverse=True)

    @app.get('/api/workspaces/{wid}/runs/{run_id}/manifest')
    def source_manifest(wid: str, run_id: str) -> dict:
        """Manifiesto público sin revelar rutas originales del servidor."""
        from .source_runs import load_source_run, valid_run_id

        ws = ws_or_404(wid)
        if not valid_run_id(run_id):
            raise HTTPException(404, 'Ejecución no encontrada.')
        try:
            snapshot = load_source_run(ws, run_id)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise HTTPException(404, 'Ejecución no encontrada.') from exc
        return {
            'version': 1,
            'run_id': snapshot.run_id,
            'mode': snapshot.mode,
            'created_at': snapshot.created_at,
            'fingerprint': snapshot.fingerprint,
            'files': [
                {
                    'slot': item.slot,
                    'name': item.name,
                    'size': item.size,
                    'sha256': item.sha256,
                    'origin': item.origin,
                }
                for item in sorted(snapshot.files.values(), key=lambda item: item.slot)
            ],
        }

    @app.post('/api/workspaces/{wid}/restaurar-copia', response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def restaurar_copia_espacio(wid: str) -> dict:
        """086:RF-2: un espacio dañado vuelve a su copia anterior; lo dañado se aparta."""
        try:
            return store.restaurar_copia(wid).public()
        except EspacioNoUtilizable as exc:
            raise HTTPException(409, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(500, f'No se pudo restaurar la copia: {exc}') from exc

    @app.post('/api/workspaces/{wid}/no-disponibles/descartar', response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def descartar_no_disponible(wid: str, body: DescartarNoDisponibleIn) -> dict:
        """086:RF-3: el operador da por perdida una referencia a un fichero que no volverá."""
        ws = ws_or_404(wid)
        if not ws.descartar_no_disponible(body.campo, body.clave):
            raise HTTPException(404, 'Esa referencia no está entre las no disponibles.')
        return ws.public()

    @app.delete('/api/workspaces/{wid}', status_code=204)
    def delete_workspace(wid: str) -> None:
        ws = ws_or_404(wid)
        # 086:RF-86: comprobar y borrar bajo el cerrojo de ``submit``; fuera de él, otro clic encolaba un trabajo
        # entre las dos cosas y el borrado le quitaba la carpeta en marcha.
        with encolando:
            if jobs.active(ws.id):
                raise HTTPException(409, 'Hay trabajos en curso en este espacio.')
            store.delete(wid)

    @app.put('/api/workspaces/{wid}/options', response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def put_options(wid: str, body: OptionsIn) -> dict:
        ws = ws_or_404(wid)
        changes = {
            key: value
            for key, value in body.model_dump(exclude_unset=True).items()
            if value is not None or key in ('hoja', 'empresa_espacio', 'pf_proyecto_elegido', 'pf_alimentadores_elegidos')
        }
        # 072:RF-45: sin espacios sobrantes, sin vacíos y sin repetidos; «» es no tener proyecto.
        if 'pf_proyecto_elegido' in changes:
            changes['pf_proyecto_elegido'] = (changes['pf_proyecto_elegido'] or '').strip() or None
        if 'pf_alimentadores_elegidos' in changes and changes['pf_alimentadores_elegidos'] is not None:
            changes['pf_alimentadores_elegidos'] = list(dict.fromkeys(
                f.strip() for f in changes['pf_alimentadores_elegidos'] if f and f.strip()))
        for key in ('source_crs', 'target_crs'):
            if key in changes:
                changes[key] = changes[key].strip()
        warning = ''
        crs = changes.get('source_crs')
        if crs and services.capabilities()['geography']:
            from ...adaptadores.geography import assert_metre_source_crs

            try:
                assert_metre_source_crs(crs)
            except ValueError as exc:
                # Se guarda igual —el operador puede estar escribiendo—, pero se avisa
                # ya; convertir con él se rechaza en check_convert_options.
                warning = str(exc)
        with ws.lock:
            if 'input_mode' in changes and changes['input_mode'] != ws.options['input_mode']:
                ws.invalidate()
            if 'empresa_espacio' in changes and changes['empresa_espacio'] != ws.options.get('empresa_espacio'):
                # 018:RF-22: la lectura de proyectos es de la carpeta de la empresa anterior; si quedara, la siguiente
                # comprobación de un vínculo la tomaría por la carpeta actual (2026-12-01: FOLDER_MISMATCH al verificar
                # el «Caso base» de un sistema importado ya en la carpeta del perfil).
                ws.pf_inventory = {}
            ws.options.update(changes)
            for key in BOOL_OPTIONS:
                ws.options[key] = bool(ws.options[key])
            ws.save()
        return {**ws.public(), 'warning': warning}

    @app.get('/api/workspaces/{wid}/source-scope', response_model=AmbitoFuenteRespuesta, response_model_exclude_unset=True)
    def get_source_scope(wid: str) -> dict:
        from .source_scope import inspect_package_scope

        ws = ws_or_404(wid)
        package = ws.input_path('vnr_package')
        if not package:
            raise HTTPException(409, 'Asigne primero un paquete VNR-GIS.')
        try:
            return inspect_package_scope(
                package,
                selected_company=ws.options.get('source_company'),
                selected_period=ws.options.get('source_period'),
            ).as_dict()
        except ValueError as exc:
            raise UserError(str(exc)) from exc

    @app.put('/api/workspaces/{wid}/source-scope', response_model=AmbitoFuenteRespuesta, response_model_exclude_unset=True)
    def put_source_scope(wid: str, body: SourceScopeIn) -> dict:
        from .source_scope import inspect_package_scope

        ws = ws_or_404(wid)
        package = ws.input_path('vnr_package')
        if not package:
            raise HTTPException(409, 'Asigne primero un paquete VNR-GIS.')
        try:
            scope = inspect_package_scope(
                package, selected_company=body.company, selected_period=body.period,
            )
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        if scope.ambiguous:
            raise UserError('SOURCE_SCOPE_SELECTION_REQUIRED')
        with ws.lock:
            ws.invalidate()
            ws.options['source_company'] = scope.selected_company
            ws.options['source_period'] = scope.selected_period
            ws.save()
        return scope.as_dict()

    # ------------------------------------------------------------ entradas
    def _check_slot(slot: str) -> dict:
        spec = SLOTS.get(slot)
        if spec is None:
            raise HTTPException(404, f'Casilla desconocida: {slot}')
        return spec

    def _validar_entrada(slot: str, path: Path) -> str:
        """Lo que la casilla exige del fichero, sin asignarlo; el aviso si lo hay (059:RF-3).

        Aparte de la asignación para validar una subida en su staging, antes de tocar la entrada vigente (086:RF-3).
        """
        spec = SLOTS[slot]
        if slot == 'vnr_package':
            from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import (
                OfficialDiscoveryError, validate_vnr_package_file,
            )

            try:
                validate_vnr_package_file(path)
            except OfficialDiscoveryError as exc:
                raise UserError(str(exc)) from exc
        group = str(spec.get('grupo') or '')
        if group in ('txt', 'mdb') and slot != 'study':
            # 059:RF-3: cada casilla, con un fichero de su fuente. Una base Access en la casilla
            # de un TXT (o al revés) se rechaza; lo no reconocido sigue con su aviso.
            from ...adaptadores.identify import FUENTE_MDB, FUENTE_TXT, fuente_de

            fuente = fuente_de(path).fuente
            if fuente in (FUENTE_TXT, FUENTE_MDB, 'vnr') and fuente != group:
                nombres = {'txt': 'un TXT', 'mdb': 'una base Access',
                           'vnr': 'un paquete VNR-GIS'}
                raise UserError(f'«{path.name}» es {nombres[fuente]} y la casilla '
                                f'«{spec["etiqueta"]}» es de {nombres[group]}.')
        return comprobar_ranura(path, spec['tipo']) if spec['tipo'] else ''

    def _assign(ws: Workspace, slot: str, path: Path, origin: str, *, warning: str | None = None) -> dict:
        if warning is None:
            warning = _validar_entrada(slot, path)
        group = str(SLOTS[slot].get('grupo') or '')
        meta = ws.set_input(slot, path, origin=origin, warning=warning)
        if group in ('txt', 'mdb', 'vnr'):
            # La fuente es la del fichero asignado (059:RF-3); otra fuente, otro dataset.
            with ws.lock:
                if ws.options.get('input_mode') != group:
                    ws.invalidate()
                ws.options['input_mode'] = group
                ws.save()
        # 086:RF-110 (T89): el Registro nombra la casilla como la ve el operador, no por su clave interna.
        etiqueta = str(SLOTS[slot].get('etiqueta') or slot).split(' — ')[0]
        ws.events.append('log', {'text': f'Archivo asignado a «{etiqueta}»: {path.name}'
                                 + (f'  (AVISO: {warning.splitlines()[0]})' if warning else '')})
        return {'slot': slot, **meta, 'workspace': ws.public()}

    def _escribir_subida(destino: Path, upload: UploadFile) -> None:
        """Escribe lo subido en ``destino``, que no existe y es privado de la subida, con la cuota de subida."""
        from .operaciones_lentas import presupuesto

        limit = presupuesto('CSG_UPLOAD_MAX_BYTES', 16 * 1024 ** 3)
        destino.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        with destino.open('xb') as fh:
            while block := upload.file.read(1024 * 1024):
                size += len(block)
                if size > limit:
                    raise HTTPException(413, 'El archivo supera la cuota de almacenamiento de subida.')
                fh.write(block)

    def _save_upload(target: Path, upload: UploadFile) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        with staging_publicacion(target) as tmp:
            _escribir_subida(tmp, upload)
            tmp.replace(target)

    #: Trabajos que solo leen la red de la fuente (o el índice del asistente, 047:RF-24): los demás pueden leer los
    #: libros de demanda o el de pérdidas en cualquier momento, y un trabajo nuevo que no esté aquí cuenta como lector.
    NO_LEEN_LIBROS = frozenset({'convert', 'convert_group', 'load', 'catalog', 'asistente_indice'})

    def _enlazar_o_copiar(origen: str, destino: str) -> None:
        # Un enlace duro no copia los libros (la cabecera puede ser de varios GB); un volumen sin enlaces, copia.
        try:
            os.link(origen, destino)
        except OSError:
            shutil.copy2(origen, destino)

    def _reemplazar_carpeta(ws: Workspace, carpeta: Path, files: list[UploadFile], por_defecto: str, asignar, *,
                            conservar: bool = False, lectores: frozenset[str] | None = None,
                            subcarpeta: str | None = None, por_rutas: bool = False):
        """086:RF-3: los ficheros subidos sustituyen a los de ``carpeta`` solo si ``asignar`` los acepta.

        Se guardan y se validan en un staging del espacio (mismo volumen) y se publican con ``os.replace``, que
        renombra de forma atómica (documentación de Python, ``os.replace``); la carpeta anterior se aparta y solo se
        retira después de asignar la nueva, y vuelve a su sitio si la asignación falla. Antes se borraba la carpeta
        antes de guardar y validar: un libro rechazado dejaba el hueco vacío y los PDF que el OCR estaba leyendo,
        borrados. Con ``conservar``, la nueva lleva también lo que ya había (la cabecera se sube por partes).
        Con ``subcarpeta`` (025:RF-84, el año «AAAA»), los libros van a ``carpeta/subcarpeta`` y solo se reemplaza esa
        subcarpeta: los demás años se conservan. Con ``por_rutas`` (025:RF-85, una carpeta subida), cada libro va a su
        año según su ruta (``ruta_por_anio``) y se reemplazan solo los años que llegan.
        Con un trabajo que pueda leerlos en curso (``lectores``; sin ella, cualquiera que no esté en
        ``NO_LEEN_LIBROS``) responde 409 sin tocar nada. Todo bajo el cerrojo de ``submit`` (086:RF-86).
        """
        with encolando:
            ocupado = next((j for j in jobs.active(ws.id)
                            if (j.kind in lectores if lectores is not None else j.kind not in NO_LEEN_LIBROS)), None)
            if ocupado is not None:
                raise HTTPException(409, f'«{ocupado.title}» está en curso y puede estar leyendo estos ficheros: '
                                         'espere a que termine o cancélelo. Los guardados no se han tocado.')
            raiz = ws.root / '.subidas'
            raiz.mkdir(parents=True, exist_ok=True)
            nueva = Path(tempfile.mkdtemp(prefix=f'{carpeta.name}-', dir=raiz))
            anterior: Path | None = None
            publicado = False
            try:
                if (conservar or subcarpeta or por_rutas) and carpeta.is_dir():
                    nueva.rmdir()
                    shutil.copytree(carpeta, nueva, copy_function=_enlazar_o_copiar)
                if subcarpeta:
                    rutas = [f'{subcarpeta}/{safe_filename(f.filename or por_defecto)}' for f in files]
                elif por_rutas:
                    rutas = [ruta_por_anio(f.filename or por_defecto)[1] for f in files]
                else:
                    rutas = [safe_filename(f.filename or por_defecto) for f in files]
                for anio_llega in {r.split('/', 1)[0] for r in rutas if '/' in r}:
                    shutil.rmtree(nueva / anio_llega, ignore_errors=True)  # ese año se sustituye entero; los otros siguen
                destinos = []
                for f, rel in zip(files, rutas):
                    destino = nueva / rel
                    destino.parent.mkdir(parents=True, exist_ok=True)
                    # Quitar el enlace antes de escribir: escribir en él cambiaría también el libro vigente.
                    destino.unlink(missing_ok=True)
                    _escribir_subida(destino, f)
                    destinos.append(carpeta / rel)
                if carpeta.exists():
                    anterior = raiz / f'{nueva.name}.anterior'
                    os.replace(carpeta, anterior)
                try:
                    carpeta.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(nueva, carpeta)
                    resultado = asignar(destinos)
                    publicado = True
                except BaseException:
                    if carpeta.exists():
                        shutil.rmtree(carpeta)                  # la nueva, que no se asignó
                    if anterior is not None:
                        os.replace(anterior, carpeta)
                        anterior = None
                    raise
            except OSError as exc:
                raise HTTPException(409, f'No se pudieron reemplazar los ficheros guardados: {exc}. '
                                         'Los anteriores siguen en el espacio.') from exc
            finally:
                shutil.rmtree(nueva, ignore_errors=True)
                if publicado and anterior is not None:
                    shutil.rmtree(anterior, ignore_errors=True)
            return resultado

    @app.post('/api/workspaces/{wid}/inputs/{slot}', response_model=EntradaAsignadaRespuesta, response_model_exclude_unset=True)
    def upload_input(wid: str, slot: str, file: UploadFile = File(...)) -> dict:
        """086:RF-3 y 059:RF-3: lo subido se valida en su staging; la entrada vigente solo se toca si pasa.

        Antes se escribía encima del destino y se borraba si la casilla lo rechazaba: con el mismo nombre, eso era
        el fichero vigente. Osinergmin nombra igual el paquete VNR-GIS de cada ciclo, y una descarga cortada borraba
        el bueno, que la casilla seguía apuntando; igual una base Access subida en la casilla del TXT con su nombre.
        """
        ws = ws_or_404(wid)
        _check_slot(slot)
        target = ws.upload_target(slot, file.filename or slot)
        with staging_publicacion(target) as tmp:
            # Con su nombre de verdad, en una carpeta propia: la casilla lo reconoce también por la extensión
            # y los mensajes lo nombran como lo subió el operador.
            subido = tmp.parent / 'subida' / target.name
            _escribir_subida(subido, file)
            warning = _validar_entrada(slot, subido)        # si no pasa, la entrada vigente ni se mira
            respaldo = tmp.parent / 'anterior' / target.name
            habia = target.exists()
            if habia:
                # Mismo nombre que el vigente: se aparta, no se pisa, hasta que lo nuevo quede asignado.
                respaldo.parent.mkdir()
                os.replace(target, respaldo)
            try:
                os.replace(subido, target)
                return _assign(ws, slot, target, 'upload', warning=warning)
            except BaseException:
                target.unlink(missing_ok=True)
                if habia:
                    os.replace(respaldo, target)
                raise

    @app.post('/api/workspaces/{wid}/inputs/{slot}/path', response_model=EntradaAsignadaRespuesta, response_model_exclude_unset=True)
    def server_path_input(wid: str, slot: str, body: ServerPathIn) -> dict:
        ws = ws_or_404(wid)
        _check_slot(slot)
        if not _server_paths_allowed(host):
            raise HTTPException(403, 'Este servidor no admite rutas locales: suba el fichero.')
        path = Path(body.path.strip().strip('"'))
        if not path.is_file():
            raise HTTPException(400, f'No existe el fichero: {path}')
        return _assign(ws, slot, path, 'server')

    @app.delete('/api/workspaces/{wid}/inputs/{slot}', response_model=EspacioRespuesta, response_model_exclude_unset=True)
    def delete_input(wid: str, slot: str) -> dict:
        ws = ws_or_404(wid)
        _check_slot(slot)
        ws.clear_input(slot)
        return ws.public()

    @app.post('/api/workspaces/{wid}/vnr/download', status_code=202,
              response_model=JobRespuesta, response_model_exclude_unset=True)
    def download_vnr(wid: str, body: VnrDownloadIn) -> dict:
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.catalog import PublicationCatalog
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.download import (
            DownloadCancelled, DownloadError, DownloadManager, extraer_copia_sql,
        )
        from convertersmartgrid.adaptadores.entrada.vnr.discovery.official import (
            DEFAULT_ALLOWED_HOSTS, is_allowed_official_url, is_vnr_data_package,
            validate_vnr_package_file,
        )

        ws = ws_or_404(wid)
        catalog = PublicationCatalog.load(_vnr_catalog_dir())
        publication = catalog.get(body.publication_id)
        if publication is None:
            raise UserError(f'Publicación VNR desconocida: {body.publication_id}.')
        if not is_vnr_data_package(publication):
            raise UserError(
                f'{publication.file_name or publication.title} no es un paquete de datos VNR-GIS.'
            )
        if not is_allowed_official_url(publication.download_url):
            raise UserError('La descarga no pertenece a un host oficial permitido.')
        target = ws.upload_target('vnr_package', publication.file_name or 'vnr_package.zip')
        def download(ctx):
            from .operaciones_lentas import presupuesto

            ctx.check_cancel()
            ctx.progress(0, 1, 'Descargar y verificar el paquete oficial')
            manager = DownloadManager(
                ws.inputs_dir / '_vnr_downloads',
                max_file_size_bytes=presupuesto('CSG_UPLOAD_MAX_BYTES', 16 * 1024 ** 3),
                verify_archive=True,
                allowed_hosts=DEFAULT_ALLOWED_HOSTS,
            )
            try:
                manifest = manager.download(
                    publication.download_url, target,
                    publication_id=publication.publication_id,
                    company=publication.company, period=publication.period_label,
                    cancelled=ctx.cancel.is_set,
                    on_progress=lambda n, total: ctx.progress(n, total or n or 1, 'Descargar paquete oficial'),
                )
                ctx.check_cancel()
                validate_vnr_package_file(target)
                # 080:RF-18: el paquete oficial es un comprimido con la copia dentro. Asignado
                # tal cual se trataría como un paquete de capas, y la copia no se cargaría.
                copia = extraer_copia_sql(
                    target, target.parent / target.stem, cancelled=ctx.cancel.is_set,
                    on_progress=lambda n, total: ctx.progress(n, total or 1, 'Extraer la copia de la base'),
                )
            except DownloadCancelled as exc:
                from .jobs import JobCancelled

                raise JobCancelled() from exc
            except DownloadError as exc:
                raise UserError(str(exc)) from exc
            ctx.check_cancel()
            assigned = _assign(ws, 'vnr_package', copia or target, 'upload')
            ctx.progress(1, 1, 'Paquete custodiado')
            return {**assigned, 'manifest': manifest.as_dict()}

        return submit(ws, 'vnr_download', 'Descargar paquete oficial VNR', download)

    @app.post('/api/workspaces/{wid}/inputs-auto', response_model=AutoEntradasRespuesta, response_model_exclude_unset=True)
    def auto_inputs(wid: str, files: list[UploadFile] = File(...)) -> dict:
        """Los TXT de la entrada TXT: cada uno a su casilla **por su contenido** (059:RF-3, RF-4).

        Los nombres de la distribuidora no siguen convención; lo que distingue un RED de
        un CARGA son las tablas que declara dentro. Esta zona es de la entrada TXT: una
        base Access o un paquete VNR-GIS soltados aquí no se asignan, se dice qué son y
        que van en su propia entrada. Si dos ficheros son del mismo tipo, el segundo queda
        sin asignar: mejor una casilla vacía que una equivocada.
        """
        from ...adaptadores.identify import FUENTE_TXT, fuente_de

        ws = ws_or_404(wid)
        staging = ws.inputs_dir / '_auto'
        staging.mkdir(parents=True, exist_ok=True)
        slot_of = {'red': 'red', 'carga': 'loads', 'equipos': 'equipment'}
        otra = {'mdb': 'una base Access: va en la entrada «Base Access (.mdb)»',
                'vnr': 'un paquete VNR-GIS: va en la entrada «VNR-GIS»'}
        assigned, unassigned, taken = [], [], set()
        for upload in files:
            tmp = staging / Path(upload.filename or 'fichero.txt').name
            _save_upload(tmp, upload)
            f = fuente_de(tmp)
            slot = slot_of.get(f.tipo) if f.fuente == FUENTE_TXT else None
            if slot is None or slot in taken:
                reason = ('tipo repetido' if slot else
                          f'es {otra[f.fuente]}' if f.fuente in otra else
                          'no declara tablas conocidas de los TXT (RED, CARGA o BD_Equipo)')
                unassigned.append({'name': tmp.name, 'reason': reason})
                tmp.unlink(missing_ok=True)
                continue
            taken.add(slot)
            target = ws.upload_target(slot, tmp.name)
            tmp.replace(target)
            _assign(ws, slot, target, 'upload')
            assigned.append({'slot': slot, 'name': target.name})
        shutil.rmtree(staging, ignore_errors=True)
        return {'assigned': assigned, 'unassigned': unassigned, 'workspace': ws.public()}

    # ------------------------------------------------------------ carga y tabla
    @app.post('/api/workspaces/{wid}/load', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def load(wid: str) -> dict:
        ws = ws_or_404(wid)
        services.check_ready(ws)
        return submit(ws, 'load', 'Cargar / listar alimentadores',
                      lambda ctx: services.load_dataset(ws, ctx))

    @app.get('/api/workspaces/{wid}/feeders')
    def feeders(wid: str) -> dict:
        ws = ws_or_404(wid)
        return {'loaded': ws.dataset is not None, 'feeders': services.feeder_rows(ws)}

    @app.get('/api/workspaces/{wid}/feeders/{feeder}/sed')
    def feeder_sed(wid: str, feeder: str) -> dict:
        """070:RF-45: las SED de un alimentador, de su modelo, sin abrir DIgSILENT."""
        return services.sed_de_alimentador(ws_or_404(wid), feeder)

    def _check_selection(ws: Workspace, body: SelectionIn) -> list[str]:
        # Lo que falla por la petición falla aquí, con 400, y no como trabajo fallido.
        from .reconstruction_service import resolve_selection

        services.require_loaded(ws)
        services.require_active_source_run(ws)
        names, _ = resolve_selection(ws, body.feeders, all_feeders=body.all)
        return names

    @app.post('/api/workspaces/{wid}/diagnose', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def diagnose(wid: str, body: SelectionIn) -> dict:
        from .reconstruction_service import diagnose_selection

        ws = ws_or_404(wid)
        names = _check_selection(ws, body)
        return submit(ws, 'diagnose', f'Diagnosticar {cuenta(len(names), "alimentador", "alimentadores")}',
                      lambda ctx: diagnose_selection(
                          ws, body.feeders, all_feeders=body.all, ctx=ctx))

    @app.post('/api/workspaces/{wid}/reconstruct', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def reconstruct(wid: str, body: SelectionIn) -> dict:
        from .reconstruction_service import reconstruct_selection

        ws = ws_or_404(wid)
        names = _check_selection(ws, body)
        return submit(ws, 'reconstruct', f'Reconstruir {cuenta(len(names), "alimentador", "alimentadores")}',
                      lambda ctx: reconstruct_selection(
                          ws, body.feeders, all_feeders=body.all, ctx=ctx))

    # Spec 022, RF-47 a RF-51: la conversión por sistema eléctrico, una opción propia.
    @app.get('/api/workspaces/{wid}/estructura')
    def estructura(wid: str) -> dict:
        ws = ws_or_404(wid)
        services.require_loaded(ws)
        return services.estructura_resumen(ws)

    @app.post('/api/workspaces/{wid}/convert/sistema', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def convert_sistema(wid: str, body: SistemaIn) -> dict:
        ws = ws_or_404(wid)
        services.check_ready(ws)
        services.check_convert_options(ws)
        feeders, nombre, estructura = services.sistema_seleccion(ws, body.zonales, body.sets)
        # 022:RF-97: el que no tiene medidor de cabecera está fuera de servicio y no entra en la conversión.
        fuera = services.sin_medidor_de_cabecera(ws, feeders)
        feeders = [f for f in feeders if f not in fuera]

        def convertir(ctx):
            if fuera:
                ctx.log(f"Sin medidor de cabecera, fuera de servicio y fuera de la conversión: {', '.join(fuera)}.")
            hecho = services.convert_group(
                ws, ctx, feeders, nombre, requested_feeders=feeders,
                estructura=estructura, tipo='sistema',
                reconstruir=({'pedidos': body.reconstruir, 'medidas_kw': body.medidas_kw, 'donantes': body.donantes}
                             if body.reconstruir else None))
            return {**hecho, 'sin_medidor_de_cabecera': fuera} if fuera and isinstance(hecho, dict) else hecho
        return submit(ws, 'convert_group', f'Sistema eléctrico {nombre}.dgs ({len(feeders)} alimentadores)', convertir)

    @app.post('/api/workspaces/{wid}/convert', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def convert(wid: str, body: SelectionIn) -> dict:
        ws = ws_or_404(wid)
        services.check_ready(ws)
        services.require_loaded(ws)
        if not body.all and not body.feeders:
            raise UserError('Seleccione al menos un alimentador, o convierta todos.')
        services.check_convert_options(ws)
        if body.unir:
            feeders = services.group_selection(ws, body.feeders, body.all)
            nombre = services.group_name(body.nombre, feeders)
            requested = feeders if body.all else body.feeders
            return submit(ws, 'convert_group', f'Unir {len(feeders)} alimentadores en {nombre}.dgs',
                          lambda ctx: services.convert_group(
                              ws, ctx, feeders, nombre, requested_feeders=requested))
        n = len(ws.inventory['feeders']) if body.all and ws.inventory else len(body.feeders)
        title = f'Convertir {"TODOS" if body.all else ""} {cuenta(n, "alimentador", "alimentadores")} a DGS'.replace('  ', ' ')
        return submit(ws, 'convert', title,
                      lambda ctx: services.convert(ws, ctx, body.feeders, body.all))

    # ------------------------------------------------------------ trabajos y registro
    @app.get('/api/jobs/{job_id}', response_model=JobRespuesta, response_model_exclude_unset=True)
    def get_job(job_id: str) -> dict:
        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, 'Trabajo no encontrado.')
        return job.public()

    @app.get('/api/jobs/{job_id}/registro')
    def registro_job(job_id: str, ultimas: int = Query(2000, ge=1, le=20000)) -> dict:
        """086:RF-9: el registro de un trabajo, también de uno interrumpido antes de reiniciar."""
        if jobs.get(job_id) is None:
            raise HTTPException(404, 'Trabajo no encontrado.')
        return {'job': job_id, 'lineas': jobs.registro(job_id, ultimas) or []}

    @app.post('/api/jobs/{job_id}/cancel', response_model=JobRespuesta, response_model_exclude_unset=True)
    def cancel_job(job_id: str) -> dict:
        job = jobs.cancel(job_id)
        if job is None:
            raise HTTPException(404, 'Trabajo no encontrado.')
        return job.public()

    @app.post('/api/jobs/{job_id}/reanudar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def reanudar_job(job_id: str) -> dict:
        """096:RF-9: el operador reanuda un trabajo interrumpido, cancelado o fallido con la misma petición, una vez.

        «Con proyecto» se reanuda sin rehacer las obras ya aplicadas: las que cumplen se conservan (098:RF-36) y lo ya
        medido se reutiliza (098:RF-52), así que sigue desde donde quedó."""
        from .jobs import CANCELLED, FAILED, INTERRUMPIDO

        job = jobs.get(job_id)
        if job is None:
            raise HTTPException(404, 'Trabajo no encontrado.')
        if job.status not in (FAILED, CANCELLED, INTERRUMPIDO):
            raise HTTPException(409, 'Solo se reanuda un trabajo interrumpido, cancelado o fallido.')
        if job.relanzado:
            raise HTTPException(409, 'Este trabajo ya se reanudó: siga el trabajo que lo continúa.')
        tipo, datos = (job.reanudar or {}).get('tipo'), dict((job.reanudar or {}).get('datos') or {})
        if tipo == 'con_proyecto':
            nuevo = _lanzar_con_proyecto(job.workspace_id, ObrasIn(**{**datos, 'rehacer_obras': False}),
                                         relanzado_de=job.id)
        elif tipo == 'recalibrar':
            nuevo = _lanzar_recalibrar(job.workspace_id, RecalibrarIn(**datos), relanzado_de=job.id)
        else:
            raise HTTPException(409, 'Este trabajo no guardó su petición: lance de nuevo la tarea desde su pestaña.')
        jobs.marcar_relanzado(job)
        return nuevo

    @app.get('/api/workspaces/{wid}/events')
    def events(wid: str, since: int = 0) -> list[dict]:
        return ws_or_404(wid).events.since(since)

    @app.websocket('/api/workspaces/{wid}/ws')
    async def events_ws(websocket: WebSocket, wid: str, since: int = 0) -> None:
        ws = store.get(wid)
        if ws is None:
            await websocket.close(code=4404)
            return
        await websocket.accept()
        # 001:RF-35: cada pestaña abierta tiene su WebSocket; el lanzador lo lee en /api/health.
        paginas['abiertas'] += 1
        libros_nuevos.pagina(wid, +1)                    # 104:RF-41: el espacio está abierto y sus libros se leen
        seq = since
        try:
            while True:
                batch = await asyncio.to_thread(ws.events.wait, seq, 15.0)
                if batch:
                    await websocket.send_json(batch)
                    seq = batch[-1]['seq']
                else:
                    await websocket.send_json([])  # latido: detecta conexiones muertas
        except (WebSocketDisconnect, RuntimeError):
            return
        finally:
            paginas['abiertas'] -= 1
            libros_nuevos.pagina(wid, -1)

    # ------------------------------------------------------------ salida
    def _safe_out(ws: Workspace, rel: str) -> Path:
        target = (ws.out_dir / rel).resolve()
        root = ws.out_dir.resolve()
        if target != root and root not in target.parents:
            raise HTTPException(400, 'Ruta fuera de la carpeta de salida.')
        return target

    @app.get('/api/workspaces/{wid}/outputs', response_model=list[ArchivoRespuesta], response_model_exclude_unset=True)
    def outputs(wid: str) -> list[dict]:
        ws = ws_or_404(wid)
        root = ws.out_dir
        if not root.is_dir():
            return []
        rows = []
        for path in sorted(root.rglob('*')):
            if not path.is_file() or any(p.startswith('.csg-stage-') for p in path.parts):
                continue
            try:
                st = path.stat()
            except FileNotFoundError:
                # El ``-wal`` de SQLite de la observación (spec 061) desaparece al cerrarse la
                # base: listado en el ``rglob``, ya no está en el ``stat`` (suite del
                # 2026-11-02, test_sin_georreferenciacion). Un fichero que se fue no se lista.
                continue
            rows.append({'path': path.relative_to(root).as_posix(), 'size': st.st_size,
                         'modified': st.st_mtime})
        return rows

    #: 108:RF-26, 107:RF-1: las carpetas de módulo que se escriben en la raíz del espacio, no en «salida/»: el VAD
    #: (``vad/``, vad/estudio.py) y el PIT (``expedientes_pit/``, pit/expediente.py).
    carpetas_de_modulo_en_raiz = ('vad', 'expedientes_pit')

    def _de_modulo_en_raiz(ws: Workspace, rel: str) -> Path | None:
        """El VAD y el PIT nombran sus salidas con la ruta desde la raíz del espacio. El recorrido en navegador real
        (108 T30) vio que esas descargas daban 404: se sirven aquí, sin salir de su carpeta; lo demás de la raíz, no."""
        partes = rel.replace('\\', '/').split('/', 1)
        if len(partes) < 2 or partes[0] not in carpetas_de_modulo_en_raiz:
            return None
        base = (Path(ws.root) / partes[0]).resolve()
        target = (Path(ws.root) / rel).resolve()
        return target if base in target.parents and target.is_file() else None

    @app.get('/api/workspaces/{wid}/files/{rel:path}')
    def get_file(wid: str, rel: str, download: bool = False) -> FileResponse:
        ws = ws_or_404(wid)
        path = _safe_out(ws, rel)
        if not path.is_file():
            path = _de_modulo_en_raiz(ws, rel) or path
        if not path.is_file():
            raise HTTPException(404, 'Fichero no encontrado.')
        media = 'text/html' if path.suffix.lower() == '.html' and not download else None
        # 086:RF-21: una página generada lleva dentro textos de la entrega; aislada, no llega a la API.
        cabeceras = {'Content-Security-Policy': politica_pagina_generada()} if media else None
        return FileResponse(path, media_type=media, headers=cabeceras,
                            filename=path.name if download or media is None else None)

    @app.post('/api/workspaces/{wid}/outputs/archive', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def outputs_archive(wid: str, body: FeedersIn) -> dict:
        from .operaciones_lentas import preparar_zip

        ws = ws_or_404(wid)
        source = ws.out_dir.resolve()
        wanted = tuple(body.feeders)
        return submit(ws, 'archive', 'Preparar descarga ZIP',
                      lambda ctx: preparar_zip(ws.id, source, wanted, ctx))

    @app.get('/api/workspaces/{wid}/outputs.zip')
    def outputs_zip(wid: str, background: BackgroundTasks, job: str = Query(...)) -> FileResponse:
        from .operaciones_lentas import retirar_zip

        ws_or_404(wid)
        item = jobs.get(job)
        if item is None or item.workspace_id != wid or item.kind != 'archive':
            raise HTTPException(404, 'Descarga no encontrada en este espacio.')
        path = getattr(item, '_archivo_zip', None)
        if item.status != 'done' or path is None:
            raise HTTPException(409, 'La descarga todavía no está preparada.')
        expected = (rutas_runtime().runtime / 'descargas' / wid / ('csg-job-' + job) / 'salida.zip').resolve()
        if path.resolve() != expected or path.is_symlink():
            raise HTTPException(409, 'La descarga no coincide con su trabajo.')
        if not path.is_file():
            raise HTTPException(410, 'Esta descarga ya fue entregada o expiró. Prepare una nueva.')
        background.add_task(retirar_zip, path, job, wid)
        return FileResponse(path, filename=item.result['nombre'], media_type='application/zip')

    # ------------------------------------------------------------ PowerFactory
    @app.post('/api/workspaces/{wid}/powerfactory/flow', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_flow(wid: str, body: FeedersIn) -> dict:
        ws = ws_or_404(wid)
        targets = services.powerfactory_targets(ws, body.feeders)
        services.check_powerfactory_flow(ws, targets)
        return submit(ws, 'powerfactory', f'DIgSILENT: import + flujo ({len(targets)})',
                      lambda ctx: services.powerfactory_flow(ws, ctx, targets))

    # ------------------------------------------------------------ cargas en DIgSILENT
    # Spec 004: un módulo aparte de la conversión. No pide entradas cargadas: la web
    # valida los libros y el guion decide en el proyecto de DIgSILENT (RF-1).
    temporales_subida = {}

    def _upload_tmp(ws: Workspace, upload: UploadFile, default: str) -> Path:
        manager = temporal_administrado(propietario=f'subida:{ws.id}')
        folder = manager.__enter__()
        name = Path(upload.filename or default).name
        suffix = Path(name).suffix.lower() or Path(default).suffix
        target = folder / ('entrada' + suffix)
        try:
            _save_upload(target, upload)
        except BaseException:
            manager.__exit__(*sys.exc_info())
            raise
        temporales_subida[target] = manager
        return target

    def _limpiar_upload(path: Path) -> None:
        manager = temporales_subida.pop(path, None)
        if manager is not None:
            manager.__exit__(None, None, None)

    def _json_form(texto: str | None, campo: str) -> dict | None:
        try:
            valor = json.loads(texto) if texto else None
        except ValueError as exc:
            raise HTTPException(422, f'{campo} no es JSON válido: {exc}') from exc
        if valor is not None and not isinstance(valor, dict):
            raise HTTPException(422, f'{campo} debe ser un objeto JSON.')
        return valor

    @app.get('/api/workspaces/{wid}/cargas/plantilla/{tipo}')
    def cargas_plantilla(wid: str, tipo: Literal['demandas', 'nuevas'],
                         format: Literal['xlsx', 'csv'] = 'xlsx') -> FileResponse:
        path = services.cargas_plantilla(ws_or_404(wid), tipo, format)
        return FileResponse(path, filename=path.name)

    @app.post('/api/workspaces/{wid}/powerfactory/projects', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_projects(wid: str) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'pf_projects', 'Leer proyectos de DIgSILENT',
                      lambda ctx: services.pf_projects(ws, ctx))

    # Spec 028, RF-9: escanear alimentadores antes de recalibrar (solo lectura).
    @app.post('/api/workspaces/{wid}/powerfactory/escanear', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_escanear(wid: str, body: EscaneoIn) -> dict:
        ws = ws_or_404(wid)
        quien = body.feeders[0] if len(body.feeders) == 1 else f'{len(body.feeders)} alim.'
        return submit(ws, 'pf_escaneo', f'Escanear {quien} · {body.project}',
                      lambda ctx: services.escanear_alimentadores(ws, ctx, body.project, body.feeders,
                                                                  body.anio, operacion=body.operacion))

    # 028:RF-49: los cambios del operador de otro proyecto de la misma red, en «Sin proyecto» de este.
    @app.post('/api/workspaces/{wid}/powerfactory/trasladar-operador', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def pf_trasladar_operador(wid: str, body: TrasladoOperadorIn) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'pf_traslado_operador', f'Trasladar cambios del operador · {body.project}',
                      lambda ctx: services.trasladar_operador(ws, ctx, body.project, body.cambios))

    @app.post('/api/workspaces/{wid}/powerfactory/actualizar-red', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def pf_actualizar_red(wid: str, body: ActualizarRedIn) -> dict:
        """022:RF-100 a RF-104: el proyecto ya importado toma por diferencias la red de la conversión activa."""
        ws = ws_or_404(wid)
        return submit(ws, 'pf_actualizar_red', f'Actualizar la red · {body.project}',
                      lambda ctx: services.actualizar_red(ws, ctx, body.project))

    # Spec 028, RF-21: recalibrar, aparte de la calibración inicial. Corre ``sistema_web.py``,
    # que usa el carril de DIgSILENT por la API: va en el carril del asistente, o se esperaría a sí mismo.
    @app.get('/api/workspaces/{wid}/demanda/recalibrar')
    def recalibrar_datos(wid: str, project: str) -> dict:
        """028:RF-21: los datos para recalibrar el proyecto. Que no se pueda (no salió de una conversión del espacio, o
        faltan sus libros) es un estado esperado al elegir un proyecto: 200 con «disponible» falso y su motivo, no un
        400 que el navegador apunta como error (lo vio F03 en la e2e de VINCULO). Lanzar el trabajo sigue siendo 400."""
        ws = ws_or_404(wid)
        try:
            return services.recalibrar_datos(ws, project)
        except UserError as exc:
            # «causa» es la clave estable para quien la lea; «motivo», el texto para el operador.
            return {'disponible': False, 'causa': 'no_recalibrable', 'motivo': str(exc)}

    @app.post('/api/workspaces/{wid}/demanda/recalibrar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def recalibrar(wid: str, body: RecalibrarIn) -> dict:
        return _lanzar_recalibrar(wid, body)

    def _lanzar_recalibrar(wid: str, body: RecalibrarIn, relanzado_de: str | None = None) -> dict:
        ws = ws_or_404(wid)
        base = services.recalibrar_datos(ws, body.project)          # 028:RF-23, antes de encolar
        solo = services.comprobar_solo_del_sistema(base, body.solo)  # 028:RF-42, también antes
        services.comprobar_maxima_de_la_cadena(base, body.cadena())  # 004:RF-131, antes de encolar
        return submit(ws, 'recalibrar', f'Recalibrar · {body.project}' + (f" · {', '.join(solo)}" if solo else ''),
                      lambda ctx: services.recalibrar_sistema(ws, ctx, body.project, body.periodo,
                                                              zonal=body.zonal, demanda_dir=body.demanda_dir,
                                                              transformadores=body.transformadores,
                                                              criterio_fijas=body.criterio_fijas, solo=solo,
                                                              maximo_mes=body.maximo_mes,
                                                              a_su_maxima=body.a_su_maxima,
                                                              cadena=body.cadena(),                  # 002:RF-52
                                                              demandas_sed=body.demandas_sed),       # 004:RF-135
                      relanzado_de=relanzado_de,
                      # 096:RF-5: con su petición se relanza solo si la web cae a medias.
                      reanudar={'tipo': 'recalibrar', 'datos': body.model_dump()})

    def _guion_vivo(wid: str) -> bool:
        """096:RF-6: el ``sistema_web.py`` de la ejecución anterior de la web, para este espacio, sigue vivo."""
        try:
            import psutil
        except ImportError:
            return False
        for proc in psutil.process_iter(['cmdline']):
            try:
                cmd = proc.info.get('cmdline') or []
            except Exception:  # noqa: BLE001 - un proceso que desaparece al mirarlo
                continue
            if any(str(c).endswith('sistema_web.py') for c in cmd) and wid in cmd:
                return True
        return False

    # 096:RF-6: dos comprobaciones concurrentes no admiten la misma recuperación dos veces.
    turno_relanzamiento = threading.Lock()
    intentados_automaticos: set[str] = set()
    recuperaciones_interrumpidas: dict[str, dict] = {}

    def relanzar_interrumpidos(*, automatico: bool = False) -> list[dict]:
        """096:RF-5 a RF-7: al arrancar, el último trabajo interrumpido de cada espacio, otra vez, solo y una vez."""
        lanzados = []
        with turno_relanzamiento:
            for viejo in jobs.reanudables():
                if automatico and viejo.id in intentados_automaticos:
                    continue
                tipo, datos = (viejo.reanudar or {}).get('tipo'), (viejo.reanudar or {}).get('datos') or {}
                if tipo != 'recalibrar' or store.get(viejo.workspace_id) is None or _guion_vivo(viejo.workspace_id):
                    continue
                intentados_automaticos.add(viejo.id)
                try:
                    nuevo = _lanzar_recalibrar(viejo.workspace_id, RecalibrarIn(**datos), relanzado_de=viejo.id)
                    lanzados.append(nuevo)
                    # Antes de admitir, una ruta ausente consumía para siempre la recuperación.
                    jobs.marcar_relanzado(viejo)
                    recuperaciones_interrumpidas[viejo.id] = {'estado': 'relanzado', 'trabajo': nuevo['id']}
                except Exception as exc:  # noqa: BLE001 - un relanzamiento que no se admite no impide arrancar
                    recuperaciones_interrumpidas[viejo.id] = {'estado': 'requiere_revision', 'motivo': str(exc)}
                    logging.getLogger(__name__).warning('No se relanzó %s: %s', viejo.id, exc)
                    ws = store.get(viejo.workspace_id)
                    if ws is not None:
                        ws.events.append('log', {'job': viejo.id, 'text':
                            f'El trabajo interrumpido sigue recuperable: {exc}. Revise la causa antes de reintentar.'})
        return lanzados

    async def vigilar_interrumpidos(detener: asyncio.Event) -> None:
        """096:RF-6: esperar al hijo del servidor anterior también después del arranque."""
        while not detener.is_set():
            try:
                await asyncio.wait_for(detener.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                if not detener.is_set():
                    await asyncio.to_thread(relanzar_interrumpidos, automatico=True)

    app.state.relanzar_interrumpidos = relanzar_interrumpidos
    app.state.vigilar_interrumpidos = vigilar_interrumpidos
    app.state.recuperaciones_interrumpidas = recuperaciones_interrumpidas

    @app.get('/api/workspaces/{wid}/powerfactory/escaneo')
    def pf_escaneo_guardado(wid: str) -> dict:
        return {'escaneo': ws_or_404(wid).escaneo}

    # Spec 018, RF-13: la última lista leída, sin abrir DIgSILENT (los trabajos no sobreviven
    # a un reinicio de la web).
    @app.get('/api/workspaces/{wid}/powerfactory/projects')
    def pf_projects_guardados(wid: str) -> dict:
        return services.pf_proyectos_guardados(ws_or_404(wid))

    # Spec 007, RF-40: el último ajuste aplicado guardado en disco, para la base.
    @app.get('/api/workspaces/{wid}/demanda/ajuste/ultimo')
    def ajuste_ultimo(wid: str, project: str, por_alimentador: bool = False) -> dict:
        ws = ws_or_404(wid)
        # 072:RF-33: con lo demás que ya consta en disco, para ir directo al estudio y al informe.
        respuesta = {'ajuste': services.ajuste_aplicado_en_disco(ws, project),
                     'avance': services.avance_en_disco(ws, project)}
        if por_alimentador:                     # 091:RF-42: la última calibración de cada alimentador, para el cuadre
            respuesta['por_alimentador'] = services.ultimo_informe_por_alimentador(ws, project)
        return respuesta

    # Spec 018, RF-10: usar la ejecución fuente con la que se aceptó el proyecto. Carril del
    # motor: cambia la ejecución activa, y una conversión en marcha escribe en ella.
    @app.post('/api/workspaces/{wid}/powerfactory/adoptar-fuente', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_adoptar_fuente(wid: str, body: VerificarIn) -> dict:
        ws = ws_or_404(wid)
        if not body.project.strip():
            raise HTTPException(422, 'Elija el proyecto de DIgSILENT.')
        return submit(ws, 'pf_adoptar_fuente', f'Usar la fuente de {body.project.strip()}',
                      lambda ctx: services.adoptar_fuente_del_vinculo(ws, body.project))

    # Spec 015, RF-1 a RF-14: verificar el «Caso base» del proyecto, repetible tras corregir.
    @app.post('/api/workspaces/{wid}/powerfactory/caso-base', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_verificar_base(wid: str, body: VerificarIn) -> dict:
        ws = ws_or_404(wid)
        if not body.project.strip():
            raise HTTPException(422, 'Elija el proyecto de DIgSILENT.')
        return submit(ws, 'pf_verificar_base', f'Verificar el Caso base · {body.project.strip()}',
                      lambda ctx: services.pf_verificar_base(ws, ctx, body.project, body.feeders))

    # Spec 008, RF-18: el flujo de carga con lo activo, antes de integrar cargas.
    @app.post('/api/workspaces/{wid}/powerfactory/verificar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pf_verificar(wid: str, body: VerificarIn) -> dict:
        ws = ws_or_404(wid)
        if not body.project.strip():
            raise HTTPException(422, 'Elija el proyecto de DIgSILENT.')
        return submit(ws, 'pf_verificar', f'Verificar la convergencia · {body.project.strip()}',
                      lambda ctx: services.pf_verificar(ws, ctx, body.project, body.feeders))

    @app.post('/api/workspaces/{wid}/lote/plan')
    def lote_plan(
        wid: str,
        project: str = Form(...),
        feeders: list[str] = Form(...),
        update_file: UploadFile | None = File(None),
        create_file: UploadFile | None = File(None),
        nueva: str | None = Form(None),
        economia: str | None = Form(None),
        ajuste_job_id: str | None = Form(None),
        # 016:RF-20, RF-73: a menos de esto de una barra, la carga se engancha en ella.
        minima_m: float | None = Form(None, ge=0, le=100_000),
        # 030:RF-29: una carga por cada año de ingreso, con nombre corto (iniciales, alimentador y año).
        por_parte_anual: bool = Form(False),
        # 042:RF-194: el proyecto nuevo verifica el bloque en «Cargas nuevas»; «Con proyecto» solo recibe obras.
        flujo_nuevo: bool = Form(False),
    ) -> dict:
        ws = ws_or_404(wid)
        eco = _json_form(economia, 'economia')
        una = _json_form(nueva, 'nueva')
        ajuste = _ajuste_aplicado(wid, ajuste_job_id)
        tmps: list[Path] = []
        try:
            upd = cre = None
            if update_file:
                upd = _upload_tmp(ws, update_file, 'demandas.xlsx')
                tmps.append(upd)
            if create_file:
                cre = _upload_tmp(ws, create_file, 'cargas_nuevas.xlsx')
                tmps.append(cre)
            return services.cargas_plan(ws, project, feeders, upd, cre, una, eco, ajuste,
                                        minima_m=minima_m, por_parte_anual=por_parte_anual, flujo_nuevo=flujo_nuevo)
        finally:
            for p in tmps:
                _limpiar_upload(p)

    def _cargas_job(wid: str, token: str, simular: bool) -> dict:
        ws = ws_or_404(wid)
        if token not in ws.cargas_planes:
            raise HTTPException(404, 'El plan ya no existe: vuelva a prepararlo.')
        plan = services.cargas_plan_de(ws, token)
        verbo = 'Simular' if simular else 'Aplicar'
        title = f"{verbo} cargas · {plan['project']} ({len(plan['feeders'])} alim.)"
        return submit(ws, 'cargas_simular' if simular else 'cargas_aplicar', title,
                      lambda ctx: services.cargas_ejecutar(ws, ctx, token, simular=simular))

    @app.post('/api/workspaces/{wid}/lote/{token}/simular', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def lote_simular(wid: str, token: str) -> dict:
        return _cargas_job(wid, token, True)

    @app.post('/api/workspaces/{wid}/lote/{token}/deshacer', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def lote_deshacer(wid: str, token: str) -> dict:
        """007:RF-38: borra lo que creó la aplicación de ese plan, como trabajo del carril de DIgSILENT."""
        ws = ws_or_404(wid)
        services.informe_de_aplicacion(ws, token)                                  # antes de encolar
        plan = services.plan_para_deshacer(ws, token)
        return submit(ws, 'cargas_deshacer', f"Deshacer cargas · {plan['project']}",
                      lambda ctx: services.cargas_deshacer(ws, ctx, token))

    @app.post('/api/workspaces/{wid}/lote/{token}/apply', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def lote_apply(wid: str, token: str) -> dict:
        return _cargas_job(wid, token, False)

    # ------------------------------------------------------------ demanda medida
    # Spec 004, RF-22 a RF-39: misma pestaña que las cargas (RF-40), sin entradas cargadas.
    @app.get('/api/workspaces/{wid}/demanda/medidores')
    def demanda_medidores(wid: str, alimentador: str = Query(...)) -> dict:
        return services.demanda_medidores(ws_or_404(wid), alimentador)

    @app.get('/api/workspaces/{wid}/demanda/sistema')
    def demanda_sistema(wid: str, project: str = Query(...), todos: bool = False) -> dict:
        # 022:RF-54: los alimentadores del sistema y sus medidores, para proponerlos todos;
        # 028:RF-24, con ``todos``, también los de un proyecto de uno o varios alimentadores.
        return {'sistema': services.sistema_del_proyecto(ws_or_404(wid), project, todos=todos)}

    @app.get('/api/workspaces/{wid}/demanda/alimentadores')
    def demanda_alimentadores(wid: str) -> dict:
        return services.demanda_alimentadores(ws_or_404(wid))

    @app.post('/api/workspaces/{wid}/demanda/cabecera/buscar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def demanda_cabecera(wid: str, body: DemandaMedidoresIn, proyectar: bool = Query(default=True)) -> dict:
        ws = ws_or_404(wid)
        pares = [(m.alimentador.strip(), m.medidor.strip()) for m in body.medidores if m.medidor.strip()]
        if not pares:
            raise HTTPException(422, 'Indique al menos un medidor.')
        if body.coincidente:                                                   # 070:RF-57
            services.comprobar_analisis_por_alimentadores(services.alimentadores_del_analisis(pares))
        return submit(ws, 'demanda_cabecera', f'Máxima de cabecera ({cuenta(len(pares), "medidor", "medidores")})',
                      lambda ctx: _proyeccion_tras_la_medicion(ws, ctx, {**services.demanda_cabecera(ws, ctx, pares, periodo=body.periodo,
                                                               instante=body.instante,
                                                               por_barra=body.por_barra,
                                                               centrales_tramo=body.centrales_tramo,
                                                               centrales_set=body.centrales_set,
                                                               coincidente=body.coincidente,
                                                               centrales=body.centrales,
                                                               sistema_60kv=body.sistema_60kv,
                                                               project=body.project,          # 039:RF-43
                                                               topes=body.topes or None),     # 022:RF-116
                                   'project': (body.project or '').strip() or None},   # 091:RF-14
                                                                   (body.project or '').strip() or None,
                                                                   services.alimentadores_del_analisis(pares), proyectar=proyectar))

    # 031:RF-40 a RF-42: tasas de crecimiento escritas a mano, antes de recalibrar. Usuario (2026-12-05): «si las
    # proyecciones no tienen todavía histórico sólido, debe haber la opción de ingresar en un campo de la web la tasa de
    # crecimiento a mano». Guardarlas no recalibra nada.
    @app.get('/api/demanda/tasas', response_model=TasasDemandaRespuesta)
    def demanda_tasas(space: str = Query(...), project: str = Query(...)) -> dict:
        return services.tasas_del_proyecto(ws_or_404(space), project)

    @app.put('/api/demanda/tasas', response_model=TasasDemandaRespuesta)
    def demanda_tasas_guardar(body: TasasManualesPeticion) -> dict:
        ws = ws_or_404(body.space)
        try:
            return services.guardar_tasas_del_proyecto(ws, body.project, alimentadores=body.alimentadores,
                                                       clientes=body.clientes, autor=body.autor)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc

    # 030:RF-21 a RF-27 (086:RF-159 a RF-163): «Recalibrar por año» en la calibración. Usuario (2026-12-05): «la nueva
    # recalibración se debe hacer desde la web, con los nuevos pronósticos máximos en cada año y con sus pronósticos de
    # clientes fijos». La web tiene estas rutas en un solo sitio (``RUTAS_POR_ANIO``, porAnio.ts).
    @app.get('/api/demanda/proyeccion', response_model=ProyeccionPorAnioRespuesta)
    def demanda_proyeccion(space: str = Query(...), project: str = Query(...),
                           estudio: Literal['corto_plazo', 'pide'] = 'corto_plazo') -> dict:
        try:
            return services.proyeccion_por_anio(ws_or_404(space), project, estudio, exigir_tasa=False)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/demanda/proyeccion/generar', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def demanda_proyeccion_generar(body: ProyeccionGenerarPeticion) -> dict:
        ws = ws_or_404(body.space)
        project = body.project.strip()
        if not project:
            raise HTTPException(422, 'Indique el proyecto.')
        return submit(ws, 'proyeccion_anual', f'Proyección anual · {project}',
                      lambda ctx: services.proyeccion_anual_del_proyecto(ws, ctx, project, []))

    @app.post('/api/demanda/recalibrar-anios', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def demanda_recalibrar_anios(body: RecalibrarAniosPeticion) -> dict:
        ws = ws_or_404(body.space)
        try:
            # 030:RF-25: lo pedido se comprueba antes de encolar; un año, caso o alimentador que no vale no lanza nada.
            seleccion = services.seleccion_por_anio(ws, body.project, body.estudio, body.anios, body.casos,
                                                    body.alimentadores)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc
        anios = seleccion['anios']
        titulo = (f"Recalibrar por año · {seleccion['project']} ({anios[0]}" + (f'–{anios[-1]}' if len(anios) > 1 else '')
                  + f", {cuenta(len(seleccion['alimentadores']), 'alimentador', 'alimentadores')})")
        return submit(ws, 'recalibrar_anios', titulo, lambda ctx: services.recalibrar_por_anios(ws, ctx, seleccion))

    # 118:RF-90: los años del PIDE en cadena, con obras solo donde no se cumple.
    @app.post('/api/pide/encadenar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pide_encadenar(body: PideEncadenarPeticion) -> dict:
        ws = ws_or_404(body.space)
        if body.solo_demanda:
            return submit(ws, 'pide_demanda', f'Demanda de los años · {body.project.strip()}',
                          lambda ctx: services.demanda_de_los_anios(ws, ctx, body.project, body.anios,
                                                                    body.alimentadores or None))
        return submit(ws, 'pide_encadenado', f'PIDE en cadena · {body.project.strip()}',
                      lambda ctx: services.pide_encadenado(ws, ctx, body.project, body.anios, body.alimentadores or None,
                                                           capex=body.capex, tipo_cambio=body.tipo_cambio,
                                                           desde_anio=body.desde_anio,
                                                           solo_igualar=body.solo_igualar))

    def _proyeccion_tras_la_medicion(ws, ctx, resultado, project: str | None = None, feeders=(),
                                     proyectar: bool = True):
        """031:RF-31: al cargar o indexar la medición y al calcular sus máximas, la proyección anual de los proyectos que
        no la tienen para esta medición, en su propio trabajo (carril del pronóstico), para que esté antes de calibrar.
        El usuario (2026-12-05): «los pronósticos deben ingresar antes de la calibración, para cada año en cada caso».
        Si no se puede encolar, se dice: la calibración la hará antes de empezar. Una recalibración pide que no se haga
        (031:RF-48): cada orden de Ica y de Pisco (2026-12-18) encolaba una que había que cancelar a mano."""
        if not proyectar:
            return resultado
        pendientes = services.proyecciones_pendientes(ws, ctx, project, feeders)
        if pendientes:
            try:
                trabajo = submit(ws, 'proyeccion_anual',
                                 f"Proyección anual · {', '.join(p['project'] for p in pendientes)}",
                                 lambda c: services.proyectar_lo_pendiente(ws, c, pendientes))
                ctx.log(f"Proyección anual con esta medición en el trabajo {trabajo['id']}.")  # 031:RF-31
            except HTTPException as exc:
                # 031:RF-31
                ctx.log(f'Proyección anual sin encolar ({exc.detail}): la calibración la hará antes de empezar.')
        return resultado

    @app.get('/api/workspaces/{wid}/demanda/centrales')
    def demanda_centrales(wid: str) -> dict:
        # 022:RF-88: las centrales térmicas (CT…) del libro, para decir dónde se conectan.
        return services.demanda_centrales_de_barra(ws_or_404(wid))

    @app.get('/api/workspaces/{wid}/demanda/cabecera/{job_id}/curva')
    def demanda_curva(wid: str, job_id: str, medidor: str = Query(...),
                      desde: datetime | None = None, hasta: datetime | None = None) -> dict:
        """Spec 006, RF-31 a RF-39: curva del registro del medidor, entera o por tramo."""
        if desde is not None and hasta is not None and desde > hasta:
            raise HTTPException(422, 'El inicio del tramo es posterior a su fin.')
        try:
            return services.demanda_curva(ws_or_404(wid), job_id, medidor, desde, hasta)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get('/api/workspaces/{wid}/demanda/medidores-externos')
    def demanda_medidores_externos(wid: str, red: list[str] = Query(default=[])) -> dict:
        """Spec 021, RF-26 y RF-27: medidores que no son de un alimentador de la red."""
        return services.demanda_medidores_externos(ws_or_404(wid), red)

    @app.get('/api/workspaces/{wid}/demanda/cabecera/{job_id}/central')
    def demanda_central(wid: str, job_id: str, alimentador: str = Query(...),
                        cabecera: str = Query(...), generacion: str = Query(...),
                        llegada: str = Query(...), salida: str = Query(...)) -> dict:
        """Spec 021, RF-28 a RF-34: máxima de demanda de un alimentador con central."""
        try:
            return services.demanda_central(
                ws_or_404(wid), job_id, alimentador=alimentador, cabecera=cabecera,
                generacion=generacion, llegada=llegada, salida=salida)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.get('/api/workspaces/{wid}/demanda/cabecera/{job_id}/central/curva')
    def demanda_curva_central(wid: str, job_id: str, alimentador: str = Query(...),
                              cabecera: str = Query(...), generacion: str = Query(...),
                              llegada: str = Query(...), salida: str = Query(...),
                              desde: datetime | None = None, hasta: datetime | None = None) -> dict:
        """Spec 021, RF-47 y RF-48: curva de la demanda de un alimentador con central."""
        if desde is not None and hasta is not None and desde > hasta:
            raise HTTPException(422, 'El inicio del tramo es posterior a su fin.')
        try:
            return services.demanda_curva_central(
                ws_or_404(wid), job_id, alimentador=alimentador, cabecera=cabecera,
                generacion=generacion, llegada=llegada, salida=salida, desde=desde, hasta=hasta)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    @app.post('/api/workspaces/{wid}/demanda/clientes/cruzar')
    def demanda_clientes(wid: str, body: DemandaClientesIn | None = None) -> dict:
        return services.demanda_clientes(ws_or_404(wid), body.alimentadores if body else None,
                                         periodo=body.periodo if body else None,
                                         maximas=body.maximas if body else None,
                                         criterio=body.criterio if body else None,
                                         criterio_por_alimentador=body.criterio_por_alimentador if body else None,
                                         a_su_maxima=body.a_su_maxima if body else None)

    # 039:RF-13, RF-15: la selección «a su máxima» de la tabla cruzada, guardada en el espacio.
    @app.put('/api/workspaces/{wid}/demanda/clientes/a-su-maxima')
    def demanda_a_su_maxima(wid: str, body: ASuMaximaIn) -> dict:
        return services.guardar_a_su_maxima(ws_or_404(wid), body.codigos)

    # 039:RF-26: correcciones del operador de los medidores de cabecera, en el espacio; el libro no se toca.
    @app.get('/api/workspaces/{wid}/demanda/cabecera/correccion')
    def demanda_correcciones_cabecera(wid: str) -> dict:
        return services.correcciones_cabecera(ws_or_404(wid))

    @app.put('/api/workspaces/{wid}/demanda/cabecera/correccion')
    def demanda_correccion_cabecera(wid: str, body: CorreccionCabeceraIn) -> dict:
        return services.registrar_correccion_cabecera(ws_or_404(wid), body.medidor, body.factor, body.absoluto,
                                                      body.desde, body.motivo)

    # 039:RF-23: correcciones fechadas del factor del medidor de un cliente, en el espacio; el libro no se toca.
    @app.get('/api/workspaces/{wid}/demanda/clientes/correccion-medidor', response_model=CorreccionesMedidorRespuesta)
    def demanda_correcciones_medidor(wid: str) -> dict:
        return services.correcciones_medidor(ws_or_404(wid))

    @app.put('/api/workspaces/{wid}/demanda/clientes/correccion-medidor', response_model=CorreccionesMedidorRespuesta)
    def demanda_correccion_medidor(wid: str, body: CorreccionMedidorIn) -> dict:
        return services.registrar_correccion_medidor(ws_or_404(wid), body.codigo, body.factor, body.desde, body.motivo)

    # 039:RF-5: las fijas con los dos criterios, frente a la cabecera y a la red simulada.
    @app.post('/api/workspaces/{wid}/demanda/clientes/comparar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def demanda_comparar_fijas(wid: str, body: CompararFijasIn) -> dict:
        ws = ws_or_404(wid)
        if not body.maximas:
            raise HTTPException(422, 'Busque antes la máxima de cabecera de los alimentadores.')
        feeders = [a.strip() for a in body.alimentadores if a.strip()] or list(body.maximas)
        return submit(ws, 'demanda_comparar_fijas',
                      f'Comparar los criterios de las fijas ({cuenta(len(feeders), "alimentador", "alimentadores")})',
                      lambda ctx: services.comparar_criterios_fijas(
                          ws, ctx, body.project, feeders, body.maximas, body.periodo))

    # Spec 006: ajuste de las demandas del alimentador a la máxima de cabecera.
    @app.post('/api/workspaces/{wid}/demanda/ajuste/plan')
    def ajuste_plan(wid: str, body: AjusteIn) -> dict:
        ws = ws_or_404(wid)
        job = jobs.get(body.job_id)
        if job is None or job.workspace_id != wid or job.kind != 'demanda_cabecera':
            raise HTTPException(404, 'No se encuentra la máxima buscada: vuelva a buscarla.')
        if not isinstance(job.result, dict):
            raise HTTPException(409, 'La máxima de cabecera todavía no ha terminado.')
        # 091:RF-15: en un proyecto recién importado se ofrecía la última máxima del espacio, de otro proyecto.
        de_otro = (job.result.get('project') or '').strip()
        if de_otro and de_otro != body.project.strip():
            raise HTTPException(409, f'Esa máxima se buscó para {de_otro}, no para {body.project.strip()}: búsquela '
                                     'con este proyecto elegido.')
        return services.ajuste_plan(ws, body.project, job.result.get('resultados') or [],
                                    body.medidor, body.tolerancia, body.medidores,
                                    body.desconectados, job_id=body.job_id,
                                    centrales={a: c.model_dump() for a, c in body.centrales.items()},
                                    tension_fuente_pu=body.tension_fuente_pu,
                                    tensiones_fuente=body.tensiones_fuente,
                                    completar_bancos=body.completar_bancos,
                                    transformadores_automaticos=body.transformadores_automaticos,
                                    transformadores_del_archivo=body.transformadores_del_archivo,
                                    barras=job.result.get('barras'),
                                    criterio_fijas=body.criterio_fijas,
                                    criterio_por_alimentador=body.criterio_por_alimentador,
                                    a_su_maxima=body.a_su_maxima, recalibrar_todo=body.recalibrar_todo,
                                    recalibrar_por_la_red=body.recalibrar_por_la_red,       # 022:RF-135
                                    crecimiento=body.crecimiento,
                                    proyecto_existente=body.proyecto_existente)       # 015:RF-79

    def _ajuste_job(wid: str, token: str, simular: bool) -> dict:
        ws = ws_or_404(wid)
        plan = ws.cargas_planes.get(token)
        if plan is None or plan.get('kind') != 'ajuste_cabecera':
            raise HTTPException(404, 'El plan del ajuste ya no existe: vuelva a prepararlo.')
        verbo = 'Simular' if simular else 'Ajustar'
        quien = plan['feeders'][0] if len(plan['feeders']) == 1 else f"{len(plan['feeders'])} alim."
        return submit(ws, 'ajuste_simular' if simular else 'ajuste_aplicar',
                      f"{verbo} {quien} a la máxima · {plan['project']}",
                      lambda ctx: services.ajuste_ejecutar(ws, ctx, token, simular=simular))

    @app.post('/api/workspaces/{wid}/demanda/ajuste/{token}/simular', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def ajuste_simular(wid: str, token: str) -> dict:
        return _ajuste_job(wid, token, True)

    @app.post('/api/workspaces/{wid}/demanda/ajuste/{token}/aplicar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def ajuste_aplicar(wid: str, token: str) -> dict:
        return _ajuste_job(wid, token, False)

    # Spec 020: transformadores nuevos de las SED fijas sobrecargadas y recalibración.
    @app.post('/api/workspaces/{wid}/demanda/ajuste/{token}/transformadores', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def ajuste_transformadores(wid: str, token: str, body: TransformadoresIn) -> dict:
        ws = ws_or_404(wid)
        plan = ws.cargas_planes.get(token)
        if plan is None or plan.get('kind') != 'ajuste_cabecera':
            raise HTTPException(404, 'El plan del ajuste ya no existe: vuelva a prepararlo.')
        # 020:RF-13, RF-14: se valida antes de encolar, para decirlo en el acto.
        pedidos = body.por_alimentador or {body.feeder: body.sed}
        if '' in pedidos:
            raise HTTPException(422, 'Indique el alimentador de las SED.')
        cambios = {f: services.ajuste_transformadores_pedido(ws, token, f, seds)
                   for f, seds in pedidos.items()}
        quien = next(iter(cambios)) if len(cambios) == 1 else f'{len(cambios)} alim.'
        return submit(ws, 'ajuste_transformadores',
                      f"Transformadores nuevos y calibración de {quien} · {plan['project']}",
                      lambda ctx: services.ajuste_transformadores_varios(ws, ctx, token, cambios))

    def _ajuste_aplicado(wid: str, job_id: str | None) -> dict | None:
        """El resultado del ajuste de la base (spec 007, RF-1; spec 011, RF-12).

        Solo uno de este espacio, terminado y aplicado: una simulación no deja variación.
        """
        if not job_id:
            return None
        if job_id.startswith('disco:'):
            # 007:RF-40: el ajuste de una sesión anterior, rehecho con sus informes.
            guardado = services.ajuste_aplicado_en_disco(
                ws_or_404(wid), None, job_id.removeprefix('disco:'))
            if guardado is None:
                raise HTTPException(404, 'No se encuentra el ajuste de la base: quite la base o vuelva a ajustar.')
            return guardado
        job = jobs.get(job_id)
        if job is None or job.workspace_id != wid:
            raise HTTPException(404, 'No se encuentra el ajuste de la base: quite la base o vuelva a ajustar.')
        if job.kind not in ('ajuste_aplicar', 'ajuste_transformadores'):   # 020:RF-28
            raise HTTPException(400, 'La base tiene que ser un ajuste aplicado, no una simulación.')
        if not isinstance(job.result, dict):
            raise HTTPException(409, 'El ajuste de la base todavía no ha terminado.')
        return job.result

    # ------------------------------------------------------------ obras y estudios (spec 011)
    @app.get('/api/perfil')
    def perfil_estado() -> dict:
        """086:RF-56: el perfil activo de la empresa, validado."""
        return services.perfil_estado()

    @app.post('/api/perfil')
    def perfil_guardar(perfil: UploadFile = File(...), estructura: UploadFile | None = File(None)) -> dict:
        """086:RF-56: carga el perfil de la empresa (y su estructura) desde la web; con errores no se guarda."""
        try:
            return services.perfil_guardar(perfil.file.read(5 * 1024 * 1024 + 1),
                                           estructura.file.read(50 * 1024 * 1024 + 1) if estructura else None)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/workspaces/{wid}/pide/fuentes', response_model=PideFuentesRespuesta)
    def pide_fuentes(wid: str, perfil: UploadFile = File(...), evaluacion: UploadFile = File(...),
                     corto_plazo: UploadFile = File(...)) -> dict:
        """072:RF-24: sube tres JSON sin abrir sus rutas anidadas."""
        ws = ws_or_404(wid)
        try:
            fuentes = services.pide_custodiar_fuentes(ws, perfil.file.read(20 * 1024 * 1024 + 1),
                evaluacion.file.read(20 * 1024 * 1024 + 1), corto_plazo.file.read(20 * 1024 * 1024 + 1))
            return PideFuentesRespuesta.model_validate(fuentes).model_dump()
        except (UserError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/workspaces/{wid}/pide', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pide_ejecutar(wid: str, body: PideIn) -> dict:
        ws = ws_or_404(wid)
        project = body.project.strip()
        if not project:
            raise HTTPException(422, 'Elija el proyecto de DIgSILENT.')
        feeders = body.feeders
        if body.modo == 'anual':
            if body.anual is None:
                raise HTTPException(422, 'PIDE anual: suba las fuentes e identifique el corto plazo y las obras.')
            try:
                plan = services.pide_preparar_anual(ws, project, feeders, body.anual.model_dump())
            except UserError as exc:
                raise HTTPException(422, str(exc)) from exc
            return submit(ws, 'pide', f'PIDE anual · {project}',
                          lambda ctx: services.pide_anual_ejecutar(ws, ctx, plan))
        if body.anual is not None:
            raise HTTPException(422, 'Seleccione el modo anual para usar sus fuentes y obras.')
        if body.plazo == 'largo_plazo' and body.implementar:                   # 072:RF-35
            raise HTTPException(422, 'El planeamiento de largo plazo plantea las obras; no las aplica en «Con proyecto».')
        del_perfil = services.anio_presentacion_del_perfil() if body.anio_presentacion is None else None
        anio_presentacion = body.anio_presentacion
        if anio_presentacion is None and del_perfil is None:
            # 072:RF-107: sin año escrito ni en el perfil, el siguiente al PIDE aprobado vigente (art. 11.1).
            try:
                anio_presentacion = services.anio_presentacion_del_antecedente(ws)
            except UserError as exc:
                raise HTTPException(422, str(exc)) from exc
        if body.plazo and anio_presentacion is None and del_perfil is None:
            raise HTTPException(422, 'Falta el año de presentación del estudio: escríbalo, declárelo en el perfil o '
                                     'registre el PIDE aprobado vigente.')  # spec 116
        if del_perfil is not None and not ANIO_PRESENTACION_MIN <= del_perfil <= ANIO_PRESENTACION_MAX:
            # 072:RF-36: el del perfil, con el mismo rango que el escrito; si no, el estudio saldría con años absurdos.
            raise HTTPException(422, f'El año de presentación del perfil ({del_perfil}) está fuera de '
                                     f'{ANIO_PRESENTACION_MIN}–{ANIO_PRESENTACION_MAX}: escriba el año aquí o '
                                     'corríjalo en el perfil.')
        titulo = {'largo_plazo': 'Plan de largo plazo', 'pide': 'PIDE'}.get(body.plazo or '', 'PIDE')
        return submit(ws, 'pide', f'{titulo} · {project}',
                      lambda ctx: services.pide_ejecutar(ws, ctx, project, feeders,
                          capex=services.capex_o_vigente(ws, body.capex), implementar=body.implementar,
                          anio_presentacion=anio_presentacion, formato_01=body.formato_01,
                          # 025:RF-67 (H4): solo si el operador lo envía; sin él, la llamada es la de siempre (072:RF-18).
                          **({'tipo_cambio': body.tipo_cambio} if body.tipo_cambio is not None else {}),
                          **({'plazo': body.plazo} if body.plazo else {})))

    @app.get('/api/planeamiento/tipos')
    def planeamiento_tipos(anio_presentacion: int | None = Query(None, ge=ANIO_PRESENTACION_MIN,
                                                                 le=ANIO_PRESENTACION_MAX)) -> dict:
        """072:RF-29 a RF-32, RF-37: corto plazo, PIDE y largo plazo, con su horizonte, obras y entregables.

        072:RF-36: con el rango del año de presentación, el mismo que valida «Planificar», para que la web no lo copie.
        """
        try:
            tipos = services.planeamiento_tipos(anio_presentacion)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc
        return tipos | {'anio_presentacion_rango': {'min': ANIO_PRESENTACION_MIN, 'max': ANIO_PRESENTACION_MAX}}

    @app.get('/api/workspaces/{wid}/pide/procedimiento')
    def pide_procedimiento(wid: str, project: str = '', tipo: Literal['pide', 'largo_plazo'] = 'pide',
                           anio_presentacion: int | None = Query(None, ge=ANIO_PRESENTACION_MIN,
                                                                 le=ANIO_PRESENTACION_MAX)) -> dict:
        """072:RF-104, RF-107 a RF-109: los pasos de la norma del PIDE (de la biblioteca normativa), cada uno con su
        artículo, sus formatos y lo que el espacio ya tiene o le falta; solo lee."""
        ws = ws_or_404(wid)
        try:
            return services.pide_procedimiento(ws, project, anio_presentacion, tipo)
        except UserError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post('/api/workspaces/{wid}/digital-twin/aprender', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def gemelo_aprender(wid: str, body: dict[str, Any]) -> dict:
        """Aprendizaje activo en una copia del proyecto (spec 024, T10)."""
        ws = ws_or_404(wid)
        project = str(body.get('project') or '').strip()
        if not project:
            raise HTTPException(422, 'Elija el proyecto de DIgSILENT.')
        return submit(ws, 'gemelo_aprender', f'Gemelo · aprender · {project}',
                      lambda ctx: services.gemelo_aprender(
                          ws, ctx, project, [str(f) for f in body.get('feeders') or []],
                          n=int(body.get('n') or 20), segundos=body.get('segundos'),
                          caso=str(body.get('caso') or 'sin_proyecto'),
                          equilibrado=bool(body.get('equilibrado'))))

    @app.post('/api/workspaces/{wid}/digital-twin/temporal', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def gemelo_temporal(wid: str, body: dict[str, Any]) -> dict:
        """Gemelo temporal del mes con las curvas de cabecera (spec 024, T12)."""
        ws = ws_or_404(wid)
        # 046:RF-23, RF-24: el pronóstico de cabecera o de clientes, solo si se pide expresamente.
        if body.get('modo') == 'pronostico':
            return submit(ws, 'gemelo_pronostico', 'Gemelo · pronóstico de demanda',
                          lambda ctx: services.gemelo_pronostico(ws, ctx, body))
        alimentadores = {str(k): str(v) for k, v in (body.get('alimentadores') or {}).items()}
        if not body.get('job_id') or not alimentadores:
            raise HTTPException(422, 'Indique la búsqueda de la máxima y los medidores de los alimentadores.')
        return submit(ws, 'gemelo_temporal', 'Gemelo temporal del mes',
                      lambda ctx: services.gemelo_temporal(
                          ws, ctx, str(body['job_id']), alimentadores, barra=body.get('barra'),
                          sin_medidor={str(k): float(v) for k, v in (body.get('sin_medidor') or {}).items()},
                          fijas_kw={str(k): float(v) for k, v in (body.get('fijas_kw') or {}).items()},
                          perdidas_pct=float(body.get('perdidas_pct') or 0.0),
                          umbral_pct=float(body.get('umbral_pct') or 10.0)))

    @app.post('/api/workspaces/{wid}/digital-twin/entrenar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def gemelo_entrenar(wid: str, body: dict[str, Any] | None = None) -> dict:
        """024:RF-39: reentrenar la PINN en otro proceso, también desde el asistente."""
        ws = ws_or_404(wid)
        forzar = bool((body or {}).get('forzar'))
        return submit(ws, 'gemelo_entrenar', 'Gemelo · reentrenar la PINN',
                      # 086:RF-129: el trabajo es solo entrenar: sin GPU o con error, falla con su motivo.
                      lambda ctx: services.gemelo_entrenar(ws, ctx, forzar=forzar, estricto=True))

    @app.post('/api/workspaces/{wid}/digital-twin/evaluar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def gemelo_evaluar(wid: str) -> dict:
        """024:RF-74: cuánto se apartan de DIgSILENT el modelo y la física."""
        ws = ws_or_404(wid)
        return submit(ws, 'gemelo_evaluar', 'Gemelo · evaluar', lambda ctx: services.gemelo_evaluar(ws, ctx))

    @app.post('/api/workspaces/{wid}/digital-twin/deriva', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def gemelo_deriva(wid: str) -> dict:
        """027:RF-22, RF-23: deriva por familia y si conviene reentrenar."""
        ws = ws_or_404(wid)
        return submit(ws, 'gemelo_deriva', 'Gemelo · revisar la deriva', lambda ctx: services.gemelo_deriva(ws, ctx))

    @app.post('/api/modelos/{modelo}/volver')
    def volver_al_modelo_anterior(modelo: str) -> dict:
        """027:RF-24: volver al modelo anterior del gemelo o del asistente."""
        return services.volver_al_modelo_anterior(modelo)

    # ------------------------------------------------------------ agente (spec 027, RF-43)
    @app.post('/api/workspaces/{wid}/agente/proyecto', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def agente_proyecto(wid: str, body: AgenteProyectoIn, request: Request) -> dict:
        ws = ws_or_404(wid)
        base = str(request.base_url).rstrip('/')
        datos = _datos_del_proyecto(body)
        lista = services.agente_proyecto_lista(ws, datos, body.reiniciar)
        if lista['confirmacion'] != body.confirmacion:                # 067:RF-39
            raise HTTPException(409, 'La lista de etapas cambió desde que se mostró: revísela y confirme de nuevo.')
        trabajo = submit(ws, 'agente_proyecto', f'Agente · proyecto desde cero · {body.sistema}',
                         lambda ctx: services.agente_proyecto(ws, ctx, datos, base, getattr(app.state, 'asistente_http', None),
                                                              reiniciar=body.reiniciar))
        services.agente_proyecto_anotar(ws, datos, lista)
        return trabajo

    def _datos_del_proyecto(body: AgenteProyectoListaIn) -> dict:
        return {k: v for k, v in body.model_dump().items()
                if k not in ('reiniciar', 'confirmacion') and v not in (None, '', {})}

    @app.post('/api/workspaces/{wid}/agente/proyecto/lista')
    def agente_proyecto_lista(wid: str, body: AgenteProyectoListaIn) -> dict:
        """067:RF-37: lo que hará el proyecto entero, antes del único clic; solo lee."""
        return services.agente_proyecto_lista(ws_or_404(wid), _datos_del_proyecto(body), body.reiniciar)

    # ------------------------------------------------------------ asistente (spec 026)
    @app.get('/api/workspaces/{wid}/asistente/monitor')
    def asistente_monitor(wid: str,limite: int=Query(50,ge=1,le=200)) -> dict:
        ws=ws_or_404(wid)
        result = services.asistente_monitor(ws,[j.public() for j in jobs.list(wid)],limite=limite,
            errores=[errores_observacion[wid]] if wid in errores_observacion else [])
        result['retencion'] = retencion.estado()
        return result

    def _asistente_job(ws: Workspace, plan_id: str, request: Request) -> dict:
        base = str(request.base_url).rstrip('/')
        http = getattr(app.state, 'asistente_http', None)
        plan = services.asistente_plan(ws, plan_id)['plan']
        if plan.tarea == 'cancelar_trabajo':                                   # 070:RF-33
            return submit(ws, 'asistente_control', f'Asistente · {plan.tarea}',
                          lambda ctx: services.asistente_cancelar(ws, ctx, plan_id, jobs.cancel))
        return submit(ws, 'asistente', f'Asistente · {plan.tarea}',
                      lambda ctx: services.asistente_ejecutar(ws, ctx, plan_id, base, http))

    @app.post('/api/workspaces/{wid}/asistente/orden', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def asistente_orden(wid: str, body: AsistenteOrdenIn, request: Request) -> dict:
        """065:RF-18: interpretar puede cargar modelos o consultar el LLM; va en cola."""
        ws = ws_or_404(wid)
        if not body.texto.strip() or len(body.texto) > 2000:
            raise HTTPException(422, 'Escriba una orden de entre 1 y 2000 caracteres.')
        base = str(request.base_url).rstrip('/')
        http = getattr(app.state, 'asistente_http', None)

        def interpret(ctx):
            ctx.check_cancel()
            ctx.progress(0, 1, 'Interpretar la orden')
            result = services.asistente_orden(ws, body.texto, [j.public() for j in jobs.list(ws.id)])
            ctx.check_cancel()
            plan = result['plan']
            # 085:RF-31, RF-32: nunca por la confianza del modelo; solo lo que el plan declara que no espera al operador.
            if plan['listo'] and plan['modo'] != 'consulta' and not plan['espera_confirmacion']:
                # El trabajo actual aún ocupa el carril. La cola admite el siguiente
                # paso automático; no se espera a él ni se bloquea a sí misma.
                result['trabajo'] = jobs.submit(
                    ws.id, 'asistente', f"Asistente · {plan['tarea']}",
                    lambda child: services.asistente_ejecutar(ws, child, plan['id'], base, http)).public()
            ctx.progress(1, 1, 'Orden interpretada')
            if plan.get('tarea') == 'pregunta':
                _programar_vectores(ws)
            return result

        # 070:RF-33: con el carril del asistente ocupado daría 409 justo cuando se quiere parar lo que corre.
        return submit(ws, 'asistente_interpretar', 'Interpretar la orden', interpret,
                      lane='control' if services.es_orden_de_cancelar(body.texto) else 'asistente')

    @app.post('/api/workspaces/{wid}/asistente/director', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def asistente_director(wid: str, body: AsistenteDirectorIn) -> dict:
        """114:RF-121: el director propone la tarea siguiente con el LLM local; consulta el LLM, así que va en cola
        (065:RF-18). Lo propuesto queda como plan del asistente que espera al operador: aquí no se ejecuta nada."""
        ws = ws_or_404(wid)

        def dirigir(ctx):
            ctx.check_cancel()
            ctx.progress(0, 1, 'Director de los agentes')
            result = services.asistente_director(ws, body.proyecto, body.alimentadores, body.hechas, body.modo)
            de_quien = {'llm': 'el modelo de lenguaje', 'autocorreccion': 'el modelo, tras corregirse',
                        'secuencia': 'la secuencia del conversor'}[result['decision']['origen']]
            ctx.log(f"Director: propone «{result['decision']['tarea'] or 'nada'}», según {de_quien}.")
            ctx.progress(1, 1, 'Paso siguiente propuesto')
            return result

        return submit(ws, 'asistente_interpretar', 'Director de los agentes', dirigir, lane='asistente')

    @app.post('/api/workspaces/{wid}/asistente/agente-operacion', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def asistente_agente_operacion(wid: str, body: AgenteOperacionIn) -> dict:
        """114:RF-185: el paso siguiente que propone el agente de operación; aquí no se ejecuta nada."""
        from . import agente_sombra

        ws = ws_or_404(wid)

        def proponer(ctx):
            ctx.progress(0, 1, 'Agente de operación')
            result = agente_sombra.agente_operacion(ws, body.entregable, body.proyecto)
            ctx.progress(1, 1, 'Paso siguiente propuesto')
            return result

        return submit(ws, 'asistente_interpretar', 'Agente de operación', proponer, lane='asistente')

    @app.post('/api/workspaces/{wid}/jobs/{job_id}/arreglo', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def asistente_arreglo(wid: str, job_id: str) -> dict:
        """114:RF-186: el arreglo del código que hizo fallar un trabajo, en una rama aparte que revisa el operador."""
        ws, job = ws_or_404(wid), jobs.get(job_id)
        if job is None or job.workspace_id != ws.id:
            raise HTTPException(404, 'Trabajo no encontrado.')
        if job.status != 'failed':
            raise HTTPException(409, 'Solo se arregla un trabajo que falló.')
        lineas = jobs.registro(job_id, 400) or []
        return submit(ws, 'asistente_mejora', f'Asistente · arreglo de «{job.title}»',
                      lambda ctx: services.agente_arreglar(ctx, lineas), lane='asistente')

    def _programar_vectores(ws: Workspace) -> None:
        """047:RF-22: la pregunta ya tiene respuesta con lo que hay; lo que falte, detrás y sin pedirlo.
        Solo el servidor real: las pruebas crean la app a cientos y no deben usar Ollama por su cuenta."""
        if os.environ.get('CSG_ASISTENTE_VECTORES') != '1':                     # 086:RF-15: en las dos ediciones
            return
        if any(j.kind == 'asistente_indice' and j.status not in FINISHED for j in jobs.list()):
            return
        try:
            if not services.asistente_vectores_pendientes():
                return
        except (OSError, ValueError):                                  # sin vectores se sigue con BM25 (RF-25)
            return

        def ceder() -> bool:
            return any(j.lane == 'asistente' and j.kind != 'asistente_indice' and j.status not in FINISHED
                       for j in jobs.list())

        jobs.submit(ws.id, 'asistente_indice', 'Asistente · vectores del índice',
                    lambda ctx: services.asistente_calcular_vectores(ctx, ceder))

    @app.get('/api/workspaces/{wid}/asistente/planes')
    def asistente_planes(wid: str) -> dict:
        """067:RF-13, RF-19: los planes que esperan confirmación, también tras un reinicio."""
        return services.asistente_planes_guardados(ws_or_404(wid))

    @app.get('/api/workspaces/{wid}/asistente/memoria')
    def asistente_memoria(wid: str) -> dict:
        """027:RF-75: la conversación que el asistente recuerda en el espacio, con sus topes."""
        return services.asistente_memoria(ws_or_404(wid))

    @app.post('/api/workspaces/{wid}/asistente/memoria/olvidar')
    def asistente_olvidar(wid: str) -> dict:
        """027:RF-75: el operador borra la conversación del espacio."""
        return services.asistente_olvidar(ws_or_404(wid))

    @app.post('/api/workspaces/{wid}/asistente/{plan_id}/confirmar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def asistente_confirmar(wid: str, plan_id: str, request: Request) -> dict:
        """026:RF-8, RF-10: el plan confirmado, por las rutas y trabajos de la web.

        070:RF-90: la confirmación es el clic del operador en el navegador (su cookie); un programa con el token de la web
        o un ``Bearer`` (el ejecutor del asistente, una herramienta, un cliente que obedece a un documento) no confirma."""
        ws = ws_or_404(wid)
        if (request.headers.get(sesion_web.CABECERA_TOKEN)
                or request.headers.get('authorization', '').lower().startswith('bearer')):
            raise HTTPException(403, 'El plan del asistente lo confirma el operador en la web: un programa con el token '
                                     'de la web no confirma planes.')
        plan = services.asistente_plan(ws, plan_id)['plan']
        if not plan.listo:
            raise HTTPException(422, 'El plan no está completo: ' + '; '.join(plan.faltan))
        services.asistente_confirmado_por_operador(ws, plan_id)
        return _asistente_job(ws, plan_id, request)

    @app.post('/api/workspaces/{wid}/asistente/{plan_id}/corregir')
    def asistente_corregir(wid: str, plan_id: str, body: AsistenteCorregirIn) -> dict:
        """026:RF-15, RF-19: la corrección es un plan nuevo y un ejemplo para aprender."""
        return services.asistente_corregir(ws_or_404(wid), plan_id, tarea=body.tarea, datos=body.datos,
                                           tipo_informe=body.tipo_informe, subtipo=body.subtipo)

    @app.post('/api/workspaces/{wid}/asistente/{plan_id}/rechazar')
    def asistente_rechazar(wid: str, plan_id: str) -> dict:
        """027:RF-35: el operador rechaza el plan (penalización)."""
        return services.asistente_rechazar(ws_or_404(wid), plan_id)

    @app.get('/api/asistente/registro')
    def asistente_registro() -> dict:
        """026:RF-28, RF-31: órdenes, decisiones, mejoras, consultas a internet, suite y avisos."""
        return services.asistente_registro()

    @app.get('/api/asistente/modelos')
    def asistente_modelos() -> dict:
        """043:RF-8 — estados respaldados por informes y candidatos íntegros."""
        return services.asistente_estado_modelos()

    @app.get('/api/asistente/aprendizaje', response_model=EstadoAprendizajeRespuesta)
    def asistente_aprendizaje() -> dict:
        """050:RF-10: fases observadas del ciclo común, sin iniciar entrenamientos."""
        from ...aplicacion.aprendizaje_continuo import estado_aprendizaje
        from ...aplicacion.asistente import almacen
        return estado_aprendizaje(almacen.ruta('aprendizaje'))

    @app.post('/api/asistente/aprendizaje/{clave}/cancelar', response_model=CancelacionAprendizajeRespuesta)
    def asistente_aprendizaje_cancelar(clave: str) -> dict:
        """050:RF-4: pide cancelar entre etapas; no declara una etapa terminada."""
        from ...aplicacion.aprendizaje_continuo import cancelar_ciclo, CicloBloqueado
        from ...aplicacion.asistente import almacen
        try:
            solicitada = cancelar_ciclo(almacen.ruta('aprendizaje'), clave)
        except CicloBloqueado as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'solicitada': solicitada, 'mensaje': (
            'Cancelación solicitada: la etapa en curso termina y no empieza la siguiente.'
            if solicitada else 'Este ciclo ya no está en curso.')}

    # 026:RF-49: lo aprendido del operador llega al operador; lo promueve él, con su previa y una confirmación de un
    # solo uso (el patrón de la nube, 109:RF-15), y nunca un programa con el token de la web.
    from ...adaptadores.salida.nube import Confirmaciones as _Confirmaciones, Rechazo as _Rechazo
    confirmaciones_aprendido = _Confirmaciones()

    def _solo_operador_aprendido(request: Request) -> None:
        if (request.headers.get(sesion_web.CABECERA_TOKEN)
                or request.headers.get('authorization', '').lower().startswith('bearer')):
            raise HTTPException(403, 'Lo aprendido lo promueve el operador desde la web: el asistente y los programas '
                                     'no promueven nada.')

    @app.get('/api/asistente/aprendido', response_model=AprendidoRespuesta)
    def asistente_aprendido() -> dict:
        """026:RF-49: el candidato con su evaluación y sus puertas, lo que está en uso y si se puede promover."""
        return services.asistente_aprendido()

    @app.post('/api/asistente/aprendido/previa', response_model=AprendidoPreviaRespuesta)
    def asistente_aprendido_previa(request: Request) -> dict:
        """026:RF-49: lo que se promovería, con la confirmación de un solo uso para ese candidato; no promueve."""
        _solo_operador_aprendido(request)
        estado = services.asistente_aprendido()
        if not estado['candidato']:
            raise HTTPException(409, estado['motivo'])
        return {**estado, 'confirmacion': confirmaciones_aprendido.emitir(
            '_asistente', 'promover_aprendido', estado['candidato']['huella'])}

    @app.post('/api/asistente/aprendido/promover', response_model=AprendidoRespuesta)
    def asistente_aprendido_promover(body: PromoverAprendidoPeticion, request: Request) -> dict:
        """026:RF-49: promueve el candidato revisado; falla con su motivo (sin confirmar, puertas, huella)."""
        _solo_operador_aprendido(request)
        try:
            confirmaciones_aprendido.consumir(body.confirmacion, '_asistente', 'promover_aprendido', body.huella)
        except _Rechazo as exc:
            raise HTTPException(409, str(exc).replace('el envío', 'lo aprendido')) from exc
        try:
            return services.asistente_promover_aprendido(body.huella, 'operador (sesión del navegador)')
        except UserError as exc:
            raise HTTPException(409, str(exc)) from exc

    # 113: entrenar en Colab Pro es una opción del local (RF-16); los datos salen solo con la confirmación del operador,
    # de un solo uso y desde el navegador, como lo aprendido (RF-4).
    confirmaciones_colab = _Confirmaciones()

    def _solo_operador_colab(request: Request) -> None:
        if (request.headers.get(sesion_web.CABECERA_TOKEN)
                or request.headers.get('authorization', '').lower().startswith('bearer')):
            raise HTTPException(403, 'Los datos salen a Colab solo desde la web, con la confirmación del operador.')

    @app.get('/api/entrenamiento/colab', response_model=ColabEstadoRespuesta)
    def colab_estado() -> dict:
        """113:RF-16: dónde se puede entrenar; sin Drive, solo en este equipo."""
        return services.colab_estado()

    @app.post('/api/entrenamiento/colab/preparar',
              response_model=ColabPreviaRespuesta | ColabPaqueteRespuesta)
    def colab_preparar(body: ColabPrepararPeticion, request: Request) -> dict:
        """113:RF-4: sin confirmación, la previa con su confirmación; con ella, el paquete en Drive y el enlace."""
        _solo_operador_colab(request)
        clave = f'{body.familia}|{body.dataset}'
        try:
            if body.confirmacion is None:
                previa = services.colab_previa(body.familia, body.dataset)
                return {**previa, 'confirmacion': None if previa['prohibidos'] else
                        confirmaciones_colab.emitir('_colab', 'preparar', clave)}
            confirmaciones_colab.consumir(body.confirmacion, '_colab', 'preparar', clave)
            return services.colab_preparar(body.familia, body.dataset)
        except _Rechazo as exc:
            raise HTTPException(409, str(exc).replace('el envío', 'el paquete')) from exc
        except UserError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post('/api/entrenamiento/colab/traer', response_model=ColabTraerRespuesta)
    def colab_traer(request: Request) -> dict:
        """113:RF-10, RF-11: trae los candidatos que cuadran sin activarlos; su puerta es la local."""
        _solo_operador_colab(request)
        try:
            return services.colab_traer()
        except UserError as exc:
            raise HTTPException(409, str(exc)) from exc

    # 113:RF-24 a RF-32 (orden del usuario del 2026-11-28): una fila por familia con su dataset resuelto, sin rutas.
    # El botón pide la previa con su confirmación de un solo uso y la gasta en el mismo clic (RF-29): la confirmación
    # sigue siendo del operador y del navegador, nunca de un programa.
    @app.get('/api/workspaces/{wid}/entrenamiento/colab', response_model=ColabPanelRespuesta)
    def colab_panel(wid: str) -> dict:
        """113:RF-24, RF-28, RF-32: las familias con su dataset o lo que les falta, y el enlace del cuaderno."""
        from . import entrenar_colab
        return entrenar_colab.estado(ws_or_404(wid))

    def _clave_fila(wid: str, body: ColabFilaPeticion) -> str:
        otros = ','.join(sorted({o.strip() for o in body.otros if o.strip()}))   # 113:RF-129: la confirmación es de
        return f'{wid}|{body.familia}|{(body.proyecto or "").strip()}|{otros}'  # este paquete, con sus proyectos

    @app.post('/api/workspaces/{wid}/entrenamiento/colab/previa', response_model=ColabPreviaFilaRespuesta)
    def colab_previa_fila(wid: str, body: ColabFilaPeticion, request: Request) -> dict:
        """113:RF-31: qué sale y qué no, sin subir nada, con la confirmación que gasta «Entrenar en Colab» (RF-129)."""
        from . import entrenar_colab
        _solo_operador_colab(request)
        ws = ws_or_404(wid)
        try:
            previa = entrenar_colab.previa(ws, body.familia, body.proyecto, body.otros)
        except UserError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {**previa, 'confirmacion': confirmaciones_colab.emitir('_colab', 'preparar_fila',
                                                                      _clave_fila(wid, body))}

    @app.post('/api/workspaces/{wid}/entrenamiento/colab/preparar', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def colab_preparar_fila(wid: str, body: ColabFilaPeticion, request: Request) -> dict:
        """113:RF-29: con la confirmación de la previa, un trabajo que resuelve el dataset y deja el paquete en Drive."""
        from . import entrenar_colab
        _solo_operador_colab(request)
        ws = ws_or_404(wid)
        if not body.confirmacion:
            raise HTTPException(409, 'Falta la confirmación: pulse «Entrenar en Colab».')
        try:
            entrenar_colab.previa(ws, body.familia, body.proyecto, body.otros)   # lo que falta, antes de encolar
            confirmaciones_colab.consumir(body.confirmacion, '_colab', 'preparar_fila', _clave_fila(wid, body))
        except _Rechazo as exc:
            raise HTTPException(409, str(exc).replace('el envío', 'el paquete')) from exc
        except UserError as exc:
            raise HTTPException(409, str(exc)) from exc
        titulo = entrenar_colab.TITULOS.get(body.familia, body.familia)
        return submit(ws, 'colab_preparar', f'Colab · {titulo}',
                      lambda ctx: entrenar_colab.preparar(ws, ctx, body.familia, body.proyecto, body.otros))

    @app.post('/api/workspaces/{wid}/entrenamiento/colab/dataset_regulatorio', status_code=202,
              response_model=JobRespuesta, response_model_exclude_unset=True)
    def colab_dataset_regulatorio(wid: str) -> dict:
        """113:RF-163: construye el dataset regulatorio desde los informes de la supervisión del PIT, en la web."""
        from . import entrenar_colab
        ws = ws_or_404(wid)
        if entrenar_colab.informes_de_supervision() is None:
            raise HTTPException(409, 'No hay informes de la supervisión del PIT en la carpeta de fuentes normativas.')
        return submit(ws, entrenar_colab.TIPO_DATASET_REGULATORIO, 'Colab · dataset regulatorio',
                      lambda ctx: entrenar_colab.construir_dataset_regulatorio(ctx))

    @app.get('/api/asistente/aceptacion')
    def asistente_aceptacion() -> dict:
        """047:RF-16 / RF-17 — propuestas materializadas y observaciones reales separadas."""
        from ...aplicacion.asistente.aceptacion import estado_aceptacion
        return estado_aceptacion()

    @app.post('/api/workspaces/{wid}/asistente/entrenar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def asistente_entrenar(wid: str) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'asistente_entrenar', 'Asistente · reentrenar',
                      lambda ctx: services.asistente_entrenar(ws, ctx))

    @app.post('/api/workspaces/{wid}/asistente/mejoras/libreria', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def asistente_libreria(wid: str, body: AsistenteLibreriaIn) -> dict:
        """026:RF-32: la ficha de una librería en una rama aparte, que nunca se fusiona sola."""
        ws = ws_or_404(wid)
        return submit(ws, 'asistente_mejora', f'Asistente · propuesta de {body.paquete}',
                      lambda ctx: services.asistente_proponer_libreria(ws, ctx, body.paquete, body.motivo))

    @app.post('/api/asistente/mejoras/{propuesta_id}/decision')
    def asistente_decision(propuesta_id: str, body: AsistenteDecisionIn) -> dict:
        """026:RF-28: lo que el operador decidió de una propuesta."""
        return services.asistente_decision_mejora(propuesta_id, body.decision, body.comentario)

    @app.get('/api/asistente/internet/dominios')
    def asistente_dominios() -> dict:
        """026:RF-50: los dominios que el asistente puede leer: los del programa y los que añadió el operador."""
        return services.asistente_dominios_internet()

    @app.post('/api/asistente/internet/dominios')
    def asistente_dominio_nuevo(body: DominioInternetIn) -> dict:
        """026:RF-50: el operador añade un dominio, con su confirmación; queda en el registro."""
        return services.asistente_dominios_internet(body.dominio, confirmado=body.confirmado)

    @app.post('/api/workspaces/{wid}/pide/decision')
    def pide_decision(wid: str, body: dict[str, Any]) -> dict:
        """Lo que decide el operador sobre una propuesta, para aprender de ello (024:RF-48)."""
        return services.pide_decision(ws_or_404(wid), str(body.get('project') or ''),
                                      str(body.get('codigo') or ''), str(body.get('decision') or ''),
                                      str(body.get('comentario') or ''))

    @app.get('/api/workspaces/{wid}/digital-twin/episodes')
    def gemelo_episodios(wid: str, proyecto: str | None = None, alimentador: str | None = None,
                         caso: str | None = None, clase: str | None = None,
                         accion: str | None = None) -> list[dict]:
        """Episodios del gemelo digital de los proyectos vinculados (024:RF-8)."""
        return services.gemelo_episodios(ws_or_404(wid), {
            'proyecto': proyecto, 'alimentador': alimentador, 'caso': caso, 'clase': clase,
            'accion': accion})

    @app.get('/api/workspaces/{wid}/digital-twin/episodes/{episode_id}')
    def gemelo_episodio(wid: str, episode_id: str) -> dict:
        ws = ws_or_404(wid)
        try:
            return services.gemelo_episodio(ws, episode_id)
        except KeyError:
            raise HTTPException(404, 'No existe ese episodio en los proyectos de este espacio.') from None

    @app.get('/api/workspaces/{wid}/obras')
    def obras_listar(wid: str) -> list[dict]:
        return list(ws_or_404(wid).obras)

    @app.post('/api/workspaces/{wid}/obras', status_code=201)
    def obra_anadir(wid: str, body: dict[str, Any]) -> dict:
        return services.obra_anadir(ws_or_404(wid), body)

    @app.delete('/api/workspaces/{wid}/obras/{obra_id}', status_code=204)
    def obra_quitar(wid: str, obra_id: str) -> None:
        services.obra_quitar(ws_or_404(wid), obra_id)

    @app.post('/api/workspaces/{wid}/pf/obras/bibliotecas', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_bibliotecas(wid: str, body: BibliotecasIn) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'obras_bibliotecas', f'Leer tipos de DIgSILENT · {body.project.strip()}',
                      lambda ctx: services.obras_bibliotecas(ws, ctx, body.project, body.feeders,
                                                             body.otro_proyecto, body.clases))

    @app.get('/api/workspaces/{wid}/pf/obras/bibliotecas')
    def obras_bibliotecas_leidas(wid: str) -> dict:
        return dict(ws_or_404(wid).pf_bibliotecas)

    @app.get('/api/obras/catalogo')
    def catalogo_de_obras() -> dict:
        """118:RF-37: la base de obras común a todos los sistemas: cuánto hay por tabla y los tipos de obra."""
        from ...aplicacion import catalogo_obras
        try:
            return {'resumen': catalogo_obras.resumen(), 'tipos': catalogo_obras.tipos_de_obra()}
        except catalogo_obras.CatalogoError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @app.get('/api/obras/catalogo.xlsx', response_class=FileResponse)   # 002:RF-38: un libro, no JSON
    def catalogo_de_obras_excel() -> FileResponse:
        """118:RF-37: el catálogo como libro Excel, una hoja por tabla."""
        from ...aplicacion import catalogo_obras
        from ...dominio.runtime_paths import ruta_datos
        try:
            path = catalogo_obras.exportar_excel(ruta_datos('tmp', 'catalogo_obras.xlsx'),
                                                 variantes=services.variantes_medidas_de_la_maquina())
        except catalogo_obras.CatalogoError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return FileResponse(path, filename='catalogo_obras.xlsx',
                            media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')

    def _obras_job(wid: str, body: ObrasIn, simular: bool) -> dict:
        ws = ws_or_404(wid)
        verbo = 'Simular' if simular else 'Aplicar'
        return submit(ws, 'obras_simular' if simular else 'obras_aplicar',
                      f'{verbo} obras · {body.project.strip()}',
                      lambda ctx: services.obras_ejecutar(ws, ctx, body.project, body.feeders,
                                                          body.ids, body.otro_proyecto,
                                                          simular=simular,
                                                          anio_casos=body.anio_casos))

    @app.post('/api/workspaces/{wid}/pf/obras/simular', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_simular(wid: str, body: ObrasIn) -> dict:
        return _obras_job(wid, body, True)

    @app.post('/api/workspaces/{wid}/pf/obras/aplicar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_aplicar(wid: str, body: ObrasIn) -> dict:
        return _obras_job(wid, body, False)

    @app.post('/api/workspaces/{wid}/pf/obras/retirar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_retirar(wid: str, body: RetirarObrasIn) -> dict:
        """042:RF-61: el operador retira de «Con proyecto» las obras que nombra, también las suyas, y de lo aplicado."""
        ws = ws_or_404(wid)
        if not body.variaciones:
            raise HTTPException(422, 'Nombre las variaciones de obra que quiere retirar.')
        return submit(ws, 'obras_retirar', f'Retirar obras · {body.project.strip()}',
                      lambda ctx: services.retirar_obras(ws, ctx, body.project, body.feeders, body.variaciones))

    @app.get('/api/workspaces/{wid}/capex/vigente', response_model=CapexVigenteRespuesta)
    def capex_vigente(wid: str) -> dict:
        """042:RF-113: el libro CAPEX que se usa con la casilla en blanco (perfil o referencias), o ninguno."""
        return {'vigente': services.capex_vigente(ws_or_404(wid))}

    @app.post('/api/workspaces/{wid}/pf/obras/escalera', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_escalera(wid: str, body: ObrasIn) -> dict:
        """025:RF-44: bancos, sección y terna hasta que «Con proyecto» converja."""
        ws = ws_or_404(wid)
        return submit(ws, 'obras_escalera', f'Obras en escalera · {body.project.strip()}',
                      lambda ctx: services.obras_escalera(ws, ctx, body.project, body.feeders,
                                                          anio_casos=body.anio_casos,
                                                          tipo_cambio=body.tipo_cambio,
                                                          capex=services.capex_o_vigente(ws, body.capex)))

    @app.post('/api/workspaces/{wid}/pf/obras/aparte', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_aparte(wid: str, body: ObraAparteIn) -> dict:
        """042:RF-114: aplica en «Con proyecto» la obra aparte elegida por el operador."""
        ws = ws_or_404(wid)
        return submit(ws, 'obras_aplicar', f'Aplicar obra aparte · {body.project.strip()} · {body.feeder.strip()}',
                      lambda ctx: services.aplicar_obra_aparte(ws, ctx, body.project, body.feeder, body.nombre))

    @app.post('/api/workspaces/{wid}/pf/obras/con-proyecto', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def obras_con_proyecto(wid: str, body: ObrasIn) -> dict:
        """042:RF-13: escalera carga a carga y SET nueva para las que no caben."""
        return _lanzar_con_proyecto(wid, body)

    def _lanzar_con_proyecto(wid: str, body: ObrasIn, relanzado_de: str | None = None) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'obras_con_proyecto', f'Optimizar «Con proyecto» · {body.project.strip()}',
                      lambda ctx: services.con_proyecto_optimizar(
                          ws, ctx, body.project, body.feeders, anio_casos=body.anio_casos,
                          tipo_cambio=body.tipo_cambio, capex=services.capex_o_vigente(ws, body.capex),
                          alimentadores_nuevos=body.alimentadores_nuevos,
                          set_nueva_nombre=body.set_nueva_nombre,
                          directo_set_nueva=body.directo_set_nueva, cargas=body.cargas or None,
                          escalera_primero=body.escalera_primero, rehacer_obras=body.rehacer_obras,
                          solo_conjunto=body.solo_conjunto, desde_sus_obras=body.desde_sus_obras,
                          flujo_nuevo=body.flujo_nuevo),
                      relanzado_de=relanzado_de,
                      # 096:RF-9: su petición, para reanudarlo a petición del operador (no se relanza solo).
                      reanudar={'tipo': 'con_proyecto', 'datos': body.model_dump()})

    @app.post('/api/workspaces/{wid}/pf/obras/concordancia', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def obras_concordancia(wid: str, body: ConcordanciaIn) -> dict:
        """082:RF-137: mide en DIgSILENT las variantes del oráculo vigente hasta ``objetivo``, sin aplicar obras."""
        ws = ws_or_404(wid)
        return submit(ws, 'obras_escalera', f'Concordancia del oráculo · {body.project.strip()}',
                      lambda ctx: services.medir_concordancia(ws, ctx, body.project, body.feeders, objetivo=body.objetivo,
                                                              anio_casos=body.anio_casos))

    @app.post('/api/workspaces/{wid}/pf/obras/set-nueva/operacion', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def set_nueva_operacion(wid: str, body: SetNuevaOperacionIn) -> dict:
        """063:RF-36 a RF-38: un solo dueño del motor, sin duplicar la SET existente."""
        ws = ws_or_404(wid)
        opciones = body.model_dump(exclude={'project', 'feeders'})
        return submit(ws, 'set_nueva_operacion', f'Operación de SET existente · {body.project}',
                      lambda ctx: services.set_nueva_operacion(ws, ctx, body.project, body.feeders,
                                                               **opciones))

    @app.get('/api/pf/estudios')
    def estudios_catalogo() -> dict:
        return services.estudios_catalogo()

    @app.get('/api/workspaces/{wid}/pf/estudios/diagnostico')
    def estudios_diagnostico(wid: str, project: str, feeders: str = '') -> dict:
        """017:RF-106 ampliada: lo que ocasionan las cargas nuevas y si «Con proyecto» lo corrige, por alimentador."""
        return services.diagnostico_cargas(ws_or_404(wid), project,
                                           [f for f in feeders.split(',') if f.strip()])

    @app.get('/api/workspaces/{wid}/pf/estudios')
    def estudios_catalogo_proyecto(wid: str, project: str = '') -> dict:
        """012:RF-19, RF-4: los estudios según el libro del proyecto y la licencia."""
        return services.estudios_catalogo(ws_or_404(wid), project)

    @app.get('/api/workspaces/{wid}/pf/protecciones')
    def protecciones_estado(wid: str, project: str = '') -> dict:
        """049:RF-1, RF-2, RF-7, RF-10: disponibilidad con lo que falta y resultados, sin juzgar por el flujo."""
        return services.protecciones_estado(ws_or_404(wid), project)

    @app.post('/api/workspaces/{wid}/pf/protecciones/ajustes', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def protecciones_ajustes(wid: str, project: str = Form(...), files: list[UploadFile] = File(...)) -> dict:
        """049:RF-2: los TXT y PDF de ajustes de relés y reconectadores, leídos en un trabajo (OCR si hace falta)."""
        ws = ws_or_404(wid)
        malos = [f.filename for f in files
                 if Path(f.filename or '').suffix.lower() not in services.EXTENSIONES_AJUSTES]
        if malos:
            raise HTTPException(400, f'Se leen ficheros {", ".join(services.EXTENSIONES_AJUSTES)}: '
                                     f'{", ".join(str(m) for m in malos)}.')
        carpeta = services.protecciones_carpeta_ajustes(ws, project)
        carpeta.mkdir(parents=True, exist_ok=True)
        rutas = []
        for f in files:
            destino = carpeta / safe_filename(f.filename or 'ajustes.txt')
            _save_upload(destino, f)
            rutas.append(destino)
        return submit(ws, 'protecciones_ajustes', f'Leer {cuenta(len(rutas), "fichero", "ficheros")} de ajustes de protecciones',
                      lambda ctx: services.protecciones_ajustes_leer(ws, ctx, project, rutas))

    @app.put('/api/workspaces/{wid}/pf/protecciones/dispositivos')
    def protecciones_dispositivos_guardar(wid: str, body: DispositivosProteccionIn) -> dict:
        """049:RF-2, RF-3: los dispositivos que el operador confirmó desde sus ficheros de ajustes."""
        return services.protecciones_dispositivos_guardar(ws_or_404(wid), body.project, body.dispositivos)

    @app.post('/api/workspaces/{wid}/pf/protecciones/capacidades', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def protecciones_capacidades(wid: str, body: ProteccionesCapacidadesIn) -> dict:
        """049:RF-1: qué órdenes, métodos, licencia y dispositivos tiene la versión conectada."""
        ws = ws_or_404(wid)
        return submit(ws, 'protecciones_capacidades', f'Capacidades de protecciones · {body.project.strip()}',
                      lambda ctx: services.protecciones_capacidades(ws, ctx, body.project, body.feeders,
                                                                    body.ejecutar_ordenes))

    @app.post('/api/workspaces/{wid}/pf/protecciones/ejecutar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def protecciones_ejecutar(wid: str, body: ProteccionesFallasIn) -> dict:
        """049:RF-2, RF-4 a RF-8: el plan se valida aquí; bloqueado, se dice qué falta y no se encola."""
        ws = ws_or_404(wid)
        plan = services.protecciones_preparar(ws, body.project, body.feeders, body.caso, body.periodo,
                                              [f.model_dump() for f in body.fallas])
        return submit(ws, 'protecciones_fallas', f"Protecciones · {plan['caso']} · {plan['project']}",
                      lambda ctx: services.protecciones_ejecutar(ws, ctx, plan))

    @app.post('/api/workspaces/{wid}/pf/pfd', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def pfd_importar(wid: str, file: UploadFile = File(...), reimportar: bool = Form(False),
                     expediente: str = Form('')) -> dict:
        """004:RF-118: el ``.pfd`` subido se guarda en el espacio y se importa y diagnostica en la carpeta de su empresa,
        como trabajo del carril de DIgSILENT (``tools/pfd_diagnostico.py``). 004:RF-109: con la carpeta de su expediente
        (una ruta de este equipo, solo con la web en local), devuelve además los vínculos por contenido."""
        ws = ws_or_404(wid)
        carpeta = None
        if expediente.strip():
            if not _server_paths_allowed(host):
                raise HTTPException(403, 'Este servidor no admite rutas locales: la carpeta del expediente se indica '
                                         'con la web abierta en este equipo.')
            carpeta = Path(expediente.strip().strip('"'))
            if not carpeta.is_dir():
                raise HTTPException(400, f'No existe la carpeta del expediente: {carpeta}')
        nombre = services.nombre_del_pfd(file.filename or '')
        destino = ws.root / services.CARPETA_PFD / nombre
        _save_upload(destino, file)
        return submit(ws, 'pfd_diagnostico', f'Importar {nombre} en DIgSILENT',
                      lambda ctx: services.pfd_importar(ws, ctx, destino, reimportar=reimportar,
                                                        expediente=carpeta))

    @app.get('/api/workspaces/{wid}/pf/datos-empresa')
    def datos_empresa_estado(wid: str, project: str = '') -> dict:
        return {'libro': services.datos_empresa_estado(ws_or_404(wid), project)}

    @app.post('/api/workspaces/{wid}/pf/datos-empresa')
    def datos_empresa_subir(wid: str, project: str = Form(...), file: UploadFile = File(...)) -> dict:
        """012:RF-6, RF-16: el libro se valida al subirlo, sin abrir DIgSILENT."""
        ws = ws_or_404(wid)
        tmp = _upload_tmp(ws, file, 'datos_empresa.xlsx')
        try:
            return {'libro': services.datos_empresa_subir(ws, project, tmp, Path(file.filename or 'datos_empresa.xlsx').name)}
        finally:
            _limpiar_upload(tmp)

    @app.get('/api/workspaces/{wid}/pf/datos-empresa/plantilla')
    def datos_empresa_plantilla(wid: str) -> FileResponse:
        """012:RF-7: la plantilla del libro."""
        path = services.datos_empresa_plantilla(ws_or_404(wid))
        return FileResponse(path, filename=path.name)

    @app.post('/api/workspaces/{wid}/pf/datos-empresa/aplicar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def datos_empresa_aplicar(wid: str, body: DatosEmpresaAplicarIn) -> dict:
        """012:RF-21: el libro en la variación «Datos de confiabilidad», como trabajo."""
        ws = ws_or_404(wid)
        return submit(ws, 'datos_confiabilidad', f'Datos de confiabilidad · {body.project.strip()}',
                      lambda ctx: services.datos_empresa_aplicar(ws, ctx, body.project, body.feeders))

    @app.post('/api/workspaces/{wid}/pf/estudios/plan')
    def estudios_plan(wid: str, body: EstudiosIn) -> dict:
        ws = ws_or_404(wid)
        return services.estudios_plan(ws, body.project, body.feeders, body.estudios,
                                      _ajuste_aplicado(wid, body.ajuste_job_id), body.limites,
                                      body.limite_s, body.opciones, body.casos)

    @app.get('/api/workspaces/{wid}/estudios/cuadro-perdidas', response_model=CuadroPerdidasRespuesta)
    def cuadro_perdidas(wid: str, project: str = '') -> dict:
        """017:RF-156: pérdidas, tramo más cargado y caída en MT por alimentador y caso, de los estudios guardados."""
        return services.cuadro_de_perdidas(ws_or_404(wid), project.strip() or None)

    @app.post('/api/workspaces/{wid}/resumen/caso')
    def resumen_caso(wid: str, body: ResumenCasoIn) -> dict:
        """017:RF-144 a RF-149: el resumen ejecutivo de un caso con lo guardado en el espacio; sin DIgSILENT."""
        return services.resumen_caso(ws_or_404(wid), body.project, body.caso)

    @app.post('/api/workspaces/{wid}/pf/estudios/{token}/resumen')
    def estudios_resumen(wid: str, token: str) -> dict:
        """017:RF-142, RF-143: el resumen ejecutivo de una corrida, con lo que guardó; sin DIgSILENT."""
        return services.estudios_resumen(ws_or_404(wid), token)

    @app.post('/api/workspaces/{wid}/pf/estudios/{token}/ejecutar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def estudios_ejecutar(wid: str, token: str) -> dict:
        ws = ws_or_404(wid)
        plan = ws.cargas_planes.get(token)
        if plan is None or plan.get('kind') != 'estudios':
            raise HTTPException(404, 'El plan de los estudios ya no existe: vuelva a prepararlo.')
        return submit(ws, 'estudios', f"Estudios · {plan['project']} ({len(plan['feeders'])} alim.)",
                      lambda ctx: services.estudios_ejecutar(ws, ctx, token))

    @app.post('/api/workspaces/{wid}/pf/guiones', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def guiones_listar(wid: str, body: GuionesIn) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'guiones_listar', f'Leer guiones · {body.project.strip()}',
                      lambda ctx: services.guiones_listar(ws, ctx, body.project))

    @app.post('/api/workspaces/{wid}/pf/guiones/ejecutar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def guion_ejecutar(wid: str, body: GuionIn) -> dict:
        ws = ws_or_404(wid)
        if not body.confirmado:                                                # 086:RF-25
            raise HTTPException(409, f'Confirme que quiere ejecutar el guion {body.nombre.strip()}: '
                                     'hará en el proyecto lo que diga su código.')
        return submit(ws, 'guion_ejecutar', f'Guion {body.nombre.strip()} · {body.project.strip()}',
                      lambda ctx: services.guion_ejecutar(ws, ctx, body.project, body.nombre, body.origen,
                                                          body.parametros, body.casos, body.limite_s))

    @app.post('/api/workspaces/{wid}/informes/estudio', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def informe_estudio(wid: str, body: InformeEstudioIn) -> dict:
        """Spec 017: el informe con lo que guardaron los estudios de «Sin proyecto» y «Con proyecto»."""
        ws = ws_or_404(wid)
        formulario = body.model_dump()
        return submit(ws, 'informe_estudio', f'Informe de estudio · {body.alimentador}',
                      lambda ctx: services.informe_estudio(ws, ctx, formulario))

    @app.get('/api/workspaces/{wid}/informes')
    def informes_contexto(wid: str, project: str, feeder: list[str] = Query(default=[]),
                          job_id: str | None = None) -> dict:
        """Spec 017, paso 4.4: lo que la web ya guardó para cada informe, sin DIgSILENT."""
        return services.informes_contexto(ws_or_404(wid), project, feeder, job_id)

    @app.put('/api/workspaces/{wid}/informes/formulario')
    def informes_formulario(wid: str, body: InformeFormularioIn) -> dict:
        """017:RF-82: lo escrito en 4.4 queda en el servidor al recargar la página."""
        return services.informes_formulario_guardar(ws_or_404(wid), body.project, body.tipo, body.datos)

    @app.post('/api/workspaces/{wid}/informes/perdidas')
    def informes_perdidas_subir(wid: str, file: UploadFile = File(...)) -> dict:
        """017:RF-93: el libro de pérdidas de la empresa, guardado con el espacio."""
        ws = ws_or_404(wid)
        # 086:RF-3: un libro rechazado (no .xlsx) ya no deja al informe sin el vigente.
        return _reemplazar_carpeta(ws, services.informes_carpeta_perdidas(ws), [file], 'perdidas.xlsx',
                                   lambda destinos: services.informes_perdidas_asignar(ws, destinos[0], 'upload'))

    @app.post('/api/workspaces/{wid}/informes/perdidas/path')
    def informes_perdidas_ruta(wid: str, body: ServerPathIn) -> dict:
        ws = ws_or_404(wid)
        if not _server_paths_allowed(host):
            raise HTTPException(403, 'Este servidor no admite rutas locales: suba el fichero.')
        path = Path(body.path.strip().strip('"'))
        if not path.is_file():
            raise HTTPException(400, f'No existe: {path}')
        return services.informes_perdidas_asignar(ws, path, 'server')

    @app.delete('/api/workspaces/{wid}/informes/perdidas')
    def informes_perdidas_quitar(wid: str) -> dict:
        return services.informes_perdidas_quitar(ws_or_404(wid))

    @app.post('/api/workspaces/{wid}/informes/documentos', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def informes_documentos(wid: str, tipo: Literal['factibilidad', 'estudio'] = Form(...),
                            files: list[UploadFile] = File(...)) -> dict:
        """017:RF-136 y RF-137: los PDF del solicitante, leídos en un trabajo (con OCR si hace falta)."""
        ws = ws_or_404(wid)
        # 017:RF-136 ampliada: también TXT y fotos o escaneos en imagen (usuario, 2026-11-13).
        admitidas = ('.pdf', '.txt', *services.EXTENSIONES_IMAGEN)
        malos = [f.filename for f in files if Path(f.filename or '').suffix.lower() not in admitidas]
        if malos:
            raise HTTPException(400, f'Se leen PDF, TXT e imágenes ({", ".join(admitidas)}): '
                                     f'{", ".join(str(m) for m in malos)}.')
        # 017:RF-141: cada lectura en su carpeta del espacio; la anterior se reemplaza solo cuando la nueva queda
        # encolada, y nunca mientras la lectura anterior (el OCR) puede estar abriendo sus PDF: 409.
        carpeta = services.informes_carpeta_documentos(ws, tipo)

        def encolar(rutas: list[Path]) -> dict:
            return submit(ws, 'informe_documentos', f'Leer {cuenta(len(rutas), "documento", "documentos")} del solicitante',
                          lambda ctx: services.informe_documentos(ws, ctx, tipo, rutas))

        return _reemplazar_carpeta(ws, carpeta, files, 'documento.pdf', encolar,
                                   lectores=frozenset({'informe_documentos'}))

    @app.post('/api/workspaces/{wid}/informes/transformador/cargas', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def informes_trafo_cargas(wid: str, body: TransformadorListarIn) -> dict:
        """Spec 017, T10: cargas de barra y casos del proyecto de transmisión."""
        ws = ws_or_404(wid)
        return submit(ws, 'informe_trafo_cargas', 'Cargas del proyecto de transmisión',
                      lambda ctx: services.transformador_set_listar(ws, ctx, body.transmision))

    @app.post('/api/workspaces/{wid}/informes/transformador', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def informes_trafo(wid: str, body: TransformadorCalcularIn) -> dict:
        """Spec 017, T10: cargabilidad del devanado de la SET sin y con proyecto."""
        ws = ws_or_404(wid)
        return submit(ws, 'informe_trafo', f'Transformador de la SET · {body.carga}',
                      lambda ctx: services.transformador_set_calcular(
                          ws, ctx, body.project, body.alimentador, body.carga, body.caso, body.transmision))

    @app.post('/api/workspaces/{wid}/informes/factibilidad', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def informe_factibilidad(wid: str, body: InformeFactibilidadIn) -> dict:
        """Spec 017: factibilidad y punto de diseño de una carga nueva ingresada sola."""
        ws = ws_or_404(wid)
        formulario = body.model_dump(mode='json')
        # RF-96: la carga se comprueba antes de poner el trabajo en cola.
        services.carga_del_informe(ws, body.project, body.alimentador, body.sed)
        # 063:RF-1: si prepara los casos usa DIgSILENT y toma el recurso (002:RF-42); solo escribir, no.
        return submit(ws, 'informe_factibilidad', f'Informe de factibilidad · {body.sed}',
                      lambda ctx: services.informe_factibilidad(ws, ctx, formulario),
                      digsilent=body.preparar_casos)

    @app.post('/api/workspaces/{wid}/informes/repetir', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def informe_repetir(wid: str, body: InformeRepetirIn) -> dict:
        """017:RF-159: «Repetir informe»: el mismo informe con el plan que guardó junto a su Word, en el trabajo de su
        tipo, sin volver a escribir el formulario ni pasar por la línea de órdenes."""
        ws = ws_or_404(wid)
        try:
            tipo, formulario = services.plan_del_informe(_safe_out(ws, body.plan))
        except UserError as exc:
            raise HTTPException(404, str(exc)) from None
        if tipo == 'factibilidad':
            services.carga_del_informe(ws, formulario['project'], str(formulario.get('alimentador') or ''),
                                       str(formulario.get('sed') or ''))
            return submit(ws, 'informe_factibilidad', f"Repetir informe de factibilidad · {formulario.get('sed') or ''}",
                          lambda ctx: services.informe_factibilidad(ws, ctx, formulario),
                          digsilent=bool(formulario.get('preparar_casos')))
        return submit(ws, 'informe_estudio', f"Repetir informe de estudio · {formulario.get('alimentador') or ''}",
                      lambda ctx: services.informe_estudio(ws, ctx, formulario))

    @app.post('/api/workspaces/{wid}/informes/reproducir', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def informe_reproducir(wid: str, body: InformeRepetirIn) -> dict:
        """017:RF-160: reproduce un informe emitido con lo que guardó su corrida, sin DIgSILENT, y dice si coincide; el
        Word y el libro regenerados quedan junto al emitido para revisarlos."""
        ws = ws_or_404(wid)
        informe = _safe_out(ws, body.plan)
        if not informe.is_file():
            raise HTTPException(404, f'No está el informe «{body.plan}».')
        return submit(ws, 'informe_documentos', f'Reproducir informe · {informe.name}',
                      lambda ctx: services.informe_reproducir(ws, ctx, informe))

    @app.post('/api/workspaces/{wid}/informes/ubicacion')
    def informe_vista_ubicacion(wid: str, body: VistaUbicacionIn) -> dict:
        """Spec 017, RF-124: la imagen de ubicación del cliente antes de generar el informe.
        Se dibuja con la geografía guardada en menos de un segundo: no es un trabajo."""
        return services.informe_vista_ubicacion(ws_or_404(wid), body.project, body.alimentador, body.sed,
                                                body.cliente, body.potencia_kw, body.codigo_punto)

    @app.post('/api/workspaces/{wid}/pf/transferencia', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def transferencia(wid: str, body: TransferenciaIn) -> dict:
        ws = ws_or_404(wid)
        if len({f.strip() for f in body.feeders if f.strip()}) != 2:
            raise HTTPException(400, 'Elija dos alimentadores distintos.')
        return submit(ws, 'transferencia', f"Transferencia · {' ↔ '.join(body.feeders)}",
                      lambda ctx: services.transferencia_ejecutar(ws, ctx, body.project, body.feeders,
                                                                  body.casos, body.limites,
                                                                  body.cabecera_job_id))

    @app.post('/api/workspaces/{wid}/demanda/excel')
    def demanda_excel(wid: str, body: DemandaExcelIn) -> FileResponse:
        path = services.demanda_excel(ws_or_404(wid), body.model_dump())
        return FileResponse(path, filename=path.name)

    @app.post('/api/workspaces/{wid}/demanda/{tipo}/path')
    def demanda_ruta(wid: str, tipo: DemandaTipo, body: ServerPathIn) -> dict:
        ws = ws_or_404(wid)
        if not _server_paths_allowed(host):
            raise HTTPException(403, 'Este servidor no admite rutas locales: suba el fichero.')
        path = Path(body.path.strip().strip('"'))
        if not (path.is_file() or (tipo in {'cabecera', 'suministros', 'clientes'} and path.is_dir())):
            raise HTTPException(400, f'No existe: {path}')
        return services.demanda_asignar(ws, tipo, path, 'server')

    @app.post('/api/workspaces/{wid}/demanda/clientes/indexar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def demanda_clientes_indexar(wid: str, proyectar: bool = Query(default=True)) -> dict:
        ws = ws_or_404(wid)
        return submit(ws, 'demanda_clientes_index', 'Actualizar libros de clientes',
                      lambda ctx: _proyeccion_tras_la_medicion(ws, ctx, services.demanda_clientes_indexar(ws, ctx),
                                                               proyectar=proyectar))

    @app.post('/api/workspaces/{wid}/demanda/cabecera/indexar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def demanda_cabecera_indexar(wid: str, proyectar: bool = Query(default=True)) -> dict:
        """025:RF-28, RF-32: el índice por año abre libros de cientos de MB; es un trabajo."""
        ws = ws_or_404(wid)
        return submit(ws, 'demanda_cabecera_index', 'Actualizar libros de cabecera',
                      lambda ctx: _proyeccion_tras_la_medicion(ws, ctx, services.demanda_cabecera_indexar(ws, ctx),
                                                               proyectar=proyectar))

    # ---------------------------------------------------------------- spec 104: libros nuevos de demanda
    @app.get('/api/workspaces/{wid}/demanda/libros-nuevos', response_model=LibrosNuevosRespuesta)
    def libros_nuevos_estado(wid: str) -> dict:
        """104:RF-20, RF-22: los avisos de los libros nuevos y el estado del dataset del pronóstico."""
        return libros_nuevos.estado(ws_or_404(wid))

    @app.post('/api/workspaces/{wid}/demanda/libros-nuevos/revisar', response_model=RevisarLibrosRespuesta)
    def libros_nuevos_revisar(wid: str) -> dict:
        """104:RF-1, RF-30: la misma revisión que la periódica, cuando la pide el operador; va al carril de fondo."""
        ws = ws_or_404(wid)
        lanzada = libros_nuevos.revisar(ws)
        return {'estado': libros_nuevos.estado(ws), 'lanzada': lanzada}

    @app.post('/api/workspaces/{wid}/demanda/libros-nuevos/verificar-todos', response_model=RevisarLibrosRespuesta)
    def libros_nuevos_verificar_todos(wid: str) -> dict:
        """104:RF-35: «Verificar todos ahora»: todos los libros de clientes y de cabecera, en el carril de fondo."""
        ws = ws_or_404(wid)
        lanzada = libros_nuevos.revisar(ws, todos=True)
        return {'estado': libros_nuevos.estado(ws), 'lanzada': lanzada}

    @app.post('/api/workspaces/{wid}/demanda/clientes/formatos', response_model=LibrosNuevosRespuesta)
    def demanda_confirmar_formato(wid: str, peticion: FormatoPeticion) -> dict:
        """089:RF-110: el operador confirma una vez las columnas de un formato que el lector no decidía solo."""
        ws = ws_or_404(wid)
        services.demanda_confirmar_formato(ws, peticion.huella, peticion.columnas)
        libros_nuevos.formato_confirmado(ws, peticion.huella)
        return libros_nuevos.estado(ws)

    @app.post('/api/workspaces/{wid}/demanda/libros-nuevos/avisos/{aviso_id}/visto', response_model=LibrosNuevosRespuesta)
    def libros_nuevos_visto(wid: str, aviso_id: str) -> dict:
        """104:RF-21."""
        return libros_nuevos.dar_por_visto(ws_or_404(wid), aviso_id)
    # ---------------------------------------------------------------- fin spec 104

    @app.post('/api/workspaces/{wid}/demanda/{tipo}')
    def demanda_subir(wid: str, tipo: DemandaTipo, files: list[UploadFile] = File(...),
                      anio: int | None = Form(None)) -> dict:
        """Subida de libros. Cabecera, suministros y clientes admiten varios y, con ``anio`` (025:RF-84), van a la
        carpeta de ese año: se sustituye solo ese año y los demás se conservan."""
        ws = ws_or_404(wid)
        por_anio = tipo in {'cabecera', 'suministros', 'clientes'}
        if not por_anio and len(files) != 1:
            raise HTTPException(422, 'Suba un solo libro.')
        # Solo los libros con índice por año (cabecera y clientes, 025:RF-1); suministros es un catálogo sin año.
        if anio is not None and not (tipo in {'cabecera', 'clientes'} and 1990 <= anio <= 2100):
            raise HTTPException(422, f'Año no válido para «{tipo}»: {anio}.')
        carpeta = services.demanda_carpeta(ws, tipo)
        # 025:RF-85: una carpeta subida trae el año en la ruta de cada libro.
        por_rutas = anio is None and tipo in {'cabecera', 'clientes'} and any(
            ruta_por_anio(f.filename or '')[0] for f in files)
        if anio is None and not por_rutas and tipo == 'clientes' and carpeta.is_dir() and any(
                p.is_dir() and re.fullmatch(r'\d{4}', p.name) for p in carpeta.iterdir()):
            raise HTTPException(422, 'Estos libros ya están separados por año: indique el año de los que sube; '
                                     'así no se borran los de los otros años.')

        def asignar(destinos: list[Path]) -> dict:
            fuente = (carpeta if tipo in {'cabecera', 'suministros'} or anio is not None or por_rutas
                      or (tipo == 'clientes' and len(destinos) > 1)
                      else destinos[0])
            return services.demanda_asignar(ws, tipo, fuente, 'upload')

        # 086:RF-3: antes se borraba la carpeta del hueco antes de guardar y validar los libros nuevos, y sin mirar
        # si un trabajo los estaba leyendo; la cabecera se sube por partes y conserva lo que ya tenía.
        return _reemplazar_carpeta(ws, carpeta, files, f'{tipo}.xlsx', asignar, conservar=tipo == 'cabecera',
                                   subcarpeta=str(anio) if anio is not None else None, por_rutas=por_rutas)

    @app.delete('/api/workspaces/{wid}/demanda/{tipo}')
    def demanda_quitar(wid: str, tipo: DemandaTipo) -> dict:
        return services.demanda_quitar(ws_or_404(wid), tipo)

    # ------------------------------------------------------------ catálogo
    @app.post('/api/workspaces/{wid}/catalog/build', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def catalog_build(wid: str, body: FeedersIn) -> dict:
        ws = ws_or_404(wid)
        services.require_loaded(ws)
        return submit(ws, 'catalog', 'Generar catálogo y auditar',
                      lambda ctx: services.build_catalog(ws, ctx, body.feeders))

    @app.post('/api/workspaces/{wid}/catalog/apply')
    def catalog_apply(wid: str, file: UploadFile = File(...),
                      preview_feeder: str | None = Query(default=None)) -> dict:
        ws = ws_or_404(wid)
        tmp = _upload_tmp(ws, file, 'catalogo.xlsx')
        try:
            result = services.apply_catalog(ws, tmp, preview_feeder)
        finally:
            _limpiar_upload(tmp)
        ws.events.append('log', {'text': f"Catálogo corregido aplicado: {cuenta(result['count'], 'código', 'códigos')}. "
                                         f"{result['aviso']}"})
        return {**result, 'workspace': ws.public()}

    @app.delete('/api/workspaces/{wid}/catalog')
    def catalog_clear(wid: str) -> dict:
        ws = ws_or_404(wid)
        services.clear_catalog(ws)
        return ws.public()

    # ------------------------------------------------------------ sistema completo
    @app.post('/api/workspaces/{wid}/system/{action}', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def system(wid: str, action: Literal['grid', 'base', 'missing-data']) -> dict:
        ws = ws_or_404(wid)
        services.system_command(ws, action)  # valida entradas y guion antes de encolar
        title, usa_digsilent = services.SYSTEM_ACTIONS[action]
        return submit(ws, 'system', title, lambda ctx: services.run_system(ws, ctx, action),
                      digsilent=usa_digsilent)                                   # 002:RF-42: según la acción

    from .equipo_api import registrar_rutas_equipo

    registrar_rutas_equipo(app, ws_or_404=ws_or_404, submit=submit)

    # 105: evolución de los clientes fijos y carpeta de archivo, en su módulo.
    from .evolucion_fijas_api import registrar_rutas_evolucion

    registrar_rutas_evolucion(app, ws_or_404=ws_or_404, submit=submit,
                              rutas_locales=lambda: _server_paths_allowed(host))

    # 086:RF-85, RF-86: la copia de los datos desde el aviso general, en su módulo.
    from .copia_datos_api import registrar_rutas_copia

    registrar_rutas_copia(app, ws_or_404=ws_or_404, submit=submit, en_curso=jobs.en_curso, raiz_datos=store.root,
                          rutas_locales=lambda: _server_paths_allowed(host))
    # 110:RF-1: el envío de informes por correo, en su módulo (T9, pactado con el integrador). Las cuentas son las de la
    # 109, de cada espacio, y UNA sola Cuentas para la nube y el correo (una cuenta por proveedor: Google = Drive +
    # Gmail; Microsoft = OneDrive + Outlook), la misma que recibe registrar_rutas_nube más abajo. Sin config/nube.json
    # o sin cuenta conectada, el envío queda rechazado con su recibo y la web sigue igual. Mientras un informe se escribe
    # en el espacio, no se adjunta (110:RF-3).
    from ...adaptadores.nube.cuentas import Cuentas
    from ...adaptadores.correo.de_la_109 import CompartidorDeLa109, CredencialesDeLa109
    from .correo_api import raices_de, registrar_rutas_correo

    cuentas_nube = Cuentas()
    registrar_rutas_correo(app, ws_or_404=ws_or_404, submit=submit, raices_espacios=lambda: raices_de(store.roots),
                           credenciales_de=lambda ws: CredencialesDeLa109(cuentas_nube, ws.id),
                           compartidor_de=lambda ws: CompartidorDeLa109(cuentas_nube, ws.id),
                           informes_en_curso=lambda ws: any(j.kind.startswith('informe_') and j.kind != 'informe_documentos'
                                                            for j in jobs.active(ws.id)))
    # 017:RF-109, RF-124: el mapa de las cargas nuevas y su punto de diseño leído en DIgSILENT, en su módulo.
    from .mapa_cargas_api import registrar_rutas_mapa

    registrar_rutas_mapa(app, ws_or_404=ws_or_404, submit=submit)
    # 012:RF-73 a RF-82: las entradas que faltan a los estudios, cargadas desde la web, en su módulo.
    from .entradas_estudios_api import registrar_rutas_entradas

    registrar_rutas_entradas(app, ws_or_404=ws_or_404, submit=submit, guardar_subida=_save_upload)
    # 117:RF-7, RF-22, RF-23: los estudios del motor abierto, en su carril y sin DIgSILENT si no está.
    from .estudios_abiertos_api import registrar_rutas_estudios_abiertos

    registrar_rutas_estudios_abiertos(app, ws_or_404=ws_or_404, submit=submit,
                                      digsilent_disponible=services.digsilent_disponible, trabajo_de=jobs.get,
                                      modelo_de=lambda w, f: services.build_model(w, f, geography=False))
    # 108 T28: el estudio VNR (Guía del VNR, RCD 232-2017) desde el inventario VNR-GIS y el SICODI subidos.
    from .fuentes_api import registrar_rutas_fuentes
    from .rutas_pit_f100 import crear_router_f100, es_fuente_f100, relanzar_si_cambia

    def _al_registrar_fuente(ws: Workspace, fuente) -> None:
        """027:RF-83: el PIDE vigente que registra la empresa construye el dataset del PIDE en un trabajo. Con el carril
        ocupado la fuente queda registrada igual: el aviso del PIDE lo recuerda y la próxima subida lo construye."""
        if es_fuente_f100(fuente.clase):
            # 107:RF-225: cada fuente del F-100 que se sube relanza su libro del periodo nuevo, sin botón; con la
            # misma huella no se reconstruye nada. Con el carril ocupado queda para la próxima subida o el botón.
            try:
                relanzar_si_cambia(submit, ws)
            except HTTPException:
                pass
        if fuente.clase != 'pide':
            return
        try:
            submit(ws, 'pide_dataset', 'Dataset del PIDE', lambda ctx: services.construir_dataset_pide(ws, ctx, fuente.id))
        except HTTPException:
            pass

    registrar_rutas_fuentes(app, ws_or_404=ws_or_404, guardar_subida=_save_upload, al_registrar=_al_registrar_fuente)
    # 107:RF-225 a RF-231: el F-100 del periodo nuevo (estado de sus fuentes y hojas, año base, construcción, libro).
    app.include_router(crear_router_f100(ws_or_404=ws_or_404, submit=submit))
    # 107:RF-21: la biblioteca normativa general, la misma para toda empresa, estudio y módulo.
    from .normativa_api import registrar_rutas_normativa
    registrar_rutas_normativa(app, guardar_subida=_save_upload, hoy=lambda: date.today().isoformat())
    from .vnr_api import registrar_rutas_vnr

    registrar_rutas_vnr(app, ws_or_404=ws_or_404, submit=submit, guardar_subida=_save_upload)
    # 109: la nube (Google Drive y OneDrive), con la misma validación y asignación que una subida (109:RF-4).
    # Antes del front compilado: su `spa` captura `/{full_path:path}` y taparía `GET /nube/retorno`.
    from .nube_api import registrar_rutas_nube

    registrar_rutas_nube(app, ws_or_404=ws_or_404, submit=submit, asignar_entrada=_assign,
                         validar_entrada=_validar_entrada, reemplazar_libros=_reemplazar_carpeta, cuentas=cuentas_nube)
    # 111:RF-15, RF-16: el plano de la red (vista, variaciones, estudio, resultados y comparación), en su módulo.
    from .plano_api import registrar_rutas_plano

    registrar_rutas_plano(app, ws_or_404=ws_or_404, submit=submit)
    # 108:RF-1, 070:RF-86: el estudio de costos del VAD (crear el estudio y armar la empresa modelo), en su módulo.
    from .vad_api import registrar_rutas_vad

    registrar_rutas_vad(app, ws_or_404=ws_or_404, submit=submit, raiz_config=project_root() / 'config',
                        guardar_subida=_save_upload)
    # 114:RF-7, RF-9, RF-11: el agente MASAC en sombra (propone sin aplicar; el operador confirma o deshace), en su módulo.
    from .agente_sombra_api import registrar_rutas_agente

    registrar_rutas_agente(app, ws_or_404=ws_or_404, submit=submit)
    # 086:RF-144, RF-153: lo que se trasladaría del operador y los avisos antes de lanzar, en su módulo.
    from .antes_de_lanzar import registrar_rutas_antes_de_lanzar

    registrar_rutas_antes_de_lanzar(app, ws_or_404=ws_or_404, jobs=jobs)
    # 086:RF-147 a RF-151: borrar desde la web las copias de prueba de DIgSILENT, solo las de un espacio de pruebas.
    from .pruebas_api import registrar_rutas_pruebas

    registrar_rutas_pruebas(app, ws_or_404=ws_or_404, submit=submit)
    # 100:RF-8 a RF-10: con qué motor está validado cada estudio, desde el estado de las specs.
    from .matriz_estudios_api import registrar_rutas_matriz

    registrar_rutas_matriz(app, raiz=project_root())

    # ------------------------------------------------------------ teselas de calles (111:RF-27)
    @app.get('/teselas/calles/{z}/{x}/{y}.png', include_in_schema=False)
    def tesela_de_calles(z: int, x: int, y: int) -> Any:
        """111:RF-27: la página aislada del plano no manda «Referer» y OSM la bloqueaba; la web pide la tesela por ella.
        Va fuera de ``/api/`` porque una página aislada no lleva la cookie de sesión; solo sirve teselas numeradas."""
        from fastapi.responses import Response

        from ...adaptadores.preview import TeselaError, tesela_calles
        from ...dominio.salidas_red import salida_permitida

        if not salida_permitida('teselas'):
            raise HTTPException(404, 'La salida de teselas está apagada.')
        cache = Path(os.environ.get('CSG_CACHE_HOME') or Path.home() / '.convertersmartgrid' / 'cache') / 'teselas'
        try:
            datos = tesela_calles(z, x, y, cache)
        except ValueError as exc:
            raise HTTPException(404, str(exc)) from exc
        except TeselaError as exc:
            raise HTTPException(502, f'OpenStreetMap no respondió: {exc}') from exc
        return Response(datos, media_type='image/png', headers={'Cache-Control': 'public, max-age=86400'})

    # ------------------------------------------------------------ front compilado
    dist = frontend_dist()
    if (dist / 'index.html').is_file():
        from .runtime import integridad_del_front

        problem = integridad_del_front(dist)
        if problem:
            raise ValueError(f'La interfaz compilada está incompleta: {problem}')
        app.mount('/assets', StaticFiles(directory=dist / 'assets'), name='assets')

        @app.get('/{full_path:path}', include_in_schema=False)
        def spa(full_path: str) -> Any:
            if full_path.startswith(('api/', 'nube/')):
                raise HTTPException(404)
            candidate = (dist / full_path).resolve()
            if full_path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist / 'index.html')

    return app

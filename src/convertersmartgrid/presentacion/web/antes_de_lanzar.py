"""Lo que el operador ve antes de lanzar un módulo de DIgSILENT desde la web (086:RF-144 a RF-146, RF-153 a RF-154).

El 2026-12-05 el usuario pidió que «estén todos los botones y campos necesarios en la web»: el operador lanza, sigue,
cancela y descarga cada módulo solo desde la web, sin consola. Dos huecos que se cierran aquí:

* **El traslado del operador** (028:RF-49). La ruta existía, pero ningún botón la llamaba: para llevar los bancos y los
  tramos que el operador cambió en un proyecto a la reconversión de la misma red (Pisco, 02-12) hacía falta el escaneo
  en un JSON y ``tools/sistema_web.py --trasladar-operador``. Aquí la web arma la lista desde el escaneo guardado del
  proyecto de origen para enseñarla antes de trasladar.
* **Los avisos antes de lanzar.** «Con proyecto» sin proyección aceptada sigue con la tasa del perfil sin decirlo hasta
  el resultado; un proyecto sin calibrar en el espacio, un espacio de otra empresa o DIgSILENT en manos de otro trabajo
  solo se descubrían en el Registro. Cada aviso informa y ninguno bloquea: el botón sigue activo (086:RF-154).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, Literal

from fastapi import FastAPI, Query
from pydantic import BaseModel, ConfigDict, Field

from .requisitos import UserError

#: Las acciones con avisos, y qué se comprueba para cada una.
ACCIONES = ('calibrar', 'recalibrar', 'cargas', 'con_proyecto')


class AvisoAntesDeLanzar(BaseModel):
    """Un aviso: su clave estable, el texto para el operador y si impide lanzar (nunca, salvo que una spec lo pida)."""

    model_config = ConfigDict(extra='forbid')
    clave: str
    texto: str
    bloquea: bool = False


class AvisosAntesDeLanzarRespuesta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    accion: str
    avisos: list[AvisoAntesDeLanzar] = Field(default_factory=list)


class CambiosOperadorRespuesta(BaseModel):
    """086:RF-144: lo que se trasladaría, del escaneo guardado del proyecto de origen."""

    model_config = ConfigDict(extra='forbid')
    origen: str
    escaneado: str | None = None
    bancos: list[dict[str, Any]] = Field(default_factory=list)
    tramos: list[dict[str, Any]] = Field(default_factory=list)
    sin_trasladar: list[dict[str, Any]] = Field(default_factory=list)
    origenes: list[str] = Field(default_factory=list)


def origenes_con_escaneo(ws: Any, destino: str = '') -> list[str]:
    """Los proyectos con un escaneo guardado en el espacio, menos el de destino (086:RF-144)."""
    return sorted(p for p in (getattr(ws, 'escaneo', None) or {}) if p != destino.strip())


def cambios_para_trasladar(ws: Any, origen: str, destino: str = '') -> dict[str, Any]:
    """086:RF-144, RF-146: los cambios del operador del escaneo guardado de ``origen``; el mismo proyecto o uno sin
    escaneo no tiene nada que trasladar y se dice con su motivo."""
    from ...aplicacion.escaneo import cambios_del_operador

    origen = origen.strip()
    if destino.strip() and origen == destino.strip():
        raise UserError('El proyecto de origen y el de destino son el mismo: no hay nada que trasladar.')
    escaneo = (getattr(ws, 'escaneo', None) or {}).get(origen)
    if not escaneo:
        raise UserError(f'«{origen}» no tiene escaneo guardado en este espacio: escanéelo antes en 2.2.')
    cambios = cambios_del_operador(escaneo)
    return {'origen': origen, 'escaneado': escaneo.get('fecha') or escaneo.get('escaneado'),
            'origenes': origenes_con_escaneo(ws, destino), **cambios}


def _ocupado(dueno: Any, turno: dict | None, ws_id: str) -> str | None:
    """Quién tiene DIgSILENT ahora: un trabajo de la web (de este u otro espacio) o otra sesión del equipo."""
    if dueno is not None:
        donde = '' if getattr(dueno, 'workspace_id', ws_id) == ws_id else ' de otro espacio'
        return f'DIgSILENT está ocupado por «{dueno.title}»{donde}: el trabajo esperará su turno.'
    if turno:
        from ...adaptadores.pf_arnes import ocupado_por_otra_sesion

        try:
            if ocupado_por_otra_sesion(turno):
                return f"DIgSILENT lo tiene otra sesión ({turno.get('guion') or 'otro proceso'}): el trabajo esperará."
        except (OSError, ValueError):
            return None
    return None


def avisos(ws: Any, accion: str, project: str, feeders: Iterable[str], *, dueno: Any = None,
           turno: dict | None = None, destino_carpeta: Callable[[Any], Any] | None = None) -> list[dict[str, Any]]:
    """086:RF-153, RF-154: los avisos de ``accion`` sobre ``project``; ninguno bloquea."""
    from . import services

    project = project.strip()
    feeders = [str(f).strip().upper() for f in feeders if str(f).strip()]
    salida: list[dict[str, Any]] = []

    def aviso(clave: str, texto: str) -> None:
        salida.append({'clave': clave, 'texto': texto, 'bloquea': False})

    ocupado = _ocupado(dueno, turno, ws.id)
    if ocupado:
        aviso('digsilent_ocupado', ocupado)
    # «Espacio de otra empresa»: la carpeta del proyecto no es la que corresponde a lo cargado en el espacio, o la
    # empresa se supuso (081:RF-50 a RF-55). Antes solo lo decía el Registro de la importación.
    try:
        decision = (destino_carpeta or services.destino_carpeta)(ws)
    except Exception:  # noqa: BLE001 - un perfil roto no impide los demás avisos
        decision = None
    if decision is not None:
        carpeta_proyecto = services.carpeta_de(ws, project) if project else decision.carpeta
        if project and carpeta_proyecto != decision.carpeta:
            aviso('otra_empresa', f'«{project}» está en la carpeta «{carpeta_proyecto}» de DIgSILENT y lo cargado en '
                                  f'este espacio va a «{decision.carpeta}»: compruebe que es la empresa correcta.')
        elif decision.aviso and decision.origen != 'fuente':
            aviso('empresa_supuesta', decision.aviso)
    if not project or accion not in ('cargas', 'con_proyecto'):
        return salida
    calibrados = {str(f).upper() for clave, regs in (getattr(ws, 'calibraciones', None) or {}).items()
                  if clave.split('@')[0] == project for f in (regs or {})}
    if not calibrados:
        aviso('sin_calibracion', f'«{project}» no tiene calibración en este espacio: calibre antes en 2.4.')
    elif faltan := [f for f in feeders if f not in calibrados]:
        aviso('sin_calibracion', f"Sin calibración en este espacio: {', '.join(faltan)}.")
    if accion == 'con_proyecto':
        from ...adaptadores.proyeccion_anual import proyeccion_aceptada

        if proyeccion_aceptada(services.carpeta_de_proyeccion(ws, project), project) is None:
            aviso('sin_proyeccion', 'Sin proyección aceptada: las obras crecen con la tasa del perfil.')
    return salida


def registrar_rutas_antes_de_lanzar(app: FastAPI, *, ws_or_404, jobs) -> None:
    """Los avisos antes de lanzar y la lista de lo que se trasladaría (086:RF-144, RF-153)."""

    @app.get('/api/workspaces/{wid}/antes-de-lanzar', response_model=AvisosAntesDeLanzarRespuesta)
    def antes_de_lanzar(wid: str, accion: Literal['calibrar', 'recalibrar', 'cargas', 'con_proyecto'],
                        project: str = Query(default='', max_length=200),
                        feeders: list[str] = Query(default=[])) -> dict:
        """086:RF-153: solo lee el espacio, la cola y el turno; no abre DIgSILENT ni cambia nada."""
        from ...adaptadores.pf_arnes import leer_turno

        ws = ws_or_404(wid)
        return {'accion': accion, 'avisos': avisos(ws, accion, project, feeders, dueno=jobs.digsilent.dueno,
                                                   turno=leer_turno())}

    @app.get('/api/workspaces/{wid}/powerfactory/cambios-operador', response_model=CambiosOperadorRespuesta)
    def cambios_operador(wid: str, origen: str = Query(default='', max_length=200),
                         destino: str = Query(default='', max_length=200)) -> dict:
        """086:RF-144: sin origen, solo los proyectos con escaneo; con él, lo que se trasladaría."""
        ws = ws_or_404(wid)
        if not origen.strip():
            return {'origen': '', 'origenes': origenes_con_escaneo(ws, destino)}
        return cambios_para_trasladar(ws, origen, destino)

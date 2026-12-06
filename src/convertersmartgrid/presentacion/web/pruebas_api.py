"""086:RF-147 a RF-151: borrar desde la web las copias de DIgSILENT que dejaron la aceptación o las pruebas.

El 26-11 quedaron en la carpeta de la empresa varias importaciones de la aceptación junto al proyecto de trabajo de
Pisco; el usuario pidió borrarlas al terminar «para evitar confusiones y no llenar de archivos duplicados», y hasta hoy
solo se hacía por consola. El 01-11 una limpieza extendida a otro proyecto se llevó una SET nueva que era la obra
planificada del operador. Por eso aquí la web decide qué es borrable con cuatro condiciones, y el guion solo borra esa
lista, por su nombre exacto:

1. el espacio es de la aceptación o de las pruebas (``sello_aceptacion.espacios_de_aceptacion``, 100:RF-24);
2. el proyecto lo aceptó este espacio (su vínculo propio, 018);
3. ningún otro espacio lo aceptó después (el registro compartido tiene el mismo vínculo);
4. su nombre lleva el sello de una importación del conversor (``AAAAMMDD-HHMMSS_…``, 005): uno hecho a mano no.
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .api_contract import JobRespuesta


class CopiaDePrueba(BaseModel):
    """Un proyecto de DIgSILENT que se puede borrar: su ruta en la carpeta, la carpeta y cuándo se aceptó."""

    model_config = ConfigDict(extra='forbid')
    nombre: str
    carpeta: str
    alimentadores: list[str] = Field(default_factory=list)
    aceptado: float | None = None


class CopiasDePruebaRespuesta(BaseModel):
    """086:RF-147, RF-149: lo que se puede borrar, o por qué no se ofrece nada."""

    model_config = ConfigDict(extra='forbid')
    de_prueba: bool
    motivo: str | None = None
    copias: list[CopiaDePrueba] = Field(default_factory=list)
    excluidos: list[str] = Field(default_factory=list)


class BorrarCopiasIn(BaseModel):
    """086:RF-148: los nombres exactos vistos en la lista y la confirmación del operador."""

    model_config = ConfigDict(extra='forbid')
    nombres: list[str] = Field(min_length=1, max_length=200)
    confirmar: bool


def es_de_prueba(ws: Any) -> bool:
    """086:RF-147: el espacio es de la aceptación o de las pruebas (los anotados y los de las variables)."""
    from ...aplicacion.sello_aceptacion import espacios_de_aceptacion

    try:
        return ws.id in espacios_de_aceptacion()
    except (OSError, ValueError):
        return False


def copias_de_prueba(ws: Any) -> dict[str, Any]:
    """086:RF-147 a RF-149: los proyectos que este espacio de pruebas importó y nadie más usa; nunca uno del operador."""
    from ...adaptadores.carpeta_pf import SELLO
    from ...adaptadores.powerfactory_binding import ProjectBindingError, vinculo_del_registro

    if not es_de_prueba(ws):
        return {'de_prueba': False, 'copias': [], 'excluidos': [],
                'motivo': 'Este espacio no es de pruebas: sus proyectos no se borran desde aquí.'}
    copias, excluidos = [], []
    for nombre, propio in sorted((getattr(ws, 'pf_project_bindings', None) or {}).items()):
        carpeta = str((propio or {}).get('folder') or '').strip()
        try:
            registro = vinculo_del_registro(ws, nombre)
        except ProjectBindingError:
            registro = {'binding_sha256': None}         # ilegible: no se sabe de quién es; no se ofrece
        if not carpeta or not SELLO.match(nombre.split('/')[-1]):
            excluidos.append(f'{nombre}: no es una importación del conversor')
        elif registro is not None and registro.get('binding_sha256') != propio.get('binding_sha256'):
            excluidos.append(f'{nombre}: otro espacio lo usa')
        else:
            copias.append({'nombre': nombre, 'carpeta': carpeta, 'alimentadores': list(propio.get('feeders') or []),
                           'aceptado': propio.get('accepted_at')})
    return {'de_prueba': True, 'copias': copias, 'excluidos': excluidos,
            'motivo': None if copias else 'No hay copias de prueba de este espacio en DIgSILENT.'}


def comprobar_pedido(ws: Any, nombres: list[str], confirmar: bool) -> dict[str, list[str]]:
    """086:RF-148: cada nombre, exacto, de la lista ofrecida, y la confirmación; si no, nada se encola.

    Devuelve los nombres agrupados por carpeta.
    """
    from .requisitos import UserError

    if not confirmar:
        raise UserError('Confirme el borrado: no se borra nada sin ver antes la lista.')
    oferta = copias_de_prueba(ws)
    if not oferta['de_prueba']:
        raise HTTPException(403, oferta['motivo'])
    carpeta_de = {c['nombre']: c['carpeta'] for c in oferta['copias']}
    fuera = [n for n in nombres if n not in carpeta_de]
    if fuera:
        raise UserError(f"No son copias de prueba de este espacio: {', '.join(fuera)}. No se borra nada.")
    por_carpeta: dict[str, list[str]] = {}
    for n in dict.fromkeys(nombres):
        por_carpeta.setdefault(carpeta_de[n], []).append(n)
    return por_carpeta


def borrar_copias(ws: Any, ctx: Any, por_carpeta: dict[str, list[str]]) -> dict[str, Any]:
    """086:RF-150, RF-151: el guion borra la lista en cada carpeta; lo borrado deja de estar vinculado al espacio."""
    from ...adaptadores.powerfactory_binding import olvidar_vinculo
    from . import services

    total: dict[str, Any] = {'borrados': [], 'no_encontrados': [], 'fallidos': [], 'siguen': []}
    for i, (carpeta, nombres) in enumerate(sorted(por_carpeta.items()), 1):
        ctx.progress(i - 1, len(por_carpeta), carpeta)
        _rc, informe, _rep = services.guion_pf(ws, ctx, 'borrar_copias_prueba_pf.py',
                                                {'folder': carpeta, 'nombres': nombres},
                                                nombre='borrar_copias', cancelable=False)
        if informe.get('error'):
            total['fallidos'] += [{'nombre': n, 'causa': informe['error']} for n in nombres]
            continue
        for clave in total:
            total[clave] += list(informe.get(clave) or [])
    # Lo que ya no está en DIgSILENT (borrado ahora o antes) deja de figurar en el espacio.
    for nombre in total['borrados'] + total['no_encontrados']:
        olvidar_vinculo(ws, nombre)
    ctx.progress(len(por_carpeta), len(por_carpeta), 'hecho')
    ctx.log(f"Copias de prueba: {len(total['borrados'])} borradas, {len(total['no_encontrados'])} ya no estaban, "
            f"{len(total['fallidos']) + len(total['siguen'])} con fallo.")
    if total['fallidos'] or total['siguen']:
        total['estado_trabajo'] = 'parcial'
        total['pendientes'] = [{'alimentador': f.get('nombre') if isinstance(f, dict) else f, 'estado': 'sin borrar',
                                'motivo': f.get('causa') if isinstance(f, dict) else 'sigue en DIgSILENT'}
                               for f in total['fallidos'] + total['siguen']]
    return total


def registrar_rutas_pruebas(app: FastAPI, *, ws_or_404, submit) -> None:
    """La lista de copias de prueba y su borrado, como trabajo de DIgSILENT (086:RF-147 a RF-151)."""
    ruta = '/api/workspaces/{wid}/pruebas/copias-pf'

    @app.get(ruta, response_model=CopiasDePruebaRespuesta)
    def copias_pf(wid: str) -> dict:
        """086:RF-147: solo lee lo guardado en el espacio y el registro; no abre DIgSILENT."""
        return copias_de_prueba(ws_or_404(wid))

    @app.post(ruta + '/borrar', status_code=202, response_model=JobRespuesta, response_model_exclude_unset=True)
    def borrar_copias_pf(wid: str, body: BorrarCopiasIn) -> dict:
        """086:RF-148, RF-150: comprueba la lista antes de encolar; el trabajo toma DIgSILENT por su turno."""
        ws = ws_or_404(wid)
        por_carpeta = comprobar_pedido(ws, body.nombres, body.confirmar)
        n = sum(len(v) for v in por_carpeta.values())
        return submit(ws, 'pf_borrar_copias', f"Borrar {n} {'copia' if n == 1 else 'copias'} de prueba en DIgSILENT",
                      lambda ctx: borrar_copias(ws, ctx, por_carpeta))

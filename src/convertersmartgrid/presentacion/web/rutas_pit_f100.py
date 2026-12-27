"""Las rutas del F-100 del periodo nuevo (spec 107, RF-222 a RF-227): el estado de sus fuentes y de sus hojas de
entrada, el año base, la construcción como trabajo de la web y la descarga del libro.

La construcción también se lanza sola: ``relanzar_si_cambia`` la encola cuando se sube o se reemplaza una fuente del
F-100 (lo llama el registro de fuentes de la web), y no hace nada si la huella de las fuentes no cambió.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ...adaptadores.pit import f100_periodo as f100
from ...dominio.pit import PitError

TIPO = 'pit_f100'
TITULO = 'F-100 del periodo nuevo'


class FuenteF100(BaseModel):
    clase: str
    rotulo: str
    plantilla: bool = False
    cargada: bool
    nombre: str = ''
    huella: str = ''
    fecha: str = ''
    id: str = ''
    origen: str = ''


class HuecoF100(BaseModel):
    hoja: str
    columna: str
    cabecera: str
    celdas: int
    motivo: str


class HojaF100(BaseModel):
    hoja: str
    tipo: str
    clases: list[str] = Field(default_factory=list)
    estado: str
    escritas: int = 0
    vaciadas: int = 0
    conservadas: int = 0
    sustituidas: int = 0
    huecos: list[HuecoF100] = Field(default_factory=list)
    motivo: str = ''


class CierreF100(BaseModel):
    huecos: int = 0
    celdas_sin_fuente: int = 0
    celdas_publicadas: int = 0
    calculadas: list[str] = Field(default_factory=list)
    errores_de_calculo: dict[str, int] = Field(default_factory=dict)
    completo: bool = False


class EstadoF100(BaseModel):
    fuentes: list[FuenteF100]
    hojas: list[HojaF100] = Field(default_factory=list)
    construido: str | None = None
    huella: str | None = None
    libro: str | None = None
    anio_base: int | None = None
    anio_base_plantilla: int | None = None
    al_dia: bool = False
    cierre: CierreF100 | None = None
    motivo: str = ''
    registros: list[dict[str, Any]] = Field(default_factory=list)
    declaradas: dict[str, list[str]] = Field(default_factory=dict)
    f107_muestra: dict[str, int | None] = Field(default_factory=dict)
    sein_maxima: str | None = None
    barras: dict[str, str] = Field(default_factory=dict)


class AjustesF100(BaseModel):
    anio_base: int | None = None
    # «Registros»: letra de columna → medidores, cuando una SET tiene dos barras de la misma tensión (107:RF-232).
    registros: dict[str, list[str]] | None = None
    # La muestra de los modelos del F-107: {'desde': año, 'hasta': año} (107:RF-236).
    f107_muestra: dict[str, int | None] | None = None
    # El instante de la máxima demanda del SEIN del año base, «AAAA-MM-DD HH:MM» (107:RF-229, F-113).
    sein_maxima: str | None = None
    # Alimentador → código de barra del F-100, cuando la estructura no lo ubica (107:RF-341).
    barras: dict[str, str] | None = None


class ConstruirF100(BaseModel):
    forzar: bool = False


class TrabajoF100(BaseModel):
    job: str | None = None
    al_dia: bool = False


def contexto_del_espacio(ws: Any) -> dict[str, Any]:
    """Lo de la empresa que la construcción usa y no es una fuente del F-100 (107:RF-231): la estructura del espacio
    (SET de cada alimentador y de cada medidor de barra) y el libro «medidor por alimentador» de la calibración. Sin
    estructura, «Registros» queda como hueco con su motivo; el resto del libro se construye igual."""
    from . import services
    try:
        estructura = services.estructura_del_espacio(ws)
    except Exception:  # noqa: BLE001 - sin estructura, sus columnas son huecos con su motivo, nunca un fallo
        estructura = None
    medidores = (((getattr(ws, 'demanda', None) or {}).get('medidores')) or {}).get('path')
    medidores = medidores if medidores and Path(medidores).is_file() else None
    # El libro de suministros de la calibración: da el alimentador de cada cliente del F-113 (107:RF-229).
    suministros = (((getattr(ws, 'demanda', None) or {}).get('suministros')) or {}).get('path')
    suministros = suministros if suministros and Path(suministros).is_file() else None
    # Las columnas del libro de la red del área que declara el perfil (``pit.libro_red``): las tensiones del F-102 y
    # del F-120 se leen con ellas (107:RF-235).
    try:
        from ...dominio.perfil_empresa import datos_perfil
        perfil = datos_perfil() or {}
        libro_red = (perfil.get('pit') or {}).get('libro_red') or {}
    except Exception:  # noqa: BLE001 - sin perfil, el libro de la red se lee por las columnas del contrato
        perfil, libro_red = {}, {}
    # Los usuarios libres que el perfil declara (107:RF-9): en el F-113, los de AT que no están en los libros de MT.
    try:
        from ...adaptadores.pit.usuarios_libres import usuarios_del_perfil
        usuarios_perfil = usuarios_del_perfil(perfil)
    except PitError:
        usuarios_perfil = []
    # La tensión de cada código de barra en el .pfd de referencia del espacio, por la carga con que el F-121 lo casa: la
    # del F-102 y del F-120 cuando el libro de la red del área no trae la barra (107:RF-235).
    from ...adaptadores.pit import pfd_pit
    tensiones_pfd = pfd_pit.tensiones_del_analisis(Path(ws.root)) if getattr(ws, 'root', None) else None
    # Las coordenadas del bloque de cargas nuevas están en el CRS del espacio: sin él, el lector rechazaba todas sus
    # filas y ninguna carga nueva llegaba al F-113 (107:RF-332).
    crs = (services.crs_origen(ws) or '') if hasattr(ws, 'options') else ''
    declarado = {**libro_red, '_usuarios': usuarios_perfil} if usuarios_perfil else dict(libro_red)
    if tensiones_pfd:
        declarado['_tensiones_pfd'] = tensiones_pfd['huella']
    if crs:
        declarado['_crs'] = crs
    return {'estructura': estructura, 'medidores': medidores, 'source_crs': crs, 'libro_red': libro_red, 'suministros': suministros,
            'usuarios_perfil': usuarios_perfil, 'tensiones_pfd': tensiones_pfd,
            'huella': f100.huella_de_contexto(medidores, estructura, declarado, suministros)}


def _trabajo(raiz: Path, forzar: bool, contexto: dict[str, Any]) -> Callable[[Any], dict[str, Any]]:
    def correr(ctx: Any) -> dict[str, Any]:
        return f100.construir_en_espacio(raiz, progreso=ctx.log, forzar=forzar, contexto=contexto)
    return correr


def relanzar_si_cambia(submit: Callable[..., Any], ws: Any, *, forzar: bool = False) -> str | None:
    """Encola la construcción si las fuentes o el contexto de la empresa cambiaron desde la última (o si se pide);
    devuelve el id del trabajo, o ``None`` si el libro ya está al día. Sin trabajo doble: una huella igual no
    reconstruye nada."""
    raiz = Path(ws.root)
    contexto = contexto_del_espacio(ws)
    if not forzar and f100.al_dia(raiz, contexto=contexto):
        return None
    job = submit(ws, TIPO, TITULO, _trabajo(raiz, forzar, contexto))
    return job.get('id') if isinstance(job, dict) else getattr(job, 'id', None)


def es_fuente_f100(clase: str) -> bool:
    return clase in f100.clases_f100()


def crear_router_f100(*, ws_or_404: Callable[[str], Any], submit: Callable[..., Any]) -> APIRouter:
    """``submit(ws, tipo, título, fn)``: la cola de la web (la de ``app.py``)."""
    r = APIRouter(prefix='/api/pit/f100', tags=['pit'])

    @r.get('/{wid}', response_model=EstadoF100, response_model_exclude_unset=True)
    def estado_f100(wid: str) -> dict:
        """Las fuentes del F-100 con su estado y las hojas de entrada de la última construcción."""
        ws = ws_or_404(wid)
        return f100.hojas_de_entrada(Path(ws.root), contexto=contexto_del_espacio(ws))

    @r.put('/{wid}/ajustes', response_model=TrabajoF100)
    def ajustes_f100(wid: str, p: AjustesF100) -> dict:
        """El año base del periodo nuevo y los medidores declarados de «Registros»; cambiarlos relanza la
        construcción. Lo que no se envía se conserva."""
        ws = ws_or_404(wid)
        cambios = {k: getattr(p, k) for k in p.model_fields_set}
        try:
            f100.guardar_ajustes(Path(ws.root), **cambios)
        except PitError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'job': relanzar_si_cambia(submit, ws),
                'al_dia': f100.al_dia(Path(ws.root), contexto=contexto_del_espacio(ws))}

    @r.post('/{wid}/construir', response_model=TrabajoF100)
    def construir_f100(wid: str, p: ConstruirF100) -> dict:
        """Relanza a mano la construcción (la automática corre sola al subir cada fuente)."""
        ws = ws_or_404(wid)
        return {'job': relanzar_si_cambia(submit, ws, forzar=p.forzar),
                'al_dia': f100.al_dia(Path(ws.root), contexto=contexto_del_espacio(ws))}

    @r.get('/{wid}/libro')
    def libro_f100(wid: str) -> FileResponse:
        """El libro del periodo nuevo, para descargarlo."""
        ruta = f100.ruta_del_libro(Path(ws_or_404(wid).root))
        if ruta is None:
            raise HTTPException(404, 'Aún no hay libro del periodo nuevo: cargue el F-100 vigente y sus fuentes.')
        return FileResponse(ruta, filename=ruta.name)

    return r

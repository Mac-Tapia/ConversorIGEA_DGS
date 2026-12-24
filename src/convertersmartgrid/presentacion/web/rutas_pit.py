"""Rutas de la web del PIT (``/api/pit/…``), en un ``APIRouter`` propio (spec 107, T13).

El PIT es un estudio aparte del PIDE (107:RF-1), y sus rutas también: ``web/app.py`` solo registra este router
(pactado con el integrador f9; el cableado está en ``para_f9/107_app.txt``). El diagnóstico y las alternativas tardan
más de un segundo, así que son trabajos en cola (P7): carril ``engine`` con el motor abierto, ``powerfactory`` con
DIgSILENT, y progreso por el WebSocket de siempre. Las rutas reciben ficheros del espacio de trabajo; una ruta que
salga de él se rechaza.

El expediente (``POST /api/pit/expediente``, 107-P10c) se arma de punta a punta con ``pit.armado.armar_expediente``,
como trabajo del carril ``engine`` (``powerfactory`` con DIgSILENT, 107:RF-23). Lo que se puede comprobar antes (las
rutas, el área, el libro de la red del perfil y el JSON de alternativas, campo a campo) da 422 antes de encolar. La carpeta de fuentes normativas llega por
``fuentes`` (en la app, la variable ``CSG_FUENTES_NORMATIVAS``); sin ella, el libro F-000 no sale y se dice por qué.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Callable, Mapping

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from ...dominio.pit import PitError
from ...dominio.pit.ambito import reunir
from ...adaptadores.pit import procedimiento
from ...adaptadores.pit.armado import armar_expediente, leer_alternativas
from ...adaptadores.pit.capacidad_set import buscar_junto_al_f100
from ...adaptadores.pit.elementos_modificacion import elementos_de_las_modificaciones, leer_lista_local
from ...adaptadores.pit.escalera import EscaleraPit, confirmacion_en_digsilent
from ...adaptadores.pit import obras_pfd, pfd_pit
from ...adaptadores.pit.obras_aprobadas import leer_obras_del_plan
from ...adaptadores.pit.diagnostico import diagnosticar, emergencia_rm129, limites_de_tension, limites_del_estudio
from ...adaptadores.pit.motores import (ESTUDIOS, MOTORES, capacidad, elegir_motor, estado_de_trabajo, leer_informe_pf,
                                         plan_pf)
from ...adaptadores.pit.por_anio import plan_digsilent_por_anios
from ...adaptadores.pit.red_partida import leer_red_partida
from ...dominio.pit.observaciones import escribir_observaciones, registrar
from ...aplicacion.pit.red_area import desde_ambito, leer_libro_red
from ...dominio.registro_normativo import RegistroError
from ...dominio.util import nombre_seguro, publicar_duradero  # 001:RF-5 (H14): escritura atómica y duradera

__all__ = ['crear_router']


class PedidoDiagnostico(BaseModel):
    workspace_id: str
    area: str
    #: 107:RF-55: sin años, los de la programación (5.9.4) del periodo de la norma; ya no se escriben a mano.
    anios: list[int] | None = Field(default=None, min_length=1)
    periodo: str | None = None
    #: Cada entrada, por su ruta en el espacio o por su fuente de la empresa (109:RF-25); sin ninguna, la vigente.
    libro_red: str | None = None
    proyeccion: str | None = None
    fuente_red_area: str | None = None
    fuente_proyeccion: str | None = None
    #: 107:RF-56: el libro de demanda F-100 (fuente de clase «pit»); sin proyección nombrada, el vigente.
    fuente_f100: str | None = None
    motor: str | None = None
    #: 107:RF-23: con DIgSILENT, el proyecto de transmisión del área y el caso de cada año; sin ellos, los del perfil.
    proyecto_pf: str | None = None
    carpeta_pf: str | None = None
    casos_pf: dict[str, str] | None = None


class PedidoRedPf(BaseModel):
    """107:RF-19: la red del área desde su proyecto de transmisión de DIgSILENT (el del pedido o el del perfil)."""
    workspace_id: str
    area: str
    proyecto_pf: str | None = None
    carpeta_pf: str | None = None
    #: Sin años: la exportación no estudia ningún caso, solo lee la red con su flujo.
    anios: list[int] = Field(default_factory=list)
    casos_pf: dict[str, str] | None = None
    #: 107:RF-243: el caso del que sale la red, ``{carpeta, caso}``; sin él, el del análisis de la base o el activo.
    caso_origen: dict[str, str] | None = None


class PedidoExpediente(BaseModel):
    workspace_id: str
    area: str
    #: 107:RF-55: sin periodo, el siguiente de la norma; sin años, los de su programación (5.9.4).
    periodo: str | None = Field(default=None, min_length=1)
    anios: list[int] | None = Field(default=None, min_length=1)
    libro_red: str | None = None
    proyeccion: str | None = None
    alternativas: str | None = None
    fuente_red_area: str | None = None
    fuente_proyeccion: str | None = None
    fuente_alternativas: str | None = None
    fuente_f100: str | None = None
    alternativa_elegida: str | None = None
    motor: str | None = None
    proyecto_pf: str | None = None
    carpeta_pf: str | None = None
    casos_pf: dict[str, str] | None = None
    #: 107 T64: el estudio año a año dentro del expediente; con DIgSILENT, además sus carpetas «PIT/Año NN».
    por_anios: bool = False
    #: Las cargas nuevas del estudio por años, un JSON del espacio (``[{nombre, alimentador, anio, p_kw, …}]``).
    cargas_nuevas: str | None = None
    #: 114:RF-85, RF-86: el libro F-300/F-400 del PIT aprobado (sin él, el que está junto al F-100) y su alternativa
    #: («Alt1»…), cuando el libro trae varias hojas F-305.
    obras_aprobadas: str | None = None
    alternativa_aprobada: str | None = None
    #: 107:RF-266: la red de partida, un JSON del espacio con las obras ya aprobadas y su documento; y el F-200 con el
    #: que se contrasta su potencia instalada (sin él, el que está junto al F-100).
    red_partida: str | None = None
    fuente_red_partida: str | None = None
    f200: str | None = None
    fuente_f200: str | None = None


class PedidoPfd(BaseModel):
    """107:RF-161 a RF-184: un paso del PIT sobre un .pfd."""
    workspace_id: str
    #: «referencia» (el .pfd vigente que se analiza) o «base» (el del periodo sobre el que se construye).
    rol: str = 'referencia'
    fuente: str | None = None       # un .pfd registrado: se importa en la carpeta del PIT
    proyecto: str | None = None     # uno ya cargado en esa carpeta: no se reimporta
    periodo: str | None = None
    area: str | None = None
    redes_area: list[str] | None = None
    factor_potencia: float | None = Field(default=None, gt=0, le=1)
    exportar: bool = True
    #: 107:RF-187: construir sobre una copia del propio de referencia, sin sus obras del periodo, para compararlo.
    sobre_referencia: bool = False
    #: 107:RF-242: con ``rol`` «base», el F-100 de su propio periodo (fuente «f100_anterior»; sin ella, la vigente) y el
    #: caso ``{carpeta, caso}`` del que sale la red.
    fuente_f100_anterior: str | None = None
    caso_origen: dict[str, str] | None = None


class PedidoObservaciones(BaseModel):
    workspace_id: str
    expediente: str
    observaciones: list[dict[str, Any]]
    referencias: dict[str, dict[str, Any]]


#: 070:RF-79: lo que se sube para el PIT (el libro de la red, la proyección y las alternativas), con su tope por fichero.
EXTENSIONES_ENTRADA = ('.xlsx', '.xlsm', '.xls', '.xlsb', '.json')  # los cuatro libros del lector común
TOPE_ENTRADA = 200 * 2 ** 20
CARPETA_ENTRADAS = 'entradas_pit'
_RESERVADOS = re.compile(r'^(con|prn|aux|nul|com[1-9]|lpt[1-9])$', re.IGNORECASE)


def _dentro(raiz: Path, relativa: str) -> Path:
    ruta = (raiz / relativa).resolve()
    if not ruta.is_relative_to(raiz.resolve()):
        raise HTTPException(400, f'{relativa}: fuera del espacio de trabajo')
    return ruta


def _relativa(raiz: Path, ruta: str | Path) -> str | None:
    """La ruta de una salida dentro del espacio, con «/», para que el panel la descargue (107 T13); fuera, ``None``."""
    try:
        return Path(ruta).resolve().relative_to(raiz.resolve()).as_posix()
    except ValueError:
        return None


def _entrada(raiz: Path, relativa: str | None, fuente: str | None, clase: str, campo: str, *,
             vigente: bool = True) -> Path | None:
    """107:RF-19: una entrada del PIT por su ruta en el espacio, por su fuente de la empresa o, si se pide, la vigente de
    su clase (109:RF-25). Sin ninguna: ``None`` si es opcional; si no, el error dice qué falta."""
    from ...aplicacion import fuentes_empresa as fe

    if relativa:
        return _dentro(raiz, relativa)
    try:
        if fuente:
            return fe.ruta(raiz, fuente)
    except fe.FuenteError as exc:
        raise HTTPException(404, f'{campo}: {exc}') from None
    vig = fe.vigente(raiz, clase) if vigente else None
    if vig is not None:
        return fe.ruta(raiz, vig.id)
    if not vigente:
        return None
    raise PitError(f'{campo}: falta el libro «{clase}» de la empresa: súbalo una vez y lo usan todos los módulos')


def _estado_del_diagnostico(diag: Any) -> dict[str, str]:
    """107:RF-24: «no converge» si el caso base de algún año no converge con el motor abierto; «parcial» si el
    diagnóstico quedó incompleto; nada si salió entero. Una contingencia que no converge es un hallazgo, no un fallo."""
    no_convergen = [f'{a.anio}: el flujo del caso base no converge con el motor abierto' for a in diag.anios
                    if not a.base.converge]
    incompleto = [texto for hay, texto in (
        (diag.faltantes, f'{len(diag.faltantes)} elementos sin sus datos'),
        (diag.incompletos, f'{len(diag.incompletos)} elementos incompletos'),
        (diag.sin_demanda, f'años sin demanda proyectada {diag.sin_demanda}'),
        (diag.huecos_tension, f'{len(diag.huecos_tension)} barras sin criterio de tensión'),
        (diag.cancelado, 'cancelado a medias')) if hay]
    return estado_de_trabajo(no_convergen, incompleto)


def crear_router(jobs: Any, espacio: Callable[[str], Path], perfil: Callable[[], Mapping[str, Any]],
                 normativa: Path, *, licencia: Callable[[], bool] = lambda: False,
                 fuentes: Callable[[], Path | None] = lambda: None,
                 digsilent: Callable[[str, Any, dict, str], tuple[int, dict]] | None = None,
                 importar_pfd: Callable[[str, Any, Path, str], dict] | None = None) -> APIRouter:
    """``jobs``: la cola de la web (``JobManager``); ``espacio``: carpeta de un espacio; ``perfil``: el activo;
    ``fuentes``: la carpeta de fuentes normativas, o ``None``; ``licencia``: si DIgSILENT está disponible en el equipo
    (en la web, ``services.digsilent_disponible``); ``digsilent(espacio, ctx, plan, nombre)``: corre
    ``tools/pit_pf.py`` con el plan y devuelve su código y su informe (en la web, ``services.guion_pf``)."""
    r = APIRouter(prefix='/api/pit', tags=['pit'])

    def _plan_digsilent(p: Any, datos: Mapping[str, Any], area: Any) -> dict[str, Any]:
        """107:RF-23: el plan de ``tools/pit_pf.py``, comprobado antes de encolar."""
        if digsilent is None:
            raise PitError('DIgSILENT no está conectado a esta web: el estudio puede hacerse con el motor abierto')
        return plan_pf(datos, area, p.anios, proyecto=p.proyecto_pf, carpeta=p.carpeta_pf, casos=p.casos_pf)

    def _estudio_digsilent(ctx: Any, workspace_id: str, plan: dict[str, Any], limites: Mapping[str, Any],
                           salida: Path, nombre: str) -> dict[str, Any]:
        """107:RF-23: el estudio del área en DIgSILENT por el carril ``powerfactory``, leído de vuelta y guardado."""
        ctx.progress(0, 1, 'DIgSILENT')
        rc, informe = digsilent(workspace_id, ctx, plan, nombre)
        res = leer_informe_pf(informe, rc, limites)
        salida.parent.mkdir(parents=True, exist_ok=True)
        publicar_duradero(salida, json.dumps(res, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
        ctx.progress(1, 1, 'DIgSILENT')
        return {**res, 'salida': str(salida), 'salida_relativa': _relativa(espacio(workspace_id), salida)}

    def _registro() -> Any:
        """107:RF-52: la Norma Tarifas y las demás, de la biblioteca normativa (la base que recibe la web y la capa del
        usuario, la misma de la pestaña «Biblioteca normativa»); antes, solo ``config/normativa``."""
        try:
            return procedimiento.registro_pit(normativa)
        except RegistroError as exc:
            raise PitError(f'biblioteca normativa: {exc}') from None

    def _f100(raiz: Path, p: Any, area: Any) -> dict[str, Any] | None:
        """107:RF-56: el libro de demanda F-100 del pedido o el vigente, salvo que se nombre una proyección. Uno de otra
        área se rechaza; uno que no es un F-100 solo se rechaza si se nombró (si no, queda la proyección vigente)."""
        if p.proyeccion or p.fuente_proyeccion:
            return None
        libro = procedimiento.libro_f100(raiz, p.fuente_f100)
        if libro is None:
            if p.fuente_f100:
                raise PitError(f'fuente_f100: {p.fuente_f100} no es un libro de la empresa de clase «pit»')
            return None
        if libro.get('error'):
            if p.fuente_f100:
                raise PitError(f'fuente_f100: {libro["error"]}')
            return None
        if libro.get('area') and procedimiento.codigo_de_area(libro['area']) != procedimiento.codigo_de_area(area.codigo):
            raise PitError(f'el F-100 {libro["nombre"]} es del Área de Demanda {libro["area"]}, no de {area.codigo}: '
                           'cargue el del área')
        return libro

    def _obras_aprobadas(raiz: Path, p: Any, f100: Mapping[str, Any] | None) -> Path | None:
        """114:RF-86: el libro F-300/F-400 del PIT aprobado: el nombrado o, sin él, el que está junto al F-100 (del
        pedido o el vigente), como el F-200 de la capacidad de las SET. Sin ninguno, el estudio va sin vinculantes."""
        if p.obras_aprobadas:
            ruta = _dentro(raiz, p.obras_aprobadas)
            if not ruta.is_file():
                raise PitError(f'obras_aprobadas: {ruta.name} no está en el espacio de trabajo')
            return ruta
        if p.red_partida or p.fuente_red_partida:
            # 107:RF-271: con la red de partida declarada, el F-300 que acompaña al F-100 es el plan del mismo periodo que
            # se estudia: tomarlo por aprobado daba por hecho el resultado que hay que justificar.
            return None
        ancla = f100 if f100 is not None else procedimiento.libro_f100(raiz)
        if not ancla or not ancla.get('ruta'):
            return None
        return buscar_junto_al_f100(ancla['ruta'], 'F-300')

    def _red_partida(raiz: Path, p: Any, f100: Mapping[str, Any] | None) -> tuple[dict[str, Any] | None, Path | None]:
        """107:RF-266, RF-269: la red de partida del pedido y el F-200 con el que se contrasta."""
        ruta = _entrada(raiz, p.red_partida, p.fuente_red_partida, 'red_partida', 'red_partida', vigente=False)
        if ruta is None:
            return None, None
        partida = leer_red_partida(ruta)
        f200 = _entrada(raiz, p.f200, p.fuente_f200, 'f200', 'f200', vigente=False)
        if f200 is not None and not f200.is_file():
            raise PitError(f'f200: {f200.name} no está en el espacio de trabajo')
        if f200 is None and f100 and f100.get('ruta'):
            f200 = buscar_junto_al_f100(f100['ruta'], 'F-200')
        return partida, f200

    def _elementos_de_las_modificaciones(res: dict[str, Any], registro: Any, area: Any, fecha: str) -> None:
        """107 T3: los elementos que las modificaciones vigentes del PIT agregan, reprograman o dan de baja, casados por
        huella con las SET y el titular del área, en ``elementos_modificacion.json`` del área. Sin la lista local
        de nombres, los elementos se muestran por su huella y se dice cómo verlos con su nombre."""
        try:
            lista = leer_lista_local()
            elementos = elementos_de_las_modificaciones(registro, fecha, sets=area.set, titulares=area.titulares,
                                                        lista=lista)
        except PitError as exc:
            res['pendientes_del_armado'] = [*res.get('pendientes_del_armado', []),
                                            f'elementos de las modificaciones del PIT: {exc}']
            return
        # Junto a la demanda del F-100 y el diagnóstico de trabajo, fuera de la carpeta del periodo: es consulta del
        # área, no un documento del expediente, y dentro rompía el armado siguiente («documento sin descripción»).
        ruta = Path(res['carpeta']).parent / 'elementos_modificacion.json'
        publicar_duradero(ruta, json.dumps({'elementos': elementos, 'en_la_red': sum(e['en_la_red'] for e in elementos),
                                            'con_nombre': bool(lista)}, ensure_ascii=False, indent=1,
                                           sort_keys=True, default=str) + '\n')
        res['salidas'] = {**res['salidas'], 'elementos_modificacion': str(ruta)}
        if elementos and not lista:
            res['avisos'] = [*res.get('avisos', []), 'los elementos de las modificaciones del PIT se muestran por su '
                             'huella: sin la lista local de nombres (CSG_NORMATIVA_ELEMENTOS) no se ven en claro']

    def _demanda(raiz: Path, area: Any, red: Any, registro: Any, f100: Mapping[str, Any] | None,
                 proyeccion: Path | None) -> tuple[Any, list[dict[str, Any]], dict[str, Any], Any]:
        """(el área, las filas de la demanda, su origen y la demanda por barra): las cargas concentradas del F-121 con
        la traza a su celda (107:RF-56), o la proyección en JSON de la empresa (sin demanda por barra)."""
        if f100 is not None:
            area_d, filas, resumen = procedimiento.demanda_del_f100(f100, area, red, registro)
            por_barra = resumen.pop('_por_anio', None)
            # La traza entera (barra, año y celdas) va a su fichero junto al diagnóstico; la respuesta lleva un ejemplo.
            ruta = raiz / 'expedientes_pit' / area.codigo / 'demanda_f100.json'
            ruta.parent.mkdir(parents=True, exist_ok=True)
            publicar_duradero(ruta, json.dumps(resumen, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
            corto = {k: v for k, v in resumen.items() if k != 'traza'}
            return area_d, filas, {'origen': 'F-100', **corto, 'traza_relativa': _relativa(raiz, ruta)}, por_barra
        return area, json.loads(proyeccion.read_text(encoding='utf-8')), {'origen': 'proyeccion',
                                                                          'fichero': proyeccion.name}, None

    @r.get('/areas')
    def areas(workspace_id: str | None = None) -> dict[str, Any]:
        datos = perfil()
        try:
            registro = _registro()
        except PitError as exc:
            registro, aviso = None, str(exc)
        else:
            aviso = ''
        # 107:RF-54: sin áreas en el perfil, la del libro de demanda F-100 del espacio.
        propuesta = (procedimiento.propuesta_del_f100(procedimiento.libro_f100(espacio(workspace_id)), datos, registro)
                     if workspace_id and not (datos.get('pit') or {}).get('areas') else None)
        # 107:RF-19 (revisión web del 19-11): un perfil sin áreas del PIT es un estado esperado al abrir la pestaña,
        # no un error: lista vacía con su motivo. 107:RF-53: el motivo y cómo declararla, y las que no son del catálogo.
        out = procedimiento.areas_para_la_web(datos, registro, propuesta)
        if aviso:
            out['avisos'].append(aviso)
        return out

    @r.get('/procedimiento')
    def procedimiento_del_pit(workspace_id: str, area: str = '', periodo: str = '') -> dict[str, Any]:
        """107:RF-58: los pasos del estudio en el orden de la Norma Tarifas (5.9), con su estado en el espacio, los
        periodos y años de la norma (RF-55), el F-100 (RF-56), el origen de la red (RF-57) y los formatos (5.7)."""
        try:
            registro = _registro()
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None
        return procedimiento.procedimiento(espacio(workspace_id), perfil(), registro, area=area, periodo=periodo)

    @r.get('/capacidades')
    def capacidades() -> dict[str, Any]:
        return {'motores': list(MOTORES), 'licencia': licencia(),
                'matriz': [{'motor': m, 'estudio': e, 'alcance': capacidad(m, e).alcance,
                            'texto': capacidad(m, e).texto} for m in MOTORES for e in ESTUDIOS]}

    @r.post('/entradas')
    async def entradas(workspace_id: str = Form(...), files: list[UploadFile] = File(...)) -> dict[str, Any]:
        """070:RF-79: el libro de la red, la proyección y las alternativas, dentro del espacio, para pedir el diagnóstico
        o el expediente con sus rutas. Las rutas del PIT solo leen ficheros del espacio."""
        carpeta = espacio(workspace_id) / CARPETA_ENTRADAS
        rutas = []
        for f in files:
            nombre = Path(f.filename or '').name
            raiz = Path(nombre).stem
            if not nombre or Path(nombre).suffix.lower() not in EXTENSIONES_ENTRADA:
                raise HTTPException(422, f'{nombre or "un fichero sin nombre"}: el PIT admite libros de Excel y JSON')
            if nombre_seguro(raiz) != raiz or _RESERVADOS.match(raiz):
                # Lección A8 del 16-11: los nombres reservados de Windows y los caracteres raros no entran en el espacio.
                raise HTTPException(422, f'{nombre}: el nombre solo puede llevar letras, dígitos, «-» y «_»')
            datos = await f.read(TOPE_ENTRADA + 1)
            if len(datos) > TOPE_ENTRADA:
                raise HTTPException(413, f'{nombre}: pasa de {TOPE_ENTRADA // 2 ** 20} MiB')
            carpeta.mkdir(parents=True, exist_ok=True)
            publicar_duradero(carpeta / nombre, datos)
            rutas.append(f'{CARPETA_ENTRADAS}/{nombre}')
        return {'rutas': rutas}

    @r.post('/diagnostico')
    def diagnostico(p: PedidoDiagnostico) -> dict[str, Any]:
        raiz = espacio(p.workspace_id)
        datos = perfil()
        f100 = proyeccion = None
        try:
            motor = elegir_motor(p.motor, licencia())
            registro = _registro()
            # 107:RF-53, RF-54: el área del perfil o la deducida del F-100; fuera del catálogo, un aviso.
            area, datos, avisos_area = procedimiento.area_del_estudio(raiz, datos, registro, p.area)
            periodo, anios = procedimiento.periodo_y_anios(registro, p.periodo, p.anios,       # 107:RF-55
                                                           con_periodo=False)
            p = p.model_copy(update={'anios': anios})
            limites = limites_del_estudio(registro, datos)
            # 107:RF-23: con DIgSILENT la red y la demanda de cada año son las del proyecto de transmisión y su caso;
            # el libro de la red y la proyección son del motor abierto, que arma la red con ellos.
            plan = _plan_digsilent(p, datos, area) if motor == 'digsilent' else None
            if plan is None:
                libro = _entrada(raiz, p.libro_red, p.fuente_red_area, 'red_area', 'libro_red')
                f100 = _f100(raiz, p, area)                                                  # 107:RF-56
                if f100 is None:
                    proyeccion = _entrada(raiz, p.proyeccion, p.fuente_proyeccion, 'proyeccion', 'proyeccion')
                cfg = (datos.get('pit') or {}).get('libro_red')
                if not cfg:
                    raise PitError('pit.libro_red: el perfil no describe el libro de la red')
                emergencia_rm129(datos)  # true sin sustento es un 422 antes de encolar (107 T7, PIT-TEN v2)
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None
        if plan is not None:
            # 107:RF-23: antes, un 409 «corre con tools/pit_pf.py» que ninguna ruta lanzaba; ahora se encola el guion.
            salida_pf = raiz / 'expedientes_pit' / area.codigo / 'diagnostico_digsilent.json'
            job = jobs.submit(p.workspace_id, 'pit_diagnostico', f'Diagnóstico PIT {area.codigo} (DIgSILENT)',
                              lambda ctx: _estudio_digsilent(ctx, p.workspace_id, plan, limites, salida_pf,
                                                             'pit_diagnostico'),
                              digsilent=True)                                    # 002:RF-42
            return {'job': job.id}

        def trabajo(ctx) -> dict[str, Any]:
            elementos = leer_libro_red(libro, cfg)
            red = desde_ambito(reunir(area, elementos))
            red.avisos.extend(elementos.avisos)  # las hojas que no se tomaron, con su nombre (107:RF-12)
            area_d, filas, demanda, por_barra = _demanda(raiz, area, red, registro, f100, proyeccion)
            # La tensión, por barra desde la norma; los huecos y las referencias van a la respuesta (107 T7, PIT-TEN).
            # 114:RF-83 (T42): con el F-100, la demanda va por barra (el .pfd trae una barra de carga por tensión en
            # cada SET y sumarlas por SET las juntaba en una).
            diag = diagnosticar(area_d, red, filas, p.anios, limites, motor=motor, cancel=ctx.cancel,
                                on_progress=lambda i, n, anio: ctx.progress(i, n, f'año {anio}'),
                                tension=limites_de_tension(red, area, registro, datos), registro=registro,
                                demanda=por_barra)
            salida = raiz / 'expedientes_pit' / area.codigo / 'diagnostico_de_trabajo.json'
            salida.parent.mkdir(parents=True, exist_ok=True)
            publicar_duradero(salida, json.dumps(diag.como_dict(), ensure_ascii=False, indent=1, sort_keys=True,
                                                 default=str) + '\n')
            return {'salida': str(salida), 'salida_relativa': _relativa(raiz, salida), 'completo': diag.completo,
                    'avisos': [*avisos_area, *diag.avisos], 'motor': motor, 'anios': list(p.anios),
                    'periodo': periodo, 'demanda': demanda,
                    'huecos_tension': diag.huecos_tension, 'referencias': diag.referencias,
                    **_estado_del_diagnostico(diag)}                                # 107:RF-24

        job = jobs.submit(p.workspace_id, 'pit_diagnostico', f'Diagnóstico PIT {area.codigo}', trabajo)
        return {'job': job.id}

    @r.post('/red/digsilent')
    def red_desde_pf(p: PedidoRedPf) -> dict[str, Any]:
        """107:RF-19, RF-25: la red del área desde su proyecto de transmisión de DIgSILENT, exportada en una copia que se
        borra, escrita como libro de la red (las columnas del perfil) y registrada como fuente «red_area» de la empresa.
        Por qué: con DIgSILENT, el estudio por años pedía además un libro de la red hecho a mano (107 T65)."""
        from ...aplicacion import fuentes_empresa as fe
        from ...aplicacion.pit.red_area import area_electrica, escribir_libro_red

        raiz = espacio(p.workspace_id)
        datos = perfil()
        try:
            area, datos, _avisos = procedimiento.area_del_estudio(raiz, datos, _registro(), p.area)
            base = _plan_digsilent(p, datos, area)
            cfg = (datos.get('pit') or {}).get('libro_red') or {}
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None
        plan = {'copiar_de': base['project'], 'folder': base['folder'], 'project': f'{base["project"]}_csg_red',
                'exportar_red': True, 'area': base['area'], 'titular': base['titular'], 'borrar_copia': True}
        # 107:RF-243: con el análisis de la base, la red sale de su caso, con las cargas del sistema y el código del
        # F-121 en las barras del área.
        previo = pfd_pit.leer_analisis_base(raiz, base['project']) or {}
        origen = p.caso_origen or previo.get('caso_origen')
        if origen:
            plan['caso_origen'] = origen
        if previo.get('cargas_area'):
            plan['cargas_area'] = previo['cargas_area']
            try:
                transmision_kv = procedimiento.tension_de_transmision(_registro())
            except PitError as exc:
                raise HTTPException(422, str(exc)) from None

        def trabajo(ctx) -> dict[str, Any]:
            informe = _guion(p.workspace_id, ctx, plan, 'pit_red_digsilent')
            nombre = nombre_seguro(f'red_{area.codigo}_{base["project"]}') + '.xlsx'
            elementos = informe.get('elementos') or ()
            if plan.get('cargas_area'):                                                    # 107:RF-245
                elementos = area_electrica(elementos, transmision_kv)
            res = escribir_libro_red(elementos, raiz / CARPETA_ENTRADAS / 'red_area' / nombre, cfg)
            fuente = fe.registrar(raiz, 'red_area', res['ruta'], nombre=nombre)
            return {'fuente': fuente.id, 'elementos': res['elementos'], 'sin_columna': res['sin_columna'],
                    'copia': informe.get('copia'), 'proyecto': base['project'], 'caso': informe.get('caso'),
                    'cargas_area': len(plan.get('cargas_area') or ())}

        job = jobs.submit(p.workspace_id, 'pit_pfd', f'PIT: red del área {area.codigo} desde DIgSILENT', trabajo,
                          digsilent=True)
        return {'job': job.id}

    @r.post('/expediente')
    def expediente(p: PedidoExpediente) -> dict[str, Any]:
        raiz = espacio(p.workspace_id)
        datos = perfil()
        proyeccion = None
        try:
            registro = _registro()                                                        # 107:RF-52
            area, datos, avisos_area = procedimiento.area_del_estudio(raiz, datos, registro, p.area)
            periodo, anios = procedimiento.periodo_y_anios(registro, p.periodo, p.anios)  # 107:RF-55
            p = p.model_copy(update={'periodo': periodo, 'anios': anios})
            libro = _entrada(raiz, p.libro_red, p.fuente_red_area, 'red_area', 'libro_red')
            f100 = _f100(raiz, p, area)                                                    # 107:RF-56
            if f100 is None:
                proyeccion = _entrada(raiz, p.proyeccion, p.fuente_proyeccion, 'proyeccion', 'proyeccion')
            # Las alternativas no se toman solas: solo las que se nombran.
            ruta_alternativas = _entrada(raiz, p.alternativas, p.fuente_alternativas, 'alternativas', 'alternativas',
                                         vigente=False)
            motor = elegir_motor(p.motor, licencia())
            if not (datos.get('pit') or {}).get('libro_red'):
                raise PitError('pit.libro_red: el perfil no describe el libro de la red')
            for ruta, campo in ((libro, 'libro_red'), (proyeccion, 'proyeccion'), (ruta_alternativas, 'alternativas')):
                if ruta is not None and not ruta.is_file():
                    raise PitError(f'{campo}: {ruta.name} no está en el espacio de trabajo')
            alternativas = None
            if p.alternativa_elegida and ruta_alternativas is None:
                raise PitError('alternativa_elegida: hay alternativa elegida y no hay alternativas')
            if ruta_alternativas is not None:
                try:
                    alternativas = json.loads(ruta_alternativas.read_text(encoding='utf-8'))
                except (OSError, json.JSONDecodeError) as exc:
                    raise PitError(f'alternativas: {ruta_alternativas.name} no es un JSON ({exc})') from None
                nombres = [a['nombre'] for a in leer_alternativas(alternativas)]
                if p.alternativa_elegida not in nombres:
                    raise PitError(f'alternativa_elegida: {p.alternativa_elegida!r} no está en {nombres}')
            plan = _plan_digsilent(p, datos, area) if motor == 'digsilent' else None
            limites = limites_del_estudio(registro, datos) if plan is not None else {}
            cargas_nuevas: list[dict[str, Any]] = []
            if p.cargas_nuevas:
                if not p.por_anios:
                    raise PitError('cargas_nuevas: solo las usa el estudio por años (por_anios)')
                ruta_nuevas = _dentro(raiz, p.cargas_nuevas)
                try:
                    cargas_nuevas = json.loads(ruta_nuevas.read_text(encoding='utf-8'))
                except (OSError, json.JSONDecodeError) as exc:
                    raise PitError(f'cargas_nuevas: {ruta_nuevas.name} no es un JSON ({exc})') from None
                if not isinstance(cargas_nuevas, list):
                    raise PitError('cargas_nuevas: tiene que ser una lista de cargas')
            ruta_plan = _obras_aprobadas(raiz, p, f100) if p.por_anios else None
            partida, f200 = _red_partida(raiz, p, f100)
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None

        def trabajo(ctx) -> dict[str, Any]:
            datos_e, demanda = datos, None
            if f100 is not None:
                # 107:RF-56: las cargas concentradas del F-121 en la red del libro; el armado lee el área del perfil, así
                # que va el perfil con el área de esas cargas (una por SET).
                elementos = leer_libro_red(libro, datos['pit']['libro_red'])
                area_d, filas, demanda, _por_barra = _demanda(raiz, area, desde_ambito(reunir(area, elementos)),
                                                              registro, f100, None)
                datos_e = procedimiento.perfil_con_area(datos, area_d)
            else:
                filas = json.loads(proyeccion.read_text(encoding='utf-8'))
            estudio = None
            if plan is not None and not p.por_anios:
                # 107:RF-23: el estudio del área en DIgSILENT va junto al expediente; los cuadros salen del motor
                # abierto, que es el que los arma, y el resultado lo dice (cada cifra nombra el motor que la dio).
                estudio = _estudio_digsilent(ctx, p.workspace_id, plan, limites,
                                             raiz / 'expedientes_pit' / area.codigo / p.periodo /
                                             'estudio_digsilent.json', 'pit_expediente')
            # 114:RF-85, RF-86: las obras del PIT aprobado entran como vinculantes; un libro que no se lee no detiene el
            # expediente: se dice entre sus pendientes y el estudio sigue sin ellas.
            plan_aprobado, sin_plan = None, []
            if ruta_plan is not None:
                try:
                    plan_aprobado = leer_obras_del_plan(ruta_plan, alternativa=p.alternativa_aprobada)
                except (PitError, OSError, ValueError) as exc:
                    sin_plan.append(f'obras del PIT aprobado: {exc}; el estudio por años sigue sin ellas')
            hoy = date.today().isoformat()
            res = armar_expediente(raiz, datos_e, registro, area=area.codigo, periodo=p.periodo, anios=p.anios,
                                   libro_red=libro, proyeccion=filas, fecha_apertura=hoy,
                                   alternativas=alternativas, alternativa_elegida=p.alternativa_elegida,
                                   fuentes=fuentes(), motor='abierto', por_anios=p.por_anios,
                                   cargas_nuevas=cargas_nuevas, plan_aprobado=plan_aprobado, cancel=ctx.cancel,
                                   red_partida=partida, f200=f200,
                                   on_progress=ctx.progress)
            res['pendientes_del_armado'] = [*sin_plan, *res.get('pendientes_del_armado', [])]
            _elementos_de_las_modificaciones(res, registro, area, hoy)
            if plan is not None and p.por_anios and res.get('por_anios'):
                # 107 T64: con DIgSILENT, cada año del estudio en «PIT/Año NN» con sus tres casos y escenarios y, en
                # «Con proyecto», las variaciones de las obras heredadas hasta ese año.
                ctx.progress(0, 1, 'DIgSILENT')
                plan_anios = {**plan, 'estudios': ['ComLdf'], 'por_anios': plan_digsilent_por_anios(
                    res['por_anios'], plan['anios'], cargas_nuevas=cargas_nuevas),
                    # 114:RF-80: lo que DIgSILENT verifica de cada obra que propuso la escalera (052:RF-5).
                    'confirmacion': [confirmacion_en_digsilent(
                        EscaleraPit(**e['resultado']), proyecto=plan['project'],
                        casos_por_anio={int(a): c for a, c in plan['anios'].items()})
                        for e in res['por_anios'].get('escaleras') or ()]}
                rc, informe_pf = digsilent(p.workspace_id, ctx, plan_anios, 'pit_expediente')
                salida_pf = Path(res['carpeta']) / 'casos_por_anios_digsilent.json'
                publicar_duradero(salida_pf, json.dumps({'codigo': rc, **(informe_pf or {})}, ensure_ascii=False,
                                                        indent=1, sort_keys=True, default=str) + '\n')
                res['salidas'] = {**res['salidas'], 'casos_por_anios_digsilent': str(salida_pf)}
                estudio = {'completo': rc == 0, 'avisos': list((informe_pf or {}).get('avisos') or ()),
                           'salida_relativa': _relativa(raiz, salida_pf),
                           **({'estado_trabajo': 'fallido', 'motivo': (informe_pf or {}).get('error') or f'código {rc}'}
                              if rc != 0 else {})}
                ctx.progress(1, 1, 'DIgSILENT')
            # 107 T13: el panel descarga las salidas y pide las observaciones con rutas del espacio.
            relativas = {k: _relativa(raiz, v) for k, v in res['salidas'].items()}
            out = {**res, 'carpeta_relativa': _relativa(raiz, res['carpeta']),
                   'salidas_relativas': {k: v for k, v in relativas.items() if v is not None},
                   'periodo': p.periodo, 'anios': list(p.anios)}
            if demanda is not None:
                out['demanda'] = demanda
            if avisos_area:
                out['avisos_area'] = avisos_area
            if estudio is not None:
                out['estudio_digsilent'] = {k: estudio[k] for k in ('completo', 'avisos', 'salida_relativa')}
                out['motores'] = {'cuadros': 'abierto', 'estudio': 'digsilent'}
                out.update({k: estudio[k] for k in ('estado_trabajo', 'motivo') if k in estudio})
            return out

        job = jobs.submit(p.workspace_id, 'pit_expediente', f'Expediente PIT {area.codigo} {p.periodo}', trabajo,
                          digsilent=plan is not None)                              # 002:RF-42: con su guion
        return {'job': job.id}

    # --------------------------------------------------------------- 107:RF-161 a RF-184: el PIT sobre un .pfd
    def _carpeta_pit() -> str:
        try:
            return obras_pfd.carpeta_pit_digsilent(perfil())                          # 107:RF-164
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None

    def _guion(wid: str, ctx: Any, plan: dict[str, Any], nombre: str) -> dict[str, Any]:
        if digsilent is None:
            raise PitError('DIgSILENT no está conectado a esta web')
        rc, informe = digsilent(wid, ctx, plan, nombre)
        if rc != 0 or informe.get('error'):
            raise PitError(f'{nombre}: {informe.get("error") or f"el guion terminó con el código {rc}"}')
        return informe

    def _pasos(raiz: Path) -> list[dict[str, Any]]:
        try:
            pasos = procedimiento.procedimiento(raiz, perfil(), _registro())['pasos']
        except (PitError, RegistroError):
            pasos = []
        return pfd_pit.estado_del_flujo(raiz, pasos)

    def _exigir_f121(raiz: Path, f100: dict[str, Any]) -> None:
        """107:RF-204: el diagnóstico (caso 20xx_D) y la construcción esperan al F-121 del F-100: sin él se dice antes de
        encolar nada en DIgSILENT."""
        f121 = pfd_pit.f121_del_f100(raiz, f100)
        if not f121['listo']:
            raise HTTPException(422, f121['motivo'])

    @r.get('/pfd')
    def pfd_estado(workspace_id: str) -> dict[str, Any]:
        """107:RF-172 a RF-176, RF-183: lo que el módulo PIT muestra del flujo del .pfd: la carpeta del PIT en
        DIgSILENT, los .pfd registrados, los ya cargados de la última relectura, el F-100 del espacio con su periodo y el
        aviso si no casa, los pasos con su numeral y estado, y el análisis y la construcción con sus descargas."""
        raiz = espacio(workspace_id)
        try:
            carpeta = obras_pfd.carpeta_pit_digsilent(perfil())
            falta_carpeta = None
        except PitError as exc:
            carpeta, falta_carpeta = None, str(exc)
        estado = pfd_pit.leer_estado(raiz)
        registrados = pfd_pit.pfds_del_espacio(raiz)
        f100 = pfd_pit.f100_del_espacio(raiz)
        referencia = estado.get('referencia') or {}
        try:
            registro = _registro()
        except PitError:
            registro = None
        aviso = pfd_pit.aviso_de_periodos(referencia.get('periodo', ''), (f100 or {}).get('periodo', ''), registro)
        descargas = {k: _relativa(raiz, v) for k, v in ((estado.get('analisis') or {}).get('ficheros') or {}).items()}
        for k, v in ((estado.get('construccion') or {}).get('ficheros') or {}).items():          # 107:RF-189
            descargas[k] = _relativa(raiz, v)
        pfd = (estado.get('construccion') or {}).get('pfd')
        if pfd:
            descargas['pfd'] = _relativa(raiz, pfd)
        return {'carpeta': carpeta, 'falta_carpeta': falta_carpeta, 'registrados': registrados,
                'ya_cargados': pfd_pit.ya_cargados(estado.get('carpeta_releida') or {}, registrados,
                                                   estado.get('declarados')),
                'referencia': estado.get('referencia'), 'base': estado.get('base'),
                'f100': {k: v for k, v in (f100 or {}).items() if k != 'ruta'} or None, 'aviso_periodo': aviso,
                'f121': pfd_pit.f121_del_f100(raiz, f100),                                # 107:RF-204
                'analisis': {k: v for k, v in (estado.get('analisis') or {}).items() if k != 'ficheros'} or None,
                'construccion': estado.get('construccion'), 'pasos': _pasos(raiz),
                'descargas': {k: v for k, v in descargas.items() if v}}

    @r.post('/pfd')
    async def pfd_cargar(workspace_id: str = Form(...), periodo: str = Form(...), area: str = Form(...),
                         ruta: str | None = Form(None), file: UploadFile | None = File(None)) -> dict[str, Any]:
        """107:RF-161, RF-162: el .pfd subido o por su ruta, registrado en el espacio con su huella y el periodo que
        declara el operador; reemplazable por periodo y área. Lo que no es un .pfd se rechaza antes de copiar nada."""
        raiz = espacio(workspace_id)
        try:
            if file is not None:
                nombre = Path(file.filename or '').name
                if Path(nombre).suffix.lower() != '.pfd' or nombre_seguro(Path(nombre).stem) != Path(nombre).stem:
                    raise PitError(f'{nombre or "el fichero"}: se sube un .pfd de DIgSILENT con un nombre de letras, '
                                   'dígitos, «-» y «_»')
                destino = raiz / CARPETA_ENTRADAS / 'pfd' / nombre
                destino.parent.mkdir(parents=True, exist_ok=True)
                with destino.open('wb') as salida:                  # por trozos: un .pfd puede pasar de 1 GiB
                    while trozo := await file.read(2 ** 20):
                        salida.write(trozo)
                origen = destino
            elif ruta:
                origen = Path(ruta)
                if not origen.is_absolute():
                    origen = _dentro(raiz, ruta)
            else:
                raise PitError('falta el .pfd: súbalo o dé su ruta')
            return pfd_pit.registrar_pfd(raiz, origen, periodo=periodo, area=area)
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None


    @r.post('/pfd/releer')
    def pfd_releer(p: PedidoPfd) -> dict[str, Any]:
        """107:RF-173: relee la carpeta del PIT en DIgSILENT (sin activar ni cambiar nada)."""
        carpeta = _carpeta_pit()
        raiz = espacio(p.workspace_id)

        def trabajo(ctx) -> dict[str, Any]:
            informe = _guion(p.workspace_id, ctx, {'listar_carpeta': True, 'folder': carpeta}, 'pit_pfd_releer')
            pfd_pit.guardar_estado(raiz, carpeta_releida=informe)
            return {'modelos': len(informe.get('modelos') or ()), 'copias': len(informe.get('copias') or ())}

        return {'job': jobs.submit(p.workspace_id, 'pit_pfd', 'PIT: releer la carpeta', trabajo, digsilent=True).id}

    @r.post('/pfd/elegir')
    def pfd_elegir(p: PedidoPfd) -> dict[str, Any]:
        """107:RF-174: un .pfd ya cargado como referencia o base, sin reimportarlo."""
        raiz = espacio(p.workspace_id)
        estado = pfd_pit.leer_estado(raiz)
        cargados = pfd_pit.ya_cargados(estado.get('carpeta_releida') or {}, pfd_pit.pfds_del_espacio(raiz),
                                       estado.get('declarados'))
        try:
            return pfd_pit.elegir_cargado(raiz, p.proyecto or '', cargados, rol=p.rol, periodo=p.periodo or '',
                                          area=p.area or '')
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None

    def _modelo(wid: str, ctx: Any, raiz: Path, p: Any, carpeta: str, *, borrar: bool) -> tuple[dict, dict]:
        """El diagnóstico del .pfd pedido y lo que se eligió: uno registrado se importa en la carpeta del PIT (el
        diagnóstico de la importación es de solo lectura); uno ya cargado se lee sobre una copia (RF-165)."""
        if p.fuente:
            from ...aplicacion import fuentes_empresa as fe

            fuente = next((f for f in pfd_pit.pfds_del_espacio(raiz) if f['id'] == p.fuente), None)
            if fuente is None:
                raise PitError(f'fuente {p.fuente}: no es un .pfd registrado en el espacio')
            if importar_pfd is None:
                raise PitError('esta web no importa .pfd en DIgSILENT')
            imp = importar_pfd(wid, ctx, fe.ruta(raiz, p.fuente), carpeta)
            diag = json.loads(Path(imp['report_path']).read_text(encoding='utf-8'))
            proyecto = ((diag.get('proyectos') or [{}])[0]).get('proyecto')
            sel = {'proyecto': proyecto, 'sha256': fuente['huella'], 'periodo': fuente['periodo'],
                   'area': fuente['area'], 'origen': 'importado'}
            if not borrar:
                copia = _guion(wid, ctx, {'copiar_de': proyecto, 'folder': carpeta, 'project': f'{proyecto}_csg',
                                          'leer_modelo': True, 'periodo': fuente['periodo']}, 'pit_pfd_leer')
                return copia['diagnostico'], {**sel, 'copia': copia['copia']['copia']}
            return diag, sel
        sel = pfd_pit.leer_estado(raiz).get(p.rol) or {}
        proyecto = p.proyecto or sel.get('proyecto')
        if not proyecto:
            raise PitError(f'falta el .pfd {p.rol}: súbalo, dé su ruta o elija uno ya cargado')
        informe = _guion(wid, ctx, {'copiar_de': proyecto, 'folder': carpeta, 'project': f'{proyecto}_csg',
                                    'leer_modelo': True, 'borrar_copia': borrar, 'periodo': sel.get('periodo')},
                         'pit_pfd_leer')
        return informe['diagnostico'], {**sel, 'proyecto': proyecto, 'copia': informe['copia']['copia']}

    @r.post('/pfd/analizar')
    def pfd_analizar(p: PedidoPfd) -> dict[str, Any]:
        """107:RF-177 a RF-180, RF-183: estructura del .pfd de referencia y su F-121 por caso, con la regla."""
        carpeta = _carpeta_pit()
        raiz = espacio(p.workspace_id)
        f100 = pfd_pit.f100_del_espacio(raiz)
        if f100 is None:
            raise HTTPException(422, 'falta el F-100 del área en el espacio (clase «pit»): súbalo una vez')
        _exigir_f121(raiz, f100)                                                       # 107:RF-204

        anterior = None
        if p.rol == 'base':
            from ...aplicacion import fuentes_empresa as fe

            fuente = p.fuente_f100_anterior or getattr(fe.vigente(raiz, 'f100_anterior'), 'id', None)
            if not fuente:
                raise HTTPException(422, 'falta el F-100 del periodo del .pfd base (clase «f100_anterior»): dice qué '
                                         'carga del modelo lleva cada barra')
            anterior = fe.ruta(raiz, fuente)

        def trabajo_base(ctx) -> dict[str, Any]:
            diag, sel = _modelo(p.workspace_id, ctx, raiz, p, carpeta, borrar=True)
            pfd_pit.guardar_estado(raiz, base={k: v for k, v in sel.items() if k != 'copia'})
            cfg = (perfil().get('pit') or {}).get('digsilent') or {}
            res = pfd_pit.analizar_base(raiz, diag, anterior, f100['ruta'], proyecto=sel['proyecto'],
                                        declaradas=cfg.get('cargas_f121'), en_barras=cfg.get('barras_f121'),
                                        caso_origen=p.caso_origen or cfg.get('caso_origen'))
            return {'barras': len(res['regla']['barras']), 'cargas': len(res['cargas_area']),
                    'huecos': res['regla']['huecos'], 'caso_origen': res['caso_origen']}

        if p.rol == 'base':                                                            # 107:RF-242
            return {'job': jobs.submit(p.workspace_id, 'pit_pfd', 'PIT: analizar el .pfd base', trabajo_base,
                                       digsilent=True).id}

        def trabajo(ctx) -> dict[str, Any]:
            diag, sel = _modelo(p.workspace_id, ctx, raiz, p.model_copy(update={'rol': 'referencia'}), carpeta,
                                borrar=True)
            pfd_pit.guardar_estado(raiz, referencia=sel)
            res = pfd_pit.analizar_referencia(raiz, diag, f100['ruta'], redes_area=p.redes_area)
            return {'resumen': res['resumen'],
                    'descargas': {k: _relativa(raiz, v) for k, v in res['ficheros'].items()}}

        return {'job': jobs.submit(p.workspace_id, 'pit_pfd', 'PIT: analizar el .pfd de referencia', trabajo,
                                   digsilent=True).id}

    @r.post('/pfd/construir')
    def pfd_construir(p: PedidoPfd) -> dict[str, Any]:
        """107:RF-181, RF-182: sobre una copia del .pfd base, la organización del de referencia con el F-121 por la
        regla y las obras por carpeta de plan; el .pfd resultante y su comparación con la referencia."""
        carpeta = _carpeta_pit()
        raiz = espacio(p.workspace_id)
        f100 = pfd_pit.f100_del_espacio(raiz)
        ruta_analisis = raiz / pfd_pit.CARPETA / 'analisis.json'
        if f100 is not None:
            _exigir_f121(raiz, f100)                                                   # 107:RF-204
        if f100 is None or not ruta_analisis.is_file():
            raise HTTPException(422, 'primero el F-100 en el espacio y el análisis del .pfd de referencia')

        def trabajo(ctx) -> dict[str, Any]:
            analisis = json.loads(ruta_analisis.read_text(encoding='utf-8'))
            # 107:RF-187: sobre una copia del propio de referencia (sin sus obras del periodo) o del .pfd base.
            rol = 'referencia' if p.sobre_referencia else 'base'
            base, sel = _modelo(p.workspace_id, ctx, raiz, p.model_copy(update={'rol': rol}), carpeta,
                                borrar=False)
            if not p.sobre_referencia:
                pfd_pit.guardar_estado(raiz, base=sel)
            salida = raiz / pfd_pit.CARPETA / f'{nombre_seguro(sel["copia"])}.pfd' if p.exportar else None
            periodo = p.periodo or f100.get('periodo')
            # 107:RF-241, RF-244: entran las obras del estudio del conversor, sobre el vigente o sobre el anterior.
            estudio = pfd_pit.estudio_del_conversor(raiz, sel.get('area') or '', periodo) if periodo else None
            analisis_base = None if p.sobre_referencia else pfd_pit.leer_analisis_base(raiz, sel['proyecto'])
            if not p.sobre_referencia and analisis_base is None:
                raise PitError('analice antes el .pfd base con el F-100 de su periodo: sin eso su demanda no se escribe')
            plan = pfd_pit.plan_de_construccion(analisis, f100['ruta'], copia=sel['copia'], carpeta=carpeta,
                                                base=base, factor_potencia=p.factor_potencia,
                                                exportar=str(salida) if salida else None,
                                                periodo=periodo, sobre_referencia=p.sobre_referencia,
                                                estudio=estudio, analisis_base=analisis_base)
            if digsilent is None:
                raise PitError('DIgSILENT no está conectado a esta web')
            rc, informe = digsilent(p.workspace_id, ctx, plan, 'pit_pfd_construir')
            res = pfd_pit.cerrar_construccion(raiz, analisis, {**informe, 'plan': plan,
                                                               'copia': {'copia': sel['copia']}})
            return {'misma': res['comparacion']['misma'], 'diferencias': res['comparacion']['diferencias'][:50],
                    'huecos': res['huecos'][:50], 'copia': sel['copia'],
                    'obras_del_conversor': len((estudio or {}).get('obras') or ()),
                    'pfd': _relativa(raiz, salida) if salida and salida.is_file() else None,
                    **({'estado_trabajo': 'fallido', 'motivo': informe.get('error') or f'código {rc}'}
                       if rc != 0 else {})}

        return {'job': jobs.submit(p.workspace_id, 'pit_pfd', 'PIT: construir sobre el .pfd base', trabajo,
                                   digsilent=True).id}

    @r.post('/observaciones')
    def observaciones(p: PedidoObservaciones) -> dict[str, Any]:
        carpeta = _dentro(espacio(p.workspace_id), p.expediente)
        try:
            obs = registrar(p.observaciones, p.referencias)
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None
        ruta = escribir_observaciones(carpeta / 'observaciones.json', obs)
        return {'observaciones': len(obs), 'fichero': str(ruta)}

    return r

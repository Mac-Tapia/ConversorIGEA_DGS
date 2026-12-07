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
from ...adaptadores.pit.diagnostico import diagnosticar, emergencia_rm129, limites_de_tension, limites_del_estudio
from ...adaptadores.pit.motores import (ESTUDIOS, MOTORES, capacidad, elegir_motor, estado_de_trabajo, leer_informe_pf,
                                         plan_pf)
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
                 digsilent: Callable[[str, Any, dict, str], tuple[int, dict]] | None = None) -> APIRouter:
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

    def _demanda(raiz: Path, area: Any, red: Any, registro: Any, f100: Mapping[str, Any] | None,
                 proyeccion: Path | None) -> tuple[Any, list[dict[str, Any]], dict[str, Any]]:
        """(el área, las filas de la demanda, su origen): las cargas concentradas del F-121 con la traza a su celda
        (107:RF-56), o la proyección en JSON de la empresa."""
        if f100 is not None:
            area_d, filas, resumen = procedimiento.demanda_del_f100(f100, area, red, registro)
            # La traza entera (barra, año y celdas) va a su fichero junto al diagnóstico; la respuesta lleva un ejemplo.
            ruta = raiz / 'expedientes_pit' / area.codigo / 'demanda_f100.json'
            ruta.parent.mkdir(parents=True, exist_ok=True)
            publicar_duradero(ruta, json.dumps(resumen, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n')
            corto = {k: v for k, v in resumen.items() if k != 'traza'}
            return area_d, filas, {'origen': 'F-100', **corto, 'traza_relativa': _relativa(raiz, ruta)}
        return area, json.loads(proyeccion.read_text(encoding='utf-8')), {'origen': 'proyeccion',
                                                                          'fichero': proyeccion.name}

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
            area_d, filas, demanda = _demanda(raiz, area, red, registro, f100, proyeccion)
            # La tensión, por barra desde la norma; los huecos y las referencias van a la respuesta (107 T7, PIT-TEN).
            diag = diagnosticar(area_d, red, filas, p.anios, limites, motor=motor, cancel=ctx.cancel,
                                on_progress=lambda i, n, anio: ctx.progress(i, n, f'año {anio}'),
                                tension=limites_de_tension(red, area, registro, datos), registro=registro)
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
        except PitError as exc:
            raise HTTPException(422, str(exc)) from None

        def trabajo(ctx) -> dict[str, Any]:
            datos_e, demanda = datos, None
            if f100 is not None:
                # 107:RF-56: las cargas concentradas del F-121 en la red del libro; el armado lee el área del perfil, así
                # que va el perfil con el área de esas cargas (una por SET).
                elementos = leer_libro_red(libro, datos['pit']['libro_red'])
                area_d, filas, demanda = _demanda(raiz, area, desde_ambito(reunir(area, elementos)), registro, f100,
                                                  None)
                datos_e = procedimiento.perfil_con_area(datos, area_d)
            else:
                filas = json.loads(proyeccion.read_text(encoding='utf-8'))
            estudio = None
            if plan is not None:
                # 107:RF-23: el estudio del área en DIgSILENT va junto al expediente; los cuadros salen del motor
                # abierto, que es el que los arma, y el resultado lo dice (cada cifra nombra el motor que la dio).
                estudio = _estudio_digsilent(ctx, p.workspace_id, plan, limites,
                                             raiz / 'expedientes_pit' / area.codigo / p.periodo /
                                             'estudio_digsilent.json', 'pit_expediente')
            res = armar_expediente(raiz, datos_e, registro, area=area.codigo, periodo=p.periodo, anios=p.anios,
                                   libro_red=libro, proyeccion=filas, fecha_apertura=date.today().isoformat(),
                                   alternativas=alternativas, alternativa_elegida=p.alternativa_elegida,
                                   fuentes=fuentes(), motor='abierto', cancel=ctx.cancel, on_progress=ctx.progress)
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

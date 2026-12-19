"""117:RF-5, RF-7, RF-8, RF-22, RF-23: los estudios del motor abierto en la web, aparte de DIgSILENT y a la vez.

Usuario, 2026-12-06: «si no hay DIgSILENT, el conversor trabaja con el motor open source». Hasta entonces cada estudio
de la web pedía DIgSILENT. Aquí:

- ``CarrilAbierto``: el carril del motor abierto dentro de una corrida de estudios de DIgSILENT. Cada estudio que el
  abierto implementa se lanza en su hilo, sobre la red del gemelo del mismo caso, antes de que DIgSILENT lo corra; los
  dos terminan cuando terminan y cada uno deja lo suyo en ``<espacio>/estudios/<id>/``, con la comparación cuando están
  los dos (``motores_estudio.despacho.guardar_resultado``). El abierto nunca toma el recurso de DIgSILENT (002:RF-42) ni
  hace esperar a su carril, y su fallo no corta la corrida (RF-8).
- La ruta ``estudios-abiertos``: sin DIgSILENT, los estudios con el motor abierto solo, como trabajo de su carril
  («abierto», ``jobs.CARRIL_DE_TIPO``), y la lista de lo estudiado con el motor, el estado y la comparación (RF-23).
- ``motor-abierto``: qué estudio ofrece el motor abierto en este equipo, con su estado y su motivo (RF-22).
- ``calibracion-abierta`` (RF-12, 117 T13): sin DIgSILENT, la calibración a la máxima de cabecera con el motor abierto,
  sobre la red del modelo convertido (``motores_estudio.grafo_modelo``) y con la máxima que buscó la web. Deja el
  informe de cada alimentador con la forma del de DIgSILENT y los grafos de «Caso base» y «Sin proyecto», que los
  estudios abiertos usan con el proyecto ``abierto:<token>``. Hasta el 2026-12-09 la red solo salía de la captura del
  gemelo tras un flujo de DIgSILENT, y en un equipo sin él no había nada que calibrar ni que estudiar.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from ...adaptadores.motores_estudio import despacho
from ...dominio.motor_estudios import (
    ABIERTO,
    DIGSILENT,
    ESTADO_ABIERTO,
    PedidoEstudio,
    ResultadoEstudio,
)
from ...dominio.util import nombre_seguro
from .api_contract import JobRespuesta
from .requisitos import UserError

KIND = 'estudio_abierto'
#: 117:RF-12: la calibración con el motor abierto, en el mismo carril (``jobs.CARRIL_DE_TIPO``).
KIND_CALIBRACION = 'calibracion_abierta'
#: Dónde guarda el espacio cada calibración abierta, una carpeta por token.
CARPETA_CALIBRACIONES = 'calibraciones_abiertas'
#: El proyecto de los estudios abiertos sobre una calibración abierta: no hay proyecto de DIgSILENT.
PREFIJO_PROYECTO = 'abierto:'
#: Los casos que deja la calibración abierta; «Cargas nuevas» y «Con proyecto» siguen en DIgSILENT.
GRAFO_DEL_CASO = {'Caso base': 'grafo_caso_base.json', 'caso_base': 'grafo_caso_base.json',
                  'Sin proyecto': 'grafo_sin_proyecto.json', 'sin_proyecto': 'grafo_sin_proyecto.json',
                  'sin': 'grafo_sin_proyecto.json'}
#: El caso del gemelo de cada caso de la web (``services.CASO_DEL_ROL`` más el «Caso base»).
CASO_DEL_GEMELO = {'Caso base': 'caso_base', 'Sin proyecto': 'sin_proyecto', 'Cargas nuevas': 'cargas_nuevas',
                   'Con proyecto': 'con_proyecto', 'sin': 'sin_proyecto', 'cargas': 'cargas_nuevas',
                   'con': 'con_proyecto'}


class PedidoEstudiosAbiertos(BaseModel):
    """Lo que pide el operador: los estudios, el caso y el año, sobre la red del gemelo del proyecto."""
    model_config = ConfigDict(extra='forbid')
    project: str = Field(min_length=1, max_length=256)
    estudios: list[str] = Field(min_length=1, max_length=64)
    caso: str = Field(default='Sin proyecto', max_length=64)
    anio: int | None = None
    opciones: dict[str, Any] = Field(default_factory=dict)


class EstudioOfrecido(BaseModel):
    """117:RF-22: un estudio del motor abierto en este equipo."""
    model_config = ConfigDict(extra='forbid')
    estudio: str
    madurez: str
    motores: list[str]
    instalados: list[str]
    ofrecido: bool
    motivo: str
    con: Literal['los dos', 'abierto', 'digsilent', 'ninguno']


class MotorAbiertoRespuesta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    # El título se escribe aquí: Pydantic lo deriva del nombre del campo, con la i minúscula, y así salía en la web.
    digsilent: bool = Field(title='DIgSILENT')
    estudios: list[EstudioOfrecido]


class EstudioGuardado(BaseModel):
    """117:RF-23: un estudio guardado: el motor entregado, el estado de cada motor y la comparación si corrieron los
    dos."""
    model_config = ConfigDict(extra='forbid')
    id: str | None = None
    estudio: str
    caso: str | None = None
    anio: int | None = None
    plan: list[str] = Field(default_factory=list)
    entregado: str | None = None
    notas: list[str] = Field(default_factory=list)
    motores: dict[str, dict[str, Any]] = Field(default_factory=dict)
    pendientes: list[str] = Field(default_factory=list)
    dentro_de_tolerancia: bool | None = None
    comparacion: dict[str, Any] | None = None
    resultados: dict[str, dict[str, Any] | None] | None = None


class EstudiosAbiertosRespuesta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    estudios: list[EstudioGuardado]


class PedidoCalibracionAbierta(BaseModel):
    """117:RF-12: la máxima de cabecera que buscó la web (su trabajo) y los alimentadores convertidos que se calibran;
    sin ninguno, todos los de la máxima."""
    model_config = ConfigDict(extra='forbid')
    job_id: str = Field(min_length=1, max_length=64)
    alimentadores: list[str] = Field(default_factory=list, max_length=5000)
    tolerancia: float = Field(default=0.01, gt=0, le=0.2)


class CalibracionAbierta(BaseModel):
    """117:RF-12: una calibración con el motor abierto: el informe de cada alimentador con las claves del de DIgSILENT
    (``status``, ``cuadrado``, ``objetivo``, ``cabecera``, ``perdidas``, ``desvio``) y el proyecto de sus estudios."""
    model_config = ConfigDict(extra='forbid')
    token: str
    proyecto: str
    fecha: str
    motor: str
    version: str | None = None
    tolerancia: float
    alimentadores: list[str]
    cuadrados: list[str]
    informes: dict[str, dict[str, Any]]
    sin_maxima: dict[str, str] = Field(default_factory=dict)
    avisos: list[str] = Field(default_factory=list)
    casos: list[str] = Field(default_factory=list)


class CalibracionesAbiertasRespuesta(BaseModel):
    model_config = ConfigDict(extra='forbid')
    calibraciones: list[CalibracionAbierta]


def carpeta_estudios(ws) -> Path:
    return Path(ws.root) / 'estudios'


def carpeta_calibraciones(ws) -> Path:
    """117:RF-12: ``<espacio>/calibraciones_abiertas/<token>/`` con ``calibracion.json``, ``informes/<alimentador>.json``
    y los grafos de sus casos."""
    return Path(ws.root) / CARPETA_CALIBRACIONES


def _escribir_json(ruta: Path, datos: Any) -> None:
    import json

    from ...dominio.util import publicar_duradero

    publicar_duradero(ruta, json.dumps(datos, ensure_ascii=False, indent=1, default=str))   # 001:RF-5


def _leer_json(ruta: Path) -> Any:
    import json

    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def objetivos_de_la_maxima(filas: list[Mapping[str, Any]], alimentadores: list[str]
                           ) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """117:RF-12: el objetivo de cada alimentador desde la tabla de la máxima (``objetivo_de``, el mismo de la
    calibración de DIgSILENT: el kVAR desde el FP si el medidor no lo trae, 088:RF-14) y, aparte, los que no tienen
    una máxima válida con su motivo (022:RF-112: quedan sin calibrar, no paran a los demás)."""
    from ...dominio.ajuste_cabecera import AjusteError, objetivo_de

    pedidos = {a.strip() for a in alimentadores if a.strip()}
    objetivos: dict[str, dict[str, Any]] = {}
    sin_maxima: dict[str, str] = {}
    for fila in filas:
        alimentador = str(fila.get('alimentador') or '').strip()
        if not alimentador or (pedidos and alimentador not in pedidos):
            continue
        try:
            o = objetivo_de(fila)
        except AjusteError as exc:
            sin_maxima[alimentador] = str(exc)
            continue
        objetivos[alimentador] = {'kw': o.kw, 'kvar': o.kvar, 'medidor': o.medidor, 'fecha': o.fecha}
    for a in sorted(pedidos - set(objetivos) - set(sin_maxima)):
        sin_maxima[a] = 'no está en la tabla de la máxima de cabecera: búsquela con él marcado'
    return objetivos, sin_maxima


def calibrar_con_abierto(ws, filas: list[Mapping[str, Any]], pedido: PedidoCalibracionAbierta, ctx, *,
                         modelo_de: Callable[[Any, str], Any]) -> dict[str, Any]:
    """117:RF-7, RF-12: sin DIgSILENT, cada alimentador a su máxima de cabecera con el motor abierto, todos en el mismo
    flujo como la calibración por proyecto de DIgSILENT (021:RF-54 a RF-58).

    La red sale del modelo convertido de cada alimentador (``modelo_de``, el de ``services.build_model``: las reglas
    del proyecto y la corrección del oráculo, igual que el DGS). Todas sus cargas escalan: sin el cruce del libro de
    clientes no hay fijas, igual que la de DIgSILENT sin libro de clientes (035), y su informe lo dice."""
    from datetime import datetime

    from ...adaptadores.motores_estudio.caso import poner_demanda
    from ...adaptadores.motores_estudio.calibracion import calibrar
    from ...adaptadores.motores_estudio.grafo_modelo import grafo_de_modelo, unir_grafos
    from ...adaptadores.motores_estudio.red import EstudioAbiertoError

    objetivos, sin_maxima = objetivos_de_la_maxima(list(filas), pedido.alimentadores)
    if not objetivos:
        raise UserError('Ningún alimentador tiene una máxima de cabecera válida para calibrar: '
                        + '; '.join(f'{a}: {m}' for a, m in sorted(sin_maxima.items())[:5]))
    grafos, avisos = [], []
    orden = sorted(objetivos)
    for i, alimentador in enumerate(orden):
        ctx.progress(i, len(orden) + 1, f'Red de {alimentador}')
        try:
            grafos.append((alimentador, grafo_de_modelo(modelo_de(ws, alimentador), alimentador)))
        except UserError as exc:
            sin_maxima[alimentador] = f'sin red convertida: {exc}'
            objetivos.pop(alimentador)
    if not grafos:
        raise UserError('Ninguno de los alimentadores de la máxima tiene su red convertida en este espacio: '
                        'conviértalos antes.')
    red = unir_grafos(grafos)
    avisos.extend(red.pop('avisos'))
    ctx.progress(len(orden), len(orden) + 1, 'Calibración con el motor abierto')
    try:
        r = calibrar(red, objetivos, tolerancia=pedido.tolerancia)
    except EstudioAbiertoError as exc:
        raise UserError(f'La calibración abierta no se puede plantear: {exc}') from exc
    sin_fijas = ('Sin fijas: con el motor abierto todas las cargas escalan, como la calibración de DIgSILENT sin libro '
                 'de clientes.')
    informes = {a: {**inf, 'avisos': [*inf.get('avisos', []), sin_fijas]} for a, inf in r.evidencia['informes'].items()}
    calibrada = {**red, 'nodos': {n: (poner_demanda(d, *r.evidencia['demanda_calibrada'][n])
                                      if n in r.evidencia['demanda_calibrada'] else d)
                                  for n, d in red['nodos'].items()}}
    token = datetime.now().strftime('%Y%m%d_%H%M%S')
    carpeta = carpeta_calibraciones(ws) / token
    _escribir_json(carpeta / GRAFO_DEL_CASO['Caso base'], red)
    _escribir_json(carpeta / GRAFO_DEL_CASO['Sin proyecto'], calibrada)
    for a, inf in informes.items():
        _escribir_json(carpeta / 'informes' / f'{nombre_seguro(a, defecto="alimentador")}.json', inf)
    resumen = {'token': token, 'proyecto': PREFIJO_PROYECTO + token, 'fecha': datetime.now().isoformat(timespec='seconds'),
               'motor': r.motor, 'version': r.version, 'tolerancia': pedido.tolerancia, 'job_id': pedido.job_id,
               'alimentadores': sorted(informes), 'cuadrados': sorted(a for a, i in informes.items() if i.get('cuadrado')),
               'informes': informes, 'sin_maxima': sin_maxima, 'avisos': avisos + list(r.diagnosticos),
               'casos': ['Caso base', 'Sin proyecto'], 'huella_modelo': r.evidencia.get('huella_modelo'),
               'flujos': r.resumen.get('flujos')}
    _escribir_json(carpeta / 'calibracion.json', resumen)
    ctx.log(f"Calibración con el motor abierto: {len(resumen['cuadrados'])} de {len(informes)} alimentadores "
            f"cuadrados ({r.motor}); estudios con el proyecto «{resumen['proyecto']}».")
    return resumen


def lista_de_calibraciones(ws) -> list[dict[str, Any]]:
    """117:RF-12: las calibraciones abiertas del espacio, la más reciente primero."""
    raiz = carpeta_calibraciones(ws)
    salida = []
    for c in sorted(raiz.iterdir(), reverse=True) if raiz.is_dir() else []:
        datos = _leer_json(c / 'calibracion.json') if c.is_dir() else None
        if isinstance(datos, dict):
            salida.append({k: datos.get(k) for k in CalibracionAbierta.model_fields if k in datos})
    return salida


def grafo_de_la_calibracion(ws, proyecto: str, caso: str) -> dict[str, Any] | None:
    """117:RF-12: la red de un caso de una calibración abierta (``abierto:<token>``); ``None`` si no es una de ellas."""
    if not proyecto.startswith(PREFIJO_PROYECTO):
        return None
    nombre = GRAFO_DEL_CASO.get(caso)
    if nombre is None:
        raise UserError(f'Con el motor abierto solo se estudian «Caso base» y «Sin proyecto», no «{caso}»: '
                        'las cargas nuevas y las obras siguen en DIgSILENT.')
    token = nombre_seguro(proyecto[len(PREFIJO_PROYECTO):], defecto='calibracion')
    grafo = _leer_json(carpeta_calibraciones(ws) / token / nombre)
    if not isinstance(grafo, dict):
        raise UserError(f'No hay la calibración abierta «{proyecto}» en este espacio: calibre antes.')
    return grafo


def carpeta_estudio(ws, ident: str) -> Path:
    """117:RF-23: ``<espacio>/estudios/<id>/`` con ``digsilent.json``, ``abierto.json`` y ``comparacion.json``."""
    return carpeta_estudios(ws) / nombre_seguro(ident, defecto='estudio')


def grafo_del_caso(proyecto: str, caso: str) -> dict[str, Any] | None:
    """La red que el gemelo capturó del caso del proyecto, la misma de la escalera y de los agentes; ``None`` si no hay."""
    from ...adaptadores.digital_twin.buffer import BuferEpisodios, Consulta
    from ...adaptadores.digital_twin.evolutivo import red_del_gemelo

    return red_del_gemelo(BuferEpisodios().con_la_red(Consulta(proyecto=proyecto,
                                                              caso=CASO_DEL_GEMELO.get(caso, caso))))


def resultado_de_digsilent(estudio: str, inf: Mapping[str, Any]) -> ResultadoEstudio:
    """117:RF-6: lo que midió DIgSILENT en un estudio de la web (``medidas`` por alimentador, las columnas de
    ``estudios_pf.COLUMNAS_RESULTADOS``) como :class:`ResultadoEstudio`, para compararlo con el abierto."""
    medidas = {str(f): dict(m) for f, m in (inf.get('medidas') or {}).items()}
    converge = not inf.get('error') and bool(medidas) and all(m.get('converge', True) for m in medidas.values())

    def suma(clave: str) -> float | None:
        xs = [float(m[clave]) for m in medidas.values() if m.get(clave) is not None]
        return sum(xs) if xs else None

    def extremo(clave: str, fn) -> float | None:
        xs = [float(m[clave]) for m in medidas.values() if m.get(clave) is not None]
        return fn(xs) if xs else None

    barras = {}
    for m in medidas.values():
        for n, u in m.get('barras') or []:
            if u is not None:
                barras[str(n)] = float(u)
    ramas = [{'id': str(e[0]), 'fase': 'ABC', 'carga_pct': float(e[2]), 'clase': str(e[1])}
             for m in medidas.values() for e in m.get('elementos') or [] if len(e) >= 3]
    return ResultadoEstudio(
        estudio=estudio, motor=DIGSILENT, converge=converge, diagnosticos=[str(inf['error'])] if inf.get('error') else [],
        barras=[{'id': n, 'fase': 'ABC', 'v_pu': u} for n, u in sorted(barras.items())], ramas=ramas,
        resumen={'cabecera_kw': suma('cabecera_kw'), 'cabecera_kvar': suma('cabecera_kvar'),
                 'perdidas_kw': suma('perdidas_kw'), 'vm_min': extremo('vm_min', min),
                 'vm_max': extremo('vm_max', max), 'cargabilidad_max': extremo('cargabilidad_max', max),
                 'por_alimentador': medidas},
        evidencia={'estado': 'hecho' if converge else 'no_converge', 'avisos': list(inf.get('avisos') or [])})


class CarrilAbierto:
    """117:RF-5, RF-8: el carril del motor abierto de una corrida de estudios, en su hilo, sin esperar a DIgSILENT.

    ``grafo_de(proyecto, caso)`` da la red del caso (por defecto, la del gemelo): una red sin capturar deja el estudio
    abierto con su motivo y DIgSILENT sigue."""

    def __init__(self, ws, proyecto: str, token: str, *, log: Callable[[str], None] = lambda _m: None,
                 grafo_de: Callable[[str, str], dict[str, Any] | None] | None = None,
                 disponibles=None) -> None:
        self.ws, self.proyecto, self.token, self.log = ws, proyecto, token, log
        self.grafo_de, self.disponibles = grafo_de or grafo_del_caso, disponibles
        self._hilo = ThreadPoolExecutor(max_workers=1, thread_name_prefix='carril-abierto')
        self._grafos: dict[str, dict[str, Any] | None] = {}
        self.carpetas: dict[tuple[str, str], Path] = {}

    def carpeta(self, rol: str, estudio: str) -> Path:
        return carpeta_estudio(self.ws, f'{self.token}_{rol}_{estudio}')

    def lanzar(self, rol: str, caso: str, estudio: str, *, anio: int | None = None,
               opciones: Mapping[str, Any] | None = None):
        """Encola el estudio en el carril abierto si el motor abierto lo implementa; devuelve su futuro o ``None``."""
        estado = ESTADO_ABIERTO.get(estudio)
        if estado is None or estado.madurez == 'no_disponible':
            return None
        carpeta = self.carpeta(rol, estudio)
        self.carpetas[(rol, estudio)] = carpeta
        pedido = PedidoEstudio(estudio, caso, anio=anio, desequilibrado=estudio == 'flujo_desequilibrado',
                               opciones=dict(opciones or {}))

        def trabajo() -> None:
            try:
                if rol not in self._grafos:
                    self._grafos[rol] = self.grafo_de(self.proyecto, rol)
                grafo = self._grafos[rol]
                if grafo is None:
                    despacho.guardar_resultado(carpeta, pedido, ABIERTO, None,
                                               'no hay red del gemelo de este caso: se captura con su flujo')
                    return
                r = despacho.correr_abierto(pedido, grafo, disponibles=self.disponibles)
                despacho.guardar_resultado(carpeta, pedido, ABIERTO, r)
            except Exception as exc:  # noqa: BLE001 - RF-8: el fallo del abierto se anota y DIgSILENT sigue
                despacho.guardar_resultado(carpeta, pedido, ABIERTO, None, f'{type(exc).__name__}: {exc}')
                self.log(f'Motor abierto, {estudio}: {exc}')

        return self._hilo.submit(trabajo)

    def digsilent(self, rol: str, caso: str, estudio: str, inf: Mapping[str, Any], *, anio: int | None = None) -> None:
        """Lo que dio DIgSILENT en el estudio, junto al abierto; su error queda como su fallo (RF-8)."""
        try:
            pedido = PedidoEstudio(estudio, caso, anio=anio)
            r = resultado_de_digsilent(estudio, inf)
            despacho.guardar_resultado(self.carpeta(rol, estudio), pedido, DIGSILENT, r,
                                       plan=(DIGSILENT, ABIERTO) if (rol, estudio) in self.carpetas else (DIGSILENT,))
        except Exception as exc:  # noqa: BLE001 - guardar la comparación nunca corta la corrida de DIgSILENT
            self.log(f'Motor abierto: no se guardó lo de DIgSILENT de {estudio}: {exc}')

    def cerrar(self, *, esperar: bool = False) -> None:
        self._hilo.shutdown(wait=esperar)


def estudiar_con_abierto(ws, pedido: PedidoEstudiosAbiertos, ctx, *,
                         grafo_de: Callable[[str, str], dict[str, Any] | None] | None = None,
                         disponibles=None) -> dict[str, Any]:
    """117:RF-7: sin DIgSILENT, cada estudio pedido con el motor abierto solo; la web y el informe dicen que lo
    calculó el motor abierto."""
    from datetime import datetime

    grafo = (grafo_de or grafo_del_caso)(pedido.project, pedido.caso)
    if grafo is None:
        raise UserError(f'No hay red de «{pedido.caso}» de {pedido.project}: calibre antes (con DIgSILENT, el gemelo '
                        'la guarda; sin él, la calibración con el motor abierto).')
    token = datetime.now().strftime('%Y%m%d_%H%M%S')
    # 117 T13 (Pisco en el navegador, 2026-12-09): el N-1 y el perfil de tensión quedaban «sin calcular» porque el pedido
    # no traía los límites. Son los de los estudios de DIgSILENT (011:RF-35): los del perfil de la empresa o, sin él, los
    # de la norma; lo que pida el operador manda.
    from ...aplicacion.estudios_pf import limites_de_perfil

    lim = limites_de_perfil()
    por_defecto = {'limites': {'tension_min_pu': lim.tension_min_pu, 'tension_max_pu': lim.tension_max_pu,
                               'cargabilidad_max_pct': lim.cargabilidad_max_pct}}
    salida = {}
    for i, estudio in enumerate(pedido.estudios):
        ctx.progress(i, len(pedido.estudios), estudio)
        opciones = {**por_defecto, **(pedido.opciones.get('*') or {}), **(pedido.opciones.get(estudio) or {})}
        p = PedidoEstudio(estudio, pedido.caso, anio=pedido.anio, desequilibrado=estudio == 'flujo_desequilibrado',
                          opciones=opciones)
        ident = f'{token}_abierto_{nombre_seguro(estudio, defecto="estudio")}'
        estado = despacho.despachar(carpeta_estudio(ws, ident), p, grafo, disponibles=disponibles,
                                    log=getattr(ctx, 'log', lambda _m: None))
        salida[estudio] = {'id': ident, **{k: estado.get(k) for k in ('entregado', 'motores', 'notas')}}
        ctx.log(f'{estudio}: ' + ('calculado con el motor abierto' if estado.get('entregado') else
                                  'no calculado: ' + '; '.join(estado.get('notas') or [])))
    return {'token': token, 'estudios': salida}


def lista_de_estudios(ws) -> list[dict[str, Any]]:
    """117:RF-23: cada estudio guardado, con el motor que lo calculó, su estado y la comparación (sin las barras)."""
    raiz = carpeta_estudios(ws)
    salida = []
    for c in sorted(raiz.iterdir(), reverse=True) if raiz.is_dir() else []:
        e = despacho.leer_estudio(c) if c.is_dir() else None
        if e is None:
            continue
        comp = e.get('comparacion') or {}
        salida.append({'id': c.name, **{k: e.get(k) for k in ('estudio', 'caso', 'anio', 'plan', 'entregado', 'notas',
                                                             'motores', 'pendientes', 'dentro_de_tolerancia')},
                       'comparacion': {k: comp.get(k) for k in ('max_dv_pu', 'rmse_dv_pu', 'max_di_rel', 'cobertura',
                                                                'dentro_de_tolerancia', 'fuera')} if comp else None})
    return salida


def ofrecidos(digsilent_disponible: bool, disponibles=None) -> list[dict[str, Any]]:
    """117:RF-22: cada estudio que ofrece el motor abierto en este equipo, con su estado y su motivo."""
    hay = set(despacho.motores_instalados() if disponibles is None else disponibles)
    salida = []
    for estudio, estado in sorted(ESTADO_ABIERTO.items()):
        instalados = [m for m in estado.motores if m in hay]
        ofrece = estado.madurez != 'no_disponible' and bool(instalados)
        motivo = estado.motivo if estado.madurez == 'no_disponible' else (
            '' if instalados else 'Ningún motor de este estudio está instalado: ' + ', '.join(estado.motores) + '.')
        salida.append({'estudio': estudio, 'madurez': estado.madurez, 'motores': list(estado.motores),
                       'instalados': instalados, 'ofrecido': ofrece, 'motivo': motivo,
                       'con': 'los dos' if ofrece and digsilent_disponible else 'abierto' if ofrece else
                       'digsilent' if digsilent_disponible else 'ninguno'})
    return salida


def grafo_para_estudiar(ws) -> Callable[[str, str], dict[str, Any] | None]:
    """La red de cada pedido: la de una calibración abierta del espacio (``abierto:<token>``, RF-12) o la del gemelo."""
    def grafo_de(proyecto: str, caso: str) -> dict[str, Any] | None:
        if proyecto.startswith(PREFIJO_PROYECTO):
            return grafo_de_la_calibracion(ws, proyecto, caso)
        return grafo_del_caso(proyecto, caso)
    return grafo_de


def registrar_rutas_estudios_abiertos(app: FastAPI, *, ws_or_404, submit,
                                      digsilent_disponible: Callable[[], bool],
                                      trabajo_de: Callable[[str], Any] | None = None,
                                      modelo_de: Callable[[Any, str], Any] | None = None) -> None:
    """Monta las rutas con la cola y los espacios del único servidor (117:RF-7, RF-12, RF-22, RF-23).

    ``trabajo_de`` da un trabajo de la cola por su id (el de la máxima de cabecera) y ``modelo_de`` el modelo convertido
    de un alimentador del espacio (``services.build_model``)."""

    @app.get('/api/motor-abierto', response_model=MotorAbiertoRespuesta)
    def motor_abierto() -> dict:
        disponible = bool(digsilent_disponible())
        return {'digsilent': disponible, 'estudios': ofrecidos(disponible)}

    @app.get('/api/workspaces/{wid}/estudios-abiertos', response_model=EstudiosAbiertosRespuesta)
    def estudios_abiertos(wid: str) -> dict:
        return {'estudios': lista_de_estudios(ws_or_404(wid))}

    @app.get('/api/workspaces/{wid}/estudios-abiertos/{ident}', response_model=EstudioGuardado)
    def estudio_abierto(wid: str, ident: str) -> dict:
        e = despacho.leer_estudio(carpeta_estudio(ws_or_404(wid), ident))
        if e is None:
            raise HTTPException(404, f'No hay un estudio «{ident}».')
        return e

    @app.post('/api/workspaces/{wid}/estudios-abiertos', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def estudiar(wid: str, body: PedidoEstudiosAbiertos) -> dict:
        ws = ws_or_404(wid)
        desconocidos = [e for e in body.estudios if e not in ESTADO_ABIERTO]
        if desconocidos:
            raise HTTPException(400, 'Estudios desconocidos: ' + ', '.join(desconocidos) + '.')

        if body.project.startswith(PREFIJO_PROYECTO):
            grafo_de_la_calibracion(ws, body.project, body.caso)      # 422 antes de encolar si no hay red

        def trabajo(ctx) -> dict:
            return estudiar_con_abierto(ws, body, ctx, grafo_de=grafo_para_estudiar(ws))

        return submit(ws, KIND, 'Motor abierto: ' + ', '.join(body.estudios), trabajo)

    @app.get('/api/workspaces/{wid}/calibracion-abierta', response_model=CalibracionesAbiertasRespuesta)
    def calibraciones_abiertas(wid: str) -> dict:
        return {'calibraciones': lista_de_calibraciones(ws_or_404(wid))}

    @app.post('/api/workspaces/{wid}/calibracion-abierta', status_code=202, response_model=JobRespuesta,
              response_model_exclude_unset=True)
    def calibrar_abierta(wid: str, body: PedidoCalibracionAbierta) -> dict:
        """117:RF-7, RF-12: sin DIgSILENT, la calibración con el motor abierto; con DIgSILENT se calibra en él (2.4)."""
        ws = ws_or_404(wid)
        if digsilent_disponible():
            raise HTTPException(409, 'DIgSILENT está disponible: calibre en él (2.4); el motor abierto calibra solo '
                                     'sin DIgSILENT.')
        job = trabajo_de(body.job_id) if trabajo_de is not None else None
        if job is None or getattr(job, 'workspace_id', wid) != wid or getattr(job, 'kind', '') != 'demanda_cabecera':
            raise HTTPException(404, 'No se encuentra la máxima de cabecera buscada: vuelva a buscarla.')
        if not isinstance(job.result, dict):
            raise HTTPException(409, 'La máxima de cabecera todavía no ha terminado.')
        filas = list(job.result.get('resultados') or [])
        objetivos, sin_maxima = objetivos_de_la_maxima(filas, body.alimentadores)
        if not objetivos:
            raise HTTPException(422, 'Ningún alimentador tiene una máxima válida: '
                                + '; '.join(f'{a}: {m}' for a, m in sorted(sin_maxima.items())[:5]))
        if modelo_de is None:
            raise HTTPException(503, 'Este servidor no da los modelos convertidos.')
        quien = next(iter(objetivos)) if len(objetivos) == 1 else f'{len(objetivos)} alim.'
        return submit(ws, KIND_CALIBRACION, f'Calibrar {quien} con el motor abierto',
                      lambda ctx: calibrar_con_abierto(ws, filas, body, ctx, modelo_de=modelo_de))

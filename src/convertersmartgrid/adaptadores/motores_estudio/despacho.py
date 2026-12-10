"""El despacho de un estudio al motor abierto y, si está, a DIgSILENT en paralelo (117:RF-3 a RF-8, RF-23, RF-25).

``correr_abierto`` elige el motor por capacidad (``motor_estudios.elegir_motor``) entre los instalados y llama al
estudio de ``motores_estudio``; un pedido que no cabe en la física del motor vuelve como resultado **bloqueado** con su
motivo, nunca como un cálculo parecido (117:RF-4).

``despachar`` corre el abierto y DIgSILENT a la vez, cada uno en su hilo, para que ninguno espere al otro (117:RF-5):
DIgSILENT sigue tomando su recurso único (002:RF-42) dentro de la función que le pasa la web, y el abierto no lo toca.
Cada uno escribe su resultado en ``<carpeta>/{digsilent,abierto}.json``; con los dos, ``comparacion.json`` (117:RF-6);
y ``entregado.json`` dice cuál se entrega y por qué falló el otro (117:RF-8). Sin DIgSILENT, solo el abierto (117:RF-7).
"""
from __future__ import annotations

import inspect
import json
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from ...dominio.motor_estudios import (
    ABIERTO,
    CAPACIDADES,
    DIGSILENT,
    ESTADO_ABIERTO,
    FueraDeAlcance,
    PedidoEstudio,
    ResultadoEstudio,
    Tolerancia,
    comparar,
    elegir_motor,
    plan_de_motores,
    resultado_entregado,
)
from ...dominio.util import publicar_duradero

#: Los paquetes que hacen falta para cada motor; el oráculo y el cálculo propio van con el conversor.
_MODULO = {'pgm': 'power_grid_model', 'pandapower': 'pandapower', 'opendss': 'dss'}


def motores_instalados() -> set[str]:
    """Los motores abiertos que se pueden usar en este equipo (117:RF-3)."""
    import importlib.util

    from ..digital_twin.motores_flujo import rutas_de_dependencias

    rutas_de_dependencias()
    return {m for m in CAPACIDADES if m not in _MODULO or importlib.util.find_spec(_MODULO[m]) is not None}


def bloqueado(pedido: PedidoEstudio, motivo: str, *, motor: str = '') -> ResultadoEstudio:
    """117:RF-4, RF-30: un estudio que no se calcula: sin cifras, con su estado y su motivo; nunca cuenta como hecho."""
    estado = ESTADO_ABIERTO.get(pedido.estudio)
    return ResultadoEstudio(estudio=pedido.estudio, motor=motor or ABIERTO, converge=False, diagnosticos=[motivo],
                            evidencia={'estado': 'bloqueado', 'motivo': motivo, 'caso': pedido.caso,
                                       'anio': pedido.anio, 'madurez': estado.madurez if estado else None})


def _llamar(fn: Callable[..., ResultadoEstudio], grafo: Mapping[str, Any], opciones: Mapping[str, Any]) -> ResultadoEstudio:
    """Llama al estudio con las opciones que admite: una opción de más (la del perfil para otro estudio) no estorba."""
    admite = inspect.signature(fn).parameters
    # 117:RF-4: un estudio que pide datos que el pedido no trae (las tasas de la fiabilidad, los módulos de los
    # condensadores, el enlace del punto de apertura) queda bloqueado con lo que falta, no como un fallo del motor.
    faltan = [k for i, (k, p) in enumerate(admite.items()) if i > 0 and p.default is inspect.Parameter.empty
              and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY) and k not in opciones]
    if faltan:
        raise FueraDeAlcance('El estudio pide datos que no vienen en el pedido: ' + ', '.join(faltan) + '.')
    return fn(grafo, **{k: v for k, v in opciones.items() if k in admite})


def _flujo(grafo, *, motor=None, limites=None, por_fases=False):
    from .red import resolver, resultado

    t0 = time.perf_counter()
    f = resolver(grafo, por_fases=por_fases, motor=motor)
    if por_fases and not f.por_fases:
        # 117:RF-4: un flujo por fases que cae al equilibrado no se entrega como por fases; los agentes tienen su
        # excepción en ``agentes.flujo_para_agente`` (117:RF-28).
        raise FueraDeAlcance('El flujo por fases no se pudo resolver por fases: '
                             + '; '.join(f.avisos or ['el motor por fases no converge']))
    return resultado('flujo_desequilibrado' if por_fases else 'flujo', f, grafo, limites=limites,
                     tiempo_s=time.perf_counter() - t0)


def _estudios() -> dict[str, Callable[..., ResultadoEstudio]]:
    from . import balance_y_tension as bt
    from . import calibracion
    from . import contingencias as ct
    from . import cortocircuito as cc
    from . import fiabilidad as fb
    from . import temporales as tp

    return {
        'flujo': _flujo,
        'flujo_desequilibrado': lambda g, *, motor=None, limites=None: _flujo(g, motor=motor, limites=limites,
                                                                             por_fases=True),
        'cortocircuito': cc.cortocircuito, 'contingencias': ct.contingencias, 'troncal': ct.troncales,
        'punto_apertura': ct.punto_apertura, 'condensadores': bt.condensadores, 'perfil_tension': bt.perfil_tension,
        'balance_fases': bt.balance_fases, 'cuasi_dinamica': tp.series_temporales, 'curvas_pv': tp.curvas_pv,
        'alojamiento': tp.alojamiento, 'fiabilidad': fb.fiabilidad, 'reconectadores': fb.reconectadores,
        'calibracion': calibracion.calibrar,
    }


def _motor_de_flujo(motor: str) -> str | None:
    """El motor de flujo que piden los estudios para el motor elegido por capacidad."""
    return {'oraculo': 'auto', 'pgm': 'pgm', 'opendss': 'dss', 'pandapower': 'pandapower'}.get(motor)


def correr_abierto(pedido: PedidoEstudio, grafo: Mapping[str, Any], *,
                   disponibles: Iterable[str] | None = None) -> ResultadoEstudio:
    """117:RF-3, RF-4: el estudio con el primer motor abierto que lo admite; si ninguno, bloqueado con su motivo."""
    from .cortocircuito import faltan_secuencia_cero
    from .red import EstudioAbiertoError

    hay = set(motores_instalados() if disponibles is None else disponibles)
    try:
        motor = elegir_motor(pedido, hay, tiene_secuencia_cero=not faltan_secuencia_cero(grafo))
    except FueraDeAlcance as exc:
        return bloqueado(pedido, str(exc))
    fn = _estudios().get(pedido.estudio)
    if fn is None:
        return bloqueado(pedido, f'«{pedido.estudio}» no tiene estudio en el motor abierto.')
    opciones = dict(pedido.opciones)
    if pedido.estudio == 'cortocircuito':
        opciones.update({'motor': motor, **({'fallas': pedido.fallas} if pedido.fallas else {})})
    elif motor not in ('propio',):
        opciones.setdefault('motor', _motor_de_flujo(motor))
    try:
        r = _llamar(fn, grafo, opciones)
    except (FueraDeAlcance, EstudioAbiertoError) as exc:
        return bloqueado(pedido, str(exc), motor=motor)
    r.evidencia.setdefault('estado', 'hecho' if r.converge else 'no_converge')
    r.evidencia.setdefault('madurez', ESTADO_ABIERTO[pedido.estudio].madurez)
    r.evidencia.update({'caso': pedido.caso, 'anio': pedido.anio})
    return r


def _escribir(ruta: Path, datos: Mapping[str, Any]) -> None:
    publicar_duradero(ruta, json.dumps(datos, ensure_ascii=False, indent=1, default=str))


def _seguro(nombre: str, fn: Callable[[], ResultadoEstudio | None]) -> tuple[ResultadoEstudio | None, str | None]:
    """117:RF-8: el fallo de un motor queda como su diagnóstico, sin tirar al otro."""
    try:
        return fn(), None
    except Exception as exc:  # noqa: BLE001 - cualquier fallo de un motor se anota y el otro sigue
        return None, f'{type(exc).__name__}: {exc}'


def despachar(carpeta: Path | str, pedido: PedidoEstudio, grafo: Mapping[str, Any] | None, *,
              digsilent: Callable[[], ResultadoEstudio | None] | None = None, digsilent_disponible: bool = False,
              digsilent_implementa: bool = True, disponibles: Iterable[str] | None = None,
              tolerancia: Tolerancia = Tolerancia(), log: Callable[[str], None] = lambda _m: None) -> dict[str, Any]:
    """117:RF-5 a RF-8: corre el estudio en los motores que tocan, a la vez, y deja sus resultados en ``carpeta``.

    Cada motor guarda lo suyo en cuanto termina: el que acaba antes no espera al otro para quedar en disco."""
    carpeta = Path(carpeta)
    plan = plan_de_motores(pedido.estudio, digsilent_disponible=digsilent_disponible and digsilent is not None,
                           digsilent_implementa=digsilent_implementa)
    trabajos: dict[str, Callable[[], ResultadoEstudio | None]] = {}
    if ABIERTO in plan and grafo is not None:
        trabajos[ABIERTO] = lambda: correr_abierto(pedido, grafo, disponibles=disponibles)
    if DIGSILENT in plan:
        trabajos[DIGSILENT] = digsilent  # type: ignore[assignment]
    if not trabajos:
        estado = ESTADO_ABIERTO.get(pedido.estudio)
        motivo = estado.motivo if estado is not None else f'«{pedido.estudio}» no es un estudio del conversor.'
        salida = {'estudio': pedido.estudio, 'caso': pedido.caso, 'anio': pedido.anio, 'plan': list(plan),
                  'entregado': None, 'notas': [motivo], 'motores': {}, 'pendientes': []}
        _escribir(carpeta / 'entregado.json', salida)
        return salida
    with ThreadPoolExecutor(max_workers=len(trabajos), thread_name_prefix='estudio') as hilos:
        futuros = {hilos.submit(_seguro, m, fn): m for m, fn in trabajos.items()}
        for fut in as_completed(futuros):
            m = futuros[fut]
            r, fallo = fut.result()
            if fallo:
                log(f'{m}: {fallo}')
            guardar_resultado(carpeta, pedido, m, r, fallo, tolerancia=tolerancia, plan=plan)
    return leer_estudio(carpeta) or {}


#: Un cerrojo por carpeta: los dos carriles pueden terminar a la vez y ``entregado.json`` se rehace con lo de los dos.
_CERROJOS: dict[str, threading.Lock] = {}
_CERROJO_TABLA = threading.Lock()


def _cerrojo(carpeta: Path) -> threading.Lock:
    with _CERROJO_TABLA:
        return _CERROJOS.setdefault(str(carpeta.resolve()), threading.Lock())


def _resultados_guardados(carpeta: Path) -> dict[str, ResultadoEstudio]:
    salida = {}
    for m in (DIGSILENT, ABIERTO):
        try:
            salida[m] = ResultadoEstudio.de_dict(json.loads((carpeta / f'{m}.json').read_text(encoding='utf-8')))
        except (OSError, ValueError, KeyError):
            continue
    return salida


def guardar_resultado(carpeta: Path | str, pedido: PedidoEstudio, motor: str, r: ResultadoEstudio | None,
                      fallo: str | None = None, *, tolerancia: Tolerancia = Tolerancia(),
                      plan: Iterable[str] = (ABIERTO,)) -> dict[str, Any]:
    """117:RF-5 a RF-8: guarda lo que dio un motor y rehace ``entregado.json`` y, con los dos, ``comparacion.json``.

    Cada carril llama al terminar, en cualquier orden: el de DIgSILENT desde la corrida de estudios de la web y el
    abierto desde el suyo; ninguno espera al otro. Un fallo (``r`` en ``None``) queda con su motivo y no borra lo que
    el otro motor dejó."""
    carpeta = Path(carpeta)
    with _cerrojo(carpeta):
        previo = leer_estudio(carpeta) or {}
        plan = sorted(set(previo.get('plan') or ()) | set(plan) | {motor})
        if r is not None:
            _escribir(carpeta / f'{motor}.json', r.a_dict())
        motores = dict(previo.get('motores') or {})
        motores[motor] = _estado_de(r, fallo)
        guardados = _resultados_guardados(carpeta)
        resultados: dict[str, ResultadoEstudio | None] = {m: guardados.get(m) for m in motores}
        if r is None:
            resultados[motor] = None
        comparacion = None
        a, b = resultados.get(ABIERTO), resultados.get(DIGSILENT)
        if a is not None and b is not None and a.converge and b.converge:
            comparacion = comparar(a, b, tolerancia)
            _escribir(carpeta / 'comparacion.json', comparacion)
        entregado, notas = resultado_entregado(resultados)
        estado = {'estudio': pedido.estudio, 'caso': pedido.caso, 'anio': pedido.anio, 'plan': plan,
                  'entregado': next((m for m, x in resultados.items() if x is entregado), None)
                  if entregado is not None else None,
                  'notas': notas + [f'{m}: {x["motivo"]}' for m, x in motores.items() if x.get('estado') == 'fallo'],
                  'motores': motores, 'pendientes': [m for m in plan if m not in motores],
                  'dentro_de_tolerancia': comparacion['dentro_de_tolerancia'] if comparacion else None}
        _escribir(carpeta / 'entregado.json', estado)
        return estado


def _estado_de(r: ResultadoEstudio | None, fallo: str | None) -> dict[str, Any]:
    if r is None:
        return {'estado': 'fallo', 'motivo': fallo or 'sin resultado'}
    estado = r.evidencia.get('estado') or ('hecho' if r.converge else 'no_converge')
    return {'estado': estado, 'motor': r.motor, 'version': r.version, 'converge': r.converge,
            'motivo': '; '.join(r.diagnosticos) if estado != 'hecho' else '', 'tiempo_s': r.tiempo_s}


def leer_estudio(carpeta: Path | str) -> dict[str, Any] | None:
    """117:RF-23: lo que muestra la web de un estudio: el motor que calculó, su estado y la comparación si la hay."""
    carpeta = Path(carpeta)

    def leer(nombre: str) -> dict[str, Any] | None:
        try:
            return json.loads((carpeta / nombre).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None

    estado = leer('entregado.json')
    if estado is None:
        return None
    return {**estado, 'comparacion': leer('comparacion.json'),
            'resultados': {m: leer(f'{m}.json') for m in (DIGSILENT, ABIERTO) if (carpeta / f'{m}.json').is_file()}}
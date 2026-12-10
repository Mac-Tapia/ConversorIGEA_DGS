"""Lo que los agentes de obras y de transferencias piden al motor abierto (117:RF-26 a RF-31; 114:RF-114, RF-119).

Los agentes son un cliente más del contrato de la 117: no traen otro motor ni otro cálculo.

- ``flujo_para_agente``: el flujo por fases del grafo con la tensión de cada fase de cada barra y la carga de cada fase
  de cada tramo y transformador, con 0 en la fase que el elemento no tiene (RF-26, RF-27). Sin motor por fases o sin
  las fases de la red, el equilibrado como estudio ``flujo`` con ``por_fases`` en falso y su motivo; el
  ``flujo_desequilibrado`` queda bloqueado y no cuenta como hecho (RF-28, la única excepción a RF-4, y solo aquí: el
  episodio no se detiene, pero nadie lo lee como un flujo por fases).
- ``restricciones_para_agente``: N-1, cortocircuito IEC 60909 y fiabilidad, cada violación con su elemento, su límite y
  su margen (RF-29); el estudio que no se puede calcular llega con su estado y su motivo, y no cuenta como cumplido
  (RF-30). Cada resultado lleva el motor, su versión y el estado (RF-31), para el registro del episodio (114:RF-118).
- ``MedidaRestricciones``, ``penalidad_restricciones`` y ``escudo_restricciones``: cómo entran en el lagrangiano y en
  el escudo de los agentes (114:RF-119), con los mismos nombres que ``n1_motor_abierto``.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ...dominio.motor_estudios import (
    ESTADO_ABIERTO,
    FueraDeAlcance,
    PedidoEstudio,
    ResultadoEstudio,
)
from ..madrl_obras import Lagrange
from .despacho import bloqueado
from .red import EstudioAbiertoError, resolver, resultado, version_de

#: Los estudios de restricción que piden los agentes (117:RF-29), por su nombre en ``ESTADO_ABIERTO``.
RESTRICCIONES = ('contingencias', 'cortocircuito', 'fiabilidad')


def flujo_para_agente(grafo: Mapping[str, Any], *, motor: str | None = None,
                      limites: Mapping[str, float] | None = None) -> dict[str, Any]:
    """117:RF-26 a RF-28, RF-31: el flujo de la red para un agente, con su tensión y su carga por fase."""
    pedido = (motor or 'auto').strip().lower()
    try:
        f = resolver(grafo, por_fases=True, motor=pedido if pedido in ('pgm', 'dss', 'opendss', 'auto') else 'auto')
    except EstudioAbiertoError as exc:
        f = resolver(grafo, motor='auto')
        f.avisos.insert(0, str(exc))
    estudio = 'flujo_desequilibrado' if f.por_fases else 'flujo'
    r = resultado(estudio, f, grafo, limites=limites)
    bloqueados: dict[str, str] = {}
    if not f.por_fases:
        motivo = '; '.join(f.avisos) or ('el flujo por fases no converge' if not f.converge
                                         else 'sin motor por fases: flujo equilibrado')
        bloqueados['flujo_desequilibrado'] = motivo
        r.evidencia['motivo_sin_fases'] = motivo
    r.evidencia['estado'] = 'hecho' if f.converge else 'no_converge'
    nodos = sorted(f.v)
    v_fases = f.v_fases if f.v_fases is not None else None
    ramas = [str(x.get('id')) for x in grafo.get('ramas') or [] if x.get('cerrada', True)]
    carga_fases = None
    if f.carga_fases is not None:
        # 117:RF-27: cada tramo y transformador con sus tres fases; 0 en la que no tiene, también si no hay Inom.
        carga_fases = {k: tuple(f.carga_fases.get(k, (0.0, 0.0, 0.0))) for k in ramas if k in f.clase}
    return {
        'resultado': r, 'estudio': estudio, 'por_fases': f.por_fases, 'converge': f.converge,
        'motor': f.motor, 'motor_flujo': f.motor_flujo, 'version': version_de(f.motor),
        'estado': r.evidencia['estado'], 'madurez': ESTADO_ABIERTO[estudio].madurez,
        'hechos': [estudio] if f.converge else [], 'bloqueados': bloqueados,
        'motivo': bloqueados.get('flujo_desequilibrado', ''), 'avisos': list(f.avisos),
        'ids': nodos, 'v': dict(f.v), 'v_fases': v_fases, 'carga': dict(f.carga), 'carga_fases': carga_fases,
        'clase': dict(f.clase), 'perdidas_kw': f.perdidas_kw,
    }


def _violaciones(r: ResultadoEstudio) -> list[dict[str, Any]]:
    return [{**v, 'estudio': r.estudio} for v in r.evidencia.get('violaciones') or []]


def restricciones_para_agente(grafo: Mapping[str, Any], limites: Mapping[str, float], *,
                              tasas: Mapping[str, Any] | None = None, limites_ka: Mapping[Any, float] | None = None,
                              limites_fiabilidad: Mapping[str, float] | None = None,
                              fallas: Iterable[str] = ('3F',), elementos: Iterable[str] | None = None,
                              evaluador: Any = None, protegidos: Iterable[str] = (),
                              estudios: Iterable[str] = RESTRICCIONES,
                              disponibles: Iterable[str] | None = None) -> dict[str, Any]:
    """117:RF-29 a RF-31: N-1, cortocircuito y fiabilidad de la red propuesta, con cada violación y su margen.

    ``cumple`` es verdadero solo si todos los estudios pedidos se calcularon y ninguno dejó violaciones: uno bloqueado
    o no disponible nunca cuenta como cumplido (RF-30)."""
    from .contingencias import contingencias
    from .cortocircuito import cortocircuito
    from .despacho import motores_instalados
    from .fiabilidad import fiabilidad

    hay = set(motores_instalados() if disponibles is None else disponibles)
    salida: dict[str, Any] = {}
    for nombre in estudios:
        estado = ESTADO_ABIERTO.get(nombre)
        pedido = PedidoEstudio(nombre, 'agente', fallas=tuple(fallas) if nombre == 'cortocircuito' else ())
        if estado is None or estado.madurez == 'no_disponible':
            r = bloqueado(pedido, estado.motivo if estado else f'«{nombre}» no es un estudio del motor abierto.')
        else:
            motores = [m for m in estado.motores if m in hay]
            try:
                if not motores:
                    raise FueraDeAlcance(f'ningún motor de «{nombre}» está instalado: {", ".join(estado.motores)}.')
                if nombre == 'contingencias':
                    r = contingencias(grafo, limites, elementos=elementos, evaluador=evaluador, protegidos=protegidos)
                elif nombre == 'cortocircuito':
                    r = cortocircuito(grafo, fallas=tuple(fallas), casos=('max',), motor=motores[0],
                                      limites_ka=limites_ka)
                    if not r.converge:
                        raise FueraDeAlcance('; '.join(r.diagnosticos) or 'sin cortocircuito calculado')
                    if limites_ka is None and not any(d.get('ruptura_ka') for d in (grafo.get('nodos') or {}).values()):
                        r.diagnosticos.append('sin capacidad de ruptura en el perfil: no hay límite que comparar')
                elif nombre == 'fiabilidad':
                    if tasas is None:
                        raise FueraDeAlcance('La fiabilidad pide las tasas de falla y reparación del libro de la '
                                             'empresa.')
                    r = fiabilidad(grafo, tasas, limites=limites_fiabilidad)
                else:
                    raise FueraDeAlcance(f'«{nombre}» no es una restricción de los agentes.')
                r.evidencia.setdefault('estado', 'hecho' if r.converge else 'no_converge')
            except (FueraDeAlcance, EstudioAbiertoError) as exc:
                r = bloqueado(pedido, str(exc), motor=motores[0] if motores else '')
        st = r.evidencia.get('estado')
        viol = _violaciones(r) if st == 'hecho' else []
        salida[nombre] = {'estado': st, 'motor': r.motor, 'version': r.version,
                          'madurez': estado.madurez if estado else None,
                          'motivo': '; '.join(r.diagnosticos) if st != 'hecho' else '',
                          'violaciones': viol, 'cumple': (not viol) if st == 'hecho' else None, 'resultado': r}
    todas = [v for x in salida.values() for v in x['violaciones']]
    return {'estudios': salida, 'violaciones': todas,
            'cumple': bool(salida) and all(x['cumple'] is True for x in salida.values()),
            'pendientes': {k: x['motivo'] for k, x in salida.items() if x['estado'] != 'hecho'},
            'medida': medida_de_restricciones(salida)}


@dataclass(frozen=True)
class MedidaRestricciones:
    """114:RF-119: la medida de las restricciones para el lagrangiano de los agentes, cero cuando se cumplen.

    ``n1`` y ``sin_servir_mw`` son los de ``n1_motor_abierto.MedidaN1``; ``cortocircuito_ka``, lo que la peor barra
    pasa su capacidad de ruptura; ``saifi`` y ``saidi``, lo que el peor alimentador pasa su tope. Un estudio que no se
    calculó no da cero: queda en ``None`` y ``penalidad_restricciones`` no lo cobra ni lo da por cumplido."""

    n1: float | None
    sin_servir_mw: float | None
    cortocircuito_ka: float | None
    saifi: float | None
    saidi: float | None


def medida_de_restricciones(estudios: Mapping[str, Mapping[str, Any]]) -> MedidaRestricciones:
    def peor(nombre: str, filtro) -> float | None:
        x = estudios.get(nombre)
        if not x or x.get('estado') != 'hecho':
            return None
        return float(max((-v['margen'] for v in x['violaciones'] if filtro(v)), default=0.0))

    n1 = estudios.get('contingencias')
    fraccion = None
    if n1 and n1.get('estado') == 'hecho':
        fraccion = float(n1['resultado'].resumen.get('n1') or 0.0)
    return MedidaRestricciones(
        n1=fraccion, sin_servir_mw=peor('contingencias', lambda v: v.get('magnitud') == 'sin_servir_mw'),
        cortocircuito_ka=peor('cortocircuito', lambda v: True),
        saifi=peor('fiabilidad', lambda v: v.get('tipo') == 'saifi'),
        saidi=peor('fiabilidad', lambda v: v.get('tipo') == 'saidi'))


def penalidad_restricciones(lagrange: Lagrange, medida: MedidaRestricciones) -> float:
    """114:RF-119: la penalidad con los multiplicadores del agente; una medida sin calcular no se cobra."""
    faltan = [k for k in lagrange.multiplicadores if not hasattr(medida, k)]
    if faltan:
        raise ValueError(f'multiplicadores sin medida de restricciones: {", ".join(sorted(faltan))}')
    return sum(lam * float(getattr(medida, k)) for k, lam in lagrange.multiplicadores.items()
               if getattr(medida, k) is not None)


@dataclass(frozen=True)
class DecisionRestricciones:
    admitida: bool
    motivo: str | None
    antes: MedidaRestricciones
    despues: MedidaRestricciones


def escudo_restricciones(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> DecisionRestricciones:
    """114:RF-119: el escudo de cortocircuito y fiabilidad de una acción, con las restricciones antes y después
    (``restricciones_para_agente``). Rechaza la que deja una barra más allá de su ruptura, o un SAIFI o SAIDI peor por
    encima del tope, de lo que ya estaba; lo que ya estaba no la bloquea. El N-1 tiene su escudo en
    ``n1_motor_abierto.escudo_n1``."""
    ma, md = antes['medida'], despues['medida']
    for clave, texto in (('cortocircuito_ka', 'la corriente de falla pasa la ruptura'),
                         ('saifi', 'el SAIFI pasa su tope'), ('saidi', 'el SAIDI pasa su tope')):
        a, d = getattr(ma, clave), getattr(md, clave)
        if d is not None and d > (a or 0.0) + 1e-9:
            return DecisionRestricciones(False, f'{texto} en {d:.3f} más que antes', ma, md)
    return DecisionRestricciones(True, None, ma, md)

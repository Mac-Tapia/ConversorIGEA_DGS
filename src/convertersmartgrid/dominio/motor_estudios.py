"""Contrato del motor de estudios: el abierto en paralelo a DIgSILENT, elegido por capacidad (spec 117).

Por qué. Hasta el 2026-12-06 cada estudio de la web dependía de DIgSILENT (``puertos.Estudio.usa_powerfactory``), y
sin su licencia la web no estudiaba. El Plan Maestro (§6.1) pide un puerto por **capacidad**: cada motor declara qué
estudios resuelve y con qué física, y cada estudio declara en el motor abierto si está implementado, en piloto,
experimental o no disponible, con su motivo. El usuario, ese día: «si no hay DIgSILENT, el conversor trabaja con el
motor open source».

Este módulo es puro: no importa ningún motor. Los adaptadores de ``adaptadores/motores_estudio`` traducen la red y
devuelven :class:`ResultadoEstudio`; aquí se decide qué motor corre, si el pedido cabe en su física (117:RF-4) y cómo
se comparan dos resultados (117:RF-6, RF-9).
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

#: 117:RF-2: los estados de un estudio en un motor (Plan Maestro §6.1).
MADUREZ = ('implementado', 'piloto', 'experimental', 'no_disponible')

DIGSILENT = 'digsilent'
ABIERTO = 'abierto'


@dataclass(frozen=True)
class CapacidadMotor:
    """117:RF-1: lo que un motor abierto declara de sí mismo."""
    motor: str
    desequilibrio: bool
    estudios: frozenset[str]
    limitaciones: tuple[str, ...] = ()
    #: Si su cortocircuito admite fallas a tierra (pide la impedancia homopolar del modelo).
    falla_a_tierra: bool = False


#: 117:RF-3: cada motor abierto con su capacidad. pandapower (flujo, ``runpp_3ph``, IEC 60909 con ``calc_sc``, N-1 y
#: series temporales), power-grid-model (flujo simétrico y asimétrico y cortocircuito IEC 60909), OpenDSS (flujo por
#: fases, series cuasi-estáticas, capacidad de alojamiento) y el cálculo propio (fiabilidad sobre la topología).
CAPACIDADES: Mapping[str, CapacidadMotor] = {
    'pandapower': CapacidadMotor(
        'pandapower', True,
        frozenset({'flujo', 'flujo_desequilibrado', 'cortocircuito', 'contingencias', 'perfil_tension', 'condensadores',
                   'balance_fases', 'troncal', 'punto_apertura', 'curvas_pv', 'cuasi_dinamica', 'calibracion', 'pit'}),
        ('El flujo por fases de pandapower pide transformadores Dyn o YNyn con sus datos de secuencia cero.',
         'Su cortocircuito da hoy la Ik″ máxima trifásica (107:RF-61); las fallas a tierra esperan la impedancia '
         'homopolar del modelo.')),
    'pgm': CapacidadMotor(
        # 117 T5 (2026-12-09): su cortocircuito IEC 60909 con las cuatro fallas, máximo y mínimo, en unidades reales
        # (``motores_estudio.cortocircuito``); la 3F coincide con el cálculo a mano y con pandapower.
        'pgm', True, frozenset({'flujo', 'flujo_desequilibrado', 'cortocircuito', 'balance_fases', 'cuasi_dinamica',
                                'obras', 'calibracion'}),
        ('Sin controles de toma ni de bancos dentro del flujo.',), falla_a_tierra=True),
    'opendss': CapacidadMotor(
        'opendss', True, frozenset({'flujo', 'flujo_desequilibrado', 'balance_fases', 'cuasi_dinamica',
                                    'alojamiento'})),
    # 117 T4 a T10: el Z-bus y Newton del oráculo (083) sobre el grafo del gemelo, el mismo de la escalera de obras y de
    # los agentes; solo secuencia positiva, así que nunca pasa la compuerta de un flujo por fases (117:RF-4).
    'oraculo': CapacidadMotor(
        'oraculo', False,
        frozenset({'flujo', 'contingencias', 'punto_apertura', 'condensadores', 'perfil_tension', 'curvas_pv',
                   'cuasi_dinamica', 'alojamiento', 'calibracion'})),
    'propio': CapacidadMotor('propio', False, frozenset({'fiabilidad', 'reconectadores', 'troncal'})),
}


@dataclass(frozen=True)
class EstadoAbierto:
    """117:RF-2: el estado de un estudio en el motor abierto, sus motores por orden de preferencia y su motivo."""
    madurez: str
    motores: tuple[str, ...] = ()
    motivo: str = ''

    def __post_init__(self) -> None:
        if self.madurez not in MADUREZ:
            raise ValueError(f'madurez desconocida: {self.madurez}')
        if self.madurez == 'no_disponible' and not self.motivo:
            raise ValueError('un estudio no disponible lleva su motivo')
        if self.madurez != 'no_disponible' and not self.motores:
            raise ValueError('un estudio disponible lleva al menos un motor')


#: 117:RF-2, RF-21: el estado de cada estudio de la matriz en el motor abierto. Una tarea que cierra su estudio lo pasa
#: a «implementado» aquí y cita la 117 en la matriz; la prueba de gobierno exige una entrada por estudio.
ESTADO_ABIERTO: Mapping[str, EstadoAbierto] = {
    'flujo': EstadoAbierto('implementado', ('pgm', 'pandapower', 'opendss', 'oraculo')),
    # El flujo por fases del motor abierto es el de ``flujo_fases.resolver_red`` (082:RF-21): power-grid-model u
    # OpenDSS. El ``runpp_3ph`` de pandapower pide datos de secuencia cero que el grafo no siempre trae, y no se ofrece.
    'flujo_desequilibrado': EstadoAbierto('implementado', ('pgm', 'opendss')),
    # 117 T5 (2026-12-09): IEC 60909 con 3F, 2F, 2FT y 1FT, máximo y mínimo, con power-grid-model; pandapower como
    # segundo motor para la trifásica. 107:RF-61 dio antes la 3F máxima con pandapower.
    'cortocircuito': EstadoAbierto('implementado', ('pgm', 'pandapower')),
    'contingencias': EstadoAbierto('implementado', ('oraculo',)),
    'fiabilidad': EstadoAbierto('implementado', ('propio',)),
    'reconectadores': EstadoAbierto('implementado', ('propio',)),
    'alojamiento': EstadoAbierto('implementado', ('oraculo', 'opendss')),
    'curvas_pv': EstadoAbierto('implementado', ('oraculo', 'pandapower')),
    'cuasi_dinamica': EstadoAbierto('implementado', ('oraculo', 'pgm', 'opendss')),
    'troncal': EstadoAbierto('implementado', ('propio',)),
    'punto_apertura': EstadoAbierto('implementado', ('oraculo', 'pandapower')),
    'condensadores': EstadoAbierto('implementado', ('oraculo', 'pandapower')),
    'balance_fases': EstadoAbierto('implementado', ('pgm', 'opendss')),
    'perfil_tension': EstadoAbierto('implementado', ('oraculo', 'pandapower')),
    'flujo_optimo': EstadoAbierto('no_disponible', motivo='Fuera de esta versión.'),
    'economico': EstadoAbierto('no_disponible', motivo='Lo calcula el conversor, sin motor eléctrico.'),
    'comparacion': EstadoAbierto('no_disponible', motivo='Lo calcula el conversor, sin motor eléctrico.'),
    'protecciones': EstadoAbierto('no_disponible', motivo='Pide el cortocircuito con el motor abierto y las curvas de los equipos.'),
    'armonicos': EstadoAbierto('no_disponible',
                               motivo='Sin fuentes armónicas ni parámetros de frecuencia en el modelo'),
    'calibracion': EstadoAbierto('implementado', ('pandapower', 'pgm', 'oraculo')),
    'obras': EstadoAbierto('implementado', ('pgm',)),
    'gemelo': EstadoAbierto('no_disponible', motivo='Es el oráculo PINN, no un motor eléctrico.'),
    'pide': EstadoAbierto('no_disponible', motivo='Sus casos por año corren en DIgSILENT.'),
    'largo_plazo': EstadoAbierto('no_disponible', motivo='Sus casos por año corren en DIgSILENT.'),
    'pit': EstadoAbierto('implementado', ('pandapower',)),
    'vad': EstadoAbierto('no_disponible', motivo='Lo calcula el conversor, sin motor eléctrico.'),
    'vnr': EstadoAbierto('no_disponible', motivo='Lo calcula el conversor, sin motor eléctrico.'),
    'pronostico': EstadoAbierto('no_disponible', motivo='Lo calcula el conversor, sin motor eléctrico.'),
}

#: 117:RF-21: lo que el motor abierto no calcula en esta versión, con su motivo, aunque el usuario lo pida.
NUNCA_EN_ABIERTO = {
    'dinamica_rms': 'La dinámica RMS pide un motor con contratos verificados de reguladores y protecciones.',
    'emt': 'Los transitorios electromagnéticos piden un motor EMT especializado.',
    'puesta_a_tierra': 'La puesta a tierra pide la resistividad medida y su metodología normativa.',
    'arco_electrico': 'El arco eléctrico pide las curvas de despeje y los equipos reales.',
}


@dataclass(frozen=True)
class PedidoEstudio:
    """117:RF-1: lo que se pide calcular."""
    estudio: str
    caso: str
    anio: int | None = None
    desequilibrado: bool = False
    #: Para el cortocircuito: las fallas pedidas (``3F``, ``2F``, ``2FT``, ``1FT``).
    fallas: tuple[str, ...] = ()
    opciones: Mapping[str, Any] = field(default_factory=dict)
    huella_modelo: str = ''


@dataclass
class ResultadoEstudio:
    """117:RF-1, RF-25: el resultado de un motor, con barras y ramas por fase y la evidencia de la corrida.

    ``barras``: dicts con ``id``, ``fase`` (``'ABC'`` si es equilibrado), ``v_pu`` y, si los hay, ``angulo``, ``p_mw``
    y ``q_mvar``. ``ramas``: ``id``, ``fase``, ``i_ka`` y, si los hay, ``p_mw``, ``q_mvar``, ``perdidas_kw`` y
    ``carga_pct``. ``resumen``: las cifras del estudio en las claves de ``estudios_pf.VALORES``.
    """
    estudio: str
    motor: str
    converge: bool
    version: str = ''
    alcance_validado: bool = False
    diagnosticos: list[str] = field(default_factory=list)
    barras: list[dict[str, Any]] = field(default_factory=list)
    ramas: list[dict[str, Any]] = field(default_factory=list)
    resumen: dict[str, Any] = field(default_factory=dict)
    evidencia: dict[str, Any] = field(default_factory=dict)
    tiempo_s: float | None = None

    def a_dict(self) -> dict[str, Any]:
        return {'estudio': self.estudio, 'motor': self.motor, 'version': self.version, 'converge': self.converge,
                'alcance_validado': self.alcance_validado, 'diagnosticos': list(self.diagnosticos),
                'barras': list(self.barras), 'ramas': list(self.ramas), 'resumen': dict(self.resumen),
                'evidencia': dict(self.evidencia), 'tiempo_s': self.tiempo_s}

    @classmethod
    def de_dict(cls, d: Mapping[str, Any]) -> 'ResultadoEstudio':
        return cls(estudio=str(d['estudio']), motor=str(d['motor']), converge=bool(d['converge']),
                   version=str(d.get('version') or ''), alcance_validado=bool(d.get('alcance_validado')),
                   diagnosticos=list(d.get('diagnosticos') or ()), barras=list(d.get('barras') or ()),
                   ramas=list(d.get('ramas') or ()), resumen=dict(d.get('resumen') or {}),
                   evidencia=dict(d.get('evidencia') or {}), tiempo_s=d.get('tiempo_s'))


class FueraDeAlcance(ValueError):
    """117:RF-4: el pedido no cabe en la física del motor; nunca se sustituye por un cálculo parecido."""


def compuerta(pedido: PedidoEstudio, capacidad: CapacidadMotor, *, tiene_secuencia_cero: bool) -> str | None:
    """117:RF-4: el motivo por el que ``capacidad`` no puede resolver ``pedido``, o None si cabe.

    Un flujo desequilibrado no se resuelve con un motor de secuencia positiva, y una falla a tierra no se degrada a
    trifásica cuando el modelo no trae su impedancia homopolar (Plan Maestro §6.4).
    """
    if pedido.estudio not in capacidad.estudios:
        return f'{capacidad.motor} no calcula «{pedido.estudio}».'
    if (pedido.desequilibrado or pedido.estudio == 'flujo_desequilibrado') and not capacidad.desequilibrio:
        return f'{capacidad.motor} resuelve solo la secuencia positiva: no vale como flujo por fases.'
    a_tierra = [f for f in pedido.fallas if f.endswith('T')]
    if pedido.estudio == 'cortocircuito' and a_tierra:
        if not capacidad.falla_a_tierra:
            return f'{capacidad.motor} no calcula fallas a tierra ({", ".join(a_tierra)}).'
        if not tiene_secuencia_cero:
            return (f'Las fallas {", ".join(a_tierra)} piden la impedancia homopolar de líneas y transformadores, y el '
                    'modelo no la trae: no se calculan como trifásicas.')
    return None


def elegir_motor(pedido: PedidoEstudio, disponibles: Iterable[str], *, tiene_secuencia_cero: bool,
                 estados: Mapping[str, EstadoAbierto] = ESTADO_ABIERTO,
                 capacidades: Mapping[str, CapacidadMotor] = CAPACIDADES) -> str:
    """117:RF-3: el primer motor abierto disponible, por la preferencia del estudio, cuya física admite el pedido.

    Lanza :class:`FueraDeAlcance` con el motivo de cada motor cuando ninguno cabe.
    """
    estado = estados.get(pedido.estudio)
    if estado is None:
        raise FueraDeAlcance(f'Estudio desconocido: «{pedido.estudio}».')
    if estado.madurez == 'no_disponible':
        raise FueraDeAlcance(estado.motivo)
    hay = set(disponibles)
    motivos = []
    for motor in estado.motores:
        if motor not in hay:
            motivos.append(f'{motor} no está instalado.')
            continue
        motivo = compuerta(pedido, capacidades[motor], tiene_secuencia_cero=tiene_secuencia_cero)
        if motivo is None:
            return motor
        motivos.append(motivo)
    raise FueraDeAlcance(' '.join(motivos) or f'Ningún motor abierto para «{pedido.estudio}».')


def plan_de_motores(estudio: str, *, digsilent_disponible: bool, digsilent_implementa: bool,
                    estados: Mapping[str, EstadoAbierto] = ESTADO_ABIERTO) -> tuple[str, ...]:
    """117:RF-5, RF-7: qué motores corren un estudio: los dos en paralelo, solo el abierto o solo DIgSILENT."""
    estado = estados.get(estudio)
    abierto = estado is not None and estado.madurez != 'no_disponible'
    digsilent = digsilent_disponible and digsilent_implementa
    return tuple(m for m, si in ((DIGSILENT, digsilent), (ABIERTO, abierto)) if si)


def resultado_entregado(resultados: Mapping[str, ResultadoEstudio | None]) -> tuple[ResultadoEstudio | None, list[str]]:
    """117:RF-8: el resultado que se entrega y las notas de los que fallaron. Gana el que converge; si convergen los
    dos, el de DIgSILENT, que es la referencia; el fallo del otro queda anotado con su diagnóstico."""
    notas = []
    buenos = {m: r for m, r in resultados.items() if r is not None and r.converge}
    for m, r in resultados.items():
        if m not in buenos:
            causa = '; '.join(r.diagnosticos) if r is not None and r.diagnosticos else 'sin resultado'
            notas.append(f'{m}: no dio resultado ({causa}).')
    for preferido in (DIGSILENT, ABIERTO, *buenos):
        if preferido in buenos:
            return buenos[preferido], notas
    return None, notas


def _por_clave(filas: Sequence[Mapping[str, Any]], valor: str) -> dict[tuple[str, str], float]:
    salida = {}
    for f in filas:
        x = f.get(valor)
        if x is None:
            continue
        x = float(x)
        if math.isfinite(x):
            salida[(str(f['id']), str(f.get('fase') or 'ABC'))] = x
    return salida


def _diferencias(a: dict, b: dict) -> tuple[list[float], int, int]:
    comunes = sorted(set(a) & set(b))
    return [abs(a[k] - b[k]) for k in comunes], len(comunes), len(set(a) | set(b))


@dataclass(frozen=True)
class Tolerancia:
    """117:RF-6: la tolerancia de un estudio (Plan Maestro §6.6: por estudio, no un umbral universal)."""
    dv_pu: float = 0.01
    di_rel: float = 0.05
    dp_rel: float = 0.02


def tolerancia_de_perfil(perfil: Mapping[str, Any] | None, estudio: str) -> Tolerancia:
    """La tolerancia de ``estudio`` en ``motor_abierto.tolerancias`` del perfil, o la de por defecto."""
    datos = (((perfil or {}).get('motor_abierto') or {}).get('tolerancias') or {})
    propia = {**(datos.get('*') or {}), **(datos.get(estudio) or {})}
    base = Tolerancia()
    return Tolerancia(float(propia.get('dv_pu', base.dv_pu)), float(propia.get('di_rel', base.di_rel)),
                      float(propia.get('dp_rel', base.dp_rel)))


def comparar(a: ResultadoEstudio, b: ResultadoEstudio, tolerancia: Tolerancia = Tolerancia()) -> dict[str, Any]:
    """117:RF-6, RF-9: la comparación de dos resultados del mismo estudio, por barra y fase.

    Lanza ``ValueError`` si los dos vienen del mismo motor: un resultado no se valida consigo mismo (Plan Maestro §6.6).
    """
    if a.motor == b.motor:
        raise ValueError(f'un resultado de {a.motor} no se valida consigo mismo')  # 117:RF-9
    if a.estudio != b.estudio:
        raise ValueError(f'estudios distintos: {a.estudio} y {b.estudio}')
    dv, n_v, tot_v = _diferencias(_por_clave(a.barras, 'v_pu'), _por_clave(b.barras, 'v_pu'))
    ia, ib = _por_clave(a.ramas, 'i_ka'), _por_clave(b.ramas, 'i_ka')
    # 117:RF-14: el cortocircuito da la Ik″ por barra, falla y caso (``fase`` = «3F|max»), no tensiones: su diferencia
    # cuenta como la de corriente y sus barras como las comunes.
    ka, kb = _por_clave(a.barras, 'ik_ka'), _por_clave(b.barras, 'ik_ka')
    ia, ib = {**ia, **{('ik', *k): x for k, x in ka.items()}}, {**ib, **{('ik', *k): x for k, x in kb.items()}}
    if not n_v and (ka or kb):
        n_v, tot_v = len(set(ka) & set(kb)), len(set(ka) | set(kb))
    di = [abs(ia[k] - ib[k]) / max(abs(ib[k]), 1e-9) for k in sorted(set(ia) & set(ib)) if abs(ib[k]) > 1e-6]
    resumen = {}
    for clave in sorted(set(a.resumen) & set(b.resumen)):
        x, y = a.resumen[clave], b.resumen[clave]
        if isinstance(x, (int, float)) and isinstance(y, (int, float)) and math.isfinite(x) and math.isfinite(y):
            resumen[clave] = {a.motor: x, b.motor: y, 'diferencia': x - y,
                              'relativa': (x - y) / abs(y) if abs(y) > 1e-9 else None}
    max_dv = max(dv) if dv else None
    rmse_dv = math.sqrt(sum(d * d for d in dv) / len(dv)) if dv else None
    max_di = max(di) if di else None
    dp = [abs(v['relativa']) for k, v in resumen.items() if k in ('cabecera_kw', 'perdidas_kw')
          and v['relativa'] is not None]
    fuera = []
    if max_dv is not None and max_dv > tolerancia.dv_pu:
        fuera.append(f'tensión: {max_dv:.4f} p.u. > {tolerancia.dv_pu}')
    if max_di is not None and max_di > tolerancia.di_rel:
        fuera.append(f'corriente: {max_di:.1%} > {tolerancia.di_rel:.0%}')
    if dp and max(dp) > tolerancia.dp_rel:
        fuera.append(f'potencia: {max(dp):.1%} > {tolerancia.dp_rel:.0%}')
    return {
        'estudio': a.estudio, 'motores': [a.motor, b.motor],
        'converge': {a.motor: a.converge, b.motor: b.converge},
        'tiempo_s': {a.motor: a.tiempo_s, b.motor: b.tiempo_s},
        'barras_comunes': n_v, 'cobertura': (n_v / tot_v) if tot_v else None,
        'max_dv_pu': max_dv, 'rmse_dv_pu': rmse_dv, 'max_di_rel': max_di, 'resumen': resumen,
        'tolerancia': {'dv_pu': tolerancia.dv_pu, 'di_rel': tolerancia.di_rel, 'dp_rel': tolerancia.dp_rel},
        'dentro_de_tolerancia': bool(a.converge and b.converge and n_v and not fuera), 'fuera': fuera,
    }

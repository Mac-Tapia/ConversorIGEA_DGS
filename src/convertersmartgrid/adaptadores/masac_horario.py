"""El control del agente en los módulos del conversor, hora a hora y en sombra (spec 114, RF-44 a, b y d; T15).

RF-44 pide el agente de control en cuatro módulos, cada uno con su puerta frente al método actual: (a) la conmutación
horaria de los bancos entre máxima y valle, frente a los bancos fijos que limita el valle (073); (b) las tomas de los
transformadores de SET y las consignas de barra, frente a lo que fija la calibración (014, 021:RF-79); (c) las
transferencias, que son la T26 (``masac_transferencias``); y (d) el perfil de tensión de las 24 horas del día de máxima
en «Sin proyecto» y «Con proyecto» (094), con pérdidas y violaciones por hora. Nota de la T15 (2026-12-05): (a), (b) y
(d) piden un entorno por hora, con la curva de cada alimentador. Eso es este módulo.

Cada hora es un flujo del motor abierto (117:RF-13) con la demanda de cada alimentador por el factor de su curva, como
las series temporales de la 117 (RF-19); nada de DIgSILENT en el bucle (114:RF-4) y nada se escribe en la red de
entrada: cada hora trabaja sobre una copia. El método actual no se reescribe: los bancos fijos son los de la red; la
consigna de la calibración la da ``demanda_medida.consigna_de_la_fuente``; las horas de valle, ``valle.valle_de_alcance``
(073:RF-42); y la regla de cada puerta es ``escalera_optima.cumple`` y ``cumple_en_valle`` (073:RF-17, 042:RF-85) o
``perfil_tension.comparar`` (094:RF-13, RF-14). La factibilidad (RF-34) se mide con la vara de la escalera
(``madrl_obras.vara_de``, 114:RF-101) frente al método en cada hora.
"""
from __future__ import annotations

import copy
import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, ClassVar

import numpy as np

from ..aplicacion import perfil_tension
from ..aplicacion.demanda_medida import consigna_de_la_fuente
from ..aplicacion.escalera_optima import cumple, cumple_en_valle
from ..aplicacion.valle import Ajustes, valle_de_alcance
from .digital_twin.contratos_fisicos import mover_toma, posicion_de_toma
from .digital_twin.muestra_radial import escalar_nodo
from .madrl_obras import Evaluacion, evaluar_flujo, vara_de
from .masac_entorno import (
    BaseParalela,
    EspacioCaja,
    EspacioDict,
    EspacioDiscreto,
    ParametrosAgente,
    tomas_de,
)
from .motores_estudio.red import alimentadores, resolver, violaciones_de_flujo

try:
    from gymnasium import spaces as _gym_spaces
except ImportError:  # pragma: no cover - depende de lo instalado
    _gym_spaces = None

#: Las horas del día de máxima.
HORAS = 24
#: Los módulos horarios de 114:RF-44: (a) bancos, (b) tomas y consignas, (d) perfil. La (c) es la T26.
MODULOS = ('bancos', 'tomas', 'perfil')
#: Los casos del perfil (d); los demás módulos son de «Sin proyecto», donde vive la calibración (014:RF-1).
CASOS = ('sin_proyecto', 'con_proyecto')
#: 114:RF-62: hasta cuántas combinaciones de una hora se recorren todas; más, por agente (descenso por coordenadas).
MAX_COMBINACIONES = 256
#: Los bancos de un alimentador que conmuta un agente: 2**6 acciones. Más, se dice en vez de recortar (RF-62).
MAX_BANCOS_POR_AGENTE = 6
#: La observación de cada agente: la hora (seno y coseno), el factor de sus alimentadores, la tensión mínima y máxima y
#: las violaciones de la hora anterior, su acción actual y el caso.
TAM_OBS = 8
#: Por debajo de esta tensión nominal la barra es de baja: el perfil y la regla son de media (094:RF-13).
KV_MEDIA_MIN = perfil_tension.KV_MEDIA_MIN
#: La regla del método actual de cada módulo, como se cita en la puerta.
REGLAS = {
    'bancos': '073:RF-17, 042:RF-85 (escalera_optima.cumple y cumple_en_valle en las horas de valle de la 073): '
              'nada peor que con los bancos fijos',
    'tomas': '014:RF-1, 021:RF-79 (escalera_optima.cumple frente a la toma de la red y la consigna de '
             'demanda_medida.consigna_de_la_fuente): nada peor que con lo que fija la calibración',
    'perfil': '094:RF-13, RF-14 (perfil_tension.comparar del perfil de media de cada hora y caso): ni más barras bajo '
              'el límite ni por encima del máximo',
}
#: Cómo se dice cada violación en el motivo.
_VIOLACION = {'subtension': 'subtensión', 'sobretension': 'sobretensión', 'sobrecarga': 'sobrecarga'}


class EntornoHorarioError(ValueError):
    """Una red, unas curvas o un módulo con los que no se puede plantear el entorno horario."""


# ------------------------------------------------------------------ curvas del día de máxima
def curvas_del_dia(perfiles: Mapping[str, Sequence[float]], alimentadores_: Iterable[str]) -> dict[str, tuple[float, ...]]:
    """114:RF-44: la curva de las 24 horas del día de máxima de cada alimentador, sobre su máxima (la hora de la máxima
    vale 1: el grafo está calibrado a la máxima propia de cada alimentador).

    Como las series de la 117 (RF-19), la curva se pide entera: un alimentador sin curva, con otro número de horas o
    sin demanda es un error que lo nombra, no una curva plana callada."""
    nombres = sorted(str(a) for a in alimentadores_)
    sin = [a for a in nombres if a not in perfiles]
    if sin:
        raise EntornoHorarioError(f'faltan las curvas del día de máxima de: {", ".join(sin)}')
    salida = {}
    for a in nombres:
        x = [float(v) for v in perfiles[a]]
        if len(x) != HORAS:
            raise EntornoHorarioError(f'la curva de {a} tiene {len(x)} valores y el día de máxima tiene {HORAS} horas')
        if not all(math.isfinite(v) and v >= 0 for v in x) or max(x) <= 0:
            raise EntornoHorarioError(f'la curva de {a} no tiene demanda: hace falta una curva medida con valores '
                                      'positivos')
        tope = max(x)
        salida[a] = tuple(v / tope for v in x)
    return salida


def curvas_de_registros(registros: Mapping[str, Iterable[Sequence[Any]]]) -> tuple[dict[str, tuple[float, ...]], str]:
    """114:RF-44: de los registros ``(fecha, kW, …)`` de la cabecera de cada alimentador (los de ``demanda_medida``,
    051), el día de la mayor suma de todos y la media de cada hora de ese día de cada uno, sobre su máxima horaria.

    Un instante cuenta solo si todos los alimentadores lo registran, como el valle (073:RF-5): con un hueco, la suma
    saldría baja sin serlo."""
    por: dict[str, dict[datetime, float]] = {}
    for a, filas in registros.items():
        por[str(a)] = {f[0]: float(f[1]) for f in filas
                       if isinstance(f[0], datetime) and f[1] is not None and math.isfinite(float(f[1]))}
    if not por or not all(por.values()):
        raise EntornoHorarioError('sin registros de cabecera de todos los alimentadores para la curva del día')
    comunes = set.intersection(*(set(c) for c in por.values()))
    if not comunes:
        raise EntornoHorarioError('ningún instante con registro de todos los alimentadores')
    pico = max(sorted(comunes), key=lambda t: sum(c[t] for c in por.values()))
    dia = pico.date()
    curvas = {}
    for a, c in sorted(por.items()):
        horas: list[list[float]] = [[] for _ in range(HORAS)]
        for t in comunes:
            if t.date() == dia:
                horas[t.hour].append(c[t])
        faltan = [h for h in range(HORAS) if not horas[h]]
        if faltan:
            raise EntornoHorarioError(f'{a}: el día de máxima ({dia}) no tiene registros en las horas '
                                      f'{", ".join(map(str, faltan))}')
        curvas[a] = [sum(x) / len(x) for x in horas]
    return curvas_del_dia(curvas, curvas), dia.isoformat()


def horas_de_valle(curvas: Mapping[str, Sequence[float]]) -> tuple[tuple[int, ...], dict[str, Any]]:
    """114:RF-44 (a), 073:RF-42: las horas del día que no pasan del punto con que la 073 comprueba los bancos.

    El punto lo da ``valle.valle_de_alcance`` con la suma de los alimentadores en las 24 horas: la demanda media sin
    ceros (por defecto) o el mínimo del valle. Un día no tiene ventana semanal (073:RF-35), así que el valle es el
    registro menor del día, y se dice en los avisos."""
    # Las fechas de la medición de cabecera son locales y sin zona (`demanda_medida`): la curva del día, igual.
    origen = datetime(2000, 1, 1)  # noqa: DTZ001
    suma = [sum(float(c[h]) for c in curvas.values()) for h in range(HORAS)]
    curva = [(origen + timedelta(hours=h), 1000.0 * suma[h], None) for h in range(HORAS)]
    v = valle_de_alcance('día de máxima', {'suma': curva}, Ajustes())
    if not v.comprobado or v.instante is None:
        return (), {'comprobado': False, 'motivo': v.motivo, 'avisos': list(v.avisos), 'punto_kw': None}
    punto = float((v.media or v.instante)['kw'])
    horas = tuple(h for h in range(HORAS) if 1000.0 * suma[h] <= punto + 1e-9)
    return horas, {'comprobado': True, 'motivo': '', 'avisos': list(v.avisos), 'punto_kw': punto,
                   'punto': 'media' if v.media is not None else 'minimo', 'hora_minima': v.instante['fecha'].hour}


# ------------------------------------------------------------------ actuadores y medida
@dataclass(frozen=True)
class Actuador:
    """Lo que mueve un agente cada hora: bancos de su alimentador (máscara de bits), la toma de un transformador de
    SET (su posición) o la consigna de una fuente (su valor). ``metodo`` es la acción del método actual."""

    agente: str
    tipo: str
    elementos: tuple[str, ...]
    valores: tuple[float, ...]
    metodo: int

    @property
    def n_acciones(self) -> int:
        return 2 ** len(self.elementos) if self.tipo == 'banco' else len(self.valores)


@dataclass
class Medida:
    """Una hora de un caso con unas acciones, medida con el motor abierto."""

    converge: bool
    vm_min: float
    vm_max: float
    perdidas_kw: float
    violaciones: int
    absoluta: Evaluacion
    evaluacion: Evaluacion
    u: dict[str, float] = field(default_factory=dict)
    carga: dict[str, float] = field(default_factory=dict)
    bajo_limite: int = 0
    sobre_limite: int = 0
    motivos: list[str] = field(default_factory=list)

    @property
    def en_norma(self) -> bool:
        """Con la vara de la escalera frente al método de esa hora (114:RF-101)."""
        return self.converge and self.evaluacion.en_norma

    def para_regla(self) -> dict[str, Any]:
        """La forma que leen ``cumple`` y ``cumple_en_valle``."""
        return {'converge': self.converge, 'u': self.u, 'carga': self.carga}


def _sin_flujo() -> Evaluacion:
    return Evaluacion(math.inf, 0.0, 0.0, 0.0)


def _normalizar(grafo: Mapping[str, Any]) -> dict[str, Any]:
    """La red con la carga aparte en cada nodo: escalar la neta escalaría también el banco (``grafo_en_valle``)."""
    g = copy.deepcopy(dict(grafo))
    for d in (g.get('nodos') or {}).values():
        if 'carga_p_mw' not in d:
            d['carga_p_mw'] = float(d.get('p_mw') or 0.0) + float(d.get('gen_p_mw') or 0.0)
            d['carga_q_mvar'] = (float(d.get('q_mvar') or 0.0) + float(d.get('gen_q_mvar') or 0.0)
                                 + float(d.get('banco_q_mvar') or 0.0))
    return g


def _poner_banco(nodo: dict[str, Any], q_mvar: float, conectado: bool) -> None:
    actual = float(nodo.get('banco_q_mvar') or 0.0)
    nuevo = float(q_mvar) if conectado else 0.0
    nodo['banco_q_mvar'] = nuevo
    nodo['q_mvar'] = float(nodo.get('q_mvar') or 0.0) + actual - nuevo


def _espacio_observacion(n_acciones: int):
    if _gym_spaces is not None:
        return _gym_spaces.Dict({'observation': _gym_spaces.Box(-np.inf, np.inf, (TAM_OBS,), np.float32),
                                 'action_mask': _gym_spaces.Box(0, 1, (n_acciones,), np.int8)})
    return EspacioDict({'observation': EspacioCaja(-np.inf, np.inf, TAM_OBS, np.float32),
                        'action_mask': EspacioCaja(0, 1, n_acciones, np.int8)})


def _espacio_accion(n_acciones: int):
    return _gym_spaces.Discrete(n_acciones) if _gym_spaces is not None else EspacioDiscreto(n_acciones)


# ------------------------------------------------------------------ el entorno
class EntornoHorario(BaseParalela):
    """114:RF-44 (a), (b), (d): el ``ParallelEnv`` de las 24 horas del día de máxima de un módulo.

    Cada paso es una hora: cada agente elige la acción de esa hora, el motor abierto resuelve la red con la demanda de
    cada alimentador por su curva, y la recompensa común resta las pérdidas de la hora, lo que se pasa de los límites y
    las maniobras. En el perfil (d) el episodio sigue con las 24 horas de «Con proyecto». Agentes, sin tamaños fijos:
    uno por alimentador con bancos (``alimentador:``), uno por transformador de SET con toma declarada (``set:``) y uno
    por fuente con consignas que probar (``sistema:``)."""

    metadata: ClassVar[dict[str, Any]] = {'name': 'masac_horario_v1', 'is_parallelizable': True}

    def __init__(self, grafo: Mapping[str, Any], curvas: Mapping[str, Sequence[float]], p: ParametrosAgente,
                 modulo: str, *, con_proyecto: Mapping[str, Any] | None = None,
                 bancos_nuevos: Mapping[str, float] | None = None, consignas_pu: Sequence[float] | None = None,
                 protegidos: Iterable[str] = (), motor: str | None = None, castigo_violacion: float = 1.0) -> None:
        if modulo not in MODULOS:
            raise EntornoHorarioError(f'Los módulos horarios son {", ".join(MODULOS)}, no {modulo!r}: las '
                                      'transferencias (c) tienen su entorno en masac_transferencias (T26).')
        self.modulo, self.p, self.motor, self.castigo = modulo, p, motor, float(castigo_violacion)
        self.avisos: list[str] = []
        base = _normalizar(grafo)
        for nodo, q in sorted((bancos_nuevos or {}).items()):
            if nodo not in base['nodos']:
                raise EntornoHorarioError(f'el banco nuevo {nodo} no está en la red')
            d = base['nodos'][nodo]
            d['banco_q_mvar'] = float(d.get('banco_q_mvar') or 0.0) + float(q)
            d['q_mvar'] = float(d.get('q_mvar') or 0.0) - float(q)
        self._grafos = [base]
        self.casos = ['sin_proyecto']
        if modulo == 'perfil':
            if con_proyecto is not None:
                self._grafos.append(_normalizar(con_proyecto))
                self.casos.append('con_proyecto')
            else:
                self.avisos.append('Sin la red de «Con proyecto»: el perfil se mide solo en «Sin proyecto».')
        self.zonas = alimentadores(base)
        self.curvas = curvas_del_dia(curvas, self.zonas)
        self.horas_valle, self.valle = horas_de_valle(self.curvas)
        self.avisos += self.valle['avisos']
        protegidos = {str(x) for x in protegidos}
        actuadores: list[Actuador] = []
        if modulo in ('bancos', 'perfil'):
            actuadores += self._bancos(base, protegidos)
        if modulo in ('tomas', 'perfil'):
            actuadores += self._tomas_y_consignas(base, protegidos, consignas_pu)
        if not actuadores:
            que = {'bancos': 'ningún banco existente ni nuevo que conmutar',
                   'tomas': 'ninguna toma declarada (paso y límites) ni consignas que probar en sus fuentes',
                   'perfil': 'ningún banco, toma declarada ni consigna que mover'}[modulo]
            raise EntornoHorarioError(f'La red no tiene {que}: el módulo {modulo} no tiene entorno.')
        self.actuadores = {a.agente: a for a in actuadores}
        self.possible_agents = [a.agente for a in actuadores]
        self.agents: list[str] = []
        self._obs = {a: _espacio_observacion(x.n_acciones) for a, x in self.actuadores.items()}
        self._acc = {a: _espacio_accion(x.n_acciones) for a, x in self.actuadores.items()}
        self._cache: dict[tuple, Medida] = {}
        #: La vara de cada hora y caso, la del flujo del método (114:RF-101).
        self._varas: dict[tuple[int, int], Any] = {}
        self.paso = 0
        self.actuales = self.acciones_del_metodo()
        self.ultima: Medida | None = None

    # -------------------------------------------------- actuadores
    def _bancos(self, base: Mapping[str, Any], protegidos: set[str]) -> list[Actuador]:
        salida = []
        for a, barras in sorted(self.zonas.items()):
            nodos = [n for n in barras if float(base['nodos'][n].get('banco_q_mvar') or 0.0) > 0 and n not in protegidos
                     and not base['nodos'][n].get('operador')]
            if not nodos:
                continue
            if len(nodos) > MAX_BANCOS_POR_AGENTE:
                raise EntornoHorarioError(f'{a} tiene {len(nodos)} bancos: son {2 ** len(nodos)} acciones por hora, más '
                                          f'de las de {MAX_BANCOS_POR_AGENTE} bancos que conmuta un agente.')
            q = tuple(float(base['nodos'][n]['banco_q_mvar']) for n in nodos)
            # El método de la 073: los bancos fijos, todos conectados todas las horas (su número ya lo limitó el valle).
            salida.append(Actuador(f'alimentador:{a}', 'banco', tuple(nodos), q, 2 ** len(nodos) - 1))
        return salida

    def _tomas_y_consignas(self, base: Mapping[str, Any], protegidos: set[str],
                           consignas_pu: Sequence[float] | None) -> list[Actuador]:
        salida = []
        ramas = {str(r.get('id')): r for r in base.get('ramas') or []}
        # 014:RF-15: nada del operador se toca; ``tomas_de`` ya aparta lo protegido.
        for ident in tomas_de(base, set(base['nodos']), protegidos):
            if ramas[ident].get('operador'):
                continue
            t = ramas[ident]['toma']
            posiciones = tuple(float(x) for x in range(int(t['minimo']), int(t['maximo']) + 1))
            actual = round(posicion_de_toma(t))
            if actual not in posiciones:
                self.avisos.append(f'{ident}: su toma está en {actual}, fuera de {posiciones[0]:g} a {posiciones[-1]:g}.')
                continue
            salida.append(Actuador(f'set:{ident}', 'toma', (ident,), posiciones, posiciones.index(actual)))
        for n, d in sorted(base['nodos'].items()):
            if not d.get('fuente') or n in protegidos:
                continue
            u = self._consigna_de_calibracion(n, d)
            pedidas = list(consignas_pu or ())
            if not pedidas and self.p.paso_consigna_pu:
                paso = float(self.p.paso_consigna_pu)
                pedidas = [u + k * paso for k in range(-self.p.max_consignas - 1, self.p.max_consignas + 2)]
            if not pedidas:
                continue
            valores = tuple(sorted({round(float(x), 6) for x in pedidas} | {round(u, 6)}))
            salida.append(Actuador(f'sistema:{n}', 'consigna', (n,), valores, valores.index(round(u, 6))))
        return salida

    def _consigna_de_calibracion(self, nodo: str, d: Mapping[str, Any]) -> float:
        """021:RF-79: la consigna que fija la calibración, con la regla de ``consigna_de_la_fuente``; si la medida está
        fuera de la banda no se aplica sola y queda lo de hoy, y se dice."""
        hoy = float(d.get('v_pu') or 1.0)
        # La medida es la consigna con que quedó calibrada la fuente (``v_pu``): ``u_medida`` del gemelo es la tensión
        # que dio el flujo de DIgSILENT, no un medidor (en la red real difería en milésimas y el método no era el mismo
        # en los bancos y en las tomas).
        medida = {'pu': hoy, 'origen': 'calibracion'}
        c, aviso = consigna_de_la_fuente(medida, del_operador=False, pu_operador=None)
        if aviso:
            self.avisos.append(f'{nodo}: {aviso}')
        return float(c['pu']) if c and c.get('pu') is not None else hoy

    def acciones_del_metodo(self) -> dict[str, int]:
        """La acción del método actual de cada agente: bancos fijos, toma y consigna de la calibración."""
        return {a: x.metodo for a, x in self.actuadores.items()}

    def valor(self, agente: str, accion: int) -> Any:
        """Lo que significa una acción: los bancos conectados, la posición de la toma o la consigna."""
        x = self.actuadores[agente]
        if x.tipo == 'banco':
            return [n for i, n in enumerate(x.elementos) if int(accion) >> i & 1]
        return x.valores[int(accion)]

    # -------------------------------------------------- API de ParallelEnv
    def observation_space(self, agent: str):
        return self._obs[agent]

    def action_space(self, agent: str):
        return self._acc[agent]

    @property
    def caso(self) -> int:
        return self.paso // HORAS

    @property
    def hora(self) -> int:
        return self.paso % HORAS

    def reset(self, seed: int | None = None, options: Mapping[str, Any] | None = None):
        self.paso = 0
        self.agents = list(self.possible_agents)
        self.actuales = self.acciones_del_metodo()
        self.ultima = None
        return self._observar(), {a: {} for a in self.agents}

    def step(self, actions: Mapping[str, int]):
        acciones = {a: int(actions.get(a, self.actuales[a])) for a in self.possible_agents}
        for a, i in acciones.items():
            if not 0 <= i < self.actuadores[a].n_acciones:
                raise EntornoHorarioError(f'{a}: la acción {i} no existe')
        m = self.medir(self.caso, self.hora, acciones)
        maniobras = self._maniobras(self.actuales, acciones)
        costo = (m.perdidas_kw / 1000.0 * float(self.p.costo_perdidas_mw)
                 + self.castigo * (_suma(m.absoluta) if m.converge else 10.0)
                 + float(self.p.costo_maniobra) * maniobras)
        self.actuales, self.ultima = acciones, m
        self.paso += 1
        fin = self.paso >= HORAS * len(self.casos)
        info = {'caso': self.casos[(self.paso - 1) // HORAS], 'hora': (self.paso - 1) % HORAS, 'en_norma': m.en_norma,
                'perdidas_kw': m.perdidas_kw, 'maniobras': maniobras}
        agentes = list(self.agents)
        if self.paso % HORAS == 0:
            # Cada caso empieza con lo que fija el método, como el día siguiente de la red real.
            self.actuales = self.acciones_del_metodo()
        obs = self._observar() if not fin else {a: self._observar_uno(a) for a in agentes}
        if fin:
            self.agents = []
        return (obs, {a: -costo for a in agentes}, {a: fin for a in agentes}, {a: False for a in agentes},
                {a: dict(info) for a in agentes})

    def render(self) -> None:
        return None

    def close(self) -> None:
        return None

    def _maniobras(self, antes: Mapping[str, int], despues: Mapping[str, int]) -> int:
        total = 0
        for a, x in self.actuadores.items():
            if x.tipo == 'banco':
                total += (int(antes[a]) ^ int(despues[a])).bit_count()
            else:
                total += abs(int(antes[a]) - int(despues[a]))
        return total

    def _factor_de(self, agente: str) -> float:
        x = self.actuadores[agente]
        if x.tipo == 'banco':
            nombres = [agente.split(':', 1)[1]]
        else:
            nombres = list(self.curvas)
        return float(np.mean([self.curvas[a][self.hora] for a in nombres]))

    def _observar_uno(self, agente: str) -> dict[str, np.ndarray]:
        x = self.actuadores[agente]
        m = self.ultima
        angulo = 2 * math.pi * self.hora / HORAS
        obs = np.array([math.sin(angulo), math.cos(angulo), self._factor_de(agente),
                        m.vm_min if m and m.converge else 1.0, m.vm_max if m and m.converge else 1.0,
                        m.violaciones / (1.0 + m.violaciones) if m else 0.0,
                        self.actuales[agente] / max(x.n_acciones - 1, 1), float(self.caso)], dtype=np.float32)
        return {'observation': obs, 'action_mask': np.ones(x.n_acciones, dtype=np.int8)}

    def _observar(self) -> dict[str, dict[str, np.ndarray]]:
        return {a: self._observar_uno(a) for a in self.agents}

    # -------------------------------------------------- la física de una hora
    def red_de_la_hora(self, caso: int, hora: int, acciones: Mapping[str, int]) -> dict[str, Any]:
        """La red de esa hora y caso con esas acciones: la demanda de cada alimentador por su curva (los bancos y las
        centrales no escalan, ``escalar_nodo``), los bancos conectados, la toma y la consigna de cada agente."""
        g = copy.deepcopy(self._grafos[caso])
        for a, barras in self.zonas.items():
            f = self.curvas[a][hora]
            for n in barras:
                if n in g['nodos']:
                    g['nodos'][n] = escalar_nodo(g['nodos'][n], f)
        ramas = {str(r.get('id')): r for r in g.get('ramas') or []}
        for a, x in self.actuadores.items():
            i = int(acciones[a])
            if x.tipo == 'banco':
                for k, (n, q) in enumerate(zip(x.elementos, x.valores, strict=True)):
                    _poner_banco(g['nodos'][n], q, bool(i >> k & 1))
            elif x.tipo == 'toma':
                r = ramas[x.elementos[0]]
                r['toma'] = mover_toma(r['toma'], x.valores[i] - posicion_de_toma(r['toma']))
            else:
                g['nodos'][x.elementos[0]]['v_pu'] = x.valores[i]
        return g

    def medir(self, caso: int, hora: int, acciones: Mapping[str, int]) -> Medida:
        """Una hora de un caso con esas acciones; la vara es la del método en esa hora (114:RF-101): en las horas de
        valle nada peor que el método, en las demás la subtensión y la sobrecarga se corrigen."""
        clave = (caso, hora, tuple(int(acciones[a]) for a in self.possible_agents))
        if clave in self._cache:
            return self._cache[clave]
        metodo = self.acciones_del_metodo()
        partida = None if clave[2] == tuple(metodo[a] for a in self.possible_agents) else self.medir(caso, hora, metodo)
        g = self.red_de_la_hora(caso, hora, acciones)
        f = resolver(g, motor=self.motor)
        if not f.converge or f.m is None:
            m = Medida(False, float('nan'), float('nan'), float('nan'), 1, _sin_flujo(), _sin_flujo(),
                       motivos=['no converge'])
            self._cache[clave] = m
            return m
        v, th = np.asarray(f.sol.v, dtype=float), np.asarray(f.sol.theta, dtype=float)
        absoluta, _ = evaluar_flujo(f.m, v, th, self.p.obras)
        if partida is None:
            vara = vara_de(f.m, v, th, self.p.obras, 'valle' if hora in self.horas_valle else 'maxima')
            self._varas[(caso, hora)] = vara
        else:
            vara = self._varas.get((caso, hora))
        evaluacion = evaluar_flujo(f.m, v, th, self.p.obras, None, vara)[0] if vara is not None else absoluta
        nodos = g['nodos']
        u = {n: x for n, x in f.v.items() if x > 0 and float(nodos.get(n, {}).get('kv') or 0.0) >= KV_MEDIA_MIN
             and not nodos.get(n, {}).get('fuente')}
        carga = {r: c for r, c in f.carga.items() if f.clase.get(r) == 'ElmLne'}
        limites = {'tension_min_pu': self.p.obras.tension_min_pu, 'tension_max_pu': self.p.obras.tension_max_pu,
                   'cargabilidad_max_pct': self.p.obras.cargabilidad_max_pct}
        viol = [x for x in violaciones_de_flujo(f, limites)
                if (x['elemento'] in u if x['tipo'] != 'sobrecarga' else x['elemento'] in carga)]
        (vmin, _b), (vmax, _c) = f.vm_extremos()
        m = Medida(True, float(min(u.values(), default=vmin)), float(max(u.values(), default=vmax)),
                   float(f.perdidas_kw), len(viol), absoluta, evaluacion, u, carga,
                   bajo_limite=sum(1 for x in u.values() if x < self.p.obras.tension_min_pu),
                   sobre_limite=sum(1 for x in u.values() if x > self.p.obras.tension_max_pu),
                   motivos=[f"{_VIOLACION[x['tipo']]} en {x['elemento']}" for x in viol[:3]])
        self._cache[clave] = m
        return m


    def perfil_de(self, caso: int, hora: int, acciones: Mapping[str, int]) -> dict[str, float]:
        """094:RF-1: el perfil de media de esa hora (barra → tensión), con ``perfil_tension.perfil``."""
        m = self.medir(caso, hora, acciones)
        if not m.converge:
            return {}
        cortos = {perfil_tension.nombre(n): x for n, x in m.u.items()}
        return {p['barra']: p['u'] for p in perfil_tension.perfil(self._grafos[caso], cortos)}


def _suma(e: Evaluacion) -> float:
    return float(e.subtension + e.sobretension + e.sobrecarga / 100.0)


# ------------------------------------------------------------------ jugar, factibilidad y puerta
def regla_del_metodo(entorno: EntornoHorario) -> Callable[[str, np.ndarray, np.ndarray], int]:
    """El método actual como política: bancos fijos, toma y consigna de la calibración, todas las horas."""
    metodo = entorno.acciones_del_metodo()
    return lambda a, _o, _m: metodo[a]


def jugar_horario(entorno: EntornoHorario, elegir: Callable[[str, np.ndarray, np.ndarray], int]) -> dict[str, Any]:
    """Las 24 horas de cada caso con ``elegir(agente, observación, máscara)``: cada hora con sus pérdidas y sus
    violaciones (114:RF-44 d) y el resumen del día. Nada se aplica."""
    obs, _ = entorno.reset(seed=1)
    filas = []
    while entorno.agents:
        caso, hora = entorno.caso, entorno.hora
        acciones = {a: int(elegir(a, obs[a]['observation'], obs[a]['action_mask'])) for a in entorno.agents}
        obs, _r, _t, _tr, info = entorno.step(acciones)
        m = entorno.medir(caso, hora, acciones)
        filas.append({'caso': entorno.casos[caso], 'hora': hora, 'valle': hora in entorno.horas_valle,
                      'converge': m.converge, 'vm_min': m.vm_min, 'vm_max': m.vm_max, 'perdidas_kw': m.perdidas_kw,
                      'violaciones': m.violaciones, 'subtension': m.absoluta.subtension,
                      'sobretension': m.absoluta.sobretension, 'sobrecarga': m.absoluta.sobrecarga,
                      'bajo_limite': m.bajo_limite, 'sobre_limite': m.sobre_limite, 'en_norma': m.en_norma,
                      'maniobras': next(iter(info.values()))['maniobras'],
                      'acciones': {a: entorno.valor(a, i) for a, i in acciones.items()}, '_acciones': acciones})
    return {'filas': filas, 'resumen': _resumen(filas, entorno.casos)}


def _resumen(filas: Sequence[Mapping[str, Any]], casos: Sequence[str]) -> dict[str, Any]:
    def de(fs):
        ok = [f for f in fs if f['converge']]
        return {'energia_perdida_kwh': sum(f['perdidas_kw'] for f in ok),
                'horas_fuera_de_norma': sum(1 for f in fs if not f['converge'] or f['violaciones']),
                'violaciones': sum(f['violaciones'] for f in fs), 'maniobras': sum(f['maniobras'] for f in fs),
                'no_convergen': len(fs) - len(ok), 'vm_min': min((f['vm_min'] for f in ok), default=None),
                'vm_max': max((f['vm_max'] for f in ok), default=None)}

    total = de(filas)
    total['por_caso'] = {c: de([f for f in filas if f['caso'] == c]) for c in casos}
    return total


def _combinaciones(entorno: EntornoHorario, caso: int, hora: int, max_combinaciones: int,
                   aceptable: Callable[[dict[str, int], Medida], bool],
                   clave: Callable[[Medida], tuple]) -> tuple[dict[str, int], str]:
    """La mejor combinación de acciones de una hora por ``clave`` entre las ``aceptable``: todas, mientras no pasen de
    ``max_combinaciones`` (114:RF-62); si pasan, un agente cada vez con los demás quietos, dos vueltas, y se dice. El
    método es el punto de partida: nunca sale una combinación peor que él."""
    agentes = entorno.possible_agents
    metodo = entorno.acciones_del_metodo()
    tamanos = [entorno.actuadores[a].n_acciones for a in agentes]
    mejor, mejor_clave = dict(metodo), clave(entorno.medir(caso, hora, metodo))

    def probar(acc: dict[str, int]) -> None:
        nonlocal mejor, mejor_clave
        m = entorno.medir(caso, hora, acc)
        if clave(m) < mejor_clave and aceptable(acc, m):
            mejor, mejor_clave = acc, clave(m)

    if math.prod(tamanos) <= max_combinaciones:
        for combo in itertools.product(*(range(n) for n in tamanos)):
            probar(dict(zip(agentes, combo, strict=True)))
        return mejor, 'exhaustiva'
    for _vuelta in range(2):
        for a, n in zip(agentes, tamanos, strict=True):
            for i in range(n):
                probar({**mejor, a: i})
    return mejor, 'por_agente'


def factibilidad_horaria(entorno: EntornoHorario, *, max_combinaciones: int = MAX_COMBINACIONES) -> dict[str, Any]:
    """114:RF-34, RF-44: si con las acciones del módulo la red llega a norma en cada hora, con la vara de la escalera
    frente al método de esa hora (114:RF-101). Si el método ya cumple, esa hora es factible; si no, se buscan las
    combinaciones del módulo. Lo que ninguna corrige se dice con su caso, su hora y su violación."""
    sin_accion = []
    busqueda = 'exhaustiva'
    metodo = entorno.acciones_del_metodo()
    for c in range(len(entorno.casos)):
        for h in range(HORAS):
            if entorno.medir(c, h, metodo).en_norma:
                continue
            acc, modo = _combinaciones(entorno, c, h, max_combinaciones, lambda _a, _m: True,
                                       lambda m: (not m.en_norma, _suma(m.evaluacion) if m.converge else math.inf,
                                                  m.perdidas_kw if m.converge else math.inf))
            busqueda = modo if modo != 'exhaustiva' else busqueda
            m = entorno.medir(c, h, acc)
            if not m.en_norma:
                quedan = [(k, getattr(m.evaluacion, k)) for k in ('subtension', 'sobretension', 'sobrecarga')
                          if m.converge and getattr(m.evaluacion, k) > 0] or [('no converge', 0.0)]
                sin_accion.append({'caso': entorno.casos[c], 'hora': h,
                                   'violaciones': [{'violacion': k, 'cuanto': round(float(x), 4)} for k, x in quedan]})
    motivo = ''
    if sin_accion:
        x = sin_accion[0]
        v = x['violaciones'][0]['violacion']
        motivo = (f"no sale a Colab: {len(sin_accion)} {'hora' if len(sin_accion) == 1 else 'horas'} sin ninguna "
                  f"acción del módulo {entorno.modulo} que la corrija; p. ej. a las {x['hora']} h de "
                  f"«{x['caso'].replace('_', ' ').capitalize()}», {_VIOLACION.get(v, v)}")
        horas = [y['hora'] for y in sin_accion]
        motivo += f" (horas: {', '.join(f'{h} h' for h in horas[:12])}{'…' if len(horas) > 12 else ''})"
    return {'modulo': entorno.modulo, 'factible': not sin_accion, 'sin_accion': sin_accion, 'motivo': motivo,
            'agentes': list(entorno.possible_agents),
            'acciones': {a: x.n_acciones for a, x in entorno.actuadores.items()}, 'busqueda': busqueda,
            'horas_valle': list(entorno.horas_valle), 'casos': list(entorno.casos), 'avisos': list(entorno.avisos)}


def _regla(entorno: EntornoHorario, caso: int, hora: int, acciones: Mapping[str, int]) -> tuple[bool, list[str]]:
    """La regla del método actual en una hora, sin reescribirla: la de la 073 y la 014 (``cumple``; en las horas de
    valle de los bancos, ``cumple_en_valle``) o la del perfil de la 094 (``perfil_tension.comparar``)."""
    metodo = entorno.acciones_del_metodo()
    m, a = entorno.medir(caso, hora, metodo), entorno.medir(caso, hora, acciones)
    if not a.converge:
        return False, ['no converge']
    if entorno.modulo == 'perfil':
        r = perfil_tension.comparar(entorno.perfil_de(caso, hora, metodo), entorno.perfil_de(caso, hora, acciones),
                                    limite_min=entorno.p.obras.tension_min_pu, limite_max=entorno.p.obras.tension_max_pu,
                                    perdidas_antes=m.perdidas_kw, perdidas_despues=a.perdidas_kw)
        antes, despues = r['antes'], r['despues']
        motivos = []
        if despues['bajo_limite'] > antes['bajo_limite']:
            motivos.append(f"barras bajo el límite: {antes['bajo_limite']} → {despues['bajo_limite']}")
        if despues['sobre_limite'] > antes['sobre_limite']:
            motivos.append(f"barras sobre el máximo: {antes['sobre_limite']} → {despues['sobre_limite']}")
        return not motivos, motivos
    regla = cumple_en_valle if entorno.modulo == 'bancos' and hora in entorno.horas_valle else cumple
    return regla(m.para_regla(), a.para_regla(), (), entorno.p.obras)


def puerta_horaria(entorno: EntornoHorario, elegir: Callable[[str, np.ndarray, np.ndarray], int]) -> dict[str, Any]:
    """114:RF-7, RF-44: la puerta en sombra del módulo frente al método actual, con las mismas 24 horas y casos.

    El agente acierta si en ninguna hora queda peor que el método por la regla del módulo (:data:`REGLAS`) y deja
    menos horas fuera de norma o, con las mismas, menos energía perdida; si queda igual, empate. Nada se aplica: la
    red de entrada no se toca y el resultado solo dice quién acierta."""
    metodo = jugar_horario(entorno, regla_del_metodo(entorno))
    agente = jugar_horario(entorno, elegir)
    peores = []
    for fa in agente['filas']:
        c, h = entorno.casos.index(fa['caso']), fa['hora']
        ok, motivos = _regla(entorno, c, h, fa['_acciones'])
        if not ok:
            peores.append({'caso': fa['caso'], 'hora': h, 'motivos': list(motivos)[:3]})

    def clave(r):
        return (r['resumen']['horas_fuera_de_norma'], round(r['resumen']['energia_perdida_kwh'], 6))

    if peores:
        veredicto = 'metodo'
    elif clave(agente) < clave(metodo):
        veredicto = 'agente'
    elif clave(agente) == clave(metodo):
        veredicto = 'empate'
    else:
        veredicto = 'metodo'
    return {'modulo': entorno.modulo, 'regla': REGLAS[entorno.modulo], 'veredicto': veredicto,
            'gana': veredicto == 'agente', 'en_sombra': True, 'aplicado': False, 'casos': list(entorno.casos),
            'horas_valle': list(entorno.horas_valle), 'metodo': metodo['resumen'], 'agente': agente['resumen'],
            'peor_por_hora': peores[:10], 'horas_peores': len(peores), 'avisos': list(entorno.avisos)}


def politica_de_referencia(entorno: EntornoHorario, *,
                           max_combinaciones: int = MAX_COMBINACIONES) -> Callable[[str, np.ndarray, np.ndarray], int]:
    """114:RF-62, RF-44: la mejor combinación de cada hora entre las que no quedan peor que el método por la regla del
    módulo: menos violaciones y, con las mismas, menos pérdidas. Es la referencia con que se mide un agente entrenado,
    y la que da ``tools/masac_agente.py horario`` sin entrenar."""
    elegidas: dict[tuple[int, int], dict[str, int]] = {}
    for c in range(len(entorno.casos)):
        for h in range(HORAS):
            acc, _modo = _combinaciones(entorno, c, h, max_combinaciones,
                                        lambda a, _m, c=c, h=h: _regla(entorno, c, h, a)[0],
                                        lambda m: (m.violaciones, round(m.perdidas_kw, 6)) if m.converge
                                        else (math.inf, math.inf))
            elegidas[(c, h)] = acc
    return lambda a, _o, _m: elegidas[(entorno.caso, entorno.hora)][a]

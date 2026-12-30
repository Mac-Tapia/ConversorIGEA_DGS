"""Entorno multiagente de obras del agente MASAC: alimentadores, SET y sistemas eléctricos (spec 114, T1).

Amplía el piloto de la 074, que tenía un agente por alimentador y solo bancos y ternas. El usuario pidió el 2026-11-26
agentes de alimentador, de SET y de sistema eléctrico: el alimentador pone sus obras, la SET mueve las tomas de sus
transformadores y transfiere carga entre sus alimentadores, y el sistema fija la consigna de sus fuentes y transfiere
entre SET. Es un Dec-POMDP: cada agente ve solo su parte de la red y lo que le pasa el nivel de arriba, y la recompensa
es común (114:RF-1).

Los pasos los resuelve el motor abierto o el oráculo, nunca DIgSILENT: es caro, tiene una sola licencia y solo confirma
la propuesta final (114:RF-4). Nada de aquí escribe en DIgSILENT ni en la red de entrada: cada episodio trabaja sobre
una copia.

La API es la de ``pettingzoo.ParallelEnv``. PettingZoo y gymnasium van aparte del ``.venv`` (``requirements-madrl.txt``);
sin ellos, el entorno ofrece la misma API con espacios propios, para que proponer y probar no dependan del entrenamiento
(114:RF-15).
"""
from __future__ import annotations

import copy
import json
import math
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ..aplicacion.escalera_optima import ESCALONES as ESCALONES_DE_LA_ESCALERA
from ..aplicacion.escalera_optima import PUNTOS_DE_BANCO
from ..dominio import reglas_conversor
from .digital_twin.contratos_fisicos import mover_toma, posicion_de_toma
from .digital_twin.motores_flujo import resolver_con
from .digital_twin.oraculo import S_BASE, ModeloRadial, muestra, sistema_de
from .madrl_obras import (
    CONTRATO_ACCIONES,
    CORRIGEN_ESCALONES,
    MEJORA_MINIMA_BANCO_PU,
    ORDEN_LAGRANGE,
    RUIDO_CARGA_PCT,
    RUIDO_PU,
    Accion,
    Evaluacion,
    Lagrange,
    ParametrosObras,
    Vara,
    aplicar,
    arbol_de,
    carga_por_fase,
    cargas_de_rama,
    con_automaticos,
    con_reguladores,
    escalones_de,
    evaluar_flujo,
    foto_de_obra,
    grafo_en_valle,
    kv_comun_de,
    obras_permitidas,
    retirar_obra,
    subred,
    tension_de_fases_presentes,
    vara_de,
    zonas_por_alimentador,
    zonas_por_fuente,
)

try:  # 114:RF-15: con PettingZoo, el entorno es un ParallelEnv de verdad
    from pettingzoo import ParallelEnv as _BaseParalela
except ImportError:  # pragma: no cover - depende de lo instalado
    class _BaseParalela:  # type: ignore[no-redef]
        """La misma forma que ``pettingzoo.ParallelEnv``, sin la biblioteca."""

        metadata: dict[str, Any] = {}

        @property
        def unwrapped(self):
            return self

#: 114:RF-115: la base de los entornos paralelos, pública para el entorno por años (madrl_anios); la regla de capas
#: (002:RF-5) no deja importar un nombre privado de otro módulo.
BaseParalela = _BaseParalela

try:
    from gymnasium import spaces as _gym_spaces
except ImportError:  # pragma: no cover - depende de lo instalado
    _gym_spaces = None

#: Los tres niveles de la red, de abajo arriba.
NIVELES = ('alimentador', 'set', 'sistema')
#: Lo global del estado del crítico: once rasgos de la red y los tres multiplicadores de Lagrange (114:RF-64).
TAM_GLOBAL = 11 + len(ORDEN_LAGRANGE)
#: La acción 0 de todos los agentes: no hacer nada.
NADA = 0


class EntornoAgenteError(ValueError):
    """Una red o unos parámetros con los que no se puede plantear el entorno."""


# ------------------------------------------------------------------ espacios sin gymnasium (114:RF-15)
class EspacioCaja:
    """Un vector con sus límites, como ``gymnasium.spaces.Box``."""

    def __init__(self, bajo: float, alto: float, n: int, dtype) -> None:
        self.low, self.high, self.shape, self.dtype = bajo, alto, (n,), np.dtype(dtype)
        self._rng = np.random.default_rng()

    def contains(self, x) -> bool:
        x = np.asarray(x)
        return x.shape == self.shape and x.dtype == self.dtype and bool(np.all((x >= self.low) & (x <= self.high)))

    def seed(self, semilla: int | None = None) -> None:
        self._rng = np.random.default_rng(semilla)

    def sample(self):
        if np.issubdtype(self.dtype, np.integer):
            return self._rng.integers(int(self.low), int(self.high) + 1, self.shape).astype(self.dtype)
        return self._rng.standard_normal(self.shape).astype(self.dtype)


class EspacioDiscreto:
    """Una acción entre ``n``, como ``gymnasium.spaces.Discrete``; ``sample`` respeta la máscara."""

    def __init__(self, n: int) -> None:
        self.n = n
        self._rng = np.random.default_rng()

    def contains(self, x) -> bool:
        return isinstance(x, (int, np.integer)) and 0 <= int(x) < self.n

    def seed(self, semilla: int | None = None) -> None:
        self._rng = np.random.default_rng(semilla)

    def sample(self, mask=None) -> int:
        validas = np.arange(self.n) if mask is None else np.flatnonzero(np.asarray(mask))
        return int(self._rng.choice(validas))


class EspacioDict:
    """Observación con su máscara, como ``gymnasium.spaces.Dict``."""

    def __init__(self, partes: Mapping[str, Any]) -> None:
        self.spaces = dict(partes)

    def contains(self, x) -> bool:
        return isinstance(x, Mapping) and x.keys() == self.spaces.keys() and all(
            e.contains(x[k]) for k, e in self.spaces.items())

    def seed(self, semilla: int | None = None) -> None:
        for e in self.spaces.values():
            e.seed(semilla)


def _espacio_observacion(n_obs: int, n_acciones: int):
    if _gym_spaces is not None:
        return _gym_spaces.Dict({'observation': _gym_spaces.Box(-np.inf, np.inf, (n_obs,), np.float32),
                                 'action_mask': _gym_spaces.Box(0, 1, (n_acciones,), np.int8)})
    return EspacioDict({'observation': EspacioCaja(-np.inf, np.inf, n_obs, np.float32),
                        'action_mask': EspacioCaja(0, 1, n_acciones, np.int8)})


def _espacio_accion(n_acciones: int):
    return _gym_spaces.Discrete(n_acciones) if _gym_spaces is not None else EspacioDiscreto(n_acciones)


# ------------------------------------------------------------------ evaluadores del paso (114:RF-4)
@dataclass
class MotorAbierto:
    """El flujo de la red con el motor abierto de la 083 (Z-bus y, si no converge, Newton).

    Respeta los lazos que deja una transferencia a medio hacer, que el barrido radial no ve. Sin solución, la física es
    el barrido del oráculo, y se dice: un paso sin flujo no puede dar 0 p.u. en todas las barras.
    """

    motor: str = 'auto'
    nombre: str = 'motor_abierto'

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        m = muestra(grafo)
        sol, decidio = resolver_con(sistema_de(m), m.s_carga, self.motor)
        if not sol.convergio:
            radial = ModeloRadial().predecir(grafo)
            return {**radial, 'convergio': False, 'motor': decidio, 'modelo': self.nombre}
        return {'ids': m.ids, 'v': sol.v, 'theta': sol.theta, 'perdidas_mw': sol.perdidas_pu * S_BASE,
                'convergio': True, 'motor': decidio, 'modelo': self.nombre}


@dataclass
class MotorAbiertoFases:
    """114:RF-114: el flujo por fases del motor abierto (``flujo_fases.resolver_red``, 082:RF-21), con la tensión de cada
    fase de cada barra.

    ``MotorAbierto`` resuelve el flujo equilibrado y el agente solo veía una tensión por barra: un ramal monofásico
    cargado en una fase no se veía. Con una red sin fases, o sin motor por fases instalado, ``resolver_red`` cae al Z-bus
    equilibrado y lo dice en sus avisos; aquí queda ``por_fases`` en falso para que la observación lo marque."""

    motor: str | None = None
    nombre: str = 'motor_abierto_fases'

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        salida = self._predecir(grafo)
        # 117:RF-28, RF-31 (114 T48): el contrato del motor abierto con cada resultado: el estudio que fue de verdad, el
        # motor, su versión y su estado, y el motivo cuando no fue por fases, para que el episodio lo registre y nadie
        # lea un equilibrado como por fases. ``resolver_red`` no avisaba con la red sin letras de fases y sin ramas de
        # menos de tres: el motivo se dice igual.
        from .motores_estudio.red import MOTOR_DE, version_de

        motor = MOTOR_DE.get(str(salida.get('motor') or ''), 'oraculo')
        salida.update(estudio='flujo_desequilibrado' if salida.get('por_fases') else 'flujo', motor_abierto=motor,
                      version=version_de(motor), estado='hecho' if salida.get('convergio') else 'no_converge')
        if not salida.get('por_fases'):
            salida['motivo'] = '; '.join(salida.get('avisos') or []) or (
                'la red no trae las letras de sus fases: flujo equilibrado' if muestra(grafo).fases is None
                else 'sin motor por fases: flujo equilibrado')
            salida['bloqueados'] = {'flujo_desequilibrado': salida['motivo']}
        return salida

    def _predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        from .digital_twin.flujo_fases import resolver_red

        m = muestra(grafo)
        sis = sistema_de(m)
        sol = resolver_red(sis, m.s_carga, motor=self.motor)
        # 082:RF-20: un grafo con ramas de menos de tres fases sin sus letras va equilibrado sin aviso del motor (la red
        # de Pisco del 2026-11-28 trae 1057): se dice aquí, para que nadie lea su observación como por fases.
        avisos = list(sol.avisos) + ([m.aviso_fases] if m.aviso_fases and sol.v_fases is None else [])
        if not sol.convergio:
            # 083:RF-17: antes del barrido radial, el equilibrado con Newton, como ``MotorAbierto``. ``resolver_red`` sin
            # fases solo prueba el Z-bus, y una transferencia a medio hacer que deja un lazo caía al barrido, que no ve
            # los lazos: cambiar ``MotorAbierto`` por este evaluador empeoraba la física del paso en esas redes. Si el
            # que no convergió fue el Z-bus, Newton directamente; si fue el motor por fases, el Z-bus y luego Newton.
            eq, decidio = resolver_con(sis, m.s_carga, 'newton' if sol.motor == 'zbus' else 'auto')
            if eq.convergio:
                return {'ids': m.ids, 'v': eq.v, 'theta': eq.theta, 'perdidas_mw': eq.perdidas_pu * S_BASE,
                        'convergio': True, 'motor': decidio, 'modelo': self.nombre, 'por_fases': False,
                        'avisos': avisos + [f'{sol.motor or "el flujo por fases"} no converge: flujo equilibrado '
                                            f'con {decidio}']}
            radial = ModeloRadial().predecir(grafo)
            return {**radial, 'convergio': False, 'motor': sol.motor, 'modelo': self.nombre, 'por_fases': False,
                    'avisos': avisos}
        salida = {'ids': m.ids, 'v': sol.v, 'theta': sol.theta, 'perdidas_mw': sol.perdidas_pu * S_BASE,
                  'convergio': True, 'motor': sol.motor, 'modelo': self.nombre, 'por_fases': sol.v_fases is not None,
                  'avisos': avisos}
        if sol.v_fases is not None:
            salida['v_fases'] = np.asarray(sol.v_fases)
            # La carga de la fase más cargada de cada rama: un ramal monofásico lleva en su fase tres veces la corriente
            # equilibrada, y con la de secuencia positiva el agente no veía su sobrecarga.
            salida['carga_fases'] = carga_por_fase(m, sol.i_ramas)
            # 117:RF-27: además de la peor, la carga de cada fase de cada tramo y transformador, 0 en la que no tiene.
            from .motores_estudio.red import cargas_por_fase

            inom = {str(r.get('id')): float(r.get('inom_ka') or 0.0) for r in grafo.get('ramas') or []}
            salida['carga_fases_por_rama'] = cargas_por_fase(m, sol, inom)[0]
        return salida


#: 114:RF-114: el tramo de las fases en la observación del alimentador: la tensión mínima de cada fase de su zona, el
#: mayor desequilibrio entre fases de una barra, la carga de la fase más cargada de sus ramas y si el flujo fue por
#: fases.
TAM_FASES = 6


def tension_por_fase(m, r: Mapping[str, Any]) -> dict[str, tuple[float, float, float]]:
    """114:RF-114: la tensión de cada fase de cada barra (0 en la fase que la barra no tiene, aunque el motor dé algo
    en ella: :func:`madrl_obras.tension_de_fases_presentes`), si el flujo fue por fases."""
    vf = r.get('v_fases')
    if vf is None:
        return {}
    vf = tension_de_fases_presentes(m, vf)
    return {n: (float(vf[i, 0]), float(vf[i, 1]), float(vf[i, 2])) for i, n in enumerate(m.ids) if i < len(vf)}


def _fases_reguladas(r: Mapping[str, Any], v_crudo: np.ndarray, v: np.ndarray) -> Mapping[str, Any]:
    """114:RF-98, RF-114: las tensiones de cada fase con el mismo factor que ``con_reguladores`` dio a su barra.

    El regulador solo escalaba la tensión por barra: aguas abajo, la barra subía a la consigna (0,92 → 1,0 p.u.) y la
    recompensa la veía en norma, pero el tramo de fases seguía mostrando 0,92 en las tres. Con el mismo factor la mínima
    de las fases presentes sigue siendo la tensión con que se miden las violaciones; es la aproximación del oráculo de
    la escalera (sin tomas por fase), y DIgSILENT confirma."""
    vf = r.get('v_fases')
    if vf is None or v is v_crudo:
        return r
    vf = np.asarray(vf, dtype=float)
    factor = np.ones(len(vf))
    k = min(len(vf), len(v), len(v_crudo))
    factor[:k] = np.divide(v[:k], v_crudo[:k], out=np.ones(k), where=v_crudo[:k] > 0)
    return {**r, 'v_fases': vf * factor[:, None]}


def tramo_de_fases(tension_fases: Mapping[str, tuple[float, float, float]], nodos: Iterable[str],
                   por_fases: bool, carga_fases: Mapping[str, float] | None = None,
                   ramas: Iterable[str] = (), carga_equilibrada: Mapping[str, float] | None = None) -> list[float]:
    """114:RF-114: lo que el alimentador ve de sus fases: la mínima de cada fase en su zona (1 si ninguna barra la tiene),
    el mayor desequilibrio entre las fases presentes de una barra, la carga (sobre 100 %) de la fase más cargada de sus
    ``ramas`` y si el flujo fue por fases.

    La rama sin carga por fases (un transformador, o todo el flujo si fue equilibrado) lleva la equilibrada de
    ``carga_equilibrada``: el valor sigue diciendo algo y la marca dice de dónde salió."""
    carga = 0.0
    for r in ramas:
        x = (carga_fases or {}).get(r)
        if x is None:
            x = (carga_equilibrada or {}).get(r, 0.0)
        carga = max(carga, float(x))
    return [*_tension_de_fases(tension_fases, nodos), carga / 100.0, float(por_fases)]


def _tension_de_fases(tension_fases: Mapping[str, tuple[float, float, float]], nodos: Iterable[str]) -> list[float]:
    """La mínima de cada fase de ``nodos`` y el mayor desequilibrio entre las fases presentes de una barra."""
    minimas, desequilibrio = [1.0, 1.0, 1.0], 0.0
    for n in nodos:
        t = tension_fases.get(n)
        if not t:
            continue
        presentes = [x for x in t if x > 0]
        for k, x in enumerate(t):
            if x > 0:
                minimas[k] = min(minimas[k], x)
        if len(presentes) > 1:
            desequilibrio = max(desequilibrio, max(presentes) - min(presentes))
    return [*minimas, desequilibrio]


def _por_barra(m, v: np.ndarray, th: np.ndarray) -> dict[str, tuple[float, float]]:
    """Tensión y ángulo de cada barra de un flujo, por su nombre."""
    return {n: (float(v[i]), float(th[i])) for i, n in enumerate(m.ids)}


def perdidas_estimadas(m, v: np.ndarray, th: np.ndarray) -> float:
    """Las pérdidas en MW de un flujo que no las da (el barrido o la PINN): R·|I|² en el árbol de cada fuente."""
    n = len(m.ids)
    vecinos: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for k in range(m.aristas.shape[1]):
        vecinos[m.aristas[0, k]].append((int(m.aristas[1, k]), k))
    padre, por, visto, orden = [-1] * n, [-1] * n, [False] * n, []
    for s in np.flatnonzero(m.fuente):
        pila = [int(s)]
        visto[s] = True
        while pila:
            u = pila.pop()
            orden.append(u)
            for w, k in vecinos[u]:
                if not visto[w]:
                    visto[w], padre[w], por[w] = True, u, k
                    pila.append(w)
    corriente = np.conj(m.s_carga / (np.where(v > 0, v, 1.0) * np.exp(1j * th)))
    total = 0.0
    for u in reversed(orden):
        if padre[u] >= 0:
            corriente[padre[u]] += corriente[u]
            total += float(m.z[por[u]].real) * abs(corriente[u]) ** 2
    return total * S_BASE


# ------------------------------------------------------------------ jerarquía de agentes (114:RF-1, RF-13, RF-16)
@dataclass(frozen=True)
class Agente:
    """Un agente de un nivel: sus barras, su superior y qué alimentadores tiene debajo."""

    nombre: str
    nivel: str
    codigo: str
    nodos: frozenset[str]
    superior: str | None
    alimentadores: tuple[str, ...] = ()
    #: Lo de arriba que le llega como consigna: la barra de su SET (alimentador) o las fuentes (SET y sistema).
    barras_consigna: tuple[str, ...] = ()


def _estructura_de(estructura: Any) -> dict[str, tuple[str, str]]:
    """Alimentador → (SET, sistema), venga de la ``Estructura`` de la 055 o de un diccionario."""
    if estructura is None:
        return {}
    alimentadores = getattr(estructura, 'alimentadores', None)
    if alimentadores is not None:
        return {str(c): (str(a.set_codigo), str(a.sistema or '')) for c, a in alimentadores.items()}
    return {str(c): (str(d.get('set') or ''), str(d.get('sistema') or '')) for c, d in estructura.items()}


def jerarquia(grafo: Mapping[str, Any], estructura: Any = None, *,
              unir_por_maniobras: bool = False) -> dict[str, Agente]:
    """Un agente por alimentador, uno por SET y uno por sistema eléctrico, formados desde la red (114:RF-13).

    El alimentador es lo que cuelga de su cabecera (074:RF-11). Con la estructura de la fuente (055), su SET y su
    sistema son los de ella; si la fuente no la trae, la SET son las barras entre la fuente y la cabecera unidas sin
    líneas (transformadores y acopladores de la subestación), y el sistema es la fuente que la alimenta (114:RF-16).
    Ningún tamaño está fijado: con 10, 50 o 200 alimentadores salen tantos agentes como tenga la red.
    """
    nodos = grafo.get('nodos') or {}
    zonas = zonas_por_alimentador(grafo)
    if not zonas:
        raise EntornoAgenteError('La red no tiene ninguna fuente: no hay agentes que formar.')
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    de_estructura = _estructura_de(estructura)
    en_alimentador = {n for z in zonas.values() for n in z}

    # Las barras de subestación: fuera de los alimentadores, unidas por lo que no es una línea.
    grupo = {n: n for n in nodos if n not in en_alimentador}

    def raiz(n: str) -> str:
        while grupo[n] != n:
            grupo[n] = grupo[grupo[n]]
            n = grupo[n]
        return n

    for r in ramas.values():
        a, b = r.get('desde'), r.get('hasta')
        if r.get('cerrada', True) and r.get('clase') != 'ElmLne' and a in grupo and b in grupo:
            ra, rb = raiz(a), raiz(b)
            if ra != rb:
                grupo[max(ra, rb)] = min(ra, rb)
    barras_de_set: dict[str, set[str]] = {}
    for n in grupo:
        barras_de_set.setdefault(raiz(n), set()).add(n)

    sistema_de_nodo = {n: fuente for fuente, zona in zonas_por_fuente(grafo).items() for n in zona}
    # 114:RF-163: en las redes capturadas cada barra de SET es una fuente. Con un «sistema» por fuente, el agente del
    # sistema solo tenía una SET y ninguna transferencia entre dos SET se podía ofrecer. Con ``unir_por_maniobras`` (el
    # entorno), las fuentes que une una maniobra, aunque esté abierta, son del mismo sistema; los estudios de 2 o 3
    # alimentadores (RF-60) siguen distinguiendo por fuente.
    grupo_fuente = {f: f for f in sistema_de_nodo.values()}

    def raiz_fuente(f: str) -> str:
        while grupo_fuente[f] != f:
            f = grupo_fuente[f]
        return f

    for r in ramas.values() if unir_por_maniobras else ():
        a, b = sistema_de_nodo.get(r.get('desde')), sistema_de_nodo.get(r.get('hasta'))
        if a and b and a != b and maniobra_libre(r):
            ra, rb = raiz_fuente(a), raiz_fuente(b)
            grupo_fuente[max(ra, rb)] = min(ra, rb)
    sistema_de_nodo = {n: raiz_fuente(f) for n, f in sistema_de_nodo.items()}
    alimentadores: dict[str, tuple[str, str, str, frozenset[str], str | None]] = {}
    for clave, zona in sorted(zonas.items()):
        cabecera = ramas.get(clave)
        codigo = str((cabecera or {}).get('alimentador') or clave)
        arriba = None
        if cabecera is not None:
            arriba = next((n for n in (cabecera.get('desde'), cabecera.get('hasta')) if n not in zona), None)
        grupo_set = raiz(arriba) if arriba in grupo else None
        set_codigo, sistema = de_estructura.get(codigo, ('', ''))
        if not set_codigo and grupo_set:
            declarado = next((nodos[n]['set'] for n in sorted(barras_de_set[grupo_set]) if nodos[n].get('set')), None)
            set_codigo = str(declarado or grupo_set)
        elif not set_codigo:
            set_codigo = str(clave)
        if not sistema:
            ancla = arriba if arriba is not None else zona[0]
            sistema = str(nodos.get(ancla, {}).get('sistema') or sistema_de_nodo.get(ancla, ancla))
        alimentadores[codigo] = (set_codigo, sistema, grupo_set or '', frozenset(zona), arriba)

    agentes: dict[str, Agente] = {}
    sets: dict[str, dict[str, Any]] = {}
    for codigo, (set_codigo, sistema, grupo_set, zona, arriba) in alimentadores.items():
        s = sets.setdefault(set_codigo, {'sistema': sistema, 'barras': set(), 'alimentadores': []})
        if grupo_set:
            s['barras'] |= barras_de_set.get(grupo_set, set())
        s['alimentadores'].append(codigo)
        agentes[f'alimentador:{codigo}'] = Agente(f'alimentador:{codigo}', 'alimentador', codigo, zona,
                                                  f'set:{set_codigo}', barras_consigna=(arriba,) if arriba else ())
    fuentes = sorted(n for n, d in nodos.items() if d.get('fuente'))
    sistemas: dict[str, dict[str, Any]] = {}
    for set_codigo, s in sorted(sets.items()):
        barras = set(s['barras'])
        for a in s['alimentadores']:
            barras |= agentes[f'alimentador:{a}'].nodos
        ss = sistemas.setdefault(s['sistema'], {'barras': set(), 'alimentadores': []})
        ss['barras'] |= barras
        ss['alimentadores'] += s['alimentadores']
        propias = tuple(f for f in fuentes if f in barras)
        agentes[f'set:{set_codigo}'] = Agente(f'set:{set_codigo}', 'set', set_codigo, frozenset(barras),
                                              f'sistema:{s["sistema"]}', tuple(sorted(s['alimentadores'])), propias)
    for sistema, ss in sorted(sistemas.items()):
        # El sistema es todo lo que alimentan sus fuentes, también las barras de 60 kV entre una SET y otra.
        barras = set(ss['barras'])
        suyas = {sistema_de_nodo.get(b) for b in ss['barras']}
        barras |= {n for n, f in sistema_de_nodo.items() if f in suyas}
        propias = tuple(f for f in fuentes if f in barras)
        agentes[f'sistema:{sistema}'] = Agente(f'sistema:{sistema}', 'sistema', sistema, frozenset(barras), None,
                                               tuple(sorted(ss['alimentadores'])), propias)
    return dict(sorted(agentes.items()))


# ------------------------------------------------------------------ parámetros y acciones
@dataclass(frozen=True)
class ParametrosAgente:
    """Límites, costos y huecos de acción: todo declarado, sin valor por defecto de ninguna empresa.

    Los huecos (tomas, transferencias y consignas por agente) fijan el tamaño del actor de cada nivel, no el de la red.
    """

    obras: ParametrosObras
    costo_maniobra: float
    costo_perdidas_mw: float
    factor_valle: float | None = None
    paso_consigna_pu: float | None = None
    max_tomas: int = 2
    max_transferencias: int = 2
    max_consignas: int = 1
    #: Lo que cuesta, en presupuestos, repetir una acción que el operador deshizo (114:RF-10).
    castigo_deshecha: float = 1.0
    #: Lo que cuesta cada paso en presupuestos: el tiempo también cuenta (114:RF-10).
    costo_paso: float = 0.0


def parametros_de(datos: Mapping[str, Any]) -> ParametrosAgente:
    """114:RF-24: los parámetros guardados en un fichero (``dataclasses.asdict``), los mismos con que propone la web.

    Colab entrena con los que fijó el modo sombra del proyecto, y la puerta los vuelve a leer: una política entrenada
    con otros límites no se compara con la misma vara.
    """
    return ParametrosAgente(**{**dict(datos), 'obras': ParametrosObras(**dict(datos['obras']))})


#: 114:RF-96: el tramo de los cambios de perfil en la observación de la SET: cuántos hubo (acotado) y el mayor.
TAM_CAMBIOS = 2


def tamanos_de_observacion(p: ParametrosAgente, demanda: Any = None, cambios: bool = False,
                           fases: bool = False) -> dict[str, int]:
    """El tamaño de la observación de cada nivel; ``demanda`` (con su ``tam``) añade su tramo al alimentador (114:RF-47),
    ``cambios``, el de las transferencias no declaradas, a la SET (114:RF-96), y ``fases``, el de las fases, al
    alimentador (114:RF-114).

    Sale de los parámetros, sin armar el entorno: así se sabe, antes de medir la red, si una política guardada se
    entrenó viendo el pronóstico o sin él.
    """
    extra = int(getattr(demanda, 'tam', 0) or 0) if demanda is not None else 0
    extra += TAM_FASES if fases else 0
    # 114:RF-39: por cada hueco del alimentador, su señal, si ya se hizo y su costo; con su costo acumulado.
    return {'alimentador': 12 + 3 * huecos_de_obra(p) + extra,
            'set': 11 + 2 * p.max_tomas + 3 * p.max_transferencias + (TAM_CAMBIOS if cambios else 0),
            'sistema': 11 + p.max_consignas + 3 * p.max_transferencias}


def dimensiones_de(p: ParametrosAgente, demanda: Any = None, cambios: bool = False,
                   fases: bool = False) -> dict[str, tuple[int, int]]:
    """Observación y acciones de cada nivel, lo que fija el tamaño de su actor (114:RF-13, RF-47, RF-96, RF-114)."""
    tam, niveles = tamanos_de_observacion(p, demanda, cambios, fases), acciones_por_nivel(p)
    return {n: (tam[n], niveles[n]) for n in NIVELES}


#: 114:RF-98: los escalones de la escalera que son obra del alimentador, en su orden, con sus huecos. La transferencia
#: es de la SET y del sistema (RF-17) y el cambio de nivel no se modela en el grafo (``madrl_obras.MOTIVO_NIVEL``).
ESCALONES_DEL_ALIMENTADOR = ('bancos', 'seccion', 'terna', 'regulador')


def huecos_por_escalon(p: ParametrosAgente) -> dict[str, int]:
    """114:RF-98: los huecos de cada escalón del alimentador: los bancos, en las ``PUNTOS_DE_BANCO`` barras de la
    escalera (042:RF-128); sección, terna y regulador, ``candidatos`` cada uno."""
    k = p.obras.candidatos
    huecos = {'bancos': PUNTOS_DE_BANCO, 'seccion': k, 'terna': k, 'regulador': k}
    # Un escalón que los parámetros no ofrecen (el estudio de transferencias, RF-59) no tiene huecos.
    return {e: (n if e in p.obras.escalones else 0) for e, n in huecos.items()}


def huecos_de_obra(p: ParametrosAgente) -> int:
    return sum(huecos_por_escalon(p).values())


def acciones_por_nivel(p: ParametrosAgente) -> dict[str, int]:
    """Cuántas acciones tiene el actor de cada nivel, contando «no hacer nada»."""
    # 114:RF-98: «nada», «la escalera» y los huecos de cada escalón (hasta el 2026-12-06: bancos, ternas y bancos
    # automáticos, ``candidatos`` de cada uno).
    return {'alimentador': 2 + huecos_de_obra(p), 'set': 1 + 2 * p.max_tomas + p.max_transferencias,
            'sistema': 1 + 2 * p.max_consignas + p.max_transferencias}


#: 114:RF-135: la huella de la disposición de huecos y observación del contrato ``escalera-v1``. Si un cambio del código
#: mueve un hueco, cambia el número de acciones o el tamaño de una observación, ``huella_disposicion()`` deja de dar este
#: valor y la prueba permanente lo dice: hay que subir ``CONTRATO_ACCIONES`` y fijar aquí la huella nueva.
HUELLA_DISPOSICION_ESCALERA_V1 = '20ce6477f41281d68ee4fa690f0abeaafe82b6cf93aed27c19729f15507121a6'


def _parametros_de_muestra(candidatos: int, escalones: tuple[str, ...], tomas: int, transferencias: int,
                           consignas: int) -> ParametrosAgente:
    """Unos parámetros sin ninguna empresa: solo fijan cuántos huecos hay; los límites y costos no cambian la forma."""
    obras = ParametrosObras(tension_min_pu=0.9, tension_max_pu=1.1, cargabilidad_max_pct=100.0, banco_mvar=0.3,
                            costo_banco=1.0, candidatos=candidatos, escalones=escalones)
    return ParametrosAgente(obras=obras, costo_maniobra=0.0, costo_perdidas_mw=0.0, max_tomas=tomas,
                            max_transferencias=transferencias, max_consignas=consignas)


def huella_disposicion() -> str:
    """114:RF-135: la huella de la disposición de huecos y observación que este código da a los agentes de obras.

    Sale de la forma, no de una etiqueta escrita a mano: las acciones y observaciones de cada nivel en una rejilla fija
    de parámetros (candidatos, escalones, tomas, transferencias y consignas; con y sin pronóstico, cambios de perfil y
    fases), el orden de los escalones del alimentador, los puntos de banco y el tamaño del estado del crítico.

    Caso real (2026-12-06): el candidato MASAC de Colab de la revisión del 29-11 tenía 8 acciones de alimentador
    (``2 + 2·candidatos``); el código del examen daba 11 a los mismos parámetros (los huecos de la escalera) y la etiqueta
    del contrato no existía o no cambió. La puerta midió la política con otra disposición y la rechazó como si fallara en
    la red («otros huecos de acción que los de esta red»).
    """
    import hashlib

    class _Pronostico:                                    # solo su ``tam`` entra en la observación (114:RF-47)
        tam = 3

    filas = []
    for k in (1, 2, 3):
        for escalones in (tuple(ESCALONES_DE_LA_ESCALERA), ('bancos', 'seccion', 'terna'), ('transferencia',)):
            for tomas, transferencias, consignas in ((1, 1, 1), (2, 2, 1), (3, 2, 2)):
                p = _parametros_de_muestra(k, escalones, tomas, transferencias, consignas)
                for demanda in (None, _Pronostico()):
                    for cambios in (False, True):
                        for fases in (False, True):
                            dims = dimensiones_de(p, demanda, cambios, fases)
                            filas.append([k, list(escalones), tomas, transferencias, consignas, demanda is not None,
                                          cambios, fases, {n: list(d) for n, d in dims.items()},
                                          huecos_por_escalon(p),
                                          TAM_GLOBAL + 2 * sum(d[0] for d in dims.values())])
    forma = {'contrato': CONTRATO_ACCIONES, 'escalones_alimentador': list(ESCALONES_DEL_ALIMENTADOR),
             'puntos_de_banco': PUNTOS_DE_BANCO, 'niveles': list(NIVELES), 'filas': filas}
    return hashlib.sha256(json.dumps(forma, sort_keys=True, ensure_ascii=True).encode('utf-8')).hexdigest()


def motivo_de_disposicion(manifiesto: Mapping[str, Any] | None, p: ParametrosAgente,
                          quien: str = 'La política') -> str | None:
    """114:RF-136: por qué una política MASAC no se puede medir con este código, o ``None`` si su disposición es la de hoy.

    Se mira antes de medir nada: (1) la huella de su disposición, si la trae (las entrenadas desde el 2026-12-09);
    (2) siempre, las acciones de cada nivel que guardó frente a las que este código da a sus mismos parámetros. Las
    acciones solo dependen de los parámetros (no del pronóstico ni de las fases), así que una diferencia es de código, no
    de la red: el candidato del 29-11 (8 acciones de alimentador frente a 11) se rechazaba diciendo que la red era otra.
    """
    m = dict(manifiesto or {})
    suya, hoy = m.get('disposicion'), huella_disposicion()
    revision = str(m.get('revision') or '')
    de_cuando = f' (la de la revisión {revision[:8]})' if revision else ''
    if suya and suya != hoy:
        return (f'{quien} se entrenó con otra disposición de huecos y observación{de_cuando}, huella {str(suya)[:12]}, y '
                f'este código usa la {hoy[:12]}: no se mide; vuelva a entrenarla con la revisión de hoy.')
    dims = m.get('dims') or {}
    esperadas = acciones_por_nivel(p)
    distintas = {n: (int(d[1]), esperadas[n]) for n, d in dims.items()
                 if n in esperadas and isinstance(d, (list, tuple)) and len(d) == 2 and int(d[1]) != esperadas[n]}
    if distintas:
        detalle = ', '.join(f'{n} {a} frente a {b}' for n, (a, b) in sorted(distintas.items()))
        return (f'{quien} se entrenó con otra disposición de acciones{de_cuando} ({detalle}, con sus mismos '
                'parámetros): no es la red, es el código del entrenamiento; no se mide y se vuelve a entrenar con la '
                'revisión de hoy.')
    return None


def _protegido(elemento: Mapping[str, Any] | None) -> bool:
    return bool(elemento and elemento.get('operador'))


def maniobra_libre(r: Mapping[str, Any], sin_uso: set[str] | None = None) -> bool:
    """114:RF-111, RF-129: si la regla del registro admite la rama como maniobra; si la admite sin saber su uso (el grafo
    no trae ``uso`` ni ``aUsage``), su id queda en ``sin_uso`` para decirlo. Hasta el 2026-12-07 los tres llamadores se
    quedaban con el sí y tiraban el «no consta» que pide la propia RF-111."""
    ok, motivo = reglas_conversor.maniobra_admitida(r)
    if ok and motivo and sin_uso is not None:
        sin_uso.add(str(r.get('id')))
    return ok


def transferencias_de(grafo: Mapping[str, Any], agentes: Mapping[str, Agente], entre: Iterable[str],
                      protegidos: set[str], sin_uso: set[str] | None = None) -> list[Accion]:
    """Las transferencias posibles entre unos alimentadores, solo en maniobras (114:RF-17).

    Cerrar la maniobra abierta entre dos alimentadores y abrir la primera maniobra cerrada del que cede, subiendo desde
    la maniobra hacia su cabecera: lo que queda debajo pasa al otro y la red sigue radial. Sin esa segunda maniobra no se
    ofrece, porque cerrar solo haría un lazo (memoria del operador: las transferencias, solo en interruptor o seccionador).
    ``sin_uso`` recoge las maniobras ofrecidas cuyo uso no consta en el grafo (114:RF-129).
    """
    entre = set(entre)
    de_nodo = {n: a for a in entre for n in agentes[f'alimentador:{a}'].nodos}
    ramas = grafo.get('ramas') or []
    vecinos: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for r in ramas:
        if r.get('cerrada', True):
            vecinos.setdefault(r['desde'], []).append((r['hasta'], r))
            vecinos.setdefault(r['hasta'], []).append((r['desde'], r))
    cabeceras = {a: agentes[f'alimentador:{a}'].barras_consigna for a in entre}

    def maniobra_hacia_cabecera(desde: str, alimentador: str) -> str | None:
        # El camino de la barra a la cabecera dentro del alimentador; la primera maniobra cerrada que no sea la cabecera.
        zona = agentes[f'alimentador:{alimentador}'].nodos
        arriba = set(cabeceras[alimentador])
        padre: dict[str, tuple[str, Mapping[str, Any]] | None] = {desde: None}
        pila, meta = [desde], None
        while pila and meta is None:
            u = pila.pop()
            for w, r in vecinos.get(u, []):
                if w in padre or (w not in zona and w not in arriba):
                    continue
                padre[w] = (u, r)
                if w in arriba:
                    meta = w
                    break
                pila.append(w)
        if meta is None:
            return None
        camino, n = [], meta
        while padre[n] is not None:
            u, r = padre[n]
            camino.append(r)
            n = u
        for r in reversed(camino[1:]):           # camino[0] es la cabecera, junto a la barra de la SET
            if (maniobra_libre(r) and str(r['id']) not in protegidos                       # 114:RF-111
                    and not _protegido(r)):
                return str(r['id'])
        return None

    por_id = {str(r.get('id')): r for r in ramas}
    salida: list[Accion] = []
    for r in sorted(ramas, key=lambda r: str(r.get('id'))):
        if (r.get('cerrada', True) or not maniobra_libre(r)                                # 114:RF-111
                or str(r['id']) in protegidos or _protegido(r)):
            continue
        a, b = de_nodo.get(r.get('desde')), de_nodo.get(r.get('hasta'))
        if not a or not b or a == b:
            continue
        for cede, extremo in ((b, r['hasta']), (a, r['desde'])):
            abrir = maniobra_hacia_cabecera(extremo, cede)
            if abrir:
                salida.append(Accion('transferencia', f'{r["id"]}|{abrir}', 0.0))
                for ident in (str(r['id']), abrir):                                       # 114:RF-129
                    maniobra_libre(por_id[ident], sin_uso)
    return salida


def tomas_de(grafo: Mapping[str, Any], barras: set[str], protegidos: set[str]) -> list[str]:
    """Los transformadores de la SET cuya toma declara paso y límites; sin ellos no se ofrecen (114:RF-18)."""
    salida = []
    for r in sorted(grafo.get('ramas') or [], key=lambda r: str(r.get('id'))):
        toma = r.get('toma') or {}
        if not str(r.get('clase') or '').startswith('ElmTr') or not r.get('cerrada', True):
            continue
        if r.get('desde') not in barras and r.get('hasta') not in barras:
            continue
        if str(r['id']) in protegidos or _protegido(r):
            continue
        if toma.get('paso_pct') and toma.get('minimo') is not None and toma.get('maximo') is not None:
            salida.append(str(r['id']))
    return salida


@dataclass
class EstadoRed:
    """Lo que dio el flujo en máxima y en valle tras las acciones hechas."""

    maxima: Evaluacion
    valle: Evaluacion | None
    por_agente: dict[str, Evaluacion]
    por_agente_valle: dict[str, Evaluacion]
    tension: dict[str, float]
    carga_rama: dict[str, float]
    perdidas_mw: float
    motor: str
    tension_valle: dict[str, float] = field(default_factory=dict)
    #: 114:RF-114: la tensión de cada fase de cada barra en máxima, con el flujo por fases; vacía si fue equilibrado.
    tension_fases: dict[str, tuple[float, float, float]] = field(default_factory=dict)
    #: 114:RF-114: la carga (%) de la fase más cargada de cada rama en máxima, con el flujo por fases; vacía si no.
    carga_fases: dict[str, float] = field(default_factory=dict)

    @property
    def en_norma(self) -> bool:
        return self.maxima.en_norma and (self.valle is None or self.valle.en_norma)

    def en_norma_agente(self, nombre: str) -> bool:
        return self.por_agente[nombre].en_norma and (not self.por_agente_valle or self.por_agente_valle[nombre].en_norma)


def _relativo(ahora: float, inicio: float, tope: float | None = None) -> float:
    """Una violación frente a la de partida; sin ella al empezar, 1 si ahora la hay."""
    if not inicio:
        return float(ahora > 0)
    return min(ahora / inicio, tope) if tope is not None else ahora / inicio


#: Las obras de un alimentador, que suman en el costo de obras; lo demás son maniobras (114:RF-98).
OBRAS_DE_ALIMENTADOR = frozenset({'banco', 'seccion', 'terna', 'regulador'})


# ------------------------------------------------------------------ el entorno
class EntornoAgente(_BaseParalela):
    """El ``ParallelEnv`` de obras: agentes en tres niveles, pasos simultáneos y recompensa común (114:RF-1, RF-4).

    ``evaluador`` es lo que resuelve cada paso: el motor abierto (por defecto), el barrido del oráculo o un
    ``OraculoPINN`` ya entrenado; cualquiera con ``predecir(grafo)``. ``protegidos`` son elementos que el operador
    cambió: no se ofrecen (aclaración de 114:RF-9). ``deshechas`` son acciones que el operador ya deshizo: se pueden
    elegir, pero cuestan caro (114:RF-10). ``demanda`` es el pronóstico por año y el crecimiento de los fijos de cada
    alimentador (``coordinacion_agentes.ContextoDemanda``): con él, el alimentador lo ve en su observación (114:RF-47).
    ``por_subred`` mide los pasos en que solo actúan alimentadores con el flujo de su subred y la red entera al terminar
    el episodio (114:RF-41); es para entrenar: la sombra y las puertas miden siempre la red entera. ``cambios_perfil``
    son las transferencias no declaradas de cada SET (``masac_escenarios.cambios_por_set``): su agente las ve (RF-96).
    """

    #: 114:RF-103: el nombre lleva el contrato de acciones; el de ``v0`` tenía el banco automático.
    metadata = {'name': 'convertersmartgrid_obras_v1', 'render_modes': [], 'acciones': CONTRATO_ACCIONES}

    def __init__(self, grafo: Mapping[str, Any], p: ParametrosAgente, *, estructura: Any = None, evaluador: Any = None,
                 protegidos: Iterable[str] = (), deshechas: Iterable[tuple[str, str, str]] = (),
                 escenario: Callable[[dict[str, Any], np.random.Generator], dict[str, Any]] | None = None,
                 demanda: Any = None, por_subred: bool = False,
                 cambios_perfil: Mapping[str, Iterable[Mapping[str, Any]]] | None = None,
                 modos: Mapping[str, str] | None = None, fases: bool | None = None) -> None:
        self.original, self.p = con_automaticos(grafo), p                # 114:RF-161
        #: 114:RF-114: el tramo de las fases en la observación del alimentador; por defecto, con el evaluador por fases.
        self.fases = isinstance(evaluador, MotorAbiertoFases) if fases is None else bool(fases)
        #: 114:RF-109: el modo de trabajo de cada alimentador (por su código); sin decirlo, desde cero. En la
        #: recalibración y en el bloque con obras el conversor no hace obras, y el agente tampoco.
        self.modos = {str(k): str(v) for k, v in (modos or {}).items()}
        for modo in self.modos.values():
            reglas_conversor.obras_admitidas(modo)
        self.cambios = None if cambios_perfil is None else {str(k): list(v) for k, v in cambios_perfil.items()}
        self.por_subred = bool(por_subred)
        #: Cuántos flujos de subred se resolvieron en los pasos, antes y después de cada obra (114:RF-41).
        self.flujos_subred = 0
        self._flujo: dict[str, Any] = {}
        self.demanda = demanda
        self.evaluador = evaluador if evaluador is not None else MotorAbierto()
        self.protegidos = {str(x) for x in protegidos}
        self.deshechas = {tuple(x) for x in deshechas}
        self.escenario = escenario
        self.estructura = jerarquia(grafo, estructura, unir_por_maniobras=True)  # 114:RF-163
        # 114:RF-128: una clave que no es ningún alimentador de la red es un error, como en MAPPO-GAT
        # (``madrl_obras.modos_por_zona``): tirarla en silencio dejaba proponer obras en lo que se quiso prohibir.
        sobran = sorted(k for k in self.modos if f'alimentador:{k}' not in self.estructura)
        if sobran:
            raise EntornoAgenteError(f"Modo de trabajo de {', '.join(sobran)}, que no es ningún alimentador "
                                     'de esta red.')
        self.possible_agents = list(self.estructura)
        self.agents: list[str] = []
        self.niveles = acciones_por_nivel(p)
        self.lagrange = Lagrange()
        self._obs_tam = tamanos_de_observacion(p, demanda, self.cambios is not None, self.fases)
        self._espacios_obs = {a: _espacio_observacion(self._obs_tam[ag.nivel], self.niveles[ag.nivel])
                              for a, ag in self.estructura.items()}
        self._espacios_acc = {a: _espacio_accion(self.niveles[ag.nivel]) for a, ag in self.estructura.items()}
        self._rng = np.random.default_rng()
        self.grafo: dict[str, Any] = {}
        # 114:RF-36: un agente de SET o de sistema sin ninguna acción posible en esta red no se crea. En la red real del
        # 2026-12-01 eran 18 de 39 (tomas sin paso ni rango, ninguna maniobra abierta, consigna sin paso): solo llenaban
        # la memoria de transiciones sin elección.
        self.costo_de: dict[str, float] = {a: 0.0 for a in self.estructura}
        self._preparar_red(copy.deepcopy(dict(self.original)))
        self.sin_acciones = [a for a, ag in self.estructura.items()
                             if ag.nivel != 'alimentador' and all(x is None for x in self.huecos[a][1:])]
        self.possible_agents = [a for a in self.estructura if a not in self.sin_acciones]

    # --- API de PettingZoo
    def observation_space(self, agent: str):
        return self._espacios_obs[agent]

    def action_space(self, agent: str):
        return self._espacios_acc[agent]

    def dimensiones(self) -> dict[str, tuple[int, int]]:
        """Observación y acciones de cada nivel: lo que fija el tamaño de su actor, no el de la red (114:RF-13)."""
        return {n: (self._obs_tam[n], self.niveles[n]) for n in NIVELES}

    @property
    def tam_estado(self) -> int:
        """Tamaño del estado global del crítico central: no depende del número de agentes (114:RF-2, RF-13)."""
        return TAM_GLOBAL + 2 * sum(self._obs_tam.values())

    def reset(self, seed: int | None = None, options: Mapping[str, Any] | None = None):
        if seed is not None:
            self._rng = np.random.default_rng(seed)
            for e in (*self._espacios_obs.values(), *self._espacios_acc.values()):
                e.seed(seed)
        grafo = copy.deepcopy(dict(self.original))
        if self.escenario is not None:
            grafo = self.escenario(grafo, self._rng)
        self.agents = list(self.possible_agents)
        self.pasos = 0
        self.quietos = False                                       # 114:RF-176: nadie actuó en el paso anterior
        self.costo_obras = 0.0
        self.costo_maniobras = 0.0
        self.bancos_agregados: dict[str, float] = {}
        #: 114:RF-100: los módulos de banco por barra de cada alimentador, el tope que mostró el valle y si la mejora
        #: de la barra peor ya cerró sus bancos.
        self.modulos: dict[str, dict[str, int]] = {a: {} for a in self.estructura}
        self.tope_valle: dict[str, int] = {}
        self.bancos_cerrados: dict[str, bool] = dict.fromkeys(self.estructura, False)
        self.costo_de = {a: 0.0 for a in self.estructura}
        self.hechas: dict[str, set[int]] = {a: set() for a in self.estructura}
        self.historial: list[dict[str, Any]] = []
        self._preparar_red(grafo)
        self.estado = self._medir()
        self.inicial = self.estado
        return self._observar(), {a: {'nivel': self.estructura[a].nivel} for a in self.agents}

    def _preparar_red(self, grafo: dict[str, Any]) -> None:
        self.grafo = grafo
        self._rama = {str(r.get('id')): r for r in self.grafo.get('ramas') or []}
        self._ramas_de = {a: [i for i, r in self._rama.items() if r.get('desde') in ag.nodos]
                          for a, ag in self.estructura.items() if ag.nivel == 'alimentador'}
        self._dueno = {n: ag.codigo for ag in self.estructura.values() if ag.nivel == 'alimentador' for n in ag.nodos}
        #: 114:RF-129: las maniobras que se ofrecen sin saber si son interruptor o seccionador (el grafo no trae su uso).
        self.maniobras_sin_uso: set[str] = set()
        self._preparar_acciones()

    def state(self) -> np.ndarray:
        """El estado global para el crítico central: lo global y la media y el máximo de cada nivel (114:RF-2)."""
        obs = self._observar()
        partes = [self._global()]
        for nivel in NIVELES:
            filas = [obs[a]['observation'] for a in self.possible_agents if self.estructura[a].nivel == nivel]
            tam = self._obs_tam[nivel]
            pila = np.stack(filas) if filas else np.zeros((1, tam), dtype=np.float32)
            partes += [pila.mean(0), pila.max(0)]
        return np.concatenate(partes).astype(np.float32)

    def step(self, actions: Mapping[str, int]):
        invalidas: dict[str, int] = {}
        mascaras = {a: self.mascara(a) for a in self.agents}
        gasto_obras = gasto_maniobras = castigo = 0.0
        costo_antes = dict(self.costo_de)
        castigo_de: dict[str, float] = {}
        elegidas: dict[str, Accion] = {}
        fotos: dict[str, dict[str, Any]] = {}
        transferidas: dict[str, Accion] = {}
        # 114:RF-41: el flujo de cada subred antes de su primera obra del paso; con una toma, una consigna o una
        # transferencia el paso se mide en la red entera, porque mueve a todos los alimentadores de su SET o su sistema.
        antes: dict[str, dict[str, Any]] = {}
        solo_alimentadores = self.por_subred and bool(self._flujo)
        # Primero las del sistema, luego las SET y luego los alimentadores: la consigna baja antes de las obras.
        orden = sorted(actions, key=lambda a: -NIVELES.index(self.estructura[a].nivel) if a in self.estructura else 0)
        for agente in orden:
            if agente not in mascaras:
                continue
            indice = int(actions[agente])
            if indice == NADA:
                continue
            if not (0 <= indice < len(mascaras[agente])) or not mascaras[agente][indice]:
                invalidas[agente] = indice                      # 114:RF-20: se toma como «no hacer nada»
                continue
            accion = self._resolver(agente, indice)
            if accion is None:
                continue
            if accion.tipo == 'transferencia' and not self._transferencia_libre(accion):
                invalidas[agente] = indice      # la SET y el sistema eligieron en el mismo paso la misma maniobra
                continue
            if accion.tipo not in OBRAS_DE_ALIMENTADOR:
                solo_alimentadores = False
            elif solo_alimentadores and agente not in antes:
                antes[agente] = self._flujo_subred(agente)
            if accion.tipo in OBRAS_DE_ALIMENTADOR and accion.tipo != 'banco':
                fotos[agente] = foto_de_obra(self.grafo, accion)
            elif accion.tipo == 'transferencia':
                transferidas[agente] = accion
            self._aplicar(accion, agente)
            self.hechas[agente].add(indice)
            elegidas[agente] = accion
            self.costo_de[agente] += accion.costo
            if accion.tipo in OBRAS_DE_ALIMENTADOR:
                gasto_obras += accion.costo
            else:
                gasto_maniobras += accion.costo
            if (agente, accion.tipo, accion.elemento) in self.deshechas:
                castigo += self.p.castigo_deshecha * self.presupuesto
                castigo_de[agente] = self.p.castigo_deshecha * self.presupuesto
        self.pasos += 1
        hizo_algo = bool(elegidas)
        self.quietos = not hizo_algo
        por_subred = solo_alimentadores and bool(antes)
        previo = self.estado
        if por_subred:
            self.estado = self._combinar(antes, {a: self._flujo_subred(a) for a in antes})
        elif hizo_algo:
            self.estado = self._medir()
        quitados = (self._revisar_bancos(previo, elegidas) + self._revisar_obras(previo, fotos)
                    + self._revisar_transferencias(previo, transferidas))
        for agente in quitados:
            if agente in transferidas:
                gasto_maniobras -= elegidas[agente].costo
            else:
                gasto_obras -= elegidas[agente].costo
            self.costo_de[agente] -= elegidas[agente].costo
        if quitados:
            self.estado = self._medir()
        self.costo_obras += gasto_obras
        self.costo_maniobras += gasto_maniobras
        # 114:RF-169: que nadie actúe en un paso solo termina si ya nadie puede: con dos alimentadores en problema, el azar
        # elegía «nada» en los dos a la vez y el episodio acababa en el segundo paso, sin probar las obras que faltaban.
        rendido = not hizo_algo and not any(self.mascara(a)[1:].any() for a in self.agents)
        terminado = self.estado.en_norma or rendido
        truncado = not terminado and self.pasos >= self.limite_pasos
        if self.por_subred and (terminado or truncado):
            # 114:RF-41: el sistema entero solo al terminar; lo que diga él es lo que cuenta.
            self.estado = self._medir()
            terminado = self.estado.en_norma or rendido
            truncado = not terminado and self.pasos >= self.limite_pasos
        componentes = {'obras': -gasto_obras / self.escala, 'maniobras': -gasto_maniobras / self.escala,
                       'tiempo': -self.p.costo_paso, 'deshechas': -castigo, 'digsilent': 0.0,
                       'norma': 0.0, 'perdidas': 0.0}
        norma_de: dict[str, float] = {}
        if terminado or truncado:
            componentes['norma'] = -self.penalidad_final()
            norma_de = self.penalidad_por_zona()
            # 074:RF-27: los multiplicadores suben mientras se incumple y bajan al cumplir, al terminar cada episodio.
            self.lagrange.actualizar(self._relativa())
            componentes['perdidas'] = (self.inicial.perdidas_mw - self.estado.perdidas_mw) * self.p.costo_perdidas_mw / self.escala
        recompensa = float(sum(componentes.values()))
        # 114:RF-173: lo que pone cada agente, para aprender; el objetivo y el retorno siguen siendo los del equipo.
        propias = {a: componentes['tiempo'] + componentes['perdidas'] - castigo_de.get(a, 0.0) - norma_de.get(a, 0.0)
                   - (self.costo_de[a] - costo_antes[a]) / self.escala for a in self.agents}
        self.historial.append({'paso': self.pasos,
                               'acciones': {a: (x.tipo, x.elemento) for a, x in elegidas.items() if a not in quitados},
                               'retiradas': {a: (elegidas[a].tipo, elegidas[a].elemento) for a in quitados},
                               'recompensa': recompensa, 'componentes': componentes})
        vivos = list(self.agents)
        obs = self._observar()
        info = {a: {'nivel': self.estructura[a].nivel, 'recompensa': componentes, 'en_norma': self.estado.en_norma,
                    'motor': self.estado.motor, 'propia': propias[a], **({'accion_invalida': invalidas[a]} if a in invalidas else {})}
                for a in vivos}
        if terminado or truncado:
            self.agents = []
        return (obs, dict.fromkeys(vivos, recompensa), dict.fromkeys(vivos, terminado), dict.fromkeys(vivos, truncado), info)

    def render(self) -> None:
        return None

    def close(self) -> None:
        return None

    def _revisar_obras(self, previo: EstadoRed, fotos: Mapping[str, Mapping[str, Any]]) -> list[str]:
        """114:RF-162: la sección, la terna o el regulador que crea una sobretensión en su alimentador, en máxima o en
        valle, se retira como la variante que no pasa la vara de la escalera: queda probada y abre el escalón siguiente."""
        quitados = []
        for agente, foto in fotos.items():
            crea = any(d.get(agente) and a.get(agente) and d[agente].sobretension > a[agente].sobretension + RUIDO_PU
                       for d, a in ((self.estado.por_agente, previo.por_agente),
                                    (self.estado.por_agente_valle, previo.por_agente_valle)))
            if crea:
                retirar_obra(self.grafo, foto)
                quitados.append(agente)
        return quitados

    def _revisar_transferencias(self, previo: EstadoRed, transferidas: Mapping[str, Accion]) -> list[str]:
        """114:RF-162: la transferencia que saca de norma a un alimentador que la cumplía se deshace: pasa el problema al
        vecino. En una red real el que recibía necesitó luego cinco obras que nadie había pedido.

        114:RF-174: también la que empeora a uno que ya no cumplía: uno con baja tensión y sin sobrecarga recibió la cola
        de su vecino, sus tramos quedaron 364 puntos por encima de su límite y ya no tenía obra que lo arreglara."""
        def empeora(a: str) -> bool:
            if self.estado.en_norma_agente(a):
                return False
            return previo.en_norma_agente(a) or any(
                getattr(d[a], k) > getattr(p[a], k) + ruido
                for d, p in ((self.estado.por_agente, previo.por_agente),
                             (self.estado.por_agente_valle, previo.por_agente_valle)) if d.get(a) and p.get(a)
                for k, ruido in (('subtension', RUIDO_PU), ('sobretension', RUIDO_PU), ('sobrecarga', RUIDO_CARGA_PCT)))

        quitados = []
        for agente, x in transferidas.items():
            if any(empeora(f'alimentador:{a}') for a in self._alimentadores_de(x)):
                cerrar, abrir = x.elemento.split('|')
                self._rama[cerrar]['cerrada'], self._rama[abrir]['cerrada'] = False, True
                quitados.append(agente)
        return quitados

    def _revisar_bancos(self, previo: EstadoRed, elegidas: Mapping[str, Accion]) -> list[str]:
        """114:RF-100: un módulo más de banco se queda solo si el valle lo admite (nada peor que al empezar, 073:RF-19)
        y si mejora la barra peor del alimentador en máxima (098:RF-41), como ``modulos_en_valle`` y
        ``modulos_por_mejora`` de la escalera. Si no, se quita: el valle fija el tope de esa barra y la mejora cierra
        los bancos del alimentador. Devuelve los agentes cuyo módulo se quitó."""
        quitados = []
        for agente, x in elegidas.items():
            if x.tipo != 'banco':
                continue
            zv, zv0 = self.estado.por_agente_valle.get(agente), previo.por_agente_valle.get(agente)
            sobra_valle = bool(zv and zv0 and zv.sobretension > zv0.sobretension + RUIDO_PU)
            sin_mejora = (self.estado.por_agente[agente].vm_min
                          <= previo.por_agente[agente].vm_min + MEJORA_MINIMA_BANCO_PU)
            if not (sobra_valle or sin_mejora):
                continue
            if sobra_valle:
                self.tope_valle[x.elemento] = self.modulos[agente][x.elemento] - 1
            self.bancos_cerrados[agente] = True
            nodo = self.grafo['nodos'][x.elemento]
            nodo['q_mvar'] = float(nodo.get('q_mvar') or 0.0) + float(x.q_mvar or 0.0)
            self.bancos_agregados[x.elemento] -= float(x.q_mvar or 0.0)
            self.modulos[agente][x.elemento] -= 1
            if not self.modulos[agente][x.elemento]:
                del self.modulos[agente][x.elemento]
                self.hechas[agente].discard(self.huecos[agente].index(x))
            quitados.append(agente)
        return quitados

    def tope(self, barra: str) -> int:
        """114:RF-100: los módulos que admite la barra (``escalera.modulos_max`` o lo que mostró el valle)."""
        return min(self.p.obras.max_bancos, self.tope_valle.get(barra, self.p.obras.max_bancos))

    # --- acciones
    def _preparar_acciones(self) -> None:
        """Los huecos de acción de cada agente sobre la red de este episodio; ``None`` es un hueco vacío."""
        p = self.p
        evaluado, *flujo = self._flujo_regulado(self.grafo)                      # 074:RF-19, 114:RF-161
        flujo = tuple(flujo)
        # 114:RF-101: la vara de la escalera frente a la red de partida de este episodio, en máxima y en valle.
        # 114:RF-114: con el evaluador por fases, la vara se mide con la misma carga de la fase más cargada.
        self.vara: dict[str, Vara] = {'maxima': vara_de(*flujo, p.obras, 'maxima', evaluado.get('carga_fases'))}
        if p.factor_valle is not None:
            gv = grafo_en_valle(self.grafo, p.factor_valle, {})
            rv, *flujo_v = self._flujo_regulado(gv)
            self.vara['valle'] = vara_de(*flujo_v, p.obras, 'valle', rv.get('carga_fases'))
        nodos = self.grafo.get('nodos') or {}
        ramas = {str(r.get('id')): r for r in self.grafo.get('ramas') or []}
        arbol, kv_comun = arbol_de(self.grafo), kv_comun_de(self.grafo)
        huecos_de = huecos_por_escalon(p)
        self.huecos: dict[str, list[Accion | None]] = {}
        #: 114:RF-99: por qué no se ofrece cada escalón que falta, por alimentador.
        self.motivos: dict[str, dict[str, str]] = {}
        todas_obras = 0.0

        def libre(x: Accion) -> bool:
            # Aclaración de 114:RF-9: lo que el operador cambió no se toca, ni su barra ni ninguna rama de la obra.
            if x.tipo == 'banco':
                return True
            return all(r not in self.protegidos and not _protegido(ramas.get(r)) for r in (x.ramas or (x.elemento,)))

        for nombre, ag in self.estructura.items():
            if ag.nivel == 'alimentador':
                libres = {n for n in ag.nodos if n not in self.protegidos and not _protegido(nodos.get(n))}
                cand, self.motivos[nombre] = escalones_de(self.grafo, libres, p.obras, flujo=flujo, arbol=arbol,
                                                          kv_comun=kv_comun)
                cand = [a for a in cand if libre(a)]
                huecos: list[Accion | None] = [None, Accion('escalera', '', 0.0)]
                for e in ESCALONES_DEL_ALIMENTADOR:
                    estos = [a for a in cand if a.escalon == e][:huecos_de[e]]
                    todas_obras += sum(a.costo * (p.obras.max_bancos if a.tipo == 'banco' else 1) for a in estos)
                    huecos += estos + [None] * (huecos_de[e] - len(estos))
                self.huecos[nombre] = huecos
            elif ag.nivel == 'set':
                tomas = tomas_de(self.grafo, set(ag.nodos), self.protegidos)[:p.max_tomas]
                huecos: list[Accion | None] = [None]
                for t in tomas + [None] * (p.max_tomas - len(tomas)):
                    huecos += [Accion('toma+', t, p.costo_maniobra), Accion('toma-', t, p.costo_maniobra)] if t else [None, None]
                tr = [Accion(a.tipo, a.elemento, p.costo_maniobra)
                      for a in transferencias_de(self.grafo, self.estructura, ag.alimentadores, self.protegidos,
                                                 self.maniobras_sin_uso)]
                tr = tr[:p.max_transferencias]
                self.huecos[nombre] = huecos + tr + [None] * (p.max_transferencias - len(tr))
            else:
                huecos = [None]
                fuentes = [f for f in ag.barras_consigna if f not in self.protegidos and not _protegido(nodos.get(f))]
                fuentes = fuentes[:p.max_consignas] if p.paso_consigna_pu else []         # 114:RF-18
                for f in fuentes + [None] * (p.max_consignas - len(fuentes)):
                    huecos += [Accion('consigna+', f, p.costo_maniobra), Accion('consigna-', f, p.costo_maniobra)] if f else [None, None]
                # Las del sistema son las transferencias entre SET distintas: las de una misma SET son de su agente.
                set_de = {a: self.estructura[f'alimentador:{a}'].superior for a in ag.alimentadores}
                tr = [Accion(x.tipo, x.elemento, p.costo_maniobra)
                      for x in transferencias_de(self.grafo, self.estructura, ag.alimentadores, self.protegidos,
                                                 self.maniobras_sin_uso)
                      if self._cruza_sets(x, set_de)]
                tr = tr[:p.max_transferencias]
                self.huecos[nombre] = huecos + tr + [None] * (p.max_transferencias - len(tr))
        self.escala = max(p.obras.costo_banco, 1.0)
        self.presupuesto = max(todas_obras / self.escala, 1.0)
        self.limite_pasos = p.obras.max_pasos

    def _cruza_sets(self, accion: Accion, set_de: Mapping[str, str | None]) -> bool:
        lazo = accion.elemento.split('|')[0]
        r = self._rama[lazo]
        dueno = {n: a for a in set_de for n in self.estructura[f'alimentador:{a}'].nodos}
        a, b = dueno.get(r['desde']), dueno.get(r['hasta'])
        return bool(a and b and set_de[a] != set_de[b])

    def mascara(self, agente: str) -> np.ndarray:
        """Qué puede elegir un agente ahora: nada siempre; lo demás, solo si su zona incumple (074:RF-2).

        114:RF-176: tras un paso en que nadie actuó, el alimentador que tiene obra no puede volver a elegir «nada». La red
        no cambia de un paso al otro, y la política sin azar repetía «nada» hasta el último: en un sistema real cumplía
        en 48 de 50 episodios al explorar y quedaba fuera de norma al examinarla."""
        huecos = self.huecos[agente]
        m = np.zeros(len(huecos), dtype=np.int8)
        m[NADA] = 1
        if self.estado.en_norma_agente(agente):
            return m
        ag = self.estructura[agente]
        hechas = self.hechas[agente]
        if ag.nivel == 'alimentador':
            for i in self._permitidas(agente)[0]:
                m[i] = 1
            m[1] = int(m[2:].any())
            m[NADA] = int(not (self.quietos and m[1]))
            return m
        for i, x in enumerate(huecos):
            if x is None or i == NADA:
                continue
            if x.tipo == 'transferencia':
                # 114:RF-60: solo si su maniobra sigue abierta y la del que cede, cerrada. El 2026-12-03, en la red
                # sintética de dos alimentadores de las transferencias, MASAC cerraba el enlace y abría los dos
                # seccionadores: las colas quedaban aisladas, sin tensión que violar, y la red parecía en norma.
                # 114:RF-98: y solo cuando la escalera de un alimentador fuera de norma de los dos llegó a la
                # transferencia (después de bancos, sección y terna, como en la escalera del conversor).
                # 114:RF-128: y ninguno de los dos en un modo sin cambios físicos (recalibración, bloque con obras):
                # con AL1 en recalibración y AL2 en su transferencia, el agente de SET abría y cerraba maniobras de AL1.
                unidos = self._alimentadores_de(x)
                m[i] = (i not in hechas and self._transferencia_libre(x)
                        and all(self._modo_admite(a) for a in unidos)
                        and any('transferencia' in self._permitidas(f'alimentador:{a}')[1] for a in unidos))
            elif x.tipo.startswith('toma'):
                m[i] = self._toma_admite(x)
            elif x.tipo.startswith('consigna'):
                m[i] = self._consigna_admite(x)
        return m

    def _alimentadores_de(self, x: Accion) -> list[str]:
        """Los alimentadores que une la maniobra que cierra una transferencia."""
        r = self._rama[x.elemento.split('|')[0]]
        return [a for a in (self._dueno.get(r['desde']), self._dueno.get(r['hasta'])) if a]

    def _transferencias_de(self, alimentador: str) -> tuple[bool, bool]:
        """(hay una transferencia libre suya en su SET o su sistema, ya se hizo una suya)."""
        libre = hecha = False
        for nombre in self.estructura:
            if self.estructura[nombre].nivel == 'alimentador':
                continue
            for i, x in enumerate(self.huecos.get(nombre) or []):
                if x is None or x.tipo != 'transferencia' or alimentador not in self._alimentadores_de(x):
                    continue
                if i in self.hechas.get(nombre, ()):
                    hecha = True
                elif self._transferencia_libre(x):
                    libre = True
        return libre, hecha

    def _modo_admite(self, alimentador: str) -> bool:
        """114:RF-109: si el modo de trabajo de ``alimentador`` (por su código) admite cambios físicos."""
        return reglas_conversor.obras_admitidas(self.modos.get(str(alimentador), 'desde_cero'))

    def _permitidas(self, agente: str) -> tuple[set[int], list[str]]:
        """114:RF-98, RF-102: los huecos del alimentador que se pueden elegir y los escalones abiertos de su escalera.

        Solo lo que corrige la violación que tiene: en la red real del 2026-12-01 un alimentador con solo sobretensión en
        valle recibía bancos, que la empeoraban (2,95 → 4,11) y creaban sobretensión en máxima. Desde el 2026-12-06 esa
        sobretensión de partida no cuenta (la vara de la escalera, RF-101) y ningún escalón la baja (RF-102)."""
        if not self._modo_admite(agente.split(':', 1)[1]):
            return set(), []                                           # 114:RF-109
        if self.estado.en_norma_agente(agente):
            return set(), []
        z, zv = self.estado.por_agente[agente], self.estado.por_agente_valle.get(agente)
        libre, hecha = self._transferencias_de(agente.split(':', 1)[1])
        indices, escalones = obras_permitidas(
            self.huecos[agente][2:], {i - 2 for i in self.hechas[agente] if i >= 2},
            sub=z.subtension > 0 or bool(zv and zv.subtension > 0),
            carga=z.sobrecarga > 0 or bool(zv and zv.sobrecarga > 0), modulos=self.modulos[agente], tope=self.tope,
            bancos_cerrados=self.bancos_cerrados[agente], transferencia=libre, transferida=hecha)
        return {i + 2 for i in indices}, escalones

    def _transferencia_libre(self, x: Accion) -> bool:
        """Su maniobra sigue abierta y la del que cede, cerrada: dos transferencias no comparten maniobra (114:RF-60)."""
        cerrar, abrir = x.elemento.split('|')
        return not self._rama[cerrar].get('cerrada', True) and bool(self._rama[abrir].get('cerrada', True))

    def _toma_admite(self, x: Accion) -> bool:
        r = self._rama[x.elemento]
        toma = r['toma']
        pos = posicion_de_toma(toma) + (1 if x.tipo == 'toma+' else -1)
        return float(toma['minimo']) <= pos <= float(toma['maximo'])

    def _consigna_admite(self, x: Accion) -> bool:
        v = float(self.grafo['nodos'][x.elemento].get('v_pu') or 1.0)
        v += self.p.paso_consigna_pu if x.tipo == 'consigna+' else -self.p.paso_consigna_pu
        return self.p.obras.tension_min_pu - 1e-9 <= v <= self.p.obras.tension_max_pu + 1e-9

    def _resolver(self, agente: str, indice: int) -> Accion | None:
        x = self.huecos[agente][indice]
        if x is not None and x.tipo == 'escalera':
            # La escalera de la 074: la primera obra que su máscara permite, bancos antes que terna.
            m = self.mascara(agente)
            primera = next((i for i in range(2, len(m)) if m[i]), None)
            if primera is None:
                return None
            self.hechas[agente].add(primera)
            return self.huecos[agente][primera]
        return x

    def _aplicar(self, x: Accion, agente: str | None = None) -> None:
        if x.tipo in OBRAS_DE_ALIMENTADOR:
            aplicar(self.grafo, x, self.p.obras)
            if x.tipo == 'banco':
                # 114:RF-100: el módulo de la tensión de su alimentador, no uno común a toda la red.
                self.bancos_agregados[x.elemento] = self.bancos_agregados.get(x.elemento, 0.0) + float(x.q_mvar or 0.0)
                if agente is not None:
                    self.modulos[agente][x.elemento] = self.modulos[agente].get(x.elemento, 0) + 1
        elif x.tipo.startswith('toma'):
            r = self._rama[x.elemento]
            # 082:RF-87: en un grafo de la versión 4 la física calcula con la posición que dejó el flujo; mover solo la
            # escrita no cambiaba la tensión.
            r['toma'] = mover_toma(r['toma'], 1 if x.tipo == 'toma+' else -1)
        elif x.tipo.startswith('consigna'):
            nodo = self.grafo['nodos'][x.elemento]
            paso = self.p.paso_consigna_pu if x.tipo == 'consigna+' else -self.p.paso_consigna_pu
            self.grafo['nodos'][x.elemento] = {**nodo, 'v_pu': float(nodo.get('v_pu') or 1.0) + paso}
        elif x.tipo == 'transferencia':
            cerrar, abrir = x.elemento.split('|')
            self._rama[cerrar]['cerrada'] = True
            self._rama[abrir]['cerrada'] = False
        else:
            raise EntornoAgenteError(f'acción desconocida: {x.tipo}')

    # --- física y recompensa
    def _flujo_regulado(self, grafo: Mapping[str, Any]):
        """114:RF-161: el flujo con lo que hacen los reguladores, el mismo en la red entera, en la subred de un paso y en
        la vara de partida. La subred lo pedía sin ellos: MASAC pagaba un regulador que no cambiaba nada hasta acabar."""
        r = self.evaluador.predecir(grafo)
        m = muestra(grafo)
        v_crudo = np.asarray(r['v'], dtype=float)
        v = con_reguladores(grafo, m, v_crudo)
        # 114:RF-114: las fases que verá el alimentador (``tension_por_fase(m, r)``) con el mismo regulador que ``v``.
        return _fases_reguladas(r, v_crudo, v), m, v, np.asarray(r['theta'])

    def _evaluar(self, grafo: Mapping[str, Any], caso: str = 'maxima'):
        r, m, v, th = self._flujo_regulado(grafo)
        zonas = {a: set(ag.nodos) for a, ag in self.estructura.items()}
        # 114:RF-101; 114:RF-114: con el evaluador por fases, la sobrecarga es la de la fase más cargada.
        total, por = evaluar_flujo(m, v, th, self.p.obras, zonas, self.vara.get(caso), cargas=r.get('carga_fases'))
        perdidas = r.get('perdidas_mw')
        if perdidas is None or not math.isfinite(perdidas):
            perdidas = perdidas_estimadas(m, v, th)
        return total, por, m, v, th, float(perdidas), str(r.get('motor') or r.get('modelo') or ''), r

    def _medir(self) -> EstadoRed:
        estado, self._flujo = self._medir_con_flujo(self.grafo, self.bancos_agregados)
        return estado

    def medir(self, grafo: Mapping[str, Any], bancos_agregados: Mapping[str, float]) -> EstadoRed:
        """Una red cualquiera con la misma medida del entorno: así se compara la propuesta con la regla actual (114:RF-19)."""
        return self._medir_con_flujo(grafo, bancos_agregados)[0]

    def _medir_con_flujo(self, grafo: Mapping[str, Any], bancos_agregados: Mapping[str, float]
                         ) -> tuple[EstadoRed, dict[str, Any]]:
        """La medida y el flujo de la red entera (tensión y ángulo por barra), del que parte el paso por subred (RF-41)."""
        total, por, m, v, th, perdidas, motor, crudo = self._evaluar(grafo)
        valle = por_valle = None
        tension_valle: dict[str, float] = {}
        # 114:RF-114: la carga de la fase más cargada de cada rama en máxima y valle, de la que parten los pasos por
        # subred (``_combinar``) como parten de la tensión y el ángulo.
        tension_fases = tension_por_fase(m, crudo)
        flujo: dict[str, Any] = {'maxima': _por_barra(m, v, th), 'valle': None, 'perdidas_mw': perdidas, 'motor': motor,
                                 'carga_fases': {'maxima': dict(crudo.get('carga_fases') or {}), 'valle': {}},
                                 'tension_fases': tension_fases}
        if self.p.factor_valle is not None:
            valle, por_valle, mv, vv, thv, _p, _mot, crudo_valle = self._evaluar(
                grafo_en_valle(grafo, self.p.factor_valle, bancos_agregados), 'valle')
            tension_valle = {n: float(vv[i]) for i, n in enumerate(mv.ids)}
            flujo['valle'] = _por_barra(mv, vv, thv)
            flujo['carga_fases']['valle'] = dict(crudo_valle.get('carga_fases') or {})
        return (EstadoRed(total, valle, por, por_valle or {}, {n: float(v[i]) for i, n in enumerate(m.ids)},
                          cargas_de_rama(m, v, th), perdidas, motor, tension_valle,
                          tension_fases, dict(crudo.get('carga_fases') or {})), flujo)

    # --- flujo por subred (114:RF-41)
    def _flujo_subred(self, agente: str) -> dict[str, Any]:
        """El flujo del alimentador con su camino a la fuente (``madrl_obras.subred``, como NSGA-II, 074:RF-12)."""
        g = subred(self.grafo, set(self.estructura[agente].nodos))
        r, m, v, th = self._flujo_regulado(g)
        perdidas = r.get('perdidas_mw')
        if perdidas is None or not math.isfinite(perdidas):
            perdidas = perdidas_estimadas(m, v, th)
        # 114:RF-114: la tensión de cada fase de la subred, que el flujo por fases acaba de calcular (antes se tiraba y
        # el tramo de fases quedaba en la medida del reset todo el episodio).
        salida: dict[str, Any] = {'maxima': _por_barra(m, v, th), 'valle': None, 'perdidas_mw': float(perdidas),
                                  'carga_fases': {'maxima': dict(r.get('carga_fases') or {}), 'valle': {}},
                                  'carga': {'maxima': cargas_de_rama(m, v, th), 'valle': {}},
                                  'tension_fases': tension_por_fase(m, r)}
        if self.p.factor_valle is not None:
            gv = grafo_en_valle(g, self.p.factor_valle, self.bancos_agregados)
            rv, mv, vv, thv = self._flujo_regulado(gv)
            salida['valle'] = _por_barra(mv, vv, thv)
            salida['carga_fases']['valle'] = dict(rv.get('carga_fases') or {})
            salida['carga']['valle'] = cargas_de_rama(mv, vv, thv)
        self.flujos_subred += 1
        return salida

    def _combinar(self, antes: Mapping[str, Mapping[str, Any]], despues: Mapping[str, Mapping[str, Any]]) -> EstadoRed:
        """114:RF-41, RF-92: la última medida de la red entera más lo que cambió cada subred con sus obras del paso.

        No se toma la subred tal cual: sin las cargas de los demás alimentadores de su SET, su barra queda más alta que en
        la red y una obra que no basta parecería suficiente. La diferencia antes y después de la obra es la de la física
        radial del alimentador; lo que su obra cambia en sus vecinos por la barra común lo mide la red entera al terminar.
        """
        zonas = {a: set(ag.nodos) for a, ag in self.estructura.items()}
        partes: dict[str, Any] = {}
        for caso, grafo in (('maxima', self.grafo),
                            ('valle', None if self.p.factor_valle is None else grafo_en_valle(
                                self.grafo, self.p.factor_valle, self.bancos_agregados))):
            if grafo is None:
                continue
            base = dict(self._flujo[caso])
            for a, d in despues.items():
                previo = antes[a][caso]
                for n, (vd, thd) in d[caso].items():
                    if n in previo and n in base:
                        vb, thb = base[n]
                        base[n] = (vb + vd - previo[n][0], thb + thd - previo[n][1])
            # 114:RF-114: la carga de la fase más cargada, con las mismas diferencias. Medida la subred con la carga
            # equilibrada, un ramal monofásico al 140 % en su fase (46 % equilibrado) dejaba de ser sobrecarga en
            # cuanto otro alimentador hacía una obra: la recompensa premiaba una mejora que no había, y la observación
            # (``tramo_de_fases``) seguía diciendo 1,4.
            fases = dict((self._flujo.get('carga_fases') or {}).get(caso) or {})
            for a, d in despues.items():
                previo = (antes[a].get('carga_fases') or {}).get(caso) or {}
                despues_fases = (d.get('carga_fases') or {}).get(caso) or {}
                # 114:RF-175: la subred equilibrada de una red con fases no trae carga por fase: vale la diferencia de la
                # equilibrada. Sin ella, la carga de partida no bajaba nunca y el tramo ya cambiado seguía al 208 %.
                eq, eq_previo = d['carga'][caso], antes[a]['carga'][caso]
                for rama in eq:
                    if rama not in fases:
                        continue
                    if rama in despues_fases and rama in previo:
                        fases[rama] = max(0.0, fases[rama] + despues_fases[rama] - previo[rama])
                    elif rama in eq_previo:
                        fases[rama] = max(0.0, fases[rama] + eq[rama] - eq_previo[rama])
            m = muestra(grafo)
            v = np.array([base.get(n, (1.0, 0.0))[0] for n in m.ids])
            th = np.array([base.get(n, (1.0, 0.0))[1] for n in m.ids])
            total, por = evaluar_flujo(m, v, th, self.p.obras, zonas, self.vara.get(caso), cargas=fases or None)
            partes[caso] = (total, por, m, v, th, base, fases)
        perdidas = self._flujo['perdidas_mw'] + sum(despues[a]['perdidas_mw'] - antes[a]['perdidas_mw'] for a in despues)
        motor = f"{self._flujo['motor']} (subred)"
        total, por, m, v, th, base, fases = partes['maxima']
        valle = partes.get('valle')
        tension_fases = self._fases_combinadas(antes, despues)
        self._flujo = {'maxima': base, 'valle': valle[5] if valle else None, 'perdidas_mw': perdidas,
                       'motor': self._flujo['motor'],
                       'carga_fases': {'maxima': fases, 'valle': valle[6] if valle else {}},
                       'tension_fases': tension_fases}
        # 114:RF-114: las tensiones de cada fase y la carga por fase, las de la medida de este paso, como la tensión por
        # barra y la sobrecarga.
        return EstadoRed(total, valle[0] if valle else None, por, valle[1] if valle else {},
                         {n: float(v[i]) for i, n in enumerate(m.ids)}, cargas_de_rama(m, v, th), perdidas, motor,
                         {n: float(valle[3][i]) for i, n in enumerate(valle[2].ids)} if valle else {},
                         tension_fases, fases)

    def _fases_combinadas(self, antes: Mapping[str, Mapping[str, Any]],
                          despues: Mapping[str, Mapping[str, Any]]) -> dict[str, tuple[float, float, float]]:
        """114:RF-114, RF-41: la tensión de cada fase de la última red entera más lo que cambió cada subred con sus obras.

        Con ``por_subred`` el tramo de fases quedaba en la medida del reset hasta terminar el episodio, con la marca de
        flujo por fases en 1: un banco que subía la fase A no cambiaba nada de lo que veía el agente, que no podía
        relacionar sus obras con su efecto en las fases. Se suma la diferencia de cada fase, como la de la tensión por
        barra en ``_combinar``; si la subred no dio fases (cayó al equilibrado), la diferencia de su tensión por barra
        en cada fase presente. La fase que la barra no tiene sigue en 0."""
        base = {n: list(t) for n, t in (self._flujo.get('tension_fases') or {}).items()}
        if not base:
            return {}
        for a, d in despues.items():
            previo = antes[a]
            df, pf = d.get('tension_fases') or {}, previo.get('tension_fases') or {}
            for n, t in base.items():
                if n in df and n in pf:
                    delta = [df[n][k] - pf[n][k] for k in range(3)]
                elif n in d['maxima'] and n in previo['maxima']:
                    delta = [d['maxima'][n][0] - previo['maxima'][n][0]] * 3
                else:
                    continue
                for k in range(3):
                    if t[k] > 0:
                        t[k] = max(0.0, t[k] + delta[k])
        return {n: (t[0], t[1], t[2]) for n, t in base.items()}

    def _relativa(self) -> Evaluacion:
        """Lo que queda de cada violación frente a la inicial, en máxima más valle.

        Cada parte se acota a 2: en el ensayo del 2026-11-27 con una red sintética de tres alimentadores, sin tope, un
        episodio al azar que hundía la red a 0,66 p.u. costaba 500 presupuestos, y el crítico aprendía esa cola en vez de
        las obras.
        """
        def parte(clave: str) -> float:
            total = 0.0
            for ahora, inicio in ((self.estado.maxima, self.inicial.maxima), (self.estado.valle, self.inicial.valle)):
                if ahora is not None and inicio is not None:
                    total += _relativo(getattr(ahora, clave), getattr(inicio, clave), tope=2.0)
            return total

        return Evaluacion(parte('subtension'), parte('sobretension'), parte('sobrecarga'), self.estado.maxima.vm_min)

    def penalidad_final(self) -> float:
        """Terminar fuera de norma cuesta al menos todas las obras (074:RF-4), en máxima y en valle (114:RF-10), con
        cada violación por su multiplicador de Lagrange (074:RF-27: antes se creaba el objeto y se cobraba fija)."""
        if self.estado.en_norma:
            return 0.0
        return self.presupuesto * (1.0 + self.lagrange.penalidad(self._relativa()))

    def penalidad_por_zona(self) -> dict[str, float]:
        """114:RF-173: la penalidad final de cada agente, por lo que incumple su zona y con los mismos multiplicadores.

        Con la común, en un sistema real de 25 agentes el alimentador que se arreglaba con una sección cobraba lo mismo
        que si no la ponía mientras otro siguiera fuera: aprendía que su obra solo cuesta y elegía «nada».
        """
        if self.estado.en_norma:
            return dict.fromkeys(self.estructura, 0.0)
        e, i = self.estado, self.inicial

        def parte(a: str, clave: str) -> float:
            pares = ((e.por_agente.get(a), i.por_agente.get(a)), (e.por_agente_valle.get(a), i.por_agente_valle.get(a)))
            return sum(_relativo(getattr(x, clave), getattr(y, clave), tope=2.0)
                       for x, y in pares if x is not None and y is not None)

        fuera = {a: not e.en_norma_agente(a) for a in self.estructura}
        if not any(fuera.values()):         # lo que incumple no es de ninguna zona: es de todos
            return dict.fromkeys(self.estructura, self.penalidad_final())
        return {a: self.presupuesto * (1.0 + self.lagrange.penalidad(Evaluacion(
            parte(a, 'subtension'), parte(a, 'sobretension'), parte(a, 'sobrecarga'), e.por_agente[a].vm_min)))
            if f else 0.0 for a, f in fuera.items()}

    # --- observaciones
    def _global(self) -> np.ndarray:
        e, i = self.estado, self.inicial
        sets = [a for a, ag in self.estructura.items() if ag.nivel == 'set']
        return np.array([e.maxima.vm_min, e.maxima.subtension, e.maxima.sobretension, e.maxima.sobrecarga / 100,
                         e.valle.vm_min if e.valle else 1.0, e.valle.sobretension if e.valle else 0.0,
                         float(e.en_norma), e.perdidas_mw / max(i.perdidas_mw, 1e-6),
                         (self.costo_obras + self.costo_maniobras) / self.escala / self.presupuesto,
                         self.pasos / max(self.limite_pasos, 1),
                         sum(not e.en_norma_agente(s) for s in sets) / max(len(sets), 1),
                         # 114:RF-64: los multiplicadores de Lagrange sobre su tope. El crítico no los veía y la penalidad
                         # final cambiaba de un episodio a otro con la misma red (masac_entorno, hasta el 2026-12-03).
                         *self.lagrange.vector()], dtype=np.float32)

    def _resumen(self, nombre: str) -> list[float]:
        """114:RF-39: las violaciones frente a las del inicio de su zona: las sumas dependían de su tamaño."""
        e, i = self.estado, self.inicial
        z, zv = e.por_agente[nombre], e.por_agente_valle.get(nombre)
        z0, zv0 = i.por_agente[nombre], i.por_agente_valle.get(nombre)
        vs = [e.tension[n] for n in self.estructura[nombre].nodos if e.tension.get(n, 0) > 0]
        return [z.vm_min, max(vs) if vs else 1.0, _relativo(z.subtension, z0.subtension),
                _relativo(z.sobretension, z0.sobretension), _relativo(z.sobrecarga, z0.sobrecarga),
                zv.vm_min if zv else 1.0, _relativo(zv.sobretension, zv0.sobretension) if zv and zv0 else 0.0,
                self.pasos / max(self.limite_pasos, 1)]

    def _observar(self) -> dict[str, dict[str, np.ndarray]]:
        """Lo que ve cada agente: su zona, lo que le pasa el de arriba y sus huecos de acción (114:RF-1, RF-2)."""
        e = self.estado
        salida: dict[str, dict[str, np.ndarray]] = {}
        for nombre in self.possible_agents:
            ag = self.estructura[nombre]
            huecos = self.huecos[nombre]
            obs = self._resumen(nombre)
            if ag.nivel == 'alimentador':
                consigna = [e.tension.get(n, 1.0) for n in ag.barras_consigna] or [1.0]
                bancos = sum(self.modulos[nombre].values())
                cargas = [e.carga_rama.get(i, 0.0) for i in self._ramas_de[nombre]]
                obs += [float(np.mean(consigna)), bancos / max(self.p.obras.max_bancos, 1), max(cargas, default=0.0) / 100,
                        self.costo_de[nombre] / self.escala / self.presupuesto]
                for i, x in enumerate(huecos[2:], start=2):
                    if x is None:
                        obs += [0.0, 0.0, 0.0]
                        continue
                    if x.tipo == 'banco':
                        senal = e.tension.get(x.elemento, 0.0)
                    else:
                        senal = e.carga_rama.get(x.elemento, 0.0) / 100
                    # 114:RF-39: su costo: una terna vale de 10 a 90 bancos y el actor no lo veía.
                    obs += [senal, float(i in self.hechas[nombre]), x.costo / self.escala]
                if self.demanda is not None:
                    # 114:RF-47: la demanda de cada año del pronóstico aceptado con su intervalo, el crecimiento de sus
                    # fijos y el año que sorteó el escenario de este episodio.
                    sorteo = self.grafo.get('escenario_demanda') or {}
                    obs += self.demanda.vector(ag.codigo, int(sorteo.get('anio') or 0),
                                               float((sorteo.get('factores') or {}).get(ag.codigo, 1.0)))
                if self.fases:
                    # 114:RF-114: sus fases: con el flujo equilibrado el tramo va a 1, 1, 1, 0 y la marca en 0.
                    obs += tramo_de_fases(e.tension_fases, ag.nodos, bool(e.tension_fases), e.carga_fases,
                                          self._ramas_de[nombre], e.carga_rama)
            else:
                debajo = ag.alimentadores if ag.nivel == 'set' else [s for s in self.estructura if
                                                                    self.estructura[s].superior == nombre]
                debajo = [f'alimentador:{a}' for a in debajo] if ag.nivel == 'set' else debajo
                fuera = sum(not e.en_norma_agente(a) for a in debajo) / max(len(debajo), 1)
                consigna = [float(self.grafo['nodos'][f].get('v_pu') or 1.0) for f in ag.barras_consigna] or [1.0]
                hechas_tr = sum(1 for i in self.hechas[nombre] if huecos[i] is not None and huecos[i].tipo == 'transferencia')
                obs += [fuera, float(np.mean(consigna)), 1.0 - hechas_tr / max(self.p.max_transferencias, 1)]
                pares = self.p.max_tomas if ag.nivel == 'set' else self.p.max_consignas
                for j in range(pares):
                    x = huecos[1 + 2 * j]
                    if ag.nivel == 'set':
                        if x is None:
                            obs += [0.0, 0.0]
                        else:
                            r = self._rama[x.elemento]
                            t = r['toma']
                            rango = max(float(t['maximo']) - float(t['minimo']), 1.0)
                            obs += [(posicion_de_toma(t) - float(t['minimo'])) / rango,
                                    e.tension.get(r['hasta'], 0.0)]
                    else:
                        obs += [0.0] if x is None else [float(self.grafo['nodos'][x.elemento].get('v_pu') or 1.0)]
                for j in range(self.p.max_transferencias):
                    i = 1 + 2 * pares + j
                    x = huecos[i]
                    if x is None:
                        obs += [0.0, 0.0, 0.0]
                    else:
                        r = self._rama[x.elemento.split('|')[0]]
                        obs += [e.tension.get(r['desde'], 0.0), e.tension.get(r['hasta'], 0.0), float(i in self.hechas[nombre])]
                if ag.nivel == 'set' and self.cambios is not None:
                    # 114:RF-96 (RF-51 c): una caída en un alimentador y una subida en otro de la SET a la vez son una
                    # transferencia que nadie declaró (098): cuántas hubo, acotado a 1, y la mayor frente a su máxima.
                    eventos = self.cambios.get(ag.codigo) or []
                    obs += [len(eventos) / (len(eventos) + 1.0),
                            max((float(x.get('fraccion') or 0.0) for x in eventos), default=0.0)]
            vector = np.asarray(obs, dtype=np.float32)
            salida[nombre] = {'observation': vector, 'action_mask': self.mascara(nombre)}
        return salida

    # --- lo que se hizo
    def acciones_hechas(self) -> list[str]:
        return [f'{a}:{t}:{e}' for paso in self.historial for a, (t, e) in sorted(paso['acciones'].items())]

    def resultado(self, nombre: str) -> dict[str, Any]:
        """El resultado del episodio con las claves de la 074, para compararlo con la escalera, NSGA-II y la PPO."""
        e = self.estado
        violacion = sum(x.subtension + x.sobretension + x.sobrecarga / 100 for x in (e.maxima, e.valle) if x is not None)
        return {'control': nombre, 'en_norma': e.en_norma, 'en_norma_maxima': e.maxima.en_norma,
                'en_norma_valle': None if e.valle is None else e.valle.en_norma, 'violacion': violacion,
                'costo': self.costo_obras,
                'costo_maniobras': self.costo_maniobras, 'vm_min': e.maxima.vm_min, 'perdidas_mw': e.perdidas_mw,
                'obras': self.acciones_hechas(), 'pasos': self.pasos, 'motor': e.motor, 'acciones': CONTRATO_ACCIONES,
                # 114:RF-100: los módulos de banco de cada barra.
                'modulos': {b: n for por in self.modulos.values() for b, n in por.items()}}


# ------------------------------------------------------------------ factibilidad antes de Colab (114:RF-34)
#: Cómo se dice cada violación en el motivo.
_VIOLACION = {'subtension': 'subtensión', 'sobretension': 'sobretensión', 'sobrecarga': 'sobrecarga'}
_CASO = {'maxima': 'máxima', 'valle': 'valle', 'maxima+valle': 'máxima o valle'}


def sin_accion(entorno: EntornoAgente) -> list[dict[str, Any]]:
    """114:RF-34, RF-102: las violaciones de partida de cada alimentador que ningún escalón de la escalera corrige, con
    por qué falta cada escalón que la corregiría (sus motivos, RF-99). Con la vara de la escalera (RF-101), lo que ya
    estaba fuera y ninguna obra empeora no es una violación."""
    salida = []
    for a in entorno.possible_agents:
        if entorno.estructura[a].nivel != 'alimentador':
            continue
        tiene = {x.escalon for x in entorno.huecos[a][2:] if x is not None}
        libre, _hecha = entorno._transferencias_de(a.split(':', 1)[1])
        if libre:
            tiene.add('transferencia')
        for caso, ev in (('maxima', entorno.estado.por_agente[a]), ('valle', entorno.estado.por_agente_valle.get(a))):
            if ev is None:
                continue
            for violacion in ('subtension', 'sobretension', 'sobrecarga'):
                if getattr(ev, violacion) > 0 and not (CORRIGEN_ESCALONES[violacion] & tiene):
                    motivos = entorno.motivos.get(a) or {}
                    falta = [f'{e}: {motivos.get(e) or ("ninguna maniobra libre de su SET o su sistema" if e == "transferencia" else "sin obra que ofrecer")}'
                             for e in ESCALONES_DE_LA_ESCALERA if e in CORRIGEN_ESCALONES[violacion]]
                    salida.append({'agente': a, 'caso': caso, 'violacion': violacion,
                                   'cuanto': round(float(getattr(ev, violacion)), 4), 'falta': falta})
    return salida


def avisos_de_partida(grafo: Mapping[str, Any], p: ParametrosAgente) -> list[dict[str, Any]]:
    """114:RF-101: la sobretensión de partida, absoluta, que la vara de la escalera no cuenta porque ningún escalón la
    baja; se avisa como la escalera (073:RF-26), sin bloquear. CAB_CHI201 de Pisco (2026-12-06): 2,95 p.u. en valle."""
    zonas = zonas_por_alimentador(grafo)
    salida = []
    casos = [('maxima', grafo)]
    if p.factor_valle is not None:
        casos.append(('valle', grafo_en_valle(grafo, p.factor_valle, {})))
    for caso, g in casos:
        r = ModeloRadial().predecir(g)
        _t, por = evaluar_flujo(muestra(g), np.asarray(r['v']), np.asarray(r['theta']), p.obras,
                                {a: set(n) for a, n in zonas.items()})
        for a, ev in sorted(por.items()):
            if ev.sobretension > 0:
                salida.append({'agente': f'alimentador:{a}', 'caso': caso, 'violacion': 'sobretension',
                               'cuanto': round(float(ev.sobretension), 4),
                               'aviso': ('ya estaba al empezar y ningún escalón de la escalera la baja: cuenta solo si '
                                         'una obra la empeora (escalera_optima.cumple y cumple_en_valle)')})
    return salida


def jugar_escalera(entorno: EntornoAgente) -> dict[str, Any]:
    """La escalera del conversor con la vara del entorno (114:RF-98): cada alimentador, la primera obra de su escalón
    abierto; SET y sistema, la primera transferencia que su máscara deja, que solo se abre cuando la escalera de un
    alimentador fuera de norma llega a ella."""
    def elegir(a: str, _o, m) -> int:
        if entorno.estructura[a].nivel == 'alimentador':
            return 1 if m[1] else NADA
        return next((i for i, x in enumerate(entorno.huecos[a]) if x is not None and x.tipo == 'transferencia' and m[i]),
                    NADA)

    jugar(entorno, elegir, semilla=1)
    return entorno.resultado('escalera')


def nsga2_entorno(entorno: EntornoAgente, *, generaciones: int = 10, poblacion: int = 20,
                  semilla: int = 1) -> dict[str, Any]:
    """NSGA-II sobre las obras de los alimentadores que parten fuera de norma, medido con ``EntornoAgente.medir``
    (máxima y valle): la otra referencia de 114:RF-34. Sin la máscara de la escalera, como el de la 074."""
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import ElementwiseProblem
    from pymoo.operators.crossover.pntx import TwoPointCrossover
    from pymoo.operators.mutation.bitflip import BitflipMutation
    from pymoo.operators.sampling.rnd import BinaryRandomSampling
    from pymoo.optimize import minimize

    entorno.reset(seed=1)
    fuera = [a for a in entorno.possible_agents
             if entorno.estructura[a].nivel == 'alimentador' and not entorno.estado.en_norma_agente(a)]
    # 114:RF-100: cada barra de banco, un bit por módulo hasta ``max_bancos``; los de un alimentador, en una barra.
    todas = [(a, x) for a in fuera for x in entorno.huecos[a][2:] if x is not None
             for _ in range(entorno.p.obras.max_bancos if x.tipo == 'banco' else 1)]
    base = copy.deepcopy(entorno.grafo)

    def medir(bits) -> tuple[float, float, EstadoRed]:
        g = copy.deepcopy(base)
        agregados: dict[str, float] = {}
        barras: dict[str, set[str]] = {}
        costo = 0.0
        for b, (a, x) in zip(bits, todas, strict=True):
            if not b:
                continue
            costo += x.costo
            aplicar(g, x, entorno.p.obras)
            if x.tipo == 'banco':
                agregados[x.elemento] = agregados.get(x.elemento, 0.0) + float(x.q_mvar or 0.0)
                barras.setdefault(a, set()).add(x.elemento)
        e = entorno.medir(g, agregados)
        violacion = sum(v.subtension + v.sobretension + v.sobrecarga / 100 for v in (e.maxima, e.valle) if v is not None)
        return costo, violacion + sum(len(b) - 1 for b in barras.values()), e

    if not todas:
        _c, v, e = medir([])
        return {'control': 'nsga2', 'en_norma': e.en_norma, 'costo': 0.0, 'violacion': v}

    class Problema(ElementwiseProblem):
        def __init__(self) -> None:
            super().__init__(n_var=len(todas), n_obj=2, xl=0, xu=1, vtype=bool)

        def _evaluate(self, x, out, *_a, **_k) -> None:
            c, v, _e = medir(x)
            out['F'] = [c, v]

    final = minimize(Problema(), NSGA2(pop_size=poblacion, sampling=BinaryRandomSampling(), crossover=TwoPointCrossover(),
                                       mutation=BitflipMutation(), eliminate_duplicates=True),
                     ('n_gen', generaciones), seed=semilla, verbose=False)
    xs, fs = np.atleast_2d(final.X), np.atleast_2d(final.F)
    validos = np.flatnonzero(fs[:, 1] <= 1e-9)
    mejor = validos[np.argmin(fs[validos, 0])] if len(validos) else int(np.argmin(fs[:, 1]))
    costo, violacion, e = medir(xs[mejor])
    return {'control': 'nsga2', 'en_norma': e.en_norma, 'costo': costo, 'violacion': violacion,
            'obras': [f'{x.tipo}:{x.elemento}' for b, (_a, x) in zip(xs[mejor], todas, strict=True) if b]}


def factibilidad_obras(grafo: Mapping[str, Any], datos: Mapping[str, Any], *, familia: str,
                       por_fases: bool = False) -> dict[str, Any]:
    """114:RF-34, 074:RF-27: si con las acciones del entorno se puede llegar a norma, antes de preparar el paquete.

    El 2026-12-01 salió a Colab la red real de un sistema en la que un alimentador partía con sobretensión en valle y
    ninguna acción la bajaba: ningún método podía llegar a norma y se gastaron tres semillas en una A100. Se mide con
    la misma vara del entorno (MASAC: máxima y valle; la 074: la máxima). Primero lo que no tiene ninguna acción que lo
    corrija, que basta para rechazar; luego la escalera y, si no llega, NSGA-II.

    Con ``por_fases`` (114:RF-114) se mide con el flujo por fases, el mismo con que se entrenará: un ramal monofásico
    al 140 % en su fase y al 46 % equilibrado no se ve con la medida equilibrada, y la red saldría «en norma».
    """
    p = parametros_de(datos)
    avisos = avisos_de_partida(grafo, p)
    if familia == 'masac_obras':
        entorno = EntornoAgente(grafo, p, evaluador=MotorAbiertoFases() if por_fases else None)
        entorno.reset(seed=1)
        faltan = sin_accion(entorno)
        # 114:RF-135: el paquete sale con la disposición de huecos del código que lo prepara, la misma con que Colab
        # entrena en esa revisión y la que la puerta local compara antes de medir.
        r: dict[str, Any] = {'familia': familia, 'sin_accion': faltan, 'agentes': len(entorno.possible_agents),
                             'sin_acciones': list(entorno.sin_acciones), 'avisos': avisos,
                             'acciones': CONTRATO_ACCIONES, 'disposicion': huella_disposicion()}
        if faltan:
            primero = faltan[0]
            r.update(factible=False, escalera=None, nsga2=None, motivo=(
                f"no sale a Colab: {len(faltan)} {"violación" if len(faltan) == 1 else "violaciones"} sin ninguna acción que la corrija; p. ej. "
                f"{primero['agente']} con {_VIOLACION[primero['violacion']]} en {_CASO[primero['caso']]}"
                + (f" (falta {'; '.join(primero['falta'])})" if primero['falta'] else ' (ningún escalón de la escalera la baja)')))
            return r
        escalera = jugar_escalera(entorno)
        nsga2 = None if escalera['en_norma'] else nsga2_entorno(entorno)
    elif familia == 'madrl_obras':
        from .madrl_obras import EntornoObras, control_escalera, control_nsga2_sistema

        # 074:RF-15: el mismo parametros.json que MASAC; la 074 usa sus obras (madrl_entrenar.py, --parametros) y, desde
        # el 2026-12-06, también su factor de valle (114:RF-100).
        e = EntornoObras(grafo, zonas_por_alimentador(grafo), p.obras, factor_valle=p.factor_valle, por_fases=por_fases)
        faltan = e.sin_oferta()
        r = {'familia': familia, 'sin_accion': faltan, 'agentes': len(e.zonas), 'sin_acciones': [], 'avisos': avisos,
             'acciones': CONTRATO_ACCIONES}
        if faltan:
            primero = faltan[0]
            r.update(factible=False, escalera=None, nsga2=None, motivo=(
                f"no sale a Colab: {len(faltan)} {"violación" if len(faltan) == 1 else "violaciones"} sin ninguna acción que la corrija; p. ej. "
                f"{primero['agente']} con {_VIOLACION[primero['violacion']]} en {_CASO[primero['caso']]} "
                f"(falta {'; '.join(primero['falta'])})"))
            return r
        escalera = control_escalera(e)
        nsga2 = None if escalera['en_norma'] else control_nsga2_sistema(e)
    else:
        raise ValueError(f'la factibilidad de obras no aplica a {familia}')
    factible = bool(escalera['en_norma'] or (nsga2 and nsga2['en_norma']))
    # 114:RF-164: una red que ya cumple no enseña ninguna obra: el paquete de MASAC del 2026-12-21 llevaba solo una así
    # y entrenó sin una sola decisión.
    r['ya_cumple'] = bool(escalera['en_norma'] and not escalera.get('obras'))
    factible = factible and not r['ya_cumple']
    r.update(factible=factible, escalera={k: escalera.get(k) for k in ('en_norma', 'costo', 'violacion', 'obras', 'modulos')},
             nsga2=None if nsga2 is None else {k: nsga2.get(k) for k in ('en_norma', 'costo', 'violacion', 'obras')},
             motivo='' if factible else 'no sale a Colab: la red ya cumple la norma y no hay ninguna obra que aprender'
             if r['ya_cumple'] else 'no sale a Colab: ni la escalera ni NSGA-II llegan a norma con estas acciones')
    return r


def factibilidad_de_carpeta(carpeta: Path | str, familia: str) -> dict[str, Any]:
    """La de :func:`factibilidad_obras` con el ``grafo.json`` y el ``parametros.json`` de un dataset de obras."""
    carpeta = Path(carpeta)
    grafo = json.loads((carpeta / 'grafo.json').read_text(encoding='utf-8'))
    datos = json.loads((carpeta / 'parametros.json').read_text(encoding='utf-8'))
    return factibilidad_obras(grafo, datos, familia=familia, por_fases=True)             # 114:RF-167


# ------------------------------------------------------------------ redes sintéticas sorteadas
def red_sintetica(semilla: int, *, sistemas: int | None = None, sets: int | None = None, alimentadores: int | None = None,
                  barras: int | None = None, carga_mw: float | None = None) -> dict[str, Any]:
    """Una red sorteada con sistemas, SET de 60/10 kV con toma declarada y alimentadores con maniobras.

    Cada alimentador sale de su SET por su cabecera, tiene un seccionador a mitad y una maniobra abierta con el siguiente;
    el último de una SET se enlaza con el primero de la siguiente. Los tamaños que no se dan se sortean: ninguna prueba
    fija cuántos alimentadores tiene la red.
    """
    rng = np.random.default_rng(semilla)
    n_sis = sistemas or int(rng.integers(1, 3))
    nodos: dict[str, dict[str, Any]] = {}
    ramas: list[dict[str, Any]] = []
    for s in range(n_sis):
        fuente = f'S{s}'
        nodos[fuente] = {'kv': 60.0, 'fuente': True, 'v_pu': 1.0}
        n_sets = sets or int(rng.integers(1, 3))
        ultimos: list[tuple[str, str]] = []
        for j in range(n_sets):
            alta, baja = f'S{s}T{j}A', f'S{s}T{j}B'
            nodos[alta] = {'kv': 60.0}
            nodos[baja] = {'kv': 10.0}
            ramas.append({'id': f'S{s}T{j}LT', 'clase': 'ElmLne', 'desde': fuente, 'hasta': alta, 'r_ohm': 1.0,
                          'x_ohm': 3.0, 'inom_ka': 0.4, 'km': 10.0, 'cerrada': True})
            ramas.append({'id': f'S{s}T{j}TR', 'clase': 'ElmTr2', 'desde': alta, 'hasta': baja, 'r_ohm': 1.44,
                          'x_ohm': 14.4, 'inom_ka': 0.24, 'u_desde_kv': 60.0, 'u_hasta_kv': 10.0, 'cerrada': True,
                          'toma': {'paso_pct': 1.25, 'posicion': 0, 'neutra': 0, 'lado': 0, 'minimo': -8, 'maximo': 8}})
            n_al = alimentadores or int(rng.integers(1, 4))
            anterior = None
            for k in range(n_al):
                pre = f'S{s}T{j}F{k}'
                n = barras or int(rng.integers(5, 9))
                carga = carga_mw if carga_mw is not None else float(rng.uniform(0.15, 0.45))
                for i in range(n):
                    nodos[f'{pre}N{i}'] = {'kv': 10.0, 'p_mw': carga if i else 0.0, 'q_mvar': carga * 0.6 if i else 0.0}
                ramas.append({'id': f'{pre}CAB', 'clase': 'ElmCoup', 'desde': baja, 'hasta': f'{pre}N0', 'cerrada': True,
                              'alimentador': pre})
                medio = n // 2
                for i in range(n - 1):
                    if i == medio - 1:
                        ramas.append({'id': f'{pre}SEC', 'clase': 'ElmCoup', 'desde': f'{pre}N{i}', 'hasta': f'{pre}N{i + 1}',
                                      'cerrada': True})
                        continue
                    ramas.append({'id': f'{pre}L{i}', 'clase': 'ElmLne', 'desde': f'{pre}N{i}', 'hasta': f'{pre}N{i + 1}',
                                  'r_ohm': 0.5, 'x_ohm': 0.4, 'inom_ka': 0.3, 'km': 1.5, 'cerrada': True})
                fin = f'{pre}N{n - 1}'
                if anterior:
                    ramas.append({'id': f'{pre}ENL', 'clase': 'ElmCoup', 'desde': anterior, 'hasta': fin, 'cerrada': False})
                anterior = fin
            ultimos.append((_ultima(nodos, f'S{s}T{j}F0'), anterior))
        for j in range(1, len(ultimos)):
            ramas.append({'id': f'S{s}T{j}ENLSET', 'clase': 'ElmCoup', 'desde': ultimos[j - 1][1], 'hasta': ultimos[j][0],
                          'cerrada': False})
    return {'nodos': nodos, 'ramas': ramas}


def _ultima(nodos: Mapping[str, Any], prefijo: str) -> str:
    return max((n for n in nodos if n.startswith(prefijo + 'N')), key=lambda n: int(n[len(prefijo) + 1:]))


@dataclass
class Episodio:
    """Un episodio jugado: lo que vio y eligió cada agente en cada paso, para el registro de experiencia (114:RF-11)."""

    pasos: list[dict[str, Any]] = field(default_factory=list)
    resultado: dict[str, Any] = field(default_factory=dict)


def jugar(entorno: EntornoAgente, elegir: Callable[[str, np.ndarray, np.ndarray], int], *, semilla: int | None = None) -> Episodio:
    """Un episodio con la regla ``elegir(agente, observación, máscara)``; devuelve lo jugado y el resultado."""
    obs, _info = entorno.reset(seed=semilla)
    ep = Episodio()
    while entorno.agents:
        acciones = {a: int(elegir(a, obs[a]['observation'], obs[a]['action_mask'])) for a in entorno.agents}
        estado = entorno.state()
        siguiente, recompensas, terminados, truncados, info = entorno.step(acciones)
        ep.pasos.append({'obs': obs, 'acciones': acciones, 'recompensa': next(iter(recompensas.values()), 0.0),
                         'estado': estado, 'siguiente': siguiente, 'siguiente_estado': entorno.state(),
                         'fin': any(terminados.values()) or any(truncados.values()), 'info': info})
        obs = siguiente
    ep.resultado = entorno.resultado('jugado')
    return ep

"""Búsqueda global de obras de todos los alimentadores de un sistema en una sola corrida (118:RF-10 a RF-14).

Chincha (2026-12-15): la escalera subía escalón por escalón y alimentador por alimentador, y cuando el oráculo no podía,
DIgSILENT medía las variantes una a una (unos 10 minutos cada una); tres alimentadores llevaron horas. Aquí un genético
multiobjetivo de pymoo (NSGA-II) elige a la vez las obras de todos los alimentadores que las necesitan:

- un gen por alimentador y familia de obra, con el índice de la opción elegida entre sus candidatas (0 = ninguna). Las
  candidatas las da el llamador: en el flujo real, las variantes de la escalera (``escalera_optima.variantes``) de las
  familias que el diagnóstico deja entrar (118:RF-7);
- la aptitud se calcula en lote: el llamador entrega ``evaluar_lote(selecciones) -> métricas`` (en el flujo real, el
  oráculo) y el problema de pymoo se evalúa una vez por generación, sin reconstruir la red por individuo (RF-12);
- una reparación arregla al individuo que rompe una regla de las obras en vez de descartarlo (RF-11);
- el resultado tiene la forma de la escalera: alternativas por costo, la más barata que cumple hoy y la definitiva al
  horizonte, con el frente de Pareto y el número de evaluaciones (RF-13);
- donde el problema se escribe como programa entero mixto lineal (bancos o transferencias con su efecto lineal en la
  tensión), :func:`cota_highs` da la cota exacta con HiGHS y dice si la elegida queda a más del 5 % (RF-14).

Universal (constitución P13, 118:RF-23): no hay nombres de alimentadores, sistemas ni empresas; las familias de obra son
las claves que da el llamador, y solo ``transferencia`` y la pareja sección/terna tienen regla propia.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Sequence

import numpy as np

#: 118:RF-11: la familia que solo va en un punto de maniobra (098: «solo en interruptor o seccionador»).
FAMILIA_TRANSFERENCIA = 'transferencia'

#: 118:RF-11: familias que no van juntas en el mismo tramo. Una sección nueva y una terna sobre el mismo tramo son dos
#: obras que se excluyen (042: la terna conserva el conductor existente; la sección lo cambia).
INCOMPATIBLES_EN_TRAMO: tuple[frozenset[str], ...] = (frozenset({'seccion', 'terna'}),)

#: Lo que vale un individuo sin flujo (no converge): pérdidas y violación grandes pero finitas, porque pymoo ordena con
#: aritmética y un ``inf`` deja el frente sin distancia de hacinamiento.
_PERDIDAS_SIN_FLUJO = 1e12
_VIOLACION_SIN_FLUJO = 1.0
#: Un «no cumple» con la tensión en regla (sobrecarga, sorteos, valle) sigue siendo infactible: su violación mínima.
_VIOLACION_MINIMA = 1e-3


# --------------------------------------------------------------------------- datos
@dataclass(frozen=True, eq=False)
class Candidata:
    """Una opción de una familia de obra de un alimentador.

    ``obras``: las obras en la forma de la escalera (``Variante.obras``), que el evaluador aplica. ``tramos``: los
    tramos que toca, para la regla sección/terna. ``en_maniobra``: si la transferencia va en un punto de maniobra
    (interruptor o seccionador); ``None`` es que no se sabe, y una transferencia sin saberlo no entra. ``datos``: lo
    demás que necesite el evaluador (en las pruebas, el efecto en la tensión de cada barra).
    """
    nombre: str
    costo_anual: float
    obras: tuple[Mapping[str, Any], ...] = ()
    tramos: tuple[str, ...] = ()
    en_maniobra: bool | None = None
    datos: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, eq=False)
class Familia:
    """Un gen: las candidatas de una familia de obra de un alimentador.

    ``fija``: el índice (desde 1) de la candidata que ya aplicó el operador o que está aprobada; la búsqueda no la quita
    ni la cambia (118:RF-11). ``0`` fija «ninguna»; ``None``, libre.
    """
    alimentador: str
    familia: str
    candidatas: tuple[Candidata, ...]
    fija: int | None = None

    def __post_init__(self) -> None:
        if self.fija is not None and not 0 <= int(self.fija) <= len(self.candidatas):
            raise ValueError(f'{self.alimentador}/{self.familia}: la obra fija {self.fija} no está entre sus '
                             f'{len(self.candidatas)} candidatas')


@dataclass(frozen=True, eq=False)
class Seleccion:
    """Un individuo decodificado: lo que recibe ``evaluar_lote``."""
    genes: tuple[int, ...]
    elegidas: tuple[tuple[str, str, Candidata], ...]          # (alimentador, familia, candidata), en el orden de genes

    @property
    def costo_anual(self) -> float:
        return float(sum(c.costo_anual for _, _, c in self.elegidas))

    def obras(self) -> list[Mapping[str, Any]]:
        """Todas las obras del sistema juntas, como las aplica el oráculo en una sola red."""
        return [o for _, _, c in self.elegidas for o in c.obras]

    def por_alimentador(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for alim, _, c in self.elegidas:
            out.setdefault(alim, []).append(c.nombre)
        return out


@dataclass(frozen=True, eq=False)
class Alternativa:
    """Una selección evaluada, con sus métricas en la forma de la escalera."""
    seleccion: Seleccion
    costo_anual: float
    perdidas_kw: float | None
    v_min: float | None
    cumple: bool
    definitiva: bool | None
    violacion: float
    motivos: tuple[str, ...] = ()

    @property
    def nombre(self) -> str:
        partes = [f'{a}: {c.nombre}' for a, _, c in self.seleccion.elegidas]
        return ' + '.join(partes) if partes else 'sin obras'


@dataclass(frozen=True, eq=False)
class ResultadoBusqueda:
    """118:RF-13: la elegida como hoy, el frente y lo que costó encontrarla."""
    alternativas: tuple[Alternativa, ...]       # las que cumplen, por costo, y la definitiva si no estaba
    mas_barata: Alternativa | None              # la que se aplica: la más barata que cumple hoy
    definitiva: Alternativa | None              # la más barata que cumple al horizonte (si el evaluador lo dice)
    mas_cercana: Alternativa | None             # sin ninguna que cumpla: la de menor violación, sin aplicarla
    frente: tuple[Alternativa, ...]             # no dominadas en costo y pérdidas entre las que cumplen
    evaluaciones: int                           # selecciones distintas que se evaluaron
    llamadas: int                               # veces que se llamó a ``evaluar_lote`` (una por generación)
    generaciones: int
    semilla: int

    def tabla(self) -> list[dict[str, Any]]:
        """Las alternativas con las claves de ``escalera_optima`` (numero, nombre, costo_anual, perdidas_kw,
        definitiva, plazo, elegida), y las obras de cada alimentador."""
        corto = self.mas_barata
        largo = self.definitiva

        def plazo(a: Alternativa) -> str | None:
            if a is corto and a is largo:
                return 'corto y largo plazo'
            return 'corto plazo' if a is corto else 'largo plazo' if a is largo else None

        return [{'numero': i, 'nombre': a.nombre, 'costo_anual': a.costo_anual, 'perdidas_kw': a.perdidas_kw,
                 'v_min': a.v_min, 'definitiva': a.definitiva, 'motivos': list(a.motivos), 'plazo': plazo(a),
                 'por_alimentador': a.seleccion.por_alimentador(), 'elegida': a is corto}
                for i, a in enumerate(self.alternativas, 1)]


# --------------------------------------------------------------------------- codificación y reparación
def decodificar(familias: Sequence[Familia], genes: Iterable[int]) -> Seleccion:
    """Los genes (índice por familia, 0 = ninguna) a la selección que se evalúa."""
    g = tuple(int(x) for x in genes)
    elegidas = tuple((f.alimentador, f.familia, f.candidatas[i - 1]) for f, i in zip(familias, g, strict=True) if i > 0)
    return Seleccion(g, elegidas)


def reparar(familias: Sequence[Familia], genes: Sequence[int],
            incompatibles: Sequence[frozenset[str]] = INCOMPATIBLES_EN_TRAMO) -> list[int]:
    """118:RF-11: el individuo con las reglas de las obras, en lugar de descartarlo.

    En este orden: las fijas vuelven a su valor; una transferencia que no está en un punto de maniobra se quita; y de
    dos obras incompatibles en el mismo tramo (sección y terna) se queda la fija o, si ninguna lo es, la más barata
    (empate: la del primer gen), para que la reparación sea determinista. Dos fijas incompatibles las decidió el operador
    y se dejan las dos.
    """
    g = [int(np.clip(round(float(x)), 0, len(f.candidatas))) for f, x in zip(familias, genes, strict=True)]
    for i, f in enumerate(familias):
        if f.fija is not None:
            g[i] = int(f.fija)
        elif g[i] and f.familia == FAMILIA_TRANSFERENCIA and f.candidatas[g[i] - 1].en_maniobra is not True:
            g[i] = 0
    if not incompatibles:
        return g
    for i in range(len(familias)):
        for j in range(i + 1, len(familias)):
            if not g[i] or not g[j]:
                continue
            fi, fj = familias[i], familias[j]
            if frozenset({fi.familia, fj.familia}) not in incompatibles or fi.familia == fj.familia:
                continue
            ci, cj = fi.candidatas[g[i] - 1], fj.candidatas[g[j] - 1]
            if not set(ci.tramos) & set(cj.tramos):
                continue
            if fi.fija is not None and fj.fija is not None:
                continue
            if fi.fija is not None:
                g[j] = 0
            elif fj.fija is not None:
                g[i] = 0
            elif ci.costo_anual <= cj.costo_anual:
                g[j] = 0
            else:
                g[i] = 0
    return g


def codificar(familias: Sequence[Familia], elegidas: Mapping[tuple[str, str], int]) -> list[int]:
    """Una selección dada por (alimentador, familia) → índice a genes; lo que no se nombra, 0. Sirve para sembrar la
    población con la elegida de la escalera (118:RF-15, en sombra)."""
    return [int(elegidas.get((f.alimentador, f.familia), 0)) for f in familias]


# --------------------------------------------------------------------------- métricas
def _cumple(m: Mapping[str, Any]) -> bool:
    """``cumple`` explícito, o el ``maxima`` de ``Oraculo.evaluar`` (con su ``fraccion`` de sorteos si la hay)."""
    if 'cumple' in m:
        return bool(m['cumple'])
    return bool(m.get('maxima'))


def _definitiva(m: Mapping[str, Any]) -> bool | None:
    if 'definitiva' in m:
        return None if m['definitiva'] is None else bool(m['definitiva'])
    h = m.get('horizonte')
    if isinstance(h, Mapping) and 'definitiva' in h:
        return None if h['definitiva'] is None else bool(h['definitiva'])
    return None


def _num(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if np.isfinite(v) else None


def _alternativa(sel: Seleccion, m: Mapping[str, Any], tension_min: float | None) -> Alternativa:
    cumple = _cumple(m)
    v_min = _num(m.get('v_min'))
    perdidas = _num(m.get('perdidas_kw'))
    costo = _num(m.get('costo_anual'))
    costo = sel.costo_anual if costo is None else costo
    viol = _num(m.get('violacion'))
    if viol is None:
        if v_min is None and not cumple:
            viol = _VIOLACION_SIN_FLUJO                    # sin flujo: lo peor, pero finito
        elif tension_min is not None and v_min is not None:
            viol = max(0.0, float(tension_min) - v_min)
        else:
            viol = 0.0
    if not cumple:
        viol = max(viol, _VIOLACION_MINIMA)
    return Alternativa(sel, float(costo), perdidas, v_min, cumple, _definitiva(m), float(viol),
                       tuple(str(x) for x in (m.get('motivos') or ())))


def _clave_orden(a: Alternativa) -> tuple:
    return (a.costo_anual, a.perdidas_kw if a.perdidas_kw is not None else _PERDIDAS_SIN_FLUJO, a.seleccion.genes)


def _no_dominadas(alts: Sequence[Alternativa]) -> list[Alternativa]:
    """Frente de Pareto en (costo, pérdidas), con orden determinista."""
    pts = [(a.costo_anual, a.perdidas_kw if a.perdidas_kw is not None else _PERDIDAS_SIN_FLUJO) for a in alts]
    out = []
    for i, a in enumerate(alts):
        if not any((pts[j][0] <= pts[i][0] and pts[j][1] <= pts[i][1] and pts[j] != pts[i]) for j in range(len(alts))):
            out.append(a)
    return sorted(out, key=_clave_orden)


# --------------------------------------------------------------------------- búsqueda
def _refinar(familias: Sequence[Familia], memo: Mapping[tuple[int, ...], Alternativa],
             evaluar_genes: Callable[[list[tuple[int, ...]]], list[Alternativa]],
             incompatibles: Sequence[frozenset[str]]) -> bool:
    """Una ronda de búsqueda local desde la más barata que cumple: los vecinos más baratos que cambian un gen, o dos del
    mismo alimentador, en un solo lote. Dice si encontró una más barata que cumple.

    Con genes enteros, el cruce y la mutación de NSGA-II rara vez cambian a la vez los dos genes que hacen falta para
    pasar de una transferencia a un banco del mismo alimentador; en 80 redes sorteadas el genético solo quedó a más del
    5 % del óptimo en 3; con este paso, que cuesta un lote por ronda, las 80 dieron el óptimo exacto (2026-12-15).
    """
    factibles = [a for a in memo.values() if a.cumple]
    if not factibles:
        return False
    mejor = min(factibles, key=_clave_orden)
    g0 = list(mejor.seleccion.genes)
    tope = [len(f.candidatas) for f in familias]
    libres = [i for i, f in enumerate(familias) if f.fija is None]
    vecinos: list[tuple[int, ...]] = []

    def agregar(g: list[int]) -> None:
        t = tuple(reparar(familias, g, incompatibles))
        if t != tuple(g0) and t not in memo and t not in vecinos and decodificar(familias, t).costo_anual < mejor.costo_anual:
            vecinos.append(t)

    for i in libres:
        for v in range(tope[i] + 1):
            if v != g0[i]:
                agregar([*g0[:i], v, *g0[i + 1:]])
    for a, b in itertools.combinations(libres, 2):
        if familias[a].alimentador != familias[b].alimentador:
            continue
        for va in range(tope[a] + 1):
            for vb in range(tope[b] + 1):
                if va != g0[a] and vb != g0[b]:
                    g = list(g0)
                    g[a], g[b] = va, vb
                    agregar(g)
    if not vecinos:
        return False
    return any(a.cumple and _clave_orden(a) < _clave_orden(mejor) for a in evaluar_genes(vecinos))


def buscar(familias: Sequence[Familia],
           evaluar_lote: Callable[[list[Seleccion]], Sequence[Mapping[str, Any]]], *,
           tension_min: float | None = None, tension_como_objetivo: bool = False,
           poblacion: int = 40, generaciones: int = 30, semilla: int = 0, alternativas: int = 3,
           iniciales: Sequence[Sequence[int]] = (), refinar: int = 3,
           incompatibles: Sequence[frozenset[str]] = INCOMPATIBLES_EN_TRAMO) -> ResultadoBusqueda:
    """118:RF-10 a RF-13: elige a la vez las obras de todos los alimentadores con NSGA-II.

    Objetivos: costo anual y pérdidas; la violación de tensión (``tension_min - v_min``, o la ``violacion`` que dé el
    evaluador) va como restricción, o como tercer objetivo con ``tension_como_objetivo``. Cada métrica que devuelve
    ``evaluar_lote`` admite ``cumple`` (o ``maxima``), ``costo_anual`` (si no, la suma de las candidatas),
    ``perdidas_kw``, ``v_min``, ``violacion``, ``definitiva`` (o ``horizonte.definitiva``) y ``motivos``.

    Una selección ya evaluada no se vuelve a pedir; ``evaluar_lote`` se llama una vez por generación con las nuevas.
    ``iniciales``: genes con los que sembrar la población (la elegida de la escalera, en sombra).
    ``refinar``: rondas de búsqueda local tras el genético (:func:`_refinar`), cada una en un lote; 0, sin ellas.
    Misma semilla, mismo resultado.
    """
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import Problem
    from pymoo.core.repair import Repair
    from pymoo.operators.crossover.sbx import SBX
    from pymoo.operators.mutation.pm import PM
    from pymoo.operators.repair.rounding import RoundingRepair
    from pymoo.optimize import minimize

    familias = list(familias)
    if not familias:
        raise ValueError('la búsqueda global necesita al menos una familia de obra con candidatas')
    n = len(familias)
    memo: dict[tuple[int, ...], Alternativa] = {}
    contador = {'llamadas': 0}

    def evaluar_genes(filas: list[tuple[int, ...]]) -> list[Alternativa]:
        nuevas = list(dict.fromkeys(g for g in filas if g not in memo))
        if nuevas:
            sels = [decodificar(familias, g) for g in nuevas]
            contador['llamadas'] += 1
            metricas = list(evaluar_lote(sels))
            if len(metricas) != len(sels):
                raise ValueError(f'evaluar_lote devolvió {len(metricas)} métricas para {len(sels)} selecciones')
            for g, s, m in zip(nuevas, sels, metricas, strict=True):
                memo[g] = _alternativa(s, m or {}, tension_min)
        return [memo[g] for g in filas]

    class _Reparacion(Repair):
        def _do(self, problem, X, **kwargs):
            return np.array([reparar(familias, x, incompatibles) for x in X], dtype=int)

    class _Problema(Problem):
        def __init__(self) -> None:
            super().__init__(n_var=n, n_obj=3 if tension_como_objetivo else 2,
                             n_ieq_constr=0 if tension_como_objetivo else 1,
                             xl=np.zeros(n), xu=np.array([len(f.candidatas) for f in familias], dtype=float),
                             vtype=int, elementwise=False)

        def _evaluate(self, X, out, *args, **kwargs):
            filas = [tuple(int(v) for v in reparar(familias, x, incompatibles)) for x in X]
            alts = evaluar_genes(filas)
            perd = [a.perdidas_kw if a.perdidas_kw is not None else _PERDIDAS_SIN_FLUJO for a in alts]
            F = [[a.costo_anual, p] for a, p in zip(alts, perd, strict=True)]
            if tension_como_objetivo:
                F = [f + [a.violacion] for f, a in zip(F, alts, strict=True)]
            else:
                out['G'] = np.array([[a.violacion] for a in alts], dtype=float)
            out['F'] = np.array(F, dtype=float)

    # La población inicial: las semillas que dé el llamador, «sin obras» (con las fijas) y el resto sorteado con la
    # semilla del trabajo; todas reparadas y sin repetir.
    rng = np.random.default_rng(semilla)
    xu = np.array([len(f.candidatas) for f in familias])
    filas: list[tuple[int, ...]] = []
    for g in [*iniciales, [0] * n]:
        t = tuple(reparar(familias, list(g), incompatibles))
        if t not in filas:
            filas.append(t)
    intentos = 0
    while len(filas) < poblacion and intentos < 50 * poblacion:
        intentos += 1
        t = tuple(reparar(familias, list(rng.integers(0, xu + 1)), incompatibles))
        if t not in filas:
            filas.append(t)
    X0 = np.array(filas, dtype=int)

    algoritmo = NSGA2(pop_size=len(X0), sampling=X0,
                      crossover=SBX(prob=0.9, eta=15, vtype=float, repair=RoundingRepair()),
                      mutation=PM(eta=20, vtype=float, repair=RoundingRepair()),
                      repair=_Reparacion(), eliminate_duplicates=True)
    minimize(_Problema(), algoritmo, ('n_gen', int(generaciones)), seed=int(semilla), verbose=False)
    for _ in range(max(int(refinar), 0)):
        if not _refinar(familias, memo, evaluar_genes, incompatibles):
            break

    todas = sorted(memo.values(), key=_clave_orden)
    factibles = [a for a in todas if a.cumple]
    mas_barata = factibles[0] if factibles else None
    llegan = [a for a in factibles if a.definitiva]
    definitiva = llegan[0] if llegan else None
    elegidas = factibles[:max(int(alternativas), 1)]
    if definitiva is not None and definitiva not in elegidas:
        elegidas.append(definitiva)
    cercana = None
    if not factibles and todas:
        cercana = min(todas, key=lambda a: (a.violacion, *_clave_orden(a)))
    return ResultadoBusqueda(tuple(elegidas), mas_barata, definitiva, cercana, tuple(_no_dominadas(factibles)),
                             evaluaciones=len(memo), llamadas=contador['llamadas'],
                             generaciones=int(generaciones), semilla=int(semilla))


# --------------------------------------------------------------------------- cota exacta
@dataclass(frozen=True)
class OpcionLineal:
    """Una opción del programa entero mixto: bancos o una transferencia con efecto lineal en la tensión.

    ``efecto``: barra → subida de la tensión (p.u.) por unidad (sensibilidad dada). ``grupo``: las opciones del mismo
    grupo se excluyen (las candidatas de un mismo gen). ``maximo``: unidades (módulos de banco); 1, sí o no.
    """
    nombre: str
    costo: float
    efecto: Mapping[str, float]
    grupo: str | None = None
    maximo: int = 1
    minimo: int = 0                     # 1 en una obra fija: ya está y no se quita


def cota_highs(opciones: Sequence[OpcionLineal], tension_base: Mapping[str, float], tension_min: float, *,
               costo_elegida: float | None = None, tolerancia: float = 0.05) -> dict[str, Any]:
    """118:RF-14: la cota exacta con HiGHS del problema lineal y si la elegida del genético está a más del 5 %.

    min Σ costo·x  s.a.  base[b] + Σ efecto[b]·x ≥ tension_min para cada barra;  Σ x del grupo ≤ 1;  0 ≤ x ≤ máximo,
    entero. Devuelve ``cota`` (``None`` si no hay solución), ``elegidas`` (nombre → unidades), ``estado`` y, con
    ``costo_elegida``, ``brecha`` (relativa) y ``a_mas_de_la_tolerancia``.
    """
    import highspy

    h = highspy.Highs()
    h.setOptionValue('output_flag', False)
    inf = highspy.kHighsInf
    for o in opciones:
        h.addCol(float(o.costo), float(max(int(o.minimo), 0)), float(max(int(o.maximo), int(o.minimo), 0)), 0, np.array([], dtype=np.int32),
                 np.array([], dtype=float))
    if opciones:
        idx = np.arange(len(opciones), dtype=np.int32)
        h.changeColsIntegrality(len(opciones), idx,
                                np.array([highspy.HighsVarType.kInteger] * len(opciones)))
    for barra in sorted(tension_base):
        cols = [(j, float(o.efecto.get(barra, 0.0))) for j, o in enumerate(opciones) if o.efecto.get(barra)]
        falta = float(tension_min) - float(tension_base[barra])
        if not cols:
            if falta > 1e-12:
                return {'cota': None, 'elegidas': {}, 'estado': 'infactible', 'brecha': None,
                        'a_mas_de_la_tolerancia': None}
            continue
        h.addRow(falta, inf, len(cols), np.array([c[0] for c in cols], dtype=np.int32),
                 np.array([c[1] for c in cols], dtype=float))
    grupos: dict[str, list[int]] = {}
    for j, o in enumerate(opciones):
        if o.grupo is not None:
            grupos.setdefault(o.grupo, []).append(j)
    # Las opciones de un grupo se excluyen (una candidata por gen). Una de varias unidades (módulos de banco) se elige con
    # un indicador binario aparte, x ≤ máximo·y: con Σx ≤ 1, el banco de dos módulos quedaba fuera de la cota.
    n_cols = len(opciones)
    for g in sorted(grupos):
        js = grupos[g]
        if len(js) < 2:
            continue
        indicadores = []
        for j in js:
            maximo = max(int(opciones[j].maximo), int(opciones[j].minimo), 0)
            if maximo <= 1:
                indicadores.append(j)
                continue
            h.addCol(0.0, 0.0, 1.0, 0, np.array([], dtype=np.int32), np.array([], dtype=float))
            y = n_cols
            n_cols += 1
            h.changeColsIntegrality(1, np.array([y], dtype=np.int32), np.array([highspy.HighsVarType.kInteger]))
            h.addRow(-inf, 0.0, 2, np.array([j, y], dtype=np.int32), np.array([1.0, -float(maximo)]))
            indicadores.append(y)
        h.addRow(-inf, 1.0, len(indicadores), np.array(indicadores, dtype=np.int32), np.ones(len(indicadores)))
    h.run()
    estado = h.modelStatusToString(h.getModelStatus())
    if h.getModelStatus() != highspy.HighsModelStatus.kOptimal:
        return {'cota': None, 'elegidas': {}, 'estado': estado, 'brecha': None, 'a_mas_de_la_tolerancia': None}
    x = list(h.getSolution().col_value)[:len(opciones)] if opciones else []
    cota = float(sum(o.costo * round(v) for o, v in zip(opciones, x, strict=True)))
    elegidas = {o.nombre: int(round(v)) for o, v in zip(opciones, x, strict=True) if round(v) > 0}
    brecha = fuera = None
    if costo_elegida is not None:
        brecha = (float(costo_elegida) - cota) / cota if cota > 0 else (0.0 if costo_elegida <= 1e-9 else float('inf'))
        fuera = brecha > float(tolerancia)
    return {'cota': cota, 'elegidas': elegidas, 'estado': estado, 'brecha': brecha, 'a_mas_de_la_tolerancia': fuera}


def opciones_lineales(familias: Sequence[Familia], clave_efecto: str = 'efecto') -> list[OpcionLineal]:
    """Las candidatas con efecto lineal (``datos[clave_efecto]``: barra → p.u.) como opciones de :func:`cota_highs`,
    un grupo por gen. Las fijas entran con su única opción (cota = costo de las fijas + lo que falta)."""
    out = []
    for f in familias:
        grupo = f'{f.alimentador}/{f.familia}'
        for i, c in enumerate(f.candidatas, 1):
            if f.fija is not None and i != f.fija:
                continue
            efecto = c.datos.get(clave_efecto)
            if efecto is None:
                continue
            if f.familia == FAMILIA_TRANSFERENCIA and c.en_maniobra is not True and f.fija is None:
                continue
            out.append(OpcionLineal(f'{grupo}/{c.nombre}', float(c.costo_anual), dict(efecto), grupo,
                                    minimo=1 if f.fija is not None else 0))
    return out


# --------------------------------------------------------------------------- el oráculo como evaluador
def cumple_como_la_escalera(m: Mapping[str, Any], cumplimiento: float) -> bool:
    """118:RF-12, RF-13: el mismo «cumple» de ``escalera_optima.elegir``: la máxima, la fracción de sorteos pedida y el
    valle no en contra. La búsqueda y la escalera deben decir lo mismo de una misma variante; con solo la máxima, la
    búsqueda daría por buenas variantes que la escalera rechaza por sus sorteos (los falsos factibles por «sorteos»
    de la concordancia de la 082, 39 de 64 en la versión 2026-12-09.5)."""
    if not m.get('maxima') or m.get('valle') is False:
        return False
    # Sin sorteos no hay «cumple»: ``elegir`` pide ``(fraccion or 0) >= cumplimiento``. El oráculo de services daba por
    # buena una variante cuya cadena de Markov no se pudo armar (``fraccion`` en ``None``) y DIgSILENT la rechazaba por
    # sus sorteos (118 T9, 2026-12-15).
    fraccion = m.get('fraccion')
    return fraccion is not None and float(fraccion) >= float(cumplimiento)


def evaluador_de_oraculo(oraculo: Any, k: int, p: Any, factores: Sequence[float] = (), alimentador: str | None = None,
                         valle: Mapping[str, Any] | None = None) -> Callable[[Sequence[Seleccion]], list[dict]]:
    """118:RF-12: ``evaluar_lote`` de :func:`buscar` sobre ``Oraculo.evaluar_lote``: una llamada por generación, con las
    obras de todos los alimentadores de cada selección juntas, y ``cumple`` con el criterio de la escalera."""
    def evaluar_lote(selecciones: Sequence[Seleccion]) -> list[dict]:
        medidas = oraculo.evaluar_lote([sel.obras() for sel in selecciones], k, p, factores, alimentador, valle)
        return [{**m, 'cumple': cumple_como_la_escalera(m, p.cumplimiento)} for m in medidas]
    return evaluar_lote

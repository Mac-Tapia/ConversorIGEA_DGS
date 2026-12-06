"""Entorno multiagente de obras y sus controles, para el piloto MADRL (spec 074).

La revisión del 2026-11-02 no halló MADRL público para planificar obras, y podría no superar a NSGA-II ni a
la escalera. Por eso se mide primero: el entorno, la máscara y los controles existen antes que el
aprendizaje, y una puerta decide si este sigue. Cada alimentador es un agente; comparten recompensa porque
un alimentador alivia a otro al repartir carga en una misma SET.

La física es el barrido radial del oráculo: rápida, pero sin confirmar. Nada de aquí escribe en DIgSILENT.
"""
from __future__ import annotations

import copy
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

# 113:RF-47: la puerta vive en el dominio para que el estudio de Colab la aplique igual; aquí se sigue ofreciendo.
from ..dominio.puerta_obras import (
    puerta_del_aprendizaje,  # noqa: F401 - la importan madrl_puerta y las pruebas
)
from .digital_twin.oraculo import ModeloRadial, muestra

#: La acción 0 de cada agente: no hacer nada.
NINGUNA = 0
#: Lo que baja un multiplicador en un episodio que cumple.
_HOLGURA = 0.01
#: El orden de los multiplicadores de Lagrange en las observaciones y en ``metricas.csv`` (074:RF-32, RF-33).
ORDEN_LAGRANGE = ('subtension', 'sobretension', 'sobrecarga')


class EntornoError(ValueError):
    """Un grafo o unos parámetros con los que no se puede plantear el piloto."""


@dataclass(frozen=True)
class ParametrosObras:
    """Límites y costos, siempre declarados: sin valor por defecto de ninguna empresa."""

    tension_min_pu: float
    tension_max_pu: float
    cargabilidad_max_pct: float
    banco_mvar: float
    costo_banco: float
    costo_terna_km: float | None = None
    candidatos: int = 8
    max_bancos: int = 3
    max_pasos: int = 8
    #: 114:RF-73: ``(clase, código)`` de los módulos estándar del catálogo vigente
    #: (``aplicacion/modulos_estandar.CatalogoObras.pares``). Con ellos, el agente solo ofrece y aplica esas clases; una
    #: obra de otra clase se rechaza. Vacío, como antes (los pilotos de la 074 sin catálogo).
    modulos: tuple[tuple[str, str], ...] = ()
    #: 114:RF-74: el entregable cuya metodología dio los límites y los costos, y sus citas (``normativa:<acto>#<clave>``).
    entregable: str = ''
    citas: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        # Colab recibe los parámetros por JSON (``asdict``): las tuplas vuelven como listas y se normalizan aquí.
        object.__setattr__(self, 'modulos', tuple((str(t), str(c)) for t, c in (self.modulos or ())))
        object.__setattr__(self, 'citas', tuple(str(c) for c in (self.citas or ())))

    def modulo_de(self, tipo: str) -> str | None:
        """El código del módulo de ``tipo``; ``None`` si el catálogo no lo trae o no hay catálogo."""
        return next((c for t, c in self.modulos if t == tipo), None)


@dataclass(frozen=True)
class Accion:
    tipo: str
    elemento: str
    costo: float
    #: 114:RF-73: el código del módulo estándar de la obra; vacío sin catálogo.
    modulo: str = ''


@dataclass(frozen=True)
class Evaluacion:
    """Lo que dice la física de un estado: las violaciones se miden, no se suponen."""

    subtension: float
    sobretension: float
    sobrecarga: float
    vm_min: float

    @property
    def en_norma(self) -> bool:
        return self.subtension == 0 and self.sobretension == 0 and self.sobrecarga == 0


def cargas_de_rama(m, v: np.ndarray, th: np.ndarray) -> dict[str, float]:
    """La carga en % de cada rama, sumando las corrientes aguas abajo en el árbol de cada fuente.

    Dividir la caída entre la impedancia daba SM298 con un tramo al 202 % que DIgSILENT mide al 20 %: el
    oráculo sube a un mínimo la impedancia de los tramos cortos, y la caída ya no corresponde a esa z.
    """
    n = len(m.ids)
    vecinos: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for k in range(m.aristas.shape[1]):
        vecinos[m.aristas[0, k]].append((int(m.aristas[1, k]), k))
    padre, por = [-1] * n, [-1] * n
    visto, orden = [False] * n, []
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
    fasor = np.where(v > 0, v, 1.0) * np.exp(1j * th)
    corriente = np.conj(m.s_carga / fasor)
    cargas: dict[str, float] = {}
    for u in reversed(orden):
        if padre[u] >= 0:
            corriente[padre[u]] += corriente[u]
            if m.inom[por[u]] > 0:
                cargas[m.ramas[por[u]]] = 100 * abs(corriente[u]) / m.inom[por[u]]
    return cargas


def tramos_de_media(m) -> set[str]:
    """074:RF-18: las ramas entre dos barras del mismo nivel de media (1 kV o más): los tramos que una obra de la
    escalera corrige. Un transformador une dos niveles; su sobrecarga es de las specs 020 y 101.

    El 2026-11-30, en las seis redes de la puerta, las sobrecargas sin obra posible eran de transformadores de SED (en la
    red de entrenamiento, cuatro, al 644, 630, 101 y 101 %): ni NSGA-II ni la política podían llegar a la norma."""
    kv = 10 ** m.x[:, 0]
    tramos = set()
    for k in range(0, m.aristas.shape[1], 2):
        i, j = int(m.aristas[0, k]), int(m.aristas[1, k])
        if kv[i] >= 1 and abs(kv[i] - kv[j]) <= 0.01 * max(kv[i], kv[j]):
            tramos.add(m.ramas[k])
    return tramos


def evaluar_zonas(grafo: Mapping[str, Any], p: ParametrosObras,
                  zonas: Mapping[str, set[str]] | None = None) -> tuple[Evaluacion, dict[str, Evaluacion]]:
    """Toda la red y cada zona con un solo flujo (074:RF-1).

    En un sistema, cada agente pedía su flujo: con los 30 alimentadores de Chincha eran 30 flujos de 0,7 s por paso.
    """
    m = muestra(grafo)
    r = ModeloRadial().predecir(grafo)
    return evaluar_flujo(m, np.asarray(r['v']), np.asarray(r['theta']), p, zonas)


def evaluar_flujo(m, v: np.ndarray, th: np.ndarray, p: ParametrosObras,
                  zonas: Mapping[str, set[str]] | None = None) -> tuple[Evaluacion, dict[str, Evaluacion]]:
    """Lo mismo que ``evaluar_zonas`` con un flujo ya resuelto, venga de quien venga.

    El agente de la 114 evalúa sus pasos con el oráculo PINN o con el motor abierto, no solo con el barrido radial:
    la medida de las violaciones tiene que ser la misma con cualquiera de ellos (114:RF-4).
    """
    kv = 10 ** m.x[:, 0]
    # Una barra sin fuente sale con 0 p.u.: no es una subtensión, es una isla (spec 024).
    medible = (kv >= 1) & (v > 0) & ~m.fuente
    cargas = cargas_de_rama(m, v, th)
    origen_de_rama = {m.ramas[k]: m.ids[m.aristas[0, k]] for k in range(0, m.aristas.shape[1], 2)}
    # 074:RF-18: solo los tramos de media, como la escalera (042), que mide la carga de los tramos y no la de las SED.
    de_media = tramos_de_media(m)
    exceso = {rama: max(c - p.cargabilidad_max_pct, 0.0) for rama, c in cargas.items() if rama in de_media}

    def medir(dentro: np.ndarray, nodos: set[str] | None) -> Evaluacion:
        sel = dentro & medible
        if not sel.any():
            return Evaluacion(0.0, 0.0, 0.0, 1.0)
        sobre = sum(x for rama, x in exceso.items() if nodos is None or origen_de_rama.get(rama) in nodos)
        return Evaluacion(float(np.maximum(p.tension_min_pu - v[sel], 0).sum()),
                          float(np.maximum(v[sel] - p.tension_max_pu, 0).sum()), float(sobre), float(v[sel].min()))

    total = medir(np.ones(len(m.ids), dtype=bool), None)
    por = {z: medir(np.array([n in nodos for n in m.ids]), set(nodos)) for z, nodos in (zonas or {}).items()}
    return total, por


def evaluar_grafo(grafo: Mapping[str, Any], p: ParametrosObras, nodos: set[str] | None = None) -> Evaluacion:
    """Suma de lo que cada barra de media y cada rama se pasa de su límite (074:RF-1)."""
    if nodos is None:
        return evaluar_zonas(grafo, p)[0]
    return evaluar_zonas(grafo, p, {'_': set(nodos)})[1]['_']


def fidelidad(grafo: Mapping[str, Any], tensiones: Mapping[str, float], cargas: Mapping[str, float], *,
              max_error_pu: float = 0.01, max_error_carga_pct: float = 10.0, peor_carga_pct: float = 25.0) -> dict[str, Any]:
    """Si el entorno reproduce lo que midió DIgSILENT en esa misma red (074:RF-7).

    Una política que aprende contra una física equivocada aprende a resolver otra red: un alimentador daba una mínima
    muy por encima de la que mide DIgSILENT. Sin medida comparable, tampoco pasa. El peor error también cuenta:
    SM298 tiene 0,9 % de error medio y una rama a 245 %, y una obra se decide por esa rama, no por la media.
    """
    m = muestra(grafo)
    r = ModeloRadial().predecir(grafo)
    v, th = np.asarray(r['v']), np.asarray(r['theta'])
    dv = [abs(v[i] - tensiones[n]) for i, n in enumerate(m.ids) if v[i] > 0 and (tensiones.get(n) or 0) > 0]
    propias = cargas_de_rama(m, v, th)
    dc = [abs(c - cargas[rama]) for rama, c in propias.items() if cargas.get(rama) is not None]
    if not dv or not dc:
        return {'vale': False, 'motivo': 'no hay medidas de DIgSILENT que comparar en esta red'}
    error_v, error_c = float(np.mean(dv)), float(np.mean(dc))
    peor = float(np.max(dc))
    vale = error_v <= max_error_pu and error_c <= max_error_carga_pct and peor <= peor_carga_pct
    return {'vale': vale, 'error_tension_pu': error_v, 'error_tension_max_pu': float(np.max(dv)), 'error_carga_pct': error_c,
            'error_carga_max_pct': peor, 'barras': len(dv), 'ramas': len(dc),
            'motivo': 'el entorno reproduce lo medido' if vale else
            f'error medio {error_v:.4f} p.u. y {error_c:.1f} % de carga, peor rama {peor:.0f} %: sobre lo admitido'}


def zonas_por_fuente(grafo: Mapping[str, Any]) -> dict[str, list[str]]:
    """Las barras que alimenta cada fuente, en ramas cerradas: un agente por zona (074:RF-1).

    Se deduce de la red y no de una tabla de alimentadores, para valer con cualquier empresa. Varias
    cabeceras bajo una misma red externa quedan como un solo agente.
    """
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    vistos: set[str] = set()
    zonas: dict[str, list[str]] = {}
    for fuente in sorted(n for n, d in nodos.items() if d.get('fuente')):
        if fuente in vistos:
            continue
        pila, zona = [fuente], []
        vistos.add(fuente)
        while pila:
            u = pila.pop()
            zona.append(u)
            for w in vecinos.get(u, []):
                if w not in vistos:
                    vistos.add(w)
                    pila.append(w)
        zonas[fuente] = sorted(zona)
    return zonas


def zonas_por_alimentador(grafo: Mapping[str, Any]) -> dict[str, list[str]]:
    """Las barras de cada alimentador de un sistema: lo que cuelga de su cabecera (074:RF-11).

    La cabecera es el interruptor del alimentador en su SET (spec 022): el primer acoplador al bajar desde la fuente.
    En Chincha da 30 y en Nasca 18, los alimentadores de sus proyectos. Las barras de la SET, antes de las cabeceras,
    no son de ningún agente. Sin acopladores, cada fuente es un alimentador.

    074:RF-21: los acopladores son cabeceras solo si antes de ellos no hay carga (son las barras de la SET); si la hay,
    la fuente ya es la cabecera de su alimentador y los acopladores son sus seccionadores: toda ella es uno.
    CA101_CHN102 (2026-11-30), un proyecto de dos alimentadores cuya fuente es la cabecera de cada uno, salía con 44:
    uno por seccionador, con las SED entre la fuente y el primero sin agente.
    """
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[tuple[str, str, str]]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append((r['hasta'], r.get('clase', ''), str(r['id'])))
            vecinos.setdefault(r['hasta'], []).append((r['desde'], r.get('clase', ''), str(r['id'])))
    zonas: dict[str, list[str]] = {}
    visto: set[str] = set()
    for fuente in sorted(n for n, d in nodos.items() if d.get('fuente')):
        if fuente in visto:
            continue
        visto.add(fuente)
        antes = set(zonas)
        pila: list[tuple[str, str | None]] = [(fuente, None)]
        sin_cabecera = [fuente]
        while pila:
            u, zona = pila.pop()
            for w, clase, ident in vecinos.get(u, []):
                if w in visto:
                    continue
                visto.add(w)
                nueva = zona or (ident if clase == 'ElmCoup' else None)
                if nueva:
                    zonas.setdefault(nueva, []).append(w)
                else:
                    sin_cabecera.append(w)
                pila.append((w, nueva))
        propias = [z for z in zonas if z not in antes]
        # 074:RF-21: con carga antes de los acopladores, la fuente es la cabecera y ellos, sus seccionadores.
        con_carga = any(float((nodos.get(n) or {}).get('p_mw') or 0) > 0 for n in sin_cabecera)
        if not propias or con_carga:                              # una fuente sin cabeceras: toda ella es un alimentador
            zonas[fuente] = sin_cabecera + [n for z in propias for n in zonas.pop(z)]
    return {z: sorted(n) for z, n in zonas.items()}


def candidatos_de(grafo: Mapping[str, Any], nodos: set[str], p: ParametrosObras, *, flujo: tuple | None = None) -> list[Accion]:
    """Las obras que puede elegir un agente: un espacio fijo, para que política y NSGA-II vean lo mismo.

    Los bancos van en las barras de menor tensión, repartidas a lo largo de la lista. La terna exige el
    metrado de su rama y un costo declarado: sin ellos no se ofrece, y no se supone un largo (072:RF-15).
    ``flujo``: ``(muestra, tensiones, ángulos)`` ya calculados, para no repetirlos por cada alimentador de un sistema.

    074:RF-19: las ternas, primero los tramos sobrecargados, de más a menos carga; después los de mayor resistencia. El
    2026-11-30 ninguno de los sobrecargados de las cinco redes no vistas era candidato.
    """
    if flujo is not None and len(flujo) == 3:
        m, v, th = flujo
    else:
        r = ModeloRadial().predecir(grafo)
        m, v, th = (flujo[0] if flujo is not None else muestra(grafo)), np.asarray(r['v']), np.asarray(r['theta'])
    kv = 10 ** m.x[:, 0]
    barras = [i for i, n in enumerate(m.ids) if n in nodos and kv[i] >= 1 and v[i] > 0 and not m.fuente[i]]
    barras.sort(key=lambda i: (v[i], m.ids[i]))
    paso = max(len(barras) // max(p.candidatos, 1), 1)
    # 114:RF-73: con catálogo, solo las clases de obra con módulo estándar vigente, y cada acción con su módulo.
    con_catalogo = bool(p.modulos)
    acciones = ([Accion('banco', m.ids[i], p.costo_banco, p.modulo_de('banco') or '')
                 for i in barras[::paso][:p.candidatos]] if not con_catalogo or p.modulo_de('banco') else [])
    if p.costo_terna_km is not None and (not con_catalogo or p.modulo_de('terna')):
        ramas = [r for r in grafo.get('ramas') or []
                 if r.get('clase') == 'ElmLne' and r.get('desde') in nodos and r.get('km') and r.get('cerrada', True)]
        carga = cargas_de_rama(m, np.asarray(v), np.asarray(th))
        exceso = {k: c for k, c in carga.items() if c > p.cargabilidad_max_pct}
        ramas.sort(key=lambda r: (-exceso.get(str(r['id']), 0.0), -float(r.get('r_ohm') or 0), str(r['id'])))
        acciones += [Accion('terna', str(r['id']), float(r['km']) * p.costo_terna_km, p.modulo_de('terna') or '')
                     for r in ramas[:p.candidatos]]
    return acciones


def aplicar(grafo: dict[str, Any], accion: Accion, p: ParametrosObras) -> None:
    """Una obra sobre el grafo: el banco resta reactiva; la terna en paralelo reparte impedancia y corriente.

    114:RF-72, RF-73: con catálogo, una obra cuya clase no tiene módulo estándar, o con otro módulo que el del catálogo,
    se rechaza: el agente no inventa obras fuera de la Base de Datos de Módulos Estándar vigente."""
    if p.modulos:
        codigo = p.modulo_de(accion.tipo)
        if codigo is None:
            raise EntornoError(f'obra fuera del catálogo de módulos estándar: {accion.tipo} '
                               f'(el catálogo trae {", ".join(t for t, _c in p.modulos)})')
        if accion.modulo and accion.modulo != codigo:
            raise EntornoError(f'la obra {accion.tipo} lleva el módulo {accion.modulo} y el catálogo dice {codigo}')
    if accion.tipo == 'banco':
        nodo = grafo['nodos'][accion.elemento]
        nodo['q_mvar'] = float(nodo.get('q_mvar') or 0.0) - p.banco_mvar
    elif accion.tipo == 'terna':
        rama = next(r for r in grafo['ramas'] if str(r['id']) == accion.elemento)
        rama['r_ohm'], rama['x_ohm'] = float(rama.get('r_ohm') or 0) / 2, float(rama.get('x_ohm') or 0) / 2
        rama['inom_ka'] = float(rama.get('inom_ka') or 0) * 2
    else:
        raise EntornoError(f'obra desconocida: {accion.tipo}')


@dataclass
class Lagrange:
    """Las penalidades que se aprenden (074:RF-4): suben mientras se incumple y bajan al cumplir.

    Lo que el agente no aprende es la recompensa: si eligiera sus penalidades, le bastaría con bajarlas.

    074:RF-32: tasa 0,01 y tope 10. En la corrida de Colab bdb72a42 (2026-12-03) el de sobrecarga llegó a 43,4 con tasa
    0,05 y sin tope: la penalidad final crecía más que cualquier obra y la PPO divergió.
    """

    tasa: float = 0.01
    tope: float = 10.0
    multiplicadores: dict[str, float] = field(default_factory=lambda: {'subtension': 1.0, 'sobretension': 1.0, 'sobrecarga': 1.0})

    def penalidad(self, e: Evaluacion) -> float:
        return sum(lam * getattr(e, k) for k, lam in self.multiplicadores.items())

    def actualizar(self, e: Evaluacion) -> None:
        for k, lam in self.multiplicadores.items():
            self.multiplicadores[k] = min(max(lam + self.tasa * (getattr(e, k) - _HOLGURA), 0.0), self.tope)

    def vector(self) -> list[float]:
        """074:RF-32, 114:RF-64: los tres multiplicadores sobre su tope, en su orden fijo: lo que ve la política."""
        return [self.multiplicadores.get(k, 0.0) / self.tope for k in ORDEN_LAGRANGE]


class EntornoObras:
    """Un agente por alimentador, pasos simultáneos y recompensa compartida (074:RF-1, RF-2, RF-4)."""

    def __init__(self, grafo: Mapping[str, Any], zonas: Mapping[str, Sequence[str]], p: ParametrosObras,
                 lagrange: Lagrange | None = None, escala_costo: float | None = None) -> None:
        if not zonas:
            raise EntornoError('El piloto necesita al menos un alimentador con sus barras.')
        self.original, self.p = grafo, p
        self.zonas = {a: set(n) for a, n in zonas.items()}
        self.lagrange = lagrange or Lagrange()
        r = ModeloRadial().predecir(grafo)
        flujo = (muestra(grafo), np.asarray(r['v']), np.asarray(r['theta']))
        self.acciones = {a: candidatos_de(grafo, n, p, flujo=flujo) for a, n in self.zonas.items()}
        self.escala = escala_costo or max(p.costo_banco, 1.0)
        self.presupuesto = max(sum(x.costo for lista in self.acciones.values() for x in lista) / self.escala, 1.0)
        #: Pasos por episodio: ``max_pasos`` es por agente cuando las obras van de una en una (``EntornoPlano``).
        self.limite_pasos = p.max_pasos
        self.reiniciar()
        self.inicial = self.estado

    def _medir(self) -> None:
        self.estado, self.por_zona = evaluar_zonas(self.grafo, self.p, self.zonas)

    def reiniciar(self) -> None:
        self.grafo = copy.deepcopy(dict(self.original))
        self.hechas: dict[str, set[int]] = {a: set() for a in self.zonas}
        self.costo = 0.0
        self.pasos = 0
        self._medir()

    def mascara(self, agente: str) -> np.ndarray:
        """Qué puede elegir un agente: la acción 0 siempre; una obra, solo si hay problemas en su zona."""
        acciones = self.acciones[agente]
        m = np.zeros(len(acciones) + 1, dtype=bool)
        m[NINGUNA] = True
        if self.por_zona[agente].en_norma:
            return m                                                     # obras solo si hay problemas
        hechas = self.hechas[agente]
        bancos = sum(acciones[i].tipo == 'banco' for i in hechas)
        libres = [i for i in range(len(acciones)) if i not in hechas]
        quedan_bancos = bancos < self.p.max_bancos and any(acciones[i].tipo == 'banco' for i in libres)
        for i in libres:
            if acciones[i].tipo == 'banco':
                m[i + 1] = quedan_bancos
            else:
                m[i + 1] = not quedan_bancos                             # la escalera: primero los bancos
        return m

    def paso(self, elegidas: Mapping[str, int]) -> tuple[float, bool]:
        """Aplica una acción por agente; devuelve la recompensa común y si terminó el episodio."""
        gasto = 0.0
        mascaras = {a: self.mascara(a) for a in elegidas}
        for agente, indice in elegidas.items():
            if indice == NINGUNA:
                continue
            if not mascaras[agente][indice]:
                raise EntornoError(f'{agente}: la acción {indice} está fuera de su máscara')
            accion = self.acciones[agente][indice - 1]
            aplicar(self.grafo, accion, self.p)
            self.hechas[agente].add(indice - 1)
            gasto += accion.costo
        self.costo += gasto
        self.pasos += 1
        self._medir()
        fin = self.estado.en_norma or self.pasos >= self.limite_pasos or not gasto
        # La violación se cobra una vez, por cómo queda la red. Cobrada en cada paso, cada obra alargaba el
        # episodio y sumaba castigo: MaskablePPO aprendió a terminar sin hacer nada, con el multiplicador en 27.
        return -gasto / self.escala - (self.penalidad_final() if fin else 0.0), fin

    def relativa(self) -> Evaluacion:
        """Lo que queda de cada violación frente a la inicial: las sumas en p.u. no se comparan con un costo."""
        def parte(ahora: float, inicio: float) -> float:
            return ahora / inicio if inicio else 0.0

        return Evaluacion(parte(self.estado.subtension, self.inicial.subtension),
                          parte(self.estado.sobretension, self.inicial.sobretension),
                          parte(self.estado.sobrecarga, self.inicial.sobrecarga), self.estado.vm_min)

    def penalidad_final(self) -> float:
        """Dejar el problema entero cuesta al menos todas las obras: si no, rendirse sale más barato que arreglar.

        Con la violación en p.u., dejar la red fuera de norma costaba 2,6 y arreglarla, 5. El cargo fijo es
        porque la puerta pide norma, sin términos medios: en proporción a lo que falta, MaskablePPO se quedaba
        en 0,9472 p.u. con un banco menos.
        """
        if self.estado.en_norma:
            return 0.0
        return self.presupuesto * (1.0 + self.lagrange.penalidad(self.relativa()))

    def obras(self) -> list[str]:
        return sorted(f'{a}:{self.acciones[a][i].tipo}:{self.acciones[a][i].elemento}' for a, h in self.hechas.items() for i in h)


class EntornoPlano:
    """Una obra por paso en un espacio fijo: la forma que pide MaskablePPO, el control del piloto (074:RF-9).

    No depende de ninguna biblioteca de aprendizaje; el adaptador a gymnasium vive en la herramienta. La
    acción 0 termina el episodio; las penalidades se actualizan al terminar, con el estado final.
    """

    def __init__(self, entorno: EntornoObras) -> None:
        self.e = entorno
        # Una obra por paso: un sistema de 30 alimentadores necesita más pasos que uno solo.
        entorno.limite_pasos = entorno.p.max_pasos * len(entorno.zonas)
        self.todas = [(a, i + 1) for a, lista in entorno.acciones.items() for i in range(len(lista))]
        self.n_acciones = len(self.todas) + 1
        self.tam_observacion = 4 + 2 * len(self.todas)

    def reiniciar(self) -> np.ndarray:
        self.e.reiniciar()
        return self.observar()

    def observar(self) -> np.ndarray:
        x = self.e.estado
        obs = [x.vm_min, x.subtension, x.sobretension, x.sobrecarga / 100]
        for a, i in self.todas:
            obs += [float(i - 1 in self.e.hechas[a]), self.e.acciones[a][i - 1].costo / self.e.escala]
        return np.asarray(obs, dtype=np.float32)

    def mascara(self) -> np.ndarray:
        por_agente = {a: self.e.mascara(a) for a in self.e.zonas}
        return np.array([True] + [bool(por_agente[a][i]) for a, i in self.todas], dtype=bool)

    def paso(self, indice: int) -> tuple[np.ndarray, float, bool]:
        elegidas = {} if indice == 0 else dict([self.todas[indice - 1]])
        recompensa, fin = self.e.paso(elegidas)
        if fin:
            self.e.lagrange.actualizar(self.e.relativa())
        return self.observar(), recompensa, fin


def resultado(entorno: EntornoObras, nombre: str, evaluaciones: int) -> dict[str, Any]:
    out = {'control': nombre, 'en_norma': entorno.estado.en_norma, 'costo': entorno.costo, 'vm_min': entorno.estado.vm_min,
           'obras': entorno.obras(), 'evaluaciones': evaluaciones,
           'alimentadores_en_norma': sum(e.en_norma for e in entorno.por_zona.values()),
           'alimentadores': len(entorno.zonas)}
    p = entorno.p
    if p.modulos or p.entregable or p.citas:
        # 114:RF-74: el episodio guarda con qué norma y qué módulos se midió, para que se pueda auditar.
        out['norma'] = {'entregable': p.entregable, 'citas': list(p.citas),
                        'modulos': {t: c for t, c in p.modulos},
                        'limites': {'tension_min_pu': p.tension_min_pu, 'tension_max_pu': p.tension_max_pu,
                                    'cargabilidad_max_pct': p.cargabilidad_max_pct}}
    return out


def control_escalera(entorno: EntornoObras) -> dict[str, Any]:
    """La referencia sin aprendizaje: en cada paso, cada agente toma la primera obra que su máscara permite."""
    entorno.reiniciar()
    n = 0
    while True:
        elegidas = {}
        for a in entorno.zonas:
            permitidas = np.flatnonzero(entorno.mascara(a))
            elegidas[a] = int(permitidas[1]) if len(permitidas) > 1 else NINGUNA
        _, fin = entorno.paso(elegidas)
        n += 1
        if fin:
            return resultado(entorno, 'escalera', n)


def control_nsga2(entorno: EntornoObras, *, generaciones: int = 30, poblacion: int = 40, semilla: int = 1) -> dict[str, Any]:
    """NSGA-II sobre las mismas obras: minimiza costo y violación, sin la máscara de la escalera (074:RF-5)."""
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import ElementwiseProblem
    from pymoo.operators.crossover.pntx import TwoPointCrossover
    from pymoo.operators.mutation.bitflip import BitflipMutation
    from pymoo.operators.sampling.rnd import BinaryRandomSampling
    from pymoo.optimize import minimize

    todas = [(a, x) for a, lista in entorno.acciones.items() for x in lista]
    if not todas:
        entorno.reiniciar()
        return resultado(entorno, 'nsga2', 0)
    p, base = entorno.p, entorno.original
    cuenta = [0]

    def medir(bits) -> tuple[float, float]:
        g = copy.deepcopy(dict(base))
        costo = 0.0
        for b, (_a, accion) in zip(bits, todas, strict=True):
            if b:
                aplicar(g, accion, p)
                costo += accion.costo
        e = evaluar_grafo(g, p)
        cuenta[0] += 1
        return costo, e.subtension + e.sobretension + e.sobrecarga

    class Problema(ElementwiseProblem):
        def __init__(self) -> None:
            super().__init__(n_var=len(todas), n_obj=2, xl=0, xu=1, vtype=bool)

        def _evaluate(self, x, out, *_a, **_k) -> None:
            out['F'] = list(medir(x))

    final = minimize(Problema(), NSGA2(pop_size=poblacion, sampling=BinaryRandomSampling(), crossover=TwoPointCrossover(),
                                       mutation=BitflipMutation(), eliminate_duplicates=True),
                     ('n_gen', generaciones), seed=semilla, verbose=False)
    xs = np.atleast_2d(final.X)
    fs = np.atleast_2d(final.F)
    validos = np.flatnonzero(fs[:, 1] <= 1e-9)
    # Entre las que cumplen, la más barata; si ninguna cumple, la que menos incumple.
    mejor = validos[np.argmin(fs[validos, 0])] if len(validos) else int(np.argmin(fs[:, 1]))
    entorno.reiniciar()
    for b, (a, accion) in zip(xs[mejor], todas, strict=True):
        if b:
            aplicar(entorno.grafo, accion, p)
            entorno.hechas[a].add(entorno.acciones[a].index(accion))
            entorno.costo += accion.costo
    entorno._medir()
    return resultado(entorno, 'nsga2', cuenta[0])


def subred(grafo: Mapping[str, Any], nodos: set[str]) -> dict[str, Any]:
    """Un alimentador con el camino que lo une a su fuente: lo que NSGA-II necesita para evaluarlo solo."""
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True):
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    padre: dict[str, str | None] = {}
    for fuente in (n for n, d in grafo['nodos'].items() if d.get('fuente')):
        if fuente in padre:
            continue
        padre[fuente] = None
        pila = [fuente]
        while pila:
            u = pila.pop()
            for w in vecinos.get(u, []):
                if w not in padre:
                    padre[w] = u
                    pila.append(w)
    dentro = set(nodos)
    for n in nodos:
        while (u := padre.get(n)) is not None and u not in dentro:
            dentro.add(u)
            n = u
    return {'nodos': {n: d for n, d in grafo['nodos'].items() if n in dentro},
            'ramas': [r for r in grafo.get('ramas') or [] if r['desde'] in dentro and r['hasta'] in dentro]}


def control_nsga2_sistema(entorno: EntornoObras, *, generaciones: int = 30, poblacion: int = 40,
                          semilla: int = 1) -> dict[str, Any]:
    """NSGA-II para todos los alimentadores de un sistema eléctrico, uno a uno (074:RF-12).

    Un solo NSGA-II con las obras de los 30 alimentadores de Chincha son 240 variables y un flujo de 0,7 s por
    evaluación. Cada alimentador se optimiza con su camino a la fuente, que es lo que lo acopla a los demás en la
    física radial, y lo elegido se mide luego junto en todo el sistema: ese resultado es el que cuenta.
    """
    entorno.reiniciar()
    elegidas: list[tuple[str, Accion]] = []
    por_alimentador: dict[str, Any] = {}
    evaluaciones = 0
    for agente, nodos in sorted(entorno.zonas.items()):
        if entorno.por_zona[agente].en_norma or not entorno.acciones[agente]:
            por_alimentador[agente] = {'en_norma': entorno.por_zona[agente].en_norma, 'obras': 0}
            continue
        sub = EntornoObras(subred(entorno.original, nodos), {agente: nodos}, entorno.p, escala_costo=entorno.escala)
        sub.acciones = {agente: entorno.acciones[agente]}
        r = control_nsga2(sub, generaciones=generaciones, poblacion=poblacion, semilla=semilla)
        evaluaciones += r['evaluaciones']
        elegidas += [(agente, sub.acciones[agente][i]) for i in sorted(sub.hechas[agente])]
        por_alimentador[agente] = {'en_norma': r['en_norma'], 'obras': len(sub.hechas[agente]), 'costo': r['costo']}
    entorno.reiniciar()
    for agente, accion in elegidas:
        aplicar(entorno.grafo, accion, entorno.p)
        entorno.hechas[agente].add(entorno.acciones[agente].index(accion))
        entorno.costo += accion.costo
    entorno._medir()
    salida = resultado(entorno, 'nsga2_sistema', evaluaciones)
    salida['por_alimentador'] = por_alimentador
    return salida


def comparar_controles(grafo: Mapping[str, Any], zonas: Mapping[str, Sequence[str]], p: ParametrosObras,
                       medir_nsga2: Callable[..., dict[str, Any]] = control_nsga2) -> dict[str, Any]:
    """Los dos controles sobre la misma red: la referencia que el aprendizaje tendrá que superar."""
    entorno = EntornoObras(grafo, zonas, p)
    inicio = entorno.estado
    return {'inicio': {'en_norma': inicio.en_norma, 'vm_min': inicio.vm_min, 'subtension': inicio.subtension,
                       'sobrecarga': inicio.sobrecarga},
            'acciones': {a: len(x) for a, x in entorno.acciones.items()},
            'escalera': control_escalera(entorno), 'nsga2': medir_nsga2(entorno)}

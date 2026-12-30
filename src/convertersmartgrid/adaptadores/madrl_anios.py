"""Entorno de los agentes con varios sistemas y empresas a la vez y el año del PIDE como paso (spec 114, T49, RF-115).

Hasta el 2026-12-07 el entorno de obras (``masac_entorno.EntornoAgente``) jugaba una sola red en un solo instante: la
escalera del conversor, en cambio, trabaja año a año (042:RF-133, memoria «obras vinculadas por año»): la obra que entra
en 2027 sigue en 2028 con su año de entrada, y la demanda de cada alimentador crece con el factor de su proyección
(031). Un agente que solo ve el año 0 aprende a poner obras que no aguantan el segundo año, o a repetir en 2028 la que ya
puso en 2027. Y la red de un PIDE no es la de un sistema: el usuario pidió (RF-115) agentes para cualquier número de
alimentadores, SET, sistemas y empresas a la vez, sin tamaños fijos.

Aquí hay dos piezas:

- :func:`unir_redes`: la unión disjunta de los grafos de varias redes (sistemas de una empresa o de varias), cada una
  con su prefijo, sin tocar las de entrada y con la jerarquía que lee ``masac_entorno.jerarquia`` (sistema, SET y
  alimentador) intacta: los nombres de las redes sintéticas o de dos empresas pueden coincidir (``S0``, ``S0T0F0``…), y
  sin prefijo dos sistemas se fundían en uno.
- :class:`EntornoAnios`: un ``ParallelEnv`` que envuelve ``EntornoAgente``; cada paso es un año. La demanda del año sale
  de la proyección (``coordinacion_agentes.ContextoDemanda``) o de un mapa de factores, con
  ``coordinacion_agentes.grafo_del_anio``; las obras y maniobras de un año se heredan en los siguientes con su año de
  entrada, y la ``info`` dice las de cada año.

La física y los costos son los del entorno de obras (``madrl_obras.aplicar``, ``ParametrosObras``): aquí no se calcula
ni se cobra nada nuevo (la IA decide y lo normado calcula).
"""
from __future__ import annotations

import copy
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, ClassVar

import numpy as np

from .coordinacion_agentes import ContextoDemanda, grafo_del_anio
from .digital_twin.contratos_fisicos import mover_toma, validar_alcance_fisico
from .madrl_obras import Accion, Lagrange, aplicar, con_automaticos
from .masac_entorno import (
    NADA,
    OBRAS_DE_ALIMENTADOR,
    EntornoAgente,
    ParametrosAgente,
    BaseParalela,
    jerarquia,
)

#: Lo que separa el prefijo de la red del nombre original. Ni ``:`` (separa nivel y código del agente) ni ``|`` (separa
#: las dos maniobras de una transferencia) pueden ir en el prefijo.
SEPARADOR = '/'
_PROHIBIDOS = (':', '|', SEPARADOR)
#: Los campos de un elemento que nombran una barra o una rama de la misma red.
_REFERENCIAS = ('id', 'nodo', 'rama', 'desde', 'hasta', 'alimentador')
#: Los atributos de una barra que nombran su SET, su sistema o su alimentador.
_ATRIBUTOS_DE_BARRA = ('set', 'sistema', 'alimentador')
#: Lo que cambia el significado de los números del grafo: si dos redes no coinciden, no se pueden unir.
_DEBEN_COINCIDIR = ('version', 'unidades', 'controles')
#: Lo que dice qué física vale para el grafo (045:RF-4): ``validar_alcance_fisico`` lo lee en la raíz, así que en la
#: red unida se fusiona, no se aparta en ``por_red``.
_ALCANCE = ('alcance_fisico', 'bloqueos_heredados')


class AniosError(ValueError):
    """Una unión o un entorno por años que no se puede formar, con el porqué."""


# ------------------------------------------------------------------ unión de redes (114:RF-115)
def nombre_unido(prefijo: str, nombre: Any) -> str:
    """El nombre de una barra, rama o código dentro de la red unida."""
    return f'{prefijo}{SEPARADOR}{nombre}'


@dataclass(frozen=True)
class RedUnida:
    """La red de varios sistemas o empresas: el grafo, su estructura y cómo se llama cada alimentador en ella.

    ``estructura`` es alimentador → ``{'set', 'sistema', 'red'}`` (la forma de diccionario que lee
    ``masac_entorno.jerarquia``); ``codigos`` es prefijo → {código original → código en la red unida}.
    """

    grafo: dict[str, Any]
    estructura: dict[str, dict[str, str]]
    codigos: dict[str, dict[str, str]]


def _prefijar_elemento(elemento: Mapping[str, Any], prefijo: str) -> dict[str, Any]:
    salida = copy.deepcopy(dict(elemento))
    for clave in _REFERENCIAS:
        if salida.get(clave) is not None and salida.get(clave) != '':
            salida[clave] = nombre_unido(prefijo, salida[clave])
    return salida


def _estructura_de_red(grafo: Mapping[str, Any], estructura: Any) -> dict[str, tuple[str, str]]:
    """Alimentador → (SET, sistema) de una red sola, como la forma ``jerarquia`` (con la de la fuente, 055, si la hay)."""
    agentes = jerarquia(grafo, estructura)
    salida = {}
    for ag in agentes.values():
        if ag.nivel != 'alimentador':
            continue
        set_ag = agentes[ag.superior]
        salida[ag.codigo] = (set_ag.codigo, agentes[set_ag.superior].codigo)
    return salida


def unir_redes(redes: Mapping[str, Mapping[str, Any]], estructuras: Mapping[str, Any] | None = None) -> RedUnida:
    """114:RF-115: la unión disjunta de varias redes, cada una con su prefijo, para formar un solo entorno.

    ``redes`` es prefijo → grafo (un sistema o una empresa cada uno; tantos como haya, sin tamaño fijo) y
    ``estructuras``, prefijo → la estructura de su fuente (055), si la trae. Las redes de entrada no cambian. Cada
    barra, rama y código lleva el prefijo de su red, y la SET y el sistema de cada alimentador son los que su red sola
    daba a ``jerarquia``: dos sistemas que se llamaban igual en dos empresas siguen siendo dos.

    Lo que da el significado de los números (``version``, ``unidades``, ``controles``) tiene que coincidir; lo demás que
    es de cada red y no es una lista de elementos se guarda en ``por_red``.
    """
    if not redes:
        raise AniosError('no hay ninguna red que unir')
    estructuras = dict(estructuras or {})
    for prefijo in redes:
        if not isinstance(prefijo, str) or not prefijo or any(c in prefijo for c in _PROHIBIDOS):
            raise AniosError(f'prefijo de red no válido: {prefijo!r} (vacío o con alguno de {" ".join(_PROHIBIDOS)})')
    sobrantes = sorted(set(estructuras) - set(redes))
    if sobrantes:
        raise AniosError(f'estructura sin su red: {", ".join(sobrantes)}')

    nodos: dict[str, Any] = {}
    ramas: list[dict[str, Any]] = []
    listas: dict[str, list[dict[str, Any]]] = {}
    comunes: dict[str, Any] = {}
    por_red: dict[str, dict[str, Any]] = {}
    estructura: dict[str, dict[str, str]] = {}
    codigos: dict[str, dict[str, str]] = {}
    for prefijo in sorted(redes):            # determinismo: el orden de la red unida no depende del de la entrada
        grafo = redes[prefijo]
        try:
            propia = _estructura_de_red(grafo, estructuras.get(prefijo))
        except ValueError as exc:
            raise AniosError(f'red {prefijo}: {exc}') from exc
        codigos[prefijo] = {c: nombre_unido(prefijo, c) for c in sorted(propia)}
        for codigo, (set_codigo, sistema) in sorted(propia.items()):
            estructura[nombre_unido(prefijo, codigo)] = {'set': nombre_unido(prefijo, set_codigo),
                                                         'sistema': nombre_unido(prefijo, sistema), 'red': prefijo}
        for n, d in (grafo.get('nodos') or {}).items():
            dato = copy.deepcopy(dict(d))
            for clave in _ATRIBUTOS_DE_BARRA:
                if dato.get(clave):
                    dato[clave] = nombre_unido(prefijo, dato[clave])
            nodos[nombre_unido(prefijo, n)] = dato
        ramas += [_prefijar_elemento(r, prefijo) for r in grafo.get('ramas') or []]
        for clave, valor in grafo.items():
            if clave in ('nodos', 'ramas'):
                continue
            if isinstance(valor, list):
                # Bancos, fuentes, generadores y reguladores: cada uno con la barra o la rama de su red.
                listas.setdefault(clave, []).extend(
                    _prefijar_elemento(x, prefijo) if isinstance(x, Mapping) else copy.deepcopy(x) for x in valor)
            elif clave in _DEBEN_COINCIDIR:
                if clave in comunes and comunes[clave] != valor:
                    raise AniosError(f'las redes no coinciden en «{clave}» ({prefijo}: {valor!r}); no se pueden unir')
                comunes[clave] = copy.deepcopy(valor)
            else:
                # El alcance físico también se copia aquí para el informe de cada red; el que vale es el de la raíz.
                por_red.setdefault(prefijo, {})[clave] = copy.deepcopy(valor)
    unido: dict[str, Any] = {**comunes, 'nodos': nodos, 'ramas': ramas, **listas, **_alcance_unido(redes)}
    if por_red:
        unido['por_red'] = por_red
    return RedUnida(unido, estructura, codigos)


def _alcance_unido(redes: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    """045:RF-4 en la red unida: la física vale para la unión solo si vale para cada red.

    Antes del 2026-12-07 el alcance físico iba a ``por_red`` y la raíz quedaba sin él: ``validar_alcance_fisico``
    bloqueaba la unión de dos grafos reales válidos («el grafo no declara su alcance físico»), el motor radial y el
    oráculo la daban por fuera de dominio y ningún episodio enseñaba; y los ``bloqueos_heredados`` de una red bloqueada
    quedaban escondidos. Ahora:

    - si alguna red trae ``bloqueos_heredados`` (un grafo hecho por el gemelo desde una muestra), la unión los hereda:
      los motivos de cada red, con su prefijo, como los da ``validar_alcance_fisico`` sobre esa red sola;
    - si no, con el alcance declarado en todas y la misma representación, uno solo: los equipos no representados de
      cada red con su prefijo y las aproximaciones de todas. Si una no lo declara, la unión tampoco (la validación lo
      dice).
    """
    con_alcance = [p for p in sorted(redes) if any(c in redes[p] for c in _ALCANCE)]
    if not con_alcance:
        return {}                                 # redes sintéticas sin contrato físico: nada que fusionar
    if any('bloqueos_heredados' in redes[p] for p in redes):
        return {'bloqueos_heredados': [f'{p}: {m}' for p in sorted(redes) for m in validar_alcance_fisico(redes[p])]}
    alcances = {p: redes[p].get('alcance_fisico') for p in sorted(redes)}
    if not all(isinstance(a, Mapping) for a in alcances.values()):
        return {}
    representaciones = {a.get('representacion') for a in alcances.values()}
    if len(representaciones) > 1:
        raise AniosError('las redes no coinciden en la representación física '
                         f'({", ".join(sorted(map(str, representaciones)))}); no se pueden unir')
    no_representados: dict[str, list[str]] = {}
    aproximaciones: set[str] = set()
    for p, a in alcances.items():
        for clase, ids in sorted((a.get('no_representados') or {}).items()):
            no_representados.setdefault(clase, []).extend(nombre_unido(p, i) for i in ids)
        aproximaciones.update(str(x) for x in a.get('aproximaciones') or ())
    return {'alcance_fisico': {'representacion': next(iter(representaciones)), 'no_representados': no_representados,
                               'aproximaciones': sorted(aproximaciones)}}


# ------------------------------------------------------------------ demanda por año (114:RF-115, RF-47)
def contexto_unido(contextos: Mapping[str, ContextoDemanda], red: RedUnida) -> ContextoDemanda:
    """114:RF-115, RF-47: la proyección de cada red (031 y 105, indexada por el código original de sus alimentadores)
    con los códigos de la red unida.

    El 2026-12-07 la revisión lo encontró: ``demanda_de_proyeccion`` da ``S0T0F0`` y en la red unida es ``empA/S0T0F0``;
    con el contexto tal cual ningún alimentador casaba y ``ContextoDemanda.factor`` daba 1,0 a todos en silencio: la red
    de cada año era la del año base. Todas tienen que cubrir el mismo periodo; una red sin contexto no recibe nada
    inventado (``EntornoAnios`` lo dice en ``sin_factor``). Los avisos de cada proyección llevan el prefijo de su red.
    """
    sobrantes = sorted(set(contextos) - set(red.codigos))
    if sobrantes:
        raise AniosError(f'contexto sin su red: {", ".join(sobrantes)}')
    periodos = {c.periodo for c in contextos.values()}
    if len(periodos) != 1:
        raise AniosError('las proyecciones de las redes no cubren el mismo periodo '
                         f'({", ".join(map(str, sorted(periodos)))} años)' if periodos else 'no hay ninguna proyección')
    por: dict[str, Any] = {}
    aportes: list[Any] = []
    avisos: list[str] = []
    for prefijo in sorted(contextos):
        c, nombres = contextos[prefijo], red.codigos[prefijo]
        for codigo, d in sorted(c.por_alimentador.items()):
            if codigo in nombres:
                por[nombres[codigo]] = d
            else:
                avisos.append(f'{prefijo}: la proyección trae {codigo}, que no es un alimentador de la red')
        aportes += [a for a in c.aportes if a not in aportes]
        avisos += [f'{prefijo}: {a}' for a in c.avisos]
    return ContextoDemanda(next(iter(periodos)), por, tuple(aportes), tuple(avisos))


class FactoresPorAnio:
    """Un mapa alimentador → {año: factor frente al año base} con la forma que ``grafo_del_anio`` pide al contexto.

    Un alimentador o un año sin factor no se inventa: su demanda se queda como la del año base y
    ``EntornoAnios.sin_factor`` lo dice.
    """

    def __init__(self, factores: Mapping[str, Mapping[int, float]], anio_base: int) -> None:
        self.factores = {str(c): {int(a): float(f) for a, f in por.items()} for c, por in factores.items()}
        for codigo, por in self.factores.items():
            malos = [a for a, f in por.items() if not np.isfinite(f) or f <= 0]
            if malos:
                raise AniosError(f'{codigo}: factor de demanda no válido en {", ".join(map(str, sorted(malos)))}')
        self.anio_base = int(anio_base)

    def tiene(self, codigo: str, k: int) -> bool:
        return k <= 0 or self.anio_base + int(k) in self.factores.get(codigo, {})

    def factor(self, codigo: str, k: int, rng: np.random.Generator | None = None) -> float:
        if k <= 0:
            return 1.0
        return self.factores.get(codigo, {}).get(self.anio_base + int(k), 1.0)


@dataclass(frozen=True)
class Heredada:
    """Una obra o maniobra de un año, que sigue en la red en los años siguientes (114:RF-115)."""

    anio_entrada: int
    agente: str
    accion: Accion
    #: Los módulos de un banco que quedaron al cerrar el año (114:RF-100); 1 en lo demás.
    modulos: int = 1
    #: 114:RF-130: una obra aprobada (vinculante) que el agente no eligió ni paga: está en la red desde su año de entrada.
    vinculante: bool = False

    @property
    def es_obra(self) -> bool:
        return self.accion.tipo in OBRAS_DE_ALIMENTADOR

    def como_dict(self) -> dict[str, Any]:
        return {'anio_entrada': self.anio_entrada, 'agente': self.agente, 'tipo': self.accion.tipo,
                'elemento': self.accion.elemento, 'modulos': self.modulos,
                'costo': self.accion.costo * self.modulos, 'modulo': self.accion.modulo,
                **({'vinculante': True} if self.vinculante else {})}

    def en_red(self, anio: int) -> bool:
        """Si está en la red de ``anio``: la del agente desde el año siguiente al que la puso (la obra se hace durante
        su año), la vinculante desde su propio año de entrada (el plan dice el año en que está en servicio)."""
        return self.anio_entrada <= anio if self.vinculante else self.anio_entrada < anio


def heredar(grafo: dict[str, Any], h: Heredada, p: ParametrosAgente) -> None:
    """Pone en ``grafo`` una obra o maniobra de un año anterior, como la dejó ``EntornoAgente._aplicar``.

    El banco heredado pasa a ser un banco de la red (``banco_q_mvar``): en valle no baja con la demanda, como los que
    trae la red (``madrl_obras.grafo_en_valle``), y el entorno del año siguiente no lo puede quitar como si fuera suyo.
    """
    x = h.accion
    if x.tipo in OBRAS_DE_ALIMENTADOR:
        for _ in range(h.modulos):
            aplicar(grafo, x, p.obras)
            if x.tipo == 'banco':
                nodo = grafo['nodos'][x.elemento]
                q = float(x.q_mvar if x.q_mvar is not None else p.obras.banco_mvar)
                nodo['banco_q_mvar'] = float(nodo.get('banco_q_mvar') or 0.0) + q
        return
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or []}
    if x.tipo.startswith('toma'):
        r = ramas[x.elemento]
        r['toma'] = mover_toma(r['toma'], 1 if x.tipo == 'toma+' else -1)
    elif x.tipo.startswith('consigna'):
        nodo = grafo['nodos'][x.elemento]
        paso = p.paso_consigna_pu if x.tipo == 'consigna+' else -p.paso_consigna_pu
        grafo['nodos'][x.elemento] = {**nodo, 'v_pu': float(nodo.get('v_pu') or 1.0) + paso}
    elif x.tipo == 'transferencia':
        cerrar, abrir = x.elemento.split('|')
        ramas[cerrar]['cerrada'] = True
        ramas[abrir]['cerrada'] = False
    else:
        raise AniosError(f'acción heredada desconocida: {x.tipo}')


# ------------------------------------------------------------------ el entorno por años
class EntornoAnios(BaseParalela):
    """114:RF-115: el ``ParallelEnv`` de obras en el que cada paso es un año del PIDE.

    ``anios`` son los años del episodio, crecientes (p. ej. 2026, 2027, 2028); ``anio_base`` es el año 0 de la
    proyección (por defecto el primero). La demanda de cada año sale de ``contexto`` (``ContextoDemanda`` de la 031 y la
    105, que el alimentador también ve en su observación, RF-47) o de ``factores`` (alimentador → {año: factor frente
    al año base}); uno de los dos. Con ``pasos_por_anio`` = 1 (por defecto) cada paso es un año; con más, el año cierra
    al terminar su episodio de obras o al agotar esos pasos. El resto de opciones van tal cual a ``EntornoAgente``
    (``estructura``, ``evaluador``, ``modos``, ``protegidos``…).

    114:RF-130: ``vinculantes`` son las obras aprobadas (``{anio, agente, tipo, elemento[, modulos]}``, una acción que el
    agente tiene en su escalera): entran en la red desde su año sin que el agente las elija ni las pague. Con
    ``retraso`` (``dominio.retraso_obras.DistribucionRetraso``, aprendida de la supervisión del PIT de todas las
    distribuidoras), cada episodio sortea, con su semilla, cuántos años tarda cada una en entrar: el agente aprende a no
    contar con un refuerzo aprobado que quizá no esté. Sin ``retraso``, entran el año del plan y el episodio es el de
    siempre.
    """

    metadata: ClassVar[dict[str, Any]] = {**EntornoAgente.metadata, 'name': 'convertersmartgrid_obras_anios_v1'}

    def __init__(self, grafo: Mapping[str, Any], p: ParametrosAgente, anios: Sequence[int], *,
                 anio_base: int | None = None, contexto: Any = None,
                 factores: Mapping[str, Mapping[int, float]] | None = None, pasos_por_anio: int = 1,
                 vinculantes: Sequence[Mapping[str, Any]] = (), retraso: Any = None,
                 **opciones: Any) -> None:
        anios = [int(a) for a in anios]
        if not anios:
            raise AniosError('el episodio necesita al menos un año')
        if any(b <= a for a, b in pairwise(anios)):
            raise AniosError(f'los años del episodio tienen que ser crecientes y sin repetir: {anios}')
        if (contexto is None) == (factores is None):
            raise AniosError('la demanda de cada año sale del contexto de la proyección o de un mapa de factores: '
                             'uno de los dos')
        if 'escenario' in opciones:
            raise AniosError('el escenario de demanda del entorno por años es el año: no se pasa otro')
        if int(pasos_por_anio) < 1:
            raise AniosError('cada año necesita al menos un paso')
        self.anio_base = anios[0] if anio_base is None else int(anio_base)
        if anios[0] < self.anio_base:
            raise AniosError(f'el año {anios[0]} es anterior al año base {self.anio_base}')
        if contexto is not None:
            mas_alla = [a for a in anios if a - self.anio_base > contexto.periodo]
            if mas_alla:
                # ContextoDemanda.factor repetiría el último año del periodo: se dice, no se supone.
                raise AniosError(f'la proyección cubre {contexto.periodo} años desde {self.anio_base}; '
                                 f'faltan {", ".join(map(str, mas_alla))}')
            opciones.setdefault('demanda', contexto)
            self._demanda = contexto
        else:
            self._demanda = FactoresPorAnio(factores or {}, self.anio_base)
        # 114:RF-161: la consigna de los reguladores automáticos, de la red leída y no de la del año, ya escalada.
        self.original, self.p, self.anios = con_automaticos(grafo), p, anios
        self.pasos_por_anio = int(pasos_por_anio)
        self.opciones = opciones
        self.estructura = jerarquia(grafo, opciones.get('estructura'))
        self._zonas = {ag.codigo: ag.nodos for ag in self.estructura.values() if ag.nivel == 'alimentador'}
        self.possible_agents = list(self.estructura)
        self.agents: list[str] = []
        self.heredadas: list[Heredada] = []
        #: 114:RF-130: las obras aprobadas de este episodio, con el año de entrada que les tocó.
        self.vinculadas: list[Heredada] = []
        self.retraso = retraso
        #: 114:RF-142: lo sorteado en los episodios de entrenamiento: cuántos, en cuántos entró tarde alguna aprobada y
        #: cuántas entraron tarde en total; el resultado y el manifiesto del candidato lo llevan.
        self.cuenta_retraso = {'episodios': 0, 'con_retraso': 0, 'obras_tarde': 0}
        self.por_anio: list[dict[str, Any]] = []
        #: 074:RF-4, RF-27: los multiplicadores de Lagrange del episodio por años, uno para todos los años y episodios.
        #: Cada año se forma un ``EntornoAgente`` nuevo con su ``Lagrange()`` a 1,0: hasta el 2026-12-07 lo que se
        #: aprendía al cerrar un año que incumplía se perdía al empezar el siguiente, ``penalidad_final`` cobraba
        #: siempre con los iniciales y el crítico veía siempre 1/tope (114:RF-64).
        self.lagrange = Lagrange()
        self._semilla: int | None = None
        self._i = 0
        self.entorno = self._entorno_del_anio(0)
        self._vinculantes = self._resolver_vinculantes(vinculantes)

    def _resolver_vinculantes(self, vinculantes: Sequence[Mapping[str, Any]]) -> list[tuple[int, Heredada]]:
        """Cada obra aprobada como la acción de la escalera de su agente en la red de partida; una que el entorno no
        ofrece (otro elemento, otro agente) no se inventa: se dice cuál."""
        resueltas, faltan = [], []
        for v in vinculantes:
            agente, tipo, elemento = str(v.get('agente')), str(v.get('tipo')), str(v.get('elemento'))
            accion = next((x for x in self.entorno.huecos.get(agente) or () if x is not None
                           and (x.tipo, x.elemento) == (tipo, elemento)), None)
            if accion is None or tipo not in OBRAS_DE_ALIMENTADOR:
                faltan.append(f'{agente} {tipo} {elemento}')
                continue
            resueltas.append((int(v['anio']), Heredada(int(v['anio']), agente, accion, max(int(v.get('modulos') or 1), 1),
                                                       vinculante=True)))
        if faltan:
            raise AniosError('obras vinculantes que el entorno no ofrece: ' + '; '.join(faltan))
        return resueltas

    def _sortear_vinculadas(self) -> list[Heredada]:
        """Las vinculantes del episodio: sin distribución, en su año; con ella, su año más un retraso sorteado con la
        semilla del episodio (la misma semilla, los mismos años)."""
        if not self._vinculantes:
            return []
        if self.retraso is None:
            return [h for _anio, h in self._vinculantes]
        rng = np.random.default_rng(None if self._semilla is None else [int(self._semilla), 114130])
        salida = [Heredada(anio + int(self.retraso.sortear(rng)), h.agente, h.accion, h.modulos, vinculante=True)
                  for anio, h in self._vinculantes]
        tarde = sum(h.anio_entrada > anio for (anio, _h), h in zip(self._vinculantes, salida, strict=True))
        self.cuenta_retraso['episodios'] += 1
        self.cuenta_retraso['con_retraso'] += int(tarde > 0)
        self.cuenta_retraso['obras_tarde'] += int(tarde)
        return salida

    def _en_red(self, anio: int) -> list[Heredada]:
        return [h for h in (*self.vinculadas, *self.heredadas) if h.en_red(anio)]

    # --- API de PettingZoo: los espacios son los del nivel de cada agente, iguales todos los años (114:RF-13)
    def observation_space(self, agent: str):
        return self.entorno.observation_space(agent)

    def action_space(self, agent: str):
        return self.entorno.action_space(agent)

    def dimensiones(self) -> dict[str, tuple[int, int]]:
        return self.entorno.dimensiones()

    @property
    def tam_estado(self) -> int:
        return self.entorno.tam_estado

    @property
    def presupuesto(self) -> float:
        """114:RF-142: el presupuesto de obras del año que se juega; con él MASAC escala la recompensa (RF-63) igual que
        en el entorno de un año, así que el mismo ``entrenar_masac`` entrena por años sin cambiar su escala."""
        return float(self.entorno.presupuesto)

    @property
    def anio(self) -> int:
        """El año que se juega ahora."""
        return self.anios[min(self._i, len(self.anios) - 1)]

    def state(self) -> np.ndarray:
        return self.entorno.state()

    def mascara(self, agente: str) -> np.ndarray:
        return self.entorno.mascara(agente)

    def render(self) -> None:
        return None

    def close(self) -> None:
        return None

    # --- los años
    def grafo_del_anio(self, i: int) -> dict[str, Any]:
        """La red del año ``anios[i]``: la demanda de ese año y lo heredado de los anteriores, con su año de entrada.

        La demanda se escala antes de poner las obras: un banco heredado no crece con la carga.
        """
        anio = self.anios[i]
        g = grafo_del_anio(self.original, self._demanda, anio - self.anio_base, zonas=self._zonas)
        for h in self._en_red(anio):
            heredar(g, h, self.p)
        return g

    def sin_factor(self, i: int) -> list[str]:
        """Los alimentadores sin factor de demanda para ``anios[i]``: su demanda se queda la del año base.

        Con el contexto de la proyección también: ``ContextoDemanda.factor`` da 1,0 al que no tiene pronóstico sin
        dejar rastro, y hasta el 2026-12-07 solo el camino de ``factores`` lo decía.
        """
        k = self.anios[i] - self.anio_base
        if k <= 0:
            return []
        if isinstance(self._demanda, FactoresPorAnio):
            return sorted(c for c in self._zonas if not self._demanda.tiene(c, k))
        return sorted(c for c in self._zonas if c not in self._demanda.por_alimentador)

    def _entorno_del_anio(self, i: int) -> EntornoAgente:
        entorno = EntornoAgente(self.grafo_del_anio(i), self.p, **self.opciones)
        entorno.lagrange = self.lagrange
        return entorno

    def _modulos_heredados(self) -> dict[str, int]:
        salida: dict[str, int] = {}
        for h in self._en_red(self.anio):
            if h.accion.tipo == 'banco':
                salida[h.accion.elemento] = salida.get(h.accion.elemento, 0) + h.modulos
        return salida

    def _marcar_heredadas(self) -> bool:
        """Las obras heredadas que no son bancos quedan como hechas en los huecos que las repetirían.

        ``grafo_del_anio`` hereda la física, pero el entorno del año nuevo no sabe qué obras hay: ``escalones_de`` vuelve
        a proponer la terna por el mismo camino y ``aplicar`` partía otra vez a la mitad la r y la x ya divididas (r/4,
        cuatro circuitos con tres construidos) y la cobraba de nuevo (revisión del 2026-12-07). Una obra heredada cierra
        las del mismo tipo que tocan alguna de sus ramas; la terna cierra también la sección de sus ramas, que
        reescribiría el conductor de un circuito y borraría el paralelo. Marcadas como hechas, la escalera las da por
        probadas y abre el escalón siguiente, como la escalera del conversor año a año (042:RF-133).
        Devuelve si marcó alguna."""
        cierra = {'terna': {'terna', 'seccion'}, 'seccion': {'seccion'}, 'regulador': {'regulador'}}
        heredadas = [(cierra.get(h.accion.tipo, {h.accion.tipo}), set(h.accion.ramas or (h.accion.elemento,)))
                     for h in self._en_red(self.anio) if h.es_obra and h.accion.tipo != 'banco']
        if not heredadas:
            return False
        e, marcadas = self.entorno, False
        for agente, ag in self.estructura.items():
            if ag.nivel != 'alimentador' or agente not in e.huecos:
                continue
            for i, x in enumerate(e.huecos[agente]):
                if i < 2 or x is None or x.tipo == 'banco' or i in e.hechas[agente]:
                    continue
                ramas = set(x.ramas or (x.elemento,))
                if any(x.tipo in tipos and ramas & suyas for tipos, suyas in heredadas):
                    e.hechas[agente].add(i)
                    marcadas = True
        return marcadas

    def _empezar_anio(self, i: int):
        self._i = i
        self._pasos_anio = 0
        if i:
            self.entorno = self._entorno_del_anio(i)
        semilla = None if self._semilla is None else self._semilla + i
        obs, info = self.entorno.reset(seed=semilla)
        heredados = self._modulos_heredados()
        if heredados:
            # 114:RF-100: el tope de módulos de una barra cuenta los de años anteriores; sin esto, cada año podía poner
            # ``max_bancos`` más en la misma barra.
            e = self.entorno
            for barra, n in heredados.items():
                e.tope_valle[barra] = max(0, min(e.tope_valle.get(barra, e.p.obras.max_bancos),
                                                 e.p.obras.max_bancos - n))
            obs = e._observar()
        if self._marcar_heredadas():
            obs = self.entorno._observar()
        self.agents = list(self.entorno.agents)
        sin_factor = self.sin_factor(i)
        for a in info:
            info[a] = {**info[a], 'anio': self.anios[i], 'heredadas': [h.como_dict() for h in self.heredadas],
                       **({'vinculantes': [h.como_dict() for h in self.vinculadas if h.en_red(self.anios[i])]}
                          if self.vinculadas else {}),
                       **({'sin_factor': sin_factor} if sin_factor else {})}
        return obs, info

    def reset(self, seed: int | None = None, options: Mapping[str, Any] | None = None):
        self._semilla = seed
        self.heredadas = []
        self.por_anio = []
        self._i = 0
        self.vinculadas = self._sortear_vinculadas()
        self.entorno = self._entorno_del_anio(0)
        return self._empezar_anio(0)

    def _accion_de(self, agente: str, tipo: str, elemento: str) -> Accion:
        return next(x for x in self.entorno.huecos[agente] if x is not None and (x.tipo, x.elemento) == (tipo, elemento))

    def _cerrar_anio(self) -> dict[str, Any]:
        """Lo que quedó del año: las obras y maniobras hechas (los bancos que el valle o la mejora quitaron, no) y su
        estado; pasa a heredarse en los años siguientes."""
        e, anio = self.entorno, self.anios[self._i]
        nuevas: list[Heredada] = []
        for paso in e.historial:
            for agente, (tipo, elemento) in sorted(paso['acciones'].items()):
                if tipo != 'banco':
                    nuevas.append(Heredada(anio, agente, self._accion_de(agente, tipo, elemento)))
        for agente, por_barra in sorted(e.modulos.items()):
            for barra, n in sorted(por_barra.items()):
                if n > 0:
                    nuevas.append(Heredada(anio, agente, self._accion_de(agente, 'banco', barra), int(n)))
        self.heredadas += nuevas
        sin_factor = self.sin_factor(self._i)
        registro = {'anio': anio, 'obras': [h.como_dict() for h in nuevas if h.es_obra],
                    'maniobras': [h.como_dict() for h in nuevas if not h.es_obra],
                    'costo_obras': sum(h.accion.costo * h.modulos for h in nuevas if h.es_obra),
                    'en_norma': e.estado.en_norma, 'pasos': e.pasos, 'motor': e.estado.motor,
                    'resultado': e.resultado(f'anio_{anio}'), 'sin_factor': sin_factor}
        self.por_anio.append(registro)
        return registro

    def step(self, actions: Mapping[str, int]):
        vivos = list(self.agents)
        obs, recompensas, _terminados, _truncados, info = self.entorno.step(actions)
        self._pasos_anio += 1
        anio = self.anios[self._i]
        cierra = not self.entorno.agents or self._pasos_anio >= self.pasos_por_anio
        recompensa = next(iter(recompensas.values()), 0.0)
        if cierra and self.entorno.agents:
            # El año cierra por sus pasos antes de que su episodio de obras termine: lo que incumple cuenta como al
            # terminar (``EntornoAgente.penalidad_final``), o el agente aprendería a dejar el problema al año siguiente.
            castigo = self.entorno.penalidad_final()
            recompensa -= castigo
            # 074:RF-27: los multiplicadores se actualizan al cerrar el año, como al terminar el episodio de obras; si
            # no, un año que cierra por sus pasos nunca los movía.
            self.lagrange.actualizar(self.entorno._relativa())
            for a in info:
                info[a] = {**info[a], 'recompensa': {**info[a]['recompensa'], 'norma': -castigo}}
        for a in vivos:
            info.setdefault(a, {})
            info[a] = {**info[a], 'anio': anio}
        if not cierra:
            self.agents = list(self.entorno.agents)
            return (obs, dict.fromkeys(vivos, recompensa), dict.fromkeys(vivos, False), dict.fromkeys(vivos, False),
                    info)
        registro = self._cerrar_anio()
        for a in vivos:
            info[a] = {**info[a], 'obras_del_anio': registro['obras'], 'maniobras_del_anio': registro['maniobras']}
        if self._i + 1 < len(self.anios):
            obs_cierre = obs
            obs, info_siguiente = self._empezar_anio(self._i + 1)
            # Contrato de ParallelEnv: el entorno del año nuevo recalcula sus agentes sobre la red de ese año (114:RF-36),
            # y una maniobra heredada puede dejar a una SET o un sistema sin ninguna acción. El que sale de ``agents``
            # sale con su terminación y su última observación (la del año que cierra); el que aparece entra con la suya.
            # Hasta el 2026-12-07 desaparecía sin ``terminated`` y un bucle que leía ``obs[a]`` fallaba.
            salen = [a for a in vivos if a not in self.agents]
            entran = [a for a in self.agents if a not in vivos]
            obs = {**{a: obs_cierre[a] for a in salen}, **obs}
            for a in vivos:
                siguiente = info_siguiente.get(a) or next(iter(info_siguiente.values()), {})
                info[a] = {**info.get(a, {}), 'anio_siguiente': self.anio,
                           **{k: v for k, v in siguiente.items() if k in ('heredadas', 'sin_factor')}}
            for a in entran:
                info[a] = {**info_siguiente.get(a, {}), 'anio_siguiente': self.anio}
            claves = [*vivos, *entran]
            recompensas = {a: (recompensa if a in vivos else 0.0) for a in claves}
            terminados = {a: a in salen for a in claves}
            return obs, recompensas, terminados, dict.fromkeys(claves, False), info
        self.agents = []
        por_anio = [{k: r[k] for k in ('anio', 'obras', 'maniobras', 'costo_obras', 'en_norma')} for r in self.por_anio]
        for a in vivos:
            info[a] = {**info[a], 'obras_por_anio': por_anio}
        return obs, dict.fromkeys(vivos, recompensa), dict.fromkeys(vivos, True), dict.fromkeys(vivos, False), info

    def resultado(self, nombre: str = 'anios') -> dict[str, Any]:
        """El episodio por años: lo de cada año y lo heredado al final, con su año de entrada."""
        return {'control': nombre, 'anios': list(self.anios), 'anio_base': self.anio_base,
                'por_anio': [{k: v for k, v in r.items() if k != 'resultado'} for r in self.por_anio],
                'en_norma': bool(self.por_anio) and all(r['en_norma'] for r in self.por_anio),
                'costo_obras': sum(r['costo_obras'] for r in self.por_anio),
                # 114:RF-142: ``costo`` y ``violacion`` con el nombre del entorno de un año, para que la mejor política
                # de MASAC (RF-37) se elija con la misma clave entrenando por años.
                'costo': sum(r['costo_obras'] for r in self.por_anio),
                'violacion': float(sum(float((r.get('resultado') or {}).get('violacion') or 0.0)
                                       for r in self.por_anio)),
                'obras': [h.como_dict() for h in self.heredadas if h.es_obra],
                'maniobras': [h.como_dict() for h in self.heredadas if not h.es_obra],
                **({'vinculantes': [h.como_dict() for h in self.vinculadas]} if self.vinculadas else {})}


def jugar_anios(entorno: EntornoAnios, elegir, *, semilla: int | None = None) -> dict[str, Any]:
    """Un episodio por años con la regla ``elegir(agente, observación, máscara)``; devuelve su resultado."""
    obs, _info = entorno.reset(seed=semilla)
    while entorno.agents:
        acciones = {a: int(elegir(a, obs[a]['observation'], obs[a]['action_mask'])) for a in entorno.agents}
        obs, *_ = entorno.step(acciones)
    return entorno.resultado('jugado')


def escalera_por_anios(entorno: EntornoAnios, *, semilla: int | None = 1) -> dict[str, Any]:
    """La escalera del conversor año a año, con la vara del entorno: cada alimentador, el escalón abierto de su
    escalera (la acción 1) cuando su máscara la deja; SET y sistema, nada (como ``masac_entorno.jugar_escalera`` sin
    transferencias). Es la referencia contra la que se mide lo que aprende el agente por años."""
    def elegir(a: str, _o, m) -> int:
        return 1 if entorno.estructura[a].nivel == 'alimentador' and len(m) > 1 and m[1] else NADA

    return jugar_anios(entorno, elegir, semilla=semilla)


def agentes_por_nivel(entorno: EntornoAnios | EntornoAgente) -> dict[str, int]:
    """Cuántos agentes de cada nivel tiene el entorno: sale de la red, no de un tamaño fijo (114:RF-13, RF-115)."""
    salida: dict[str, int] = {}
    for ag in entorno.estructura.values():
        salida[ag.nivel] = salida.get(ag.nivel, 0) + 1
    return salida


__all__ = (
    'SEPARADOR',
    'AniosError',
    'EntornoAnios',
    'Heredada',
    'RedUnida',
    'agentes_por_nivel',
    'contexto_unido',
    'escalera_por_anios',
    'heredar',
    'jugar_anios',
    'nombre_unido',
    'unir_redes',
)

"""Escenarios de demanda de los agentes y cambios de perfil entre alimentadores (spec 114, T2 y T20).

Dos cosas que la 114 pedía y no tenían código:

- 114:RF-5 (T2): entrenar también en las redes de los paquetes VNR-GIS públicos de otras distribuidoras (080), que no
  traen demanda medida. Su demanda se genera con las curvas medidas propias como patrón: el crecimiento anual que se
  observó en la máxima de los alimentadores propios y su valle, con cargas nuevas sorteadas, y se valida con lo medido
  cuando lo hay. Las redes con demanda medida usan su pronóstico (114:RF-47, ``coordinacion_agentes``).
- 114:RF-51 (c) (T20): una caída en un alimentador y una subida parecida en otro de su misma SET a la vez son una
  transferencia que nadie declaró (098); el agente de SET la ve en su observación.

Nada de aquí lee un fichero de una empresa ni fija un valor suyo: las curvas, los umbrales y las cargas nuevas se dan.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .digital_twin.oraculo import escalar_nodo
from .masac_entorno import EntornoAgenteError, jerarquia

#: 114:RF-93: el valle de una curva es su cuantil 5 %, no su mínimo: un corte de suministro (0 kW) no es un valle.
CUANTIL_VALLE = 0.05


# ------------------------------------------------------------------ patrón de las curvas propias (114:RF-93)
@dataclass(frozen=True)
class PatronDemanda:
    """Lo que las curvas medidas propias enseñan de la demanda: cómo crece su máxima y cuánto baja en valle."""

    #: De qué fuente y distribuidora son las curvas: el escenario lo anota en cada episodio (114:RF-94).
    origen: str
    #: Crecimiento anual de la máxima observado, uno por alimentador y par de años consecutivos.
    tasas: tuple[float, ...]
    #: Mediana, entre alimentadores y años, del valle frente a la máxima del mismo año.
    factor_valle: float
    alimentadores: int


def _limpia(serie: Iterable[Any]) -> np.ndarray:
    x = np.array([float(v) for v in serie if v is not None], dtype=float)
    return x[np.isfinite(x) & (x > 0)]


def patron_de_curvas(curvas: Mapping[str, Mapping[int, Sequence[float]]], *, origen: str) -> PatronDemanda:
    """114:RF-93: el patrón desde las curvas de cabecera medidas, ``{alimentador: {año: valores}}``.

    Un año sin valores positivos no cuenta; la tasa sale solo de años consecutivos, para que un año sin medición no
    pase por un crecimiento de dos. Sin ninguna tasa no hay patrón: no se inventa un crecimiento.
    """
    if not str(origen).strip():
        raise EntornoAgenteError('El patrón de demanda tiene que decir de qué fuente y distribuidora son sus curvas.')
    tasas: list[float] = []
    valles: list[float] = []
    usados = 0
    for _alimentador, por_anio in sorted(curvas.items()):
        maximas: dict[int, float] = {}
        for anio, serie in por_anio.items():
            x = _limpia(serie)
            if x.size:
                maximas[int(anio)] = float(x.max())
                valles.append(float(np.quantile(x, CUANTIL_VALLE)) / float(x.max()))
        propias = [maximas[a] / maximas[a - 1] - 1.0 for a in sorted(maximas) if a - 1 in maximas]
        tasas += propias
        usados += bool(propias)
    if not tasas:
        raise EntornoAgenteError('Las curvas no tienen dos años consecutivos medidos de ningún alimentador: no hay '
                                 'crecimiento observado con que generar la demanda.')
    return PatronDemanda(str(origen), tuple(tasas), float(np.median(valles)), usados)


# ------------------------------------------------------------------ escenarios de una red sin medición (114:RF-94)
def _zonas(grafo: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    return {ag.codigo: ag.nodos for ag in jerarquia(grafo).values() if ag.nivel == 'alimentador'}


def _con_demanda(d: Mapping[str, Any]) -> bool:
    return float(d.get('carga_p_mw', d.get('p_mw')) or 0.0) > 0


def escenario_de_patron(patron: PatronDemanda, grafo: Mapping[str, Any], *, periodo: int,
                        cargas_nuevas_por_anio: float = 0.0, kw_cargas_nuevas: Sequence[float] = (),
                        factor_potencia: float | None = None
                        ) -> Callable[[dict[str, Any], np.random.Generator], dict[str, Any]]:
    """114:RF-94: el escenario de cada episodio de una red sin demanda medida, para ``EntornoAgente(escenario=...)``.

    Sortea un año del periodo, una tasa del patrón por alimentador (la demanda de su zona por ``(1 + tasa) ** año``) y,
    si se piden, las cargas nuevas de cada alimentador (Poisson con ``cargas_nuevas_por_anio × año``), cada una en una
    barra con demanda de su zona, con una potencia de ``kw_cargas_nuevas`` y el factor de potencia dado. Es de esa red:
    con otra, no se aplica (cada red en su entorno, sin mezclar fuentes ni empresas).
    """
    if periodo < 1:
        raise EntornoAgenteError('El periodo de los escenarios tiene que ser de un año o más.')
    if cargas_nuevas_por_anio > 0 and not kw_cargas_nuevas:
        raise EntornoAgenteError('Se pidieron cargas nuevas sin decir sus potencias (kw_cargas_nuevas).')
    if cargas_nuevas_por_anio > 0 and not (factor_potencia and 0 < factor_potencia <= 1):
        raise EntornoAgenteError('Se pidieron cargas nuevas sin su factor de potencia (entre 0 y 1).')
    zonas = _zonas(grafo)
    propia = frozenset(grafo.get('nodos') or {})
    tasas = np.asarray(patron.tasas, dtype=float)
    kw = np.asarray([float(x) for x in kw_cargas_nuevas], dtype=float)
    tan_phi = math.tan(math.acos(factor_potencia)) if factor_potencia else 0.0

    def escenario(g: dict[str, Any], rng: np.random.Generator) -> dict[str, Any]:
        nodos = g.get('nodos') or {}
        if frozenset(nodos) != propia:
            raise EntornoAgenteError('El escenario se armó para otra red: cada red se entrena en su propio entorno.')
        anio = int(rng.integers(0, periodo + 1))
        factores: dict[str, float] = {}
        nuevas: list[dict[str, Any]] = []
        for codigo, zona in sorted(zonas.items()):
            f = float((1.0 + float(rng.choice(tasas))) ** anio)
            factores[codigo] = f
            if f != 1.0:
                for n in zona:
                    nodos[n] = escalar_nodo(nodos[n], f)
            cuantas = int(rng.poisson(cargas_nuevas_por_anio * anio)) if cargas_nuevas_por_anio > 0 else 0
            barras = sorted(n for n in zona if _con_demanda(nodos[n]))
            for _ in range(cuantas if barras else 0):
                n, p_kw = str(rng.choice(barras)), float(rng.choice(kw))
                p, q = p_kw / 1000.0, p_kw / 1000.0 * tan_phi
                d = dict(nodos[n])
                d['p_mw'] = float(d.get('p_mw') or 0.0) + p
                d['q_mvar'] = float(d.get('q_mvar') or 0.0) + q
                if 'carga_p_mw' in d:
                    d['carga_p_mw'] = float(d['carga_p_mw'] or 0.0) + p
                    d['carga_q_mvar'] = float(d.get('carga_q_mvar') or 0.0) + q
                nodos[n] = d
                nuevas.append({'alimentador': codigo, 'nodo': n, 'kw': p_kw})
        g['escenario_demanda'] = {'anio': anio, 'factores': factores, 'origen': patron.origen, 'generada': True,
                                  'cargas_nuevas': nuevas}
        return g

    return escenario


def validar_con_medidos(patron: PatronDemanda, maximas: Mapping[str, Mapping[int, float]], *,
                        origen_medidos: str) -> dict[str, Any]:
    """114:RF-95: qué parte del crecimiento medido de una red cae dentro del intervalo P05–P95 que genera el patrón.

    ``maximas`` son las máximas anuales medidas de sus alimentadores. Para cada par de años a ``k`` de distancia, el
    factor medido se compara con ``(1 + tasa) ** k`` en los cuantiles 5 y 95 de las tasas del patrón. Si el patrón sale
    de esas mismas curvas, se dice: no es una validación.
    """
    tasas = np.asarray(patron.tasas, dtype=float)
    dentro, fuera = 0, []
    for alimentador, por_anio in sorted(maximas.items()):
        anios = sorted(a for a, v in por_anio.items() if v is not None and math.isfinite(float(v)) and float(v) > 0)
        for i, a0 in enumerate(anios):
            for a1 in anios[i + 1:]:
                k = a1 - a0
                medido = float(por_anio[a1]) / float(por_anio[a0])
                bajo, alto = (float(np.quantile((1.0 + tasas) ** k, q)) for q in (0.05, 0.95))
                if bajo <= medido <= alto:
                    dentro += 1
                else:
                    fuera.append({'alimentador': alimentador, 'desde': a0, 'hasta': a1, 'medido': round(medido, 4),
                                  'p05': round(bajo, 4), 'p95': round(alto, 4)})
    total = dentro + len(fuera)
    avisos = ([f'el patrón sale de las mismas curvas ({patron.origen}): no es una validación']
              if str(origen_medidos).strip() == patron.origen else [])
    if not total:
        avisos.append('no hay dos años medidos de ningún alimentador con que validar')
    return {'origen_patron': patron.origen, 'origen_medidos': origen_medidos, 'dentro': dentro, 'total': total,
            'fraccion': round(dentro / total, 4) if total else None, 'fuera': fuera, 'avisos': avisos}


# ------------------------------------------------------------------ transferencias no declaradas (114:RF-96)
def transferencias_no_declaradas(curvas: Mapping[str, Sequence[float]], *, umbral: float, tolerancia: float,
                                 ventana: int) -> list[dict[str, Any]]:
    """114:RF-96: los instantes en que un alimentador baja y otro de su SET sube casi lo mismo, a la vez y para quedarse.

    ``curvas`` son las de cabecera de los alimentadores de una SET, alineadas en el tiempo. El escalón de cada uno es la
    media de las ``ventana`` muestras siguientes menos la de las ``ventana`` anteriores: una punta suelta no es una
    transferencia, un cambio de nivel sí. Cuenta si el que cede baja al menos ``umbral`` de su máxima y el que recibe
    sube lo mismo con una diferencia de hasta ``tolerancia`` de lo que bajó. Tras un hallazgo se salta su ventana.
    """
    if not 0 < umbral < 1 or not 0 <= tolerancia < 1 or ventana < 1:
        raise EntornoAgenteError('Los cambios de perfil piden umbral entre 0 y 1, tolerancia entre 0 y 1 y una ventana '
                                 'de al menos una muestra.')
    nombres = sorted(curvas)
    if len(nombres) < 2:
        return []
    largo = min(len(curvas[n]) for n in nombres)
    x = np.array([[float(v) if v is not None else np.nan for v in list(curvas[n])[:largo]] for n in nombres])
    maximas = np.nanmax(np.where(np.isfinite(x), x, np.nan), axis=1)
    eventos: list[dict[str, Any]] = []
    t = ventana
    while t <= largo - ventana:
        antes = np.nanmean(x[:, t - ventana:t], axis=1)
        despues = np.nanmean(x[:, t:t + ventana], axis=1)
        salto = despues - antes
        hallado = None
        for i in np.argsort(salto):                                     # el que más baja, primero
            if not (np.isfinite(salto[i]) and maximas[i] > 0 and -salto[i] >= umbral * maximas[i]):
                break
            for j in np.argsort(-salto):
                if j == i or not np.isfinite(salto[j]) or salto[j] <= 0:
                    continue
                if abs(salto[j] + salto[i]) <= tolerancia * -salto[i]:
                    hallado = (int(i), int(j))
                    break
            if hallado:
                break
        if hallado:
            i, j = hallado
            # La ventana cruza el umbral antes de llegar al escalón entero: el instante es el de mayor caída dentro de
            # la ventana siguiente (en la curva sintética del 2026-12-05 el primero daba 152 de los 300 kW).
            mejor, caida = t, float(-salto[i])
            for u in range(t + 1, min(t + ventana, largo - ventana) + 1):
                c = float(np.nanmean(x[i, u - ventana:u]) - np.nanmean(x[i, u:u + ventana]))
                if c > caida:
                    mejor, caida = u, c
            eventos.append({'cede': nombres[i], 'recibe': nombres[j], 'indice': mejor, 'kw': round(caida, 3),
                            'fraccion': round(caida / float(maximas[i]), 4)})
            t = mejor + ventana
        else:
            t += 1
    return eventos


def cambios_por_set(curvas: Mapping[str, Sequence[float]], grafo: Mapping[str, Any], *, umbral: float,
                    tolerancia: float, ventana: int) -> dict[str, list[dict[str, Any]]]:
    """Los de :func:`transferencias_no_declaradas` de cada SET de la red, con sus alimentadores de la jerarquía.

    Es lo que recibe ``EntornoAgente(cambios_perfil=...)``: el agente de cada SET los ve en su observación (RF-96).
    """
    salida: dict[str, list[dict[str, Any]]] = {}
    for ag in jerarquia(grafo).values():
        if ag.nivel == 'set':
            suyas = {a: curvas[a] for a in ag.alimentadores if a in curvas}
            salida[ag.codigo] = transferencias_no_declaradas(suyas, umbral=umbral, tolerancia=tolerancia,
                                                             ventana=ventana)
    return salida

"""MASAC en las transferencias de carga y los estudios de 2 o 3 alimentadores (spec 114, RF-59 a RF-62, RF-67).

El 2026-12-03, tras los entrenamientos de Colab, el usuario pidió: «MASAC podría hacer estudios eléctricos en 2 o 3
alimentadores, transferencias de carga en dos alimentadores o sistemas eléctricos por SET». En las obras de un sistema
entero MASAC no aprendió (39 agentes con recompensa común, acciones combinatorias); con 2 o 3 alimentadores y sus
maniobras, el espacio es pequeño y el control es lo que MASAC resuelve en los artículos de redes de distribución.

El entorno es el de la 114 (``EntornoAgente``) sobre la red de esos alimentadores con su camino a la fuente: los agentes
son los alimentadores, su SET y quien coordina las SET (el sistema, o uno común si son de sistemas distintos), y las
acciones, solo las transferencias de 114:RF-17 (o además las obras y las tomas, en un estudio). La referencia es la
mejor combinación de transferencias, recorriéndolas todas mientras sean pocas. Nada escribe en DIgSILENT.
"""
from __future__ import annotations

import itertools
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any

from .madrl_obras import subred
from .masac_entorno import EntornoAgente, EntornoAgenteError, ParametrosAgente, jerarquia
from .masac_sombra import clave_de_acierto

#: 114:RF-61: cuántos alimentadores tiene un estudio.
ALIMENTADORES_MIN, ALIMENTADORES_MAX = 2, 3
#: 114:RF-62: hasta cuántas combinaciones se recorren todas para la referencia.
MAX_COMBINACIONES = 256
#: Las acciones del entorno: solo transferencias (RF-60) o, en un estudio, también obras y tomas (RF-67).
ACCIONES = ('transferencias', 'todas')


def _codigo(agente: str) -> str:
    return agente.split(':', 1)[1]


def entorno_de_estudio(grafo: Mapping[str, Any], alimentadores: Sequence[str], p: ParametrosAgente, *,
                       acciones: str = 'transferencias', evaluador: Any = None,
                       protegidos: Iterable[str] = ()) -> EntornoAgente:
    """El ``ParallelEnv`` de 2 o 3 alimentadores con sus maniobras de transferencia (114:RF-59, RF-60).

    Si son de sistemas eléctricos distintos, un solo agente coordina sus SET: así se ofrecen las transferencias entre
    sistemas por su SET, que el agente de un sistema no ve. Si no son 2 o 3, o no hay ninguna transferencia entre
    ellos, no se forma y se dice qué falta (RF-61).
    """
    if acciones not in ACCIONES:
        raise EntornoAgenteError(f'Las acciones del estudio son {" o ".join(ACCIONES)}, no {acciones!r}.')
    pedidos = list(dict.fromkeys(str(a).strip() for a in alimentadores if str(a).strip()))
    if not ALIMENTADORES_MIN <= len(pedidos) <= ALIMENTADORES_MAX:
        raise EntornoAgenteError(f'Un estudio de transferencias es de {ALIMENTADORES_MIN} o {ALIMENTADORES_MAX} '
                                 f'alimentadores, no de {len(pedidos)}.')
    todos = jerarquia(grafo)
    faltan = [a for a in pedidos if f'alimentador:{a}' not in todos]
    if faltan:
        hay = ', '.join(sorted(_codigo(n) for n, ag in todos.items() if ag.nivel == 'alimentador')[:10])
        raise EntornoAgenteError(f'La red no tiene {", ".join(faltan)}; tiene: {hay}.')
    estructura: dict[str, dict[str, str]] = {}
    for a in pedidos:
        set_codigo = _codigo(todos[f'alimentador:{a}'].superior or '')
        estructura[a] = {'set': set_codigo, 'sistema': _codigo(todos[f'set:{set_codigo}'].superior or '')}
    sistemas = sorted({d['sistema'] for d in estructura.values()})
    if len(sistemas) > 1:
        # Entre sistemas, por su SET: un agente común coordina las SET de los dos (114:RF-60).
        comun = 'entre ' + ' y '.join(sistemas)
        estructura = {a: {**d, 'sistema': comun} for a, d in estructura.items()}
    red = subred(grafo, {n for a in pedidos for n in todos[f'alimentador:{a}'].nodos})
    if acciones == 'transferencias':
        p = replace(p, obras=replace(p.obras, candidatos=0), max_tomas=0, max_consignas=0, costo_banco_automatico=None)
    entorno = EntornoAgente(red, p, estructura=estructura, evaluador=evaluador, protegidos=protegidos)
    if not transferencias_del(entorno):
        raise EntornoAgenteError(f'Entre {", ".join(pedidos)} no hay ninguna transferencia posible: hace falta una '
                                 'maniobra abierta entre ellos y otra cerrada en el que cede.')
    entorno.estudio = {'alimentadores': pedidos, 'sistemas': sistemas, 'acciones': acciones}
    return entorno


def transferencias_del(entorno: EntornoAgente) -> list[tuple[str, int]]:
    """Los huecos de transferencia del entorno: (agente, índice)."""
    return [(a, i) for a in entorno.possible_agents for i, x in enumerate(entorno.huecos[a])
            if x is not None and x.tipo == 'transferencia']


def referencia_exhaustiva(entorno: EntornoAgente, *, max_combinaciones: int = MAX_COMBINACIONES) -> dict[str, Any]:
    """114:RF-62: la mejor combinación de transferencias, recorriéndolas todas, con la vara de 114:RF-19.

    Dos transferencias que cierran el mismo lazo o abren la misma maniobra no van juntas: la red dejaría de ser radial.
    """
    huecos = transferencias_del(entorno)
    unicas = list(dict.fromkeys(entorno.huecos[a][i].elemento for a, i in huecos))
    if 2 ** len(unicas) > max_combinaciones:
        raise EntornoAgenteError(f'{len(unicas)} transferencias son {2 ** len(unicas)} combinaciones: más de las '
                                 f'{max_combinaciones} que se recorren enteras.')
    costo_de = {entorno.huecos[a][i].elemento: entorno.huecos[a][i].costo for a, i in huecos}
    mejor: dict[str, Any] | None = None
    combinaciones = 0
    for bits in itertools.product((False, True), repeat=len(unicas)):
        elegidas = [e for e, b in zip(unicas, bits, strict=True) if b]
        partes = [m for e in elegidas for m in e.split('|')]
        if len(partes) != len(set(partes)):
            continue
        entorno.reset()
        for e in elegidas:
            cerrar, abrir = e.split('|')
            entorno._rama[cerrar]['cerrada'] = True                  # como ``_aplicar`` con una transferencia
            entorno._rama[abrir]['cerrada'] = False
        estado = entorno.medir(entorno.grafo, {})
        combinaciones += 1
        r = {'control': 'exhaustiva', 'en_norma': estado.en_norma, 'costo': 0.0,
             'costo_maniobras': sum((costo_de[e] for e in elegidas), 0.0),'perdidas_mw': estado.perdidas_mw,
             'vm_min': estado.maxima.vm_min, 'obras': [f'transferencia:{e}' for e in elegidas]}
        if mejor is None or clave_de_acierto(r) < clave_de_acierto(mejor):
            mejor = r
    entorno.reset()
    return {**(mejor or {}), 'combinaciones': combinaciones}

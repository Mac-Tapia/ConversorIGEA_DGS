"""Matriz de familias del gemelo: demanda, maniobras N-1 y obras de la escalera (082:RF-90 a RF-98).

Amplía la matriz de la 024 (RF-11, RF-12) y de la 027 (RF-4). El examen del 06-12 tenía 4 familias de calibración y la
cobertura conforme pide 9 (g ≥ 9 para ⌈(g+1)·0,9⌉ ≤ g): la demanda sola no hace familias, porque sus puntos comparten la
del estado topológico. Lo que hace familias son los estados distintos de la red que el operador puede tener de verdad:

- cada maniobra N-1 en un **interruptor o seccionador** cerrado (regla del operador: las transferencias y los cortes van
  en puntos de maniobra; abrir un tramo sin maniobra no es una operación posible);
- cada obra de la escalera (bancos, sección, terna, regulador y transferencia), como contrafactual propio.

Sobre cada estado, la demanda del hipercubo latino del valle medido a la punta (027:RF-4). Nada se inventa: la variante
sale de la red importada y su resultado lo mide DIgSILENT en una copia del proyecto (``tools/escenarios_pf.py``); aquí
solo se arma, se cuenta y se preselecciona con el oráculo en uso o con el flujo por fases en lote (082:RF-25).
"""
from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

import numpy as np

# 082:RF-94 a RF-96: la variante vive en ``variantes`` para que ``escenarios`` no importe este módulo.
from .variantes import (CAMPOS_DE_OBRA, VERSION_REPARTO, Variante, clave_de_escenario,  # noqa: F401
                        huella_de_obra, huella_de_variante, obra_canonica, variante_de)


#: 082:RF-92: las obras de la escalera que son contrafactuales del gemelo (clase de ``obras_pf.Obra`` → lo que es).
OBRAS_DE_LA_ESCALERA = {'condensador': 'banco', 'seccion': 'sección', 'terna': 'terna', 'regulador': 'regulador',
                        'maniobra': 'transferencia'}


#: Los factores fijos de la 024 cuando no hay curvas de cabecera de las que sacar el rango medido.
FACTORES_FIJOS = (0.7, 0.85, 1.0, 1.15, 1.3)

#: 082:RF-91: las clases que son un punto de maniobra (acoplador o interruptor de cubículo).
CLASES_DE_MANIOBRA = ('ElmCoup', 'StaSwitch')



# ------------------------------------------------------------------ elementos del grafo por su nombre
def _nombre(ident: str) -> str:
    """``ElmCoup:Red\\CAB_F1.ElmCoup`` → ``CAB_F1``; un identificador corto se queda como está."""
    ultimo = str(ident).split(':', 1)[-1].rsplit('\\', 1)[-1]
    return ultimo.rsplit('.', 1)[0] if '.' in ultimo else ultimo


def _es(ident: str, nombre: str, clase: str) -> bool:
    ident = str(ident)
    return ident == nombre or ident.endswith(f'\\{nombre}.{clase}') or ident == f'{clase}:{nombre}'


def _ramas_de_maniobra(grafo: Mapping[str, Any], maniobra: str) -> list[int]:
    """Las ramas del grafo que abre una maniobra: el acoplador, o el tramo cuyo cubículo lleva el interruptor."""
    clase, _, nombre = maniobra.partition(':')
    objetivo = 'ElmCoup' if clase == 'ElmCoup' else 'ElmLne'
    return [i for i, r in enumerate(grafo.get('ramas') or [])
            if r.get('clase', objetivo) == objetivo and _es(r.get('id', ''), nombre, objetivo)]


def maniobras_del_grafo(grafo: Mapping[str, Any], extra: Iterable[str] = ()) -> list[str]:
    """082:RF-91: los puntos de maniobra cerrados: los acopladores del grafo y los interruptores de cubículo que lista la
    copia (``extra``, ``StaSwitch:<tramo>``). Un tramo sin maniobra, un transformador o un enlace que ya está abierto no
    son una N-1 que el operador pueda hacer."""
    out = {f'ElmCoup:{_nombre(r["id"])}' for r in grafo.get('ramas') or []
           if r.get('clase') == 'ElmCoup' and r.get('cerrada', True)}
    for m in extra:
        clase = str(m).partition(':')[0]
        if clase in CLASES_DE_MANIOBRA and (not grafo.get('ramas') or any(
                (grafo['ramas'][i].get('cerrada', True)) for i in _ramas_de_maniobra(grafo, str(m)))):
            out.add(str(m))
    return sorted(out)


def _obra_en_la_red(grafo: Mapping[str, Any], obra: Mapping[str, Any]) -> bool:
    """082:RF-93: la obra va sobre lo que la red tiene; una barra o un tramo que no está no se inventa."""
    nodos, ramas = grafo.get('nodos') or {}, grafo.get('ramas') or []
    if not nodos:
        return True                       # sin grafo no se puede comprobar: lo dirá DIgSILENT
    clase = obra.get('clase')
    if clase == 'condensador':
        return any(_es(n, str(obra.get('barra') or ''), 'ElmTerm') for n in nodos)
    tramos = list(obra.get('tramos') or ()) + ([obra['tramo']] if obra.get('tramo') else [])
    if clase == 'maniobra':
        tramos = []
        for nombre, cl in ((obra.get('maniobra'), obra.get('maniobra_clase')), (obra.get('enlace'), obra.get('enlace_clase'))):
            if not nombre or not _ramas_de_maniobra(grafo, f"{'ElmCoup' if cl == 'ElmCoup' else 'StaSwitch'}:{nombre}"):
                return False
        return True
    # Sección y terna sin tramos van a la troncal (016:RF-6): las elige la obra en DIgSILENT.
    return all(any(_es(r.get('id', ''), t, 'ElmLne') for r in ramas) for t in tramos)


def obras_de_la_escalera(grafo: Mapping[str, Any], obras: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """082:RF-92: las obras de la escalera sobre la red, una vez cada una, en un orden que no depende del espacio."""
    unicas: dict[str, dict[str, Any]] = {}
    for o in obras:
        if o.get('clase') in OBRAS_DE_LA_ESCALERA and _obra_en_la_red(grafo, o):
            canonica = {k: v for k, v in o.items() if k != 'id'}
            unicas.setdefault(huella_de_obra(canonica), canonica)
    return [unicas[k] for k in sorted(unicas)]


def matriz_familias(grafo: Mapping[str, Any], factores: Sequence[float], *, maniobras: Iterable[str] = (),
                    obras: Iterable[Mapping[str, Any]] = (), contingencias: int | None = None,
                    semilla: int = 0) -> list[Variante]:
    """082:RF-90 a RF-92: los factores de demanda sobre el estado intacto, sobre cada maniobra N-1 y sobre cada obra.

    ``contingencias`` sortea, con ``semilla``, cuántas maniobras entran (todas sin él). Determinista.
    """
    factores = [float(f) for f in factores]
    candidatas = maniobras_del_grafo(grafo, maniobras)
    if contingencias is not None:
        candidatas = sorted(random.Random(semilla).sample(candidatas, min(int(contingencias), len(candidatas))))
    estados: list[tuple[tuple[str, ...], Mapping[str, Any] | None]] = [((), None)]
    estados += [((m,), None) for m in candidatas]
    estados += [((), o) for o in obras_de_la_escalera(grafo, obras)]
    return [Variante(f, abiertas, obra) for abiertas, obra in estados for f in factores]


def contar_familias(variantes: Iterable[Variante], proyecto: str = 'P', alimentadores: Sequence[str] = ('F',)) -> int:
    """Cuántas familias dan las variantes con la misma función que reparte el búfer (``escenarios.familia``)."""
    from .escenarios import familia

    return len({familia({'nativo': {'project': proyecto, 'feeders': list(alimentadores)},
                         'accion': {'escenario': v.escenario()}}) for v in variantes})


# ------------------------------------------------------------------ la variante sobre el grafo
def aplicar_variante(grafo: Mapping[str, Any], v: Variante) -> dict[str, Any]:
    """El grafo de la variante, para preseleccionar (082:RF-97): la demanda escalada, las maniobras abiertas y lo que la
    obra cambia en el grafo. Es una aproximación para ordenar: la sección y el regulador no cambian el grafo (su tipo y
    su consigna los pone DIgSILENT), y el resultado de verdad lo mide DIgSILENT. Nunca añade barras ni cargas."""
    from .muestra_radial import escalar_nodo

    nodos = {n: escalar_nodo(d, v.factor_carga) for n, d in (grafo.get('nodos') or {}).items()}
    ramas = [dict(r) for r in grafo.get('ramas') or []]
    for m in v.maniobras_abiertas:
        for i in _ramas_de_maniobra(grafo, m):
            ramas[i]['cerrada'] = False
    o = v.obra or {}
    if o.get('clase') == 'condensador':
        q = float(o.get('q_kvar') or 0.0) / 1000.0
        for n, d in nodos.items():
            if _es(n, str(o.get('barra') or ''), 'ElmTerm'):
                # 045:RF-3: un banco, no una carga; la potencia neta lo descuenta como ``oraculo.escalar_nodo``.
                d['banco_q_mvar'] = float(d.get('banco_q_mvar') or 0.0) + q
                d['q_mvar'] = float(d.get('q_mvar') or 0.0) - q
                break
    elif o.get('clase') == 'terna':
        for t in list(o.get('tramos') or ()) + ([o['tramo']] if o.get('tramo') else []):
            for r in ramas:
                if r.get('clase', 'ElmLne') == 'ElmLne' and _es(r.get('id', ''), t, 'ElmLne'):
                    # Una terna más del mismo tipo: la impedancia a la mitad y la corriente al doble (una terna antes).
                    r['r_ohm'], r['x_ohm'] = r['r_ohm'] / 2.0, r['x_ohm'] / 2.0
                    r['inom_ka'] = float(r.get('inom_ka') or 0.0) * 2.0
    elif o.get('clase') == 'maniobra':
        for nombre, clase, cerrar in ((o.get('enlace'), o.get('enlace_clase'), True),
                                      (o.get('maniobra'), o.get('maniobra_clase'), False)):
            for i in _ramas_de_maniobra(grafo, f"{'ElmCoup' if clase == 'ElmCoup' else 'StaSwitch'}:{nombre}"):
                ramas[i]['cerrada'] = cerrar
    return {**grafo, 'nodos': nodos, 'ramas': ramas}


def _con_tension(grafo: Mapping[str, Any]) -> set[str]:
    """Las barras a las que llega una fuente por ramas cerradas."""
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True):
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    vistos = {n for n, d in (grafo.get('nodos') or {}).items() if d.get('fuente')}
    pila = list(vistos)
    while pila:
        for w in vecinos.get(pila.pop(), ()):
            if w not in vistos:
                vistos.add(w)
                pila.append(w)
    return vistos


def _carga_con_tension(grafo: Mapping[str, Any]) -> bool:
    vivos = _con_tension(grafo)
    return any(n in vivos and float(d.get('carga_p_mw', d.get('p_mw')) or 0.0) > 0
               for n, d in (grafo.get('nodos') or {}).items())


# ------------------------------------------------------------------ preselección (082:RF-97)
def _puntuar_con_fisica(grafo: Mapping[str, Any], grupo: Sequence[Variante], exponente: float) -> list[dict[str, Any]]:
    """El flujo por fases en lote de la 082:RF-25 sobre los puntos de demanda de un estado: la red se arma una vez y cada
    punto solo cambia su demanda, que es lineal en el factor (``escalar_nodo``): s(f) = s(0) + f·(s(1) − s(0))."""
    from . import flujo_fases
    from .muestra_radial import muestra, sistema_de

    m1 = muestra(aplicar_variante(grafo, Variante(1.0, grupo[0].maniobras_abiertas, grupo[0].obra)))
    m0 = muestra(aplicar_variante(grafo, Variante(0.0, grupo[0].maniobras_abiertas, grupo[0].obra)))
    demandas = [m0.s_carga + v.factor_carga * (m1.s_carga - m0.s_carga) for v in grupo]
    soluciones = flujo_fases.resolver_red_lote(sistema_de(m1), demandas, exponente=exponente)
    vivos = np.asarray(m1.alimentado, dtype=bool) if m1.alimentado is not None else np.ones(len(m1.ids), bool)
    out = []
    for v, sol in zip(grupo, soluciones, strict=True):
        tension = np.asarray(sol.v)[vivos]
        out.append({'puntuacion': -float(tension.min()) if sol.convergio and tension.size else -np.inf,
                    'v_min': float(tension.min()) if tension.size else None, 'convergio': bool(sol.convergio),
                    'motivo': '' if sol.convergio else 'el flujo físico no converge: va después'})
    return out


def preseleccionar(grafo: Mapping[str, Any], variantes: Sequence[Variante], n: int, *,
                   incertidumbre_de: Callable[[Mapping[str, Any]], Callable[[Any], float] | None] | None = None,
                   hechos: Iterable[str] = (), exponente: float = 0.0) -> tuple[list[Variante], list[dict[str, Any]]]:
    """082:RF-97: los ``n`` escenarios que valen la hora de DIgSILENT, y por qué.

    Con el oráculo en uso, ``incertidumbre_de(grafo)`` da la incertidumbre del aprendizaje activo (024:RF-40) sobre el
    estado de la variante; sin él, el flujo por fases en lote (082:RF-25) da la tensión mínima y va primero la más
    exigida. Se toma una variante de cada familia antes que la segunda de ninguna: lo que falta es familias (g ≥ 9), no
    puntos. Fuera las que dejan sin tensión toda la carga, que no enseñan nada, y las ya simuladas.
    """
    from .escenarios import Escenario

    hechos = set(hechos)
    grupos: dict[tuple, list[Variante]] = {}
    for v in variantes:
        if v.clave not in hechos:
            grupos.setdefault(v.familia_local, []).append(v)
    informe: list[dict[str, Any]] = []
    colas: list[tuple[float, list[tuple[float, Variante]]]] = []
    for clave in sorted(grupos, key=str):
        grupo = grupos[clave]
        filas: list[dict[str, Any]] = [{} for _ in grupo]
        if grafo.get('nodos'):
            estado = aplicar_variante(grafo, Variante(1.0, grupo[0].maniobras_abiertas, grupo[0].obra))
            if not _carga_con_tension(estado):
                filas = [{'puntuacion': None, 'motivo': 'deja sin tensión toda la carga: no enseña'} for _ in grupo]
            else:
                duda = incertidumbre_de(estado) if incertidumbre_de is not None else None
                if duda is not None:
                    filas = [{'puntuacion': float(duda(Escenario(v.factor_carga))), 'motivo': ''} for v in grupo]
                else:
                    filas = _puntuar_con_fisica(grafo, grupo, exponente)
        cola = []
        for v, f in zip(grupo, filas, strict=True):
            informe.append({'clave': v.clave, 'factor_carga': v.factor_carga,
                            'maniobras_abiertas': list(v.maniobras_abiertas),
                            'obra': (v.obra or {}).get('clase'), **{k: x for k, x in f.items() if k != 'puntuacion'},
                            'motivo': f.get('motivo') or ''})
            if f.get('puntuacion', 0.0) is not None:
                cola.append((float(f.get('puntuacion', 0.0)), v))
        if cola:
            # Sin grafo ni oráculo (puntuación 0), la diversidad de la 024: primero el punto más alejado del nominal.
            cola.sort(key=lambda p: (-p[0], -abs(p[1].factor_carga - 1.0), p[1].clave))
            colas.append((cola[0][0], cola))
    colas.sort(key=lambda c: (-c[0], c[1][0][1].clave))
    elegidas: list[Variante] = []
    ronda = 0
    while len(elegidas) < n and any(ronda < len(c) for _, c in colas):
        elegidas += [c[ronda][1] for _, c in colas if ronda < len(c)][:n - len(elegidas)]
        ronda += 1
    return elegidas, informe


def contar_red(grafo: Mapping[str, Any], factores: Sequence[float], *, maniobras: Iterable[str] = (),
               obras: Iterable[Mapping[str, Any]] = ()) -> dict[str, int]:
    """082:RF-98: lo que daría la matriz sobre una red, solo contando, sin DIgSILENT ni flujo."""
    variantes = matriz_familias(grafo, factores, maniobras=maniobras, obras=obras)
    estados = {v.familia_local: v for v in variantes}
    con_carga = sum(1 for v in estados.values()
                    if _carga_con_tension(aplicar_variante(grafo, Variante(1.0, v.maniobras_abiertas, v.obra))))
    return {'familias': contar_familias(variantes), 'maniobras': sum(1 for a, _o in estados if a),
            'obras': sum(1 for _a, o in estados if o), 'escenarios': len(variantes), 'familias_con_carga': con_carga}

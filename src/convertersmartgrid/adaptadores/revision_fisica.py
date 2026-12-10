"""Revisión física de la red que lee el oráculo de «Con proyecto» (spec 087, RF-89 y RF-90).

Por qué. Ica (2026-12-09): «Con proyecto» de un sistema de 30 alimentadores no convergía antes de ninguna obra. El
oráculo de la escalera solo sabía culpar a cargas nuevas (RF-76); si ni sin ellas convergía, se rendía con
``red_sin_cargas_no_converge`` y la web decía «hay que corregir la red de partida», sin que nadie la corrigiera.
Usuario: «quién corrige en físico lo que no converge por algún elemento o tipo mal conectado, mal puesto o de capacidad
equivocada; el oráculo debe verlo todo».

Aquí se revisa, elemento por elemento, el grafo que lee ``tools/obras_pf.py`` (``datos_oraculo``) y cada hallazgo lleva
su corrección física, en la forma de las obras de la escalera para que el oráculo la calcule y DIgSILENT la aplique con
su variación:

* un tramo de línea con largo y sin impedancia (su tipo tiene R1 = X1 = 0, como avisa ``adaptadores/oraculo.py`` antes de
  importar) o sin capacidad: el tramo pasa al tipo del catálogo que cubre la capacidad de los tramos vecinos. Un
  acoplador o un puente sin largo, con z≈0 e inom 0, no es un error (082:RF-31: así los lee el gemelo);
* un transformador de SED cuya carga existente, la que ya tenía la red sin las cargas nuevas de este trabajo, pasa de su
  nominal: el transformador por el de su ficha (020:RF-6 a RF-12, ``trafos_sed.proponer``, como la calibración de la
  101). El que pasa por las cargas nuevas es de la escalera (RF-84), que lo hace competir por costo;
* barras con carga sin camino a una fuente (islas): la rama abierta que las une a una barra con tensión;
* un tramo que une barras de distinta tensión: está mal conectado y se dice, sin obra automática.

Puro: no habla con DIgSILENT.
"""
from __future__ import annotations

import math
from collections import deque
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from .digital_twin.evolutivo import nombre_corto
from ..aplicacion.estudios_pf import CON_PROYECTO

#: Por debajo de esta impedancia (Ω) un tramo con largo no tiene impedancia: su tipo trae R1 = X1 = 0.
Z_NULA_OHM = 1e-6
#: Un tramo más corto que esto (km) es un puente: se calcula como conexión, igual que el acoplador (082:RF-31).
LARGO_PUENTE_KM = 1e-4
#: La carga existente de un transformador de SED por encima de este % de su nominal es un error de la red de partida.
SOBRECARGA_TRAFO_PCT = 100.0
#: Diferencia relativa de tensión nominal entre los dos extremos de un tramo desde la que está mal conectado.
TOLERANCIA_TENSION = 0.10
#: Por debajo de esta tensión (kV) la barra es la de baja de una SED.
KV_BAJA_MAX = 1.0


def _clase(r: Mapping[str, Any]) -> str:
    return str(r.get('clase') or 'ElmLne')


def _largo(r: Mapping[str, Any]) -> float:
    return float(r.get('largo_km') or r.get('km') or 0.0)


def _vecinos(ramas: Sequence[Mapping[str, Any]]) -> dict[str, list[tuple[str, int]]]:
    """Por barra, sus vecinas por las ramas cerradas, con el índice de la rama."""
    out: dict[str, list[tuple[str, int]]] = {}
    for i, r in enumerate(ramas):
        if not r.get('cerrada', True):
            continue
        a, b = str(r.get('desde')), str(r.get('hasta'))
        out.setdefault(a, []).append((b, i))
        out.setdefault(b, []).append((a, i))
    return out


def _potencia(d: Mapping[str, Any]) -> float:
    return math.hypot(float(d.get('p_mw') or 0.0), float(d.get('q_mvar') or 0.0))


def _alimentadores(nodos: Mapping[str, Any], vecinos: Mapping[str, list[tuple[str, int]]],
                   semillas: Mapping[str, str]) -> dict[str, str]:
    """De qué alimentador es cada barra: el de la semilla más cercana por las ramas cerradas, sin cruzar una fuente.

    Las semillas son las barras que se saben de un alimentador (las de media que lee la escalera y las de sus cargas
    nuevas). Una barra a la que no llega ninguna queda sin alimentador y su obra no se aplica sola (se dice)."""
    de = {n: f for n, f in semillas.items() if n in nodos}
    cola = deque(sorted(de))
    while cola:
        u = cola.popleft()
        if (nodos.get(u) or {}).get('fuente'):
            continue
        for w, _i in vecinos.get(u, []):
            if w not in de:
                de[w] = de[u]
                cola.append(w)
    return de


def _tipo_que_cubre(tipos: Mapping[str, Mapping[str, Any]], amperios_ka: float) -> str | None:
    """El tipo del catálogo con impedancia y la menor capacidad que cubre ``amperios_ka``; si ninguno, el de más
    capacidad. ``None`` sin catálogo."""
    validos = sorted(((float(t.get('sline') or 0.0), n) for n, t in tipos.items()
                      if float(t.get('sline') or 0.0) > 0
                      and (float(t.get('rline') or 0.0) > 0 or float(t.get('xline') or 0.0) > 0)))
    if not validos:
        return None
    return next((n for s, n in validos if s >= amperios_ka), validos[-1][1])


def _fichas_validas(fichas: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """Las fichas del perfil (o del conversor, 020:RF-63) validadas como las lee la calibración (020:RF-31)."""
    if not fichas:
        return None
    if all(isinstance(k, (int, float)) for t in fichas.get('tablas') or [] for k in (t.get('fichas') or {})):
        return dict(fichas)
    from ..dominio.perfil_empresa import PerfilError, transformadores_sed

    try:
        return transformadores_sed({'calibracion': {'transformadores_sed': dict(fichas)}})
    except PerfilError:
        return None


def revisar(grafo: Mapping[str, Any], *, existente: Mapping[str, Mapping[str, Any]] | None = None,
            tipos: Mapping[str, Mapping[str, Any]] | None = None, fichas: Mapping[str, Any] | None = None,
            semillas: Mapping[str, str] | None = None) -> list[dict[str, Any]]:
    """087:RF-89: los errores físicos del grafo, elemento por elemento, cada uno con su corrección.

    ``existente``: los nodos con la demanda que ya tenía la red, sin las cargas nuevas del trabajo (la del oráculo); sin
    él, la del grafo. ``tipos``: el catálogo de líneas por nombre (``rline``, ``xline`` en Ω/km, ``sline`` en kA).
    ``fichas``: las de transformadores de SED. ``semillas``: barra → alimentador, para saber de quién es cada obra.

    Cada hallazgo: ``clase`` (``impedancia_nula``, ``sin_capacidad``, ``transformador_sobrecargado``, ``isla`` o
    ``tension_distinta``), ``elemento`` (nombre corto), ``alimentador``, ``detalle`` en palabras del operador y ``obra``
    (la de la escalera que lo corrige) o ``propuesta`` (lo que hay que hacer en DIgSILENT si no hay obra automática).
    """
    nodos = dict(grafo.get('nodos') or {})
    demanda = dict(existente) if existente is not None else nodos
    ramas = list(grafo.get('ramas') or [])
    tipos = dict(tipos or {})
    fichas_ok = _fichas_validas(fichas)
    vecinos = _vecinos(ramas)
    de = _alimentadores(nodos, vecinos, semillas or {})
    hallazgos: list[dict[str, Any]] = []

    def alim(*barras: str) -> str | None:
        return next((de[b] for b in barras if b in de), None)

    # --- tramos de línea: impedancia nula, sin capacidad y tensión distinta en sus extremos
    for i, r in enumerate(ramas):
        if _clase(r) != 'ElmLne':
            continue
        a, b = str(r.get('desde')), str(r.get('hasta'))
        corto, largo = nombre_corto(str(r.get('id'))), _largo(r)
        kv_a, kv_b = float((nodos.get(a) or {}).get('kv') or 0.0), float((nodos.get(b) or {}).get('kv') or 0.0)
        if kv_a > 0 and kv_b > 0 and abs(kv_a - kv_b) > TOLERANCIA_TENSION * max(kv_a, kv_b):
            hallazgos.append({'clase': 'tension_distinta', 'elemento': corto, 'alimentador': alim(a, b),
                              'detalle': f'el tramo {corto} une una barra de {kv_a:g} kV con una de {kv_b:g} kV',
                              'obra': None,
                              'propuesta': 'conectarlo a barras de su tensión o poner entre ellas el transformador que '
                                           'falta; está mal conectado y no hay obra que lo corrija sola'})
            continue
        if largo <= LARGO_PUENTE_KM:
            continue                                     # 082:RF-31: un puente sin largo se calcula como acoplador
        z = math.hypot(float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0))
        sin_z, sin_i = z < Z_NULA_OHM, float(r.get('inom_ka') or 0.0) <= 0
        if not (sin_z or sin_i):
            continue
        capacidad = max([float(ramas[j].get('inom_ka') or 0.0) for n in (a, b) for _w, j in vecinos.get(n, [])
                         if j != i and _clase(ramas[j]) == 'ElmLne'] + [float(r.get('inom_ka') or 0.0)])
        tipo = _tipo_que_cubre(tipos, capacidad)
        clase = 'impedancia_nula' if sin_z else 'sin_capacidad'
        detalle = (f'el tramo {corto} tiene {largo:.3f} km y su tipo no tiene impedancia (R1 = X1 = 0)' if sin_z
                   else f'el tramo {corto} tiene {largo:.3f} km y su tipo no tiene corriente nominal')
        h = {'clase': clase, 'elemento': corto, 'alimentador': alim(a, b), 'detalle': detalle,
             'obra': None, 'propuesta': None}
        if tipo is None:
            h['propuesta'] = 'cambiar su tipo por uno del catálogo con impedancia y capacidad; no hay catálogo leído'
        else:
            h['obra'] = {'clase': 'seccion', 'alimentador': h['alimentador'], 'casos': [CON_PROYECTO],
                         'tramos': [corto], 'tipo': {'nombre': tipo}, 'correccion_fisica': clase}
            h['propuesta'] = f'el tramo {corto} con el tipo {tipo} del catálogo'
        hallazgos.append(h)

    # --- transformadores de SED con su carga existente sobre la nominal
    for i, r in enumerate(ramas):
        if _clase(r) != 'ElmTr2' or not r.get('cerrada', True):
            continue
        a, b = str(r.get('desde')), str(r.get('hasta'))
        kv_a, kv_b = float((nodos.get(a) or {}).get('kv') or 0.0), float((nodos.get(b) or {}).get('kv') or 0.0)
        alta, baja = (a, b) if kv_a >= kv_b else (b, a)
        kv_alta, kv_baja = max(kv_a, kv_b), min(kv_a, kv_b)
        if not kv_baja or kv_baja >= KV_BAJA_MAX:
            continue                                     # solo los de SED; el de una SET es del PIT
        # La carga que cuelga de su barra de baja sin volver a la de alta ni a una fuente (radial).
        vistos, pila, radial = {baja}, [baja], True
        while pila and radial:
            u = pila.pop()
            for w, j in vecinos.get(u, []):
                if j == i or w in vistos:
                    continue
                if w == alta or (nodos.get(w) or {}).get('fuente'):
                    radial = False
                    break
                vistos.add(w)
                pila.append(w)
        if not radial:
            continue
        kva_carga = 1000.0 * sum(_potencia(demanda.get(n) or {}) for n in vistos)
        unidades = max(int(r.get('unidades') or 1), 1)
        strn = float((r.get('tipo') or {}).get('strn') or 0.0)
        nominal = (strn * 1000.0 * unidades if strn
                   else float(r.get('inom_ka') or 0.0) * math.sqrt(3) * kv_alta * 1000.0)
        if nominal <= 0 or kva_carga <= nominal * SOBRECARGA_TRAFO_PCT / 100.0:
            continue
        corto = nombre_corto(str(r.get('id')))
        sed = nombre_corto(baja)
        h = {'clase': 'transformador_sobrecargado', 'elemento': corto, 'alimentador': alim(alta, baja),
             'detalle': (f'el transformador {corto} de {nominal:g} kVA lleva {kva_carga:.0f} kVA de carga existente '
                         f'({100.0 * kva_carga / nominal:.0f} %)'),
             'obra': None, 'propuesta': None}
        if fichas_ok is None:
            h['propuesta'] = ('cambiarlo por el de su ficha; el perfil no trae fichas de transformadores '
                              '(calibracion.transformadores_sed)')
        else:
            from ..aplicacion.trafos_sed import nombre_tipo, proponer

            prop = proponer(kva_carga, kv_alta, fichas_ok['tablas'], float(fichas_ok['umbral_carga_pct']))
            if prop.get('kva') is None:
                h['propuesta'] = f"cambiarlo por el de su ficha: {prop.get('motivo')}"
            else:
                h['obra'] = {'clase': 'transformador', 'alimentador': h['alimentador'], 'casos': [CON_PROYECTO],
                             'sed': sed, 'transformador': corto, 'kva_antes': strn * 1000.0 if strn else None,
                             'unidades_antes': unidades, 'kva': float(prop['kva']),
                             'unidades': int(prop.get('unidades') or 1), 'po_w': prop.get('po_w'),
                             'pc_w': prop.get('pc_w'), 'io_pct': prop.get('io_pct'), 'uk_pct': prop.get('uk_pct'),
                             'norma': prop.get('norma'), 'codigo': prop.get('codigo'),
                             # 020:RF-21: el nombre del tipo propio, con sus tensiones, como el de la escalera (RF-86).
                             'tipo_nuevo': nombre_tipo(float(prop['kva']), str(prop.get('codigo') or ''), kv_alta,
                                                       kv_baja * 1000.0, None),
                             'kva_carga': round(kva_carga, 1), 'carga_pct_prevista': prop.get('carga_pct_prevista'),
                             'correccion_fisica': 'transformador_sobrecargado'}
                h['propuesta'] = (f"el transformador {corto} por {int(prop.get('unidades') or 1)} × {prop['kva']:g} kVA "
                                  f"de la ficha ({prop.get('norma')})")
        hallazgos.append(h)

    # --- islas: barras con carga sin camino a una fuente
    alimentadas = {n for n, d in nodos.items() if d.get('fuente')}
    cola = deque(sorted(alimentadas))
    while cola:
        u = cola.popleft()
        for w, _j in vecinos.get(u, []):
            if w not in alimentadas:
                alimentadas.add(w)
                cola.append(w)
    vistas: set[str] = set()
    for n in sorted(nodos):
        if n in alimentadas or n in vistas or _potencia(demanda.get(n) or {}) <= 0:
            continue
        isla, pila = {n}, [n]
        while pila:
            u = pila.pop()
            for w, _j in vecinos.get(u, []):
                if w not in isla:
                    isla.add(w)
                    pila.append(w)
        vistas |= isla
        puente = next((r for r in ramas if not r.get('cerrada', True)
                       and ((str(r.get('desde')) in isla and str(r.get('hasta')) in alimentadas)
                            or (str(r.get('hasta')) in isla and str(r.get('desde')) in alimentadas))), None)
        kw = 1000.0 * sum(float((demanda.get(x) or {}).get('p_mw') or 0.0) for x in isla)
        corto = nombre_corto(n)
        hallazgos.append({
            'clase': 'isla', 'elemento': corto, 'alimentador': alim(*sorted(isla)),
            'detalle': f'{len(isla)} barras desde {corto} con {kw:.0f} kW de carga no tienen camino a ninguna fuente',
            'obra': None,
            'propuesta': (f"cerrar {nombre_corto(str(puente.get('id')))}, que las une a una barra con tensión"
                          if puente is not None else 'conectarlas a su alimentador: ninguna rama abierta las une a una '
                                                     'barra con tensión')})
    return hallazgos


def obras_de(hallazgos: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """087:RF-90: las obras de los hallazgos que tienen una (las que el oráculo calcula y DIgSILENT aplica)."""
    return [dict(h['obra']) for h in hallazgos if h.get('obra')]


def frase(revision: Mapping[str, Any]) -> str:
    """087:RF-89, RF-90: lo que halló la revisión física, en palabras del operador, para el Registro y el informe."""
    hallazgos = list(revision.get('hallazgos') or [])
    if not hallazgos:
        return 'La revisión física del oráculo no halla ningún elemento mal puesto, mal conectado o de capacidad equivocada.'
    partes = [f"{h['detalle']}: {h.get('propuesta') or 'sin corrección automática'}" for h in hallazgos]
    if revision.get('explica'):
        cierre = ('Con esas correcciones el oráculo converge'
                  + (' con todas las cargas nuevas' if revision.get('converge_con') else ' sin las cargas nuevas')
                  + ': se aplican en «Con proyecto» como obras de corrección antes de la escalera.')
    else:
        cierre = 'Esas correcciones no bastan para que el oráculo converja: se buscan las cargas que lo impiden.'
    return 'Revisión física del oráculo: ' + '; '.join(partes) + '. ' + cierre

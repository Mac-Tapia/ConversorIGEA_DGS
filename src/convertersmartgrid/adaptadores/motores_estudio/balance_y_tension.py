"""Balance de fases, condensadores y perfil de tensión con el motor abierto (117:RF-16, RF-17).

Balance de fases. El desbalance de corriente de un alimentador es el de su cabecera (la desviación máxima de una fase
sobre la media de las tres, NEMA MG-1) y el de tensión, el peor de sus barras trifásicas (la misma medida sobre las
tensiones de fase). Las cargas que se pueden mover son los ramales monofásicos: lo que cuelga de una barra de una fase
cuyo padre tiene más de una. Se reparten de mayor a menor demanda en la fase menos cargada que el padre tiene (el
reparto LPT de Graham), y cada movimiento se queda solo si acerca las tres fases; el flujo por fases dice después
cuánto bajó el desbalance de verdad.

Condensadores y perfil. Un banco se prueba en cada barra de media; entra el que más mejora en la máxima (primero las
violaciones, luego las pérdidas) sin subir la tensión fuera de norma en el valle (094, «valle por optimización»). El
módulo de banco es el de cada tensión, del perfil (``bancos_mvar_por_kv``): no se supone ninguno. El perfil de tensión
elige la consigna de las fuentes que deja menos violaciones en la máxima y en el valle a la vez.
"""
from __future__ import annotations

import copy
import time
from collections.abc import Iterable, Mapping
from typing import Any

from ...dominio.motor_estudios import FueraDeAlcance, ResultadoEstudio
from ..digital_twin.muestra_radial import escalar_nodo
from ..madrl_obras import arbol_de
from .caso import demanda_de
from .red import (
    FASES,
    Flujo,
    alimentadores,
    huella,
    resolver,
    resultado,
    violaciones_de_flujo,
)

# ------------------------------------------------------------------ balance de fases


def desbalance(valores: Iterable[float]) -> float | None:
    """La desviación máxima sobre la media (NEMA): 0 equilibrado; ``None`` sin tres valores con media."""
    x = [float(v) for v in valores]
    if len(x) != 3 or sum(x) <= 0:
        return None
    media = sum(x) / 3.0
    return max(abs(v - media) for v in x) / media


def _letras(d: Mapping[str, Any]) -> str:
    return ''.join(x for x in FASES if x in str(d.get('letras') or '')) or FASES


def _demanda_por_fase(d: Mapping[str, Any]) -> dict[str, float]:
    fases = d.get('carga_fases_mw') or {}
    if fases:
        return {x: float(fases.get(x) or 0.0) for x in FASES}
    letras = _letras(d)
    p = demanda_de(d)[0]
    return {x: (p / len(letras) if x in letras else 0.0) for x in FASES}


def _cabecera_de(grafo: Mapping[str, Any]) -> dict[str, str]:
    """Alimentador → su rama de cabecera (la que lleva ``alimentador`` o cuyo identificador nombra la zona)."""
    salida = {}
    for r in grafo.get('ramas') or []:
        salida.setdefault(str(r.get('alimentador') or r.get('id')), str(r.get('id')))
    return salida


def medidas_de_balance(grafo: Mapping[str, Any], f: Flujo) -> dict[str, dict[str, Any]]:
    """Por alimentador: el desbalance de corriente en su cabecera y el peor de tensión de sus barras trifásicas."""
    cab = _cabecera_de(grafo)
    nodos = grafo.get('nodos') or {}
    salida = {}
    for nombre, barras in sorted(alimentadores(grafo).items()):
        i3 = (f.i_ka_fases or {}).get(cab.get(nombre, ''))
        if i3 is None:          # sin rama de cabecera medida: la demanda de cada fase de sus barras
            suma = {x: 0.0 for x in FASES}
            for n in barras:
                for x, p in _demanda_por_fase(nodos.get(n) or {}).items():
                    suma[x] += p
            i3 = tuple(suma[x] for x in FASES)
        tension = [desbalance(f.v_fases[n]) for n in barras if f.v_fases and n in f.v_fases
                   and all(x > 0 for x in f.v_fases[n])]
        tension = [t for t in tension if t is not None]
        salida[nombre] = {'corriente': desbalance(i3), 'corriente_fases': list(i3),
                          'tension': max(tension) if tension else None}
    return salida


def _ramales(grafo: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Los ramales monofásicos: su barra raíz, sus barras, su fase, su demanda y las fases de su padre."""
    nodos = grafo.get('nodos') or {}
    a = arbol_de(grafo)
    salida = []
    for n, padre in sorted(a.padre.items(), key=lambda x: x[0]):
        if padre is None or len(_letras(nodos[n])) != 1 or len(_letras(nodos[padre])) < 2:
            continue
        sub, pila = [n], [n]
        while pila:
            for h in a.hijos.get(pila.pop(), ()):
                sub.append(h)
                pila.append(h)
        p = sum(demanda_de(nodos[x])[0] for x in sub)
        salida.append({'raiz': n, 'barras': sorted(sub), 'fase': _letras(nodos[n]), 'p_mw': p,
                       'padre': _letras(nodos[padre]), 'rama': str(a.rama[n].get('id'))})
    return salida


def _mover(g: dict[str, Any], ramal: Mapping[str, Any], nueva: str) -> None:
    """El ramal pasa a la fase ``nueva``: sus barras, sus ramas y su carga por fase."""
    vieja = ramal['fase']
    nodos = g['nodos']
    zona = set(ramal['barras'])
    for n in zona:
        d = nodos[n]
        nodos[n] = {**d, 'letras': nueva}
        for clave in ('carga_fases_mw', 'carga_fases_mvar'):
            if d.get(clave):
                nodos[n][clave] = {(nueva if k == vieja else k): v for k, v in d[clave].items()}
    for r in g.get('ramas') or []:
        if r.get('hasta') in zona or r.get('desde') in zona:
            if r.get('letras'):
                r['letras'] = nueva


def balance_fases(grafo: Mapping[str, Any], *, motor: str | None = None) -> ResultadoEstudio:
    """117:RF-16: el desbalance de corriente y de tensión de cada alimentador y las reasignaciones de los ramales
    monofásicos que lo reducen, comprobadas con el flujo por fases."""
    t0 = time.perf_counter()
    antes = resolver(grafo, por_fases=True, motor=motor)
    if not antes.por_fases:
        raise FueraDeAlcance('El balance de fases pide la red con sus fases y un motor por fases: '
                             + '; '.join(antes.avisos or ['el flujo por fases no converge']))
    nodos = grafo.get('nodos') or {}
    de_quien = {n: a for a, bs in alimentadores(grafo).items() for n in bs}
    g = copy.deepcopy(dict(grafo))
    propuestas = []
    por_alim: dict[str, list[dict[str, Any]]] = {}
    for r in _ramales(grafo):
        por_alim.setdefault(de_quien.get(r['raiz'], ''), []).append(r)
    for nombre, ramales in sorted(por_alim.items()):
        suma = {x: 0.0 for x in FASES}
        for n, a in de_quien.items():
            if a == nombre:
                for x, p in _demanda_por_fase(nodos.get(n) or {}).items():
                    suma[x] += p
        for r in sorted(ramales, key=lambda r: (-r['p_mw'], r['raiz'])):
            suma[r['fase']] -= r['p_mw']
            mejor = min((x for x in r['padre']), key=lambda x: (suma[x], x != r['fase'], x))
            con_mejor = dict(suma)
            con_mejor[mejor] += r['p_mw']
            sin_mover = dict(suma)
            sin_mover[r['fase']] += r['p_mw']
            if mejor != r['fase'] and (max(con_mejor.values()) - min(con_mejor.values())
                                       < max(sin_mover.values()) - min(sin_mover.values()) - 1e-12):
                suma = con_mejor
                _mover(g, r, mejor)
                propuestas.append({'alimentador': nombre, 'ramal': r['raiz'], 'rama': r['rama'], 'de': r['fase'],
                                   'a': mejor, 'p_mw': r['p_mw']})
            else:
                suma = sin_mover
    despues = resolver(g, por_fases=True, motor=motor) if propuestas else antes
    m_antes, m_despues = medidas_de_balance(grafo, antes), medidas_de_balance(g, despues)
    return resultado('balance_fases', antes, grafo, resumen={
        'propuestas': len(propuestas), 'por_alimentador': {
            a: {'antes': m_antes[a], 'despues': m_despues.get(a)} for a in m_antes}},
        evidencia={'propuestas': propuestas, 'huella_propuesta': huella(g)}, tiempo_s=time.perf_counter() - t0)


# ------------------------------------------------------------------ condensadores y perfil de tensión


def en_valle(grafo: Mapping[str, Any], factor: float) -> dict[str, Any]:
    """La red con toda su demanda por ``factor`` (la central y el banco no escalan)."""
    g = copy.deepcopy(dict(grafo))
    g['nodos'] = {n: escalar_nodo(d, factor) for n, d in (g.get('nodos') or {}).items()}
    return g


def _con_banco(grafo: Mapping[str, Any], nodo: str, q: float) -> dict[str, Any]:
    g = copy.deepcopy(dict(grafo))
    d = g['nodos'][nodo]
    g['nodos'][nodo] = {**d, 'banco_q_mvar': float(d.get('banco_q_mvar') or 0.0) + q,
                        'q_mvar': float(d.get('q_mvar') or 0.0) - q}
    return g


def _nota(f: Flujo, limites: Mapping[str, float]) -> tuple[int, float, float]:
    """(violaciones, suma de lo que falta de tensión, pérdidas): menor es mejor."""
    if not f.converge:
        return (10 ** 9, float('inf'), float('inf'))
    v = violaciones_de_flujo(f, limites)
    falta = sum(-x['margen'] for x in v if x['tipo'] in ('subtension', 'sobretension'))
    return (len(v), falta, f.perdidas_kw)


def modulo_de(grafo: Mapping[str, Any], nodo: str, bancos_mvar_por_kv: Mapping[Any, float]) -> float | None:
    kv = float(((grafo.get('nodos') or {}).get(nodo) or {}).get('kv') or 0.0)
    for k, q in bancos_mvar_por_kv.items():
        if abs(float(k) - kv) <= 0.05 * max(kv, 1e-9):
            return float(q)
    return None


def condensadores(grafo: Mapping[str, Any], limites: Mapping[str, float], *, bancos_mvar_por_kv: Mapping[Any, float],
                  factor_valle: float, max_bancos: int, candidatos: Iterable[str] | None = None,
                  motor: str | None = None) -> ResultadoEstudio:
    """117:RF-17: los bancos (barra y tamaño) que mejoran la máxima sin sacar de norma el valle, uno a uno."""
    t0 = time.perf_counter()
    if not bancos_mvar_por_kv:
        raise FueraDeAlcance('Faltan los módulos de banco de cada tensión en el perfil de la empresa.')
    nodos = grafo.get('nodos') or {}
    if candidatos is None:
        candidatos = sorted(n for bs in alimentadores(grafo).values() for n in bs
                            if float(nodos[n].get('kv') or 0.0) >= 1.0 and not nodos[n].get('fuente'))
    candidatos = [n for n in candidatos if modulo_de(grafo, n, bancos_mvar_por_kv)]
    hi = float(limites['tension_max_pu'])
    g = copy.deepcopy(dict(grafo))
    f0 = resolver(g, motor=motor)
    valle0 = resolver(en_valle(g, factor_valle), motor=motor)
    nota = _nota(f0, limites)
    techo_valle = max(hi, valle0.vm_extremos()[1][0] if valle0.converge else hi)
    bancos = []
    f = f0
    for paso in range(int(max_bancos)):
        mejor = None
        for n in candidatos:
            q = modulo_de(grafo, n, bancos_mvar_por_kv)
            prueba = _con_banco(g, n, q)
            fm = resolver(prueba, motor=motor)
            fv = resolver(en_valle(prueba, factor_valle), motor=motor)
            if not fv.converge or fv.vm_extremos()[1][0] > techo_valle + 1e-9:
                continue
            nn = _nota(fm, limites)
            if nn < nota and (mejor is None or (nn, n) < (mejor[0], mejor[1])):
                mejor = (nn, n, q, prueba, fm, fv)
        if mejor is None:
            break
        nota, n, q, g, f, fv = mejor
        bancos.append({'nodo': n, 'q_mvar': q, 'paso': paso + 1, 'vm_max_valle': fv.vm_extremos()[1][0],
                       'perdidas_kw': f.perdidas_kw})
    return resultado('condensadores', f, g, limites=limites, resumen={
        'bancos': len(bancos), 'perdidas_antes_kw': f0.perdidas_kw, 'violaciones_antes':
        len(violaciones_de_flujo(f0, limites))},
        evidencia={'propuestas': bancos, 'factor_valle': factor_valle, 'modelo_original': huella(grafo)},
        tiempo_s=time.perf_counter() - t0)


def perfil_tension(grafo: Mapping[str, Any], limites: Mapping[str, float], *, factor_valle: float,
                   consignas: Iterable[float], motor: str | None = None) -> ResultadoEstudio:
    """117:RF-17: la consigna de las fuentes que deja menos violaciones en la máxima y en el valle a la vez y, entre
    ellas, menos pérdidas en la máxima. ``consignas`` son las que admite la regulación de la SET, del perfil."""
    t0 = time.perf_counter()
    filas = []
    for u in sorted({round(float(x), 6) for x in consignas}):
        g = copy.deepcopy(dict(grafo))
        for d in g['nodos'].values():
            if d.get('fuente'):
                d['v_pu'] = u
        fm, fv = resolver(g, motor=motor), resolver(en_valle(g, factor_valle), motor=motor)
        nm, nv = _nota(fm, limites), _nota(fv, limites)
        filas.append({'consigna_pu': u, 'violaciones_maxima': nm[0], 'violaciones_valle': nv[0],
                      'perdidas_kw': fm.perdidas_kw, 'clave': (nm[0] + nv[0], nm[1] + nv[1], nm[2]), 'flujo': fm,
                      'grafo': g})
    if not filas:
        raise FueraDeAlcance('Faltan las consignas que admite la regulación de las fuentes.')
    mejor = min(filas, key=lambda x: (x['clave'], abs(x['consigna_pu'] - 1.0)))
    return resultado('perfil_tension', mejor['flujo'], mejor['grafo'], limites=limites,
                     resumen={'consigna_pu': mejor['consigna_pu']},
                     evidencia={'consignas': [{k: v for k, v in x.items() if k not in ('flujo', 'grafo', 'clave')}
                                              for x in filas], 'factor_valle': factor_valle},
                     tiempo_s=time.perf_counter() - t0)

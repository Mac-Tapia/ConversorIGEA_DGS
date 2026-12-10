"""Fiabilidad con un algoritmo propio sobre la topología y las tasas del libro (117:RF-20) y ubicación de reconectadores.

DIgSILENT la calcula con ``ComRel3``; sin DIgSILENT no había índice de confiabilidad abierto (107: «solo la potencia sin
servir»). Aquí va el método analítico de los puntos de carga de una red radial (Billinton y Allan, *Reliability
Evaluation of Power Systems*, 2.ª ed., cap. 7), auditable paso a paso: por cada elemento que falla (líneas por km,
transformadores por unidad) y cada barra con clientes,

- lo que queda en la sección de la falla (sin un seccionador de por medio) espera la reparación ``r``;
- lo que cuelga de la protección que despeja (la primera aguas arriba: un fusible, reconectador o interruptor de la
  rama, o la cabecera) y queda antes del seccionador que aísla la falla, vuelve tras la maniobra (``conmutacion_h``);
- lo que queda tras un seccionador aguas abajo de la falla vuelve tras la maniobra si un enlace abierto lo alimenta
  desde fuera de lo aislado (114:RF-111: solo interruptores y seccionadores), y si no, espera la reparación.

λ y U de cada barra dan SAIFI, SAIDI, CAIDI y ENS (IEEE 1366). Las tasas salen del libro de la empresa; sin ellas el
estudio no se calcula y lo dice (117:RF-4).
"""
from __future__ import annotations

import copy
import time
from collections.abc import Iterable, Mapping
from typing import Any

from ...dominio import reglas_conversor
from ...dominio.motor_estudios import FueraDeAlcance, ResultadoEstudio
from ..madrl_obras import arbol_de
from .caso import demanda_de
from .red import alimentadores, huella, version_de


def _es_seccionador(r: Mapping[str, Any]) -> bool:
    return bool(r.get('proteccion')) or reglas_conversor.maniobra_admitida(r)[0]


def _es_proteccion(r: Mapping[str, Any]) -> bool:
    return bool(r.get('proteccion')) or bool(r.get('alimentador'))


def _tasa(r: Mapping[str, Any], tasas: Mapping[str, Any]) -> tuple[float, float]:
    """(λ en fallas/año, reparación en h) de la rama; las propias de la rama mandan sobre las del libro."""
    clase = str(r.get('clase') or 'ElmLne')
    libro = tasas.get(clase) or {}
    r_h = float(r.get('reparacion_h') or libro.get('r_h') or 0.0)
    if r.get('lambda_anual') is not None:
        return float(r['lambda_anual']), r_h
    if 'lambda_km' in libro:
        return float(libro['lambda_km']) * float(r.get('km') or 0.0), r_h
    return float(libro.get('lambda') or 0.0), r_h


def faltan_tasas(grafo: Mapping[str, Any], tasas: Mapping[str, Any] | None) -> list[str]:
    tasas = tasas or {}
    faltan = []
    if tasas.get('conmutacion_h') is None:
        faltan.append('el tiempo de maniobra (conmutacion_h)')
    clases = {str(r.get('clase') or 'ElmLne') for r in grafo.get('ramas') or [] if r.get('cerrada', True)}
    for clase in sorted(clases & {'ElmLne', 'ElmTr2'}):
        libro = tasas.get(clase) or {}
        if not ('lambda_km' in libro or 'lambda' in libro) or libro.get('r_h') is None:
            faltan.append(f'la tasa de falla y la reparación de {clase}')
    return faltan


class _Topologia:
    def __init__(self, grafo: Mapping[str, Any]) -> None:
        self.a = arbol_de(grafo)
        self.tin: dict[str, int] = {}
        self.tout: dict[str, int] = {}
        t = 0
        for raiz in sorted(n for n, p in self.a.padre.items() if p is None):
            pila = [(raiz, False)]
            while pila:
                n, salida = pila.pop()
                if salida:
                    self.tout[n] = t
                    continue
                self.tin[n] = t
                t += 1
                pila.append((n, True))
                for h in reversed(self.a.hijos.get(n, ())):
                    pila.append((h, False))
        self.raiz = {}
        for n in self.a.padre:
            x = n
            while self.a.padre[x] is not None:
                x = self.a.padre[x]
            self.raiz[n] = x

    def dentro(self, j: str, u: str) -> bool:
        return self.tin[u] <= self.tin[j] < self.tout[u]

    def subarbol(self, u: str) -> list[str]:
        return [n for n in self.tin if self.dentro(n, u)]

    def arriba(self, x: str, cumple) -> str:
        """La barra hija de la primera rama que ``cumple`` subiendo desde ``x`` (incluida la suya); sin ella, la raíz."""
        while self.a.padre[x] is not None:
            if cumple(self.a.rama[x]):
                return x
            x = self.a.padre[x]
        return x


def indices(grafo: Mapping[str, Any], tasas: Mapping[str, Any]) -> dict[str, Any]:
    """λ (fallas/año) y U (h/año) de cada barra con clientes, y SAIFI, SAIDI, CAIDI y ENS de la red y de cada
    alimentador."""
    faltan = faltan_tasas(grafo, tasas)
    if faltan:
        raise FueraDeAlcance('La fiabilidad pide las tasas del libro y falta: ' + ', '.join(faltan))
    nodos = grafo.get('nodos') or {}
    top = _Topologia(grafo)
    t_sw = float(tasas['conmutacion_h'])
    con_clientes = any(d.get('clientes') for d in nodos.values())
    clientes = {n: (float(d.get('clientes') or 0.0) if con_clientes else (1.0 if demanda_de(d)[0] > 0 else 0.0))
                for n, d in nodos.items() if n in top.tin}
    clientes = {n: c for n, c in clientes.items() if c > 0}
    lam = {n: 0.0 for n in clientes}
    u = {n: 0.0 for n in clientes}
    enlaces = [r for r in grafo.get('ramas') or [] if not r.get('cerrada', True)
               and reglas_conversor.maniobra_admitida(r)[0] and r.get('desde') in top.tin and r.get('hasta') in top.tin]
    for hijo, r in top.a.rama.items():
        lam_c, r_h = _tasa(r, tasas)
        if lam_c <= 0:
            continue
        x = top.a.padre[hijo]
        # Desde la barra hija: un reconectador en la propia línea despeja su falla sin sacar lo que tiene aguas arriba
        # (con ``x``, un reconectador puesto en L2 no protegía de las fallas de L2 y nunca bajaba el SAIFI).
        s = top.arriba(hijo, _es_seccionador)
        p = top.arriba(hijo, _es_proteccion)
        # La sección de la falla: desde sus dos extremos, sin cruzar un seccionador, dentro de lo aislado por ``s``.
        seccion, pila = {hijo, x}, [hijo, x]
        while pila:
            n = pila.pop()
            vecinos = [(h, top.a.rama[h]) for h in top.a.hijos.get(n, ())]
            if top.a.padre[n] is not None and n != s:
                vecinos.append((top.a.padre[n], top.a.rama[n]))
            for w, rama in vecinos:
                if w not in seccion and top.dentro(w, s) and not _es_seccionador(rama):
                    seccion.add(w)
                    pila.append(w)
        for j in clientes:
            if not top.dentro(j, p):
                continue
            if not top.dentro(j, s):
                d = t_sw
            elif j in seccion:
                d = r_h
            else:
                raiz_sec = j          # la barra bajo el seccionador que la separa de la sección
                while top.a.padre[raiz_sec] not in seccion:
                    raiz_sec = top.a.padre[raiz_sec]
                respaldo = any((top.dentro(e['desde'], raiz_sec) and not top.dentro(e['hasta'], s))
                               or (top.dentro(e['hasta'], raiz_sec) and not top.dentro(e['desde'], s))
                               for e in enlaces)
                d = t_sw if respaldo else r_h
            lam[j] += lam_c
            u[j] += lam_c * d
    def agregados(barras: Iterable[str]) -> dict[str, Any]:
        bs = [b for b in barras if b in clientes]
        total = sum(clientes[b] for b in bs)
        if not total:
            return {'clientes': 0, 'saifi': None, 'saidi': None, 'caidi': None, 'ens_kwh': 0.0}
        saifi = sum(lam[b] * clientes[b] for b in bs) / total
        saidi = sum(u[b] * clientes[b] for b in bs) / total
        ens = sum(u[b] * demanda_de(nodos[b])[0] * 1000.0 * float(tasas.get('factor_carga') or 1.0) for b in bs)
        return {'clientes': total, 'saifi': saifi, 'saidi': saidi, 'caidi': saidi / saifi if saifi else None,
                'ens_kwh': ens}
    return {'red': agregados(clientes), 'por_alimentador': {a: agregados(bs) for a, bs in
                                                            sorted(alimentadores(grafo).items())},
            'barras': {n: {'lambda': lam[n], 'u_h': u[n], 'clientes': clientes[n]} for n in sorted(clientes)},
            'clientes_del_grafo': con_clientes, 'ens_con_factor_de_carga': tasas.get('factor_carga') is not None}


def violaciones_fiabilidad(ind: Mapping[str, Any], limites: Mapping[str, float] | None) -> list[dict[str, Any]]:
    """117:RF-29: cada alimentador por encima de su tope de SAIFI o SAIDI, con su margen."""
    salida = []
    for a, x in sorted((ind.get('por_alimentador') or {}).items()):
        for clave in ('saifi', 'saidi'):
            tope = (limites or {}).get(clave)
            if tope is not None and x.get(clave) is not None and x[clave] > tope:
                salida.append({'tipo': clave, 'elemento': a, 'valor': x[clave], 'limite': float(tope),
                               'margen': float(tope) - x[clave]})
    return salida


def fiabilidad(grafo: Mapping[str, Any], tasas: Mapping[str, Any], *,
               limites: Mapping[str, float] | None = None) -> ResultadoEstudio:
    """117:RF-20: SAIFI, SAIDI, CAIDI y ENS de la red y de cada alimentador, con λ y U de cada barra."""
    t0 = time.perf_counter()
    ind = indices(grafo, tasas)
    viol = violaciones_fiabilidad(ind, limites)
    diag = [] if ind['clientes_del_grafo'] else ['el grafo no trae clientes: cada barra con demanda cuenta uno']
    if not ind['ens_con_factor_de_carga']:
        diag.append('sin factor de carga en el libro: la ENS va con la demanda máxima')
    return ResultadoEstudio(
        estudio='fiabilidad', motor='propio', converge=True, version=version_de('propio'), diagnosticos=diag,
        barras=[{'id': n, 'fase': 'ABC', **x} for n, x in ind['barras'].items()],
        resumen={**{k: ind['red'][k] for k in ('saifi', 'saidi', 'caidi', 'ens_kwh')}, 'violaciones': len(viol),
                 'por_alimentador': ind['por_alimentador']},
        evidencia={'huella_modelo': huella(grafo), 'tasas': dict(tasas), 'violaciones': viol,
                   'metodo': 'puntos de carga, red radial (Billinton y Allan, cap. 7)'},
        tiempo_s=time.perf_counter() - t0)


def reconectadores(grafo: Mapping[str, Any], tasas: Mapping[str, Any], *, cuantos: int,
                   candidatos: Iterable[str] | None = None) -> ResultadoEstudio:
    """La ubicación de ``cuantos`` reconectadores, uno a uno, en la línea que más baja el SAIFI de la red."""
    t0 = time.perf_counter()
    g = copy.deepcopy(dict(grafo))
    lineas = {str(r['id']): r for r in g.get('ramas') or [] if r.get('cerrada', True)
              and str(r.get('clase') or 'ElmLne') == 'ElmLne' and not r.get('proteccion')}
    if candidatos is not None:
        lineas = {k: v for k, v in lineas.items() if k in set(candidatos)}
    antes = indices(g, tasas)['red']
    actual, puestos = antes, []
    for _ in range(int(cuantos)):
        mejor = None
        for ident, r in sorted(lineas.items()):
            if ident in puestos:
                continue
            r['proteccion'] = True
            x = indices(g, tasas)['red']
            r['proteccion'] = False
            if x['saifi'] is not None and x['saifi'] < actual['saifi'] - 1e-12 and (
                    mejor is None or (x['saifi'], ident) < (mejor[0]['saifi'], mejor[1])):
                mejor = (x, ident)
        if mejor is None:
            break
        actual = mejor[0]
        lineas[mejor[1]]['proteccion'] = True
        puestos.append(mejor[1])
    return ResultadoEstudio(estudio='reconectadores', motor='propio', converge=True, version=version_de('propio'),
                            resumen={'reconectadores': puestos, 'saifi_antes': antes['saifi'],
                                     'saifi_despues': actual['saifi'], 'saidi_antes': antes['saidi'],
                                     'saidi_despues': actual['saidi']},
                            evidencia={'huella_modelo': huella(grafo), 'tasas': dict(tasas)},
                            tiempo_s=time.perf_counter() - t0)

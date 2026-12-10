"""Contingencias N-1, troncal, punto de apertura y transferencia con el motor abierto (117:RF-15, RF-18).

El N-1 es el de los agentes (``n1_motor_abierto``, 114:RF-119): cada rama en servicio y cada fuente fuera, la isla que
queda se recupera cerrando una maniobra de respaldo (solo interruptores o seccionadores, 114:RF-111), y se mide lo que
empeora frente al caso intacto. Aquí no se resuelve otra vez: se envuelve en el contrato de la 117 y se da cada
violación con su elemento, su límite y su margen.

La troncal es la de la spec 016 (``dominio/troncal``, el camino continuo más largo desde la cabecera) sobre el grafo de
cada alimentador. El punto de apertura óptimo entre dos alimentadores cierra su enlace y prueba abrir cada maniobra del
lazo que forma, con el flujo del motor abierto: gana la que deja menos violaciones y, entre ellas, menos pérdidas, como
el ``ComTieopt`` de DIgSILENT (011). La transferencia dice qué barras cambian de alimentador y cuánta demanda se lleva.
"""
from __future__ import annotations

import copy
import time
from collections.abc import Iterable, Mapping
from typing import Any

from ...dominio import reglas_conversor
from ...dominio import troncal as tr
from ...dominio.motor_estudios import ResultadoEstudio
from ..madrl_obras import ParametrosObras
from ..n1_motor_abierto import EstudioN1Abierto, demanda_mw
from .red import (
    EstudioAbiertoError,
    alimentadores,
    huella,
    resolver,
    resultado,
    version_de,
    violaciones_de_flujo,
)


def parametros_de(limites: Mapping[str, float]) -> ParametrosObras:
    """Los límites del estudio como los ``ParametrosObras`` que mide el N-1 (sin obras: costos en cero)."""
    faltan = [k for k in ('tension_min_pu', 'tension_max_pu', 'cargabilidad_max_pct') if limites.get(k) is None]
    if faltan:
        raise EstudioAbiertoError(f'faltan los límites del estudio: {", ".join(faltan)}')
    return ParametrosObras(float(limites['tension_min_pu']), float(limites['tension_max_pu']),
                           float(limites['cargabilidad_max_pct']), banco_mvar=0.0, costo_banco=0.0)


def violaciones_n1(estudio) -> list[dict[str, Any]]:
    """117:RF-29: cada contingencia no cubierta con lo que deja: potencia sin servir (límite 0 MW) y lo que empeora la
    tensión y la carga frente al caso intacto (límite 0)."""
    salida = []
    for c in estudio.contingencias:
        if c.cubierta:
            continue
        base = {'tipo': 'contingencia', 'elemento': c.elemento, 'respaldo': list(c.respaldo)}
        if c.sin_servir_mw > 0:
            salida.append({**base, 'magnitud': 'sin_servir_mw', 'valor': c.sin_servir_mw, 'limite': 0.0,
                           'margen': -c.sin_servir_mw, 'barras': list(c.sin_alimentar)})
        for magnitud in ('subtension', 'sobretension', 'sobrecarga'):
            x = float(getattr(c.incremento, magnitud))
            if x > 0:
                salida.append({**base, 'magnitud': magnitud, 'valor': x, 'limite': 0.0, 'margen': -x})
        if not c.convergio:
            salida.append({**base, 'magnitud': 'no_converge', 'valor': 1.0, 'limite': 0.0, 'margen': -1.0})
    return salida


def contingencias(grafo: Mapping[str, Any], limites: Mapping[str, float], *, elementos: Iterable[str] | None = None,
                  evaluador: Any = None, protegidos: Iterable[str] = ()) -> ResultadoEstudio:
    """117:RF-15: el N-1 de líneas, transformadores y fuentes, con su transferencia por maniobras y sus violaciones."""
    t0 = time.perf_counter()
    e = EstudioN1Abierto(grafo, parametros_de(limites), evaluador=evaluador, protegidos=protegidos).correr(elementos)
    m = e.medida()
    viol = violaciones_n1(e)
    motores = {c.motor for c in e.contingencias}
    return ResultadoEstudio(
        estudio='contingencias', motor='oraculo', converge=all(c.convergio for c in e.contingencias) or not e.contingencias,
        version=version_de('oraculo'), diagnosticos=[f'{c.elemento}: no converge' for c in e.contingencias
                                                     if not c.convergio],
        resumen={'contingencias': m.contingencias, 'no_cubiertas': len(m.no_cubiertas), 'n1': m.n1,
                 'sin_servir_mw': m.sin_servir_mw, 'cumple': m.cumple, 'violaciones': len(viol)},
        evidencia={'huella_modelo': huella(grafo), 'estudio': e.como_dict(), 'violaciones': viol,
                   'motores_flujo': sorted(motores)},
        tiempo_s=time.perf_counter() - t0)


# ------------------------------------------------------------------ troncal
def troncales(grafo: Mapping[str, Any]) -> ResultadoEstudio:
    """117:RF-18: la troncal de cada alimentador: el camino continuo más largo desde su cabecera (016:RF-1)."""
    t0 = time.perf_counter()
    nodos = grafo.get('nodos') or {}
    ramas = grafo.get('ramas') or []
    cabeceras = {str(r.get('alimentador') or r.get('id')): r for r in ramas}
    por: dict[str, Any] = {}
    avisos: list[str] = []
    for nombre, barras in sorted(alimentadores(grafo).items()):
        zona = set(barras)
        cab = cabeceras.get(nombre)
        inicio = (cab['hasta'] if cab and cab.get('hasta') in zona else cab['desde'] if cab and cab.get('desde') in zona
                  else nombre if nombre in zona else sorted(zona)[0])
        tramos = [tr.Tramo(str(r['id']), r['desde'], r['hasta'], 1000.0 * float(r.get('km') or 0.0),
                           bool(r.get('cerrada', True)))
                  for r in ramas if r.get('desde') in zona and r.get('hasta') in zona]
        if not any(t.largo_m > 0 for t in tramos):
            avisos.append(f'{nombre}: sus tramos no traen el largo (km)')
        red = tr.red_de([tr.Barra(n, float(nodos[n].get('kv') or 0.0)) for n in sorted(zona)], tramos)
        t = tr.troncal(red, inicio)
        por[nombre] = {'cabecera': inicio, 'tramos': list(t.tramos), 'largo_m': t.largo_m, 'mallas': list(t.mallas)}
    return ResultadoEstudio(estudio='troncal', motor='propio', converge=True, version=version_de('propio'),
                            diagnosticos=avisos, resumen={'alimentadores': len(por)},
                            evidencia={'huella_modelo': huella(grafo), 'troncales': por},
                            tiempo_s=time.perf_counter() - t0)


# ------------------------------------------------------------------ apertura y transferencia
def _lazo(grafo: Mapping[str, Any], enlace: Mapping[str, Any]) -> list[str]:
    """Las ramas del lazo que forma ``enlace`` al cerrarse: el camino entre sus extremos por las ramas cerradas, más él."""
    vecinos: dict[str, list[tuple[str, str]]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r is not enlace:
            vecinos.setdefault(r['desde'], []).append((r['hasta'], str(r['id'])))
            vecinos.setdefault(r['hasta'], []).append((r['desde'], str(r['id'])))
    origen, destino = enlace['desde'], enlace['hasta']
    previo: dict[str, tuple[str, str] | None] = {origen: None}
    cola = [origen]
    while cola and destino not in previo:
        siguiente = []
        for u in cola:
            for w, ident in sorted(vecinos.get(u, [])):
                if w not in previo:
                    previo[w] = (u, ident)
                    siguiente.append(w)
        cola = siguiente
    if destino not in previo:
        raise EstudioAbiertoError(f'el enlace {enlace["id"]} no cierra ningún lazo: sus extremos no tienen otro camino')
    camino, n = [], destino
    while previo[n] is not None:
        n, ident = previo[n]
        camino.append(ident)
    return [str(enlace['id']), *reversed(camino)]


def _de_quien(grafo: Mapping[str, Any]) -> dict[str, str]:
    return {n: a for a, barras in alimentadores(grafo).items() for n in barras}


def transferido(antes: Mapping[str, Any], despues: Mapping[str, Any]) -> dict[str, Any]:
    """Las barras que cambian de alimentador y la demanda que se llevan (MW), por par de alimentadores."""
    a, d = _de_quien(antes), _de_quien(despues)
    nodos = despues.get('nodos') or {}
    pares: dict[str, float] = {}
    barras = []
    for n in sorted(set(a) & set(d)):
        if a[n] != d[n]:
            barras.append(n)
            clave = f'{a[n]} → {d[n]}'
            pares[clave] = pares.get(clave, 0.0) + demanda_mw(nodos.get(n) or {})
    return {'barras': barras, 'mw': pares, 'total_mw': sum(pares.values())}


def transferencia(grafo: Mapping[str, Any], *, cerrar: str, abrir: str, limites: Mapping[str, float],
                  motor: str | None = None) -> ResultadoEstudio:
    """117:RF-18: la transferencia de carga cerrando ``cerrar`` y abriendo ``abrir``, dos puntos de maniobra."""
    g = copy.deepcopy(dict(grafo))
    por_id = {str(r['id']): r for r in g.get('ramas') or []}
    for ident in (cerrar, abrir):
        r = por_id.get(ident)
        if r is None:
            raise EstudioAbiertoError(f'la maniobra {ident} no está en la red')
        ok, motivo = reglas_conversor.maniobra_admitida(r)
        if not ok:
            raise EstudioAbiertoError(f'{ident} no es un punto de maniobra: {motivo}')
    por_id[cerrar]['cerrada'], por_id[abrir]['cerrada'] = True, False
    f = resolver(g, motor=motor)
    mov = transferido(grafo, g)
    viol = violaciones_de_flujo(f, limites)
    return resultado('punto_apertura', f, g, limites=limites,
                     resumen={'cerrar': cerrar, 'abrir': abrir, 'transferido_mw': mov['total_mw']},
                     evidencia={'transferencia': mov, 'violaciones': viol})


def punto_apertura(grafo: Mapping[str, Any], enlace: str, limites: Mapping[str, float], *,
                   motor: str | None = None) -> ResultadoEstudio:
    """117:RF-18: el punto de apertura óptimo del lazo que cierra ``enlace``: la maniobra cuya apertura deja menos
    violaciones y, entre las que dejan igual, menos pérdidas. La de hoy (el enlace abierto) es un candidato más."""
    t0 = time.perf_counter()
    por_id = {str(r['id']): r for r in grafo.get('ramas') or []}
    r_enlace = por_id.get(enlace)
    if r_enlace is None:
        raise EstudioAbiertoError(f'el enlace {enlace} no está en la red')
    if r_enlace.get('cerrada', True):
        raise EstudioAbiertoError(f'el enlace {enlace} está cerrado: el punto de apertura parte de él abierto')
    lazo = _lazo(grafo, r_enlace)
    candidatos = []
    for ident in lazo:
        r = por_id[ident]
        if not reglas_conversor.maniobra_admitida(r)[0] or r.get('operador'):
            continue
        g = copy.deepcopy(dict(grafo))
        for x in g['ramas']:
            if str(x['id']) == enlace:
                x['cerrada'] = True
            if str(x['id']) == ident:
                x['cerrada'] = False
        f = resolver(g, motor=motor)
        viol = violaciones_de_flujo(f, limites)
        candidatos.append({'abrir': ident, 'converge': f.converge, 'violaciones': len(viol),
                           'perdidas_kw': f.perdidas_kw if f.converge else None, 'flujo': f, 'grafo': g})
    validos = [c for c in candidatos if c['converge']]
    if not validos:
        raise EstudioAbiertoError(f'ninguna apertura del lazo de {enlace} converge')
    mejor = min(validos, key=lambda c: (c['violaciones'], c['perdidas_kw'], c['abrir']))
    actual = next((c for c in validos if c['abrir'] == enlace), None)
    mov = transferido(grafo, mejor['grafo'])
    res = resultado('punto_apertura', mejor['flujo'], mejor['grafo'], limites=limites, resumen={
        'enlace': enlace, 'abrir': mejor['abrir'], 'perdidas_actual_kw': actual['perdidas_kw'] if actual else None,
        'ahorro_kw': (actual['perdidas_kw'] - mejor['perdidas_kw']) if actual else None,
        'transferido_mw': mov['total_mw']}, evidencia={
        'lazo': lazo, 'transferencia': mov,
        'candidatos': [{k: v for k, v in c.items() if k not in ('flujo', 'grafo')} for c in candidatos]},
        tiempo_s=time.perf_counter() - t0)
    return res

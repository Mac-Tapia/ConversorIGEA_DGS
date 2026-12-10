"""Series temporales cuasi-estáticas, curvas PV y capacidad de alojamiento con el motor abierto (117:RF-19).

- Series: un flujo por instante con la demanda de cada alimentador por el factor de su perfil horario (el de su
  medición de cabecera, 051), como la ``ComStatsim`` de DIgSILENT. Lo que se suma es la energía perdida y las horas
  fuera de norma; el perfil se pide entero: un alimentador sin perfil es un error, no un perfil plano callado.
- Curvas PV: la demanda de toda la red por λ desde 1 hasta que el flujo deja de converger, con bisección en el último
  tramo; el λ crítico es el margen de cargabilidad (Ajjarapu y Christy, 1992, sin el método de continuación: el Newton
  del oráculo cerca del límite, 083).
- Capacidad de alojamiento: la generación que cabe en cada barra sin violación nueva de tensión ni de carga, en el
  instante de menor demanda (el que limita la generación), por bisección.
"""
from __future__ import annotations

import copy
import time
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ...dominio.motor_estudios import ResultadoEstudio
from ..digital_twin.muestra_radial import escalar_nodo
from .balance_y_tension import en_valle
from .red import (
    EstudioAbiertoError,
    alimentadores,
    huella,
    resolver,
    resultado,
    version_de,
    violaciones_de_flujo,
)


def _escalar_por_alimentador(grafo: Mapping[str, Any], factores: Mapping[str, float]) -> dict[str, Any]:
    g = copy.deepcopy(dict(grafo))
    for nombre, barras in alimentadores(grafo).items():
        f = float(factores[nombre])
        for n in barras:
            g['nodos'][n] = escalar_nodo(g['nodos'][n], f)
    return g


def series_temporales(grafo: Mapping[str, Any], perfiles: Mapping[str, Sequence[float]], *, intervalo_h: float,
                      limites: Mapping[str, float] | None = None, por_fases: bool = False,
                      motor: str | None = None) -> ResultadoEstudio:
    """117:RF-19: el flujo de cada instante con el perfil de cada alimentador; la energía perdida y lo fuera de norma."""
    t0 = time.perf_counter()
    nombres = sorted(alimentadores(grafo))
    sin = [a for a in nombres if a not in perfiles]
    if sin:
        raise EstudioAbiertoError(f'faltan los perfiles horarios de: {", ".join(sin)}')
    largos = {len(perfiles[a]) for a in nombres}
    if len(largos) != 1:
        raise EstudioAbiertoError('los perfiles de los alimentadores no tienen el mismo número de instantes')
    instantes = []
    ultimo = None
    for k in range(largos.pop()):
        g = _escalar_por_alimentador(grafo, {a: perfiles[a][k] for a in nombres})
        f = resolver(g, por_fases=por_fases, motor=motor)
        (vmin, bmin), (vmax, _b) = f.vm_extremos()
        viol = violaciones_de_flujo(f, limites)
        instantes.append({'k': k, 'converge': f.converge, 'vm_min': vmin, 'vm_min_barra': bmin, 'vm_max': vmax,
                          'cabecera_kw': f.cabecera_kw, 'perdidas_kw': f.perdidas_kw, 'violaciones': len(viol)})
        ultimo = f
    ok = [x for x in instantes if x['converge']]
    resumen = {'instantes': len(instantes), 'no_convergen': len(instantes) - len(ok),
               'energia_perdida_kwh': sum(x['perdidas_kw'] for x in ok) * intervalo_h,
               'energia_cabecera_kwh': sum(x['cabecera_kw'] for x in ok) * intervalo_h,
               'horas_fuera_de_norma': sum(1 for x in ok if x['violaciones']) * intervalo_h,
               'vm_min_serie': min((x['vm_min'] for x in ok), default=None)}
    return ResultadoEstudio(estudio='cuasi_dinamica', motor=ultimo.motor if ultimo else 'oraculo',
                            converge=bool(ok), version=version_de(ultimo.motor if ultimo else 'oraculo'),
                            resumen=resumen, evidencia={'huella_modelo': huella(grafo), 'instantes': instantes,
                                                        'intervalo_h': intervalo_h, 'por_fases': por_fases},
                            tiempo_s=time.perf_counter() - t0)


def curvas_pv(grafo: Mapping[str, Any], *, paso: float, lambda_max: float, tolerancia: float = 0.01,
              motor: str | None = None) -> ResultadoEstudio:
    """117:RF-19: la curva PV de la red (λ, demanda, tensión mínima) hasta el colapso, y su λ crítico."""
    t0 = time.perf_counter()
    if paso <= 0 or lambda_max <= 1:
        raise EstudioAbiertoError('la curva PV pide un paso positivo y un λ máximo mayor que 1')

    def punto(lam: float):
        g = en_valle(grafo, lam)
        return resolver(g, motor=motor), g

    puntos = []
    lam, bueno, malo = 1.0, None, None
    while lam <= lambda_max + 1e-9:
        f, g = punto(lam)
        if not f.converge:
            malo = lam
            break
        (vmin, barra), _ = f.vm_extremos()
        puntos.append({'lambda': lam, 'p_mw': f.cabecera_kw / 1000.0, 'vm_min': vmin, 'barra': barra})
        bueno = lam
        lam = round(lam + paso, 9)
    if bueno is None:
        raise EstudioAbiertoError('la red no converge con su demanda de partida: no hay curva PV')
    if malo is not None:
        while malo - bueno > tolerancia:
            medio = (bueno + malo) / 2.0
            f, _g = punto(medio)
            if f.converge:
                (vmin, barra), _ = f.vm_extremos()
                puntos.append({'lambda': medio, 'p_mw': f.cabecera_kw / 1000.0, 'vm_min': vmin, 'barra': barra})
                bueno = medio
            else:
                malo = medio
    puntos.sort(key=lambda x: x['lambda'])
    return ResultadoEstudio(estudio='curvas_pv', motor=resolver(grafo, motor=motor).motor, converge=True,
                            version=version_de('oraculo'),
                            diagnosticos=[] if malo is not None else [f'sin colapso hasta λ = {lambda_max}'],
                            resumen={'lambda_critico': bueno, 'colapso': malo is not None,
                                     'p_critica_mw': puntos[-1]['p_mw'], 'vm_critica': puntos[-1]['vm_min']},
                            evidencia={'huella_modelo': huella(grafo), 'puntos': puntos},
                            tiempo_s=time.perf_counter() - t0)


def _con_generacion(grafo: Mapping[str, Any], nodo: str, p_mw: float) -> dict[str, Any]:
    g = copy.deepcopy(dict(grafo))
    d = g['nodos'][nodo]
    g['nodos'][nodo] = {**d, 'gen_p_mw': float(d.get('gen_p_mw') or 0.0) + p_mw,
                        'p_mw': float(d.get('p_mw') or 0.0) - p_mw}
    return g


def alojamiento(grafo: Mapping[str, Any], limites: Mapping[str, float], *, factor_demanda: float, max_mw: float,
                tolerancia_mw: float = 0.01, barras: Iterable[str] | None = None,
                motor: str | None = None) -> ResultadoEstudio:
    """117:RF-19: la generación distribuida (factor de potencia 1) que cabe en cada barra con la demanda por
    ``factor_demanda``, sin violación que no estuviera antes; ``max_mw`` es el tope de la búsqueda."""
    t0 = time.perf_counter()
    base = en_valle(grafo, factor_demanda)
    nodos = base.get('nodos') or {}
    f0 = resolver(base, motor=motor)
    if not f0.converge:
        raise EstudioAbiertoError('la red no converge en el instante pedido: no hay capacidad que medir')
    previas = {(x['tipo'], x['elemento'], x['fase']) for x in violaciones_de_flujo(f0, limites)}
    if barras is None:
        barras = sorted(n for bs in alimentadores(grafo).values() for n in bs
                        if float(nodos[n].get('kv') or 0.0) >= 1.0 and not nodos[n].get('fuente'))

    def nuevas(n: str, p: float) -> list[dict[str, Any]]:
        f = resolver(_con_generacion(base, n, p), motor=motor)
        if not f.converge:
            return [{'tipo': 'no_converge', 'elemento': n}]
        return [x for x in violaciones_de_flujo(f, limites) if (x['tipo'], x['elemento'], x['fase']) not in previas]

    por = {}
    for n in barras:
        if not nuevas(n, max_mw):
            por[n] = {'mw': max_mw, 'limita': None, 'tope': True}
            continue
        lo, hi, limita = 0.0, max_mw, None
        while hi - lo > tolerancia_mw:
            medio = (lo + hi) / 2.0
            v = nuevas(n, medio)
            if v:
                hi, limita = medio, v[0]
            else:
                lo = medio
        por[n] = {'mw': lo, 'limita': limita, 'tope': False}
    res = resultado('alojamiento', f0, base, limites=limites,
                    resumen={'barras': len(por), 'min_mw': min((x['mw'] for x in por.values()), default=None)},
                    evidencia={'por_barra': por, 'factor_demanda': factor_demanda, 'max_mw': max_mw},
                    tiempo_s=time.perf_counter() - t0)
    res.barras = [{'id': n, 'fase': 'ABC', 'alojamiento_mw': x['mw']} for n, x in sorted(por.items())]
    return res

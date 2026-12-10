"""Cortocircuito IEC 60909 del motor abierto: trifásico, bifásico, bifásico a tierra y monofásico, máximo y mínimo
(117:RF-14).

Hasta el 2026-12-07 el motor abierto daba solo la Ik″ máxima trifásica con pandapower (107:RF-61): pandapower no
calcula la falla bifásica a tierra. power-grid-model resuelve las cuatro por el método de la fuente equivalente de
IEC 60909 (``calculate_short_circuit``), con el factor c del máximo o del mínimo según la tensión nominal de cada barra;
por eso la red se arma aquí en sus unidades reales, no en por unidad como el flujo del gemelo. pandapower queda como
segundo motor independiente de la trifásica, la bifásica y la monofásica, para compararlos (117:RF-9).

Lo que se necesita y no se inventa (117:RF-4): la potencia de cortocircuito de cada fuente (``scc_mva`` en el máximo,
``scc_min_mva`` en el mínimo) y, para las fallas a tierra, la secuencia cero de las líneas (``r0_ohm``, ``x0_ohm``), la
relación Z0/Z1 de la fuente (``z0_z1``) y la conexión de los transformadores. Sin ellos, la falla se bloquea con su
motivo y no se calcula como trifásica.
"""
from __future__ import annotations

import math
import time
from collections.abc import Iterable, Mapping
from typing import Any

import numpy as np

from ...dominio.motor_estudios import (
    CAPACIDADES,
    FueraDeAlcance,
    PedidoEstudio,
    ResultadoEstudio,
    compuerta,
)
from ..digital_twin.motores_flujo import rutas_de_dependencias
from .red import huella, version_de
from .red_pandapower import es_acoplador, es_transformador, faltan_para_cortocircuito

#: Las fallas de IEC 60909 por su sigla.
FALLAS = ('3F', '2F', '2FT', '1FT')
CASOS_SC = ('max', 'min')


def faltan_secuencia_cero(grafo: Mapping[str, Any]) -> list[str]:
    """Lo que falta de la secuencia cero para una falla a tierra, por elemento."""
    faltan = []
    for r in grafo.get('ramas') or []:
        if not r.get('cerrada', True) or es_transformador(r):
            continue
        kv = float(((grafo.get('nodos') or {}).get(r.get('desde')) or {}).get('kv') or 1.0)
        if not es_acoplador(r, kv) and (r.get('r0_ohm') is None or r.get('x0_ohm') is None):
            faltan.append(f'{r.get("id")} (r0_ohm, x0_ohm)')
    for n, d in (grafo.get('nodos') or {}).items():
        if d.get('fuente') and d.get('z0_z1') is None:
            faltan.append(f'{n} (z0_z1)')
    return sorted(faltan)


def _pgm():
    rutas_de_dependencias()
    from ..digital_twin.motores_flujo import MotorNoDisponible

    try:
        import power_grid_model as pgm
    except ImportError as exc:
        raise MotorNoDisponible(f'power-grid-model no está instalado: {exc}') from exc
    return pgm


def _vivos(grafo: Mapping[str, Any]) -> set[str]:
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    vivos = {n for n, d in nodos.items() if d.get('fuente')}
    pila = list(vivos)
    while pila:
        for w in vecinos.get(pila.pop(), []):
            if w not in vivos:
                vivos.add(w)
                pila.append(w)
    return vivos


def _modelo_pgm(pgm, grafo: Mapping[str, Any], caso: str):
    """La red del grafo en power-grid-model, en voltios, ohmios y voltamperios; los nodos fuera de servicio no entran."""
    C, D, ia = pgm.ComponentType, pgm.DatasetType, pgm.initialize_array
    nodos = grafo.get('nodos') or {}
    vivos = _vivos(grafo)
    nombres = sorted(vivos)
    pos = {n: i for i, n in enumerate(nombres)}
    sig = len(nombres)
    nd = ia(D.input, C.node, len(nombres))
    nd['id'] = np.arange(len(nombres))
    nd['u_rated'] = [float(nodos[n].get('kv') or 1.0) * 1000.0 for n in nombres]
    lineas, enlaces, trafos = [], [], []
    for r in grafo.get('ramas') or []:
        a, b = r.get('desde'), r.get('hasta')
        if a not in pos or b not in pos or not r.get('cerrada', True):
            continue
        kv = float(nodos[a].get('kv') or 1.0)
        if es_transformador(r):
            trafos.append(r)
        elif es_acoplador(r, kv):
            enlaces.append(r)
        else:
            lineas.append(r)
    ln = ia(D.input, C.line, len(lineas))
    ln['id'] = sig + np.arange(len(lineas))
    sig += len(lineas)
    for k, r in enumerate(lineas):
        rr, xx = float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0)
        ln[k]['from_node'], ln[k]['to_node'] = pos[r['desde']], pos[r['hasta']]
        ln[k]['from_status'] = ln[k]['to_status'] = 1
        ln[k]['r1'], ln[k]['x1'] = max(rr, 1e-9), xx
        ln[k]['r0'] = max(float(r['r0_ohm']), 1e-9) if r.get('r0_ohm') is not None else max(rr, 1e-9)
        ln[k]['x0'] = float(r['x0_ohm']) if r.get('x0_ohm') is not None else xx
        ln[k]['c1'] = ln[k]['c0'] = ln[k]['tan1'] = ln[k]['tan0'] = 0.0
        ln[k]['i_n'] = float(r.get('inom_ka') or 0.0) * 1000.0 or 1e6
    lk = ia(D.input, C.link, len(enlaces))
    lk['id'] = sig + np.arange(len(enlaces))
    sig += len(enlaces)
    for k, r in enumerate(enlaces):
        lk[k]['from_node'], lk[k]['to_node'] = pos[r['desde']], pos[r['hasta']]
        lk[k]['from_status'] = lk[k]['to_status'] = 1
    tr = ia(D.input, C.transformer, len(trafos))
    tr['id'] = sig + np.arange(len(trafos))
    sig += len(trafos)
    W = pgm.WindingType
    for k, r in enumerate(trafos):
        a, b = r['desde'], r['hasta']
        ua = float(r.get('u_desde_kv') or nodos[a].get('kv') or 1.0)
        ub = float(r.get('u_hasta_kv') or nodos[b].get('kv') or 1.0)
        inom = float(r.get('inom_ka') or 0.0)
        sn = float(r.get('sn_mva') or 0.0) or (math.sqrt(3.0) * ua * inom) or 1.0
        zb = ua ** 2 / sn
        rr, xx = float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0)
        alta, baja = (str(x or '').upper() for x in (r.get('conexion') or ('D', 'YN')))
        tr[k]['from_node'], tr[k]['to_node'] = pos[a], pos[b]
        tr[k]['from_status'] = tr[k]['to_status'] = 1
        tr[k]['u1'], tr[k]['u2'], tr[k]['sn'] = ua * 1000.0, ub * 1000.0, sn * 1e6
        tr[k]['uk'] = max(math.hypot(rr, xx) / zb, 1e-6)
        tr[k]['pk'] = rr / zb * sn * 1e6
        tr[k]['i0'], tr[k]['p0'] = 0.0, 0.0
        wf = W.wye_n if alta.startswith('YN') else W.wye if alta.startswith('Y') else W.delta
        wt = W.wye_n if baja.startswith('YN') else W.wye if baja.startswith('Y') else W.delta
        tr[k]['winding_from'], tr[k]['winding_to'] = wf, wt
        # El desfase no cambia la magnitud de la corriente de falla; power-grid-model exige uno impar entre D e Y.
        tr[k]['clock'] = 1 if (wf == W.delta) != (wt == W.delta) else 0
        tr[k]['tap_side'], tr[k]['tap_pos'], tr[k]['tap_min'], tr[k]['tap_max'], tr[k]['tap_nom'] = 0, 0, 0, 0, 0
        tr[k]['tap_size'] = 0.0
    fuentes = [n for n in nombres if nodos[n].get('fuente')]
    fu = ia(D.input, C.source, len(fuentes))
    fu['id'] = sig + np.arange(len(fuentes))
    sig += len(fuentes)
    clave = 'scc_mva' if caso == 'max' else 'scc_min_mva'
    for k, n in enumerate(fuentes):
        d = nodos[n]
        fu[k]['node'], fu[k]['status'] = pos[n], 1
        fu[k]['u_ref'] = float(d.get('v_pu') or 1.0)
        fu[k]['sk'] = float(d[clave]) * 1e6
        fu[k]['rx_ratio'] = float(d.get('rx') if d.get('rx') is not None else 0.1)
        fu[k]['z01_ratio'] = float(d.get('z0_z1') if d.get('z0_z1') is not None else 1.0)
    falla = ia(D.input, C.fault, 1)
    falla['id'] = sig
    falla['status'] = 1
    falla['fault_type'] = pgm.FaultType.three_phase
    falla['fault_phase'] = pgm.FaultPhase.default_value
    falla['fault_object'] = 0
    falla['r_f'], falla['x_f'] = 0.0, 0.0
    entrada = {C.node: nd, C.line: ln, C.link: lk, C.transformer: tr, C.source: fu, C.fault: falla}
    return entrada, nombres, sig


TIPO_PGM = {'3F': 'three_phase', '2F': 'two_phase', '2FT': 'two_phase_to_ground', '1FT': 'single_phase_to_ground'}


def ik_pgm(grafo: Mapping[str, Any], falla: str, caso: str = 'max',
           barras: Iterable[str] | None = None) -> dict[str, float]:
    """La Ik″ (kA, la de la fase más cargada) de una falla en cada barra alimentada, con power-grid-model."""
    pgm = _pgm()
    entrada, nombres, id_falla = _modelo_pgm(pgm, grafo, caso)
    objetivo = [n for n in nombres if barras is None or n in set(barras)]
    if not objetivo:
        return {}
    C, D = pgm.ComponentType, pgm.DatasetType
    upd = pgm.initialize_array(D.update, C.fault, (len(objetivo), 1))
    pos = {n: i for i, n in enumerate(nombres)}
    upd['id'] = id_falla
    upd['status'] = 1
    upd['fault_type'] = getattr(pgm.FaultType, TIPO_PGM[falla])
    upd['fault_phase'] = pgm.FaultPhase.default_value
    upd['fault_object'] = np.array([[pos[n]] for n in objetivo])
    escala = pgm.ShortCircuitVoltageScaling.maximum if caso == 'max' else pgm.ShortCircuitVoltageScaling.minimum
    res = pgm.PowerGridModel(entrada).calculate_short_circuit(
        update_data={C.fault: upd}, short_circuit_voltage_scaling=escala,
        calculation_method=pgm.CalculationMethod.iec60909)
    i_f = np.asarray(res[C.fault]['i_f']).reshape(len(objetivo), -1)
    return {n: float(np.max(np.abs(i_f[k]))) / 1000.0 for k, n in enumerate(objetivo)}


PANDAPOWER_FALLA = {'3F': '3ph', '2F': '2ph', '1FT': '1ph'}


def ik_pandapower(grafo: Mapping[str, Any], falla: str, caso: str = 'max') -> dict[str, float]:
    """La Ik″ (kA) con pandapower (``calc_sc``): el segundo motor de la trifásica, la bifásica y la monofásica."""
    import pandapower.shortcircuit as sc

    from ..oraculo import sin_avisos_numericos
    from .red_pandapower import red_de_grafo

    if falla not in PANDAPOWER_FALLA:
        raise FueraDeAlcance(f'pandapower no calcula la falla {falla}')
    net, barra, _ = red_de_grafo(grafo)
    vivos = _vivos(grafo)
    with sin_avisos_numericos():
        sc.calc_sc(net, fault=PANDAPOWER_FALLA[falla], case=caso, check_connectivity=True)
    return {n: float(net.res_bus_sc.ikss_ka.at[i]) for n, i in barra.items()
            if n in vivos and np.isfinite(net.res_bus_sc.ikss_ka.at[i])}


def limite_de(grafo: Mapping[str, Any], barra: str, limites_ka: Mapping[Any, float] | None) -> float | None:
    """La capacidad de ruptura de la barra: la suya (``ruptura_ka``) o la de su tensión en ``limites_ka``."""
    d = (grafo.get('nodos') or {}).get(barra) or {}
    if d.get('ruptura_ka') is not None:
        return float(d['ruptura_ka'])
    kv = float(d.get('kv') or 0.0)
    for k, v in (limites_ka or {}).items():
        if abs(float(k) - kv) <= 0.01 * max(kv, 1e-9):
            return float(v)
    return None


def violaciones_cortocircuito(grafo: Mapping[str, Any], ik: Mapping[str, Mapping[str, float]],
                              limites_ka: Mapping[Any, float] | None) -> list[dict[str, Any]]:
    """117:RF-29: cada barra cuya Ik″ máxima pasa la capacidad de ruptura, con su límite y su margen."""
    salida = []
    for falla, por in sorted(ik.items()):
        if not falla.endswith('|max'):
            continue
        for n, x in sorted(por.items()):
            lim = limite_de(grafo, n, limites_ka)
            if lim is not None and x > lim:
                salida.append({'tipo': 'cortocircuito', 'falla': falla.split('|')[0], 'elemento': n, 'valor': x,
                               'limite': lim, 'margen': lim - x})
    return salida


def cortocircuito(grafo: Mapping[str, Any], fallas: Iterable[str] = FALLAS, casos: Iterable[str] = CASOS_SC, *,
                  motor: str = 'pgm', limites_ka: Mapping[Any, float] | None = None,
                  barras: Iterable[str] | None = None) -> ResultadoEstudio:
    """117:RF-14: la Ik″ de cada falla pedida, máxima y mínima, en cada barra alimentada.

    Cada falla o caso que no cabe en la física del motor o en los datos del modelo queda en ``bloqueadas`` con su motivo
    (117:RF-4); el resto se calcula. Las barras salen con ``fase`` igual a la falla y el caso (``3F|max``), para que la
    comparación con DIgSILENT las empareje."""
    t0 = time.perf_counter()
    fallas, casos = [f for f in fallas], [c for c in casos]
    desconocidas = sorted(set(fallas) - set(FALLAS)) + sorted(set(casos) - set(CASOS_SC))
    if desconocidas:
        raise FueraDeAlcance(f'fallas o casos desconocidos: {", ".join(desconocidas)}')
    cero = not faltan_secuencia_cero(grafo)
    bloqueadas: dict[str, str] = {}
    ik: dict[str, dict[str, float]] = {}
    capacidad = CAPACIDADES[motor]
    for falla in fallas:
        motivo = compuerta(PedidoEstudio('cortocircuito', '', fallas=(falla,)), capacidad, tiene_secuencia_cero=cero)
        if motivo is None and motor == 'pandapower' and falla not in PANDAPOWER_FALLA:
            motivo = f'pandapower no calcula la falla {falla}.'
        if motivo is not None and falla.endswith('T') and not cero:
            motivo += ' Falta: ' + ', '.join(faltan_secuencia_cero(grafo)[:5])
        for caso in casos:
            clave = f'{falla}|{caso}'
            if motivo is not None:
                bloqueadas[clave] = motivo
                continue
            falta = faltan_para_cortocircuito(grafo, caso)
            if falta:
                bloqueadas[clave] = ('IEC 60909 pide la potencia de cortocircuito de cada fuente y falta: '
                                     + ', '.join(falta))
                continue
            ik[clave] = (ik_pgm(grafo, falla, caso, barras) if motor == 'pgm' else ik_pandapower(grafo, falla, caso))
    filas = [{'id': n, 'fase': clave, 'ik_ka': x} for clave, por in sorted(ik.items()) for n, x in sorted(por.items())]
    viol = violaciones_cortocircuito(grafo, ik, limites_ka)
    resumen: dict[str, Any] = {f'ik_max_{c.replace("|", "_")}_ka': max(p.values()) for c, p in ik.items() if p}
    resumen['violaciones'] = len(viol)
    return ResultadoEstudio(
        estudio='cortocircuito', motor=motor, converge=bool(ik), version=version_de(motor),
        diagnosticos=[f'{k}: {v}' for k, v in sorted(bloqueadas.items())], barras=filas, resumen=resumen,
        evidencia={'huella_modelo': huella(grafo), 'norma': 'IEC 60909', 'bloqueadas': bloqueadas,
                   'calculadas': sorted(ik), 'violaciones': viol},
        tiempo_s=time.perf_counter() - t0)

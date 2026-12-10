"""El grafo del gemelo en pandapower, para los estudios que hace pandapower en el motor abierto (117:RF-13, RF-14).

``adaptadores/oraculo.red_pandapower`` arma la red desde el ``FeederModel`` de un alimentador; los agentes y el oráculo
de la escalera trabajan con el grafo del gemelo, que puede ser un sistema entero con sus SET. Aquí se arma el mismo grafo
en pandapower con lo que el grafo trae: cada rama con su impedancia en ohmios (los de un transformador, en la tensión
de su lado ``desde``, como ``muestra_radial._relaciones``), los acopladores como maniobras de barra a barra, la carga
neta de cada barra y su banco aparte, y cada fuente como red externa con su consigna.

Nada se inventa: la potencia de cortocircuito de una fuente sale de su nodo (``scc_mva``, ``scc_min_mva``, ``rx`` y
``z0_z1``) y, si falta, el cortocircuito lo dice y no se calcula (107:RF-62, 117:RF-4).
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from ..digital_twin.contratos_fisicos import Z_ACOPLADOR_PU, posicion_de_toma
from ..digital_twin.muestra_radial import S_BASE


def es_transformador(r: Mapping[str, Any]) -> bool:
    """Una rama entre dos tensiones: la clase de DIgSILENT o sus dos tensiones nominales."""
    return str(r.get('clase') or '') == 'ElmTr2' or bool(r.get('u_desde_kv') and r.get('u_hasta_kv'))


def es_acoplador(r: Mapping[str, Any], kv: float) -> bool:
    """Una rama sin impedancia: la que ``muestra`` trata como acoplador (``Z_ACOPLADOR_PU``)."""
    if str(r.get('clase') or '') == 'ElmCoup':
        return True
    z = math.hypot(float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0))
    return z / (kv ** 2 / S_BASE) < Z_ACOPLADOR_PU


def _factor_toma(r: Mapping[str, Any]) -> tuple[float, int]:
    toma = r.get('toma') or {}
    if not toma.get('paso_pct'):
        return 1.0, 0
    pasos = posicion_de_toma(toma) - float(toma.get('neutra') or 0.0)
    return 1.0 + pasos * float(toma['paso_pct']) / 100.0, int(toma.get('lado') or 0)


def faltan_para_cortocircuito(grafo: Mapping[str, Any], caso: str = 'max') -> list[str]:
    """Las fuentes sin la potencia de cortocircuito del caso pedido (``scc_mva`` el máximo, ``scc_min_mva`` el mínimo)."""
    clave = 'scc_mva' if caso == 'max' else 'scc_min_mva'
    return sorted(f'{n} ({clave})' for n, d in (grafo.get('nodos') or {}).items()
                  if d.get('fuente') and not float(d.get(clave) or 0) > 0)


def red_de_grafo(grafo: Mapping[str, Any]):
    """La red de pandapower del grafo: ``(net, barra, elemento)``.

    ``barra``: nombre del nodo → índice de su barra. ``elemento``: identificador de la rama → ``('line'|'trafo'|'switch',
    índice)``. Las ramas abiertas quedan fuera de servicio, no se omiten: la maniobra sigue en la red."""
    import pandapower as pp

    nodos = grafo.get('nodos') or {}
    net = pp.create_empty_network(name='grafo', f_hz=60.0, sn_mva=S_BASE)
    nombres = sorted(nodos)
    kv = {n: float(nodos[n].get('kv') or 1.0) for n in nombres}
    idx = pp.create_buses(net, len(nombres), vn_kv=[kv[n] for n in nombres], name=nombres)
    barra = {n: int(i) for n, i in zip(nombres, idx)}
    for n in nombres:
        d = nodos[n]
        if d.get('fuente'):
            scc = float(d.get('scc_mva') or 0.0)
            scc_min = float(d.get('scc_min_mva') or 0.0)
            rx = float(d.get('rx') if d.get('rx') is not None else 0.1)
            pp.create_ext_grid(net, barra[n], vm_pu=float(d.get('v_pu') or 1.0), name=n,
                               s_sc_max_mva=scc or 1e6, rx_max=rx, s_sc_min_mva=scc_min or scc or 1e6, rx_min=rx,
                               x0x_max=float(d.get('z0_z1') or 1.0), r0x0_max=rx,
                               x0x_min=float(d.get('z0_z1') or 1.0), r0x0_min=rx)
        banco = float(d.get('banco_q_mvar') or 0.0)
        p, q = float(d.get('p_mw') or 0.0), float(d.get('q_mvar') or 0.0) + banco
        if p or q:
            pp.create_load(net, barra[n], p_mw=p, q_mvar=q, name=n)
        if banco or d.get('banco_p_mw'):
            pp.create_shunt(net, barra[n], q_mvar=-banco, p_mw=float(d.get('banco_p_mw') or 0.0), name=f'banco {n}')
    elemento: dict[str, tuple[str, int]] = {}
    for r in grafo.get('ramas') or []:
        a, b = r.get('desde'), r.get('hasta')
        if a not in barra or b not in barra:
            continue
        ident, cerrada = str(r.get('id')), bool(r.get('cerrada', True))
        if es_transformador(r):
            ua, ub = float(r.get('u_desde_kv') or kv[a]), float(r.get('u_hasta_kv') or kv[b])
            t, lado = _factor_toma(r)
            ua, ub = ua * (t if lado == 0 else 1.0), ub * (t if lado == 1 else 1.0)
            inom = float(r.get('inom_ka') or 0.0)
            sn = float(r.get('sn_mva') or 0.0) or (math.sqrt(3.0) * float(r.get('u_desde_kv') or kv[a]) * inom) or 1.0
            zb = ua ** 2 / sn
            rr, xx = float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0)
            vk, vkr = 100.0 * math.hypot(rr, xx) / zb, 100.0 * rr / zb
            alta, baja, u_alta, u_baja = (a, b, ua, ub) if ua >= ub else (b, a, ub, ua)
            conexion = [str(x or '').upper() for x in (r.get('conexion') or ('D', 'YN'))]
            if ua < ub:
                conexion = conexion[::-1]
            grupo = ('YNyn' if conexion[0].startswith('YN') and conexion[1].startswith('YN')
                     else 'Dyn' if conexion[1].startswith('YN') else 'Dy')
            i = pp.create_transformer_from_parameters(
                net, barra[alta], barra[baja], sn_mva=sn, vn_hv_kv=u_alta, vn_lv_kv=u_baja, vk_percent=vk,
                vkr_percent=vkr, pfe_kw=0.0, i0_percent=0.0, name=ident, in_service=cerrada, vector_group=grupo,
                vk0_percent=vk, vkr0_percent=vkr, mag0_percent=10_000.0, mag0_rx=0.0, si0_hv_partial=0.9)
            elemento[ident] = ('trafo', int(i))
        elif es_acoplador(r, kv[a]):
            i = pp.create_switch(net, barra[a], barra[b], et='b', closed=cerrada, name=ident)
            elemento[ident] = ('switch', int(i))
        else:
            rr, xx = float(r.get('r_ohm') or 0.0), float(r.get('x_ohm') or 0.0)
            r0 = float(r['r0_ohm']) if r.get('r0_ohm') is not None else rr
            x0 = float(r['x0_ohm']) if r.get('x0_ohm') is not None else xx
            i = pp.create_line_from_parameters(
                net, barra[a], barra[b], 1.0, rr, xx, 0.0, float(r.get('inom_ka') or 0.0) or 99.0, name=ident,
                in_service=cerrada, r0_ohm_per_km=r0, x0_ohm_per_km=x0, c0_nf_per_km=0.0)
            elemento[ident] = ('line', int(i))
    return net, barra, elemento

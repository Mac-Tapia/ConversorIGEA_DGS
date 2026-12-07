"""Rasgos eléctricos de la arquitectura ``csg2`` de la PINN del gemelo (spec 082, RF-39 a RF-45).

Por qué. La arquitectura ``csg`` solo ve, por rama, log |z|, el ángulo de z y log de la corriente nominal; las relaciones
de toma, el shunt y las fases ya viajaban en la muestra y solo entraban en la pérdida (investigación del 2026-12-06, P3). Lo
que DIgSILENT modela distinto de la física de la base (tomas, carga de las SED, líneas y fases) es el hueco que la red tiene
que aprender: el modelo en uso corrige un 26 % (0,00405 → 0,00300 p.u.) y su término de datos no baja.

Cada rasgo sale del grafo del gemelo y, si el grafo no lo trae, de las fichas de transformadores de SED: las del perfil de
la empresa antes que las de la NTP 370.400 del conversor (020:RF-63). Sin ninguno, el rasgo vale 0 y su indicador de «sin
dato» vale 1: nunca un número supuesto (RF-42). Los nombres de los atributos son los del catálogo de DIgSILENT de la spec
115 (``recursos/pf_catalogo.json``), con sus unidades.
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from itertools import pairwise
from typing import Any

import numpy as np

#: Tensión nominal máxima (kV) de la baja tensión en corriente alterna, IEC 60038: una SED es la barra de baja tensión de
#: un transformador. Universal: no depende de la empresa ni de su perfil.
KV_BAJA_TENSION = 1.0
#: Suelo del residuo de la base antes del logaritmo: el flujo mallado convergido deja ~10⁻¹⁰ p.u.
SUELO_RESIDUO = 1e-9

RASGOS_NODO_CSG2 = ('log10_kv', 'p_pu', 'q_pu', 'fuente', 'consigna', 'v_base', 'theta_base',
                    'shunt_p_pu', 'shunt_q_pu', 'distancia_fuente', 'es_sed', 'log10_kva_sed', 'p0_relativa',
                    'pcc_relativa', 'sin_dato_kva', 'sin_dato_perdidas', 'log10_residuo_base')
RASGOS_RAMA_CSG2 = ('log10_z', 'angulo_z', 'log10_inom', 'ru', 'rw', 'b_pu', 'sin_dato_b', 'fases_rel',
                    'sin_dato_fases', 'carga_base', 'sin_dato_inom')
#: Los siete primeros de cada nodo son las entradas de ``csg`` (cinco del grafo y la base física).
DIM_NODO_CSG = 7
DIM_RAMA_CSG = 3

#: De qué atributo del catálogo de DIgSILENT sale cada rasgo cuando el grafo trae el tipo (082:RF-43; 115).
ORIGEN_EN_CATALOGO = {'b_pu': ('TypLne', 'bline'), 'fases_rel': ('TypLne', 'nlnph'),
                      'log10_kva_sed': ('TypTr2', 'strn'), 'p0_relativa': ('TypTr2', 'pfe'),
                      'pcc_relativa': ('TypTr2', 'pcutr'), 'ru': ('TypTr2', 'dutap'), 'shunt_q_pu': ('ElmShnt', 'qcapn')}


def fases_y_susceptancia(r: Mapping[str, Any], z_base: float) -> tuple[float, float]:
    """Número de fases y susceptancia a tierra (p.u. de ``z_base``) de una rama; ``nan`` si el grafo no la trae.

    La susceptancia es la de los dos extremos del π (115:RF-7 a, b): la media Y de la línea o la magnetizante del
    transformador. El grafo rehecho de una muestra ya no trae su Y (va como banco en la barra) y la lleva en ``b_pu``. Un
    acoplador no tiene: su 0 es un dato, no un «sin dato».
    """
    # El grafo rehecho las lleva en ``fases_rasgo`` (082:RF-45); el del productor, en ``fases`` (``nlnph``/``nt2ph``).
    fases = r.get('fases_rasgo') or r.get('fases')
    fases = float(fases) if fases else math.nan
    if r.get('b_pu') is not None:
        return fases, float(r['b_pu'])
    if r.get('clase') == 'ElmCoup':
        return fases, 0.0
    ys = [complex(*r[c]) for c in ('y_desde_s', 'y_hasta_s') if r.get(c)]
    return fases, (sum(y.imag for y in ys) * z_base if ys else math.nan)


def trafo_de_sed(r: Mapping[str, Any], kv_a: float, kv_b: float) -> tuple[int, list] | None:
    """Si la rama es un transformador con su baja en BT, el extremo de la SED (0 desde, 1 hasta) y sus datos.

    Los datos son ``[kVA por unidad, unidades, kV de alta, P0 kW por unidad, Pcc kW por unidad]``, con ``None`` lo que no
    se sabe. La potencia es ``strn`` del tipo o, en los grafos que no lo traen (todos los anteriores a la RF-43), la de la
    corriente nominal que escribe el productor en el lado de alta: inom = strn/(√3·utrn_h)·ntnum.
    """
    if r.get('clase') != 'ElmTr2' and not ('u_desde_kv' in r and 'u_hasta_kv' in r):
        return None
    lado = 1 if kv_b <= kv_a else 0
    if min(kv_a, kv_b) > KV_BAJA_TENSION:
        return None
    tipo = r.get('tipo') or {}
    unidades = max(int(r.get('unidades') or 1), 1)
    alta = r.get('u_desde_kv') if lado == 1 else r.get('u_hasta_kv')
    kva = None
    if tipo.get('strn'):
        kva = float(tipo['strn']) * 1000.0
    elif alta and r.get('inom_ka'):
        kva = math.sqrt(3) * float(alta) * float(r['inom_ka']) * 1000.0 / unidades
    p0 = float(tipo['pfe']) if tipo.get('pfe') is not None else None
    pcc = float(tipo['pcutr']) if tipo.get('pcutr') is not None else None
    return lado, [kva, unidades, float(alta) if alta else max(kv_a, kv_b), p0, pcc]


def fichas_del_perfil() -> dict[str, list[dict[str, Any]]]:
    """Las fichas de transformadores de SED con que se calculan los rasgos: las del perfil y, aparte, las del conversor.

    Se guardan en la configuración del modelo (RF-44): Colab no tiene el perfil y un modelo tiene que dar los mismos rasgos
    en cualquier equipo. Las filas van con la potencia como texto, como quedan en JSON.
    """
    from ...dominio import perfil_empresa

    propia = ((perfil_empresa.datos_perfil().get('calibracion') or {}).get('transformadores_sed'))

    def tablas(seccion: Mapping[str, Any] | None) -> list[dict[str, Any]]:
        if not seccion:
            return []
        leidas = perfil_empresa.transformadores_sed({'calibracion': {'transformadores_sed': dict(seccion)}}) or {}
        return [{'norma': t['norma'], 'codigo': t['codigo'], 'kv_min': t['kv_min'], 'kv_max': t['kv_max'],
                 'fichas': {f'{k:g}': list(v) for k, v in t['fichas'].items()}} for t in leidas.get('tablas') or []]

    return {'perfil': tablas(propia), 'conversor': tablas(perfil_empresa.seccion_transformadores_sed({}))}


def _de_tabla(tabla: Mapping[str, Any], kva: float) -> tuple[float, float] | None:
    filas = sorted((float(k), v) for k, v in tabla['fichas'].items())
    for k, v in filas:
        if math.isclose(k, kva, rel_tol=1e-6):
            return float(v[0]), float(v[1])
    for (k0, v0), (k1, v1) in pairwise(filas):
        if k0 < kva < k1:
            # Entre dos potencias de la tabla, en log-log: las pérdidas crecen como una potencia de la potencia nominal.
            # Fuera de la tabla no se extrapola (trafos_sed: las fórmulas de la norma no valen tan lejos).
            t = math.log(kva / k0) / math.log(k1 / k0)
            return tuple(math.exp(math.log(a) + t * (math.log(b) - math.log(a))) for a, b in zip(v0[:2], v1[:2]))
    return None


def ficha_sed(kva: float, kv_alta: float, fichas: Mapping[str, Sequence[Mapping[str, Any]]] | None
              ) -> tuple[float, float] | None:
    """P0 y Pcc (W) de un transformador de ``kva`` con ``kv_alta`` de alta: la ficha del perfil y, sin ella, la del
    conversor; ``None`` si ninguna tabla cubre esa tensión y esa potencia (RF-41, RF-42)."""
    for origen in ('perfil', 'conversor'):
        for tabla in (fichas or {}).get(origen) or []:
            if tabla['kv_min'] < kv_alta <= tabla['kv_max'] and (fila := _de_tabla(tabla, kva)) is not None:
                return fila
    return None


def distancia_electrica(aristas: np.ndarray, z: np.ndarray, fuente: np.ndarray) -> np.ndarray:
    """Suma de |z| (p.u.) por el camino más corto desde la fuente más cercana; 0 en lo que no alcanza ninguna."""
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import dijkstra

    n = len(fuente)
    fuentes = np.flatnonzero(fuente)
    if not len(fuentes) or not aristas.shape[1]:
        return np.zeros(n)
    peso = np.maximum(np.abs(z), 1e-12)          # un acoplador pesa casi nada, pero dijkstra no admite ceros explícitos
    grafo = coo_matrix((peso, (aristas[0], aristas[1])), shape=(n, n)).tocsr()
    d = dijkstra(grafo, directed=True, indices=fuentes, min_only=True)
    return np.where(np.isfinite(d), d, 0.0)


def rasgos_csg2(m: Any, residuo_base: np.ndarray, fichas: Mapping[str, Any] | None) -> tuple[np.ndarray, np.ndarray]:
    """Las columnas de nodo que ``csg2`` añade a las siete de ``csg`` y las once de rama (RF-39, RF-40).

    ``m`` es una ``oraculo.Muestra`` con su base física ya calculada (``m.base``) y ``residuo_base`` el desbalance de esa
    base en cada nodo. Las fichas son las del modelo (``Entrenamiento.fichas_sed``), no las del perfil de este equipo.
    """
    n, k = len(m.ids), m.aristas.shape[1]
    shunt = m.s_shunt if m.s_shunt is not None else np.zeros(n, dtype=complex)
    nodo = np.zeros((n, len(RASGOS_NODO_CSG2) - DIM_NODO_CSG))
    col = {c: i - DIM_NODO_CSG for i, c in enumerate(RASGOS_NODO_CSG2)}
    nodo[:, col['shunt_p_pu']] = shunt.real
    nodo[:, col['shunt_q_pu']] = shunt.imag
    nodo[:, col['distancia_fuente']] = np.log1p(distancia_electrica(m.aristas, m.z, m.fuente))
    nodo[:, col['log10_residuo_base']] = np.log10(np.asarray(residuo_base, dtype=float) + SUELO_RESIDUO)
    for i, trafos in (m.seds or {}).items():
        nodo[i, col['es_sed']] = 1.0
        kva_total = p0_total = pcc_total = 0.0
        sin_kva = sin_perdidas = False
        for kva, unidades, kv_alta, p0, pcc in trafos:
            if not kva:
                sin_kva = sin_perdidas = True
                continue
            kva_total += kva * unidades
            if p0 is None or pcc is None:
                ficha = ficha_sed(kva, kv_alta, fichas)
                if ficha is None:
                    sin_perdidas = True
                    continue
                p0, pcc = (ficha[0] / 1000.0 if p0 is None else p0), (ficha[1] / 1000.0 if pcc is None else pcc)
            p0_total += p0 * unidades
            pcc_total += pcc * unidades
        nodo[i, col['sin_dato_kva']] = float(sin_kva)
        nodo[i, col['sin_dato_perdidas']] = float(sin_perdidas)
        if kva_total > 0:
            nodo[i, col['log10_kva_sed']] = math.log10(kva_total)
            if not sin_perdidas:
                nodo[i, col['p0_relativa']] = p0_total / kva_total
                nodo[i, col['pcc_relativa']] = pcc_total / kva_total
    rama = np.zeros((k, len(RASGOS_RAMA_CSG2)))
    c = {nombre: i for i, nombre in enumerate(RASGOS_RAMA_CSG2)}
    rama[:, c['log10_z']] = np.log10(np.abs(m.z) + 1e-9)
    rama[:, c['angulo_z']] = np.angle(m.z)
    rama[:, c['log10_inom']] = np.log10(m.inom + 1e-6)
    rama[:, c['ru']], rama[:, c['rw']] = m.ru, m.rw
    b = m.b_rama if m.b_rama is not None else np.full(k, np.nan)
    fases = m.fases_rama if m.fases_rama is not None else np.full(k, np.nan)
    rama[:, c['b_pu']] = np.nan_to_num(b)
    rama[:, c['sin_dato_b']] = np.isnan(b)
    rama[:, c['fases_rel']] = np.nan_to_num(fases) / 3.0
    rama[:, c['sin_dato_fases']] = np.isnan(fases)
    # La corriente de la base frente a la nominal, en el sentido de cada arista: la cargabilidad de ``estado_electrico``.
    vc = m.base[:, 0] * np.exp(1j * m.base[:, 1])
    a, d = m.aristas
    con_inom = m.inom > 0
    corriente = np.abs((vc[a] / m.ru - vc[d] / m.rw) / m.z) / m.ru
    rama[:, c['carga_base']] = np.where(con_inom, corriente / np.where(con_inom, m.inom, 1.0), 0.0)
    rama[:, c['sin_dato_inom']] = ~con_inom
    return nodo, rama

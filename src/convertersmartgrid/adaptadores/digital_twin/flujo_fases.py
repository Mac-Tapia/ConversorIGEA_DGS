"""Flujo desequilibrado del gemelo con power-grid-model (spec 082, RF-21 y RF-22).

El oráculo de obras resolvía la red del gemelo equilibrada, con todas sus ramas trifásicas. En Pisco (2026-12-03) hay
1 057 ramas de una o dos fases y DIgSILENT, que calcula desequilibrado (``iopt_net=1``), daba el doble de caída: el oráculo
aprobaba variantes que DIgSILENT rechazaba y cada una costaba de 800 a 1 300 s por alimentador en confirmarse.

power-grid-model no tiene equipos de una o dos fases (issue 1691): cada rama es trifásica con su secuencia cero y la carga
va solo en sus fases. Es lo que ya hace el oráculo de la conversión con pandapower (082, plan: «Todos los tramos son
trifásicos»): un tramo monofásico solo lleva corriente en su fase y su caída sale de la impedancia propia, (Z0 + 2·Z1)/3.
Kersting, *Distribution System Modeling and Analysis*, cap. 4 y 6 (doi 10.1201/9781315120782).

La red es la de ``SistemaMallado`` en por unidad (1 kV y 1 MVA de base en el motor, así 1 p.u. de impedancia es 1 Ω, como
``motores_flujo.pgm``). Cada rama dirigida va como una línea con el doble de su impedancia: las dos de una rama, en paralelo,
dan la suya sin tener que emparejarlas, y su relación entra como el π exacto de ``SistemaMallado`` (la serie entre sus dos
barras y lo demás a tierra en cada una).
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from .flujo import Solucion, SistemaMallado

#: Impedancia (p.u.) de la secuencia cero de una rama que no la deja pasar (un transformador con la alta en D).
Z0_ABIERTA = 1e6
#: Corriente base de fase del motor: 1 MVA a 1 kV entre fases.
I_BASE_A = 1e6 / (math.sqrt(3.0) * 1000.0)


@dataclass
class DatosFases:
    """Lo que el grafo dice de las fases, por barra y por arista de la muestra (082:RF-21).

    ``presentes`` (barras × 3) marca las fases que tiene cada barra; ``patron_p`` y ``patron_q`` (barras × 3), la fracción
    de su carga existente en cada fase; ``z0`` (aristas), la impedancia de secuencia cero de la rama (``nan``: la de
    secuencia positiva); ``paso_cero`` (aristas), si la secuencia cero la atraviesa; ``y0_tierra`` (barras), la admitancia
    de secuencia cero a tierra de la estrella de un transformador.
    """
    presentes: np.ndarray
    patron_p: np.ndarray
    patron_q: np.ndarray
    z0: np.ndarray
    paso_cero: np.ndarray
    y0_tierra: np.ndarray

    def por_fase(self, s: np.ndarray, s_patron: np.ndarray | None = None) -> np.ndarray:
        """La demanda de cada barra en cada fase (barras × 3, p.u.).

        ``s_patron`` es la parte que sigue el reparto de la carga existente (la demanda leída, por su factor); el resto
        (cargas nuevas, bancos) va por igual entre las fases de la barra: una carga nueva trifásica no hereda el reparto de
        las monofásicas que ya colgaban de esa barra.
        """
        s = np.asarray(s, dtype=complex)
        sp = s if s_patron is None else np.asarray(s_patron, dtype=complex)
        igual = self.presentes / np.maximum(self.presentes.sum(axis=1, keepdims=True), 1)
        resto = s - sp
        return (self.patron_p * sp.real[:, None] + 1j * self.patron_q * sp.imag[:, None]
                + igual * resto[:, None])


def _letras(d: Mapping[str, Any]) -> str:
    return ''.join(x for x in 'ABC' if x in str(d.get('letras') or '')) or 'ABC'


def tiene_letras(grafo: Mapping[str, Any]) -> bool:
    """Si el grafo trae las letras de fase (082:RF-19) y alguna barra o carga no es trifásica equilibrada."""
    nodos = grafo.get('nodos') or {}
    if not any('letras' in d for d in nodos.values()):
        return False
    for d in nodos.values():
        if _letras(d) != 'ABC':
            return True
        fases = d.get('carga_fases_mw') or {}
        if fases and len({round(float(v), 9) for v in fases.values()} | ({0.0} if len(fases) < 3 else set())) > 1:
            return True
    return False


def aviso_sin_letras(grafo: Mapping[str, Any]) -> str | None:
    """082:RF-20: el aviso de un grafo con ramas de menos de tres fases y sin sus letras; ``None`` si no hace falta."""
    nodos = grafo.get('nodos') or {}
    if any('letras' in d for d in nodos.values()):
        return None
    n = sum(1 for r in grafo.get('ramas') or [] if r.get('fases') is not None and float(r['fases']) < 3)
    if not n:
        return None
    return (f'el grafo tiene {n} ramas de menos de tres fases y no trae sus letras: el oráculo lo calcula equilibrado, '
            'una aproximación que puede dar menos caída que DIgSILENT; léalo de nuevo para tener las fases')


def datos_de_fases(grafo: Mapping[str, Any], ids: Sequence[str], usadas: Sequence[tuple]) -> DatosFases:
    """Los ``DatosFases`` de una muestra. ``usadas``: por cada rama que entró, ``(rama, a, b, z, en_a, en_b, z_base)``, en el
    orden de sus dos aristas (a→b y b→a), como las añade ``oraculo.muestra``."""
    nodos = grafo.get('nodos') or {}
    n = len(ids)
    presentes = np.zeros((n, 3), dtype=bool)
    patron_p = np.zeros((n, 3))
    patron_q = np.zeros((n, 3))
    for i, nombre in enumerate(ids):
        d = nodos.get(nombre) or {}
        letras = _letras(d)
        presentes[i] = [x in letras for x in 'ABC']
        igual = presentes[i] / presentes[i].sum()
        for destino, clave in ((patron_p, 'carga_fases_mw'), (patron_q, 'carga_fases_mvar')):
            fases = d.get(clave) or {}
            v = np.array([float(fases.get(x) or 0.0) for x in 'ABC'])
            destino[i] = v / v.sum() if fases and abs(v.sum()) > 1e-12 else igual
    z0, paso, y0 = [], [], np.zeros(n, dtype=complex)
    for r, a, b, zz, en_a, en_b, z_base in usadas:
        clase = str(r.get('clase') or 'ElmLne')
        pasa = True
        if clase == 'ElmTr2':
            alta, baja = (str(x or '').upper() for x in (r.get('conexion') or ('D', 'YN')))
            fases = float(r.get('fases') or 3)
            # 082 (plan): una SED de una o dos unidades es una estrella-estrella; una trifásica D-YN aísla la media de la
            # secuencia cero de su baja y la pone a tierra en la baja.
            pasa = fases < 3 or (alta.startswith('YN') and baja.startswith('YN'))
            if not pasa and baja.startswith('YN'):
                y0[b] += 1.0 / (zz * en_b ** 2)
        z0_rama = complex('nan')
        if clase == 'ElmLne' and r.get('r0_ohm') is not None and r.get('x0_ohm') is not None:
            z0_rama = complex(float(r['r0_ohm']), float(r['x0_ohm'])) / z_base
        for _ in range(2):
            z0.append(z0_rama)
            paso.append(pasa)
    return DatosFases(presentes, patron_p, patron_q, np.array(z0, dtype=complex), np.array(paso, dtype=bool), y0)


def _pgm():
    from .motores_flujo import MotorNoDisponible, rutas_de_dependencias

    rutas_de_dependencias()
    try:
        import power_grid_model as pgm
        from power_grid_model.errors import PowerGridError
    except ImportError as exc:
        raise MotorNoDisponible(f'power-grid-model no está instalado: {exc}') from exc
    return pgm, PowerGridError


def _en_barras_unidas(sis: SistemaMallado, s_fases: np.ndarray) -> np.ndarray:
    s = np.zeros((sis.n, 3), dtype=complex)
    np.add.at(s, sis.indice, np.asarray(s_fases, dtype=complex))
    return s


def _modelo(sis: SistemaMallado, datos: DatosFases, s: np.ndarray, exponente: float,
            con_carga: np.ndarray | None = None, consigna: np.ndarray | None = None) -> tuple[dict, dict]:
    """Los datos de entrada de power-grid-model: nodos, líneas, fuentes, cargas (``s``, barras unidas × 3) y lo que va a
    tierra. ``con_carga`` (barras unidas) marca las que llevan carga; en un lote, las de cualquier escenario.
    ``consigna``: la tensión de cada fuente en orden de barra, como en ``SistemaMallado.resolver``."""
    from .motores_flujo import MotorNoDisponible

    pgm, _ = _pgm()
    C, D, ia = pgm.ComponentType, pgm.DatasetType, pgm.initialize_array
    tipos = {0.0: pgm.LoadGenType.const_power, 1.0: pgm.LoadGenType.const_current,
             2.0: pgm.LoadGenType.const_impedance}
    if float(exponente) not in tipos:
        raise MotorNoDisponible(f'exponente de carga {exponente}: el motor por fases admite 0, 1 o 2')
    a, b, z, ro, rd, y_ext, acoplador = sis._arista
    n, idx = sis.n, sis.indice
    reales = np.flatnonzero(~acoplador & (idx[a] != idx[b]))
    ka, kb = idx[a[reales]], idx[b[reales]]
    zr, ror, rdr = z[reales], ro[reales], rd[reales]
    y = 1.0 / zr
    # El π de cada arista dirigida: la mitad de la serie (va en los dos sentidos) y lo de su origen a tierra.
    z_linea = 2.0 * zr * ror * rdr
    tierra1 = np.zeros(n, dtype=complex)
    np.add.at(tierra1, ka, y / ror ** 2 - y / (ror * rdr) + y_ext[reales] / ror ** 2)
    tierra1 += np.conj(sis.s_shunt)                       # los bancos, una admitancia (115:RF-7 e)
    z0 = np.where(np.isfinite(datos.z0[reales]), datos.z0[reales], zr)
    z0_linea = np.where(datos.paso_cero[reales], 2.0 * z0 * ror * rdr, Z0_ABIERTA)
    tierra0 = np.zeros(n, dtype=complex)
    np.add.at(tierra0, idx, datos.y0_tierra)

    nodos = ia(D.input, C.node, n)
    nodos['id'], nodos['u_rated'] = np.arange(n), 1000.0
    m = len(reales)
    lineas = ia(D.input, C.line, m)
    lineas['id'] = n + np.arange(m)
    lineas['from_node'], lineas['to_node'] = ka, kb
    lineas['from_status'], lineas['to_status'] = 1, 1
    lineas['r1'], lineas['x1'] = np.maximum(z_linea.real, 1e-9), z_linea.imag
    lineas['r0'], lineas['x0'] = np.maximum(z0_linea.real, 1e-9), z0_linea.imag
    lineas['c1'], lineas['tan1'], lineas['c0'], lineas['tan0'] = 0.0, 0.0, 0.0, 0.0
    lineas['i_n'] = 1e6
    siguiente = n + m
    fijas = np.asarray(sis.fijas)
    fuentes = ia(D.input, C.source, len(fijas))
    fuentes['id'] = siguiente + np.arange(len(fijas))
    fuentes['node'], fuentes['status'] = fijas, 1
    vs = sis.consigna.copy()
    if consigna is not None:
        for i, u in zip(sis._fuentes_orig, consigna, strict=True):
            vs[sis.indice[i]] = float(u)
    fuentes['u_ref'], fuentes['sk'] = vs[fijas].real, 1e15
    fuentes['rx_ratio'], fuentes['z01_ratio'] = 0.1, 1.0
    siguiente += len(fijas)
    if con_carga is None:
        con_carga = np.abs(s).sum(axis=1) > 0
    nodo_carga = np.flatnonzero(con_carga)
    cargas = ia(D.input, C.asym_load, len(nodo_carga))
    cargas['id'] = siguiente + np.arange(len(nodo_carga))
    cargas['node'], cargas['status'] = nodo_carga, 1
    cargas['type'] = tipos[float(exponente)]
    cargas['p_specified'], cargas['q_specified'] = s[nodo_carga].real * 1e6, s[nodo_carga].imag * 1e6
    siguiente += len(nodo_carga)
    con_tierra = np.flatnonzero((np.abs(tierra1) > 1e-12) | (np.abs(tierra0) > 1e-12))
    paralelos = ia(D.input, C.shunt, len(con_tierra))
    paralelos['id'] = siguiente + np.arange(len(con_tierra))
    paralelos['node'], paralelos['status'] = con_tierra, 1
    paralelos['g1'], paralelos['b1'] = tierra1[con_tierra].real, tierra1[con_tierra].imag
    paralelos['g0'], paralelos['b0'] = tierra0[con_tierra].real, tierra0[con_tierra].imag
    entrada = {C.node: nodos, C.line: lineas, C.source: fuentes, C.asym_load: cargas, C.shunt: paralelos}
    return entrada, {'reales': reales, 'fijas': fijas, 'cargas': cargas['id'], 'nodo_carga': nodo_carga}


def _solucion_de(sis: SistemaMallado, datos: DatosFases, ids: dict, res: Mapping, s_total: np.ndarray,
                 iteraciones: int) -> Solucion:
    """La ``Solucion`` de un resultado de power-grid-model (de un flujo o de un escenario del lote)."""
    from .motores_flujo import sin_converger

    pgm, _ = _pgm()
    C = pgm.ComponentType
    u = res[C.node]['u_pu']
    if not np.all(np.isfinite(u[sis.alimentado])):
        return sin_converger(sis, s_total, iteraciones)
    idx = sis.indice
    v_fases = np.where(sis.alimentado[:, None], u, 0.0)[idx]
    v = np.where(datos.presentes, v_fases, np.inf).min(axis=1)
    v = np.where(np.isfinite(v), v, 0.0)
    theta_fases = np.where(sis.alimentado[:, None], res[C.node]['u_angle'], 0.0)[idx]
    theta = theta_fases[:, 0]
    i_ramas = np.full(len(sis._arista[0]), np.nan)
    i_ramas[ids['reales']] = 2.0 * np.max(res[C.line]['i_from'], axis=1) / I_BASE_A
    p_fuente, q_fuente = res[C.source]['p'].sum(axis=1), res[C.source]['q'].sum(axis=1)
    p_carga = float(res[C.asym_load]['p'].sum()) if len(ids['nodo_carga']) else 0.0
    por_barra = {int(k): complex(p, q) / 1e6 for k, p, q in zip(ids['fijas'], p_fuente, q_fuente, strict=True)}
    s_fuentes = np.array([por_barra[int(idx[i])] for i in sis._fuentes_orig])
    perdidas = float(p_fuente.sum() - p_carga) / 1e6
    return Solucion(v, theta, iteraciones, True, perdidas, s_fuentes, v_fases=v_fases, i_ramas=i_ramas,
                    theta_fases=theta_fases)


def pgm_fases(sis: SistemaMallado, s_fases: np.ndarray, datos: DatosFases, *, exponente: float = 0.0,
              iteraciones: int = 40, tolerancia: float = 1e-8, consigna: np.ndarray | None = None) -> Solucion:
    """El flujo desequilibrado de power-grid-model (``symmetric=False``) con la demanda de cada fase (082:RF-21, RF-22).

    La ``Solucion`` lleva en ``v`` la tensión mínima de las fases que tiene cada barra, para que todo criterio que lee
    ``v`` juzgue por fases sin cambiar; ``v_fases`` las tres y ``i_ramas`` la corriente de la fase más cargada de cada
    arista (p.u. de la corriente de fase base).
    """
    from .motores_flujo import sin_converger

    pgm, PowerGridError = _pgm()
    s = _en_barras_unidas(sis, s_fases)
    entrada, ids = _modelo(sis, datos, s, exponente, consigna=consigna)
    try:
        res = pgm.PowerGridModel(entrada).calculate_power_flow(
            symmetric=False, error_tolerance=tolerancia, max_iterations=iteraciones,
            calculation_method=pgm.CalculationMethod.newton_raphson)
    except PowerGridError:
        return sin_converger(sis, s.sum(axis=1), iteraciones)
    return _solucion_de(sis, datos, ids, res, s.sum(axis=1), iteraciones)


def pgm_fases_lote(sis: SistemaMallado, escenarios: Sequence[np.ndarray], datos: DatosFases, *,
                   exponente: float = 0.0, iteraciones: int = 40, tolerancia: float = 1e-8,
                   hilos: int = -1) -> list[Solucion]:
    """Muchas demandas sobre la misma red en un solo lote de power-grid-model (082:RF-25, RF-26).

    ``escenarios`` trae la demanda de cada fase (barras × 3, p.u.) de cada uno. La red se arma una vez y cada escenario
    solo cambia sus cargas (``update_data``): es lo que cambia entre los sorteos de la demanda y los puntos de valle de
    una variante, que el oráculo medía uno a uno. ``hilos`` es el ``threading`` de power-grid-model (-1 en serie, 0 todos
    los núcleos); el resultado no depende de él (082:RF-26). Un escenario que no converge sale sin converger, sin parar
    a los demás.
    """
    from .motores_flujo import sin_converger

    if not len(escenarios):
        return []
    pgm, PowerGridError = _pgm()
    C, D = pgm.ComponentType, pgm.DatasetType
    s = np.stack([_en_barras_unidas(sis, e) for e in escenarios])
    entrada, ids = _modelo(sis, datos, s[0], exponente, con_carga=np.abs(s).sum(axis=(0, 2)) > 0)
    nodo = ids['nodo_carga']
    cargas = pgm.initialize_array(D.update, C.asym_load, (len(escenarios), len(nodo)))
    cargas['id'] = ids['cargas']
    cargas['p_specified'], cargas['q_specified'] = s[:, nodo].real * 1e6, s[:, nodo].imag * 1e6
    modelo = pgm.PowerGridModel(entrada)
    totales = s.sum(axis=2)
    try:
        res = modelo.calculate_power_flow(symmetric=False, error_tolerance=tolerancia, max_iterations=iteraciones,
                                          calculation_method=pgm.CalculationMethod.newton_raphson,
                                          update_data={C.asym_load: cargas}, threading=hilos,
                                          continue_on_batch_error=True)
    except PowerGridError:
        return [sin_converger(sis, t, iteraciones) for t in totales]
    error = modelo.batch_error
    fallidos = set() if error is None else {int(k) for k in error.failed_scenarios}
    return [sin_converger(sis, totales[k], iteraciones) if k in fallidos else
            _solucion_de(sis, datos, ids, {c: res[c][k] for c in res}, totales[k], iteraciones)
            for k in range(len(escenarios))]


def resolver_red(sis: SistemaMallado, s: np.ndarray, *, exponente: float = 0.0,
                 s_patron: np.ndarray | None = None, consigna: np.ndarray | None = None) -> Solucion:
    """El único punto donde el gemelo elige su flujo (082:RF-21, F4): por fases si la red trae fases; si no, el Z-bus.

    Sin power-grid-model, o con una carga que el motor por fases no admite, el Z-bus equilibrado, dicho en ``avisos``.
    """
    datos = getattr(sis, 'fases', None)
    if datos is None:
        return sis.resolver(s, exponente=exponente, consigna=consigna)
    from .motores_flujo import MotorNoDisponible

    try:
        return pgm_fases(sis, datos.por_fase(s, s_patron), datos, exponente=exponente, consigna=consigna)
    except MotorNoDisponible as exc:
        sol = sis.resolver(s, exponente=exponente, consigna=consigna)
        sol.avisos = [f'sin el motor por fases ({exc}): flujo equilibrado, una aproximación']
        return sol


def resolver_red_lote(sis: SistemaMallado, demandas: Sequence[np.ndarray], *, exponente: float = 0.0,
                      patrones: Sequence[np.ndarray | None] | None = None, hilos: int = -1) -> list[Solucion]:
    """:func:`resolver_red` de muchas demandas sobre la misma red: por fases, en un lote (082:RF-25); si no, una a una."""
    patrones = list(patrones) if patrones is not None else [None] * len(demandas)
    datos = getattr(sis, 'fases', None)
    if datos is None:
        return [sis.resolver(s, exponente=exponente) for s in demandas]
    from .motores_flujo import MotorNoDisponible

    try:
        return pgm_fases_lote(sis, [datos.por_fase(s, p) for s, p in zip(demandas, patrones, strict=True)], datos,
                              exponente=exponente, hilos=hilos)
    except MotorNoDisponible:
        return [resolver_red(sis, s, exponente=exponente, s_patron=p) for s, p in zip(demandas, patrones, strict=True)]

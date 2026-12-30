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
import os
import threading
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
    de secuencia cero a tierra de la estrella de un transformador. ``ramas`` (aristas × 3, 082:RF-99), las fases de cada
    rama, para OpenDSS; sin ellas, las comunes de sus dos barras.
    """
    presentes: np.ndarray
    patron_p: np.ndarray
    patron_q: np.ndarray
    z0: np.ndarray
    paso_cero: np.ndarray
    y0_tierra: np.ndarray
    ramas: np.ndarray | None = None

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
    z0, paso, y0, de_rama = [], [], np.zeros(n, dtype=complex), []
    for r, a, b, zz, en_a, en_b, z_base in usadas:
        # 082:RF-99: las fases de la rama para OpenDSS: sus letras (082:RF-19) o, sin ellas, las comunes de sus barras.
        propias = np.array([x in str(r.get('letras') or '') for x in 'ABC'])
        if not propias.any():
            propias = presentes[a] & presentes[b]
        de_rama += [propias, propias]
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
    return DatosFases(presentes, patron_p, patron_q, np.array(z0, dtype=complex), np.array(paso, dtype=bool), y0,
                      ramas=np.array(de_rama, dtype=bool).reshape(-1, 3))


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


def _pi_de_aristas(sis: SistemaMallado, datos: DatosFases) -> tuple[np.ndarray, ...]:
    """La red de los dos motores por fases, la misma para los dos (082:RF-99): ``(reales, ka, kb, z_linea, z0_linea,
    tierra1, tierra0)``. ``reales``, las aristas que no son acopladores ni unen una barra consigo; ``ka``/``kb``, sus barras
    unidas; ``z_linea``/``z0_linea``, su impedancia de secuencia positiva y cero; ``tierra1``/``tierra0`` (barras unidas),
    lo que va a tierra en cada secuencia."""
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
    return reales, ka, kb, z_linea, z0_linea, tierra1, tierra0


def _corrientes_con_toma(sis: SistemaMallado, datos: DatosFases, v_fases: np.ndarray, theta_fases: np.ndarray,
                         i_ramas_fases: np.ndarray) -> np.ndarray:
    """082:RF-151: la corriente de cada fase de las ramas con relación distinta de 1 (tomas, reguladores).

    El motor resuelve su π equivalente y devuelve la corriente de la serie, que con una toma lleva además la que circula
    entre las dos admitancias a tierra del π: un regulador de 245 A en +7,5 % salía al 2198 % cuando pasaban 67 A. La de la
    rama es ``y·(Va/ro² − Vb/(ro·rd))``. Sin paso de secuencia cero, sin la componente homopolar de las tensiones."""
    a, b, z, ro, rd, _y, acoplador = sis._arista
    con = np.flatnonzero(~acoplador & (np.abs(ro * rd - 1.0) + np.abs(ro - rd) > 1e-9) & np.isfinite(i_ramas_fases[:, 0]))
    if not len(con):
        return i_ramas_fases
    u = np.nan_to_num(np.asarray(v_fases)) * np.exp(1j * np.nan_to_num(np.asarray(theta_fases)))
    va, vb = u[a[con]], u[b[con]]
    sin_cero = ~datos.paso_cero[con]
    for t in (va, vb):
        t[sin_cero] -= t[sin_cero].mean(axis=1, keepdims=True)
    salida = i_ramas_fases.copy()
    y, r1, r2 = (1.0 / z[con])[:, None], ro[con][:, None], rd[con][:, None]
    salida[con] = np.abs(y * (va / r1 ** 2 - vb / (r1 * r2)))
    return salida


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
    n = sis.n
    reales, ka, kb, z_linea, z0_linea, tierra1, tierra0 = _pi_de_aristas(sis, datos)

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
    # 117:RF-27: la corriente de cada fase, no solo la de la peor (082:RF-22 la sigue dando en ``i_ramas``).
    i_ramas_fases = np.full((len(sis._arista[0]), 3), np.nan)
    i_ramas_fases[ids['reales']] = 2.0 * np.asarray(res[C.line]['i_from']) / I_BASE_A
    i_ramas_fases = _corrientes_con_toma(sis, datos, v_fases, theta_fases, i_ramas_fases)
    i_ramas = np.max(i_ramas_fases, axis=1)
    p_fuente, q_fuente = res[C.source]['p'].sum(axis=1), res[C.source]['q'].sum(axis=1)
    p_carga = float(res[C.asym_load]['p'].sum()) if len(ids['nodo_carga']) else 0.0
    por_barra = {int(k): complex(p, q) / 1e6 for k, p, q in zip(ids['fijas'], p_fuente, q_fuente, strict=True)}
    s_fuentes = np.array([por_barra[int(idx[i])] for i in sis._fuentes_orig])
    perdidas = float(p_fuente.sum() - p_carga) / 1e6
    return Solucion(v, theta, iteraciones, True, perdidas, s_fuentes, v_fases=v_fases, i_ramas=i_ramas,
                    theta_fases=theta_fases, motor='pgm', i_ramas_fases=i_ramas_fases)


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


# --------------------------------------------------------------------------- 082:RF-99, RF-100: OpenDSS por fases
#: La base del circuito de OpenDSS: 1 kV entre fases y 1 MVA, como power-grid-model (1 p.u. de impedancia es 1 Ω y la
#: corriente de fase base es ``I_BASE_A``).
KV_DSS = 1.0
#: El modelo de carga de OpenDSS de cada exponente: 1 potencia constante, 5 corriente constante, 2 impedancia constante.
MODELO_DSS = {0.0: 1, 1.0: 5, 2.0: 2}
#: Por debajo de su ``vminpu`` una carga de OpenDSS pasa a impedancia constante (0,95 de fábrica): con 0,95 una barra de
#: Pisco a 0,93 p.u. ya no consumía su potencia y la caída salía menor que la de power-grid-model.
VMIN_CARGA_PU = 0.05
#: La impedancia de la fuente (Ω, en la base de 1 kV): la de power-grid-model es la de 1e15 MVA, una fuente ideal.
Z_FUENTE_DSS = 1e-9
_CONTEXTOS = threading.local()


def _dss():
    """El motor de OpenDSS (dss-python), un contexto por hilo: la web resuelve en varios hilos a la vez y el motor de
    OpenDSS es uno por contexto."""
    from .motores_flujo import MotorNoDisponible, rutas_de_dependencias

    rutas_de_dependencias()
    ctx = getattr(_CONTEXTOS, 'dss', None)
    if ctx is None:
        try:
            from dss import DSS
        except ImportError as exc:
            raise MotorNoDisponible(f'dss-python no está instalado: {exc}') from exc
        ctx = _CONTEXTOS.dss = DSS.NewContext()
    return ctx


def _num(x: float) -> str:
    return repr(float(x))


def _matriz_de_fases(z1: complex, z0: complex, k: int) -> tuple[str, str]:
    """La matriz de fases de una rama de ``k`` fases desde sus secuencias (Kersting, cap. 4): propia (2·Z1 + Z0)/3 y mutua
    (Z0 − Z1)/3. Con ``r1``/``x1``, OpenDSS toma Z1 como la impedancia de una línea de una fase y deja fuera la vuelta por
    tierra (082:RF-23, medido: 1,57 veces menos caída)."""
    zs, zm = (2.0 * z1 + z0) / 3.0, (z0 - z1) / 3.0
    filas = [[zs if i == j else zm for j in range(i + 1)] for i in range(k)]
    return (' | '.join(' '.join(_num(z.real) for z in f) for f in filas),
            ' | '.join(' '.join(_num(z.imag) for z in f) for f in filas))


class _CircuitoDss:
    """La red del gemelo en OpenDSS, armada una vez; cada demanda solo cambia sus cargas (082:RF-99, RF-100).

    Es la misma red que ve power-grid-model (``_pi_de_aristas``), con una diferencia: cada rama lleva solo sus fases
    (``DatosFases.ramas``), así una rama de una o dos fases y su barra no tienen las fases que no existen. Lo que va a
    tierra en una barra trifásica entra como una estrella con la admitancia de secuencia cero y un triángulo con el resto
    de la de secuencia positiva (Y1 = Y0 + Ytriángulo, Y0 = Y0), la misma secuencia que el ``shunt`` de power-grid-model;
    en una barra de una o dos fases, cada fase lleva el tercio de la de secuencia positiva, lo que le toca a una fase.
    """

    def __init__(self, sis: SistemaMallado, datos: DatosFases, con_carga: np.ndarray, exponente: float,
                 consigna: np.ndarray | None = None, s_inicial: np.ndarray | None = None):
        from .motores_flujo import MotorNoDisponible

        if float(exponente) not in MODELO_DSS:
            raise MotorNoDisponible(f'exponente de carga {exponente}: el motor por fases admite 0, 1 o 2')
        ctx = _dss()
        self.sis, self.datos, self.exponente = sis, datos, float(exponente)
        self.avisos: list[str] = []
        n = sis.n
        a, b = sis._arista[0], sis._arista[1]
        reales, ka, kb, z_linea, z0_linea, tierra1, tierra0 = _pi_de_aristas(sis, datos)
        fases = (datos.ramas[reales] if datos.ramas is not None
                 else datos.presentes[a[reales]] & datos.presentes[b[reales]]).copy()
        sin_fase = ~fases.any(axis=1)
        if sin_fase.any():
            fases[sin_fase] = True
            self.avisos.append(f'{int(sin_fase.sum()) // 2 or 1} ramas sin fases comunes entre sus barras: van trifásicas')
        vivo = sis.alimentado
        vivas = np.flatnonzero(vivo[ka] & vivo[kb])
        conectadas = np.zeros((n, 3), dtype=bool)
        conectadas[sis.fijas] = True
        np.logical_or.at(conectadas, ka[vivas], fases[vivas])
        np.logical_or.at(conectadas, kb[vivas], fases[vivas])
        self.conectadas = conectadas
        self.n_conectadas = np.maximum(conectadas.sum(axis=1, keepdims=True), 1)
        # Una carga en una fase que ninguna rama lleva a su barra se reparte entre las que sí llegan, y se dice.
        huerfanas = (con_carga & ~conectadas).any(axis=1) & vivo
        if huerfanas.any():
            self.avisos.append(f'{int(huerfanas.sum())} barras con carga en una fase que no les llega: va a sus otras fases')
        con_carga = conectadas & (con_carga | huerfanas[:, None]) & vivo[:, None]
        kv_fase = KV_DSS / math.sqrt(3.0)
        vs = sis.consigna.copy()
        if consigna is not None:
            for i, u in zip(sis._fuentes_orig, consigna, strict=True):
                vs[sis.indice[i]] = float(u)
        fijas = [int(k) for k in sis.fijas]
        zf = _num(Z_FUENTE_DSS)
        orden = ['clear', f'new circuit.csg bus1=n{fijas[0]}.1.2.3 basekv={KV_DSS} pu={_num(vs[fijas[0]].real)} angle=0 '
                          f'phases=3 r1={zf} x1={zf} r0={zf} x0={zf}']
        self.fuentes = [('vsource.source', fijas[0])]
        for i, k in enumerate(fijas[1:]):
            orden.append(f'new vsource.f{i} bus1=n{k}.1.2.3 basekv={KV_DSS} pu={_num(vs[k].real)} angle=0 phases=3 '
                         f'r1={zf} x1={zf} r0={zf} x0={zf}')
            self.fuentes.append((f'vsource.f{i}', k))
        self.lineas = vivas
        self.fases_linea = fases[vivas].sum(axis=1)
        self.letras_linea = [np.flatnonzero(f) for f in fases[vivas]]
        for j in vivas.tolist():
            nodos = '.'.join(str(f + 1) for f in np.flatnonzero(fases[j]))
            k = int(fases[j].sum())
            z1 = complex(max(z_linea[j].real, 1e-9), z_linea[j].imag)
            z0 = complex(max(z0_linea[j].real, 1e-9), z0_linea[j].imag)
            rm, xm = _matriz_de_fases(z1, z0, k)
            cm = ' | '.join(' '.join('0' for _ in range(i + 1)) for i in range(k))
            orden.append(f'new line.l{j} bus1=n{ka[j]}.{nodos} bus2=n{kb[j]}.{nodos} phases={k} length=1 units=none '
                         f'rmatrix=[{rm}] xmatrix=[{xm}] cmatrix=[{cm}]')
        modelo = MODELO_DSS[self.exponente]
        self.cargas = np.argwhere(con_carga)                  # (barra unida, fase), en el orden de las cargas
        s0 = self._efectiva(s_inicial) if s_inicial is not None else np.zeros((n, 3), dtype=complex)
        for k, f in self.cargas.tolist():
            orden.append(f'new load.c{k}_{f} bus1=n{k}.{f + 1} phases=1 kv={_num(kv_fase)} model={modelo} '
                         f'kw={_num(s0[k, f].real * 1000.0)} kvar={_num(s0[k, f].imag * 1000.0)} '
                         f'vminpu={VMIN_CARGA_PU} vmaxpu=2')
        # Lo que va a tierra, como cargas de impedancia constante: y = g + jb consume (g − jb)·|V|² a la tensión nominal.
        for k in np.flatnonzero(vivo & ((np.abs(tierra1) > 1e-12) | (np.abs(tierra0) > 1e-12))).tolist():
            if conectadas[k].all():
                for nombre, y, conn in ((f't{k}d', tierra1[k] - tierra0[k], 'delta'), (f't{k}y', tierra0[k], 'wye')):
                    if abs(y) > 1e-12:
                        orden.append(f'new load.{nombre} bus1=n{k}.1.2.3 phases=3 conn={conn} kv={KV_DSS} model=2 '
                                     f'kw={_num(y.real * 1000.0)} kvar={_num(-y.imag * 1000.0)} vminpu=0 vmaxpu=10')
            else:
                y = tierra1[k] / 3.0
                for f in np.flatnonzero(conectadas[k]).tolist():
                    orden.append(f'new load.t{k}_{f} bus1=n{k}.{f + 1} phases=1 kv={_num(kv_fase)} model=2 '
                                 f'kw={_num(y.real * 1000.0)} kvar={_num(-y.imag * 1000.0)} vminpu=0 vmaxpu=10')
        orden += [f'set voltagebases=[{KV_DSS}]', 'calcvoltagebases']
        try:
            ctx.Text.Commands(orden)
        except Exception as exc:  # noqa: BLE001 - un circuito que OpenDSS no acepta: se dice y decide el otro motor
            raise MotorNoDisponible(f'OpenDSS no acepta el circuito: {exc}') from exc
        self.ctx, self.circuito = ctx, ctx.ActiveCircuit
        nombres = [x.split('.') for x in self.circuito.AllNodeNames]
        self.nodo_barra = np.array([int(x[0][1:]) for x in nombres], dtype=np.int64)
        self.nodo_fase = np.array([int(x[1]) - 1 for x in nombres], dtype=np.int64)
        self.base_v = KV_DSS * 1000.0 / math.sqrt(3.0)

    def _efectiva(self, s: np.ndarray) -> np.ndarray:
        """La demanda de cada fase que llega a su barra: la de una fase que no llega, repartida entre las que sí."""
        s = np.asarray(s, dtype=complex)
        resto = np.where(self.conectadas, 0.0, s).sum(axis=1, keepdims=True) / self.n_conectadas
        return np.where(self.conectadas, s + resto, 0.0)

    def resolver(self, s: np.ndarray | None, iteraciones: int, tolerancia: float) -> Solucion:
        """El flujo con la demanda ``s`` (barras unidas × 3, p.u.); ``None``: la del circuito armado."""
        from .motores_flujo import sin_converger

        c, sis, datos = self.circuito, self.sis, self.datos
        total = None
        if s is not None:
            se = self._efectiva(s)
            cargas = c.Loads
            for i, (k, f) in enumerate(self.cargas.tolist(), start=1):
                cargas.idx = i
                cargas.kW = float(se[k, f].real * 1000.0)
                cargas.kvar = float(se[k, f].imag * 1000.0)
            total = np.asarray(s).sum(axis=1)
        self.ctx.Text.Commands([f'set maxiterations={int(iteraciones)}', f'set tolerance={_num(tolerancia)}',
                                'solve mode=snap'])
        if total is None:
            total = np.zeros(sis.n, dtype=complex)
        if not c.Solution.Converged:
            sol = sin_converger(sis, total, iteraciones)
            sol.motor = 'dss'
            return sol
        voltios = np.asarray(c.AllBusVolts, dtype=float).reshape(-1, 2)
        vu = np.full((sis.n, 3), complex('nan'))
        vu[self.nodo_barra, self.nodo_fase] = (voltios[:, 0] + 1j * voltios[:, 1]) / self.base_v
        if not np.all(np.isfinite(vu[self.nodo_barra, self.nodo_fase])):
            sol = sin_converger(sis, total, iteraciones)
            sol.motor = 'dss'
            return sol
        vu[~sis.alimentado] = 0.0
        idx = sis.indice
        v_fases, theta_fases = np.abs(vu)[idx], np.angle(vu)[idx]
        validas = datos.presentes & np.isfinite(v_fases)
        v = np.where(validas, v_fases, np.inf).min(axis=1)
        v = np.where(np.isfinite(v), v, 0.0)
        # El ángulo de la barra es el de su fase A; sin ella, el de su primera fase llevado a la A (B va a −120°).
        primera = np.argmax(validas, axis=1)
        filas = np.arange(len(idx))
        theta = np.where(validas.any(axis=1), theta_fases[filas, primera] + primera * 2.0 * math.pi / 3.0, 0.0)
        theta = np.angle(np.exp(1j * theta))
        reales = _pi_de_aristas(sis, datos)[0]
        lineas = c.Lines
        elemento = c.ActiveCktElement
        k = 0
        # 117:RF-27: la corriente de cada fase de la línea en su fase de la red (0 en la que la rama no tiene).
        corrientes = np.zeros((len(self.lineas), 3))
        if lineas.First:
            while True:
                i = np.asarray(elemento.Currents, dtype=float)
                m = int(self.fases_linea[k])
                corrientes[k, self.letras_linea[k]] = np.hypot(i[0:2 * m:2], i[1:2 * m:2])
                k += 1
                if not lineas.Next:
                    break
        i_ramas_fases = np.full((len(sis._arista[0]), 3), np.nan)
        i_ramas_fases[reales[self.lineas]] = 2.0 * corrientes / I_BASE_A
        i_ramas_fases = _corrientes_con_toma(sis, datos, v_fases, theta_fases, i_ramas_fases)
        i_ramas = np.max(i_ramas_fases, axis=1)
        por_barra: dict[int, complex] = {}
        for nombre, barra in self.fuentes:
            c.SetActiveElement(nombre)
            p = np.asarray(elemento.Powers, dtype=float)[:6]
            por_barra[barra] = por_barra.get(barra, 0j) - complex(p[0::2].sum(), p[1::2].sum()) / 1000.0
        s_fuentes = np.array([por_barra.get(int(idx[i]), 0j) for i in sis._fuentes_orig])
        p_carga = 0.0
        if len(self.cargas):
            cargas = c.Loads
            for i in range(1, len(self.cargas) + 1):
                cargas.idx = i
                p_carga += float(np.asarray(elemento.Powers, dtype=float)[0])
        perdidas = float(sum(x.real for x in por_barra.values()) - p_carga / 1000.0)
        return Solucion(v, theta, int(c.Solution.Iterations), True, perdidas, s_fuentes, v_fases=v_fases,
                        i_ramas=i_ramas, theta_fases=theta_fases, avisos=list(self.avisos), motor='dss',
                        i_ramas_fases=i_ramas_fases)


def dss_fases(sis: SistemaMallado, s_fases: np.ndarray, datos: DatosFases, *, exponente: float = 0.0,
              iteraciones: int = 100, tolerancia: float = 1e-10, consigna: np.ndarray | None = None) -> Solucion:
    """El flujo desequilibrado de OpenDSS con la demanda de cada fase y las ramas de una y dos fases (082:RF-99).

    Recibe lo mismo que :func:`pgm_fases` y da la misma ``Solucion``: ``v`` con la peor de las fases que tiene cada barra,
    ``v_fases`` (``nan`` en una fase que la barra no tiene, que en OpenDSS no existe) e ``i_ramas`` con la corriente de la
    fase más cargada de cada arista. Es la ventaja frente a power-grid-model (issue 1691): una rama de una o dos fases
    lleva solo sus fases, y lo que va a tierra en su barra no carga fases que no hay.
    """
    s = _en_barras_unidas(sis, s_fases)
    circuito = _CircuitoDss(sis, datos, np.abs(s) > 0, exponente, consigna=consigna, s_inicial=s)
    return circuito.resolver(None, iteraciones, tolerancia)


def dss_fases_lote(sis: SistemaMallado, escenarios: Sequence[np.ndarray], datos: DatosFases, *,
                   exponente: float = 0.0, iteraciones: int = 100, tolerancia: float = 1e-10) -> list[Solucion]:
    """Muchas demandas sobre la misma red con OpenDSS (082:RF-100): el circuito se arma una vez con las cargas de todos
    los escenarios y cada uno solo cambia sus potencias, como ``pgm_fases_lote`` con ``update_data``."""
    if not len(escenarios):
        return []
    s = np.stack([_en_barras_unidas(sis, e) for e in escenarios])
    circuito = _CircuitoDss(sis, datos, (np.abs(s) > 0).any(axis=0), exponente, s_inicial=s[0])
    return [circuito.resolver(e, iteraciones, tolerancia) for e in s]


# --------------------------------------------------------------------------- 082:RF-101 a RF-103: qué motor resuelve
#: Los motores del flujo por fases. ``auto``: power-grid-model y, si no está o no converge, OpenDSS.
MOTORES_FASES = ('pgm', 'dss', 'auto')
#: El de por defecto no cambia mientras la medición en una red real no diga que OpenDSS es igual o más preciso
#: (082:RF-104, ``tools/comparar_motores_fases.py``).
MOTOR_POR_DEFECTO = 'pgm'
NOMBRE_MOTOR = {'pgm': 'power-grid-model', 'dss': 'OpenDSS', 'zbus': 'Z-bus equilibrado'}


def motor_por_fases(pedido: str | None = None) -> str:
    """El motor por fases pedido (082:RF-101): el del pedido (el perfil, ``escalera.motor_oraculo``), el de
    ``CSG_MOTOR_FLUJO`` si nombra uno por fases (un motor equilibrado como ``newton`` es de ``resolver_con`` y aquí no
    cuenta) o el de por defecto. Uno desconocido en el pedido es un error, no un cambio callado."""
    from .motores_flujo import VARIABLE_MOTOR

    p = str(pedido or '').strip().lower()
    if p:
        if p not in MOTORES_FASES:
            raise ValueError(f'motor por fases desconocido: {p}; use {", ".join(MOTORES_FASES)}')
        return p
    variable = str(os.environ.get(VARIABLE_MOTOR) or '').strip().lower()
    return variable if variable in MOTORES_FASES else MOTOR_POR_DEFECTO


def _orden(pedido: str) -> tuple[str, str]:
    return ('dss', 'pgm') if pedido == 'dss' else ('pgm', 'dss')


def _equilibrado(sis: SistemaMallado, s: np.ndarray, avisos: list[str], **kw) -> Solucion:
    sol = sis.resolver(s, **kw)
    sol.motor = 'zbus'
    sol.avisos = avisos + ['sin motor por fases: flujo equilibrado, una aproximación']
    return sol


def resolver_red(sis: SistemaMallado, s: np.ndarray, *, exponente: float = 0.0,
                 s_patron: np.ndarray | None = None, consigna: np.ndarray | None = None,
                 motor: str | None = None) -> Solucion:
    """El único punto donde el gemelo elige su flujo (082:RF-21, F4; RF-101): por fases si la red trae fases, con el motor
    de :func:`motor_por_fases`; si no, el Z-bus. La solución dice qué motor la calculó (082:RF-102).

    Sin el motor pedido, el otro por fases; sin ninguno, o con una carga que no admiten, el Z-bus equilibrado, y cada
    cambio se dice en ``avisos`` (082:RF-103).
    """
    pedido = motor_por_fases(motor)
    datos = getattr(sis, 'fases', None)
    if datos is None:
        sol = sis.resolver(s, exponente=exponente, consigna=consigna)
        sol.motor = 'zbus'
        return sol
    from .motores_flujo import MotorNoDisponible

    s_fases = datos.por_fase(s, s_patron)
    avisos: list[str] = []
    sin_converger = None
    for nombre in _orden(pedido):
        funcion = pgm_fases if nombre == 'pgm' else dss_fases
        try:
            sol = funcion(sis, s_fases, datos, exponente=exponente, consigna=consigna)
        except MotorNoDisponible as exc:
            avisos.append(f'sin {NOMBRE_MOTOR[nombre]} ({exc})')
            continue
        sol.motor = nombre
        if not sol.convergio and pedido == 'auto' and nombre == 'pgm':
            avisos.append('power-grid-model no converge')
            sin_converger = sol
            continue
        if avisos:
            avisos[-1] += f': decide {NOMBRE_MOTOR[nombre]}'
        sol.avisos = avisos + list(sol.avisos)
        return sol
    if sin_converger is not None:
        sin_converger.avisos = avisos
        return sin_converger
    return _equilibrado(sis, s, avisos, exponente=exponente, consigna=consigna)


def resolver_red_lote(sis: SistemaMallado, demandas: Sequence[np.ndarray], *, exponente: float = 0.0,
                      patrones: Sequence[np.ndarray | None] | None = None, hilos: int = -1,
                      motor: str | None = None) -> list[Solucion]:
    """:func:`resolver_red` de muchas demandas sobre la misma red: por fases, en un lote (082:RF-25, RF-100) del motor de
    :func:`motor_por_fases`; si no, una a una con el Z-bus."""
    pedido = motor_por_fases(motor)
    patrones = list(patrones) if patrones is not None else [None] * len(demandas)
    datos = getattr(sis, 'fases', None)
    if datos is None:
        out = [sis.resolver(s, exponente=exponente) for s in demandas]
        for sol in out:
            sol.motor = 'zbus'
        return out
    from .motores_flujo import MotorNoDisponible

    escenarios = [datos.por_fase(s, p) for s, p in zip(demandas, patrones, strict=True)]
    avisos: list[str] = []
    for nombre in _orden(pedido):
        try:
            if nombre == 'pgm':
                sols = pgm_fases_lote(sis, escenarios, datos, exponente=exponente, hilos=hilos)
            else:
                sols = dss_fases_lote(sis, escenarios, datos, exponente=exponente)
        except MotorNoDisponible as exc:
            avisos.append(f'sin {NOMBRE_MOTOR[nombre]} ({exc})')
            continue
        if avisos:
            avisos[-1] += f': decide {NOMBRE_MOTOR[nombre]}'
        for sol in sols:
            sol.motor = nombre
            sol.avisos = avisos + list(sol.avisos)
        if pedido == 'auto' and nombre == 'pgm':
            fallidos = [k for k, sol in enumerate(sols) if not sol.convergio]
            if fallidos:
                try:
                    otras = dss_fases_lote(sis, [escenarios[k] for k in fallidos], datos, exponente=exponente)
                except MotorNoDisponible:
                    otras = []
                for k, sol in zip(fallidos, otras):
                    sol.avisos = ['power-grid-model no converge: decide OpenDSS'] + list(sol.avisos)
                    sols[k] = sol
        return sols
    return [_equilibrado(sis, s, list(avisos), exponente=exponente) for s in demandas]

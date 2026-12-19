"""Flujo de carga físico por matriz de admitancias, con lazos (spec 024, RF-64 a RF-66).

Es la física sobre la que la PINN aprende su corrección y con la que los algoritmos
evolutivos evalúan cada obra candidata. El barrido radial que la precedía recorría un árbol
desde cada fuente y descartaba las ramas que cierran un lazo: en IN191–TA295 (2470 barras,
3 lazos) se apartaba 0,019 p.u. de DIgSILENT y llevaba a elegir un modelo de carga que no
es el suyo; con la matriz de admitancias el error es 0,0032 p.u. con potencia constante
(2026-10-24).

Método de la matriz de impedancias implícita (Z-bus): las fuentes fijan su tensión y el
resto de barras resuelve ``Y_LL·V_L = I_L(V) − Y_LS·V_S`` por punto fijo, con la
factorización LU de ``Y_LL`` hecha una sola vez. Los acopladores (impedancia nula) unen sus
dos barras en una antes de factorizar: con su admitancia de 10⁶ p.u. la matriz quedaba mal
condicionada.

Las relaciones de un transformador (045:RF-4) entran en la matriz: una barra de 10 kV con un
transformador de 10,5 kV o una toma fuera de la neutra no están a la relación 1. Un banco consume
S·|V|², impedancia constante, sea cual sea el modelo de las cargas.

115:RF-7: el motor calcula como el TechRef de PowerFactory 2024 lo que antes simplificaba. Las
funciones de la última sección pasan los atributos de DIgSILENT a la red: la línea en π con media Y
en cada extremo, el transformador con xsc = √(zsc² − rsc²) y su rama magnetizante, las cargas con su
modelo de tensión y su escalado (ElmLod, ElmLodlv, ElmLodlvp y ElmLodmv: se suman o se dice por qué
no), los bancos referidos a su ``ushnm`` y la carga de las ramas como el máximo de sus dos extremos.
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from ...dominio.util import raiz_union

#: Por debajo de esta impedancia (p.u.) una rama es un acoplador y une sus dos barras.
Z_ACOPLADOR = 1e-5
#: 115:RF-7 (d): las clases de carga que el motor suma. Cualquier otra vuelve en ``no_representadas``.
CLASES_DE_CARGA = ('ElmLod', 'ElmLodlv', 'ElmLodlvp', 'ElmLodmv')
#: Tecnologías de una y dos fases: DIgSILENT las ignora en el flujo equilibrado (GeneralLoad §2.5 p.4).
_UNA_O_DOS_FASES = re.compile(r'^\s*[12]\s*PH', re.IGNORECASE)


@dataclass(frozen=True)
class ModeloCarga:
    """115:RF-7 (c): la demanda como suma de términos ``s·(|V|/u0)^e`` en cada barra original.

    Es el polinomio de DIgSILENT (GeneralLoad ec. 1 y 2, p.3): cada término de P lleva su potencia en
    la parte real de ``s`` y cada uno de Q en la imaginaria, con su propio exponente; un único
    exponente común para P y Q, como hacía el motor, no reproduce un tipo con aP ≠ aQ. En p.u.
    """
    nodo: np.ndarray
    s: np.ndarray
    exponente: np.ndarray
    u0: np.ndarray

    @property
    def constante(self) -> bool:
        """Todo a potencia constante: lo que admiten los motores externos."""
        return not np.any(self.exponente != 0)


@dataclass
class Solucion:
    v: np.ndarray            # magnitud por barra original (0 sin fuente)
    theta: np.ndarray        # ángulo en radianes
    iteraciones: int
    convergio: bool
    perdidas_pu: float       # potencia activa perdida en las ramas, por unidad
    s_fuentes: np.ndarray    # potencia compleja que entrega cada fuente (p.u.), en orden de barra
    # 082:RF-22: con el flujo por fases (``flujo_fases``), la tensión de cada fase (barras × 3) y la corriente de la fase
    # más cargada de cada arista (p.u. de la corriente de fase base); ``v`` es entonces la mínima de las fases presentes.
    v_fases: np.ndarray | None = None
    i_ramas: np.ndarray | None = None
    avisos: list[str] = field(default_factory=list)
    # 082:RF-69: el ángulo de cada fase (barras × 3, radianes), para la base de la PINN por fases (``csg3f``).
    theta_fases: np.ndarray | None = None
    # 082:RF-102: el motor que la calculó (``pgm``, ``dss`` o ``zbus``); ``None``, el Z-bus de ``SistemaMallado``.
    motor: str | None = None
    # 117:RF-27: la corriente de cada fase de cada arista (aristas × 3, la misma base que ``i_ramas``); ``i_ramas`` es su
    # máximo. Los agentes veían solo la fase peor, y la carga de las otras dos de un tramo bifásico no se sabía.
    i_ramas_fases: np.ndarray | None = None


class SistemaMallado:
    """La red reducida y factorizada, lista para resolver muchas demandas distintas.

    ``aristas`` trae cada rama en los dos sentidos (como ``oraculo.Muestra``); ``z`` es su
    impedancia por unidad. Las barras sin camino a una fuente quedan a 0 p.u. ``ru`` y ``rw`` son la
    relación de cada arista en su origen y en su destino (1 sin transformador) y ``s_shunt`` lo que
    consume cada banco a 1 p.u. ``y_extremo`` es la admitancia en paralelo de la rama en el origen de
    cada arista (115:RF-7): la mitad de la Y de una línea, o la de su lado de un transformador en π.

    ``fases`` (082:RF-21) son los ``flujo_fases.DatosFases`` de la red si el grafo trae fases: con ellos
    ``flujo_fases.resolver_red`` la resuelve desequilibrada.
    """

    fases: Any = None

    def __init__(self, aristas: np.ndarray, z: np.ndarray, fuente: np.ndarray,
                 consigna: np.ndarray, alimentado: np.ndarray, ru: np.ndarray | None = None,
                 rw: np.ndarray | None = None, s_shunt: np.ndarray | None = None,
                 y_extremo: np.ndarray | None = None):
        import scipy.sparse as sp

        n = len(fuente)
        a, b = (np.asarray(aristas[0], dtype=np.int64), np.asarray(aristas[1], dtype=np.int64))
        z = np.asarray(z, dtype=complex)
        padre = np.arange(n)

        def raiz(i: int) -> int:
            return raiz_union(padre, i)

        acoplador = np.abs(z) < Z_ACOPLADOR
        for k in np.flatnonzero(acoplador):
            ra, rb = raiz(int(a[k])), raiz(int(b[k]))
            if ra != rb:
                padre[max(ra, rb)] = min(ra, rb)
        rep = np.array([raiz(i) for i in range(n)], dtype=np.int64)
        _, self.indice = np.unique(rep, return_inverse=True)
        self.n = int(self.indice.max()) + 1 if n else 0
        ramas = ~acoplador
        ka, kb = self.indice[a[ramas]], self.indice[b[ramas]]
        y = 1.0 / z[ramas]
        origen = np.ones(len(z)) if ru is None else np.asarray(ru, dtype=float)
        destino = np.ones(len(z)) if rw is None else np.asarray(rw, dtype=float)
        ro, rd = origen[ramas], destino[ramas]
        # Cada rama llega en los dos sentidos: (a,a) += y/ro² y (a,b) −= y/(ro·rd) por sentido.
        self.y = sp.coo_matrix((np.concatenate([y / ro ** 2, -y / (ro * rd)]),
                                (np.concatenate([ka, ka]), np.concatenate([ka, kb]))),
                               shape=(self.n, self.n)).tocsr()
        # 115:RF-7 (a, b): la admitancia en paralelo de la rama, en su extremo y detrás de su relación como la serie
        # (OverheadLineModels ec. 6 y 7, p.5: ½·[Y] en cada extremo). Sin ella, un cable de MT en vacío no subía la
        # tensión y la Q de cabecera no llevaba la carga capacitiva de la red.
        self.y_paralelo = np.zeros(self.n, dtype=complex)
        y_ext = np.zeros(len(z), dtype=complex) if y_extremo is None else np.asarray(y_extremo, dtype=complex)
        if y_extremo is not None:
            np.add.at(self.y_paralelo, self.indice[a], y_ext / origen ** 2)
            self.y = (self.y + sp.diags(self.y_paralelo)).tocsr()
        # Lo necesario para la corriente en cada extremo (115:RF-7 f), en las barras originales.
        self._arista = (a, b, z, origen, destino, y_ext, acoplador)
        self.s_shunt = np.zeros(self.n, dtype=complex)
        if s_shunt is not None:
            np.add.at(self.s_shunt, self.indice, np.asarray(s_shunt, dtype=complex))
        self.fuente = np.zeros(self.n, dtype=bool)
        np.logical_or.at(self.fuente, self.indice, np.asarray(fuente, dtype=bool))
        self.alimentado = np.zeros(self.n, dtype=bool)
        np.logical_or.at(self.alimentado, self.indice, np.asarray(alimentado, dtype=bool))
        self.consigna = np.ones(self.n)
        self._fuentes_orig = np.flatnonzero(fuente)
        for i in self._fuentes_orig:
            self.consigna[self.indice[i]] = float(consigna[i])
        self.libres = np.flatnonzero(self.alimentado & ~self.fuente)
        self.fijas = np.flatnonzero(self.fuente)
        self.y_ls = self.y[self.libres][:, self.fijas]
        self._lu = self._factorizar()

    def _factorizar(self) -> Any:
        """La LU de la Y reducida de las barras libres, o ``None`` si no hay ninguna."""
        import scipy.sparse.linalg as spl

        return spl.splu(self.y[self.libres][:, self.libres].tocsc()) if len(self.libres) else None

    def __getstate__(self) -> dict[str, Any]:
        """041:RF-12: sin la LU, que es un objeto de SuperLU y no viaja a otro proceso. Ica, 2026-12-18: los repartos de 27
        alimentadores no pudieron ir en paralelo por ella y tardaron 96 minutos en serie."""
        return {k: v for k, v in self.__dict__.items() if k != '_lu'}

    def __setstate__(self, estado: dict[str, Any]) -> None:
        self.__dict__.update(estado)
        self._lu = self._factorizar()

    def demanda(self, vm: np.ndarray, s: np.ndarray, exponente: float = 0.0,
                carga: ModeloCarga | None = None) -> tuple[np.ndarray, np.ndarray]:
        """Lo que consumen las cargas de cada barra unida con la tensión ``vm`` y su derivada con |V|.

        ``s`` consume S0·|V|^exponente; ``carga`` añade sus términos con su exponente y su u0 (115:RF-7 c).
        """
        base = np.where(vm > 0, vm, 1.0)
        sd = s * vm ** exponente
        dsd = exponente * s * base ** (exponente - 1)
        if carga is not None and len(carga.s):
            k = self.indice[carga.nodo]
            r = vm[k] / carga.u0
            np.add.at(sd, k, carga.s * r ** carga.exponente)
            rb = np.where(r > 0, r, 1.0)
            np.add.at(dsd, k, carga.s * carga.exponente * rb ** (carga.exponente - 1) / carga.u0)
        return sd, dsd

    def resolver(self, s_carga: np.ndarray, *, exponente: float = 0.0, consigna: np.ndarray | None = None,
                 iteraciones: int = 200, tolerancia: float = 1e-10, carga: ModeloCarga | None = None) -> Solucion:
        """Tensiones con la demanda ``s_carga`` por barra original (p.u., positiva consume).

        La carga consume S0·|V|^exponente; ``carga`` añade las de modelo propio, con P y Q por separado
        (115:RF-7 c). ``consigna`` cambia la tensión de las fuentes (una por fuente, en orden de barra)
        sin volver a factorizar.
        """
        s = np.zeros(self.n, dtype=complex)
        np.add.at(s, self.indice, np.asarray(s_carga, dtype=complex))
        vs = self.consigna.copy()
        if consigna is not None:
            for i, u in zip(self._fuentes_orig, consigna, strict=True):
                vs[self.indice[i]] = float(u)
        v = np.where(self.alimentado, 1.0, 0.0).astype(complex)
        v[self.fijas] = vs[self.fijas]
        convergio, it = True, 0
        if self._lu is not None:
            libres = self.libres
            empuje = self.y_ls @ v[self.fijas]
            convergio = False
            for it in range(1, iteraciones + 1):
                vl = v[libres]
                sd = self.demanda(np.abs(v), s, exponente, carga)[0][libres]
                corriente = -np.conj((sd + self.s_shunt[libres] * np.abs(vl) ** 2) / vl)
                nuevo = self._lu.solve(corriente - empuje)
                if not np.all(np.isfinite(nuevo)):
                    break
                cambio = float(np.max(np.abs(nuevo - vl)))
                v[libres] = nuevo
                if cambio < tolerancia:
                    convergio = True
                    break
                if cambio > 10.0:       # diverge: demanda que la red no puede llevar
                    break
            if not convergio:
                # 045:RF-14: el punto fijo oscila en una red muy cargada aunque tenga solución. Red 9f53b98… del búfer
                # (2026-11-11): DIgSILENT da 0,54 p.u. en su barra más baja y el punto fijo no bajaba de 0,01 de cambio
                # con 2 000 iteraciones; sin solución, la física daba 0 p.u. y la PINN aprendía de ceros (mae 0,354).
                v_newton = self._newton(s, v, exponente, tolerancia, carga=carga)
                if v_newton is not None:
                    v, convergio = v_newton, True
        inyeccion = v * np.conj(self.y @ v)
        # Lo que entra a la red por todas las barras es lo que se pierde en sus ramas, también en la conductancia de las
        # líneas y en el hierro de los transformadores (115:RF-7 a, b), que están en la matriz.
        perdidas = float(np.sum(inyeccion.real)) if convergio else float('nan')
        sd = self.demanda(np.abs(v), s, exponente, carga)[0]
        s_fuentes = np.array([inyeccion[self.indice[i]] + sd[self.indice[i]]
                              + self.s_shunt[self.indice[i]] * abs(v[self.indice[i]]) ** 2
                              for i in self._fuentes_orig])
        return Solucion(np.abs(v)[self.indice], np.angle(v)[self.indice], it, convergio,
                        perdidas, s_fuentes)

    def corrientes(self, sol: Solucion) -> np.ndarray:
        """115:RF-7 (f): |I| en el origen de cada arista, en p.u. de la barra de salida; ``nan`` en los acopladores.

        Es la corriente que entra en la rama por ese extremo, con su parte en paralelo: en una línea larga o en un
        transformador con su rama magnetizante las dos no son iguales, y DIgSILENT carga la rama con la mayor.
        """
        a, b, z, ro, rd, y_ext, acoplador = self._arista
        vc = sol.v * np.exp(1j * sol.theta)
        zz = np.where(acoplador, 1.0, z)
        i = (vc[a] / ro - vc[b] / rd) / (zz * ro) + y_ext * vc[a] / ro ** 2
        return np.where(acoplador, np.nan, np.abs(i))

    def carga_de_ramas(self, sol: Solucion, inom: np.ndarray, *, a_fase: np.ndarray | None = None) -> np.ndarray:
        """115:RF-7 (f): carga (%) de cada arista en su extremo de origen, |I|/Inom·100; ``nan`` sin Inom.

        ``inom`` va por arista, en p.u. de la corriente base de su barra de origen. La carga de la rama es el
        máximo de sus dos aristas (``carga_por_rama``), como ``c:loading`` (OverheadLineModels ec. 41, p.19;
        2-W-Transformer_3Phase §3.5.1, p.36).

        ``a_fase`` pasa la corriente del motor a la del equipo (``a_fase_monofasico``): el motor es de secuencia
        positiva y su corriente es la de un equipo trifásico, S/(√3·U). Un monofásico que lleva la misma S tiene
        S/Ur, y con su Inom = Sr/Ur sin √3 (SinglePhase p.2) hay que comparar esa: con la de secuencia positiva su
        carga salía √3 veces menor que la de DIgSILENT (evidencia nativa del 2026-11-10, 33 monofásicos: error medio
        de 1,8 % a 13 %).
        """
        inom = np.asarray(inom, dtype=float)
        corriente = self.corrientes(sol) * (1.0 if a_fase is None else np.asarray(a_fase, dtype=float))
        with np.errstate(divide='ignore', invalid='ignore'):
            return np.where(inom > 0, 100.0 * corriente / np.where(inom > 0, inom, 1.0), np.nan)

    def _newton(self, s: np.ndarray, v0: np.ndarray, exponente: float, tolerancia: float,
                iteraciones: int = 50, carga: ModeloCarga | None = None) -> np.ndarray | None:
        """045:RF-14: Newton-Raphson en coordenadas polares sobre las barras libres; las fuentes son de tensión fija.

        Balance en cada barra libre: ``V·conj(Y·V) + demanda(|V|) + s_shunt·|V|²`` = 0 (la carga es positiva cuando consume).
        Jacobiano disperso como en MATPOWER (``dSbus_dV``) más la derivada de la carga con |V|. Parte del perfil plano,
        no del punto fijo que osciló. ``None`` si no converge.
        """
        import scipy.sparse as sp
        import scipy.sparse.linalg as spl

        libres = self.libres
        if not len(libres):
            return v0
        v = v0.copy()
        v[libres] = 1.0 + 0j
        y = self.y
        for _ in range(iteraciones):
            corriente = y @ v
            vm = np.abs(v)
            sd, dsd = self.demanda(vm, s, exponente, carga)
            balance = (v * np.conj(corriente) + sd + self.s_shunt * vm ** 2)[libres]
            if not np.all(np.isfinite(balance)):
                return None
            if float(np.max(np.abs(balance))) < max(tolerancia, 1e-9):
                return v
            vn = np.where(vm > 0, v / np.where(vm > 0, vm, 1.0), 0)
            d_v, d_i, d_vn = sp.diags(v), sp.diags(corriente), sp.diags(vn)
            ds_dvm = d_v @ np.conj(y @ d_vn) + np.conj(d_i) @ d_vn
            ds_dva = 1j * d_v @ np.conj(d_i - y @ d_v)
            carga_dvm = dsd + 2 * self.s_shunt * vm
            ds_dvm = ds_dvm + sp.diags(carga_dvm)
            a = ds_dva.tocsr()[libres][:, libres]
            m = ds_dvm.tocsr()[libres][:, libres]
            jac = sp.bmat([[a.real, m.real], [a.imag, m.imag]], format='csc')
            try:
                paso = spl.spsolve(jac, -np.concatenate([balance.real, balance.imag]))
            except (RuntimeError, ValueError):
                return None
            if not np.all(np.isfinite(paso)):
                return None
            k = len(libres)
            # Paso con búsqueda lineal hacia atrás: cerca del colapso de tensión el paso entero se pasa y oscila (red
            # 9f53b98…: el desbalance bajaba a 0,0018 y volvía a 0,01). Se acepta el primero que reduce el desbalance.
            actual = float(np.max(np.abs(balance)))
            for alfa in (1.0, 0.5, 0.25, 0.125, 0.0625):
                magnitud = vm[libres] + alfa * paso[k:]
                if np.any(magnitud <= 0):
                    continue
                prueba = v.copy()
                prueba[libres] = magnitud * np.exp(1j * (np.angle(v[libres]) + alfa * paso[:k]))
                pm = np.abs(prueba)
                nuevo = (prueba * np.conj(y @ prueba) + self.demanda(pm, s, exponente, carga)[0]
                         + self.s_shunt * pm ** 2)[libres]
                if np.all(np.isfinite(nuevo)) and float(np.max(np.abs(nuevo))) < actual:
                    v = prueba
                    break
            else:
                return None
        return None


def carga_por_rama(ramas: Iterable[str], porcentaje: np.ndarray) -> dict[str, float]:
    """115:RF-7 (f): la carga de cada rama como el máximo de sus extremos, como ``c:loading`` de DIgSILENT.

    ``ramas`` nombra la rama de cada arista (las dos de una rama llevan el mismo nombre) y ``porcentaje``
    es ``SistemaMallado.carga_de_ramas``. El motor medía un solo extremo: en un transformador con su rama
    magnetizante o en una línea con su capacidad, el otro puede llevar más corriente.
    """
    salida: dict[str, float] = {}
    for rama, valor in zip(ramas, np.asarray(porcentaje, dtype=float), strict=True):
        if np.isfinite(valor):
            salida[rama] = max(salida.get(rama, valor), float(valor))
    return salida


# ------------------------------------------------------------------ parámetros según el TechRef (115:RF-7)
def linea_pi(rline: float, xline: float, dline: float, *, bline: float | None = None, cline: float | None = None,
             gline: float | None = None, tline: float | None = None, nlnum: int = 1,
             frnom: float = 50.0) -> tuple[complex, complex]:
    """115:RF-7 (a): impedancia serie (Ω) y admitancia en paralelo total (S) de una línea en π.

    Z = (R'1 + jX'1)·l e Y = (G'1 + jB'1)·l con G'1 = B'1·tgδ1 (OverheadLineModels ec. 9, p.6); la mitad de Y va en
    cada extremo (ec. 6 y 7, p.5): por eso ``SistemaMallado`` la recibe en ``y_extremo`` partida en dos. B'1 sale de
    ``bline`` (µS/km) o, sin ella, de ``cline`` (µF/km) como ω·C'1. Las ``nlnum`` líneas en paralelo, sin acoplamiento
    (p.1), dividen Z y multiplican Y.
    """
    if bline is None:
        bline = 2.0 * math.pi * frnom * float(cline or 0.0)
    if gline is None:
        gline = float(bline) * float(tline or 0.0)
    z = complex(rline, xline) * dline / nlnum
    y = complex(gline, bline) * 1e-6 * dline * nlnum
    return z, y


def transformador_pi(strn: float, uktr: float, pcutr: float, *, curmg: float = 0.0, pfe: float = 0.0,
                     itrdr: float = 0.5, itrdl: float = 0.5, ntnum: int = 1) -> tuple[complex, complex, complex]:
    """115:RF-7 (b): el transformador de dos devanados en π exacto: ``(z_serie, y_alta, y_baja)`` en p.u. de ``strn``.

    Circuito T del TechRef (2-W-Transformer_3Phase §1.1.1, p.1-2): zsc = uktr/100, rsc = pcutr/1000/strn,
    xsc = √(zsc² − rsc²) (ec. 4 a 6), repartidas entre alta y baja con ``itrdr`` e ``itrdl`` (ec. 7 a 12), y en medio la
    rama magnetizante: zM = 1/(curmg/100), rFe = strn/(pfe/1000) y xM = 1/√(1/zM² − 1/rFe²) (ec. 13 a 15). El motor
    tomaba x = uk: contaba la resistencia dos veces en |z| y no tenía pérdidas ni Q de vacío.

    La T se pasa a π sin aproximación (eliminando el nodo del medio), para que entre en la matriz como cualquier rama:
    con y1 = 1/z_alta, y2 = 1/z_baja y D = y1 + y2 + yM, la serie es y1·y2/D y cada extremo lleva y1·yM/D e y2·yM/D.
    Las ``ntnum`` unidades en paralelo dividen la serie y multiplican lo que va a tierra.
    """
    zsc, rsc = uktr / 100.0, pcutr / 1000.0 / strn
    if rsc > zsc:
        raise ValueError(f'pcutr {pcutr} kW da rsc {rsc:.4f} p.u. mayor que zsc {zsc:.4f}: xsc = √(zsc² − rsc²) no existe')
    xsc = math.sqrt(zsc ** 2 - rsc ** 2)
    z_alta = complex(rsc * itrdr, xsc * itrdl)
    z_baja = complex(rsc * (1.0 - itrdr), xsc * (1.0 - itrdl))
    y_m = 0j
    if curmg > 0 or pfe > 0:
        g_fe = pfe / 1000.0 / strn           # 1/rFe (ec. 14)
        b2 = (curmg / 100.0) ** 2 - g_fe ** 2    # 1/xM² = 1/zM² − 1/rFe² (ec. 13 y 15)
        if b2 < 0:
            raise ValueError(f'curmg {curmg} % menor que las pérdidas en vacío pfe {pfe} kW: xM (ec. 15) no existe')
        y_m = complex(g_fe, -math.sqrt(b2))  # inductiva
    if y_m == 0:
        return (z_alta + z_baja) / ntnum, 0j, 0j
    y1, y2 = 1.0 / z_alta, 1.0 / z_baja
    d = y1 + y2 + y_m
    return d / (y1 * y2) / ntnum, y1 * y_m / d * ntnum, y2 * y_m / d * ntnum


def corriente_nominal_transformador_ka(strn: float, utrn: float, *, monofasico: bool = False, swer: bool = False,
                                       ntnum: int = 1, ratfac: float = 1.0) -> float:
    """115:RF-7 (f): corriente nominal (kA) del lado de tensión ``utrn`` (kV), con su toma neutra.

    Trifásico: Sr/(√3·Ur). Monofásico entre dos fases o fase-neutro: Sr/Ur, sin √3 (2-W-Transformer_SinglePhase §1.1,
    p.2); el motor usaba √3 y le daba una carga √3 veces menor. Monofásico de retorno por tierra (SWER): Sr/(Ur/√3),
    con Ur entre fases (§1.2, p.11). Por ``ratfac`` y las ``ntnum`` unidades (2-W-Transformer_3Phase ec. 104, p.13).
    """
    if swer:
        ir = strn / (utrn / math.sqrt(3.0))
    elif monofasico:
        ir = strn / utrn
    else:
        ir = strn / (math.sqrt(3.0) * utrn)
    return ir * ratfac * ntnum


def a_fase_monofasico(kv_barra: float, utrn: float) -> float:
    """115:RF-7 (f): cuántas veces es la corriente de un monofásico la de secuencia positiva del motor en su barra.

    El motor lleva S = √3·U_barra·I; el monofásico, S = Ur·I_fase con Ur la tensión entre sus dos bornes (SinglePhase
    §1.1, p.1). I_fase = √3·U_barra/Ur·I: √3 si va entre fases y 3 si Ur es la de fase a neutro.
    """
    return math.sqrt(3.0) * kv_barra / utrn


def corriente_nominal_linea_ka(sline: float, *, nlnum: int = 1, fline: float = 1.0,
                               imaxlim: float | None = None) -> float:
    """115:RF-7 (f): Inom de una línea sin objeto de capacidad térmica: Ir·fline con Ir = sline·nlnum (OverheadLineModels
    ec. 1, p.2), sin pasar de Imaxlim·nlnum (p.20-21)."""
    inom = sline * nlnum * fline
    return min(inom, imaxlim * nlnum) if imaxlim else inom


def banco_s_1pu(qcap: float, ushnm: float, un_barra: float, *, tandc: float = 0.0,
                tecnologia: str = "3PH-'YN'") -> complex:
    """115:RF-7 (e): lo que consume un banco (MVA, positiva consume) con su barra a 1 p.u.

    Bcap se define con la tensión nominal del banco, ``ushnm``, no con la de la barra (Shunt §1.2.2 y §1.2.3, p.9-10:
    Bcap = Qcap/Ur² en estrella y Qcap/(3·Ur²) por rama en triángulo, con Ur = ushnm; las dos dan Qcap a Ur). Con la
    barra a Un entrega Qcap·(Un/ushnm)²: un banco de 10,5 kV en una barra de 10 kV da el 91 % y no el 100 % que suponía
    el motor. Gp = Bcap·tandc (p.8) suma sus pérdidas. Los bancos de una o dos fases no tienen equivalente en el flujo
    equilibrado: se dice, no se suponen trifásicos.
    """
    if _UNA_O_DOS_FASES.match(tecnologia or ''):
        raise ValueError(f'banco {tecnologia}: de una o dos fases, sin representación en el flujo equilibrado')
    return complex(tandc, -1.0) * qcap * (un_barra / ushnm) ** 2


def _dependencia(tipo: Mapping[str, Any] | None, eje: str, considerar_tension: bool,
                 sin_tipo: tuple[tuple[float, float], ...]) -> tuple[tuple[float, float], ...] | None:
    """Los términos (coeficiente, exponente) de P o de Q (``eje``); ``None`` si el TechRef no dice cuáles.

    Sin «Considerar dependencia de la tensión» en el ComLdf, potencia constante (GeneralLoad §2.4, p.3; LVLoad p.5;
    MVLoad p.3). Tipo general: los tres términos con sus exponentes (GeneralLoad ec. 1 y 2, p.3). Tipo de BT o de MT:
    exponencial con ``eP``/``eQ`` o ZIP con aP, bP y cP = 1 − aP − bP (LVLoad ec. 3 a 6, p.5; MVLoad ec. 1 a 4, p.2-3).
    """
    if not considerar_tension:
        return ((1.0, 0.0),)
    if not tipo:
        return sin_tipo or None
    if f'e_a{eje}' in tipo:
        a, b = float(tipo.get(f'a{eje}') or 0.0), float(tipo.get(f'b{eje}') or 0.0)
        return ((a, float(tipo[f'e_a{eje}'])), (b, float(tipo.get(f'e_b{eje}') or 0.0)),
                (1.0 - a - b, float(tipo.get(f'e_c{eje}') or 0.0)))
    if f'e{eje}' in tipo:
        return ((1.0, float(tipo[f'e{eje}'])),)
    a, b = float(tipo.get(f'a{eje}') or 0.0), float(tipo.get(f'b{eje}') or 0.0)
    return ((a, 0.0), (b, 1.0), (1.0 - a - b, 2.0))


def _q_de(s: float, cos: float, capacitiva: Any) -> float:
    return (-1.0 if capacitiva else 1.0) * s * math.sqrt(max(0.0, 1.0 - cos ** 2))


def _carga_general(c: Mapping[str, Any], scalelf: float) -> tuple[float, float]:
    """ElmLod: P0 = plini·scale0·scalelf·scalezone y Q0 igual con qlini (GeneralLoad ec. 4, p.8), en MW y Mvar."""
    escala = float(c.get('scale0', 1.0)) * scalelf * float(c.get('scalezone', 1.0))
    return float(c.get('plini') or 0.0) * escala, float(c.get('qlini') or 0.0) * escala


def _carga_bt(c: Mapping[str, Any], scalelf: float, comando_bt: Mapping[str, float] | None) -> tuple[float, float] | str:
    """ElmLodlv y ElmLodlvp: parte fija más la variable (LVLoad §2.9.2 y §2.9.3, p.12-15), en MW y Mvar; o el motivo.

    Con tipo: Sav = Smax·UtilFactor·ginf·NrCust (ec. 15), Pfix = slini·coslini·scale0 (ec. 16 y 17) y
    P = (Sav·cosφ + Pfix)·zonescale·scLoadFac + pnight (ec. 20 y 21). Sin tipo, con los datos de BT del ComLdf:
    Sav = Svar·UtilFactor (ec. 22), Pfix = (slini·coslini + Sfix·cosfix)·scale0 (ec. 23 y 24), ec. 26 y 27.
    Las unidades del elemento son kW y kVA.
    """
    modo = int(c.get('iopt_inp') or 0)
    cos = float(c.get('coslini') or 1.0)
    if modo == 3:
        return 'modo E,cos(phi): la potencia sale de un perfil de consumo que el motor no tiene (LVLoad §2.9.4, p.15)'
    if modo == 1:
        slini = float(c.get('plini') or 0.0) / cos
    elif modo == 2:
        if _UNA_O_DOS_FASES.match(str(c.get('tecnologia') or '')):
            return 'modo U,I,cos(phi) de una o dos fases: el TechRef no da su S'
        slini = math.sqrt(3.0) * float(c.get('ulini') or 0.0) * float(c.get('ilini') or 0.0)
    else:
        slini = float(c.get('slini') or 0.0)
    escala = float(c.get('scale0', 1.0))
    p_fija, q_fija = slini * cos * escala, _q_de(slini, cos, c.get('pf_recap')) * escala
    clientes = float(c.get('NrCust') or 0.0)
    tipo = c.get('tipo')
    if tipo:
        if clientes and 'UtilFactor' not in c:
            return 'con clientes y sin UtilFactor: falta la parte variable (LVLoad ec. 15, p.12)'
        s_media = float(tipo.get('Smax') or 0.0) * float(c.get('UtilFactor') or 0.0) * float(tipo.get('ginf') or 0.0) * clientes
        cos_v = float(tipo.get('cosphi') or 1.0)
    else:
        if comando_bt is None:
            return 'sin tipo: su carga depende de los datos de BT del ComLdf, que no se dieron (LVLoad §2.9.3, p.14)'
        s_media = float(comando_bt.get('Svar') or 0.0) * float(c.get('UtilFactor') or 0.0)
        cos_v = float(comando_bt.get('cosvar') or 1.0)
        s_fija, cos_f = float(comando_bt.get('Sfix') or 0.0), float(comando_bt.get('cosfix') or 1.0)
        p_fija += s_fija * cos_f * escala
        q_fija += _q_de(s_fija, cos_f, False) * escala
    factor = float(c.get('scalezone', 1.0)) * scalelf
    p = (s_media * cos_v + p_fija) * factor + float(c.get('pnight') or 0.0)
    q = (s_media * math.sqrt(max(0.0, 1.0 - cos_v ** 2)) + q_fija) * factor
    return p / 1000.0, q / 1000.0


def _carga_mt(c: Mapping[str, Any], scalelf: float, scgenfac: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """ElmLodmv: carga y generación por separado, en MW y Mvar (MVLoad §3.2, p.3-4).

    Pload = slini·coslini·scale0·zonescale·scLoadFac y Pgen = sgini·cosgini·gscale·scGenFac; la Q con √(1 − cos²) y su
    signo según sea inductiva o capacitiva. Lo que se pide es en el lado de MT: Ptotal = Pload − Pgen.
    """
    cos, cos_g = float(c.get('coslini') or 1.0), float(c.get('cosgini') or 1.0)
    escala = float(c.get('scale0', 1.0)) * float(c.get('scalezone', 1.0)) * scalelf
    s, sg = float(c.get('slini') or 0.0), float(c.get('sgini') or 0.0)
    escala_g = float(c.get('gscale', 1.0)) * scgenfac
    carga = (s * cos * escala, _q_de(s, cos, c.get('carga_capacitiva')) * escala)
    generacion = (sg * cos_g * escala_g, _q_de(sg, cos_g, c.get('generacion_capacitiva')) * escala_g)
    return carga, generacion


def terminos_de_cargas(cargas: Iterable[Mapping[str, Any]], *, s_base_mva: float, considerar_tension: bool = False,
                       desequilibrado: bool = False, scalelf: float = 1.0, scgenfac: float = 1.0,
                       comando_bt: Mapping[str, float] | None = None) -> tuple[ModeloCarga, list[dict[str, str]]]:
    """115:RF-7 (c, d): las cargas de DIgSILENT como ``ModeloCarga`` (p.u. de ``s_base_mva``) y las que no se representan.

    Cada carga es un diccionario con ``clase``, ``id``, ``nodo`` (índice de su barra), sus atributos con los nombres de
    DIgSILENT y, si lo tiene, ``tipo`` (los de su TypLod, TypLodlv o TypDistrf) y ``tecnologia``. Una ElmLodlvp lleva
    además ``nodo_hasta`` y ``lnepos``: su carga se reparte (100 − lnepos) % al inicio de la línea y lnepos % al final
    (LVLoad §2.1, p.2). ``scalelf`` es la escala de carga del ComLdf y ``comando_bt`` sus datos de BT (Svar, cosvar,
    Sfix, cosfix) para las de BT sin tipo.

    El motor solo leía ElmLod y la demanda de las demás desaparecía sin aviso. Ninguna se pierde en silencio: lo que no
    se suma vuelve en la segunda lista con su clase, su id y el motivo. En el flujo equilibrado las de una o dos fases
    no cuentan, como en DIgSILENT (GeneralLoad §2.5, p.4; LVLoad §2.6, p.6; MVLoad §3.2, p.3).
    """
    nodos: list[int] = []
    potencias: list[complex] = []
    exponentes: list[float] = []
    referencias: list[float] = []
    no_representadas: list[dict[str, str]] = []

    def apartar(c: Mapping[str, Any], motivo: str) -> None:
        no_representadas.append({'clase': str(c.get('clase')), 'id': str(c.get('id')), 'motivo': motivo})

    def sumar(reparto: list[tuple[int, float]], p: float, q: float, en_p, en_q, u0: float) -> None:
        for nodo, fraccion in reparto:
            for eje, valor, terminos in ((1.0, p, en_p), (1j, q, en_q)):
                for coef, exp in terminos:
                    if coef and valor:
                        nodos.append(int(nodo))
                        potencias.append(eje * coef * valor * fraccion / s_base_mva)
                        exponentes.append(exp)
                        referencias.append(u0)

    for c in cargas:
        clase = c.get('clase')
        if clase not in CLASES_DE_CARGA:
            apartar(c, f'clase {clase} sin modelo de carga en el motor')
            continue
        tipo = c.get('tipo') or None
        tecnologia = str(c.get('tecnologia') or (tipo or {}).get('tecnologia') or '')
        if not desequilibrado and _UNA_O_DOS_FASES.match(tecnologia):
            apartar(c, f'{tecnologia}: de una o dos fases, DIgSILENT la ignora en el flujo equilibrado')
            continue
        u0 = float(c.get('u0') or 1.0)
        reparto = [(c['nodo'], 1.0)]
        if clase == 'ElmLodlvp':
            if c.get('nodo_hasta') is None or c.get('lnepos') is None:
                apartar(c, 'carga de línea sin los dos extremos o sin lnepos: no se puede repartir (LVLoad §2.1, p.2)')
                continue
            pos = float(c['lnepos']) / 100.0
            reparto = [(c['nodo'], 1.0 - pos), (c['nodo_hasta'], pos)]
        # Sin tipo, ElmLod es de impedancia constante si se considera la tensión (GeneralLoad §2, p.2); para las de BT y
        # MT sin tipo el TechRef no lo dice, y entonces se apartan en lugar de suponer un modelo.
        sin_tipo = ((1.0, 2.0),) if clase == 'ElmLod' else ()
        en_p = _dependencia(tipo, 'P', considerar_tension, sin_tipo)
        en_q = _dependencia(tipo, 'Q', considerar_tension, sin_tipo)
        if en_p is None or en_q is None:
            apartar(c, 'sin tipo y con dependencia de la tensión: el TechRef no da su modelo')
            continue
        if clase == 'ElmLod':
            sumar(reparto, *_carga_general(c, scalelf), en_p, en_q, u0)
        elif clase == 'ElmLodmv':
            (p, q), (pg, qg) = _carga_mt(c, scalelf, scgenfac)
            sumar(reparto, p, q, en_p, en_q, u0)
            # La generación entra con signo contrario y sin dependencia de la tensión: MVLoad p.2 la define para la carga.
            sumar(reparto, -pg, -qg, ((1.0, 0.0),), ((1.0, 0.0),), u0)
        else:
            bt = _carga_bt(c, scalelf, comando_bt)
            if isinstance(bt, str):
                apartar(c, bt)
                continue
            sumar(reparto, *bt, en_p, en_q, u0)
    modelo = ModeloCarga(np.array(nodos, dtype=np.int64), np.array(potencias, dtype=complex),
                         np.array(exponentes, dtype=float), np.array(referencias, dtype=float))
    return modelo, no_representadas

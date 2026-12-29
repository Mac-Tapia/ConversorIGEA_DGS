"""Optimización de «Con proyecto» con el oráculo y confirmación en DIgSILENT (spec 052).

La escalera de la 025 probaba cada variante en DIgSILENT (de 20 a 85 s cada una): en NA293 +
NA295 (2026-11-01) unas 3 horas por optimización. Aquí cada variante se calcula con el flujo
físico del gemelo (``digital_twin.flujo``, 0,003 p.u. frente a DIgSILENT en IN191–TA295) sobre
el grafo leído una vez de «Con proyecto», en milisegundos, y DIgSILENT solo confirma lo
elegido (RF-5).

Además de las variantes de la escalera (RF-2, RF-3), la búsqueda usa los módulos que ya tiene
el proyecto (usuario, 2026-11-01): búsqueda bayesiana con Optuna sobre combinaciones de obras
(RF-11, RF-12), el NSGA-II del gemelo para el frente de Pareto (RF-13), una cadena de Markov de
la curva de cabecera para sortear la demanda (RF-14) y el valor de Shapley para repartir el
costo de la obra entre las cargas que la necesitan (RF-15).

Puro: no habla con DIgSILENT. Leer el grafo es de ``tools/obras_pf.py`` y confirmar, de la
escalera de siempre.
"""
from __future__ import annotations

import math
import random
import re
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import Any

import numpy as np

from .digital_twin.evolutivo import nombre_corto, nsga2
from .digital_twin.flujo_fases import resolver_red, resolver_red_lote
from .digital_twin.oraculo import S_BASE, muestra, sistema_de
from ..aplicacion.escalera_optima import Parametros, Variante, cumple, obra_terna, rango as rango_escalon
from ..aplicacion.estudios_pf import CON_PROYECTO
from ..aplicacion.obras_pf import MITAD_PARTIDA
from ..aplicacion.valle import CASOS_CARGAS, anotar_punto, sin_comprobar
from ..dominio.util import cuenta

#: Por debajo de esta tensión nominal una barra es de baja (la de cada SED): no la juzga la escalera.
KV_MEDIA_MIN = 1.0

#: 082:RF-112: la versión del modelo con que el oráculo juzga las variantes; va en cada variante medida (087:RF-17) para
#: medir la concordancia por versión (082:RF-18). Se sube cada vez que cambia lo que el oráculo da por bueno.
#: 2026-12-09.1: la mitad de un tramo partido por una carga nueva no se refuerza (RF-110) y lo que el oráculo no puede
#: aplicar no cumple (RF-111).
#: 2026-12-09.2: la obra de un tramo partido llega también a su mitad (RF-114, como ``obras_pf.py``), el regulador regula
#: el lado sin fuente (RF-115), con las barras de cada alimentador se juzga solo lo que mide DIgSILENT (RF-116) y las
#: barras que crea una carga nueva no «salen de los límites», porque sin ella no existen (RF-117).
#: 2026-12-09.3: cada terna suma un circuito al tramo y la sección cambia el conductor de todos (RF-119).
#: 2026-12-09.4: se juzga la barra propia de la carga nueva (RF-120) y el regulador sube por tomas hasta su banda (RF-121).
#: 2026-12-09.5: la terna y la sección cambian también la susceptancia (RF-122) y, sin ``cambia_tipo``, el conductor es
#: el de la obra según el tramo sea cable o aéreo (RF-123).
#: 2026-12-13.1: cada sorteo escala las cargas de cada alimentador por su propio factor y no las centrales (RF-125), la
#: barra de baja de una carga nueva se juzga con la de media de su SED (RF-126, 042:RF-191) y la fracción sigue la regla
#: de dos etapas de DIgSILENT (RF-127).
#: 2026-12-13.2: con la parada bayesiana (RF-128) y el ``objetivo_absoluto`` (RF-129) del plan de DIgSILENT; las filas
#: medidas guardan ``cumple`` con el criterio de hoy, sin el costo (RF-130).
#: 2026-12-15.1: lo que cumple se juzga también con el error del oráculo y, si no cumple en ese peor caso, es «dudosa»
#: y la decide DIgSILENT (RF-133 a RF-135); el regulador se juzga con su carga, como el ElmVoltreg (RF-136).
#: 2026-12-16.1: la carga de las líneas nuevas de la obra también se juzga (118:RF-55).
#: 2026-12-17.1: en valle solo se juzgan las variantes con bancos, como en DIgSILENT (RF-138, 042:RF-120).
#: 2026-12-19.1: los sorteos con el factor de cada alimentador se juzgan como la máxima: la barra de baja de una carga
#: nueva con la de media de su SED, el ``objetivo_absoluto`` y la fracción en el peor caso (RF-142).
#: 2026-12-29.1: la variante que no cabe en la subred del alimentador la juzga el sistema entero, con una sola red en el
#: «sin» y el «con», y los sorteos no cuentan los tramos de los demás alimentadores (RF-144); lo que no puede aplicar es
#: «dudosa» y la decide DIgSILENT, también el enlace y la migración sin su geometría (RF-146).
VERSION_ORACULO = '2026-12-29.1'
#: 118:RF-55: el id de una línea nueva de la obra en el grafo del oráculo.
PREFIJO_LINEA_NUEVA = 'ElmLne:linea_nueva\\'

#: 082:RF-110: el prefijo de la barra que crea la variación de una carga nueva al conectarse partiendo un tramo
#: (``cargas_pf``); el mismo que reconocen ``escalera_optima`` y ``obras_integrales``.
PREFIJO_BARRA_DE_CARGA = 'NODE_T_'

#: 082:RF-117: barras que puede crear la variación de una carga nueva (su ramal y su SED); más, y no es solo suyo.
MAX_BARRAS_DE_CARGA = 50

#: 087:RF-43: redes factorizadas que guarda el oráculo a la vez (unos 4 MB cada una con Pisco entero).
MAX_SISTEMAS = 64

#: Presupuestos por defecto, si el perfil no da los suyos (RF-11, RF-14, RF-15).
EVALUACIONES_BAYES = 200
#: 087:RF-58: cada cuántas variantes o combinaciones se da una línea de avance (y se mira si se canceló).
BLOQUE_PROGRESO = 25
NIVELES_MARKOV = 5
PERMUTACIONES_SHAPLEY = 50
#: 087:RF-56: barras de banco que pasan a la búsqueda, si el perfil no da ``escalera.candidatas_banco``. Las mismas
#: 30 que usa el PIDE (``afinar_bancos_pide``): con más, Optuna no llega a explorar en sus 200 evaluaciones.
CANDIDATAS_BANCO = 30


def parametros_de_la_norma(p: Parametros, registro: Any, kv: float | None, entregable: str | None, *,
                           ser: bool = False) -> tuple[Parametros, list[str]]:
    """114:RF-76 (T42): los parámetros de la escalera con la tasa, la vida útil y los límites de la metodología del
    ``entregable`` (``modulos_estandar.parametros_con_la_norma``) en lugar de los del perfil, con el aviso de lo que la
    norma no da. Es opcional («podrán tomar»): sin entregable, sin registro o sin tensión, los del perfil y se dice por
    qué; la escalera de la web lo pide con ``escalera.parametros_de_la_norma`` en el perfil."""
    if not entregable:
        return p, []
    if registro is None or kv is None:
        falta = 'el registro normativo' if registro is None else 'la tensión de la red'
        return p, [f'la escalera sigue con la tasa, la vida y los límites del perfil: falta {falta} para la '
                   f'metodología de {entregable}']
    from ..aplicacion.modulos_estandar import parametros_con_la_norma
    from ..dominio.metodologia_entregables import metodologia

    return parametros_con_la_norma(p, metodologia(registro, entregable), float(kv), registro, ser=ser)


def largo_de_rama(r: Mapping[str, Any]) -> float | None:
    """118:RF-31: el largo de una rama del grafo en km. La lectura de DIgSILENT (``digital_twin_snapshot_pf``) lo escribe
    en ``km``; el oráculo solo leía ``largo_km`` (el de sus líneas nuevas y de las pruebas), así que en las redes reales
    ninguna sección se aplicaba («sin datos del conductor o del largo») y la terna se medía con el conductor de antes.
    Chincha (2026-12-15): el refuerzo del camino de las cargas nuevas de TM105 quedaba «no modelable»."""
    for clave in ('largo_km', 'km'):
        valor = r.get(clave)
        if valor is not None and float(valor) > 0:
            return float(valor)
    return None


def _es_cable(tipo: Mapping[str, Any], aereo: Mapping[str, Any] | None, cable: Mapping[str, Any] | None) -> bool:
    """082:RF-123: si el tramo de ``tipo`` es de cable, como ``cargas_pf.es_cable`` (``cohl_`` del tipo).

    La red leída lo dice cuando trae ``cable``; si no, la capacitancia del tipo: la de un cable de media tensión es un
    orden mayor que la de una línea aérea (95,6 frente a 4,35 µS/km los de 120 y 240 mm² de NA203), y el tramo es del
    conductor de referencia cuya ``bline`` tiene más cerca en escala logarítmica. Sin ninguno de los dos datos, aéreo."""
    if tipo.get('cable') is not None:
        return bool(tipo['cable'])
    b = float(tipo.get('bline') or 0.0)
    ba, bc = (float((t or {}).get('bline') or 0.0) for t in (aereo, cable))
    if b <= 0 or ba <= 0 or bc <= 0:
        return False
    return abs(math.log(b / bc)) < abs(math.log(b / ba))


@dataclass
class Medida:
    """Un flujo del oráculo en la forma de ``escalera_optima.cumple``."""
    converge: bool
    u: dict[str, float]                 # barra (nombre corto) → p.u.
    carga: dict[str, float]             # rama (nombre corto) → % de su corriente nominal
    perdidas_kw: float | None
    v_min: float | None
    aproximada: bool = False            # con regulador: tensión aguas abajo ajustada, no resuelta
    oraculo: str = 'fisica'             # 'pinn' si la tensión es la del PINN promovido (RF-17)
    motor: str | None = None            # 082:RF-102: el motor del flujo (``pgm``, ``dss`` o ``zbus``)
    #: 087:RF-87: la carga de cada transformador (nombre corto → % de su nominal), aparte: no entra en el criterio de la
    #: escalera (NA293, abajo), pero dice si lo que impide converger es una SED, cuyo primer remedio es su transformador.
    carga_trafos: dict[str, float] = field(default_factory=dict)

    def para_criterio(self) -> dict[str, Any]:
        return {'converge': self.converge, 'u': self.u, 'carga': self.carga}


@dataclass
class Oraculo:
    """El grafo de «Con proyecto» con todas las cargas nuevas activas, listo para medir (RF-2, RF-3).

    ``nuevas``: en el orden de la 042 (de mayor a menor potencia), cada una con ``nodo`` (id del
    grafo), ``p_mw`` y ``q_mvar``: lo que su variación pone en ese nodo. ``tipos``: datos de los
    tipos de línea por nombre (``rline``, ``xline`` en Ω/km, ``sline`` en kA) para el cambio de
    sección. ``exponente``: el de la carga del gemelo (0, potencia constante).
    """
    grafo: Mapping[str, Any]
    nuevas: Sequence[Mapping[str, Any]]
    tipos: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    exponente: float = 0.0
    pinn: Any = None                    # ``digital_twin.oraculo.OraculoPINN`` promovido (RF-17)
    evaluaciones: int = 0
    _sistemas: OrderedDict = field(default_factory=OrderedDict, repr=False)
    # 082:RF-16: los flujos de este oráculo y de los que salen de él (``_con_solo``, ``con_set_nueva``), en una lista
    # compartida: ``evaluaciones`` se copia con cada uno y el Shapley de un alimentador no se contaba.
    _flujos: list = field(default_factory=lambda: [0], repr=False)
    # 082:RF-101: el motor del flujo por fases (``escalera.motor_oraculo`` del perfil: ``pgm``, ``dss`` o ``auto``);
    # ``None``, el de ``CSG_MOTOR_FLUJO`` o el de por defecto.
    motor_fases: str | None = None
    # 082:RF-116: alimentador → sus barras de media (nombre corto), las de ``barras_media`` de la lectura; con ellas se
    # juzga solo lo que mide DIgSILENT (``obras_pf.medida_para_criterio``). Vacío: la red entera, como antes.
    barras_alimentador: Mapping[str, Sequence[str]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        nodos = {n: dict(d) for n, d in (self.grafo.get('nodos') or {}).items()}
        # La demanda existente, sin las nuevas: el grafo se leyó con todas activas (RF-1).
        for c in self.nuevas:
            d = nodos.get(c['nodo'])
            if d is not None:
                d['p_mw'] = float(d.get('p_mw') or 0.0) - float(c.get('p_mw') or 0.0)
                d['q_mvar'] = float(d.get('q_mvar') or 0.0) - float(c.get('q_mvar') or 0.0)
        self._nodos = nodos
        self._ramas = [dict(r) for r in self.grafo.get('ramas') or []]
        self.nodo_de = {nombre_corto(n): n for n in nodos}
        self.rama_de = {nombre_corto(str(r.get('id'))): i for i, r in enumerate(self._ramas)}
        self._lineas = {str(r.get('id')) for r in self._ramas if r.get('clase', 'ElmLne') == 'ElmLne'}
        self._trafos = {str(r.get('id')) for r in self._ramas if r.get('clase') == 'ElmTr2'}      # 087:RF-87
        self.mitades = self._mitades_partidas()                                                   # 082:RF-110
        self._mitades_de: dict[str, list[str]] = {}                                               # 082:RF-114
        for mitad, entero in sorted(self.mitades.items()):
            self._mitades_de.setdefault(entero, []).append(mitad)
        # 082:RF-116: los extremos de cada línea, para juzgar las que tocan las barras que mide DIgSILENT.
        self._extremos = {nombre_corto(str(r.get('id'))): {nombre_corto(str(r.get(x))) for x in ('desde', 'hasta')}
                          for r in self._ramas if r.get('clase', 'ElmLne') == 'ElmLne'}
        self._no_modelado: dict[tuple, list[str]] = {}                                            # 082:RF-111
        self._creadas: set[str] | None = None                                                     # 082:RF-117
        self.correccion: dict[str, float] = {}
        self.desplazamiento: dict[str, float] = {}          # 087:RF-67: barras de caída despreciable
        self.tension_fuente: dict[str, float] = {}          # 087:RF-67: la de la fuente de cada barra corregida
        self.correccion_corriente: dict[str, float] = {}    # 087:RF-68: por línea
        self.desvio: dict[str, Any] | None = None
        self._corregir_con_lo_medido()

    def _corregir_con_lo_medido(self) -> None:
        """098:RF-30: la caída de cada barra, llevada a la que midió DIgSILENT en la misma lectura.

        CA191 + CHN192 (2026-11-07): el oráculo, equilibrado, daba 0,888 p.u. en 12431 y 0,817 en 12020 donde
        DIgSILENT (flujo desequilibrado, ``iopt_net=1``) medía 0,829 y 0,730, y daba por cercanas variantes que
        DIgSILENT dejaba muy lejos. El grafo se lee con todas las cargas nuevas activas y con el flujo hecho. Sin
        ``u_medida`` (otras lecturas) no cambia nada.

        087:RF-67: la caída se cuenta desde la tensión de la fuente de cada barra, ``k = (u_f − u_medida) / (u_f −
        u_oráculo)``, y cada medida después da ``u_f − k·(u_f − u)``. Pisco (2026-12-03): con la caída desde 1,0 p.u. y
        fuentes entre 1,013 y 1,047, de 3 327 barras solo se corregían 487 (las que bajaban de 1,0), y 349 de ellas en el
        tope de 3,0. Sin tope: una proporción solo se calcula donde la caída del oráculo es de al menos ``CAIDA_MIN_PU``,
        y en las demás, cuya caída no se distingue de cero, se suma la diferencia medida (un desplazamiento), que una obra
        no amplifica. Las barras sin tensión en DIgSILENT (``u_medida`` 0) no corrigen nada.

        087:RF-68: la caída es la suma de corriente por impedancia hasta la fuente; si DIgSILENT mide ``k`` veces la caída
        del oráculo con las mismas impedancias, la fase que la causa lleva ``k`` veces la corriente. Cada línea toma la
        ``k`` de su extremo de aguas abajo (el de menor tensión en el oráculo) para su carga.
        """
        medidas = {nombre_corto(n): float(d['u_medida']) for n, d in self._nodos.items()
                   if d.get('u_medida') is not None and float(d['u_medida']) > 0 and not d.get('fuente')
                   and float(d.get('kv') or 0.0) >= KV_MEDIA_MIN}
        if not medidas:
            return
        base = self.medir([], len(self.nuevas))
        if not base.converge:
            return
        fuente = self._tension_de_su_fuente()
        k, desplazamiento, ref, desvios = {}, {}, {}, []
        for b, um in medidas.items():
            uo, uf = base.u.get(b), fuente.get(b)
            if uo is None or uf is None:
                continue
            desvios.append(uo - um)
            caida_or, caida_med = uf - uo, uf - um
            if caida_or >= CAIDA_MIN_PU and caida_med > 0:
                k[b], ref[b] = caida_med / caida_or, uf
            else:
                desplazamiento[b] = um - uo
        self.correccion, self.desplazamiento, self.tension_fuente = k, desplazamiento, ref
        self.correccion_corriente = {}
        for r in self._ramas:
            if r.get('clase', 'ElmLne') != 'ElmLne' or not r.get('cerrada', True):
                continue
            a, b = nombre_corto(str(r.get('desde'))), nombre_corto(str(r.get('hasta')))
            if a not in base.u or b not in base.u:
                continue
            abajo = a if base.u[a] < base.u[b] else b
            if abajo in k:
                self.correccion_corriente[nombre_corto(str(r.get('id')))] = k[abajo]
        self.desvio = {'barras': len(desvios),
                       'medio_pu': round(sum(desvios) / len(desvios), 4) if desvios else None,
                       'max_pu': round(max(desvios, key=abs), 4) if desvios else None,
                       'proporcion': len(k), 'desplazamiento': len(desplazamiento)}

    def _mitades_partidas(self) -> dict[str, str]:
        """082:RF-110: la mitad «X(n)» de cada tramo que partió una carga nueva al conectarse → el tramo entero «X».

        DIgSILENT graba las obras con las cargas nuevas apartadas, cuando esa mitad aún no existe, y ``obras_pf`` lleva
        la terna o la sección pedida en «X(n)» a «X» (``_Plan.tramo``): la mitad, que crea la variación de la carga, se
        queda con su único circuito y su conductor. NA203 (Nasca, 2026-12-08): en las 147 variantes medidas,
        SEC_1091_1046727(1) quedaba al 190 % y la carga al final de SEC_1091_1161614(1) a 0,94-0,95 p.u., y el oráculo, que
        reforzaba las dos mitades, daba por buenas 102 que DIgSILENT rechazó. Es mitad de una carga si comparte con «X»
        la barra que creó la carga (``NODE_T_`` o la de una carga nueva); otra «X(n)» de la red (LMT_CT(1), que comparte
        una barra de la SET) es un tramo como los demás y se refuerza.

        082:RF-114 (2026-12-09): desde que ``obras_pf.py`` graba la obra también en la mitad, con la variación de la carga
        que la creó, el oráculo la refuerza con su tramo (``_tramos_de_la_obra``); este mapa dice qué mitades son.
        """
        de_cargas = {nombre_corto(str(c.get(k))) for c in self.nuevas for k in ('nodo', 'barra') if c.get(k)}
        por_nombre = {nombre_corto(str(r.get('id'))): r for r in self._ramas if r.get('clase', 'ElmLne') == 'ElmLne'}
        out: dict[str, str] = {}
        for nombre, r in por_nombre.items():
            entero = MITAD_PARTIDA.sub('', nombre)
            otra = por_nombre.get(entero) if entero != nombre else None
            if otra is None:
                continue
            extremos = {nombre_corto(str(r.get(x))) for x in ('desde', 'hasta')}
            comunes = extremos & {nombre_corto(str(otra.get(x))) for x in ('desde', 'hasta')}
            if len(comunes) == 1 and all(b.startswith(PREFIJO_BARRA_DE_CARGA) or b in de_cargas for b in comunes):
                out[nombre] = entero
        return out

    def no_modelado(self, obras: Sequence[Mapping[str, Any]]) -> list[str]:
        """082:RF-111: lo de ``obras`` que el oráculo no pudo aplicar como DIgSILENT (un tramo, una rama o un transformador
        que no está en el grafo, un conductor sin datos); vacío si todo se aplicó."""
        avisos: list[str] = []
        self._sistema(obras, avisos)
        return list(self._no_modelado.get(self._clave(obras), avisos))

    def _tension_de_su_fuente(self) -> dict[str, float]:
        """087:RF-67: por barra (nombre corto), la consigna de la fuente de la que cuelga, la más cercana en saltos."""
        from collections import deque

        m = self._sistema([], [])[0]
        vecinos: dict[int, list[int]] = {}
        for u, w in zip(m.aristas[0], m.aristas[1], strict=True):
            vecinos.setdefault(int(u), []).append(int(w))
        consigna = m.x[:, 4]
        de: dict[int, float] = {int(i): float(consigna[i]) for i in np.flatnonzero(m.fuente)}
        cola = deque(sorted(de))
        while cola:
            u = cola.popleft()
            for w in vecinos.get(u, []):
                if w not in de:
                    de[w] = de[u]
                    cola.append(w)
        return {nombre_corto(m.ids[i]): v for i, v in de.items()}

    # ------------------------------------------------------------------ el grafo de una variante
    def _tramos_de_la_obra(self, o: Mapping[str, Any], avisos: list[str]) -> list[str]:
        """082:RF-110, RF-114: los tramos que DIgSILENT cambia con una terna o una sección: el tramo pedido una vez y, si
        una carga nueva lo partió, también su mitad, que es el mismo tramo físico (``obras_pf.py`` graba la obra en las
        dos). NA203 (Nasca, 2026-12-08): sin la mitad, ninguna de las 147 variantes llegaba a la máxima."""
        out: list[str] = []
        for nombre in map(str, o.get('tramos') or []):
            entero = self.mitades.get(nombre, nombre)
            mitades = self._mitades_de.get(entero, [])
            if mitades:
                aviso = (f"{entero} lo partió una carga nueva: la obra va también en {', '.join(mitades)}, la mitad que "
                         'creó la carga')
                if aviso not in avisos:
                    avisos.append(aviso)
            out += [entero, *mitades]
        return list(dict.fromkeys(out))

    def _ramas_con(self, obras: Sequence[Mapping[str, Any]], avisos: list[str],
                   faltan: list[str] | None = None) -> list[dict]:
        """Las ramas con las obras que cambian impedancia: terna y sección (RF-2).

        082:RF-111: ``faltan`` recibe lo que no se pudo aplicar (lo que hace la medida infiel a DIgSILENT)."""
        faltan = avisos if faltan is None else faltan
        ramas = [dict(r) for r in self._ramas]
        # 082:RF-119: cada terna suma un circuito al tramo, como ``obras_pf._terna`` (``nlnum`` n → n + 1), y la sección
        # cambia el conductor de todos sus circuitos. NA203 (2026-12-09): con dos o tres ternas sobre la misma troncal el
        # oráculo partía la impedancia por dos con cada una (1/8 con tres) y DIgSILENT quedaba en 1/4: 56 falsos
        # factibles de 59.
        circuitos: dict[int, dict[str, Any]] = {}

        def de_la_rama(i: int) -> dict[str, Any]:
            if i not in circuitos:
                r, tipo = ramas[i], ramas[i].get('tipo') or {}
                largo, por_km = largo_de_rama(r), float(tipo.get('rline') or 0.0)
                n = 1
                if largo and por_km and r.get('r_ohm'):
                    n = max(1, round(por_km * float(largo) / float(r['r_ohm'])))
                sline = tipo.get('sline')
                # 082:RF-122: la admitancia en derivación de cada extremo, por circuito.
                y1 = {lado: [float(x) / n for x in (r.get(lado) or [0.0, 0.0])] for lado in ('y_desde_s', 'y_hasta_s')}
                circuitos[i] = {'n': n, 'r1': float(r.get('r_ohm') or 0.0) * n, 'x1': float(r.get('x_ohm') or 0.0) * n,
                                'sline': float(sline) if sline else None, 'inom1': float(r.get('inom_ka') or 0.0) / n,
                                'y1': y1, 'tipo': dict(tipo)}
            return circuitos[i]

        def con_conductor(c: dict[str, Any], tipo: Mapping[str, Any], largo: float) -> None:
            c['r1'] = float(tipo.get('rline') or 0.0) * float(largo)
            c['x1'] = float(tipo.get('xline') or 0.0) * float(largo)
            c['sline'] = float(tipo['sline'])
            c['inom1'] = float(tipo['sline'])
            c['tipo'] = {**dict(tipo), **({'cable': c['tipo']['cable']} if 'cable' in c['tipo'] else {})}
            if tipo.get('bline') is not None:
                # 082:RF-122: DIgSILENT toma la susceptancia del tipo nuevo (µS/km), la mitad en cada extremo.
                media = float(tipo['bline']) * 1e-6 * float(largo) / 2.0
                c['y1'] = {lado: [0.0, media] for lado in ('y_desde_s', 'y_hasta_s')}

        def escribir(r: dict[str, Any], c: dict[str, Any]) -> None:
            r['r_ohm'], r['x_ohm'], r['inom_ka'] = c['r1'] / c['n'], c['x1'] / c['n'], c['inom1'] * c['n']
            # 082:RF-122: ``nlnum`` circuitos en paralelo suman su susceptancia, como el ElmLne de ``obras_pf.py``.
            for lado, y in c['y1'].items():
                if lado in r or any(y):
                    r[lado] = [x * c['n'] for x in y]

        def conductor_de_la_obra(o: Mapping[str, Any], nombre: str, c: dict[str, Any]) -> str | None:
            """082:RF-123: el conductor de ``obras_pf._conductor_de_terna``: el que decidió la escalera para el tramo
            (``cambia_tipo``) o, si no lo dio, el de cable de la obra en un tramo de cable y el aéreo en los demás."""
            elegido = self._de_su_tramo(o.get('cambia_tipo'), nombre)
            if elegido or not (o.get('tipo') or o.get('tipo_cable')):
                return elegido
            aereo = str((o.get('tipo') or {}).get('nombre') or '') or None
            cable = str((o.get('tipo_cable') or {}).get('nombre') or '') or None
            return cable if _es_cable(c['tipo'], self.tipos.get(aereo or ''), self.tipos.get(cable or '')) else aereo

        for o in obras:
            clase = o.get('clase')
            if clase == 'maniobra':
                # 098:RF-21: la transferencia por un enlace que ya existe: se abre la rama de la maniobra y se cierra el
                # enlace. Es solo topología: el mismo grafo con dos estados cambiados (como ``con_set_nueva``).
                for nombre, cerrada in ((o.get('tramo'), False), (o.get('enlace'), True)):
                    i = self.rama_de.get(str(nombre)) if nombre else None
                    if i is None:
                        if nombre:
                            faltan.append(f'la rama {nombre} no está en el grafo')
                        continue
                    ramas[i]['cerrada'] = cerrada
                continue
            if clase == 'transformador':
                _con_transformador_nuevo(ramas, self.rama_de.get(str(o.get('transformador'))), o, faltan)
                continue
            if clase in ('enlace', 'migracion') and isinstance(o.get('oraculo'), Mapping):
                # 087:RF-110: el enlace y la migración del traslado y de la transferencia con enlace nuevo, con la
                # geometría que les puso la web (``oraculo``: barra del vecino, nodo, conductor, largo y el tramo que se
                # abre). DIgSILENT construye la obra con sus propias claves y no lee esta.
                o = {**o, **dict(o['oraculo']), 'clase': 'linea_nueva' if clase == 'enlace' else 'migracion'}
                if clase == 'migracion':
                    for nombre in o.get('abrir') or ():
                        i = self.rama_de.get(nombre_corto(str(nombre)))
                        if i is None:
                            faltan.append(f'la rama {nombre} que abre la migración no está en el grafo')
                            continue
                        ramas[i]['cerrada'] = False
                    continue
                clase = 'linea_nueva'
            elif clase in ('enlace', 'migracion'):
                # 082:RF-146: sin la geometría que pone la web no se puede poner en el grafo, y hay que decirlo: se medía la
                # red sin la obra y se daba por el resultado de la obra (0,745 p.u. donde DIgSILENT, con ella, medía 0,988).
                faltan.append(f'sin la geometría de la obra de {clase}: el oráculo no la aplica')
                continue
            if clase == 'linea_nueva':
                # 087:RF-110 (usuario, Chincha 2026-12-13: «el oráculo debe evaluar todas las obras de la escalera»): el
                # enlace del traslado, el alimentador nuevo desde la barra de la SET y la línea de la SET nueva son un tramo
                # nuevo entre dos barras, con su conductor y su largo, que abre los tramos que se le dan. TM105 y TM102
                # pasaban a DIgSILENT, un alimentador a la vez, porque el oráculo no las medía.
                desde, hasta = (self.nodo_de.get(nombre_corto(str(o.get(x) or ''))) for x in ('desde', 'hasta'))
                tipo = dict(o.get('tipo_datos') or self.tipos.get(str((o.get('tipo') or {}).get('nombre'))) or {})
                largo = float(o.get('largo_km') or 0.0)
                if not desde or not hasta or not tipo.get('rline') or largo <= 0.0:
                    faltan.append(f"la línea nueva de {o.get('desde')} a {o.get('hasta')} no tiene sus barras, su "
                                  'conductor o su largo en el grafo')
                    continue
                n = max(1, int(o.get('circuitos') or 1))
                media = float(tipo.get('bline') or 0.0) * 1e-6 * largo / 2.0 * n
                ramas.append({'id': f"{PREFIJO_LINEA_NUEVA}{nombre_corto(desde)}-{nombre_corto(hasta)}", 'clase': 'ElmLne',
                              'desde': desde, 'hasta': hasta, 'cerrada': True,
                              'r_ohm': float(tipo['rline']) * largo / n, 'x_ohm': float(tipo.get('xline') or 0.0) * largo / n,
                              'inom_ka': float(tipo.get('sline') or 0.0) * n, 'largo_km': largo, 'tipo': tipo,
                              'y_desde_s': [0.0, media], 'y_hasta_s': [0.0, media], 'letras': 'ABC'})
                for nombre in o.get('abrir') or ():
                    i = self.rama_de.get(nombre_corto(str(nombre)))
                    if i is None:
                        faltan.append(f'la rama {nombre} que abre la línea nueva no está en el grafo')
                        continue
                    ramas[i]['cerrada'] = False
                continue
            if clase not in ('terna', 'seccion'):
                continue
            for nombre in self._tramos_de_la_obra(o, avisos):
                i = self.rama_de.get(str(nombre))
                if i is None:
                    faltan.append(f'el tramo {nombre} no está en el grafo')
                    continue
                r, c = ramas[i], de_la_rama(i)
                largo = largo_de_rama(r)
                if clase == 'terna':                       # un circuito más en paralelo
                    # 042:RF-104, RF-99: con el conductor de la terna del perfil, todos los circuitos pasan a él, solo si
                    # lleva más corriente que el que el tramo tiene ya (``obras_pf._conductor_de_terna``): una segunda
                    # terna se suma del conductor que dejó la primera.
                    nombre_nuevo = conductor_de_la_obra(o, nombre, c)
                    nuevo = self.tipos.get(str(nombre_nuevo))
                    if nombre_nuevo and nuevo and largo is not None and nuevo.get('sline'):
                        if c['sline'] is None or float(nuevo['sline']) > c['sline']:
                            con_conductor(c, nuevo, largo)
                    elif nombre_nuevo:
                        avisos.append(f'sin datos de {nombre_nuevo} o del largo de {nombre}: la terna se mide '
                                      'con su conductor actual')
                    c['n'] += 1
                    escribir(r, c)
                    # 084:RF-16: con la capacidad del fabricante para esa configuración, no la suma de los tipos.
                    capacidad = self._de_su_tramo(o.get('capacidad_terna_a'), nombre)
                    if capacidad:
                        r['inom_ka'] = float(capacidad) * c['n'] / 1000
                    continue
                tipo = self.tipos.get(str((o.get('tipo') or {}).get('nombre')))
                if not tipo or largo is None:
                    faltan.append(f'sin datos del conductor o del largo de {nombre}: la sección no se aplica')
                    continue
                if tipo.get('sline'):
                    con_conductor(c, tipo, largo)
                else:
                    c['r1'] = float(tipo.get('rline') or 0.0) * float(largo)
                    c['x1'] = float(tipo.get('xline') or 0.0) * float(largo)
                escribir(r, c)
        return ramas

    def _de_su_tramo(self, por_tramo: Mapping[str, Any] | None, nombre: str) -> Any:
        """El dato de ``por_tramo`` del tramo ``nombre`` o, si la obra lo daba para la otra mitad del mismo tramo
        partido, el de esa mitad (082:RF-110, RF-114): las dos llevan el mismo conductor y la misma capacidad."""
        por_tramo = por_tramo or {}
        if str(nombre) in por_tramo:
            return por_tramo[str(nombre)]
        entero = self.mitades.get(str(nombre), str(nombre))
        return next((v for k, v in por_tramo.items() if self.mitades.get(str(k), str(k)) == entero), None)

    @staticmethod
    def _clave(obras: Sequence[Mapping[str, Any]]) -> tuple:
        # 087:RF-110: el enlace y la migración con su geometría cuentan como la línea nueva y el corte que son.
        obras = [{**o, **dict(o['oraculo']), 'clase': 'linea_nueva' if o.get('clase') == 'enlace' else 'linea_nueva_abre'}
                 if o.get('clase') in ('enlace', 'migracion') and isinstance(o.get('oraculo'), Mapping) else o
                 for o in obras]
        return tuple(sorted((o.get('clase'), tuple(o.get('tramos') or ()),
                             str((o.get('tipo') or {}).get('nombre')),
                             tuple(sorted((o.get('capacidad_terna_a') or {}).items())),
                             tuple(sorted((o.get('cambia_tipo') or {}).items())),                # 042:RF-104
                             str(o.get('tramo') or ''), str(o.get('enlace') or ''),              # 098:RF-21
                             str(o.get('transformador') or ''), float(o.get('kva') or 0.0),     # 087:RF-87
                             int(o.get('unidades') or 0), float(o.get('uk_pct') or 0.0),
                             str(o.get('desde') or ''), str(o.get('hasta') or ''),               # 087:RF-110
                             float(o.get('largo_km') or 0.0), tuple(map(str, o.get('abrir') or ())),
                             int(o.get('circuitos') or 0))
                            for o in obras if o.get('clase') in ('terna', 'seccion', 'maniobra', 'transformador',
                                                                 'linea_nueva', 'linea_nueva_abre',
                                                                 'enlace', 'migracion')))                # 082:RF-146

    def _sistema(self, obras: Sequence[Mapping[str, Any]], avisos: list[str]):
        """La red factorizada de las obras que cambian impedancia, una vez por combinación."""
        clave = self._clave(obras)
        if clave in self._sistemas:
            self._sistemas.move_to_end(clave)
        else:
            faltan: list[str] = []
            ramas = self._ramas_con(obras, avisos, faltan)
            avisos.extend(faltan)
            # 082:RF-111: lo que no se aplicó se guarda con la combinación, que se reutiliza sin volver a construirla.
            self._no_modelado[clave] = faltan
            while len(self._no_modelado) > 8 * MAX_SISTEMAS:
                self._no_modelado.pop(next(iter(self._no_modelado)))
            m = muestra({**self.grafo, 'nodos': self._nodos, 'ramas': ramas})
            self._sistemas[clave] = (m, sistema_de(m), ramas)
            # 087:RF-43: solo las más recientes. Pisco entero (2026-11-04): unos 4 MB por combinación y Optuna, Pareto y
            # Shapley probaban cientos por alimentador; la web llegó a 6 GB y el trabajo cayó con MemoryError.
            while len(self._sistemas) > MAX_SISTEMAS:
                self._sistemas.popitem(last=False)
        return self._sistemas[clave]

    def activas(self, k: int, alimentador: str | None = None) -> list[Mapping[str, Any]]:
        """Las k primeras cargas nuevas; con ``alimentador``, solo las suyas (las de los demás,
        apartadas, como hace la escalera con ``apartar_cargas_de``, 025:RF-69)."""
        return [c for c in self.nuevas[:max(int(k), 0)]
                if alimentador is None or str(c.get('alimentador')) == str(alimentador)]

    def medir(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float | Mapping[str, float] = 1.0,
              alimentador: str | None = None, *, factor_q: float | None = None,
              factor_nuevas: float = 1.0) -> Medida:
        """Flujo con la variante, las k primeras cargas nuevas y la demanda existente por ``factor``
        (la máxima, 1; un sorteo, el suyo) (RF-3).

        073:RF-22, RF-23: en valle, la Q con ``factor_q``, porque un valle medido no es la máxima a
        escala, y las cargas nuevas por ``factor_nuevas``.

        082:RF-21, RF-22: con las fases en el grafo, el flujo es por fases (``resolver_red``): la tensión de cada barra es
        la de su peor fase y la carga de cada línea la de su fase más cargada; sin ellas, el equilibrado de siempre.
        """
        pedido = self._pedido(obras, k, factor, alimentador, factor_q=factor_q, factor_nuevas=factor_nuevas)
        m, sis, ramas, s, existente = pedido
        self._contar()
        sol = resolver_red(sis, s, exponente=self.exponente, s_patron=existente, motor=self.motor_fases)
        return self._medida(obras, m, ramas, s, sol)

    def medir_lote(self, pedidos: Sequence[tuple]) -> list[Medida]:
        """082:RF-25: lo de :meth:`medir` para muchos pedidos, los de la misma red en un lote de power-grid-model.

        Cada pedido son los argumentos de ``medir`` en su orden (``obras, k, factor, alimentador``), con un ``dict`` al
        final para ``factor_q`` y ``factor_nuevas``. Los sorteos de la demanda y los puntos de valle de una variante son
        la misma red con otra carga: el oráculo los medía uno a uno.
        """
        hechos = []
        for p in pedidos:
            args, kw = (p[:-1], p[-1]) if p and isinstance(p[-1], Mapping) else (p, {})
            hechos.append((args[0], self._pedido(*args, **kw)))
        out: list[Medida | None] = [None] * len(hechos)
        grupos: dict[int, list[int]] = {}
        for i, (_, (_, sis, _, _, _)) in enumerate(hechos):
            grupos.setdefault(id(sis), []).append(i)
        for indices in grupos.values():
            sis = hechos[indices[0]][1][1]
            sols = resolver_red_lote(sis, [hechos[i][1][3] for i in indices], exponente=self.exponente,
                                     patrones=[hechos[i][1][4] for i in indices], motor=self.motor_fases,
                                     hilos=0 if len(indices) > 1 else -1)              # 082:RF-140
            for i, sol in zip(indices, sols, strict=True):
                self._contar()
                obras, (m, _, ramas, s, _) = hechos[i]
                out[i] = self._medida(obras, m, ramas, s, sol)
        return out  # type: ignore[return-value]

    def _contar(self) -> None:
        self.evaluaciones += 1
        self._flujos[0] += 1

    def _alimentador_de_nodos(self) -> dict[str, str]:
        """082:RF-125: el alimentador de cada nodo del grafo, para escalar cada carga por el factor del suyo.

        Las barras de media salen de ``barras_alimentador``; las demás (la de baja de cada SED, donde cuelgan las cargas)
        toman el alimentador de la barra con mando más cercana, recorriendo las ramas cerradas sin pasar por una fuente.
        Las barras se recorren en orden, para que el reparto no dependa del orden del grafo."""
        if getattr(self, '_de_alimentador', None) is not None:
            return self._de_alimentador
        de: dict[str, str] = {}
        for f in sorted(self.barras_alimentador or {}):
            for b in self.barras_alimentador[f] or ():
                n = self.nodo_de.get(str(b))
                if n is not None and n not in de and not self._nodos[n].get('fuente'):
                    de[n] = str(f)
        vecinos: dict[str, list[str]] = {}
        for r in self._ramas:
            if r.get('cerrada', True):
                a, b = str(r.get('desde')), str(r.get('hasta'))
                vecinos.setdefault(a, []).append(b)
                vecinos.setdefault(b, []).append(a)
        from collections import deque

        cola = deque(sorted(de))
        while cola:
            u = cola.popleft()
            for w in sorted(vecinos.get(u, [])):
                if w not in de and w in self._nodos and not self._nodos[w].get('fuente'):
                    de[w] = de[u]
                    cola.append(w)
        self._de_alimentador = de
        return de

    def _factores_por_nodo(self, factor: float | Mapping[str, float]) -> Callable[[str], float]:
        """082:RF-125: el factor de la demanda existente de cada nodo.

        Un número, el mismo en toda la red (la máxima, el valle). Un ``dict`` alimentador → factor (un sorteo de
        ``escalera_optima.sorteos``), como ``obras_pf._Sorteo.escalar``: cada carga de un alimentador del ``dict`` por el
        suyo y las demás a su máxima (1). Nasca (2026-12-09), NA205: el oráculo recibía la media de los factores de los
        13 alimentadores del sistema (``services``, 0,5-0,8) y escalaba toda la red; DIgSILENT ponía NA205 a su propio
        factor, negativo en los instantes de flujo inverso (-0,09 a -0,19), y sus cargas nuevas subían a 1,050-1,054 p.u.:
        35 falsos factibles en la fracción de sorteos (0,1-0,2 en DIgSILENT, 1,0 en el oráculo). Sin el mapa de barras,
        la media de los factores del ``dict`` en toda la red (quien llama ya lo deja en los alimentadores que se miden)."""
        if not isinstance(factor, Mapping):
            f = float(factor)
            return lambda _n: f
        factores = {str(k): float(v) for k, v in factor.items()}
        if not factores:
            return lambda _n: 1.0
        if not self.barras_alimentador:
            media = sum(factores.values()) / len(factores)
            return lambda _n: media
        de = self._alimentador_de_nodos()
        return lambda n: factores.get(de.get(n, ''), 1.0)

    def _pedido(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float | Mapping[str, float] = 1.0,
                alimentador: str | None = None, *, factor_q: float | None = None, factor_nuevas: float = 1.0):
        """La red de la variante y su demanda (p.u.): la total y la existente, que es la que sigue el reparto de fases de
        lo leído (082:RF-21); las cargas nuevas y los bancos de la variante van por igual en las fases de su barra."""
        avisos: list[str] = []
        m, sis, ramas = self._sistema(obras, avisos)
        pos = {n: i for i, n in enumerate(m.ids)}
        fp_de, fq_de = self._factores_por_nodo(factor), self._factores_por_nodo(factor if factor_q is None else factor_q)
        # 087:RF-66: ``q_mvar`` es la neta de los bancos (045:RF-3) y el resolvedor ya los pone como admitancia
        # (``m.s_shunt``): aquí va la carga bruta, y el banco no se escala con la demanda (``escalar_nodo``). Pisco
        # (2026-12-03): con la neta, cada banco contaba dos veces y el sesgo frente a DIgSILENT era de +0,035 p.u.
        # 082:RF-125: solo se escala la carga; la central que inyecta (``gen_*``) queda como está, porque DIgSILENT
        # sortea con el ``scale0`` de las ElmLod (``obras_pf._Sorteo.escalar``) y no toca ElmGenstat ni ElmSym.
        existente = []
        for n in m.ids:
            d = self._nodos[n]
            gp, gq = (0.0, 0.0) if d.get('fuente') else (float(d.get('gen_p_mw') or 0.0), float(d.get('gen_q_mvar') or 0.0))
            carga_p = float(d.get('p_mw') or 0.0) + gp
            carga_q = float(d.get('q_mvar') or 0.0) + float(d.get('banco_q_mvar') or 0.0) + gq
            existente.append(complex(carga_p * fp_de(n) - gp, carga_q * fq_de(n) - gq))
        existente = np.array(existente) / S_BASE
        s = existente.copy()
        # 087:RF-60: en el flujo van las k cargas nuevas de todos los alimentadores; ``alimentador`` solo decide qué se le
        # exige (``barras_de``). Pisco (2026-11-25): con solo las suyas, la SET compartida no bajaba y el sistema entero no
        # cumplía al juntarlas.
        for c in self.activas(k):
            i = pos.get(c['nodo'])
            if i is not None:
                s[i] += complex(float(c.get('p_mw') or 0.0), float(c.get('q_mvar') or 0.0)) / S_BASE * factor_nuevas
        for o in obras:
            if o.get('clase') == 'condensador':
                n = self.nodo_de.get(str(o.get('barra')))
                if n is not None and n in pos:
                    s[pos[n]] -= 1j * float(o.get('q_kvar') or 0.0) / 1000.0 / S_BASE
        return m, sis, ramas, s, existente

    def _medida(self, obras: Sequence[Mapping[str, Any]], m, ramas: list[dict], s: np.ndarray, sol) -> Medida:
        """La ``Medida`` de un flujo: lo que mide la escalera en DIgSILENT (025:RF-50)."""
        if not sol.convergio:
            return Medida(False, {}, {}, None, None, motor=sol.motor)
        v = sol.v.copy()
        oraculo = 'fisica'
        # 082 (fuera de alcance): la PINN aprendió del flujo equilibrado; con fases, su tensión desharía lo de las fases.
        if self.pinn is not None and sol.v_fases is None:
            v, oraculo = self._con_pinn(m, s, ramas, v)
        aproximada = False
        for o in obras:
            if o.get('clase') == 'regulador':
                aproximada = self._regulador(o, m, v) or aproximada
        # Lo mismo que mide la escalera en DIgSILENT (025:RF-50): la tensión de las barras de media
        # y la carga de los tramos de línea. Con las de baja de cada SED y los transformadores, en
        # NA293 + NA295 (2026-11-01) el oráculo rechazaba hasta la carga mayor sola por su propio
        # transformador al 104 % y por una barra de baja ya fuera de límites.
        media = np.array([float(self._nodos[n].get('kv') or 0.0) >= KV_MEDIA_MIN for n in m.ids])
        energ = m.alimentado & ~m.fuente & media
        if self.correccion or self.desplazamiento:                            # 098:RF-30, 087:RF-67
            v = v.copy()
            for i, n in enumerate(m.ids):
                c = nombre_corto(n)
                f = self.correccion.get(c)
                if f is not None:
                    uf = self.tension_fuente[c]
                    v[i] = uf - f * (uf - v[i])
                elif c in self.desplazamiento:
                    v[i] = v[i] + self.desplazamiento[c]
        u = {nombre_corto(n): float(v[i]) for i, n in enumerate(m.ids) if m.alimentado[i] and media[i]}
        carga, carga_trafos = {}, {}
        trafos = getattr(self, '_trafos', set())
        if len(m.z):
            vc = sol.v * np.exp(1j * sol.theta)
            a, b = m.aristas
            corriente = np.abs(vc[a] - vc[b]) / np.abs(m.z)
            if sol.i_ramas is not None:                    # 082:RF-22: la fase más cargada, no la media de las tres
                corriente = np.where(np.isfinite(sol.i_ramas), sol.i_ramas, corriente)
            for e in range(0, len(m.ramas), 2):            # cada rama llega en los dos sentidos
                # 118:RF-55: también las líneas nuevas de la obra (el expreso, el enlace, la línea de la SET nueva), que no
                # están en ``_lineas``: TM102 de Chincha (2026-12-15) pasaba en el oráculo un expreso AA120 que DIgSILENT
                # medía al 125 %, porque su carga nunca se juzgaba.
                if m.inom[e] > 0 and (m.ramas[e] in self._lineas or str(m.ramas[e]).startswith(PREFIJO_LINEA_NUEVA)):
                    corto = nombre_corto(m.ramas[e])
                    carga[corto] = float(100.0 * corriente[e] / m.inom[e]) * self.correccion_corriente.get(corto, 1.0)   # 087:RF-68
                elif m.inom[e] > 0 and m.ramas[e] in trafos:                                    # 087:RF-87
                    carga_trafos[nombre_corto(m.ramas[e])] = float(100.0 * corriente[e] / m.inom[e])
            for o in obras:                                                                     # 082:RF-136
                if o.get('clase') == 'regulador':
                    x = self._carga_regulador(o, m, corriente)
                    if x is not None:
                        carga[f"regulador en {o.get('tramo')}"] = x
        return Medida(True, u, carga, sol.perdidas_pu * S_BASE * 1000.0,
                      float(v[energ].min()) if energ.any() else None, aproximada, oraculo, motor=sol.motor,
                      carga_trafos=carga_trafos)

    def _con_pinn(self, m, s: np.ndarray, ramas: list[dict], v: np.ndarray) -> tuple[np.ndarray, str]:
        """La tensión del PINN promovido si la red está en su dominio; si no, la física (RF-17)."""
        # ``s`` no lleva los bancos, que están en ``m.s_shunt``; ``q_mvar`` es la neta (045:RF-3).
        nodos = {n: {**self._nodos[n], 'p_mw': float(s[i].real * S_BASE),
                     'q_mvar': float(s[i].imag * S_BASE) - float(self._nodos[n].get('banco_q_mvar') or 0.0)}
                 for i, n in enumerate(m.ids)}
        pred = self.pinn.predecir({**self.grafo, 'nodos': nodos, 'ramas': ramas})
        if pred.get('fuera_de_dominio'):
            return v, 'fisica'
        indice = {n: i for i, n in enumerate(pred['ids'])}
        if not all(n in indice for n in m.ids):
            return v, 'fisica'
        return np.array([float(pred['v'][indice[n]]) for n in m.ids]), 'pinn'

    def _carga_regulador(self, o: Mapping[str, Any], m, corriente: np.ndarray) -> float | None:
        """082:RF-136: la carga del regulador (%), la corriente de su tramo frente a la nominal de su unidad.

        AL209 (Pisco, 2026-12-10): DIgSILENT rechazó tres variantes con regulador por una carga de 1 535 a 1 673 % y el
        oráculo, que solo juzgaba líneas, las daba por buenas."""
        amperios = amperios_de_regulador(o)
        i = self.rama_de.get(str(o.get('tramo')))
        if not amperios or i is None:
            return None
        r = self._ramas[i]
        try:
            e = list(m.ramas).index(str(r.get('id')))
        except ValueError:
            return None
        kv = float((self._nodos.get(r.get('desde')) or {}).get('kv') or 0.0)
        if kv <= 0 or not math.isfinite(float(corriente[e])):
            return None
        i_base_ka = S_BASE / (math.sqrt(3) * kv)          # la base de ``muestra_radial``: la corriente va en p.u.
        return float(100.0 * float(corriente[e]) * i_base_ka * 1000.0 / amperios)

    def _regulador(self, o: Mapping[str, Any], m, v: np.ndarray) -> bool:
        """Aguas abajo del tramo, la tensión llevada a la consigna dentro del rango (RF-2).

        El flujo del gemelo no tiene tomas: se escala la tensión de lo que cuelga del tramo, sin
        la corriente que eso cambia. Es una aproximación y se dice; DIgSILENT confirma (RF-5).
        """
        i = self.rama_de.get(str(o.get('tramo')))
        if i is None:
            return False
        r = self._ramas[i]
        pos = {n: j for j, n in enumerate(m.ids)}
        a, b = pos.get(r.get('desde')), pos.get(r.get('hasta'))
        if a is None or b is None:
            return False
        # 082:RF-115: se regula el lado de la rama que no lleva a la fuente, sea su «hasta» o su «desde». NA205
        # (2026-12-08): SEC_1091_305835 va de la barra de aguas abajo (336 barras, ninguna fuente) a la de la SET; el
        # oráculo escalaba el lado de la fuente, subía barras de 1,041 a 1,065 p.u. y daba «sale de los límites» donde
        # DIgSILENT medía 0,97 de mínima. Si los dos lados tienen fuente (un anillo cerrado) o ninguno, el de «hasta».
        abajo = _aguas_abajo(m, a, b)
        if m.fuente[abajo].any():
            otro = _aguas_abajo(m, b, a)
            if not m.fuente[otro].any():
                a, b, abajo = b, a, otro
        if v[b] <= 0:
            return False
        # 082:RF-121: por tomas y hasta la banda, como el ElmVoltreg que construye ``obras_pf.py`` (``usp_low`` y
        # ``usp_up`` a la consigna ± ``BANDA_TENSION_PU``, ±``rango_pct`` en ``pasos`` tomas por lado). NA203
        # (2026-12-09): el oráculo llevaba la barra regulada a 1,000 p.u. exactos y la carga nueva más alejada quedaba
        # en 0,953; DIgSILENT paraba en la primera toma dentro de la banda (0,99) y la carga quedaba en 0,943: 49
        # falsos factibles de 70, todos con regulador.
        from ..aplicacion.catalogo_reguladores import PASOS
        from ..aplicacion.obras_pf import BANDA_TENSION_PU
        rango = float(o.get('rango_pct') or 10.0) / 100.0
        pasos = max(int(o.get('pasos') or PASOS), 1)
        paso = rango / pasos
        consigna, u = float(o.get('consigna_pu') or 1.0), float(v[b])
        bajo, alto = consigna - BANDA_TENSION_PU, consigna + BANDA_TENSION_PU
        tomas = 0
        if u < bajo:
            tomas = min(pasos, math.ceil((bajo / u - 1.0) / paso - 1e-9))
        elif u > alto:
            tomas = -min(pasos, math.ceil((1.0 - alto / u) / paso - 1e-9))
        v[abajo] = v[abajo] * (1.0 + tomas * paso)
        return True

    def con_set_nueva(self, ramas: Sequence[Mapping[str, Any]], kv: float) -> 'Oraculo':
        """El mismo oráculo con la SET nueva: cada rama abierta en su tramo de ``entrada`` y
        alimentada desde la SET por una línea de ``distancia_km`` con ``r_ohm_km`` y ``x_ohm_km``
        hasta su barra ``nodo`` (052:RF-18)."""
        nodos = {n: dict(d) for n, d in (self.grafo.get('nodos') or {}).items()}
        ramas_g = [dict(r) for r in self.grafo.get('ramas') or []]
        for i, r in enumerate(ramas):
            j = self.rama_de.get(str(r.get('entrada')))
            if j is not None:
                ramas_g[j]['cerrada'] = False
            nodo = self.nodo_de.get(str(r.get('nodo')))
            if nodo is None:
                continue
            fuente = f'SET_NUEVA_{i}'
            nodos[fuente] = {'kv': kv, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0}
            d = max(float(r.get('distancia_km') or 0.0), 0.001)
            ramas_g.append({'id': fuente, 'clase': 'ElmLne', 'desde': fuente, 'hasta': nodo,
                            'r_ohm': float(r.get('r_ohm_km') or 0.0) * d,
                            'x_ohm': float(r.get('x_ohm_km') or 0.0) * d,
                            'inom_ka': float(r.get('inom_ka') or 0.0), 'cerrada': True})
        nuevo = Oraculo({'nodos': nodos, 'ramas': ramas_g}, self.nuevas, self.tipos, self.exponente,
                        motor_fases=self.motor_fases,                                        # 082:RF-101
                        barras_alimentador=self.barras_alimentador)                          # 082:RF-116
        # 098:RF-30: la corrección es de la red leída; con la SET nueva se conserva la de cada barra, no se recalcula.
        nuevo.correccion, nuevo.desvio = dict(self.correccion), self.desvio
        nuevo.desplazamiento, nuevo.tension_fuente = dict(self.desplazamiento), dict(self.tension_fuente)   # 087:RF-67
        nuevo.correccion_corriente = dict(self.correccion_corriente)                                        # 087:RF-68
        nuevo._flujos = self._flujos                                                                        # 082:RF-16
        return nuevo

    # ------------------------------------------------------------------ criterio con k cargas
    def barras_de(self, k: int, alimentador: str | None = None) -> list[str]:
        """Las barras que juzga el criterio: la de media de cada carga (``barra``; la de una
        ampliación es la de baja de su SED, 042) o, sin ella, la de su nodo.

        082:RF-120: y, como ``obras_pf.barras_propias_de_cargas`` (042:RF-123), la de media de la SED de la carga y su
        ``NODE_``, si están en la red. NA203 (2026-12-09): DIgSILENT rechazaba por «la carga nueva en NODE_… queda a 0,946
        p.u.» variantes que el oráculo aprobaba mirando solo la barra donde se conecta (0,968)."""
        from ..aplicacion.obras_pf import nombre_pf

        out: list[str] = []
        for c in self.activas(k, alimentador):
            out.append(str(c.get('barra') or nombre_corto(c['nodo'])))
            if c.get('sed'):
                for propia in (nombre_pf(str(c['sed'])), nombre_pf(f"NODE_{c['sed']}")):
                    i = self.nodo_de.get(propia)
                    if i is not None and float(self._nodos[i].get('kv') or 0.0) > 1.0:
                        out.append(propia)
        return list(dict.fromkeys(out))

    def _fuera_de_lo_medido(self, obras: Sequence[Mapping[str, Any]], k: int,
                            alimentador: str | None) -> set[str] | None:
        """082:RF-116: las barras que DIgSILENT no mide al evaluar la variante (``obras_pf.medida_para_criterio`` mide el
        alimentador, los vecinos de sus maniobras y las cargas nuevas): las de los demás alimentadores del mapa, salvo
        las del alimentador, de los vecinos de sus maniobras, de los alimentadores de sus obras y de las k cargas nuevas.
        Una barra que no está en el mapa se juzga siempre: las que crea la variación de una carga nueva al conectarse
        (``NODE_SEN0001`` y la de su SED en LL202, 2026-11-27) no están en ``barras_media`` y DIgSILENT las mide.
        ``None`` (la red entera) sin el mapa, sin alimentador o si alguno de los suyos no está en el mapa: nunca se
        juzga menos de lo que mide DIgSILENT."""
        mapa = self.barras_alimentador
        if not mapa or alimentador is None:
            return None
        suyos = {str(alimentador)} | {str(o.get(x)) for o in obras for x in ('vecino', 'alimentador') if o.get(x)}
        if any(f not in mapa for f in suyos):
            return None
        medidas = {str(b) for f in suyos for b in mapa[f] or ()}
        for c in self.activas(k):
            medidas.add(nombre_corto(str(c['nodo'])))
            if c.get('barra'):
                medidas.add(str(c['barra']))
        return {str(b) for f, bs in mapa.items() if f not in suyos for b in bs or ()} - medidas

    def _creadas_por_cargas(self) -> set[str]:
        """082:RF-117: las barras que crea la variación de cada carga nueva al conectarse (su ramal y su SED, del nodo de
        la carga hasta su barra de media, sin ella): en DIgSILENT no existen en «Sin proyecto».

        LL202 (2026-11-27), AL105 (2026-12-03), CA101 y CHN102 (2026-11-05): el oráculo las tenía, sin carga, en su «sin»
        y daba «NODE_SEN0001 sale de los límites: 0,993 → 0,940» donde DIgSILENT, que no las tiene sin la carga, aceptaba
        la variante. Si desde el nodo se llega a una fuente o a más de ``MAX_BARRAS_DE_CARGA`` barras sin pasar por la de
        media, el ramal no es solo de la carga y no se cuenta."""
        if getattr(self, '_creadas', None) is not None:
            return self._creadas
        vecinos: dict[str, list[str]] = {}
        for r in self._ramas:
            a, b = str(r.get('desde')), str(r.get('hasta'))
            vecinos.setdefault(a, []).append(b)
            vecinos.setdefault(b, []).append(a)
        creadas: set[str] = set()
        for c in self.nuevas:
            # La barra de media que crea la carga al partir un tramo tampoco existe sin ella: la de su alimentador se
            # juzga como barra de la carga y la de otro alimentador, en DIgSILENT, no se juzga (AL105, Pisco 2026-12-03:
            # «NODE_T_… sale de los límites: 1,016 → 0,887», la barra que creó la carga de SI112).
            if str(c.get('barra') or '').startswith(PREFIJO_BARRA_DE_CARGA):
                creadas.add(str(c['barra']))
            inicio, media = str(c.get('nodo')), self.nodo_de.get(str(c.get('barra') or ''))
            if media is None or inicio == media or inicio not in self._nodos:
                continue
            vistos, pila, propio = {inicio}, [inicio], True
            while pila:
                u = pila.pop()
                if self._nodos.get(u, {}).get('fuente') or len(vistos) > MAX_BARRAS_DE_CARGA:
                    propio = False
                    break
                for w in vecinos.get(u, []):
                    if w != media and w not in vistos:
                        vistos.add(w)
                        pila.append(w)
            if propio:
                creadas |= {nombre_corto(n) for n in vistos}
        self._creadas = creadas
        return creadas

    def _sin_lo_creado(self, sin: Mapping[str, Any]) -> dict[str, Any]:
        """082:RF-117: el «sin» del criterio sin las barras ni los tramos que crean las cargas nuevas."""
        creadas = self._creadas_por_cargas()
        if not creadas:
            return dict(sin)
        return {**sin, 'u': {b: x for b, x in (sin.get('u') or {}).items() if b not in creadas},
                'carga': {t: x for t, x in (sin.get('carga') or {}).items()
                          if not (self._extremos.get(t, set()) & creadas)}}

    def _solo(self, medida: Mapping[str, Any], fuera: set[str] | None) -> dict[str, Any]:
        """082:RF-116: la medida sin las barras ``fuera`` ni los tramos con sus dos extremos en ellas; ``None``, entera."""
        if not fuera:
            return dict(medida)
        return {**medida, 'u': {b: x for b, x in (medida.get('u') or {}).items() if b not in fuera},
                'carga': {t: x for t, x in (medida.get('carga') or {}).items()
                          if not (self._extremos.get(t) and self._extremos[t] <= fuera)}}

    def _media_de_baja(self) -> dict[str, str]:
        """042:RF-191, 082:RF-126: barra de baja (nombre corto) → la de media de su SED, la de alta de su transformador,
        como ``obras_pf._media_de``."""
        if getattr(self, '_media_de', None) is not None:
            return self._media_de
        out: dict[str, str] = {}
        for r in self._ramas:
            if r.get('clase') != 'ElmTr2':
                continue
            a, b = str(r.get('desde')), str(r.get('hasta'))
            ka, kb = (float((self._nodos.get(x) or {}).get('kv') or 0.0) for x in (a, b))
            alta, baja = (a, b) if ka >= kb else (b, a)
            if max(ka, kb) >= KV_MEDIA_MIN > min(ka, kb):
                out.setdefault(nombre_corto(baja), nombre_corto(alta))
        self._media_de = out
        return out

    def _con_barras_de_carga(self, medida: Mapping[str, Any], barras: Sequence[str]) -> dict[str, Any]:
        """042:RF-191, 082:RF-126: la barra de una carga nueva que está en baja (una ampliación colgada de la barra de baja
        de su SED, 040:RF-4) se juzga con la tensión de la de media de esa SED, con el nombre de la de baja; ninguna barra
        de baja se juzga por sí misma (la baja tensión solo informa). Antes quedaba sin tensión en el oráculo, que mide
        solo media, y el criterio decía «la carga nueva en … queda a ? p.u.»: no cumple sin haberla juzgado."""
        u = medida.get('u') or {}
        media = self._media_de_baja()
        faltan = {b: media[b] for b in barras if b not in u and b in media and media[b] in u}
        if not faltan:
            return dict(medida)
        return {**medida, 'u': {**u, **{b: u[m] for b, m in faltan.items()}}}

    def _suyos(self, obras: Sequence[Mapping[str, Any]], alimentador: str | None) -> set[str] | None:
        """082:RF-125: los alimentadores cuyas cargas escala un sorteo: el evaluado y los de sus obras (el vecino de una
        maniobra), como el ``feeders`` del plan de ``obras_pf.py`` ([f] + vecinos). ``None``: todos."""
        if alimentador is None:
            return None
        return {str(alimentador)} | {str(o.get(x)) for o in obras for x in ('vecino', 'alimentador') if o.get(x)}

    @staticmethod
    def _factor_de_sorteo(factor: float | Mapping[str, float], suyos: set[str] | None) -> float | Mapping[str, float]:
        """082:RF-125: el factor de un sorteo limitado a los alimentadores que se escalan (``_Sorteo.escalar``: los demás,
        a su máxima). Un número se deja como está."""
        if not isinstance(factor, Mapping) or suyos is None:
            return factor
        return {str(g): float(x) for g, x in factor.items() if str(g) in suyos}

    def _sin_bancos_de(self, alimentador: str) -> 'Oraculo':
        """073:RF-43: el mismo oráculo con los bancos de ``alimentador`` desconectados (su carga, la bruta de siempre)."""
        guardados = self.__dict__.setdefault('_sin_bancos', {})
        if alimentador in guardados:
            return guardados[alimentador]
        de = self._alimentador_de_nodos()
        sub = type(self).__new__(type(self))
        sub.__dict__.update(self.__dict__)
        sub._nodos = {n: ({**d, 'q_mvar': float(d.get('q_mvar') or 0.0) + float(d.get('banco_q_mvar') or 0.0),
                           'banco_q_mvar': 0.0, 'banco_p_mw': 0.0}
                          if d.get('banco_q_mvar') and de.get(n) == str(alimentador) else d)
                      for n, d in self._nodos.items()}
        sub._sistemas, sub._no_modelado, sub._sin_bancos = OrderedDict(), {}, {}
        sub.bancos_automaticos = frozenset()
        guardados[alimentador] = sub
        return sub

    def en_valle(self, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros, valle: Mapping[str, Any] | None,
                 alimentador: str | None = None, *, absoluto: bool = False,
                 con_bancos: bool | None = None) -> dict[str, Any]:
        """La variante en cada punto de valle, con el criterio de siempre (073:RF-17, RF-23, RF-30).

        Sin las cargas nuevas y con ellas (RF-39): pueden ingresar en cualquier momento, y sin ellas es
        el peor caso para la sobretensión. Tiene que cumplir en los dos. Sin puntos, ``valle`` es
        ``None``: no comprobado, nunca «cumple» (RF-24, RF-31). ``absoluto``: ver :meth:`evaluar` (082:RF-129).

        082:RF-138: solo con bancos, como ``obras_pf.con_bancos``; sin ninguna obra se mide la red que hay. ``con_bancos``
        lo da quien ya los quitó de ``obras`` porque se desconectan en el valle.
        """
        # 082:RF-138: Chincha (2026-12-17): una terna y dos secciones con regulador cumplían en DIgSILENT, que desde la
        # 042:RF-120 no las mide en valle, y el oráculo las rechazaba por 1,0506 p.u. en valle.
        if con_bancos is None:
            con_bancos = any(o.get('clase') == 'condensador' for o in obras)
        if obras and not con_bancos:
            return sin_comprobar(MOTIVO_SIN_BANCOS)
        # 073:RF-43 (usuario, Chincha 2026-12-14): en el alimentador que el perfil pone en ``bancos_automaticos_en_valle``
        # los bancos, los de la calibración y los nuevos, se desconectan en el valle. CA101 quedaba a 1,076 p.u. a demanda
        # media con sus 4 bancos de calibración fijos y la tensión de la máxima en la SET, y el valle rechazaba todo banco y
        # hasta la sección escalonada. Así, la obra se juzga en la máxima y el valle sin bancos.
        if sin_valle(alimentador):                                                                  # 073:RF-44
            return sin_comprobar(MOTIVO_SIN_VALLE)
        if alimentador is not None and str(alimentador) in bancos_automaticos_en_valle(self):
            return self._sin_bancos_de(str(alimentador)).en_valle(
                [o for o in obras if o.get('clase') != 'condensador'], k, p, valle, alimentador, absoluto=absoluto,
                con_bancos=True)
        out = sin_comprobar((valle or {}).get('motivo'))
        hay_nuevas = bool(self.activas(k, alimentador))
        juzgadas = self._fuera_de_lo_medido(obras, k, alimentador)                                  # 082:RF-116
        for pt in (valle or {}).get('puntos') or []:
            fp, fq = float(pt['factor_p']), pt.get('factor_q')
            sin = self.medir([], 0, fp, factor_q=fq)
            for caso, factor_nuevas in CASOS_CARGAS:
                if factor_nuevas and not hay_nuevas:
                    continue
                con = self.medir(obras, k, fp, alimentador, factor_q=fq, factor_nuevas=factor_nuevas)
                # Sin las cargas nuevas no hay barra suya que juzgar: las demás, como en «Sin proyecto».
                barras = self.barras_de(k, alimentador) if factor_nuevas else []
                # 042:RF-191, 082:RF-126: la barra de baja de una carga nueva, con la de media de su SED.
                ok, motivos = cumple(
                    self._solo(self._sin_lo_creado(self._con_barras_de_carga(sin.para_criterio(), barras)), juzgadas),
                    self._solo(self._con_barras_de_carga(con.para_criterio(), barras), juzgadas), barras, p,
                    absoluto=absoluto)
                anotar_punto(out, pt, caso, ok, motivos, con.u)
        return out

    def evaluar(self, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros,
                factores: Sequence[float] = (), alimentador: str | None = None,
                valle: Mapping[str, Any] | None = None, *, absoluto: bool = False,
                bayesiana: bool = False) -> dict[str, Any]:
        """Si la variante cumple con k cargas en la máxima, en qué fracción de los sorteos
        (025:RF-50, RF-52b) y en valle (073:RF-17), en la forma de ``escalera_optima.elegir``.

        082:RF-128: ``bayesiana`` es la ``parada_bayesiana`` del plan de DIgSILENT (087:RF-8): los sorteos se cortan a
        favor con la misma certeza. 082:RF-129: ``absoluto`` es su ``objetivo_absoluto`` (098:RF-60): lo que ya viola y
        sigue violando también rechaza. IN113 (Ica, 2026-12-12): DIgSILENT, desde sus obras, la rechazaba por «sigue sobre
        su límite» y el oráculo, que la juzgaba frente a «Sin proyecto», la daba por buena."""
        barras = self.barras_de(k, alimentador)
        con = self.medir(obras, k, 1.0, alimentador)
        sin = self.medir([], 0)
        juzgadas = self._fuera_de_lo_medido(obras, k, alimentador)                                  # 082:RF-116

        def criterios(s: Medida, c: Medida) -> tuple[dict[str, Any], dict[str, Any]]:
            # 082:RF-117: sin las barras que crean las cargas nuevas, que en DIgSILENT no existen en «Sin proyecto»;
            # 042:RF-191, 082:RF-126: la barra de baja de una carga nueva, con la de media de su SED.
            return (self._solo(self._sin_lo_creado(self._con_barras_de_carga(s.para_criterio(), barras)), juzgadas),
                    self._solo(self._con_barras_de_carga(c.para_criterio(), barras), juzgadas))

        def juzgar(s: Medida, c: Medida) -> tuple[bool, list[str]]:
            return cumple(*criterios(s, c), barras, p, absoluto=absoluto)                       # 082:RF-129

        def seguro(s: Medida, c: Medida) -> bool:
            return cumple_con_margen(*criterios(s, c), barras, p, absoluto=absoluto)            # 082:RF-133

        ok, motivos = juzgar(sin, con)
        dudosa = ok and not seguro(sin, con)
        # 082:RF-111: lo que el oráculo no pudo aplicar no se mide como DIgSILENT: la falta de un dato no es un «cumple».
        faltan = self.no_modelado(obras)
        if faltan:
            ok, motivos = False, [f'el oráculo no puede modelar la variante: {faltan[0]}', *motivos][:5]
        # 082:RF-146: y la decide DIgSILENT: un «no cumple» del oráculo sin la obra puesta no dice nada de la obra.
        dudosa = dudosa or bool(faltan)
        fraccion, medidos, fallidos = None, None, []
        if ok and factores and all(isinstance(f, Mapping) for f in factores):
            # 118:RF-2: los sorteos con el factor de cada alimentador del plan, como ``obras_pf._Sorteo.escalar``; los
            # demás en su máxima. El 15-12, 39 falsos factibles por «sorteos» venían de escalar toda la red con un
            # factor del sorteo y no solo los alimentadores que DIgSILENT escala.
            plan = sorted({str(x) for f in factores for x in f})
            j = sorteos_como_digsilent(self, obras, k, p, [{'factores': dict(f)} for f in factores], plan,
                                       alimentador, bayesiana=bayesiana, absoluto=absoluto)
            fraccion, medidos = j['fraccion'], j['sorteos_usados']
            fallidos = [{'sorteo': i, 'factores': dict(factores[i]), 'motivos': j['motivos'].get(i, [])[:3]}
                        for i in j['fallidos']]
            # 082:RF-133, RF-142: la fracción en el peor caso, sobre lo ya medido: sin flujos nuevos.
            dudosa = dudosa or bool(j['cumple'] and medidos and j['seguros'] / medidos < p.cumplimiento)
        elif ok and factores:
            # 082:RF-125: cada sorteo con el factor de cada alimentador que se mide, como ``obras_pf._Sorteo.escalar``,
            # el mismo en «sin» y en «con».
            suyos = self._suyos(obras, alimentador)
            de_sorteo = [self._factor_de_sorteo(f, suyos) for f in factores]
            # 082:RF-25: los sorteos son la misma red con otra demanda: en un lote, no uno a uno.
            # El ``dict`` vacío del final: el factor de un sorteo también es un ``dict`` y no son los ``kw`` del pedido.
            medidas = self.medir_lote([x for f in de_sorteo
                                       for x in ((obras, k, f, alimentador, {}), ([], 0, f, None, {}))])
            resultados = []
            for i, f in enumerate(factores):
                bien, por_que = juzgar(medidas[2 * i + 1], medidas[2 * i])
                resultados.append(bien)
                if not bien:
                    fallidos.append({'sorteo': i, 'factores': dict(f) if isinstance(f, Mapping) else float(f),
                                     'motivos': list(por_que)[:3]})
            # 082:RF-127: la fracción con la regla de dos etapas de DIgSILENT (042:RF-87), no la de todos los sorteos.
            fraccion, medidos = fraccion_por_etapas(resultados, p, bayesiana=bayesiana)                # 082:RF-128
            fallidos = [x for x in fallidos if x['sorteo'] < medidos]
            if not dudosa and fraccion >= p.cumplimiento:
                # 082:RF-133: la fracción también en el peor caso; solo se juzga lo que ya cumple, sin flujos nuevos.
                # PE104 (2026-12-15): el oráculo cumplía en sus sorteos y DIgSILENT en el 91 %, por sorteos al borde.
                seguros = [bien and seguro(medidas[2 * i + 1], medidas[2 * i]) for i, bien in enumerate(resultados)]
                dudosa = fraccion_por_etapas(seguros, p, bayesiana=bayesiana)[0] < p.cumplimiento
        # 087:RF-69: Pisco (2026-12-03), la ``v_min`` guardada era la de todo el sistema y no explicaba el rechazo: el
        # criterio juzga las barras de las cargas nuevas, y su mínima va aparte.
        u_con = self._con_barras_de_carga(con.para_criterio(), barras)['u']
        juzgadas = [u_con[b] for b in barras if b in u_con]
        return {'maxima': ok, 'fraccion': fraccion, 'motivos': motivos,
                'sorteos_medidos': medidos, 'sorteos_fallidos': fallidos,                              # 082:RF-127
                'clases_fallidas': _clases_fallidas(fallidos),                                         # 118:RF-2
                'dudosa': bool(dudosa),                                                                # 082:RF-133
                'carga_max': max(con.carga.values(), default=None),                                    # 082:RF-135
                'perdidas_kw': con.perdidas_kw, 'v_min': con.v_min, 'aproximada': con.aproximada,
                'v_min_juzgadas': min(juzgadas) if juzgadas else None,
                **self.en_valle(obras, k, p, valle, alimentador, absoluto=absoluto)}

    def evaluar_lote(self, variantes: Sequence[Sequence[Mapping[str, Any]]], k: int, p: Parametros,
                     factores: Sequence[float] = (), alimentador: str | None = None,
                     valle: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """118:RF-12: lo de :meth:`evaluar` para todas las variantes de una generación de la búsqueda global.

        La máxima de todas va en un ``medir_lote`` y los sorteos de las que cumplen en otro: las variantes que solo
        difieren en bancos son la misma red con otra demanda (el banco va en ``s``) y power-grid-model las resuelve de una
        vez; las de sección o terna son otra red cada una y se agrupan solas por red. El juicio es el mismo de
        :meth:`evaluar`, variante a variante, para que la búsqueda y la escalera digan lo mismo de una misma variante.
        """
        variantes = [list(v) for v in variantes]
        if not variantes:
            return []
        barras = self.barras_de(k, alimentador)
        sin = self.medir([], 0)
        base_sin = self._sin_lo_creado(sin.para_criterio())
        cons = self.medir_lote([(v, k, 1.0, alimentador) for v in variantes])
        juicio = []
        for obras, con in zip(variantes, cons, strict=True):
            juzgadas = self._fuera_de_lo_medido(obras, k, alimentador)
            ok, motivos = cumple(self._solo(base_sin, juzgadas), self._solo(con.para_criterio(), juzgadas), barras, p)
            faltan = self.no_modelado(obras)
            if faltan:
                ok, motivos = False, [f'el oráculo no puede modelar la variante: {faltan[0]}', *motivos][:5]
            juicio.append((juzgadas, ok, motivos))
        fracciones: list[float | None] = [None] * len(variantes)
        if factores:
            pedidos, de_quien = [], []
            for i, (obras, (_, ok, _)) in enumerate(zip(variantes, juicio, strict=True)):
                if ok:
                    # Chincha (2026-12-16): con el factor de cada sorteo por alimentador (un ``dict``), ``([], 0, f)``
                    # dejaba ese ``dict`` al final y ``medir_lote`` lo tomaba por los ``kwargs``: «_pedido() got an
                    # unexpected keyword argument 'CA101'», y la búsqueda en sombra caía en cada «Con proyecto». El
                    # alimentador explícito (``None``) cierra el pedido.
                    pedidos += [(obras, k, f, alimentador) for f in factores]
                    de_quien.append(i)
            # 082:RF-140: sin obras, la misma red en cada sorteo para todas las variantes: se mide una vez.
            sin_f = self.medir_lote([([], 0, f, None) for f in factores]) if pedidos else []
            medidas = self.medir_lote(pedidos) if pedidos else []
            n = len(factores)
            for j, i in enumerate(de_quien):
                juzgadas = juicio[i][0]
                bloque = medidas[n * j: n * (j + 1)]
                buenos = sum(cumple(self._solo(self._sin_lo_creado(sin_f[s].para_criterio()), juzgadas),
                                    self._solo(bloque[s].para_criterio(), juzgadas), barras, p)[0]
                             for s in range(n))
                fracciones[i] = buenos / n
        out = []
        for obras, con, (_, ok, motivos), fraccion in zip(variantes, cons, juicio, fracciones, strict=True):
            vj = [con.u[b] for b in barras if b in con.u]
            out.append({'maxima': ok, 'fraccion': fraccion, 'motivos': motivos,
                        'perdidas_kw': con.perdidas_kw, 'v_min': con.v_min, 'aproximada': con.aproximada,
                        'v_min_juzgadas': min(vj) if vj else None,
                        **self.en_valle(obras, k, p, valle, alimentador)})
        return out


#: 082:RF-24: las demandas cuya tensión de la SET se guarda por alimentador (la máxima, los sorteos y el valle, con y sin
#: las cargas nuevas): un alimentador pide unas decenas, y una variante nueva no añade ninguna.
MAX_TENSIONES_SET = 4096


class OraculoDeAlimentador(Oraculo):
    """082:RF-24, RF-26, RF-27: el oráculo de un alimentador, resuelto solo en su subred con una fuente equivalente en la
    barra de su SET.

    La tensión de esa fuente es la que da el sistema entero en esa barra con la misma demanda y las cargas nuevas de todos
    los alimentadores (las de los demás bajan la SET compartida, 087:RF-60): un flujo del sistema por demanda, compartido
    por todas las variantes del alimentador, y cada variante en una red de decenas o centenares de barras en vez de
    miles. Pisco (2026-12-06): 0,018–0,030 s por variante con el sistema entero, 0,000–0,004 s con su subred, con
    3·10⁻¹¹ p.u. de diferencia con la tensión del sistema (``digital_twin/subred.py``, 082:RF-64).

    Lo que no cabe en la subred (una maniobra con otro alimentador, un tramo o una barra de fuera) se mide con el sistema
    entero, como antes. La corrección con lo medido en DIgSILENT (098:RF-30) se calcula en la subred con su propio flujo
    (082:RF-27).
    """

    def __init__(self, padre: Oraculo, corte: Any) -> None:
        from .digital_twin.subred import subred

        self._padre, self.corte = padre, corte
        self._tensiones_set: OrderedDict = OrderedDict()
        v = self.tension_de_su_set(len(padre.nuevas), 1.0, None, 1.0) or 1.0
        super().__init__(subred(padre.grafo, corte, v), padre.nuevas, padre.tipos, padre.exponente, padre.pinn,
                         motor_fases=padre.motor_fases, barras_alimentador=padre.barras_alimentador)   # 082:RF-116
        self._flujos = padre._flujos                                                    # 082:RF-16

    # ------------------------------------------------------------------ la fuente equivalente
    def tension_de_su_set(self, k: int, factor: float | Mapping[str, float] = 1.0, factor_q: float | None = None,
                          factor_nuevas: float = 1.0) -> float | None:
        """La tensión del sistema entero en la barra de la SET con esa demanda y las ``k`` cargas nuevas de todos, sin
        obras; ``None`` si el sistema no converge (entonces se mide con él)."""
        # 082:RF-125: un sorteo trae el factor de cada alimentador; la clave, ordenada para que sea la misma.
        def fijo(x):
            return tuple(sorted((str(a), float(b)) for a, b in x.items())) if isinstance(x, Mapping) else float(x)

        clave = (int(k), fijo(factor), None if factor_q is None else fijo(factor_q), float(factor_nuevas))
        if clave in self._tensiones_set:
            self._tensiones_set.move_to_end(clave)
            return self._tensiones_set[clave]
        padre = self._padre
        # 082:RF-132 (Chincha, 2026-12-13: «el oráculo ya debió terminar, más rápido»): un flujo del sistema da la tensión
        # de todas las SET; se guarda en el oráculo del sistema para todos sus alimentadores. Cada alimentador repetía el
        # mismo flujo del sistema (0,6 s) por cada demanda sorteada: 1292 flujos en 953 s para seis alimentadores.
        comun = _tensiones_del_sistema(padre)
        clave_sistema = (frozenset(str(c.get('variacion')) for c in padre.nuevas), float(padre.exponente), clave)
        if clave_sistema in comun and self.corte.barra in comun[clave_sistema]:
            comun.move_to_end(clave_sistema)
            v = comun[clave_sistema][self.corte.barra]
        else:
            m, sis, _ramas, s, existente = padre._pedido([], k, factor, None, factor_q=factor_q,
                                                        factor_nuevas=factor_nuevas)
            padre._contar()
            sol = resolver_red(sis, s, exponente=padre.exponente, s_patron=existente, motor=padre.motor_fases)
            barras = set(getattr(padre, '_barras_de_set', ()) or ()) | {self.corte.barra}
            tensiones = {}
            for b in barras:
                vb = (float(sol.v[m.ids.index(b)]) if sol.convergio and b in m.ids else None)
                tensiones[b] = vb if vb is not None and vb > 1e-3 else None
            comun[clave_sistema] = tensiones
            while len(comun) > MAX_TENSIONES_SET:
                comun.popitem(last=False)
            v = tensiones[self.corte.barra]
        self._tensiones_set[clave] = v
        while len(self._tensiones_set) > MAX_TENSIONES_SET:
            self._tensiones_set.popitem(last=False)
        return v

    def cabe(self, obras: Sequence[Mapping[str, Any]]) -> bool:
        """Si todas las obras están dentro de la subred; una maniobra une con otro alimentador y no cabe nunca."""
        for o in obras:
            clase = o.get('clase')
            if clase == 'maniobra':
                return False
            if clase in ('enlace', 'migracion'):
                return False                       # 087:RF-110: une con otro alimentador: el sistema entero
            nombres = ([*map(str, o.get('tramos') or [])] if clase in ('terna', 'seccion')
                       else [str(o.get('tramo'))] if clase == 'regulador'
                       else [str(o.get('transformador'))] if clase == 'transformador' else [])
            if any(n not in self.rama_de for n in nombres):
                return False
            if clase == 'condensador' and str(o.get('barra')) not in self.nodo_de:
                return False
            if clase == 'linea_nueva' and (                                                       # 087:RF-110
                    any(nombre_corto(str(o.get(x) or '')) not in self.nodo_de for x in ('desde', 'hasta'))
                    or any(nombre_corto(str(n)) not in self.rama_de for n in o.get('abrir') or ())):
                return False                       # con otro alimentador o con otra SET: el sistema entero
        return True

    def no_modelado(self, obras: Sequence[Mapping[str, Any]]) -> list[str]:
        """082:RF-111: lo que no cabe en la subred se mide con el sistema entero, y es él quien dice qué no aplicó."""
        return super().no_modelado(obras) if self.cabe(obras) else self._padre.no_modelado(obras)

    # ------------------------------------------------------------------ el juicio, con una sola red
    def evaluar(self, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros,
                factores: Sequence[float] = (), alimentador: str | None = None,
                valle: Mapping[str, Any] | None = None, *, absoluto: bool = False,
                bayesiana: bool = False) -> dict[str, Any]:
        """082:RF-144: lo que no cabe en la subred lo juzga entero el oráculo del sistema: su «sin» y su «con» son la misma
        red. El 2026-12-29, con el «sin» de la subred y el «con» del sistema, los tramos de otro alimentador, que ya
        estaban al 114 %, contaban como «pasa al 114 %» de la obra, y 15 de 15 variantes que DIgSILENT dio por buenas
        salían rechazadas."""
        juez = super() if self.cabe(obras) else self._padre
        return juez.evaluar(obras, k, p, factores, alimentador, valle, absoluto=absoluto, bayesiana=bayesiana)

    def evaluar_lote(self, variantes: Sequence[Sequence[Mapping[str, Any]]], k: int, p: Parametros,
                     factores: Sequence[float] = (), alimentador: str | None = None,
                     valle: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """082:RF-144: cada variante con su red, como :meth:`evaluar`, y en el orden en que llegan."""
        variantes = [list(v) for v in variantes]
        dentro = [self.cabe(v) for v in variantes]
        suyas = iter(super().evaluar_lote([v for v, c in zip(variantes, dentro, strict=True) if c], k, p, factores,
                                          alimentador, valle))
        del_sistema = iter(self._padre.evaluar_lote([v for v, c in zip(variantes, dentro, strict=True) if not c], k, p,
                                                    factores, alimentador, valle))
        return [next(suyas if c else del_sistema) for c in dentro]

    def en_valle(self, obras: Sequence[Mapping[str, Any]], *args: Any, **kwargs: Any) -> dict[str, Any]:
        """082:RF-144: el valle, con la misma red que la máxima."""
        return (super() if self.cabe(obras) else self._padre).en_valle(obras, *args, **kwargs)

    # ------------------------------------------------------------------ el flujo de la subred
    def medir(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float | Mapping[str, float] = 1.0,
              alimentador: str | None = None, *, factor_q: float | None = None,
              factor_nuevas: float = 1.0) -> Medida:
        v = self.tension_de_su_set(k, factor, factor_q, factor_nuevas) if self.cabe(obras) else None
        if v is None:
            return self._padre.medir(obras, k, factor, alimentador, factor_q=factor_q, factor_nuevas=factor_nuevas)
        m, sis, ramas, s, existente = self._pedido(obras, k, factor, alimentador, factor_q=factor_q,
                                                   factor_nuevas=factor_nuevas)
        self._contar()
        i_set = m.ids.index(self.corte.barra)
        consigna = np.array([v if int(i) == i_set else float(m.x[int(i), 4]) for i in sis._fuentes_orig])
        sol = resolver_red(sis, s, exponente=self.exponente, s_patron=existente, consigna=consigna,
                           motor=self.motor_fases)
        return self._medida(obras, m, ramas, s, sol)

    def medir_lote(self, pedidos: Sequence[tuple]) -> list[Medida]:
        """Uno a uno: cada demanda lleva su propia tensión de la SET, y la subred es pequeña (082:RF-25)."""
        out = []
        for p in pedidos:
            args, kw = (p[:-1], p[-1]) if p and isinstance(p[-1], Mapping) else (p, {})
            out.append(self.medir(*args, **kw))
        return out

    def con_set_nueva(self, ramas: Sequence[Mapping[str, Any]], kv: float) -> 'Oraculo':
        """La SET nueva toma carga de varios alimentadores: con el sistema entero."""
        return self._padre.con_set_nueva(ramas, kv)


def _tensiones_del_sistema(padre: Oraculo) -> OrderedDict:
    """082:RF-132: por demanda, la tensión de cada SET con el sistema entero, compartida por todos sus alimentadores."""
    comun = padre.__dict__.get('_tensiones_sistema')
    if comun is None:
        comun = padre.__dict__['_tensiones_sistema'] = OrderedDict()
    return comun


def _cortes_o_ninguno(oraculo: Oraculo) -> list[Any]:
    """Los cortes del grafo del oráculo (082:RF-24); ninguno si el grafo no deja cortarlo. 082:RF-132: el oráculo del
    sistema recuerda las barras de sus SET, para que cada flujo del sistema guarde la tensión de todas a la vez."""
    from .digital_twin.subred import cortes

    try:
        hallados = cortes(oraculo.grafo)
    except (ImportError, KeyError, ValueError):
        return []
    oraculo.__dict__['_barras_de_set'] = frozenset(c.barra for c in hallados)
    _tensiones_del_sistema(oraculo)   # creada antes de las copias de _con_solo, para que todas la compartan
    return hallados


def oraculo_de_alimentador(oraculo: Oraculo, alimentador: str, cortes_del_grafo: Sequence[Any] | None = None) -> Oraculo:
    """082:RF-24: el oráculo de la subred de ``alimentador`` (la de la SET de la que cuelgan sus cargas nuevas); el del
    sistema entero si sus cargas no caen en un solo corte, si no tiene cargas o si el grafo no deja cortarlo."""
    nodos = {str(c['nodo']) for c in oraculo.activas(len(oraculo.nuevas), alimentador)}
    if not nodos or isinstance(oraculo, OraculoDeAlimentador):
        return oraculo
    if cortes_del_grafo is None:
        cortes_del_grafo = _cortes_o_ninguno(oraculo)
    suyos = [c for c in cortes_del_grafo if nodos <= set(c.nodos)]
    if len(suyos) != 1:
        return oraculo
    try:
        return OraculoDeAlimentador(oraculo, suyos[0])
    except (KeyError, ValueError):
        return oraculo


def _aguas_abajo(m, a: int, b: int) -> np.ndarray:
    """Las barras a las que se llega desde ``b`` sin pasar por ``a`` (el lado del tramo)."""
    vecinos: dict[int, list[int]] = {}
    for u, w in zip(m.aristas[0], m.aristas[1], strict=True):
        vecinos.setdefault(int(u), []).append(int(w))
    vistos, pila = {b}, [b]
    while pila:
        u = pila.pop()
        for w in vecinos.get(u, []):
            if w != a and w not in vistos:
                vistos.add(w)
                pila.append(w)
    return np.array(sorted(vistos), dtype=np.int64)


# =========================================================================== RF-14: Markov
def _uniformes(n: int, semilla: int, secuencia: str) -> Callable[[], float]:
    """118:RF-17: los números en [0, 1) que mueven la cadena, en el orden en que se piden.

    «sobol»: una secuencia de Sobol aleatorizada de dos dimensiones (la transición y el instante de cada sorteo), con la
    semilla del trabajo; cubre el año con menos huecos que los sorteos simples para el mismo número de sorteos (QMC
    dirigida por una sucesión completamente uniforme, como en Owen y Tribble para cadenas de Markov). «aleatorio»: los de
    siempre, para reproducir lo ya medido."""
    if secuencia == 'sobol':
        from scipy.stats import qmc

        # Una potencia de 2 de puntos (la que conserva las propiedades de Sobol) que alcance para n + 1 sorteos de dos
        # números; el arranque de la cadena gasta uno más.
        m = max(1, math.ceil(math.log2(max(int(n), 1) + 1)))
        puntos = iter(qmc.Sobol(d=2, scramble=True, seed=int(semilla)).random_base2(m).ravel().tolist())
        resto = random.Random(semilla)                # nunca se agota antes, pero sin excepción si cambia n

        def siguiente() -> float:
            u = next(puntos, None)
            return resto.random() if u is None else u
        return siguiente
    return random.Random(semilla).random


def _elegir(u: float, pesos: Sequence[float]) -> int:
    """El índice cuyo tramo acumulado contiene ``u``, como ``random.choices`` con un uniforme dado."""
    total = float(sum(pesos)) or 1.0
    acum = 0.0
    for i, w in enumerate(pesos):
        acum += float(w) / total
        if u < acum:
            return i
    return len(pesos) - 1


def sorteos_markov(curva: Sequence[tuple[Any, Mapping[str, float]]], maximas: Mapping[str, float],
                   n: int, semilla: int, niveles: int = NIVELES_MARKOV, secuencia: str = 'aleatorio') -> dict[str, Any]:
    """``n`` instantes de una cadena de Markov de la curva de cabecera del año (RF-14).

    Los estados son niveles de la demanda total (por cuantiles), la transición se cuenta entre
    instantes consecutivos y la cadena arranca de su distribución estacionaria. Cada sorteo es
    un instante real de su nivel, con el factor de cada alimentador como en
    ``escalera_optima.sorteos``. Con la misma semilla, lo mismo. ``secuencia`` «sobol» (118:RF-17) mueve la misma
    cadena con una secuencia de baja discrepancia.
    """
    puntos = [(t, {f: float(kw) / float(maximas[f]) for f, kw in por.items()
                   if f in maximas and maximas[f] and kw is not None and math.isfinite(float(kw))})
              for t, por in curva]
    puntos = [(t, fs) for t, fs in puntos if set(fs) == set(maximas)]
    if not puntos:
        raise ValueError('la curva de cabecera no tiene ningún instante con todos los alimentadores')
    total = np.array([sum(fs.values()) for _, fs in puntos])
    niveles = max(1, min(int(niveles), len(set(total.round(9)))))
    cortes = np.quantile(total, np.linspace(0, 1, niveles + 1)[1:-1]) if niveles > 1 else np.array([])
    estado = np.searchsorted(cortes, total, side='right')
    p = np.zeros((niveles, niveles))
    for a, b in zip(estado[:-1], estado[1:], strict=True):
        p[a, b] += 1
    for i in range(niveles):                         # un nivel sin salida se queda en sí mismo
        p[i] = p[i] / p[i].sum() if p[i].sum() else np.eye(niveles)[i]
    valores, vectores = np.linalg.eig(p.T)
    pi = np.real(vectores[:, int(np.argmin(np.abs(valores - 1.0)))])
    pi = np.abs(pi) / np.abs(pi).sum()
    por_estado = {i: [j for j, e in enumerate(estado) if e == i] for i in range(niveles)}
    out = []
    if secuencia == 'sobol':
        # El arranque sale aparte para que cada punto de Sobol sea un sorteo entero: su primera dimensión elige el
        # instante dentro del nivel y la segunda la transición; así la pareja conserva la baja discrepancia.
        u = _uniformes(n, semilla, 'sobol')
        e = _elegir(random.Random(semilla).random(), pi.tolist())
        for _ in range(int(n)):
            lista = por_estado[e] or list(range(len(puntos)))
            j = lista[min(int(u() * len(lista)), len(lista) - 1)]
            out.append({'instante': str(puntos[j][0]), 'factores': puntos[j][1], 'nivel': int(e)})
            e = _elegir(u(), p[e].tolist())
    else:
        # «aleatorio» queda como estaba: lo ya medido en DIgSILENT con una semilla se reproduce igual.
        rng = random.Random(semilla)
        e = rng.choices(range(niveles), weights=pi.tolist())[0]
        for _ in range(int(n)):
            j = rng.choice(por_estado[e]) if por_estado[e] else rng.randrange(len(puntos))
            out.append({'instante': str(puntos[j][0]), 'factores': puntos[j][1], 'nivel': int(e)})
            e = rng.choices(range(niveles), weights=p[e].tolist())[0]
    return {'sorteos': out, 'transicion': p.round(6).tolist(),
            'estacionaria': [float(x) for x in pi.round(6)], 'niveles': niveles}


# =========================================================================== RF-15: Shapley
def reparto_shapley(cargas: Sequence[str], costo_de_grupo: Callable[[frozenset[str]], float | None],
                    semilla: int, permutaciones: int = PERMUTACIONES_SHAPLEY) -> dict[str, Any]:
    """El costo de la obra repartido entre las cargas por su valor de Shapley (RF-15, RF-16).

    ``costo_de_grupo``: el costo anual de la variante más barata que cumple con ese grupo de
    cargas (None si ninguna cumple). Con hasta seis cargas, exacto (todas las permutaciones);
    con más, por permutaciones sorteadas: en cada una, cada carga paga lo que su llegada sube el
    costo del grupo. Los grupos ya vistos no se recalculan.
    """
    import itertools

    cargas = list(dict.fromkeys(cargas))
    memo: dict[frozenset[str], float | None] = {frozenset(): 0.0}

    def v(grupo: frozenset[str]) -> float | None:
        if grupo not in memo:
            memo[grupo] = costo_de_grupo(grupo)
        return memo[grupo]

    exacto = len(cargas) <= 6
    if exacto:
        ordenes = [list(o) for o in itertools.permutations(cargas)]
    else:
        rng = random.Random(semilla)
        ordenes = []
        for _ in range(int(permutaciones)):
            o = cargas[:]
            rng.shuffle(o)
            ordenes.append(o)
    aporte = {c: 0.0 for c in cargas}
    validas = 0
    for orden in ordenes:
        grupo: frozenset[str] = frozenset()
        previo, filas, completo = 0.0, {}, True
        for c in orden:
            grupo = grupo | {c}
            actual = v(grupo)
            if actual is None:
                completo = False
                break
            filas[c] = actual - previo
            previo = actual
        if completo:
            validas += 1
            for c, x in filas.items():
                aporte[c] += x
    if not validas:
        return {'reparto': {}, 'permutaciones': 0, 'grupos': len(memo), 'exacto': exacto,
                'aviso': 'ningún orden de las cargas cumple con todas: no hay costo que repartir'}
    return {'reparto': {c: aporte[c] / validas for c in cargas}, 'permutaciones': validas,
            'grupos': len(memo), 'exacto': exacto, 'costo_total': v(frozenset(cargas))}


# =========================================================================== RF-11 a RF-13
@dataclass
class Espacio:
    """Las obras que se combinan: módulos de banco por barra y, por tramo, nada, terna o sección."""
    alimentador: str
    barras: Sequence[str]
    banco_kvar: float | None
    modulos_max: int
    tramos: Sequence[Mapping[str, Any]]          # troncal: ``nombre`` y ``largo_m``
    secciones: Sequence[Mapping[str, Any]] = ()  # tipos aptos (``nombre``, ``origen``, ``proyecto``)
    ternas: Mapping[str, Any] | None = None      # 084:RF-16: ``planificacion.ternas_subterraneas``
    #: 042:RF-98: ``escalera_optima.tipos_de_terna``; ``None`` si el perfil no da ``escalera.conductor_terna``.
    de_terna: Mapping[str, Mapping[str, Any]] | None = None

    def opciones_tramo(self) -> list[str]:
        return ['nada', 'terna', *[f"seccion:{s['nombre']}" for s in self.secciones]]

    def obras(self, bancos: Sequence[int], por_tramo: Sequence[str]) -> Variante:
        """La variante de un genoma, con sus cantidades para ``escalera_optima.costo``."""
        obras: list[dict[str, Any]] = []
        cantidades: dict[str, float] = {}
        nombre = []
        for b, n in zip(self.barras, bancos, strict=True):
            if n and self.banco_kvar:
                obras.append({'clase': 'condensador', 'alimentador': self.alimentador, 'casos': [CON_PROYECTO],
                              'barra': b, 'q_kvar': float(self.banco_kvar) * int(n), 'escalones': int(n)})
                cantidades['bancos'] = cantidades.get('bancos', 0.0) + int(n)
                nombre.append(f'{int(n)}×{self.banco_kvar:g} kvar en {b}')
        ternas = [t for t, o in zip(self.tramos, por_tramo, strict=True) if o == 'terna']
        if ternas:
            # 042:RF-98, RF-103: la misma terna que la escalera, con el conductor del perfil en los dos circuitos.
            obra, km_cambia = obra_terna(self.alimentador, ternas, self.ternas, self.de_terna)
            obras.append(obra)
            cantidades['terna'] = sum(float(t.get('largo_m') or 0.0) for t in ternas) / 1000
            if km_cambia:
                cantidades['seccion'] = km_cambia
            nombre.append(f'terna en {cuenta(len(ternas), "tramo", "tramos")}')
        por_tipo: dict[str, list] = {}
        for t, o in zip(self.tramos, por_tramo, strict=True):
            if o.startswith('seccion:'):
                por_tipo.setdefault(o.split(':', 1)[1], []).append(t)
        refs = {str(s['nombre']): s for s in self.secciones}
        for tipo, tramos in por_tipo.items():
            ref = refs.get(tipo, {})
            obras.append({'clase': 'seccion', 'alimentador': self.alimentador, 'casos': [CON_PROYECTO],
                          'tramos': [t['nombre'] for t in tramos],
                          'tipo': {'nombre': tipo, 'clase': 'TypLne', 'origen': ref.get('origen') or 'proyecto',
                                   'proyecto': ref.get('proyecto') or ''}})
            cantidades['seccion'] = cantidades.get('seccion', 0.0) + sum(
                float(t.get('largo_m') or 0.0) for t in tramos) / 1000
            nombre.append(f'sección {tipo} en {cuenta(len(tramos), "tramo", "tramos")}')
        # 042:RF-103: el conductor que cambia con la terna se costea como sección, pero la obra sigue siendo una terna.
        clases = {o['clase'] for o in obras}
        escalones = tuple(e for e, c in (('bancos', 'condensador'), ('terna', 'terna'), ('seccion', 'seccion')) if c in clases)
        return Variante(' + '.join(nombre) or 'sin obras', escalones, obras, cantidades)


def barras_candidatas(oraculo: Oraculo, alimentador: str, k: int, base: Sequence[str], media: Sequence[str],
                      banco_kvar: float | None, maximo: int = CANDIDATAS_BANCO) -> dict[str, Any]:
    """Las barras de media del alimentador donde la búsqueda prueba bancos (087:RF-55, RF-56).

    AL299 (2026-11-06): la bayesiana y el NSGA-II solo veían la barra de la carga nueva; el usuario pidió la
    ubicación óptima en todo el alimentador. ``base`` (la barra de banco de cada carga) va siempre; de ``media``
    (las de media que existen sin las cargas nuevas), si no caben todas, las que más suben con un módulo la
    tensión de las barras de sus cargas y, a igualdad, más bajan las pérdidas. Una barra que el grafo no tiene o
    de baja tensión no entra: el banco no se podría medir.
    """
    # Con el flujo físico, en milisegundos, como la bayesiana: el PINN juzga solo las candidatas (052:RF-17).
    oraculo = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    oraculo.pinn = None
    base = [b for b in dict.fromkeys(str(x) for x in base)]
    validas =[b for b in dict.fromkeys(str(x) for x in media)
               if b not in base and b in oraculo.nodo_de
               and float(oraculo._nodos[oraculo.nodo_de[b]].get('kv') or 0.0) >= KV_MEDIA_MIN]
    libres = max(int(maximo) - len(base), 0)
    elegidas = validas
    if len(validas) > libres:
        barras = oraculo.barras_de(k, alimentador)

        def puntaje(b: str) -> tuple:
            m = oraculo.medir([{'clase': 'condensador', 'barra': b, 'q_kvar': float(banco_kvar or 0.0)}],
                              k, 1.0, alimentador)
            us = [m.u[x] for x in barras if x in m.u]
            return (-(min(us) if m.converge and us else -1.0),
                    m.perdidas_kw if m.converge and m.perdidas_kw is not None else math.inf, b)
        elegidas = [b for *_s, b in sorted(puntaje(b) for b in validas)[:libres]] if banco_kvar else []
    return {'barras': base + elegidas, 'media': len(validas) + len(base), 'descartadas': len(validas) - len(elegidas)}


def buscar_combinacion(espacio: Espacio, valorar: Callable[[Variante], tuple[float | None, bool, dict]],
                       *, evaluaciones: int = EVALUACIONES_BAYES, semilla: int = 0) -> dict[str, Any]:
    """La combinación de obras de menor costo anual que cumple, por búsqueda bayesiana (RF-11, RF-16).

    ``valorar(variante)`` da (costo anual o None, si cumple, detalle). Optuna (TPE) propone
    módulos de banco por barra y una opción por tramo; lo que no cumple se penaliza por encima de
    cualquier costo. Si se agota el presupuesto, se da lo mejor encontrado y cuántas usó.
    """
    import optuna

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    opciones = espacio.opciones_tramo()
    vistas: dict[tuple, tuple] = {}

    def objetivo(trial) -> float:
        bancos = [trial.suggest_int(f'banco_{i}', 0, espacio.modulos_max if espacio.banco_kvar else 0)
                  for i in range(len(espacio.barras))]
        tramos = [trial.suggest_categorical(f'tramo_{i}', opciones) for i in range(len(espacio.tramos))]
        clave = (tuple(bancos), tuple(tramos))
        if clave not in vistas:
            v = espacio.obras(bancos, tramos)
            vistas[clave] = (v, *valorar(v))
        _v, costo, ok, _det = vistas[clave]
        return float(costo) if ok and costo is not None else 1e15

    estudio = optuna.create_study(direction='minimize', sampler=optuna.samplers.TPESampler(seed=semilla))
    estudio.optimize(objetivo, n_trials=int(evaluaciones))
    buenas = [(c, v, d) for (v, c, ok, d) in vistas.values() if ok and c is not None]
    mejor = min(buenas, key=lambda t: (t[0], t[1].nombre), default=None)
    return {'variante': mejor[1] if mejor else None, 'costo_anual': mejor[0] if mejor else None,
            'detalle': mejor[2] if mejor else None, 'evaluaciones': len(estudio.trials),
            'distintas': len(vistas), 'agotado': len(estudio.trials) >= int(evaluaciones),
            'cumplen': len(buenas)}


def frente_pareto(espacio: Espacio,
                  medir: Callable[[Variante], tuple[float | None, float | None, float | None, bool]],
                  *, semilla: int = 0, poblacion: int = 24, generaciones: int = 20) -> dict[str, Any]:
    """Costo anual, pérdidas y 1 − tensión mínima de las combinaciones, con el NSGA-II del gemelo (RF-13).

    ``medir(variante)`` da (costo, pérdidas kW, tensión mínima p.u., si cumple). Lo que no cumple
    entra como violación de la restricción, no como objetivo.
    """
    opciones = espacio.opciones_tramo()
    nb, nt = len(espacio.barras), len(espacio.tramos)
    sup_b = espacio.modulos_max if espacio.banco_kvar else 0

    def decodificar(g: np.ndarray) -> Variante:
        bancos = [int(round(x)) for x in g[:nb]]
        tramos = [opciones[min(int(round(x)), len(opciones) - 1)] for x in g[nb:]]
        return espacio.obras(bancos, tramos)

    def objetivos(g: np.ndarray) -> tuple[list[float], float]:
        costo, perdidas, vmin, ok = medir(decodificar(g))
        if costo is None or perdidas is None or vmin is None:
            return [1e15, 1e15, 1.0], 1.0
        return [float(costo), float(perdidas), 1.0 - float(vmin)], 0.0 if ok else 1.0

    frente = nsga2(objetivos, [0] * (nb + nt), [sup_b] * nb + [len(opciones) - 1] * nt,
                   poblacion=poblacion, generaciones=generaciones, semilla=semilla,
                   iniciales=[np.zeros(nb + nt)])
    filas = []
    for g, obj, vio in zip(frente.soluciones, frente.objetivos, frente.violacion, strict=True):
        if vio > 0:
            continue
        v = decodificar(g)
        filas.append({'variante': v.nombre, 'costo_anual': float(obj[0]),
                      'perdidas_kw': float(obj[1]), 'v_min': 1.0 - float(obj[2]), '_variante': v})
    return {'frente': sorted(filas, key=lambda f: f['costo_anual']),
            'evaluaciones': frente.evaluaciones, 'generaciones': frente.generaciones}


# =========================================================================== RF-4, RF-12: búsqueda
@dataclass
class Alimentador:
    """Lo de un alimentador para la búsqueda: sus variantes de la escalera, cómo costear una
    (``costo(variante, perdidas_kw)`` → costo anual o None) y el espacio de la bayesiana."""
    nombre: str
    variantes: Sequence[Variante]
    costo: Callable[[Variante, float | None], float | None]
    espacio: Espacio | None = None
    # 087:RF-98: las obras de corridas anteriores que «Con proyecto» ya tiene activas para este alimentador; el oráculo
    # lee la red con ellas, y lo que «ya cumple» lo hace con ellas, no sin obra.
    obras_previas: Sequence[str] = ()


def fraccion_por_etapas(resultados: Sequence[bool], p: Parametros, *, bayesiana: bool = False) -> tuple[float, int]:
    """082:RF-127: la fracción de sorteos que cumplen con la regla de DIgSILENT (``obras_pf.py``, ``sortear`` y
    ``por_etapas``; 042:RF-87, 025:RF-72): la primera etapa de ``p.sorteos_etapa`` y el resto solo si queda entre
    ``sorteos_decide_no`` y ``sorteos_decide_si``; se deja de sortear en cuanto los fallos pasan de los que admite
    ``p.cumplimiento`` sobre el total. Devuelve la fracción y los sorteos que habría medido DIgSILENT.

    El oráculo daba la fracción de todos sus sorteos: cerca del criterio, la de la primera etapa o la de la parada
    temprana no es la misma, y el veredicto podía diferir sin que la red lo hiciera."""
    from ..dominio.seleccion_bayesiana import Seguimiento
    from ..aplicacion.escalera_optima import hace_falta_seguir

    n = len(resultados)
    if not n:
        return 1.0, 0
    en_primera = n if not 0 < p.sorteos_etapa < n else p.sorteos_etapa
    admite = int((1 - p.cumplimiento) * n + 1e-9)

    def sortear(desde: int, hasta: int, fallos_antes: int) -> tuple[float, Any]:
        seg = Seguimiento(n, p.cumplimiento, bayesiana=bayesiana, cumplen=desde - fallos_antes, fallan=fallos_antes)
        for bien in resultados[desde:hasta]:
            if seg.anota(bool(bien)):
                break
        if bayesiana:
            return seg.fraccion(), seg
        if seg.fallan > admite:
            return ((n - seg.fallan) / n if hasta == n else seg.cumplen / seg.medidos), seg
        return (hasta - seg.fallan) / hasta, seg

    fraccion, seg = sortear(0, en_primera, 0)
    if (bayesiana and seg.parada) or not hace_falta_seguir(fraccion, en_primera, n, p):
        return fraccion, seg.medidos
    fraccion, seg = sortear(en_primera, n, round((1 - fraccion) * en_primera))
    return fraccion, seg.medidos


def amperios_de_regulador(o: Mapping[str, Any]) -> float | None:
    """082:RF-136: la corriente nominal (A) de la unidad de una obra de regulador: ``corriente_a`` o la del nombre de su
    tipo de catálogo (``VR32_…_{A}A``, ``catalogo_reguladores.UnidadRegulador.nombre``)."""
    if o.get('corriente_a'):
        return float(o['corriente_a'])
    tipo = o.get('tipo')
    nombre = str(tipo.get('nombre') if isinstance(tipo, Mapping) else tipo or '')
    hallado = re.search(r'_(\d+(?:\.\d+)?)A$', nombre)
    return float(hallado.group(1)) if hallado else None


def peores_casos(con: Mapping[str, Any], p: Parametros) -> list[dict[str, Any]]:
    """082:RF-133: el flujo con la variante movido por el error del oráculo: la tensión de media más baja y más alta en
    ``p.margen_oraculo_pu`` y la carga más alta en ``p.margen_oraculo_carga_pct``."""
    d, dc = float(p.margen_oraculo_pu), float(p.margen_oraculo_carga_pct)
    u = con.get('u') or {}
    carga = {e: x + dc for e, x in (con.get('carga') or {}).items()}
    return [{**con, 'u': {b: x - d for b, x in u.items()}, 'carga': carga},
            {**con, 'u': {b: x + d for b, x in u.items()}, 'carga': carga}]


def cumple_con_margen(sin: Mapping[str, Any], con: Mapping[str, Any], barras: Sequence[str], p: Parametros, *,
                      absoluto: bool = False) -> bool:
    """082:RF-133: si la variante cumple también en los dos peores casos del error del oráculo. Lo que cumple en el valor
    del oráculo y no en su peor caso es «dudosa»: DIgSILENT la decide (RF-134)."""
    return all(cumple(sin, x, barras, p, absoluto=absoluto)[0] for x in peores_casos(con, p))


def cumple_en(e: Mapping[str, Any], p: Parametros) -> bool:
    """Cumple con la máxima, si se sorteó en la fracción del perfil (025:RF-52b) y, si se midió,
    en valle: la fracción no lo compensa (073:RF-18)."""
    return (bool(e.get('maxima')) and (e.get('fraccion') is None or e['fraccion'] >= p.cumplimiento)
            and e.get('valle') is not False)


def modulos_en_valle(oraculo: Oraculo, barras: Sequence[str], banco_kvar: float, valle: Mapping[str, Any] | None,
                     p: Parametros, *, k: int = 0, alimentador: str | None = None,
                     tope: int | None = None) -> dict[str, Any]:
    """Cuántos módulos de banco en cada barra admite el valle: el mayor que aún cumple (073:RF-19).

    Sube de uno en uno con el flujo físico y para al pasarse o al no converger: en una red radial la
    tensión solo sube con la Q, así que no hace falta otro tope que ``tope``, el del perfil. Si el
    banco no mueve la tensión (una barra fuera del grafo, un tramo sin impedancia), para y lo dice.
    """
    out: dict[str, Any] = {'modulos': None, 'comprobado': False, 'por_tope': False, 'u_max': None,
                           'motivo': (valle or {}).get('motivo') or '', 'aviso': None}
    puntos = (valle or {}).get('puntos') or []
    if not puntos or not banco_kvar or sin_valle(alimentador):                                      # 073:RF-44
        return out
    rapido = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    rapido.pinn = None
    out.update(modulos=0, comprobado=True)
    barras = [b for b in barras if b in rapido.nodo_de]
    if not barras:
        out['aviso'] = 'las barras del banco no están en el grafo: el valle no admite ningún módulo sin medirlo'
        return out
    pt = puntos[0]

    def tension(n: int) -> float:
        obras = [{'clase': 'condensador', 'barra': b, 'q_kvar': float(banco_kvar) * n} for b in barras]
        u = rapido.medir(obras, k, float(pt['factor_p']), alimentador, factor_q=pt.get('factor_q'),
                         factor_nuevas=0.0).u               # sin ellas: el peor caso (073:RF-39)
        return sum(u.get(b, 0.0) for b in barras)

    previa = tension(0)
    while tope is None or out['modulos'] < int(tope):
        n = out['modulos'] + 1
        e = rapido.en_valle([{'clase': 'condensador', 'barra': b, 'q_kvar': float(banco_kvar) * n} for b in barras],
                            k, p, valle, alimentador)
        if e['valle'] is False:
            return out
        ahora = tension(n)
        if ahora <= previa + 1e-12:
            out['aviso'] = f'{banco_kvar:g} kvar no mueven la tensión de {", ".join(barras)}: se para en {n - 1} módulos'
            return out
        previa = ahora
        out.update(modulos=n, u_max=e['valle_u_max'])
    out['por_tope'] = True
    return out


def modulos_en_valle_por_barra(oraculo: Oraculo, barras: Sequence[str], banco_kvar: float,
                               valle: Mapping[str, Any] | None, p: Parametros, *, k: int = 0,
                               alimentador: str | None = None, tope: int | None = None) -> dict[str, int]:
    """087:RF-93: cuántos módulos admite el valle con el banco solo en cada barra (:func:`modulos_en_valle` de una en una).

    Ica (2026-12-09), SM218: el valle se comprobaba con un banco en cada barra de las cargas a la vez; con un módulo
    pasaba del límite y la búsqueda se quedó sin bancos en las 30 barras candidatas de la troncal. La combinación de
    bancos se juzga después en el valle entera (073:RF-21); esto solo dice dónde tiene sentido buscar."""
    if not banco_kvar:
        return {}
    out: dict[str, int] = {}
    for b in dict.fromkeys(str(x) for x in barras):
        r = modulos_en_valle(oraculo, [b], banco_kvar, valle, p, k=k, alimentador=alimentador, tope=tope)
        if r['modulos'] is not None:
            out[b] = int(r['modulos'])
    return out


#: 087:RF-92: ubicaciones de regulador que el oráculo deja en la escalera, de las mejores medidas.
REGULADORES_A_PROBAR = 3


def reguladores_optimos(oraculo: Oraculo, alimentador: str, kv: float, tramos: Sequence[Mapping[str, Any]],
                        p: Parametros, *, k: int = 0, valle: Mapping[str, Any] | None = None,
                        cuantos: int = REGULADORES_A_PROBAR) -> dict[str, Any]:
    """087:RF-92: el regulador en cada tramo de la troncal y de los caminos de las cargas, medido con el oráculo; las
    ``cuantos`` ubicaciones que mejor dejan el alimentador (las que cumplen primero, después la tensión mínima más alta).

    Antes iba en tres sitios fijos (a 1/3, 1/2 y 2/3 de la troncal) o en los puntos de la tensión medida, sin medir cuál
    rendía más. Usuario (2026-12-09): «el oráculo debe aplicar la ubicación óptima de bancos en la troncal y de los
    reguladores de tensión en la troncal».
    """
    from ..aplicacion.escalera_optima import regulador_en_tramo

    rapido = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    rapido.pinn = None
    medidas: list[tuple] = []
    vistos: set[str] = set()
    for i, t in enumerate(tramos):
        nombre = str(t.get('nombre') or '')
        if i == 0 or not nombre or nombre in vistos:            # el primero sale de la cabecera (042:RF-47)
            continue
        vistos.add(nombre)
        v = regulador_en_tramo(alimentador, kv, t, p)
        if v is None or nombre not in rapido.rama_de:               # sin la rama en el grafo, no se puede medir
            continue
        e = rapido.evaluar(v.obras, k, p, (), alimentador, valle)
        u = e.get('v_min')
        medidas.append((not cumple_en(e, p), -(float(u) if u is not None else -1.0), i, v, u))
    medidas.sort(key=lambda m: m[:3])
    mejores = medidas[:max(int(cuantos), 0)]
    return {'variantes': [m[3] for m in mejores], 'probados': len(medidas),
            'mejores': [{'tramo': m[3].obras[0]['tramo'], 'v_min': None if m[4] is None else round(float(m[4]), 4),
                         'cumple': not m[0]} for m in mejores]}


#: 098:RF-41: tope de seguridad de módulos por barra, si el perfil no da ``escalera.modulos_max``.
MODULOS_MAX_DE_SEGURIDAD = 12


def modulos_por_mejora(oraculo: Oraculo, barras: Sequence[str], banco_kvar: float, valle: Mapping[str, Any] | None,
                       p: Parametros, *, k: int = 0, alimentador: str | None = None,
                       tope: int | None = None) -> dict[str, Any]:
    """098:RF-41: cuántos módulos de banco en cada barra tiene sentido probar: se sube de uno en uno mientras el oráculo
    corregido (RF-30) ve que mejora la barra peor del alimentador con la máxima y, si hay valle, el valle no pasa del
    límite. Dice hasta cuántos y por qué se paró. CA191 (2026-11-07): con la transferencia, 1×300 kvar dejaba la cola en
    0,874 p.u. y 2×300 kvar con refuerzo en 0,922; la escalera no probaba un tercero."""
    tope = int(tope) if tope is not None else MODULOS_MAX_DE_SEGURIDAD
    out: dict[str, Any] = {'modulos': 0, 'motivo': '', 'tabla': []}
    if not banco_kvar or not barras:
        out['motivo'] = 'sin banco o sin barras'
        return out
    puntos = (valle or {}).get('puntos') or []
    rapido = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    rapido.pinn = None
    barras = [b for b in barras if b in rapido.nodo_de]
    if not barras:
        out['motivo'] = 'las barras del banco no están en el grafo'
        return out

    def obras(n: int) -> list[dict]:
        return [{'clase': 'condensador', 'barra': b, 'q_kvar': float(banco_kvar) * n} for b in barras]

    previa = rapido.medir([], k, 1.0, alimentador).v_min
    n = 0
    while n < tope:
        n += 1
        if puntos and rapido.en_valle(obras(n), k, p, valle, alimentador).get('valle') is False:
            out['motivo'] = f'con {n} módulos el valle pasa del límite'
            return out
        v = rapido.medir(obras(n), k, 1.0, alimentador).v_min
        out['tabla'].append({'modulos': n, 'v_min': None if v is None else round(float(v), 4)})
        if v is None or previa is None or v <= previa + 1e-4:
            out['motivo'] = f'con {n} módulos la barra peor ya no mejora'
            return out
        previa = v
        out['modulos'] = n
    out['motivo'] = f'tope de {tope} módulos'
    return out


def buscar_k(oraculo: Oraculo, alimentadores: Sequence[Alimentador], p: Parametros,
             factores: Sequence[float] = (), *, valle: Mapping[str, Any] | None = None,
             absoluto: bool = False, bayesiana: bool = False) -> tuple[int, list[dict[str, Any]]]:
    """El mayor k de cargas que caben con obra en cada alimentador, con el oráculo (RF-4).

    Galope y bisección de la 042 (``set_nueva.cuantas_caben``); para cada k, en cada alimentador
    con cargas entre las k, basta la primera variante, de la más barata a la más cara, que cumple.
    """
    from ..aplicacion.set_nueva import cuantas_caben

    criterio = {'absoluto': absoluto, 'bayesiana': bayesiana}                       # 082:RF-128, RF-129

    def cabe(k: int) -> bool:
        for a in alimentadores:
            if not oraculo.activas(k, a.nombre):
                continue
            if cumple_en(oraculo.evaluar([], k, p, factores, a.nombre, valle, **criterio), p):
                continue                               # ya cumple sin obra (025:RF-74)
            # 063:RF-22: primero el escalón más bajo (bancos, sección, terna), luego el costo.
            baratas = sorted(a.variantes, key=lambda v: (rango_escalon(v.escalones), a.costo(v, None) is None,
                                                         a.costo(v, None) or 0.0, v.nombre))
            if not any(cumple_en(oraculo.evaluar(v.obras, k, p, factores, a.nombre, valle, **criterio), p)
                       for v in baratas):
                return False
        return True

    return cuantas_caben(len(oraculo.nuevas), cabe)


def perdidas_de_energia_markov(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]], k: int, markov: Mapping[str, Any],
                               alimentador: str | None = None) -> dict[str, Any] | None:
    """087:RF-13: la energía perdida al año: las pérdidas de cada nivel de la cadena de Markov, por su probabilidad estacionaria.

    El factor de cada nivel es la media de sus sorteos; un nivel sin sorteos no cuenta, y las probabilidades se reparten entre el resto.
    """
    pi = list(markov.get('estacionaria') or [])
    por_nivel: dict[int, list[float]] = {}
    for x in markov.get('sorteos') or []:
        fs = list((x.get('factores') or {}).values())
        if fs:
            por_nivel.setdefault(int(x.get('nivel') or 0), []).append(sum(fs) / len(fs))
    total = sum(pi[i] for i in por_nivel if i < len(pi))
    if not total:
        return None
    kw = 0.0
    for i, fs in por_nivel.items():
        if i >= len(pi):
            continue
        perdidas = oraculo.medir(obras, k, sum(fs) / len(fs), alimentador).perdidas_kw
        if perdidas is None:
            return None
        kw += pi[i] / total * float(perdidas)
    return {'perdidas_medias_kw': round(kw, 3), 'energia_kwh_anio': round(kw * 8760.0, 1), 'niveles': len(por_nivel)}


def margen_de_demanda(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros, alimentador: str | None = None,
                      *, hasta: float = 3.0, pasos: int = 12) -> float:
    """087:RF-29: cuánto puede crecer la demanda existente (0,1 = 10 %) antes de incumplir; 0 si ya no cumple; por bisección."""
    def bien(factor: float) -> bool:
        m = oraculo.medir(obras, k, factor, alimentador)
        return (m.converge and all(p.tension_min_pu <= u <= p.tension_max_pu for u in m.u.values())
                and all(c <= p.cargabilidad_max_pct for c in m.carga.values()))

    if not bien(1.0):
        return 0.0
    if bien(hasta):
        return hasta - 1.0
    bajo, alto = 1.0, hasta
    for _ in range(int(pasos)):
        medio = (bajo + alto) / 2
        bajo, alto = (medio, alto) if bien(medio) else (bajo, medio)
    return bajo - 1.0


def seleccion_por_alimentador(oraculo: Oraculo, alimentadores: Sequence[Alimentador], p: Parametros, factores: Sequence[float] = (),
                              *, evaluaciones_bayes: int = EVALUACIONES_BAYES, semilla: int = 0,
                              valle: Mapping[str, Any] | None = None,
                              markov: Mapping[str, Any] | None = None,
                              progreso: Callable[[str], None] | None = None,
                              listo: Callable[[str, dict[str, Any] | None], None] | None = None,
                              candado: Any = None, por_subred: bool = True,
                              previas: Mapping[str, dict[str, Any]] | None = None,
                              absoluto: bool = False, bayesiana: bool = False) -> dict[str, dict[str, Any]]:
    """087:RF-1, RF-10, RF-11, RF-13: cada alimentador, con todas las cargas nuevas puestas: el orden en que DIgSILENT lo mide.

    El que ya cumple en el oráculo no gasta búsqueda bayesiana ni frente: no le hace falta obra.
    ``progreso`` (087:RF-58) recibe una línea al empezar y al terminar cada alimentador y cada bloque de variantes; puede
    lanzar la cancelación del trabajo. El 2026-11-25, un sistema de 17 alimentadores pasó más de 40 minutos aquí sin una
    línea en el Registro y sin poder cancelarse.

    087:RF-59: ``listo`` recibe cada alimentador en cuanto se elige (``None`` si no tiene elección), para que DIgSILENT lo
    confirme mientras el oráculo sigue con el siguiente; ``candado`` (un ``threading.Lock``) se toma por alimentador, porque
    quien confirma también usa el oráculo para el año en que vuelven los problemas (098:RF-39).

    082:RF-24: con ``por_subred``, cada alimentador se mide en su subred con la fuente equivalente de su SET
    (:class:`OraculoDeAlimentador`); los cortes del grafo se buscan una vez para todos.

    091:RF-59: ``previas`` trae la elección ya hecha en la misma red (quien llama comprueba su huella); ese alimentador
    no se elige otra vez. Cada uno se elige en su subred, sin cambiar el oráculo de los demás, así que reutilizarla no
    altera la de los otros.

    082:RF-128, RF-129: ``absoluto`` y ``bayesiana``, el criterio del plan con que DIgSILENT confirmará (ver
    :meth:`Oraculo.evaluar`).
    """
    from contextlib import nullcontext

    k = len(oraculo.nuevas)
    out: dict[str, dict[str, Any]] = {}
    with candado or nullcontext():
        con_cargas = [a for a in alimentadores if oraculo.activas(k, a.nombre)]
    previas = previas or {}
    pendientes = [a for a in con_cargas if a.nombre not in previas]
    cortes_del_grafo = _cortes_o_ninguno(oraculo) if por_subred and pendientes else None
    for i, a in enumerate(con_cargas, 1):
        if a.nombre in previas:
            e = dict(previas[a.nombre])
            if progreso is not None:
                progreso(f'{a.nombre}: la elección del oráculo de la pasada anterior, en la misma red, vale: no se '
                         'repite.')
            out[a.nombre] = e
            if listo is not None:
                listo(a.nombre, e)
            continue
        with candado or nullcontext():
            suyo = (oraculo_de_alimentador(oraculo, a.nombre, cortes_del_grafo) if cortes_del_grafo
                    else oraculo)
            e = _seleccion_de_un_alimentador(suyo, a, i, len(con_cargas), k, p, factores, evaluaciones_bayes,
                                             semilla, valle, markov, progreso, absoluto=absoluto, bayesiana=bayesiana)
            if e is not None:
                e['subred'] = isinstance(suyo, OraculoDeAlimentador)                     # 082:RF-24
        if e is not None:
            out[a.nombre] = e
        if listo is not None:
            listo(a.nombre, e)
    return out


def _seleccion_de_un_alimentador(oraculo: Oraculo, a: Alimentador, i: int, n: int, k: int, p: Parametros,
                                 factores: Sequence[float], evaluaciones_bayes: int, semilla: int,
                                 valle: Mapping[str, Any] | None, markov: Mapping[str, Any] | None,
                                 progreso: Callable[[str], None] | None, *, absoluto: bool = False,
                                 bayesiana: bool = False) -> dict[str, Any] | None:
    """Un alimentador de :func:`seleccion_por_alimentador`; ``None`` si el oráculo no da elección.

    082:RF-16: deja en ``contador`` los flujos del oráculo y los segundos de cada etapa. Pisco (2026-12-03): cada
    alimentador tardaba de 800 a 1 300 s y no se sabía si era el flujo o cuántos se pedían.
    """
    t0 = time.monotonic()
    flujos0, segundos = oraculo._flujos[0], {}

    def etapa(nombre: str, desde: float) -> float:
        ahora = time.monotonic()
        segundos[nombre] = round(segundos.get(nombre, 0.0) + ahora - desde, 3)
        return ahora

    if progreso is not None:
        progreso(f'{a.nombre}: selección de obras con el oráculo ({i} de {n} alimentadores con cargas '
                 f'nuevas): {len(a.variantes)} variantes' + ('' if a.espacio is None else
                                                             f' y hasta {evaluaciones_bayes} combinaciones'))
    ya = cumple_en(oraculo.evaluar([], k, p, factores, a.nombre, valle, absoluto=absoluto, bayesiana=bayesiana), p)
    t = etapa('ya_cumple', t0)
    # 087:RF-106: el que ya cumple con lo que tiene puesto no se sortea: sus variantes, solo con la máxima, para que
    # DIgSILENT tenga a mano un orden si no lo confirma. PE104 de Chincha (2026-12-13), con su banco de 450 kvar repuesto:
    # «ya cumple sin obra» tras 12 167 flujos y 190 s, las 28 variantes con los 200 sorteos cada una. Usuario: «nada debe
    # rehacer, solo corregir; nada de dobles trabajos».
    e = elegir_para_k(oraculo, [a], k, p, () if ya else factores, evaluaciones_bayes=0 if ya else evaluaciones_bayes,
                      permutaciones=0,
                      semilla=semilla, pareto=not ya, valle=valle, progreso=progreso, absoluto=absoluto,
                      bayesiana=bayesiana).get(a.nombre)
    t = etapa('elegir', t)
    if e is None:
        return None
    e['ya_cumple'] = ya
    e['obras_previas'] = list(a.obras_previas)                                           # 087:RF-98
    primera = e['orden'][0] if e['orden'] and e['elegida'] else None
    e['margen'] = round(margen_de_demanda(oraculo, [], k, p, a.nombre), 4)
    e['margen_con_obra'] = round(margen_de_demanda(oraculo, primera.obras, k, p, a.nombre), 4) if primera is not None else None
    t = etapa('margen', t)
    e['perdidas_energia'] = (perdidas_de_energia_markov(oraculo, primera.obras, k, markov, a.nombre)
                             if primera is not None and markov else None)
    etapa('perdidas', t)
    flujos = oraculo._flujos[0] - flujos0
    e['contador'] = {'flujos': flujos, 'segundos': segundos, 'total_s': round(time.monotonic() - t0, 3)}
    if progreso is not None:
        progreso(f'{a.nombre}: ' + (_ya_cumple(a) if ya else
                                    f'elegida {primera.nombre}' if primera is not None else _sin_eleccion(a, e))
                 + f' ({flujos} flujos del oráculo, {time.monotonic() - t0:.0f} s).')
    return e


#: 087:RF-94: los escalones que el oráculo no juzga en su búsqueda y siguen en DIgSILENT, por orden.
SIGUEN_EN_DIGSILENT = ('transferencia', 'cambio de nivel', 'obra integral', 'alimentador nuevo', 'SET nueva')


def _ya_cumple(a: Alimentador) -> str:
    """087:RF-98: lo que dice el oráculo cuando el alimentador cumple sin obra nueva. IN111 (Ica, 2026-12-12): «ya cumple
    sin obra» con dos ternas y una sección de corridas anteriores activas en «Con proyecto», que el oráculo había leído
    con la red; en «Sin proyecto» DIgSILENT medía 0,869 p.u. y la troncal al 116 %, y el aviso parecía un fallo."""
    if not a.obras_previas:
        return 'ya cumple sin obra'
    return ('ya cumple sin obra nueva, con las que «Con proyecto» ya tiene: ' + ', '.join(a.obras_previas)
            + '; DIgSILENT lo confirma')


def _sin_eleccion(a: Alimentador, e: Mapping[str, Any]) -> str:
    """087:RF-94: lo que el oráculo probó, la más cercana y lo que sigue. Ica (2026-12-09): «SM218: ninguna variante
    cumple» parecía el final de su escalera, cuando el oráculo solo había llegado a la terna."""
    probados = [x for x in ('bancos', 'seccion', 'terna', 'regulador', 'transformador')
                if any(x in v.escalones for v in a.variantes)]
    nombres = {'seccion': 'sección', 'transformador': 'transformador de SED'}
    cercana = next(iter(e.get('tabla') or []), {})
    u = cercana.get('v_min')
    return (f"ninguna de sus {len(a.variantes)} variantes de {', '.join(nombres.get(x, x) for x in probados) or 'obra'} "
            'cumple con el oráculo'
            + (f"; la más cercana, {cercana.get('nombre')}, deja {float(u):.3f} p.u." if cercana and u is not None else '')
            # 087:RF-107: lo que la deja fuera, no solo su tensión. TM102 de Chincha (2026-12-13): «deja 1,013 p.u.»
            # parecía en norma; la troncal quedaba al 130 % y un tramo al 316 % con los 6,9 MW de su carga nueva.
            + (f" y no cumple por: {'; '.join(str(m) for m in (cercana.get('motivos') or [])[:2])}"
               if cercana and cercana.get('motivos') else '')
            + '; la escalera sigue en DIgSILENT con ' + ', '.join(SIGUEN_EN_DIGSILENT[:-1]) + ' o '
            + SIGUEN_EN_DIGSILENT[-1])


def _con_transformador_nuevo(ramas: list[dict], i: int | None, o: Mapping[str, Any], avisos: list[str]) -> None:
    """087:RF-87: la rama del transformador de la SED con el de su ficha: la impedancia en ohm va con uk/S (la misma
    tensión), así que se escala por ``(uk_nuevo/uk_antes)·(S_antes/S_nuevo)``; la nominal, por ``S_nuevo/S_antes`` (los
    kVA por las unidades en paralelo). Sin la uk de antes en el grafo, la misma: cambia solo la potencia."""
    if i is None:
        avisos.append(f"el transformador {o.get('transformador')} no está en el grafo")
        return
    r = ramas[i]
    tipo = dict(r.get('tipo') or {})
    s_nueva = float(o.get('kva') or 0.0) * max(int(o.get('unidades') or 1), 1)
    antes_kva = o.get('kva_antes') or (float(tipo['strn']) * 1000.0 if tipo.get('strn') else None)
    s_antes = float(antes_kva or 0.0) * max(int(o.get('unidades_antes') or r.get('unidades') or 1), 1)
    if s_nueva <= 0 or s_antes <= 0:
        avisos.append(f"sin la potencia de {o.get('transformador')}: su cambio no se aplica en el oráculo")
        return
    uk_antes, uk_nueva = tipo.get('uktr'), o.get('uk_pct')
    factor_z = (s_antes / s_nueva) * (float(uk_nueva) / float(uk_antes) if uk_antes and uk_nueva else 1.0)
    for c in ('r_ohm', 'x_ohm'):
        if r.get(c) is not None:
            r[c] = float(r[c]) * factor_z
    if r.get('inom_ka'):
        r['inom_ka'] = float(r['inom_ka']) * s_nueva / s_antes
    tipo.update({'strn': float(o['kva']) / 1000.0, **({'uktr': float(uk_nueva)} if uk_nueva else {}),
                 **({'pfe': float(o['po_w']) / 1000.0} if o.get('po_w') else {}),
                 **({'pcutr': float(o['pc_w']) / 1000.0} if o.get('pc_w') else {})})
    r['tipo'], r['unidades'] = tipo, max(int(o.get('unidades') or 1), 1)


#: Las obras que el oráculo sabe calcular (``Oraculo._ramas_con`` y ``medir``): las demás solo las mide DIgSILENT.
#: 087:RF-87: también el cambio del transformador de una SED (su rama con la ficha nueva).
MODELADAS = frozenset({'terna', 'seccion', 'condensador', 'regulador', 'maniobra', 'transformador',
                       'linea_nueva'})                                                            # 087:RF-110   # 098:RF-21: la maniobra


def modelable(v: Variante) -> bool:
    """087:RF-41: si el oráculo puede juzgar la variante. El paso a 22,9 kV (migración, tensión, elevador) no."""
    # 087:RF-110: el enlace y la migración del traslado, solo con la geometría que les puso la web; la migración a otra
    # tensión no la lleva y la sigue midiendo DIgSILENT.
    return all(o.get('clase') in MODELADAS
               or (o.get('clase') in ('enlace', 'migracion') and isinstance(o.get('oraculo'), Mapping))
               for o in v.obras)


def a_confirmar(eleccion: Mapping[str, Any], tanda: int, *, solo_buenas: bool = False) -> list[Variante]:
    """087:RF-39: lo que DIgSILENT confirma de un alimentador: las que el oráculo da por cumplidoras y una sola tanda
    de las más cercanas, por si el oráculo se equivoca. El resto no se mide: si ninguna de estas cumple, no la va a
    cumplir otra de menos (Pisco, 2026-11-04: AL299 medía en DIgSILENT sus 150 variantes, una por minuto, cuando la
    primera que cumplía era la 12.ª y las de bancos se quedaban a 0,93 p.u.).

    087:RF-105 (usuario, 2026-12-13): «DIgSILENT debe validar solo con las alternativas que le pasa el oráculo, nada
    más». Con ``solo_buenas`` (el camino del proyecto nuevo, 042:RF-192), solo las buenas del oráculo; sin tabla del
    oráculo (no juzgó), las primeras ``tanda``. Sin ``solo_buenas``, el proyecto existente y la actualización siguen como
    siempre: las buenas y una tanda de las más cercanas."""
    orden = list(eleccion.get('orden') or [])
    tabla = list(eleccion.get('tabla') or [])
    if not solo_buenas:
        n_buenas = sum(1 for t in tabla if t.get('cumple') and t.get('costo_anual') is not None)
        return orden[:n_buenas + max(1, int(tanda))]
    if not tabla:
        return orden[:max(1, int(tanda))]
    buenas = {str(t.get('nombre')) for t in tabla if t.get('cumple') and t.get('costo_anual') is not None}
    return [v for v in orden if str(v.nombre) in buenas]


def ninguna_cumple(eleccion: Mapping[str, Any]) -> bool:
    """087:RF-100: el oráculo juzgó candidatas y ninguna cumple.

    Con una carga que no cabe en su alimentador, ese veredicto basta para no medir el escalón en DIgSILENT: el oráculo
    yerra sobre todo dando por buenas obras que DIgSILENT rechaza (Ica, 2026-12-12: 243 de los 266 desacuerdos en 637
    variantes), casi nunca al revés. IN112 con la RDP Lomas de Carhuas (1,66 MW a 17 km): el oráculo ya daba sus 87
    variantes de bancos, sección y terna sin cumplir, y DIgSILENT pasó 40 minutos midiendo las «más cercanas», todas
    sin converger, antes de llegar a la transferencia, el nivel o la SET nueva."""
    tabla = list(eleccion.get('tabla') or [])
    return bool(tabla) and not any(t.get('cumple') for t in tabla)


#: 087:RF-103: lo que el oráculo puede errar en la tensión de las barras que juzga. Ica (2026-12-13): SM117 con bancos
#: 3×450 kvar y terna quedaba a 0,942 p.u. en el oráculo y a 0,964 p.u. en DIgSILENT; en las 825 variantes medidas hasta
#: ese día, la que más se alejó fue una de Pisco (2026-12-01), 0,914 p.u. en el oráculo y buena en DIgSILENT.
MARGEN_DEL_ORACULO_PU = 0.04


def lejos_del_limite(eleccion: Mapping[str, Any], tension_min_pu: float) -> bool:
    """087:RF-103: todas las candidatas del oráculo se quedan, en las barras que juzga, a más de
    :data:`MARGEN_DEL_ORACULO_PU` por debajo de la tensión mínima.

    Solo entonces su «ninguna cumple» basta para no medirlas sin una carga que no cabe (087:RF-101). Ica (2026-12-13):
    SM117 se saltó sus bancos y su terna porque el oráculo dejaba la mejor a 0,942 p.u.; fue a la SET nueva, la
    confirmación conjunta dio 0,646 p.u. y en la ronda siguiente DIgSILENT dio por buenas dos de bancos con terna. Una
    candidata sin tensión juzgada (rechazada por cargabilidad o sin converger) no se da por lejana."""
    vs = [t.get('v_min_juzgadas') for t in eleccion.get('tabla') or []]
    if not vs or any(v is None for v in vs):
        return False
    return max(float(v) for v in vs) < float(tension_min_pu) - MARGEN_DEL_ORACULO_PU


def tandas(orden: Sequence[Variante], n: int) -> list[list[Variante]]:
    """087:RF-2, RF-3: las variantes de ``n`` en ``n``, en su orden."""
    n = max(1, int(n))
    return [list(orden[i:i + n]) for i in range(0, len(orden), n)]


def bancos_automaticos_en_valle(oraculo: Oraculo | None = None) -> frozenset[str]:
    """073:RF-43: los alimentadores del perfil local en ``bancos_automaticos_en_valle``; con ``oraculo``, lo que ya lleva."""
    if oraculo is not None and oraculo.__dict__.get('bancos_automaticos') is not None:
        return oraculo.__dict__['bancos_automaticos']
    try:
        from ..dominio.perfil_empresa import datos_perfil
        lista = frozenset(str(a) for a in (datos_perfil() or {}).get('bancos_automaticos_en_valle') or [])
    except Exception:  # noqa: BLE001 - sin perfil legible, los bancos como siempre
        lista = frozenset()
    if oraculo is not None:
        oraculo.__dict__['bancos_automaticos'] = lista
    return lista


#: 073:RF-44: lo que dice la fila de valle de un alimentador que el perfil pone en ``sin_valle``.
#: 082:RF-138: lo que dice la fila de valle de una variante sin bancos.
MOTIVO_SIN_BANCOS = 'sin bancos, la obra se juzga con la máxima demanda'
MOTIVO_SIN_VALLE = 'el perfil no juzga el valle de este alimentador'


def sin_valle(alimentador: str | None) -> bool:
    """073:RF-44: el alimentador está en ``sin_valle`` del perfil local: su valle no se juzga.

    Usuario (Chincha, 2026-12-14): «para CA101 no considerar el valle, déjalo con la tensión que sea, aunque sea
    superior». Las obras se juzgan solo en la máxima; la fila queda sin comprobar en valle, nunca «no cumple».
    """
    if alimentador is None:
        return False
    try:
        from ..dominio.perfil_empresa import datos_perfil
        return str(alimentador) in {str(a) for a in (datos_perfil() or {}).get('sin_valle') or []}
    except Exception:  # noqa: BLE001 - sin perfil legible, el valle como siempre
        return False


def _con_solo(oraculo: Oraculo, grupo: frozenset[str]) -> Oraculo:
    """El mismo oráculo (y su red ya factorizada) con solo esas cargas nuevas."""
    sub = Oraculo.__new__(Oraculo)
    sub.__dict__.update(oraculo.__dict__)
    sub.nuevas = [c for c in oraculo.nuevas if str(c.get('variacion')) in grupo]
    sub.__dict__.pop('_sin_bancos', None)                  # 073:RF-43: los de sus cargas, no los del de origen
    sub._creadas = None                                     # 082:RF-117: las de sus cargas, no las del de origen
    return sub


def sin_las_cargas(oraculo: Oraculo, nombres: Iterable[str]) -> Oraculo:
    """087:RF-78: el mismo oráculo sin esas cargas nuevas (su demanda tampoco queda como existente), para medir lo demás
    mientras ellas se resuelven aparte."""
    fuera = {str(n) for n in nombres}
    return _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas
                                        if str(c.get('variacion')) not in fuera))


#: 087:RF-76: pasos de la bisección de la fracción de una carga que la red admite antes de dejar de converger.
PASOS_FRACCION = 8


#: 087:RF-87: por encima de este % de su nominal, el transformador de la SED es lo que limita, antes que la línea.
TRAFO_LIMITA_PCT = 100.0


def _elemento_que_limita(m: Medida) -> dict[str, Any]:
    """La barra más baja y el tramo más cargado de una medida convergida: dónde se rompe la red al crecer la carga.

    087:RF-87: y el transformador más cargado; si pasa de su nominal y de la carga del tramo, el ``remedio`` es el
    transformador de esa SED (el primero de la escalera para una SED, más barato que llevarle otra red); si no, la línea
    si el tramo pasa de su nominal, y si tampoco, la tensión."""
    barra = min(m.u.items(), key=lambda x: x[1]) if m.u else None
    tramo = max(m.carga.items(), key=lambda x: x[1]) if m.carga else None
    trafo = max(m.carga_trafos.items(), key=lambda x: x[1]) if m.carga_trafos else None
    if trafo and trafo[1] > TRAFO_LIMITA_PCT and (tramo is None or trafo[1] >= tramo[1]):
        remedio = 'transformador'
    elif tramo and tramo[1] > TRAFO_LIMITA_PCT:
        remedio = 'linea'
    else:
        remedio = 'tension'
    return {'barra': barra[0] if barra else None, 'u_pu': round(barra[1], 4) if barra else None,
            'tramo': tramo[0] if tramo else None, 'carga_pct': round(tramo[1], 1) if tramo else None,
            'transformador': trafo[0] if trafo else None,
            'transformador_pct': round(trafo[1], 1) if trafo else None, 'remedio': remedio}


def revision_fisica(oraculo: Oraculo, fichas: Mapping[str, Any] | None = None,
                    semillas: Mapping[str, str] | None = None) -> dict[str, Any]:
    """087:RF-89: los errores físicos de la red que lee el oráculo (``revision_fisica.revisar``) y si, con sus
    correcciones, el oráculo converge con todas las cargas nuevas (``converge_con``) y sin ellas
    (``converge_sin_cargas_con``). La carga de los transformadores es la existente, sin las cargas nuevas del trabajo: la
    que pasa por ellas es obra de la escalera (RF-84). ``semillas`` (barra → alimentador): además de las barras de las
    cargas nuevas, para saber de quién es cada obra."""
    from . import revision_fisica as rf

    de = {str(c.get('nodo')): str(c.get('alimentador')) for c in oraculo.nuevas if c.get('alimentador')}
    for barra, f in (semillas or {}).items():
        nodo = oraculo.nodo_de.get(str(barra))
        if nodo is not None:
            de.setdefault(nodo, str(f))
    hallazgos = rf.revisar(oraculo.grafo, existente=oraculo._nodos, tipos=oraculo.tipos, fichas=fichas, semillas=de)
    obras = rf.obras_de(hallazgos)
    out: dict[str, Any] = {'hallazgos': hallazgos, 'obras': obras, 'converge_con': False,
                           'converge_sin_cargas_con': False}
    if obras:
        out['converge_con'] = oraculo.medir(obras, len(oraculo.nuevas)).converge
        out['converge_sin_cargas_con'] = oraculo.medir(obras, 0).converge
    return out


def con_correcciones(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]]) -> Oraculo:
    """087:RF-90: el mismo oráculo sobre la red con las correcciones físicas puestas (tramos y transformadores): la red que
    queda en DIgSILENT al aplicarlas, sobre la que se buscan las cargas que no caben y se eligen las obras."""
    avisos: list[str] = []
    ramas = oraculo._ramas_con(obras, avisos)
    nuevo = Oraculo({**oraculo.grafo, 'ramas': ramas}, oraculo.nuevas, oraculo.tipos, oraculo.exponente, oraculo.pinn,
                    motor_fases=oraculo.motor_fases, barras_alimentador=oraculo.barras_alimentador)   # 082:RF-116
    nuevo._flujos = oraculo._flujos                                                        # 082:RF-16
    return nuevo


def cargas_que_no_caben(oraculo: Oraculo, fichas: Mapping[str, Any] | None = None,
                        semillas: Mapping[str, str] | None = None) -> dict[str, Any] | None:
    """087:RF-76: antes de DIgSILENT, si «Con proyecto» converge con todas las cargas nuevas y, si no, cuáles no caben y
    por qué. ``None`` si converge con todas.

    Ica (2026-12-08): «Con proyecto» no convergía antes de ninguna obra y la escalera de IN110 probó 19 variantes en dos
    horas, todas «no aplicada: … no converge». Las que no caben se buscan como en 025:RF-43: las que solas tampoco
    convergen y, si no hay, las que basta quitar; si ninguna sola basta, las mayores hasta que converja. De cada una, su
    potencia, la fracción de ella con la que la red aún converge y el elemento que lo impide (la barra más baja y el
    tramo más cargado con esa fracción). Si ni sin cargas nuevas converge, el fallo es de la red de partida.

    087:RF-89, RF-90: antes de culpar a ninguna carga, la revisión física de la red (``revision_fisica``). Si sus
    correcciones dejan converger con todas las cargas, o hacen converger sin ellas una red que no convergía, van en
    ``correcciones_fisicas`` con ``explica`` y las cargas se buscan sobre la red corregida; si no, se dicen y se sigue
    como antes. Ica (2026-12-09): sin esto, el oráculo se rendía con ``red_sin_cargas_no_converge`` y nadie corregía nada.
    """
    nuevas = list(oraculo.nuevas)
    if oraculo.medir([], len(nuevas)).converge:
        return None
    sin_cargas = oraculo.medir([], 0).converge
    revision = revision_fisica(oraculo, fichas, semillas)                                   # 087:RF-89
    explica = bool(revision['obras']) and (revision['converge_con']
                                          or (not sin_cargas and revision['converge_sin_cargas_con']))
    fisica = {**revision, 'explica': explica} if revision['hallazgos'] else None
    if explica:                                                                             # 087:RF-90
        oraculo = con_correcciones(oraculo, revision['obras'])
        sin_cargas = True
        if revision['converge_con']:
            return {'red_sin_cargas_no_converge': False, 'culpables': [], 'por_que': {}, 'criterio': 'fisica',
                    'correcciones_fisicas': fisica}
    extra = {'correcciones_fisicas': fisica} if fisica else {}
    if not sin_cargas:
        return {'red_sin_cargas_no_converge': True, 'culpables': [], 'por_que': {}, **extra}
    nombres = [str(c.get('variacion')) for c in nuevas]

    def converge_con(grupo: Iterable[str]) -> bool:
        sub = _con_solo(oraculo, frozenset(grupo))
        return sub.medir([], len(sub.nuevas)).converge

    solas = [n for n in nombres if not converge_con([n])]
    basta = [] if solas else [n for n in nombres if converge_con(set(nombres) - {n})]
    culpables = list(solas or basta)
    if not culpables:
        # Ninguna sola lo rompe ni basta quitar una: las mayores, de una en una, hasta que converja.
        quedan = sorted(nuevas, key=lambda c: -abs(complex(float(c.get('p_mw') or 0.0), float(c.get('q_mvar') or 0.0))))
        dentro = set(nombres)
        for c in quedan:
            dentro.discard(str(c.get('variacion')))
            culpables.append(str(c.get('variacion')))
            if converge_con(dentro):
                break
    por_que: dict[str, dict[str, Any]] = {}
    for n in culpables:
        c = next(x for x in nuevas if str(x.get('variacion')) == n)
        sub = _con_solo(oraculo, frozenset([n]))
        bajo, alto, medida = 0.0, 1.0, sub.medir([], 1)
        if not medida.converge:
            medida = sub.medir([], 1, factor_nuevas=0.0)
            for _ in range(PASOS_FRACCION):
                medio = (bajo + alto) / 2
                m = sub.medir([], 1, factor_nuevas=medio)
                if m.converge:
                    bajo, medida = medio, m
                else:
                    alto = medio
        else:
            bajo = 1.0
        por_que[n] = {'alimentador': c.get('alimentador'), 'p_mw': float(c.get('p_mw') or 0.0),
                      'sola_converge': n not in solas, 'fraccion_que_cabe': round(bajo, 3),
                      **(_elemento_que_limita(medida) if medida.converge else {})}
    return {'red_sin_cargas_no_converge': False, 'culpables': culpables, 'por_que': por_que,
            'criterio': 'solas' if solas else 'basta_quitar' if basta else 'las_mayores', **extra}


def _clases_fallidas(fallidos: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    """118:RF-2: cuántos sorteos fallan por cada clase de motivo, sin nombres: lo que se guarda con la variante medida."""
    from ..dominio.modelo_obras import clases_de_motivo

    cuenta_de: dict[str, int] = {}
    for x in fallidos:
        for c in clases_de_motivo(x.get('motivos') or ()):
            cuenta_de[c] = cuenta_de.get(c, 0) + 1
    return dict(sorted(cuenta_de.items()))


def procedencia_de_sorteos(factores: Sequence[Any], p: Parametros) -> dict[str, Any]:
    """118:RF-2: con qué sorteos juzgó el oráculo: cuántos, su semilla, su secuencia y de dónde sale el factor (el de cada
    alimentador en ese instante de la curva de cabecera, el mismo de DIgSILENT, o uno común a toda la red)."""
    if not factores:
        return {'total': 0, 'semilla': None, 'secuencia': None, 'factor': 'maxima'}
    por_alimentador = all(isinstance(f, Mapping) for f in factores)
    return {'total': len(factores), 'semilla': int(p.semilla), 'secuencia': 'aleatorio',
            'factor': 'alimentador' if por_alimentador else 'comun'}


def elegir_para_k(oraculo: Oraculo, alimentadores: Sequence[Alimentador], k: int, p: Parametros,
                  factores: Sequence[float] = (), *, evaluaciones_bayes: int = EVALUACIONES_BAYES,
                  permutaciones: int = PERMUTACIONES_SHAPLEY, semilla: int = 0,
                  pareto: bool = True, valle: Mapping[str, Any] | None = None,
                  progreso: Callable[[str], None] | None = None, absoluto: bool = False,
                  bayesiana: bool = False) -> dict[str, dict[str, Any]]:
    """Por alimentador con cargas entre las k: el orden en que DIgSILENT debe confirmar (RF-5),
    con la bayesiana primero si cumple y cuesta menos (RF-12), el frente (RF-13) y el reparto de
    Shapley del costo de la elegida entre sus cargas (RF-15). ``progreso``: ver :func:`seleccion_por_alimentador`.
    ``absoluto`` y ``bayesiana``: el criterio de DIgSILENT (082:RF-128, RF-129); el de la norma, también en lo que se
    explora con el flujo físico, para que no se busque lo que DIgSILENT rechazará."""
    criterio = {'absoluto': absoluto, 'bayesiana': bayesiana}
    campos = ('maxima', 'fraccion', 'motivos', 'perdidas_kw', 'v_min', 'aproximada', 'valle', 'valle_motivos',
              'valle_u_max', 'valle_nodo', 'valle_fecha', 'valle_sin_comprobar', 'valle_casos',   # 073:RF-30
              'v_min_juzgadas',                                                                    # 087:RF-69
              'dudosa', 'carga_max',                                                               # 082:RF-133, RF-135
              'sorteos_medidos', 'clases_fallidas')                                                # 118:RF-2
    # Explorar (bayesiana, frente, Shapley) con el flujo físico, en milisegundos; el PINN juzga solo
    # las candidatas (RF-17). Con el PINN en cada combinación, NA293 + NA295 (2026-11-01) pasaba de 7 min.
    rapido = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    rapido.pinn = None
    out: dict[str, dict[str, Any]] = {}
    for a in alimentadores:
        suyas = oraculo.activas(k, a.nombre)
        if not suyas:
            continue
        tabla = []
        for n, v in enumerate(a.variantes, 1):
            if progreso is not None and n % BLOQUE_PROGRESO == 0:
                progreso(f'{a.nombre}: {n} de {len(a.variantes)} variantes evaluadas con el oráculo.')
            e = oraculo.evaluar(v.obras, k, p, factores, a.nombre, valle, **criterio)
            tabla.append({'variante': v, 'cumple': cumple_en(e, p),
                          'costo_anual': a.costo(v, e.get('perdidas_kw')), **{x: e.get(x) for x in campos}})
        bayes = None
        if a.espacio is not None and evaluaciones_bayes > 0:
            # Con la máxima, que descarta casi todo; los sorteos, solo a lo que la cumple (abajo).
            # Con los 200 sorteos en cada combinación, NA293 + NA295 (2026-11-01) pasaba de 15 min.
            vistas = [0]

            def valorar(v: Variante, a=a):
                vistas[0] += 1
                if progreso is not None and vistas[0] % BLOQUE_PROGRESO == 0:
                    progreso(f'{a.nombre}: {vistas[0]} de {evaluaciones_bayes} combinaciones de la búsqueda bayesiana.')
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle, absoluto=absoluto)   # 073:RF-21
                return a.costo(v, e.get('perdidas_kw')), cumple_en(e, p), e
            bayes = buscar_combinacion(a.espacio, valorar, evaluaciones=evaluaciones_bayes, semilla=semilla)
            if bayes['variante'] is not None:
                e = oraculo.evaluar(bayes['variante'].obras, k, p, factores, a.nombre, valle, **criterio)
                tabla.append({'variante': bayes['variante'], 'cumple': cumple_en(e, p),
                              'costo_anual': a.costo(bayes['variante'], e.get('perdidas_kw')),
                              'bayesiana': True, **{x: e.get(x) for x in campos}})
        frente = None
        if pareto and a.espacio is not None:
            medidas = [0]

            def medir(v: Variante, a=a):
                medidas[0] += 1
                if progreso is not None and medidas[0] % (4 * BLOQUE_PROGRESO) == 0:
                    progreso(f'{a.nombre}: {medidas[0]} combinaciones del frente de costo, pérdidas y tensión.')
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle, absoluto=absoluto)   # 073:RF-21
                return a.costo(v, e.get('perdidas_kw')), e.get('perdidas_kw'), e.get('v_min'), cumple_en(e, p)
            frente = frente_pareto(a.espacio, medir, semilla=semilla)
            # 087:RF-113: el frente se mide solo con la máxima; sus combinaciones, de la más barata a la más cara, se
            # juzgan como las de la escalera (con los sorteos) hasta la primera que cumple, y entran en la tabla. CA101
            # (Chincha, 2026-12-14): la bayesiana elegía la más barata con 0,951 p.u. en la máxima y el 75 % de los
            # sorteos, y el frente tenía combinaciones de terna y sección por tramos con 0,96 a 0,99 que nunca se juzgaban.
            vistas_tabla, hallada = {t['variante'].nombre for t in tabla}, False
            for fila in frente['frente']:
                v = fila.pop('_variante', None)
                if hallada or v is None or v.nombre in vistas_tabla:
                    continue
                vistas_tabla.add(v.nombre)
                e = oraculo.evaluar(v.obras, k, p, factores, a.nombre, valle, **criterio)
                hallada = cumple_en(e, p)
                tabla.append({'variante': v, 'cumple': hallada, 'costo_anual': a.costo(v, e.get('perdidas_kw')),
                              'pareto': True, **{x: e.get(x) for x in campos}})
        buenas = sorted((t for t in tabla if t['cumple'] and t['costo_anual'] is not None),
                        key=lambda t: (rango_escalon(t['variante'].escalones), t['costo_anual'], t['variante'].nombre))
        cercanas = sorted((t for t in tabla if not (t['cumple'] and t['costo_anual'] is not None)),
                          key=lambda t: (not t.get('maxima'), -(t.get('fraccion') or 0.0),
                                         -(t.get('v_min') or 0.0), t['variante'].nombre))
        shapley = None
        if buenas:
            candidatas = [t['variante'] for t in buenas]

            def costo_grupo(grupo: frozenset[str], a=a):
                sub = _con_solo(rapido, grupo)
                n = len(sub.nuevas)
                if cumple_en(sub.evaluar([], n, p, (), a.nombre, valle, absoluto=absoluto), p):
                    return 0.0
                for v in candidatas:
                    e = sub.evaluar(v.obras, n, p, (), a.nombre, valle, absoluto=absoluto)   # 073:RF-21
                    if cumple_en(e, p):
                        return a.costo(v, e.get('perdidas_kw'))
                return None
            shapley = reparto_shapley([str(c.get('variacion')) for c in suyas], costo_grupo, semilla, permutaciones)
        elegida = buenas[0]['variante'].nombre if buenas else None
        if frente and elegida:
            for fila in frente['frente']:
                fila['elegida'] = fila['variante'] == elegida
        resumen_bayes = None
        if bayes:
            resumen_bayes = {x: bayes[x] for x in ('evaluaciones', 'distintas', 'agotado', 'cumplen', 'costo_anual')}
            resumen_bayes['variante'] = bayes['variante'].nombre if bayes['variante'] else None
        out[a.nombre] = {'orden': [t['variante'] for t in buenas + cercanas], 'elegida': elegida,
                         'tabla': [{**{x: t.get(x) for x in t if x != 'variante'}, 'nombre': t['variante'].nombre}
                                   for t in buenas + cercanas],
                         'bayesiana': resumen_bayes, 'pareto': frente, 'shapley': shapley,
                         'sorteo': procedencia_de_sorteos(factores, p)}                          # 118:RF-2
    return out



# =========================================================================== 098:RF-21 a RF-27: transferir por un enlace que ya existe
#: 087:RF-67: la caída del oráculo desde su fuente a partir de la cual la de DIgSILENT se toma en proporción (098:RF-30);
#: por debajo, la proporción entre dos caídas casi nulas no significa nada y se suma la diferencia. Sustituye al tope de
#: 0,5 a 3,0, que en Pisco (2026-12-03) dejaba 349 de 487 barras sin llegar a lo medido.
CAIDA_MIN_PU = 0.002
#: Transferencias que el oráculo deja pasar a la combinación con la escalera y a DIgSILENT (098:RF-26).
TRANSFERENCIAS_A_CONFIRMAR = 3
#: Búsqueda bayesiana de bancos con la topología de cada transferencia: menos que la de la escalera, porque se repite
#: por transferencia (098:RF-25).
EVALUACIONES_CON_TRANSFERENCIA = 60


@dataclass
class EspacioConObra(Espacio):
    """El espacio de la escalera con una obra fija delante: la transferencia, y bancos, sección o terna sobre ella."""
    fija: Variante | None = None

    def obras(self, bancos: Sequence[int], por_tramo: Sequence[str]) -> Variante:
        v = super().obras(bancos, por_tramo)
        if self.fija is None:
            return v
        obras = list(self.fija.obras) + list(v.obras)
        cantidades = dict(self.fija.cantidades)
        for k, x in v.cantidades.items():
            cantidades[k] = cantidades.get(k, 0.0) + x
        escalones = tuple(dict.fromkeys(tuple(self.fija.escalones) + tuple(v.escalones)))
        nombre = self.fija.nombre + ('' if not v.obras else ' + ' + v.nombre)
        return Variante(nombre, escalones, obras, cantidades)


def transferencias_con_oraculo(oraculo: Oraculo, a: Alimentador, candidatas: Sequence[Variante], k: int, p: Parametros,
                               *, valle: Mapping[str, Any] | None = None, confirmar: int = TRANSFERENCIAS_A_CONFIRMAR,
                               evaluaciones_bayes: int = EVALUACIONES_CON_TRANSFERENCIA,
                               semilla: int = 0, absoluto: bool = False) -> tuple[list[Variante], dict[str, Any]]:
    """098:RF-25, RF-26: qué transferencias por enlace existente pasan a competir, y con qué obras encima.

    Cada maniobra candidata se juzga en el oráculo con la máxima (flujo físico, en milisegundos): la que no converge
    o deja la red peor que sin obra se descarta con su motivo. De las demás, las ``confirmar`` de tensión mínima más
    alta pasan solas y, encima de su topología, se vuelve a buscar la escalera desde los bancos: las variantes de bancos
    de la escalera con la transferencia delante y la bayesiana del espacio del alimentador (087:RF-55, RF-56). Lo que
    sale compite por costo con lo demás en :func:`elegir_para_k`, con los sorteos, y DIgSILENT solo confirma lo
    mejor (087:RF-39, RF-40). Usuario, 2026-11-07: «una vez transferido, debería probar con bancos de nuevo».
    """
    resumen: dict[str, Any] = {'generadas': len(candidatas), 'descartadas': [], 'pasan': [], 'combinadas': 0,
                               'flujos': 0}
    if not candidatas:
        return [], resumen
    rapido = _con_solo(oraculo, frozenset(str(c.get('variacion')) for c in oraculo.nuevas))
    rapido.pinn = None
    antes = rapido.evaluaciones
    # 082:RF-129: con la norma si DIgSILENT confirmará con ella (``objetivo_absoluto``).
    sin = rapido.evaluar([], k, p, (), a.nombre, valle, absoluto=absoluto)
    juzgadas = []
    for v in candidatas:
        e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle, absoluto=absoluto)
        # 098:RF-47: la transferencia del operador se mide siempre en DIgSILENT: el usuario pide que se evalúe y que el
        # informe diga si resuelve (098:RF-44), aunque el oráculo vea que la red baja.
        # También toda transferencia por un enlace que ya existe (obra «maniobra»): CA191 + CHN192 (2026-11-07), las dos
        # por «Breaker/Switch(1)», el mismo corte del operador entre ellas, se descartaban por bajar de 0,803 a 0,793.
        del_operador = (v.nombre.startswith('la transferencia del operador')
                        or any(o.get('clase') == 'maniobra' for o in v.obras))
        if e.get('v_min') is None:
            if del_operador:
                # 098:RF-64: tampoco se descarta porque el flujo del oráculo no converja: quien juzga si converge es
                # DIgSILENT, en físico. Ica (2026-12-12): las dos de IN111 a TA121 por su enlace se descartaban así sin
                # medirse; el usuario: «si deben converger debe ser en físico en DIgSILENT».
                juzgadas.append((False, True, 0.0, v.nombre, v, e))
                continue
            resumen['descartadas'].append({'nombre': v.nombre, 'motivo': 'el flujo del oráculo no converge'})
            continue
        if (not del_operador and sin.get('v_min') is not None and e['v_min'] < sin['v_min'] - p.tolerancia_pu
                and not cumple_en(e, p)):
            resumen['descartadas'].append({'nombre': v.nombre, 'motivo': f"la tensión mínima baja de {sin['v_min']:.3f} "
                                           f"a {e['v_min']:.3f} p.u."})
            continue
        juzgadas.append((not del_operador, not cumple_en(e, p), -float(e['v_min']), v.nombre, v, e))
    juzgadas.sort(key=lambda t: t[:4])
    juzgadas = [t[1:] for t in juzgadas]
    pasan = [t[3] for t in juzgadas[:max(1, int(confirmar))]]
    for t in juzgadas[max(1, int(confirmar)):]:
        resumen['descartadas'].append({'nombre': t[2], 'motivo': f'el oráculo da otras {confirmar} mejores '
                                                                 f'(tensión mínima {-t[1]:.3f} p.u.)'})
    out = list(pasan)
    resumen['pasan'] = [v.nombre for v in pasan]
    bancos = [v for v in a.variantes if v.escalones and set(v.escalones) <= {'bancos'}]
    for t in pasan:
        for b in bancos:                       # la escalera de bancos, otra vez, sobre la topología transferida
            out.append(Variante(f'{t.nombre} + {b.nombre}', tuple(dict.fromkeys(tuple(t.escalones) + tuple(b.escalones))),
                                list(t.obras) + list(b.obras), {**t.cantidades, **b.cantidades}))
            resumen['combinadas'] += 1
        if a.espacio is not None and evaluaciones_bayes > 0:
            espacio = EspacioConObra(**{f.name: getattr(a.espacio, f.name) for f in fields(Espacio)}, fija=t)

            def valorar(v: Variante):
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle, absoluto=absoluto)
                return a.costo(v, e.get('perdidas_kw')), cumple_en(e, p), e
            hallada = buscar_combinacion(espacio, valorar, evaluaciones=evaluaciones_bayes, semilla=semilla)
            if hallada['variante'] is not None and hallada['variante'].obras != t.obras:
                out.append(hallada['variante'])
                resumen['combinadas'] += 1
    resumen['flujos'] = rapido.evaluaciones - antes
    return out, resumen


#: 118:RF-32: el tramo que el juicio del oráculo da por sobrecargado.
_PASA_AL = re.compile(r'^(\S+) pasa al [\d.,]+ ?%')
#: 118:RF-32: el tramo de un motivo de carga del juicio («pasa al», «sigue sobre su límite»).
_TRAMO_DEL_MOTIVO = re.compile(r'^(\S+) (?:pasa al|sigue sobre su límite)')


def refuerzo_hasta_cumplir(ora: 'Oraculo', obras: Sequence[Mapping[str, Any]], p: Any, alimentadores: Sequence[str | None],
                           cabecera: str, tipo: Mapping[str, Any], *, pasos: int = 12,
                           q_banco_kvar: float = 600.0, margen: float = 0.9, k: int = 0,
                           absoluto: bool = True) -> dict[str, Any]:
    """118:RF-32: lo que la troncal nueva necesita además de sí misma, hallado por el oráculo: sección con el conductor de la
    troncal en los tramos que pasan de su carga máxima, terna en el camino hasta la barra que queda más baja y, si ya no
    quedan tramos que reforzar, un banco en esa barra; paso a paso hasta que los ``alimentadores`` cumplen.

    Devuelve ``{'cumple', 'obras' (las de refuerzo), 'v_min', 'motivos'}``.

    Chincha (2026-12-15): la troncal de 240 mm² hasta la barra de la carga nueva más grande de TM105 dejaba la red a
    0,777 p.u. y dos tramos de TM105 al 202 %; DIgSILENT probaba la troncal sola, forma por forma, y la zona iba a la SET
    nueva. El oráculo, con sección en los tramos sobrecargados y terna en el camino, la dejaba en norma en menos de un
    segundo. Usuario: «el oráculo ya le entrega todo resuelto; DIgSILENT solo valida y corre el flujo»."""
    juzgar = list(alimentadores) or [None]
    barras = {b for f in juzgar if f for b in (ora.barras_alimentador.get(str(f)) or ())}
    extra: list[dict[str, Any]] = []
    reforzados: set[str] = set()
    abiertas = {nombre_corto(str(a)) for o in obras for a in o.get('abrir') or ()}

    def juicio(todas: list[Mapping[str, Any]]) -> dict[str, Any]:
        # Absoluto, como lo confirma DIgSILENT (`--anio-problemas`). Chincha (2026-12-15): en relativo, con la red de
        # partida sin converger, la cola de TM105 a 0,773 p.u. no contaba; el oráculo daba por buena la troncal y DIgSILENT no.
        js = [ora.evaluar(todas, k, p, alimentador=f, absoluto=absoluto) for f in juzgar]
        # Solo cuenta lo que DIgSILENT mide del alimentador: el tramo de otro (TM102 en Chincha) o la acometida de un
        # cliente fuera de su ElmFeeder no se confirma allí ni se puede reforzar como obra suya.
        motivos = [m for j in js for m in j.get('motivos') or []
                   if not ((mo := _TRAMO_DEL_MOTIVO.match(str(m))) and not de_la_zona(mo.group(1)))]
        return {'cumple': not motivos and not any(j.get('no_modelado') for j in js),
                'v_min': min((float(j['v_min']) for j in js if j.get('v_min') is not None), default=None),
                'motivos': motivos}

    def camino(destino: str) -> list[str]:
        # El camino por las ramas cerradas desde la barra de la SET; la troncal nueva no tiene terna que poner.
        ady: dict[str, list[tuple[str, str, str]]] = {}
        for r in ora._ramas:
            nombre = nombre_corto(str(r.get('id')))
            if r.get('cerrada', True) is False or nombre in abiertas:
                continue
            a, b = nombre_corto(str(r.get('desde'))), nombre_corto(str(r.get('hasta')))
            for x, y in ((a, b), (b, a)):
                ady.setdefault(x, []).append((y, nombre, str(r.get('clase') or 'ElmLne')))
        padre: dict[str, tuple[str, str, str] | None] = {cabecera: None}
        cola = [cabecera]
        while cola:
            u = cola.pop(0)
            for v, nombre, clase in ady.get(u, ()):
                if v not in padre:
                    padre[v] = (u, nombre, clase)
                    cola.append(v)
        out, n = [], destino
        while padre.get(n):
            u, nombre, clase = padre[n]
            if clase == 'ElmLne':
                out.append(nombre)
            n = u
        return out[::-1] if n == cabecera else []

    # El tramo es del alimentador si sus dos extremos están en las barras de media que DIgSILENT da para él. Chincha
    # (2026-12-15): con el reparto de nodos del oráculo, que sigue toda rama cerrada, entraban la acometida de un
    # cliente y tramos de TM102; DIgSILENT los rechazaba uno a uno («no es del alimentador») y deshacía la orden entera.
    del_alimentador = {r for r, ext in ora._extremos.items() if ext and ext <= barras}

    def de_la_zona(rama: str) -> bool:
        return not barras or rama in del_alimentador

    def sube_capacidad(rama: str) -> bool:
        # 042:RF-99: una sección solo si el conductor nuevo lleva más corriente que el que hay; si no, terna. Chincha
        # (2026-12-15): la acometida de Harduk (0,37 kA) pasaba a AA120 (0,34 kA) y subía del 120 % al 132 %.
        i = ora.rama_de.get(rama)
        return i is None or float(tipo.get('sline') or 0.0) > float(ora._ramas[i].get('inom_ka') or 0.0) * 1.0001

    e = juicio(list(obras))
    for _ in range(max(0, int(pasos))):
        if e['cumple']:
            break
        m = ora.medir([*obras, *extra], k)
        clase_de = {nombre_corto(str(r.get('id'))): str(r.get('clase') or 'ElmLne') for r in ora._ramas}
        # Los tramos que el juicio reclama («X pasa al N %») son los que cuentan: con las barras de media del alimentador,
        # la acometida de un cliente (Harduk en TM105) no está en ellas y el filtro por barras la dejaba sin reforzar.
        reclamados = {mo.group(1) for t in e['motivos'] if (mo := _PASA_AL.match(str(t))) and de_la_zona(mo.group(1))}
        # Con margen: los que pasan de ``margen`` de la carga máxima entran juntos. Chincha (2026-12-15): de uno en uno, cada
        # paso dejaba otro tramo de TM105 en el 100,x % y los doce pasos se iban sin cumplir.
        hay_reclamo = bool(reclamados) or any(c and c > p.cargabilidad_max_pct for c in (m.carga or {}).values())
        sobre = sorted(r for r, c in (m.carga or {}).items()
                       if hay_reclamo and c and c > p.cargabilidad_max_pct * margen and clase_de.get(r) == 'ElmLne'
                       and r not in reforzados and (r in reclamados or de_la_zona(r)))
        if sobre:
            seccion = [r for r in sobre if sube_capacidad(r)]
            terna = [r for r in sobre if r not in seccion]
            if seccion:
                extra.append({'clase': 'seccion', 'tramos': seccion, 'tipo': {'nombre': tipo['nombre']}})
            if terna:
                extra.append({'clase': 'terna', 'tramos': terna, 'tipo': {'nombre': tipo['nombre']}})
            reforzados.update(sobre)
        elif m.converge:
            bajas = sorted((u, b) for b, u in m.u.items() if u is not None and (not barras or b in barras))
            if not bajas or bajas[0][0] >= p.tension_min_pu:
                break
            tramos = [t for t in camino(bajas[0][1]) if t not in reforzados and t in ora.rama_de and de_la_zona(t)]
            if tramos:
                extra.append({'clase': 'terna', 'tramos': tramos, 'tipo': {'nombre': tipo['nombre']}})
                reforzados.update(tramos)
            else:
                extra.append({'clase': 'condensador', 'barra': bajas[0][1], 'q_kvar': float(q_banco_kvar)})
        else:
            break
        e = juicio([*obras, *extra])
    # Una obra por clase: DIgSILENT crea una variación por obra, y veinte secciones de un tramo serían veinte variaciones.
    juntas: list[dict[str, Any]] = []
    for clase in ('seccion', 'terna'):
        tramos = [t for o in extra if o['clase'] == clase for t in o['tramos']]
        if tramos:
            juntas.append({'clase': clase, 'tramos': list(dict.fromkeys(tramos)), 'tipo': {'nombre': tipo['nombre']}})
    juntas += [o for o in extra if o['clase'] == 'condensador']
    km = sum(largo_de_rama(ora._ramas[ora.rama_de[t]]) or 0.0 for o in juntas for t in o.get('tramos') or ()
             if t in ora.rama_de)
    return {**e, 'obras': juntas, 'km': km}


# =========================================================================== 118:RF-2: sorteos como DIgSILENT
def alimentador_de_cada_nodo(oraculo: Oraculo) -> dict[str, str]:
    """118:RF-2: el alimentador de cada nodo del grafo, para escalar su demanda con el factor del suyo.

    ``barras_alimentador`` solo trae las barras de media; las cargas cuelgan de la barra de baja de cada SED. Cada corte
    del grafo (``digital_twin.subred.cortes``, lo que cuelga de una cabecera) es del alimentador con más barras de media
    en él, y todos sus nodos van con su factor. Un nodo fuera de todo corte (la barra de la SET) no lleva factor."""
    de_barra = {str(b): str(f) for f, bs in (oraculo.barras_alimentador or {}).items() for b in bs or ()}
    out: dict[str, str] = {}
    if not de_barra:
        return out
    from collections import Counter

    for c in _cortes_o_ninguno(oraculo):
        votos = Counter(de_barra[nombre_corto(n)] for n in c.nodos if nombre_corto(n) in de_barra)
        if votos:
            f = votos.most_common(1)[0][0]
            out.update({str(n): f for n in c.nodos})
    return out


def medir_con_demanda(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]], k: int, demanda: Mapping[str, float],
                      alimentador: str | None = None, *, alimentador_de: Mapping[str, str] | None = None) -> Medida:
    """118:RF-2: el flujo con cada alimentador del plan en su factor y los demás en su máxima (``obras_pf._Sorteo``).

    Como :meth:`Oraculo.medir` con ``factor`` 1, pero la demanda existente de cada nodo por el factor de su alimentador
    (``sorteos_criterio.factor_de_nodo``; P y Q por igual, como ``scale0``) y las cargas nuevas sin escalar. Siempre con
    el sistema entero: la tensión de la SET depende de lo que pida cada alimentador, y la subred (082:RF-24) la toma de
    un flujo con un solo factor para todos."""
    from ..dominio.sorteos_criterio import factor_de_nodo

    base = getattr(oraculo, '_padre', oraculo)
    de = alimentador_de_cada_nodo(base) if alimentador_de is None else alimentador_de
    m, sis, ramas, s, existente = base._pedido(obras, k, 1.0, alimentador)
    escala = np.array([factor_de_nodo(str(n), de, demanda) for n in m.ids])
    escalada = existente * escala
    s = s + escalada - existente
    base._contar()
    sol = resolver_red(sis, s, exponente=base.exponente, s_patron=escalada, motor=base.motor_fases)
    return base._medida(obras, m, ramas, s, sol)


#: 082:RF-140: los sorteos que se resuelven juntos. Una variante que falla para pronto: un lote mayor calcularía de más.
SORTEOS_POR_LOTE = 16
#: 082:RF-140: lo medido sin obras que guarda un oráculo, uno por demanda (los sorteos del plan son 200 como mucho).
MAX_SIN_OBRAS = 200


def _sin_obras_guardado(base: Oraculo) -> OrderedDict:
    """082:RF-140: lo medido sin obras en cada demanda, del propio oráculo: es la misma red para todas sus variantes.

    Los oráculos derivados copian el ``__dict__``; con otra red no vale lo guardado por el original, así que va con la
    identidad de quien lo midió."""
    dueno = (id(base), id(base.pinn))
    guardado = base.__dict__.get('_sin_obras')
    if guardado is None or guardado[0] != dueno:
        guardado = base.__dict__['_sin_obras'] = (dueno, OrderedDict())
    return guardado[1]


def medir_demandas(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]], k: int, demandas: Sequence[Mapping[str, float]],
                   alimentador: str | None = None, *, alimentador_de: Mapping[str, str] | None = None) -> list[Medida]:
    """082:RF-140: :func:`medir_con_demanda` de muchas demandas sobre la misma red, en un lote y con todos los núcleos."""
    from ..dominio.sorteos_criterio import factor_de_nodo

    if not demandas:
        return []
    base = getattr(oraculo, '_padre', oraculo)
    de = alimentador_de_cada_nodo(base) if alimentador_de is None else alimentador_de
    m, sis, ramas, s, existente = base._pedido(obras, k, 1.0, alimentador)
    escaladas = []
    for demanda in demandas:
        escala = np.array([factor_de_nodo(str(n), de, demanda) for n in m.ids])
        escaladas.append(existente * escala)
    totales = [s + e - existente for e in escaladas]
    for _ in demandas:
        base._contar()
    sols = resolver_red_lote(sis, totales, exponente=base.exponente, patrones=escaladas, hilos=0, motor=base.motor_fases)
    return [base._medida(obras, m, ramas, t, sol) for t, sol in zip(totales, sols, strict=True)]


def sorteos_como_digsilent(oraculo: Oraculo, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros,
                           sorteos: Sequence[Mapping[str, Any]], alimentadores: Sequence[str],
                           alimentador: str | None = None, *, bayesiana: bool = True, absoluto: bool = False,
                           sin_de: dict[int, Medida] | None = None) -> dict[str, Any]:
    """118:RF-2: los sorteos de una variante juzgados como en DIgSILENT: los mismos instantes (los ``sorteos`` del plan,
    ``escalera_optima.sorteos_o_maxima``), la misma demanda de cada uno (:func:`medir_con_demanda` con los
    ``alimentadores`` del plan: el evaluado y los vecinos de sus maniobras), las mismas barras (las de las cargas nuevas y
    lo que mide ``obras_pf.medida_para_criterio``, 082:RF-116, RF-117) y la misma regla por etapas y con la parada
    bayesiana (``sorteos_criterio.juzgar_sorteos``).

    ``sin_de``: lo medido sin obras en cada sorteo, que no cambia entre variantes (DIgSILENT también lo mide una vez,
    087:RF-28); se rellena al pedirlo.

    082:RF-142: cada sorteo se juzga como la máxima: la barra de baja de una carga nueva con la de media de su SED y
    ``absoluto`` (098:RF-60), que ``obras_pf.py`` también aplica a los sorteos. Devuelve además ``motivos`` (por sorteo
    fallido) y ``seguros`` (los que cumplen también en el peor caso)."""
    from ..dominio import sorteos_criterio as sc

    base = getattr(oraculo, '_padre', oraculo)
    de = alimentador_de_cada_nodo(base)
    # 082:RF-144: los sorteos se miden con el sistema entero; los juzga él, que conoce los extremos de todos los tramos. La
    # subred no conoce los de los demás alimentadores y no los apartaba.
    barras = base.barras_de(k, alimentador)
    juzgadas = base._fuera_de_lo_medido(obras, k, alimentador)                                     # 082:RF-116
    sin_de = {} if sin_de is None else sin_de
    con_de: dict[int, Medida] = {}
    guardado = _sin_obras_guardado(base)

    def medir_desde(i: int) -> None:
        # 082:RF-140: Chincha (2026-12-17): cada variante volvía a medir los 50 sorteos de la red sin obras, y todos uno a
        # uno: 333 de los 755 s de un alimentador.
        lote = list(range(i, min(i + SORTEOS_POR_LOTE, len(sorteos))))
        demandas = {j: sc.demanda_del_sorteo(sorteos[j], alimentadores) for j in lote}
        claves = {j: tuple(sorted(d.items())) for j, d in demandas.items()}
        faltan = [j for j in lote if j not in sin_de and claves[j] not in guardado]
        for j, x in zip(faltan, medir_demandas(base, [], 0, [demandas[j] for j in faltan], alimentador_de=de), strict=True):
            guardado[claves[j]] = x
        for j in lote:
            if j not in sin_de:
                sin_de[j] = guardado[claves[j]]
        while len(guardado) > MAX_SIN_OBRAS:
            guardado.popitem(last=False)
        con_de.update(zip(lote, medir_demandas(base, obras, k, [demandas[j] for j in lote], alimentador, alimentador_de=de),
                          strict=True))

    def cumple_en(i: int) -> bool:
        if i not in con_de:
            medir_desde(i)
        s = base._solo(base._sin_lo_creado(base._con_barras_de_carga(sin_de[i].para_criterio(), barras)), juzgadas)
        c = base._solo(base._con_barras_de_carga(con_de.pop(i).para_criterio(), barras), juzgadas)
        bien, por_que = cumple(s, c, barras, p, absoluto=absoluto)
        if not bien:
            motivos[i] = list(por_que)
        elif cumple_con_margen(s, c, barras, p, absoluto=absoluto):
            seguros.add(i)
        return bien

    motivos: dict[int, list[str]] = {}
    seguros: set[int] = set()
    j = sc.juzgar_sorteos(cumple_en, len(sorteos), sc.CriterioSorteos.de_parametros(p, bayesiana=bayesiana))
    return {**j, 'motivos': motivos, 'seguros': len(seguros)}

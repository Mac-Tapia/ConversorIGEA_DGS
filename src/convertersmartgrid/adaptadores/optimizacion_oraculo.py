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
VERSION_ORACULO = '2026-12-09.5'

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
                largo, por_km = r.get('largo_km'), float(tipo.get('rline') or 0.0)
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
            if clase not in ('terna', 'seccion'):
                continue
            for nombre in self._tramos_de_la_obra(o, avisos):
                i = self.rama_de.get(str(nombre))
                if i is None:
                    faltan.append(f'el tramo {nombre} no está en el grafo')
                    continue
                r, c = ramas[i], de_la_rama(i)
                largo = r.get('largo_km')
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
        return tuple(sorted((o.get('clase'), tuple(o.get('tramos') or ()),
                             str((o.get('tipo') or {}).get('nombre')),
                             tuple(sorted((o.get('capacidad_terna_a') or {}).items())),
                             tuple(sorted((o.get('cambia_tipo') or {}).items())),                # 042:RF-104
                             str(o.get('tramo') or ''), str(o.get('enlace') or ''),              # 098:RF-21
                             str(o.get('transformador') or ''), float(o.get('kva') or 0.0),     # 087:RF-87
                             int(o.get('unidades') or 0), float(o.get('uk_pct') or 0.0))
                            for o in obras if o.get('clase') in ('terna', 'seccion', 'maniobra', 'transformador')))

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

    def medir(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float = 1.0,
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
                                     patrones=[hechos[i][1][4] for i in indices], motor=self.motor_fases)
            for i, sol in zip(indices, sols, strict=True):
                self._contar()
                obras, (m, _, ramas, s, _) = hechos[i]
                out[i] = self._medida(obras, m, ramas, s, sol)
        return out  # type: ignore[return-value]

    def _contar(self) -> None:
        self.evaluaciones += 1
        self._flujos[0] += 1

    def _pedido(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float = 1.0,
                alimentador: str | None = None, *, factor_q: float | None = None, factor_nuevas: float = 1.0):
        """La red de la variante y su demanda (p.u.): la total y la existente, que es la que sigue el reparto de fases de
        lo leído (082:RF-21); las cargas nuevas y los bancos de la variante van por igual en las fases de su barra."""
        avisos: list[str] = []
        m, sis, ramas = self._sistema(obras, avisos)
        pos = {n: i for i, n in enumerate(m.ids)}
        fq = factor if factor_q is None else factor_q
        # 087:RF-66: ``q_mvar`` es la neta de los bancos (045:RF-3) y el resolvedor ya los pone como admitancia
        # (``m.s_shunt``): aquí va la carga bruta, y el banco no se escala con la demanda (``escalar_nodo``). Pisco
        # (2026-12-03): con la neta, cada banco contaba dos veces y el sesgo frente a DIgSILENT era de +0,035 p.u.
        existente = np.array([complex(float(self._nodos[n].get('p_mw') or 0.0) * factor,
                                      (float(self._nodos[n].get('q_mvar') or 0.0)
                                       + float(self._nodos[n].get('banco_q_mvar') or 0.0)) * fq)
                              for n in m.ids]) / S_BASE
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
                if m.inom[e] > 0 and m.ramas[e] in self._lineas:
                    corto = nombre_corto(m.ramas[e])
                    carga[corto] = float(100.0 * corriente[e] / m.inom[e]) * self.correccion_corriente.get(corto, 1.0)   # 087:RF-68
                elif m.inom[e] > 0 and m.ramas[e] in trafos:                                    # 087:RF-87
                    carga_trafos[nombre_corto(m.ramas[e])] = float(100.0 * corriente[e] / m.inom[e])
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

    def en_valle(self, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros, valle: Mapping[str, Any] | None,
                 alimentador: str | None = None) -> dict[str, Any]:
        """La variante en cada punto de valle, con el criterio de siempre (073:RF-17, RF-23, RF-30).

        Sin las cargas nuevas y con ellas (RF-39): pueden ingresar en cualquier momento, y sin ellas es
        el peor caso para la sobretensión. Tiene que cumplir en los dos. Sin puntos, ``valle`` es
        ``None``: no comprobado, nunca «cumple» (RF-24, RF-31).
        """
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
                ok, motivos = cumple(self._solo(self._sin_lo_creado(sin.para_criterio()), juzgadas),
                                     self._solo(con.para_criterio(), juzgadas), barras, p)
                anotar_punto(out, pt, caso, ok, motivos, con.u)
        return out

    def evaluar(self, obras: Sequence[Mapping[str, Any]], k: int, p: Parametros,
                factores: Sequence[float] = (), alimentador: str | None = None,
                valle: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Si la variante cumple con k cargas en la máxima, en qué fracción de los sorteos
        (025:RF-50, RF-52b) y en valle (073:RF-17), en la forma de ``escalera_optima.elegir``."""
        barras = self.barras_de(k, alimentador)
        con = self.medir(obras, k, 1.0, alimentador)
        sin = self.medir([], 0)
        juzgadas = self._fuera_de_lo_medido(obras, k, alimentador)                                  # 082:RF-116
        # 082:RF-117: sin las barras que crean las cargas nuevas, que en DIgSILENT no existen en «Sin proyecto».
        ok, motivos = cumple(self._solo(self._sin_lo_creado(sin.para_criterio()), juzgadas),
                             self._solo(con.para_criterio(), juzgadas), barras, p)
        # 082:RF-111: lo que el oráculo no pudo aplicar no se mide como DIgSILENT: la falta de un dato no es un «cumple».
        faltan = self.no_modelado(obras)
        if faltan:
            ok, motivos = False, [f'el oráculo no puede modelar la variante: {faltan[0]}', *motivos][:5]
        fraccion = None
        if ok and factores:
            # 082:RF-25: los sorteos son la misma red con otra demanda: en un lote, no uno a uno.
            medidas = self.medir_lote([x for f in factores for x in ((obras, k, f, alimentador), ([], 0, f))])
            buenos = sum(cumple(self._solo(self._sin_lo_creado(medidas[2 * i + 1].para_criterio()), juzgadas),
                                self._solo(medidas[2 * i].para_criterio(), juzgadas), barras, p)[0]
                         for i in range(len(factores)))
            fraccion = buenos / len(factores)
        # 087:RF-69: Pisco (2026-12-03), la ``v_min`` guardada era la de todo el sistema y no explicaba el rechazo: el
        # criterio juzga las barras de las cargas nuevas, y su mínima va aparte.
        juzgadas = [con.u[b] for b in barras if b in con.u]
        return {'maxima': ok, 'fraccion': fraccion, 'motivos': motivos,
                'perdidas_kw': con.perdidas_kw, 'v_min': con.v_min, 'aproximada': con.aproximada,
                'v_min_juzgadas': min(juzgadas) if juzgadas else None,
                **self.en_valle(obras, k, p, valle, alimentador)}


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
    def tension_de_su_set(self, k: int, factor: float = 1.0, factor_q: float | None = None,
                          factor_nuevas: float = 1.0) -> float | None:
        """La tensión del sistema entero en la barra de la SET con esa demanda y las ``k`` cargas nuevas de todos, sin
        obras; ``None`` si el sistema no converge (entonces se mide con él)."""
        clave = (int(k), float(factor), None if factor_q is None else float(factor_q), float(factor_nuevas))
        if clave in self._tensiones_set:
            self._tensiones_set.move_to_end(clave)
            return self._tensiones_set[clave]
        padre = self._padre
        m, sis, _ramas, s, existente = padre._pedido([], k, factor, None, factor_q=factor_q, factor_nuevas=factor_nuevas)
        padre._contar()
        sol = resolver_red(sis, s, exponente=padre.exponente, s_patron=existente, motor=padre.motor_fases)
        v = None
        if sol.convergio and self.corte.barra in m.ids:
            v = float(sol.v[m.ids.index(self.corte.barra)])
            v = v if v > 1e-3 else None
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
            nombres = ([*map(str, o.get('tramos') or [])] if clase in ('terna', 'seccion')
                       else [str(o.get('tramo'))] if clase == 'regulador'
                       else [str(o.get('transformador'))] if clase == 'transformador' else [])
            if any(n not in self.rama_de for n in nombres):
                return False
            if clase == 'condensador' and str(o.get('barra')) not in self.nodo_de:
                return False
        return True

    def no_modelado(self, obras: Sequence[Mapping[str, Any]]) -> list[str]:
        """082:RF-111: lo que no cabe en la subred se mide con el sistema entero, y es él quien dice qué no aplicó."""
        return super().no_modelado(obras) if self.cabe(obras) else self._padre.no_modelado(obras)

    # ------------------------------------------------------------------ el flujo de la subred
    def medir(self, obras: Sequence[Mapping[str, Any]], k: int, factor: float = 1.0,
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


def _cortes_o_ninguno(oraculo: Oraculo) -> list[Any]:
    """Los cortes del grafo del oráculo (082:RF-24); ninguno si el grafo no deja cortarlo."""
    from .digital_twin.subred import cortes

    try:
        return cortes(oraculo.grafo)
    except (ImportError, KeyError, ValueError):
        return []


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
def sorteos_markov(curva: Sequence[tuple[Any, Mapping[str, float]]], maximas: Mapping[str, float],
                   n: int, semilla: int, niveles: int = NIVELES_MARKOV) -> dict[str, Any]:
    """``n`` instantes de una cadena de Markov de la curva de cabecera del año (RF-14).

    Los estados son niveles de la demanda total (por cuantiles), la transición se cuenta entre
    instantes consecutivos y la cadena arranca de su distribución estacionaria. Cada sorteo es
    un instante real de su nivel, con el factor de cada alimentador como en
    ``escalera_optima.sorteos``. Con la misma semilla, lo mismo.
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
    rng = random.Random(semilla)
    por_estado = {i: [j for j, e in enumerate(estado) if e == i] for i in range(niveles)}
    e = rng.choices(range(niveles), weights=pi.tolist())[0]
    out = []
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
        filas.append({'variante': decodificar(g).nombre, 'costo_anual': float(obj[0]),
                      'perdidas_kw': float(obj[1]), 'v_min': 1.0 - float(obj[2])})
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


def _cumple_en(e: Mapping[str, Any], p: Parametros) -> bool:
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
    if not puntos or not banco_kvar:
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
        medidas.append((not _cumple_en(e, p), -(float(u) if u is not None else -1.0), i, v, u))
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
             factores: Sequence[float] = (), *, valle: Mapping[str, Any] | None = None) -> tuple[int, list[dict[str, Any]]]:
    """El mayor k de cargas que caben con obra en cada alimentador, con el oráculo (RF-4).

    Galope y bisección de la 042 (``set_nueva.cuantas_caben``); para cada k, en cada alimentador
    con cargas entre las k, basta la primera variante, de la más barata a la más cara, que cumple.
    """
    from ..aplicacion.set_nueva import cuantas_caben

    def cabe(k: int) -> bool:
        for a in alimentadores:
            if not oraculo.activas(k, a.nombre):
                continue
            if _cumple_en(oraculo.evaluar([], k, p, factores, a.nombre, valle), p):
                continue                               # ya cumple sin obra (025:RF-74)
            # 063:RF-22: primero el escalón más bajo (bancos, sección, terna), luego el costo.
            baratas = sorted(a.variantes, key=lambda v: (rango_escalon(v.escalones), a.costo(v, None) is None,
                                                         a.costo(v, None) or 0.0, v.nombre))
            if not any(_cumple_en(oraculo.evaluar(v.obras, k, p, factores, a.nombre, valle), p) for v in baratas):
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
                              candado: Any = None, por_subred: bool = True) -> dict[str, dict[str, Any]]:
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
    """
    from contextlib import nullcontext

    k = len(oraculo.nuevas)
    out: dict[str, dict[str, Any]] = {}
    with candado or nullcontext():
        con_cargas = [a for a in alimentadores if oraculo.activas(k, a.nombre)]
    cortes_del_grafo = _cortes_o_ninguno(oraculo) if por_subred and con_cargas else None
    for i, a in enumerate(con_cargas, 1):
        with candado or nullcontext():
            suyo = (oraculo_de_alimentador(oraculo, a.nombre, cortes_del_grafo) if cortes_del_grafo
                    else oraculo)
            e = _seleccion_de_un_alimentador(suyo, a, i, len(con_cargas), k, p, factores, evaluaciones_bayes,
                                             semilla, valle, markov, progreso)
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
                                 progreso: Callable[[str], None] | None) -> dict[str, Any] | None:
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
    ya = _cumple_en(oraculo.evaluar([], k, p, factores, a.nombre, valle), p)
    t = etapa('ya_cumple', t0)
    e = elegir_para_k(oraculo, [a], k, p, factores, evaluaciones_bayes=0 if ya else evaluaciones_bayes, permutaciones=0,
                      semilla=semilla, pareto=not ya, valle=valle, progreso=progreso).get(a.nombre)
    t = etapa('elegir', t)
    if e is None:
        return None
    e['ya_cumple'] = ya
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
        progreso(f'{a.nombre}: ' + ('ya cumple sin obra' if ya else
                                    f'elegida {primera.nombre}' if primera is not None else _sin_eleccion(a, e))
                 + f' ({flujos} flujos del oráculo, {time.monotonic() - t0:.0f} s).')
    return e


#: 087:RF-94: los escalones que el oráculo no juzga en su búsqueda y siguen en DIgSILENT, por orden.
SIGUEN_EN_DIGSILENT = ('transferencia', 'cambio de nivel', 'obra integral', 'alimentador nuevo', 'SET nueva')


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
MODELADAS = frozenset({'terna', 'seccion', 'condensador', 'regulador', 'maniobra', 'transformador'})   # 098:RF-21: la maniobra


def modelable(v: Variante) -> bool:
    """087:RF-41: si el oráculo puede juzgar la variante. El paso a 22,9 kV (migración, tensión, elevador) no."""
    return all(o.get('clase') in MODELADAS for o in v.obras)


def a_confirmar(eleccion: Mapping[str, Any], tanda: int) -> list[Variante]:
    """087:RF-39: lo que DIgSILENT confirma de un alimentador: las que el oráculo da por cumplidoras y una sola tanda
    de las más cercanas, por si el oráculo se equivoca. El resto no se mide: si ninguna de estas cumple, no la va a
    cumplir otra de menos (Pisco, 2026-11-04: AL299 medía en DIgSILENT sus 150 variantes, una por minuto, cuando la
    primera que cumplía era la 12.ª y las de bancos se quedaban a 0,93 p.u.)."""
    orden = list(eleccion.get('orden') or [])
    buenas = sum(1 for t in eleccion.get('tabla') or [] if t.get('cumple') and t.get('costo_anual') is not None)
    return orden[:buenas + max(1, int(tanda))]


def tandas(orden: Sequence[Variante], n: int) -> list[list[Variante]]:
    """087:RF-2, RF-3: las variantes de ``n`` en ``n``, en su orden."""
    n = max(1, int(n))
    return [list(orden[i:i + n]) for i in range(0, len(orden), n)]


def _con_solo(oraculo: Oraculo, grupo: frozenset[str]) -> Oraculo:
    """El mismo oráculo (y su red ya factorizada) con solo esas cargas nuevas."""
    sub = Oraculo.__new__(Oraculo)
    sub.__dict__.update(oraculo.__dict__)
    sub.nuevas = [c for c in oraculo.nuevas if str(c.get('variacion')) in grupo]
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


def elegir_para_k(oraculo: Oraculo, alimentadores: Sequence[Alimentador], k: int, p: Parametros,
                  factores: Sequence[float] = (), *, evaluaciones_bayes: int = EVALUACIONES_BAYES,
                  permutaciones: int = PERMUTACIONES_SHAPLEY, semilla: int = 0,
                  pareto: bool = True, valle: Mapping[str, Any] | None = None,
                  progreso: Callable[[str], None] | None = None) -> dict[str, dict[str, Any]]:
    """Por alimentador con cargas entre las k: el orden en que DIgSILENT debe confirmar (RF-5),
    con la bayesiana primero si cumple y cuesta menos (RF-12), el frente (RF-13) y el reparto de
    Shapley del costo de la elegida entre sus cargas (RF-15). ``progreso``: ver :func:`seleccion_por_alimentador`."""
    campos = ('maxima', 'fraccion', 'motivos', 'perdidas_kw', 'v_min', 'aproximada', 'valle', 'valle_motivos',
              'valle_u_max', 'valle_nodo', 'valle_fecha', 'valle_sin_comprobar', 'valle_casos',   # 073:RF-30
              'v_min_juzgadas')                                                                    # 087:RF-69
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
            e = oraculo.evaluar(v.obras, k, p, factores, a.nombre, valle)
            tabla.append({'variante': v, 'cumple': _cumple_en(e, p),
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
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle)                 # 073:RF-21
                return a.costo(v, e.get('perdidas_kw')), _cumple_en(e, p), e
            bayes = buscar_combinacion(a.espacio, valorar, evaluaciones=evaluaciones_bayes, semilla=semilla)
            if bayes['variante'] is not None:
                e = oraculo.evaluar(bayes['variante'].obras, k, p, factores, a.nombre, valle)
                tabla.append({'variante': bayes['variante'], 'cumple': _cumple_en(e, p),
                              'costo_anual': a.costo(bayes['variante'], e.get('perdidas_kw')),
                              'bayesiana': True, **{x: e.get(x) for x in campos}})
        buenas = sorted((t for t in tabla if t['cumple'] and t['costo_anual'] is not None),
                        key=lambda t: (rango_escalon(t['variante'].escalones), t['costo_anual'], t['variante'].nombre))
        cercanas = sorted((t for t in tabla if not (t['cumple'] and t['costo_anual'] is not None)),
                          key=lambda t: (not t.get('maxima'), -(t.get('fraccion') or 0.0),
                                         -(t.get('v_min') or 0.0), t['variante'].nombre))
        frente = None
        if pareto and a.espacio is not None:
            medidas = [0]

            def medir(v: Variante, a=a):
                medidas[0] += 1
                if progreso is not None and medidas[0] % (4 * BLOQUE_PROGRESO) == 0:
                    progreso(f'{a.nombre}: {medidas[0]} combinaciones del frente de costo, pérdidas y tensión.')
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle)                 # 073:RF-21
                return a.costo(v, e.get('perdidas_kw')), e.get('perdidas_kw'), e.get('v_min'), _cumple_en(e, p)
            frente = frente_pareto(a.espacio, medir, semilla=semilla)
        shapley = None
        if buenas:
            candidatas = [t['variante'] for t in buenas]

            def costo_grupo(grupo: frozenset[str], a=a):
                sub = _con_solo(rapido, grupo)
                n = len(sub.nuevas)
                if _cumple_en(sub.evaluar([], n, p, (), a.nombre, valle), p):
                    return 0.0
                for v in candidatas:
                    e = sub.evaluar(v.obras, n, p, (), a.nombre, valle)                # 073:RF-21
                    if _cumple_en(e, p):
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
                         'bayesiana': resumen_bayes, 'pareto': frente, 'shapley': shapley}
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
                               semilla: int = 0) -> tuple[list[Variante], dict[str, Any]]:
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
    sin = rapido.evaluar([], k, p, (), a.nombre, valle)
    juzgadas = []
    for v in candidatas:
        e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle)
        if e.get('v_min') is None:
            resumen['descartadas'].append({'nombre': v.nombre, 'motivo': 'el flujo del oráculo no converge'})
            continue
        # 098:RF-47: la transferencia del operador se mide siempre en DIgSILENT: el usuario pide que se evalúe y que el
        # informe diga si resuelve (098:RF-44), aunque el oráculo vea que la red baja.
        # También toda transferencia por un enlace que ya existe (obra «maniobra»): CA191 + CHN192 (2026-11-07), las dos
        # por «Breaker/Switch(1)», el mismo corte del operador entre ellas, se descartaban por bajar de 0,803 a 0,793.
        del_operador = (v.nombre.startswith('la transferencia del operador')
                        or any(o.get('clase') == 'maniobra' for o in v.obras))
        if (not del_operador and sin.get('v_min') is not None and e['v_min'] < sin['v_min'] - p.tolerancia_pu
                and not _cumple_en(e, p)):
            resumen['descartadas'].append({'nombre': v.nombre, 'motivo': f"la tensión mínima baja de {sin['v_min']:.3f} "
                                           f"a {e['v_min']:.3f} p.u."})
            continue
        juzgadas.append((not del_operador, not _cumple_en(e, p), -float(e['v_min']), v.nombre, v, e))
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
                e = rapido.evaluar(v.obras, k, p, (), a.nombre, valle)
                return a.costo(v, e.get('perdidas_kw')), _cumple_en(e, p), e
            hallada = buscar_combinacion(espacio, valorar, evaluaciones=evaluaciones_bayes, semilla=semilla)
            if hallada['variante'] is not None and hallada['variante'].obras != t.obras:
                out.append(hallada['variante'])
                resumen['combinadas'] += 1
    resumen['flujos'] = rapido.evaluaciones - antes
    return out, resumen

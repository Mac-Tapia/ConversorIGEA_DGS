"""Entorno multiagente de obras y sus controles, para el piloto MADRL (spec 074).

La revisión del 2026-11-02 no halló MADRL público para planificar obras, y podría no superar a NSGA-II ni a
la escalera. Por eso se mide primero: el entorno, la máscara y los controles existen antes que el
aprendizaje, y una puerta decide si este sigue. Cada alimentador es un agente; comparten recompensa porque
un alimentador alivia a otro al repartir carga en una misma SET.

La física es el barrido radial del oráculo: rápida, pero sin confirmar. Nada de aquí escribe en DIgSILENT.
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..aplicacion import escalera_optima as eo
from ..aplicacion.catalogo_reguladores import (
    CatalogoError,
    unidad_para_corriente,
    unidades_para,
)

from ..dominio import reglas_conversor
from ..dominio.util import cuenta
# 113:RF-47: la puerta vive en el dominio para que el estudio de Colab la aplique igual; aquí se sigue ofreciendo.
from ..dominio.puerta_obras import (
    puerta_del_aprendizaje,  # noqa: F401 - la importan madrl_puerta y las pruebas
)
from .digital_twin.muestra_radial import ModeloRadial, muestra

#: La acción 0 de cada agente: no hacer nada.
NINGUNA = 0
#: Lo que baja un multiplicador en un episodio que cumple.
_HOLGURA = 0.01
#: El orden de los multiplicadores de Lagrange en las observaciones y en ``metricas.csv`` (074:RF-32, RF-33).
ORDEN_LAGRANGE = ('subtension', 'sobretension', 'sobrecarga')

#: 114:RF-103: la versión del contrato de acciones y observación de los agentes de obras (MASAC y MAPPO-GAT). Hasta el
#: 2026-12-06 tenían sus propias acciones (banco, terna y «hacer automático un banco fijo», 114:RF-35); desde entonces
#: eligen entre los escalones de la escalera del conversor. Una política guardada con otro contrato no se carga.
CONTRATO_ACCIONES = 'escalera-v1'
#: 114:RF-98: la acción del entorno de cada escalón de la escalera (``escalera_optima.ESCALONES``), en su orden.
TIPO_DE_ESCALON = {'bancos': 'banco', 'seccion': 'seccion', 'terna': 'terna', 'transferencia': 'transferencia',
                   'nivel': 'nivel', 'regulador': 'regulador'}
ESCALON_DE_TIPO = {t: e for e, t in TIPO_DE_ESCALON.items()}
#: 114:RF-102: qué escalones corrigen cada violación que el entorno exige corregir. La subtensión, todos; la sobrecarga,
#: los que cambian la red o la reparten (el banco baja la reactiva, pero la escalera lo pone por tensión, 042:RF-128).
#: La sobretensión no la baja ningún escalón: por eso el entorno solo la cuenta si una obra la empeora (RF-101).
CORRIGEN_ESCALONES: dict[str, frozenset[str]] = {
    'subtension': frozenset(eo.ESCALONES),
    'sobrecarga': frozenset({'seccion', 'terna', 'transferencia', 'nivel'}),
    'sobretension': frozenset(),
}
#: 114:RF-99: por qué el grafo del gemelo no basta para el cambio de nivel (``escalera_optima.py:1137``).
MOTIVO_NIVEL = ('no se modela en el grafo del gemelo: el cambio de nivel de la escalera (escalera_optima._escalon_nivel) '
                'pide de la lectura de DIgSILENT la salida de la SET, su primer nodo y si la cabecera es compartida, y '
                'del perfil escalera.migrar_desde_kv y migrar_a_kv')
#: 114:RF-100: la mejora mínima de la barra peor con un módulo más de banco (como ``modulos_por_mejora``, 098:RF-41).
MEJORA_MINIMA_BANCO_PU = 1e-4
#: 114:RF-101: el ruido numérico del flujo, en p.u. y en % de carga, que la vara no cuenta como empeorar.
RUIDO_PU = 1e-6
RUIDO_CARGA_PCT = 1e-4
#: 114:RF-98: el rango del regulador de la escalera (``escalera_optima._regulador_en``: ±10 %, 16 pasos).
RANGO_REGULADOR_PCT = 10.0


class EntornoError(ValueError):
    """Un grafo o unos parámetros con los que no se puede plantear el piloto."""


def exigir_contrato(manifiesto: Mapping[str, Any] | None, quien: str = 'La política') -> None:
    """114:RF-103: una política de obras se entrenó con las acciones de :data:`CONTRATO_ACCIONES`, o no se usa.

    Sin esta comprobación, una política del contrato anterior (con el banco automático y sus huecos) se cargaba con los
    huecos de otra acción en cada índice y proponía obras que no eligió."""
    contrato = (manifiesto or {}).get('acciones')
    if contrato != CONTRATO_ACCIONES:
        antes = contrato or 'las anteriores a la escalera: banco, terna y banco automático'
        raise EntornoError(f'{quien} se entrenó con otras acciones ({antes}) y el entorno usa las de la escalera del '
                           f'conversor ({CONTRATO_ACCIONES}): vuelva a entrenarla.')


def motivo_de_reglas(manifiesto: Mapping[str, Any] | None, quien: str = 'La política') -> str | None:
    """114:RF-113: por qué una política (o su paquete) no se usa con las reglas de hoy, o ``None`` si son las mismas.

    La huella es la del registro común (``reglas_conversor.huella``). El 2026-12-07 entraron en el registro la
    recalibración sin cambios físicos (101:RF-21) y el bloque sin rehacer obras (042:RF-152): una política entrenada en
    Colab antes de ese cambio proponía obras en una recalibración y nada lo decía al traerla. Sin huella, la política
    es anterior al registro y tampoco se sabe con qué reglas aprendió."""
    actual = reglas_conversor.huella()
    suya = (manifiesto or {}).get('reglas')
    if suya == actual:
        return None
    if not suya:
        return (f'{quien} se entrenó antes del registro de reglas del conversor (sin su huella) y las reglas de hoy '
                f'tienen la huella {actual}: vuelva a entrenarla.')
    return (f'{quien} se entrenó con las reglas del conversor de huella {suya} y las de hoy tienen la huella {actual} '
            '(cambió alguna regla de reglas_conversor.REGLAS): vuelva a entrenarla.')


def exigir_reglas(manifiesto: Mapping[str, Any] | None, quien: str = 'La política') -> None:
    """114:RF-113: una política entrenada con otra huella del registro de reglas no se usa; se dice por qué."""
    motivo = motivo_de_reglas(manifiesto, quien)
    if motivo:
        raise EntornoError(motivo)


@dataclass(frozen=True)
class ParametrosObras:
    """Límites y costos, siempre declarados: sin valor por defecto de ninguna empresa."""

    tension_min_pu: float
    tension_max_pu: float
    cargabilidad_max_pct: float
    #: El módulo de banco cuando no se da ``bancos_mvar_por_kv`` (los parámetros anteriores al 2026-12-06): vale para la
    #: tensión de media más frecuente de la red, la que eligió el modo sombra al armarlos (114:RF-100).
    banco_mvar: float
    #: Lo que cuesta un módulo de banco (``bancos`` de la escalera, por unidad, 114:RF-99).
    costo_banco: float
    costo_terna_km: float | None = None
    #: Caminos con terna o sección, y reguladores, que se ofrecen a cada alimentador (los bancos van en
    #: ``escalera_optima.PUNTOS_DE_BANCO`` barras).
    candidatos: int = 8
    #: 114:RF-100: el tope de módulos de banco en la barra (``escalera.modulos_max``); el valle lo baja.
    max_bancos: int = 3
    #: 114:RF-159: los pasos de un episodio; 0, los que pide la escalera de estos parámetros (:meth:`pasos_de_la_escalera`).
    max_pasos: int = 8
    #: 114:RF-73: ``(clase, código)`` de los módulos estándar del catálogo vigente
    #: (``aplicacion/modulos_estandar.CatalogoObras.pares``). Con ellos, el agente solo ofrece y aplica esas clases; una
    #: obra de otra clase se rechaza. Vacío, como antes (los pilotos de la 074 sin catálogo).
    modulos: tuple[tuple[str, str], ...] = ()
    #: 114:RF-74: el entregable cuya metodología dio los límites y los costos, y sus citas (``normativa:<acto>#<clave>``).
    entregable: str = ''
    citas: tuple[str, ...] = ()
    #: 114:RF-100: el módulo de banco de cada tensión, ``(kV, Mvar)``, de ``calibracion.bancos_kvar_por_tension``.
    bancos_mvar_por_kv: tuple[tuple[float, float], ...] = ()
    #: 114:RF-99: el km de cambio de sección (``cambio_seccion``) y el regulador por unidad (``reguladores``) de la
    #: cadena de costos de la escalera; sin ellos no se ofrecen.
    costo_seccion_km: float | None = None
    costo_regulador: float | None = None
    #: 114:RF-99: los conductores normalizados de la empresa, ``(nombre, kV, r Ω/km, x Ω/km, inom kA)``; sin ellos no hay
    #: escalón de sección (el grafo del gemelo no trae la biblioteca de tipos de DIgSILENT).
    conductores: tuple[tuple[str, float, float, float, float], ...] = ()
    #: 042:RF-117: el margen de las obras de línea (``escalera.factor_seguridad_obras``).
    factor_seguridad_obras: float = eo.FACTOR_SEGURIDAD_OBRAS
    #: 042:RF-49: el largo desde el que se plantea el regulador (``escalera.regulador_min_km``); ``None``, sin regulador
    #: (``escalera.con_regulador: false``, o parámetros que no lo declaran).
    regulador_min_km: float | None = None
    #: 042:RF-71: el margen con que se elige la unidad del regulador (``planificacion.factor_seguridad_set_sin_tasa``).
    margen_sin_tasa: float | None = None
    #: 114:RF-101: lo que una obra puede subir una barra o cargar un tramo que ya estaban fuera (``escalera.tolerancia_pu``
    #: y ``tolerancia_carga_pct``); sin ellas, nada.
    tolerancia_pu: float = 0.0
    tolerancia_carga_pct: float = 0.0
    #: Los escalones que se ofrecen; el estudio de transferencias (RF-59) deja solo ``transferencia``.
    escalones: tuple[str, ...] = eo.ESCALONES

    def __post_init__(self) -> None:
        # Colab recibe los parámetros por JSON (``asdict``): las tuplas vuelven como listas y se normalizan aquí.
        object.__setattr__(self, 'modulos', tuple((str(t), str(c)) for t, c in (self.modulos or ())))
        object.__setattr__(self, 'citas', tuple(str(c) for c in (self.citas or ())))
        object.__setattr__(self, 'bancos_mvar_por_kv',
                           tuple((float(kv), float(q)) for kv, q in (self.bancos_mvar_por_kv or ())))
        object.__setattr__(self, 'conductores', tuple((str(c[0]), *(float(x) for x in c[1:5])) for c in self.conductores or ()))
        object.__setattr__(self, 'escalones', tuple(str(e) for e in self.escalones or ()))
        fuera = [e for e in self.escalones if e not in eo.ESCALONES]
        if fuera:
            raise EntornoError(f'escalones que la escalera no tiene: {", ".join(fuera)} (son {", ".join(eo.ESCALONES)})')

        if self.max_pasos <= 0:
            object.__setattr__(self, 'max_pasos', self.pasos_de_la_escalera())

    def pasos_de_la_escalera(self) -> int:
        """114:RF-159: los pasos que gasta el alimentador que recorre toda su escalera: los módulos de banco, cada
        candidata de sección, terna y regulador, y una transferencia. Con 4 fijos, la escalera de una red real llegaba a
        norma en el quinto paso y la red salía como imposible."""
        por = {'bancos': self.max_bancos, 'transferencia': 1, 'nivel': 0}
        return max(sum(por.get(e, max(self.candidatos, 0)) for e in self.escalones), 1)

    def modulo_de(self, tipo: str) -> str | None:
        """El código del módulo de ``tipo``; ``None`` si el catálogo no lo trae o no hay catálogo."""
        return next((c for t, c in self.modulos if t == tipo), None)

    def banco_de(self, kv: float, kv_comun: float | None = None) -> float | None:
        """114:RF-100: el módulo de banco de la tensión ``kv``, como la escalera (el de la tensión más cercana del perfil).

        Sin ``bancos_mvar_por_kv`` (parámetros anteriores), ``banco_mvar`` es el de ``kv_comun``, la media más frecuente
        de la red: un alimentador de otra tensión no tiene módulo y no se le ofrecen bancos."""
        if self.bancos_mvar_por_kv:
            return min(self.bancos_mvar_por_kv, key=lambda par: (abs(par[0] - kv), par[0]))[1]
        if kv_comun is None or abs(kv - kv_comun) <= 0.05 * max(kv_comun, 1e-6):
            return self.banco_mvar
        return None


@dataclass(frozen=True)
class Accion:
    tipo: str
    elemento: str
    costo: float
    #: 114:RF-73: el código del módulo estándar de la obra; vacío sin catálogo.
    modulo: str = ''
    #: 114:RF-98: las ramas de la obra de línea (terna o sección por su camino, como la escalera); vacío, ``elemento``.
    ramas: tuple[str, ...] = ()
    #: 114:RF-100: la reactiva de un módulo de banco, la de la tensión de su alimentador.
    q_mvar: float | None = None
    #: Los km de una obra de línea, y el conductor de la sección ``(nombre, r Ω/km, x Ω/km, inom kA)``.
    km: float = 0.0
    conductor: tuple | None = None

    @property
    def escalon(self) -> str:
        """El escalón de la escalera de esta acción (114:RF-98)."""
        return ESCALON_DE_TIPO.get(self.tipo, self.tipo)


@dataclass(frozen=True)
class Evaluacion:
    """Lo que dice la física de un estado: las violaciones se miden, no se suponen."""

    subtension: float
    sobretension: float
    sobrecarga: float
    vm_min: float

    @property
    def en_norma(self) -> bool:
        return self.subtension == 0 and self.sobretension == 0 and self.sobrecarga == 0


def cargas_de_rama(m, v: np.ndarray, th: np.ndarray) -> dict[str, float]:
    """La carga en % de cada rama, sumando las corrientes aguas abajo en el árbol de cada fuente.

    Dividir la caída entre la impedancia daba SM298 con un tramo al 202 % que DIgSILENT mide al 20 %: el
    oráculo sube a un mínimo la impedancia de los tramos cortos, y la caída ya no corresponde a esa z.
    """
    n = len(m.ids)
    vecinos: list[list[tuple[int, int]]] = [[] for _ in range(n)]
    for k in range(m.aristas.shape[1]):
        vecinos[m.aristas[0, k]].append((int(m.aristas[1, k]), k))
    padre, por = [-1] * n, [-1] * n
    visto, orden = [False] * n, []
    for s in np.flatnonzero(m.fuente):
        pila = [int(s)]
        visto[s] = True
        while pila:
            u = pila.pop()
            orden.append(u)
            for w, k in vecinos[u]:
                if not visto[w]:
                    visto[w], padre[w], por[w] = True, u, k
                    pila.append(w)
    fasor = np.where(v > 0, v, 1.0) * np.exp(1j * th)
    corriente = np.conj(m.s_carga / fasor)
    cargas: dict[str, float] = {}
    for u in reversed(orden):
        if padre[u] >= 0:
            corriente[padre[u]] += corriente[u]
            if m.inom[por[u]] > 0:
                cargas[m.ramas[por[u]]] = 100 * abs(corriente[u]) / m.inom[por[u]]
    return cargas


def tramos_de_media(m) -> set[str]:
    """074:RF-18: las ramas entre dos barras del mismo nivel de media (1 kV o más): los tramos que una obra de la
    escalera corrige. Un transformador une dos niveles; su sobrecarga es de las specs 020 y 101.

    El 2026-11-30, en las seis redes de la puerta, las sobrecargas sin obra posible eran de transformadores de SED (en la
    red de entrenamiento, cuatro, al 644, 630, 101 y 101 %): ni NSGA-II ni la política podían llegar a la norma."""
    kv = 10 ** m.x[:, 0]
    tramos = set()
    for k in range(0, m.aristas.shape[1], 2):
        i, j = int(m.aristas[0, k]), int(m.aristas[1, k])
        if kv[i] >= 1 and abs(kv[i] - kv[j]) <= 0.01 * max(kv[i], kv[j]):
            tramos.add(m.ramas[k])
    return tramos


@dataclass(frozen=True)
class Vara:
    """114:RF-101: los límites de cada barra y de cada tramo con que la escalera juzga una obra (``escalera_optima.cumple``
    y ``cumple_en_valle``): lo que ya estaba fuera al empezar solo cuenta si la obra lo empeora más que la tolerancia.

    Hasta el 2026-12-06 el entorno exigía la norma absoluta en valle: un alimentador de Pisco partía con sobretensión en
    valle (2,95 p.u. sumados) que ningún escalón de la escalera baja, y el paquete de Colab no salía (114:RF-34)."""

    piso: Mapping[str, float]
    techo: Mapping[str, float]
    tope_carga: Mapping[str, float]


def carga_por_fase(m, i_ramas: np.ndarray | None) -> dict[str, float]:
    """114:RF-114: la carga (%) de la fase más cargada de cada rama, con el flujo por fases (082:RF-22).

    ``i_ramas`` es la corriente de la fase más cargada de cada arista (``Solucion.i_ramas`` de ``flujo_fases``), en la
    misma base que ``m.inom``; la rama se queda con la mayor de sus dos aristas, como ``c:loading``. Las aristas sin
    corriente por fases (``nan``: lo que el motor no modela como línea) o sin Inom no entran: quien la use cae ahí a la
    equilibrada, como ``optimizacion_oraculo``. Un tramo monofásico con toda su carga en una fase lleva tres veces la
    corriente equilibrada: con la de secuencia positiva el agente lo veía al 40 % cuando su fase iba al 120 %."""
    if i_ramas is None:
        return {}
    i = np.asarray(i_ramas, dtype=float)
    cargas: dict[str, float] = {}
    for k, rama in enumerate(m.ramas):
        if k < len(i) and np.isfinite(i[k]) and m.inom[k] > 0:
            cargas[rama] = max(cargas.get(rama, 0.0), 100.0 * float(i[k]) / float(m.inom[k]))
    return cargas


def tension_de_fases_presentes(m, v_fases: np.ndarray) -> np.ndarray:
    """114:RF-114: la tensión de cada fase de cada barra (barras × 3), con 0 en la fase que la barra no tiene.

    power-grid-model modela cada barra trifásica y da tensión en las tres fases aunque la barra sea de una sola (la del
    ramal de la fase A salía con 1,004 p.u. en la B); OpenDSS da ``nan``. Las dos se dejan en 0 con las fases presentes
    de la muestra (``DatosFases.presentes``), las mismas con que ``flujo_fases`` toma la mínima."""
    vf = np.nan_to_num(np.asarray(v_fases, dtype=float), nan=0.0)
    presentes = getattr(getattr(m, 'fases', None), 'presentes', None)
    if presentes is not None and np.shape(presentes) == vf.shape:
        vf = np.where(presentes, vf, 0.0)
    return vf


def flujo_por_fases(m, motor: str | None = None):
    """114:RF-114: el flujo por fases del gemelo (``flujo_fases.resolver_red``, 082:RF-21) de una muestra, o ``None`` si
    no converge. Con una red sin letras de fase, o sin motor por fases, ``resolver_red`` da el flujo equilibrado y lo dice
    en sus avisos; su ``v_fases`` queda entonces en ``None``."""
    from .digital_twin.flujo_fases import resolver_red
    from .digital_twin.muestra_radial import sistema_de

    sol = resolver_red(sistema_de(m), m.s_carga, motor=motor)
    return sol if sol.convergio else None


def vara_de(m, v: np.ndarray, th: np.ndarray, p: ParametrosObras, caso: str,
            cargas: Mapping[str, float] | None = None) -> Vara:
    """114:RF-101: la vara del flujo de partida. En máxima la subtensión y la sobrecarga se corrigen (son las que piden
    obras, «obras solo si hay problemas»), y la sobretensión, como en ``cumple``: la que ya había puede quedar si no sube
    más de ``tolerancia_pu``. En valle, todo como en ``cumple_en_valle``: nada peor que al empezar, y subir por milésimas
    sobre el máximo no es culpa de la obra."""
    # Lo que ya estaba fuera lleva además el ruido del flujo (``RUIDO_*``): sin él, la misma red medida otra vez tras una
    # obra en otro alimentador daba 1e-12 p.u. de sobretensión y la red no quedaba en norma por redondeo.
    lo, hi, tol = p.tension_min_pu, p.tension_max_pu, p.tolerancia_pu + RUIDO_PU
    piso, techo = {}, {}
    for i, n in enumerate(m.ids):
        s = float(v[i])
        if s <= 0:
            continue
        if caso == 'valle':
            piso[n] = lo if s >= lo else s - tol
            techo[n] = max(hi, s + tol)
        else:
            piso[n] = lo
            techo[n] = hi if s <= hi else s + tol
    lim, tol_c = p.cargabilidad_max_pct, p.tolerancia_carga_pct + RUIDO_CARGA_PCT
    # 114:RF-114: con el flujo por fases, la carga de la fase más cargada donde la hay; la equilibrada en lo demás.
    medidas = {**cargas_de_rama(m, v, th), **(cargas or {})}
    tope = {rama: (lim if caso != 'valle' or c <= lim else c + tol_c) for rama, c in medidas.items()}
    return Vara(piso, techo, tope)


def con_reguladores(grafo: Mapping[str, Any], m, v: np.ndarray) -> np.ndarray:
    """114:RF-98, RF-161: aguas abajo de cada regulador, la tensión que dejan sus tomas al entrar en la banda.

    Es la aproximación del oráculo de la escalera (``optimizacion_oraculo.Oraculo._regulador``): el flujo no tiene tomas,
    se escala la tensión de lo que cuelga del tramo sin la corriente que eso cambia. DIgSILENT confirma. Hasta el
    2026-12-30 la llevaba a la consigna exacta, y la política aprendía reguladores que en DIgSILENT se quedaban cortos."""
    from ..aplicacion.catalogo_reguladores import PASOS, tomas_hasta_la_banda
    from ..aplicacion.obras_pf import BANDA_TENSION_PU

    reguladores = grafo.get('reguladores') or []
    if not reguladores:
        return v
    v = np.array(v, dtype=float)
    pos = {n: i for i, n in enumerate(m.ids)}
    buscadas = {str(x.get('rama')) for x in reguladores}
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or [] if str(r.get('id')) in buscadas}
    vecinos: list[list[int]] = [[] for _ in m.ids]
    for k in range(m.aristas.shape[1]):
        vecinos[int(m.aristas[0, k])].append(int(m.aristas[1, k]))

    def lado(a: int, b: int) -> np.ndarray:
        vistos, pila = {b}, [b]
        while pila:
            u = pila.pop()
            for w in vecinos[u]:
                if w != a and w not in vistos:
                    vistos.add(w)
                    pila.append(w)
        return np.fromiter(vistos, dtype=int)

    puestos = []
    for reg in reguladores:
        r = ramas.get(str(reg.get('rama')))
        a, b = (pos.get(r.get('desde')), pos.get(r.get('hasta'))) if r else (None, None)
        if a is None or b is None or not r.get('cerrada', True):
            continue
        # El tramo puede ir dibujado al revés: aguas abajo es el lado sin fuente.
        abajo = lado(a, b)
        if m.fuente[abajo].any():
            otro = lado(b, a)
            if not m.fuente[otro].any():
                b, abajo = a, otro
        if v[b] > 0:
            puestos.append((reg, b, abajo))
    # De la cabecera hacia la cola: el de aguas abajo ve la tensión que ya dejó el de arriba.
    for reg, b, abajo in sorted(puestos, key=lambda x: -len(x[2])):
        pasos = int(reg.get('pasos') or PASOS)
        paso = float(reg.get('paso') or float(reg.get('rango_pct') or 0.0) / 100.0 / max(pasos, 1))
        tomas = tomas_hasta_la_banda(float(v[b]), float(reg['consigna_pu']), BANDA_TENSION_PU, paso,
                                     reg.get('suben', pasos), reg.get('bajan', pasos))
        v[abajo] = v[abajo] * (1.0 + tomas * paso)
    return v


def con_automaticos(grafo: Mapping[str, Any], v: Mapping[str, float] | None = None) -> Mapping[str, Any]:
    """114:RF-161: la red con los reguladores automáticos que ya tiene (``ElmVoltreg`` con ``toma.automatica``) puestos a
    seguir su tensión, como en DIgSILENT.

    El grafo trae la toma que dejó el flujo de la máxima y la física la dejaba clavada: en la red real del 2026-12-30 un
    regulador en +12 daba 1,097 p.u. en valle y convertía en sobretensión cualquier obra aguas arriba. Su consigna no
    viene en el grafo: es la tensión que regula en la red leída, salvo que esté en el tope de sus tomas (ahí el control
    no llegó y no se sabe cuál es: se queda fijo). Quien escala la demanda llama antes con la red leída; una red que ya
    los trae no se toca."""
    if any(x.get('automatico') for x in grafo.get('reguladores') or []):
        return grafo
    autos = [r for r in grafo.get('ramas') or [] if r.get('clase') == 'ElmVoltreg' and r.get('cerrada', True)
             and (r.get('toma') or {}).get('automatica') and (r['toma'].get('paso_pct') or 0) > 0
             and r['toma'].get('posicion_efectiva') is not None
             and None not in (r['toma'].get('minimo'), r['toma'].get('maximo'))]
    if not autos:
        return grafo
    if v is None:
        m = muestra(grafo)
        v = dict(zip(m.ids, map(float, ModeloRadial().predecir(grafo)['v']), strict=True))
    arbol = arbol_de(grafo)
    puestos = []
    for r in autos:
        t = r['toma']
        pos, paso = float(t['posicion_efectiva']), float(t['paso_pct']) / 100.0
        abajo = r['hasta'] if arbol.padre.get(r['hasta']) == r['desde'] else r['desde']
        u = float(v.get(abajo) or 0.0)
        if u <= 0 or not float(t['minimo']) < pos < float(t['maximo']):
            continue
        puestos.append({'rama': str(r['id']), 'automatico': True, 'consigna_pu': u, 'paso': paso,
                        'suben': float(t['maximo']) - pos, 'bajan': pos - float(t['minimo'])})
    return {**grafo, 'reguladores': [*(grafo.get('reguladores') or []), *puestos]} if puestos else grafo


def evaluar_zonas(grafo: Mapping[str, Any], p: ParametrosObras,
                  zonas: Mapping[str, set[str]] | None = None, vara: Vara | None = None,
                  por_fases: bool = False) -> tuple[Evaluacion, dict[str, Evaluacion]]:
    """Toda la red y cada zona con un solo flujo (074:RF-1).

    En un sistema, cada agente pedía su flujo: con los 30 alimentadores de Chincha eran 30 flujos de 0,7 s por paso.
    Con ``por_fases`` (114:RF-114) el flujo es el del gemelo por fases: la tensión de cada barra es la de su fase peor y
    la carga de cada tramo, la de su fase más cargada; si no converge, el barrido radial de siempre.
    """
    m = muestra(grafo)
    sol = flujo_por_fases(m) if por_fases else None
    if sol is not None:
        v = con_reguladores(grafo, m, np.asarray(sol.v, dtype=float))
        return evaluar_flujo(m, v, np.asarray(sol.theta, dtype=float), p, zonas, vara,
                             cargas=carga_por_fase(m, sol.i_ramas))
    r = ModeloRadial().predecir(grafo)
    v = con_reguladores(grafo, m, np.asarray(r['v']))
    return evaluar_flujo(m, v, np.asarray(r['theta']), p, zonas, vara)


def evaluar_flujo(m, v: np.ndarray, th: np.ndarray, p: ParametrosObras,
                  zonas: Mapping[str, set[str]] | None = None, vara: Vara | None = None,
                  cargas: Mapping[str, float] | None = None) -> tuple[Evaluacion, dict[str, Evaluacion]]:
    """Lo mismo que ``evaluar_zonas`` con un flujo ya resuelto, venga de quien venga.

    El agente de la 114 evalúa sus pasos con el oráculo PINN o con el motor abierto, no solo con el barrido radial:
    la medida de las violaciones tiene que ser la misma con cualquiera de ellos (114:RF-4). Con ``vara`` (114:RF-101),
    los límites de cada barra y tramo son los de la escalera frente al flujo de partida. ``cargas`` (114:RF-114) es la
    carga de la fase más cargada de cada rama (:func:`carga_por_fase`), que manda sobre la equilibrada donde la hay.
    """
    kv = 10 ** m.x[:, 0]
    # Una barra sin fuente sale con 0 p.u.: no es una subtensión, es una isla (spec 024).
    medible = (kv >= 1) & (v > 0) & ~m.fuente
    cargas = {**cargas_de_rama(m, v, th), **(cargas or {})}
    origen_de_rama = {m.ramas[k]: m.ids[m.aristas[0, k]] for k in range(0, m.aristas.shape[1], 2)}
    # 074:RF-18: solo los tramos de media, como la escalera (042), que mide la carga de los tramos y no la de las SED.
    de_media = tramos_de_media(m)
    if vara is None:
        bajo = np.full(len(m.ids), p.tension_min_pu)
        alto = np.full(len(m.ids), p.tension_max_pu)
        exceso = {rama: max(c - p.cargabilidad_max_pct, 0.0) for rama, c in cargas.items() if rama in de_media}
    else:
        bajo = np.array([vara.piso.get(n, p.tension_min_pu) for n in m.ids])
        alto = np.array([vara.techo.get(n, p.tension_max_pu) for n in m.ids])
        exceso = {rama: max(c - vara.tope_carga.get(rama, p.cargabilidad_max_pct), 0.0)
                  for rama, c in cargas.items() if rama in de_media}

    def medir(dentro: np.ndarray, nodos: set[str] | None) -> Evaluacion:
        sel = dentro & medible
        if not sel.any():
            return Evaluacion(0.0, 0.0, 0.0, 1.0)
        sobre = sum(x for rama, x in exceso.items() if nodos is None or origen_de_rama.get(rama) in nodos)
        return Evaluacion(float(np.maximum(bajo[sel] - v[sel], 0).sum()),
                          float(np.maximum(v[sel] - alto[sel], 0).sum()), float(sobre), float(v[sel].min()))

    total = medir(np.ones(len(m.ids), dtype=bool), None)
    por = {z: medir(np.array([n in nodos for n in m.ids]), set(nodos)) for z, nodos in (zonas or {}).items()}
    return total, por


def evaluar_grafo(grafo: Mapping[str, Any], p: ParametrosObras, nodos: set[str] | None = None) -> Evaluacion:
    """Suma de lo que cada barra de media y cada rama se pasa de su límite (074:RF-1)."""
    if nodos is None:
        return evaluar_zonas(grafo, p)[0]
    return evaluar_zonas(grafo, p, {'_': set(nodos)})[1]['_']


def fidelidad(grafo: Mapping[str, Any], tensiones: Mapping[str, float], cargas: Mapping[str, float], *,
              max_error_pu: float = 0.01, max_error_carga_pct: float = 10.0, peor_carga_pct: float = 25.0) -> dict[str, Any]:
    """Si el entorno reproduce lo que midió DIgSILENT en esa misma red (074:RF-7).

    Una política que aprende contra una física equivocada aprende a resolver otra red: un alimentador daba una mínima
    muy por encima de la que mide DIgSILENT. Sin medida comparable, tampoco pasa. El peor error también cuenta:
    SM298 tiene 0,9 % de error medio y una rama a 245 %, y una obra se decide por esa rama, no por la media.
    """
    m = muestra(grafo)
    r = ModeloRadial().predecir(grafo)
    v, th = np.asarray(r['v']), np.asarray(r['theta'])
    dv = [abs(v[i] - tensiones[n]) for i, n in enumerate(m.ids) if v[i] > 0 and (tensiones.get(n) or 0) > 0]
    propias = cargas_de_rama(m, v, th)
    dc = [abs(c - cargas[rama]) for rama, c in propias.items() if cargas.get(rama) is not None]
    if not dv or not dc:
        return {'vale': False, 'motivo': 'no hay medidas de DIgSILENT que comparar en esta red'}
    error_v, error_c = float(np.mean(dv)), float(np.mean(dc))
    peor = float(np.max(dc))
    vale = error_v <= max_error_pu and error_c <= max_error_carga_pct and peor <= peor_carga_pct
    return {'vale': vale, 'error_tension_pu': error_v, 'error_tension_max_pu': float(np.max(dv)), 'error_carga_pct': error_c,
            'error_carga_max_pct': peor, 'barras': len(dv), 'ramas': len(dc),
            'motivo': 'el entorno reproduce lo medido' if vale else
            f'error medio {error_v:.4f} p.u. y {error_c:.1f} % de carga, peor rama {peor:.0f} %: sobre lo admitido'}


def zonas_por_fuente(grafo: Mapping[str, Any]) -> dict[str, list[str]]:
    """Las barras que alimenta cada fuente, en ramas cerradas: un agente por zona (074:RF-1).

    Se deduce de la red y no de una tabla de alimentadores, para valer con cualquier empresa. Varias
    cabeceras bajo una misma red externa quedan como un solo agente.
    """
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    vistos: set[str] = set()
    zonas: dict[str, list[str]] = {}
    for fuente in sorted(n for n, d in nodos.items() if d.get('fuente')):
        if fuente in vistos:
            continue
        pila, zona = [fuente], []
        vistos.add(fuente)
        while pila:
            u = pila.pop()
            zona.append(u)
            for w in vecinos.get(u, []):
                if w not in vistos:
                    vistos.add(w)
                    pila.append(w)
        zonas[fuente] = sorted(zona)
    return zonas


def zonas_por_alimentador(grafo: Mapping[str, Any]) -> dict[str, list[str]]:
    """Las barras de cada alimentador de un sistema: lo que cuelga de su cabecera (074:RF-11).

    La cabecera es el interruptor del alimentador en su SET (spec 022): el primer acoplador al bajar desde la fuente.
    En Chincha da 30 y en Nasca 18, los alimentadores de sus proyectos. Las barras de la SET, antes de las cabeceras,
    no son de ningún agente. Sin acopladores, cada fuente es un alimentador.

    074:RF-21: los acopladores son cabeceras solo si antes de ellos no hay carga (son las barras de la SET); si la hay,
    la fuente ya es la cabecera de su alimentador y los acopladores son sus seccionadores: toda ella es uno.
    CA101_CHN102 (2026-11-30), un proyecto de dos alimentadores cuya fuente es la cabecera de cada uno, salía con 44:
    uno por seccionador, con las SED entre la fuente y el primero sin agente.
    """
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[tuple[str, str, str]]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append((r['hasta'], r.get('clase', ''), str(r['id'])))
            vecinos.setdefault(r['hasta'], []).append((r['desde'], r.get('clase', ''), str(r['id'])))
    zonas: dict[str, list[str]] = {}
    visto: set[str] = set()
    for fuente in sorted(n for n, d in nodos.items() if d.get('fuente')):
        if fuente in visto:
            continue
        visto.add(fuente)
        antes = set(zonas)
        pila: list[tuple[str, str | None]] = [(fuente, None)]
        sin_cabecera = [fuente]
        while pila:
            u, zona = pila.pop()
            for w, clase, ident in vecinos.get(u, []):
                if w in visto:
                    continue
                visto.add(w)
                nueva = zona or (ident if clase == 'ElmCoup' else None)
                if nueva:
                    zonas.setdefault(nueva, []).append(w)
                else:
                    sin_cabecera.append(w)
                pila.append((w, nueva))
        propias = [z for z in zonas if z not in antes]
        # 074:RF-21: con carga antes de los acopladores, la fuente es la cabecera y ellos, sus seccionadores.
        con_carga = any(float((nodos.get(n) or {}).get('p_mw') or 0) > 0 for n in sin_cabecera)
        if not propias or con_carga:                              # una fuente sin cabeceras: toda ella es un alimentador
            zonas[fuente] = sin_cabecera + [n for z in propias for n in zonas.pop(z)]
    return {z: sorted(n) for z, n in zonas.items()}


@dataclass(frozen=True)
class Arbol:
    """La red radial vista desde sus fuentes, una vez por red: el padre de cada barra y la rama que los une."""

    padre: Mapping[str, str | None]
    rama: Mapping[str, Mapping[str, Any]]           # barra → la rama que la une a su padre
    hijos: Mapping[str, tuple[str, ...]]


def arbol_de(grafo: Mapping[str, Any]) -> Arbol:
    """Un recorrido desde las fuentes por las ramas cerradas: lo comparten todos los alimentadores de la red, para no
    recorrerla una vez por alimentador (la escala del skill del backend)."""
    nodos = grafo.get('nodos') or {}
    vecinos: dict[str, list[tuple[str, Mapping[str, Any]]]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) and r.get('desde') in nodos and r.get('hasta') in nodos:
            vecinos.setdefault(r['desde'], []).append((r['hasta'], r))
            vecinos.setdefault(r['hasta'], []).append((r['desde'], r))
    padre: dict[str, str | None] = {}
    rama: dict[str, Mapping[str, Any]] = {}
    hijos: dict[str, list[str]] = {}
    for fuente in sorted(n for n, d in nodos.items() if d.get('fuente')):
        if fuente in padre:
            continue
        padre[fuente] = None
        pila = [fuente]
        while pila:
            u = pila.pop()
            for w, r in sorted(vecinos.get(u, []), key=lambda x: str(x[1].get('id'))):
                if w not in padre:
                    padre[w], rama[w] = u, r
                    hijos.setdefault(u, []).append(w)
                    pila.append(w)
    return Arbol(padre, rama, {k: tuple(v) for k, v in hijos.items()})


def _tramo(arbol: Arbol, barra: str, v: Mapping[str, float], q_kvar: Mapping[str, float],
           corriente_a: Mapping[str, float]) -> dict[str, Any]:
    """La rama que llega a ``barra``, con los datos que lee la escalera de un tramo de DIgSILENT."""
    r = arbol.rama[barra]
    nombre = str(r['id'])
    fases = r.get('fases')
    return {'nombre': nombre, 'desde': arbol.padre[barra], 'hasta': barra, 'r_ohm': float(r.get('r_ohm') or 0.0),
            'q_kvar': q_kvar.get(barra, 0.0), 'largo_m': float(r.get('km') or 0.0) * 1000.0,
            'corriente_a': corriente_a.get(nombre), 'inom_a': float(r.get('inom_ka') or 0.0) * 1000.0 or None,
            'fases': fases, 'hasta_trifasica': None if fases is None else float(fases) >= 3,
            'puente': r.get('clase') != 'ElmLne', 'u': {barra: v.get(barra)}}


def _hasta_los_problemas(arbol: Arbol, orden: Sequence[str], nodos: set[str], tension: Mapping[str, float],
                         carga: Mapping[str, float], p: ParametrosObras, cuantos: int) -> list[str]:
    """114:RF-160: hasta dónde van los caminos de sección y terna: la barra peor y, por turnos, el que alivia más
    sobrecarga aún sin cubrir y el del ramal con más subtensión aún sin cubrir.

    Con solo la barra peor y los tramos más cargados (vecinos, casi el mismo camino tres veces), un alimentador con dos
    ramales en baja tensión arreglaba uno y no tenía obra para los 7,5 km del otro."""
    con_rama = [n for n in orden if n in arbol.rama]

    def id_de(n: str) -> str:
        return str(arbol.rama[n]['id'])

    def camino(n: str) -> list[str]:
        salida = []
        while n in nodos and n in arbol.rama:
            salida.append(n)
            n = arbol.padre[n]
        return salida

    exceso = {n: carga.get(id_de(n), 0.0) - p.cargabilidad_max_pct for n in con_rama
              if carga.get(id_de(n), 0.0) > p.cargabilidad_max_pct}
    bajas = {n: p.tension_min_pu - tension[n] for n in con_rama if 0 < tension.get(n, 0) < p.tension_min_pu}
    hasta: list[str] = []
    cubiertos: set[str] = set()

    def poner(n: str) -> None:
        hasta.append(n)
        cubiertos.update(camino(n))

    if bajas:
        poner(max(sorted(bajas), key=lambda n: bajas[n]))
    turno = 0
    while len(hasta) < cuantos:
        faltan = {n: x for n, x in exceso.items() if n not in cubiertos}
        # Lo que le queda por cubrir al ramal, por lo que le falta de tensión: un final junto a un camino ya hecho no
        # necesita otro.
        ramales = {}
        for n, x in bajas.items():
            if n not in cubiertos:
                km = sum(float(arbol.rama[k].get('km') or 0.0) for k in camino(n) if k not in cubiertos)
                if km > 0:
                    ramales[n] = km * x
        if not faltan and not ramales:
            break
        if faltan and (turno % 2 == 0 or not ramales):
            alivia = {n: sum(faltan.get(k, 0.0) for k in camino(n)) for n in faltan}
            poner(max(sorted(alivia), key=lambda n: alivia[n]))
        else:
            poner(max(sorted(ramales), key=lambda n: ramales[n]))
        turno += 1
    return hasta


def _repartidas(secciones: Sequence[Accion], cuantas: int) -> list[Accion]:
    """114:RF-160: qué secciones se ofrecen si hay más que huecos: por turnos entre los caminos, la mayor de cada uno, la
    menor y las del medio. Las primeras de la lista eran las más delgadas del primer camino, que casi nunca bastan. Se
    devuelven en el orden de la escalera (camino, y de menor a mayor)."""
    if len(secciones) <= cuantas:
        return list(secciones)
    caminos: dict[str, list[int]] = {}
    for i, x in enumerate(secciones):
        caminos.setdefault(x.elemento, []).append(i)
    turnos = []
    for ks in caminos.values():
        medio = sorted(ks[1:-1], key=lambda k, c=(ks[0] + ks[-1]) / 2: abs(k - c))
        turnos.append([ks[-1], *(ks[:1] if len(ks) > 1 else []), *medio])
    orden = [t[n] for n in range(max(map(len, turnos))) for t in turnos if n < len(t)]
    return [secciones[i] for i in sorted(orden[:cuantas])]


def escalones_de(grafo: Mapping[str, Any], nodos: set[str], p: ParametrosObras, *, flujo: tuple | None = None,
                 arbol: Arbol | None = None, kv_comun: float | None = None) -> tuple[list[Accion], dict[str, str]]:
    """114:RF-98 a RF-100: las obras de un alimentador por los escalones de la escalera del conversor, en su orden, con
    sus mismas reglas, y por qué no se ofrece cada escalón que falta.

    - Bancos: el módulo de su tensión en las ``PUNTOS_DE_BANCO`` barras de su troncal (el camino más largo, spec 016)
      donde un banco más reduce las pérdidas (``escalera_optima.barras_de_banco_en_troncal``, 042:RF-128).
    - Sección y terna: por camino (063:RF-32), el de la barra peor y el de cada tramo sobrecargado; la terna, un circuito
      del mismo tipo en paralelo en sus líneas (042:RF-99); la sección, cada conductor normalizado que lleva su
      corriente con el margen de las obras, solo en los tramos trifásicos más delgados (063:RF-30, 042:RF-140).
    - Regulador: en un camino de más de ``regulador_min_km`` (042:RF-49), en los puntos de ``puntos_de_regulador``, con
      la unidad del catálogo que lleva su corriente con el margen (042:RF-71) y la consigna en el centro de la banda.
    - Transferencia: son de la SET o del sistema (114:RF-17); el cambio de nivel no se modela en el grafo (MOTIVO_NIVEL).
    """
    if flujo is not None and len(flujo) == 3:
        m, v, th = flujo
    else:
        r = ModeloRadial().predecir(grafo)
        m, v, th = (flujo[0] if flujo is not None else muestra(grafo)), np.asarray(r['v']), np.asarray(r['theta'])
    arbol = arbol or arbol_de(grafo)
    datos = grafo.get('nodos') or {}
    motivos: dict[str, str] = {}
    acciones: list[Accion] = []
    con_catalogo = bool(p.modulos)
    tension = {n: float(v[i]) for i, n in enumerate(m.ids)}
    medias = [n for n in nodos if float((datos.get(n) or {}).get('kv') or 0) >= 1 and tension.get(n, 0) > 0
              and not (datos.get(n) or {}).get('fuente')]
    if not medias:
        return [], {e: 'el alimentador no tiene barras de media con tensión' for e in p.escalones if e != 'transferencia'}
    kv = max(float(datos[n].get('kv') or 0) for n in medias)
    # Las raíces del alimentador: su cabecera (su padre es la barra de la SET, fuera de la zona) o su fuente, si la zona
    # la incluye (las redes de un solo alimentador, sin cabecera).
    cabeceras = sorted(n for n in nodos if n in arbol.padre and (arbol.padre[n] is None or arbol.padre[n] not in nodos))
    # La reactiva que lleva cada rama: la de lo que cuelga de ella (los bancos fijos, dentro); su corriente, del flujo.
    profundo = {c: float((arbol.rama.get(c) or {}).get('km') or 0.0) for c in cabeceras}
    tramos_hasta = dict.fromkeys(cabeceras, 0)       # sin metrado, el más largo es el de más tramos
    orden: list[str] = []
    pila = list(cabeceras)
    while pila:
        u = pila.pop()
        orden.append(u)
        for w in arbol.hijos.get(u, ()):
            if w in nodos and w not in profundo:
                profundo[w] = profundo[u] + float(arbol.rama[w].get('km') or 0.0)
                tramos_hasta[w] = tramos_hasta[u] + 1
                pila.append(w)
    q_kvar: dict[str, float] = {}
    for u in reversed(orden):
        q_kvar[u] = q_kvar.get(u, 0.0) + float((datos.get(u) or {}).get('q_mvar') or 0.0) * 1000.0
        padre = arbol.padre.get(u)
        if padre in nodos:
            q_kvar[padre] = q_kvar.get(padre, 0.0) + q_kvar[u]
    carga = cargas_de_rama(m, np.asarray(v), np.asarray(th))
    corriente = {str(arbol.rama[n]['id']): carga.get(str(arbol.rama[n]['id']), 0.0) / 100.0
                 * float(arbol.rama[n].get('inom_ka') or 0.0) * 1000.0 for n in orden if n in arbol.rama}

    def camino(hasta: str) -> list[dict[str, Any]]:
        tramos, n = [], hasta
        while n in nodos and n in arbol.rama:
            tramos.append(_tramo(arbol, n, tension, q_kvar, corriente))
            n = arbol.padre[n]
        return list(reversed(tramos))

    fin_troncal = max(orden, key=lambda n: (profundo.get(n, 0.0), tramos_hasta.get(n, 0), n)) if orden else None
    troncal = camino(fin_troncal) if fin_troncal else []

    # --- bancos (042:RF-128, 073:RF-19)
    if 'bancos' in p.escalones:
        modulo = p.banco_de(kv, kv_comun)
        if con_catalogo and not p.modulo_de('banco'):
            motivos['bancos'] = 'el catálogo de módulos estándar vigente no trae el banco (114:RF-72)'
        elif modulo is None:
            motivos['bancos'] = (f'los parámetros no dan el módulo de banco de {kv:g} kV '
                                 '(calibracion.bancos_kvar_por_tension)')
        elif not p.costo_banco:
            motivos['bancos'] = 'sin costo del banco en la cadena de la escalera'
        else:
            barras = eo.barras_de_banco_en_troncal(troncal, modulo * 1000.0, kv)
            if not barras:
                motivos['bancos'] = 'ninguna barra trifásica de su troncal reduce las pérdidas con un banco'
            acciones += [Accion('banco', b, p.costo_banco, p.modulo_de('banco') or '', q_mvar=modulo) for b in barras]
    # --- los caminos de la sección y la terna: el de la barra peor y el de cada tramo sobrecargado; luego la troncal
    hasta = _hasta_los_problemas(arbol, orden, nodos, tension, carga, p, max(p.candidatos, 0))
    if fin_troncal:
        hasta.append(fin_troncal)
    caminos: list[list[dict[str, Any]]] = []
    for h in hasta:
        lineas = eo.solo_lineas(camino(h))
        if lineas and all(c[-1]['nombre'] != lineas[-1]['nombre'] for c in caminos):
            caminos.append(lineas)
    caminos = caminos[:max(p.candidatos, 0)]
    # --- sección (063:RF-27, RF-30; 042:RF-117, RF-140)
    if 'seccion' in p.escalones:
        if con_catalogo and not p.modulo_de('seccion'):
            motivos['seccion'] = 'el catálogo de módulos estándar vigente no trae el cambio de sección (114:RF-72)'
        elif not p.conductores:
            motivos['seccion'] = ('los parámetros no traen los conductores normalizados: la escalera los toma de la '
                                  'biblioteca de tipos de DIgSILENT (escalera_optima._escalon_seccion) y el grafo del '
                                  'gemelo no la trae')
        elif not p.costo_seccion_km:
            motivos['seccion'] = 'sin costo del km de cambio de sección en la cadena de la escalera'
        else:
            tipos = [{'nombre': c[0], 'clase': 'TypLne', 'datos': {'uline': c[1], 'sline': c[4], 'cohl_': 1},
                      'conductor': (c[0], c[2], c[3], c[4])} for c in p.conductores]
            secciones = []
            for tramos in caminos:
                for tipo in eo.conductores_aptos(tipos, kv, None, p.factor_seguridad_obras):
                    nueva_a = float(tipo['datos']['sline']) * 1000
                    cambian = [t for t in tramos if eo.trifasico(t)
                               and (t.get('inom_a') is None or float(t['inom_a']) < nueva_a * (1 - 1e-9))]
                    if not cambian or any(float(t.get('corriente_a') or 0) > nueva_a for t in cambian):
                        continue
                    km = sum(float(t['largo_m']) for t in cambian) / 1000.0
                    secciones.append(Accion('seccion', cambian[-1]['nombre'], km * p.costo_seccion_km,
                                            p.modulo_de('seccion') or '', ramas=tuple(t['nombre'] for t in cambian),
                                            km=km, conductor=tipo['conductor']))
            if not secciones:
                motivos['seccion'] = f'ningún conductor normalizado de {kv:g} kV cambia sus caminos'
            acciones += _repartidas(secciones, max(p.candidatos, 0))
    # --- terna (063:RF-32; 042:RF-99, sin conductor del perfil: del mismo tipo de cada tramo)
    if 'terna' in p.escalones:
        if con_catalogo and not p.modulo_de('terna'):
            motivos['terna'] = 'el catálogo de módulos estándar vigente no trae la terna (114:RF-72)'
        elif p.costo_terna_km is None:
            motivos['terna'] = 'sin costo del km de terna en la cadena de la escalera'
        else:
            for tramos in caminos:
                km = sum(float(t['largo_m']) for t in tramos) / 1000.0
                if km <= 0:
                    continue                      # 072:RF-15: sin metrado no se supone un largo
                acciones.append(Accion('terna', tramos[-1]['nombre'], km * p.costo_terna_km, p.modulo_de('terna') or '',
                                       ramas=tuple(t['nombre'] for t in tramos), km=km))
            if not any(a.tipo == 'terna' for a in acciones):
                motivos['terna'] = 'ningún camino con líneas de metrado conocido'
    if 'nivel' in p.escalones:
        motivos['nivel'] = MOTIVO_NIVEL
    # --- regulador (042:RF-47, RF-49, RF-71)
    if 'regulador' in p.escalones:
        largo = max((sum(float(t['largo_m']) for t in c) / 1000.0 for c in caminos), default=0.0)
        if p.regulador_min_km is None:
            motivos['regulador'] = 'los parámetros no lo plantean (escalera.con_regulador y regulador_min_km)'
        elif con_catalogo and not p.modulo_de('regulador'):
            motivos['regulador'] = 'el catálogo de módulos estándar vigente no trae el regulador (114:RF-72)'
        elif not p.costo_regulador:
            motivos['regulador'] = 'sin costo del regulador en la cadena de la escalera'
        elif p.margen_sin_tasa is None:
            motivos['regulador'] = 'falta planificacion.factor_seguridad_set_sin_tasa para elegir la unidad (042:RF-71)'
        elif largo <= p.regulador_min_km:
            motivos['regulador'] = (f'camino de {largo:.1f} km: el regulador es para más de '
                                    f'{p.regulador_min_km:g} km (042:RF-49)')
        else:
            try:
                unidades_para(kv)
            except CatalogoError as exc:
                motivos['regulador'] = str(exc)
            else:
                vistos: list[str] = []
                for c in caminos:
                    for i in eo.puntos_de_regulador(c, p.tension_min_pu):
                        t = c[i]
                        amperios = (p.margen_sin_tasa * float(t.get('corriente_a') or 0.0)
                                    / max(p.cargabilidad_max_pct / 100.0, 0.01))
                        if t['nombre'] in vistos or unidad_para_corriente(kv, amperios) is None:
                            continue
                        vistos.append(t['nombre'])
                acciones += [Accion('regulador', t, p.costo_regulador, p.modulo_de('regulador') or '')
                             for t in vistos[:max(p.candidatos, 0)]]
                if not vistos:
                    motivos['regulador'] = 'ningún punto de sus caminos cae fuera de límites con una unidad del catálogo'
    return acciones, motivos


def candidatos_de(grafo: Mapping[str, Any], nodos: set[str], p: ParametrosObras, *, flujo: tuple | None = None,
                  arbol: Arbol | None = None, kv_comun: float | None = None) -> list[Accion]:
    """Las obras que puede elegir un agente: las de :func:`escalones_de`, sin sus motivos."""
    return escalones_de(grafo, nodos, p, flujo=flujo, arbol=arbol, kv_comun=kv_comun)[0]


def kv_comun_de(grafo: Mapping[str, Any]) -> float | None:
    """La tensión de media más frecuente de la red: la del banco de unos parámetros sin ``bancos_mvar_por_kv``."""
    from collections import Counter

    kvs = Counter(round(float(d.get('kv') or 0), 1) for d in (grafo.get('nodos') or {}).values()
                  if 1 <= float(d.get('kv') or 0) < 35)
    return kvs.most_common(1)[0][0] if kvs else None


def protegidos_de(grafo: Mapping[str, Any], pedidos: Iterable[str] = ()) -> frozenset[str]:
    """114:RF-112: los nodos y ramas que puso o cambió el operador (``operador`` en el grafo) más los pedidos. MAPPO-GAT no
    los recibía (solo MASAC): podía ofrecer un banco o una terna sobre lo que el operador ya había decidido."""
    salida = {str(x) for x in pedidos}
    for n, d in (grafo.get('nodos') or {}).items():
        if isinstance(d, Mapping) and d.get('operador'):
            salida.add(str(n))
    for r in grafo.get('ramas') or []:
        if isinstance(r, Mapping) and r.get('operador') and r.get('id') is not None:
            salida.add(str(r['id']))
    return frozenset(salida)


def modos_por_zona(grafo: Mapping[str, Any], zonas: Iterable[str], modos: Mapping[str, str] | None) -> dict[str, str]:
    """114:RF-109, RF-128: el modo de cada zona, dicho por la zona (el id del acoplador de su cabecera) o por el código del
    alimentador (``alimentador`` de esa rama), que es la clave con que lo da la web y con que lo lee MASAC.

    Hasta el 2026-12-07 solo valía la zona y cualquier otra clave se tiraba sin aviso: con ``{'PE101': 'recalibracion'}``
    MASAC dejaba de proponer obras en PE101 y MAPPO-GAT seguía. Un modo desconocido o una clave que no es ningún
    alimentador de la red es un error, no un silencio."""
    modos = {str(k): str(v) for k, v in (modos or {}).items()}
    ramas = {str(r.get('id')): r for r in grafo.get('ramas') or [] if isinstance(r, Mapping)}
    salida, usadas = {}, set()
    for z in zonas:
        codigo = str((ramas.get(str(z)) or {}).get('alimentador') or z)
        clave = str(z) if str(z) in modos else codigo if codigo in modos else None
        salida[z] = modos[clave] if clave is not None else 'desde_cero'
        if clave is not None:
            usadas.add(clave)
    for modo in modos.values():
        reglas_conversor.obras_admitidas(modo)                       # un modo desconocido no entra
    sobran = sorted(set(modos) - usadas)
    if sobran:
        raise EntornoError(f"Modo de trabajo de {', '.join(sobran)}, que no es ningún alimentador de esta red.")
    return salida


def accion_libre(x: Accion, protegidos: frozenset[str]) -> bool:
    """114:RF-112: una obra que no toca nada del operador: ni su elemento ni ninguna de sus ramas."""
    return x.elemento not in protegidos and not any(r in protegidos for r in x.ramas)


def abiertos(disponibles: Mapping[str, bool], probados: Iterable[str]) -> list[str]:
    """114:RF-98: los escalones que se pueden elegir ahora, en el orden de la escalera (098:RF-45): se salta el que no
    tiene nada que ofrecer, y uno que aún no se probó cierra el paso a los siguientes. Probado un escalón (se hizo
    alguna de sus obras y la red sigue fuera), se abre también el siguiente, como las variantes combinadas de la
    escalera («bancos + terna»)."""
    probados = set(probados)
    salida = []
    for e in eo.ESCALONES:
        if not disponibles.get(e):
            continue
        salida.append(e)
        if e not in probados:
            break
    return salida


def obras_permitidas(acciones: Sequence[Accion | None], hechas: set[int], *, sub: bool, carga: bool,
                     modulos: Mapping[str, int], tope: Callable[[str], int], bancos_cerrados: bool,
                     transferencia: bool = False, transferida: bool = False) -> tuple[set[int], list[str]]:
    """114:RF-98, RF-100: los índices de ``acciones`` que se pueden elegir y los escalones abiertos.

    Solo los escalones que corrigen la violación (``CORRIGEN_ESCALONES``). Un módulo de banco más solo en la misma barra
    (la escalera pone sus bancos en una), hasta su ``tope`` (el valle y ``escalera.modulos_max``) y mientras la barra
    peor mejore (``bancos_cerrados``); las demás obras, una vez. ``transferencia``: hay una transferencia libre del
    alimentador en su SET o su sistema (RF-17), que va después de la terna; ``transferida``: ya se hizo una."""
    corrige: set[str] = set()
    if sub:
        corrige |= CORRIGEN_ESCALONES['subtension']
    if carga:
        corrige |= CORRIGEN_ESCALONES['sobrecarga']
    con_banco = [b for b, n in modulos.items() if n > 0]
    por_escalon: dict[str, list[int]] = {}
    probados = {acciones[i].escalon for i in hechas if acciones[i] is not None}
    if transferida:
        probados.add('transferencia')
    for i, x in enumerate(acciones):
        if x is None or x.escalon not in corrige:
            continue
        if x.tipo == 'banco':
            ok = (not bancos_cerrados and (not con_banco or con_banco == [x.elemento])
                  and modulos.get(x.elemento, 0) < tope(x.elemento))
        else:
            ok = i not in hechas
        if ok:
            por_escalon.setdefault(x.escalon, []).append(i)
    disponibles = {e: bool(por_escalon.get(e)) for e in eo.ESCALONES}
    disponibles['transferencia'] = transferencia and 'transferencia' in corrige
    escalones = abiertos(disponibles, probados)
    return {i for e in escalones for i in por_escalon.get(e, [])}, escalones


def en_paralelo(circuitos: Sequence[Sequence[float]]) -> tuple[float, float, float]:
    """114:RF-160: ``(r, x, inom)`` de varios circuitos en paralelo; la corriente admisible, la que carga al 100 % al
    primero que llega (con circuitos iguales, la suma)."""
    if len(circuitos) == 1:
        return tuple(map(float, circuitos[0]))
    if all(list(c) == list(circuitos[0]) for c in circuitos):
        r, x, i = circuitos[0]
        n = len(circuitos)
        return r / n, x / n, i * n
    ys = [1 / complex(r, x) if (r or x) else complex(1e9) for r, x, _i in circuitos]
    y = sum(ys)
    z = 1 / y
    return z.real, z.imag, min((float(i) * abs(y) / abs(yi) for (_r, _x, i), yi in zip(circuitos, ys, strict=True) if i),
                               default=0.0)


def foto_de_obra(grafo: Mapping[str, Any], accion: Accion) -> dict[str, Any]:
    """114:RF-162: lo que una obra de línea o un regulador va a cambiar, para poder retirarla (:func:`retirar_obra`)."""
    nombres = set(accion.ramas or (accion.elemento,)) if accion.tipo in ('terna', 'seccion') else set()
    return {'ramas': {str(r['id']): dict(r) for r in grafo['ramas'] if str(r['id']) in nombres},
            'reguladores': list(grafo.get('reguladores') or [])}


def retirar_obra(grafo: dict[str, Any], foto: Mapping[str, Any]) -> None:
    """114:RF-162: la red como estaba en ``foto``, sobre los mismos objetos (los entornos guardan sus ramas)."""
    for r in grafo['ramas']:
        previa = foto['ramas'].get(str(r['id']))
        if previa is not None:
            r.clear()
            r.update(previa)
    grafo['reguladores'] = list(foto['reguladores'])


def aplicar(grafo: dict[str, Any], accion: Accion, p: ParametrosObras) -> None:
    """Una obra sobre el grafo, como la mide el oráculo de la escalera (``optimizacion_oraculo``): el banco resta su
    módulo de reactiva; la terna pone un circuito igual en paralelo en las ramas de su camino; la sección cambia el
    conductor de sus ramas; el regulador queda en el grafo y lleva su consigna aguas abajo (:func:`con_reguladores`).

    114:RF-72, RF-73: con catálogo, una obra cuya clase no tiene módulo estándar, o con otro módulo que el del catálogo,
    se rechaza: el agente no inventa obras fuera de la Base de Datos de Módulos Estándar vigente."""
    if p.modulos:
        codigo = p.modulo_de(accion.tipo)
        if codigo is None:
            raise EntornoError(f'obra fuera del catálogo de módulos estándar: {accion.tipo} '
                               f'(el catálogo trae {", ".join(t for t, _c in p.modulos)})')
        if accion.modulo and accion.modulo != codigo:
            raise EntornoError(f'la obra {accion.tipo} lleva el módulo {accion.modulo} y el catálogo dice {codigo}')
    if accion.tipo == 'banco':
        nodo = grafo['nodos'][accion.elemento]
        nodo['q_mvar'] = float(nodo.get('q_mvar') or 0.0) - (accion.q_mvar if accion.q_mvar is not None else p.banco_mvar)
    elif accion.tipo in ('terna', 'seccion'):
        nombres = set(accion.ramas or (accion.elemento,))
        for rama in grafo['ramas']:
            if str(rama['id']) not in nombres:
                continue
            circuitos = [list(c) for c in rama.get('circuitos') or
                         [(float(rama.get('r_ohm') or 0), float(rama.get('x_ohm') or 0), float(rama.get('inom_ka') or 0))]]
            if accion.tipo == 'terna':
                circuitos.append(list(circuitos[0]))
            else:
                # 114:RF-160: el conductor nuevo va en el circuito que ya estaba, que es lo que se paga; la terna puesta
                # antes sigue en paralelo (hasta el 2026-12-30 la sección la borraba).
                _nombre, r_km, x_km, inom = accion.conductor
                km = float(rama.get('km') or 0.0)
                circuitos[0] = [float(r_km) * km, float(x_km) * km, float(inom)]
            rama['circuitos'] = circuitos
            rama['r_ohm'], rama['x_ohm'], rama['inom_ka'] = en_paralelo(circuitos)
    elif accion.tipo == 'regulador':
        # 042:RF-47: la consigna, el centro de la banda (``Parametros.consigna_regulador_pu``), y el rango de la escalera.
        grafo.setdefault('reguladores', []).append({'rama': accion.elemento, 'rango_pct': RANGO_REGULADOR_PCT,
                                                    'consigna_pu': (p.tension_min_pu + p.tension_max_pu) / 2})
    else:
        raise EntornoError(f'obra desconocida: {accion.tipo}')


@dataclass
class Lagrange:
    """Las penalidades que se aprenden (074:RF-4): suben mientras se incumple y bajan al cumplir.

    Lo que el agente no aprende es la recompensa: si eligiera sus penalidades, le bastaría con bajarlas.

    074:RF-32: tasa 0,01 y tope 10. En la corrida de Colab bdb72a42 (2026-12-03) el de sobrecarga llegó a 43,4 con tasa
    0,05 y sin tope: la penalidad final crecía más que cualquier obra y la PPO divergió.
    """

    tasa: float = 0.01
    tope: float = 10.0
    multiplicadores: dict[str, float] = field(default_factory=lambda: {'subtension': 1.0, 'sobretension': 1.0, 'sobrecarga': 1.0})

    def penalidad(self, e: Evaluacion) -> float:
        return sum(lam * getattr(e, k) for k, lam in self.multiplicadores.items())

    def actualizar(self, e: Evaluacion) -> None:
        for k, lam in self.multiplicadores.items():
            self.multiplicadores[k] = min(max(lam + self.tasa * (getattr(e, k) - _HOLGURA), 0.0), self.tope)

    def vector(self) -> list[float]:
        """074:RF-32, 114:RF-64: los tres multiplicadores sobre su tope, en su orden fijo: lo que ve la política."""
        return [self.multiplicadores.get(k, 0.0) / self.tope for k in ORDEN_LAGRANGE]


def grafo_en_valle(grafo: Mapping[str, Any], factor: float, agregados: Mapping[str, float]) -> dict[str, Any]:
    """La red en valle: la demanda por ``factor``; los bancos, los de la red y los que puso el agente, no bajan.

    Los bancos del agente restan su reactiva de ``q_mvar`` (074), así que se devuelven antes de escalar y se quitan
    después: escalarlos con la carga escondía la sobretensión de valle que provocan (spec 073). El banco fijo de la red
    va en ``banco_q_mvar`` (el oráculo lo resta de ``q_mvar`` y lo pone como shunt) y tampoco baja.
    """
    g = dict(grafo)
    nodos = {}
    for n, d in (grafo.get('nodos') or {}).items():
        banco = float(agregados.get(n, 0.0))
        fijo = float(d.get('banco_q_mvar') or 0.0)
        if 'carga_p_mw' in d:
            p, q = float(d.get('carga_p_mw') or 0.0) * factor, float(d.get('carga_q_mvar') or 0.0) * factor
            nodos[n] = {**d, 'carga_p_mw': p, 'carga_q_mvar': q, 'p_mw': p - float(d.get('gen_p_mw') or 0.0),
                        'q_mvar': q - float(d.get('gen_q_mvar') or 0.0) - fijo - banco}
        else:
            # Sin la carga aparte, ``q_mvar`` es la neta con el banco fijo dentro: la carga es ella más el banco.
            q_carga = float(d.get('q_mvar') or 0.0) + banco + fijo
            nodos[n] = {**d, 'p_mw': float(d.get('p_mw') or 0.0) * factor, 'q_mvar': q_carga * factor - banco - fijo}
    g['nodos'] = nodos
    return g


def sumar(a: Evaluacion, b: Evaluacion | None) -> Evaluacion:
    """Máxima y valle en una sola medida (114:RF-100): la red cumple solo si cumple en los dos."""
    if b is None:
        return a
    return Evaluacion(a.subtension + b.subtension, a.sobretension + b.sobretension, a.sobrecarga + b.sobrecarga, a.vm_min)


#: 114:RF-168: cuántos estados medidos guarda cada entorno; al llenarse sale el más antiguo.
MEDIDAS_MAX = 20000


class EntornoObras:
    """Un agente por alimentador, pasos simultáneos y recompensa compartida (074:RF-1, RF-2, RF-4).

    114:RF-98 a RF-102: cada agente elige entre los escalones de la escalera del conversor, en su orden; la red se juzga
    con la vara de la escalera (:func:`vara_de`) en máxima y, con ``factor_valle``, también en valle."""

    def __init__(self, grafo: Mapping[str, Any], zonas: Mapping[str, Sequence[str]], p: ParametrosObras,
                 lagrange: Lagrange | None = None, escala_costo: float | None = None,
                 factor_valle: float | None = None, modos: Mapping[str, str] | None = None,
                 protegidos: Iterable[str] = (), por_fases: bool = False) -> None:
        if not zonas:
            raise EntornoError('El piloto necesita al menos un alimentador con sus barras.')
        grafo = con_automaticos(grafo)                                  # 114:RF-161
        self.original, self.p = grafo, p
        #: 114:RF-114: medir con el flujo por fases del gemelo (tensión de la fase peor, carga de la fase más cargada) y
        #: dar a la política la tensión de cada fase; sin pedirlo, el barrido radial equilibrado de siempre.
        self.por_fases = bool(por_fases)
        #: 114:RF-109: el modo de trabajo de cada alimentador (``reglas_conversor.MODOS``); sin decirlo, desde cero.
        self.modos = modos_por_zona(grafo, zonas, modos)
        #: 114:RF-112: lo que puso o cambió el operador (``operador`` en el grafo, o pedido): no se ofrece ni se deshace.
        self.protegidos = protegidos_de(grafo, protegidos)
        self.factor_valle = factor_valle
        self.zonas = {a: set(n) for a, n in zonas.items()}
        self.lagrange = lagrange or Lagrange()
        m = muestra(grafo)
        v, th, cargas = self._flujo_de_partida(grafo, m)
        self.vara = vara_de(m, v, th, p, 'maxima', cargas)
        self.vara_valle: Vara | None = None
        if factor_valle is not None:
            gv = grafo_en_valle(grafo, factor_valle, {})
            mv = muestra(gv)
            vv, thv, cargas_v = self._flujo_de_partida(gv, mv)
            self.vara_valle = vara_de(mv, vv, thv, p, 'valle', cargas_v)
        self.arbol = arbol_de(grafo)
        self.kv_comun = kv_comun_de(grafo)
        self.acciones: dict[str, list[Accion]] = {}
        #: 114:RF-99: por qué no se ofrece cada escalón que falta, por alimentador.
        self.motivos: dict[str, dict[str, str]] = {}
        for a, n in self.zonas.items():
            self.acciones[a], self.motivos[a] = escalones_de(grafo, n, p, flujo=(m, v, th), arbol=self.arbol,
                                                             kv_comun=self.kv_comun)
            fuera = [x for x in self.acciones[a] if not accion_libre(x, self.protegidos)]
            if fuera:
                self.acciones[a] = [x for x in self.acciones[a] if accion_libre(x, self.protegidos)]
                self.motivos[a]['operador'] = (f'{cuenta(len(fuera), "obra", "obras")} sobre lo que puso el operador no se ofrecen '
                                               '(obras_del_operador_vinculantes, 114:RF-112)')
        self.escala = escala_costo or max(p.costo_banco, 1.0)
        self.presupuesto = max(sum(x.costo * (p.max_bancos if x.tipo == 'banco' else 1)
                                   for lista in self.acciones.values() for x in lista) / self.escala, 1.0)
        #: Pasos por episodio: ``max_pasos`` es por agente cuando las obras van de una en una (``EntornoPlano``).
        self.limite_pasos = p.max_pasos
        self._medidas: dict[tuple, tuple] = {}
        self.vistas: dict[tuple, tuple] = {}                    # lo que ve la política (madrl_politica)
        self.reiniciar()
        self.inicial = self.estado

    def _flujo_de_partida(self, grafo: Mapping[str, Any], m) -> tuple[np.ndarray, np.ndarray, dict[str, float] | None]:
        """La tensión, el ángulo y, por fases (114:RF-114), la carga de la fase más cargada de la red de partida, con
        el mismo flujo con que el entorno mide después: con una vara equilibrada y una medida por fases, un tramo
        monofásico ya cargado contaba como sobrecarga nueva de la primera obra."""
        sol = flujo_por_fases(m) if self.por_fases else None
        if sol is not None:
            return (con_reguladores(grafo, m, np.asarray(sol.v, dtype=float)), np.asarray(sol.theta, dtype=float),
                    carga_por_fase(m, sol.i_ramas))
        r = ModeloRadial().predecir(grafo)
        return con_reguladores(grafo, m, np.asarray(r['v'])), np.asarray(r['theta']), None

    def medir_grafo(self, grafo: Mapping[str, Any], agregados: Mapping[str, float]
                    ) -> tuple[Evaluacion, dict[str, Evaluacion], Evaluacion, dict[str, Evaluacion]]:
        """Una red cualquiera con la vara del entorno, en máxima y valle: (total, por zona, máxima, por zona en máxima)."""
        total, por = evaluar_zonas(grafo, self.p, self.zonas, self.vara, por_fases=self.por_fases)
        if self.factor_valle is None:
            return total, por, total, por
        tv, pv = evaluar_zonas(grafo_en_valle(grafo, self.factor_valle, agregados), self.p, self.zonas, self.vara_valle,
                               por_fases=self.por_fases)
        return sumar(total, tv), {z: sumar(e, pv.get(z)) for z, e in por.items()}, total, por

    def clave_estado(self) -> tuple:
        """114:RF-168: las obras en pie y los módulos de cada barra: con las mismas, la red es la misma."""
        return (frozenset((a, i) for a, h in self.hechas.items() for i in h - self.retiradas[a]
                          if self.acciones[a][i].tipo != 'banco'),
                frozenset((a, b, n) for a, por in self.modulos.items() for b, n in por.items()))

    def _medir(self) -> None:
        # 114:RF-168: el 80 % del entrenamiento se iba en volver a medir la red entera en estados ya medidos (la de
        # partida, en cada episodio). Cada medida se guarda por las obras en pie; medir no depende de cómo se llegó.
        clave = self.clave_estado()
        if clave not in self._medidas:
            if len(self._medidas) >= MEDIDAS_MAX:
                self._medidas.pop(next(iter(self._medidas)))
            self._medidas[clave] = self.medir_grafo(self.grafo, self.agregados)
        self.estado, self.por_zona, self.estado_maxima, self.por_zona_maxima = self._medidas[clave]

    def reiniciar(self) -> None:
        self.grafo = copy.deepcopy(dict(self.original))
        self.hechas: dict[str, set[int]] = {a: set() for a in self.zonas}
        #: 114:RF-100: los módulos de banco puestos por barra, su tope por el valle y si la mejora ya cerró los bancos.
        self.modulos: dict[str, dict[str, int]] = {a: {} for a in self.zonas}
        self.tope_valle: dict[str, int] = {}
        self.bancos_cerrados: dict[str, bool] = dict.fromkeys(self.zonas, False)
        self.agregados: dict[str, float] = {}
        #: 114:RF-162: las obras que se probaron y se retiraron porque creaban una sobretensión.
        self.retiradas: dict[str, set[int]] = {a: set() for a in self.zonas}
        self.costo = 0.0
        self.pasos = 0
        self._medir()

    def tope(self, barra: str) -> int:
        """114:RF-100: los módulos que admite la barra: ``max_bancos`` (``escalera.modulos_max``) o menos, si el valle
        ya mostró que uno más se pasa (073:RF-19)."""
        return min(self.p.max_bancos, self.tope_valle.get(barra, self.p.max_bancos))

    def permitidas(self, agente: str) -> tuple[set[int], list[str]]:
        """Los índices de las obras que puede elegir ``agente`` y los escalones abiertos (114:RF-98, RF-102)."""
        z = self.por_zona[agente]
        if not reglas_conversor.obras_admitidas(self.modos[agente]):
            return set(), []                                           # recalibración o bloque con obras (114:RF-109)
        if z.en_norma:
            return set(), []                                           # obras solo si hay problemas
        return obras_permitidas(self.acciones[agente], self.hechas[agente], sub=z.subtension > 0,
                                carga=z.sobrecarga > 0, modulos=self.modulos[agente], tope=self.tope,
                                bancos_cerrados=self.bancos_cerrados[agente])

    def mascara(self, agente: str) -> np.ndarray:
        """Qué puede elegir un agente: la acción 0 siempre; una obra, solo si hay problemas en su zona y su escalón de la
        escalera está abierto (114:RF-98)."""
        m = np.zeros(len(self.acciones[agente]) + 1, dtype=bool)
        m[NINGUNA] = True
        for i in self.permitidas(agente)[0]:
            m[i + 1] = True
        return m

    def _aplicar(self, agente: str, i: int) -> float:
        accion = self.acciones[agente][i]
        aplicar(self.grafo, accion, self.p)
        self.hechas[agente].add(i)
        if accion.tipo == 'banco':
            self.modulos[agente][accion.elemento] = self.modulos[agente].get(accion.elemento, 0) + 1
            self.agregados[accion.elemento] = self.agregados.get(accion.elemento, 0.0) + float(accion.q_mvar or 0.0)
        return accion.costo

    def _quitar_banco(self, agente: str, accion: Accion) -> None:
        """Deshace el último módulo de banco: el valle no lo admite o ya no mejora la barra peor (073:RF-19, 098:RF-41)."""
        nodo = self.grafo['nodos'][accion.elemento]
        nodo['q_mvar'] = float(nodo.get('q_mvar') or 0.0) + float(accion.q_mvar or 0.0)
        self.modulos[agente][accion.elemento] -= 1
        self.agregados[accion.elemento] -= float(accion.q_mvar or 0.0)
        if not self.modulos[agente][accion.elemento]:
            del self.modulos[agente][accion.elemento]
            self.hechas[agente].discard(self.acciones[agente].index(accion))

    def paso(self, elegidas: Mapping[str, int]) -> tuple[float, bool]:
        """Aplica una acción por agente; devuelve la recompensa común y si terminó el episodio."""
        gasto = 0.0
        mascaras = {a: self.mascara(a) for a in elegidas}
        antes = (self.estado, self.por_zona, self.estado_maxima, self.por_zona_maxima)
        bancos: dict[str, Accion] = {}
        fotos: dict[str, dict[str, Any]] = {}
        for agente, indice in elegidas.items():
            if indice == NINGUNA:
                continue
            if not mascaras[agente][indice]:
                raise EntornoError(f'{agente}: la acción {indice} está fuera de su máscara')
            if self.acciones[agente][indice - 1].tipo != 'banco':
                fotos[agente] = foto_de_obra(self.grafo, self.acciones[agente][indice - 1])
            gasto += self._aplicar(agente, indice - 1)
            if self.acciones[agente][indice - 1].tipo == 'banco':
                bancos[agente] = self.acciones[agente][indice - 1]
        hizo = any(i != NINGUNA for i in elegidas.values())
        self.pasos += 1
        self._medir()
        # 114:RF-100: un módulo más de banco se queda solo si el valle lo admite (nada peor que al empezar) y si mejora la
        # barra peor del alimentador en máxima, como ``modulos_en_valle`` y ``modulos_por_mejora`` de la escalera.
        quitados = []
        for agente, x in bancos.items():
            sobra_valle = self.por_zona[agente].sobretension > antes[1][agente].sobretension + RUIDO_PU
            sin_mejora = self.por_zona_maxima[agente].vm_min <= antes[3][agente].vm_min + MEJORA_MINIMA_BANCO_PU
            if sobra_valle or sin_mejora:
                if sobra_valle:
                    self.tope_valle[x.elemento] = self.modulos[agente][x.elemento] - 1
                self.bancos_cerrados[agente] = True
                self._quitar_banco(agente, x)
                gasto -= x.costo
                quitados.append(agente)
        # 114:RF-162: una sección, terna o regulador que crea una sobretensión se descarta, como la variante que no pasa
        # ``cumple_en_valle``: queda probada, no se paga y se abre el escalón siguiente. Si se quedaba, ninguna acción
        # posterior bajaba la tensión y el episodio ya no podía llegar a norma.
        for agente, foto in fotos.items():
            if self.por_zona[agente].sobretension > antes[1][agente].sobretension + RUIDO_PU:
                retirar_obra(self.grafo, foto)
                self.retiradas[agente].add(elegidas[agente] - 1)
                gasto -= self.acciones[agente][elegidas[agente] - 1].costo
                quitados.append(agente)
        if quitados:
            self._medir()
        self.costo += gasto
        fin = self.estado.en_norma or self.pasos >= self.limite_pasos or not hizo
        # La violación se cobra una vez, por cómo queda la red. Cobrada en cada paso, cada obra alargaba el
        # episodio y sumaba castigo: MaskablePPO aprendió a terminar sin hacer nada, con el multiplicador en 27.
        return -gasto / self.escala - (self.penalidad_final() if fin else 0.0), fin

    def relativa(self) -> Evaluacion:
        """Lo que queda de cada violación frente a la inicial: las sumas en p.u. no se comparan con un costo."""
        def parte(ahora: float, inicio: float) -> float:
            return ahora / inicio if inicio else float(ahora > 0)

        return Evaluacion(parte(self.estado.subtension, self.inicial.subtension),
                          parte(self.estado.sobretension, self.inicial.sobretension),
                          parte(self.estado.sobrecarga, self.inicial.sobrecarga), self.estado.vm_min)

    def penalidad_final(self) -> float:
        """Dejar el problema entero cuesta al menos todas las obras: si no, rendirse sale más barato que arreglar.

        Con la violación en p.u., dejar la red fuera de norma costaba 2,6 y arreglarla, 5. El cargo fijo es
        porque la puerta pide norma, sin términos medios: en proporción a lo que falta, MaskablePPO se quedaba
        en 0,9472 p.u. con un banco menos.
        """
        if self.estado.en_norma:
            return 0.0
        return self.presupuesto * (1.0 + self.lagrange.penalidad(self.relativa()))

    def obras(self) -> list[str]:
        salida = []
        for a, h in self.hechas.items():
            for i in h - self.retiradas[a]:
                x = self.acciones[a][i]
                # Un módulo de banco por entrada, como las lee la web y la puerta (``a:tipo:elemento``).
                n = self.modulos[a].get(x.elemento, 1) if x.tipo == 'banco' else 1
                salida += [f'{a}:{x.tipo}:{x.elemento}'] * n
        return sorted(salida)

    def sin_oferta(self) -> list[dict[str, Any]]:
        """114:RF-99, RF-102: cada violación de partida que ningún escalón ofrecido corrige, con por qué falta cada uno."""
        salida = []
        for a, z in self.por_zona.items():
            tiene = {x.escalon for x in self.acciones[a]}
            for v in ('subtension', 'sobrecarga', 'sobretension'):
                if getattr(z, v) > 0 and not (CORRIGEN_ESCALONES[v] & tiene):
                    salida.append({'agente': a, 'caso': 'maxima' if self.factor_valle is None else 'maxima+valle',
                                   'violacion': v, 'cuanto': round(float(getattr(z, v)), 4),
                                   'falta': [f'{e}: {self.motivos[a].get(e, "sin obra que ofrecer")}'
                                             for e in eo.ESCALONES if e in CORRIGEN_ESCALONES[v]]})
        return salida


class EntornoPlano:
    """Una obra por paso en un espacio fijo: la forma que pide MaskablePPO, el control del piloto (074:RF-9).

    No depende de ninguna biblioteca de aprendizaje; el adaptador a gymnasium vive en la herramienta. La
    acción 0 termina el episodio; las penalidades se actualizan al terminar, con el estado final.
    """

    def __init__(self, entorno: EntornoObras) -> None:
        self.e = entorno
        # Una obra por paso: un sistema de 30 alimentadores necesita más pasos que uno solo.
        entorno.limite_pasos = entorno.p.max_pasos * len(entorno.zonas)
        self.todas = [(a, i + 1) for a, lista in entorno.acciones.items() for i in range(len(lista))]
        self.n_acciones = len(self.todas) + 1
        self.tam_observacion = 4 + 2 * len(self.todas)

    def reiniciar(self) -> np.ndarray:
        self.e.reiniciar()
        return self.observar()

    def observar(self) -> np.ndarray:
        x = self.e.estado
        obs = [x.vm_min, x.subtension, x.sobretension, x.sobrecarga / 100]
        for a, i in self.todas:
            obs += [float(i - 1 in self.e.hechas[a]), self.e.acciones[a][i - 1].costo / self.e.escala]
        return np.asarray(obs, dtype=np.float32)

    def mascara(self) -> np.ndarray:
        por_agente = {a: self.e.mascara(a) for a in self.e.zonas}
        return np.array([True] + [bool(por_agente[a][i]) for a, i in self.todas], dtype=bool)

    def paso(self, indice: int) -> tuple[np.ndarray, float, bool]:
        elegidas = {} if indice == 0 else dict([self.todas[indice - 1]])
        recompensa, fin = self.e.paso(elegidas)
        if fin:
            self.e.lagrange.actualizar(self.e.relativa())
        return self.observar(), recompensa, fin


def resultado(entorno: EntornoObras, nombre: str, evaluaciones: int) -> dict[str, Any]:
    out = {'control': nombre, 'en_norma': entorno.estado.en_norma, 'costo': entorno.costo, 'vm_min': entorno.estado.vm_min,
           'obras': entorno.obras(), 'evaluaciones': evaluaciones,
           'violacion': entorno.estado.subtension + entorno.estado.sobretension + entorno.estado.sobrecarga / 100,
           'alimentadores_en_norma': sum(e.en_norma for e in entorno.por_zona.values()),
           'alimentadores': len(entorno.zonas), 'acciones': CONTRATO_ACCIONES,
           # 114:RF-100: los módulos de banco de cada barra, como los da la escalera.
           'modulos': {b: n for por in entorno.modulos.values() for b, n in por.items()}}
    p = entorno.p
    if p.modulos or p.entregable or p.citas:
        # 114:RF-74: el episodio guarda con qué norma y qué módulos se midió, para que se pueda auditar.
        out['norma'] = {'entregable': p.entregable, 'citas': list(p.citas),
                        'modulos': {t: c for t, c in p.modulos},
                        'limites': {'tension_min_pu': p.tension_min_pu, 'tension_max_pu': p.tension_max_pu,
                                    'cargabilidad_max_pct': p.cargabilidad_max_pct}}
    return out


def control_escalera(entorno: EntornoObras) -> dict[str, Any]:
    """La referencia sin aprendizaje: en cada paso, cada agente toma la primera obra que su máscara permite, que es la
    del escalón más bajo abierto de la escalera (114:RF-98)."""
    entorno.reiniciar()
    n = 0
    while True:
        elegidas = {}
        for a in entorno.zonas:
            permitidas = np.flatnonzero(entorno.mascara(a))
            elegidas[a] = int(permitidas[1]) if len(permitidas) > 1 else NINGUNA
        _, fin = entorno.paso(elegidas)
        n += 1
        if fin:
            return resultado(entorno, 'escalera', n)


def _variables_nsga(entorno: EntornoObras, acciones: Mapping[str, Sequence[Accion]]) -> list[tuple[str, Accion]]:
    """Las variables de NSGA-II: cada obra una vez y cada barra de banco, un bit por módulo hasta su tope (114:RF-100)."""
    return [(a, x) for a, lista in acciones.items() for x in lista
            for _ in range(entorno.p.max_bancos if x.tipo == 'banco' else 1)]


def _aplicar_bits(entorno: EntornoObras, g: dict[str, Any], bits, todas) -> tuple[float, dict[str, float], dict[str, set]]:
    costo, agregados, barras = 0.0, {}, {}
    for b, (a, x) in zip(bits, todas, strict=True):
        if b:
            aplicar(g, x, entorno.p)
            costo += x.costo
            if x.tipo == 'banco':
                agregados[x.elemento] = agregados.get(x.elemento, 0.0) + float(x.q_mvar or 0.0)
                barras.setdefault(a, set()).add(x.elemento)
    return costo, agregados, barras


def control_nsga2(entorno: EntornoObras, *, generaciones: int = 30, poblacion: int = 40, semilla: int = 1) -> dict[str, Any]:
    """NSGA-II sobre las mismas obras: minimiza costo y violación, sin la máscara de la escalera (074:RF-5), con la vara
    del entorno en máxima y valle (114:RF-100, RF-101). Los bancos de un alimentador van en una sola barra, como en la
    escalera: una combinación con dos barras cuenta como violación."""
    from pymoo.algorithms.moo.nsga2 import NSGA2
    from pymoo.core.problem import ElementwiseProblem
    from pymoo.operators.crossover.pntx import TwoPointCrossover
    from pymoo.operators.mutation.bitflip import BitflipMutation
    from pymoo.operators.sampling.rnd import BinaryRandomSampling
    from pymoo.optimize import minimize

    todas = _variables_nsga(entorno, entorno.acciones)
    if not todas:
        entorno.reiniciar()
        return resultado(entorno, 'nsga2', 0)
    base = entorno.original
    cuenta = [0]

    def medir(bits) -> tuple[float, float]:
        g = copy.deepcopy(dict(base))
        costo, agregados, barras = _aplicar_bits(entorno, g, bits, todas)
        e = entorno.medir_grafo(g, agregados)[0]
        cuenta[0] += 1
        dos_barras = sum(len(b) - 1 for b in barras.values())
        return costo, e.subtension + e.sobretension + e.sobrecarga + dos_barras

    class Problema(ElementwiseProblem):
        def __init__(self) -> None:
            super().__init__(n_var=len(todas), n_obj=2, xl=0, xu=1, vtype=bool)

        def _evaluate(self, x, out, *_a, **_k) -> None:
            out['F'] = list(medir(x))

    final = minimize(Problema(), NSGA2(pop_size=poblacion, sampling=BinaryRandomSampling(), crossover=TwoPointCrossover(),
                                       mutation=BitflipMutation(), eliminate_duplicates=True),
                     ('n_gen', generaciones), seed=semilla, verbose=False)
    xs = np.atleast_2d(final.X)
    fs = np.atleast_2d(final.F)
    validos = np.flatnonzero(fs[:, 1] <= 1e-9)
    # Entre las que cumplen, la más barata; si ninguna cumple, la que menos incumple.
    mejor = validos[np.argmin(fs[validos, 0])] if len(validos) else int(np.argmin(fs[:, 1]))
    _poner(entorno, [(a, x) for b, (a, x) in zip(xs[mejor], todas, strict=True) if b])
    return resultado(entorno, 'nsga2', cuenta[0])


def _poner(entorno: EntornoObras, elegidas: Sequence[tuple[str, Accion]]) -> None:
    entorno.reiniciar()
    for a, x in elegidas:
        entorno.costo += entorno._aplicar(a, entorno.acciones[a].index(x))
    entorno._medir()


def subred(grafo: Mapping[str, Any], nodos: set[str]) -> dict[str, Any]:
    """Un alimentador con el camino que lo une a su fuente: lo que NSGA-II necesita para evaluarlo solo."""
    vecinos: dict[str, list[str]] = {}
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True):
            vecinos.setdefault(r['desde'], []).append(r['hasta'])
            vecinos.setdefault(r['hasta'], []).append(r['desde'])
    padre: dict[str, str | None] = {}
    for fuente in (n for n, d in grafo['nodos'].items() if d.get('fuente')):
        if fuente in padre:
            continue
        padre[fuente] = None
        pila = [fuente]
        while pila:
            u = pila.pop()
            for w in vecinos.get(u, []):
                if w not in padre:
                    padre[w] = u
                    pila.append(w)
    dentro = set(nodos)
    for n in nodos:
        while (u := padre.get(n)) is not None and u not in dentro:
            dentro.add(u)
            n = u
    ramas = [r for r in grafo.get('ramas') or [] if r['desde'] in dentro and r['hasta'] in dentro]
    salida = {'nodos': {n: d for n, d in grafo['nodos'].items() if n in dentro}, 'ramas': ramas}
    ids = {str(r.get('id')) for r in ramas}
    reguladores = [x for x in grafo.get('reguladores') or [] if str(x.get('rama')) in ids]
    if reguladores:
        salida['reguladores'] = reguladores                    # 114:RF-98: el regulador sigue en su subred
    return salida


def control_nsga2_sistema(entorno: EntornoObras, *, generaciones: int = 30, poblacion: int = 40,
                          semilla: int = 1) -> dict[str, Any]:
    """NSGA-II para todos los alimentadores de un sistema eléctrico, uno a uno (074:RF-12).

    Un solo NSGA-II con las obras de los 30 alimentadores de Chincha son 240 variables y un flujo de 0,7 s por
    evaluación. Cada alimentador se optimiza con su camino a la fuente, que es lo que lo acopla a los demás en la
    física radial, y lo elegido se mide luego junto en todo el sistema: ese resultado es el que cuenta.
    """
    entorno.reiniciar()
    elegidas: list[tuple[str, Accion]] = []
    por_alimentador: dict[str, Any] = {}
    evaluaciones = 0
    for agente, nodos in sorted(entorno.zonas.items()):
        if (entorno.por_zona[agente].en_norma or not entorno.acciones[agente]
                or not reglas_conversor.obras_admitidas(entorno.modos[agente])):           # 114:RF-109
            por_alimentador[agente] = {'en_norma': entorno.por_zona[agente].en_norma, 'obras': 0}
            if not reglas_conversor.obras_admitidas(entorno.modos[agente]):
                por_alimentador[agente]['modo'] = entorno.modos[agente]      # por qué no se buscaron obras
            continue
        sub = EntornoObras(subred(entorno.original, nodos), {agente: nodos}, entorno.p, escala_costo=entorno.escala,
                           factor_valle=entorno.factor_valle, modos={agente: entorno.modos[agente]},
                           protegidos=entorno.protegidos, por_fases=entorno.por_fases)     # 114:RF-114: la misma medida
        sub.acciones = {agente: entorno.acciones[agente]}
        r = control_nsga2(sub, generaciones=generaciones, poblacion=poblacion, semilla=semilla)
        evaluaciones += r['evaluaciones']
        for i in sorted(sub.hechas[agente]):
            x = sub.acciones[agente][i]
            elegidas += [(agente, x)] * (sub.modulos[agente].get(x.elemento, 1) if x.tipo == 'banco' else 1)
        por_alimentador[agente] = {'en_norma': r['en_norma'], 'obras': len(sub.hechas[agente]), 'costo': r['costo']}
    _poner(entorno, elegidas)
    salida = resultado(entorno, 'nsga2_sistema', evaluaciones)
    salida['por_alimentador'] = por_alimentador
    return salida


def comparar_controles(grafo: Mapping[str, Any], zonas: Mapping[str, Sequence[str]], p: ParametrosObras,
                       medir_nsga2: Callable[..., dict[str, Any]] = control_nsga2, *,
                       factor_valle: float | None = None, por_fases: bool = False) -> dict[str, Any]:
    """Los dos controles sobre la misma red: la referencia que el aprendizaje tendrá que superar. Con ``por_fases``
    (114:RF-114), medidos por fases, como la política que se compara con ellos."""
    entorno = EntornoObras(grafo, zonas, p, factor_valle=factor_valle, por_fases=por_fases)
    inicio = entorno.estado
    return {'inicio': {'en_norma': inicio.en_norma, 'vm_min': inicio.vm_min, 'subtension': inicio.subtension,
                       'sobrecarga': inicio.sobrecarga},
            'acciones': {a: len(x) for a, x in entorno.acciones.items()},
            'escalera': control_escalera(entorno), 'nsga2': medir_nsga2(entorno)}


# ------------------------------------------------------------------ manifiesto del modelo (074:RF-11, RF-13, RF-20)
# Hasta el 2026-12-09 vivían en madrl_puerta; madrl_politica los usa al guardar la política y madrl_puerta usa la
# política: aquí, en el entorno que importan los dos, no hay ciclo entre ellos (002:RF-4).
ESQUEMA_MODELO = 'convertersmartgrid-madrl-modelo-v1'


def huella_contenido(datos: Any) -> str:
    """La huella SHA-256 del contenido en JSON canónico: la de una red, una separación o una orden de la puerta."""
    crudo = json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=float).encode('utf-8')
    return hashlib.sha256(crudo).hexdigest()


def huella_grafo(grafo: Mapping[str, Any]) -> str:
    """La del contenido, no la del fichero: la misma red copiada con otro nombre sigue siendo vista."""
    return huella_contenido(grafo)


def alimentadores_de(grafo: Mapping[str, Any]) -> list[str]:
    """Los agentes de una red (074:RF-11): sus cabeceras, que dicen si un alimentador ya se vio en otra captura."""
    return sorted(zonas_por_alimentador(grafo))


def sed_de(grafo: Mapping[str, Any]) -> list[str]:
    """074:RF-20: los transformadores de una red por su nombre corto (el último tramo de su ruta): el mismo en cualquier
    proyecto que tenga esa SED, a diferencia de su ruta, que lleva el nombre de la red."""
    return sorted({re.split(r'[\\/]', str(r.get('id')))[-1] for r in grafo.get('ramas') or []
                   if r.get('clase') in ('ElmTr2', 'ElmTr3')})


def red_declarada(nombre: str, grafo: Mapping[str, Any]) -> dict[str, Any]:
    return {'nombre': nombre, 'huella': huella_grafo(grafo), 'alimentadores': alimentadores_de(grafo),
            'sed': sed_de(grafo)}


def manifiesto_modelo(*, politica: str, ocultas: int, cabezas: int, parametros: ParametrosObras,
                      entrenamiento: Sequence[Mapping[str, Any]], huella_pesos: str, **extra: Any) -> dict[str, Any]:
    """Lo que el entrenamiento deja junto a los pesos: con qué redes se entrenó y con qué límites y costos.

    114:RF-113: también la huella del registro de reglas del código que entrenó (``reglas``); al volver de Colab, una
    política con otra huella no se usa (``madrl_obras.exigir_reglas``)."""
    from dataclasses import asdict

    from ..dominio import reglas_conversor

    return {'esquema': ESQUEMA_MODELO, 'politica': politica, 'ocultas': ocultas, 'cabezas': cabezas,
            'parametros': asdict(parametros), 'entrenamiento': [dict(r) for r in entrenamiento],
            'huella_pesos': huella_pesos, 'reglas': reglas_conversor.huella(), **extra}

"""N-1 con el motor abierto como restricción de los agentes (114:RF-119, T53; 117:RF-15).

Los agentes de la 114 no pueden pedir a DIgSILENT un ``ComSimoutage`` por paso: hay una sola licencia y cada estudio
cuesta segundos (114:RF-4). La RF-119 pide que el N-1 entre como restricción (escudo y lagrangiano), no como acción, y
que lo calcule el motor abierto. Aquí no hay un flujo nuevo: cada contingencia se resuelve con el evaluador del entorno
(``masac_entorno.MotorAbierto`` por defecto, el mismo camino que ``EntornoAgente._evaluar``) y sus violaciones se miden
con ``madrl_obras.evaluar_flujo``. La topología (qué barra tiene fuente) sale de ``muestra().alimentado``, la misma con
que el flujo da 0 p.u. a una isla, y las islas de ``native_snapshot.componentes``: si el N-1 recorriera el grafo por su
cuenta, una rama con un extremo fuera de los nodos haría que el estudio diera una barra por servida y el flujo, no.

La contingencia saca de servicio una rama (línea, transformador o acoplador) o una fuente, como ``ComSimoutage`` con el
elemento fuera (117:RF-15). Las barras que el caso intacto alimentaba y que quedan sin camino a una fuente se intentan
alimentar cerrando una maniobra de respaldo abierta (solo interruptores o seccionadores,
``reglas_conversor.maniobra_admitida``, 114:RF-111), una por isla, la que deja menos sin servir y menos violación. Lo que
no se recupera es potencia sin servir; lo que se recupera con violaciones no queda cubierto.

Cada contingencia se mide por lo que empeora frente al caso intacto, no en valor absoluto: una subtensión o una isla que
ya había antes de la contingencia no es culpa de la rama que se pierde. Si se sumara en absoluto, una red con 200 ramas y
0,02 p.u. de subtensión previa daba 4 p.u. de «N-1» aunque todas las contingencias se recuperasen bien, y el
multiplicador subía a su tope como en la corrida que motivó 074:RF-32. La medida para el lagrangiano es la de la peor
contingencia, que no cambia con el tamaño de la red (10, 50 o 200 alimentadores dan la misma escala).

Nada de aquí escribe en la red de entrada: cada contingencia trabaja sobre una copia.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from ..dominio import reglas_conversor
from ..dominio.metodologia_entregables import CriteriosN1
from .digital_twin.native_snapshot import componentes
from .digital_twin.oraculo import muestra
from .madrl_obras import (
    ORDEN_LAGRANGE,
    RUIDO_CARGA_PCT,
    RUIDO_PU,
    Evaluacion,
    Lagrange,
    ParametrosObras,
    Vara,
    cargas_de_rama,
    con_reguladores,
    evaluar_flujo,
    tramos_de_media,
    vara_de,
)
from .masac_entorno import MotorAbierto

#: El identificador de la contingencia de una fuente: ``fuente:<barra>``. Distinto del nombre de cualquier rama, para
#: que el estudio y su registro no confundan la pérdida de la barra ``S0`` con la de una rama llamada igual.
PREFIJO_FUENTE = 'fuente:'


class N1Error(ValueError):
    """Una red con la que no se puede plantear el N-1."""


# ------------------------------------------------------------------ topología
def _cerradas(ramas: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [r for r in ramas if r.get('cerrada', True)]


def _vivas(m) -> set[str]:
    """Las barras a las que llega una fuente según la muestra del flujo (``Muestra.alimentado``)."""
    return {n for n, a in zip(m.ids, m.alimentado, strict=True) if a}


def _islas(grafo: Mapping[str, Any], sin: set[str]) -> list[tuple[str, ...]]:
    """Las islas de barras sin alimentar con ``native_snapshot.componentes``, cada una ordenada y en orden estable."""
    tramos = [(r['desde'], r['hasta'], True) for r in _cerradas(grafo.get('ramas') or [])
              if r['desde'] in sin and r['hasta'] in sin]
    return [tuple(c) for c in componentes(sorted(sin), tramos)]


def demanda_mw(nodo: Mapping[str, Any]) -> float:
    """La demanda de una barra: ``carga_p_mw`` (la bruta, como ``muestra_radial.escalar_nodo``) si el grafo la trae
    aparte, si no ``p_mw`` (la neta, la que usa ``muestra``), nunca negativa. Con la neta, una isla con una central
    pequeña parecería servida aunque su carga se quede sin fuente."""
    valor = nodo.get('carga_p_mw') if 'carga_p_mw' in nodo else nodo.get('p_mw')
    return max(float(valor or 0.0), 0.0)


def contingencias_de(grafo: Mapping[str, Any], *, clases: Iterable[str] | None = None,
                     excluir: Iterable[str] = (), fuentes: bool = True) -> list[str]:
    """Las contingencias N-1 de 117:RF-15: cada rama en servicio (líneas, transformadores y acopladores) y, con
    ``fuentes``, cada fuente (``fuente:<barra>``), en orden de su nombre. ``clases`` limita las clases de las ramas;
    ``excluir``, las contingencias por su identificador.

    Una rama abierta no es contingencia: ya está fuera. Ningún tamaño está fijado: salen tantas como elementos."""
    filtro = set(clases) if clases is not None else None
    fuera = set(excluir)
    ids = [str(r['id']) for r in _cerradas(grafo.get('ramas') or [])
           if filtro is None or str(r.get('clase') or '') in filtro]
    if fuentes:
        ids += [PREFIJO_FUENTE + n for n, d in (grafo.get('nodos') or {}).items() if d.get('fuente')]
    return sorted(i for i in ids if i not in fuera)


def respaldos_de(grafo: Mapping[str, Any], isla: Iterable[str], vivas: set[str],
                 protegidos: Iterable[str] = ()) -> list[str]:
    """Las maniobras abiertas que unen la isla con lo que sigue alimentado: solo interruptores o seccionadores
    (114:RF-111) y nunca una que el operador cambió (``operador`` en la rama o su nombre en ``protegidos``, 114:RF-9)."""
    isla, prot = set(isla), set(protegidos)
    salida = []
    for r in grafo.get('ramas') or []:
        if r.get('cerrada', True) or str(r['id']) in prot or r.get('operador'):
            continue
        if not reglas_conversor.maniobra_admitida(r)[0]:
            continue
        a, b = r['desde'], r['hasta']
        if (a in isla and b in vivas) or (b in isla and a in vivas):
            salida.append(str(r['id']))
    return sorted(salida)


# ------------------------------------------------------------------ transformadores
def cargas_de_transformadores(m, v: np.ndarray, th: np.ndarray) -> dict[str, float]:
    """La carga en % de cada rama entre dos niveles (las que ``tramos_de_media`` deja fuera), con ``cargas_de_rama``.

    ``cargas_de_rama`` reparte la corriente por un árbol: de dos transformadores en paralelo (los mismos extremos, en el
    mismo sentido), uno lleva toda la corriente y el otro 0 %. En el N-1 de una SET eso es justo lo que se mira: dos de
    60 % cada uno dejan uno al 120 % al perder el otro, y con el árbol el caso intacto ya salía al 120 %. Aquí la
    corriente del grupo se reparte por la inversa de la impedancia de cada uno, como en el flujo con los dos cerrados."""
    cargas = cargas_de_rama(m, v, th)
    media = tramos_de_media(m)
    grupos: dict[tuple[int, int], list[int]] = {}
    for k in range(0, m.aristas.shape[1], 2):
        if m.ramas[k] not in media:
            grupos.setdefault((int(m.aristas[0, k]), int(m.aristas[1, k])), []).append(k)
    salida: dict[str, float] = {}
    for ks in grupos.values():
        corriente = sum(cargas.get(m.ramas[k], 0.0) * float(m.inom[k]) / 100 for k in ks)
        y = [1 / abs(m.z[k]) if abs(m.z[k]) > 0 else 0.0 for k in ks]
        for k, yk in zip(ks, y, strict=True):
            if m.inom[k] > 0:
                parte = corriente * yk / sum(y) if len(ks) > 1 and sum(y) > 0 else corriente
                salida[m.ramas[k]] = 100 * parte / float(m.inom[k])
    return salida


# ------------------------------------------------------------------ resultado
def _incremento(x: float, base: float, ruido: float) -> float:
    """Lo que la contingencia empeora frente al caso intacto; por debajo del ruido del flujo, nada."""
    d = float(x) - float(base)
    return d if d > ruido else 0.0


@dataclass(frozen=True)
class ResultadoContingencia:
    """Lo que deja una contingencia con su mejor respaldo."""

    #: La rama o la fuente (``fuente:<barra>``) fuera de servicio.
    elemento: str
    #: Las maniobras de respaldo cerradas, una por isla recuperada.
    respaldo: tuple[str, ...]
    #: Las barras que el caso intacto alimentaba y que siguen sin alimentar tras el respaldo, y su demanda.
    sin_alimentar: tuple[str, ...]
    sin_servir_mw: float
    #: Las violaciones con la vara del estudio, en valor absoluto (para el registro).
    evaluacion: Evaluacion
    por_zona: Mapping[str, Evaluacion]
    #: Lo que la contingencia empeora frente al caso intacto: tensión de barras, tramos y transformadores (117:RF-15).
    incremento: Evaluacion
    sobrecarga_trafos: float
    convergio: bool
    motor: str

    @property
    def rama(self) -> str:
        """El nombre de antes: el elemento en falta."""
        return self.elemento

    @property
    def cubierta(self) -> bool:
        """Cubierta: nada que el caso intacto servía queda sin servir, nada empeora y el flujo converge."""
        return self.sin_servir_mw == 0 and self.incremento.en_norma and self.convergio

    def como_dict(self) -> dict[str, Any]:
        e, i = self.evaluacion, self.incremento
        return {'elemento': self.elemento, 'respaldo': list(self.respaldo), 'sin_alimentar': list(self.sin_alimentar),
                'sin_servir_mw': self.sin_servir_mw, 'cubierta': self.cubierta, 'convergio': self.convergio,
                'motor': self.motor, 'subtension': e.subtension, 'sobretension': e.sobretension,
                'sobrecarga': e.sobrecarga, 'sobrecarga_trafos': self.sobrecarga_trafos, 'vm_min': e.vm_min,
                'incremento': {k: getattr(i, k) for k in ORDEN_LAGRANGE}}


@dataclass(frozen=True)
class MedidaN1:
    """114:RF-119: la medida de la restricción N-1 para el lagrangiano de los agentes.

    Tiene los mismos nombres que :class:`madrl_obras.Evaluacion` (``subtension``, ``sobretension``, ``sobrecarga``) para
    que ``madrl_obras.Lagrange`` la pese con sus multiplicadores sin cambiar nada; ``sin_servir_mw`` y ``n1`` (la fracción
    de contingencias no cubiertas) van para un multiplicador propio (``Lagrange(multiplicadores={'n1': ...})``).

    Cada valor es el de la peor contingencia y sobre el caso intacto: la suma crecía con el número de ramas y cobraba la
    violación del caso N una vez por contingencia, encima de la penalidad del paso. Cero en todo: el N-1 se cumple."""

    subtension: float
    sobretension: float
    sobrecarga: float
    sin_servir_mw: float
    n1: float
    contingencias: int
    no_cubiertas: tuple[str, ...]

    @property
    def cumple(self) -> bool:
        return not self.no_cubiertas


@dataclass
class EstudioN1:
    """El N-1 de una red: el caso intacto, cada contingencia y su medida."""

    base: Evaluacion
    vara: Vara
    contingencias: list[ResultadoContingencia] = field(default_factory=list)
    #: 114 T43: los criterios con que se juzgó (``CriteriosN1.como_dict`` con ``limites`` y ``exigible``), o ``None``.
    criterios: dict[str, Any] | None = None

    def medida(self) -> MedidaN1:
        return medida_de(self.contingencias)

    def como_dict(self) -> dict[str, Any]:
        m = self.medida()
        return {'contingencias': [c.como_dict() for c in self.contingencias],
                'medida': {k: getattr(m, k) for k in (*ORDEN_LAGRANGE, 'sin_servir_mw', 'n1', 'contingencias')}
                | {'no_cubiertas': list(m.no_cubiertas), 'cumple': m.cumple},
                'criterios': self.criterios}


def medida_de(resultados: Iterable[ResultadoContingencia]) -> MedidaN1:
    """La medida de la restricción con lo que dejó cada contingencia: la peor, sobre el caso intacto (114:RF-119)."""
    resultados = list(resultados)
    no = tuple(c.elemento for c in resultados if not c.cubierta)

    def peor(valores: Iterable[float]) -> float:
        return float(max(valores, default=0.0))

    return MedidaN1(subtension=peor(c.incremento.subtension for c in resultados),
                    sobretension=peor(c.incremento.sobretension for c in resultados),
                    sobrecarga=peor(c.incremento.sobrecarga for c in resultados),
                    sin_servir_mw=peor(c.sin_servir_mw for c in resultados),
                    n1=len(no) / len(resultados) if resultados else 0.0,
                    contingencias=len(resultados), no_cubiertas=no)


def penalidad_n1(lagrange: Lagrange, medida: MedidaN1) -> float:
    """La penalidad de la restricción con los multiplicadores del agente: los mismos de ``Lagrange.penalidad``, sobre la
    medida N-1. Un multiplicador cuyo nombre no es de la medida es un error de configuración, no un cero."""
    faltan = [k for k in lagrange.multiplicadores if not hasattr(medida, k)]
    if faltan:
        raise N1Error(f'multiplicadores sin medida N-1: {", ".join(sorted(faltan))}')
    return lagrange.penalidad(medida)  # type: ignore[arg-type]


# ------------------------------------------------------------------ estudio
def _flujo(evaluador: Any, grafo: Mapping[str, Any]):
    """El flujo con el evaluador y los reguladores, como ``EntornoAgente._evaluar``: el mismo camino que un paso."""
    r = evaluador.predecir(grafo)
    m = muestra(grafo)
    v = con_reguladores(grafo, m, np.asarray(r['v']))
    return m, v, np.asarray(r['theta']), bool(r.get('convergio', True)), str(r.get('motor') or r.get('modelo') or '')


@dataclass(frozen=True)
class _Medida:
    total: Evaluacion
    por_zona: dict[str, Evaluacion]
    trafos: float
    convergio: bool
    motor: str
    vivas: set[str]


class EstudioN1Abierto:
    """El N-1 de una red con un evaluador del entorno, medido frente a su caso intacto.

    Sin ``vara``, la del caso intacto con ``vara_de(..., 'valle')``: nada peor que en el caso N, barra por barra y tramo
    por tramo (lo que ya estaba fuera solo cuenta si la contingencia lo empeora más que la tolerancia). Con la vara del
    entorno (``EntornoAgente.vara['maxima']``) se mide como el paso, y el caso intacto se resta. ``zonas`` da la medida
    por agente (sus barras). Los transformadores se miden aparte (``cargas_de_transformadores``) contra
    ``cargabilidad_max_pct``, también sobre el caso intacto.

    ``criterios`` (114 T43, ``metodologia_entregables.criterios_n1``) da los límites de emergencia del N-1 desde la
    biblioteca: completos, reemplazan a los del caso normal de ``p`` (una contingencia se juzga con la emergencia, no
    con la operación normal); incompletos, no se rellena nada (114:RF-69): se mide con ``p`` y los huecos quedan en el
    registro del estudio, con su origen y sus fuentes."""

    def __init__(self, grafo: Mapping[str, Any], p: ParametrosObras, *, evaluador: Any = None,
                 vara: Vara | None = None, zonas: Mapping[str, Iterable[str]] | None = None,
                 protegidos: Iterable[str] = (), criterios: CriteriosN1 | None = None) -> None:
        if not any(d.get('fuente') for d in (grafo.get('nodos') or {}).values()):
            raise N1Error('La red no tiene ninguna fuente: no hay N-1 que plantear.')
        self.grafo = copy.deepcopy(dict(grafo))
        self.criterios = criterios
        if criterios is not None and criterios.completos:
            p = replace(p, tension_min_pu=criterios.tension_min_pu, tension_max_pu=criterios.tension_max_pu,
                        cargabilidad_max_pct=criterios.cargabilidad_max_pct)
        self.p = p
        self.evaluador = evaluador if evaluador is not None else MotorAbierto()
        self.zonas = {z: set(n) for z, n in (zonas or {}).items()}
        self.protegidos = set(protegidos)
        m, v, th, _conv, _motor = _flujo(self.evaluador, self.grafo)
        self.vara = vara if vara is not None else vara_de(m, v, th, p, 'valle')
        self.base = evaluar_flujo(m, v, th, p, None, self.vara)[0]
        self._trafos_base = self._exceso_trafos(m, v, th)
        # Lo que el caso intacto ya no alimentaba (un alimentador que el operador dejó abierto) no es de ninguna
        # contingencia: ni se le busca respaldo ni su demanda cuenta como sin servir.
        self._vivas_base = _vivas(m)
        self._demanda = {n: demanda_mw(d) for n, d in (self.grafo.get('nodos') or {}).items()}

    def _exceso_trafos(self, m, v: np.ndarray, th: np.ndarray) -> float:
        lim = self.p.cargabilidad_max_pct
        return float(sum(max(c - lim, 0.0) for c in cargas_de_transformadores(m, v, th).values()))

    def _medir(self, grafo: Mapping[str, Any]) -> _Medida:
        m, v, th, conv, motor = _flujo(self.evaluador, grafo)
        total, por = evaluar_flujo(m, v, th, self.p, self.zonas, self.vara)
        return _Medida(total, por, self._exceso_trafos(m, v, th), conv, motor, _vivas(m))

    def _sin_servir(self, vivas: set[str]) -> tuple[tuple[str, ...], float]:
        sin = tuple(sorted(self._vivas_base - vivas))
        return sin, float(sum(self._demanda.get(n, 0.0) for n in sin))

    def _sacar(self, g: dict[str, Any], elemento: str) -> None:
        """Saca de servicio la rama o la fuente en la copia ``g``."""
        if elemento.startswith(PREFIJO_FUENTE):
            nodo = (g.get('nodos') or {}).get(elemento[len(PREFIJO_FUENTE):])
            if nodo is None or not nodo.get('fuente'):
                raise N1Error(f'la fuente {elemento} no está en la red')
            nodo['fuente'] = False
            return
        rama = next((r for r in g.get('ramas') or [] if str(r['id']) == elemento), None)
        if rama is None:
            raise N1Error(f'la rama {elemento} no está en la red')
        if not rama.get('cerrada', True):
            raise N1Error(f'la rama {elemento} ya está abierta: no es una contingencia')
        rama['cerrada'] = False

    def contingencia(self, elemento: str) -> ResultadoContingencia:
        """Saca ``elemento`` (una rama o ``fuente:<barra>``) de servicio, busca el respaldo de cada isla y mide."""
        g = copy.deepcopy(self.grafo)
        self._sacar(g, elemento)
        por_id = {str(r['id']): r for r in g.get('ramas') or []}
        cerradas: list[str] = []
        vivas = _vivas(muestra(g))
        for isla in _islas(g, self._vivas_base - vivas):
            # Una isla sin demanda (una barra de paso) no pide respaldo: cerrar por ella sería una maniobra de más.
            if sum(self._demanda.get(n, 0.0) for n in isla) <= 0:
                continue
            mejor = None
            # La rama en falta no es respaldo de sí misma: si es una maniobra, cerrarla deshacía la contingencia.
            for cand in respaldos_de(g, isla, vivas, self.protegidos | {elemento}):
                por_id[cand]['cerrada'] = True
                med = self._medir(g)
                t = med.total
                clave = (self._sin_servir(med.vivas)[1], not med.convergio,
                         t.subtension + t.sobretension + t.sobrecarga + med.trafos, cand)
                por_id[cand]['cerrada'] = False
                if mejor is None or clave < mejor:
                    mejor = clave
            if mejor is not None:
                por_id[mejor[-1]]['cerrada'] = True
                cerradas.append(mejor[-1])
                vivas = _vivas(muestra(g))
        med = self._medir(g)
        sin, mw = self._sin_servir(med.vivas)
        b, t = self.base, med.total
        incremento = Evaluacion(
            _incremento(t.subtension, b.subtension, RUIDO_PU), _incremento(t.sobretension, b.sobretension, RUIDO_PU),
            _incremento(t.sobrecarga, b.sobrecarga, RUIDO_CARGA_PCT)
            + _incremento(med.trafos, self._trafos_base, RUIDO_CARGA_PCT), t.vm_min)
        return ResultadoContingencia(elemento, tuple(cerradas), sin, mw, t, med.por_zona, incremento, med.trafos,
                                     med.convergio, med.motor)

    def correr(self, elementos: Iterable[str] | None = None) -> EstudioN1:
        """Todas las contingencias (o las dadas), en orden de su nombre: la misma red da el mismo estudio."""
        lista = sorted(set(elementos)) if elementos is not None else contingencias_de(self.grafo)
        return EstudioN1(self.base, self.vara, [self.contingencia(r) for r in lista], self._registro_criterios())

    def _registro_criterios(self) -> dict[str, Any] | None:
        """114 T43: los criterios del estudio, con qué límites se midió y si la redundancia es exigible en esta red
        (su demanda frente a ``pit.n1_demanda_min_mw``; ``None`` si la biblioteca no trae ese umbral)."""
        c = self.criterios
        if c is None:
            return None
        total = sum(self._demanda.get(n, 0.0) for n in self._vivas_base)
        return c.como_dict() | {
            'limites': ('los del N-1 de la biblioteca' if c.completos
                        else 'los del caso normal declarados (ParametrosObras)'),
            'demanda_mw': total,
            'exigible': None if c.demanda_min_mw is None else bool(total >= c.demanda_min_mw)}


def estudio_n1(grafo: Mapping[str, Any], p: ParametrosObras, *, evaluador: Any = None, vara: Vara | None = None,
               zonas: Mapping[str, Iterable[str]] | None = None, ramas: Iterable[str] | None = None,
               protegidos: Iterable[str] = (), criterios: CriteriosN1 | None = None) -> EstudioN1:
    """Atajo: el N-1 de ``grafo`` con el evaluador del entorno (114:RF-119). ``ramas`` admite también fuentes;
    ``criterios``, los límites del N-1 de la biblioteca (114 T43)."""
    return EstudioN1Abierto(grafo, p, evaluador=evaluador, vara=vara, zonas=zonas, protegidos=protegidos,
                            criterios=criterios).correr(ramas)


# ------------------------------------------------------------------ escudo
@dataclass(frozen=True)
class DecisionEscudo:
    """Lo que dice el escudo N-1 de una acción: si se admite, por qué no, y la medida antes y después."""

    admitida: bool
    motivo: str | None
    antes: MedidaN1
    despues: MedidaN1


def escudo_n1(antes: Mapping[str, Any], despues: Mapping[str, Any], p: ParametrosObras, *, evaluador: Any = None,
              protegidos: Iterable[str] = ()) -> DecisionEscudo:
    """114:RF-119: el escudo N-1 de una acción de los agentes: la red antes y después de la acción.

    Rechaza la acción que deja más contingencias sin cubrir que antes o más potencia sin servir en la peor: una
    transferencia que se lleva la cola de un alimentador y le deja sin maniobra de respaldo no se juega aunque el paso
    quede en norma. Lo que ya estaba descubierto antes no bloquea: el escudo no culpa a la acción del estado de la red.
    Cada red se mide frente a su propio caso intacto; las violaciones del caso N las juzga el paso, no el escudo."""
    ma = EstudioN1Abierto(antes, p, evaluador=evaluador, protegidos=protegidos).correr().medida()
    md = EstudioN1Abierto(despues, p, evaluador=evaluador, protegidos=protegidos).correr().medida()
    if len(md.no_cubiertas) > len(ma.no_cubiertas):
        nuevas = sorted(set(md.no_cubiertas) - set(ma.no_cubiertas))
        return DecisionEscudo(False, f'deja {len(md.no_cubiertas)} contingencias sin cubrir, antes '
                                     f'{len(ma.no_cubiertas)} ({", ".join(nuevas) or "las mismas, otras ramas"})',
                              ma, md)
    if md.sin_servir_mw > ma.sin_servir_mw + RUIDO_PU:
        return DecisionEscudo(False, f'la peor contingencia deja {md.sin_servir_mw:.3f} MW sin servir, antes '
                                     f'{ma.sin_servir_mw:.3f} MW', ma, md)
    return DecisionEscudo(True, None, ma, md)

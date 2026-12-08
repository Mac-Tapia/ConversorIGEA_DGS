"""Spec 114 (RF-110, regla 'flujo_que_converge'): las correcciones que el conversor ya hace cuando un flujo no converge,
como demostraciones para los agentes, y la penalidad de no convergencia de su recompensa.

Usuario (2026-12-07): «si no converge es error, debes corregir el conversor; los MADRL deben aprender a corregir». El
conversor ya corrige la no convergencia en tres sitios, y ninguno llegaba a los agentes:

* el oráculo, antes de importar, lleva las SED de relleno a su potencia instalada o reduce la demanda por igual hasta
  que el flujo converge (057:RF-1 a RF-4, 080:RF-45; ``oraculo.corregir_para_converger``), y lo deja en el informe de
  reglas como ``demanda_corregida``;
* la calibración cambia sola los transformadores que impiden converger, por rondas (101:RF-1 a RF-9; CA191 + CHN192,
  2026-11-09: SE20701 pedía 1 506 kVA con 50 kVA), y lo deja en ``transformadores_automaticos``;
* DIgSILENT deja en el informe los intentos del flujo, con la demanda reducida si hizo falta (015:RF-38, 078:RF-7), que
  ``powerfactory_metadata.estado_flujo`` lee en una sola forma.

Aquí no se rehace ninguna de las tres: se leen sus resultados y cada una queda como (estado que no converge, corrección
aplicada, si después convergió). Una corrección que convergió es una demostración buena; la que no, un ejemplo negativo
que ``reglas_conversor.episodio_admitido`` no deja entrenar como bueno.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from ..dominio import reglas_conversor
from ..dominio.comprobacion_flujo import NO_QUEDO_BIEN
from .masac_entorno import EntornoAgente

#: Los orígenes de una demostración, con la spec que hace la corrección.
ORIGENES = {'oraculo': '057:RF-1', 'transformadores': '101:RF-1', 'digsilent': '078:RF-7'}


@dataclass(frozen=True)
class Demostracion:
    """Una corrección del conversor ante un flujo que no converge: lo que había, lo que hizo y cómo quedó."""

    origen: str
    alimentador: str
    antes: dict[str, Any]
    correccion: dict[str, Any]
    #: ``None`` si el conversor no dejó con qué saberlo.
    convergio_despues: bool | None
    cita: str = ''
    extra: dict[str, Any] = field(default_factory=dict)

    def como_episodio(self) -> dict[str, Any]:
        """La demostración con la forma de un episodio: ``convergio`` es el de después, y lleva la huella de las reglas
        con que se juzgó (114:RF-113)."""
        ep = {'tipo': 'demostracion_convergencia', 'origen': self.origen, 'cita': self.cita or ORIGENES[self.origen],
              'alimentador': self.alimentador, 'antes': dict(self.antes), 'correccion': dict(self.correccion),
              'convergio': self.convergio_despues, 'regla': 'flujo_que_converge',
              'reglas': reglas_conversor.huella(), **self.extra}
        admitido, motivos = reglas_conversor.episodio_admitido(ep)
        # Solo es buena para imitar la corrección que se sabe que convergió. Con ``None`` (el conversor no dejó con qué
        # saberlo) el «sin señal se admite» de la regla vale para episodios anteriores a ella, no para una demostración
        # cuyo valor es justamente haber convergido: queda «sin_dato». La que no convergió no se tira: enseña qué no
        # basta, pero nunca como ejemplo bueno.
        if admitido and self.convergio_despues is True:
            ep['ejemplo'] = 'bueno'
        elif self.convergio_despues is None and admitido:
            ep['ejemplo'] = 'sin_dato'
        else:
            ep['ejemplo'] = 'negativo'
        ep['motivos'] = motivos
        return ep


#: Los estados del informe de la calibración que salen de un flujo medido (``ajuste_cabecera_pf``: VIOLACION_FISICA es
#: «no cumple con la medida hecha», NO_CONVERGE es «sin medida»). FALLO_VALIDACION_NATIVA y los demás no dicen nada del
#: flujo.
ESTADOS_CON_FLUJO = frozenset({'OK', 'VALIDO', 'AVISO_KVAR', 'VIOLACION_FISICA'})


def convergio_de_informe(informe: Mapping[str, Any]) -> bool | None:
    """Si convergió el flujo de un informe de alimentador, y solo eso (078:RF-1).

    No es «quedó bien»: un informe VALIDO sin cuadrar o con una violación física convergió. Antes se juzgaba con
    ``NO_QUEDO_BIEN`` y el cuadre, y una calibración que convergía sin cuadrar salía como «su flujo no converge». La
    lectura de DIgSILENT (``estado_flujo``) manda si el informe la trae; si no, el ``status`` de la calibración."""
    from .powerfactory_metadata import FLUJO_CONVERGE, FLUJO_NO_CONVERGE, estado_flujo

    if informe.get('error'):
        return None
    if str(informe.get('status') or '') in reglas_conversor.ESTADOS_NO_CONVERGE:
        return False
    flujo = informe.get('flujo')
    if not (isinstance(flujo, Mapping) and flujo.get('estado')) and (informe.get('load_flow')
                                                                     or informe.get('load_flow_loop')):
        flujo = estado_flujo(dict(informe))
    if isinstance(flujo, Mapping) and flujo.get('estado'):
        return {FLUJO_CONVERGE: True, FLUJO_NO_CONVERGE: False}.get(str(flujo['estado']))
    return True if str(informe.get('status') or '') in ESTADOS_CON_FLUJO else None


def _quedo_bien(informe: Mapping[str, Any]) -> bool:
    return not informe.get('error') and informe.get('status') not in NO_QUEDO_BIEN and informe.get('cuadrado') is not False


def desde_transformadores(resultado: Mapping[str, Any]) -> list[Demostracion]:
    """101:RF-1 a RF-9: cada transformador cambiado en una ronda de ``transformadores_automaticos``.

    La última ronda de cada alimentador se juzga con la convergencia de su informe final (no con «quedó bien»: el cuadre
    va aparte, en ``quedo_bien``). Las anteriores quedan sin dato: ``cambios_automaticos`` abre otra ronda para todos
    los alimentadores con SED sobre el 100 % en cuanto cualquier informe queda mal, y la siguiente puede cambiar otra
    SED, así que haber otra ronda no dice que la anterior no convergiera; y el resultado solo guarda el último informe.
    Sin informe del alimentador, tampoco se sabe (``None``)."""
    rondas = list(resultado.get('transformadores_automaticos') or [])
    finales = {str(i.get('feeder')): i for i in resultado.get('informes') or [] if isinstance(i, Mapping)}
    ultima: dict[str, int] = {}
    for ronda in rondas:
        for feeder in (ronda.get('cambios') or {}):
            ultima[str(feeder)] = int(ronda.get('ronda') or 0)
    salida: list[Demostracion] = []
    for ronda in rondas:
        n = int(ronda.get('ronda') or 0)
        for feeder, filas in sorted((ronda.get('cambios') or {}).items()):
            feeder = str(feeder)
            final = finales.get(feeder) if n == ultima[feeder] else None
            despues = convergio_de_informe(final) if final is not None else None
            extra = {'quedo_bien': _quedo_bien(final)} if final is not None else {}
            for fila in filas:
                salida.append(Demostracion(
                    'transformadores', feeder,
                    # El informe de antes de la ronda no se guarda: no se afirma que no convergiera.
                    {'sed': fila.get('sed'), 'kva': fila.get('antes_kva'), 'unidades': fila.get('antes_unidades'),
                     'motivo': 'la SED pasa del 100 % de su transformador'},  # 101:RF-1
                    {'accion': 'transformador', 'sed': fila.get('sed'), 'kva': fila.get('kva'),
                     'unidades': fila.get('unidades'), 'ronda': n},
                    despues, ORIGENES['transformadores'], dict(extra)))
    return salida


def desde_oraculo(alimentador: str, correccion: Any) -> list[Demostracion]:
    """057:RF-1 a RF-4, 080:RF-45: la corrección del oráculo antes de importar (``CorreccionOraculo`` o su
    ``as_dict()``, el ``demanda_corregida`` del informe de reglas).

    El mismo criterio que ``aplicacion.reglas._corregir_con_oraculo``: sin calcular (``convergio`` ``None``) o
    convergido sin ninguna SED cambiada no hay corrección. Lo segundo es lo que devuelve ``corregir_para_converger``
    cuando el flujo ya convergía y solo había SED de relleno: tomarlo enseñaba una corrección que nunca se hizo."""
    d = correccion.as_dict() if hasattr(correccion, 'as_dict') else dict(correccion or {})
    if not d or d.get('convergio') is None or (d.get('convergio') and not d.get('sed')):
        return []
    # ``as_dict`` no lleva la regla; el objeto sí (``relleno`` de la 057 o ``por_igual`` de la 080:RF-45).
    regla = getattr(correccion, 'regla', None) or ('por_igual' if any('por igual' in str(x) for x in d.get('lineas') or [])
                                                   else 'relleno')
    return [Demostracion(
        'oraculo', str(alimentador),
        {'motivo': 'el flujo del oráculo no converge con la demanda de la fuente'},  # 057:RF-1
        {'accion': 'demanda', 'regla': regla, 'factor': d.get('factor'), 'sed': d.get('sed'),
         'delta_kw': d.get('delta_kw'), 'delta_kvar': d.get('delta_kvar')},
        d.get('convergio'), ORIGENES['oraculo'], {'motivo_oraculo': d.get('motivo') or ''})]


def desde_informes_de_reglas(informes: Iterable[Mapping[str, Any]]) -> list[Demostracion]:
    """Las del oráculo de un lote: cada informe de ``aplicar_reglas`` con su ``demanda_corregida``."""
    salida: list[Demostracion] = []
    for i in informes:
        if i.get('demanda_corregida'):
            salida += desde_oraculo(str(i.get('feeder') or i.get('alimentador') or ''), i['demanda_corregida'])
    return salida


def desde_digsilent(alimentador: str, informe: Mapping[str, Any]) -> list[Demostracion]:
    """078:RF-7, 015:RF-38: en los intentos del flujo que leyó DIgSILENT, cada intento que no converge seguido del que
    hizo el conversor después (otra pasada del bucle o la demanda reducida), con lo que devolvió ese intento.

    Se lee con ``estado_flujo``, la única lectura del flujo (078:RF-1); nada se interpreta aquí del informe crudo."""
    from .powerfactory_metadata import estado_flujo

    pasos = [p for p in estado_flujo(dict(informe)).get('historial') or [] if isinstance(p, Mapping)]
    salida: list[Demostracion] = []
    for previo, siguiente in pairwise(pasos):
        if previo.get('converge') is not False:
            continue
        # ``_historial_flujo`` encadena el bucle con el ajuste de cargas, y el primer intento del ajuste es la demanda al
        # 100 %: repetir el flujo sin cambiar nada no es una corrección del conversor.
        factor = siguiente.get('factor')
        if factor is not None and float(factor) >= 1.0:
            continue
        despues = siguiente.get('converge')
        correccion = {k: siguiente[k] for k in ('accion', 'factor', 'paso') if siguiente.get(k) is not None}
        salida.append(Demostracion(
            'digsilent', str(alimentador), {k: previo[k] for k in previo if k != 'converge'} | {'converge': False},
            correccion, despues if isinstance(despues, bool) else None, ORIGENES['digsilent']))
    return salida


def demostraciones(*, resultado_calibracion: Mapping[str, Any] | None = None,
                   informes_de_reglas: Iterable[Mapping[str, Any]] = (),
                   informes_digsilent: Mapping[str, Mapping[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Todas las demostraciones de una corrida, como episodios, en un orden fijo (origen, alimentador y el de cada
    fuente): con la misma corrida, la misma lista."""
    ds: list[Demostracion] = []
    ds += desde_informes_de_reglas(informes_de_reglas)
    if resultado_calibracion:
        ds += desde_transformadores(resultado_calibracion)
    for feeder, inf in sorted((informes_digsilent or {}).items()):
        ds += desde_digsilent(feeder, inf)
    orden = list(ORIGENES)
    indice = {id(d): k for k, d in enumerate(ds)}
    ds.sort(key=lambda d: (orden.index(d.origen), d.alimentador, indice[id(d)]))
    return [d.como_episodio() for d in ds]


# ------------------------------------------------------------------ la penalidad en la recompensa
def penalidad_no_convergencia(convergio: bool | None, presupuesto: float, factor: float) -> float:
    """Lo que cuesta un paso cuyo flujo no converge: ``factor`` presupuestos, en la unidad de la penalidad de la norma
    (074:RF-4). Sin dato (``None``) no se cobra: un evaluador que no dice si convergió no es un fallo del agente."""
    if factor < 0:
        raise ValueError('la penalidad de no convergencia no puede ser negativa')
    return float(factor) * float(presupuesto) if convergio is False else 0.0


class _Vigia:
    """Envuelve al evaluador del entorno para anotar si cada flujo que resolvió convergió (``convergio`` del motor
    abierto; el barrido del oráculo no lo dice). Quién lee qué tramo de ``vistos`` lo decide el entorno."""

    def __init__(self, evaluador: Any) -> None:
        self.evaluador = evaluador
        self.vistos: list[bool | None] = []

    def __getattr__(self, nombre: str) -> Any:
        if nombre == 'evaluador':      # aún sin crear (copia o pickle): sin esto, recursión infinita
            raise AttributeError(nombre)
        return getattr(self.evaluador, nombre)

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        r = self.evaluador.predecir(grafo)
        c = r.get('convergio')
        self.vistos.append(c if isinstance(c, bool) else None)
        return r


def _convergencia(vistos: list[bool | None]) -> bool | None:
    if any(c is False for c in vistos):
        return False
    return True if any(c is True for c in vistos) else None


class EntornoQueConverge(EntornoAgente):
    """El entorno de obras que sabe si el flujo de cada paso convergió, y lo cobra si se activa.

    ``penalidad_convergencia`` en presupuestos por paso que no converge; ``None`` (por defecto) la deja apagada y la
    recompensa es la del entorno de siempre, así una política ya entrenada se compara con la misma vara. Con o sin ella,
    ``convergio`` y el historial dicen si el flujo convergió, y :meth:`episodio` lo lleva a ``episodio_admitido``
    ('flujo_que_converge')."""

    def __init__(self, *args: Any, penalidad_convergencia: float | None = None, **kwargs: Any) -> None:
        if penalidad_convergencia is not None and penalidad_convergencia < 0:
            raise ValueError('la penalidad de no convergencia no puede ser negativa')
        self.penalidad_convergencia = penalidad_convergencia
        self.convergio: bool | None = None
        #: La convergencia de los flujos de la última medida que dio el estado (máxima y, si hay, valle).
        self._ultima_medida: list[bool | None] = []
        #: La de cada flujo por subred del paso, por la identidad del diccionario que devolvió.
        self._de_subred: dict[int, list[bool | None]] = {}
        super().__init__(*args, **kwargs)
        self.evaluador = _Vigia(self.evaluador)

    # Solo cuenta el flujo del estado con que acaba el paso. En un paso pasan por el evaluador flujos que no son ese: con
    # ``por_subred`` el de cada subred ANTES de su obra, el de la red con el banco que el valle manda quitar y el de la
    # red combinada antes de la medida entera del final. Juzgarlos todos cobraba como fallo la obra que justamente
    # corregía la no convergencia, lo contrario de lo que los agentes tienen que aprender.
    def _medir(self):
        vistos = getattr(self.evaluador, 'vistos', None)
        k = len(vistos) if vistos is not None else 0
        estado = super()._medir()
        self._ultima_medida = list(vistos[k:]) if vistos is not None else []
        return estado

    def _flujo_subred(self, agente: str) -> dict[str, Any]:
        vistos = self.evaluador.vistos
        k = len(vistos)
        salida = super()._flujo_subred(agente)
        self._de_subred[id(salida)] = list(vistos[k:])
        return salida

    def _combinar(self, antes, despues):
        estado = super()._combinar(antes, despues)
        # El estado combinado sale de los flujos de cada subred DESPUÉS de su obra; los de antes no cuentan.
        self._ultima_medida = [c for d in despues.values() for c in self._de_subred.get(id(d), [])]
        return estado

    def reset(self, seed: int | None = None, options: Mapping[str, Any] | None = None):
        self.evaluador.vistos.clear()
        self._ultima_medida = []
        salida = super().reset(seed=seed, options=options)
        self.evaluador.vistos.clear()
        self.convergio = _convergencia(self._ultima_medida)
        self.convergio_inicial = self.convergio
        return salida

    def step(self, actions: Mapping[str, int]):
        self.evaluador.vistos.clear()
        self._de_subred.clear()
        obs, recompensas, terminados, truncados, info = super().step(actions)
        self.evaluador.vistos.clear()
        self._de_subred.clear()
        self.convergio = _convergencia(self._ultima_medida)
        paso = self.historial[-1]
        paso['convergio'] = self.convergio
        if self.penalidad_convergencia is not None:
            pen = penalidad_no_convergencia(self.convergio, self.presupuesto, self.penalidad_convergencia)
            # ``componentes`` es el mismo diccionario en el historial y en el ``info`` de cada agente.
            paso['componentes']['convergencia'] = -pen
            paso['recompensa'] -= pen
            recompensas = {a: r - pen for a, r in recompensas.items()}
        return obs, recompensas, terminados, truncados, info

    def episodio(self) -> dict[str, Any]:
        """El episodio para el filtro de las reglas: si el flujo final convergió y si quedó en norma."""
        ep = {'convergio': self.convergio, 'convergio_inicial': getattr(self, 'convergio_inicial', None),
              'en_norma': bool(self.estado.en_norma), 'pasos': self.pasos, 'reglas': reglas_conversor.huella()}
        ep['admitido'], ep['motivos'] = reglas_conversor.episodio_admitido(ep)
        return ep

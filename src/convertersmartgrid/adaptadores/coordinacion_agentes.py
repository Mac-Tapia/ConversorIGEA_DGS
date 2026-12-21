"""Los agentes de obras coordinados con los demás modelos, con las mismas versiones (spec 114, T16 a T19 y T22).

El usuario, el 2026-12-02: «MASAC y MAPPO deben coordinar y cooperar con el LLM, el PINN y otros modelos de
inteligencia artificial, así como con los modelos de pronóstico»; y el 2026-12-03: «deben estar coordinados y bien
sincronizados». El mapa de ese día encontró que cada pieza leía su versión por su lado:

- el modo sombra abría la política de su carpeta (``_agente_masac/modelo``) sin huella y sin pasar por la 043;
- medía cada paso con el motor abierto aunque hubiera un PINN publicado en el conjunto de la 050;
- no veía la proyección aceptada de la 031, la que usa la escalera para sus años, ni el crecimiento de los fijos (105);
- la proyección vigente anota el ganador de pronóstico con que se emitió, y nadie lo comparaba con el que publica hoy
  el ciclo común;
- las obras de la escalera, medidas en DIgSILENT, no quedaban como episodio para que aprendan los agentes;
- el asistente no sabía nada del agente.

Aquí vive lo que los une: un contrato de versiones (114:RF-53, RF-54), el pronóstico y el crecimiento en el entorno
(RF-47), el oráculo con su puerta o el flujo físico (RF-48), el episodio de cada alimentador con su procedencia
(RF-45), el orden de la escalera según la política y su puerta (RF-46), la explicación y las órdenes del operador
(RF-49) y el director que los pone en su orden (RF-50). Nada de aquí abre DIgSILENT ni escribe en una red del operador.
"""
from __future__ import annotations

import json
import math
import threading
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from ..dominio.contratos_aprendizaje import HEX_SHA256, CicloBloqueado, crear_observacion_id, huella
from ..dominio import reglas_conversor
from ..dominio.util import publicar_duradero
from .digital_twin.oraculo import escalar_nodo, muestra
from .masac_entorno import MotorAbierto, ParametrosAgente, dimensiones_de, jerarquia
from .madrl_politica import NOMBRE_METODO
from .mappo_sombra import es_mappo, proponer_mappo_en_sombra
from .masac_sombra import RegistroExperiencia, SombraError, describir, proponer_en_sombra


class CoordinacionError(ValueError):
    """Un contrato de versiones, un episodio o una orden que no se puede aceptar tal como viene."""


# ------------------------------------------------------------------ contrato de versiones (114:RF-53, RF-54)
#: Las familias que aportan a una propuesta de los agentes, en el orden en que el director las llama (RF-50).
FAMILIAS = ('pronostico', 'crecimiento_fijos', 'oraculo', 'politica', 'regla', 'asistente', 'digsilent')
#: Las que tienen su propia puerta antes de que una propuesta conjunta se publique (050:RF-7).
CON_PUERTA = ('pronostico', 'oraculo', 'politica')


@dataclass(frozen=True)
class Aporte:
    """Una versión que alimenta a los agentes: qué es, cuál, su huella y de dónde se leyó."""

    familia: str
    version: str
    huella: str
    origen: str

    def __post_init__(self) -> None:
        if self.familia not in FAMILIAS:
            raise CoordinacionError(f'familia desconocida: {self.familia!r}')
        if not str(self.version).strip():
            raise CoordinacionError(f'{self.familia}: sin versión')
        if not HEX_SHA256.fullmatch(str(self.huella)):
            raise CoordinacionError(f'{self.familia}: la huella no es un SHA-256')
        if not str(self.origen).strip():
            raise CoordinacionError(f'{self.familia}: sin decir de dónde se leyó')

    def como_dict(self) -> dict[str, str]:
        return {'version': self.version, 'huella': self.huella, 'origen': self.origen}


def aporte_de(familia: str, version: str, contenido: Any, origen: str) -> Aporte:
    """Un aporte cuya huella es la de su contenido, o el propio SHA-256 si ya lo es (un candidato de la 043)."""
    h = contenido if isinstance(contenido, str) and HEX_SHA256.fullmatch(contenido) else huella(contenido)
    return Aporte(familia, str(version), h, origen)


@dataclass(frozen=True)
class ContratoVersiones:
    """Las versiones con que se hizo una propuesta, un episodio o un examen: una por familia (114:RF-53)."""

    aportes: tuple[Aporte, ...]

    def __post_init__(self) -> None:
        vistas = [a.familia for a in self.aportes]
        repetidas = sorted({f for f in vistas if vistas.count(f) > 1})
        if repetidas:
            raise CoordinacionError(f'familias repetidas en un mismo contrato: {", ".join(repetidas)}')

    def de(self, familia: str) -> Aporte | None:
        return next((a for a in self.aportes if a.familia == familia), None)

    def como_dict(self) -> dict[str, Any]:
        aportes = {a.familia: a.como_dict() for a in sorted(self.aportes, key=lambda a: FAMILIAS.index(a.familia))}
        return {'huella': huella(aportes), 'aportes': aportes}

    @classmethod
    def desde(cls, datos: Mapping[str, Any] | ContratoVersiones | None) -> ContratoVersiones:
        if isinstance(datos, ContratoVersiones):
            return datos
        aportes = (datos or {}).get('aportes') or {}
        return cls(tuple(Aporte(f, a['version'], a['huella'], a['origen']) for f, a in aportes.items()))


def conflictos(contratos: Iterable[ContratoVersiones | Mapping[str, Any]]) -> list[str]:
    """114:RF-54: las familias que, dentro de una misma propuesta, llegan con más de una versión."""
    vistas: dict[str, set[tuple[str, str]]] = {}
    for c in contratos:
        for a in ContratoVersiones.desde(c).aportes:
            vistas.setdefault(a.familia, set()).add((a.version, a.huella))
    return [f'{f}: {len(v)} versiones distintas en la misma propuesta ('
            + ', '.join(f'{ver} [{h[:12]}]' for ver, h in sorted(v)) + ')'
            for f, v in sorted(vistas.items(), key=lambda x: FAMILIAS.index(x[0])) if len(v) > 1]


def huella_de_carpeta(carpeta: Path | str) -> str:
    """La huella de una política guardada: la de cada fichero, por nombre (el manifiesto y sus pesos)."""
    import hashlib

    carpeta = Path(carpeta)
    partes = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(carpeta.iterdir()) if f.is_file()}
    if not partes:
        raise CoordinacionError(f'{carpeta}: no hay ninguna política guardada')
    return huella(partes)


def aporte_de_politica(carpeta: Path | str) -> Aporte:
    """114:RF-53: la política en uso del modo sombra, con la huella de sus ficheros y su origen del manifiesto."""
    carpeta = Path(carpeta)
    manifiesto = json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))
    # 114:RF-55: la MAPPO-GAT dice su método y su observación; la MASAC, su origen o su implementación.
    version = str(manifiesto.get('origen') or (f"{manifiesto['metodo']} ({manifiesto.get('observacion')})"
                                               if manifiesto.get('metodo') else '')
                  or manifiesto.get('implementacion') or 'masac')
    return Aporte('politica', version, huella_de_carpeta(carpeta), f'carpeta del modo sombra ({carpeta.name})')


#: La regla con que se compara en sombra y la que explica: no son modelos entrenados, pero también tienen versión.
#: 114:RF-113: la versión de la regla es la huella del registro común (``dominio/reglas_conversor``): antes era un texto
#: fijo que no cambiaba al cambiar una regla del conversor, y una política entrenada con otras reglas pasaba por buena.
APORTE_REGLA = aporte_de('regla', f'escalera de la 074 y reglas del conversor {reglas_conversor.huella()}',
                         {'escalera': 'madrl_obras.control_escalera', 'reglas': reglas_conversor.resumen()},
                         'código del conversor (114:RF-113)')
APORTE_ASISTENTE = aporte_de('asistente', 'explicación por plantilla', 'coordinacion_agentes.explicar_propuesta',
                             'código del conversor; el LLM solo la redacta, no decide (050:RF-3)')
APORTE_MOTOR_ABIERTO = aporte_de('oraculo', 'motor abierto (083)', 'motor_abierto', 'flujo físico, sin modelo entrenado')


# ------------------------------------------------------------------ pronóstico y crecimiento (114:RF-47)
@dataclass(frozen=True)
class DemandaAlimentador:
    """La demanda de cada año 1 a ``periodo`` frente a la del año 0, con su intervalo, y el crecimiento de sus fijos."""

    factores: tuple[float, ...]
    bajos: tuple[float, ...]
    altos: tuple[float, ...]
    crecimiento_fijos: float | None = None
    #: Si viene de la proyección aceptada; si no, de la tasa de los fijos.
    proyectada: bool = True


@dataclass(frozen=True)
class ContextoDemanda:
    """Lo que el pronóstico y el crecimiento de los fijos dan a cada alimentador, con sus versiones (114:RF-47).

    ``vector`` es el tramo que se añade a la observación de su agente: si tiene pronóstico, el año sorteado, el factor
    aplicado, los factores de cada año con su intervalo y el crecimiento anual de sus fijos.
    """

    periodo: int
    por_alimentador: Mapping[str, DemandaAlimentador]
    aportes: tuple[Aporte, ...] = ()
    avisos: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.periodo < 1:
            raise CoordinacionError('el periodo del pronóstico tiene que ser de un año o más')
        for codigo, d in self.por_alimentador.items():
            if not len(d.factores) == len(d.bajos) == len(d.altos) == self.periodo:
                raise CoordinacionError(f'{codigo}: el pronóstico no trae los {self.periodo} años del periodo')

    @property
    def tam(self) -> int:
        return 3 * self.periodo + 5

    def vector(self, codigo: str, anio: int = 0, factor: float = 1.0) -> list[float]:
        d = self.por_alimentador.get(codigo)
        cabeza = [float(d is not None and d.proyectada), anio / self.periodo, float(factor)]
        if d is None:
            return cabeza + [1.0] * (3 * self.periodo) + [0.0, 0.0]
        crece = d.crecimiento_fijos
        return (cabeza + list(d.factores) + list(d.bajos) + list(d.altos)
                + [0.0 if crece is None else float(crece), float(crece is not None)])

    def factor(self, codigo: str, anio: int, rng: np.random.Generator | None = None) -> float:
        """El factor de la demanda del año ``anio``; con ``rng``, sorteado dentro de su intervalo (triangular)."""
        d = self.por_alimentador.get(codigo)
        if d is None or anio <= 0:
            return 1.0
        k = min(anio, self.periodo) - 1
        medio, bajo, alto = d.factores[k], min(d.bajos[k], d.factores[k]), max(d.altos[k], d.factores[k])
        if rng is None or not alto > bajo:
            return medio
        return float(rng.triangular(bajo, medio, alto))


def _por_anio(filas: Iterable[Mapping[str, Any]], alimentador: str, clave: str) -> dict[int, float]:
    valores: dict[int, float] = {}
    for f in filas:
        if f.get('alimentador') == alimentador and f.get(clave) is not None:
            valores[int(f['anio'])] = valores.get(int(f['anio']), 0.0) + float(f[clave])
    return valores


def crecimiento_de_evolucion(datos: Mapping[str, Any] | None) -> dict[str, float]:
    """105 → 114:RF-47: la tasa anual de los fijos de cada alimentador, de la tendencia mensual de su máxima.

    Se toma la de la máxima coincidente de sus fijos (la del instante común, 105) y, si no la hay, la de su máxima; la
    tendencia es en % de la media por mes, así que el año son doce meses. Un alimentador sin tendencia no se inventa.
    """
    salida: dict[str, float] = {}
    for t in (datos or {}).get('totales') or []:
        tendencia = (t.get('resumen') or {}).get('tendencia') or {}
        mensual = tendencia.get('p_max_coincidente')
        mensual = tendencia.get('p_max') if mensual is None else mensual
        if mensual is not None and math.isfinite(float(mensual)):
            salida[str(t['alimentador'])] = 12.0 * float(mensual) / 100.0
    return salida


def demanda_de_proyeccion(datos: Mapping[str, Any] | None, periodo: int, *,
                          crecimiento: Mapping[str, float] | None = None,
                          aportes: Sequence[Aporte] = (), avisos: Sequence[str] = ()) -> ContextoDemanda:
    """114:RF-47: los factores por año de la proyección aceptada (031) con su intervalo P05–P95, y los fijos (105).

    El año 0 es el primer año emitido de cada alimentador, como en la escalera (042:RF-133). Un alimentador al que le
    falta algún año del periodo no recibe pronóstico y se dice; si tiene crecimiento de sus fijos, sus años salen de esa
    tasa, marcados como no proyectados.
    """
    filas = [*((datos or {}).get('filas_corto_plazo') or ()), *((datos or {}).get('filas') or ())]
    crecimiento = dict(crecimiento or {})
    por: dict[str, DemandaAlimentador] = {}
    faltan: list[str] = []
    for alimentador in sorted({str(f['alimentador']) for f in filas}):
        p = _por_anio(filas, alimentador, 'p_kw')
        base = min(p)
        anios = [base + k for k in range(1, periodo + 1)]
        if p[base] <= 0 or any(a not in p for a in anios):
            faltan.append(alimentador)
            continue
        q05, q95 = _por_anio(filas, alimentador, 'p_q05_kw'), _por_anio(filas, alimentador, 'p_q95_kw')
        factores = tuple(p[a] / p[base] for a in anios)
        por[alimentador] = DemandaAlimentador(
            factores, tuple(q05.get(a, p[a]) / p[base] for a in anios), tuple(q95.get(a, p[a]) / p[base] for a in anios),
            crecimiento.get(alimentador))
    for alimentador, tasa in sorted(crecimiento.items()):
        if alimentador not in por:
            factores = tuple((1.0 + tasa) ** k for k in range(1, periodo + 1))
            por[alimentador] = DemandaAlimentador(factores, factores, factores, tasa, proyectada=False)
    mas = [f'sin todos los años del periodo en la proyección aceptada: {", ".join(faltan)}'] if faltan else []
    return ContextoDemanda(periodo, por, tuple(aportes), tuple(avisos) + tuple(mas))


def contexto_de_demanda(carpeta_proyeccion: Path | str | None, proyecto: str, periodo: int, *,
                        evolucion: Mapping[str, Any] | None = None,
                        ganador_publicado: Callable[[], Mapping[str, Any]] | None = None) -> ContextoDemanda | None:
    """La proyección vigente del proyecto (031) y la evolución de sus fijos (105), con sus versiones (114:RF-47, RF-53).

    Es la misma proyección que usa la escalera para sus años (``alcance_anual``), leída con su huella. 114:RF-54: si se
    emitió con un ganador de pronóstico del ciclo común distinto del que se publica hoy, se dice. Sin proyección ni
    evolución, ``None``: el agente ve solo la red.
    """
    from .proyeccion_anual import ganador_del_ciclo, proyeccion_aceptada

    aportes: list[Aporte] = []
    avisos: list[str] = []
    datos = proyeccion_aceptada(carpeta_proyeccion, proyecto)
    if datos is not None:
        referencia = json.loads((Path(carpeta_proyeccion) / 'vigente.json').read_text(encoding='utf-8'))
        aportes.append(Aporte('pronostico', str(datos.get('modelo') or 'proyección anual'), referencia['sha256'],
                              'proyección aceptada del proyecto (031)'))
        emitida = ((datos.get('evaluacion_leida') or {}).get('ciclo_comun') or {})
        hoy = (ganador_publicado or ganador_del_ciclo)()
        if emitida.get('usado') and hoy.get('usado') and emitida.get('candidate_id') != hoy.get('candidate_id'):
            avisos.append(f"la proyección vigente se emitió con el ganador {str(emitida.get('candidate_id'))[:12]} del ciclo "
                          f"común y hoy se publica {str(hoy.get('candidate_id'))[:12]}: hay que volver a proyectar")
        elif emitida.get('usado') and not hoy.get('usado'):
            avisos.append('la proyección vigente se emitió con un ganador del ciclo común que hoy ya no está publicado')
    crecimiento = crecimiento_de_evolucion(evolucion)
    if crecimiento:
        aportes.append(aporte_de('crecimiento_fijos', f"evolución {evolucion.get('desde')} a {evolucion.get('hasta')}",
                                 {a: round(t, 9) for a, t in sorted(crecimiento.items())},
                                 'evolución de los clientes fijos del espacio (105)'))
    if datos is None and not crecimiento:
        return None
    return demanda_de_proyeccion(datos, periodo, crecimiento=crecimiento, aportes=aportes, avisos=avisos)


def _zonas_por_codigo(grafo: Mapping[str, Any]) -> dict[str, frozenset[str]]:
    return {ag.codigo: ag.nodos for ag in jerarquia(grafo).values() if ag.nivel == 'alimentador'}


def grafo_del_anio(grafo: Mapping[str, Any], contexto: ContextoDemanda, anio: int, *,
                   rng: np.random.Generator | None = None, zonas: Mapping[str, frozenset[str]] | None = None) -> dict:
    """La red con la demanda del año ``anio`` del pronóstico en cada alimentador (114:RF-47).

    Es lo que ve MAPPO-GAT (074): sus rasgos P y Q por barra ya son la demanda de ese año. La central y el banco no
    escalan (``escalar_nodo``). La red de entrada no cambia.
    """
    import copy

    salida = copy.deepcopy(dict(grafo))
    zonas = zonas if zonas is not None else _zonas_por_codigo(grafo)
    nodos = salida.get('nodos') or {}
    aplicados: dict[str, float] = {}
    for codigo, zona in zonas.items():
        f = contexto.factor(codigo, anio, rng)
        aplicados[codigo] = f
        if f != 1.0:
            for n in zona:
                if n in nodos:
                    nodos[n] = escalar_nodo(nodos[n], f)
    salida['escenario_demanda'] = {'anio': int(anio), 'factores': aplicados}
    return salida


def escenario_de_demanda(contexto: ContextoDemanda, grafo: Mapping[str, Any]
                         ) -> Callable[[dict[str, Any], np.random.Generator], dict[str, Any]]:
    """114:RF-47: el escenario de cada episodio: un año del periodo y un factor de su intervalo por alimentador.

    Sustituye, para las redes con demanda medida, los crecimientos sorteados sin patrón de RF-5.
    """
    zonas = _zonas_por_codigo(grafo)

    def escenario(g: dict[str, Any], rng: np.random.Generator) -> dict[str, Any]:
        return grafo_del_anio(g, contexto, int(rng.integers(0, contexto.periodo + 1)), rng=rng, zonas=zonas)

    return escenario


# ------------------------------------------------------------------ oráculo con su puerta (114:RF-48)
@dataclass
class OraculoConRespaldo:
    """El PINN aprobado para esta red mide cada paso; si en un paso queda fuera de su dominio, el flujo físico.

    Cuenta cuántos pasos midió cada uno: lo que el oráculo da por bueno lo confirma DIgSILENT antes de aplicarse.
    """

    pinn: Any
    respaldo: Any = field(default_factory=MotorAbierto)
    usos: dict[str, int] = field(default_factory=lambda: {'pinn': 0, 'respaldo': 0})
    nombre: str = 'oraculo_pinn'

    def predecir(self, grafo: Mapping[str, Any]) -> dict[str, Any]:
        # 113:RF-108: el PINN corre en CUDA en el proceso de la web, sin turno de GPU; si la GPU se queda sin memoria
        # (otro entrena o la suite la tiene), el paso lo mide el flujo físico y se dice por qué. Antes el error tumbaba
        # el trabajo entero del agente o de las obras.
        try:
            r = self.pinn.predecir(grafo)
        except (RuntimeError, MemoryError) as exc:
            self.usos['respaldo'] += 1
            fisico = self.respaldo.predecir(grafo)
            return {**fisico, 'motor': f"{fisico.get('motor') or 'flujo físico'} (respaldo del PINN: "
                                       f"{type(exc).__name__}: {str(exc)[:120]})"}
        if r.get('fuera_de_dominio') or r.get('respaldo_fisico'):
            self.usos['respaldo'] += 1
            fisico = self.respaldo.predecir(grafo)
            return {**fisico, 'motor': f"{fisico.get('motor') or 'flujo físico'} (respaldo del PINN)"}
        self.usos['pinn'] += 1
        return {**r, 'motor': f"pinn {getattr(self.pinn, 'version', '') or ''}".strip()}


def aporte_del_pinn(pinn: Any) -> Aporte:
    """La versión del PINN: su candidato del conjunto de la 050, o la promovida suelta (y se dice)."""
    candidato = getattr(pinn, 'candidate_id', None)
    if candidato:
        return aporte_de('oraculo', f'PINN {candidato[:12]}', candidato,
                         f"conjunto publicado {str(getattr(pinn, 'conjunto_id', ''))[:12]} (050)")
    version = str(getattr(pinn, 'version', '') or 'sin versión')
    return aporte_de('oraculo', f'PINN {version}', {'version': version, 'dominio': getattr(pinn, 'dominio', {})},
                     'puntero promovido del gemelo, fuera de un conjunto de la 050')


def elegir_evaluador(grafo: Mapping[str, Any], pinn: Any = None, *, sin_pinn: str = '') -> tuple[Any, Aporte, str]:
    """114:RF-48: el PINN si su puerta vale para esta red; si no, el flujo físico, y por qué."""
    if pinn is None:
        return MotorAbierto(), APORTE_MOTOR_ABIERTO, sin_pinn or 'no hay un PINN publicado'
    motivos = list(pinn.fuera_de_dominio(muestra(grafo)))
    if motivos:
        return (MotorAbierto(), APORTE_MOTOR_ABIERTO,
                'el PINN en uso no tiene su puerta para esta red: ' + '; '.join(motivos))
    return OraculoConRespaldo(pinn), aporte_del_pinn(pinn), ''


def pinn_en_uso(log: Callable[[str], None] = lambda _m: None,
                grafo: Mapping[str, Any] | None = None) -> tuple[Any, str]:
    """El PINN del conjunto publicado (o el promovido), o ``None`` con el motivo: nunca uno suelto sin su puerta.

    082:RF-108: con ``grafo``, el de su ranura: el por fases para una red desequilibrada, el equilibrado si no."""
    try:
        from .digital_twin.buffer import BuferEpisodios
        from .digital_twin.oraculo import cargar_para

        pinn = cargar_para(BuferEpisodios(), grafo)
    except Exception as exc:  # noqa: BLE001 - sin PINN que abrir (sin torch, sin GPU, conjunto ilegible) mide la física
        motivo = f'el PINN en uso no se abre ({exc})'
        log(f'Oráculo del agente: {motivo}; mide el motor abierto.')
        return None, motivo
    return pinn, '' if pinn is not None else 'no hay un PINN publicado'


def discrepancias(oraculo: Mapping[str, float], nativo: Mapping[str, float], *, tolerancia_pu: float) -> dict[str, Any]:
    """114:RF-48: dónde el oráculo y DIgSILENT no coinciden en tensión, para que vuelva al PINN como dato (050)."""
    comunes = sorted(set(oraculo) & set(nativo))
    if not comunes:
        raise CoordinacionError('el oráculo y DIgSILENT no tienen ninguna barra en común')
    errores = {n: abs(float(oraculo[n]) - float(nativo[n])) for n in comunes}
    fuera = sorted((n for n, e in errores.items() if e > tolerancia_pu), key=lambda n: -errores[n])
    return {'barras': len(comunes), 'max_pu': max(errores.values()), 'tolerancia_pu': tolerancia_pu,
            'fuera': [{'barra': n, 'oraculo': float(oraculo[n]), 'digsilent': float(nativo[n])} for n in fuera]}


# ------------------------------------------------------------------ episodios con procedencia (114:RF-45)
ESQUEMA_EPISODIO = 'convertersmartgrid-agent-episode-v1'
#: 114:RF-81: ``obras_pit``, las de la escalera del PIT por área y año, en el mismo almacén con su propio tipo.
#: 114:RF-110: ``demostracion_convergencia``, cómo corrigió el conversor un flujo que no convergía.
#: 114:RF-140: ``propuesta_agente``, la propuesta de un agente promovido que la escalera descartó, con su motivo.
TIPOS_EPISODIO = ('obras', 'correccion', 'discrepancia_oraculo', 'obras_pit', 'demostracion_convergencia',
                  'propuesta_agente')
#: Los tipos cuya misma medida no se repite aunque cambie la hora de la llamada.
_TIPOS_DE_MEDIDA = ('obras', 'obras_pit', 'demostracion_convergencia', 'propuesta_agente')
#: Lo que se guarda de cada variante medida por la escalera: su resultado de DIgSILENT y su costo.
CAMPOS_DE_VARIANTE = ('nombre', 'factible', 'maxima', 'fraccion', 'motivo', 'motivos', 'u_min_mt', 'carga_max_pct',
                      'perdidas_kw', 'valle', 'inversion', 'costo_anual', 'error', 'no_aplicada')


def _ahora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _segmento(texto: str) -> str:
    plano = unicodedata.normalize('NFKD', str(texto)).encode('ascii', 'ignore').decode()
    return re.sub(r'[^A-Za-z0-9_.-]+', '_', plano).strip('._') or '_'


def procedencia(*, contexto: Mapping[str, Any], fuente: Any, registro_id: str, instante: str, etiqueta: str,
                origen: str) -> dict[str, Any]:
    """050:RF-2: la identidad de la observación de un episodio, la misma que usa el ciclo común."""
    contexto_hash = huella(dict(contexto))
    fuente_hash = fuente if isinstance(fuente, str) and HEX_SHA256.fullmatch(fuente) else huella(fuente)
    try:
        ident = crear_observacion_id(contexto_hash, fuente_hash, registro_id, instante)
    except CicloBloqueado as exc:
        raise CoordinacionError(f'procedencia: {exc}') from exc
    return {'observacion_id': ident, 'contexto_hash': contexto_hash, 'fuente_hash': fuente_hash,
            'registro_id': registro_id, 'instante': instante, 'etiqueta': etiqueta, 'origen': origen}


class AlmacenEpisodios:
    """Los episodios de los agentes en JSONL, uno por fuente y distribuidora: nunca se mezclan (114:RF-45).

    Solo se añade. Un episodio con la misma observación ya guardada no se repite: la escalera se vuelve a llamar en el
    mismo trabajo (bisección, aplicar la elegida) y la misma medida no es una etiqueta nueva. Los grafos van aparte, por
    su huella, porque una red real pesa más que todo lo demás del episodio.
    """

    def __init__(self, carpeta: Path | str) -> None:
        self.carpeta = Path(carpeta)

    def _ruta(self, separacion: Mapping[str, str]) -> Path:
        fuente, empresa = str(separacion.get('fuente') or '').strip(), str(separacion.get('empresa') or '').strip()
        if not fuente or not empresa:
            raise CoordinacionError('un episodio sin su fuente y su distribuidora no se guarda: se mezclarían')
        return self.carpeta / _segmento(fuente) / f'{_segmento(empresa)}.jsonl'

    def guardar_grafo(self, grafo: Mapping[str, Any]) -> str:
        h = huella(dict(grafo))
        ruta = self.carpeta / 'grafos' / f'{h}.json'
        if not ruta.is_file():
            # 001:RF-5: la publicación atómica única; el JSON propio por los numpy de la red (``_a_json``).
            ruta.parent.mkdir(parents=True, exist_ok=True)
            publicar_duradero(ruta, json.dumps(grafo, ensure_ascii=False, sort_keys=True, default=_a_json))
        return h

    def guardar(self, episodio: Mapping[str, Any]) -> bool:
        """Añade el episodio si su observación no está ya; devuelve si lo añadió."""
        if episodio.get('schema') != ESQUEMA_EPISODIO or episodio.get('tipo') not in TIPOS_EPISODIO:
            raise CoordinacionError('no es un episodio de los agentes')
        ruta = self._ruta(episodio.get('separacion') or {})
        # 113:RF-109: comprobar y añadir de una vez; el carril de obras y una petición HTTP guardaban a la vez el mismo
        # episodio, o mezclaban sus líneas.
        with _CANDADO_EPISODIOS:
            if any(_misma_observacion(e, episodio) for e in _leer(ruta)):
                return False
            ruta.parent.mkdir(parents=True, exist_ok=True)
            with ruta.open('a', encoding='utf-8') as f:
                f.write(json.dumps(episodio, ensure_ascii=False, default=_a_json) + '\n')
        return True

    def episodios(self, *, tipo: str | None = None) -> list[dict[str, Any]]:
        salida = [e for ruta in sorted(self.carpeta.glob('*/*.jsonl')) for e in _leer(ruta)]
        return [e for e in salida if tipo is None or e.get('tipo') == tipo]


def _misma_observacion(guardado: Mapping[str, Any], nuevo: Mapping[str, Any]) -> bool:
    """Un episodio de obras es la misma medida si coinciden su contexto, su fuente y su registro, sea cual sea la hora
    de la llamada: el ``observacion_id`` lleva el instante y la escalera se vuelve a llamar en el mismo trabajo en otro
    segundo (2026-12-03: la prueba de la RF-45, más lenta dentro de la suite, guardaba la misma medida dos veces). Una
    corrección del operador es un hecho con su hora: la compara su ``observacion_id``."""
    a, b = guardado.get('procedencia') or {}, nuevo['procedencia']
    if nuevo.get('tipo') in _TIPOS_DE_MEDIDA and guardado.get('tipo') == nuevo.get('tipo'):
        return all(a.get(k) == b.get(k) for k in ('contexto_hash', 'fuente_hash', 'registro_id'))
    return a.get('observacion_id') == b['observacion_id']


_CANDADO_EPISODIOS = threading.Lock()


def _leer(ruta: Path) -> list[dict[str, Any]]:
    """Los episodios del fichero. 113:RF-109: una línea rota (un corte a mitad de escribir) se salta, como en
    ``almacen.leer``: antes una sola tumbaba el estado de los agentes con un 500."""
    if not ruta.is_file():
        return []
    return _filas_jsonl(ruta)


def _filas_jsonl(ruta: Path) -> list[dict[str, Any]]:
    """113:RF-109: las filas de un JSONL, sin las líneas rotas."""
    filas = []
    for x in ruta.read_text(encoding='utf-8').splitlines():
        if not x.strip():
            continue
        try:
            filas.append(json.loads(x))
        except ValueError:
            continue
    return filas


def _a_json(x: Any) -> Any:
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, np.generic):
        return x.item()
    if isinstance(x, (set, frozenset, tuple)):
        return list(x)
    raise TypeError(f'no se puede guardar {type(x).__name__}')


def separacion_de(contexto_nativo: Mapping[str, Any] | None, empresa: str | None) -> dict[str, str]:
    """De qué fuente y de qué distribuidora es una corrida: del contexto firmado de su acción nativa (018).

    Sin la empresa del perfil, la propia huella de la fuente separa: dos distribuidoras nunca comparten fuente.
    """
    fuente = dict((contexto_nativo or {}).get('source') or {})
    modo, huella_fuente = str(fuente.get('source_mode') or '').strip(), str(fuente.get('source_fingerprint') or '').strip()
    if not modo or not huella_fuente:
        raise CoordinacionError('la corrida no trae el contexto firmado de su fuente')
    return {'fuente': modo, 'empresa': str(empresa or '').strip() or f'fuente_{huella_fuente[:16]}',
            'huella_fuente': huella_fuente}


def episodio_de_obras(fila: Mapping[str, Any], *, proyecto: str, anio_casos: int | None, separacion: Mapping[str, str],
                      contexto_nativo: Mapping[str, Any], fase: str, ofrecidas: Sequence[Mapping[str, Any]] = (),
                      grafo_huella: str | None = None, sin_grafo: str = '',
                      demanda_calibrada: Mapping[str, Any] | None = None, demanda: ContextoDemanda | None = None,
                      correcciones: Sequence[Mapping[str, Any]] = (), contrato: ContratoVersiones | None = None,
                      instante: str | None = None, cuadre: Mapping[str, Any] | None = None,
                      modo: str = 'desde_cero', costo_medir: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """114:RF-45: el episodio de un alimentador al terminar su escalera, con o sin obra, y su procedencia (050:RF-2).

    Lleva el estado de su red (el grafo por su huella, la demanda calibrada y su pronóstico por año), las variantes que
    midió DIgSILENT con su resultado y su costo, la elegida con sus años, y las correcciones del operador. La etiqueta es
    la de DIgSILENT (``motor_nativo``): es la verificada con que aprenden MASAC y MAPPO-GAT.

    114:RF-127: lleva también lo que juzga ``reglas_conversor.episodio_admitido``: su caso («Con proyecto», el de la
    escalera), su diagnóstico frente a la norma (lo que midió DIgSILENT en esa escalera), el cuadre de su calibración
    (``cuadre``) y su modo de trabajo (``modo``). Hasta el 2026-12-07 no llevaba ninguno y el filtro de la 114:RF-110 no
    descartaba ningún episodio real: un alimentador que no cuadraba se empaquetaba para Colab igual.
    """
    alimentador = str(fila['alimentador'])
    if fase not in ('evaluacion', 'aplicacion'):
        raise CoordinacionError(f'fase desconocida: {fase!r}')
    try:
        reglas_conversor.obras_admitidas(modo)
    except ValueError as exc:
        raise CoordinacionError(str(exc)) from exc
    variantes = [{k: t.get(k) for k in CAMPOS_DE_VARIANTE if k in t} for t in fila.get('tabla') or []]
    if fila.get('ya_cumple'):
        resultado = 'ya_cumple'
    elif fila.get('elegida'):
        resultado = 'con_obra'
    elif variantes:
        resultado = 'ninguna_cumple'
    else:
        resultado = 'sin_variantes'
    elegida = next((a for a in fila.get('alternativas') or [] if a.get('nombre') == fila.get('elegida')), None)
    medida_elegida = next((t for t in fila.get('tabla') or [] if fila.get('elegida')
                           and t.get('nombre') == fila.get('elegida')), None)
    flujo = flujo_de_variante(medida_elegida) if medida_elegida is not None else None
    medidas = {'variantes': variantes, 'ofrecidas': [{'nombre': v['nombre'], 'costo_base': v.get('costo_base'),
                                                        'escalones': list(v.get('escalones') or ()),
                                                        'clases': sorted({str(o.get('clase')) for o in v.get('obras') or []}),
                                                        'barras': sorted({str(o['barra']) for o in v.get('obras') or []
                                                                          if o.get('barra')})}
                                                       for v in ofrecidas]}
    instante = instante or _ahora()
    registro_id = f"{proyecto}|{alimentador}|{anio_casos}|{fase}|{fila.get('huella_eleccion') or huella(variantes)}"
    contexto = {'proyecto': proyecto, 'anio_casos': anio_casos, 'fase': fase,
                'contexto_nativo': contexto_nativo.get('context_sha256')}
    pronostico = None
    if demanda is not None:
        d = demanda.por_alimentador.get(alimentador)
        pronostico = None if d is None else {'periodo': demanda.periodo, 'factores': list(d.factores),
                                             'bajos': list(d.bajos), 'altos': list(d.altos),
                                             'crecimiento_fijos': d.crecimiento_fijos, 'proyectada': d.proyectada}
    return {
        'schema': ESQUEMA_EPISODIO, 'tipo': 'obras', 'alimentador': alimentador, 'proyecto': proyecto,
        'anio_casos': anio_casos, 'fase': fase, 'separacion': dict(separacion),
        'procedencia': procedencia(contexto=contexto, fuente=separacion['huella_fuente'], registro_id=registro_id,
                                   instante=instante, etiqueta='motor_nativo', origen='simulado_nativo'),
        'estado': {'grafo': grafo_huella, **({'sin_grafo': sin_grafo} if grafo_huella is None else {}),
                   'demanda_calibrada': dict(demanda_calibrada or {}), 'pronostico': pronostico},
        'medidas': medidas, 'resultado': resultado,
        'elegida': None if not fila.get('elegida') else {
            'nombre': fila['elegida'], 'obras': list(fila.get('obras_elegida') or []),
            'costo_anual': (elegida or {}).get('costo_anual'), 'inversion': (elegida or {}).get('inversion'),
            'anios': (elegida or {}).get('anios'), 'escalones': (elegida or {}).get('escalones')},
        'correcciones': list(correcciones),
        'versiones': (contrato or ContratoVersiones((APORTE_REGLA,))).como_dict(),
        'caso': CASO_DE_LA_ESCALERA, 'diagnostico': diagnostico_de_escalera(fila, resultado),
        'cuadre': dict(cuadre) if cuadre else None, 'modo': modo,
        # 114:RF-110 ('flujo_que_converge'): sin esta señal la regla admitía todo episodio de obras y lo empaquetaba
        # para Colab, porque «sin señal se admite».
        **({'flujo': flujo} if flujo else {}),
        **({'costo_medir': dict(costo_medir)} if costo_medir else {}),                   # 114:RF-153
    }


#: 114:RF-127: el caso que mide la escalera de obras (042): siempre «Con proyecto».
CASO_DE_LA_ESCALERA = 'Con proyecto'


def diagnostico_de_escalera(fila: Mapping[str, Any], resultado: str) -> dict[str, Any] | None:
    """114:RF-127: el diagnóstico de «Con proyecto» (091:RF-40) que dejó la propia escalera al medir en DIgSILENT.

    Ya cumple: en norma con lo que tiene; con obra: en norma con la elegida; ninguna cumple: fuera de norma, con la más
    cercana. Sin variantes medidas no hay diagnóstico (``None``): DIgSILENT no dijo nada de ese alimentador y su episodio
    no entrena (114:RF-110)."""
    if resultado == 'ya_cumple':
        return {'estado': 'en norma', 'origen': 'escalera'}
    if resultado == 'con_obra':
        return {'estado': 'en norma con la obra', 'origen': 'escalera', 'obra': str(fila.get('elegida'))}
    if resultado == 'ninguna_cumple':
        return {'estado': 'fuera de norma', 'origen': 'escalera',
                **({'mas_cercana': str(fila['mas_cercana'])} if fila.get('mas_cercana') else {})}
    return None


def costo_de_medir(tabla: Sequence[Mapping[str, Any]], segundos: float | None, presupuesto_s: float | None) -> dict[str, Any]:
    """114:RF-153: lo que costó en DIgSILENT decidir un alimentador, para que el agente aprenda a medir poco.

    - ``flujos_digsilent``: las variantes que DIgSILENT calculó (087:RF-48: el oráculo filtra y DIgSILENT confirma);
    - ``medir_dos_veces``: las que ya estaban medidas en esa misma escalera (098:RF-32 las reutiliza);
    - ``tiempo_digsilent``: los segundos, y su fracción del presupuesto del perfil (118:RF-21).

    La penalidad va en presupuestos: cada flujo cuesta su tiempo medio y cada repetido, otra vez el suyo. Sin el tiempo o
    sin presupuesto en el perfil no hay penalidad (``None``): no se inventa un peso."""
    nombres = [str(t.get('nombre')) for t in tabla if not t.get('no_aplicada')]
    repetidas = len(nombres) - len(set(nombres))
    fraccion = float(segundos) / float(presupuesto_s) if segundos is not None and presupuesto_s else None
    return {'flujos_digsilent': len(nombres), 'medir_dos_veces': repetidas,
            'tiempo_digsilent': None if segundos is None else round(float(segundos), 1), 'fraccion_presupuesto': fraccion,
            'penalidad': None if fraccion is None else round(fraccion * (1.0 + (repetidas / len(nombres) if nombres else 0.0)), 6)}


def flujo_de_variante(medida: Mapping[str, Any]) -> dict[str, str] | None:
    """114:RF-110: si convergió el flujo de DIgSILENT con una variante medida por la escalera, en la forma de la 078.

    La fila de la tabla no guarda ``converge``, pero ``escalera_optima.cumple`` (042:RF-50) lo deja dicho: si no
    converge, devuelve solo el motivo «no converge»; los demás motivos y el «cumple» solo salen de un flujo que convergió.
    Una variante sin medida (error, no aplicada) no dice nada: ``None``."""
    from .powerfactory_metadata import FLUJO_CONVERGE, FLUJO_NO_CONVERGE

    motivos = [str(m) for m in medida.get('motivos') or []]
    if 'no converge' in motivos:
        return {'estado': FLUJO_NO_CONVERGE, 'fuente': 'escalera'}
    if medida.get('maxima') is True or motivos:
        return {'estado': FLUJO_CONVERGE, 'fuente': 'escalera'}
    return None


def episodio_de_obras_pit(eleccion: Mapping[str, Any], *, area: str, anio: int | None, separacion: Mapping[str, str],
                          origen: str = 'simulado_abierto', norma: Mapping[str, Any] | None = None,
                          vinculantes: Sequence[Mapping[str, Any]] = (), instante: str | None = None) -> dict[str, Any]:
    """114:RF-81: el episodio de la escalera del PIT de un área y un año (``adaptadores/pit/escalera.escalera_pit``), en
    el mismo almacén que los de distribución y con su propio tipo, para MAPPO-GAT y MASAC.

    ``origen``: ``simulado_abierto`` con el motor abierto, ``simulado_nativo`` confirmado en DIgSILENT, ``pit_aprobado``
    cuando es el antecedente de un PIT aprobado (sus obras vinculantes). Lleva las citas de la norma con que se midió.
    """
    variantes = [{k: t.get(k) for k in (*CAMPOS_DE_VARIANTE, 'escalones', 'valor_presente', 'modulos') if k in t}
                 for t in eleccion.get('tabla') or []]
    resultado = ('ya_cumple' if eleccion.get('ya_cumple') else 'con_obra' if eleccion.get('elegida')
                 else 'ninguna_cumple' if variantes else 'sin_variantes')
    instante = instante or _ahora()
    registro_id = f"pit|{area}|{anio}|{huella(variantes)}"
    contexto = {'area': area, 'anio': anio, 'entregable': 'pit'}
    return {
        'schema': ESQUEMA_EPISODIO, 'tipo': 'obras_pit', 'area': area, 'anio': anio, 'separacion': dict(separacion),
        'procedencia': procedencia(contexto=contexto, fuente=separacion['huella_fuente'], registro_id=registro_id,
                                   instante=instante, etiqueta='motor_nativo' if origen == 'simulado_nativo'
                                   else 'pit_aprobado' if origen == 'pit_aprobado' else 'motor_abierto',
                                   origen=origen),
        'medidas': {'variantes': variantes}, 'resultado': resultado,
        'elegida': eleccion.get('elegida'), 'vinculantes': [dict(v) for v in vinculantes],
        'norma': dict(norma or {}),
        'versiones': ContratoVersiones((APORTE_REGLA,)).como_dict(),
    }


def episodios_de_escalera(resultado: Mapping[str, Any], almacen: AlmacenEpisodios, *, proyecto: str,
                          contexto_nativo: Mapping[str, Any], empresa: str | None, fase: str,
                          ofrecidas: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
                          grafo_de: Callable[[str], Mapping[str, Any] | None] | None = None,
                          objetivos: Mapping[str, Mapping[str, Any]] | None = None,
                          demanda: ContextoDemanda | None = None,
                          correcciones_de: Callable[[str], Sequence[Mapping[str, Any]]] | None = None,
                          contrato: ContratoVersiones | None = None,
                          cuadres: Mapping[str, Mapping[str, Any]] | None = None,
                          modos: Mapping[str, str] | None = None,
                          segundos: Mapping[str, float] | None = None,
                          presupuesto_s: float | None = None) -> dict[str, Any]:
    """114:RF-45: un episodio por alimentador de la escalera, con obra o sin ella; lo que no se guarda se dice.

    114:RF-127: ``cuadres`` es el cuadre de la calibración de cada alimentador y ``modos`` su modo de trabajo (sin
    decirlo, desde cero: la escalera solo sube por los alimentadores que parten de cero, 042:RF-153)."""
    separacion = separacion_de(contexto_nativo, empresa)
    guardados, repetidos, avisos = [], [], []
    for fila in resultado.get('alimentadores') or []:
        f = str(fila.get('alimentador'))
        grafo_h, sin_grafo = None, ''
        try:
            grafo = grafo_de(f) if grafo_de else None
            if grafo:
                grafo_h = almacen.guardar_grafo(grafo)
            else:
                sin_grafo = 'el gemelo no tiene la red de este alimentador'
        except (OSError, ValueError, KeyError) as exc:
            sin_grafo = f'la red del gemelo no se lee ({exc})'
        ep = episodio_de_obras(fila, proyecto=proyecto, anio_casos=resultado.get('anio_casos'), separacion=separacion,
                               contexto_nativo=contexto_nativo, fase=fase, ofrecidas=(ofrecidas or {}).get(f) or (),
                               grafo_huella=grafo_h, sin_grafo=sin_grafo,
                               demanda_calibrada=(objetivos or {}).get(f), demanda=demanda,
                               correcciones=correcciones_de(f) if correcciones_de else (), contrato=contrato,
                               cuadre=(cuadres or {}).get(f), modo=(modos or {}).get(f, 'desde_cero'),
                               costo_medir=costo_de_medir(fila.get('tabla') or [], (segundos or {}).get(f),
                                                          presupuesto_s))
        (guardados if almacen.guardar(ep) else repetidos).append(f)
        if sin_grafo:
            avisos.append(f'{f}: episodio sin grafo: {sin_grafo}')
    return {'guardados': guardados, 'repetidos': repetidos, 'avisos': avisos, 'separacion': separacion}


def episodio_de_correccion(decision: Mapping[str, Any], accion: str, quien: str, *,
                           separacion: Mapping[str, str], instante: str | None = None) -> dict[str, Any]:
    """114:RF-49, RF-45: lo que el operador confirmó o deshizo de una propuesta, como episodio con su procedencia."""
    if accion not in ('confirmar', 'deshacer'):
        raise CoordinacionError(f'corrección desconocida: {accion!r}')
    instante = instante or _ahora()
    contexto = {k: decision.get(k) for k in ('espacio', 'proyecto', 'caso', 'propuesta')}
    return {'schema': ESQUEMA_EPISODIO, 'tipo': 'correccion', 'proyecto': decision.get('proyecto'),
            'separacion': dict(separacion), 'agente': decision.get('agente'), 'accion': dict(decision.get('accion') or {}),
            'correccion': accion, 'quien': quien, 'recompensa': decision.get('recompensa'),
            'procedencia': procedencia(contexto=contexto, fuente={'decision': decision.get('id')},
                                       registro_id=f"{decision.get('id')}|{accion}", instante=instante,
                                       etiqueta='operador', origen='observado'),
            'versiones': decision.get('versiones') or ContratoVersiones((APORTE_REGLA,)).como_dict()}


def episodio_de_demostracion(demostracion: Mapping[str, Any], *, proyecto: str, separacion: Mapping[str, str],
                             instante: str | None = None) -> dict[str, Any]:
    """114:RF-110, RF-45: una corrección del conversor ante un flujo que no converge
    (``correcciones_convergencia.Demostracion.como_episodio``), con su fuente y su procedencia, para el almacén.

    Hasta el 2026-12-09 las demostraciones se calculaban y no llegaban a ningún almacén: los agentes no veían cómo
    corrige el conversor un flujo que no converge. La misma corrección de la misma corrida no se repite.
    """
    if demostracion.get('tipo') != 'demostracion_convergencia':
        raise CoordinacionError('no es una demostración de convergencia')
    instante = instante or _ahora()
    contexto = {'proyecto': proyecto, 'alimentador': demostracion.get('alimentador'),
                'origen': demostracion.get('origen')}
    return {**dict(demostracion), 'schema': ESQUEMA_EPISODIO, 'proyecto': proyecto, 'separacion': dict(separacion),
            'procedencia': procedencia(contexto=contexto, fuente=str(separacion.get('huella_fuente') or contexto),
                                       registro_id=huella({k: demostracion.get(k) for k in ('antes', 'correccion',
                                                                                            'convergio')}),
                                       instante=instante, etiqueta='conversor', origen='simulado_nativo')}


def episodio_de_propuesta_descartada(descarte: Mapping[str, Any], *, proyecto: str, separacion: Mapping[str, str],
                                     instante: str | None = None) -> dict[str, Any]:
    """114:RF-140: la propuesta de un agente promovido que la escalera descartó, con quién la descartó (el oráculo o
    DIgSILENT), su motivo, sus obras y la familia y la versión del modelo, para que el reentreno aprenda de ella.

    La misma propuesta descartada por lo mismo en la misma corrida no se repite: la escalera se vuelve a llamar."""
    if descarte.get('quien') not in ('oraculo', 'digsilent'):
        raise CoordinacionError('una propuesta descartada dice quién la descartó: el oráculo o DIgSILENT')
    instante = instante or _ahora()
    procedencia_modelo = dict(descarte.get('procedencia') or {})
    contexto = {'proyecto': proyecto, 'alimentador': descarte.get('alimentador'), 'quien': descarte.get('quien'),
                **{k: procedencia_modelo.get(k) for k in ('familia', 'version')}}
    return {'schema': ESQUEMA_EPISODIO, 'tipo': 'propuesta_agente', 'proyecto': proyecto,
            'separacion': dict(separacion), 'alimentador': descarte.get('alimentador'),
            'variante': descarte.get('variante'), 'quien': descarte['quien'], 'motivo': descarte.get('motivo'),
            'obras': [dict(o) for o in descarte.get('obras') or []], 'modelo': procedencia_modelo,
            'procedencia': procedencia(contexto=contexto, fuente=str(separacion.get('huella_fuente') or contexto),
                                       registro_id=huella({k: descarte.get(k) for k in ('variante', 'motivo', 'obras')}),
                                       instante=instante,
                                       etiqueta='motor_nativo' if descarte['quien'] == 'digsilent' else 'oraculo',
                                       origen='simulado_nativo' if descarte['quien'] == 'digsilent'
                                       else 'simulado_oraculo')}


# ------------------------------------------------------------------ la política ordena la escalera (114:RF-46)
#: Qué clase de obra de la escalera es cada acción del agente.
CLASE_DE_ACCION = {'banco': 'condensador', 'terna': 'terna'}


def puntuar_por_propuesta(obras_del_agente: Iterable[str]) -> Callable[[Mapping[str, Any]], float]:
    """Cuánto se parece una variante de la escalera a lo que propone el agente (``alimentador:X:banco:N5``).

    La mitad, las clases de obra que comparten; la otra mitad, las barras de sus bancos que coinciden.
    """
    clases: set[str] = set()
    barras: set[str] = set()
    for obra in obras_del_agente:
        partes = str(obra).rsplit(':', 2)
        if len(partes) == 3 and partes[1] in CLASE_DE_ACCION:
            clases.add(CLASE_DE_ACCION[partes[1]])
            if partes[1] == 'banco':
                barras.add(partes[2])

    def puntuar(v: Mapping[str, Any]) -> float:
        suyas = {str(o.get('clase')) for o in v.get('obras') or []} or set(v.get('clases') or ())
        en_barras = {str(o['barra']) for o in v.get('obras') or [] if o.get('barra')} or set(v.get('barras') or ())
        parecido = len(suyas & clases) / len(suyas) if suyas else 0.0
        return 0.5 * parecido + (0.5 * len(en_barras & barras) / len(en_barras) if en_barras else 0.0)

    return puntuar


def orden_de_la_politica(variantes: Sequence[Mapping[str, Any]], puntuar: Callable[[Mapping[str, Any]], float]
                         ) -> list[Mapping[str, Any]]:
    """114:RF-46: primero las que la política da por solución; entre iguales, el orden de la escalera (042:RF-95)."""
    from ..aplicacion.escalera_optima import por_costo

    escalera = por_costo(variantes)
    return [v for _i, v in sorted(enumerate(escalera), key=lambda iv: (-puntuar(iv[1]), iv[0]))]


def _medir_en_orden(orden: Sequence[str], medidas: Mapping[str, Mapping[str, Any]], cuantas: int) -> tuple[list[str], bool]:
    """Las que mide DIgSILENT en ese orden hasta reunir ``cuantas`` que cumplen; ``False`` si falta una medida."""
    medidas_hechas, cumplen = [], 0
    for nombre in orden:
        if nombre not in medidas:
            return medidas_hechas, False
        medidas_hechas.append(nombre)
        cumplen += bool(medidas[nombre].get('factible'))
        if cumplen >= cuantas:
            break
    return medidas_hechas, True


def _la_elegida(medidas: Mapping[str, Mapping[str, Any]], nombres: Sequence[str]) -> str | None:
    """La más barata al año entre las que cumplen; sin costo, al final (la regla de la escalera, 042:RF-135)."""
    cumplen = [n for n in nombres if medidas[n].get('factible')]
    costo = {n: medidas[n].get('costo_anual') for n in cumplen}
    return min(cumplen, key=lambda n: (costo[n] is None, float(costo[n] or 0.0), nombres.index(n)), default=None)


def puerta_del_orden(variantes: Sequence[Mapping[str, Any]], medidas: Mapping[str, Mapping[str, Any]],
                     puntuar: Callable[[Mapping[str, Any]], float], *, cuantas: int = 3) -> dict[str, Any]:
    """114:RF-46: cuántas variantes de DIgSILENT se ahorran con el orden de la política, sin cambiar la obra elegida.

    La escalera sigue decidiendo: se simulan los dos órdenes sobre lo que midió DIgSILENT y la política solo pasa si
    elige la misma obra. Si su orden llega a una variante que la escalera no midió, no se puede saber y no pasa.
    """
    escalera = [str(v['nombre']) for v in orden_de_la_politica(variantes, lambda _v: 0.0)]
    politica = [str(v['nombre']) for v in orden_de_la_politica(variantes, puntuar)]
    por_escalera, completa_e = _medir_en_orden(escalera, medidas, cuantas)
    por_politica, completa_p = _medir_en_orden(politica, medidas, cuantas)
    elegida_e = _la_elegida(medidas, por_escalera)
    elegida_p = _la_elegida(medidas, por_politica) if completa_p else None
    misma = completa_p and elegida_p == elegida_e
    segundos = {n: float(medidas[n]['segundos']) for n in medidas if medidas[n].get('segundos') is not None}
    ahorro = len(por_escalera) - len(por_politica) if misma else 0
    return {'pasa': bool(misma and ahorro >= 0), 'misma_obra': misma, 'elegida': elegida_e,
            'elegida_politica': elegida_p, 'completa': completa_p and completa_e,
            'medidas_escalera': len(por_escalera), 'medidas_politica': len(por_politica), 'ahorro_variantes': ahorro,
            'ahorro_minutos': (sum(segundos.get(n, 0.0) for n in por_escalera)
                               - sum(segundos.get(n, 0.0) for n in por_politica)) / 60.0
            if misma and segundos else None,
            'orden_politica': politica}


def puerta_del_orden_en_episodios(episodios: Iterable[Mapping[str, Any]], puntuar_de: Callable[[str], Callable],
                                  *, cuantas: int = 3) -> dict[str, Any]:
    """114:RF-46: la puerta en los episodios de obras de unos alimentadores apartados: todos con la misma obra."""
    filas = []
    for e in episodios:
        if e.get('tipo') != 'obras' or not (e.get('medidas') or {}).get('ofrecidas'):
            continue
        medidas = {str(v['nombre']): v for v in e['medidas']['variantes']}
        r = puerta_del_orden(e['medidas']['ofrecidas'], medidas, puntuar_de(e['alimentador']), cuantas=cuantas)
        filas.append({'alimentador': e['alimentador'], **{k: r[k] for k in (
            'pasa', 'misma_obra', 'completa', 'medidas_escalera', 'medidas_politica', 'ahorro_variantes')}})
    pasa = bool(filas) and all(f['pasa'] for f in filas)
    return {'pasa': pasa, 'alimentadores': filas, 'ahorro_variantes': sum(f['ahorro_variantes'] for f in filas),
            'motivo': '' if pasa else ('sin episodios con sus variantes ofrecidas' if not filas else
                                       'la política cambia la obra o llega a variantes no medidas en: '
                                       + ', '.join(f['alimentador'] for f in filas if not f['pasa']))}


# ------------------------------------------------------------------ el asistente explica y traduce (114:RF-49)
def explicar_propuesta(propuesta: Mapping[str, Any], versiones: Mapping[str, Any] | ContratoVersiones | None = None
                       ) -> dict[str, Any]:
    """114:RF-49: lo que el agente propone y lo que la confirmó: crítico y alternativas, la regla, el oráculo y DIgSILENT.

    Es un texto armado con los datos de la propuesta; el LLM puede redactarlo, pero ni decide la obra ni sustituye la
    etiqueta física (050:RF-3): ``decide`` es siempre ``False``.
    """
    decisiones = list(propuesta.get('decisiones') or [])
    agente, regla = propuesta.get('agente') or {}, propuesta.get('regla') or {}
    partes = []
    if decisiones:
        partes.append('El agente propone ' + '; '.join(describir(d['accion']) for d in decisiones) + '.')
        partes += [d['explicacion'] for d in decisiones if d.get('explicacion')]
    else:
        partes.append('El agente no propone ninguna obra.')
    quien = {'agente': 'acierta el agente', 'regla': 'acierta la escalera', 'empate': 'empatan'}.get(
        str(propuesta.get('acierta')), 'sin comparar')

    def resumen(r: Mapping[str, Any]) -> str:
        costo = float(r.get('costo') or 0.0) + float(r.get('costo_maniobras') or 0.0)
        return f"{'en norma' if r.get('en_norma') else 'fuera de norma'}, costo {costo:.2f}"

    if regla:
        partes.append(f'Frente a la escalera {quien}: el agente queda {resumen(agente)} y la escalera {resumen(regla)}.')
    if agente.get('motor'):
        partes.append(f"Cada paso lo midió {agente['motor']}.")
    por_digsilent = [d for d in decisiones if d.get('confirmo') == 'digsilent']
    partes.append('DIgSILENT la confirmó.' if por_digsilent and len(por_digsilent) == len(decisiones) else
                  'DIgSILENT aún no la confirma: en sombra no se aplica nada.')
    contrato = None if versiones is None else ContratoVersiones.desde(versiones)
    if contrato is not None and contrato.aportes:
        partes.append('Versiones: ' + '; '.join(f'{a.familia} {a.version} [{a.huella[:12]}]' for a in contrato.aportes) + '.')
    return {'texto': ' '.join(partes), 'decide': False,
            'confirmo': {'regla': quien, 'oraculo': agente.get('motor'),
                         'digsilent': 'confirmada' if por_digsilent else 'pendiente'}}


_ID_DECISION = re.compile(r'\b([0-9a-f]{32})\b')
_ELEMENTO = re.compile(r'\b([A-Z]{1,5}[-_]?\d{1,5}[A-Z0-9_-]*)\b')


def _plano(texto: str) -> str:
    return unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode().casefold()


def tarea_del_agente(orden: str) -> dict[str, Any]:
    """114:RF-49: una orden del operador traducida a la tarea del agente, o ``None`` con el motivo.

    Solo traduce: confirmar o deshacer una decisión, explicar la última propuesta, proteger elementos que el agente no
    debe tocar o pedir una propuesta en sombra. No decide obras.
    """
    texto = str(orden or '').strip()
    plano = _plano(texto)
    ident = _ID_DECISION.search(plano)
    elementos = list(dict.fromkeys(_ELEMENTO.findall(texto)))
    if ident and re.search(r'\bconfirm', plano):
        return {'tarea': 'confirmar', 'id': ident.group(1)}
    if ident and re.search(r'\b(deshac|deshaz|rechaz|anul|descart)', plano):
        return {'tarea': 'deshacer', 'id': ident.group(1)}
    if re.search(r'\b(no (toques|pongas|uses|cambies|muevas)|deja(r)? (igual|como esta))\b', plano) and elementos:
        return {'tarea': 'proteger', 'elementos': elementos}
    if re.search(r'\b(explica|por que|porque)\b', plano) and re.search(r'\b(agente|propuesta|propone)', plano):
        return {'tarea': 'explicar'}
    if re.search(r'\b(propon|propuesta|sugier|que hari)', plano) and re.search(r'\b(agente|obras?|bancos?|sombra)', plano):
        return {'tarea': 'proponer', 'feeders': elementos,
                'caso': 'con_proyecto' if 'con proyecto' in plano else 'sin_proyecto'}
    return {'tarea': None, 'motivo': 'no es una orden para el agente de obras'}


# ------------------------------------------------------------------ el director (114:RF-50)
def publicable(contrato: ContratoVersiones, puertas: Mapping[str, bool] | None, *, conjunta: bool = False,
               evidencia_nativa: str | None = None, otros: Iterable[ContratoVersiones] = ()) -> dict[str, Any]:
    """050:RF-7, 114:RF-50, RF-54: una propuesta conjunta solo se publica con la puerta de cada modelo, la conjunta, la
    confirmación de DIgSILENT y todas sus piezas con la misma versión."""
    motivos = conflictos([contrato, *otros])
    for familia in CON_PUERTA:
        a = contrato.de(familia)
        # El motor abierto es física, no un modelo entrenado: no tiene puerta que pasar.
        if a is not None and a.huella != APORTE_MOTOR_ABIERTO.huella and (puertas or {}).get(familia) is not True:
            motivos.append(f'{familia}: {a.version} no tiene su puerta aprobada')
    if not conjunta:
        motivos.append('la evaluación conjunta no está aprobada')
    if not evidencia_nativa:
        motivos.append('DIgSILENT no la ha confirmado')
    return {'publicable': not motivos, 'motivos': motivos}


@dataclass
class Director:
    """114:RF-50: el pronóstico da la demanda, el oráculo la mide, el agente propone, DIgSILENT confirma y el asistente
    lo explica; cada aporte queda registrado con su versión y nada se publica sin todas las puertas.

    En sombra, DIgSILENT no se abre: su paso queda pendiente y la propuesta no se publica (RF-7, RF-8).
    """

    registro: RegistroExperiencia | None = None
    log: Callable[[str], None] = lambda _m: None

    def demanda_para(self, politica: Any, p: ParametrosAgente, demanda: ContextoDemanda | None
                     ) -> tuple[ContextoDemanda | None, str]:
        """El pronóstico, si la política se entrenó viéndolo; si no, sin él y se dice (aclaración de 114:RF-47)."""
        if demanda is None:
            return None, 'sin proyección aceptada ni evolución de los fijos: el agente ve solo la red'
        if es_mappo(politica):
            # Aclaración de 114:RF-47: MAPPO-GAT ve la demanda en las barras del grafo; en sombra, la de la red capturada.
            return None, f'{NOMBRE_METODO} ve la demanda en las barras de la red capturada, no por año del pronóstico'
        if politica.dims == dimensiones_de(p, demanda):
            return demanda, ''
        if politica.dims == dimensiones_de(p):
            return None, 'la política en uso se entrenó sin el pronóstico: propone sin verlo'
        raise SombraError(f'La política se entrenó con otros huecos de acción {politica.dims} que los de esta red: '
                          'use los mismos parámetros del entrenamiento.')

    def coordinar(self, grafo: Mapping[str, Any], p: ParametrosAgente, politica: Any, *,
                  demanda: ContextoDemanda | None = None, pinn: Any = None, sin_pinn: str = '',
                  aporte_politica: Aporte | None = None, puertas: Mapping[str, bool] | None = None,
                  contexto: Mapping[str, Any] | None = None, estructura: Any = None,
                  protegidos: Iterable[str] = (), modos: Mapping[str, str] | None = None) -> dict[str, Any]:
        """La propuesta en sombra coordinada (114:RF-50).

        ``protegidos`` (lo que puso el operador, 114:RF-112) y ``modos`` (el modo de trabajo de cada alimentador por su
        código, 114:RF-109) llegan a la política que proponga, MAPPO-GAT o MASAC, y a la regla con que se la compara
        (114:RF-128). Hasta el 2026-12-07 solo MASAC recibía los protegidos y nadie los modos: MAPPO-GAT podía proponer
        un banco en una barra que el operador había vetado y la escalera de referencia, también."""
        protegidos = tuple(str(x) for x in protegidos)
        pasos: list[dict[str, str]] = []
        usada, motivo_demanda = self.demanda_para(politica, p, demanda)
        aportes = list(usada.aportes) if usada is not None else []
        pasos.append({'paso': 'pronostico', 'quien': ', '.join(a.version for a in aportes) or 'ninguno',
                      'nota': '; '.join([motivo_demanda, *((demanda.avisos if demanda else ()))]).strip('; ')})
        evaluador, aporte_oraculo, motivo_oraculo = elegir_evaluador(grafo, pinn, sin_pinn=sin_pinn)
        aportes.append(aporte_oraculo)
        pasos.append({'paso': 'oraculo', 'quien': aporte_oraculo.version, 'nota': motivo_oraculo})
        aportes += [aporte_politica or aporte_de('politica', 'sin guardar', 'politica_en_memoria', 'memoria del trabajo'),
                    APORTE_REGLA, APORTE_ASISTENTE]
        contrato = ContratoVersiones(tuple(aportes))
        avisos = [a for a in (demanda.avisos if demanda else ()) if 'ganador' in a]
        for paso in pasos:
            if paso['nota']:
                self.log(f"Director · {paso['paso']}: {paso['nota']}.")
        contexto = {**dict(contexto or {}), 'versiones': contrato.como_dict()}
        if es_mappo(politica):
            # 114:RF-55: las obras las propone MAPPO-GAT; sus pasos los mide su entorno y el final, ``evaluador``.
            r = proponer_mappo_en_sombra(grafo, p, politica, registro=self.registro, evaluador=evaluador,
                                         puertas=puertas, contexto=contexto, protegidos=protegidos, modos=modos)
        else:
            r = proponer_en_sombra(grafo, p, politica, registro=self.registro, evaluador=evaluador, demanda=usada,
                                   puertas=puertas, estructura=estructura, protegidos=protegidos, contexto=contexto,
                                   modos=modos)
        pasos.append({'paso': 'agente', 'quien': contrato.de('politica').version,
                      'nota': f"{len(r['decisiones'])} decisiones"})
        pasos.append({'paso': 'digsilent', 'quien': 'DIgSILENT', 'nota': 'pendiente: en sombra no se abre'})
        explicacion = explicar_propuesta(r, contrato)
        pasos.append({'paso': 'asistente', 'quien': APORTE_ASISTENTE.version, 'nota': ''})
        pub = publicable(contrato, puertas)
        if avisos:
            pub = {'publicable': False, 'motivos': pub['motivos'] + avisos}
        if isinstance(evaluador, OraculoConRespaldo):
            pasos[1]['nota'] = f"PINN en {evaluador.usos['pinn']} pasos, flujo físico en {evaluador.usos['respaldo']}"
        return {**r, 'versiones': contrato.como_dict(), 'explicacion': explicacion, 'publicacion': pub, 'pasos': pasos}


# ------------------------------------------------------------------ los episodios de obras para Colab (113:RF-89)
def _corto(identidad: str) -> str:
    """El ``loc_name`` de una identidad de DIgSILENT (``Clase:ruta\\Nombre.Clase``)."""
    return identidad.rsplit('\\', 1)[-1].rsplit(':', 1)[-1].rsplit('.', 1)[0]


def identidades_en_grafo(grafo: Mapping[str, Any]) -> Callable[[str], str | None]:
    """Cómo se escribe en ``grafo`` un elemento que la web nombra por su ``loc_name``: su identidad exacta, o la única con
    ese nombre corto; ``None`` si no está o si el nombre es ambiguo. Lo usan el paquete de Colab (113:RF-23) y los
    protegidos del operador en la sombra (114:RF-128): con el nombre corto, la máscara no los habría reconocido."""
    ids = [str(n) for n in (grafo.get('nodos') or {})] + [str(r.get('id')) for r in grafo.get('ramas') or []
                                                           if isinstance(r, Mapping) and r.get('id')]
    exactos = set(ids)
    por_corto: dict[str, list[str]] = {}
    for i in ids:
        por_corto.setdefault(_corto(i), []).append(i)

    def identidad(elemento: str) -> str | None:
        elemento = str(elemento or '')
        if elemento in exactos:
            return elemento
        return por_corto[elemento][0] if len(por_corto.get(elemento) or ()) == 1 else None

    return identidad


def episodios_obras_para_colab(episodios: Iterable[Mapping[str, Any]], grafo: Mapping[str, Any], *,
                               proyecto: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """113:RF-89, 114:RF-56: los episodios de la escalera de ``proyecto`` que la política imita, listos para Colab.

    De cada episodio con obra medido por DIgSILENT sale solo lo que la imitación lee: su tipo, su resultado, su
    procedencia y la clase y el elemento de cada obra que el entorno modela, con el elemento escrito como la identidad
    de la barra o el tramo en ``grafo`` (exacta, o la única con ese nombre corto). Así, al empaquetar con el modo
    «grafo», la obra lleva el mismo seudónimo que su red (113:RF-23). Lo demás no sale: el proyecto, el alimentador, la
    distribuidora, el cliente y una obra cuyo elemento no está en la red. El 2026-12-05 el paquete de MAPPO-GAT no
    llevaba ningún episodio y la 114 T27 no se podía lanzar en Colab.
    """
    from .madrl_politica import elementos_de_obra

    identidad_de = identidades_en_grafo(grafo)
    salida, cuenta = [], {'episodios': 0, 'obras': 0, 'obras_fuera': 0, 'otros': 0}
    for ep in episodios:
        if (ep.get('tipo') != 'obras' or ep.get('proyecto') != proyecto or ep.get('resultado') != 'con_obra'
                or (ep.get('procedencia') or {}).get('etiqueta') != 'motor_nativo'):
            cuenta['otros'] += 1
            continue
        # 114:RF-110, 050:RF-68: lo que el conversor no da por bueno (no cuadra, sin diagnóstico, obra en una
        # recalibración) tampoco enseña a la política.
        if not reglas_conversor.episodio_admitido(ep)[0]:
            cuenta['descartados_por_reglas'] = cuenta.get('descartados_por_reglas', 0) + 1
            continue
        obras = []
        for o in ((ep.get('elegida') or {}).get('obras') or []):
            # 114:RF-148: el mismo mapa que la imitación (terna y sección por sus ``tramos``, regulador por su tramo).
            tipo, campo, elementos = elementos_de_obra(o)
            if tipo is None:
                cuenta['obras_sin_accion'] = cuenta.get('obras_sin_accion', 0) + 1
                continue
            identidades = [identidad_de(e) for e in elementos]
            if not identidades or None in identidades:
                cuenta['obras_fuera'] += 1
                continue
            obras.append({'clase': str(o.get('clase')),
                          campo: identidades if campo == 'tramos' else identidades[0]})
        if not obras:
            cuenta['otros'] += 1
            continue
        salida.append({'schema': ESQUEMA_EPISODIO, 'tipo': 'obras', 'resultado': 'con_obra',
                       'procedencia': {'etiqueta': 'motor_nativo'}, 'elegida': {'obras': obras}})
        cuenta['episodios'] += 1
        cuenta['obras'] += len(obras)
    return salida, cuenta

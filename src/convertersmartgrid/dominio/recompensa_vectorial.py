"""Spec 114 (RF-116, T50): la recompensa vectorial de los agentes de obras y transferencias, año a año del PIDE.

Hasta ahora el entorno de los agentes (``adaptadores/masac_entorno.py``) sumaba en un solo número el costo de los bancos,
de las maniobras y de las pérdidas con pesos fijos del modo sombra (``PESOS_SOMBRA``): un agente que aprendía con esos
pesos no sabía cuánto de su recompensa era inversión y cuánto pérdidas, y un costo que faltaba entraba como cero. Aquí
la recompensa de cada año tiene sus cuatro componentes por separado:

- **obras**: CAPEX y O&M, de UNA sola cadena de costos: la de la escalera (``escalera_optima.costos_de_alternativas``,
  libro CAPEX y lo que la sigue) o la de los módulos estándar del SICODI (``modulos_estandar.costear_obras``). Nunca las
  dos en la misma recompensa ni en el mismo frente de Pareto: son precios de bases distintas y compararlos daría por
  mejor a la alternativa que solo tuvo la suerte de costearse con la tabla más barata.
- **perdidas**: la energía perdida del año (MWh) por el precio de la energía que se pase.
- **ens**: la energía no suministrada del año (MWh) por su costo (el del racionamiento por su factor,
  ``pit.reserva.costo_ens_falla``, lo calcula quien llama).
- **violaciones**: cuántas violaciones de la norma quedan en el año (tensión, cargabilidad, N-1). No es dinero: entra al
  frente de Pareto como su propio objetivo y no se descuenta.

El valor presente usa la tasa que se le pasa: en el conversor sale de la biblioteca normativa, aspecto
``tasa_actualizacion`` de ``dominio.metodologia_entregables`` (clave ``pit.tasa_actualizacion``, DL 25844 art. 79, en
``config/normativa/dl_25844_lce.json``; ``vad.tasa_actualizacion`` remite a ella). El horizonte, por defecto 10 años
(``pit.horizonte_alternativas_anios``), con la convención de ``metodologia_entregables.factor_valor_presente``: la
inversión en su año de entrada y su O&M desde el año siguiente hasta el último del horizonte; así una obra del año 0
cuesta exactamente lo que cuesta en el PIT. Con ``modo_capex='anualidad'`` la inversión se reparte con la única fórmula
del FRC del conversor (``dominio.util.frc``) y solo cuentan las anualidades dentro del horizonte y de la vida útil.

Un costo que falta lanza :class:`CostoFaltante` con la lista de lo que falta: nunca se supone un cero ni un valor de
referencia (la IA decide; lo normado calcula). Tampoco se supone un flujo: un año del horizonte sin su operación
(pérdidas, ENS y violaciones) es un dato que falta, no un año sin pérdidas; si no, una alternativa a la que el oráculo
no le corrió los años siguientes saldría más barata y el agente aprendería a no correrlos. Cada obra lleva su moneda y
su cadena de costos, y una recompensa no suma monedas distintas (haría falta un tipo de cambio que nadie declaró,
072:RF-8) ni obras de las dos cadenas. Los costos de referencia o deducidos de la escalera («por confirmar», 042:RF-54)
solo entran si quien llama los admite de forma explícita, y entonces quedan listados en la recompensa y en la huella
del frente que se guarda con la política. Es dominio puro: no importa de aplicación ni de adaptadores.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from .metodologia_entregables import factor_valor_presente
from .util import frc

#: Los objetivos del vector, en el orden en que se guardan y se comparan. Todos se minimizan.
COMPONENTES = ('obras', 'perdidas', 'ens', 'violaciones')

#: Las dos cadenas de costos que admite la recompensa; una sola por recompensa y por frente.
FUENTES_DE_COSTOS = ('escalera', 'sicodi')

#: RF-116: el valor presente «a 10 años», el horizonte de las alternativas del PIT si quien llama no da otro.
HORIZONTE_POR_DEFECTO = 10

MODOS_CAPEX = ('inversion', 'anualidad')

#: La marca que ``escalera_optima.costos_de_alternativas`` pone en el origen de los costos de referencia o deducidos
#: (042:RF-54, 087:RF-37, 098:RF-35): sin libro CAPEX, la terna sale del km del cambio de nivel por 1,5.
MARCA_POR_CONFIRMAR = 'por confirmar'


class RecompensaError(ValueError):
    """Una entrada imposible (tasa, horizonte, años repetidos, cadenas de costos mezcladas)."""


class CostoFaltante(RecompensaError):
    """Falta un costo: dice cuál, y nunca se suple con un valor supuesto (114:RF-116)."""

    def __init__(self, faltan: Iterable[str]):
        self.faltan = tuple(faltan)
        super().__init__('falta el costo de: ' + '; '.join(self.faltan))


@dataclass(frozen=True)
class ObraCosteada:
    """Una obra con su año de entrada, su inversión y su O&M anual, en su moneda y de su cadena de costos.

    Las heredadas de años anteriores (RF-115) entran con su año de entrada: su O&M sigue contando en los años
    siguientes aunque la inversión ya se haya hecho. ``cadena`` es 'escalera' o 'sicodi'; ``origen`` es la cita libre
    del costo (libro CAPEX, resolución, «referencia, por confirmar»)."""
    nombre: str
    anio_entrada: int
    capex: float | None
    oym_anual: float | None
    moneda: str
    cadena: str
    origen: str = ''

    @property
    def por_confirmar(self) -> bool:
        return MARCA_POR_CONFIRMAR in (self.origen or '')

    def a_dict(self) -> dict[str, Any]:
        return {'nombre': self.nombre, 'anio_entrada': self.anio_entrada, 'capex': self.capex,
                'oym_anual': self.oym_anual, 'moneda': self.moneda, 'cadena': self.cadena, 'origen': self.origen}


@dataclass(frozen=True)
class OperacionAnual:
    """Lo que dejó el flujo (del oráculo o de DIgSILENT) en un año: pérdidas, ENS y violaciones que quedan."""
    anio: int
    perdidas_mwh: float = 0.0
    ens_mwh: float = 0.0
    violaciones: float = 0.0


@dataclass(frozen=True)
class Precios:
    """El precio de la energía perdida y el costo de la ENS, por MWh, en la misma moneda que las obras.

    ``None`` es «no se tiene»: solo es error si el año tiene energía que valorizar con ese precio."""
    moneda: str
    energia_perdidas_mwh: float | None = None
    ens_mwh: float | None = None


@dataclass(frozen=True)
class RecompensaAnual:
    anio: int
    capex: float
    oym: float
    perdidas: float
    ens: float
    violaciones: float

    def vector(self) -> dict[str, float]:
        return {'obras': self.capex + self.oym, 'perdidas': self.perdidas, 'ens': self.ens,
                'violaciones': self.violaciones}


@dataclass(frozen=True)
class Recompensa:
    """La recompensa de una alternativa: sus años, su vector en valor presente y con qué se calculó."""
    fuente_costos: str
    moneda: str
    tasa: float
    anio_base: int
    horizonte_anios: int
    modo_capex: str
    anuales: tuple[RecompensaAnual, ...]
    valor_presente: dict[str, float]
    fuera_del_horizonte: tuple[str, ...] = field(default=())
    obras: tuple[ObraCosteada, ...] = field(default=())
    costos_por_confirmar: tuple[str, ...] = field(default=())

    def a_dict(self) -> dict[str, Any]:
        return {'fuente_costos': self.fuente_costos, 'moneda': self.moneda, 'tasa': self.tasa,
                'anio_base': self.anio_base, 'horizonte_anios': self.horizonte_anios, 'modo_capex': self.modo_capex,
                'anuales': [{'anio': a.anio, 'capex': a.capex, 'oym': a.oym, 'perdidas': a.perdidas, 'ens': a.ens,
                             'violaciones': a.violaciones} for a in self.anuales],
                'valor_presente': dict(self.valor_presente),
                'fuera_del_horizonte': list(self.fuera_del_horizonte),
                'obras': [o.a_dict() for o in self.obras],
                'costos_por_confirmar': list(self.costos_por_confirmar)}


# ------------------------------------------------------------------ obras desde las dos cadenas de costos
def obra_de_la_escalera(nombre: str, alternativa: str, cantidad: float, costos: Mapping[str, Mapping[str, Any]],
                        anio_entrada: int, coym_pct: float | None, *, moneda: str,
                        admitir_por_confirmar: bool = False) -> ObraCosteada:
    """Una obra costeada con la salida de ``escalera_optima.costos_de_alternativas`` (costo unitario × cantidad) y el
    O&M como porcentaje de la inversión (``pit.coym_pct``, ``metodologia_entregables.coym_pct_de``). ``moneda`` es la
    de trabajo de la escalera (``Parametros.moneda``), a la que ``costos_de_alternativas`` ya pasó el libro.

    Sin libro CAPEX, ``costos_de_alternativas`` rellena con referencias o deducciones marcadas «por confirmar» (la
    terna, el km del cambio de nivel por 1,5): para la escalera es mejor que nada, pero el agente aprendería con un
    costo que nadie confirmó. Por eso aquí es un costo que falta, salvo que quien llama lo admita de forma explícita;
    entonces su origen viaja con la obra y la recompensa lo lista."""
    faltan = []
    c = costos.get(alternativa) or {}
    unitario = c.get('costo_unitario')
    origen = str(c.get('origen') or 'escalera')
    if not unitario:
        faltan.append(f'CAPEX de «{alternativa}» para la obra «{nombre}» (la cadena de la escalera no lo trae)')
    elif MARCA_POR_CONFIRMAR in origen and not admitir_por_confirmar:
        faltan.append(f'CAPEX de «{alternativa}» para la obra «{nombre}»: solo hay uno de referencia o deducido '
                      f'({origen})')
    if coym_pct is None:
        faltan.append(f'O&M de la obra «{nombre}»: el porcentaje de COyM de su nivel y ubicación')
    if faltan:
        raise CostoFaltante(faltan)
    capex = float(unitario) * float(cantidad)
    return ObraCosteada(nombre, int(anio_entrada), capex, capex * float(coym_pct) / 100.0, str(moneda), 'escalera',
                        origen)


def obras_de_los_modulos(costeo: Mapping[str, Any], anio_entrada: int, coym_pct: float | None) -> list[ObraCosteada]:
    """Las obras valoradas por ``modulos_estandar.costear_obras`` (módulos estándar del SICODI). Lo que quedó en
    ``sin_costo`` es un costo que falta, con el motivo que dio el catálogo.

    El nombre de la obra es el ``elemento`` que dio quien llamó: ``nombre`` en ``valorar_obra`` es el del módulo del
    catálogo, y dos celdas de SET distintas saldrían con el mismo nombre. La moneda es la de la tabla de cada valorado:
    distribución y transmisión pueden venir en monedas distintas, y ``recompensa`` no las suma."""
    faltan = [f"módulo SICODI «{x.get('elemento') or x.get('codigo') or '?'}»: {x.get('motivo') or x}"
              for x in costeo.get('sin_costo') or ()]
    if coym_pct is None and costeo.get('valorados'):
        faltan.append('O&M de los módulos SICODI: el porcentaje de COyM de su nivel y ubicación')
    for i, x in enumerate(costeo.get('valorados') or ()):
        if not x.get('moneda'):
            faltan.append(f"moneda del módulo SICODI «{x.get('elemento') or x.get('codigo') or i + 1}»")
    if faltan:
        raise CostoFaltante(faltan)
    out = []
    for i, x in enumerate(costeo.get('valorados') or ()):
        capex = float(x['costo'])
        nombre = str(x.get('elemento') or x.get('codigo') or x.get('nombre') or f'módulo {i + 1}')
        origen = ', '.join(str(v) for v in (x.get('fuente'), x.get('codigo'), x.get('nombre')) if v) or 'sicodi'
        out.append(ObraCosteada(nombre, int(anio_entrada), capex, capex * float(coym_pct) / 100.0, str(x['moneda']),
                                'sicodi', origen))
    return out


# ------------------------------------------------------------------ recompensa por año y valor presente
def _valida(tasa: float, anio_base: int, horizonte_anios: int, modo_capex: str, fuente_costos: str) -> None:
    if fuente_costos not in FUENTES_DE_COSTOS:
        raise RecompensaError(f'cadena de costos «{fuente_costos}» desconocida: {", ".join(FUENTES_DE_COSTOS)}')
    if modo_capex not in MODOS_CAPEX:
        raise RecompensaError(f'modo de CAPEX «{modo_capex}» desconocido: {", ".join(MODOS_CAPEX)}')
    if tasa is None or tasa <= -1:
        raise RecompensaError(f'tasa de actualización imposible: {tasa}')
    if int(horizonte_anios) < 1:
        raise RecompensaError(f'horizonte imposible: {horizonte_anios} años')


def recompensa(obras: Sequence[ObraCosteada], operacion: Sequence[OperacionAnual], precios: Precios, *,
               fuente_costos: str, tasa: float, anio_base: int, horizonte_anios: int = HORIZONTE_POR_DEFECTO,
               modo_capex: str = 'inversion', vida_util_anios: float | None = None) -> Recompensa:
    """La recompensa vectorial año a año y su valor presente (114:RF-116).

    Los años van de ``anio_base`` (t = 0) a ``anio_base + horizonte_anios``; lo que cae fuera no cuenta y se lista en
    ``fuera_del_horizonte``. Todos los costos que faltan se reúnen y se lanzan juntos en :class:`CostoFaltante`, para
    que quien llama los complete de una vez y no uno por corrida."""
    _valida(tasa, anio_base, horizonte_anios, modo_capex, fuente_costos)
    ultimo = int(anio_base) + int(horizonte_anios)
    faltan: list[str] = []
    fuera: list[str] = []
    vistos: set[int] = set()
    # Un precio negativo haría que la ENS o las pérdidas premiaran en vez de penalizar (un signo mal tomado de
    # pit.reserva.costo_ens_falla): lo mismo que recompensa_escalar evita al rechazar pesos negativos.
    for nombre, v in (('precio de la energía de pérdidas', precios.energia_perdidas_mwh),
                      ('costo de la energía no suministrada', precios.ens_mwh)):
        if v is not None and not _finito_no_negativo(v):
            raise RecompensaError(f'{nombre} imposible: {v}')
    for op in operacion:
        if op.anio in vistos:
            raise RecompensaError(f'el año {op.anio} viene dos veces en la operación')
        vistos.add(op.anio)
        for nombre, v in (('pérdidas', op.perdidas_mwh), ('ENS', op.ens_mwh), ('violaciones', op.violaciones)):
            if v is None or not _finito_no_negativo(v):
                raise RecompensaError(f'{nombre} del año {op.anio} imposibles: {v}')
        if op.perdidas_mwh and precios.energia_perdidas_mwh is None:
            faltan.append(f'precio de la energía de pérdidas ({precios.moneda}/MWh), año {op.anio}')
        if op.ens_mwh and precios.ens_mwh is None:
            faltan.append(f'costo de la energía no suministrada ({precios.moneda}/MWh), año {op.anio}')
    # Un año sin flujo no es un año sin pérdidas: una alternativa a la que no se le corrieron los años siguientes
    # dominaría en el frente a la que sí, y el agente aprendería a no correrlos.
    faltan += [f'flujo (pérdidas, ENS y violaciones) del año {a}'
               for a in range(int(anio_base), ultimo + 1) if a not in vistos]
    for o in obras:
        # Una sola cadena por recompensa (RF-116, «sin mezclar») y una sola moneda: sumar soles y dólares exigiría
        # un tipo de cambio que nadie declaró (072:RF-8).
        if o.cadena != fuente_costos:
            raise RecompensaError(f'la obra «{o.nombre}» viene de la cadena «{o.cadena}» y la recompensa es de '
                                  f'«{fuente_costos}»: no se mezclan')
        if o.moneda != precios.moneda:
            raise RecompensaError(f'la obra «{o.nombre}» está en {o.moneda} y la recompensa en {precios.moneda}: '
                                  'falta el tipo de cambio, que no se supone')
        if o.capex is None:
            faltan.append(f'CAPEX de la obra «{o.nombre}» (año {o.anio_entrada})')
        elif not _finito_no_negativo(o.capex):
            raise RecompensaError(f'CAPEX imposible en la obra «{o.nombre}»: {o.capex}')
        if o.oym_anual is None:
            faltan.append(f'O&M de la obra «{o.nombre}» (año {o.anio_entrada})')
        elif not _finito_no_negativo(o.oym_anual):
            raise RecompensaError(f'O&M imposible en la obra «{o.nombre}»: {o.oym_anual}')
    if modo_capex == 'anualidad':
        if vida_util_anios is None:
            faltan.append('vida útil de las obras, para anualizar el CAPEX con el FRC')
        elif not math.isfinite(vida_util_anios) or vida_util_anios <= 0:
            raise RecompensaError(f'vida útil imposible: {vida_util_anios}')
    if faltan:
        raise CostoFaltante(faltan)

    factor_anual = frc(float(tasa), float(vida_util_anios)) if modo_capex == 'anualidad' else None
    capex = dict.fromkeys(range(int(anio_base), ultimo + 1), 0.0)
    oym = dict(capex)
    ordenadas = sorted(obras, key=lambda x: (x.anio_entrada, x.nombre, x.origen, x.capex, x.oym_anual))
    for o in ordenadas:
        if o.anio_entrada > ultimo:
            fuera.append(f'obra «{o.nombre}» ({o.anio_entrada})')
            continue
        if factor_anual is None:
            if o.anio_entrada >= anio_base:
                capex[o.anio_entrada] += float(o.capex)
        else:
            # Solo las anualidades de su vida útil: una obra de 5 años no paga diez, ni una heredada de hace diez
            # años sigue pagando las suyas en el horizonte.
            for a in range(max(o.anio_entrada + 1, int(anio_base)), ultimo + 1):
                if a - o.anio_entrada <= vida_util_anios:
                    capex[a] += float(o.capex) * factor_anual
        for a in range(max(o.anio_entrada + 1, int(anio_base)), ultimo + 1):
            oym[a] += float(o.oym_anual)
    por_anio = {op.anio: op for op in operacion}
    anuales = []
    for a in range(int(anio_base), ultimo + 1):
        op = por_anio[a]
        anuales.append(RecompensaAnual(
            a, capex[a], oym[a],
            float(op.perdidas_mwh) * float(precios.energia_perdidas_mwh) if op.perdidas_mwh else 0.0,
            float(op.ens_mwh) * float(precios.ens_mwh) if op.ens_mwh else 0.0,
            float(op.violaciones)))
    fuera += [f'operación del año {a}' for a in sorted(por_anio) if a < anio_base or a > ultimo]
    por_confirmar = tuple(f'obra «{o.nombre}» ({o.anio_entrada}): {o.origen}' for o in ordenadas if o.por_confirmar)
    return Recompensa(fuente_costos, precios.moneda, float(tasa), int(anio_base), int(horizonte_anios), modo_capex,
                      tuple(anuales), valor_presente(anuales, float(tasa), int(anio_base)), tuple(fuera),
                      tuple(ordenadas), por_confirmar)


def _finito_no_negativo(v: float) -> bool:
    return math.isfinite(float(v)) and float(v) >= 0


def valor_presente(anuales: Sequence[RecompensaAnual], tasa: float, anio_base: int) -> dict[str, float]:
    """El vector en valor presente al año base: los tres componentes en dinero descontados a ``tasa``; las violaciones
    sumadas sin descontar, porque no son dinero (una violación en el año 9 no «vale menos» que en el año 1).

    El descuento de un año t es el de ``factor_valor_presente`` con un solo año menos el del año anterior: así no hay
    otra fórmula del valor presente que la de la metodología."""
    vp = dict.fromkeys(COMPONENTES, 0.0)
    for a in anuales:
        t = a.anio - anio_base
        d = _descuento(tasa, t)
        v = a.vector()
        for c in ('obras', 'perdidas', 'ens'):
            vp[c] += v[c] * d
        vp['violaciones'] += v['violaciones']
    return vp


def _descuento(tasa: float, t: int) -> float:
    """(1 + tasa)^-t, sacado de ``factor_valor_presente``: con COyM del 100 %, la diferencia entre t y t − 1 años es
    exactamente la anualidad del año t."""
    if t <= 0:
        return 1.0
    return factor_valor_presente(tasa, t, 100.0) - factor_valor_presente(tasa, t - 1, 100.0)


# ------------------------------------------------------------------ frente de Pareto y escalarización
def domina(a: Mapping[str, float], b: Mapping[str, float]) -> bool:
    """``a`` domina a ``b``: no es peor en ningún objetivo y es mejor en alguno (todos se minimizan)."""
    return all(a[c] <= b[c] for c in COMPONENTES) and any(a[c] < b[c] for c in COMPONENTES)


def frente_de_pareto(candidatos: Mapping[str, Recompensa]) -> list[str]:
    """Los identificadores de las alternativas no dominadas, en orden alfabético (el mismo con la misma entrada).

    Rechaza mezclar cadenas de costos, monedas, tasas u horizontes: un frente así compararía números que no se pueden
    comparar."""
    if not candidatos:
        return []
    claves = {(r.fuente_costos, r.moneda, r.tasa, r.anio_base, r.horizonte_anios, r.modo_capex)
              for r in candidatos.values()}
    if len(claves) > 1:
        raise RecompensaError('el frente mezcla recompensas de bases distintas (cadena de costos, moneda, tasa, año '
                              f'base, horizonte o modo de CAPEX): {sorted(claves, key=str)}')
    ids = sorted(candidatos)
    return [i for i in ids
            if not any(domina(candidatos[j].valor_presente, candidatos[i].valor_presente) for j in ids if j != i)]


def recompensa_escalar(vector: Mapping[str, float], pesos: Mapping[str, float]) -> float:
    """La recompensa de un número para el agente: −Σ peso × componente. Cada componente necesita su peso (un peso que
    falta sería suponer que ese objetivo no importa) y ninguno puede ser negativo (premiaría violar la norma)."""
    faltan = [c for c in COMPONENTES if c not in pesos]
    if faltan:
        raise RecompensaError(f'faltan los pesos de: {", ".join(faltan)}')
    sobran = sorted(set(pesos) - set(COMPONENTES))
    if sobran:
        raise RecompensaError(f'pesos de objetivos que no existen: {", ".join(sobran)}')
    negativos = [c for c in COMPONENTES if pesos[c] < 0]
    if negativos:
        raise RecompensaError(f'pesos negativos: {", ".join(negativos)}')
    return -sum(float(pesos[c]) * float(vector[c]) for c in COMPONENTES)


def frente_para_la_politica(candidatos: Mapping[str, Recompensa]) -> dict[str, Any]:
    """El frente de Pareto como se guarda junto a la política (T50): las no dominadas con su recompensa entera y una
    huella del contenido, para saber después con qué frente se entrenó."""
    frente = frente_de_pareto(candidatos)
    cuerpo = {i: candidatos[i].a_dict() for i in frente}
    huella = hashlib.sha256(json.dumps(cuerpo, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()
    return {'componentes': list(COMPONENTES), 'frente': frente, 'recompensas': cuerpo, 'huella': huella}

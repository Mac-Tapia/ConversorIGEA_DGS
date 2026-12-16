"""Escalera optimizada de obras sobre «Con proyecto <año>» (spec 025, RF-44, RF-49 a RF-60).

Usuario, 2026-10-24: «primero se debe probar bancos, después nueva terna, cambio de sección
de cable, donde se debe iterar varias veces hasta obtener la mejor solución según la
optimización y cálculos estocásticos»; la mejor, la de menor costo anual; se sortea la
demanda existente por la curva de cabecera del año; vale si cumple en el 95 % de 200
sorteos; en «Sin proyecto» no se corrige nada, así que «cumplir» es no dejar la red peor
que allí y dar a cada carga nueva su tensión.

Puro: arma las variantes, juzga cada flujo, sortea, costea y elige. Medir en DIgSILENT es de
``tools/obras_pf.py`` (``--evaluar``). Ningún valor de una empresa: todo sale del perfil
(``escalera`` y ``planificacion``), de las bibliotecas y del libro CAPEX.
"""
from __future__ import annotations

import itertools
import json
import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..dominio.perfil_empresa import PerfilClaveFaltante
from ..dominio.util import cuenta
from .catalogo_reguladores import CatalogoError, unidad_para_corriente, unidades_para
from .estudios_pf import CON_PROYECTO
from .instalacion_ternas import capacidad_de_tramos
from .pide_economia import costo_anual
from .set_nueva import margen_sin_tasa

#: Orden de la escalera: bancos, cambio de sección, terna y, al final, regulador (063:RF-21; cambia
#: 025:RF-44). Usuario, 2026-11-01: «primero debe comenzar con bancos y luego con cambio de sección
#: y una terna después, pero si y solo si se requiere».
ORDEN = ('bancos', 'seccion', 'terna', 'regulador')


#: 042:RF-55, RF-105: alternativas de solución que se presentan por alimentador si el perfil no da
#: ``escalera.alternativas``; el usuario (2026-11-07) admite de 3 a 6, y se le recomendaron 3 más la definitiva.
MAX_ALTERNATIVAS = 3
#: 042:RF-106: el rango que admite ``escalera.alternativas``.
ALTERNATIVAS_ADMITIDAS = (3, 6)
#: 042:RF-50: el paso a 22,9 kV no se combina: va solo, tras los bancos y antes de la sección.
ESCALERA = ('bancos', 'nivel', 'seccion', 'terna', 'regulador')




#: 098:RF-45: el orden fijo de los escalones. Usuario (2026-11-07): «se evalúa con bancos, después con cambio de
#: sección de cables, después nueva terna, después transferencia de carga; nada debería saltar». Después, lo que ya
#: existía: el cambio de nivel (22,9 kV) y el regulador; la obra integral, al final, fuera de la escalera.
ESCALONES = ('bancos', 'seccion', 'terna', 'transferencia', 'nivel', 'regulador')
#: Los nombres de escalón que van en uno de :data:`ESCALONES`.
ESCALON_DE = {'traslado': 'transferencia', 'sed_nivel': 'nivel', 'celda_nivel': 'nivel', 'elevador_nivel': 'nivel',
              'trafo_set_nivel': 'nivel',                                                  # 042:RF-178
              # 087:RF-83, RF-85: el cambio del transformador de una SED sobrecargada compite por costo con los bancos, en el
              # primer escalón: es la corrección física más barata de una SED que impide converger, no una obra de línea.
              # No es un escalón propio para no cambiar las acciones de los agentes de obras (114:RF-98, ``ESCALONES``).
              'transformador': 'bancos'}
#: 098:RF-50: las obras de largo plazo, el proyecto de inversión integral y definitivo del PIDE; todas las demás son de
#: corto plazo, de implementación inmediata. Usuario (2026-11-11, propuesta A): corto plazo, bancos, sección, terna,
#: transferencia o traslado de carga y regulador; largo plazo, la migración a 22,9 kV, el alimentador nuevo y la SET nueva.
OBRAS_DE_LARGO_PLAZO = frozenset({'nivel', 'sed_nivel', 'celda_nivel', 'elevador_nivel', 'trafo_set_nivel', 'expreso',
                                  'set_nueva'})


def plazo_de(escalones, largo: frozenset | None = None) -> str:
    """098:RF-50: ``'largo'`` si la variante lleva alguna obra integral; si no, ``'corto'``. ``largo``: las obras de
    largo plazo de otra escalera (114:RF-78: el PIT no separa plazos, su plan es uno al horizonte)."""
    return 'largo' if any(e in (OBRAS_DE_LARGO_PLAZO if largo is None else largo) for e in escalones or ()) else 'corto'


#: 098:RF-45: el escalón de la transferencia y el primero de lo que va después de ella.
ESCALON_TRANSFERENCIA = ESCALONES.index('transferencia')
ESCALON_NIVEL = ESCALONES.index('nivel')


def escalon(escalones) -> int:
    """098:RF-45: el escalón de una variante: el de su obra mayor («sección + bancos», en el de la sección; «terna +
    bancos», en el de la terna; la de varios caminos, en el de su obra de línea); sin obras, antes de todos."""
    vistos = [ESCALONES.index(ESCALON_DE.get(e, e)) for e in escalones or () if ESCALON_DE.get(e, e) in ESCALONES]
    return max(vistos, default=-1)


def rango(escalones) -> int:
    """El escalón de una variante para ordenarla (063:RF-22), con el orden de 098:RF-45."""
    return escalon(escalones)


def grupo_economico(escalones, grupos: Mapping[str, int] | None = None) -> int:
    """042:RF-56 con el orden de 098:RF-45: se elige en el primer escalón que tiene alguna que cumple, y dentro de él la
    más barata; un escalón posterior no gana por costo (antes, la transferencia iba con los bancos, 098:RF-23).

    114:RF-78: ``grupos`` (escalón → grupo) es el orden de otra escalera con la misma elección; el del PIT pone en un
    mismo grupo las obras que resuelven el mismo problema, porque allí manda el mínimo costo total (5.9.3)."""
    if grupos is not None:
        return max((int(grupos[e]) for e in escalones or () if e in grupos), default=-1)
    return escalon(escalones)


#: 098:RF-35: factor de la terna sobre el km del cambio de nivel sin libro CAPEX, si el perfil no da otro. Por confirmar.
FACTOR_TERNA_SIN_CAPEX = 1.5
#: Alternativa del PIDE de cada escalón, para su costo en el libro CAPEX (RF-53).
ALTERNATIVA = {'bancos': 'bancos', 'regulador': 'reguladores', 'terna': 'nueva_terna',
               'seccion': 'cambio_seccion', 'nivel': 'cambio_tension', 'sed_nivel': 'cambio_tension_sed',
               'celda_nivel': 'celda', 'elevador_nivel': 'elevador', 'trafo_set_nivel': 'transformador_set',   # 042:RF-178
               # 087:RF-32, RF-33: el enlace de una transferencia o un traslado es red de media nueva, por km.
               'transferencia': 'nuevo_alimentador', 'traslado': 'nuevo_alimentador',
               # 087:RF-85: el transformador de SED de la ficha NTP 370.400 (101), por MVA instalado.
               'transformador': 'cambio_transformador'}
#: 042:RF-54, 087:RF-37: en dólares y por confirmar, para la empresa cuyo libro y perfil no traen estos costos.
#: La celda es la más parecida con costo público reciente: la celda GIS de 22,9 kV que fija Osinergmin en la
#: Resolución 058-2026-OS/CD (USD 58 699,52). Ninguna resolución vigente da la Metal Clad de salida de alimentador.
COSTOS_NIVEL_DE_REFERENCIA = {'cambio_tension': 40000.0, 'cambio_tension_sed': 9000.0, 'celda': 58699.52,
                              'elevador': 50000.0}
#: 087:RF-37: de dónde sale cada costo de referencia, para citarlo en el informe.
FUENTE_DE_REFERENCIA = {
    'celda': 'Osinergmin, Resolución 058-2026-OS/CD, celda GIS 22,9 kV (USD 58 699,52), la más parecida; por confirmar',
}
#: Alternativas que se cuentan por unidad, no por km.
POR_UNIDAD = ('bancos', 'reguladores', 'cambio_tension_sed', 'celda')
#: Módulos de banco que se prueban sin valle medido ni ``escalera.modulos_max`` (073:RF-24). Es la
#: regla anterior a la spec 073, por compatibilidad, y solo vale marcada «no comprobado en valle».
MODULOS_SIN_VALLE = 2
#: Proyecto de DIgSILENT con los reguladores de catálogo (025:RF-59).
BIBLIOTECA_TIPOS = 'CSG_Biblioteca_tipos'
HORAS_ANIO = 8760


class EscaleraError(ValueError):
    """Falta un dato del perfil o del libro CAPEX: se dice cuál y no se supone (RF-57)."""


#: 042:RF-117: margen de seguridad de las obras de línea, si el perfil no da ``escalera.factor_seguridad_obras``.
FACTOR_SEGURIDAD_OBRAS = 1.2
#: 082:RF-133: el error del oráculo frente a DIgSILENT con que se juzga el peor caso, si el perfil no da
#: ``escalera.margen_oraculo_pu`` ni ``escalera.margen_oraculo_carga_pct``. Medido el 2026-12-15 en
#: ``variantes_medidas.jsonl``: con la versión 2026-12-13.2 la tensión mínima difiere a lo sumo 0,0017 p.u. (11 variantes),
#: pero LL204 quedó a 0,9493 con 0,9501 del oráculo, NA205 tenía un sesgo de 0,0065 p.u. en sus sorteos y NA205 e IN113
#: llegaron al 101-102 % de carga en DIgSILENT con el oráculo por debajo del 100 %.
MARGEN_ORACULO_PU = 0.005
MARGEN_ORACULO_CARGA_PCT = 2.0


@dataclass(frozen=True)
class Parametros:
    cumplimiento: float
    sorteos: int
    semilla: int
    tolerancia_pu: float
    tolerancia_carga_pct: float
    max_variantes: int
    tasa: float
    vida: int
    tension_min_pu: float
    tension_max_pu: float
    #: 042:RF-107: el de los estudios; con él se elige y dimensiona la de corto plazo.
    cargabilidad_max_pct: float
    precio_perdidas_kwh: float | None = None
    precio_perdidas_kw_mes: float | None = None
    coym_pct_anual: float | None = None
    moneda: str = ''
    costos_unitarios: dict = field(default_factory=dict)       # alternativa → costo en ``moneda``
    #: 098:RF-35: sin libro CAPEX, cuánto más cuesta por km tender una terna que cambiar el conductor (perfil).
    factor_terna_sin_capex: float = 1.5
    escala_capex: float | None = None                          # ``moneda`` por unidad del libro CAPEX
    #: 025:RF-44: el regulador entra en la escalera, al final del orden (aclaración de 063:RF-26);
    #: un perfil puede quitarlo con ``escalera.con_regulador: false``.
    con_regulador: bool = True
    #: 073:RF-19, RF-24: techo del perfil para los módulos de banco; sin él, los del valle.
    modulos_max: int | None = None
    #: 084:RF-16: ``planificacion.ternas_subterraneas`` del perfil, con la capacidad por configuración.
    ternas: Mapping[str, Any] = field(default_factory=dict)
    #: 042:RF-27: los conductores normalizados de la empresa (prefijo del tipo); vacío, todos.
    secciones: tuple[str, ...] = ()
    #: 042:RF-35: desde este largo del camino a una carga, el regulador va por delante del tope de variantes.
    linea_larga_km: float = 10.0
    #: 042:RF-49: el regulador es un caso extremo: por debajo de este largo no se plantea.
    regulador_min_km: float = 15.0
    #: 042:RF-50: la tensión que se pasa y a cuál.
    migrar_desde_kv: float | None = None
    migrar_a_kv: float | None = None
    #: 042:RF-70, RF-71: margen del elevador y del regulador por el crecimiento que la corriente medida no cuenta; None si
    #: el perfil no da ``factor_seguridad_set_sin_tasa`` ni ``factor_seguridad_set`` (086:RF-177, ver ``factor_sin_tasa``).
    margen_sin_tasa_perfil: float | None = None
    #: 042:RF-117: el conductor de una obra (sección nueva, terna, enlace del alimentador nuevo) lleva esta vez la
    #: corriente que le toca. Usuario (2026-11-30): «cambio de sección, nueva terna, nuevo alimentador deben tener un
    #: margen de seguridad de 20 %»; el cumplimiento de la red se sigue midiendo con ``cargabilidad_max_pct``.
    factor_seguridad_obras: float = FACTOR_SEGURIDAD_OBRAS
    #: 082:RF-133: el error del oráculo con que se juzga el peor caso de lo que cumple.
    margen_oraculo_pu: float = MARGEN_ORACULO_PU
    margen_oraculo_carga_pct: float = MARGEN_ORACULO_CARGA_PCT

    @property
    def limite_obras_pct(self) -> float:
        """042:RF-117: la cargabilidad con que se dimensiona una obra de línea: la máxima entre el margen."""
        return self.cargabilidad_max_pct / max(self.factor_seguridad_obras, 1.0)

    @property
    def factor_sin_tasa(self) -> float:
        """042:RF-70, 086:RF-177: el margen sin tasa del perfil; sin él, la obra que lo necesita se detiene y pide la clave."""
        if self.margen_sin_tasa_perfil is None:
            raise PerfilClaveFaltante('planificacion.factor_seguridad_set_sin_tasa')
        return self.margen_sin_tasa_perfil

    @property
    def tasa_largo_plazo(self) -> float:
        """042:RF-86, 086:RF-177: el crecimiento del perfil para el horizonte; hasta el 2026-12-05 era un 3 % fijo."""
        if self.crecimiento_perfil is None:
            raise PerfilClaveFaltante('planificacion.crecimiento_demanda_anual')
        return self.crecimiento_perfil
    #: 042:RF-73, RF-91: los años a que una alternativa es definitiva: la vida útil.
    horizonte_anios: int = 30
    #: 042:RF-86: el crecimiento con que se proyecta ese horizonte (``planificacion.crecimiento_demanda_anual``), o None.
    crecimiento_perfil: float | None = None
    #: 098:RF-37: los años que tiene que aguantar la de corto plazo, desde el año 0 del análisis (el periodo del PIDE).
    periodo_corto_plazo: int = 4
    #: 042:RF-87: los sorteos de la primera etapa y las fracciones con que ya se decide.
    sorteos_etapa: int = 50
    sorteos_decide_si: float = 0.98
    sorteos_decide_no: float = 0.90
    #: 042:RF-90: las que se prueban tras la primera que cumple, buscando otras alternativas.
    variantes_tras_cumplir: int = 25
    #: 042:RF-105: las alternativas que se presentan por alimentador, de 3 a 6.
    alternativas: int = MAX_ALTERNATIVAS
    #: 042:RF-98: ``escalera.conductor_terna`` del perfil, el código del conductor ``aereo`` y el del ``cable``
    #: con que quedan los dos circuitos de una terna; vacío, la terna es del mismo tipo del tramo (RF-100).
    conductor_terna: Mapping[str, str] = field(default_factory=dict)
    #: 042:RF-28, RF-107: ``escalera.cargabilidad_planeamiento_pct``, solo para la definitiva de largo plazo; sin él, el
    #: de los estudios. Pisco (2026-11-25): con el 80 % también en la de corto plazo, una obra «no cubría» por un tramo
    #: al 80 % en el año 5.
    cargabilidad_largo_plazo_pct: float | None = None
    #: 042:RF-157: ``escalera.priorizacion`` del perfil, el peso de cada criterio (:data:`CRITERIOS_PRIORIZACION`) con
    #: que se ordenan las alternativas; vacío, por costo, como antes.
    priorizacion: Mapping[str, float] = field(default_factory=dict)
    #: 042:RF-178: `planificacion.transformador_set.kv_alta`, la tensión de alta del transformador nuevo de una SET sin
    #: barra de destino; sin ella se propone de 60 kV y se dice, por confirmar.
    kv_alta_set: float | None = None

    @property
    def consigna_regulador_pu(self) -> float:
        """El centro de la banda de tensión del perfil: sin un valor propio de la empresa."""
        return (self.tension_min_pu + self.tension_max_pu) / 2


def _factor_terna(valor) -> float:
    """098:RF-35: el factor de la terna sin CAPEX; sin él, 1,5. Uno de 0 o negativo la dejaba gratis y ganaba siempre."""
    if valor is None:
        return FACTOR_TERNA_SIN_CAPEX
    try:
        factor = float(valor)
    except (TypeError, ValueError):
        factor = float('nan')
    if not factor > 0:
        raise EscaleraError(f'escalera.factor_terna_sin_capex es {valor!r}: tiene que ser un número mayor que 0')
    return factor


def _tensiones_migracion(esc: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """042:RF-50: sin par elegido no hay destino; un dato inválido nunca se sustituye."""
    valores = []
    for clave in ('migrar_desde_kv', 'migrar_a_kv'):
        valor = esc.get(clave)
        if valor is None:
            valores.append(None)
            continue
        try:
            tension = float(valor)
        except (TypeError, ValueError, OverflowError) as exc:
            raise EscaleraError(f'escalera.{clave} debe ser una tensión finita positiva en kV.') from exc
        if isinstance(valor, bool) or not math.isfinite(tension) or tension <= 0:
            raise EscaleraError(f'escalera.{clave} debe ser una tensión finita positiva en kV.')
        valores.append(tension)
    if None in valores:
        return None, None
    if valores[0] == valores[1]:
        raise EscaleraError('escalera.migrar_desde_kv y migrar_a_kv deben ser distintas.')
    return valores[0], valores[1]


def parametros(perfil: Mapping[str, Any], tipo_cambio: float | None = None) -> Parametros:
    """Los de la escalera, de ``escalera``, ``planificacion`` y ``estudios`` del perfil (RF-57).

    ``tipo_cambio``: unidades de la moneda de los precios de pérdidas por una de la moneda de
    trabajo, el que escribe el operador en la web (RF-67); no sale del perfil.
    """
    esc = dict(perfil.get('escalera') or {})
    migrar_desde, migrar_a = _tensiones_migracion(esc)
    plan = dict(perfil.get('planificacion') or {})
    lim = dict(perfil.get('estudios') or {})
    pedidos = {'escalera.cumplimiento': esc.get('cumplimiento'), 'escalera.sorteos': esc.get('sorteos'),
               'escalera.tolerancia_pu': esc.get('tolerancia_pu'),
               'escalera.tolerancia_carga_pct': esc.get('tolerancia_carga_pct'),
               'planificacion.tasa_regulada': plan.get('tasa_regulada'),
               'planificacion.vida_util_anios': plan.get('vida_util_anios'),
               'estudios.tension_min_pu': lim.get('tension_min_pu'),
               'estudios.tension_max_pu': lim.get('tension_max_pu'),
               'estudios.cargabilidad_max_pct': lim.get('cargabilidad_max_pct')}
    faltan = [k for k, v in pedidos.items() if v is None]
    if faltan:
        raise EscaleraError('el perfil de empresa no da ' + ', '.join(faltan))
    if not 0 < float(esc['cumplimiento']) <= 1 or int(esc['sorteos']) < 1:
        raise EscaleraError('escalera.cumplimiento va entre 0 y 1 y escalera.sorteos es al menos 1')
    # Los precios de pérdidas, en la moneda en que se publican; el costo, en la de trabajo
    # (usuario, 2026-10-24: «trabaja en dólares»), con el tipo de cambio que escribe el
    # operador en la web («la tasa de cambio de dólar debe ingresar por la web»).
    moneda = str(esc.get('moneda') or '')
    de = str(esc.get('moneda_precios_perdidas') or moneda)
    tc = 1.0
    if de != moneda and (esc.get('precio_perdidas_kwh') is not None or esc.get('precio_perdidas_kw_mes') is not None):
        if not tipo_cambio or float(tipo_cambio) <= 0:
            raise EscaleraError(f'los precios de pérdidas están en {de} y se trabaja en {moneda}: escriba en '
                                f'la web el tipo de cambio ({de} por {moneda})')
        tc = float(tipo_cambio)
    esc = {**esc, 'precio_perdidas_kwh': _en(esc.get('precio_perdidas_kwh'), tc),
           'precio_perdidas_kw_mes': _en(esc.get('precio_perdidas_kw_mes'), tc)}
    return Parametros(
        cumplimiento=float(esc['cumplimiento']), sorteos=int(esc['sorteos']),
        semilla=int(esc.get('semilla') or 0), tolerancia_pu=float(esc['tolerancia_pu']),
        tolerancia_carga_pct=float(esc['tolerancia_carga_pct']),
        max_variantes=int(esc.get('max_variantes') or 40), tasa=float(plan['tasa_regulada']),
        vida=int(plan['vida_util_anios']), tension_min_pu=float(lim['tension_min_pu']),
        tension_max_pu=float(lim['tension_max_pu']),
        cargabilidad_max_pct=float(lim['cargabilidad_max_pct']),                                          # 042:RF-107
        cargabilidad_largo_plazo_pct=float(esc.get('cargabilidad_planeamiento_pct') or lim['cargabilidad_max_pct']),  # RF-28
        precio_perdidas_kwh=_opcional(esc.get('precio_perdidas_kwh')),
        precio_perdidas_kw_mes=_opcional(esc.get('precio_perdidas_kw_mes')),
        coym_pct_anual=_opcional(esc.get('coym_pct_anual')), moneda=moneda,
        costos_unitarios={k: float(v) for k, v in (esc.get('costos_unitarios') or {}).items() if v is not None},
        factor_terna_sin_capex=_factor_terna(esc.get('factor_terna_sin_capex')),
        margen_oraculo_pu=float(MARGEN_ORACULO_PU if esc.get('margen_oraculo_pu') is None
                                else esc['margen_oraculo_pu']),                                   # 082:RF-133
        margen_oraculo_carga_pct=float(MARGEN_ORACULO_CARGA_PCT if esc.get('margen_oraculo_carga_pct') is None
                                       else esc['margen_oraculo_carga_pct']),
        escala_capex=_opcional(esc.get('escala_capex')), con_regulador=bool(esc.get('con_regulador', True)),
        modulos_max=None if esc.get('modulos_max') is None else int(esc['modulos_max']),
        ternas=dict(plan.get('ternas_subterraneas') or {}),
        secciones=tuple(str(x) for x in esc.get('secciones_normalizadas') or ()),
        linea_larga_km=float(esc.get('linea_larga_km') or 10.0),
        regulador_min_km=float(15.0 if esc.get('regulador_min_km') is None else esc['regulador_min_km']),
        migrar_desde_kv=migrar_desde, migrar_a_kv=migrar_a,
        kv_alta_set=_opcional((plan.get('transformador_set') or {}).get('kv_alta')),                  # 042:RF-178
        # 086:RF-177: sin ninguno de los dos márgenes no se supone 1,0; la obra que lo use pide la clave.
        margen_sin_tasa_perfil=(margen_sin_tasa(plan.get('factor_seguridad_set_sin_tasa'), plan.get('factor_seguridad_set'))
                                if plan.get('factor_seguridad_set_sin_tasa') is not None
                                or plan.get('factor_seguridad_set') is not None else None),
        factor_seguridad_obras=float(esc.get('factor_seguridad_obras') or FACTOR_SEGURIDAD_OBRAS),   # 042:RF-117
        horizonte_anios=int(plan['vida_util_anios']),
        crecimiento_perfil=(None if plan.get('crecimiento_demanda_anual') is None
                            else float(plan['crecimiento_demanda_anual'])),                       # 086:RF-177
        periodo_corto_plazo=periodo_de_corto_plazo(perfil),
        sorteos_etapa=int(50 if esc.get('sorteos_etapa') is None else esc['sorteos_etapa']),
        sorteos_decide_si=float(esc.get('sorteos_decide_si') or 0.98),
        sorteos_decide_no=float(esc.get('sorteos_decide_no') or 0.90),
        variantes_tras_cumplir=int(esc.get('variantes_tras_cumplir') or 25),
        alternativas=alternativas_del_perfil(esc), conductor_terna=conductor_terna_del_perfil(esc),
        priorizacion=priorizacion_del_perfil(esc))


#: 042:RF-157: los criterios de la priorización multiobjetivo: costo (anual o valor presente), pérdidas, calidad (la
#: tensión mínima en MT) y el año hasta el que aguanta.
CRITERIOS_PRIORIZACION = ('costo', 'perdidas', 'calidad', 'horizonte')


def priorizacion_del_perfil(esc: Mapping[str, Any]) -> dict[str, float]:
    """042:RF-157: ``escalera.priorizacion``, un peso no negativo por criterio; sin la clave, vacío (por costo)."""
    valor = esc.get('priorizacion')
    if valor is None:
        return {}
    if not isinstance(valor, Mapping):
        raise EscaleraError('escalera.priorizacion es un objeto con un peso por criterio')
    pesos = {}
    for k, w in valor.items():
        if k not in CRITERIOS_PRIORIZACION:
            raise EscaleraError(f'escalera.priorizacion.{k}: el criterio es uno de {list(CRITERIOS_PRIORIZACION)}')
        if isinstance(w, bool) or not isinstance(w, (int, float)) or not math.isfinite(w) or w < 0:
            raise EscaleraError(f'escalera.priorizacion.{k} es un peso de 0 o más, no {w!r}')
        pesos[k] = float(w)
    if pesos and not any(pesos.values()):
        raise EscaleraError('escalera.priorizacion: algún peso tiene que ser mayor que 0')
    return pesos


def puntajes_multiobjetivo(tabla: Sequence[Mapping[str, Any]], pesos: Mapping[str, float],
                           horizonte_anios: int) -> dict[str, float]:
    """042:RF-157: el puntaje de cada alternativa con los pesos del perfil. Cada criterio vale 1 en la mejor y menos en
    las demás (el costo y las pérdidas, la menor entre la suya; la calidad y el horizonte, la suya entre la mayor); un
    dato que falta vale 0 en su criterio. Mayor puntaje, antes."""
    def horizonte(t):
        h = t.get('horizonte') or {}
        return float(horizonte_anios) if h.get('definitiva') else _opcional(h.get('aguanta_anios'))

    valores = {'costo': lambda t: costo_comparable(t), 'perdidas': lambda t: _opcional(t.get('perdidas_kw')),
               'calidad': lambda t: _opcional(t.get('u_min_mt')), 'horizonte': horizonte}
    menor_mejor = {'costo', 'perdidas'}
    out = {t['nombre']: 0.0 for t in tabla}
    for criterio, w in pesos.items():
        if not w:
            continue
        datos = {t['nombre']: valores[criterio](t) for t in tabla}
        positivos = [v for v in datos.values() if v is not None and v > 0]
        if not positivos:
            continue
        ref = min(positivos) if criterio in menor_mejor else max(positivos)
        for n, v in datos.items():
            if v is not None and v > 0:
                out[n] += w * ((ref / v) if criterio in menor_mejor else (v / ref))
    return out


def integral(escalones) -> bool:
    """042:RF-157: la solución definitiva integral (alimentador nuevo, migración de nivel o SET nueva)."""
    return plazo_de(escalones) == 'largo'


def alternativas_del_perfil(esc: Mapping[str, Any]) -> int:
    """042:RF-105, RF-106: ``escalera.alternativas``, un entero de 3 a 6; sin la clave, 3."""
    valor = esc.get('alternativas')
    if valor is None:
        return MAX_ALTERNATIVAS
    bajo, alto = ALTERNATIVAS_ADMITIDAS
    if isinstance(valor, bool) or not isinstance(valor, int) or not bajo <= valor <= alto:
        raise EscaleraError(f'escalera.alternativas es un entero de {bajo} a {alto}, no {valor!r}')
    return valor


def conductor_terna_del_perfil(esc: Mapping[str, Any]) -> dict[str, str]:
    """042:RF-98: ``escalera.conductor_terna`` = ``{"aereo": código, "cable": código}``; cada uno, opcional.

    Es un código de la empresa, como los de ``secciones_normalizadas``: no se fija en el código (P13).
    """
    valor = esc.get('conductor_terna')
    if valor is None:
        return {}
    if (not isinstance(valor, Mapping) or set(valor) - {'aereo', 'cable'}
            or not all(v is None or (isinstance(v, str) and v.strip()) for v in valor.values())):
        raise EscaleraError('escalera.conductor_terna es {"aereo": código, "cable": código}, con el código del '
                            f'conductor de la terna, no {valor!r}')
    return {k: str(v).strip() for k, v in valor.items() if v}


def _opcional(x) -> float | None:
    return None if x is None else float(x)


def _en(precio, tipo_cambio: float) -> float | None:
    return None if precio is None else float(precio) / tipo_cambio


#: 087:RF-85: alternativas que se cuentan por MVA instalado.
POR_MVA = ('elevador', 'cambio_transformador', 'transformador_set')


def _unidad_de(alternativa: str) -> str:
    return 'MVA' if alternativa in POR_MVA else 'Und' if alternativa in POR_UNIDAD else 'km'


def _misma_unidad(a: str, b: str) -> bool:
    def norma(u: str) -> str:
        u = str(u or '').strip().casefold().rstrip('.')
        return 'und' if u in ('u', 'und', 'unid', 'unidad', 'unidades') else u
    return norma(a) == norma(b)


def costos_osinergmin(tabla: Any, codigos: Mapping[str, str], *, sector: str, estructura: str,
                      moneda: str) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """072:RF-46: el costo estándar de Osinergmin (el SICODI vigente, leído por su huella con
    ``costos_fuentes.leer_sicodi``) de cada alternativa que el perfil asigna a un código de instalación con su
    letra de tensión (``escalera.costos_osinergmin.codigos``), con el sector típico y la estructura del perfil.

    Solo el costo exacto (``TablaCostos.buscar``, nunca el más parecido, 072:RF-7): lo que no cruza queda en un aviso
    con su motivo y sigue el orden de :func:`costos_de_alternativas`. Una moneda distinta de la de trabajo no se usa
    sin tipo de cambio, y una unidad distinta de la que cuenta la escalera (km o Und), tampoco.
    """
    from .costos_fuentes import partir_codigo_vnr

    f = tabla.fuente
    cita = f'Osinergmin, SICODI {f.resolucion} ({f.anio})'
    if moneda and f.moneda != moneda:
        return {}, [f'{cita} está en {f.moneda} y la escalera trabaja en {moneda}: sin tipo de cambio no se usa']
    out, avisos = {}, []
    for alt, codigo_red in sorted((codigos or {}).items()):
        codigo, tension = partir_codigo_vnr(codigo_red)
        costo = tabla.buscar(codigo, tension, estructura, sector)
        if costo is None:
            avisos.append(f'{cita}: «{alt}» ({codigo_red}) sin costo: '
                          f'{tabla.motivo_sin_costo(codigo, tension, estructura, sector)}')
            continue
        unidad = _unidad_de(alt)
        if costo.unidad and not _misma_unidad(costo.unidad, unidad):
            avisos.append(f'{cita}: «{alt}» ({codigo_red}) va por {costo.unidad} y la escalera la cuenta por {unidad}; '
                          'no se usa')
            continue
        out[alt] = {'costo_unitario': float(costo.total), 'unidad': unidad,
                    'origen': f'{cita}, {codigo_red} ({sector}, {estructura}), huella {f.huella[:16]}'}
    return out, avisos


def costos_de_alternativas(capex: Mapping[str, Mapping[str, Any]], p: Parametros,
                           oficiales: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """Los del libro CAPEX; después, los oficiales de Osinergmin (:func:`costos_osinergmin`, 072:RF-46) de las
    alternativas que el libro no tiene; después, los que da el perfil (bancos y reguladores en una distribuidora real);
    y lo que siga faltando se deduce o se toma de referencia, por confirmar (042:RF-54). El libro manda si tiene la
    alternativa, y cada costo dice su origen.

    RF-77: el libro se pasa a la moneda de trabajo con ``escalera.escala_capex``. El de Empresa A
    está en miles de dólares y la escalera lo tomaba en dólares: la terna salía a 60,9 por
    km y SI293 eligió terna y sección por las pérdidas (2026-10-24).
    """
    if any(v.get('costo_unitario') for v in capex.values()) and not p.escala_capex:
        raise EscaleraError('el perfil no dice en qué escala está el libro CAPEX respecto de la moneda '
                            f'de trabajo ({p.moneda}): escalera.escala_capex, p. ej. 1000 si está en miles')
    out = {k: {**v, 'costo_unitario': (float(v['costo_unitario']) * p.escala_capex
                                       if v.get('costo_unitario') else v.get('costo_unitario')),
               'origen': v.get('origen') or 'capex'}
           for k, v in capex.items()}
    for alt, c in (oficiales or {}).items():                                       # 072:RF-46
        if not (out.get(alt) or {}).get('costo_unitario') and c.get('costo_unitario'):
            out[alt] = dict(c)
    for alt, costo_u in p.costos_unitarios.items():
        if alt not in out or not out[alt].get('costo_unitario'):
            out[alt] = {'costo_unitario': costo_u, 'unidad': _unidad_de(alt), 'origen': 'perfil'}
    for alt, referencia in COSTOS_NIVEL_DE_REFERENCIA.items():                  # 042:RF-54
        if not (out.get(alt) or {}).get('costo_unitario'):
            seccion = out.get('cambio_seccion') or {}
            if alt == 'cambio_tension' and seccion.get('costo_unitario'):
                out[alt] = {**seccion, 'origen': 'deducido del cambio de sección, por confirmar'}
            else:
                out[alt] = {'costo_unitario': referencia, 'unidad': _unidad_de(alt),
                            'origen': FUENTE_DE_REFERENCIA.get(alt) or 'referencia, por confirmar'}
    # 098:RF-35: sin libro CAPEX, el cambio de nivel tenía costo de referencia y la sección y la terna ninguno: CHN192
    # (2026-11-07) eligió el paso a 22,9 kV (29,3 km y 50 SED, que no aguanta ni un año) porque era la única que
    # cumplía con costo, por delante de «1×300 kvar + sección 240 mm²» (15,77 km), que también cumplía. El km de red de
    # media del cambio de nivel es el tope de lo que cuesta cambiar el conductor o tender otra terna: se usa, por
    # confirmar, para que compitan con el mismo rasero.
    # La terna, con su factor (``escalera.factor_terna_sin_capex``, 1,5 si el perfil no lo da): con el mismo precio por
    # km que la sección, ganaba casi siempre por sus pérdidas aunque tender un circuito más cueste más.
    for alt, factor in (('cambio_seccion', 1.0), ('nueva_terna', p.factor_terna_sin_capex)):
        if not (out.get(alt) or {}).get('costo_unitario') and (out.get('cambio_tension') or {}).get('costo_unitario'):
            out[alt] = {**out['cambio_tension'], 'unidad': 'km',
                        'costo_unitario': float(out['cambio_tension']['costo_unitario']) * factor,
                        'origen': ('deducido del km del cambio de nivel' + (f' por {factor:g}' if factor != 1 else '')
                                   + ', por confirmar')}
    # 087:RF-37: sin «nuevo alimentador» en el libro, el km de la terna, que es la misma red de media nueva.
    if not (out.get('nuevo_alimentador') or {}).get('costo_unitario'):
        for parecida in ('nueva_terna', 'cambio_seccion', 'cambio_tension'):
            if (out.get(parecida) or {}).get('costo_unitario'):
                out['nuevo_alimentador'] = {**out[parecida], 'origen': f'deducido de «{parecida}», por confirmar'}
                break
    # 087:RF-85: sin «cambio_transformador» en el libro, en el SICODI ni en el perfil, el MVA del elevador (el mismo equipo,
    # un transformador por MVA instalado), por confirmar: sin costo, el cambio de transformador no podía competir y la SED
    # sobrecargada iba a la SET nueva.
    if not (out.get('cambio_transformador') or {}).get('costo_unitario') and (out.get('elevador') or {}).get('costo_unitario'):
        out['cambio_transformador'] = {**out['elevador'], 'unidad': 'MVA',
                                       'origen': 'deducido del MVA del elevador, por confirmar'}
    # 042:RF-178: el transformador nuevo de la SET, por MVA instalado como el elevador, si el libro, el SICODI y el perfil
    # no lo traen; por confirmar.
    if not (out.get('transformador_set') or {}).get('costo_unitario') and (out.get('elevador') or {}).get('costo_unitario'):
        out['transformador_set'] = {**out['elevador'], 'unidad': 'MVA',
                                    'origen': 'deducido del MVA del elevador, por confirmar'}
    return out


@dataclass(frozen=True)
class ParametrosDeCostos:
    """114:RF-99: lo que :func:`costos_de_alternativas` lee de :class:`Parametros`, sin el resto.

    Los agentes de obras (``presentacion/web/agente_sombra.py``) costean con la misma cadena que la escalera, pero no
    arman sus parámetros enteros: esos piden el tipo de cambio de los precios de pérdidas, que escribe el operador en la
    web al lanzar la escalera."""

    escala_capex: float | None
    moneda: str
    costos_unitarios: Mapping[str, float]
    factor_terna_sin_capex: float


def parametros_de_costos(perfil: Mapping[str, Any]) -> ParametrosDeCostos:
    """114:RF-99: los cuatro campos de costos de :func:`parametros`, leídos igual del perfil."""
    esc = perfil.get('escalera') or {}
    return ParametrosDeCostos(
        escala_capex=_opcional(esc.get('escala_capex')), moneda=str(esc.get('moneda') or ''),
        costos_unitarios={k: float(v) for k, v in (esc.get('costos_unitarios') or {}).items() if v is not None},
        factor_terna_sin_capex=_factor_terna(esc.get('factor_terna_sin_capex')))


def reglas_de_obras(perfil: Mapping[str, Any]) -> dict[str, Any]:
    """114:RF-99 a RF-101: las reglas de la escalera que fijan sus obras, leídas del perfil como en :func:`parametros`:
    el largo del regulador (``None`` con ``escalera.con_regulador: false``), el margen de las obras de línea y el de la
    unidad del regulador, las tolerancias de «nada peor que en Sin proyecto» y el tope de módulos de banco."""
    esc = perfil.get('escalera') or {}
    plan = perfil.get('planificacion') or {}
    con_regulador = bool(esc.get('con_regulador', True))
    margen = (margen_sin_tasa(plan.get('factor_seguridad_set_sin_tasa'), plan.get('factor_seguridad_set'))
              if plan.get('factor_seguridad_set_sin_tasa') is not None or plan.get('factor_seguridad_set') is not None
              else None)
    return {'regulador_min_km': (float(15.0 if esc.get('regulador_min_km') is None else esc['regulador_min_km'])
                                 if con_regulador else None),
            'factor_seguridad_obras': float(esc.get('factor_seguridad_obras') or FACTOR_SEGURIDAD_OBRAS),
            'margen_sin_tasa': margen,
            'tolerancia_pu': float(esc.get('tolerancia_pu') or 0.0),
            'tolerancia_carga_pct': float(esc.get('tolerancia_carga_pct') or 0.0),
            'modulos_max': None if esc.get('modulos_max') is None else int(esc['modulos_max'])}


# --------------------------------------------------------------------------- variantes
@dataclass
class Variante:
    """Una combinación de obras de la escalera, con lo que hace falta para costearla."""
    nombre: str
    escalones: tuple[str, ...]
    obras: list[dict[str, Any]]
    cantidades: dict[str, float] = field(default_factory=dict)       # escalón → unidades o km
    #: 073:RF-20: un módulo más de los que admite el valle: se mide para dejar constancia, sin combinar.
    solo_evidencia: bool = False
    #: 094:RF-13, RF-14: en los bancos según el perfil, el perfil completo antes y después de la propuesta.
    perfil: dict[str, Any] | None = None
    #: 098:RF-31: en cuántos caminos de cargas va su obra de línea, si junta varios; 0, la de siempre (un camino).
    caminos: int = 0
    #: 114:RF-138: la familia y la versión del modelo que la propuso; ``None``, la de la regla de la escalera.
    procedencia: dict[str, Any] | None = None


def trifasico(t: Mapping[str, Any]) -> bool:
    """042:RF-140: el tramo es de tres fases; sin el dato de la lectura (``fases``), se supone que sí.

    NJA202 (2026-12-04): la sección y el conductor de la terna cambiaban el tipo de los 23 tramos monofásicos y los 3
    bifásicos del camino de 98 km a uno trifásico y el flujo de «Con proyecto» no convergía en las 9 variantes."""
    try:
        return int(t.get('fases') or 3) >= 3
    except (TypeError, ValueError):
        return True


def _troncal_hasta(troncal: Sequence[Mapping[str, Any]], i: int) -> list[Mapping[str, Any]]:
    return list(troncal[:i + 1])


def _km(tramos) -> float:
    return sum(float(t.get('largo_m') or 0) for t in tramos) / 1000


def _nodos(tramos) -> list[dict[str, Any]]:
    """063:RF-31: cada tramo de una obra con su nodo de inicio y su nodo final, de la cabecera a
    la cola; sin esos datos (una lectura anterior), solo el tramo."""
    return [{'tramo': t['nombre'], 'desde': t.get('desde'), 'hasta': t.get('hasta')} for t in tramos]


def ubicacion(obra: Mapping[str, Any]) -> str:
    """Dónde va la obra en la red de media tensión, en una frase (063:RF-31).

    SM298 (2026-11-01, usuario): «en el cambio de tramos de cable y la ubicación de bancos deben
    indicarse los nodos de inicio y el nodo de MT donde se ubica el banco y los tramos».
    """
    if obra.get('clase') == 'condensador':
        return f"banco de {float(obra.get('q_kvar') or 0):g} kvar en el nodo de MT {obra.get('barra')}"
    nodos = list(obra.get('nodos') or [])
    que = (f"sección {(obra.get('tipo') or {}).get('nombre', '')}" if obra.get('clase') == 'seccion'
           else str(obra.get('clase') or 'obra'))
    if nodos and nodos[0].get('desde') and nodos[-1].get('hasta'):
        return (f"{que} desde el nodo {nodos[0]['desde']} hasta el nodo {nodos[-1]['hasta']} "
                f"({len(nodos)} tramos: " + ', '.join(
                    f"{n['tramo']} {n.get('desde') or '?'}→{n.get('hasta') or '?'}" for n in nodos) + ')')
    return f"{que} en los tramos " + ', '.join(str(t) for t in obra.get('tramos') or [])


def _bancos_en(alim, barras, banco_kvar, n: int, solo_evidencia: bool = False) -> Variante:
    # 063:RF-31: la barra del banco es el nodo de MT existente donde se instala.
    obras = [{'clase': 'condensador', 'alimentador': alim, 'casos': [CON_PROYECTO], 'barra': b,
              'q_kvar': float(banco_kvar) * n, 'escalones': n} for b in barras]
    return Variante(f'bancos {n}×{banco_kvar:g} kvar', ('bancos',), obras, {'bancos': float(len(barras) * n)},
                    solo_evidencia)


def _escalon_bancos(alim, barras, banco_kvar, modulos: int) -> list[Variante]:
    if not barras or not banco_kvar:
        return []
    return [_bancos_en(alim, barras, banco_kvar, n) for n in range(1, int(modulos) + 1)]


#: 042:RF-128: cuántos puntos de la troncal se miden para el banco (los de mayor reducción de pérdidas).
PUNTOS_DE_BANCO = 2


def barras_de_banco_en_troncal(troncal: Sequence[Mapping[str, Any]], q_kvar: float, kv: float,
                               n: int = PUNTOS_DE_BANCO) -> list[str]:
    """042:RF-128: las ``n`` barras trifásicas de la troncal donde un banco de ``q_kvar`` más reduce las pérdidas.

    Sensibilidad de las pérdidas al banco (Grainger y Lee, 1981): un banco de Qc en la barra k reduce las pérdidas en
    ΔP(k) = Σ_{i ≤ k} R_i · (2 · Q_i · Qc − Qc²) / V², con R_i la resistencia del tramo i de la troncal y Q_i la
    reactiva que lleva en el flujo (los dos los da la lectura de DIgSILENT). Con la reactiva repartida, el mejor punto
    queda hacia los dos tercios; con una carga reactiva concentrada, junto a ella. Nunca en la barra de una carga nueva
    (usuario, 2026-12-01: «el banco tiene que ser en la troncal, no me sirve donde la carga»), ni en una barra que no es
    trifásica (RF-122), ni en la de una SED (022:RF-148), ni en una que solo existe con la carga nueva (``NODE_T_``). Sin la impedancia ni la reactiva de
    la troncal (una lectura anterior), la barra a dos tercios de la troncal.
    """
    tramos = [x for x in troncal if x.get('hasta')]
    if not tramos:
        return []
    if not all(x.get('r_ohm') is not None and x.get('q_kvar') is not None for x in tramos):
        nodo = nodo_a_dos_tercios(tramos)
        return [nodo] if nodo else []
    v2 = max(float(kv), 1e-6) ** 2
    acumulado, puntos = 0.0, []
    for x in tramos:
        acumulado += float(x['r_ohm']) * (2 * float(x['q_kvar']) * q_kvar - q_kvar * q_kvar) / v2
        barra = str(x['hasta'])
        if barra.startswith('NODE_T_') or x.get('hasta_trifasica') is False or x.get('hasta_en_sed'):
            continue
        puntos.append((acumulado, barra))
    mejores = [b for d, b in sorted(puntos, key=lambda p_: (-p_[0], p_[1])) if d > 0]
    return mejores[:max(int(n), 1)]


def nodo_a_dos_tercios(tramos: Sequence[Mapping[str, Any]]) -> str | None:
    """042:RF-37: la barra existente más cercana a 2/3 del camino; la de una carga nueva solo existe con ella."""
    total = _km(tramos)
    if total <= 0:
        return None
    acumulado, mejor = 0.0, None
    for t in tramos:
        acumulado += float(t.get('largo_m') or 0.0) / 1000.0
        hasta = str(t.get('hasta') or '')
        if hasta and not hasta.startswith('NODE_T_') and not t.get('hasta_en_sed'):
            distancia = abs(acumulado - 2.0 * total / 3.0)
            if mejor is None or distancia < mejor[0]:
                mejor = (distancia, hasta)
    return mejor[1] if mejor else None


def puntos_de_regulador(camino: Sequence[Mapping[str, Any]], tension_min: float) -> list[int]:
    """042:RF-47: dónde rinde el regulador en el camino de una carga, por su tensión medida.

    En el último tramo que sale con la tensión dentro del límite, y a mitad de la caída hasta ese punto: más arriba lleva más
    corriente; más abajo ya hay barras fuera. Nunca el primero, que sale de la cabecera. Sin caída fuera de límites, ninguno.
    """
    def tension(t) -> float | None:
        u = (t.get('u') or {}).get(t.get('hasta'))
        return float(u) if u is not None else None

    tensiones = [tension(t) for t in camino]
    primero = next((i for i, u in enumerate(tensiones) if u is not None and u < tension_min), None)
    if primero is None or primero == 0:
        return [] if primero is None else [1] if len(camino) > 1 else []
    inicio = next((u for u in tensiones if u is not None), tension_min)
    objetivo = (inicio + tension_min) / 2
    medio = next((i for i, u in enumerate(tensiones) if u is not None and u < objetivo), primero)
    return sorted({max(1, primero), max(1, min(medio, primero))} & set(range(1, len(camino))))


def _regulador_en(alim, t, unidad, p: Parametros) -> Variante:
    obra = {'clase': 'regulador', 'alimentador': alim, 'casos': [CON_PROYECTO], 'tramo': t['nombre'],
            'consigna_pu': p.consigna_regulador_pu, 'rango_pct': 10.0, 'pasos': 16,
            'tipo': {'nombre': unidad.nombre, 'clase': 'TypVoltreg', 'origen': 'otro', 'proyecto': BIBLIOTECA_TIPOS}}
    return Variante(f"regulador {unidad.corriente_a:g} A en {t['nombre']}", ('regulador',), [obra], {'regulador': 1.0})


def regulador_en_tramo(alim, kv, t: Mapping[str, Any], p: Parametros) -> Variante | None:
    """087:RF-92: el regulador en el tramo ``t``, con la unidad que lleva su corriente bajo el límite de planeamiento
    (042:RF-71, como en :func:`_reguladores_en_caminos`); ``None`` si el tramo no da corriente o ninguna unidad la lleva."""
    if t.get('corriente_a') is None:
        return None
    try:
        unidades_para(kv)
    except CatalogoError:
        return None
    corriente = p.factor_sin_tasa * float(t['corriente_a']) / max(p.cargabilidad_max_pct / 100.0, 0.01)
    unidad = unidad_para_corriente(kv, corriente)
    return _regulador_en(alim, t, unidad, p) if unidad is not None else None


def _reguladores_en_caminos(alim, kv, caminos, p: Parametros, avisos) -> list[Variante]:
    """042:RF-47: en los puntos de cada camino, con la unidad que lleva su corriente bajo el límite de planeamiento."""
    out: dict[str, Variante] = {}
    for camino in sorted(caminos, key=_km, reverse=True):
        for i in puntos_de_regulador(camino, p.tension_min_pu):
            t = camino[i]
            # 042:RF-71: con el margen, como el elevador.
            corriente = p.factor_sin_tasa * float(t.get('corriente_a') or 0.0) / max(p.cargabilidad_max_pct / 100.0, 0.01)
            unidad = unidad_para_corriente(kv, corriente)
            if unidad is None:
                avisos.append(f"{alim}: ningún regulador del catálogo lleva {corriente:.0f} A en {t['nombre']}.")
                continue
            out.setdefault(t['nombre'], _regulador_en(alim, t, unidad, p))
    return list(out.values())


def _escalon_regulador(alim, kv, troncal, fuera_desde, p: Parametros, avisos, caminos=()) -> list[Variante]:
    """042:RF-47 en el camino de cada carga si se conoce su tensión; si no, hasta tres sitios en la troncal, antes de la
    primera barra fuera de límites, con la unidad más chica que lleva la corriente del tramo (RF-60)."""
    try:
        unidades_para(kv)
    except CatalogoError as exc:
        avisos.append(f'{alim}: {exc}; no hay escalón de regulador.')
        return []
    en_caminos = _reguladores_en_caminos(alim, kv, caminos, p, avisos)
    if en_caminos:
        return en_caminos
    hasta = len(troncal) if fuera_desde is None else max(0, int(fuera_desde))
    candidatos = []
    for i, t in enumerate(troncal[:hasta]):
        corriente = t.get('corriente_a')
        if corriente is None:
            continue
        unidad = unidad_para_corriente(kv, p.factor_sin_tasa * float(corriente))       # 042:RF-71
        if unidad is not None:
            candidatos.append((i, t, unidad))
    if not candidatos:
        avisos.append(f'{alim}: ningún tramo de la troncal antes de la caída lleva una corriente '
                      'que admita un regulador del catálogo; no hay escalón de regulador.')
        return []
    elegidos = sorted({candidatos[min(len(candidatos) - 1, int(f * len(candidatos)))][0]
                       for f in (1 / 3, 1 / 2, 2 / 3)})
    out = []
    for i in elegidos:
        _, t, unidad = next(c for c in candidatos if c[0] == i)
        obra = {'clase': 'regulador', 'alimentador': alim, 'casos': [CON_PROYECTO], 'tramo': t['nombre'],
                'consigna_pu': p.consigna_regulador_pu, 'rango_pct': 10.0, 'pasos': 16,
                'tipo': {'nombre': unidad.nombre, 'clase': 'TypVoltreg', 'origen': 'otro',
                         'proyecto': BIBLIOTECA_TIPOS}}
        out.append(Variante(f"regulador {unidad.corriente_a:g} A en {t['nombre']}", ('regulador',),
                            [obra], {'regulador': 1.0}))
    return out


def camino_electrico(tramos: Sequence[Mapping[str, Any]], origen: str, destino: str) -> list[dict]:
    """Los tramos de ``origen`` a ``destino`` por la red (``desde``, ``hasta``), en orden (063:RF-32).

    El camino más corto en número de tramos, sin pasar dos veces por una barra; vacío si no hay.
    <código> (2026-11-01): <sitio> cuelga de un ramal a 17,08 km de la cabecera, no de la troncal más
    larga a 10,32 km donde la ponía la cercanía GPS; las obras se probaban donde no hacía falta.
    """
    from collections import defaultdict, deque

    ady: dict[str, list[tuple[str, Mapping[str, Any]]]] = defaultdict(list)
    for t in tramos:
        ady[str(t['desde'])].append((str(t['hasta']), t))
        ady[str(t['hasta'])].append((str(t['desde']), t))
    previo: dict[str, tuple[str, Mapping[str, Any]] | None] = {origen: None}
    cola = deque([origen])
    while cola and destino not in previo:
        n = cola.popleft()
        for m, t in sorted(ady[n], key=lambda x: str(x[1].get('nombre'))):
            if m not in previo:
                previo[m] = (n, t)
                cola.append(m)
    if destino not in previo:
        return []
    out, n = [], destino
    while previo[n] is not None:
        a, t = previo[n]
        out.append({**t, 'desde': a, 'hasta': n})
        n = a
    return out[::-1]


def solo_lineas(camino: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """042:RF-44: del camino eléctrico, los tramos que pueden llevar obra: un acoplador conecta, pero no se refuerza."""
    return [t for t in camino if not t.get('puente')]


def _caminos(troncal, cargas) -> list[list[Mapping[str, Any]]]:
    """Por carga, los tramos donde van sección y terna: su camino eléctrico si la lectura lo da
    (063:RF-32); si no, la troncal hasta su índice (025:RF-44). Sin repetir caminos."""
    vistos, out = set(), []
    for c in cargas:
        tramos = list(c.get('camino') or [])
        if not tramos and c.get('indice_troncal') is not None:
            tramos = _troncal_hasta(troncal, int(c['indice_troncal']))
        clave = tuple(t['nombre'] for t in tramos)
        if tramos and clave not in vistos:
            vistos.add(clave)
            out.append(tramos)
    return out


def _ref_de(tipo: Mapping[str, Any]) -> dict[str, Any]:
    """La referencia de un tipo de línea leído, como la pide una obra (``obras_pf.TipoRef``)."""
    return {'nombre': tipo['nombre'], 'clase': 'TypLne', 'origen': tipo.get('origen') or 'proyecto',
            'proyecto': tipo.get('proyecto') or ''}


def _amperios(tipo: Mapping[str, Any] | None) -> float:
    return float(((tipo or {}).get('datos') or {}).get('sline') or 0.0) * 1000


def tipos_de_terna(tipos: Sequence[Mapping[str, Any]], kv: float, p: Parametros) -> dict[str, Mapping[str, Any]] | None:
    """042:RF-98, RF-100: el tipo de la biblioteca de cada código de ``escalera.conductor_terna``; ``None`` sin la clave.

    De los de ese código, el de la tensión más cercana a la del alimentador (el de ficha, si lo hay, RF-27): la
    simulación lo copia a la tensión del alimentador si hace falta (011:RF-79). Uno que no está no se supone.
    """
    if not p.conductor_terna:
        return None
    out: dict[str, Mapping[str, Any]] = {}
    for clase, codigo in p.conductor_terna.items():
        lineas = [t for t in tipos if t.get('clase', 'TypLne') == 'TypLne' and _amperios(t) > 0]
        hallados = normalizados(lineas, (codigo,))
        if hallados:
            out[clase] = min(hallados, key=lambda t: (abs(float((t.get('datos') or {}).get('uline') or 0.0) - kv),
                                                      str(t['nombre'])))
    return out


def escalera_de_terna(tipos: Sequence[Mapping[str, Any]], kv: float, p: Parametros,
                      corriente_a: float | None = None) -> list[dict[str, Mapping[str, Any]]] | None:
    """042:RF-127: los conductores de la terna nueva, de menor a mayor calibre: los aéreos de las secciones normalizadas
    de la empresa (los dos circuitos con el mismo), con el cable del perfil (``escalera.conductor_terna``).

    Hasta el 2026-12-01 la terna iba siempre en 120 mm²; el usuario pidió para ella la misma escalera que para la sección
    (50, 70, 120 y 240 mm²). Con ``corriente_a``, solo los calibres cuyos dos circuitos llevan esa corriente con el margen
    de las obras. Sin ``escalera.conductor_terna``, ``None``: la terna se añade del tipo de cada tramo (RF-99).
    """
    base = tipos_de_terna(tipos, kv, p)
    if base is None:
        return None
    lineas = [t for t in tipos if t.get('clase', 'TypLne') == 'TypLne' and _amperios(t) > 0
              and (t.get('datos') or {}).get('cohl_') == 1]
    por_codigo: dict[str, Mapping[str, Any]] = {}
    for codigo in p.secciones:
        hallados = normalizados(lineas, (codigo,))
        if hallados:
            por_codigo[codigo] = min(hallados, key=lambda x: (abs(float((x.get('datos') or {}).get('uline') or 0.0)
                                                                     - kv), str(x['nombre'])))
    aereos = sorted(por_codigo.values(), key=lambda x: (_amperios(x), str(x['nombre'])))
    if corriente_a is not None:
        necesaria = float(corriente_a) * max(float(p.factor_seguridad_obras), 1.0)
        aereos = [x for x in aereos if 2 * _amperios(x) >= necesaria]
    if not aereos:
        return [base]
    return [{**base, 'aereo': x} for x in aereos]


def obra_terna(alim: str, tramos: Sequence[Mapping[str, Any]], ternas: Mapping[str, Any] | None,
               de_terna: Mapping[str, Mapping[str, Any]] | None, avisos: list[str] | None = None) -> tuple[dict[str, Any], float]:
    """Una terna más en ``tramos``: la obra y los km de los tramos cuyo conductor cambia (042:RF-98 a RF-100, RF-103).

    Usuario (2026-11-07), tras PE192: «la nueva terna debe ser en 120 mm², ambas ternas». Con el conductor del perfil,
    el tramo más delgado pasa a él y la terna nueva es del mismo tipo; el que ya lleva igual o más corriente añade la
    terna de su tipo. ``ternas``: ``planificacion.ternas_subterraneas`` (084:RF-16). ``cambia_tipo`` es lo que el oráculo mide (RF-104); en DIgSILENT lo decide la simulación con los
    tipos leídos (``obras_pf._terna``), con la misma regla.
    """
    avisos = avisos if avisos is not None else []
    obra: dict[str, Any] = {'clase': 'terna', 'alimentador': alim, 'casos': [CON_PROYECTO],
                            'tramos': [t['nombre'] for t in tramos], 'nodos': _nodos(tramos)}

    def avisar(texto: str) -> None:
        if texto not in avisos:
            avisos.append(texto)

    if de_terna is None:
        avisar(f'{alim}: el perfil no da escalera.conductor_terna: la terna se añade del mismo tipo de cada tramo.')
        return {**obra, **capacidad_de_tramos(tramos, ternas)}, 0.0
    for clave, clase in (('tipo', 'aereo'), ('tipo_cable', 'cable')):
        if de_terna.get(clase) is not None:
            obra[clave] = _ref_de(de_terna[clase])
    cambia: dict[str, str] = {}
    for t in tramos:
        clase = 'cable' if t.get('cable') else 'aereo'
        tipo = de_terna.get(clase)
        if tipo is None:
            avisar(f"{alim}: sin el conductor {clase} de escalera.conductor_terna en la biblioteca, la terna de "
                   f"{t['nombre']} se añade de su mismo tipo.")
        elif not trifasico(t):
            continue                       # 042:RF-140: una o dos fases: la terna se añade de su tipo, sin cambiarlo
        elif not t.get('inom_a'):
            continue                       # sin su conductor leído, lo decide la simulación con el de DIgSILENT (RF-99)
        elif float(t['inom_a']) < _amperios(tipo):
            cambia[str(t['nombre'])] = str(tipo['nombre'])
        else:
            # 042:RF-99: «solo una terna debe ser 240 mm²»: un tramo que ya es de 240 añade la de su tipo, y se dice.
            avisar(f"{alim}: {t['nombre']} ya lleva igual o más corriente que {tipo['nombre']}: la terna se añade de "
                   'su mismo tipo.')
    # 084:RF-16: la capacidad del fabricante es la del conductor con que queda el cable, no la del que tenía.
    obra.update(capacidad_de_tramos([{**t, 'tipo': cambia.get(str(t['nombre']), t.get('tipo'))} for t in tramos], ternas))
    if cambia:
        obra['cambia_tipo'] = cambia
    return obra, _km([t for t in tramos if str(t['nombre']) in cambia])


def _variante_terna(alim, tramos, p: Parametros, de_terna, avisos) -> Variante:
    obra, km_cambia = obra_terna(alim, tramos, p.ternas, de_terna, avisos)
    nombre = f"terna hasta {tramos[-1]['nombre']} ({_km(tramos):.2f} km)"
    if de_terna and (obra.get('tipo') or obra.get('tipo_cable')):
        nombre += ' en ' + ' y '.join(str(obra[k]['nombre']) for k in ('tipo', 'tipo_cable') if obra.get(k))
    # 042:RF-103: el conductor existente que cambia cuesta como un cambio de sección de esos tramos.
    return Variante(nombre, ('terna',), [obra], {'terna': _km(tramos), **({'seccion': km_cambia} if km_cambia else {})})


#: 098:RF-31: obras de línea por camino que se combinan entre caminos (la terna y las dos secciones mayores), los
#: caminos como mucho, y los escalones de bancos con que se combinan.
MAX_CAMINOS = 3


def _opciones_de_camino(kv, tramos, tipos, factor: float = 1.0, ternas_de=None) -> list[tuple[str, Any]]:
    """Por camino: la terna y cada sección que lleva su corriente, de la menor a la mayor (042:RF-126).

    Antes, las dos mayores (``aptos[-2:]``): con varios caminos la sección saltaba a 120 o 240 mm² sin medir las menores,
    y en LL202 (2026-12-01) se aplicó un regulador que no aguantaba el periodo sin haber probado los calibres intermedios.
    """
    corrientes = [float(t['corriente_a']) for t in tramos if t.get('corriente_a') is not None]
    aptos = conductores_aptos(tipos, kv, max(corrientes) if corrientes else None, factor)
    # 042:RF-127: la terna también por calibres, si el perfil da su conductor; si no, del tipo de cada tramo.
    ternas = ternas_de(max(corrientes) if corrientes else None) if ternas_de else None
    return [('terna', de) for de in (ternas or [None])] + [('seccion', t) for t in aptos]


def _por_varios_caminos(alim, kv, caminos, tipos, p: Parametros, de_terna, avisos, ternas_de=None) -> list[Variante]:
    """098:RF-31: la mejor obra de línea de cada camino a la vez: CA191 (2026-11-07) tenía la cola de CH_23 y la rama
    de CH_10 y CH_18 fuera de límites, y ninguna variante juntaba la obra de las dos.

    Cada tramo queda una vez: el de la troncal común lleva el conductor mayor de los caminos que pasan por él (una
    terna duplica su corriente, una sección la cambia a la del conductor nuevo).
    """
    if len(caminos) < 2:
        return []
    usados = sorted(caminos, key=lambda c: -_km(c))[:MAX_CAMINOS]
    if len(caminos) > MAX_CAMINOS and avisos is not None:
        avisos.append(f'{alim}: {len(caminos)} caminos con cargas; las obras de varios caminos juntan los {MAX_CAMINOS} más '
                      'largos.')
    out = []
    for eleccion in itertools.product(*(_opciones_de_camino(kv, c, tipos, p.factor_seguridad_obras, ternas_de)
                                        for c in usados)):
        por_tramo: dict[str, tuple[float, str, Any, Mapping[str, Any]]] = {}
        for (clase, tipo), tramos in zip(eleccion, usados, strict=True):
            for t in tramos:
                inom = float(t.get('inom_a') or 0.0)
                if clase == 'terna':
                    # 042:RF-127: con el conductor de su calibre, los dos circuitos llevan el doble de él.
                    nuevo = _amperios((tipo or {}).get('aereo')) if tipo else 0.0
                    fuerza = 2 * max(inom, nuevo)
                else:
                    fuerza = float(tipo['datos']['sline']) * 1000
                # 042:RF-126: con tolerancia: 50 mm² de 110,00000000000001 A no es mayor que un tramo de 110 A.
                if clase == 'seccion' and inom and fuerza <= inom * (1 + 1e-9):
                    continue                                   # ya es de esa sección o mayor (063:RF-30)
                actual = por_tramo.get(t['nombre'])
                if actual is None or fuerza > actual[0]:
                    por_tramo[t['nombre']] = (fuerza, clase, tipo, t)
        if not por_tramo:
            continue
        obras, cantidades, partes = [], {}, []
        por_calibre: dict[str, tuple[Any, list]] = {}
        for _f, clase, tipo, t in por_tramo.values():
            if clase == 'terna':
                clave = str(((tipo or {}).get('aereo') or {}).get('nombre') or '')
                por_calibre.setdefault(clave, (tipo if tipo is not None else de_terna, []))[1].append(t)
        for _clave, (de, ternas) in sorted(por_calibre.items()):
            v = _variante_terna(alim, ternas, p, de, avisos)
            obras += v.obras
            for k, x in v.cantidades.items():
                cantidades[k] = cantidades.get(k, 0.0) + x
            partes.append(f'terna en {len(ternas)} tramos ({_km(ternas):.2f} km)'
                          + (f" en {de['aereo']['nombre']}" if de and de.get('aereo') else ''))
        por_tipo: dict[str, list] = {}
        for _f, clase, tipo, t in por_tramo.values():
            if clase == 'seccion':
                por_tipo.setdefault(tipo['nombre'], [tipo, []])[1].append(t)
        for nombre, (tipo, tramos) in sorted(por_tipo.items()):
            obras.append({'clase': 'seccion', 'alimentador': alim, 'casos': [CON_PROYECTO],
                          'tramos': [t['nombre'] for t in tramos], 'tipo': _ref_de(tipo), 'nodos': _nodos(tramos)})
            cantidades['seccion'] = cantidades.get('seccion', 0.0) + _km(tramos)
            partes.append(f'sección {nombre} en {len(tramos)} tramos ({_km(tramos):.2f} km)')
        escalones = tuple(e for e, c in (('terna', 'terna'), ('seccion', 'seccion')) if any(o['clase'] == c for o in obras))
        out.append(Variante(f"{' + '.join(partes)} en {len(usados)} caminos", escalones, obras, cantidades,
                            caminos=len(usados)))
    return out


def _escalon_terna(alim, troncal, cargas, p: Parametros, de_terna=None, avisos=None, ternas_de=None) -> list[Variante]:
    """063:RF-32: una terna por camino; 042:RF-127: con cada calibre de la escalera de la terna, del menor al mayor."""
    out = []
    for tramos in _caminos(troncal, cargas):
        corrientes = [float(t['corriente_a']) for t in tramos if t.get('corriente_a') is not None]
        for de in ((ternas_de(max(corrientes) if corrientes else None) if ternas_de else None) or [de_terna]):
            out.append(_variante_terna(alim, tramos, p, de, avisos))
    return out


def secciones_aptas(tipos, kv: float, corriente_a: float | None, p: Parametros) -> list[Mapping[str, Any]]:
    """042:RF-97: los conductores de un solo circuito que se prueban: los normalizados del perfil, hasta el mayor.

    <código> (2026-11-07): el escalón de sección llega hasta 240 mm² en una distribuidora real porque es el mayor de su lista;
    la búsqueda del oráculo (087) tomaba todos los de la tensión y podía proponer uno que la empresa no instala.
    """
    return conductores_aptos(normalizados(tipos, p.secciones), kv, corriente_a, p.factor_seguridad_obras)


def doble_con_seccion(v: Variante) -> bool:
    """042:RF-102: una sección y una terna sobre el mismo tramo, el doble circuito del conductor nuevo."""
    seccion = {t for o in v.obras if o.get('clase') == 'seccion' for t in o.get('tramos') or ()}
    return any(t in seccion for o in v.obras if o.get('clase') == 'terna' for t in o.get('tramos') or ())


def normalizados(tipos, secciones: Sequence[str]) -> list[Mapping[str, Any]]:
    """042:RF-27: solo los conductores normalizados, uno por código (el de ficha si existe); sin lista, todos."""
    if not secciones:
        return list(tipos)
    por_codigo: dict[tuple, Mapping[str, Any]] = {}
    for t in tipos:
        nombre = str(t.get('nombre') or '')
        codigo = next((s for s in secciones if nombre.upper().startswith(s.upper())), None)
        if codigo is None:
            continue
        clave = (codigo, round(float((t.get('datos') or {}).get('uline') or 0), 1))
        if clave not in por_codigo or nombre.upper().endswith('_FICHA'):
            por_codigo[clave] = t
    return list(por_codigo.values())


#: 042:RF-118: cuántos puntos críticos (las barras de media con la tensión más baja) se informan por alternativa.
PUNTOS_CRITICOS = 5


def puntos_criticos(con_obra: Mapping[str, float | None], sin_obra: Mapping[str, float | None] | None = None,
                    n: int = PUNTOS_CRITICOS, u_min: float | None = None,
                    u_max: float | None = None) -> list[dict[str, Any]]:
    """042:RF-118: las ``n`` barras de media con la tensión más baja, con su caída y su tensión sin la obra.

    Usuario (2026-11-30, LL202): las obras «tienen que ver las caídas de tensión en los puntos más críticos»; la
    escalera guardaba solo la mínima de media. La caída es ``(1 − u)·100`` % de la nominal. Con ``u_min`` y ``u_max``
    (los límites de la norma del perfil) cada punto dice si queda dentro: el usuario pidió que los puntos críticos
    estén «solo dentro de lo permitido de la norma»."""
    validas = sorted(((str(b), float(u)) for b, u in (con_obra or {}).items() if u is not None), key=lambda x: (x[1], x[0]))
    sin = sin_obra or {}
    def en_norma(u: float) -> bool | None:
        if u_min is None and u_max is None:
            return None
        return (u_min is None or u >= u_min) and (u_max is None or u <= u_max)
    return [{'barra': b, 'u_pu': round(u, 4), 'caida_pct': round((1.0 - u) * 100.0, 2),
             'u_sin_obra_pu': None if sin.get(b) is None else round(float(sin[b]), 4), 'en_norma': en_norma(u)}
            for b, u in validas[:max(0, n)]]


def conductores_aptos(tipos, kv, corriente_a, factor: float = 1.0) -> list[Mapping[str, Any]]:
    """Aéreos de la tensión del alimentador (±10 %) que llevan ``factor`` veces la corriente, de menor a mayor
    (042:RF-117: ``factor`` es el margen de seguridad de las obras)."""
    corriente_a = None if corriente_a is None else float(corriente_a) * max(float(factor), 1.0)
    out = []
    for t in tipos:
        d = t.get('datos') or {}
        uline, sline = d.get('uline'), d.get('sline')
        if t.get('clase') != 'TypLne' or d.get('cohl_') != 1 or not isinstance(uline, (int, float)):
            continue
        if not isinstance(sline, (int, float)) or abs(float(uline) - kv) > 0.1 * kv:
            continue
        if corriente_a is None or float(sline) * 1000 >= corriente_a:
            out.append(t)
    return sorted(out, key=lambda t: (t['datos']['sline'], t['nombre']))


def _escalon_seccion(alim, kv, troncal, cargas, tipos, avisos, factor: float = 1.0) -> list[Variante]:
    out = []
    for tramos in _caminos(troncal, cargas):                               # 063:RF-32
        # 063:RF-30: cada conductor cambia solo los tramos más delgados que él, y tiene que llevar
        # su corriente; por eso aquí se piden todos los de la tensión, sin filtrar por la corriente
        # del tramo más cargado del camino (que ya es de mayor sección).
        delgados = [t for t in tramos if t.get('inom_a') is not None]
        corrientes = [float(t['corriente_a']) for t in tramos if t.get('corriente_a') is not None]
        aptos = conductores_aptos(tipos, kv, None if delgados else (max(corrientes) if corrientes else None), factor)
        if not aptos:
            avisos.append(f"{alim}: ningún conductor aéreo de {kv:g} kV lleva la corriente hasta "
                          f"{tramos[-1]['nombre']}; no hay escalón de sección allí.")
            continue
        # 063:RF-27: todas las aptas, de menor a mayor: se sube de sección en sección y se queda
        # la menor que cumple (antes, las dos primeras; SM298 saltaba a AA 120 mm²).
        for tipo in aptos:
            ref = {'nombre': tipo['nombre'], 'clase': 'TypLne', 'origen': tipo.get('origen') or 'proyecto',
                   'proyecto': tipo.get('proyecto') or ''}
            # 063:RF-30: solo los tramos de menor corriente nominal que la del conductor nuevo; los
            # de igual o mayor sección se quedan. Sin el dato del tramo (una lectura anterior), todos.
            nueva_a = float(tipo['datos']['sline']) * 1000
            # 042:RF-140: solo los de tres fases; los monofásicos y bifásicos de cola conservan su tipo.
            cambian = [t for t in tramos if trifasico(t)
                       and (t.get('inom_a') is None or float(t['inom_a']) < nueva_a * (1 - 1e-9))]
            if not cambian or any(float(t.get('corriente_a') or 0) > nueva_a for t in cambian):
                continue
            out.append(Variante(f"sección {tipo['nombre']} en {len(cambian)} tramos hasta {tramos[-1]['nombre']} "
                                f"({_km(cambian):.2f} km)",
                                ('seccion',),
                                [{'clase': 'seccion', 'alimentador': alim, 'casos': [CON_PROYECTO],
                                  'tramos': [t['nombre'] for t in cambian], 'tipo': ref,
                                  'nodos': _nodos(cambian)}],
                                {'seccion': _km(cambian)}))
        out += _secciones_escalonadas(alim, tramos, aptos)
    return out


#: 042:RF-197: dónde se corta el camino entre la sección mayor (desde la cabecera) y la menor (hasta la carga), por su km.
CORTES_ESCALONADA = (1 / 3, 2 / 3)


def _secciones_escalonadas(alim: str, tramos: Sequence[Mapping[str, Any]],
                           aptos: Sequence[Mapping[str, Any]]) -> list[Variante]:
    """042:RF-197: en un camino, una sección mayor desde la cabecera hasta un tramo y otra menor desde allí hasta la carga.

    Usuario (Chincha, 2026-12-13, CA101 y su cliente Cliente A 100-001): «el oráculo debe probar con cambio de sección
    del cable hasta cierto tramo y luego con otra sección hasta otro tramo; después ver si es necesario poner bancos o
    solo con cambio de sección se corrige la caída de tensión en la barra de media del cliente». La escalera solo probaba
    una sección para todo el camino. Cada conductor cambia solo los tramos trifásicos más delgados que él (063:RF-30,
    042:RF-140) y tiene que llevar su corriente; los bancos con estas secciones salen de las combinaciones de siempre."""
    if len(tramos) < 3 or len(aptos) < 2:
        return []

    def cortes_desde(inicio: int) -> list[int]:
        # Los cortes se miden en lo que la mayor cambia, desde el primer tramo más delgado que ella: CA101 llega en
        # 120 mm² hasta cerca de su cliente grande y cambia de sección después; medidos desde la cabecera, los cortes caían en
        # la parte que ya es de 120 y la mayor no cambiaba nada.
        parte = tramos[inicio:]
        total = _km(parte)
        if total <= 0:
            return []
        out = set()
        for f in CORTES_ESCALONADA:
            acumulado = 0.0
            for i, t in enumerate(parte):
                acumulado += _km([t])
                if acumulado >= f * total - 1e-9:
                    if 0 < inicio + i + 1 < len(tramos):
                        out.add(inicio + i + 1)
                    break
        return sorted(out)

    def cambian(parte, tipo):
        nueva_a = float(tipo['datos']['sline']) * 1000
        return [t for t in parte if trifasico(t)
                and (t.get('inom_a') is None or float(t['inom_a']) < nueva_a * (1 - 1e-9))]

    def lleva(parte, tipo):
        nueva_a = float(tipo['datos']['sline']) * 1000
        return not any(float(t.get('corriente_a') or 0) > nueva_a for t in parte)

    out = []
    for i, mayor in enumerate(aptos):
        for menor in aptos[:i]:
            if float(menor['datos']['sline']) >= float(mayor['datos']['sline']):
                continue
            mayor_a = float(mayor['datos']['sline']) * 1000
            inicio = next((j for j, t in enumerate(tramos) if trifasico(t) and t.get('inom_a') is not None
                           and float(t['inom_a']) < mayor_a * (1 - 1e-9)), 0)
            for k in cortes_desde(inicio):
                a, b = cambian(tramos[:k], mayor), cambian(tramos[k:], menor)
                if not a or not b or not lleva(a, mayor) or not lleva(b, menor):
                    continue
                obras = [{'clase': 'seccion', 'alimentador': alim, 'casos': [CON_PROYECTO],
                          'tramos': [t['nombre'] for t in parte], 'tipo': _ref_de(tipo), 'nodos': _nodos(parte)}
                         for parte, tipo in ((a, mayor), (b, menor))]
                out.append(Variante(f"sección {mayor['nombre']} en {len(a)} tramos hasta {tramos[k - 1]['nombre']} "
                                    f"({_km(a):.2f} km) + {menor['nombre']} en {len(b)} tramos hasta "
                                    f"{tramos[-1]['nombre']} ({_km(b):.2f} km)",
                                    ('seccion',), obras, {'seccion': _km(a) + _km(b)}))
    return out


def _ternas_que_faltan(t: Mapping[str, Any], v: Variante, capacidades: Mapping[str, float], limite: float,
                       de_terna: Mapping[str, Mapping[str, Any]] | None = None) -> int:
    """Cuántas ternas más necesita el tramo ``t`` con la variante ``v`` para quedar bajo ``limite`` (042:RF-43).

    042:RF-98: con el conductor de la terna del perfil, el tramo más delgado pasa a él, y las ternas se cuentan con
    su corriente; aun así se pone una, porque es la obra de un cable o de lo que ninguna sección resuelve (RF-94).
    """
    k = max(1, int(t.get('nlnum') or 1))
    carga = float(t['carga_pct'])
    for o in v.obras:
        nueva = capacidades.get(str((o.get('tipo') or {}).get('nombre')))
        if o.get('clase') == 'seccion' and t['nombre'] in o.get('tramos', ()) and nueva and t.get('inom_a'):
            carga *= float(t['inom_a']) / float(nueva)
    minimo = 0
    nuevo = (de_terna or {}).get('cable' if t.get('cable') else 'aereo')
    if nuevo is not None and t.get('inom_a') and float(t['inom_a']) < _amperios(nuevo):
        minimo = 1 if carga > limite else 0
        carga *= float(t['inom_a']) / _amperios(nuevo)
    pedidas = max(minimo, math.ceil(k * carga / limite - 1e-9) - k)
    ya = sum(1 for o in v.obras if o.get('clase') == 'terna' and t['nombre'] in o.get('tramos', ()))
    return max(0, pedidas - ya)


def _seccion_que_basta(t: Mapping[str, Any], aptos: Sequence[Mapping[str, Any]], limite: float) -> Mapping[str, Any] | None:
    """042:RF-94: el menor conductor aéreo normalizado que deja el tramo ``t`` bajo ``limite``; ``None`` si es cable o ninguno basta."""
    if t.get('cable') or not t.get('inom_a') or not trifasico(t):                     # 042:RF-140
        return None
    actual, carga = float(t['inom_a']), float(t['carga_pct'])
    for tipo in aptos:                                           # de menor a mayor capacidad
        nueva = float((tipo.get('datos') or {}).get('sline') or 0.0) * 1000
        if nueva > actual and carga * actual / nueva <= limite:
            return tipo
    return None


def _con_refuerzo(v: Variante, alim: str, sobrecargados, capacidades, p: Parametros,
                  aptos: Sequence[Mapping[str, Any]] = (), de_terna: Mapping[str, Mapping[str, Any]] | None = None,
                  avisos: list[str] | None = None) -> Variante:
    """La variante con el refuerzo de los tramos sobrecargados, de cualquier ramal (042:RF-43).

    042:RF-94: un tramo aéreo sin obra de la variante cambia primero de sección, a la menor normalizada que lo
    deja bajo el límite; las ternas quedan para los cables y para lo que ninguna sección resuelve. PE192
    (2026-11-06): todo refuerzo era una terna y el usuario la cambió por la sección AA120 en SEC_1091_314817.
    """
    por_tipo: dict[str, tuple[Mapping[str, Any], list]] = {}
    con_terna = []
    for t in sobrecargados:
        tocado = any(t['nombre'] in o.get('tramos', ()) for o in v.obras if o.get('clase') in ('seccion', 'terna'))
        tipo = None if tocado else _seccion_que_basta(t, aptos, p.limite_obras_pct)       # 042:RF-117
        if tipo is None:
            con_terna.append(t)
        else:
            por_tipo.setdefault(str(tipo['nombre']), (tipo, []))[1].append(t)
    obras, km_seccion = [], 0.0
    for tipo, tramos in por_tipo.values():
        ref = {'nombre': tipo['nombre'], 'clase': 'TypLne', 'origen': tipo.get('origen') or 'proyecto',
               'proyecto': tipo.get('proyecto') or ''}
        obras.append({'clase': 'seccion', 'alimentador': alim, 'casos': [CON_PROYECTO],
                      'tramos': [t['nombre'] for t in tramos], 'tipo': ref, 'nodos': _nodos(tramos)})
        km_seccion += _km(tramos)
    faltan = [(t, _ternas_que_faltan(t, v, capacidades, p.limite_obras_pct, de_terna)) for t in con_terna]   # RF-117
    km, km_por_tipo = 0.0, km_seccion
    # 042:RF-98: el conductor cambia una vez: en la primera terna del tramo, la de la variante si ya la tenía.
    con_tipo_nuevo = {t for o in v.obras if o.get('clase') == 'terna' for t in o.get('tramos') or ()}
    for i in range(1, max((m for _, m in faltan), default=0) + 1):
        tramos = [t for t, m in faltan if m >= i]
        obra, _km_cambia = obra_terna(alim, tramos, p.ternas, de_terna, avisos)
        cambia = {n: tipo for n, tipo in (obra.pop('cambia_tipo', None) or {}).items() if n not in con_tipo_nuevo}
        if cambia:
            obra['cambia_tipo'] = cambia
            km_seccion += _km([t for t in tramos if str(t['nombre']) in cambia])         # 042:RF-103
        con_tipo_nuevo |= {str(t['nombre']) for t in tramos}
        obras.append(obra)
        km += _km(tramos)
    if not obras:
        return v
    n = sum(len(ts) for _, ts in por_tipo.values()) + sum(1 for _, m in faltan if m)
    nombre = f'refuerzo de {n} tramos sobrecargados ({km + km_por_tipo:.2f} km)'
    escalones = v.escalones + (('seccion',) if por_tipo else ()) + (('terna',) if km or any(m for _, m in faltan) else ())
    cantidades = dict(v.cantidades)
    if km_seccion:
        cantidades['seccion'] = float(cantidades.get('seccion') or 0.0) + km_seccion
    if any(m for _, m in faltan):
        cantidades['terna'] = float(cantidades.get('terna') or 0.0) + km
    return Variante(f'{v.nombre} + {nombre}' if v.nombre else nombre, tuple(dict.fromkeys(escalones)),
                    v.obras + obras, cantidades, v.solo_evidencia)


def por_costo(variantes: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """042:RF-95: de menor a mayor ``costo_base``; las que no tienen costo, al final; entre iguales, el orden recibido.

    PE192 (2026-11-06): en el orden de la escalera se midieron 34 variantes en DIgSILENT antes de reunir las 3
    alternativas; medidas de la más barata a la más cara, las primeras que cumplen ya son las que se presentan.
    """
    # 098:RF-45: por escalón primero, y dentro de cada uno de la más barata a la más cara: ninguno se salta.
    return [v for _, v in sorted(enumerate(variantes), key=lambda iv: (escalon(iv[1].get('escalones')),
                                                                       iv[1].get('costo_base') is None,
                                                                       float(iv[1].get('costo_base') or 0.0), iv[0]))]


def mva_transformador_set(kv: float, corriente_a: float, p: Parametros) -> float:
    """042:RF-178: el menor transformador de potencia normalizado (``set_nueva.MVA_NORMALIZADOS``) que lleva la corriente
    de salida con el margen de lo que se dimensiona sin la tasa y bajo el límite de cargabilidad; el mayor si ninguno."""
    from .set_nueva import MVA_NORMALIZADOS

    necesarios = p.factor_sin_tasa * math.sqrt(3) * kv * corriente_a / 1000.0 / max(p.cargabilidad_max_pct / 100.0, 0.01)
    return next((m for m in MVA_NORMALIZADOS if m >= necesarios), MVA_NORMALIZADOS[-1])


def _escalon_nivel(alim: str, kv: float, datos: Mapping[str, Any] | None, p: Parametros, avisos: list[str],
                   corriente_a: float = 0.0) -> list[Variante]:
    """042:RF-50 a RF-53: el alimentador entero a la tensión de destino, por una celda nueva o con su fuente."""
    if p.migrar_desde_kv is None or p.migrar_a_kv is None:
        avisos.append(f'{alim}: se omite el cambio de nivel: faltan escalera.migrar_desde_kv '
                      'y/o migrar_a_kv del perfil o entrada real.')
        return []
    if not datos or abs(kv - p.migrar_desde_kv) > 0.05 * p.migrar_desde_kv:
        return []
    km, seds = float(datos.get('km') or 0.0), float(datos.get('seds') or 0.0)
    comunes = {'alimentador': alim, 'casos': [CON_PROYECTO], 'kv_destino': p.migrar_a_kv}
    if datos.get('salida') and datos.get('nodo'):
        obra = {**comunes, 'clase': 'migracion', 'nodo': datos['nodo'], 'salida': datos['salida']}
        return [Variante(f"paso a {p.migrar_a_kv:g} kV por celda nueva en {datos['salida']} ({km:.2f} km, {seds:.0f} SED)",
                         ('nivel',), [obra], {'nivel': km, 'sed_nivel': seds, 'celda_nivel': 1.0})]
    # 042:RF-178: la SET sin barra de destino recibe un transformador nuevo de su alta a la tensión de destino, con su
    # barra y la celda de la salida. Usuario (2026-12-12): «para migrar a 22,9 kV se debe considerar si la SET tiene barra
    # de 22,9 kV; si no, proponer un trafo de 60/22,9 kV». IC107 (Ica) salía con un elevador de 10/22,9 kV colgado de la
    # barra de 10 kV, que seguía cargando el transformador de 10 kV de la SET; el cambio «con su fuente» suponía cambiar
    # ese transformador sin decirlo.
    if datos.get('nodo'):
        from .set_nueva import KV_ALTA_SUPUESTA

        mva = mva_transformador_set(kv, corriente_a, p)
        alta = float(p.kv_alta_set or KV_ALTA_SUPUESTA)
        if not p.kv_alta_set:
            avisos.append(f'{alim}: el perfil no da la tensión de alta de las SET (planificacion.transformador_set.'
                          f'kv_alta): el transformador nuevo se propone de {alta:g}/{p.migrar_a_kv:g} kV, por confirmar.')
        obra = {**comunes, 'clase': 'migracion', 'nodo': datos['nodo'], 'transformador_set_mva': mva, 'kv_alta': alta}
        return [Variante(f'paso a {p.migrar_a_kv:g} kV con transformador nuevo de {alta:g}/{p.migrar_a_kv:g} kV de '
                         f'{mva:g} MVA en su SET ({km:.2f} km, {seds:.0f} SED)',
                         ('nivel',), [obra], {'nivel': km, 'sed_nivel': seds, 'trafo_set_nivel': mva, 'celda_nivel': 1.0})]
    avisos.append(f'{alim}: su SET no tiene barra de {p.migrar_a_kv:g} kV y no se conoce el primer nodo de su salida: '
                  'sigue la escalera hasta la SET nueva.')
    return []


def obras_transformador(alim: str, seds_sobrecargadas: Sequence[Mapping[str, Any]] | None,
                        avisos: list[str] | None = None) -> list[dict[str, Any]]:
    """087:RF-83, RF-84: el cambio del transformador de cada SED sobrecargada por el de su ficha (101, 020:RF-6 a RF-12).

    ``seds_sobrecargadas``: las que lee ``datos_escalera`` con la demanda de «Con proyecto» por encima del umbral del perfil
    (``calibracion.transformadores_sed``, 80 %), cada una con sus ``transformadores`` y la ``propuesta`` de
    ``trafos_sed.proponer`` (kVA normalizado, unidades en paralelo, ficha NTP 370.400 y ``tipo_nuevo``). Una SED sin
    propuesta (sin fichas, sin transformador o con varios) no tiene obra y se dice por qué.

    Ica (2026-12-08): IN110 no convergía con una SED de 50 kVA que recibía 1 500 kVA y la única salida era mandar la carga
    a la SET nueva; el usuario: «no converge = error; se corrige en físico», y el primer remedio de una SED es su
    transformador.
    """
    obras = []
    for x in seds_sobrecargadas or ():
        prop, trs = x.get('propuesta') or {}, list(x.get('transformadores') or ())
        if not prop.get('kva') or not trs or (len(trs) != 1 and int(prop.get('por_unidad') or 0) != len(trs)):
            if avisos is not None:
                avisos.append(f"{alim}: la SED {x.get('sed')} pasa del umbral ({float(x.get('carga_pct') or 0):.0f} %) y "
                              f"no tiene cambio de transformador: {prop.get('motivo') or 'sin propuesta'}.")
            continue
        # 087:RF-96: iguales en paralelo, cada uno con la ficha de su parte de la carga.
        for tr in trs:
            obras.append({'clase': 'transformador', 'alimentador': alim, 'casos': [CON_PROYECTO], 'sed': str(x['sed']),
                          'transformador': str(tr['transformador']), 'tipo_actual': tr.get('tipo'),
                          'kva_antes': tr.get('kva'), 'unidades_antes': tr.get('unidades'),
                          'kva': float(prop['kva']), 'unidades': int(prop.get('unidades') or 1),
                          'po_w': prop.get('po_w'), 'pc_w': prop.get('pc_w'), 'io_pct': prop.get('io_pct'),
                          'uk_pct': prop.get('uk_pct'), 'norma': prop.get('norma'), 'codigo': prop.get('codigo'),
                          'tipo_nuevo': prop.get('tipo_nuevo'),
                          'kva_carga': (round(float(x['kva_carga']) / len(trs), 1) if x.get('kva_carga') is not None
                                        else None),
                          'carga_pct_prevista': prop.get('carga_pct_prevista')})
    return obras


def mva_de_transformadores(obras: Sequence[Mapping[str, Any]]) -> float:
    """087:RF-85: los MVA que se instalan con los cambios de transformador, la cantidad que se costea."""
    return sum(float(o['kva']) * int(o.get('unidades') or 1) for o in obras if o.get('clase') == 'transformador') / 1000.0


def _con_transformadores(v: Variante, obras: Sequence[Mapping[str, Any]]) -> Variante:
    """087:RF-84: la variante con el cambio de transformador de las SED sobrecargadas, como el refuerzo de los tramos."""
    if not obras:
        return v
    nombre = f"transformador de {cuenta(len(obras), 'SED sobrecargada', 'SED sobrecargadas')}"
    cantidades = {**v.cantidades, 'transformador': float(v.cantidades.get('transformador') or 0.0)
                  + mva_de_transformadores(obras)}
    return Variante(f'{v.nombre} + {nombre}' if v.nombre else nombre, tuple(dict.fromkeys(v.escalones + ('transformador',))),
                    v.obras + [dict(o) for o in obras], cantidades, v.solo_evidencia, v.perfil, v.caminos)


def variante_de_consigna(alimentador: str, fuente_pu: float | None, p: Parametros, avisos: list[str]) -> Variante | None:
    """042:RF-171: la consigna de cabecera (019:RF-12) cuando la fuente ya pasa la tensión máxima del perfil.

    AL209 de Pisco (2026-12-12): la barra de 22,9 kV de la SET medida a 24,24 kV en su máxima (1,0585 p.u.); ninguna obra
    de media baja esa tensión (RF-162) y el cierre la daba fuera de norma. Es operación (la toma del transformador de la
    SET), sin inversión: va antes de todos los escalones y se elige solo si cumple, con las demás barras dentro.
    """
    if fuente_pu is None or float(fuente_pu) <= p.tension_max_pu:
        return None
    objetivo = round(p.tension_max_pu - 2 * p.tolerancia_pu, 3)
    avisos.append(f'{alimentador}: su fuente está a {float(fuente_pu):.4f} p.u., sobre el máximo de {p.tension_max_pu:g} p.u.: '
                  f'se prueba la consigna de cabecera a {objetivo:g} p.u. (la toma de la SET, sin inversión).')
    obra = {'clase': 'consigna', 'alimentador': alimentador, 'casos': [CON_PROYECTO], 'consigna_pu': objetivo}
    return Variante(f'consigna de cabecera a {objetivo:g} p.u. (toma de la SET)', ('consigna',), [obra], {})


def variantes(alimentador: str, kv: float, troncal: Sequence[Mapping[str, Any]],
              cargas: Sequence[Mapping[str, Any]], tipos: Sequence[Mapping[str, Any]], p: Parametros, *,
              banco_kvar: float | None, fuera_desde: int | None = None, modulos_valle: int | None = None,
              evidencia: bool = True, sobrecargados: Sequence[Mapping[str, Any]] | None = None,
              nivel: Mapping[str, Any] | None = None,
              seds_sobrecargadas: Sequence[Mapping[str, Any]] | None = None,
              reguladores: Sequence[Variante] | None = None,
              fuente_pu: float | None = None) -> tuple[list[Variante], list[str]]:
    """Las variantes de un alimentador en el orden de RF-44, con sus combinaciones (RF-49).

    ``reguladores`` (087:RF-92): los que el oráculo ubicó en el tramo óptimo de la troncal; sustituyen a los tres sitios
    fijos y entran aunque el camino no llegue a ``regulador_min_km``, porque ya se midió que suben la tensión.

    ``seds_sobrecargadas`` (087:RF-83, RF-84): las SED de «Con proyecto» por encima del umbral, con la propuesta de su
    transformador; la primera variante es el cambio de sus transformadores solo, y todas las demás (salvo el paso de
    tensión, que ya cambia los de las SED) lo llevan, como el refuerzo de los tramos (042:RF-43).

    ``troncal``: sus tramos desde la cabecera (``nombre``, ``largo_m``, ``corriente_a`` en
    «Con proyecto»). ``cargas``: las nuevas, con ``barra``, ``existe`` (si la barra está sin
    la carga: un banco en la que crea su variación dependería de ella) e ``indice_troncal``.
    ``fuera_desde``: índice del primer tramo cuya barra queda fuera de límites.
    ``modulos_valle``: cuántos módulos de banco admite el valle (073:RF-19); con ``evidencia`` se
    mide también uno más (RF-20), salvo que el tope lo ponga el perfil. Sin él, 073:RF-24.
    """
    avisos: list[str] = []
    # 042:RF-128: los bancos de la distribuidora, en la troncal donde más reducen las pérdidas; no en la barra de la carga.
    barras = barras_de_banco_en_troncal(troncal, float(banco_kvar), kv) if banco_kvar else []
    if banco_kvar and not barras:
        avisos.append(f'{alimentador}: ninguna barra trifásica de su troncal reduce las pérdidas con un banco; '
                      'no hay escalón de bancos.')
    elif not banco_kvar:
        avisos.append(f'{alimentador}: el perfil no da el tamaño de banco de {kv:g} kV; no hay escalón de bancos.')
    # Usuario (2026-12-01): «los bancos son 300 kvar para 10 kV y 450 kvar para 22,9 kV; puede ser 2 o 3 según se requiera
    # o el límite en ventana de valle o mínima demanda de periodo largo»: el máximo de la empresa, y el valle lo baja.
    topes = [int(x) for x in (modulos_valle, p.modulos_max) if x is not None]
    modulos = min(topes) if topes else MODULOS_SIN_VALLE
    if modulos_valle is not None and barras and banco_kvar:
        avisos.append(f'{alimentador}: el valle admite {modulos_valle} módulos de {banco_kvar:g} kvar en cada barra.'
                      if modulos_valle else
                      f'{alimentador}: el valle no admite ningún módulo de {banco_kvar:g} kvar.')
    caminos = _caminos(troncal, cargas)
    largo_km = max((_km(c) for c in caminos), default=0.0) or _km(troncal)
    # 042:RF-49: caso extremo; en Pisco se planteaba en un camino de 9,4 km que resuelve la sección.
    extremo = largo_km > p.regulador_min_km
    if p.con_regulador and not extremo and reguladores:
        # 087:RF-92: Ica (2026-12-09), SM218: camino de 14,8 km, sin regulador por 200 m, y el oráculo dijo «ninguna
        # variante cumple» sin haberlo probado. Ubicado y medido por el oráculo, compite por costo con lo demás.
        avisos.append(f'{alimentador}: camino de {largo_km:.1f} km, por debajo de {p.regulador_min_km:g} km: el regulador '
                      'entra en la ubicación que el oráculo midió como la mejor y compite por costo.')
    elif p.con_regulador and not extremo:
        avisos.append(f'{alimentador}: camino de {largo_km:.1f} km, sin regulador: es para más de '
                      f'{p.regulador_min_km:g} km.')
    de_terna = tipos_de_terna(tipos, kv, p)                                          # 042:RF-98

    def ternas_de(corriente_a):                                                      # 042:RF-127
        return escalera_de_terna(tipos, kv, p, corriente_a)
    por_escalon = {
        'bancos': [v for b in barras for v in _escalon_bancos(alimentador, [b], banco_kvar, modulos)],  # 042:RF-128
        # 025:RF-44: el regulador entra, al final del orden; el perfil puede quitarlo.
        'regulador': (list(reguladores) if p.con_regulador and reguladores else                 # 087:RF-92
                      _escalon_regulador(alimentador, kv, troncal, fuera_desde, p, avisos, caminos)
                      if p.con_regulador and extremo else []),
        'terna': _escalon_terna(alimentador, troncal, cargas, p, de_terna, avisos, ternas_de),
        'seccion': _escalon_seccion(alimentador, kv, troncal, cargas, normalizados(tipos, p.secciones), avisos,
                                    p.factor_seguridad_obras),
    }
    solas = [v for e in ORDEN for v in por_escalon[e]]
    # 073:RF-20: uno más como evidencia, solo si el tope lo pone el valle (no el perfil); 042:RF-128: en el mejor punto
    # de la troncal.
    if (modulos_valle is not None and evidencia and barras and banco_kvar
            and (p.modulos_max is None or int(modulos_valle) < int(p.modulos_max))):
        solas.insert(len(por_escalon['bancos']), _bancos_en(alimentador, barras[:1], banco_kvar, modulos + 1, True))
    combinadas, dobles = [], []
    for i, a in enumerate(ORDEN):
        for b in ORDEN[i + 1:]:
            for va in por_escalon[a]:
                for vb in por_escalon[b]:
                    v = Variante(f'{va.nombre} + {vb.nombre}', va.escalones + vb.escalones,
                                 va.obras + vb.obras, {**va.cantidades, **vb.cantidades})
                    if {a, b} == {'seccion', 'terna'}:
                        # 042:RF-30: sección y terna en caminos distintos no se refuerzan; en el mismo, son la
                        # doble terna del conductor nuevo, y van antes que el resto (el tope de variantes).
                        sec, ter = (va, vb) if a == 'seccion' else (vb, va)
                        if not set(sec.obras[0]['tramos']) <= set(ter.obras[0]['tramos']):
                            continue
                        dobles.append(v)
                    else:
                        combinadas.append(v)
    # 042:RF-128 sustituye a RF-37: el punto del banco ya es el de menores pérdidas de la troncal, también en línea larga.
    for v in por_escalon['bancos']:
        v.nombre = f"{v.nombre} en la troncal, en {v.obras[0]['barra']}"
    if por_escalon['regulador'] and largo_km >= p.linea_larga_km:
        # 042:RF-35: en línea larga, el regulador no puede quedar detrás del tope; también con la doble terna más larga.
        # 042:RF-102: con el conductor de la terna del perfil, el doble circuito es la terna misma.
        circuitos = por_escalon['terna'] if p.conductor_terna else dobles
        mas_largas = sorted(circuitos, key=lambda v: -float(v.cantidades.get('terna') or 0.0))[:3]
        triples = [Variante(f'{d.nombre} + {r.nombre}', d.escalones + r.escalones, d.obras + r.obras,
                            {**d.cantidades, **r.cantidades}) for d in mas_largas for r in por_escalon['regulador']]
        combinadas = (triples + [v for v in combinadas if 'regulador' in v.escalones]
                      + [v for v in combinadas if 'regulador' not in v.escalones])
        avisos.append(f'{alimentador}: línea de {largo_km:.1f} km: se plantean reguladores, también con la doble terna.')
    # 042:RF-50: tras los bancos, y antes de la sección; no se combina.
    cuantos_bancos = next((i for i, v in enumerate(solas) if 'bancos' not in v.escalones), len(solas))
    salida_a = max((float(t.get('corriente_a') or 0.0) for t in troncal), default=0.0)
    solas[cuantos_bancos:cuantos_bancos] = _escalon_nivel(alimentador, kv, nivel, p, avisos, salida_a)
    # 042:RF-38: todas las obras integradas: de tres en tres y las cuatro, con sección y terna en el mismo camino.
    mayores = []
    for k in (3, 4):
        for grupo in itertools.combinations(ORDEN, k):
            for partes in itertools.product(*(por_escalon[e] for e in grupo)):
                sec = next((v for e, v in zip(grupo, partes) if e == 'seccion'), None)
                ter = next((v for e, v in zip(grupo, partes) if e == 'terna'), None)
                if sec is not None and ter is not None and not set(sec.obras[0]['tramos']) <= set(ter.obras[0]['tramos']):
                    continue
                mayores.append(Variante(' + '.join(v.nombre for v in partes), sum((v.escalones for v in partes), ()),
                                        [o for v in partes for o in v.obras],
                                        {c: n for v in partes for c, n in v.cantidades.items()}))
    # 098:RF-31: con cargas en dos o más caminos, la obra de línea de cada camino junta, con y sin bancos; delante, para
    # que el tope de variantes no las deje fuera.
    varios = _por_varios_caminos(alimentador, kv, caminos, normalizados(tipos, p.secciones), p, de_terna, avisos, ternas_de)
    varios += [Variante(f'{b.nombre} + {v.nombre}', b.escalones + v.escalones, b.obras + v.obras,
                        {**b.cantidades, **{k: x + b.cantidades.get(k, 0.0) for k, x in v.cantidades.items()}},
                        caminos=v.caminos)
               for b in por_escalon['bancos'] for v in list(varios)]        # 098:RF-41: todos los módulos probados
    vistas: set[str] = set()
    todas = [v for v in solas + dobles + varios + combinadas + mayores if not (v.nombre in vistas or vistas.add(v.nombre))]
    if sobrecargados:
        # 042:RF-43: sin esto, un tramo sobrecargado de otro ramal hacía fallar todas las variantes.
        capacidades = {str(t['nombre']): float((t.get('datos') or {}).get('sline') or 0.0) * 1000 for t in tipos}
        aptos = secciones_aptas(tipos, kv, None, p)                                    # 042:RF-94, RF-97
        solo = _con_refuerzo(Variante('', (), [], {}), alimentador, sobrecargados, capacidades, p, aptos,
                             de_terna, avisos)
        # 042:RF-50: a 22,9 kV la corriente baja a menos de la mitad: el paso de tensión no lleva refuerzo.
        todas = [solo] + [v if v.solo_evidencia or 'nivel' in v.escalones
                          else _con_refuerzo(v, alimentador, sobrecargados, capacidades, p, aptos, de_terna, avisos)
                          for v in todas]
        avisos.append(f"{alimentador}: {len(sobrecargados)} tramos pasan de {p.cargabilidad_max_pct:g} % con las cargas nuevas; "
                      'cada variante los refuerza.')
    trafos = obras_transformador(alimentador, seds_sobrecargadas, avisos)              # 087:RF-83, RF-84
    if trafos:
        solo_tr = _con_transformadores(Variante('', (), [], {}), trafos)
        todas = [solo_tr] + [v if v.solo_evidencia or 'nivel' in v.escalones else _con_transformadores(v, trafos)
                             for v in todas]
        avisos.append(f"{alimentador}: {cuenta(len(trafos), 'SED pasa', 'SED pasan')} del umbral de su transformador con "
                      'las cargas nuevas; cada variante cambia su transformador por el de su ficha.')
    consigna = variante_de_consigna(alimentador, fuente_pu, p, avisos)                   # 042:RF-171
    if consigna is not None:
        todas = [consigna] + todas
    if p.conductor_terna:
        # 042:RF-102: «solo una terna debe ser 240 mm²»: una sección y una terna en el mismo tramo darían dos
        # circuitos del conductor de la sección; los dos circuitos son los del conductor de la terna (RF-98).
        todas = [v for v in todas if not doble_con_seccion(v)]
    if len(todas) > p.max_variantes:
        avisos.append(f'{alimentador}: {len(todas)} variantes; se prueban las {p.max_variantes} primeras '
                      'en el orden de la escalera (escalera.max_variantes del perfil).')
    return todas[:p.max_variantes], avisos


# --------------------------------------------------------------------------- criterio
def cumple(sin: Mapping[str, Any], con: Mapping[str, Any], barras_cargas: Sequence[str],
           p: Parametros, absoluto: bool = False) -> tuple[bool, list[str]]:
    """Si un flujo con la variante cumple (RF-50): converge, cada carga nueva con su tensión
    y nada peor que en «Sin proyecto» con la misma demanda.

    ``sin`` y ``con``: ``converge``, ``u`` (barra → p.u.) y ``carga`` (elemento → %).

    ``absoluto`` (098:RF-60): el alimentador sin cargas nuevas que sube su escalera por lo que ya viola se juzga con la
    norma, no contra «Sin proyecto»: sin cargas nuevas las dos son la misma red y todo lo que viola «ya estaba». Pisco
    (2026-12-12): AL106, con SEC_1091_308162 al 106 %, salía «ya cumple» de su escalera y el cierre lo daba fuera de
    norma. La sobretensión que ya trae la barra de la SET sigue aparte (042:RF-162): ninguna obra de media la corrige.
    """
    if not con.get('converge'):
        return False, ['no converge']
    motivos = []
    # 087:RF-42: ninguna obra deja una parte de la red separada o aislada (usuario, 2026-11-04: «no debe haber
    # separaciones o aislados»); solo cuentan las que no lo estaban ya sin la obra.
    if 'aisladas' in con and 'aisladas' in sin:
        nuevas = sorted(set(con['aisladas']) - set(sin['aisladas']))
        if nuevas:
            motivos.append(f"{cuenta(len(nuevas), 'barra de media queda aislada', 'barras de media quedan aisladas')}, sin servicio: {', '.join(nuevas[:5])}")
    lo, hi = p.tension_min_pu, p.tension_max_pu
    u_con, u_sin = con.get('u') or {}, sin.get('u') or {}
    # 042:RF-177: la sobretensión que no pasa de la barra de la SET de donde sale el alimentador con la obra es de esa
    # barra, no de la obra (ninguna obra de media baja la toma de la SET; se informa aparte, RF-162). Ica (2026-12-12):
    # IN112 a 22,9 kV por una celda en B_SET44_22_9kV, que trabaja a 1,0566 p.u.: sus barras de cabecera, a 1,051-1,057,
    # descartaban la obra que dejaba en norma a todas sus cargas.
    fuente = max((float(x) for x in (con.get('fuentes') or {}).values() if x), default=None)

    def de_la_fuente(u: float) -> bool:
        return fuente is not None and fuente > hi and hi < u <= fuente + p.tolerancia_pu

    for b in barras_cargas:
        u = u_con.get(b)
        s = u_sin.get(b)
        if u is not None and de_la_fuente(u):
            continue
        if u is not None and s is not None and s > hi and hi < u <= s + p.tolerancia_pu:
            # 042:RF-162: la sobretensión ya estaba sin la carga, por la fuente; la obra no la sube. AL209 de Pisco
            # (2026-12-12): su salida a 1,058 p.u. desde la barra de 22,9 kV de la SET; toda obra que quitaba caída
            # llevaba sus cargas de cabecera hacia 1,058 y ninguna podía cumplir. Es la toma de la SET, no la obra.
            continue
        if u is None or not lo <= u <= hi:
            motivos.append(f'la carga nueva en {b} queda a {u if u is not None else "?"} p.u.')
    for b, u in u_con.items():
        s = u_sin.get(b)
        if s is None or b in barras_cargas or de_la_fuente(u):
            continue
        if lo <= s <= hi and not lo <= u <= hi:
            motivos.append(f'{b} sale de los límites: {s:.3f} → {u:.3f} p.u.')
        elif absoluto and s < lo and u < lo:
            motivos.append(f'{b} sigue bajo el límite: {s:.3f} → {u:.3f} p.u.')            # 098:RF-60
        elif s < lo and u < s - p.tolerancia_pu:
            motivos.append(f'{b} baja más: {s:.3f} → {u:.3f} p.u.')
        elif s > hi and u > s + p.tolerancia_pu:
            motivos.append(f'{b} sube más: {s:.3f} → {u:.3f} p.u.')
    lim = p.cargabilidad_max_pct
    c_sin = sin.get('carga') or {}
    for e, c in (con.get('carga') or {}).items():
        s = c_sin.get(e)
        if absoluto and s is not None and s > lim and c > lim:
            motivos.append(f'{e} sigue sobre su límite: {s:.0f} → {c:.0f} %')            # 098:RF-60
        elif s is None or s <= lim:
            if c > lim:
                motivos.append(f'{e} pasa al {c:.0f} %')
        elif c > s + p.tolerancia_carga_pct:
            motivos.append(f'{e} se carga más: {s:.0f} → {c:.0f} %')
    return not motivos, motivos[:5]


_SOBRE_CARGA = re.compile(r'la carga nueva en .+ queda a ([0-9.]+) p\.u\.$')
_SOBRE_BARRA = re.compile(r'(?:sale de los límites|sube más): [0-9.]+ → ([0-9.]+) p\.u\.$')


def solo_sobretension(filas: Sequence[Mapping[str, Any]], p: Parametros) -> str | None:
    """087:RF-95: si las variantes medidas de un escalón de conductor fallan solo por sobretensión en sus sorteos.

    Cumplen con la máxima y fallan en los sorteos, y cada motivo de cada sorteo fallido es una tensión por encima del
    máximo; al menos una no lleva bancos. Una sección o una terna bajan la caída y suben la tensión: ninguna otra del
    mismo escalón la corrige. Nasca (2026-12-09), NA205: doce tandas de terna y sección, todas en el 10-20 % de los
    sorteos, por las cargas nuevas a 1,05-1,12 p.u. en los instantes de factor negativo (flujo inverso); el oráculo, que
    solo juzga la máxima, las daba por factibles y la escalera seguía midiendo. Devuelve el porqué, o ``None``."""
    medidas = [f for f in filas if not f.get('no_aplicada')]
    if not medidas or any(f.get('factible') for f in medidas):
        return None
    sin_bancos = False
    maximo = 0.0
    for f in medidas:
        fallidos = f.get('sorteos_fallidos') or []
        if not f.get('maxima') or f.get('fraccion') is None or not fallidos:
            return None
        sin_bancos = sin_bancos or 'bancos' not in (f.get('escalones') or ())
        for s in fallidos:
            motivos = s.get('motivos') or []
            if not motivos:
                return None
            for m in motivos:
                hallado = _SOBRE_CARGA.search(str(m)) or _SOBRE_BARRA.search(str(m))
                if not hallado or float(hallado.group(1)) <= p.tension_max_pu:
                    return None
                maximo = max(maximo, float(hallado.group(1)))
    if not sin_bancos:
        return None                                 # quitar los bancos podría bajarla: el escalón sigue
    return (f"{cuenta(len(medidas), 'variante cumple', 'variantes cumplen')} con la máxima y en los sorteos solo falla por "
            f'sobretensión (hasta {maximo:.3f} p.u., máximo {p.tension_max_pu:g}): un conductor mayor no la baja; hace '
            'falta el regulador, otro nivel de tensión o transferir carga')


def hace_falta_seguir(fraccion: float, medidos: int, total: int, p: Parametros) -> bool:
    """042:RF-87: si la primera etapa queda cerca del criterio; lejos de él, los demás no cambiarían la decisión."""
    return medidos < total and p.sorteos_decide_no <= fraccion < p.sorteos_decide_si


def cumple_en_valle(sin: Mapping[str, Any], con: Mapping[str, Any], barras_cargas: Sequence[str],
                    p: Parametros) -> tuple[bool, list[str]]:
    """042:RF-85: como :func:`cumple`, pero subir por milésimas sobre el máximo en valle no es culpa de la obra.

    Solo por arriba y solo fuera de las barras de las cargas nuevas: una carga nueva tiene que quedar en límites.
    """
    hi, cargas, u_sin = p.tension_max_pu, set(barras_cargas), sin.get('u') or {}
    u_con = dict(con.get('u') or {})
    for b, u in u_con.items():
        s = u_sin.get(b)
        if b not in cargas and s is not None and u is not None and p.tension_min_pu <= s <= hi < u <= s + p.tolerancia_pu:
            u_con[b] = hi
    return cumple(sin, {**con, 'u': u_con}, barras_cargas, p)


# --------------------------------------------------------------------------- sorteos
def sorteos(curva: Sequence[tuple[Any, Mapping[str, float]]], maximas: Mapping[str, float],
            n: int, semilla: int) -> list[dict[str, Any]]:
    """``n`` instantes de la curva de cabecera del año, con reemplazo, y el factor de cada
    alimentador: su potencia en ese instante entre su máxima (RF-51). Un instante común a
    todos los alimentadores del proyecto (021:RF-50); con la misma semilla, lo mismo (RF-58).
    """
    puntos = [(t, {f: float(kw) / float(maximas[f]) for f, kw in por.items()
                   if f in maximas and maximas[f] and kw is not None and math.isfinite(float(kw))})
              for t, por in curva]
    puntos = [(t, fs) for t, fs in puntos if set(fs) == set(maximas)]
    if not puntos:
        raise EscaleraError('la curva de cabecera del año no tiene ningún instante con todos los '
                            'alimentadores medidos: no se puede sortear')
    rng = random.Random(semilla)
    return [{'instante': str(t), 'factores': fs} for t, fs in rng.choices(puntos, k=int(n))]


def sorteos_o_maxima(curva: Sequence[tuple[Any, Mapping[str, float]]], maximas: Mapping[str, float],
                     n: int, semilla: int) -> tuple[list[dict[str, Any]], list[str]]:
    """042:RF-42: los sorteos de la curva; sin ningún instante con todos medidos, solo la máxima, y se dice."""
    try:
        return sorteos(curva, maximas, n, semilla), []
    except EscaleraError as exc:
        return [{'instante': 'máxima', 'factores': {}}], [f'{exc}: las obras se evalúan solo en la máxima.']


# --------------------------------------------------------------------------- costo y elección
def _cantidad_en(unidad: str, cantidad: float, escalon: str) -> float:
    u = (unidad or '').strip().lower()
    if escalon in ('terna', 'seccion'):
        if u in ('m', 'metro', 'metros', 'ml'):
            return cantidad * 1000
        return cantidad                                                  # km, o sin unidad
    return cantidad


def costo(v: Variante, costos_alternativa: Mapping[str, Mapping[str, Any]], p: Parametros, *,
          perdidas_kw: float | None, factor_perdidas: float | None) -> dict[str, Any]:
    """Inversión con los costos unitarios del CAPEX y costo anual del art. 14 (RF-53)."""
    ci, avisos = 0.0, []
    for escalon, cantidad in v.cantidades.items():
        alt = ALTERNATIVA[escalon]
        c = costos_alternativa.get(alt)
        if not c or not c.get('costo_unitario'):
            raise EscaleraError(f'el libro CAPEX no tiene costo de «{alt}» para {escalon}')
        ci += _cantidad_en(c.get('unidad') or '', cantidad, escalon) * float(c['costo_unitario'])
    coym = ci * p.coym_pct_anual / 100 if p.coym_pct_anual is not None else None
    # Energía perdida en el año (kW de la máxima por el factor de pérdidas) a su precio, y la
    # potencia de la máxima a su precio por mes (precios en barra del perfil).
    cp = (perdidas_kw * factor_perdidas * HORAS_ANIO * p.precio_perdidas_kwh
          + perdidas_kw * 12 * (p.precio_perdidas_kw_mes or 0.0)
          if None not in (perdidas_kw, factor_perdidas, p.precio_perdidas_kwh) else None)
    if coym is None:
        avisos.append('sin COyM (escalera.coym_pct_anual del perfil)')
    if cp is None:
        avisos.append('sin costo de pérdidas (escalera.precio_perdidas_kwh del perfil o factor de pérdidas)')
    out = costo_anual(ci, coym, cp, tasa=p.tasa, vida=p.vida)
    if out['costo_anual'] is None:
        # 025:RF-53: la escalera compara variantes de la misma red, a las que les falta lo mismo, y ``avisos`` dice
        # qué; ``completo`` False lo marca. El PIDE no usa esta cifra: su costo anual incompleto queda vacío (072:RF-16).
        out['costo_anual'] = out['anualidad'] + (coym or 0.0) + (cp or 0.0)
    return {**out, 'inversion': ci, 'avisos': avisos}


#: 042:RF-137: horizonte de comparación de alternativas de la Norma Tarifas (RCD 217-2013, 3.14): 10 años.
HORIZONTE_COMPARACION_ANIOS = 10


def con_valor_presente(c: Mapping[str, Any], p: Parametros, *, perdidas_por_anio: Mapping[int, float | None],
                       factor_perdidas: float | None, anio_entrada: int = 0, referencia_kw: float | None = None,
                       horizonte: int = HORIZONTE_COMPARACION_ANIOS) -> dict[str, Any]:
    """042:RF-137: el costo total de una alternativa en valor presente, como el PIT (RCD 217-2013, 11.3 y 5.9.3).

    Inversión (``c['inversion']``) en su año de entrada; COyM (``c['coym']``) cada año en servicio, del 1 al horizonte; y
    pérdidas de cada año (``perdidas_por_anio``, kW en la máxima, de los años medidos; los no medidos, las del último año
    medido anterior) menos ``referencia_kw`` (las del año 1 sin la obra; sin ella, absolutas: ordena igual, porque la
    referencia es la misma para todas las alternativas de un alimentador), valoradas como en :func:`costo`. Todo
    descontado a ``p.tasa`` (art. 79 de la LCE, 24.2). Devuelve ``c`` con ``valor_presente`` y su desglose.
    """
    tasa, out = float(p.tasa), dict(c)
    precio_kw = (factor_perdidas * HORAS_ANIO * p.precio_perdidas_kwh + 12 * (p.precio_perdidas_kw_mes or 0.0)
                 if None not in (factor_perdidas, p.precio_perdidas_kwh) else None)
    medidos = {int(a): float(v) for a, v in (perdidas_por_anio or {}).items() if v is not None}
    falta = [n for n, v in (('inversión', c.get('inversion')), ('COyM', c.get('coym')), ('pérdidas', precio_kw))
             if v is None]
    if not medidos:
        falta.append('pérdidas medidas')

    def descuento(k: int) -> float:
        return (1.0 + tasa) ** -k

    vp_inv = float(c.get('inversion') or 0.0) * descuento(anio_entrada)
    vp_coym = sum(float(c.get('coym') or 0.0) * descuento(k) for k in range(max(anio_entrada, 1), horizonte + 1))
    vp_perdidas = 0.0
    for k in range(1, horizonte + 1):
        previos = [a for a in medidos if a <= k]
        kw = medidos[max(previos)] if previos else (medidos[min(medidos)] if medidos else 0.0)
        vp_perdidas += (kw - (referencia_kw or 0.0)) * (precio_kw or 0.0) * descuento(k)
    out.update(valor_presente=vp_inv + vp_coym + vp_perdidas, vp_inversion=vp_inv, vp_coym=vp_coym,
               vp_perdidas=vp_perdidas, horizonte_vp=horizonte, vp_completo=not falta, vp_falta=falta,
               perdidas_relativas=referencia_kw is not None)
    return out


def costo_comparable(t: Mapping[str, Any]) -> float:
    """042:RF-137: con lo que se ordenan las alternativas: su valor presente; sin él, su costo anual (RF-53)."""
    c = t.get('costo') or {}
    return float(c['valor_presente'] if c.get('valor_presente') is not None else c['costo_anual'])


#: 098:RF-37: el periodo de la de corto plazo si el perfil no lo da: el del PIDE (art. 7.2 del proyecto prepublicado con
#: la RM 428-2017-MEM/DM, de referencia y sin vigencia comprobada en el registro normativo, 072:RF-47: se presenta cada
#: 4 años; ``config/pide_universal_2017.json``, ``ciclo_anios``).
PERIODO_CORTO_PLAZO_DE_REFERENCIA = 4


def periodo_de_corto_plazo(perfil: Mapping[str, Any]) -> int:
    """098:RF-37: los años que aguanta la de corto plazo: ``escalera.periodo_corto_plazo_anios`` o
    ``planificacion.periodo_corto_plazo_anios``; si no, el primer año del horizonte del PIDE
    (``planificacion.anios_horizonte``); si no, 4. Usuario, 2026-11-07: «el corto plazo debe ser solo para 4 años,
    considerando como año 0 el del análisis»."""
    esc, plan = dict(perfil.get('escalera') or {}), dict(perfil.get('planificacion') or {})
    for valor in (esc.get('periodo_corto_plazo_anios'), plan.get('periodo_corto_plazo_anios')):
        if valor is not None and int(valor) > 0:
            return int(valor)
    anios = [int(a) for a in plan.get('anios_horizonte') or [] if a is not None and int(a) > 0]
    return min(anios) if anios else PERIODO_CORTO_PLAZO_DE_REFERENCIA


def plan_de_corto_plazo(alimentador: str, tasa: float | None, p: Parametros) -> dict[str, Any]:
    """098:RF-37: el año que tiene que aguantar la de corto plazo (el periodo) y su factor; con ``periodo``, para que el
    guion lo distinga del horizonte de vida útil (042:RF-73)."""
    a = int(p.periodo_corto_plazo)
    if tasa is None or tasa <= 0:
        return {'anios': [a], 'factores': {str(a): {alimentador: p.factor_sin_tasa}}, 'tasa': None, 'periodo': a}
    return {'anios': [a], 'factores': {str(a): {alimentador: (1.0 + tasa) ** a}}, 'tasa': tasa, 'periodo': a}


def plan_anual_de_corto_plazo(alimentador: str, factores: Mapping[int, float], p: Parametros,
                              ingreso: Sequence[Mapping[str, Any]] = (), tasa: float | None = None) -> dict[str, Any]:
    """042:RF-133: el corto plazo año a año, del 1 al periodo: el factor de la demanda de cada año (``factores``, de la
    proyección aceptada o de la tasa) y la fracción en servicio de cada carga nueva desde su año de ingreso (``ingreso``:
    ``{'nombre', 'perfil': [[año, fracción acumulada], ...]}``, 030:RF-10, RF-15). Hasta el 2026-12-01 solo se medía el
    año 4, con toda la carga escalada por un único factor; el usuario: «¿cómo se sabe que en el año 4 no aguanta?»."""
    periodo = int(p.periodo_corto_plazo)
    anios = list(range(1, periodo + 1))

    def fraccion(perfil, anio: int) -> float:
        vale = [float(f) for a, f in perfil or () if int(a) <= anio]
        return max(vale) if vale else 0.0
    nuevas = {str(k): {str(c['nombre']): fraccion(c.get('perfil'), k) for c in ingreso if c.get('nombre')} for k in anios}
    return {'anios': anios, 'factores': {str(k): {alimentador: float(factores.get(k, 1.0))} for k in anios},
            'nuevas': nuevas, 'periodo': periodo, 'anual': True, 'tasa': tasa}


def plan_de_horizonte(alimentador: str, tasa: float | None, p: Parametros) -> dict[str, Any]:
    """042:RF-73, RF-74: los años que se miden y el factor de cada uno, del horizonte hacia abajo.

    Sin tasa solo hay un factor, sin años que distinguir: un único flujo.
    """
    h = p.horizonte_anios
    if tasa is None or tasa <= 0:
        return {'anios': [h], 'factores': {str(h): {alimentador: p.factor_sin_tasa}}, 'tasa': None}
    anios = sorted({h, max(h // 2, 1), max(h // 4, 1)}, reverse=True)
    return {'anios': anios, 'factores': {str(a): {alimentador: (1.0 + tasa) ** a} for a in anios}, 'tasa': tasa}


def definitiva(con: Mapping[str, Any], p: Parametros, largo_plazo: bool = False) -> tuple[bool, list[str]]:
    """042:RF-74: en absoluto, no respecto de otro caso: a 20 años no importa quién lo causó.

    042:RF-107: ``largo_plazo`` (el horizonte de vida útil) juzga la carga con el límite de planeamiento; el corto plazo y
    el año en que vuelven los problemas, con el de los estudios.
    """
    if not con.get('converge'):
        return False, ['no converge']
    limite = (p.cargabilidad_largo_plazo_pct or p.cargabilidad_max_pct) if largo_plazo else p.cargabilidad_max_pct
    # 042:RF-177: tampoco a 20 años es de la obra la sobretensión de la barra de la SET de donde sale. Ica (2026-12-12):
    # el paso de IN112 a 22,9 kV cumplía hoy y «aguantaba 0 años» por barras a 1,050 p.u. bajo B_SET44_22_9kV (1,0566).
    fuente = max((float(x) for x in (con.get('fuentes') or {}).values() if x), default=None)
    techo = fuente + p.tolerancia_pu if fuente is not None and fuente > p.tension_max_pu else p.tension_max_pu
    motivos = [f'{b} a {u:.3f} p.u.' for b, u in sorted((con.get('u') or {}).items(), key=lambda x: x[1] or 0.0)
               if u is not None and u > 0.05 and not p.tension_min_pu <= u <= techo]
    motivos += [f'{e} al {c:.0f} %' for e, c in (con.get('carga') or {}).items() if c > limite]
    return not motivos, motivos[:3]


def alternativas(tabla: Sequence[Mapping[str, Any]], elegida: str | None, p: Parametros,
                 largo: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Hasta ``escalera.alternativas`` soluciones de obras distintas, de menor a mayor costo anual (042:RF-55, RF-58, RF-105).

    De cada clase de obra, la más barata que cumple con la máxima; la que los sorteos desmienten no es una solución,
    salvo que sea la elegida (063:RF-33). La elegida siempre está, aunque por costo quedase fuera, y la de largo plazo
    también (098:RF-37), cada una con su plazo.
    """
    largo_nombre = (largo or {}).get('nombre')
    por_clase: dict[Any, Mapping[str, Any]] = {}
    for t in tabla:
        if (not t.get('maxima') or t.get('valle') is False or (t.get('costo') or {}).get('costo_anual') is None
                or (t.get('fraccion') is not None and t['fraccion'] < p.cumplimiento and t.get('nombre') != elegida)):
            continue
        # 042:RF-135: cada variante es una alternativa, aunque sea del mismo tipo de obra que otra.
        clase = t.get('nombre')
        actual = por_clase.get(clase)
        if (actual is None or (t.get('nombre') == elegida)
                or (actual.get('nombre') != elegida and costo_comparable(t) < costo_comparable(actual))):
            por_clase[clase] = t
    orden = sorted(por_clase.values(), key=lambda t: (costo_comparable(t), t['nombre']))           # 042:RF-137
    escogidas = orden[:p.alternativas]
    if elegida and not any(t['nombre'] == elegida for t in escogidas):
        escogidas = escogidas[:p.alternativas - 1] + [t for t in orden if t['nombre'] == elegida]

    def _es_definitiva(t):
        return (t.get('horizonte') or {}).get('definitiva') is True

    if not any(_es_definitiva(t) for t in escogidas):                           # 042:RF-93
        definitiva_barata = next((t for t in orden if _es_definitiva(t)), None)
        if definitiva_barata is not None:
            cabe = next((i for i in range(len(escogidas) - 1, -1, -1) if escogidas[i]['nombre'] != elegida), None)
            if len(escogidas) < p.alternativas:
                escogidas.append(definitiva_barata)
            elif cabe is not None:
                escogidas[cabe] = definitiva_barata
    # 042:RF-157: entre las alternativas, al menos una definitiva integral (alimentador nuevo, migración o SET nueva) si
    # alguna cumple y no se sabe que se quede corta; sin ella, el operador solo veía refuerzos que el crecimiento vuelve
    # a dejar cortos (Nasca, 08-12). Ocupa el lugar de la última que no es la elegida ni una definitiva, para que el
    # número siga siendo el del perfil (042:RF-105); si no hay sitio así, se añade.
    if not any(integral(t.get('escalones')) for t in escogidas):
        integral_barata = next((t for t in orden if integral(t.get('escalones'))
                                and (t.get('horizonte') or {}).get('definitiva') is not False), None)
        if integral_barata is not None:
            cabe = next((i for i in range(len(escogidas) - 1, -1, -1)
                         if escogidas[i]['nombre'] != elegida and not _es_definitiva(escogidas[i])), None)
            if len(escogidas) < p.alternativas or cabe is None:
                escogidas.append(integral_barata)
            else:
                escogidas[cabe] = integral_barata
    # 042:RF-199: si alguna transferencia o traslado de carga cumple, una de ellas va también entre las alternativas, sola,
    # aunque cueste más que las de la escalera. Usuario (Chincha, 2026-12-13, CA101): «también hacer como otra alternativa
    # solo con la transferencia» a CHN101 por el nodo de enlace de la troncal a su cliente grande. Se añade sin quitar
    # ninguna de las otras.
    def _de_transferencia(t):
        return escalon(t.get('escalones') or ()) == ESCALON_TRANSFERENCIA
    if not any(_de_transferencia(t) for t in escogidas):
        transferencia = next((t for t in orden if _de_transferencia(t)), None)
        if transferencia is not None:
            escogidas.append(transferencia)
    if largo_nombre and not any(t['nombre'] == largo_nombre for t in escogidas):          # 098:RF-37
        escogidas += [t for t in tabla if t.get('nombre') == largo_nombre]
    escogidas.sort(key=lambda t: (costo_comparable(t), t['nombre']))
    puntaje = puntajes_multiobjetivo(escogidas, p.priorizacion, p.horizonte_anios) if p.priorizacion else {}
    if puntaje:                                                                            # 042:RF-157
        escogidas.sort(key=lambda t: (-puntaje[t['nombre']], costo_comparable(t), t['nombre']))

    def plazo(t):
        if t['nombre'] == elegida and t['nombre'] == largo_nombre:
            return 'corto y largo plazo'
        return 'corto plazo' if t['nombre'] == elegida else 'largo plazo' if t['nombre'] == largo_nombre else None

    return [{'numero': i, 'nombre': t['nombre'], 'escalones': list(t.get('escalones') or ()),
             'inversion': t['costo'].get('inversion'), 'costo_anual': t['costo']['costo_anual'],
             'valor_presente': t['costo'].get('valor_presente'),                               # 042:RF-137
             'perdidas_kw': t.get('perdidas_kw'), 'fraccion': t.get('fraccion'), 'valle': t.get('valle'),
             'u_min_mt': t.get('u_min_mt'), 'u_cargas': t.get('u_cargas'),
             # 042:RF-75: sin medir, ninguna de las dos claves dice nada.
             'definitiva': (t.get('horizonte') or {}).get('definitiva'),
             'aguanta_anios': (t.get('horizonte') or {}).get('aguanta_anios'),
             'mas_corto': (t.get('horizonte') or {}).get('mas_corto'),
             'motivos_horizonte': (t.get('horizonte') or {}).get('motivos') or [],
             # 042:RF-72: solo donde se dimensionó con él.
             # 042:RF-178: y el transformador nuevo de la SET, dimensionado con el mismo margen que el elevador.
             'factor': (p.factor_sin_tasa if 'regulador' in (t.get('escalones') or ())
                        or any(x in t['nombre'] for x in ('elevador', 'transformador nuevo')) else None),
             # 098:RF-37: corto plazo, la que se aplica; largo plazo, la definitiva que se plantea, y cuándo hace falta.
             'plazo': plazo(t), 'regla': REGLA_DE_PLAZOS,
             'hace_falta_en_anio': (largo or {}).get('hace_falta_en_anio') if t['nombre'] == largo_nombre else None,
             'hace_falta_entre': (largo or {}).get('hace_falta_entre') if t['nombre'] == largo_nombre else None,
             # 042:RF-157: de corto plazo o definitiva integral, y su puntaje si el perfil prioriza.
             'tipo': 'definitiva integral' if integral(t.get('escalones')) else 'corto plazo',
             'puntaje': round(puntaje[t['nombre']], 6) if puntaje else None,
             # 042:RF-158: qué problemas resuelve y cuánto mejora (``pide.mejora_por_alternativa``), si se midió.
             'mejora': t.get('mejora'),
             'elegida': t['nombre'] == elegida} for i, t in enumerate(escogidas, 1)]


#: 098:RF-36: marca de las alternativas elegidas con la regla de los dos plazos; sin ella, de una corrida anterior.
REGLA_DE_PLAZOS = '098:corto_y_largo_plazo'


def _contiene_obra(grande: Mapping[str, Any], chica: Mapping[str, Any]) -> bool:
    """098:RF-37: ``grande`` incluye a ``chica``: el mismo banco en la misma barra con tantos o más kvar («2×300 kvar»
    contiene a «1×300 kvar»), la misma sección (o la terna) en esos tramos y más, o la misma obra."""
    clase = chica.get('clase')
    if grande.get('clase') != clase:
        return False
    if clase == 'condensador':
        return (grande.get('barra') == chica.get('barra')
                and float(grande.get('q_kvar') or 0) >= float(chica.get('q_kvar') or 0))
    if clase in ('seccion', 'terna'):
        misma = clase == 'terna' or (grande.get('tipo') or {}).get('nombre') == (chica.get('tipo') or {}).get('nombre')
        return misma and set(chica.get('tramos') or ()) <= set(grande.get('tramos') or ())
    a, b = dict(grande), dict(chica)
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def contiene(grande: Mapping[str, Any], chica: Mapping[str, Any]) -> bool:
    """098:RF-37: cada obra de ``chica`` está, igual o ampliada, en ``grande``."""
    obras_chica = list(chica.get('obras') or [])
    return bool(obras_chica) and all(any(_contiene_obra(g, c) for g in grande.get('obras') or []) for c in obras_chica)


def cuando_hace_falta(horizonte: Mapping[str, Any] | None) -> tuple[int, int | None] | None:
    """098:RF-37: entre qué años de los horizontes probados deja de aguantar la de corto plazo: desde el último que
    aguanta (0, hoy) hasta el siguiente probado, que ya no aguanta. ``None`` sin el alcance medido."""
    h = horizonte or {}
    if not h:
        return None
    desde = int(h.get('aguanta_anios') or 0)
    probados = sorted(int(x) for x in h.get('probados') or () if x is not None)
    if not probados and h.get('mas_corto'):
        probados = [int(h['mas_corto'])]
    hasta = next((x for x in probados if x > desde), None)
    return desde, hasta


def frase_de_cuando(entre: tuple[int, int | None] | None, corta: str) -> str:
    if entre is None:
        return ''
    desde, hasta = entre
    if desde == 0:
        return (f"; «{corta}» cumple hoy pero no llega al primer horizonte probado"
                + (f" ({hasta} años): hace falta antes del año {hasta}" if hasta else ''))
    return (f"; hace falta entre el año {desde} y el {hasta}, cuando «{corta}» deja de aguantar" if hasta
            else f"; hace falta tras el año {desde}, cuando «{corta}» deja de aguantar")


def primer_anio_que_falla(cumple_en, desde: int, hasta: int) -> int | None:
    """098:RF-39: por bisección, el primer año de ``desde`` a ``hasta`` en que ``cumple_en(año)`` es falso, con la demanda
    que solo crece (si cumple en un año, cumple en los anteriores); ``None`` si cumple en ``hasta``."""
    if cumple_en(hasta):
        return None
    bajo, alto = desde - 1, hasta
    while alto - bajo > 1:
        medio = (bajo + alto) // 2
        if cumple_en(medio):
            bajo = medio
        else:
            alto = medio
    return alto


def largo_plazo(factibles: Sequence[Mapping[str, Any]], corto: Mapping[str, Any]) -> dict[str, Any]:
    """098:RF-37, para la ruta del PIDE (072): la definitiva, la más barata entre las que cumplen hoy y aguantan el horizonte del proyecto (042:RF-92).

    Parte de la de corto plazo cuando puede (sus obras dentro de las suyas, para que una no deshaga la otra: la sección
    ya cambiada cuenta para la terna) y, si no, se dice. Hace falta cuando la de corto plazo deja de aguantar: en el año
    que dio su alcance (0 si no llega ni al horizonte más corto). Si la de corto plazo aguanta el horizonte, es también
    la de largo plazo.
    """
    if (corto.get('horizonte') or {}).get('definitiva'):
        return {'nombre': corto['nombre'], 'misma': True, 'parte_de_la_corta': True, 'hace_falta_en_anio': None,
                'costo_anual': corto['costo']['costo_anual'], 'aguanta_anios': corto['horizonte'].get('aguanta_anios'),
                'aviso': f"«{corto['nombre']}» aguanta el horizonte del proyecto: no hace falta un proyecto integral de "
                         'largo plazo.'}
    # 098:RF-50: la de largo plazo es un proyecto de inversión integral (22,9 kV, alimentador nuevo o SET nueva).
    definitivas = [t for t in factibles if (t.get('horizonte') or {}).get('definitiva')
                   and plazo_de(t.get('escalones')) == 'largo']
    if not definitivas:
        medida = bool(corto.get('horizonte'))
        return {'nombre': None, 'aviso': ('ninguna obra integral (22,9 kV, alimentador nuevo, SET nueva) de las que '
                                          'cumplen hoy aguanta el horizonte del proyecto'
                                          if medida else 'sin el horizonte medido no se plantea la de largo plazo')
                + '.'}
    def parte(t):
        return contiene(t, corto)
    mejor = min(definitivas, key=lambda t: (not parte(t), t['costo']['costo_anual'], t['nombre']))
    entre = cuando_hace_falta(corto.get('horizonte'))
    return {'nombre': mejor['nombre'], 'misma': False, 'parte_de_la_corta': parte(mejor),
            'costo_anual': mejor['costo']['costo_anual'], 'aguanta_anios': mejor['horizonte'].get('aguanta_anios'),
            'hace_falta_en_anio': entre[0] if entre else None,
            'hace_falta_entre': list(entre) if entre else None,
            'aviso': (f"Largo plazo: «{mejor['nombre']}», que aguanta el horizonte del proyecto"
                      + frase_de_cuando(entre, corto['nombre'])
                      + ('' if parte(mejor) else f"; no parte de «{corto['nombre']}»: ninguna de las definitivas la "
                                                 'contiene, y una deshace parte de la otra')
                      + '.')}


def resumen_por_escalon(tabla: Sequence[Mapping[str, Any]], elegida: str | None,
                        orden_escalones: Sequence[str] | None = None) -> list[str]:
    """042:RF-132: por escalón, en el orden de la escalera, cada alternativa medida (su nombre lleva el calibre y el punto)
    con su resultado y los años que aguanta, y la elegida; para que el operador vea que la obra elegida es la menor que
    cumple y por qué se pasó al siguiente escalón. LL202 (2026-11-30): el informe no decía qué se había medido.
    """
    por: dict[str, list[str]] = {}
    for fila in tabla:
        escalones = tuple(fila.get('escalones') or ())
        clave = ' + '.join(escalones) if escalones else 'sin obra'
        h = fila.get('horizonte') or {}
        resultado = ('elegida' if fila.get('nombre') == elegida else
                     'cumple' if fila.get('factible') else 'no cumple')
        if h:
            resultado += (', aguanta el periodo' if h.get('definitiva') else
                          f", aguanta {int(h.get('aguanta_anios') or 0)} años")
        motivo = str(fila.get('motivo') or '')
        por.setdefault(clave, []).append(f"{fila.get('nombre')}: {resultado}" + (f' ({motivo})' if motivo else ''))
    orden = {e: i for i, e in enumerate(orden_escalones or ESCALONES)}                    # 114:RF-78
    claves = sorted(por, key=lambda c: (min((orden.get(x, len(orden)) for x in c.split(' + ')), default=len(orden)),
                                        c.count('+'), c))
    return [f"{c}: " + '; '.join(por[c]) for c in claves]


def elegir(evaluadas: Sequence[Mapping[str, Any]], p: Parametros, *, grupos: Mapping[str, int] | None = None,
           largo: frozenset | None = None) -> dict[str, Any]:
    """La de menor costo anual entre las que cumplen con la máxima y en la fracción de sorteos
    del perfil (RF-52b, RF-53); si ninguna, la que más se acerca, sin aplicarla (RF-56).

    098:RF-37: dos elecciones. La de corto plazo, la que se aplica: la más barata que cumple hoy, en el orden de la
    escalera (grupo económico y costo). La de largo plazo, que se plantea: la más barata que aguanta el horizonte del
    proyecto (:func:`largo_plazo`). Usuario, 2026-11-07: «las baratas deben ser de implementación inmediata; para
    largo plazo, la definitiva con el horizonte del proyecto».

    Cada evaluada: ``nombre``, ``maxima`` (cumple con la máxima), ``fraccion`` (de sorteos que
    cumplen; ``None`` sin sortear), ``costo`` (de :func:`costo`), ``motivos`` y, si se midió, ``horizonte`` y ``obras``.

    114:RF-78: la escalera del PIT elige con esta misma función, con sus ``grupos`` (escalón → grupo) y sus obras de
    ``largo`` plazo; sin ellos, la de distribución de siempre.
    """
    def grupo(escalones) -> int:
        return grupo_economico(escalones, grupos)

    tabla = []
    for e in evaluadas:
        # 073:RF-17, RF-18: en valle se cumple o no; la fracción de sorteos no lo compensa. Sin valle
        # medido (``None``) no se bloquea, y queda dicho (RF-24).
        en_valle = e.get('valle')
        cumple_tec = bool(e.get('maxima')) and (e.get('fraccion') or 0) >= p.cumplimiento and en_valle is not False
        con_costo = (e.get('costo') or {}).get('costo_anual') is not None
        factible = cumple_tec and con_costo
        if e.get('maxima') and en_valle is False:
            motivo = ('cumple con la máxima; en valle no: ' + '; '.join(e.get('valle_motivos') or []))
        elif factible:
            # 073:RF-40: bancos y proyectos: toda obra que se vaya a implementar.
            motivo = 'no comprobado en valle' if en_valle is None and e.get('escalones') else ''
        elif cumple_tec:
            motivo = 'cumple, pero sin costo: ' + str(e.get('sin_costo') or 'falta su costo unitario')
        elif e.get('maxima') and e.get('fraccion') is None:
            motivo = 'cumple con la máxima; ' + str(e.get('sin_sortear') or 'no se sorteó')    # RF-71
        elif not e.get('maxima'):
            # 042:RF-140: una obra que no se pudo aplicar (el flujo no convergió) no trae motivos de la medida: se dice lo
            # que informó DIgSILENT, no una frase vacía (NJA202, 2026-12-04).
            motivo = 'no cumple con la máxima: ' + '; '.join(
                e.get('motivos') or [str(e.get('no_aplicada') or e.get('error') or '')])
        else:
            motivo = (f"cumple en el {100 * (e.get('fraccion') or 0):.0f} % de los sorteos "
                      f"(pide {100 * p.cumplimiento:.0f} %)")
        tabla.append({**e, 'factible': factible, 'motivo': motivo, 'plazo': plazo_de(e.get('escalones'), largo)})
    factibles = [t for t in tabla if t['factible']]
    # 098:RF-50: la que se aplica sale de las de corto plazo; una integral solo si ninguna de ellas cumple hoy, y se dice
    # que se adelanta la inversión de largo plazo (nunca se queda sin solución).
    de_corto = [t for t in factibles if t['plazo'] == 'corto']
    aviso_adelanta = (None if de_corto or not factibles else
                      'ninguna obra de corto plazo cumple hoy: se adelanta la inversión de largo plazo (098:RF-50)')
    factibles = de_corto or factibles
    if factibles:
        # 042:RF-56: la de menor costo anual. 063:RF-22 sigue en los bancos: en SM298 (2026-11-01) 128 m de
        # conductor salían más baratos, y el usuario pide los bancos si ya bastan.
        # 098:RF-37: la de corto plazo tiene que aguantar del año 0 al del periodo (4): entre las que se midieron, solo
        # las que llegan. CA191 (2026-11-07): la terna con la sección de 240 mm² cumplía hoy y fallaba en el año 7.
        llegan = [t for t in factibles if (t.get('horizonte') or {}).get('definitiva')]
        medidas = [t for t in factibles if t.get('horizonte')]
        aviso_periodo = None
        if medidas and not llegan:
            # 042:RF-129: LL202 (2026-11-30) aplicó la más barata, un regulador que no aguantaba ningún año del periodo,
            # frente a secciones que aguantaban más. Sin ninguna que llegue, la que aguanta más años; a igualdad, la regla
            # de siempre (grupo económico y costo).
            mas = max(int((t.get('horizonte') or {}).get('aguanta_anios') or 0) for t in medidas)
            llegan = [t for t in medidas if int((t.get('horizonte') or {}).get('aguanta_anios') or 0) == mas]
            aviso_periodo = (f'ninguna de las que cumplen hoy llega al año del periodo de corto plazo: se elige la que '
                             f'aguanta más años ({mas}) y, entre ellas, la más barata (098:RF-37, 042:RF-129)')
        base = llegan or factibles
        for t in factibles:
            if llegan and t not in llegan:
                h = t.get('horizonte') or {}
                t['motivo'] = ('cumple hoy y no llega al año del periodo de corto plazo'
                               + (f": {'; '.join(h.get('motivos') or [])[:200]}" if h.get('motivos') else '')
                               if h else 'sin medir si llega al año del periodo')
        mejor = min(base, key=lambda t: (grupo(t.get('escalones')), costo_comparable(t), t['nombre']))
        # 098:RF-37: en el estudio solo la de corto plazo; la de cada año futuro la plantea el PIDE (:func:`largo_plazo`
        # queda para esa ruta). Usuario, 2026-11-07: «en estos estudios solo haz el año cero».
        for t in base:
            if t is mejor:
                continue
            if grupo(t.get('escalones')) > grupo(mejor.get('escalones')):
                t['motivo'] = f"no hace falta: «{mejor['nombre']}» ya cumple en un escalón anterior"
            else:
                t['motivo'] = (f"cuesta más: {costo_comparable(t):,.0f} frente a {costo_comparable(mejor):,.0f}"
                               + (' en valor presente a 10 años' if (mejor['costo'] or {}).get('valor_presente')
                                  is not None else ' al año'))
        return {'elegida': mejor['nombre'], 'mas_cercana': None, 'tabla': tabla, **_marcas_de_valle(mejor, tabla),
                'por_escalon': resumen_por_escalon(tabla, mejor['nombre'], tuple(grupos) if grupos else None),                     # 042:RF-132
                **({'aviso_periodo': aviso_periodo} if aviso_periodo else {}),
                **({'aviso_adelanta': aviso_adelanta} if aviso_adelanta else {}),
                'alternativas': alternativas(tabla, mejor['nombre'], p)}
    # 063:RF-33: si alguna cumple con la máxima en DIgSILENT y tiene costo, se elige la primera por
    # el orden de prioridad aunque los sorteos no la confirmen, y se avisa para revisarlos; no se
    # pasa a otras obras ni a la SET nueva. SM298 (2026-11-01): banco 450 kvar + AA 120 mm² cumplía
    # con la máxima y los sorteos daban 94,5 % por un defecto de la evaluación, y el flujo saltaba
    # a la SET nueva.
    # 073:RF-18: aquí no entra lo que no cumple en valle.
    # 087:RF-49: solo con los sorteos cerca del criterio, como el 94,5 % de SM298. Pisco (2026-11-04): la sección de
    # CHI291 cumplía con la máxima del instante coincidente y solo en el 60 % de los sorteos, porque su demanda propia
    # llega a 2,9 veces ese punto; la regla la daba por solución y no se probaba nada más. Usuario: «acotar la regla».
    con_maxima = [t for t in tabla if t.get('maxima') and t.get('valle') is not False
                  and (t.get('costo') or {}).get('costo_anual') is not None
                  and (t.get('fraccion') is None or t['fraccion'] >= p.sorteos_decide_no)
                  and not t.get('error')]                                      # 087:RF-51: un error no es «sin sortear»
    if con_maxima:
        # 042:RF-134: también aquí mandan los años que aguanta (RF-37, RF-129). AL105 (Pisco, 2026-12-02): sin sorteos,
        # unos bancos que aguantaban 0 años se eligieron por ser el primer escalón, frente a la sección de 70 mm² que
        # aguantaba 4 y era definitiva.
        medidas = [t for t in con_maxima if t.get('horizonte')]
        if medidas:
            llegan = [t for t in medidas if (t['horizonte']).get('definitiva')]
            if not llegan:
                mas = max(int(t['horizonte'].get('aguanta_anios') or 0) for t in medidas)
                llegan = [t for t in medidas if int(t['horizonte'].get('aguanta_anios') or 0) == mas]
            con_maxima = llegan
        mejor = min(con_maxima, key=lambda t: (grupo(t.get('escalones')), t['costo']['costo_anual'], t['nombre']))
        mejor['motivo'] = (f"cumple con la máxima en DIgSILENT; los sorteos dieron "
                           f"{100 * (mejor.get('fraccion') or 0):.1f} % (pide {100 * p.cumplimiento:.0f} %): "
                           'se elige y hay que revisar los sorteos')
        return {'elegida': mejor['nombre'], 'mas_cercana': None, 'tabla': tabla, 'sin_confirmar_sorteos': True,
                **_marcas_de_valle(mejor, tabla), 'alternativas': alternativas(tabla, mejor['nombre'], p)}
    cercana = max(tabla, key=lambda t: (bool(t.get('maxima')) and t.get('valle') is not False, t.get('fraccion') or 0),
                  default=None)
    return {'elegida': None, 'mas_cercana': cercana['nombre'] if cercana else None, 'tabla': tabla,
            **_marcas_de_valle(None, tabla), 'alternativas': []}


def _marcas_de_valle(mejor: Mapping[str, Any] | None, tabla: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Lo que la elección dice del valle: la elegida sin comprobar (073:RF-24) y que el valle no
    aguanta los bancos que pide la máxima, con el hueco de los bancos por pasos (RF-20, RF-27)."""
    out: dict[str, Any] = {}
    if mejor is not None and mejor.get('valle') is None and mejor.get('escalones'):
        out['sin_comprobar_valle'] = True
    solo_bancos = [t for t in tabla if tuple(t.get('escalones') or ()) == ('bancos',)]
    if not any(t.get('factible') for t in solo_bancos):
        rechazadas = [t['nombre'] for t in solo_bancos if t.get('maxima') and t.get('valle') is False]
        if rechazadas:
            out['aviso_valle'] = (f"la máxima pide {', '.join(rechazadas)} y el valle no lo aguanta: sigue la escalera "
                                  '(073:RF-20). La obra de banco por pasos existe (011:RF-71, RF-72), pero esta '
                                  'escalera no la genera ni el oráculo la mide (073:RF-27).')
    return out

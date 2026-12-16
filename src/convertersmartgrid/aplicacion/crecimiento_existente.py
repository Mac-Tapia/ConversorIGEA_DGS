"""Crecimiento de cada alimentador en el proyecto existente, con su banda del 10 al 90 % (118:RF-18, RF-19).

En el flujo habitual el operador solo actualiza lo nuevo (tramos, cargas, demandas y crecimiento) sobre un proyecto que
ya está en DIgSILENT; la recalibración de ese proyecto aplica un factor de demanda por alimentador y año, sin tocar nada
físico. Ese factor salía de la tasa del perfil aunque el proyecto tuviera su proyección (031) guardada, y la búsqueda de
obras solo probaba el valor central: una obra que cumplía con él dejaba de cumplir en cuanto la demanda subía un poco.

Orden de las fuentes, por alimentador:

1. la tasa manual del operador, si la escribió (031:RF-40; la 118:RF-18 habla del caso sin ella, pero se respeta);
2. la proyección del proyecto (031: el mejor modelo por métricas), con sus cuantiles si los trae;
3. la tasa medida en la cabecera (029), **solo neta** de las cargas en bloque que entraron entre los años medidos y con
   años suficientes. Regla del usuario del 10-12: de 2025 a 2026 tres cabeceras subieron entre el 12 y el 16 % porque
   entraron clientes grandes, que ya llegan como cargas en bloque en su año; la tasa bruta los contaría dos veces. Sin el
   dato de lo que entró en bloque no se usa, y queda topada por la vegetativa («es un porcentaje alto por año»);
4. la tasa vegetativa del perfil, común a todos.

La banda sale de los cuantiles de la proyección (los del 5 y el 95 % que deja ``adaptadores/proyeccion_anual.py`` en cada
fila, llevados al 10 y al 90 % con la normal) o, sin ellos, de un bootstrap con semilla de los residuos del crecimiento
interanual de las máximas mensuales de la cabecera, con ``bootstrap_agrupado`` de la estadística común (044:RF-12).

Función pura: no lee ficheros ni el perfil. Quien la llama le pasa la proyección leída, las tasas de la 029 y la
vegetativa del perfil, y escribe en el registro el ``aviso`` de cada alimentador (118:RF-18). Esta capa no importa
adaptadores (002:RF-1), así que la suma de las filas de la proyección se repite aquí con la misma regla que
``_factores_de_filas`` de ``adaptadores/proyeccion_anual.py``; una prueba compara las dos.
"""
from __future__ import annotations

import hashlib
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from statistics import NormalDist
from typing import Any

from ..dominio.evaluacion_harness.estadistica import bootstrap_agrupado

ORIGEN_MANUAL = 'manual'
ORIGEN_PROYECCION = 'proyeccion'
ORIGEN_CABECERA = 'cabecera'
ORIGEN_VEGETATIVO = 'vegetativo'

BANDA_PROYECCION = 'cuantiles_de_la_proyeccion'
BANDA_BOOTSTRAP = 'bootstrap_de_la_cabecera'
BANDA_SIN_SERIE = 'sin_serie'

#: Años con medición que pide la tasa de cabecera para entrar. Con dos (2025 y 2026, el 10-12) el usuario pidió seguir con
#: la vegetativa «hasta tener un dataset de más años»: un solo cruce entre años no separa lo vegetativo de lo que entró.
ANIOS_MINIMOS_CABECERA = 3

#: Remuestras del bootstrap; con 2000 el cuantil del 10 % se mueve menos de una décima de punto entre semillas.
REMUESTRAS = 2000

#: Orígenes de la 029 que son una medida propia del alimentador; la «mediana del sistema» es de otros y no cuenta.
_MEDIDAS_PROPIAS = ('medida', 'fijas')

#: Las filas de la proyección traen la banda del 5 al 95 % (031:RF-5); la del 10 al 90 % se estrecha con la normal.
_DEL_95_AL_90 = NormalDist().inv_cdf(.9) / NormalDist().inv_cdf(.95)
_Z90 = NormalDist().inv_cdf(.9)


class CrecimientoError(ValueError):
    """Entrada que no permite dar un crecimiento: periodo o tasa vegetativa inválidos."""


@dataclass(frozen=True)
class FactorAnual:
    """El factor de la demanda de un año frente al año de la medición, con su banda del 10 al 90 %."""

    anio: int
    central: float
    p10: float
    p90: float


@dataclass(frozen=True)
class CrecimientoAlimentador:
    """El crecimiento de un alimentador año a año, de dónde salió y lo que se escribe en el registro (118:RF-18)."""

    alimentador: str
    origen: str
    tasa: float | None
    modelo: str | None
    banda: str
    anios: tuple[FactorAnual, ...]
    aviso: str

    def factor(self, anio: int, escenario: str = 'central') -> float:
        """El factor del año en el escenario ``central``, ``p10`` o ``p90``."""
        if escenario not in ('central', 'p10', 'p90'):
            raise CrecimientoError(f'escenario desconocido: {escenario!r} (central, p10 o p90)')
        for f in self.anios:
            if f.anio == anio:
                return getattr(f, escenario)
        raise CrecimientoError(f'{self.alimentador}: sin factor para el año {anio}')

    def sorteado(self, anio: int, u: float) -> float:
        """El factor del año para un cuantil ``u`` en (0, 1), dentro de la banda (118:RF-19).

        Lognormal partida: el 10 % da el P10, el 50 % el central y el 90 % el P90, cada lado con su ancho, porque la
        banda de la proyección no es simétrica. Los sorteos de Sobol (RF-17) le pasan su ``u``.
        """
        f = next((x for x in self.anios if x.anio == anio), None)
        if f is None:
            raise CrecimientoError(f'{self.alimentador}: sin factor para el año {anio}')
        u = min(max(float(u), 1e-9), 1 - 1e-9)
        z = NormalDist().inv_cdf(u)
        borde = f.p90 if z >= 0 else f.p10
        if borde <= 0 or f.central <= 0:
            return f.central
        ancho = abs(math.log(borde / f.central)) / _Z90
        return f.central * math.exp(z * ancho)


def _semilla_de(semilla: int, alimentador: str) -> int:
    """Una semilla por alimentador que no depende del orden en que llegan: el mismo trabajo da la misma banda."""
    return int(hashlib.sha256(f'{int(semilla)}:{alimentador}'.encode('utf-8')).hexdigest()[:12], 16)


def _proyeccion_por_alimentador(filas: Sequence[Mapping[str, Any]]) -> dict[str, dict[int, list]]:
    """P, P5 y P95 sumadas por alimentador y año, en una sola pasada por las filas (nada de recorrerlas por alimentador)."""
    por: dict[str, dict[int, list]] = {}
    for fila in filas:
        d = por.setdefault(str(fila['alimentador']), {})
        acc = d.setdefault(int(fila['anio']), [0.0, 0.0, 0.0, True])
        acc[0] += float(fila['p_kw'])
        q05, q95 = fila.get('p_q05_kw'), fila.get('p_q95_kw')
        if q05 is None or q95 is None:
            acc[3] = False
        else:
            acc[1] += float(q05)
            acc[2] += float(q95)
    return por


def _de_la_proyeccion(valores: Mapping[int, list], periodo: int) -> tuple[list[FactorAnual], bool] | None:
    """Los factores de los años 1 a ``periodo`` frente al primer año emitido, como ``_factores_de_filas`` (031, 042:RF-133),
    y si la banda es la propia de la proyección; ``None`` si le falta algún año o su base no es positiva."""
    if not valores:
        return None
    base = min(valores)
    p0 = valores[base][0]
    if p0 <= 0 or any(base + k not in valores for k in range(1, periodo + 1)):
        return None
    con_banda = all(valores[base + k][3] for k in range(1, periodo + 1))
    salida = []
    for k in range(1, periodo + 1):
        p, q05, q95, _ = valores[base + k]
        central = p / p0
        if con_banda:
            p10 = max(0.0, p - (p - q05) * _DEL_95_AL_90) / p0
            p90 = (p + (q95 - p) * _DEL_95_AL_90) / p0
        else:
            p10 = p90 = central
        salida.append(FactorAnual(k, central, min(p10, central), max(p90, central)))
    return salida, con_banda


def _residuos_de_la_cabecera(maximas: Mapping[int, Mapping[int, float]] | None) -> tuple[list[float], list[int]]:
    """El crecimiento interanual en logaritmo de cada mes medido en dos años seguidos, menos su media, y su mes.

    Mes contra el mismo mes del año anterior, como la 029:RF-2: comparar un año entero con medio año daba un crecimiento
    falso. Restar la media deja solo la dispersión; el salto de un cliente grande que entró se va con ella.
    """
    if not maximas:
        return [], []
    anios = sorted(int(a) for a in maximas)
    crec, meses = [], []
    for a, b in zip(anios, anios[1:]):
        ma, mb = maximas[a] or {}, maximas[b] or {}
        for m in sorted(set(ma) & set(mb)):
            x, y = ma[m], mb[m]
            if x is not None and y is not None and x > 0 and y > 0:
                crec.append(math.log(float(y) / float(x)) / (b - a))
                meses.append(int(m))
    if len(crec) < 2:
        return [], []
    media = math.fsum(crec) / len(crec)
    return [g - media for g in crec], meses


def _banda_bootstrap(maximas, semilla: int, remuestras: int) -> tuple[float, float] | None:
    """Los cuantiles del 10 y el 90 % del error de la tasa anual en logaritmo, por bootstrap agrupado por mes."""
    residuos, meses = _residuos_de_la_cabecera(maximas)
    if not residuos:
        return None
    r = bootstrap_agrupado(residuos, meses, remuestras=remuestras, confianza=.8, semilla=semilla)
    if r['status'] != 'OK':
        return None
    lo, hi = r['ic95']
    return min(lo, 0.0), max(hi, 0.0)


def _por_tasa(tasa: float, periodo: int, banda: tuple[float, float] | None) -> list[FactorAnual]:
    """``(1 + tasa)^k`` y, con banda, el error de la tasa acumulado en los ``k`` años (la tasa es la misma cada año)."""
    salida = []
    for k in range(1, periodo + 1):
        central = (1.0 + tasa) ** k
        if banda is None:
            salida.append(FactorAnual(k, central, central, central))
        else:
            salida.append(FactorAnual(k, central, central * math.exp(k * banda[0]), central * math.exp(k * banda[1])))
    return salida


def _con_banda_bootstrap(factores: Sequence[FactorAnual], banda: tuple[float, float] | None) -> list[FactorAnual]:
    """La banda del bootstrap alrededor de unos factores centrales (la proyección sin cuantiles)."""
    if banda is None:
        return list(factores)
    return [FactorAnual(f.anio, f.central, f.central * math.exp(f.anio * banda[0]), f.central * math.exp(f.anio * banda[1]))
            for f in factores]


def _tasa_neta_de_cabecera(medida: Mapping[str, Any] | None, bloque: float | None, minimos: int) -> tuple[float | None, str]:
    """La tasa de cabecera neta de lo que entró en bloque, o ``None`` y por qué no vale (regla del 10-12)."""
    if not medida or medida.get('tasa') is None:
        return None, 'sin tasa medida en la cabecera'
    if medida.get('origen') not in _MEDIDAS_PROPIAS:
        return None, f"la tasa de la cabecera es «{medida.get('origen')}», no una medida propia"
    anios = medida.get('anios') or []
    medidos = int(anios[-1]) - int(anios[0]) + 1 if len(anios) >= 2 else len(anios)
    if len(anios) < 2 or medidos < minimos:
        return None, f'la cabecera tiene {medidos} años medidos y hacen falta {minimos}'
    if bloque is None:
        return None, 'falta lo que entró en bloque entre los años medidos: la tasa bruta lo contaría dos veces'
    antes, despues = medida.get('max_anterior_kw'), medida.get('max_ultimo_kw')
    if not antes or not despues or antes <= 0:
        return None, 'la cabecera no trae sus máximas'
    neto = float(despues) - float(bloque)
    if neto <= 0:
        return None, 'lo que entró en bloque supera la máxima medida'
    return (neto / float(antes)) ** (1.0 / (int(anios[-1]) - int(anios[0]))) - 1.0, ''


def crecimiento_del_existente(alimentadores: Sequence[str], periodo: int, *, tasa_vegetativa: float,
                              filas_proyeccion: Sequence[Mapping[str, Any]] = (), modelo: str | None = None,
                              tasas_cabecera: Mapping[str, Mapping[str, Any]] | None = None,
                              kw_en_bloque: Mapping[str, float] | None = None,
                              maximas_mensuales: Mapping[str, Mapping[int, Mapping[int, float]]] | None = None,
                              tasas_manuales: Mapping[str, float] | None = None, tope_cabecera: float | None = None,
                              anios_minimos_cabecera: int = ANIOS_MINIMOS_CABECERA, semilla: int = 0,
                              remuestras: int = REMUESTRAS) -> dict[str, CrecimientoAlimentador]:
    """El crecimiento de cada alimentador en los años 1 a ``periodo``, con su P10 y P90 y su origen (118:RF-18, RF-19).

    - ``filas_proyeccion``: las filas (y las del corto plazo) de la proyección del proyecto (031), tal como las deja
      ``proyeccion_del_corto_plazo``; ``modelo``, su modelo elegido.
    - ``tasas_cabecera``: la salida de ``aplicacion.crecimiento.tasas_por_alimentador`` (029).
    - ``kw_en_bloque``: lo que entró en bloque en cada alimentador entre los años de su tasa de cabecera; sin él la tasa
      de cabecera no se usa (nunca bruta). Un 0 explícito dice que no entró nada.
    - ``maximas_mensuales``: alimentador → año → mes → máxima (kW) de la cabecera, para la banda por bootstrap.
    - ``tope_cabecera``: el máximo que puede dar la tasa de cabecera; por defecto, la vegetativa.

    Devuelve un ``CrecimientoAlimentador`` por alimentador, en orden de nombre.
    """
    periodo = int(periodo)
    if periodo < 1:
        raise CrecimientoError(f'el periodo debe ser de al menos un año, no {periodo}')
    vegetativa = float(tasa_vegetativa)
    if not math.isfinite(vegetativa) or vegetativa <= -1:
        raise CrecimientoError(f'tasa vegetativa inválida: {tasa_vegetativa!r}')
    tope = vegetativa if tope_cabecera is None else float(tope_cabecera)
    proyeccion = _proyeccion_por_alimentador(filas_proyeccion)
    tasas_cabecera, kw_en_bloque = tasas_cabecera or {}, kw_en_bloque or {}
    maximas_mensuales, tasas_manuales = maximas_mensuales or {}, tasas_manuales or {}
    salida: dict[str, CrecimientoAlimentador] = {}
    for a in sorted({str(x) for x in alimentadores}):
        banda_b = _banda_bootstrap(maximas_mensuales.get(a), _semilla_de(semilla, a), int(remuestras))
        tipo_b = BANDA_BOOTSTRAP if banda_b else BANDA_SIN_SERIE
        sin_banda = '' if banda_b else '; sin serie de cabecera para su banda, P10 y P90 iguales al central'
        manual = tasas_manuales.get(a)
        if manual is not None:
            t = float(manual)
            salida[a] = CrecimientoAlimentador(a, ORIGEN_MANUAL, t, None, tipo_b, tuple(_por_tasa(t, periodo, banda_b)),
                                               f'{a}: crecimiento con la tasa manual del operador, {100 * t:.2f} %/año{sin_banda}.')
            continue
        de_la_proy = _de_la_proyeccion(proyeccion.get(a) or {}, periodo)
        if de_la_proy is not None:
            factores, propia = de_la_proy
            equivalente = factores[-1].central ** (1 / periodo) - 1 if factores[-1].central > 0 else None
            if propia:
                tipo, nota = BANDA_PROYECCION, '; banda 10–90 % de sus cuantiles'
            else:
                factores, tipo, nota = _con_banda_bootstrap(factores, banda_b), tipo_b, (
                    '; banda 10–90 % por bootstrap de la cabecera' if banda_b else sin_banda)
            texto = '' if equivalente is None else f', {100 * equivalente:.2f} %/año equivalente'
            salida[a] = CrecimientoAlimentador(a, ORIGEN_PROYECCION, equivalente, modelo, tipo, tuple(factores),
                                               f'{a}: crecimiento de la proyección ({modelo or "modelo elegido"}){texto}{nota}.')
            continue
        neta, motivo = _tasa_neta_de_cabecera(tasas_cabecera.get(a), kw_en_bloque.get(a), int(anios_minimos_cabecera))
        if neta is not None:
            t = min(neta, tope)
            topada = f' (medida {100 * neta:.2f} %, topada en {100 * tope:.2f} %)' if neta > tope else ''
            salida[a] = CrecimientoAlimentador(
                a, ORIGEN_CABECERA, t, None, tipo_b, tuple(_por_tasa(t, periodo, banda_b)),
                f'{a}: sin proyección, crecimiento de la cabecera neto de lo que entró en bloque, {100 * t:.2f} %/año'
                f'{topada}{sin_banda}.')
            continue
        salida[a] = CrecimientoAlimentador(
            a, ORIGEN_VEGETATIVO, vegetativa, None, tipo_b, tuple(_por_tasa(vegetativa, periodo, banda_b)),
            f'{a}: sin proyección y {motivo}; crecimiento vegetativo del perfil, {100 * vegetativa:.2f} %/año{sin_banda}.')
    return salida


def factores_del_escenario(crecimientos: Mapping[str, CrecimientoAlimentador], anio: int,
                           escenario: str = 'central') -> dict[str, float]:
    """El factor de cada alimentador en un año y escenario: ``central`` para la recalibración del existente (solo el
    factor, nada físico) y ``p90`` para que la búsqueda de obras pruebe la demanda alta (118:RF-19)."""
    return {a: c.factor(anio, escenario) for a, c in sorted(crecimientos.items())}

"""Lo que la Norma Tarifas (RCD 217-2013-OS/CD) fija para el PIT y el código lee del registro, no de la entrada
(107:RF-20, T32).

- Los años de la programación de la demanda (art. 5.9.4: los años 1, 2, 3, 4, 5, 8 y 10 del horizonte) y el horizonte
  de la comparación de alternativas (art. 3.14: 10 años). El año 1 es el primero pedido; un año pedido que no es de la
  programación no se diagnostica, y los de la programación que faltan se avisan.
- El factor de potencia de las barras de MT de las SET (art. 12.1.8.c: 0,95) en la demanda que se reparte a ellas.
- El N-1 solo donde la norma lo exige (art. 12.3.1, en la 018-2018: la transmisión que atienda más de 30 MW): para cada
  elemento, su flujo en el caso base.
- El criterio de la comparación (5.9.3), el costo total (11.3), el método del COyM (17.2) y la fuente de la tasa (24.2)
  se leen y se citan; si el registro dice otro criterio que el que aplica el código, se avisa.

Sin una regla en el registro, el cálculo sigue como antes y lo dice: nada se inventa.
"""
from __future__ import annotations

import calendar
import math
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ..registro_normativo import RegistroError, RegistroNormativo, ReglaAmbigua

ANIOS = 'pit.anios_programacion_demanda'
HORIZONTE = 'pit.horizonte_alternativas_anios'
FACTOR_POTENCIA = 'pit.factor_potencia_barras_mt'
N1 = 'pit.n1_demanda_min_mw'
#: Coeficientes de la expresión empírica del factor de pérdidas (art. 21.2): fperd = a·FC + b·FC².
FACTOR_PERDIDAS = 'pit.factor_perdidas'
#: Niveles de tensión regulatorios (art. 12.1.1), para la inversión por nivel del F-205.
NIVELES = 'pit.niveles_tension_kv'
#: La definición «Nivel de Tensión» del 29.2 (MAT de su lista; AT de 30 a menos de 138 kV; MT de más de 1 a menos de
#: 30 kV; BT hasta 1 kV). Una sola regla para el diagnóstico, los formatos y las tarifas: el 08-12 había tres copias en
#: el registro con tres formas distintas y una podía cambiar sin las otras.
NIVELES_29_2 = 'pit.diagnostico.niveles_tension_rangos_kv'
#: Las reglas de la comparación que el código aplica y el expediente cita (5.9.3, 11.3, 17.2 y 24.2).
CITADAS = ('pit.criterio_alternativas', 'pit.costo_total', 'pit.coym_metodo', 'pit.tasa_actualizacion_fuente')
#: El criterio que aplica ``alternativas.evaluar``: el mínimo valor presente de inversión, COyM y pérdidas.
CRITERIO_DEL_CODIGO = 'minimo_costo_total_inversion_coym_perdidas'


def valor(registro: RegistroNormativo | None, clave: str, fecha: str | None = None) -> Any:
    """El valor vigente de ``clave``, o ``None`` si el registro no la trae (una ambigua sube: RN-AMB)."""
    if registro is None:
        return None
    try:
        return registro.regla(clave, fecha).regla.valor
    except ReglaAmbigua:
        raise  # varias normas vigentes a la vez: no es una regla que falte (RN-AMB)
    except RegistroError:
        return None


def nivel_29_2(kv: Any, rangos: Mapping[str, Mapping[str, Any]]) -> str | None:
    """MAT, AT, MT o BT de una tensión con los rangos de ``NIVELES_29_2``; ``None`` si no cae en ninguno (200 kV no es
    una MAT de la lista ni es AT). Por qué no la lista del 12.1.1: es la de diseño, y una red existente de 66 o 69 kV
    es AT; sin esta definición sus elementos se quedaban sin nivel."""
    if kv is None or isinstance(kv, bool) or not isinstance(kv, (int, float)):
        return None
    kv = float(kv)
    if any(abs(kv - float(v)) <= 1e-3 * float(v) for v in (rangos.get('MAT') or {}).get('kv') or ()):
        return 'MAT'
    at, mt, bt = rangos.get('AT') or {}, rangos.get('MT') or {}, rangos.get('BT') or {}
    if at and float(at['desde_kv']) <= kv < float(at['menor_que_kv']):
        return 'AT'
    if mt and float(mt['mayor_que_kv']) < kv < float(mt['menor_que_kv']):
        return 'MT'
    if bt and kv <= float(bt['hasta_kv']):
        return 'BT'
    return None


def _falta(clave: str) -> str:
    return f'el registro no trae {clave}: se sigue con lo pedido y la norma no se comprueba'


def anios_de_programacion(registro: RegistroNormativo | None, pedidos: Iterable[int],
                          fecha: str | None = None) -> tuple[list[int], list[str]]:
    """Los años del diagnóstico según el art. 5.9.4, con el año 1 en el primero pedido: de lo pedido, los que son años
    de la programación. Los pedidos que no lo son quedan fuera y se avisan, y también los de la norma que no se pidieron."""
    pedidos = sorted({int(a) for a in pedidos})
    relativos = valor(registro, ANIOS, fecha)
    if not pedidos:
        return pedidos, []
    if not relativos:
        return pedidos, [_falta(ANIOS)] if registro is not None else []
    primero = pedidos[0]
    norma = [primero - 1 + int(k) for k in relativos]
    usados = [a for a in pedidos if a in norma]
    fuera = [a for a in pedidos if a not in norma]
    faltan = [a for a in norma if a not in pedidos]
    avisos = []
    if fuera:
        avisos.append(f'los años {fuera} no son de la programación de la norma (años {list(relativos)} del horizonte, '
                      f'art. 5.9.4 de la RCD 217-2013): no se diagnostican')
    if faltan:
        avisos.append(f'faltan los años {faltan} de la programación de la norma (art. 5.9.4 de la RCD 217-2013): '
                      'pídalos con su demanda proyectada')
    return usados, avisos


def anios_de_alternativas(registro: RegistroNormativo | None, anios: Sequence[int],
                          fecha: str | None = None) -> tuple[list[int], list[str]]:
    """Los años de la comparación de alternativas, dentro de su horizonte (art. 3.14); los de más allá se avisan."""
    anios = sorted(int(a) for a in anios)
    horizonte = valor(registro, HORIZONTE, fecha)
    if not anios or horizonte is None:
        return anios, [_falta(HORIZONTE)] if registro is not None and anios else []
    tope = anios[0] - 1 + int(horizonte)
    fuera = [a for a in anios if a > tope]
    dentro = [a for a in anios if a <= tope]
    if not fuera:
        return dentro, []
    return dentro, [f'los años {fuera} pasan del horizonte de las alternativas ({horizonte} años, art. 3.14 de la RCD '
                    f'217-2013): no entran en la comparación']


def anios_del_horizonte(registro: RegistroNormativo | None, anios: Sequence[int],
                        fecha: str | None = None) -> list[int]:
    """Todos los años de la comparación (art. 3.14: 10 años desde el primero pedido), no solo los del diagnóstico
    (107:RF-67). Sin la regla del horizonte, del primero al último pedido: no se supone ningún horizonte."""
    anios = sorted({int(a) for a in anios})
    if not anios:
        return []
    horizonte = valor(registro, HORIZONTE, fecha)
    ultimo = anios[0] - 1 + int(horizonte) if horizonte is not None else anios[-1]
    return list(range(anios[0], ultimo + 1))


def interpolar(valores: Mapping[int, float], anios: Sequence[int]
               ) -> tuple[dict[int, float], dict[int, str], list[int]]:
    """Los valores de ``anios``: los dados, los de un año entre dos dados en línea recta entre ellos (107:RF-68), y los
    que caen antes del primero o después del último, como faltantes (107:RF-69): extrapolar no lo permite la norma.
    Devuelve (valores, origen de cada año, faltantes)."""
    dados = sorted(valores)
    salida: dict[int, float] = {}
    origen: dict[int, str] = {}
    faltan: list[int] = []
    for a in anios:
        if a in valores:
            salida[a], origen[a] = float(valores[a]), 'flujo'
            continue
        antes = [d for d in dados if d < a]
        despues = [d for d in dados if d > a]
        if not antes or not despues:
            faltan.append(a)
            continue
        x0, x1 = antes[-1], despues[0]
        salida[a] = valores[x0] + (valores[x1] - valores[x0]) * (a - x0) / (x1 - x0)
        origen[a] = f'interpolado en línea recta entre {x0} y {x1} (sin demanda proyectada ese año)'
    return salida, origen, faltan


def horas_del_anio(anio: int) -> int:
    """T del art. 21.3: el número de horas del año calendario (8784 en uno bisiesto)."""
    return 8784 if calendar.isleap(int(anio)) else 8760


def factor_de_carga(energia_mwh: float, pmax_mw: float, anio: int) -> float:
    """FC del art. 21.3: Ei / (Pmaxi · T). Un FC fuera de (0, 1] es un dato incoherente, no un FC."""
    if pmax_mw <= 0:
        raise ValueError(f'potencia máxima {pmax_mw} MW en {anio}: sin ella no hay factor de carga')
    fc = float(energia_mwh) / (float(pmax_mw) * horas_del_anio(anio))
    if not 0 < fc <= 1:
        raise ValueError(f'factor de carga {fc:.4f} en {anio} (energía {energia_mwh} MWh, máxima {pmax_mw} MW): '
                         'tiene que estar entre 0 y 1')
    return fc


def factor_de_perdidas(fc: float, coeficientes: Mapping[str, float]) -> float:
    """fperd del art. 21.2: a·FC + b·FC², con a y b de la regla ``pit.factor_perdidas`` (0,3 y 0,7 en la 217-2013)."""
    return float(coeficientes['a']) * fc + float(coeficientes['b']) * fc ** 2


def factor_potencia(registro: RegistroNormativo | None, fecha: str | None = None) -> float | None:
    """El factor de potencia de las barras de MT de las SET (art. 12.1.8.c), o ``None`` sin la regla."""
    fp = valor(registro, FACTOR_POTENCIA, fecha)
    return float(fp) if fp is not None else None


def q_con_factor(p_mw: float, fp: float) -> float:
    """La Q (Mvar) de una P (MW) con factor de potencia ``fp`` inductivo."""
    return p_mw * math.tan(math.acos(fp))


def elementos_con_n1(registro: RegistroNormativo | None, flujos: Mapping[str, tuple[float, float]],
                     candidatos: Sequence[str], fecha: str | None = None,
                     enlaces: Mapping[str, tuple[str, str]] | None = None,
                     extremos: Mapping[str, tuple[float, float]] | None = None) -> tuple[list[str], str]:
    """Los elementos cuyo N-1 exige la norma (art. 12.3.1: más de ``pit.n1_demanda_min_mw`` MW en el caso base), y un
    aviso con los que quedan fuera. Sin la regla, todos y el aviso lo dice.

    107:RF-284: el artículo habla de «la transmisión que atienda» esa demanda: con ``enlaces`` (elemento → enlace y
    circuito) cuenta la suma de los circuitos del enlace, no cada uno; una doble terna de 25 MW por circuito atiende 50.
    107:RF-305: «atienda» es lo que entrega: con ``extremos`` (elemento → MW en cada extremo) cuenta el menor, sin las pérdidas
    del propio elemento. El 25-12, un banco subía de 29,6 a 30,004 MW la salida de una línea que entregaba 27,7.
    107:RF-285: sin flujos (el caso base no converge) no se sabe qué atiende cada uno, y se dice."""
    minimo = valor(registro, N1, fecha)
    if minimo is None:
        return list(candidatos), _falta(N1) if registro is not None else ''
    if candidatos and not flujos:
        return [], 'N-1 sin evaluar: el caso base no converge y no se sabe qué elementos atienden más de ' + f'{minimo} MW'
    enlaces, circuitos = enlaces or {}, {}
    for e, (p, *_q) in flujos.items():
        enlace, circuito = enlaces.get(e, (e, e))
        de = circuitos.setdefault(enlace, {})
        atiende = min(abs(float(x)) for x in (extremos or {}).get(e) or (p,))
        de[circuito] = max(de.get(circuito, 0.0), atiende)
    exigen = [e for e in candidatos if sum(circuitos.get(enlaces.get(e, (e, e))[0], {}).values()) > float(minimo)]
    fuera = len(candidatos) - len(exigen)
    aviso = (f'N-1 solo en los {len(exigen)} elementos que atienden más de {minimo} MW en el caso base (art. 12.3.1, '
             f'RCD 018-2018); {fuera} quedan fuera') if fuera else ''
    return exigen, aviso


def reglas_citadas(registro: RegistroNormativo | None, fecha: str | None = None) -> tuple[list[str], list[str]]:
    """Las reglas de la comparación que el registro trae (para citarlas) y los avisos: las que faltan y un criterio que
    no es el que aplica el código."""
    presentes, avisos = [], []
    for clave in CITADAS:
        if valor(registro, clave, fecha) is None:
            avisos.append(f'el registro no trae {clave}: la comparación no la cita')
        else:
            presentes.append(clave)
    criterio = valor(registro, 'pit.criterio_alternativas', fecha)
    if criterio is not None and criterio != CRITERIO_DEL_CODIGO:
        avisos.append(f'el registro dice el criterio {criterio!r} y el código ordena por {CRITERIO_DEL_CODIGO!r}: '
                      'revise la comparación')
    return presentes, avisos

"""Corrección aprendida del oráculo de obras con lo medido en DIgSILENT (spec 118, RF-3 y RF-4).

El 2026-12-15, de 842 variantes medidas en DIgSILENT el oráculo acertó el 65 %: la tensión mínima que juzga el oráculo
salía entre +0,006 y +0,03 p.u. más alta que la de DIgSILENT según la clase de obra, y una variante que el oráculo daba
por buena a 0,952 la rechazaba DIgSILENT. Este módulo aprende ese sesgo por clase de obra (bancos, sección, terna,
regulador y sus combinaciones) desde las ``variantes_medidas.jsonl`` (087:RF-17), con un margen que cubre el 95 % de lo
medido, y lo resta antes de juzgar «factible».

Es estadística simple y auditable, no una red (plan de la 118): 842 filas de unos pocos sistemas no bastan para una red
y cada decisión debe poder explicarse. La corrección solo se usa si, validada dejando fuera cada sistema, sube la
concordancia frente al oráculo sin corregir (RF-4): DIgSILENT rechaza también por cargabilidad y por sus sorteos, y eso
la tensión no lo arregla.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from convertersmartgrid.dominio.concordancia_oraculo import (
    SIN_MOTIVO,
    SIN_VERSION,
    wilson_inferior,
)

#: 118:RF-3: la fracción de lo medido que debe cubrir el margen.
COBERTURA = 0.95
#: 118:RF-3: las filas medidas que necesita una clase de obra para tener su propia corrección; con menos, la de todas.
#: Con 20 filas, el cuantil del 95 % por rango cae en la fila 19: menos filas darían como margen el máximo de lo medido.
FILAS_MINIMAS_CLASE = 20
#: La clase de las variantes sin obras de las cuatro familias, y la que se usa cuando una clase no tiene filas bastantes.
SIN_OBRAS = 'sin obras'
GLOBAL = 'global'
#: Las familias de obra que dan la clase, con el rasgo de ``modelo_obras.RASGOS`` que dice si la variante la trae.
FAMILIAS = (('bancos', 'bancos'), ('seccion', 'km_seccion'), ('terna', 'km_terna'), ('regulador', 'reguladores'))
#: Los motivos del oráculo que son solo de tensión (087:RF-64): una variante rechazada por ellos puede pasar a «factible»
#: si la tensión corregida queda en límites; una rechazada por cargabilidad o por no converger, no.
MOTIVOS_DE_TENSION = frozenset({'tension_carga_nueva'})
#: 118:RF-4: el prefijo de la corrida (``AAAAMMDD-HHMMSS_``) que lleva el nombre del sistema en las filas. Dos corridas del
#: mismo sistema son el mismo sistema: dejar fuera solo una corrida dejaría las otras en el aprendizaje y la validación
#: no diría cómo le va a un sistema que no se ha medido.
_CORRIDA = re.compile(r'^\d{8}-\d{6}_')


def clase_de(rasgos: Mapping[str, Any]) -> str:
    """118:RF-3: la clase de obra de una variante: las familias que trae, unidas por ``+`` (``'bancos+terna'``)."""
    familias = [nombre for nombre, rasgo in FAMILIAS if float(rasgos.get(rasgo) or 0.0) > 0.0]
    return '+'.join(familias) or SIN_OBRAS


def tension_del_oraculo(fila: Mapping[str, Any]) -> float | None:
    """La tensión mínima con la que juzgó el oráculo: la de las barras que juzga el criterio (087:RF-69) o, en las filas
    que no la traen, la de todo el sistema; ``None`` sin ninguna."""
    rasgos = fila.get('rasgos') or {}
    for clave in ('v_min_juzgadas', 'v_min'):
        v = rasgos.get(clave)
        if v is not None and float(v) > 0.0:
            return float(v)
    return None


def residuo(fila: Mapping[str, Any]) -> float | None:
    """118:RF-3: la tensión del oráculo menos la que midió DIgSILENT; ``None`` sin las dos.

    Las dos en las mismas barras, las de las cargas nuevas (``u_min_juzgadas``). Las filas de antes del 2026-12-19 no la
    traen y se comparan, como entonces, con la mínima de toda la media."""
    v = tension_del_oraculo(fila)
    medido = fila.get('digsilent') or {}
    u = medido.get('u_min_juzgadas') if (fila.get('rasgos') or {}).get('v_min_juzgadas') else None
    u = medido.get('u_min_mt') if u is None else u
    if v is None or u is None or isinstance(u, bool):
        return None
    return v - float(u)


def _cuantil(valores: Sequence[float], q: float) -> float:
    """El cuantil empírico por rango (el valor medido, sin interpolar): con él, al menos ``q`` de lo medido queda por
    debajo, que es lo que promete el margen."""
    orden = sorted(valores)
    return orden[max(0, min(len(orden) - 1, math.ceil(q * len(orden)) - 1))]


def _mediana(valores: Sequence[float]) -> float:
    orden = sorted(valores)
    m = len(orden) // 2
    return orden[m] if len(orden) % 2 else (orden[m - 1] + orden[m]) / 2


def _medida(residuos: Sequence[float], cobertura: float) -> dict[str, Any]:
    sesgo = _mediana(residuos)
    cuantil = _cuantil(residuos, cobertura)
    return {'n': len(residuos), 'sesgo': sesgo, 'margen': cuantil - sesgo, 'resta': cuantil}


def aprender(filas: Iterable[Mapping[str, Any]], minimo: int = FILAS_MINIMAS_CLASE,
             cobertura: float = COBERTURA) -> dict[str, Any]:
    """118:RF-3: por clase de obra, el sesgo (mediana del residuo) y el margen que cubre ``cobertura`` de lo medido.

    ``resta`` = sesgo + margen es lo que :func:`corregir` resta: el cuantil ``cobertura`` del residuo, de modo que la
    tensión corregida no supera la de DIgSILENT en ese porcentaje de lo medido. Una clase con menos de ``minimo`` filas
    usa la corrección de todas (``de: 'global'``). Sin ninguna fila con las dos tensiones, la corrección está vacía y
    :func:`corregir` no cambia nada.
    """
    por_clase: dict[str, list[float]] = defaultdict(list)
    todos: list[float] = []
    for f in filas:
        r = residuo(f)
        if r is None:
            continue
        por_clase[clase_de(f.get('rasgos') or {})].append(r)
        todos.append(r)
    if not todos:
        return {'cobertura': cobertura, 'minimo': minimo, 'n': 0, GLOBAL: None, 'clases': {}}
    general = _medida(todos, cobertura)
    clases = {}
    for clase, rs in sorted(por_clase.items()):
        clases[clase] = ({**_medida(rs, cobertura), 'de': clase} if len(rs) >= minimo
                         else {**general, 'n': len(rs), 'de': GLOBAL})
    return {'cobertura': cobertura, 'minimo': minimo, 'n': len(todos), GLOBAL: general, 'clases': clases}


def corregir(v_min_oraculo: float, clase: str, correccion: Mapping[str, Any]) -> float:
    """118:RF-3: la tensión del oráculo menos lo aprendido para su clase (o lo de todas, si la clase no se midió)."""
    medida = (correccion.get('clases') or {}).get(clase) or correccion.get(GLOBAL)
    return float(v_min_oraculo) - float(medida['resta']) if medida else float(v_min_oraculo)


def juzgar(fila: Mapping[str, Any], correccion: Mapping[str, Any], tension_min_pu: float) -> bool:
    """118:RF-3: si la variante es factible con la tensión corregida.

    La corrección solo cambia el veredicto cuando mueve la tensión a través del límite: una «factible» cuya tensión
    corregida baja de ``tension_min_pu`` pasa a no factible, y una rechazada solo por la tensión de sus cargas nuevas
    pasa a factible si la corregida queda en límites. Lo demás se queda como lo juzgó el oráculo: si aceptó una variante
    ya por debajo del límite (sin cargas nuevas, la mínima es la de barras que ya estaban bajas y no empeoran), la
    tensión no fue su criterio; y un rechazo por cargabilidad o por no converger no lo arregla la tensión.
    """
    rasgos = fila.get('rasgos') or {}
    oraculo = bool(float(rasgos.get('oraculo_cumple') or 0.0))
    v = tension_del_oraculo(fila)
    if v is None:
        return oraculo
    vc = corregir(v, clase_de(rasgos), correccion)
    if oraculo:
        return not (v >= tension_min_pu > vc)
    motivos = set(fila.get('motivo_oraculo') or ())
    return bool(motivos) and motivos <= MOTIVOS_DE_TENSION and vc >= tension_min_pu > v


def grupo_de(fila: Mapping[str, Any]) -> str:
    """118:RF-4: el sistema de la fila sin el prefijo de su corrida."""
    return _CORRIDA.sub('', str(fila.get('sistema') or ''))


def _juzgables(filas: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [f for f in filas if 'cumple' in f and 'oraculo_cumple' in (f.get('rasgos') or {})]


def _cuenta(pares: Sequence[tuple[bool, bool]]) -> dict[str, Any]:
    """Concordancia de pares (veredicto, DIgSILENT)."""
    n = len(pares)
    aciertos = sum(a == d for a, d in pares)
    return {'n': n, 'aciertos': aciertos, 'concordancia': aciertos / n if n else None,
            'wilson_inferior': wilson_inferior(aciertos, n),
            'falsos_factibles': sum(a and not d for a, d in pares),
            'falsos_infactibles': sum(d and not a for a, d in pares)}


def validar_por_grupos(filas: Iterable[Mapping[str, Any]], tension_min_pu: float, minimo: int = FILAS_MINIMAS_CLASE,
                       cobertura: float = COBERTURA) -> dict[str, Any]:
    """118:RF-4: la concordancia con la corrección aprendida dejando fuera cada sistema, frente al oráculo sin corregir.

    Cada sistema se juzga con la corrección aprendida de los demás. Devuelve ``sin_corregir`` y ``corregida`` (``n``,
    ``aciertos``, ``concordancia``, ``wilson_inferior``, falsos factibles y no factibles), lo mismo ``por_grupo`` y
    ``por_version`` del oráculo, y
    ``cambios``: cuántos veredictos movió la corrección y de qué lado (``arreglados``: falsos factibles que pasan a
    acierto; ``estropeados``: aciertos que pasan a falsos no factibles, más los inversos), con los motivos de DIgSILENT
    de los falsos factibles que quedan, porque la corrección solo mueve la tensión y DIgSILENT rechaza también por
    cargabilidad y por sorteos.
    """
    todas = _juzgables(filas)
    grupos: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for f in todas:
        grupos[grupo_de(f)].append(f)
    pares_sin: list[tuple[bool, bool]] = []
    pares_con: list[tuple[bool, bool]] = []
    por_grupo: dict[str, Any] = {}
    por_version: dict[str, tuple[list, list]] = defaultdict(lambda: ([], []))
    cambios = {'arreglados': 0, 'estropeados': 0, 'a_factible_bien': 0, 'a_factible_mal': 0}
    motivos_quedan: dict[str, int] = defaultdict(int)
    for g, propias in sorted(grupos.items()):
        correccion = aprender([f for h, fs in grupos.items() if h != g for f in fs], minimo, cobertura)
        sin_g, con_g = [], []
        for f in propias:
            oraculo, dig = bool(float(f['rasgos']['oraculo_cumple'])), bool(f['cumple'])
            corregido = juzgar(f, correccion, tension_min_pu)
            sin_g.append((oraculo, dig))
            con_g.append((corregido, dig))
            # Por versión del oráculo: lo que gana con los oráculos de antes no dice lo que gana el vigente (082:RF-118).
            version = str(f.get('version_oraculo') or SIN_VERSION)
            por_version[version][0].append((oraculo, dig))
            por_version[version][1].append((corregido, dig))
            if oraculo and not corregido:
                cambios['arreglados' if not dig else 'estropeados'] += 1
            elif corregido and not oraculo:
                cambios['a_factible_bien' if dig else 'a_factible_mal'] += 1
            if corregido and not dig:
                for clase in (f.get('motivo_digsilent') or [SIN_MOTIVO]):
                    motivos_quedan[str(clase)] += 1
        por_grupo[g] = {'sin_corregir': _cuenta(sin_g), 'corregida': _cuenta(con_g),
                        'filas_aprendidas': correccion['n']}
        pares_sin += sin_g
        pares_con += con_g
    return {'tension_min_pu': tension_min_pu, 'cobertura': cobertura, 'minimo': minimo,
            'sin_corregir': _cuenta(pares_sin), 'corregida': _cuenta(pares_con), 'por_grupo': por_grupo,
            'por_version': {v: {'sin_corregir': _cuenta(s), 'corregida': _cuenta(c)}
                            for v, (s, c) in sorted(por_version.items())},
            'cambios': cambios,
            'motivos_falsos_factibles_que_quedan': dict(sorted(motivos_quedan.items(), key=lambda kv: (-kv[1], kv[0])))}


def vale(resultado: Mapping[str, Any], version: str | None = None) -> bool:
    """118:RF-4: la corrección se usa solo si la concordancia validada por grupos sube frente al oráculo sin corregir.

    Con ``version``, solo en las filas de esa versión del oráculo (082:RF-118). Lo medido el 2026-12-15: en total la
    corrección subía de 545 a 641 aciertos de 842, pero todo lo ganaba en las filas de los oráculos de antes; en las de
    las dos últimas versiones bajaba (228 a 206 y 11 a 3), porque las variantes que esas ya juzgaban bien pasaban a
    falsos no factibles. Juzgada sobre el total, se habría usado una corrección que empeora el oráculo vigente."""
    if version is not None:
        resultado = (resultado.get('por_version') or {}).get(version) or {}
    sin, con = resultado.get('sin_corregir') or {}, resultado.get('corregida') or {}
    return bool(con.get('n')) and int(con.get('aciertos') or 0) > int(sin.get('aciertos') or 0)

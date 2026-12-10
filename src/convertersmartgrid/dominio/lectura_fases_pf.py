"""La tensión de una barra que lee un guion de DIgSILENT: la de su peor fase (082:RF-29).

En el flujo desequilibrado (``iopt_net=1``, el de toda red con tramos de una o dos fases) ``m:u`` de una barra no es la
de su peor fase: la escalera, la verificación, la calibración y los estudios juzgaban una tensión que no es la que la
norma pide en cada fase (Pisco, 2026-12-03, con 1 057 ramas de una o dos fases). La tensión de cada fase es
``m:u:A/B/C``; en el flujo equilibrado no existe y vale ``m:u``. Un solo sitio para todos los guiones, incluidos los de
diagnóstico, que hasta el 2026-12-09 seguían leyendo ``m:u``.

Sin dependencias: lo cargan los guiones con el Python de DIgSILENT (103:RF-5) y las pruebas con sus dobles.
"""
from __future__ import annotations

import math
from typing import Any


def _numero(objeto: Any, atributo: str) -> float | None:
    """El atributo como número finito: de ``GetAttribute`` o, si no lo da, del atributo de Python; ``None`` si ninguno."""
    for leer in (lambda: objeto.GetAttribute(atributo), lambda: getattr(objeto, atributo)):
        try:
            v = float(leer())
        except Exception:  # noqa: BLE001  # justificado: sin resultado o sin ese atributo en esa versión de
            continue       # DIgSILENT se prueba la otra lectura y, sin ninguna, la barra queda sin tensión (None)
        return v if math.isfinite(v) else None
    return None


def tensiones_de_fases(barra: Any) -> list[float]:
    """Las tensiones de las fases que tiene la barra (``m:u:A/B/C``, las mayores que 0) o, sin ellas, ``[m:u]``."""
    fases = [u for f in 'ABC' if (u := _numero(barra, f'm:u:{f}')) is not None and u > 0]
    if fases:
        return fases
    u = _numero(barra, 'm:u')
    return [] if u is None else [u]


def u_minima_de_fases(barra: Any) -> float | None:
    """La tensión de la peor fase de la barra; sin fases, ``m:u``; ``None`` si no tiene resultado."""
    fases = tensiones_de_fases(barra)
    return min(fases) if fases else None


def u_minima_de_registro(resultado: dict[str, Any]) -> float | None:
    """Lo mismo, de los atributos ya leídos de una barra (``{'m:u': …, 'm:u:A': …}``), como los guarda un informe."""
    fases = []
    for f in 'ABC':
        try:
            u = float(resultado.get(f'm:u:{f}'))
        except (TypeError, ValueError):
            continue
        if math.isfinite(u) and u > 0:
            fases.append(u)
    if fases:
        return min(fases)
    try:
        u = float(resultado.get('m:u'))
    except (TypeError, ValueError):
        return None
    return u if math.isfinite(u) else None

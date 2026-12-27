"""Una unidad del tamaño del horizonte en lugar de varias iguales en las mismas barras (107:RF-300).

La escalera de cada año añade el transformador igual al sobrecargado, sin mirar lo que viene. El 24-12, en un área real,
una SET recibía una unidad de 8,75 MVA en 2025 y otra igual en 2028: la primera ya nacía al 87 % y la demanda la dejaba
corta en tres años. Aquí se buscan esas repeticiones en el plan ya hecho y los tamaños que las evitan; ``mejora_plan`` se
queda con el que cumple todos los años y baja el valor presente.
"""
from __future__ import annotations

import copy
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from ...aplicacion.modulos_estandar import TOLERANCIA_KV, CatalogoObras, ModuloDeObra, cambio_pit

__all__ = ['barras_de', 'con_una_unidad', 'de_tamano', 'repetidas', 'tamanos']

_POTENCIAS = ('sn_mva', 'sn_hv_mva', 'sn_mv_mva', 'sn_lv_mva')


def _mva(e: Mapping[str, Any]) -> float:
    return float(e.get('sn_hv_mva') or e.get('sn_mva') or 0.0)


def barras_de(e: Mapping[str, Any]) -> tuple:
    """Las barras de un transformador: los que las comparten están en paralelo."""
    return e.get('tipo'), e.get('hv'), e.get('mv'), e.get('lv')


def de_tamano(e: Mapping[str, Any], modulo: ModuloDeObra) -> dict[str, Any]:
    """El transformador con la potencia de ``modulo``: las impedancias en porcentaje se conservan; los devanados y las
    pérdidas en el hierro crecen con la potencia."""
    k = float(modulo.sn_mva) / _mva(e)
    return {**copy.deepcopy(dict(e)), **{c: float(e[c]) * k for c in (*_POTENCIAS, 'pfe_kw') if e.get(c)}}


def repetidas(obras: Sequence[Any]) -> list[list[tuple[int, dict[str, Any]]]]:
    """Los transformadores que el plan añade más de una vez entre las mismas barras: ``(año, cambio)`` por entrada."""
    grupos: dict[tuple, list[tuple[int, dict[str, Any]]]] = {}
    for o in obras:
        if getattr(o, 'fija', False):                 # 107:RF-322: la de un plan aprobado no se cambia de tamaño
            continue
        for c in o.cambios:
            e = c.get('elemento')
            # Los de una SET nueva van enteros con ella (RF-289).
            if (c.get('accion') == 'alta' and isinstance(e, Mapping) and e.get('tipo') in ('trafo2', 'trafo3')
                    and not c.get('obra') and o.retirada is None and _mva(e)):
                grupos.setdefault(barras_de(e), []).append((o.anio_entrada, c))
    return [sorted(g, key=lambda t: t[0]) for _k, g in sorted(grupos.items(), key=lambda t: str(t[0])) if len(g) > 1]


def tamanos(catalogo: CatalogoObras, grupo: Sequence[tuple[int, Mapping[str, Any]]]) -> Iterator[ModuloDeObra]:
    """Los módulos mayores que la primera unidad, de menor a mayor, hasta el primero que cubre la suma del grupo."""
    e = grupo[0][1]['elemento']
    suma, kv = sum(_mva(c['elemento']) for _a, c in grupo), max(float(e[k]) for k in ('vn_hv_kv', 'vn_mv_kv', 'vn_lv_kv') if e.get(k))
    devanados = 3 if e['tipo'] == 'trafo3' else 2
    for m in sorted((m for m in catalogo.variantes.get('transformador', ()) if m.sn_mva), key=lambda m: m.sn_mva):
        if ((m.kv is not None and abs(kv / m.kv - 1.0) > TOLERANCIA_KV) or m.devanados not in (None, devanados)
                or m.sn_mva <= _mva(e)):
            continue
        yield m
        if m.sn_mva >= suma - 1e-3:
            return


def con_una_unidad(obras: Sequence[Any], grupo: Sequence[tuple[int, Mapping[str, Any]]], modulo: ModuloDeObra,
                   catalogo: CatalogoObras) -> list[Any]:
    """Las obras del plan con la primera unidad del ``grupo`` al tamaño de ``modulo`` y sin las demás ni sus celdas."""
    primera = grupo[0][1]['elemento']
    sobran = {str(c['elemento']['id']) for _a, c in grupo[1:]}
    out = []
    for o in obras:
        nueva = copy.copy(o)
        nueva.cambios = []
        for c in o.cambios:
            e = c.get('elemento')
            eid = str(e['id'] if isinstance(e, Mapping) else e)
            if eid in sobran or c.get('obra') in sobran:
                continue
            nueva.cambios.append(cambio_pit(catalogo, 'transformador', de_tamano(primera, modulo), modulo=modulo) if eid == str(primera['id']) else c)
        if nueva.cambios:
            out.append(nueva)
    return out

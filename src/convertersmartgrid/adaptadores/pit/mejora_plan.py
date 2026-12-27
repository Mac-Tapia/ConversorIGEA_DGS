"""El plan de obras ya hecho, más barato y con todos sus años en norma (107:RF-302, art. 5.9.3).

La escalera decide cada año con lo que ve ese año. El 24-12, en un área real, amplió un transformador de 220 kV cargado al
101,9 % en 2026 y compró en 2028 la línea que, puesta en 2026, lo hacía innecesario. Elegir en cada año la obra más barata
tampoco sirve: un banco ahorraba 2 millones en 2026 y dejaba 2028 sin solución. Aquí se parte del plan entero y se prueban
cambios suyos: una unidad en lugar de varias iguales, sola o con un banco adelantado; quitar una obra; aplazarla; adelantar
una posterior y quitar otra; poner en lugar de una obra otra que la escalera estudió y no compró (RF-304). Cada uno se acepta solo si todos los años cumplen y el valor presente del plan baja. El
resultado nunca es peor.
"""
from __future__ import annotations

import copy
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from ...aplicacion.modulos_estandar import CatalogoObras
from .unidad_unica import con_una_unidad, repetidas, tamanos

__all__ = ['cambiar_de_anio', 'compras', 'es_fija', 'mejorar', 'movimientos', 'sin_comprar']

_EQUIPOS = ('trafo2', 'trafo3', 'linea', 'compensacion')


def _id(c: Mapping[str, Any]) -> str:
    e = c['elemento']
    return str(e['id'] if isinstance(e, Mapping) else e)


def _nombre(c: Mapping[str, Any]) -> str:
    return str(c['elemento'].get('nombre') or _id(c))


def es_fija(o: Any) -> bool:
    """107:RF-322: la obra de un plan aprobado: ni se mueve ni recibe equipos de lo que lo completa."""
    return bool(getattr(o, 'fija', False))


def compras(obras: Sequence[Any]) -> list[tuple[int, dict[str, Any]]]:
    """``(año, alta)`` de cada equipo que el plan compra por separado: sin celdas, ni lo de una SET nueva, que va entera, ni
    lo retirado por su definitiva, ni las obras fijas (107:RF-322)."""
    return [(o.anio_entrada, c) for o in obras if o.retirada is None and not o.sustituye and not es_fija(o) for c in o.cambios
            if c.get('accion') == 'alta' and not c.get('obra') and isinstance(c['elemento'], Mapping)
            and c['elemento'].get('tipo') in _EQUIPOS]


def cambiar_de_anio(obras: Sequence[Any], destino: Mapping[str, int | None], nueva: Callable[[int], Any]) -> list[Any]:
    """Las obras con cada equipo de ``destino`` (id → año, o ``None`` para quitarlo) y sus celdas en su año nuevo. La obra
    que se queda sin cambios desaparece; si un año no tenía obra, la crea ``nueva(año)``."""
    out, mueven = [], {}
    for o in obras:
        n = copy.copy(o)
        n.cambios = []
        for c in o.cambios:
            clave = str(c.get('obra') or _id(c))
            if clave not in destino:
                n.cambios.append(c)
            elif destino[clave] is not None:
                mueven.setdefault(destino[clave], []).append(c)
        out.append(n)
    for anio, cambios in mueven.items():
        n = next((o for o in out if o.anio_entrada == anio and o.retirada is None and not es_fija(o)), None)
        if n is None:
            out.append(n := nueva(anio))
        n.cambios = [*n.cambios, *cambios]
    return sorted((o for o in out if o.cambios), key=lambda o: o.anio_entrada)


def sin_comprar(obras: Sequence[Any], sobrantes: Sequence[Mapping[str, Any]]) -> list[list[dict[str, Any]]]:
    """107:RF-304: cada equipo que la escalera estudió y retiró, con sus celdas, si el plan no lo tiene ya."""
    hay = {_id(c) for o in obras for c in o.cambios}
    out: dict[str, list[dict[str, Any]]] = {}
    for c in sobrantes:
        if (c.get('accion') == 'alta' and not c.get('obra') and c['elemento'].get('tipo') in _EQUIPOS
                and _id(c) not in hay and _id(c) not in out):
            celdas = {_id(x): x for x in sobrantes if x.get('obra') == _id(c)}
            out[_id(c)] = [dict(c), *(dict(x) for x in celdas.values())]
    return list(out.values())


def movimientos(obras: Sequence[Any], anios: Sequence[int], catalogo: CatalogoObras, nueva: Callable[[int], Any],
                sobrantes: Sequence[Mapping[str, Any]] = ()) -> Iterator[tuple[str, list[Any]]]:
    """``(qué cambia, obras)`` de cada cambio de un paso."""
    for grupo in repetidas(obras):
        for m in tamanos(catalogo, grupo):
            que = (f'{_nombre(grupo[0][1])}: una sola unidad de {m.sn_mva:g} MVA desde {grupo[0][0]} en lugar de '
                   f'{len(grupo)} ({", ".join(str(a) for a, _c in grupo)})')
            yield que, (una := con_una_unidad(obras, grupo, m, catalogo))
            # Dos unidades sostienen algo más la tensión que una: el 24-12 faltaban 0,002 p.u. en un solo año, y el banco que
            # el plan ya compraba después los daba.
            for b, d in compras(una):
                if d['elemento']['tipo'] == 'compensacion':
                    for a in anios:
                        if a < b:
                            yield f'{que}, con {_nombre(d)} en {a} y no en {b}', cambiar_de_anio(una, {_id(d): a}, nueva)
    lista = compras(obras)
    barras = {_id(c): o.anio_entrada for o in obras for c in o.cambios
              if isinstance(c['elemento'], Mapping) and c['elemento'].get('tipo') == 'barra'}
    otras = sin_comprar(obras, sobrantes)
    for a, c in lista:
        for equipo in otras:
            con = cambiar_de_anio(obras, {_id(c): None}, nueva)
            for x in equipo:
                con = _con(con, a, x, nueva)
            yield f'{_nombre(equipo[0])} en lugar de {_nombre(c)} ({a})', con
        yield f'sin {_nombre(c)} ({a})', cambiar_de_anio(obras, {_id(c): None}, nueva)
        for b in anios:
            if b > a:
                yield f'{_nombre(c)} en {b} y no en {a}', cambiar_de_anio(obras, {_id(c): b}, nueva)
        for b, d in lista:
            # Antes de que exista su barra (la de una SET nueva) no se puede adelantar.
            if b > a and all(barras.get(str(v), a) <= a for v in d['elemento'].values() if isinstance(v, str)):
                yield (f'{_nombre(d)} en {a} y no en {b}, sin {_nombre(c)} ({a})',
                       cambiar_de_anio(obras, {_id(d): a, _id(c): None}, nueva))


def _con_remedios(obras: list[Any], falla: Callable[[Sequence[Any]], int | None], tope: float, nueva: Callable[[int], Any],
                  inversion: Callable[[Sequence[Any]], float | None],
                  remedios: Callable[[Sequence[Any], int], Sequence[dict[str, Any]]]) -> tuple[list[Any], list[str]] | None:
    """Las obras con todos los años en norma, y lo que hizo falta añadir (una toma o un banco por año); ``None`` si ni así, o si
    cuesta lo que se ahorra. ``falla``: un año fuera de norma. El año que pide más de un remedio necesita otra obra."""
    puestos: list[str] = []
    probados: set[int] = set()
    while (anio := falla(obras)) is not None:
        if anio in probados:
            return None
        probados.add(anio)
        for c in remedios(obras, anio):
            otras = _con(obras, anio, c, nueva)
            ci = inversion(otras)
            if ci is not None and ci < tope and falla(otras) != anio:
                obras = otras
                puestos.append(f'{c.get("descripcion") or _nombre(c)} en {anio}')
                break
        else:
            return None
    return obras, puestos


def _con(obras: Sequence[Any], anio: int, cambio: dict[str, Any], nueva: Callable[[int], Any]) -> list[Any]:
    """Las obras con ``cambio`` al final de las de ``anio``."""
    out = [copy.copy(o) for o in obras]
    o = next((o for o in out if o.anio_entrada == anio and o.retirada is None and not es_fija(o)), None)
    if o is None:
        out.append(o := nueva(anio))
    o.cambios = [*o.cambios, cambio]
    return sorted(out, key=lambda x: x.anio_entrada)


def mejorar(obras: Sequence[Any], anios: Sequence[int], catalogo: CatalogoObras, nueva: Callable[[int], Any],
            inversion: Callable[[Sequence[Any]], float | None], falla: Callable[[Sequence[Any]], int | None],
            valor: Callable[[Sequence[Any]], float | None],
            remedios: Callable[[Sequence[Any], int], Sequence[dict[str, Any]]] = lambda _o, _a: (),
            sobrantes: Sequence[Mapping[str, Any]] = ()) -> tuple[list[Any], list[str]]:
    """El plan mejorado y lo que cambió. ``inversion``: la inversión y su COyM en valor presente, que no pide flujos y
    descarta lo que no ahorra; ``falla``: un año fuera de norma, o ``None``; ``valor``: el valor presente entero, con
    pérdidas; ``remedios``: las tomas y los bancos que pueden devolver a la norma un año fuera por poca tensión; ``sobrantes``: las obras
    que la escalera estudió y no compró."""
    actual, avisos = list(obras), []
    vp, ci = valor(actual), inversion(actual)
    if vp is None or ci is None:
        return actual, avisos
    while True:
        baratos = sorted(((c, i, que, otras) for i, (que, otras) in enumerate(
                              movimientos(actual, anios, catalogo, nueva, sobrantes))
                          if (c := inversion(otras)) is not None and c < ci - 1.0), key=lambda t: t[:2])
        for _c, _i, que, otras in baratos:
            if (r := _con_remedios(otras, falla, ci - 1.0, nueva, inversion, remedios)) is None:
                continue
            otras, puestos = r
            if (v := valor(otras)) is not None and v < vp - 1.0:
                con = f', con {", ".join(puestos)}' if puestos else ''
                avisos.append(f'{que}{con}: todos los años cumplen y el valor presente del plan baja de {vp:,.0f} a {v:,.0f}')
                actual, vp, ci = otras, v, inversion(otras)
                break
        else:
            return actual, avisos

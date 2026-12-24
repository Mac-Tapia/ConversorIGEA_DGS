"""Dónde va una SET nueva y qué carga toma de una existente (107:RF-286, RF-287).

Por qué. La Norma Tarifas pide ubicar las SET con la densidad de carga, y la hoja F-123 del F-100 vigente llegó vacía. La
red de distribución ya trae el punto de cada SED y la calibración su demanda: con eso, y con la SET existente fija en su
sitio, el segundo punto es el que hace mínima la suma de potencia por distancia con cada SED en su SET más cercana. El
24-12, en un área real, ese punto quedó a 13,1 km de su fuente y con 16,7 MW, sin mirar el plan aprobado, que dice 13,2 km
y unos 16 MW.
"""
from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError
from ..set_nueva import punto_de_weber

__all__ = ['cargas_por_sed', 'leer_carga_ubicada', 'segundo_sitio']

#: La cabecera de un alimentador está dentro de su SET: más lejos, el alimentador no es de ella.
RADIO_DE_LA_SET_M = 500.0
#: Desde cuántas SED se busca el punto: las que más pesan en la suma. Cada una es una búsqueda entera.
_SEMILLAS = 60
_VUELTAS = 50


def leer_carga_ubicada(ruta: Path | str) -> dict[str, Any]:
    """``sets``: ``nombre``, ``barra`` (la de alta de la SET en la red del área), ``este``, ``norte`` y ``fuente``.
    ``seds``: ``sed``, ``alimentador``, ``set``, ``kv``, ``este``, ``norte`` y ``kw``."""
    ruta = Path(ruta)
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PitError(f'carga ubicada: {ruta.name} no se puede leer ({exc})') from exc
    if not isinstance(datos, Mapping):
        raise PitError(f'carga ubicada: {ruta.name} no es un objeto con «sets» y «seds»')
    for lista, claves in (('sets', ('nombre', 'barra', 'este', 'norte', 'fuente')),
                          ('seds', ('sed', 'alimentador', 'set', 'kv', 'este', 'norte', 'kw'))):
        if not datos.get(lista):
            raise PitError(f'carga ubicada: {ruta.name} no trae «{lista}»')
        for i, x in enumerate(datos[lista]):
            faltan = [k for k in claves if not isinstance(x, Mapping) or x.get(k) in (None, '')]
            if faltan:
                raise PitError(f'carga ubicada: a {lista}[{i}] le falta {", ".join(faltan)}')
    return dict(datos)


def cargas_por_sed(alimentadores: Sequence[Mapping[str, Any]], sets: Sequence[Mapping[str, Any]]
                   ) -> tuple[list[dict[str, Any]], list[str]]:
    """Las SED de cada alimentador con la SET de su cabecera: la más cercana, dentro de :data:`RADIO_DE_LA_SET_M`.

    ``alimentadores``: ``nombre``, ``kv``, ``cabecera`` (este, norte) y ``seds`` (sed → (este, norte, kW)). Va por el punto
    y no por el código del alimentador, que es una costumbre de cada empresa."""
    seds, avisos = [], []
    for a in alimentadores:
        s = min(sets, key=lambda x: math.dist(a['cabecera'], (x['este'], x['norte'])), default=None)
        d = math.inf if s is None else math.dist(a['cabecera'], (s['este'], s['norte']))
        if d > RADIO_DE_LA_SET_M:
            avisos.append(f'{a["nombre"]}: su cabecera no está en ninguna SET con punto; no entra en la ubicación')
            continue
        seds += [{'sed': c, 'alimentador': a['nombre'], 'set': s['nombre'], 'kv': a['kv'], 'este': x, 'norte': y, 'kw': kw}
                 for c, (x, y, kw) in sorted(a['seds'].items()) if kw > 0]
    return seds, avisos


def segundo_sitio(seds: Sequence[Mapping[str, Any]], existente: tuple[float, float]) -> dict[str, Any] | None:
    """El punto de la SET nueva, las SED que toma y cuánto baja la suma de potencia por distancia, o ``None`` si ningún
    punto la baja."""
    puntos = [(float(s['este']), float(s['norte']), float(s['kw'])) for s in seds]
    momento = [p[2] * math.dist(p[:2], existente) for p in puntos]
    total = sum(momento)
    if total <= 0:
        return None
    mejor: tuple[float, tuple[float, float], list[int]] | None = None
    for i in sorted(range(len(puntos)), key=lambda k: (-momento[k], k))[:_SEMILLAS]:
        centro = puntos[i][:2]
        for _ in range(_VUELTAS):
            suyas = [k for k, p in enumerate(puntos) if math.dist(p[:2], centro) < math.dist(p[:2], existente)]
            if not suyas:
                break
            nuevo = punto_de_weber([puntos[k] for k in suyas])
            quieto = math.dist(nuevo, centro) < 1.0
            centro = nuevo
            if quieto:
                break
        suyas = [k for k, p in enumerate(puntos) if math.dist(p[:2], centro) < math.dist(p[:2], existente)]
        toma = set(suyas)
        suma = sum(p[2] * math.dist(p[:2], centro) if k in toma else momento[k] for k, p in enumerate(puntos))
        if suyas and (mejor is None or suma < mejor[0] - 1e-6):
            mejor = (suma, centro, suyas)
    if mejor is None or mejor[0] >= total:
        return None
    suma, centro, suyas = mejor
    kw = sum(p[2] for p in puntos)
    tomada = sum(puntos[k][2] for k in suyas)
    return {'este': centro[0], 'norte': centro[1], 'kw': tomada, 'fraccion': tomada / kw, 'baja': 1.0 - suma / total,
            'seds': [str(seds[k]['sed']) for k in suyas],
            'alimentadores': sorted({str(seds[k]['alimentador']) for k in suyas})}

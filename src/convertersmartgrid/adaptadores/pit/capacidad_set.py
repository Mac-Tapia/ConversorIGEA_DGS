"""El F-202 del PIT vigente y la ``CentroTransformacion`` de VNR-GIS, leídos para la capacidad de cada SET (042:RF-159).

El libro oficial se lee con el lector común (calamine, solo lectura; nunca por COM) y su huella queda en el resultado.
El F-200 de un expediente del PIT está junto a su F-100 (la carpeta de formularios trae una carpeta por grupo de
formatos: demanda, SER…), así que :func:`buscar_f200` lo busca desde el F-100 registrado, sin una ruta propia.
La lógica (capacidad por tensión, contraste y definitivas) es la de ``dominio/pit/capacidad_set.py``.
"""
from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ...aplicacion.demanda_medida import abrir_libro, filas_de_hoja
from ...dominio.pit.capacidad_set import (CapacidadError, capacidades_del_f202, contrastar_con_vnr,
                                          definitivas_por_capacidad, demanda_con_cargas_nuevas, reserva_del_perfil)

__all__ = ['buscar_f200', 'buscar_junto_al_f100', 'capacidad_de_sets', 'centros_del_expediente', 'leer_f202']

HOJA = 'F-202'
EXTENSIONES = ('.xlsx', '.xlsm', '.xls', '.xlsb')


def buscar_junto_al_f100(f100: Path | str, prefijo: str) -> Path | None:
    """El libro ``prefijo`` (``F-200``, ``F-300``…) del mismo expediente que ``f100``: en su carpeta o en las hermanas.
    La carpeta de formularios del PIT trae una carpeta por grupo de formatos, así que el F-100 registrado basta para
    hallar los demás sin pedir otra ruta (114:RF-86, 042:RF-159)."""
    f100 = Path(f100)
    for raiz in (f100.parent, f100.parent.parent):
        hallados = sorted(p for p in raiz.rglob('*') if p.is_file() and p.suffix.lower() in EXTENSIONES
                          and p.name.upper().replace(' ', '').replace('_', '-').startswith(prefijo))
        if hallados:
            return hallados[0]
    return None


def buscar_f200(f100: Path | str) -> Path | None:
    """El F-200 del mismo expediente que ``f100``: en su carpeta o en las hermanas (la de formularios del PIT)."""
    return buscar_junto_al_f100(f100, 'F-200')


def leer_f202(ruta: Path | str) -> dict[str, Any]:
    """Las SET del F-202 de un F-200, con la hoja, la huella del libro y los avisos de lo que no suma."""
    ruta = Path(ruta)
    libro = abrir_libro(ruta)
    hojas = [h for h in libro.sheet_names if h.strip().upper().replace(' ', '') == HOJA]
    if len(hojas) != 1:
        raise CapacidadError(f'{ruta.name}: {"varias hojas" if hojas else "ninguna hoja"} {HOJA}')
    sets, avisos = capacidades_del_f202(filas_de_hoja(libro, hojas[0]))
    return {'libro': ruta.name, 'hoja': hojas[0], 'sha256': hashlib.sha256(ruta.read_bytes()).hexdigest(),
            'sets': sets, 'avisos': avisos}


def centros_del_expediente(exp: Any) -> dict[str, dict[str, Any]]:
    """La ``CentroTransformacion`` de un expediente VNR-GIS (``expediente_vnr``): código → nombre y kVA instalados."""
    out = {}
    for r in (getattr(exp, 'filas', None) or {}).get('centro_transformacion', ()):
        cod = str(r.get('CodSet') or '').strip()
        if cod:
            kva = r.get('PotInstalada')
            out[cod] = {'nombre': str(r.get('Nombre') or '').strip(), 'kva': float(kva) if kva is not None else None}
    return out


def capacidad_de_sets(f200: Path | str, anio: int, *, centros: Mapping[str, Mapping[str, Any]] | None = None,
                      demanda: Mapping[str, Mapping[float, float]] | None = None,
                      cargas_nuevas: Mapping[str, float] | None = None,
                      perfil: Mapping[str, Any] | None = None,
                      vinculantes: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    """042:RF-159: la capacidad de cada SET del F-202 en ``anio`` (por tensión: instalada y demanda del PIT), su
    contraste con VNR-GIS si se dan los ``centros``, y las definitivas de las que pasan su firme con la ``demanda``
    (la reserva, ``planificacion.reserva_set_pct`` del ``perfil``). Con ``cargas_nuevas`` (SET → MVA) y sin
    ``demanda``, la demanda es la del propio F-202 en ese año más esas cargas: la del «Con proyecto» de la web."""
    reserva_pct = reserva_del_perfil(perfil)
    leido = leer_f202(f200)
    sets = leido['sets']
    capacidades = [{'set': s.nombre, 'sistema': s.sistema,
                    'por_kv': {kv: {'instalada_mva': serie.get(anio), 'demanda_mva': s.demanda.get(kv, {}).get(anio)}
                               for kv, serie in sorted(s.instalada.items())},
                    'transformadores': [{k: t[k] for k in ('descripcion', 'kv', 'lado', 'fabricacion', 'fila')}
                                        for t in s.transformadores]} for s in sets]
    out = {'libro': leido['libro'], 'hoja': leido['hoja'], 'sha256': leido['sha256'], 'anio': anio,
           'capacidades': capacidades, 'avisos': list(leido['avisos'])}
    if centros is not None:
        out['contraste_vnr'] = contrastar_con_vnr(sets, centros, anio)
    if demanda is None and cargas_nuevas is not None:
        demanda, avisos = demanda_con_cargas_nuevas(sets, cargas_nuevas, anio)
        out['avisos'] += avisos
    if demanda is not None:
        d = definitivas_por_capacidad(sets, demanda, anio, reserva_pct=reserva_pct, vinculantes=vinculantes)
        out['pasan'] = d['pasan']
        out['avisos'] += d['avisos']
    return out

"""La carga ubicada del área para el PIT: cada SED con su punto y su demanda calibrada, y cada SET con el suyo (107:RF-286).

La escalera del PIT ubica con ella la SET nueva. Lee la red de los TXT y la última calibración de cada alimentador en el
``workspace.json`` de la web, sin escribir en él, y deja ``carga_ubicada.json`` en ``entradas_pit/`` del espacio del PIT.
``--sets`` es una lista JSON con ``nombre`` y ``barra`` (la de alta de la SET en la red del área) y su punto: ``este``,
``norte`` y ``fuente``, o ``cabecera_de`` con un alimentador que sale de ella.

    python tools/pit_carga_ubicada.py --red RED.txt --cargas CARGA.txt --equipos BD.txt --calibraciones workspace.json \\
        --sets sets.json --salida entradas_pit/carga_ubicada.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))


def ultima_calibracion(calibraciones: Mapping[str, Mapping[str, Mapping[str, Any]]]) -> dict[str, Mapping[str, Any]]:
    """La calibración más reciente de cada alimentador entre todos sus proyectos, por la fecha de su nombre."""
    out: dict[str, tuple[str, Mapping[str, Any]]] = {}
    for proyecto in calibraciones.values():
        for alimentador, c in proyecto.items():
            fecha = str(c.get('nombre') or '')[-16:]
            if c.get('sed') and (alimentador not in out or fecha > out[alimentador][0]):
                out[alimentador] = (fecha, c)
    return {a: c for a, (_f, c) in sorted(out.items())}


def alimentadores_ubicados(dataset: Any, calibraciones: Mapping[str, Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """Cada alimentador con su cabecera y sus SED (punto y kW); una posición deducida del grafo no ubica carga."""
    from convertersmartgrid.dominio.model import build_feeder_model

    out, avisos = [], []
    for nombre, c in calibraciones.items():
        m = build_feeder_model(dataset, nombre, strict=False, include_geography=True)
        cabeza = m.nodes.get(m.source_node)
        if cabeza is None or cabeza.x is None or cabeza.coord_inferida:
            avisos.append(f'{nombre}: su cabecera no tiene punto; no entra')
            continue
        punto = {}
        for x in m.loads:
            n = m.nodes.get(x.node_id)
            if n is not None and n.x is not None and n.y is not None and not n.coord_inferida:
                for clave in (x.display_name, x.sed_code):
                    if clave:
                        punto.setdefault(str(clave), (float(n.x), float(n.y)))
        seds = {s: (*punto[s], float(pq[0])) for s, pq in c['sed'].items() if s in punto}
        sin = sum(float(pq[0]) for s, pq in c['sed'].items() if s not in punto)
        if sin > 0:
            avisos.append(f'{nombre}: {sin:.0f} kW en SED sin punto; no entran')
        out.append({'nombre': nombre, 'kv': float(m.nominal_kv), 'cabecera': (float(cabeza.x), float(cabeza.y)), 'seds': seds})
    return out, avisos


def con_punto(sets: Sequence[Mapping[str, Any]], alimentadores: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Las SET con su punto: el declarado, o el de la cabecera del alimentador que nombran."""
    cabeceras = {a['nombre']: a['cabecera'] for a in alimentadores}
    out = []
    for s in sets:
        x = {k: v for k, v in s.items() if k != 'cabecera_de'}
        if s.get('cabecera_de'):
            if s['cabecera_de'] not in cabeceras:
                raise SystemExit(f'{s["nombre"]}: el alimentador {s["cabecera_de"]} no está calibrado o no tiene punto')
            x['este'], x['norte'] = cabeceras[s['cabecera_de']]
            x.setdefault('fuente', f'cabecera de {s["cabecera_de"]} en la red de los TXT')
        out.append(x)
    return out


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for o in ('red', 'cargas', 'equipos', 'calibraciones', 'sets', 'salida'):
        p.add_argument(f'--{o}', required=True, type=Path)
    a = p.parse_args(argv)
    from convertersmartgrid.adaptadores.dataset import DatasetRed
    from convertersmartgrid.aplicacion.pit.sitio_set import cargas_por_sed, leer_carga_ubicada
    from convertersmartgrid.dominio.util import publicar_duradero

    calibraciones = ultima_calibracion(json.loads(a.calibraciones.read_text(encoding='utf-8'))['calibraciones'])
    alimentadores, avisos = alimentadores_ubicados(DatasetRed.from_files(a.red, a.cargas, a.equipos), calibraciones)
    sets = con_punto(json.loads(a.sets.read_text(encoding='utf-8')), alimentadores)
    seds, mas = cargas_por_sed(alimentadores, sets)
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    publicar_duradero(a.salida, json.dumps({
        'fuente': {'red': a.red.name, 'calibraciones': {n: str(c.get('nombre')) for n, c in calibraciones.items()}},
        'sets': sets, 'seds': seds, 'avisos': avisos + mas}, ensure_ascii=False, indent=1) + '\n')
    leer_carga_ubicada(a.salida)
    print(f'{len(seds)} SED de {len(alimentadores)} alimentadores en {len(sets)} SET, {sum(s["kw"] for s in seds) / 1000:.1f} MW')
    for x in avisos + mas:
        print('aviso:', x)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

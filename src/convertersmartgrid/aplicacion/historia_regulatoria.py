"""Lo que dejaron los planes anteriores (alternativas y observaciones) como tablas del dataset regulatorio (116:RF-62 a RF-64).

Por qué. ``tools/historia_pit.py`` unió las alternativas que se compararon en cada plan y lo que el regulador observó,
pero sus libros se quedaban fuera del dataset con el que entrenan las familias (usuario, 2026-12-24: «¿se actualizó la
base de datos para el entrenamiento de familias con las extracciones de datos del PIT?»). Aquí cada alternativa es una
fila con sus magnitudes y si se eligió, y cada observación, sus temas y su conclusión. ``tarea`` dice de qué proceso es
(PIT, VAD): el mismo camino sirve a los dos.

El texto de un documento nombra empresas, clientes e instalaciones: no sale. Sale lo que se cuenta y se mide.
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ..dominio.supervision_pit import clave_empresa
from .dataset_regulatorio import particion_de, seudonimo, seudonimo_de

__all__ = ['TAREAS', 'leer_historia', 'tablas_de_historia']

TAREAS = ('pit', 'vad')
_FICHEROS = {'alternativas': 'alternativas_{}.jsonl', 'observaciones': 'observaciones_{}.jsonl'}


def leer_historia(carpeta: str | Path) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """``{tarea: {tabla: registros}}`` de los ``.jsonl`` que hay en la carpeta."""
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for tarea in TAREAS:
        for tabla, nombre in _FICHEROS.items():
            ruta = Path(carpeta) / nombre.format(tarea)
            if ruta.is_file():
                out.setdefault(tarea, {})[tabla] = [json.loads(x) for x in ruta.read_text(encoding='utf-8').splitlines() if x.strip()]
    if not out:
        raise ValueError(f'{carpeta}: sin alternativas ni observaciones de {" o ".join(TAREAS)}')
    return out


def tablas_de_historia(historia: Mapping[str, Mapping[str, Iterable[Mapping[str, Any]]]], *, sal: bytes,
                       canon: Mapping[str, str] | None = None, prueba: Iterable[str] = (),
                       periodos_prueba: Iterable[str] = ()) -> dict[str, Any]:
    """Las dos tablas con seudónimo y partición, y lo que no entró con su causa. Una alternativa de un grupo cuyo documento
    no dice cuál ganó lleva ``elegida`` vacía: no es una rechazada."""
    canon = {clave_empresa(k): clave_empresa(v) for k, v in (canon or {}).items()}
    prueba, periodos = {canon.get(clave_empresa(p), clave_empresa(p)) for p in prueba}, set(periodos_prueba)
    tablas: dict[str, dict[str, dict[str, Any]]] = {t: {} for t in _FICHEROS}
    descartadas: list[dict[str, str]] = []

    def comun(r: Mapping[str, Any], tarea: str, tabla: str) -> tuple[str, dict[str, Any]] | None:
        area = str(r.get('area') or '')
        # 116:RF-65: el informe del regulador sobre un área entera no nombra empresa; su autor es el área.
        empresa = clave_empresa(str(r.get('empresa') or '') or (f'área de demanda {area}' if area else ''))
        periodo = str(r.get('periodo') or r.get('plan') or '')
        if not empresa or not periodo:
            descartadas.append({'tabla': tabla, 'documento': str(r.get('documento') or ''),
                                'motivo': 'sin empresa ni área' if not empresa else 'sin periodo'})
            return None
        empresa = canon.get(empresa, empresa)
        return empresa, {
            'empresa': seudonimo(empresa, sal), 'periodo': periodo, 'tarea': tarea, 'etapa': str(r.get('etapa') or '') or None,
            'area': seudonimo_de('AREA_', area, sal=sal) if area else None,
            'documento': seudonimo_de('DOC_', empresa, str(r.get('documento') or ''), sal=sal),
            'particion': particion_de(empresa, prueba=prueba, sal=sal, periodo=periodo, periodos_prueba=periodos)}

    for tarea, por_tabla in historia.items():
        if tarea not in TAREAS:
            raise ValueError(f'tarea {tarea!r}: se espera una de {TAREAS}')
        for g in por_tabla.get('alternativas') or ():
            if (c := comun(g, tarea, 'alternativas')) is None:
                continue
            empresa, base = c
            clave = [tarea, empresa, base['periodo'], str(g.get('documento')), str(g.get('pagina')), str(g.get('titulo')),
                     *(str(a.get('descripcion')) for a in g['alternativas'])]     # dos grupos de una página no son el mismo
            grupo, decidido = seudonimo_de('GRU_', *clave, sal=sal), any(a.get('elegida') for a in g['alternativas'])
            for n, a in enumerate(g['alternativas']):
                ident = seudonimo_de('ALT_', *clave, str(n), sal=sal)
                tablas['alternativas'][ident] = {
                    **base, 'grupo': grupo, 'opcion': ident, 'opciones': len(g['alternativas']), 'tipos': list(a.get('tipos') or ()),
                    'kv': list(a.get('kv') or ()), 'mva': list(a.get('mva') or ()), 'km': list(a.get('km') or ()),
                    'anios': list(a.get('anios') or ()), 'costo_total': a.get('costo_total'),
                    'elegida': int(bool(a.get('elegida'))) if decidido else None}
        for n, o in enumerate(por_tabla.get('observaciones') or ()):
            if (c := comun(o, tarea, 'observaciones')) is None:
                continue
            empresa, base = c
            ident = seudonimo_de('OBS_', tarea, empresa, base['periodo'], str(o.get('documento')), str(o.get('pagina')),
                                  str(o.get('numero')), str(o.get('observacion') or n), sal=sal)
            tablas['observaciones'][ident] = {**base, 'observacion_id': ident, 'alcance': o.get('alcance') or None,
                                              'temas': list(o.get('temas') or ()), 'conclusion': o.get('conclusion') or None}
    return {'tablas': {t: sorted(f.values(), key=lambda r: (r['empresa'], r['periodo'], r.get('grupo') or '',
                                                           r.get('opcion') or r.get('observacion_id')))
                       for t, f in tablas.items()}, 'descartadas': descartadas}

#!/usr/bin/env python
"""Borra de DIgSILENT las copias que dejaron la aceptación o las pruebas, por su nombre exacto (086:RF-150).

El 26-11 quedaron en la carpeta de la empresa varias importaciones de la aceptación junto al proyecto de trabajo de
Pisco, y el usuario pidió «evitar confusiones y no llenar de archivos duplicados». Hasta ahora solo se borraban por
consola o a mano. La web decide qué se puede borrar (solo lo importado por un espacio de pruebas, 086:RF-147); este
guion solo ejecuta esa lista:

* busca cada nombre, **exacto**, entre los proyectos de la carpeta del plan y sus subcarpetas, y en ningún otro sitio;
* un nombre que no está se dice y no se busca nada parecido;
* si el proyecto está activo, lo desactiva antes de borrarlo;
* al terminar vuelve a leer la carpeta y dice cuáles siguen.

El plan lleva ``folder`` (la carpeta de importación del vínculo) y ``nombres`` (la ruta de cada proyecto dentro de la
carpeta, como la da ``tools/pf_proyectos.py``).

    python tools/borrar_copias_prueba_pf.py --plan plan.json --output-json informe.json

Códigos de salida: 0 hecho, 2 alguno no se pudo borrar (el informe dice cuál y por qué), 3 sin API.
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parent))

from _plural import cuenta  # noqa: E402
from convertersmartgrid.adaptadores.carpeta_pf import buscar_carpeta, proyectos_de  # noqa: E402


def _mismo(a: Any, b: Any) -> bool:
    return a is not None and b is not None and a.GetFullName() == b.GetFullName()


def ejecutar(app: Any, plan: dict) -> tuple[dict, int]:
    """Borra los proyectos de ``plan['nombres']`` de la carpeta ``plan['folder']``; nada más (086:RF-150)."""
    carpeta = str(plan.get('folder') or '').strip()
    nombres = [str(n) for n in plan.get('nombres') or [] if str(n).strip()]
    informe: dict[str, Any] = {'folder': carpeta, 'pedidos': nombres, 'borrados': [], 'no_encontrados': [],
                               'fallidos': [], 'siguen': []}
    if not carpeta or not nombres:
        informe['error'] = 'el plan no dice la carpeta o los proyectos que se borran'
        return informe, 2
    destino = buscar_carpeta(app.GetCurrentUser(), carpeta)
    if destino is None:
        informe['no_encontrados'] = nombres
        return informe, 0
    por_ruta = dict(proyectos_de(destino))
    for nombre in nombres:
        prj = por_ruta.get(nombre)                     # exacto: ni mayúsculas ni prefijos (borrar no se deshace)
        if prj is None:
            informe['no_encontrados'].append(nombre)
            continue
        try:
            if _mismo(app.GetActiveProject(), prj):
                prj.Deactivate()
            codigo = prj.Delete()
        except Exception as exc:  # noqa: BLE001 - uno que no se deja borrar no impide los demás
            informe['fallidos'].append({'nombre': nombre, 'causa': repr(exc)})
            continue
        if codigo in (None, 0):
            informe['borrados'].append(nombre)
        else:
            informe['fallidos'].append({'nombre': nombre, 'causa': f'Delete devolvió {codigo}'})
    # 086:RF-150: se comprueba releyendo la carpeta, no por lo que devolvió Delete.
    quedan = {ruta for ruta, _prj in proyectos_de(destino)}
    informe['siguen'] = [n for n in informe['borrados'] if n in quedan]
    informe['borrados'] = [n for n in informe['borrados'] if n not in quedan]
    return informe, 2 if informe['fallidos'] or informe['siguen'] else 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Borra de DIgSILENT, por su nombre exacto, las copias que dejaron la '
                                            'aceptación o las pruebas (spec 086)')
    p.add_argument('--plan', required=True, help='JSON con folder y nombres')
    p.add_argument('--output-json', required=True, help='Dónde dejar el informe')
    args = p.parse_args(argv)
    plan = json.loads(Path(args.plan).read_text(encoding='utf-8'))
    salida = Path(args.output_json)
    from convertersmartgrid.adaptadores.pf_arnes import PFNoDisponible, conectar

    try:
        app = conectar('borrar_copias_prueba_pf.py')
    except PFNoDisponible as exc:
        print(f'ERROR: {exc}')
        return 3
    try:
        informe, codigo = ejecutar(app, plan)
    except Exception as exc:  # noqa: BLE001 - el informe queda siempre escrito (008:RF-17)
        informe, codigo = {'folder': plan.get('folder'), 'error': repr(exc), 'traza': traceback.format_exc()}, 2
    salida.write_text(json.dumps(informe, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f"Copias de prueba en {plan.get('folder')}: "
          f"{cuenta(len(informe.get('borrados') or []), 'borrada', 'borradas')}, "
          f"{len(informe.get('no_encontrados') or [])} no estaban, {len(informe.get('fallidos') or [])} con fallo. "
          f'Código {codigo}', flush=True)
    return codigo


if __name__ == '__main__':
    raise SystemExit(main())

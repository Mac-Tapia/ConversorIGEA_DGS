"""Semáforo por vertical: calibración, «Con proyecto», PIT, VAD, VNR, PIDE, pronóstico, asistente y agentes, cada una en
verde, ámbar o rojo con sus motivos (spec 100, RF-25 a RF-32).

Lee el estado y las tareas abiertas de cada spec del recurso ``recursos/estado_specs.json`` (lo escribe
``tools/estado_specs.py --escribir``), los sellos de la aceptación de la versión (``_aceptacion/`` de los datos del
programa) y, si se le da, un informe de ``tools/aceptacion_version.py``. No escribe nada. Sale con 1 si alguna vertical
está en rojo, para que un lanzador pueda pararse en ella.

Uso:
    python tools/semaforo_verticales.py [--json]
    python tools/semaforo_verticales.py --informe <informe.json de la aceptación> --sellos <carpeta de los sellos>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RECURSO = REPO / 'src' / 'convertersmartgrid' / 'recursos' / 'estado_specs.json'
_SIMBOLO = {'verde': 'VERDE', 'ambar': 'ÁMBAR', 'rojo': 'ROJO'}


def _leer_json(ruta: Path) -> dict:
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        print(f'Sin leer {ruta}: {exc}', file=sys.stderr)
        return {}
    return datos if isinstance(datos, dict) else {}


def calcular(recurso: Path, sellos: Path | None, informe: Path | None, version: str | None) -> dict:
    """El semáforo de todas las verticales con las fuentes dadas (100:RF-29, RF-30)."""
    if str(REPO / 'src') not in sys.path:
        sys.path.insert(0, str(REPO / 'src'))
    from convertersmartgrid.aplicacion.sello_aceptacion import (carpeta_aceptacion, sello_vigente, ultimo_sello,
                                                                version_en_uso)
    from convertersmartgrid.dominio.semaforo_verticales import lectores_del_recurso, semaforo

    estado_de, abiertas_de = lectores_del_recurso(_leer_json(recurso))
    carpeta = sellos if sellos is not None else carpeta_aceptacion(REPO)
    version = version or version_en_uso(REPO)
    ultimo = ultimo_sello(carpeta)
    informes = [ultimo] if ultimo else []
    if informe is not None:
        informes.append(_leer_json(informe))
    return semaforo(estado_de, abiertas_de, version=version, aceptacion_vigente=sello_vigente(version, carpeta),
                    ultima_aceptacion=ultimo, informes=informes)


def texto(datos: dict) -> str:
    lineas = [f"Versión en uso: {datos['version_en_uso'][:12]}"]
    ultima = datos.get('ultima_aceptacion')
    lineas.append('Última aceptación sellada: ' + (f"{ultima['version'][:12]} del {ultima['fecha'][:10]}"
                                                    f"{' (la de esta versión)' if ultima['de_la_version_en_uso'] else ''}"
                                                    if ultima else 'ninguna'))
    for v in datos['verticales']:
        lineas.append(f"{_SIMBOLO[v['color']]:6} {v['nombre']}")
        lineas.extend(f'         - {m}' for m in v['motivos'])
    r = datos['resumen']
    lineas.append(f"Resumen: {r['verde']} en verde, {r['ambar']} en ámbar y {r['rojo']} en rojo "
                  f"(colores: verde, ámbar, rojo).")
    return '\n'.join(lineas)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Semáforo por vertical del producto (spec 100, RF-25 a RF-32); sale con '
                                                 '1 si alguna vertical está en rojo.')
    parser.add_argument('--recurso', type=Path, default=RECURSO, help='estado de las specs (estado_specs.json)')
    parser.add_argument('--sellos', type=Path, help='carpeta de los sellos de la aceptación (por defecto, la del '
                                                    'programa)')
    parser.add_argument('--informe', type=Path, help='informe.json de una aceptación, también si no se selló')
    parser.add_argument('--version', help='la versión en uso (por defecto, la revisión de este árbol)')
    parser.add_argument('--json', action='store_true', help='escribe el semáforo en JSON')
    args = parser.parse_args(argv)
    datos = calcular(args.recurso, args.sellos, args.informe, args.version)
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(json.dumps(datos, ensure_ascii=False, indent=1) if args.json else texto(datos))
    return 1 if datos['resumen']['rojo'] else 0


if __name__ == '__main__':
    sys.exit(main())

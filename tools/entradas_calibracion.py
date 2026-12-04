"""Libro Excel de las entradas de la calibración y la recalibración de un proyecto de DIgSILENT (006:RF-49).

La web lo deja sola al aplicar cada calibración. Esta orden lo rehace para un proyecto ya calibrado, reuniendo lo que se
hizo en todos los espacios. Pisco se calibró en un espacio y se recalibró en otro (2026-12-03).

Uso:
    python tools/entradas_calibracion.py --proyecto 20261201-204727_CSG_TXT_SISTEMA_PISCO --salida pisco.xlsx
    python tools/entradas_calibracion.py --proyecto … --salida … --espacio <carpeta> [--espacio <carpeta> …]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO / 'src') not in sys.path:
    sys.path.insert(0, str(REPO / 'src'))


def main(argv: list[str] | None = None) -> int:
    from convertersmartgrid.adaptadores.entradas_calibracion import libro_del_proyecto
    from convertersmartgrid.dominio.runtime_paths import raiz_datos_web

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--proyecto', required=True, help='nombre del proyecto de DIgSILENT')
    ap.add_argument('--salida', required=True, type=Path, help='libro .xlsx que se escribe')
    ap.add_argument('--espacio', action='append', type=Path, default=[],
                    help='carpeta de un espacio de la web; sin ninguna, todos los espacios')
    args = ap.parse_args(argv)
    raiz = raiz_datos_web()
    if not args.espacio and not raiz.is_dir():
        print(f'No existe la carpeta de los espacios de la web ({raiz}): indíquela con CSG_WEB_DATA o con --espacio.',
              file=sys.stderr)
        return 1
    espacios = args.espacio or sorted(p for p in raiz.iterdir() if p.is_dir())
    try:
        resumen = libro_del_proyecto(args.proyecto, espacios, args.salida)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"{resumen['libro']}: {resumen['alimentadores']} alimentadores ({resumen['filas_maximas']} filas de "
          f"máximas) y {resumen['clientes_fijos']} clientes fijos")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

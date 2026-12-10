#!/usr/bin/env python
"""Pone las letras de fase a un grafo del gemelo leído sin ellas, desde el DGS de su conversión (082:RF-19, 114 T48).

    python tools/fases_del_grafo.py --grafo grafo.json --dgs SISTEMA.dgs --salida grafo_fases.json

El grafo leído de DIgSILENT antes del 2026-12-03 trae cuántas fases tiene cada rama, pero no en cuál, y los agentes lo
resuelven equilibrado. El DGS con que se importó el mismo proyecto trae las fases de cada barra y cada cubículo: con él
se deducen las letras como las deduce el lector de DIgSILENT, sin abrir DIgSILENT. Solo el DGS de la misma conversión:
lo que no se empareja por su nombre se cuenta en el informe, nunca se inventa.

Escribe el grafo con sus letras en ``--salida`` (nunca sobre ``--grafo``) y el informe en la salida estándar.
Códigos de salida: 0 hecho; 1 error de uso o de lectura; 2 el grafo ya traía sus letras o alguna barra no se emparejó.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / 'src') not in sys.path:
    sys.path.insert(0, str(_REPO / 'src'))


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--grafo', type=Path, required=True, help='el grafo.json del gemelo, sin letras de fase')
    p.add_argument('--dgs', type=Path, required=True, help='el DGS de la conversión con que se importó ese proyecto')
    p.add_argument('--salida', type=Path, required=True, help='dónde escribir el grafo con sus letras')
    a = p.parse_args(argv)
    if a.salida.resolve() == a.grafo.resolve():
        print('La salida no puede ser el grafo de entrada: se conserva el leído de DIgSILENT.', file=sys.stderr)
        return 1

    from convertersmartgrid.adaptadores.digital_twin.fases_del_dgs import con_letras_del_dgs
    from convertersmartgrid.dominio.util import publicar_duradero

    try:
        grafo = json.loads(a.grafo.read_text(encoding='utf-8'))
        nuevo, informe = con_letras_del_dgs(grafo, a.dgs)
    except (OSError, ValueError) as exc:
        print(f'No se pudo leer: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(informe, ensure_ascii=False, indent=2))
    if not informe.get('aplicado') or informe.get('barras_sin_pareja'):
        return 2
    publicar_duradero(a.salida, json.dumps(nuevo, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

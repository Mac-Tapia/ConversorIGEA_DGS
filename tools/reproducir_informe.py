"""Reproduce un informe emitido con lo que guardó su corrida y dice si coincide (spec 086, RF-170 a RF-173).

Recorrido B del Plan Maestro (§12.1): la revisión técnica de un informe ya entregado. Lee el JSON par del informe
(estudio, «Con proyecto», factibilidad, resumen de estudios o resumen de un caso), reconstruye las entradas, las
huellas, los casos y los resultados que guardó la corrida, regenera el Word y su libro con los mismos generadores en
otra carpeta y los compara con lo emitido. No abre DIgSILENT ni cambia los ficheros emitidos.

Código de salida: 0 si coincide, 2 si difiere (dice qué y por qué), 1 si falta algo para reproducirlo (dice qué).

Uso:
    python tools/reproducir_informe.py <informe.docx|informe.json> [--carpeta DIR] [--json SALIDA.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Reproduce un informe emitido con lo que guardó su corrida, sin DIgSILENT, y dice si coincide, '
                    'qué difiere y por qué, o qué falta (086:RF-170 a RF-173).')
    parser.add_argument('informe', type=Path, help='el Word del informe o su JSON par')
    parser.add_argument('--carpeta', type=Path, default=None,
                        help='deja aquí el Word y el libro regenerados para revisarlos (sin ella, en una temporal)')
    parser.add_argument('--json', type=Path, default=None, dest='salida',
                        help='escribe además el resultado completo en este JSON')
    args = parser.parse_args(argv)

    from convertersmartgrid.adaptadores.reproduccion_comparar import reproducir, texto_del_resultado

    resultado = reproducir(args.informe, carpeta=args.carpeta)
    print(texto_del_resultado(resultado))
    if args.salida is not None:
        args.salida.parent.mkdir(parents=True, exist_ok=True)
        args.salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding='utf-8')
    return {'coincide': 0, 'difiere': 2}.get(resultado['estado'], 1)


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    sys.exit(main())

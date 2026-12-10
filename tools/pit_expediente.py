#!/usr/bin/env python
"""El expediente del PIT frente al conversor, sin DIgSILENT (spec 107, RF-175 y RF-234).

Dos lecturas que el operador hace antes de presentar el PIT de un área:

- ``entregables``: cada hoja de los libros del expediente vigente con lo que emite el conversor (sí, parcial o no), su
  generador y la causa de lo que falta (RF-175). Orden del usuario del 2026-12-09: el conversor entrega lo mismo que el
  PIT vigente, y lo que no emite se dice con su nombre.
- ``cierre``: el F-100 construido comparado hoja a hoja con uno de referencia del mismo año base, con la causa de cada
  diferencia (RF-234). Comparar «a ojo» las 35 040 filas de «Registros» no es posible.

Los libros del expediente y el de referencia son de la distribuidora: se leen en copia, sin macros, sin COM y sin
escribir en su carpeta.

    python tools/pit_expediente.py entregables --expediente CARPETA [--salida matriz.json]
    python tools/pit_expediente.py cierre --construido F100_nuevo.xlsx --referencia F100_referencia.xlsx
           [--estado estado.json] [--salida cierre.json]

Códigos de salida: 0 bien; 1 error al leer; 2 uso.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _imprimir(texto: str) -> None:
    sys.stdout.write(texto + '\n')
    sys.stdout.flush()


def _entregables(a) -> int:
    from convertersmartgrid.adaptadores.pit.entregables_vigente import hojas_del_expediente, matriz

    if not a.expediente.is_dir():
        _imprimir(f'error: {a.expediente} no es una carpeta')
        return 2
    m = matriz(hojas_del_expediente(a.expediente))
    for fila in m.get('piezas') or []:
        _imprimir(f"{fila.get('pieza') or fila.get('clave')}\t{fila.get('estado')}\t{fila.get('generador') or ''}\t"
                  f"{fila.get('causa') or ''}")
    for h in m.get('sin_catalogo') or []:
        _imprimir(f"sin catálogo: {h['libro']} · {h['hoja']}")
    for h in m.get('incoherentes') or []:
        _imprimir(f'incoherente: {h}')
    if a.salida:
        a.salida.write_text(json.dumps(m, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return 0


def _cierre(a) -> int:
    from convertersmartgrid.adaptadores.pit.f100_cierre import comparar_con_referencia, texto

    for ruta in (a.construido, a.referencia):
        if not ruta.is_file():
            _imprimir(f'error: no existe {ruta}')
            return 2
    estado = json.loads(a.estado.read_text(encoding='utf-8')) if a.estado else None
    c = comparar_con_referencia(a.construido, a.referencia, estado=estado, progreso=_imprimir)
    _imprimir(texto(c, titulo=f'{a.construido.name} frente a {a.referencia.name}'))
    if a.salida:
        a.salida.write_text(json.dumps(c, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='El expediente del PIT frente al conversor (spec 107, RF-175 y RF-234).')
    sub = p.add_subparsers(dest='orden')
    e = sub.add_parser('entregables', help='matriz de lo que el conversor emite del expediente vigente')
    e.add_argument('--expediente', type=Path, required=True, help='carpeta con los libros del expediente vigente')
    e.add_argument('--salida', type=Path, default=None)
    c = sub.add_parser('cierre', help='el F-100 construido frente a uno de referencia, con la causa de cada diferencia')
    c.add_argument('--construido', type=Path, required=True)
    c.add_argument('--referencia', type=Path, required=True)
    c.add_argument('--estado', type=Path, default=None, help='estado de la construcción del F-100 (sus huecos)')
    c.add_argument('--salida', type=Path, default=None)
    a = p.parse_args(argv)
    try:
        if a.orden == 'entregables':
            return _entregables(a)
        if a.orden == 'cierre':
            return _cierre(a)
    except (OSError, ValueError) as exc:
        _imprimir(f'error: {exc}')
        return 1
    p.print_help()
    return 2


if __name__ == '__main__':
    sys.exit(main())

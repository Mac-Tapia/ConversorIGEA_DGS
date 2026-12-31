#!/usr/bin/env python
"""Entrena y examina el agente que opera el conversor: elige el módulo, mira el resultado y corrige (spec 114).

Aprende en un simulador con las tareas, los contratos y las puertas del conversor, que provoca los fallos conocidos
(``adaptadores/operacion_entorno.py``). Cuatro órdenes, sin DIgSILENT y sin ejecutar nada en el conversor:

- ``preparar``: de los trabajos terminados de la web, cuánto tarda cada módulo, sin nombres (114:RF-183).
- ``entrenar``: MASAC desde esos datos, en CPU o CUDA. Es la orden de Colab (113:RF-187).
- ``examinar``: la puerta local, en encargos con combinaciones que no entrenó, frente a la secuencia de hoy y frente a
  diagnosticar siempre antes (114:RF-184).
- ``referencias``: lo que logran esas dos reglas y el azar, sin entrenar nada.

Uso:
    python tools/agente_operacion.py preparar --registro <terminados.jsonl> --salida <carpeta>
    python tools/agente_operacion.py entrenar --datos <carpeta> --salida <json> --modelo-salida <carpeta> \
        [--episodios 3000] [--semilla 11] [--dispositivo cuda] [--metricas <csv>]
    python tools/agente_operacion.py examinar --modelo <carpeta> [--datos <carpeta>] [--salida <json>]
    python tools/agente_operacion.py referencias [--datos <carpeta>]
"""
from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from pathlib import Path


def _escribir(salida: Path | None, dato: dict) -> None:
    if salida:
        from convertersmartgrid.dominio.util import write_json_atomic

        salida.parent.mkdir(parents=True, exist_ok=True)
        write_json_atomic(salida, dato)


def _parametros(carpeta: Path | None):
    from convertersmartgrid.adaptadores.operacion_entorno import ParametrosOperacion
    from convertersmartgrid.adaptadores.operacion_politica import parametros_de_carpeta

    return parametros_de_carpeta(carpeta) if carpeta else ParametrosOperacion()


def _linea(nombre: str, r: dict) -> str:
    return (f"{nombre}: resuelve el {r['exito']:.1%}; retorno {r['retorno']:.3f}; "
            f"{r['correcciones_fallidas']:.2f} correcciones fallidas y {r['diagnosticos']:.2f} diagnósticos por encargo")


def preparar(args) -> int:
    from convertersmartgrid.adaptadores.operacion_politica import preparar as hacer

    r = hacer(args.registro, args.salida)
    print(f"{r['trabajos']} trabajos, {r['fallidos']} fallidos; duración medida de {len(r['duraciones'])} módulos")
    return 0


def entrenar(args) -> int:
    from contextlib import nullcontext

    from convertersmartgrid.adaptadores import operacion_politica as op
    from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

    p = _parametros(args.datos)
    if args.dispositivo == 'cuda':
        import torch

        if not torch.cuda.is_available():               # como MASAC de obras: sin la GPU pedida no se entrena en la CPU
            motivo = 'no hay GPU CUDA: se pidió entrenar en CUDA y no se entrena en la CPU'
            print(f'ERROR: {motivo}')
            _escribir(args.salida, {'entrenado': False, 'sin_gpu': True, 'motivo': motivo})
            return 3
    cfg = replace(op.CONFIG, semilla=args.semilla, **{k: v for k in (
        'episodios', 'evaluar_cada', 'paciencia', 'lote', 'ocultas') if (v := getattr(args, k)) is not None})
    paso = max(1, cfg.episodios // 20)
    inicio = time.monotonic()

    def avance(hechos: int, total: int) -> None:
        if hechos % paso == 0 or hechos == total:
            print(f'Episodio {hechos} de {total} ({time.monotonic() - inicio:.0f} s)', flush=True)

    # 043:RF-6: el turno, a la vista en el propio ``with``: la prueba que lo exige lee el guion y no sigue variables.
    with turno_gpu('masac-operacion') if args.dispositivo == 'cuda' else nullcontext():
        r = op.entrenar(p, cfg, args.modelo_salida, dispositivo=args.dispositivo, metricas=args.metricas,
                        al_episodio=avance)
    r.update(entrenado=True, segundos=round(time.monotonic() - inicio, 1), semilla=args.semilla)
    print(_linea('Agente, en encargos de entrenamiento', r['validacion']))
    _escribir(args.salida, r)
    return 0


def examinar(args) -> int:
    from convertersmartgrid.adaptadores.operacion_politica import OperacionError
    from convertersmartgrid.adaptadores.operacion_politica import examinar as medir

    try:
        r = medir(args.modelo, _parametros(args.datos) if args.datos else None, encargos=args.encargos)
    except (OperacionError, ValueError) as exc:
        r = {'pasa': False, 'motivos': [str(exc)]}
        print(exc)
        _escribir(args.salida, r)
        return 2
    for nombre, clave in (('Agente', 'agente'), ('Secuencia de hoy', 'secuencia'),
                          ('Diagnosticar antes', 'diagnostica_antes')):
        print(_linea(nombre, r[clave]))
    for m in r['motivos']:
        print(m)
    if r['sin_examinar']:
        print('Sin encargos reservados: ' + ', '.join(r['sin_examinar']))
    print('Pasa la puerta' if r['pasa'] else 'No pasa la puerta: nada cambia')
    _escribir(args.salida, r)
    return 0 if r['pasa'] else 4


def referencias(args) -> int:
    import numpy as np

    from convertersmartgrid.adaptadores import operacion_entorno as oe

    p = _parametros(args.datos)
    for titulo, examen in (('Entrenamiento', False), ('Examen', True)):
        ent, rng = oe.EntornoOperacion(p, examen=examen), np.random.default_rng(1)
        print(titulo)
        for nombre, elegir in (('Secuencia de hoy', oe.regla(ent, diagnostica=False)),
                               ('Diagnosticar antes', oe.regla(ent, diagnostica=True)),
                               ('Azar', lambda _a, _o, m, rng=rng: int(rng.choice(np.flatnonzero(m))))):
            print('  ' + _linea(nombre, oe.evaluar(ent, elegir, range(args.encargos))))
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description='Agente que opera el conversor: preparar sus datos, entrenarlo y examinarlo')
    sub = p.add_subparsers(dest='orden', required=True)
    a = sub.add_parser('preparar', help='Los datos sin nombres, de los trabajos terminados de la web')
    a.add_argument('--registro', type=Path, required=True, help='El terminados.jsonl de la web')
    a.add_argument('--salida', type=Path, required=True)
    a.set_defaults(func=preparar)
    e = sub.add_parser('entrenar', help='La política MASAC, sin ponerla en uso')
    e.add_argument('--datos', type=Path, required=True)
    e.add_argument('--salida', type=Path)
    e.add_argument('--modelo-salida', type=Path, required=True)
    e.add_argument('--metricas', type=Path)
    e.add_argument('--semilla', type=int, default=11)
    e.add_argument('--dispositivo', choices=('cpu', 'cuda'), default='cpu')
    for opcion in ('--episodios', '--evaluar-cada', '--paciencia', '--lote', '--ocultas'):
        e.add_argument(opcion, type=int)
    e.set_defaults(func=entrenar)
    x = sub.add_parser('examinar', help='La puerta local, en lo que no entrenó')
    x.add_argument('--modelo', type=Path, required=True)
    x.add_argument('--datos', type=Path)
    x.add_argument('--encargos', type=int, default=300)
    x.add_argument('--salida', type=Path)
    x.set_defaults(func=examinar)
    r = sub.add_parser('referencias', help='Lo que logran las reglas y el azar')
    r.add_argument('--datos', type=Path)
    r.add_argument('--encargos', type=int, default=100)
    r.set_defaults(func=referencias)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == '__main__':
    sys.exit(main())

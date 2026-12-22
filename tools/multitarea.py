"""Modelo profundo de varias tareas con metaaprendizaje: prepara sus datos, lo entrena y lo examina (118:RF-93 a RF-103).

Sin DIgSILENT: lee lo que la web ya guardó de cada calibración y no escribe en ningún proyecto.

    python tools/multitarea.py preparar --espacios datos/espacios/<id> ... --salida <carpeta>
    python tools/multitarea.py examinar --datos <carpeta> --salida examen.json
    python tools/multitarea.py entrenar --datos <carpeta> --examen examen.json --salida <version>
    python tools/multitarea.py colab --datos <carpeta> --salida <candidato> --dispositivo cuda --semilla 11
    python tools/multitarea.py comprobar --candidato <candidato> --datos <carpeta> --salida puerta.json

``preparar`` deja las tareas sin ningún nombre y, aparte, la sal de sus huellas (``--sal``), que no sale del equipo.
``colab`` hace de una vez el examen por sistema, el ensayo entre alimentadores y la versión final; ``comprobar`` repite aquí
ese examen con los modelos que trae el candidato (118:RF-106).
``examinar`` aparta cada sistema (o cada empresa, con ``--por empresa``), entrena con los demás y dice si se puede usar.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys
from dataclasses import fields
from contextlib import nullcontext
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
if str(RAIZ / 'src') not in sys.path:
    sys.path.insert(0, str(RAIZ / 'src'))


def _sal(ruta: Path) -> str:
    if not ruta.is_file():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(secrets.token_hex(16), encoding='ascii')
    return ruta.read_text(encoding='ascii').strip()


def _usa_gpu(dispositivo: str) -> bool:
    """043:RF-6, 106:RF-2: lo que entrena en la GPU toma su turno común; en la CPU no hace falta.

    La puerta del 22-12 lo encontró: ``colab`` y ``entrenar`` llamaban a ``mt.entrenar`` sin turno y podían pelear la GPU
    con la suite o con otro entrenamiento del equipo.
    """
    return not str(dispositivo).startswith('cpu')


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Modelo de varias tareas con metaaprendizaje: preparar, examinar y entrenar '
                                            '(spec 118, RF-93 a RF-103)')
    sub = p.add_subparsers(dest='orden', required=True)
    a = sub.add_parser('preparar', help='Reúne las tareas de los espacios de la web, sin nombres')
    a.add_argument('--espacios', nargs='+', type=Path, required=True, help='Carpetas de los espacios de la web')
    a.add_argument('--cargas', type=Path, help='TXT de cargas de esa red: la energía y los clientes de cada SED')
    a.add_argument('--empresa', default='', help='Distribuidora de esos espacios; solo se guarda su huella')
    a.add_argument('--por-alimentador', type=int, default=3, help='Calibraciones distintas por alimentador (por defecto, 3)')
    a.add_argument('--sal', type=Path, help='Fichero local con la sal de las huellas (por defecto, junto a la salida)')
    a.add_argument('--salida', type=Path, required=True)
    for nombre, ayuda in (('examinar', 'Aparta cada grupo, entrena con los demás y compara con lo que hay en uso'),
                          ('entrenar', 'Entrena con todas las tareas y guarda una versión con su examen'),
                          ('colab', 'Examen por sistema, ensayo entre alimentadores y versión final en una orden')):
        a = sub.add_parser(nombre, help=ayuda)
        a.add_argument('--datos', type=Path, required=True)
        a.add_argument('--salida', type=Path, required=True)
        a.add_argument('--dispositivo', default='cpu', help='cpu o cuda')
        a.add_argument('--limite-s', type=float, help='Segundos como mucho por entrenamiento')
        for c in ('--epocas', '--ocultas', '--pasos', '--contexto', '--semilla'):
            a.add_argument(c, type=int)
        if nombre == 'examinar':
            a.add_argument('--por', choices=('sistema', 'empresa', 'alimentador'), default='sistema',
                           help='Lo que se aparta; «alimentador» es un ensayo y no autoriza el uso')
        elif nombre == 'entrenar':
            a.add_argument('--examen', type=Path, required=True, help='El examen que decide si la versión se usa')
    a = sub.add_parser('comprobar', help='Repite en este equipo el examen de un candidato traído de Colab')
    a.add_argument('--candidato', type=Path, required=True)
    a.add_argument('--datos', type=Path, required=True, help='El conjunto de este equipo con que se preparó el paquete')
    a.add_argument('--salida', type=Path, required=True)
    args = p.parse_args(argv)

    from convertersmartgrid.adaptadores.digital_twin import multitarea as mt
    from convertersmartgrid.aplicacion.trabajadores_ml import turno_gpu

    def log(m: str) -> None:
        print(m, flush=True)

    if args.orden == 'preparar':
        from convertersmartgrid.adaptadores.digital_twin.multitarea_datos import energia_de_txt, reunir
        sal = _sal(args.sal or args.salida.parent / f'{args.salida.name}.sal')
        tareas, resumen = reunir(args.espacios, sal=sal, empresa=args.empresa, por_alimentador=args.por_alimentador,
                                 energia=energia_de_txt(args.cargas) if args.cargas else None, log=log)
        mt.guardar_tareas(tareas, args.salida)
        log(json.dumps(resumen, ensure_ascii=False, indent=1))
        return 0 if tareas else 2
    tareas = mt.leer_tareas(args.datos)
    if args.orden == 'comprobar':
        try:
            mt.cargar(args.candidato / 'modelo', en_sombra=True)
            por_sistema = mt.reexaminar(args.candidato / 'examen_sistema', tareas)
            ensayo = mt.reexaminar(args.candidato / 'ensayo_alimentador', tareas)
        except (mt.SinTareas, OSError, KeyError, ValueError) as e:
            args.salida.write_text(json.dumps({'error': str(e)}, ensure_ascii=False), encoding='utf-8')
            print(e, file=sys.stderr)
            return 2
        args.salida.write_text(json.dumps({'examen': por_sistema, 'ensayo': ensayo, 'decision': por_sistema['decision']},
                                          ensure_ascii=False, indent=1), encoding='utf-8')
        log(json.dumps(por_sistema['decision'], ensure_ascii=False, indent=1))
        return 0
    dados = {f.name: getattr(args, f.name, None) for f in fields(mt.Configuracion)}
    cfg = mt.Configuracion(**{k: v for k, v in dados.items() if v is not None})
    if args.orden == 'examinar':
        try:
            examen = mt.examinar(tareas, cfg, por=args.por, disp=args.dispositivo, log=log, limite_s=args.limite_s)
        except mt.SinTareas as e:
            print(e, file=sys.stderr)
            return 2
        args.salida.write_text(json.dumps(examen, ensure_ascii=False, indent=1), encoding='utf-8')
        log(json.dumps({'grupos': examen['grupos'], 'decision': examen['decision']}, ensure_ascii=False, indent=1))
        return 0
    if args.orden == 'colab':
        comun = {'disp': args.dispositivo, 'log': log, 'limite_s': args.limite_s}
        examen = mt.examinar(tareas, cfg, por='sistema', modelos=args.salida / 'examen_sistema', **comun)
        ensayo = mt.examinar(tareas, cfg, por='alimentador', modelos=args.salida / 'ensayo_alimentador', **comun)
        with turno_gpu('multitarea') if _usa_gpu(args.dispositivo) else nullcontext():
            modelo = mt.entrenar(tareas, cfg, **comun)
        mt.guardar(modelo, examen, args.salida / 'modelo')
        (args.salida / 'resumen.json').write_text(json.dumps(
            {'tareas': len(tareas), 'configuracion': examen['configuracion'], 'examen': examen['grupos'],
             'ensayo': ensayo['grupos'], 'decision': examen['decision'], 'curva': modelo.meta['curva'],
             'segundos': modelo.meta['segundos']}, ensure_ascii=False, indent=1), encoding='utf-8')
        log(json.dumps(examen['decision'], ensure_ascii=False, indent=1))
        return 0
    examen = json.loads(args.examen.read_text(encoding='utf-8'))
    with turno_gpu('multitarea') if _usa_gpu(args.dispositivo) else nullcontext():
        modelo = mt.entrenar(tareas, cfg, disp=args.dispositivo, log=log, limite_s=args.limite_s)
    mt.guardar(modelo, examen, args.salida)
    log(f"Versión guardada en {args.salida}: {'se usa' if examen['decision']['se_usa'] else 'solo en sombra'}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""Cobertura normativa: cada unidad de la norma, con el requisito, el código y la prueba que la cumplen (072:RF-121,
107:RF-66, 108:RF-81).

Por qué (usuario, 2026-12-08): «el PIDE debe cubrir todos sin excepción ninguna los artículos con sus numerales y
acápites de la norma criterios y metodología de planificación», «igual el PIT debe cumplir» y «haz lo mismo para VNR y
VAD». Las reglas sueltas de la biblioteca no decían qué parte de la norma quedaba fuera; ahora cada unidad del
registro (``tools/registro_norma_completa.py``, ``tools/registro_norma_tarifas.py``) tiene su fila en una matriz
(``config/cobertura_normativa/<norma>.json``) con uno de estos estados:

- ``cubierto``: los RF que lo exigen (definidos en su spec y citados por al menos una prueba) y el código que lo hace;
- ``parcial`` o ``falta``: lo que falta y la tarea abierta de su spec que lo hará;
- ``informativo``: el texto no impone nada al estudio que prepara el conversor, con el motivo.

La comprobación falla si una unidad del registro no está en la matriz (o la matriz trae una que el registro no
tiene), si la copia de la norma cambió desde que se revisó la matriz, si un RF no existe o ninguna prueba lo cita, si
un fichero de código no existe, o si una falta no tiene tarea abierta (o su tarea ya se cerró y la fila sigue igual).

Uso:
    python tools/cobertura_normativa.py [--norma pide|pit|vnr|vad] [--detalle]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections import Counter
from pathlib import Path

try:
    import estado_specs as ES
except ModuleNotFoundError:
    _spec = importlib.util.spec_from_file_location('estado_specs', Path(__file__).with_name('estado_specs.py'))
    ES = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(ES)

RAIZ = Path(__file__).resolve().parents[1]
NORMAS = ('pide', 'pit', 'vnr', 'vad')
ESTADOS = ('cubierto', 'parcial', 'falta', 'informativo')
_RF = re.compile(r'^(\d{3}):RF-(\d+[a-z]?)$')   # estado_specs guarda el número sin «RF-»
_TAREA = re.compile(r'^(\d{3}):(T\S+)$')


def cargar(norma: str, raiz: Path = RAIZ) -> dict:
    return json.loads((raiz / 'config' / 'cobertura_normativa' / f'{norma}.json').read_text(encoding='utf-8'))


def unidades_del_registro(matriz: dict, raiz: Path = RAIZ) -> set[str]:
    """Las claves de los ficheros del registro que la matriz declara; el texto original de un numeral modificado no
    cuenta (rige el de su modificatoria, que sí está)."""
    claves: set[str] = set()
    for nombre in matriz['registro']:
        datos = json.loads((raiz / 'config' / nombre).read_text(encoding='utf-8'))
        claves |= {r['clave'] for r in datos['reglas'] if not r['clave'].endswith('.texto_original')}
    return claves


def huella_registrada(acto: str, raiz: Path = RAIZ) -> str:
    for f in sorted([*(raiz / 'config' / 'normativa').glob('*.json'), *(raiz / 'config' / 'vad').glob('*.json')]):
        for n in json.loads(f.read_text(encoding='utf-8')).get('normas') or ():
            if n.get('acto') == acto:
                return str(n.get('sha256_texto') or '')
    return ''


def problemas(matriz: dict, registro: set[str], huella: str, specs: dict, citas: dict[str, set[str]],
              raiz: Path = RAIZ) -> list[str]:
    """Todo lo que impide decir que la norma está cubierta o tiene su falta con tarea. Vacío = la matriz es fiel."""
    out: list[str] = []
    filas = matriz['unidades']
    if matriz.get('sha256_texto') != huella:
        out.append(f'la copia de la norma cambió (registrada {huella or "sin huella"}, revisada '
                   f'{matriz.get("sha256_texto")}): revise la matriz con el texto nuevo')
    out += [f'{c}: está en el registro y no en la matriz' for c in sorted(registro - set(filas))]
    out += [f'{c}: está en la matriz y no en el registro' for c in sorted(set(filas) - registro)]
    for clave, f in sorted(filas.items()):
        estado = f.get('estado')
        if estado not in ESTADOS:
            out.append(f'{clave}: estado {estado!r} no es uno de {ESTADOS}')
            continue
        for rf in f.get('rf') or ():
            m = _RF.match(rf)
            if not m or m.group(1) not in specs or m.group(2) not in specs[m.group(1)].rf:
                out.append(f'{clave}: {rf} no está definido en su spec')
        for cod in f.get('codigo') or ():
            if not (raiz / cod.split(':')[0]).is_file():
                out.append(f'{clave}: el código {cod} no existe')
        if estado == 'cubierto':
            probados = [rf for rf in f.get('rf') or () if (m := _RF.match(rf)) and m.group(2) in citas.get(m.group(1), ())]
            if not probados:
                out.append(f'{clave}: «cubierto» sin un RF que cite alguna prueba')
            if not f.get('codigo'):
                out.append(f'{clave}: «cubierto» sin el código que lo hace')
        elif estado in ('parcial', 'falta'):
            if not (f.get('falta') or '').strip():
                out.append(f'{clave}: «{estado}» sin decir qué falta')
            m = _TAREA.match(f.get('tarea') or '')
            tarea = None
            if m and m.group(1) in specs:
                tarea = next((t for t in specs[m.group(1)].tareas if t.id == m.group(2)), None)
            if tarea is None:
                out.append(f'{clave}: «{estado}» sin una tarea de su spec ({f.get("tarea") or "ninguna"})')
            elif tarea.hecha:
                out.append(f'{clave}: su tarea {f["tarea"]} está cerrada y la fila sigue en «{estado}»: actualícela')
        elif not (f.get('motivo') or '').strip():
            out.append(f'{clave}: «informativo» sin motivo')
    return out


def resumen(matriz: dict) -> Counter:
    return Counter(f.get('estado') for f in matriz['unidades'].values())


def comprobar(norma: str, raiz: Path = RAIZ) -> tuple[dict, list[str]]:
    matriz = cargar(norma, raiz)
    specs = {s.numero: s for s in ES.leer_specs(raiz)}
    return matriz, problemas(matriz, unidades_del_registro(matriz, raiz), huella_registrada(matriz['acto'], raiz),
                             specs, ES.citas_de_pruebas(raiz), raiz)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    p.add_argument('--norma', choices=NORMAS, action='append', help='por defecto, todas')
    p.add_argument('--detalle', action='store_true', help='lista cada unidad en parcial o falta con su tarea')
    a = p.parse_args(argv)
    malo = 0
    for norma in a.norma or NORMAS:
        matriz, errores = comprobar(norma)
        cuenta = resumen(matriz)
        print(f'{norma}: {sum(cuenta.values())} unidades; ' + ', '.join(f'{e} {cuenta.get(e, 0)}' for e in ESTADOS))
        if a.detalle:
            for clave, f in sorted(matriz['unidades'].items()):
                if f['estado'] in ('parcial', 'falta'):
                    print(f'  {f["estado"]:<7} {clave} [{f.get("tarea")}] {f.get("falta")}')
        for e in errores:
            print(f'  error: {e}')
        malo |= bool(errores)
    return 1 if malo else 0


if __name__ == '__main__':
    sys.exit(main())

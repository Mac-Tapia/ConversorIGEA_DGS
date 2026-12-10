"""Cierre del F-100 del periodo nuevo: el libro construido comparado hoja a hoja con uno de referencia (spec 107,
RF-234).

Por qué. El operador necesita saber, antes de presentar, qué del libro nuevo coincide con el que ya entregó la empresa
para el mismo año base (la modificación del PIT) y por qué difiere lo demás. Comparar «a ojo» 35 040 filas de
«Registros» y treinta hojas de cálculo no es posible; un número total de celdas distintas tampoco sirve, porque no dice
si la diferencia es un dato que falta (una fuente sin cargar, un medidor que no trae la medición) o un error del
conversor. Aquí cada diferencia queda con su causa:

  - en una hoja de entrada, la celda vacía lleva el motivo del hueco que dejó la construcción (la fuente que falta, la
    barra sin medidor…); una celda escrita con otro valor es una diferencia del conversor, y se dice;
  - en una hoja de cálculo (recalculada en Python con las mismas fórmulas), la diferencia se atribuye a las hojas de
    las que toma y que ya difieren, siguiendo el orden de cálculo de la plantilla; si ninguna de sus hojas de origen
    difiere, la fórmula da otro valor con los mismos datos y queda «sin causa».

El libro de referencia se lee en copia y sin escribir nunca en él (los libros oficiales del usuario no se modifican).
"""
from __future__ import annotations

import math
import re
from collections import defaultdict
from collections.abc import Callable, Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

from . import formatos_plantilla as fp

#: Una celda de un libro se considera igual a la de otro con esta tolerancia (las fórmulas recalculadas en Python y en
#: Excel difieren en la última cifra).
TOLERANCIA = 1e-9
_CELDA = re.compile(r'^([A-Z]+)(\d+)$')


def _igual(a: Any, b: Any) -> bool:
    if a in (None, '') and b in (None, ''):
        return True
    if isinstance(a, bool) or isinstance(b, bool):
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=TOLERANCIA, abs_tol=TOLERANCIA)
    if isinstance(a, (datetime, date)) and isinstance(b, (datetime, date)):
        return a == b
    return str(a).strip() == str(b).strip()


def _valores(ruta: Path | str, hojas: list[str]) -> dict[str, dict[tuple[int, int], Any]]:
    """Los valores guardados de las hojas pedidas (los que calculó Excel), en solo lectura."""
    import openpyxl
    wb = openpyxl.load_workbook(ruta, read_only=True, data_only=True)
    try:
        return {h: {(r, c): v for r, fila in enumerate(wb[h].iter_rows(values_only=True), start=1)
                    for c, v in enumerate(fila, start=1) if v not in (None, '')}
                for h in hojas if h in wb.sheetnames}
    finally:
        wb.close()


def comparar_con_referencia(construido: Path | str, referencia: Path | str, *,
                            estado: Mapping[str, Any] | None = None,
                            clasificacion: fp.Clasificacion | None = None,
                            progreso: Callable[[str], None] | None = None) -> dict[str, Any]:
    """Cada hoja del libro construido contra la del libro de referencia, celda a celda, con la causa de cada
    diferencia. ``estado`` es el de la construcción (``f100_periodo.leer_estado``): de él salen los motivos de los
    huecos. Devuelve ``{'hojas': [...], 'sin_causa': n, 'iguales': n, 'comparadas': n}``."""
    import openpyxl

    from .recalculo import calcular

    avisar = progreso or (lambda _m: None)
    # La clasificación es la de la referencia: en el libro nuevo una hoja sin fuente está vacía y ya no parece de entrada.
    clas = clasificacion or fp.clasificar_libro(referencia)
    motivos = {(h['hoja'], x['columna']): x['motivo'] for h in (estado or {}).get('hojas') or ()
               for x in h.get('huecos') or ()}
    entrada = [h for h in clas.hojas if h.tipo in ('entrada', 'mixta')]
    calculo = [h for h in clas.hojas if h.tipo in ('calculo', 'mixta')]
    avisar('Leyendo el libro de referencia')
    ref = _valores(referencia, [h.nombre for h in clas.hojas])
    wb = openpyxl.load_workbook(construido, keep_links=False)
    salida: list[dict[str, Any]] = []
    difieren: set[str] = set()
    for h in entrada:
        ws = wb[h.nombre]
        r_ref = ref.get(h.nombre, {})
        fila = {'hoja': h.nombre, 'tipo': h.tipo, 'comparadas': 0, 'iguales': 0, 'causas': []}
        for c, filas in sorted(h.celdas.items()):
            letra = fp.letra(c)
            iguales = vacias = otras = 0
            ejemplo = None
            for r in filas:
                nuevo, viejo = ws.cell(r, c).value, r_ref.get((r, c))
                if isinstance(nuevo, str) and nuevo.startswith('='):
                    continue
                if nuevo in (None, '') and viejo in (None, ''):
                    continue
                fila['comparadas'] += 1
                if _igual(nuevo, viejo):
                    iguales += 1
                elif nuevo in (None, ''):
                    vacias += 1
                else:
                    otras += 1
                    ejemplo = ejemplo or {'celda': f'{letra}{r}', 'construido': _json(nuevo), 'referencia': _json(viejo)}
            fila['iguales'] += iguales
            if vacias:
                motivo = motivos.get((h.nombre, letra))
                fila['causas'].append({'columna': letra, 'celdas': vacias, 'clase': 'hueco' if motivo else 'sin_causa',
                                       'causa': motivo or 'vacía en el libro nuevo sin motivo de hueco'})
            if otras:
                fila['causas'].append({'columna': letra, 'celdas': otras, 'clase': 'valor',
                                       'causa': motivos.get((h.nombre, letra))
                                       or 'el conversor escribe otro valor que la referencia', 'ejemplo': ejemplo})
        if fila['causas']:
            difieren.add(h.nombre)
        salida.append(fila)
    # Las de cálculo, en el orden de la plantilla: la diferencia se atribuye a sus hojas de origen que ya difieren.
    nombres = [h.nombre for h in calculo]
    avisar(f'Recalculando {len(nombres)} hojas de cálculo')
    calculado = calcular(wb, nombres, nombre=Path(construido).name) if nombres else {'hojas': {}}
    por_nombre = {h.nombre: h for h in calculo}
    for n in [x for x in clas.orden_de_calculo() if x in por_nombre]:
        h = por_nombre[n]
        valores = calculado['hojas'].get(n) or {}
        r_ref = ref.get(n, {})
        origen_difiere = sorted(o for o in h.origenes if o in difieren and o != n)
        previa = next((f for f in salida if f['hoja'] == n), None)
        # Una hoja mixta toma también de sus propias celdas de entrada. «Registros» de la modificación 2025 (09-12): sus
        # totales suman las columnas de barra, y con 30 barras sin medidor (huecos con su motivo) daban 595 447 celdas
        # «sin causa», cuando la causa eran esos huecos de la misma hoja.
        if previa is not None and previa['causas']:
            origen_difiere.append(f'sus propias celdas de entrada ({n})')
        fila = previa or {'hoja': n, 'tipo': h.tipo, 'comparadas': 0, 'iguales': 0, 'causas': []}
        distintas, ejemplo = 0, None
        for celda, v in valores.items():
            m = _CELDA.match(celda)
            col, r = fp.numero(m.group(1)), int(m.group(2))
            viejo = r_ref.get((r, col))
            if v in (None, '') and viejo in (None, ''):
                continue
            fila['comparadas'] += 1
            if _igual(v, viejo) or (viejo in (None, '') and v == 0):
                fila['iguales'] += 1
            else:
                distintas += 1
                ejemplo = ejemplo or {'celda': celda, 'construido': _json(v), 'referencia': _json(viejo)}
        if distintas:
            difieren.add(n)
            fila['causas'].append({'columna': '*', 'celdas': distintas,
                                   'clase': 'arrastre' if origen_difiere else 'sin_causa',
                                   'causa': (f'toma de {", ".join(origen_difiere)}, que difieren' if origen_difiere
                                             else 'la fórmula da otro valor con los mismos datos de origen'),
                                   'ejemplo': ejemplo})
        if previa is None:
            salida.append(fila)
    sin_causa = sum(x['celdas'] for f in salida for x in f['causas'] if x['clase'] in ('sin_causa', 'valor'))
    return {'hojas': salida, 'sin_causa': sin_causa,
            'comparadas': sum(f['comparadas'] for f in salida), 'iguales': sum(f['iguales'] for f in salida),
            'desconocidas': calculado.get('desconocidas') or []}


def _json(v: Any) -> Any:
    return v.isoformat() if isinstance(v, (datetime, date)) else v


def texto(comparacion: Mapping[str, Any], *, titulo: str = '') -> str:
    """El informe legible: una línea por hoja y, debajo, cada diferencia con su causa."""
    lineas = [titulo] if titulo else []
    lineas.append(f"Celdas comparadas {comparacion['comparadas']}, iguales {comparacion['iguales']}, "
                  f"diferencias sin causa {comparacion['sin_causa']}")
    for f in comparacion['hojas']:
        lineas.append(f"{f['hoja']} ({f['tipo']}): {f['iguales']}/{f['comparadas']} iguales")
        por_causa: dict[tuple[str, str], list[str]] = defaultdict(list)
        celdas: dict[tuple[str, str], int] = defaultdict(int)
        for x in f['causas']:
            k = (x['clase'], x['causa'])
            por_causa[k].append(x['columna'])
            celdas[k] += x['celdas']
        for (clase, causa), cols in por_causa.items():
            lineas.append(f"   {clase}: {celdas[(clase, causa)]} celdas en {', '.join(cols)} — {causa}")
    return '\n'.join(lineas) + '\n'

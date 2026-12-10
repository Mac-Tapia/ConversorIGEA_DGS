"""Lo que trae el expediente del PIT vigente de un área frente a lo que emite el conversor (107:RF-175).

Por qué. Orden del usuario del 2026-12-09: el conversor entrega lo mismo que el PIT vigente (F-100 a F-300, F-205,
F-212 y el ``.pfd``). Cada hoja de los libros del expediente vigente es una pieza: o el conversor la emite (con su
generador, que existe en el código), o la emite en parte, o no la emite; y lo que no emite es un hueco con nombre, su
causa y su tarea, nunca un silencio. El catálogo de piezas está en ``config/pit_entregables.json``; este módulo lista
las hojas de los libros con el lector común (los cuatro formatos de Excel) y arma la matriz.

Los libros del expediente son datos de la distribuidora y no confiables: se leen sin macros y sin COM.
"""
from __future__ import annotations

import importlib
import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ...dominio.pit import PitError

__all__ = ['CATALOGO', 'EXTENSIONES', 'clave_de_hoja', 'generador_existe', 'hojas_del_expediente', 'leer_catalogo',
           'matriz']

CATALOGO = Path(__file__).resolve().parents[4] / 'config' / 'pit_entregables.json'
EXTENSIONES = ('.xlsx', '.xlsm', '.xls', '.xlsb')
ESTADOS = ('si', 'parcial', 'no')


def leer_catalogo(ruta: Path | str | None = None) -> dict[str, dict[str, Any]]:
    datos = json.loads(Path(ruta or CATALOGO).read_text(encoding='utf-8'))
    return {str(k).upper(): v for k, v in (datos.get('piezas') or {}).items()}


def clave_de_hoja(hoja: str) -> str:
    """La pieza de una hoja: sin «AltN» (la misma pieza por alternativa), sin espacios de sobra y en mayúsculas («F-204 »
    del libro vigente es el F-204)."""
    texto = re.sub(r'\s+', ' ', str(hoja)).strip().upper()
    texto = re.sub(r'\s*ALT\.?\s*\d+$', '', texto).strip()
    return texto or str(hoja).strip().upper()


def _pieza(clave: str, catalogo: Mapping[str, Mapping[str, Any]]) -> tuple[str, Mapping[str, Any]] | None:
    """La pieza del catálogo de una clave: exacta o por su comodín («FACTIB. *», «RESUMEN MODULOS *», «ALT*»)."""
    if clave in catalogo:
        return clave, catalogo[clave]
    for k, v in catalogo.items():
        if k.endswith('*') and clave.startswith(k[:-1].rstrip()):
            return k, v
    return None


def hojas_del_expediente(carpeta: Path | str) -> list[dict[str, str]]:
    """Las hojas de todos los libros de Excel de ``carpeta`` (y sus subcarpetas), con su libro."""
    from ...aplicacion.demanda_medida import abrir_libro

    out = []
    for ruta in sorted(Path(carpeta).rglob('*')):
        if ruta.suffix.lower() not in EXTENSIONES or ruta.name.startswith('~$'):
            continue
        try:
            libro = abrir_libro(ruta)
        except (OSError, ValueError, PitError) as exc:
            out.append({'libro': ruta.name, 'hoja': '', 'error': str(exc)})
            continue
        out.extend({'libro': ruta.name, 'hoja': str(h)} for h in libro.sheet_names)
    return out


def generador_existe(ref: str | None) -> bool:
    """``módulo:atributo`` o ``módulo``: que el código lo tenga."""
    if not ref:
        return False
    modulo, _, atributo = str(ref).partition(':')
    try:
        mod = importlib.import_module(modulo)
    except ImportError:
        return False
    return not atributo or hasattr(mod, atributo)


def matriz(hojas: Iterable[Mapping[str, str]], catalogo: Mapping[str, Mapping[str, Any]] | None = None) -> dict[str, Any]:
    """107:RF-175: cada pieza del expediente vigente con lo que hace el conversor (``si``, ``parcial`` o ``no``), su
    generador y si existe, su tarea y la causa del hueco. ``sin_catalogo``: hojas que el catálogo no nombra (una pieza
    nueva del formato: se añade al catálogo con su estado). ``incoherentes``: piezas sin generador ni causa, o con un
    generador que el código no tiene."""
    catalogo = leer_catalogo() if catalogo is None else catalogo
    filas: dict[str, dict[str, Any]] = {}
    sin_catalogo = []
    for h in hojas:
        if not h.get('hoja'):
            continue
        clave = clave_de_hoja(h['hoja'])
        hallada = _pieza(clave, catalogo)
        if hallada is None:
            sin_catalogo.append({'libro': h['libro'], 'hoja': h['hoja'], 'clave': clave})
            continue
        k, pieza = hallada
        fila = filas.setdefault(k, {'pieza': k, 'estado': pieza.get('estado'), 'generador': pieza.get('generador'),
                                    'existe': generador_existe(pieza.get('generador')), 'tarea': pieza.get('tarea'),
                                    'causa': pieza.get('causa'), 'hojas': []})
        fila['hojas'].append(f'{h["libro"]}!{h["hoja"]}')
    incoherentes = []
    for f in filas.values():
        if f['estado'] not in ESTADOS:
            incoherentes.append({**f, 'motivo': f'estado {f["estado"]!r}'})
        elif f['estado'] == 'si' and not f['existe']:
            incoherentes.append({**f, 'motivo': 'dice «sí» y su generador no está en el código'})
        elif f['estado'] != 'si' and not f.get('causa'):
            incoherentes.append({**f, 'motivo': 'hueco sin causa'})
        elif f['estado'] == 'parcial' and f.get('generador') and not f['existe']:
            incoherentes.append({**f, 'motivo': 'parcial con un generador que no está en el código'})
    cuenta = {e: sum(1 for f in filas.values() if f['estado'] == e) for e in ESTADOS}
    return {'piezas': sorted(filas.values(), key=lambda f: f['pieza']), 'cuenta': cuenta,
            'sin_catalogo': sin_catalogo, 'incoherentes': incoherentes}

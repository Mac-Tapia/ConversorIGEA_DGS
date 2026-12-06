"""Reproducir un informe emitido con lo que guardó su corrida, sin DIgSILENT (086:RF-167 a RF-173, recorrido B).

Los informes salen de lo que guardó la ejecución de los casos, nunca de una ejecución nueva. Para que una revisión
técnica pueda comprobarlo meses después, cada generador deja en el JSON par del informe un *sobre*: las entradas exactas
que recibió (perfil y casos), la huella SHA-256 de esas entradas, la de cada fichero que leyó (modelo de la empresa,
imágenes), la del contenido del Word y la de los valores de su libro. Este módulo escribe y lee el sobre; lo abre y
compara :mod:`reproduccion_comparar`, que regenera el Word y el libro con los mismos generadores (y los generadores
usan este: separados, no hay ciclo entre módulos, 002:RF-4).

La codificación es JSON con marcas para lo que JSON no distingue (tuplas, fechas, rutas, claves que no son texto, reales
no finitos y las clases de datos del programa): al reconstruir, el generador recibe los mismos tipos que en la emisión.
Solo se reconstruyen clases de datos del propio paquete; un JSON par manipulado no hace importar nada de fuera.
"""
from __future__ import annotations

import dataclasses
import hashlib
import importlib
import json
import math
import numbers
import zipfile
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path, PurePath
from typing import Any

#: Clave del sobre en el JSON par del informe y la del sobre del libro de la empresa (066).
CLAVE = 'reproduccion'
CLAVE_LIBRO = 'reproduccion_libro'
VERSION = 1
#: Los generadores que guardan su sobre. Los módulos del PIDE, el PIT y el VAD tienen sus propios escritores y no lo
#: guardan todavía: la reproducción lo dice como falta (RF-173).
GENERADORES = ('estudio', 'factibilidad', 'resumen_estudios', 'resumen_caso')
_PAQUETE = 'convertersmartgrid'
#: Cuántas líneas de detalle se enseñan de cada diferencia: lo justo para ver la causa, no el informe entero.
DETALLE = 30


class SobreError(ValueError):
    """Unas entradas que no se pueden guardar o reconstruir tal cual."""


# --------------------------------------------------------------------------- codificación
def codificar(valor: Any) -> Any:
    """El valor en JSON, con marcas para lo que JSON perdería (RF-167)."""
    if valor is None or isinstance(valor, (bool, str)):
        return valor
    if isinstance(valor, numbers.Integral):
        return int(valor)
    if isinstance(valor, numbers.Real):
        real = float(valor)
        return real if math.isfinite(real) else {'__real__': repr(real)}
    if isinstance(valor, datetime):
        return {'__fechahora__': valor.isoformat()}
    if isinstance(valor, date):
        return {'__fecha__': valor.isoformat()}
    if isinstance(valor, PurePath):
        return {'__ruta__': str(valor)}
    if dataclasses.is_dataclass(valor) and not isinstance(valor, type):
        clase = type(valor)
        return {'__clase__': f'{clase.__module__}:{clase.__qualname__}',
                'campos': {f.name: codificar(getattr(valor, f.name)) for f in dataclasses.fields(valor) if f.init}}
    if isinstance(valor, tuple):
        return {'__tupla__': [codificar(x) for x in valor]}
    if isinstance(valor, list):
        return [codificar(x) for x in valor]
    if isinstance(valor, Mapping):
        if all(isinstance(k, str) and not k.startswith('__') for k in valor):
            return {k: codificar(v) for k, v in valor.items()}
        return {'__mapa__': [[codificar(k), codificar(v)] for k, v in valor.items()]}
    raise SobreError(f'no se puede guardar un valor de tipo {type(valor).__module__}.{type(valor).__qualname__}')


def _clase(nombre: str) -> type:
    modulo, _, qualname = nombre.partition(':')
    if not (modulo == _PAQUETE or modulo.startswith(_PAQUETE + '.')) or not qualname or '.' in qualname:
        raise SobreError(f'clase de fuera del programa en el sobre: {nombre}')
    try:
        clase = getattr(importlib.import_module(modulo), qualname)
    except (ImportError, AttributeError) as exc:
        raise SobreError(f'la clase {nombre} del sobre ya no existe: {exc}') from exc
    if not (isinstance(clase, type) and dataclasses.is_dataclass(clase)):
        raise SobreError(f'{nombre} no es una clase de datos del programa')
    return clase


def decodificar(valor: Any) -> Any:
    """La inversa de :func:`codificar` (RF-170)."""
    if isinstance(valor, list):
        return [decodificar(x) for x in valor]
    if not isinstance(valor, dict):
        return valor
    if len(valor) == 1:
        (marca, dato), = valor.items()
        if marca == '__real__':
            return float(dato)
        if marca == '__fechahora__':
            return datetime.fromisoformat(dato)
        if marca == '__fecha__':
            return date.fromisoformat(dato)
        if marca == '__ruta__':
            return Path(dato)
        if marca == '__tupla__':
            return tuple(decodificar(x) for x in dato)
        if marca == '__mapa__':
            return {decodificar(k): decodificar(v) for k, v in dato}
    if set(valor) == {'__clase__', 'campos'}:
        clase = _clase(str(valor['__clase__']))
        return clase(**{k: decodificar(v) for k, v in valor['campos'].items()})
    return {k: decodificar(v) for k, v in valor.items()}


def _rutas(codificado: Any) -> list[str]:
    """Las rutas que lleva el sobre: los ficheros que leyó el generador."""
    if isinstance(codificado, list):
        return [r for x in codificado for r in _rutas(x)]
    if isinstance(codificado, dict):
        if set(codificado) == {'__ruta__'}:
            return [codificado['__ruta__']]
        return [r for x in codificado.values() for r in _rutas(x)]
    return []


# --------------------------------------------------------------------------- huellas
def huella_json(valor: Any) -> str:
    """SHA-256 de un valor ya codificado, con las claves en orden: no depende de cómo se sangró el fichero."""
    texto = json.dumps(valor, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(texto.encode('utf-8')).hexdigest()


def huella_fichero(ruta: str | Path) -> str | None:
    ruta = Path(ruta)
    return hashlib.sha256(ruta.read_bytes()).hexdigest() if ruta.is_file() else None


def huella_docx(ruta: Path) -> str:
    """El contenido del Word: cada parte del paquete con su huella. Los bytes del .docx cambian en cada guardado por
    la fecha de los miembros del zip; las partes no, con las mismas entradas."""
    with zipfile.ZipFile(ruta) as z:
        partes = {n: hashlib.sha256(z.read(n)).hexdigest() for n in sorted(z.namelist())}
    return huella_json(partes)


def celdas_del_libro(ruta: Path) -> dict[str, Any]:
    """Los valores escritos del libro, por «Hoja!Celda»; las fórmulas, como texto."""
    import openpyxl

    libro = openpyxl.load_workbook(ruta)
    celdas: dict[str, Any] = {}
    for hoja in libro.worksheets:
        for fila in hoja.iter_rows():
            for c in fila:
                if c.value is not None:
                    v = c.value
                    celdas[f'{hoja.title}!{c.coordinate}'] = v.isoformat() if isinstance(v, (date, datetime)) else v
    return celdas


def huella_libro(ruta: Path) -> str:
    """Los valores del libro: openpyxl y Excel ponen la hora del guardado en sus propiedades, así que se compara lo
    que dicen sus celdas, no sus bytes."""
    return huella_json(codificar(celdas_del_libro(ruta)))


# --------------------------------------------------------------------------- el sobre al emitir
def version_del_programa() -> str:
    from .. import __version__

    return __version__


def sobre(generador: str, entradas: Mapping[str, Any], *, libro: Path | None = None) -> dict[str, Any]:
    """El sobre de un informe que se va a emitir (RF-167). Si las entradas no se pueden guardar, el sobre dice por qué
    y el informe sale igual (RF-168)."""
    base: dict[str, Any] = {'version': VERSION, 'generador': generador, 'programa': version_del_programa()}
    try:
        codificado = codificar(dict(entradas))
        base.update(entradas=codificado, huella_entradas=huella_json(codificado),
                    ficheros={r: huella_fichero(r) for r in dict.fromkeys(_rutas(codificado))})
    except (SobreError, TypeError, ValueError) as exc:
        return {**base, 'falta': str(exc)}
    if libro is not None and Path(libro).is_file():
        base['huella_libro'] = huella_libro(Path(libro))
    return base


def sobre_del_libro(config: Any, imagenes: Any, plan: Mapping[str, Any], ruta: Path) -> dict[str, Any]:
    """Lo que el libro de la empresa necesita para reproducirse (RF-169)."""
    base: dict[str, Any] = {'version': VERSION, 'programa': version_del_programa()}
    try:
        cfg, img = codificar(config), codificar(imagenes or {})
    except SobreError as exc:
        return {**base, 'falta': str(exc)}
    return {**base, 'config': cfg, 'imagenes': img, 'plan': dict(plan), 'huella_libro': huella_libro(Path(ruta)),
            'ficheros': {r: huella_fichero(r) for r in dict.fromkeys(_rutas(cfg) + _rutas(img))}}

"""Lo común de lo que quedaba de los TdR del VAD sin código (108:RF-122 a RF-145, tareas T75 a T77).

Por qué existe. La matriz de cobertura de los TdR (108:RF-81, 2026-12-08) dejó 119 unidades en «parcial» o «falta»: la
información de la empresa que el numeral 5 pide y nadie validaba, los costos unitarios elaborados, el COyM por procesos
y actividades del Anexo 7, la zonificación de los Cuadros N° 10 y 11, las alternativas a 30 años del Anexo 5, la
confiabilidad de la red adaptada, los factores del numeral 8 y la acreditación de los pilotos. Usuario, 2026-12-08:
los TdR «cubiertos al 100 %, cada sección con sus numerales y anexos».

Cada parte del estudio es una :class:`Parte`: lo que se calculó con su resultado, o el hueco que lo impide. Lo que solo
la empresa puede dar (sus contratos, compras, clientes, costos, tasas objetivo) llega declarado en el caso; cada número
de la norma sale del registro con su cita; nada se rellena con cero (P6).
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ...dominio.registro_normativo import RegistroError, RegistroNormativo, ReglaRemitida, regla_remitida
from . import VadError


@dataclass(frozen=True)
class Parte:
    """Una parte del estudio: las unidades de los TdR que cubre, si se calculó y su resultado, o su hueco."""

    clave: str
    unidades: tuple[str, ...]
    calculado: bool
    hueco: str = ''
    resultado: Mapping[str, Any] = field(default_factory=dict)
    avisos: tuple[str, ...] = ()
    reglas: Mapping[str, str] = field(default_factory=dict)

    def como_dict(self) -> dict[str, Any]:
        return {'clave': self.clave, 'unidades': list(self.unidades), 'calculado': self.calculado,
                'hueco': self.hueco, 'resultado': dict(self.resultado), 'avisos': list(self.avisos),
                'reglas': dict(self.reglas)}


def hueco(clave: str, unidades: Iterable[str], motivo: str, **resultado: Any) -> Parte:
    return Parte(clave, tuple(unidades), False, motivo, resultado)


def reglas(registro: RegistroNormativo, claves: Iterable[str],
           fecha: str | None) -> tuple[dict[str, ReglaRemitida], str]:
    """Las reglas pedidas, o el hueco que nombra las que faltan o no obligan: sin ellas no se supone ningún valor."""
    leidas: dict[str, ReglaRemitida] = {}
    faltan, no_obligan = [], []
    for c in claves:
        try:
            leidas[c] = regla_remitida(registro, c, fecha)
        except RegistroError:
            faltan.append(c)
            continue
        if not leidas[c].obligatoria:
            no_obligan.append(c)
    partes = []
    if faltan:
        partes.append(f'la biblioteca normativa no trae {", ".join(faltan)}')
    if no_obligan:
        partes.append(f'{", ".join(no_obligan)} no obligan (norma no comprobada o sin cita)')
    return leidas, '; '.join(partes)


def huellas(leidas: Mapping[str, ReglaRemitida]) -> dict[str, str]:
    return {c: rv.huella() for c, rv in leidas.items()}


def cita(registro: RegistroNormativo, unidad: str, fecha: str | None = None) -> str:
    """«acto, numeral …, pág. …, líneas …» de una unidad de los TdR (``vad.tdr.*``), o vacío si no está."""
    try:
        rv = registro.regla(unidad, fecha)
    except RegistroError:
        return ''
    r = rv.regla
    return ', '.join(x for x in (rv.norma.acto, r.articulo_o_anexo, f'pág. {r.pagina}' if r.pagina else '',
                                 f'líneas {r.lineas}' if r.lineas else '') if x)


def numero(valor: Any, donde: str, *, positivo: bool = False, maximo: float | None = None) -> float:
    if isinstance(valor, bool) or not isinstance(valor, (int, float)) or not math.isfinite(valor) or valor < 0 \
            or (positivo and valor == 0) or (maximo is not None and valor > maximo):
        rango = f' y como mucho {maximo:g}' if maximo is not None else ''
        raise VadError(f'{donde} tiene que ser un número {"mayor que cero" if positivo else "no negativo"}{rango}, '
                       f'no {valor!r}')
    return float(valor)


def texto(valor: Any, donde: str) -> str:
    if not isinstance(valor, str) or not valor.strip():
        raise VadError(f'{donde} tiene que ser un texto no vacío, no {valor!r}')
    return valor.strip()


def filas(datos: Mapping[str, Any], clave: str, columnas: Sequence[str], *, numericas: Sequence[str] = (),
          donde: str = '') -> list[dict[str, Any]]:
    """Las filas de ``datos[clave]`` con todas sus columnas: las numéricas, números no negativos; las demás, texto."""
    lista = datos.get(clave)
    nombre = donde or clave
    if not isinstance(lista, list) or not lista:
        raise VadError(f'«{nombre}» tiene que ser una lista no vacía de filas con {", ".join(columnas)}')
    salida = []
    for i, f in enumerate(lista, 1):
        if not isinstance(f, Mapping):
            raise VadError(f'«{nombre}», fila {i}: tiene que ser un objeto')
        faltan = [c for c in columnas if c not in f or f[c] in (None, '')]
        if faltan:
            raise VadError(f'«{nombre}», fila {i}: le falta {", ".join(faltan)}')
        fila = dict(f)
        for c in columnas:
            fila[c] = numero(f[c], f'«{nombre}», fila {i}, {c}') if c in numericas else (
                f[c] if isinstance(f[c], (bool, list, dict)) else texto(f[c], f'«{nombre}», fila {i}, {c}'))
        salida.append(fila)
    return salida


def proteger(clave: str, unidades: Iterable[str], fn, *args, **kwargs) -> Parte:
    """La parte calculada por ``fn``, o su hueco con el error de validación (una parte que falla no tumba las demás,
    P6)."""
    try:
        return fn(*args, **kwargs)
    except VadError as exc:
        return hueco(clave, unidades, str(exc))

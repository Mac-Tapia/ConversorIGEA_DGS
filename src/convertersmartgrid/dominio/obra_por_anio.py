"""Una obra del planeamiento con su año de entrada (spec 108, RF-29 y RF-30).

Usuario, 2026-12-05: «todo el planeamiento vinculado año a año». El motor por año de la spec 030 corre la escalera de
obras año a año, hereda las obras de los años anteriores y registra desde qué año entra cada una; el VAD, el PIDE y el
PIT la consumen. Hasta entonces el VAD recibía la inversión del PIDE en bloque, por año de gasto, sin saber qué obra era
ni desde cuándo estaba en servicio: una obra del año 3 no se distinguía de una del año 0.

Este tipo es el contrato mínimo entre ese motor y quien lo consume: qué obra, desde qué año (0 es el año calibrado con
su máxima medida), cuánto cuesta y dónde está. Un costo que falta es ``None`` y se nombra como hueco, nunca cero.
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ObraPorAnio:
    #: El nombre o identificador de la obra (el que da la escalera).
    obra: str
    #: Desde qué año del plan está en servicio: 0 es el año calibrado con su máxima medida.
    anio_entrada: int
    #: Su inversión, en la moneda del estudio que la consume; ``None`` si no se conoce (hueco nombrado, nunca cero).
    costo: float | None
    alimentador: str = ''
    sistema: str = ''
    #: El nivel de tensión del VAD al que suma (``""`` si quien la consume no los distingue).
    nivel: str = ''

    def __post_init__(self) -> None:
        if not isinstance(self.obra, str) or not self.obra.strip():
            raise ValueError('una obra por año necesita su nombre')
        if isinstance(self.anio_entrada, bool) or not isinstance(self.anio_entrada, int) or self.anio_entrada < 0:
            raise ValueError(f'la obra {self.obra}: el año de entrada tiene que ser un entero desde 0, no '
                             f'{self.anio_entrada!r}')
        if self.costo is not None and (isinstance(self.costo, bool) or not isinstance(self.costo, (int, float))
                                       or not math.isfinite(self.costo) or self.costo < 0):
            raise ValueError(f'la obra {self.obra}: el costo tiene que ser un número no negativo, no {self.costo!r}')
        if not (self.alimentador or self.sistema):
            raise ValueError(f'la obra {self.obra}: hace falta su alimentador o su sistema')

    @property
    def clave(self) -> tuple[str, str, str]:
        """La identidad de la obra: la misma en dos filas es una sola inversión."""
        return self.sistema, self.alimentador, self.obra


def _texto(fila: Mapping[str, Any], *claves: str) -> str:
    return next((str(fila[c]) for c in claves if fila.get(c) not in (None, '')), '')


def obras_desde_filas(filas: Iterable[Mapping[str, Any]]) -> list[ObraPorAnio]:
    """Las obras de unas filas JSON, con los nombres del contrato (``obra``, ``anio_entrada``) o los del motor de la 030
    (``nombre``, ``anio``). El motor da una fila por variación de la misma obra: se juntan en una, porque la inversión
    es una sola; si dos filas de la misma obra dicen años o costos distintos, se rechaza nombrándola."""
    juntas: dict[tuple[str, str, str], ObraPorAnio] = {}
    for fila in filas:
        if not isinstance(fila, Mapping):
            raise ValueError(f'una obra por año tiene que ser un objeto, no {type(fila).__name__}')
        anio = fila.get('anio_entrada', fila.get('anio'))
        costo = fila.get('costo')
        obra = ObraPorAnio(obra=_texto(fila, 'obra', 'nombre'), anio_entrada=anio,
                           costo=None if costo is None else costo, alimentador=_texto(fila, 'alimentador'),
                           sistema=_texto(fila, 'sistema'), nivel=_texto(fila, 'nivel'))
        previa = juntas.get(obra.clave)
        if previa is None:
            juntas[obra.clave] = obra
        elif previa != obra:
            raise ValueError(f'la obra {obra.obra} aparece dos veces con distinto año, costo o nivel: sería contar su '
                             'inversión dos veces')
    return list(juntas.values())

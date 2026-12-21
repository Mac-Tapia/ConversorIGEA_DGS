"""118:RF-20, RF-21: cuánto tarda cada etapa de «Con proyecto» por alimentador, y qué etapa pasa de su presupuesto.

Usuario (Chincha, 2026-12-15): «si hacemos una empresa total, un análisis de un área completa, cómo demoraría si en un
par de alimentadores se está demorando». Hasta hoy el tiempo solo se veía en las horas de las líneas del registro; sin
medirlo por etapa no se sabía qué parte (la lectura, el oráculo, la búsqueda o DIgSILENT) se comía las horas, ni si una
mejora acortaba algo.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

#: El alimentador de una etapa que es del sistema entero (la lectura común o la confirmación conjunta).
SISTEMA = '(sistema)'


class Cronometro:
    """Suma el tiempo de cada etapa por alimentador; una etapa repetida (una ronda más) suma, no sustituye."""

    def __init__(self, reloj: Callable[[], float] = time.perf_counter):
        self._reloj = reloj
        self._seg: dict[tuple[str, str], float] = {}
        self._veces: dict[tuple[str, str], int] = {}

    @contextmanager
    def etapa(self, nombre: str, alimentador: str | None = None) -> Iterator[None]:
        """Mide el bloque; también si falla o se cancela, porque un fallo tras una hora también es una hora."""
        clave = (str(alimentador or SISTEMA), str(nombre))
        t0 = self._reloj()
        try:
            yield
        finally:
            self.anotar(clave[1], self._reloj() - t0, clave[0])

    def anotar(self, nombre: str, segundos: float, alimentador: str | None = None) -> None:
        clave = (str(alimentador or SISTEMA), str(nombre))
        self._seg[clave] = self._seg.get(clave, 0.0) + max(float(segundos), 0.0)
        self._veces[clave] = self._veces.get(clave, 0) + 1

    def resumen(self) -> list[dict[str, Any]]:
        """Filas ``alimentador, etapa, segundos, veces``, de la que más tarda a la que menos (empate: por nombre)."""
        filas = [{'alimentador': a, 'etapa': e, 'segundos': round(s, 3), 'veces': self._veces[(a, e)]}
                 for (a, e), s in self._seg.items()]
        return sorted(filas, key=lambda f: (-f['segundos'], f['alimentador'], f['etapa']))

    def por_alimentador(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for (a, _e), s in self._seg.items():
            out[a] = out.get(a, 0.0) + s
        return out

    def de_digsilent(self) -> dict[str, float]:
        """Los segundos que cada alimentador tuvo a DIgSILENT calculando (114:RF-153)."""
        out: dict[str, float] = {}
        for (a, e), s in self._seg.items():
            if e.startswith('DIgSILENT '):
                out[a] = out.get(a, 0.0) + s
        return out

    def total(self) -> float:
        return sum(self._seg.values())


def _min_s(segundos: float) -> str:
    return f'{segundos / 60:.1f} min' if segundos >= 90 else f'{segundos:.0f} s'


def frase(cronometro: Cronometro, maximo: int = 8) -> str:
    """118:RF-20: una línea para el registro con el total y las etapas que más tardan."""
    filas = cronometro.resumen()
    if not filas:
        return 'Tiempo por etapa: nada medido.'
    partes = [f"{f['alimentador']} {f['etapa']} {_min_s(f['segundos'])}" + (f" ({f['veces']} veces)" if f['veces'] > 1 else '')
              for f in filas[:maximo]]
    return (f'Tiempo por etapa (total {_min_s(cronometro.total())}): ' + '; '.join(partes)
            + ('; …' if len(filas) > maximo else '') + '.')


def excedidos(cronometro: Cronometro, presupuesto: Mapping[str, Any] | None) -> list[str]:
    """118:RF-21: las etapas y alimentadores que pasan de su presupuesto.

    ``presupuesto`` es la sección del perfil de la empresa (``escalera.presupuesto_s``): ``por_alimentador`` (segundos de
    todas sus etapas) y ``por_etapa`` (segundos de cada etapa por alimentador). Sin presupuesto no se avisa: el perfil lo
    decide, no un número fijo del código (constitución P13)."""
    if not presupuesto:
        return []
    avisos: list[str] = []
    por_etapa = {str(k): float(v) for k, v in (presupuesto.get('por_etapa') or {}).items() if v}
    for f in cronometro.resumen():
        tope = por_etapa.get(f['etapa'])
        if tope and f['segundos'] > tope:
            avisos.append(f"{f['alimentador']}: la etapa «{f['etapa']}» tardó {_min_s(f['segundos'])}, más que su "
                          f'presupuesto de {_min_s(tope)}.')
    tope_alim = float(presupuesto.get('por_alimentador') or 0.0)
    if tope_alim:
        for a, s in sorted(cronometro.por_alimentador().items()):
            if a != SISTEMA and s > tope_alim:
                avisos.append(f'{a}: tardó {_min_s(s)} en total, más que su presupuesto de {_min_s(tope_alim)}.')
    return avisos

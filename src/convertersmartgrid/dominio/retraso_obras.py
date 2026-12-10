"""Cuánto tarda en entrar una obra aprobada: la distribución empírica del retraso, de la supervisión del PIT (114:RF-130).

Usuario, 2026-12-08: el dataset regulatorio de todas las distribuidoras (116:RF-18) tiene que servir para entrenar. Su
tabla de cumplimiento dice, para cada concesionaria, mes de corte y año previsto de su plan, cuántos elementos estaban
previstos y cuántos en servicio, y cuántos meses lleva vencido ese año. Hasta hoy el entorno de los agentes daba por
hecho que una obra aprobada entra el año que dice su plan; la supervisión muestra que muchas no entran ni tres años
después. Un agente que aprende con ese supuesto propone obras contando con refuerzos que no estarán.

Aquí la fracción en servicio de lo previsto para un año, a los ``k`` años de vencido (meses vencidos // 12), estima
``P(retraso ≤ k)``: la media de esa fracción pesada por los elementos previstos. Se fuerza a no decrecer (una fila
posterior con menos en servicio es otra empresa u otro plan, no una obra que salió) y lo que no ha entrado al último
año medido va al año siguiente, el tope: no se inventa una cola que nadie midió.

Sin E/S: las filas las lee ``aplicacion.dataset_regulatorio``. Las cifras de un año sin filas no se inventan: la
distribución se queda con los años que tienen alguna.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

#: Años de retraso que se miden por separado; los demás se suman al último (ningún corte de la supervisión va más allá
#: de unos pocos años tras el plan, y un año sin filas no se estima).
ANIOS_MAX = 6


class RetrasoError(ValueError):
    """Las filas no dan una distribución; el texto dice por qué."""


def _anio_de_retraso(meses_vencido: Any) -> int | None:
    try:
        m = int(meses_vencido)
    except (TypeError, ValueError):
        return None
    return None if m < 0 else min(m // 12, ANIOS_MAX)


@dataclass(frozen=True)
class DistribucionRetraso:
    """``acumulada[k]`` = P(retraso ≤ k años); la última es 1 (el tope recoge lo que nunca se vio entrar)."""

    acumulada: tuple[float, ...]
    filas: int
    empresas: int

    @classmethod
    def de_cumplimiento(cls, filas: Iterable[Mapping[str, Any]]) -> 'DistribucionRetraso':
        """La distribución de las filas de cumplimiento (las de una partición; el llamador elige cuál)."""
        previstos = np.zeros(ANIOS_MAX + 1)
        en_servicio = np.zeros(ANIOS_MAX + 1)
        usadas, empresas = 0, set()
        for f in filas:
            k = _anio_de_retraso(f.get('meses_vencido'))
            try:
                p, s = float(f.get('previstos') or 0), float(f.get('en_servicio') or 0)
            except (TypeError, ValueError):
                continue
            if k is None or p <= 0:
                continue
            previstos[k] += p
            en_servicio[k] += min(max(s, 0.0), p)
            usadas += 1
            empresas.add(f.get('empresa'))
        medidos = previstos > 0
        if not medidos.any():
            raise RetrasoError('ninguna fila con elementos previstos y un año ya vencido')
        acumulada, previa = [], 0.0
        for k in range(ANIOS_MAX + 1):
            if medidos[k]:
                previa = max(previa, en_servicio[k] / previstos[k])
            acumulada.append(previa)
        ultimo = int(np.flatnonzero(medidos)[-1])
        # Lo que no entró al último año medido va al año siguiente (el tope); los años sin medir detrás no existen.
        acumulada = acumulada[:ultimo + 1] + [1.0]
        return cls(tuple(round(a, 6) for a in acumulada), usadas, len(empresas))

    @property
    def probabilidades(self) -> tuple[float, ...]:
        """P(retraso = k) para k = 0, 1, …, tope."""
        a = (0.0, *self.acumulada)
        return tuple(round(max(a[k + 1] - a[k], 0.0), 6) for k in range(len(self.acumulada)))

    @property
    def media(self) -> float:
        return float(sum(k * p for k, p in enumerate(self.probabilidades)))

    def sortear(self, rng: np.random.Generator) -> int:
        """Un retraso en años, con la probabilidad de cada uno."""
        u = float(rng.random())
        return next((k for k, a in enumerate(self.acumulada) if u < a), len(self.acumulada) - 1)

    def como_dict(self) -> dict[str, Any]:
        return {'acumulada': list(self.acumulada), 'probabilidades': list(self.probabilidades),
                'media_anios': round(self.media, 4), 'filas': self.filas, 'empresas': self.empresas}

    @classmethod
    def de_dict(cls, d: Mapping[str, Any]) -> 'DistribucionRetraso':
        acumulada = tuple(float(x) for x in d['acumulada'])
        if not acumulada or any(b < a for a, b in zip(acumulada, acumulada[1:])) or abs(acumulada[-1] - 1.0) > 1e-9:
            raise RetrasoError('la acumulada tiene que crecer y acabar en 1')
        return cls(acumulada, int(d.get('filas') or 0), int(d.get('empresas') or 0))


def validar(dist: DistribucionRetraso, filas: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """116:RF-19: lo aprendido medido con otras empresas (las de validación): la distancia de Kolmogórov entre las dos
    acumuladas y la diferencia de retraso medio. Sin filas de validación, se dice y no se mide."""
    try:
        otra = DistribucionRetraso.de_cumplimiento(filas)
    except RetrasoError as exc:
        return {'medida': False, 'motivo': str(exc)}
    n = max(len(dist.acumulada), len(otra.acumulada))

    def hasta(d: DistribucionRetraso) -> list[float]:
        return list(d.acumulada) + [1.0] * (n - len(d.acumulada))

    ks = max(abs(a - b) for a, b in zip(hasta(dist), hasta(otra)))
    return {'medida': True, 'ks': round(ks, 6), 'media_aprendida': round(dist.media, 4),
            'media_validacion': round(otra.media, 4), 'error_media_anios': round(abs(dist.media - otra.media), 4),
            'filas_validacion': otra.filas, 'empresas_validacion': otra.empresas}

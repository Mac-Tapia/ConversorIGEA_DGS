"""La variante de la matriz de familias y sus huellas (082:RF-94 a RF-96).

``escenarios.familia`` pone en la familia de un episodio la huella de su variante, y la matriz de familias arma las
variantes con ``escenarios``: las dos estaban en ``matriz_familias`` y cada módulo importaba al otro (ciclo que la guarda
de capas encontró el 2026-12-06, 002:RF-4). Aquí no se importa ninguno de los dos.
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

#: 082:RF-96: versión del reparto por familias. La 1 era proyecto + alimentadores + tramos abiertos; la 2 añade la huella
#: de la maniobra y de la obra de la variante. Va dentro de la huella de cada familia de variante, así que una familia de
#: la 1 (el caso base y todo lo guardado antes) no cambia y los modelos anteriores conservan su genealogía (060:RF-3).
VERSION_REPARTO = 2

#: Lo que identifica una obra; sin ``id`` del espacio ni ``casos``, que no la cambian: la misma obra guardada dos veces o
#: pedida para otro caso es la misma familia.
CAMPOS_DE_OBRA = ('clase', 'alimentador', 'barra', 'tramo', 'tramos', 'q_kvar', 'escalones', 'consigna_pu', 'rango_pct',
                  'pasos', 'tipo', 'tipo_cable', 'toda_troncal', 'hasta', 'configuracion', 'vecino', 'maniobra',
                  'maniobra_clase', 'enlace', 'enlace_clase')


def _huella(objeto: Any) -> str:
    return hashlib.sha256(json.dumps(objeto, sort_keys=True, default=str).encode('utf-8')).hexdigest()[:16]


def obra_canonica(obra: Mapping[str, Any]) -> dict[str, Any]:
    """La obra con solo lo que la identifica (``CAMPOS_DE_OBRA``), sin valores vacíos."""
    return {k: obra[k] for k in CAMPOS_DE_OBRA if obra.get(k) not in (None, '', (), [], False)}


def huella_de_obra(obra: Mapping[str, Any] | None) -> str | None:
    return _huella(obra_canonica(obra)) if obra else None


@dataclass(frozen=True)
class Variante:
    """Un punto de la matriz: un factor de demanda sobre un estado (maniobras abiertas y, si la hay, una obra)."""

    factor_carga: float
    maniobras_abiertas: tuple[str, ...] = ()
    obra: Mapping[str, Any] | None = field(default=None, compare=False)

    @property
    def huella_obra(self) -> str | None:
        return huella_de_obra(self.obra)

    @property
    def familia_local(self) -> tuple[tuple[str, ...], str | None]:
        """El estado topológico: lo que comparten los puntos de demanda de una misma familia."""
        return tuple(sorted(self.maniobras_abiertas)), self.huella_obra

    @property
    def clave(self) -> str:
        return _huella([round(self.factor_carga, 4), sorted(self.maniobras_abiertas), self.huella_obra])

    def escenario(self) -> dict[str, Any]:
        """El escenario del plan de ``tools/escenarios_pf.py``, el que guarda el episodio en ``accion.escenario``.

        ``tramos_abiertos`` va vacío: la N-1 de la matriz es de maniobras (082:RF-91); el campo se queda porque lo leen
        los episodios guardados antes."""
        out: dict[str, Any] = {'factor_carga': float(self.factor_carga), 'tramos_abiertos': [],
                               'maniobras_abiertas': sorted(self.maniobras_abiertas)}
        if self.obra:
            out['obra'] = dict(self.obra)
        return out

    def __eq__(self, otra: object) -> bool:
        return isinstance(otra, Variante) and self.clave == otra.clave

    def __hash__(self) -> int:
        return hash(self.clave)


def variante_de(escenario: Mapping[str, Any]) -> Variante:
    return Variante(float(escenario.get('factor_carga') or 0.0), tuple(escenario.get('maniobras_abiertas') or ()),
                    escenario.get('obra') or None)


def clave_de_escenario(escenario: Mapping[str, Any]) -> str:
    """La clave de un escenario ya simulado, para no repetirlo (024:RF-40)."""
    return variante_de(escenario).clave


def huella_de_variante(escenario: Mapping[str, Any]) -> dict[str, Any] | None:
    """082:RF-94, RF-95, RF-96: lo que la variante añade a su familia, con la versión del reparto; ``None`` sin maniobra
    ni obra de la matriz, para que la familia del caso base y de lo ya guardado sea la de siempre."""
    abiertas = sorted(escenario.get('maniobras_abiertas') or ())
    obra = escenario.get('obra') or None
    if not abiertas and not obra:
        return None
    return {'reparto': VERSION_REPARTO, 'maniobras': abiertas, 'obra': huella_de_obra(obra)}

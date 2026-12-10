"""Spec 114 (RF-123): las redes de todos los sistemas eléctricos que lleva un paquete de Colab de las obras.

Desde el 2026-12-07 ``entrenar_colab`` deja, junto a la red del proyecto elegido (``grafo.json``), la de cada otro
sistema en ``sistemas/<seudónimo>/`` y un ``sistemas.json`` que las lista; pero ``madrl_entrenar.py`` y ``masac_agente.py
entrenar`` solo leían ``--grafo``: entrenaban con una red y el paquete viajaba con las demás para nada (auditoría del
2026-12-08). Aquí se leen todas, con sus parámetros y sus episodios, y se elige una por episodio con la semilla.

Sin ``sistemas.json`` (un paquete de un solo proyecto) la única red es la de ``--grafo``, como siempre.
"""
from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

#: El esquema con que ``entrenar_colab`` escribe ``sistemas.json`` (``ESQUEMA_SISTEMAS``).
ESQUEMA_SISTEMAS = 'csg-madrl-sistemas-v1'
#: Lo que se suma a la semilla para elegir la red de cada episodio: así la elección no gasta el azar de la política.
SAL_ELECCION = 114123


class SistemasError(ValueError):
    """Un ``sistemas.json`` que no se puede usar: entrenar con una parte sin decirlo sería medir otra cosa."""


@dataclass(frozen=True)
class RedDelPaquete:
    seudonimo: str
    carpeta: Path
    grafo: dict[str, Any]
    principal: bool

    @property
    def parametros(self) -> Path:
        return self.carpeta / 'parametros.json'

    def episodios(self, nombre: str) -> Path:
        """La carpeta de episodios de esta red con el mismo nombre que la de la principal (``episodios``)."""
        return self.carpeta / nombre


def redes_del_paquete(grafo: Path, sistemas: Path | None) -> tuple[list[RedDelPaquete], list[str]]:
    """La red principal (``grafo``) y las de ``sistemas.json``, cada una con su carpeta; y lo que se dice.

    La principal va primero. Un sistema cuyo ``grafo.json`` no está es un error: el paquete se preparó con él."""
    grafo = Path(grafo)
    principal = RedDelPaquete('principal', grafo.parent, json.loads(grafo.read_text(encoding='utf-8')), True)
    if sistemas is None:
        return [principal], []
    sistemas = Path(sistemas)
    if not sistemas.is_file():
        return [principal], [f'sin {sistemas.name}: solo la red del proyecto elegido']
    m = json.loads(sistemas.read_text(encoding='utf-8'))
    if m.get('schema') != ESQUEMA_SISTEMAS:
        raise SistemasError(f"{sistemas.name}: esquema {m.get('schema')!r}, no {ESQUEMA_SISTEMAS}")
    redes = [principal]
    for s in m.get('sistemas') or []:
        if s.get('principal'):
            redes[0] = RedDelPaquete(str(s.get('seudonimo') or 'principal'), principal.carpeta, principal.grafo, True)
            continue
        carpeta = sistemas.parent / str(s['carpeta'])
        ruta = carpeta / 'grafo.json'
        if not ruta.is_file():
            raise SistemasError(f"{sistemas.name}: el sistema {s.get('seudonimo')} no trae su grafo.json")
        redes.append(RedDelPaquete(str(s['seudonimo']), carpeta, json.loads(ruta.read_text(encoding='utf-8')), False))
    fuera = m.get('fuera') or []
    avisos = [f"{len(redes)} sistemas en el paquete"]
    if fuera:
        avisos.append(f"{len(fuera)} fuera del paquete por no llegar a norma")
    return redes, avisos


class EleccionDeRed:
    """Qué red juega cada episodio: una al azar con la semilla, reproducible y sin tocar el azar de la política."""

    def __init__(self, n: int, semilla: int) -> None:
        if n < 1:
            raise SistemasError('ninguna red para entrenar')
        self.n = n
        self._rng = np.random.default_rng([int(semilla), SAL_ELECCION])
        self.veces = [0] * n

    def siguiente(self) -> int:
        i = 0 if self.n == 1 else int(self._rng.integers(self.n))
        self.veces[i] += 1
        return i


def resumen_de_redes(redes: Sequence[RedDelPaquete], veces: Sequence[int] | None = None) -> list[dict[str, Any]]:
    """Lo que dice el resultado de cada red: su seudónimo, sus barras y en cuántos episodios jugó."""
    return [{'seudonimo': r.seudonimo, 'principal': r.principal, 'barras': len(r.grafo.get('nodos') or {}),
             **({'episodios': int(veces[i])} if veces is not None else {})} for i, r in enumerate(redes)]

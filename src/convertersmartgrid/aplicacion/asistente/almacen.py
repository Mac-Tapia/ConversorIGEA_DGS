"""Dónde guarda el asistente lo suyo, siempre en la máquina (spec 026, P9).

Ejemplos de órdenes, modelos, índice del proyecto y registros (decisiones, consultas a
internet, avisos). Los registros son JSONL de solo añadir: auditar es leerlos (RF-28,
RF-31); nada se reescribe.
"""
from __future__ import annotations

from ...dominio.util import publicar_duradero

import json
import os
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

_cerrojo = threading.Lock()


def raiz() -> Path:
    """``CSG_ASISTENTE_DATA`` o los registros del asistente en la raíz de datos (065:RF-28): ``registros/asistente``."""
    # 002:RF-2: la raíz común está en runtime_paths; el asistente no importa la web.
    from ...dominio.runtime_paths import ruta_componente

    return ruta_componente('_asistente')


def ruta(*partes: str) -> Path:
    """065:RF-28: la ruta de una pieza del asistente (``model_registry``, ``aprendizaje``, ``colab``, ``indice``…).

    Cada pieza va a su tipo (modelos, datasets, RAG); con una raíz fijada a mano (``CSG_ASISTENTE_DATA`` o una prueba
    que sustituye ``raiz``), todas siguen dentro de ella como antes (065:RF-29).
    """
    from ...dominio.runtime_paths import ruta_vecina

    return ruta_vecina(raiz(), ('_asistente',), ('_asistente', *partes))


def ahora() -> str:
    return datetime.now().astimezone().isoformat(timespec='seconds')


def anotar(registro: str, fila: dict[str, Any]) -> dict[str, Any]:
    """Añade una fila con su fecha al registro ``<registro>.jsonl``."""
    fila = {'fecha': ahora(), **fila}
    ruta = raiz() / f'{registro}.jsonl'
    with _cerrojo:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with open(ruta, 'a', encoding='utf-8') as f:
            f.write(json.dumps(fila, ensure_ascii=False, default=str) + '\n')
            # 086:RF-1: una orden confirmada o una lección no se pierden en un corte de luz.
            f.flush()
            os.fsync(f.fileno())
    return fila


def leer(registro: str, ultimas: int | None = None) -> list[dict[str, Any]]:
    """Las filas del registro, en orden; una línea rota se salta (un corte a mitad)."""
    ruta = raiz() / f'{registro}.jsonl'
    if not ruta.is_file():
        return []
    filas = []
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        try:
            filas.append(json.loads(linea))
        except ValueError:
            continue
    return filas[-ultimas:] if ultimas else filas


def guardar_json(nombre: str, datos: Any) -> Path:
    """Escribe ``<nombre>.json`` de forma atómica."""
    ruta = raiz() / f'{nombre}.json'
    publicar_duradero(ruta, json.dumps(datos, ensure_ascii=False, indent=2, default=str))
    return ruta


_CANDADO_JSON = threading.RLock()


def actualizar_json(nombre: str, cambiar: Callable[[dict[str, Any]], Any]) -> dict[str, Any]:
    """113:RF-109: lee, cambia y escribe ``<nombre>.json`` bajo candado, entre hilos y entre procesos.

    Auditoría del 06-12: ``vigilancia.json`` lo leían, cambiaban y escribían sin candado el corte de los vinculados, el
    de los reentrenos y el cierre de un entrenamiento vigilado; dos a la vez perdían una de las dos actualizaciones.
    ``cambiar`` recibe el diccionario actual (vacío si no existe) y lo cambia en su sitio."""
    from ..training_coordinator import abrir_guardia_exclusiva

    with _CANDADO_JSON:
        guardia_ruta = raiz() / f'.{nombre}.json.guard'
        limite = time.monotonic() + 30.0
        while True:
            try:
                guardia = abrir_guardia_exclusiva(guardia_ruta)
                break
            except BlockingIOError:
                if time.monotonic() > limite:
                    raise
                time.sleep(0.05)
        try:
            datos = leer_json(nombre) or {}
            cambiar(datos)
            guardar_json(nombre, datos)
            return datos
        finally:
            guardia.close()


def leer_json(nombre: str, defecto: Any = None) -> Any:
    ruta = raiz() / f'{nombre}.json'
    if not ruta.is_file():
        return defecto
    try:
        return json.loads(ruta.read_text(encoding='utf-8'))
    except ValueError:
        return defecto

"""Concordancia del veredicto del oráculo de obras con DIgSILENT (spec 082, RF-17 y RF-18).

El error medio de tensión no dice si el oráculo acierta en lo que decide: «esta variante cumple». Chiguano y Bosso
(Electricity 2026, doi 10.3390/electricity7040141) miden la decisión de factibilidad y los falsos factibles aparte del
error de tensión: un falso factible es una variante que el oráculo aprueba y DIgSILENT rechaza, y es la que cuesta una
corrida de 800 a 1 300 s por alimentador (Pisco, 2026-12-03).

Lee las filas que deja 087:RF-17 (``variantes_medidas.jsonl``: ``sistema``, ``grupo`` = alimentador, ``rasgos.oraculo_cumple``
y ``cumple`` de DIgSILENT). El conjunto se congela (se ordena, se quitan duplicados y se le saca su huella) para que la
prueba mida siempre lo mismo.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

#: 082:RF-18: el límite inferior de Wilson al 95 % que debe alcanzar la concordancia.
CONCORDANCIA_MINIMA = 0.95
Z_95 = 1.959963984540054


def wilson_inferior(aciertos: int, n: int, z: float = Z_95) -> float:
    """El límite inferior del intervalo de Wilson de una proporción; 0 sin observaciones."""
    if n <= 0:
        return 0.0
    p = aciertos / n
    centro = p + z * z / (2 * n)
    margen = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (centro - margen) / (1 + z * z / n)


def fila(f: Mapping[str, Any]) -> dict[str, Any] | None:
    """Una fila de 087:RF-17 en la forma del conjunto; ``None`` si no trae los dos veredictos."""
    rasgos = f.get('rasgos') or {}
    if 'oraculo_cumple' not in rasgos or 'cumple' not in f:
        return None
    return {'sistema': str(f.get('sistema') or ''), 'alimentador': str(f.get('grupo') or ''),
            'oraculo': bool(float(rasgos['oraculo_cumple'])), 'digsilent': bool(f['cumple']),
            'rasgos': {k: float(v) for k, v in sorted(rasgos.items())}}


def congelar(filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """El conjunto congelado: sin duplicados, en orden y con su huella."""
    vistas = {json.dumps(x, sort_keys=True) for f in filas if (x := fila(f)) is not None}
    ordenadas = sorted(vistas)
    return {'huella': hashlib.sha256('\n'.join(ordenadas).encode('utf-8')).hexdigest(),
            'filas': [json.loads(x) for x in ordenadas]}


def cargar(ruta: Path | str) -> dict[str, Any]:
    """El conjunto de un fichero congelado (``.json``) o de las ``variantes_medidas.jsonl`` de una carpeta."""
    ruta = Path(ruta)
    if ruta.is_file() and ruta.suffix == '.json':
        return json.loads(ruta.read_text(encoding='utf-8'))
    ficheros = [ruta] if ruta.is_file() else sorted(ruta.rglob('variantes_medidas.jsonl'))
    filas = []
    for f in ficheros:
        for linea in f.read_text(encoding='utf-8').splitlines():
            if linea.strip():
                filas.append(json.loads(linea))
    return congelar(filas)


def concordancia(filas: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """082:RF-17: aciertos, límite de Wilson y falsos factibles, en total y por alimentador."""
    grupos: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    todas = list(filas)
    for f in todas:
        grupos[f"{f['sistema']}/{f['alimentador']}"].append(f)

    def medir(fs: list[Mapping[str, Any]]) -> dict[str, Any]:
        n = len(fs)
        aciertos = sum(f['oraculo'] == f['digsilent'] for f in fs)
        falsos_factibles = sum(f['oraculo'] and not f['digsilent'] for f in fs)
        rechazadas = sum(not f['digsilent'] for f in fs)
        return {'n': n, 'aciertos': aciertos, 'concordancia': aciertos / n if n else None,
                'wilson_inferior': wilson_inferior(aciertos, n), 'falsos_factibles': falsos_factibles,
                'falsos_infactibles': sum(f['digsilent'] and not f['oraculo'] for f in fs),
                'tasa_falsos_factibles': falsos_factibles / rechazadas if rechazadas else None}

    return {**medir(todas), 'por_alimentador': {g: medir(fs) for g, fs in sorted(grupos.items())}}

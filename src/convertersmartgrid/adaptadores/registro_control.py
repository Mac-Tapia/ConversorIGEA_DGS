"""Spec 114 (RF-122, RF-7): el veredicto de la puerta de control, escrito junto a la política y leído por el modo sombra.

La puerta (``dominio.puerta_control``) solo decide; sin este registro, una política que pasaba se quedaba igual en
sombra porque nadie guardaba el veredicto, y el «Hecho cuando» de T56 pide que la que pasa «quede registrada en control
con su evidencia». El fichero ``control.json`` va en la carpeta de la política y se escribe atómico
(``dominio.util.write_json_atomic``): un corte a mitad nunca deja un control a medio escribir.

Al leerlo, por defecto es sombra (RF-7): sin fichero, ilegible, con motivos, sin huella de evidencia o con reglas del
conversor que ya no son las vigentes (RF-113: tras el cambio del 2026-12-07, la recalibración sin cambios físicos, una
política aprobada antes vuelve a sombra hasta pasar otra vez la puerta).
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ..dominio.puerta_control import CONTROL, SOMBRA
from ..dominio.reglas_conversor import huella as huella_de_reglas
from ..dominio.util import write_json_atomic

#: El nombre del registro del veredicto dentro de la carpeta de la política.
FICHERO_CONTROL = 'control.json'


def registrar_veredicto(carpeta_politica: Path | str, veredicto: Mapping[str, Any]) -> Path:
    """114:RF-122: escribe el veredicto (modo, motivos, puertas y huellas) junto a la política; devuelve la ruta."""
    carpeta = Path(carpeta_politica)
    if not carpeta.is_dir():
        raise FileNotFoundError(f'no existe la carpeta de la política: {carpeta}')
    faltan = [k for k in ('modo', 'motivos', 'puertas', 'huella_evidencia', 'huella_reglas') if k not in veredicto]
    if faltan:
        raise ValueError(f'el veredicto no viene de la puerta de control: le falta {", ".join(faltan)}')
    ruta = carpeta / FICHERO_CONTROL
    write_json_atomic(ruta, dict(veredicto))
    return ruta


def leer_veredicto(carpeta_politica: Path | str) -> dict[str, Any] | None:
    """El veredicto registrado, o ``None`` si no hay o no se puede leer."""
    ruta = Path(carpeta_politica) / FICHERO_CONTROL
    try:
        datos = json.loads(ruta.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    return datos if isinstance(datos, dict) else None


def modo_registrado(carpeta_politica: Path | str) -> tuple[str, str]:
    """114:RF-7 y RF-122: el modo en que trabaja la política y por qué; sombra salvo un control vigente y completo."""
    v = leer_veredicto(carpeta_politica)
    if v is None:
        return SOMBRA, 'sin veredicto de la puerta de control registrado'
    if v.get('modo') != CONTROL or v.get('motivos'):
        return SOMBRA, 'la puerta de control la dejó en sombra'
    huella_ev = v.get('huella_evidencia')
    if not (isinstance(huella_ev, str) and len(huella_ev) == 64):
        return SOMBRA, 'el veredicto registrado no trae la huella de su evidencia'
    vigente = huella_de_reglas()
    if v.get('huella_reglas') != vigente:
        return SOMBRA, (f"aprobada con las reglas {v.get('huella_reglas')}; las vigentes son {vigente}: "
                        'debe pasar otra vez la puerta')
    return CONTROL, f'en control con la evidencia {huella_ev}'

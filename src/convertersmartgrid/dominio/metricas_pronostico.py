"""Las medidas de precisión de un pronóstico contra lo ocurrido (089:RF-120), sin dependencias del adaptador.

Estaban en ``adaptadores/pronostico_demanda.py``; el 2026-11-28 el usuario pidió que cada corrida en Colab deje un
estudio completo con intervalos por bootstrap de cada medida (113:RF-39), y el estudio vive en ``aplicacion``, que no
puede importar un adaptador (spec 002). Se mudaron aquí sin cambiar una cifra: el adaptador las importa de este módulo.
"""
from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np


def error_de_maxima(real: np.ndarray, p: np.ndarray) -> float:
    ok = np.isfinite(real)
    if not ok.any() or not np.abs(real[ok]).max():
        return float('nan')
    return abs(float(p[ok].max()) - float(real[ok].max())) / float(np.abs(real[ok]).max())


def metricas_completas(pares: Sequence[tuple[np.ndarray, np.ndarray]], *, q05: float | None = None, q95: float | None = None,
                       referencia: Sequence[tuple[np.ndarray, np.ndarray]] | None = None) -> dict[str, float | int | None]:
    """Todas las medidas de precisión de un modelo contra lo ocurrido, sobre los pares (real, pronóstico) (089:RF-120).

    El operador pidió el 2026-11-23 ver, además del WAPE y del error en la máxima que deciden la puerta, todo lo que dice
    si el pronóstico es verdadero: el error en la unidad de la serie (MAE, RMSE), el relativo (WAPE, sMAPE, RMSE sobre el
    desvío), el sesgo en valor y en porcentaje, el R², la mejora sobre la referencia (1 − MAE / MAE de la referencia, en
    los mismos instantes), el error y el desfase de la máxima, y la banda q05–q95: su cobertura, su ancho relativo y la
    pérdida pinball de sus dos cuantiles. Ninguna entra en la puerta (RF-63 sigue igual): se informan."""
    reales, pron, maximas, desfases = [], [], [], []
    for r, p in pares:
        r, p = np.asarray(r, dtype=float), np.asarray(p, dtype=float)
        ok = np.isfinite(r) & np.isfinite(p)
        if not ok.any():
            continue
        reales.append(r[ok])
        pron.append(p[ok])
        maximas.append(error_de_maxima(np.where(ok, r, np.nan), np.where(ok, p, -np.inf)))
        desfases.append(abs(int(np.argmax(np.where(ok, p, -np.inf))) - int(np.argmax(np.where(ok, r, -np.inf)))) * 0.25)
    if not reales:
        return {'n': 0}
    y, p = np.concatenate(reales), np.concatenate(pron)
    e = p - y
    suma, mae = float(np.abs(y).sum()), float(np.abs(e).mean())
    rmse, desvio = float(np.sqrt(np.mean(e ** 2))), float(y.std())
    denominador = np.abs(y) + np.abs(p)
    salida: dict[str, float | int | None] = {
        'n': int(len(y)), 'mae': mae, 'rmse': rmse, 'wape': float(np.abs(e).sum()) / suma if suma else None,
        'smape': float(np.mean(np.where(denominador > 0, 2 * np.abs(e) / np.where(denominador > 0, denominador, 1), 0.0))),
        'rmse_relativo': rmse / desvio if desvio else None, 'sesgo': float(e.mean()),
        'sesgo_pct': float(e.sum()) / suma if suma else None,
        'r2': 1 - float(np.sum(e ** 2)) / float(np.sum((y - y.mean()) ** 2)) if desvio else None,
        'error_maxima_mediana': float(np.median([m for m in maximas if math.isfinite(m)])) if any(math.isfinite(m) for m in maximas) else None,
        'desfase_maxima_h_mediana': float(np.median(desfases)),
    }
    if referencia is not None:
        er = [np.asarray(pr, dtype=float) - np.asarray(rr, dtype=float) for rr, pr in referencia]
        er = np.concatenate([x[np.isfinite(x)] for x in er]) if er else np.zeros(0)
        mae_ref = float(np.abs(er).mean()) if er.size else 0.0
        salida['mejora_sobre_referencia'] = 1 - mae / mae_ref if mae_ref else None
    if q05 is not None and q95 is not None:
        bajo, alto = p + q05, p + q95
        salida['cobertura'] = float(np.mean((y >= bajo) & (y <= alto)))
        salida['ancho_banda_relativo'] = float(np.mean(alto - bajo)) / float(np.abs(y).mean()) if np.abs(y).mean() else None
        pinball = [float(np.mean(np.maximum(q * (y - c), (q - 1) * (y - c)))) for q, c in ((0.05, bajo), (0.95, alto))]
        salida['pinball_q05'], salida['pinball_q95'] = pinball
    return salida

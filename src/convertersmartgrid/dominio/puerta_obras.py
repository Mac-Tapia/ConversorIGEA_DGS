"""La puerta del aprendizaje de obras: 100 % en norma y costo no peor que la referencia (074:RF-6).

Estaba en ``adaptadores/madrl_obras.py``; se mudó al dominio el 2026-11-28 sin cambiarla para que el estudio de cada
corrida de Colab (113:RF-47) dé su veredicto con la misma regla que ``tools/madrl_puerta.py``, y ``aplicacion`` no
puede importar un adaptador (spec 002). El adaptador la sigue ofreciendo con el mismo nombre.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any


def puerta_del_aprendizaje(aprendido: Sequence[Mapping[str, Any]], referencia: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Si el piloto sigue: en alimentadores no vistos, 100 % en norma y costo no peor que NSGA-II (074:RF-6).

    Solo cuentan las redes que la referencia deja en norma: donde nadie llega, ninguna política puede pasar, y
    exigirlo rechazaba al aprendizaje por una red sin solución con esas obras (usuario, 2026-11-02).
    """
    if not aprendido or len(aprendido) != len(referencia):
        return {'sigue': False, 'motivo': 'hacen falta los mismos alimentadores no vistos en los dos'}
    pares = [(a, r) for a, r in zip(aprendido, referencia, strict=True) if r['en_norma']]
    if not pares:
        return {'sigue': False, 'motivo': 'la referencia no deja en norma ninguna red no vista: no hay con qué compararlo'}
    aprendido, referencia = [a for a, _r in pares], [r for _a, r in pares]
    en_norma = sum(bool(x['en_norma']) for x in aprendido) / len(aprendido)
    costo, base = sum(x['costo'] for x in aprendido), sum(x['costo'] for x in referencia)
    if en_norma < 1:
        return {'sigue': False, 'en_norma': en_norma, 'motivo': f'solo {en_norma:.0%} queda en norma'}
    if costo > base:
        return {'sigue': False, 'en_norma': en_norma, 'motivo': f'cuesta {costo:,.0f} frente a {base:,.0f} de la referencia'}
    return {'sigue': True, 'en_norma': en_norma, 'motivo': f'cuesta {costo:,.0f} frente a {base:,.0f} de la referencia'}

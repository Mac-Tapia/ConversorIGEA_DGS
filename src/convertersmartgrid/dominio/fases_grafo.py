"""Letras de fase del grafo del gemelo y potencia de cada fase de las cargas (spec 082, RF-19 y RF-20).

El grafo del gemelo guardaba solo cuántas fases tiene cada rama (``nlnph``, ``nt2ph``): en Pisco, 1 057 ramas de una o dos
fases (2026-12-03), sin saber en cuál. Con eso el oráculo de obras resolvía la red equilibrada y DIgSILENT, desequilibrado,
daba el doble de caída. DIgSILENT no guarda la letra de una barra de una o dos fases: guarda en cada cubículo qué fase de
su barra toma cada fase del elemento (``StaCubic.it2p1..3``, 054:RF-3) y en cada barra cuántas tiene (``ElmTerm.phtech``).
Las letras se deducen desde las barras trifásicas, que son «ABC», recorriendo las ramas.

Puro: lo usa ``tools/digital_twin_snapshot_pf.py`` con lo que lee de DIgSILENT y las pruebas sin él.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

LETRAS = 'ABC'


def ordenar(letras: str) -> str:
    """Las letras sin repetir y en el orden A, B, C."""
    return ''.join(x for x in LETRAS if x in letras)


def fases_del_lado(clase: str, n: int, lado: str, conexion: str | None) -> int:
    """Cuántas fases de su barra toma un elemento en ese lado.

    Un transformador de una o dos unidades con la alta en D va entre fases (054:RF-4: «alta en D a la tensión entre
    líneas»): su alta toma n + 1 fases. Todo lo demás toma las suyas.
    """
    if clase == 'ElmTr2' and lado == 'desde' and n < 3 and str(conexion or '').upper().startswith('D'):
        return n + 1
    return n


def _toma(letras_barra: str, it2p: Sequence[int], n: int) -> str | None:
    """Las letras que toma un elemento de ``n`` fases de una barra con esas letras; ``None`` si no se puede saber."""
    if len(letras_barra) == 3 or len(letras_barra) == n:
        indices = list(it2p)[:n]
        if len(indices) < n or any(int(i) >= len(letras_barra) for i in indices):
            return None
        return ordenar(''.join(letras_barra[int(i)] for i in indices))
    # Barra de baja de un monofásico: sus letras son las de la media que la alimenta (más de las que tiene).
    return letras_barra


def letras_de_barras(barras: Mapping[str, int], ramas: Sequence[Mapping[str, Any]]) -> tuple[dict[str, str], dict[str, str]]:
    """Las letras de cada barra y de cada rama, deducidas desde las barras trifásicas (082:RF-19).

    ``barras``: id → número de fases de su ``phtech``. Cada rama: ``id``, ``clase``, ``desde``, ``hasta``, ``n`` (sus fases),
    ``it2p_desde`` e ``it2p_hasta`` (los ``it2p`` de cada cubículo) y, en un transformador, ``conexion_alta``.

    La baja de un transformador de una o dos unidades toma las letras de su alta: son las fases de la media donde cae su
    carga, como hace el oráculo de la conversión (082:RF-6). Lo que no se alcanza desde una barra trifásica queda sin letras
    y lo dice quien llame.
    """
    letras = {b: LETRAS for b, n in barras.items() if int(n or 0) >= 3}
    de_rama: dict[str, str] = {}
    pendientes = list(ramas)
    cambio = True
    while cambio and pendientes:
        cambio = False
        quedan = []
        for r in pendientes:
            n = max(int(r.get('n') or 3), 1)
            clase = str(r.get('clase') or 'ElmLne')
            hecho = False
            for lado, otro in (('desde', 'hasta'), ('hasta', 'desde')):
                barra = r.get(lado)
                if barra not in letras:
                    continue
                k = fases_del_lado(clase, n, lado, r.get('conexion_alta'))
                propias = _toma(letras[barra], r.get(f'it2p_{lado}') or (0, 1, 2), k)
                if propias is None:
                    continue
                de_rama[str(r.get('id'))] = propias
                destino = r.get(otro)
                if destino is not None and destino not in letras:
                    if clase == 'ElmTr2' or int(barras.get(destino) or 3) != len(propias):
                        letras[destino] = propias
                    else:
                        # La barra de destino toma cada letra en la posición que dice su cubículo.
                        it2p = list(r.get(f'it2p_{otro}') or (0, 1, 2))[:len(propias)]
                        lugar = sorted(range(len(propias)), key=lambda i: int(it2p[i]) if i < len(it2p) else i)
                        letras[destino] = ordenar(''.join(propias[i] for i in lugar))
                    cambio = True
                hecho = True
                break
            if hecho:
                cambio = True
            else:
                quedan.append(r)
        pendientes = quedan
    return letras, de_rama


def letras_de_carga(letras_barra: str, fases_barra: int, it2p: Sequence[int], n: int) -> str:
    """Las letras de una carga de ``n`` fases en su barra; en la baja de un monofásico, las de su barra."""
    if len(letras_barra) != fases_barra:
        return letras_barra
    return _toma(letras_barra, it2p, min(n, len(letras_barra))) or letras_barra


def potencia_por_fase(p: float, q: float, letras: str, por_fase: Sequence[tuple[float, float]] | None = None
                      ) -> dict[str, tuple[float, float]]:
    """P y Q de cada letra: las de ``por_fase`` (``plinir/s/t``, ``qlinir/s/t``) si la carga es desequilibrada; si no, la
    total repartida por igual entre sus fases, como la consume DIgSILENT (054:RF-4)."""
    letras = ordenar(letras) or LETRAS
    if por_fase is not None and any(abs(a) + abs(b) > 0 for a, b in por_fase):
        salida: dict[str, tuple[float, float]] = {}
        # Sin ``strict=``: este módulo lo cargan los guiones de DIgSILENT con Python 3.9 (103:RF-5).
        for letra, (pf, qf) in zip(letras, por_fase):
            pa, qa = salida.get(letra, (0.0, 0.0))
            salida[letra] = (pa + float(pf), qa + float(qf))
        return salida
    return {letra: (p / len(letras), q / len(letras)) for letra in letras}

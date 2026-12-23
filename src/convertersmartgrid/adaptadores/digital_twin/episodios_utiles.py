"""Qué episodios del búfer del gemelo enseñan a cada PINN, para el aviso de reentreno (spec 113, RF-185).

Aparte de ``oraculo`` y ``pinn_fases`` porque pregunta a los dos: dentro de uno de ellos cerraría un ciclo.
"""
from __future__ import annotations

import json
import time

from ...dominio.digital_twin.episode import leer_episodio
from ...dominio.util import MemoPorFichero
from . import oraculo, pinn_fases
from .buffer import raiz_buffer
from .flujo_fases import tiene_letras

#: Lo que dio cada episodio, que no cambia nunca, recordado también entre reinicios de la web.
_ENSENA = MemoPorFichero('episodios_que_ensenan')


def _leer_fichero(ruta):
    """El episodio de un fichero del búfer. Sin abrir ``BuferEpisodios``: abrirlo puede rehacer su índice y mandar lo
    ilegible a cuarentena, y contar para un aviso no debe mover nada."""
    return leer_episodio(json.loads(ruta.read_text(encoding='utf-8')))


def _a_quien_ensena(ruta) -> dict[str, bool]:
    """113:RF-185: a qué familia de la PINN enseña el episodio de ``ruta``; inválido, a ninguna.

    Un fallo del disco sí sale: se recordaría para siempre como «no enseña» un fichero bloqueado un momento."""
    try:
        e = _leer_fichero(ruta)
    except (KeyError, ValueError):
        return {'pinn_gemelo': False, 'pinn_fases': False}
    if e.clase.value not in oraculo.CLASES_OBJETIVO:
        return {'pinn_gemelo': False, 'pinn_fases': False}
    return {'pinn_gemelo': oraculo.por_que_no_ensena(e) is None,
            'pinn_fases': (pinn_fases.por_que_no_ensena(e) is None
                           and tiene_letras((e.topologia or {}).get('grafo') or {}))}


def episodios_que_ensenan(familia_colab: str, desde: float | None, presupuesto_s: float) -> tuple[int, int, int]:
    """113:RF-185: ``(nuevos, anteriores, por_revisar)`` de los episodios que enseñan a ``familia_colab``.

    El 2026-12-22 el aviso daba «525 episodios nuevos» de la PINN del gemelo y su paquete salía con los mismos 76 del
    28-11: se contaban los ficheros por su fecha, y lo nuevo era de flujo desequilibrado, que ese modelo no representa.
    Lo que dio cada episodio, que no cambia nunca, se recuerda. Leer el búfer entero lleva minutos (7 GB ese día): cada
    llamada lee, del más reciente al más antiguo, lo que cabe en ``presupuesto_s`` y dice cuántos le quedan.
    """
    objetos = raiz_buffer() / 'objetos'
    if not objetos.is_dir():
        return 0, 0, 0
    fin = time.monotonic() + presupuesto_s
    fechas = sorted(((f.stat().st_mtime, f) for f in objetos.rglob('*.json')), key=lambda x: (-x[0], x[1].name))
    nuevos = anteriores = por_revisar = 0

    def leer(ruta):
        if time.monotonic() >= fin:
            raise TimeoutError
        return _a_quien_ensena(ruta)
    try:
        for fecha, ruta in fechas:
            try:
                ensena = _ENSENA(ruta, leer)[familia_colab]
            except OSError:          # sin tiempo o sin poder leerlo: queda por revisar, y lo recordado se sigue contando
                por_revisar += 1
                continue
            if ensena and (desde is None or fecha > desde):
                nuevos += 1
            elif ensena:
                anteriores += 1
    finally:
        _ENSENA.guardar()
    return nuevos, anteriores, por_revisar

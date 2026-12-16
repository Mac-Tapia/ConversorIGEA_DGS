"""Spec 118: el tiempo de cada etapa de «Con proyecto» por alimentador y su presupuesto."""
from __future__ import annotations

import random

import pytest

from convertersmartgrid.aplicacion import tiempos_etapa as te


class _Reloj:
    """Un reloj que avanza lo que se le diga, para que la prueba no dependa de la máquina."""

    def __init__(self):
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


@pytest.mark.parametrize('semilla', range(5))
def test_118_rf20_suma_cada_etapa_por_alimentador_y_las_repetidas(semilla):
    """118:RF-20 — cada etapa suma su tiempo por alimentador; una ronda repetida suma y cuenta sus veces."""
    rng = random.Random(semilla)
    reloj = _Reloj()
    c = te.Cronometro(reloj)
    alims = [f'A{rng.randrange(1000)}x{i}' for i in range(rng.randint(2, 6))]
    esperado: dict[tuple[str, str], float] = {}
    for _ in range(rng.randint(5, 30)):
        a, e = rng.choice(alims + [None]), rng.choice(['lectura', 'oraculo', 'busqueda', 'digsilent'])
        d = rng.uniform(0.1, 900)
        with c.etapa(e, a):
            reloj.t += d
        clave = (a or te.SISTEMA, e)
        esperado[clave] = esperado.get(clave, 0.0) + d
    filas = c.resumen()
    assert {(f['alimentador'], f['etapa']): f['segundos'] for f in filas} == pytest.approx(
        {k: round(v, 3) for k, v in esperado.items()}, abs=1e-3)
    assert [f['segundos'] for f in filas] == sorted((f['segundos'] for f in filas), reverse=True)
    assert c.total() == pytest.approx(sum(esperado.values()))
    assert te.frase(c).startswith('Tiempo por etapa (total ')


def test_118_rf20_un_fallo_tambien_cuenta_su_tiempo():
    """118:RF-20 — una etapa que falla o se cancela también se mide: una hora perdida es una hora."""
    reloj = _Reloj()
    c = te.Cronometro(reloj)
    with pytest.raises(RuntimeError):
        with c.etapa('digsilent', 'B1'):
            reloj.t += 600
            raise RuntimeError('cancelado')
    assert c.resumen() == [{'alimentador': 'B1', 'etapa': 'digsilent', 'segundos': 600.0, 'veces': 1}]


def test_118_rf21_avisa_la_etapa_y_el_alimentador_que_pasan_del_presupuesto():
    """118:RF-21 — se dice la etapa y el alimentador que pasan de su presupuesto; sin presupuesto del perfil, nada."""
    c = te.Cronometro(_Reloj())
    c.anotar('digsilent', 1800, 'B1')
    c.anotar('oraculo', 30, 'B1')
    c.anotar('oraculo', 10, 'B2')
    c.anotar('lectura', 5000)                                    # del sistema: no es de ningún alimentador
    assert te.excedidos(c, None) == [] and te.excedidos(c, {}) == []
    avisos = te.excedidos(c, {'por_etapa': {'digsilent': 900, 'oraculo': 60}, 'por_alimentador': 1200})
    assert len(avisos) == 2
    assert any('B1' in a and '«digsilent»' in a for a in avisos)
    assert any(a.startswith('B1: tardó') for a in avisos)
    assert not any('B2' in a for a in avisos) and not any(te.SISTEMA in a and 'tardó' in a and 'total' in a for a in avisos)

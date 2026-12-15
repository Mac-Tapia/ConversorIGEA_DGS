"""101:RF-25 — lo físico de vuelta a la lectura del gemelo: qué transformadores cambiaron y qué bancos faltan.

Caso real (Pisco(1), 2026-12-11): la primera versión de la recalibración solo en demandas devolvió transformadores al
«Caso base» y borró bancos del operador. Las lecturas de estas pruebas son sintéticas."""
from __future__ import annotations

import os
import random

import pytest

from apoyo import cargar_herramienta

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))
RED = 'Network Model.IntPrjfolder\\Network Data.IntPrjfolder\\Red.ElmNet\\'


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('restituir_fisico_pf.py', 'restituir_fisico_101', tools_en_path=True)


def _tipo(kva):
    return {'strn': kva / 1000.0, 'uktr': 4.0, 'pcutr': kva / 100.0, 'pfe': kva / 600.0, 'curmg': 1.7}


@pytest.mark.parametrize('k', range(3))
def test_101_rf25_los_transformadores_distintos_de_la_lectura(guion, k):
    rnd = random.Random(SEMILLA + k)
    n = rnd.randint(3, 40)
    ramas = [{'id': f'ElmTr2:{RED}S{i}.ElmSubstat\\TR_S{i}.ElmTr2', 'clase': 'ElmTr2',
              'tipo': _tipo(rnd.choice((50, 100, 160, 250))), 'unidades': 1} for i in range(n)]
    lectura = {'topologia': {'grafo': {'ramas': ramas + [{'id': f'ElmLne:{RED}L1.ElmLne', 'clase': 'ElmLne'}]}}}
    leidos = guion.transformadores_leidos(lectura)
    assert len(leidos) == n
    cambiados = set(rnd.sample(sorted(leidos), rnd.randint(1, n)))
    actuales = {}
    for clave, l in leidos.items():
        t = dict(l['tipo'])
        if clave in cambiados:
            t = _tipo(t['strn'] * 1000 * 2.5)
        actuales[clave] = {'tipo': t, 'unidades': l['unidades']}
    assert set(guion.cambios_de_transformadores(leidos, actuales)) == cambiados, SEMILLA


def test_101_rf25_la_ruta_es_la_misma_en_la_lectura_y_en_digsilent(guion):
    lectura = f'ElmTr2:{RED}S1.ElmSubstat\\TR_S1.ElmTr2'
    digsilent = f'\\Usuario.IntUser\\P(1).IntPrj\\{RED}S1.ElmSubstat\\TR_S1.ElmTr2'
    assert guion.clave_de_red(lectura) == guion.clave_de_red(digsilent)


def test_101_rf25_el_tipo_igual_y_las_unidades(guion):
    leido = _tipo(160)
    assert guion.tipo_igual(leido, {**_tipo(160), 'utrn_h': 22.9, 'utrn_l': 0.22}, 22.9, 0.22)
    assert not guion.tipo_igual(leido, {**_tipo(250), 'utrn_h': 22.9, 'utrn_l': 0.22}, 22.9, 0.22)
    assert not guion.tipo_igual(leido, {**_tipo(160), 'utrn_h': 10.0, 'utrn_l': 0.22}, 22.9, 0.22)
    l = {'C': {'tipo': leido, 'unidades': 2}}
    assert guion.cambios_de_transformadores(l, {'C': {'tipo': _tipo(160), 'unidades': 1}}) == ['C']


def test_101_rf25_los_bancos_que_faltan(guion):
    bancos = [{'id': f'ElmShnt:{RED}BC_CAL_F1_{i}.ElmShnt', 'nodo': f'ElmTerm:{RED}B{i}.ElmTerm', 'q_paso_mvar': 0.3,
               'escalones': 1.0, 'ushnm': 10.0, 'en_servicio': True} for i in range(1, 5)]
    leidos = guion.bancos_leidos({'topologia': {'grafo': {'bancos': bancos}}})
    assert sorted(leidos) == ['BC_CAL_F1_1', 'BC_CAL_F1_2', 'BC_CAL_F1_3', 'BC_CAL_F1_4']
    assert leidos['BC_CAL_F1_2']['barra'] == guion.clave_de_red(f'{RED}B2.ElmTerm')
    assert guion.bancos_que_faltan(leidos, {'BC_CAL_F1_1', 'OTRO'}) == ['BC_CAL_F1_2', 'BC_CAL_F1_3', 'BC_CAL_F1_4']

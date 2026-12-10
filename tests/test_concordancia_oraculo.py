"""Spec 082, RF-17 y RF-18: el veredicto del oráculo de obras frente al de DIgSILENT, con los falsos factibles aparte."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from convertersmartgrid.dominio import concordancia_oraculo as co

VARIABLE = 'CSG_CONCORDANCIA_OBRAS'


def _medida(sistema, grupo, oraculo, cumple):
    return {'sistema': sistema, 'grupo': grupo, 'rasgos': {'oraculo_cumple': 1.0 if oraculo else 0.0, 'v_min': 0.95},
            'cumple': cumple}


def test_082_rf17_wilson_y_falsos_factibles_aparte():
    """082:RF-17 — 95 aciertos de 100 no bastan para 0,95 (Wilson: 0,888); los falsos factibles se cuentan aparte."""
    assert co.wilson_inferior(95, 100) == pytest.approx(0.8882, abs=1e-4)
    assert co.wilson_inferior(0, 0) == 0.0
    filas = ([_medida('S', 'F1', True, True)] * 3 + [_medida('S', 'F1', True, False)]
             + [_medida('S', 'F2', False, True), _medida('S', 'F2', False, False)])
    conjunto = co.congelar(filas)
    assert len(conjunto['filas']) == 4                       # sin duplicados
    r = co.concordancia(conjunto['filas'])
    assert r['n'] == 4 and r['aciertos'] == 2 and r['falsos_factibles'] == 1 and r['falsos_infactibles'] == 1
    assert r['por_alimentador']['S/F1']['falsos_factibles'] == 1
    assert r['por_alimentador']['S/F1']['tasa_falsos_factibles'] == 1.0     # la única rechazada, aprobada
    assert r['por_alimentador']['S/F2']['tasa_falsos_factibles'] == 0.0


def test_082_rf17_conjunto_congelado_desde_la_carpeta(tmp_path):
    """082:RF-17 — de las ``variantes_medidas.jsonl`` de una carpeta, el mismo conjunto y la misma huella."""
    for i, sub in enumerate(('a', 'b')):
        d = tmp_path / sub
        d.mkdir()
        (d / 'variantes_medidas.jsonl').write_text(
            '\n'.join(json.dumps(_medida('S', f'F{i}', i == 0, True)) for _ in range(2)) + '\n', encoding='utf-8')
    uno, otro = co.cargar(tmp_path), co.cargar(tmp_path)
    assert uno['huella'] == otro['huella'] and len(uno['filas']) == 2
    congelado = tmp_path / 'conjunto.json'
    congelado.write_text(json.dumps(uno), encoding='utf-8')
    assert co.cargar(congelado) == uno


def _de_version(version, n, desde=0, acierta=True):
    """``n`` filas distintas (el conjunto congelado quita duplicados) de una versión del oráculo."""
    return [{'sistema': 'S', 'grupo': 'F1', 'rasgos': {'oraculo_cumple': 1.0, 'v_min': 0.9 + (desde + i) / 1e5},
             'cumple': acierta, **({'version_oraculo': version} if version else {})} for i in range(n)]


def test_082_rf118_decide_la_version_vigente_con_sus_200_filas():
    """082:RF-118 — decide la versión vigente, con 200 filas y Wilson ≥ 0,95; las de antes se informan sin decidir; con
    menos filas falla y dice cuántas faltan."""
    # Las de antes, todas falsas factibles (como las 396 del 2026-12-09), no deciden.
    viejas = _de_version(None, 50, acierta=False) + _de_version('v0', 50, acierta=False)
    juicio = co.juicio_vigente(co.concordancia(co.congelar(viejas + _de_version('v1', 200))['filas']), 'v1')
    assert juicio['pasa'] and juicio['n'] == 200 and juicio['faltan'] == 0, juicio
    assert set(juicio['otras']) == {'v0', co.SIN_VERSION}
    # 199 filas, todas acertadas: falla y dice que falta una.
    corto = co.juicio_vigente(co.concordancia(co.congelar(viejas + _de_version('v1', 199))['filas']), 'v1')
    assert not corto['pasa'] and corto['faltan'] == 1 and 'falta 1 fila' in corto['motivo'], corto
    # Ninguna de la versión vigente: faltan las 200.
    nada = co.juicio_vigente(co.concordancia(co.congelar(viejas)['filas']), 'v1')
    assert not nada['pasa'] and nada['n'] == 0 and nada['faltan'] == co.FILAS_MINIMAS_VIGENTE, nada
    # Con sus 200 filas y 10 desacuerdos (Wilson 0,914): falla por la concordancia, no por las filas.
    malas = _de_version('v1', 190) + _de_version('v1', 10, desde=190, acierta=False)
    bajo = co.juicio_vigente(co.concordancia(co.congelar(malas)['filas']), 'v1')
    assert not bajo['pasa'] and bajo['faltan'] == 0 and 'Wilson' in bajo['motivo'], bajo


def test_082_rf18_concordancia_con_la_evidencia_real():
    """082:RF-18, RF-118 — con las variantes medidas en DIgSILENT (``CSG_CONCORDANCIA_OBRAS``), la versión vigente del
    oráculo tiene al menos 200 filas y el límite inferior de Wilson de su concordancia es de 0,95 o más; las versiones
    anteriores y los falsos factibles se informan aparte."""
    from convertersmartgrid.adaptadores.optimizacion_oraculo import VERSION_ORACULO
    ruta = os.environ.get(VARIABLE)
    if not ruta:
        pytest.skip(f'{VARIABLE} no está: sin variantes medidas en DIgSILENT no se mide la concordancia')
    conjunto = co.cargar(Path(ruta))
    assert conjunto['filas'], f'{ruta} no tiene variantes con los dos veredictos'
    r = co.concordancia(conjunto['filas'])
    juicio = co.juicio_vigente(r, VERSION_ORACULO)
    print(json.dumps({'total': {k: v for k, v in r.items() if k not in ('por_alimentador', 'por_version')},
                      'por_version': r['por_version'], 'vigente': juicio}, ensure_ascii=False))
    assert juicio['pasa'], juicio['motivo']

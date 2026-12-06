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


def test_082_rf18_concordancia_con_la_evidencia_real():
    """082:RF-18 — con las variantes medidas en DIgSILENT (``CSG_CONCORDANCIA_OBRAS``), el límite inferior de Wilson de la
    concordancia es de 0,95 o más; los falsos factibles se informan aparte."""
    ruta = os.environ.get(VARIABLE)
    if not ruta:
        pytest.skip(f'{VARIABLE} no está: sin variantes medidas en DIgSILENT no se mide la concordancia')
    conjunto = co.cargar(Path(ruta))
    assert conjunto['filas'], f'{ruta} no tiene variantes con los dos veredictos'
    r = co.concordancia(conjunto['filas'])
    print(json.dumps({k: v for k, v in r.items() if k != 'por_alimentador'}, ensure_ascii=False))
    assert r['wilson_inferior'] >= co.CONCORDANCIA_MINIMA, (
        f"concordancia {r['concordancia']:.3f} (Wilson {r['wilson_inferior']:.3f}) en {r['n']} variantes; "
        f"falsos factibles {r['falsos_factibles']}")

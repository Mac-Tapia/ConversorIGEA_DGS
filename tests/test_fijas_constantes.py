"""004:RF-127 — con la tasa de crecimiento, la máxima de la cabecera crece y las fijas no: son fijas y constantes.

Usuario (2026-12-11): «las cargas fijas no deben tener tasa de crecimiento: son fijas y constantes». Antes el plan de la
calibración multiplicaba por (1 + tasa) el registro de cada fija (``crecer_fija``) y ``tools/crecimiento_caso_pf.py``
escalaba todas las cargas del caso, también las fijas. La red y los libros de estas pruebas son sintéticos."""
from __future__ import annotations

import json
import os
import random

import pytest

from apoyo import cargar_herramienta
from test_client_period_contract import _maxima, _workspace

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


def _plan(services, ws, tasa, fijas):
    plan = services.ajuste_plan(ws, 'P', _maxima(), '', .01, crecimiento=tasa)
    return json.loads(open(ws.cargas_planes[plan['token']]['path'], encoding='utf-8').read())


def test_004_rf127_la_tasa_sube_la_cabecera_y_no_las_fijas(tmp_path, monkeypatch):
    from convertersmartgrid.presentacion.web import services

    rnd = random.Random(SEMILLA)
    tasa = rnd.choice((0.0346, 0.05, 0.07))
    fijas = [{'codigo': f'C{i}', 'nombre': f'Cliente {i}', 'sed': f'SE{i}', 'pot': rnd.uniform(20, 400),
              'p_registro_kw': rnd.uniform(20, 400), 'q_registro_kvar': rnd.uniform(5, 100), 'radial': 'A1'}
             for i in range(rnd.randint(1, 8))]
    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'ConverterSmartGrid')
    monkeypatch.setattr(services, 'hay_suministros', lambda _ws: True)
    monkeypatch.setattr(services, 'demanda_clientes',
                        lambda *a, **k: {'cruzados': [dict(f) for f in fijas], 'no_cruzados': []})
    sin = _plan(services, _workspace(tmp_path / 'sin'), None, fijas)
    con = _plan(services, _workspace(tmp_path / 'con'), tasa, fijas)
    assert con['crecimiento'] == tasa
    assert con['objetivo']['kw'] == pytest.approx(sin['objetivo']['kw'] * (1 + tasa)), SEMILLA
    assert con['objetivo']['kvar'] == pytest.approx(sin['objetivo']['kvar'] * (1 + tasa))
    por_codigo = {c['codigo']: c for c in con['clientes']}
    for f in fijas:
        c = por_codigo[f['codigo']]
        for campo in ('pot', 'p_registro_kw', 'q_registro_kvar'):
            assert c[campo] == pytest.approx(f[campo]), (SEMILLA, f['codigo'], campo)
        assert 'crecimiento' not in c


def test_004_rf127_el_crecimiento_por_caso_no_escala_las_fijas(tmp_path, capsys):
    guion = cargar_herramienta('crecimiento_caso_pf.py', 'crecimiento_caso_fijas', tools_en_path=True)
    plan = tmp_path / 'plan.json'
    plan.write_text(json.dumps({'feeder': 'A1', 'clientes': [{'sed': 'SE1'}, {'sed': ' SE2 '}, {'sed': None}]}),
                    encoding='utf-8')
    assert guion.fijas_de_los_planes([plan]) == {'SE1', 'SE2'}
    # Sin planes ni --fijas no se sabe cuáles son fijas: no se escala nada (antes de conectar con DIgSILENT).
    rc = guion.main(['--proyecto', 'P', '--caso', 'Cargas nuevas', '--factor', '1.07',
                     '--output-json', str(tmp_path / 'i.json')])
    assert rc == 2 and 'fijas' in capsys.readouterr().out


def test_004_rf137_el_crecimiento_que_no_cabe_no_impide_calibrar(tmp_path, monkeypatch):
    """004:RF-137 — la capacidad de la red se juzga con la máxima medida: lo que la tasa no cabe va a «Con proyecto».
    Pisco (2026-12-11): PA218 calibraba al 0 % y con el 5 % se quedaba sin calibrar (188 kW frente a 183 kW)."""
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'carpeta_pf', lambda: 'ConverterSmartGrid')
    monkeypatch.setattr(services, 'hay_suministros', lambda _ws: False)
    tope = _maxima()[0]['kw'] * 1.01                       # su red da lo medido (1 000 kW), no lo crecido (1 050)

    def capacidad(alimentador, kw, *a, **k):
        return (kw <= tope), ('' if kw <= tope else f'{alimentador}: no cabe')

    monkeypatch.setattr(services, 'capacidad_de_calibrar', capacidad)
    ws = _workspace(tmp_path)
    plan = services.ajuste_plan(ws, 'P', _maxima(), '', .01, crecimiento=0.05)
    assert plan.get('token'), plan
    assert any('lo que no cabe va al diagnóstico' in a for a in plan['avisos']), plan['avisos']   # 004:RF-137

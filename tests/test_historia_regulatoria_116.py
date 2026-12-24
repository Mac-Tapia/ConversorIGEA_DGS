"""116 T30: las alternativas y las observaciones de los planes anteriores en el dataset. Todo inventado."""
import json
from pathlib import Path

import pytest

from convertersmartgrid.aplicacion import almacen_dataset as ad
from convertersmartgrid.aplicacion import dataset_regulatorio as dr
from convertersmartgrid.aplicacion import historia_regulatoria as hr

SAL = b'sal-de-prueba'


def _alt(n, elegida=False):
    return {'alternativa': n, 'tipos': ['SET nueva'], 'kv': [60.0], 'mva': [25.0], 'km': [13.2], 'anios': [2026],
            'costo_total': 100.0, 'elegida': elegida, 'descripcion': 'Nueva SET Lugar Secreto'}


def _grupo(plan='2017-2021', pagina=1, elegida='1'):
    return {'empresa': 'ALFA', 'plan': plan, 'etapa': 'fijación', 'area': '08', 'documento': 'ALFA.pdf', 'pagina': pagina,
            'titulo': 'SET Lugar Secreto', 'alternativas': [_alt('1', elegida == '1'), _alt('2', elegida == '2')]}


def _obs(**k):
    return {'empresa': 'ALFA', 'periodo': '2017-2021', 'area': '08', 'documento': 'ALFA.pdf', 'pagina': 3, 'numero': '1',
            'alcance': 'general', 'temas': ['Factores de pérdidas'], 'conclusion': 'subsanada',
            'observacion': 'Lugar Secreto sin sustento', **k}


def test_116_rf62_rf63_filas_con_seudonimo_sin_texto_y_sin_rechazar_lo_no_decidido():
    """116:RF-62, RF-63 — cada alternativa con sus magnitudes; el grupo sin elegida la deja vacía; nada nombra a nadie."""
    h = hr.tablas_de_historia({'pit': {'alternativas': [_grupo(), _grupo(pagina=2, elegida='')], 'observaciones': [_obs()]},
                               'vad': {'observaciones': [_obs(), _obs(empresa='', area=''), _obs(periodo='')]}}, sal=SAL)
    alt, obs = h['tablas']['alternativas'], h['tablas']['observaciones']
    assert sorted((a['elegida'] is None, a['elegida'] or 0) for a in alt) == [(False, 0), (False, 1), (True, 0), (True, 0)]
    assert {a['opciones'] for a in alt} == {2} and alt[0]['km'] == [13.2]
    assert sorted(o['tarea'] for o in obs) == ['pit', 'vad'] and len({o['observacion_id'] for o in obs}) == 2
    assert [d['motivo'] for d in h['descartadas']] == ['sin empresa ni área', 'sin periodo']
    texto = json.dumps(h['tablas'], ensure_ascii=False)
    assert 'ALFA' not in texto and 'Secreto' not in texto
    for t, filas in h['tablas'].items():
        assert all(set(f) - {'particion'} <= dr.CAMPOS[t] for f in filas)


def test_116_rf62_dos_grupos_de_la_misma_pagina_no_se_tapan():
    """116:RF-62 — mismo documento, página y título con otras obras son otro grupo; el mismo leído dos veces, uno."""
    otro = _grupo()
    otro['alternativas'][0]['descripcion'] = 'Segunda terna'
    h = hr.tablas_de_historia({'pit': {'alternativas': [_grupo(), otro, _grupo()]}}, sal=SAL)
    assert len(h['tablas']['alternativas']) == 4 and len({a['grupo'] for a in h['tablas']['alternativas']}) == 2


def test_116_rf65_el_informe_de_un_area_entera_entra_a_nombre_de_su_area():
    """116:RF-65 — sin empresa y con área, las filas entran con el seudónimo del área, distinto del de cualquier empresa."""
    h = hr.tablas_de_historia({'pit': {'alternativas': [_grupo(), {**_grupo(), 'empresa': ''}]}}, sal=SAL)
    assert len({a['empresa'] for a in h['tablas']['alternativas']}) == 2 and not h['descartadas']


def test_116_rf62_el_periodo_de_prueba_solo_examina():
    """116:RF-62 — las del periodo de prueba quedan fuera del entrenamiento."""
    h = hr.tablas_de_historia({'pit': {'alternativas': [_grupo(), _grupo('2025-2029')]}}, sal=SAL, periodos_prueba=['2025-2029'])
    assert {(a['periodo'] == '2025-2029', a['particion'] == 'prueba') for a in h['tablas']['alternativas']} == {(True, True), (False, False)}


def test_116_rf64_solo_la_historia_no_da_de_baja_lo_demas(tmp_path, monkeypatch, capsys):
    """116:RF-64 — con --historia sola, la base suma sus tablas y conserva las que ya tenía; repetirla no cambia nada."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'tools'))
    monkeypatch.setattr('convertersmartgrid.aplicacion.entrenamiento_remoto.sal_colab', lambda *a, **k: SAL)
    import dataset_regulatorio as herramienta
    fila = {'empresa': dr.seudonimo('ALFA', SAL), 'corte': '2021-01', 'factor': 'terreno', 'particion': 'entrenamiento'}
    dr.escribir_version({'frenaje': [fila], 'resumen': {'particion': {'modo': 'periodo', 'periodos_prueba': ['2025-2029']}}}, tmp_path / 'b')
    historia = tmp_path / 'h'
    historia.mkdir()
    (historia / 'alternativas_pit.jsonl').write_text(json.dumps(_grupo()) + '\n', encoding='utf-8')
    (historia / 'observaciones_pit.jsonl').write_text(json.dumps(_obs()) + '\n', encoding='utf-8')
    orden = ['--historia', str(historia), '--base', str(tmp_path / 'b'), '--periodo-prueba', '2025-2029']
    assert herramienta.main(orden) == 0, capsys.readouterr().err
    base = tmp_path / 'b' / dr.BASE
    assert [len(ad.filas(base, t)) for t in ('frenaje', 'alternativas', 'observaciones')] == [1, 2, 1]
    assert ad.filas(base, 'alternativas')[0]['kv'] == [60.0]
    carpeta = sorted((tmp_path / 'b').glob('dataset_regulatorio_v0002_*'))[0]
    leido = dr.leer(carpeta)
    assert sum(len(f) for f in leido['alternativas'].values()) == 2 and sum(len(f) for f in leido['frenaje'].values()) == 1
    assert herramienta.main(orden) == 0
    assert [len(ad.filas(base, t)) for t in ('frenaje', 'alternativas', 'observaciones')] == [1, 2, 1]


def test_116_rf62_una_carpeta_sin_historia_se_dice(tmp_path):
    """116:RF-62 — sin ningún fichero de la historia hay un error, no un dataset vacío."""
    with pytest.raises(ValueError, match='sin alternativas ni observaciones'):
        hr.leer_historia(tmp_path)

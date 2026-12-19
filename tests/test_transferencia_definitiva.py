"""Traslado definitivo de una parte de un alimentador a otro en DIgSILENT (098:RF-72; Pisco, 2026-12-18)."""

from __future__ import annotations

import json

import pytest
from apoyo import cargar_herramienta
from test_transferencia_operador import _caso, _obj, _red

PLAN = {'proyecto': 'P', 'desde': 'F1', 'hacia': 'F2', 'fecha': '2026-11-29',
        'cortar': {'clase': 'ElmLne', 'nombre': 'F1_L5'},
        'unir': {'cede': 'F1_B6', 'recibe': 'F2_B6', 'tipo_de': 'F1_L5', 'km': 0.125},
        'deben_pasar': ['F1_S5', 'F1_S6'], 'deben_quedar': ['F1_S1', 'F1_S4']}


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('transferencia_definitiva_pf.py', 'transferencia_definitiva_guion', tools_en_path=True)


@pytest.fixture
def app(guion, monkeypatch):
    import sys

    from convertersmartgrid.adaptadores import carpeta_pf

    app = _red()
    informe, rc = sys.modules['casos_pf'].preparar_con(
        app, {'project': 'P', 'feeders': ['F1', 'F2'], 'caso_base_sin_verificar': {}})
    assert rc == 0, informe
    monkeypatch.setattr(carpeta_pf, 'activar_proyecto', lambda a, _n, _c: a.proyecto)
    return app


def _foto(app):
    """Por caso: variaciones activas, servicio del corte y cargas de cada alimentador."""
    out = {}
    for nombre in ('Sin proyecto', 'Con proyecto'):
        _caso(app, nombre).Activate()
        out[nombre] = (sorted(v.loc_name for v in app.variaciones_activas), int(_obj(app, 'ElmLne', 'F1_L5').outserv),
                       {f.loc_name: sorted(c.loc_name for c in f.GetObjs('ElmLod'))
                        for f in app.proyecto.GetContents('*.ElmFeeder', 1)})
    return out, {c.loc_name: getattr(c, 'p:alimentador') for c in app.proyecto.GetContents('*.ElmLod', 1)}


def test_098_rf72_pasa_las_sed_en_los_casos_de_trabajo_y_no_toca_el_caso_base(guion, app):
    """098:RF-72 — la unión en su variación, el corte abierto y la etiqueta nueva, en cada caso de trabajo."""
    informe, rc = guion.trasladar(app, PLAN)
    assert rc == 0, informe
    assert informe['sed'] == ['F1_S5', 'F1_S6']
    foto, etiquetas = _foto(app)
    for _variaciones, corte, cargas in foto.values():
        assert corte == 1
        assert cargas['F1'] == ['F1_S1', 'F1_S2', 'F1_S3', 'F1_S4']
        assert {'F1_S5', 'F1_S6'} <= set(cargas['F2']) and len(cargas['F2']) == 8
    assert {n for n, f in etiquetas.items() if f == 'F2'} == {'F1_S5', 'F1_S6'} | {f'F2_S{i}' for i in range(1, 7)}
    _caso(app, 'Caso base').Activate()
    assert int(_obj(app, 'ElmLne', 'F1_L5').outserv) == 0
    assert not any(v.loc_name.startswith('Traslado') for v in app.variaciones_activas)


def test_098_rf72_la_segunda_vez_no_hace_nada(guion, app):
    """098:RF-72 — repetir la orden no crea otra unión."""
    assert guion.trasladar(app, PLAN)[1] == 0
    lineas = len(app.proyecto.GetContents('*.ElmLne', 1))
    informe, rc = guion.trasladar(app, PLAN)
    assert rc == 0 and informe['ya_estaba']
    assert len(app.proyecto.GetContents('*.ElmLne', 1)) == lineas


@pytest.mark.parametrize('cambio, dice', [
    ({'deben_pasar': ['F1_S4']}, 'no pasan'),
    ({'deben_quedar': ['F1_S5']}, 'sin deber'),
    ({'unir': {**PLAN['unir'], 'cede': 'F1_B1'}}, 'sin alimentar'),
])
def test_098_rf72_lo_que_no_se_cumple_deja_el_proyecto_como_estaba(guion, app, cambio, dice):
    """098:RF-72 — una SED que no pasa, que pasa sin deber o que queda sin fuente: nada cambia."""
    antes = _foto(app)
    informe, rc = guion.trasladar(app, {**PLAN, **cambio})
    assert rc == 1 and dice in informe['error'], informe
    assert informe['restitucion']['fallos'] == []
    assert _foto(app) == antes


def test_098_rf72_si_un_caso_deja_de_converger_se_restituye(guion, app, monkeypatch):
    """098:RF-72 — el flujo que no converge con el traslado puesto no se guarda."""
    antes = _foto(app)
    original = app.ldf.Execute
    monkeypatch.setattr(app.ldf, 'Execute', lambda: 1 if _obj(app, 'ElmLne', 'F1_L5').outserv else original())
    informe, rc = guion.trasladar(app, PLAN)
    assert rc == 1 and 'no converge' in informe['error']
    assert _foto(app) == antes


def test_098_rf72_un_dato_que_falta_no_escribe_nada(guion, app):
    """098:RF-72 — una barra que no existe se dice antes de la primera escritura."""
    app.escrituras.clear()
    informe, rc = guion.trasladar(app, {**PLAN, 'unir': {**PLAN['unir'], 'recibe': 'NO_ESTA'}})
    assert rc == 2 and 'NO_ESTA' in informe['error']
    assert not [e for e in app.escrituras if e[1] in ('outserv', 'on_off', 'typ_id', 'p:alimentador')]


def test_098_rf72_el_registro_lo_lee_la_web(guion, tmp_path):
    """098:RF-71, 098:RF-72 — lo anotado es lo que la calibración cruza, una sola vez."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    assert guion.REGISTRO == services.TRANSFERENCIAS_DEFINITIVAS
    for _ in range(2):
        ruta = guion.registrar(tmp_path, PLAN, {'sed': ['F1_S5'], 'variacion': 'V'})
    assert len(json.loads(ruta.read_text(encoding='utf-8'))['P']) == 1
    assert services.transferencias_definitivas(SimpleNamespace(root=tmp_path), 'P') == {'F1_S5': ('F1', 'F2')}

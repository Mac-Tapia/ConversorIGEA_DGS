"""Spec 082, RF-106 a RF-109: la PINN equilibrada y la por fases, cada una en su ranura.

Auditoría del 09-12: las dos se anotaban como «pinn» y compartían ``promovido.json``; la última promovida sustituía a la
otra y la web buscaba un registro «pinn_fases» que nadie escribía. Sin GPU: los pesos no se abren (``_abrir_carpeta``
es un doble), solo se miran los punteros, el registro y la elección.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def gemelo(tmp_path, monkeypatch):
    """Un búfer del gemelo y un registro común vacíos, sin conjunto activo, y la apertura de pesos sustituida."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo
    from convertersmartgrid.adaptadores.digital_twin.buffer import BuferEpisodios

    monkeypatch.setenv('CSG_ASISTENTE_DATA', str(tmp_path / 'asistente'))
    monkeypatch.setenv('CSG_TWIN_DATA', str(tmp_path / 'gemelo'))
    monkeypatch.setattr(oraculo, '_abrir_carpeta',
                        lambda carpeta: SimpleNamespace(version=carpeta.name, cfg=SimpleNamespace(
                            arquitectura=json.loads((carpeta / 'modelo.json').read_text(encoding='utf-8'))['cfg'][
                                'arquitectura'])))
    bufer = BuferEpisodios(tmp_path / 'gemelo')
    raiz = oraculo._raiz_modelos(bufer)
    raiz.mkdir(parents=True, exist_ok=True)
    return SimpleNamespace(bufer=bufer, raiz=raiz, tmp=tmp_path)


def _version(raiz: Path, nombre: str, arquitectura: str) -> str:
    (raiz / nombre).mkdir(parents=True, exist_ok=True)
    (raiz / nombre / 'modelo.json').write_text(json.dumps({'cfg': {'arquitectura': arquitectura}}), encoding='utf-8')
    (raiz / nombre / 'miembro_0.pt').write_bytes(b'pesos ' + nombre.encode())
    return nombre


def _en_uso(g, ranura):
    from convertersmartgrid.adaptadores.digital_twin import oraculo

    m = oraculo.cargar(g.bufer, ranura=ranura)
    return m.version if m is not None else None


def test_082_rf106_promover_retirar_y_volver_en_una_ranura_no_toca_la_otra(gemelo):
    """082:RF-106 — una PINN por fases promovida después de la equilibrada ya no la sustituye; retirar o volver al
    anterior en una ranura deja la otra con su modelo."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    e1, e2 = _version(gemelo.raiz, 'e1', 'csg'), _version(gemelo.raiz, 'e2', 'csg2')
    f1 = _version(gemelo.raiz, 'f1', 'csg3f')
    orc.promover(gemelo.bufer, e1, 'equilibrada')
    orc.promover(gemelo.bufer, f1, 'por fases')
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e1', 'f1')
    assert json.loads((gemelo.raiz / 'promovido.json').read_text(encoding='utf-8'))['version'] == 'e1'
    orc.promover(gemelo.bufer, e2, 'otra equilibrada')
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e2', 'f1')
    assert orc.volver_al_anterior(gemelo.bufer) == 'e1'
    assert orc.retirar_a_fisica(gemelo.bufer, 'prueba', ranura='pinn_fases') == 'f1'
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e1', None)
    with pytest.raises(ValueError, match='ranura'):
        orc.promover(gemelo.bufer, f1, 'en la otra ranura', ranura='pinn')


def test_082_rf106_la_decision_de_cada_familia_va_a_su_registro(gemelo):
    """082:RF-106 — el candidato por fases se anota en «pinn_fases» y pasa a su puntero; el equilibrado, en «pinn»."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
    from convertersmartgrid.aplicacion.model_registry import RegistroModelo

    reg = RegistroModelo(gemelo.tmp / 'asistente' / 'model_registry')
    for nombre, arq, ranura in (('e1', 'csg', 'pinn'), ('f1', 'csg3f', 'pinn_fases')):
        carpeta = gemelo.raiz / _version(gemelo.raiz, nombre, arq)
        r = orc._decidir_promocion(gemelo.bufer, carpeta, {'cfg': {'arquitectura': arq}}, [], 'mae 0,003',
                                   reabrir=lambda _c: {'ok': True}, registro=reg)
        assert r['promovido'] and r['candidate_id']
        assert reg.detalle(ranura, r['candidate_id'])['decision']['status'] == 'PROMOVIDO'
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e1', 'f1')
    assert sorted(p.name for p in reg.raiz.iterdir()) == ['pinn', 'pinn_fases']


def test_082_rf107_la_pinn_por_fases_del_puntero_comun_pasa_a_su_ranura(gemelo):
    """082:RF-107 — antes del 09-12 una PINN por fases promovida quedaba en ``promovido.json`` y pisaba a la equilibrada:
    se lee como la de su ranura, la equilibrada vuelve a ser la anterior de la cadena, y la primera promoción lo
    escribe así sin perder ninguna."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    for nombre, arq in (('e0', 'csg'), ('e1', 'csg'), ('f1', 'csg3f'), ('e2', 'csg')):
        _version(gemelo.raiz, nombre, arq)
    filas = [{'version': 'e0', 'anterior': None, 'motivo': 'a', 'fecha': '2026-11-01T10:00:00'},
             {'version': 'e1', 'anterior': 'e0', 'motivo': 'b', 'fecha': '2026-11-02T10:00:00'},
             {'version': 'f1', 'anterior': 'e1', 'motivo': 'c', 'fecha': '2026-12-07T10:00:00'}]
    (gemelo.raiz / 'historial.jsonl').write_text(''.join(json.dumps(f) + '\n' for f in filas), encoding='utf-8')
    (gemelo.raiz / 'promovido.json').write_text(json.dumps(filas[-1]), encoding='utf-8')
    assert orc.fila_en_uso(gemelo.raiz, 'pinn')['version'] == 'e1'
    assert orc.fila_en_uso(gemelo.raiz, 'pinn_fases')['version'] == 'f1'
    assert not (gemelo.raiz / 'promovido_fases.json').exists(), 'leer no escribe'
    orc.promover(gemelo.bufer, 'e2', 'equilibrada nueva')
    assert json.loads((gemelo.raiz / 'promovido_fases.json').read_text(encoding='utf-8'))['version'] == 'f1'
    comun = json.loads((gemelo.raiz / 'promovido.json').read_text(encoding='utf-8'))
    assert (comun['version'], comun['anterior']) == ('e2', 'e1')
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e2', 'f1')


def test_082_rf107_lo_de_hoy_equilibrado_sigue_igual_y_sin_equilibrada_la_ranura_queda_vacia(gemelo):
    """082:RF-107 — un puntero común equilibrado (el estado del 09-12) sigue en uso tal cual y la ranura por fases está
    vacía; con solo una PINN por fases en la cadena, la equilibrada no tiene modelo y retirarla no borra la por fases."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    _version(gemelo.raiz, 'e1', 'csg')
    (gemelo.raiz / 'promovido.json').write_text(json.dumps({'version': 'e1', 'anterior': None}), encoding='utf-8')
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == ('e1', None)
    _version(gemelo.raiz, 'f1', 'csg3f')
    (gemelo.raiz / 'promovido.json').write_text(json.dumps({'version': 'f1', 'anterior': None}), encoding='utf-8')
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == (None, 'f1')
    assert orc.retirar_a_fisica(gemelo.bufer, 'prueba') is None
    assert (_en_uso(gemelo, 'pinn'), _en_uso(gemelo, 'pinn_fases')) == (None, 'f1')


def _grafo(letras: str | None) -> dict:
    nodos = {'S': {'kv': 22.9, 'fuente': True}, 'A': {'kv': 22.9, 'p_mw': 0.1, 'q_mvar': 0.0}}
    if letras is not None:
        nodos['S']['letras'] = 'ABC'
        nodos['A']['letras'] = letras
    return {'nodos': nodos, 'ramas': [{'id': 'L1', 'desde': 'S', 'hasta': 'A', 'r_ohm': 0.5, 'x_ohm': 0.5}]}


def test_082_rf108_cada_red_con_la_pinn_de_su_ranura(gemelo):
    """082:RF-108 — una red con una barra de una fase pide la PINN por fases; una trifásica, la equilibrada; si la
    ranura que toca está vacía, la otra; sin ninguna, nada."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc

    assert orc.cargar_para(gemelo.bufer, _grafo('A')) is None
    orc.promover(gemelo.bufer, _version(gemelo.raiz, 'e1', 'csg'), 'equilibrada')
    assert orc.cargar_para(gemelo.bufer, _grafo('A')).version == 'e1'
    orc.promover(gemelo.bufer, _version(gemelo.raiz, 'f1', 'csg3f'), 'por fases')
    assert orc.cargar_para(gemelo.bufer, _grafo('A')).version == 'f1'
    assert orc.cargar_para(gemelo.bufer, _grafo('ABC')).version == 'e1'
    assert orc.cargar_para(gemelo.bufer, _grafo(None)).version == 'e1'
    orc.retirar_a_fisica(gemelo.bufer, 'prueba')
    assert orc.cargar_para(gemelo.bufer, _grafo(None)).version == 'f1'


def test_082_rf109_los_criterios_encuentran_cada_pinn_en_uso_sin_contar_la_otra(gemelo):
    """082:RF-109 — el criterio de «pinn_fases» encuentra su modelo en uso y su fecha; el de «pinn_gemelo» no cuenta
    la PINN por fases (ni su puntero ni la carpeta «pinn_fases» del registro, que empieza por «pinn_»)."""
    from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
    from convertersmartgrid.presentacion.web import services

    assert services._en_uso_de_familia('pinn_fases') == (False, None)
    _version(gemelo.raiz, 'f1', 'csg3f')
    (gemelo.raiz / 'promovido.json').write_text(json.dumps({'version': 'f1', 'fecha': '2026-12-07T10:00:00-05:00'}),
                                                encoding='utf-8')
    esperada = datetime.fromisoformat('2026-12-07T10:00:00-05:00').astimezone().isoformat(timespec='seconds')
    assert services._en_uso_de_familia('pinn_fases') == (True, esperada)
    assert services._en_uso_de_familia('pinn_gemelo') == (False, None)
    activo = gemelo.tmp / 'asistente' / 'model_registry' / 'pinn_fases' / 'active.json'
    activo.parent.mkdir(parents=True)
    activo.write_text(json.dumps({'candidate_id': 'c', 'fecha': '2026-12-08T10:00:00-05:00'}), encoding='utf-8')
    assert services._en_uso_de_familia('pinn_gemelo') == (False, None)
    orc.promover(gemelo.bufer, _version(gemelo.raiz, 'e1', 'csg'), 'equilibrada')
    assert services._en_uso_de_familia('pinn_gemelo')[0] is True
    assert services._en_uso_de_familia('pinn_fases')[0] is True

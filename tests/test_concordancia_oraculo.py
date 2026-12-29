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


def test_082_rf137_mide_sin_aplicar_hasta_el_objetivo(tmp_path, monkeypatch):
    """082:RF-137 — mide en DIgSILENT las variantes del oráculo vigente, primero las buenas, sin aplicar nada, guarda
    cada tanda y para al llegar al objetivo; el alimentador sin cargas nuevas no se mide."""
    from types import SimpleNamespace as N

    from convertersmartgrid.adaptadores.optimizacion_oraculo import VERSION_ORACULO
    from convertersmartgrid.presentacion.web import services

    ruta = tmp_path / 'variantes_medidas.jsonl'
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas',
                        lambda _ws, _p: [{'variacion': 'C1', 'alimentador': 'F1', 'kw': 500.0}])
    monkeypatch.setattr(services, 'TANDA_CONCORDANCIA', 2)                                # 082:RF-141
    monkeypatch.setattr(services, '_memo_de_medidas', lambda _ws: {})
    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *_a, **_k: {})
    variantes = [N(nombre=f'v{i}', escalones=('seccion',)) for i in range(7)]
    # v2 dudosa y v4 igual a v3 (mismos rasgos con otro nombre): ninguna de las dos se mide.
    tabla = [{'nombre': v.nombre, 'cumple': i < 2, 'costo_anual': 10.0 + (3 if i == 4 else i), 'dudosa': i == 2}
             for i, v in enumerate(variantes)]
    comparados = []
    monkeypatch.setattr(services, '_seleccion_por_oraculo', lambda *_a, **k: comparados.append(k.get('comparar')) or {
        'tanda': 2, 'alimentadores': {'F1': {'orden': list(variantes), 'tabla': tabla}}})
    llamadas = []

    # Con sus obras ya cumple (CA105): se miden con ellas apartadas, como en «Cargas nuevas», y sin conservar por huella.
    monkeypatch.setattr(services, '_obras_a_comparar', lambda _ws, _ctx, _p, fs: {
        f: {'variaciones': ['Obra_F1'], 'huella': 'h', 'operacion': []} for f in fs if f == 'F1'})
    apartadas = []

    def escalera(_ws, _ctx, _p, feeders, **k):
        apartadas.append((k.get('apartar_obras'), (k.get('conservar') or {}).get(feeders[0], {}).get('huella', 'falta')))
        assert k.get('solo_medir') is True                  # mide aunque con sus obras ya cumpla (CA105)
        llamadas.append((list(feeders), k['aplicar'], [v.nombre for v in k['variantes_de'][feeders[0]]]))
        return {'alimentadores': [{'alimentador': feeders[0]}]}

    monkeypatch.setattr(services, 'obras_escalera', escalera)
    vistos = iter(range(1000))

    def medidas(_p, f, _fila, tanda, _e, _kw, _c, sin_juicio=None):
        return [{'sistema': 'S', 'grupo': f, 'cumple': True, 'version_oraculo': VERSION_ORACULO,
                 'rasgos': {'oraculo_cumple': 1.0, 'v_min': 0.9 + next(vistos) / 1e5}} for _v in tanda]

    monkeypatch.setattr(services, '_variantes_medidas', medidas)
    log = []
    ctx = N(log=log.append, check_cancel=lambda: None)
    rejuicios = []
    monkeypatch.setattr(services, 'rejuzgar_lo_medido', lambda *_a: rejuicios.append(len(llamadas)))   # 082:RF-147
    r = services.medir_concordancia(None, ctx, 'P', ['F1', 'F2'], objetivo=5)
    assert rejuicios == [0], 'lo ya medido se rejuzga antes de pedir nada a DIgSILENT'
    assert all(not aplicar for _f, aplicar, _n in llamadas), 'nunca aplica obras'
    assert [n for _f, _a, n in llamadas] == [['v0', 'v1'], ['v3', 'v5'], ['v6']]         # las buenas primero, por tandas
    assert r['ahora'] == 5 and r['medidas'] == 5 and ruta.is_file()
    assert r['por_alimentador'] == {'F1': '5 variantes medidas'}                         # F2 ni se mira: ya llegó
    assert any('1 dudosas' in m and '1 iguales' in m for m in log)
    assert apartadas == [({'F1': ['Obra_F1']}, None)] * 3
    assert comparados == [{'F1': {'variaciones': ['Obra_F1'], 'huella': 'h', 'operacion': []}}]   # el oráculo, sin ellas
    r2 = services.medir_concordancia(None, ctx, 'P', ['F1'], objetivo=5)
    assert r2['medidas'] == 0 and len(llamadas) == 3                                     # ya está: no se mide nada


def test_082_rf137_la_ruta_y_la_orden(tmp_path, monkeypatch):
    """082:RF-137 — la web rechaza un objetivo fuera de rango y ``sistema_web.py --medir-concordancia`` pide el proyecto
    y da el resultado del trabajo."""
    from apoyo import cargar_herramienta
    from fastapi.testclient import TestClient
    from types import SimpleNamespace as N

    from convertersmartgrid.presentacion.web.app import create_app
    from convertersmartgrid.presentacion.web import services

    monkeypatch.setattr(services, 'medir_concordancia', lambda *_a, **_k: {'ahora': 1})
    with TestClient(create_app(tmp_path / 'web')) as client:
        wid = client.post('/api/workspaces').json()['id']
        ruta = f'/api/workspaces/{wid}/pf/obras/concordancia'
        assert client.post(ruta, json={'project': 'P', 'feeders': ['F1'], 'objetivo': 0}).status_code == 422
        assert client.post(ruta, json={'project': 'P', 'feeders': [], 'objetivo': 5}).status_code == 422
        assert client.post(ruta, json={'project': 'P', 'feeders': ['F1'], 'objetivo': 5}).status_code == 202
    sw = cargar_herramienta('sistema_web.py', 'sistema_web_rf137', tools_en_path=True)
    assert sw.medir_concordancia(None, N(proyecto=None, medir_concordancia=5)) == 2
    pedidos = []
    web = N(get=lambda *_a, **_k: {'sistema': {'alimentadores': ['F1', 'F2']}},
            post=lambda ruta, json: pedidos.append((ruta, json)) or {'id': 'j'},
            esperar=lambda t, **_k: {'id': 'j', 'status': 'done',
                                     'result': {'version': 'v', 'antes': 0, 'ahora': 5, 'medidas': 5}})
    assert sw.medir_concordancia(web, N(proyecto='P', medir_concordancia=5)) == 0
    assert pedidos == [('/pf/obras/concordancia', {'project': 'P', 'feeders': ['F1', 'F2'], 'objetivo': 5})]
def test_082_rf137_obras_pf_no_se_salta_la_medida_al_medir_la_concordancia():
    """082:RF-137 — con ``solo_medir`` el guion mide las variantes aunque «Con proyecto» ya cumpla con sus obras apartadas
    (Chincha, 2026-12-16: CA105 con su migración daba «ya cumple» en cada tanda y no dejaba ninguna fila)."""
    from pathlib import Path

    fuente = (Path(__file__).resolve().parents[1] / 'tools' / 'obras_pf.py').read_text(encoding='utf-8')
    assert "if propias and not plan.get('aplicando_elegida') and not plan.get('solo_medir'):" in fuente


def test_082_rf141_al_medir_no_se_para_ni_se_deja_de_sortear():
    """082:RF-141 — con ``solo_medir`` la escalera de DIgSILENT no para por tener bastantes alternativas y sortea todas las
    que cumplen la máxima: la que se quedaba sin sortear no dejaba fila (Chincha, CA105, 2026-12-17)."""
    from pathlib import Path

    from convertersmartgrid.presentacion.web import services

    codigo = (Path(__file__).resolve().parents[1] / 'tools' / 'obras_pf.py').read_text(encoding='utf-8')
    basta = codigo[codigo.index('def ya_basta(resto)'):]
    assert basta.index("if plan.get('solo_medir'):") < basta.index("n = int(plan['alternativas'])")
    assert "primera_que_cumple is not None and not plan.get('solo_medir')" in codigo
    fase2 = codigo[codigo.index("a_sortear = int(plan.get('alternativas') or 1)"):]
    assert fase2.index('a_sortear = max(len(candidatas), 1)') < fase2.index('if pasan >= a_sortear')
    assert services.TANDA_CONCORDANCIA > 3


def test_082_rf139_medir_no_deja_alternativas_elegidas():
    """082:RF-139 — con ``solo_medir`` no se guardan alternativas del alimentador ni se vuelve a medir su obra aplicada."""
    import inspect

    from convertersmartgrid.presentacion.web import services

    fuente = inspect.getsource(services.obras_escalera)
    assert 'elif por_alternativas and not solo_medir:' in fuente
    assert 'if vieja and not (solo and f in solo) and not solo_medir:' in fuente

"""Spec 082, T17: la arquitectura ``csg2`` de la PINN del gemelo, con los rasgos eléctricos del grafo y de las fichas.

Investigación del 2026-12-06 (P3): la red solo veía log |z|, el ángulo de z y log de la corriente nominal de cada rama;
las relaciones de toma, el shunt y las fases viajaban en la muestra y solo entraban en la pérdida. Todo en la CPU, con
una red sintética que trae una SED con su tipo, otra que solo tiene su corriente nominal, otra de potencia fuera de las
de la tabla, otra sin ningún dato y un transformador de MT a MT que no es una SED.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import random
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

pp = pytest.importorskip('pandapower')         # antes que PyTorch (ver test_pinn_fisica_y_fronteras)
torch = pytest.importorskip('torch')

import fake_pf
from apoyo import cargar_herramienta, contexto_nativo, contrato_fisico

from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.dominio import catalogo_pf, perfil_empresa

try:
    from convertersmartgrid.adaptadores.digital_twin import rasgos
except ImportError:              # antes de la T17: cada prueba lo dice en la aserción de ``_api``
    rasgos = None

CPU = torch.device('cpu')
FIXTURE = Path(__file__).parent / 'fixtures' / 'digital_twin' / 'pinn_csg_anterior.json'
RAIZ3 = math.sqrt(3)


def _api() -> None:
    """Lo que añade la T17; con el código anterior la prueba cae aquí y dice qué falta."""
    faltan = [] if rasgos is not None else ['el módulo digital_twin/rasgos.py']
    faltan += [c for c in ('fichas_sed',) if c not in orc.Entrenamiento.__dataclass_fields__]
    faltan += ['_tensores(arquitectura=, fichas=)'] if 'fichas' not in orc._tensores.__code__.co_varnames else []
    assert not faltan, f'082 T17: falta {", ".join(faltan)}'


def _trafo(i, a, b, kva, u_alta=10.0, u_baja=0.4, **extra) -> dict:
    """Un transformador con la corriente nominal de su potencia en su lado de alta, como lo escribe el productor."""
    return {'id': i, 'clase': 'ElmTr2', 'desde': a, 'hasta': b, 'cerrada': True, 'r_ohm': 12.0, 'x_ohm': 35.0,
            'inom_ka': kva / 1000 / (RAIZ3 * u_alta), 'u_desde_kv': u_alta, 'u_hasta_kv': u_baja, 'unidades': 1,
            **extra}


def _grafo() -> dict:
    n = lambda kv, p=0.0, q=0.0, **e: {'kv': kv, 'p_mw': p, 'q_mvar': q, 'fuente': False, **e}
    nodos = {'S': {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
             'A': n(10.0, 0.2, 0.05), 'C': n(10.0, 0.1, 0.03, banco_q_mvar=0.05, banco_p_mw=0.0002),
             'D': n(10.0, 0.05, 0.01), 'E': n(22.9, 0.1, 0.02),
             'B1': n(0.4, 0.05, 0.01), 'B2': n(0.4, 0.03, 0.01), 'B3': n(0.23, 0.02, 0.005), 'B4': n(0.4, 0.01, 0.002)}
    nodos['C']['q_mvar'] -= 0.05                         # la neta, como la deja el productor
    ramas = [
        {'id': 'L1', 'clase': 'ElmLne', 'desde': 'S', 'hasta': 'A', 'cerrada': True, 'r_ohm': 0.5, 'x_ohm': 0.4,
         'inom_ka': 0.2, 'fases': 3, 'y_desde_s': [0.0, 1e-5], 'y_hasta_s': [0.0, 1e-5]},
        {'id': 'L2', 'clase': 'ElmLne', 'desde': 'A', 'hasta': 'C', 'cerrada': True, 'r_ohm': 0.6, 'x_ohm': 0.3,
         'inom_ka': 0.1, 'fases': 1},
        {'id': 'L3', 'clase': 'ElmLne', 'desde': 'C', 'hasta': 'D', 'cerrada': True, 'r_ohm': 0.4, 'x_ohm': 0.3,
         'inom_ka': 0.1},
        _trafo('T1', 'A', 'B1', 100, fases=3, toma={'posicion': 1, 'neutra': 0, 'paso_pct': 2.5, 'lado': 0},
               tipo={'strn': 0.1, 'uktr': 4.0, 'pcutr': 1.6, 'pfe': 0.3, 'curmg': 2.0, 'dutap': 2.5, 'ntpmn': -2,
                     'ntpmx': 2}),
        _trafo('T2', 'C', 'B2', 50),
        _trafo('T3', 'D', 'B3', 30, u_baja=0.23),
        {'id': 'T4', 'clase': 'ElmTr2', 'desde': 'D', 'hasta': 'B4', 'cerrada': True, 'r_ohm': 20.0, 'x_ohm': 40.0,
         'inom_ka': 0.0},
        _trafo('T5', 'S', 'E', 2000, u_baja=22.9),
    ]
    return {'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


def _tabla(fichas: dict, kv_min=0, kv_max=17.5, norma='perfil de prueba') -> dict:
    return {'norma': norma, 'codigo': 'X', 'kv_min': kv_min, 'kv_max': kv_max,
            'fichas': {str(k): list(v) for k, v in fichas.items()}}


def _fichas(perfil: dict | None = None) -> dict:
    """Las del conversor (la NTP 370.400 del repositorio) y, si se dan, las de un perfil."""
    conversor = perfil_empresa.transformadores_sed(
        {'calibracion': {'transformadores_sed': perfil_empresa.seccion_transformadores_sed({})}})['tablas']
    return {'perfil': [_tabla(perfil)] if perfil else [],
            'conversor': [_tabla(t['fichas'], t['kv_min'], t['kv_max'], t['norma']) for t in conversor]}


def _columnas(m: orc.Muestra, fichas: dict | None):
    x, _ar, e = orc._tensores(m, CPU, arquitectura='csg2', fichas=fichas)
    x, e = x.double().numpy(), e.double().numpy()
    nodo = {n: x[i] for i, n in enumerate(m.ids)}
    col_n = {k: i for i, k in enumerate(rasgos.RASGOS_NODO_CSG2)}
    col_e = {k: i for i, k in enumerate(rasgos.RASGOS_RAMA_CSG2)}
    return x, e, nodo, col_n, col_e


def _arista(m: orc.Muestra, rama: str, desde: str) -> int:
    k = next(k for k in range(len(m.ramas)) if m.ramas[k] == rama and m.ids[m.aristas[0, k]] == desde)
    return k


def test_082_rf39_rf40_dimensiones_y_parametros_de_csg2():
    """082:RF-39, 082:RF-40 — 17 rasgos por nodo y 11 por rama, y ``_parametros`` cuenta lo mismo que PyTorch."""
    _api()
    m = orc.muestra(_grafo())
    x, ar, e = orc._tensores(m, CPU, arquitectura='csg2', fichas=_fichas())
    assert x.shape == (len(m.ids), len(rasgos.RASGOS_NODO_CSG2)) == (len(m.ids), 17)
    assert e.shape == (ar.shape[1], len(rasgos.RASGOS_RAMA_CSG2)) == (ar.shape[1], 11)
    assert torch.isfinite(x).all() and torch.isfinite(e).all()
    for arquitectura in ('csg', 'csg2'):
        cfg = orc.Entrenamiento(ocultas=16, pasos=3, arquitectura=arquitectura)
        red = orc._red(cfg.ocultas, cfg.pasos, cfg.arquitectura)
        assert orc._parametros(cfg) == sum(p.numel() for p in red.parameters()), arquitectura
    torch.manual_seed(0)
    red = orc._red(8, 2, 'csg2')
    with torch.no_grad():
        v, _th = red(x, ar, e)
    assert torch.equal(v[~torch.tensor(m.fuente)], x[~torch.tensor(m.fuente), 5]), 'csg2 también parte de la física'


def test_082_rf39_rasgos_de_las_ramas():
    """082:RF-39 — relaciones de toma de cada extremo, susceptancia a tierra en p.u., fases y carga de la base."""
    _api()
    m = orc.muestra(_grafo())
    _x, e, _nodo, _cn, c = _columnas(m, _fichas())
    assert np.allclose(e[:, c['ru']], m.ru) and np.allclose(e[:, c['rw']], m.rw)
    k1 = _arista(m, 'T1', 'A')
    assert e[k1, c['ru']] == pytest.approx(1.025), 'la toma de T1 entra como rasgo'
    for desde in ('S', 'A'):
        k = _arista(m, 'L1', desde)
        assert e[k, c['b_pu']] == pytest.approx(2e-5 * 10.0 ** 2 / orc.S_BASE) and e[k, c['sin_dato_b']] == 0
        assert e[k, c['fases_rel']] == 1.0 and e[k, c['sin_dato_fases']] == 0
    k2 = _arista(m, 'L2', 'A')
    assert e[k2, c['fases_rel']] == pytest.approx(1 / 3) and e[k2, c['sin_dato_b']] == 1 and e[k2, c['b_pu']] == 0
    k3 = _arista(m, 'L3', 'C')
    assert e[k3, c['sin_dato_fases']] == 1 and e[k3, c['fases_rel']] == 0
    base = m.base
    vc = base[:, 0] * np.exp(1j * base[:, 1])
    for k in range(len(m.ramas)):
        a, b = m.aristas[:, k]
        if m.inom[k] > 0:
            esperado = abs((vc[a] / m.ru[k] - vc[b] / m.rw[k]) / m.z[k]) / m.ru[k] / m.inom[k]
            assert e[k, c['carga_base']] == pytest.approx(esperado, rel=1e-5) and e[k, c['sin_dato_inom']] == 0
        else:
            assert e[k, c['carga_base']] == 0 and e[k, c['sin_dato_inom']] == 1, m.ramas[k]


def _dijkstra(m: orc.Muestra) -> dict[str, float]:
    distancia = {m.ids[i]: 0.0 for i in np.flatnonzero(m.fuente)}
    cola = [(0.0, n) for n in distancia]
    vecinos: dict[str, list] = {}
    for k in range(m.aristas.shape[1]):
        vecinos.setdefault(m.ids[m.aristas[0, k]], []).append((m.ids[m.aristas[1, k]], abs(m.z[k])))
    while cola:
        d, n = heapq.heappop(cola)
        if d > distancia[n]:
            continue
        for w, z in vecinos.get(n, []):
            if d + z < distancia.get(w, math.inf):
                distancia[w] = d + z
                heapq.heappush(cola, (d + z, w))
    return distancia


def test_082_rf40_rasgos_de_los_nodos():
    """082:RF-40 — shunt activo y reactivo, distancia eléctrica a la fuente (|z| por el camino más corto) y residuo de
    la base física; solo son SED las barras de baja tensión de un transformador."""
    _api()
    m = orc.muestra(_grafo())
    _x, _e, nodo, c, _ce = _columnas(m, _fichas())
    assert nodo['C'][c['shunt_q_pu']] == pytest.approx(-0.05 / orc.S_BASE)
    assert nodo['C'][c['shunt_p_pu']] == pytest.approx(0.0002 / orc.S_BASE)
    for n, d in _dijkstra(m).items():
        assert nodo[n][c['distancia_fuente']] == pytest.approx(math.log1p(d), rel=1e-6), n
    r = orc.residuo(m, m.base[:, 0], m.base[:, 1])
    for i, n in enumerate(m.ids):
        assert nodo[n][c['log10_residuo_base']] == pytest.approx(math.log10(r[i] + 1e-9), abs=1e-5)
    assert {n for n in m.ids if nodo[n][c['es_sed']] == 1} == {'B1', 'B2', 'B3', 'B4'}, 'E es MT: no es una SED'
    assert all(nodo[n][c['log10_kva_sed']] == 0 for n in ('S', 'A', 'C', 'D', 'E'))


def test_082_rf41_la_sed_del_grafo_antes_que_la_ficha_y_el_perfil_antes_que_la_ntp():
    """082:RF-41 — B1 trae su tipo (strn, pfe, pcutr) y manda sobre cualquier ficha; B2 (50 kVA, sin tipo) toma la ficha
    del perfil y, sin ella, la de la NTP 370.400; B3 (30 kVA) no está en la tabla y sale de interpolar en log-log entre
    25 y 37,5 kVA; su potencia, de la corriente nominal y la tensión de alta de la rama."""
    _api()
    m = orc.muestra(_grafo())
    perfil = {50: (200.0, 1000.0, 3.0, 4.0)}
    _x, _e, con_perfil, c, _ce = _columnas(m, _fichas(perfil))
    _x, _e, solo_ntp, _c, _ce = _columnas(m, _fichas())
    for nodo in (con_perfil, solo_ntp):
        assert nodo['B1'][c['log10_kva_sed']] == pytest.approx(2.0)
        assert nodo['B1'][c['p0_relativa']] == pytest.approx(0.3 / 100) and nodo['B1'][c['pcc_relativa']] == pytest.approx(1.6 / 100)
        assert nodo['B2'][c['log10_kva_sed']] == pytest.approx(math.log10(50))
    assert con_perfil['B2'][c['p0_relativa']] == pytest.approx(200 / 50e3)
    assert con_perfil['B2'][c['pcc_relativa']] == pytest.approx(1000 / 50e3)
    ntp = {float(k): v for k, v in _fichas()['conversor'][0]['fichas'].items()}
    assert solo_ntp['B2'][c['p0_relativa']] == pytest.approx(ntp[50][0] / 50e3)
    assert solo_ntp['B2'][c['pcc_relativa']] == pytest.approx(ntp[50][1] / 50e3)
    t = math.log(30 / 25) / math.log(37.5 / 25)
    po = math.exp(math.log(ntp[25][0]) + t * (math.log(ntp[37.5][0]) - math.log(ntp[25][0])))
    assert solo_ntp['B3'][c['log10_kva_sed']] == pytest.approx(math.log10(30))
    assert solo_ntp['B3'][c['p0_relativa']] == pytest.approx(po / 30e3, rel=1e-5)
    assert con_perfil['B3'][c['p0_relativa']] == pytest.approx(po / 30e3, rel=1e-5), 'el perfil sin 30 kVA: la NTP'
    assert all(nodo[n][c['sin_dato_perdidas']] == 0 for nodo in (con_perfil, solo_ntp) for n in ('B1', 'B2', 'B3'))


def test_082_rf41_las_fichas_del_perfil_mandan_y_la_ntp_es_el_respaldo(monkeypatch):
    """082:RF-41 — ``fichas_del_perfil`` trae las del perfil de la empresa y, aparte, las de la NTP del conversor."""
    _api()
    propia = {'umbral_carga_pct': 80, 'tablas': [{'norma': 'propia', 'codigo': 'P', 'kv_min': 0, 'kv_max': 36,
                                                  'fichas': {'50': [200, 1000, 3, 4]}}]}
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *_a, **_k: {'calibracion': {'transformadores_sed': propia}})
    fichas = rasgos.fichas_del_perfil()
    assert [t['norma'] for t in fichas['perfil']] == ['propia']
    assert fichas['conversor'] and all('NTP 370.400' in t['norma'] for t in fichas['conversor'])
    assert json.loads(json.dumps(fichas)) == fichas, 'viajan en el modelo.json y en el cfg.json de Colab'
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *_a, **_k: {})
    assert rasgos.fichas_del_perfil()['perfil'] == []
    assert rasgos.ficha_sed(50, 10.0, fichas) == (200, 1000)
    assert rasgos.ficha_sed(50, 50.0, fichas) is None, 'ninguna tabla cubre 50 kV de alta'
    assert rasgos.ficha_sed(5000, 10.0, fichas) is None, 'fuera de la tabla no se extrapola'


def test_082_rf42_sin_dato_no_se_inventa():
    """082:RF-42 — B4 no trae potencia ni tensiones de su transformador: queda «sin dato», a cero, nunca un valor
    supuesto; sin fichas, B2 tampoco tiene pérdidas, y B1 conserva las de su tipo."""
    _api()
    m = orc.muestra(_grafo())
    _x, _e, nodo, c, _ce = _columnas(m, _fichas())
    assert nodo['B4'][c['es_sed']] == 1 and nodo['B4'][c['sin_dato_kva']] == 1
    assert nodo['B4'][c['sin_dato_perdidas']] == 1
    assert (nodo['B4'][c['log10_kva_sed']], nodo['B4'][c['p0_relativa']], nodo['B4'][c['pcc_relativa']]) == (0, 0, 0)
    _x, _e, sin_fichas, _c, _ce = _columnas(m, None)
    assert sin_fichas['B2'][c['sin_dato_perdidas']] == 1 and sin_fichas['B2'][c['p0_relativa']] == 0
    assert sin_fichas['B2'][c['sin_dato_kva']] == 0, 'la potencia sale del grafo'
    assert sin_fichas['B1'][c['sin_dato_perdidas']] == 0 and sin_fichas['B1'][c['p0_relativa']] == pytest.approx(0.003)


def test_082_rf43_el_productor_deja_los_atributos_del_tipo_que_nombra_el_catalogo():
    """082:RF-43 — cada transformador y cada línea del grafo leído con ``fake_pf`` llevan en ``tipo`` los atributos de
    su tipo que el catálogo de DIgSILENT de la 115 conoce, con su unidad; los que el tipo no tiene no se escriben."""
    _api()
    guion = cargar_herramienta('digital_twin_snapshot_pf.py', 'digital_twin_snapshot_guion', tools_en_path=True)
    for clase, atributos in (('TypTr2', guion.ATRIBUTOS_TIPO_TR2), ('TypLne', guion.ATRIBUTOS_TIPO_LNE)):
        catalogo = catalogo_pf.clase(clase)['atributos']
        for a in atributos:
            assert a in catalogo, f'{clase}.{a} no está en el catálogo'
    for rasgo, (clase, atributo) in rasgos.ORIGEN_EN_CATALOGO.items():
        assert atributo in catalogo_pf.clase(clase)['atributos'], rasgo
    feeders = ('F1', 'F2')
    app = fake_pf.proyecto(alimentadores=feeders, cargas_por_alim=3, bt=True, flujo=True)
    app.carpetas['study'].CreateObject('IntCase', 'Con proyecto')
    plan = {'project': 'P', 'feeders': list(feeders), 'case': 'con_proyecto',
            'native_action_context': contexto_nativo('P', list(feeders), 'obras_ejecutar')}
    lectura, rc = guion.ejecutar(app, plan)
    assert rc == 0, lectura
    ramas = lectura['topologia']['grafo']['ramas']
    trafos = [r for r in ramas if r['clase'] == 'ElmTr2']
    lineas = [r for r in ramas if r['clase'] == 'ElmLne']
    assert trafos and lineas
    for r in trafos:
        assert set(r['tipo']) <= set(guion.ATRIBUTOS_TIPO_TR2) and {'strn', 'uktr', 'pcutr'} <= set(r['tipo']), r['tipo']
        assert all(v is not None for v in r['tipo'].values())
    for r in lineas:
        assert set(r['tipo']) <= set(guion.ATRIBUTOS_TIPO_LNE) and {'rline', 'xline'} <= set(r['tipo']), r['tipo']
    m = orc.muestra(lectura['topologia']['grafo'], lectura['flujo']['tensiones']['valores'])
    assert m.seds, 'las SED del fake salen de sus transformadores'


def _oraculo_csg2(m: orc.Muestra, fichas: dict) -> orc.OraculoPINN:
    torch.manual_seed(4)
    cfg = orc.Entrenamiento(ocultas=8, pasos=2, arquitectura='csg2', fichas_sed=fichas)
    red = orc._red(cfg.ocultas, cfg.pasos, cfg.arquitectura)
    with torch.no_grad():
        red.salida[-1].weight.normal_(0.0, 0.01)
    dominio = {'x_min': m.x.min(axis=0).tolist(), 'x_max': m.x.max(axis=0).tolist(), 'nodos': [len(m.ids)] * 2,
               'redes': [orc.red_de(m)], 'version_grafo': m.version}
    return orc.OraculoPINN([red.state_dict()], cfg, dominio)


def test_082_rf44_las_fichas_viajan_con_el_modelo_y_predice_igual_al_reabrirlo(tmp_path, monkeypatch):
    """082:RF-44 — un modelo ``csg2`` guarda sus fichas; reabierto (sin el perfil que las dio) predice lo mismo."""
    _api()
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: CPU)
    grafo = _grafo()
    m = orc.muestra(grafo)
    fichas = _fichas({50: (200.0, 1000.0, 3.0, 4.0)})
    oraculo = _oraculo_csg2(m, fichas)
    antes = oraculo.predecir(grafo)
    assert not antes['fuera_de_dominio'], antes['motivos']
    carpeta = orc.guardar(oraculo, SimpleNamespace(raiz=tmp_path), {})
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *_a, **_k: pytest.fail('al predecir no se lee el perfil'))
    reabierto = orc._abrir_carpeta(carpeta)
    assert reabierto.cfg.arquitectura == 'csg2' and reabierto.cfg.fichas_sed == fichas
    despues = reabierto.predecir(grafo)
    assert np.allclose(antes['v'], despues['v'], atol=1e-7) and np.allclose(antes['theta'], despues['theta'], atol=1e-7)


def test_082_rf44_la_configuracion_completa_las_fichas_de_csg2(monkeypatch):
    """082:RF-44 — al configurar un ajuste ``csg2`` sin fichas se toman las del perfil (y la NTP); ``csg`` no las pide."""
    _api()
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda *_a, **_k: {})
    m = orc.muestra(_grafo())
    cfg = orc.completar_configuracion(orc.Entrenamiento(arquitectura='csg2'), [m])
    assert cfg.fichas_sed == rasgos.fichas_del_perfil() and cfg.fichas_sed['conversor']
    assert orc.completar_configuracion(orc.Entrenamiento(), [m]).fichas_sed is None


def test_082_rf45_la_muestra_y_su_grafo_rehecho_dan_los_mismos_rasgos():
    """082:RF-45 — la puerta evalúa con el grafo que se rehace de cada muestra: tiene que ver los mismos rasgos que el
    entrenamiento, aunque el grafo rehecho ya no traiga clases, tipos ni tensiones nominales de las ramas."""
    _api()
    fichas = _fichas()
    m = orc.muestra(_grafo())
    rehecha = orc.muestra(orc._grafo_de_muestra(m))
    assert rehecha.ids == m.ids
    x1, ar1, e1 = orc._tensores(m, CPU, arquitectura='csg2', fichas=fichas)
    x2, ar2, e2 = orc._tensores(rehecha, CPU, arquitectura='csg2', fichas=fichas)
    assert torch.equal(ar1, ar2)
    assert torch.allclose(x1, x2, atol=1e-6) and torch.allclose(e1, e2, atol=1e-6)


def test_082_rf46_un_modelo_csg_de_antes_abre_y_predice_lo_mismo(tmp_path, monkeypatch):
    """082:RF-46 — el modelo congelado con el código de ee217769 (antes de ``csg2``) se abre con su ``modelo.json`` sin
    los campos nuevos y predice lo mismo que entonces; sus entradas siguen siendo 7 por nodo y 3 por rama."""
    monkeypatch.setattr(orc, 'dispositivo', lambda *_a, **_k: CPU)
    datos = json.loads(FIXTURE.read_text(encoding='utf-8'))
    carpeta = tmp_path / 'modelo'
    carpeta.mkdir()
    torch.save({k: torch.tensor(v, dtype=torch.float32) for k, v in datos['estado'].items()}, carpeta / 'miembro_0.pt')
    (carpeta / 'modelo.json').write_text(json.dumps(datos['modelo']), encoding='utf-8')
    oraculo = orc._abrir_carpeta(carpeta)
    assert oraculo.cfg.arquitectura == 'csg' and getattr(oraculo.cfg, 'lote', 1) == 1
    assert not getattr(oraculo.cfg, 'normalizar_objetivo', False)
    p = oraculo.predecir(datos['grafo'])
    assert p['escala_correccion'] == datos['escala_correccion'] and not p['fuera_de_dominio']
    assert np.allclose(p['v'], datos['v'], atol=1e-6) and np.allclose(p['theta'], datos['theta'], atol=1e-6)
    x, _ar, e = orc._tensores(orc.muestra(datos['grafo']), CPU)
    assert x.shape[1] == 7 and e.shape[1] == 3


def test_082_rf39_rf40_rasgos_sorteados_finitos_en_redes_de_varios_tamanos():
    """082:RF-39, 082:RF-40 — en redes radiales sorteadas, sin tipos ni fichas, los rasgos son finitos y los indicadores
    de «sin dato» son 0 o 1: el número de barras no está fijado."""
    _api()
    semilla = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))
    rnd = random.Random(semilla)
    for _ in range(3):
        n = rnd.randint(4, 40)
        nodos = {f'N{i}': {'kv': 10.0, 'p_mw': 0.0 if i == 0 else rnd.uniform(0.01, 0.2), 'q_mvar': 0.0,
                           'fuente': i == 0, 'v_pu': 1.0 if i == 0 else None} for i in range(n)}
        ramas = [{'id': f'L{i}', 'desde': f'N{rnd.randrange(i)}', 'hasta': f'N{i}', 'cerrada': True,
                  'r_ohm': rnd.uniform(0.1, 0.8), 'x_ohm': rnd.uniform(0.1, 0.6), 'inom_ka': rnd.choice([0.0, 0.2])}
                 for i in range(1, n)]
        m = orc.muestra({'version': orc.VERSION_GRAFO, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas})
        x, _ar, e = orc._tensores(m, CPU, arquitectura='csg2', fichas=None)
        assert torch.isfinite(x).all() and torch.isfinite(e).all(), f'semilla {semilla}'
        for k in ('sin_dato_b', 'sin_dato_fases', 'sin_dato_inom'):
            assert set(e[:, rasgos.RASGOS_RAMA_CSG2.index(k)].tolist()) <= {0.0, 1.0}, f'semilla {semilla}'

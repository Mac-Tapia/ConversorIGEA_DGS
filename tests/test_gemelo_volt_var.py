"""Spec 082, T22: el control Volt/VAR en el gemelo (082:RF-80 a RF-87).

Las tomas automáticas (``iopt_at``), los bancos con escalón automático (``iopt_asht``) y los reguladores (``ElmVoltreg``)
bloqueaban su episodio: el gemelo nunca veía el control Volt/VAR. La lectura deja ahora el estado efectivo que dejó el
flujo de DIgSILENT como dato fijo del grafo (versión 4) y la física lo usa; los episodios de la versión 3 se leen y
entrenan igual. DIgSILENT no corre aquí: el productor se prueba con el doble de su API (``fake_pf``) y la física con
grafos sintéticos y, con ``CSG_RED_SISTEMA``, con el grafo de un sistema real.
"""
from __future__ import annotations

import copy
import json
import os
import random
from pathlib import Path

import numpy as np
import pytest
from apoyo import cargar_herramienta, contrato_fisico
from test_digital_twin_episode import _payload_v1
from test_gemelo_contratos_v2 import _plan_doble, _red_del_doble

from convertersmartgrid.adaptadores.digital_twin import oraculo as orc
from convertersmartgrid.adaptadores.digital_twin.contratos_fisicos import (
    VERSION_GRAFO,
    validar_alcance_fisico,
)
from convertersmartgrid.dominio.digital_twin import episode as ep

SEMILLA = int(os.environ.get('CSG_SCALE_SEED', random.randrange(1 << 30)))


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('digital_twin_snapshot_pf.py', 'digital_twin_snapshot_082_volt_var', tools_en_path=True)


def _fijar(obj, **atributos):
    """Atributos del doble sin dejar escrituras: la lectura es de solo lectura y lo comprueba."""
    for k, v in atributos.items():
        object.__setattr__(obj, k, v)


def _limpiar(app):
    app.escrituras.clear()
    app.creados.clear()


def _con_regulador(app, *, posicion=0, efectiva=None, automatico=1, tipo=True):
    """Un regulador entre la última barra de F1 y una barra nueva, con su tipo y su carga aguas abajo."""
    red = next(iter(app.proyecto.GetContents('*.ElmNet', 1)))
    barras = [b for b in app.proyecto.GetContents('*.ElmTerm', 1) if b.loc_name.startswith('F1_B')]
    fuente = barras[-1]
    carga = red.CreateObject('ElmTerm', 'F1_REG_L')
    _fijar(carga, uknom=10.0)
    rg = red.CreateObject('ElmVoltreg', 'Regulador F1')
    cub_s, cub_l = fuente.CreateObject('StaCubic', 'c_reg_s'), carga.CreateObject('StaCubic', 'c_reg_l')
    _fijar(cub_s, obj_id=rg)
    _fijar(cub_l, obj_id=rg)
    _fijar(rg, bush=cub_s, busl=cub_l, nntap1=posicion, nntap2=posicion, nntap3=posicion, ntrcn=automatico, outserv=0,
           usetp=1.0)
    if efectiva is not None:
        _fijar(rg, **{'c:nntap1': efectiva})
    if tipo:
        equip = app.carpetas['equip']
        t = equip.CreateObject('TypVoltreg', 'REG 200A')
        # Un en kV de fase (``catalogo_reguladores``), ±10 % en 32 pasos (TechRef StepVoltageRegulator p.1).
        _fijar(t, Un=10.0 / 3 ** 0.5, In=200.0, uk=0.3, pcu=0.0, pcReg=10.0, nntap0=0, ntapmin=-16, ntapmax=16)
        _fijar(rg, typ_id=t)
    _limpiar(app)
    return rg


def _comldf(app, **valores):
    _fijar(app.ldf, **valores)
    _limpiar(app)


# ---------------------------------------------------------------- productor (082:RF-80 a RF-82)
def test_082_rf80_la_lectura_deja_la_toma_efectiva_del_flujo(guion):
    """082:RF-80, 082:RF-84 — con ``iopt_at`` y la toma automática, la lectura deja la posición escrita y la que dejó el
    flujo; con la efectiva el episodio enseña, y sin ella sigue bloqueado diciendo cuál falta."""
    app = _red_del_doble()
    trafos = app.proyecto.GetContents('*.ElmTr2', 1)
    rnd = random.Random(SEMILLA)
    elegido = rnd.choice(trafos)
    efectiva = rnd.choice([-3, -2, 2, 4])
    _fijar(elegido, ntrcn=1, **{'c:nntap': efectiva})
    _comldf(app, iopt_at=1)
    lectura, rc = guion.ejecutar(app, _plan_doble())
    assert rc == 0, f'semilla {SEMILLA}: {lectura}'
    assert app.escrituras == [] and app.creados == []
    g = lectura['topologia']['grafo']
    assert g['version'] == VERSION_GRAFO == 4
    rama = next(r for r in g['ramas'] if r['id'].endswith(f'{elegido.loc_name}.ElmTr2'))
    assert rama['toma']['posicion'] == 0 and rama['toma'].get('posicion_efectiva') == efectiva
    assert rama['toma']['automatica'] is True
    otras = [r for r in g['ramas'] if r['clase'] == 'ElmTr2' and r is not rama]
    assert all(r['toma'].get('posicion_efectiva') == r['toma']['posicion'] for r in otras), 'sin control, la escrita'
    assert validar_alcance_fisico(g) == (), validar_alcance_fisico(g)

    object.__delattr__(elegido, 'c:nntap')
    lectura, _rc = guion.ejecutar(app, _plan_doble())
    motivos = validar_alcance_fisico(lectura['topologia']['grafo'])
    assert any('toma automática' in m and elegido.loc_name in m for m in motivos), motivos


def test_082_rf81_el_banco_lleva_su_escalon_efectivo_y_su_potencia(guion):
    """082:RF-81, 082:RF-84 — con ``iopt_asht`` el banco deja el escalón escrito y el del flujo, y su barra suma la Q de
    ese escalón; sin el escalón efectivo, el episodio sigue bloqueado."""
    app = _red_del_doble()
    [sh] = app.proyecto.GetContents('*.ElmShnt', 1)
    rnd = random.Random(SEMILLA)
    escrito, efectivo, maximo = 1, rnd.randint(2, 4), 4
    _fijar(sh, qtotn=None, qcapn=0.1, ncapx=maximo, ncapa=escrito, **{'c:ncapa': efectivo})
    _comldf(app, iopt_asht=1)
    lectura, rc = guion.ejecutar(app, _plan_doble())
    assert rc == 0, f'semilla {SEMILLA}: {lectura}'
    g = lectura['topologia']['grafo']
    [banco] = g['bancos']
    assert banco['escalones'] == escrito and banco.get('escalon_efectivo') == efectivo
    assert banco['q_mvar'] == pytest.approx(0.1 * escrito)
    assert banco.get('q_efectiva_mvar') == pytest.approx(0.1 * efectivo)
    assert g['nodos'][banco['nodo']]['banco_q_mvar'] == pytest.approx(0.1 * efectivo)
    assert validar_alcance_fisico(g) == (), validar_alcance_fisico(g)

    object.__delattr__(sh, 'c:ncapa')
    lectura, _rc = guion.ejecutar(app, _plan_doble())
    motivos = validar_alcance_fisico(lectura['topologia']['grafo'])
    assert any('escalón' in m and 'Banco' in m for m in motivos), motivos


def test_082_rf82_el_regulador_es_rama_con_su_relacion_efectiva(guion):
    """082:RF-80, 082:RF-82 — el ``ElmVoltreg`` deja de ser «no representado»: es una rama de su barra de fuente a la
    de carga, con la impedancia de su tipo y la toma del flujo en el lado de carga."""
    app = _red_del_doble()
    _con_regulador(app, posicion=0, efectiva=8)
    _comldf(app, iopt_at=1)
    lectura, rc = guion.ejecutar(app, _plan_doble())
    assert rc == 0, lectura
    assert app.escrituras == [] and app.creados == []
    g = lectura['topologia']['grafo']
    assert 'ElmVoltreg' not in g['alcance_fisico']['no_representados']
    reguladores = [r for r in g['ramas'] if r['clase'] == 'ElmVoltreg']
    assert len(reguladores) == 1, 'el regulador no es rama'
    reg = reguladores[0]
    assert reg['desde'].endswith('F1_B3.ElmTerm') and reg['hasta'].endswith('F1_REG_L.ElmTerm')
    assert reg['toma']['posicion'] == 0 and reg['toma'].get('posicion_efectiva') == 8
    assert reg['toma']['paso_pct'] == pytest.approx(10.0 / 16) and reg['toma']['lado'] == 1
    assert reg['toma']['automatica'] is True
    # X = uk·Un/In por fase, como el oráculo de la conversión (082:RF-15).
    assert reg['x_ohm'] == pytest.approx(0.3 / 100 * 10.0 / 3 ** 0.5 * 1000 / 200.0)
    assert reg['inom_ka'] == pytest.approx(0.2)
    assert validar_alcance_fisico(g) == (), validar_alcance_fisico(g)
    m = orc.muestra(g, lectura['flujo']['tensiones']['valores'])
    k = m.ramas.index(reg['id'])
    # La primera arista de la rama va de su barra de fuente a la de carga: su relación de destino lleva la toma.
    assert m.ids[int(m.aristas[1, k])].endswith('F1_REG_L.ElmTerm')
    assert m.rw[k] == pytest.approx(1.0 + 8 * 10.0 / 16 / 100) and m.ru[k] == pytest.approx(1.0)
    assert getattr(m, 'volt_var', None) == 1


def test_082_rf82_regulador_sin_tipo_queda_sin_representar(guion):
    """082:RF-82 — un regulador sin tipo no se aproxima: queda «sin representación física» y bloquea su episodio."""
    app = _red_del_doble()
    _con_regulador(app, efectiva=0, tipo=False)
    lectura, _rc = guion.ejecutar(app, _plan_doble())
    g = lectura['topologia']['grafo']
    assert g['alcance_fisico']['no_representados'].get('ElmVoltreg')
    assert any('ElmVoltreg' in m for m in validar_alcance_fisico(g))


# ---------------------------------------------------------------- física (082:RF-83)
def _red_con_regulador(posicion: float, efectiva: float | None, version: int = VERSION_GRAFO) -> dict:
    toma = {'posicion': posicion, 'neutra': 0, 'paso_pct': 0.625, 'lado': 1, 'automatica': True}
    if efectiva is not None:
        toma['posicion_efectiva'] = efectiva
    comldf = dict.fromkeys(('iopt_net', 'iopt_lev', 'iopt_pq', 'iopt_at', 'iopt_asht'), 0)
    comldf['iopt_at'] = 1
    return {'version': version, **contrato_fisico(), 'controles': {'comldf': comldf},
            'nodos': {'S': {'kv': 10.0, 'p_mw': 0.0, 'q_mvar': 0.0, 'fuente': True, 'v_pu': 1.0},
                      'A': {'kv': 10.0, 'p_mw': 0.2, 'q_mvar': 0.05, 'fuente': False},
                      'B': {'kv': 10.0, 'p_mw': 0.4, 'q_mvar': 0.1, 'fuente': False}},
            'ramas': [{'id': 'L1', 'clase': 'ElmLne', 'desde': 'S', 'hasta': 'A', 'cerrada': True, 'r_ohm': 0.8,
                       'x_ohm': 0.6, 'inom_ka': 0.2},
                      {'id': 'R1', 'clase': 'ElmVoltreg', 'desde': 'A', 'hasta': 'B', 'cerrada': True, 'r_ohm': 0.0,
                       'x_ohm': 0.09, 'inom_ka': 0.2, 'u_desde_kv': 10.0, 'u_hasta_kv': 10.0, 'toma': toma}]}


def _v(grafo) -> dict[str, float]:
    p = orc.ModeloMallado().predecir(grafo)
    return dict(zip(p['ids'], map(float, p['v']), strict=True))


def test_082_rf83_la_fisica_usa_la_posicion_efectiva():
    """082:RF-83 — el regulador en el paso 8 de 16 (+5 %) sube la tensión aguas abajo un 5 %; la física toma la posición
    efectiva y no la escrita, y sin efectiva, la escrita."""
    neutra = _v(_red_con_regulador(0, 0))
    subida = _v(_red_con_regulador(0, 8))
    assert subida['B'] / neutra['B'] == pytest.approx(1.05, rel=2e-3)
    assert subida['A'] == pytest.approx(neutra['A'], abs=5e-3)
    assert _v(_red_con_regulador(8, None))['B'] == pytest.approx(subida['B'], abs=1e-9)


def test_082_rf87_mover_una_toma_mueve_la_posicion_que_se_calcula():
    """082:RF-87 — un agente que mueve una toma con estado efectivo mueve la posición con que se calcula su relación;
    sin efectiva, mueve la escrita, como antes."""
    from convertersmartgrid.adaptadores.digital_twin import contratos_fisicos as cf

    assert hasattr(cf, 'mover_toma') and hasattr(cf, 'posicion_de_toma'), 'falta mover la toma con su efectiva'
    mover_toma, posicion_de_toma = cf.mover_toma, cf.posicion_de_toma

    con = mover_toma({'posicion': 0, 'posicion_efectiva': 3, 'paso_pct': 1.25}, 1)
    assert posicion_de_toma(con) == 4 and con['posicion'] == 4
    sin = mover_toma({'posicion': 2, 'paso_pct': 1.25}, -1)
    assert sin == {'posicion': 1, 'paso_pct': 1.25} and posicion_de_toma(sin) == 1


# ---------------------------------------------------------------- versiones (082:RF-85, RF-86)
def _red_v3(rnd: random.Random, n: int) -> dict:
    nodos = {f'N{i}': {'kv': 10.0, 'p_mw': 0.0 if i == 0 else rnd.uniform(0.05, 0.25),
                       'q_mvar': 0.0 if i == 0 else rnd.uniform(0.01, 0.08), 'fuente': i == 0,
                       'v_pu': 1.0 if i == 0 else None, 'banco_q_mvar': 0.0}
             for i in range(n)}
    ramas = [{'id': f'L{i}', 'clase': 'ElmLne', 'desde': f'N{rnd.randrange(max(0, i - 3), i)}', 'hasta': f'N{i}',
              'cerrada': True, 'r_ohm': rnd.uniform(0.2, 0.8), 'x_ohm': rnd.uniform(0.2, 0.6), 'inom_ka': 0.2}
             for i in range(1, n)]
    # Un transformador con su toma fuera de la neutra, sin control: la versión 3 ya lo representaba.
    ramas.append({'id': 'T1', 'clase': 'ElmTr2', 'desde': 'N1', 'hasta': f'N{n}', 'cerrada': True, 'r_ohm': 0.5,
                  'x_ohm': 2.0, 'inom_ka': 0.05, 'u_desde_kv': 10.0, 'u_hasta_kv': 0.38,
                  'toma': {'posicion': rnd.choice([-2, 1, 2]), 'neutra': 0, 'paso_pct': 2.5, 'lado': 0,
                           'automatica': False}})
    nodos[f'N{n}'] = {'kv': 0.38, 'p_mw': 0.05, 'q_mvar': 0.01, 'fuente': False, 'banco_q_mvar': 0.0}
    return {'version': 3, **contrato_fisico(), 'nodos': nodos, 'ramas': ramas}


def _iguales(a: orc.Muestra, b: orc.Muestra) -> None:
    for campo in ('x', 'aristas', 'z', 'inom', 'ru', 'rw', 's_carga', 's_shunt', 'v', 'mascara'):
        np.testing.assert_array_equal(getattr(a, campo), getattr(b, campo), err_msg=campo)
    assert a.ramas == b.ramas and a.ids == b.ids and a.bloqueos == b.bloqueos


def test_082_rf85_los_episodios_v3_se_leen_y_entrenan_igual():
    """082:RF-85 — un episodio con el grafo de la versión 3 enseña y da la misma muestra que su grafo leído en la versión
    4 sin estado efectivo: el conjunto de la campaña no encoge."""
    rnd = random.Random(SEMILLA)
    episodios = []
    for k in range(rnd.randint(3, 6)):
        grafo = _red_v3(rnd, rnd.randint(4, 12))
        tensiones = {n: rnd.uniform(0.95, 1.02) for n in grafo['nodos']}
        payload = copy.deepcopy(_payload_v1())
        payload['topologia'] = {'grafo': grafo}
        payload['flujo']['tensiones'] = {'unidad': 'p.u.', 'valores': tensiones}
        episodios.append((ep.leer_episodio(payload), grafo, tensiones))
    for e, grafo, tensiones in episodios:
        assert orc.por_que_no_ensena(e) is None, f'semilla {SEMILLA}: {orc.por_que_no_ensena(e)}'
        m3 = orc.muestra_de_episodio(e)
        assert m3 is not None and m3.version == 3 and getattr(m3, 'volt_var', None) == 0
        _iguales(m3, orc.muestra({**grafo, 'version': VERSION_GRAFO}, tensiones))


def test_082_rf85_un_v3_con_lo_que_no_representaba_sigue_bloqueado():
    """082:RF-85 — lo que la versión 3 no representaba (regulador, toma automática con ``iopt_at``) sigue fuera: sus
    episodios no cambian de clase al cambiar la versión vigente."""
    rnd = random.Random(SEMILLA)
    g = _red_v3(rnd, 5)
    g['alcance_fisico']['no_representados'] = {'ElmVoltreg': ['R1']}
    assert any('ElmVoltreg' in m for m in validar_alcance_fisico(g))
    g = _red_v3(rnd, 5)
    g['controles']['comldf']['iopt_at'] = 1
    g['ramas'][-1]['toma']['automatica'] = True
    assert any('toma automática' in m for m in validar_alcance_fisico(g))


def _dominio(m: orc.Muestra, version: int) -> dict:
    return {'x_min': m.x.min(axis=0).tolist(), 'x_max': m.x.max(axis=0).tolist(), 'nodos': [len(m.ids), len(m.ids)],
            'redes': [orc.red_de(m)], 'version_grafo': version}


def test_082_rf86_el_modelo_v3_no_juzga_el_control_volt_var():
    """082:RF-86 — el modelo entrenado con la versión 3 sigue valiendo en una red de la versión 4 sin control Volt/VAR,
    y no en una con regulador; el de la versión 4 vale para las de la 3."""
    m4_con = orc.muestra(_red_con_regulador(0, 8))
    m4_sin = orc.muestra({**_red_con_regulador(0, 0), 'ramas': _red_con_regulador(0, 0)['ramas'][:1]})
    m3 = orc.muestra({**_red_con_regulador(0, 0, version=3), 'ramas': _red_con_regulador(0, 0)['ramas'][:1]})

    def por_version(m, version):
        return [x for x in orc.motivos_de_dominio(m, _dominio(m, version)) if 'versión' in x]

    assert getattr(m4_con, 'volt_var', None) == 1 and getattr(m4_sin, 'volt_var', None) == 0
    assert por_version(m4_sin, 3) == [] and por_version(m3, VERSION_GRAFO) == []
    assert por_version(m4_con, 3), 'el modelo v3 nunca vio un regulador'
    assert por_version(m4_con, VERSION_GRAFO) == []
    rehecho = orc.muestra(orc._grafo_de_muestra(m4_con))
    assert getattr(rehecho, 'volt_var', None) == 1, 'el grafo rehecho conserva lo que el modelo no vio'


def test_082_rf85_red_real_v3_igual_con_la_version_4():
    """082:RF-85 — el grafo de un sistema real (``CSG_RED_SISTEMA``, versión 3) da la misma muestra y los mismos bloqueos
    que con la versión 4 y sus tomas con la efectiva igual a la escrita."""
    carpeta = os.environ.get('CSG_RED_SISTEMA')
    if not carpeta:
        pytest.skip('CSG_RED_SISTEMA: la carpeta con grafo.json de un sistema real')
    grafo = json.loads((Path(carpeta) / 'grafo.json').read_text(encoding='utf-8'))
    assert grafo['version'] == 3, 'la red de referencia es de la campaña con la versión 3'
    v4 = copy.deepcopy(grafo)
    v4['version'] = VERSION_GRAFO
    for r in v4['ramas']:
        if r.get('toma'):
            r['toma']['posicion_efectiva'] = r['toma'].get('posicion')
    for b in v4.get('bancos') or []:
        b['escalon_efectivo'] = b.get('escalones')
    m3, m4 = orc.muestra(grafo), orc.muestra(v4)
    _iguales(m3, m4)
    assert getattr(m3, 'volt_var', None) == getattr(m4, 'volt_var', None) == 0
    assert sum(1 for r in grafo['ramas'] if r.get('toma')) > 0

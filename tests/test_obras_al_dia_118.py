"""Spec 118, RF-109 a RF-112 y RF-116: las obras ya hechas siguen a la red que el operador cambia después, en cualquier sistema.

Dos fallos del 2026-12-29: un interruptor puesto en una zona ya migrada dejaba «Con proyecto» sin flujo, y los casos de los
años arrastraban obras que «Con proyecto» ya no usaba. Con el doble de DIgSILENT (``tests/fake_pf.py``).
"""
from __future__ import annotations

import random
from types import SimpleNamespace as NS

import fake_pf
import pytest
from apoyo import cargar_herramienta
from test_carpetas_estudio_118 import _plan_pide, _proyecto_pide
from test_casos_convergen_118 import _anio, _con_cargas_nuevas, _variaciones_de
from test_obras_pf_guion import CON, SIN, _activas, _barra, _calibrada, _linea, _plan
from test_obras_pf_guion_016 import _migracion

guion = cargar_herramienta('obras_pf.py', 'obras_al_dia_118', tools_en_path=True)


def _casos(app):
    return guion.casos_del_proyecto(app)


def _con_tramo_partido_despues(semilla):
    """F1 migrado desde F1_B2 a 22,9 kV y, después, F1_L3 partido por el operador en su variación, activa en los casos."""
    app, alims = _calibrada(random.Random(semilla), n_min=2, cargas_min=3)
    for ln in app.proyecto.GetContents('*.ElmLne', 1):
        ln.typ_id.uline = 10.0
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_migracion('F1', 'F1_B2', 22.9)]))
    assert codigo == 0, informe
    (fila,) = informe['obras']
    casos = _casos(app)
    casos['sin'].Activate()
    del_operador = app.carpetas['scheme'].CreateObject('IntScheme', 'Cambios_del_operador')
    del_operador.NewStage('Etapa', 5, 1)
    tramo = _linea(app, 'F1_L3')
    entero = tramo.dline
    terminal = app.SplitLine(tramo, 40)
    # La etapa de la obra guarda la fila entera del tramo, con el largo de antes de partirlo.
    obra = next(v for v in app.carpetas['scheme'].GetContents('*.IntScheme') if v.loc_name == fila['variacion'])
    obra.__dict__['_cambios'].append((tramo, 'dline', entero * 0.4, entero))
    casos['con'].Activate()
    del_operador.Activate()
    object.__setattr__(tramo, 'dline', entero)
    app.grabando = None
    copia = next(ln for ln in app.proyecto.GetContents('*.ElmLne', 1) if ln.loc_name == 'F1_L3(1)')
    return app, casos, NS(tramo=tramo, copia=copia, terminal=terminal, entero=entero, obra=obra)


@pytest.mark.parametrize('semilla', [71, 74, 75])
def test_lo_anadido_despues_en_una_zona_migrada_pasa_a_su_tension(semilla):
    """118:RF-109, RF-110 — la barra, la otra mitad y el largo del tramo quedan bien en «Con proyecto»; en «Sin proyecto»
    sigue lo del operador, y repetirlo no cambia nada."""
    app, casos, p = _con_tramo_partido_despues(semilla)
    assert p.terminal.uknom == 10.0 and _barra(app, 'F1_B3').uknom == 22.9
    r = guion.obras_al_dia(app, casos)
    assert r['corregidas'] and not r['avisos'], r
    _activas(app, CON)
    assert p.terminal.uknom == 22.9
    assert p.tramo.dline == pytest.approx(p.entero * 0.4) and p.copia.dline == pytest.approx(p.entero * 0.6)
    assert p.tramo.typ_id.uline == p.copia.typ_id.uline == 22.9
    _activas(app, SIN)
    assert p.terminal.uknom == 10.0 and p.copia.typ_id.uline == 10.0
    assert guion.obras_al_dia(app, casos) == {'corregidas': [], 'avisos': []}


def test_una_parte_con_su_propia_fuente_no_se_migra():
    """118:RF-109 — si lo unido a la zona migrada llega a otra fuente, es un enlace cerrado: se dice y no se cambia."""
    app, casos, p = _con_tramo_partido_despues(71)
    fuente = p.terminal.GetParent().CreateObject('ElmXnet', 'Otra_red')
    cub = p.terminal.CreateObject('StaCubic', 'c_fuente')
    cub.obj_id, cub.obj_bus = fuente, 0
    r = guion.obras_al_dia(app, casos)
    _activas(app, CON)
    assert p.terminal.uknom == 10.0 and any('abra ese enlace' in a for a in r['avisos']), r


def test_sin_cambios_del_operador_no_se_escribe_nada():
    """118:RF-109 — con la red como la dejó la obra no hay nada que extender."""
    app, alims = _calibrada(random.Random(74), n_min=2, cargas_min=3)
    assert guion.aplicar(app, _plan(alims, obras=[_migracion('F1', 'F1_B2', 22.9)]))[1] == 0
    antes = len(app.escrituras)
    assert guion.obras_al_dia(app, _casos(app)) == {'corregidas': [], 'avisos': []}
    assert len(app.escrituras) == antes


# ------------------------------------------------------------------------------------------ los años
@pytest.fixture(scope='module')
def pide():
    return cargar_herramienta('pide_pf.py', 'pide_pf_118d', tools_en_path=True)


def _con_obras_viejas(pide, monkeypatch):
    """Los años 00 y 04 con dos obras que «Con proyecto» ya no usa (una elegida para el año) y sin la nueva."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    assert pide.ejecutar(app, _plan_pide())[1] == 0
    obras = {}
    for n in ('Obra_vieja_F1', 'Obra_del_anio_F1', 'Obra_nueva_F1'):
        obras[n] = app.carpetas['scheme'].CreateObject('IntScheme', n)
        obras[n].NewStage('Etapa_obra', 1, 1)
        obras[n].Deactivate()
    for a in (0, 4):
        _anio(app, a)['Con proyecto'].Activate()
        obras['Obra_vieja_F1'].Activate()
        obras['Obra_del_anio_F1'].Activate()
    casos_pf.caso(app, 'con').Activate()
    obras['Obra_nueva_F1'].Activate()
    monkeypatch.setattr(pide, 'activar_proyecto', lambda a, *_x: a.proyecto)
    return app, casos_pf


PLAN = {'project': 'P', 'feeders': ['F1'], 'modo': 'igualar', 'carpetas': ['PIDE/Año 00', 'PIDE/Año 04'],
        'obras_sin_anio': ['Obra_vieja_F1', 'Obra_nueva_F1']}


def _norma(monkeypatch, fuera):
    import cargas_pf                                              # el mismo módulo que importa ``igualar_anios``

    monkeypatch.setattr(cargas_pf, '_norma_tras_bloque', lambda *_a: {'fuera_de_norma': fuera()})


def test_el_anio_deja_las_obras_que_con_proyecto_ya_no_usa(pide, monkeypatch):
    """118:RF-111, RF-112 — se retira la vieja, llega la nueva, se queda la elegida para el año y no se tocan los demás
    casos."""
    app, _casos_pf = _con_obras_viejas(pide, monkeypatch)
    _norma(monkeypatch, dict)
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0, informe
    for a in (0, 4):
        assert informe['anios'][f'PIDE/Año {a:02d}']['obras_retiradas'] == ['Obra_vieja_F1']
        assert 'Obra_del_anio_F1' in informe['anios'][f'PIDE/Año {a:02d}']['se_quedan_de_mas']
        suyas = _variaciones_de(app, _anio(app, a)['Con proyecto'])
        assert {'Obra_nueva_F1', 'Obra_del_anio_F1'} <= suyas and 'Obra_vieja_F1' not in suyas
        assert 'Obra_nueva_F1' not in _variaciones_de(app, _anio(app, a)['Sin proyecto'])


def test_el_anio_que_empeora_vuelve_a_como_estaba(pide, monkeypatch):
    """118:RF-112 — si con las obras de hoy un alimentador sale de la norma, el año recupera las suyas y se dice."""
    app, _casos_pf = _con_obras_viejas(pide, monkeypatch)
    antes = {a: _variaciones_de(app, _anio(app, a)['Con proyecto']) for a in (0, 4)}
    nueva = next(v for v in app.carpetas['scheme'].GetContents('*.IntScheme') if v.loc_name == 'Obra_nueva_F1')
    _norma(monkeypatch, lambda: {'F1': 'tensión 0,93'} if nueva in app.variaciones_activas else {})
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0 and all('F1' in f['devuelto'] for f in informe['anios'].values()), informe
    assert {a: _variaciones_de(app, _anio(app, a)['Con proyecto']) for a in (0, 4)} == antes


def _con_operacion_de_otro_dia(pide, monkeypatch):
    """Los años hechos con la fuente a 1,03 y una llave abierta; hoy, la fuente a 1,02 y la llave cerrada en los tres casos,
    con una carga nueva más y con «Obra_nueva_F1» en «Con proyecto»."""
    monkeypatch.setattr(fake_pf, '_DATOS_DE_SERVICIO', frozenset({'outserv', 'on_off', 'usetp'}))
    app, casos_pf = _proyecto_pide(monkeypatch)
    _con_cargas_nuevas(app, casos_pf)
    app.servicio_en_escenario = True
    red = app.proyecto.GetContents('*.ElmFeeder', 1)[0].GetParent()
    fuente, llave = red.CreateObject('ElmXnet', 'Fuente'), red.CreateObject('StaSwitch', 'Llave')
    fuente.usetp, llave.on_off = 1.03, 0
    hoy = pide.origenes_del_pide(app, {})
    assert set(hoy) == {'sin', 'cargas', 'con'}
    for rol, caso in hoy.items():
        caso.Activate()
        app.carpetas['scen'].CreateObject('IntScenario', f'E_{rol}').Activate()
        fuente.usetp, llave.on_off = 1.03, 0
    assert pide.ejecutar(app, _plan_pide())[1] == 0
    v = {}
    for n in ('Carga_despues_F1', 'Obra_vieja_F1', 'Obra_nueva_F1'):
        v[n] = app.carpetas['scheme'].CreateObject('IntScheme', n)
        v[n].NewStage('Etapa', 1, 1)
        v[n].Deactivate()
    for rol, caso in hoy.items():
        caso.Activate()
        fuente.usetp, llave.on_off = 1.02, 1
        if rol != 'sin':
            v['Carga_despues_F1'].Activate()
        if rol == 'con':
            v['Obra_nueva_F1'].Activate()
    monkeypatch.setattr(pide, 'activar_proyecto', lambda a, *_x: a.proyecto)
    return app, hoy, fuente, llave, v


def _lee(caso, fuente, llave):
    caso.Activate()
    return round(fuente.usetp, 4), llave.on_off


def test_los_tres_casos_del_anio_quedan_con_la_operacion_de_hoy(pide, monkeypatch):
    """118:RF-116 — tensión de fuente, llave y carga nueva como hoy en los tres casos, aunque un alimentador salga de la norma por
    ello; los de hoy no cambian y repetirlo no hace nada."""
    app, hoy, fuente, llave, _v = _con_operacion_de_otro_dia(pide, monkeypatch)
    assert _lee(_anio(app, 4)['Sin proyecto'], fuente, llave) == (1.03, 0), 'el año guardaba lo de otro día'
    _norma(monkeypatch, lambda: {'F1': 'tensión 0,94'} if round(fuente.usetp, 4) == 1.02 else {})
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0, informe
    for a in (0, 4):
        fila = informe['anios'][f'PIDE/Año {a:02d}']
        assert not any(f.get('devuelto') or f['operacion_distinta_de_hoy'] for f in (fila, *fila['otros_casos'].values()))
        assert fila['operacion_cambiada'] == ['Fuente', 'Llave'] and set(fila['otros_casos']) == {'sin', 'cargas'}
        for nombre in ('Sin proyecto', 'Cargas nuevas', 'Con proyecto'):
            assert _lee(_anio(app, a)[nombre], fuente, llave) == (1.02, 1), (a, nombre)
            assert ('Carga_despues_F1' in _variaciones_de(app, _anio(app, a)[nombre])) == (nombre != 'Sin proyecto')
    assert {_lee(c, fuente, llave) for c in hoy.values()} == {(1.02, 1)}
    otra, _rc = pide.ejecutar(app, PLAN)
    assert not any(f['operacion_cambiada'] or f['variaciones_sumadas'] for fila in otra['anios'].values()
                   for f in (fila, *fila['otros_casos'].values()))


def test_cargas_nuevas_de_un_anio_con_obras_parte_de_con_proyecto(pide, monkeypatch):
    """118:RF-116 — el año 04 parte del «Con proyecto» del anterior: conserva la obra vigente y pierde la que ya no se usa; el 00,
    sin obras, sigue al «Cargas nuevas» de hoy."""
    app, _hoy, _fuente, _llave, v = _con_operacion_de_otro_dia(pide, monkeypatch)
    _norma(monkeypatch, dict)
    _anio(app, 4)['Cargas nuevas'].Activate()
    v['Obra_vieja_F1'].Activate()
    v['Obra_nueva_F1'].Activate()
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0 and informe['anios']['PIDE/Año 04']['otros_casos']['cargas']['obras_retiradas'] == ['Obra_vieja_F1'], informe
    con_obras = _variaciones_de(app, _anio(app, 4)['Cargas nuevas'])
    assert {'Obra_nueva_F1', 'Carga_despues_F1'} <= con_obras and 'Obra_vieja_F1' not in con_obras
    assert 'Obra_nueva_F1' not in _variaciones_de(app, _anio(app, 0)['Cargas nuevas'])


def test_cargas_nuevas_de_un_anio_sin_obras_las_recibe_de_con_proyecto(pide, monkeypatch):
    """118:RF-117 — sin ninguna obra propia, el año 04 recibe las de «Con proyecto»; el 00, no."""
    app, _hoy, _fuente, _llave, _v = _con_operacion_de_otro_dia(pide, monkeypatch)
    _norma(monkeypatch, dict)
    assert 'Obra_nueva_F1' not in _variaciones_de(app, _anio(app, 4)['Cargas nuevas'])
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0, informe
    assert 'Obra_nueva_F1' in _variaciones_de(app, _anio(app, 4)['Cargas nuevas'])
    assert 'Obra_nueva_F1' not in _variaciones_de(app, _anio(app, 0)['Cargas nuevas'])


def test_el_caso_que_deja_de_converger_como_hoy_vuelve_a_como_estaba(pide, monkeypatch):
    """118:RF-116 — la tensión, la llave y las variaciones del año se recuperan, y se dice."""
    app, _hoy, fuente, llave, _v = _con_operacion_de_otro_dia(pide, monkeypatch)
    monkeypatch.setattr(pide, 'medir_la_norma', lambda *_a: {'converge': round(fuente.usetp, 4) != 1.02, 'fuera_de_norma': {}})
    informe, rc = pide.ejecutar(app, PLAN)
    assert rc == 0 and informe['anios']['PIDE/Año 04']['otros_casos']['sin']['devuelto'], informe
    for nombre in ('Sin proyecto', 'Cargas nuevas', 'Con proyecto'):
        assert _lee(_anio(app, 4)[nombre], fuente, llave) == (1.03, 0)
        assert 'Carga_despues_F1' not in _variaciones_de(app, _anio(app, 4)[nombre])


def test_solo_las_obras_sin_anio_son_retirables():
    """118:RF-111 — la elegida para el caso de un año no se retira, ni las de otro proyecto."""
    from convertersmartgrid.presentacion.web import services as sv

    ws = NS(obras_aplicadas=[{'project': 'P', 'variacion': 'A'}, {'project': 'Q', 'variacion': 'B'},
                             {'project': 'P', 'variacion': 'C', 'eleccion': {'casos_de_anio': 'PIDE/Año 04'}}])
    assert sv.obras_sin_anio(ws, ' P ') == ['A']


def test_solo_igualar_no_abre_la_escalera(monkeypatch):
    """118:RF-112 — con ``solo_igualar`` va una sola orden a DIgSILENT, con el año 0 incluido, y ninguna obra nueva."""
    from convertersmartgrid.presentacion.web import services as sv

    planes = []
    monkeypatch.setattr(sv, 'native_action_context', lambda *_a: {'feeders': ['F1']})
    monkeypatch.setattr(sv, 'ajuste_aplicado_en_disco', lambda *_a: {})
    monkeypatch.setattr(sv, 'carpeta_de', lambda *_a: None)
    monkeypatch.setattr(sv, '_guion_pf', lambda _w, _c, guion_, plan, **_k: planes.append(plan) or (0, {'anios': {}}, None))
    monkeypatch.setattr(sv, '_escalera_sin_cargas', lambda *_a: pytest.fail('no se eligen obras'))
    monkeypatch.setattr(sv, 'demanda_de_los_anios', lambda _w, _c, p, anios, _f: {'proyecto': p, 'pedidos': list(anios)})
    assert sv.pide_encadenado(NS(), NS(check_cancel=lambda: None, log=print), 'P', [0, 4], solo_igualar=True) == {
        'anios': {}, 'demanda': {'proyecto': 'P', 'pedidos': [0, 4]}}, '118:RF-116: después, la demanda de cada año'
    assert [p['carpetas'] for p in planes] == [['PIDE/Año 00', 'PIDE/Año 04']]

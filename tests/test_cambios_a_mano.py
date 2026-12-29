"""118:RF-74, 118:RF-75, 118:RF-76 — lo que el operador puso a mano en «Con proyecto» solo se verifica.

Chincha (2026-12-17): el operador cerró un alimentador con su sección, su banco y la otra troncal, y la escalera volvió a
medir variantes sobre él. «El conversor solo debe correr los flujos y ver si están dentro de normativa».
"""
from __future__ import annotations

import argparse
import random
from types import SimpleNamespace as N

import pytest

from apoyo import cargar_herramienta
from convertersmartgrid.aplicacion.obras_pf import variaciones_a_mano
from convertersmartgrid.presentacion.web import services
from test_obras_pf_guion import CON, SIN, _activas, _calibrada, _linea, _obra_terna, _plan

guion = cargar_herramienta('obras_pf.py', 'obras_118_74', tools_en_path=True)


def test_solo_cuenta_lo_que_puso_el_operador_en_con_proyecto():
    """118:RF-74 — ni la red de partida, ni lo aplicado por el conversor, ni los nombres del conversor."""
    en_con = ['Cambio del operador', 'Obra_seccion_120mm2_F1', 'Obra_banco_F1', 'Obra_terna_F1', 'Obra_transformador_F1_SE1', 'Carga_SE9_F1_x',
              'Fichas_P', 'Red de partida', 'Obra_operacion_SET_ab', 'Refuerzo registrado']
    assert variaciones_a_mano(en_con, ['Red de partida', 'Fichas_P'], ['F1', 'F2'], ['Refuerzo registrado']) == [
        'Cambio del operador', 'Obra_banco_F1', 'Obra_seccion_120mm2_F1']


def _a_mano(app, f, nombre='Obra_seccion_120mm2'):
    """El operador, con «Con proyecto» activo, graba un cambio de un tramo en su propia variación."""
    _activas(app, CON)
    v = app.carpetas['scheme'].CreateObject('IntScheme', nombre)
    v.NewStage('Etapa_operador', 0, 1)
    _linea(app, f'{f}_L1').nlnum = 2
    app.grabando = None
    return v


@pytest.mark.parametrize('semilla', [11, 23, 57])
def test_el_guion_verifica_el_alimentador_del_operador_sin_tocar_nada(semilla):
    """118:RF-74 — se sabe el alimentador por los elementos grabados, con su norma, y nada cambia de estado."""
    app, alims = _calibrada(random.Random(semilla))
    informe, codigo = guion.aplicar(app, _plan(alims, obras=[_obra_terna(alims[1], [CON])]))
    assert codigo == 0, informe
    _a_mano(app, alims[0])
    antes = {c: _activas(app, c) for c in (SIN, CON)}
    informe, codigo = guion.verificar_manuales(app, _plan(alims))
    assert codigo == 0, informe
    assert informe['manuales'] == {alims[0]: ['Obra_seccion_120mm2']}
    assert informe['converge'] is True and alims[0] in (informe.get('estados') or {}), informe
    assert {c: _activas(app, c) for c in (SIN, CON)} == antes


def test_sin_nada_a_mano_no_corre_ningun_flujo(monkeypatch):
    """118:RF-74 — el proyecto sin cambios del operador sigue su escalera de siempre, sin un flujo más."""
    app, alims = _calibrada(random.Random(11))
    monkeypatch.setattr(guion, 'flujo_con_mensajes', lambda *_a: pytest.fail('no hay nada que verificar'))
    informe, codigo = guion.verificar_manuales(app, _plan(alims))
    assert codigo == 0 and informe['manuales'] == {}


class _Ctx:
    def __init__(self):
        self.textos = []

    def log(self, t):
        self.textos.append(t)


@pytest.fixture()
def web(monkeypatch):
    escaleras = []
    respuesta = {'manuales': {'F1': ['Obra_seccion_120mm2']}, 'converge': True, 'estados': {'F1': {}},
                 'fuera_de_norma': {'F1': 'tensión 0,82 p.u.'}}
    monkeypatch.setattr(services, '_guion_pf', lambda *a, **k: (0, respuesta, None))
    monkeypatch.setattr(services, 'carpeta_de', lambda *a: None)
    monkeypatch.setattr(services, 'native_action_context', lambda *a: {})
    monkeypatch.setattr(services, '_con_proyecto_por_la_escalera',
                        lambda ws, ctx, p, feeders, **k: escaleras.append(list(feeders)) or {'project': p})
    return N(escaleras=escaleras, respuesta=respuesta, ws=N(obras_aplicadas=[]), ctx=_Ctx())


def test_la_web_no_sube_la_escalera_del_que_cambio_el_operador(web):
    """118:RF-74 — F1 solo se verifica aunque esté fuera de norma; F2 sigue su escalera."""
    r = services.con_proyecto_optimizar(web.ws, web.ctx, 'P', ['F1', 'F2'])
    assert web.escaleras == [['F2']]
    assert r['verificados_a_mano']['F1']['cumple'] is False
    assert any('F1' in t and 'fuera de la norma' in t and 'No se proponen' in t for t in web.ctx.textos)
    web.escaleras.clear()
    r = services.con_proyecto_optimizar(web.ws, web.ctx, 'P', ['F1'])
    assert web.escaleras == [] and r['escalera_por_cargas']['a_set_nueva'] == []


@pytest.mark.parametrize('pedido', [{'rehacer_obras': True}, {'cargas': ['SE1']}, {'directo_set_nueva': True}])
def test_lo_que_pide_el_operador_se_hace(web, pedido):
    """118:RF-74 — rehacer las obras, una carga por su nombre o la SET nueva los pide él."""
    services.con_proyecto_optimizar(web.ws, web.ctx, 'P', ['F1'], **pedido)
    assert web.escaleras == [['F1']]


def test_sin_poder_leerlo_no_se_abre_la_escalera(web):
    """118:RF-75 — seguir a ciegas sería rehacer lo que el operador dejó."""
    web.respuesta['error'] = 'DIgSILENT está ocupado'
    with pytest.raises(services.UserError, match='ocupado'):
        services.con_proyecto_optimizar(web.ws, web.ctx, 'P', ['F1'])
    assert web.escaleras == []


def test_el_cierre_dice_que_no_cumple_y_no_lo_devuelve_a_la_escalera(tmp_path, monkeypatch):
    """118:RF-74 — el cierre de la cadena lo lista fuera de norma y no lanza otra escalera."""
    h = cargar_herramienta('sistema_web.py', 'sistema_web_118_74', tools_en_path=True)
    h.CADENA = h.Cadena(tmp_path / 'c.json')
    h.CADENA.anotar('con_proyecto', 'hecho', a_mano=['F1'])
    h.CADENA.anotar('estudios', 'hecho', cuadre=[], diagnostico=[
        {'alimentador': 'F1', 'estado': 'fuera de norma', 'violaciones': []}])
    monkeypatch.setattr(h, 'con_proyecto', lambda *a, **k: pytest.fail('la escalera no se reabre'))
    args = argparse.Namespace(con_proyecto=['F1'], estudios=['flujo'], informe=False)
    assert h.cierre_del_sistema(object(), args, 'P', 0) == 1
    assert h.CADENA.paso('cierre')['pendientes'] == {'F1': 'fuera de norma'}


def test_la_medicion_de_la_concordancia_no_prueba_obras_donde_el_operador_puso_las_suyas(tmp_path, monkeypatch):
    """118:RF-76 — medir pone y borra variaciones: el alimentador cambiado a mano queda fuera y se dice."""
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas',
                        lambda _ws, _p: [{'variacion': 'C1', 'alimentador': 'F1', 'kw': 500.0}])
    monkeypatch.setattr(services, '_memo_de_medidas', lambda _ws: {})
    monkeypatch.setattr(services, 'rejuzgar_lo_medido', lambda *_a: None)                               # 082:RF-147
    monkeypatch.setattr(services, 'verificar_lo_puesto_a_mano', lambda *_a, **_k: {'F1': {'cumple': True}})
    for nombre in ('_seleccion_por_oraculo', 'obras_escalera'):
        monkeypatch.setattr(services, nombre, lambda *_a, **_k: pytest.fail('no se prueba nada en lo del operador'))
    r = services.medir_concordancia(None, N(log=lambda _m: None, check_cancel=lambda: None), 'P', ['F1'], objetivo=5)
    assert r['medidas'] == 0 and 'a mano' in r['por_alimentador']['F1']


@pytest.mark.parametrize(('retorno', 'atributos', 'falla'), [
    (0, {'iModified': 0}, False), (1, {'iModified': 0}, False), (1, {'iModified': 1}, True), (1, {}, True)])
def test_un_escenario_sin_cambios_ya_esta_guardado(retorno, atributos, falla):
    """118:RF-72 — ``Save`` da 1 sin nada que guardar: solo es un fallo si quedan cambios pendientes."""
    escenario = N(loc_name='Sin proyecto', Save=lambda: retorno, **atributos)
    app = N(GetActiveScenario=lambda: escenario)
    if falla:
        with pytest.raises(RuntimeError, match='no guardó el escenario'):
            guion.guardar_escenario(app)
    else:
        guion.guardar_escenario(app)

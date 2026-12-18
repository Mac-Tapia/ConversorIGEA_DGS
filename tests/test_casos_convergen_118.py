"""Spec 118, RF-87 a RF-89: lo que dejó sin converger doce casos de los años del PIDE, para que no se repita.

Nasca y Pisco (2026-12-17): un regulador del operador conectado al revés, el flujo sin mover tomas y los casos de los
años reutilizados sin las obras que su origen ganó después. Con el doble de DIgSILENT (``tests/fake_pf.py``).
"""
from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from apoyo import cargar_herramienta
from test_carpetas_estudio_118 import _objetos, _plan_pide, _proyecto_pide

from convertersmartgrid.aplicacion.escaneo import revisar_regulador

REG = {'regulador': 'R1', 'configuracion': 'estrella', 'ur_unidad_kv': 13.22, 'ir_a': 219.0, 'kv_s': 22.9, 'kv_l': 22.9,
       'control': True}


@pytest.fixture(scope='module')
def pide():
    return cargar_herramienta('pide_pf.py', 'pide_pf_118c', tools_en_path=True)


def test_el_regulador_que_recibe_por_su_lado_de_carga_esta_al_reves():
    """118:RF-87 — por L la potencia debe salir (negativa); si entra, se dice. Bien puesto no da ningún aviso, tampoco el
    de sobredimensionado, que se calculaba con la potencia negativa."""
    assert any('al revés' in a for a in revisar_regulador(REG, kv_red=22.9, carga_kw=3300.0))
    assert revisar_regulador(REG, kv_red=22.9, carga_kw=-3300.0) == []
    grande = revisar_regulador({**REG, 'ir_a': 2000.0}, kv_red=22.9, carga_kw=-3300.0)
    assert len(grande) == 1 and 'sobredimensionado' in grande[0]


@pytest.mark.parametrize('outserv,ntrcn,iopt_at,queda,dice', [
    (0, 1, 0, 1, ['R1']), (0, 1, 1, 1, []), (1, 1, 0, 0, []), (0, 0, 0, 0, [])])
def test_el_flujo_mueve_las_tomas_solo_si_hay_un_regulador_en_automatico(outserv, ntrcn, iopt_at, queda, dice):
    """118:RF-88 — en servicio y en automático, el ajuste de tomas se activa y se dice; en los demás casos no se toca."""
    cargas = cargar_herramienta('cargas_pf.py', tools_en_path=True)
    ldf = NS(iopt_at=iopt_at)
    app = NS(GetFromStudyCase=lambda _n: ldf,
             GetCalcRelevantObjects=lambda _p: [NS(loc_name='R1', outserv=outserv, ntrcn=ntrcn)])
    assert cargas.reguladores_sin_actuar(app) == dice and ldf.iopt_at == iopt_at, 'mirar no cambia nada'
    assert cargas.reguladores_al_dia(app) == dice and ldf.iopt_at == queda


def test_el_caso_reutilizado_recibe_las_obras_que_gano_su_origen(pide, monkeypatch):
    """118:RF-89 — el año se creó antes que la obra: al repetir, su «Con proyecto» la tiene activa, a una hora en que su
    etapa se aplica, y se dice; «Sin proyecto» no la recibe y una tercera vez no suma nada."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    assert pide.ejecutar(app, _plan_pide(anios=[4]))[1] == 0
    antes = _objetos(app, 'PIDE')
    con = casos_pf.caso(app, 'con')
    con.Activate()
    hora = con.iStudyTime + 5000
    obra = app.carpetas['scheme'].CreateObject('IntScheme', 'Obra_terna_F1')
    obra.NewStage('Etapa_obra', hora - 10, 1)
    [etapa] = obra.GetContents('*.IntSstage')
    con.iStudyTime = hora
    del_anio = antes[('Año 04', 'Con proyecto')]
    assert del_anio.iStudyTime < etapa.tAcTime, 'como en Nasca: la etapa quedaba después de la hora del caso'
    informe, rc = pide.ejecutar(app, _plan_pide(anios=[4]))
    assert rc == 0, informe
    casos = informe['anios'][0]['casos']
    assert casos['con']['variaciones_sumadas'] == ['Obra_terna_F1'] and 'variaciones_sumadas' not in casos['sin']
    assert _objetos(app, 'PIDE') == antes, 'el mismo caso, sin duplicar'
    assert del_anio.iStudyTime >= etapa.tAcTime
    del_anio.Activate()
    assert 'Obra_terna_F1' in {v.loc_name for v in app.GetActiveNetworkVariations()}
    antes[('Año 04', 'Sin proyecto')].Activate()
    assert 'Obra_terna_F1' not in {v.loc_name for v in app.GetActiveNetworkVariations()}
    otra, rc = pide.ejecutar(app, _plan_pide(anios=[4]))
    assert rc == 0 and 'variaciones_sumadas' not in otra['anios'][0]['casos']['con']


def _anio(app, n):
    return {c.loc_name: c for (a, _n), c in _objetos(app, 'PIDE').items() if a == f'Año {n:02d}'}


def _variaciones_de(app, caso):
    caso.Activate()
    return {v.loc_name for v in app.GetActiveNetworkVariations()}


def _con_cargas_nuevas(app, casos_pf):
    """El «Cargas nuevas» del proyecto, copia de «Sin proyecto», para que cada año tenga sus tres casos."""
    carpeta = app.carpetas['study']
    copia = carpeta.AddCopy(casos_pf.caso(app, 'sin'), casos_pf.nombre_cargas_nuevas(None))
    copia.desc = []
    return copia


def test_cada_anio_parte_del_con_proyecto_del_anterior(pide, monkeypatch):
    """118:RF-90 — la obra puesta en «Con proyecto» del año 01 pasa a los dos casos del 02 y del 03, en orden; no vuelve
    hacia atrás, y la demanda de cada año queda como estaba."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    _con_cargas_nuevas(app, casos_pf)
    assert pide.ejecutar(app, _plan_pide(anios=[1, 2, 3]))[1] == 0
    assert set(_anio(app, 2)) == {'Sin proyecto', 'Cargas nuevas', 'Con proyecto'}
    con_1 = _anio(app, 1)['Con proyecto']
    con_1.Activate()
    obra = app.carpetas['scheme'].CreateObject('IntScheme', 'Obra_seccion_F1')
    obra.NewStage('Etapa_obra', con_1.iStudyTime - 10, 1)
    antes = {c.loc_name: c.scale0 for c in app.proyecto.GetContents('*.ElmLod', 1)}
    for n, anterior in ((2, 'PIDE/Año 01'), (3, 'PIDE/Año 02')):
        informe, rc = pide.ejecutar(app, {'project': _plan_pide()['project'], 'modo': 'encadenar', 'anterior': anterior,
                                          'casos_de_anio': f'PIDE/Año {n:02d}'})
        assert rc == 0, informe
        assert informe['casos']['Cargas nuevas']['variaciones_sumadas'] == ['Obra_seccion_F1']
        assert informe['casos']['Con proyecto']['converge']
    for n in (2, 3):
        for nombre in ('Cargas nuevas', 'Con proyecto'):
            assert 'Obra_seccion_F1' in _variaciones_de(app, _anio(app, n)[nombre]), (n, nombre)
    assert 'Obra_seccion_F1' not in _variaciones_de(app, _anio(app, 1)['Cargas nuevas'])
    assert 'Obra_seccion_F1' not in _variaciones_de(app, casos_pf.caso(app, 'con'))
    con_1.Activate()
    assert {c.loc_name: c.scale0 for c in app.proyecto.GetContents('*.ElmLod', 1)} == antes


def test_sin_los_casos_del_anio_se_dice_y_no_se_toca_nada(pide, monkeypatch):
    """118:RF-90 — un año sin sus casos no se inventa."""
    app, _casos_pf = _proyecto_pide(monkeypatch)
    informe, rc = pide.ejecutar(app, {'project': _plan_pide()['project'], 'modo': 'encadenar', 'anterior': '',
                                      'casos_de_anio': 'PIDE/Año 09'})
    assert rc == 2 and 'PIDE/Año 09' in informe['error']


def test_las_obras_de_un_anio_usan_sus_casos(monkeypatch):
    """118:RF-90 — con ``casos_de_anio`` el plan de obras trabaja en «Con proyecto» de ese año y lo compara con su
    «Cargas nuevas»; sin él, en los del proyecto."""
    app, casos_pf = _proyecto_pide(monkeypatch)
    raiz = app.carpetas['study'].CreateObject('IntFolder', 'PIDE').CreateObject('IntFolder', 'Año 04')
    obras = cargar_herramienta('obras_pf.py', 'obras_pf_118r', tools_en_path=True)
    cargas, con = (raiz.CreateObject('IntCase', n) for n in ('Cargas nuevas', 'Con proyecto'))
    del_anio = obras.casos_del_plan(app, {'casos_de_anio': 'PIDE/Año 04'})
    assert del_anio['sin'] is cargas and del_anio['con'] is con
    assert obras.casos_del_plan(app, {}) == casos_pf.casos_del_proyecto(app)
    assert 'con' not in obras.casos_del_plan(app, {'casos_de_anio': 'PIDE/Año 09'}), 'nunca el del proyecto en su lugar'


def test_la_cadena_pone_obras_solo_donde_no_se_cumple(monkeypatch):
    """118:RF-90, RF-91 — los años en orden, cada uno desde el anterior; la escalera mira solo el caso del año y el
    contexto vuelve a los casos del proyecto, también si falla."""
    from convertersmartgrid.presentacion.web import services as sv

    llamadas = []
    monkeypatch.setattr(sv, 'native_action_context', lambda *_a: {'feeders': ['F1', 'F2', 'F1 + F2']})
    monkeypatch.setattr(sv, 'ajuste_aplicado_en_disco', lambda *_a: {})
    monkeypatch.setattr(sv, '_cargas_nuevas_aplicadas', lambda *_a: [{'variacion': 'Carga_A'}])
    monkeypatch.setattr(sv, 'carpeta_de', lambda *_a: None)

    def guion(_ws, _ctx, _script, plan, **_k):
        assert plan['feeders'] == ['F1', 'F2', 'F1 + F2'], 'el guion exige la lista firmada del contexto'
        llamadas.append(('encadenar', plan['anterior'], plan['casos_de_anio'], sv.CASOS_DE_ANIO.get()))
        return 0, {'casos': {}}, None

    def escalera(_ws, _ctx, _p, feeders, activas, memo, _op):
        assert feeders == ['F1', 'F2'], 'el grupo vinculado no es un alimentador de DIgSILENT'
        assert memo.get(('comun',)) == (1 if len(llamadas) > 2 else None) and 'medidas_por_variante' not in memo
        memo[('comun',)], memo['medidas_por_variante'] = 1, {'x': 1}
        llamadas.append(('escalera', sv.CASOS_DE_ANIO.get(), tuple(activas)))
        return {'F1': {'resumen': {'elegida': 'banco', 'cumple': True}, 'escalera': None}}

    monkeypatch.setattr(sv, '_guion_pf', guion)
    monkeypatch.setattr(sv, '_escalera_sin_cargas', escalera)
    ctx = NS(check_cancel=lambda: None, log=lambda _t: None)
    r = sv.pide_encadenado(NS(), ctx, 'P', [8, 4, 0])
    assert llamadas == [('encadenar', '', 'PIDE/Año 04', ''), ('escalera', 'PIDE/Año 04', ('Carga_A',)),
                        ('encadenar', 'PIDE/Año 04', 'PIDE/Año 08', ''), ('escalera', 'PIDE/Año 08', ('Carga_A',))]
    assert [a['obras'] for a in r['anios']] == [{'F1': 'banco'}] * 2 and sv.CASOS_DE_ANIO.get() == ''
    monkeypatch.setattr(sv, '_escalera_sin_cargas', lambda *_a: (_ for _ in ()).throw(RuntimeError('corte')))
    with pytest.raises(RuntimeError):
        sv.pide_encadenado(NS(), ctx, 'P', [4])
    assert sv.CASOS_DE_ANIO.get() == ''
    with pytest.raises(sv.UserError):
        sv.pide_encadenado(NS(), ctx, 'P', [0])


def test_la_cadena_no_sube_la_escalera_de_un_alimentador_fuera_de_servicio(monkeypatch):
    """118:RF-91 — el alimentador sin medición de cabecera válida (fuera de servicio) no entra en la escalera ni en
    «siguen fuera de norma»: se dice aparte."""
    from convertersmartgrid.adaptadores import entradas_calibracion as ec
    from convertersmartgrid.presentacion.web import services as sv

    monkeypatch.setattr(sv, 'native_action_context', lambda *_a: {'feeders': ['F1', 'F2']})
    monkeypatch.setattr(sv, 'ajuste_aplicado_en_disco', lambda *_a: {})
    monkeypatch.setattr(sv, '_cargas_nuevas_aplicadas', lambda *_a: [])
    monkeypatch.setattr(sv, 'carpeta_de', lambda *_a: None)
    monkeypatch.setattr(ec, 'fuera_de_servicio_anterior', lambda *_a: {'F2': 'sin medición'})
    monkeypatch.setattr(sv, '_guion_pf', lambda *_a, **_k: (0, {'casos': {}}, None))
    vistos = []

    def escalera(_ws, _ctx, _p, feeders, *_a):
        vistos.append(list(feeders))
        return {f: {'resumen': {'cumple': True}} for f in feeders}

    monkeypatch.setattr(sv, '_escalera_sin_cargas', escalera)
    lineas = []
    r = sv.pide_encadenado(NS(), NS(check_cancel=lambda: None, log=lineas.append), 'P', [1])
    planes = []
    monkeypatch.setattr(sv, '_guion_pf', lambda _w, _c, _s, plan, **_k: (planes.append(plan['anterior']), (0, {}, None))[1])
    sv.pide_encadenado(NS(), NS(check_cancel=lambda: None, log=lineas.append), 'P', [8, 12], desde_anio=4)
    assert planes == ['PIDE/Año 04', 'PIDE/Año 08'], 'retomar parte del año ya encadenado'
    assert vistos == [['F1']] * 3 and r['anios'][0]['sin_cumplir'] == [] and r['fuera_de_servicio'] == {'F2': 'sin medición'}
    assert any('F2 (sin medición)' in x for x in lineas)


def test_la_obra_de_un_anio_no_se_reclama_en_con_proyecto():
    """118:RF-90 — la confirmación de «Con proyecto» no da por perdida una obra que solo está en los casos de su año."""
    from convertersmartgrid.presentacion.web import services as sv

    obra = {'project': 'P', 'variacion': 'Obra_terna_F1', 'origen': 'escalera', 'obra': {'alimentador': 'F1'}}
    ws = NS(obras_aplicadas=[obra])
    assert sv._obras_que_faltan(ws, ['F1'], []) == {'F1': ['Obra_terna_F1']} and sv._registros_de(ws, 'P', 'F1') == [obra]
    ws.obras_aplicadas = [{**obra, 'eleccion': {'casos_de_anio': 'PIDE/Año 04'}}]
    assert sv._obras_que_faltan(ws, ['F1'], []) == {} and sv._registros_de(ws, 'P', 'F1') == []

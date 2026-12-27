"""Spec 107 — las tomas automáticas en el motor abierto del PIT (107:RF-251)."""
from __future__ import annotations

import pytest

from convertersmartgrid.adaptadores.pit.diagnostico import _alcanzable
from convertersmartgrid.adaptadores.pit.red_pandapower import calcular
from convertersmartgrid.aplicacion.pit.red_area import RedArea, escribir_libro_red, leer_libro_red
from test_pit_pf_guion import Obj, _AppTransmision, _red_t, guion


def _red(largo_km=60.0, **trafo) -> RedArea:
    """Una SET de 60/10 kV al final de una línea: la toma está en alta, ±10 escalones de 1 %."""
    base = {'id': 'T', 'tipo': 'trafo2', 'hv': 'B60', 'lv': 'B10', 'sn_mva': 25.0, 'vn_hv_kv': 60.0, 'vn_lv_kv': 10.0,
            'vkr_percent': 0.5, 'vk_percent': 10.0, 'pfe_kw': 10.0, 'i0_percent': 0.1, 'tap_side': 'hv', 'tap_pos': 0,
            'tap_neutral': 0, 'tap_min': -10, 'tap_max': 10, 'tap_step_percent': 1.0}
    return RedArea('A', {
        'barra': [{'id': 'S', 'tipo': 'barra', 'kv': 60.0}, {'id': 'B60', 'tipo': 'barra', 'kv': 60.0},
                  {'id': 'B10', 'tipo': 'barra', 'kv': 10.0}],
        'red_externa': [{'id': 'G', 'tipo': 'red_externa', 'barra': 'S', 'vm_pu': 1.0, 'tipo_barra': 'SL'}],
        'linea': [{'id': 'L', 'tipo': 'linea', 'desde': 'S', 'hasta': 'B60', 'longitud_km': largo_km, 'kv': 60.0,
                   'r_ohm_per_km': 0.2, 'x_ohm_per_km': 0.45, 'c_nf_per_km': 9.0, 'max_i_ka': 0.6, 'f_hz': 60.0}],
        'trafo2': [{**base, **trafo}]})


BANDA = {'reg_lado': 'lv', 'reg_vm_min_pu': 0.99, 'reg_vm_max_pu': 1.01}
CARGA = {'B10': (12.0, 4.0)}


def test_107_rf251_la_toma_automatica_lleva_su_barra_a_la_banda():
    fija = calcular(_red(), CARGA)
    movil = calcular(_red(**BANDA), CARGA)
    assert fija.converge and fija.tensiones_pu['B10'] < 0.95 and fija.tomas == {'T': 0.0}
    assert movil.converge and 0.99 <= movil.tensiones_pu['B10'] <= 1.01
    assert movil.tomas['T'] < 0 and movil.tomas['T'] == int(movil.tomas['T'])
    # La misma posición puesta a mano da el mismo flujo: el control solo mueve la toma.
    puesta = calcular(_red(tap_pos=movil.tomas['T']), CARGA)
    assert puesta.tensiones_pu['B10'] == pytest.approx(movil.tensiones_pu['B10'], abs=1e-6)


def test_107_rf251_en_su_limite_se_queda_y_la_tension_sigue_baja():
    r = calcular(_red(tap_min=-2, **BANDA), CARGA)
    assert r.converge and r.tomas['T'] == -2 and r.tensiones_pu['B10'] < 0.99


def test_107_rf251_con_el_escalon_negativo_o_la_toma_en_baja_va_hacia_el_otro_lado():
    negativo = calcular(_red(**{**BANDA, 'tap_step_percent': -1.0, 'tap_min': -15, 'tap_max': 15}), CARGA)
    en_baja = calcular(_red(**{**BANDA, 'tap_side': 'lv', 'tap_min': -15, 'tap_max': 15}), CARGA)
    for r in (negativo, en_baja):
        assert r.converge and r.tomas['T'] > 0 and 0.99 <= r.tensiones_pu['B10'] <= 1.01


def test_107_rf251_una_banda_menor_que_el_escalon_no_da_vueltas_sin_fin_y_se_avisa():
    r = calcular(_red(reg_lado='lv', reg_vm_min_pu=1.0, reg_vm_max_pu=1.0001, tap_step_percent=2.5, tap_min=-9,
                      tap_max=9), CARGA)
    assert r.converge and abs(r.tensiones_pu['B10'] - 1.0) < 0.03 and 'menor que su escalón' in r.mensaje


def test_107_rf251_lo_que_no_se_puede_regular_queda_fijo_y_se_dice():
    sin_banda = calcular(_red(reg_lado='lv'), CARGA)
    remota = calcular(_red(**BANDA, reg_barra='X'), CARGA)
    assert sin_banda.tomas == remota.tomas == {'T': 0.0}
    assert 'reg_vm_min_pu' in sin_banda.mensaje and 'la barra X' in remota.mensaje


def test_107_rf251_una_red_que_solo_se_sostiene_con_las_tomas_movidas_tiene_solucion():
    """Se busca la carga que la toma fija no aguanta y la automática sí: antes ese año salía «no converge»."""
    solo_movil = [p for p in range(12, 40) if not calcular(_red(100.0), {'B10': (p, 0.4 * p)}).converge
                  and calcular(_red(100.0, **{**BANDA, 'tap_min': -20}), {'B10': (p, 0.4 * p)}).converge]
    assert solo_movil


def test_107_rf251_el_diagnostico_no_cuenta_dos_veces_la_toma_ya_movida():
    tomas = {'tap_side': 'hv', 'tap_min': -10, 'tap_max': 10, 'tap_neutral': 0, 'tap_step_percent': 1.0}
    assert _alcanzable(1.0, tomas, 'lv', -10)[1] == pytest.approx(1.0)
    assert _alcanzable(0.9, tomas, 'lv')[1] == pytest.approx(1.0)


def test_107_rf251_la_regulacion_va_y_vuelve_del_libro(tmp_path):
    red = _red(**BANDA)
    ruta = tmp_path / 'red.xlsx'
    escribir_libro_red([{'nombre': e['id'], **e} for t in red.elementos.values() for e in t], ruta)
    leido = next(e for e in leer_libro_red(ruta, {}) if e['id'] == 'T')
    assert {k: leido[k] for k in BANDA} == BANDA


def _app_con_control(**control):
    app = _AppTransmision()
    tipo = Obj(None, 'TypTr2', 't', strn=100.0, utrn_h=220.0, utrn_l=60.0, uktr=12.0, pcutr=300.0, pfe=50.0, curmg=0.1,
               dutap=1.0, nntap0=0, ntpmn=-9, ntpmx=9, tap_side=0)
    for tr in app.objetos['*.ElmTr2']:
        for k, v in {'typ_id': tipo, 'nntap': 0, 'c:nntap': -3, 'usetp': 1.0, 'usp_low': 0.985, 'usp_up': 1.015,
                     't2ldc': 1, 'i_cont': 0, **control}.items():
            object.__setattr__(tr, k, v)
    return app


def test_107_rf251_el_exportador_lee_el_control_de_la_toma():
    t = _red_t(_app_con_control(ntrcn=1)).de_tipo('trafo2')[0]
    assert (t['reg_lado'], t['reg_vm_min_pu'], t['reg_vm_max_pu'], t['tap_pos']) == ('lv', 0.985, 1.015, -3)
    continua = _red_t(_app_con_control(ntrcn=1, i_cont=1)).de_tipo('trafo2')[0]
    assert (continua['reg_vm_min_pu'], continua['reg_vm_max_pu']) == pytest.approx((0.995, 1.005))
    for sin in ({'ntrcn': 0}, {'ntrcn': 1, 'imldc': 'Q'}, {'ntrcn': 1, 't2ldc': 2}):
        fija = _red_t(_app_con_control(**sin)).de_tipo('trafo2')[0]
        assert 'reg_lado' not in fija and fija['tap_pos'] == 0


def test_107_rf251_el_trafo_de_tres_devanados_lee_su_lado_y_su_toma():
    toma = {'tap_side': 'hv', 'tap_step_percent': 1.0}
    tr = Obj(None, 'ElmTr3', 'T3', None, ntrcn=1, ictrlside=0, t3ldc=1, usp_low=0.99, usp_up=1.01, **{'c:n3tap_h': 4})
    r = guion._regulacion_de_la_toma(tr, toma, tres=True)
    assert (r['reg_lado'], r['tap_pos']) == ('mv', 4)
    object.__setattr__(tr, 'ictrlside', 1)
    assert guion._regulacion_de_la_toma(tr, toma, tres=True) == {}


def test_107_rf301_si_mover_las_tomas_no_converge_se_sigue_desde_la_ultima_solucion(monkeypatch):
    """107:RF-301 — el primer movimiento falla: no se recalcula desde cero (podía caer en la tensión baja), se vuelve a la
    solución de antes y se sigue de una en una hasta la misma posición y tensión que sin el fallo."""
    import pandapower as pp
    red, original, arranques = _red(**BANDA), pp.runpp, []
    limpio = calcular(red, CARGA)

    def runpp(net, *a, init='auto', **k):
        arranques.append(init)
        if len(arranques) == 2:
            net.res_bus['vm_pu'] = 0.5                   # lo que deja un Newton que no llegó
            raise pp.LoadflowNotConverged('prueba')
        return original(net, *a, init=init, **k)
    monkeypatch.setattr(pp, 'runpp', runpp)
    r = calcular(red, CARGA)
    assert arranques[0] == 'auto' and set(arranques[1:]) == {'results'} and len(arranques) > 3
    assert r.converge and 0.99 <= r.tensiones_pu['B10'] <= 1.01
    assert abs(r.tomas['T'] - limpio.tomas['T']) <= 1


def test_107_rf320_una_toma_que_salta_a_la_tension_baja_se_deshace(monkeypatch):
    """107:RF-320 — el flujo «converge» en la solución de tensión baja al mover la toma: se vuelve a la de antes y se sigue."""
    import pandapower as pp
    red, original, veces = _red(**BANDA), pp.runpp, []
    limpio = calcular(red, CARGA)

    def runpp(net, *a, **k):
        veces.append(1)
        original(net, *a, **k)
        if len(veces) == 2:
            net.res_bus['vm_pu'] = 0.5                   # la otra solución: converge y no es la de la red
    monkeypatch.setattr(pp, 'runpp', runpp)
    r = calcular(red, CARGA)
    assert r.converge and 0.99 <= r.tensiones_pu['B10'] <= 1.01 and abs(r.tomas['T'] - limpio.tomas['T']) <= 1


def test_107_rf320_la_demanda_sube_en_pasos_menores_antes_de_decir_que_no_converge(monkeypatch):
    """107:RF-320 — un flujo que no admite de golpe más de un 15 % de carga llega a la demanda entera; el que no pasa del 90 %, no."""
    import pandapower as pp
    red, original = _red(**BANDA), pp.runpp

    def con(tope, salto):
        hecho = [0.5]

        def runpp(net, *a, **k):
            f = float(net.load.p_mw.sum()) / CARGA['B10'][0]
            if f > hecho[0] + salto + 1e-9 or f > tope:
                raise pp.LoadflowNotConverged('prueba')
            hecho[0] = f
            return original(net, *a, **k)
        monkeypatch.setattr(pp, 'runpp', runpp)
        return calcular(red, CARGA)
    assert con(1.0, 0.15).converge
    assert not con(0.9, 0.15).converge


def test_107_rf326_si_a_media_carga_no_arranca_con_los_bancos_enteros_se_llevan_con_la_carga(monkeypatch):
    """El 26-12, el tercer banco de una barra dejaba la red «sin converger»: a media carga y con toda la compensación
    puesta el flujo no arrancaba, y la escalera descartaba el banco. Se imita ese arranque."""
    import pandapower as pp
    red = _red(**BANDA)
    red.elementos['compensacion'] = [{'id': 'Q', 'tipo': 'compensacion', 'barra': 'B10', 'q_mvar': 3.0}]
    directo, runpp, bancos = calcular(red, CARGA), pp.runpp, []

    def arranque_dificil(net, **k):
        bancos.append(float(net.shunt.q_mvar.sum()))
        if k.get('init') == 'auto' and bancos[-1] <= -3.0:
            raise pp.LoadflowNotConverged('sin arranque')
        return runpp(net, **k)
    monkeypatch.setattr(pp, 'runpp', arranque_dificil)
    r = calcular(red, CARGA)
    assert directo.converge and r.converge and bancos[-1] == -3.0          # acaba con la compensación entera
    assert -1.5 in bancos and 0.99 <= r.tensiones_pu['B10'] <= 1.01
    red.elementos['compensacion'] = []
    monkeypatch.setattr(pp, 'runpp', lambda net, **k: (_ for _ in ()).throw(pp.LoadflowNotConverged('nunca')))
    assert not calcular(red, CARGA).converge                                # sin bancos no hay otro camino

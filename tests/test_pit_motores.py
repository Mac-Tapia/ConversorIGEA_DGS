"""Spec 107 T6 y T70 a T72 — la red del área en pandapower y la matriz estudio × motor (107:RF-3, 107:RF-5, 107:RF-61
a RF-64)."""
from __future__ import annotations

import pytest

from datos_pit import perfil_a, perfil_b

from convertersmartgrid.dominio.pit.ambito import PitError, areas_del_perfil, reunir
from convertersmartgrid.adaptadores.pit.motores import ESTUDIOS, capacidad, ejecutar, elegir_motor
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito

SEMILLAS = (4, 23)


def _red_y_cargas(caso):
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    anio = caso['anios'][0]
    alim_set = {a: s for s, alims in area.set_alimentadores.items() for a in alims}
    cargas: dict[str, list[float]] = {}
    barras = red.barras_de_carga()
    for f in caso['proyeccion']:
        if f['anio_calendario'] == anio:
            p, q = cargas.setdefault(barras[alim_set[f['alimentador']]], [0.0, 0.0])
            cargas[barras[alim_set[f['alimentador']]]] = [p + f['p_kw'] / 1000, q + f['q_kvar'] / 1000]
    return red, {b: tuple(v) for b, v in cargas.items()}


@pytest.mark.parametrize('fabrica', (perfil_a, perfil_b), ids=('A', 'B'))
@pytest.mark.parametrize('seed', SEMILLAS)
def test_flujo_converge_con_pandapower_y_nombra_su_motor(fabrica, seed):
    """107:RF-3 — el flujo de los dos perfiles converge con el motor abierto; el resultado dice su motor."""
    red, cargas = _red_y_cargas(fabrica(seed))
    r = ejecutar('flujo', red, cargas)
    assert r['motor'] == 'abierto' and r['disponible']
    flujo = r['resultado']
    assert flujo.converge and flujo.motor == 'abierto' and flujo.p_sin_servir_mw == 0
    assert all(0.85 < v < 1.15 for v in flujo.tensiones_pu.values())
    assert set(flujo.cargabilidad_pct) == {e['id'] for t in ('linea', 'trafo2', 'trafo3') for e in red.de_tipo(t)}
    assert flujo.perdidas_mw > 0


@pytest.mark.parametrize('seed', SEMILLAS)
def test_tres_devanados_y_compensacion_del_perfil_b(seed):
    """107:RF-3 — el transformador de tres devanados se carga, y el banco capacitivo sube la tensión de su barra."""
    caso = perfil_b(seed)
    red, cargas = _red_y_cargas(caso)
    con = ejecutar('tension', red, cargas)['resultado']
    q = red.de_tipo('compensacion')[0]
    sin = ejecutar('tension', red, cargas, fuera=[q['id']])['resultado']
    assert con.cargabilidad_pct[caso['pistas']['trafo3']] > 0
    assert con.tensiones_pu[q['barra']] > sin.tensiones_pu[q['barra']]


@pytest.mark.parametrize('seed', SEMILLAS)
def test_contingencia_de_la_radial_deja_carga_sin_servir(seed):
    """107:RF-3 — sin la línea radial, la SET que cuelga de ella queda sin tensión y su carga sin servir."""
    caso = perfil_b(seed)
    red, cargas = _red_y_cargas(caso)
    r = ejecutar('n_1', red, cargas, fuera=[caso['pistas']['radial']])['resultado']
    assert r.converge and r.p_sin_servir_mw > 0 and r.sin_tension
    anillo = ejecutar('n_1', red, cargas, fuera=[caso['pistas']['anillo'][0]])['resultado']
    assert anillo.converge and anillo.p_sin_servir_mw == 0


def test_sin_licencia_cortocircuito_y_comrel3_no_disponibles():
    """107:RF-5 — lo que el motor abierto no calcula se dice: no se inventa."""
    red, cargas = _red_y_cargas(perfil_a(1))
    cc = ejecutar('cortocircuito', red, cargas)
    assert cc['disponible'] is False and 'no disponible con el motor abierto' in cc['texto']
    # 107:RF-62: sin la potencia de cortocircuito de la red externa, nombra lo que falta.
    assert cc['falta'] and all('s_sc_max_mva' in f for f in cc['falta'])
    assert all(g['id'] in ' '.join(cc['falta']) for g in red.de_tipo('red_externa'))
    conf = capacidad('abierto', 'confiabilidad')
    assert conf.alcance == 'reducido' and 'ComRel3' in conf.texto and 'no disponible con el motor abierto' in conf.texto
    assert all(capacidad('digsilent', e).alcance == 'completo' for e in ESTUDIOS if e != 'flujo_desequilibrado')


# ----------------------------------------------------------------- 107:RF-61 a RF-64, el motor abierto por capacidad
# Orden del usuario (2026-12-06): «los motores de código abierto no están operativos y se supone que ellos también
# calculan». Plan Maestro §6: pandapower para el cortocircuito IEC 60909, OpenDSS para la distribución por fases.

def _red_iec(rx=0.1):
    """Red de 110/20 kV: red externa de 1 000 MVA, transformador de 40 MVA (uk 12 %, ukr 0,5 %) y 5 km de línea."""
    from convertersmartgrid.aplicacion.pit.red_area import RedArea

    externa = {'id': 'RE', 'tipo': 'red_externa', 'barra': 'AT', 'vm_pu': 1.0, 's_sc_max_mva': 1000.0}
    if rx is not None:
        externa['rx_max'] = rx
    return RedArea('A1', elementos={
        'barra': [{'id': 'AT', 'tipo': 'barra', 'kv': 110.0}, {'id': 'MT', 'tipo': 'barra', 'kv': 20.0},
                  {'id': 'FIN', 'tipo': 'barra', 'kv': 20.0}],
        'red_externa': [externa],
        'trafo2': [{'id': 'T1', 'tipo': 'trafo2', 'hv': 'AT', 'lv': 'MT', 'sn_mva': 40.0, 'vn_hv_kv': 110.0,
                    'vn_lv_kv': 20.0, 'vk_percent': 12.0, 'vkr_percent': 0.5, 'pfe_kw': 0.0, 'i0_percent': 0.0}],
        'linea': [{'id': 'L1', 'tipo': 'linea', 'desde': 'MT', 'hasta': 'FIN', 'longitud_km': 5.0, 'r_ohm_per_km': 0.2,
                   'x_ohm_per_km': 0.35, 'c_nf_per_km': 0.0, 'max_i_ka': 0.5}]})


def _iec_a_mano():
    """Ik″ máxima trifásica por las fórmulas de IEC 60909-0:2016 (ec. 10, ec. 7, ec. 12a, ec. 29 y §6.2), sin pandapower."""
    import math

    c = 1.1                                               # cmax para Un > 1 kV (tabla 1)
    zq = c * 110.0 ** 2 / 1000.0                          # ec. 10, en 110 kV
    xq = zq / math.sqrt(1.0 + 0.1 ** 2)                   # §6.2: RQ = 0,1·XQ (XQ = 0,995·ZQ)
    zq_110 = complex(0.1 * xq, xq)
    zq_20 = zq_110 * (20.0 / 110.0) ** 2
    zt = 0.12 * 20.0 ** 2 / 40.0                          # ec. 7, en 20 kV
    rt = 0.005 * 20.0 ** 2 / 40.0
    xt = math.sqrt(zt ** 2 - rt ** 2)
    kt = 0.95 * c / (1.0 + 0.6 * xt / (20.0 ** 2 / 40.0))   # ec. 12a
    zt_k = kt * complex(rt, xt)
    zl = complex(0.2, 0.35) * 5.0

    def ik(un, z):
        return c * un / (math.sqrt(3.0) * abs(z))                # ec. 29
    return {'AT': ik(110.0, zq_110), 'MT': ik(20.0, zq_20 + zt_k), 'FIN': ik(20.0, zq_20 + zt_k + zl)}


def test_107_rf61_cortocircuito_iec60909_con_pandapower_igual_que_la_norma_a_mano():
    """107:RF-61 — con la potencia de cortocircuito de la red externa, el motor abierto da la Ik″ máxima trifásica de cada
    barra (IEC 60909, pandapower) y coincide al 0,5 % con las fórmulas de la norma hechas a mano."""
    pytest.importorskip('pandapower')
    cap = capacidad('abierto', 'cortocircuito')
    assert cap.alcance == 'completo' and 'IEC 60909' in cap.texto
    r = ejecutar('cortocircuito', _red_iec(), {})
    assert r['disponible'] is True and r['motor'] == 'abierto', r
    cc = r['resultado']
    assert cc.motor == 'abierto' and 'IEC 60909' in cc.norma
    for barra, ik in _iec_a_mano().items():
        assert cc.ikss_ka[barra] == pytest.approx(ik, rel=0.005), barra
        un = 110.0 if barra == 'AT' else 20.0
        assert cc.skss_mva[barra] == pytest.approx(3 ** 0.5 * un * ik, rel=0.005), barra
    assert cc.ikss_ka['AT'] == pytest.approx(1000.0 / (3 ** 0.5 * 110.0), rel=0.005)
    assert not cc.avisos


def test_107_rf63_sin_r_entre_x_de_la_red_externa_usa_la_de_la_norma_y_lo_dice():
    """107:RF-63 — sin la R/X de la red externa, la de IEC 60909-0 §6.2 (RQ = 0,1·XQ), y se avisa."""
    pytest.importorskip('pandapower')
    r = ejecutar('cortocircuito', _red_iec(rx=None), {})
    cc = r['resultado']
    assert cc.ikss_ka['FIN'] == pytest.approx(_iec_a_mano()['FIN'], rel=0.005)
    assert any('RE' in a and '0,1' in a for a in cc.avisos)


def test_107_rf64_la_matriz_declara_opendss_para_el_flujo_desequilibrado():
    """107:RF-64 — la matriz del PIT declara el flujo desequilibrado: la red de transmisión del área no trae fases ni
    secuencia cero, y el motor abierto por fases es OpenDSS, el del gemelo de distribución."""
    assert 'flujo_desequilibrado' in ESTUDIOS
    abierto = capacidad('abierto', 'flujo_desequilibrado')
    assert abierto.alcance == 'no_disponible' and 'OpenDSS' in abierto.texto
    assert capacidad('digsilent', 'flujo_desequilibrado').alcance == 'no_disponible'
    r = ejecutar('flujo_desequilibrado', _red_iec(), {})
    assert r['disponible'] is False and 'OpenDSS' in r['texto']


def test_eleccion_del_motor():
    """107:RF-5 — el abierto por defecto, DIgSILENT si hay licencia; pedirlo sin ella es un error."""
    assert elegir_motor(None, licencia=False) == 'abierto'
    assert elegir_motor(None, licencia=True) == 'abierto'
    assert elegir_motor('digsilent', licencia=True) == 'digsilent'
    with pytest.raises(PitError, match='no está disponible'):  # 107:RF-23: disponible, no licencia
        elegir_motor('digsilent', licencia=False)


# ----------------------------------------------------------------- 107:RF-238, T73: las máquinas en el cortocircuito
def _red_maquina(**extra):
    """Una máquina síncrona de 100 MVA y 10,5 kV (x″d 0,2, R 0,005, cos φ 0,85) en su barra, sin red externa: la
    referencia del flujo es la máquina, como en la copia de transmisión del 09-12."""
    from convertersmartgrid.aplicacion.pit.red_area import RedArea

    maquina = {'id': 'G1', 'tipo': 'maquina_cc', 'clase': 'sincrona', 'barra': 'B', 'sn_mva': 100.0, 'vn_kv': 10.5,
               'xdss_pu': 0.2, 'rdss_pu': 0.005, 'cos_phi': 0.85, **extra}
    return RedArea('A1', elementos={
        'barra': [{'id': 'B', 'tipo': 'barra', 'kv': 10.5}],
        'red_externa': [{'id': 'G1', 'tipo': 'red_externa', 'barra': 'B', 'vm_pu': 1.0, 'tipo_barra': 'SL',
                         'maquina_referencia': True}],
        'maquina_cc': [maquina]})


def test_107_rf238_la_maquina_sincrona_aporta_con_su_reactancia_subtransitoria():
    """107:RF-238 — una máquina síncrona sin red externa con S″k da su Ik″ según IEC 60909-0 (ec. 17 y 18, K_G) y no
    pide la S″k de la red externa que la representa en el flujo."""
    pytest.importorskip('pandapower')
    import math

    from convertersmartgrid.adaptadores.pit import red_pandapower as rp

    red = _red_maquina()
    assert rp.faltan_para_cortocircuito(red) == []
    cc = rp.cortocircuito(red)
    c, un, sn, xd, r = 1.1, 10.5, 100.0, 0.2, 0.005
    kg = c / (1.0 + xd * math.sin(math.acos(0.85)))           # ec. 18 con Un = UrG
    zg = kg * complex(r, xd) * un ** 2 / sn
    assert cc.ikss_ka['B'] == pytest.approx(c * un / (math.sqrt(3.0) * abs(zg)), rel=0.01)


def test_107_rf238_sin_reactancia_lo_nombra_y_el_svc_no_pide_potencia():
    """107:RF-238 — sin la x″d de una máquina, el cortocircuito nombra la máquina y el dato; un SVC exportado como red
    externa (``compensador``) no pide S″k."""
    from convertersmartgrid.adaptadores.pit import red_pandapower as rp

    red = _red_maquina(xdss_pu=None)
    red.elementos['red_externa'].append({'id': 'SVC', 'tipo': 'red_externa', 'barra': 'B', 'vm_pu': 1.0,
                                         'compensador': True})
    assert rp.faltan_para_cortocircuito(red) == ['G1: xdss_pu']


def test_107_rf238_comparacion_mide_en_las_barras_de_las_maquinas():
    """107:RF-238 — la comparación con ComShc cuenta las barras de las máquinas síncronas en el criterio del 5 %."""
    pytest.importorskip('pandapower')
    from convertersmartgrid.adaptadores.pit import red_pandapower as rp

    red = _red_maquina()
    cc = rp.cortocircuito(red)
    comp = rp.comparar_cortocircuito(cc, {'B': cc.ikss_ka['B'] * 1.02}, red)
    assert comp['barras_con_red_externa'] == 1 and comp['cumple'] is True
    assert rp.comparar_cortocircuito(cc, {'B': cc.ikss_ka['B'] * 1.2}, red)['cumple'] is False

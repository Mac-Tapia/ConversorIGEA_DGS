"""Spec 107, RF-286 a RF-290: la SET nueva de la escalera del PIT. Red y puntos sintéticos: ningún dato de una empresa."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

from convertersmartgrid.adaptadores.pit import escalera, obra_set_nueva
from convertersmartgrid.adaptadores.pit.alternativas import _inversion, aplicar
from convertersmartgrid.adaptadores.pit.red_pandapower import _con_traslados
from convertersmartgrid.aplicacion.modulos_estandar import AUXILIARES, CatalogoObras, ModuloDeObra
from convertersmartgrid.aplicacion.pit.red_area import RedArea
from convertersmartgrid.aplicacion.pit.sitio_set import cargas_por_sed, leer_carga_ubicada, segundo_sitio
from convertersmartgrid.dominio.pit import PitError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))

SETS = [{'nombre': 'Vieja', 'barra': 'V60', 'este': 0.0, 'norte': 0.0, 'fuente': 'x'},
        {'nombre': 'Fuente', 'barra': 'F60', 'este': -10000.0, 'norte': 0.0, 'fuente': 'x'}]


def _seds():
    """4 MW junto a la SET y 6 MW a 10 km al este, de dos alimentadores."""
    cerca = [{'sed': f'C{i}', 'alimentador': 'A1', 'set': 'Vieja', 'kv': 22.9, 'este': 100.0 * i, 'norte': 0.0, 'kw': 1000.0}
             for i in range(4)]
    return cerca + [{'sed': f'L{i}', 'alimentador': f'A{1 + i % 2}', 'set': 'Vieja', 'kv': 22.9, 'este': 10000.0 + 100 * i,
                     'norte': 0.0, 'kw': 1000.0} for i in range(6)]


def _catalogo(*sin):
    variantes = {'transformador': (('TP10', 60.0, 10.0), ('TP25', 60.0, 25.0)), 'terna': (('LT', 60.0, None),),
                 'celda_transformador': (('CT60', 60.0, None), ('CT23', 22.9, None)), 'celda_linea': (('CL60', 60.0, None),),
                 'celda_medicion': (('CM60', 60.0, None), ('CM23', 22.9, None)),
                 'celda_alimentador': (('CA23', 22.9, None),), 'set_comun': (('OC', None, None), ('SA', None, None))}
    v = {t: tuple(ModuloDeObra(t, c, 'transmision', kv=kv, sn_mva=sn) for c, kv, sn in xs)
         for t, xs in variantes.items() if t not in sin}
    return CatalogoObras({t: x[0] for t, x in v.items()}, {}, (), v)


def _red():
    comun = {'areas': ['X'], 'titular': 'T', 'en_area': 1}
    linea = {'tipo': 'linea', 'desde': 'F60', 'hasta': 'V60', 'kv': 60.0, 'r_ohm_per_km': .2, 'x_ohm_per_km': .4,
             'c_nf_per_km': 9.0, **comun}
    return RedArea('X', {
        'barra': [{'id': 'F60', 'tipo': 'barra', 'kv': 60.0, **comun}, {'id': 'V60', 'tipo': 'barra', 'kv': 60.0, **comun},
                  {'id': 'V23', 'tipo': 'barra', 'kv': 22.9, 'rol': 'carga', 'set': 'Vieja', **comun}],
        'red_externa': [{'id': 'E', 'tipo': 'red_externa', 'barra': 'F60', 'vm_pu': 1.0, 'tipo_barra': 'SL', **comun}],
        'linea': [{'id': 'l1', 'longitud_km': 12.0, 'max_i_ka': .3, **linea},
                  {'id': 'l2', 'longitud_km': 15.0, 'max_i_ka': .5, **linea}],
        'trafo2': [{'id': 't', 'tipo': 'trafo2', 'hv': 'V60', 'lv': 'V23', 'sn_mva': 12.0, 'vn_hv_kv': 60.0, 'vn_lv_kv': 22.9,
                    'vk_percent': 8.0, 'vkr_percent': .5, 'pfe_kw': 12.0, 'i0_percent': .1, **comun}]})


VIOL = {2030: [{'elemento': 't', 'magnitud': 'cargabilidad_pct', 'valor': 170.0, 'limite': 100.0, 'caso': 'base'}]}
DEMANDA = {2029: {'V23': (18.0, 6.0)}, 2030: {'V23': (19.0, 6.0)}}


def _plantear(red, viol=VIOL, catalogo=None, sets=SETS, seds=None):
    return obra_set_nueva.set_nueva(red, viol, catalogo or _catalogo(), {'sets': sets, 'seds': seds or _seds()}, DEMANDA, 1.0,
                                    escalera._lineas_que_alimentan)


def test_107_rf286_el_punto_baja_la_suma_de_potencia_por_distancia():
    """107:RF-286 — con la SET existente fija, la nueva cae en la carga lejana y toma solo las SED que le quedan más
    cerca; con toda la carga en la SET no hay segundo punto."""
    s = segundo_sitio(_seds(), (0.0, 0.0))
    assert 10000 <= s['este'] <= 10500 and abs(s['norte']) < 1
    assert s['fraccion'] == pytest.approx(0.6) and sorted(s['seds']) == [f'L{i}' for i in range(6)]
    assert s['alimentadores'] == ['A1', 'A2'] and s['baja'] > 0.9
    assert segundo_sitio([{**x, 'este': 0.0} for x in _seds()], (0.0, 0.0)) is None


def test_107_rf286_la_set_de_un_alimentador_es_la_de_su_cabecera(tmp_path):
    """107:RF-286 — por el punto de la cabecera y no por su código; lejos de toda SET no entra y se dice. Un fichero sin
    la fuente de un punto se rechaza."""
    a = {'nombre': 'Z9', 'kv': 10.0, 'cabecera': (30.0, 0.0), 'seds': {'S': (1.0, 2.0, 5.0), 'cero': (1.0, 2.0, 0.0)}}
    seds, avisos = cargas_por_sed([a, {**a, 'nombre': 'lejos', 'cabecera': (9000.0, 9000.0)}], SETS)
    assert [(s['sed'], s['set']) for s in seds] == [('S', 'Vieja')] and len(avisos) == 1 and 'lejos' in avisos[0]
    ruta = tmp_path / 'c.json'
    ruta.write_text(json.dumps({'sets': SETS, 'seds': seds}), encoding='utf-8')
    assert leer_carga_ubicada(ruta)['seds'] == seds
    ruta.write_text(json.dumps({'sets': [{**SETS[0], 'fuente': ''}], 'seds': seds}), encoding='utf-8')
    with pytest.raises(PitError, match='fuente'):
        leer_carga_ubicada(ruta)


def test_107_rf287_la_set_sale_de_la_fuente_con_su_linea_y_su_tamano():
    """107:RF-287 — la línea sale de la barra que hoy alimenta a la SET, con su recta por el desvío de la línea que ya
    existe (12 km para 10 de recta); el transformador es el menor que cubre la carga que toma en el peor año."""
    nombre, cambios, avisos = _plantear(_red())
    por = {c['elemento']['tipo']: c for c in cambios if c['elemento']['tipo'] != 'celda'}
    sitio = segundo_sitio(_seds(), (0.0, 0.0))
    assert nombre == 'Vieja' and por['linea']['elemento']['desde'] == 'F60'
    assert por['linea']['elemento']['longitud_km'] == pytest.approx((sitio['este'] + 10000) / 1000 * 1.2)
    assert por['linea']['costo']['cantidad'] == por['linea']['elemento']['longitud_km']
    assert 0.6 * math.hypot(19, 6) > 10 and por['trafo2']['costo']['codigo'] == 'TP25'
    assert por['linea']['elemento']['parametros_de'] == 'l1' and por['trafo2']['elemento']['parametros_de'] == 't'
    assert any('60%' in a and '25 MVA' in a for a in avisos)


def test_107_rf287_sin_un_dato_no_se_plantea_y_se_dice():
    """107:RF-287 — sin el punto de la fuente, la línea sale de la SET y se avisa; sin módulo o sin equipo del que tomar
    los parámetros no hay SET nueva; sin nada fuera de norma en la SET, o ya descargada, tampoco."""
    _n, cambios, avisos = _plantear(_red(), sets=SETS[:1])
    assert next(c for c in cambios if c['elemento']['tipo'] == 'linea')['elemento']['desde'] == 'V60'
    assert any('no tiene punto' in a for a in avisos)
    for falta in ('celda_medicion', 'set_comun', 'terna'):
        _n, cambios, avisos = _plantear(_red(), catalogo=_catalogo(falta))
        assert not cambios and avisos
    red = _red()
    red.elementos['trafo2'][0]['vn_lv_kv'] = 10.0
    assert not _plantear(red)[1]
    assert _plantear(_red(), viol={2030: [{**VIOL[2030][0], 'elemento': 'otro'}]}) is None
    red = _red()
    assert _plantear(aplicar(red, _plantear(red)[1])) is None


def test_107_rf288_el_traslado_mueve_la_demanda_sin_cambiar_el_total():
    """107:RF-288 — la parte pasa de una barra a la otra en la propia red, el flujo la ve y no se cobra como inversión."""
    pytest.importorskip('pandapower')
    from convertersmartgrid.adaptadores.pit.red_pandapower import calcular
    red = _red()
    cambios = _plantear(red)[1]
    nueva = aplicar(red, cambios)
    cargas = {'V23': (10.0, 4.0)}
    con = _con_traslados(nueva, cargas)
    assert con['V23'] == pytest.approx((4.0, 1.6)) and con['SET nueva Vieja/barra media'] == pytest.approx((6.0, 2.4))
    assert cargas == {'V23': (10.0, 4.0)} and _con_traslados(red, cargas) == cargas
    antes, despues = calcular(red, cargas), calcular(nueva, cargas)
    assert antes.converge and despues.converge
    assert despues.cargabilidad_pct['t'] < 0.5 * antes.cargabilidad_pct['t']
    motivos = _inversion([c for c in cambios if c.get('sin_inversion')], {})[2]
    assert motivos == [] and sum(bool(c.get('sin_inversion')) for c in cambios) == 3


def test_107_rf289_la_set_lleva_todos_sus_modulos_y_va_entera(monkeypatch):
    """107:RF-289 — dos celdas de línea, las de transformador y medición, una de alimentador por cada uno que toma y las
    comunes; la poda no le quita piezas."""
    cambios = _plantear(_red())[1]
    celdas = {c['costo']['codigo']: c['costo']['cantidad'] for c in cambios if c['elemento']['tipo'] == 'celda'}
    assert celdas == {'CL60': 2, 'CT60': 1, 'CT23': 1, 'CM60': 1, 'CM23': 1, 'CA23': 2, 'OC': 1, 'SA': 1}
    assert len({c['elemento']['id'] for c in cambios}) == len(cambios)
    assert not set(_catalogo().tipos) & set(AUXILIARES)
    medir = lambda r: {2030: [] if r.de_tipo('traslado') else VIOL[2030]}
    monkeypatch.setattr(escalera, '_paso', lambda *a: [])
    conj, _ = escalera.conjuntos(_red(), VIOL, _catalogo(), medir, _plantear)
    suyo = next(c for c in conj if 'SET nueva de Vieja' in c['nombre'])
    assert len(suyo['cambios']) == len(cambios) and suyo['escalones'] == ['set_nueva']
    assert not [c for c in escalera.conjuntos(_red(), VIOL, _catalogo(), medir)[0] if 'SET' in c['nombre']]


def test_107_rf290_ampliar_lleva_sus_celdas_y_salen_con_su_obra():
    """107:RF-290 — un transformador en paralelo lleva una celda por devanado y una terna, dos; si la obra sobra, salen con
    ella; sin su módulo se avisa y la obra se queda."""
    red, avisos = _red(), []
    t, li = red.de_tipo('trafo2')[0], red.de_tipo('linea')[0]
    codigos = lambda e, x, c=None: [y['costo']['codigo'] for y in obra_set_nueva.celdas_de(c or _catalogo(), e, x, avisos)]
    assert codigos('transformador', t) == ['CT60', 'CT23'] and codigos('terna', li) == ['CL60', 'CL60']
    assert codigos('compensacion', {'id': 'q', 'kv': 22.9}) == [] and avisos == []
    assert codigos('terna', li, _catalogo('celda_linea')) == [] and len(avisos) == 1
    paralelo = {**t, 'id': 't-PIT'}
    cambios = [{'accion': 'alta', 'elemento': paralelo}, {'accion': 'alta', 'elemento': {'id': 'q', 'tipo': 'compensacion'}},
               *({**c, 'obra': 't-PIT'} for c in obra_set_nueva.celdas_de(_catalogo(), 'transformador', paralelo, avisos))]
    quedan, retiradas = escalera._sin_sobrantes(red, cambios, lambda r: {2030: [] if r.de_tipo('compensacion') else VIOL[2030]})
    assert [c['elemento']['id'] for c in quedan] == ['q'] and retiradas == ['t-PIT']


def test_107_rf286_la_herramienta_toma_la_ultima_calibracion():
    """107:RF-286 — de varios proyectos, la calibración más reciente de cada alimentador; y el punto de una SET puede ser
    la cabecera de un alimentador suyo."""
    import pit_carga_ubicada as h
    c = {'viejo': {'A': {'nombre': 'la calibración del 2026-01-01 10:00', 'sed': {'S': [1, 0]}}},
         'nuevo': {'A': {'nombre': 'la calibración del 2026-02-01 10:00', 'sed': {'S': [2, 0]}}, 'B': {'sed': {}}}}
    u = h.ultima_calibracion(c)
    assert list(u) == ['A'] and u['A']['sed']['S'] == [2, 0]
    s = h.con_punto([{'nombre': 'V', 'barra': 'b', 'cabecera_de': 'A'}], [{'nombre': 'A', 'cabecera': (3.0, 4.0)}])
    assert (s[0]['este'], s[0]['norte']) == (3.0, 4.0) and 'cabecera de A' in s[0]['fuente']


def test_107_rf291_el_coym_de_un_equipo_de_media_de_la_set_va_por_el_primario():
    """107:RF-291 — el banco y las celdas de media que no son de alimentador toman el nivel del lado primario de su SET,
    con su aviso; la de alimentador, el de media; sin SET conocida sigue sin porcentaje."""
    from convertersmartgrid.adaptadores.pit.alternativas import _nivel_f205, _pct_del_elemento
    cuadro = {'porcentajes': {'costa': {'AT': 2.83, 'MT': 4.49}}, 'niveles': [
        {'nivel': 'AT', 'kv_desde': 30, 'kv_hasta': 138},
        {'nivel': 'MT', 'kv_desde': 1, 'kv_hasta': 30, 'hasta_incluido': True, 'solo': 'celda_alimentador_mt_en_set'}]}
    red, banco = _red(), {'id': 'q', 'tipo': 'compensacion', 'barra': 'V23', 'kv': 22.9, 'q_mvar': 2.5}
    pct = lambda e: _pct_del_elemento(cuadro, e, red, 'costa')
    assert pct(banco)[0] == 2.83 and '163-2021' in pct(banco)[3]
    assert pct({**banco, 'barra': 'otra'})[0] is None
    celdas = {c['costo']['codigo']: pct(c['elemento'])[0] for c in _plantear(red)[1] if c['elemento']['tipo'] == 'celda'}
    assert celdas['CA23'] == 4.49 and {v for k, v in celdas.items() if k != 'CA23'} == {2.83}
    assert _nivel_f205(banco, red, {'AT': [60], 'MT': [22.9]}) == ('AT/MT', '')


def test_107_rf292_la_set_nueva_llega_a_digsilent_con_su_parte_de_la_demanda():
    """107:RF-292 — la obra crea la carga de la SET nueva y nombra las celdas como solo costo; en cada caso la parte pasa
    de una carga a la otra sin cambiar el total, y repetir con la demanda recién escrita da lo mismo."""
    import fake_pf
    import pit_pf as guion
    from convertersmartgrid.adaptadores.pit import obras_pfd
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, escenario=True)
    app.activo = app.proyecto
    for k in ('study', 'scen', 'scheme'):
        app.carpetas[k].iopt_typ = k
    a, b = (next(c for c in app.GetCalcRelevantObjects('*.ElmLod') if c.loc_name == f'F1_S{i}') for i in (1, 2))
    barras = [x for x in app.GetCalcRelevantObjects('*.ElmTerm') if x.loc_name in ('F1_B1', 'F1_B2')]
    for c, x in zip((a, b), barras):
        guion._conectar(c, 'bus1', guion._cubiculo(x, c.loc_name))
    desde, hasta = (guion._id(x) for x in barras)
    traslado = {'id': 'S/traslado', 'nombre': 'Lod SET nueva V', 'tipo': 'traslado', 'desde': desde, 'hasta': hasta,
                'fraccion': 0.6}
    plan = {'obras_pfd': [{'obra': 'o', 'variacion': 'V', 'etapa': 'E', 'instante': obras_pfd.instante_de_activacion(2028),
                           'cambios': [{'accion': 'alta', 'elemento': traslado},
                                       {'accion': 'alta', 'elemento': {'id': 'ce', 'tipo': 'celda'}}]}]}
    assert guion._trasladar_demanda(app, plan, None) == []
    fila = guion.construir_obras(app, plan)['obras'][0]
    assert fila['construidos'] == ['S/traslado'] and fila['solo_costo'] == ['ce'] and fila['sin_construir'] == []
    assert guion._trasladar_demanda(app, plan, None) == []             # con la variación apagada, «Sin proyecto» no cambia
    next(v for v in app.carpetas['scheme'].GetContents('*.IntScheme', 1) if v.loc_name == 'V').Activate()
    nueva = next(c for c in app.GetCalcRelevantObjects('*.ElmLod') if c.loc_name == 'Lod SET nueva V')
    for _ in range(2):
        a.plini, a.qlini = 10.0, 4.0
        assert len(guion._trasladar_demanda(app, plan, {'F1_S1'})) == 1
        assert (a.plini, a.qlini) == pytest.approx((4.0, 1.6)) and (nueva.plini, nueva.qlini) == pytest.approx((6.0, 2.4))

def _red_con_enlace():
    red = _red()
    red.elementos['linea'][1]['abierto_en'] = 'hasta'
    red.elementos['linea'][1]['nombre'] = 'Enlace'
    return red


def _tension(cerrada, extra=()):
    baja = {'elemento': 'V60', 'magnitud': 'tension_pu', 'valor': .92, 'limite': .95, 'caso': 'base'}
    sobra = {'elemento': 'l1', 'magnitud': 'cargabilidad_pct', 'valor': 130.0, 'limite': 100.0, 'caso': 'base'}
    return lambda r: {2030: ([] if not any(x.get('abierto_en') for x in r.de_tipo('linea')) and cerrada
                             else [baja]) + ([sobra] if extra and not any(x.get('abierto_en') for x in r.de_tipo('linea')) else [])}


def test_107_rf299_cierra_el_enlace_existente_antes_de_comprar():
    """107:RF-299 — con una tensión baja, la línea abierta en un extremo se cierra sin inversión y no se compra nada."""
    red, medir = _red_con_enlace(), _tension(True)
    conj, avisos = escalera.conjuntos(red, medir(red), _catalogo(), medir)
    assert [c['accion'] for c in conj[0]['cambios']] == ['maniobra'] and conj[0]['escalones'] == ['traslado']
    assert _inversion(conj[0]['cambios'], {}) == ({}, {'empresa': []}, [])
    assert red.elementos['linea'][1]['abierto_en'] == 'hasta' and any('Enlace' in a for a in avisos)
    assert not aplicar(red, conj[0]['cambios']).elementos['linea'][1].get('abierto_en')


def test_107_rf299_no_cierra_si_no_quita_nada_o_crea_otro_problema():
    """107:RF-299 — ni sin mejora, ni a cambio de una sobrecarga nueva; y una maniobra en lo que no existe se rechaza."""
    for medir in (_tension(False), _tension(True, extra=(1,))):
        red = _red_con_enlace()
        assert escalera._cierres(red, medir(red), medir, [])[0] == []
    with pytest.raises(PitError):
        aplicar(_red(), [{'accion': 'maniobra', 'elemento': {'id': 'no', 'tipo': 'linea'}}])


def test_107_rf299_la_poda_quita_antes_lo_que_cuesta():
    """107:RF-299 — si la maniobra o el banco bastan cada uno, queda la maniobra."""
    red = _red_con_enlace()
    maniobra = {'accion': 'maniobra', 'elemento': {k: v for k, v in red.elementos['linea'][1].items() if k != 'abierto_en'}}
    banco = {'accion': 'alta', 'elemento': {'id': 'Q', 'tipo': 'compensacion', 'barra': 'V23'}}
    basta = lambda r: bool(r.de_tipo('compensacion')) or not r.elementos['linea'][1].get('abierto_en')
    assert escalera._sin_sobrantes(red, [maniobra, banco], basta) == ([maniobra], ['Q'])

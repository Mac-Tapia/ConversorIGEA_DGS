"""F-202, F-203 y F-204 desde la red del estudio, la demanda por barra del F-120 y las obras (107 T155, RF-354 a RF-363).

Todo sintético: ninguna empresa ni dato real. Las redes se escriben a mano para poder comprobar cada cifra.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from convertersmartgrid.adaptadores.pit import armado
from convertersmartgrid.adaptadores.pit import formatos_obras as fo
from convertersmartgrid.adaptadores.pit.carga_sets import (
    alimentadores_declarados, carga_de_las_sets, transformadores_excedidos)
from convertersmartgrid.aplicacion.pit.red_area import RedArea
from convertersmartgrid.dominio.pit import PitError
from convertersmartgrid.dominio.registro_normativo import cargar_registro

REG = cargar_registro(Path(__file__).resolve().parents[1] / 'config' / 'normativa')
FP = float(REG.regla('pit.factor_potencia_barras_mt', None).regla.valor)
FUENTE = {'nombre': 'sintetico.json', 'huella': 'c' * 64}
ANIO_0 = 2030


def _t3(i, hv, mv, lv, sn=(40.0, 20.0, 25.0)):
    return {'id': i, 'nombre': i, 'tipo': 'trafo3', 'hv': hv, 'mv': mv, 'lv': lv,
            'sn_hv_mva': sn[0], 'sn_mv_mva': sn[1], 'sn_lv_mva': sn[2]}


def _t2(i, hv, lv, sn):
    return {'id': i, 'nombre': i, 'tipo': 'trafo2', 'hv': hv, 'lv': lv, 'sn_mva': sn}


def _red():
    """SET ALFA (60/22,9/10 kV, con la barra de 22,9 partida y su acoplamiento cerrado), SET BETA (220/60/10 y 60/10 kV) y una
    central con su elevador."""
    b = [('A60', 60.0), ('A23', 22.9), ('A23B', 22.9), ('A10', 10.0), ('B220', 220.0), ('B60', 60.0), ('B10', 10.0),
         ('B10B', 10.0), ('G60', 60.0), ('G13', 13.8)]
    return RedArea('AD-SINT', {
        'barra': [{'id': i, 'nombre': i, 'kv': kv, 'tipo': 'barra'} for i, kv in b],
        'union': [{'id': 'U1', 'desde': 'A23', 'hasta': 'A23B', 'cerrado': 1.0},
                  {'id': 'U2', 'desde': 'B10', 'hasta': 'B10B', 'cerrado': 0.0}],
        'maquina_cc': [{'id': 'G1', 'barra': 'G13'}],
        'trafo3': [_t3('TA', 'A60', 'A23', 'A10'), _t3('TB', 'B220', 'B60', 'B10', (100.0, 100.0, 30.0))],
        'trafo2': [_t2('TB2', 'B60', 'B10B', 15.0), _t2('TG', 'G60', 'G13', 50.0)]})


def _f120(n=3):
    return [{'sistema': 'S1', 'set': s, 'barra': b, 'tension_kv': kv, 'potencia_mw': [mw * (1 + a / 10) for a in range(n)]}
            for s, b, kv, mw in (('ALFA', 'A23B', 22.9, 9.5), ('ALFA', 'A10', 10.0, 19.0), ('BETA', 'B10', 10.0, 5.7),
                                 ('GAMMA', 'X220', 220.0, 80.0))]


def _alta(e, anio):
    return {'accion': 'alta', 'anio': anio, 'elemento': e}


def _de(r, trafo, lado):
    return next(f for f in r['cargabilidad'] if f['trafo'].startswith(f'{trafo} ') and f['devanado'] == lado)


def test_107_rf355_rf357_cada_devanado_lleva_la_demanda_de_su_barra_y_el_primario_la_suma():
    """107:RF-355, RF-357 — el de 22,9 kV lleva la de su barra a través del acoplamiento cerrado, no una parte de la SET; el
    primario suma los dos, y donde el secundario es de alta los dos quedan sin demanda con su motivo."""
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0)
    assert _de(r, 'TA', 'mv')['demanda_mva'][0] == pytest.approx(9.5 / FP)
    assert _de(r, 'TA', 'lv')['demanda_mva'][0] == pytest.approx(19.0 / FP)
    assert _de(r, 'TA', 'hv')['demanda_mva'][2] == pytest.approx(28.5 * 1.2 / FP)
    assert _de(r, 'TB', 'lv')['demanda_mva'][0] == pytest.approx(5.7 / FP)
    for lado in ('hv', 'mv'):
        assert _de(r, 'TB', lado)['demanda_mva'] == {} and 'alta tensión' in _de(r, 'TB', lado)['motivo']


def test_107_rf358_rf359_lo_que_no_entra_se_nombra():
    """107:RF-358, RF-359 — la demanda conectada en 220 kV y el elevador de la central no cargan ninguna SET, y se dicen."""
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0)
    assert not any(f['trafo'].startswith('TG ') for f in r['cargabilidad'])
    assert any(a.startswith('TG:') and 'elevador' in a for a in r['avisos'])
    assert any('GAMMA, barra X220' in a and 'no está en la red' in a for a in r['avisos'])
    # La SET con los dos niveles tiene una sección en cada grupo; el transformador sin demanda propia sigue siendo suyo.
    assert r['niveles'] == {'ALFA': 'AT/MT', 'BETA (MAT/AT)': 'MAT/AT', 'BETA (AT/MT)': 'AT/MT'}
    assert r['sistemas']['BETA (AT/MT)'] == 'S1'


def test_107_rf356_una_obra_cuenta_desde_su_anio_y_una_baja_hasta_el_suyo():
    """107:RF-356 — un segundo transformador en el año 1 se lleva su parte desde ese año; el que sale deja de contar en el suyo.
    Cada año, la suma de los devanados sigue siendo la demanda de la barra."""
    cambios = [_alta(_t3('TN', 'A60', 'A23', 'A10', (20.0, 10.0, 12.5)), ANIO_0 + 1),
               {'accion': 'baja', 'anio': ANIO_0 + 2, 'elemento': 'TA'}]
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0, cambios=cambios)
    viejo, nuevo = _de(r, 'TA', 'mv'), _de(r, 'TN', 'mv')
    assert viejo['demanda_mva'][0] == pytest.approx(9.5 / FP) and 0 not in nuevo['demanda_mva']
    assert viejo['demanda_mva'][1] == pytest.approx(2 * nuevo['demanda_mva'][1])
    assert viejo['demanda_mva'][1] + nuevo['demanda_mva'][1] == pytest.approx(9.5 * 1.1 / FP)
    assert 2 not in viejo['demanda_mva'] and nuevo['demanda_mva'][2] == pytest.approx(9.5 * 1.2 / FP)
    assert set(viejo['capacidad_por_anio']) == {0, 1} and set(nuevo['capacidad_por_anio']) == {1, 2}
    assert 'entra TN 20/10/12,5 MVA en 2031' in r['comentarios']['ALFA'] and 'sale TA' in r['comentarios']['ALFA']


def test_107_rf362_un_traslado_de_carga_descarga_una_barra_y_carga_la_otra():
    """107:RF-362 — el 40 % de los 10 kV pasa a los 22,9 kV desde el año 1: los dos devanados cambian ese año, el primario no, y
    los dos extremos lo comentan. A una barra sin transformador no se traslada nada, y se dice."""
    def traslado(i, desde, hasta, f):
        return _alta({'id': i, 'nombre': i, 'tipo': 'traslado', 'desde': desde, 'hasta': hasta, 'fraccion': f}, ANIO_0 + 1)
    sin = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0)
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0, cambios=[traslado('10 a 23', 'A10', 'A23', 0.4)])
    for a, f in ((0, 0.0), (1, 0.4), (2, 0.4)):
        lv = _de(sin, 'TA', 'lv')['demanda_mva'][a]
        assert _de(r, 'TA', 'lv')['demanda_mva'][a] == pytest.approx(lv * (1 - f))
        assert _de(r, 'TA', 'mv')['demanda_mva'][a] == pytest.approx(_de(sin, 'TA', 'mv')['demanda_mva'][a] + lv * f)
        assert _de(r, 'TA', 'hv')['demanda_mva'][a] == pytest.approx(_de(sin, 'TA', 'hv')['demanda_mva'][a])
    assert r['comentarios'] == {'ALFA': f'10 a 23: 40 % desde {ANIO_0 + 1}'}
    # A la otra SET: lo que una deja de llevar es lo que la otra toma.
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0, cambios=[traslado('A a B', 'A10', 'B10', 0.5)])
    assert _de(r, 'TB', 'lv')['demanda_mva'][1] == pytest.approx((5.7 + 19.0 * 0.5) * 1.1 / FP)
    r = carga_de_las_sets(REG, _red(), _f120(), anio_0=ANIO_0, cambios=[traslado('a nada', 'A10', 'X', 0.4)])
    assert _de(r, 'TA', 'lv')['demanda_mva'] == _de(sin, 'TA', 'lv')['demanda_mva']
    assert any(a.startswith('a nada') for a in r['avisos'])


def test_107_rf354_rf356_el_f203_escribe_la_potencia_y_el_factor_de_cada_anio():
    """107:RF-354, RF-356 — en la plantilla: la potencia instalada sube el año de la obra y el factor de uso de cada devanado es
    su demanda entre su potencia, también ese año."""
    e = carga_de_las_sets(REG, _red(), _f120(31), anio_0=ANIO_0,
                          cambios=[_alta(_t3('TN', 'A60', 'A23', 'A10', (20.0, 10.0, 12.5)), ANIO_0 + 1)])
    r = fo.CONSTRUCTORES['F-203'](REG, {'fuente': FUENTE, 'area': 'AD-SINT', **e}, None)
    filas: dict[int, dict[str, object]] = {}
    for c in r['celdas']:
        if not c.get('limpiar') and c['bloque'] == 'set_AT/MT':
            filas.setdefault(c['fila'], {})[c['columna']] = c['valor']
    alfa = [f for f in filas.values() if f['B'] == 'ALFA']
    potencia = next(f for f in alfa if f['C'] == 'P. INST.')
    assert (potencia['G'], potencia['H']) == (40.0, 60.0)
    for fila in e['cargabilidad']:
        if fila['set'] == 'ALFA':
            uso = next(f for f in alfa if f['C'] == f'FACTOR DE USO {fila["trafo"]}:{fila["devanado"]}')
            for a, letra in enumerate('GHI'):
                esperado = fila['demanda_mva'].get(a)
                assert uso[letra] == (None if esperado is None else round(esperado / fila['capacidad_mva'], 2))
    assert any('entra TN' in str(f.get('AL')) for f in alfa)
    assert any('GAMMA' in a for a in r['avisos'])


def test_107_rf360_el_f204_sale_de_los_alimentadores_declarados():
    """107:RF-360 — por SET y tensión, con lo declarado; la que falta se nombra y la que el F-120 no trae es un error."""
    dicho = {'set': 'Alfa', 'kv': 22.9, 'capacidad_mw': 5.0, 'existentes': 2}
    r = alimentadores_declarados(REG, _f120(), [dicho])
    alfa = next(f for f in r['alimentadores'] if f['set'] == 'ALFA' and f['kv'] == 22.9)
    assert alfa['anios'][0]['necesarios'] == 2 and alfa['anios'][1] == {
        'demanda_mw': pytest.approx(10.45), 'existentes': 2, 'necesarios': 3, 'nuevos': 1}
    assert {(f['set'], f['kv']) for f in r['alimentadores'] if f.get('motivo')} == {('ALFA', 10.0), ('BETA', 10.0)}
    f204 = fo.CONSTRUCTORES['F-204'](REG, {'fuente': FUENTE, 'area': 'AD-SINT', **r}, None)
    e8 = next(c for c in f204['celdas'] if c['celda'] == 'F-204!E8' and not c.get('limpiar'))
    assert e8['origen']['fila_con'] == {'set': 'ALFA', 'tension_kv': 22.9}
    with pytest.raises(PitError, match='le falta existentes'):
        alimentadores_declarados(REG, _f120(), [{**dicho, 'existentes': None}])
    with pytest.raises(PitError, match='no trae OTRA'):
        alimentadores_declarados(REG, _f120(), [{**dicho, 'set': 'OTRA'}])


def test_107_rf361_un_transformador_pasado_de_su_potencia_es_un_pendiente_del_plan():
    """107:RF-361 — con la no coincidente, el devanado de 10 kV pasa de su potencia desde el año 2: el expediente lo dice con su
    SET y sus años; con la obra que lo descarga deja de decirlo. El año 0 no es del plan."""
    alta = [{**f, 'potencia_mw': [25.0, 23.0, 26.0]} if f['barra'] == 'A10' else f for f in _f120()]
    r = carga_de_las_sets(REG, _red(), alta, anio_0=ANIO_0)
    (x,) = transformadores_excedidos(REG, r['cargabilidad'], ANIO_0, 2)
    assert x['set'] == 'ALFA' and x['anios'] == [ANIO_0 + 2] and x['factor'] == pytest.approx(26.0 / FP / 25.0)
    comun = {'anio_0': ANIO_0, 'fecha': None, 'hasta': 2, 'aprobadas': ()}
    _, faltan = armado._carga_de_las_sets(REG, _red(), None, alta, plan=(), **comun)
    assert any(p.startswith('ALFA: TA') and str(ANIO_0 + 2) in p and '11.5' in p for p in faltan)
    _, faltan = armado._carga_de_las_sets(REG, _red(), None, alta, plan=[_alta(_t2('TP', 'A60', 'A10', 12.0), ANIO_0 + 2)], **comun)
    assert not any(p.startswith('ALFA') for p in faltan)


def test_107_rf354_rf360_el_expediente_los_calcula_y_respeta_lo_que_declara_el_area():
    """107:RF-354, RF-360 — F-202 con lo aprobado y F-203 además con el plan; un resultado declarado no se rehace, y sin F-120 o
    sin alimentadores se dice."""
    comun = {'anio_0': ANIO_0, 'fecha': None, 'hasta': 2}
    aprobada = [_alta(_t2('TX', 'A60', 'A10', 10.0), ANIO_0 + 1)]
    plan = [_alta(_t2('TP', 'A60', 'A10', 12.0), ANIO_0 + 2)]
    d, faltan = armado._carga_de_las_sets(REG, _red(), None, _f120(), aprobadas=aprobada, plan=plan, **comun)

    def trafos(codigo):
        return {f['trafo'].split()[0] for f in d[codigo]['cargabilidad']}
    assert 'TX' in trafos('F-202') and 'TP' not in trafos('F-202') and {'TX', 'TP'} <= trafos('F-203')
    assert 'F-204' not in d and any('alimentadores' in p for p in faltan)
    propio = {'cargabilidad': [], 'niveles': {}}
    d, _ = armado._carga_de_las_sets(REG, _red(), {'F-202': propio}, _f120(), aprobadas=(), plan=(), **comun)
    assert d['F-202'] is propio
    d, faltan = armado._carga_de_las_sets(REG, _red(), None, (), aprobadas=(), plan=(), **comun)
    assert d is None and 'F-120' in faltan[0]
    assert set(fo.fuente_ser(SimpleNamespace(elementos={}), (), anio_1=ANIO_0, area='X', fuente=FUENTE,
                             declarados={'F-202': propio})['formatos']) >= {'F-202'}


def test_no_coincidente_juzga_los_transformadores_de_la_red():
    """107:RF-363 — un transformador pasado con la no coincidente es una violación del caso base; con otro igual deja de serlo."""
    from convertersmartgrid.adaptadores.pit.carga_sets import criterio_no_coincidente, sobrecargas_no_coincidentes
    from convertersmartgrid.adaptadores.pit.escalera import _escalon_de, _por_tension
    from convertersmartgrid.adaptadores.pit.alternativas import aplicar

    red, demanda = _red(), _f120()
    demanda[1]['potencia_mw'] = [19.0, 30.0 * FP, 19.0]                      # 30 MVA en el devanado de 25
    criterio = criterio_no_coincidente(REG, demanda, ANIO_0)
    assert sobrecargas_no_coincidentes(REG, red, criterio, ANIO_0) == []
    v, = sobrecargas_no_coincidentes(REG, red, criterio, ANIO_0 + 1)
    assert (v['elemento'], v['limite'], v['demanda']) == ('TA', 100.0, 'no_coincidente')
    assert v['valor'] == pytest.approx(120.0)
    assert _escalon_de(red, v)[0] == 'transformador' and not _por_tension(red, [v], v)
    con_otro = aplicar(red, [{'accion': 'alta', 'elemento': _t3('TA2', 'A60', 'A23', 'A10')}])
    assert sobrecargas_no_coincidentes(REG, con_otro, criterio, ANIO_0 + 1) == []
    assert sobrecargas_no_coincidentes(REG, red, criterio, ANIO_0 + 9) == []        # fuera del F-120 no se extrapola
    assert sobrecargas_no_coincidentes(REG, red, None, ANIO_0) == []


def test_el_diagnostico_y_las_alternativas_cuentan_la_no_coincidente():
    """107:RF-363 — el mismo flujo, que cumple con la coincidente, deja de cumplir si el F-120 pasa al transformador."""
    from datos_pit import perfil_a

    from convertersmartgrid.adaptadores.pit.carga_sets import criterio_no_coincidente
    from convertersmartgrid.adaptadores.pit.diagnostico import anotar_no_coincidente, diagnosticar
    from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
    from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir

    caso = perfil_a(13)
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    limites = {'tension_min_pu': {'valor': 0.5}, 'tension_max_pu': {'valor': 1.5}, 'cargabilidad_max_pct': {'valor': 1000.0}}
    anio = caso['anios'][0]
    t = red.de_tipo('trafo2')[0]
    barra = next(b for b in red.de_tipo('barra') if b['id'] == t['lv'])
    f120 = [{'sistema': 'S', 'set': 'X', 'barra': barra['id'], 'tension_kv': barra['kv'], 'potencia_mw': [0.0, 50 * float(t['sn_mva'])]}]

    def malas(d):
        return [v['elemento'] for v in d.anios[0].base.violaciones if v.get('demanda') == 'no_coincidente']

    sin = diagnosticar(area, red, caso['proyeccion'], [anio], limites, registro=REG, anios_resueltos=True)
    assert malas(sin) == []
    con = {**limites, 'no_coincidente': criterio_no_coincidente(REG, f120, anio - 1)}
    for a_medias in (False, True):
        d = diagnosticar(area, red, caso['proyeccion'], [anio], con, registro=REG, anios_resueltos=True, hasta_fallar=a_medias)
        assert t['id'] in malas(d) and 'no_coincidente' not in d.limites
    anotar_no_coincidente(sin, con, red, REG)
    assert malas(sin) == malas(d)

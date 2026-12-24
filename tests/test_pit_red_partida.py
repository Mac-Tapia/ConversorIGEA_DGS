"""Spec 107, RF-266 a RF-271 — la red de partida del PIT: las obras ya aprobadas que el modelo del periodo anterior no
trae, cada una con su documento, y el contraste de la potencia instalada con el F-202."""
from __future__ import annotations

import json

import pytest

from convertersmartgrid.adaptadores.pit import red_partida as rp
from convertersmartgrid.aplicacion.pit.red_area import RedArea, escribir_libro_red, leer_libro_red
from convertersmartgrid.dominio.pit.ambito import PitError
from convertersmartgrid.dominio.pit.capacidad_set import CapacidadSet

FUENTE = {'documento': 'Informe 1', 'pagina': 8}


def _barra(i, nombre, kv, set_=None):
    return {'id': i, 'tipo': 'barra', 'nombre': nombre, 'kv': kv, **({'set': set_, 'rol': 'carga'} if set_ else {})}


def _t3(i, nombre, hv, mv, lv, s, vk=(10.0, 4.0, 8.0)):
    return {'id': i, 'tipo': 'trafo3', 'nombre': nombre, 'hv': hv, 'mv': mv, 'lv': lv, 'sn_hv_mva': s[0],
            'sn_mv_mva': s[1], 'sn_lv_mva': s[2], 'vk_hv_percent': vk[0], 'vk_mv_percent': vk[1],
            'vk_lv_percent': vk[2], 'vkr_hv_percent': 0.4, 'vkr_mv_percent': 0.4, 'vkr_lv_percent': 0.4,
            'vn_hv_kv': 60.0, 'vn_mv_kv': 22.9, 'vn_lv_kv': 10.0, 'pfe_kw': 20.0, 'i0_percent': 0.2,
            'fuente': {'objeto': i}}


def _red():
    e = [_barra('b60', 'ALFA60', 60.0), _barra('b23', 'A23', 22.9, 'STA. ALFA ALFA023'),
         _barra('b10', 'A10', 10.0, 'STA. ALFA ALFA010'), _barra('c60', 'BETA60', 60.0),
         _barra('c23', 'B23', 22.9, 'BETA BETA023'), _barra('c10', 'B10', 10.0, 'BETA BETA010'),
         _barra('n1', '1', 60.0), _barra('n2', '1', 60.0),
         _t3('t/a', 'Tr3 Alfa', 'b60', 'b23', 'b10', (13.0, 5.0, 9.0)),
         _t3('t/b', 'Tr3 Beta', 'c60', 'c23', 'c10', (40.0, 20.0, 25.0))]
    red = RedArea('8')
    for x in e:
        red.elementos.setdefault(x['tipo'], []).append(x)
    return red


def _obra(nombre='TR Alfa 40', anio=2023, **k):
    return {'nombre': nombre, 'plan': '2021-2025', 'anio': anio, 'titular': 'Empresa A', 'fuente': FUENTE, **k}


CAMBIO_ALFA = [{'accion': 'baja', 'elemento': 'Tr3 Alfa'},
               {'accion': 'alta', 'como': 'Tr3 Beta', 'elemento': {'nombre': 'Tr3 Alfa 40', 'hv': 'ALFA60', 'mv': 'A23',
                                                                  'lv': 'A10', 'sn_mv_mva': 40.0, 'sn_lv_mva': 40.0}}]


def _sets():
    return [CapacidadSet('S', 'SET AT/MT SANTA ALFA', instalada={60.0: {2025: 40.0}, 23.0: {2025: 40.0}, 10.0: {2025: 40.0}},
                         filas=[7, 12]),
            CapacidadSet('S', 'SET AT/MT BETA', instalada={23.0: {2025: 20.0}, 10.0: {2025: 25.0}}, filas=[13, 15]),
            CapacidadSet('S', 'NUEVA SET GAMMA', instalada={10.0: {2025: 8.75}}, filas=[16, 17])]


@pytest.mark.parametrize('obra, falta', [
    ({**_obra(elementos=['Tr3 Beta']), 'fuente': {'documento': 'Informe 1'}}, 'fuente.pagina'),
    ({**_obra(elementos=['Tr3 Beta']), 'fuente': None}, 'fuente.documento'),
    (_obra(), '«elementos»'), (_obra(elementos=['x'], cambios=CAMBIO_ALFA), '«elementos»')])
def test_107_rf266_una_obra_sin_su_documento_no_entra(tmp_path, obra, falta):
    """107:RF-266 — cada obra declara su plan, su año, su titular y la página del documento que la prueba, y dice si ya
    está en la red o qué cambia: sin eso la declaración entera se rechaza nombrándola."""
    f = tmp_path / 'p.json'
    f.write_text(json.dumps({'obras': [obra]}), encoding='utf-8')
    with pytest.raises(PitError, match='TR Alfa 40') as e:
        rp.leer_red_partida(f)
    assert falta in str(e.value)


def test_107_rf267_las_obras_hasta_el_primer_anio_completan_la_red_y_las_demas_esperan_el_suyo():
    """107:RF-267 — lo que entra hasta el primer año del estudio queda en la red; lo posterior, vinculante de su año; la
    red de entrada no cambia, y un equipo que no se halla es un hueco que no detiene a las demás."""
    red = _red()
    partida = {'obras': [_obra(cambios=CAMBIO_ALFA), _obra('TR Beta', elementos=['Tr3 Beta']),
                         _obra('Banco', 2028, cambios=[{'accion': 'alta', 'elemento': {
                             'nombre': 'BC', 'tipo': 'compensacion', 'barra': 'BETA60', 'kv': 60.0, 'q_mvar': 6.0}}]),
                         _obra('Dudosa', cambios=[{'accion': 'baja', 'elemento': 'Tr3 Omega'}]),
                         _obra('Ambigua', cambios=[{'accion': 'alta', 'elemento': {
                             'nombre': 'BC2', 'tipo': 'compensacion', 'barra': '1', 'q_mvar': 1.0}}])]}
    completa, futuras, informe = rp.preparar(red, partida, 2025, _sets())
    assert [t['nombre'] for t in completa.de_tipo('trafo3')] == ['Tr3 Beta', 'Tr3 Alfa 40']
    assert [t['nombre'] for t in red.de_tipo('trafo3')] == ['Tr3 Alfa', 'Tr3 Beta'] and not completa.de_tipo('compensacion')
    assert [(v['anio'], v['cambios'][0]['elemento']['barra']) for v in futuras] == [(2028, 'c60')]
    assert [o['estado'] for o in informe['obras']] == ['añadida', 'en la red', 'añadida', 'hueco', 'hueco']
    pendientes = rp.pendientes_de(informe)
    assert any('Dudosa' in p and 'no está en la red' in p for p in pendientes)
    assert any('Ambigua' in p and 'use su id' in p for p in pendientes)


def test_107_rf268_el_equipo_nuevo_conserva_los_ohmios_o_el_porcentaje_de_su_plantilla():
    """107:RF-268 — con la misma potencia de alta y otros devanados, la vk % (en la menor potencia de cada par) se lleva
    a la nueva base para que los ohmios sean los mismos; con otra potencia de alta se conserva el %. El origen se dice."""
    red = _red()
    completa, _, informe = rp.preparar(red, {'obras': [_obra(cambios=CAMBIO_ALFA)]}, 2025)
    t = completa.de_tipo('trafo3')[-1]
    assert (t['vk_hv_percent'], t['vk_mv_percent'], t['vk_lv_percent']) == pytest.approx((20.0, 8.0, 12.8))
    assert t['fuente'] == {'obra': 'TR Alfa 40', 'parametros_de': 'Tr3 Beta'} and t['id'] not in red.ids()
    assert informe['obras'][0]['parametros_de'] == ['Tr3 Beta']
    otro = rp._como(red.de_tipo('trafo3')[1], {'nombre': 'x', 'sn_hv_mva': 25.0, 'sn_mv_mva': 25.0, 'sn_lv_mva': 25.0})
    assert otro['vk_hv_percent'] == 10.0 and otro['tipo'] == 'trafo3' and 'set' not in otro


def test_107_rf269_rf270_la_potencia_instalada_de_cada_set_se_contrasta_con_el_f202():
    """107:RF-269, 107:RF-270 — sin declarar nada, el contraste señala la SET cuya potencia no es la del F-202 (casada por
    nombre aunque se abrevie) y deja «sin comparar» la que la red no tiene; con la obra declarada, ya es igual."""
    antes = {(c['set'], c['kv']): c['estado'] for c in rp.contrastar(_red(), _sets(), 2025)}
    assert antes == {('SET AT/MT SANTA ALFA', 10.0): 'distinta', ('SET AT/MT SANTA ALFA', 23.0): 'distinta',
                     ('SET AT/MT BETA', 10.0): 'igual', ('SET AT/MT BETA', 23.0): 'igual',
                     ('NUEVA SET GAMMA', 10.0): 'sin comparar'}
    informe = rp.preparar(_red(), {'obras': [_obra(cambios=CAMBIO_ALFA)]}, 2025, _sets())[2]
    assert not [c for c in informe['contraste_f202'] if c['estado'] == 'distinta'] and not rp.pendientes_de(informe)


def test_107_rf267_los_equipos_se_citan_por_su_nombre_tambien_en_la_red_leida_del_libro(tmp_path):
    """107:RF-267 — caso real (2026-12-23): el lector del libro de la red descartaba la columna «nombre» y las 15 obras
    declaradas quedaban de hueco, aunque la red exportada traía cada equipo con el suyo."""
    ruta = tmp_path / 'red.xlsx'
    escribir_libro_red([e for lista in _red().elementos.values() for e in lista], ruta)
    red = RedArea('8')
    for e in leer_libro_red(ruta, {}):
        red.elementos.setdefault(e['tipo'], []).append(e)
    _, informe = rp.resolver(red, {'obras': [_obra('TR Beta', elementos=['Tr3 Beta'])]})
    assert informe[0]['estado'] == 'en la red' and informe[0]['equipos'] == ['Tr3 Beta']


def test_107_rf267_un_equipo_nuevo_sin_sus_barras_es_un_hueco():
    """107:RF-267 — «como» da los parámetros de otro equipo, no sus barras: sin ellas la obra queda de hueco y dice qué
    falta, en vez de romper el flujo de toda la red."""
    cambios = [{'accion': 'alta', 'como': 'Tr3 Beta', 'elemento': {'nombre': 'Nuevo', 'hv': 'ALFA60'}}]
    vinculantes, informe = rp.resolver(_red(), {'obras': [_obra(cambios=cambios)]})
    assert not vinculantes and informe[0]['estado'] == 'hueco' and 'mv, lv' in informe[0]['causa']

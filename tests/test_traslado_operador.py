"""Spec 028, RF-48 y RF-49: los cambios del operador que graba la variación de fichas, y su traslado a otro proyecto.

Pisco (2026-12-02): el usuario puso 2 cables en paralelo en 26 tramos de la troncal de PA217 y bancos en once
alimentadores; el escaneo no veía los tramos (quedaron grabados en «Fichas_») y, al reconvertir con un archivo más
nuevo, pidió copiarlos «en los mismos nodos»."""
from __future__ import annotations

import json
import random

import fake_pf
from apoyo import cargar_herramienta

from convertersmartgrid.aplicacion import escaneo as reglas

escaneo = cargar_herramienta('escanear_alimentador_pf.py', 'escaneo_rf48', tools_en_path=True)
try:
    traslado = cargar_herramienta('trasladar_operador_pf.py', 'traslado_rf49', tools_en_path=True)
except FileNotFoundError:                     # en la base, sin el guion: la prueba lo dice por aserción
    traslado = None
casos_pf = cargar_herramienta('casos_pf.py', 'casos_rf49', tools_en_path=True)


def test_028_rf48_solo_es_del_conversor_el_paso_a_su_propia_ficha():
    """028:RF-48 — «AA05003D → AA05003D_FICHA» es la variación de fichas (032); otro calibre, otros cables en paralelo,
    otro largo o el servicio son del operador aunque los grabe esa variación."""
    fila ={'bancos': [], 'tramos_nuevos': [], 'tramos_cambiados': [], 'cargas_cambiadas': []}
    d = {'tramos_nuevos': [], 'tramos_quitados': [], 'cargas_cambiadas': [], 'bancos_nuevos': [], 'bancos_cambiados': [],
         'maniobras_cambiadas': [],
         'tramos_cambiados': [
             {'tramo': 'T1', 'cambios': {'tipo': ('AA05003D', 'AA05003D_FICHA')}},
             {'tramo': 'T2', 'cambios': {'tipo': ('AA12003D_22_9kV', 'AA12003D_22_9kV_FICHA'), 'ternas': (1, 2)}},
             {'tramo': 'T3', 'cambios': {'tipo': ('AA05003D_10kV', 'AA12003D_10kV_FICHA')}}]}
    de_objeto = {('ElmLne', t): 'Fichas_P' for t in ('T1', 'T2', 'T3')}
    escaneo._sumar_frente_al_base(fila, d, de_objeto)
    assert [t['tramo'] for t in fila['tramos_cambiados']] == ['T2', 'T3'], 'falta 028:RF-48'
    assert fila['tramos_cambiados'][0]['ternas'] == 2
    solo_su_ficha = reglas.solo_su_ficha
    assert solo_su_ficha({'tipo': ('AA05003D', 'AA05003D_FICHA')})
    assert not solo_su_ficha({'tipo': ('AA12003D_22_9kV', 'AA12003D_22_9kV_FICHA'), 'ternas': (1, 2)})
    assert not solo_su_ficha({'tipo': ('AA05003D_10kV', 'AA12003D_10kV_FICHA')})
    assert not solo_su_ficha({'ternas': (1, 2)})


def test_028_rf49_lo_que_se_traslada_sale_del_escaneo():
    """028:RF-49 — los bancos del operador (no los de la calibración, que vuelve a ponerlos) y los tramos cambiados con
    lo que tienen ahora; generadores, reguladores y tramos nuevos se dicen para hacerlos a mano."""
    assert hasattr(reglas, 'cambios_del_operador'), 'falta 028:RF-49'
    cambios_del_operador = reglas.cambios_del_operador
    informe = {'alimentadores': {'PA217': {
        'bancos': [{'banco': 'EBCPA17_1', 'barra': '16726', 'kv': 22.9, 'q_nominal_kvar': 450.0, 'escalones': '1 de 1',
                    'en_servicio': True, 'origen': 'operador'},
                   {'banco': 'BC_CAL_PA217_1', 'barra': '16785', 'q_nominal_kvar': 450.0, 'origen': 'conversor'}],
        'tramos_cambiados': [{'tramo': 'SEC_1', 'cambios': {'tipo': ('AA12', 'AA12_FICHA'), 'ternas': (1, 2)}},
                             {'tramo': 'SEC_2', 'cambios': {'tipo': ('AA12', 'AA12_FICHA')}}],
        'generadores': [{'generador': 'G1', 'origen': 'operador'}],
        'tramos_nuevos': [{'tramo': 'SEC_9', 'origen': 'operador'}]}}}
    c = cambios_del_operador(informe)
    assert [b['banco'] for b in c['bancos']] == ['EBCPA17_1']
    assert c['tramos'] == [{'alimentador': 'PA217', 'tramo': 'SEC_1', 'tipo': 'AA12_FICHA', 'ternas': 2}]
    assert {(x['que'], x['nombre']) for x in c['sin_trasladar']} == {('generador', 'G1'), ('tramo nuevo', 'SEC_9')}


def _proyecto(rng):
    alims = tuple(f'F{i}' for i in range(1, rng.randint(2, 3) + 1))
    app = fake_pf.proyecto(alimentadores=alims, cargas_por_alim=rng.randint(2, 4), bt=True, flujo=True, escenario=True)
    base = {'variaciones': [], 'feeders': list(alims), 'excluidos': [],
            'ajustes': [{'feeder': f, 'cuadrado': True} for f in alims]}
    informe, codigo = casos_pf.preparar(app, {'project': 'P', 'feeders': list(alims), 'base': base,
                                              'caso_base_sin_verificar': {}})
    assert codigo == 0, informe
    return app, alims


def test_028_rf49_el_guion_lleva_bancos_y_tramos_a_los_mismos_nodos():
    """028:RF-49 — en «Sin proyecto» del proyecto nuevo, en una variación del operador: el banco en su barra con sus kvar
    y sus escalones, y el tramo con su tipo y sus cables en paralelo; lo que no está se dice; repetirlo no duplica."""
    assert traslado is not None, 'falta 028:RF-49: no hay guion de traslado'
    rng = random.Random(4917)
    app, alims = _proyecto(rng)
    f = alims[0]
    otro = app.GetProjectFolder('equip').CreateObject('TypLne', 'AA12_FICHA')
    cambios = {'bancos': [{'alimentador': f, 'banco': 'EBC_1', 'barra': f'{f}_B1', 'q_nominal_kvar': 600.0,
                           'escalones': '1 de 2', 'en_servicio': True},
                          {'alimentador': f, 'banco': 'EBC_9', 'barra': 'NO_EXISTE', 'q_nominal_kvar': 300.0}],
               'tramos': [{'alimentador': f, 'tramo': f'{f}_L1', 'tipo': 'AA12_FICHA', 'ternas': 2},
                          {'alimentador': f, 'tramo': 'SEC_NO_EXISTE', 'ternas': 2}]}
    plan = {'project': 'P', 'cambios': cambios}
    informe, codigo = traslado.ejecutar(app, plan)
    assert codigo == 0, informe
    assert informe['variacion'] and not informe['variacion'].startswith(('Fichas_', 'SED_NTP_', 'BC_CAL_'))
    assert informe['bancos']['aplicado'] == ['EBC_1'] and informe['bancos']['sin_barra'] == ['EBC_9']
    assert informe['tramos']['aplicado'] == [f'{f}_L1'] and informe['tramos']['no_encontrado'] == ['SEC_NO_EXISTE']
    casos_pf.casos_del_proyecto(app)['sin'].Activate()           # la variación del operador es de «Sin proyecto»
    ln = next(o for o in app.GetCalcRelevantObjects('*.ElmLne') if o.loc_name == f'{f}_L1')
    assert ln.nlnum == 2 and ln.typ_id is otro
    banco = next(o for o in app.GetCalcRelevantObjects('*.ElmShnt') if o.loc_name == 'EBC_1')
    assert banco.ncapx == 2 and banco.ncapa == 1 and abs(banco.qcapn - 0.3) < 1e-9
    otra_vez, _ = traslado.ejecutar(app, plan)
    assert otra_vez['bancos']['ya_estaba'] == ['EBC_1'] and otra_vez['tramos']['ya_estaba'] == [f'{f}_L1']
    assert len([o for o in app.GetCalcRelevantObjects('*.ElmShnt') if o.loc_name.startswith('EBC_1')]) == 1


def test_028_rf49_sistema_web_traslada_antes_de_calibrar(tmp_path):
    """028:RF-49 — ``--trasladar-operador`` con el escaneo del proyecto anterior: saca los cambios del operador y los
    manda a la web para el proyecto nuevo; un trabajo que no termina detiene la orden."""
    sistema_web = cargar_herramienta('sistema_web.py', 'sistema_web_rf49')

    class Web:
        def __init__(self, estado='done'):
            self.enviados, self.estado = [], estado

        def post(self, ruta, **kw):
            self.enviados.append((ruta, kw.get('json')))
            return {'id': ruta}

        def esperar(self, trabajo):
            return {'status': self.estado, 'result': {'tramos': {'aplicado': ['SEC_1']},
                                                      'bancos': {'aplicado': ['EBC_1']}, 'avisos': []}}

    escaneo_json = tmp_path / 'escaneo.json'
    escaneo_json.write_text(json.dumps({'alimentadores': {'PA217': {
        'bancos': [{'banco': 'EBC_1', 'barra': '16726', 'q_nominal_kvar': 450.0, 'origen': 'operador'}],
        'tramos_cambiados': [{'tramo': 'SEC_1', 'cambios': {'ternas': [1, 2]}}]}}}), encoding='utf-8')
    web = Web()
    assert sistema_web.trasladar_operador(web, 'P_NUEVO', escaneo_json) == 0
    (ruta, cuerpo), = web.enviados
    assert ruta == '/powerfactory/trasladar-operador' and cuerpo['project'] == 'P_NUEVO'
    assert [b['banco'] for b in cuerpo['cambios']['bancos']] == ['EBC_1']
    assert cuerpo['cambios']['tramos'] == [{'alimentador': 'PA217', 'tramo': 'SEC_1', 'ternas': 2}]
    assert sistema_web.trasladar_operador(Web('failed'), 'P_NUEVO', escaneo_json) == 2

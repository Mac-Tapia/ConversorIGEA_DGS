"""Estudios de DIgSILENT por año, alternativas medidas con su obra sola y datos de la empresa desde la red cargada
(072:RF-160 a RF-171).

Norma Criterios y Metodología de Planificación para la Elaboración del PIDE (prepublicada), Anexo, arts. 5.3.1, 8.3, 8.4,
10 b) y c), 12.4 a), 13.2, 14.1 a) y 17 c). DIgSILENT se imita con ``fake_pf`` y dobles del arnés de cada estudio; la
corrida real la hace el integrador. Empresa, alimentadores y costos sintéticos: ningún dato de una distribuidora.
"""
from __future__ import annotations

import importlib
import importlib.util
import inspect
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import fake_pf
import pytest
from apoyo import cargar_herramienta, contexto_nativo

RAIZ = Path(__file__).resolve().parents[1]
LIM = {'tension_min_pu': 0.95, 'tension_max_pu': 1.05, 'cargabilidad_max_pct': 100, 'transformador_max_pct': 80}


def _modulo(nombre: str):
    """El módulo del requisito; sin él la prueba cae por aserción (no por un error de importación al recoger)."""
    assert importlib.util.find_spec(nombre) is not None, f'falta el módulo {nombre}'
    return importlib.import_module(nombre)


def _tiene(mod, *nombres):
    faltan = [n for n in nombres if not hasattr(mod, n)]
    assert not faltan, f'faltan {faltan} en {mod.__name__}'


@pytest.fixture(scope='module')
def guion():
    return cargar_herramienta('pide_pf.py', 'pide_pf_guion', tools_en_path=True)


def _plan(**extra):
    plan = {'project': 'P', 'feeders': ['F1'], 'case': 'sin_proyecto', 'tasa': 0.05, 'anios': [0, 4, 8],
            'limites': LIM, 'native_action_context': contexto_nativo('P', ['F1'], 'pide')}
    plan.update(extra)
    return plan


def _proyecto_con_casos(monkeypatch, *variaciones):
    casos_pf = cargar_herramienta('casos_pf.py', tools_en_path=True)
    monkeypatch.setattr(casos_pf, 'activar_proyecto', lambda app, ruta, carpeta=None: app.proyecto)
    app = fake_pf.proyecto(alimentadores=('F1',), cargas_por_alim=2, bt=True, flujo=True, escenario=True)
    object.__setattr__(app.ldf, 'scLoadFac', 100.0)
    base = {'variaciones': [], 'feeders': ['F1'], 'ajustes': [], 'excluidos': []}
    plan_casos = {'project': 'P', 'folder': None, 'feeders': ['F1'], 'base': base, 'caso_base_sin_verificar': {}}
    assert casos_pf.preparar_sin(app, plan_casos)[1] == 0 and casos_pf.preparar_con(app, plan_casos)[1] == 0
    for nombre in variaciones:
        # La obra existe en el proyecto pero no está activa: la alternativa la activa sola para medirse.
        fake_pf.variacion_del_operador(app, nombre, []).Deactivate()
    return app


def _dobles(guion, monkeypatch, vistos, *, falla=None):
    _tiene(guion, 'ESTUDIOS_DEL_ANIO')

    def doble(nombre):
        def estudio(app, proyecto, plan, feeders, cancelado):
            if nombre == falla:
                raise RuntimeError('el comando no respondió')
            vistos.append((nombre, sorted(v.loc_name for v in app.GetActiveNetworkVariations()), list(feeders)))
            if nombre == 'confiabilidad':
                return {'red': {'F1': {'saifi': 3.0, 'saidi': 6.0, 'ens_kwh': 900.0, 'fiable': True}}, 'motivo': None}
            return {'contingencias': [{'alimentador': 'F1', 'elemento': 'F1_L1', 'converge': True,
                                       'kw_sin_atender': 120.0, 'vm_min': 0.9, 'motivo': None}], 'motivo': None}
        return estudio

    for n in ('contingencias', 'confiabilidad'):
        monkeypatch.setitem(guion.ESTUDIOS_DEL_ANIO, n, doble(n))


# ------------------------------------------------------------------ tools/pide_pf.py
def test_072_rf160_rf161_cada_anio_del_estudio_lleva_su_contingencia_y_su_confiabilidad(guion, monkeypatch):
    """072:RF-160 / 072:RF-161 — arts. 8.4, 10 b.10 y 13.2: en los años del estudio, «Sin proyecto» corre el N-1 y la
    confiabilidad en DIgSILENT y los deja con el año; un estudio que revienta se dice y no tumba el año."""
    app = _proyecto_con_casos(monkeypatch)
    vistos: list = []
    _dobles(guion, monkeypatch, vistos)
    informe, rc = guion.ejecutar(app, _plan(anios=[0, 1, 4], casos_por_anio=True,
                                            estudios_por_anio=['contingencias', 'confiabilidad']))
    assert rc == 0, informe
    por = {a['anio']: a for a in informe['anios']}
    assert set(por[0]['estudios']) == {'contingencias', 'confiabilidad'}
    assert por[4]['estudios']['confiabilidad']['red']['F1']['saifi'] == 3.0
    assert 'estudios' not in por[1], 'el año 01 no es de los del estudio (00, 04, 08, 12, 16 y 20)'
    assert [v[0] for v in vistos] == ['contingencias', 'confiabilidad'] * 2
    # Con la lista vacía, ninguno: la segunda corrida de la web no repite los del año sin obras.
    vistos.clear()
    informe, rc = guion.ejecutar(app, _plan(anios=[0, 4], casos_por_anio=True, anios_estudios=[],
                                            estudios_por_anio=['contingencias']))
    assert rc == 0 and not vistos and all('estudios' not in a for a in informe['anios'])
    _dobles(guion, monkeypatch, vistos, falla='contingencias')
    informe, rc = guion.ejecutar(app, _plan(anios=[0], casos_por_anio=True,
                                            estudios_por_anio=['contingencias', 'confiabilidad', 'otro']))
    est = informe['anios'][0]['estudios']
    assert rc == 0 and 'RuntimeError' in est['contingencias']['motivo'] and est['confiabilidad']['red']
    assert 'desconocido' in est['otro']['motivo']


def test_072_rf163_cada_alternativa_se_mide_con_su_obra_sola_y_la_obra_no_se_queda(guion, monkeypatch):
    """072:RF-163 — arts. 5.3.1 y 17 c.3: en los años 04 a 20 desde su entrada, la alternativa activa solo su variación
    en «Sin proyecto», da tensión por barra, cargabilidad por elemento y los estudios con su obra, y la desactiva."""
    app = _proyecto_con_casos(monkeypatch, 'Obra_A')
    vistos: list = []
    _dobles(guion, monkeypatch, vistos)
    alts = [{'codigo': 'AL01', 'alimentador': 'F1', 'anio': 4, 'variaciones': ['Obra_A']},
            {'codigo': 'AL02', 'alimentador': 'F1', 'anio': 8, 'variaciones': ['Borrada']}]
    informe, rc = guion.ejecutar(app, _plan(anios=[0, 4, 8], casos_por_anio=True, anios_estudios=[],
                                            estudios_por_anio=['confiabilidad'], alternativas_por_anio=alts))
    assert rc == 0, informe
    por = {a['anio']: a for a in informe['anios']}
    assert 'alternativas' not in por[0], 'el año 00 es el diagnóstico: las alternativas entran desde el 04'
    a4 = por[4]['alternativas']
    assert set(a4) == {'AL01'}, 'la del año 08 no entra en el 04'
    assert a4['AL01']['variaciones'] == ['Obra_A'] and a4['AL01']['converge']
    assert a4['AL01']['tensiones'] and set(a4['AL01']['cargabilidad']) == {'lineas', 'transformadores'}
    assert a4['AL01']['estudios']['confiabilidad']['red']['F1']['saifi'] == 3.0
    assert por[8]['alternativas']['AL02'] == {'alimentador': 'F1', 'variaciones': [], 'sin_aplicar': ['Borrada'],
                                              'converge': None,
                                              'motivo': 'ninguna variación de la alternativa está en el proyecto'}
    assert vistos and all(v[1] == ['Obra_A'] for v in vistos), 'los estudios de la alternativa ven solo su obra'
    assert 'Obra_A' not in {v.loc_name for v in app.GetActiveNetworkVariations()}


def test_072_rf160_la_contingencia_dice_la_carga_sin_atender_o_por_que_no(guion, monkeypatch):
    """072:RF-160 — art. 8.4: la carga sin atender es la cabecera intacta menos la que queda; sin convergencia o sin
    cabecera queda vacía con su motivo, nunca 0. El N-1 es el de la spec 012 sobre el caso activo."""
    _tiene(guion, 'contingencia_para_pide', 'estudio_contingencias')
    intacto = {'F1': {'cabecera_kw': 900.0}}
    c = guion.contingencia_para_pide({'alimentador': 'F1', 'contingencia': 'F1_L2', 'converge': True,
                                      'medidas': {'F1': {'cabecera_kw': 300.0, 'vm_min': 0.91, 'sin_tension': ['B7']}}},
                                     intacto)
    assert c['kw_sin_atender'] == pytest.approx(600.0) and c['barras_sin_tension'] == 1 and c['motivo'] is None
    nc = guion.contingencia_para_pide({'alimentador': 'F1', 'contingencia': 'F1_L3', 'converge': False}, intacto)
    assert nc['kw_sin_atender'] is None and 'no converge' in nc['motivo']
    sin = guion.contingencia_para_pide({'alimentador': 'F1', 'contingencia': 'X', 'converge': True}, {})
    assert sin['kw_sin_atender'] is None and 'cabecera' in sin['motivo']

    def contingencias(app, plan, alims, feeders, informe, cancelado):
        informe['contingencias'] = [{'alimentador': 'F1', 'contingencia': 'F1_L2', 'converge': True,
                                     'medidas': {'F1': {'cabecera_kw': 500.0}}}]
        return None

    monkeypatch.setitem(sys.modules, 'estudios_pf', SimpleNamespace(
        _contingencias=contingencias, medidas=lambda alims, feeders, converge: intacto))
    monkeypatch.setattr(guion, 'Alimentadores', lambda app, proyecto, feeders: None)
    r = guion.estudio_contingencias(None, None, {}, ['F1'], lambda: False)
    assert r['contingencias'][0]['kw_sin_atender'] == pytest.approx(400.0) and r['motivo'] is None


def test_072_rf161_la_confiabilidad_activa_sus_datos_solo_durante_el_estudio(guion, monkeypatch):
    """072:RF-161 — art. 13.2: la variación de datos de confiabilidad de la 012 se activa para el estudio del año y se
    desactiva al terminar, aunque el estudio falle."""
    _tiene(guion, 'estudio_confiabilidad')
    app = _proyecto_con_casos(monkeypatch, 'Datos de confiabilidad')
    durante = []

    def fiabilidad(app_, plan, alims, feeders, informe):
        durante.append(sorted(x.loc_name for x in app_.GetActiveNetworkVariations()))
        informe['red'] = {'F1': {'saifi': 2.0, 'fiable': True}}
        return None

    monkeypatch.setitem(sys.modules, 'confiabilidad_pf', SimpleNamespace(
        VARIACION='Datos de confiabilidad', fiabilidad=fiabilidad,
        con_datos=lambda a: 'Datos de confiabilidad' in {x.loc_name for x in a.GetActiveNetworkVariations()}))
    monkeypatch.setattr(guion, 'Alimentadores', lambda app_, proyecto, feeders: None)
    r = guion.estudio_confiabilidad(app, app.proyecto, {}, ['F1'], lambda: False)
    assert durante == [['Datos de confiabilidad']] and r['red']['F1']['saifi'] == 2.0
    assert not app.GetActiveNetworkVariations(), 'la variación de datos no se queda activa'


def test_072_rf162_las_fallas_de_la_049_se_corren_y_el_cortocircuito_vuelve_a_su_estado(guion, monkeypatch):
    """072:RF-162 — arts. 8.4 y 10 b.08: con el plan de fallas de la spec 049, cada falla con su traza y el estado de
    sus dispositivos; los atributos del cortocircuito vuelven a su valor; sin plan, ninguna falla y su motivo."""
    _tiene(guion, 'estudio_protecciones')

    class _Com:
        def __init__(self):
            self.attrs = {'iopt_shc': '3psc', 'shcobj': None}

        def GetAttribute(self, a):
            return self.attrs.get(a)

        def SetAttribute(self, a, v):
            self.attrs[a] = v

    shc, traza = _Com(), _Com()
    app = SimpleNamespace(GetFromStudyCase=lambda n: {'ComShc': shc, 'ComShctrace': traza}[n])

    def definir(app_, shc_, falla, atributos):
        shc_.SetAttribute('iopt_shc', falla['tipo'])
        return 'la barra no está en el proyecto' if falla['id'] == 'f2' else None

    monkeypatch.setitem(sys.modules, 'protecciones_pf', SimpleNamespace(
        _por_nombre=lambda app_, clases: {'R1': object()}, _definir_falla=definir,
        _capturar=lambda t, d: {'estado': 'evaluada', 'dispositivos': [{'id': 'R1', 'estado': 'disparo'}]}))
    plan = {'protecciones': {'atributos_comshc': {'tipo': 'iopt_shc'}, 'dispositivos': [{'id': 'R1'}, {'id': 'R9'}],
                             'fallas': [{'id': 'f1', 'tipo': '2psc', 'ubicacion': 'B1'},
                                        {'id': 'f2', 'tipo': 'spgf', 'ubicacion': 'B9'}]}}
    r = guion.estudio_protecciones(app, None, plan, ['F1'], lambda: False)
    assert [f['estado'] for f in r['fallas']] == ['evaluada', 'no_evaluada'] and r['faltan'] == ['R9']
    assert r['fallas'][1]['motivo'] == 'la barra no está en el proyecto'
    assert shc.attrs['iopt_shc'] == '3psc', 'el cortocircuito vuelve a como estaba'
    assert 'sin plan de fallas' in guion.estudio_protecciones(app, None, {}, ['F1'], lambda: False)['motivo']


# ------------------------------------------------------------------ evaluación técnica y diagnóstico
def _anios_medidos():
    medida = {'alimentador': 'F1', 'variaciones': ['Obra_A'], 'converge': True, 'vm_min': 0.97,
              'tensiones': {'B1': 0.99, 'B2': 0.97}, 'cargabilidad': {'lineas': {'L1': 70.0}, 'transformadores': {'T1': 85.0}},
              'problemas': [], 'estudios': {'confiabilidad': {'red': {'F1': {'saifi': 2.0, 'saidi': 4.0,
                                                                             'ens_kwh': 500.0, 'fiable': True}}}}}
    est = {'contingencias': {'contingencias': [{'alimentador': 'F1', 'elemento': 'F1_L2', 'converge': True,
                                                'kw_sin_atender': 300.0, 'vm_min': 0.9}]},
           'protecciones': {'fallas': [{'id': 'f1', 'tipo': '3psc', 'ubicacion': 'B1', 'estado': 'evaluada',
                                        'dispositivos': [{'id': 'R1', 'estado': 'disparo'},
                                                         {'id': 'F7', 'estado': 'no_arranco'}]}]},
           'confiabilidad': {'red': {'F1': {'saifi': 5.0, 'saidi': 9.0, 'ens_kwh': 2000.0, 'fiable': True}}}}
    return [{'anio': 0, 'por_alimentador': {'F1': {'vm_min': 0.96}}, 'problemas': [], 'estudios': est},
            {'anio': 4, 'por_alimentador': {'F1': {'vm_min': 0.93}}, 'problemas': [],
             'estudios': {'protecciones': {'fallas': [], 'motivo': 'sin plan de fallas'}},
             'alternativas': {'AL01': medida}}]


def test_072_rf164_la_evaluacion_tecnica_usa_la_alternativa_medida_con_su_obra(tmp_path):
    """072:RF-164 — arts. 5.3.1, 13.2 y 17 c.3: la alternativa medida con su obra sola da su tensión, su cargabilidad,
    su factibilidad y su confiabilidad con la obra (también si cambia la topología); los resultados por barra y por
    elemento van al anexo de evaluación técnica."""
    alt = _modulo('convertersmartgrid.aplicacion.pide_alternativas')
    _tiene(alt, 'resultados_por_alternativa')
    obra = {'codigo': 'AL01', 'alternativa': 'enlace_alimentadores', 'alimentador': 'F1', 'anio': 4}
    filas = alt.evaluacion_tecnica([obra], _anios_medidos(),
                                   {'F1': {'saifi': 5.0, 'saidi': 9.0, 'ens_kwh': 2000.0, 'fiable': True}})
    f4 = next(f for f in filas if f['anio'] == 4)
    assert f4.get('medida') is True and f4['vm_min'] == 0.97 and f4['cargabilidad_max_pct'] == 85.0
    assert f4['factible'] is True and f4['variaciones'] == ['Obra_A']
    assert f4['confiabilidad']['con'] == {'saifi': 2.0, 'saidi': 4.0, 'ens_kwh': 500.0}
    assert f4['confiabilidad']['sin']['saifi'] == 5.0 and f4['confiabilidad']['medida'] is True
    res = alt.resultados_por_alternativa(_anios_medidos())
    assert {'codigo': 'AL01', 'anio': 4, 'clase': 'barra', 'elemento': 'B2', 'valor': 0.97, 'unidad': 'p.u.'} in res
    assert {'codigo': 'AL01', 'anio': 4, 'clase': 'transformadores', 'elemento': 'T1', 'valor': 85.0,
            'unidad': '%'} in res


def test_072_rf169_los_estudios_de_cada_anio_van_al_informe_y_a_la_seguridad_de_suministro():
    """072:RF-169 — arts. 10 b.08, 10 b.10 y 10 c.04: la contingencia, la protección y la confiabilidad de cada año
    con su caso; un estudio que no se corrió dice por qué; el N-1 del diagnóstico llega a la seguridad de suministro."""
    alt = _modulo('convertersmartgrid.aplicacion.pide_alternativas')
    _tiene(alt, 'estudios_del_diagnostico', 'contingencias_del_diagnostico')
    e = alt.estudios_del_diagnostico(_anios_medidos())
    assert e['contingencia'][0]['kw_sin_atender'] == 300.0 and e['contingencia'][0]['caso'] == 'sin'
    p = e['proteccion'][0]
    assert p['disparan'] == ['R1'] and p['no_arrancan'] == ['F7'] and p['anio'] == 0
    assert e['confiabilidad'][0]['saifi'] == 5.0
    assert e['motivos'] == [{'anio': 4, 'caso': 'sin', 'estudio': 'protecciones', 'motivo': 'sin plan de fallas'}]
    cont = alt.contingencias_del_diagnostico({'anios': _anios_medidos()})['contingencias']
    assert cont[0]['elemento'] == 'F1_L2' and cont[0]['anio'] == 0
    assert alt.contingencias_para_pide(alt.contingencias_del_diagnostico({'anios': _anios_medidos()}))[0][
        'kw_sin_atender'] == 300.0


# ------------------------------------------------------------------ datos de la empresa desde la red cargada
def _cargas():
    base = {'alimentador': 'F1', 'sistema': 'S1'}
    return ([{**base, 'suministro': f'C{i}', 'sed': 'SED1', 'tipo': 'BT5B', 'kwh': 100.0, 'usuarios': 1, 'kw': 1.0,
              'kva': 2.0, 'anio_alta': 2010 + i} for i in range(10)]
            + [{**base, 'suministro': 'G1', 'sed': '', 'tipo': 'MT3', 'kwh': 9_000.0, 'usuarios': 1, 'kw': 400.0,
                'kva': 500.0, 'anio_alta': 2015},
               {**base, 'suministro': 'X1', 'sed': 'SED2', 'tipo': 'Residencial', 'kwh': None, 'usuarios': 1,
                'kw': 1.0, 'kva': None, 'anio_alta': None}])


def test_072_rf165_el_mercado_sale_de_la_red_cargada_con_lo_deducido_dicho():
    """072:RF-165 — arts. 7.3, 10 b.04 y 10 c.02: ventas y usuarios por sector y opción tarifaria, ingreso a BT, grandes
    consumidores y factor de carga desde las cargas de la fuente; sin el periodo de la energía, las ventas en MW.h quedan
    vacías con su motivo y los repartos sí salen."""
    de = _modulo('convertersmartgrid.aplicacion.pide_datos_empresa')
    _tiene(de, 'mercado_de_la_red', 'cargas_de_modelo')
    m = de.mercado_de_la_red(_cargas(), anio_base=2026, periodo_energia='mensual',
                             cabeceras_kw={'F1': 1_000.0}, perdidas_kw={'F1': 50.0})
    assert m['por_opcion_tarifaria']['MT3']['ventas_mwh_anio'] == pytest.approx(9_000.0 * 12 / 1000)
    assert m['ingreso_bt_mwh_anio'] == pytest.approx(1_000.0 * 12 / 1000)
    assert [g['suministro'] for g in m['grandes_consumidores']] == ['G1']
    assert m['factor_carga']['F1'] == pytest.approx(10_000.0 * 12 / (1_000.0 * 8760))
    assert m['perdidas_potencia_pct']['F1'] == pytest.approx(5.0)
    assert m['usuarios_por_anio'][2019] == 11 and m['tasa_usuarios'] is not None
    assert any('sin energía' in x for x in m['motivos']) and any('sin año de alta' in x for x in m['motivos'])
    assert {x['campo'] for x in m['deducidos']} >= {'nivel de tensión de la venta', 'gran consumidor'}
    sin = de.mercado_de_la_red(_cargas(), anio_base=2026)
    assert sin['ingreso_bt_mwh_anio'] is None and sin['por_nivel']['BT']['participacion_pct'] == pytest.approx(10.0)
    assert any('periodo de la energía' in x for x in sin['motivos'])
    modelo = SimpleNamespace(feeder_id='F9', loads=[SimpleNamespace(feeder='F9', customer_number='C1', sed_code='S',
                                                                    customer_type='BT5B', kwh=5, customers=2,
                                                                    p_mw=0.002, connected_kva=3, year=2001)])
    assert de.cargas_de_modelo(modelo, sistema='S9')[0] == {
        'alimentador': 'F9', 'sistema': 'S9', 'suministro': 'C1', 'sed': 'S', 'tipo': 'BT5B', 'kwh': 5.0,
        'usuarios': 2, 'kw': 2.0, 'kva': 3.0, 'anio_alta': 2001}


def test_072_rf166_el_estado_y_la_antiguedad_salen_de_la_fuente_o_se_deducen_marcados():
    """072:RF-166 — arts. 8.3 y 10 b.09: el dato de la fuente manda; si no, el alta más antigua de los suministros de la
    SED y el estado por su edad frente a la vida útil, marcados como deducidos; sin altas, vacío con su motivo."""
    de = _modulo('convertersmartgrid.aplicacion.pide_datos_empresa')
    _tiene(de, 'instalaciones_de_la_red')
    seds = [{'sed': 'SED1', 'alimentador': 'F1', 'sistema': 'S1', 'kva': 100.0},
            {'sed': 'SED2', 'alimentador': 'F1', 'sistema': 'S1', 'kva': 50.0},
            {'sed': 'SED3', 'alimentador': 'F1', 'sistema': 'S1', 'kva': 50.0}]
    r = de.instalaciones_de_la_red(seds, _cargas(), anio_00=2026, vida_util_anios=30,
                                   de_la_fuente={'SED3': {'anio_instalacion': 1980, 'estado': 'Malo'}})
    por = {(f['clase'], f['codigo']): f for f in r['instalaciones']}
    s1 = por[('sed', 'SED1')]
    assert (s1['anio_instalacion'], s1['origen_anio'], s1['estado'], s1['origen_estado']) == (2010, 'deducido',
                                                                                             'regular', 'deducido')
    assert por[('sed', 'SED2')]['anio_instalacion'] is None and por[('sed', 'SED2')]['motivo']
    s3 = por[('sed', 'SED3')]
    assert (s3['anio_instalacion'], s3['origen_anio'], s3['estado'], s3['origen_estado']) == (1980, 'fuente', 'malo',
                                                                                             'fuente')
    assert por[('alimentador', 'F1')]['anio_instalacion'] == 1980
    assert r['resumen_por_sistema']['S1'] == {'bueno': 0, 'regular': 1, 'malo': 1, 'sin_dato': 1}
    assert de.instalaciones_de_la_red(seds, _cargas(), anio_00=2026, vida_util_anios=None)['motivos']


def test_072_rf167_las_habilitaciones_urbanas_entran_al_rubro_de_ampliacion_deducidas():
    """072:RF-167 — art. 12.4 a): los usuarios nuevos de cada año del PIDE por el crecimiento de las altas de BT, con la
    potencia y los kVA por usuario de su alimentador; entran en la propuesta como ampliación, marcadas deducidas."""
    de = _modulo('convertersmartgrid.aplicacion.pide_datos_empresa')
    _tiene(de, 'habilitaciones_urbanas')
    seds = [{'sed': 'SED1', 'alimentador': 'F1', 'kva': 100.0}, {'sed': 'SED2', 'alimentador': 'F1', 'kva': 50.0}]
    # Altas de 2010 a 2019: con el año base 2016, de 2 usuarios en 2011 a 7 en 2016.
    alts, avisos = de.habilitaciones_urbanas(_cargas(), seds, anio_base=2016, anios_pide=[4, 5])
    assert not avisos and [a['anio'] for a in alts] == [4, 5]
    a = alts[0]
    assert a['rubro'] == 'ampliacion_reforzamiento' and a['deducido'] is True and a['alternativa'] == 'nueva_sed'
    assert a['kw_nuevos'] == pytest.approx(a['usuarios'] * 1.0)            # 11 kW de BT entre 11 usuarios
    assert a['kva_sed'] == pytest.approx(a['usuarios'] * 150.0 / 11)
    _alts, avisos = de.habilitaciones_urbanas(_cargas()[:1], seds, anio_base=2026, anios_pide=[4])
    assert _alts == [] and avisos
    from convertersmartgrid.aplicacion import pide_economia as ec

    assert 'habilitaciones' in inspect.signature(ec.propuesta_pide).parameters
    plan = {'tasa_regulada': 0.12, 'tasa_privada': 0.10, 'vida_util_anios': 30, 'horizonte_anios': 20,
            'anios_pide': [4, 5, 6, 7], 'pesos_art_15_3': {'crecimiento_demanda': 1}}
    p = ec.propuesta_pide({'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 500.0}, 'problemas': []}]}, plan,
                          costos={'nueva_sed': {'costo_unitario': 20_000.0, 'unidad': 'Und', 'obras': 1,
                                                'denominacion': 'SED nueva'}},
                          bancos_kvar=None, habilitaciones=alts, factor_carga=0.5)
    hab = [o for o in p['obras'] if o.get('causa') == 'usuarios_nuevos']
    assert len(hab) == 2 and all(o['rubro'] == 'ampliacion_reforzamiento' and o.get('deducido') for o in hab)
    # La propuesta las ordena por prioridad: se comparan por su año.
    assert {o['anio']: o['kw_nuevos'] for o in hab} == pytest.approx({x['anio']: x['kw_nuevos'] for x in alts})


# ------------------------------------------------------------------ costeo por armados (14.1 a, 17 c.4)
@dataclass(frozen=True)
class _Costo:
    componentes: dict


class _Tabla:
    """La interfaz de ``costos_fuentes.TablaCostos`` que usa ``calcular_vnr``: ``filas`` y ``resolver``."""

    def __init__(self, costos: dict):
        self.filas = {k: _Costo({'total': v}) for k, v in costos.items()}
        self.fuente = SimpleNamespace(huella='h' * 64)

    def resolver(self, codigo, tension, estructura, sector, subfamilia='', tipo=''):
        return self.filas.get((codigo, tension, estructura, sector)), ''


def test_072_rf168_cada_alternativa_se_costea_por_armados_con_el_sicodi():
    """072:RF-168 — arts. 14.1 a) y 17 c.4: el metrado por armado de cada obra con los códigos del Anexo 2 de la Guía
    del VNR y su costo estándar del SICODI; una partida sin costo deja la obra sin total con su motivo, y lo que no se
    arma con el Anexo 2 lo dice."""
    co = _modulo('convertersmartgrid.adaptadores.pide_costeo')
    from convertersmartgrid.aplicacion.vad.vnr_adaptacion import letra_de_postes
    from convertersmartgrid.aplicacion.vad.vnr_guia import cargar_anexo2
    from convertersmartgrid.dominio.registro_normativo import cargar_registro

    a2 = cargar_anexo2(RAIZ / 'config' / 'vnr' / 'anexo2_codigos.json')
    reg = cargar_registro(RAIZ / 'config' / 'normativa' / 'rcd_232_2017.json')
    postes, cita = letra_de_postes(reg, 'urbano_alta', 'MT', a2)
    assert postes == 'C' and cita
    armados = {'conductor_mt': {'material': 'AA Desnudo', 'seccion_mm2': 50}, 'tipo_sed': 'Monoposte 3ø',
               'kv_bt': 0.38}
    obras = [{'codigo': 'AL01', 'alternativa': 'cambio_seccion', 'km': 1.5, 'kv': 10.0},
             {'codigo': 'AL02', 'alternativa': 'nueva_sed', 'kva_sed': 27.0, 'kv': 10.0},
             {'codigo': 'AL03', 'alternativa': 'set_nueva', 'kv': 10.0}]
    items, huecos = co.metrado_por_armados(obras[0], anexo2=a2, armados=armados, postes=postes)
    assert [(i.codigo, i.cantidad, i.tension, i.secundario) for i in items] == [('AA05003', 1.5, 'D', 'C')]
    assert not huecos
    tabla = _Tabla({('AA05003', 'D', 'C', 'ST2'): 20_000.0})
    r = {c['codigo']: c for c in co.costeo_por_armados(obras, anexo2=a2, tabla_costos=tabla, sector_sicodi='ST2',
                                                       registro=reg, postes=postes, armados=armados)}
    assert r['AL01']['total'] == pytest.approx(30_000.0) and r['AL01']['completo']
    assert r['AL01']['partidas'][0]['codigo'] == 'AA05003' and r['AL01']['huella_costos'] == 'h' * 64
    assert r['AL02']['partidas'][0]['codigo'] == 'SM03004' and r['AL02']['total'] is None
    assert r['AL02']['huecos'], 'la SED sin costo en la tabla queda sin total y lo dice'
    assert r['AL03']['partidas'] == [] and 'Anexo 2' in r['AL03']['huecos'][0]
    sin = co.metrado_por_armados(obras[0], anexo2=a2, armados=None, postes=postes)
    assert sin[0] == [] and 'planificacion.armados' in sin[1][0]


# ------------------------------------------------------------------ informe y sustento (10.b, 10.c, 17.b, 17.c)
def _datos(entregable, **extra):
    exp = _modulo('convertersmartgrid.adaptadores.expediente_pide')
    admite = {f for f in getattr(exp.DatosExpediente, '__dataclass_fields__', {})}
    nuevos = {'estudios', 'resultados_alternativas', 'mercado', 'instalaciones', 'costeo_armados', 'motivo_costeo'}
    assert nuevos <= admite, f'DatosExpediente no admite {sorted(nuevos - admite)}'
    obra = {'codigo': 'AL01', 'alternativa': 'cambio_seccion', 'alimentador': 'F1', 'anio': 4, 'rubro': 'mejoramiento',
            'sistema': 'S1'}
    alt = _modulo('convertersmartgrid.aplicacion.pide_alternativas')
    de = _modulo('convertersmartgrid.aplicacion.pide_datos_empresa')
    seds = [{'sed': 'SED1', 'alimentador': 'F1', 'sistema': 'S1', 'kva': 100.0}]
    base = dict(entregable=entregable, empresa='Empresa Sintética', anio_presentacion=2027, anio_base=2026,
                obras=[obra], anios=_anios_medidos(), formatos={}, propuesta={'obras': [obra]}, plan={},
                sistemas=['S1'], estudios=alt.estudios_del_diagnostico(_anios_medidos()),
                resultados_alternativas=alt.resultados_por_alternativa(_anios_medidos()),
                mercado=de.mercado_de_la_red(_cargas(), anio_base=2026, periodo_energia='mensual'),
                instalaciones=de.instalaciones_de_la_red(seds, _cargas(), anio_00=2026, vida_util_anios=30))
    base.update(extra)
    return exp, exp.DatosExpediente(**base)


def test_072_rf169_el_informe_dice_el_mercado_el_estado_la_contingencia_y_la_proteccion():
    """072:RF-165, 072:RF-166, 072:RF-168, 072:RF-169 — art. 10 b.04, b.08, b.09 y b.10 y 17 b.09: cada epígrafe lleva
    lo medido o deducido, y el costeo por armados dice por qué no se hizo."""
    exp, d = _datos('largo_plazo')
    cont = {c[0]: c for c in exp.contenido_informe(d)}
    assert any('Ingreso a baja tensión' in t for t in cont['10.b.04'][2])
    assert any('Protección y seccionamiento: 1 fallas' in t for t in cont['10.b.08'][2])
    assert any('Estado y antigüedad' in t for t in cont['10.b.09'][2])
    assert any('Operación en contingencia' in t and '1 dejan carga' in t for t in cont['10.b.10'][2])
    exp, d = _datos('pide', motivo_costeo='el espacio no tiene un SICODI registrado')
    cont = {c[0]: c for c in exp.contenido_informe(d)}
    assert any('Costeo por armados: el espacio no tiene un SICODI' in t for t in cont['17.b.09'][2])


def test_072_rf164_rf168_el_sustento_lleva_los_resultados_por_barra_el_mercado_y_el_costeo(tmp_path):
    """072:RF-164, 072:RF-165, 072:RF-168, 072:RF-169 — arts. 10 c.02, 10 c.04, 17 c.3 y 17 c.4: cada anexo con su
    fichero; el costeo por armados cuenta solo con alguna obra metrada."""
    exp, d = _datos('pide', costeo_armados=[{'codigo': 'AL01', 'partidas': [{'codigo': 'AA05003'}], 'total': 1.0,
                                              'completo': True}])
    out = exp._anexos_calculados(tmp_path, d, 't1')
    nombres = {k: [p.name for p in v] for k, v in out.items()}
    assert 'resultados_por_barra_t1.json' in nombres['evaluacion_tecnica']
    assert 'informacion_comercial_t1.json' in nombres['mercado']
    assert nombres['costos_inversion'] == ['costeo_por_armados_t1.json']
    diag = json.loads((tmp_path / 'sustento' / 'diagnostico_t1.json').read_text(encoding='utf-8'))
    assert diag['estudios']['contingencia'] and diag['instalaciones']['instalaciones']
    comercial = json.loads((tmp_path / 'sustento' / 'informacion_comercial_t1.json').read_text(encoding='utf-8'))
    assert 'registros' not in comercial and comercial['por_opcion_tarifaria']
    exp, d = _datos('pide', costeo_armados=[{'codigo': 'AL01', 'partidas': [], 'total': None, 'completo': False}])
    assert 'costos_inversion' not in exp._anexos_calculados(tmp_path / 'b', d, 't2')


# ------------------------------------------------------------------ formatos del Anexo (10.c.01)
def test_072_rf171_el_formato_01_va_con_la_forma_del_anexo_en_el_libro_que_se_entrega(tmp_path):
    """072:RF-171 — arts. 7.8 y 10 c.01: el Formato N° 01 de cada sistema con su cabecera y las columnas de MT y BT
    del Anexo; lo que la empresa no trae (el ingreso a BT) queda vacío con su motivo, nunca 0."""
    from openpyxl import load_workbook

    anexo = _modulo('convertersmartgrid.aplicacion.pide_anexo')
    _tiene(anexo, 'formato_01_del_estudio')
    assert 'hojas_anexo' in inspect.signature(anexo.escribir_formatos_del_anexo).parameters
    planas = [['Sistema Uno', 2025, 100.0, None, None], ['Sistema Uno', 2026, 110.0, None, 10.0],
              ['Sistema Uno', 2027, 121.0, 0.025, 10.0]]
    hojas = anexo.formato_01_del_estudio(planas, empresa='Empresa Sintética',
                                         sistemas={'S1': {'nombre': 'Sistema Uno', 'sector': 'ST2'}}, anio_base=2026)
    assert set(hojas) == {'S1'}
    ruta = anexo.escribir_formatos_del_anexo(tmp_path / 'f.xlsx', empresa='Empresa Sintética', obras=[],
                                             sistema_de={'F1': 'S1'}, hojas_anexo={'F01': hojas})
    f01 = list(load_workbook(ruta)['F01 S1'].iter_rows(values_only=True))
    assert f01[2][:3] == ('Sistema Eléctrico', 'Código:', 'S1') and f01[2][6] == 'ST2'
    assert 'MT Energía MW.h' in f01[3] and 'BT Energía MW.h' in f01[3]
    fila_00 = next(f for f in f01 if f[0] == 2026)
    assert fila_00[1] == '00' and fila_00[3] == 110.0 and fila_00[8] is None
    assert any(f[0] == 'Hueco' and f[1] == 'BT' for f in f01)


def test_072_rf171_el_libro_de_formatos_y_el_de_la_tabla_3_no_se_pisan():
    """072:RF-171 — art. 10 c.01: el libro de los quince formatos se escribe con otro nombre que el de la Tabla N° 3 y
    los Formatos N° 02 a 04 del Anexo, y los dos van al anexo de formatos del expediente."""
    from convertersmartgrid.presentacion.web import services as sv

    fuente = inspect.getsource(sv._expedientes_del_pide)
    assert "f'pide_anexo_{token}.xlsx'" not in fuente, 'el libro de formatos pisaba al de la Tabla N° 3'
    assert 'libro_anexo' in inspect.signature(sv._expedientes_del_pide).parameters
    assert 'formato_01_del_estudio' in fuente and 'anexos=' in fuente


# ------------------------------------------------------------------ la web (072:RF-170)
def test_072_rf170_la_web_pide_los_estudios_y_mide_cada_alternativa_sin_repetir(tmp_path):
    """072:RF-170 — la web pide a DIgSILENT los estudios de cada año, con el plan de fallas de la 049 si se corrió;
    la corrida con obras mide cada alternativa con su obra sola sin repetir los estudios del año sin obras, que se
    conservan en el informe."""
    from convertersmartgrid.presentacion.web import services as sv

    _tiene(sv, '_estudios_del_pide', '_plan_de_protecciones', '_plan_con_obras', '_con_los_estudios_del_anio',
           '_datos_de_la_red_del_pide', '_costeo_del_pide')
    ws = SimpleNamespace(out_dir=tmp_path, root=tmp_path)
    assert sv._estudios_del_pide(ws, 'P') == {'estudios_por_anio': ['contingencias', 'confiabilidad']}
    carpeta = sv._carpeta_protecciones(ws, 'P')
    carpeta.mkdir(parents=True)
    plan_049 = {'atributos_comshc': {'tipo': 'iopt_shc'}, 'dispositivos': [{'id': 'R1'}],
                'fallas': [{'id': 'f1'}], 'caso': 'Sin proyecto', 'rol': 'sin_proyecto'}
    (carpeta / 'plan_sin_proyecto.json').write_text(json.dumps(plan_049), encoding='utf-8')
    e = sv._estudios_del_pide(ws, 'P')
    assert e['estudios_por_anio'][-1] == 'protecciones' and e['protecciones']['fallas'] == [{'id': 'f1'}]
    obras = [{'codigo': 'AL01', 'alimentador': 'F1', 'anio': 4, 'variacion_autonoma': 'PIDE_AL01'},
             {'codigo': 'AL02', 'alimentador': 'F1', 'anio': 5}]
    p = sv._plan_con_obras({'anios': [0, 4]}, obras, [{'variacion': 'PIDE_AL01', 'anio': 4}])
    assert p['anios_estudios'] == [] and p['alternativas_por_anio'] == [
        {'codigo': 'AL01', 'alimentador': 'F1', 'anio': 4, 'variaciones': ['PIDE_AL01']}]
    con = sv._con_los_estudios_del_anio({'anios': [{'anio': 0}, {'anio': 4, 'estudios': {'x': 1}}]},
                                        {'anios': [{'anio': 0, 'estudios': {'contingencias': {}}},
                                                   {'anio': 4, 'estudios': {'y': 2}}]})
    assert con['anios'][0]['estudios'] == {'contingencias': {}} and con['anios'][1]['estudios'] == {'x': 1}
    fuente = inspect.getsource(sv.pide_ejecutar)
    for paso in ('_estudios_del_pide(', '_plan_con_obras(', '_datos_de_la_red_del_pide(', 'habilitaciones=',
                 'evaluacion_tecnica(', 'datos_red=', 'libro_anexo='):
        assert paso in fuente, f'pide_ejecutar no hace {paso}'


def test_072_rf170_protecciones_deja_su_plan_para_el_pide(tmp_path, monkeypatch):
    """072:RF-170 — la pestaña de protecciones guarda el plan de fallas que corre, para que el PIDE lo repita en cada
    año del estudio; aunque DIgSILENT falle, el plan queda."""
    from convertersmartgrid.presentacion.web import services as sv

    _tiene(sv, '_plan_de_protecciones')
    ws = SimpleNamespace(out_dir=tmp_path, root=tmp_path)
    monkeypatch.setattr(sv, '_guion_pf', lambda *a, **k: (1, {'error': 'sin licencia'}, tmp_path / 'r.txt'))
    plan = {'project': 'P', 'rol': 'sin_proyecto', 'caso': 'Sin proyecto', 'fallas': [{'id': 'f1'}],
            'dispositivos': [{'id': 'R1'}], 'atributos_comshc': {'tipo': 'iopt_shc'}}
    sv.protecciones_ejecutar(ws, SimpleNamespace(log=lambda *_: None), plan)
    assert sv._plan_de_protecciones(ws, 'P') == {'atributos_comshc': {'tipo': 'iopt_shc'},
                                                 'dispositivos': [{'id': 'R1'}], 'fallas': [{'id': 'f1'}]}


def test_072_rf170_la_confiabilidad_y_el_n1_del_diagnostico_llegan_a_la_propuesta(tmp_path):
    """072:RF-169, 072:RF-170 — sin estudio de la 012 guardado, la confiabilidad del año 00 que midió el PIDE; las
    contingencias del N-1 del diagnóstico van a la seguridad de suministro."""
    from convertersmartgrid.presentacion.web import services as sv

    avisos: list[str] = []
    conf, cont = sv._suministro_para_el_pide(SimpleNamespace(out_dir=tmp_path), 'P', {'anios': _anios_medidos()},
                                             avisos)
    assert (conf.get('F1') or {}).get('saifi') == 5.0 and not avisos, 'la confiabilidad del año 00 no llega'
    assert cont[0]['elemento'] == 'F1_L2' and cont[0]['kw_sin_atender'] == 300.0


def test_072_rf170_los_datos_de_la_red_y_el_costeo_salen_del_espacio(tmp_path, monkeypatch):
    """072:RF-165 a 072:RF-168, 072:RF-170 — el mercado, las instalaciones y las habilitaciones salen de los modelos de
    la red del espacio; sin SICODI o sin un estudio VNR de un solo sector, el costeo por armados dice por qué."""
    from convertersmartgrid.dominio import model as dm
    from convertersmartgrid.presentacion.web import services as sv

    _tiene(sv, '_datos_de_la_red_del_pide', '_costeo_del_pide')
    cargas = [SimpleNamespace(feeder='F1', customer_number=f'C{i}', sed_code='SED1', customer_type='BT5B', kwh=100,
                              customers=1, p_mw=0.001, connected_kva=2, year=2015 + i) for i in range(12)]
    modelo = SimpleNamespace(feeder_id='F1', loads=cargas, seds=[SimpleNamespace(code='SED1', design_kva=100.0)])
    monkeypatch.setattr(sv, '_dataset_for_feeder', lambda ws, a: None)
    monkeypatch.setattr(dm, 'build_feeder_model', lambda *a, **k: modelo)
    avisos: list[str] = []
    r = sv._datos_de_la_red_del_pide(SimpleNamespace(out_dir=tmp_path, root=tmp_path), ['F1'], {'F1': 'S1'},
                                     {'anios': [{'anio': 0, 'cabeceras_kw': {'F1': 50.0}}]},
                                     {'periodo_energia_cargas': 'mensual', 'vida_util_anios': 30,
                                      'anios_pide': [4, 5, 6, 7]}, 2026, avisos)
    assert r['mercado']['usuarios'] == 12 and r['mercado']['factor_carga']['F1'] is not None
    assert r['instalaciones']['instalaciones'][0]['anio_instalacion'] == 2015
    assert [h['anio'] for h in r['habilitaciones']] == [4, 5, 6, 7]
    ws = SimpleNamespace(out_dir=tmp_path, root=tmp_path)
    lista, motivo = sv._costeo_del_pide(ws, [], {}, [])
    assert lista == [] and 'SICODI' in motivo
    from convertersmartgrid.aplicacion import fuentes_empresa

    monkeypatch.setattr(fuentes_empresa, 'vigente', lambda raiz, clase: SimpleNamespace(
        ruta_rel='s.xlsx', periodo='R-1', nombre='sicodi'))
    (tmp_path / 'vnr').mkdir()
    (tmp_path / 'vnr' / 'resultado_vnr.json').write_text(json.dumps({'sector': 'urbano_alta',
                                                                     'sector_sicodi': 'ST2, ST3'}), encoding='utf-8')
    lista, motivo = sv._costeo_del_pide(ws, [], {}, [])
    assert lista == [] and 'un solo sector' in motivo
    from convertersmartgrid.aplicacion import costos_fuentes

    (tmp_path / 'vnr' / 'resultado_vnr.json').write_text(json.dumps(
        {'sector': 'urbano_alta', 'sector_sicodi': 'ST2', 'moneda': 'USD', 'inventario': {'corte': '2025-12-31'}}),
        encoding='utf-8')
    monkeypatch.setattr(costos_fuentes, 'leer_sicodi',
                        lambda *a, **k: _Tabla({('AA05003', 'D', 'C', 'ST2'): 20_000.0}))
    lista, motivo = sv._costeo_del_pide(ws, [{'codigo': 'AL01', 'alternativa': 'cambio_seccion', 'km': 2.0,
                                              'kv': 10.0}],
                                        {'armados': {'conductor_mt': {'material': 'AA Desnudo', 'seccion_mm2': 50}}},
                                        [])
    assert motivo is None and lista[0]['total'] == pytest.approx(40_000.0)

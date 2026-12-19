"""Troncal nueva desde su celda en 120 y 240 mm², sección escalonada y el instante de la máxima de un cliente fijo.

Chincha (2026-12-13): el usuario pidió que la troncal nueva con celda pruebe 120 y 240 mm² (042:RF-196), que el oráculo
pruebe una sección hasta un tramo y otra hasta otro (042:RF-197), y que CA101 se recalibre en el instante de la máxima del
mes de su cliente Cliente A 100-001, con las demás fijas coincidentes en ese instante (039:RF-55).
"""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from convertersmartgrid.aplicacion import escalera_optima as eo
from convertersmartgrid.aplicacion.catalog import conductores_de_troncal_nueva, nombre_de_ficha
from convertersmartgrid.presentacion.web import services

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import sistema_web  # noqa: E402


def test_042_rf196_la_troncal_nueva_se_prueba_con_120_y_luego_con_240(monkeypatch, tmp_path):
    """042:RF-196 — los conductores aéreos normalizados desde 120 mm², de menor a mayor; el cable y los delgados no."""
    assert conductores_de_troncal_nueva(['AA05003D', 'AA07003D', 'AA24003D', 'AA12003D', 'N212003D']) == [
        'AA12003D', 'AA24003D']
    assert conductores_de_troncal_nueva([]) == []
    assert nombre_de_ficha('AA24003D', 22.9) == 'AA24003D_22_9kV_FICHA'
    assert nombre_de_ficha('AA12003D', 10) == 'AA12003D_10kV_FICHA'

    from convertersmartgrid.dominio import perfil_empresa
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: (
        {'escalera': {'secciones_normalizadas': ['AA07003D', 'AA12003D', 'AA24003D']}}, []))
    monkeypatch.setattr(services, '_ruta_de_medicion', lambda nombre: tmp_path / nombre)
    pedidos = []

    def probar(*a, max_ramas, codigo=None, **k):
        if k.get('por_carga'):                    # 118:RF-27: la troncal hasta las cargas, antes y aparte
            return {'cumple': False, 'motivos': []}
        pedidos.append(codigo)
        return {'cumple': codigo in cumplen, 'motivos': [f'con {codigo}']}
    monkeypatch.setattr(services, '_probar_un_expreso', probar)
    ws, ctx = SimpleNamespace(obras_aplicadas=[]), SimpleNamespace(log=lambda m: None)

    def correr():
        pedidos.clear()
        return services._probar_alimentador_nuevo(ws, ctx, 'P', ['TM105'], [{'alimentador': 'TM105'}], 1, capex=None,
                                                  alimentadores_nuevos=1, anio_casos=None, nombre='Z', oraculo=None)
    cumplen = {'AA12003D'}
    assert correr()['cumple'] and pedidos == ['AA12003D'], 'con 120 basta: no se prueba 240'
    cumplen = {'AA24003D'}
    assert correr()['cumple'] and pedidos == ['AA12003D', 'AA24003D'], 'sin 120, 240'
    cumplen = set()
    r = correr()
    assert not r['cumple'] and pedidos == ['AA12003D', 'AA24003D']


def _tipo(nombre, amperios, kv=10.0):
    return {'nombre': nombre, 'clase': 'TypLne', 'origen': 'proyecto',
            'datos': {'uline': kv, 'sline': amperios / 1000, 'cohl_': 1}}


def test_042_rf199_lo_que_fallo_con_120_no_salta_la_troncal_de_240():
    """042:RF-199 — el salto por zonas parecidas cuenta solo lo que falló con un conductor de la misma sección o mayor;
    lo medido con 120 mm², o sin sección guardada, no salta la troncal de 240 mm². Chincha (2026-12-15): la zona 1 saltó
    la troncal de 240 por las de 120 y acabó en la SET nueva."""
    from convertersmartgrid.dominio import modelo_obras as mo
    problema = {'kw_nuevas': 8000.0, 'cargas': 3.0}
    con_120 = [mo.fila_expreso('S', g, 'troncal_unica', problema, False, seccion_mm2=120) for g in ('S/A1', 'S/A2')]
    viejas = [mo.fila_expreso('S', g, 'troncal_unica', problema, False) for g in ('S/A3', 'S/A4')]
    assert mo.expreso_sin_exito_en_similares(con_120, 'troncal_unica', problema, 'S/B', seccion_mm2=120)
    assert mo.expreso_sin_exito_en_similares(con_120 + viejas, 'troncal_unica', problema, 'S/B', seccion_mm2=240) is None
    con_240 = [mo.fila_expreso('S', g, 'troncal_unica', problema, False, seccion_mm2=240) for g in ('S/A5', 'S/A6')]
    assert mo.expreso_sin_exito_en_similares(con_240, 'troncal_unica', problema, 'S/B', seccion_mm2=120), \
        'lo que falló con 240 sí dice que con 120 tampoco'


def test_042_rf200_con_obras_propias_la_ronda_vuelve_a_su_escalera_antes_de_la_set():
    """042:RF-200 — una escalera guardada que terminó en la SET nueva salta la ronda solo si el alimentador no tiene
    obras propias aplicadas; con ellas (CA101 con sus ternas hacia la carga de su cliente) la ronda la repite desde sus obras."""
    previo = {'resultado': 'a_set_nueva'}
    obra = {'project': 'P', 'variacion': 'Obra_terna_AL1', 'obra': {'clase': 'terna', 'alimentador': 'AL1'}}
    assert services.salta_la_ronda(SimpleNamespace(obras_aplicadas=[]), 'P', 'AL1', previo)
    assert not services.salta_la_ronda(SimpleNamespace(obras_aplicadas=[obra]), 'P', 'AL1', previo)
    assert not services.salta_la_ronda(SimpleNamespace(obras_aplicadas=[]), 'P', 'AL1', {'resultado': 'cumple'})


def test_042_rf201_con_proyecto_frente_a_sin_no_son_cambios_del_operador():
    """042:RF-201 — lo del operador va en «Sin proyecto» y se toma como dado. «Con proyecto» frente a «Sin proyecto» son
    las cargas y obras del conversor: el escaneo no lo lee, la huella de la escalera no lo lleva y la ronda solo mira las
    obras aplicadas (Chincha, 2026-12-15: 28 cambios de la terna de CA101 leídos como manuales reabrieron su escalera)."""
    import inspect
    from pathlib import Path

    from convertersmartgrid.aplicacion import escaneo

    assert 'caso' not in inspect.signature(services.escanear_alimentadores).parameters
    assert list(inspect.signature(services.salta_la_ronda).parameters) == ['ws', 'project', 'f', 'previo']
    for nombre in ('cambios_a_mano_en_con', 'huellas_de_lo_manual'):
        assert not hasattr(services, nombre), nombre
    for nombre in ('cambios_del_operador_en_con', 'con_su_variacion'):
        assert not hasattr(escaneo, nombre), nombre
    guion = (Path(__file__).resolve().parents[1] / 'tools' / 'escanear_alimentador_pf.py').read_text(encoding='utf-8')
    assert 'en_con_frente_al_sin' not in guion and "plan.get('caso')" not in guion
    assert 'manual_en_con' not in inspect.getsource(services)

    previo = {'resultado': 'a_set_nueva'}
    obra = {'project': 'P', 'variacion': 'Obra_terna_AL1', 'obra': {'clase': 'terna', 'alimentador': 'AL1'}}
    assert services.salta_la_ronda(SimpleNamespace(obras_aplicadas=[]), 'P', 'AL1', previo)
    assert not services.salta_la_ronda(SimpleNamespace(obras_aplicadas=[obra]), 'P', 'AL1', previo)


def test_042_rf197_seccion_mayor_hasta_un_tramo_y_menor_hasta_la_carga():
    """042:RF-197 — en el camino, la mayor desde la cabecera hasta el corte y la menor desde allí; cada una solo en los
    tramos más delgados que ella y que lleven su corriente."""
    tramos = [{'nombre': f'T{i}', 'largo_m': 1000.0, 'corriente_a': 80.0, 'inom_a': 150.0, 'desde': f'B{i}',
               'hasta': f'B{i + 1}', 'fases': 3} for i in range(6)]
    aptos = [_tipo('AA07003D_10kV_FICHA', 230), _tipo('AA12003D_10kV_FICHA', 330), _tipo('AA24003D_10kV_FICHA', 520)]
    vs = eo._secciones_escalonadas('CA101', tramos, aptos)
    assert vs, 'no se propuso ninguna sección escalonada'
    for v in vs:
        assert v.escalones == ('seccion',) and len(v.obras) == 2
        a, b = v.obras
        assert a['tramos'] and b['tramos'] and a['tramos'][-1] < b['tramos'][0], v.nombre
        assert set(a['tramos']) | set(b['tramos']) == {t['nombre'] for t in tramos}
        assert v.cantidades['seccion'] == 6.0
    pares = {(v.obras[0]['tipo']['nombre'], v.obras[1]['tipo']['nombre']) for v in vs}
    assert ('AA24003D_10kV_FICHA', 'AA12003D_10kV_FICHA') in pares
    assert all(m != n for m, n in pares)
    cortes = {len(v.obras[0]['tramos']) for v in vs}
    assert cortes == {2, 4}, 'cortes a un tercio y a dos tercios del camino'
    # Un tramo que la menor no lleva no entra con ella.
    caliente = [*tramos[:5], {**tramos[5], 'corriente_a': 400.0}]
    assert eo._secciones_escalonadas('CA101', caliente, aptos) == [], 'el último tramo solo lo lleva la de 240'
    # CA101: la troncal ya es de 120 mm² hasta su cliente grande y más delgada después; los cortes se miden en la continuación.
    ca101 = [{**t, 'nombre': f'R{i}', 'inom_a': 330.0} for i, t in enumerate(tramos[:3])] + [
        {**t, 'nombre': f'S{i}'} for i, t in enumerate(tramos)]
    con_120 = [v for v in eo._secciones_escalonadas('CA101', ca101, aptos)
               if v.obras[0]['tipo']['nombre'] == 'AA12003D_10kV_FICHA']
    assert con_120, '120 mm² hasta cierta parte de la continuación y otra menor después'
    assert {tuple(v.obras[0]['tramos']) for v in con_120} == {('S0', 'S1'), ('S0', 'S1', 'S2', 'S3')}
    assert all(v.obras[1]['tipo']['nombre'] == 'AA07003D_10kV_FICHA' for v in con_120)
    assert eo._secciones_escalonadas('CA101', tramos[:2], aptos) == []
    assert eo._secciones_escalonadas('CA101', tramos, aptos[:1]) == []


def test_042_rf198_seccion_sin_bancos_primero_y_con_bancos_solo_si_no_basta(monkeypatch):
    """042:RF-198 — con el alimentador en ``seccion_antes_que_bancos``: la sección sola si cumple aunque los bancos sean
    más baratos; si ninguna sin bancos cumple, la sección con bancos antes que los bancos solos. Sin la clave, la regla
    general (la más barata).

    087:RF-111: lo que DIgSILENT confirma en bloque es la variante más barata que el oráculo da por buena, con su
    costo anual; sin ninguna buena, ninguna."""
    v = {n: SimpleNamespace(nombre=n, escalones=e) for n, e in
         (('b', ('bancos',)), ('s', ('seccion',)), ('bs', ('bancos', 'seccion')))}
    e_or = {'orden': list(v.values()), 'tabla': [{'nombre': 'b', 'cumple': True, 'costo_anual': 1.0},
                                                 {'nombre': 's', 'cumple': True, 'costo_anual': 5.0},
                                                 {'nombre': 'bs', 'cumple': True, 'costo_anual': 3.0}]}
    assert services._la_del_oraculo_en_bloque(e_or)[0].nombre == 'b'
    assert services._la_del_oraculo_en_bloque(e_or, True)[0].nombre == 's'
    e_or['tabla'][1]['cumple'] = False
    assert services._la_del_oraculo_en_bloque(e_or, True)[0].nombre == 'bs'
    # 087:RF-111: sin ninguna buena del oráculo, o si ya cumple sin obra, nada que aplicar en bloque.
    assert services._la_del_oraculo_en_bloque({**e_or, 'tabla': [{**x, 'cumple': False} for x in e_or['tabla']]}) is None
    assert services._la_del_oraculo_en_bloque({**e_or, 'ya_cumple': True}) is None
    from convertersmartgrid.dominio import perfil_empresa
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {'seccion_antes_que_bancos': ['CA101']})
    assert services.seccion_antes_que_bancos('CA101') and not services.seccion_antes_que_bancos('TM105')
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    assert not services.seccion_antes_que_bancos('CA101')


def test_039_rf55_el_instante_es_la_maxima_del_mes_del_cliente():
    """039:RF-55 — el cliente se halla por su nombre (uno solo; ambiguo, ninguno) y su fecha pasa a ISO."""
    cruzados = [{'nombre': 'Cliente A 100-002', 'radial': 'CA101', 'alimentador_maxima': 'CA101',
                 'fecha_registro': '16/04/2026 11:45'},
                {'nombre': 'Cliente A 100-001', 'radial': 'CA101', 'alimentador_maxima': 'CA101',
                 'fecha_registro': '08/04/2026 19:30'},
                {'nombre': 'Otro', 'radial': 'CA105', 'alimentador_maxima': 'CA105', 'fecha_registro': '01/04/2026 10:00'}]
    assert sistema_web.fila_del_cliente(cruzados, 'CA101', 'cliente  a') is None, 'dos «Cliente A»: no se elige'
    assert sistema_web.fila_del_cliente(cruzados, 'CA101', 'Cliente A 100-001')['fecha_registro'] == '08/04/2026 19:30'
    assert sistema_web.fila_del_cliente(cruzados, 'CA101', 'Otro') is None, 'de otro alimentador'
    assert sistema_web.fecha_iso('08/04/2026 19:30') == '2026-04-08 19:30:00'
    assert sistema_web.fecha_iso('2026-04-08 19:30:00') == '2026-04-08 19:30:00'
    assert sistema_web.fecha_iso('mañana') is None
    # La máxima del mes del libro de clientes: «día 16 05:15», con el mes de la máxima del alimentador.
    assert sistema_web.fecha_iso('día 16 05:15', mes='2026-04') == '2026-04-16 05:15:00'
    assert sistema_web.fecha_iso('día 16 05:15') is None
    assert sistema_web.fecha_iso('día 31 05:15', mes='2026-04') is None

    class Web:
        def post(self, ruta, json=None, timeout=None):
            assert ruta == '/demanda/clientes/cruzar' and json['criterio'] == 'maximo_mes'
            assert list(json['maximas']) == ['CA101']
            return {'cruzados': cruzados}
    res = {'resultados': [{'alimentador': 'CA101', 'fecha': '2026-04-16 11:45:00', 'kw': 5937.75},
                          {'alimentador': 'CA105', 'fecha': '2026-04-10 12:00:00', 'kw': 100.0}]}
    assert sistema_web.instante_del_cliente(Web(), res, '2026', 'CA101', 'Cliente A 100-001') == '2026-04-08 19:30:00'
    assert sistema_web.instante_del_cliente(Web(), {'resultados': []}, '2026', 'CA101', 'Cliente A 100-001') is None


def test_039_rf56_con_un_anio_el_instante_es_la_maxima_del_anio_del_cliente():
    """039:RF-56 — con el año entero, el mes de mayor potencia del cliente; a igualdad, el primero; un mes sin libro no
    para la búsqueda. El caso real: la hoja de abril era la copia de la de marzo (los dos con «día 16 05:15»)."""
    por_mes = {'2026-02': 1451.6, '2026-03': 1582.3, '2026-04': 1582.3, '2026-05': 1541.7}

    class Web:
        meses = []

        def post(self, ruta, json=None, timeout=None):
            mes = json['maximas']['CA101']['fecha'][:7]
            self.meses.append(mes)
            if mes not in por_mes:
                raise RuntimeError('sin libro de clientes de ese mes')
            return {'cruzados': [{'nombre': 'Cliente A 100-001', 'radial': 'CA101', 'alimentador_maxima': 'CA101',
                                  'fecha_registro': 'día 16 05:15', 'p_registro_kw': por_mes[mes]}]}
    web = Web()
    res = {'resultados': [{'alimentador': 'CA101', 'fecha': '2026-04-16 11:45:00', 'kw': 5937.75}]}
    assert sistema_web.instante_del_cliente(web, res, '2026', 'CA101', 'Cliente A 100-001') == '2026-03-16 05:15:00'
    assert len(web.meses) == 12
    # Con un mes, como antes: el mes de la cabecera.
    assert sistema_web.instante_del_cliente(Web(), res, '2026-04', 'CA101', 'Cliente A 100-001') == '2026-04-16 05:15:00'


def test_042_rf202_con_barras_bajas_la_troncal_entera_entra_en_la_seccion_y_la_terna():
    """042:RF-202 — sin barras bajas, solo los caminos de las cargas; con ellas, también toda la troncal (CA101)."""
    troncal = [{'nombre': f'T{i}'} for i in range(5)]
    d = {'troncal': troncal, 'indices': {'B': 1}, 'caminos': {'B': [{'nombre': 'T0'}, {'nombre': 'R1'}]}}
    assert [t['nombre'] for t in services.tramos_para_la_escalera(d, ['B'])] == ['T0', 'R1']
    assert [t['nombre'] for t in services.tramos_para_la_escalera({**d, 'bajas': [{'barra': 'X'}]}, ['B'])] == [
        'T0', 'T1', 'T2', 'T3', 'T4', 'R1']
    # Sin caminos, la troncal hasta la carga más lejana (063:RF-32 no aplica).
    assert [t['nombre'] for t in services.tramos_para_la_escalera({**d, 'caminos': {}}, ['B'])] == ['T0', 'T1']
    assert services.tramos_para_la_escalera({**d, 'caminos': {}, 'indices': {}}, ['B']) == []


def _conjunta_simulada(monkeypatch, memo, obras_aplicadas, reactivadas):
    """La conjunta con DIgSILENT simulado: lo que se pide a cada guion y lo que se dice en el registro."""
    p = SimpleNamespace(tension_min_pu=0.95, cargabilidad_max_pct=100.0, migrar_a_kv=None)
    monkeypatch.setattr(services, 'obras_escalera', lambda *a, **k: {'p': p, 'anio_casos': 2026, 'sorteos': [],
                                                                 'perfil': {}, 'valle': None})
    cargas = [{'variacion': 'Carga_A_CA101_1', 'alimentador': 'CA101', 'barra': 'B1'},
              {'variacion': 'Carga_B_TM105_1', 'alimentador': 'TM105', 'barra': 'B2'}]
    monkeypatch.setattr(services, '_cargas_nuevas_aplicadas', lambda *a: cargas)
    monkeypatch.setattr(services, 'carpeta_de', lambda *a: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a: {})
    planes = []

    def guion(_ws, _ctx, _g, plan, nombre, args):
        planes.append((nombre, plan))
        if nombre == 'conjunto_datos':
            return 0, {'variaciones_activas': ['Obra_terna_CA101', *reactivadas], 'reactivadas': reactivadas}, None
        return 0, {'conjunto': {'cumple': True, 'fraccion': 1.0}}, None
    monkeypatch.setattr(services, '_guion_pf', guion)
    registro = []
    ctx = SimpleNamespace(log=registro.append)
    ws = SimpleNamespace(obras_aplicadas=obras_aplicadas)
    c = services.confirmar_conjunto(ws, ctx, 'P', ['CA101', 'TM105'], memo=memo)
    return c, planes, registro


def test_042_rf203_la_conjunta_reactiva_las_obras_apagadas_sin_rehacerlas(monkeypatch):
    """042:RF-203 — Chincha (2026-12-15): las obras aplicadas de CA101 apagadas se piden reactivar; las de otro proyecto
    y las del operador no."""
    obras = [{'project': 'P', 'variacion': 'Obra_terna_CA101', 'origen': 'escalera'},
             {'project': 'P', 'variacion': 'Obra_seccion_CA101', 'origen': 'escalera'},
             {'project': 'Otro', 'variacion': 'Obra_terna_CA105', 'origen': 'escalera'},
             {'project': 'P', 'variacion': 'Obra_banco_TM102', 'origen': 'operador'}]
    c, planes, registro = _conjunta_simulada(monkeypatch, {}, obras, ['Obra_seccion_CA101'])
    datos = dict(planes)['conjunto_datos']
    assert datos['reactivar_obras'] == ['Obra_terna_CA101', 'Obra_seccion_CA101']
    assert any('reactivadas sin rehacerlas: Obra_seccion_CA101' in r for r in registro)
    assert c.get('cumple') and not c.get('faltan_obras')


def test_042_rf204_la_conjunta_se_mide_sin_las_cargas_que_van_a_la_zona(monkeypatch):
    """042:RF-204 — Chincha (2026-12-15): la carga de TM105 que impide converger no entra en la conjunta."""
    memo = {'partida_no_converge': {'culpables': {}, 'a_set_nueva': {'Carga_B_TM105_1': 'TM105'}}}
    _c, planes, registro = _conjunta_simulada(monkeypatch, memo, [], [])
    for nombre, plan in planes:
        assert plan['apartar_variaciones'] == ['Carga_B_TM105_1'], nombre
    assert dict(planes)['conjunto_datos']['barras'] == {'CA101': ['B1'], 'TM105': []}
    assert any('sin Carga_B_TM105_1' in r and 'etapa de zona' in r for r in registro)
    _c, planes, _r = _conjunta_simulada(monkeypatch, {}, [], [])
    assert all(plan['apartar_variaciones'] == [] for _n, plan in planes)


def test_118_rf26_la_rama_trasladada_se_refuerza_antes_de_la_set_nueva(monkeypatch):
    """118:RF-26 — Chincha (2026-12-15): el expreso llegaba a la rama y las cargas nuevas seguían en su conductor viejo;
    el flujo no convergía y la zona saltaba a la SET nueva. Se refuerza el camino de la rama y se mide otra vez."""
    from convertersmartgrid.dominio import perfil_empresa
    monkeypatch.setattr(perfil_empresa, 'datos_perfil', lambda: {})
    monkeypatch.setattr(perfil_empresa, 'completar_planeamiento', lambda d, *a: ({}, []))
    monkeypatch.setattr(eo, 'parametros', lambda *a, **k: SimpleNamespace(
        tension_min_pu=0.95, cargabilidad_max_pct=100.0, migrar_a_kv=None))
    monkeypatch.setattr(services, 'carpeta_de', lambda *a: 'C')
    monkeypatch.setattr(services, 'native_action_context', lambda *a: {})
    monkeypatch.setattr(services, '_r_km_de_ficha', lambda tipo: 0.15)
    monkeypatch.setattr(services, 'set_nueva_proponer', lambda *a, **k: {
        'ramas': [{'alimentador': 'TM105', 'nodo': 'N', 'destino': ['B'], 'kw_existente': 10.0}],
        'obras': [{'expreso': {'alimentadores_nuevos': [{'feeder': 'X1', 'tipo': 'T240', 'alimentador': 'TM105'}]}}]})

    def linea(i, a, b, r):
        return {'id': i, 'clase': 'ElmLne', 'desde': a, 'hasta': b, 'cerrada': True, 'km': 1.0, 'r_ohm': r}
    grafo = {'ramas': [linea('L1', 'N', 'M', 0.663), linea('L2', 'M', 'B', 0.15), linea('L3', 'M', 'Z', 0.663)]}
    pedidas, medidas = [], []

    def guion(_ws, _ctx, _g, plan, nombre, args):
        if args == ('--oraculo-datos',):
            return 0, {'grafo': grafo}, None
        medidas.append(nombre)
        cumple = bool(pedidas) and refuerzo_basta
        return 0, {'anios': {'0': {'cumple': cumple, 'motivos': [] if cumple else [motivo]}}}, None
    monkeypatch.setattr(services, '_guion_pf', guion)
    monkeypatch.setattr(services, 'obra_anadir', lambda ws, o: pedidas.append(o) or {'id': 'o1'})
    monkeypatch.setattr(services, 'obras_ejecutar', lambda *a, **k: {'informe': {'obras': [{'clase': 'seccion'}]}})

    def correr(por_carga=False):
        pedidas.clear(), medidas.clear()
        registro = []
        r = services._probar_un_expreso(SimpleNamespace(obras_aplicadas=[]), SimpleNamespace(log=registro.append), 'P',
                                        ['TM105'], [{'alimentador': 'TM105', 'barra': 'B'}], 1, capex=None,
                                        alimentadores_nuevos=1, anio_casos=None, nombre='Z', oraculo=None, max_ramas=1,
                                        por_carga=por_carga)
        return r, ' '.join(registro)
    motivo, refuerzo_basta = 'no converge', True
    r, texto = correr()
    assert r['cumple'] and len(medidas) == 2 and pedidas[0]['tramos'] == ['L1'], 'solo el tramo delgado del camino'
    assert pedidas[0]['tipo']['nombre'] == 'T240' and 'rama trasladada' in texto and 'solo 1 tramos' not in texto
    motivo, refuerzo_basta = 'la carga nueva en B queda a 0.91 p.u.', False
    r, _t = correr()
    assert not r['cumple'] and len(medidas) == 2, 'con el refuerzo tampoco: va a la SET nueva'
    # La troncal que llega a las cargas no tiene rama que reforzar.
    r, _t = correr(por_carga=True)
    assert not r['cumple'] and len(medidas) == 1 and not pedidas


def test_118_rf26_la_resistencia_de_la_troncal_sale_de_su_ficha():
    """118:RF-26 — la ficha del catálogo del proyecto da la resistencia por kilómetro; otro tipo, ninguna."""
    r_240, r_120 = (services._r_km_de_ficha(nombre_de_ficha(c, 10)) for c in ('AA24003D', 'AA12003D'))
    assert 0 < r_240 < r_120
    assert services._r_km_de_ficha('OTRO_TIPO') is None

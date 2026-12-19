"""Spec 118: el catálogo único de obras del conversor, común a todos los sistemas (RF-34 a RF-46)."""
from __future__ import annotations

import json
import sqlite3

import pytest

from convertersmartgrid.aplicacion import catalogo_obras as co

COSTOS = {'cambio_seccion': {'costo_unitario': 20.0, 'unidad': 'km', 'origen': 'capex'},
          'nueva_terna': {'costo_unitario': 35.0, 'unidad': 'km', 'origen': 'capex'},
          'nuevo_alimentador': {'costo_unitario': 40.0, 'unidad': 'km', 'origen': 'perfil'},
          'bancos': {'costo_unitario': 9.0, 'unidad': 'Und', 'origen': 'sicodi'}}


def _tipo(nombre, kv, inom_ka, r=0.3):
    return {'nombre': nombre, 'clase': 'TypLne', 'datos': {'uline': kv, 'sline': inom_ka, 'rline': r, 'xline': 0.4},
            'origen': 'proyecto', 'proyecto': 'P'}


def _base(tmp_path, tipos=None, bancos=None):
    ruta = tmp_path / 'catalogo_obras.sqlite'
    co.ampliar(co.desde_la_preparacion(tipos or [_tipo('AA070_10', 10.0, 0.235), _tipo('AA120_10', 10.0, 0.34)],
                                       {10.0: 450.0} if bancos is None else bancos, COSTOS), ruta, fecha='2026-12-15')
    return ruta


def test_118_rf46_todas_las_obras_del_conversor_estan_en_la_escalera(tmp_path):
    """118:RF-46 — la migración, la transferencia, el traslado, el alimentador y la troncal nuevos, la sección al
    calibre superior y un conductor más por fase, cada una con la clase de obras_pf que la construye."""
    from convertersmartgrid.aplicacion.obras_pf import CLASES

    tipos = {t['tipo']: t for t in co.tipos_de_obra(tmp_path / 'c.sqlite')}
    for t in ('migracion', 'transferencia', 'traslado', 'alimentador_nuevo', 'troncal_nueva', 'seccion_superior',
              'conductor_por_fase', 'banco', 'regulador', 'transformador_sed', 'set_nueva'):
        assert t in tipos and tipos[t]['clase'] in CLASES, t
    assert list(tipos)[-1] == 'set_nueva'
    assert co.tipo_de_obra({'clase': 'terna'}) == 'conductor_por_fase'
    assert co.tipo_de_obra({'clase': 'expreso', 'kv_destino': 22.9}) == 'troncal_nueva'
    assert co.tipo_de_obra({'clase': 'expreso'}) == 'alimentador_nuevo'


def test_118_rf45_las_acciones_son_las_del_entorno_de_los_madrl():
    """118:RF-45 — el contrato y los escalones son los del entorno de obras; cada acción, un escalón."""
    from convertersmartgrid.adaptadores import madrl_obras

    assert co.CONTRATO_ACCIONES == madrl_obras.CONTRATO_ACCIONES
    assert {t.accion for t in co.TIPOS_DE_OBRA} - {None} == set(madrl_obras.TIPO_DE_ESCALON)


def test_118_rf34_dos_sistemas_comparten_una_base(tmp_path):
    """118:RF-34 — lo que prepara la escalera de un sistema queda para el otro, a su tensión."""
    ruta = _base(tmp_path)
    co.ampliar(co.desde_la_preparacion([_tipo('AA240_229', 22.9, 0.55)], {22.9: 600.0}, COSTOS), ruta)
    assert [o['nombre'] for o in co.candidatas('conductor_por_fase', 22.9, ruta)] == ['AA240_229']
    assert [o['nombre'] for o in co.candidatas('seccion_superior', 10.0, ruta)] == ['AA070_10', 'AA120_10']
    banco = co.candidatas('banco', 10.0, ruta)[0]
    assert (banco['mvar_modulo'], banco['costo_unitario'], banco['fuente_costo']) == (0.45, 9.0, 'sicodi')


def test_118_rf46_la_seccion_sube_desde_el_actual(tmp_path):
    """118:RF-46 — el cambio de sección solo ofrece conductores de más corriente que el del tramo."""
    ruta = _base(tmp_path)
    assert [o['nombre'] for o in co.candidatas('seccion_superior', 10.0, ruta, inom_actual_ka=0.235)] == ['AA120_10']


def test_118_rf36_solo_crece_y_no_cambia_lo_que_ya_esta(tmp_path):
    """118:RF-36 — un conductor nuevo entra; el que estaba no cambia; un costo nuevo se guarda con su fecha."""
    ruta = _base(tmp_path)
    otro = {**COSTOS, 'cambio_seccion': {'costo_unitario': 22.0, 'unidad': 'km', 'origen': 'capex'}}
    n = co.ampliar(co.desde_la_preparacion([_tipo('AA070_10', 10.0, 0.9), _tipo('AA185_10', 10.0, 0.45)], None, otro),
                   ruta, fecha='2026-12-20')
    assert (n['conductores'], n['costos']) == (1, 1)
    assert co.conductores(10.0, ruta)[0]['inom_ka'] == 0.235
    assert co.costos_vigentes(ruta)['cambio_seccion']['costo_unitario'] == 22.0
    assert co.ampliar(co.desde_la_preparacion([], None, otro), ruta, fecha='2026-12-21')['costos'] == 0


def test_118_rf36_una_base_ajena_no_se_pisa(tmp_path):
    """118:RF-36 — un fichero que no es la base es un error: escribir encima borraría lo acumulado."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    ruta.write_text(json.dumps({'otra': 'cosa'}), encoding='utf-8')
    with pytest.raises(sqlite3.DatabaseError):
        co.ampliar(co.desde_la_preparacion([_tipo('AA120_10', 10.0, 0.34)], None, COSTOS), ruta)
    assert json.loads(ruta.read_text(encoding='utf-8')) == {'otra': 'cosa'}


RESULTADOS = {'SISTEMA_A': {
    'ALIM1': {'cumple': True, 'resultado': 'con_obra', 'cuando': '2026-12-14T10:00', 'huella': 'h1',
              'por_feeder': {'cargas': 3, 'kw': 900.0, 'alternativas': [
                  {'nombre': 'troncal nueva', 'elegida': True, 'inversion': 120.0, 'u_min_mt': 0.96, 'plazo': 'largo',
                   'escalones': [], 'obras_propuestas': [
                       {'clase': 'expreso', 'kv_destino': 22.9, 'ramas': ['T9'],
                        'tipo': {'nombre': 'AA120_22_9kV'}},
                       {'clase': 'condensador', 'barra': 'B7', 'q_kvar': 450.0}]},
                  {'nombre': 'bancos', 'elegida': False, 'obras_propuestas': [{'clase': 'condensador'}]}]}},
    'ALIM2': {'cumple': False, 'por_feeder': {'alternativas': []}}}}
DIAG = {'tension': {'previas': [{'barra': 'B1'}], 'provocadas': [{'barra': 'B2'}]},
        'sobrecargas': {'previas': [], 'provocadas': [{'elemento': 'L1'}]}}


def _aplicadas(ruta):
    return co.ampliar_aplicadas(co.aplicadas_desde_resultados(
        RESULTADOS, espacio='e1', diagnosticos={('SISTEMA_A', 'ALIM1'): DIAG},
        kv_de={('SISTEMA_A', 'ALIM1'): 10.0}), ruta)


def test_118_rf38_las_aplicadas_quedan_con_cada_obra_y_su_accion(tmp_path):
    """118:RF-38 — la elegida entra con su diagnóstico y cada obra con su tipo, acción y elementos; no se duplica."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    assert len(_aplicadas(ruta)) == 1 and _aplicadas(ruta) == []
    with sqlite3.connect(ruta) as con:
        filas = con.execute('SELECT tipo, accion, elementos, conductor, kv_destino FROM obras_aplicadas '
                            'ORDER BY orden').fetchall()
    assert filas == [('troncal_nueva', None, '["T9"]', 'AA120_22_9kV', 22.9), ('banco', 'bancos', '["B7"]', None, None)]
    assert co.aplicadas(sistema='SISTEMA_A', ruta=ruta)[0]['problemas']['con_cargas'] == {'tension': ['B2'],
                                                                                          'sobrecarga': ['L1']}


def test_118_rf39_misma_huella_se_reusa_y_otra_se_busca_de_nuevo(tmp_path):
    """118:RF-39 — misma huella: vuelve sin rehacer la escalera; otra: ninguna; y es precedente a su tensión."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    _aplicadas(ruta)
    assert co.vigente('SISTEMA_A', 'ALIM1', 'h1', ruta)['nombre'] == 'troncal nueva'
    assert co.vigente('SISTEMA_A', 'ALIM1', 'h2', ruta) is None
    assert [a['tipos'] for a in co.precedentes(['banco'], 10.0, ruta=ruta)] == [['banco', 'troncal_nueva']]
    assert co.precedentes(['banco'], 60.0, ruta=ruta) == []


def test_118_rf43_el_diagnostico_de_los_dos_casos_separado():
    """118:RF-43 — lo que ya estaba sin cargas y lo que provocan las cargas nuevas, por tipo de problema."""
    assert co.problemas_del_diagnostico(DIAG) == {'sin_cargas': {'tension': ['B1']},
                                                  'con_cargas': {'tension': ['B2'], 'sobrecarga': ['L1']}}


def _red_de_prueba():
    """Un alimentador con caída en la troncal y vecino con maniobra: el diagnóstico pide sección, terna, transferencia,
    traslado, migración, alimentador y troncal nuevos; y uno con una carga lejana, que además pide la SET nueva."""
    from convertersmartgrid.dominio import diagnostico_obras as do

    caida = do.Hallazgo(do.CAIDA_TRONCAL, 4, {'tramos': ('T1',), 'regulador': False})
    vecino = do.Hallazgo(do.TRANSFERENCIA, 6, {'maniobras': ('M1',)})
    lejana = do.Hallazgo(do.CARGA_LEJANA, 1, {'cargas': ('N1',)})
    return {'A1': do.obras_por_diagnostico(do.Diagnostico('A1', (caida, vecino), ())),
            'A2': do.obras_por_diagnostico(do.Diagnostico('A2', (lejana,), ()))}


def _construir(alim, obra, opcion):
    """La candidata que aplicaría el oráculo: una obra con el nombre del catálogo y su costo (10 si no tiene)."""
    from convertersmartgrid.aplicacion import busqueda_global_obras as bg

    costo = opcion.get('costo_unitario')
    return [bg.Candidata(f"{opcion['tipo']}:{opcion['nombre']}", float(costo if costo is not None else 10.0),
                         ({'tipo': opcion['tipo'], 'alimentador': alim},), tramos=obra.elementos,
                         en_maniobra=True if obra.familia in ('transferencia', 'traslado') else None)]


def test_118_rf44_rf48_el_genetico_busca_en_la_base_desde_la_mas_barata(tmp_path):
    """118:RF-44, 118:RF-48 — las familias del diagnóstico de los dos alimentadores con las obras de la base, cada gen de la
    más barata a la más cara; el NSGA-II elige la más barata que cumple y la SET nueva solo entra si nada más cumple."""
    ruta = _base(tmp_path)
    obras = _red_de_prueba()
    familias = co.familias_de_busqueda(obras, {'A1': 10.0, 'A2': 10.0}, _construir, ruta=ruta)
    vistas = {co.TIPO_DE_FAMILIA[f.familia] for f in familias}
    assert {'migracion', 'transferencia', 'traslado', 'alimentador_nuevo', 'troncal_nueva', 'seccion_superior',
            'conductor_por_fase'} <= vistas and 'set_nueva' not in vistas
    assert all([c.costo_anual for c in f.candidatas] == sorted(c.costo_anual for c in f.candidatas) for f in familias)
    semillas = co.semillas_baratas(familias)
    assert all(sum(g) == 1 for g in semillas[:len(familias)])

    def cumple_con(tipos_que_cumplen):
        def evaluar(selecciones):
            out = []
            for sel in selecciones:
                por_alim = {}
                for alim, _, c in sel.elegidas:
                    por_alim.setdefault(alim, set()).add(c.obras[0]['tipo'])
                ok = all(por_alim.get(a, set()) & tipos_que_cumplen[a] for a in tipos_que_cumplen)
                out.append({'cumple': ok, 'perdidas_kw': 1.0})
            return out
        return evaluar

    r = co.buscar(obras, {'A1': 10.0, 'A2': 10.0}, _construir,
                  cumple_con({'A1': {'seccion_superior', 'conductor_por_fase'}, 'A2': {'alimentador_nuevo'}}),
                  ruta=ruta, poblacion=12, generaciones=6, semilla=1)
    elegidas = {(a, c.obras[0]['tipo'], c.nombre) for a, _, c in r.mas_barata.seleccion.elegidas}
    assert elegidas == {('A1', 'seccion_superior', 'seccion_superior:AA070_10'),
                        ('A2', 'alimentador_nuevo', 'alimentador_nuevo:AA070_10')}
    r = co.buscar(obras, {'A1': 10.0, 'A2': 10.0}, _construir,
                  cumple_con({'A1': {'seccion_superior'}, 'A2': {'set_nueva'}}),
                  ruta=ruta, poblacion=12, generaciones=6, semilla=1)
    assert ('A2', 'set_nueva') in {(a, c.obras[0]['tipo']) for a, _, c in r.mas_barata.seleccion.elegidas}

def test_118_rf40_la_cartera_del_pide_amplia_la_base(tmp_path):
    """118:RF-40 — cada obra de una cartera del PIDE entra con su tipo de obra del conversor, y solo una vez."""
    csv_ = tmp_path / 'obras_pide_2026.csv'
    csv_.write_text('pide,codigo,tipo,sistema,alimentador,anio,plazo,costo,moneda,elegida,motivo,fichero,hoja,fila\n'
                    'PIDE 2026,C1,cambio de calibre,S,A1,2027,corto,"1,500.5",US$,sí,caída,f.xlsx,H,2\n'
                    'PIDE 2026,C2,reconectador,S,A2,2028,corto,900,US$,no,,f.xlsx,H,3\n'
                    'PIDE 2026,C3,cambio de tensión,S,A3,2028,largo,10,US$,sí,,f.xlsx,H,4\n', encoding='utf-8')
    ruta = tmp_path / 'catalogo_obras.sqlite'
    obras = co.cartera_desde_csv(csv_, empresa='EMPRESA_X')
    assert [(o['tipo'], o['clase'], o['costo'], o['elegida'], o['periodo']) for o in obras] == [
        ('seccion_superior', 'seccion', 1500.5, True, '2026'), (None, 'proteccion', 900.0, False, '2026'),
        ('migracion', 'migracion', 10.0, True, '2026')]
    assert len(co.ampliar_cartera(obras, ruta)) == 3 and co.ampliar_cartera(obras, ruta) == []
    assert co.resumen(ruta)['cartera'] == {'pide:migracion': 1, 'pide:proteccion': 1, 'pide:seccion_superior': 1}


def test_118_rf40_las_obras_del_f305_de_un_pit_entran_como_transmision(tmp_path):
    """118:RF-40, RF-42 — cada elemento del F-305 con su clase de transmisión, sin acción del entorno de distribución."""
    plan = {'hoja': 'F-305 Alt1', 'libro': 'F-300_400.xlsx', 'sha256': 'abc123abc123ff', 'obras': [
        {'anio': 2027, 'codigo': 'T1', 'elemento': 'Transformador', 'modulo': 'TP-60', 'kv': 60.0, 'total': 1e6,
         'fila': 9},
        {'anio': 2028, 'codigo': 'L1', 'elemento': 'Linea', 'kv': 60.0, 'longitud_km': 12.0, 'total': 2e6, 'fila': 10}]}
    ruta = tmp_path / 'catalogo_obras.sqlite'
    obras = co.cartera_desde_f305(plan, empresa='EMPRESA_X', periodo='PIT_2025_2029')
    assert [(o['clase'], o['costo'], o['entregable']) for o in obras] == [('transformador_at', 1e6, 'pit'),
                                                                         ('transmision', 2e6, 'pit')]
    assert len(co.ampliar_cartera(obras, ruta)) == 2
    assert co.ampliar_cartera(co.cartera_desde_f305(plan, empresa='EMPRESA_X'), ruta) == []
    assert co.dataset_madrl(ruta) == []


def test_118_rf42_el_pide_y_el_pit_van_separados(tmp_path):
    """118:RF-42 — la cartera del PIT no entra en el dataset de distribución, ni la del PIDE en el de transmisión."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    co.ampliar_cartera([{'fuente': 'a', 'codigo': '1', 'tipo': 'seccion_superior', 'clase': 'seccion',
                         'entregable': 'pide'},
                        {'fuente': 'b', 'codigo': '2', 'clase': 'transmision', 'entregable': 'pit'}], ruta)
    assert [e['accion'] for e in co.dataset_madrl(ruta)] == ['seccion']
    assert [e['clase'] for e in co.dataset_madrl(ruta, entregables=co.ENTREGABLES_DE_TRANSMISION)] == ['transmision']
    assert [o['codigo'] for o in co.cartera(entregables=['pit'], ruta=ruta)] == ['2']


def test_118_rf45_la_base_da_al_entorno_lo_que_necesita(tmp_path):
    """118:RF-45 — los parámetros con los campos de ParametrosObras, el prior por acción y el paquete para Colab."""
    from convertersmartgrid.adaptadores import madrl_obras

    ruta = _base(tmp_path)
    _aplicadas(ruta)
    par = co.parametros_del_entorno(ruta=ruta)
    campos = {k: par[k] for k in ('conductores', 'bancos_mvar_por_kv', 'costo_banco', 'costo_seccion_km',
                                  'costo_terna_km', 'costo_regulador')}
    p = madrl_obras.ParametrosObras(tension_min_pu=0.95, tension_max_pu=1.05, cargabilidad_max_pct=100.0,
                                    banco_mvar=0.45, **campos)
    assert p.conductores[0] == ('AA070_10', 10.0, 0.3, 0.4, 0.235) and p.banco_de(10.0) == 0.45
    assert par['tipos_fuera_del_entorno'] == ['alimentador_nuevo', 'troncal_nueva', 'set_nueva']
    prior = co.prior_de_acciones(ruta)
    assert prior['escalones'] == list(madrl_obras.TIPO_DE_ESCALON) and prior['total']['bancos'] == 1.0
    assert prior['por_problema']['sobrecarga']['bancos'] == 1.0
    rutas = co.exportar_para_colab(tmp_path / 'colab', ruta)
    filas = [json.loads(x) for x in rutas['ejemplos.jsonl'].read_text(encoding='utf-8').splitlines()]
    # 118:RF-49: la troncal nueva aún no es una acción del entorno; queda fuera, contada en el resumen.
    assert [(f['tipo'], f['accion'], f['accion_indice'], f['peso']) for f in filas] == [('banco', 'bancos', 0, 1.0)]
    resumen = json.loads(rutas['resumen.json'].read_text(encoding='utf-8'))
    assert resumen['tipos_sin_accion'] == {'troncal_nueva': 1} and resumen['entran'] == 1
    assert json.loads(rutas['parametros_catalogo.json'].read_text(encoding='utf-8'))['contrato'] == 'escalera-v1'


def test_118_rf49_el_dataset_de_madrl_solo_lleva_obras_con_accion_y_sin_repetir(tmp_path):
    """118:RF-49 — un programa de inversión sin tipo, un tipo sin acción del entorno y una obra repetida no entran;
    el resumen dice cuántas quedaron fuera y por qué, y las que entran tienen todas su índice de acción."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    obra = {'tipo': 'seccion_superior', 'clase': 'seccion', 'entregable': 'pide', 'costo': 10.0, 'anio': 2027}
    co.ampliar_cartera([dict(obra, fuente='a', codigo='1'), dict(obra, fuente='b', codigo='2'),
                        {'fuente': 'c', 'codigo': '3', 'clase': 'proteccion', 'entregable': 'pide'},
                        {'fuente': 'd', 'codigo': '4', 'tipo': 'set_nueva', 'clase': 'set', 'entregable': 'pide'}],
                       ruta)
    fuera: dict = {}
    ejemplos = co.dataset_madrl(ruta, fuera=fuera)
    assert [e['accion'] for e in ejemplos] == ['seccion']
    assert all(isinstance(e['accion_indice'], int) for e in ejemplos)
    assert fuera['motivos'] == {co.FUERA_PROGRAMA: 1, co.FUERA_SIN_ACCION: 1, co.FUERA_REPETIDA: 1}
    assert fuera['tipos_sin_accion'] == {'set_nueva': 1} and (fuera['entran'], fuera['leidas']) == (1, 4)


def test_118_rf47_una_sola_via_guarda_y_devuelve_lo_de_la_base(tmp_path):
    """118:RF-47, 118:RF-48 — lo que lee una corrida entra en la base; el oráculo recibe los tipos de otros proyectos con su
    proyecto de origen, los bancos del perfil vigente (uno quitado no vuelve) y, donde su costo es «por confirmar», el
    último firme de la base de la misma empresa, nunca el de otra."""
    ruta = tmp_path / 'catalogo_obras.sqlite'
    co.preparar([_tipo('AA120_10', 10.0, 0.34)], {10.0: 450.0}, COSTOS, proyecto='SISTEMA_A', empresa='E1', ruta=ruta)
    co.preparar([], {10.0: 900.0}, {'nueva_terna': {'costo_unitario': 99.0, 'unidad': 'km', 'origen': 'capex'}},
                empresa='E2', ruta=ruta)
    referencia = {'nueva_terna': {'costo_unitario': 50.0, 'unidad': 'km', 'origen': 'referencia, por confirmar'},
                  'bancos': {'costo_unitario': 11.0, 'unidad': 'Und', 'origen': 'perfil'}}
    r = co.preparar([_tipo('AA070_10', 10.0, 0.235)], None, referencia, proyecto='SISTEMA_B', empresa='E1', ruta=ruta)
    assert [(t['nombre'], t['origen']) for t in r['tipos']] == [('AA070_10', 'proyecto'), ('AA120_10', 'otro')]
    assert r['tipos'][1]['proyecto'] == 'P'
    assert r['bancos_kvar'] is None                                # el perfil vigente no da bancos: no vuelven
    assert r['costos']['bancos'] == referencia['bancos']           # lo firme de la corrida manda
    assert r['costos']['nueva_terna']['costo_unitario'] == 35.0    # el firme de E1, no el 99 de E2
    assert r['costos']['nueva_terna']['origen'].startswith('base de obras (capex')
    assert r['costos']['cambio_seccion']['costo_unitario'] == 20.0
    sin_empresa = co.preparar([], None, referencia, ruta=ruta)
    assert sin_empresa['costos'] == referencia                     # sin empresa no se completa nada
    r = co.preparar([{'nombre': 'SIN_DATOS', 'clase': 'TypLne', 'datos': {}}], None, {}, empresa='E1', ruta=ruta)
    assert 'SIN_DATOS' not in [t['nombre'] for t in r['tipos']]

def test_118_rf47_costos_y_bancos_de_los_agentes_pasan_por_la_base(tmp_path):
    """118:RF-47, 118:RF-48 — la troncal nueva y los agentes costean con la cadena de la escalera, que queda en la base, y
    el banco de cada tensión es el del perfil vigente, también guardado."""
    from types import SimpleNamespace

    ruta = tmp_path / 'catalogo_obras.sqlite'
    p = SimpleNamespace(escala_capex=1.0, costos_unitarios={'bancos': 9.0}, factor_terna_sin_capex=1.5)
    costos = co.costos_de_la_base({}, p, empresa='E1', ruta=ruta)
    assert costos['bancos'] == {'costo_unitario': 9.0, 'unidad': costos['bancos']['unidad'], 'origen': 'perfil'}
    assert co.costos_vigentes(ruta, 'E1')['bancos']['costo_unitario'] == 9.0
    assert co.bancos_de_la_base({13.2: 300.0}, empresa='E1', ruta=ruta) == {13.2: 300.0}
    assert co.bancos_de_la_base(None, empresa='E1', ruta=ruta) is None
    assert co.empresa_del_perfil({'perfil': 'ref'}) == 'ref' and co.empresa_del_perfil({}) == ''

def test_118_rf47_una_sola_via_sin_codigos_dispersos():
    """118:RF-47 — la cadena de costos solo se llama dentro del catálogo y de la escalera; la escalera, la troncal nueva,
    los agentes y el ciclo de aprendizaje pasan por el catálogo, y nadie más lee el banco del perfil para las obras."""
    from pathlib import Path

    raiz = Path(co.__file__).resolve().parents[3]
    paquete = raiz / 'src' / 'convertersmartgrid'
    fuera = []
    for f in [*paquete.rglob('*.py'), *(raiz / 'tools').glob('*.py')]:
        rel = f.relative_to(raiz).as_posix()
        if rel in ('src/convertersmartgrid/aplicacion/catalogo_obras.py',
                   'src/convertersmartgrid/aplicacion/escalera_optima.py'):
            continue
        if 'costos_de_alternativas(' in f.read_text(encoding='utf-8'):
            fuera.append(rel)
    assert fuera == []
    web = paquete / 'presentacion' / 'web'
    services = (web / 'services.py').read_text(encoding='utf-8')
    assert 'catalogo_obras.preparar_escalera(' in services and 'catalogo_obras.costos_de_la_base(' in services
    sombra = (web / 'agente_sombra.py').read_text(encoding='utf-8')
    assert sombra.count('catalogo_obras.bancos_de_la_base(') == 2 and 'catalogo_obras.costos_de_la_base(' in sombra
    ciclo = (raiz / 'tools' / 'preparar_ciclo_aprendizaje.py').read_text(encoding='utf-8')
    assert 'catalogo_obras.bancos_de_la_base(' in ciclo

def test_118_rf15_rf48_genes_desde_las_variantes_de_la_escalera():
    """118:RF-7, RF-15, 118:RF-48 — en el flujo real los genes son las variantes de la escalera de una sola familia pedida por
    el diagnóstico, de la más barata a la más cara; las combinadas las arma el genético y la elegida del oráculo se
    siembra con las candidatas cuyas obras contiene."""
    from types import SimpleNamespace

    from convertersmartgrid.dominio import diagnostico_obras as do

    def v(nombre, *obras, evidencia=False):
        return SimpleNamespace(nombre=nombre, obras=list(obras), solo_evidencia=evidencia)

    banco = {'clase': 'condensador', 'barra': 'B3', 'q_kvar': 300.0}
    seccion = {'clase': 'seccion', 'tramos': ['T1'], 'tipo': {'nombre': 'AA120'}}
    terna = {'clase': 'terna', 'tramos': ['T1'], 'tipo': {'nombre': 'AA070'}}
    nivel = [{'clase': 'migracion', 'ramas': ['T1']}, {'clase': 'tension', 'kv': 22.9}]
    variantes = {'A1': [v('1 banco', banco), v('sección', seccion), v('terna', terna), v('22,9 kV', *nivel),
                        v('banco + sección', banco, seccion), v('2 bancos', banco, evidencia=True)]}
    caida = do.Hallazgo(do.CAIDA_TRONCAL, 4, {'tramos': ('T1',)})
    obras = {'A1': do.obras_por_diagnostico(do.Diagnostico('A1', (caida,), ()))}
    costos = {'1 banco': 5.0, 'sección': 20.0, 'terna': 30.0, '22,9 kV': 80.0}
    fams = co.familias_desde_variantes(variantes, obras, lambda a, x: costos.get(x.nombre))
    assert [(f.familia, [c.nombre for c in f.candidatas]) for f in fams] == [
        ('seccion', ['sección']), ('terna', ['terna']), ('migracion', ['22,9 kV'])]   # el banco no lo pide la caída
    obras['A1'] = obras['A1'] + (do.ObraPorDiagnostico(do.BANCOS, do.REACTIVO, ('B3',)),)
    fams = co.familias_desde_variantes(variantes, obras, lambda a, x: costos.get(x.nombre))
    assert [f.familia for f in fams][0] == 'bancos'
    assert co.genes_de_la_elegida(fams, {'A1': variantes['A1'][4]}) == [1, 1, 0, 0]

def test_118_rf38_la_escalera_guarda_la_elegida_en_la_base_al_terminar(tmp_path):
    """118:RF-38 — al guardar el resultado de un alimentador, su elegida entra en la base de obras (la de la sesión de la
    suite), con sus obras y su huella; un resultado sin elegida no añade nada."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    ws = SimpleNamespace(root=tmp_path / 'espacio', id='esp_prueba')
    por_feeder = RESULTADOS['SISTEMA_A']['ALIM1']['por_feeder']
    antes = len(co.aplicadas(sistema='PROYECTO_RF38'))
    services._guardar_resultado_escalera(ws, 'PROYECTO_RF38', 'ALIM1', 'huella-rf38', por_feeder, 'cumple')
    nuevas = co.aplicadas(sistema='PROYECTO_RF38')
    assert len(nuevas) == antes + 1 and nuevas[-1]['huella'] == 'huella-rf38'
    assert co.vigente('PROYECTO_RF38', 'ALIM1', 'huella-rf38')['nombre'] == 'troncal nueva'

def test_118_rf39_la_escalera_repone_desde_la_base_lo_resuelto_en_otro_espacio(tmp_path):
    """118:RF-39 — la misma huella ya resuelta en otro espacio se repone desde la base sin medir; otra huella, no."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    por_feeder = RESULTADOS['SISTEMA_A']['ALIM1']['por_feeder']
    services._guardar_resultado_escalera(SimpleNamespace(root=tmp_path / 'uno', id='uno'), 'PROYECTO_RF39', 'ALIM1',
                                         'huella-rf39', por_feeder, 'cumple')
    otro = SimpleNamespace(root=tmp_path / 'otro', id='otro')
    previo = services._resultado_escalera_previo(otro, 'PROYECTO_RF39', 'ALIM1', 'huella-rf39')
    assert previo['de_la_base'] and previo['cumple'] and previo['por_feeder']['alternativas'][0]['nombre'] == 'troncal nueva'
    assert services._resultado_escalera_previo(otro, 'PROYECTO_RF39', 'ALIM1', 'otra-huella') is None


def test_118_rf49_la_web_guarda_la_aplicada_con_la_tension_de_su_alimentador(tmp_path, monkeypatch):
    """118:RF-49 — la elegida que la web guarda en la base lleva la tensión nominal del inventario del espacio; antes
    entraba sin ella y el dataset de MADRL perdía ese rasgo."""
    from types import SimpleNamespace

    from convertersmartgrid.presentacion.web import services

    base = tmp_path / 'catalogo_obras.sqlite'
    monkeypatch.setattr(co, 'ruta_catalogo', lambda: base)
    salida = tmp_path / 'esp' / 'output'
    salida.mkdir(parents=True)
    (salida / 'dataset_inventory.json').write_text(json.dumps({'feeders': [{'feeder': 'AL1', 'nominal_kv': 22.9}]}),
                                                    encoding='utf-8')
    ws = SimpleNamespace(id='esp', root=tmp_path / 'esp', out_dir=salida)
    por_feeder = {'alternativas': [{'nombre': 'A1', 'elegida': True, 'escalones': ['bancos'], 'inversion': 10.0,
                                    'obras_propuestas': [{'clase': 'condensador', 'q_kvar': 450.0}]}]}
    services._guardar_resultado_escalera(ws, 'SISTEMA_A', 'AL1', 'h1', por_feeder, 'cumple')
    ejemplos = co.dataset_madrl(base)
    assert [(e['fuente'], e['kv']) for e in ejemplos] == [('aplicada', 22.9)]


def test_118_rf37_el_libro_dice_donde_se_midio_cada_obra_y_con_que_resultado(tmp_path):
    """118:RF-37 — una fila por variante medida en DIgSILENT, con su sistema, su alimentador y su resultado."""
    from openpyxl import load_workbook

    medidas = [{'sistema': 'S1', 'grupo': 'S1/A1', 'cumple': True, 'elegida': True, 'fecha': '2026-12-19',
                'rasgos': {'bancos': 2.0, 'km_seccion': 1.5}, 'digsilent': {'u_min_mt': 0.96, 'carga_max_pct': 80.0}},
               {'sistema': 'S2', 'grupo': 'S2/A9', 'cumple': False, 'motivo_digsilent': ['tension_carga_nueva'],
                'rasgos': {}}]
    libro = load_workbook(co.exportar_excel(tmp_path / 'c.xlsx', _base(tmp_path), variantes=medidas))
    titulos, *filas = libro['Medidas en DIgSILENT'].iter_rows(values_only=True)
    f1, f2 = (dict(zip(titulos, f, strict=True)) for f in filas)
    assert (f1['sistema'], f1['alimentador'], f1['cumple'], f1['u_min_mt'], f1['bancos']) == ('S1', 'A1', True, 0.96, 2.0)
    assert f2['alimentador'] == 'A9' and not f2['cumple'] and f2['motivo'] == 'tension_carga_nueva'


def test_118_rf41_el_conjunto_de_los_madrl_sale_de_la_base_y_sube_con_los_demas(tmp_path, monkeypatch):
    """118:RF-41 — un ejemplo por obra, con más peso para lo aplicado que para la cartera y sin nombres; la orden lo deja
    en la carpeta y el paquete de Colab lleva esa misma base."""
    from types import SimpleNamespace

    from apoyo import cargar_herramienta
    from convertersmartgrid.presentacion.web import entrenar_colab

    ruta = tmp_path / 'catalogo_obras.sqlite'
    co.ampliar_cartera([{'tipo': 'seccion_superior', 'clase': 'seccion', 'entregable': 'pide', 'costo': 10.0,
                         'anio': 2027, 'fuente': 'a', 'codigo': '1', 'descripcion': 'Refuerzo CLIENTE SECRETO'}], ruta)
    assert co.PESO_APLICADA > co.PESO_CARTERA_ELEGIDA >= co.PESO_CARTERA
    destino = tmp_path / 'madrl'
    assert cargar_herramienta('catalogo_obras.py').main(['--base', str(ruta), '--madrl', str(destino)]) in (0, None)
    texto = (destino / 'ejemplos.jsonl').read_text(encoding='utf-8')
    (e,) = [json.loads(x) for x in texto.splitlines()]
    assert e['accion'] == 'seccion' and e['peso'] in (co.PESO_CARTERA, co.PESO_CARTERA_ELEGIDA)
    assert 'SECRETO' not in texto
    monkeypatch.setattr(co, 'ruta_catalogo', lambda: ruta)
    detalle = entrenar_colab._base_obras_en(SimpleNamespace(log=lambda _m: None), tmp_path / 'paquete')
    assert detalle['incluida'] and detalle['entran'] == 1
    assert (tmp_path / 'paquete' / 'ejemplos.jsonl').read_text(encoding='utf-8') == texto


def test_118_rf35_el_catalogo_va_filtrado_por_tension_y_en_el_orden_de_la_escalera(tmp_path):
    """118:RF-35 — un alimentador de 10 kV solo recibe bancos y conductores de su tensión, y los tipos van de los bancos a
    la SET nueva, que es siempre la última."""
    ruta = _base(tmp_path, [_tipo('AA070_10', 10.0, 0.235), _tipo('AA240_229', 22.9, 0.55)], {10.0: 450.0, 22.9: 600.0})
    orden = co.por_escalera(10.0, ruta)
    assert [t for t, _ in orden] == list(co.ORDEN_ESCALERA) and orden[-1][0] == 'set_nueva'
    puesto = {t: n for n, (t, _) in enumerate(orden)}
    subida = ['banco', 'seccion_superior', 'conductor_por_fase', 'transferencia', 'regulador', 'troncal_nueva', 'set_nueva']
    assert [puesto[t] for t in subida] == sorted(puesto[t] for t in subida)
    de = dict(orden)
    assert [o['nombre'] for o in de['seccion_superior']] == ['AA070_10']
    assert [o['kv'] for o in de['banco']] == [10.0]
    assert 'AA240_229' in [o['nombre'] for o in dict(co.por_escalera(22.9, ruta))['seccion_superior']]

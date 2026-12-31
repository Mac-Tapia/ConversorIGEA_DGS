"""Spec 107 — lo que dejaron los PIT anteriores: observaciones, clientes y alternativas (107:RF-252 a RF-265)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest

from convertersmartgrid.adaptadores.pit import alternativas_historicas as alt
from convertersmartgrid.adaptadores.pit import clientes_f100 as cli
from convertersmartgrid.adaptadores.pit import observaciones_historicas as obs

_REPO = Path(__file__).resolve().parents[1]
# Sola o en otra tanda, ninguna prueba anterior dejó ``tools/`` a mano (suite nocturna del 2026-12-31).
sys.path.insert(0, str(_REPO / 'tools'))


def _pag(*textos):
    return [{'pagina': n, 'texto': t} for n, t in enumerate(textos, 1)]


INFORME = _pag(
    'Informe\nAnexo A Análisis de las Respuestas a las Observaciones',
    'Análisis de las Respuestas a las Observaciones formuladas al\nESTUDIO de RED NORTE\nOBSERVACIONES GENERALES\n'
    '1. No se adjunta el sustento de las nuevas cargas ni su cronograma de ingreso.\nRespuesta\nSe adjuntan las cartas.\n'
    'Análisis de Osinergmin\nSe verifica que se adjuntan 3 de las 5 cartas.\nConclusión\n'
    'Por lo expuesto, esta observación se considera parcialmente subsanada\n'
    'OBSERVACIONES ESPECÍFICAS\n2. Los formatos F-100 no contienen los vínculos entre hojas de cálculo.\nRespuesta\nSe corrigió.\n'
    'Análisis de Osinergmin\nLos libros ya traen sus vínculos.\nConclusión\nEsta observación ha sido subsanada.',
    'Análisis de las Respuestas a las Observaciones formuladas al\nESTUDIO de RED SUR S.A.A.\n'
    '1. El modelo de flujo de carga en DIgSILENT no trae todos los años del horizonte.\nRespuesta\nNo hay respuesta.\n'
    'Análisis de Osinergmin\nLa empresa no respondió.\nConclusión\nLa observación se considera como no subsanada.',
    'Anexo B Metodología para la Proyección\n1. Esto ya no es una observación a nadie.')


def test_107_rf252_rf253_observaciones_del_informe_con_su_respuesta_y_conclusion():
    o = obs.extraer(INFORME, {'periodo': '2021-2025', 'area': '99', 'documento': 'i.pdf', 'clase': 'informe'})
    assert [(x['empresa'], x['numero'], x['conclusion'], x['pagina']) for x in o] == [
        ('RED NORTE', '1', 'parcialmente subsanada', 2), ('RED NORTE', '2', 'subsanada', 2), ('RED SUR', '1', 'no subsanada', 3)]
    assert o[0]['respuesta'] == 'Se adjuntan las cartas.' and '3 de las 5' in o[0]['analisis']
    assert [x['alcance'] for x in o[:2]] == ['general', 'específica']
    assert obs.conclusiones_en(INFORME) == 3


def test_107_rf253_conclusiones_del_documento():
    # Un informe corto se lee como oficio salvo que se diga: la cuenta es la misma que la de lo extraído.
    largo = INFORME + _pag(*[''] * 30)
    assert obs.conclusiones_en(largo) == 3 == sum(bool(x['texto_conclusion']) for x in obs.extraer(largo, {}))


def test_107_rf252_oficio_por_su_numeracion():
    o = obs.extraer(_pag('Observaciones Generales\n1.- El estudio no sigue el contenido mínimo del numeral 5.7 de la norma.\n'
                         'Debe tener:\n5. un cuadro que no es una observación\n2.- Falta el modelo de flujo de carga.'),
                    {'empresa': 'RED NORTE', 'periodo': '2025-2029', 'clase': 'oficio'})
    assert [x['numero'] for x in o] == ['1', '2'] and '5. un cuadro' in o[0]['observacion']


def test_107_rf254_temas_por_reglas():
    assert 'Nuevas cargas y factibilidades' in obs.temas_de('No sustenta las nuevas cargas')
    assert obs.temas_de('Texto cualquiera') == ['Sin clasificar']


def _o(empresa, periodo, tema, conclusion='subsanada'):
    return {'empresa': empresa, 'periodo': periodo, 'temas': [tema], 'conclusion': conclusion}


def test_107_rf255_reincide_quien_repite_en_dos_periodos_aunque_cambie_de_nombre():
    siglas = [{'alias': 'Red Norte|Norte Energía', 'sigla': 'NOR'}]
    assert {obs.empresa_unica(x, siglas) for x in ('RED NORTE', 'Norte Energia', 'NOR')} == {'NOR'}
    assert obs.empresa_unica('RED SUR', siglas) == 'RED SUR'
    oficio = {**_o('NOR', '2021-2025', 'A', 'sin conclusión'), 'clase': 'oficio'}
    cuenta = obs.sin_repetir([_o('NOR', '2017-2021', 'A'), _o('NOR', '2021-2025', 'A', 'no subsanada'), oficio,
                              _o('SUR', '2021-2025', 'A'), _o('SUR', '2021-2025', 'A')])
    assert oficio not in cuenta and len(cuenta) == 4
    t = obs.consolidar(cuenta)['temas'][0]
    assert t['reinciden'] == ['NOR'] and t['periodos'] == {'2017-2021': 1, '2021-2025': 2}


def _f100(ruta, anio0, filas, hoja='F-116', cab=('SISTEMA', 'SUBESTACIÓN', 'BARRA', 'TENSIÓN', 'NOMBRE'), titulo='PROYECCIÓN'):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = hoja
    ws.append([titulo])
    ws.append(list(cab))
    n = max(len(f) for f in filas) - len(cab)
    ws.append([None] * len(cab) + [anio0 + i for i in range(n)])
    for f in filas:
        ws.append(list(f))
    ws.append([None, 'TOTAL', None, None, None] + [99.0] * n)
    wb.save(ruta)
    return ruta


def _leer(ruta, plan, orden):
    return cli.leer_f100(ruta, {'plan': plan, 'orden': orden, 'documento': ruta.name})


def test_107_rf257_a_rf261_un_cliente_por_fila_y_cada_anio_de_su_plan(tmp_path):
    viejo = _leer(_f100(tmp_path / 'v.xlsx', 2018, [
        ('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 1.0, 1.0, 1.0, 1.0, 1.0, 1.0),
        ('Norte', 'SET A', 'AAA010', 10, 'NUEVOS CLIENTES', 0, 0, 0.5, 1.0, 1.0, 1.0),
        ('Norte', 'SET B', 'BBB010', 10, 'Mudado Quispe', 2.0, 2.0, 2.0, 2.0, 2.0, 2.0)]), '2021-2025', 1)
    nuevo = _leer(_f100(tmp_path / 'n.xlsx', 2021, [
        ('Norte', 'SET A', 'AAA010A', 10, 'MOLINO LUCERO S.A.C.', 1.5, 1.5, 1.5, 1.5),
        ('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero SAC', 0.5, 0.5, 0.5, 0.5),
        ('Norte', 'SET C', 'CCC023', 22.9, 'Mudado Quispe', 2.0, 2.0, 2.0, 2.0),
        (None, None, 'CCC023', 22.9, 'Hotel Laguna', 0.0, 0.3, 0.6, 0.9)]), '2025-2029', 2)
    assert len(viejo) == 3 and len(nuevo) == 4                      # el TOTAL no es un cliente
    assert nuevo[3]['sistema'] == 'Norte' and nuevo[0]['fila'] == 4
    u = cli.unir_clientes(viejo + nuevo)
    c = {(x['cliente'], x['barra']): x for x in u['clientes']}
    molino = c['Molino Lucero SAC', 'AAA010'] if ('Molino Lucero SAC', 'AAA010') in c else c['MOLINO LUCERO S.A.C.', 'AAA010A']
    assert molino['potencias'] == {2018: 1.0, 2019: 1.0, 2020: 1.0, 2021: 2.0, 2022: 2.0, 2023: 2.0, 2024: 2.0}
    assert molino['suministros'] == 2 and molino['estado'] == 'existente con ampliación'
    # El que se mudó de barra no cuenta dos veces: en la vieja se queda hasta que manda el plan nuevo.
    assert max(c['Mudado Quispe', 'BBB010']['potencias']) == 2020 and min(c['Mudado Quispe', 'CCC023']['potencias']) == 2021
    assert c['Hotel Laguna', 'CCC023']['estado'] == 'nuevo' and c['Hotel Laguna', 'CCC023']['ingreso'] == 2022
    assert c['NUEVOS CLIENTES', 'AAA010']['estado'].startswith('agregado')
    r = cli.escribir_libro_clientes(tmp_path / 's.xlsx', viejo + nuevo, [])
    wb = openpyxl.load_workbook(tmp_path / 's.xlsx')
    ws = wb['Ingreso por partes (MW)']
    tit = [x.value for x in ws[2]]
    hotel = next(f for f in ws.iter_rows(min_row=3, values_only=True) if f[0] == 'Hotel Laguna')
    assert [hotel[tit.index(a)] for a in ('2022', '2023', '2024')] == pytest.approx([0.3, 0.3, 0.3])
    assert not any(str(f[0]).lower().startswith('molino') for f in ws.iter_rows(min_row=3, values_only=True))
    assert r['clientes'] == 5


def test_107_rf259_dos_f100_del_area_entera_en_un_plan_no_se_suman(tmp_path):
    a = _leer(_f100(tmp_path / 'a.xlsx', 2022, [
        ('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 1.0, 1.0, 1.0, 1.0),
        ('Norte', 'SET A', 'AAA010', 10, 'Retirado Paredes', 4.0, 4.0, 4.0, 4.0),
        ('Norte', 'SET D', 'DDD010', 10, 'Solo Aquí', 3.0, 3.0, 3.0, 3.0),
        ('Norte', 'SET D', 'DDD010', 10, 'Mudado Quispe', 5.0, 5.0, 5.0, 5.0)]), '2025-2029', 1)
    b = _leer(_f100(tmp_path / 'b.xlsx', 2022, [
        ('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 1.2, 1.2, 1.2, 1.2),
        ('Norte', 'SET A', 'AAA010', 10, 'Mudado Quispe', 5.0, 5.0, 5.0, 5.0)]), '2025-2029', 2)
    u = {(x['cliente'], x['barra']): x for x in cli.unir_clientes(a + b)['clientes']}
    # La barra D no está en el segundo libro: sus clientes siguen, salvo el que ese libro ya trae en otra barra.
    assert sum(x['potencias'].get(2025, 0) for x in u.values()) == pytest.approx(1.2 + 5.0 + 3.0)
    assert u['Retirado Paredes', 'AAA010']['estado'].startswith('propuesto, no recogido')
    assert u['Mudado Quispe', 'DDD010']['potencias'] == {}


@pytest.mark.parametrize('a, b, mismo', [
    ('textil del valle', 'predio condominio valle mar', False), ('agricola mercurio', 'minera mercurio', False),
    ('planta frio 1', 'planta frio 2', False), ('servicio educativo lima sur', 'instituto servicio educativo lima sur', True)])
def test_107_rf258_solo_se_unen_nombres_seguros(a, b, mismo):
    assert cli._mismo_cliente(a, b) is mismo


def test_107_rf257_rf260_solicitudes_en_kw_y_aceptadas(tmp_path):
    f = _f100(tmp_path / 's.xlsx', 2020, [('Molino Alto', 280.0, 0.0, 0.1, 0.2, 0.28)], hoja='Solicitudes',
              cab=('Descripción', 'MD (kW)'), titulo='INGRESO DE NUEVOS CLIENTES')
    x = next(c for c in _leer(f, '2021-2025', 1) if c['cliente'] == 'Molino Alto')
    assert x['maxima_mw'] == pytest.approx(0.28) and x['clase'] == 'Nueva' and x['tipo'] == 'solicitud'
    assert cli.unir_clientes([x])['clientes'][0]['estado'] == 'nuevo solicitado, fuera del F-116'


MEMORIA = _pag(
    '6.1 Implementación de una nueva fuente para la SET Laguna\nSistema Eléctrico Norte\n'
    'Se plantean dos alternativas que solucionan la sobrecarga:\n'
    'Alternativa 1:\n• Para el año 2028 un TP 60/22,9 kV de 25 MVA en la SET Laguna con sus celdas.\n'
    'Alternativa 2:\n• Para el año 2028 una nueva SET Cerro 60/22,9 kV y una LT 60 kV de 7,3 km.\n'
    'Ambas alternativas se han evaluado económicamente:\nCuadro Nº 6-1\nAlternativa\nInversión OyM Pérdidas Total\n'
    'Alternativa 1 - 1 399 949 281 150 -512 063 1 169 036\nAlternativa 2 93 253 3 069 846 609 625 -576 294 3 196 430\n'
    'Alternativa seleccionada:  Alternativa 1\nPor eso la alternativa 1.',
    '6.2 Otro problema del sistema\nAlternativa 1: segunda terna de la LT 60 kV de 4 km.\n'
    'Alternativa 2: banco de 6 MVAR.\nCuadro N 6-2')


def test_107_rf262_a_rf265_grupos_de_alternativas(tmp_path):
    g = alt.extraer_alternativas(MEMORIA, {'plan': '2025-2029', 'area': '99', 'documento': 'm.pdf'})
    assert len(g) == 2
    a, b = g[0]['alternativas']
    assert g[0]['elegida'] == '1' and a['elegida'] and not b['elegida'] and g[0]['sistema'] == 'Norte'
    assert (a['costo_total'], b['costo_total']) == (1169036.0, 3196430.0) and a['costos'][0] is None
    assert a['tipos'] == ['Transformador', 'Celdas'] and a['mva'] == [25.0] and a['kv'] == [22.9, 60.0] and a['anios'] == [2028]
    assert 'SET nueva' in b['tipos'] and b['km'] == [7.3]
    assert g[1]['elegida'] == '' and all(x['costo_total'] is None for x in g[1]['alternativas'])
    r = alt.escribir_alternativas(tmp_path / 'a.xlsx', g, [])
    lineas = [json.loads(x) for x in (tmp_path / 'a.jsonl').read_text(encoding='utf-8').splitlines()]
    assert len(lineas) == 2 and r['con_elegida'] == 1
    ws = openpyxl.load_workbook(tmp_path / 'a.xlsx')['Qué se elige']
    assert {f[0]: f[1:3] for f in ws.iter_rows(min_row=3, values_only=True)}['Celdas'] == (1, 1)


def test_107_rf256_la_herramienta_deja_cada_fuente_con_su_resultado(tmp_path):
    d = tmp_path / 'docs' / 'NOR' / 'PIT_2021_2025_MODIFICACION'
    d.mkdir(parents=True)
    _f100(d / 'F-100.xlsx', 2018, [('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 1.0, 1.0, 1.0, 1.0)])
    (d / 'roto.pdf').write_bytes(b'esto no es un pdf')
    cat = tmp_path / 'c.json'
    cat.write_text(json.dumps({'documentos': [{'nombre': 'falta.pdf', 'plan': '2013-2017', 'resultado': 'no se halló'}]}), 'utf-8')
    orden = [sys.executable, str(_REPO / 'tools' / 'historia_pit.py'), '--carpeta', str(tmp_path / 'docs'), '--salida',
             str(tmp_path / 's'), '--catalogo', str(cat), '--workers', '1']
    r = subprocess.run(orden, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=120)
    assert r.returncode == 2, r.stderr
    ws = openpyxl.load_workbook(tmp_path / 's' / 'observaciones_pit.xlsx')['Fuentes']
    res = {f[3]: f[8] for f in ws.iter_rows(min_row=3, values_only=True)}
    assert res['falta.pdf'] == 'no se halló' and res['roto.pdf']
    f = next(openpyxl.load_workbook(tmp_path / 's' / 'clientes_f100.xlsx')['Fuentes'].iter_rows(min_row=3, values_only=True))
    assert f[:3] == ('2021-2025', 'modificatoria', 'NOR') and f[4] == 1


def test_107_rf262_rf263_cuadro_con_dos_puntos_subalternativa_y_palabra_partida():
    p = _pag('Alternativa 1: LT 60 kV de 12 km.\nAlternativa 1.1: LT 60 kV de 12 km sin celdas.\nAlternativa 2: TP de 25 MVA.\n'
             'Cuadro N 1\nAlternativa 1 -  1 838 587  263 435  2 102 022\nAlternativa 1.1 -  1 638 587  263 435  1 902 022\n'
             'Alternativa 2: 169 906  260 032,  1 339 691\nAlternativa Seleccionada :   Alterna tiva 2')
    g, = alt.extraer_alternativas(p, {'plan': '2013-2017'})
    assert [(a['alternativa'], a['costo_total']) for a in g['alternativas']] == [
        ('1', 2102022.0), ('1.1', 1902022.0), ('2', 1339691.0)] and g['elegida'] == '2'
    # Dos casillas pegadas por un solo espacio no dan un costo inventado.
    assert alt._numeros('- 1 200 300 967 875 640 335')[-1] is None


def test_107_rf262_cuadros_por_alternativa_y_comparacion_partida():
    p = _pag('5.4 ALTERNATIVAS DE EXPANSIÓN\nAlternativa 1:\nNueva SET Cerro 220/60 kV de 100 MVA.\nAlternativa 2:\nLT 60 kV de 30 km.\n'
             'Cuadro N 1', 'nada', 'nada', 'nada', '5.5 EVALUACIÓN ECONÓMICA\nLa evaluación económica de la Alternativa 1:\n'
             'Año Inversión Total\n2021 1 038 194,5 2 659 165,9\nVP (12%) 17 168 602,4\nLa de la Alternativa 2:\nVP (12%) 38 046 713.6\n'
             'Se concluye que la alternativa 1 es la de menor costo total.')
    g, = alt.extraer_alternativas(p, {})
    assert [a['costo_total'] for a in g['alternativas']] == [17168602.4, 38046713.6] and g['elegida'] == '1'
    p = _pag('Comparación\nAlternativa 1 \nNueva SET Cerro 220/60 kV.\n43 114 586.4\nAlternativa 2 \nLT 60 kV doble terna.\n39 790 978.0\n'
             'Alternativa seleccionada: 2')
    g, = alt.extraer_alternativas(p, {})
    assert [a['costo_total'] for a in g['alternativas']] == [43114586.4, 39790978.0] and g['elegida'] == '2'


def test_107_rf252_una_memoria_y_la_carta_del_oficio_no_son_observaciones():
    memoria = _pag('1 PROYECCIÓN\nEl procedimiento comprende:\n1. Se proyecta la demanda de energía del área.\n2. Se determinan las tasas.')
    assert obs.extraer(memoria, {'clase': 'oficio'}) == []
    oficio = _pag('Referencia\n2) Expediente\nEs grato dirigirnos a usted para remitir las observaciones.',
                  'ANEXO A\nObservaciones al Estudio de RED NORTE\n1. No se adjunta el sustento de las cargas.')
    assert [x['numero'] for x in obs.extraer(oficio, {'clase': 'oficio'})] == ['1']


def test_107_rf265_solo_los_grupos_con_obra_y_una_vez(tmp_path):
    otra = alt.extraer_alternativas(_pag('Alternativa 1: Parque de unidades en dos grupos.\nAlternativa 2: Parque en cuatro grupos.'),
                                    {'plan': '2025-2029', 'documento': 'm.pdf'})
    g = alt.extraer_alternativas(MEMORIA, {'plan': '2025-2029', 'documento': 'm.pdf'})
    r = alt.escribir_alternativas(tmp_path / 'a.xlsx', [*g, *({**x, 'documento': 'v2.pdf'} for x in g), *otra], [])
    assert (r['grupos'], r['con_obra']) == (3, 2)
    lineas = [json.loads(x) for x in (tmp_path / 'a.jsonl').read_text(encoding='utf-8').splitlines()]
    assert [x['tambien_en'] for x in lineas] == [['v2.pdf'], ['v2.pdf']]


def _lee_o_cae(t):
    if t[1]['documento'] == 'malo':
        os._exit(3)                                 # como un proceso sin memoria: sin excepción que capturar
    return {'fuente': t[1], 'error': ''}


def test_107_rf256_un_documento_que_tumba_su_proceso_no_se_lleva_a_los_demas():
    import historia_pit

    r = historia_pit.leer_todos([(None, {'documento': x}, (), None) for x in ('a', 'malo', 'b', 'c')], 2, _lee_o_cae)
    assert [(x['fuente']['documento'], bool(x['error'])) for x in r] == [('a', False), ('malo', True), ('b', False), ('c', False)]


def test_107_rf262_docx_en_su_orden_y_descripcion_unida_a_su_cuadro(tmp_path):
    import docx
    import historia_pit

    d = docx.Document()
    for sistema, total in (('Norte', ('43 114 586.4', '38 046 713.6')), ('Sur', ('11 200 300.0', '12 400 500.0'))):
        d.add_paragraph(f'5.4 SISTEMA {sistema}')
        for n, obra in ((1, 'Nueva SET Cerro 220/60 kV de 100 MVA.'), (2, 'LT 60 kV de 30 km.')):
            d.add_paragraph(f'Alternativa {n}:')
            d.add_paragraph(f'{obra} Sistema {sistema}.')
        for n in (1, 2):
            d.add_paragraph(f'Alternativa {n}:')
            d.add_paragraph('En el siguiente cuadro se muestran los costos:')
            t = d.add_table(rows=1, cols=2)
            t.rows[0].cells[0].text, t.rows[0].cells[1].text = 'VP (12%)', total[n - 1]
        d.add_paragraph('Comparación:')
        t = d.add_table(rows=2, cols=3)
        for n in (1, 2):
            for c, x in zip(t.rows[n - 1].cells, (f'Alternativa {n}', 'Resumen de la obra en 60 kV', total[n - 1]), strict=True):
                c.text = x
        d.add_paragraph('Alternativa seleccionada: 2')
    d.save(tmp_path / 'm.docx')
    g = alt.extraer_alternativas(historia_pit._docx(tmp_path / 'm.docx'), {})
    assert [[a['costo_total'] for a in x['alternativas']] for x in g] == [[43114586.4, 38046713.6], [11200300.0, 12400500.0]]
    assert all('SET Cerro' in x['alternativas'][0]['descripcion'] and x['elegida'] == '2' for x in g)


def test_107_rf263_un_numero_suelto_de_un_cuadro_por_partes_no_es_el_costo():
    g, = alt.extraer_alternativas(_pag('Alternativa 1: nueva SET 138/60 kV\n9 226 644\nLínea 325 120\nAlternativa 2: LT 60 kV\n'
                                       '325 120\n11 202 598'), {})
    assert [a['costo_total'] for a in g['alternativas']] == [None, None]


def test_107_rf257_los_f100_del_primer_pit_sin_f116(tmp_path):
    cab, fila = ('Sistema', 'SET', 'Barra', 'Tensión', 'Cliente'), [('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 3.9, 4.0, 4.1, 4.2)]
    no = _f100(tmp_path / 'a.xlsx', 2010, fila, hoja='F-118', cab=cab, titulo='PROYECCIÓN DE LA DEMANDA DE POTENCIA NO COINCIDENTE (MW)')
    x, = _leer(no, '2013-2017', 1)
    assert (x['hoja'], x['tipo'], x['potencias'][2010]) == ('F-118', 'F-116', 3.9)
    si = _f100(tmp_path / 'b.xlsx', 2010, fila, hoja='F-118', cab=cab, titulo='DEMANDA COINCIDENTE CON EL SISTEMA (MW)')
    assert _leer(si, '2013-2017', 1) == []


def test_107_rf259_manda_el_titular_principal_y_despues_la_fecha_del_libro(tmp_path):
    import datetime
    import historia_pit

    for sigla, nombre, dia, mw in (('PRI', 'b.xlsx', 5, 1.0), ('PRI', 'a.xlsx', 9, 2.0), ('OTR', 'c.xlsx', 20, 7.0)):
        d = tmp_path / 'docs' / sigla / 'PIT_2021_2025'
        d.mkdir(parents=True, exist_ok=True)
        _f100(d / nombre, 2018, [('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', mw, mw, mw, mw)])
        wb = openpyxl.load_workbook(d / nombre)
        wb.properties.modified = datetime.datetime(2019, 11, dia)
        _guarda_con_fecha(wb, d / nombre)
    orden = ['--carpeta', str(tmp_path / 'docs'), '--salida', str(tmp_path / 's'), '--solo', 'clientes', '--workers', '1']
    for extra, mw in (([], 7.0), (['--principal', 'PRI'], 2.0)):
        assert historia_pit.main(orden + extra) == 0
        ws = openpyxl.load_workbook(tmp_path / 's' / 'clientes_f100.xlsx').worksheets[0]
        t = [c.value for c in ws[2]]
        assert next(ws.iter_rows(min_row=3, values_only=True))[t.index('2018')] == mw


def _guarda_con_fecha(wb, ruta):
    """openpyxl pone la hora de ahora al guardar: se escribe la fecha en el propio fichero."""
    import zipfile

    fecha = wb.properties.modified.strftime('%Y-%m-%dT%H:%M:%SZ').encode()
    with zipfile.ZipFile(ruta) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    x = partes['docProps/core.xml']
    i = x.index(b'>', x.index(b'<dcterms:modified')) + 1
    partes['docProps/core.xml'] = x[:i] + fecha + x[x.index(b'<', i):]
    with zipfile.ZipFile(ruta, 'w') as z:
        for n, v in partes.items():
            z.writestr(n, v)


def test_107_rf257_el_f100_de_otra_area_no_se_une(tmp_path):
    import historia_pit

    d = tmp_path / 'docs' / 'OTR' / 'PIT_2013_2017'
    d.mkdir(parents=True)
    fila = [('Norte', 'SET A', 'AAA010', 10, 'Molino Lucero', 1.0, 1.0, 1.0, 1.0)]
    _f100(d / 'a.xlsx', 2018, fila, titulo='ÁREA DE DEMANDA:  8')
    _f100(d / 'b.xlsx', 2018, [(*fila[0][:4], 'Molino Ajeno', *fila[0][5:])], titulo='AREA DE DEMANDA: 9')
    assert historia_pit.main(['--carpeta', str(tmp_path / 'docs'), '--salida', str(tmp_path), '--solo', 'clientes', '--workers', '1',
                              '--area', '8']) == 0
    wb = openpyxl.load_workbook(tmp_path / 'clientes_f100.xlsx')
    assert [f[0] for f in wb.worksheets[0].iter_rows(min_row=3, values_only=True)] == ['Molino Lucero']
    assert 'es del área 09: no se une' in {f[6] for f in wb['Fuentes'].iter_rows(min_row=3, values_only=True)}

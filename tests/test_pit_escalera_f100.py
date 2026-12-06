"""Spec 114, RF-78 a RF-80 y RF-82 a RF-90: la escalera del PIT con el mismo flujo que la de distribución, sus cargas
concentradas desde el F-100, las obras del PIT aprobado como vinculantes y el modelo oficial del área. Casos, libros,
costos y registro sintéticos: ningún dato de una empresa."""
from __future__ import annotations

import openpyxl
import pytest

from datos_norma import DECLARACION, MONEDA, regla, reglas_base, registro, tablas
from datos_pit import perfil_a

from convertersmartgrid.adaptadores.pit.demanda_f100 import cargas_del_f100, filas_y_area
from convertersmartgrid.adaptadores.pit.diagnostico import diagnosticar, limites_del_estudio
from convertersmartgrid.adaptadores.pit.escalera import (
    GRUPOS_PIT,
    confirmacion_en_digsilent,
    escalera_pit,
    violaciones_por_anio,
)
from convertersmartgrid.adaptadores.pit.obras_aprobadas import (
    leer_obras_del_plan,
    tabla_de_modulos_del_plan,
    vinculantes_del_plan,
)
from convertersmartgrid.adaptadores.pit.reproduccion import leer_formato_publicado
from convertersmartgrid.aplicacion.modulos_estandar import catalogo_de_obras, costear_obras
from convertersmartgrid.aplicacion.pit import modelo_area
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.metodologia_entregables import metodologia
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir

SEED = 19


def _registro_pit(tmp_path, nombre='reg'):
    # Sin N-1 (umbral alto): la red radial sintética deja carga sin servir en cualquier contingencia y eso no es obra.
    reglas = [r for r in reglas_base() if r['clave'] != 'pit.n1_demanda_min_mw'] + [regla('pit.n1_demanda_min_mw', 1e9)]
    return registro(tmp_path, reglas, nombre)


def _caso(limite_pct):
    caso = perfil_a(SEED)
    caso['perfil']['pit']['limites'] = {'tension_min_pu': 0.8, 'tension_max_pu': 1.2, 'cargabilidad_max_pct': limite_pct}
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    return caso, area, red, limites_del_estudio(None, caso['perfil'])


def _libro_f121(tmp_path, red, anios, valores, nombre='F-121.xlsx'):
    """Un F-121 sintético por barra: una fila por SET con su barra de carga y una serie por año."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-121'
    ws.append(['F-121'])
    ws.append([])
    ws.append(['SISTEMA', 'SUBESTACIÓN', 'BARRA', 'TENSIÓN (kV)'] + [''] * len(anios))
    ws.append(['', '', '', ''] + list(anios))
    for b in red.de_tipo('barra'):
        if b.get('rol') == 'carga':
            ws.append(['SIS-1', f'SET {b["set"]}', f'{b["set"]}-MT', b['kv']] + list(valores[b['set']]))
    ws.append(['(1) nota'])
    ruta = tmp_path / nombre
    wb.save(ruta)
    return ruta


def _valores(red, anios, base=4.0):
    return {b['set']: [base + i + 0.5 * k for k in range(len(anios))]
            for i, b in enumerate(x for x in red.de_tipo('barra') if x.get('rol') == 'carga')}


# ------------------------------------------------------------------ RF-82, RF-83, RF-84 (F-100)
def test_114_rf82_cada_alimentador_es_una_carga_concentrada_con_la_maxima_del_f100(tmp_path):
    """114:RF-82 — cada SET del área tiene en su barra de carga la máxima del año del F-121, con la traza a su celda."""
    caso, area, red, _ = _caso(100.0)
    valores = _valores(red, caso['anios'])
    fmt = leer_formato_publicado(_libro_f121(tmp_path, red, caso['anios'], valores), 'F-121')
    cargas = cargas_del_f100(fmt, red, factor_potencia=0.95)
    barra_de = {b['set']: b['id'] for b in red.de_tipo('barra') if b.get('rol') == 'carga'}
    for s, serie in valores.items():
        for k, anio in enumerate(caso['anios']):
            p, q = cargas.por_anio[anio][barra_de[s]]
            assert p == pytest.approx(serie[k]) and q == pytest.approx(serie[k] * (1 - 0.95 ** 2) ** 0.5 / 0.95)
            celda = cargas.traza[barra_de[s]][anio][0]
            assert celda['hoja'] == 'F-121' and celda['columna'] == fmt['columnas'][anio] and celda['fila'] >= 5
    assert not cargas.fuera and not cargas.sin_fila


def test_114_rf83_cambiar_una_celda_del_f100_cambia_la_carga_y_el_diagnostico(tmp_path):
    """114:RF-83 — un solo origen: la celda del F-100 cambia la carga concentrada y el diagnóstico del PIT."""
    caso, area, red, limites = _caso(100.0)
    anios = caso['anios']
    valores = _valores(red, anios)

    def diagnostico(vals, nombre):
        fmt = leer_formato_publicado(_libro_f121(tmp_path, red, anios, vals, nombre), 'F-121')
        cargas = cargas_del_f100(fmt, red)
        area_f, filas = filas_y_area(cargas, area, red)
        return cargas, diagnosticar(area_f, red, filas, anios, limites)

    c1, d1 = diagnostico(valores, 'a.xlsx')
    s0 = next(iter(valores))
    otros = {**valores, s0: [v * 4 for v in valores[s0]]}
    c2, d2 = diagnostico(otros, 'b.xlsx')
    b0 = next(b['id'] for b in red.de_tipo('barra') if b.get('set') == s0 and b.get('rol') == 'carga')
    assert c2.por_anio[anios[0]][b0][0] == pytest.approx(4 * c1.por_anio[anios[0]][b0][0])
    assert d2.anios[0].demanda_mw > d1.anios[0].demanda_mw
    t0 = next(e['id'] for e in red.de_tipo('trafo2') if e['set'] == s0)
    flujo1 = [v for v in d1.anios[0].base.violaciones if v['elemento'] == t0]
    flujo2 = [v for v in d2.anios[0].base.violaciones if v['elemento'] == t0]
    assert d2.anios[0].base.perdidas_mw > d1.anios[0].base.perdidas_mw and len(flujo2) >= len(flujo1)
    assert c1.sha256 != c2.sha256


def test_114_rf84_ninguna_red_de_media_entra_en_el_pit(tmp_path):
    """114:RF-84 — las filas del diagnóstico son las cargas del F-100: ningún alimentador convertido de la red de MT."""
    caso, area, red, limites = _caso(100.0)
    fmt = leer_formato_publicado(_libro_f121(tmp_path, red, caso['anios'], _valores(red, caso['anios'])), 'F-121')
    cargas = cargas_del_f100(fmt, red)
    area_f, filas = filas_y_area(cargas, area, red)
    alimentadores_mt = {a for alims in area.set_alimentadores.values() for a in alims}
    assert all(f['alimentador'].startswith('F100:') for f in filas)
    assert not alimentadores_mt & {a for alims in area_f.set_alimentadores.values() for a in alims}
    d = diagnosticar(area_f, red, filas, caso['anios'], limites)
    total = sum(p for p, _q in cargas.por_anio[caso['anios'][0]].values())
    assert d.anios[0].demanda_mw == pytest.approx(total)


# ------------------------------------------------------------------ RF-78, RF-79, RF-80 (escalera del PIT)
def _escalera(tmp_path, caso, area, red, limites, vinculantes=(), nombre='reg'):
    reg = _registro_pit(tmp_path, nombre)
    met = metodologia(reg, 'pit')
    cat = catalogo_de_obras(DECLARACION, tablas())
    fmt = leer_formato_publicado(_libro_f121(tmp_path, red, caso['anios'], _valores(red, caso['anios'], 6.0),
                                             f'{nombre}.xlsx'), 'F-121')
    cargas = cargas_del_f100(fmt, red)
    area_f, filas = filas_y_area(cargas, area, red)

    def diag(r):
        return diagnosticar(area_f, r, filas, caso['anios'], limites, registro=reg)

    res = escalera_pit(red, diagnosticar_red=diag, demanda=cargas.por_anio, anios=caso['anios'], registro=reg,
                       tablas=tablas(), catalogo=cat, met=met, vinculantes=vinculantes)
    return res, diag


def test_114_rf78_la_escalera_del_pit_propone_modulos_y_elige_como_distribucion(tmp_path):
    """114:RF-78 — de lo que viola sale su escalón con su módulo; se mide con el diagnóstico del PIT, se valora con
    ``alternativas.evaluar`` y se elige con ``escalera_optima.elegir`` (mínimo costo total entre las que cumplen todos
    los años)."""
    caso, area, red, limites = _caso(30.0)
    res, diag = _escalera(tmp_path, caso, area, red, limites)
    assert any(res.violaciones.values()), 'el caso necesita violaciones para que haya escalera'
    assert res.candidatas and all(c['escalones'] and set(c['escalones']) <= set(GRUPOS_PIT) for c in res.candidatas)
    assert all(x['costo']['codigo'] in {'TP-SINT', 'LT-SINT', 'BC-SINT'} for c in res.candidatas for x in c['cambios'])
    tabla = {t['nombre']: t for t in res.eleccion['tabla']}
    elegida = res.eleccion['elegida']
    assert elegida is not None and tabla[elegida]['factible'] and tabla[elegida]['horizonte']['definitiva']
    factibles = [t for t in tabla.values() if t['factible']]
    mismo_grupo = [t for t in factibles if max(GRUPOS_PIT[e] for e in t['escalones'])
                   == max(GRUPOS_PIT[e] for e in tabla[elegida]['escalones'])]
    assert tabla[elegida]['costo']['valor_presente'] == min(t['costo']['valor_presente'] for t in mismo_grupo)
    assert res.citas and any('pit.tasa_actualizacion' in c for c in res.citas)


def test_114_rf79_las_vinculantes_entran_en_su_anio_y_no_se_recompiten(tmp_path):
    """114:RF-79, 114:RF-85 — la obra vinculante (del PIT aprobado o del operador) entra desde su año y cambia el
    diagnóstico; la escalera no vuelve a proponer su obra en la misma instalación."""
    caso, area, red, limites = _caso(30.0)
    s0 = caso['pistas']['sets'][0]
    t0 = next(e for e in red.de_tipo('trafo2') if e['set'] == s0)
    vinc = [{'nombre': 'pit_aprobado:tp', 'anio': caso['anios'][0], 'origen': 'pit_aprobado', 'instalacion': f'SET {s0}',
             'escalones': ['transformador'],
             'cambios': [{'accion': 'alta', 'elemento': {**t0, 'id': f'{t0["id"]}-APROBADO'}}]}]
    sin, diag = _escalera(tmp_path, caso, area, red, limites, nombre='a')
    con, _ = _escalera(tmp_path, caso, area, red, limites, vinculantes=vinc, nombre='b')
    viol_t0 = [v for lista in sin.violaciones.values() for v in lista if v['elemento'] == t0['id']]
    assert viol_t0, 'el caso necesita el transformador sobrecargado'
    assert not [v for lista in con.violaciones.values() for v in lista if v['elemento'] == t0['id']]
    altas = {(x['elemento'].get('set'), x.get('tipo_obra')) for c in con.candidatas for x in c['cambios']}
    assert (s0, 'transformador') not in altas
    assert con.vinculantes[0]['origen'] == 'pit_aprobado'


def test_114_rf80_la_confirmacion_en_digsilent_lista_lo_que_verifica(tmp_path):
    """114:RF-80 — la elegida queda para que DIgSILENT la verifique: proyecto, caso de cada año, vinculantes y altas
    con su módulo; aquí no se conecta."""
    caso, area, red, limites = _caso(30.0)
    res, _ = _escalera(tmp_path, caso, area, red, limites)
    plan = confirmacion_en_digsilent(res, proyecto='AD99_copia_prueba',
                                     casos_por_anio={a: f'{a}_P' for a in caso['anios']})
    assert plan['elegida'] == res.eleccion['elegida'] and plan['altas']
    assert all(a['modulo'] for a in plan['altas']) and set(plan['casos']) == set(caso['anios'])


# ------------------------------------------------------------------ RF-85 a RF-87 (PIT aprobado)
def _libro_plan(tmp_path, s0):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-305 Alt1'
    ws.append(['OSINERGMIN', 'F-305 Alt1'])
    ws.append(['BASE DE DATOS DE LOS ELEMENTOS'])
    ws.append([''] * 12 + ['TOTAL'])
    ws.append(['Año(1)', 'Titular', 'Código', 'Nombre', 'Instalación', 'Elemento', 'Módulo', 'kV', 'Nivel',
               'Parte del', 'Región', 'Longitud', ''])
    ws.append(['', '', 'Elemento', 'Elemento', '(2)', '(3)', 'Estándar', '(4)'])
    ws.append(['', '', '', f'SET {s0}'])
    ws.append([2031, 'TIT-1', 'SE001', 'Transformador de Potencia', f'SET {s0}', 'Transformador', 'TP-SINT', 60, 'AT',
               'AT/MT', 'CO', None, 900.0])
    ws.append([2032, 'TIT-1', 'LT-001', 'Línea', f'SET {s0}', 'Línea', 'LT-SINT', 60, 'AT', 'AT', 'CO', 4.0, 200.0])
    hoja = wb.create_sheet('RESUMEN MODULOS 2023')
    hoja.append(['RESUMEN DE MODULOS'])
    hoja.append(['ITEM', 'DESCRIPCION', 'CODIGO', 'COMPONENTE EXTRANJERA', 'TOTAL COSTO MODULO'])
    hoja.append([1, 'Transformador sintético', 'TP-SINT', 1.0, 900.0])
    hoja.append([2, 'Terna sintética', 'LT-SINT', 1.0, 50.0])
    ruta = tmp_path / 'F-300_400.xlsx'
    wb.save(ruta)
    return ruta


def test_114_rf86_las_obras_del_plan_se_leen_por_modulo_y_su_costo_coincide(tmp_path):
    """114:RF-86, 114:RF-87 — del F-305: año, instalación, elemento, módulo y costo; el costo del módulo con el catálogo de
    su «RESUMEN MODULOS» coincide con el del F-305."""
    ruta = _libro_plan(tmp_path, 'S1')
    plan = leer_obras_del_plan(ruta, alternativa='Alt1')
    assert [(o['anio'], o['modulo'], o['escalon']) for o in plan['obras']] == [
        (2031, 'TP-SINT', 'transformador'), (2032, 'LT-SINT', 'terna')]
    tabla = tabla_de_modulos_del_plan(ruta, resolucion='SINT-MOD', anio=2023, moneda=MONEDA,
                                      url='https://ejemplo.invalid', fecha_descarga='2001-01-01')
    cat = catalogo_de_obras({'transformador': {'codigo': 'TP-SINT'}, 'terna': {'codigo': 'LT-SINT'}},
                            {'transmision': tabla})
    for o in plan['obras']:
        cantidad = o['longitud_km'] or 1.0
        v = costear_obras(cat, [(o['escalon'], cantidad)])
        assert v['total_por_moneda'][MONEDA] == pytest.approx(o['total'])
    vinc = vinculantes_del_plan(plan)
    assert [(v['anio'], v['escalones'], v['origen']) for v in vinc] == [
        (2031, ['transformador'], 'pit_aprobado'), (2032, ['terna'], 'pit_aprobado')]


# ------------------------------------------------------------------ RF-88 a RF-90 (modelo oficial del área)
def test_114_rf88_el_modelo_del_area_se_registra_por_periodo_y_se_reemplaza(tmp_path):
    """114:RF-88 — el .pfd oficial del área entra en las fuentes del espacio con su huella y su periodo; el nuevo del
    mismo periodo y área pasa a vigente y el anterior se conserva."""
    raiz = tmp_path / 'espacio'
    v1, v2 = tmp_path / 'a.pfd', tmp_path / 'b.pfd'
    v1.write_bytes(b'modelo-1')
    v2.write_bytes(b'modelo-2')
    f1 = modelo_area.registrar_modelo(raiz, v1, periodo='2025-2029', area='AD99')
    assert modelo_area.modelo_vigente(raiz, periodo='2025-2029', area='AD99').huella == f1.huella
    f2 = modelo_area.registrar_modelo(raiz, v2, periodo='2025-2029', area='AD99')
    assert modelo_area.modelo_vigente(raiz, periodo='2025-2029', area='AD99').huella == f2.huella
    assert modelo_area.modelo_vigente(raiz, periodo='2025-2029', area='AD98') is None
    with pytest.raises(Exception, match='pfd'):
        modelo_area.registrar_modelo(raiz, tmp_path / 'datos_norma.txt', periodo='2025-2029', area='AD99')


def test_114_rf89_rf90_casos_por_anio_y_plan_de_cargas_de_la_sonda(tmp_path):
    """114:RF-89, 114:RF-90 — los casos del modelo por año y escenario, y el plan de la sonda con la P y la Q de cada carga
    del F-100 y su traza."""
    casos = modelo_area.casos_por_anio(['RED INICIAL', '2031_D', '2031_P', '2032_P', 'Estudio N-1'])
    assert casos['inicial'] == 'RED INICIAL' and casos['anios'][2031] == {'D': '2031_D', 'P': '2031_P'}
    assert casos['otros'] == ['Estudio N-1']
    caso, area, red, _ = _caso(100.0)
    fmt = leer_formato_publicado(_libro_f121(tmp_path, red, caso['anios'], _valores(red, caso['anios'])), 'F-121')
    cargas = cargas_del_f100(fmt, red, factor_potencia=0.95)
    nombres = [f'{a}_P' for a in caso['anios'][:2]]
    plan = modelo_area.plan_de_cargas(cargas, modelo_area.casos_por_anio(nombres), escenario='P',
                                      proyecto='AD99_copia_prueba')
    assert sorted(plan['casos']) == caso['anios'][:2] and plan['sin_caso'] == caso['anios'][2:]
    primera = plan['casos'][caso['anios'][0]]['cargas'][0]
    assert primera['p_mw'] > 0 and primera['q_mvar'] > 0 and primera['traza'][0]['hoja'] == 'F-121'


def test_114_rf82_violaciones_por_anio_lee_base_y_n_1(tmp_path):
    """114:RF-78 — la escalera lee del diagnóstico las violaciones de cada año, del caso base y de las contingencias."""
    caso, area, red, limites = _caso(30.0)
    d = diagnosticar(area, red, caso['proyeccion'], caso['anios'], limites, registro=_registro_pit(tmp_path))
    viol = violaciones_por_anio(d)
    assert set(viol) == {a.anio for a in d.anios} and any(viol.values())

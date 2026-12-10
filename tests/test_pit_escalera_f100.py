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


def test_114_rf83_t42_diagnosticar_recibe_la_demanda_del_f100_ya_armada(tmp_path):
    """114:RF-83 (T42) — ``diagnosticar(demanda=)`` toma las cargas del F-100 por barra sin sumarlas por SET: da lo
    mismo que por las filas, una celda cambiada cambia el diagnóstico y una barra ajena a la red se rechaza."""
    from convertersmartgrid.dominio.pit import PitError
    caso, area, red, limites = _caso(100.0)
    anios = caso['anios']
    valores = _valores(red, anios)
    cargas = cargas_del_f100(leer_formato_publicado(_libro_f121(tmp_path, red, anios, valores), 'F-121'), red)
    area_f, filas = filas_y_area(cargas, area, red)
    por_filas = diagnosticar(area_f, red, filas, anios, limites)
    directa = diagnosticar(area, red, [], anios, limites, demanda=cargas.por_anio)
    for a, b in zip(por_filas.anios, directa.anios):
        assert b.demanda_mw == pytest.approx(a.demanda_mw)
        assert b.base.perdidas_mw == pytest.approx(a.base.perdidas_mw)
    s0 = next(iter(valores))
    otras = cargas_del_f100(leer_formato_publicado(_libro_f121(tmp_path, red, anios, {**valores, s0: [
        v * 4 for v in valores[s0]]}, 'b.xlsx'), 'F-121'), red)
    assert diagnosticar(area, red, [], anios, limites, demanda=otras.por_anio).anios[0].demanda_mw > \
        directa.anios[0].demanda_mw
    with pytest.raises(PitError, match='no están en la red'):
        diagnosticar(area, red, [], anios, limites, demanda={anios[0]: {'BARRA-AJENA': (1.0, 0.0)}})


# ------------------------------------------------------------------ RF-78, RF-79, RF-80 (escalera del PIT)
def _escalera(tmp_path, caso, area, red, limites, vinculantes=(), nombre='reg', propuestas=()):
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
                       tablas=tablas(), catalogo=cat, met=met, vinculantes=vinculantes, propuestas=propuestas)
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


# ------------------------------------------------------------------ RF-145 a RF-147 (alternativas del PIT)
def test_114_rf146_la_obra_se_aplaza_al_anio_en_que_hace_falta(tmp_path):
    """114:RF-146 — con la red que cumple el primer año y no los siguientes, la escalera plantea la misma obra aplazada
    al primer año que incumple, con su valor presente diferido; la confirmación en DIgSILENT parte de ese año."""
    from dataclasses import replace
    caso, area, red, limites = _caso(50.0)
    res, _ = _escalera(tmp_path, caso, area, red, limites)
    anios = sorted(res.violaciones)
    assert not res.violaciones[anios[0]] and any(res.violaciones.values()), 'el caso necesita violar después del primero'
    entrada = next(a for a in anios if res.violaciones[a])
    apl = [c for c in res.candidatas if c.get('origen') == 'aplazamiento']
    assert apl and all(c['anio_entrada'] == entrada and c['nombre'].endswith(f'aplazada a {entrada}') for c in apl)
    tabla = {t['nombre']: t for t in res.eleccion['tabla']}
    for c in apl:
        assert tabla[c['nombre']]['costo']['valor_presente'] < tabla[c['aplaza']]['costo']['valor_presente']
        assert c['cambios'] == next(x for x in res.candidatas if x['nombre'] == c['aplaza'])['cambios']
    con_apl = replace(res, eleccion={**res.eleccion, 'elegida': apl[0]['nombre']})
    plan = confirmacion_en_digsilent(con_apl, proyecto='AD99_copia_prueba', casos_por_anio={a: f'{a}_P' for a in anios})
    assert plan['anio_entrada'] == entrada and plan['altas']


def test_114_rf146_sin_aplazamiento_si_ya_incumple_el_primer_anio(tmp_path):
    """114:RF-146 — si la red incumple desde el primer año del horizonte no hay aplazamiento, y se dice."""
    caso, area, red, limites = _caso(30.0)
    res, _ = _escalera(tmp_path, caso, area, red, limites)
    assert res.violaciones[min(res.violaciones)]
    assert not [c for c in res.candidatas if c.get('origen') == 'aplazamiento']
    assert any(a.startswith('sin aplazamiento') for a in res.avisos)


def test_114_rf147_con_menos_de_tres_alternativas_se_dice_por_que(tmp_path):
    """114:RF-147 — con menos de tres alternativas la escalera lo avisa con su número y su origen; con tres, nada."""
    from convertersmartgrid.adaptadores.pit.escalera import MINIMO_ALTERNATIVAS, aviso_de_alternativas
    caso, area, red, limites = _caso(30.0)
    res, _ = _escalera(tmp_path, caso, area, red, limites)
    n = len(res.candidatas)
    aviso = [a for a in res.avisos if 'se piden al menos' in a]
    assert n < MINIMO_ALTERNATIVAS and aviso and f'plantea {n} alternativa' in aviso[0]
    assert aviso_de_alternativas([{'nombre': str(i)} for i in range(MINIMO_ALTERNATIVAS)]) == []


def test_114_rf145_la_propuesta_del_agente_compite_y_llega_con_su_modelo(tmp_path):
    """114:RF-145 — la propuesta de MADRL entra por la escalera como una alternativa más (origen ``madrl``), se mide y
    se valora como las otras, y su familia y versión llegan a la confirmación en DIgSILENT."""
    from dataclasses import replace
    caso, area, red, limites = _caso(30.0)
    sin, _ = _escalera(tmp_path, caso, area, red, limites, nombre='a')
    base = next(c for c in sin.candidatas if c.get('origen') is None)
    modelo = {'familia': 'madrl_obras', 'version': 'v-prueba'}
    prop = {'nombre': 'madrl: ' + base['nombre'], 'escalones': base['escalones'], 'cambios': base['cambios'],
            'origen': 'madrl', 'modelo': modelo}
    con, _ = _escalera(tmp_path, caso, area, red, limites, nombre='b', propuestas=[prop])
    agente = next(c for c in con.candidatas if c['nombre'] == prop['nombre'])
    assert agente['origen'] == 'madrl' and agente['modelo'] == modelo
    tabla = {t['nombre']: t for t in con.eleccion['tabla']}
    assert prop['nombre'] in tabla and tabla[prop['nombre']]['factible'] == tabla[base['nombre']]['factible']
    elegida = replace(con, eleccion={**con.eleccion, 'elegida': prop['nombre']})
    plan = confirmacion_en_digsilent(elegida, proyecto='AD99_copia_prueba',
                                     casos_por_anio={a: f'{a}_P' for a in caso['anios']})
    assert plan['modelo'] == modelo and plan['altas'] and 'anio_entrada' not in plan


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


# ------------------------------------------------------------------ RF-141 (T41: reproducción del PIT aprobado)
_COLUMNAS_F305 = ['Año(1)', 'Titular', 'Código', 'Nombre', 'Instalación', 'Elemento', 'Módulo', 'kV', 'Nivel',
                  'Parte del', 'Región', 'Longitud', '', '', '', '', '']


def _libro_f305(ruta, hojas, modulos):
    """Un F-300_400 sintético: cada hoja F-305 con sus obras ``(año, código, instalación, elemento, módulo, kV, km,
    (ME, MN, aluminio, cobre))`` y el «RESUMEN MODULOS» con el costo de cada módulo."""
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for nombre, obras in hojas.items():
        ws = wb.create_sheet(nombre)
        ws.append(['OSINERGMIN', nombre])
        ws.append([''] * 16 + ['TOTAL'])
        ws.append(_COLUMNAS_F305)
        ws.append([''] * 12 + ['ME', 'MN', 'Aluminio', 'Cobre'])
        for anio, codigo, inst, elemento, modulo, kv, km, comp in obras:
            ws.append([anio, 'TIT-1', codigo, f'{elemento} {inst}', inst, elemento, modulo, kv, 'AT', 'AT', 'CO', km,
                       *comp, sum(comp)])
    hoja = wb.create_sheet('RESUMEN MODULOS 2023')
    hoja.append(['ITEM', 'DESCRIPCION', 'CODIGO', 'TOTAL COSTO MODULO'])
    for i, (codigo, total) in enumerate(modulos.items(), 1):
        hoja.append([i, f'módulo {codigo}', codigo, total])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
    return ruta


def _libro_f205(ruta, alternativas, seleccionada, *, base=2030, tasa=0.12):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'F-205'
    ws.append(['OSINERGMIN', 'F-205'])
    ws.append(['ÁREA DE DEMANDA: AD 99'])
    ws.append(['SISTEMA ELÉCTRICO: SIS-1'])
    ws.append(['Nombre', 'Transmisión', '', 'Transformación(3)', '', 'Total', 'OYM', 'Pérdidas', 'Costo Total'])
    for nombre, (inversion, oym, perdidas) in alternativas.items():
        ws.append([nombre, 0.0, inversion / 2, 0.0, inversion / 2, inversion, oym, perdidas, inversion + oym + perdidas])
    ws.append(['Alternativa Selecionada:', seleccionada])
    ws.append(['(4) Valor presente del flujo de costos en el horizonte de 10 años'])
    for k in range(len(alternativas)):
        hoja = wb.create_sheet(f'Alt{k + 1}')
        hoja.append(['Sistema Eléctrico', 'Pérdidas de Potencia (MW)'])
        hoja.append(list(range(base, base + 10)))
        hoja.append(['Precio', 0.05, 'Tasa de actualizacion', tasa, 'artículo de la ley'])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)


def _expediente(raiz):
    """Un expediente sintético de un Área de Demanda: el plan con su F-305 (y una hoja plantilla sin costos) y un
    análisis de mínimo costo de una SET con sus dos alternativas; el libro de la Alt2 rotula su hoja «F-305 Alt1»."""
    alt1 = [(2032, 'SE001', 'SET S1', 'Transformador', 'TP-SINT-COE', 60, None, (100.0, 200.0, 0.0, 50.0)),
            (2032, 'SE002', 'SET S1', 'Celda', 'CE-SINT', 60, None, (10.0, 20.0, 0.0, 5.0)),
            (2032, 'LT-001', 'Linea', 'Linea', 'LT-SINT', 60, 10.0, (30.0, 60.0, 10.0, 0.0))]
    alt2 = [(2032, 'SE001', 'SET S2', 'TP', 'TP-SINT-COE', 60, None, (100.0, 200.0, 0.0, 50.0)),
            (2032, 'LT-001', 'Linea', 'Linea', 'LT-SINT', 60, 30.0, (90.0, 180.0, 30.0, 0.0))]
    plan = [(2032, 'SE010', 'SET S1', 'Transformador', 'TP-SINT-SIE', 60, None, (100.0, 200.0, 0.0, 50.0)),
            (2032, 'SE011', 'SET S1', 'Celda', 'CE-SINT', 60, None, (10.0, 21.0, 0.0, 5.0)),
            (2032, 'LT-010', 'Linea', 'Linea', 'LT-SINT', 60, 10.0, (30.0, 60.0, 10.0, 0.0)),
            (2031, 'SE012', 'SET S9', 'Celda', 'CE-SINT', 60, None, (10.0, 20.0, 0.0, 5.0))]
    plantilla = [(2021, 'SE001', 'SET S7', 'Celda', 'CE-SINT', 60, None, (0.0, 0.0, 0.0, 0.0))]
    modulos = {'TP-SINT-COE': 350.0, 'TP-SINT-SIE': 350.0, 'CE-SINT': 35.0, 'LT-SINT': 10.0}
    _libro_f305(raiz / 'formularios' / 'F-300_400_AD99.xlsx', {'F-305 Alt1': plan, 'F-305 Alt2': plantilla}, modulos)
    analisis = raiz / 'minimo_costo' / 'SET S1'
    _libro_f305(analisis / 'F-300_400_Alt1_S1.xlsx', {'F-305 Alt1': alt1, 'F-305 Alt2': plantilla}, modulos)
    _libro_f305(analisis / 'F-300_400_Alt2_S1.xlsx', {'F-305 Alt1': alt2}, modulos)
    vp = {n: sum(sum(o[-1]) for o in obras) / 1.12 ** 2 for n, obras in (('Alt1', alt1), ('Alt2', alt2))}
    _libro_f205(analisis / '02-SER_F-205_S1.xlsx', {'Alternativa 1': (vp['Alt1'], 20.0, -5.0),
                                                    'Alternativa 2': (vp['Alt2'], 30.0, -4.0)}, 'Alternativa 1')
    return raiz


def test_114_rf141_la_escalera_reproduce_el_pit_aprobado_y_explica_cada_diferencia(tmp_path):
    """114:RF-141, 114:RF-85 — de cada análisis de mínimo costo, la escalera elige entre sus alternativas por su costo
    total del F-205; la inversión de cada una es su F-305 al año base; la elegida se compara obra a obra con el plan y
    cada diferencia lleva su causa o «sin causa»; lo que no tiene análisis queda como vinculante; los episodios van con
    origen ``pit_aprobado``."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios
    from convertersmartgrid.adaptadores.pit.obras_aprobadas import (
        episodios_de_la_reproduccion,
        reproducir_pit_aprobado,
    )

    rep = reproducir_pit_aprobado(_expediente(tmp_path / 'AD99'))
    (a,) = rep['analisis']
    assert a['elegida'] == a['f205']['seleccionada'] == a['alternativa_del_plan'] == 'Alt1'
    assert a['f205']['tasa'] == 0.12 and a['f205']['anio_base'] == 2030 and a['f205']['horizonte_anios'] == 10
    assert all(x['coincide_inversion'] for x in a['alternativas'].values())
    tabla = {t['nombre']: t for t in a['eleccion']['tabla']}
    assert tabla['Alt2']['motivo'].startswith('cuesta más')
    assert tabla['Alt2']['escalones'] == ['terna', 'transformador']        # «TP» es un transformador
    por_campo = {(d['campo'], d['obra'].split()[1]): d for d in a['diferencias']}
    assert set(por_campo) == {('modulo', 'SE001'), ('total', 'SE002')}
    assert por_campo[('modulo', 'SE001')]['estado'] == 'con_causa' and 'variante' in por_campo[('modulo', 'SE001')]['causa']
    assert por_campo[('total', 'SE002')]['estado'] == 'con_causa' and 'MN +5.0 %' in por_campo[('total', 'SE002')]['causa']
    assert all(d['causa'] for d in a['diferencias'])
    assert [(f['codigo'], 'vinculante' in f['causa']) for f in rep['fuera_de_los_analisis']] == [('SE012', True)]
    assert any('plantilla' in x for x in rep['avisos'])
    assert any('es de la Alt2' in x and '«F-305 Alt1»' in x for x in rep['avisos'])
    assert rep['resumen'] == {'analisis': 1, 'coinciden_con_el_f205': 1, 'coinciden_con_el_plan': 1, 'diferencias': 2,
                              'con_causa': 2, 'sin_causa': 0, 'fuera_de_los_analisis': 1}
    eps = episodios_de_la_reproduccion(rep, empresa='empresa_de_prueba', instante='2026-12-09T00:00:00+00:00')
    assert [(e['tipo'], e['procedencia']['origen'], e['elegida']) for e in eps] == [('obras_pit', 'pit_aprobado', 'Alt1')]
    almacen = AlmacenEpisodios(tmp_path / 'ep')
    assert almacen.guardar(eps[0]) is True and almacen.guardar(eps[0]) is False


def test_114_rf141_sin_causa_cuando_el_libro_no_la_da(tmp_path):
    """114:RF-141 — una obra del plan con otra longitud y otro costo por km en todos sus componentes de forma desigual
    queda «sin causa» en la longitud; la que la alternativa elegida no trae, también."""
    from convertersmartgrid.adaptadores.pit.obras_aprobadas import reproducir_pit_aprobado

    raiz = _expediente(tmp_path / 'AD99')
    plan = raiz / 'formularios' / 'F-300_400_AD99.xlsx'
    wb = openpyxl.load_workbook(plan)
    ws = wb['F-305 Alt1']
    for fila in ws.iter_rows(min_row=5):
        if fila[2].value == 'LT-010':
            fila[11].value = 12.0                                   # otra longitud
        if fila[2].value == 'SE011':
            fila[6].value = 'CE-OTRO'                               # otro módulo: la celda de la Alt1 no está
            fila[5].value = 'Banco'
    wb.save(plan)
    rep = reproducir_pit_aprobado(raiz)
    difs = rep['analisis'][0]['diferencias']
    assert {(d['campo'], d['estado']) for d in difs} >= {('longitud_km', 'sin_causa'), ('obra', 'sin_causa')}
    assert all(d['estado'] in ('con_causa', 'sin_causa') and d['causa'] for d in difs)


def _carpeta_ad08():
    import os
    from convertersmartgrid.adaptadores.pit.obras_aprobadas import expediente_del_f100
    carpeta = os.environ.get('CSG_PIT_AD08_DIR')
    if carpeta:
        return carpeta
    f100 = os.environ.get('CSG_PIT_F100')
    return expediente_del_f100(f100) if f100 else None


@pytest.mark.skipif(not _carpeta_ad08(), reason='CSG_PIT_AD08_DIR (o CSG_PIT_F100): el expediente del PIT publicado')
def test_114_rf141_reproduccion_real_del_pit_aprobado(tmp_path):
    """114:RF-141 — con los libros reales del expediente (F-300_400 del plan, F-205 y alternativas de cada análisis de
    mínimo costo): la escalera llega a la alternativa del F-205 y del plan en cada análisis, la inversión de cada
    alternativa es su F-305 al año base, cada diferencia con el plan lleva su causa o «sin causa», y los episodios se
    guardan con origen ``pit_aprobado``. Sin nombres ni cifras del expediente en la prueba."""
    from convertersmartgrid.adaptadores.coordinacion_agentes import AlmacenEpisodios
    from convertersmartgrid.adaptadores.pit.obras_aprobadas import (
        episodios_de_la_reproduccion,
        reproducir_pit_aprobado,
    )

    rep = reproducir_pit_aprobado(_carpeta_ad08())
    assert rep['analisis'] and rep['obras_del_plan'] > 0
    for a in rep['analisis']:
        assert len(a['alternativas']) >= 2 and a['elegida'] is not None
        assert a['elegida'] == a['f205']['seleccionada'] == a['alternativa_del_plan']
        assert all(x['coincide_inversion'] for x in a['alternativas'].values()), a['alternativas']
        assert all(d['estado'] in ('con_causa', 'sin_causa') and d['causa'] for d in a['diferencias'])
    assert all(f['causa'] for f in rep['fuera_de_los_analisis'])
    r = rep['resumen']
    assert r['diferencias'] == r['con_causa'] + r['sin_causa']
    assert len(rep['analisis']) == r['coinciden_con_el_f205'] == r['coinciden_con_el_plan']
    almacen = AlmacenEpisodios(tmp_path / 'ep')
    eps = episodios_de_la_reproduccion(rep, empresa='expediente_real')
    assert eps and all(e['procedencia']['origen'] == 'pit_aprobado' and almacen.guardar(e) for e in eps)

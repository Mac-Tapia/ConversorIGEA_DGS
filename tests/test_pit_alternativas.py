"""Spec 107 T8 — alternativas mutuamente excluyentes: inversión, COyM, pérdidas, confiabilidad y valor presente
(107:RF-5, 107:RF-8). Registro, costos y libro CAPEX sintéticos: ningún valor de una empresa ni de un periodo."""
from __future__ import annotations

import json

import openpyxl
import pytest

from datos_pit import perfil_a

from convertersmartgrid.aplicacion.costos_fuentes import Costo, FuenteCostos, TablaCostos
from convertersmartgrid.aplicacion.pide_economia import frc, van
from convertersmartgrid.adaptadores.pit.alternativas import evaluar
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.registro_normativo import cargar_registro
from convertersmartgrid.aplicacion.set_nueva import leer_modulos_pit

MONEDA = 'XTS'
PRECIOS = {'barra': 'BRG-SINT', 'resolucion': 'SINT-PB', 'moneda': MONEDA, 'potencia_kw_mes': 20.0,
           'energia_kwh': 0.05}


def _registro(tmp_path, estado_tasa='no_verificada', perdidas=False, n1_min=0.0):
    def regla(clave, valor):
        return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1'}
    # 107:RF-20: un registro completo trae también el horizonte, las reglas citadas de la comparación y el umbral del N-1
    # (aquí 0 MW: el N-1 de todos los elementos con flujo, como antes).
    reglas_v = [regla('pit.vida_util_anios', 25), regla('pit.coym_pct', 3.0),
                regla('pit.horizonte_alternativas_anios', 10),
                regla('pit.criterio_alternativas', 'minimo_costo_total_inversion_coym_perdidas'),
                regla('pit.costo_total', 'valor_presente(inversion+operacion+mantenimiento+perdidas)'),
                regla('pit.coym_metodo', 'porcentaje_de_la_inversion'),
                regla('pit.tasa_actualizacion_fuente', 'art. 79 de la LCE'), regla('pit.n1_demanda_min_mw', n1_min)]
    if perdidas:
        # El factor de pérdidas es de la norma (art. 21.2); el precio y el factor de carga los declara el área (107:RF-70).
        reglas_v += [regla('pit.factor_perdidas', {'a': 0.3, 'b': 0.7})]
    datos = {'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'SINT-V', 'titulo': 'Vigente', 'estado_juridico': 'vigente_comprobada', 'sha256': 'd' * 64,
         'vigencia_desde': '2001-01-01', 'reglas': reglas_v},
        {'acto': 'SINT-T', 'titulo': 'Tasa', 'estado_juridico': estado_tasa,
         **({'sha256': 'e' * 64, 'vigencia_desde': '2001-01-01'} if estado_tasa == 'vigente_comprobada' else {}),
         'reglas': [regla('pit.tasa_actualizacion', 0.11)]}]}
    carpeta = tmp_path / 'reg'
    carpeta.mkdir(exist_ok=True)
    (carpeta / 'r.json').write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(carpeta)


def _tablas():
    fuente = FuenteCostos('Módulos sintéticos', 'transmision', 'SINT-001', 2001, MONEDA, 'https://ejemplo.invalid',
                          '2001-01-01', 'f' * 64)
    filas = {('TP-SINT', '', '', ''): Costo('TP-SINT', '', '', '', 'Transformador sintético', {'total': 900.0},
                                            fuente, unidad='u')}
    return {'transmision': TablaCostos(fuente, filas)}


def _caso(seed=19):
    caso = perfil_a(seed)
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    return caso, red, agregar_demanda(area, red, caso['proyeccion'])


def _paralelo(red, s, sufijo):
    t = next(e for e in red.de_tipo('trafo2') if e['set'] == s)
    return {**t, 'id': f'{t["id"]}-{sufijo}'}


def _libro_capex(tmp_path, kv_at, kv_mt):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'PIT'
    ws.append(['MÓDULOS', 'DESCRIPCIÓN', 'COSTO', 'MONEDA'])
    ws.append(['m1', f'Transformador {kv_at:g}/{kv_mt:g} kV de 30 MVA', 700.0, MONEDA])
    ruta = tmp_path / 'capex.xlsx'
    wb.save(ruta)
    return leer_modulos_pit(ruta, {'hoja': 'PIT', 'fila_cabecera_contiene': 'DESCRIPCIÓN',
                                   'columnas': {'descripcion': 'DESCRIPCIÓN', 'costo': 'COSTO', 'moneda': 'MONEDA'}})


def _alternativas(caso, red, tmp_path):
    s = caso['pistas']['sets']
    t0 = next(e for e in red.de_tipo('trafo2') if e['set'] == s[0])
    modulo = _libro_capex(tmp_path, t0['vn_hv_kv'], t0['vn_lv_kv'])[0]
    return [
        {'nombre': 'oficial', 'cambios': [{'accion': 'alta', 'elemento': _paralelo(red, s[0], 'b'),
                                           'costo': {'codigo': 'TP-SINT', 'cantidad': 1, 'unidad': 'u'}}]},
        {'nombre': 'sin_costo', 'cambios': [{'accion': 'alta', 'elemento': _paralelo(red, s[0], 'c'),
                                             'costo': {'codigo': 'NO-ESTA', 'cantidad': 1, 'unidad': 'u'}}]},
        {'nombre': 'capex', 'cambios': [{'accion': 'alta', 'elemento': _paralelo(red, s[0], 'd'),
                                         'modulo_pit': modulo}]},
    ]


def test_alternativa_sin_costo_queda_fuera_y_nunca_primera(tmp_path):
    """107:RF-5 — la que no tiene costo queda incompleta, con su motivo, fuera del orden; nunca con un 0."""
    caso, red, demanda = _caso()
    comp = evaluar(red, _alternativas(caso, red, tmp_path), demanda, caso['anios'], _registro(tmp_path), _tablas())
    res = {a.nombre: a for a in comp.alternativas}
    assert not res['sin_costo'].completa and 'NO-ESTA' in ' '.join(res['sin_costo'].motivos)
    assert comp.fuera_de_comparacion == ['sin_costo'] and 'sin_costo' not in comp.orden
    assert comp.orden[0] != 'sin_costo' and set(comp.orden) == {'oficial', 'capex'}
    assert not res['sin_costo'].valor_presente
    assert res['capex'].inversion_detalle['empresa'][0]['fuente'].endswith('(no oficial)')


def test_tasa_no_verificada_rotulada_como_referencia(tmp_path):
    """107:RF-8 — la tasa no verificada se usa como referencia y el resultado lo dice con su norma y su estado."""
    caso, red, demanda = _caso()
    comp = evaluar(red, _alternativas(caso, red, tmp_path), demanda, caso['anios'], _registro(tmp_path), _tablas())
    tasa = comp.reglas['pit.tasa_actualizacion']
    assert tasa['estado'] == 'no_verificada' and tasa['obligatoria'] is False
    assert any('pit.tasa_actualizacion' in a and 'referencia' in a for a in comp.avisos)
    assert comp.reglas['pit.vida_util_anios']['obligatoria'] is True


def test_misma_demanda_mismo_motor_y_valor_presente(tmp_path):
    """107:RF-5 — todas con la misma demanda (huella) y motor; VP = van de inversión, COyM y pérdidas valoradas."""
    caso, red, demanda = _caso()
    reg = _registro(tmp_path, 'vigente_comprobada', perdidas=True)
    comp = evaluar(red, _alternativas(caso, red, tmp_path), demanda, caso['anios'], reg, _tablas(),
                   precios_barra=PRECIOS, factor_carga=0.6)
    # Desde 107:RF-69 y RF-71 quedan dos avisos: el horizonte (la proyección sintética no llega a los 10 años) y
    # el factor de carga declarado en vez del calculado de la energía de cada año. Desde 107:RF-73 y RF-74, dos más:
    # sin límites no se verifica cada año (5.9.3) y sin la demanda coincidente con el SEIN las pérdidas no son las del
    # art. 3.18.
    assert comp.motor == 'abierto' and len(comp.demanda_huella) == 64
    assert len(comp.avisos) == 4, comp.avisos
    assert any('3.14' in a for a in comp.avisos) and any('21.3' in a for a in comp.avisos), comp.avisos
    assert any('5.9.3' in a for a in comp.avisos) and any('3.18' in a for a in comp.avisos), comp.avisos
    of = next(a for a in comp.alternativas if a.nombre == 'oficial')
    ci = of.inversion[MONEDA]
    assert ci == 900.0 and of.coym_anual[MONEDA] == pytest.approx(27.0)
    assert of.anualidad[MONEDA] == pytest.approx(ci * frc(0.11, 25))
    perd = [of.perdidas_valor[a] for a in caso['anios']]
    # 107:RF-70: diferencia con el primer año sin instalación; con la demanda que crece, cada año pierde más que el 1.
    assert perd[-1] > perd[0]
    flujos = [ci + perd[0]] + [27.0 + p for p in perd[1:]]
    assert of.valor_presente[MONEDA] == pytest.approx(van(flujos, 0.11))
    assert of.confiabilidad['motor'] == 'abierto' and of.confiabilidad['alcance'] == 'reducido'
    assert of.confiabilidad['p_sin_servir_peor_n_1_mw'] > 0
    # Las dos completas solo difieren en la inversión: la más barata va primero.
    assert comp.orden == ['capex', 'oficial']


def test_107_rf5_valor_presente_por_el_anio_real_no_por_la_posicion(tmp_path):
    """107:RF-5 — art. 11.3 de la Norma Tarifas: cada flujo se actualiza por su año. La revisión de la norma
    (2026-12-08) halló que el VP se descontaba por la posición en la lista de años: con años salteados (cortes del
    estudio cada dos años) el segundo corte se descontaba un año y no dos."""
    caso, red, demanda = _caso()
    anios = list(caso['anios'])[::2]
    assert len(anios) >= 2 and anios[1] - anios[0] == 2
    reg = _registro(tmp_path, 'vigente_comprobada', perdidas=True)
    comp = evaluar(red, _alternativas(caso, red, tmp_path), demanda, anios, reg, _tablas(),
                   precios_barra=PRECIOS, factor_carga=0.6)
    of = next(a for a in comp.alternativas if a.nombre == 'oficial')
    usados = sorted(of.perdidas_valor)
    perd = [of.perdidas_valor[a] for a in usados]
    flujos = [900.0 + perd[0]] + [of.coym_por_anio[a][MONEDA] + p for a, p in zip(usados[1:], perd[1:])]
    esperado = sum(f / 1.11 ** (a - usados[0]) for a, f in zip(usados, flujos))
    assert of.valor_presente[MONEDA] == pytest.approx(esperado)


def test_sin_reglas_en_el_registro_la_alternativa_queda_incompleta(tmp_path):
    """107:RF-8 — sin tasa ni vida útil en el registro no hay valor presente: se dice qué regla falta."""
    caso, red, demanda = _caso()
    vacio = tmp_path / 'vacio'
    vacio.mkdir()
    (vacio / 'r.json').write_text(json.dumps({'esquema': 'registro_normativo_v1', 'normas': []}), encoding='utf-8')
    comp = evaluar(red, _alternativas(caso, red, tmp_path)[:1], demanda, caso['anios'], cargar_registro(vacio),
                   _tablas())
    assert comp.orden == [] and 'falta la regla pit.tasa_actualizacion' in ' '.join(comp.alternativas[0].motivos)


def _admite(*nombres):
    """Los parámetros nuevos de ``evaluar``: su ausencia es la falla de la aserción, no un TypeError."""
    import inspect
    faltan = [n for n in nombres if n not in inspect.signature(evaluar).parameters]
    assert not faltan, f'evaluar no recibe {faltan}'


@pytest.mark.parametrize('seed', (19, 31))
def test_107_rf73_cumplimiento_en_cada_anio_del_horizonte_con_el_n1(tmp_path, seed):
    """107:RF-73 y 107:RF-46 — art. 5.9.3 de la Norma Tarifas: cada alternativa debe «cumplir durante todo el horizonte
    de 10 años con las normas vigentes». Antes el N-1 solo se medía en los años de la programación y nadie miraba las
    violaciones de los demás años: una alternativa que incumplía en un año intermedio competía igual. Con los años de la
    programación salteados (el primero y el último), el intermedio también se verifica, en el caso base y en el N-1."""
    _admite('limites', 'tension')
    caso, red, demanda = _caso(seed)
    programacion = list(caso['anios'])[::2]
    reg = _registro(tmp_path, 'vigente_comprobada', perdidas=True)
    estrictos = {'cargabilidad_max_pct': {'valor': 0.001}, 'tension_min_pu': {'valor': 0.0},
                 'tension_max_pu': {'valor': 9.0}}
    comp = evaluar(red, _alternativas(caso, red, tmp_path), demanda, programacion, reg, _tablas(),
                   precios_barra=PRECIOS, factor_carga=0.6, limites=estrictos)
    for alt in comp.alternativas:
        evaluados = set(alt.perdidas_demanda)
        assert evaluados - set(programacion), 'el horizonte tiene años fuera de la programación'
        assert {v['anio'] for v in alt.violaciones if v['caso'] == 'base'} == evaluados
        assert {v['anio'] for v in alt.violaciones if v['caso'].startswith('N-1')} == evaluados
        assert alt.cumple is False
    assert comp.orden == [] and set(comp.fuera_de_comparacion) == {a.nombre for a in comp.alternativas}
    assert any('5.9.3' in a and 'oficial no cumple' in a for a in comp.avisos), comp.avisos
    # Con límites holgados y sin elementos que exijan el N-1 (umbral de demanda inalcanzable), todas cumplen; con el
    # umbral en 0 MW, el N-1 de un transformador radial deja barras sin tensión y eso sí es incumplir (12.3.1).
    holgados = {'cargabilidad_max_pct': {'valor': 1e9}, 'tension_min_pu': {'valor': 0.0},
                'tension_max_pu': {'valor': 9.0}}
    (tmp_path / 'sin_n1').mkdir()
    sin_n1 = _registro(tmp_path / 'sin_n1','vigente_comprobada', perdidas=True, n1_min=1e9)
    bien = evaluar(red, _alternativas(caso, red, tmp_path), demanda, programacion, sin_n1, _tablas(),
                   precios_barra=PRECIOS, factor_carga=0.6, limites=holgados)
    assert {a.nombre: a.cumple for a in bien.alternativas if a.completa} == {'oficial': True, 'capex': True}
    assert set(bien.orden) == {'oficial', 'capex'} and not any('5.9.3' in a for a in bien.avisos)


@pytest.mark.parametrize('seed', (19, 31))
def test_107_rf74_perdidas_con_la_demanda_coincidente_con_el_sein(tmp_path, seed):
    """107:RF-74 — art. 3.18: la máxima demanda del área se toma «en forma coincidente con la máxima demanda del
    SEIN». Antes las pérdidas salían siempre del flujo con la demanda no coincidente (la suma de las máximas del
    diagnóstico). Con la coincidente de un año (aquí, la mitad), las pérdidas de ese año salen de ella y lo dicen; los
    demás años siguen con la no coincidente y la comparación lo avisa."""
    _admite('demanda_perdidas')
    caso, red, demanda = _caso(seed)
    anios = list(caso['anios'])
    reg = _registro(tmp_path, 'vigente_comprobada', perdidas=True)
    medio = anios[1]
    sein = {medio: {b: (p * 0.5, q * 0.5) for b, (p, q) in demanda[medio].items()}}
    sin = evaluar(red, _alternativas(caso, red, tmp_path), demanda, anios, reg, _tablas(),
                  precios_barra=PRECIOS, factor_carga=0.6)
    con = evaluar(red, _alternativas(caso, red, tmp_path), demanda, anios, reg, _tablas(),
                  precios_barra=PRECIOS, factor_carga=0.6, demanda_perdidas=sein)
    a_sin = next(a for a in sin.alternativas if a.nombre == 'oficial')
    a_con = next(a for a in con.alternativas if a.nombre == 'oficial')
    assert a_con.perdidas_demanda[medio] == 'coincidente_sein'
    assert all(a_con.perdidas_demanda[a] == 'no_coincidente' for a in anios if a != medio)
    assert a_con.perdidas_mw[medio] < a_sin.perdidas_mw[medio]
    assert all(a_con.perdidas_mw[a] == pytest.approx(a_sin.perdidas_mw[a]) for a in anios if a != medio)
    aviso = next(a for a in con.avisos if '3.18' in a)
    assert str(anios[0]) in aviso and str(anios[-1]) in aviso
    todos = evaluar(red, _alternativas(caso, red, tmp_path), demanda, anios, reg, _tablas(), precios_barra=PRECIOS,
                    factor_carga=0.6, demanda_perdidas={a: demanda[a] for a in anios})
    assert not any('3.18' in a for a in todos.avisos)

"""Spec 108 T75 — los cargos adicionales de la etapa III de los TdR del VAD (108:RF-88 a RF-95).

Por qué. Hasta el 2026-12-08 la spec dejaba «fuera de alcance» el factor de reajuste del VADMT por calidad de
suministro, el plan de despliegue de SMI (Anexo N° 8) y los proyectos de innovación tecnológica y eficiencia energética,
y el procedimiento los nombraba como huecos. La matriz de cobertura de los TdR (108:RF-81) los dejó sin RF ni código:
ahora entran, con cada número del registro y su cita, y con lo que solo la empresa puede dar como entrada declarada.

Dos empresas sintéticas («A» y «B», moneda US$): cada cifra esperada se calcula aquí a mano con la tasa del art. 79 de
la LCE que da el registro real; ningún dato de una distribuidora.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
from pathlib import Path

import jsonschema
import pytest

from convertersmartgrid.dominio.registro_normativo import cargar_registro
from convertersmartgrid.dominio.util import frc

RAIZ = Path(__file__).resolve().parents[1]
FICHERO = RAIZ / 'config' / 'vad' / 'tdr_vad_2026_cargos_adicionales.json'
ESQUEMA = RAIZ / 'src' / 'convertersmartgrid' / 'schemas' / 'registro_normativo_v1.schema.json'
PROTECCION = 'Equipamiento de protección, seccionamiento y maniobra MT.'
OPERACION = 'Operación de equipamiento de protección, seccionamiento y maniobra MT.'


def _mod():
    """Lo nuevo de la T75: su ausencia es la falla de la aserción, no un error al importar."""
    nombre = 'convertersmartgrid.aplicacion.vad.cargos_adicionales'
    assert importlib.util.find_spec(nombre) is not None, 'falta el cálculo de los cargos adicionales (108 T75)'
    return importlib.import_module(nombre)


@pytest.fixture(scope='module')
def reg():
    return cargar_registro(RAIZ / 'config' / 'vad', RAIZ / 'config' / 'normativa')


@pytest.fixture(scope='module')
def tasa(reg):
    from convertersmartgrid.dominio.registro_normativo import regla_remitida
    return float(regla_remitida(reg, 'vad.cargos.tasa').valor)


# ------------------------------------------------------------------------------------------------ RF-88: el registro
def test_108_rf88_las_reglas_de_los_cargos_estan_citadas_y_cumplen_el_esquema(reg):
    """108:RF-88 — cada número de los cargos adicionales sale de una regla de los TdR con su cita literal, su página y
    sus líneas; la tasa remite a la del art. 79 de la LCE (una sola tasa en el registro)."""
    jsonschema.validate(json.loads(FICHERO.read_text(encoding='utf-8')), json.loads(ESQUEMA.read_text(encoding='utf-8')))
    m = _mod()
    for clave in m.REGLAS_USADAS:
        rv = reg.regla(clave)
        assert rv.obligatoria and rv.regla.citada and rv.regla.pagina and rv.regla.lineas, clave
    assert reg.regla('vad.cargos.innovacion.tope_ingresos').regla.valor == 0.01
    assert reg.regla('vad.cargos.calidad.tope_vadmt').regla.valor == 0.05
    assert reg.regla('vad.cargos.calidad.valor_ens').regla.valor == 1.0
    assert reg.regla('vad.cargos.smi.evaluacion').regla.valor == {'horizonte_anios': 30, 'vida_util_medidor_anios': 15}
    assert reg.regla('vad.cargos.innovacion.anios').regla.valor == 4
    assert '1% de' in reg.regla('vad.cargos.innovacion.tope_ingresos').regla.cita_literal
    assert '5% del VADMT' in reg.regla('vad.cargos.calidad.tope_vadmt').regla.cita_literal


def test_108_rf88_sin_una_regla_el_rubro_queda_sin_calcular_y_la_nombra(tmp_path):
    """108:RF-88 — con un registro sin las reglas de los cargos, ningún rubro inventa su tope ni su tasa: cada uno es un
    hueco que nombra la regla que falta."""
    m = _mod()
    datos = {'esquema': 'registro_normativo_v1', 'normas': [{
        'acto': 'tdr-sintetico', 'titulo': 'TdR sintético', 'estado_juridico': 'vigente_comprobada', 'sha256': 'c' * 64,
        'vigencia_desde': '2001-01-01', 'reglas': [
            {'clave': 'vad.vida_util_anios', 'valor': 30, 'cita_literal': '«30 años»', 'lineas': '1'}]}]}
    (tmp_path / 'r').mkdir()
    (tmp_path / 'r' / 'tdr.json').write_text(json.dumps(datos), encoding='utf-8')
    vacio = cargar_registro(tmp_path / 'r')
    r = m.evaluar_cargos(vacio, _entrada_a(), periodo='2026-2030')
    for clave in m.RUBROS:
        assert not r[clave].calculado and 'vad.cargos.' in r[clave].hueco, (clave, r[clave].hueco)


# ------------------------------------------------------------------------------------- RF-89 a RF-91: calidad
def _calidad_a() -> dict:
    return {'sistemas': [{
        'sistema': 'SA1', 'anio_real': 2025, 'saifi_real': 10.0, 'saidi_real': 20.0,
        'objetivos': [{'saifi': 9.0, 'saidi': 18.0}, {'saifi': 8.5, 'saidi': 17.0}, {'saifi': 8.0, 'saidi': 16.0},
                      {'saifi': 7.0, 'saidi': 15.0}],
        'inversion': {PROTECCION: 100000.0}, 'coym': {OPERACION: 5000.0},
        'remuneracion_vadmt_anual': 1000000.0, 'energia_anual_kwh': 8760000.0}]}


def _entrada_a() -> dict:
    return {'contrato': 'cargos_adicionales_vad_v1', 'moneda': 'USD', 'ambito_fonafe': False,
            'reajuste_calidad': _calidad_a(), 'innovacion': _innovacion_a(), 'smi': _smi_a()}


def test_108_rf89_el_factor_de_reajuste_es_uno_mas_el_costo_anual_entre_el_vadmt(reg, tasa):
    """108:RF-89 — empresa A: el costo anual de la propuesta es la anualidad de la inversión (tasa del art. 79, 30 años)
    más el COyM; el factor, 1 + C/R; el seguimiento empieza el año 3."""
    m = _mod()
    r = m.factor_reajuste_calidad(reg, _calidad_a(), anios_periodo=4)
    assert r.calculado and not r.hueco, r.hueco
    s = r.resultado['sistemas']['SA1']
    costo = 100000.0 * frc(tasa, 30) + 5000.0
    assert s['estado'] == 'calculado'
    assert s['costo_anual'] == pytest.approx(costo)
    assert s['factor'] == pytest.approx(1 + costo / 1000000.0)
    assert s['tope'] == pytest.approx(0.05 * 1000000.0)
    assert r.resultado['seguimiento_desde_anio'] == 3
    assert 'vad.cargos.calidad.tope_vadmt' in r.reglas


def test_108_rf90_objetivos_mal_formados_o_un_costo_sobre_el_tope_no_dan_factor(reg):
    """108:RF-90 — empresa B: un sistema cuyo costo pasa del 5 % del VADMT, otro con un objetivo peor que el real, otro
    con tres objetivos para un periodo de cuatro años y otro que no mejora: ninguno tiene factor y cada uno dice por
    qué; sin propuesta, el rubro es un hueco nombrado."""
    m = _mod()
    base = _calidad_a()['sistemas'][0]
    caros = {**base, 'sistema': 'SB1', 'inversion': {PROTECCION: 500000.0}, 'remuneracion_vadmt_anual': 100000.0}
    peor = {**base, 'sistema': 'SB2', 'objetivos': [*base['objetivos'][:3], {'saifi': 11.0, 'saidi': 15.0}]}
    cortos = {**base, 'sistema': 'SB3', 'objetivos': base['objetivos'][:3]}
    igual = {**base, 'sistema': 'SB4', 'objetivos': [{'saifi': 10.0, 'saidi': 20.0}] * 4}
    r = m.factor_reajuste_calidad(reg, {'sistemas': [caros, peor, cortos, igual]}, anios_periodo=4)
    assert not r.calculado
    s = r.resultado['sistemas']
    assert all(s[k]['estado'] == 'hueco' and s[k].get('factor') is None for k in ('SB1', 'SB2', 'SB3', 'SB4'))
    assert '5 %' in s['SB1']['motivo'] and 'SAIFI' in s['SB2']['motivo'] and '4' in s['SB3']['motivo']
    assert 'no mejora' in s['SB4']['motivo']
    assert all(k in r.hueco for k in ('SB1', 'SB2', 'SB3', 'SB4'))
    vacio = m.factor_reajuste_calidad(reg, None, anios_periodo=4)
    assert not vacio.calculado and 'SAIFI' in vacio.hueco


def test_108_rf91_la_ens_evitada_se_valora_y_el_pide_de_fonafe_se_retira(reg, tasa):
    """108:RF-91 — con la energía anual, la ENS evitada (reducción del SAIDI × energía / 8760) se valora a 1 US$/kWh; en
    una empresa del FONAFE, los proyectos del PIDE que la propuesta de calidad declara se listan para retirarlos de la
    anualidad del PIDE. Sin la energía, la evaluación técnico-económica es un aviso y el factor sigue."""
    m = _mod()
    datos = _calidad_a()
    datos['sistemas'][0]['proyectos_pide'] = ['Reconectador R-1']
    r = m.factor_reajuste_calidad(reg, datos, anios_periodo=4, ambito_fonafe=True)
    s = r.resultado['sistemas']['SA1']
    assert s['ens_evitada_kwh'] == pytest.approx((20.0 - 15.0) * 8760000.0 / 8760)
    assert s['beneficio_ens'] == pytest.approx(5000.0)
    assert r.resultado['retirar_del_pide'] == ['Reconectador R-1']
    sin = _calidad_a()
    del sin['sistemas'][0]['energia_anual_kwh']
    r2 = m.factor_reajuste_calidad(reg, sin, anios_periodo=4)
    assert r2.calculado and r2.resultado['sistemas']['SA1'].get('beneficio_ens') is None
    assert any('energía anual' in a for a in r2.avisos)


# ---------------------------------------------------------------------------------------------- RF-92, RF-93: SMI
def _zona(codigo, medidores, capex, opex, beneficio, **kw) -> dict:
    return {'codigo': codigo, 'nombre': f'Zona {codigo}', 'sed': [f'{codigo}-SED1', f'{codigo}-SED2'],
            'medidores_por_anio': medidores, 'cuadro4': {'Medidores inteligentes': capex},
            'cuadro5': {'Operación y Mantenimiento del Sistema de Gestión y Operación': opex},
            'cuadro6': {'Reducción de las pérdidas técnicas y comerciales': beneficio}, **kw}


def _smi_a() -> dict:
    return {'zonas': [_zona('ZA1', [100, 100], 40000.0, 2000.0, 8000.0, en_operacion={'1': 100}),
                      _zona('ZA2', [50], 30000.0, 1000.0, 500.0)]}


def _bc_a_mano(medidores, capex, opex, beneficio, r, horizonte=30, vida=15):
    n = sum(medidores)
    cpm, opm, bpm = capex / n, opex / n, beneficio / n
    instal = [0.0] * (horizonte + 1)
    for k, x in enumerate(medidores, 1):
        instal[k] = float(x)
    vb = vc = 0.0
    acumulado = 0.0
    for t in range(horizonte + 1):
        acumulado += instal[t]
        repone = instal[t - vida] if t - vida >= 0 else 0.0
        c = cpm * (instal[t] + repone) + opm * acumulado
        b = bpm * acumulado
        vb += b / (1 + r) ** t
        vc += c / (1 + r) ** t
    return vb / vc


def test_108_rf92_el_bc_a_30_anios_por_zona_y_de_la_concesion_con_la_reposicion(reg, tasa):
    """108:RF-92 — empresa A: el B/C de cada zona a 30 años con la tasa registrada y los medidores repuestos a los 15
    años; las zonas se priorizan por B/C y la que no llega a 1 se nombra como no conveniente."""
    m = _mod()
    r = m.plan_smi(reg, _smi_a())
    assert r.calculado, r.hueco
    z = r.resultado['zonas']
    assert z['ZA1']['beneficio_costo'] == pytest.approx(_bc_a_mano([100, 100], 40000.0, 2000.0, 8000.0, tasa))
    assert z['ZA2']['beneficio_costo'] == pytest.approx(_bc_a_mano([50], 30000.0, 1000.0, 500.0, tasa))
    assert z['ZA1']['conveniente'] and not z['ZA2']['conveniente']
    assert r.resultado['priorizacion'] == ['ZA1', 'ZA2']
    assert 'ZA2' in ' '.join(r.avisos)
    sin_repo = _bc_a_mano([100, 100], 40000.0, 2000.0, 8000.0, tasa, vida=99)
    assert z['ZA1']['beneficio_costo'] < sin_repo, 'la reposición a los 15 años encarece la zona'
    assert 0 < r.resultado['integral']['beneficio_costo'] < z['ZA1']['beneficio_costo']


def test_108_rf92_una_zona_sin_sed_o_con_un_cronograma_de_mas_de_ocho_anios_se_rechaza(reg):
    """108:RF-92 — empresa B: la zona sin la lista de sus SED y la de nueve años de cronograma no se evalúan y se dice
    por qué; sin plan, el rubro es un hueco nombrado."""
    m = _mod()
    sin_sed = _zona('ZB1', [10], 1000.0, 10.0, 100.0)
    sin_sed['sed'] = []
    largo = _zona('ZB2', [1] * 9, 1000.0, 10.0, 100.0)
    r = m.plan_smi(reg, {'zonas': [sin_sed, largo, _zona('ZB3', [10, 10, 10], 6000.0, 60.0, 900.0)]})
    assert not r.calculado
    z = r.resultado['zonas']
    assert z['ZB1']['estado'] == 'hueco' and 'SED' in z['ZB1']['motivo']
    assert z['ZB2']['estado'] == 'hueco' and '8' in z['ZB2']['motivo']
    assert z['ZB3']['estado'] == 'calculado'
    assert 'ZB1' in r.hueco and 'ZB2' in r.hueco
    assert not m.plan_smi(reg, None).calculado


def test_108_rf93_lo_reconocido_solo_por_los_medidores_en_operacion_comercial(reg, tasa):
    """108:RF-93 — el costo anual por medidor de la zona conveniente es su inversión por el FRC a 15 años más su OyM;
    lo reconocido del año 1 es ese costo por los 100 medidores declarados en operación comercial; la zona no
    conveniente no suma aunque declare medidores, y sin ninguno declarado lo reconocido es cero y se dice."""
    m = _mod()
    datos = _smi_a()
    datos['zonas'][1]['en_operacion'] = {'1': 50}
    r = m.plan_smi(reg, datos)
    unitario = 40000.0 / 200 * frc(tasa, 15) + 2000.0 / 200
    assert r.resultado['zonas']['ZA1']['costo_anual_por_medidor'] == pytest.approx(unitario)
    assert r.resultado['reconocimiento']['por_anio'] == {'1': pytest.approx(100 * unitario)}
    sin = _smi_a()
    del sin['zonas'][0]['en_operacion']
    r2 = m.plan_smi(reg, sin)
    assert r2.resultado['reconocimiento']['por_anio'] == {}
    assert 'operación comercial' in r2.resultado['reconocimiento']['motivo']
    mas = _smi_a()
    mas['zonas'][0]['en_operacion'] = {'1': 150}
    r3 = m.plan_smi(reg, mas)
    assert r3.resultado['zonas']['ZA1']['estado'] == 'hueco' and 'instalados' in r3.resultado['zonas']['ZA1']['motivo']


# ----------------------------------------------------------------------------------------------- RF-94: innovación
def _memoria(**kw) -> dict:
    return {'descripcion': 'Telecontrol de reconectadores', 'antecedentes': 'probado en otra red',
            'ventajas': 'menos maniobras en campo', 'impacto_eficiencia': 'menos pérdidas por maniobra',
            'costos_implementacion_oym': 'ver series', 'tir': 0.2, 'van': 5000.0, 'periodo_retorno': 3.0,
            'cronograma': 'año 1', **kw}


def _innovacion_a() -> dict:
    return {'ingresos_anio_anterior': 10000000.0, 'pot0': {'MT': 50000.0},
            'proyectos': [
                {'id': 'P1', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': _memoria(), 'aprobado': True,
                 'inversion': [40000.0, 0.0, 0.0, 0.0], 'oym': [1000.0] * 4},
                {'id': 'P2', 'tipo': 'eficiencia', 'nivel': 'MT', 'memoria': _memoria(),
                 'inversion': [10000.0, 0.0, 0.0, 0.0], 'oym': [0.0] * 4}]}


def test_108_rf94_vpra_tope_y_cargo_de_innovacion_por_nivel(reg, tasa):
    """108:RF-94 — empresa A: el VPRA de P1 es Σ aVNR_n/(1+i)^(n−1) + OyM_n con su inversión anualizada a 4 años; el de
    eficiencia sin la reducción de costos de generación no entra y se dice; el cargo de MT es VPRA / POT_NT-0."""
    m = _mod()
    r = m.cargo_innovacion(reg, _innovacion_a())
    assert r.calculado, r.hueco
    f4 = frc(tasa, 4)
    avnr = 40000.0 * f4
    vpra = sum(avnr / (1 + tasa) ** (n - 1) + 1000.0 for n in range(1, 5))
    hoja = {f['id']: f for f in r.resultado['hoja_consolidada']}
    assert hoja['P1']['vpra'] == pytest.approx(vpra) and hoja['P1']['estado'] == 'reconocido'
    assert hoja['P2']['estado'] == 'no_admisible' and 'reducción de los costos de generación' in hoja['P2']['motivo']
    assert r.resultado['tope'] == pytest.approx(0.01 * 10000000.0)
    assert r.resultado['por_nivel']['MT']['cargo'] == pytest.approx(vpra / 50000.0)
    assert r.resultado['por_nivel']['MT']['cargo_aprobado'] == pytest.approx(vpra / 50000.0)
    anexo = {f['proyecto']: f for f in r.resultado['anexo3_8']}
    assert anexo['P1']['costos'] == [41000.0, 1000.0, 1000.0, 1000.0]


def test_108_rf94_sobre_el_tope_o_duplicado_en_el_pide_el_proyecto_no_entra(reg, tasa):
    """108:RF-94 — empresa B (FONAFE): por TIR, P1 entra y P2 ya no cabe en el 1 % de los ingresos; P3 está también en
    el PIDE y no se duplica; P4 no trae su TIR y su memoria se rechaza nombrando el campo."""
    m = _mod()
    datos = {'ingresos_anio_anterior': 5000000.0, 'pot0': {'MT': 20000.0, 'BT': 10000.0},
             'proyectos': [
                 {'id': 'P2', 'tipo': 'innovacion', 'nivel': 'BT', 'memoria': _memoria(tir=0.1),
                  'inversion': [20000.0, 0.0, 0.0, 0.0], 'oym': [0.0] * 4},
                 {'id': 'P1', 'tipo': 'eficiencia', 'nivel': 'MT', 'memoria': _memoria(tir=0.3),
                  'reduccion_costos_generacion': 12000.0, 'inversion': [40000.0, 0.0, 0.0, 0.0], 'oym': [0.0] * 4},
                 {'id': 'P3', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': _memoria(tir=0.5), 'en_pide': True,
                  'inversion': [1000.0, 0.0, 0.0, 0.0], 'oym': [0.0] * 4},
                 {'id': 'P4', 'tipo': 'innovacion', 'nivel': 'MT', 'memoria': _memoria(tir=None),
                  'inversion': [1000.0, 0.0, 0.0, 0.0], 'oym': [0.0] * 4}]}
    r = m.cargo_innovacion(reg, datos, ambito_fonafe=True)
    hoja = {f['id']: f for f in r.resultado['hoja_consolidada']}
    assert hoja['P1']['estado'] == 'reconocido' and hoja['P1']['vpra'] == pytest.approx(40000.0 * (1 + tasa))
    assert hoja['P2']['estado'] == 'excede_tope' and '1 %' in hoja['P2']['motivo']
    assert hoja['P3']['estado'] == 'duplicado_pide'
    assert hoja['P4']['estado'] == 'no_admisible' and 'tir' in hoja['P4']['motivo']
    assert [f['id'] for f in r.resultado['hoja_consolidada']][:2] == ['P1', 'P2'], 'la hoja va por prioridad'
    assert 'BT' not in r.resultado['por_nivel'] or r.resultado['por_nivel']['BT']['vpra'] == 0
    assert r.resultado['por_nivel']['MT']['cargo_aprobado'] == 0, 'ninguno está aprobado aún'


# -------------------------------------------------------------------------------------- RF-95: la etapa III
def test_108_rf95_evaluar_los_tres_rubros_y_el_procedimiento_deja_de_nombrarlos(reg, tmp_path):
    """108:RF-95 — con la entrada completa de la empresa A los tres rubros se calculan; el procedimiento del TdR ya no
    los nombra como pendientes en la etapa III; un rubro que sigue sin calcular conserva su hueco."""
    m = _mod()
    from convertersmartgrid.aplicacion.vad import procedimiento as proc
    r = m.evaluar_cargos(reg, _entrada_a(), periodo='2026-2030')
    assert all(r[k].calculado for k in m.RUBROS), {k: r[k].hueco for k in m.RUBROS}
    paso = m.paso_de_linea(r)
    linea = {'pasos': {'pide': {'estado': 'OK'}, 'cargos_adicionales': paso}}
    falta = proc._falta_de_etapa_iii(linea)
    assert falta == [], falta
    sin_smi = {**_entrada_a()}
    del sin_smi['smi']
    paso2 = m.paso_de_linea(m.evaluar_cargos(reg, sin_smi, periodo='2026-2030'))
    falta2 = proc._falta_de_etapa_iii({'pasos': {'pide': {'estado': 'OK'}, 'cargos_adicionales': paso2}})
    assert len(falta2) == 1 and 'SMI' in falta2[0], falta2
    assert len(proc._falta_de_etapa_iii(None)) == 1 + len(m.RUBROS), 'sin línea: el PIDE y los tres rubros'
    with pytest.raises(Exception, match='cargos_adicionales_vad_v1'):
        m.evaluar_cargos(reg, {'contrato': 'otro'}, periodo='2026-2030')

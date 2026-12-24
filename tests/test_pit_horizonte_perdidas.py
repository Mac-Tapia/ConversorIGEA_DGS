"""Spec 107 T76 — la comparación de alternativas en todo el horizonte de la Norma Tarifas, las pérdidas valoradas como
dicen sus arts. 11.3 y 21, y el F-205 «Selección de alternativa óptima» (107:RF-67 a 107:RF-72).

Registro, costos, precios en barra y factor de carga sintéticos: ningún valor de una empresa ni de un periodo. Dos
semillas del perfil A, con áreas, tensiones, años y demandas distintos."""
from __future__ import annotations

import calendar
import json
from pathlib import Path

import pytest
from datos_pit import perfil_a

from convertersmartgrid.adaptadores.pit.alternativas import evaluar
from convertersmartgrid.adaptadores.pit.diagnostico import agregar_demanda
from convertersmartgrid.adaptadores.pit.f205 import celdas_f205
from convertersmartgrid.adaptadores.pit.motores import ejecutar
from convertersmartgrid.aplicacion.costos_fuentes import (
    Costo,
    FuenteCostos,
    TablaCostos,
)
from convertersmartgrid.aplicacion.pit.red_area import desde_ambito
from convertersmartgrid.dominio.pit.ambito import areas_del_perfil, reunir
from convertersmartgrid.dominio.registro_normativo import cargar_registro

NORMATIVA = Path(__file__).resolve().parents[1] / 'config' / 'normativa'
SEMILLAS = (19, 41)
HORIZONTE = 10
FC = 0.6
FPERD = 0.3 * FC + 0.7 * FC ** 2


def _precios(moneda):
    return {'barra': 'BRG-SINT', 'resolucion': 'SINT-PB', 'moneda': moneda, 'potencia_kw_mes': 20.0,
            'energia_kwh': 0.05}


def _horas(anio):
    return 8784 if calendar.isleap(anio) else 8760


def _registro(tmp_path, caso, red):
    def regla(clave, valor):
        return {'clave': clave, 'valor': valor, 'cita_literal': f'«{clave}»', 'pagina': '1',
                'articulo_o_anexo': f'art. sint. {clave}'}
    t = red.de_tipo('trafo2')[0]
    reglas = [regla('pit.vida_util_anios', 25), regla('pit.coym_pct', 3.0),
              regla('pit.horizonte_alternativas_anios', HORIZONTE),
              regla('pit.criterio_alternativas', 'minimo_costo_total_inversion_coym_perdidas'),
              regla('pit.costo_total', 'valor_presente(inversion+operacion+mantenimiento+perdidas)'),
              regla('pit.coym_metodo', 'porcentaje_de_la_inversion'),
              regla('pit.tasa_actualizacion_fuente', 'art. 79 de la LCE'),
              # Un umbral que ningún elemento sintético alcanza: el N-1 no es de esta prueba y así no la alarga.
              regla('pit.n1_demanda_min_mw', 1e9),
              regla('pit.factor_perdidas', {'a': 0.3, 'b': 0.7}),
              regla('pit.niveles_tension_kv', {'AT': [t['vn_hv_kv']], 'MT': [t['vn_lv_kv']]}),
              regla('pit.tasa_actualizacion', 0.11)]
    datos = {'esquema': 'registro_normativo_v1', 'normas': [
        {'acto': 'SINT-V', 'titulo': 'Vigente', 'estado_juridico': 'vigente_comprobada', 'sha256': 'd' * 64,
         'vigencia_desde': '2001-01-01', 'reglas': reglas}]}
    carpeta = tmp_path / f'reg-{caso["area"]}'
    carpeta.mkdir(exist_ok=True)
    (carpeta / 'r.json').write_text(json.dumps(datos), encoding='utf-8')
    return cargar_registro(carpeta)


def _tablas(moneda):
    fuente = FuenteCostos('Módulos sintéticos', 'transmision', 'SINT-001', 2001, moneda, 'https://ejemplo.invalid',
                          '2001-01-01', 'f' * 64)
    filas = {(c, '', '', ''): Costo(c, '', '', '', d, {'total': v}, fuente, unidad='u')
             for c, d, v in (('TP-SINT', 'Transformador sintético', 900.0),
                             ('TP-CARO', 'Transformador sintético caro', 2000.0))}
    return {'transmision': TablaCostos(fuente, filas)}


def _caso(tmp_path, seed):
    caso = perfil_a(seed)
    area = areas_del_perfil(caso['perfil'], caso['area'])[0]
    red = desde_ambito(reunir(area, caso['elementos']))
    return caso, red, agregar_demanda(area, red, caso['proyeccion']), _registro(tmp_path, caso, red)


def _alternativas(caso, red):
    s = caso['pistas']['sets']
    altas = []
    for nombre, set_, codigo in (('barata', s[0], 'TP-SINT'), ('cara', s[1], 'TP-CARO')):
        t = next(e for e in red.de_tipo('trafo2') if e['set'] == set_)
        altas.append({'nombre': nombre, 'cambios': [
            {'accion': 'alta', 'elemento': {**t, 'id': f'{t["id"]}-{nombre}'}, 'anio': caso['anios'][0],
             'descripcion': f'Transformador en paralelo en {set_}',
             'costo': {'codigo': codigo, 'cantidad': 1, 'unidad': 'u'}}]})
    return altas


def _alt(comp, nombre='barata'):
    return next(a for a in comp.alternativas if a.nombre == nombre)


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf67_el_flujo_cubre_cada_anio_del_horizonte_con_demanda(tmp_path, seed):
    """107:RF-67 — arts. 3.14 y 5.9.3 de la Norma Tarifas: la alternativa tiene que cumplir y costearse en todo el
    horizonte de 10 años. La revisión del 2026-12-08 halló que la comparación solo corría el flujo en los años del
    diagnóstico (1 a 5, 8 y 10): las pérdidas de los años 6, 7 y 9 no entraban en el valor presente."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    pedidos = [anios[0], anios[-1]]
    comp = evaluar(red, _alternativas(caso, red), demanda, pedidos, reg, _tablas('USD'),
                   precios_barra=_precios('USD'), factor_carga=FC)
    of = _alt(comp)
    assert sorted(of.perdidas_mw) == anios
    assert all(of.perdidas_origen.get(a) == 'flujo' for a in anios), of.perdidas_origen
    assert sorted(of.coym_por_anio) == anios[1:]
    assert of.completa


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf68_anio_sin_demanda_entre_dos_con_flujo_se_interpola(tmp_path, seed):
    """107:RF-68 — un año del horizonte sin demanda proyectada, entre dos que la tienen, no se omite: sus pérdidas se
    interpolan en línea recta entre esos dos años y la alternativa dice de cuáles salen. Omitirlo en silencio dejaba un
    año sin pérdidas en el valor presente, que favorece a la alternativa que más pierde."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    a, medio, b = anios[0], anios[1], anios[2]
    sin_medio = {k: v for k, v in demanda.items() if k != medio}
    comp = evaluar(red, _alternativas(caso, red), sin_medio, [a, b], reg, _tablas('USD'),
                   precios_barra=_precios('USD'), factor_carga=FC)
    of = _alt(comp)
    esperado = of.perdidas_mw[a] + (of.perdidas_mw[b] - of.perdidas_mw[a]) * (medio - a) / (b - a)
    assert of.perdidas_mw.get(medio) == pytest.approx(esperado)
    origen = of.perdidas_origen.get(medio, '')
    assert 'interpolad' in origen and str(a) in origen and str(b) in origen, origen
    assert medio in of.perdidas_valor and of.completa


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf69_los_anios_que_faltan_del_horizonte_se_nombran(tmp_path, seed):
    """107:RF-69 — art. 3.14: 10 años de comparación. Si la proyección acaba antes, la alternativa nombra cada año que
    falta y la comparación lo avisa con el artículo; nunca se recorta el horizonte en silencio."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    comp = evaluar(red, _alternativas(caso, red), demanda, anios, reg, _tablas('USD'),
                   precios_barra=_precios('USD'), factor_carga=FC)
    faltan = list(range(anios[-1] + 1, anios[0] + HORIZONTE))
    for alt in comp.alternativas:
        assert alt.anios_faltantes == faltan
        assert any(h.get('regla') == 'pit.horizonte_alternativas_anios' and h.get('anio') == faltan[0]
                   for h in alt.huecos), alt.huecos
    assert any(str(faltan[0]) in a and str(faltan[-1]) in a and '3.14' in a for a in comp.avisos), comp.avisos


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf70_perdidas_como_diferencia_con_el_primer_anio_sin_instalacion(tmp_path, seed):
    """107:RF-70 — art. 11.3: las pérdidas de cada alternativa son la diferencia, año a año, con las del primer año sin
    ninguna instalación, en potencia y en energía, a los precios de la Barra de Referencia de Generación; la energía,
    con el factor de pérdidas del art. 21.2 (0,3·FC + 0,7·FC²) y las horas del año. Antes se valoraban las pérdidas
    totales con un precio y unas horas que el registro no trae: no son constantes de la norma."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    precios = _precios('USD')
    comp = evaluar(red, _alternativas(caso, red), demanda, anios, reg, _tablas('USD'), precios_barra=precios,
                   factor_carga=FC)
    base = ejecutar('flujo', red, demanda[anios[0]], motor='abierto')['resultado'].perdidas_mw
    for alt in comp.alternativas:
        for a in anios:
            dp = alt.perdidas_mw[a] - base
            de = alt.perdidas_mw[a] * FPERD * _horas(a) - base * FPERD * _horas(anios[0])
            esperado = dp * 1000 * 12 * precios['potencia_kw_mes'] + de * 1000 * precios['energia_kwh']
            assert alt.perdidas_valor.get(a) == pytest.approx(esperado), (alt.nombre, a)
            assert alt.perdidas_mwh.get(a) == pytest.approx(alt.perdidas_mw[a] * FPERD * _horas(a))
        d = alt.valor_presente_desglose.get('USD') or {}
        assert d.get('total') == pytest.approx(alt.valor_presente['USD'])
        assert d['inversion'] + d['coym'] + d['perdidas'] == pytest.approx(d['total'])
        esperado_p = sum(alt.perdidas_valor[a] / 1.11 ** (a - anios[0]) for a in anios)
        assert d['perdidas'] == pytest.approx(esperado_p)
    assert comp.reglas['pit.factor_perdidas']['valor'] == {'a': 0.3, 'b': 0.7}


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf71_factor_de_carga_de_la_proyeccion_o_declarado_y_lo_que_falta(tmp_path, seed):
    """107:RF-71 — art. 21.3: FC = E / (Pmax · T) de la proyección de cada año; sin la energía, el factor de carga que
    declara el área, con su aviso. Sin factor de carga o sin los precios en barra del área, las pérdidas no se valoran y
    la comparación nombra el dato que falta, sin suponer ninguna cifra."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    alts = _alternativas(caso, red)
    pmax = {a: sum(p for p, _ in demanda[a].values()) for a in anios}
    energia = {a: pmax[a] * 8760 * (0.5 + 0.02 * k) for k, a in enumerate(anios)}
    comp = evaluar(red, alts, demanda, anios, reg, _tablas('USD'), precios_barra=_precios('USD'), energia_mwh=energia)
    of = _alt(comp)
    for a in anios:
        assert of.factor_carga.get(a) == pytest.approx(energia[a] / (pmax[a] * _horas(a)))
    assert of.perdidas_valor and not any('declarado' in a for a in comp.avisos)
    declarado = evaluar(red, alts, demanda, anios, reg, _tablas('USD'), precios_barra=_precios('USD'),
                        factor_carga=FC)
    assert any('factor de carga' in a and 'declarado' in a for a in declarado.avisos), declarado.avisos
    sin_precios = evaluar(red, alts, demanda, anios, reg, _tablas('USD'), factor_carga=FC)
    assert not _alt(sin_precios).perdidas_valor and _alt(sin_precios).completa
    assert any('precios_barra_referencia' in a for a in sin_precios.avisos), sin_precios.avisos
    sin_fc = evaluar(red, alts, demanda, anios, reg, _tablas('USD'), precios_barra=_precios('USD'))
    assert not _alt(sin_fc).perdidas_valor
    assert any('factor de carga' in a and 'factor_carga' in a for a in sin_fc.avisos), sin_fc.avisos
    otra_moneda = evaluar(red, alts, demanda, anios, reg, _tablas('USD'), precios_barra=_precios('XTS'),
                          factor_carga=FC)
    assert not _alt(otra_moneda).perdidas_valor
    assert any('XTS' in a and 'tipo de cambio' in a for a in otra_moneda.avisos), otra_moneda.avisos


@pytest.mark.parametrize('seed', [5])
def test_107_rf294_los_precios_se_pasan_a_la_moneda_de_la_inversion(tmp_path, seed):
    """107:RF-294 — con tipo de cambio, las pérdidas entran al valor presente en la moneda de la inversión: a 4 por
    unidad, la cuarta parte. Con el de otra moneda siguen sin valorarse, y se dice."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios, alts = caso['anios'], _alternativas(caso, red)
    propia, cambio, ajena = (
        evaluar(red, alts, demanda, anios, reg, _tablas('USD'), factor_carga=FC, precios_barra=p)
        for p in (_precios('USD'), {**_precios('XTS'), 'tipo_cambio': {'moneda': 'USD', 'valor': 4.0}},
                  {**_precios('XTS'), 'tipo_cambio': {'moneda': 'ZZZ', 'valor': 4.0}}))
    a, b = _alt(propia), _alt(cambio)
    assert a.perdidas_valor and b.perdidas_valor == pytest.approx({k: v / 4 for k, v in a.perdidas_valor.items()})
    d = b.valor_presente_desglose['USD']
    assert d['total'] == pytest.approx(d['inversion'] + d['coym'] + d['perdidas']) and d['perdidas']
    assert not _alt(ajena).perdidas_valor and any('tipo de cambio' in x for x in ajena.avisos)


@pytest.mark.parametrize('seed', SEMILLAS)
def test_107_rf72_f205_con_el_valor_presente_por_concepto_y_la_seleccionada(tmp_path, seed):
    """107:RF-72 — art. 37, Formato F-205: el costo total presente de cada alternativa al inicio del año 1, con la
    inversión por nivel (MAT, AT, MAT/AT, AT/MT), el OyM, las pérdidas y el costo total, con dos decimales y en US$, y
    la alternativa de menor costo total. El F-205 no tenía mapeador: salía como plantilla."""
    caso, red, demanda, reg = _caso(tmp_path, seed)
    anios = caso['anios']
    comp = evaluar(red, _alternativas(caso, red), demanda, anios, reg, _tablas('USD'),
                   precios_barra=_precios('USD'), factor_carga=FC)
    entrada = {'fuente': {'nombre': 'alternativas.json', 'huella': 'a' * 64}, 'comparacion': comp.como_dict(),
               'area': caso['area']}
    r = celdas_f205(cargar_registro(NORMATIVA), entrada)
    por = {c['id']: c for c in r['celdas']}
    for i, alt in enumerate(comp.alternativas, start=1):
        assert 'USD' in alt.valor_presente_desglose, alt.valor_presente_desglose
        d = alt.valor_presente_desglose['USD']
        fila = {k: (por.get(f'F-205!alternativas:{i}:{k}') or {}).get('valor')
                for k in ('nombre', 'inv_mat', 'inv_at', 'inv_mat_at', 'inv_at_mt', 'inversion', 'coym', 'perdidas',
                          'costo_total')}
        assert fila['nombre'] == alt.nombre
        assert fila['inversion'] == round(d['inversion'], 2) == round(alt.inversion['USD'], 2)
        assert fila['inv_at_mt'] == fila['inversion'] and fila['inv_mat'] == fila['inv_at'] == fila['inv_mat_at'] == 0
        assert (fila['coym'], fila['perdidas']) == (round(d['coym'], 2), round(d['perdidas'], 2))
        assert fila['costo_total'] == round(alt.valor_presente['USD'], 2)
    # La seleccionada es la de menor costo total, con las pérdidas: no siempre la de menor inversión.
    totales = {alt.nombre: alt.valor_presente['USD'] for alt in comp.alternativas}
    sel = por.get('F-205!seleccionada') or {}
    assert sel.get('valor') == comp.orden[0] == min(totales, key=totales.get) and sel.get('celda') == 'F-205!B15'
    # En otra moneda que la del formato, los montos quedan vacíos con su causa: no se convierten sin tipo de cambio.
    xts = evaluar(red, _alternativas(caso, red), demanda, anios, reg, _tablas('XTS'), precios_barra=_precios('XTS'),
                  factor_carga=FC)
    r2 = celdas_f205(cargar_registro(NORMATIVA), {**entrada, 'comparacion': xts.como_dict()})
    costo = next((c for c in r2['celdas'] if c['id'] == 'F-205!alternativas:1:costo_total'), None)
    assert costo is not None and costo['valor'] is None and 'US$' in costo['traza']['motivo']


def test_107_rf72_el_expediente_lleva_el_f205_y_las_perdidas_del_area(tmp_path):
    """107:RF-72, 107:RF-70 — por la vía de la web (``armar_expediente``) el F-205 sale llenado desde la comparación,
    con la seleccionada; con los precios en barra y el factor de carga que declara el área en el perfil, las pérdidas
    se valoran. Antes el F-205 salía como plantilla «sin mapeo» y las pérdidas, siempre en MW."""
    from test_pit_armado import _armar
    from test_pit_armado import _caso as _caso_armado
    x = _caso_armado(tmp_path)
    x['perfil']['pit']['areas'][0].update(
        precios_barra_referencia={'barra': 'BRG-SINT', 'resolucion': 'SINT-PB', 'moneda': 'XTS',
                                  'potencia_kw_mes': 20.0, 'energia_kwh': 0.05}, factor_carga=FC)
    r = _armar(x)
    celdas = {c['id']: c for c in json.loads(Path(r['salidas']['cuadros']).read_text(encoding='utf-8'))
              if c['cuadro'] == 'F-205'}
    assert celdas.get('F-205!seleccionada', {}).get('valor') == 'refuerzo'
    costo = celdas.get('F-205!alternativas:1:costo_total') or {}
    assert costo.get('valor') is None and 'US$' in costo['traza']['motivo']
    comp = json.loads(Path(r['salidas']['alternativas']).read_text(encoding='utf-8'))
    assert comp['alternativas'][0]['perdidas_valor'] and comp['alternativas'][0]['valor_presente_desglose']['XTS']
